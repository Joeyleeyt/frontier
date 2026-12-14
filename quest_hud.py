#!/usr/bin/env python3
"""quest_hud.py — the QUEST style's 2D game HUD, laid over the finished video.

    render_overlay(game, dur, out_dir, w=1920, h=1080, fps=30, log=print) -> Path   the HUD as PNG frames + an ffconcat list
    overlay(video, concat, out, log=print) -> bool                                  the HUD over the video (audio copied, length checked)
    sounds() -> dict                                                                 the HUD's SFX, made once into assets/sfx/quest/
    cues(game) -> list                                                               [t, "file:sfx/quest/x.wav", dB, "quest"] rows for the mix

The picture is drawn by assets/kits/quest_hud.js (drawHUD / hudSig) in ONE headless Chromium page: every frame's
signature is computed in one call, and only frames whose signature differs from the previous one are drawn and saved —
the ffconcat list holds each saved frame for as long as nothing changes. The timeline schema: learned/quest/HUD.md.

    /usr/bin/python3 quest_hud.py demo [dur [t0]]      the example timeline over a 3D still → T7 quest_hud_demo/demo.mp4 + sheets
    /usr/bin/python3 quest_hud.py serve                a checking session: one Chromium (GPU lock) serving req_*.json files
    /usr/bin/python3 quest_hud.py stills [--cz] T…     single HUD frames composited over the still (checking by eye)
    /usr/bin/python3 quest_hud.py icons                the icon library on one sheet
    /usr/bin/python3 quest_hud.py sounds               (re)make the SFX and print their levels
"""
from __future__ import annotations

import base64
import contextlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
JS = HERE / "assets" / "kits" / "quest_hud.js"
FONTS = HERE / "assets" / "fonts"
SFX_OUT = HERE / "assets" / "sfx" / "quest"
EXAMPLE = HERE / "learned" / "quest" / "game_example.json"
DEMO_DIR = Path("/Volumes/T7/frontier-learn/quest_hud_demo")
DEMO_BG = Path.home() / ".frontier-learn" / "quest" / "dev" / "out" / "d_01.50.jpg"

FONT_FACES = [  # (family, file, descriptors) — registered in the page from bytes, so no file:// font loading is needed
    ("QCinzel", "Cinzel.ttf", {"weight": "400 900"}),
    ("QMont", "Montserrat-ExtraBold.ttf", {"weight": "800"}),
    ("QMont", "Montserrat-Black.ttf", {"weight": "900"}),
    ("QMont", "Montserrat-Book.ttf", {"weight": "400"}),
]

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<style>html,body{margin:0;padding:0;background:transparent;overflow:hidden}canvas{display:block}</style></head>
<body><canvas id="c" width="%(w)d" height="%(h)d"></canvas><script>%(js)s</script></body></html>"""


# ── the machine: one Chromium at a time, never into a squeezed Mac ──────────────────────────────────────────
def _wait_machine(log=print, min_level: int = 40, min_free_gb: float = 20.0) -> None:
    """Block until macOS reports memory level >= min_level and / has >= min_free_gb free (polled every 20 s)."""
    said = 0.0
    while True:
        try:
            lvl = int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True).stdout.strip() or 100)
        except (OSError, ValueError):
            lvl = 100
        free = shutil.disk_usage("/").free / 1e9
        if lvl >= min_level and free >= min_free_gb:
            return
        if time.time() - said > 300:
            log(f"  quest hud: waiting for the machine (memory level {lvl} < {min_level} or {free:.1f} GB free on / < {min_free_gb:.0f})")
            said = time.time()
        time.sleep(20)


def _lock_held_by_ancestor(lock_py: Path) -> bool:
    try:
        holder = (lock_py.parent / ".gpu.lock").read_text(encoding="utf-8")
        m = re.search(r"pid (\d+)", holder)
        if not m:
            return False
        want, pid = int(m.group(1)), os.getpid()
        for _ in range(6):
            pid = int(subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True).stdout.strip() or 0)
            if pid <= 1:
                return False
            if pid == want:
                return True
    except (OSError, ValueError):
        pass
    return False


def _machine_lock(name: str):
    """~/pharos3d/gpulock.py's machine-wide lock (one Chromium render at a time), unless a parent already holds it."""
    cand = Path(os.environ.get("FRONTIER_GPU_LOCK") or (Path.home() / "pharos3d" / "gpulock.py"))
    if os.environ.get("FRONTIER_GPU_LOCK_HELD") == "1" or not cand.is_file() or _lock_held_by_ancestor(cand):
        return contextlib.nullcontext()
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("gpulock", str(cand))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.gpu_lock(name)
    except Exception:                                                   # noqa: BLE001 - a broken lock is no reason to stop
        return contextlib.nullcontext()


def _light(light) -> bool:
    # the HUD is 2D canvas in a --disable-gpu Chromium: by default it never queues on the 3D GPU lock (memory-gated
    # instead); QUEST_HUD_LIGHT=0 sends it through the lock
    return (os.environ.get("QUEST_HUD_LIGHT", "1") != "0") if light is None else bool(light)


@contextlib.contextmanager
def _browser(log=print, name: str = "quest hud", light: bool = False):
    """One headless Chromium (software 2D, --disable-gpu). It starts through the machine's GPU lock
    (~/pharos3d/gpulock.py) unless `light` — a small CPU job that skips the lock but waits for memory level >= 45
    instead of 40; both wait for >= 20 GB free on / and pass Frontier's browser doorway (motion._PW_START)."""
    from playwright.sync_api import sync_playwright
    lvl = 45 if light else 40
    _wait_machine(log, lvl)
    try:
        sys.path.insert(0, str(HERE))
        import motion
        gate = getattr(motion, "_PW_START", None) or contextlib.nullcontext()
    except Exception:                                                   # noqa: BLE001
        gate = contextlib.nullcontext()
    with (contextlib.nullcontext() if light else _machine_lock(name)):
        _wait_machine(log, lvl)
        with sync_playwright() as pw:
            with gate:
                browser = pw.chromium.launch(args=["--disable-gpu"])
            try:
                yield browser
            finally:
                browser.close()


