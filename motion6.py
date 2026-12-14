"""motion6.py — engine v6 ALWAYS-MOVING rule (Robin 2026-10-14: "boring, it must be EPIC, constant movement").

Law (EDIT_GRAMMAR §7.2 "every shot moves unless it is a suspense lock", §16 hold rule, tightened by Robin): nothing that
stays on screen may hold static > 1.5 s. A still / document / card / held last frame gets a DESIGNED move by class:
photo = Ken Burns push 6-10 % + lateral drift, document = push + slight rotation + drift, card = plate creep (push
4-5 % + drift), held frame = push + drift. Curve = drift-under-narration, near-linear with an eased middle that never
stops (velocity >= 0.7x average everywhere), so no start/stop is ever seen (§7.3). Sub-pixel perspective, never
zoompan (it shakes slow moves: memory ffmpeg-zoompan-jitter).

    static_runs(mp4)                       -> [(t0, t1)] frozen spans >= 1.5 s (blurred frame diff per 0.5 s)
    move_vf(cls, idx, n)                   -> the perspective filter of one designed move over n frames
    ensure(seg, kind, src, dur, idx)       -> re-encodes a rendered segment with its move when it has a frozen span
    wrap(one, plan, job, style)            -> make_video hook (look.v6.motion): _render_astro_segments' slot renderer
    python3 motion6.py scan VIDEO          -> frozen spans (QC);  strip VIDEO T OUT.jpg -> 5 frames 0.1 s apart
OPT-IN (ENGINE_V6 safety rule): only the hook in make_video calls it, for a style with look.v6 true / {"motion": ...}.

Idempotent (2026-10-16, the Hamhung "number drifts out of frame"): a moved segment's unmoved original is kept in
segments/.m6src/<sha of the moved file>.mp4, so ensure() on a segment it moved before (self-review deletes seg_NNN.m6
and asks again; the timeline renumbers segments) derives the move from the original again — the same move gives the
same file, never a second push and drift on top. The content box is the union over frames across the whole slot (the
last 10 % included), and a card never loses its content to a move (a full-bleed box = the title-safe area; no fitting
move = the frame holds); docgfx's own cards (motion/doc_*) are cards, no longer pages that turn.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

FPS, W, H = 30, 1920, 1080
AW, AH = 320, 180            # analysis size: area-averaged (kills film grain / kit grain), gray
LAG = 15                     # frames: "frame diff per 0.5 s" (EDIT_GRAMMAR §16)
THR = 0.20                   # motion index below this = frozen (< ~0.6 %/s push; graphics creep 0.8 %/s passes; LOG 02)
MAX_STATIC = 1.5             # Robin's rule: no element static longer than this
EDGE_STATIC = 0.7            # a frozen span touching a slot's start / end (it continues across the cut)
BUSY = 0.8                   # nearest-frame change / gradient above this = shake or strobe (heavy grain <= 0.48)


def _probe_dur(p) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def frames_gray(video, t0: float = 0.0, t1: float = None, fps: int = FPS):
    """Decoded frames as a (n, AH, AW) float32 array (area-scaled gray, a light blur on top)."""
    import numpy as np
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}"] + (["-t", f"{t1 - t0:.3f}"] if t1 else []) + \
          ["-i", str(video), "-vf", f"fps={fps},scale={AW}:{AH}:flags=area,gblur=sigma=0.8,format=gray",
           "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    n = len(raw) // (AW * AH)
    return np.frombuffer(raw[:n * AW * AH], dtype=np.uint8).reshape(n, AH, AW).astype("float32")


def _frame_stream(video, t0: float = 0.0, t1: float = None, fps: int = FPS):
    """The same frames as frames_gray, one at a time (uint8): memory stays at a few frames for any length (a 40-min
    final would be 4 GB as one array)."""
    import numpy as np
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}"] + (["-t", f"{t1 - t0:.3f}"] if t1 else []) + \
          ["-i", str(video), "-vf", f"fps={fps},scale={AW}:{AH}:flags=area,gblur=sigma=0.8,format=gray",
           "-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = AW * AH
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield np.frombuffer(b, dtype=np.uint8).reshape(AH, AW)
    finally:
        p.stdout.close()
        p.wait()


def motion_index(frames) -> list:
    """Motion index per frame (any iterable of gray frames), on z-scored frames: (far - near) / mean spatial gradient,
    far = nearest frame at lags 13-17, near = nearest at lags 1-3 (LOG 02/07).
    * z-scoring: a strobe / flicker grade (brightness + contrast toggles, newsreel flicker) is not motion;
    * nearest SAME-STATE frame per lag band: a strobe toggling a crushed grade every 2-3 f (P1 'still') is spatially
      static and reads static, a push under it reads as the push; subtracting 'near' cancels grain / codec noise
      (same at any lag, motion grows with the lag); the gradient makes it texture-free (~0.06-0.09 per 0.3 %/s
      push, ~0.28-0.35 per 1 %/s);
    * a frame whose nearest neighbour already differs (near / gradient > BUSY) is shaking / strobing: never frozen.
    0 for the first LAG + 2 frames (unknown)."""
    import numpy as np
    from collections import deque
    buf, d = deque(maxlen=LAG + 3), []
    for i, f in enumerate(frames):
        a = np.asarray(f, dtype="float32")
        a = (a - a.mean()) / max(float(a.std()), 4.0) * 40.0
        if i >= LAG + 2:
            prev = list(buf)                                  # prev[-k] = frame i - k
            g = max((np.abs(np.diff(a, axis=1)).mean() + np.abs(np.diff(a, axis=0)).mean()) / 2, 0.5)
            far = min(np.abs(a - prev[-k]).mean() for k in range(LAG - 2, LAG + 3))
            near = min(np.abs(a - prev[-k]).mean() for k in (1, 2, 3))
            v = float((far - near) / g)
            d.append(max(v, 9.0) if near / g > BUSY else v)
        else:
            d.append(0.0)
        buf.append(a)
    return d


def diff_curve(fr) -> list:
    """motion_index over an array of frames (frames_gray)."""
    return motion_index(iter(fr))


def _runs(d: list, min_s: float, thr: float, t0: float = 0.0) -> list:
    """Frozen spans from a motion-index curve. A frame i is 'frozen' when it equals the frame 0.5 s before it; the span
    [i-LAG, i] is then still, so runs are widened by LAG frames at their head; widened runs that touch are one."""
    still = [i >= LAG + 2 and d[i] < thr for i in range(len(d))]
    raw, i = [], 0
    while i < len(still):
        if not still[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(still) and still[j + 1]:
            j += 1
        a, b = (i - LAG) / FPS, (j + 1) / FPS
        if raw and a <= raw[-1][1] + 1e-6:
            raw[-1][1] = b
        else:
            raw.append([a, b])
        i = j + 1
    return [(round(t0 + a, 2), round(t0 + b, 2)) for a, b in raw if b - a > min_s]


def static_runs(video, min_s: float = MAX_STATIC, thr: float = THR, t0: float = 0.0, t1: float = None, fr=None) -> list:
    """Frozen spans (seconds from the video start) longer than min_s; streamed (any length) unless frames are given."""
    d = diff_curve(fr) if fr is not None else motion_index(_frame_stream(video, t0, t1))
    return _runs(d, min_s, thr, t0)


# ── designed moves ──────────────────────────────────────────────────────────────────────────────────────────────────
# class -> (push %/s, push min, push max, drift %W/s, drift max, rotation deg start -> end)
MOVES = {
    "photo": (0.020, 0.05, 0.12, 0.006, 0.060, (0.0, 0.0)),        # hero photo +3.7 %/s .. long hold creep (§7.2)
    "document": (0.015, 0.04, 0.10, 0.005, 0.040, (0.9, -0.4)),    # doc 1.2-3 %/s + a slight turn of the page
    "card": (0.012, 0.04, 0.07, 0.004, 0.030, (0.0, 0.0)),         # graphics on a plate: creep, content does the rest
    "held": (0.018, 0.05, 0.10, 0.005, 0.050, (0.0, 0.0)),         # a footage tail / scene held on its last frame
}
EASE = "(0.7*P+0.3*P*P*(3-2*P))"     # near-linear drift curve with an eased middle: never starts, never stops


def content_box(gray) -> tuple:
    """Where the composition's detail sits (fractions x0, y0, x1, y1): strong edges, 2nd-98th percentile. Labels and
    cards near an edge must stay in frame while the camera moves (Cooper photofx: the caption card sat at 0.98 W)."""
    import numpy as np
    g = np.maximum(np.abs(np.diff(gray, axis=1))[:-1, :], np.abs(np.diff(gray, axis=0))[:, :-1])
    ys, xs = np.nonzero(g > 20)
    if len(xs) < 40:
        return None
    h, w = gray.shape
    return (float(np.percentile(xs, 2)) / w, float(np.percentile(ys, 2)) / h,
            float(np.percentile(xs, 98) + 1) / w, float(np.percentile(ys, 98) + 1) / h)


def _margins(box, m=0.025) -> tuple:
    """Per-side safety margin: 2.5 % of the frame, less where the composition already runs near the edge."""
    return (min(m, box[0] * 0.5), min(m, box[1] * 0.5), min(m, (1 - box[2]) * 0.5), min(m, (1 - box[3]) * 0.5))


def _interval(z, th, box) -> tuple:
    """Where the window centre may sit at zoom z: frame covered (rotation included), content box inside."""
    c, s = math.cos(th), math.sin(th)
    ex, ey = 0.5 / z * (c + H / W * s), 0.5 / z * (c + W / H * s)
    lx, hx, ly, hy = ex, 1 - ex, ey, 1 - ey
    if box:
        ix, iy = 0.5 / z * (c - H / W * s), 0.5 / z * (c - W / H * s)
        ml, mt, mr, mb = _margins(box)
        lx, hx = max(lx, box[2] + mr - ix), min(hx, box[0] - ml + ix)
        ly, hy = max(ly, box[3] + mb - iy), min(hy, box[1] - mt + iy)
    return lx, hx, ly, hy


def _fits(z, cx, cy, th, box) -> bool:
    lx, hx, ly, hy = _interval(z, th, box)
    return lx - 1e-4 <= cx <= hx + 1e-4 and ly - 1e-4 <= cy <= hy + 1e-4


SAFE = (0.035, 0.035, 0.965, 0.965)   # the title-safe area: what a card keeps in frame when its box reads full-bleed


def _full_bleed(box) -> bool:
    return (box[2] - box[0]) * (box[3] - box[1]) > 0.8 or \
        (box[0] < 0.04) + (box[1] < 0.04) + (box[2] > 0.96) + (box[3] > 0.96) >= 3


def plan_move(cls: str, idx: int, dur: float, box=None) -> dict:
    """The numbers of one move: absolute zoom z0 -> z1, centre offset dx/dy (px), rotation r0 -> r1 (rad). Each end of
    the move sits where it may (frame covered, the content box in view) as close as it can to the box centre +- half
    the drift; push and drift shrink by 0.8 per try until all 11 sampled frames fit. A photo / held frame whose box
    fills the frame is full-bleed (cropping allowed), and one whose box no move can keep crops plate as any push would.
    A card never loses its content (Hamhung 10-16: a number card's figure drifted out of frame): a box that reads
    full-bleed (a textured plate) keeps the title-safe area SAFE in view, and when no move keeps the box the frame
    holds (push 0). A page (document) moves as before: its push may crop the paper's margins."""
    rate, lo, hi, drate, dmax, rot = MOVES.get(cls, MOVES["photo"])
    keep = cls == "card"
    push = min(hi, max(lo, rate * dur))
    drift = min(dmax, max(drate * dur, 0.008))
    sgn = 1 if idx % 2 == 0 else -1               # alternate: in + right, out + left, in + right ...
    r0, r1 = (math.radians(rot[0]), math.radians(rot[1])) if sgn > 0 else (math.radians(rot[1]), math.radians(rot[0]))
    th = max(abs(r0), abs(r1))
    if box and _full_bleed(box):
        box = SAFE if keep else None              # full-bleed picture (detail on 3 edges): no composition to protect
    fx, fy = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else (0.5, 0.5)
    base = max(math.cos(th) + H / W * math.sin(th), math.cos(th) + W / H * math.sin(th)) * 1.002
    for _ in range(16):
        z0, z1 = (base, base * (1 + push)) if sgn > 0 else (base * (1 + push), base)
        ends = []
        for zz, d in ((z0, -sgn * drift / 2), (z1, sgn * drift / 2)):
            lx, hx, ly, hy = _interval(zz, th, box)
            ends.append((min(hx, max(lx, fx + d)), min(hy, max(ly, fy - 0.15 * d))))
        (cx0, cy0), (cx1, cy1) = ends
        if all(_fits(z0 + (z1 - z0) * e, cx0 + (cx1 - cx0) * e, cy0 + (cy1 - cy0) * e, abs(r0 + (r1 - r0) * e), box)
               for e in (0.7 * p + 0.3 * p * p * (3 - 2 * p) for p in (k / 10 for k in range(11)))):
            break
        push, drift = push * 0.8, drift * 0.8
    else:
        if box and not keep:
            return plan_move(cls, idx, dur, None)
        if box:                                   # no move keeps a card's content in frame: it holds
            base = 1.0
            z0 = z1 = base
            cx0 = cx1 = cy0 = cy1 = 0.5
            r0 = r1 = 0.0
            push = 0.0
    return {"cls": cls, "z0": z0, "z1": z1, "dx0": (cx0 - 0.5) * W, "dx1": (cx1 - 0.5) * W, "dy0": (cy0 - 0.5) * H,
            "dy1": (cy1 - 0.5) * H, "r0": r0, "r1": r1, "push": push, "drift_px": math.hypot((cx1 - cx0) * W, (cy1 - cy0) * H),
            "base": base, "box": [round(b, 3) for b in box] if box else None}


def move_vf(cls: str, idx: int, n: int, dur: float = None, box=None, wins=None, m: dict = None) -> str:
    """ffmpeg perspective (sense=source, cubic, eval=frame = sub-pixel) for the move over exactly n frames. No commas
    inside the expressions (on <= n-1 because the caller writes exactly n frames; clip(x,0,1) is written
    (|x| - |x-1| + 1) / 2), so no filtergraph escaping. `wins` = [(f0, f1)] frame windows: the move advances only
    inside them (smoothstep each, 1/K of the move per window) — a long designed shot that rests twice gets two short
    moves at a visible speed instead of one creep over the whole shot. `m`: a plan_move() already made for it."""
    m = m or plan_move(cls, idx, dur if dur is not None else n / FPS, box)
    if wins:
        terms = []
        for f0, f1 in wins:
            c = f"((abs((on-{f0})/{max(1, f1 - f0)})-abs((on-{f0})/{max(1, f1 - f0)}-1)+1)/2)"
            terms.append(f"({c}*{c}*(3-2*{c}))")
        e = f"(({'+'.join(terms)})/{len(terms)})"
    else:
        P = f"(on/{max(1, n - 1)})"
        e = EASE.replace("P", P)
    z = f"({m['z0']:.6f}+({m['z1'] - m['z0']:.6f})*{e})"
    cx = f"(W/2+({m['dx0']:.3f})+({m['dx1'] - m['dx0']:.3f})*{e})"
    cy = f"(H/2+({m['dy0']:.3f})+({m['dy1'] - m['dy0']:.3f})*{e})"
    th = f"(({m['r0']:.6f})+({m['r1'] - m['r0']:.6f})*{e})"
    hw, hh = f"(W/(2*{z}))", f"(H/(2*{z}))"

    def corner(sx, sy):
        x = f"{cx}+({sx})*{hw}*cos({th})-({sy})*{hh}*sin({th})"
        y = f"{cy}+({sx})*{hw}*sin({th})+({sy})*{hh}*cos({th})"
        return x, y
    pts = [corner(-1, -1), corner(1, -1), corner(-1, 1), corner(1, 1)]
    args = ":".join(f"x{k}='{x}':y{k}='{y}'" for k, (x, y) in enumerate(pts))
    return f"perspective={args}:interpolation=cubic:sense=source:eval=frame"


def classify(kind: str, path) -> str:
    """The element class of one timeline slot (make_video plan kinds: photo, video, motion, card/slit/hl, mindmap)."""
    name = Path(str(path)).name.lower()
    parent = Path(str(path)).parent.name.lower()
    if kind == "photo" or parent == "photofx" or name.startswith(("objects_", "spot", "photo")):
        return "photo"
    if parent == "motion" and name.startswith("doc_"):
        return "card"           # docgfx's own cards (doc_NN_number, doc_h…_dateline): type on a plate, no page turn
    if kind in ("hl", "slit") or parent == "headlines" or name.startswith(("press_", "cap_", "doc_", "page_")):
        return "document"
    if kind in ("card", "mindmap") or name.startswith(("kit_", "card_", "num", "map")) or parent in ("maps", "motion"):
        return "card"
    return "held"


# ── the segment pass ────────────────────────────────────────────────────────────────────────────────────────────────
def _nframes(p) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().strip(","))
    except ValueError:
        return 0


