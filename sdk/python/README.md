# echarts-server-render

在 Python 3.10+ 进程中生成 PNG、JPEG 或 SVG。支持 Linux x86_64（glibc 2.17+）和 Windows x86_64。无需安装浏览器或启动服务。

```python
from echarts_renderer import save

save({"series": [{"type": "pie", "data": [120, 180, 150]}]}, "sales.png")
```

[查看安装说明、并发渲染和可信 JavaScript 示例](https://github.com/tengfei2233/echarts-server-render/blob/main/docs/sdk/python.md)
