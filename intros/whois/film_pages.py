"""intros/whois/film_pages.py — S5…S9 of the WHO IS intro: real pages flown past with ONE word or name boxed per shot.

Each page is a screenshot (DSF 3) with the key's rect; the box is drawn onto the texture (black box = the page
inverted inside it, red box = the page multiplied by red), the camera arrives on the key with a whip that settles in a
few frames, holds with a slow push or pull, and leaves with an accelerating move that the next shot continues.
"""
import json
import math
from pathlib import Path

import numpy as np

from . import xcam as X
from .xcam import W, H, Tex, Plane

RED = np.array([0.84, 0.0, 0.0], np.float32)

# per shot: where the key sits, how tall its box is (fraction of H), tilt, arrival / hold / exit
CAM = {
    # whip in from the right, hold, leave upward
    "S5": {"at": (0.55, 0.47), "box_w": 0.60, "box_h": 0.17, "yaw": -6, "pitch": -5, "roll": 0.0,
           "arrive": {"dx": 0.13, "dy": -0.025, "tau": 0.035}, "push": 0.02, "drift": (-0.010, 0.0),
           "exit": {"dur": 0.10, "dx": 0.0, "dy": -0.16, "ds": -0.02}},
    # continues upward, settles, long push, leaves left
    "S6": {"at": (0.56, 0.50), "box_w": 0.50, "box_h": 0.165, "yaw": 4, "pitch": -7, "roll": 0.0,
           "arrive": {"dx": 0.0, "dy": 0.055, "tau": 0.085}, "push": 0.085, "drift": (-0.004, -0.018),
           "exit": {"dur": 0.08, "dx": -0.22, "dy": 0.0, "ds": 0.01}},
    # continues left with a small overshoot, holds, pulls back fast
    "S7": {"at": (0.52, 0.48), "box_w": 0.38, "box_h": 0.22, "yaw": -4, "pitch": -4, "roll": 0.0,
           "arrive": {"dx": 0.10, "dy": 0.0, "tau": 0.05, "over": 0.012}, "push": 0.014, "drift": (0.0, 0.0),
           "exit": {"dur": 0.07, "dx": 0.0, "dy": 0.0, "ds": -0.07}},
    # still pulling back, decaying
    "S8": {"at": (0.52, 0.50), "box_w": 0.39, "box_h": 0.21, "yaw": 3, "pitch": -5, "roll": 0.0,
           "arrive": {"dx": 0.0, "dy": 0.0, "tau": 0.05, "ds": 0.07}, "push": -0.02, "drift": (0.0, 0.0),
           "exit": None},
    # the post: a slow pull-back to the end
    "S9": {"at": (0.50, 0.52), "box_w": 0.28, "box_h": 0.19, "yaw": -2, "pitch": -6, "roll": 0.0,
           "arrive": {"dx": 0.0, "dy": 0.0, "tau": 0.05, "ds": 0.0}, "push": -0.028, "drift": (0.0, 0.0),
           "exit": None},
}


def ink_box(im, rect):
    """The glyphs' own extent inside a text rect (Range rects include the line's leading): (x0, y0, x1, y1).
    im: uint8 RGB."""
    x, y, w, h = [int(round(v)) for v in rect]
    reg = im[max(0, y):y + h, max(0, x):x + w].astype(np.float32).mean(2) / 255
    if reg.size == 0:
        return x, y, x + w, y + h
    bg = float(np.median(np.concatenate([reg[0], reg[-1], reg[:, 0], reg[:, -1]])))
    ink = np.abs(reg - bg) > 0.30
    rows = np.where(ink.sum(1) > max(2, 0.004 * reg.shape[1]))[0]
    cols = np.where(ink.sum(0) > 1)[0]
    if len(rows) < 3 or len(cols) < 3:
        return x, y, x + w, y + h
    return x + cols[0], y + rows[0], x + cols[-1] + 1, y + rows[-1] + 1


def boxed(png: str, rect, kind: str):
    """The page with the key boxed tight around its glyphs (like the reference: the box hugs cap height to descender).
    rect = (x, y, w, h) in png px. Returns (uint8 RGB image, box (x, y, w, h))."""
    import cv2
    im = cv2.cvtColor(cv2.imread(png), cv2.COLOR_BGR2RGB)
    ix0, iy0, ix1, iy1 = ink_box(im, rect)
    ih = iy1 - iy0
    x0, x1 = int(round(ix0 - 0.17 * ih)), int(round(ix1 + 0.17 * ih))
    # tight-leading headlines: the box must not swallow the descenders of the line above or the caps below
    lum_cols = im[:, max(0, x0):x1].astype(np.float32).mean(2) / 255
    bg = float(np.median(lum_cols[max(0, iy0 - int(0.6 * ih)):iy0].ravel())) if iy0 > 2 else 1.0
    ink_rows = np.abs(lum_cols - bg).max(1) > 0.30
    up = 0
    while up < int(0.3 * ih) and iy0 - up - 1 >= 0 and not ink_rows[iy0 - up - 1]:
        up += 1
    dn = 0
    while dn < int(0.3 * ih) and iy1 + dn < len(ink_rows) and not ink_rows[iy1 + dn]:
        dn += 1
    y0 = iy0 - max(2, int(min(0.13 * ih, 0.6 * up)))
    y1 = iy1 + max(2, int(min(0.09 * ih, 0.6 * dn)))
    x0, y0 = max(0, x0), max(0, y0)
    reg = im[y0:y1, x0:x1].astype(np.float32) / 255
    lum = reg.mean(2, keepdims=True)
    if kind == "red":
        out = np.clip(lum * 1.15, 0, 1) * RED                 # dark ink stays dark, paper turns red
    else:
        out = np.clip((1 - lum - 0.04) / 0.92, 0, 1) * np.ones(3, np.float32)   # inverted: white ink on black
    im[y0:y1, x0:x1] = (out * 255 + 0.5).astype(np.uint8)
    return im, (x0, y0, x1 - x0, y1 - y0)


