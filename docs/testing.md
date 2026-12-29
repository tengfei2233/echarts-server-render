# 回归与性能验证

最新测试结果及适用范围见 [优化前后对比](optimization.md)。下方 2026-12-22 的表格保留为旧实现的历史记录。

## 复现方法

先完成 README 中的源码构建与 SDK 安装。下列测试在仓库根目录执行。

```bash
cargo fmt --all --check
cargo test --locked --release
mvn clean verify
python -m pip install pytest pillow
python -m pytest -q tests/integration
(cd sdk/go && go test -count=1 -race ./...)
gcc -Inative/include tests/integration/test_abi.c -Lsdk/python/echarts_renderer -lesr -o target/test-abi
LD_LIBRARY_PATH=sdk/python/echarts_renderer target/test-abi
cargo run --release --locked --example bench
cargo run --release --locked --example bench -- --stress
python benchmarks/soak.py --seconds 1800
python benchmarks/soak.py --seconds 720 --mixed-input --workers 2
python benchmarks/recovery.py --cycles 300
python benchmarks/compare.py alternate --workers 4 --clients 8 --count 192
gcc -pthread -g -Inative/include tests/integration/test_memory.c -Lsdk/python/echarts_renderer -lesr -o target/test-memory
LD_LIBRARY_PATH=sdk/python/echarts_renderer valgrind --leak-check=full --show-leak-kinds=all --error-exitcode=42 target/test-memory
```

C ABI 命令和 RSS 监测适用于 Linux。测试进程与业务进程分开，以便原生异常退出时由测试运行器捕获退出码。使用源码构建前需准备开发工具，应用运行时无需这些工具。

- 核心测试覆盖 1、4、8、16、32 个并发调用线程，验证标题互不串图，覆盖队列满、超时和语法错误恢复、重复关闭、透明背景、JPEG 白底、错误尺寸及配置边界。
- Java 通过 JUnit 5 验证中文、渐变、字节数组、文件、批处理和并发。Python 从独立目录安装 Wheel 后测试五种图表、配置错误、文件与线程。Go 在解包的模块中运行竞态检查，并交叉链接 Windows 测试程序。
- 视觉检查可重跑 examples/render.py，将结果与 [渐变示例](../tests/visual/gradient.jpeg) 对比。字体与系统会影响像素，测试对尺寸、颜色与透明度做断言，不要求跨平台逐字节一致。
- 持续负载每 10 秒记录 Linux RSS。30 分钟模式比较预热后和最后两分钟的低水位，增长超过 64 MiB 时标记失败。此阈值用于回归排查，不能单凭它认定发生泄漏。

## 回归覆盖

- Rust 单元测试可在无工作线程的情况下控制准入和撤销，覆盖字节预算、预留回滚、超时移除、并发关闭、预热屏障、JSON 严格校验以及异步任务拒绝。Go 还覆盖运行中与排队中的取消、返回与取消竞态、漏关自建引擎的回收。
- Java 在两个同时存活的类加载器中加载 SDK，并覆盖共享引擎重启。Python 验证对象和原生句柄同时释放、并发关闭、错误后恢复。test_pixels.py 用 Pillow 解码 PNG 和 JPEG，对 256 个并发请求的背景色逐一做断言。缺少 Pillow 时仅跳过像素测试，运行 SDK 不依赖 Pillow。
- C 测试覆盖 ABI 1 和新增可取消入口。test_memory.c 在宿主线程退出后进行进程级内存检查，包含宿主线程局部存储的析构。手动触发 verify 工作流可运行 Linux 原生内存检测和长测。
- compare.py 的四个用例分别为 json（小饼图 SVG）、alternate（交替 JSON 与可信 JS 的小饼图 SVG）、formats（JSON 饼图三种格式）、gradient（可信渐变图三种格式）。用不同 Python 环境加载两个版本，运行同一份脚本。先预热，再计入渲染开始到 SDK 返回的延迟。吞吐量还计入配置构造与结果校验。
- recovery.py 在 32 MiB JS 堆上反复提交遗留微任务的表达式，验证每次都收到明确的脚本错误，随后检查普通 JSON、可信 JS 和线程回收。soak.py 的 --mixed-input 交替使用两种模式，普通长测则保留原有 JSON 工作负载，便于对比。

## 本地验证记录

2026-12-22，Ubuntu 24.04 x86_64，glibc 2.39，Rust 1.95.0 Release，JDK 21，Python 3.12，Go 1.27。Rust 6 项、Java 4 项、Python 8 项、Go 2 项和 C ABI 测试均通过。队列过期回归单独重复 5 次通过。Java、Python、Go 的离线包均在 Linux 上运行过示例。两个 Windows DLL 已检查导出符号并完成 Go 测试程序交叉链接，尚未在 Windows 真机运行。Linux 发行动态库的 GLIBC 符号最高为 2.17，尚未在 glibc 2.17 真机运行。

基准每组 100 次请求，先预热，每次修改标题和数值，不使用图片缓存。表中延迟单位为毫秒，吞吐量单位为张/秒。结果只代表当前机器和模板。

| 工作线程 | 编码与尺寸 | P50 | P95 | P99 | 吞吐量 |
|---:|---|---:|---:|---:|---:|
| 1 | SVG 640×360 | 15.3 | 20.4 | 21.5 | 61.7 |
| 1 | PNG 640×360 | 30.9 | 36.8 | 46.9 | 30.9 |
| 1 | JPEG 640×360 | 34.4 | 39.8 | 43.3 | 28.2 |
| 1 | PNG 1280×720 | 53.5 | 58.0 | 61.0 | 18.3 |
| 4 | SVG 640×360 | 17.6 | 26.1 | 39.6 | 199.2 |
| 4 | PNG 640×360 | 35.1 | 42.6 | 45.4 | 108.8 |
| 4 | JPEG 640×360 | 38.0 | 46.6 | 50.9 | 99.1 |
| 4 | PNG 1280×720 | 60.2 | 65.1 | 65.9 | 66.0 |

4 工作线程完成 10,000 个 640×360 混合任务，吞吐量 115.4 张/秒，P95 为 50.0 ms。另用 Python Wheel 在 90 秒内完成 29,824 次饼图请求，首个 RSS 采样为 69,816 KiB，最后一个采样为 70,036 KiB。长时间趋势仍需手动工作流中的 30 分钟测试确认。
