"""XFACES worker — runs in the MediaPipe venv (XFACES_PY, default ~/frontier_refs/xfaces/.venv/bin/python).

Turns an AI "living photo" clip (the subject on a flat key colour) into an alpha video for XCOMP, and paints face masks
that move with the faces:

    python faces_worker.py bake JOB.json      → JOB["out"] (WebM VP9 + alpha) and JOB["out"].json (clip info)
    python faces_worker.py track IN.mp4 OUT.json [fps]   → per-frame face landmarks (478 MediaPipe points)

JOB = {"src": clip.mp4, "fps": 30, "seconds": 7.7 (optional cut), "key": [r, g, b] (the plate colour),
       "still_alpha": plate_alpha.png (the cut-out's alpha placed on the plate, any size), "out": clip.webm,
       "paint": {"preset": "clown", "t0": 4.65, "dur": 0.18, "stagger": 0.035, "faces": "all" | [i, …]} | null,
       "glint": {"t0": 6.6, "dur": 0.5, "alpha": 0.35, "width": 0.12, "angle": 20} | null,
       "grade": {"sat": 1.0, "contrast": 1.0, "bright": 1.0}, "crf": 22, "preview": [t, …]}
Every time in the job is in seconds from the clip's first frame. Frames stream through memory (no frame folders).
"""
import json
import math
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

MODEL = Path.home() / "frontier_refs/xfaces/models/face_landmarker.task"

# MediaPipe face-mesh index sets (canonical 468 + 10 iris points)
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176,
             149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
EYE_R = [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7]       # subject's right (image left)
EYE_L = [263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249]    # subject's left (image right)
BROW_R_UP = [70, 63, 105, 66, 107]            # outer → inner, upper edge
BROW_L_UP = [300, 293, 334, 296, 336]
LIPS_OUT = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146]
LIPS_IN = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95]
NOSE_TIP, NOSE_BOT, FOREHEAD, CHIN, MID_EYES = 1, 2, 10, 152, 168


# ── video in / out ────────────────────────────────────────────────────────────────────────────────────────────────
def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate,nb_frames:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    s = d["streams"][0]
    num, den = (s.get("r_frame_rate") or "30/1").split("/")
    return int(s["width"]), int(s["height"]), float(num) / max(1.0, float(den)), float(d["format"].get("duration") or 0)


def frames(path, fps, seconds=None):
    """RGB uint8 frames of `path` resampled to `fps` (nearest frame), streamed."""
    w, h, _, dur = probe(path)
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    if seconds:
        cmd += ["-t", f"{float(seconds):.3f}"]
    cmd += ["-vf", f"fps={fps}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n = w * h * 3
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.wait()


class WebmWriter:
    def __init__(self, path, w, h, fps, crf=22):
        self.p = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
             "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", str(crf), "-deadline", "good",
             "-cpu-used", "3", "-row-mt", "1", "-auto-alt-ref", "0", "-g", str(int(fps)), str(path)],
            stdin=subprocess.PIPE)

    def write(self, rgba):
        self.p.stdin.write(np.ascontiguousarray(rgba, dtype=np.uint8).tobytes())

    def close(self):
        self.p.stdin.close()
        if self.p.wait() != 0:
            raise RuntimeError("ffmpeg (webm) failed")


# ── landmarks ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _landmarker(video=True):
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    opts = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO if video else vision.RunningMode.IMAGE,
        num_faces=6, min_face_detection_confidence=0.4, min_face_presence_confidence=0.4, min_tracking_confidence=0.4)
    return mp, vision.FaceLandmarker.create_from_options(opts)