def _stamp(seg: Path) -> str:
    st = seg.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


SRC_DIR = ".m6src"              # segments/.m6src/<sha of a moved segment>.mp4 (+ .json): that segment as rendered
BOX_AT = (0.08, 0.3, 0.5, 0.7, 0.93)   # where the content box is measured, in fractions of the slot (last 10 % too)


def _sha(p) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:24]


def _gray_at(video, t: float):
    fr = frames_gray(video, max(0.0, t), max(0.0, t) + 0.05)
    return fr[0] if len(fr) else None


def safe_box(video, end: float, runs: list) -> tuple:
    """(box, flat) of a slot: box = the content box as the UNION over frames across the whole slot (BOX_AT) — a figure
    or a label that arrives after a lead hold, or late in a held card, stays in frame too (one frame in the middle of
    the first frozen span saw the plate before the number, Hamhung 10-16); flat = the frozen spans show one flat
    colour (a black breath, an empty plate): nothing to move."""
    boxes = []
    for f in BOX_AT:
        g = _gray_at(video, max(0.0, min(end - 0.06, end * f)))
        if g is not None and float(g.std()) >= 3.0:
            b = content_box(g)
            if b:
                boxes.append(b)
    seen = [g for g in (_gray_at(video, (a + b) / 2) for a, b in runs[:4]) if g is not None]
    box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
           max(b[3] for b in boxes)) if boxes else None
    return box, bool(seen) and all(float(g.std()) < 3.0 for g in seen)


