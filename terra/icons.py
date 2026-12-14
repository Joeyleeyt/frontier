#!/usr/bin/python3
"""terra/icons.py — TERRA sticker icons: generate -> key -> sticker -> library index.

Look (Fortune of Nations): glossy, richly textured 3D game-asset icons, three-quarter view, with a THICK WHITE
die-cut sticker outline, a light-grey sticker edge on the lower right and a soft drop shadow.
Measured on the reference at 1080p: outline ~4-5 px on 70-120 px icons (~5 % of the icon size), ~11 px on a
410 px hero sticker (~3.4 %); the outline is crisp white top-left, a ~1 r grey wall shows bottom-right, then a
soft shadow (~25 % darker than the map). See ~/frontier_mapmotion/dev/icons/LOG.md.

    python3 icons.py make "<slug>" "<description>" [--bg green|magenta] [--tags a,b]
    python3 icons.py batch list.json        # [{"slug","desc","tags":[],"bg":null}, ...]
    python3 icons.py restick [slug ...]     # re-bake stickers from the saved cutouts (free)
    from terra import icons; icons.ensure("tea_pot", "porcelain tea pot")   # -> sticker path, cached
    icons.sized("ore_mountain", 400)        # hero size on screen -> thinner-outline copy (reference: 11 px at 410 px)
    icons.find("gold wealth")               # -> ranked library slugs

Files per slug in assets/icons/: <slug>.png (sticker + baked shadow), <slug>_outline.png (sticker, no shadow,
same canvas), raw/<slug>.png (model output), cut/<slug>.png (RGBA cutout). index.json describes them.
"""
import fcntl
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
FR = HERE.parent
LIB = HERE / 'assets' / 'icons'
INDEX = LIB / 'index.json'
MODEL = 'openai/gpt-image-2.5-flare/text-to-image'     # model test 2026-10-10: best look + flat #00FF00 backdrop
PRICE = {'openai/gpt-image-2.5-flare/text-to-image': 0.024, 'bytedance/seedream-v4': 0.027,
         'wavespeed-ai/z-image/turbo': 0.005}
BG = {'green': ('pure bright green', '#00FF00'), 'magenta': ('pure bright magenta', '#FF00FF')}
STYLE = ("{subject}. A single detailed glossy 3D illustrated game-asset icon in the style of premium mobile strategy "
         "game item art: hand-painted textures over a 3D render, rich real materials as the object itself would have "
         "them (wood grain, polished gold, worn metal, aged parchment where they belong), warm golden key light from "
         "the upper left, saturated rich colours, crisp fine details, three-quarter view from slightly above. Only "
         "this one object, fully visible and centred with a generous empty margin around it. Isolated on a perfectly "
         "flat solid {bgname} ({bghex}) chroma-key background: no shadow on the background, no ground, no scenery, "
         "no labels, no captions, no writing, no border, no outline, no frame.")
GREENISH = re.compile(r"\b(green|tree|trees|pine|palm|leaf|leaves|plant|grass|rice|cactus|forest|bush|check|lime|"
                      r"frog|jungle|emerald|olive|army|soldier|tank|military|banknotes?|cash|globe|earth|cotton|apple|"
                      r"lettuce|cabbage|vegetable|field|microchip|chip|circuit|dam|container ship|crop|farm field)\b", re.I)
OUTLINE_FRAC = 0.05      # outline radius / sqrt(w*h) of the object, for icons shown ~60-130 px tall at 1080p
FACE_PX = 640            # the sticker is baked with the object's long side at this many px


def outline_frac_for(display_px: float) -> float:
    """Outline fraction matching the reference for an icon shown `display_px` (sqrt(w*h)) big at 1080p:
    4.6 px at 100 px, 11.5 px at 340 px (fit outline_px = 4.6 * (size/100)^0.68)."""
    return 0.046 * (max(display_px, 20) / 100.0) ** -0.32


def slugify(text: str) -> str:
    s = re.sub(r"\(.*?\)", " ", text.lower())
    s = re.sub(r"[^a-z0-9]+", "_", s).strip('_')
    return '_'.join(s.split('_')[:5]) or 'icon'


