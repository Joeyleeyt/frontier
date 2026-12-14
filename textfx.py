"""textfx — autostyle v2 text over MOVING footage (libass): label devices, placements, glow families, type system.

Everything here is drawn by libass in the SAME ffmpeg pass that burns the captions (_final_mux), so it costs no extra
render and never touches Chromium. Stdlib only at import time (PIL is used for measuring when it is there, as in
make_video). Imported inside renders on the Mac, on Windows and on the Linux farm pods.

How make_video.py calls it (hooks by Phase 0, build/phase0/HOOKS.md). make_video consults textfx ONLY when the style's
look has a truthy "textfx" or "fx" key; any exception here falls back to today's labels (logged once):

  owns_labels(style) -> bool
      True when the look carries a look.textfx dict: textfx draws the director's labels (overlays.json).
  labels(mv, job, mute, style, items) -> (style_lines, event_lines)
      `items` = overlays.json AFTER the label check; `mute` = scene windows. Merges cinema.ass_extra (year cards,
      tracked names, interview quotes; the indices it handles are skipped and its windows are kept free), keeps the
      mute windows, applies the density rules (<= 4 labels a minute, <= 1 phrase per 3 minutes, never two labels at
      once, never a phrase that only retypes the narration) and writes job/textfx_plan.json (what was drawn, when).
  ass(job, mute, style) -> [lines]
      extra events: freeze-frame callouts a footage device asked for in job/fx_plan.json ({"callout": {...}}), in
      the video's language, never on top of a label labels() drew in the same mux.
  marks(job, style) -> [(t, sound, dB)]
      pure: the SFX the text devices want (typing on the devices' real clock, flaps, the redaction lift...), from
      textfx_plan.json while it matches overlays.json (md5 "src"), else a fallback plan (label_check.json verdicts
      honoured, no vision call).
  caption_keys(mode, pos, size, frame="full") -> dict
      the look.captions keys of a caption system + position; the mode is validated against the modes
      make_video._build_burn_ass really has (engine_caption_modes(), read from its source; an unknown mode would
      render as comic, so it never leaves this function). Line captions without a size keep make_video's 73 px.
      Robin 10-04: every position resolves to the bottom band of the frame (in_bar kept for one-line modes).
  lock_look(look) -> [notes]   /   caption_lock(captions, frame) -> (captions, notes)
      an AUTO look's captions forced into the bottom band of its fx frame, whatever a genome or a genkit asked
      (autostyle.build / genkit / register call it); center_subtitles dropped. caption_in_band / caption_geom check it.
  caption_mutes(job, style) -> [(a, b)]
      windows where a HERO text device holds the frame (full-bleed figures, stacks): captions should mute there.
      Needs one integration line (cinema.post_segments / make_video._frame_mutes) — see build/text/LOG.md.

look.textfx (written by lookreg/text.adapt):
  {"v": 1 (schema version, info only), "hero": device, "label": device, "placement": PLACEMENTS id,
   "glow": {"family", "strength"}, "case": upper|title|sentence, "pairing": id, "fonts": {slot: family},
   "palette": {ink, accent, accent2, glow}, "frame": fx frame id, "density": {"per_min", "phrase_every_s"},
   "signature": [{"device": "text:<id>", "max", "min_gap_s"}], "tragedy": bool, "phosphor": "#hex"}
  Caption keys live in look.captions only (caption_band reads them there). RETIRED ids (stamp, ticker — taken out
  after the 10-03 review; chyron, terminal, highlighter — Robin 10-21: a label's text never in a filled box) map to
  another device; NOT_TRAGEDY devices never draw for a tragedy look. No placement puts a label in a bottom corner
  (Robin 10-21): Place moves it to the bottom centre.

CLI (dev only):  python3 textfx.py demo [out_dir]   burns the contact sheets of every device / placement / glow.
"""
import hashlib
import json
import math
import random
import re
import struct
import sys
from pathlib import Path

VERSION = "1.1-text"
HERE = Path(__file__).resolve().parent
FONT_DIR = HERE / "assets" / "fonts"
W, H = 1920, 1080

DEVICES = ("editorial_line", "condensed_label", "typewriter", "terminal", "highlighter", "giant_number", "neon_line",
           "kinetic_stack", "chyron", "dateline", "tracking_title", "focus_pull", "redaction", "split_flap",
           "marker_underline", "bracket_callout")
# frozen ids taken out (lookreg.text.RETIRED): a look that still names one gets this device. 10-03 review: stamp,
# ticker. Robin 10-21 ("vlevo dole dáváš takový ten text do toho rectangle, to nesmíš dělat"): a label's text never
# sits in a filled box — the broadcast bar (chyron), the screen panel (terminal), the marker block (highlighter)
RETIRED = {"stamp": "typewriter", "ticker": "giant_number", "chyron": "condensed_label", "terminal": "typewriter",
           "highlighter": "marker_underline"}
# devices a tragedy never gets (lookreg.text: tragedy_ok False or "tragedy" in avoid)
NOT_TRAGEDY = ("terminal", "highlighter", "neon_line", "kinetic_stack", "redaction", "split_flap", "marker_underline")
PLACEMENT_IDS = ("lower_left", "centre_small", "dateline_credit", "right_panel", "full_bleed", "vertical_side",
                 "letterbox_bar", "hud_corners", "top_centre")
GLOWS = ("none", "soft", "bloom", "neon", "halo", "rim", "halation")
CAPTION_MODES = ("line", "cluster", "typewriter", "shout", "pop", "comic", "pill", "stack", "off")
KIT_MODES = ("cluster", "typewriter", "shout", "pop", "comic", "pill", "stack")   # make_video._build_burn_ass list
KINDS = ("name", "place", "date", "number", "phrase")

# which overlay kinds each device can set, and the rate a hero-ish device may come back at (seconds)
FITS = {
    "editorial_line": KINDS, "condensed_label": ("name", "place", "date", "phrase"),
    "typewriter": KINDS, "terminal": KINDS, "highlighter": ("phrase", "number", "name"),
    "giant_number": ("number",), "neon_line": ("phrase", "place", "name", "number"),
    "kinetic_stack": ("phrase",), "chyron": ("name", "place", "date"), "dateline": ("place", "date", "name"),
    "tracking_title": ("phrase", "place", "name"), "focus_pull": KINDS, "redaction": ("name", "phrase", "number"),
    "split_flap": ("place", "date", "number"), "marker_underline": ("phrase", "name", "number"),
    "bracket_callout": ("name", "number", "place"),
}
MIN_GAP = {"giant_number": 40.0, "kinetic_stack": 60.0, "neon_line": 45.0, "tracking_title": 50.0,
           "split_flap": 30.0, "redaction": 45.0, "highlighter": 30.0, "marker_underline": 30.0, "terminal": 20.0}
MAX_CHARS = {"split_flap": 18, "tracking_title": 30, "highlighter": 42, "neon_line": 34, "kinetic_stack": 46,
             "giant_number": 18, "chyron": 44, "dateline": 44, "marker_underline": 44, "redaction": 28}
HERO_KINDS = ("number", "phrase")
SOUND = {   # device -> [(offset_s, preferred sound names (first existing wins), dB)]
    "typewriter": "typing", "terminal": "typing", "dateline": "typing", "split_flap": "flaps",
    "highlighter": [(0.0, ("scribble", "paper"), -20.0)], "marker_underline": [(0.3, ("scribble", "paper"), -19.0)],
    "redaction": [(0.95, ("paper", "tap"), -18.0)], "giant_number": [(0.0, ("riser",), -26.0), (0.95, ("tap",), -16.0)],
    "neon_line": [(0.0, ("hum", "static"), -24.0)], "chyron": [(0.0, ("whoosh",), -24.0)],
    "condensed_label": [(0.0, ("whoosh",), -27.0)], "tracking_title": [(0.0, ("whoosh",), -25.0)],
    "kinetic_stack": [(0.0, ("whoosh",), -25.0)], "focus_pull": [], "editorial_line": [], "bracket_callout":
    [(0.0, ("click",), -22.0)],
}
_EXISTING_SOUNDS = ("whoosh", "hit", "riser", "tap", "paper", "shutter", "click", "tape", "static", "typekey",
                    "ping", "sting", "pop", "hum", "scribble")


# ── module + style lookup ───────────────────────────────────────────────────────────────────────────────────────
def _find_mv(mv=None):
    """make_video as it runs (it is __main__ when started as a script; never import a second, empty copy)."""
    if mv is not None and hasattr(mv, "STYLE_INFO"):
        return mv
    for name in ("__main__", "make_video"):
        m = sys.modules.get(name)
        if m is not None and hasattr(m, "STYLE_INFO") and hasattr(m, "_overlay_ass_labels"):
            return m
    return None


def _style_dict(style, mv=None) -> dict:
    m = _find_mv(mv)
    if m is not None:
        st = (getattr(m, "STYLE_INFO", {}) or {}).get(style)
        if isinstance(st, dict) and st:
            return st
    s = sys.modules.get("styles")
    st = (getattr(s, "STYLES", {}) or {}).get(style) if s is not None else None
    return st if isinstance(st, dict) else {}


def _lookreg(name):
    try:
        import importlib
        return importlib.import_module(f"lookreg.{name}")
    except Exception:                                       # noqa: BLE001 - registries are optional at render time
        return None


# ── colour ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _hex(h, default="#FFFFFF") -> str:
    h = str(h or "").strip()
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", h):
        return "#" + h.lstrip("#").upper()
    return default


def _rgb(h):
    h = _hex(h).lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a, b, t: float) -> str:
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    return "#%02X%02X%02X" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))


def _lum(h) -> float:
    def ch(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(h)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _sat_boost(h, amount=0.25) -> str:
    """A glow colour: same hue, more saturated and bright (tube glass)."""
    r, g, b = [c / 255.0 for c in _rgb(h)]
    mx, mn = max(r, g, b), min(r, g, b)
    if mx - mn < 1e-6:
        return _hex(h)
    k = 1.0 + amount
    avg = (r + g + b) / 3.0
    r, g, b = [min(1.0, max(0.0, avg + (c - avg) * k)) for c in (r, g, b)]
    m = max(r, g, b)
    if m > 0:
        r, g, b = r / m, g / m, b / m
    return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))


def _c(h) -> str:
    """'#RRGGBB' -> '&HBBGGRR&' (ASS colour override)."""
    r, g, b = _rgb(h)
    return f"&H{b:02X}{g:02X}{r:02X}&"


def _a(op: float) -> str:
    """opacity 0..1 -> ASS alpha '&HXX&' (00 = opaque)."""
    return f"&H{max(0, min(255, round((1.0 - max(0.0, min(1.0, op))) * 255))):02X}&"


def _ass_time(t: float) -> str:
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _esc(x) -> str:
    return str(x or "").replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def _r(x) -> str:
    """A coordinate / size for an ASS tag: integers stay integers, others keep one decimal."""
    x = float(x)
    return str(int(round(x))) if abs(x - round(x)) < 0.05 else f"{x:.1f}"


# ── fonts: which file a family is, and how wide libass sets a string ────────────────────────────────────────────
_FONT_ROWS: dict = {}
_METRICS: dict = {}
_PIL: dict = {}


def _family_rows(family: str) -> list:
    if not _FONT_ROWS:
        f = _lookreg("fonts")
        rows = (f.load().get("fonts") or []) if f is not None else []
        for r in rows:
            if (r.get("engines") or {}).get("libass"):
                _FONT_ROWS.setdefault(r.get("family"), []).append(r)
        if not _FONT_ROWS:                              # no fonts.json: match file stems
            for p in sorted(x for x in FONT_DIR.glob("*.[ot]tf") if not x.name.startswith("._")):
                _FONT_ROWS.setdefault(re.sub(r"[-_]", " ", p.stem), []).append(
                    {"file": f"assets/fonts/{p.name}", "weight": 700 if "Bold" in p.stem else 400, "italic": False,
                     "style": "Bold" if p.stem.endswith("Bold") else "Regular"})
    return _FONT_ROWS.get(family) or []


def known_family(family: str) -> bool:
    return bool(_family_rows(family))


def _bold(family: str) -> int:
    """1 when the family's face in assets/fonts is a real bold file (Oswald-Bold, Space Mono Bold...), else 0 — never
    ask libass for a synthetic bold."""
    rows = _family_rows(family)
    if not rows:
        return 0
    regular = [r for r in rows if "bold" not in str(r.get("style") or "").lower() and not r.get("italic")]
    bold = [r for r in rows if "bold" in str(r.get("style") or "").lower() and not r.get("italic")]
    if bold and family in ("Oswald", "Inter", "Space Mono", "Barlow Condensed", "Zilla Slab"):
        return 1
    return 1 if bold and not regular else 0


def _font_path(family: str, bold: int = 0):
    rows = [r for r in _family_rows(family) if not r.get("italic")] or _family_rows(family)
    if not rows:
        return None
    rows = sorted(rows, key=lambda r: abs(int(r.get("weight") or 400) - (700 if bold else 400)))
    p = HERE / str(rows[0].get("file"))
    return p if p.exists() else None


def _metrics(path: Path) -> float:
    """em px per libass size unit: libass sizes a face so usWinAscent + usWinDescent = font size (REAL_DIM)."""
    key = str(path)
    if key in _METRICS:
        return _METRICS[key]
    k = 0.8
    try:
        data = path.read_bytes()
        n = struct.unpack(">H", data[4:6])[0]
        tabs = {}
        for i in range(n):
            rec = data[12 + 16 * i: 28 + 16 * i]
            tabs[rec[:4].decode("latin-1")] = struct.unpack(">II", rec[8:16])
        upem = struct.unpack(">H", data[tabs["head"][0] + 18: tabs["head"][0] + 20])[0]
        o = tabs["OS/2"][0]
        wa, wd = struct.unpack(">HH", data[o + 74: o + 78])
        if wa + wd > 0:
            k = upem / float(wa + wd)
        else:
            oh = tabs["hhea"][0]
            asc, desc = struct.unpack(">hh", data[oh + 4: oh + 8])
            k = upem / float(max(1, asc - desc))
    except Exception:                                       # noqa: BLE001 - a fair default
        pass
    _METRICS[key] = k
    return k


def _pil(path: Path):
    key = str(path)
    if key not in _PIL:
        try:
            from PIL import ImageFont
            _PIL[key] = ImageFont.truetype(key, 200)
        except Exception:                                   # noqa: BLE001 - no PIL: estimate
            _PIL[key] = None
    return _PIL[key]


def text_width(text: str, family: str, size: float, fsp: float = 0.0, bold: int = None) -> float:
    """Pixel width libass gives `text` in `family` at ASS size `size` (PlayRes 1920x1080) with \\fsp spacing."""
    text = str(text or "")
    if not text:
        return 0.0
    b = _bold(family) if bold is None else bold
    path = _font_path(family, b)
    if path is None:
        return len(text) * size * 0.52 + fsp * len(text)
    em = size * _metrics(path)
    ft = _pil(path)
    if ft is None:
        return len(text) * em * 0.55 + fsp * len(text)
    try:
        w = ft.getlength(text) * em / 200.0
    except Exception:                                       # noqa: BLE001
        w = len(text) * em * 0.55
    return w + fsp * max(0, len(text) - 1)


# ── figures in the video's language (make_video's own functions when it is loaded) ─────────────────────────────
_FIG_TOKEN = re.compile(r"\d{1,3}(?:[ \u00a0\u2009]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*")


def _fig_text(text: str, lang: str, mv=None) -> str:
    m = _find_mv(mv)
    if m is not None and hasattr(m, "_fig_text"):
        try:
            return m._fig_text(text, lang)
        except Exception:                                   # noqa: BLE001
            pass
    return re.sub(r"(?<=\d) ?[-‐‑−] ?(?=\d)", "–", str(text or ""))


def _count_frames(text: str, lang: str, mv=None, steps: int = 16):
    """The count-up of ONE plain figure (>= 10) with smoothstep easing, ending on the text itself; None when the
    label is a range, a ratio, two figures or a figure with words before it (make_video._fig_count's rules)."""
    m = _find_mv(mv)
    if m is None or not all(hasattr(m, k) for k in ("_fig_count", "_fig_parse", "_fig_format")):
        return _count_local(text, steps)
    try:
        if m._fig_count(text, lang) is None:
            return None
        toks = list(_FIG_TOKEN.finditer(str(text)))
        tok = toks[0]
        v, dec, grouped = m._fig_parse(tok.group(0), lang)
        group = grouped or len(str(int(v))) >= 5
        pre, post = text[:tok.start()], text[tok.end():]
        out = []
        for k in range(1, steps):
            x = k / float(steps)
            e = x * x * (3 - 2 * x)
            out.append(pre + m._fig_format(v * e, dec, lang, group) + post)
        return out + [text]
    except Exception:                                       # noqa: BLE001 - fades in as written
        return None


def _count_local(text: str, steps: int = 16):
    """Count-up without make_video (demo / tests): one integer figure >= 10, grouped as written."""
    text = str(text or "")
    toks = list(_FIG_TOKEN.finditer(text))
    if len(toks) != 1 or re.search(r"[–—]| - ", text) or re.search(r"[^\W\d_]", text[:toks[0].start()]):
        return None
    tok = toks[0].group(0)
    if re.search(r"[.,]\d{1,2}$", tok):
        return None
    sep = next((c for c in tok if not c.isdigit()), "")
    try:
        v = int(re.sub(r"\D", "", tok))
    except ValueError:
        return None
    if v < 10:
        return None

    def fmt(n: int) -> str:
        s = str(n)
        if not sep:
            return s
        parts = []
        while len(s) > 3:
            parts.insert(0, s[-3:])
            s = s[:-3]
        return sep.join([s] + parts)
    pre, post = text[:toks[0].start()], text[toks[0].end():]
    out = []
    for k in range(1, steps):
        x = k / float(steps)
        out.append(pre + fmt(int(round(v * x * x * (3 - 2 * x)))) + post)
    return out + [text]


# ── config ──────────────────────────────────────────────────────────────────────────────────────────────────────
DEFAULT_FONTS ={"head": "Inter Display Black", "body": "Roboto Condensed", "cond": "Oswald", "serif": "EB Garamond",
                 "mono": "Courier Prime", "light": "Roboto Condensed", "display": "Inter Display Black",
                 "stamp": "Saira Stencil One", "caption": "Inter ExtraBold"}


def _glow_of(v, cap: float = 1.0) -> dict:
    if isinstance(v, dict):
        fam = str(v.get("family") or v.get("id") or "none")
        try:
            st = float(v.get("strength", 0.6))
        except (TypeError, ValueError):
            st = 0.6
    else:
        fam, st = str(v or "none"), 0.6
    fam = fam if fam in GLOWS else "none"
    return {"family": fam, "strength": max(0.0, min(cap, st))}


def config(style, mv=None, lang: str = None):
    """The normalised look.textfx of a style, or None when the look has none."""
    st = _style_dict(style, mv)
    look = st.get("look") or {}
    tf = look.get("textfx")
    if not isinstance(tf, dict) or not tf:
        return None
    return normalise(tf, look, lang)


