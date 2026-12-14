#!/usr/bin/env python3
"""xedit/xcomp.py — XCOMP, the 2.5D documentary compositor: bundle, register, scene, stills, render (spec: ENGINE.md).

The engine is Canvas2D JavaScript (js/core.js + one js/skills_<ref>.js per reference family) drawn by kits.py's page
contract (Chromium --disable-gpu, kits.SHUTTER sub-frames averaged, 30 fps). This module:

    bundle(packs)       js/*.js → build/xcomp[_packs].js (+ the build() / frame(t) globals) and build/kit[_packs].json
    register(packs)     kits.register_gen_kit(manifest) → kit "xedit" / "xedit_r06" (no edit of kits.py); a spec's
                        "packs": ["r06"] bundles only those skill files (other builders' packs stay out of its page)
    scene(spec, base)   the page's scene: image paths → data URIs at the needed size (JPEG, WebP with alpha for
                        cut-outs), image sizes, face boxes + 5 landmarks (YuNet, cached) for people
    validate(spec)      problems in a spec (unknown skills, missing images, times) — [] when it is fine
    stills(spec, times, out.jpg)   ONE browser: a contact sheet of chosen times with the real ms per frame
    compare(spec, ref.mp4, times, out.jpg)   the same times side by side with a reference video
    render(spec, out.mp4)          kits.render(workers=1) + <out>.sfx.json for the mixer; kits.render hands an XCOMP
                        page's frame loop to xedit/fastshutter.py (the motion-aware shutter: the middle sub-frame
                        always, the shutter's sides only where something moves, averaged in the page, one JPEG per
                        frame; FRONTIER_XCOMP_FAST_SHUTTER=0 = kits' own loop; ~/frontier_refs/xedit/speed/LOG.md)
    registry()          registry.json from the SKILL objects + the study's looks_like/use_when/sfx

CLI (run from ~/Desktop/Frontier):
    python3 -m xedit.xcomp stills  SPEC OUT.jpg [t …]        (≤ 24 times per call; default 24 across the spec)
    python3 -m xedit.xcomp render  SPEC OUT.mp4               (full renders only through ~/pharos3d/gpurun.py)
    python3 -m xedit.xcomp compare SPEC REF.mp4 OUT.jpg [t …]
    python3 -m xedit.xcomp bundle | registry | validate SPEC
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
JS = HERE / "js"
BUILD = HERE / "build"
CACHE = BUILD / "cache"
KIT = "xedit"
W, H, FPS = 1920, 1080, 30
WORK = Path(os.environ.get("XEDIT_WORK") or (Path.home() / "frontier_refs" / "xedit" / "work" / "engine"))
STUDY = Path.home() / "frontier_refs" / "xedit" / "study"
YUNET = Path(os.environ.get("FRONTIER_MODELS") or (Path.home() / ".frontier" / "models")) / "face_detection_yunet_2023mar.onnx"
CHROME_ARGS = ["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"]

if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))


# ── bundle + register ────────────────────────────────────────────────────────────────────────────────────────────
FOOTER = """
// ── kits.py page contract: the only two globals ──
function build() { XC.build(); }
function frame(t) { return XC.frame(t); }
"""


def _syntax_ok(path: Path) -> str:
    """'' when node accepts the file (or node is not installed), else node's message."""
    node = shutil.which("node")
    if not node:
        return ""
    r = subprocess.run([node, "--check", str(path)], capture_output=True, text=True, timeout=60)
    return "" if r.returncode == 0 else (r.stderr or r.stdout).strip()[:400]


def _write_atomic(path: Path, text: str) -> None:
    """Replace a file in one step: a render that reads it never sees half of it (several builders bundle at night)."""
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def kit_name(packs=None) -> str:
    """The kit a pack selection registers as: "xedit" (every skills_*.js) or "xedit_<pack>_…" (only those)."""
    return KIT if not packs else KIT + "_" + "_".join(str(p) for p in packs)