def _load(page, game: dict, w: int, h: int, log=print) -> None:
    """(Re)load the page: a w×h canvas, the HUD script as it is on disk now, the fonts (from bytes) and the game."""
    page.set_viewport_size({"width": w, "height": h})
    page.set_content(PAGE % {"w": w, "h": h, "js": JS.read_text(encoding="utf-8")})
    fonts = [{"family": fam, "b64": base64.b64encode((FONTS / f).read_bytes()).decode("ascii"), "desc": d}
             for fam, f, d in FONT_FACES]
    ok = page.evaluate("""async (fonts) => {
        for (const f of fonts) {
          const bin = Uint8Array.from(atob(f.b64), c => c.charCodeAt(0));
          const ff = new FontFace(f.family, bin.buffer, f.desc); await ff.load(); document.fonts.add(ff);
        }
        await document.fonts.ready;
        return ['700 40px QCinzel', '800 16px QMont', '900 60px QMont', '400 18px QMont'].map(s => document.fonts.check(s));
    }""", fonts)
    if not all(ok):
        log(f"  quest hud: a font did not load ({ok}) — text falls back")
    page.evaluate("g => { window.GAME = g; window.CV = document.getElementById('c'); window.CX = window.CV.getContext('2d'); }", game)


@contextlib.contextmanager
def _hud_page(game: dict, w: int, h: int, log=print, name: str = "quest hud", light: bool = False):
    """One Chromium with one page that has the HUD script, the fonts and the game."""
    with _browser(log, name, light) as browser:
        page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        _load(page, game, w, h, log)
        yield page


_GRAB = """async ([ts, w, h]) => {
  const out = [];
  for (const t of ts) {
    QuestHUD.drawHUD(CX, GAME, t, w, h);
    const blob = await new Promise(r => CV.toBlob(r, 'image/png'));
    const buf = new Uint8Array(await blob.arrayBuffer());
    let s = ''; const CH = 0x8000;
    for (let i = 0; i < buf.length; i += CH) s += String.fromCharCode.apply(null, buf.subarray(i, i + CH));
    out.push(btoa(s));
  }
  return out;
}"""


