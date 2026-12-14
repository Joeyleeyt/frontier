"""reenact/engine.py — the REENACT compositor (ported from ~/frontier_refs/xintros/p11/engine/reenact.py): AI stills split into depth layers, flown by a pinhole camera.

Learned from themohitart's Ceausescu edit (~/frontier_refs/xintros/p11/STUDY.md): every shot is a still cut into
layers, the camera never stops breathing, transitions happen at PEAK camera speed and are made from objects in the
scene (a passing car, a wall, a window, a head), motion blur on everything that moves.

World units = screen px at depth 1. A layer at depth z projects with S = zoom / (z - cz):
    u = W/2 + S*(X - cx),  v = H/2 + S*(Y - cy)
so a camera truck of 1 px moves a depth-1 layer 1 px and a depth-2 layer 0.5 px (real parallax), and a dolly (cz)
grows near layers faster than far ones (the window "portal").
Every frame is a pure function of t; frame(t) averages sub-frames across a 180-degree shutter (adaptive count).
"""
import math, os, numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 60
SHUTTER = 0.5 / FPS                     # 180-degree shutter


def set_res(w, h, fps=60):
    global W, H, FPS, SHUTTER
    W, H, FPS, SHUTTER = w, h, fps, 0.5 / fps


# ── time curves ────────────────────────────────────────────────────────────────────────────────────────────────
class Track:
    """keys [(t, value, slope)] — cubic Hermite between keys; slope in units/s (default 0 = ease in/out, which is a
    smoothstep: peak 1.5x the average speed). A big slope on a key = the move passes that key at speed (a speed ramp
    into / out of a transition). 'lin' as slope on BOTH ends of a segment = linear."""
    def __init__(self, keys, default=0.0):
        self.k = sorted([(float(a[0]), float(a[1]), a[2] if len(a) > 2 else 0.0) for a in keys]) if keys else []
        self.default = default

    def __call__(self, t):
        k = self.k
        if not k:
            return self.default
        if t <= k[0][0]:
            t0, v0, s0 = k[0]
            return v0 + (s0 * (t - t0) if isinstance(s0, (int, float)) else 0.0)
        if t >= k[-1][0]:
            t1, v1, s1 = k[-1]
            return v1 + (s1 * (t - t1) if isinstance(s1, (int, float)) and s1 else 0.0)
        for i in range(len(k) - 1):
            if k[i][0] <= t <= k[i + 1][0]:
                t0, v0, s0 = k[i]; t1, v1, s1 = k[i + 1]
                d = t1 - t0
                if d <= 0:
                    return v1
                x = (t - t0) / d
                if s0 == 'lin' or s1 == 'lin':
                    return v0 + (v1 - v0) * x
                m0, m1 = s0 * d, s1 * d
                h00 = 2 * x**3 - 3 * x**2 + 1; h10 = x**3 - 2 * x**2 + x
                h01 = -2 * x**3 + 3 * x**2;    h11 = x**3 - x**2
                return h00 * v0 + h10 * m0 + h01 * v1 + h11 * m1
        return k[-1][1]


def T(v):
    """a number or a Track → a callable of t"""
    if isinstance(v, Track):
        return v
    if callable(v):
        return v
    return lambda t, _v=v: _v


def ramp(t, t0, t1, ease='smooth'):
    x = 0.0 if t <= t0 else 1.0 if t >= t1 else (t - t0) / (t1 - t0)
    if ease == 'smooth':
        return x * x * (3 - 2 * x)
    if ease == 'out2':
        return 1 - (1 - x) ** 2
    if ease == 'in2':
        return x * x
    if ease == 'out3':
        return 1 - (1 - x) ** 3
    if ease == 'in3':
        return x ** 3
    return x


