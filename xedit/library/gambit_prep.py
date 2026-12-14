"""xedit/library/gambit_prep.py — the GAMBIT screen-print finishing a library template applies to its slot pictures (PIL, cached).

A GAMBIT picture is never colour: a grayscale cut-out with a 3 px near-black outline and a blue mis-registration line (the
offset print), people as HEAD-ONLY tokens (cut a little under the jaw, they sit on a blue pawn), the speaker of a quote in a
small torn blue circle, a photo in a torn Klein-rimmed window. xedit/assets.py bakes the same finishing for the pipeline
(files named <stem>__gambit.png); a slot with `tone: "gambit"` gets it here when the file is a raw cut-out — a file whose
name already ends in `__gambit` is used as it is (no second outline).

    gambit_print(path, brand, px_h=560, px_w=None) -> Path   grayscale + outline + offset print, trimmed
    head_cut(path)                                  -> Path   the head of a person cut-out (YuNet face box), cut under the jaw
    circle_portrait(path, brand)                    -> Path   head + shoulders in a torn Klein circle
    window_photo(path, brand, px_w=1500)            -> Path   a grayscale photo inside a torn Klein-rimmed window
Outputs live in library/build/gambit/ (keyed by the file content + parameters).
"""
from __future__ import annotations

import hashlib
import math
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "build" / "gambit"
INK = (10, 10, 10)


def _hex(c, default="#0A14B8"):
    c = str(c or default).strip().lstrip("#")
    if len(c) == 3:
        c = "".join(x * 2 for x in c)
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def print_blue(brand) -> tuple:
    """The mis-registration colour: the brand's accent2, 22 % brighter (Klein #0A14B8 -> #0C18E0, the study's #1A2BE0)."""
    r, g, b = _hex((brand or {}).get("accent2"))
    return tuple(min(255, int(v * 1.22 + 3)) for v in (r, g, b))


def _key(path: Path, *extra) -> str:
    h = hashlib.sha1(Path(path).read_bytes())
    for e in extra:
        h.update(repr(e).encode())
    return h.hexdigest()[:16]


def _cached(name: str, path: Path, *extra) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    return OUT / f"{_key(path, name, *extra)}__gambit.png"


# ── small PIL helpers (ported from replicas/r07_gambit/work/gb_prep.py) ─────────────────────────────────────────────
def clean_alpha(a, lo=20, hi=235):
    """Hard-ish alpha: kills the faint halo of the background remover, keeps a 1-2 px anti-aliased rim."""
    return a.point(lambda v: 0 if v <= lo else 255 if v >= hi else int((v - lo) * 255 / (hi - lo)))


def drop_specks(a, min_frac=0.004):
    """Remove small disconnected blobs from an alpha mask (keeps components >= min_frac of the biggest)."""
    try:
        import numpy as np
        from scipy import ndimage
        from PIL import Image
    except ImportError:
        return a
    m = np.asarray(a) > 40
    lab, n = ndimage.label(m)
    if n <= 1:
        return a
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = sizes >= max(sizes.max() * min_frac, 50)
    out = np.asarray(a).copy()
    out[~keep[lab]] = 0
    return Image.fromarray(out)


def dilate(a, px):
    from PIL import ImageFilter
    b = a
    for _ in range(int(px)):
        b = b.filter(ImageFilter.MaxFilter(3))
    return b.filter(ImageFilter.GaussianBlur(0.6))


def grey_body(rgb, contrast=1.25, bright=1.02, lo=10, hi=242):
    from PIL import ImageEnhance, ImageOps
    L = ImageOps.grayscale(rgb)
    L = ImageEnhance.Contrast(L).enhance(contrast)
    L = ImageEnhance.Brightness(L).enhance(bright)
    return L.point(lambda v: max(0, min(255, int((v - lo) * 255 / (hi - lo)))))


def trim(im, pad=4):
    bb = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if not bb:
        return im
    return im.crop((max(0, bb[0] - pad), max(0, bb[1] - pad), min(im.width, bb[2] + pad), min(im.height, bb[3] + pad)))


