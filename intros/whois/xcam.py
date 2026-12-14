"""xcam.py — a tiny 2.5D "camera filming flat things" renderer (numpy + OpenCV).

Flat pictures (screenshots, photos, windows) are planes in front of a pinhole camera: each one is drawn with a
perspective homography, motion-blurred by sub-frame samples, defocused by a per-pixel circle of confusion (depth of the
tilted plane, or an iris ellipse in screen space), then the frame gets the "camera filming a monitor" finish: lateral
chroma, bloom, unsharp halo, horizontal-heavy vignette, aperture-grille lines, fine grain.

Everything is float32 premultiplied RGBA in [0, 1]; frames are written as rgb24 to an ffmpeg pipe.
"""
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np

W, H, FPS = 1920, 1080, 30


# ── textures ────────────────────────────────────────────────────────────────────────────────────
class Tex:
    """An RGBA picture with a mip pyramid. Levels are kept as premultiplied uint8 (a DSF-6 page is 8640 px wide: float32
    would cost ~0.5 GB per texture); warp() converts only the 1920×1080 result to float."""

    def __init__(self, img):
        if isinstance(img, (str, Path)):
            a = cv2.imread(str(img), cv2.IMREAD_UNCHANGED)
            if a is None:
                raise FileNotFoundError(img)
            if a.ndim == 2:
                a = cv2.cvtColor(a, cv2.COLOR_GRAY2BGRA)
            elif a.shape[2] == 3:
                a = cv2.cvtColor(a, cv2.COLOR_BGR2BGRA)
            a = cv2.cvtColor(a, cv2.COLOR_BGRA2RGBA)
        else:
            a = img
            if a.dtype != np.uint8:
                a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
            if a.shape[2] == 3:
                a = np.dstack([a, np.full(a.shape[:2], 255, np.uint8)])
        if a.shape[2] == 4 and a[..., 3].min() < 255:            # premultiply only when there is transparency
            al = a[..., 3:4].astype(np.uint16)
            a = a.copy()
            a[..., :3] = ((a[..., :3].astype(np.uint16) * al + 127) // 255).astype(np.uint8)
        self.levels = [np.ascontiguousarray(a)]
        self.h, self.w = a.shape[:2]

    def level(self, k):
        while len(self.levels) <= k:
            prev = self.levels[-1]
            if min(prev.shape[:2]) < 8:
                break
            self.levels.append(cv2.resize(prev, (prev.shape[1] // 2, prev.shape[0] // 2), interpolation=cv2.INTER_AREA))
        return self.levels[min(k, len(self.levels) - 1)]


def rot(yaw, pitch, roll):
    """Rotation of a plane (degrees): yaw about y (NEGATIVE turns the right side away from the camera), pitch about x
    (NEGATIVE tips the bottom toward the camera), roll about the view axis (positive = clockwise on screen)."""
    y, p, r = map(math.radians, (yaw, pitch, roll))
    Ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    Rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    Rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


class Plane:
    """A texture placed so that texture point `anchor` (px) lands on screen point `at` (px) with `scale` screen px per
    texture px there, seen through a pinhole of horizontal field of view `fov` (deg), tilted by yaw/pitch/roll."""

    def __init__(self, tex: Tex, anchor, at, scale, yaw=0.0, pitch=0.0, roll=0.0, fov=40.0):
        self.tex, self.anchor, self.at, self.scale = tex, np.array(anchor, float), np.array(at, float), float(scale)
        self.R = rot(yaw, pitch, roll)
        self.f = (W / 2) / math.tan(math.radians(fov) / 2)
        self.sw = 1.0                                      # world units per texture px
        self.D = self.f * self.sw / self.scale             # anchor depth

    def H(self, level=0):
        """3x3 homography: texture px (of mip `level`) → screen px."""
        s = self.sw * (2 ** level)
        C = np.array([0.0, 0.0, self.D])
        a = self.anchor / (2 ** level)
        M = np.column_stack([self.R[:, 0] * s, self.R[:, 1] * s, C - self.R @ np.array([a[0] * s, a[1] * s, 0.0])])
        K = np.array([[self.f, 0, self.at[0]], [0, self.f, self.at[1]], [0, 0, 1.0]])
        return K @ M

    def depth_at(self, xs, ys):
        """Camera depth z of the plane under screen points (arrays)."""
        Hm = self.H(0)
        Hi = np.linalg.inv(Hm)
        pts = np.stack([xs.ravel(), ys.ravel(), np.ones(xs.size)])
        uv = Hi @ pts
        uv = uv[:2] / uv[2]
        P = (self.R @ np.vstack([(uv[0] - self.anchor[0]) * self.sw, (uv[1] - self.anchor[1]) * self.sw, np.zeros(uv.shape[1])]))
        z = P[2] + self.D
        return z.reshape(xs.shape)

    def tex_to_screen(self, u, v):
        p = self.H(0) @ np.array([u, v, 1.0])
        return p[:2] / p[2]

    def local_scale(self):
        """Screen px per texture px around the anchor (for the mip choice)."""
        p0 = self.tex_to_screen(*self.anchor)
        p1 = self.tex_to_screen(self.anchor[0] + 10, self.anchor[1])
        return float(np.hypot(*(p1 - p0)) / 10)


def warp(plane: Plane):
    """The plane drawn into a W×H premultiplied RGBA frame."""
    sc = max(1e-6, plane.local_scale())
    k = max(0, int(math.floor(math.log2(1.0 / sc)))) if sc < 1 else 0
    src = plane.tex.level(k)
    out = cv2.warpPerspective(src, plane.H(k), (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return out.astype(np.float32) * (1.0 / 255.0)


# ── blur ────────────────────────────────────────────────────────────────────────────────────────
SIGMAS = [0.0, 1.2, 2.5, 5.0, 10.0, 20.0, 40.0]


def gblur(img, sigma):
    """Gaussian blur, done at a lower resolution for big sigmas."""
    if sigma <= 0.05:
        return img
    if sigma < 6:
        return cv2.GaussianBlur(img, (0, 0), sigma)
    f = 2 ** int(min(3, math.floor(math.log2(sigma / 3))))
    small = cv2.resize(img, (img.shape[1] // f, img.shape[0] // f), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), sigma / f)
    return cv2.resize(small, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)


def blur_map(img, smap):
    """Per-pixel Gaussian blur: smap (H×W sigma in px) picks between pre-blurred levels."""
    smax = float(smap.max())
    if smax <= 0.3:
        return img
    levels = [s for s in SIGMAS if s <= smax * 1.0001] + [s for s in SIGMAS if s > smax][:1]
    stack = [gblur(img, s) for s in levels]
    out = np.zeros_like(img)
    s = np.clip(smap, 0, levels[-1])
    for i in range(len(levels) - 1):
        a, b = levels[i], levels[i + 1]
        m = (s >= a) & (s <= b)
        if not m.any():
            continue
        t = ((s - a) / (b - a)).astype(np.float32)
        w = np.where(m, t, 0)[..., None]
        w0 = np.where(m, 1 - t, 0)[..., None]
        # pixels exactly on a boundary are counted twice — normalise by the weight sum below
        out += stack[i] * w0 + stack[i + 1] * w
    cnt = np.zeros(smap.shape, np.float32)
    for i in range(len(levels) - 1):
        a, b = levels[i], levels[i + 1]
        cnt += ((s >= a) & (s <= b)).astype(np.float32)
    return out / np.maximum(cnt, 1)[..., None]


def coc_depth(plane: Plane, focus_tex, k: float, grid: int = 8, near_gain: float = 1.0):
    """Sigma map from the plane's depth: k·|1 − z_f/z| (bigger toward the camera with near_gain)."""
    zf = plane.depth_at(np.array([plane.tex_to_screen(*focus_tex)[0]]), np.array([plane.tex_to_screen(*focus_tex)[1]]))[0]
    gy, gx = np.mgrid[0:H:grid, 0:W:grid].astype(np.float64)
    z = plane.depth_at(gx + grid / 2, gy + grid / 2)
    r = 1 - zf / np.maximum(z, 1e-6)
    s = np.where(r < 0, -r * near_gain, r) * k
    s = cv2.resize(s.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    return np.maximum(s, 0)


def tex_coords(plane: Plane, grid: int = 8):
    """Texture (u, v) under a coarse screen grid — for blur maps attached to the page (rows, words)."""
    gy, gx = np.mgrid[0:H:grid, 0:W:grid].astype(np.float64)
    Hi = np.linalg.inv(plane.H(0))
    pts = np.stack([gx.ravel() + grid / 2, gy.ravel() + grid / 2, np.ones(gx.size)])
    uv = Hi @ pts
    return (uv[0] / uv[2]).reshape(gx.shape), (uv[1] / uv[2]).reshape(gx.shape)


def coc_tex(plane: Plane, fn, grid: int = 8):
    """Sigma map from a function of texture coordinates fn(u, v) → sigma (screen px)."""
    u, v = tex_coords(plane, grid)
    s = fn(u, v).astype(np.float32)
    return np.maximum(cv2.resize(s, (W, H), interpolation=cv2.INTER_LINEAR), 0)


def coc_iris(cx, cy, rx, ry, k, power=1.4, base=0.0):
    """Sigma map of an iris: sharp inside the ellipse, k·(d−1)^power outside (d = elliptical distance)."""
    gy, gx = np.mgrid[0:H:4, 0:W:4].astype(np.float32)
    d = np.sqrt(((gx - cx) / rx) ** 2 + ((gy - cy) / ry) ** 2)
    s = base + k * np.maximum(d - 1, 0) ** power
    return cv2.resize(s, (W, H), interpolation=cv2.INTER_LINEAR)


# ── layers → frame ──────────────────────────────────────────────────────────────────────────────
def over(dst, src):
    """Premultiplied 'over'."""
    return src + dst * (1 - src[..., 3:4])


def render_layer(make_plane, times, sigma=None):
    """make_plane(t) → Plane; `times` = sub-frame sample times (motion blur); sigma = float, H×W map, or
    callable(plane_at_mid) → map."""
    acc = None
    planes = []
    for t in times:
        pl = make_plane(t)
        planes.append(pl)
        im = warp(pl)
        acc = im if acc is None else acc + im
    acc /= len(times)
    if sigma is not None:
        smap = sigma(planes[len(planes) // 2]) if callable(sigma) else sigma
        if np.isscalar(smap):
            acc = gblur(acc, float(smap))
        else:
            acc = blur_map(acc, smap)
    return acc


def samples(t, speed_px, shutter=0.5, most=24):
    """Sub-frame times for a frame at t: more samples when the picture moves faster (speed in px per frame)."""
    n = int(np.clip(math.ceil(abs(speed_px) * shutter / 3.0), 1, most))
    if n == 1:
        return [t]
    span = shutter / FPS
    return [t - span + span * (i + 0.5) / n for i in range(n)]


# ── finish ──────────────────────────────────────────────────────────────────────────────────────
_VIG = None
_GRILLE = None


def vignette():
    global _VIG
    if _VIG is None:
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        nx, ny = (x - W / 2) / (W / 2), (y - H / 2) / (H / 2)
        v = 1 - 0.50 * np.abs(nx) ** 2.0 - 0.13 * np.abs(ny) ** 2.2 - 0.08 * (np.abs(nx * ny)) ** 1.5
        _VIG = np.clip(v, 0, 1)[..., None]
    return _VIG


def grille(period=3.0, amp=0.05):
    global _GRILLE
    if _GRILLE is None:
        x = np.arange(W, dtype=np.float32)
        g = 1 - amp * (0.5 + 0.5 * np.cos(2 * math.pi * x / period))
        _GRILLE = np.tile(g[None, :, None], (H, 1, 1))
    return _GRILLE


def chroma(img, radial=0.0009, shift=(0.0, 0.0)):
    """Lateral chromatic aberration: R scaled out, B scaled in about the centre, plus a directional split (px) for whips."""
    out = img.copy()
    for ch, sgn in ((0, 1), (2, -1)):
        s = 1 + sgn * radial
        M = np.array([[s, 0, (1 - s) * W / 2 + sgn * shift[0]], [0, s, (1 - s) * H / 2 + sgn * shift[1]]], np.float32)
        out[..., ch] = cv2.warpAffine(img[..., ch], M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return out


def finish(rgb, look: dict, rng):
    """The filmed-monitor finish. rgb float32 H×W×3 (not premultiplied, opaque)."""
    x = rgb
    # exposure / contrast
    x = np.clip(x * look.get("gain", 1.0) + look.get("lift", 0.0), 0, 1)
    c = look.get("contrast", 1.12)
    x = np.clip((x - 0.5) * c + 0.5, 0, 1)
    # chroma (radial + directional for fast moves)
    x = chroma(x, look.get("ca", 0.0009), look.get("ca_shift", (0.0, 0.0)))
    # bloom on bright paper
    lum = x.mean(2, keepdims=True)
    br = np.clip((lum - look.get("bloom_th", 0.78)) / 0.22, 0, 1) * x
    x = x + look.get("bloom", 0.10) * gblur(br, 18)
    # unsharp halo (the reference's crisp, slightly over-sharpened text)
    us = look.get("sharpen", 0.55)
    if us > 0:
        x = x + us * (x - cv2.GaussianBlur(x, (0, 0), 1.4))
    # monitor softness first, then the aperture grille
    if look.get("soft", 0) > 0:
        x = cv2.GaussianBlur(x, (0, 0), look["soft"])
    if look.get("grille", 0) > 0:
        x = x * (1 - look["grille"] * (1 - grille()) / 0.05)
    # vignette, saturation, grain
    x = x * (1 - look.get("vig", 1.0) * (1 - vignette()))
    sat = look.get("sat", 1.0)
    if sat != 1.0:
        g = x.mean(2, keepdims=True)
        x = g + (x - g) * sat
    gr = look.get("grain", 0.018)
    if gr > 0:
        n = rng.standard_normal((H // 2, W // 2)).astype(np.float32)
        n = cv2.resize(n, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
        x = x + gr * n * (0.35 + 0.65 * np.sqrt(np.clip(x, 0, 1)))
    return np.clip(x, 0, 1)


class Writer:
    def __init__(self, out: Path, fps=FPS, crf=14):
        self.p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                                   "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
                                   "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
                                   "-color_trc", "bt709", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)

    def write(self, rgb):
        self.p.stdin.write((np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8).tobytes())

    def close(self):
        self.p.stdin.close()
        self.p.wait()


# ── motion helpers ──────────────────────────────────────────────────────────────────────────────
def spring(x):
    """Critically damped 0→1 (x in time constants)."""
    x = max(0.0, x)
    return 1 - (1 + x) * math.exp(-x)


def decay(t, tau):
    """1 at t=0 decaying to 0."""
    return math.exp(-max(0.0, t) / tau)


def ramp(t, t0, dur, power=2.6):
    """0 before t0, then accelerating to 1 at t0+dur (and beyond, keeps accelerating)."""
    if t <= t0:
        return 0.0
    return ((t - t0) / dur) ** power


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)
