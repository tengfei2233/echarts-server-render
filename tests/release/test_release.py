"""发行回归测试。在构建双平台 dist 后执行，全程不调用生产服务或读取真实签名密钥。"""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import central
import preflight
import release as r


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_version_gate(self):
        r.check_version(r.version())
        for invalid in ["3.0", "v3.0.0", "3.01.0", "4.0.0", "3.0.0-SNAPSHOT", "3.0.0\nexit 0"]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                r.validate_version(invalid)
        with self.assertRaises(ValueError):
            r.check_version(r.version() + "1")

    def test_preflight(self):
        with patch("preflight.request.urlopen") as fetch:
            with self.assertRaises(ValueError):
                preflight.unused("https://example.org/taken")
            fetch.side_effect = HTTPError("", 404, "", {}, None)
            preflight.unused("https://example.org/free")
            fetch.side_effect = HTTPError("", 403, "", {}, None)
            with self.assertRaises(HTTPError):
                preflight.unused("https://example.org/unknown")

    def test_partial_upload(self):
        v = r.version()
        linux, windows = r.wheel_files(v)
        item = {"filename": linux, "digests": {"sha256": r.digest(r.DIST / linux)}}
        with patch("preflight.get") as fetch:
            fetch.return_value = json.dumps({"urls": [item]})
            self.assertTrue(preflight.stage_wheels(v, self.work / "one"))
            self.assertEqual([p.name for p in (self.work / "one").iterdir()], [windows])
            item["digests"]["sha256"] = "mismatched"
            fetch.return_value = json.dumps({"urls": [item]})
            with self.assertRaisesRegex(ValueError, "冲突"):
                preflight.stage_wheels(v, self.work / "other")
            fetch.return_value = None
            self.assertTrue(preflight.need_central(v))
            fetch.side_effect = lambda url: (r.DIST / url.split("/")[-1]).read_bytes()
            self.assertFalse(preflight.need_central(v))

    def test_portal_api(self):
        deployment = b"28570f16-da32-4c14-bd2e-c1acc0782365"
        for state in ["PUBLISHED", "FAILED"]:
            with patch("central.request.urlopen", side_effect=[
                    io.BytesIO(deployment), io.BytesIO(b'{"deploymentState":"' + state.encode() + b'"}')
            ]) as fetch:
                if state == "FAILED":
                    with self.assertRaises(RuntimeError):
                        central.publish(b"zip-data", "test", "dummy")
                else:
                    central.publish(b"zip-data", "test", "dummy")
                upload, status = (call.args[0] for call in fetch.call_args_list)
                self.assertIn("publishingType=AUTOMATIC", upload.full_url)
                self.assertIn(b'name="bundle"', upload.data)
                self.assertEqual(status.full_url, central.API + "/status?id=" + deployment.decode())

    def test_manifest_and_corruption(self):
        r.verify()
        # 构造临时副本。即使校验文件被一同替换，也应拒绝平台缺失的 Go 包。
        dist = self.work / "dist"
        shutil.copytree(r.DIST, dist)
        bad = dist / r.GO_ARCHIVE
        bad.write_bytes(b"unexpected bytes")
        with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
            r.verify(dist)
        import tarfile
        with tarfile.open(bad, "w:gz") as archive:
            archive.add(ROOT / "sdk/go/go.mod", arcname="echarts-go/go.mod")
        with self.assertRaisesRegex(ValueError, "Go 模块"):
            r.verify_go(bad)
        (dist / "old.jar").touch()
        with self.assertRaisesRegex(ValueError, "干净目录"):
            r.verify(dist)

    def test_central_signatures(self):
        # 只生成一次性测试密钥，不向密钥服务器发送任何数据。执行与生产相同的导入和签名。
        home = self.work / "keys"
        home.mkdir(mode=0o700)
        env = {**os.environ, "GNUPGHOME": str(home)}
        phrase = "temporary-test-only"
        cmd = ["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", "0"]
        key = "ESR Test <release@example.invalid>"
        try:
            subprocess.run(cmd + ["--quick-generate-key", key, "rsa2048", "sign", "1d"],
                           env=env, input=phrase.encode(), check=True)
            secret = subprocess.check_output(cmd + ["--armor", "--export-secret-keys", key],
                                             env=env, input=phrase.encode())
            subprocess.run([sys.executable, ROOT / "scripts/central.py"], cwd=self.work, check=True,
                           env={**env, "GPG_PRIVATE_KEY": secret.decode(), "GPG_PASSPHRASE": phrase})
            with zipfile.ZipFile(self.work / "build/central.zip") as bundle:
                self.assertEqual(len(bundle.namelist()), 24)
                for name in r.java_files(r.version()):
                    path = f"io/github/tengfei2233/{r.NAME}/{r.version()}/{name}"
                    data = bundle.read(path)
                    self.assertEqual((r.DIST / name).read_bytes(), data)
                    for alg in ("md5", "sha1", "sha256", "sha512"):
                        self.assertEqual(bundle.read(path + "." + alg).decode(),
                                         hashlib.new(alg, data, usedforsecurity=False).hexdigest())
                    subprocess.run(["gpg", "--batch", "--verify", "-", r.DIST / name], env=env,
                                   input=bundle.read(path + ".asc"), check=True)
        finally:
            subprocess.run(["gpgconf", "--kill", "gpg-agent"], env=env, check=False)

    def test_tags_on_local_remote(self):
        # 禁用外部协议。在 GitHub runner 上也只能推送到这里临时创建的本地裸仓库。
        repo = self.work / "source"
        remote = self.work / "local.git"
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_ALLOW_PROTOCOL="file", GITHUB_REPOSITORY="tengfei2233/echarts-server-render",
                   GITHUB_REF="refs/heads/main", GITHUB_EVENT_NAME="workflow_dispatch")
        shutil.copytree(ROOT, repo, ignore=shutil.ignore_patterns(
            ".git", "target", "build", ".venv", "*.a", "*.so", "*.dll", "licenses", "__pycache__"))

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=repo, env=env, text=True).strip()

        git("init", "--bare", str(remote))
        git("init", "-b", "test")
        git("add", ".")
        git("-c", "user.name=ESR", "-c", "user.email=release@example.invalid", "commit", "-m", "test")
        git("remote", "add", "origin", str(remote))
        env["GITHUB_SHA"] = git("rev-parse", "HEAD")
        subprocess.run(["bash", "scripts/tag-release.sh"], cwd=repo, env=env, check=True)
        git("fetch", "--tags", "origin")
        tag = "v" + r.version()
        go = "sdk/go/" + tag
        self.assertEqual(git("rev-parse", tag), env["GITHUB_SHA"])
        self.assertEqual(git("rev-parse", go + "^"), env["GITHUB_SHA"])
        self.assertEqual(git("ls-tree", tag, "sdk/go/lib"), "")
        for name in r.LIBS:
            self.assertGreater(int(git("cat-file", "-s", go + ":sdk/go/" + name)), 1000000)
        self.assertTrue(git("ls-tree", go, "sdk/go/licenses/NOTICE"))
        self.assertEqual(git("rev-parse", "HEAD"), env["GITHUB_SHA"])
        # 连续版本迭代时仍能让三端版本和 Cargo.lock 同步。
        major, minor, revision = r.version().split(".")
        subprocess.run([sys.executable, "scripts/release.py", "bump",
                        f"{major}.{minor}.{int(revision) + 1}"], cwd=repo, env=env, check=True)


if __name__ == "__main__":
    unittest.main()