def _segkey_on() -> bool:
    """FRONTIER_FAST_SEGKEY (default on): a segment moved before keeps the side of its move when its slot number
    changed (make_video / timeline: the segment cache survives a renumbered plan)."""
    return (os.environ.get("FRONTIER_FAST_SEGKEY") or "1").strip().lower() not in ("0", "false", "no", "off")


def ensure(seg, kind: str, src, dur: float, idx: int, log=print, max_static: float = MAX_STATIC,
           side: int = None) -> dict:
    """A rendered segment with a frozen span > max_static gets its designed move (the whole slot, so the move is
    already running when the shot arrives and still running when it leaves). Writes seg_NNN.m6 (what was done) and
    skips an unchanged segment it has seen. Idempotent: the segment as rendered is kept in segments/.m6src/ under the
    moved file's sha, so a segment moved before (self-review deletes seg_NNN.m6 and asks again; the timeline renumbers
    segments) is moved again FROM that original — the same move leaves the file byte-identical, a different move
    replaces it, a move is never laid on a move. Returns the report ("again": the segment had been moved before).
    FRONTIER_FAST_SEGKEY (10-23): the side of the move (in + right / out + left, idx % 2) of a segment moved before is
    the one it got then (rep "par"; before it the slot number of that move), not its slot number now — a slot put in
    earlier no longer flips every later move and re-encodes it; a new segment takes `side` (wrap: the other side from
    the slot before it, _sides). =0: the slot number, as before, and no "par" in the record."""
    seg = Path(seg)
    st = seg.with_suffix(".m6")
    try:
        old = json.loads(st.read_text(encoding="utf-8"))
        if old.get("stamp") == _stamp(seg):
            return old
    except (OSError, ValueError):
        pass
    store = seg.parent / SRC_DIR
    orig = store / f"{_sha(seg)}.mp4"
    again = orig.is_file()
    base = orig if again else seg                   # the segment as rendered, never the moved one
    try:
        meta = json.loads(orig.with_suffix(".json").read_text(encoding="utf-8")) if again else {}
    except (OSError, ValueError):
        meta = {}
    par = idx if side is None else int(side)        # the side of the move: the slot number (as before) ...
    if again and _segkey_on() and isinstance(meta.get("rep"), dict):
        pv = meta["rep"].get("par", meta["rep"].get("idx"))
        if isinstance(pv, int) and not isinstance(pv, bool):
            par = pv                                # ... or the side this very segment was moved to before
    d = motion_index(_frame_stream(base))
    # a frozen head / tail joins the neighbour's (P6 jfk: the end of one still + the start of the next = 1.6 s frozen
    # across the cut): at the slot's edges 0.7 s already counts
    end = len(d) / FPS
    runs = [r for r in _runs(d, EDGE_STATIC, THR) if r[1] - r[0] > max_static or r[0] <= 0.6 or r[1] >= end - 0.05]
    rep = {"idx": idx, **({"par": par % 2} if _segkey_on() else {}), "kind": kind, "src": Path(str(src)).name,
           "frozen": runs, "moved": False}
    vf, m, n, cls = "", None, 0, ""
    if runs:
        n = _nframes(base)
        cls = classify(kind, src)
        box, flat = safe_box(base, end, runs)
        if flat:                                    # a flat frame (black breath, empty plate): nothing to move
            rep["flat"] = True
            n = 0
        wins, mdur = None, n / FPS
        if end > 6.0:                                # a long shot that rests: moves inside the rests only (merged)
            ws = []
            for a, b in runs:
                w = [max(0.0, a - 0.4), min(end, b + 0.4)]
                if ws and w[0] <= ws[-1][1]:
                    ws[-1][1] = max(ws[-1][1], w[1])
                else:
                    ws.append(w)
            if sum(b - a for a, b in ws) <= 0.7 * end:
                wins = [(round(a * FPS), round(b * FPS)) for a, b in ws]
                mdur = sum(b - a for a, b in ws)
                rep["windows"] = [[round(a, 2), round(b, 2)] for a, b in ws]
        if n > 1:
            m = plan_move(cls, par, mdur, box)
            if m["push"] <= 0 and m["drift_px"] < 0.5:  # no move keeps this card's content in frame
                rep["held"] = True
                n = 0
            else:
                vf = move_vf(cls, par, n, mdur, box, wins, m=m) + ",format=yuv420p"
    if vf and again and meta.get("vf") == vf and isinstance(meta.get("rep"), dict):
        rep = dict(meta["rep"], idx=idx, again=True, same=True)   # this very move is on it already: nothing redone
        log(f"  motion6: slot {idx} ({rep.get('src')}) already carries its move — derived from the segment as "
            f"rendered, nothing stacked")
    elif vf:
        tmp = seg.with_name(seg.stem + ".m6.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(base), "-vf", vf, "-frames:v", str(n), "-an",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
                        "-color_range", "tv", "-r", str(FPS), str(tmp)], check=True, capture_output=True)
        if _nframes(tmp) != n:                      # a short write exits 0 too (memory: concat-exits-zero-truncated)
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"motion6: slot {idx} re-encode lost frames")
        store.mkdir(parents=True, exist_ok=True)
        keep = store / f"{_sha(tmp)}.mp4"
        if again:
            if keep != orig:                        # a changed move: its original now answers to the new file
                orig.with_suffix(".json").unlink(missing_ok=True)
                os.replace(orig, keep)
        else:
            os.replace(seg, keep)                   # the segment as rendered, kept under the moved file's sha
        os.replace(tmp, seg)
        rep.update(moved=True, cls=cls, push=round(m["push"], 3), drift_px=round(m["drift_px"], 1), box=m["box"],
                   rot_deg=[round(math.degrees(m["r0"]), 2), round(math.degrees(m["r1"]), 2)],
                   after=static_runs(seg, min_s=max_static))
        if again:
            rep["again"] = True
        keep.with_suffix(".json").write_text(json.dumps({"vf": vf, "rep": rep}), encoding="utf-8")
        log(f"  motion6: slot {idx} ({rep['src']}, {cls}) frozen {runs} -> designed move "
            f"push {rep['push']:.0%} drift {rep['drift_px']:.0f}px; left frozen: {rep['after'] or 'none'}"
            + (" (made again from the segment as rendered)" if again else ""))
    elif again:                                     # the segment as rendered needs no move now: it comes back as it was
        orig.with_suffix(".json").unlink(missing_ok=True)
        os.replace(orig, seg)
        rep["restored"] = True
    rep["stamp"] = _stamp(seg)
    st.write_text(json.dumps(rep), encoding="utf-8")
    return rep


