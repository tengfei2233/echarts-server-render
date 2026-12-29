#!/usr/bin/env bash
# 发布作业持有写权限。只向原始源码提交追加一个 Go 制品提交，不移动分支或已有标签。
set -euo pipefail
version=$(cat VERSION)
python3 scripts/release.py verify
source_commit=$(git rev-parse HEAD)
test "$source_commit" = "$GITHUB_SHA"
test "$GITHUB_REPOSITORY" = tengfei2233/echarts-server-render
test "$GITHUB_REF" = refs/heads/main
test "$GITHUB_EVENT_NAME" = workflow_dispatch
git diff --quiet HEAD --
python3 - <<'PY'
import sys
sys.path.insert(0, "scripts")
from release import DIST, GO_ARCHIVE, ROOT, verify_go
verify_go(DIST / GO_ARCHIVE, ROOT / "sdk/go")
PY
git add -f -- sdk/go/lib/linux_amd64/libesr.a sdk/go/lib/windows_amd64/libesr.a sdk/go/licenses/
tree=$(git write-tree)
go_commit=$(git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
  commit-tree "$tree" -p "$source_commit" -m "Package Go module v$version")
# 任一标签冲突时两个引用都不更新。严禁 --force，避免公共模块缓存出现同版本不同内容。
git push --atomic origin "$source_commit:refs/tags/v$version" "$go_commit:refs/tags/sdk/go/v$version"
