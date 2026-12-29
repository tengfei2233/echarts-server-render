#!/bin/bash
args=()
for arg in "$@"; do
 case "$arg" in
 -lgcc_s) args+=("$(gcc -print-file-name=libgcc_s.so.1)");;
 --target=x86_64-unknown-linux-gnu|-Wl,--as-needed|-Wl,-Bdynamic|-Wl,-Bstatic|-Wl,-z,noexecstack) ;;
 *) args+=("$arg");;
 esac
done
exec "${ZIG:-zig}" cc -target x86_64-linux-gnu.2.17 "${args[@]}"
