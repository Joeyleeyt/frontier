"""reenact/fx.py — accents and transitions for the REENACT compositor (generic; geometry comes from layout.py).
Accents: Chip (box wipes in, text reveals), ElectricOutline (the 'chosen one' glow), Crack (glass breaking).
Transitions: OccluderWipe (an object passes the lens), PaneWipe (A seen through B's window panes), HeadWipe (the
subject sweeps past the lens), FilmStrip (frames slide on a 35 mm strip), light_leak (film burn), Whip, Dissolve."""
import json, math, os, numpy as np, cv2
from . import engine as R
from .engine import Track, Layer, Shot, Img, FX, Seg, ramp

FONT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts", "Montserrat-ExtraBold.ttf")


# ── chips (box + heavy small caps) ─────────────────────────────────────────────────────────────────────────────
CHIP_BG, CHIP_INK = (146, 204, 126, 255), (12, 22, 10, 255)


def chip_images(text, cap_px, small_caps=0.78, pad_l=1.0, pad_r=0.65, box_h=1.53, bg=None, ink=None, font=None):
    """→ (box_rgba, full_rgba) for a text whose cap height is cap_px"""
    size = int(round(cap_px / 0.70))
    t = R.text_img(text, font or FONT, size, color=ink or CHIP_INK, small_caps=small_caps, tracking=0.035)
    th, tw = t.shape[:2]
    bh = int(round(cap_px * box_h)); pl = int(round(cap_px * pad_l)); pr = int(round(cap_px * pad_r))
    bw = pl + tw + pr
    box = np.zeros((bh, bw, 4), np.uint8); box[:] = bg or CHIP_BG
    full = box.copy()
    y = (bh - th) // 2 + int(cap_px * 0.02)
    a = t[..., 3:4].astype(np.float32) / 255
    reg = full[y:y + th, pl:pl + tw].astype(np.float32)
    reg[..., :3] = reg[..., :3] * (1 - a) + t[..., :3] * a
    full[y:y + th, pl:pl + tw] = reg.astype(np.uint8)
    return box, full


class Chip:
    """world-space chip: box wipes in left→right (box_t0..box_t1), then the text reveals left→right
    (text_t0..text_t1); exit = it just leaves with the camera (or op fade)."""
    def __init__(self, text, cap_px, X, Y, z, k, box_t, text_t, t0=-1e9, t1=1e9, op=1.0, style=None):
        box, full = chip_images(text, cap_px, **(style or {}))
        self.box, self.full = Img(box), Img(full)
        self.Lbox = Layer(self.box, z=z, x=X, y=Y, k=k, ax=0, ay=0.5, t0=t0, t1=t1, op=op,
                          mask=self._m(lambda t: ramp(t, *box_t, ease='out3')))
        self.Lfull = Layer(self.full, z=z, x=X, y=Y, k=k, ax=0, ay=0.5, t0=t0, t1=t1, op=op,
                           mask=self._m(lambda t: ramp(t, *text_t, ease='out2')))
        self.cur = None

    def _m(self, prog):
        chip = self

        def m(t, u0, v0, w, h):
            # clip in screen space: the chip's left edge + prog * its on-screen width
            L = chip.cur
            if L is None:
                return None
            p = prog(t)
            if p >= 1:
                return None
            x_left, x_right = L
            x = x_left + (x_right - x_left) * p
            u = np.arange(u0, u0 + w, dtype=np.float32) + 0.5
            r = np.clip(x - u + 0.5, 0, 1)
            return np.broadcast_to(r[None, :], (h, w)).copy()
        return m

    def layers(self):
        chip = self

        class _Pre(FX):
            def __init__(s):
                super().__init__(None)

            def draw(s, canvas, t, cam, shot):
                M = chip.Lbox.M(t, cam)
                if M is None:
                    chip.cur = None; return
                C = chip.Lbox.corners(M)
                chip.cur = (C[:4, 0].min(), C[:4, 0].max())
        return [_Pre(), self.Lbox, self.Lfull]



