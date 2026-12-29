//! 三套 SDK 共享的进程内渲染内核。运行时、字体库和任务队列均由引擎管理。
//! 调用线程只传递自有数据，不携带 JNI 环境、Python 引用或 Go 指针。
mod queue;
mod render;
mod validate;
use queue::{Job, Queue, Task};

use render::{Fonts, Renderer};
use std::{
    collections::HashMap,
    panic::{catch_unwind, AssertUnwindSafe},
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc::SyncSender,
        Arc, LazyLock, Mutex,
    },
    thread::{self, JoinHandle},
    time::Instant,
};

pub const MAX_INPUT: usize = 8 * 1024 * 1024;
pub const MAX_PIXELS: u64 = 16_777_216;

/// 数值属于 ABI 的一部分。新增错误只允许追加，不重新编号。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(i32)]
pub enum Code {
    Invalid = 1,
    Script = 2,
    Timeout = 3,
    Busy = 4,
    Closed = 5,
    Raster = 6,
    Internal = 7,
}
#[derive(Debug)]
pub struct Error(pub Code, pub String);
impl Error {
    pub fn invalid(s: impl Into<String>) -> Self {
        Self(Code::Invalid, s.into())
    }
    pub fn internal(s: impl Into<String>) -> Self {
        Self(Code::Internal, s.into())
    }
    fn closed() -> Self {
        Self(Code::Closed, "engine closed".into())
    }
    fn timeout() -> Self {
        Self(Code::Timeout, "render deadline exceeded".into())
    }
}
pub type Result<T> = std::result::Result<T, Error>;

/// 线程数 0 表示自动检测。字体目录为空时使用系统字体。
pub struct Config {
    pub workers: u32,
    pub capacity: u32,
    pub memory_mib: u32,
    pub fonts: String,
}
impl Default for Config {
    fn default() -> Self {
        Self {
            workers: 0,
            capacity: 256,
            memory_mib: 128,
            fonts: String::new(),
        }
    }
}
/// 字符串属于任务，超时返回后工作线程仍能安全完成收尾。
pub struct Request {
    pub option: String,
    pub width: u32,
    pub height: u32,
    pub format: String,
    pub trusted: bool,
    pub timeout_ms: u32,
    pub background: String,
    pub quality: u8,
    pub theme: String,
}
impl Default for Request {
    fn default() -> Self {
        Self {
            option: String::new(),
            width: 1280,
            height: 720,
            format: "png".into(),
            trusted: false,
            timeout_ms: 10_000,
            background: String::new(),
            quality: 90,
            theme: "v5".into(),
        }
    }
}
impl Request {
    fn validate(&self) -> Result<()> {
        let pixels = self.width as u64 * self.height as u64;
        if pixels == 0 || pixels > MAX_PIXELS || self.width > 32768 || self.height > 32768 {
            return Err(Error::invalid("dimensions outside limits"));
        }
        if self.option.len() > MAX_INPUT || self.option.trim().is_empty() {
            return Err(Error::invalid("expected non-empty option up to 8 MiB"));
        }
        if !(1..=100).contains(&self.quality)
            || self.timeout_ms == 0
            || !matches!(self.format.as_str(), "png" | "jpeg" | "svg")
            || !matches!(self.theme.as_str(), "" | "v5" | "dark")
            || self.background.len() > 128
        {
            return Err(Error::invalid(
                "invalid format, theme, quality, background or timeout",
            ));
        }
        Ok(())
    }
}

/// 每个可取消请求独占一个令牌。取消既要唤醒正在等待的宿主线程，
/// 也要使已经进入 JS 的工作线程在下一次中断检查时观察到取消。
#[derive(Default)]
pub struct Cancellation {
    cancelled: AtomicBool,
    waiter: Mutex<Option<SyncSender<Result<Vec<u8>>>>>,
}