def normalise(tf: dict, look: dict = None, lang: str = None) -> dict:
    look = look or {}
    hero = RETIRED.get(tf.get("hero"), tf.get("hero"))
    hero = hero if hero in DEVICES else "editorial_line"
    label = RETIRED.get(tf.get("label"), tf.get("label"))
    label = label if label in DEVICES else "condensed_label"
    if tf.get("tragedy"):                       # a hand-written look gets the same tragedy gate as lookreg.text.adapt
        hero = "editorial_line" if hero in NOT_TRAGEDY else hero
        label = "condensed_label" if label in NOT_TRAGEDY else label
    place = tf.get("placement") if tf.get("placement") in PLACEMENT_IDS else "lower_left"
    if tf.get("tragedy") and place in ("vertical_side", "hud_corners"):
        place = "lower_left"
    fonts = dict(DEFAULT_FONTS)
    pr = _lookreg("pairings")
    if pr is not None and tf.get("pairing") in getattr(pr, "PAIRINGS", {}):
        fonts.update(pr.fonts_of(tf["pairing"], lang or "en"))
    for k, v in (tf.get("fonts") or {}).items():
        if k in fonts and isinstance(v, str) and known_family(v):
            ok = True
            if lang and pr is not None:
                ok = pr.family_ok(v, lang)
            if ok:
                fonts[k] = v
    pal = tf.get("palette") or {}
    acc_look = (look.get("accent") or ["#E3B25B"])
    accent = _hex(pal.get("accent") or (acc_look[0] if acc_look else None), "#E3B25B")
    ink = _hex(pal.get("ink"), "#F4F1EA")
    if _lum(ink) < 0.55:                       # text over footage is light: a dark world ink stays on the graphics
        ink = "#F4F1EA"
    glow_hex = _hex(pal.get("glow"), _mix(accent, "#FFFFFF", 0.35))
    accent2 = _hex(pal.get("accent2") or pal.get("marker"), "#F2D23C")
    cap = 0.3 if tf.get("tragedy") else 1.0
    density = tf.get("density") or {}
    sig = []
    for s in tf.get("signature") or []:
        if isinstance(s, dict) and str(s.get("device") or "").startswith("text:"):
            dev = RETIRED.get(str(s["device"])[5:], str(s["device"])[5:])
            if dev in DEVICES:
                try:
                    sig.append({"device": dev, "max": int(s.get("max") or 2), "min": int(s.get("min") or 0),
                                "min_gap_s": float(s.get("min_gap_s") or 60.0)})
                except (TypeError, ValueError):
                    continue
    caps = look.get("captions") if isinstance(look.get("captions"), dict) else {}
    fx = look.get("fx") if isinstance(look.get("fx"), dict) else {}
    frame = str(tf.get("frame") or fx.get("frame") or "full")
    return {
        "v": 1, "hero": hero, "label": label, "placement": place,
        "glow": _glow_of(tf.get("glow"), cap), "case": tf.get("case") if tf.get("case") in ("upper", "title",
                                                                                              "sentence") else "upper",
        "fonts": fonts, "ink": ink, "accent": accent, "accent2": accent2, "glow_hex": glow_hex,
        "phosphor": _hex(tf.get("phosphor"), "#FFB347"), "stamp_ink": _hex(tf.get("stamp_ink"), "#C8202E"),
        "per_min": max(1, min(4, int(density.get("per_min") or 4))),
        "phrase_every_s": max(180.0, float(density.get("phrase_every_s") or 180.0)),
        "signature": sig, "frame": frame, "captions": dict(caps), "center_subtitles": bool(look.get("center_subtitles")),
        "owns": tf.get("labels", True) is not False, "tragedy": bool(tf.get("tragedy")),
        "shade": float(tf.get("shade", 1.0) if tf.get("shade") is not None else 1.0),
    }


def owns_labels(style) -> bool:
    """Does textfx draw this style's director labels? Yes for every look with a look.textfx dict."""
    cfg = config(style)
    return bool(cfg and cfg.get("owns"))


# ── geometry: safe area, caption band, the shot's logo corner and burned-in text ────────────────────────────────
def _safe(frame: str) -> tuple:
    common = _lookreg("common")
    sa = (getattr(common, "SAFE_AREA", {}) or {}).get(frame) if common is not None else None
    sa = sa or {"x0": 0, "y0": 0, "x1": W, "y1": H}
    x0, y0, x1, y1 = float(sa["x0"]), float(sa["y0"]), float(sa["x1"]), float(sa["y1"])
    ts = float(getattr(common, "TITLE_SAFE", 0.05) if common is not None else 0.05)
    ix, iy = (x1 - x0) * ts, (y1 - y0) * ts
    return (x0 + ix, y0 + iy, x1 - ix, y1 - iy), (x0, y0, x1, y1)


def caption_band(cfg: dict) -> dict:
    """Where the look's captions live: {"rect": (x0, y0, x1, y1) or None, "bottom": y-top of a band in the lower
    part of the frame (labels stay above it) or None, "top": y-bottom of a band in the upper part (labels stay
    below it) or None}. Rects follow make_video's caption builders (margin_v / top / y per mode)."""
    cap = cfg.get("captions") or {}
    if cap.get("off"):
        return {"bottom": None, "top": None, "rect": None}
    mode = str(cap.get("mode") or "").lower()
    if mode not in KIT_MODES:
        mode = ""
    size = float(cap.get("size") or (68 if cfg.get("center_subtitles") else (73 if not mode else 56)))
    if not mode:
        if cfg.get("center_subtitles"):
            rect = (160, 540 - size, 1760, 540 + size)
        else:
            mv_ = float(cap.get("margin_v") or 96)
            rect = (80, H - mv_ - size * 1.15, W - 80, H - mv_ + 12)
    elif mode in ("shout", "comic"):
        mv_ = float(cap.get("margin_v") or 120)
        rect = (60, H - mv_ - size * 1.2, W - 60, H - mv_ + 10)
    elif mode == "pill":
        mv_ = float(cap.get("margin_v") or 120)
        box = size * 1.28 + size * 0.52
        rect = (300, H - mv_ - box, W - 300, H - mv_)
    elif mode == "typewriter":
        top = float(cap.get("top") or 96)
        rect = (float(cap.get("left_x") or 120) - 30, top - 24, 1500, top + size * 2.6)
    elif mode == "cluster":
        top = float(cap.get("top") or 300)
        rect = (200, top - 20, 1720, top + size * 3.4)
    elif mode == "pop":
        y = float(cap.get("y") or 720)
        rect = (240, y - size * 0.8, 1680, y + size * 0.8)
    else:                                                   # stack
        y = float(cap.get("y") or 540)
        rect = (100, y - size * 1.7, 1820, y + size * 1.7)
    cy = (rect[1] + rect[3]) / 2
    return {"rect": rect, "bottom": rect[1] if cy > H * 0.55 else None, "top": rect[3] if cy < H * 0.45 else None}


_MIRROR = {1: 3, 3: 1, 4: 6, 6: 4, 7: 9, 9: 7, 2: 2, 5: 5, 8: 8}
_VFLIP = {1: 7, 2: 8, 3: 9, 7: 7, 8: 8, 9: 9, 4: 7, 5: 5, 6: 9}
_CORNER = {7: "tl", 9: "tr", 1: "bl", 3: "br"}


class Place:
    """Where one label's block goes: the look's placement for this kind, moved for the frame's picture area, the
    caption band, the logo corner the shot log saw and burned-in text in the shot. origin(w, h) -> top-left."""

    def __init__(self, pid: str, kind: str, cfg: dict, shot: dict = None, frame: str = None):
        self.pid, self.kind, self.cfg = pid, kind, cfg
        self.frame = frame or cfg.get("frame") or "full"
        (sx0, sy0, sx1, sy1), self.pic = _safe(self.frame)
        self.safe = (sx0, sy0, sx1, sy1)
        band = caption_band(cfg)
        self.band = band
        bot = sy1 - 6
        if band.get("bottom") is not None:
            bot = min(bot, band["bottom"] - 26)
        top = sy0 + 36
        if band.get("top") is not None:
            top = max(top, band["top"] + 24)
        self.bot, self.top = bot, top
        self.scale, self.rotate, self.panel, self.hud, self.dim, self.in_bar = 1.0, False, False, False, False, False
        self.rot_cw = False           # vertical_side on the right edge: reads top-to-bottom (\frz-90)
        self.block = None             # (ox, oy, w, h) of the last block origin() placed (decor beside it)
        an, x, y = 1, sx0 + 24, bot
        pid = pid if pid in PLACEMENT_IDS else "lower_left"
        scope = self.frame in ("scope_239", "scope_200")
        if pid == "letterbox_bar" and not scope:
            pid = "lower_left"
        if pid == "lower_left":
            an, x, y = (7, sx0 + 24, top) if kind in ("place", "date") else (1, sx0 + 24, bot)
        elif pid == "centre_small":
            self.scale = 0.86
            an, x, y = (8, W / 2, top) if kind in ("place", "date") else (2, W / 2, bot - 8)
        elif pid == "dateline_credit":
            if kind in ("place", "date", "phrase"):
                an, x, y = 7, sx0 + 24, top
            elif kind == "name":
                an, x, y = 3, sx1 - 24, bot
            else:
                an, x, y = 1, sx0 + 24, bot
        elif pid == "right_panel":
            self.panel = True
            self.scale = 1.0
            an, x, y = 4, max(W * 0.615, sx1 - 700), (sy0 + sy1) / 2 + 30
        elif pid == "full_bleed":
            if kind in ("number", "phrase"):
                self.scale, self.dim = (2.1 if kind == "number" else 1.45), True
                an, x, y = 5, W / 2, (sy0 + sy1) / 2 - 10
            else:
                an, x, y = 2, W / 2, bot - 8
        elif pid == "vertical_side":
            self.rotate = True
            self.scale = 0.9
            # left edge, reading bottom-to-top from just above the caption band; a logo on the left (tl / bl in
            # the shot log) moves it to the right edge, reading top-to-bottom from the top of the safe area
            if str((shot or {}).get("logo") or "") in ("tl", "bl"):
                self.rot_cw = True
                an, x, y = 1, sx1 - 10, top
            else:
                an, x, y = 1, sx0 + 10, bot
        elif pid == "letterbox_bar":
            self.in_bar, self.scale = True, 0.62
            p0, p1 = self.pic[1], self.pic[3]
            if kind in ("place", "date"):
                an, x, y = 5, W / 2, p0 / 2
            else:
                an, x, y = 5, W / 2, (p1 + H) / 2
        elif pid == "hud_corners":
            self.hud, self.scale = True, 0.9
            an, x, y = {"place": (7, sx0 + 40, top), "date": (7, sx0 + 40, top), "number": (9, sx1 - 40, top),
                        "name": (1, sx0 + 40, bot), "phrase": (8, W / 2, top)}.get(kind, (1, sx0 + 40, bot))
        elif pid == "top_centre":
            an, x, y = 8, W / 2, top
        if an in (1, 3) and not self.rotate:    # Robin 10-21: never label text in a bottom corner — bottom centre
            an, x = 2, W / 2
        # the shot under the label: a logo in this corner -> the other side; burned-in text low -> go high
        shot = shot or {}
        logo = str(shot.get("logo") or "")
        if not self.rotate and not self.in_bar and not self.panel and _CORNER.get(an) == logo and logo:
            an, x = _MIRROR[an], W - x
        if (not self.in_bar and not self.panel and not self.rotate and an in (1, 2, 3) and pid != "full_bleed"
                and (str(shot.get("text") or "") in ("lower_third", "large") or shot.get("subs"))):
            an, y = _VFLIP[an], top
            if _CORNER.get(an) == logo and logo:
                an, x = _MIRROR[an], W - x
        self.an, self.x, self.y = an, x, y
        self.halign = {1: "left", 4: "left", 7: "left", 2: "center", 5: "center", 8: "center"}.get(an, "right")
        self.maxw = (sx1 - sx0 - 48) if not self.panel else (sx1 - x - 10)

    def fit(self, w: float, size: float, floor: float = 0.5) -> float:
        """The size at which a block measured `w` wide at `size` fits the placement's width (a rotated block's
        width runs along the edge: from the caption band up to the safe top, or from the top down to it)."""
        if self.rotate:
            lim = self.bot - self.top - 10          # never into a caption band at the top or the bottom
        else:
            lim = self.maxw
        if w <= lim or w <= 0:
            return size
        return max(size * floor, size * lim / w)

    def origin(self, w: float, h: float) -> tuple:
        """Top-left of a w x h block anchored at this placement (rotated placements: of the UNROTATED block)."""
        if self.rotate:
            self.block = (self.x, self.y, w, h)
            return self.x, self.y            # rotation pivots on the block's top-left (see _rot)
        an, x, y = self.an, self.x, self.y
        ox = x if an in (1, 4, 7) else (x - w / 2 if an in (2, 5, 8) else x - w)
        oy = y if an in (7, 8, 9) else (y - h / 2 if an in (4, 5, 6) else y - h)
        if not self.in_bar:
            sx0, sy0, sx1, sy1 = self.safe
            ox = min(max(ox, sx0), max(sx0, sx1 - w))
            oy = min(max(oy, sy0), max(sy0, sy1 - h))
        self.block = (ox, oy, w, h)
        return ox, oy


# ── event helpers ───────────────────────────────────────────────────────────────────────────────────────────────
class Ctx:
    """One label being drawn: times, fonts, colours, glow, case, language; collects its events."""

    def __init__(self, cfg: dict, a: float, b: float, lang: str = "English", mv=None, seed: str = "", bg=None):
        self.cfg, self.a, self.b, self.lang, self.mv = cfg, a, b, lang, mv
        self.f = cfg["fonts"]
        self.ev = []
        self.typed = []              # [[t0 offset, seconds per letter, letters]] of every typed line (SFX clock)
        self.rot = None
        self.bg = bg                 # (w, h, bytes) grey thumbnail of the picture under the label, or None
        self.bright = None           # mean luma (0..1) under the current block, set by shade()/measure_bg()
        self.rng = random.Random(int(hashlib.md5(seed.encode("utf-8")).hexdigest()[:8], 16))
        g = cfg["glow"]
        self.glow, self.gs = g["family"], g["strength"]

    def font(self, slot: str) -> str:
        return self.f.get(slot) or DEFAULT_FONTS.get(slot) or "Roboto Condensed"

    def w(self, text, slot, size, fsp=0.0) -> float:
        fam = self.font(slot)
        return text_width(text, fam, size, fsp)

    def ft(self, slot, size, fsp=0.0) -> str:
        fam = self.font(slot)
        t = f"\\fn{fam}\\fs{_r(size)}\\b{_bold(fam)}\\i0"
        if fsp:
            t += f"\\fsp{_r(fsp)}"
        return t

    def case(self, text: str, force_upper: bool = False) -> str:
        return text.upper() if (force_upper or self.cfg.get("case") == "upper") else text

    def T(self, off: float = 0.0) -> str:
        return _ass_time(self.a + off)

    def add(self, layer: int, t0: float, t1: float, tags: str, body: str, style: str = "Tfx"):
        """t0/t1 are offsets from the label start (t1 None = to the end)."""
        a = self.a + max(0.0, t0)
        b = self.b if t1 is None else min(self.b, self.a + t1)
        if b - a < 0.02:
            return
        line = f"Dialogue: {layer},{_ass_time(a)},{_ass_time(b)},{style},,0,0,0,,{{{tags}}}{body}"
        if self.rot is not None:
            line = _rot(line, *self.rot)
        self.ev.append(line)

    def text(self, layer, t0, t1, an, x, y, slot, size, body, fsp=0.0, colour=None, extra="", glow=True,
             glow_at=None, out_ms=320, in_ms=0):
        """A text line + its glow under-layers (static, appearing at glow_at s once the entrance is over)."""
        ft = self.ft(slot, size, fsp)
        col = colour or self.cfg["ink"]
        fad = f"\\fad({in_ms},{out_ms})"
        core_glow = self.core_glow(size) if glow else f"\\bord0\\shad{_r(max(1, size * 0.03))}\\4c&H000000&\\4a{_a(0.5)}"
        self.add(layer, t0, t1, f"\\an{an}\\pos({_r(x)},{_r(y)}){ft}\\1c{_c(col)}{core_glow}{fad}{extra}", body)
        self.backing(t0 if glow_at is None else min(glow_at, t0 + 0.25), t1, an, x, y, ft, size, body, out_ms, col)
        if glow:
            self.glow_layers(t0 if glow_at is None else glow_at, t1, an, x, y, ft, size, body, out_ms)

    def measure_bg(self, x, y, w, h):
        """Mean luma (0..1, video levels undone) of the picture under a rect, from the grey thumbnail."""
        if not self.bg:
            return None
        gw, gh, data = self.bg
        x0, x1 = max(0, int(x / W * gw)), min(gw, int(math.ceil((x + w) / W * gw)))
        y0, y1 = max(0, int(y / H * gh)), min(gh, int(math.ceil((y + h) / H * gh)))
        if x1 <= x0 or y1 <= y0:
            return None
        tot = n = 0
        for yy in range(y0, y1):
            row = data[yy * gw + x0: yy * gw + x1]
            tot += sum(row)
            n += len(row)
        return max(0.0, min(1.0, (tot / float(n) - 16.0) / 219.0)) if n else None

    def bg_stats(self, x, y, w, h):
        """(mean, spread) of the picture's luma (0..1) under a rect, or None: a page / a wall is bright AND even."""
        if not self.bg:
            return None
        gw, gh, data = self.bg
        x0, x1 = max(0, int(x / W * gw)), min(gw, int(math.ceil((x + w) / W * gw)))
        y0, y1 = max(0, int(y / H * gh)), min(gh, int(math.ceil((y + h) / H * gh)))
        v = [max(0.0, min(1.0, (data[yy * gw + xx] - 16.0) / 219.0)) for yy in range(y0, y1) for xx in range(x0, x1)]
        if not v:
            return None
        m = sum(v) / len(v)
        return m, (sum((a - m) ** 2 for a in v) / len(v)) ** 0.5

    def backing(self, t0, t1, an, x, y, ft, size, body, out_ms, col):
        """On a bright picture (paper, snow, sky, a white wall) light letters get a tight soft dark halo of their
        own shape — they stay legible without a box. Dark ink (highlighter) needs none."""
        if self.bright is None or self.bright < 0.42 or _lum(col) < 0.3:
            return
        k = min(1.0, (self.bright - 0.42) / 0.35)
        self.add(4, t0, t1, f"\\an{an}\\pos({_r(x)},{_r(y)}){ft}\\1a&HFF&\\3c&H000000&\\3a{_a(0.28 + 0.34 * k)}"
                            f"\\bord{_r(max(2, size * 0.07))}\\blur{_r(max(3, size * 0.16))}\\shad0\\fad(220,{out_ms})", body)

    def core_glow(self, size: float) -> str:
        """Tags of the CORE text for this glow family (outline / shadow that belong to the letters themselves)."""
        g, s, gh = self.glow, self.gs, self.cfg["glow_hex"]
        if g == "neon":
            return f"\\1c{_c(_mix(gh, '#FFFFFF', 0.72))}\\3c{_c(_sat_boost(gh))}\\3a{_a(0.85)}\\bord{_r(max(1, size * 0.018))}\\blur{_r(max(0.8, size * 0.012))}\\shad0"
        if g == "rim":
            return f"\\3c{_c(_mix(gh, '#FFFFFF', 0.25))}\\3a{_a(0.55 + 0.4 * s)}\\bord{_r(max(1.0, size * 0.022))}\\blur0.6\\shad0"
        if g == "bloom":
            return f"\\3c{_c(_mix(gh, '#FFFFFF', 0.5))}\\3a{_a(0.5)}\\bord{_r(max(0.8, size * 0.012))}\\blur{_r(max(1, size * 0.02))}\\shad0"
        if g == "halation":
            return f"\\1c{_c(_mix(self.cfg['ink'], '#FFE7CC', 0.6))}\\bord0\\shad{_r(max(1, size * 0.025))}\\4c&H000000&\\4a{_a(0.45)}\\blur0.5"
        # none / soft / halo: crisp letters with a quiet drop shadow for busy footage
        return f"\\bord0\\shad{_r(max(1, size * 0.028))}\\4c&H000000&\\4a{_a(0.55)}\\blur0.4"

    def glow_layers(self, t0, t1, an, x, y, ft, size, body, out_ms=320, flash=False):
        """Under-layers of the glow family (fill transparent, light in the outline): static, so libass renders
        them once per label. strength scales their opacity."""
        g, s, gh = self.glow, self.gs, self.cfg["glow_hex"]
        if g in ("none", "halo") or s <= 0.01:
            return
        k = s / 0.6
        if g == "soft":
            layers = [(_c("#000000"), 0.34, size * 0.16, size * 0.32)]
        elif g == "bloom":
            col = _mix(gh, "#FFFFFF", 0.35)
            layers = [(_c(col), 0.42, size * 0.05, size * 0.12), (_c(gh), 0.24, size * 0.2, size * 0.42)]
        elif g == "neon":
            col = _sat_boost(gh)
            layers = [(_c(col), 0.62, max(2.0, size * 0.035), max(2.5, size * 0.05)),
                      (_c(col), 0.38, size * 0.11, size * 0.18), (_c(col), 0.2, size * 0.28, size * 0.5)]
        elif g == "rim":
            layers = [(_c("#000000"), 0.32, size * 0.1, size * 0.22)]
        elif g == "halation":
            layers = [(_c("#FF5A1E"), 0.42, size * 0.04, size * 0.08), (_c("#FF7A30"), 0.2, size * 0.13, size * 0.3)]
        else:
            return
        for col, op, bord, blur in layers:
            op = max(0.0, min(0.95, op * k))
            if op < 0.02:
                continue
            fl = ""
            if flash:
                fl = f"\\3a&HFF&\\t(0,90,\\3a{_a(min(0.95, op * 2.2))})\\t(90,700,\\3a{_a(op)})"
            self.add(4, t0, t1, f"\\an{an}\\pos({_r(x)},{_r(y)}){ft}\\1a&HFF&\\3c{col}\\3a{_a(op)}\\bord{_r(bord)}"
                                f"\\blur{_r(blur)}\\shad0\\fad(260,{out_ms}){fl}", body)

    def halo(self, t0, t1, cx_, cy_, w, h):
        """The halo family: a soft round light behind the block (museum spot)."""
        if self.glow != "halo" or self.gs <= 0.01:
            return
        rx, ry = w * 0.62 + 60, h * 0.95 + 50
        op = min(0.55, 0.32 * self.gs / 0.6)
        col = _mix(self.cfg["glow_hex"], "#FFFFFF", 0.25)
        self.add(2, t0, t1, f"\\an7\\pos({_r(cx_ - rx)},{_r(cy_ - ry)})\\p1\\1c{_c(col)}\\1a{_a(op)}\\bord0\\shad0"
                            f"\\blur{_r(max(40, min(rx, ry) * 0.7))}\\fad(500,420)", _ellipse(rx, ry) + "{\\p0}")

    def shade(self, x, y, w, h, op=0.36, blur=70):
        """A soft dark patch under a block: legible on snow, sky or a white page without a hard box. Deeper when
        the picture under it is bright (measured on the frame), lighter on a dark night shot."""
        lum = self.measure_bg(x + w * 0.15, y + h * 0.15, w * 0.7, h * 0.7)
        self.bright = lum
        if lum is not None:
            op = op * 0.6 if lum < 0.18 else (op if lum < 0.42 else min(0.72, op + 0.5 * (lum - 0.42)))
        op *= self.cfg.get("shade", 1.0)
        if op <= 0.01:
            return
        self.add(3, 0, None, f"\\an7\\pos({_r(x)},{_r(y)})\\p1\\1c&H000000&\\1a{_a(op)}\\bord0\\shad0\\blur{blur}"
                             f"\\fad(360,420)", _rect(w, h) + "{\\p0}")

    def shape(self, layer, t0, t1, x, y, drawing, colour, op=1.0, extra="", an=7, out_ms=320, in_ms=0):
        self.add(layer, t0, t1, f"\\an{an}\\pos({_r(x)},{_r(y)})\\p1\\1c{_c(colour)}\\1a{_a(op)}\\bord0\\shad0"
                                f"\\fad({in_ms},{out_ms}){extra}", drawing + "{\\p0}")