def bundle(packs=None) -> Path:
    """build/xcomp[_packs].js (core + skills_*.js + footer) and build/kit[_packs].json; returns the manifest path.
    packs=None: every skills_*.js that passes `node --check` (a broken pack of another builder is skipped, not fatal);
    packs=["r06"]: only those packs (a broken one raises)."""
    files = sorted(JS.glob("skills_*.js")) if not packs else [JS / f"skills_{p}.js" for p in packs]
    parts = [JS / "core.js"]
    for f in files:
        if not f.exists():
            raise FileNotFoundError(f"xcomp: no skill pack {f.name}")
        bad = _syntax_ok(f)
        if bad:
            if packs:
                raise RuntimeError(f"xcomp: {f.name} does not parse: {bad}")
            print(f"  xcomp: skipping {f.name} (does not parse: {bad[:160]})", file=sys.stderr)
            continue
        parts.append(f)
    js = [f"// XCOMP bundle — generated by xedit/xcomp.py from {', '.join(p.name for p in parts)}. Do not edit.\n"]
    for p in parts:
        js.append(f"\n// ════ {p.name} ════\n" + p.read_text(encoding="utf-8"))
    js.append(FOOTER)
    BUILD.mkdir(parents=True, exist_ok=True)
    tag = kit_name(packs)[len(KIT):]
    _write_atomic(BUILD / f"xcomp{tag}.js", "".join(js))
    kit = json.loads((HERE / "kit.json").read_text(encoding="utf-8"))
    kit["js"] = f"xcomp{tag}.js"
    kit["name"] = kit_name(packs)
    man = BUILD / f"kit{tag}.json"
    _write_atomic(man, json.dumps(kit, indent=1))
    return man


def register(packs=None) -> str:
    """Bundle and register the kit with kits.py for this process (kits.register_gen_kit) → its kit name."""
    import kits
    man = bundle(packs)
    for f in json.loads(man.read_text())["fonts"]:            # iCloud may have evicted a face: read it in the foreground
        for p in (kits.FONTS / f[1], kits.KIT_DIR / "fonts" / f[1]):
            if p.exists():
                p.read_bytes()
    name = kits.register_gen_kit(man)
    if name != kit_name(packs):
        raise RuntimeError(f"xcomp: kits.register_gen_kit refused {man}")
    return name


# ── scene: images → data URIs at the needed size, sizes, faces ──────────────────────────────────────────────────
def _load_spec(spec, base=None):
    if isinstance(spec, (str, Path)):
        p = Path(spec).expanduser()
        return json.loads(p.read_text(encoding="utf-8")), (Path(base) if base else p.parent)
    return dict(spec), (Path(base) if base else Path.cwd())


def _resolve(base: Path, src: str) -> Path:
    p = Path(os.path.expanduser(str(src)))
    return p if p.is_absolute() else (base / p)


def _has_alpha(im) -> bool:
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        a = im.convert("RGBA").getchannel("A")
        return a.getextrema()[0] < 250
    return False


def _encode(path: Path, max_px: int, quality: int = 90):
    """(data URI, w, h, alpha, bbox) — cached in build/cache by file content + size limit. bbox = the opaque part of a
    cut-out in fractions [x0, y0, x1, y1] (people are framed by it)."""
    from PIL import Image, ImageOps
    raw = path.read_bytes()                                      # reading it also brings an evicted file back
    key = hashlib.sha1(raw + f"|{max_px}|{quality}|v3".encode()).hexdigest()[:20]
    CACHE.mkdir(parents=True, exist_ok=True)
    cf = CACHE / f"{key}.json"
    if cf.exists():
        try:
            d = json.loads(cf.read_text())
            return d["uri"], d["w"], d["h"], d["alpha"], d.get("bbox") or [0, 0, 1, 1]
        except (ValueError, KeyError):
            pass
    im = Image.open(io.BytesIO(raw))
    im = ImageOps.exif_transpose(im)
    alpha = _has_alpha(im)
    im = im.convert("RGBA" if alpha else "RGB")
    bbox = [0, 0, 1, 1]
    if alpha:
        bb = im.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
        if bb:
            bbox = [round(bb[0] / im.size[0], 4), round(bb[1] / im.size[1], 4), round(bb[2] / im.size[0], 4), round(bb[3] / im.size[1], 4)]
    if max(im.size) > max_px:
        im.thumbnail((max_px, max_px), Image.LANCZOS)
    buf = io.BytesIO()
    if alpha:
        im.save(buf, "WEBP", quality=quality, method=4, alpha_quality=100)
        mime = "image/webp"
    else:
        im.save(buf, "JPEG", quality=quality, optimize=True)
        mime = "image/jpeg"
    uri = f"data:{mime};base64," + base64.b64encode(buf.getvalue()).decode()
    cf.write_text(json.dumps({"uri": uri, "w": im.size[0], "h": im.size[1], "alpha": alpha, "bbox": bbox}))
    return uri, im.size[0], im.size[1], alpha, bbox


_DET = None


