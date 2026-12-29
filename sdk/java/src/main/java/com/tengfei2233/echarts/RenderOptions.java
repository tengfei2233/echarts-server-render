package com.tengfei2233.echarts;

import java.util.Objects;

/** 不可变的单次请求配置，可安全地跨线程共享。 */
public final class RenderOptions {
    final int width, height, timeoutMs, quality;
    final ImageFormat format;
    final String theme, background;

    private RenderOptions(Builder b) {
        width = b.width;
        height = b.height;
        format = Objects.requireNonNull(b.format);
        theme = Objects.requireNonNull(b.theme);
        background = Objects.requireNonNull(b.background);
        timeoutMs = b.timeoutMs;
        quality = b.quality;
    }

    public static Builder builder() { return new Builder(); }

    /** 渲染完成时才在原生入口统一校验各语言传入的参数。 */
    public static final class Builder {
        private int width = 1280, height = 720, timeoutMs = 10000, quality = 90;
        private ImageFormat format = ImageFormat.PNG;
        private String theme = "v5", background = "";

        /** 输出宽度，单位为像素。 */
        public Builder width(int value) { width = value; return this; }
        /** 输出高度，单位为像素。 */
        public Builder height(int value) { height = value; return this; }
        public Builder format(ImageFormat value) { format = value; return this; }
        /** 超时包含排队时间。 */
        public Builder timeoutMs(int value) { timeoutMs = value; return this; }
        /** JPEG 编码质量，取值 1 到 100。 */
        public Builder quality(int value) { quality = value; return this; }
        /** v5 表示兼容主题，空字符串使用当前 ECharts 的默认主题。 */
        public Builder theme(String value) { theme = value; return this; }
        /** 非空颜色会覆盖 option 中的 backgroundColor。 */
        public Builder background(String value) { background = value; return this; }
        public RenderOptions build() { return new RenderOptions(this); }
    }
}