def _sides(plan: list, job) -> list:
    """FRONTIER_FAST_SEGKEY: the side of each slot's move, read once before the pool starts — a slot whose segment
    carries a record (seg_NNN.m6, moved with it by timeline._reconcile_segments) keeps the side it was given; any
    other slot takes the other side from the slot before it. With no records (a first render) or none renumbered this
    is idx % 2 exactly; after a renumbering a run of new slots alternates from its kept neighbour before it (it can
    still end on the side of its kept neighbour after it — two sides, both neighbours fixed — once at most a run)."""
    seg_dir, out, last = Path(job) / "segments", [], None
    for i in range(len(plan)):
        k = None
        try:
            rep = json.loads((seg_dir / f"seg_{i:03d}.m6").read_text(encoding="utf-8"))
            pv = rep.get("par", rep.get("idx"))
            if isinstance(pv, int) and not isinstance(pv, bool):
                k = pv % 2
        except (OSError, ValueError, AttributeError):
            pass
        if k is None:
            k = (1 - last) if last is not None else i % 2
        out.append(k)
        last = k
    return out


def wrap(one, plan: list, job, style: str, log=print):
    """make_video hook: wraps _render_astro_segments' one(idx, entry) -> seg so every finished slot passes ensure().
    Any failure keeps the slot exactly as rendered (logged once per slot)."""
    try:
        sides = _sides(plan, job) if _segkey_on() else None
    except Exception:                                            # noqa: BLE001 - the slot number, as before
        sides = None

    def one6(idx, entry):
        seg = one(idx, entry)
        try:
            kind, path, _leak, dur = entry
            if seg is not None and Path(seg).exists():
                ensure(seg, kind, path, float(dur), idx, log=log,
                       side=sides[idx] if sides is not None and 0 <= idx < len(sides) else None)
        except Exception as e:                                   # noqa: BLE001 - the slot stays as rendered
            log(f"  motion6: slot {idx} kept as rendered — {type(e).__name__}: {str(e)[:120]}")
        return seg
    return one6