def face_info(path: Path):
    """{box: [x, y, w, h], lm: [[x, y] × 5], score} in fractions of the picture (the biggest face), or None.
    YuNet (OpenCV model zoo, the model faceid.py keeps in ~/.frontier/models); cached per file content."""
    global _DET
    raw = Path(path).read_bytes()
    key = hashlib.sha1(raw).hexdigest()[:20]
    CACHE.mkdir(parents=True, exist_ok=True)
    cf = CACHE / "faces.json"
    db = json.loads(cf.read_text()) if cf.exists() else {}
    if key in db:
        return db[key]
    got = None
    try:
        import cv2
        import numpy as np
        from PIL import Image
        if not YUNET.exists():
            raise FileNotFoundError(YUNET)
        im = Image.open(io.BytesIO(raw)).convert("RGBA")
        bg = Image.new("RGBA", im.size, (128, 128, 128, 255))
        bg.alpha_composite(im)
        rgb = bg.convert("RGB")
        k = min(1.0, 1280.0 / max(rgb.size))
        small = rgb.resize((max(1, int(rgb.size[0] * k)), max(1, int(rgb.size[1] * k)))) if k < 1 else rgb
        arr = cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2BGR)
        if _DET is None:
            _DET = cv2.FaceDetectorYN.create(str(YUNET), "", (arr.shape[1], arr.shape[0]), 0.6, 0.3, 5000)
        _DET.setInputSize((arr.shape[1], arr.shape[0]))
        _, found = _DET.detect(arr)
        if found is not None and len(found):
            f = max(found, key=lambda r: r[2] * r[3])
            w, h = arr.shape[1], arr.shape[0]
            got = {"box": [round(float(f[0]) / w, 5), round(float(f[1]) / h, 5), round(float(f[2]) / w, 5), round(float(f[3]) / h, 5)],
                   "lm": [[round(float(f[4 + 2 * i]) / w, 5), round(float(f[5 + 2 * i]) / h, 5)] for i in range(5)],
                   "score": round(float(f[14]), 3)}
    except Exception as e:                                       # noqa: BLE001 - no face info is not an error
        print(f"  xcomp: no face detection for {Path(path).name} ({e})", file=sys.stderr)
    db[key] = got
    cf.write_text(json.dumps(db, indent=0))
    return got


def scene(spec, base=None) -> dict:
    """The scene JSON the page gets: spec + images as data URIs + image_info {w, h, alpha} + faces."""
    sp, base = _load_spec(spec, base)
    sc = {k: v for k, v in sp.items() if not k.startswith("_")}
    sc["type"] = "comp"
    sc["duration"] = float(sp.get("duration") or 10.0)
    imgs, info, faces = {}, {}, dict(sp.get("faces") or {})
    for iid, ref in (sp.get("images") or {}).items():
        if isinstance(ref, str) and ref.startswith("data:"):
            imgs[iid] = ref
            continue
        r = ref if isinstance(ref, dict) else {"src": ref}
        path = _resolve(base, r["src"])
        if not path.exists():
            raise FileNotFoundError(f"xcomp: image {iid}: {path}")
        uri, w, h, alpha, bbox = _encode(path, int(r.get("max", 1800 if r.get("person") else 2400)), int(r.get("quality", 90)))
        imgs[iid] = uri
        info[iid] = {"w": w, "h": h, "alpha": alpha, "bbox": bbox}
        if isinstance(r.get("fade"), dict):                     # soft edges for this picture: {left, right, top, bottom}
            info[iid]["fade"] = r["fade"]
        if iid not in faces and (r.get("person") or r.get("face") is True):
            fi = face_info(path)
            if fi:
                faces[iid] = fi
        elif isinstance(r.get("face"), dict):
            faces[iid] = r["face"]
    sc["images"], sc["image_info"], sc["faces"] = imgs, info, faces
    sc.setdefault("seed", 7)
    sc.setdefault("shutter", 3)
    return sc


def skill_ids() -> list:
    """The skill ids the JS defines (read from the source: `SKILL.<id> = {`)."""
    import re
    ids = []
    for p in sorted(JS.glob("skills_*.js")):
        ids += re.findall(r"^(?:SKILL|SK)\.([a-z0-9_]+)\s*=", p.read_text(encoding="utf-8"), re.M)
    return ids


PROCEDURAL = {"tree", "trunk", "paper", "map", "existing"}                    # names a skill draws itself when no image is given


