"""发行合同检查，兼容 Python 3.10+。所有入口都不访问远端，更不读取发布密钥。"""
import argparse
import hashlib
from pathlib import Path
import re
import tarfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
NAME = "echarts-server-render"
GROUP = "io.github.tengfei2233"
MODULE = f"github.com/tengfei2233/{NAME}/sdk/go/v3"
GO_ARCHIVE = f"{NAME}-go.tar.gz"
PLATFORMS = {"manylinux_2_17_x86_64": "libesr.so", "win_amd64": "esr.dll"}
LIBS = {f"lib/{os}_amd64/libesr.a" for os in ("linux", "windows")}
JAVA_FILES = (".jar", "-sources.jar", "-javadoc.jar", ".pom")


def require(condition, message):
    # Python -O 会移除 assert，发行前的检查必须始终有效。
    if not condition:
        raise ValueError(message)


def version():
    return (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def validate_version(value):
    require(re.fullmatch(r"3\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", value),
            "只接受 3.x.y 正式版本，跨大版本需调整 Go 模块路径")


def check_version(expected):
    validate_version(expected)
    require(version() == expected, f"输入版本与 VERSION 不一致，当前为 {version()}")
    for file, artifact in [("pom.xml", NAME + "-parent"), ("sdk/java/pom.xml", NAME)]:
        pom = ET.parse(ROOT / file)
        for key, value in [("groupId", GROUP), ("artifactId", artifact), ("version", expected)]:
            require(pom.findtext("{*}" + key) == value, f"{file} 的 {key} 应为 {value}")
    for file in ("Cargo.toml", "sdk/python/pyproject.toml"):
        require(f'version = "{expected}"' in (ROOT / file).read_text(encoding="utf-8").splitlines(), file)
    lock = (ROOT / "Cargo.lock").read_text(encoding="utf-8")
    for crate in ("esr", "esr-core", "esr-jni"):
        require(f'name = "{crate}"\nversion = "{expected}"' in lock, crate)
    require(f"module {MODULE}" in (ROOT / "sdk/go/go.mod").read_text(encoding="utf-8").splitlines(), MODULE)
    require(f'Paths.get(root, "{expected}", platform)' in next(
        (ROOT / "sdk/java/src/main").rglob("Native.java")).read_text(encoding="utf-8"), "JNI 缓存版本不一致")


def bump(new):
    """只替换本项目的版本字段，尤其不能全局替换 Cargo.lock 中的第三方版本。"""
    validate_version(new)
    old = version()
    check_version(old)
    require(tuple(map(int, new.split("."))) > tuple(map(int, old.split("."))), "新版本必须递增")
    paths = ["VERSION", "README.md", "docs/sdk/java.md", "docs/sdk/go.md", "docs/sdk/python.md",
             "sdk/python/pyproject.toml", "Cargo.toml", "Cargo.lock", "pom.xml", "sdk/java/pom.xml",
             str(next((ROOT / "sdk/java/src/main").rglob("Native.java")))]
    for file in paths:
        path = ROOT / file
        text = path.read_text(encoding="utf-8")
        if file == "Cargo.lock":
            for crate in ("esr", "esr-core", "esr-jni"):
                prefix = f'name = "{crate}"\nversion = "'
                text = text.replace(prefix + old + '"', prefix + new + '"')
        elif file.endswith("pom.xml"):
            text = text.replace(f"<version>{old}</version>", f"<version>{new}</version>", 1)
        else:
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")
    check_version(new)


def java_files(v):
    return [f"{NAME}-{v}{suffix}" for suffix in JAVA_FILES]


def wheel_files(v):
    return [f"echarts_server_render-{v}-py3-none-{tag}.whl" for tag in PLATFORMS]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_go(archive, destination=None):
    """仅接收已审核的源码、许可证和两份真实静态库。绝不按 tar 内路径直接解包。"""
    sources = {p: ROOT / "sdk/go" / p for p in
               ("go.mod", "echarts.go", "echarts_test.go", "esr.h", "testdata/gradient.js")}
    sources["licenses/LICENSE-project"] = ROOT / "LICENSE"
    assets = ROOT / "native/assets"
    for path in [assets / "NOTICE", *assets.glob("LICENSE*")]:
        sources["licenses/" + path.name] = path
    with tarfile.open(archive, "r:gz") as bundle:
        expected = {"echarts-go/" + name for name in sources.keys() | LIBS}
        require(len(bundle.getmembers()) == len(expected) and set(bundle.getnames()) == expected,
                "Go 模块缺文件、含多余文件或重复路径")
        for member in bundle:
            require(member.isfile() and member.size < 100 * 1024**2, member.name)
            name = member.name.removeprefix("echarts-go/")
            data = bundle.extractfile(member).read()
            if name in LIBS:
                require(data.startswith(b"!<arch>\n"), f"{name} 不是静态库")
            else:
                require(data == sources[name].read_bytes(), f"Go 文件与源码不一致 {name}")
            if destination is not None:
                out = destination / name
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)


def verify(dist=DIST):
    """校验 Actions 下载的完整清单。使用固定的文件集合，避免旧版本或其它 SDK 混入上传。"""
    v = version()
    check_version(v)
    java = java_files(v)
    wheels = wheel_files(v)
    files = {*java, *wheels, GO_ARCHIVE}
    require({p.name for p in dist.iterdir()} == files | {"SHA256SUMS"}, "请在干净目录重新打包")
    sums = (dist / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    require(sorted(sums) == sorted(f"{digest(dist / name)}  {name}" for name in files), "SHA256SUMS 不匹配")
    require((dist / java[3]).read_bytes() == (ROOT / "sdk/java/pom.xml").read_bytes(), "POM 不匹配")
    for filename, items in zip(java, [
        ["native/linux-x86_64/libesr_jni.so", "native/windows-x86_64/esr_jni.dll",
         "META-INF/licenses/LICENSE-project", "com/tengfei2233/echarts/ECharts.class"],
        ["com/tengfei2233/echarts/ECharts.java"], ["index.html"]
    ]):
        with zipfile.ZipFile(dist / filename) as jar:
            for item in items:
                require(jar.getinfo(item).file_size > 0, item)
    for filename, library in zip(wheels, PLATFORMS.values()):
        with zipfile.ZipFile(dist / filename) as wheel:
            require({f for f in wheel.namelist() if f.endswith((".dll", ".so"))}
                    == {"echarts_renderer/" + library}, filename)
            wheel.getinfo("echarts_renderer/licenses/LICENSE-project")
            metadata = wheel.read(f"echarts_server_render-{v}.dist-info/METADATA").decode().splitlines()
            require(f"Name: {NAME}" in metadata and f"Version: {v}" in metadata, filename)
    verify_go(dist / GO_ARCHIVE)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=["check", "bump", "verify"])
    cli.add_argument("value", nargs="?")
    args = cli.parse_args()
    if args.command == "bump":
        if not args.value:
            cli.error("请指定新版本")
        bump(args.value)
    else:
        check_version(args.value if args.value is not None else version())
        if args.command == "verify":
            verify()
    print(f"{NAME} {version()} {args.command} OK")