def enabled(look: dict) -> bool:
    """look.v6 true / {"motion": ...} / {"all": true} (same switch shape as make_video._v6_on)."""
    v = (look or {}).get("v6")
    return v is True or (isinstance(v, dict) and bool(v.get("motion") or v.get("all")))


# ── proof: motion strips (5 frames 0.1 s apart + |frame - first frame| x4 under each) ───────────────────────────────
def strip(video, t: float, out=None, label: str = "", n: int = 5, step: float = 0.1, cell=(384, 216)):
    """One strip image (PIL) of n frames step s apart from t; the row below shows what moved since the first frame."""
    import numpy as np
    from PIL import Image, ImageDraw
    cw, ch = cell
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-vf",
                          f"fps={FPS},scale={cw}:{ch}:flags=area,format=rgb24", "-frames:v", str(int(round(step * FPS)) * (n - 1) + 1),
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    k = int(round(step * FPS))
    fr = np.frombuffer(raw, dtype=np.uint8).reshape(-1, ch, cw, 3)[::k][:n]
    im = Image.new("RGB", (cw * n + 4 * (n - 1), ch * 2 + 52), (14, 14, 16))
    d = ImageDraw.Draw(im)
    for i, f in enumerate(fr):
        x = i * (cw + 4)
        im.paste(Image.fromarray(f), (x, 48))
        diff = np.clip(np.abs(f.astype("int16") - fr[0].astype("int16")).mean(axis=2) * 4, 0, 255).astype("uint8")
        im.paste(Image.fromarray(diff).convert("RGB"), (x, 48 + ch))
        d.text((x + 6, 28), f"{t + i * step:.1f}s", fill=(230, 230, 230))
    if label:
        d.text((6, 6), label, fill=(242, 208, 39))
    if out:
        im.save(out, quality=90)
    return im


