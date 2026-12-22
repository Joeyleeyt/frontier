#!/usr/bin/env python3
"""shots.py <film.mp4> [--list site/shots.json] [--no-sheet]   Movie mode only: is every shot on the list in the row
clip, still, clip, clip, still, still, clip, still, is no clip over 4 seconds, and does the list fit the film? Prints
CLEAR (exit 0) or what is wrong (exit 1), and draws sheets of every shot to look at. From the workspace's root."""
import json, math, subprocess, sys
from pathlib import Path

ROW = ("clip", "still", "clip", "clip", "still", "still", "clip", "still")
CLIP_MAX, SLACK, APART, STILL_MAX = 4.0, 0.05, 20.0, 9.0


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def rules(shots, length):
    """What is wrong with the list itself, as plain sentences."""
    if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) for s in shots):
        return ["site/shots.json is not a list of shots."]
    bad, last, prev = [], 0.0, None
    for i, s in enumerate(shots):
        a, b, kind = num(s.get("from")), num(s.get("to")), s.get("kind")
        if a is None or b is None or b <= a:
            return bad + [f"shot {i + 1}: from and to have to be seconds, to after from."]
        at = f"shot {i + 1} at {int(a // 60)}:{a % 60:04.1f}"
        if abs(a - last) > 0.12:
            bad.append(f"{at}: the shot before ends at {last:.2f}, so there is a gap or an overlap.")
        if kind not in ("clip", "still"):
            bad.append(f"{at}: kind has to be clip or still.")
        elif kind != ROW[i % 8]:
            bad.append(f"{at}: is a {kind}, but place {i % 8 + 1} of the row is a {ROW[i % 8]}.")
        if not str(s.get("src") or "").strip():
            bad.append(f"{at}: src is missing.")
        if kind == "clip":
            if b - a > CLIP_MAX + SLACK:
                bad.append(f"{at}: the clip runs {b - a:.2f} seconds, 4.0 is the most.")
            if num(s.get("at")) is None:
                bad.append(f"{at}: at (where the clip starts in its source) is missing.")
            elif prev and prev.get("kind") == "clip" and prev.get("src") == s.get("src") and num(prev.get("at")) is not None \
                    and abs(s["at"] - prev["at"]) < APART:
                bad.append(f"{at}: the clip before is from the same source less than 20 seconds away: that is one long scene.")
        elif kind == "still" and b - a > STILL_MAX:
            bad.append(f"{at}: the still holds {b - a:.1f} seconds, use two pictures.")
        last, prev = b, s
    if abs(last - length) > 0.6:
        bad.append(f"the list ends at {last:.1f} seconds, the film at {length:.1f}.")
    return bad


def small(film, fps=25, w=96, h=54):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(film), "-an", "-vf", f"fps={fps},scale={w}:{h}:flags=area,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, timeout=900)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.float32)


def cuts(F, fps=25):
    """The hard cuts of the picture: a frame unlike the one before it, far more than its neighbours are."""
    import numpy as np
    d = np.abs(np.diff(F, axis=0)).mean((1, 2))
    out = []
    for i in range(len(d)):
        near = np.r_[d[max(0, i - 6):i], d[i + 1:i + 7]]
        if d[i] > 9 and d[i] > 3.5 * (np.median(near) + 0.6) and d[i] == d[max(0, i - 4):i + 5].max():
            out.append((i + 1) / fps)
    return out


def against(shots, F, fps=25):
    """(wrong, look at): the list held against the film's own pictures."""
    import numpy as np
    wrong, look, C, n = [], [], cuts(F, fps), len(F)
    edges = [s["from"] for s in shots[1:]]
    same = []
    for e in edges:
        a, b = int(max(0, (e - 0.4) * fps)), int(min(n - 1, (e + 0.4) * fps))
        if not any(abs(c - e) < 0.35 for c in C) and np.abs(F[a] - F[b]).mean() < 7:
            same.append(e)
    if edges and len(same) > max(1, 0.15 * len(edges)):
        wrong.append(f"at {len(same)} of {len(edges)} cuts on the list the picture does not change (first at {same[0]:.1f}): the list is not this film's.")
    for c in C:
        if not any(abs(c - e) < 0.35 for e in edges):
            s = next((s for s in shots if s["from"] <= c < s["to"]), None)
            if s:
                look.append(f"{c:.1f}: a cut inside a {s['kind']} that is not on the list")
    stray = [x for x in look if "a still" in x]
    if len(stray) > max(2, 0.1 * len(shots)):
        wrong.append(f"{len(stray)} cuts lie inside shots called still (first {stray[0]}): put every shot on the list.")
    return wrong, look


def sheets(film, shots, out):
    import cv2, numpy as np
    C, rows, made = cv2.VideoCapture(str(film)), [], []
    for i, s in enumerate(shots):
        cells = []
        for k in (0.12, 0.5, 0.88):
            t = s["from"] + (s["to"] - s["from"]) * k
            C.set(0, t * 1000); ok, f = C.read()
            cells.append(cv2.resize(f, (320, 180), interpolation=cv2.INTER_AREA) if ok else np.zeros((180, 320, 3), np.uint8))
        g = np.hstack(cells); col = (80, 200, 255) if s["kind"] == "clip" else (140, 255, 140)
        for c, th in (((0, 0, 0), 4), (col, 1)):
            cv2.putText(g, "%d %s %.1f-%.1f" % (i + 1, s["kind"].upper(), s["from"], s["to"]), (6, 20), 0, .55, c, th)
        rows.append(g)
    for j in range(0, len(rows), 16):
        part = rows[j:j + 16]
        if len(part) % 2:
            part.append(part[0] * 0)
        p = Path(out) / f"shots_{j // 16 + 1}.jpg"; p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), np.vstack([np.hstack(part[x:x + 2]) for x in range(0, len(part), 2)]), [1, 82]); made.append(p)
    return made


def main():
    a = [x for x in sys.argv[1:] if x != "--no-sheet"]
    lst = Path("site/shots.json")
    if "--list" in a:
        k = a.index("--list"); lst = Path(a[k + 1]); del a[k:k + 2]
    if len(a) != 1:
        sys.exit(__doc__)
    try:
        shots = json.loads(lst.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("site/shots.json is not there, or it is not JSON."); return 1
    length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a[0]],
                                  capture_output=True, text=True, timeout=60).stdout or 0)
    bad, look = rules(shots, length), []
    if not any("from and to" in x or "not a list" in x or "kind has" in x for x in bad):
        w, look = against(shots, small(a[0])); bad += w
        if "--no-sheet" not in sys.argv:
            for p in sheets(a[0], shots, "sample/topics/out/qc"):
                print("look at", p)
    for x in look[:20]:
        print("LOOK", x)
    for x in bad[:25]:
        print("WRONG", x)
    if not bad:
        c = [s["to"] - s["from"] for s in shots if s["kind"] == "clip"]
        print(f"CLEAR: {len(shots)} shots, {len(c)} clips (longest {max(c):.2f} s), {len(shots) - len(c)} stills")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