def auto_bg(description: str) -> str:
    return 'magenta' if GREENISH.search(description) else 'green'


def prompt_for(description: str, bg: str = 'green') -> str:
    name, hexv = BG[bg]
    return STYLE.format(subject=description.strip().rstrip('.'), bgname=name, bghex=hexv)


@contextmanager
def _lock(name: str):
    LIB.mkdir(parents=True, exist_ok=True)
    with open(LIB / f'.{name}.lock', 'w') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def generate(name: str, prompt: str, out_dir, model: str = MODEL, bg: str = 'green', log=print) -> Path:
    """One image call (serialised machine-wide: the wallet check is not parallel-safe) -> raw PNG path."""
    out = Path(out_dir) / f'{name}.png'
    out.parent.mkdir(parents=True, exist_ok=True)
    cwd = os.getcwd()
    os.chdir(FR)
    sys.path.insert(0, str(FR))
    try:
        import make_video  # noqa: F401  (loads .env with the WaveSpeed key)
        import wavespeed
        if 'gpt-image' in model:
            payload = {"prompt": prompt, "aspect_ratio": "1:1", "output_format": "png"}
        elif 'seedream' in model:
            payload = {"prompt": prompt, "size": "1024*1024"}
        else:
            payload = {"prompt": prompt, "size": "1024*1024", "output_format": "png"}
        with _lock('wavespeed'):
            wavespeed.run(model, payload, out, label=name, log=log)
    finally:
        os.chdir(cwd)
    return out


# ----------------------------------------------------------------------------------------------- key
def _border(a: np.ndarray, w: int = 6) -> np.ndarray:
    return np.concatenate([a[:w].reshape(-1, 3), a[-w:].reshape(-1, 3), a[:, :w].reshape(-1, 3), a[:, -w:].reshape(-1, 3)])


def _hue_dist(h, c):
    return np.abs((h - c + 180.0) % 360.0 - 180.0)


def _unspill_magenta(rgb, alpha, M, near_px: float = 8.0, far_px: float = 20.0, strong: bool = False):
    """Magenta spill (pink rims on grains/fronds/bolls, the model's bounce light + edge mixing) -> the local object
    colour. F = local colour of the opaque object >= 6 px inside (clear magenta excluded, multi-scale normalised blur).
    A pink/magenta-hued pixel near the edge (or a clearly magenta one anywhere) that is a shaded mix of F and the
    backdrop (least squares P ~ x F + y M with a small residual, y > 0) takes F's chroma at its own brightness; skipped
    where F itself is red/pink (red apple, ship hull). strong=True (per icon, key_opts {'unspill_strong': true}) for
    subjects with no red/pink of their own whose whole rim the model painted pink (rice grains): F ignores every
    pink-hued px, reach 32 px, looser fit, orange F allowed. Returns (rgb, weight 0..1 of the fix)."""
    M = np.asarray(M, np.float32)
    hsv = cv2.cvtColor((np.clip(rgb, 0, 255) / 255.0).astype(np.float32), cv2.COLOR_RGB2HSV)
    dpk = _hue_dist(hsv[..., 0], 330.0)
    s = hsv[..., 1]
    pinkw = np.clip((50.0 - dpk) / 12.0, 0, 1) * np.clip((s - 0.08) / 0.12, 0, 1)    # hue ~280..20
    magw = np.clip((25.0 - dpk) / 8.0, 0, 1) * np.clip((s - 0.2) / 0.15, 0, 1)       # hue ~305..355, clear magenta
    dbg = cv2.distanceTransform((alpha >= 0.08).astype(np.uint8), cv2.DIST_L2, 3)
    if strong:
        far_px = 32.0
    w = ((alpha >= 0.98) & (dbg >= 6) & ((pinkw if strong else magw) < 0.05)).astype(np.float32)
    F = np.zeros_like(rgb)
    Wt = np.zeros(alpha.shape, np.float32)
    for sg in (3.0, 7.0, 16.0, 40.0):                # fine first; coarser scales fill where it had no samples
        ws = cv2.GaussianBlur(w, (0, 0), sg)
        fs = cv2.GaussianBlur(rgb * w[..., None], (0, 0), sg)
        take = (Wt < 0.03) & (ws > 0.01)
        F[take] = fs[take] / ws[take][:, None]
        Wt[take] = ws[take]
    Fh = cv2.cvtColor((np.clip(F, 0, 255) / 255.0).astype(np.float32), cv2.COLOR_RGB2HSV)
    fok = np.where(Fh[..., 1] < 0.15, 1.0,
                   np.clip((_hue_dist(Fh[..., 0], 345.0) - (22.0 if strong else 40.0)) / 12.0, 0, 1))
    fok = fok * (Wt > 0.01)
    ff = (F * F).sum(-1); fm = (F * M).sum(-1); mm = float((M * M).sum())
    fp = (F * rgb).sum(-1); mp = (rgb * M).sum(-1)
    det = np.maximum(ff * mm - fm * fm, 1.0)
    x = (fp * mm - fm * mp) / det
    y = (ff * mp - fm * fp) / det
    fit = x[..., None] * F + y[..., None] * M
    rel = np.sqrt(((rgb - fit) ** 2).sum(-1)) / np.maximum(np.sqrt((rgb ** 2).sum(-1)), 30.0)
    gate = 0.3 if strong else 0.2
    mix = np.clip((gate - rel) / 0.06, 0, 1) * (y > 0.02) * (x > 0)
    mix = np.maximum(mix, np.clip((4.0 - dbg) / 1.5, 0, 1) * (y > 0.02))   # outer 2-3 px: any pink is spill
    reach = np.clip((far_px - dbg) / (far_px - near_px), 0, 1)
    wgt = (np.maximum(pinkw * reach, magw) * mix * fok * (alpha > 0.02)).astype(np.float32)
    Y = lambda c: 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]
    ratio = 0.5 * (Y(rgb) / np.maximum(Y(F), 1.0)) + 0.5 * (rgb.max(-1) / np.maximum(F.max(-1), 1.0))
    tgt = np.clip(F * np.clip(ratio, 0, 2.5)[..., None], 0, 255)
    return rgb + (tgt - rgb) * wgt[..., None], wgt