class Page:
    look = {"grille": 0.045, "soft": 0.45, "sharpen": 0.65, "vig": 1.0, "contrast": 1.10, "gain": 0.87}

    def __init__(self, name, page: dict, t0, t1):
        self.name, self.t0, self.t1 = name, t0, t1
        self.c = CAM[name]
        meta = json.loads(Path(page["json"]).read_text())
        rect = page.get("rect") or meta["key_rects"][page.get("key_index", 0)]
        r = (rect["x"], rect["y"], rect["w"], rect["h"]) if isinstance(rect, dict) else tuple(rect)
        self.page, self.rect = page, r
        img, self.box = boxed(page["png"], r, page.get("box", "black"))
        self.tex = None                                       # built on the first frame, freed after the shot
        self._img = None
        bx, by, bw, bh = self.box
        self.key = (bx + bw / 2, by + bh / 2)
        self.scale0 = min(self.c["box_w"] * W / bw, self.c["box_h"] * H / bh)
        # keep text on both sides of the key: when its line starts or ends inside the frame, slide the key over
        self.at = list(self.c["at"])
        line = None
        for lr in meta.get("line_rects") or []:
            if lr["y"] - 4 <= self.key[1] <= lr["y"] + lr["h"] + 4:
                line = lr
        if line:
            left_px = (self.key[0] - line["x"]) * self.scale0          # text left of the key centre, screen px
            right_px = (line["x"] + line["w"] - self.key[0]) * self.scale0
            ax = self.at[0] * W
            if left_px < ax + 0.03 * W:
                ax = max(0.24 * W, left_px - 0.03 * W)
            if right_px < (W - ax) + 0.03 * W:
                ax = min(0.76 * W, W - right_px + 0.03 * W)
            self.at[0] = ax / W
        self.iris = page.get("iris", (1.25, 1.9))             # sharp ellipse = box × these

    def load(self):
        if self.tex is None:
            img, _ = boxed(self.page["png"], self.rect, self.page.get("box", "black"))
            self.tex = Tex(img)

    def release(self):
        self.tex = None

    def pose(self, t):
        c = self.c
        a = c["arrive"]
        e = X.decay(t, a["tau"])
        dx, dy = a.get("dx", 0) * e, a.get("dy", 0) * e
        if a.get("over"):                                     # a small, smoothly damped overshoot past the rest point
            dx += -a["over"] * math.sin(2 * math.pi * max(0.0, t) / (a["tau"] * 8)) * math.exp(-max(0.0, t) / (a["tau"] * 2.5)) \
                * (1 if a.get("dx", 0) >= 0 else -1)
        ds = a.get("ds", 0) * e
        s = 1 + c["push"] * t / max(0.2, self.t1 - self.t0) + ds
        dx += c["drift"][0] * t
        dy += c["drift"][1] * t
        if c.get("exit"):
            ex = c["exit"]
            r = X.ramp(t, (self.t1 - self.t0) - ex["dur"], ex["dur"], 2.6)
            dx += ex["dx"] * r
            dy += ex["dy"] * r
            s *= 1 + ex.get("ds", 0) * r
        return dx, dy, s

    def plane(self, t):
        dx, dy, s = self.pose(t)
        at = ((self.at[0] + dx) * W, (self.at[1] + dy) * H)
        return Plane(self.tex, self.key, at, self.scale0 * s, yaw=self.c["yaw"], pitch=self.c["pitch"], roll=self.c["roll"])

    def speed(self, t):
        """Screen speed (px per frame) of the key — for the motion-blur sample count and the chroma smear."""
        a, b = self.plane(t - 1 / X.FPS).tex_to_screen(*self.key), self.plane(t).tex_to_screen(*self.key)
        p0, p1 = self.plane(t - 1 / X.FPS), self.plane(t)
        sa, sb = p0.local_scale(), p1.local_scale()
        v = b - a
        zoom = abs(sb - sa) / max(sa, 1e-6) * W * 0.5
        return v, float(np.hypot(*v) + zoom)

    def frame(self, t):
        self.load()
        v, sp = self.speed(t)
        times = X.samples(t, sp)
        bx, by, bw, bh = self.box
        kx, ky = self.key
        rx, ry = bw / 2 * self.iris[0], bh / 2 * self.iris[1]

        def sig(u, vv):
            d = np.sqrt(((u - kx) / rx) ** 2 + ((vv - ky) / ry) ** 2)
            return 0.4 + 7.5 * np.clip(d - 1, 0, None) ** 0.9

        img = X.render_layer(self.plane, times, lambda pl: X.coc_tex(pl, sig))
        look = dict(self.look)
        if sp > 12:
            n = v / max(1e-6, np.hypot(*v))
            k = min(14.0, sp / 12)
            look["ca_shift"] = (float(n[0] * k), float(n[1] * k))
        rgb = img[..., :3] + (1 - img[..., 3:4]) * 0.93           # off-page = paper grey
        return rgb, look


def shots(spec, T):
    names = ["S5", "S6", "S7", "S8"]
    keys = list(T.keys())
    out = []
    for i, nm in enumerate(names):
        if i < len(spec.get("heads", [])):
            out.append((nm, Page(nm, spec["heads"][i], T[nm], T[keys[keys.index(nm) + 1]])))
    if spec.get("post"):
        out.append(("S9", Page("S9", spec["post"], T["S9"], T["END"])))
    return out
