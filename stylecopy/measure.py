"""Style copier, step 2 — measure the reference with tools only (no LLM).

measure(job) reads ref/ref.mp4, ref/audio.wav and ref/info.json (its analysis "windows") and writes:
  frames/f2/f_%05d.jpg    2 fps, 640 px wide, over the analysis windows — frame k is at t = (k-1)/2
  frames/f5/f_%05d.jpg    5 fps, 960 px wide, around the detected transitions and events — frame k is at t = (k-1)/5
                          (tools.sheet / tools.still make any other time on demand)
  sheets/ov_<a>_<b>.jpg   overview: one frame every ~4 s over the whole video, timestamped
  sheets/w<k>_shots_<n>.jpg   per analysis window: one frame per shot (start time, shot length)
  ref/cuts.txt            one transition time per line (s);  ref/words.json [{w, s, e}];  ref/transcript.txt
  measure.json            cuts (scene pass + novelty pass for dark / graphic videos), shots, cuts/min, events per 10 s
                          (local frame-difference onsets), words + wpm + pauses, loudness (LUFS), onsets -> sfx
                          candidates, music bed vs voice, a text-zone heatmap, the palette (k-means + accents) and a
                          shot-scale mix — plus "summary", a few lines of numbers for prompts.
One decode of each window feeds the cut/event detector and the 2 fps frames; faster-whisper runs beside it in its
own process (nice 10). A 10-min 1080p reference measures in ~2 min. Remote jobs (YouTube refused the download) get
measure_remote(): the watch log's numbers + a sheet of YouTube's thumbnail frames.

run.py calls measure(job) inside `with job.step("measure")`; progress is the step's own 0..1 (run.py maps it).
    python -m stylecopy.tools measure JOB [--force]
"""
from __future__ import annotations

import json
import math
import os
import re
try:
    import avcompat  # noqa: F401 - av.open without metadata_errors on a newer PyAV (faster-whisper)
except ImportError:
    pass
import shutil
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

from stylecopy.job import Job, Stopped, write_json  # noqa: E402
from stylecopy import ingest as _ing  # noqa: E402

VERSION = 1
GW, GH = 128, 72                 # the analysis greyscale (cuts, events)
F2_W, F5_W = 640, 960
SCENE_T = 0.20                   # scene score of a hard cut on the 128x72 grey (= ffmpeg 0.28 at full size: TERRA)
MIN_SHOT_S = 0.3                 # marks closer than this are one transition (glitch passages fake many)
F5_MAX = 1500                    # the most 5 fps frames pre-extracted (the rest on demand: tools.sheet)
OV_CELLS, OV_COLS = 40, 5        # an overview sheet: 5 x 8 cells
SHOT_CELLS, SHOT_COLS = 24, 4    # a window's shot sheet: 4 x 6 cells
WHISPER_MODEL = os.environ.get("STYLECOPY_WHISPER", "small")
JPG_VF = "out_color_matrix=bt601:out_range=full,format=yuvj420p"   # JPEG = BT.601 full range: hex stays true
# every fps filter runs with round=up: the default (near) keeps the LAST frame of each slot, so a "2 fps frame at t"
# was really t + 0.233 s (f5: + 0.067 s) — measured against frame-exact stills 10-13


def report(job: Job, frac: float, line: str = None) -> None:
    _ing.report(job, frac, line)


def mmss(t: float, dec: bool = False) -> str:
    t = max(0.0, float(t))
    s = f"{int(t // 60)}:{int(t % 60):02d}"
    return s + f".{int(round((t % 1) * 10)) % 10}" if dec else s


