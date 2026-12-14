"""presenter_moves.py — one presenter clip edited the way a camera operator would cut a talk.

A talking-head clip held at one size for twelve seconds is a webcam. The reference Robin sent for
MENTOR (Iman Gadzhi's boardroom talk) changes the shot size on almost every sentence — wide, then
a closer crop of the same camera, then a slow push in on the line that matters — and every move is
eased so the frame never jumps. This does that to one clip, from one camera:

    shots(...)   splits a window into shots on its sentence starts (never shorter than MIN_SHOT_S)
                 and gives each one a size or a move: wide, medium, close, push (in) or pull (out).
                 Never the same size twice running; a cut always changes the size by a clear step.
    render(...)  draws every output frame with an affine warp (OpenCV, sub-pixel): a crop that
                 follows HIS FACE (faceid, smoothed over a second, so it does not wobble with his
                 head) and an ease that is smoothstep — its peak speed is 1.5x the average, where the
                 cubic ease in-out peaks at 3x and reads as a jump (camera-move-easing).

The crop is made from the clip itself, so a close shot of a 720p clip is a 2x enlargement: soft next
to a 1080p frame. avatar.py can upscale the clip first (look.avatar.upscale).

    python presenter_moves.py CLIP.mp4 OUT.mp4 [moves…]     -> a test cut of the whole clip
"""

from __future__ import annotations

import math
import random
import subprocess
import sys
from pathlib import Path

W, H = 1920, 1080
MOVES = ("wide", "medium", "close", "push", "pull")
# how much closer than the full frame each size is (1.0 = the whole clip, cover-fitted)
SIZE = {"wide": 1.0, "medium": 1.22, "close": 1.5}
PUSH = (1.0, 1.2)            # push: from wide to a little past medium over the shot; pull is the reverse
MIN_SHOT_S = 2.4             # a shot shorter than this is a flash, not a cut
HEADROOM = 0.40              # in a closer shot the eyes sit 40 % down the frame


def _smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def shots(dur: float, starts: list, moves=MOVES, seed: int = 0, first: str = "") -> list:
    """[(t0, t1, kind)] covering 0..dur. `starts` are sentence starts inside the window (seconds from
    its start); a cut lands only on one of them, at least MIN_SHOT_S from the last cut and the end.
    `first` fixes the opening shot (the video's first appearance opens wide: the place, then him)."""
    moves = [m for m in (moves or MOVES) if m in MOVES] or ["wide"]
    cuts = [0.0]
    for t in sorted(float(s) for s in starts or []):
        if t - cuts[-1] >= MIN_SHOT_S and dur - t >= MIN_SHOT_S:
            cuts.append(t)
    cuts.append(float(dur))
    rng = random.Random(seed)
    out, last = [], None
    for a, b in zip(cuts, cuts[1:]):
        size_of = lambda k: SIZE.get(k, PUSH[0] if k == "push" else PUSH[1])
        pool = [m for m in moves if m != last and (last is None or abs(size_of(m) - size_of(last)) >= 0.18
                                                    or m in ("push", "pull") or last in ("push", "pull"))]
        # a long shot moves, a short one holds: a push across two seconds is a lurch
        if b - a < 3.5:
            pool = [m for m in pool if m not in ("push", "pull")] or pool
        kind = first if (not out and first in moves) else rng.choice(pool or moves)
        out.append((round(a, 3), round(b, 3), kind))
        last = kind
    return out


def _zoom_at(t: float, shot: tuple) -> float:
    a, b, kind = shot
    if kind in SIZE:
        return SIZE[kind]
    x = _smoothstep((t - a) / max(0.01, b - a))
    z0, z1 = PUSH if kind == "push" else PUSH[::-1]
    return z0 + (z1 - z0) * x


def _probe(p: Path) -> tuple:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-show_entries", "format=duration",
                          "-of", "default=nw=1", str(p)], capture_output=True, text=True).stdout
    d = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    num, den = (d.get("r_frame_rate", "30/1").split("/") + ["1"])[:2]
    return int(d["width"]), int(d["height"]), float(num) / float(den or 1), float(d.get("duration") or 0)