# ── the overlay frames ────────────────────────────────────────────────────────────────────────────────────────
def _draw_frames(page, dur: float, out_dir: Path, w: int, h: int, fps: int, log=print, t_start: float = 0.0) -> Path:
    """On a loaded page: every frame's signature in one call, then only the changed frames drawn → PNGs + hud.ffconcat.
    t_start shifts the window (frame 0 = second t_start of the game) — for short checks of a long timeline."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("q_*.png"):
        old.unlink()
    n = max(1, int(math.ceil(float(dur) * fps - 1e-6)))
    t0 = time.time()
    sig = page.evaluate("([fps, n, w, h, t0]) => { const o = new Array(n); for (let i = 0; i < n; i++) o[i] = QuestHUD.hudSig(GAME, t0 + i / fps, w, h); "
                        "const k = []; for (let i = 0; i < n; i++) if (i === 0 || o[i] !== o[i - 1]) k.push(i); return k; }",
                        [fps, n, w, h, t_start])
    keys = list(sig)
    t1 = time.time()
    log(f"  quest hud: {n} frames, {len(keys)} to draw ({n - len(keys)} repeats) — signatures in {t1 - t0:.1f}s")
    batch = 6
    for b in range(0, len(keys), batch):
        idx = keys[b:b + batch]
        pngs = page.evaluate(_GRAB, [[t_start + i / fps for i in idx], w, h])
        for i, s_ in zip(idx, pngs):
            (out_dir / f"q_{i:06d}.png").write_bytes(base64.b64decode(s_))
        if b and b % (batch * 100) == 0:
            el = time.time() - t1
            log(f"  quest hud: {b}/{len(keys)} frames drawn ({el:.0f}s, ~{el / b * (len(keys) - b):.0f}s left)")
    t2 = time.time()
    # the list: each drawn frame lasts until the next one; the last file is repeated (the concat demuxer's rule);
    # "option framerate" gives each PNG a 1/fps time base, so the demuxer's timestamps are exact (else 1/25 s steps)
    lines = ["ffconcat version 1.0"]
    for j, i in enumerate(keys):
        nxt = keys[j + 1] if j + 1 < len(keys) else n
        lines += [f"file 'q_{i:06d}.png'", f"option framerate {fps}", f"duration {(nxt - i) / fps:.6f}"]
    lines += [f"file 'q_{keys[-1]:06d}.png'", f"option framerate {fps}"]
    concat = out_dir / "hud.ffconcat"
    concat.write_text("\n".join(lines) + "\n", encoding="utf-8")
    stats = {"frames": n, "drawn": len(keys), "skipped": n - len(keys), "sig_s": round(t1 - t0, 2), "draw_s": round(t2 - t1, 1),
             "ms_per_drawn_frame": round(1000 * (t2 - t1) / max(1, len(keys)), 1),
             "sec_per_video_min": round((t2 - t0) / max(1e-6, dur / 60.0), 1), "w": w, "h": h, "fps": fps, "dur": dur}
    (out_dir / "hud_stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    log(f"  quest hud: {len(keys)} frames drawn in {t2 - t1:.1f}s ({stats['ms_per_drawn_frame']} ms each; "
        f"{stats['sec_per_video_min']}s per video minute)")
    return concat


def render_overlay(game: dict, dur: float, out_dir: Path, w: int = 1920, h: int = 1080, fps: int = 30, log=print,
                   light=None) -> Path:
    """The HUD of `game` for `dur` seconds as transparent PNGs in out_dir + out_dir/hud.ffconcat (returned). Only frames
    whose hudSig differs from the previous frame's are drawn; the list holds each one until the next. light: see
    _browser (None = the QUEST_HUD_LIGHT=1 environment switch; default: through the GPU lock)."""
    with _hud_page(game, w, h, log, light=_light(light)) as page:
        return _draw_frames(page, dur, Path(out_dir), w, h, fps, log)


def _probe(path: Path, what: str = "format=duration") -> str:
    return subprocess.run(["ffprobe", "-v", "error", "-show_entries", what, "-of", "default=nw=1:nk=1", str(path)],
                          capture_output=True, text=True, timeout=120).stdout.strip()


def _dur(path: Path) -> float:
    try:
        return float(_probe(path).splitlines()[0])
    except (ValueError, IndexError):
        return 0.0


def overlay(video: Path, concat: Path, out: Path, log=print) -> bool:
    """The HUD list over `video` into `out`: one libx264 encode (crf 18, yuv420p, bt709 tags), audio copied, and the
    output's length checked against the input's (ffmpeg exits 0 on a truncated file). False when anything is off."""
    video, concat, out = Path(video), Path(concat), Path(out)
    dur = _dur(video)
    if dur <= 0:
        log(f"  quest hud: cannot read the length of {video.name}")
        return False
    try:
        vw, vh = [int(x) for x in _probe(video, "stream=width,height").split()[:2]]
    except ValueError:
        vw, vh = 1920, 1080
    # the PNGs are straight-alpha RGBA: converted to YUV with the video's own BT.709 matrix (not swscale's 601
    # default) and overlaid at 4:4:4, so the gold and the thin text keep their colour and edges
    graph = (f"[0:v]format=yuv444p[m];"
             f"[1:v]format=rgba,scale={vw}:{vh}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuva444p[o];"
             f"[m][o]overlay=0:0:format=yuv444:eof_action=repeat:shortest=0[v0];"
             f"[v0]format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv[v]")
    tmp = out.with_name(out.stem + ".part" + out.suffix)
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(video), "-f", "concat", "-safe", "0", "-i", str(concat),
           "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-c:a", "copy", "-t", f"{dur:.3f}", "-movflags", "+faststart", str(tmp)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=max(900, int(dur * 12)))
        got = _dur(tmp)
        if abs(got - dur) > 0.25:
            raise RuntimeError(f"came out {got:.2f}s, expected {dur:.2f}s")
        os.replace(tmp, out)
    except Exception as e:                                              # noqa: BLE001
        tmp.unlink(missing_ok=True)
        err = getattr(e, "stderr", b"") or b""
        log(f"  quest hud: overlay failed — {str(e)[:160]} {err[-300:].decode('utf-8', 'replace') if err else ''}")
        return False
    log(f"  quest hud: HUD over {video.name} → {out.name} ({dur:.2f}s)")
    return True


# ── sound ─────────────────────────────────────────────────────────────────────────────────────────────────────
SR = 48000
SOUND_NAMES = ("levelup", "final", "land", "title", "whoosh_in", "whoosh_out", "item_pop", "coin_tick", "stat_tick",
               "quest_done", "toast", "unlock", "boss", "achievement", "banner", "danger")
# where each sound's key moment sits (s from its start) — cues start the file that much before the event
SOUND_KEY = {"whoosh_in": 0.29, "whoosh_out": 0.26, "toast": 0.22, "title": 0.18}


def _np():
    import numpy as np
    return np


def _bell(t, f, amp=1.0, decay=3.0, partials=((1.0, 1.0, 1.0), (2.0, 0.45, 1.6), (2.76, 0.32, 2.3), (4.07, 0.18, 3.0), (5.4, 0.1, 4.0))):
    np = _np()
    x = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t * decay * d) for r, a, d in partials)
    att = np.clip(t / 0.003, 0, 1)
    return amp * x * att


def _brass(t, f, dur, attack=0.06, release=0.25, bright=1.0):
    """A soft synth-brass note: additive saw with a vibrato, its upper partials swelling in with the attack."""
    np = _np()
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.2 * t) * np.clip((t - 0.15) / 0.2, 0, 1)
    ph = 2 * np.pi * np.cumsum(f * vib) / SR
    env = np.clip(t / attack, 0, 1) * np.clip((dur - t) / release, 0, 1)
    x = np.zeros_like(t)
    for k in range(1, 16):
        open_ = np.clip(t / (attack * (1 + k * 0.25)), 0, 1) ** 1.5
        x += np.sin(k * ph) / (k ** (1.25 / max(0.4, bright))) * (open_ if k > 2 else 1)
    return x * env


def _norm(x, peak=0.89):
    np = _np()
    m = float(np.abs(x).max()) or 1.0
    return (x / m * peak).astype(np.float32)


def _write(path: Path, x) -> None:
    np = _np()
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def _levels(x) -> str:
    np = _np()
    m = np.asarray(x, np.float64).mean(axis=1) if x.ndim == 2 else np.asarray(x, np.float64)
    wlen = int(0.05 * SR)
    nb = max(1, len(m) // wlen)
    rms = np.sqrt(np.mean(m[: nb * wlen].reshape(nb, wlen) ** 2, axis=1)).max() if len(m) >= wlen else np.sqrt(np.mean(m ** 2))
    return f"{len(m) / SR:5.2f} s  peak {20 * math.log10(float(np.abs(x).max()) + 1e-12):6.1f} dBFS  rms(50 ms) {20 * math.log10(float(rms) + 1e-12):6.1f} dBFS"


def _make_sounds() -> dict:
    """{name: stereo float32} — every HUD sound, synthesised (sfx.py's voices + numpy): no file to license."""
    np = _np()
    sys.path.insert(0, str(HERE))
    import sfx                                                         # Frontier's synthesisers (SR = 48000)

    def T(d):
        return np.arange(int(d * SR)) / SR

    def pad(x, n):
        return np.concatenate([x, np.zeros(max(0, n - len(x)))])[:n] if x.ndim == 1 else np.concatenate([x, np.zeros((max(0, n - len(x)), 2))])[:n]

    def mono(st):
        return np.asarray(st, np.float64).mean(axis=1)

    def st(x, width=0.35, seed=0):
        return sfx._stereo(np.asarray(x, np.float64), None, width, seed)

    def shimmer(d, lo=6000, hi=9500, decay=3.0, seed=1):
        t = T(d)
        return sfx._band_noise(len(t), [lo, hi, lo * 1.1], [2000, 2600, 2200], seed) * np.exp(-t * decay) * np.clip(t / 0.02, 0, 1)

    out = {}
    # level up: a quick rising bell arpeggio over a soft low body and a sparkle tail
    d = 2.0; t = T(d); x = np.zeros(len(t))
    for k, f in enumerate((1046.5, 1318.5, 1568.0, 2093.0)):
        i0 = int(k * 0.075 * SR)
        x[i0:] += _bell(t[: len(t) - i0], f, 0.9 - 0.1 * k, 2.6)
    x += 0.5 * np.sin(2 * np.pi * np.cumsum(220 * np.exp(-t * 3) + 90) / SR) * np.exp(-t * 7) * np.clip(t / 0.01, 0, 1)
    x += 0.25 * shimmer(d, decay=2.2, seed=11)
    out["levelup"] = st(sfx._space(x, 1.2, 0.35, 5)[: len(t)], 0.55, 5)
    # final level: a swelling brass chord with a hit under it and the sparkle on top
    d = 3.2; t = T(d)
    x = sum(_brass(t, f, d, attack=0.35, release=1.2, bright=0.8) * a for f, a in ((130.8, 0.9), (196.0, 0.7), (261.6, 0.6), (329.6, 0.45), (392.0, 0.35)))
    hit = mono(sfx.hit(dur=2.6, seed=31, deep=1.1)[0])
    x = x / (np.abs(x).max() + 1e-9) * 0.7 + 0.6 * pad(hit, len(t)) + 0.3 * shimmer(d, decay=1.4, seed=12)
    for k, f in enumerate((1568.0, 2093.0, 2637.0)):
        i0 = int((0.25 + k * 0.08) * SR)
        x[i0:] += 0.35 * _bell(t[: len(t) - i0], f, 1.0, 2.2)
    out["final"] = st(sfx._space(x, 1.6, 0.35, 6)[: len(t)], 0.6, 6)
    # the number landing in the badge: a soft thump and a glassy ping
    d = 0.8; t = T(d)
    x = np.sin(2 * np.pi * np.cumsum(70 + 90 * np.exp(-t * 28)) / SR) * np.exp(-t * 16) * 0.9
    x += _bell(t, 3135.9, 0.45, 5.0)
    out["land"] = st(sfx._space(x, 0.5, 0.2, 7)[: len(t)], 0.3, 7)
    # the rank title: an airy shimmer swish into a soft bell
    d = 1.1; t = T(d); k = np.clip(t / 0.18, 0, 1)
    sw = sfx._band_noise(len(t), [3000, 7000, 9000, 6000], [1500, 2500, 2500, 2000], 21) * np.where(t < 0.18, k ** 2, np.exp(-(t - 0.18) * 9))
    x = 0.7 * sw
    i0 = int(0.17 * SR)
    x[i0:] += 0.6 * _bell(t[: len(t) - i0], 1760.0, 1.0, 3.5)
    out["title"] = st(sfx._space(x, 0.8, 0.3, 8)[: len(t)], 0.5, 8)
    # card whooshes (sfx.whoosh peaks at 64 % of its length)
    out["whoosh_in"] = sfx.whoosh(dur=0.45, seed=41, up=True)[0]
    out["whoosh_out"] = sfx.whoosh(dur=0.4, seed=42, up=False)[0]
    # an item popping into the hotbar: sfx.pop + a little sparkle
    d = 0.5; t = T(d)
    x = pad(mono(sfx.pop(seed=43)[0]), len(t)) + 0.35 * _bell(t, 2637.0, 1.0, 7.0) + 0.12 * shimmer(d, decay=8, seed=13)
    out["item_pop"] = st(x, 0.2, 9)
    # counter ticks: a tiny bright metallic tick
    d = 0.09; t = T(d)
    x = (np.sin(2 * np.pi * 3300 * t) + 0.6 * np.sin(2 * np.pi * 4950 * t)) * np.exp(-t * 70) + sfx._band_noise(len(t), [7000], [3000], 44) * np.exp(-t * 400) * 0.4
    out["coin_tick"] = st(sfx._edges(x, 0.2, 10), 0.1, 10)
    # a stat segment filling: a soft upward blip
    d = 0.11; t = T(d)
    x = np.sin(2 * np.pi * np.cumsum(780 + 600 * t / d) / SR) * np.exp(-t * 30) * np.clip(t / 0.004, 0, 1)
    out["stat_tick"] = st(sfx._edges(x, 0.3, 15), 0.1, 11)
    # quest complete: two bell notes up a fifth with a sparkle
    d = 1.3; t = T(d); x = np.zeros(len(t))
    x += _bell(t, 1318.5, 0.8, 3.0)
    i0 = int(0.1 * SR); x[i0:] += _bell(t[: len(t) - i0], 1975.5, 1.0, 2.6)
    x += 0.18 * shimmer(d, decay=3, seed=14)
    out["quest_done"] = st(sfx._space(x, 0.9, 0.3, 12)[: len(t)], 0.45, 12)
    # toast: a short swoosh that lands on a chime
    d = 1.0; t = T(d)
    x = pad(mono(sfx.whoosh(dur=0.34, seed=45, up=True)[0]), len(t)) * 0.8
    i0 = int(0.22 * SR); x[i0:] += 0.5 * _bell(t[: len(t) - i0], 1760.0, 1.0, 4.0) + 0.3 * _bell(t[: len(t) - i0], 2637.0, 1.0, 5.0)
    out["toast"] = st(sfx._space(x, 0.6, 0.25, 13)[: len(t)], 0.4, 13)
    # unlock: a metal latch clank, a click, then a reward chime
    d = 1.4; t = T(d)
    clank = sum(a * np.sin(2 * np.pi * 620 * r * t) * np.exp(-t * dd) for r, a, dd in ((1.0, 1.0, 22), (2.31, 0.6, 30), (3.93, 0.4, 40), (5.1, 0.25, 55)))
    x = 0.7 * clank + sfx._band_noise(len(t), [3500, 2200], [2000, 1500], 46) * np.exp(-t * 60) * 0.6
    x += 0.6 * np.sin(2 * np.pi * np.cumsum(60 + 80 * np.exp(-t * 30)) / SR) * np.exp(-t * 18)
    i1 = int(0.13 * SR); tt = t[: len(t) - i1]
    x[i1:] += 0.5 * sfx._band_noise(len(tt), [5000], [2500], 47) * np.exp(-tt * 300) + 0.4 * np.sin(2 * np.pi * 2400 * tt) * np.exp(-tt * 120)
    i2 = int(0.3 * SR); tt = t[: len(t) - i2]
    x[i2:] += 0.55 * _bell(tt, 1568.0, 1.0, 2.8) + 0.4 * _bell(tt, 2349.3, 1.0, 3.2)
    out["unlock"] = st(sfx._space(x, 0.9, 0.3, 14)[: len(t)], 0.4, 14)
    # boss: a deep thump and a low horn
    d = 2.8; t = T(d)
    horn = _brass(t, 98.0, 2.4, attack=0.12, release=0.9, bright=0.7) + 0.7 * _brass(t, 146.8, 2.4, attack=0.14, release=0.9, bright=0.7)
    horn = horn / (np.abs(horn).max() + 1e-9)
    thump = pad(mono(sfx.hit(dur=2.6, seed=48, deep=1.3)[0]), len(t))
    out["boss"] = st(sfx._space(0.8 * thump + 0.55 * horn, 1.4, 0.3, 15)[: len(t)], 0.5, 15)
    # achievement: three quick brass notes up to a held chord, a sparkle on top
    d = 2.2; t = T(d); x = np.zeros(len(t))
    for k, f in enumerate((392.0, 523.3, 659.3)):
        i0 = int(k * 0.11 * SR)
        x[i0:] += _brass(t[: len(t) - i0], f, 0.16 if k < 2 else 1.4, attack=0.02, release=0.08 if k < 2 else 0.6, bright=1.2) * (0.6 if k < 2 else 0.75)
    i0 = int(0.22 * SR)
    for f, a in ((523.3, 0.4), (784.0, 0.35)):
        x[i0:] += a * _brass(t[: len(t) - i0], f, 1.4, attack=0.05, release=0.6, bright=1.1)
    x = x / (np.abs(x).max() + 1e-9) + 0.25 * shimmer(d, decay=1.8, seed=15)
    x[i0:] += 0.3 * _bell(t[: len(t) - i0], 2093.0, 1.0, 2.5)
    out["achievement"] = st(sfx._space(x, 1.2, 0.3, 16)[: len(t)], 0.55, 16)
    # banner (new area): a low swell into a soft gong-like bell
    d = 2.6; t = T(d)
    sw = sfx._band_noise(len(t), [200, 500, 900, 400], [120, 300, 500, 200], 49) * np.where(t < 0.5, (t / 0.5) ** 2, np.exp(-(t - 0.5) * 3)) * 0.6
    x = sw + 0.7 * _bell(np.clip(t - 0.45, 0, None), 392.0, 1.0, 0.9, ((1.0, 1.0, 1.0), (2.76, 0.5, 1.5), (5.4, 0.25, 2.5), (8.9, 0.1, 3.5))) * (t >= 0.45)
    out["banner"] = st(sfx._space(x, 1.6, 0.4, 17)[: len(t)], 0.6, 17)
    # danger: two short alarm beeps
    d = 0.6; t = T(d); x = np.zeros(len(t))
    for t0 in (0.0, 0.2):
        i0 = int(t0 * SR); n = int(0.13 * SR); tt = t[:n]
        beep = np.sign(np.sin(2 * np.pi * 880 * tt)) * 0.5 + np.sin(2 * np.pi * 880 * tt) * 0.5
        x[i0:i0 + n] += beep * np.clip(tt / 0.005, 0, 1) * np.clip((0.13 - tt) / 0.02, 0, 1)
    x = np.convolve(x, np.ones(6) / 6, mode="same")
    out["danger"] = st(sfx._space(x, 0.5, 0.2, 18)[: len(t)], 0.3, 18)
    return {k: _norm(np.asarray(v, np.float64)) for k, v in out.items()}


def sounds(force: bool = False, log=print) -> dict:
    """{name: Path} — the HUD's SFX in assets/sfx/quest/ (made once; force=True remakes them). Prints peak / RMS."""
    SFX_OUT.mkdir(parents=True, exist_ok=True)
    paths = {n: SFX_OUT / f"{n}.wav" for n in SOUND_NAMES}
    if force or not all(p.is_file() for p in paths.values()):
        made = _make_sounds()
        for n, x in made.items():
            _write(paths[n], x)
            log(f"  {n:<12} {_levels(x)}")
        (SFX_OUT / "README.txt").write_text(
            "QUEST HUD sound effects — synthesised by quest_hud.py (sfx.py voices + numpy); no recordings, nothing to license.\n"
            "Remake: /usr/bin/python3 quest_hud.py sounds\n", encoding="utf-8")
    return paths


# ── cues for the mix ──────────────────────────────────────────────────────────────────────────────────────────
LV = {"pop": 0.22, "flyA": 1.3, "land": 1.62, "titleIn": 1.35, "titleHold": 1.75, "titleFly": 0.42}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def cues(game: dict) -> list:
    """[[t, "file:sfx/quest/<name>.wav", gain dB, "quest"], …] for every HUD event — the rows sfx.mix reads from
    job/motion/overlay_cues.json (gain is added to the look's sfx_db, −19 by default). Mirrors quest_hud.js's timing."""
    rows = []

    def add(t, name, db):
        t = round(float(t) - SOUND_KEY.get(name, 0.0), 3)
        if t >= 0 or name in ("levelup", "final", "banner", "boss"):
            rows.append([max(0.0, t), f"file:sfx/quest/{name}.wav", float(db), "quest"])

    dur = float(game.get("dur") or 0) or 1e9
    ev = sorted([e for e in (game.get("events") or []) if isinstance(e, dict) and _num(e.get("t")) is not None], key=lambda e: float(e["t"]))
    bosses = [e for e in ev if e.get("type") == "boss"]
    levels = sorted([dict(L) for L in (game.get("levels") or [])], key=lambda L: float(L.get("t") or 0))
    stats = [s.get("id") for s in (game.get("stats") or [])]
    # levels: card, flight, landing, title, title flight, stat segments
    cur = {s: 0 for s in stats}
    changes = []
    for i, L in enumerate(levels):
        T = float(L.get("t") or 0)
        nxt = float(levels[i + 1]["t"]) if i + 1 < len(levels) else 1e9
        final = bool(L.get("final")) or str(L.get("n")).upper() == "FINAL"
        if final:
            add(T, "final", -10)
            land = T + 2.4 if _num(L.get("n")) is not None else None
        else:
            add(T, "levelup", -10)
            add(T + LV["flyA"] + 0.16, "whoosh_out", -17)
            land = T + LV["land"]
            add(land, "land", -14)
        boss_near = final and any(T - 0.5 <= float(b["t"]) <= T + 6 for b in bosses)
        if L.get("rank") and not boss_near:
            ti = T + (2.35 if final else LV["titleIn"])
            tf = max(ti + 0.8, min(ti + 0.32 + LV["titleHold"], nxt - 0.55))
            add(ti + 0.18, "title", -15)
            add(tf + 0.2, "whoosh_out", -18)
        if L.get("stats"):
            changes.append(((land if land is not None else T + 0.6) + 0.12, L["stats"]))
    for e in ev:
        if e.get("type") == "stats":
            changes.append((float(e["t"]), e.get("values") or e.get("stats") or {}))
    changes.sort(key=lambda c: c[0])
    sts = game.get("stats") or []
    danger = next((x.get("id") for x in sts if x.get("danger")), None) or next(
        (x.get("id") for x in sts if re.search(r"danger|risk|nebezp|gefahr|niebezp|zagro|riziko|hazard",
                                               f"{x.get('id', '')} {x.get('label', '')}", re.I)), None) or next(
        (x.get("id") for x in sts if str(x.get("color", "")).lower().lstrip("#") == "e0383a"), None) or (
        sts[1].get("id") if len(sts) > 1 else (sts[0].get("id") if sts else None))
    ticks = []
    for c, vals in changes:
        for sid in stats:
            if vals.get(sid) is None:
                continue
            v = max(0, min(10, int(round(float(vals[sid])))))
            for k in range(cur[sid], v):
                ticks.append(c + (k - cur[sid]) * 0.085)
            if sid == danger and v >= 10 > cur[sid]:                    # the danger stat hits max: its row flashes
                add(c + (v - cur[sid]) * 0.085, "danger", -16)
            cur[sid] = v
    last = -1.0
    for tt in sorted(ticks):                                           # several stats rising at once: one tick per slot
        if tt - last >= 0.07:
            add(tt, "stat_tick", -18)
            last = tt
    # events
    done = {}
    for e in ev:
        if e.get("type") == "quest_done" and e.get("id") is not None:
            done.setdefault(e["id"], float(e["t"]))
    for e in ev:
        typ, t = e.get("type"), float(e["t"])
        if typ == "hide":
            add(float(e.get("t_end", t + 1)), "whoosh_in", -17)
        elif typ == "item":
            add(t, "item_pop", -13)
        elif typ == "toast":
            add(t, "toast", -13)
            if e.get("slot") is not False:
                add(t + 0.3, "item_pop", -16)
        elif typ == "quest":
            add(t + 0.3, "whoosh_in", -16)
            d = done.get(e.get("id"))
            t_end = float(e["t_end"]) if e.get("t_end") is not None else (d if d is not None else t + 6)
            prog_end = min(t_end, d) if d is not None else t_end
            cnt = e.get("count")
            if isinstance(cnt, (int, float)):
                cnt = [0, cnt]
            if isinstance(cnt, list) and len(cnt) == 2:
                a, b = float(cnt[0]), float(cnt[1])
                t0 = t + 0.35
                span = max(0.1, prog_end - t0)
                n = int(b - a)
                if n > 0:
                    step = max(span / n, 1 / 10.0)                    # at most 10 ticks a second
                    k = 1
                    while t0 + k * step <= prog_end + 1e-6 and k <= 200:
                        add(t0 + k * step, "coin_tick", -18)
                        k += 1
            tout = d + 1.35 if d is not None else t_end
            if d is not None:
                add(d, "quest_done", -12)
            add(tout + 0.12, "whoosh_out", -18)
        elif typ == "unlock":
            add(t, "whoosh_in", -17)
            add(t + (0.32 if e.get("locked") else 0.7), "unlock", -12)
        elif typ == "boss":
            add(t, "boss", -10)
            c = e.get("counter") or None
            if c:
                t0, t1 = t + 0.6, float(c.get("t_end", t + 2.5))
                k, step = 1, 1 / 12.0
                while t0 + k * step <= t1 and k <= 120:
                    add(t0 + k * step, "coin_tick", -18)
                    k += 1
        elif typ == "achievement":
            add(t, "achievement", -11)
        elif typ == "banner":
            add(t, "banner", -13)
        elif typ == "danger":
            add(t, "danger", -16)
    rows = [r for r in rows if r[0] < dur]
    rows.sort(key=lambda r: r[0])
    return rows


# ── demo / checking ───────────────────────────────────────────────────────────────────────────────────────────
def _mix_demo_audio(game: dict, dur: float, out: Path, sfx_db: float = -19.0, log=print) -> Path:
    """The cue sounds alone on a stereo WAV, at the mixer's own gains (sfx_db + row gain), the whole track then
    lifted so its peak is −3 dBFS (the demo has no narration to sit under)."""
    np = _np()
    paths = sounds(log=log)
    buf = np.zeros((int(math.ceil(dur * SR)) + SR, 2))
    cache = {}
    for t, name, g, _ in cues(game):
        n = Path(name[5:]).stem
        if n not in cache:
            with wave.open(str(paths[n]), "rb") as w:
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).astype(np.float64) / 32767
            cache[n] = x / (np.abs(x).max() + 1e-9)
        x = cache[n] * 10 ** ((sfx_db + g) / 20)
        i0 = int(round(t * SR))
        seg_ = buf[i0:i0 + len(x)]
        seg_ += x[: len(seg_)]
    buf = buf[: int(round(dur * SR))]
    buf *= 10 ** (-3 / 20) / (np.abs(buf).max() + 1e-9)
    _write(out, buf.astype(np.float32))
    log(f"  demo audio: {len(cues(game))} cues → {out.name}")
    return out


