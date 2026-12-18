#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tg_collect — 用你的 Telegram 账号批量导出「所有已安装贴纸包」。

Telegram 客户端本身没有"导出全部已安装贴纸包"的按钮,所以这里走 MTProto
(Telethon):列出一账号下所有已安装/归档的贴纸包,再把每套贴纸的原图
(.tgs 动态 / .webp 静态 / .webm 视频)下载到 packs/<包名>/ 下,保留分类。

首次使用需要授权一次(只需一次):
  1. 浏览器挂代理打开 https://my.telegram.org ,用手机号登录
  2. 点 "API development tools",随便建一个应用,记下 api_id / api_hash
  3. 配置到本机(不会发到聊天里):
       ./tg_collect init --api-id 123456 --api-hash 0123abcd... --phone +8613800138000
  4. 发送登录验证码:
       ./tg_collect login-send
     Telegram App 里会收到一条登录验证码,把数字记下来
  5. 完成登录:
       ./tg_collect login-confirm --code 12345
     如果账号开了两步验证,再加 --password 你的密码

之后:
  ./tg_collect list                # 列出所有贴纸包(分类)
  ./tg_collect download --all      # 全部下载到 packs/<包名>/
  ./tg_collect download --set A,B  # 只下载指定包(short_name)

下载完转成 QQ 表情(按包分目录):
  ./tg2qq packs/ --out out --preview --qq

网络:默认走本机 clash 的 HTTP 代理 127.0.0.1:7897,可在配置里改 "proxy"。
配置文件:~/.config/tg2qq/telegram.json(600,含 api_hash/手机号);
会话文件:~/.config/tg2qq/tg.session(600,授权后生成,请勿外传)。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

HOME = Path(os.environ.get("TG2QQ_HOME") or (Path.home() / ".config" / "tg2qq"))
CONF = HOME / "telegram.json"
PENDING = HOME / "login_pending.json"
SESSION = HOME / "tg"
PACKS_DIR = Path(__file__).resolve().parent / "packs"
DEFAULT_PROXY = "http://127.0.0.1:7897"

MIME_EXT = {
    "application/x-tgsticker": ".tgs",
    "video/webm": ".webm",
    "image/webp": ".webp",
}


