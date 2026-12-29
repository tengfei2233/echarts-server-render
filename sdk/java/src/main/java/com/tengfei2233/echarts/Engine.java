package com.tengfei2233.echarts;

import java.nio.charset.StandardCharsets;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Objects;


/**
 * 线程安全的进程内引擎。多个调用线程可以共享一个实例。
 * 自建引擎应配合 try-with-resources 使用，避免闲置工作线程长期持有运行时。
 */
public final class Engine implements AutoCloseable {
    private static final RenderOptions DEFAULT = RenderOptions.builder().build();
    private final NativeCleanup.Handle handle;

    /** 自动选择线程数，队列容量 256，单个 JS 堆上限 128 MiB。 */
    public Engine() { this(0, 256, 128, ""); }

    /**
     * @param workers 工作线程数，0 表示根据 CPU 自动选择，最多自动启用 4 个
     * @param capacity 等待队列最大任务数
     * @param memoryMiB 单个 JS 运行时内存限制，不包含位图
     * @param fonts 额外字体目录，空字符串使用系统字体
     */
    public Engine(int workers, int capacity, int memoryMiB, String fonts) {
        this(workers, capacity, memoryMiB, fonts, false);
    }

    // 共享实例由 ECharts.shutdown 或 JNI_OnUnload 负责释放。若为它注册清理动作，
    // 清理动作可能通过类加载器间接持有静态实例，阻止容器热部署。
    Engine(int workers, int capacity, int memoryMiB, String fonts, boolean shared) {
        long id = Native.create(workers, capacity, memoryMiB, Objects.requireNonNull(fonts));
        handle = shared ? new NativeCleanup.Handle(id) : NativeCleanup.track(this, id);
    }

    /** 等待所有工作线程加载指定模式。两个模式可分别预热。 */
    public void warmup(boolean trusted) {
        Native.warmupWithOwner(handle.get(), this, trusted);
    }

    private byte[] execute(String text, RenderOptions o, boolean trusted) {
        long id = handle.get();
        if (text.length() > 8 * 1024 * 1024) throw new RenderException("1:option too large");
        // this 作为 JNI 局部引用保持可达，防止调用中途 Cleaner 提前注销句柄。
        return Native.renderWithOwner(id, this, text.getBytes(StandardCharsets.UTF_8), o.width, o.height,
                o.format.name().toLowerCase(Locale.ROOT), trusted, o.timeoutMs, o.quality, o.theme, o.background);
    }

    /** 只接受 JSON，失败时抛出 RenderException。 */
    public byte[] render(String json) { return render(json, DEFAULT); }
    public byte[] render(String json, RenderOptions options) { return execute(json, options, false); }

    /** 授权执行可信 JS 对象表达式，不能接收未经审核的外部代码。 */
    public byte[] renderTrustedJs(String js) { return renderTrustedJs(js, DEFAULT); }
    public byte[] renderTrustedJs(String js, RenderOptions options) { return execute(js, options, true); }

    /** 直接获取默认尺寸的 SVG 文本。 */
    public String renderSvg(String json) {
        return new String(render(json, RenderOptions.builder().format(ImageFormat.SVG).build()), StandardCharsets.UTF_8);
    }

    /** 串行提交并按原顺序返回，首个失败会中止本批。并发调用可由应用线程池调度。 */
    public List<byte[]> renderBatch(Iterable<String> options, RenderOptions settings) {
        List<byte[]> images = new ArrayList<>();
        for (String option : options) images.add(render(option, settings));
        return images;
    }

    /** 按路径后缀推断图片格式，将默认尺寸的成品写入调用方指定的文件。 */
    public void save(String json, Path path) throws IOException {
        String name = path.getFileName().toString();
        int dot = name.lastIndexOf('.');
        if (dot < 0) throw new IllegalArgumentException("Expected file extension");
        String ext = name.substring(dot + 1).toUpperCase(Locale.ROOT);
        ImageFormat format = ImageFormat.valueOf("JPG".equals(ext) ? "JPEG" : ext);
        Files.write(path, render(json, RenderOptions.builder().format(format).build()));
    }

    /** 幂等关闭。原生句柄表确保尚在执行的调用不会访问已释放内存。 */
    @Override public void close() {
        handle.run();
    }
}