def _rect(w, h, x=0.0, y=0.0) -> str:
    return f"m {_r(x)} {_r(y)} l {_r(x + w)} {_r(y)} {_r(x + w)} {_r(y + h)} {_r(x)} {_r(y + h)}"


def _ellipse(rx, ry) -> str:
    """An ellipse drawing in a (2rx x 2ry) box, four bezier quarters."""
    k = 0.5523
    cx, cy = rx, ry
    return (f"m {_r(cx)} 0 b {_r(cx + k * rx)} 0 {_r(2 * rx)} {_r(cy - k * ry)} {_r(2 * rx)} {_r(cy)} "
            f"b {_r(2 * rx)} {_r(cy + k * ry)} {_r(cx + k * rx)} {_r(2 * ry)} {_r(cx)} {_r(2 * ry)} "
            f"b {_r(cx - k * rx)} {_r(2 * ry)} 0 {_r(cy + k * ry)} 0 {_r(cy)} "
            f"b 0 {_r(cy - k * ry)} {_r(cx - k * rx)} 0 {_r(cx)} 0")


def _clip(x0, y0, x1, y1) -> str:
    return f"\\clip({_r(x0)},{_r(y0)},{_r(x1)},{_r(y1)})"


def _wipe(x0, y0, x1, y1, ms=600, start=0, frm="left") -> str:
    """A mask wipe with smoothstep-like easing (ease-in half, ease-out half) revealing (x0,y0)-(x1,y1)."""
    if frm == "center":
        cx = (x0 + x1) / 2
        a0, a1 = (cx, y0, cx, y1), ((cx + x0) / 2, y0, (cx + x1) / 2, y1)
    elif frm == "bottom":
        a0, a1 = (x0, y1, x1, y1), (x0, (y0 + y1) / 2, x1, y1)
    elif frm == "right":
        a0, a1 = (x1, y0, x1, y1), ((x0 + x1) / 2, y0, x1, y1)
    else:
        a0, a1 = (x0, y0, x0, y1), (x0, y0, (x0 + x1) / 2, y1)
    h = ms // 2
    return (f"{_clip(*a0)}\\t({start},{start + h},2,{_clip(*a1)})"
            f"\\t({start + h},{start + ms},0.5,{_clip(x0, y0, x1, y1)})")


def _rise(x, y, px=22.0, ms=440) -> str:
    """An eased rise of px pixels (ease-out): libass \\move is linear, so the text turns a hair around an origin
    100 000 px to its left (0.013 deg for 22 px — the letters do not visibly tilt) and \\t eases the turn."""
    ang = math.degrees(px / 100000.0)
    return f"\\org({_r(x - 100000)},{_r(y)})\\frz{-ang:.5f}\\t(0,{ms},0.4,\\frz0)"


def _rot(line: str, ox: float, oy: float, cw: bool = False) -> str:
    """Turn an event 90 degrees about (ox, oy): counter-clockwise (text reads bottom-to-top, \\frz90) or, cw=True,
    clockwise (reads top-to-bottom, \\frz-90); \\org at the pivot and every rectangular \\clip rewritten into screen
    coordinates. Rises are dropped (they use \\org themselves)."""
    head, sep, body = line.partition(",,0,0,0,,")
    if not body.startswith("{"):
        return line
    tags, close, rest = body[1:].partition("}")
    tags = re.sub(r"\\org\([^)]*\)\\frz-?[0-9.]+\\t\(0,\d+,0\.4,\\frz0\)", "", tags)

    def fix(m):
        x0, y0, x1, y1 = [float(v) for v in m.group(1).split(",")]
        if x0 <= 0 and x1 >= W:                 # a full-width mask (baseline masks) stays unbounded along the
            x0, x1 = -4 * W, 5 * W              # text once it is turned (else it cuts the line at the pivot)
        if y0 <= 0 and y1 >= H:
            y0, y1 = -4 * H, 5 * H
        if cw:                                  # (dx, dy) -> (-dy, dx)
            sx0, sx1 = ox - (y0 - oy), ox - (y1 - oy)
            sy0, sy1 = oy + (x0 - ox), oy + (x1 - ox)
        else:                                   # (dx, dy) -> (dy, -dx)
            sx0, sx1 = ox + (y0 - oy), ox + (y1 - oy)
            sy0, sy1 = oy - (x1 - ox), oy - (x0 - ox)
        cl = lambda v, lo, hi: max(lo, min(hi, v))           # noqa: E731
        return (f"\\clip({_r(cl(min(sx0, sx1), -W, 2 * W))},{_r(cl(min(sy0, sy1), -H, 2 * H))},"
                f"{_r(cl(max(sx0, sx1), -W, 2 * W))},{_r(cl(max(sy0, sy1), -H, 2 * H))})")
    tags = re.sub(r"\\clip\(([-0-9.]+,[-0-9.]+,[-0-9.]+,[-0-9.]+)\)", fix, tags)
    return f"{head}{sep}{{\\org({_r(ox)},{_r(oy)})\\frz{-90 if cw else 90}{tags}}}{rest}"


def _block_x(ox, w, wline, halign) -> tuple:
    """(an for a top-anchored line, x) of one line inside a block of width w."""
    if halign == "center":
        return 8, ox + w / 2
    if halign == "right":
        return 9, ox + w
    return 7, ox


# ── the devices ─────────────────────────────────────────────────────────────────────────────────────────────────
def _lines_for(kind, text, sub, cx: Ctx, force_upper=False):
    t = cx.case(text, force_upper or kind in ("place", "date"))
    if kind == "number":
        t = _fig_text(text, cx.lang, cx.mv)
    return t, sub


