# 渲染参数、模板与排错

[返回首页](../../README.md) · [Java](java.md) · [Python](python.md) · [Go](go.md) · [Rust](rust.md) · [C ABI](c.md)

## option 应该怎么传

`option` 描述图表内容，包含标题、坐标轴、系列和数据。输出格式、图片尺寸和超时作为 SDK 参数单独传入。普通入口接收一个 JSON 对象，例如下面这张四季度柱状图。

```json
{
  "title": { "text": "季度销量" },
  "xAxis": { "type": "category", "data": ["Q1", "Q2", "Q3", "Q4"] },
  "yAxis": { "type": "value" },
  "series": [{ "type": "bar", "data": [120, 180, 150, 220] }]
}
```

Java 和 Go 传序列化后的 JSON 字符串，Python 还可传 `dict`。不要在最外层另包一层 `{"option": ...}`，也不要带 `option =`、`<script>` 或初始化 DOM 的代码。

**需要渐变时，可以先用 JSON。** 下例通过颜色对象指定渐变，用字符串模板显示数值，普通入口就能处理。

```json
{
  "xAxis": { "type": "category", "data": ["Q1", "Q2", "Q3", "Q4"] },
  "yAxis": { "type": "value" },
  "series": [{
    "type": "bar",
    "data": [120, 180, 150, 220],
    "label": { "show": true, "position": "top", "formatter": "{c} 件" },
    "itemStyle": {
      "color": {
        "type": "linear", "x": 0, "y": 0, "x2": 0, "y2": 1,
        "colorStops": [
          { "offset": 0, "color": "#2563eb" },
          { "offset": 1, "color": "#7dd3fc" }
        ]
      }
    }
  }]
}
```

**确实需要函数时**，使用受控的 [sales.js](../../examples/reports/sales.js)。文件内容是一个对象表达式，含 `formatter: p => p.value + ' 件'` 和 `new echarts.graphic.LinearGradient(...)`。Java 调用 `renderTrustedJs`，Python 调用 `render_trusted_js`，Go 调用 `RenderTrustedJS`。可在同样的入口使用[完整的渐变面积图模板](../../tests/fixtures/gradient.js)。

模板会作为程序执行。只运行自己控制的同步代码。外部数据先用 JSON 序列化器编码，不拼接未经处理的文本。不要从 JSON 解析失败自动回退到可信入口。运行时跨请求复用，模板不要写入全局变量、依赖上次调用或排入异步回调。

## 单张图片参数

| 含义 | Java 构建器 | Python 关键字 | Go Options | 默认与限制 |
|---|---|---|---|---|
| 宽度 | `width` | `width` | `Width` | 1280 像素 |
| 高度 | `height` | `height` | `Height` | 720 像素 |
| 格式 | `format` | `format` | `Format` | PNG，也支持 JPEG 和 SVG |
| JPEG 质量 | `quality` | `quality` | `Quality` | 默认 90，范围 1～100 |
| 超时 | `timeoutMs` | `timeout_ms` | `Timeout` | 默认 10 秒。Java、Python 传正整数毫秒，Go 传 `time.Duration` |
| 主题 | `theme` | `theme` | `Theme` | 默认 `v5`，可选 `dark`。使用 ECharts 当前主题时 Java、Python 传空串，Go 传 `"default"` |
| 背景色 | `background` | `background` | `Background` | 默认空串，沿用图表背景。非空时覆盖 `option.backgroundColor`，如 `"#ffffff"` |

宽和高各为 1～32768，且宽乘高不得超过 16,777,216。4096×4096 可以提交，8192×4096 会超限。option 编码为 UTF-8 后最多 8 MiB。即使输出 PNG 或 SVG，质量参数也必须通过校验。Go 的宽、高、质量和超时字段为零时使用默认值。

| 用途 | Java 格式 | Python 格式 | Go 格式 | HTTP Content-Type |
|---|---|---|---|---|
| 透明背景或无损位图 | `ImageFormat.PNG` | `"png"` | `"png"` | `image/png` |
| 有损位图，透明处铺白 | `ImageFormat.JPEG` | `"jpeg"` | `"jpeg"` 或 `"jpg"` | `image/jpeg` |
| 矢量图，UTF-8 文本 | `ImageFormat.SVG` | `"svg"` | `"svg"` | `image/svg+xml` |

