# 3.0.0

- Java、Python 和 Go 共享进程内的 Rust 与 QuickJS-NG 渲染引擎，支持 Linux glibc 和 Windows x86_64。
- 支持 PNG、JPEG、SVG、自定义尺寸、严格 JSON 和可信 JavaScript 模板。
- Java 依赖变更为 `io.github.tengfei2233:echarts-server-render:3.0.0`。2.0 用户请先阅读[迁移说明](https://github.com/tengfei2233/echarts-server-render/blob/v3.0.0/docs/migration.md)。
- Python 从 PyPI 安装 `echarts-server-render`，导入 `echarts_renderer`。
- Go 使用 `github.com/tengfei2233/echarts-server-render/sdk/go/v3`，编译应用需要 CGO。
