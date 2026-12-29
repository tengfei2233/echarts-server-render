# Python SDK 使用指南

[返回首页](../../README.md) · [完整示例](../../examples/reports/report.py) · [参数与错误码](options.md)

使用 Python 3.10 及以上版本，选择 x86_64 Linux 或 Windows 对应的 Wheel。发行包名是 `echarts-server-render`，导入名是 `echarts_renderer`。日常出图不需要 Pillow、Node.js 或浏览器。

## 1. 安装

正式发布后在虚拟环境中从 PyPI 安装。pip 会选取当前操作系统的 Wheel。

```bash
python -m pip install --only-binary=:all: echarts-server-render==3.0.0
```

### 本地安装

在项目虚拟环境中执行与平台匹配的一条命令。假定你把发行包放在当前目录的 `dist/` 下。

**Linux x86_64，glibc 2.17+**

```bash
python -m pip install --no-index dist/echarts_server_render-3.0.0-py3-none-manylinux_2_17_x86_64.whl
```

**Windows x86_64，PowerShell**

```powershell
python -m pip install --no-index .\dist\echarts_server_render-3.0.0-py3-none-win_amd64.whl
```

如果自行从源码打包，文件名可能是 `linux_x86_64`。按实际生成的文件名安装。验证当前解释器使用的模块路径可运行 `python -c "import echarts_renderer as esr; print(esr.__file__)"`。

## 2. 生成第一张图

保存为 `sales.py`，运行 `python sales.py`。这里直接传入字典，也可传入从文件或请求中读取的 JSON 字符串。

```python
from pathlib import Path
from echarts_renderer import render, render_svg, save

option = {
    "title": {"text": "季度销量"},
    "series": [{"type": "pie", "data": [120, 180, 150, 220]}],
}

png = render(option)
Path("sales.png").write_bytes(png)
svg = render_svg(option, width=960, height=540)
Path("sales.svg").write_text(svg, encoding="utf-8")
save(option, "sales.jpg", width=960, height=540, quality=85, background="#ffffff")
```

这段代码生成 1280×720 的 PNG、960×540 的 SVG 和 JPEG。若只需给 HTTP 客户端返回图片，直接使用 `png` 作为响应体并设置 `Content-Type: image/png`，无需先落盘。

| 常用调用 | 返回值及说明 |
|---|---|
| `render(option, **kwargs)` | `bytes`，默认 PNG。`format="svg"` 仍返回字节 |
| `render_svg(option, **kwargs)` | UTF-8 解码后的 `str`，可调宽高，不要再传 `format` |
| `save(option, path, **kwargs)` | 返回 `None`，支持字符串或 `Path`，自动推断文件后缀，不要再传 `format` |
| `render_batch(options, **kwargs)` | `list[bytes]`，保留输入顺序，逐项提交，首个错误中止本批 |
| `render_trusted_js(expression, **kwargs)` | `bytes`，供含函数和渐变的受控表达式使用 |

这些调用也都可以在 `Engine` 实例上使用。单次渲染可传 `width`、`height`、`format`、`quality`、`timeout_ms`、`theme`、`background`，均使用关键字参数，详见[参数表](options.md)。例如 `format="jpeg"` 可用，`format="jpg"` 会抛出 `ValueError`，但 `save` 允许文件名以 `.jpg` 结尾。

## 3. 批量与并发

模块级函数复用默认引擎。需要控制线程、队列、内存、字体或预热时，创建独立实例。以下代码可追加到第二节的脚本中，实际服务建议统一使用一种引擎入口。

```python
from concurrent.futures import ThreadPoolExecutor
from echarts_renderer import Engine

with Engine(workers=2, queue=32, memory_mib=128, fonts="") as engine:
    engine.warmup()  # 只预热普通 JSON
    charts = [dict(option, title={"text": f"门店 {i}"}) for i in range(8)]
    images = engine.render_batch(charts, width=640, height=360)

    # 用同一个引擎并发出图，先结束调用线程，再关闭引擎。
    with ThreadPoolExecutor(max_workers=4) as pool:
        texts = list(pool.map(engine.render_svg, charts))
    assert len(images) == len(texts) == 8
```

- `workers` 指原生渲染线程数，`max_workers` 指 Python 调用线程数。`queue` 控制等待位置，`memory_mib` 限制每个 JS 运行时，`fonts` 是额外字体目录。
- 长期运行的服务可在工作进程启动后创建并预热引擎，在关闭时调用 `engine.close()`。使用 fork 时，不要在父进程中提前调用模块级渲染函数或创建引擎。
- 对于超大批次，按业务可承受的内存分块处理并及时写出。批量方法会在返回前保留整批图片字节。

## 4. 函数和渐变

将 [sales.js](../../examples/reports/sales.js) 放在工作目录。只加载自己审核的模板，不能把外部输入直接交给可信入口。

```python
from pathlib import Path
from echarts_renderer import Engine

js = Path("sales.js").read_text(encoding="utf-8")
with Engine(workers=2) as engine:
    engine.warmup(trusted=True)
    jpg = engine.render_trusted_js(js, format="jpeg", quality=85, width=960, height=540)
    Path("gradient.jpg").write_bytes(jpg)
```

从仓库根目录运行[并发导出示例](../../examples/reports/report.py)可生成三种格式。下面的命令假设已经激活安装好 Wheel 的虚拟环境。

```bash
mkdir -p build/python
cp examples/reports/sales.js build/python/
(cd build/python && python ../../examples/reports/report.py)
```

## 5. 处理错误

```python
from echarts_renderer import RenderError, render

try:
    data = render('{"series":[]}', format="png", timeout_ms=5000)
except RenderError as exc:
    if exc.code == 3:
        raise TimeoutError("渲染超时") from exc
    if exc.code == 4:
        raise RuntimeError("等待队列已满，请稍后再试") from exc
    raise
```

原生错误通过 `RenderError.code` 区分。Python 参数类型、非法格式或含 NaN 的字典还可能引发 `ValueError` 或 `TypeError`。文件写入失败会抛出 `OSError`。遇到 `ModuleNotFoundError` 先确认安装与运行使用同一个解释器。出现平台不匹配时检查 CPU 架构、解释器位数和 Wheel 标签。
