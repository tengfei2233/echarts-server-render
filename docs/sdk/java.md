# Java SDK 使用指南

[返回首页](../../README.md) · [完整示例](../../examples/reports/Report.java) · [参数与错误码](options.md) · [2.0 迁移](../migration.md)

支持 Java 8 及以上的 x86_64 JVM，目标平台为 Linux glibc 和 Windows。只需把配套 JAR 加入应用。JAR 已包含 JNI、QuickJS 和 ECharts。初次加载会把对应平台的原生库提取到本地缓存目录。

使用构建工具的项目可以直接跳到[依赖配置](#2-加入已有工程)，然后运行第一节的 Java 代码。

## 1. 先生成一张图

准备一个工作目录，将 `echarts-server-render-3.0.0.jar` 放入 `dist/`。将下面的完整代码保存为 `Sales.java`。如果从仓库开始，也可以直接运行 [已有示例](../../examples/Render.java)。

```java
import com.tengfei2233.echarts.ECharts;
import java.nio.file.Paths;

public class Sales {
    public static void main(String[] args) throws Exception {
        String option = "{\"title\":{\"text\":\"季度销量\"},"
            + "\"series\":[{\"type\":\"pie\",\"data\":[120,180,150,220]}]}";
        try {
            ECharts.save(option, Paths.get("sales.png"));
        } finally {
            ECharts.shutdown();
        }
    }
}
```

Linux 下运行以下命令。Windows PowerShell 的编译命令相同，运行时把 classpath 中的 `:` 换为 `;`。

```bash
javac -encoding UTF-8 -cp dist/echarts-server-render-3.0.0.jar Sales.java
java -cp ".:dist/echarts-server-render-3.0.0.jar" Sales
```

```powershell
java -cp ".;dist/echarts-server-render-3.0.0.jar" Sales
```

运行目录会出现一张 1280×720 的 `sales.png`。示例是一次性程序。在 Web 服务中应复用引擎，应用停止时再关闭它。

## 2. 加入已有工程

### Maven

正式发布后可从 Maven Central 直接解析。在应用的 `pom.xml` 的 `<dependencies>` 中加入以下依赖。其他开发机或 CI 也要能取得相同版本的 JAR。

```xml
<dependency>
    <groupId>io.github.tengfei2233</groupId>
    <artifactId>echarts-server-render</artifactId>
    <version>3.0.0</version>
</dependency>
```

### Gradle

正式发布后，已启用 Java 插件的项目可使用以下配置。

```groovy
repositories {
    mavenCentral()
}
dependencies {
    implementation("io.github.tengfei2233:echarts-server-render:3.0.0")
}
```

### 本地包接入

未发布时可从源码构建或取得配套包。Maven 可用以下命令安装本地 JAR，之后复用上面的依赖。请避免让本地同版本缓存影响正式包验证。

```bash
mvn org.apache.maven.plugins:maven-install-plugin:3.1.4:install-file -Dfile=dist/echarts-server-render-3.0.0.jar -DgroupId=io.github.tengfei2233 -DartifactId=echarts-server-render -Dversion=3.0.0 -Dpackaging=jar -DgeneratePom=true
```

Gradle 可以把 JAR 复制到应用模块的 `libs/` 目录。已使用 Java 插件的模块可在 `build.gradle` 或 `build.gradle.kts` 中加入以下配置。

```groovy
dependencies {
    implementation(files("libs/echarts-server-render-3.0.0.jar"))
}
```

## 3. 输出字节、文本和文件

以下片段使用 `import com.tengfei2233.echarts.*;` 和第一节的 `option`。普通入口接收 JSON 字符串。业务对象应先用项目已有的 JSON 序列化器转换。

```java
byte[] png = ECharts.render(option);
String svg = ECharts.renderSvg(option);

RenderOptions jpeg = RenderOptions.builder()
    .width(960).height(540)
    .format(ImageFormat.JPEG).quality(85)
    .theme("v5").background("#ffffff")
    .timeoutMs(5000).build();
byte[] bytes = ECharts.render(option, jpeg);
java.nio.file.Files.write(java.nio.file.Paths.get("sales.jpg"), bytes);

// 自定义尺寸的 SVG 也走 render，结果为 UTF-8 字节。
RenderOptions vector = RenderOptions.builder()
    .width(800).height(450).format(ImageFormat.SVG).build();
String smallSvg = new String(ECharts.render(option, vector),
    java.nio.charset.StandardCharsets.UTF_8);
```

| 目标 | 调用和返回值 |
|---|---|
| 获取图片 | `render(json)` 或 `render(json, options)` 返回 `byte[]` |
| 默认尺寸 SVG | `renderSvg(json)` 返回 `String` |
| 默认尺寸写文件 | `save(json, path)` 根据 `.png`、`.jpg`、`.jpeg`、`.svg` 选择编码 |
| 批量渲染 | `renderBatch(java.util.Arrays.asList(a, b), options)` 返回 `List<byte[]>` |
| 函数、渐变 | `renderTrustedJs(js)` 或 `renderTrustedJs(js, options)` 返回 `byte[]` |

上表的方法既可以通过 `ECharts` 静态调用，也可以通过独立的 `Engine` 实例调用。`save` 没有传入 `RenderOptions` 的重载。写文件前先创建父目录。批量请求逐项执行，遇到第一个错误就抛出异常。

## 4. 可信脚本与并发服务

假设当前目录有项目附带的 [sales.js](../../examples/reports/sales.js)。下面的代码以 UTF-8 读取渐变柱状图模板，并使用上一节的 JPEG 参数。

```java
String js = new String(java.nio.file.Files.readAllBytes(
    java.nio.file.Paths.get("sales.js")), java.nio.charset.StandardCharsets.UTF_8);
byte[] gradient = ECharts.renderTrustedJs(js, jpeg);
```

只传受控的同步表达式。外部提交的配置走 `render`。如果收到的 JSON 中有函数文本，普通入口不会执行它。

- **共享引擎**适用于默认线程与字体配置。应用启动时调用 `ECharts.warmup(false)`，需要可信脚本时再调用 `ECharts.warmup(true)`。停止接单后调用 `ECharts.shutdown()`，后续使用静态接口会创建新实例。
- **独立引擎**可设置线程、队列、堆限制和字体目录。例如 `new Engine(4, 64, 128, "/opt/fonts")`。第一个参数是工作线程数，第二个是排队上限，第三个是单个 JS 堆的 MiB 数。没有额外字体目录时传 `""`。在应用启动时创建，多个请求共享同一个实例，应用结束时调用 `close()`。
- **并发导出**可用业务线程池并发调用同一个引擎。已构建的 `RenderOptions` 可共享。避免在每个请求里创建线程池或引擎。独立实例关闭后不可再次使用。

### 运行完整示例

从仓库根目录执行，下面的程序会在 `build/java/` 生成 PNG、SVG 和带渐变的 JPEG，代码包含两个并发任务和资源释放。

```bash
mkdir -p build/java
cp examples/reports/sales.js build/java/
javac -encoding UTF-8 -cp dist/echarts-server-render-3.0.0.jar -d build/java examples/reports/Report.java
(cd build/java && java -cp ".:../../dist/echarts-server-render-3.0.0.jar" Report)
```

## 5. 处理错误

```java
try {
    byte[] result = ECharts.render(option, jpeg);
    // 可直接写入 HTTP 响应体，Content-Type 为 image/jpeg。
} catch (RenderException ex) {
    if (ex.getCode() == 4) {
        // 队列已满时交由上层限流，避免无限重试。
        throw new IllegalStateException("渲染服务繁忙", ex);
    }
    throw ex;
}
```

文件系统错误由 `IOException` 报告，非法后缀可能抛出 `IllegalArgumentException`。通过 `Future.get()` 取得结果时，检查 `ExecutionException.getCause()`。

若首次加载失败，检查 JVM 架构、JAR 内 `native/` 资源是否保留，以及缓存目录是否允许写入并加载动态库。默认路径为 `${user.home}/.cache/echarts-server-render`，可在 `java` 命令中加入 `-Decharts.cacheDir=/可写目录`。打包或混淆时保留 JNI 类名、原生方法名以及 `RenderException`。不要混用 2.0 的动态库。