# ── images ─────────────────────────────────────────────────────────────────────────────────────────────────────
class Img:
    """RGBA uint8 + a mip pyramid; `grade` is baked in at load (shot grades are static).
    Lazy: a file source is decoded only when its pixels are first needed (w/h come from the header), so a render
    worker that covers a few seconds loads only the pictures of those seconds."""
    def __init__(self, src, grade=None, max_w=None, alpha=None, crop=None, pre=None, lazy=True):
        self._args = (src, grade, max_w, alpha, crop, pre)
        self._levels = None
        if isinstance(src, np.ndarray) or pre is not None or not lazy:
            self._load()
        else:
            w0, h0 = Image.open(src).size
            if crop:
                w0, h0 = crop[2] - crop[0], crop[3] - crop[1]
            if max_w and w0 > max_w:
                h0 = max(1, int(round(h0 * (max_w / w0)))); w0 = max_w
            self.w, self.h = w0, h0

    @property
    def levels(self):
        if self._levels is None:
            self._load()
        return self._levels

    @levels.setter
    def levels(self, v):
        self._levels = v

    def _load(self):
        src, grade, max_w, alpha, crop, pre = self._args
        if isinstance(src, np.ndarray):
            a = src
        else:
            a = np.asarray(Image.open(src).convert("RGBA"))
        if crop:
            x0, y0, x1, y1 = crop
            a = a[y0:y1, x0:x1]
        if max_w and a.shape[1] > max_w:
            s = max_w / a.shape[1]
            a = cv2.resize(a, (max_w, max(1, int(round(a.shape[0] * s)))), interpolation=cv2.INTER_AREA)
        a = np.ascontiguousarray(a)
        if alpha is not None:
            a[..., 3] = alpha(a) if callable(alpha) else alpha
        if pre:
            a = pre(a)
        # grade + premultiply in row blocks (no full-size float copy: big plates stay cheap to load)
        pm = np.empty_like(a)
        for r0 in range(0, a.shape[0], 384):
            blk = a[r0:r0 + 384]
            rgb = blk[..., :3].astype(np.float32) / 255.0
            if grade:
                rgb = grade(rgb)
            al = blk[..., 3:4].astype(np.float32) / 255.0
            pm[r0:r0 + 384, :, :3] = np.clip(rgb * al * 255 + 0.5, 0, 255).astype(np.uint8)
            pm[r0:r0 + 384, :, 3] = blk[..., 3]
        lv = [pm]
        while min(lv[-1].shape[:2]) > 64:
            lv.append(cv2.pyrDown(lv[-1]))
        self._levels = lv
        self.w, self.h = a.shape[1], a.shape[0]
        self.opaque = bool(a[..., 3].min() == 255)
        self._args = (None,) + self._args[1:]          # the source array is not kept

    def pick(self, e):
        """level index + its scale factor for an on-screen scale e (screen px per image px)"""
        L = 0
        while e * (2 ** L) < 0.55 and L + 1 < len(self.levels):
            L += 1
        return L


# ── grades (applied to float RGB 0..1) ─────────────────────────────────────────────────────────────────────────
def grade_fn(sat=1.0, contrast=1.0, pivot=0.45, lift=(0, 0, 0), gain=(1, 1, 1), gamma=(1, 1, 1), fade=0.0,
             shadows=(0, 0, 0), highs=(0, 0, 0), roll=0.0, bright=0.0):
    lift, gain, gamma = np.array(lift, np.float32), np.array(gain, np.float32), np.array(gamma, np.float32)
    shadows, highs = np.array(shadows, np.float32), np.array(highs, np.float32)

    def g(rgb):
        x = rgb + bright
        y = (x * np.array([0.2126, 0.7152, 0.0722], np.float32)).sum(-1, keepdims=True)
        x = y + (x - y) * sat
        x = (x - pivot) * contrast + pivot
        y = (x * np.array([0.2126, 0.7152, 0.0722], np.float32)).sum(-1, keepdims=True).clip(0, 1)
        x = x + shadows * (1 - y) ** 2 + highs * y ** 2           # split toning
        x = np.clip(x, 0, None)
        x = x * gain + lift * (1 - x)
        x = np.power(np.clip(x, 0, 1.5), 1.0 / gamma)
        if roll > 0:                                             # soft highlight roll-off (film shoulder)
            x = np.where(x > 1 - roll, 1 - roll + roll * np.tanh((x - (1 - roll)) / roll), x)
        x = fade + x * (1 - fade)
        return np.clip(x, 0, 1)
    return g


