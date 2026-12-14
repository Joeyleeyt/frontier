"""intros/whois/film.py — the picture of the P12 WHO IS intro (learned 1:1 from heyiamlloyd's "Who is Daryl Morey", 5.1 s).

A search typed live with a joke autocomplete → punch-in on the full name → three photo windows slam open on a desktop →
the camera dives into the middle photo with a rack focus → real headlines fly past with the name boxed (black, red) →
headlines with the key word boxed (black, red) → a forum post with the key word boxed. Every shot is a camera filming a
monitor: tilted planes, razor-thin focus, whip arrivals that settle in a few frames, exit ramps, chroma, vignette.

    python3 -m intros.whois.film SPEC.json [--only S1,S2] [--frames 0-40] [--stills]

SPEC: {"out": mp4, "build": dir (props.py output), "heads": [4 × {"png", "json", "box": "black"|"red"}],
       "post": {"png", "json"}, "photos_s4": [3 × {"file", "crop", "face": [x, y], "scale", "at"}],
       "timing": {"S1".."S9", "END"} (from timeline.py), "seed": 7}
"""
import json
import math
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from . import xcam as X
from .xcam import W, H, FPS, Tex, Plane

DUR = 5.12

# ── timing (seconds) — the reference's cut points (a spec's "timing" replaces them per film) ─────────
REF_T = {"S1": 0.00, "S2": 0.76, "S3": 1.04, "S4": 1.52, "S5": 2.12, "S6": 2.64, "S7": 3.72, "S8": 4.44, "S9": 4.64,
         "END": DUR}


class Shot:
    look = {}

    def __init__(self, spec, t0, t1):
        self.spec, self.t0, self.t1 = spec, t0, t1

    def frame(self, t):
        """t = local time. Returns (rgb float32 H×W×3, look dict)."""
        raise NotImplementedError


def flatten(rgba, bg=(1.0, 1.0, 1.0)):
    return rgba[..., :3] + np.array(bg, np.float32) * (1 - rgba[..., 3:4])


# ── S1 / S2: the search ───────────────────────────────────────────────────────────────────────────
class Search(Shot):
    """The search page in perspective; texture switches as the query is typed."""
    look = {"grille": 0.035, "soft": 0.5, "sharpen": 0.5, "vig": 1.0, "contrast": 1.08, "gain": 0.96}

    def __init__(self, spec, t0, t1, punch=False):
        super().__init__(spec, t0, t1)
        states = {s["key"]: s for s in json.loads((Path(spec["build"]) / "search.json").read_text())}
        self.states = states
        self.punch = punch
        if punch:
            self.seq = [(0.0, "punch")]
        else:
            d = t1 - t0                                          # the typing ends where the shot ends (ref: 0.76 s)
            e = d - 0.76
            blink = [(0.00, "s0a")]
            k = 0.04
            while k < 0.20 + e - 1e-6:                            # the cursor blinks while the shot waits
                blink.append((k, "s0b" if len(blink) % 2 else "s0a"))
                k += 0.08 if len(blink) % 2 else 0.12
            n_typed = len([x for x in states if x.startswith("t") and x[1:].isdigit()])
            steps = [(0.20 + e + 0.08 * i, f"t{i + 1}") for i in range(n_typed)]
            self.seq = blink + steps + [(0.48 + e, "joke"), (0.68 + e, "next")]
            self.seq = [x for x in self.seq if x[1] in states]
        self.tex = {}

    def _tex(self, key):
        if key not in self.tex:
            self.tex[key] = Tex(self.states[key]["file"])
        return self.tex[key]

    def plane(self, t, key):
        g = self.states[key]["geo"]
        dsf = 3.0
        qy = (g["rowTop"] + g["rowH"] / 2) * dsf
        qx = g["qx"] * dsf
        if not self.punch:
            sc = 0.65 * (1 + 0.035 * t)
            return Plane(self._tex(key), (qx, qy), (170 - 6 * t, 470 + 3 * t), sc, yaw=-22, pitch=-8, roll=-1.6)
        k = (1 - math.exp(-t / 0.22)) / (1 - math.exp(-0.28 / 0.22))
        sc = 0.81 * (1 + 0.036 * k)
        return Plane(self._tex(key), (qx, qy), (384, 476), sc, yaw=-7, pitch=-6, roll=-0.4)

    def frame(self, t):
        key = [k for (ts, k) in self.seq if ts <= t + 1e-6][-1]
        g = self.states[key]["geo"]
        dsf = 3.0
        vq = (g["rowTop"] + g["rowH"] / 2) * dsf

        def sig(u, v):
            dv = (v - vq) / dsf                                    # CSS px from the query row's centre
            up = 0.5 + 13.0 * np.clip((-40 - dv) / 140, 0, None) ** 0.8
            dn = 0.5 + 6.6 * np.clip((dv - 125) / 60, 0, None) ** 0.6
            s = np.where(dv < -40, up, np.where(dv > 125, dn, 0.5))
            return s * (1.15 if self.punch else 1.0)

        pl = self.plane(t, key)
        img = X.warp(pl)
        smap = X.coc_tex(pl, sig)
        img = X.blur_map(img, smap)
        return flatten(img), dict(self.look)