def key(raw, pad: int = 6, keep_frac: float = 0.015, gap_hue: float = 20.0,
        magenta_unspill: bool = True, unspill_strong: bool = False) -> Image.Image:
    """Chroma-key a generated icon -> trimmed RGBA cutout.
    Background = median of the border pixels. Key value kv = min(high channels) - max(low channels) (green: G-max(R,B),
    magenta: min(R,B)-G), normalised by the backdrop's own kv. Only backdrop connected to the border (plus interior holes
    that are almost pure backdrop) is removed, so green jewels inside a chest stay opaque; the edge band gets a soft
    alpha, colour un-mixing and despill; specks smaller than keep_frac of the main body are dropped."""
    im = Image.open(raw).convert('RGB') if not isinstance(raw, Image.Image) else raw.convert('RGB')
    a = np.asarray(im).astype(np.float32)
    bgc = np.median(_border(a), 0)
    hi = bgc > 128
    if hi.all() or (~hi).all():                      # not a chroma backdrop: fall back to the strongest channel
        hi = bgc >= bgc.max() - 1
    kv = a[..., hi].min(-1) - a[..., ~hi].max(-1)
    kvb = max(float(bgc[hi].min() - bgc[~hi].max()), 40.0)
    kvn = kv / kvb
    cr = np.clip(kv, 0, None) / (a.max(-1) + 1.0)      # chroma ratio: also catches darker backdrop shading
    crn = cr / max(float((bgc[hi].min() - bgc[~hi].max()) / (bgc.max() + 1.0)), 0.2)
    bglike = np.maximum(kvn, 0.92 * crn)
    dist = np.sqrt(((a - bgc) ** 2).sum(-1))         # plain RGB distance to the backdrop colour
    hard = (bglike > 0.55).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(hard, connectivity=8)
    H, W = hard.shape
    region = np.zeros_like(hard)
    glass = np.zeros_like(hard)
    edge_ids = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    for i in range(1, n):
        if i in edge_ids:
            region[lab == i] = 1
        else:                                        # a hole showing the backdrop (rigging, railings, handles)?
            m = lab == i                             # yes if it holds a near-exact backdrop pixel, or is a thin
            if dist[m].min() < 20:                   # bright sliver; a green gem is thick and never that exact
                region[m] = 1
            elif np.percentile(bglike[m], 90) > 0.72 and \
                    cv2.distanceTransform(m.astype(np.uint8), cv2.DIST_L2, 3).max() <= 2.0:
                region[m] = 1
        if not region[lab == i].any() and stats[i, cv2.CC_STAT_AREA] >= 150:
            m = lab == i                             # bright, only half-backdrop-coloured = glass seen through
            if np.median(a.max(-1)[m]) > 150 and np.median(dist[m]) < 110:      # (dark green gems stay)
                glass[m] = 1
    # backdrop-hued patches the first pass kept (gaps in a tangle, a car window): same hue as the backdrop (+-20 deg),
    # bright; less saturated = tinted glass (re-backed white), fully saturated = the backdrop through a gap (removed).
    # Leaves/bushes sit 30-40 deg off the green backdrop, dark green gems are dark: both stay.
    hsv = cv2.cvtColor((a / 255.0).astype(np.float32), cv2.COLOR_RGB2HSV)
    bh = cv2.cvtColor((bgc / 255.0).reshape(1, 1, 3).astype(np.float32), cv2.COLOR_RGB2HSV)[0, 0, 0]
    dh = np.abs((hsv[..., 0] - bh + 180.0) % 360.0 - 180.0)
    # gap_hue: +-20 deg keeps bushes/leaves (30-40 deg off the green backdrop); subjects without foliage (tumbleweed)
    # pass a wider window so yellow-green backdrop seen through a twig tangle goes too.
    cand = ((dh < gap_hue) & (kv > 0.15 * kvb) & (region == 0) & (glass == 0)).astype(np.uint8)
    n2, l2, s2, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    for i in range(1, n2):
        if s2[i, cv2.CC_STAT_AREA] < 20:
            continue
        m = l2 == i
        if np.median(hsv[..., 2][m]) * 255 < 140:
            continue
        if np.median(hsv[..., 1][m]) < 0.8:
            glass[m] = 1
        else:
            region[m] = 1
    if glass.any():                                  # re-back the glass on white, like the reference hourglass:
        tint = ((kv > 0.08 * kvb) & (region == 0)).astype(np.uint8) | glass   # grow over the tinted pane
        _, tl = cv2.connectedComponents(tint, connectivity=8)
        g = np.isin(tl, np.unique(tl[glass > 0])).astype(np.uint8)
        g = cv2.dilate(g, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))) > 0   # whole pane + its rim
        t = np.clip(kv / kvb, 0, 1)[..., None] * g[..., None]       # share of backdrop in each pixel
        a = np.clip(a + (255.0 - bgc) * t, 0, 255)                   # swap that share for white
        kv = a[..., hi].min(-1) - a[..., ~hi].max(-1)
        kvn = kv / kvb
        cr = np.clip(kv, 0, None) / (a.max(-1) + 1.0)
        bglike = np.where(g, np.maximum(kvn, 0.92 * cr / max(float(kvb / (bgc.max() + 1.0)), 0.2)), bglike)
    near = cv2.dilate(region, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    soft = np.clip(1.0 - (bglike - 0.12) / (0.90 - 0.12), 0.0, 1.0)
    alpha = np.where(near > 0, soft, 1.0)
    alpha[region > 0] = np.minimum(alpha[region > 0], soft[region > 0])
    pure = dist < 28                                 # the exact backdrop colour anywhere is never the object
    alpha[pure] = np.minimum(alpha[pure], soft[pure])
    alpha[alpha < 0.04] = 0.0
    # specks: keep the main body and anything at least keep_frac of it
    body = (alpha > 0.5).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(body, connectivity=8)
    if n > 1:
        areas = stats[1:, cv2.CC_STAT_AREA]
        big = areas.max()
        keep = np.zeros(n, bool)
        keep[1:] = areas >= keep_frac * big
        kept = keep[lab].astype(np.uint8)
        kept = cv2.dilate(kept, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        alpha = alpha * kept
    # un-mix the backdrop out of the edge band, then despill what is left
    band = (near > 0) & (alpha > 0)
    al = np.clip(alpha, 0.05, 1.0)[..., None]
    unmixed = np.clip((a - (1.0 - al) * bgc) / al, 0, 255)
    rgb = np.where(band[..., None], unmixed, a)
    done = np.zeros(alpha.shape, np.float32)
    if hi.sum() == 2 and magenta_unspill:            # magenta: the min(R,B)-G despill turns pink rims red
        rgb, done = _unspill_magenta(rgb, alpha, bgc, strong=unspill_strong)
    kv2 = rgb[..., hi].min(-1) - rgb[..., ~hi].max(-1)
    dbg = cv2.distanceTransform((alpha >= 0.08).astype(np.uint8), cv2.DIST_L2, 3)
    reach = np.clip((14.0 - dbg) / 8.0, 0.0, 1.0)  # full despill within 6 px of the backdrop, none past 14 px
    spill = np.clip(kv2, 0, None) * np.maximum(reach, band)   # (green gems deep inside keep their colour)
    spill = spill * (1.0 - done)
    for c in np.where(hi)[0]:
        rgb[..., c] -= spill
    rgba = np.dstack([np.clip(rgb, 0, 255), alpha * 255.0]).astype(np.uint8)
    ys, xs = np.where(alpha > 0.02)
    if not len(xs):
        raise ValueError(f'key: nothing left after keying {raw}')
    y0, y1, x0, x1 = max(ys.min() - pad, 0), min(ys.max() + pad + 1, H), max(xs.min() - pad, 0), min(xs.max() + pad + 1, W)
    out = Image.fromarray(np.ascontiguousarray(rgba[y0:y1, x0:x1]))
    out.info['bg'] = tuple(int(v) for v in bgc)
    out.info['touches_edge'] = bool(ys.min() <= 2 or xs.min() <= 2 or ys.max() >= H - 3 or xs.max() >= W - 3)
    return out


# ------------------------------------------------------------------------------------------- sticker
def _resize(im: Image.Image, size) -> Image.Image:
    return im.convert('RGBa').resize(size, Image.LANCZOS).convert('RGBA')   # premultiplied: no dark fringe


def _shift(m: np.ndarray, dx: float, dy: float) -> np.ndarray:
    M = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(m, M, (m.shape[1], m.shape[0]), flags=cv2.INTER_LINEAR, borderValue=0)


def sticker(cutout, outline_frac: float = OUTLINE_FRAC, shadow=True, face_px: int = FACE_PX,
            wall: float = 1.0, wall_dir=(0.55, 0.85), shadow_off=(0.2, 0.8), shadow_sigma: float = 0.7,
            shadow_alpha: float = 0.42, fill_holes: bool = True):
    """Cutout -> (sticker_with_shadow, sticker_no_shadow, meta). Both share one canvas, padded evenly so the object
    centre is the canvas centre. r = outline_frac * sqrt(w*h) of the object (after scaling its long side to face_px).
    Layers: soft shadow (union of outline+wall, offset shadow_off*r, blur shadow_sigma*r) < grey die-cut wall
    (outline swept along wall_dir*r*wall, 226 -> 166 grey) < white outline (anti-aliased Euclidean dilation of the
    alpha, curvature-smoothed) < object. shadow=False skips the shadow layer in the first image too."""
    cut = cutout if isinstance(cutout, Image.Image) else Image.open(cutout)
    cut = cut.convert('RGBA')
    bb = cut.getchannel('A').point(lambda v: 255 if v > 5 else 0).getbbox() or (0, 0) + cut.size
    cut = cut.crop(bb)
    s = face_px / max(cut.size)
    cut = _resize(cut, (max(1, round(cut.width * s)), max(1, round(cut.height * s))))
    w, h = cut.size
    r = outline_frac * (w * h) ** 0.5
    vx, vy = wall_dir[0] * r * wall, wall_dir[1] * r * wall
    ox, oy = shadow_off[0] * r, shadow_off[1] * r
    sg = max(shadow_sigma * r, 0.5)
    P = int(np.ceil(r + max(vx, vy) + max(ox, oy) + 2.5 * sg)) + 2
    Wc, Hc = w + 2 * P, h + 2 * P
    obj = np.zeros((Hc, Wc, 4), np.float32)
    obj[P:P + h, P:P + w] = np.asarray(cut).astype(np.float32) / 255.0
    A = obj[..., 3]
    inside = (A > 0.5).astype(np.uint8)
    d = cv2.distanceTransform(1 - inside, cv2.DIST_L2, 5)
    hard = (d <= r).astype(np.float32)
    sm_s = max(0.3 * r, 0.6)
    sm = cv2.GaussianBlur(hard, (0, 0), sm_s)
    O = np.clip((sm - 0.5) * 2.5 * sm_s + 0.5, 0, 1)
    if fill_holes:                                   # die-cut: enclosed gaps (padlock shackle, lens) are backed white
        ff = (O < 0.5).astype(np.uint8)
        n_, lab_ = cv2.connectedComponents(ff, connectivity=4)
        outside = set(np.unique(np.concatenate([lab_[0], lab_[-1], lab_[:, 0], lab_[:, -1]])))
        holes = (ff > 0) & ~np.isin(lab_, list(outside))
        if holes.any():                              # grow into the anti-aliased 0.5..1 rim of each hole too, or
            k = int(np.ceil(0.3 * r)) + 1            # it stays part-white over the grey wall = a baked grey ring
            ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1))
            holes = cv2.dilate(holes.astype(np.uint8), ker) > 0
        O[holes] = 1.0
    O = np.maximum(O, A)
    # die-cut wall: the outline swept down-right, shaded light -> darker grey along the sweep
    n = max(1, int(np.ceil(np.hypot(vx, vy))))
    Wa = np.zeros_like(O)
    T = np.ones_like(O)
    for k in range(1, n + 1):
        sk = _shift(O, vx * k / n, vy * k / n)
        new = (sk > 0.5) & (T >= 1.0) & (O < 0.5)
        T[new] = k / n
        Wa = np.maximum(Wa, sk)
    wall_rgb = (226.0 - 60.0 * T)[..., None] / 255.0 * np.array([1.0, 0.992, 0.98], np.float32)
    U = np.maximum(O, Wa)
    S = cv2.GaussianBlur(_shift(U, ox, oy), (0, 0), sg) * shadow_alpha

    def over(dst, rgb, al):                      # straight-alpha "over"
        al = al[..., None]
        da = dst[..., 3:4]
        oa = al + da * (1 - al)
        orgb = (rgb * al + dst[..., :3] * da * (1 - al)) / np.maximum(oa, 1e-6)
        return np.concatenate([orgb, oa], -1)

    base = np.zeros((Hc, Wc, 4), np.float32)
    shadow_rgb = np.broadcast_to(np.array([0.09, 0.07, 0.05], np.float32), (Hc, Wc, 3))
    white = np.ones((Hc, Wc, 3), np.float32)
    body = over(over(base, wall_rgb, Wa), white, O)
    body = over(body, obj[..., :3], A)
    withsh = over(over(base, shadow_rgb, S), wall_rgb, Wa)
    withsh = over(over(withsh, white, O), obj[..., :3], A)
    to_im = lambda x: Image.fromarray(np.clip(x * 255.0 + 0.5, 0, 255).astype(np.uint8))
    meta = {'outline_px': round(r, 1), 'pad_px': P, 'face_box': [P, P, P + w, P + h], 'size': [Wc, Hc],
            'aspect': round(w / h, 3), 'outline_frac': outline_frac}
    return to_im(withsh if shadow else body), to_im(body), meta


