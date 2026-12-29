"""进程内 ECharts 渲染。只对自己控制的代码使用 render_trusted_js。"""
import weakref
import ctypes as c
import json
import os
import sys
import threading
from pathlib import Path

__all__ = ["Engine", "RenderError", "render", "render_svg", "render_trusted_js", "save", "render_batch"]


class RenderError(RuntimeError):
    """code 与公共 C ABI 错误码一致，便于上层区分配置错误、超时和队列已满。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class _Buffer(c.Structure):
    _fields_ = [("data", c.c_void_p), ("len", c.c_size_t)]


_u, _id, _s, _out = c.c_uint32, c.c_uint64, c.c_char_p, c.POINTER(_Buffer)
# CDLL 在进入原生函数时释放 GIL，允许多个 Python 线程同时提交请求。
_lib = c.CDLL(str(Path(__file__).with_name("esr.dll" if sys.platform == "win32" else "libesr.so")))
_lib.esr_abi_version.restype = _u
if _lib.esr_abi_version() != 1:
    raise ImportError("incompatible esr ABI")
_lib.esr_create.argtypes = [_u, _u, _u, _s, c.POINTER(_id), _out]
_lib.esr_render.argtypes = [_id, _s, c.c_size_t, _u, _u, _u, _u, _u, _u, _s, _s, _out]
_lib.esr_warmup.argtypes = [_id, _u, _out]
_lib.esr_free.argtypes = [_out]
_lib.esr_destroy.argtypes = [_id]
_lib.esr_free.restype = _lib.esr_destroy.restype = None


def _call(func, *args):
    """跨 ABI 返回的内存只由 Rust 释放，即使解码或复制失败也必须归还。"""
    result = _Buffer()
    try:
        code = func(*args, c.byref(result))
        data = c.string_at(result.data, result.len) if result.len else b""
        if code:
            raise RenderError(code, data.decode("utf-8", errors="replace"))
        return data
    finally:
        _lib.esr_free(c.byref(result))


def _number(n):
    if type(n) is not int or not 0 <= n <= 0xffffffff:
        raise ValueError("expected a non-negative 32-bit integer")
    return n


def _utf8(s):
    if not isinstance(s, str) or "\x00" in s:
        raise ValueError("expected text without NUL")
    return s.encode("utf-8")


def _release(pid, handle):
    # 只捕获标量，不能把绑定方法交给 finalizer，否则它会反向持有 Engine。
    # fork 后也不能销毁从父进程继承、已经失去工作线程的句柄。
    if pid == os.getpid():
        _lib.esr_destroy(handle)


class Engine:
    """可并发使用。建议使用 with 管理独立引擎，避免频繁建立线程和扫描字体。"""

    def __init__(self, workers=0, queue=256, memory_mib=128, fonts=""):
        handle = _id()
        _call(_lib.esr_create, _number(workers), _number(queue), _number(memory_mib),
              _utf8(str(fonts)), c.byref(handle))
        self._handle = handle.value
        self._pid = os.getpid()
        self._finalizer = weakref.finalize(self, _release, self._pid, self._handle)

    def warmup(self, trusted=False):
        """同步预热所有工作线程的指定模式，建议在服务就绪前调用。"""
        if self._pid != os.getpid():
            raise RuntimeError("create the engine after fork")
        _call(_lib.esr_warmup, self._handle, int(trusted))

    def _render(self, option, trusted, *, width=1280, height=720, format="png",
                timeout_ms=10000, quality=90, theme="v5", background=""):
        if self._pid != os.getpid():
            raise RuntimeError("create the engine after fork")
        fmt = {"png": 0, "jpeg": 1, "svg": 2}.get(format)
        if fmt is None:
            raise ValueError("format must be png, jpeg or svg")
        if not trusted and isinstance(option, dict):
            option = json.dumps(option, ensure_ascii=False, allow_nan=False)
        if isinstance(option, str) and len(option) > 8 << 20:
            raise RenderError(1, "option too large")
        data = _utf8(option)
        return _call(_lib.esr_render, self._handle, data, len(data), _number(width),
                     _number(height), fmt, int(trusted), _number(timeout_ms),
                     _number(quality), _utf8(theme), _utf8(background))

    def render(self, option, **kwargs):
        """将 dict 或严格 JSON 字符串渲染为 bytes，默认 1280×720 PNG。"""
        return self._render(option, False, **kwargs)

    def render_trusted_js(self, expression, **kwargs):
        """执行可信对象表达式，支持 formatter 和渐变构造函数。禁止传入外部脚本。"""
        return self._render(expression, True, **kwargs)

    def render_svg(self, option, **kwargs):
        """将 SVG 按 UTF-8 解码为字符串。"""
        return self.render(option, format="svg", **kwargs).decode("utf-8")

    def save(self, option, path, **kwargs):
        """根据文件后缀编码并写入文件，可使用 .jpg 或 .jpeg。"""
        path = Path(path)
        suffix = path.suffix.lower()[1:]
        path.write_bytes(self.render(option, format="jpeg" if suffix == "jpg" else suffix, **kwargs))

    def render_batch(self, options, **kwargs):
        """按输入顺序返回结果，逐项提交以限制额外排队和内存占用。"""
        return [self.render(option, **kwargs) for option in options]

    def close(self):
        """关闭后拒绝新任务；已进入原生层的任务持有独立的引用。"""
        if self._handle and self._pid == os.getpid():
            self._handle = 0
            # finalize 本身是一次性的，显式 close 与回收兜底共享同一路径。
            self._finalizer()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


_default = None
_lock = threading.Lock()


def _engine():
    global _default
    with _lock:
        if _default is None:
            _default = Engine()
        return _default


def render(option, **kwargs):
    return _engine().render(option, **kwargs)


def render_trusted_js(expression, **kwargs):
    return _engine().render_trusted_js(expression, **kwargs)


def render_svg(option, **kwargs):
    return _engine().render_svg(option, **kwargs)


def render_batch(options, **kwargs):
    return _engine().render_batch(options, **kwargs)


def save(option, path, **kwargs):
    return _engine().save(option, path, **kwargs)
