"""新发布检查版本占用。重跑失败作业时逐个比对内容，绝不覆盖远端文件。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib import error, request

from release import DIST, GROUP, NAME, digest, java_files, require, verify, version, wheel_files


def get(url):
    # 只把 404 当作尚未发布。限流、认证失败和连接超时均不能放行。
    try:
        with request.urlopen(url, timeout=45) as response:
            return response.read()
    except error.HTTPError as exc:
        if exc.code != 404:
            raise
        return None


def unused(url):
    require(get(url) is None, f"该版本已存在 {url}")


def central_url(v):
    return f"https://repo.maven.apache.org/maven2/{GROUP.replace('.', '/')}/{NAME}/{v}/"


def python_url(v):
    return f"https://pypi.org/pypi/{NAME}/{v}/json"


def stage_wheels(v, dest):
    """上次上传可能只成功一个平台。只交给 OIDC 发布作业尚未上传的 Wheel。"""
    raw = get(python_url(v))
    existing = {} if raw is None else {item["filename"]: item["digests"]["sha256"]
                                      for item in json.loads(raw)["urls"]}
    names = wheel_files(v)
    require(existing.keys() <= set(names), "PyPI 已有未知文件")
    dest.mkdir()
    for name in names:
        if name in existing:
            require(existing[name] == digest(DIST / name), f"PyPI 文件冲突 {name}")
        else:
            shutil.copyfile(DIST / name, dest / name)
    return len(existing) != len(names)


def need_central(v):
    # Central 整批发布。若上次轮询超时且仓库已经同步，必须核实整批再跳过。
    names = java_files(v)
    pom = get(central_url(v) + names[-1])
    if pom is None:
        return True
    for name in names:
        data = pom if name == names[-1] else get(central_url(v) + name)
        require(data is not None and hashlib.sha256(data).hexdigest() == digest(DIST / name),
                f"Central 尚未同步或文件冲突 {name}")
    return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["java", "python"])
    args = parser.parse_args()
    v = version()
    if args.stage:
        verify()
        needed = need_central(v) if args.stage == "java" else stage_wheels(v, Path("wheels"))
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print("needed=" + str(needed).lower(), file=output)
    else:
        remote = subprocess.check_output(["git", "ls-remote", "--tags", "origin",
                                          f"refs/tags/v{v}", f"refs/tags/sdk/go/v{v}"])
        require(not remote, "标签已存在，请检查上次发布结果，禁止覆盖")
        unused(central_url(v) + java_files(v)[-1])
        unused(python_url(v))
