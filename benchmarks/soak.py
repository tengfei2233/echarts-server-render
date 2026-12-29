"""Linux 持续负载测试。每次使用变化的标题检测串图，记录 RSS，超时和异常直接使任务失败。"""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import time
from echarts_renderer import Engine


def rss_kib():
    for row in Path("/proc/self/status").read_text().splitlines():
        if row.startswith("VmRSS:"):
            return int(row.split()[1])
    raise RuntimeError("Linux /proc required")


def run(seconds, workers=4, mixed_input=False):
    samples = []
    start = time.monotonic()
    done = 0
    with Engine(workers=workers) as engine, ThreadPoolExecutor(max_workers=8) as pool:
        def one(i):
            name = f"test-{i}-end"
            option = {"title": {"text": name}, "series": [{"type": "pie", "data": [1, i % 7 + 1]}]}
            fmt = ["svg", "png", "jpeg"][i % 3]
            if mixed_input and i % 2:
                # 可信模板中的动态内容仍通过 JSON 序列化。使用同步回调覆盖函数调用路径。
                text = json.dumps(option)
                js = "(()=>{const o=" + text + ";o.series[0].label={formatter:p=>String(p.value)};return o})()"
                data = engine.render_trusted_js(js, width=640, height=360, format=fmt)
            else:
                data = engine.render(option, width=640, height=360, format=fmt)
            if fmt == "svg":
                assert name.encode() in data
            else:
                assert data.startswith(b"\x89PNG" if fmt == "png" else b"\xff\xd8")
        while time.monotonic() - start < seconds:
            list(pool.map(one, range(done, done + 128)))
            done += 128
            elapsed = time.monotonic() - start
            if not samples or elapsed - samples[-1][0] >= 10:
                samples.append((elapsed, rss_kib()))
                print(json.dumps({"seconds": round(elapsed), "total": done, "rss_kib": samples[-1][1]}), flush=True)
    # 长测比较预热后的前、后两段低水位，避免把瞬时 GC 高峰误判为持续增长。
    if len(samples) >= 60:
        growth = min(v for _, v in samples[-12:]) - min(v for _, v in samples[12:24])
        print("low-water growth KiB", growth)
        if growth > 64 * 1024:
            raise RuntimeError(f"RSS low-water growth {growth} KiB > 64 MiB")
    print("completed", done)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--mixed-input", action="store_true", help="交替使用普通 JSON 和可信 JS")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run(args.seconds, args.workers, args.mixed_input)
