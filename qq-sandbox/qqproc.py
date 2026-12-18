#!/usr/bin/env python3
"""按 /proc/*/cmdline 精确查找 QQ 启动器进程。

为什么需要它：`pgrep -f 'qq-sandbox.sh'` 会匹配到**执行这条命令的 shell 自己**
（命令行里就含该字符串），导致 kill 自杀/命令静默失败（本项目踩过两次）。
本脚本：
  * 只比较 argv 元素与目标路径是否**完全相等**（不做整行子串匹配）；
  * 排除自身以及自身所有祖先进程。

用法：
  qqproc.py                      # 列出所有 qq-sandbox.sh 进程
  qqproc.py --pids               # 只输出 PID（方便 kill $(...)）
  qqproc.py /path/to/other.sh    # 查其它脚本
"""
import os
import sys

DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qq-sandbox.sh")


def ancestors(pid: int):
    out = set()
    while pid and pid > 1:
        out.add(pid)
        try:
            st = open(f"/proc/{pid}/stat").read()
            pid = int(st[st.rfind(")") + 2:].split()[1])
        except Exception:
            break
    return out


def main() -> int:
    args = [a for a in sys.argv[1:]]
    pids_only = "--pids" in args
    args = [a for a in args if a != "--pids"]
    target = (args[0] if args else DEFAULT).encode()
    skip = ancestors(os.getpid())
    found = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        pid = int(d)
        if pid in skip:
            continue
        try:
            raw = open(f"/proc/{pid}/cmdline", "rb").read()
        except Exception:
            continue
        if not raw:
            continue
        argv = [a for a in raw.split(b"\0") if a]
        if target in argv:
            found.append((pid, b" ".join(argv).decode(errors="replace")))
    for pid, cmd in sorted(found):
        print(pid if pids_only else f"{pid} {cmd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
