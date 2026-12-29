"""将已经验收的四个文件按 Central Portal API 打包，签名阶段不重新运行 Maven。"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib import request
import uuid
import zipfile

from release import DIST, GROUP, NAME, java_files, require, verify, version

API = "https://central.sonatype.com/api/v1/publisher"


def bundle(out, key, passphrase):
    prefix = f"{GROUP.replace('.', '/')}/{NAME}/{version()}/"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename in java_files(version()):
            path = DIST / filename
            data = path.read_bytes()
            # 口令只走标准输入，ASCII 签名直接写入 ZIP，不在项目目录生成密钥或签名文件。
            signature = subprocess.check_output([
                "gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", "0",
                "--local-user", key, "--armor", "--detach-sign", "--output", "-", str(path)
            ], input=passphrase.encode() + b"\n")
            archive.writestr(prefix + filename, data)
            archive.writestr(prefix + filename + ".asc", signature)
            # 前两种摘要仅用于 Maven 仓库格式兼容，身份验证由 PGP 签名承担。
            for algorithm in ("md5", "sha1", "sha256", "sha512"):
                checksum = hashlib.new(algorithm, data, usedforsecurity=False).hexdigest()
                archive.writestr(prefix + filename + "." + algorithm, checksum)


def publish(data, user, password):
    auth = base64.b64encode(f"{user}:{password}".encode()).decode()

    def post(endpoint, body=b"", content="application/octet-stream"):
        req = request.Request(API + endpoint, data=body, headers={
            "Authorization": "Bearer " + auth, "Content-Type": content})
        with request.urlopen(req, timeout=120) as response:
            return response.read().decode()

    boundary = uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="bundle"; '
            'filename="central.zip"\r\nContent-Type: application/zip\r\n\r\n').encode()
    body += data + f"\r\n--{boundary}--\r\n".encode()
    # 创建部署不可盲目重试。网络中断先去 Portal 核实状态，避免重复部署。
    deployment = uuid.UUID(post(f"/upload?publishingType=AUTOMATIC&name={NAME}-{version()}",
                                body, "multipart/form-data; boundary=" + boundary).strip())
    print("Central deployment", deployment, flush=True)
    for _ in range(90):
        status = json.loads(post("/status?id=" + str(deployment)))
        state = status["deploymentState"]
        print(state, flush=True)
        if state == "PUBLISHED":
            return
        if state == "FAILED":
            raise RuntimeError(status.get("errors", "Central 验证失败"))
        time.sleep(15)
    raise TimeoutError("Central 尚未确认发布，请到 Portal 查看上方 deployment ID")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="正式上传，默认只生成本地签名包")
    args = parser.parse_args()
    verify()
    if args.publish:
        require(os.environ.get("GITHUB_REPOSITORY") == "tengfei2233/echarts-server-render" and
                os.environ.get("GITHUB_REF") == "refs/heads/main" and
                os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch", "仅允许在正式工作流发布")
    # 在运行任何子进程前移除环境中的凭据。临时 GNUPGHOME 不会写入开发者个人密钥环。
    secret = os.environ.pop("GPG_PRIVATE_KEY")
    phrase = os.environ.pop("GPG_PASSPHRASE")
    user = os.environ.pop("CENTRAL_USERNAME", "")
    password = os.environ.pop("CENTRAL_PASSWORD", "")
    require(secret and phrase and (not args.publish or (user and password)), "发布凭据缺失")
    with tempfile.TemporaryDirectory() as home:
        os.environ["GNUPGHOME"] = home
        try:
            subprocess.run(["gpg", "--batch", "--import"], input=secret.encode(), check=True)
            keys = subprocess.check_output(["gpg", "--batch", "--with-colons", "--list-secret-keys"],
                                           text=True).splitlines()
            require(sum(line.startswith("sec:") for line in keys) == 1, "请仅导出一个签名主密钥")
            key = next(line.split(":")[9] for line in keys if line.startswith("fpr:"))
            path = Path(home) / "central.zip" if args.publish else Path("build/central.zip")
            path.parent.mkdir(exist_ok=True)
            bundle(path, key, phrase)
        finally:
            subprocess.run(["gpgconf", "--kill", "gpg-agent"], check=False)
        if args.publish:
            publish(path.read_bytes(), user, password)
        else:
            print(path)


if __name__ == "__main__":
    main()
