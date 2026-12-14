#!/usr/bin/env python3
"""linux/golden.py — does a Linux server draw the same pictures as the Mac? Golden frames, drawn and compared.

    python linux/golden.py render DIR               draw the golden set on this machine into DIR (PNGs + meta.json)
    python linux/golden.py compare MAC LINUX OUT    compare two sets: OUT/report.md, and per frame a side-by-side
                                                    (left: first set, right: second) and a heat map of what differs

The set is Frontier's own motion graphics, drawn exactly the way motion.render_scenes draws them — motion.build_html,
Playwright's Chromium with the same flags (--font-render-hinting=none, sRGB, no GPU), 1920x1080, window.renderFrame(t)
— but saved as PNG at fixed moments, so the comparison sees Chromium's pixels and not a JPEG/H.264 encoder's. Eight
scenes cover what differs between systems: accents (Czech, Polish, German, French), colour emoji, Chinese/Japanese/
Korean (fallback fonts), big numbers, lists, monospace. A ninth frame is a burnt-in subtitle line through ffmpeg's
libass with the bundled Inter ExtraBold (fontsdir), the way make_video burns captions.

Verdict per frame: "same" (PSNR >= 40 dB or under 0.1 % of pixels changed), "close" (PSNR >= 30 dB and under 2 %),
else "different" — look at the side-by-side then. Draw both sets with the same Playwright version (Linux pins the
Mac's, 1.58.0): another Chromium build alone moves pixels.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
FONTS = HERE / "assets" / "fonts"
W, H, FPS = 1920, 1080, 30
DUR = 6.0
MOMENTS = (1.5, 5.0)           # mid-animation, and the settled end state

SCENES = [
    {"template": "title", "title": "Příliš žluťoučký kůň úpěl ďábelské ódy",
     "subtitle": "Zażółć gęślą jaźń · Größenwahn · « Ça va ? » — 1 234 567 Kč"},
    {"template": "title", "title": "Emoji: 🚀 🎬 🔥 ✅ 🇨🇿 ❤️", "subtitle": "Colour emoji come from the system font"},
    {"template": "title", "title": "北朝鮮 · 김정은 · 東京タワー", "subtitle": "Chinese, Korean, Japanese — fallback fonts"},
    {"template": "stat", "value": "98,6 %", "title": "Úspěšnost", "subtitle": "of every render this month"},
    {"template": "checklist", "title": "Před vydáním",
     "items": [{"label": "Ověřit fakta"}, {"label": "Zkontrolovat titulky"}, {"label": "Nahrát náhled"},
               {"label": "Naplánovat vydání"}]},
    {"template": "compare", "title": "Mac vs Linux",
     "items": [{"label": "macOS", "text": "CoreText, Apple Color Emoji"},
               {"label": "Linux", "text": "FreeType, Noto Color Emoji"}]},
    {"template": "timeline", "title": "Frontier",
     "items": [{"label": "2025", "text": "První verze"}, {"label": "2026", "text": "Engine v6"},
               {"label": "2027", "text": "Linux"}]},
    {"template": "typing", "title": "$ sudo frontier doctor", "subtitle": "monospace · 0123456789 · {}[]<>"},
]
SUBTITLE = "Příliš žluťoučký kůň — 1 234 567 lidí"


@contextlib.contextmanager
def render_lock(name: str):
    """The machine's one-render-at-a-time lock (timeline.render_lock's file: FRONTIER_RENDER_LOCK, else
    ~/.frontier/render.lock) — held while Chromium draws, so this never runs beside a render."""
    try:
        import fcntl
    except ImportError:
        yield
        return
    path = Path(os.environ.get("FRONTIER_RENDER_LOCK") or (Path.home() / ".frontier" / "render.lock")).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as f:
        said = False
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not said:
                    print(f"  waiting for another render to finish before {name}", flush=True)
                    said = True
                time.sleep(3)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _engine():
    os.environ.setdefault("FRONTIER_NO_BROWSER", "1")
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env", override=False)
    except ImportError:
        pass
    sys.path.insert(0, str(HERE))
    os.chdir(HERE)
    import make_video as mv
    import motion
    import styles
    styles.apply_to_engine(mv, motion)
    return motion


def render(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    motion = _engine()
    from playwright.sync_api import sync_playwright
    import importlib.metadata as md
    scenes = motion.plan_scenes(SCENES, DUR, style="documentary", seed=7)
    names = []
    with render_lock("golden frames"):
        with motion._PW_START:                      # the Mac's browser gate (memory); a no-op elsewhere
            pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu",
                                               "--font-render-hinting=none"])     # = motion._render_chunk
            for i, sc in enumerate(scenes):
                sc["duration"] = DUR
                page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
                page.set_content(motion.build_html(sc, W, H), wait_until="load")
                page.wait_for_function("window.__ready===true", timeout=45000)
                for t in MOMENTS:
                    page.evaluate("(t)=>window.renderFrame(t)", t)
                    name = f"{i + 1:02d}_{sc['template']}_{t:.1f}s.png"
                    page.screenshot(path=str(out / name), type="png", clip={"x": 0, "y": 0, "width": W, "height": H})
                    names.append(name)
                page.close()
            ver = browser.version
            browser.close()
        finally:
            pw.stop()
    # the subtitle burn: libass through ffmpeg with the bundled fonts, as make_video burns captions
    ass = out / "_sub.ass"
    ass.write_text("[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n\n[V4+ Styles]\n"
                   "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
                   "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                   "Alignment, MarginL, MarginR, MarginV, Encoding\n"
                   "Style: Default,Inter ExtraBold,72,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,"
                   "1,5,2,2,80,80,120,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
                   f"MarginV, Effect, Text\nDialogue: 0,0:00:00.00,0:00:05.00,Default,,0,0,0,,{SUBTITLE}\n",
                   encoding="utf-8")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x3a4a5a:s=1920x1080:d=1",
                        "-vf", f"subtitles={ass.name}:fontsdir={FONTS}", "-frames:v", "1", "09_subtitle_burn.png"],
                       cwd=str(out), capture_output=True, text=True)
    ass.unlink(missing_ok=True)
    if r.returncode == 0:
        names.append("09_subtitle_burn.png")
    else:
        print(f"  subtitle burn failed: {r.stderr.strip()[-300:]}", flush=True)
    ffv = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[:1]
    meta = {"machine": f"{platform.system()} {platform.release()} {platform.machine()}", "host": platform.node(),
            "python": platform.python_version(), "playwright": md.version("playwright"), "chromium": ver,
            "ffmpeg": ffv[0] if ffv else "", "frames": names, "made": time.strftime("%Y-%m-%d %H:%M:%S")}
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"  {len(names)} golden frames in {out} (Chromium {ver}, Playwright {meta['playwright']})", flush=True)
    return 0


def compare(a_dir: Path, b_dir: Path, out: Path) -> int:
    import numpy as np
    from PIL import Image
    out.mkdir(parents=True, exist_ok=True)
    meta_a = json.loads((a_dir / "meta.json").read_text(encoding="utf-8"))
    meta_b = json.loads((b_dir / "meta.json").read_text(encoding="utf-8"))
    rows = []
    for name in meta_a["frames"]:
        pa, pb = a_dir / name, b_dir / name
        if not pb.exists():
            rows.append({"frame": name, "verdict": "missing"})
            continue
        a = np.asarray(Image.open(pa).convert("RGB"), dtype=np.int16)
        b = np.asarray(Image.open(pb).convert("RGB"), dtype=np.int16)
        if a.shape != b.shape:
            rows.append({"frame": name, "verdict": f"size {a.shape[1]}x{a.shape[0]} vs {b.shape[1]}x{b.shape[0]}"})
            continue
        d = np.abs(a - b)
        mse = float((d.astype(np.float64) ** 2).mean())
        psnr = 99.0 if mse == 0 else 10 * math.log10(255 ** 2 / mse)
        changed = float((d.max(axis=2) > 24).mean() * 100)
        verdict = "same" if psnr >= 40 or changed < 0.1 else "close" if psnr >= 30 and changed < 2 else "different"
        rows.append({"frame": name, "psnr": round(psnr, 1), "changed_pct": round(changed, 2),
                     "mean_abs": round(float(d.mean()), 2), "verdict": verdict})
        stem = Path(name).stem
        side = Image.new("RGB", (W, H // 2))
        side.paste(Image.open(pa).convert("RGB").resize((W // 2, H // 2)), (0, 0))
        side.paste(Image.open(pb).convert("RGB").resize((W // 2, H // 2)), (W // 2, 0))
        side.save(out / f"{stem}_side.jpg", quality=88)
        heat = np.clip(d.max(axis=2) * 4, 0, 255).astype(np.uint8)
        base = (np.asarray(Image.open(pa).convert("L"), dtype=np.float32) * 0.25).astype(np.uint8)
        Image.fromarray(np.dstack([np.maximum(base, heat), base, base])).resize((W // 2, H // 2)).save(
            out / f"{stem}_heat.jpg", quality=85)
    lines = [f"# Golden frames: {a_dir.name} vs {b_dir.name}", "",
             f"- left / first: {meta_a['machine']} · Chromium {meta_a['chromium']} · {meta_a['ffmpeg'][:40]}",
             f"- right / second: {meta_b['machine']} · Chromium {meta_b['chromium']} · {meta_b['ffmpeg'][:40]}", "",
             "| frame | verdict | PSNR dB | pixels changed | mean diff |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['frame']} | {r['verdict']} | {r.get('psnr', '')} | {r.get('changed_pct', '')} % | "
                     f"{r.get('mean_abs', '')} |")
    counts = {v: sum(1 for r in rows if r["verdict"] == v) for v in ("same", "close", "different")}
    lines += ["", f"same {counts['same']} · close {counts['close']} · different {counts['different']} "
                  f"(of {len(rows)})", "", "Per frame: <name>_side.jpg (left first set, right second) and "
                                            "<name>_heat.jpg (red = what differs, 4x amplified)."]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print("\n".join(lines))
    return 0


def main(argv: list) -> int:
    if len(argv) >= 2 and argv[0] == "render":
        return render(Path(argv[1]).expanduser().resolve())
    if len(argv) >= 4 and argv[0] == "compare":
        return compare(Path(argv[1]).expanduser(), Path(argv[2]).expanduser(), Path(argv[3]).expanduser())
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
