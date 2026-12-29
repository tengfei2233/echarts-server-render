package com.tengfei2233.echarts;

import java.io.IOException;
import java.nio.file.Path;
import java.util.List;

/** 默认引擎入口。按需初始化，可由容器的停止回调释放。 */
public final class ECharts {
    private ECharts() {}
    private static Engine shared;

    private static synchronized Engine engine() {
        if (shared == null) shared = new Engine(0, 256, 128, "", true);
        return shared;
    }

    /** 服务停止时主动释放。无需注册会长期持有应用类加载器的 JVM shutdown hook。 */
    public static void shutdown() {
        Engine old;
        synchronized (ECharts.class) {
            old = shared;
            shared = null;
        }
        if (old != null) old.close();
    }

    public static void warmup(boolean trusted) { engine().warmup(trusted); }

    /** 渲染严格 JSON，默认返回 1280×720 PNG。 */
    public static byte[] render(String json) { return engine().render(json); }
    public static byte[] render(String json, RenderOptions options) { return engine().render(json, options); }
    /** 仅用于经过审核的 JavaScript 对象表达式。 */
    public static byte[] renderTrustedJs(String js) { return engine().renderTrustedJs(js); }
    public static byte[] renderTrustedJs(String js, RenderOptions options) {
        return engine().renderTrustedJs(js, options);
    }
    public static String renderSvg(String json) { return engine().renderSvg(json); }
    public static void save(String json, Path file) throws IOException { engine().save(json, file); }
    public static List<byte[]> renderBatch(Iterable<String> json, RenderOptions options) {
        return engine().renderBatch(json, options);
    }
}
