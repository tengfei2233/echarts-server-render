"""从当前目录读取已审核的 sales.js，生成 sales.svg、sales.png 和 sales.jpg。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from echarts_renderer import Engine, RenderError


def main():
    option = {"title": {"text": "季度销量"}, "series": [{"type": "pie", "data": [120, 180, 150, 220]}]}
    template = Path("sales.js").read_text(encoding="utf-8")
    with Engine(workers=2, queue=32, memory_mib=128) as engine:
        engine.warmup()
        engine.warmup(trusted=True)
        # 先退出业务线程池，确保所有请求结束，然后由外层 with 关闭引擎。
        with ThreadPoolExecutor(max_workers=2) as pool:
            svg = pool.submit(engine.render_svg, option, width=960, height=540, timeout_ms=5000)
            jpg = pool.submit(engine.render_trusted_js, template, width=960, height=540,
                              format="jpeg", quality=85, background="#ffffff")
            Path("sales.svg").write_text(svg.result(), encoding="utf-8")
            Path("sales.jpg").write_bytes(jpg.result())
        engine.save(option, "sales.png")


if __name__ == "__main__":
    try:
        main()
    except RenderError as exc:
        print(f"渲染错误码 {exc.code}")
        raise