def track_frames(rgb_frames, fps):
    """[[face, …] per frame] with face = (478, 2) float32 pixel coords; faces keep their identity (order) across frames
    (matched by the nose tip), then every landmark track is smoothed with a centred Gaussian (no lag)."""
    mp, det = _landmarker(True)
    raw = []
    for i, fr in enumerate(rgb_frames):
        h, w = fr.shape[:2]
        r = det.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(fr)),
                                 int(round(i * 1000.0 / fps)))
        faces = []
        for lm in r.face_landmarks:
            faces.append(np.array([[p.x * w, p.y * h] for p in lm], np.float32))
        raw.append(faces)
    det.close()
    # identity: the first frame with the most faces defines the slots, left → right
    n = max((len(f) for f in raw), default=0)
    if n == 0:
        return [[] for _ in raw], 0
    first = next(i for i, f in enumerate(raw) if len(f) == n)
    slots = sorted(raw[first], key=lambda a: a[NOSE_TIP, 0])
    tracks = [[None] * len(raw) for _ in range(n)]
    for k in range(n):
        tracks[k][first] = slots[k]
    for order in (range(first + 1, len(raw)), range(first - 1, -1, -1)):
        prev = list(slots)
        for i in order:
            used = set()
            for k in range(n):
                best, bd = None, 1e9
                for j, f in enumerate(raw[i]):
                    if j in used:
                        continue
                    d = float(np.linalg.norm(f[NOSE_TIP] - prev[k][NOSE_TIP]))
                    if d < bd:
                        best, bd = j, d
                scale = float(np.linalg.norm(prev[k][FOREHEAD] - prev[k][CHIN])) or 100.0
                if best is not None and bd < 0.6 * scale:
                    used.add(best)
                    tracks[k][i] = raw[i][best]
                    prev[k] = raw[i][best]
    # fill gaps (hold the nearest known frame) and smooth
    out_tracks = []
    for k in range(n):
        tr = tracks[k]
        known = [i for i, v in enumerate(tr) if v is not None]
        if not known:
            continue
        arr = np.zeros((len(tr), 478, 2), np.float32)
        for i in range(len(tr)):
            j = min(known, key=lambda q: abs(q - i))
            arr[i] = tr[j]
        sig = 1.1
        rad = 3
        ker = np.exp(-0.5 * (np.arange(-rad, rad + 1) / sig) ** 2)
        ker /= ker.sum()
        pad = np.concatenate([arr[:1].repeat(rad, 0), arr, arr[-1:].repeat(rad, 0)], 0)
        sm = np.zeros_like(arr)
        for o, wgt in enumerate(ker):
            sm += wgt * pad[o:o + len(arr)]
        out_tracks.append(sm)
    per_frame = [[t[i] for t in out_tracks] for i in range(len(raw))]
    return per_frame, len(out_tracks)


# ── keying ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _ycc(rgb):
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb).astype(np.float32)


