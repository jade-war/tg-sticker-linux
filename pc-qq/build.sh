#!/usr/bin/env bash
# 编译 QQ 主进程注入器（x86_64 Linux）
# 用法: ./build.sh   生成 inject10.so
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
gcc -shared -fPIC -O2 -o inject10.so inject10.c -ldl -lpthread
echo "built: $(pwd)/inject10.so"
