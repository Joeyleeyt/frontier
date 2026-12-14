"""M9 GLOBE (VISUAL_SYSTEMS.md §2.2, y11 02:03.4-02:13.4): a photoreal orthographic globe on black #08090C with a thin
halo, oriented so BOTH ends of the relation are on screen, pushing +9 % in 9 s; other players as 2 px white outlines;
the withheld country under a paper "?" note (an open loop); a white arc that re-strokes as a thick yellow arrow on
the flow verb. CPU only: one equirectangular texture (built once from MERIDIAN's v6true tiles, eox16 = CC BY 4.0)
and cv2.remap per frame (~30-60 ms at 1080p).

  spec = {"duration": 9, "a": [lon, lat], "b": [lon, lat], "others": ["USA", ...], "subject": "CHN",
          "arc": {"t": 2.0, "verb_t": 5.5}, "note": {"at": [lon, lat], "t": 1.0, "text": "?"}, "zoom": 1.09}
  python -m visual6.globe spec.json out.mp4 | --still T out.png
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
CACHE = Path.home() / ".frontier" / "visual6"
BG = np.array([8, 9, 12], np.float32)


def texture(look="v6true", src="eox16", z=4) -> np.ndarray:
    """an equirectangular world texture (2*256*2^z wide) from the MERIDIAN tiles of a v6 look (cached)"""
    p = CACHE / f"globe_{look}_{src}_z{z}.jpg"
    if p.exists():
        import cv2
        return cv2.imread(str(p))[:, :, ::-1].copy()
    sys.path.insert(0, str(FRONTIER))
    from visual6 import grounds
    grounds.install()
    import basemap as BM
    n = 2 ** z
    merc = np.zeros((n * 256, n * 256, 3), np.uint8)
    for x in range(n):
        for y in range(n):
            merc[y * 256:(y + 1) * 256, x * 256:(x + 1) * 256] = np.asarray(BM.compose(z, x, y, src, look))
    W, H = n * 512, n * 256
    lat = np.radians(90 - (np.arange(H) + 0.5) / H * 180)
    lat = np.clip(lat, -math.radians(85.05), math.radians(85.05))
    my = (1 - np.log(np.tan(math.pi / 4 + lat / 2)) / math.pi) / 2 * (n * 256)
    mx = (np.arange(W) + 0.5) / W * (n * 256)
    import cv2
    MX, MY = np.meshgrid(mx.astype(np.float32), my.astype(np.float32))
    eq = cv2.remap(merc, MX - 0.5, MY - 0.5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    # Web Mercator stops at 85.05 deg: the polar caps take the mean colour of the 83-84 deg rows (no smeared ellipse)
    cap = np.abs(np.degrees(lat)) > 83.5
    north, south = eq[(np.degrees(lat) > 82.5) & (np.degrees(lat) <= 83.5)], eq[(np.degrees(lat) < -82.5) & (np.degrees(lat) >= -83.5)]
    for rows, ref in ((cap & (lat > 0), north), (cap & (lat < 0), south)):
        if ref.size:
            eq[rows] = ref.reshape(-1, 3).mean(0).astype(np.uint8)
    CACHE.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(p), eq[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 92])
    return eq


def unit(lon, lat):
    lo, la = np.radians(lon), np.radians(lat)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)


def basis(c):
    lon = math.atan2(c[1], c[0]); lat = math.asin(max(-1, min(1, c[2])))
    e = np.array([-math.sin(lon), math.cos(lon), 0.0])
    nn = np.array([-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat)])
    return e, nn


def slerp(a, b, u):
    d = float(np.clip(np.dot(a, b), -1, 1)); w = math.acos(d)
    if w < 1e-6:
        return a
    return (math.sin((1 - u) * w) * a + math.sin(u * w) * b) / math.sin(w)


class Globe:
    def __init__(self, spec, w=1920, h=1080):
        self.sp, self.w, self.h = spec, w, h
        self.tex = texture(spec.get("look", "v6true"))
        a, b = unit(*spec["a"]), unit(*spec["b"])
        c = slerp(a, b, 0.5)                       # both ends of the relation on screen
        self.c = c / np.linalg.norm(c)
        self.e, self.n = basis(self.c)
        self.R0 = 0.43 * h
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        self.X, self.Y = (xs + 0.5 - w / 2), (h / 2 - ys - 0.5)
        sys.path.insert(0, str(FRONTIER / "meridian"))
        import scene as SC
        self.rings = {}
        for iso in list(spec.get("others", [])) + ([spec["subject"]] if spec.get("subject") else []):
            try:
                self.rings[iso] = [np.array(r) for r in SC.feature(iso, 2.6, {})["rings"] if len(r) > 12]
            except Exception:
                pass

    def R(self, t):
        d = float(self.sp.get("duration", 9.0))
        return self.R0 * (1 + (float(self.sp.get("zoom", 1.09)) - 1) * min(1.0, t / d))

    def proj(self, lonlat, t):
        """lon/lat (N,2) -> screen x, y, front mask"""
        v = unit(lonlat[:, 0], lonlat[:, 1])
        R = self.R(t)
        x, y, z = v @ self.e, v @ self.n, v @ self.c
        return self.w / 2 + R * x, self.h / 2 - R * y, z > 0.0

    def frame(self, t):
        import cv2
        R = self.R(t)
        X, Y = self.X / R, self.Y / R
        r2 = X * X + Y * Y
        rr = np.sqrt(r2)
        Z = np.sqrt(np.clip(1 - r2, 0, 1))
        P = X[..., None] * self.e + Y[..., None] * self.n + Z[..., None] * self.c
        lon = np.degrees(np.arctan2(P[..., 1], P[..., 0]))
        lat = np.degrees(np.arcsin(np.clip(P[..., 2], -1, 1)))
        th, tw = self.tex.shape[:2]
        u = ((lon + 180) / 360 * tw - 0.5).astype(np.float32)
        v = ((90 - lat) / 180 * th - 0.5).astype(np.float32)
        col = cv2.remap(self.tex, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).astype(np.float32)
        sun = -0.40 * self.e + 0.50 * self.n + 0.77 * self.c
        sun /= np.linalg.norm(sun)
        lam = np.clip(P @ sun, 0, 1)
        shade = (0.42 + 0.58 * lam ** 0.8) * (0.72 + 0.28 * Z)
        col *= shade[..., None]
        a = np.clip((1 - rr) * R, 0, 1)[..., None]                                   # anti-aliased limb
        halo = (np.exp(-np.clip(rr - 1, 0, None) * R / 9.0) * (rr > 1))[..., None]
        img = BG + np.array([110, 160, 255], np.float32) * halo * 0.45
        img = col * a + img * (1 - a)
        img = np.clip(img, 0, 255).astype(np.uint8)
        ov = img.copy()
        for iso, rings in self.rings.items():
            subj = iso == self.sp.get("subject")
            for r in rings:
                x, y, f = self.proj(r, t)
                pts = np.stack([x, y], 1)
                seg = []
                for i in range(len(pts)):
                    if f[i]:
                        seg.append(pts[i])
                    elif seg:
                        self._poly(ov, seg, subj); seg = []
                if seg:
                    self._poly(ov, seg, subj)
        img = cv2.addWeighted(ov, 0.8, img, 0.2, 0)
        arc = self.sp.get("arc")
        if arc and t >= arc.get("t", 1.0):
            A, B = unit(*self.sp["a"]), unit(*self.sp["b"])
            k = min(1.0, (t - arc["t"]) / arc.get("draw", 1.2))
            k = 1 - (1 - k) ** 3
            us = np.linspace(0, k, max(2, int(80 * k)))
            pts = []
            for uu in us:
                p = slerp(A, B, uu) * (1 + 0.14 * math.sin(math.pi * uu))
                pts.append((self.w / 2 + R * p @ self.e, self.h / 2 - R * p @ self.n))
            vt = arc.get("verb_t")
            if vt is not None and t >= vt:
                q = min(1.0, (t - vt) / 0.6)
                n2 = max(2, int(len(pts) * q))
                self._poly(img, pts, False, color=(255, 196, 7), width=9)
                self._poly(img, pts[:n2], False, color=(255, 196, 7), width=9)
                if q >= 1 and len(pts) > 2:
                    (x0, y0), (x1, y1) = pts[-3], pts[-1]
                    ang = math.atan2(y1 - y0, x1 - x0); s = 30
                    tri = np.array([[x1 + s * math.cos(ang), y1 + s * math.sin(ang)],
                                    [x1 + s * 0.8 * math.cos(ang + 2.4), y1 + s * 0.8 * math.sin(ang + 2.4)],
                                    [x1 + s * 0.8 * math.cos(ang - 2.4), y1 + s * 0.8 * math.sin(ang - 2.4)]])
                    cv2.fillPoly(img, [np.int32(tri * 16)], (255, 196, 7), cv2.LINE_AA, shift=4)
            else:
                self._poly(img, pts, False, color=(255, 255, 255), width=3)
        note = self.sp.get("note")
        if note and t >= note.get("t", 0.8):
            img = self._note(img, note, t, R)
        return img

    @staticmethod
    def _poly(img, pts, subj, color=None, width=None):
        import cv2
        c = color or ((255, 196, 7) if subj else (255, 255, 255))
        cv2.polylines(img, [np.int32(np.array(pts) * 16)], False, c, width or (3 if subj else 1), cv2.LINE_AA, shift=4)

    def _note(self, img, note, t, R):
        from PIL import Image, ImageDraw, ImageFont
        x, y, f = self.proj(np.array([note["at"]]), t)
        if not f[0]:
            return img
        k = min(1.0, (t - note.get("t", 0.8)) / 0.25)
        s = 1 + 0.25 * math.sin(k * math.pi) * (1 - k) if k < 1 else 1.0
        size = int(118 * s * k) or 1
        card = Image.new("RGBA", (size + 24, size + 24), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rectangle([12, 14, size + 12, size + 14], fill=(0, 0, 0, 90))
        d.rectangle([8, 8, size + 8, size + 8], fill=(246, 243, 236, 255))
        fnt = ImageFont.truetype(str(FRONTIER / "assets" / "fonts" / "Gelasio-SemiBoldItalic.ttf"), max(8, int(size * 0.62)))
        d.text((8 + size / 2, 8 + size / 2), note.get("text", "?"), font=fnt, fill=(20, 18, 16, 255), anchor="mm")
        card = card.rotate(-6, resample=Image.BICUBIC, expand=True)
        base = Image.fromarray(img).convert("RGBA")
        base.alpha_composite(card, (int(x[0] - card.width / 2), int(y[0] - card.height / 2)))
        return np.asarray(base.convert("RGB"))


def render(spec: dict, out=None, still=None, w=1920, h=1080):
    g = Globe(spec, w, h)
    if still:
        from PIL import Image
        Image.fromarray(g.frame(float(still[0]))).save(still[1])
        return
    fps, n = 30, int(round(float(spec.get("duration", 9.0)) * 30))
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-crf", "18",
           "-preset", "medium", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(n):
        ff.stdin.write(np.ascontiguousarray(g.frame(f / fps)).tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg failed")


if __name__ == "__main__":
    sp = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if sys.argv[2] == "--still":
        render(sp, still=(sys.argv[3], sys.argv[4]))
    else:
        render(sp, out=sys.argv[2])
