#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qq_add_watcher — QQ 贴纸面板的"按链接添加 / 永久删除"宿主常驻进程。

QQ 面板把请求写到 ~/.config/QQ/tg_add_request.json：
  {"id": 123, "action": "add",   "url": "https://t.me/addstickers/LLM_Moe"}
  {"id": 124, "action": "purge", "name": "...", "dir": "...", "sub": "qq-png"}
  {"id": 125, "action": "purge", "loose": true, "files": ["~/qq/.../x.png", ...]}

进度写到 tg_add_progress.json，结果写到 tg_add_status.json，QQ 面板轮询这两个文件。
"""
import json, os, re, shutil, subprocess, sys, time, traceback
from pathlib import Path

HOME = Path.home()
TG2QQ = Path(__file__).resolve().parent
QQ = HOME / ".config" / "QQ"
REQ = QQ / "tg_add_request.json"
STAT = QQ / "tg_add_status.json"
PROG = QQ / "tg_add_progress.json"
SYNC_STATE = QQ / "tg_sync_state.json"
RESULTS = QQ / "tg_add_results.jsonl"
TG_HOME = HOME / ".config" / "tg2qq"
LOG = QQ / "tg_add_watcher.log"
QQ_STICKERS = HOME / "qq" / "tg2qq"
DELETED = QQ / "tg_deleted.json"


def load_deleted():
    """用户主动删除的包(短名黑名单),同步时不再重新下载。"""
    try:
        d = json.loads(DELETED.read_text(encoding="utf-8"))
        return dict(d.get("deleted") or {})
    except Exception:
        return {}


def save_deleted(m):
    try:
        atomic_write_json(DELETED, {"deleted": m})
    except Exception:
        pass


def mark_deleted(slug, title=""):
    m = load_deleted()
    m[slug] = {"ts": time.time(), "title": title}
    save_deleted(m)
    log("tombstone + " + slug)


def unmark_deleted(slug):
    m = load_deleted()
    if slug in m:
        m.pop(slug, None)
        save_deleted(m)
        log("tombstone - " + slug)


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n"
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def atomic_write_json(path, d):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def write_status(d):
    try:
        if PROG.exists():
            PROG.unlink()
    except Exception:
        pass
    try:
        # 结果留一份到 journal：QQ 面板桥接和外部管理应用都会轮询，单一 status 文件会被抢读
        with RESULTS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
        if RESULTS.stat().st_size > 512 * 1024:
            lines = RESULTS.read_text(encoding="utf-8", errors="ignore").splitlines()[-200:]
            RESULTS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass
    atomic_write_json(STAT, d)


class Progress:
    def __init__(self, rid, name):
        self.rid = rid
        self.name = name
        self.last = 0.0

    def put(self, phase, cur, total, text=None, force=False):
        now = time.time()
        if not force and now - self.last < 0.25:
            return
        self.last = now
        pct = int(cur * 100 / total) if total else 0
        if text is None:
            if phase == "download":
                text = "下载中 %s/%s" % (cur, total) if total else "准备下载…"
            elif phase == "convert":
                text = "转换中 %s/%s" % (cur, total) if total else "转换中…"
            else:
                text = "整理文件…"
        atomic_write_json(PROG, {
            "id": self.rid, "name": self.name, "phase": phase,
            "cur": cur, "total": total, "pct": pct, "text": text, "ts": now,
        })

    def done(self):
        try:
            if PROG.exists():
                PROG.unlink()
        except Exception:
            pass


def parse_slug(url):
    url = (url or "").strip()
    m = re.search(r"t\.me/addstickers/([A-Za-z0-9_]+)", url)
    if m:
        return m.group(1)
    m = re.match(r"^[A-Za-z0-9_]{3,64}$", url)
    return url if m else None


def run_stream(cmd, cwd, prog=None, phase="download"):
    """运行命令并把进度写进 prog；返回 (returncode, 输出尾部)。"""
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    p = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1, env=env)
    tail = []
    try:
        for line in p.stdout:
            tail.append(line)
            if len(tail) > 200:
                tail.pop(0)
            if prog is None:
                continue
            if phase == "download":
                m = re.search(r"进度\s+(\d+)\s*/\s*(\d+)", line)
                if not m:
                    m = re.search(r"需要下载\s+(\d+)\s+个文件", line)
                    if m:
                        total = int(m.group(1))
                        prog.put("download", 0, total, force=True)
                        continue
                if not m:
                    m = re.search(r"\[(\d+)\s*/\s*(\d+)\]", line)
                if m:
                    cur, total = int(m.group(1)), int(m.group(2))
                    prog.put("download", cur, total)
            else:
                m = re.search(r"\[(\d+)\s*/\s*(\d+)\]", line)
                if m:
                    cur, total = int(m.group(1)), int(m.group(2))
                    prog.put("convert", cur, total)
    finally:
        p.wait()
    return p.returncode, "".join(tail)


def do_add(rid, url):
    slug = parse_slug(url)
    log(f"add request id={rid} url={url!r} slug={slug!r}")
    if not slug:
        write_status({"id": rid, "state": "error", "error": "链接格式不对，应为 https://t.me/addstickers/包名"})
        return
    prog = Progress(rid, slug)
    try:
        prog.put("download", 0, 0, "准备下载…", force=True)
        start_ts = time.time()
        rc, out = run_stream([sys.executable, "fetch_pack.py", slug], TG2QQ, prog, "download")
        log("fetch rc=%s tail=%s" % (rc, out[-400:].replace("\n", " ")))
        if rc != 0 or "获取失败" in out or "完成:" not in out:
            msg = ""
            for line in out.splitlines():
                if "获取失败" in line or "失败" in line or "错误" in line:
                    msg = line.strip()
            raise RuntimeError("下载失败：" + (msg or out[-200:].strip() or "未知错误"))
        pack_dir = TG2QQ / "packs" / slug
        if not pack_dir.is_dir():
            cands = re.findall(r"→\s*(\S*packs/\S+)", out)
            for c in reversed(cands):
                cand = Path(c.strip())
                try:
                    if cand.is_dir() and cand.stat().st_mtime >= start_ts - 30:
                        pack_dir = cand
                        slug = cand.name
                        break
                except OSError:
                    continue
        if not pack_dir.is_dir():
            raise RuntimeError("下载目录不存在：" + slug)
        title = slug
        meta_p = pack_dir / "meta.json"
        if meta_p.is_file():
            try:
                title = json.loads(meta_p.read_text(encoding="utf-8")).get("title") or slug
            except Exception:
                pass
        prog.name = title
        prog.put("convert", 0, 0, "转换中…", force=True)
        out_dir = Path("/tmp") / ("tgadd_out_%s" % rid)
        shutil.rmtree(out_dir, ignore_errors=True)
        rc, out = run_stream([str(TG2QQ / "tg2qq"), f"packs/{slug}", "--out", str(out_dir)], TG2QQ, prog, "convert")
        log("convert rc=%s tail=%s" % (rc, out[-400:].replace("\n", " ")))
        if rc != 0:
            raise RuntimeError("转换失败：" + (out[-300:].strip()))
        prog.put("final", 0, 0, "整理文件…", force=True)
        added = 0
        for sub, ext in (("qq-png", ".png"), ("qq-gif", ".gif")):
            src = out_dir / sub
            if not src.is_dir():
                continue
            dst = QQ_STICKERS / sub / slug
            dst.mkdir(parents=True, exist_ok=True)
            for f in src.iterdir():
                if f.is_file() and f.suffix.lower() == ext:
                    shutil.copy2(f, dst / f.name)
                    added += 1
        shutil.rmtree(out_dir, ignore_errors=True)
        rc, out = run_stream([sys.executable, "build_manifest.py"], TG2QQ)
        log("manifest rc=%s out=%s" % (rc, (out or "").strip()))
        if rc != 0:
            raise RuntimeError("重建清单失败：" + (out[-300:].strip()))
        unmark_deleted(slug)
        write_status({"id": rid, "state": "ok", "action": "add", "slug": slug, "name": title, "added": added})
        log(f"ADD OK id={rid} {slug} ({title}) +{added}")
    except Exception as e:
        log("ADD ERROR id=%s: %s\n%s" % (rid, e, traceback.format_exc()[-800:]))
        write_status({"id": rid, "state": "error", "action": "add", "slug": slug, "error": str(e)})
    finally:
        prog.done()


def do_purge(req):
    rid = req.get("id")
    name = req.get("name", "")
    dirn = (req.get("dir") or "").strip()
    sub = (req.get("sub") or "").strip()
    loose = bool(req.get("loose"))
    log(f"purge request id={rid} name={name!r} dir={dirn!r} sub={sub!r} loose={loose}")
    try:
        if loose:
            files = req.get("files") or []
            roots = [(QQ_STICKERS / "qq-png").resolve(), (QQ_STICKERS / "qq-gif").resolve()]
            removed = 0
            for f in files:
                try:
                    fp = Path(f).resolve()
                except Exception:
                    continue
                if fp.parent not in roots or not fp.is_file():
                    continue
                fp.unlink()
                removed += 1
            rc, out = run_stream([sys.executable, "build_manifest.py"], TG2QQ)
            if rc != 0:
                raise RuntimeError("重建清单失败：" + (out[-300:].strip()))
            write_status({"id": rid, "state": "ok", "action": "purge", "name": name, "slug": "loose", "removed": removed})
            log(f"PURGE LOOSE OK id={rid} removed {removed}")
            return
        if not re.match(r"^[A-Za-z0-9_]+$", dirn or ""):
            raise RuntimeError("包目录名不合法")
        if sub not in ("qq-png", "qq-gif", "both"):
            raise RuntimeError("未知目录类型")
        removed = 0
        subs = ("qq-png", "qq-gif") if sub == "both" else (sub,)
        for s in subs:
            target = QQ_STICKERS / s / dirn
            if target.is_dir():
                removed += sum(1 for f in target.iterdir() if f.is_file())
                shutil.rmtree(target)
        remain_other = any((QQ_STICKERS / s / dirn).is_dir()
                           for s in ("qq-png", "qq-gif"))
        if not remain_other:
            src = TG2QQ / "packs" / dirn
            if src.is_dir():
                shutil.rmtree(src)
            # 记录"主动删除",同步时不再把它重新下回来
            mark_deleted(dirn, name)
        rc, out = run_stream([sys.executable, "build_manifest.py"], TG2QQ)
        if rc != 0:
            raise RuntimeError("重建清单失败：" + (out[-300:].strip()))
        write_status({"id": rid, "state": "ok", "action": "purge", "name": name, "slug": dirn, "removed": removed})
        log(f"PURGE OK id={rid} {dirn} removed {removed}")
    except Exception as e:
        log("PURGE ERROR id=%s: %s" % (rid, e))
        write_status({"id": rid, "state": "error", "action": "purge", "name": name, "error": str(e)})


def write_sync_state(authed, extra=None):
    d = {"authed": bool(authed), "ts": time.time()}
    if extra:
        d.update(extra)
    try:
        atomic_write_json(SYNC_STATE, d)
    except Exception:
        pass


def session_authed():
    try:
        rc, out = run_stream([str(TG2QQ / "tg_collect"), "status"], TG2QQ)
        return ("已登录" in out) and ("未登录" not in out), out
    except Exception:
        return False, ""


def do_sync(req):
    rid = req.get("id")
    log(f"sync request id={rid}")
    prog = Progress(rid, "TG 同步")
    authed = False
    try:
        authed, out = session_authed()
        write_sync_state(authed)
        if not authed:
            raise RuntimeError("TG 账号未授权：请先在 my.telegram.org 建应用并完成 login-send/login-confirm")
        prog.put("sync", 0, 0, "列出账号贴纸包…", force=True)
        rc, out = run_stream([str(TG2QQ / "tg_collect"), "list"], TG2QQ)
        if rc != 0 or "共" not in out:
            raise RuntimeError("列出贴纸包失败：" + (out[-300:].strip() or "未知错误"))
        m = re.search(r"共\s+(\d+)\s+套贴纸包", out)
        packs_n = int(m.group(1)) if m else 0
        prog.put("download", 0, packs_n, "对比中：%d 套（增量，跳过已删除）…" % packs_n, force=True)
        rc, out = run_stream([str(TG2QQ / "tg_collect"), "download", "--all",
                              "--deleted-file", str(DELETED)], TG2QQ, prog, "download")
        log("sync download rc=%s tail=%s" % (rc, out[-300:].replace("\n", " ")))
        if rc != 0:
            raise RuntimeError("下载失败：" + out[-300:].strip())
        prog.put("convert", 0, 0, "转换中…", force=True)
        # 持久化输出目录：--resume 才能跨同步生效，只转新包/新表情，
        # 而不是每次点同步都把整库 2700+ 张重新转一遍。
        out_dir = Path.home() / ".cache" / "tg2qq" / "conv-out"
        out_dir.mkdir(parents=True, exist_ok=True)
        rc, out = run_stream([str(TG2QQ / "tg2qq"), "packs/", "--out", str(out_dir), "--resume", "--qq"], TG2QQ, prog, "convert")
        log("sync convert rc=%s tail=%s" % (rc, out[-300:].replace("\n", " ")))
        if rc not in (0, 2):
            raise RuntimeError("转换失败：" + out[-300:].strip())
        prog.put("final", 0, 0, "整理清单…", force=True)
        rc, out = run_stream([sys.executable, "build_manifest.py"], TG2QQ)
        if rc != 0:
            raise RuntimeError("重建清单失败：" + (out[-300:].strip()))
        write_sync_state(True, {"last_sync": time.time(), "packs": packs_n})
        write_status({"id": rid, "state": "ok", "action": "sync", "packs": packs_n})
        log(f"SYNC OK id={rid} packs={packs_n}")
    except Exception as e:
        log("SYNC ERROR id=%s: %s\n%s" % (rid, e, traceback.format_exc()[-800:]))
        write_status({"id": rid, "state": "error", "action": "sync", "error": str(e)})
    finally:
        prog.done()


def main():
    log("watcher started")
    last_state = None
    while True:
        try:
            if REQ.is_file():
                try:
                    req = json.loads(REQ.read_text(encoding="utf-8"))
                except Exception:
                    req = {}
                try:
                    REQ.unlink()
                except Exception:
                    pass
                if isinstance(req, dict):
                    if req.get("action") == "purge":
                        do_purge(req)
                    elif req.get("action") == "sync":
                        do_sync(req)
                    elif req.get("url"):
                        do_add(req.get("id"), req.get("url"))
        except Exception:
            log("loop error: " + traceback.format_exc()[-500:])
        try:
            authed = (TG_HOME / "tg.session").exists()
            st = {"authed": authed}
            if st != last_state:
                last_state = st
                write_sync_state(authed)
        except Exception:
            pass
        time.sleep(1)


if __name__ == "__main__":
    main()
