"""同一脚本分别加载优化前后的 Linux Wheel。用变化的标题和数据测试真实渲染。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import statistics
import time
from echarts_renderer import Engine


def rss():
    with open("/proc/self/status", encoding="utf-8") as f:
        return int(f.read().split("VmRSS:")[1].split()[0])


def run(case, workers, clients, count):
    gradient = (Path(__file__).parents[1] / "tests/fixtures/gradient.js").read_text(encoding="utf-8")
    with Engine(workers=workers) as engine, ThreadPoolExecutor(max_workers=clients) as pool:
        def draw(i):
            title = f"test-{i}-end"
            fmt = "svg"
            trusted = case == "alternate" and i % 2
            if case == "gradient":
                option = gradient.replace("Gradient Stacked Area Chart", title).replace("[140,", f"[{100+i%100},")
                trusted = True
            else:
                option = json.dumps({"title": {"text": title},
                                     "series": [{"type": "pie", "data": [i % 11 + 1, 3]}]})
            if case in ("formats", "gradient"):
                fmt = ("svg", "png", "jpeg")[i % 3]
            render = engine.render_trusted_js if trusted else engine.render
            start = time.perf_counter()
            data = render(option, format=fmt, width=640, height=360)
            elapsed = (time.perf_counter() - start) * 1000
            if fmt == "svg":
                assert title.encode() in data
            else:
                assert data.startswith(b"\x89PNG" if fmt == "png" else b"\xff\xd8")
            return elapsed

        # 保持旧版兼容，两侧使用相同格式和次数预热。每个调用的延迟包含原生队列等待。
        list(pool.map(draw, range(-max(16, clients * 2), 0)))
        mem = rss()
        start = time.perf_counter()
        values = sorted(pool.map(draw, range(count)))
        elapsed = time.perf_counter() - start
        print(json.dumps(dict(case=case, workers=workers, clients=clients, count=count,
                              rate=round(count / elapsed, 2),
                              p50_ms=round(statistics.median(values), 2),
                              p95_ms=round(values[math.ceil(count * .95) - 1], 2),
                              p99_ms=round(values[math.ceil(count * .99) - 1], 2),
                              rss_warm_kib=mem, rss_end_kib=rss())), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", choices=("json", "alternate", "formats", "gradient"))
    cli.add_argument("--count", type=int, default=256)
    cli.add_argument("--workers", type=int, default=4)
    cli.add_argument("--clients", type=int, default=8)
    args = cli.parse_args()
    if min(args.workers, args.count, args.clients) <= 0:
        cli.error("workers, count and clients must be positive")
    run(args.case, args.workers, args.clients, args.count)
