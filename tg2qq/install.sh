#!/usr/bin/env bash
# 重建 tg2qq 的 Python 环境(需要 uv: https://github.com/astral-sh/uv)
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

# 国内镜像直连即可,避免本地代理环境干扰 TLS
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy 2>/dev/null || true

command -v uv >/dev/null || { echo "需要 uv,先安装: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2; exit 1; }

if [[ ! -x .venv/bin/python ]]; then
  uv venv --python 3.14 .venv || uv venv .venv
fi
uv pip install --python .venv/bin/python \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
  rlottie-python pillow telethon python-socks

echo
echo "环境就绪。试运行:"
echo "  $DIR/tg2qq <Telegram导出目录或表情文件夹> --out $DIR/out --preview --qq"
