"""ctypes 不依赖 CPython ABI；Wheel 仍必须标注所包含的原生库平台。"""
from setuptools import Distribution, setup
from setuptools.command.bdist_wheel import bdist_wheel
from pathlib import Path
import sys


class NativeDistribution(Distribution):
    # install 和 bdist_wheel 必须对安装目录达成一致。只改 Wheel 标签会让
    # setuptools 把 .so 放进 .data/purelib，导致 auditwheel 拒绝该发行包。
    def has_ext_modules(self):
        return True


class NativeWheel(bdist_wheel):
    def get_tag(self):
        return "py3", "none", super().get_tag()[2]


lib = "esr.dll" if sys.platform == "win32" or "win_amd64" in sys.argv else "libesr.so"
if not (Path(__file__).parent / "echarts_renderer" / lib).is_file():
    raise RuntimeError("Run python scripts/native.py before packaging")
setup(distclass=NativeDistribution, cmdclass={"bdist_wheel": NativeWheel})