# ------------------------------------------------------------------------------------------- library
def load_index() -> dict:
    try:
        return json.loads(INDEX.read_text())
    except (OSError, ValueError):
        return {}


def _save_entry(slug: str, entry: dict):
    with _lock('index'):
        idx = load_index()
        idx[slug] = entry
        tmp = INDEX.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(sorted(idx.items())), indent=1, ensure_ascii=False))
        tmp.replace(INDEX)


def bake(slug: str, cut_path=None, outline_frac: float = OUTLINE_FRAC) -> dict:
    """(Re)bake <slug>.png and <slug>_outline.png from cut/<slug>.png. No API call."""
    cut = Image.open(cut_path or LIB / 'cut' / f'{slug}.png')
    st, body, meta = sticker(cut, outline_frac=outline_frac)
    st.save(LIB / f'{slug}.png', optimize=True)
    body.save(LIB / f'{slug}_outline.png', optimize=True)
    return meta


def make(slug: str, description: str, tags=None, bg: str = None, model: str = MODEL, force: bool = False,
         key_opts: dict = None, log=print) -> dict:
    """Generate (unless raw/<slug>.png exists), key, bake, index. Returns the index entry."""
    slug = slugify(slug)
    bg = bg or auto_bg(description)
    prompt = prompt_for(description, bg)
    raw = LIB / 'raw' / f'{slug}.png'
    with _lock(f'make_{slug}'):
        cost = 0.0
        if force or not raw.exists():
            generate(slug, prompt, raw.parent, model=model, bg=bg, log=log)
            cost = PRICE.get(model, 0.03)
        old = load_index().get(slug, {})
        kopts = dict(old.get('key_opts') or {}, **(key_opts or {}))
        cut = key(raw, **kopts)
        (LIB / 'cut').mkdir(parents=True, exist_ok=True)
        cut.save(LIB / 'cut' / f'{slug}.png', optimize=True)
        meta = bake(slug)
        entry = {'file': f'cut/{slug}.png', 'sticker': f'{slug}.png', 'outline': f'{slug}_outline.png',
                 'raw': f'raw/{slug}.png', 'desc': description, 'prompt': prompt,
                 'tags': sorted(set(tags or old.get('tags') or slug.split('_'))), 'aspect': meta['aspect'],
                 'bg': bg, 'model': model, **{k: meta[k] for k in ('outline_px', 'outline_frac', 'pad_px',
                                                                    'face_box', 'size')},
                 **({'key_opts': kopts} if kopts else {}),
                 'cost': round(old.get('cost', 0.0) + cost, 4), 'cropped': cut.info.get('touches_edge', False),
                 'made': time.strftime('%Y-%m-%d %H:%M')}
        _save_entry(slug, entry)
    log(f'  icon {slug}: {entry["size"][0]}x{entry["size"][1]} aspect {entry["aspect"]} bg {bg}'
        + (' CROPPED-AT-EDGE' if entry['cropped'] else '') + (f' (${cost:.3f})' if cost else ' (cached raw)'))
    return entry


