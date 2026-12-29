"""将已编译的原生库打成可供离线安装的三个 SDK，不上传任何仓库。

使用 python scripts/package.py --all 时要求两个平台的交叉编译产物均已就绪。
默认只打包当前平台，适合本地测试。Java 使用独立资源目录，mvn clean 不会清掉它。
"""
from pathlib import Path
import argparse
import shutil
import subprocess
import sys
import tarfile
import tempfile
import hashlib
import re
from native import ROOT, GO, TARGETS, stage


def run(*args, cwd=ROOT):
    subprocess.run(args, check=True, cwd=cwd)


def check_glibc(files):
    # 较新构建机上直接编译通常会意外要求更高的 GLIBC。发行包必须显式检查。
    for path in files:
        data = subprocess.check_output(["readelf", "-V", str(path)], text=True)
        versions = [tuple(map(int, v.split("."))) for v in re.findall(r"GLIBC_([0-9.]+)", data)]
        if not versions or max(versions) > (2, 17):
            raise SystemExit(f"{path} GLIBC requirement {max(versions, default=None)}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--all", action="store_true", help="在 Linux 构建双平台 SDK")
    args = cli.parse_args()
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    host = "windows" if sys.platform == "win32" else "linux"
    platforms = list(TARGETS) if args.all else [host]
    if args.all and host != "linux":
        raise SystemExit("Cross-package on Linux only")
    files = []
    for name in platforms:
        lib = ROOT / "target" / TARGETS[name] / "release"
        if args.all and name == "linux":
            check_glibc([lib / "libesr.so", lib / "libesr_jni.so"])
        stage(name, lib, python=name == host)
        with tempfile.TemporaryDirectory() as tmp:
            # 用干净的 staging 目录，避免遗留的另一平台库混进 Wheel。
            tmp = Path(tmp)
            py = tmp / "python"
            shutil.copytree(ROOT / "sdk/python", py, ignore=shutil.ignore_patterns(
                "*.so", "*.dll", "*.egg-info", "build", "dist", "__pycache__"))
            filename = "esr.dll" if name == "windows" else "libesr.so"
            shutil.copy2(lib / filename, py / "echarts_renderer" / filename)
            tag = "win_amd64" if name == "windows" else ("manylinux_2_17_x86_64" if args.all else "linux_x86_64")
            run(sys.executable, "setup.py", "bdist_wheel", "--plat-name", tag, cwd=py)
            wheel, = (py / "dist").glob("*.whl")
            files.append(Path(shutil.copy2(wheel, out)))
    mvn = shutil.which("mvn")
    if not mvn:
        raise SystemExit("Maven is required")
    # 精确选择主包和两个附件，避免 glob 同时匹配多个 JAR，也避免发出聚合 POM。
    flags = ["-Prelease"] if args.all else []
    run(mvn, "-B", "-ntp", *flags, "clean", "verify")
    version = (ROOT / "VERSION").read_text().strip()
    artifact = f"echarts-server-render-{version}"
    java = ROOT / "sdk/java"
    for suffix in (["", "-sources", "-javadoc"] if args.all else [""]):
        files.append(Path(shutil.copy2(java / "target" / f"{artifact}{suffix}.jar", out)))
    if args.all:
        files.append(Path(shutil.copy2(java / "pom.xml", out / f"{artifact}.pom")))
    # Go 的静态库在包内按平台选择。源码仓库不跟踪构建产生的大文件。
    archive = out / "echarts-server-render-go.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        for path in sorted(GO.rglob("*")):
            rel = path.relative_to(GO)
            if path.is_file() and (rel.parts[0] != "lib" or rel.parts[1] in [p+"_amd64" for p in platforms]):
                bundle.add(path, arcname=str(Path("echarts-go") / rel))
    files.append(archive)
    (out / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in files))


if __name__ == "__main__":
    main()
