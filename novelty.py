"""novelty.py — "does this look resemble any preset?" measured, not claimed (AUTOSTYLE V3 bible §9).

T0  SYMBOLIC   d0(genome, atlas entry) = weighted organ mismatch (§9.3 weights; secondaries count less; organs an
               entry leaves unknown are left out and the weights re-normalised). PASS: >= 0.55 to every shipped style /
               v2 world / learned kit, >= 0.50 to every reference, >= 0.45 to the channel's last 5 looks; T0c: <= 40 %
               of the genome's weight from one reference's genes.
T1  PERCEPTUAL d1(style sheet, atlas sheet) from palette (CIELAB k-means + EMD over CIEDE2000), luminance structure,
               layout (exact text boxes), texture (high-pass, FFT peak, edge orientations) and type (font classes).
               PASS: d1 to the nearest atlas sheet >= q25 of the atlas' own nearest-neighbour distances.
T2  BLIND JUDGE  one grid (X + 5 nearest + 1 far, shuffled, names hidden) -> Claude vision, twice; PASS = NONE twice.
T3  SPREAD     titles made together: pairwise d0 >= 0.50 (and the judge calls them different channels).
G11 AUDIT      200 random titles -> no gene > 25 % of its organ, every organ uses >= 4 genes.

    python novelty.py atlas              build lookreg/atlas/ (fingerprints + proxy sheets + features + q25)
    python novelty.py audit 200          the G11 diversity audit
    python novelty.py near <look.json>   T0 + T1 nearest entries of one look
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lookreg import grammar as gr  # noqa: E402

ATLAS_DIR = HERE / "lookreg" / "atlas"
PASS_T0 = {"preset": 0.55, "world": 0.55, "learned": 0.55, "ref": 0.50, "history": 0.45}
T0C_MAX = 0.40


# ═════════════════════════════════════════ T0 — symbolic distance ═══════════════════════════════════════════════════
def _wset(e: dict, o: str) -> dict:
    p, s = gr.prim(e, o), gr.secs(e, o)
    out = {} if p in ("?",) else {p: 1.0}
    for x in s:
        out[x] = max(out.get(x, 0), 0.5)
    return out


def organ_d(a: dict, b: dict, o: str):
    """Distance on one organ in [0,1], or None when either side does not know its primary gene."""
    pa, pb = gr.prim(a, o), gr.prim(b, o)
    if pa == "?" or pb == "?":
        return None
    wa, wb = _wset(a, o), _wset(b, o)
    keys = set(wa) | set(wb)
    jac = sum(min(wa.get(k, 0), wb.get(k, 0)) for k in keys) / max(1e-9, sum(max(wa.get(k, 0), wb.get(k, 0)) for k in keys))
    return 1.0 - (0.75 * (pa == pb) + 0.25 * jac)


def d0(a: dict, b: dict, detail: bool = False):
    num = den = 0.0
    per = {}
    for o, w in gr.WEIGHTS.items():
        d = organ_d(a, b, o)
        if d is None:
            continue
        num += w * d
        den += w
        per[o] = round(d, 2)
    v = round(num / den, 3) if den else 1.0
    return (v, per) if detail else v


def t0c(genome: dict) -> dict:
    """The largest weight share of the genome's primaries that one reference's fingerprint already contains."""
    used = [o for o in gr.ORDER if gr.prim(genome, o) not in ("-", "?")]
    tot = sum(gr.WEIGHTS[o] for o in used) or 1
    best, who = 0.0, ""
    for r, fp in gr.REF_FP.items():
        share = sum(gr.WEIGHTS[o] for o in used if gr.prim(genome, o) in gr.ids(fp, o)) / tot
        if share > best:
            best, who = share, r
    return {"share": round(best, 3), "ref": who, "pass": best <= T0C_MAX}


def kind_of(name: str) -> str:
    return name.split(":", 1)[0] if ":" in name else "preset"


def t0(genome: dict, history: list = None, atlas: dict = None) -> dict:
    """T0 against the whole atlas (+ the channel's last looks). Returns pass, nearest entries and every failure."""
    atlas = atlas or gr.atlas_fps()
    rows = []
    for name, fp in atlas.items():
        rows.append((d0(genome, fp), name, PASS_T0.get(kind_of(name), 0.55)))
    for k, h in enumerate((history or [])[-5:]):
        rows.append((d0(genome, h), f"history:{k}", PASS_T0["history"]))
    rows.sort()
    fails = [(n, v, th) for v, n, th in rows if v < th]
    c = t0c(genome)
    return {"pass": not fails and c["pass"], "nearest": [(n, v) for v, n, _ in rows[:5]], "fails": fails, "t0c": c,
            "min_d0": rows[0][0] if rows else 1.0, "margin": round(min((v - th for v, _, th in rows), default=1.0), 3)}


def spread(genomes: list) -> dict:
    """T3: pairwise d0 of looks generated together (must all be >= 0.50)."""
    m = [[d0(a, b) if i != j else 0.0 for j, b in enumerate(genomes)] for i, a in enumerate(genomes)]
    off = [m[i][j] for i in range(len(m)) for j in range(len(m)) if i < j]
    return {"matrix": m, "min": min(off) if off else 1.0, "pass": all(v >= 0.50 for v in off)}


# ═════════════════════════════════════════ atlas surfaces (for the proxy sheets) ════════════════════════════════════
# references: base / ink / accent(s) re-sampled in the harvest (bibles/autostyle_v3_work/harvest.md) + the nearest
# faces of our pool to the type classes the notes name. Technique only: hexes and classes, no reference pixels.
REF_SURFACE = {
    "t1_attention_a": ("#130B10", "#EDEDED", "#CC510F", "#A49404", "Inter Display", "Gelasio"),
    "t2_attention_b": ("#0D111E", "#FEFEFE", "#9F515E", "#A49404", "Inter Display", "Playfair Display"),
    "t3_4nes_intro": ("#DBE6E9", "#0A0B10", "#2E7D4F", "", "Montserrat", "Archivo"),
    "t4_bradyfilms": ("#DEDEE0", "#3C3E42", "#E1141E", "", "Montserrat", "Inter"),
    "t5_marvixmotion": ("#A8B6C3", "#01194F", "#E1931B", "#53B2D2", "Bebas Neue", "Inter"),
    "t6_skyvirtue": ("#180D1B", "#FFFFFF", "#A2113A", "", "Oswald", "Montserrat"),
    "t7_thednyx": ("#E5E4E9", "#1A1A15", "#4465F4", "", "Inter Display", "Inter"),
    "t8_b3neditsz": ("#121212", "#FFFFFF", "#D9D2C0", "", "Inter Display", "Inter"),
    "y01_doc_editing": ("#10100C", "#E7E1E1", "#F87641", "#55A6FE", "Archivo", "Gelasio"),
    "y02_2d_style": ("#0D0A42", "#F2F2F2", "#FF1506", "#B0D505", "Kode Mono", "Montserrat"),
    "y03_fern": ("#0D1215", "#D5ECD4", "#DEDA2A", "", "Montserrat", "Inter"),
    "y04_branded": ("#181D22", "#EBEBEB", "#E04626", "#0690CE", "Barlow Condensed", "Montserrat"),
    "y05_intro_30fps": ("#050505", "#DFDEDF", "#C8181A", "#D6DB0D", "Inter Display", "Gelasio"),
    "y06_matchcuts_3d": ("#D8DAD7", "#1C1C1C", "#8B2E1E", "", "Oswald", "Anton"),
    "y07_storytelling": ("#0C1017", "#F9F7FE", "#F7BC0D", "#EE0000", "Courier Prime", "Alfa Slab One"),
    "y08_best_intros": ("#0B0B0B", "#F2F2F2", "#FDDE00", "#00D5FF", "VT323", "Inter"),
    "y09_3d_footage": ("#0B0F0E", "#F2F2F2", "#16E6C8", "#E80005", "Montserrat", "Poppins"),
    "y10_inspo": ("#030609", "#F7F7F7", "#990011", "#58FFED", "Oswald", "Cinzel"),
    "y11_inspo": ("#EADDB7", "#151008", "#FFC407", "", "Barlow Condensed", "Courier Prime"),
    "y12_insane": ("#083D51", "#FBE7B5", "#E2C1AE", "#0B5584", "Montserrat", "Bebas Neue"),
    "y13_insane": ("#EFEDEE", "#21355C", "#C1000C", "#FBD885", "Montserrat", "Courier Prime"),
    "y14_channel_views": ("#070707", "#EFEFEF", "#C9C9C9", "", "Archivo", "Inter"),
    "y15_smooth_insane": ("#1B3C3E", "#E6FEFE", "#FD926D", "", "Barlow Condensed", "Space Mono"),
}
PRESET_BASE = {"almanac": "#282828", "strata": "#1A373F", "horizon": "#0B1220", "hacker": "#000000", "history": "#2A2118",
               "quest": "#3E6FB0", "terra": "#3C79B8", "meridian": "#05080C", "surge": "#0A0C0C", "kinetic": "#1F2A24",
               "atlas": "#F3E3C3", "hustle": "#1E3A8A", "tape": "#17181C", "workshop": "#EFE4CE", "folio": "#E5DEC4",
               "dossier": "#141210", "deep": "#0B1C22", "legend": "#1B1712", "pulse": "#0D0D0D", "stories": "#F0E6D2"}


def _family(css: str) -> str:
    import re
    import styleframe as sf
    pool = sf._scan()
    for f in str(css or "").split(","):
        f = f.strip().strip("'\"")
        g = re.sub(r"\s+", " ", re.sub(sf._WEIGHT_WORDS, "", f)).strip()
        for c in (f, g):
            if c in pool:
                return c
    return ""


def _surface(base, ink, acc, acc2, disp, cap, mono="Space Mono", quote="Gelasio") -> dict:
    return {"base": base, "ink": ink, "accent": acc, "accent2": acc2 or None,
            "fonts": {"display": disp or "Inter Display", "label": disp or "Inter Display", "caption": cap or "Inter",
                      "mono": mono, "quote": quote}}


def atlas_surface(name: str) -> dict:
    kind, _, key = name.partition(":")
    if kind == "ref":
        b, i, a, a2, d, c = REF_SURFACE.get(key, ("#141414", "#F0F0F0", "#E0483B", "", "Inter Display", "Inter"))
        return _surface(b, i, a, a2, d, c if c not in ("Bebas Neue", "Anton", "Alfa Slab One", "Archivo") else "Inter")
    if kind == "world":
        try:
            from lookreg import worlds as Wd, pairings as Pp
            v = Wd.REGISTRY["worlds"][key]
            pal = (v.get("params") or {}).get("palette") or {}
            pid = ((v.get("params") or {}).get("pairing") or [""])[0]
            f = Pp.fonts_of(pid, "en") if pid else {}
            light = v.get("ground") in ("paper_desk", "newsprint", "light_table")
            base = pal.get("paper") if light and pal.get("paper") else pal.get("bg", "#141414")
            return _surface(base, pal.get("ink", "#F0F0F0") if not light else "#1A1814", pal.get("accent", "#E0483B"),
                            pal.get("accent2"), _family(f.get("display") or f.get("head")), _family(f.get("caption")),
                            _family(f.get("mono")) or "Space Mono", _family(f.get("serif")) or "Gelasio")
        except Exception:                                    # noqa: BLE001
            return _surface("#141414", "#F0F0F0", "#E0483B", "", "Inter Display", "Inter")
    key = key or kind
    try:
        st = json.loads((HERE / "styles" / f"{key}.json").read_text(encoding="utf-8")).get("look") or {}
    except (OSError, ValueError):
        st = {}
    acc = st.get("accent") or ["#E0483B"]
    acc = acc if isinstance(acc, list) else [acc]
    cap = st.get("captions") if isinstance(st.get("captions"), dict) else {}
    base = PRESET_BASE.get(key, "#121212")
    from styleframe import lum, rgb
    light = lum(rgb(base)) > 0.35
    return _surface(base, "#1A1814" if light else "#F2EEE6", acc[0], acc[2] if len(acc) > 2 else None,
                    _family(st.get("title_font")), _family(cap.get("font")) or "Inter")


# ═════════════════════════════════════════ T1 — perceptual features of a style sheet ════════════════════════════════
def srgb_to_lab(a: np.ndarray) -> np.ndarray:
    """(..., 3) uint8/float sRGB -> CIELAB (D65)."""
    c = np.asarray(a, np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    M = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    xyz = np.einsum("...j,ij->...i", c, M) / np.array([0.95047, 1.0, 1.08883])   # einsum: Accelerate's matmul warns spuriously
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def ciede2000(l1: np.ndarray, l2: np.ndarray) -> np.ndarray:
    """Pairwise CIEDE2000 between Lab arrays (n,3) and (m,3) -> (n,m)."""
    L1, a1, b1 = [x[:, None] for x in l1.T]
    L2, a2, b2 = [x[None, :] for x in l2.T]
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cb = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p, h2p = np.degrees(np.arctan2(b1, a1p)) % 360, np.degrees(np.arctan2(b2, a2p)) % 360
    dLp, dCp = L2 - L1, C2p - C1p
    dh = h2p - h1p
    dh = np.where(C1p * C2p == 0, 0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lbp, Cbp = (L1 + L2) / 2, (C1p + C2p) / 2
    hs = h1p + h2p
    hbp = np.where(C1p * C2p == 0, hs, np.where(np.abs(h1p - h2p) <= 180, hs / 2, np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2)))
    T = (1 - 0.17 * np.cos(np.radians(hbp - 30)) + 0.24 * np.cos(np.radians(2 * hbp)) + 0.32 * np.cos(np.radians(3 * hbp + 6))
         - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    dth = 30 * np.exp(-(((hbp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25 ** 7))
    Sl = 1 + 0.015 * (Lbp - 50) ** 2 / np.sqrt(20 + (Lbp - 50) ** 2)
    Sc, Sh = 1 + 0.045 * Cbp, 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dth)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


def emd(c1, w1, c2, w2) -> float:
    """Earth Mover's Distance between two weighted Lab palettes, CIEDE2000 ground distance (a small LP)."""
    from scipy.optimize import linprog
    c1, c2 = np.asarray(c1, float), np.asarray(c2, float)
    w1 = np.asarray(w1, float) / np.sum(w1)
    w2 = np.asarray(w2, float) / np.sum(w2)
    D = ciede2000(c1, c2)
    n, m = D.shape
    A, b = [], []
    for i in range(n):
        row = np.zeros(n * m)
        row[i * m:(i + 1) * m] = 1
        A.append(row)
        b.append(w1[i])
    for j in range(m):
        row = np.zeros(n * m)
        row[j::m] = 1
        A.append(row)
        b.append(w2[j])
    r = linprog(D.ravel(), A_eq=np.array(A[:-1]), b_eq=np.array(b[:-1]), bounds=(0, None), method="highs")
    return float(r.fun) if r.success else float(np.min(D))


GRID = (16, 9)


def _occupancy(boxes: list, size=(960, 540)) -> np.ndarray:
    g = np.zeros((GRID[1], GRID[0]), bool)
    for b in boxes or []:
        x0, y0, x1, y1 = b["box"] if isinstance(b, dict) else b
        c0, c1 = int(max(0, x0) / size[0] * GRID[0]), int(min(size[0] - 1, x1) / size[0] * GRID[0])
        r0, r1 = int(max(0, y0) / size[1] * GRID[1]), int(min(size[1] - 1, y1) / size[1] * GRID[1])
        g[r0:r1 + 1, c0:c1 + 1] = True
    return g


def estimate_boxes(im) -> list:
    """Text-like boxes on a frame without exported boxes (real frames): morphological gradient + horizontal closing."""
    import cv2
    g = cv2.cvtColor(np.asarray(im.convert("RGB").resize((960, 540))), cv2.COLOR_RGB2GRAY)
    grad = cv2.morphologyEx(g, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    _, bw = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    bw = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (17, 3)))
    n, _, st, _ = cv2.connectedComponentsWithStats(bw)
    out = []
    for x, y, w, h, a in st[1:]:
        if 10 <= h <= 120 and w >= 2.2 * h and a >= 0.35 * w * h and w < 900:
            out.append([int(x), int(y), int(x + w), int(y + h)])
    return out


def type_vector(surface: dict) -> list:
    """One-hot font classes of every role + case + tracking + weight buckets (exact, from the surface)."""
    f = (surface or {}).get("fonts") or {}
    classes = sorted(set(gr.FONT_CLASS.values()))
    v = []
    for role in ("display", "label", "caption", "mono", "quote"):
        c = gr.FONT_CLASS.get(f.get(role, ""), "")
        v += [1 if c == k else 0 for k in classes]
    case = (surface or {}).get("case", "upper")
    tr = float((surface or {}).get("tracking", 0.04) or 0)
    wt = int((surface or {}).get("display_weight", 800) or 800)
    v += [1 if case == "upper" else 0, 1 if case == "title" else 0]
    v += [1 if tr < 0.02 else 0, 1 if 0.02 <= tr < 0.1 else 0, 1 if 0.1 <= tr < 0.3 else 0, 1 if tr >= 0.3 else 0]
    v += [1 if wt <= 500 else 0, 1 if 500 < wt <= 700 else 0, 1 if wt > 700 else 0]
    return v


def features(frames: list, boxes: dict = None, surface: dict = None, estimate: bool = False) -> dict:
    """T1 feature record of one sheet. frames = 8 PIL images (or paths); boxes = styleframe boxes per slot."""
    import cv2
    from PIL import Image
    ims = [Image.open(f).convert("RGB") if isinstance(f, (str, Path)) else f.convert("RGB") for f in frames]
    small = [np.asarray(im.resize((160, 90), Image.BILINEAR)) for im in ims]
    lab = srgb_to_lab(np.concatenate([s.reshape(-1, 3) for s in small]).astype(np.float64))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    cv2.setRNGSeed(7)
    _, lbl, cen = cv2.kmeans(lab.astype(np.float32), 8, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    wts = np.bincount(lbl.ravel(), minlength=8).astype(float)
    L = lab[:, 0].reshape(len(small), -1)
    hsv = [cv2.cvtColor(s, cv2.COLOR_RGB2HSV) for s in small]
    lum = []
    for s in small:
        g = srgb_to_lab(s.astype(np.float64))[..., 0]
        corners = np.mean([g[:18, :32].mean(), g[:18, -32:].mean(), g[-18:, :32].mean(), g[-18:, -32:].mean()])
        lum.append(corners / max(1.0, g[30:60, 55:105].mean()))
    lstruct = [float(L.mean()), float((L < 20).mean()), float(np.percentile(np.concatenate(small).mean(axis=-1), 99)),
               float(np.mean(lum)), float(np.mean([h[..., 1].mean() / 255 for h in hsv])),
               float(np.mean(np.abs(np.diff(L.mean(axis=1)))))]
    hp, peak, ori = [], [], np.zeros(18)
    for im in ims:
        g = np.asarray(im.convert("L").resize((480, 270)), np.float32)
        h = g - cv2.GaussianBlur(g, (0, 0), 3)
        hp.append(float(h.std()))
        F = np.abs(np.fft.fftshift(np.fft.fft2(h)))
        yy, xx = np.mgrid[-135:135, -240:240]
        r = np.hypot(xx / 240, yy / 135)
        band = (r > 0.12) & (r < 0.95)
        peak.append(float(F[band].max() / (np.median(F[band]) + 1e-6)))
        gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
        mag, ang = np.hypot(gx, gy), (np.degrees(np.arctan2(gy, gx)) % 180)
        ori += np.histogram(ang, bins=18, range=(0, 180), weights=mag)[0]
    occ = []
    for k, im in enumerate(ims):
        bx = (boxes or {}).get(f"S{k + 1}", {}).get("boxes") if boxes else None
        occ.append(_occupancy(bx if bx is not None and not estimate else estimate_boxes(im)).astype(int).tolist())
    return {"pal": cen.tolist(), "pal_w": wts.tolist(), "lum": lstruct, "hp": float(np.mean(hp)), "peak": float(np.mean(peak)),
            "ori": (ori / max(1e-9, ori.sum())).tolist(), "occ": occ, "type": type_vector(surface) if surface else None}


T1_W = {"palette": 0.25, "lum": 0.15, "layout": 0.20, "texture": 0.15, "type": 0.25}
_STATS: dict = {}


def _lum_stats(recs: list) -> tuple:
    a = np.array([r["lum"] for r in recs], float)
    return a.mean(axis=0), a.std(axis=0) + 1e-6


def d1(a: dict, b: dict, stats: tuple = None, parts: tuple = None, detail: bool = False):
    """Perceptual sheet distance in [0,1] (weights T1_W; a part missing on either side is left out and re-normalised)."""
    out = {}
    out["palette"] = min(1.0, emd(a["pal"], a["pal_w"], b["pal"], b["pal_w"]) / 40.0)
    mu, sd = stats or _STATS.get("lum") or (np.zeros(6), np.ones(6))
    za, zb = (np.array(a["lum"]) - mu) / sd, (np.array(b["lum"]) - mu) / sd
    out["lum"] = min(1.0, float(np.linalg.norm(za - zb)) / math.sqrt(6) / 2)
    ious = []
    for ga, gb in zip(a["occ"], b["occ"]):
        ga, gb = np.array(ga, bool), np.array(gb, bool)
        u = (ga | gb).sum()
        ious.append(1.0 if u == 0 else (ga & gb).sum() / u)
    out["layout"] = 1.0 - float(np.mean(ious))
    hp_sd = (_STATS.get("hp_sd") or 3.0)
    pk_sd = (_STATS.get("peak_sd") or 20.0)
    out["texture"] = float(np.mean([min(1.0, abs(a["hp"] - b["hp"]) / (2 * hp_sd)), min(1.0, abs(a["peak"] - b["peak"]) / (2 * pk_sd)),
                                    0.5 * np.abs(np.array(a["ori"]) - np.array(b["ori"])).sum()]))
    if a.get("type") and b.get("type"):
        ta, tb = np.array(a["type"]), np.array(b["type"])
        out["type"] = float((ta != tb).sum()) / max(1, int(((ta + tb) > 0).sum()))
    use = [k for k in (parts or T1_W) if k in out]
    v = sum(T1_W[k] * out[k] for k in use) / sum(T1_W[k] for k in use)
    return (round(v, 3), {k: round(out[k], 3) for k in use}) if detail else round(v, 3)


def calibrate(recs: dict, parts: tuple = None) -> dict:
    """Atlas self-distances: each entry's nearest neighbour; q25 of those = the T1 pass line (§9.4)."""
    vals = list(recs.values())
    _STATS["lum"] = _lum_stats(vals)
    _STATS["hp_sd"] = float(np.std([r["hp"] for r in vals]) + 1e-6)
    _STATS["peak_sd"] = float(np.std([r["peak"] for r in vals]) + 1e-6)
    names = list(recs)
    nn = {}
    for i, n in enumerate(names):
        best = (9.0, "")
        for j, m in enumerate(names):
            if i != j:
                v = d1(recs[n], recs[m], parts=parts)
                if v < best[0]:
                    best = (v, m)
        nn[n] = best
    ds = sorted(v for v, _ in nn.values())
    return {"q25": float(np.percentile(ds, 25)), "median": float(np.median(ds)), "nn": nn,
            "lum_mu": _STATS["lum"][0].tolist(), "lum_sd": _STATS["lum"][1].tolist(), "hp_sd": _STATS["hp_sd"],
            "peak_sd": _STATS["peak_sd"]}


def t1(rec: dict, atlas_recs: dict, cal: dict, parts: tuple = None, k: int = 5) -> dict:
    _STATS["lum"] = (np.array(cal["lum_mu"]), np.array(cal["lum_sd"]))
    _STATS["hp_sd"], _STATS["peak_sd"] = cal["hp_sd"], cal["peak_sd"]
    rows = sorted((d1(rec, r, parts=parts), n) for n, r in atlas_recs.items())
    near = rows[0]
    _, det = d1(rec, atlas_recs[near[1]], parts=parts, detail=True)
    return {"pass": near[0] >= cal["q25"], "nearest": [(n, v) for v, n in rows[:k]], "far": rows[-1][1],
            "q25": round(cal["q25"], 3), "min_d1": near[0], "detail_nearest": det}


# ═════════════════════════════════════════ the atlas (built once per release) ═══════════════════════════════════════
def build_atlas(out: Path = ATLAS_DIR, work: Path = None, log=print) -> dict:
    """Proxy sheet + T1 features of every atlas entry -> lookreg/atlas/{atlas.json, features.json, sheets/*.jpg}.
    Only fingerprints, numbers and code-drawn proxy sheets land in the product (no reference pixels)."""
    import shutil
    import tempfile
    import styleframe as sf
    from PIL import Image
    out = Path(out)
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    tmp = Path(work or tempfile.mkdtemp(prefix="atlas_"))
    recs, fps = {}, gr.atlas_fps()
    for n, fp in fps.items():
        surf = atlas_surface(n)
        d = tmp / n.replace(":", "_")
        r = sf.render({"name": n, "genome": fp, "surface": surf}, d, n)
        recs[n] = features(r["frames"], r["boxes"], surf)
        Image.open(r["sheet"]).resize((960, 288)).save(out / "sheets" / f"{n.replace(':', '_')}.jpg", quality=80)
        if not work:
            shutil.rmtree(d, ignore_errors=True)
    cal = calibrate(recs)
    (out / "features.json").write_text(json.dumps(recs), encoding="utf-8")
    (out / "atlas.json").write_text(json.dumps({
        "version": gr.VERSION, "entries": {n: {"kind": kind_of(n), "fp": {o: {"p": v["p"], "s": v["s"]} for o, v in fp.items()},
                                              "surface": atlas_surface(n)} for n, fp in fps.items()},
        "calibration": {k: v for k, v in cal.items() if k != "nn"}, "nn": {k: list(v) for k, v in cal["nn"].items()}},
        ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"atlas: {len(recs)} entries, T1 q25 = {cal['q25']:.3f}, median nn = {cal['median']:.3f}")
    return {"recs": recs, "cal": cal}


def load_atlas(path: Path = ATLAS_DIR) -> tuple:
    a = json.loads((Path(path) / "atlas.json").read_text(encoding="utf-8"))
    f = json.loads((Path(path) / "features.json").read_text(encoding="utf-8"))
    return a, f


# ═════════════════════════════════════════ T2 — the blind vision judge ══════════════════════════════════════════════
JUDGE_Q = ("Each strip is the 8-frame style sheet of one YouTube documentary channel (same test words, same test "
           "footage, so only the STYLE differs). Is X the same channel/style as any of A-F? Answer on the first line "
           "with ONE letter or NONE. Then list the 3 most visible differences between X and the strip closest to it.")


def judge_grid(cand_sheet: str, others: list, out: Path, seed: int) -> tuple:
    """X on top, A-F (shuffled, names hidden) below. Returns (path, {letter: atlas name})."""
    from PIL import Image, ImageDraw
    import styleframe as sf
    rs = random.Random(seed)
    order = list(others)
    rs.shuffle(order)
    tiles = [("X", cand_sheet)] + [(chr(65 + i), p) for i, (_, p) in enumerate(order)]
    g = Image.new("RGB", (1920, 40 + 4 * 300), (12, 12, 12))
    d = ImageDraw.Draw(g)
    for k, (lab, p) in enumerate(tiles):
        im = Image.open(p).convert("RGB")
        im = im.crop((0, int(im.size[1] * 36 / 576), im.size[0], im.size[1])).resize((940, 255))   # header (names) cut off
        x, y = (490, 40) if k == 0 else (10 + ((k - 1) % 2) * 960, 40 + (1 + (k - 1) // 2) * 300)
        g.paste(im, (x, y))
        d.text((x, y - 34), lab, font=sf.font("Inter", 28, 800), fill=(255, 220, 80))
    g.save(out, quality=85)
    return str(out), {chr(65 + i): n for i, (n, _) in enumerate(order)}


def judge(engine, cand_sheet: str, near: list, far: str, sheet_of, out_dir: Path, runs: int = 2) -> dict:
    """T2: two shuffled grids to Claude vision. PASS = NONE twice; a named letter -> the organs to re-sample."""
    others = [(n, sheet_of(n)) for n in near[:5]] + [(far, sheet_of(far))]
    res = []
    for r in range(runs):
        path, key = judge_grid(cand_sheet, others, Path(out_dir) / f"judge_{r}.jpg", seed=1000 + r)
        try:
            ans = engine.claude_vision(JUDGE_Q, [path], max_tokens=600)
        except Exception as e:                               # noqa: BLE001 - a judge outage never blocks a look
            ans = f"ERROR {e}"
        import re
        first = re.sub(r"[*_`#>]", " ", (ans or "").strip().split("\n")[0]).upper()
        m = re.search(r"\b(NONE|[A-F])\b", first) or re.search(r"\b(NONE)\b", (ans or "")[:300].upper())
        letter = m.group(1) if m else "?"
        res.append({"grid": path, "answer": letter, "same_as": key.get(letter, ""), "why": (ans or "")[:600]})
    return {"pass": all(r["answer"] == "NONE" for r in res), "runs": res}


# ═════════════════════════════════════════ G11 — the diversity audit (offline, CI) ══════════════════════════════════
_SUBJ = ("the Spy", "the Liner", "the Bank", "the Cartel", "the Dynasty", "the Startup", "the Bunker", "the Island", "the Heist",
         "the Election", "the Volcano", "the Satellite", "the Pharaoh", "the Oil Field", "the Submarine", "the Chip Maker",
         "the Opera House", "the Prison", "the Treaty", "the Glacier", "the Mafia Boss", "the Railway", "the Casino", "the Air Base")
_FRAME = ("How {s} Changed Everything", "The Rise and Fall of {s}", "Why Nobody Talks About {s}", "What Happened To {s}?",
          "The Secret History of {s}", "How {s} Made a Billion", "The Day {s} Disappeared", "Inside {s}")


def audit(n: int = 200, log=print) -> dict:
    """G11: n random titles through the offline pipeline (concept -> sample -> top card + surface). Pass when no gene
    holds > 25 % of its organ, every organ uses >= 4 genes and no font pair holds > 10 %."""
    import autostyle3 as a3
    rs = random.Random(11)
    titles = [rs.choice(_FRAME).format(s=rs.choice(_SUBJ)) + ("" if k < len(_SUBJ) * len(_FRAME) else f" ({k})") for k in range(n)]
    per = {o: {} for o in gr.ORDER}
    pairs = {}
    fails = 0
    for k, t in enumerate(titles):
        c = a3.offline_concepts(t)[k % 3]
        ctx = a3.ctx_of(c, t)
        r = a3.sample(c, ctx, n=120, keep=8, seed=k)
        if not r["cards"]:
            fails += 1
            continue
        g = a3.choose(None, t, c, r["cards"], ctx)["genome"]
        for o in gr.ORDER:
            per[o][gr.prim(g, o)] = per[o].get(gr.prim(g, o), 0) + 1
        f = a3.fonts(c, g, random.Random(k))["fonts"]
        pr = (f["display"], f["caption"])
        pairs[pr] = pairs.get(pr, 0) + 1
    tot = max(1, n - fails)
    rows = {o: {"genes_used": len(v), "top": max(v.items(), key=lambda x: x[1]) if v else None,
                "top_share": round(max(v.values()) / tot, 3) if v else 0,
                "limit": 0.25 if len(gr.GENES[o]) >= 6 else round(1 / len(gr.GENES[o]) + 0.3, 2)} for o, v in per.items()}
    # organs with < 6 genes (type 4, frame 3: R1 full 16:9 is "most refs") get 1/n + 0.30 instead of 25 %
    bad = [o for o, r in rows.items() if r["top_share"] > r["limit"] or r["genes_used"] < min(4, len(gr.GENES[o]))]
    top_pair = max(pairs.items(), key=lambda x: x[1]) if pairs else (None, 0)
    res = {"titles": n, "no_card": fails, "organs": rows, "fail_organs": bad, "top_font_pair": [top_pair[0], round(top_pair[1] / tot, 3)],
           "pass": not bad and top_pair[1] / tot <= 0.10}
    log(json.dumps({k: v for k, v in res.items() if k != "organs"}, ensure_ascii=False))
    return res


def _cli(argv: list) -> int:
    if argv[:1] == ["atlas"]:
        build_atlas()
        return 0
    if argv[:1] == ["audit"]:
        r = audit(int(argv[1]) if len(argv) > 1 else 200)
        for o, v in r["organs"].items():
            print(f"  {o:<10} genes {v['genes_used']:>2}  top {v['top']}  share {v['top_share']}")
        return 0 if r["pass"] else 1
    if argv[:1] == ["near"] and len(argv) > 1:
        lk = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        lk = lk.get("auto", lk)
        print(json.dumps(t0(lk["genome"]), ensure_ascii=False, indent=1, default=str))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