class Keyer:
    """Chroma key of the plate colour, held inside a band around the still cut-out's silhouette (the subject only moves
    a little), with despill and a soft edge."""

    def __init__(self, key_rgb, still_alpha, w, h, motion_px=None):
        self.key = np.array(key_rgb, np.float32)
        a = cv2.resize(still_alpha, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        self.still = a
        m = (a > 0.5).astype(np.uint8)
        R = int(motion_px or max(24, round(0.07 * h)))
        k_out = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * R + 1, 2 * R + 1))
        self.outer = cv2.GaussianBlur(cv2.dilate(m, k_out).astype(np.float32), (0, 0), R / 4)
        Ri = max(10, int(R * 0.7))
        k_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * Ri + 1, 2 * Ri + 1))
        self.inner = cv2.GaussianBlur(cv2.erode(m, k_in).astype(np.float32), (0, 0), Ri / 4)
        self.bgmask = cv2.dilate(m, k_out) == 0
        self.ref_cc = None

    def alpha(self, rgb):
        ycc = _ycc(rgb)
        bgpx = rgb[self.bgmask] if self.bgmask.any() else rgb.reshape(-1, 3)
        bg = np.median(bgpx.reshape(-1, 3)[:: max(1, len(bgpx) // 20000)], axis=0).astype(np.float32)
        bg_cc = _ycc(bg.reshape(1, 1, 3).astype(np.uint8))[0, 0]
        d = np.sqrt((ycc[..., 1] - bg_cc[1]) ** 2 + (ycc[..., 2] - bg_cc[2]) ** 2)
        a = np.clip((d - 14.0) / (46.0 - 14.0), 0, 1)
        a = a * a * (3 - 2 * a)
        a = np.minimum(a, self.outer)
        a = np.maximum(a, self.inner)
        # specks: open, then keep components that touch the still silhouette
        bin_ = (a > 0.5).astype(np.uint8)
        nlab, lab, stats, _ = cv2.connectedComponentsWithStats(bin_, 8)
        if nlab > 2:
            keep = np.zeros(nlab, bool)
            stillm = self.still > 0.5
            for j in range(1, nlab):
                if stats[j, cv2.CC_STAT_AREA] > 0.002 * a.size or (stillm & (lab == j)).any():
                    keep[j] = True
            drop = ~keep[lab] & (lab > 0)
            a[drop] = 0
        a = cv2.GaussianBlur(a, (0, 0), 0.7)
        return a, bg

    @staticmethod
    def despill(rgb, a, bg):
        """Push the key colour out of the subject's edge band (luminance kept: the removed spill comes back as grey),
        and out of the inside only where it is extreme."""
        f = rgb.astype(np.float32)
        ch = int(np.argmax(bg))                  # the dominant key channel (1 = green)
        o = [c for c in range(3) if c != ch]
        lim = np.maximum(f[..., o[0]], f[..., o[1]])
        hard = (a < 0.985).astype(np.uint8)
        band = cv2.dilate(hard, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))).astype(np.float32)
        band = cv2.GaussianBlur(band, (0, 0), 2.0)                 # 1 near/inside the edge, 0 deep inside
        cap = lim + 80.0 * (1.0 - band)
        spill = np.clip(f[..., ch] - cap, 0, None)
        f[..., ch] -= spill
        f[..., o[0]] += spill * 0.30                               # keep the brightness of the pixel
        f[..., o[1]] += spill * 0.30
        wisp = np.clip((0.55 - a) / 0.4, 0, 1)[..., None] * band[..., None]   # thin hair strands: neutral, not green
        lum = (f @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
        f = f * (1 - 0.5 * wisp) + lum * 0.5 * wisp
        return np.clip(f, 0, 255).astype(np.uint8)


def erase(a, rgb, rules):
    """Remove leftovers of the original photo that the cut-out kept (a chair arm …): rules in frame px
    [{"rect": [x0, y0, x1, y1], "rule": "grey" | "all", "lum": [lo, hi]}]."""
    for r in rules or []:
        x0, y0, x1, y1 = [int(v) for v in r["rect"]]
        sub = rgb[y0:y1, x0:x1].astype(np.int32)
        if r.get("rule", "grey") == "all":
            m = np.ones(sub.shape[:2], bool)
        else:
            lum = sub.mean(2)
            sat = sub.max(2) - sub.min(2)
            lo, hi = r.get("lum", [55, 255])
            m = (lum >= lo) & (lum <= hi) & (sat < int(r.get("sat", 60)))
        m = cv2.dilate(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        a[y0:y1, x0:x1][m] = 0
    return a


# ── face masks ────────────────────────────────────────────────────────────────────────────────────────────────────
def _norm(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else v


def _chaikin(pts, it=2, closed=True):
    p = np.asarray(pts, np.float32)
    for _ in range(it):
        q = np.roll(p, -1, 0) if closed else p[1:]
        a = p if closed else p[:-1]
        new = np.empty((len(a) * 2, 2), np.float32)
        new[0::2] = 0.75 * a + 0.25 * q
        new[1::2] = 0.25 * a + 0.75 * q
        p = new if closed else np.vstack([p[:1], new, p[-1:]])
    return p


class Geo:
    """Face frame from 478 landmarks: up / right unit vectors (image px), eye centres and widths, mouth."""

    def __init__(self, lm):
        self.lm = lm
        self.up = _norm(lm[FOREHEAD] - lm[CHIN])
        self.right = np.array([-self.up[1], self.up[0]], np.float32)
        if np.dot(self.right, lm[263] - lm[33]) < 0:           # image-right must point from the right eye to the left eye
            self.right = -self.right
        self.fh = float(np.linalg.norm(lm[FOREHEAD] - lm[CHIN]))
        self.eye = {}
        for side, idx, a, b in (("R", EYE_R, 33, 133), ("L", EYE_L, 263, 362)):
            self.eye[side] = (lm[idx].mean(0), float(np.linalg.norm(lm[a] - lm[b])), lm[idx])
        self.mw = float(np.linalg.norm(lm[61] - lm[291]))

    def at(self, c, du, dr):
        return c + self.up * du + self.right * dr


def _diamond(g, side):
    c, ew, _ = g.eye[side]
    top, bot, half = 1.50 * ew, 1.48 * ew, 0.62 * ew
    P = [g.at(c, top, 0), g.at(c, 0.05 * ew, half), g.at(c, -bot, 0), g.at(c, 0.05 * ew, -half)]
    out = []
    for i in range(4):                                         # slightly convex sides
        a, b = P[i], P[(i + 1) % 4]
        mid = 0.5 * (a + b)
        bulge = _norm(mid - c) * 0.06 * ew
        for s in np.linspace(0, 1, 7)[:-1]:
            out.append((1 - s) ** 2 * a + 2 * (1 - s) * s * (mid + bulge) + s * s * b)
    return np.array(out, np.float32)


def _brow(g, side):
    c, ew, _ = g.eye[side]
    base = g.at(c, 1.62 * ew, 0)
    pts_top, pts_bot = [], []
    for s in np.linspace(-1, 1, 15):
        x = s * 0.58 * ew
        y = 0.20 * ew * (1 - s * s)                             # arch
        th = 0.11 * ew * (1 - 0.75 * s * s)                     # tapered stroke
        pts_top.append(g.at(base, y + th / 2, x))
        pts_bot.append(g.at(base, y - th / 2, x))
    return np.array(pts_top + pts_bot[::-1], np.float32)


def _mouth(g):
    lm = g.lm
    m = lm[LIPS_OUT].mean(0)
    mw = g.mw
    outer = lm[LIPS_OUT]
    pts = []
    for p in outer:
        v = p - m
        r = float(np.dot(v, g.right)) / (0.5 * mw + 1e-6)          # −1 left corner … +1 right corner
        u = float(np.dot(v, g.up))
        grow = 0.10 * mw if u >= 0 else 0.15 * mw                  # upper lip edge up a little, lower lip down more
        q = p + _norm(v) * grow
        q = q - g.up * (0.30 * mw * abs(r) ** 3)                   # pull the corners down: the sad mouth
        q = q + g.right * (0.10 * mw * r * abs(r))                 # and a little wider
        pts.append(q)
    return _chaikin(pts, 2)


def _nose(g):
    lm = g.lm
    c = 0.7 * lm[NOSE_TIP] + 0.3 * lm[NOSE_BOT]
    ew = 0.5 * (g.eye["R"][1] + g.eye["L"][1])
    return c, 0.40 * ew


def _base(g):
    lm = g.lm
    pts = []
    eye_line = 0.5 * (g.eye["R"][0] + g.eye["L"][0])
    for i in FACE_OVAL:
        p = lm[i].copy()
        if np.dot(p - eye_line, g.up) > 0:                          # forehead: reach towards the hairline
            p = p + g.up * 0.13 * g.fh
        pts.append(p)
    return _chaikin(pts, 1)


def _poly_mask(shape_hw, polys, holes=(), ss=4, feather=0.8, origin=(0, 0)):
    """Anti-aliased mask (float32 0..1) of polygons minus holes, drawn at ss× and box-filtered down."""
    h, w = shape_hw
    m = np.zeros((h * ss, w * ss), np.uint8)
    ox, oy = origin

    def P(poly):
        return np.round((np.asarray(poly, np.float32) - [ox, oy]) * ss).astype(np.int32).reshape(-1, 1, 2)
    for poly in polys:
        cv2.fillPoly(m, [P(poly)], 255, lineType=cv2.LINE_8)
    for poly in holes:
        cv2.fillPoly(m, [P(poly)], 0, lineType=cv2.LINE_8)
    out = cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    if feather > 0:
        out = cv2.GaussianBlur(out, (0, 0), feather)
    return out


def _circle_mask(shape_hw, c, r, ss=4, feather=0.8, origin=(0, 0)):
    h, w = shape_hw
    m = np.zeros((h * ss, w * ss), np.uint8)
    cv2.circle(m, (int(round((c[0] - origin[0]) * ss)), int(round((c[1] - origin[1]) * ss))), int(round(r * ss)), 255, -1)
    out = cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    return cv2.GaussianBlur(out, (0, 0), feather) if feather > 0 else out


CLOWN = {"white": (243, 241, 237), "blue": (34, 92, 214), "red": (214, 26, 44)}


def paint_clown(rgb, a_subj, faces, reveal):
    """Paint the sad-clown make-up on every face in `faces` (list of (lm, k)); reveal[k] = y_edge (image px): rows
    above it show the paint (None = fully painted, -inf = nothing yet). Shading of the face is kept."""
    out = rgb.astype(np.float32)
    H, W = rgb.shape[:2]
    for lm, k in faces:
        edge = reveal.get(k, None)
        if edge is not None and edge == -np.inf:
            continue
        g = Geo(lm)
        base = _base(g)
        dia = [_diamond(g, "R"), _diamond(g, "L")]
        brows = [_brow(g, "R"), _brow(g, "L")]
        mouth = _mouth(g)
        nc, nr = _nose(g)
        allp = np.vstack([base] + dia + brows + [mouth])
        x0, y0 = np.floor(allp.min(0) - 6).astype(int)
        x1, y1 = np.ceil(allp.max(0) + 6).astype(int)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 8 or y1 - y0 < 8:
            continue
        roi = out[y0:y1, x0:x1]
        hw = roi.shape[:2]
        o = (x0, y0)
        eyes = [g.eye["R"][2], g.eye["L"][2]]
        lips_in = g.lm[LIPS_IN]
        # shading from the face itself: luminance relative to the bright skin, plus fine texture
        L = cv2.cvtColor(np.clip(roi, 0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
        Ls = cv2.GaussianBlur(L, (0, 0), 1.2)
        face_m = _poly_mask(hw, [base], eyes + [lips_in], origin=o, feather=1.0)
        sel = Ls[face_m > 0.5]
        Lref = float(np.percentile(sel, 80)) if sel.size else 180.0
        shade = np.clip(Ls / max(Lref, 1.0), 0.45, 1.12) ** 0.85
        fc = g.lm[FACE_OVAL].mean(0)
        yy_, xx_ = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        rx_ = max(8.0, float(np.ptp(g.lm[FACE_OVAL][:, 0])) / 2)
        ry_ = max(8.0, float(np.ptp(g.lm[FACE_OVAL][:, 1])) / 2)
        dist_ = np.sqrt(((xx_ - fc[0]) / rx_) ** 2 + ((yy_ - fc[1]) / ry_) ** 2)
        shade = shade * (1.0 - 0.22 * np.clip(dist_, 0, 1.2) ** 2.2)
        detail = (L - cv2.GaussianBlur(L, (0, 0), 3.0)) * 0.55
        spec = np.clip(Ls - Lref * 1.04, 0, None) * 0.5
        hsv = cv2.cvtColor(np.clip(roi, 0, 255).astype(np.uint8), cv2.COLOR_RGB2HSV).astype(np.float32)
        hue = hsv[..., 0]                                            # OpenCV hue 0..180: skin ≈ 0-17 (and 170-180)
        hd = np.minimum(np.abs(hue - 9.0), 180.0 - np.abs(hue - 9.0))
        skin = np.clip((16.0 - hd) / 6.0, 0, 1) * np.clip((hsv[..., 1] - 18.0) / 25.0, 0, 1)
        skin = np.maximum(skin, np.clip((hsv[..., 2] - 235.0) / 15.0, 0, 1))   # blown-out highlights on the skin
        skin = cv2.morphologyEx(skin, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        skin = cv2.GaussianBlur(skin, (0, 0), 1.6)
        inner = _poly_mask(hw, [g.lm[FACE_OVAL]], origin=o, feather=3.0)   # the inner face is skin whatever its hue
        skin = np.maximum(skin, cv2.erode(inner, np.ones((9, 9), np.uint8)))
        if edge is None:
            rev = np.ones(hw, np.float32)
        else:
            yy = np.arange(y0, y1, dtype=np.float32)[:, None]
            rev = np.clip((edge - yy) + 0.5, 0, 1) * np.ones((1, hw[1]), np.float32)
        sub = a_subj[y0:y1, x0:x1]

        def lay(mask, col, opac=1.0, shade_k=1.0):
            nonlocal roi
            c = np.array(col, np.float32)[None, None, :]
            painted = c * (1 - shade_k + shade_k * shade[..., None]) + detail[..., None] + spec[..., None]
            al = np.clip(mask * opac * rev * sub, 0, 1)[..., None]
            roi = roi * (1 - al) + np.clip(painted, 0, 255) * al
        base_m = _poly_mask(hw, [base], eyes + [lips_in], origin=o, feather=1.6) * skin
        lay(base_m, CLOWN["white"], 0.95)
        lay(_poly_mask(hw, dia, eyes, origin=o, feather=0.9), CLOWN["blue"], 0.97)
        lay(_poly_mask(hw, brows, origin=o, feather=0.7), CLOWN["red"], 0.97)
        lay(_poly_mask(hw, [mouth], [lips_in], origin=o, feather=0.9), CLOWN["red"], 0.97)
        nm = _circle_mask(hw, nc, nr, origin=o, feather=0.9)
        lay(nm, CLOWN["red"], 1.0, shade_k=0.6)
        hl = _circle_mask(hw, nc + (-0.32 * nr) * g.right + (0.36 * nr) * g.up, 0.30 * nr, origin=o, feather=0.25 * nr)
        roi = roi * (1 - 0.55 * (hl * rev * sub)[..., None]) + 255 * 0.55 * (hl * rev * sub)[..., None]
        out[y0:y1, x0:x1] = roi
    return np.clip(out, 0, 255).astype(np.uint8)


def paint_box(lm):
    """(y_top, y_bottom) of the painted area — the reveal wipes between them."""
    g = Geo(lm)
    allp = np.vstack([_base(g), _diamond(g, "R"), _diamond(g, "L"), _brow(g, "R"), _brow(g, "L"), _mouth(g)])
    return float(allp[:, 1].min()) - 2, float(allp[:, 1].max()) + 2


def _bounce(x):
    """ease-out bounce 0 → 1 (a crown dropped onto the head)."""
    x = min(1.0, max(0.0, x))
    n, d = 7.5625, 2.75
    if x < 1 / d:
        return n * x * x
    if x < 2 / d:
        x -= 1.5 / d
        return n * x * x + 0.75
    if x < 2.5 / d:
        x -= 2.25 / d
        return n * x * x + 0.9375
    x -= 2.625 / d
    return n * x * x + 0.984375


_PROPS = {}


def _prop_img(path):
    if path not in _PROPS:
        im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if im is None or im.shape[2] != 4:
            raise SystemExit(f"prop {path}: needs an RGBA png")
        im = cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA)
        ys, xs = np.where(im[..., 3] > 12)
        _PROPS[path] = im[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return _PROPS[path]


def paint_prop(rgb, a_subj, faces, progress, spec):
    """A face-anchored prop (crown, …) that DROPS onto the head (bounce) and then moves with it: bottom-centre on the
    head top (forehead top + lift × face height), width = width × face width, rolled with the eye line. Returns
    (rgb, alpha) — the prop also extends the subject's alpha above the head."""
    prop = _prop_img(spec["src"])
    out, a = rgb.astype(np.float32), a_subj.copy()
    H, W = rgb.shape[:2]
    for lm, k in faces:
        pr = progress.get(k)
        if pr is None or pr <= 0:
            continue
        g = Geo(lm)
        face_w = float(np.linalg.norm(lm[454] - lm[234]))
        v = lm[263] - lm[33]
        roll = math.degrees(math.atan2(float(v[1]), float(v[0])))
        e = _bounce(pr / float(spec.get("drop_dur_rel", 1.0)))
        base = lm[FOREHEAD] + g.up * float(spec.get("lift", 0.22)) * g.fh + g.up * (1 - e) * float(spec.get("drop", 0.9)) * g.fh
        pw, ph = prop.shape[1], prop.shape[0]
        s = float(spec.get("width", 1.35)) * face_w / pw
        M = cv2.getRotationMatrix2D((pw / 2.0, float(ph)), -roll, s)
        src_pt = M @ np.array([pw / 2.0, float(ph), 1.0])
        M[:, 2] += base - src_pt
        warped = cv2.warpAffine(prop, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        al = warped[..., 3:4].astype(np.float32) / 255.0 * min(1.0, pr * 5.0)
        out = out * (1 - al) + warped[..., :3].astype(np.float32) * al
        a = np.maximum(a, al[..., 0])
    return np.clip(out, 0, 255).astype(np.uint8), a


PRESETS = {"clown": paint_clown}


# ── glint + grade ─────────────────────────────────────────────────────────────────────────────────────────────────
def glint(rgb, a, box, tau, g):
    """A diagonal sheen sweeping left → right across the subject (inside its alpha)."""
    t0, dur = float(g.get("t0", 0)), float(g.get("dur", 0.5))
    if tau < t0 or tau > t0 + dur:
        return rgb
    x0, y0, x1, y1 = box
    s = (tau - t0) / dur
    s = s * s * (3 - 2 * s)
    ang = math.radians(float(g.get("angle", 20)))
    H, W = rgb.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    proj = xx * math.cos(ang) + yy * math.sin(ang)
    lo = x0 * math.cos(ang) + y0 * math.sin(ang) - 0.3 * (x1 - x0)
    hi = x1 * math.cos(ang) + y1 * math.sin(ang) + 0.3 * (x1 - x0)
    c = lo + (hi - lo) * s
    wdt = float(g.get("width", 0.12)) * W
    band = np.exp(-0.5 * ((proj - c) / (0.35 * wdt)) ** 2)
    add = band * a * float(g.get("alpha", 0.35)) * 255.0
    return np.clip(rgb.astype(np.float32) + add[..., None], 0, 255).astype(np.uint8)


def grade(rgb, gr):
    if not gr:
        return rgb
    f = rgb.astype(np.float32) / 255.0
    b, c, s, warm = float(gr.get("bright", 1)), float(gr.get("contrast", 1)), float(gr.get("sat", 1)), float(gr.get("warm", 0))
    f = (f - 0.5) * c + 0.5
    f = f * b
    lum = f @ np.array([0.299, 0.587, 0.114], np.float32)
    f = lum[..., None] + (f - lum[..., None]) * s
    if warm:
        f[..., 0] *= 1 + warm
        f[..., 2] *= 1 - warm
    return np.clip(f * 255.0, 0, 255).astype(np.uint8)


def rim_light(rgb, a, r):
    """Light wrap: the coloured light behind the subject spills over its edges (strongest on the sides and top)."""
    px = float(r.get("px", 14))
    col = np.array(r.get("color", [255, 40, 80]), np.float32)
    inner = cv2.GaussianBlur(a, (0, 0), px)
    band = np.clip(a - inner, 0, 1) * 2.2                      # inside the silhouette, near its edge
    if r.get("top_bias", 0.5):
        h = a.shape[0]
        band *= (1.0 - float(r.get("top_bias", 0.5)) * np.linspace(0, 1, h, dtype=np.float32))[:, None]
    add = np.clip(band, 0, 1)[..., None] * float(r.get("alpha", 0.45))
    f = rgb.astype(np.float32)
    f = f + (col[None, None, :] - f * 0.35) * add                # screen-ish: brighter and tinted
    return np.clip(f, 0, 255).astype(np.uint8)


# ── bake ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def bake(job):
    src, fps = Path(job["src"]), float(job.get("fps", 30))
    secs = job.get("seconds")
    W, H, _, _ = probe(src)
    still = cv2.imread(str(job["still_alpha"]), cv2.IMREAD_UNCHANGED)
    if still is None:
        raise SystemExit(f"no still alpha {job['still_alpha']}")
    if still.ndim == 3:
        still = still[..., 3] if still.shape[2] == 4 else cv2.cvtColor(still, cv2.COLOR_BGR2GRAY)
    keyer = Keyer(job.get("key", [0, 177, 64]), still, W, H, job.get("motion_px"))
    # pass 1: landmarks (only when a mask is painted)
    paint = job.get("paint")
    lms, nf = [], 0
    if paint:
        lms, nf = track_frames(frames(src, fps, secs), fps)
    # crop: where the subject can be (the keyer's outer band), padded, even sizes
    ys, xs = np.where(keyer.outer > 0.01)
    x0, x1 = max(0, xs.min() - 8), min(W, xs.max() + 9)
    y0, y1 = max(0, ys.min() - 8), min(H, ys.max() + 9)
    if paint and paint.get("preset") == "prop" and lms:            # room above the head for the prop
        top = min(float(f[:, 1].min()) for fr in lms for f in fr) if any(lms) else y0
        fhm = max(float(np.linalg.norm(f[FOREHEAD] - f[CHIN])) for fr in lms for f in fr) if any(lms) else 0
        y0 = int(max(0, min(y0, top - (float(paint.get("lift", 0.30)) + 1.25) * fhm)))
        xc = 0.5 * (x0 + x1)
        x0, x1 = int(max(0, min(x0, xc - 1.0 * fhm * 2))), int(min(W, max(x1, xc + 1.0 * fhm * 2)))
    if (x1 - x0) % 2:
        x1 -= 1
    if (y1 - y0) % 2:
        y1 -= 1
    box = (int(x0), int(y0), int(x1), int(y1))
    out = Path(job["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    wr = WebmWriter(out, x1 - x0, y1 - y0, int(round(fps)), int(job.get("crf", 22)))
    reveal_sched = {}
    if paint and nf:
        which = paint.get("faces", "all")
        ks = list(range(nf)) if which == "all" else [int(k) for k in which]
        # first face to paint = the highest face (smallest top y), then the next, stagger apart
        ref = lms[min(len(lms) - 1, int(float(paint.get("t0", 0)) * fps))]
        tops = sorted(ks, key=lambda k: paint_box(ref[k])[0] if k < len(ref) else 1e9)
        for rank, k in enumerate(tops):
            reveal_sched[k] = float(paint.get("t0", 0)) + rank * float(paint.get("stagger", 0.035))
    previews = sorted(float(t) for t in (job.get("preview") or []))
    pv_dir = out.parent / (out.stem + "_preview")
    if previews:
        pv_dir.mkdir(exist_ok=True)
    gl = job.get("glint")
    n = 0
    bbox_hist = []
    for i, fr in enumerate(frames(src, fps, secs)):
        tau = i / fps
        a, bg = keyer.alpha(fr)
        if job.get("erase"):
            a = erase(a, fr, job["erase"])
        rgb = Keyer.despill(fr, a, bg)
        rgb = grade(rgb, job.get("grade"))
        if job.get("rim"):
            rgb = rim_light(rgb, a, job["rim"])
        if paint and nf and i < len(lms):
            faces = [(lms[i][k], k) for k in reveal_sched if k < len(lms[i])]
            rev = {}
            dur = float(paint.get("dur", 0.18))
            for lm, k in faces:
                tk = reveal_sched[k]
                if tau < tk:
                    rev[k] = -np.inf
                elif tau >= tk + dur:
                    rev[k] = None
                else:
                    yt, yb = paint_box(lm)
                    rev[k] = yt + (yb - yt) * (tau - tk) / dur
            if paint.get("preset") == "prop":
                prog = {k: (tau - reveal_sched[k]) / float(paint.get("drop_dur", 0.5)) for _, k in faces}
                rgb, a = paint_prop(rgb, a, faces, prog, paint)
            else:
                rgb = PRESETS[paint.get("preset", "clown")](rgb, a, faces, rev)
        if gl:
            ys_, xs_ = np.where(a > 0.5)
            sb = (xs_.min(), ys_.min(), xs_.max(), ys_.max()) if len(xs_) else box
            rgb = glint(rgb, a, sb, tau, gl)
        ef = float(job.get("edge_fade_bottom", 0.05))
        if ef > 0:                                                  # the plate's bottom is the photo's crop line: never a hard edge
            n_ = max(2, int(ef * H))
            a[H - n_:] *= np.linspace(1.0, 0.0, n_, dtype=np.float32)[:, None] ** 1.5
        rgba = np.dstack([rgb, np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8)])[y0:y1, x0:x1]
        wr.write(rgba)
        if previews and abs(previews[0] - tau) < 0.5 / fps:
            previews.pop(0)
            chk = np.full_like(rgba[..., :3], 96)
            al = rgba[..., 3:4].astype(np.float32) / 255.0
            comp = (rgba[..., :3] * al + chk * (1 - al)).astype(np.uint8)
            cv2.imwrite(str(pv_dir / f"t{tau:05.2f}.jpg"), cv2.cvtColor(comp, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])
        n += 1
        if i % 15 == 0:
            ys_, xs_ = np.where(a > 0.5)
            if len(xs_):
                bbox_hist.append([round(tau, 3), int(xs_.min()), int(ys_.min()), int(xs_.max()), int(ys_.max())])
    wr.close()
    face_boxes = []
    if lms:
        for i in range(0, len(lms), max(1, int(fps // 2))):
            fb = []
            for lm in lms[i]:
                xs_, ys_ = lm[:, 0], lm[:, 1]
                fb.append([round(float(xs_.min()), 1), round(float(ys_.min()), 1), round(float(xs_.max()), 1), round(float(ys_.max()), 1)])
            face_boxes.append([round(i / fps, 3), fb])
    info = {"webm": str(out), "fps": fps, "frames": n, "seconds": round(n / fps, 3), "plate": [W, H], "crop": list(box),
            "faces": nf, "face_boxes": face_boxes, "subject_boxes": bbox_hist, "paint": paint, "reveal": reveal_sched,
            "glint": gl}
    Path(str(out) + ".json").write_text(json.dumps(info, indent=1))
    return info


def main(argv):
    if len(argv) >= 2 and argv[0] == "bake":
        info = bake(json.loads(Path(argv[1]).read_text()))
        print(json.dumps({k: info[k] for k in ("webm", "frames", "seconds", "crop", "faces")}))
        return 0
    if len(argv) >= 3 and argv[0] == "track":
        fps = float(argv[3]) if len(argv) > 3 else 30.0
        lms, nf = track_frames(frames(argv[1], fps), fps)
        Path(argv[2]).write_text(json.dumps({"fps": fps, "faces": nf,
                                             "frames": [[f.round(2).tolist() for f in fr] for fr in lms]}))
        print(json.dumps({"frames": len(lms), "faces": nf}))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
