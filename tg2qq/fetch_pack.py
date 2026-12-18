#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_pack — 通过公开的贴纸包解析接口,按 t.me 链接下载 Telegram 贴纸包原图。

不需要 Telegram 账号授权:贴纸包必须是公开的(能用 t.me/addstickers/... 打开)。
底层调用的是 z.tools 的公开贴纸下载工具接口(纯 HTTP,不执行其网页脚本)。

用法:
  ./fetch_pack https://t.me/addstickers/alanscucumber_by_fStikBot
  ./fetch_pack alanscucumber_by_fStikBot          # 直接给包名也行
  ./fetch_pack <链接1> <链接2> ... --out packs
  ./fetch_pack --list https://t.me/addstickers/xxx  # 只看信息,不下载

下载结果:
  packs/<包名>/001.webp、002.webm ...  + meta.json(标题、张数、每张类型/emoji)

然后转成 QQ 表情(按包分目录):
  ./tg2qq packs/ --out out --preview --qq
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://z.tools/api/t/telegram-stickers-downloader"
TOOL_PAGE = "https://z.tools/t/telegram-stickers-downloader"
UA = ("Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0")
DEFAULT_PROXY = "http://127.0.0.1:7897"
PACKS_DIR = Path(__file__).resolve().parent / "packs"


def log(msg):
    print(msg, flush=True)


def choose_proxy(cli_value):
    if cli_value is not None:
        return cli_value or None
    for k in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY"):
        if os.environ.get(k):
            return os.environ[k]
    return DEFAULT_PROXY


def make_opener(proxy, cookies: http.cookiejar.CookieJar | None = None):
    handlers = []
    if cookies is not None:
        handlers.append(urllib.request.HTTPCookieProcessor(cookies))
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    opener.addheaders = [
        ("User-Agent", UA),
        ("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.8"),
    ]
    return opener


def normalize_link(raw: str) -> str:
    s = raw.strip()
    if re.match(r"^[A-Za-z0-9_]+$", s):
        return f"https://t.me/addstickers/{s}"
    if s.startswith("tg://addstickers?set="):
        return "https://t.me/addstickers/" + s.split("=", 1)[1]
    if not s.startswith(("http://", "https://")):
        return "https://t.me/addstickers/" + s
    return s


def fetch_pack_data(link: str, proxy: str | None, timeout=60):
    # 先访问工具页拿 cookie,再调它前端用的同一个公开接口
    cookies = http.cookiejar.CookieJar()
    opener = make_opener(proxy, cookies)
    try:
        opener.open(TOOL_PAGE, timeout=timeout).read(1024)
    except Exception:
        pass
    api_url = API + "?url=" + urllib.parse.quote(link, safe="")
    req = urllib.request.Request(api_url, headers={
        "Accept": "application/json",
        "Referer": TOOL_PAGE,
        "Origin": "https://z.tools",
        "User-Agent": UA,
    })
    with opener.open(req, timeout=timeout) as r:
        payload = json.loads(r.read().decode("utf-8"))
    if not payload.get("success") or not payload.get("data"):
        raise RuntimeError(payload.get("message") or f"接口返回失败: {payload}")
    return payload["data"]


def sticker_ext(st: dict) -> str:
    path = st.get("file_path") or ""
    m = re.search(r"\.([A-Za-z0-9]{2,5})$", path)
    if m:
        return "." + m.group(1).lower()
    if st.get("is_video"):
        return ".webm"
    if st.get("is_animated"):
        return ".tgs"
    return ".webp"


def sanitize(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\n\r\t]+', "_", str(name))
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:80] or "pack"


def download_one(proxy, url, path: Path, timeout=90):
    opener = make_opener(proxy)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener.open(req, timeout=timeout) as r:
        data = r.read()
    if not data:
        raise RuntimeError("空文件")
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def cmd_fetch(args):
    proxy = choose_proxy(args.proxy)
    links = [normalize_link(x) for x in args.links]
    out_root = Path(args.out).expanduser().resolve() if args.out else PACKS_DIR
    out_root.mkdir(parents=True, exist_ok=True)
    for link in links:
        log(f"\n=== {link}")
        try:
            data = fetch_pack_data(link, proxy)
        except Exception as e:
            log(f"  获取失败: {type(e).__name__}: {e}")
            continue
        name = sanitize(data.get("name") or link.rstrip("/").split("/")[-1])
        title = data.get("title") or ""
        stickers = data.get("stickers") or []
        log(f"  包名: {name}  标题: {title}  共 {len(stickers)} 张"
            f"  (不可用 {data.get('unavailableCount', 0)})")
        if args.list:
            for i, st in enumerate(stickers, 1):
                log(f"   {i:>3}. {st.get('emoji','')} {sticker_ext(st)} "
                    f"{st.get('width')}x{st.get('height')} "
                    f"{round((st.get('file_size') or 0)/1024,1)}KB")
            continue
        folder = out_root / name
        folder.mkdir(parents=True, exist_ok=True)
        meta = {
            "name": name,
            "title": title,
            "source": link,
            "count": len(stickers),
            "downloaded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "files": [],
        }
        todo = []
        for i, st in enumerate(stickers, 1):
            ext = sticker_ext(st)
            fn = f"{i:03d}{ext}"
            meta["files"].append({
                "index": i, "file": fn, "emoji": st.get("emoji", ""),
                "type": st.get("type", ""),
                "is_animated": bool(st.get("is_animated")),
                "is_video": bool(st.get("is_video")),
                "file_size": st.get("file_size"),
                "file_path": st.get("file_path"),
            })
            p = folder / fn
            if p.exists() and p.stat().st_size > 0:
                continue
            url = st.get("file_url")
            if not url:
                log(f"  [{i:>3}/{len(stickers)}] 没有下载地址,跳过")
                continue
            todo.append((i, url, p))
        log(f"  需要下载 {len(todo)} 个文件 → {folder}")
        ok = fail = 0
        done = len(stickers) - len(todo)

        def worker(item):
            i, url, p = item
            last = None
            for attempt in range(3):
                try:
                    download_one(proxy, url, p)
                    return i, True, None
                except Exception as e:
                    last = e
                    time.sleep(0.5 * (attempt + 1))
            return i, False, last

        with cf.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
            for i, good, err in ex.map(worker, todo):
                if good:
                    ok += 1
                else:
                    fail += 1
                    log(f"  [{i:>3}/{len(stickers)}] 下载失败: {type(err).__name__}: {err}")
                total = ok + fail
                if total % 20 == 0 or total == len(todo):
                    log(f"  进度 {done + total}/{len(stickers)} (失败 {fail})")
        (folder / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"  完成: 新下载 {ok} 个,失败 {fail} 个,已存在 {done} 个 → {folder}")
        log(f"  转换: ./tg2qq {folder} --out out --preview --qq")


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="fetch_pack",
        description="按 t.me/addstickers 链接下载公开 Telegram 贴纸包原图(无需账号授权)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument("links", nargs="+", help="贴纸包链接或包名")
    ap.add_argument("--out", default=None, help=f"输出目录(默认 {PACKS_DIR})")
    ap.add_argument("--proxy", default=None,
                    help=f"HTTP 代理(默认环境变量或 {DEFAULT_PROXY};传空字符串禁用)")
    ap.add_argument("--jobs", type=int, default=6, help="并发下载数(默认 6)")
    ap.add_argument("--list", action="store_true", help="只列出贴纸信息,不下载")
    args = ap.parse_args(argv)
    cmd_fetch(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
