"""从安装后的 Wheel 执行，确保发布包中包含原生库。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import pytest
from echarts_renderer import Engine, RenderError, render, render_svg, render_trusted_js, render_batch, save

F = Path(__file__).parents[1] / "fixtures"
JS = (F / "gradient.js").read_text(encoding="utf8")
OPTION = {"title": {"text": "销量"}, "series": [{"type": "pie", "data": [11, 22]}]}


@pytest.mark.parametrize("fmt,magic", [("png", b"\x89PNG"), ("jpeg", b"\xff\xd8"), ("svg", b"<svg")])
def test_formats(fmt, magic, tmp_path):
    # 实际调用二进制绑定，验证文件格式而非仅检查字节长度。
    data = render(OPTION, format=fmt, width=555, height=333)
    assert data.startswith(magic)
    if fmt == "png":
        assert int.from_bytes(data[16:20], "big") == 555
    path = tmp_path / ("中文." + fmt)
    save(OPTION, path)
    assert path.read_bytes().startswith(magic)


def test_trust_boundary_and_recovery():
    with Engine(workers=1) as engine:
        with pytest.raises(RenderError) as err:
            engine.render(JS)
        assert err.value.code == 1
        assert b"linearGradient" in engine.render_trusted_js(JS, format="svg")
        with pytest.raises(RenderError) as err:
            engine.render_trusted_js("{series:[}")
        assert err.value.code == 2
        assert "销量" in engine.render_svg(OPTION)
    with pytest.raises(RenderError) as err:
        engine.render(OPTION)
    assert err.value.code == 5


def test_concurrency():
    def job(i):
        title = f"图-{i}-end"
        return title in render_svg({"title": {"text": title}})
    with ThreadPoolExecutor(max_workers=16) as pool:
        assert all(pool.map(job, range(100)))


def test_batch_and_bounds():
    assert len(render_batch([OPTION, OPTION], format="svg")) == 2
    with pytest.raises(RenderError):
        render(OPTION, width=32768, height=32768)
    with pytest.raises(ValueError):
        render(OPTION, height=-1)
    assert b"value-42" in render_trusted_js(
        "{series:[{type:'pie',label:{formatter:function(p){return 'value-'+p.value}},data:[42]}]}",
        format="svg")


def test_no_child_process_or_workdir_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    children = Path(f"/proc/self/task/{os.getpid()}/children")
    before = children.read_text() if children.exists() else None
    with Engine(workers=2) as e:
        assert e.render_svg(OPTION)
        if children.exists():
            assert before == children.read_text()
    assert list(tmp_path.iterdir()) == []


def test_chart_families_and_font_configuration():
    import json
    cases = json.loads((F / "charts.json").read_text(encoding="utf-8"))
    with Engine(fonts=F) as engine:
        for name, option in cases.items():
            svg = engine.render_svg(option)
            assert "<path" in svg and "</svg>" in svg, name
            assert len(engine.render(option, width=640, height=360)) > 1000, name
    with pytest.raises(RenderError):
        Engine(fonts=F / "does-not-exist")


def test_preheat_async_rejection_and_recovery():
    with Engine(workers=1, memory_mib=32) as e:
        e.warmup()
        e.warmup(trusted=True)
        for _ in range(3):
            with pytest.raises(RenderError, match="async") as ex:
                e.render_trusted_js(
                    "(()=>{const a=new Array(8192).fill(1);"
                    "Promise.resolve().then(()=>a.length);return {}})()", format="svg")
            assert ex.value.code == 2
            assert "销量" in e.render_svg(OPTION)
            assert b"linearGradient" in e.render_trusted_js(JS, format="svg")
    with pytest.raises(RenderError) as ex:
        e.warmup()
    assert ex.value.code == 5


def test_unclosed_native_handle_reclaimed():
    import gc
    import weakref
    import echarts_renderer as sdk
    engine = Engine(workers=1)
    engine.warmup()
    handle = engine._handle
    ref = weakref.ref(engine)
    del engine
    gc.collect()
    assert ref() is None
    # 验证句柄也已从 Rust 表中消失，不能只检查 Python 对象是否被回收。
    with pytest.raises(RenderError) as ex:
        sdk._call(sdk._lib.esr_warmup, handle, 0)
    assert ex.value.code == 5


def test_concurrent_close_and_submit():
    from threading import Barrier
    with ThreadPoolExecutor(max_workers=12) as pool:
        for _ in range(4):
            e = Engine(workers=2)
            e.warmup()
            start = Barrier(12)

            def race(i):
                start.wait()
                if i >= 10:
                    e.close()
                    return
                name = f"close-test-{i}-end"
                try:
                    assert name in e.render_svg({"title": {"text": name}})
                except RenderError as ex:
                    assert ex.code == 5
            list(pool.map(race, range(12)))
            with pytest.raises(RenderError) as ex:
                e.render_svg(OPTION)
            assert ex.value.code == 5
