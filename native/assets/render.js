// 只生成静态图。SSR 的帧调度函数不会排队，也不会在下一张图中执行。
globalThis.setTimeout = globalThis.setInterval = () => 0;
globalThis.clearTimeout = globalThis.clearInterval = () => {};
globalThis.requestAnimationFrame = () => 0;
globalThis.cancelAnimationFrame = () => {};

globalThis.renderChart = function (text, trusted, width, height, theme, background) {
    // JSON 和表达式走互斥路径。解析失败绝不自动回退到代码执行。
    const option = trusted
        ? Function('"use strict";return (\n' + text + '\n);')()
        : JSON.parse(text);
    if (!option || typeof option !== 'object' || Array.isArray(option)) {
        throw new TypeError('option must be an object');
    }
    const chart = echarts.init(null, theme || null, { renderer: 'svg', ssr: true, width, height });
    try {
        option.animation = false;
        option.progressive = 0;
        if (background) option.backgroundColor = background;
        chart.setOption(option);
        return chart.renderToSVGString();
    } finally {
        // 运行时跨请求复用，图表对象和内部注册项必须在本次请求结束时释放。
        chart.dispose();
    }
};
