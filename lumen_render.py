"""lumen_render.py — LUMEN scene specs -> mp4 parts -> one picture (engine v6, bible STYLE_2D §17.4).

Each scene = one HTML page (assets/lumen runtime + genome + scene JSON + Kode Mono/Montserrat as base64) rendered in
headless Chromium with --disable-gpu (folio._launch), one JPEG screenshot per frame piped to libx264, joined
frame-exact by folio.compose, every part's frame count verified (memory ffmpeg-concat-exits-zero-truncated).
Locks: folio.render_lock (= ~/pharos3d/.gpu.lock on Robin's Mac) unless LUMEN_HELD_LOCK=1 says the caller already
holds it (gpurun.py wraps the whole CLI run — taking the same flock twice would deadlock). Max 2 page workers.
"""
import base64
import contextlib
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import folio

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets" / "lumen"
FONTS = HERE / "assets" / "fonts"
RUNTIME = ["core2d.js", "draw.js", "text.js", "props.js", "actors.js", "worlds.js", "devices/objects.js", "devices/words.js",
           "devices/cards.js"]
FACES = [("Kode Mono", "KodeMono.ttf", "400 700"), ("Montserrat", "Montserrat-ExtraBold.ttf", "800"),
         ("Montserrat", "Montserrat-Book.ttf", "400")]
W, H, FPS = 1920, 1080, 30
VERSION = "lumen-rt-1"
_C: dict = {}


def font_css() -> str:
    if "css" not in _C:
        _C["css"] = "\n".join(
            f"@font-face{{font-family:'{fam}';font-weight:{wt};src:url(data:font/ttf;base64,"
            f"{base64.b64encode((FONTS / f).read_bytes()).decode()});font-display:block}}" for fam, f, wt in FACES)
    return _C["css"]


def runtime_js() -> str:
    parts = []
    for name in RUNTIME:
        f = ASSETS / name
        if f.exists():
            parts.append(f"/* ── {name} ── */\n" + f.read_text(encoding="utf-8"))
        elif name == "core2d.js":
            raise FileNotFoundError(f"LUMEN runtime missing: {f}")
    return "\n".join(parts)


PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>__FONTS__
html,body{margin:0;width:1920px;height:1080px;overflow:hidden;background:#000}canvas{display:block}</style></head><body>
<script>window.__ready=false;window.__err="";
window.onerror=(m,s,l,c,e)=>{window.__err=String((e&&e.stack)||m).slice(0,1200);window.__ready=true;};</script>
<script>__RUNTIME__</script>
<script>const SCENE=__SCENE__;
(async()=>{try{await LUMEN.boot(SCENE);window.renderFrame(0);}catch(e){window.__err=String((e&&e.stack)||e).slice(0,1200);}
window.__ready=true;})();</script></body></html>"""


def build_page(scene: dict) -> str:
    safe = lambda s: s.replace("</script", "<\\/script")
    return (PAGE.replace("__FONTS__", font_css()).replace("__RUNTIME__", safe(runtime_js()))
            .replace("__SCENE__", safe(json.dumps(scene, ensure_ascii=False))))


def scene_key(scene: dict) -> str:
    """Cache key: scene JSON + runtime version + runtime source -> only changed scenes re-render ('patch, don't regenerate')."""
    h = hashlib.sha1(json.dumps(scene, sort_keys=True).encode())
    h.update(VERSION.encode()); h.update(runtime_js().encode())
    return h.hexdigest()[:16]


@contextlib.contextmanager
def lock(name: str):
    if os.environ.get("LUMEN_HELD_LOCK") == "1":
        yield
    else:
        with folio.render_lock(name):
            yield


def frames_of(mp4: Path) -> int:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(mp4)], capture_output=True, text=True).stdout
    m = re.search(r"\d+", out or "")
    return int(m.group(0)) if m else 0


def render_scene(browser, scene: dict, out: Path, log=print) -> Path:
    n = max(1, int(round(float(scene["dur"]) * FPS)))
    part = out.with_suffix(".part.mp4")
    page, err = folio._open(browser, build_page(scene), out.parent / "_pages")
    if err:
        page.close()
        raise RuntimeError(f"{scene.get('id')}: {err}")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p",
                           "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                           "-r", str(FPS), str(part)], stdin=subprocess.PIPE)
    try:
        for k in range(n):
            t = k / FPS
            sub = int(page.evaluate("(t)=>window.__shutter(t)", t) or 1)
            ff.stdin.write(folio._shot(page, t, min(max(sub, 1), 4), FPS, 92))
            if k in (0, n - 1) or k % 150 == 0:
                err = page.evaluate("window.__err||''")
                if err:
                    raise RuntimeError(f"{scene.get('id')} at {t:.2f}s: {err}")
    finally:
        ff.stdin.close()
        ok = ff.wait() == 0
        page.close()
    if not ok:
        raise RuntimeError(f"ffmpeg failed on {out.name}")
    got = frames_of(part)
    if got != n:
        raise RuntimeError(f"{out.name}: {got} frames, planned {n}")
    part.replace(out)
    log(f"  lumen: {scene.get('id')} rendered ({n} frames)")
    return out


def render_all(scenes: list, sdir: Path, force: bool = False, log=print) -> list:
    """Every scene -> sdir/<id>_<key>.mp4 (cached by key). One Chromium, scenes in order (2 workers max by contract)."""
    sdir.mkdir(parents=True, exist_ok=True)
    outs, todo = [], []
    for sc in scenes:
        p = sdir / f"{sc['id']}_{scene_key(sc)}.mp4"
        outs.append(p)
        if force or not p.exists() or frames_of(p) != max(1, int(round(sc["dur"] * FPS))):
            todo.append((sc, p))
    if todo:
        from playwright.sync_api import sync_playwright
        with lock(f"lumen {len(todo)} scenes"), sync_playwright() as pw:
            browser = folio._launch(pw)
            try:
                for sc, p in todo:
                    render_scene(browser, sc, p, log)
            finally:
                browser.close()
    return outs


def stills(scene: dict, times: list, out_dir: Path, prefix: str = "still") -> list:
    """PNG stills of one scene at the given times (for checks and proof sheets)."""
    from playwright.sync_api import sync_playwright
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with lock(f"lumen stills {scene.get('id')}"), sync_playwright() as pw:
        browser = folio._launch(pw)
        page, err = folio._open(browser, build_page(scene), out_dir / "_pages")
        if err:
            browser.close()
            raise RuntimeError(err)
        for t in times:
            page.evaluate("(t)=>window.renderFrame(t)", float(t))
            p = out_dir / f"{prefix}_{float(t):06.2f}.png"
            page.screenshot(path=str(p), clip={"x": 0, "y": 0, "width": W, "height": H})
            err = page.evaluate("window.__err||''")
            if err:
                browser.close()
                raise RuntimeError(f"at {t}: {err}")
            paths.append(p)
        browser.close()
    return paths


def compose(scenes: list, mp4s: list, out: Path, total: float) -> Path:
    """Hard cuts (X1) and in-world arrivals need no blend: folio.compose with d = 0 joins frame-exact."""
    rows = [dict(t0=s["t0"], dur=s["dur"], **{"in": {"d": float((s.get("in") or {}).get("d") or 0)}}) for s in scenes]
    folio.compose(rows, mp4s, out, total, FPS)
    n, want = frames_of(out), int(round(total * FPS))
    if n != want:
        raise RuntimeError(f"LUMEN: joined picture has {n} frames, planned {want}")
    return out