# ── S3: the desktop with three photo windows ─────────────────────────────────────────────────────
class Desktop(Shot):
    look = {"grille": 0.0, "soft": 0.45, "sharpen": 0.45, "vig": 0.9, "contrast": 1.16, "gain": 0.97, "sat": 1.05}

    def __init__(self, spec, t0, t1):
        super().__init__(spec, t0, t1)
        b = Path(spec["build"])
        self.wall = Tex(b / "wall.jpg")
        self.meta = json.loads((b / "windows.json").read_text())
        self.win = [Tex(m["file"]) for m in self.meta]
        # window body scale (screen px per window px) and desktop positions (px from the screen centre at cam scale 1)
        self.ws = 0.54
        self.pos = {1: (-17.0, -40.0), 0: (-545.0, 19.0), 2: (536.0, 0.0)}
        self.pop = {1: 0.00, 0: 0.205, 2: 0.31}                   # local times the windows appear
        self.order = [1, 0, 2]                                   # back to front

    def cam(self, t):
        d = self.t1 - self.t0
        s = 1 + 0.08 * X.spring((t - 0.02) / 0.035)
        s *= 1 + 0.06 * max(0.0, t - 0.20)                        # slow push after the dive-in
        s *= 1 + 0.45 * X.ramp(t, d - 0.08, 0.08, 2.2)            # the dive starts in the last frames
        return s

    def win_offset(self, k, t):
        """Slide-in from the frame edge in ~2 frames with a small overshoot."""
        tp = t - self.pop[k]
        if tp < 0:
            return None
        if k == 1:
            sc = 0.94 + 0.06 * X.spring(tp / 0.02)
            return 0.0, 0.0, sc
        d = -1 if k == 0 else 1
        x = tp / 0.04
        e = 1 - (1 - min(1.0, x)) ** 3 if x < 1 else 1.0
        over = 0.018 * math.sin(min(1.0, max(0.0, (x - 0.6) / 1.4)) * math.pi) if x > 0.6 else 0.0
        return d * 760 * (1 - e) - d * 760 * over, 0.0, 1.0

    def frame(self, t):
        # motion speed for sample count: biggest during the pops and the dive
        speed = 8
        for k in (0, 2):
            tp = t - self.pop[k]
            if -0.01 < tp < 0.06:
                speed = 160
        if t > self.t1 - self.t0 - 0.08:
            speed = 90
        times = X.samples(t, speed)
        acc = None
        for ts in times:
            s = self.cam(ts)
            # wallpaper: a far plane, moves less (parallax 0.6)
            sw = 0.62 * (1 + (s - 1) * 0.6)
            layer = X.warp(Plane(self.wall, (self.wall.w / 2, self.wall.h / 2), (W / 2, H / 2), sw * 1.0))
            fr = layer
            for k in self.order:
                off = self.win_offset(k, ts)
                if off is None:
                    continue
                dx, dy, sk = off
                m = self.meta[k]
                px, py = self.pos[k]
                cx = W / 2 + (px + dx) * s
                cy = H / 2 + py * s
                anchor = (m["pad"] + m["pw"] / 2, m["pad"] + (m["bar"] + m["ph"]) / 2)
                pl = Plane(self.win[k], anchor, (cx, cy), self.ws * s * sk * (1.0 if k == 1 else 1.02))
                fr = X.over(fr, X.warp(pl))
            acc = fr if acc is None else acc + fr
        acc /= len(times)
        # the last frames: defocus everything (the dive's focus pull starts)
        dz = X.smooth((t - (self.t1 - self.t0 - 0.09)) / 0.07)
        if dz > 0:
            acc = X.gblur(acc, 18 * dz)
        look = dict(self.look)
        return flatten(acc, (0, 0, 0)), look


