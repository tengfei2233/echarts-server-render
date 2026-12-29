# echarts-server-render

在 Java、Python 或 Go 的宿主进程内渲染静态 ECharts 图表。原生库包含 QuickJS-NG、ECharts 6.1.0、v5 主题和 Rust 位图编码器。运行时无需 Node.js、浏览器、网络或独立服务。

首版面向 Linux x86_64（glibc 2.17+）和 Windows x86_64。构建产物在 `dist/`，源码检出后需先按下文构建。公开版本以 [GitHub Releases](https://github.com/tengfei2233/echarts-server-render/releases) 为准。Java 3.0 彻底移除 2.0 接口，请先阅读 [迁移指南](docs/migration.md)。

## 安装 SDK

以下命令用于已发布的版本。首次发布前可按[源码构建](#从源码构建)生成本地包。维护者请阅读[首次配置、发布演练与故障恢复](docs/release.md)。

| SDK | 从公共仓库安装 |
|---|---|
| Java | Maven Central 坐标 `io.github.tengfei2233:echarts-server-render:3.0.0`，见 [Maven 和 Gradle 配置](docs/sdk/java.md#2-加入已有工程) |
| Python | `python -m pip install echarts-server-render==3.0.0`，导入 `echarts_renderer` |
| Go | `go get github.com/tengfei2233/echarts-server-render/sdk/go/v3@v3.0.0`，编译应用需启用 CGO 和对应的 C 编译器 |

## 按语言开始

如果你已拿到发行包，按下表选择接入指南即可。每份指南都从安装和生成第一张图开始，包含可复制的完整程序。需要自己构建发行包时参见[源码构建](#从源码构建)。

| 使用环境 | 接入指南 | 所需文件 | 并发导出示例 |
|---|---|---|---|
| Java 8+ | [JAR、Maven、Gradle](docs/sdk/java.md) | `echarts-server-render-3.0.0.jar` | [Report.java](examples/reports/Report.java) |
| Python 3.10+ | [安装 Wheel、字典和 JSON 输入](docs/sdk/python.md) | 与系统匹配的 `.whl` | [report.py](examples/reports/report.py) |
| Go 1.22+ | [模块安装、CGO 和取消请求](docs/sdk/go.md) | `echarts-server-render-go.tar.gz` | [main.go](examples/reports/main.go) |
| Rust 应用 | [直接调用 esr-core](docs/sdk/rust.md) | 仓库源码和 Rust 工具链 | [并发基准](native/core/examples/bench.rs) |
| C 或其他语言绑定 | [C ABI、静态链接和内存释放](docs/sdk/c.md) | `esr.h` 和配套的静态库或动态库 | [C 接口测试](tests/integration/test_abi.c) |

## 一份配置，三种调用方式

输出尺寸、格式和超时独立于 ECharts 的 option。下列片段都把同一个饼图渲染成 960×540 的 PNG，返回值可以直接写入文件或 HTTP 响应体。

**[Java](docs/sdk/java.md)**

```java
import com.tengfei2233.echarts.*;

// 在方法中调用
String option = "{\"series\":[{\"type\":\"pie\",\"data\":[120,180,150,220]}]}";
byte[] png = ECharts.render(option, RenderOptions.builder().width(960).height(540).build());
```

**[Python](docs/sdk/python.md)**

```python
from echarts_renderer import render

option = {"series": [{"type": "pie", "data": [120, 180, 150, 220]}]}
png = render(option, width=960, height=540)
```

**[Go](docs/sdk/go.md)**

```go
// 在函数内调用，已导入 context 和 echarts 包。
option := `{"series":[{"type":"pie","data":[120,180,150,220]}]}`
png, err := echarts.Render(context.Background(), option, echarts.Options{
    Width: 960, Height: 540,
})
```

[查看参数默认值、主题、字体、错误码和排错指南](docs/sdk/options.md)。默认输出 1280×720 PNG，另支持 JPEG 和 UTF-8 SVG。

## 函数、渐变和文件导出

普通入口接收严格 JSON 对象，Python 也可传字典。[纯 JSON 渐变示例](docs/sdk/options.md#option-应该怎么传)使用颜色对象和字符串标签。需要 JavaScript 函数时，在受控的同步模板中使用可信入口。不要把外部提交的代码交给可信入口，也不要在 JSON 校验失败后自动回退到执行脚本。

[Java](docs/sdk/java.md#运行完整示例)、[Python](docs/sdk/python.md#4-函数和渐变) 和 [Go](docs/sdk/go.md#4-并发导出与渐变) 的完整示例共用 [sales.js](examples/reports/sales.js)，分别生成普通饼图 `sales.png`、`sales.svg`，以及下图中的渐变柱状图 `sales.jpg`。示例使用不同的输出目录，方便对照。

![示例实际输出，季度销量渐变柱状图](docs/sdk/sales.jpg)

## 服务部署

- 共享一个引擎处理多个并发请求。按需预热普通 JSON 和可信 JS 两种模式，服务关闭时先停止接单，再关闭引擎。批量 API 按序执行。
- 每个工作线程分别缓存两种模式的运行时。等待区默认 256 项，输入合计上限 64 MiB。参见[容量规划与生命周期](docs/architecture.md)和[性能复测](docs/optimization.md)。
- 静态 SVG SSR 不执行浏览器 DOM、交互、异步加载或 WebGL。位图路径不加载外部图片。部署中文字体时请确认服务进程能读到字体文件，SVG 的最终显示还受查看端字体影响。

## 从源码构建

维护者需要 Rust 1.95.0、C 编译器、JDK 和 Maven、Python 3.10+、Go 1.22+。在含 rustup 的环境中由 rust-toolchain.toml 固定版本。Windows 需安装 MinGW-w64 并执行 `rustup target add x86_64-pc-windows-gnu`。以下命令从仓库根目录运行。

```bash
python -m pip install "setuptools>=77.0.3" wheel pytest pillow
cargo test --release --locked
python scripts/native.py
python scripts/package.py
(cd sdk/go && go test -race ./...)
python -m pip install --force-reinstall dist/*.whl
python -m pytest -q tests/integration
```

单平台打包应在干净工作区执行，通配符只匹配本机 Wheel。Linux 本机构建继承构建机的 glibc 版本。双平台发行包使用 [交叉构建脚本](scripts/cross-linux.sh)，需要 Linux x64、MinGW-w64、Zig 0.14.1 及 Rust 的 Windows GNU 目标。脚本限制 GLIBC 符号版本，输出双平台 JAR、源码和 Javadoc 包、POM、两个 Wheel、Go 压缩包和 SHA256SUMS。推送和 PR 只运行检查。正式发布通过 [Release 工作流](.github/workflows/release.yml) 手动启动，默认仅演练。

详见 [架构及扩展](docs/architecture.md)、[测试与基准](docs/testing.md)。源代码采用 Apache-2.0，第三方组件的许可证和来源见 [第三方说明](docs/third-party.md)。