# ---------------------------------------------------------------- 基础工具
def die(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def ensure_home():
    HOME.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(HOME, 0o700)
    except OSError:
        pass


def load_conf():
    if not CONF.exists():
        die("还没有配置。先运行:\n"
            f"  {sys.argv[0]} init --api-id <id> --api-hash <hash> --phone +86...\n"
            "api_id/api_hash 在 https://my.telegram.org → API development tools 创建"
            "(浏览器需要挂代理)。")
    try:
        conf = json.loads(CONF.read_text())
    except Exception as e:
        die(f"配置文件损坏: {CONF} ({e})")
    for k in ("api_id", "api_hash"):
        if not conf.get(k):
            die(f"配置缺少 {k}: {CONF}")
    return conf


def save_conf(conf):
    ensure_home()
    CONF.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(CONF, 0o600)
    except OSError:
        pass


def parse_proxy(raw):
    if not raw:
        return None
    if "://" not in raw:
        raw = "http://" + raw
    u = urlparse(raw)
    ptype = {"http": "http", "https": "http", "socks5": "socks5",
             "socks5h": "socks5", "socks4": "socks4"}.get(u.scheme)
    if not ptype or not u.hostname:
        return None
    d = {"proxy_type": ptype, "addr": u.hostname, "port": u.port or 1080}
    if u.username:
        d["username"] = u.username
        d["password"] = u.password
    if ptype.startswith("socks"):
        d["rdns"] = True
    return d


def build_client(conf):
    from telethon.sync import TelegramClient
    proxy = parse_proxy(
        conf.get("proxy") or os.environ.get("TG_PROXY") or DEFAULT_PROXY)
    return TelegramClient(str(SESSION), int(conf["api_id"]),
                          str(conf["api_hash"]), proxy=proxy)


def connect_or_die(client):
    try:
        client.connect()
    except Exception as e:
        die(f"连接 Telegram 失败: {type(e).__name__}: {e}\n"
            f"检查代理设置(当前配置: {CONF})。")
    if not client.is_user_authorized():
        die("还没有登录。先运行 login-send,再用 login-confirm --code 验证码 完成登录。")


def print_user(client):
    try:
        me = client.get_me()
        if me:
            name = " ".join(x for x in [me.first_name, me.last_name] if x)
            print(f"已登录: {name} (@{me.username}) id={me.id}"
                  f"{' [Bot]' if me.bot else ''}")
    except Exception:
        pass


# ---------------------------------------------------------------- 贴纸包列表
def set_kind(s):
    if getattr(s, "videos", False):
        return "video"
    if getattr(s, "animated", False):
        return "animated"
    if getattr(s, "masks", False):
        return "mask"
    if getattr(s, "emojis", False):
        return "emoji"
    return "static"


def fetch_sets(client, include_archived=True):
    from telethon import functions
    sets = []
    res = client(functions.messages.GetAllStickersRequest(hash=0))
    for s in (getattr(res, "sets", None) or []):
        sets.append(s)
    if include_archived:
        offset = 0
        guard = 0
        while guard < 200:
            guard += 1
            r = client(functions.messages.GetArchivedStickersRequest(
                offset_id=offset, limit=100))
            chunk = getattr(r, "sets", None) or []
            for covered in chunk:
                s = getattr(covered, "set", covered)
                sets.append(s)
            if len(chunk) < 100:
                break
            offset = getattr(chunk[-1], "id", None) or getattr(
                getattr(chunk[-1], "set", None), "id", 0)
            if not offset:
                break
    seen, uniq = set(), []
    for s in sets:
        sid = getattr(s, "id", None)
        if sid is None or sid in seen:
            continue
        seen.add(sid)
        uniq.append(s)
    return uniq


def set_title(s):
    return getattr(s, "title", "") or getattr(s, "short_name", "") or str(getattr(s, "id", "?"))


def sanitize(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\n\r\t]+', "_", str(name))
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:80] or "pack"


def folder_name(index, s):
    # 目录名只用 short_name(不再加 01_ 前缀):这样才能和 `fetch_pack` 下载的目录、
    # 以及上一次同步的结果对上,重复执行 `download --all` 时按"文件已存在"跳过,
    # 而不是每次都整库重下。
    short = getattr(s, "short_name", "") or ""
    return sanitize(short or f"{index:02d}_{set_title(s)}")


STICKER_SUFFIXES = (".tgs", ".webp", ".webm")


def load_deleted(path):
    """读取"用户主动删除"的包名黑名单(短名 → 信息)。"""
    if not path:
        return {}
    try:
        data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
        return dict(data.get("deleted") or {})
    except Exception:
        return {}


def local_sticker_count(folder: Path) -> int:
    if not folder.is_dir():
        return 0
    return sum(1 for f in folder.iterdir()
               if f.is_file() and f.suffix.lower() in STICKER_SUFFIXES)


def load_failed(folder: Path) -> set:
    """已确认下载失败的文件(如 TG 服务端坏文件),不再反复重试。"""
    try:
        data = json.loads((folder / "_failed.json").read_text(encoding="utf-8"))
        return set(data.get("failed") or [])
    except Exception:
        return set()


def mime_ext(doc):
    return MIME_EXT.get((getattr(doc, "mime_type", "") or "").lower(), ".bin")


def alt_emoji(doc):
    for a in (getattr(doc, "attributes", None) or []):
        alt = getattr(a, "alt", None)
        if alt:
            return alt
    return ""


def get_documents(client, s):
    from telethon import functions, types
    try:
        res = client(functions.messages.GetStickerSetRequest(
            stickerset=types.InputStickerSetID(
                id=s.id, access_hash=s.access_hash),
            hash=0))
    except Exception:
        short = getattr(s, "short_name", "") or ""
        if not short:
            raise
        res = client(functions.messages.GetStickerSetRequest(
            stickerset=types.InputStickerSetShortName(short_name=short),
            hash=0))
    docs = getattr(res, "documents", None) or []
    return list(docs)


