"""sr_signals.py — the pixel signals of a finished film in ONE streaming decode (selfreview's cheap first look).

Per frame (320x180 area-scaled gray + light blur, the motion6 analysis picture): mean, std, the 1-frame diff, the
diff to the frame before the previous one (a frame that differs from both neighbours while they match = a flash /
glitch frame), and motion6's texture-free motion index over the picture above the caption band (a frozen picture
under changing captions is still frozen). Memory is a ring of 16 frames, so a 30-min film is fine.

    scan(video) -> {"fps", "n", "dur", "black": [[t0,t1]], "blank": [[t0,t1,mean]], "static": [[t0,t1,"frozen"|"slow"]],
                    "glitch": [[t, frames]], "flash": [[t0, t1, changes]], "cuts": [t], "seconds"}

FRONTIER_FAST_SR_INCSIG=1 (S4-6b, 10-23, default off until measured on 3 films): scan(video, cache=...) keeps the
per-frame numbers of a joined picture (_visual.mp4) next to the segments it is joined from (_visual.parts.json). The next
look after a repair decodes only the segments rendered again plus LAG frames before each segment whose neighbour
changed (the numbers of a frame look 15 frames back); every other frame's numbers come from the last look, because an
unchanged segment is the same file, stream-copied into the join. The spans are worked out from the numbers exactly as
after a full decode. Each decoded window is checked against the kept numbers where they overlap; any doubt (another
picture, a record that does not fit, a mismatch) is a full decode, as before. Concorde 10-22: 30.9 s for round 2's look.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from collections import deque
from pathlib import Path

FPS = 30
AW, AH = 320, 180
LAG = 15                  # motion6: frame diff per 0.5 s
STATIC_THR = 0.20         # motion6.THR: motion index below this = frozen
STATIC_MIN = 1.5          # Robin's rule: nothing static longer than 1.5 s
TOP = int(AH * 0.76)      # the caption band (bottom 24 %) is left out of the motion index
BLACK_MEAN, BLACK_STD = 14.0, 9.0
BLANK_STD = 5.0           # a flat frame of any colour (white-out, empty plate)
CUT = 16.0                # mean |diff| (0-255) of a hard cut on the analysis picture
GLITCH = 22.0             # both sides of a flash frame differ at least this much...
RETURN = 0.40             # ...while the frames around it differ less than this share of it
AHEAD = 2                 # S4-6b: frames before a join that may show the next segment (the fps conform's rounding)


def _runs(flags: list, min_n: int) -> list:
    out, i, n = [], 0, len(flags)
    while i < n:
        if not flags[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and flags[j + 1]:
            j += 1
        if j - i + 1 >= min_n:
            out.append((i, j + 1))
        i = j + 1
    return out


def incsig_on() -> bool:
    return (os.environ.get("FRONTIER_FAST_SR_INCSIG") or "0").strip().lower() in ("1", "true", "yes", "on")


def _decode(video, fps: int, start: int = 0, count: int = None) -> tuple:
    """(mean, std, d1, d2, mot) per frame of `video` from frame `start` (count frames, None = to the end); the ring
    starts empty at `start`, so a window's first LAG frames are only right at the film's own start."""
    import numpy as np
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{(start - 0.5) / fps:.4f}"] if start > 0 else []) + \
          ["-i", str(video), "-an", "-vf", f"fps={fps},scale={AW}:{AH}:flags=area,gblur=sigma=0.8,format=gray"] + \
          (["-frames:v", str(int(count))] if count is not None else []) + ["-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=AW * AH * 64)
    size = AW * AH
    ring = deque(maxlen=LAG + 1)
    mean, std, d1, d2, mot = [], [], [], [], []
    try:
        while True:
            raw = p.stdout.read(size)
            if not raw or len(raw) < size:
                break
            f = np.frombuffer(raw, dtype=np.uint8).reshape(AH, AW).astype("float32")
            mean.append(float(f.mean()))
            std.append(float(f.std()))
            if ring:
                prev = ring[-1]
                d1.append(float(np.abs(f - prev).mean()))
                d2.append(float(np.abs(f - ring[-2]).mean()) if len(ring) >= 2 else 0.0)
            else:
                d1.append(0.0)
                d2.append(0.0)
            if len(ring) >= LAG:
                a, old, prev = f[:TOP], ring[-LAG][:TOP], ring[-1][:TOP]
                g = (np.abs(np.diff(a, axis=1)).mean() + np.abs(np.diff(a, axis=0)).mean()) / 2
                m = np.abs(a - old).mean() - np.abs(a - prev).mean()
                mot.append(float(m / max(g, 0.5)))
            else:
                mot.append(None)
            ring.append(f)
    finally:
        p.stdout.close()
        p.wait()
    return mean, std, d1, d2, mot


def _parts_of(video, parts_file) -> list:
    """[(segment signature, frames)] the joined picture is made of (make_video's _visual.parts.json, when it was
    written for this very file — a hard link of it counts); [] otherwise."""
    try:
        st = Path(str(video)).stat()
        d = json.loads(Path(parts_file).read_text(encoding="utf-8"))
        if d.get("v") != 1 or d.get("visual") != f"{st.st_size}:{st.st_mtime_ns}":
            return []
        return [(str(x[1]), int(x[2])) for x in d.get("parts") or []]
    except (OSError, ValueError, TypeError, IndexError, AttributeError):
        return []


def _source(parts: list) -> list:
    """per frame of a join: (segment signature, frame inside it)"""
    return [(sg, k) for sg, n in parts for k in range(n)]


def _incremental(video, fps: int, parts: list, cache: Path, log=None):
    """(mean, std, d1, d2, mot, decoded frames) of the joined picture from the last look's numbers + the frames
    that changed, or None (no usable record, or a check failed: the caller decodes it all)."""
    try:
        old = json.loads(Path(cache).with_suffix(".json").read_text(encoding="utf-8"))
        prev = [(str(a), int(b)) for a, b in old.get("parts") or []]
        import numpy as np
        arr = np.load(str(Path(cache).with_suffix(".npy")))
        if not prev or arr.shape != (sum(n for _s, n in prev), 5) or old.get("fps") != fps:
            return None
    except (OSError, ValueError, TypeError):
        return None
    src_prev, src_now = _source(prev), _source(parts)
    at = {fr: j for j, fr in enumerate(src_prev)}
    if len(at) != len(src_prev):
        return None                                    # one segment twice in the last join: no unique source frame
    n = len(src_now)
    mean, std, d1, d2, mot = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n, [None] * n
    need = []                                          # frames whose numbers must be decoded
    for i, fr in enumerate(src_now):
        # a frame's numbers look LAG frames back, and at a join the fps conform may already show the next segment's
        # first frame (its timestamps): the same frames LAG before and AHEAD after it, or it is decoded again
        j = at.get(fr)
        same = j is not None and src_now[max(0, i - LAG):i + AHEAD + 1] == src_prev[max(0, j - LAG):j + AHEAD + 1] \
            and (i >= LAG) == (j >= LAG)
        if same:
            row = arr[j]
            mean[i], std[i], d1[i], d2[i] = float(row[0]), float(row[1]), float(row[2]), float(row[3])
            mot[i] = None if row[4] != row[4] else float(row[4])          # NaN = no motion index yet
        else:
            need.append(i)
    wins = []                                          # [a, b) frame ranges, LAG frames of lead-in each
    for i in need:
        if wins and i - wins[-1][1] <= 2 * LAG:
            wins[-1][1] = i + 1
        else:
            wins.append([i, i + 1])
    for a, b in wins:
        w = max(0, a - LAG)
        got = _decode(video, fps, w, b - w)
        if len(got[0]) != b - w:
            return None
        for k in range(b - w):
            i = w + k
            if i < a:                                  # lead-in: a frame kept from the last look — must match it
                if abs(got[0][k] - mean[i]) > 0.05 or abs(got[1][k] - std[i]) > 0.05:
                    if log:
                        log(f"selfreview signals: the kept numbers do not fit frame {i} — decoding it all")
                    return None
                continue
            mean[i], std[i], d1[i], d2[i], mot[i] = got[0][k], got[1][k], got[2][k], got[3][k], got[4][k]
    return mean, std, d1, d2, mot, len(need)


def _keep(cache: Path, fps: int, parts: list, cols: tuple) -> None:
    """the look's per-frame numbers for the next one (cache.npy + cache.json); never raises"""
    try:
        import numpy as np
        mean, std, d1, d2, mot = cols
        a = np.array([mean, std, d1, d2, [float("nan") if m is None else m for m in mot]], dtype="float64").T
        Path(cache).parent.mkdir(parents=True, exist_ok=True)
        np.save(str(Path(cache).with_suffix(".npy")), a)
        Path(cache).with_suffix(".json").write_text(json.dumps({"fps": fps, "parts": parts}), encoding="utf-8")
    except Exception:                                          # noqa: BLE001 - the next look decodes it all
        pass


