"""xedit/footfix.py — the last look at every real shot on an XEDIT timeline (HOOKS/xedit.md R5, Robin 10-15).

Cuba v4 showed three faults the footage step's filters let through, on every source (YouTube, archive.org, a Pathé
upload, a soundbite):
  * LOGO — a broadcaster / archive bug in a corner (the BRITISH PATHÉ bug at 21-23 s, half a PATHÉ at the top edge
    of the UN shot). The footage step crops only the corner its watcher LOGGED; a translucent bug, a bug the log
    missed, an archive.org film or a soundbite were never looked at. corner_bug() finds it in the pixels: a cluster
    of edges that stay still in a corner while the picture moves. reframe() pushes it out of frame (the least push,
    anchored away from the bug) or says it cannot (then the shot is swapped).
  * EXPOSURE — a washed-out near-white shot (31-32 s). exposure() measures, grade_vf() pulls it back.
  * STUTTER — a 25 fps source doubled to 30 fps (a repeated frame every 0.2 s, 2-3 judder every 0.4 s). stutter()
    measures repeated frames inside motion (hitches) and uneven hold cadence (judder); SMOOTH_VF re-times by
    dropping the repeated frames and blending to 30 fps — measured 0 / 0 on the v4 clips.
Every function is pure (paths in, numbers / filter strings out); stills._clean() applies them.

Speed 10-23 (stage4.plan took 13.9 min on Concorde, 84 % of it single-threaded ffmpeg / ffprobe on per-file facts):
  * COUNTS / count() — how many ffprobes, frame grabs, decodes, cuts and encodes the plan ran (stills.pace2 writes them
    as one 'stage4.plan.counts' timing row; FRONTIER_PLAN_TIMERS=0: no row).
  * probe_duration() — FRONTIER_PROBE_MEMO (default on): a clip's duration is asked of ffprobe once per file version
    (real path, size, mtime_ns — a rewritten file is a new key), not ~5x per shot; 0 is never remembered.
  * facts() — FRONTIER_FOOTFIX_FAST (default on): stutter + corner_bug (+ _edge_bug) + exposure from ONE decode of the
    shot (the four outputs of one ffmpeg run, each with the very -vf / -pix_fmt of its old single run), checked against
    the four old decodes on the first shots of a process; any difference -> the old four decodes for the rest."""
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

import numpy as np

W, H = 480, 270
SMOOTH_VF = "mpdecimate=hi=64*8:lo=64*5:frac=0.5:max=2,framerate=fps=30"
ZMAX = 1.32                      # a push that would take more than this is not a reframe any more: swap the shot

COUNTS: dict = {}                # S4P-1: kind -> calls in this process (stills.pace2 writes the difference per plan)
_COUNT_LOCK = threading.Lock()
_DUR: dict = {}                  # S4P-2: file_key -> seconds (> 0 only)


def count(kind: str, n: int = 1) -> None:
    """S4P-1: one more `kind` (ffprobe, ffprobe_memo, grab, decode, cut, encode, same_pic, ...) for the counts row."""
    with _COUNT_LOCK:
        COUNTS[kind] = COUNTS.get(kind, 0) + n


def file_key(path):
    """(real path, size, mtime_ns) of a file — a cut / fix written again is a new key; None when it cannot be read."""
    try:
        st = os.stat(str(path))
        return os.path.realpath(str(path)), st.st_size, st.st_mtime_ns
    except (OSError, ValueError):
        return None


def probe_memo_on() -> bool:
    return os.environ.get("FRONTIER_PROBE_MEMO", "1").strip() != "0"


def probe_duration(path, timeout: float = 30) -> float:
    """ffprobe's format duration of a clip (0.0 when unreadable) — stills._mdur (timeout 20) and duration() (30).
    S4P-2: remembered by file_key() while FRONTIER_PROBE_MEMO is on: a pure function of the file's bytes, so the
    answer is the one ffprobe would give again; a 0 / failed answer is asked again next time, as before."""
    key = file_key(path) if probe_memo_on() else None
    if key is not None:
        v = _DUR.get(key)
        if v is not None:
            count("ffprobe_memo")
            return v
    count("ffprobe")
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=timeout)
        v = float(r.stdout.strip() or 0)
    except Exception:                                            # noqa: BLE001
        return 0.0
    if key is not None and v > 0:
        _DUR[key] = v
    return v