def validate(spec, base=None) -> list:
    """Problems in a spec ([] = fine): unknown skills, missing image files, nodes outside the duration."""
    sp, base = _load_spec(spec, base)
    out = []
    dur = sp.get("duration")
    if not isinstance(dur, (int, float)) or dur <= 0:
        out.append("duration must be a positive number")
        dur = 1e9
    known = set(skill_ids())
    imgs = sp.get("images") or {}
    for iid, ref in imgs.items():
        src = ref if isinstance(ref, str) else (ref or {}).get("src")
        if not src:
            out.append(f"image {iid}: no src")
        elif not str(src).startswith("data:") and not _resolve(base, src).exists():
            out.append(f"image {iid}: missing file {src}")
    img_keys = ("subject", "subject_b", "plate", "plate_b", "photo", "left", "right", "occluder", "ground", "src")
    for i, n in enumerate(sp.get("timeline") or []):
        if not isinstance(n, dict) or "skill" not in n:
            out.append(f"timeline[{i}]: not a {{skill, t}} node")
            continue
        if n["skill"] not in known:
            out.append(f"timeline[{i}]: unknown skill {n['skill']}")
        t = n.get("t", 0)
        if not isinstance(t, (int, float)) or t < 0 or t > dur:
            out.append(f"timeline[{i}] {n['skill']}: t={t} outside 0..{dur}")
        for k in img_keys:
            v = n.get(k)
            if isinstance(v, str) and v not in imgs and v not in PROCEDURAL and not v.startswith("gen:"):
                out.append(f"timeline[{i}] {n['skill']}: {k}={v} is not in images")
    for i, L in enumerate(sp.get("layers") or []):
        if not isinstance(L, dict):
            out.append(f"layers[{i}]: not an object")
    return out


# ── Chromium (one at a time) ─────────────────────────────────────────────────────────────────────────────────────
class _Page:
    """One Chromium + one page with the scene built; closes everything on exit."""

    def __init__(self, html: str, timeout_ms: int = 240000):
        self.html, self.timeout = html, timeout_ms

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        try:                                    # Frontier's machine-wide browser gate (< 2 browsers, memory room) —
            import motion                       # several builders preview at once; kits.render uses the same gate
            gate = motion._PW_START
        except Exception:                       # noqa: BLE001
            import contextlib
            gate = contextlib.nullcontext()
        with gate:
            self.pw = sync_playwright().start()
            try:
                self.browser = self.pw.chromium.launch(args=CHROME_ARGS)
            except BaseException:
                self.pw.stop()
                raise
        try:
            self.page = self.browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            self.page.set_default_timeout(self.timeout)
            self.page.set_content(self.html, wait_until="load", timeout=self.timeout)
            self.page.wait_for_function("window.__ready===true", timeout=self.timeout)
            err = self.page.evaluate("window.__err||''")
            if err:
                raise RuntimeError(f"xcomp: page error: {err[:1200]}")
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self.page

    def __exit__(self, *a):
        for f in (lambda: self.browser.close(), lambda: self.pw.stop()):
            try:
                f()
            except Exception:                                    # noqa: BLE001
                pass
        return False


def page_html(spec, base=None):
    import kits
    sc = scene(spec, base)
    kit = register(sc.get("packs"))
    return kits.build_html(kit, sc), sc