def offset_print(im, outline=3, offset=(3, 3), off_col=(0x1A, 0x2B, 0xE0), ink=INK, body=None, pad=12, contrast=1.25, bright=1.02):
    """[blue silhouette offset (+3,+3)] < [ink silhouette dilated 3 px] < [grayscale photo]."""
    from PIL import Image
    im = im.convert("RGBA")
    a = clean_alpha(im.getchannel("A"))
    if body is None:
        L = grey_body(im.convert("RGB"), contrast, bright)
        body = Image.merge("RGBA", (L, L, L, a))
    big = dilate(a, outline) if outline else a
    w, h = im.width + 2 * pad + max(0, offset[0]), im.height + 2 * pad + max(0, offset[1])
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if off_col is not None:
        bl = Image.new("RGBA", im.size, tuple(off_col) + (255,))
        bl.putalpha(big)
        out.alpha_composite(bl, (pad + offset[0], pad + offset[1]))
    if outline:
        ik = Image.new("RGBA", im.size, tuple(ink) + (255,))
        ik.putalpha(big)
        out.alpha_composite(ik, (pad, pad))
    out.alpha_composite(body, (pad, pad))
    return out


def gambit_print(path, brand=None, px_h: int = 560, px_w: int = None) -> Path:
    """The offset print of a cut-out, made at its on-screen size (`px_h` tall, or `px_w` wide) so the outline stays 3 px."""
    from PIL import Image
    path = Path(path)
    if path.stem.endswith("__gambit"):
        return path
    out = _cached("print", path, px_h, px_w, print_blue(brand))
    if out.exists():
        return out
    im = Image.open(path).convert("RGBA")
    a = clean_alpha(im.getchannel("A"))
    im.putalpha(drop_specks(a, 0.002))
    im = trim(im, 2)
    s = (px_w / im.width) if px_w else (px_h / im.height)
    s = min(s, 1.7)
    if abs(s - 1) > 0.02:
        im = im.resize((max(2, round(im.width * s)), max(2, round(im.height * s))), Image.LANCZOS)
    offset_print(im, off_col=print_blue(brand)).save(out, "PNG")
    return out


# ── the head token ─────────────────────────────────────────────────────────────────────────────────────────────────
def poly_mask(size, poly, ss=4, blur=1.2):
    from PIL import Image, ImageDraw, ImageFilter
    W2, H2 = size[0] * ss, size[1] * ss
    m = Image.new("L", (W2, H2), 0)
    ImageDraw.Draw(m).polygon([(x * ss, y * ss) for x, y in poly], fill=255)
    m = m.resize(size, Image.LANCZOS)
    return m.filter(ImageFilter.GaussianBlur(blur)) if blur else m


def face_box(path):
    """YuNet face box of a picture, in image fractions [x, y, w, h] (cached by xcomp), or None."""
    try:
        from xedit import xcomp
        fi = xcomp.face_info(Path(path))
        return fi["box"] if fi else None
    except Exception:                                                  # noqa: BLE001 - no detector: the caller frames by height
        return None


