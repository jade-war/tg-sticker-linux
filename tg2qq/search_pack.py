#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""search_pack — 没连 Telegram 时,用网页目录/搜索来找 TG 贴纸包。

数据来源:
  1. combot.org 的贴纸目录搜索(英文名/关键词效果最好)
  2. DeepSeek 官方网页搜索(中文关键词也能搜,会命中 tgstickers.su / tlgrms.ru /
     tgpics.com / combot 等贴纸目录站,从 URL 里还原包名)

用法:
  ./search_pack cat                 # 搜关键词
  ./search_pack 猫咪 --limit 15     # 中文关键词
  ./search_pack cat --check         # 顺便验证每个包能否解析(张数/标题)
  ./search_pack cat --json          # JSON 输出

找到包名后:
  ./fetch_pack <t.me/addstickers/包名>     # 下载整包
  ./tg2qq packs --out out-packs --preview --qq   # 转成 QQ 表情
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0"
DEFAULT_PROXY = "http://127.0.0.1:7897"
COMBOT = "https://combot.org/telegram/stickers?q={}"
DSWEB = Path(os.environ.get("DSWEB_HELPER") or (Path.home() / "deepseek" / "webapi" / "dsweb.py"))

# 目录站 URL -> 包名
NAME_PATTERNS = [
    r"t\.me/(?:addstickers|s)/([A-Za-z0-9_]+)",
    r"tgstickers\.su/sticker/([A-Za-z0-9_]+)",
    r"tlgrms\.ru/(?:stickers|sticker)/[^/]+/([A-Za-z0-9_]+)",
    r"tgpics\.com/(?:[a-z]{2}/)?stickers/([A-Za-z0-9_]+)",
    r"combot\.org/stickers/([A-Za-z0-9_]+)",
    r"tlgrm\.eu/stickers/([A-Za-z0-9_]+)",
    r"sticker-collection\.com/([A-Za-z0-9_]+)",
    r"t\.me/addstickers/([A-Za-z0-9_]+)",
]


def local_pack_names():
    """已经在本地（QQ 转换目录 / 下载源 / 面板清单）的包名，搜索时可排除"""
    names = set()
    home = Path.home()
    bases = [
        home / "qq" / "tg2qq" / "qq-png",
        home / "qq" / "tg2qq" / "qq-gif",
        Path(__file__).resolve().parent / "packs",
    ]
    for b in bases:
        try:
            if b.is_dir():
                for d in b.iterdir():
                    if d.is_dir():
                        names.add(d.name.lower())
        except Exception:
            pass
    try:
        man = json.loads((home / ".config" / "QQ" / "tg_stickers.json").read_text(encoding="utf-8"))
        for p in man.get("packs", []):
            if p.get("dir"):
                names.add(str(p["dir"]).lower())
            for f in p.get("files", [])[:1]:
                pass
    except Exception:
        pass
    return names


def make_opener(proxy):
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    opener.addheaders = [("User-Agent", UA)]
    return opener