def _sheet(frames: list, out: Path, cols: int = 4, tw: int = 480, title: str = ""):
    from PIL import Image, ImageDraw, ImageFont
    th = tw * 9 // 16
    rows = (len(frames) + cols - 1) // cols
    top = 34 if title else 0
    sheet = Image.new("RGB", (cols * tw + (cols - 1) * 4, top + rows * (th + 4)), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(str(FRONTIER / "assets" / "fonts" / "Inter-Bold.ttf"), 16)
        tfont = ImageFont.truetype(str(FRONTIER / "assets" / "fonts" / "Inter-Bold.ttf"), 20)
    except OSError:
        font = tfont = ImageFont.load_default()
    if title:
        d.text((8, 6), title, fill=(255, 220, 90), font=tfont)
    for i, (img, label) in enumerate(frames):
        im = img.convert("RGB").resize((tw, th), Image.LANCZOS)
        x, y = (i % cols) * (tw + 4), top + (i // cols) * (th + 4)
        sheet.paste(im, (x, y))
        if label:
            w = int(d.textlength(label, font=font)) + 12
            d.rectangle([x, y, x + w, y + 22], fill=(0, 0, 0))
            d.text((x + 6, y + 2), label, fill=(255, 235, 60), font=font)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)
    return out


def stills(spec, times=None, out=None, base=None, cols: int = 4, frames_dir=None, title: str = "") -> dict:
    """Render chosen times in ONE browser (≤ 24), measure the real ms of each frame, write a contact sheet."""
    from PIL import Image
    html, sc = page_html(spec, base)
    dur = sc["duration"]
    times = [float(t) for t in (times or [round(dur * (i + 0.5) / 24, 3) for i in range(24)])][:24]
    shots, ms = [], []
    t_load = time.time()
    with _Page(html) as page:
        load_s = time.time() - t_load
        info = page.evaluate("window.__xc ? {stats: window.__xc.stats, warn: window.__xc.warn} : null") or {}
        page.evaluate("(t)=>XC.measure(t)", times[0])            # warm-up (JIT): not reported
        for t in times:
            m = float(page.evaluate("(t)=>XC.measure(t)", t))
            raw = page.screenshot(type="jpeg", quality=90, clip={"x": 0, "y": 0, "width": W, "height": H})
            ms.append(m)
            shots.append(Image.open(io.BytesIO(raw)))
    if frames_dir:
        fd = Path(frames_dir)
        fd.mkdir(parents=True, exist_ok=True)
        for t, im in zip(times, shots):
            im.save(fd / f"x_{t:07.3f}.jpg", quality=92)
    res = {"times": times, "ms": [round(v, 1) for v in ms], "avg_ms": round(sum(ms) / len(ms), 1),
           "max_ms": round(max(ms), 1), "load_s": round(load_s, 1), "stats": info.get("stats"), "warn": info.get("warn")}
    if out:
        out = Path(out).expanduser()
        _sheet([(im, f"{t:.2f}s  {m:.0f} ms") for t, im, m in zip(times, shots, ms)], out, cols,
               title=title or f"XCOMP stills — avg {res['avg_ms']} ms/frame, max {res['max_ms']} ms (renderFrame + flush, 1920x1080, CPU)")
        res["sheet"] = str(out)
    return res


def ref_frames(ref: Path, times: list) -> list:
    """Frames of a reference video at the given times (ffmpeg, accurate seek)."""
    from PIL import Image
    out = []
    for t in times:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(ref), "-frames:v", "1", "-f", "image2pipe",
                            "-vcodec", "mjpeg", "-q:v", "3", "-"], capture_output=True)
        out.append(Image.open(io.BytesIO(r.stdout)) if r.returncode == 0 and r.stdout else Image.new("RGB", (W, H)))
    return out


def compare(spec, ref, out, times=None, base=None) -> dict:
    """Side by side: the reference (left) and XCOMP (right) — 2 pairs per row. A time may be "ref_t:our_t" (a replica
    whose beats sit elsewhere on its own clock)."""
    sp, _ = _load_spec(spec, base)
    dur = float(sp.get("duration") or 10)
    pairs = []
    for t in (times or [round(dur * (i + 0.5) / 12, 2) for i in range(12)])[:12]:
        a, _, b = str(t).partition(":")
        pairs.append((float(a), float(b or a)))
    times = [b for _, b in pairs]
    tmp = WORK / "tmp_compare"
    res = stills(spec, times, None, base, frames_dir=tmp)
    from PIL import Image
    ours = [Image.open(tmp / f"x_{t:07.3f}.jpg") for t in times]
    refs = ref_frames(Path(ref).expanduser(), [a for a, _ in pairs])
    frames = []
    for (ta, tb), r, o, m in zip(pairs, refs, ours, res["ms"]):
        frames += [(r, f"REF {ta:.2f}s"), (o, f"XCOMP {tb:.2f}s  {m:.0f} ms")]
    _sheet(frames, Path(out).expanduser(), 4, title=f"reference (left) vs XCOMP (right) — avg {res['avg_ms']} ms/frame")
    shutil.rmtree(tmp, ignore_errors=True)
    res["sheet"] = str(out)
    return res


def expansion(spec, base=None) -> dict:
    """Build the scene once (no frames): sfx cues, layer list, warnings."""
    html, _ = page_html(spec, base)
    with _Page(html) as page:
        return page.evaluate("window.__xc")