# ---------------------------------------------------------------- 子命令
def cmd_init(args):
    conf = {}
    if CONF.exists():
        try:
            conf = json.loads(CONF.read_text())
        except Exception:
            conf = {}
    if args.api_id:
        conf["api_id"] = int(args.api_id)
    if args.api_hash:
        conf["api_hash"] = args.api_hash.strip()
    if args.phone:
        conf["phone"] = args.phone.strip()
    if args.proxy is not None:
        conf["proxy"] = args.proxy
    if not conf.get("api_id") or not conf.get("api_hash"):
        die("需要 --api-id 和 --api-hash")
    save_conf(conf)
    print(f"已写入配置: {CONF}(权限 600)")
    print(f"  api_id = {conf['api_id']}")
    print(f"  phone  = {conf.get('phone', '(未设置)')}")
    print(f"  proxy  = {conf.get('proxy') or DEFAULT_PROXY + ' (默认)'}")
    print("\n下一步: ./tg_collect login-send")


def cmd_login_send(args):
    conf = load_conf()
    if not conf.get("phone"):
        die(f"配置里没有 phone,先运行 init --phone +86... (或手动加进 {CONF})")
    client = build_client(conf)
    try:
        client.connect()
        if client.is_user_authorized():
            print("已经登录过了,无需重新授权。")
            print_user(client)
            return
        sent = client.send_code_request(conf["phone"])
        ensure_home()
        PENDING.write_text(json.dumps({
            "phone": conf["phone"],
            "phone_code_hash": sent.phone_code_hash,
            "sent_at": __import__("time").time(),
        }), encoding="utf-8")
        try:
            os.chmod(PENDING, 0o600)
        except OSError:
            pass
        print(f"验证码已发送到 Telegram 账号 {conf['phone']}。")
        print("到 Telegram App 里查看登录验证码,然后运行:")
        print(f"  {sys.argv[0]} login-confirm --code <验证码> [--password 两步验证密码]")
    except Exception as e:
        die(f"发送验证码失败: {type(e).__name__}: {e}")
    finally:
        client.disconnect()


def cmd_login_confirm(args):
    conf = load_conf()
    if not PENDING.exists():
        die("没有待确认的登录,先运行 login-send。")
    pending = json.loads(PENDING.read_text())
    client = build_client(conf)
    try:
        client.connect()
        if client.is_user_authorized():
            print("已经登录过了。")
            print_user(client)
            PENDING.unlink(missing_ok=True)
            return
        from telethon.errors import SessionPasswordNeededError
        try:
            client.sign_in(phone=pending["phone"], code=args.code,
                           phone_code_hash=pending["phone_code_hash"])
        except SessionPasswordNeededError:
            password = args.password
            if not password and args.password_file:
                password = Path(args.password_file).expanduser().read_text().strip()
            if not password:
                die("该账号开启了两步验证,请加 --password 或 --password-file 后重试。")
            client.sign_in(password=password)
        PENDING.unlink(missing_ok=True)
        print("登录成功,会话已保存在:", SESSION.with_suffix(".session"))
        print_user(client)
        print("\n下一步: ./tg_collect list")
    except SystemExit:
        raise
    except Exception as e:
        die(f"登录失败: {type(e).__name__}: {e}")
    finally:
        client.disconnect()


def cmd_status(args):
    conf = load_conf()
    print(f"配置: {CONF}")
    print(f"  api_id = {conf.get('api_id')}")
    print(f"  phone  = {conf.get('phone', '(未设置)')}")
    print(f"  proxy  = {conf.get('proxy') or DEFAULT_PROXY + ' (默认)'}")
    print(f"  会话   = {SESSION.with_suffix('.session')}"
          f" {'(存在)' if SESSION.with_suffix('.session').exists() else '(还没有)'}")
    client = build_client(conf)
    try:
        client.connect()
        if client.is_user_authorized():
            print_user(client)
        else:
            print("未登录:先 login-send → login-confirm")
    except Exception as e:
        print(f"连接失败: {type(e).__name__}: {e}")
    finally:
        client.disconnect()