HTTP 接口可直接返回图片字节，设置对应的 Content-Type。SVG 文本输出前按 UTF-8 编码。SDK 的文件保存接口由调用者指定路径，父目录需要存在，重复使用相同文件名会覆盖原文件。请勿用未经校验的外部输入决定输出路径。

## 服务部署参数

| 含义 | Java 构造参数顺序 | Python Engine | Go Config | 缺省值 |
|---|---|---|---|---|
| 原生工作线程 | 1. `workers` | `workers` | `Workers` | 0 自动选择，最多自动启用 4 个。手动可设 1～64 |
| 等待位置 | 2. `capacity` | `queue` | `Queue` | 256，范围 1～65536 |
| 单个 JS 堆上限 | 3. `memoryMiB` | `memory_mib` | `MemoryMiB` | 128 MiB，范围 16～4096 |
| 额外字体目录 | 4. `fonts` | `fonts` | `Fonts` | 空串，使用系统字体。非空时目录必须存在 |

- **启动时**创建并复用一个引擎，预热实际会使用的模式。预热加载脚本，第一次位图渲染还可能扫描字体。需要稳定首张 PNG 延迟时，可用真实字体和模板先渲染一张小图。
- **处理请求时**让业务线程共享引擎。多个引擎或多个服务进程各有一套工作线程和内存开销。批量 API 用于顺序导出，并行出图需要多个并发调用。每个工作线程可分别缓存普通 JSON 和可信 JS 两个运行时。堆上限不含宿主副本、队列、字体、位图和编码缓冲。
- **达到容量时**等待区受位置数和 64 MiB 输入总字节数双重限制。任一超限均可能返回 Busy。为服务设置上游并发上限和总时间预算，避免无休止重试。
- **关闭时**先停止接单并等待业务请求结束，再关闭独立引擎。超时或取消后，底层原生绘制和编码可能仍在收尾，关闭可能需要等待。

## 错误码和常见问题

Java 读取 `RenderException.getCode()`，Python 读取 `RenderError.code`，Go 用 `errors.As` 取出 `*echarts.Error` 后读取 `Code`。本地参数检查、文件读写和 Go 上下文取消有各自的异常或错误类型。

| 码 | 含义 | 建议操作 |
|---|---|---|
| 1 | Invalid | 检查 JSON 根对象、转义、字节数、尺寸、主题和字体目录。合法 JSON 仍可能因图表配置不完整返回 2 |
| 2 | Script | 检查必需的坐标轴、字段、函数语法和遗留的 Promise 回调 |
| 3 | Timeout | 检查排队时长、冷启动和图表复杂度。将预热移到服务启动阶段 |
| 4 | Busy | 检查并发数、单个配置大小、等待位置和字节预算。优先限流 |
| 5 | Closed | 关闭的实例不能继续调用。检查共享对象的生命周期 |
| 6 | Raster | 先尝试 SVG，区分图表生成与位图编码问题 |
| 7 | Internal | 记录脱敏模板、平台、版本和复现步骤，避免记录含业务数据的完整配置 |

**中文缺字或排版变化**　确认服务进程能访问含中文字形的字体。可在部署镜像中提供 Noto Sans CJK SC，或将字体文件放入自定义字体目录，同时在 option 中设置 `"textStyle":{"fontFamily":"Noto Sans CJK SC"}`。字体目录应传目录路径，`fontFamily` 使用字体家族名。SVG 的显示效果还受查看端字体影响。

**浏览器里正常，服务端没有效果**　当前使用静态 SVG SSR。DOM、WebGL、鼠标交互、动画帧和异步加载无法直接移植。函数需要实际参与静态布局，例如使用 `series.label.formatter`，悬浮提示不会自动显示。位图路径不加载外部图片。外部输入生成的 SVG 可能保留资源引用，在网页中展示时要考虑隔离。

[更多架构与内存说明](../architecture.md) · [性能复测](../optimization.md) · [运行回归测试](../testing.md)