# ── layers ─────────────────────────────────────────────────────────────────────────────────────────────────────
class Layer:
    """img at depth z; (x, y) = world position of the anchor (ax, ay) of the image; k = world px per image px.
    Any of x y z k op rot can be a Track. mask(t, u0, v0, w, h) → float32 (h, w) screen-space mask or None."""
    def __init__(self, img, z=1.0, x=0.0, y=0.0, k=1.0, ax=0.5, ay=0.5, op=1.0, rot=0.0, mask=None, t0=-1e9, t1=1e9,
                 blur_dir=None, name=""):
        self.img, self.z, self.x, self.y, self.k = img, T(z), T(x), T(y), T(k)
        self.ax, self.ay, self.op, self.rot, self.mask = ax, ay, T(op), T(rot), mask
        self.t0, self.t1, self.name = t0, t1, name
        self.blur_dir = blur_dir                # (dx, dy) world → a directional pre-blur when moving fast (see draw)

    def M(self, t, cam):
        """2x3 affine image px → screen px (or None when behind the camera)"""
        cx, cy, cz, zoom, roll = cam
        dz = self.z(t) - cz
        if dz <= 1e-3:
            return None
        S = zoom / dz
        k = self.k(t)
        a = S * k
        tx = W / 2 + S * (self.x(t) - cx) - a * self.img.w * self.ax
        ty = H / 2 + S * (self.y(t) - cy) - a * self.img.h * self.ay
        M = np.array([[a, 0, tx], [0, a, ty]], np.float64)
        r = self.rot(t)
        if r:
            ox = W / 2 + S * (self.x(t) - cx); oy = H / 2 + S * (self.y(t) - cy)
            c, s = math.cos(math.radians(r)), math.sin(math.radians(r))
            R = np.array([[c, -s, ox - c * ox + s * oy], [s, c, oy - s * ox - c * oy]])
            M = R @ np.vstack([M, [0, 0, 1]])
        if roll:
            c, s = math.cos(math.radians(roll)), math.sin(math.radians(roll))
            R = np.array([[c, -s, W / 2 - c * W / 2 + s * H / 2], [s, c, H / 2 - s * W / 2 - c * H / 2]])
            M = R @ np.vstack([M, [0, 0, 1]])
        return M

    def corners(self, M):
        w, h = self.img.w, self.img.h
        P = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1], [w / 2, h / 2, 1]], np.float64)
        return P @ M.T

    def draw(self, canvas, t, cam):
        if not (self.t0 <= t < self.t1):
            return
        op = self.op(t)
        if op <= 0.002:
            return
        M = self.M(t, cam)
        if M is None:
            return
        C = self.corners(M)
        u0, v0 = max(0, int(math.floor(C[:4, 0].min()))), max(0, int(math.floor(C[:4, 1].min())))
        u1, v1 = min(W, int(math.ceil(C[:4, 0].max())) + 1), min(H, int(math.ceil(C[:4, 1].max())) + 1)
        if u1 <= u0 or v1 <= v0:
            return
        e = math.hypot(M[0, 0], M[1, 0])
        L = self.img.pick(e)
        src = self.img.levels[L]
        f = 2 ** L
        A = M.copy(); A[:, :2] *= f                                # level px → screen
        A[0, 2] -= u0; A[1, 2] -= v0
        interp = cv2.INTER_CUBIC if e * f > 1.25 else cv2.INTER_LINEAR
        out = cv2.warpAffine(src, A, (u1 - u0, v1 - v0), flags=interp, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        out = out.astype(np.float32) * (1.0 / 255.0)
        a = out[..., 3:4]
        rgb = out[..., :3]                                        # premultiplied
        if self.mask is not None:
            m = self.mask(t, u0, v0, u1 - u0, v1 - v0)
            if m is not None:
                m = m[..., None]
                a = a * m; rgb = rgb * m
        if op < 1:
            a = a * op; rgb = rgb * op
        dst = canvas[v0:v1, u0:u1]
        dst *= (1 - a)
        dst += rgb


class FX:
    """a drawn effect inside a shot: draw(canvas, t, cam, shot)"""
    def __init__(self, fn, t0=-1e9, t1=1e9):
        self.fn, self.t0, self.t1 = fn, t0, t1

    def draw(self, canvas, t, cam, shot):
        if self.t0 <= t < self.t1:
            self.fn(canvas, t, cam, shot)


class Shot:
    def __init__(self, name, layers, cam, fx=(), bg=(0, 0, 0)):
        """cam = dict of Tracks/numbers: cx cy cz zoom roll"""
        self.name, self.layers, self.fx, self.bg = name, layers, list(fx), bg
        self.cam = {k: T(cam.get(k, d)) for k, d in (("cx", 0.0), ("cy", 0.0), ("cz", 0.0), ("zoom", 1.0), ("roll", 0.0))}

    def camera(self, t):
        c = self.cam
        return (c["cx"](t), c["cy"](t), c["cz"](t), c["zoom"](t), c["roll"](t))

    def render(self, t, base=None, skip=0, only=None):
        """base: start from this canvas instead of the background; skip: leave out the first n layers;
        only: draw just these layers"""
        if base is None:
            canvas = np.empty((H, W, 3), np.float32); canvas[:] = np.array(self.bg, np.float32) / 255.0
        else:
            canvas = base
        cam = self.camera(t)
        for L in (only if only is not None else self.layers[skip:]):
            if isinstance(L, FX):
                L.draw(canvas, t, cam, self)
            else:
                L.draw(canvas, t, cam)
        if only is None:
            for f in self.fx:
                f.draw(canvas, t, cam, self)
        return canvas

    def motion(self, ta, tb):
        """max on-screen displacement (px) of any visible layer between ta and tb"""
        ca, cb = self.camera(ta), self.camera(tb)
        best = 0.0
        for L in self.layers:
            if isinstance(L, FX) or not (L.t0 <= ta < L.t1 or L.t0 <= tb < L.t1):
                continue
            Ma, Mb = L.M(ta, ca), L.M(tb, cb)
            if Ma is None or Mb is None:
                continue
            Pa, Pb = L.corners(Ma), L.corners(Mb)
            # points that are on screen (clamped) — the displacement of what we actually see
            for (xa, ya), (xb, yb) in zip(Pa, Pb):
                xa_, ya_ = min(max(xa, 0), W), min(max(ya, 0), H)
                xb_, yb_ = xb + (xa_ - xa) * (Mb[0, 0] / max(Ma[0, 0], 1e-6)), yb + (ya_ - ya) * (Mb[1, 1] / max(Ma[1, 1], 1e-6))
                best = max(best, math.hypot(xb_ - xa_, yb_ - ya_))
        return best


# ── the edit ───────────────────────────────────────────────────────────────────────────────────────────────────
class Seg:
    """[t0, t1): render(t) → canvas ; motion(ta, tb) → px"""
    def __init__(self, t0, t1, render, motion, name=""):
        self.t0, self.t1, self.render, self.motion, self.name = t0, t1, render, motion, name


def shot_seg(shot, t0, t1):
    return Seg(t0, t1, shot.render, shot.motion, shot.name)


class Edit:
    def __init__(self, segs, post=None, duration=None):
        self.segs = sorted(segs, key=lambda s: s.t0)
        self.post = post
        self.duration = duration or max(s.t1 for s in segs)

    def seg_at(self, t):
        for s in self.segs:
            if s.t0 <= t < s.t1:
                return s
        return self.segs[-1] if t >= self.segs[-1].t0 else self.segs[0]

    def raw(self, t):
        return self.seg_at(t).render(t)

    def frame(self, t, max_sub=int(os.environ.get("P11_MAXSUB", "16")), px_per_sub=float(os.environ.get("P11_PXSUB", "1.6")),
              shutter=None):
        sh = SHUTTER if shutter is None else shutter
        s = self.seg_at(t)
        ta, tb = max(t - sh / 2, s.t0), min(t + sh / 2, s.t1 - 1e-6)   # never blur across a cut
        d = s.motion(ta, tb)
        n = int(min(max_sub, max(1, math.ceil(d / px_per_sub))))
        if n == 1:
            img = s.render(t)
        else:
            img = None
            for j in range(n):
                tj = ta + (tb - ta) * (j + 0.5) / n
                r = s.render(tj)
                img = r if img is None else img + r
            img /= n
        if self.post:
            img = self.post(img, t)
        return img, n


# ── post: film look ────────────────────────────────────────────────────────────────────────────────────────────
class FilmPost:
    def __init__(self, grain=0.035, vignette=0.22, halation=0.10, soften=0.55, seed=11, n_grain=12):
        rng = np.random.default_rng(seed)
        self.g = []
        for _ in range(n_grain):
            n = rng.standard_normal((H, W)).astype(np.float32)
            n = cv2.GaussianBlur(n, (0, 0), 0.65)
            n /= n.std() + 1e-6
            self.g.append(n)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
        self.vig = (1 - vignette * np.clip(r, 0, 1) ** 2.2)[..., None].astype(np.float32)
        self.grain, self.halation, self.soften = grain, halation, soften
        self.extra = []                                        # callables (img, t) → img (flashes, leaks …)

    def __call__(self, img, t):
        if self.soften:
            img = cv2.GaussianBlur(img, (0, 0), self.soften)
        if self.halation:
            y = img.mean(-1)
            hi = np.clip((y - 0.62) / 0.38, 0, 1)
            hb = cv2.GaussianBlur(hi, (0, 0), 14 * W / 1920)
            img = img + self.halation * hb[..., None] * np.array([1.0, 0.45, 0.25], np.float32)
        for f in self.extra:
            img = f(img, t)
        img = img * self.vig
        if self.grain:
            g = self.g[int(t * 24) % len(self.g)]
            y = img.mean(-1, keepdims=True)
            amp = self.grain * (0.35 + 1.3 * y * (1 - y) * 2)
            img = img + g[..., None] * amp
        return np.clip(img, 0, 1)


# ── helpers for building shots ─────────────────────────────────────────────────────────────────────────────────
def cover_k(img, z, cam_z=0.0, zoom=1.0, margin=1.0):
    """k so that the image covers the frame at depth z for a camera at cam_z / zoom (times margin)"""
    dz = z - cam_z
    need_w, need_h = W * dz / zoom * margin, H * dz / zoom * margin
    return max(need_w / img.w, need_h / img.h)


def vline_mask(xfun, feather=2.0, keep="right"):
    """screen-space mask: 1 right (or left) of a vertical line at x = xfun(t)"""
    def m(t, u0, v0, w, h):
        x = xfun(t)
        u = np.arange(u0, u0 + w, dtype=np.float32) + 0.5
        r = np.clip((u - x) / max(feather, 1e-3) + 0.5, 0, 1)
        if keep == "left":
            r = 1 - r
        return np.broadcast_to(r[None, :], (h, w)).copy()
    return m


def text_img(lines, font_path, size, color=(14, 26, 12, 255), small_caps=0.78, tracking=0.02):
    """render text with synthetic small caps (first letter of each word full size) → RGBA np array (tight)"""
    big = ImageFont.truetype(font_path, size)
    small = ImageFont.truetype(font_path, int(round(size * small_caps)))
    asc = big.getbbox("H")[1]
    chars = []
    for word_i, word in enumerate(lines.split(" ")):
        for ci, ch in enumerate(word):
            f = big if (ci == 0 or not ch.isalpha() or small_caps >= 0.999) else small
            chars.append((ch.upper(), f))
        chars.append((" ", big))
    chars = chars[:-1]
    x = 0; boxes = []
    for ch, f in chars:
        w = f.getlength(ch)
        boxes.append((x, ch, f)); x += w + tracking * size
    Wt, Ht = int(math.ceil(x)) + 4, int(size * 1.3)
    im = Image.new("RGBA", (Wt, Ht), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    base = int(size * 1.0)
    for x, ch, f in boxes:
        d.text((x, base), ch, font=f, fill=color, anchor="ls")
    a = np.asarray(im)
    ys = np.where(a[..., 3].max(1) > 0)[0]; xs = np.where(a[..., 3].max(0) > 0)[0]
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


class WarpEdit:
    """the edit re-timed to a new voice: new time t → old time g(t) (a smooth monotone map), shutter scaled by g'(t)"""
    def __init__(self, E, warp_json):
        import json
        d = json.load(open(warp_json))
        self.E, self.duration = E, float(d["duration"])
        self.tn, self.to, self.dg = np.array(d["new"]), np.array(d["old"]), np.array(d["dold"])

    def old(self, t):
        return float(np.interp(t, self.tn, self.to))

    def frame(self, t):
        g = float(np.interp(t, self.tn, self.dg))
        return self.E.frame(self.old(t), shutter=SHUTTER * g)