def head_cut(path, px_h: int = 440) -> Path:
    """The head of a person cut-out: hair, face and ears, cut in a jaw-shaped curve a little under the chin. Without a face
    box the top 36 % of the figure is taken. Not baked yet (gambit_print does that on the result)."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    path = Path(path)
    out = _cached("head", path, px_h)
    out = out.with_name(out.name.replace("__gambit", "__head"))
    if out.exists():
        return out
    im = Image.open(path).convert("RGBA")
    W, H = im.size
    bb = im.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox() or (0, 0, W, H)
    fb = face_box(path)
    if fb:
        x, y, w, h = fb
        fx, fy, fw, fh = x * W, y * H, w * W, h * H
    else:                                                              # the head is the top of the figure
        bw_, bh_ = bb[2] - bb[0], bb[3] - bb[1]
        fw = fh = 0.2 * bh_
        fx, fy = (bb[0] + bb[2]) / 2 - fw / 2, bb[1] + 0.08 * bh_
    cx, cy = fx + fw / 2, fy + fh / 2
    x0, x1 = max(0, cx - 1.05 * fw), min(W, cx + 1.05 * fw)
    y0, y1 = max(0, fy - 0.95 * fh), min(H, fy + 1.10 * fh)
    crop = im.crop((int(x0), int(y0), int(x1), int(y1)))
    cw, ch = crop.size
    ccx, ccy = cx - x0, cy - y0
    m = Image.new("L", (cw * 4, ch * 4), 0)
    d = ImageDraw.Draw(m)
    d.rectangle([0, 0, cw * 4, int(ccy * 4)], fill=255)                # forehead, hair, ears: everything above the eyes' line stays
    d.ellipse([int((ccx - 0.72 * fw) * 4), int((ccy - 0.95 * fh) * 4), int((ccx + 0.72 * fw) * 4), int((ccy + 0.56 * fh) * 4)], fill=255)   # the jaw
    m = m.resize((cw, ch), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.1))
    crop.putalpha(ImageChops.multiply(crop.getchannel("A"), m))
    crop = trim(crop, 2)
    s = px_h / crop.height
    crop = crop.resize((max(2, round(crop.width * s)), max(2, round(crop.height * s))), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out, "PNG")
    return out


# ── the speaker in a torn blue circle ───────────────────────────────────────────────────────────────────────────────
def vnoise(n, seed, scale):
    rr = random.Random(seed)
    knots = [rr.uniform(-1, 1) for _ in range(int(n / scale) + 3)]
    out = []
    for i in range(n):
        f = i / scale
        k = int(f)
        t = (1 - math.cos((f - k) * math.pi)) / 2
        out.append(knots[k] * (1 - t) + knots[k + 1] * t)
    return out


def circle_portrait(path, brand=None, D: int = 560) -> Path:
    """Head and shoulders (grayscale offset print) standing in a torn Klein-blue disc, the speaker of a quote."""
    from PIL import Image, ImageChops
    path = Path(path)
    kl = _hex((brand or {}).get("accent2"))
    out = _cached("circle", path, D, kl, print_blue(brand))
    if out.exists():
        return out
    im = Image.open(path).convert("RGBA")
    W, H = im.size
    fb = face_box(path)
    bb = im.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox() or (0, 0, W, H)
    if fb:
        x, y, w, h = fb
        fx, fy, fw, fh = x * W, y * H, w * W, h * H
    else:
        bh_ = bb[3] - bb[1]
        fw = fh = 0.2 * bh_
        fx, fy = (bb[0] + bb[2]) / 2 - fw / 2, bb[1] + 0.08 * bh_
    cx = fx + fw / 2
    x0, x1 = max(0, cx - 1.7 * fw), min(W, cx + 1.7 * fw)
    y0, y1 = max(0, fy - 0.8 * fh), min(H, fy + 2.1 * fh)
    crop = trim(im.crop((int(x0), int(y0), int(x1), int(y1))), 2)
    out_im = Image.new("RGBA", (D, D), (0, 0, 0, 0))
    c = D / 2
    R0 = D * 0.452
    n = 400
    n1, n2 = vnoise(n + 1, 5, 9), vnoise(n + 1, 9, 2.5)
    ring = [(c + (R0 + 6 * n1[i] + 2.5 * n2[i]) * math.cos(i / n * 2 * math.pi), c + (R0 + 6 * n1[i] + 2.5 * n2[i]) * math.sin(i / n * 2 * math.pi)) for i in range(n)]
    disk = poly_mask((D, D), ring, blur=0.6)
    blue = Image.new("RGBA", (D, D), kl + (255,))
    blue.putalpha(disk)
    out_im.alpha_composite(blue)
    s = (0.92 * D) / crop.height
    ph = crop.resize((max(2, round(crop.width * s)), max(2, round(crop.height * s))), Image.LANCZOS)
    L = grey_body(ph.convert("RGB"))
    body = Image.merge("RGBA", (L, L, L, clean_alpha(ph.getchannel("A"))))
    face = offset_print(ph, outline=3, body=body, pad=0, offset=(3, 3), off_col=print_blue(brand))
    layer = Image.new("RGBA", (D, D), (0, 0, 0, 0))
    layer.alpha_composite(face, (int(c - face.width * 0.5), int(D - face.height + 8)))
    inner = poly_mask((D, D), [(c + (R0 - 12) * math.cos(t / 200 * 2 * math.pi), c + (R0 - 12) * math.sin(t / 200 * 2 * math.pi)) for t in range(200)], blur=0.8)
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), inner))
    out_im.alpha_composite(layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    out_im.save(out, "PNG")
    return out


# ── a photo in a torn window ────────────────────────────────────────────────────────────────────────────────────────
def torn_rect_poly(w, h, amp=6, seed=1, step=3, inset=0):
    pts = []
    sides = [((0, 0), (w, 0), (0, 1)), ((w, 0), (w, h), (-1, 0)), ((w, h), (0, h), (0, -1)), ((0, h), (0, 0), (1, 0))]
    for si, ((x0, y0), (x1, y1), (nx, ny)) in enumerate(sides):
        L = math.hypot(x1 - x0, y1 - y0)
        n = max(2, int(L / step))
        n1 = vnoise(n + 1, seed * 31 + si, 4.0)
        n2 = vnoise(n + 1, seed * 57 + si, 1.3)
        for i in range(n):
            f = i / n
            d = amp * (0.75 * n1[i] + 0.35 * n2[i]) - amp * 0.6 + inset
            pts.append((x0 + (x1 - x0) * f + nx * d, y0 + (y1 - y0) * f + ny * d))
    return pts


def torn_paper(w, h, color, amp=6, seed=1, pad=16, noise=0.06):
    import numpy as np
    from PIL import Image, ImageChops, ImageFilter
    W2, H2 = w + 2 * pad, h + 2 * pad
    poly = [(x + pad, y + pad) for x, y in torn_rect_poly(w, h, amp, seed)]
    m = poly_mask((W2, H2), poly, blur=0.6)
    base = Image.new("RGB", (W2, H2), tuple(color))
    rng = np.random.default_rng(seed)
    nz = rng.normal(0, 1, (H2, W2)).astype(np.float32)
    arr = np.asarray(base).astype(np.float32) * (1 + noise * nz[..., None] * 0.5)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    rim = ImageChops.subtract(m, m.filter(ImageFilter.MinFilter(3)))
    light = Image.new("RGB", (W2, H2), tuple(min(255, int(c * 1.35 + 40)) for c in color))
    img = Image.composite(light, img, rim.point(lambda v: int(v * 0.8))).convert("RGBA")
    img.putalpha(m)
    return img


def window_photo(path, brand=None, px_w: int = 1500, rim: int = 16, aspect: float = 1.78, focus=(0.5, 0.42)) -> Path:
    """A real photograph (grayscale, contrast 1.3) pinned inside a torn Klein-blue window (a surveillance frame / recon photo),
    cropped to `aspect` (16:9 by default, around `focus`) so the window fills the poster whatever the photo's shape."""
    from PIL import Image, ImageEnhance, ImageOps
    path = Path(path)
    kl = _hex((brand or {}).get("accent2"))
    out = _cached("window", path, px_w, kl, aspect, tuple(focus))
    if out.exists():
        return out
    src = ImageOps.grayscale(Image.open(path).convert("RGB"))
    if aspect:
        sw, sh = src.size
        if sw / sh < aspect:                                                        # taller than the window: crop top / bottom
            nh = int(sw / aspect)
            y0 = int(max(0, min(sh - nh, (sh - nh) * focus[1] * 2 - (sh - nh) * 0.0)))
            y0 = int(max(0, min(sh - nh, focus[1] * sh - nh / 2)))
            src = src.crop((0, y0, sw, y0 + nh))
        elif sw / sh > aspect:
            nw = int(sh * aspect)
            x0 = int(max(0, min(sw - nw, focus[0] * sw - nw / 2)))
            src = src.crop((x0, 0, x0 + nw, sh))
    s = px_w / src.width
    ph = ImageEnhance.Contrast(src.resize((px_w, max(2, round(src.height * s))), Image.LANCZOS)).enhance(1.3)
    w, h = ph.size
    paper = torn_paper(w + 2 * rim, h + 2 * rim, kl, amp=7, seed=11)
    pm = poly_mask((w, h), torn_rect_poly(w, h, 5, 23, inset=3), blur=0.6)
    phr = ph.convert("RGBA")
    phr.putalpha(pm)
    paper.alpha_composite(phr, (16 + rim, 16 + rim))
    out.parent.mkdir(parents=True, exist_ok=True)
    paper.save(out, "PNG")
    return out
