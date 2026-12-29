import com.tengfei2233.echarts.Engine;
import com.tengfei2233.echarts.ImageFormat;
import com.tengfei2233.echarts.RenderException;
import com.tengfei2233.echarts.RenderOptions;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

/** 从当前目录读取已审核的 sales.js，生成 sales.svg、sales.png 和 sales.jpg。 */
public final class Report {
    public static void main(String[] args) throws Exception {
        String json = "{\"title\":{\"text\":\"季度销量\"},\"series\":[{\"type\":\"pie\",\"data\":[120,180,150,220]}]}";
        String template = new String(Files.readAllBytes(Paths.get("sales.js")), StandardCharsets.UTF_8);
        RenderOptions svg = RenderOptions.builder().width(960).height(540)
                .format(ImageFormat.SVG).timeoutMs(5000).build();
        RenderOptions jpeg = RenderOptions.builder().width(960).height(540)
                .format(ImageFormat.JPEG).quality(85).background("#ffffff").build();

        // 服务中在启动时创建并预热，关闭前等待业务线程结束。
        try (Engine engine = new Engine(2, 32, 128, "")) {
            engine.warmup(false);
            engine.warmup(true);
            ExecutorService pool = Executors.newFixedThreadPool(2);
            try {
                // invokeAll 等待两个调用结束，结果顺序与输入一致。
                List<Future<byte[]>> files = pool.invokeAll(Arrays.asList(
                        () -> engine.render(json, svg),
                        () -> engine.renderTrustedJs(template, jpeg)
                ));
                Files.write(Paths.get("sales.svg"), files.get(0).get());
                Files.write(Paths.get("sales.jpg"), files.get(1).get());
            } finally {
                pool.shutdown();
            }
            // 这里使用 PNG 默认尺寸，按后缀选取编码。
            engine.save(json, Paths.get("sales.png"));
        } catch (RenderException ex) {
            System.err.println("渲染错误码 " + ex.getCode());
            throw ex;
        } catch (java.util.concurrent.ExecutionException ex) {
            // Future.get 会包装工作线程抛出的异常。
            if (ex.getCause() instanceof RenderException) {
                System.err.println("渲染错误码 " + ((RenderException) ex.getCause()).getCode());
            }
            throw ex;
        }
    }
}