def cmd_list(args):
    conf = load_conf()
    client = build_client(conf)
    try:
        connect_or_die(client)
        print_user(client)
        sets = fetch_sets(client, include_archived=not args.no_archived)
        print(f"\n共 {len(sets)} 套贴纸包:\n")
        index = []
        for i, s in enumerate(sets, 1):
            short = getattr(s, "short_name", "") or ""
            kind = set_kind(s)
            count = getattr(s, "count", 0)
            archived = bool(getattr(s, "archived", False))
            print(f"{i:>3}. {set_title(s)}"
                  f"  [{short or '-'}]"
                  f"  {kind} · {count} 张"
                  f"{' · 已归档' if archived else ''}")
            index.append({
                "index": i,
                "id": s.id,
                "access_hash": s.access_hash,
                "title": set_title(s),
                "short_name": short,
                "count": count,
                "kind": kind,
                "archived": archived,
            })
        PACKS_DIR.mkdir(parents=True, exist_ok=True)
        idx_file = PACKS_DIR / "index.json"
        idx_file.write_text(json.dumps(index, ensure_ascii=False, indent=2),
                            encoding="utf-8")
        print(f"\n索引已写入: {idx_file}")
        print("下载全部: ./tg_collect download --all")
        print("下载指定: ./tg_collect download --set " +
              ",".join(x["short_name"] for x in index[:3] if x["short_name"]) + ",...")
    finally:
        client.disconnect()


def cmd_forget(args):
    """把指定的包标记为「主动删除」:以后同步/增量下载不会再把它们下回来。"""
    path = (Path(args.deleted_file).expanduser() if args.deleted_file
            else Path.home() / ".config" / "QQ" / "tg_deleted.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    deleted = dict(data.get("deleted") or {})
    for x in (args.set or "").split(","):
        x = x.strip()
        if not x:
            continue
        if getattr(args, "undo", False):
            deleted.pop(x, None)
        else:
            deleted[x] = {"ts": time.time(), "title": "manual"}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"deleted": deleted}, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    print(f"已标记 {len(deleted)} 个包为主动删除 → {path}")
    if deleted:
        print("  " + ", ".join(sorted(deleted)))


