#!/usr/bin/env bash
# 启动贴纸包管理小应用（本地 Web），并尝试打开浏览器
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${QQSTICKER_PORT:-8788}"
if ! curl -s --max-time 1 "http://127.0.0.1:${PORT}/api/state" >/dev/null 2>&1; then
  setsid nohup python3 "$DIR/qqsticker_app.py" >> "$DIR/qqsticker_app.log" 2>&1 &
  for i in $(seq 1 30); do
    sleep 0.2
    curl -s --max-time 1 "http://127.0.0.1:${PORT}/api/state" >/dev/null 2>&1 && break
  done
fi
if [ "${1:-}" != "--no-open" ]; then
  xdg-open "http://127.0.0.1:${PORT}/" >/dev/null 2>&1 || true
fi
echo "http://127.0.0.1:${PORT}/"
