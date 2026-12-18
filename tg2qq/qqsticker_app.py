#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qqsticker_app — 贴纸包管理小应用（本地 Web UI）

管理 TG→QQ 贴纸包：查看/添加链接/同步 TG 账号/永久删除/授权。
数据与 QQ 内嵌面板共用（~/.config/QQ/tg_stickers.json 等），后台靠 qq_add_watcher.py。
默认监听 127.0.0.1:8788。
"""
import json, os, re, shutil, subprocess, sys, threading, time, traceback
import http.server, urllib.parse
from pathlib import Path

HOME = Path.home()
ROOT = Path(__file__).resolve().parent
QQ = HOME / ".config" / "QQ"
QQ_STICKERS = HOME / "qq" / "tg2qq"
TG_HOME = HOME / ".config" / "tg2qq"
MANIFEST = QQ / "tg_stickers.json"
REQ = QQ / "tg_add_request.json"
STAT = QQ / "tg_add_status.json"
PROG = QQ / "tg_add_progress.json"
SYNC_STATE = QQ / "tg_sync_state.json"
RESULTS = QQ / "tg_add_results.jsonl"
TG_COLLECT = ROOT / "tg_collect"
TG2QQ = ROOT / "tg2qq"
BUILD_MANIFEST = ROOT / "build_manifest.py"
WATCHER = ROOT / "qq_add_watcher.py"
SEARCH_PACK = ROOT / "search_pack"
PREVIEW_DIR = HOME / ".cache" / "qqsticker_preview"
PROXY = os.environ.get("TG_PROXY") or "http://127.0.0.1:7897"
PREVIEW_LOCK = threading.Lock()
PORT = int(os.environ.get("QQSTICKER_PORT", "8788"))

JOB_LOCK = threading.Lock()
JOBS = []
JOB_SEQ = [0]


def jid():
    with JOB_LOCK:
        JOB_SEQ[0] += 1
        return int(time.time() * 1000) % 100000000 + JOB_SEQ[0]


def read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(p, d):
    tmp = Path(p).with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def run_cmd(cmd, timeout=180):
    try:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, out[-4000:]
    except subprocess.TimeoutExpired:
        return 124, "命令超时"
    except Exception as e:
        return 1, str(e)


def run_capture(cmd, timeout=150):
    try:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", "命令超时"
    except Exception as e:
        return 1, "", str(e)


def local_slugs():
    names = set()
    for d in pack_cards():
        if d.get("dir"):
            names.add(d["dir"].lower())
    src = ROOT / "packs"
    try:
        if src.is_dir():
            for x in src.iterdir():
                if x.is_dir():
                    names.add(x.name.lower())
    except Exception:
        pass
    return names


def search_packs(q, limit=12, include_local=False):
    q = (q or "").strip()
    if not q:
        return {"state": "error", "error": "关键词为空"}
    rc, out, err = run_capture([str(SEARCH_PACK), q, "--limit", str(limit), "--json"], timeout=150)
    if rc != 0:
        return {"state": "error", "error": (err or out or "搜索失败")[-800:]}
    try:
        data = json.loads(out)
    except Exception:
        return {"state": "error", "error": "搜索输出解析失败", "output": (out or err)[-800:]}
    local = local_slugs()
    excluded = 0
    keep = []
    for r in data:
        name = (r.get("name") or "").lower()
        if not include_local and name in local:
            excluded += 1
            continue
        r["name"] = r.get("name") or ""
        r["title"] = r.get("title") or r.get("name") or ""
        r["installed"] = name in local
        keep.append(r)
    return {"state": "ok", "q": q, "results": keep, "total": len(data), "excluded_local": excluded}


def _load_fetch_pack():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import fetch_pack
    return fetch_pack


def _to_preview_image(src: Path, out_dir: Path):
    """把 webp/gif 直接留下；tgs/webm 交给 tg2qq 转一张预览"""
    ext = src.suffix.lower()
    if ext in (".webp", ".gif", ".png", ".jpg", ".jpeg"):
        return src
    tmp_in = out_dir / ("conv_in_" + src.stem)
    tmp_in.mkdir(exist_ok=True)
    shutil.copy2(src, tmp_in / src.name)
    tmp_out = out_dir / ("conv_out_" + src.stem)
    shutil.rmtree(tmp_out, ignore_errors=True)
    rc, out, err = run_capture([str(TG2QQ), str(tmp_in), "--out", str(tmp_out), "--size", "128", "--fps", "8", "--max-kb", "300"], timeout=180)
    shutil.rmtree(tmp_in, ignore_errors=True)
    if rc not in (0, 2):
        return None
    for sub in ("qq-png", "qq-gif"):
        d = tmp_out / sub
        if d.is_dir():
            files = sorted(x for x in d.iterdir() if x.is_file())
            if files:
                return files[0]
    return None


def preview_pack(name, n=4):
    name = (name or "").strip()
    if not re.match(r"^[A-Za-z0-9_]+$", name):
        return {"state": "error", "error": "包名不合法"}
    out_dir = PREVIEW_DIR / name
    meta_p = out_dir / "meta.json"
    try:
        if meta_p.is_file():
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            if time.time() - float(meta.get("ts", 0)) < 1800:
                return {"state": "ok", "cached": True, "title": meta.get("title", name), "items": meta.get("items", [])}
    except Exception:
        pass
    with PREVIEW_LOCK:
        try:
            fp = _load_fetch_pack()
            link = "https://t.me/addstickers/" + name
            data = fp.fetch_pack_data(link, PROXY, timeout=60)
        except Exception as e:
            return {"state": "error", "error": f"获取包信息失败：{type(e).__name__}: {e}"}
        title = data.get("title") or name
        stickers = data.get("stickers") or []
        # 优先静态 webp，然后其余
        order = sorted(range(len(stickers)), key=lambda i: (0 if (stickers[i].get("type") == "regular" and not stickers[i].get("is_animated") and not stickers[i].get("is_video")) else 1, i))
        out_dir.mkdir(parents=True, exist_ok=True)
        items = []
        for k, idx in enumerate(order[:max(1, n)]):
            st = stickers[idx]
            url = st.get("file_url")
            if not url:
                continue
            ext = fp.sticker_ext(st)
            raw = out_dir / f"raw_{k}{ext}"
            try:
                if not (raw.exists() and raw.stat().st_size > 0):
                    fp.download_one(PROXY, url, raw, timeout=60)
            except Exception:
                continue
            prev = _to_preview_image(raw, out_dir)
            if not prev:
                continue
            if prev != raw:
                dest = out_dir / f"prev_{k}{prev.suffix}"
                try:
                    shutil.copy2(prev, dest)
                    prev = dest
                except Exception:
                    continue
            items.append({"file": prev.name, "emoji": st.get("emoji", ""), "animated": bool(st.get("is_animated") or st.get("is_video"))})
        meta = {"ts": time.time(), "title": title, "count": len(stickers), "items": items}
        try:
            meta_p.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        return {"state": "ok", "cached": False, "title": title, "count": len(stickers), "items": items}


def watcher_running():
    try:
        p = subprocess.run(["pgrep", "-f", r"^python3 .*qq_add_watcher[.]py$"],
                           capture_output=True, text=True, timeout=5)
        return p.returncode == 0
    except Exception:
        return False


def ensure_watcher():
    if watcher_running():
        return True
    try:
        subprocess.Popen([sys.executable, str(WATCHER)], cwd=str(ROOT),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except Exception:
        return False


def enqueue(kind, payload):
    job = {"id": jid(), "kind": kind, "payload": payload, "state": "queued",
           "created": time.time(), "result": None, "output": ""}
    with JOB_LOCK:
        JOBS.append(job)
    return job


def bump(job, **kw):
    with JOB_LOCK:
        job.update(kw)


def worker():
    while True:
        job = None
        with JOB_LOCK:
            for j in JOBS:
                if j["state"] == "queued":
                    job = j
                    break
        if not job:
            time.sleep(0.4)
            continue
        bump(job, state="running", started=time.time())
        try:
            process_job(job)
        except Exception as e:
            bump(job, state="error", result={"state": "error", "error": str(e)},
                 output=traceback.format_exc()[-2000:])
        time.sleep(0.3)


def process_job(job):
    ensure_watcher()
    kind = job["kind"]
    payload = job["payload"]
    myid = job["id"]
    req = {"id": myid}
    if kind == "add":
        req.update({"action": "add", "url": payload["url"]})
        timeout = 900
    elif kind == "sync":
        req.update({"action": "sync"})
        timeout = 1800
    elif kind == "purge":
        req.update({"action": "purge"})
        req.update(payload)
        timeout = 300
    else:
        raise RuntimeError("unknown job kind " + kind)
    try:
        if REQ.exists():
            REQ.unlink()
    except Exception:
        pass
    write_json(REQ, req)
    t0 = time.time()
    result = find_result(myid)
    while result is None and time.time() - t0 < timeout:
        time.sleep(0.4)
        result = find_result(myid)
        if result is None and STAT.exists():
            st = read_json(STAT, None)
            if isinstance(st, dict) and st.get("id") == myid:
                try:
                    STAT.unlink()
                except Exception:
                    pass
                result = st
                break
    if result is None:
        bump(job, state="error", result={"state": "error", "error": "等待超时"}, output="")
        return
    ok = result.get("state") == "ok"
    bump(job, state="ok" if ok else "error", result=result,
         output=json.dumps(result, ensure_ascii=False))


def find_result(myid):
    try:
        if not RESULTS.exists():
            return None
        lines = RESULTS.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]
        for ln in reversed(lines):
            try:
                d = json.loads(ln)
            except Exception:
                continue
            if isinstance(d, dict) and d.get("id") == myid:
                return d
    except Exception:
        pass
    return None


def trim_results():
    try:
        if RESULTS.exists() and RESULTS.stat().st_size > 512 * 1024:
            lines = RESULTS.read_text(encoding="utf-8", errors="ignore").splitlines()[-200:]
            RESULTS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass


def pack_cards():
    man = read_json(MANIFEST, None) or {}
    out = []
    for p in man.get("packs", []):
        dirn = p.get("dir") or ""
        title = dirn or "未分类"
        meta = ROOT / "packs" / dirn / "meta.json"
        m = read_json(meta, None) if dirn else None
        if m and m.get("title"):
            title = m["title"]
        files = p.get("files") or []
        out.append({
            "name": p.get("name") or title,
            "title": title,
            "dir": dirn,
            "sub": p.get("sub") or "",
            "kind": p.get("kind") or "",
            "count": len(files),
            "first": files[0] if files else "",
            "loose": not dirn,
            "files": files if not dirn else [],
        })
    out.sort(key=lambda x: (x["title"].lower(), x["kind"]))
    return out


def auth_state():
    conf = read_json(TG_HOME / "telegram.json", None)
    session = TG_HOME / "tg.session"
    st = read_json(SYNC_STATE, {}) or {}
    return {
        "config": bool(conf),
        "api_id": (conf or {}).get("api_id"),
        "phone": (conf or {}).get("phone"),
        "session": session.exists(),
        "authed": bool(st.get("authed")),
    }


def state():
    man = read_json(MANIFEST, None) or {}
    with JOB_LOCK:
        jobs = [dict(j) for j in JOBS[-12:]]
    prog = read_json(PROG, None) if PROG.exists() else None
    return {
        "auth": auth_state(),
        "watcher": watcher_running(),
        "packs": pack_cards(),
        "total": man.get("total", 0),
        "tags": len(man.get("tags", {}) or {}),
        "jobs": jobs,
        "progress": prog,
        "time": time.time(),
    }


def find_pack(name):
    for p in pack_cards():
        if p["name"] == name:
            return p
    return None


def do_add(text):
    urls = re.findall(r"t\.me/addstickers/[A-Za-z0-9_]+", text or "")
    if not urls:
        urls = [x for x in re.split(r"[\s,，;；]+", text or "") if re.match(r"^[A-Za-z0-9_]{3,64}$", x)]
    if not urls:
        return {"state": "error", "error": "没有解析到链接"}
    jobs = [enqueue("add", {"url": u}) for u in urls]
    return {"state": "ok", "queued": len(jobs), "ids": [j["id"] for j in jobs]}


def do_purge(name):
    p = find_pack(name)
    if not p:
        return {"state": "error", "error": "找不到该分类"}
    payload = {"name": p["name"]}
    if p["loose"]:
        payload.update({"dir": "", "sub": "", "loose": True, "files": p["files"]})
    else:
        payload.update({"dir": p["dir"], "sub": p["sub"]})
    enqueue("purge", payload)
    return {"state": "ok"}


HTML = r"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><title>贴纸包管理</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#0e1621;--bg2:#17212b;--bg3:#202b36;--fg:#e8eef4;--muted:#708499;--line:#243442;--acc:#2aabee;--ok:#4dcd7a;--err:#ff7b7b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,"Segoe UI",system-ui,sans-serif}
header{position:sticky;top:0;display:flex;align-items:center;gap:10px;padding:12px 18px;background:var(--bg2);border-bottom:1px solid var(--line);z-index:10;flex-wrap:wrap}
h1{font-size:15px;margin:0 10px 0 0;font-weight:600}
.pill{font-size:12px;padding:3px 10px;border-radius:12px;background:var(--bg3);color:var(--muted)}
.pill.ok{color:var(--ok)}.pill.err{color:var(--err)}
button{background:var(--bg3);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:6px 12px;font-size:13px;cursor:pointer}
button:hover{background:#2b5278}
button.primary{background:var(--acc);border-color:var(--acc);color:#fff}
button.primary:hover{background:#33b8f7}
button.danger{color:var(--err)}
.spacer{flex:1}
#progress{display:none;align-items:center;gap:10px;padding:8px 18px;background:var(--bg2);border-bottom:1px solid var(--line);font-size:13px}
#progress.show{display:flex}
#pbar{flex:1;height:6px;background:var(--bg3);border-radius:3px;overflow:hidden}
#pfill{height:100%;width:0;background:var(--acc);transition:width .2s}
main{padding:16px}
#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(158px,1fr));gap:12px}
.card{background:var(--bg2);border:1px solid var(--line);border-radius:12px;padding:10px;display:flex;flex-direction:column;gap:8px}
.thumb{height:96px;display:flex;align-items:center;justify-content:center;background:var(--bg);border-radius:8px;overflow:hidden}
.thumb img{max-width:100%;max-height:100%;object-fit:contain}
.name{font-size:13px;font-weight:600;word-break:break-all;max-height:38px;overflow:hidden}
.sub{font-size:11px;color:var(--muted);word-break:break-all}
.row{display:flex;align-items:center;gap:6px}
.tag{font-size:11px;color:var(--muted)}
.kind{font-size:10px;padding:1px 6px;border-radius:8px;background:var(--bg3);color:var(--muted)}
.kind.anim{color:#ffd479}
.card .acts{display:flex;gap:6px;margin-top:auto}
.card .acts button{flex:1;padding:4px 6px;font-size:12px}
#jobs{margin-top:22px}
#jobs h2{font-size:13px;color:var(--muted);font-weight:500;margin:0 0 8px}
.job{font-size:12px;padding:5px 8px;border-radius:6px;background:var(--bg2);margin-bottom:4px;display:flex;gap:8px}
.job .st{width:52px;flex:0 0 auto}
.job.ok .st{color:var(--ok)}.job.error .st{color:var(--err)}
.job .txt{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.srow{display:flex;gap:8px}
.pvgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(92px,1fr));gap:10px;margin-top:8px;max-height:46vh;overflow:auto}
.pvgrid .pcell{aspect-ratio:1;background:var(--bg);border:1px solid var(--line);border-radius:10px;display:flex;align-items:center;justify-content:center;overflow:hidden;position:relative}
.pvgrid .pcell img{max-width:100%;max-height:100%;object-fit:contain}
.pvgrid .pcell .pe{position:absolute;right:3px;bottom:2px;font-size:11px;opacity:.8}
.reslist{max-height:46vh;overflow:auto;margin-top:4px}
.resitem{display:flex;align-items:center;gap:10px;padding:8px 6px;border-bottom:1px solid var(--line)}
.resitem .rt{flex:1;min-width:0}
.resitem .rt .rname{font-size:13px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.resitem .rt .rslug{font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.resitem button{padding:4px 10px;font-size:12px}
#sResults:empty:after{content:"还没有搜索结果";color:var(--muted);font-size:12px}
.mask{position:fixed;inset:0;background:rgba(0,0,0,.55);display:none;align-items:center;justify-content:center;z-index:50}
.mask.show{display:flex}
.modal{width:min(520px,92vw);background:var(--bg2);border:1px solid var(--line);border-radius:14px;padding:18px}
.modal h3{margin:0 0 12px;font-size:15px}
textarea,input{width:100%;background:var(--bg);border:1px solid var(--line);border-radius:8px;color:var(--fg);padding:8px 10px;font:13px system-ui;outline:0;margin-bottom:10px}
textarea{min-height:88px;resize:vertical}
label{font-size:12px;color:var(--muted)}
.mrow{display:flex;gap:8px;justify-content:flex-end;margin-top:6px}
pre{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;font-size:11px;max-height:180px;overflow:auto;white-space:pre-wrap;color:var(--muted)}
#hoverBig{position:fixed;z-index:200;display:none;pointer-events:none;background:var(--bg2);border:1px solid var(--line);border-radius:12px;padding:6px;box-shadow:0 12px 36px rgba(0,0,0,.65);max-width:360px;max-height:360px}
#hoverBig img{display:block;max-width:340px;max-height:340px;object-fit:contain}
#toast{position:fixed;left:50%;bottom:32px;transform:translateX(-50%);background:#202b36;border:1px solid var(--line);color:var(--fg);padding:8px 16px;border-radius:10px;font-size:13px;opacity:0;pointer-events:none;transition:opacity .2s;z-index:99}
#toast.show{opacity:1}
</style></head><body>
<header>
  <h1>贴纸包管理</h1>
  <span id="authPill" class="pill">TG 未授权</span>
  <span id="watchPill" class="pill">watcher ?</span>
  <span id="countPill" class="pill"></span>
  <span class="spacer"></span>
  <button id="btnSync" class="primary">⟳ 同步 TG</button>
  <button id="btnAdd">＋ 添加链接</button>
  <button id="btnAuth">⚙ 账号授权</button>
  <button id="btnSearch">🔍 搜索贴纸</button>
  <button id="btnReload">↻ 刷新清单</button>
</header>
<div id="progress"><span id="ptext"></span><div id="pbar"><div id="pfill"></div></div></div>
<main><div id="grid"></div>
<div id="jobs"><h2>任务</h2><div id="joblist"></div></div>
</main>
<div class="mask" id="mAdd"><div class="modal">
  <h3>按链接添加贴纸包</h3>
  <textarea id="addText" placeholder="每行一个链接，例如：&#10;https://t.me/addstickers/LLM_Moe&#10;https://t.me/addstickers/muzim"></textarea>
  <div class="mrow"><button onclick="closeMask('mAdd')">取消</button><button class="primary" onclick="doAdd()">添加</button></div>
</div></div>
<div class="mask" id="mAuth"><div class="modal">
  <h3>TG 账号授权</h3>
  <label>api_id</label><input id="aId" placeholder="my.telegram.org 创建应用后获得">
  <label>api_hash</label><input id="aHash" placeholder="32 位字符串">
  <label>手机号（含国家码）</label><input id="aPhone" placeholder="+8613800138000">
  <label>代理</label><input id="aProxy" value="http://127.0.0.1:7897">
  <div class="mrow"><button onclick="closeMask('mAuth')">关闭</button><button class="primary" onclick="authSaveSend()">保存并发送验证码</button></div>
  <hr style="border-color:var(--line);margin:12px 0">
  <label>登录验证码</label><input id="aCode" placeholder="Telegram App 里收到的数字">
  <label>两步验证密码（如启用，可留空）</label><input id="aPass" type="password" placeholder="没有就留空">
  <div class="mrow"><button class="primary" onclick="authConfirm()">确认登录</button></div>
  <pre id="authOut" style="display:none"></pre>
</div></div>
<div class="mask" id="mSearch"><div class="modal">
  <h3>搜索贴纸包（默认排除本地已有）</h3>
  <div class="srow"><input id="sq" placeholder="关键词，例如 cat / 猫 / doro" style="margin-bottom:0">
  <button class="primary" onclick="doSearch()">搜索</button></div>
  <label style="display:flex;align-items:center;gap:6px;margin:8px 0"><input type="checkbox" id="sAll" style="width:auto;margin:0"> 包含本地已安装</label>
  <div id="sStatus" class="tag" style="margin-bottom:8px"></div>
  <div id="sResults" class="reslist"></div>
  <div class="mrow" style="margin-top:10px"><button onclick="closeMask('mSearch')">关闭</button><button class="primary" id="sAddAll" onclick="addAllSearch()">全部添加</button></div>
</div></div>
<div class="mask" id="mPreview"><div class="modal">
  <h3>预览：<span id="pvTitle"></span></h3>
  <div id="pvStatus" class="tag"></div>
  <div id="pvGrid" class="pvgrid"></div>
  <div class="mrow" style="margin-top:10px"><button class="primary" id="pvAdd" onclick="addPreviewPack()">＋添加到队列</button><button onclick="closeMask('mPreview')">关闭</button></div>
</div></div>
<div class="mask" id="mDel"><div class="modal">
  <h3>永久删除「<span id="delName"></span>」？</h3>
  <p style="color:var(--muted);font-size:13px">会删除本地转换文件（以及没有其他类型时的 TG 源文件），不可恢复。</p>
  <div class="mrow"><button onclick="closeMask('mDel')">取消</button><button class="danger" onclick="doDel()">确认永久删除</button></div>
</div></div>
<div id="hoverBig"><img alt=""></div>
<div id="toast"></div>
<script>
let S=null, delTarget=null;
(function(){
  const box=document.getElementById('hoverBig'), img=box.querySelector('img');
  let timer=null, curSrc='';
  function place(ev){
    const pad=14;
    let x=ev.clientX+pad, y=ev.clientY+pad;
    const w=box.offsetWidth||340, h=box.offsetHeight||340;
    if(x+w>window.innerWidth-8) x=ev.clientX-w-pad;
    if(y+h>window.innerHeight-8) y=ev.clientY-h-pad;
    box.style.left=Math.max(4,x)+'px'; box.style.top=Math.max(4,y)+'px';
  }
  document.addEventListener('mouseover', function(ev){
    const im=ev.target.closest && ev.target.closest('#grid .thumb img, #pvGrid .pcell img');
    if(!im || !im.src) return;
    curSrc=im.src;
    clearTimeout(timer);
    timer=setTimeout(function(){
      img.src=curSrc;
      box.style.display='block';
      place(ev);
    }, 120);
  });
  document.addEventListener('mousemove', function(ev){
    if(box.style.display==='block') place(ev);
  });
  document.addEventListener('mouseout', function(ev){
    const im=ev.target.closest && ev.target.closest('#grid .thumb img, #pvGrid .pcell img');
    if(im){ clearTimeout(timer); box.style.display='none'; }
  });
})();
const $=id=>document.getElementById(id);
function toast(t){const el=$('toast');el.textContent=t;el.classList.add('show');clearTimeout(el._t);el._t=setTimeout(()=>el.classList.remove('show'),2600);}
function openMask(id){$(id).classList.add('show');}
function closeMask(id){$(id).classList.remove('show');}
async function api(path,body){
  const r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});
  return await r.json();
}
async function refresh(){
  try{ S=await api('/api/state'); render(); }catch(e){}
}
function render(){
  if(!S) return;
  const a=S.auth||{};
  const ap=$('authPill');
  if(a.authed){ap.textContent='TG 已授权';ap.className='pill ok';}
  else if(a.config&&a.session){ap.textContent='TG 会话已存在（待确认）';ap.className='pill';}
  else {ap.textContent='TG 未授权';ap.className='pill err';}
  $('watchPill').textContent='watcher '+(S.watcher?'运行中':'未运行');
  $('watchPill').className='pill '+(S.watcher?'ok':'err');
  $('countPill').textContent=(S.packs||[]).length+' 个分类 · '+S.total+' 张 · '+S.tags+' 标签';
  const p=S.progress;
  const pr=$('progress');
  if(p&&p.text){pr.classList.add('show');$('ptext').textContent=p.text;$('pfill').style.width=Math.max(0,Math.min(100,p.pct||0))+'%';}
  else {pr.classList.remove('show');$('pfill').style.width='0%';}
  const g=$('grid');g.innerHTML='';
  (S.packs||[]).forEach(pk=>{
    const d=document.createElement('div');d.className='card';
    const th=document.createElement('div');th.className='thumb';
    if(pk.first){const im=document.createElement('img');im.src='/api/thumb?p='+encodeURIComponent(pk.first);im.onerror=()=>{im.remove();th.textContent='🖼';};th.appendChild(im);}else th.textContent='🖼';
    const nm=document.createElement('div');nm.className='name';nm.textContent=pk.title;nm.title=pk.name;
    const row=document.createElement('div');row.className='row';
    const cnt=document.createElement('span');cnt.className='tag';cnt.textContent=pk.count+' 张';
    const kd=document.createElement('span');kd.className='kind'+(pk.kind==='anim'?' anim':'');kd.textContent=pk.kind==='anim'?'动图':(pk.kind==='mixed'?'混合':'静态');
    row.appendChild(cnt);row.appendChild(kd);
    const sub=document.createElement('div');sub.className='sub';sub.textContent=pk.dir||'(零散文件)';
    const acts=document.createElement('div');acts.className='acts';
    const del=document.createElement('button');del.textContent='🗑 永久删除';del.className='danger';
    del.onclick=()=>{delTarget=pk.name;$('delName').textContent=pk.title;openMask('mDel');};
    acts.appendChild(del);
    d.appendChild(th);d.appendChild(nm);d.appendChild(row);d.appendChild(sub);d.appendChild(acts);
    g.appendChild(d);
  });
  const jl=$('joblist');jl.innerHTML='';
  (S.jobs||[]).slice().reverse().forEach(j=>{
    const el=document.createElement('div');el.className='job '+j.state;
    const st=document.createElement('span');st.className='st';st.textContent=j.state;
    const tx=document.createElement('span');tx.className='txt';
    let txt=j.kind+' #'+j.id;
    if(j.result){ if(j.result.state==='ok'){ txt+=' ✓ '+(j.result.name||j.result.packs||''); } else txt+=' ✗ '+(j.result.error||''); }
    tx.textContent=txt;tx.title=JSON.stringify(j.result||{});
    el.appendChild(st);el.appendChild(tx);jl.appendChild(el);
  });
}
let searchResults=[];
let pvPackName='';
async function previewPack(name,title){
  pvPackName=name;
  openMask('mPreview');
  $('pvTitle').textContent=title||name;
  $('pvGrid').innerHTML='';
  $('pvStatus').textContent='加载预览中…';
  try{
    const r=await api('/api/preview?name='+encodeURIComponent(name)+'&n=4');
    if(r.state!=='ok'){ $('pvStatus').textContent='预览失败：'+(r.error||''); return; }
    $('pvStatus').textContent=(r.title||name)+' · '+(r.count||'?')+' 张'+(r.cached?'（缓存）':'');
    const g=$('pvGrid'); g.innerHTML='';
    (r.items||[]).forEach(it=>{
      const c=document.createElement('div');c.className='pcell';
      const im=document.createElement('img');im.src='/api/previewimg?name='+encodeURIComponent(name)+'&f='+encodeURIComponent(it.file);
      c.appendChild(im);
      if(it.emoji){const e=document.createElement('span');e.className='pe';e.textContent=it.emoji;c.appendChild(e);}
      g.appendChild(c);
    });
    if(!(r.items||[]).length) $('pvStatus').textContent='这个包没有可预览的图';
  }catch(e){ $('pvStatus').textContent='预览失败：'+e; }
}
async function addPreviewPack(){
  if(!pvPackName) return;
  await api('/api/add',{urls:'https://t.me/addstickers/'+pvPackName});
  toast('已加入队列：'+pvPackName);
  closeMask('mPreview');
}
async function doSearch(){
  const q=$('sq').value.trim(); if(!q) return;
  $('sStatus').textContent='搜索中…'; $('sResults').innerHTML='';
  const all=$('sAll').checked?'1':'0';
  try{
    const r=await api('/api/search?q='+encodeURIComponent(q)+'&all='+all+'&limit=20');
    if(r.state!=='ok'){ $('sStatus').textContent='失败：'+(r.error||''); return; }
    searchResults=r.results||[];
    $('sStatus').textContent='共 '+r.total+' 个候选，已排除本地已有 '+r.excluded_local+' 个，显示 '+searchResults.length+' 个';
    const box=$('sResults'); box.innerHTML='';
    searchResults.forEach((it,i)=>{
      const row=document.createElement('div');row.className='resitem';
      const rt=document.createElement('div');rt.className='rt';
      const nm=document.createElement('div');nm.className='rname';nm.textContent=it.title||it.name;
      const su=document.createElement('div');su.className='rslug';su.textContent=it.name+' · '+(it.source||'')+(it.installed?' · 已安装':'');
      rt.appendChild(nm);rt.appendChild(su);
      const pv=document.createElement('button');pv.textContent='👁 预览';
      pv.onclick=()=>previewPack(it.name,it.title);
      const btn=document.createElement('button');btn.className='primary';btn.textContent='＋添加';
      btn.onclick=async()=>{btn.disabled=true;btn.textContent='已加入';await api('/api/add',{urls:'https://t.me/addstickers/'+it.name});toast('已加入队列：'+(it.title||it.name));};
      row.appendChild(rt);row.appendChild(pv);row.appendChild(btn);box.appendChild(row);
    });
  }catch(e){$('sStatus').textContent='搜索失败：'+e;}
}
async function addAllSearch(){
  if(!searchResults.length) return;
  const urls=searchResults.map(x=>'https://t.me/addstickers/'+x.name);
  await api('/api/add',{urls:urls.join('\n')});
  toast('已加入队列：'+urls.length+' 个');
}
async function doAdd(){
  const t=$('addText').value; closeMask('mAdd'); $('addText').value='';
  const r=await api('/api/add',{urls:t});
  toast(r.state==='ok'?('已加入队列 '+r.queued+' 个'):('失败：'+r.error));
}
async function doDel(){
  const n=delTarget; closeMask('mDel');
  const r=await api('/api/purge',{name:n});
  toast(r.state==='ok'?'已加入删除队列':('失败：'+r.error));
}
async function authSaveSend(){
  const body={api_id:$('aId').value.trim(),api_hash:$('aHash').value.trim(),phone:$('aPhone').value.trim(),proxy:$('aProxy').value.trim()};
  const r=await api('/api/auth/send',body);
  const out=$('authOut');out.style.display='block';out.textContent=(r.state==='ok'?'':'失败：')+(r.output||r.error||'');
  toast(r.state==='ok'?'验证码已发送，请查看 Telegram':'发送失败');
}
async function authConfirm(){
  const r=await api('/api/auth/confirm',{code:$('aCode').value.trim(),password:$('aPass').value});
  const out=$('authOut');out.style.display='block';out.textContent=(r.state==='ok'?'':'失败：')+(r.output||r.error||'');
  toast(r.state==='ok'?'登录成功':'登录失败');
}
$('btnAdd').onclick=()=>openMask('mAdd');
$('btnSearch').onclick=()=>openMask('mSearch');
$('btnSync').onclick=async()=>{const r=await api('/api/sync',{});toast(r.state==='ok'?'已请求同步 TG 账号':('失败：'+r.error));};
$('btnAuth').onclick=()=>openMask('mAuth');
$('btnReload').onclick=async()=>{const r=await api('/api/reload',{});toast(r.state==='ok'?'清单已刷新':'刷新失败');};
refresh(); setInterval(refresh,1000);
</script></body></html>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else (body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8"))
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._send(200, HTML, "text/html; charset=utf-8")
        if u.path == "/api/state":
            return self._send(200, state())
        if u.path == "/api/preview":
            q = urllib.parse.parse_qs(u.query)
            name = (q.get("name") or [""])[0]
            try:
                n = max(1, min(12, int((q.get("n") or ["4"])[0])))
            except Exception:
                n = 6
            return self._send(200, preview_pack(name, n))
        if u.path == "/api/previewimg":
            q = urllib.parse.parse_qs(u.query)
            name = (q.get("name") or [""])[0]
            f = (q.get("f") or [""])[0]
            if not re.match(r"^[A-Za-z0-9_]+$", name) or not re.match(r"^[A-Za-z0-9_.\-]+$", f):
                return self._send(400, {"error": "bad params"})
            fp = (PREVIEW_DIR / name / f).resolve()
            if PREVIEW_DIR.resolve() not in fp.parents or not fp.is_file():
                return self._send(404, {"error": "not found"})
            ctype = {".png": "image/png", ".gif": "image/gif", ".webp": "image/webp", ".jpg": "image/jpeg"}.get(fp.suffix.lower(), "application/octet-stream")
            return self._send(200, fp.read_bytes(), ctype)
        if u.path == "/api/search":
            q = urllib.parse.parse_qs(u.query)
            kw = (q.get("q") or [""])[0]
            all_ = (q.get("all") or ["0"])[0] == "1"
            try:
                limit = max(1, min(30, int((q.get("limit") or ["12"])[0])))
            except Exception:
                limit = 12
            return self._send(200, search_packs(kw, limit, all_))
        if u.path == "/api/thumb":
            q = urllib.parse.parse_qs(u.query)
            p = (q.get("p") or [""])[0]
            try:
                fp = Path(p).resolve()
                root = QQ_STICKERS.resolve()
                if root not in fp.parents and fp.parent != root:
                    return self._send(403, {"error": "forbidden"})
                if not fp.is_file():
                    return self._send(404, {"error": "not found"})
                ctype = {".png": "image/png", ".gif": "image/gif", ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(fp.suffix.lower(), "application/octet-stream")
                return self._send(200, fp.read_bytes(), ctype)
            except Exception as e:
                return self._send(500, {"error": str(e)})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            body = {}
        if u.path == "/api/add":
            return self._send(200, do_add(body.get("urls") or ""))
        if u.path == "/api/sync":
            enqueue("sync", {})
            return self._send(200, {"state": "ok"})
        if u.path == "/api/purge":
            return self._send(200, do_purge(body.get("name") or ""))
        if u.path == "/api/reload":
            rc, out = run_cmd([sys.executable, str(BUILD_MANIFEST)], timeout=120)
            return self._send(200, {"state": "ok" if rc == 0 else "error", "output": out[-1000:]})
        if u.path == "/api/auth/send":
            api_id = str(body.get("api_id") or "").strip()
            api_hash = str(body.get("api_hash") or "").strip()
            phone = str(body.get("phone") or "").strip()
            proxy = str(body.get("proxy") or "").strip()
            if not (api_id.isdigit() and len(api_hash) >= 16 and phone):
                return self._send(200, {"state": "error", "error": "api_id/api_hash/手机号 不完整"})
            rc, out = run_cmd([str(TG_COLLECT), "init", "--api-id", api_id, "--api-hash", api_hash,
                               "--phone", phone, "--proxy", proxy], timeout=60)
            if rc != 0:
                return self._send(200, {"state": "error", "output": out})
            rc2, out2 = run_cmd([str(TG_COLLECT), "login-send"], timeout=180)
            return self._send(200, {"state": "ok" if rc2 == 0 else "error", "output": (out + "\n" + out2)[-3000:]})
        if u.path == "/api/auth/confirm":
            code = str(body.get("code") or "").strip()
            password = str(body.get("password") or "")
            if not code:
                return self._send(200, {"state": "error", "error": "缺少验证码"})
            cmd = [str(TG_COLLECT), "login-confirm", "--code", code]
            pf = None
            if password:
                pf = TG_HOME / "twofa_tmp"
                TG_HOME.mkdir(parents=True, exist_ok=True)
                pf.write_text(password, encoding="utf-8")
                os.chmod(pf, 0o600)
                cmd += ["--password-file", str(pf)]
            rc, out = run_cmd(cmd, timeout=180)
            if pf:
                try:
                    pf.unlink()
                except Exception:
                    pass
            return self._send(200, {"state": "ok" if rc == 0 else "error", "output": out[-3000:]})
        return self._send(404, {"error": "not found"})


def main():
    trim_results()
    ensure_watcher()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"贴纸包管理: http://127.0.0.1:{PORT}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    threading.Thread(target=worker, daemon=True).start()
    main()