def scan(video, fps: int = FPS, log=None, cache=None, parts_file=None) -> dict:
    """`cache` + `parts_file` (FRONTIER_FAST_SR_INCSIG=1): where the per-frame numbers are kept for the next look
    (selfreview/_signals) and the join's record (_visual.parts.json); a joined picture whose parts are known is then
    read incrementally."""
    t_start = time.time()
    parts = _parts_of(video, parts_file) if cache is not None and parts_file is not None and incsig_on() else []
    cols, how = None, ""
    if parts:
        got = _incremental(video, fps, parts, Path(cache), log)
        if got is not None and len(got[0]) == sum(n for _s, n in parts):
            cols, how = got[:5], f" ({got[5]} frame(s) decoded, the rest kept from the last look)"
    if cols is None:
        cols = _decode(video, fps)
    if parts and len(cols[0]) == sum(n for _s, n in parts):
        _keep(Path(cache), fps, [list(x) for x in parts], cols)
    mean, std, d1, d2, mot = cols
    n = len(mean)
    out = {"fps": fps, "n": n, "dur": round(n / fps, 2)}
    black = [mean[i] < BLACK_MEAN and std[i] < BLACK_STD for i in range(n)]
    out["black"] = [[round(a / fps, 2), round(b / fps, 2)] for a, b in _runs(black, 2)]
    blank = [std[i] < BLANK_STD and not black[i] for i in range(n)]
    out["blank"] = [[round(a / fps, 2), round(b / fps, 2), round(sum(mean[a:b]) / (b - a), 1)]
                    for a, b in _runs(blank, max(2, int(0.25 * fps)))]
    # frozen: motion6.static_runs on the streamed index (a run is widened by LAG frames at its head)
    still = [mot[i] is not None and mot[i] < STATIC_THR for i in range(n)]
    st = []
    for a, b in _runs(still, 1):
        a2, b2 = (a - LAG) / fps, b / fps
        if st and a2 <= st[-1][1] + 1e-6:
            st[-1][1] = b2
        else:
            st.append([a2, b2])
    # frozen = the same frame over and over (median 1-frame diff of the picture < 0.05: codec noise only); a run
    # that still moves a little (slow-motion footage, a 0.2 %/s creep) is "slow" — both break the 1.5-s rule
    out["static"] = []
    for a, b in st:
        if b - a > STATIC_MIN:
            seg = sorted(d1[int(a * fps) + 1:int(b * fps)]) or [0.0]
            med = seg[len(seg) // 2]
            out["static"].append([round(a, 2), round(b, 2), "frozen" if med < 0.05 else "slow"])
    glitch, cuts = [], []
    skip = 0
    for i in range(1, n - 2):
        if skip:                                   # the way back out of a glitch is not a cut
            skip -= 1
            continue
        if d1[i] > GLITCH and d1[i + 1] > GLITCH and d2[i + 1] < RETURN * min(d1[i], d1[i + 1]):
            glitch.append([round(i / fps, 3), 1])                       # frame i alone
            skip = 1
        elif d1[i] > GLITCH and d1[i + 2] > GLITCH and d1[i + 1] < RETURN * d1[i] \
                and abs(mean[i + 2] - mean[i - 1]) < 4.0 and abs(mean[i] - mean[i - 1]) > 8.0:
            # two odd frames (i, i+1) and back: f[i+2] vs f[i-1] is not streamed, so the pair counts only when
            # frame i+2 lands back near the luma before the jump
            glitch.append([round(i / fps, 3), 2])
            skip = 2
        elif d1[i] > CUT:
            cuts.append(round(i / fps, 3))
    # one event per flicker burst: glitches closer than 0.2 s are one
    merged = []
    for g in glitch:
        if merged and g[0] - merged[-1][0] < 0.2:
            merged[-1][1] += g[1]
        else:
            merged.append(list(g))
    out["glitch"] = merged
    out["cuts"] = cuts
    # a flash / flicker transition: 2+ hard changes inside 0.25 s (negative flashes, white pops, a stutter)
    fl = []
    for c in cuts:
        if fl and c - fl[-1][1] <= 0.25:
            fl[-1][1] = c
            fl[-1][2] += 1
        else:
            fl.append([c, c, 1])
    out["flash"] = [[a, round(b + 1.0 / fps, 3), k] for a, b, k in fl if k >= 2]
    out["seconds"] = round(time.time() - t_start, 1)
    if log:
        log(f"selfreview signals: {n} frames in {out['seconds']} s{how} — black {len(out['black'])}, blank "
            f"{len(out['blank'])}, static {len(out['static'])}, glitch {len(merged)}, flash {len(out['flash'])}, "
            f"cuts {len(cuts)}")
    return out


if __name__ == "__main__":
    import json
    import sys
    print(json.dumps(scan(sys.argv[1], log=print), indent=1)[:6000])
