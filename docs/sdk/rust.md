# Rust 应用直接调用内核

[返回首页](../../README.md) · [参数与错误码](options.md) · [内核源码](../../native/core/src/lib.rs)

`esr-core` 是仓库中的 Rust 内核，目前没有独立发布的 crates.io SDK。Rust 应用可以使用本地路径依赖，无需经过 JNI 或 C 句柄。编译需要项目指定的 Rust 工具链和 C 编译器。保留仓库中的 `native/assets/`，脚本会在编译时嵌入。

## 1. 配置本地依赖

从仓库根目录创建 `build/rust-demo/src/`。将以下内容写入 `build/rust-demo/Cargo.toml`。空的 `[workspace]` 使演示工程独立于上层工作区。已有应用只需在自己的依赖中添加 `esr-core` 一行，并根据它的位置调整相对路径。

```toml
[package]
name = "report-demo"
version = "0.1.0"
edition = "2021"

[workspace]

[dependencies]
esr-core = { path = "../../native/core" }
```

## 2. 渲染并保存

把下面的程序保存为 `build/rust-demo/src/main.rs`。

```rust
use esr_core::{Code, Config, Engine, Request};

fn main() -> Result<(), String> {
    let engine = Engine::new(Config {
        workers: 2,
        capacity: 32,
        ..Config::default()
    }).map_err(|e| e.1)?;
    engine.warmup(false).map_err(|e| e.1)?;

    let request = Request {
        option: r#"{"title":{"text":"季度销量"},"series":[{"type":"pie","data":[120,180,150,220]}]}"#.into(),
        width: 960,
        height: 540,
        format: "png".into(),
        timeout_ms: 5000,
        ..Request::default()
    };
    let image = engine.render(request).map_err(|e| match e.0 {
        Code::Busy => "渲染队列已满".to_owned(),
        Code::Timeout => "渲染超时".to_owned(),
        code => format!("{code:?} {}", e.1),
    })?;
    std::fs::write("sales.png", image).map_err(|e| e.to_string())
}
```

```bash
cd build/rust-demo
cargo run --release
```

第一次构建需要取得 Cargo 依赖。程序会在演示目录中生成 960×540 的 `sales.png`。

## 3. 调整请求与生命周期

- `Config` 控制 `workers`、`capacity`、`memory_mib` 和 `fonts`。`Engine::new(Config::default())` 使用默认参数。
- `Request` 持有字符串所有权，`render` 消费本次请求并返回 `Result<Vec<u8>, esr_core::Error>`。`format` 接受 `"png"`、`"jpeg"` 或 `"svg"`。需要文本时用 `String::from_utf8` 解码 SVG，JPEG 质量通过 `quality` 指定。
- 渐变和函数只传受控表达式，设置 `trusted: true`，有需要时提前执行 `engine.warmup(true)`。普通 JSON 保持 `trusted: false`。
- 错误的 `.0` 是 `Code` 枚举，`.1` 是说明。并发任务可在作用域线程内共享 `&Engine`，更长生命周期可使用 `Arc<Engine>`。先停止上游任务，再释放最后一个引擎所有者，析构会等待工作线程退出。

仓库中的 [并发基准](../../native/core/examples/bench.rs) 展示了如何让多个线程共享一个引擎，[Rust 测试](../../native/core/tests/render.rs) 覆盖可信模板、图像解码和超时恢复。
