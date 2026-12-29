# 第三方组件

- ECharts 6.1.0 取自 [Apache ECharts npm 包](https://www.npmjs.com/package/echarts/v/6.1.0) 的 dist/echarts.min.js 和 theme/v5.js。包含 zrender 6.1.0 及其他随附组件。原始 LICENSE、NOTICE、LICENSE-d3、LICENSE-zrender 与脚本同放在 native/assets。
- rquickjs 0.11.0 绑定 QuickJS-NG，引擎代码由 rquickjs-sys 构建。许可证见 native/assets/LICENSE-quickjs。
- SVG 路径由 [ECharts SSR](https://echarts.apache.org/handbook/en/how-to/cross-platform/server/) 实现，位图使用 [resvg](https://github.com/linebender/resvg) 0.45.1 和 [image](https://github.com/image-rs/image) 0.25.10。所有 Rust 包版本和来源校验值见 Cargo.lock，可用 cargo tree --locked 复核依赖。
- 使用系统字体或调用方自行提供的字体，分发包不包含第三方字体。

升级 ECharts 时同时更新脚本、主题、许可证和 SHA256SUMS，复核 JSON、JavaScript 回调、渐变、中文、三种格式，以及 2.0 样例的视觉基准。不得在用户运行时从网络下载脚本。
