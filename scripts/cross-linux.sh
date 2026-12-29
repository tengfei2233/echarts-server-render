#!/usr/bin/env bash
# 在 x86_64 Linux 上为两个目标构建。Zig 提供 glibc 2.17 链接环境，Windows 用 MinGW。
set -euo pipefail
cd "$(dirname "$0")/.."
export CC_x86_64_unknown_linux_gnu="$PWD/scripts/zigcc.sh"
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER="$CC_x86_64_unknown_linux_gnu"
export CARGO_TARGET_X86_64_PC_WINDOWS_GNU_RUSTFLAGS="-C link-arg=-static"
cargo build --locked --release --target x86_64-unknown-linux-gnu --target x86_64-pc-windows-gnu
python3 scripts/package.py --all