def cmd_download(args):
    conf = load_conf()
    client = build_client(conf)
    out_root = Path(args.out).expanduser() if args.out else PACKS_DIR
    deleted = load_deleted(getattr(args, "deleted_file", None))
    try:
        connect_or_die(client)
        print_user(client)
        sets = fetch_sets(client, include_archived=not args.no_archived)
        if not sets:
            print("账号里没有已安装贴纸包。")
            return
        if args.set:
            wanted = {x.strip() for x in args.set.split(",") if x.strip()}
            selected = [s for s in sets
                        if (getattr(s, "short_name", "") in wanted)
                        or (set_title(s) in wanted)]
            missing = wanted - {getattr(s, "short_name", "") for s in selected} \
                - {set_title(s) for s in selected}
            if missing:
                print(f"[警告] 没找到这些包: {', '.join(sorted(missing))}")
        else:
            selected = sets
        out_root.mkdir(parents=True, exist_ok=True)
        print(f"\n对比 {len(selected)} 套贴纸包(只下新增/缺的;主动删除的不再下载)\n")
        total_files = 0
        skipped_fresh = skipped_deleted = 0
        for i, s in enumerate(selected, 1):
            title = set_title(s)
            short = getattr(s, "short_name", "") or ""
            folder = out_root / folder_name(i, s)
            if short and short in deleted:
                skipped_deleted += 1
                print(f"[{i}/{len(selected)}] {title}  [{short}]: 已主动删除，跳过")
                continue
            expected = getattr(s, "count", 0) or 0
            failed_before = load_failed(folder)
            local = local_sticker_count(folder)
            if expected and local + len(failed_before) >= expected:
                skipped_fresh += 1
                print(f"[{i}/{len(selected)}] {title}  [{short}]: 本地已是最新({local} 张)，跳过")
                continue
            folder.mkdir(parents=True, exist_ok=True)
            try:
                docs = get_documents(client, s)
            except Exception as e:
                print(f"[{i}/{len(selected)}] {title}: 获取失败 {type(e).__name__}: {e}")
                continue
            meta = {
                "title": title,
                "short_name": short,
                "count": len(docs),
                "kind": set_kind(s),
                "archived": bool(getattr(s, "archived", False)),
                "files": [],
                "emojis": [],
            }
            print(f"[{i}/{len(selected)}] {title}  [{short or '-'}]  {len(docs)} 张 → {folder.name}/")
            failed_now = []
            for j, doc in enumerate(docs, 1):
                ext = mime_ext(doc)
                f = folder / f"{j:03d}{ext}"
                meta["files"].append(f.name)
                meta["emojis"].append(alt_emoji(doc))
                if f.exists() and f.stat().st_size > 0:
                    continue
                try:
                    client.download_media(doc, file=str(f))
                    total_files += 1
                except Exception as e:
                    failed_now.append(f.name)
                    print(f"    [{j}/{len(docs)}] 下载失败: {type(e).__name__}: {e}")
            (folder / "meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            if failed_now:
                (folder / "_failed.json").write_text(
                    json.dumps({"failed": sorted(failed_now)}, ensure_ascii=False),
                    encoding="utf-8")
            else:
                (folder / "_failed.json").unlink(missing_ok=True)
            print(f"    完成(本次新下载 {total_files if failed_now else max(0, len(docs) - len(failed_before) - (local - 0))} 个文件)")
        print(f"\n对比完成: 新下载 {total_files} 个文件; "
              f"{skipped_fresh} 套已是最新; {skipped_deleted} 套已主动删除跳过")
        print(f"全部完成: {out_root}")
        print("下一步转换(按包分目录,并复制到 QQ 可见目录):")
        print(f"  ./tg2qq {out_root} --out out --preview --qq")
    finally:
        client.disconnect()


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="tg_collect",
        description="用 Telegram 账号批量导出全部贴纸包(保留分类)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="写入 api_id/api_hash/phone 配置")
    p.add_argument("--api-id", required=False)
    p.add_argument("--api-hash", required=False)
    p.add_argument("--phone", required=False, help="含国家码,如 +8613800138000")
    p.add_argument("--proxy", default=None,
                   help=f"HTTP/SOCKS 代理(默认 {DEFAULT_PROXY};传空字符串禁用)")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("status", help="查看配置与登录状态")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("login-send", help="发送登录验证码")
    p.set_defaults(func=cmd_login_send)

    p = sub.add_parser("login-confirm", help="输入验证码完成登录")
    p.add_argument("--code", required=True)
    p.add_argument("--password", default=None, help="两步验证密码(如有)")
    p.add_argument("--password-file", default=None,
                   help="从文件读取两步验证密码(比在聊天里发密码安全)")
    p.set_defaults(func=cmd_login_confirm)

    p = sub.add_parser("list", help="列出所有已安装贴纸包")
    p.add_argument("--no-archived", action="store_true", help="不包含已归档的包")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("forget", help="标记包为主动删除(同步不再下载)")
    p.add_argument("--set", required=True, help="逗号分隔 short_name")
    p.add_argument("--deleted-file", default=None,
                   help="黑名单文件(默认 ~/.config/QQ/tg_deleted.json)")
    p.add_argument("--undo", action="store_true", help="撤销标记(恢复同步下载)")
    p.set_defaults(func=cmd_forget)

    p = sub.add_parser("download", help="下载贴纸包原文件")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true", help="下载全部")
    g.add_argument("--set", default="", help="只下载这些包,逗号分隔 short_name/title")
    p.add_argument("--out", default=None, help=f"输出目录(默认 {PACKS_DIR})")
    p.add_argument("--deleted-file", default=None,
                   help="用户主动删除的包名黑名单(JSON,跳过不再下载)")
    p.add_argument("--no-archived", action="store_true")
    p.set_defaults(func=cmd_download)

    args = ap.parse_args(argv)
    try:
        args.func(args)
    except SystemExit:
        raise
    except Exception as e:  # 不给用户抛 traceback,给一句可读错误
        die(f"错误: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