def _sheets(video: Path, folder: Path, log=print, t_start: float = 0.0, dur: float = 1e9) -> list:
    """A 1 fps sheet of the whole demo and 10 fps strips of the reference's key moments (game seconds)."""
    out = []
    jobs = [("sheet_1fps.jpg", None, None, "fps=1,scale=480:-1,tile=8x8")]
    for a, b in ((0.0, 2.5), (9.9, 12.3), (28.0, 30.0), (45.0, 47.5), (47.0, 50.0)):
        if a < t_start - 1e-6 or b > t_start + dur + 1e-6:
            continue
        n = int(round((b - a) * 10))
        cols = 6 if n > 25 else 5
        rows = int(math.ceil(n / cols))
        jobs.append((f"strip_{a:05.1f}-{b:05.1f}.jpg", a, b, f"fps=10,scale=384:-1,tile={cols}x{rows}"))
    for name, a, b, vf in jobs:
        cmd = ["ffmpeg", "-v", "error", "-y"]
        if a is not None:
            cmd += ["-ss", f"{a - t_start:.2f}", "-t", f"{b - a:.2f}"]
        cmd += ["-i", str(video), "-vf", vf, "-frames:v", "1", "-q:v", "3", str(folder / name)]
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
        out.append(folder / name)
    log("  sheets: " + ", ".join(p.name for p in out))
    return out