def face_track(clip: Path, fps: float, every_s: float = 0.2) -> list:
    """[(t, cx, cy, face_h)] of his face through the clip, smoothed over about a second — or []."""
    try:
        import faceid
        if not faceid.available():
            return []
    except Exception:                                         # noqa: BLE001
        return []
    import numpy as np
    w, h, _, dur = _probe(clip)
    step = max(1, int(round(every_s * fps)))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", f"select='not(mod(n\\,{step}))'",
                          "-fps_mode", "vfr", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True).stdout
    n = len(raw) // (w * h * 3)
    pts = []
    for i in range(n):
        im = np.frombuffer(raw, np.uint8, count=w * h * 3, offset=i * w * h * 3).reshape(h, w, 3)
        f = faceid.faces(im)
        if f:
            x, y, fw, fh = f[0][1]
            pts.append((i * step / fps, x + fw / 2.0, y + fh / 2.0, float(fh)))
    if not pts:
        return []
    # a moving average over ~1 s: the crop follows him, not every nod
    k = max(1, int(round(1.0 / every_s)))
    sm = []
    for i in range(len(pts)):
        win = pts[max(0, i - k // 2): i + k // 2 + 1]
        sm.append((pts[i][0], sum(p[1] for p in win) / len(win), sum(p[2] for p in win) / len(win),
                   sum(p[3] for p in win) / len(win)))
    return sm


def _face_at(track: list, t: float, w: int, h: int) -> tuple:
    if not track:
        return w / 2.0, h * 0.42, h * 0.25
    if t <= track[0][0]:
        return track[0][1:]
    for (t0, x0, y0, f0), (t1, x1, y1, f1) in zip(track, track[1:]):
        if t0 <= t <= t1:
            u = (t - t0) / max(1e-6, t1 - t0)
            return x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, f0 + (f1 - f0) * u
    return track[-1][1:]


def render(clip: Path, dest: Path, plan: list, fps: float = 30.0, track: list = None,
           crf: int = 16, vf_after: str = "", cwd: Path = None) -> Path:
    """Draw the clip through its shots into a 1920x1080 file at `fps`. `vf_after` is appended to the
    encoder's filter (the captions of the film, for instance). The audio of the clip is not kept."""
    import cv2
    import numpy as np
    clip, dest = Path(clip), Path(dest)
    w, h, src_fps, dur = _probe(clip)
    if track is None:
        track = face_track(clip, src_fps)
    base = max(W / w, H / h)                                  # cover-fit: the wide shot fills the frame
    zmax = max([SIZE["close"], PUSH[1]])
    reader = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", f"fps={fps:g}",
                               "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    enc = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
           "-r", f"{fps:g}", "-i", "-"]
    if vf_after:
        enc += ["-vf", vf_after.lstrip(",")]
    enc += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(Path(dest).resolve())]
    writer = subprocess.Popen(enc, stdin=subprocess.PIPE, cwd=str(cwd) if cwd else None)
    size = w * h * 3
    i = 0
    try:
        while True:
            buf = reader.stdout.read(size)
            if len(buf) < size:
                break
            frame = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            t = i / fps
            shot = next((s for s in plan if s[0] <= t < s[1]), plan[-1])
            z = _zoom_at(t, shot)
            k = base * z
            fx, fy, _ = _face_at(track, t, w, h)
            # the wide shot is centred on the frame; the closer it gets, the more it centres on him
            u = (z - 1.0) / max(1e-6, zmax - 1.0)
            vw, vh = W / k, H / k                              # the window of the source on screen
            cx = (w / 2.0) * (1 - u) + fx * u
            cy = (h / 2.0) * (1 - u) + (fy + (0.5 - HEADROOM) * vh) * u
            cx = min(max(cx, vw / 2.0), w - vw / 2.0)
            cy = min(max(cy, vh / 2.0), h - vh / 2.0)
            m = np.array([[k, 0.0, W / 2.0 - k * cx], [0.0, k, H / 2.0 - k * cy]], dtype=np.float64)
            out = cv2.warpAffine(frame, m, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REFLECT)
            writer.stdin.write(out.tobytes())
            i += 1
    finally:
        try:
            writer.stdin.close()
        except Exception:                                     # noqa: BLE001
            pass
        reader.wait()
        writer.wait()
    if writer.returncode != 0 or not dest.exists():
        raise RuntimeError(f"presenter moves: the encoder failed for {dest.name}")
    return dest


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    mv = sys.argv[3:] or list(MOVES)
    _, _, f, d = _probe(src)
    starts = [x for x in (3.0, 6.0, 9.5) if x < d]
    plan_ = shots(d, starts, mv, seed=3)
    print("shots:", plan_)
    render(src, out, plan_, fps=30.0)
    print("->", out)