def path(slug: str, kind: str = 'sticker') -> Path:
    """kind: 'sticker' (baked shadow), 'outline' (no shadow), 'file' (plain cutout)."""
    e = load_index().get(slug)
    return LIB / e[kind] if e else None


def ensure(slug: str, description: str = None, tags=None, bg: str = None, kind: str = 'sticker', log=print) -> Path:
    """The icon for `slug`, generated on demand in the library style when the library lacks it (cached).
    Safe to call from several processes: the generate step is serialised machine-wide."""
    slug = slugify(slug)
    p = path(slug, kind)
    if p and p.exists():
        return p
    make(slug, description or slug.replace('_', ' '), tags=tags, bg=bg, log=log)
    return path(slug, kind)


def sized(slug: str, display_px: float, shadow: bool = True) -> Path:
    """Sticker whose outline matches the reference at `display_px` (sqrt(w*h) on a 1080p frame). Within 15 % of the
    default the library file is returned; heroes (e.g. a 400 px Cerro Rico) get a thinner-outline copy, cached as
    <slug>_o<permille>.png / _o<permille>_outline.png. No API call."""
    frac = outline_frac_for(display_px)
    if abs(frac / OUTLINE_FRAC - 1) < 0.15:
        return path(slug, 'sticker' if shadow else 'outline')
    tag = f'_o{round(frac * 1000)}'
    out = LIB / f'{slug}{tag}{"" if shadow else "_outline"}.png'
    if not out.exists():
        st, body, _ = sticker(LIB / 'cut' / f'{slug}.png', outline_frac=frac)
        st.save(LIB / f'{slug}{tag}.png', optimize=True)
        body.save(LIB / f'{slug}{tag}_outline.png', optimize=True)
    return out


