#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tg2qq — 把 Telegram 表情包转换成 QQ 可用的表情(GIF/PNG)。

输入(任意组合):
  * Telegram Desktop 聊天/数据导出目录(自动使用其中 stickers/ 子目录)
  * 任意包含 .tgs / .webp / .webm 文件的目录
  * 单个 .tgs / .webp / .webm 文件

输出:
  <out>/qq-gif/*.gif     动态表情(QQ 发送 / 添加到"我的表情"都行)
  <out>/qq-png/*.png     静态表情
  <out>/report.json      转换报告(源文件、输出、体积、尺寸、帧数、时长)
  <out>/preview.png      可选:所有表情的缩略图联系表(--preview)

用法:
  ./tg2qq "~/Downloads/Telegram Desktop/<导出目录>" --out ./out --preview --qq
  ./tg2qq ./stickers/ --out ./out --size 200 --fps 15 --max-kb 500

依赖:rlottie-python(TGS/Lottie → 位图)、Pillow、ffmpeg(.webm 解帧)。
环境重建见 install.sh。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    from PIL import Image
except ModuleNotFoundError:  # pragma: no cover
    sys.exit("缺少 Pillow，请先运行 ./install.sh")

RESAMPLE = Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS

STICKER_EXTS = {".tgs", ".webp", ".webm"}
GIF_SUBDIR = "qq-gif"
PNG_SUBDIR = "qq-png"


# ---------------------------------------------------------------- 输入收集
def natural_key(p: Path):
    """让 AnimatedSticker (2) 排在 (10) 前面。"""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def sanitize_stem(stem: str) -> str:
    """文件名规范化:AnimatedSticker (1) -> AnimatedSticker_01。"""
    s = re.sub(r'[\\/:*?"<>|\n\r\t]+', "_", stem)
    s = re.sub(r"\s+", " ", s).strip(" .")
    m = re.match(r"^(.*?)\s*[\(（](\d+)[\)）]$", s)
    if m:
        s = f"{m.group(1).strip()}_{int(m.group(2)):02d}"
    return s or "sticker"


def sanitize_group(name: str) -> str:
    """分组(贴纸包)目录名规范化。"""
    s = re.sub(r'[\\/:*?"<>|\n\r\t]+', "_", name)
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s or "pack"


def collect_inputs(raw_paths, warnings):
    """返回 [(表情文件, 分组名或 None)]。

    如果输入目录的直接子目录里也有表情文件(比如 packs/<贴纸包名>/),
    就把子目录名当作分组,输出到 qq-gif/<分组>/;否则平铺输出。
    """
    files = []
    for raw in raw_paths:
        p = Path(raw).expanduser()
        if not p.exists():
            warnings.append(f"路径不存在，已跳过: {p}")
            continue
        if p.is_dir():
            root = p / "stickers" if (p / "stickers").is_dir() else p
            groups = [
                d for d in sorted(root.iterdir(), key=natural_key)
                if d.is_dir() and any(
                    x.is_file() and x.suffix.lower() in STICKER_EXTS
                    for x in d.rglob("*"))
            ] if root.is_dir() else []
            if groups:
                for d in groups:
                    gname = sanitize_group(d.name)
                    for f in sorted(d.rglob("*"), key=natural_key):
                        if f.is_file() and f.suffix.lower() in STICKER_EXTS:
                            files.append((f, gname))
                for f in sorted(root.iterdir(), key=natural_key):
                    if f.is_file() and f.suffix.lower() in STICKER_EXTS:
                        files.append((f, None))
            else:
                for f in sorted(root.rglob("*"), key=natural_key):
                    if f.is_file() and f.suffix.lower() in STICKER_EXTS:
                        files.append((f, None))
        elif p.is_file() and p.suffix.lower() in STICKER_EXTS:
            files.append((p, None))
    seen, uniq = set(), []
    for f, g in files:
        rp = str(f.resolve())
        if rp not in seen:
            seen.add(rp)
            uniq.append((f, g))
    return uniq


# ---------------------------------------------------------------- 工具函数
def gif_stats(path: Path):
    """返回 (宽, 高, 帧数, 总时长 ms)。"""
    with Image.open(path) as im:
        w, h = im.size
        n = getattr(im, "n_frames", 1)
        total = 0
        try:
            for k in range(n):
                im.seek(k)
                total += int(im.info.get("duration") or 0)
        except EOFError:
            pass
        return w, h, n, total


def png_stats(path: Path):
    with Image.open(path) as im:
        return im.size[0], im.size[1], 1, 0


def make_item(src: Path, out: Path, out_root: Path, kind: str) -> dict:
    if kind == "gif":
        w, h, n, dur = gif_stats(out)
    else:
        w, h, n, dur = png_stats(out)
    return {
        "source": str(src),
        "output": str(out.relative_to(out_root)),
        "kind": kind,
        "bytes": out.stat().st_size,
        "kb": round(out.stat().st_size / 1024, 1),
        "width": w,
        "height": h,
        "frames": n,
        "duration_ms": dur,
    }


def save_rgba_gif(frames, out: Path, duration_ms: int,
                  png_dir: Path | None = None) -> Path:
    """用 Pillow 把 RGBA 帧序列写成 GIF(保留 1-bit 透明)。

    只有 1 帧时退化成 PNG；如果给了 png_dir 就写到那里(否则会留在 qq-gif/ 下,
    导致清单统计漏掉这些图)。
    """
    if len(frames) <= 1:
        target = (png_dir or out.parent) / (out.stem + ".png")
        target.parent.mkdir(parents=True, exist_ok=True)
        frames[0].save(target, "PNG")
        return target
    frames[0].save(
        out,
        save_all=True,
        append_images=frames[1:],
        duration=max(20, int(duration_ms)),
        loop=0,
        optimize=True,
        disposal=2,
    )
    return out


def shrink_attempts(size: int, fps: int):
    """先降 fps,再降尺寸的压缩参数序列(质量从高到低)。"""
    out = []
    for f in (fps, max(12, fps - 5), max(10, fps - 8), 8, 6):
        if (f, size) not in out:
            out.append((f, size))
    for s in (int(size * 0.85), int(size * 0.7), int(size * 0.55), 160, 128):
        s = max(96, s)
        for f in (fps, max(12, fps - 5), max(10, fps - 8), 8):
            if (f, s) not in out:
                out.append((f, s))
    return out


# ---------------------------------------------------------------- TGS(动态)
def convert_tgs(src: Path, gif_dir: Path, png_dir: Path, size: int, fps: int,
                max_kb: int, stem: str):
    from rlottie_python import LottieAnimation

    anim = LottieAnimation.from_tgs(str(src))
    try:
        total = int(round(anim.lottie_animation_get_totalframe()))
        duration = float(anim.lottie_animation_get_duration())
    except Exception:
        total, duration = 0, 0.0

    # 只有 1~2 帧 / 时长几乎为 0 的,当成静态图(直接调 save_animation 会崩溃)
    if total <= 2 or duration <= 0.04:
        img = anim.render_pillow_frame(0, width=size, height=size)
        out = png_dir / f"{stem}.png"
        img.save(out, "PNG")
        return out, "static-png"

    last_err = None
    for f, s in shrink_attempts(size, fps):
        out = gif_dir / f"{stem}.gif"
        try:
            anim.save_animation(str(out), fps=f, width=s, height=s)
        except Exception as e:  # rlottie 在 fps 过低时会 IndexError
            last_err = e
            out.unlink(missing_ok=True)
            continue
        if out.exists() and out.stat().st_size > 0:
            # 极短的动画会被编码成单帧 GIF,统一改存 PNG 更干净
            try:
                with Image.open(out) as im:
                    n_frames = getattr(im, "n_frames", 1)
            except Exception:
                n_frames = 2
            if n_frames <= 1:
                img = anim.render_pillow_frame(0, width=s, height=s)
                png = png_dir / f"{stem}.png"
                img.save(png, "PNG")
                out.unlink(missing_ok=True)
                return png, "static-png"
            if out.stat().st_size <= max_kb * 1024:
                return out, "gif"
            last_err = f"体积 {out.stat().st_size / 1024:.0f}KB 超过上限 {max_kb}KB"

    # 兜底:手工逐帧渲染 + Pillow 编码
    n = max(1, int(round(duration * fps)))
    for s in (size, int(size * 0.85), int(size * 0.7), int(size * 0.55), 160):
        if s < 96:
            s = 96
        frames = []
        for k in range(n):
            idx = 0 if n == 1 else int(round(k * (total - 1) / (n - 1)))
            idx = max(0, min(idx, total - 1))
            frames.append(anim.render_pillow_frame(idx, width=s, height=s))
        out = gif_dir / f"{stem}.gif"
        out = save_rgba_gif(frames, out, int(1000 / fps), png_dir)
        if out.suffix == ".png":
            return out, "static-png"
        if out.stat().st_size <= max_kb * 1024:
            return out, "gif"
    raise RuntimeError(
        f"TGS 转换失败: {src.name} ({last_err})"
    )


# ---------------------------------------------------------------- WebP(静态/动态)
def convert_webp(src: Path, gif_dir: Path, png_dir: Path, size: int, fps: int,
                 max_kb: int, stem: str):
    im = Image.open(src)
    n = getattr(im, "n_frames", 1)
    if n > 1:
        frames, durations = [], []
        for k in range(n):
            im.seek(k)
            frames.append(im.convert("RGBA").copy())
            durations.append(int(im.info.get("duration") or 80))
        duration_ms = int(sum(durations) / max(1, len(durations))) if durations else 80
        out = gif_dir / f"{stem}.gif"
        for s in (size, int(size * 0.85), int(size * 0.7), int(size * 0.55), 160):
            if s < 96:
                s = 96
            scaled = []
            for fr in frames:
                f2 = fr.copy()
                f2.thumbnail((s, s), RESAMPLE)
                canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                canvas.paste(f2, ((s - f2.width) // 2, (s - f2.height) // 2), f2)
                scaled.append(canvas)
            out = save_rgba_gif(scaled, out, duration_ms, png_dir)
            if out.suffix == ".png":
                return out, "static-png"
            if out.stat().st_size <= max_kb * 1024:
                return out, "gif"
        return out, "gif"
    img = im.convert("RGBA")
    out = png_dir / f"{stem}.png"
    img.save(out, "PNG")
    return out, "static-png"


# ---------------------------------------------------------------- WebM(视频表情)
def convert_webm(src: Path, gif_dir: Path, png_dir: Path, size: int, fps: int,
                 max_kb: int, stem: str):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("找不到 ffmpeg,无法转换 .webm")

    with tempfile.TemporaryDirectory(prefix="tg2qq-") as td:
        tdp = Path(td)
        # 先按 fps 抽帧成 PNG(有 alpha 就保留),再用 Pillow 白底合成、编码 GIF
        cmd = [
            ffmpeg, "-y", "-v", "error", "-i", str(src),
            "-vf", f"fps={fps},scale={size}:{size}:force_original_aspect_ratio=decrease",
            "-pix_fmt", "rgba", str(tdp / "f_%05d.png"),
        ]
        subprocess.run(cmd, check=True, timeout=300)
        frame_files = sorted(tdp.glob("f_*.png"))
        if not frame_files:
            raise RuntimeError("webm 解帧结果为空")

        out = gif_dir / f"{stem}.gif"
        attempts = []
        for f in (fps, max(12, fps - 5), max(10, fps - 8), 8, 6):
            step = max(1, round(fps / f))
            for s in (size, int(size * 0.85), int(size * 0.7),
                      int(size * 0.55), 160, 128):
                s = max(96, s)
                if (step, s) not in attempts:
                    attempts.append((step, s))
        for step, s in attempts:
            frames = []
            for fp in frame_files[::step]:
                fr = Image.open(fp).convert("RGBA")
                fr.thumbnail((s, s), RESAMPLE)
                canvas = Image.new("RGB", (s, s), (255, 255, 255))
                canvas.paste(fr, ((s - fr.width) // 2, (s - fr.height) // 2), fr)
                frames.append(canvas)
            out = save_rgba_gif(frames, out, int(1000 * step / fps), png_dir)
            if out.suffix == ".png":
                return out, "static-png"
            if out.stat().st_size <= max_kb * 1024:
                return out, "gif"
        return out, "gif"


# ---------------------------------------------------------------- 预览联系表
def make_preview(items, out_root: Path, out_path: Path):
    paths = []
    for it in items:
        p = out_root / it["output"]
        if p.exists():
            paths.append(p)
    if not paths:
        return None
    cell, pad, cols = 120, 6, 8
    rows = math.ceil(len(paths) / cols)
    sheet = Image.new("RGB", (cols * cell, rows * cell), (240, 240, 240))
    for i, p in enumerate(paths):
        try:
            if p.suffix.lower() == ".gif":
                with Image.open(p) as im:
                    n = getattr(im, "n_frames", 1)
                    im.seek(max(0, n // 3))
                    fr = im.convert("RGBA")
            else:
                fr = Image.open(p).convert("RGBA")
            fr.thumbnail((cell - 2 * pad, cell - 2 * pad), RESAMPLE)
            bg = Image.new("RGBA", (cell, cell), (240, 240, 240, 255))
            bg.paste(fr, ((cell - fr.width) // 2, (cell - fr.height) // 2), fr)
            sheet.paste(bg.convert("RGB"), ((i % cols) * cell, (i // cols) * cell))
        except Exception:
            continue
    sheet.save(out_path, "PNG")
    return out_path


# ---------------------------------------------------------------- 主流程
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="tg2qq",
        description="Telegram 表情包(.tgs/.webp/.webm)→ QQ 表情(GIF/PNG)",
    )
    ap.add_argument("inputs", nargs="+", help="导出目录 / 表情目录 / 单个表情文件")
    ap.add_argument("--out", default="out", help="输出目录(默认 ./out)")
    ap.add_argument("--size", type=int, default=240, help="输出边长 px(默认 240)")
    ap.add_argument("--fps", type=int, default=20, help="输出帧率(默认 20)")
    ap.add_argument("--max-kb", type=int, default=900,
                    help="单个文件体积上限 KB(默认 900;QQ 收藏表情上限 1MB)")
    ap.add_argument("--qq", action="store_true",
                    help="转换后把结果复制到 ~/qq/tg2qq(QQ 沙箱可见,方便添加)")
    ap.add_argument("--preview", action="store_true", help="生成 out/preview.png 缩略图")
    ap.add_argument("--clean", action="store_true", help="先清空输出目录里的旧结果")
    ap.add_argument("--resume", action="store_true",
                    help="跳过已转换且比源文件新的文件(批量增量转换)")
    args = ap.parse_args(argv)

    started = time.time()
    warnings = []
    files = collect_inputs(args.inputs, warnings)
    for w in warnings:
        print(f"[警告] {w}")
    if not files:
        print("没有找到可转换的表情文件(.tgs/.webp/.webm)。", file=sys.stderr)
        print("如果是 Telegram 导出目录,请确认其中存在 stickers/ 文件夹。", file=sys.stderr)
        return 1

    out_root = Path(args.out).expanduser().resolve()
    gif_dir = out_root / GIF_SUBDIR
    png_dir = out_root / PNG_SUBDIR
    if args.clean:
        for d in (gif_dir, png_dir):
            if d.exists():
                shutil.rmtree(d)
    gif_dir.mkdir(parents=True, exist_ok=True)
    png_dir.mkdir(parents=True, exist_ok=True)

    items, failures = [], []
    oversized = 0
    used = set()
    total = len(files)
    print(f"共 {total} 个表情,输出 {out_root}  (size={args.size}, fps={args.fps}, "
          f"上限 {args.max_kb}KB)\n")
    for i, (src, group) in enumerate(files, 1):
        ext = src.suffix.lower()
        stem = sanitize_stem(src.stem)
        gif_target = (gif_dir / group) if group else gif_dir
        png_target = (png_dir / group) if group else png_dir
        gif_target.mkdir(parents=True, exist_ok=True)
        png_target.mkdir(parents=True, exist_ok=True)
        # 增量:已有输出且比源文件新,直接复用
        if args.resume and not args.clean:
            existing = None
            for cand in (gif_target / f"{stem}.gif", png_target / f"{stem}.png"):
                if cand.exists() and cand.stat().st_size > 0 and \
                        cand.stat().st_mtime >= src.stat().st_mtime:
                    existing = cand
                    break
            if existing is not None:
                kind = "gif" if existing.suffix.lower() == ".gif" else "static-png"
                item = make_item(src, existing, out_root, kind)
                if group:
                    item["group"] = group
                items.append(item)
                continue
        base, k = stem, 2
        key = ((group or "").lower(), stem.lower())
        while key in used:
            stem = f"{base}_{k}"
            k += 1
            key = ((group or "").lower(), stem.lower())
        used.add(key)
        try:
            if ext == ".tgs":
                out, kind = convert_tgs(src, gif_target, png_target, args.size,
                                        args.fps, args.max_kb, stem)
            elif ext == ".webp":
                out, kind = convert_webp(src, gif_target, png_target, args.size,
                                         args.fps, args.max_kb, stem)
            elif ext == ".webm":
                out, kind = convert_webm(src, gif_target, png_target, args.size,
                                         args.fps, args.max_kb, stem)
            else:
                raise RuntimeError(f"不支持的格式: {ext}")
            item = make_item(src, out, out_root, kind)
            if group:
                item["group"] = group
            items.append(item)
            note = ""
            if item["bytes"] > args.max_kb * 1024:
                note = f"  (!) 超过 {args.max_kb}KB"
                oversized += 1
            if kind == "gif" and item["bytes"] > 1024 * 1024:
                note += " >1MB"
            label = f"{group}/{src.name}" if group else src.name
            print(f"[{i:>3}/{total}] {label:<36} → {item['output']:<48}"
                  f" {item['kb']:>7.1f}KB {item['frames']:>4}帧 {note}")
        except Exception as e:
            failures.append({"source": str(src), "error": f"{type(e).__name__}: {e}"})
            print(f"[{i:>3}/{total}] {src.name:<36} → 失败: {type(e).__name__}: {e}")

    # 报告
    gifs = [it for it in items if it["kind"] == "gif"]
    pngs = [it for it in items if it["kind"] == "static-png"]
    biggest = max(items, key=lambda it: it["bytes"]) if items else None
    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "options": {"size": args.size, "fps": args.fps, "max_kb": args.max_kb},
        "inputs": [str(f) for f, _ in files],
        "items": items,
        "failures": failures,
        "stats": {
            "total": len(items),
            "gif": len(gifs),
            "static_png": len(pngs),
            "failed": len(failures),
            "oversized": oversized,
            "max_kb": biggest["kb"] if biggest else 0,
            "elapsed_s": round(time.time() - started, 2),
        },
    }
    (out_root / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.preview:
        prev = make_preview(items, out_root, out_root / "preview.png")
        if prev:
            print(f"\n缩略图: {prev}")

    # 复制到 QQ 沙箱可见目录
    if args.qq and items:
        qq_root = Path.home() / "qq" / "tg2qq"
        if args.clean:
            for sub in (GIF_SUBDIR, PNG_SUBDIR):
                d = qq_root / sub
                if d.exists():
                    shutil.rmtree(d)
        if gif_dir.exists():
            shutil.copytree(gif_dir, qq_root / GIF_SUBDIR, dirs_exist_ok=True)
        if png_dir.exists():
            shutil.copytree(png_dir, qq_root / PNG_SUBDIR, dirs_exist_ok=True)
        print(f"已复制到 QQ 可访问目录: {qq_root}")

    print("\n" + "=" * 64)
    print(f"完成:{len(gifs)} 个动态 GIF、{len(pngs)} 个静态 PNG"
          f"{f'、{len(failures)} 个失败' if failures else ''}"
          f",耗时 {report['stats']['elapsed_s']}s")
    if biggest:
        print(f"最大文件: {biggest['kb']:.1f}KB ({biggest['output']})"
              f"  [QQ 收藏表情上限 1MB,尺寸默认 {args.size}px]")
    if oversized:
        print(f"注意: {oversized} 个文件超过 {args.max_kb}KB,QQ 收藏可能失败;"
              f"可改用 --size 160 --fps 10 重转")
    print("添加到 QQ:打开聊天 → 表情面板 → 我的表情 → 添加(可多选)"
          f"\n文件位置:{out_root / GIF_SUBDIR} 与 {out_root / PNG_SUBDIR}")
    if args.qq:
        print("QQ 沙箱里可直接打开:~/qq/tg2qq/qq-gif")
    if failures:
        print(f"\n有 {len(failures)} 个文件失败,详见 {out_root / 'report.json'}")
    return 0 if not failures else 2


if __name__ == "__main__":
    sys.exit(main())
