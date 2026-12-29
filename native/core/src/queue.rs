//! 队列状态、输入配额和等待任务由同一把锁保护。持锁时不做宿主内存拷贝、JSON 解析或渲染。
use super::{Cancellation, Code, Control, Error, Request, Result, MAX_INPUT};
use std::{
    collections::VecDeque,
    sync::{
        mpsc::{self, SyncSender},
        Arc, Condvar, Mutex,
    },
    time::{Duration, Instant},
};

/// 每个引擎的等待区与正在复制的输入合计最多 64 MiB。执行中的任务另受工作线程数限制。
pub(crate) const BYTE_LIMIT: usize = 64 << 20;

pub(super) struct Job {
    pub req: Request,
    pub control: Control,
    pub reply: SyncSender<Result<Vec<u8>>>,
}
pub(super) enum Task {
    Draw(Job),
    Warm(bool, SyncSender<Result<()>>),
}
#[derive(Default)]
struct State {
    jobs: VecDeque<Job>,
    // 包含正在通过 FFI 构造请求的配额，防止大量调用同时通过预检查。
    slots: usize,
    bytes: usize,
    closed: bool,
    warm: Vec<Option<(bool, SyncSender<Result<()>>)>>,
}

impl State {
    fn release(&mut self, len: usize) {
        self.slots -= 1;
        self.bytes -= len;
    }
    fn remove(&mut self, index: usize) {
        if let Some(job) = self.jobs.remove(index) {
            self.release(job.req.option.len());
            let _ = job.reply.try_send(Err(Error::timeout()));
        }
    }
}

pub(super) struct Queue {
    state: Mutex<State>,
    ready: Condvar,
    capacity: usize,
    // 串行化多个预热调用，不阻塞普通入队和关停。
    warming: Mutex<()>,
}

struct Reservation<'a> {
    queue: &'a Queue,
    len: usize,
    committed: bool,
}
impl Drop for Reservation<'_> {
    fn drop(&mut self) {
        // UTF-8 校验失败、JNI 异常、关闭竞争和 panic 都要归还预留配额。
        if !self.committed {
            if let Ok(mut state) = self.queue.state.lock() {
                state.release(self.len);
            }
        }
    }
}

