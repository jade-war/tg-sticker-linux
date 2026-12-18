#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重建 QQ TG 贴纸面板的清单文件 ~/.config/QQ/tg_stickers.json

扫描 ~/qq/tg2qq/{qq-png,qq-gif}（按子目录=贴纸包分组），
用 ~/deepseek/tg2qq/packs/<包>/meta.json 里的 emoji 元数据生成 tags。
"""
import json, os, sys
from pathlib import Path

HOME = Path.home()
QQ_ROOT = HOME / "qq" / "tg2qq"
PACKS_ROOT = Path(__file__).resolve().parent / "packs"
OUT = HOME / ".config" / "QQ" / "tg_stickers.json"


def media_files(d: Path, exts):
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in exts)


def collect_all(root: Path):
    """同一贴纸包的静态图/动图合并成一条，不再拆成「· 静态」「· 动图」两条。"""
    acc = {}
    for sub, exts, kind in (("qq-png", {".png"}, "static"), ("qq-gif", {".gif"}, "anim")):
        base = root / sub
        if not base.is_dir():
            continue
        for d in sorted((x for x in base.iterdir() if x.is_dir()), key=lambda x: x.name.lower()):
            files = media_files(d, exts)
            if not files:
                continue
            e = acc.setdefault(d.name, {"files": [], "subs": set(), "kinds": set()})
            e["files"].extend(str(f) for f in files)
            e["subs"].add(sub)
            e["kinds"].add(kind)
    packs = []
    for name, e in sorted(acc.items(), key=lambda kv: kv[0].lower()):
        kinds, subs = e["kinds"], e["subs"]
        kind = "mixed" if len(kinds) > 1 else ("anim" if "anim" in kinds else "static")
        sub = "both" if len(subs) > 1 else next(iter(subs))
        files = sorted(e["files"], key=lambda p: (Path(p).stem, Path(p).suffix))
        title = ""
        try:
            title = (json.loads((PACKS_ROOT / name / "meta.json").read_text(encoding="utf-8"))
                     .get("title") or "")
        except Exception:
            title = ""
        packs.append({"name": name, "title": title or name,
                      "files": files, "kind": kind, "sub": sub, "dir": name})
    return packs


def build_tags():
    tags = {}
    if not PACKS_ROOT.is_dir():
        return tags
    for pack in sorted(PACKS_ROOT.iterdir(), key=lambda p: p.name.lower()):
        mp = pack / "meta.json"
        if not mp.is_file():
            continue
        try:
            d = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            continue
        entries = d.get("files", [])
        emojis = d.get("emojis", [])
        for i, f in enumerate(entries):
            if isinstance(f, dict):
                # fetch_pack 格式：{index, emoji, is_animated}
                idx = f.get("index")
                if not isinstance(idx, int):
                    continue
                name = "%03d" % idx
                if f.get("is_animated"):
                    pa = QQ_ROOT / "qq-gif" / pack.name / (name + ".gif")
                else:
                    pa = QQ_ROOT / "qq-png" / pack.name / (name + ".png")
                if pa.is_file():
                    tags[str(pa)] = f.get("emoji", "")
            else:
                # tg_collect 格式：files=[文件名...] + 对齐的 emojis=[...]
                stem = os.path.splitext(str(f))[0]
                em = emojis[i] if i < len(emojis) else ""
                g = QQ_ROOT / "qq-gif" / pack.name / (stem + ".gif")
                pn = QQ_ROOT / "qq-png" / pack.name / (stem + ".png")
                if g.is_file():
                    tags[str(g)] = em
                if pn.is_file():
                    tags[str(pn)] = em
    return tags


def main():
    packs = collect_all(QQ_ROOT)
    loose = []
    loose += [str(f) for f in media_files(QQ_ROOT / "qq-png", {".png"})]
    loose += [str(f) for f in media_files(QQ_ROOT / "qq-gif", {".gif"})]
    if loose:
        packs.append({"name": "未分类", "files": loose, "kind": "mixed", "sub": "", "dir": ""})
    man = {
        "root": str(QQ_ROOT),
        "packs": packs,
        "total": sum(len(p["files"]) for p in packs),
        "tags": build_tags(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT)
    print(json.dumps({"packs": len(packs), "total": man["total"], "tags": len(man["tags"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