def before_after(before, after, t: float, out, t_after: float = None, note: str = ""):
    """Two strips stacked (BEFORE over AFTER) with each video's motion index over the strip's 0.4 s."""
    from PIL import Image
    ta = t if t_after is None else t_after

    def idx_of(v, tt):
        fr = frames_gray(v, max(0.0, tt - 0.5), tt + 0.45)
        d = diff_curve(fr)[LAG + 2:]
        return min(d) if d else 0.0
    a = strip(before, t, label=f"BEFORE  motion index min {idx_of(before, t):.2f} (frozen < {THR}) {note}")
    b = strip(after, ta, label=f"AFTER   motion index min {idx_of(after, ta):.2f}")
    im = Image.new("RGB", (a.width, a.height + b.height + 8), (40, 40, 44))
    im.paste(a, (0, 0))
    im.paste(b, (0, a.height + 8))
    im.save(out, quality=90)
    return out


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(__doc__)
        return 2
    if a[0] == "scan":
        for v in a[1:]:
            print(v, json.dumps(static_runs(v)))
    elif a[0] == "strip":
        strip(a[1], float(a[2]), a[3])
    elif a[0] == "pair":                       # pair BEFORE AFTER T OUT [T_AFTER]
        before_after(a[1], a[2], float(a[3]), a[4], float(a[5]) if len(a) > 5 else None)
    elif a[0] == "move":                       # move CLS IDX SECONDS -> the numbers + the filter
        m = plan_move(a[1], int(a[2]), float(a[3]), [float(x) for x in a[4].split(",")] if len(a) > 4 else None)
        print(json.dumps(m, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
