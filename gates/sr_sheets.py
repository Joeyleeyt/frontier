"""sr_sheets.py — the pictures selfreview's judge looks at: contact sheets (3x3 frames, 640x360 each, a big id tag,
the film time and the slot on every frame) and motion strips (6 frames of a span in one row, 4 rows a sheet).

    grab(video, t, out, w, h) -> bool
    frame_sheets(video, cells, out_dir, stem) -> [(path, cells on it)]   cells: [{id, t, tag, ch}] (a sheet per chapter)
    strip_sheets(video, strips, out_dir, stem) -> [(path, strips on it)] strips: [{id, t0, step, n, tag}]
"""
from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CW, CH, COLS, ROWS = 640, 360, 3, 3
SW, SH, SN, SROWS = 316, 178, 6, 4
HEAD = 34
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
# 6.0.2 (one final mix a video): the review BEFORE the mix looks at the joined picture (_visual.mp4), which has no
# captions or labels yet — selfreview sets {"ass": <job>/subs_burn.ass, "fontsdir": make_video's ":fontsdir=…"} and
# every frame the judge sees gets them burnt in on the film's own clock, as the final mix will draw them
OVERLAY: dict = {}


def _font(size: int):
    for f in (FONTS / "Inter-SemiBold.ttf", Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")):
        try:
            return ImageFont.truetype(str(f), size)
        except OSError:
            continue
    return ImageFont.load_default()


def mmss(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


def grab(video, t: float, out: Path, w: int = CW, h: int = CH) -> bool:
    ass = Path(str(OVERLAY.get("ass") or ""))
    if OVERLAY.get("ass") and ass.is_file():
        # -copyts: the frame keeps the film's time, so the subtitles filter draws the cues on screen at t (run in the
        # ASS's folder: the filter takes it by name, as the final mix does)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-copyts",
                            "-i", str(Path(str(video)).resolve()), "-frames:v", "1",
                            "-vf", f"subtitles={ass.name}{OVERLAY.get('fontsdir') or ''},scale={w}:{h}", "-q:v", "3",
                            str(Path(out).resolve())], capture_output=True, cwd=str(ass.parent))
        return r.returncode == 0 and Path(out).exists()
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={w}:{h}", "-q:v", "3", str(out)], capture_output=True)
    return r.returncode == 0 and Path(out).exists()


def _tag(d: ImageDraw.ImageDraw, x: int, y: int, text: str, big: str = "") -> None:
    f1, f2 = _font(26), _font(18)
    if big:
        bw = d.textlength(big, font=f1) + 16
        d.rectangle([x, y, x + bw, y + HEAD - 2], fill=(242, 208, 39))
        d.text((x + 8, y + 2), big, fill=(0, 0, 0), font=f1)
        x += bw + 8
    d.text((x, y + 7), text, fill=(235, 235, 235), font=f2)


def frame_sheets(video, cells: list, out_dir: Path, stem: str) -> list:
    out_dir = Path(out_dir)
    fdir = out_dir / "frames"
    fdir.mkdir(parents=True, exist_ok=True)

    def one(c):
        p = fdir / f"{stem}_{c['id']}.jpg"
        return c["id"], (p if grab(video, c["t"], p) else None)
    with ThreadPoolExecutor(max_workers=6) as ex:
        got = dict(ex.map(one, cells))
    # one sheet never spans two chapters (cells carry "ch"): a chapter is looked at as a whole
    chunks, per = [], COLS * ROWS
    for c in cells:
        if not chunks or len(chunks[-1]) >= per or chunks[-1][-1].get("ch") != c.get("ch"):
            chunks.append([])
        chunks[-1].append(c)
    paths = []
    for k, chunk in enumerate(chunks):
        rows = (len(chunk) + COLS - 1) // COLS
        im = Image.new("RGB", (COLS * CW + (COLS - 1) * 6, rows * (CH + HEAD + 6)), (18, 18, 20))
        d = ImageDraw.Draw(im)
        for j, c in enumerate(chunk):
            x, y = (j % COLS) * (CW + 6), (j // COLS) * (CH + HEAD + 6)
            _tag(d, x, y, f"{mmss(c['t'])}  {c.get('tag', '')}"[:60], c["id"])
            if got.get(c["id"]):
                im.paste(Image.open(got[c["id"]]).convert("RGB").resize((CW, CH)), (x, y + HEAD))
            else:
                d.text((x + 20, y + HEAD + 20), "no frame", fill=(255, 80, 80), font=_font(22))
        p = out_dir / f"{stem}_f{k + 1:02d}.jpg"
        im.save(p, quality=88)
        paths.append((p, chunk))
    return paths


def _strip_frames(video, s: dict) -> list:
    n, step = int(s.get("n") or SN), float(s["step"])
    out = []
    for i in range(n):
        p = Path(s["_dir"]) / f"{s['_stem']}_{s['id']}_{i}.jpg"
        out.append(p if grab(video, s["t0"] + i * step, p, SW, SH) else None)
    return out


def strip_sheets(video, strips: list, out_dir: Path, stem: str) -> list:
    out_dir = Path(out_dir)
    fdir = out_dir / "frames"
    fdir.mkdir(parents=True, exist_ok=True)
    for s in strips:
        s["_dir"], s["_stem"] = str(fdir), stem
    with ThreadPoolExecutor(max_workers=4) as ex:
        frames = list(ex.map(lambda s: _strip_frames(video, s), strips))
    paths, f3 = [], _font(15)
    for k in range(0, len(strips), SROWS):
        chunk = strips[k:k + SROWS]
        im = Image.new("RGB", (SN * SW + (SN - 1) * 4, len(chunk) * (SH + HEAD + 22)), (18, 18, 20))
        d = ImageDraw.Draw(im)
        for j, s in enumerate(chunk):
            y = j * (SH + HEAD + 22)
            _tag(d, 0, y, f"{mmss(s['t0'])} +{s['step']:.2f}s/frame  {s.get('tag', '')}"[:110], s["id"])
            for i, p in enumerate(frames[k + j]):
                x = i * (SW + 4)
                d.text((x + 4, y + HEAD + 2), f"{s['t0'] + i * s['step']:.2f}s", fill=(200, 200, 200), font=f3)
                if p:
                    im.paste(Image.open(p).convert("RGB").resize((SW, SH)), (x, y + HEAD + 20))
        p = out_dir / f"{stem}_s{k // SROWS + 1:02d}.jpg"
        im.save(p, quality=88)
        paths.append((p, chunk))
    for s in strips:
        s.pop("_dir", None)
        s.pop("_stem", None)
    return paths