def info(job: Job) -> dict:
    try:
        return json.loads((job.dir / "ref" / "info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def f_path(job: Job, src: str, t: float) -> Path:
    """The pre-extracted frame of `src` (f2 | f5) nearest to t — it may not exist (see tools.ensure_frames)."""
    fps = 2 if src == "f2" else 5
    return job.dir / "frames" / src / f"f_{int(round(t * fps)) + 1:05d}.jpg"


def nice_kw() -> dict:
    return {"preexec_fn": lambda: os.nice(10)} if os.name != "nt" else {}


def ffmpeg(args: list, timeout: float = 600) -> bool:
    try:
        p = subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y"] + args, capture_output=True,
                           timeout=timeout, **nice_kw())
        return p.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def extract(video: Path, a: float, b: float, fps: int, width: int, out_dir: Path, threads: int = 2) -> int:
    """fps-grid JPEGs of [a, b) named on the absolute grid: f_<round(t*fps)+1>.jpg. Returns how many were written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    a = math.floor(a * fps + 1e-6) / fps
    n0 = int(round(a * fps)) + 1
    ok = ffmpeg(["-threads", str(threads), "-ss", f"{a:.3f}", "-i", str(video), "-t", f"{max(0.05, b - a):.3f}",
                 "-an", "-vf", f"fps={fps}:round=up,scale={width}:-2:{JPG_VF}", "-q:v", "3", "-start_number", str(n0),
                 str(out_dir / "f_%05d.jpg")], timeout=300)
    return int(ok) and sum(1 for k in range(n0, n0 + int(round((b - a) * fps)) + 1)
                           if (out_dir / f"f_{k:05d}.jpg").exists())


_FONTS = ("/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/Supplemental/Arial.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf")


def _font(size: int):
    from PIL import ImageFont
    for f in [str(FRONTIER / "assets" / "fonts" / "Inter-SemiBold.ttf")] + list(_FONTS):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_sheet(cells: list, out: Path, cols: int = 4, width: int = 480, label: str = "") -> Path:
    """cells = [(caption, image path)] -> a contact sheet, captions burned top-left in yellow on black (TERRA style).
    Missing images are skipped. Returns out (None when no cell could be read)."""
    from PIL import Image, ImageDraw
    ims = []
    for cap, p in cells:
        try:
            im = Image.open(p).convert("RGB")
        except (OSError, ValueError):
            continue
        im = im.resize((width, max(2, int(im.height * width / im.width))))
        if cap:
            d = ImageDraw.Draw(im)
            f = _font(max(13, width // 26))
            tw = int(d.textlength(cap, font=f)) + 10
            d.rectangle([0, 0, tw, f.size + 8], fill=(0, 0, 0))
            d.text((5, 3), cap, fill=(255, 230, 0), font=f)
        ims.append(im)
    if not ims:
        return None
    w, h = ims[0].size
    rows = (len(ims) + cols - 1) // cols
    top = 30 if label else 0
    sheet = Image.new("RGB", (cols * (w + 4) + 4, rows * (h + 4) + 4 + top), (20, 20, 20))
    if label:
        ImageDraw.Draw(sheet).text((8, 6), label[:160], fill=(235, 235, 235), font=_font(18))
    for i, im in enumerate(ims):
        sheet.paste(im.resize((w, h)) if im.size != (w, h) else im, (4 + (i % cols) * (w + 4), top + 4 + (i // cols) * (h + 4)))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "JPEG", quality=85)
    return out


# ── one decode per window: greyscale for the detectors + the 2 fps frames ───────────────────────────────────────
def decode_window(job: Job, video: Path, a: float, b: float, rate: float, src_fps: float, on_frac=None) -> np.ndarray:
    """(n, GH*GW) uint8 greyscale frames of [a, b) at `rate` fps; writes frames/f2/ for the same span as it goes."""
    f2 = job.dir / "frames" / "f2"
    f2.mkdir(parents=True, exist_ok=True)
    n0 = int(round(a * 2)) + 1
    g = (f"fps={rate:g}:round=up," if src_fps > rate + 0.5 else "") + f"scale={GW}:{GH}:flags=area,format=gray"
    fc = f"[0:v]split=2[a][b];[a]{g}[g];[b]fps=2:round=up,scale={F2_W}:-2:{JPG_VF}[f]"
    cmd = ["ffmpeg", "-hide_banner", "-v", "error", "-y", "-threads", "4", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}",
           "-i", str(video), "-filter_complex", fc, "-map", "[g]", "-f", "rawvideo", "pipe:1",
           "-map", "[f]", "-q:v", "3", "-start_number", str(n0), str(f2 / "f_%05d.jpg")]
    size = GW * GH
    want = max(1, int((b - a) * rate))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                         **nice_kw())
    bufs, got, last = [], 0, time.time()
    try:
        while True:
            chunk = p.stdout.read(size * 240)
            if not chunk:
                break
            bufs.append(chunk)
            got += len(chunk) // size
            if time.time() - last > 2.0:
                last = time.time()
                job.check_stop()
                if on_frac:
                    on_frac(min(1.0, got / want))
        p.wait(timeout=60)
    except BaseException:
        p.kill()
        raise
    raw = b"".join(bufs)
    n = len(raw) // size
    if n < 3:
        raise RuntimeError(f"could not decode {mmss(a)}–{mmss(b)} of the reference")
    return np.frombuffer(raw[: n * size], np.uint8).reshape(n, size)


def features(G: np.ndarray, rate: float) -> dict:
    """Per-frame numbers of one window (chunked: bounded memory): lum, mafd (mean abs frame difference), scene
    (ffmpeg's formula: min(mafd, |mafd - previous mafd|) / 100), corr2 (correlation with the frame 1/15 s before, over the
    pixels that ever change — black bars and burned-in logos hide cuts), corrk / mix weights for dissolves, and the
    8 x 6 block differences (frame vs two before) for the event detector."""
    n = len(G)
    k = max(3, int(round(rate / 3)))
    L = max(1, int(round(rate / 15)))           # "two frames before" at 30 fps = 1/15 s at any analysis rate
    lum = G.mean(1, dtype=np.float32)
    live = G[:: max(1, n // 600)].std(0) > 2.0
    if live.sum() < G.shape[1] * 0.1:
        live[:] = True
    mafd = np.zeros(n, np.float32)
    corr2 = np.ones(n, np.float32)
    corrk = np.ones(n, np.float32)
    blocks = np.zeros((n, 48), np.float32)
    soft, share = [], {}
    step = 1200
    for s in range(0, n, step):
        e = min(n, s + step)
        lo, hi = max(0, s - k), min(n, e + k)
        slab = G[lo:hi].astype(np.float32)
        s1, s2 = max(s, 1), max(s, 2)
        if e > s1:
            mafd[s1:e] = np.abs(slab[s1 - lo:e - lo] - slab[s1 - lo - 1:e - lo - 1]).mean(1)
        x = slab[:, live]
        x = x - x.mean(1, keepdims=True)
        nrm = np.linalg.norm(x, axis=1) + 1e-3
        if e > s2:
            j0, j1 = s2 - lo, e - lo
            corr2[s2:e] = (x[j0:j1] * x[j0 - L:j1 - L]).sum(1) / (nrm[j0:j1] * nrm[j0 - L:j1 - L])
            d2 = np.abs(slab[j0:j1] - slab[j0 - L:j1 - L])
            blocks[s2:e] = d2.reshape(-1, 6, GH // 6, 8, GW // 8).mean((2, 4)).reshape(-1, 48)
        for i in range(max(s, k), min(e, n - k)):
            j = i - lo
            a0, b0, c0 = x[j - k], x[j + k], x[j]
            ck = float(a0 @ b0) / (nrm[j - k] * nrm[j + k])
            corrk[i] = ck
            if ck > 0.5:
                continue
            m = np.array([[a0 @ a0, a0 @ b0], [a0 @ b0, b0 @ b0]], dtype=np.float64)
            w = np.linalg.lstsq(m, np.array([a0 @ c0, b0 @ c0], dtype=np.float64), rcond=None)[0]
            if 0.15 < w[0] < 0.85 and 0.15 < w[1] < 0.85 and \
                    float(np.linalg.norm(c0 - w[0] * a0 - w[1] * b0)) < 0.45 * float(nrm[j]):
                soft.append(i)
                share[i] = float(w[0])
    scene = np.zeros(n, np.float32)
    scene[2:] = np.minimum(mafd[2:], np.abs(mafd[2:] - mafd[1:-1])) / 100.0
    return {"n": n, "rate": rate, "k": k, "lum": lum, "mafd": mafd, "scene": np.clip(scene, 0, 1), "corr2": corr2,
            "corrk": corrk, "blocks": blocks, "soft": soft, "share": share}


def transitions(F: dict, t0: float) -> list:
    """[{t, kind: cut|novelty|dissolve|fade, dur, score}] of one window: the scene pass (hard cuts), the novelty pass
    (a frame unlike the one two before while its neighbours are alike: the cuts between dark or graphic shots that a
    scene score misses — youtube._cuts' test, thresholds following the window's own level), crossings to and from
    black (fades) and dissolves (a frame that is a mix of the pictures k frames before and after, old share falling)."""
    from scipy.ndimage import median_filter
    n, rate = F["n"], F["rate"]
    marks = {}

    def add(i, why):
        marks.setdefault(i, set()).add(why)
    for i in np.nonzero(F["scene"] > SCENE_T)[0]:
        add(int(i), "scene")
    c = F["corr2"]
    med = float(np.median(c[2:])) if n > 2 else 1.0
    thr, drop = min(0.6, med * 0.85), max(0.2, (1.0 - med) * 0.55)
    loc = median_filter(c, size=25, mode="nearest")
    B = F["blocks"]
    wide = (B > np.maximum(4.0, 3.0 * np.median(B[2:], axis=0))[None, :]).mean(1)   # share of the 8x6 blocks changing
    for i in np.nonzero((c < thr) & (c < loc - drop))[0]:
        if i >= 2 and wide[max(0, i - 1):i + 3].max() >= 0.45:     # a cut changes the whole frame, a pop-in a part
            add(int(i), "novelty")
    dark = F["lum"] < 18
    for i in np.nonzero(dark[1:] != dark[:-1])[0]:
        add(int(i) + 1, "fade")
    runs = []
    for i in F["soft"]:
        if runs and i - runs[-1][1] <= 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    k = F["k"]
    for a, b in runs:
        if b - a >= 3 and F["share"][a] - F["share"][b] > 0.12:
            for i in range(max(0, a - k // 2), min(n, b + k // 2 + 1)):
                add(i, "dissolve")
    spans = []
    for i in sorted(marks):
        if spans and i - spans[-1][1] <= 3:
            spans[-1][1] = i
            spans[-1][2] |= marks[i]
        else:
            spans.append([i, i, set(marks[i])])
    out, last = [], -1e9
    for a, b, why in spans:
        if "fade" in why:
            kind = "fade"
        elif "dissolve" in why and b - a >= 4:
            kind = "dissolve"
        elif "scene" in why:
            kind = "cut"
        elif "novelty" in why:
            kind = "novelty"
        else:
            continue
        t = t0 + (a if kind in ("cut", "novelty", "fade") else (a + b) / 2.0) / rate
        if t - last < MIN_SHOT_S:
            continue
        last = t
        out.append({"t": round(t, 3), "kind": kind, "dur": round((b - a + 1) / rate, 2) if kind == "dissolve" else 0,
                    "score": round(float(F["scene"][a:b + 1].max()), 3)})
    return out


def events(F: dict, t0: float, cut_ts: list, size: tuple) -> list:
    """Local visual events of one window — something appears, moves in or changes in part of the frame (a label
    popping in, a map highlight, a counter, a camera move starting): a block of the 8 x 6 grid becomes active
    (difference vs two frames before above max(5, 4x its own median)) after >= 0.3 s quiet; onsets within 0.25 s are
    one event. Frames within 0.12 s of a cut are not events. [{t, area (share of frame), box [x, y, w, h] in px}]."""
    B, rate = F["blocks"], F["rate"]
    n = len(B)
    if n < 10:
        return []
    thr = np.maximum(5.0, 4.0 * np.median(B[2:], axis=0))
    act = B > thr[None, :]
    q = max(2, int(round(0.3 * rate)))
    quiet = np.zeros_like(act)
    run = np.zeros(48, np.int32)
    for i in range(n):                                  # quiet[i, j]: block j was inactive for the q frames before i
        quiet[i] = run >= q
        run = np.where(act[i], 0, run + 1)
    onset = act & quiet
    near_cut = np.zeros(n, bool)
    for t in cut_ts:
        i = int(round((t - t0) * rate))
        near_cut[max(0, i - int(0.12 * rate) - 1):min(n, i + int(0.12 * rate) + 3)] = True
    onset[near_cut] = False
    onset[:3] = False
    W, H = size
    out, cur = [], None
    gap = max(1, int(0.25 * rate))
    for i in np.nonzero(onset.any(1))[0]:
        cells = set(np.nonzero(onset[i])[0].tolist())
        if cur and i - cur["last"] <= gap:
            cur["cells"] |= cells
            cur["last"] = i
            continue
        if cur:
            out.append(cur)
        cur = {"i": int(i), "last": int(i), "cells": cells}
    if cur:
        out.append(cur)
    res = []
    for ev in out:
        rs = [c // 8 for c in ev["cells"]]
        cs = [c % 8 for c in ev["cells"]]
        x0, x1, y0, y1 = min(cs), max(cs) + 1, min(rs), max(rs) + 1
        res.append({"t": round(t0 + ev["i"] / rate, 2), "area": round(len(ev["cells"]) / 48.0, 3),
                    "box": [int(x0 * W / 8), int(y0 * H / 6), int((x1 - x0) * W / 8), int((y1 - y0) * H / 6)]})
    return res


def f5_ranges(trans: list, evs: list, wins: list, dur: float) -> list:
    """Where the 5 fps frames go: 0.6 s before to 1.4 s after every transition, 0.4 s before to 1.6 s after every
    local event (an entrance and its settle), merged, inside the windows, at most F5_MAX frames (transitions first,
    then the biggest events)."""
    want = [(x["t"] - 0.6, x["t"] + 1.4 + float(x.get("dur") or 0)) for x in trans]
    want += [(e["t"] - 0.4, e["t"] + 1.6) for e in sorted(evs, key=lambda e: -e["area"])]
    taken, total = [], 0.0
    for a, b in want:
        a, b = max(0.0, a), min(dur, b)
        if b <= a or not any(wa - 0.5 <= a <= wb for wa, wb in wins):
            continue
        add = (b - a) - sum(max(0.0, min(b, y) - max(a, x)) for x, y in taken)
        if total + add > F5_MAX / 5.0:
            continue
        taken.append((a, b))
        total += max(0.0, add)
    taken.sort()
    merged = []
    for a, b in taken:
        if merged and a <= merged[-1][1] + 0.4:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def extract_f5(job: Job, video: Path, ranges: list, on_frac=None) -> int:
    out = job.dir / "frames" / "f5"
    done = [0]

    def one(r):
        n = extract(video, r[0], r[1], 5, F5_W, out, threads=2)
        done[0] += 1
        return n
    total = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        for i, n in enumerate(ex.map(one, ranges)):
            total += n
            if on_frac and i % 10 == 0:
                job.check_stop()
                on_frac(done[0] / max(1, len(ranges)))
    return total


def overview_times(dur: float) -> tuple:
    step = max(4.0, math.ceil(dur / 160.0 * 2) / 2.0)
    return step, [round(t, 2) for t in np.arange(1.0, max(1.5, dur - 0.5), step)]


def frame_at(job: Job, t: float, wins: list) -> Path:
    """The 2 fps frame for t when t lies in a window, else a 640 px still in frames/ov/ (made once)."""
    p = f_path(job, "f2", t)
    if p.exists():
        return p
    q = job.dir / "frames" / "ov" / f"t_{int(round(t * 10)):07d}.jpg"
    if not q.exists():
        q.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg(["-ss", f"{t:.2f}", "-i", str(job.ref_video()), "-frames:v", "1", "-vf",
                f"scale={F2_W}:-2:{JPG_VF}", "-q:v", "3", str(q)], timeout=60)
    return q


def sheets(job: Job, dur: float, wins: list, shots: list) -> list:
    """Overview sheets (one frame every ~4 s of the whole video) + per-window shot sheets (one frame per shot)."""
    out = []
    sd = job.dir / "sheets"
    sd.mkdir(parents=True, exist_ok=True)
    step, ts = overview_times(dur)
    missing = [t for t in ts if not f_path(job, "f2", t).exists()]
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(lambda t: frame_at(job, t, wins), missing))
    for i in range(0, len(ts), OV_CELLS):
        part = ts[i:i + OV_CELLS]
        p = make_sheet([(mmss(t), frame_at(job, t, wins)) for t in part],
                       sd / f"ov_{int(part[0]):04d}_{int(part[-1]):04d}.jpg", cols=OV_COLS, width=384,
                       label=f"overview {mmss(part[0])}–{mmss(part[-1])}: one frame every {step:g} s")
        if p:
            out.append(p)
    for k, (wa, wb) in enumerate(wins):
        mine = [(a, b) for a, b in shots if wa <= (a + b) / 2 < wb]
        for i in range(0, len(mine), SHOT_CELLS):
            part = mine[i:i + SHOT_CELLS]
            cells = [(f"{mmss(a, True)} {b - a:.1f}s", f_path(job, "f2", (a + b) / 2)) for a, b in part]
            p = make_sheet(cells, sd / f"w{k}_shots_{i // SHOT_CELLS + 1:02d}.jpg", cols=SHOT_COLS, width=480,
                           label=f"window {k + 1} ({mmss(wa)}–{mmss(wb)}): one frame per shot (start, length) "
                                 f"{i + 1}–{i + len(part)} of {len(mine)}")
            if p:
                out.append(p)
    return out


# ── words: faster-whisper (own process) -> YouTube's captions -> none ────────────────────────────────────────────
def read_wav(path: Path, a: float = 0.0, b: float = None) -> tuple:
    """(mono float32 samples, rate) of a 16-bit PCM WAV, [a, b) seconds."""
    with wave.open(str(path), "rb") as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        i0 = int(a * sr)
        i1 = n if b is None else min(n, int(b * sr))
        w.setpos(min(i0, n))
        raw = w.readframes(max(0, i1 - i0))
    x = np.frombuffer(raw[: len(raw) // (2 * ch) * 2 * ch], np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(1)
    return x, sr


def _whisper_main(job_dir: str) -> int:
    """`python -m stylecopy.measure _whisper JOB_DIR` — word timings of the windows -> ref/words.json (+ .meta)."""
    from math import gcd
    from faster_whisper import WhisperModel
    from scipy.signal import resample_poly
    jd = Path(job_dir)
    inf = json.loads((jd / "ref" / "info.json").read_text(encoding="utf-8"))
    t0 = time.time()
    model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8", cpu_threads=4)
    words, lang = [], None
    for a, b in inf.get("windows") or []:
        x, sr = read_wav(jd / "ref" / "audio.wav", a, b)
        if len(x) < sr:
            continue
        g = gcd(16000, sr)
        x16 = resample_poly(x, 16000 // g, sr // g).astype(np.float32) if sr != 16000 else x
        segs, inf_w = model.transcribe(x16, language=lang, word_timestamps=True, vad_filter=True, beam_size=1)
        for s in segs:
            for w in s.words or []:
                if w.word.strip():
                    words.append({"w": w.word.strip(), "s": round(a + w.start, 3), "e": round(a + w.end, 3),
                                  "p": round(float(w.probability), 2)})
        lang = lang or inf_w.language
    write_json(jd / "ref" / "words.json", words)
    write_json(jd / "ref" / "words.meta.json", {"source": "whisper", "model": WHISPER_MODEL, "lang": lang or "",
                                                "secs": round(time.time() - t0, 1), "n": len(words)})
    return 0


def start_whisper(job: Job):
    """The faster-whisper process (None when faster-whisper isn't installed or there is no sound)."""
    try:
        import importlib.util
        if importlib.util.find_spec("faster_whisper") is None:
            return None
    except (ImportError, ValueError):
        return None
    if not (job.dir / "ref" / "audio.wav").exists():
        return None
    env = dict(os.environ, PYTHONPATH=str(FRONTIER) + os.pathsep + os.environ.get("PYTHONPATH", ""),
               OMP_NUM_THREADS="4", PYTHONWARNINGS="ignore")
    log = open(job.dir / "ref" / "whisper.log", "w", encoding="utf-8")
    return subprocess.Popen([sys.executable, "-m", "stylecopy.measure", "_whisper", str(job.dir)], env=env,
                            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=str(FRONTIER),
                            **nice_kw())


def _json3_words(d: dict) -> list:
    """YouTube json3 captions -> [{w, s, e}]: auto captions time every word (tOffsetMs); a manual line's words are
    spread evenly over it. A word ends where the next begins (at most 1.2 s long)."""
    out = []
    for e in d.get("events") or []:
        segs = [x for x in e.get("segs") or [] if str(x.get("utf8") or "").strip()]
        if not segs:
            continue
        t0 = float(e.get("tStartMs") or 0) / 1000.0
        end = t0 + float(e.get("dDurationMs") or 0) / 1000.0
        starts = [t0 + float(x.get("tOffsetMs") or 0) / 1000.0 for x in segs]
        for j, x in enumerate(segs):
            a = starts[j]
            b = starts[j + 1] if j + 1 < len(segs) else max(end, a + 0.3)
            ws = str(x["utf8"]).split()
            for i, w in enumerate(ws):
                out.append({"w": w, "s": round(a + (b - a) * i / len(ws), 3),
                            "e": round(a + (b - a) * (i + 1) / len(ws), 3)})
    out.sort(key=lambda w: w["s"])
    for i, w in enumerate(out):
        nxt = out[i + 1]["s"] if i + 1 < len(out) else w["e"]
        w["e"] = round(max(w["s"] + 0.05, min(w["e"], nxt, w["s"] + 1.2)), 3)
    return out


def youtube_words(job: Job, inf: dict) -> list:
    """YouTube's captions (own language first, auto captions carry per-word times) -> [{w, s, e}] or []."""
    vid = inf.get("id") if inf.get("kind") in ("youtube", "channel") else ""
    if not vid:
        return []
    d = job.dir / "ref"
    lang = str(inf.get("language") or "en").split("-")[0]
    langs = ",".join(dict.fromkeys([f"{lang}-orig", lang, "en-orig", "en"]))
    try:
        cmd = _ing.ytdlp() + ["--skip-download", "--no-warnings", "--write-auto-subs", "--write-subs",
                              "--sub-format", "json3", "--sub-langs", langs, "-o", str(d / "subs"),
                              f"https://www.youtube.com/watch?v={vid}"]
        subprocess.run(cmd, capture_output=True, timeout=120, **nice_kw())
    except (subprocess.TimeoutExpired, OSError, _ing.IngestError):
        return []
    files = sorted(d.glob("subs*.json3"), key=lambda f: (0 if "-orig" in f.name else 1, f.name))
    words = []
    for f in files:
        try:
            words = _json3_words(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        if words:
            write_json(d / "words.json", words)
            write_json(d / "words.meta.json", {"source": "youtube_captions", "file": f.name, "n": len(words),
                                               "lang": f.name.split(".")[-2] if f.name.count(".") >= 2 else ""})
            break
    for f in d.glob("subs*.json3"):
        f.unlink(missing_ok=True)
    return words


def transcript_lines(words: list, gap: float = 0.6, max_words: int = 18) -> list:
    """Words -> phrase lines "[s-e] text": a new line at a pause >= gap s, at sentence ends or after max_words."""
    lines, cur = [], []
    for i, w in enumerate(words):
        if cur and (w["s"] - cur[-1]["e"] >= gap or len(cur) >= max_words):
            lines.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[.!?…]$", w["w"]) and len(cur) >= 4:
            lines.append(cur)
            cur = []
    if cur:
        lines.append(cur)
    return [f"[{ln[0]['s']:7.2f}-{ln[-1]['e']:7.2f}] " + " ".join(x["w"] for x in ln) for ln in lines]


def word_stats(words: list, wins: list) -> dict:
    """wpm (per window and overall, over the spoken span), pauses, sentence length, speech share, first word time."""
    inside = [w for w in words if any(a <= w["s"] < b for a, b in wins)]
    if not inside:
        return {"n": 0}
    per, gaps, n_all, span_all, speech = [], [], 0, 0.0, 0.0
    for a, b in wins:
        ws = [w for w in inside if a <= w["s"] < b]
        if len(ws) < 2:
            continue
        span = max(1.0, ws[-1]["e"] - ws[0]["s"])
        per.append({"from": mmss(a), "to": mmss(b), "words": len(ws), "wpm": round(len(ws) / span * 60, 1)})
        n_all, span_all = n_all + len(ws), span_all + span
        cur_a, cur_b = ws[0]["s"], ws[0]["e"]
        for p, q in zip(ws, ws[1:]):
            g = q["s"] - p["e"]
            if g >= 0.25:
                gaps.append((round(p["e"], 2), round(g, 2)))
            if q["s"] - cur_b < 0.25:
                cur_b = max(cur_b, q["e"])
            else:
                speech += cur_b - cur_a
                cur_a, cur_b = q["s"], q["e"]
        speech += cur_b - cur_a
    gl = sorted(g for _, g in gaps)
    text = " ".join(w["w"] for w in inside)
    sents = [len(s.split()) for s in re.split(r"(?<=[.!?…])\s+", text) if len(s.split()) >= 2]
    analysed = sum(b - a for a, b in wins)
    return {"n": len(inside), "wpm": round(n_all / max(1.0, span_all) * 60, 1), "per_window": per,
            "speech_share": round(speech / max(1.0, analysed), 3), "first_word_s": round(inside[0]["s"], 2),
            "pauses": {"n_over_0_5s": sum(1 for g in gl if g >= 0.5),
                       "per_min": round(sum(1 for g in gl if g >= 0.5) / max(1.0, span_all / 60), 1),
                       "median_s": gl[len(gl) // 2] if gl else 0, "p90_s": gl[int(len(gl) * 0.9)] if gl else 0,
                       "longest": sorted(gaps, key=lambda x: -x[1])[:8]},
            "sentence_words": {"median": sorted(sents)[len(sents) // 2] if sents else 0,
                               "p90": sorted(sents)[int(len(sents) * 0.9)] if sents else 0, "n": len(sents)}}


# ── sound ────────────────────────────────────────────────────────────────────────────────────────────────────────
def loudness(wav: Path) -> dict:
    """EBU R128 of the whole sound (ffmpeg ebur128): integrated LUFS, loudness range, true peak."""
    try:
        p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(wav), "-af",
                            "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300, **nice_kw())
    except (subprocess.TimeoutExpired, OSError):
        return {}
    t = p.stderr[p.stderr.rfind("Summary:"):] if "Summary:" in p.stderr else ""

    def num(pat):
        m = re.search(pat, t)
        return float(m.group(1)) if m else None
    return {"lufs_i": num(r"I:\s+(-?[\d.]+) LUFS"), "lra_lu": num(r"LRA:\s+(-?[\d.]+) LU"),
            "true_peak_dbfs": num(r"Peak:\s+(-?[\d.]+|-inf) dBFS")}


def _spectral(x: np.ndarray, sr: int, hop: int = 256, n_fft: int = 1024) -> tuple:
    """Per hop: rms dB, onset strength (log spectral flux), high-band share (> 4 kHz), spectral flatness."""
    m = max(0, (len(x) - n_fft) // hop + 1)
    rms, flux, hf, flat = (np.zeros(m, np.float32) for _ in range(4))
    if m < 4:
        return rms, flux, hf, flat
    win = np.hanning(n_fft).astype(np.float32)
    kb = int(4000 / (sr / n_fft))
    prev = None
    for s in range(0, m, 4000):
        e = min(m, s + 4000)
        idx = np.arange(s, e)[:, None] * hop + np.arange(n_fft)[None, :]
        fr = x[idx]
        rms[s:e] = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-6)
        mag = np.abs(np.fft.rfft(fr * win, axis=1)).astype(np.float32)
        lm = np.log1p(100 * mag)
        d = np.diff(np.vstack([prev[None] if prev is not None else lm[:1], lm]), axis=0)
        flux[s:e] = np.maximum(d, 0).sum(1)
        prev = lm[-1]
        pw = mag ** 2 + 1e-10
        hf[s:e] = pw[:, kb:].sum(1) / pw.sum(1)
        flat[s:e] = np.exp(np.log(pw[:, 2:]).mean(1)) / pw[:, 2:].mean(1)
    return rms, flux, hf, flat


def _runs(mask: np.ndarray, min_len: int) -> list:
    out, start = [], None
    for i, v in enumerate(np.append(mask, False)):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start >= min_len:
                out.append((start, i))
            start = None
    return out


def audio_stats(job: Job, wins: list, words: list, cut_ts: list) -> dict:
    """Loudness (LUFS), onsets -> sfx candidates (strong onsets in the voice's pauses, on cuts or bright/noisy), the
    music bed vs the voice (levels in the words vs in the pauses; spectral flatness says music or room tone),
    music-only stretches and silences — over the analysis windows."""
    wav = job.dir / "ref" / "audio.wav"
    if not wav.exists():
        return {"has_audio": False}
    out = {"has_audio": True, **loudness(wav)}
    hop_s = 256 / 22050.0
    ons, rms_sp, rms_gap, flat_gap, music, silences, base_hits, cut_hits, n_cuts = [], [], [], [], [], [], 0, 0, 0
    all_flux, analysed = [], 0.0
    rng = np.random.default_rng(3)
    for a, b in wins:
        x, sr = read_wav(wav, a, b)
        if len(x) < sr:
            continue
        hop_s = 256 / float(sr)
        rms, flux, hf, flat = _spectral(x, sr)
        m = len(rms)
        analysed += b - a
        t = a + np.arange(m) * hop_s + 512 / sr
        speech = np.zeros(m, bool)
        for w in words:
            if a <= w["s"] < b:
                speech[max(0, int((w["s"] - 0.05 - a) / hop_s)):min(m, int((w["e"] + 0.05 - a) / hop_s) + 1)] = True
        from scipy.ndimage import median_filter, maximum_filter
        base = median_filter(flux, size=int(0.5 / hop_s) * 2 + 1, mode="nearest")
        mad = float(np.median(np.abs(flux - np.median(flux)))) + 1e-6
        peak = (flux == maximum_filter(flux, size=7, mode="nearest")) & (flux > base + 3.0 * mad) & (rms > -50)
        idx, last = [], -1e9
        for i in np.nonzero(peak)[0]:
            if t[i] - last >= 0.08:
                idx.append(i)
                last = t[i]
        med = float(np.median(flux[rms > -50])) if (rms > -50).any() else 1.0
        all_flux += [float(flux[i]) / (med + 1e-6) for i in idx]
        for i in idx:
            j1 = min(m, i + 3)
            ons.append({"t": round(float(t[i]), 2), "strength": round(float(flux[i]) / (med + 1e-6), 2),
                        "hf": round(float(hf[i:j1].mean()), 2),
                        "in_pause": bool(words) and not speech[max(0, i - 4):min(m, i + 5)].any()})
        if words:
            rms_sp += rms[speech & (rms > -70)].tolist()[::4]
            for p, q in _runs(~speech, int(0.35 / hop_s)):
                p2, q2 = p + int(0.08 / hop_s), q - int(0.08 / hop_s)
                if q2 > p2:
                    rms_gap += rms[p2:q2].tolist()[::4]
                    flat_gap += flat[p2:q2].tolist()[::4]
            for p, q in _runs((~speech) & (rms > -45), int(3.0 / hop_s)):
                music.append([round(float(t[p]), 1), round(float(t[min(q, m - 1)]), 1)])
        for p, q in _runs(rms < -55, int(0.3 / hop_s)):
            silences.append([round(float(t[p]), 2), round((q - p) * hop_s, 2)])
        on_t = np.array([o["t"] for o in ons if a <= o["t"] < b])
        strong = np.array([o["strength"] for o in ons if a <= o["t"] < b])
        hit = on_t[strong >= (np.percentile(strong, 75) if len(strong) else 0)] if len(on_t) else on_t
        for c in [c for c in cut_ts if a <= c < b]:
            n_cuts += 1
            cut_hits += int(bool(len(hit)) and float(np.abs(hit - c).min()) <= 0.12)
        for r in rng.uniform(a, b, 200):
            base_hits += int(bool(len(hit)) and float(np.abs(hit - r).min()) <= 0.12)
    mins = max(1e-6, analysed / 60.0)
    thr = float(np.percentile(all_flux, 90)) if all_flux else 0
    for o in ons:
        o["near_cut"] = bool(cut_ts) and min(abs(o["t"] - c) for c in cut_ts) <= 0.12
    sfx = [o for o in ons if o["strength"] >= thr and (o["in_pause"] or o["near_cut"] or o["hf"] >= 0.35)]
    out.update({"onsets_per_min": round(len(ons) / mins, 1),
                "sfx": {"n": len(sfx), "per_min": round(len(sfx) / mins, 1),
                        "cuts_with_hit_share": round(cut_hits / n_cuts, 2) if n_cuts else None,
                        "chance_share": round(base_hits / max(1, 200 * len(wins)), 2),
                        "list": sorted(sfx, key=lambda o: -o["strength"])[:150]}})
    if words and rms_sp:
        v = float(np.median(rms_sp))
        g = float(np.median(rms_gap)) if rms_gap else None
        fl = float(np.median(flat_gap)) if flat_gap else None
        out.update({"voice_db": round(v, 1), "pause_db": round(g, 1) if g is not None else None,
                    "bed_under_voice_db": round(v - g, 1) if g is not None else None,
                    "pause_flatness": round(fl, 3) if fl is not None else None,
                    "music_bed": bool(g is not None and g > -50 and v - g < 30 and (fl or 1) < 0.3)})
    else:
        out["voice_db"] = None
    out["music_only"] = sorted(music, key=lambda r: -(r[1] - r[0]))[:10]
    out["silences"] = {"n": len(silences), "per_min": round(len(silences) / mins, 2),
                       "longest": sorted(silences, key=lambda s: -s[1])[:12]}
    return out


# ── pictures: text zones, palette, shot scale ────────────────────────────────────────────────────────────────────
ZONES = ("top-left", "top-center", "top-right", "middle-left", "center", "middle-right", "bottom-left",
         "bottom-center", "bottom-right")


def text_lines(path, rows: int = 18, cols: int = 32):
    """The cells (rows x cols bool grid) of one frame that hold a line of text — text_zones' edge-blob heuristic for a
    single picture (no OCR). None when the file cannot be read."""
    import cv2
    im = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if im is None:
        return None
    h, w = im.shape
    kg = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    grad = cv2.morphologyEx(im, cv2.MORPH_GRADIENT, kg)
    otsu, _ = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    _, bw = cv2.threshold(grad, max(70.0, otsu), 255, cv2.THRESH_BINARY)
    con = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (max(5, w // 70), 1)))
    _nl, _, st, _ = cv2.connectedComponentsWithStats(con, connectivity=8)
    cell = np.zeros((rows, cols), bool)
    for x, y, ww, hh, area in st[1:]:
        if not (max(6, h * 0.02) <= hh <= h * 0.12 and ww >= 1.5 * hh and ww >= w * 0.02):
            continue
        if area / float(ww * hh) < 0.4:
            continue
        dens = float(bw[y:y + hh, x:x + ww].mean()) / 255.0
        if not 0.15 <= dens <= 0.8:
            continue
        cell[int(y * rows / h):int(math.ceil((y + hh) * rows / h)), int(x * cols / w):int(math.ceil((x + ww) * cols / w))] = True
    return cell


def text_zones(paths: list, size: tuple, sheet_out: Path = None) -> dict:
    """Where text sits (heuristic, no OCR): strong-edge blobs closed horizontally into line-shaped boxes (height
    6-12 % of the frame, wider than 1.5x their height, dense in edges) on the 2 fps frames -> a 32 x 18 heatmap (share
    of frames with text in each cell), the share per 3 x 3 zone, and cells with text in >= 70 % of frames (a logo,
    watermark or ticker that is always there: never copied)."""
    rows, cols = 18, 32
    heat = np.zeros((rows, cols), np.float32)
    zone_hits = np.zeros(9, np.float32)
    n = with_text = 0
    for p in paths:
        cell = text_lines(p, rows, cols)
        if cell is None:
            continue
        n += 1
        if cell.any():
            with_text += 1
            heat += cell
            for zi in range(9):
                r0, c0 = zi // 3, zi % 3
                if cell[r0 * 6:(r0 + 1) * 6, int(c0 * cols / 3):int((c0 + 1) * cols / 3)].any():
                    zone_hits[zi] += 1
    if not n:
        return {}
    heat /= n
    static, seen = [], np.zeros_like(heat, bool)
    hot = heat >= 0.7
    for r in range(rows):
        for c in range(cols):
            if hot[r, c] and not seen[r, c]:
                stack, comp = [(r, c)], []
                seen[r, c] = True
                while stack:
                    y, x = stack.pop()
                    comp.append((y, x))
                    for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                        if 0 <= yy < rows and 0 <= xx < cols and hot[yy, xx] and not seen[yy, xx]:
                            seen[yy, xx] = True
                            stack.append((yy, xx))
                ys, xs = [y for y, _ in comp], [x for _, x in comp]
                W, H = size
                static.append({"box": [int(min(xs) * W / cols), int(min(ys) * H / rows),
                                       int((max(xs) - min(xs) + 1) * W / cols), int((max(ys) - min(ys) + 1) * H / rows)],
                               "share": round(float(max(heat[y, x] for y, x in comp)), 2)})
    out = {"frames": n, "frames_with_text": round(with_text / n, 3), "cols": cols, "rows": rows,
           "grid": [[round(float(v), 2) for v in row] for row in heat],
           "ascii": ["".join(str(min(9, int(v * 10))) for v in row) for row in heat],
           "zones": sorted(({"zone": ZONES[i], "share": round(float(zone_hits[i] / n), 3)} for i in range(9)),
                           key=lambda z: -z["share"]),
           "static": static[:6], "method": "edge-blob heuristic on the 2 fps frames (no OCR)"}
    if sheet_out is not None and paths:
        try:
            from PIL import Image
            base = Image.open(paths[len(paths) // 2]).convert("RGB").resize((640, 360))
            hm = Image.fromarray((np.clip(heat * 255 * 1.5, 0, 255)).astype(np.uint8)).resize((640, 360))
            red = Image.new("RGB", (640, 360), (255, 40, 40))
            Image.composite(red, base.point(lambda v: v // 2), hm).save(sheet_out, "JPEG", quality=85)
            out["sheet"] = str(sheet_out)
        except (OSError, ValueError):
            pass
    return out


def kmeans(x: np.ndarray, k: int, iters: int = 16, seed: int = 7) -> tuple:
    rng = np.random.default_rng(seed)
    c = x[rng.choice(len(x), k, replace=False)].copy()
    lab = np.zeros(len(x), np.int64)
    for _ in range(iters):
        d = ((x[:, None, :] - c[None, :, :]) ** 2).sum(2)
        lab = d.argmin(1)
        for j in range(k):
            if (lab == j).any():
                c[j] = x[lab == j].mean(0)
    return c, lab


def palette(paths: list) -> dict:
    """k-means colours of the frames (8, with shares), the accents (k-means of the saturated pixels only: highlight,
    UI and map colours), dark / bright shares and mean saturation."""
    from PIL import Image
    px = []
    for p in paths[:90]:
        try:
            px.append(np.asarray(Image.open(p).convert("RGB").resize((96, 54)), np.float32).reshape(-1, 3))
        except (OSError, ValueError):
            continue
    if not px:
        return {}
    x = np.concatenate(px)
    rng = np.random.default_rng(7)
    xs = x[rng.choice(len(x), min(len(x), 40000), replace=False)]
    c, lab = kmeans(xs, 8)
    share = np.bincount(lab, minlength=8) / len(lab)
    mx, mn = x.max(1), x.min(1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)
    lum = 0.2126 * x[:, 0] + 0.7152 * x[:, 1] + 0.0722 * x[:, 2]
    hexs = lambda v: "#%02X%02X%02X" % tuple(int(round(t)) for t in v)   # noqa: E731
    out = {"colours": [{"hex": hexs(c[j]), "share": round(float(share[j]), 3)} for j in np.argsort(-share)],
           "dark_share": round(float((lum < 40).mean()), 3), "bright_share": round(float((lum > 215).mean()), 3),
           "mean_sat": round(float(sat.mean()), 3)}
    acc = x[(sat > 0.45) & (mx > 50) & (mx < 252)]
    if len(acc) >= 400:
        acc = acc[rng.choice(len(acc), min(len(acc), 20000), replace=False)]
        ca, la = kmeans(acc, 6)
        sa = np.bincount(la, minlength=6) / len(la)
        frac = float(((sat > 0.45) & (mx > 50) & (mx < 252)).mean())
        out["accents"] = [{"hex": hexs(ca[j]), "share_of_frame": round(float(sa[j]) * frac, 4)}
                          for j in np.argsort(-sa) if sa[j] > 0.03]
    return out


def shot_scale(job: Job, shots: list) -> dict:
    """Shot-scale mix weighted by shot length (heuristic): the largest frontal face's height -> close (>= 25 % of
    the frame) / medium (>= 10 %) / wide; no face -> graphic (>= 40 % of the 8 x 8 blocks flat and not near-black:
    maps, cards, drawings) or footage."""
    import cv2
    casc = None
    if hasattr(cv2, "CascadeClassifier"):             # some opencv builds ship without the objdetect module
        casc = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
        casc = None if casc.empty() else casc
    pick = shots[:: max(1, len(shots) // 300)]
    w = {"close": 0.0, "medium": 0.0, "wide": 0.0, "graphic": 0.0, "footage": 0.0}
    n = 0
    for a, b in pick:
        im = cv2.imread(str(f_path(job, "f2", (a + b) / 2)), cv2.IMREAD_GRAYSCALE)
        if im is None:
            continue
        n += 1
        H = im.shape[0]
        faces = casc.detectMultiScale(im, scaleFactor=1.15, minNeighbors=6, minSize=(18, 18)) if casc else ()
        if len(faces):
            fh = max(f[3] for f in faces) / float(H)
            w["close" if fh >= 0.25 else "medium" if fh >= 0.10 else "wide"] += b - a
            continue
        hh, ww = im.shape[0] // 8 * 8, im.shape[1] // 8 * 8
        blk = im[:hh, :ww].astype(np.float32).reshape(hh // 8, 8, ww // 8, 8)
        flat = (blk.std((1, 3)) < 3.0) & (blk.mean((1, 3)) > 28)    # near-black sky / space is not a drawn flat
        w["graphic" if flat.mean() >= 0.4 else "footage"] += b - a
    tot = sum(w.values()) or 1.0
    return {**{k: round(v / tot, 3) for k, v in w.items()}, "shots": n,
            "method": ("Haar frontal faces + " if casc else "no face detector in this OpenCV build; ")
            + "flat-block share on mid-shot frames (heuristic)"}


# ── is it an AI-avatar / presenter video? ───────────────────────────────────────────────────────────────────────
# Robin 10-18: a copy of an AI-avatar cooking channel (Bertha Cooks) came out as "documentary explainers" — the shape
# was only the model's reading of the contact sheets, and the identity rule ("never the presenter's face") made it look
# past the woman talking to camera. Measured instead: ONE face that keeps coming back (SFace identity), looking into the
# lens (YuNet landmarks: the nose between the eyes), in a good share of the frames. A documentary has many faces, mostly
# off-axis; an interview subject looks past the camera. WORKSHOP's presenter is on screen ~30 % of the time.
PRESENTER_SHARE = 0.20           # the recurring face is on screen in at least this share of the sampled frames
PRESENTER_FRONTAL = 0.5          # ... and looks into the lens in at least half of them
FACE_SAME = 0.45                 # SFace cosine: the same person (SFace's own line is 0.363; drawn copies score 0.7-0.9)
FACE_MIN_H = 0.06                # faces smaller than this share of the frame height are crowd / background
YAW_FRONTAL = 0.22               # |nose - eye midpoint| / eye distance below this = looking at the camera
# a person TALKING, not a photograph: measured on the shipped samples (10-18) — WORKSHOP's presenter: appearances 9.5 s,
# framing steady (0.037 between frames), the face never identical twice; edit-dossier's animated portrait: 2.8 s,
# flying about (0.17); a held still in Documentary: the same face to 0.97+ in 56 % of the frame pairs
PRESENTER_MIN_WINDOW_S = 4.0     # one appearance lasts at least this long (median)
PRESENTER_MAX_MOVE = 0.10        # mean change of the face box between neighbouring frames (share of the frame)
PRESENTER_MAX_STILL = 0.5        # share of neighbouring frames where the face is pixel-identical (a still photo)


def _face_rows(fid, path) -> list:
    """[{feat, h, cx, cy, yaw}] of every face in one frame, the biggest first (YuNet boxes + landmarks, SFace)."""
    det, rec = fid._load()
    with fid._NET:
        im = fid._read(path)
        if im is None:
            return []
        H, W = im.shape[:2]
        det.setInputSize((W, H))
        _, found = det.detect(im)
        rows = []
        for f in (found if found is not None else []):
            x, y, bw, bh = (float(v) for v in f[:4])
            if bh / H < FACE_MIN_H:
                continue
            rex, _rey, lex, _ley, nx = (float(v) for v in f[4:9])
            yaw = abs(nx - (rex + lex) / 2.0) / max(1.0, abs(lex - rex))
            feat = np.asarray(rec.feature(rec.alignCrop(im, f)), np.float32).ravel()
            rows.append({"feat": feat / (np.linalg.norm(feat) or 1.0), "h": bh / H, "cx": (x + bw / 2) / W,
                         "cy": (y + bh / 2) / H, "yaw": yaw})
    rows.sort(key=lambda r: r["h"], reverse=True)
    return rows


def _layout(r: dict) -> str:
    """Where the presenter sits: full frame, a small corner inset, or one half of a split screen."""
    if r["h"] < 0.16 and (r["cx"] < 0.3 or r["cx"] > 0.7 or r["cy"] > 0.68):
        return "inset"
    if r["cx"] < 0.38 or r["cx"] > 0.62:
        return "split"
    return "full"


def presenter_track(job: Job, f2s: list = None, n_max: int = 240) -> dict:
    """{checked, presenter, share, frontal_share, window_s, longest_s, per_min, layouts{full,inset,split}, faces,
    frames, method} — is one person talking to camera through this video (an AI avatar or a real host)?"""
    f2s = sorted(f2s if f2s is not None else (job.dir / "frames" / "f2").glob("f_*.jpg"))
    if not f2s:
        return {"checked": False, "why": "no frames to look at"}
    try:
        import faceid as fid
        if not fid.available():
            return {"checked": False, "why": "the face models could not be loaded or downloaded"}
    except Exception as e:                                    # noqa: BLE001 - a missing check never stops a copy
        return {"checked": False, "why": f"no face detector ({type(e).__name__})"}
    step = max(1, len(f2s) // n_max)
    pick = f2s[::step]
    per = []                                                  # (t, rows) per sampled frame
    for p in pick:
        try:
            t = (int(p.stem.split("_")[-1]) - 1) / 2.0
            per.append((t, _face_rows(fid, p)))
        except Exception:                                     # noqa: BLE001 - one unreadable frame
            continue
    feats = [(i, r) for i, (_t, rows) in enumerate(per) for r in rows[:3]]
    if not per:
        return {"checked": False, "why": "the frames could not be read"}
    out = {"checked": True, "method": "YuNet faces + SFace identity on the 2 fps frames", "frames": len(per),
           "faces": len(feats), "presenter": False, "share": 0.0}
    if not feats:
        return out
    M = np.stack([r["feat"] for _i, r in feats])
    S = M @ M.T >= FACE_SAME
    # the face that recurs in the most FRAMES (not detections) is the presenter candidate
    frame_of = np.array([i for i, _r in feats])
    best, best_n = 0, -1
    for k in range(len(feats)):
        n = len(set(frame_of[S[k]].tolist()))
        if n > best_n:
            best, best_n = k, n
    ref = M[S[best]].mean(0)
    ref = ref / (np.linalg.norm(ref) or 1.0)
    hits = []                                                 # (frame index, row) where the presenter is on screen
    for i, (_t, rows) in enumerate(per):
        m = [r for r in rows if float(r["feat"] @ ref) >= FACE_SAME]
        if m:
            hits.append((i, max(m, key=lambda r: r["h"])))
    share = len(hits) / len(per)
    frontal = sum(1 for _i, r in hits if r["yaw"] <= YAW_FRONTAL) / max(1, len(hits))
    lay = {"full": 0, "inset": 0, "split": 0}
    for _i, r in hits:
        lay[_layout(r)] += 1
    # how long one appearance lasts: runs of consecutive sampled frames with the presenter
    gap = step / 2.0
    runs, last = [], None
    for i, _r in hits:
        if last is not None and i == last + 1:
            runs[-1] += 1
        else:
            runs.append(1)
        last = i
    secs = sorted(n * gap for n in runs) or [0.0]
    pairs = [(a, b) for (i, a), (j, b) in zip(hits, hits[1:]) if j == i + 1]
    move = float(np.mean([abs(a["cx"] - b["cx"]) + abs(a["cy"] - b["cy"]) + abs(a["h"] - b["h"]) for a, b in pairs])) \
        if pairs else 0.0
    still = float(np.mean([float(a["feat"] @ b["feat"]) > 0.97 for a, b in pairs])) if pairs else 0.0
    window = float(np.median(secs))
    talking = window >= PRESENTER_MIN_WINDOW_S and move <= PRESENTER_MAX_MOVE and still <= PRESENTER_MAX_STILL
    out.update(share=round(share, 3), frontal_share=round(frontal, 3), appearances=len(runs),
               move=round(move, 3), still_share=round(still, 2), talking=talking,
               window_s=round(window, 1), longest_s=round(secs[-1], 1),
               per_min=round(share * 60.0, 1),
               layouts={k: round(v / max(1, len(hits)), 2) for k, v in lay.items()},
               presenter=bool(share >= PRESENTER_SHARE and frontal >= PRESENTER_FRONTAL and talking),
               examples=[round(per[i][0], 1) for i, _r in hits[:: max(1, len(hits) // 6)]][:6])
    return out


def presenter_line(pr: dict) -> str:
    """One line for the summary the analysts read."""
    if not pr or not pr.get("checked"):
        return ""
    if not pr.get("faces"):
        return "Presenter: no faces on screen (measured)."
    lay = ", ".join(f"{k} {int(v * 100)} %" for k, v in (pr.get("layouts") or {}).items() if v)
    return (f"Presenter: {'YES — ' if pr.get('presenter') else 'no — '}one recurring face on screen in "
            f"{int(pr.get('share', 0) * 100)} % of the frames, looking into the camera in "
            f"{int(pr.get('frontal_share', 0) * 100)} % of those; median appearance {pr.get('window_s')} s "
            f"({pr.get('appearances')} appearances); layouts {lay or 'n/a'}"
            + ("" if pr.get("talking", True) else " — but it moves like a photograph or graphic, not a person talking")
            + (" — a presenter-led / AI-avatar video: shape = presenter." if pr.get("presenter") else "."))


# ── the step ─────────────────────────────────────────────────────────────────────────────────────────────────────
def shots_of(trans: list, wins: list) -> list:
    out = []
    for a, b in wins:
        edges = [a] + [x["t"] for x in trans if a < x["t"] < b] + [b]
        out += [(round(edges[i], 3), round(edges[i + 1], 3)) for i in range(len(edges) - 1) if edges[i + 1] > edges[i]]
    return out


def cut_stats(trans: list, shots: list, wins: list) -> dict:
    lens = sorted(b - a for a, b in shots)
    pct = lambda q: round(lens[min(len(lens) - 1, int(len(lens) * q))], 2) if lens else None   # noqa: E731
    first = sorted(b - a for a, b in shots if a < 30)
    kinds = {}
    for x in trans:
        kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
    mins = max(1e-6, sum(b - a for a, b in wins) / 60.0)
    per = []
    for a, b in wins:
        sl = sorted(q - p for p, q in shots if a <= p < b)
        per.append({"from": mmss(a), "to": mmss(b), "transitions": sum(1 for x in trans if a <= x["t"] < b),
                    "per_min": round(sum(1 for x in trans if a <= x["t"] < b) / max(1e-6, (b - a) / 60), 1),
                    "median_shot_s": round(sl[len(sl) // 2], 2) if sl else None})
    return {"n": len(trans), "per_min": round(len(trans) / mins, 1), "kinds": kinds,
            "median_shot_s": pct(0.5), "mean_shot_s": round(sum(lens) / len(lens), 2) if lens else None,
            "p10_shot_s": pct(0.1), "p90_shot_s": pct(0.9),
            "first_30s_median_s": round(first[len(first) // 2], 2) if first else None,
            "longest": [{"t": mmss(a, True), "start_s": a, "len_s": round(b - a, 1)}
                        for a, b in sorted(shots, key=lambda s: s[0] - s[1])[:6]],
            "per_window": per, "list": trans}


def _wait_whisper(job: Job, proc, timeout: float = 900) -> bool:
    t0 = time.time()
    while proc.poll() is None:
        if time.time() - t0 > timeout:
            proc.kill()
            return False
        try:
            job.check_stop()
        except Stopped:
            proc.kill()
            raise
        time.sleep(1.0)
    return proc.returncode == 0


def _rel(job: Job, p) -> str:
    try:
        return str(Path(p).resolve().relative_to(job.dir.resolve()))
    except (ValueError, OSError):
        return str(p)


def _summary(inf: dict, m: dict) -> str:
    c, ev, wd, au, tz, pa, sc = (m.get(k) or {} for k in ("cuts", "events", "words", "audio", "text_zones",
                                                          "palette", "shot_scale"))
    L = [f"{mmss(inf.get('duration', 0))} at {inf.get('width')}x{inf.get('height')} {inf.get('fps', 0):g} fps; "
         f"analysed {mmss(m['video']['analysed_s'])} in {len(m['video']['windows'])} window(s)."]
    if c:
        L.append(f"Transitions {c['n']} ({c['per_min']}/min: " + ", ".join(f"{v} {k}" for k, v in c["kinds"].items())
                 + f"); median shot {c['median_shot_s']} s (p10 {c['p10_shot_s']}, p90 {c['p90_shot_s']}), first 30 s "
                 f"{c['first_30s_median_s']} s; longest holds " + ", ".join(f"{x['len_s']} s @{x['t']}"
                                                                          for x in c["longest"][:3]) + ".")
    if ev:
        L.append(f"Events {ev['per_10s']} per 10 s ({ev['local_per_10s']} local, area < 40 %); still frames "
                 f"{m.get('motion', {}).get('still_share')}, moving {m.get('motion', {}).get('moving_share')}.")
    if wd.get("n"):
        L.append(f"Voice {wd['wpm']} wpm ({wd.get('source')}), pauses >= 0.5 s {wd['pauses']['per_min']}/min, "
                 f"sentences ~{wd['sentence_words']['median']} words, speech {int(wd['speech_share'] * 100)} % of the "
                 f"time, first word at {wd['first_word_s']} s.")
    elif wd:
        L.append(f"No words found ({wd.get('source', 'none')}).")
    if au.get("has_audio"):
        L.append(f"Sound {au.get('lufs_i')} LUFS (LRA {au.get('lra_lu')}); "
                 + (f"music bed {au.get('bed_under_voice_db')} dB under the voice; " if au.get("music_bed") else
                    "no clear music bed in the pauses; " if au.get("voice_db") is not None else "")
                 + f"{au['sfx']['per_min']} sfx candidates/min; cuts on a hit {au['sfx']['cuts_with_hit_share']} "
                 f"(chance {au['sfx']['chance_share']}).")
    if tz:
        L.append(f"Text in {int(tz['frames_with_text'] * 100)} % of frames; zones " + ", ".join(
            f"{z['zone']} {int(z['share'] * 100)} %" for z in tz["zones"][:3])
                 + (f"; always-on text (logo/watermark?) at " + "; ".join(str(s["box"]) for s in tz["static"])
                    if tz.get("static") else "") + ".")
    if pa:
        L.append("Palette " + ", ".join(f"{x['hex']} {int(x['share'] * 100)}%" for x in pa["colours"][:6])
                 + (("; accents " + ", ".join(x["hex"] for x in pa.get("accents", [])[:5])) if pa.get("accents") else "")
                 + f"; dark {int(pa['dark_share'] * 100)} %, saturation {pa['mean_sat']}.")
    if sc:
        L.append("Shot mix " + ", ".join(f"{k} {int(sc[k] * 100)} %" for k in ("graphic", "footage", "wide", "medium",
                                                                             "close") if sc.get(k)) + " (heuristic).")
    pl = presenter_line(m.get("presenter") or {})
    if pl:
        L.append(pl)
    return "\n".join(L)


def measure(job: Job, force: bool = False) -> dict:
    """Step 2 (see the module doc). Idempotent: a measure.json of this VERSION is returned as is unless force."""
    _ing.load_env()
    out_p = job.dir / "measure.json"
    if out_p.exists() and not force:
        try:
            old = json.loads(out_p.read_text(encoding="utf-8"))
            if old.get("version") == VERSION:
                return old
        except (OSError, ValueError):
            pass
    inf = info(job)
    if not inf:
        raise RuntimeError("The reference isn't ingested yet (ref/info.json is missing).")
    if inf.get("remote"):
        return measure_remote(job, inf)
    video = job.ref_video()
    if not video.exists():
        raise RuntimeError("ref/ref.mp4 is missing — run the ingest step again.")
    t_start = time.time()
    dur, fps = float(inf["duration"]), float(inf.get("fps") or 30)
    wins = inf.get("windows") or [[0.0, dur]]
    size = (int(inf.get("width") or 1920), int(inf.get("height") or 1080))
    total = sum(b - a for a, b in wins)
    rate = min(fps, 30.0) if fps > 1 else 30.0
    if total * rate > 24000:                    # bounded memory (~220 MB of greyscale): long windows at 15 fps
        rate = min(rate, 15.0)
    out_p.unlink(missing_ok=True)               # never a stale measure.json beside frames that are being remade
    if force:
        for d in ("frames", "sheets"):
            shutil.rmtree(job.dir / d, ignore_errors=True)
    have_words = (job.dir / "ref" / "words.json").exists() and not force
    wproc = None if have_words else start_whisper(job)
    try:
        return _measure_video(job, inf, video, dur, fps, wins, size, total, rate, t_start, wproc, out_p)
    except BaseException:                       # a stop or an error never leaves the transcriber running
        if wproc is not None and wproc.poll() is None:
            wproc.kill()
        raise


def _measure_video(job: Job, inf: dict, video: Path, dur: float, fps: float, wins: list, size: tuple, total: float,
                   rate: float, t_start: float, wproc, out_p: Path) -> dict:
    report(job, 0.01, f"Measuring {mmss(total)} of video in {len(wins)} window(s)"
                      + (" — transcribing beside it" if wproc else ""))
    trans, evs, still, moving, done_s = [], [], [], [], 0.0
    for k, (a, b) in enumerate(wins):
        G = decode_window(job, video, a, b, rate, fps,
                          lambda f, a=a, b=b, d=done_s: report(job, 0.01 + 0.40 * (d + f * (b - a)) / total))
        F = features(G, rate)
        del G
        tr = transitions(F, a)
        trans += tr
        evs += events(F, a, [x["t"] for x in tr], size)
        still.append(float((F["mafd"][2:] < 0.6).mean()) * (b - a))
        moving.append(float((F["mafd"][2:] > 4.0).mean()) * (b - a))
        del F
        done_s += b - a
    shots = shots_of(trans, wins)
    (job.dir / "ref" / "cuts.txt").write_text("".join(f"{x['t']:.3f}\n" for x in trans), encoding="utf-8")
    cs = cut_stats(trans, shots, wins)
    local = [e for e in evs if e["area"] < 0.4]
    report(job, 0.42, f"{cs['n']} transitions ({cs['per_min']}/min, median shot {cs['median_shot_s']} s), "
                      f"{round(len(evs) / max(1, total / 10), 1)} events per 10 s")
    ranges = f5_ranges(trans, evs, wins, dur)
    n5 = extract_f5(job, video, ranges, lambda f: report(job, 0.42 + 0.18 * f))
    report(job, 0.60, f"{n5} frames at 5 fps around the transitions and events; making the contact sheets")
    sh = sheets(job, dur, wins, shots)
    f2s = sorted((job.dir / "frames" / "f2").glob("f_*.jpg"))
    sample = f2s[:: max(1, len(f2s) // 360)]
    report(job, 0.70, f"{len(sh)} contact sheets; reading text zones, palette and shot scale")
    tz = text_zones(sample, size, job.dir / "sheets" / "text_zones.jpg")
    pal = palette(f2s[:: max(1, len(f2s) // 90)])
    sc = shot_scale(job, shots)
    report(job, 0.74, "Looking for a presenter talking to camera")
    pr = presenter_track(job, f2s)
    if pr.get("presenter"):
        report(job, 0.79, f"A presenter talks to camera in {int(pr['share'] * 100)} % of the frames — "
                          "this will be an AI avatar style")
    report(job, 0.80, "Waiting for the transcript" if wproc else "Reading the words")
    words, wsrc = [], {}
    if wproc is not None and not _wait_whisper(job, wproc):
        job.log("faster-whisper failed — " + (job.dir / "ref" / "whisper.log").read_text(encoding="utf-8",
                                                                                        errors="replace")[-200:])
    try:
        words = json.loads((job.dir / "ref" / "words.json").read_text(encoding="utf-8"))
        wsrc = json.loads((job.dir / "ref" / "words.meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        words = youtube_words(job, inf)
        wsrc = {"source": "youtube_captions" if words else "none"}
    if words:
        (job.dir / "ref" / "transcript.txt").write_text("\n".join(transcript_lines(words)) + "\n", encoding="utf-8")
    ws = {**word_stats(words, wins), "source": wsrc.get("source", "none"), "lang": wsrc.get("lang", "")}
    report(job, 0.88, "Measuring the sound")
    au = audio_stats(job, wins, words, [x["t"] for x in trans if x["kind"] in ("cut", "novelty")])
    m = {"version": VERSION, "made": round(time.time(), 1),
         "video": {"duration": dur, "fps": fps, "size": list(size), "windows": wins, "analysed_s": round(total, 1),
                   "analysis_fps": rate},
         "cuts": cs, "shots": [[a, b] for a, b in shots],
         "events": {"n": len(evs), "per_10s": round(len(evs) / max(1e-6, total / 10), 2),
                    "local_per_10s": round(len(local) / max(1e-6, total / 10), 2), "list": evs[:600]},
         "motion": {"still_share": round(sum(still) / total, 3), "moving_share": round(sum(moving) / total, 3)},
         "words": ws, "audio": au, "text_zones": tz, "palette": pal, "shot_scale": sc, "presenter": pr,
         "files": {"f2": "frames/f2", "f5": "frames/f5", "f5_ranges": [[round(a, 2), round(b, 2)] for a, b in ranges],
                   "sheets": [_rel(job, p) for p in sh], "cuts": "ref/cuts.txt",
                   "words": "ref/words.json" if words else "", "transcript": "ref/transcript.txt" if words else "",
                   "text_zones": "sheets/text_zones.jpg" if tz.get("sheet") else ""}}
    if tz.get("sheet"):
        tz["sheet"] = "sheets/text_zones.jpg"
    m["summary"] = _summary(inf, m)
    m["secs"] = round(time.time() - t_start, 1)
    write_json(out_p, m)
    report(job, 1.0, f"Measured in {m['secs']:.0f} s — {cs['n']} transitions, "
                     + (f"{ws['wpm']} wpm, " if ws.get("n") else "no narration found, ") +
                     f"{len(sh)} sheets")
    return m


def _secs(v) -> float:
    try:
        parts = [float(x) for x in str(v).split(":")]
    except ValueError:
        return 0.0
    s = 0.0
    for p in parts:
        s = s * 60 + p
    return s


def measure_remote(job: Job, inf: dict) -> dict:
    """Remote jobs (YouTube refused the download): the numbers the watch log carries (shots, their lengths and kinds,
    devices), YouTube's captions when they still come, and a sheet of the thumbnail frames."""
    try:
        logs = json.loads((job.dir / "ref" / "remote_watch.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logs = []
    shots = [s for lg in logs for s in ((lg.get("log") or {}).get("shots") or []) if isinstance(s, dict)]
    lens = sorted(float(s.get("len_s") or 0) for s in shots if isinstance(s.get("len_s"), (int, float)) and s["len_s"] > 0)
    kinds = {}
    for s in shots:
        kinds[str(s.get("kind") or "other")] = kinds.get(str(s.get("kind") or "other"), 0) + 1
    watched = sum(max(0.0, _secs(lg["span"][1]) - _secs(lg["span"][0])) for lg in logs if lg.get("span"))
    thumbs = sorted((job.dir / "ref" / "ref_frames").glob("yt_*.jpg"))
    sh = make_sheet([(p.stem.replace("yt_", ""), p) for p in thumbs], job.dir / "sheets" / "remote_thumbs.jpg",
                    cols=2, width=640, label="YouTube's thumbnail + its frames at 25/50/75 % (no download)")
    words = youtube_words(job, inf)
    if words:
        (job.dir / "ref" / "transcript.txt").write_text("\n".join(transcript_lines(words)) + "\n", encoding="utf-8")
    wins = inf.get("windows") or [[0.0, float(inf.get("duration") or 180)]]
    ws = {**word_stats(words, wins), "source": "youtube_captions" if words else "none"}
    m = {"version": VERSION, "made": round(time.time(), 1), "remote": True,
         "video": {"duration": inf.get("duration"), "windows": wins, "analysed_s": round(watched, 1)},
         "cuts": {"n_logged": len(shots), "median_shot_s": lens[len(lens) // 2] if lens else None,
                  "per_min": round(len(shots) / max(1e-6, watched / 60), 1) if watched else None, "kinds": kinds},
         "devices": [d for lg in logs for d in ((lg.get("log") or {}).get("devices") or [])][:40],
         "words": ws, "files": {"sheets": [_rel(job, sh)] if sh else [], "watch": "ref/remote_watch.md",
                                "words": "ref/words.json" if words else ""}}
    m["summary"] = (f"Watched remotely by a video model (YouTube refused the download): {len(shots)} shots logged over "
                    f"{mmss(watched)}, median shot {m['cuts']['median_shot_s']} s, {len(m['devices'])} graphic devices "
                    f"logged. Lower fidelity: no frames, no exact colours or timings."
                    + (f" Voice {ws.get('wpm')} wpm (YouTube captions)." if ws.get("n") else ""))
    cov = inf.get("remote_coverage") or {}
    if cov:
        m["video"]["coverage"] = cov
        if cov.get("partial"):
            m["summary"] += (f" PARTIAL: {mmss(cov.get('watched_s') or 0)} of the planned {mmss(cov.get('planned_s') or 0)}"
                             f" watched; not watched " + ", ".join(f"{mmss(a)}-{mmss(b)}" for a, b in cov.get("missing") or [])
                             + " — rules from the watched windows only.")
    write_json(job.dir / "measure.json", m)
    report(job, 1.0, "Measured from the remote watch log (lower fidelity)")
    return m


def cleanup(job: Job, keep_sheets: bool = True) -> float:
    """Free the disk once a job is finished: the frames (f2, f5, overview stills) and the WAV; the sheets stay for
    the job page unless keep_sheets=False. Returns the MB freed."""
    freed = 0
    targets = [job.dir / "frames", job.dir / "ref" / "audio.wav"] + ([] if keep_sheets else [job.dir / "sheets"])
    for t in targets:
        if t.is_dir():
            freed += sum(f.stat().st_size for f in t.rglob("*") if f.is_file())
            shutil.rmtree(t, ignore_errors=True)
        elif t.exists():
            freed += t.stat().st_size
            t.unlink()
    return round(freed / 1e6, 1)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "_whisper":
        sys.exit(_whisper_main(sys.argv[2]))
    print(__doc__)
    sys.exit(2)