def duration(path) -> float:
    return probe_duration(path, 30)


def _gray_vf(d: float, n: int = 16, w: int = W, h: int = H, every: bool = False) -> str:
    return f"scale={w}:{h}:flags=area" if every else f"fps={max(0.5, n / max(0.5, d)):.3f},scale={w}:{h}:flags=area"


def _grid(raw: bytes, w: int, h: int):
    a = np.frombuffer(raw, np.uint8)
    k = a.size // (w * h)
    return a[: k * w * h].reshape(k, h, w).astype(np.float32)


def _gray(path, n: int = 16, w: int = W, h: int = H, every: bool = False):
    """n frames spread over the clip (every=True: every frame) as float32 [k, h, w]."""
    d = duration(path)
    vf = _gray_vf(d, n, w, h, every)
    count("decode")
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray",
                          "-"], capture_output=True, timeout=300).stdout
    return _grid(raw, w, h)


# the four grids the last look reads, as _gray asks for them: (name, n, w, h, every)
_GRIDS = (("stutter", 0, 192, 108, True), ("corner", 16, W, H, False), ("edge", 16, 960, 540, False),
          ("exposure", -1, 160, 90, False))


def _grids_one_decode(path) -> dict:
    """S4P-5: {grid name: float32 [k, h, w]} of all four grids from ONE ffmpeg run — one input, four outputs, each
    output with exactly the -vf and -f rawvideo -pix_fmt gray of its old single run (the input is decoded once and
    handed to the four filter chains). Raises like _gray when ffmpeg cannot run."""
    d = duration(path)
    with tempfile.TemporaryDirectory(prefix="ffacts_") as td:
        cmd, outs = ["ffmpeg", "-v", "error", "-i", str(path)], []
        for name, n, w, h, every in _GRIDS:
            n_ = max(3, int(d)) if n < 0 else n           # exposure(): 1 frame a second, at least 3
            o = Path(td) / f"{name}.gray"
            cmd += ["-vf", _gray_vf(d, n_, w, h, every), "-f", "rawvideo", "-pix_fmt", "gray", str(o)]
            outs.append((name, o, w, h))
        count("decode")
        subprocess.run(cmd, capture_output=True, timeout=300)
        res = {}
        for name, o, w, h in outs:
            try:
                res[name] = _grid(o.read_bytes(), w, h)
            except OSError:
                res[name] = _grid(b"", w, h)
        return res


def _grids_four_decodes(path) -> dict:
    """The same four grids the old way: one decode each (the reference facts() is checked against)."""
    d = duration(path)
    return {"stutter": _gray(path, w=192, h=108, every=True), "corner": _gray(path),
            "edge": _gray(path, w=960, h=540), "exposure": _gray(path, n=max(3, int(d)), w=160, h=90)}


def footfix_fast_on() -> bool:
    return os.environ.get("FRONTIER_FOOTFIX_FAST", "1").strip() != "0"


_ONE_DECODE = {"checked": 0, "ok": True, "why": ""}           # the self-check of this process
_ONE_DECODE_LOCK = threading.Lock()
ONE_DECODE_CHECKS = 2                                          # shots compared with the four old decodes per process


def one_decode_check(path) -> bool:
    """S4P-5 safety: True while the one-decode grids equal the four old decodes. The first ONE_DECODE_CHECKS shots of
    a process (with frames) are decoded both ways and compared array by array; one difference turns the one decode off
    for the rest of the process (facts() then decodes four times, as before)."""
    with _ONE_DECODE_LOCK:
        if not _ONE_DECODE["ok"] or _ONE_DECODE["checked"] >= ONE_DECODE_CHECKS:
            return _ONE_DECODE["ok"]
    try:
        a, b = _grids_one_decode(path), _grids_four_decodes(path)
    except Exception as e:                                       # noqa: BLE001 - not checked: the old decodes then
        with _ONE_DECODE_LOCK:
            _ONE_DECODE.update(ok=False, why=f"{Path(str(path)).name}: {type(e).__name__}")
        return False
    same = all(a[k].shape == b[k].shape and np.array_equal(a[k], b[k]) for k in b)
    with _ONE_DECODE_LOCK:
        if not len(b["stutter"]):
            return _ONE_DECODE["ok"]                            # an unreadable shot proves nothing: the next one
        _ONE_DECODE["checked"] += 1
        if not same:
            diff = [k for k in b if not (a[k].shape == b[k].shape and np.array_equal(a[k], b[k]))]
            _ONE_DECODE.update(ok=False, why=f"{Path(str(path)).name}: {', '.join(diff)} differ")
        return _ONE_DECODE["ok"]