impl Cancellation {
    pub fn cancel(&self) {
        self.cancelled.store(true, Ordering::Release);
        if let Ok(mut slot) = self.waiter.lock() {
            if let Some(tx) = slot.take() {
                // 正常结果可能已经到达，绝不能因第二次写入而阻塞取消方。
                let _ = tx.try_send(Err(Error::timeout()));
            }
        }
    }
}

#[derive(Clone)]
struct Control {
    end: Instant,
    token: Arc<Cancellation>,
}
impl Control {
    fn expired(&self) -> bool {
        self.token.cancelled.load(Ordering::Acquire) || Instant::now() >= self.end
    }
    fn check(&self) -> Result<()> {
        if self.expired() {
            Err(Error::timeout())
        } else {
            Ok(())
        }
    }
}

pub struct Engine {
    queue: Arc<Queue>,
    threads: Vec<JoinHandle<()>>,
}

impl Engine {
    pub fn new(config: Config) -> Result<Self> {
        let count = match config.workers {
            0 => thread::available_parallelism().map_or(1, |n| n.get().min(4)),
            1..=64 => config.workers as usize,
            _ => return Err(Error::invalid("workers must be 0..64")),
        };
        if !(1..=65536).contains(&config.capacity) || !(16..=4096).contains(&config.memory_mib) {
            return Err(Error::invalid(
                "queue must be 1..65536 and memory 16..4096 MiB",
            ));
        }
        let fonts = Arc::new(Fonts::new(&config.fonts)?);
        let mut engine = Self {
            queue: Arc::new(Queue::new(count, config.capacity as usize)),
            threads: vec![],
        };
        for i in 0..count {
            let queue = engine.queue.clone();
            let fonts = fonts.clone();
            let memory = (config.memory_mib as usize) << 20;
            let h = thread::Builder::new()
                .name(format!("esr-{i}"))
                .stack_size(8 << 20)
                .spawn(move || worker(i, queue, fonts, memory))
                .map_err(|e| Error::internal(e.to_string()))?;
            engine.threads.push(h);
        }
        Ok(engine)
    }

    /// 可选的启动屏障。成功表示每个工作线程都已加载指定模式的脚本。
    pub fn warmup(&self, trusted: bool) -> Result<()> {
        self.queue.warmup(trusted)
    }
    pub fn render(&self, req: Request) -> Result<Vec<u8>> {
        self.queue
            .submit(req.option.len(), req.timeout_ms, None, || Ok(req))
    }
}

fn worker(index: usize, queue: Arc<Queue>, fonts: Arc<Fonts>, memory: usize) {
    // 两个槽位按需创建。相同的 OS 线程可服务任意模式，无需固定分池或抢占别的线程的 JS 对象。
    // 可信脚本的全局对象、异常和微任务绝不能污染普通 JSON 的运行时。
    let mut slots: [Option<Renderer>; 2] = [None, None];
    while let Some(task) = queue.pop(index) {
        let job = match task {
            Task::Warm(trusted, reply) => {
                let slot = &mut slots[trusted as usize];
                let result = guard(|| {
                    if slot.is_none() {
                        *slot = Some(Renderer::new(memory)?);
                    }
                    Ok(())
                });
                let _ = reply.send(result);
                continue;
            }
            Task::Draw(job) => job,
        };
        let Job {
            req,
            control,
            reply,
        } = job;
        let slot = &mut slots[req.trusted as usize];
        let mut executing = false;
        let result = guard(|| {
            control.check()?;
            if !req.trusted {
                validate::json(&req.option, &control)?;
            }
            if slot.is_none() {
                *slot = Some(Renderer::new(memory)?);
            }
            // 冷启动已经完成，若调用方在此期间超时，仍可保留尚未执行用户代码的干净上下文。
            control.check()?;
            let renderer = slot
                .as_mut()
                .ok_or_else(|| Error::internal("missing runtime"))?;
            executing = true;
            let svg = renderer.draw(&req, &control)?;
            executing = false;
            // 编码阶段的超时和格式错误不影响已完成清理的 JS 环境。
            render::encode(&req, &fonts, svg, &control)
        });
        if executing {
            // JS 中断、异常、遗留微任务或展开的 panic，仅销毁本次使用的槽位。
            *slot = None;
        }
        let _ = reply.try_send(result);
    }
}

