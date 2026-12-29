"""在临时消费项目中验收发行包。默认完全离线，--public 通过各公共仓库再次安装。"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from release import (DIST, GO_ARCHIVE, GROUP, MODULE, NAME, ROOT, digest, java_files,
                     require, verify, verify_go, version, wheel_files)


def run(cwd, *args, **env):
    subprocess.run(args, cwd=cwd, env={**os.environ, **env}, check=True)


def java(work, public):
    v = version()
    jar = DIST / java_files(v)[0]
    if public:
        # 单独的 Maven 缓存避免命中开发者机器上安装的同名包。
        run(work, "mvn", "-B", "-ntp", f"-Dmaven.repo.local={work / 'm2'}",
            "org.apache.maven.plugins:maven-dependency-plugin:3.8.1:get",
            f"-Dartifact={GROUP}:{NAME}:{v}", "-Dtransitive=false")
        downloaded = work / "m2" / GROUP.replace(".", "/") / NAME / v / jar.name
        require(digest(downloaded) == digest(jar), "Central JAR 与验收包不一致")
        jar = downloaded
    run(work, "javac", "-encoding", "UTF-8", "-cp", jar, "-d", ".", ROOT / "examples/Render.java")
    run(work, "java", "-cp", "." + os.pathsep + str(jar), "Render")
    require((work / "sales.png").read_bytes().startswith(b"\x89PNG"), "Java PNG")


def python(work, public):
    wheel = DIST / wheel_files(version())[int(sys.platform == "win32")]
    if public:
        run(work, sys.executable, "-m", "pip", "download", "--no-cache-dir", "--no-deps",
            "--only-binary=:all:", "--index-url=https://pypi.org/simple/", f"{NAME}=={version()}")
        require(digest(work / wheel.name) == digest(wheel), "PyPI Wheel 与验收包不一致")
        wheel = work / wheel.name
    run(work, sys.executable, "-m", "pip", "install", "--no-cache-dir", "--no-index", "--no-deps", "--target", "site", wheel)
    run(work, sys.executable, "-c",
        "from echarts_renderer import render; assert render({'series': []}).startswith(b'\\x89PNG')",
        PYTHONPATH=str(work / "site"))
    if not public:
        run(work, sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", ROOT / "tests/integration",
            PYTHONPATH=str(work / "site"))


def go(work, public):
    # 用 file:// 代理复现 go get 的下载、解压和链接过程，不使用 replace 或工作区内的库。
    tag = "v" + version()
    source = work / "module"
    verify_go(DIST / GO_ARCHIVE, source)
    env = dict(GOWORK="off", CGO_ENABLED="1", GOMODCACHE=str(work / "modcache"))
    if public:
        env["GOPROXY"] = "https://proxy.golang.org"
    else:
        proxy = work / "proxy"
        path = proxy / MODULE / "@v"
        path.mkdir(parents=True)
        (path / "list").write_text(tag + "\n")
        (path / (tag + ".info")).write_text(json.dumps({"Version": tag, "Time": "2025-01-01T00:00:00Z"}))
        shutil.copyfile(source / "go.mod", path / (tag + ".mod"))
        with zipfile.ZipFile(path / (tag + ".zip"), "w", zipfile.ZIP_DEFLATED) as bundle:
            for file in source.rglob("*"):
                if file.is_file():
                    bundle.write(file, MODULE + "@" + tag + "/" + file.relative_to(source).as_posix())
        # 模拟版本仅在临时目录存在。真实下载始终使用 Go 默认校验策略。
        env.update(GOPROXY=proxy.as_uri(), GONOSUMDB=MODULE)
    app = work / "app"
    app.mkdir()
    shutil.copyfile(ROOT / "examples/render.go", app / "main.go")
    run(app, "go", "mod", "init", "example.com/check", **env)
    run(app, "go", "get", MODULE + "@" + tag, **env)
    run(app, "go", "mod", "verify", **env)
    downloaded = work / "modcache" / (MODULE + "@" + tag)
    for file in source.rglob("*"):
        if file.is_file():
            require(digest(file) == digest(downloaded / file.relative_to(source)), str(file))
    run(app, "go", "test", "-count=1", MODULE, **env)
    run(app, "go", "run", ".", **env)
    require(b"<svg" in (app / "sales.svg").read_bytes(), "Go SVG")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--public", action="store_true")
    cli.add_argument("--sdk", choices=["java", "python", "go"])
    args = cli.parse_args()
    verify()
    for test in (java, python, go):
        if args.sdk in (None, test.__name__):
            with tempfile.TemporaryDirectory() as temp:
                test(Path(temp), args.public)
            print(f"{test.__name__} OK")
