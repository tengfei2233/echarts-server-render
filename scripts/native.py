"""构建或暂存平台原生库。必须从仓库文件构建，不在用户加载 SDK 时下载。"""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "native/assets"
JAVA = ROOT / "sdk/java/build/resources"
GO = ROOT / "sdk/go"
PYTHON = ROOT / "sdk/python/echarts_renderer"
TARGETS = {"linux": "x86_64-unknown-linux-gnu", "windows": "x86_64-pc-windows-gnu"}


def copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)


def stage(name, directory, python=True):
    """JAR 可同时包含多平台资源；每个 Wheel 只能包含一个平台的库。"""
    windows = name == "windows"
    jni = "esr_jni.dll" if windows else "libesr_jni.so"
    copy(directory / jni, JAVA / "native" / (name + "-x86_64") / jni)
    copy(directory / "libesr.a", GO / "lib" / (name + "_amd64") / "libesr.a")
    if python:
        # 交叉打包使用单独的临时副本，禁止在同一 Wheel 中混入另一平台的库。
        library = "esr.dll" if windows else "libesr.so"
        copy(directory / library, PYTHON / library)
    copy(ROOT / "native/include/esr.h", GO / "esr.h")
    copy(ROOT / "tests/fixtures/gradient.js", GO / "testdata/gradient.js")
    for license_file in [ROOT / "LICENSE", ASSETS / "NOTICE", *ASSETS.glob("LICENSE*")]:
        filename = "LICENSE-project" if license_file == ROOT / "LICENSE" else license_file.name
        for dst in (JAVA / "META-INF/licenses", GO / "licenses", PYTHON / "licenses"):
            copy(license_file, dst / filename)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=TARGETS, help="复用 target/<triple>/release 下已有的构建")
    parser.add_argument("--libraries", type=Path, help="指定 --stage 的输入目录")
    args = parser.parse_args()
    for line in (ASSETS / "SHA256SUMS").read_text().splitlines():
        digest, src = line.split()
        if hashlib.sha256((ASSETS / src).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Checksum mismatch: {src}")
    host = "windows" if sys.platform == "win32" else "linux"
    name = args.stage or host
    if not args.stage:
        if platform.machine().lower() not in ("amd64", "x86_64") or sys.platform not in ("linux", "win32"):
            raise SystemExit("Supported platforms: Linux and Windows x86_64")
        subprocess.run(["cargo", "build", "--release", "--locked", "--target", TARGETS[name]], cwd=ROOT, check=True)
    stage(name, args.libraries or ROOT / "target" / TARGETS[name] / "release", python=name == host)