def d_editorial_line(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t, _ = _lines_for(kind, text, sub, cx)
    if kind == "number":
        slot, size, fsp = "display", 128 * sc, 0.0
    elif kind in ("place", "date"):
        slot, size, fsp = "cond", 52 * sc, 6 * sc
    else:
        slot, size, fsp = "serif", 74 * sc, 0.5
    size = P.fit(cx.w(t, slot, size, fsp), size)
    sub_size = 34 * sc
    w1 = cx.w(t, slot, size, fsp)
    w2 = cx.w(sub, "body", sub_size) if sub else 0.0
    rule_w, rule_h = 84 * sc, max(3.0, 4 * sc)
    w = max(w1, w2, rule_w)
    h = size + 16 + rule_h + (14 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    an, x = _block_x(ox, w, w1, P.halign)
    cx.shade(ox - 70, oy - 50, w + 140, h + 100)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    lx0 = x - (w1 if an == 9 else (w1 / 2 if an == 8 else 0))
    cx.text(6, 0, None, an, x, oy, slot, size, t, fsp,
            extra=_wipe(lx0 - 12, oy - 30, lx0 + w1 + 16, oy + size + 30, 640, frm="center" if an == 8 else "left"),
            glow_at=0.62)
    ry = oy + size + 14
    rx = ox if an == 7 else (x - rule_w / 2 if an == 8 else x - rule_w)
    cx.shape(5, 0.18, None, rx, ry, _rect(rule_w, rule_h), cx.cfg["accent"],
             extra=_wipe(rx, ry, rx + rule_w, ry + rule_h, 520, frm="center" if an == 8 else "left"))
    if sub:
        cx.text(6, 0.38, None, an, x, ry + rule_h + 14, "body", sub_size, sub, 0.4,
                colour=_mix(cx.cfg["ink"], "#9AA3AD", 0.18), glow=False, in_ms=340)


def d_condensed_label(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = text.upper()
    size, fsp = 82 * sc, 1.5 * sc
    if kind in ("place", "date"):
        size, fsp = 58 * sc, 5 * sc
    size = P.fit(cx.w(t, "cond", size, fsp) + 26, size)
    sub_t = sub.upper() if sub else ""
    sub_size, sub_fsp = 28 * sc, 4.5 * sc
    w1 = cx.w(t, "cond", size, fsp)
    w2 = cx.w(sub_t, "body", sub_size, sub_fsp) if sub_t else 0
    bar_w, gap = max(5.0, 7 * sc), 18 * sc
    w = bar_w + gap + max(w1, w2)
    h = size + (10 + sub_size if sub_t else 0)
    ox, oy = P.origin(w, h)
    right = P.halign == "right"
    bx = ox + w - bar_w if right else ox
    tx = (bx - gap) if right else (ox + bar_w + gap)
    an = 9 if right else 7
    if P.halign == "center":
        tx, an = ox + bar_w + gap + max(w1, w2) / 2, 8
    cx.shade(ox - 60, oy - 46, w + 120, h + 92)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    cx.shape(5, 0, None, bx, oy + size * 0.12, _rect(bar_w, h - size * 0.12), cx.cfg["accent"],
             extra=_wipe(bx, oy, bx + bar_w, oy + h + 4, 360, frm="bottom"))
    mask = _clip(0, oy - 60, W, oy + size * 0.99)
    cx.text(6, 0.06, None, an, tx, oy, "cond", size, t, fsp, extra=f"{_rise(tx, oy, 24 * sc, 460)}{mask}",
            glow_at=0.5, in_ms=120)
    if sub_t:
        cx.text(6, 0.26, None, an, tx, oy + size + 10, "body", sub_size, sub_t, sub_fsp,
                colour=_mix(cx.cfg["ink"], cx.cfg["accent"], 0.25), glow=False, in_ms=300,
                extra=_rise(tx, oy + size + 10, 12 * sc, 380))


def _typed(cx: Ctx, t0, an, x, y, slot, size, text, fsp=0.0, cps=30.0, colour=None, caret=True, layer=6,
           glow=True, caret_col=None, hold_caret=True):
    """Letters typed on one by one (one static event per letter — cached, cheap) with a block caret that blinks
    after the line is done. Returns the time (offset) the line finished."""
    n = len(text)
    per = max(0.018, min(0.06, 1.0 / cps))
    if n * per > 1.6:
        per = 1.6 / n
    col = colour or cx.cfg["ink"]
    ft = cx.ft(slot, size, fsp)
    cg = cx.core_glow(size) if glow else f"\\bord0\\shad{_r(max(1, size * 0.03))}\\4c&H000000&\\4a{_a(0.5)}"
    done = t0 + n * per
    cx.typed.append([round(t0, 3), round(per, 4), n])
    if cx.bright is not None and cx.bright > 0.45 and _lum(col) > 0.3:
        # typed light letters on a white page: the typewriter's own black bar, opened to the full line first
        tw_ = text_width(text, cx.font(slot), size, fsp) + size * 0.9
        cx.shape(5, max(0.0, t0 - 0.1), None, x - size * 0.3, y - size * 0.06, _rect(tw_, size * 1.12), "#0B0B0B",
                 op=0.78, in_ms=120, extra=_wipe(x - size * 0.3, y - size * 0.1, x - size * 0.3 + tw_, y + size * 1.1, 260))
    for k in range(1, n + 1):
        if text[k - 1] == " " and k < n:
            continue
        s_ = t0 + (k - 1) * per
        e_ = None if k == n else t0 + k * per
        nxt = k + 1
        while e_ is not None and nxt <= n and text[nxt - 1] == " ":
            e_ = t0 + nxt * per
            nxt += 1
        out = 320 if e_ is None else 0
        cx.add(layer, s_, e_, f"\\an7\\pos({_r(x)},{_r(y)}){ft}\\1c{_c(col)}{cg}\\fad(0,{out})", text[:k])
    if glow:
        cx.glow_layers(done + 0.05, None, 7, x, y, ft, size, text)
    if caret:
        cw, ch = size * 0.5, size * 0.78
        cc = caret_col or col
        k = 0
        while True:
            t_ = t0 + k * per
            if t_ >= done:
                break
            cx.shape(layer, t_, t_ + per, x + text_width(text[:k + 1], cx.font(slot), size, fsp) + 4,
                     y + size * 0.16, _rect(cw, ch), cc, op=0.9, out_ms=0)
            k += 1
        if hold_caret:
            xe = x + text_width(text, cx.font(slot), size, fsp) + 6
            t_ = done
            end = (cx.b - cx.a) - 0.3
            on = True
            while t_ < end:
                if on:
                    cx.shape(layer, t_, min(end, t_ + 0.32), xe, y + size * 0.16, _rect(cw, ch), cc, op=0.9, out_ms=0)
                t_ += 0.32
                on = not on
    return done


def d_typewriter(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t, _ = _lines_for(kind, text, sub, cx)
    if kind == "number":
        t = _fig_text(text, cx.lang, cx.mv)
    size = (88 if kind == "number" else 54) * sc
    size = P.fit(cx.w(t, "mono", size) + size, size)
    sub_size = 34 * sc
    w1 = cx.w(t, "mono", size) + size * 0.6
    w2 = cx.w(sub, "mono", sub_size) if sub else 0
    w = max(w1, w2)
    h = size + (12 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    x = ox if P.halign == "left" else (ox + (w - w1 + size * 0.6) / 2 if P.halign == "center" else ox + w - w1)
    cx.shade(ox - 60, oy - 46, w + 120, h + 92)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    done = _typed(cx, 0.05, 7, x, oy, "mono", size, t, cps=28, caret=not sub, hold_caret=not sub,
                  caret_col=cx.cfg["accent"])
    if sub:
        sx = x if P.halign != "right" else ox + w - w2
        _typed(cx, done + 0.12, 7, sx, oy + size + 12, "mono", sub_size, sub, cps=40,
               colour=_mix(cx.cfg["ink"], "#A9B0B8", 0.3), glow=False, caret_col=cx.cfg["accent"])
    it["_typed"] = len(t) + len(sub or "")


def d_terminal(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = "> " + (_fig_text(text, cx.lang, cx.mv) if kind == "number" else text.upper())
    ph = cx.cfg["phosphor"]
    size = 50 * sc
    size = P.fit(cx.w(t, "mono", size) + 80, size)
    sub_t = ("// " + sub) if sub else ""
    sub_size = 30 * sc
    w1, w2 = cx.w(t, "mono", size), (cx.w(sub_t, "mono", sub_size) if sub_t else 0)
    pad = 26 * sc
    w = max(w1 + size * 0.7, w2) + 2 * pad
    h = size + (10 + sub_size if sub_t else 0) + 2 * pad
    ox, oy = P.origin(w, h)
    # the screen: near-black glass, a thin phosphor keyline, scanlines
    cx.shape(3, 0, None, ox, oy, _rect(w, h), "#040806", op=0.78, in_ms=120,
             extra=_wipe(ox, oy, ox + w, oy + h, 260, frm="left"))
    keyline =(_rect(w, 1.5) + " " + _rect(w, 1.5, 0, h - 1.5) + " " + _rect(1.5, h) + " " + _rect(1.5, h, w - 1.5, 0))
    cx.shape(5, 0.1, None, ox, oy, keyline, ph, op=0.55, in_ms=200)
    lines = " ".join(_rect(w, 1, 0, y_) for y_ in range(2, int(h), 4))
    cx.shape(7, 0, None, ox, oy, lines, "#000000", op=0.22)
    glow_old = cx.glow
    if cx.glow in ("none", "soft", "halo", "rim", "halation"):
        cx.glow, cx.gs = "bloom", max(cx.gs, 0.45)          # a screen glows whatever the title's family is
    cx.cfg = dict(cx.cfg, glow_hex=ph)
    done = _typed(cx, 0.25, 7, ox + pad, oy + pad, "mono", size, t, cps=26, colour=ph,
                  caret=not sub_t, hold_caret=not sub_t)
    if sub_t:
        _typed(cx, done + 0.15, 7, ox + pad, oy + pad + size + 10, "mono", sub_size, sub_t, cps=36,
               colour=_mix(ph, "#000000", 0.25), glow=False)
    cx.glow = glow_old
    it["_typed"] = len(t) + len(sub_t)


def d_highlighter(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t, _ = _lines_for(kind, text, sub, cx)
    slot = "head"
    size = (84 if kind == "number" else 66) * sc
    size = P.fit(cx.w(t, slot, size) + size, size)
    w1 = cx.w(t, slot, size)
    px, py = size * 0.26, size * 0.1
    sub_size = 32 * sc
    w2 = cx.w(sub, "body", sub_size) if sub else 0
    w = max(w1 + 2 * px, w2)
    h = size + 2 * py + (16 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    bx = ox if P.halign == "left" else (ox + (w - w1 - 2 * px) / 2 if P.halign == "center" else ox + w - w1 - 2 * px)
    bw, bh = w1 + 2 * px, size + 2 * py
    j = cx.rng.uniform
    marker = (f"m {_r(j(-3, 2))} {_r(j(2, 6))} l {_r(bw * 0.5)} {_r(j(-2, 1))} {_r(bw + j(2, 7))} {_r(j(0, 4))} "
              f"{_r(bw + j(-2, 4))} {_r(bh + j(-4, 0))} {_r(bw * 0.45)} {_r(bh + j(0, 3))} {_r(j(-6, 0))} {_r(bh + j(-2, 2))}")
    mark_col = cx.cfg["accent2"] if _lum(cx.cfg["accent2"]) > 0.35 else "#F2D23C"
    if sub:
        cx.shade(ox - 50, oy + bh - 20, w + 100, sub_size + 70, op=0.32)
    cx.shape(5, 0, None, bx, oy, marker, mark_col, op=0.94,
             extra=_wipe(bx - 8, oy - 8, bx + bw + 10, oy + bh + 8, 420, frm="left"))
    ink = "#111111"
    cx.add(6, 0.06, None, f"\\an7\\pos({_r(bx + px)},{_r(oy + py)}){cx.ft(slot, size)}\\1c{_c(ink)}\\bord0\\shad0"
                          f"\\fad(0,320){_wipe(bx, oy - 8, bx + bw, oy + bh + 8, 420, frm='left')}", t)
    if sub:
        an, x = _block_x(ox, w, w2, P.halign)
        cx.text(6, 0.4, None, an, x, oy + bh + 16, "body", sub_size, sub, colour=cx.cfg["ink"], glow=False, in_ms=300)


def d_giant_number(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = _fig_text(text, cx.lang, cx.mv)
    size = 196 * sc
    size = P.fit(cx.w(t, "display", size), size, floor=0.35)
    sub_t = sub.upper() if sub else ""
    sub_size, sub_fsp = 30 * min(sc, 1.5), 5 * min(sc, 1.5)
    sub_size = P.fit(cx.w(sub_t, "body", sub_size, sub_fsp), sub_size) if sub_t else sub_size
    w1 = cx.w(t, "display", size)
    w2 = cx.w(sub_t, "body", sub_size, sub_fsp) if sub_t else 0
    rule_w = min(max(w1 * 0.36, 80), 240)
    w = max(w1, w2, rule_w)
    h = size * 0.86 + 14 + 4 + (16 + sub_size if sub_t else 0)
    ox, oy = P.origin(w, h)
    an, x = _block_x(ox, w, w1, P.halign)
    if P.dim:
        cx.shape(2, 0, None, 0, 0, _rect(W, H), "#000000", op=0.42, in_ms=380, out_ms=420)
    else:
        cx.shade(ox - 80, oy - 60, w + 160, h + 120, op=0.4)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    frames = _count_frames(t, cx.lang, cx.mv)
    ft = cx.ft("display", size)
    land = 0.0
    if frames:
        step = 0.06
        for k, shown in enumerate(frames):
            last = k == len(frames) - 1
            t0 = k * step
            t1 = None if last else (k + 1) * step
            fx = "\\fad(160,0)" if k == 0 else ("\\fad(0,340)" if last else "")
            cx.add(6, t0, t1, f"\\an{an}\\pos({_r(x)},{_r(oy)}){ft}\\1c{_c(cx.cfg['ink'])}{cx.core_glow(size)}{fx}", shown)
            cx.backing(t0, t1, an, x, oy, ft, size, shown, 340 if last else 0, cx.cfg["ink"])
        land = (len(frames) - 1) * step
    else:
        cx.add(6, 0, None, f"\\an{an}\\pos({_r(x)},{_r(oy)}){ft}\\1c{_c(cx.cfg['ink'])}{cx.core_glow(size)}"
                           f"\\blur{_r(size * 0.1)}\\fscx104\\fscy104\\t(0,520,0.6,\\blur0.4\\fscx100\\fscy100)\\fad(200,340)", t)
        land = 0.5
    cx.glow_layers(land, None, an, x, oy, ft, size, t, flash=True)
    if cx.glow in ("none", "soft", "halo"):
        cx.add(4, land, land + 0.7, f"\\an{an}\\pos({_r(x)},{_r(oy)}){ft}\\1a&HFF&\\3c&HFFFFFF&\\bord{_r(size * 0.05)}"
                                    f"\\blur{_r(size * 0.14)}\\3a&HFF&\\t(0,80,\\3a{_a(0.32)})\\t(80,650,\\3a&HFF&)", t)
    ry = oy + size * 0.86 + 14          # figures sit on the baseline; the line box's descent stays empty
    rx = ox if an == 7 else (x - rule_w / 2 if an == 8 else x - rule_w)
    cx.shape(5, land, None, rx, ry, _rect(rule_w, 4), cx.cfg["accent"],
             extra=_wipe(rx, ry, rx + rule_w, ry + 4, 420, frm="center" if an == 8 else "left"))
    if sub_t:
        cx.text(6, land + 0.12, None, an, x, ry + 20, "body", sub_size, sub_t, sub_fsp,
                colour=_mix(cx.cfg["ink"], cx.cfg["accent"], 0.2), glow=False, in_ms=320)
    it["_land"] = land


def d_neon_line(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = _fig_text(text, cx.lang, cx.mv) if kind == "number" else cx.case(text)
    size = 90 * sc
    size = P.fit(cx.w(t, "light", size, 2), size)
    w1 = cx.w(t, "light", size, 2)
    sub_size = 30 * sc
    w2 = cx.w(sub.upper(), "body", sub_size, 4) if sub else 0
    w = max(w1, w2)
    h = size + (18 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    an, x = _block_x(ox, w, w1, P.halign)
    old = (cx.glow, cx.gs)
    cx.glow, cx.gs = "neon", max(0.45, cx.gs)             # neon_line is the tube, whatever else the title glows with
    cx.shade(ox - 60, oy - 40, w + 120, h + 80, op=0.3)
    flick = ("\\alpha&HFF&\\t(40,41,\\alpha&H00&)\\t(90,91,\\alpha&HB8&)\\t(140,141,\\alpha&H00&)"
             "\\t(230,231,\\alpha&H70&)\\t(280,281,\\alpha&H00&)")
    ft = cx.ft("light", size, 2)
    cx.add(6, 0, None, f"\\an{an}\\pos({_r(x)},{_r(oy)}){ft}{cx.core_glow(size)}\\fad(0,360){flick}", t)
    cx.glow_layers(0.3, None, an, x, oy, ft, size, t, out_ms=360)
    if sub:
        cx.text(6, 0.45, None, an, x, oy + size + 18, "body", sub_size, sub.upper(), 4,
                colour=_mix(cx.cfg["glow_hex"], "#FFFFFF", 0.55), glow=False, in_ms=300)
    cx.glow, cx.gs = old


def _stack_split(t: str) -> list:
    """2-3 lines of a phrase for a kinetic stack: the build-up first, the punch (its last word, or two short ones)
    last; a long build-up splits into two balanced lines. [] when the phrase is too short to stack."""
    words = str(t or "").split()
    n = len(words)
    if n < 3:
        return []
    punch_n = 1 if (len(words[-1]) >= 5 or n == 3) else 2
    punch, rest = words[-punch_n:], words[:-punch_n]
    rs = " ".join(rest)
    if len(rest) <= 2 or len(rs) <= 16:
        return [rs, " ".join(punch)]
    best, bi = 1e9, 1
    for i in range(1, len(rest)):
        a_, b_ = " ".join(rest[:i]), " ".join(rest[i:])
        d = abs(len(a_) - len(b_)) + (4 if len(a_) > len(b_) + 6 else 0)
        if d < best:
            best, bi = d, i
    return [" ".join(rest[:bi]), " ".join(rest[bi:]), " ".join(punch)]


def d_kinetic_stack(it, cx: Ctx, P: Place):
    """A typographic stack (editorial weight contrast, one family per role): small tracked capitals in the label
    face (accent), a serif line as written, then the punch in the heavy head face — each line arriving on its own
    beat (tracking opens / rise / baseline mask), a thin accent rule beside the stack. full_bleed dims the shot."""
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    lines = _stack_split(text)
    if not lines:
        return d_editorial_line(it, cx, P)
    roles = ["serif", "punch"] if len(lines) == 2 else ["caps", "serif", "punch"]
    K = 128 * sc
    spec = {"caps": ("cond", 0.32, 0.2), "serif": ("serif", 0.5, 0.006), "punch": ("head", 1.0, 0.012)}
    shown = []
    for ln, ro in zip(lines, roles):
        shown.append(ln.upper() if ro in ("caps", "punch") else ln)

    def measure(k):
        out = []
        for ln, ro in zip(shown, roles):
            slot, rel, trk = spec[ro]
            z = K * rel * k
            out.append((slot, z, z * trk, cx.w(ln, slot, z, z * trk)))
        return out
    m = measure(1.0)
    k = P.fit(max(x[3] for x in m), 1.0, floor=0.42)
    m = measure(k)
    sub_size = 30 * min(sc, 1.2)
    w = max([x[3] for x in m] + [cx.w(sub, "body", sub_size) if sub else 0.0])
    ys, y = [], 0.0
    for ro, (slot, z, fsp, wl) in zip(roles, m):
        ys.append(y)
        y += z * (1.08 if ro == "caps" else (1.02 if ro == "serif" else 0.9))
    h_lines = ys[-1] + m[-1][1] * 0.9
    h = h_lines + (16 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    if P.dim:
        cx.shape(2, 0, None, 0, 0, _rect(W, H), "#000000", op=0.4, in_ms=420, out_ms=420)
    else:
        cx.shade(ox - 80, oy - 60, w + 160, h + 120, op=0.42)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    acc = cx.cfg["accent"]
    # the small capitals carry the accent only where it reads (a light accent over a darker picture)
    bright = cx.bright if cx.bright is not None else 0.3
    caps_col = acc if (_lum(acc) > 0.3 and bright < 0.45) else _mix(cx.cfg["ink"], "#B8BEC6", 0.12)
    # the rule: beside the stack (left / right), a short kicker rule above a centred one
    th = max(2.0, 3 * sc)
    if P.halign == "center":
        rw = 72 * sc
        cx.shape(5, 0, None, ox + w / 2 - rw / 2, oy - 22 * sc, _rect(rw, th), acc,
                 extra=_wipe(ox + w / 2 - rw / 2, oy - 22 * sc, ox + w / 2 + rw / 2, oy - 22 * sc + th, 520,
                             frm="center"))
    else:
        rx = ox - 28 * sc if P.halign == "left" else ox + w + 25 * sc
        r0, r1 = oy + m[0][1] * 0.18, oy + h_lines - m[-1][1] * 0.1
        cx.shape(5, 0, None, rx, r0, _rect(th, r1 - r0), acc, extra=_wipe(rx, r0, rx + th, r1, 620, frm="bottom"))
    for i, (ln, ro, (slot, z, fsp, wl), y0) in enumerate(zip(shown, roles, m, ys)):
        an, x = _block_x(ox, w, wl, P.halign)
        y_ = oy + y0
        if ro == "caps":
            cx.text(6, 0.05, None, an, x, y_, slot, z, ln, fsp * 0.35, colour=caps_col, glow=False, in_ms=320,
                    extra=f"\\t(0,1100,0.4,\\fsp{_r(fsp)})")
        elif ro == "serif":
            cx.text(6, 0.2, None, an, x, y_, slot, z, ln, fsp, colour=_mix(cx.cfg["ink"], "#C9CED6", 0.12),
                    glow=False, in_ms=300, extra=_rise(x, y_, 16 * sc, 520))
        else:
            mask = _clip(0, y_ - z * 0.6, W, y_ + z * 0.99)
            cx.text(6, 0.36, None, an, x, y_, slot, z, ln, fsp, glow_at=0.95, in_ms=140,
                    extra=f"{_rise(x, y_, z * 0.22, 560)}{mask}")
    if sub:
        an, x = _block_x(ox, w, 0, P.halign)
        cx.text(6, 0.8, None, an, x, oy + h_lines + 16, "body", sub_size, sub,
                colour=_mix(cx.cfg["ink"], "#9AA3AD", 0.2), glow=False, in_ms=300)


def d_chyron(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = text.upper()
    size, fsp = 58 * sc, 1.2 * sc
    size = P.fit(cx.w(t, "cond", size, fsp) + 80, size)
    sub_t = sub.upper() if sub else ""
    sub_size, sub_fsp = 30 * sc, 3.5 * sc
    w1 = cx.w(t, "cond", size, fsp)
    w2 = cx.w(sub_t, "body", sub_size, sub_fsp) if sub_t else 0
    padx = 26 * sc
    b1w, b1h = w1 + 2 * padx + 12, size * 1.36
    b2w, b2h = (w2 + 2 * padx * 0.8, sub_size * 1.55) if sub_t else (0, 0)
    w, h = max(b1w, b2w), b1h + b2h
    ox, oy = P.origin(w, h)
    right = P.halign == "right"
    x1 = ox + w - b1w if right else ox
    cx.shape(5, 0, None, x1, oy, _rect(b1w, b1h), "#0C0F14", op=0.86, in_ms=60,
             extra=_wipe(x1, oy, x1 + b1w, oy + b1h, 380, frm="right" if right else "left"))
    tag_x = x1 + b1w - 8 if right else x1
    cx.shape(5, 0, None, tag_x, oy, _rect(8, b1h), cx.cfg["accent"], in_ms=60)
    tx = x1 + (b1w - padx if right else padx + 8)
    cx.text(6, 0.12, None, 9 if right else 7, tx, oy + (b1h - size) / 2, "cond", size, t, fsp,
            extra=_wipe(x1, oy, x1 + b1w, oy + b1h, 380, frm="right" if right else "left"), glow_at=0.5)
    if sub_t:
        x2 = ox + w - b2w if right else ox
        y2 = oy + b1h
        cx.shape(5, 0.16, None, x2, y2, _rect(b2w, b2h), cx.cfg["accent"], op=0.96,
                 extra=_wipe(x2, y2, x2 + b2w, y2 + b2h, 320, frm="right" if right else "left"))
        ink2 = "#0E0E0E" if _lum(cx.cfg["accent"]) > 0.3 else "#FFFFFF"
        cx.add(6, 0.26, None, f"\\an{9 if right else 7}\\pos({_r(x2 + (b2w - padx * 0.8 if right else padx * 0.8))},"
                              f"{_r(y2 + (b2h - sub_size) / 2)}){cx.ft('body', sub_size, sub_fsp)}\\1c{_c(ink2)}"
                              f"\\bord0\\shad0\\fad(200,320)", sub_t)


def d_dateline(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = text.upper() + ((" \u2014 " + sub.upper()) if sub else "")
    size, fsp = 42 * sc, 3 * sc
    size = P.fit(cx.w(t, "mono", size, fsp) + 40, size)
    w1 = cx.w(t, "mono", size, fsp)
    rule_w = 56 * sc
    w, h = max(w1, rule_w), size + 16
    ox, oy = P.origin(w, h)
    an, x = _block_x(ox, w, w1, P.halign)
    lx = x if an == 7 else (x - w1 / 2 if an == 8 else x - w1)
    rx = ox if an == 7 else (x - rule_w / 2 if an == 8 else x - rule_w)
    cx.shade(ox - 50, oy - 40, w + 100, h + 80, op=0.3)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    cx.shape(5, 0, None, rx, oy, _rect(rule_w, 3), cx.cfg["accent"], extra=_wipe(rx, oy, rx + rule_w, oy + 3, 360))
    _typed(cx, 0.15, 7, lx, oy + 14, "mono", size, t, fsp=fsp, cps=38, caret=False, hold_caret=False)
    it["_typed"] = len(t)


def d_tracking_title(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = text.upper()
    size = 76 * sc
    fsp_end = size * 0.3
    size = P.fit(cx.w(t, "head", size, fsp_end), size)
    fsp_end = size * 0.3
    w1 = cx.w(t, "head", size, fsp_end)
    sub_size = 30 * sc
    w2 = cx.w(sub, "serif", sub_size) if sub else 0
    w, h = max(w1, w2), size + (20 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    an, x = _block_x(ox, w, w1, P.halign)
    cx.shade(ox - 70, oy - 50, w + 140, h + 100, op=0.34)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    ft0 = cx.ft("head", size, size * 0.04)
    cx.add(6, 0, None, f"\\an{an}\\pos({_r(x)},{_r(oy)}){ft0}\\1c{_c(cx.cfg['ink'])}{cx.core_glow(size)}"
                       f"\\fad(700,360)\\t(0,2400,0.35,\\fsp{_r(fsp_end)})", t)
    cx.glow_layers(2.4, None, an, x, oy, cx.ft("head", size, fsp_end), size, t, out_ms=360)
    if sub:
        cx.text(6, 0.9, None, an, x, oy + size + 20, "serif", sub_size, sub, 1.0,
                colour=_mix(cx.cfg["ink"], "#A0A8B0", 0.2), glow=False, in_ms=500)


def d_focus_pull(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t, _ = _lines_for(kind, text, sub, cx)
    slot = "display" if kind == "number" else "head"
    size = (132 if kind == "number" else 76) * sc
    size = P.fit(cx.w(t, slot, size), size)
    w1 = cx.w(t, slot, size)
    sub_size = 32 * sc
    w2 = cx.w(sub, "body", sub_size) if sub else 0
    w, h = max(w1, w2), size + (16 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    an = {"left": 8, "center": 8, "right": 8}[P.halign]
    x = ox + w1 / 2 if P.halign == "left" else (ox + w / 2 if P.halign == "center" else ox + w - w1 / 2)
    cx.shade(ox - 70, oy - 50, w + 140, h + 100)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    pull = f"\\blur{_r(size * 0.24)}\\fscx106\\fscy106\\t(0,760,0.55,\\blur0.4\\fscx100\\fscy100)"
    cx.text(6, 0, None, an, x, oy, slot, size, t, extra=pull, glow_at=0.8, in_ms=260)
    if sub:
        sx = ox + w2 / 2 if P.halign == "left" else (ox + w / 2 if P.halign == "center" else ox + w - w2 / 2)
        cx.text(6, 0.22, None, 8, sx, oy + size + 16, "body", sub_size, sub,
                colour=_mix(cx.cfg["ink"], "#9AA3AD", 0.18), glow=False, in_ms=300,
                extra=f"\\blur{_r(sub_size * 0.3)}\\t(0,700,0.55,\\blur0.3)")


def _key_span(t: str, kind: str, skip_first: bool = False) -> tuple:
    """(text before, key word) of a label: a figure is one word ("250 000"), a name's key is its surname, else
    the longest word (skip_first: never the first word — a redaction needs words before the one it hides)."""
    m = _FIG_TOKEN.search(t) if kind == "number" else None
    if m:
        return t[:m.start()], m.group(0)
    words = t.split(" ")
    if kind == "name" and len(words) > 1:
        k = len(words) - 1
    else:
        first = 1 if (skip_first and len(words) > 1) else 0
        k = max(range(first, len(words)), key=lambda i: len(words[i].strip(",.;:!?…\"'«»“”„")))
    # the word only: a trailing comma / full stop / quote is not hidden or underlined with it
    return " ".join(words[:k]) + (" " if k else ""), words[k].rstrip(",.;:!?…\"'«»“”„") or words[k]


def _redaction_ok(text: str, kind: str) -> bool:
    """A redaction needs words around the word it hides: never the whole label (a lone black box says nothing)."""
    pre, key_t = _key_span(str(text or ""), kind, skip_first=True)
    return bool(pre.strip()) and len(key_t) >= 3 and len(str(text or "").split()) >= 2


def d_redaction(it, cx: Ctx, P: Place):
    """A declassified line: typed in the mono; the key word (surname, the figure, the longest word) is typed under a
    redaction bar that is already lying there; a beat after the line is done the bar slides off to the right and a
    thin accent rule marks the word it hid. On a bright picture (a page, a wall) it types in near-black ink straight
    onto it under a black bar, like the document itself; on a dark picture light ink under a light censor bar."""
    kind, text, sub = it["kind"], it["text"], it["sub"]
    if not _redaction_ok(text, kind):
        return d_typewriter(it, cx, P)
    sc = P.scale
    t = (_fig_text(text, cx.lang, cx.mv) if kind == "number" else text).upper()
    slot = "mono"
    size = 68 * sc
    size = P.fit(cx.w(t, slot, size) + size, size)
    pre, key_t = _key_span(t, kind, skip_first=True)
    w1 = cx.w(t, slot, size)
    sub_size = 32 * sc
    w2 = cx.w(sub, "body", sub_size) if sub else 0
    w, h = max(w1, w2), size + (18 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    lx = ox if P.halign == "left" else (ox + (w - w1) / 2 if P.halign == "center" else ox + w - w1)
    st = cx.bg_stats(ox, oy, w, h)
    doc = st is not None and st[0] > 0.5 and st[1] < 0.09 and not P.panel   # a bright, even page / wall
    if doc:
        cx.bright = st[0]
        ink, bar_col, sub_col = "#151515", "#080808", "#2E2E2E"
    else:
        cx.shade(ox - 60, oy - 46, w + 120, h + 92, op=0.4)
        ink = cx.cfg["ink"]
        bar_col, sub_col = _mix(ink, "#FFFFFF", 0.1), _mix(ink, "#9AA3AD", 0.2)
    bar_op = 1.0
    t0 = 0.12
    done = _typed(cx, t0, 7, lx, oy, slot, size, t, cps=24, colour=ink, caret=False, hold_caret=False,
                  glow=not doc)
    per = cx.typed[-1][1] if cx.typed else 0.04
    t_key = t0 + len(pre) * per                         # the bar is there when the typing reaches the word
    kx = lx + cx.w(pre, slot, size)
    kw = cx.w(key_t, slot, size)
    j = cx.rng.uniform
    base, cap = _vmetrics(cx.font(slot))
    top_rel = max(0.0, base - cap - 0.24)                   # above the capitals' accents (Č, Ś, Ü)
    bw, bh = kw + 16 * sc, size * (base + 0.1 - top_rel)
    bar = (f"m {_r(j(-2, 0))} {_r(j(0, 2))} l {_r(bw * 0.35)} {_r(j(-1.5, 1))} {_r(bw * 0.7)} {_r(j(0, 1.5))} "
           f"{_r(bw + j(0, 2))} {_r(j(-1, 1))} {_r(bw + j(-1.5, 1))} {_r(bh + j(-1.5, 1))} {_r(bw * 0.55)} "
           f"{_r(bh + j(0, 1.5))} {_r(j(-1.5, 1))} {_r(bh + j(-1, 1.5))}")
    bx, by = kx - 8 * sc, oy + size * top_rel
    lift = done + 0.6
    lift_ms = int(max(0.0, lift - t_key) * 1000)
    cx.shape(7, t_key, None, bx, by, bar, bar_col, op=bar_op, in_ms=60,
             extra=f"{_clip(bx - 6, by - 6, bx + bw + 6, by + bh + 6)}"
                   f"\\t({lift_ms},{lift_ms + 420},0.6,{_clip(bx + bw + 6, by - 6, bx + bw + 6, by + bh + 6)})")
    ry = oy + size * 0.97
    cx.shape(5, lift + 0.3, None, kx, ry, _rect(kw, max(3.0, 4 * sc)), cx.cfg["accent"],
             extra=_wipe(kx, ry, kx + kw, ry + 4 * sc, 320))
    if sub:
        an, x = _block_x(ox, w, w2, P.halign)
        cx.text(6, lift + 0.2, None, an, x, oy + size + 18, "body", sub_size, sub, colour=sub_col, glow=False,
                in_ms=300)
    it["_lift"] = round(lift, 3)


_VMET: dict = {}


def _vmetrics(family: str) -> tuple:
    """(baseline, cap height) of a family as fractions of the libass line box (REAL_DIM: winAscent + winDescent =
    the font size): where the capitals really sit, to centre them in a cell."""
    path = _font_path(family, _bold(family))
    key = str(path)
    if key in _VMET:
        return _VMET[key]
    out = (0.78, 0.56)
    try:
        data = path.read_bytes()
        n = struct.unpack(">H", data[4:6])[0]
        tabs = {}
        for i in range(n):
            rec = data[12 + 16 * i: 28 + 16 * i]
            tabs[rec[:4].decode("latin-1")] = struct.unpack(">II", rec[8:16])
        o = tabs["OS/2"][0]
        ver = struct.unpack(">H", data[o: o + 2])[0]
        wa, wd = struct.unpack(">HH", data[o + 74: o + 78])
        cap = struct.unpack(">h", data[o + 88: o + 90])[0] if ver >= 2 else 0
        if cap <= 0:
            upem = struct.unpack(">H", data[tabs["head"][0] + 18: tabs["head"][0] + 20])[0]
            cap = int(upem * 0.7)
        if wa + wd > 0:
            out = (wa / float(wa + wd), cap / float(wa + wd))
    except Exception:                                       # noqa: BLE001 - a fair default
        pass
    _VMET[key] = out
    return out


def d_split_flap(it, cx: Ctx, P: Place):
    """A split-flap board (Solari): one cell per character, two-tone halves with a catch-light on the top edge and
    a hinge line that cuts every letter; the cells flip through random letters (digits through digits) and land
    left to right, each landing in two halves a frame apart. Letters in the condensed label face, centred on their
    cap height. Spaces are gaps, not cells. A physical board: no glow on it."""
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = re.sub(r"\s+", " ", (_fig_text(text, cx.lang, cx.mv) if kind == "number" else text).upper()).strip()
    slot = "cond"
    fam = cx.font(slot)
    size = 84 * sc
    glyphs = sorted(set(c for c in t if c != " ") | {"M", "0"})
    adv = max(cx.w(c, slot, size) for c in glyphs)
    cw, gap, sp = adv + 0.16 * size, 0.06 * size, (adv + 0.16 * size) * 0.4

    def layout():
        xs, x = [], 0.0
        for c in t:
            if c == " ":
                xs.append(None)
                x += sp
            else:
                xs.append(x)
                x += cw + gap
        return xs, max(0.0, x - gap)
    xs, bw = layout()
    if bw > P.maxw:
        k = P.maxw / bw
        size, adv, cw, gap, sp = size * k, adv * k, cw * k, gap * k, sp * k
        xs, bw = layout()
    base, cap = _vmetrics(fam)
    chh = size * min(1.1, max(0.92, cap + 0.5))         # capitals fill about half the cell, accents stay inside
    sub_t = sub.upper() if sub else ""
    sub_size, sub_fsp = 28 * sc, 4 * sc
    w2 = cx.w(sub_t, "body", sub_size, sub_fsp) if sub_t else 0
    w, h = max(bw, w2), chh + (18 + sub_size if sub_t else 0)
    ox, oy = P.origin(w, h)
    lx = ox if P.halign == "left" else (ox + (w - bw) / 2 if P.halign == "center" else ox + w - bw)
    cx.shade(ox - 50, oy - 40, w + 100, h + 80, op=0.32)
    cells = [x for x in xs if x is not None]
    half = chh / 2.0
    hth = max(1.5, 0.028 * size)
    top = " ".join(_rect(cw, half, x, 0) for x in cells)
    bot = " ".join(_rect(cw, half, x, half) for x in cells)
    lite = " ".join(_rect(cw, max(1.0, 0.012 * size), x, 0) for x in cells)
    hinge = " ".join(_rect(cw, hth, x, half - hth / 2) for x in cells)
    axle = " ".join(_rect(max(2.0, 0.05 * size), hth * 2.2, x + xo, half - hth * 1.1)
                    for x in cells for xo in (-0.01 * size, cw - 0.04 * size))
    cx.shape(5, 0, None, lx, oy, top, "#2B2E34", op=0.97, in_ms=180)
    cx.shape(5, 0, None, lx, oy, bot, "#212328", op=0.97, in_ms=180)
    cx.shape(8, 0, None, lx, oy, lite, "#5A5F68", op=0.55, in_ms=180)
    cx.shape(8, 0, None, lx, oy, hinge, "#050506", op=0.9, in_ms=180)
    cx.shape(8, 0, None, lx, oy, axle, "#0E0F11", op=0.95, in_ms=180)
    # \an8 top of the line box so the capitals' middle sits on the hinge
    ty = oy + half - (base * size - cap * size / 2.0)
    ft = cx.ft(slot, size)
    ink = "#EEE9DE"
    letters = "ABCDEFGHIJKLMNOPRSTUVWXYZ"
    digits = "0123456789"
    step = 0.07
    settles, idx = [], 0
    for c, x in zip(t, xs):
        if x is None:
            continue
        cxm = lx + x + cw / 2
        pos = f"\\an8\\pos({_r(cxm)},{_r(ty)}){ft}\\1c{_c(ink)}\\bord0\\shad0"
        s_i = 0.28 + idx * 0.055
        pool = digits if c.isdigit() else (letters if c.isalpha() else "")
        t_ = 0.02 * idx
        prev = None
        while pool and t_ + step <= s_i:
            ch = cx.rng.choice(pool)
            cx.add(6, t_, t_ + step, pos + "\\fad(60,0)" if prev is None else pos, ch)
            prev, t_ = ch, t_ + step
        top_clip = _clip(lx + x, oy, lx + x + cw, oy + half)
        bot_clip = _clip(lx + x, oy + half, lx + x + cw, oy + chh)
        if prev is not None:
            cx.add(6, t_, s_i + 0.04, pos + bot_clip, prev)      # the old bottom flap, a frame longer
            cx.add(6, t_, s_i, pos + top_clip, prev)
            cx.add(6, s_i, None, pos + top_clip + "\\fad(0,320)", c)
            cx.add(6, s_i + 0.04, None, pos + bot_clip + "\\fad(0,320)", c)
        else:
            cx.add(6, s_i, None, pos + "\\fad(120,320)", c)
        settles.append(s_i)
        idx += 1
    land = (settles[-1] + 0.05) if settles else 0.3
    if sub_t:
        an, x = _block_x(ox, w, w2, P.halign)
        cx.text(6, land + 0.15, None, an, x, oy + chh + 18, "body", sub_size, sub_t, sub_fsp,
                colour=_mix(cx.cfg["ink"], "#9AA3AD", 0.15), glow=False, in_ms=320)
    every = max(1, len(settles) // 10)
    it["_clicks"] = [round(s, 3) for s in settles[::every]]
    it["_flaps"] = round(land, 3)


def d_marker_underline(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t, _ = _lines_for(kind, text, sub, cx)
    slot = "display" if kind == "number" else "serif"
    size = (118 if kind == "number" else 74) * sc
    size = P.fit(cx.w(t, slot, size), size)
    pre, key_t = _key_span(t, kind)
    w1 = cx.w(t, slot, size)
    sub_size = 32 * sc
    w2 = cx.w(sub, "body", sub_size) if sub else 0
    w, h = max(w1, w2), size + 26 + (18 + sub_size if sub else 0)
    ox, oy = P.origin(w, h)
    lx = ox if P.halign == "left" else (ox + (w - w1) / 2 if P.halign == "center" else ox + w - w1)
    cx.shade(ox - 70, oy - 50, w + 140, h + 100)
    cx.halo(0, None, ox + w / 2, oy + h / 2, w, h)
    cx.text(6, 0, None, 7, lx, oy, slot, size, t, in_ms=260, glow_at=0.35)
    kx = lx + cx.w(pre, slot, size) - size * 0.04
    kw = cx.w(key_t, slot, size) + size * 0.1
    th = max(5.0, size * 0.11)
    j = cx.rng.uniform
    pts_top, pts_bot = [], []
    nseg = 8
    for i in range(nseg + 1):
        u = i / nseg
        yy = math.sin(u * math.pi * 1.3 + j(0, 1)) * th * 0.35 + (u - 0.5) * th * 0.6
        pts_top.append((u * kw, yy))
        pts_bot.append((u * kw, yy + th * (0.75 + 0.35 * math.sin(u * math.pi))))
    d = "m " + " l ".join(f"{_r(x_)} {_r(y_)}" for x_, y_ in pts_top) + " l " + \
        " ".join(f"{_r(x_)} {_r(y_)}" for x_, y_ in reversed(pts_bot))
    my = oy + size * 0.92
    col = cx.cfg["accent"] if _lum(cx.cfg["accent"]) > 0.12 else "#E8402F"
    cx.shape(5, 0.32, None, kx, my, d, col, op=0.95, extra=_wipe(kx - 4, my - th * 2, kx + kw + 6, my + th * 3, 420))
    if sub:
        an, x = _block_x(ox, w, w2, P.halign)
        cx.text(6, 0.5, None, an, x, oy + size + 26 + 18, "body", sub_size, sub,
                colour=_mix(cx.cfg["ink"], "#9AA3AD", 0.2), glow=False, in_ms=300)


def d_bracket_callout(it, cx: Ctx, P: Place):
    kind, text, sub = it["kind"], it["text"], it["sub"]
    sc = P.scale
    t = (_fig_text(text, cx.lang, cx.mv) if kind == "number" else text).upper()
    size, fsp = 52 * sc, 3 * sc
    size = P.fit(cx.w(t, "cond", size, fsp) + 80, size)
    sub_size = 30 * sc
    w1 = cx.w(t, "cond", size, fsp)
    w2 = cx.w(sub, "mono", sub_size) if sub else 0
    pad = 24 * sc
    w = max(w1, w2) + 2 * pad
    h = size + (10 + sub_size if sub else 0) + 2 * pad
    ox, oy = P.origin(w, h)
    arm, th = 26 * sc, max(2.0, 3 * sc)
    col = cx.cfg["ink"]
    corners = [(ox, oy, 1, 1), (ox + w, oy, -1, 1), (ox, oy + h, 1, -1), (ox + w, oy + h, -1, -1)]
    cx.shade(ox - 40, oy - 30, w + 80, h + 60, op=0.3)
    for i, (x0, y0, dx, dy) in enumerate(corners):
        d = (_rect(arm * dx, th * dy) + " " + _rect(th * dx, arm * dy)).replace("--", "")
        off = 14 * sc
        cx.add(5, i * 0.04, None, f"\\an7\\move({_r(x0 - dx * off)},{_r(y0 - dy * off)},{_r(x0)},{_r(y0)},0,300)"
                                  f"\\p1\\1c{_c(col)}\\bord0\\shad{_r(max(1, sc))}\\4a{_a(0.5)}\\fad(200,320)", d + "{\\p0}")
    cx.text(6, 0.22, None, 7, ox + pad, oy + pad, "cond", size, t, fsp, in_ms=260, glow_at=0.6)
    if sub:
        cx.text(6, 0.36, None, 7, ox + pad, oy + pad + size + 10, "mono", sub_size, sub,
                colour=_mix(cx.cfg["ink"], cx.cfg["accent"], 0.35), glow=False, in_ms=300)
    at = it.get("at")
    if isinstance(at, (list, tuple)) and len(at) == 2:
        try:
            px, py = float(at[0]), float(at[1])
            ex, ey = (ox + w, oy + h / 2) if px > ox + w else (ox, oy + h / 2)
            ln = math.hypot(px - ex, py - ey)
            angd = math.degrees(math.atan2(-(py - ey), px - ex))
            cx.add(5, 0.3, None, f"\\an4\\pos({_r(ex)},{_r(ey)})\\org({_r(ex)},{_r(ey)})\\frz{angd:.2f}\\p1"
                                 f"\\1c{_c(col)}\\bord0\\shad0\\fad(0,320){_wipe(ex, ey - 3, ex + ln, ey + 3, 380)}",
                   _rect(ln, 2, 0, -1) + "{\\p0}")
            cx.add(5, 0.6, None, f"\\an5\\pos({_r(px)},{_r(py)})\\p1\\1a&HFF&\\3c{_c(cx.cfg['accent'])}\\bord3\\shad0"
                                 f"\\fad(160,320)", _ellipse(10, 10) + "{\\p0}")
        except (TypeError, ValueError):
            pass


def d_bar_line(it, cx: Ctx, P: Place):
    """letterbox_bar: whatever the device, a label living IN a scope bar is one quiet line — tracked capitals,
    an accent point between text and detail, opening its tracking as it fades up (cinema subtitle territory)."""
    kind, text, sub = it["kind"], it["text"], it["sub"]
    t = (_fig_text(text, cx.lang, cx.mv) if kind == "number" else text).upper()
    bar_h = (P.pic[1] if kind in ("place", "date") else H - P.pic[3]) or 120
    size = max(22.0, min(44.0, bar_h * 0.34))
    fsp = size * 0.22
    sub_t = sub.upper() if sub else ""
    dot = "  \u00b7  " if sub_t else ""
    w1 = cx.w(t, "cond", size, fsp)
    w2 = cx.w(dot + sub_t, "body", size * 0.78, fsp * 0.8) if sub_t else 0
    k = P.fit(w1 + w2, 1.0)
    size, fsp = size * k, fsp * k
    w1 = cx.w(t, "cond", size, fsp)
    w2 = cx.w(dot + sub_t, "body", size * 0.78, fsp * 0.8) if sub_t else 0
    w, h = w1 + w2, size
    ox, oy = P.x - w / 2, P.y - h / 2
    ft = cx.ft("cond", size, fsp * 0.6)
    cx.add(6, 0, None, f"\\an7\\pos({_r(ox)},{_r(oy)}){ft}\\1c{_c(cx.cfg['ink'])}{cx.core_glow(size)}\\fad(500,360)"
                       f"\\t(0,1200,0.4,\\fsp{_r(fsp)})", t)
    cx.glow_layers(1.2, None, 7, ox, oy, cx.ft("cond", size, fsp), size, t, out_ms=360)
    if sub_t:
        cx.add(6, 0.35, None, f"\\an7\\pos({_r(ox + w1)},{_r(oy + size * 0.11)}){cx.ft('body', size * 0.78, fsp * 0.8)}"
                              f"\\1c{_c(_mix(cx.cfg['ink'], cx.cfg['accent'], 0.45))}\\bord0\\shad0\\fad(500,360)",
               dot + sub_t)


RENDER = {
    "editorial_line": d_editorial_line, "condensed_label": d_condensed_label, "typewriter": d_typewriter,
    "terminal": d_terminal, "highlighter": d_highlighter, "giant_number": d_giant_number, "neon_line": d_neon_line,
    "kinetic_stack": d_kinetic_stack, "chyron": d_chyron, "dateline": d_dateline,
    "tracking_title": d_tracking_title, "focus_pull": d_focus_pull, "redaction": d_redaction,
    "split_flap": d_split_flap, "marker_underline": d_marker_underline, "bracket_callout": d_bracket_callout,
}
ROTATABLE = ("editorial_line", "condensed_label", "tracking_title", "dateline", "focus_pull", "typewriter")
MIN_DUR = {"giant_number": 3.2, "typewriter": 3.2, "terminal": 3.6, "split_flap": 3.2, "tracking_title": 3.6,
           "redaction": 3.8, "kinetic_stack": 3.4}


def hud_decor(cx: Ctx, P: Place):
    """hud_corners: thin corner ticks of the picture's safe area while a label is up."""
    sx0, sy0, sx1, sy1 = P.safe
    arm, th = 34, 2
    for x0, y0, dx, dy in ((sx0, sy0, 1, 1), (sx1, sy0, -1, 1), (sx0, sy1, 1, -1), (sx1, sy1, -1, -1)):
        d = _rect(arm * dx, th * dy) + " " + _rect(th * dx, arm * dy)
        cx.add(5, 0, None, f"\\an7\\pos({_r(x0)},{_r(y0)})\\p1\\1c{_c(cx.cfg['ink'])}\\1a{_a(0.55)}\\bord0\\shad0"
                           f"\\fad(260,320)", d + "{\\p0}")


def panel_decor(cx: Ctx, P: Place):
    """right_panel: a darkened column with a long feathered left edge behind the text (two soft layers: a wide
    gradient from 40 % of the frame and a deeper core under the column), the picture still reads through it."""
    x = P.x - 150
    cx.add(2, 0, None, f"\\an7\\pos({_r(x)},-80)\\p1\\1c&H000000&\\1a{_a(0.42)}\\bord0\\shad0\\blur110\\fad(480,420)",
           _rect(W - x + 160, H + 160) + "{\\p0}")
    x2 = P.x - 40
    cx.add(2, 0, None, f"\\an7\\pos({_r(x2)},-80)\\p1\\1c&H000000&\\1a{_a(0.3)}\\bord0\\shad0\\blur60\\fad(480,420)",
           _rect(W - x2 + 160, H + 160) + "{\\p0}")


# devices that bring their own bar / panel: no extra rule beside them in the right panel
_OWN_BAR = ("condensed_label", "chyron", "terminal", "bracket_callout", "split_flap", "highlighter", "kinetic_stack")


def panel_rule(cx: Ctx, P: Place):
    """right_panel: a thin accent rule beside the block only (as tall as the text), growing up from its foot."""
    if not P.block:
        return
    ox, oy, w, h = P.block
    rx = ox - 30
    cx.add(5, 0.12, None, f"\\an7\\pos({_r(rx)},{_r(oy + 4)})\\p1\\1c{_c(cx.cfg['accent'])}\\bord0\\shad0"
                          f"\\fad(200,320){_wipe(rx, oy + 4, rx + 3, oy + h - 4, 560, frm='bottom')}",
           _rect(3, max(10.0, h - 8)) + "{\\p0}")


def draw(it: dict, cfg: dict, lang: str = "English", mv=None, shot: dict = None, frame: str = None, bg=None,
         anchor: tuple = None) -> list:
    """The ASS events of ONE planned label (it: {a, b, kind, text, sub, device}); bg = (w, h, grey bytes) of the
    picture under it (legibility on bright footage), or None."""
    dev = RETIRED.get(it.get("device"), it.get("device"))         # a plan saved before a device was retired
    dev = dev if dev in RENDER else "editorial_line"
    kind = it.get("kind") if it.get("kind") in KINDS else "phrase"
    P = Place(cfg.get("placement"), kind, cfg, shot=shot, frame=frame)
    if P.rotate and dev not in ROTATABLE:
        P = Place("lower_left", kind, cfg, shot=shot, frame=frame)
    if anchor:                                  # (an, x, y): a callout set beside the point it names
        P.an, P.x, P.y = anchor
        P.rotate = P.panel = P.hud = P.in_bar = P.dim = False
        P.halign = {1: "left", 4: "left", 7: "left", 2: "center", 5: "center", 8: "center"}.get(P.an, "right")
    cx = Ctx(cfg, float(it["a"]), float(it["b"]), lang, mv, seed=f"{it.get('text')}|{it.get('a')}", bg=bg)
    if P.rotate:
        cx.rot = (P.x, P.y, P.rot_cw)
    if P.hud:
        hud_decor(cx, P)
    if P.panel:
        panel_decor(cx, P)
    (d_bar_line if P.in_bar else RENDER[dev])(it, cx, P)
    if P.panel and dev not in _OWN_BAR:
        panel_rule(cx, P)
    if cx.typed:                                # the real typing clock, for the key clicks (marks)
        it["_type"] = [list(s) for s in cx.typed]
    return cx.ev


# ── planning: which labels, when, with which device ─────────────────────────────────────────────────────────────
def _norm_words(s: str) -> list:
    return re.findall(r"[^\W_]+", str(s or "").casefold())


def _srt_cues(job: Path) -> list:
    f = Path(job) / "subs.srt"
    try:
        raw = f.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for blk in re.split(r"\n\s*\n", raw.strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", blk)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        txt = " ".join(ln for ln in blk.splitlines() if "-->" not in ln and not ln.strip().isdigit())
        out.append((a, b, txt))
    return out


def _retyped(text: str, a: float, b: float, cues: list) -> bool:
    """A phrase of 3+ words that the narration says word for word around it = narration retyped on screen."""
    words = _norm_words(text)
    if len(words) < 3 or not cues:
        return False
    near = " ".join(" ".join(_norm_words(t)) for s, e, t in cues if s < b + 4 and e > a - 4)
    return f" {' '.join(words)} " in f" {near} "


def _fits(dev: str, kind: str, text: str) -> bool:
    if kind not in FITS.get(dev, ()):
        return False
    if len(text) > MAX_CHARS.get(dev, 60):
        return False
    if dev == "giant_number" and not re.search(r"\d", text):
        return False
    if dev == "kinetic_stack" and (len(text.split()) < 3 or len(text) < 14):
        return False                                # a stack needs a build-up and a punch
    if dev == "redaction" and not _redaction_ok(text, kind):
        return False                                # never redacts the whole label
    if dev == "split_flap" and len(re.sub(r"\s", "", text)) < 3:
        return False
    return True


def plan_items(items: list, cfg: dict, mute: list, cues: list = None) -> list:
    """The labels textfx draws: [{a, b, kind, text, sub, device, idx}] after mute windows, overlap, density
    (<= per_min a minute, <= 1 phrase per phrase_every_s), narration-retyped phrases and device rates."""
    out, starts, last_end = [], [], -9.0
    last_phrase = -1e9
    used: dict = {}
    last_used: dict = {}
    cues = cues or []
    rows = []
    for k, it in enumerate(items or []):
        if not isinstance(it, dict):
            continue
        try:
            t = float(it.get("t") or 0)
        except (TypeError, ValueError):
            continue
        rows.append((t, k, it))
    for t, k, it in sorted(rows, key=lambda r: (r[0], r[1])):
        kind = str(it.get("style") or "phrase")
        kind = kind if kind in KINDS else "phrase"
        text, sub = _esc(it.get("text")), _esc(it.get("sub"))
        if not text:
            continue
        a = max(0.0, t - 0.1)
        try:
            dur = max(2.2, min(4.5, float(it.get("dur") or 3.6)))
        except (TypeError, ValueError):
            dur = 3.6
        # the device first: some need longer to read (typing, counting)
        dev = None
        order = (cfg["hero"], cfg["label"]) if kind in HERO_KINDS else (cfg["label"], cfg["hero"])
        for s in cfg.get("signature") or []:
            d = s["device"]
            if (_fits(d, kind, text) and used.get(d, 0) < s["max"]
                    and a - last_used.get(d, -1e9) >= s["min_gap_s"]):
                dev = d
                break
        if dev is None:
            for d in order:
                if _fits(d, kind, text) and a - last_used.get(d, -1e9) >= MIN_GAP.get(d, 0.0):
                    dev = d
                    break
        if dev is None:
            alt = cfg["label"] if _fits(cfg["label"], kind, text) else "editorial_line"
            dev = alt if alt in RENDER else "editorial_line"
        dur = max(dur, MIN_DUR.get(dev, 0.0))
        if dev in ("typewriter", "terminal"):
            dur = max(dur, min(5.5, 1.8 + (len(text) + len(sub)) * 0.035))
        b = a + dur
        if a < last_end + 0.25:
            continue
        if any(a < e_ + 0.3 and b > s_ - 0.3 for s_, e_ in mute):
            continue
        if len([s for s in starts if s > a - 60.0]) >= cfg["per_min"]:
            continue
        if kind == "phrase":
            if a - last_phrase < cfg["phrase_every_s"]:
                continue
            if _retyped(text, a, b, cues):
                continue
        out.append({"a": round(a, 3), "b": round(b, 3), "kind": kind, "text": text, "sub": sub, "device": dev,
                    "idx": k, "at": it.get("at")})
        starts.append(a)
        last_end = b
        used[dev] = used.get(dev, 0) + 1
        last_used[dev] = a
        if kind == "phrase":
            last_phrase = a
    return out


def _plan_spans(job: Path) -> list:
    """[(start, end, plan index, path)] of the timeline."""
    try:
        plan = json.loads((Path(job) / "plan.json").read_text(encoding="utf-8"))
        plan = plan if isinstance(plan, list) else plan.get("plan", [])
    except (OSError, ValueError, AttributeError):
        return []
    spans, t = [], 0.0
    for i, e in enumerate(plan):
        try:
            d = float(e[3])
        except (TypeError, ValueError, IndexError):
            break
        spans.append((t, t + d, i, str(e[1])))
        t += d
    return spans


def _mmss(s) -> float:
    try:
        if isinstance(s, (int, float)):
            return float(s)
        p = str(s).split(":")
        return float(p[0]) * 60 + float(p[1]) if len(p) == 2 else float(p[0])
    except (TypeError, ValueError):
        return -1.0


def _shot_logs(job: Path) -> dict:
    """{clip file name: {"logo": corner, "text": none|small|lower_third|large, "subs": bool}} from the shot logs."""
    job = Path(job)
    try:
        rows = json.loads((job / "youtube" / "clips.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    cats: dict = {}
    out = {}
    for r in rows if isinstance(rows, list) else []:
        try:
            vid, s0, s1 = str(r.get("video") or ""), float(r.get("start") or 0), float(r.get("end") or 0)
            name = Path(str(r.get("path"))).name
        except (TypeError, ValueError):
            continue
        if not vid or not name:
            continue
        if vid not in cats:
            try:
                cats[vid] = (json.loads((job / "youtube" / "catalog" / f"{vid}.json").read_text(encoding="utf-8"))
                             .get("shots") or [])
            except (OSError, ValueError, AttributeError):
                cats[vid] = []
        best, ov = None, 0.0
        for s in cats[vid]:
            a_, b_ = _mmss(s.get("start")), _mmss(s.get("end"))
            o = min(b_, s1) - max(a_, s0)
            if o > ov:
                best, ov = s, o
        if best:
            subs = str(best.get("subs")).strip().lower() in ("true", "yes", "1")
            out[name] = {"logo": str(best.get("logo") or "").lower(), "text": str(best.get("text") or "none").lower(),
                         "subs": subs}
    return out


def _fx_frames(job: Path) -> dict:
    """{plan index: fx frame id} from devices' job/fx_plan.json (the frame a footage slot is shown in)."""
    try:
        fxp = json.loads((Path(job) / "fx_plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for k, v in (fxp.items() if isinstance(fxp, dict) else []):
        if isinstance(v, dict) and v.get("frame"):
            try:
                out[int(k)] = str(v["frame"])
            except (TypeError, ValueError):
                continue
    return out


def _busy(lines: list) -> list:
    """[(a, b)] of a list of ASS Dialogue lines (cinema's year cards / quotes keep their own seconds)."""
    out = []
    for ln in lines or []:
        m = re.match(r"Dialogue:\s*\d+,(\d+):(\d+):([\d.]+),(\d+):(\d+):([\d.]+),", str(ln))
        if m:
            g = m.groups()
            out.append((int(g[0]) * 3600 + int(g[1]) * 60 + float(g[2]), int(g[3]) * 3600 + int(g[4]) * 60 + float(g[5])))
    out.sort()
    merged = []
    for a, b in out:
        if merged and a <= merged[-1][1] + 0.05:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


STYLE_LINES = ["Style: Tfx,Roboto Condensed,60,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1"]


_BG_W, _BG_H = 64, 36
_BG_CACHE: dict = {}
_BG_BUDGET_S = 45.0          # all legibility seeks of one final mux together (~0.1-0.3 s each on a healthy disk)


def bg_thumbs(job: Path, plan: list) -> dict:
    """{idx: (w, h, grey bytes)} — a 64x36 grey frame of the finished picture (job/_visual.mp4) one second into
    each label, so a label over a white page or snow gets a deeper backing. One small ffmpeg seek per label;
    nothing (and today's fixed backing) when the picture is not there."""
    vis = Path(job) / "_visual.mp4"
    if not vis.exists() or not plan:
        return {}
    import subprocess
    try:
        st = vis.stat()
        key0 = f"{vis}|{st.st_mtime_ns}|{st.st_size}"
    except OSError:
        return {}
    import time
    out = {}
    t_start = time.monotonic()
    for it in plan:
        t = float(it["a"]) + min(1.2, (float(it["b"]) - float(it["a"])) / 2)
        key = f"{key0}|{t:.2f}"
        if key not in _BG_CACHE:
            # a stalled disk (the Mac's I/O-timeout case) must not hold the final mux: 8 s a seek, 45 s in all,
            # and the first seek that times out ends the measuring (the rest keep today's fixed backing)
            if time.monotonic() - t_start > _BG_BUDGET_S:
                break
            try:
                r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(vis), "-frames:v", "1",
                                    "-vf", f"scale={_BG_W}:{_BG_H}:flags=area,format=gray", "-f", "rawvideo", "-"],
                                   capture_output=True, timeout=8)
                data = r.stdout if r.returncode == 0 else b""
            except subprocess.TimeoutExpired:
                break
            except Exception:                               # noqa: BLE001 - fixed backing then
                data = b""
            _BG_CACHE[key] = data if len(data) == _BG_W * _BG_H else None
        if _BG_CACHE[key]:
            out[it.get("idx")] = (_BG_W, _BG_H, _BG_CACHE[key])
    return out


def render_plan(plan: list, cfg: dict, job: Path = None, lang: str = "English", mv=None, bgs: dict = None) -> list:
    """Events of every planned label, each placed with the shot log + fx frame of the footage under it."""
    shots = _shot_logs(job) if job else {}
    frames = _fx_frames(job) if job else {}
    spans = _plan_spans(job) if job else []
    events = []
    for it in plan:
        mid = (float(it["a"]) + float(it["b"])) / 2
        under = next((s for s in spans if s[0] <= mid < s[1]), None)
        shot = shots.get(Path(under[3]).name) if under else None
        frame = frames.get(under[2]) if under else None
        try:
            events += draw(it, cfg, lang, mv, shot=shot, frame=frame or cfg.get("frame"),
                           bg=(bgs or {}).get(it.get("idx")))
        except Exception as e:                              # noqa: BLE001 - one bad label never costs the rest
            it["error"] = f"{type(e).__name__}: {e}"
    return events


def _overlays_sig(job: Path) -> str:
    """md5 of job/overlays.json ("" when missing): textfx_plan.json is trusted only while it matches."""
    try:
        return hashlib.md5((Path(job) / "overlays.json").read_bytes()).hexdigest()
    except OSError:
        return ""


_LAST_PLAN: dict = {}      # str(job) -> (overlays sig, plan) of the labels() call of this process (ass() reads it)


def _write_plan(job: Path, style: str, cfg: dict, plan: list) -> None:
    sig = _overlays_sig(job)
    _LAST_PLAN[str(Path(job))] = (sig, plan)
    try:
        f = Path(job) / "textfx_plan.json"
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(
            {"v": VERSION, "style": style, "src": sig,
             "cfg": {k: cfg[k] for k in ("hero", "label", "placement", "glow")},
             "labels": plan}, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
    except (OSError, TypeError, ValueError):
        pass


def _saved_plan(job: Path, style: str):
    """The labels of job/textfx_plan.json when it was written for this style AND the current overlays.json (the
    label check and cinema's windows are in it); None when missing or stale."""
    try:
        rec = json.loads((Path(job) / "textfx_plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict) or rec.get("style") != style:
        return None
    sig = _overlays_sig(job)
    if not sig or rec.get("src") != sig:
        return None
    labels_ = rec.get("labels")
    return labels_ if isinstance(labels_, list) else None


def _label_check_cached(job: Path, items: list, mute: list) -> list:
    """overlays.json items minus the names / places make_video._label_check already turned down (label_check.json,
    same key) — no vision call here; unchecked labels stay (pure)."""
    job = Path(job)
    try:
        cache = json.loads((job / "label_check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return items
    if not isinstance(cache, dict) or not cache:
        return items
    spans = [(a, b, Path(p).name) for a, b, _i, p in _plan_spans(job)]
    out = []
    for it in items:
        if isinstance(it, dict) and str(it.get("style") or "") in ("name", "place") and str(it.get("text") or "").strip():
            try:
                a = max(0.0, float(it.get("t") or 0) - 0.1)
                b = a + max(2.2, min(4.5, float(it.get("dur") or 3.6)))
            except (TypeError, ValueError):
                out.append(it)
                continue
            mid = (a + b) / 2.0
            under = next((s for s in spans if s[0] <= mid < s[1]), None)
            at = (max(a, under[0]) + min(b, under[1])) / 2.0 if under else mid
            key = f"{it.get('style')}|{it.get('text')}|{it.get('sub') or ''}|{at:.2f}|{under[2] if under else ''}"
            v = cache.get(key)
            if isinstance(v, dict) and v.get("fits") != "yes":
                continue
        out.append(it)
    return out


LABEL_MIN_S = 1.2                          # a name label shorter than this once fitted to its picture is not drawn


def labels_on_their_picture(job, items: list, mv=None) -> list:
    """R11 (Robin 10-16: the label "KIM JO-ČONG" faded out over the next shot, a photo of Kim Čong-il): a NAME label
    ends where the picture it sits on ends — a label that would run into the next slot (another picture) is cut to
    its own slot's end; one left shorter than LABEL_MIN_S is not drawn. Other labels pass as they are."""
    spans = _plan_spans(Path(job))
    if not spans:
        return items
    out = []
    for it in items:
        if not isinstance(it, dict) or str(it.get("style") or "") != "name":
            out.append(it)
            continue
        try:
            a = float(it.get("t") or 0)
            d = float(it.get("dur") or 3.6)
        except (TypeError, ValueError):
            out.append(it)
            continue
        under = next((sp for sp in spans if sp[0] <= a + 0.05 < sp[1]), None)
        if under is None or a + d <= under[1] + 0.15:
            out.append(it)
            continue
        nd = round(under[1] - a - 0.1, 3)
        if nd < LABEL_MIN_S:
            if mv is not None:
                mv.log(f"textfx: label {it.get('text')!r} not drawn — its picture is on screen only {under[1] - a:.1f} s")
            continue
        out.append(dict(it, dur=nd))
        if mv is not None:
            mv.log(f"textfx: label {it.get('text')!r} ends with its picture ({d:.1f} -> {nd:.1f} s)")
    return out


def spoken_labels(job, items: list, mv=None) -> list:
    """R11 (Robin 10-16, 'Armáda…' 2:26: the label "KIM YO-JONG" in a Czech film whose narrator says "Kim Jo-čong"):
    a name / place label whose words the narration never says takes the narrator's own spelling of that person
    (xedit.assets.same_person over the script's name runs, the label's case kept); with no spoken match it is not
    drawn. Other labels pass as they are."""
    import re as _re
    from xedit import director as D
    from xedit import assets as A
    try:
        script = (Path(job) / "script.txt").read_text(encoding="utf-8")
    except OSError:
        return items
    spoken = D.spoken_set(script)
    names = []
    for m in _re.finditer(r"(?:[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][\wÀ-ž]*(?:-[\wÀ-ž]+)*)(?:\s+[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][\wÀ-ž]*(?:-[\wÀ-ž]+)*)+",
                          script):
        n = m.group(0).strip()
        if n not in names:
            names.append(n)
    out = []
    for it in items:
        if not isinstance(it, dict) or str(it.get("style") or "") not in ("name", "place"):
            out.append(it)
            continue
        txt = str(it.get("text") or "").strip()
        if not txt or not D.unspoken(txt, spoken):
            out.append(it)
            continue
        hit = next((n for n in names if A.same_person(txt, n)), None) if str(it.get("style")) == "name" else None
        if hit:
            new = hit.upper() if txt.isupper() else hit
            out.append(dict(it, text=new))
            if mv is not None:
                mv.log(f"textfx: label {txt!r} -> {new!r} (the narrator's own spelling)")
        elif mv is not None:
            mv.log(f"textfx: label {txt!r} not drawn — the narration never says it")
    return out


def labels(mv, job, mute, style, items):
    """(style lines, event lines) of a textfx look's labels; cinema's extras merged, mute windows kept."""
    job = Path(job)
    try:
        lang = mv._job_language(job, style)
    except Exception:                                       # noqa: BLE001
        lang = "English"
    pr = _lookreg("pairings")
    cfg = config(style, mv, pr.lang_code(lang) if pr is not None else None)
    if cfg is None:
        raise ValueError("no look.textfx")
    items = list(items or [])
    styles, events, handled = [], [], set()
    try:
        cin = Path(getattr(mv, "HERE", HERE)) / "cinema.py"
        if cin.exists():
            import cinema
            c_styles, c_events, handled = cinema.ass_extra(mv, job, style, list(mute or []), items)
            styles += list(c_styles)
            events += list(c_events)
    except Exception as e:                                  # noqa: BLE001 - cinema's extras are optional
        try:
            mv.log(f"textfx: cinema extras skipped — {type(e).__name__}: {str(e)[:100]}")
        except Exception:                                   # noqa: BLE001
            pass
        handled = set()
    rest = [x for k, x in enumerate(items) if k not in (handled or set())]
    try:                                   # R11: a name label ends with the picture it names (never over the next
        rest = labels_on_their_picture(job, rest, mv)   # person: Armáda 2:30, "KIM JO-ČONG" over Kim Čong-il)
    except Exception as e:                 # noqa: BLE001 - the labels as planned
        try:
            mv.log(f"textfx: label/picture fit skipped — {type(e).__name__}: {str(e)[:100]}")
        except Exception:                  # noqa: BLE001
            pass
    try:                                   # R11: a name / place label reads as the narrator SAYS it
        rest = spoken_labels(job, rest, mv)
    except Exception as e:                 # noqa: BLE001 - the labels as planned
        try:
            mv.log(f"textfx: spoken-name check skipped — {type(e).__name__}: {str(e)[:100]}")
        except Exception:                  # noqa: BLE001
            pass
    keep_free = list(mute or []) + _busy(events)
    plan = plan_items(rest, cfg, keep_free, _srt_cues(job))
    ev = render_plan(plan, cfg, job, lang, mv, bg_thumbs(job, plan))
    _write_plan(job, style, cfg, plan)
    try:
        devs = {}
        for p in plan:
            devs[p["device"]] = devs.get(p["device"], 0) + 1
        mv.log(f"textfx: {len(plan)} of {len(rest)} label(s) drawn ({', '.join(f'{k} {v}' for k, v in devs.items())})"
               f" · {cfg['placement']} · glow {cfg['glow']['family']}")
    except Exception:                                       # noqa: BLE001
        pass
    return styles + STYLE_LINES, events + ev


# ── extra events: freeze-frame callouts a footage device asked for ──────────────────────────────────────────────
def ass(job, mute, style) -> list:
    """Callouts from job/fx_plan.json: a slot whose fx carries {"callout": {"text", "sub", "x", "y", "at", "dur"}}
    gets a bracket callout (pointing at x, y when given) while its freeze holds."""
    job = Path(job)
    try:
        fxp = json.loads((job / "fx_plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(fxp, dict):
        return []
    spans = {i: (a, b) for a, b, i, _p in _plan_spans(job)}
    mv = _find_mv()
    lang = "English"
    try:
        lang = mv._job_language(job, style) if mv is not None else lang
    except Exception:                                       # noqa: BLE001
        pass
    pr = _lookreg("pairings")
    cfg = config(style, mv, pr.lang_code(lang) if pr is not None else None) or normalise(
        {"hero": "bracket_callout", "label": "bracket_callout"}, _style_dict(style).get("look") or {})
    # the labels labels() drew a moment ago in this mux (same process, same overlays.json): a callout never joins
    # a label on screen (label + callout + captions would be three text layers)
    sig, drawn = _LAST_PLAN.get(str(job), ("", []))
    busy = [(float(p["a"]) - 0.3, float(p["b"]) + 0.3) for p in (drawn if sig and sig == _overlays_sig(job) else [])
            if isinstance(p, dict)]
    out = []
    for k, fx in fxp.items():
        co = fx.get("callout") if isinstance(fx, dict) else None
        if not isinstance(co, dict) or not str(co.get("text") or "").strip():
            continue
        try:
            a0, b0 = spans[int(k)]
            a = a0 + float(co.get("at") or 0.2)
            b = min(b0, a + float(co.get("dur") or 2.6))
        except (KeyError, TypeError, ValueError):
            continue
        if b - a < 0.8 or any(a < e_ and b > s_ for s_, e_ in list(mute or []) + busy):
            continue
        it = {"a": a, "b": b, "kind": str(co.get("kind") or "name"), "text": _esc(co.get("text")),
              "sub": _esc(co.get("sub")), "device": "bracket_callout"}
        anchor = None
        try:
            if co.get("x") is not None and co.get("y") is not None:
                px, py = float(co["x"]), float(co["y"])
                it["at"] = [px, py]
                anchor = (6, px - 90, py) if px > W / 2 else (4, px + 90, py)
        except (TypeError, ValueError):
            anchor = None
        try:
            out += draw(it, cfg, lang, mv, anchor=anchor)
            busy.append((a, b))
        except Exception:                                   # noqa: BLE001
            continue
    return (STYLE_LINES + out) if out else []


# ── sound marks ────────────────────────────────────────────────────────────────────────────────────────────────
def _sound_ok(name: str) -> bool:
    sfx = sys.modules.get("sfx")
    bank = getattr(sfx, "BANK", None) if sfx is not None else None
    if isinstance(bank, dict) and name in bank:
        return True
    return name in _EXISTING_SOUNDS


def _marks_of(p: dict) -> list:
    dev, a = p.get("device"), float(p.get("a") or 0)
    spec = SOUND.get(dev)
    out = []
    if spec == "typing" or dev == "redaction":
        segs = p.get("_type")
        if not (isinstance(segs, list) and segs):  # no recorded clock (plan from overlays.json): the devices' defaults
            n = int(p.get("_typed") or len(str(p.get("text") or "")) + len(str(p.get("sub") or "")))
            if dev == "redaction":
                n = len(str(p.get("text") or ""))
            t0 = {"terminal": 0.25, "dateline": 0.15, "redaction": 0.12}.get(dev, 0.05)
            per = max(0.018, min(0.06, 1.0 / {"terminal": 26.0, "dateline": 38.0, "redaction": 24.0}.get(dev, 28.0)))
            if n * per > 1.6:
                per = 1.6 / max(1, n)
            segs = [[t0, per, n]]
        left = 14                                   # at most 14 key clicks a label
        for seg in segs:
            try:
                t0, per, n = float(seg[0]), float(seg[1]), int(seg[2])
            except (TypeError, ValueError, IndexError):
                continue
            for k in range(0, n, 3):
                if left <= 0:
                    break
                out.append((round(a + t0 + k * per, 3), "typekey", -21.0))
                left -= 1
    elif spec == "flaps":
        clicks = p.get("_clicks")
        if not isinstance(clicks, list):
            n = len(str(p.get("text") or ""))
            clicks = [0.12 + k * 0.05 for k in range(0, min(n, 18), 3)]
        for off in clicks[:12]:
            try:
                out.append((round(a + float(off), 3), "click", -24.0))
            except (TypeError, ValueError):
                continue
    if isinstance(spec, list):
        for off, names, db in spec:
            if dev == "redaction" and p.get("_lift") is not None:
                off = float(p["_lift"]) + 0.05          # the bar slides off when the line is done
            nm = next((x for x in names if _sound_ok(x)), None)
            if nm:
                out.append((round(a + off, 3), nm, db))
    return out


def _plan_for(job: Path, style: str, cfg: dict) -> list:
    """The labels textfx draws (or will draw) for this job: textfx_plan.json when it matches the current
    overlays.json; else (sound design runs BEFORE the final mux on a first run) a plan from overlays.json minus the
    names / places label_check.json already turned down, with the graphics windows muted, each label laid out once
    (no picture, no I/O beyond reading) so its typing / flap clock is known. Cinema's year cards and tracked names
    are not known yet then (their windows need vision tracking) — the next run reads the saved plan."""
    plan = _saved_plan(job, style)
    if plan is not None:
        return plan
    try:
        items = json.loads((job / "overlays.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    mv = _find_mv()
    mute = []
    if mv is not None and hasattr(mv, "_mutes_captions"):
        try:
            plan_rows = json.loads((job / "plan.json").read_text(encoding="utf-8"))
            plan_rows = plan_rows if isinstance(plan_rows, list) else plan_rows.get("plan", [])
            t = 0.0
            for e in plan_rows:
                d = float(e[3])
                if mv._mutes_captions(e, False):
                    mute.append((t, t + d))
                t += d
        except Exception:                                   # noqa: BLE001
            mute = []
    items = _label_check_cached(job, items if isinstance(items, list) else [], mute)
    plan = plan_items(items, cfg, mute, _srt_cues(job))
    lang = "English"
    try:
        lang = mv._job_language(job, style) if mv is not None else lang
    except Exception:                                       # noqa: BLE001
        pass
    for it in plan:
        try:
            draw(it, cfg, lang, mv)
        except Exception:                                   # noqa: BLE001 - default clocks then
            continue
    return plan


def marks(job, style) -> list:
    """[(t, sound, dB)] the drawn text devices want (pure: from the saved plan, else _plan_for's fallback)."""
    job = Path(job)
    cfg = config(style)
    if cfg is None:
        return []
    out = []
    for p in _plan_for(job, style, cfg) or []:
        if isinstance(p, dict):
            try:
                out += _marks_of(p)
            except (TypeError, ValueError):
                continue
    return sorted(out)


def caption_mutes(job, style) -> list:
    """[(a, b)] while a hero text device holds the frame (full-bleed or centre stacks/figures): mute captions."""
    job = Path(job)
    cfg = config(style)
    if cfg is None:
        return []
    out = []
    for p in _plan_for(job, style, cfg) or []:
        if not isinstance(p, dict):
            continue
        hero = p.get("device") in ("giant_number", "kinetic_stack", "tracking_title", "neon_line")
        if (cfg["placement"] == "full_bleed" and p.get("kind") in ("number", "phrase")) or (
                hero and cfg["placement"] in ("centre_small", "full_bleed")):
            out.append((float(p["a"]), float(p["b"])))
    return out


# ── captions: the per-mode keys of a caption system + position ──────────────────────────────────────────────────
_ENGINE_MODES: list = []


def engine_caption_modes() -> tuple:
    """The caption modes make_video._build_burn_ass really branches on, read once from its source (the kit-mode
    tuple + the `== "scripture"` branch); KIT_MODES when the source cannot be read. "line" (no mode) and "off"
    (captions.off) are always valid on top."""
    if not _ENGINE_MODES:
        modes = set()
        try:
            src = (HERE / "make_video.py").read_text(encoding="utf-8")
            i = src.find("def _build_burn_ass(")
            body = src[i:i + 8000] if i >= 0 else ""
            for m in re.finditer(r'cap\.get\("mode"\) or ""\)\.lower\(\)\s*(?:in\s*\(([^)]*)\)|==\s*"([a-z_]+)")', body):
                if m.group(1):
                    modes.update(re.findall(r'"([a-z_]+)"', m.group(1)))
                if m.group(2):
                    modes.add(m.group(2))
        except OSError:
            modes = set()
        _ENGINE_MODES.extend(sorted(modes) if modes else KIT_MODES)
    return tuple(_ENGINE_MODES)


_CAP_SIZES = {"line": (44, 88, 0), "cluster": (34, 60, 46), "typewriter": (30, 56, 42), "shout": (60, 110, 84),
              "pop": (54, 96, 72), "comic": (50, 90, 66), "pill": (40, 64, 50), "stack": (44, 72, 56),
              "scripture": (44, 80, 66)}      # (min, max, default) px per caption mode


def caption_keys(mode, pos, size, frame: str = "full") -> dict:
    """look.captions keys for caption system `mode` at `pos` and size (px). The mode is validated against the engine's
    own list; an unknown one becomes the default line captions (make_video would render an unknown kit mode as
    'comic'). frame = the fx frame (lookreg.common.SAFE_AREA).
    Robin 2026-10-04 ("a subtitles dávej dolů bro vždycky"): captions ALWAYS sit at the bottom. Every pos (bottom,
    lower_third, center, top, …) resolves to the bottom band of the frame's picture (bottom_pos); only "in_bar"
    (cinema subtitles inside a scope bar) is kept, for a one-line mode whose block fits the bar. center_subtitles is
    never returned any more."""
    mode = str(mode or "line").strip().lower()
    if mode in ("default", "karaoke", "karaoke_line", "plain", ""):
        mode = "line"
    if mode in ("none",):
        mode = "off"
    if mode not in ("line", "off") and mode not in engine_caption_modes():
        mode = "line"                               # never a name _build_burn_ass does not know
    if mode not in CAPTION_MODES:
        return {"mode": mode}                       # an engine mode with its own keys (scripture = veil.captions)
    in_bar = str(pos or "").strip().lower().replace("-", "_") in ("in_bar", "bar")   # any other pos: bottom
    if mode == "off":
        return {"off": True}
    try:
        size = int(size or 0)
    except (TypeError, ValueError):
        size = 0
    lim = _CAP_SIZES[mode]
    given = size > 0
    if mode == "line" and not given:
        size = 73                                   # make_video's SUB_SIZE_PX (no key written)
    else:
        size = max(lim[0], min(lim[1], size or lim[2]))
    out = {"size": size} if (mode != "line" or given) else {}
    if mode != "line":
        out["mode"] = mode
    out.update(bottom_pos(mode, size, frame, in_bar))
    out, _moved = caption_lock(out, frame)          # a size the band cannot hold steps down (big typewriter, narrow frame)
    return out


# ── captions always at the bottom (Robin 2026-10-04: "a subtitles dávej dolů bro vždycky") ─────────────────────
# Every AUTO look (its genome, a genkit look_overrides.json, an older saved auto_style.json) reaches the engine with
# its captions in the BOTTOM BAND of its fx frame's picture (lookreg.common.SAFE_AREA): autostyle runs lock_look() in
# build, after the genkit overrides and in register. Channel style files are not touched (zimna-wojna's typewriter,
# kinetic's side stack keep their places) and make_video's caption builders are unchanged. caption_geom mirrors
# make_video._build_burn_ass(_kit) and its defaults (line margin_v 96, kit margin_v 120, typewriter top 96, cluster top
# 300, pop y 720, stack y 540, veil y 978); libass draws one line = the font size in px.
BAND_LOW = 0.78         # a caption block's centre sits in the lowest 22 % of the picture
BAND_GAP = 0.13         # a bottom-anchored block ends inside the lowest 13 % of the picture (a lower third: 18-21 %)
BAND_EDGE = 8           # the TALLEST block of a mode still ends this far inside the 1080 frame
BAND_INSET = 60         # a typical block of a top / middle anchored mode ends this far above the picture's bottom
TW_CHARS = 48           # a bottom typewriter wraps at >= 48 chars: every measured cue then fits 4 lines
_POS_KEYS = {"line": ("margin_v",), "shout": ("margin_v",), "comic": ("margin_v",), "pill": ("margin_v",),
             "pop": ("y",), "stack": ("y", "bottom_y"), "typewriter": ("top", "bottom_y"), "cluster": ("top",),
             "scripture": ("y",)}
_SIDE_X = {"typewriter": (120, None), "cluster": (260, 1660), "stack": (150, 1770)}   # make_video's left_x / right_x


def _pic(frame) -> tuple:
    """(x0, y0, x1, y1) of the picture of fx frame `frame` (the whole 1920x1080 for an unknown one)."""
    return _safe(str(frame or "full"))[1]


def _tw_rows(chars) -> int:
    """The most lines one typewriter caption cue wraps to at `chars` a line (measured 2026-10-04 on 575 SRT cues of
    14 jobs: 48 chars -> 4 lines at most, 42 -> 5, 36 -> 6, 26 -> 8)."""
    c = int(chars or 26)
    return 4 if c >= 48 else 5 if c >= 42 else 6 if c >= 36 else 8


def _cap_mode(cap: dict) -> str:
    m = str((cap or {}).get("mode") or "").strip().lower()
    return m if m in KIT_MODES or m == "scripture" else "line"    # make_video: any other mode is the default line


def caption_geom(cap: dict, center: bool = False):
    """Where make_video draws this look.captions dict (estimated): {"mode", "size", "top", "bottom" (a typical block),
    "worst" (the bottom of the tallest block), "anchor": "bottom"|"middle"|"top"}; None for captions off.
    center = look.center_subtitles (line captions mid-frame)."""
    cap = cap if isinstance(cap, dict) else {}
    if cap.get("off"):
        return None
    mode = _cap_mode(cap)

    def num(k, d):
        try:
            return float(cap.get(k) or d)
        except (TypeError, ValueError):
            return float(d)
    if mode == "line":
        s = num("size", 68 if center else 73)
        if center:
            top, bot, worst, anchor = 540 - s / 2, 540 + s / 2, 540 + s / 2, "middle"
        else:
            bot = H - num("margin_v", 96)
            top, worst, anchor = bot - s, bot, "bottom"
        return {"mode": mode, "size": s, "top": top, "bottom": bot, "worst": worst, "anchor": anchor}
    s = num("size", _CAP_SIZES[mode][2] if mode == "scripture" else 56)
    anchor = "bottom"
    if mode in ("shout", "comic"):
        bot = H - num("margin_v", 120)
        top, worst = bot - s, bot
    elif mode == "pill":
        bot = H - num("margin_v", 120)
        top, worst = bot - (int(s * 1.28) + 2 * int(s * 0.26)), bot
    elif mode == "scripture":
        bot = num("y", 978)
        top, worst = bot - s, bot
    elif mode == "pop":                             # one line centred on y, a 16 px border + 18 px blur glow
        y = num("y", 720)
        top, bot, anchor = y - s / 2 - 20, y + s / 2 + 20, "middle"
        worst = bot
    elif mode == "typewriter":                      # the box reaches size/4.5 past the letters
        ol, rows = s / 4.5, _tw_rows(cap.get("line_chars"))
        if cap.get("bottom_y"):                     # bottom-left anchored (opt-in): the block grows UP
            y = num("bottom_y", 1000)
            top, bot, worst, anchor = y - s - ol, y + ol, y + ol, "bottom"
            return {"mode": mode, "size": s, "top": top, "bottom": bot, "worst": worst, "anchor": anchor,
                    "worst_top": y - rows * s - ol}
        y = num("top", 96)                          # top-left anchored: the block grows DOWN
        top, bot, anchor = y - ol, y + s + ol, "top"
        worst = y + rows * s + ol
    elif mode == "cluster":                         # top anchored, 2 rows typical, 4 at most
        y = num("top", 300)
        top, bot, worst, anchor = y, y + 2 * s, y + 4 * s + s / 8, "top"
    else:                                           # stack: 2-5 rows, the key word's row 1.4x
        rows = 5 if int(cap.get("line_chars") or 16) <= 16 else 4
        if cap.get("bottom_y"):                     # bottom anchored (opt-in): the block grows UP
            y = num("bottom_y", 1000)
            return {"mode": mode, "size": s, "top": y - 2.4 * s, "bottom": y + s / 10, "worst": y + s / 10,
                    "anchor": "bottom", "worst_top": y - (rows + 0.4) * s}
        y = num("y", 540)                           # middle anchored
        top, bot, worst, anchor = y - 1.2 * s, y + 1.2 * s, y + (rows + 0.4) * s / 2, "middle"
        return {"mode": mode, "size": s, "top": top, "bottom": bot, "worst": worst, "anchor": anchor,
                "worst_top": y - (rows + 0.4) * s / 2}
    return {"mode": mode, "size": s, "top": top, "bottom": bot, "worst": worst, "anchor": anchor}


def caption_in_band(cap: dict, frame: str = "full", center: bool = False) -> tuple:
    """(True, "") when this look.captions dict sits in the bottom band of `frame`'s picture, else (False, why): the
    block's centre in the lowest 22 % of the picture, a bottom-anchored block ending in its lowest 13 %, a typical
    block inside the picture and the tallest one inside the frame — or the whole block inside a bottom bar."""
    g = caption_geom(cap, center)
    if g is None:
        return True, ""
    x0, y0, x1, y1 = _pic(frame)
    ph = y1 - y0
    top, bot, worst = g["top"], g["bottom"], g["worst"]
    if worst > H - BAND_EDGE:
        return False, f"its tallest block ends at y {worst:.0f}, off the frame"
    if y1 < H - 1 and top >= y1 - 2:
        return True, ""                             # inside the bottom bar of a scope / gate frame
    if bot > y1:
        return False, f"it straddles the picture's bottom edge (y {top:.0f}-{bot:.0f}, picture ends at {y1:.0f})"
    c = (top + bot) / 2
    if c < y0 + BAND_LOW * ph:
        return False, f"its centre sits at {100 * (c - y0) / ph:.0f} % of the picture height"
    if g["anchor"] == "bottom" and y1 - bot > BAND_GAP * ph:
        return False, f"it ends {100 * (y1 - bot) / ph:.0f} % above the picture's bottom (a lower third)"
    if g.get("worst_top", top) < y0 + 0.5 * ph:
        return False, f"its tallest block reaches up to {100 * (g['worst_top'] - y0) / ph:.0f} % of the picture height"
    return True, ""


def bottom_pos(mode, size, frame: str = "full", in_bar: bool = False, line_chars=None, left_x=None) -> dict:
    """The position keys that put caption mode `mode` at `size` px in the bottom band of `frame`'s picture — or with
    in_bar inside its bottom bar, when a ONE-line block fits there. Typewriter and stack get bottom_y (make_video
    anchors them bottom-left / bottom-right there and they grow UP, so a long cue never leaves the frame); a typewriter
    also gets left_x (inside the picture) and line_chars (>= TW_CHARS where the picture is wide enough: short blocks)."""
    mode = mode if mode in _POS_KEYS else "line"
    s = float(size or (73 if mode == "line" else _CAP_SIZES[mode][2]))
    x0, y0, x1, y1 = _pic(frame)
    pw, bar = x1 - x0, H - y1
    low = bar + 30                                  # just inside the picture above a bar
    one = {"line": s, "shout": s, "comic": s, "pill": int(s * 1.28) + 2 * int(s * 0.26), "pop": s + 40}.get(mode)
    fits = bool(in_bar) and one is not None and bar >= one + 24
    if mode in ("line", "shout", "comic", "pill"):
        if fits:
            return {"margin_v": int(max(8, (bar - one) / 2))}
        return {"margin_v": int(max(96, low) if mode == "line" else max(120, low + 20))}
    if mode == "pop":
        return {"y": int(H - bar / 2 if fits else y1 - 90 - s / 2)}
    if mode == "scripture":
        return {"y": int(min(978, y1 - 40))}
    if mode == "typewriter":
        lx = int(max(float(left_x or 120), x0 + 0.05 * pw))
        room = (x1 - 0.05 * pw) - lx
        chars = max(20, min(max(int(line_chars or 0), TW_CHARS), int(room / (0.6 * s))))   # a mono face: 0.6 em
        by = int(y1 - BAND_INSET - s / 4.5)         # the box ends BAND_INSET above the picture's bottom; it grows UP
        # bottom_y: make_video anchors the box bottom-left there (\an1); top = the same place for an engine without it
        return {"bottom_y": by, "top": int(by - 2 * s), "left_x": lx, "line_chars": chars}
    if mode == "cluster":
        return {"top": int(min(y1 - BAND_INSET - 2 * s, H - BAND_EDGE - 4 * s - s / 8))}
    by = int(y1 - BAND_INSET)                       # stack: grows UP from bottom_y (\an1 / \an3); y for older engines
    return {"bottom_y": by, "y": int(by - 1.2 * s)}


def caption_lock(cap, frame: str = "full", center: bool = False, bar_ok: bool = True) -> tuple:
    """(look.captions resolved to the bottom band of `frame`'s picture, [what moved]) — pure. A position already in
    the band is kept (a kit's own fine-tuning); any other is replaced by bottom_pos() for the dict's own mode and size
    (stepping the size down only if the band cannot hold it). center = look.center_subtitles: captions are never
    centred. bar_ok False (the labels use the letterbox bar) keeps captions out of the bottom bar."""
    if not isinstance(cap, dict) or cap.get("off"):
        return cap, []
    if str(cap.get("mode") or "").strip().lower() == "fast":
        return cap, []          # FAST/SURGE only: mid-frame like its reference (Robin 10-13); fast/captions.py places it
    out, notes = dict(cap), []
    out.pop("center_subtitles", None)
    mode = _cap_mode(out)
    x0, y0, x1, y1 = _pic(frame)
    pw = x1 - x0
    dl, dr = _SIDE_X.get(mode, (None, None))       # side-anchored blocks stay on the picture (pillar / inset frames)
    if dl is not None and float(out.get("left_x") or dl) < x0 + 0.05 * pw:
        out["left_x"] = int(x0 + 0.05 * pw)
    if dr is not None and float(out.get("right_x") or dr) > x1 - 0.05 * pw:
        out["right_x"] = int(x1 - 0.05 * pw)
    ok, why = caption_in_band(out, frame)
    if ok and not bar_ok and y1 < H - 1 and (caption_geom(out) or {}).get("top", 0) >= y1 - 2:
        ok, why = False, "the labels use the letterbox bar"
    if center:
        ok, why = False, "it was centred mid-frame (center_subtitles)"
    if mode == "typewriter" and ok:
        lc = int(out.get("line_chars") or 26)       # the tallest cue must also fit the picture's width
        fit = int(((x1 - 0.05 * pw) - float(out.get("left_x") or 120)) / (0.6 * float(out.get("size") or 56)))
        if lc > fit:
            ok, why = False, f"{lc} characters a line run past the picture"
    if ok:
        return out, notes
    g = caption_geom(out) or {"size": 73}
    s0 = s = int(round(g["size"]))
    lo = _CAP_SIZES.get(mode, (40, 0, 0))[0]
    keys = {}
    for _ in range(40):
        keys = bottom_pos(mode, s, frame, False, cap.get("line_chars"), out.get("left_x"))
        trial = dict(out, **keys)
        if s != s0:
            trial["size"] = s
        if caption_in_band(trial, frame)[0] or s <= lo:
            break
        s -= 2
    out = trial
    notes.append(f"captions ({mode}) moved to the bottom — {why}: now "
                 + ", ".join(f"{k} {v}" for k, v in keys.items()) + (f", size {s0} -> {s}" if s != s0 else ""))
    return out, notes


def look_frame(look: dict) -> str:
    """The fx frame of a look (look.fx.frame, else look.textfx.frame, else full) — a SAFE_AREA id."""
    look = look if isinstance(look, dict) else {}
    fx = look.get("fx") if isinstance(look.get("fx"), dict) else {}
    tf = look.get("textfx") if isinstance(look.get("textfx"), dict) else {}
    f = str(fx.get("frame") or tf.get("frame") or "full")
    common = _lookreg("common")
    return f if f in ((getattr(common, "SAFE_AREA", {}) or {}) if common is not None else {}) else "full"


def lock_look(look: dict) -> list:
    """In place, for an AUTO look (autostyle calls it; channel style files never): look.captions resolved to the
    bottom band of the look's fx frame (caption_lock) and look.center_subtitles dropped. Returns what moved."""
    if not isinstance(look, dict):
        return []
    center = bool(look.get("center_subtitles"))
    if center:
        look.pop("center_subtitles", None)
    cap = look.get("captions")
    if not isinstance(cap, dict):
        return ["center_subtitles dropped: line captions sit at the bottom"] if center else []
    tf = look.get("textfx") if isinstance(look.get("textfx"), dict) else {}
    new, notes = caption_lock(cap, look_frame(look), center, bar_ok=tf.get("placement") != "letterbox_bar")
    if new != cap:
        look["captions"] = new
    return notes


# ── dev: contact sheets ─────────────────────────────────────────────────────────────────────────────────────────
DEMO_TEXT = {
    "name": [("Příliš žluťoučký kůň", "úpěl ďábelské ódy"), ("Zażółć Gęślą Jaźń", "Przewodniczący komisji"),
             ("Größe Übung", "Bürgermeister von Köln")],
    "place": [("Žďár nad Sázavou", "Vysočina"), ("Łódź", "Śródmieście"), ("München", "Straße der Größe")],
    "date": [("13. dubna 1970", "třetí den"), ("17 września 1939", "Wrzesień"), ("9. November 1989", "Grenzöffnung")],
    "number": [("250 000", "příliš žluťoučkých koní"), ("4 500", "żółtych gęśli"), ("1 989", "Übungen in Größe")],
    "phrase": [("Příliš žluťoučký kůň", ""), ("Zażółć gęślą jaźń", ""), ("Größe Übung", "")],
}
DEMO_LANG = ["Czech", "Polish", "German"]
DEMO_STACK = [("Nikdo nevěděl, kolik kyslíku zbývá", ""), ("Zażółć gęślą jaźń przed startem", ""),
              ("Größe der Übung wurde verschwiegen", "")]


def _bg_of_image(path) -> tuple:
    """(w, h, grey bytes in video levels) of a still, like bg_thumbs() reads off _visual.mp4."""
    try:
        from PIL import Image
        im = Image.open(path).convert("L").resize((_BG_W, _BG_H))
        return _BG_W, _BG_H, bytes(16 + (v * 219) // 255 for v in im.getdata())
    except Exception:                                       # noqa: BLE001
        return None


def demo(out_dir=None, bg_dir=None, only=None, full=False) -> list:
    """Burn contact sheets (dev machine): every device x 2 glow families x placements over real footage stills,
    with Czech / Polish / German strings. Returns the sheet paths. Runs ffmpeg (libass) only — no Chromium."""
    import subprocess
    import shutil
    import tempfile
    out_dir = Path(out_dir or (Path.home() / ".frontier-learn" / "autostyle2" / "build" / "text"))
    bg_dir = Path(bg_dir or (out_dir / "fixture" / "bg"))
    bgs = sorted(f for f in bg_dir.glob("*.jpg") if not f.name.startswith("._"))   # exFAT AppleDouble junk
    if not bgs:
        raise FileNotFoundError(f"no backgrounds in {bg_dir}")
    work = Path(tempfile.mkdtemp(prefix="textfx_demo_", dir=str(out_dir)))
    sheets = []
    fontsdir = str(FONT_DIR).replace("\\", "/").replace(":", r"\:")

    mvm = _find_mv()

    def burn(events, bg, name, times):
        ass_f = work / f"{name}.ass"
        head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n"
                "ScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, "
                "SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
                "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                + "\n".join(STYLE_LINES) + "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
                "MarginV, Effect, Text\n")
        ass_f.write_text(head + "\n".join(events) + "\n", encoding="utf-8")
        sel = "+".join(f"eq(n\\,{int(round(t * 30))})" for t in times)
        pat = work / f"{name}_%02d.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "2", "-loop", "1", "-framerate", "30", "-t",
                        f"{max(times) + 0.2:.2f}", "-i", str(bg), "-vf",
                        f"scale=1920:1080,format=yuv420p,subtitles={ass_f.name}:fontsdir={fontsdir},select='{sel}'"
                        + ("" if full else ",scale=640:360"), "-vsync", "0", "-q:v", "3", str(pat)],
                       check=True, cwd=str(work))
        if full:
            zd = out_dir / "zoom"
            zd.mkdir(exist_ok=True)
            got = []
            for f in sorted(x for x in work.glob(f"{name}_*.jpg") if not x.name.startswith("._")):
                dst = zd / f.name
                shutil.move(str(f), str(dst))
                got.append(dst)
            return got
        return sorted(f for f in work.glob(f"{name}_*.jpg") if not f.name.startswith("._"))

    def sheet(rows, name, cols):
        from PIL import Image, ImageDraw
        tw, th = 640, 360
        img = Image.new("RGB", (cols * tw, len(rows) * (th + 26)), (18, 18, 18))
        dr = ImageDraw.Draw(img)
        for r, (label, frames) in enumerate(rows):
            dr.text((8, r * (th + 26) + 6), label, fill=(230, 230, 230))
            for c, f in enumerate(frames[:cols]):
                img.paste(Image.open(f).convert("RGB"), (c * tw, r * (th + 26) + 26))
        p = out_dir / f"sheet_{name}.jpg"
        img.save(p, quality=86)
        return p

    glow_pairs = {"editorial_line": ("none", "halation"), "condensed_label": ("soft", "rim"),
                  "typewriter": ("none", "halo"), "terminal": ("bloom", "neon"), "highlighter": ("none", "soft"),
                  "giant_number": ("halo", "bloom"), "neon_line": ("neon", "neon"),
                  "kinetic_stack": ("soft", "bloom"), "chyron": ("none", "rim"), "dateline": ("halation", "none"),
                  "tracking_title": ("halo", "halation"), "focus_pull": ("soft", "bloom"), "redaction": ("none", "rim"),
                  "split_flap": ("none", "bloom"), "marker_underline": ("none", "halation"),
                  "bracket_callout": ("rim", "neon")}
    places = {"editorial_line": ("lower_left", "centre_small"), "condensed_label": ("lower_left", "dateline_credit"),
              "typewriter": ("dateline_credit", "right_panel"), "terminal": ("hud_corners", "right_panel"),
              "highlighter": ("lower_left", "top_centre"), "giant_number": ("lower_left", "full_bleed"),
              "neon_line": ("centre_small", "top_centre"),
              "kinetic_stack": ("lower_left", "full_bleed"), "chyron": ("lower_left", "dateline_credit"),
              "dateline": ("dateline_credit", "top_centre"), "tracking_title": ("full_bleed", "vertical_side"),
              "focus_pull": ("centre_small", "vertical_side"), "redaction": ("lower_left", "right_panel"),
              "split_flap": ("top_centre", "hud_corners"), "marker_underline": ("lower_left", "centre_small"),
              "bracket_callout": ("right_panel", "hud_corners")}
    kinds_of = {"redaction": ("name", "phrase"), "split_flap": ("place", "date"), "kinetic_stack": ("phrase", "phrase")}
    pr = _lookreg("pairings")
    pairs = ["documentary_classic", "case_file", "playfair_magazine", "grotesk_tech", "garamond_editorial",
             "frontline", "magnate", "terminal", "newsmagazine", "sport_modern", "inscription", "stencil_ops",
             "newsprint_slab", "geometric_stack", "quiet_science", "retro_slab"]
    rows = []
    devs = [d for d in DEVICES if not only or d in only]
    for di, dev in enumerate(devs):
        frames_row = []
        for gi, glow in enumerate(glow_pairs[dev]):
            kind = next(k for k in ("number", "name", "phrase", "place", "date") if k in FITS[dev]) if gi == 0 else \
                (FITS[dev][-1] if len(FITS[dev]) > 1 else FITS[dev][0])
            kind = kinds_of.get(dev, (kind, kind))[gi]
            li = (di + gi) % 3
            text, sub = (DEMO_STACK if dev == "kinetic_stack" else DEMO_TEXT[kind])[li]
            pid = pairs[(di * 2 + gi) % len(pairs)] if pr is not None else None
            frame = "scope_239" if places[dev][gi] == "letterbox_bar" else "full"
            cfg = normalise({"hero": dev, "label": dev, "placement": places[dev][gi], "glow": {"family": glow,
                             "strength": 0.7}, "pairing": pid, "frame": frame,
                             "palette": {"accent": ["#E3B25B", "#4FA3FF", "#E8402F", "#3DDC97"][di % 4]}},
                            {}, DEMO_LANG[li])
            it = {"a": 0.0, "b": 4.0, "kind": kind, "text": text, "sub": sub, "device": dev}
            bg = bgs[(di * 2 + gi) % len(bgs)]
            ev = draw(it, cfg, DEMO_LANG[li], mvm, frame=frame, bg=_bg_of_image(bg))
            if frame == "scope_239":
                ev = [f"Dialogue: 1,0:00:00.00,0:00:05.00,Tfx,,0,0,0,,{{\\an7\\pos(0,0)\\p1\\1c&H000000&\\bord0\\shad0}}"
                      f"{_rect(W, 139)} {_rect(W, 139, 0, 941)}{{\\p0}}"] + ev
            fr = burn(ev, bg, f"{dev}_{gi}", [0.35, 3.0])
            frames_row += fr
            frames_row_lbl = f"{dev}: {glow} / {places[dev][gi]} / {pid} / {DEMO_LANG[li]}"
            if gi == 0:
                lbl = frames_row_lbl
            else:
                lbl += "   |   " + frames_row_lbl
        rows.append((lbl, frames_row))
        if len(rows) == 6 and not full:
            sheets.append(sheet(rows, f"devices_{len(sheets) + 1}", 4))
            rows = []
    if rows and not full:
        sheets.append(sheet(rows, f"devices_{len(sheets) + 1}", 4))
    if full:
        sheets = [f for _l, fr in rows for f in fr]
    if not only and not full:
        # every placement x name / place / number (condensed label + giant number), Czech / Polish / German
        rows = []
        for pi, pid in enumerate(PLACEMENT_IDS):
            frame = "scope_239" if pid == "letterbox_bar" else "full"
            fr_row = []
            for ki, (kind, dev) in enumerate((("name", "condensed_label"), ("place", "dateline"),
                                               ("number", "giant_number"))):
                li = (pi + ki) % 3
                text, sub = DEMO_TEXT[kind][li]
                cfg = normalise({"hero": dev, "label": dev, "placement": pid, "glow": {"family": "soft",
                                 "strength": 0.6}, "pairing": "documentary_classic", "frame": frame}, {}, DEMO_LANG[li])
                bg = bgs[(pi * 3 + ki) % len(bgs)]
                ev = draw({"a": 0.0, "b": 4.0, "kind": kind, "text": text, "sub": sub, "device": dev}, cfg,
                          DEMO_LANG[li], mvm, frame=frame, bg=_bg_of_image(bg))
                if frame == "scope_239":
                    ev = [f"Dialogue: 1,0:00:00.00,0:00:05.00,Tfx,,0,0,0,,{{\\an7\\pos(0,0)\\p1\\1c&H000000&"
                          f"\\bord0\\shad0}}{_rect(W, 139)} {_rect(W, 139, 0, 941)}{{\\p0}}"] + ev
                fr_row += burn(ev, bg, f"pl_{pid}_{ki}", [3.0])
            rows.append((f"placement {pid}: name (condensed_label) | place (dateline) | number (giant_number)", fr_row))
        sheets.append(sheet(rows[:5], "placements_1", 3))
        sheets.append(sheet(rows[5:], "placements_2", 3))
        # every glow family on a dark and a bright picture
        rows = []
        dark = next((b for b in bgs if "005_3" in b.name or "000_1" in b.name), bgs[0])
        bright = next((b for b in bgs if "010_1" in b.name or "011_0" in b.name), bgs[-1])
        for gi, fam in enumerate(GLOWS):
            fr_row = []
            for bi, (bg, kind, dev) in enumerate(((dark, "name", "editorial_line"), (bright, "number", "giant_number"),
                                                  (dark, "phrase", "tracking_title"))):
                li = (gi + bi) % 3
                text, sub = DEMO_TEXT[kind][li]
                cfg = normalise({"hero": dev, "label": dev, "placement": "lower_left" if bi < 2 else "centre_small",
                                 "glow": {"family": fam, "strength": 0.7}, "pairing": "playfair_magazine",
                                 "palette": {"accent": "#E3B25B", "glow": ["#FFB45A", "#7FB2FF", "#FF5BA8"][bi]}},
                                {}, DEMO_LANG[li])
                ev = draw({"a": 0.0, "b": 4.0, "kind": kind, "text": text, "sub": sub, "device": dev}, cfg,
                          DEMO_LANG[li], mvm, bg=_bg_of_image(bg))
                fr_row += burn(ev, bg, f"gl_{fam}_{bi}", [3.0])
            rows.append((f"glow {fam}: editorial_line / giant_number (bright page) / tracking_title", fr_row))
        sheets.append(sheet(rows, "glows", 3))
    shutil.rmtree(work, ignore_errors=True)
    return sheets


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "demo":
        sys.path.insert(0, str(HERE))
        only = sys.argv[3].split(",") if len(sys.argv) > 3 and sys.argv[3] else None
        full = len(sys.argv) > 4 and sys.argv[4] == "full"
        for p in demo(sys.argv[2] if len(sys.argv) > 2 else None, only=only, full=full):
            print(p)