def facts(path, one_decode: bool = True) -> dict:
    """S4P-5: {"stutter", "corner_bug", "exposure"} of a shot = stutter(path), corner_bug(path), exposure(path), from
    one decode (one_decode and the self-check holds) or from the old per-function decodes."""
    if one_decode and footfix_fast_on() and _ONE_DECODE["ok"]:
        try:
            g = _grids_one_decode(path)
        except Exception:                                        # noqa: BLE001 - the old decodes say what they say
            g = None
        if g is not None:
            return {"stutter": stutter(path, _g=g), "corner_bug": corner_bug(path, _g=g), "exposure": exposure(path, _g=g)}
    return {"stutter": stutter(path), "corner_bug": corner_bug(path), "exposure": exposure(path)}


def corner_bug(path, _g: dict = None) -> dict:
    """A broadcaster / archive bug in a corner: {"corner": tl|tr|bl|br, "box": [x0, y0, x1, y1] (fractions), "n"},
    or {} when there is none (or the shot is too still to tell a bug from the picture). Edges that do not move
    (temporal std < 7 over 16 frames, Sobel > 60) gathered in one compact cluster at a corner, far denser there than
    in the middle of the picture (a still photograph is static everywhere: no bug is called on it)."""
    import cv2
    try:
        G = _g["corner"] if _g is not None else _gray(path)
    except Exception:                                            # noqa: BLE001
        return {}
    if len(G) < 6:
        return {}
    S = G.std(axis=0)
    M = G.mean(axis=0)
    E = np.hypot(cv2.Sobel(M, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(M, cv2.CV_32F, 0, 1, ksize=3))
    mask = (S < 7) & (E > 60)
    mask[:, mask.sum(axis=0) > 0.5 * H] = False                # bar edges / frame borders: whole columns and rows
    mask[mask.sum(axis=1) > 0.5 * W, :] = False
    mask[:, :2] = mask[:, -2:] = False
    cen = float(mask[int(H * .25):int(H * .75), int(W * .25):int(W * .75)].mean())
    moving = float((S[int(H * .2):int(H * .8), int(W * .2):int(W * .8)] > 10).mean())
    if moving < 0.15:                            # the picture hardly moves: a bug cannot be told from the picture
        return {}
    best = {}
    zones = {"tl": (0, .24, 0, .32), "tr": (0, .24, .68, 1), "bl": (.76, 1, 0, .32), "br": (.76, 1, .68, 1)}
    for name, (fy0, fy1, fx0, fx1) in zones.items():
        y0, y1, x0, x1 = int(H * fy0), int(H * fy1), int(W * fx0), int(W * fx1)
        sub = mask[y0:y1, x0:x1]
        n = int(sub.sum())
        if n < 16 or sub.mean() < 5 * cen + 0.004:
            continue
        k = cv2.dilate(sub.astype(np.uint8), np.ones((7, 7), np.uint8))
        cnt, lab, stats, _c = cv2.connectedComponentsWithStats(k)
        if cnt < 2:
            continue
        comp = max(range(1, cnt), key=lambda i: int(sub[lab == i].sum()))
        cx, cy, cw, ch, _a = stats[comp]
        npx = int(sub[lab == comp].sum())
        bx0, by0, bx1, by1 = x0 + cx, y0 + cy, x0 + cx + cw, y0 + cy + ch
        if npx < 14 or cw > 0.2 * W or ch > 0.16 * H or cw < 0.025 * W:
            continue
        # a locked-off shot is still everywhere outside its moving subject (a bookshelf behind an interview, an
        # aerial view): the corner must be far denser than the edge zones beside it (JFK job: 5 of 10 calls false)
        side = mask[y0:y1, int(W * .34):int(W * .66)]
        down = mask[int(H * .3):int(H * .7), x0:x1]
        if sub.mean() < 4 * max(float(side.mean()), float(down.mean())) + 0.002:
            continue
        near_v = by0 <= 0.12 * H if name[0] == "t" else by1 >= 0.88 * H
        near_h = bx0 <= 0.16 * W if name[1] == "l" else bx1 >= 0.84 * W
        if not (near_v and near_h) and not (near_v and (by0 <= 2 or by1 >= H - 2)):     # in the corner (or cut by
            continue                                                                    # the top / bottom edge)
        if not best or npx > best["n"]:
            best = {"corner": name, "box": [round(bx0 / W, 4), round(by0 / H, 4), round(bx1 / W, 4), round(by1 / H, 4)],
                    "n": npx, "moving": round(moving, 2)}
    if not best:
        best = _edge_bug(path, _g=_g)
    if best:
        best["box"] = [float(v) for v in best["box"]]
    return best


def _edge_bug(path, _g: dict = None) -> dict:
    """A bug cut in half by the top / bottom edge (the footage step's own corner crop took only part of it — v4's UN
    shot kept the lower half of PATHÉ): faint text a few lines tall, so it is looked for at 960x540 in the outer 6 %
    band of each corner — still, wide-and-short, far denser than the middle of the picture."""
    import cv2
    w, h = 960, 540
    try:
        G = _g["edge"] if _g is not None else _gray(path, w=w, h=h)
    except Exception:                                            # noqa: BLE001
        return {}
    if len(G) < 6:
        return {}
    S = G.std(axis=0)
    M = G.mean(axis=0)
    E = np.hypot(cv2.Sobel(M, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(M, cv2.CV_32F, 0, 1, ksize=3))
    m = (S < 6) & (E > 35)
    m[:, m.sum(axis=0) > 0.5 * h] = False
    m[m.sum(axis=1) > 0.5 * w, :] = False
    m[:, :8] = m[:, -8:] = False
    cen = float(m[int(h * .25):int(h * .75), int(w * .25):int(w * .75)].mean())
    if float((S[int(h * .2):int(h * .8), int(w * .2):int(w * .8)] > 10).mean()) < 0.15:
        return {}
    best = {}
    for name, (y0, y1, x0, x1) in {"tl": (0, 32, 0, 336), "tr": (0, 32, 624, 960), "bl": (508, 540, 0, 336),
                                   "br": (508, 540, 624, 960)}.items():
        sub = m[y0:y1, x0:x1]
        if sub.sum() < 25 or sub.mean() < 20 * cen:
            continue
        k = cv2.dilate(sub.astype(np.uint8), np.ones((5, 31), np.uint8))
        cnt, lab, stats, _c = cv2.connectedComponentsWithStats(k)
        if cnt < 2:
            continue
        comp = max(range(1, cnt), key=lambda i: int(sub[lab == i].sum()))
        cx, cy, cw, ch, _a = stats[comp]
        npx = int(sub[lab == comp].sum())
        if npx < 25 or cw < 2 * ch or cw > 0.2 * w:
            continue
        patch = M[y0 + cy:y0 + cy + ch, x0 + cx:x0 + cx + cw]
        if patch.size == 0 or float(patch.max() - np.median(patch)) < 40:     # printed letters, not a dark band
            continue
        side = m[y0:y1, int(w * .36):int(w * .64)]
        if sub.mean() < 4 * float(side.mean()) + 0.002:
            continue
        if not best or npx > best["n"]:
            best = {"corner": name, "box": [(x0 + cx) / w, (y0 + cy) / h, (x0 + cx + cw) / w, (y0 + cy + ch) / h],
                    "n": npx, "edge": True}
    return best


def reframe_vf(bug: dict, margin: float = 0.02) -> tuple:
    """(crop+scale filter, zoom) that pushes the bug out of the frame with the least zoom — anchored to the far edge
    (a top bug: the frame keeps its bottom; a side bug: it keeps the other side) — or ("", z) when that takes more
    than ZMAX."""
    if not bug:
        return "", 1.0
    x0, y0, x1, y1 = bug["box"]
    c = bug["corner"]
    zv = 1.0 / max(1e-3, 1.0 - (y1 + margin)) if c[0] == "t" else 1.0 / max(1e-3, y0 - margin)
    zh = 1.0 / max(1e-3, 1.0 - (x1 + margin)) if c[1] == "l" else 1.0 / max(1e-3, x0 - margin)
    z = min(zv, zh)
    if z > ZMAX:
        return "", z
    z = max(1.04, z)
    if zv <= zh:                                 # cut away the top (or the bottom), centred left-right
        ypos = "ih-ih/{z}" if c[0] == "t" else "0"
        crop = f"crop=iw/{z:.4f}:ih/{z:.4f}:(iw-iw/{z:.4f})/2:{ypos.format(z=f'{z:.4f}')}"
    else:                                        # cut away the side, centred top-bottom
        xpos = "iw-iw/{z}" if c[1] == "l" else "0"
        crop = f"crop=iw/{z:.4f}:ih/{z:.4f}:{xpos.format(z=f'{z:.4f}')}:(ih-ih/{z:.4f})/2"
    return f"{crop},scale=1920:1080:flags=lanczos,setsar=1", z


def exposure(path, _g: dict = None) -> tuple:
    """(mean luma, contrast = median per-frame std) on a 160x90 grey grid, 1 frame a second."""
    try:
        G = _g["exposure"] if _g is not None else _gray(path, n=max(3, int(duration(path))), w=160, h=90)
    except Exception:                                            # noqa: BLE001
        return 0.0, 0.0
    if not len(G):
        return 0.0, 0.0
    return float(G.mean()), float(np.median([f.std() for f in G]))


def bad_exposure(mean: float, con: float) -> str:
    if mean > 175 and con < 42:
        return "washed"
    if mean < 38 and con < 16:
        return "crushed"
    return ""


def grade_vf(kind: str) -> str:
    """Pull a washed-out shot back to a film print (measured on the v4 Havana street: mean 201 -> 169, contrast 38 ->
    52) or lift a crushed one."""
    if kind == "washed":
        return "curves=all='0/0 0.3/0.12 0.6/0.42 0.85/0.72 1/0.9',eq=contrast=1.15"
    if kind == "crushed":
        return "curves=all='0/0 0.25/0.35 1/1',eq=contrast=1.25"
    return ""


def stutter(path, _g: dict = None) -> dict:
    """{"hitches": [t], "judder": [t]} of a clip / a finished cut (the method of ~/frontier_refs/xedit/tools/
    stutter.py): a hitch = a frame repeated inside continuous motion; judder = moving spans whose holds alternate
    2-3-2-3 (one frame in five doubled). `cuts` (frame steps > 25) are left out — a cut is not a stutter."""
    try:
        G = _g["stutter"] if _g is not None else _gray(path, w=192, h=108, every=True)
    except Exception:                                            # noqa: BLE001
        return {"hitches": [], "judder": [], "err": "unreadable"}
    fps = 30.0
    d = np.abs(np.diff(G, axis=0)).mean(axis=(1, 2))
    n = len(d)
    hitches = []
    for i in range(2, n - 2):
        nb = np.concatenate([d[max(0, i - 4):i], d[i + 1:i + 5]])
        med = float(np.median(nb)) if nb.size else 0.0
        if d[i] < 0.08 and med > 1.2 and (nb > 0.6).mean() > 0.75 and (nb < 25).all():
            hitches.append(round((i + 1) / fps, 3))
    zero = d < 0.08
    judder, i = [], 0
    while i < n - 12:
        w = zero[i:i + 12]
        mv = d[i:i + 12]
        if (mv > 0.6).sum() >= 4 and 3 <= w.sum() <= 8 and (mv < 25).all():
            gaps = np.diff(np.where(~w)[0])
            if gaps.size >= 3 and len(set(gaps.tolist())) > 1 and max(gaps) <= 3:
                judder.append(round(i / fps, 2))
                i += 12
                continue
        i += 1
    return {"hitches": hitches, "judder": judder, "frames": int(n + 1)}


def encode(src, dest, vf: str, dur: float = 0.0) -> bool:
    """src through vf to a 30 fps H.264 file (no audio); dur > 0 pads / trims to exactly dur seconds."""
    chain = vf
    if dur > 0:
        chain = f"{vf},tpad=stop_mode=clone:stop_duration=3" if vf else "tpad=stop_mode=clone:stop_duration=3"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-an"] + (["-vf", chain] if chain else []) + \
          (["-t", f"{dur:.3f}"] if dur > 0 else []) + \
          ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-r", "30", str(dest)]
    count("encode")
    try:
        subprocess.run(cmd, capture_output=True, timeout=900)
    except Exception:                                            # noqa: BLE001
        return False
    return Path(dest).exists() and Path(dest).stat().st_size > 1000


def register_footage(job, path, seconds: float) -> None:
    """A new real-shot file plays like the footage step's own (never looped): footage_seconds.json knows its length."""
    f = Path(job) / "footage_seconds.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d[Path(str(path)).name] = round(float(seconds), 3)
    f.write_text(json.dumps(d, indent=1), encoding="utf-8")


def final_gate(mv, plan: list, segs: list, job, log=print) -> bool:
    """The STUTTER GATE on the cut (R5): the joined visual (job/_visual.mp4) measured frame by frame — a hitch or a
    judder span within 0.12 s of a cut is the cut, anything else is a fault. A faulty segment of a real shot is
    re-timed smoothly in place (SMOOTH_VF, its length kept) and measured again; a drawn scene is reported, never
    re-timed (a stepped-motion look holds frames on purpose). True when a segment changed (the caller joins again).
    job/xedit/stutter.json keeps before / after / what was fixed."""
    job = Path(job)
    vis = job / "_visual.mp4"
    if not vis.exists():
        return False
    bounds, t = [], 0.0
    for e in plan:
        t += float(e[3])
        bounds.append(t)
    starts = [0.0] + bounds[:-1]

    def faults(rep):
        out = []
        for x in rep.get("hitches", []):
            if not any(abs(x - b) < 0.12 for b in bounds):
                out.append(("hitch", x))
        for x in rep.get("judder", []):
            if not any(abs(x - b) < 0.12 or (x < b < x + 0.4) for b in bounds):
                out.append(("judder", x))
        return out

    rep = stutter(vis)
    bad = faults(rep)
    fixed, kept = [], []
    by_seg = {}
    for kind_, x in bad:
        i = next((k for k, b in enumerate(bounds) if x < b), len(plan) - 1)
        by_seg.setdefault(i, []).append((kind_, round(x, 2)))
    for i, hits in sorted(by_seg.items()):
        e = plan[i]
        real = e[0] == "video" or (e[0] == "motion" and Path(str(e[1])).parent.name == "soundbites")
        seg = Path(str(segs[i])) if i < len(segs) and segs[i] else None
        if not real or seg is None or not seg.exists():
            kept.append({"seg": i, "name": Path(str(e[1])).name, "faults": hits})
            continue
        best = None
        for k, vf in enumerate((SMOOTH_VF, SMOOTH_VF.replace(":max=2", ""))):     # then every repeated frame
            tmp = seg.with_name(seg.stem + f"_smooth{k}.mp4")
            if encode(seg, tmp, vf, duration(seg)):
                r2 = stutter(tmp)
                n2 = len(r2["hitches"]) + len(r2["judder"])
                if best is None or n2 < best[0]:
                    if best is not None:
                        best[1].unlink(missing_ok=True)
                    best = (n2, tmp)
                else:
                    tmp.unlink(missing_ok=True)
                if n2 == 0:
                    break
        if best is not None and best[0] < len(hits):
            best[1].replace(seg)
            fixed.append({"seg": i, "name": Path(str(e[1])).name, "faults": hits, "after": best[0]})
            continue
        if best is not None:
            best[1].unlink(missing_ok=True)
        kept.append({"seg": i, "name": Path(str(e[1])).name, "faults": hits})
    out = {"t": time_now(), "before": {"hitches": len([b for b in bad if b[0] == "hitch"]),
                                       "judder": len([b for b in bad if b[0] == "judder"]),
                                       "at_cuts": len(rep.get("hitches", [])) + len(rep.get("judder", [])) - len(bad)},
           "fixed": fixed, "kept": kept}
    try:
        (job / "xedit").mkdir(exist_ok=True)
        (job / "xedit" / "stutter.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    except OSError:
        pass
    log(f"stutter gate (XEDIT): {out['before']['hitches']} hitch(es), {out['before']['judder']} judder span(s) "
        f"outside cuts ({out['before']['at_cuts']} at cuts) — {len(fixed)} segment(s) re-timed smoothly"
        + (f"; left: " + ", ".join(f"{k['name']} {k['faults']}" for k in kept) if kept else ""))
    return bool(fixed)


def time_now() -> str:
    import time
    return time.strftime("%Y-%m-%d %H:%M:%S")