def _demo_game(game: dict = None) -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8")) if game is None else game


def _demo_on(page, dur: float = None, t_start: float = 0.0, log=print, game: dict = None) -> Path:
    """The demo on an open page: the example timeline (seconds t_start … t_start+dur) over the looping 3D still, with
    its cue sounds mixed in → DEMO_DIR/demo.mp4 + contact sheets. The PNG folder is deleted after the encode."""
    game = _demo_game(game)
    full = float(game.get("dur") or 56.4)
    dur = min(full - t_start, float(dur)) if dur else full - t_start
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    frames = DEMO_DIR / "frames"
    t0 = time.time()
    sounds(log=log)
    g2 = json.loads(json.dumps(game))
    audio = _mix_demo_audio(g2, t_start + dur, DEMO_DIR / "demo_sfx.wav", log=log)
    bg = DEMO_DIR / "bg.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "30", "-i", str(DEMO_BG),
                    "-ss", f"{t_start:.3f}", "-i", str(audio),
                    "-t", f"{dur:.3f}", "-vf", "scale=1920:1080:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "18", "-r", "30",
                    "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", str(bg)], check=True, capture_output=True, timeout=900)
    _load(page, game, 1920, 1080, log)
    concat = _draw_frames(page, dur, frames, 1920, 1080, 30, log, t_start=t_start)
    stats = json.loads((frames / "hud_stats.json").read_text(encoding="utf-8"))
    out = DEMO_DIR / "demo.mp4"
    t1 = time.time()
    ok = overlay(bg, concat, out, log=log)
    stats["overlay_encode_s"] = round(time.time() - t1, 1)
    stats["t_start"] = t_start
    shutil.rmtree(frames, ignore_errors=True)
    (DEMO_DIR / "demo_stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    if ok:
        _sheets(out, DEMO_DIR, log, t_start=t_start, dur=dur)
    log(f"demo {'done' if ok else 'FAILED'} in {time.time() - t0:.0f}s → {out}  {stats}")
    if not ok:
        raise RuntimeError("overlay failed")
    return out


def demo(log=print, dur: float = None, t_start: float = 0.0) -> Path:
    with _browser(log, "quest hud demo") as browser:
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        return _demo_on(page, dur, t_start, log)


def _stills_on(page, times: list, cz: bool = False, log=print, extra: list = None, tag: str = "") -> list:
    """HUD frames at the given seconds over the demo still (PIL composite) → DEMO_DIR/stills/*.jpg."""
    from PIL import Image
    game = _demo_game()
    if cz:
        game = _czech(game)
    if extra:
        game["events"] = list(game["events"]) + list(extra)
    _load(page, game, 1920, 1080, log)
    folder = DEMO_DIR / "stills"
    folder.mkdir(parents=True, exist_ok=True)
    bg = Image.open(DEMO_BG).convert("RGB").resize((1920, 1080), Image.LANCZOS)
    out = []
    pngs = page.evaluate(_GRAB, [[float(t) for t in times], 1920, 1080])
    for t, s_ in zip(times, pngs):
        p = folder / f"{tag}{'cz_' if cz else ''}t{float(t):06.2f}.png"
        p.write_bytes(base64.b64decode(s_))
        im = bg.copy()
        hud = Image.open(p).convert("RGBA")
        im.paste(hud, (0, 0), hud)
        j = p.with_suffix(".jpg")
        im.save(j, quality=92)
        p.unlink()
        out.append(j)
    log("  stills: " + ", ".join(p.name for p in out))
    return out


def stills(times: list, cz: bool = False, log=print) -> list:
    with _hud_page({}, 1920, 1080, log, "quest hud stills", light=True) as page:
        return _stills_on(page, times, cz, log)


def _icons_on(page, log=print) -> list:
    folder = DEMO_DIR / "stills"
    folder.mkdir(parents=True, exist_ok=True)
    _load(page, {}, 1920, 1300, log)
    s_ = page.evaluate("""async () => { const n = QuestHUD.iconSheet(CX, 1920);
        const blob = await new Promise(r => CV.toBlob(r, 'image/png')); const buf = new Uint8Array(await blob.arrayBuffer());
        let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000)); return btoa(s); }""")
    p = folder / "icons.png"
    p.write_bytes(base64.b64decode(s_))
    log(f"  icons → {p}")
    return [p]


def icons(log=print) -> Path:
    with _hud_page({}, 1920, 1300, log, "quest hud icons", light=True) as page:
        return _icons_on(page, log)[0]


def serve(folder: Path = None, max_min: float = 75, idle_min: float = 20, log=print, light: bool = False) -> None:
    """A checking session: ONE Chromium, taken through the GPU lock once, that runs the requests dropped into
    `folder` (req_*.json: {"kind": "stills", "times": [...], "cz": bool, "extra": [events], "tag": str} | {"kind":
    "icons"} | {"kind": "demo", "dur": s, "t_start": s} | {"kind": "quit"}) with the HUD script reloaded from disk
    each time, writing res_*.json. Ends on quit, after idle_min without a request, or after max_min."""
    import traceback
    folder = Path(folder or (DEMO_DIR / "requests"))
    folder.mkdir(parents=True, exist_ok=True)
    with _browser(log, "quest hud session", light=light) as browser:
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        start = last = time.time()
        (folder / "READY").write_text(time.strftime("%H:%M:%S"), encoding="utf-8")
        log(f"  quest hud session: ready ({folder})")
        try:
            while True:
                reqs = sorted(folder.glob("req_*.json"))
                if not reqs:
                    if time.time() - last > idle_min * 60 or time.time() - start > max_min * 60:
                        log("  quest hud session: time is up")
                        break
                    time.sleep(1.5)
                    continue
                r = reqs[0]
                try:
                    job = json.loads(r.read_text(encoding="utf-8"))
                except ValueError:
                    time.sleep(0.5)
                    continue
                r.unlink()
                res = folder / ("res_" + r.name[4:])
                kind = job.get("kind")
                log(f"  quest hud session: {r.name} {kind}")
                try:
                    if kind == "quit":
                        res.write_text('{"ok": true}', encoding="utf-8")
                        break
                    if kind == "stills":
                        out = _stills_on(page, job.get("times") or [7.5], bool(job.get("cz")), log, job.get("extra"), job.get("tag", ""))
                    elif kind == "icons":
                        out = _icons_on(page, log)
                    elif kind == "demo":
                        out = [_demo_on(page, job.get("dur"), float(job.get("t_start") or 0), log)]
                    else:
                        raise ValueError(f"unknown kind {kind}")
                    res.write_text(json.dumps({"ok": True, "out": [str(x) for x in out]}), encoding="utf-8")
                except Exception:                                       # noqa: BLE001 - report and keep serving
                    res.write_text(json.dumps({"ok": False, "err": traceback.format_exc()[-2000:]}), encoding="utf-8")
                last = time.time()
        finally:
            (folder / "READY").unlink(missing_ok=True)
            log("  quest hud session: closed")


def _czech(game: dict) -> dict:
    """The example with Czech UI words and names (a glyph check, not a translation)."""
    g = json.loads(json.dumps(game))
    g["lang"] = "cs"
    g["ui"] = {"level": "ÚROVEŇ", "xp": "ZK", "final": "POSLEDNÍ ÚROVEŇ", "new_item": "NOVÝ PŘEDMĚT", "unlocked": "ODEMČENO",
               "quest_done": "SPLNĚNO", "achievement": "ÚSPĚCH"}
    g["stats"][0]["label"] = "ŽOLD"
    g["stats"][1]["label"] = "NEBEZPEČÍ"
    g["stats"][2]["label"] = "PRESTIŽ"
    ranks = ["ŘÍMSKÝ VOJÁK", "LEGIONÁŘ", "OPTIO", "SETNÍK", "PRVNÍ KOPÍ", "LEGÁT"]
    for L, r in zip(g["levels"], ranks):
        L["rank"] = r
    for e in g["events"]:
        if e["type"] == "quest" and e["id"] == "march":
            e["text"] = "UJDI 20 ŘÍMSKÝCH MIL"
        if e["type"] == "quest" and e["id"] == "hours":
            e["text"] = "ZA 5 HODIN"
        if e["type"] == "toast":
            e["name"] = "VINNÁ HŮL"
        if e["type"] == "unlock":
            e["text"] = "VYŠŠÍ VRSTVA"
        if e["type"] == "boss":
            e["name"] = "LEGÁT"
            e["counter"]["unit"] = "VOJÁKŮ"
        if e["type"] == "achievement":
            e["text"] = "ROZENÝ SENÁTOR"
            e["sub"] = "Tam se nedopochoduješ — ať se snažíš sebevíc"
    g["events"].append({"t": 5.0, "type": "banner", "text": "Galie", "sub": "58 př. n. l.", "label": "NOVÁ OBLAST", "t_end": 9.0})
    g["events"].append({"t": 31.4, "type": "danger", "t_end": 34.0})
    return g


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "demo":
        a = [float(x) for x in sys.argv[2:4]]
        demo(dur=a[0] if a else None, t_start=a[1] if len(a) > 1 else 0.0)
    elif cmd == "serve":
        serve(log=lambda m: print(time.strftime("%H:%M:%S"), m, flush=True), light=_light(True if "--light" in sys.argv else None))
    elif cmd == "sounds":
        sounds(force=True)
    elif cmd == "stills":
        args = sys.argv[2:]
        cz = "--cz" in args
        stills([float(a) for a in args if a != "--cz"] or [1.2, 7.5, 10.4, 29.3, 44.2, 49.3, 52.5], cz=cz)
    elif cmd == "icons":
        icons()
    elif cmd == "cues":
        for r in cues(json.loads(EXAMPLE.read_text(encoding="utf-8"))):
            print(r)
    else:
        print(__doc__)
