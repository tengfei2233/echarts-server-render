"""执行当前仓库的可信渐变模板，将字节数组保存为 JPEG。"""
from pathlib import Path
from echarts_renderer import render_trusted_js

js = (Path(__file__).resolve().parents[1] / "tests/fixtures/gradient.js").read_text(encoding="utf-8")
Path("area.jpeg").write_bytes(render_trusted_js(js, format="jpeg"))