# ── S4: inside the middle photo, rack focus ──────────────────────────────────────────────────────
class Dive(Shot):
    look = {"grille": 0.0, "soft": 0.4, "sharpen": 0.5, "vig": 0.95, "contrast": 1.18, "gain": 0.95, "sat": 1.0}

    def __init__(self, spec, t0, t1):
        super().__init__(spec, t0, t1)
        self.ph = []
        for p in spec["photos_s4"]:
            im = cv2.cvtColor(cv2.imread(p["file"]), cv2.COLOR_BGR2RGB)
            x0, y0, x1, y1 = p["crop"]
            im = im[y0:y1, x0:x1].astype(np.float32) / 255
            self.ph.append((Tex(im), p))

    def place(self, k, t):
        tex, p = self.ph[k]
        # face of the middle photo at (0.49 W, 0.37 H); sides adjacent, closer to the camera
        fx, fy = p["face"][0] - p["crop"][0], p["face"][1] - p["crop"][1]
        sc = p["scale"]
        drift = 1 + 0.075 * min(t, 0.6)
        dy = -0.006 * H * min(t, 0.6) / 0.44
        te = self.t1 - self.t0 - 0.08
        exit_ = X.ramp(t, te, 0.08, 2.4)
        ex, ey = -0.10 * W * exit_, 0.08 * H * exit_
        at = (p["at"][0] + ex, p["at"][1] + dy + ey)
        # positions are relative to the frame centre so the push scales about it
        at = (W / 2 + (at[0] - W / 2) * drift, H / 2 + (at[1] - H / 2) * drift)
        return Plane(tex, (fx, fy), at, sc * drift)

    def frame(self, t):
        te = self.t1 - self.t0 - 0.08
        speed = 6 if t < te else 40 + 300 * X.ramp(t, te, 0.08, 1.5)
        times = X.samples(t, speed)
        # focus: everything soft at the cut, the middle snaps sharp at ~0.08 s
        mid_sig = 20.0 if t < 0.04 else 20.0 * math.exp(-(t - 0.04) / 0.018)
        side_sig = 24.0 if t < 0.04 else 15.0 + 9.0 * math.exp(-(t - 0.04) / 0.03)
        fr = np.zeros((H, W, 4), np.float32)
        fr[..., 3] = 1
        fr[..., :3] = 0.04
        for k, sig in ((0, side_sig), (2, side_sig), (1, mid_sig)):
            fr = X.over(fr, X.render_layer(lambda ts, k=k: self.place(k, ts), times, sig))
        look = dict(self.look)
        if t > te:
            v = X.ramp(t, te, 0.08, 1.5)
            look["ca_shift"] = (-6 * v, 4 * v)
        return flatten(fr, (0, 0, 0)), look


# ── the timeline ─────────────────────────────────────────────────────────────────────────────────
def build_shots(spec):
    from . import film_pages
    T = dict(REF_T)
    if spec.get("timing"):
        T.update({k: float(v) for k, v in spec["timing"].items()})
    shots = [("S1", Search(spec, T["S1"], T["S2"])),
             ("S2", Search(spec, T["S2"], T["S3"], punch=True)),
             ("S3", Desktop(spec, T["S3"], T["S4"])),
             ("S4", Dive(spec, T["S4"], T["S5"]))]
    shots += film_pages.shots(spec, T)
    return shots, T


def render(spec: dict, out=None, stills: bool = False, frames=None, only=None, log=print) -> Path:
    """Render the picture (no sound) to `out` (or spec["out"]). ~45 s for 6 s of 1080p30 on this Mac, peak ~1.6 GB."""
    shots, T = build_shots(spec)
    n = int(round(T["END"] * FPS))
    rng = np.random.default_rng(spec.get("seed", 7))
    out = Path(out or spec["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    still_dir = out.with_suffix("")
    if stills:
        still_dir.mkdir(parents=True, exist_ok=True)
    wr = None if stills else X.Writer(out)
    t_start = time.time()
    try:
        for i in range(n):
            if frames and not (frames[0] <= i <= frames[1]):
                continue
            t = i / FPS
            name, shot = [(nm, s) for nm, s in shots if s.t0 <= t + 1e-6][-1]
            for nm, s in shots:                               # free the big page textures of finished shots
                if s is not shot and s.t0 < shot.t0 and hasattr(s, "release"):
                    s.release()
            if only and name not in only:
                continue
            rgb, look = shot.frame(t - shot.t0)
            rgb = X.finish(rgb, look, rng)
            if stills:
                cv2.imwrite(str(still_dir / f"f{i:03d}_{name}.jpg"),
                            cv2.cvtColor((rgb * 255).astype(np.uint8), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92])
            else:
                wr.write(rgb)
            if i % 30 == 0:
                log(f"  whois film: frame {i}/{n} {name} t={t:.2f}  {time.time() - t_start:.0f}s")
    finally:
        if wr:
            wr.close()
    log(f"  whois film: done {out.name} in {time.time() - t_start:.0f}s")
    return still_dir if stills else out


def main():
    spec = json.loads(Path(sys.argv[1]).read_text())
    only, frames = None, None
    for i, a in enumerate(sys.argv):
        if a == "--only":
            only = set(sys.argv[i + 1].split(","))
        if a == "--frames":
            lo, hi = sys.argv[i + 1].split("-")
            frames = (int(lo), int(hi))
    render(spec, stills="--stills" in sys.argv, frames=frames, only=only)


if __name__ == "__main__":
    main()