impl Queue {
    pub fn new(workers: usize, capacity: usize) -> Self {
        Self {
            state: Mutex::new(State {
                warm: vec![None; workers],
                ..Default::default()
            }),
            capacity,
            ready: Condvar::new(),
            warming: Mutex::new(()),
        }
    }
    fn reserve(&self, len: usize) -> Result<Reservation<'_>> {
        let mut state = self.state.lock().map_err(|_| Error::closed())?;
        if state.closed {
            return Err(Error::closed());
        }
        let full = |s: &State| s.slots >= self.capacity || s.bytes + len > BYTE_LIMIT;
        if full(&state) {
            // 截止时间已到但调用者尚未被调度唤醒，也应立即释放相应位置。
            let now = Instant::now();
            let mut released = 0;
            let before = state.jobs.len();
            state.jobs.retain(|job| {
                if job.control.end <= now
                    || job
                        .control
                        .token
                        .cancelled
                        .load(std::sync::atomic::Ordering::Acquire)
                {
                    released += job.req.option.len();
                    let _ = job.reply.try_send(Err(Error::timeout()));
                    false
                } else {
                    true
                }
            });
            state.bytes -= released;
            state.slots -= before - state.jobs.len();
            if full(&state) {
                return Err(Error(
                    Code::Busy,
                    "queue slots or input byte budget exhausted".into(),
                ));
            }
        }
        state.bytes += len;
        state.slots += 1;
        Ok(Reservation {
            queue: self,
            len,
            committed: false,
        })
    }

    pub fn submit(
        &self,
        len: usize,
        timeout: u32,
        token: Option<Arc<Cancellation>>,
        build: impl FnOnce() -> Result<Request>,
    ) -> Result<Vec<u8>> {
        if len == 0 || len > MAX_INPUT || timeout == 0 {
            return Err(Error::invalid("invalid input length or timeout"));
        }
        let end = Instant::now() + Duration::from_millis(timeout as u64);
        let mut permit = self.reserve(len)?;
        let req = build()?;
        if req.option.len() != len {
            return Err(Error::invalid("input size changed"));
        }
        req.validate()?;
        let (reply, rx) = mpsc::sync_channel(1);
        let external = token.is_some();
        let token = token.unwrap_or_default();
        if external {
            let mut slot = token.waiter.lock().map_err(|_| Error::closed())?;
            if slot.is_some() {
                return Err(Error::invalid("cancellation token already in use"));
            }
            *slot = Some(reply.clone());
        }
        let control = Control {
            end,
            token: token.clone(),
        };
        {
            let mut state = self.state.lock().map_err(|_| Error::closed())?;
            if state.closed {
                return Err(Error::closed());
            }
            control.check()?;
            state.jobs.push_back(Job {
                req,
                control,
                reply,
            });
            permit.committed = true;
            self.ready.notify_one();
        }
        let result = rx
            .recv_timeout(end.saturating_duration_since(Instant::now()))
            .unwrap_or_else(|e| {
                Err(match e {
                    mpsc::RecvTimeoutError::Timeout => Error::timeout(),
                    mpsc::RecvTimeoutError::Disconnected => Error::closed(),
                })
            });
        if matches!(&result, Err(Error(Code::Timeout, _))) {
            // 若尚未出队，此处直接释放任务和输入。若已取走，则由工作线程观察到取消。
            token.cancel();
            if let Ok(mut state) = self.state.lock() {
                if let Some(i) = state
                    .jobs
                    .iter()
                    .position(|j| Arc::ptr_eq(&j.control.token, &token))
                {
                    state.remove(i);
                }
            }
        }
        result
    }

    pub fn pop(&self, index: usize) -> Option<Task> {
        let mut state = self.state.lock().ok()?;
        loop {
            if let Some((trusted, reply)) = state.warm[index].take() {
                return Some(Task::Warm(trusted, reply));
            }
            if let Some(job) = state.jobs.pop_front() {
                state.release(job.req.option.len());
                return Some(Task::Draw(job));
            }
            if state.closed {
                return None;
            }
            state = self.ready.wait(state).ok()?;
        }
    }

    pub fn warmup(&self, trusted: bool) -> Result<()> {
        let _guard = self.warming.lock().map_err(|_| Error::closed())?;
        let (count, rx) = {
            let mut state = self.state.lock().map_err(|_| Error::closed())?;
            if state.closed {
                return Err(Error::closed());
            }
            let n = state.warm.len();
            let (tx, rx) = mpsc::sync_channel(n);
            // 每个工作线程只能消费自己的控制消息。普通 FIFO 无法保证每个线程被预热一次。
            state.warm.fill(Some((trusted, tx)));
            self.ready.notify_all();
            (n, rx)
        };
        let mut result = Ok(());
        for _ in 0..count {
            result = result.and(rx.recv().map_err(|_| Error::closed())?);
        }
        result
    }

    pub fn close(&self) {
        if let Ok(mut state) = self.state.lock() {
            state.closed = true;
        }
        self.ready.notify_all();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::thread;

    #[test]
    fn rejects_before_copy_and_restores_credits_on_failure() {
        let q = Queue::new(1, 256);
        // 不实际分配几十 MiB。仅预留输入长度即可验证正在复制的请求也属于预算。
        let mut held: Vec<_> = (0..BYTE_LIMIT / MAX_INPUT)
            .map(|_| q.reserve(MAX_INPUT).unwrap())
            .collect();
        let err = q
            .submit(2, 500, None, || panic!("busy request must not copy"))
            .unwrap_err();
        assert_eq!(err.0, Code::Busy);
        held.pop();
        let err = q
            .submit(MAX_INPUT, 500, None, || Err(Error::invalid("UTF-8")))
            .unwrap_err();
        assert_eq!(err.0, Code::Invalid);
        let _ = crate::guard(|| q.submit(MAX_INPUT, 500, None, || panic!("copy failed")));
        assert!(q.reserve(MAX_INPUT).is_ok());
        drop(held);
        let s = q.state.lock().unwrap();
        assert_eq!((s.slots, s.bytes), (0, 0));
    }

    #[test]
    fn expired_input_removed_even_without_workers_or_full_queue() {
        let q = Queue::new(1, 256);
        let err = q
            .submit(2, 10, None, || {
                Ok(Request {
                    option: "{}".into(),
                    ..Default::default()
                })
            })
            .unwrap_err();
        assert_eq!(err.0, Code::Timeout);
        let state = q.state.lock().unwrap();
        assert_eq!((state.slots, state.bytes, state.jobs.len()), (0, 0, 0));
    }

    #[test]
    fn cancel_waiter_frees_slot_before_worker_can_run() {
        let q = Queue::new(1, 1);
        let token = Arc::new(Cancellation::default());
        thread::scope(|scope| {
            let waiter = scope.spawn(|| {
                q.submit(2, 5000, Some(token.clone()), || {
                    Ok(Request {
                        option: "{}".into(),
                        ..Default::default()
                    })
                })
            });
            // 使用生产者的入队通知，而非猜测 sleep 后任务已进入队列。
            let state = q.state.lock().unwrap();
            let (state, _) = q
                .ready
                .wait_timeout_while(state, Duration::from_secs(2), |s| s.jobs.is_empty())
                .unwrap();
            assert_eq!(state.jobs.len(), 1);
            drop(state);
            assert!(matches!(
                q.submit(2, 10, None, || panic!("unexpected copy")),
                Err(Error(Code::Busy, _))
            ));
            token.cancel();
            token.cancel();
            assert_eq!(waiter.join().unwrap().unwrap_err().0, Code::Timeout);
            assert!(q.reserve(2).is_ok());
        });
    }

    #[test]
    fn close_during_host_copy_does_not_publish_or_leak() {
        let q = Queue::new(1, 1);
        let err = q
            .submit(2, 500, None, || {
                q.close();
                Ok(Request {
                    option: "{}".into(),
                    ..Default::default()
                })
            })
            .unwrap_err();
        assert_eq!(err.0, Code::Closed);
        let state = q.state.lock().unwrap();
        assert_eq!((state.slots, state.bytes), (0, 0));
    }
}