def find(words: str, limit: int = 5) -> list:
    """Library slugs ranked by word overlap with `words` (slug, tags, description)."""
    q = set(re.findall(r'[a-z0-9]+', words.lower()))
    scored = []
    for slug, e in load_index().items():
        bag = set(re.findall(r'[a-z0-9]+', ' '.join([slug, e.get('desc', ''), ' '.join(e.get('tags', []))]).lower()))
        sc = len(q & bag)
        if sc:
            scored.append((sc, slug))
    return [s for _, s in sorted(scored, key=lambda t: (-t[0], t[1]))[:limit]]


def batch(items: list, budget: float = 4.0, force: bool = False, log=print) -> float:
    """items: [{"slug","desc","tags":[],"bg":null}] -> dollars spent. Stops before the budget is exceeded."""
    spent = 0.0
    for i, it in enumerate(items, 1):
        slug = slugify(it.get('slug') or it['desc'])
        if not force and path(slug) and path(slug).exists():
            log(f'[{i}/{len(items)}] {slug}: in the library'); continue
        if spent + PRICE.get(MODEL, 0.03) > budget:
            log(f'budget ${budget:.2f} reached — stopping before {slug}'); break
        log(f'[{i}/{len(items)}] {slug}')
        had = (LIB / 'raw' / f'{slug}.png').exists()
        try:
            make(slug, it['desc'], tags=it.get('tags'), bg=it.get('bg'), force=force, log=log)
            spent += PRICE.get(MODEL, 0.03) if force or not had else 0.0
        except Exception as ex:                       # noqa: BLE001 - one bad icon must not stop the batch
            log(f'  FAILED {slug}: {str(ex)[:200]}')
    return spent


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='TERRA sticker icon library')
    sub = ap.add_subparsers(dest='cmd', required=True)
    m = sub.add_parser('make'); m.add_argument('slug'); m.add_argument('desc')
    m.add_argument('--bg', choices=list(BG)); m.add_argument('--tags', default='')
    m.add_argument('--force', action='store_true', help='new model call even if raw/<slug>.png exists')
    m.add_argument('--gap-hue', type=float, help='key: hue window (deg) of backdrop seen through gaps; '
                   'default 20 keeps foliage, ~45 for subjects with no foliage (tumbleweed)')
    b = sub.add_parser('batch'); b.add_argument('list_json'); b.add_argument('--budget', type=float, default=4.0)
    b.add_argument('--force', action='store_true')
    r = sub.add_parser('restick'); r.add_argument('slugs', nargs='*')
    r.add_argument('--rekey', action='store_true'); r.add_argument('--outline-frac', type=float, default=OUTLINE_FRAC)
    sub.add_parser('list')
    a = ap.parse_args()
    if a.cmd == 'make':
        make(a.slug, a.desc, tags=[t for t in a.tags.split(',') if t] or None, bg=a.bg, force=a.force,
             key_opts={'gap_hue': a.gap_hue} if a.gap_hue else None)
    elif a.cmd == 'batch':
        items = json.loads(Path(a.list_json).read_text())
        print(f'spent ${batch(items, budget=a.budget, force=a.force):.3f}')
    elif a.cmd == 'restick':
        idx = load_index()
        for s in a.slugs or sorted(idx):
            if a.rekey:
                key(LIB / 'raw' / f'{s}.png', **(idx[s].get('key_opts') or {})).save(LIB / 'cut' / f'{s}.png',
                                                                                    optimize=True)
            meta = bake(s, outline_frac=a.outline_frac)
            e = idx[s]; e.update({k: meta[k] for k in ('aspect', 'outline_px', 'outline_frac', 'pad_px', 'face_box', 'size')})
            _save_entry(s, e); print('rebaked', s)
    else:
        for s, e in load_index().items():
            print(f'{s:32s} {e["aspect"]:5.2f} {e["bg"]:8s} {",".join(e["tags"])}')