def http_get(url, proxy, timeout=25):
    last = None
    for p in ([proxy] if proxy else []) + [None]:
        try:
            opener = make_opener(p)
            with opener.open(url, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
    raise last


def search_combot(keyword, proxy):
    """combot.org 目录搜索,解析页面里的 JSON-LD ItemList。"""
    url = COMBOT.format(urllib.parse.quote(keyword))
    try:
        html = http_get(url, proxy).decode("utf-8", "ignore")
    except Exception as e:
        print(f"[combot] 搜索失败: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    if not m:
        return []
    try:
        doc = json.loads(m.group(1))
        items = doc["@graph"][0]["mainEntity"]["itemListElement"]
    except Exception:
        return []
    out = []
    for it in items:
        u = it.get("url") or ""
        name = as_pack_name(u)
        if not name:
            continue
        out.append({
            "title": (it.get("name") or "").strip(),
            "name": name,
            "source": "combot",
        })
    return out


def as_pack_name(url):
    for pat in NAME_PATTERNS:
        m = re.search(pat, url)
        if m:
            return m.group(1)
    return ""


def search_web(keyword, proxy, limit=10):
    """用 DeepSeek 官方搜索 API 找贴纸目录页,从 URL 还原包名。"""
    if not DSWEB.exists():
        print(f"[web] 找不到 {DSWEB},跳过网页搜索", file=sys.stderr)
        return []
    query = f"t.me addstickers {keyword} telegram sticker pack"
    env = os.environ.copy()
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
              "ALL_PROXY", "all_proxy"):
        env.pop(k, None)
    try:
        r = subprocess.run([sys.executable, str(DSWEB), "search", query,
                            "-n", str(limit), "--compact"],
                           capture_output=True, text=True, timeout=60, env=env)
    except Exception as e:
        print(f"[web] 搜索失败: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    out = []
    for line in r.stdout.splitlines():
        parts = [x.strip() for x in line.split("|")]
        if len(parts) < 3:
            continue
        title, url = parts[-2], parts[-1]
        name = as_pack_name(url)
        if not name:
            continue
        # 标题去掉目录站后缀
        title = re.sub(r"\s*[-|—]\s*(Telegram|TG\w*).*$", "", title).strip()
        out.append({"title": title, "name": name, "source": "web",
                    "url": url})
    return out


def verify(entry, proxy):
    """用 z.tools 的公开接口验证包是否存在,返回 (title, count) 或 None。"""
    try:
        from fetch_pack import fetch_pack_data
        d = fetch_pack_data(
            f"https://t.me/addstickers/{entry['name']}", proxy)
        return (d.get("title") or "", len(d.get("stickers") or []))
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="search_pack", description="没连 Telegram 时按关键词搜贴纸包",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("keyword", nargs="+", help="关键词(英文效果最好;中文走网页搜索)")
    ap.add_argument("--limit", type=int, default=12, help="网页搜索条数(默认 12)")
    ap.add_argument("--proxy", default=None,
                    help=f"HTTP 代理(默认环境变量或 {DEFAULT_PROXY};传空字符串禁用)")
    ap.add_argument("--check", action="store_true",
                    help="逐个验证候选包(会调 z.tools 接口,稍慢)")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--exclude-local", action="store_true",
                    help="只显示本地还没有的包（按已下载/已转换目录名匹配）")
    args = ap.parse_args(argv)

    kw = " ".join(args.keyword)
    proxy = args.proxy
    if proxy is None:
        for k in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY"):
            if os.environ.get(k):
                proxy = os.environ[k]
                break
        else:
            proxy = DEFAULT_PROXY
    if proxy == "":
        proxy = None

    results = []
    results.extend(search_combot(kw, proxy))
    results.extend(search_web(kw, proxy, args.limit))

    # 去重(保留先出现的,合并来源)
    seen, uniq = {}, []
    for r in results:
        key = r["name"].lower()
        if key in seen:
            srcs = seen[key]["source"].split("+")
            if r["source"] not in srcs:
                seen[key]["source"] = seen[key]["source"] + "+" + r["source"]
            continue
        seen[key] = r
        uniq.append(r)

    if args.exclude_local:
        local = local_pack_names()
        before = len(uniq)
        uniq = [r for r in uniq if (r.get("name") or "").lower() not in local]
        print(f"[本地已排除 {before - len(uniq)} 个]", file=sys.stderr)

    if args.check:
        for i, r in enumerate(uniq, 1):
            print(f"验证 {i}/{len(uniq)}: {r['name']} ...", file=sys.stderr, end="\r")
            v = verify(r, proxy)
            if v:
                r["title"] = v[0] or r["title"]
                r["count"] = v[1]
            else:
                r["count"] = -1  # 解析失败
        print(" " * 60, file=sys.stderr, end="\r")

    if args.json:
        print(json.dumps(uniq, ensure_ascii=False, indent=2))
        return

    if not uniq:
        print(f"没有搜到与「{kw}」相关的贴纸包。")
        return
    print(f"\n与「{kw}」相关的贴纸包(共 {len(uniq)} 个):\n")
    for i, r in enumerate(uniq, 1):
        cnt = f" · {r['count']} 张" if r.get("count", 0) > 0 else (
            " · 解析失败" if r.get("count") == -1 else "")
        print(f"{i:>3}. {r['title'] or '(无标题)'}{cnt}")
        print(f"     https://t.me/addstickers/{r['name']}   [{r['source']}]")
    print("\n下载其中某个: ./fetch_pack https://t.me/addstickers/<包名>")
    print("下载后转换:     ./tg2qq packs --out out-packs --preview --qq")


if __name__ == "__main__":
    main()
