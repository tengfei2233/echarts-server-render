# Java 2.0 → 3.0 迁移

Java 依赖从 `io.github.tengfei2233:echarts4java:2.0.0` 迁移到 `io.github.tengfei2233:echarts-server-render:3.0.0`。请同时替换 artifactId 与版本号，并移除旧依赖。新版本见 [Maven 和 Gradle 配置](sdk/java.md#2-加入已有工程)。

**3.0 是破坏性升级。** 不包含 com.tengfei2233.Echarts、EchartsUtil、旧 JNI 导出或二进制兼容层。不要将旧版 win.dll 或 linux.so 加入 3.0 的运行路径。原应用可以保留 2.0 依赖回退，两个版本不可混装。

| 2.0 | 3.0 |
|---|---|
| `import com.tengfei2233.EchartsUtil` | `import com.tengfei2233.echarts.ECharts` |
| `EchartsUtil.getImageByte(json)` | `ECharts.render(json)` |
| `Echarts.ImageType.PNG` | `ImageFormat.PNG` |
| `Echarts.render(w,h,"svg",json)` | `ECharts.render(json, RenderOptions.builder().width(w).height(h).format(ImageFormat.SVG).build())` |
| `Echarts.save(1280,720,path,json)` | `ECharts.save(json, Paths.get(path))` |
| 旧示例 option.txt 中的对象表达式 | `ECharts.renderTrustedJs(js, options)` |

1. 使用 JAR 3.0，替换旧包名、方法和枚举。宽高使用正整数像素，自定义尺寸的文件导出使用 `Files.write(path, ECharts.render(json, options))`。
2. 区分严格 JSON 和经过审核的 JS。不能将外部表单、URL 参数和数据库中未审核内容直接拼入脚本。不要在 JSON 解析失败时自动重试可信入口。
3. 新版统一两条位图路径，PNG 默认透明。若报表需要白底，使用 `background("#ffffff")`。ECharts 已升级至 6.1.0，默认启用 v5 主题维持布局；如需新版主题，Java 传入空字符串，Go 传入 default。
4. 通过 RenderException.getCode() 识别错误。关闭后重新调用必须创建新引擎。禁止混淆或重定位 Native 类及 RenderException 类型。
5. 升级前用实际字体和模板检查图例、轴标签、颜色、背景和导出尺寸。先在小流量环境记录错误码、排队延迟和常驻内存，再逐步扩量。回退时同时恢复 2.0 调用代码与依赖。
