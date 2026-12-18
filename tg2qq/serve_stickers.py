#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""局域网贴纸库服务器：给平板/TIM 插件提供 manifest + 图片。
监听 0.0.0.0:8899，根目录 ~/qq/tg2qq；/manifest.json 由 ~/.config/QQ/tg_stickers.json 生成。
"""
import json, os, http.server, socketserver
from pathlib import Path

HOME = Path.home()
ROOT = HOME / "qq" / "tg2qq"
MAN = HOME / ".config" / "QQ" / "tg_stickers.json"
PORT = int(os.environ.get("STICKER_PORT", "8899"))


def build_manifest():
    man = json.loads(MAN.read_text(encoding="utf-8"))
    tags = man.get("tags", {})
    packs = []
    for p in man.get("packs", []):
        files = p.get("files", [])
        out = []
        for f in files:
            try:
                rel = str(Path(f).relative_to(ROOT))
            except Exception:
                continue
            out.append({"url": "/" + rel, "emoji": tags.get(f, ""), "name": Path(f).name})
        packs.append({"name": p.get("name"), "dir": p.get("dir"), "kind": p.get("kind"), "files": out})
    return {"packs": packs, "total": man.get("total", 0), "tags": len(tags)}


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def do_GET(self):
        if self.path.split("?")[0] == "/manifest.json":
            data = json.dumps(build_manifest(), ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return super().do_GET()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    with socketserver.ThreadingTCPServer(("0.0.0.0", PORT), H) as srv:
        print("sticker server on :%d" % PORT, flush=True)
        srv.serve_forever()