impl Drop for Engine {
    fn drop(&mut self) {
        self.queue.close();
        for h in self.threads.drain(..) {
            let _ = h.join();
        }
    }
}

// 注册表独占引擎和 JoinHandle。调用线程只借出队列的 Arc；注销的线程负责 join。
// 在途任务完成或超时后即使放掉最后一个队列引用，也不会被迫等待其他编码线程。
static ENGINES: LazyLock<Mutex<(u64, HashMap<u64, Engine>)>> =
    LazyLock::new(|| Mutex::new((0, HashMap::new())));

pub fn create(config: Config) -> Result<u64> {
    let engine = Engine::new(config)?;
    let mut registry = ENGINES
        .lock()
        .map_err(|_| Error::internal("engine registry"))?;
    registry.0 = registry
        .0
        .checked_add(1)
        .ok_or_else(|| Error::internal("handle overflow"))?;
    let id = registry.0;
    registry.1.insert(id, engine);
    Ok(id)
}

fn lookup(id: u64) -> Result<Arc<Queue>> {
    ENGINES
        .lock()
        .map_err(|_| Error::internal("engine registry"))?
        .1
        .get(&id)
        .map(|engine| engine.queue.clone())
        .ok_or_else(Error::closed)
}

pub fn warmup(id: u64, trusted: bool) -> Result<()> {
    lookup(id)?.warmup(trusted)
}

pub fn render(id: u64, req: Request) -> Result<Vec<u8>> {
    submit(id, req.option.len(), req.timeout_ms, None, || Ok(req))
}

/// JNI 和 C 先借出长度，在取得配额后才进入 build 复制宿主内存。闭包绝不跨线程。
pub fn submit(
    id: u64,
    len: usize,
    timeout_ms: u32,
    token: Option<Arc<Cancellation>>,
    build: impl FnOnce() -> Result<Request>,
) -> Result<Vec<u8>> {
    lookup(id)?.submit(len, timeout_ms, token, build)
}

pub fn destroy(id: u64) {
    let old = ENGINES.lock().ok().and_then(|mut registry| {
        let engine = registry.1.remove(&id);
        if registry.1.is_empty() {
            // 归还注册表曾达到的峰值容量，句柄计数器继续递增，避免旧编号被复用。
            registry.1 = HashMap::new();
        }
        engine
    });
    // 此处已经放开全局锁。等待一个引擎关闭不能妨碍其他引擎提交。
    drop(old);
}
/// 只拦截可展开的 Rust panic。原生段错误不在此保证之内。
pub fn guard<T>(f: impl FnOnce() -> Result<T>) -> Result<T> {
    catch_unwind(AssertUnwindSafe(f)).unwrap_or_else(|_| Err(Error::internal("native panic")))
}

/// 仅在独立 JNI 动态库卸载时使用。JNI 和 C SDK 各自静态链接一份内核，
/// 此处不会关闭其他动态库中的引擎。先取走整张表，避免持锁等待工作线程。
pub fn shutdown_library() {
    let engines = ENGINES.lock().ok().map(|mut r| std::mem::take(&mut r.1));
    drop(engines);
}

#[cfg(test)]
mod ownership_tests {
    use super::*;

    #[test]
    fn unregister_owns_join_even_if_request_holds_queue() {
        let id = create(Config {
            workers: 1,
            ..Default::default()
        })
        .unwrap();
        let queue = lookup(id).unwrap();
        destroy(id);
        // destroy 已等待线程退出。继续持有队列的请求不能承担线程的 join。
        assert_eq!(Arc::strong_count(&queue), 1);
        assert!(matches!(
            queue.submit(2, 500, None, || panic!("closed")),
            Err(Error(Code::Closed, _))
        ));
    }
}