def render(spec, out, base=None, sfx: bool = True) -> Path:
    """The whole spec → mp4 through kits.render (workers=1, kits.SHUTTER sub-frames); frames in WORK/tmp."""
    import kits
    out = Path(out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if sfx:
        xc = expansion(spec, base) or {}
        out.with_suffix(".sfx.json").write_text(json.dumps(xc.get("sfx") or [], indent=1))
    sc = scene(spec, base)
    kit = register(sc.get("packs"))
    if out.exists():
        out.unlink()
    tmp = WORK / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    old = tempfile.tempdir
    tempfile.tempdir = str(tmp)
    t0 = time.time()
    try:
        kits.render(kit, [(sc, out)], workers=1)
    finally:
        tempfile.tempdir = old
    n = int(round(sc["duration"] * FPS))
    el = time.time() - t0
    print(f"xcomp: rendered {out} — {n} frames × {sc.get('shutter', 3)} sub-frames in {el:.0f} s "
          f"({el / max(1, n) * 1000:.0f} ms per output frame incl. screenshots)", flush=True)
    return out


# ── registry (what the director / autostyle prompts read) ────────────────────────────────────────────────────────
_SKILL_DUMP = ("JSON.stringify(Object.entries(XC.SKILL).map(([id,s])=>({id, family: s.family || '', dur: s.dur || 0, "
               "params: s.params || {}, inputs: s.inputs || [], doc: s.doc || '', sfx: s.sfx || [], example: s.example || null})))")


def skill_objects() -> list:
    """The SKILL objects as JSON (node when it is installed, else one Chromium page)."""
    man = bundle()
    js = (BUILD / json.loads(man.read_text())["js"]).read_text(encoding="utf-8")
    node = shutil.which("node")
    if node:
        f = BUILD / "_dump.js"
        f.write_text("const W=1920,H=1080,D=10,S={},P={},scene=null;\n" + js + f"\nconsole.log({_SKILL_DUMP});\n", encoding="utf-8")
        r = subprocess.run([node, str(f)], capture_output=True, text=True, timeout=60)
        f.unlink(missing_ok=True)
        if r.returncode == 0:
            return json.loads(r.stdout)
        print(f"  xcomp: node failed ({r.stderr[:300]}) — using Chromium", file=sys.stderr)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=CHROME_ARGS)
        try:
            pg = b.new_page()
            pg.add_script_tag(content="const W=1920,H=1080,D=10,S={},P={},scene=null;\n" + js)
            return json.loads(pg.evaluate(_SKILL_DUMP))
        finally:
            b.close()


def registry(out=None) -> Path:
    objs = skill_objects()
    study = {}
    for f in sorted(STUDY.glob("*/skills.json")):
        try:
            for s in json.loads(f.read_text(encoding="utf-8")):
                study.setdefault(s["id"], s)
        except (ValueError, KeyError, TypeError):
            pass
    skills = []
    for o in objs:
        s = study.get(o["id"], {})
        skills.append({"id": o["id"], "family": o["family"] or s.get("family", ""), "ref": s.get("ref", ""),
                       "looks_like": s.get("looks_like", o.get("doc", "")), "use_when": s.get("use_when", ""),
                       "inputs": o.get("inputs") or s.get("inputs", []), "params": o["params"], "duration": o["dur"],
                       "sfx": o.get("sfx") or s.get("sfx", []), "signature": bool(s.get("signature")),
                       "example": o.get("example") or {"skill": o["id"], "t": 0.0}})
    out = Path(out) if out else HERE / "registry.json"
    out.write_text(json.dumps({"engine": "xcomp 1.0", "generated": time.strftime("%Y-%m-%d %H:%M"),
                               "note": "generated by xedit/xcomp.py registry() from js/skills_*.js + study/*/skills.json — do not edit",
                               "skills": skills}, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def main(argv: list) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, a = argv[0], argv[1:]
    if cmd == "bundle":
        print(bundle())
    elif cmd == "registry":
        print(registry())
    elif cmd == "validate":
        probs = validate(a[0])
        print("\n".join(probs) or "ok")
        return 1 if probs else 0
    elif cmd == "stills":
        r = stills(a[0], [float(x) for x in a[2:]] or None, a[1])
        for t, m in zip(r["times"], r["ms"]):
            print(f"  t={t:7.3f}s  {m:6.1f} ms")
        print(f"xcomp stills: {r['sheet']} — avg {r['avg_ms']} ms, max {r['max_ms']} ms per frame; page load {r['load_s']} s; "
              f"textures {((r.get('stats') or {}).get('tex_px', 0) / 1e6):.1f} Mpx; warnings: {r.get('warn') or []}")
    elif cmd == "compare":
        r = compare(a[0], a[1], a[2], a[3:] or None)
        print(f"xcomp compare: {r['sheet']} — avg {r['avg_ms']} ms per frame")
    elif cmd == "render":
        render(a[0], a[1])
    else:
        print(f"unknown command {cmd}\n{__doc__}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
