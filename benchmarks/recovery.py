"""Linux 错误恢复回归。交替触发遗留微任务和正常渲染，观察低堆限制下的行为。"""
import argparse
import gc
import json
from pathlib import Path
import time

from echarts_renderer import Engine, RenderError

PENDING = """(()=>{
    const a = new Array(8192).fill(1);
    Promise.resolve().then(()=>a.length);
    return {title:{text:"pending"}};
})()"""


def workers():
    count = 0
    for name in Path("/proc/self/task").glob("*/comm"):
        try:
            count += name.read_text().startswith("esr-")
        except FileNotFoundError:
            pass  # 计数时恰好退出的线程
    return count


def sample(i):
    status = Path("/proc/self/status").read_text()
    rss = int(status.split("VmRSS:")[1].split()[0])
    print(json.dumps(dict(iteration=i, rss_kib=rss, workers=workers())), flush=True)
    return rss


def run(cycles):
    start = workers()
    samples = []
    with Engine(workers=1, memory_mib=32) as engine:
        engine.warmup()
        engine.warmup(trusted=True)
        for i in range(1, cycles + 1):
            try:
                engine.render_trusted_js(PENDING, format="svg")
            except RenderError as ex:
                assert ex.code == 2 and "async" in str(ex)
            else:
                raise AssertionError("pending job accepted")
            title = f"recovered-{i}-end"
            assert title in engine.render_svg({"title": {"text": title}})
            assert b"ready" in engine.render_trusted_js("{title:{text:'ready'}}", format="svg")
            if i == 1 or i % 10 == 0:
                samples.append(sample(i))
    gc.collect()
    time.sleep(.1)
    sample("closed")
    assert workers() == start, "worker still running after close"
    if len(samples) >= 20:
        assert min(samples[-5:]) - min(samples[5:10]) < 16 * 1024, "growing RSS after recovery"
    print("completed", cycles)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cycles", type=int, default=300)
    run(cli.parse_args().cycles)
