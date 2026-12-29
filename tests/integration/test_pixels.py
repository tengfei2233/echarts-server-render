"""可选的端到端像素测试。Pillow 只用于测试，不是运行 SDK 所需的依赖。"""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import pytest
from echarts_renderer import Engine

Image = pytest.importorskip("PIL.Image")


def test_concurrent_pixel_identity():
    with Engine(workers=4) as engine, ThreadPoolExecutor(16) as pool:
        def one(i):
            # 三通道各 8 档，颜色码最小间距 32，允许 JPEG 的量化误差。
            color = tuple(16 + 32 * ((i >> shift) & 7) for shift in (0, 3, 6))
            fmt = ("png", "jpeg")[i % 2]
            data = engine.render({"title": {"text": str(i)}},
                                 format=fmt, width=160, height=96,
                                 background="#%02x%02x%02x" % color)
            with Image.open(BytesIO(data)) as image:
                assert image.format.lower() == fmt
                assert image.size == (160, 96)
                actual = image.convert("RGB").getpixel((150, 85))
                tolerance = 0 if fmt == "png" else 5
                assert max(abs(a - b) for a, b in zip(color, actual)) <= tolerance
        list(pool.map(one, range(256)))
