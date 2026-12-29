# echarts-server-render 发布手册

本手册适用于 [tengfei2233/echarts-server-render](https://github.com/tengfei2233/echarts-server-render) 的维护者。使用 SDK 请看 [Java](sdk/java.md)、[Python](sdk/python.md)、[Go](sdk/go.md)。当前版本由 [VERSION](../VERSION) 管理，以下用首次发布 3.0.0 举例。

**首次发布按第 1 至 6 节操作。以后发补丁从第 7 节开始。** [Release 工作流](../.github/workflows/release.yml) 默认只演练。普通 push、PR、单独运行 Verify 或 Build offline SDKs 都不会发布。整个流程无需给 ChatGPT 或 Codex 授权 GitHub。

| 渠道 | 3.0.0 对外名称 | 凭据 |
|---|---|---|
| Maven Central | `io.github.tengfei2233:echarts-server-render:3.0.0` | Central 用户令牌和 GPG 私钥 |
| PyPI | `echarts-server-render==3.0.0`，导入 `echarts_renderer` | GitHub OIDC 可信发布 |
| Go Modules | `github.com/tengfei2233/echarts-server-render/sdk/go/v3@v3.0.0` | 仓库自带的 GITHUB_TOKEN |
| GitHub Releases | `v3.0.0` 和 8 个下载文件 | 同上 |

## 1. 首次建仓和推送

1. 在浏览器确认 GitHub 当前账号是 **tengfei2233**。若使用 SSH，先执行 `ssh -T git@github.com`，检查 GitHub 返回的用户名。成功认证时 GitHub 也可能返回非零退出码。若显示陌生账号，先停止，切换到正确的 GitHub SSH 密钥或使用已核实账号的 HTTPS 凭据。Git 提交作者名与远端授权账号是两回事。
2. 在 [New repository](https://github.com/new) 选择 Owner 为 `tengfei2233`，Repository name 填 `echarts-server-render`。正式发布要求 Public，尤其 Go 公共代理需要读取标签。若先建私有仓库，请在正式发布前改为公开并重新检查环境保护规则。保持远端为空，不初始化 README、许可证或 .gitignore。
3. 在本地新项目根目录执行以下检查。这里已有 Git 仓库和开发分支，无需重新初始化。首次提交前确认样例、历史报告、邮箱、第三方许可证都可以公开，不要暂存令牌、私钥或个人配置。

```bash
cd /home/fei/projects/echarts-server-render
git status -sb
git remote -v
python3 scripts/release.py check 3.0.0
git add .gitattributes .github .gitignore CHANGELOG.md VERSION Cargo.lock Cargo.toml LICENSE README.md benchmarks docs examples native pom.xml rust-toolchain.toml scripts sdk tests
git diff --cached --stat
git diff --cached --check
git ls-files --stage scripts/zigcc.sh
```

最后一行文件模式应为 `100755`。如为 `100644`，执行 `git update-index --chmod=+x scripts/zigcc.sh`。检查暂存区没有 dist、target、私钥、令牌或静态库。若已有 origin，请核对地址后跳过添加命令。

4. 仅对新建的空仓库执行下面的首次推送。它把当前提交作为远端 main 的起点，保留本地开发分支。

```bash
git commit -m "Release infrastructure and in-process ECharts SDKs"
git remote add origin git@github.com:tengfei2233/echarts-server-render.git
git push origin HEAD:refs/heads/main
git push -u origin codex/echarts3-rewrite
```

5. 在 GitHub 确认默认分支是 main。后续开发使用分支和 PR。若已有非空远端，请先比对历史并通过 PR 合入，避免强制推送。手动运行工作流要求工作流文件已在默认分支上，详见 [GitHub 手动触发说明](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)。

## 2. 配置 GitHub Actions 和审批

在仓库 **Settings → Actions → General** 启用 Actions，允许 GitHub 官方 Actions 和 `pypa/gh-action-pypi-publish`。工作流已按具体提交固定外部 Actions 版本。默认令牌保持只读，创建标签和 GitHub Release 的作业会单独申请 `contents: write`。若组织策略限制写入、禁止第三方 Actions 或保护标签，请让管理员核对这几个作业所需的最小权限。不需要创建个人访问令牌。

打开 **Settings → Environments → New environment**，分别创建以下三个环境，名称区分时请按表填写。

| 环境名 | 设置 |
|---|---|
| `release` | 第一次写入公共仓库前的审批点。勾选 Required reviewers，添加审核人并保存。仅有本人维护时可添加自己，保持 Prevent self-review 未勾选。 |
| `central` | 存放下一节的四个 Environment secrets，按需再加审核人。 |
| `pypi` | 与 PyPI 绑定的环境名完全相同，无需上传令牌。 |

每个环境都在 **Deployment branches and tags** 中选择 **Selected branches and tags**，添加类型为 Branch、值为 `main` 的规则。建议对 main 启用 PR 审核，重点审查工作流和发布脚本。若未设置 Required reviewers，GitHub 不会自动提供人工审批。只在确认设置有效后勾选正式发布。参见 [GitHub 环境保护规则](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)。

## 3. 配置 Java 发布

### 3.1 核对命名空间与令牌

登录 [Central Portal](https://central.sonatype.com/)，在 Publishing 的 Namespaces 页面确认有 `io.github.tengfei2233` 的发布权限。以前发布过 `echarts4java:2.0.0` 的账号优先核对原命名空间。若看不到权限，请用原账号登录、由现有管理员添加权限，或按 [Sonatype 验证说明](https://central.sonatype.org/register/namespace/) 完成 GitHub 命名空间验证。新 artifactId 是 `echarts-server-render`，Java 导入路径仍为 `com.tengfei2233.echarts`。

进入 [User Token](https://central.sonatype.com/usertoken)，点击 **Generate User Token**，设置用途和到期日。将生成的两个值安全保存。这里使用令牌提供的用户名和密码，不能用 GitHub 用户名或网站登录密码代替。参见 [生成令牌](https://central.sonatype.org/publish/generate-portal-token/)。

### 3.2 准备 GPG 签名

在自己可信的机器上运行 GnuPG。已有专用签名密钥可以直接复用。生成新密钥时使用可以公开的身份信息，设置强口令，离线备份密钥和吊销证书。公钥发布后身份信息可能被永久保存。

```bash
gpg --full-generate-key
gpg --list-secret-keys --keyid-format LONG --fingerprint
```

可选择 RSA 4096 位，配置有效期。复制目标主密钥的完整指纹，替换下方占位文字。只发送公钥到密钥服务器，核对回查结果。参见 [Sonatype 签名要求](https://central.sonatype.org/publish/requirements/gpg/)。

```bash
FPR='替换为完整主密钥指纹'
gpg --keyserver keyserver.ubuntu.com --send-keys "$FPR"
gpg --keyserver keyserver.ubuntu.com --search-keys "$FPR"
```

导出私钥时请关闭录屏、终端日志和共享剪贴板。在个人可信的本地终端执行 `gpg --armor --export-secret-keys "$FPR"`，仅复制该密钥完整的 ASCII 文本，包含开头和结尾的 PGP PRIVATE KEY BLOCK 行。不要把输出贴入聊天、仓库、Issue、日志或工作流 YAML。建议使用独立的发行密钥。

### 3.3 写入四项环境密钥

打开 **仓库 Settings → Environments → central → Environment secrets → Add environment secret**，逐项创建。

| Name | Secret 内容 |
|---|---|
| `CENTRAL_USERNAME` | Portal 令牌的用户名 |
| `CENTRAL_PASSWORD` | Portal 令牌的密码 |
| `GPG_PRIVATE_KEY` | 一把主密钥的 ASCII 私钥全文，保留换行，无需再做 Base64 编码 |
| `GPG_PASSPHRASE` | 该私钥的非空口令 |

[sdk/java/pom.xml](../sdk/java/pom.xml) 的 release profile 生成源码和 Javadoc。发布作业把已验收的主 JAR、源码 JAR、Javadoc JAR 和 SDK POM 逐一签名，按 [Central 制品要求](https://central.sonatype.org/publish/requirements/) 添加摘要，使用 [Portal API](https://central.sonatype.org/publish/publish-portal-api/) 的 AUTOMATIC 模式上传并轮询。Portal 校验通过会直接发布，人工审批安排在之前。无需在个人 Maven settings.xml 配置发布账号，也无需手动运行 mvn deploy。

## 4. 配置 PyPI 可信发布

1. 注册并验证 [PyPI](https://pypi.org/) 账号和邮箱，完成双重认证并妥善保存恢复码。
2. 首次创建项目到 [Account → Publishing](https://pypi.org/manage/account/publishing/) 添加 GitHub Pending Publisher。若项目已经由你的账号管理，则进入项目 **Manage → Publishing** 添加发布者。若名称属于他人，请停止发布并先处理包名。
3. 严格按下表填写，仓库名和工作流文件名不带路径。

| 表单项 | 值 |
|---|---|
| PyPI Project Name | `echarts-server-render` |
| Owner | `tengfei2233` |
| Repository name | `echarts-server-render` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

4. 保存后再次核对。Pending Publisher 不预留名称，首次成功上传才会创建项目。工作流只给 Python 发布作业授予 `id-token: write`，从验收产物中选取两个 Wheel，不上传 JAR、Go 压缩包或源码包。详见 [首次创建项目](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)和 [OIDC 发布](https://docs.pypi.org/trusted-publishers/using-a-publisher/)。

## 5. 先演练

在 **Actions → Release → Run workflow** 选择分支，输入 `3.0.0`，保持 **publish 未勾选**。演练不使用正式密钥或发布权限，也不会替你验证账号授权。请逐项看结果。

- `check` 核对 VERSION、两个 POM、Cargo 清单和锁文件、Python 版本、Go 路径、JNI 缓存版本。
- `tests` 在 Linux 和 Windows 运行源码测试。Linux 增加 Go 竞态、C ABI、压力与 Valgrind 检查。需要额外 30 分钟 RSS 测试，可单独运行 Verify embedded renderer 并选择 extended。
- `packages` 交叉构建并上传名为 `echarts-server-render` 的 Actions artifact。检查 SHA256SUMS、JAR 资源、平台标签、许可证、Twine 和 auditwheel。
- `smoke` 在两个系统中使用同一批发行文件安装和出图。Linux 还生成一次性测试密钥并验证签名，在临时本地 Git 仓库验证标签，模拟 Portal 返回和断点重试。
- `tags` 和后续发布作业应全部为 Skipped。可下载 artifact 解压验收，所有文件放入空的 dist 目录后运行 `python3 scripts/release.py verify`。请勿把旧版本的 JAR 混入。

## 6. 正式发布

1. 确认仓库为公开仓库，目标提交已进入 main，VERSION 与 CHANGELOG.md 对应。检查 [Maven Central 目录](https://repo.maven.apache.org/maven2/io/github/tengfei2233/echarts-server-render/)、[PyPI 项目](https://pypi.org/project/echarts-server-render/) 和 Git 标签，确认目标版本尚未占用。首发前目录可能显示 404。
2. 从 **Actions → Release → Run workflow** 选择 **main**，填 `3.0.0`，这次勾选 **publish**。输入不带 v。工作流自动记录启动时的提交，先重新构建和验证，演练产物不会直接晋升。
3. 在 **Review deployments** 确认提交 SHA、构建结果及下载包，再批准 `release`。如果为其他环境也设置了审批，依次批准。**批准后即可能出现永久公开的版本。**
4. `tags` 将 `v3.0.0` 指向源码提交，将 `sdk/go/v3.0.0` 指向它的一个子提交，原子推送这两个标签。后者含两份静态库和许可证，不合入 main。不要提前手动创建标签、手动上传 Go 压缩包替代模块，或使用 Git LFS 指针。Go 根据[子目录及主版本规则](https://go.dev/ref/mod#vcs-version)从标签读取内容。
5. `java` 与 `python` 分别发布。随后 `public` 从 Maven Central、PyPI、Go 公共代理重新下载，核对文件内容并执行示例。全部通过后 `github` 用源码标签创建 GitHub Release，附上主 JAR、源码和 Javadoc、POM、两个 Wheel、Go 离线包、SHA256SUMS。
6. 检查 [GitHub Releases](https://github.com/tengfei2233/echarts-server-render/releases) 和三份 SDK 文档的安装示例。Python 需要 3.10+，Go 需要 1.22+ 和 CGO，Linux 使用 GCC，Windows 使用 64 位 MinGW-w64。Java 和 Python 用户无需另装编译器。当前仅提供 Linux glibc 2.17+ 和 Windows x86_64 包。

## 7. 后续版本

在开发分支执行下列命令，示例从 3.0.0 升至 3.0.1。版本更新脚本只支持递增的 3.x.y 正式版本。升级到 v4 需另行设计 Go 模块导入路径。不要在 Actions 输入框单独改版本。

```bash
python3 scripts/release.py bump 3.0.1
python3 scripts/release.py check 3.0.1
git diff --stat
git diff --check
```

编辑 [CHANGELOG.md](../CHANGELOG.md)，将本次发布说明放在文件开头，GitHub Release 使用该文件内容。检查差异后提交、推送开发分支、创建 PR。合入 main 后重复第 5 和 6 节。定期检查令牌与签名密钥有效期。

## 8. 失败恢复

**同一版本禁止重打标签或替换已发布文件。** GitHub、Central 和 PyPI 没有跨平台事务。请保存原运行记录和原始 artifact。已经产生标签后优先在原工作流使用 [Re-run failed jobs](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)，避免重新构建同版本文件。

| 现象 | 处理 |
|---|---|
| 找不到 Run workflow | 确认工作流文件在默认分支、Actions 已启用、本人有写权限。 |
| check 报错 | 核对账号、公开性、main、版本和远程标签。HTTP 403、超时或限流不会被当作可用版本。 |
| tags 推送被拒绝 | 核对写权限和标签保护设置，同时检查两个标签。若已存在，先核实它们对应的提交，不做强制推送。 |
| GPG 导入失败或签名找不到公钥 | 检查私钥首尾、换行、口令和过期时间。确认公钥可在公开密钥服务器查询，等待同步。 |
| Central 401、403、FAILED 或超时 | 核对令牌、命名空间与 Portal 中的 deployment ID。超时不代表失败。先等待部署终态及仓库同步，若已发布，重跑时会比对四份文件并跳过相同内容。若处于 PUBLISHING，不要再次上传。 |
| PyPI invalid-publisher | 核对 Owner、仓库、工作流文件名、环境名与 OIDC 权限。部分成功后重跑只补缺少的 Wheel，已有文件摘要不同则停止。 |
| public 无法下载 | 公共仓库和 Go 代理可能有同步延迟。工作流会退避重试。检查对应版本和文件可见性后重跑失败作业。 |
| GitHub Release 创建中断 | 查看 Releases 和草稿，核对标签、附件及 SHA256SUMS。如果已存在，按原始 artifact 补齐缺失附件，不替换已有文件。 |
| 已发布的文件有误 | 停止继续分发该版本，记录受影响渠道，必要时在对应平台标注问题，修复后发布新的补丁版本。 |

## 9. 本地复核

在干净的 Linux x86_64 检出目录和 Python 3.12 虚拟环境中准备 JDK 21、Maven、GnuPG、Go、Git、GCC、rustup、MinGW-w64 POSIX 和 Rust Windows GNU 目标。参考 [packages.yml](../.github/workflows/packages.yml) 安装依赖，执行下列命令。已有完整发行包可以跳过构建并从 verify 开始。

```bash
python -m pip install ziglang==0.14.1 "setuptools>=77.0.3" wheel twine auditwheel pytest pillow
rustup target add x86_64-pc-windows-gnu
export ZIG="$(python -c 'import pathlib,ziglang; print(pathlib.Path(ziglang.__file__).parent/"zig")')"
bash scripts/cross-linux.sh
python scripts/release.py verify
python -m twine check --strict dist/*.whl
python -m auditwheel show dist/*manylinux*.whl
python scripts/smoke.py
python -m unittest discover -s tests/release -v
```

正式发布后可追加 `python scripts/smoke.py --public` 从公网验收。该命令要求 dist 与公开发布使用同一批文件。重新编译得到的包可能因时间戳等差异具有不同摘要。