class ElectricOutline(FX):
    def __init__(self, layer, t_on, t_full, t_fade0, t_fade1, seed=3, bright_layer=True):
        super().__init__(None, t_on - 0.05, t_fade1 + 0.05)
        self.L, self.t_on, self.t_full, self.t_fade0, self.t_fade1 = layer, t_on, t_full, t_fade0, t_fade1
        a = layer.img.levels[0][..., 3]
        sm = cv2.GaussianBlur(a, (0, 0), 3)
        cs, _ = cv2.findContours((sm > 110).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        c = max(cs, key=cv2.contourArea)[:, 0, :].astype(np.float32)
        step = max(1, len(c) // 900)
        c = c[::step]
        # normals
        d = np.roll(c, -3, 0) - np.roll(c, 3, 0)
        n = np.stack([d[:, 1], -d[:, 0]], 1); n /= (np.linalg.norm(n, axis=1, keepdims=True) + 1e-6)
        self.c, self.n = c, n
        self.ymin, self.ymax = c[:, 1].min(), c[:, 1].max()
        self.rng = np.random.default_rng(seed)
        self.bright = bright_layer
        # smooth noise tables (along the contour) for the jitter
        N = len(c)
        self.noise = []
        for i in range(64):
            r = np.random.default_rng(seed * 100 + i).standard_normal(N + 40).astype(np.float32)
            r = np.convolve(r, np.ones(9) / 9, mode="same")[:N]
            self.noise.append(r / (r.std() + 1e-6))

    def env(self, t):
        if t < self.t_on:
            return 0.0
        if t < self.t_full:
            return ramp(t, self.t_on, self.t_full, 'out2')
        return 1.0

    def draw(self, canvas, t, cam, shot):
        if not (self.t0 <= t < self.t1):
            return
        e = self.env(t)
        if e <= 0:
            return
        M = self.L.M(t, cam)
        if M is None:
            return
        H, W = canvas.shape[:2]
        sc = math.hypot(M[0, 0], M[1, 0])
        # the fade sweeps from the top of the figure down to the feet
        f = ramp(t, self.t_fade0, self.t_fade1, 'in2')
        ycut = self.ymin + (self.ymax - self.ymin) * (f * 1.15 - 0.05)
        fi = int(t * 30)                                   # the arc pattern changes 30x a second
        nz = self.noise[fi % len(self.noise)]
        nz2 = self.noise[(fi * 7 + 13) % len(self.noise)]
        amp = 7.0 / max(sc, 1e-3) * (W / 1920)               # jitter in image px ≈ 7 screen px
        pts = self.c + self.n * (nz[:, None] * amp * 0.8 + 2.0 / max(sc, 1e-3))
        pts2 = self.c + self.n * (nz2[:, None] * amp * 1.3 + 4.0 / max(sc, 1e-3))
        keep = (self.c[:, 1] >= ycut).astype(np.float32)
        P1 = (np.c_[pts, np.ones(len(pts))] @ M.T)
        P2 = (np.c_[pts2, np.ones(len(pts2))] @ M.T)
        x0, y0 = int(max(0, min(P1[:, 0].min(), P2[:, 0].min()) - 60)), int(max(0, min(P1[:, 1].min(), P2[:, 1].min()) - 60))
        x1, y1 = int(min(W, max(P1[:, 0].max(), P2[:, 0].max()) + 60)), int(min(H, max(P1[:, 1].max(), P2[:, 1].max()) + 60))
        if x1 <= x0 or y1 <= y0:
            return
        w, h = x1 - x0, y1 - y0
        core = np.zeros((h, w), np.float32); halo = np.zeros((h, w), np.float32)
        S = 8                                               # sub-pixel shift bits for anti-aliased polylines
        def poly(img, P, col, th):
            seg = []
            cur = []
            for i in range(len(P)):
                if keep[i] > 0:
                    cur.append(P[i])
                elif len(cur) > 1:
                    seg.append(np.array(cur)); cur = []
                else:
                    cur = []
            if len(cur) > 1:
                seg.append(np.array(cur))
            for s_ in seg:
                q = ((s_ - [x0, y0]) * (1 << 3)).astype(np.int32).reshape(-1, 1, 2)
                cv2.polylines(img, [q], False, col, th, lineType=cv2.LINE_AA, shift=3)
        th = max(1, int(round(2.2 * W / 1920)))
        poly(core, P1, 1.0, th)
        poly(halo, P2, 0.8, max(1, th - 1))
        # random outward arcs (little lightning spikes)
        rng = np.random.default_rng(fi)
        for _ in range(6):
            i = int(rng.integers(0, len(self.c)))
            if keep[i] <= 0:
                continue
            p0 = self.c[i]; nn = self.n[i]
            L_ = (10 + 22 * rng.random()) / max(sc, 1e-3) * (W / 1920)
            q = [p0]
            for j in range(4):
                q.append(q[-1] + nn * L_ / 4 + rng.standard_normal(2) * L_ * 0.18)
            Q = np.c_[np.array(q), np.ones(len(q))] @ M.T
            qq = ((Q - [x0, y0]) * (1 << 3)).astype(np.int32).reshape(-1, 1, 2)
            cv2.polylines(core, [qq], False, 0.8, max(1, th - 1), lineType=cv2.LINE_AA, shift=3)
        flick = 0.82 + 0.18 * math.sin(t * 61.0) * math.sin(t * 23.0 + 1.0)
        g1 = cv2.GaussianBlur(core, (0, 0), 2.2 * W / 1920)
        g2 = cv2.GaussianBlur(core + halo, (0, 0), 9.0 * W / 1920)
        g3 = cv2.GaussianBlur(core + halo, (0, 0), 24.0 * W / 1920)
        col_core = np.array([1.0, 0.96, 1.0], np.float32)
        col_mid = np.array([0.72, 0.55, 1.0], np.float32)     # lilac
        col_out = np.array([0.35, 0.75, 1.0], np.float32)     # cyan-blue
        add = (core[..., None] * col_core * 1.1 + g1[..., None] * col_core * 0.9 + g2[..., None] * col_mid * 1.4
               + g3[..., None] * col_out * 0.9) * (e * flick)
        dst = canvas[y0:y1, x0:x1]
        dst += add
        if self.bright:                                      # the figure itself washes lighter inside the glow
            m = self.L.M(t, cam)
            lv = self.L.img.levels[0]
            A = m.copy(); A[0, 2] -= x0; A[1, 2] -= y0
            al = cv2.warpAffine(lv[..., 3], A, (w, h), flags=cv2.INTER_LINEAR).astype(np.float32) / 255
            yy = (np.arange(h)[:, None] + y0)
            # only the not-yet-faded part brightens
            inv = np.linalg.inv(np.vstack([m, [0, 0, 1]]))
            ys_img = (inv[1, 0] * (np.arange(w)[None, :] + x0) + inv[1, 1] * yy + inv[1, 2])
            al = al * (ys_img >= ycut)
            dst += (al * 0.16 * e)[..., None] * np.array([0.95, 0.9, 1.0], np.float32)



class Crack(FX):
    """glass crack growing from an impact point (plate px), radial lines + ring segments, drawn in world space"""
    def __init__(self, layer, center, t0, t_grow, radius, seed=7):
        super().__init__(None, t0, 1e9)
        f = layer.k(t0) / layer.z(t0)                     # plate px per image px
        ox, oy = layer.x(t0) / layer.z(t0), layer.y(t0) / layer.z(t0)
        center = ((center[0] - ox) / f, (center[1] - oy) / f); radius = radius / f
        self.L, self.center, self.tg, self.R = layer, np.array(center, np.float32), t_grow, radius
        rng = np.random.default_rng(seed)
        self.rad = []
        n = 8
        for i in range(n):
            ang = 2 * math.pi * i / n + rng.normal(0, 0.38)
            L = radius * (0.45 + 0.75 * rng.random())
            pts = [np.zeros(2)]
            a = ang
            for j in range(14):
                a += rng.normal(0, 0.09)
                pts.append(pts[-1] + np.array([math.cos(a), math.sin(a)]) * L / 14 * (0.7 + 0.6 * rng.random()))
            self.rad.append((np.array(pts, np.float32), rng.uniform(0.0, 0.15), 0.8 if i % 3 else 1.2))
            # a branch
            if rng.random() < 0.7:
                k = int(rng.integers(4, 10)); b = [pts[k]]
                a2 = a + rng.choice([-1, 1]) * rng.uniform(0.4, 0.9)
                for j in range(6):
                    a2 += rng.normal(0, 0.12)
                    b.append(b[-1] + np.array([math.cos(a2), math.sin(a2)]) * L / 22)
                self.rad.append((np.array(b, np.float32), 0.12 + k / 14 * 0.4, 0.8))
        self.rings = []
        for r_ in (0.10, 0.24):
            segs = []
            for i in range(n):
                if rng.random() < 0.65:
                    a0 = 2 * math.pi * i / n + rng.normal(0, 0.1); a1 = a0 + 2 * math.pi / n * rng.uniform(0.6, 1.0)
                    rr = radius * r_ * rng.uniform(0.85, 1.15)
                    aa = np.linspace(a0, a1, 6)
                    segs.append(np.stack([np.cos(aa) * rr, np.sin(aa) * rr], 1).astype(np.float32))
            self.rings.append((segs, 0.15 + r_ * 1.2))

    def draw(self, canvas, t, cam, shot):
        if t < self.t0:
            return
        g = (t - self.t0) / self.tg                         # 0..1 growth
        M = self.L.M(t, cam)
        if M is None:
            return
        H, W = canvas.shape[:2]
        sc = math.hypot(M[0, 0], M[1, 0])
        hi = np.zeros((H, W), np.float32); lo = np.zeros((H, W), np.float32)
        th = max(1, int(round(1.5 * W / 1920)))

        def draw_pts(pts, frac, w):
            if frac <= 0:
                return
            n = max(2, int(math.ceil(len(pts) * min(1, frac))))
            q = pts[:n].copy()
            if frac < 1:
                last = (len(pts) - 1) * min(1, frac)
                i = int(last); f = last - i
                if i + 1 < len(pts):
                    q[-1] = pts[i] + (pts[i + 1] - pts[i]) * f
            P_ = (np.c_[q + self.center, np.ones(len(q))] @ M.T)
            qq = (P_ * 8).astype(np.int32).reshape(-1, 1, 2)
            cv2.polylines(hi, [qq], False, 1.0, max(1, int(th * w)), cv2.LINE_AA, shift=3)
            qq2 = ((P_ + [1.2, 1.2]) * 8).astype(np.int32).reshape(-1, 1, 2)
            cv2.polylines(lo, [qq2], False, 1.0, max(1, int(th * w)), cv2.LINE_AA, shift=3)
        for pts, delay, w in self.rad:
            frac = (g - delay) / 0.55
            draw_pts(pts, R.ramp(frac, 0, 1, 'out3') if frac < 1 else 1.0, w)
        for segs, delay in self.rings:
            frac = (g - delay) / 0.3
            for s_ in segs:
                draw_pts(s_, R.ramp(frac, 0, 1, 'out2') if frac < 1 else 1.0, 0.8)
        canvas *= (1 - 0.35 * lo[..., None])
        canvas += hi[..., None] * np.array([0.86, 0.94, 0.92], np.float32) * 0.80
        # the impact flash
        fl = math.exp(-((t - self.t0) / 0.06) ** 2) if t >= self.t0 else 0
        if fl > 0.01:
            c = (np.array([*self.center, 1]) @ M.T)
            r = int(60 * W / 1920)
            x0, y0, x1, y1 = int(max(0, c[0] - r)), int(max(0, c[1] - r)), int(min(W, c[0] + r)), int(min(H, c[1] + r))
            if x1 > x0 and y1 > y0:
                yy, xx = np.mgrid[y0:y1, x0:x1]
                d = np.exp(-((xx - c[0]) ** 2 + (yy - c[1]) ** 2) / (2 * (r / 2.5) ** 2))
                canvas[y0:y1, x0:x1] += (d * fl * 0.9)[..., None]



def screen_shot(layers):
    """a shot whose camera maps world = screen px (for occluders that live on the lens)"""
    return Shot("screen", layers, {"cx": R.W / 2, "cy": R.H / 2, "cz": 0.0, "zoom": 1.0})


def split(a, b, x, feather=3.0):
    """b right of the vertical line x, a left of it"""
    W = a.shape[1]
    u = np.arange(W, dtype=np.float32) + 0.5
    m = np.clip((u - x) / feather + 0.5, 0, 1)[None, :, None]
    return a * (1 - m) + b * m


class OccluderWipe:
    """A | B swapped behind a lens-near object (fg car, wall): line(t) = screen x of the swap (an opaque part of it)"""
    def __init__(self, A, B, occ, line):
        self.A, self.B, self.occ, self.line = A, B, occ, line

    def render(self, t):
        x = self.line(t)
        if x >= R.W + 50:
            out = self.A.render(t)
        elif x <= -50:
            out = self.B.render(t)
        else:
            out = split(self.A.render(t), self.B.render(t), x)
        return self.occ.render(t, base=out)

    def motion(self, ta, tb):
        return max(self.A.motion(ta, tb), self.B.motion(ta, tb), self.occ.motion(ta, tb))


class PaneWipe:
    """A seen through the panes left of B's mullion, B's own background right of it; B's foreground on top"""
    def __init__(self, A, B, line, n_bg=1):
        self.A, self.B, self.line, self.n_bg = A, B, line, n_bg

    def render(self, t):
        x = self.line(t)
        bg = self.B.render(t, only=self.B.layers[:self.n_bg])
        mixed = split(self.A.render(t), bg, x, feather=2.0)
        return self.B.render(t, base=mixed, skip=self.n_bg)

    def motion(self, ta, tb):
        return max(self.A.motion(ta, tb), self.B.motion(ta, tb))


class HeadWipe:
    """A (with the subject) left of the subject's head, B right of it; the subject redrawn on top"""
    def __init__(self, A, B, subject, head_px, t_end):
        self.A, self.B, self.L, self.head, self.t_end = A, B, subject, np.array([*head_px, 1.0]), t_end

    def line(self, t):
        M = self.L.M(t, self.A.camera(t))
        return -1e9 if M is None else float(self.head @ M[0])

    def render(self, t):
        x = self.line(t)
        if x <= -80 or t >= self.t_end:
            return self.B.render(t)
        out = split(self.A.render(t), self.B.render(t), x, feather=6.0)
        return self.A.render(t, base=out, only=[self.L])

    def motion(self, ta, tb):
        return max(self.A.motion(ta, tb), self.B.motion(ta, tb))


class FilmStrip:
    """frames of a 35 mm strip: A slides out left, B (later C) slides in; orange backlit sprockets at the bottom.
    The strip is pinned at the top edge so only the bottom band shows (like the reference)."""
    def __init__(self, A, B, C, t_c, scale, slide, top, flash=None):
        self.A, self.B, self.C, self.t_c, self.s, self.slide, self.flash = A, B, C, t_c, scale, slide, flash
        self.top = top
        W, H = R.W, R.H
        self.gap = int(0.034 * W)
        self.band = self._band()

    def _band(self):
        W, H = R.W, R.H
        bh = int(0.13 * H)
        period = int(0.128 * W)
        L = 4 * (W + self.gap)                      # long enough for the whole slide
        band = np.zeros((bh, L, 3), np.float32); band[:] = 0.018
        hw, hh = int(0.072 * W), int(0.062 * H)
        y0 = int(0.30 * bh)
        glow = np.zeros((bh, L), np.float32)
        for x in range(-period, L, period):
            x0 = x + period // 2 - hw // 2
            if x0 + hw < 0 or x0 >= L:
                continue
            cv2.rectangle(glow, (max(0, x0), y0), (min(L - 1, x0 + hw), y0 + hh), 1.0, -1, lineType=cv2.LINE_AA)
        glow = cv2.GaussianBlur(glow, (0, 0), 1.2)
        halo = cv2.GaussianBlur(glow, (0, 0), 7.0)
        hole = np.array([1.0, 0.52, 0.10], np.float32); hot = np.array([1.0, 0.80, 0.42], np.float32)
        band = band * (1 - glow[..., None]) + glow[..., None] * (hole * 0.85 + hot * 0.25 * glow[..., None])
        band += halo[..., None] * np.array([0.55, 0.22, 0.02], np.float32) * 0.6
        # grime
        rng = np.random.default_rng(5)
        n = cv2.GaussianBlur(rng.standard_normal((bh, L)).astype(np.float32), (0, 0), 2) * 0.04
        band = np.clip(band * (1 + n[..., None]), 0, 1)
        return band

    def render(self, t):
        W, H = R.W, R.H
        s, sl = self.s(t), self.slide(t)
        out = np.zeros((H, W, 3), np.float32)
        fw, fh = int(round(W * s)), int(round(H * s))
        top = self.top(t)                                   # screen y of the frames' top edge
        x0 = W / 2 - s * (W / 2 + sl)                       # screen x of frame A's left edge (pivot top-centre)
        frames = [(self.A, 0.0), (self.C if t >= self.t_c else self.B, W + self.gap)]
        for shot, off in frames:
            xa = x0 + s * off
            if xa >= W or xa + fw <= 0:
                continue
            img = shot.render(t)
            M = np.array([[s, 0, xa], [0, s, top]], np.float64)
            warped = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR,
                                    borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
            u0, u1 = max(0, int(math.floor(xa))), min(W, int(math.ceil(xa + fw)))
            yb = max(0, min(H, int(round(top + fh))))
            out[:yb, u0:u1] = warped[:yb, u0:u1]
        # the band under the frames
        yb = int(round(top + fh))
        if yb < H:
            Mb = np.array([[s, 0, x0 - s * (W + self.gap)], [0, s, yb]], np.float64)
            band = cv2.warpAffine(self.band, Mb, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            out[yb:] = band[yb:]
        if self.flash:
            out = self.flash(out, t)
        return out

    def motion(self, ta, tb):
        W = R.W
        d = abs(self.slide(tb) - self.slide(ta)) * self.s(ta) + abs(self.s(tb) - self.s(ta)) * W
        sh = self.C if ta >= self.t_c else self.B
        return max(d, self.A.motion(ta, tb), sh.motion(ta, tb))


def light_leak(t0, tpk, t1):
    """film-burn flash: a red/orange blob sweeps right → left, white-hot at the peak (tpk = the swap)"""
    def f(img, t):
        if not (t0 <= t <= t1):
            return img
        H, W = img.shape[:2]
        p = (t - t0) / (t1 - t0)
        env = math.exp(-((t - tpk) / (0.045 if t < tpk else 0.07)) ** 2)
        yy, xx = np.mgrid[0:H:4, 0:W:4].astype(np.float32)
        cx = W * (1.15 - 1.5 * p); cy = H * (0.35 + 0.2 * p)
        d1 = np.exp(-(((xx - cx) / (0.42 * W)) ** 2 + ((yy - cy) / (0.65 * H)) ** 2))
        cx2 = W * (0.95 - 1.3 * p); d2 = np.exp(-(((xx - cx2) / (0.2 * W)) ** 2 + ((yy - H * 0.55) / (0.5 * H)) ** 2))
        # a diagonal burn streak
        st = np.exp(-(((xx - cx) * 0.8 + (yy - cy) * 0.6) / (0.10 * W)) ** 2)
        lk = (d1[..., None] * np.array([0.95, 0.06, 0.14], np.float32) * 1.15
              + d2[..., None] * np.array([1.0, 0.45, 0.12], np.float32) * 0.8
              + st[..., None] * np.array([1.0, 0.8, 0.62], np.float32) * 0.45) * env
        lk = cv2.resize(lk, (W, H), interpolation=cv2.INTER_LINEAR)
        tint = env * 0.35
        img = img * (1 - tint) + img * np.array([1.0, 0.45, 0.4], np.float32) * tint
        return img + lk + env ** 4 * 0.12
    return f




# ── extra transitions (beyond the Ceausescu reference) ─────────────────────────────────────────────────────────
class Whip:
    """hard swap at the peak of a fast camera move; both sides streak along `angle` (deg) with a blur that rises and
    falls around t_swap (on top of the sub-frame motion blur)"""
    def __init__(self, A, B, t_swap, angle=0.0, peak_px=90, width=0.18):
        self.A, self.B, self.t, self.ang, self.peak, self.w = A, B, t_swap, angle, peak_px, width

    def _streak(self, img, px):
        if px < 2:
            return img
        k = int(max(3, px)) | 1
        ker = np.zeros((k, k), np.float32); ker[k // 2, :] = 1.0 / k
        M = cv2.getRotationMatrix2D((k / 2 - 0.5, k / 2 - 0.5), self.ang, 1.0)
        ker = cv2.warpAffine(ker, M, (k, k)); ker /= ker.sum() + 1e-6
        return cv2.filter2D(img, -1, ker, borderType=cv2.BORDER_REFLECT)

    def render(self, t):
        img = (self.A if t < self.t else self.B).render(t)
        f = math.exp(-((t - self.t) / self.w) ** 2)
        return self._streak(img, self.peak * f * R.W / 1920)

    def motion(self, ta, tb):
        return max(self.A.motion(ta, tb), self.B.motion(ta, tb))


class Dissolve:
    """a short match dissolve (the layout aligns the matched shapes); blur > 0 turns it into a focus pull"""
    def __init__(self, A, B, t0, t1, blur=0.0):
        self.A, self.B, self.t0, self.t1, self.blur = A, B, t0, t1, blur

    def render(self, t):
        p = ramp(t, self.t0, self.t1, 'smooth')
        if p <= 0:
            return self.A.render(t)
        if p >= 1:
            return self.B.render(t)
        a, b = self.A.render(t), self.B.render(t)
        if self.blur:
            sa, sb = self.blur * p * R.W / 1920, self.blur * (1 - p) * R.W / 1920
            if sa > 0.3:
                a = cv2.GaussianBlur(a, (0, 0), sa)
            if sb > 0.3:
                b = cv2.GaussianBlur(b, (0, 0), sb)
        return a * (1 - p) + b * p

    def motion(self, ta, tb):
        return max(self.A.motion(ta, tb), self.B.motion(ta, tb))
