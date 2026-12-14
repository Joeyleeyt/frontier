"""stylecopy/build_style.py — STYLE_SPEC.json (the brain's contract) mapped onto the keys a Frontier style file really has.

Pure mapping, no model calls: build.py writes the result to styles/<slug>.json. Every key used here is one the engine
reads (styles.py, make_video captions/cinema/sound, frames.KINDS, textfx.caption_lock, voices presets, sfx shelves).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

FR = Path(__file__).resolve().parent.parent
FONTS = (FR / "assets" / "fonts", FR / "assets" / "kits" / "fonts")
LENGTH_TOKEN = "[INSERT LENGTH — e.g., 15 minutes, 20 minutes, 25 minutes]"    # make_video.generate_script replaces it
HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")
CAPTION_MODES = ("cluster", "typewriter", "shout", "pop", "comic", "pill", "stack")
FRAME_WORDS = (("monitor", "monitor"), ("screen", "monitor"), ("crt", "crt"), ("tv", "crt"), ("television", "crt"),
               ("polaroid", "print"), ("print", "print"), ("photo paper", "print"), ("paper", "paper"),
               ("page", "page"), ("player", "player"), ("window", "player"), ("browser", "player"),
               ("cork", "board"), ("board", "board"), ("news", "news"), ("blur", "blurfill"), ("pillar", "blurfill"),
               ("stage", "stage"), ("deck", "deck"))
MOOD_WORDS = (("curious", ("curious", "playful", "quirky", "light")), ("tension", ("tense", "suspense", "dark")),
              ("dramatic", ("dramatic", "epic", "pulsing", "driving")), ("hopeful", ("hopeful", "warm", "bright")),
              ("quiet", ("quiet", "calm", "minimal", "ambient")), ("inspiring", ("inspiring", "uplifting")),
              ("finale", ("finale", "reflective", "ending")))
SHELVES = {"hacker": "cyber electronic synth glitch techno dark pulse digital hacker",
           "orchestral": "orchestral epic cinematic strings trailer heroic war swell",
           "documentary": "documentary ambient piano calm reflective underscore emotional pizzicato marimba curious hopeful "
                          "tension tense investigative mysterious explainer",
           "strata": "science wonder space cosmic pads discovery nature awe",
           "pulse": "tech upbeat modern news corporate future ai startup",
           "analog": "retro vintage funk 70s 80s synthwave groove",
           "courtside": "sports hiphop vhs basketball nba football athlete",
           "gta": "crime gangster trap street heist",
           "quest": "game chiptune adventure arcade gaming",
           "veil": "horror eerie creepy haunted occult",
           "rosa": "cooking cozy acoustic kitchen recipe"}
# a genre shelf (its own world: sports, crime, games, horror, cooking, cyber, retro) needs two of its words or the
# reference's niche to name it — one word ("beat", "dark") never sends an architecture explainer to the sports shelf
GENRE_SHELVES = {"courtside", "gta", "quest", "veil", "rosa", "hacker", "analog"}
SHELF_ORDER = ("documentary", "orchestral", "strata", "pulse", "hacker", "analog", "veil", "gta", "quest", "courtside",
               "rosa")                                         # a tie goes to the earlier (quieter, general) shelf
# a device that IS the channel (its logo, wordmark, watermark, bumper, subscribe nag) is never copied (SPEC rules)
IDENTITY = re.compile(r"watermark|wordmark|\blogo|logotype|channel (?:name|brand|bug|ident)|brand(?:ing)? bug|"
                      r"\bbug\b|bumper|\bident\b|subscribe|end ?screen|end ?card|outro card|intro sting|"
                      r"signature sign-?off|presenter(?:'s)? face|host(?:'s)? face|mascot name", re.I)


def _s(v, n: int = 400) -> str:
    if isinstance(v, (list, tuple)):
        v = "; ".join(_s(x, n) for x in v if x)
    elif isinstance(v, dict):
        v = "; ".join(f"{k}: {_s(x, n)}" for k, x in v.items() if x not in (None, "", [], {}))
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def clip(text, n: int) -> str:
    """At most n characters, cut at a sentence or word end (never mid-word, no dangling punctuation)."""
    t = _s(text, 4000)
    if len(t) <= n:
        return t
    cut = t[:n + 1]
    for stop in (". ", "; ", ", ", " — ", " "):
        i = cut.rfind(stop)
        if i >= n * 0.5:
            return cut[:i].rstrip(" ,;:—-(") + ("." if stop == ". " else "")
    return t[:n].rstrip()


def human(snake) -> str:
    """'persistent_watermark' -> 'Persistent watermark'; px / hex / coordinates out of a description."""
    s = str(snake or "").replace("_", " ").strip()
    s = re.sub(r"#[0-9A-Fa-f]{3,8}\b|~?\d+(?:\.\d+)?(?:\s*[x×\-–]\s*~?\d+(?:\.\d+)?)*\s*(?:px|%)(?!\w)|"
               r"\b[xywh]\s*:\s*\d+|\(\s*\)", "", s)
    s = re.sub(r"\s+([,;)])", r"\1", re.sub(r"\(\s*[,;\s]*\)", "", s))
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;")
    return s[:1].upper() + s[1:]


def identity_device(g: dict) -> bool:
    """The channel's own mark (logo, wordmark, watermark, bumper…): catalogued by the study, never copied."""
    blob = " ".join(_s(g.get(k), 300) for k in ("type", "name", "look", "when_used")) if isinstance(g, dict) else _s(g)
    return bool(IDENTITY.search(blob.replace("_", " ")))


def devices(spec: dict, prios=("A", "B", "C")) -> list:
    """spec.graphics minus the channel's identity devices, A first."""
    out = [g for g in spec.get("graphics") or [] if isinstance(g, dict) and not identity_device(g)
           and str(g.get("priority") or "B").upper() in prios]
    return sorted(out, key=lambda g: str(g.get("priority") or "B").upper())


def left_out(spec: dict) -> list:
    """The type ids of the identity devices the study listed (the kit brief names them as left out)."""
    return [str(g.get("type") or g.get("name")) for g in spec.get("graphics") or [] if isinstance(g, dict)
            and identity_device(g)]


def scrub(text: str, names) -> str:
    """The reference channel's identity never lands in a style: its name (and handle) cut from any text."""
    out = str(text or "")
    for n in names or ():
        n = str(n or "").strip().lstrip("@")
        if len(n) >= 3:
            out = re.sub(re.escape(n), "the reference", out, flags=re.I)
    return out


def scrub_all(obj, names):
    if isinstance(obj, str):
        return scrub(obj, names)
    if isinstance(obj, list):
        return [scrub_all(x, names) for x in obj]
    if isinstance(obj, dict):
        return {k: (v if k in ("copied",) else scrub_all(v, names)) for k, v in obj.items()}
    return obj


# ── fonts ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def bundled() -> dict:
    """{css family: [files]} of the bundled faces with Czech/Polish/German letters (reflearn's list)."""
    out = {}
    try:
        import reflearn
        for part in reflearn._fonts_line().split("); "):
            m = re.match(r"\s*(.+?) \((.+?)\)?$", part.strip().rstrip(")"))
            if m:
                out[m.group(1).strip()] = [f.strip() for f in m.group(2).split(",")]
    except Exception:                                           # noqa: BLE001
        pass
    if not out:
        for d in FONTS:
            for f in sorted(d.glob("*.ttf")) if d.is_dir() else []:
                fam = re.sub(r"[-_](Regular|Bold|Black|Italic|SemiBold|ExtraBold|Light|Medium|Book|VF|Var)\b.*", "",
                             f.stem).replace("-", " ")
                out.setdefault(fam, []).append(f.name)
    return out


_FACE_HINTS = (("mono", "Space Mono"), ("typewriter", "Courier Prime"), ("pixel", "VT323"), ("8-bit", "Press Start 2P"),
               ("stencil", "Saira Stencil One"), ("hand", "Patrick Hand"), ("marker", "Caveat"), ("script", "Caveat"),
               ("condensed", "Oswald"), ("compressed", "Anton"), ("impact", "Anton"), ("display serif", "DM Serif Display"),
               ("didone", "Playfair Display"), ("serif", "EB Garamond"), ("slab", "Zilla Slab"), ("trajan", "Cinzel"),
               ("roman", "Cinzel"), ("geometric", "Montserrat"), ("rounded", "Poppins"), ("grotesk", "Inter"),
               ("sans", "Inter"))


def face(f: dict | str, default: str = "Inter") -> tuple:
    """(css family, file) of the bundled face closest to a spec font {role, look, bundled_face}."""
    fams = bundled()
    want = f.get("bundled_face") if isinstance(f, dict) else f
    look = (f.get("look") if isinstance(f, dict) else "") or ""
    for cand in (want, look):
        c = str(cand or "").lower()
        if not c:
            continue
        for fam, files in fams.items():
            if fam.lower() == c or any(Path(x).stem.lower() == c.replace(" ", "-") or x.lower() == c for x in files):
                return fam, files[0]
        for fam, files in sorted(fams.items(), key=lambda kv: -len(kv[0])):
            if fam.lower() in c:
                return fam, files[0]
    blob = f"{want} {look}".lower()
    for hint, fam in _FACE_HINTS:
        if hint in blob and fam in fams:
            return fam, fams[fam][0]
    return (default, (fams.get(default) or ["Inter-Bold.ttf"])[0])


def heavy_file(fam: str) -> str:
    files = bundled().get(fam) or []
    for w in ("Black", "ExtraBold", "Bold", "SemiBold"):
        for f in files:
            if w.lower() in f.lower() and "italic" not in f.lower():
                return f
    return files[0] if files else ""


def font_for(spec: dict, roles: tuple) -> dict:
    for f in spec.get("fonts") or []:
        if isinstance(f, dict) and any(r in str(f.get("role") or "").lower() for r in roles):
            return f
    return {}


# ── colour ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _rgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _lum(h: str) -> float:
    r, g, b = _rgb(h)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _sat(h: str) -> float:
    r, g, b = (x / 255 for x in _rgb(h))
    mx, mn = max(r, g, b), min(r, g, b)
    return 0.0 if mx == 0 else (mx - mn) / mx


def _hue(h: str) -> float:
    import colorsys
    r, g, b = (x / 255 for x in _rgb(h))
    return colorsys.rgb_to_hsv(r, g, b)[0] * 360


def palette(spec: dict) -> dict:
    """{name: #hex} from spec.palette (a dict, or a list of hexes / {name, hex})."""
    p = spec.get("palette")
    out = {}
    if isinstance(p, dict):
        for k, v in p.items():
            m = HEX.search(str(v)) if not isinstance(v, (list, dict)) else HEX.search(json.dumps(v))
            if m:
                out[str(k)] = m.group(0).upper()
    elif isinstance(p, list):
        for i, v in enumerate(p):
            name = v.get("name") or v.get("role") or f"c{i}" if isinstance(v, dict) else f"c{i}"
            m = HEX.search(json.dumps(v) if isinstance(v, dict) else str(v))
            if m:
                out[str(name)] = m.group(0).upper()
    return out


def accents(spec: dict) -> tuple:
    """(accent list of 5, warn, good, dark ground?) — the saturated colours first (accent[0] is the gold of docgfx and
    the caption accent), a red for warn, a green/teal for good."""
    pal = palette(spec)
    named = {k.lower(): v for k, v in pal.items()}
    ground = next((named[k] for k in ("ground", "background", "bg", "base", "black", "paper") if k in named), "")
    dark = (_lum(ground) < 90) if ground else (sum(_lum(v) for v in pal.values()) / max(1, len(pal)) < 110)
    first = next((named[k] for k in ("accent", "primary", "highlight", "key", "brand") if k in named), "")
    sat = sorted({v for v in pal.values() if _sat(v) > 0.35 and 40 < _lum(v) < 235}, key=lambda h: -_sat(h))
    acc = ([first] if first else []) + [h for h in sat if h != first]
    inks = [v for v in pal.values() if _sat(v) < 0.2 and _lum(v) > 180]
    acc += inks[:1]
    for fb in ("#E8B23A", "#F2F2F2", "#2F8F83", "#C4553F", "#9DB1BA"):
        if len(acc) >= 5:
            break
        if fb not in acc:
            acc.append(fb)
    reds = [h for h in pal.values() if _sat(h) > 0.4 and (_hue(h) < 18 or _hue(h) > 340)]
    greens = [h for h in pal.values() if _sat(h) > 0.3 and 80 < _hue(h) < 190]
    warn = named.get("warn") or named.get("negative") or (reds[0] if reds else "#C4553F")
    good = named.get("good") or named.get("positive") or (greens[0] if greens else "#2F8F83")
    return acc[:5], warn, good, dark


def ass_bgr(h: str) -> str:
    r, g, b = _rgb(h)
    return f"&H{b:02X}{g:02X}{r:02X}&"


# ── grade → one ffmpeg filter (validated by ffmpeg itself) ───────────────────────────────────────────────────────────
def _num(v, default=None):
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v or ""))
    return float(m.group(0)) if m else default


def grade_filter(grade: dict) -> str:
    """spec.grade {contrast, saturation, brightness, gamma, temperature|warmth, ...} -> an ffmpeg filter, or ''."""
    g = grade if isinstance(grade, dict) else {}
    if g.get("ffmpeg") and _ff_ok(str(g["ffmpeg"])):
        return str(g["ffmpeg"])
    eq = []
    for key, lo, hi, scale in (("contrast", 0.7, 1.4, 1.0), ("saturation", 0.0, 1.6, 1.0),
                               ("brightness", -0.15, 0.15, 1.0), ("gamma", 0.7, 1.4, 1.0)):
        v = _num(g.get(key))
        if v is None:
            continue
        if key in ("contrast", "saturation", "gamma") and v > 3:          # a percentage: 110 -> 1.10
            v = v / 100.0
        if key == "brightness" and abs(v) > 1:
            v = v / 100.0
        v = max(lo, min(hi, v * scale))
        if (key == "brightness" and abs(v) > 0.005) or (key != "brightness" and abs(v - 1) > 0.01):
            eq.append(f"{key}={v:.2f}")
    parts = ["eq=" + ":".join(eq)] if eq else []
    temp = _num(g.get("temperature") or g.get("kelvin"))
    warm = str(g.get("warmth") or g.get("tint") or g.get("temperature") or "").lower()
    if temp and 2500 <= temp <= 12000:
        parts.append(f"colortemperature=temperature={int(temp)}")
    elif any(w in warm for w in ("warm", "amber", "orange", "sepia", "golden")):
        parts.append("colortemperature=temperature=5200")
    elif any(w in warm for w in ("cool", "teal", "blue", "cold")):
        parts.append("colortemperature=temperature=7600")
    f = ",".join(parts)
    return f if f and _ff_ok(f) else ""


def _ff_ok(vf: str) -> bool:
    if not shutil.which("ffmpeg"):
        return True
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x36:d=0.1", "-vf", vf,
                        "-f", "null", "-"], capture_output=True, text=True, timeout=30)
    return r.returncode == 0


# ── captions (always the bottom band: textfx.caption_lock) ─────────────────────────────────────────────────────────
def captions(spec: dict, acc: list) -> dict:
    c = spec.get("captions") if isinstance(spec.get("captions"), dict) else {}
    mode = str(c.get("mode") or "").lower()
    if mode in ("off", "none", "no", "false") or c.get("off") is True:
        return {"off": True, "font": "Inter SemiBold", "size": 46, "upper": False, "karaoke": False, "outline": 0.5,
                "shadow": 0.5, "line_chars": 44}
    fam, _ = face(font_for(spec, ("caption", "subtitle")) or c.get("font") or "Inter", "Inter")
    size = int(max(36, min(84, _num(c.get("size"), 50))))
    blob = _s(c, 600).lower()
    per_word = bool(c.get("per_word")) or "word" in str(c.get("per_word") or "")
    pick = next((m for m in CAPTION_MODES if m == mode), "")
    plain = mode in ("karaoke", "line", "default", "plain", "subtitle", "subtitles", "standard") or not c
    if not pick and not plain:
        pick = ("pill" if "pill" in blob or "box" in blob else "shout" if ("caps" in blob and per_word) else
                "comic" if "outline" in blob and not per_word else "pill" if per_word else "")
    if pick in ("cluster", "typewriter", "stack"):           # side / top-anchored modes: Robin wants the bottom band
        pick = "pill" if per_word else "comic"
    colours = c.get("colours") if isinstance(c.get("colours"), dict) else {}
    ink = (HEX.search(json.dumps(colours.get("text") or colours.get("ink") or "")) or [None])[0] if colours else None
    key = (HEX.search(json.dumps(colours.get("highlight") or colours.get("accent") or "")) or [None])[0] if colours else None
    cap = {"font": fam if fam != "Inter" else "Inter SemiBold", "size": size, "upper": "upper" in blob or "caps" in blob,
           "karaoke": per_word and not pick, "outline": 0.6, "shadow": 0.5, "line_chars": 40 if size > 56 else 46}
    if pick:
        cap.update({"mode": pick, "accent": (key or acc[0]).upper(), "colour": (ink or "#FFFFFF").upper()})
    try:
        import textfx
        cap, _notes = textfx.caption_lock(cap, "full")
    except Exception:                                           # noqa: BLE001 - modes above already sit at the bottom
        pass
    return cap


# ── footage frame, cinema, labels ──────────────────────────────────────────────────────────────────────────────────
_NONE = re.compile(r"^\s*(none|no|n/?a|off|false|clean|full[- ]?(bleed|frame|screen))\b", re.I)
_FRAMED = re.compile(r"\b(inside|within|framed|bezel|border|in an? |on an? |into an? |as an? )", re.I)


def frame_kind(spec: dict, kinds: set) -> str:
    """The frames.py treatment every footage shot sits in — only when the reference really frames its footage:
    frame.border names a frame, or the footage treatment puts the shot INSIDE something ("inside a tilted monitor").
    A texture ("paper grain") or a source ("news footage") is not a frame."""
    fo = spec.get("footage") if isinstance(spec.get("footage"), dict) else {}
    fr = spec.get("frame") if isinstance(spec.get("frame"), dict) else {}
    border = _s(fr.get("border")).lower()
    cands = []
    if border and not _NONE.match(border):
        cands.append(border)
    treat = _s(fo.get("treatment")).lower()
    # "full-bleed and ungraded (…); the TV clips framed in a stroked window …" (10-23): the shots ARE full-bleed and
    # one kind of clip gets a window — a device of those clips, never the frame of every shot
    lead = re.split(r"[;(]", treat, 1)[0]
    if not re.search(r"full[- ]?(bleed|frame|screen)", lead) or re.search(r"\b(inside|within)\b", lead):
        for m in _FRAMED.finditer(treat):
            cands.append(treat[m.start():m.start() + 60])
    for blob in cands:
        if re.search(r"full[- ]?(bleed|frame|screen)", blob) and not re.search(r"inside|within", blob):
            continue
        for w, k in FRAME_WORDS:
            if k in kinds and re.search(rf"\b{re.escape(w)}\b", blob):
                return k
    return ""


def cinema(spec: dict, shape: str) -> dict:
    fo = spec.get("footage") if isinstance(spec.get("footage"), dict) else {}
    fr = spec.get("frame") if isinstance(spec.get("frame"), dict) else {}
    blob = (_s(fo.get("treatment")) + " " + _s(fr.get("border"))).lower()
    try:
        import frames
        kinds = set(frames.KINDS)
    except Exception:                                           # noqa: BLE001
        kinds = {"blurfill", "print", "page", "stage", "crt", "monitor", "news", "paper", "player", "board", "deck"}
    kind = frame_kind(spec, kinds) if shape != "map_world" else ""
    chap = (_s((spec.get("script") or {}).get("chapter_shape")) + " " + _s(spec.get("text_treatments"))).lower()
    out = {"chapter_cards": shape != "map_world" and any(w in chap for w in ("chapter card", "title card", "chapter title")),
           "title_card": False, "year_cards": False, "labels": False, "dust_on_archive": False,
           "framed_every": 0, "tv_every": 0, "pop_every": 9999}
    if kind:
        share = _num(fo.get("framed_share") or fr.get("share"), None)
        out["frame"] = kind
        if share is None or share >= 0.6 or "always" in blob or "every" in blob:
            out["frame_all"] = True
        else:
            out["frame_every"] = max(2, int(round(1 / max(0.1, min(0.9, share)))))
    return out


def dust_vignette(spec: dict) -> dict:
    """dust / vignette / leak: True only when the grade names it and its own value is not "none"/"no"/0/false."""
    g = spec.get("grade") if isinstance(spec.get("grade"), dict) else {}

    def on(*keys) -> bool:
        for k, v in g.items():
            if any(x in str(k).lower() for x in keys):
                if v is None or isinstance(v, bool):
                    return bool(v)
                if isinstance(v, (int, float)):                   # a measured strength: 0.08 grain is grain
                    return float(v) > 0.03
                txt = _s(v).lower()
                m = re.match(r"^\s*(-?\d+(?:\.\d+)?)(?![\d.])", txt)
                if m:                                           # "0.3", "0.08 (light)", "0" -> by the number
                    return float(m.group(1)) > 0.03
                if re.match(r"^(none|no|off|false|n/a|absent|clean|zero)\b", txt):
                    return False
                return True
        blob = " ".join(f"{k} {_s(v)}" for k, v in g.items()).lower()
        return any(x in blob for x in keys) and not any(re.search(rf"\b(no|without)\s+{x}", blob) for x in keys)
    return {"dust": on("grain", "dust", "scratch"), "vignette": on("vignette"), "leak": on("light leak", "leak")}


# ── sound ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def sound(spec: dict, shape: str) -> tuple:
    """(look.sound, look.music) — the bed level from the measured mix, Epidemic queries per mood (used only when the key
    is set) and the closest local shelf (assets/music/<shelf>/) for everyone else."""
    s = spec.get("sound") if isinstance(spec.get("sound"), dict) else {}
    mix = s.get("mix") if isinstance(s.get("mix"), dict) else {}
    under = _num(mix.get("bed_lu_under"), 14.0)
    moods = s.get("music_moods")
    if isinstance(moods, dict):
        mood_map = {str(k).lower(): _s(v, 80) for k, v in moods.items()}
    else:
        items = [_s(x, 80) for x in (moods or []) if x] if isinstance(moods, list) else ([_s(moods, 80)] if moods else [])
        mood_map = {}
        for q in items[:7]:
            ql = q.lower()
            name = next((n for n, hints in MOOD_WORDS if any(h in ql for h in hints) and n not in mood_map),
                        next((n for n, _ in MOOD_WORDS if n not in mood_map), "dramatic"))
            mood_map[name] = q
    flavour = _s([x.get("name") if isinstance(x, dict) else x for x in (s.get("sfx_kit") or [])], 120)
    shelves = [d.name for d in (FR / "assets" / "music").iterdir() if d.is_dir()] if (FR / "assets" / "music").is_dir() else []
    shelf = pick_shelf(" ".join(mood_map.values()) + " " + flavour,
                       " ".join(_s(spec.get(k), 400) for k in ("one_line", "name", "learned_name")), shelves)
    snd = {"sfx_db": -12 if len(s.get("sfx_kit") or []) >= 4 else -15,
           "music_rel_db": round(max(-18.0, min(-2.0, -(under - 6.0))), 1), "duck_db": -4.0,
           "moods": bool(mood_map), "epidemic": {"music": mood_map or {"dramatic": "documentary underscore"},
                                                "sfx_flavor": flavour or "clean documentary",
                                                "avoid": ["vocals", "christmas"]}}
    music = {"shelf": shelf, "mood": [w for w in re.findall(r"[a-z]+", " ".join(mood_map.values()).lower())
                                      if len(w) > 3][:8]} if shelf else {}
    return snd, music


def pick_shelf(moods: str, niche: str, shelves: list) -> str:
    """The local music shelf (assets/music/<shelf>/) closest to the reference's moods: whole-word hits on the moods
    (1 each) and on the niche line (0.5 each); a genre shelf needs 2 points, so one shared word never wins it; a tie
    goes to the earlier shelf of SHELF_ORDER (never to folder order); nothing fits -> documentary."""
    mw = set(re.findall(r"[a-z0-9]+", str(moods or "").lower()))
    nw = set(re.findall(r"[a-z0-9]+", str(niche or "").lower()))
    score = {}
    for sh in shelves:
        words = SHELVES.get(sh, "").split()
        sc = sum(w in mw for w in words) + 0.5 * sum(w in nw for w in words)
        if sh in GENRE_SHELVES and sc < 2:
            sc = 0.0
        score[sh] = sc
    order = {sh: i for i, sh in enumerate(SHELF_ORDER)}
    best = sorted((sh for sh in shelves if score.get(sh, 0) > 0), key=lambda sh: (-score[sh], order.get(sh, 99), sh))
    return best[0] if best else ("documentary" if "documentary" in shelves else "")


# ── voice: a library voice by the narrator's character (never the reference's own voice) ───────────────────────────
# bucket: (words in the reference narrator's character that call for it, words in a library voice's name/description
# that deliver it). "confident" names no bucket on purpose: nearly every explainer narrator is "confident".
_VOICE_WORDS = {
    "deep": (("deep", "resonant", "low", "baritone", "bass"), ("deep", "resonant")),
    "warm": (("warm", "comforting", "friendly", "reassuring"), ("warm", "comforting", "reassuring")),
    "energetic": (("energetic", "upbeat", "enthusias", "excited", "hype", "punchy", "fast", "brisk", "lively"),
                  ("energetic", "enthusias", "bright", "playful")),
    "calm": (("calm", "relaxed", "steady", "smooth", "measured", "soft", "gentle", "close-mic", "close mic", "whisper",
              "intimate", "hushed", "slow"), ("relaxed", "calm", "smooth", "steady", "laid-back", "laid back", "velvety")),
    "conversational": (("conversational", "casual", "curious", "chatty", "natural", "down-to-earth", "relatable"),
                       ("conversational", "casual", "down-to-earth", "natural", "laid back")),
    "informative": (("explainer", "informative", "educat", "knowledg", "clear", "teacher", "analytical"),
                    ("informative", "educator", "knowledgable", "knowledgeable", "professional", "clear")),
    "broadcast": (("journalis", "news", "broadcast", "reporter", "anchor", "documentary"),
                  ("broadcast", "news")),
    "authoritative": (("authoritative", "commanding", "firm", "dominant", "forceful", "brash", "aggressive"),
                      ("dominant", "firm", "strong", "fierce")),
    "story": (("storytell", "narrative", "captivat", "dramatic", "cinematic"), ("storyteller", "captivat")),
    "dark": (("gravelly", "husky", "sinister", "menacing", "raspy"), ("gravelly", "husky", "unsettling")),
    "british": (("british", "english accent", "uk "), ("british",)),
    "young": (("young", "youthful", "teen"), ("young",)),
    "old": (("old", "elderly", "wise", "grandfather"), ("old", "wise", "mature")),
}
NATURAL_WPM = 150.0          # a library narrator's own pace before voice.speed (the sample measures the real one)


def _provider() -> str:
    """The voice service this computer can use (the style says it; make_video falls back to one with a key anyway)."""
    try:
        import os
        env = dict(os.environ)
        try:
            from dotenv import dotenv_values
            env.update({k: v for k, v in dotenv_values(FR / ".env").items() if v})
        except Exception:                                       # noqa: BLE001
            pass
        if env.get("ELEVENLABS_API_KEY"):
            return "elevenlabs"
        want = str(env.get("VOICE_PROVIDER") or "").lower()
        keys = {"algrow": "ALGROW_API_KEY", "ai33": "AI33_API_KEY", "wavespeed": "WAVESPEED_API_KEY"}
        if want in keys and env.get(keys[want]):
            return want
        return next((p for p, k in keys.items() if env.get(k)), "algrow")
    except Exception:                                           # noqa: BLE001
        return "algrow"


def voice(spec: dict) -> dict:
    v = spec.get("voice") if isinstance(spec.get("voice"), dict) else {}
    if not (v.get("character") or v.get("gender")):           # nothing learned about the narrator: the documentary one
        try:
            doc = json.loads((FR / "styles" / "documentary.json").read_text(encoding="utf-8")).get("voice") or {}
            if doc:
                return dict(doc, provider=_provider() if _provider() == "elevenlabs" else doc.get("provider", "algrow"))
        except (OSError, ValueError):
            pass
    char = (_s(v.get("character")) + " " + _s(v.get("pace"))).lower()
    gender = str(v.get("gender") or "").lower()
    try:
        import voices
        rows = voices.presets()
    except Exception:                                           # noqa: BLE001
        rows = []
    best, top = None, -1e9
    wanted = [b for b, (trig, _d) in _VOICE_WORDS.items() if any(t in char for t in trig)]
    for r in rows:
        blob = " ".join(str(r.get(k) or "") for k in ("name", "description", "accent", "age")).lower()
        sc = 0.0
        if gender in ("male", "female"):
            sc += 6 if r.get("gender") == gender else -6
        for b in wanted:                                 # one point pair per quality the voice has (a voice that
            sc += 2 * any(d in blob for d in _VOICE_WORDS[b][1])     # repeats one quality twice does not win)
        if "british" not in wanted and "british" in blob:
            sc -= 1
        if "authoritative" not in wanted and any(d in blob for d in _VOICE_WORDS["authoritative"][1]):
            sc -= 1                                      # a brash, dominant read only when the reference has one
        if "dark" not in wanted and any(d in blob for d in _VOICE_WORDS["dark"][1]):
            sc -= 2
        sc += 0.5 * ("narrat" in blob or "storytell" in blob or "broadcast" in blob)
        if sc > top:
            best, top = r, sc
    best = best or {"id": "Brian", "name": "Brian - Deep, Resonant and Comforting", "gender": "male"}
    wpm = _num((spec.get("pacing") or {}).get("wpm"), 0) or 0
    out = {"provider": _provider(), "engine": "elevenlabs", "model": "eleven_multilingual_v2", "chunk_chars": 900,
           "voice_id": best.get("eleven_id") or "", "voice_name": best.get("name") or best.get("id"),
           "wavespeed_voice": best.get("id") or "Brian", "gender": best.get("gender") or gender or "",
           "note": ("Picked from the voice library for the reference narrator's character ("
                    + (_s(v.get("character"), 160) or "documentary narrator") + "). The reference's own voice is "
                    "never copied — pick any voice in the Voice step.")}
    if not out["voice_id"]:
        out.pop("voice_id")
    # the reference's pace reaches the voice (make_video._speed_voice: atempo on the finished take, every provider
    # but WaveSpeed): a first guess against a narrator's usual pace; the sample measures the voice and corrects it
    if wpm:
        sp = max(0.85, min(1.25, wpm / NATURAL_WPM))
        if abs(sp - 1.0) >= 0.04:
            out["speed"] = round(sp, 2)
        out["target_wpm"] = round(wpm)
    return out


# ── pacing ─────────────────────────────────────────────────────────────────────────────────────────────────────────
_RENDER = re.compile(r"\b(3d|cgi|render(?:s|ed|ing)?|visuali[sz]ation|fly-?through|architectural model)\b", re.I)


def renders_share(spec: dict) -> float:
    """The share of the picture that is 3D renders / CGI (shape_evidence 'renders 9/26 ~35 %'), 0 when not named."""
    ev = _s(spec.get("shape_evidence"), 800).lower()
    best = 0.0
    for m in re.finditer(r"(3d|cgi|render)[a-z ]{0,20}?(?:\d+\s*/\s*\d+\s*)?~?\s*(\d{1,3}(?:\.\d+)?)\s*%", ev):
        best = max(best, float(m.group(2)) / 100.0)
    return min(0.9, best)


def picture_share(spec: dict) -> tuple:
    """(share of the runtime whose GROUND is a picture — footage, photos, 3D renders, share of renders alone):
    graphics that sit ON footage or renders are not full-screen graphics."""
    fo = spec.get("footage") if isinstance(spec.get("footage"), dict) else {}
    share = _num(fo.get("share"), None)
    if share is not None and share > 1:
        share /= 100.0
    rs = renders_share(spec)
    if share is None:
        return (None, rs)
    return (round(min(0.95, share + rs), 2), rs)


def motion_notes(spec: dict) -> str:
    """The reference's transitions and camera in a few lines for the edit director (pacing notes) and TERRA."""
    rows = []
    for t in spec.get("transitions") or []:
        if isinstance(t, dict) and t.get("name"):
            dur = _num(t.get("dur"), None)
            rows.append(f"{human(t['name']).lower()}" + (f" ({dur:g} s)" if dur else "")
                        + (f" — {clip(t.get('when'), 90)}" if t.get("when") else ""))
    cam = spec.get("camera") if isinstance(spec.get("camera"), dict) else {}
    out = ("Transitions: " + "; ".join(rows[:8]) + ".") if rows else ""
    if cam:
        moves = [f"{human(m.get('name')).lower()} ({_num(m.get('dur'), 0):g} s) — {clip(m.get('when'), 70)}"
                 for m in cam.get("moves") or [] if isinstance(m, dict) and m.get("name")]
        out += (" " if out else "") + "Camera: " + clip(cam.get("idle"), 260) + (
            ("; moves: " + "; ".join(moves[:6])) if moves else "") + (
            "; motion blur on fast moves" if cam.get("motion_blur") else "") + "."
    return out.strip()


def transition_keys(spec: dict) -> dict:
    """Engine knobs the reference's transitions map onto: a dip to white (pacing.white_fade), light leaks (look.leak),
    the footage zoom (look.zoom: 'alternate' when the camera pushes in and pulls out)."""
    out = {}
    for t in spec.get("transitions") or []:
        if not isinstance(t, dict):
            continue
        blob = (_s(t.get("name")) + " " + _s(t.get("look"))).lower().replace("_", " ")
        if re.search(r"white", blob) and re.search(r"flash|fade|dip|wash|bloom", blob):
            out["white_fade"] = round(max(0.15, min(0.6, _num(t.get("dur"), 0.3) or 0.3)), 2)
        if "light leak" in blob or re.search(r"\bleak\b", blob):
            out["leak"] = True
    cam = _s(spec.get("camera"), 800).lower()
    if re.search(r"push(?:es)?[- ]in[^.;]{0,40}pull(?:s)?[- ]?(?:back|out)|in and out|alternat", cam):
        out["zoom"] = "alternate"
    return out


def pacing(spec: dict, shape: str) -> dict:
    p = spec.get("pacing") if isinstance(spec.get("pacing"), dict) else {}
    wpm = max(110.0, min(220.0, _num(p.get("wpm"), 150.0)))
    cpm = _num(p.get("cuts_per_min"), 14.0) or 14.0
    share, _rs = picture_share(spec)
    gfx = 1.0 - share if share is not None else 0.5
    hold = _num(p.get("longest_hold_s"), 9.0) or 9.0
    tk = transition_keys(spec)
    out = {"wpm": round(wpm), "cut_s": round(max(1.6, min(8.0, 60.0 / cpm)), 1), "punch": False,
           "white_fade": tk.get("white_fade", 0.0),
           "cold_open_s": 0, "graphic_dur_s": round(max(3.0, min(8.0, 60.0 / cpm * 1.6)), 1),
           "graphic_max_s": round(max(6.0, min(14.0, hold)), 1)}
    out["graphic_max_s"] = max(out["graphic_max_s"], out["graphic_dur_s"] + 1.0)
    if shape in ("footage_kit", "illustration", "presenter"):
        out.update({"graphic_every_min": round(max(0.2, min(2.0, 1.0 / max(0.5, gfx * 3))), 2),
                    "graphic_ratio": round(max(0.1, min(0.9, gfx)), 2),
                    "scene_share_hook": round(max(0.35, min(0.95, gfx + 0.1)), 2),
                    "scene_share_body": round(max(0.25, min(0.9, gfx)), 2)})
    else:
        out.update({"graphic_every_min": 0, "graphic_ratio": 0.0})
    hook = _num(p.get("hook_s"), None)
    if hook and 10 <= hook <= 120:
        out["hook_s"] = round(hook)
    rules = [f"{g.get('type')}: {clip(g.get('when_used'), 160)}" for g in devices(spec, ("A", "B")) if g.get("when_used")]
    mn = motion_notes(spec)
    body = (("Copied style — when each device appears (measured on the reference): " + "; ".join(rules) + ".")
            if rules else "")
    if mn:                                    # transitions + camera, kept whole: they go first when the text is long
        body = (mn + ("\n" + body if body else ""))
    if body:
        out["body_notes"] = clip(body, 2400)
    hs = _s((spec.get("script") or {}).get("hook_shape"), 400)
    if hs or mn:
        out["hook_notes"] = clip(("The reference's hook: " + hs + "\n" if hs else "") + mn, 1200)
    return out


def features(spec: dict, shape: str, engine: str = "") -> dict:
    fo = spec.get("footage") if isinstance(spec.get("footage"), dict) else {}
    src = _s(fo.get("sources")).lower()
    share = _num(fo.get("share"), 0.0) or 0.0
    share = share / 100.0 if share > 1 else share
    yt = share > 0.05 and any(w in src for w in ("youtube", "archiv", "news", "real", "documentary", "footage", "clip"))
    stock = "stock" in src
    # 3D renders / CGI as a main picture (a megaproject's fly-throughs): AI pictures stand in for them, so those
    # stretches stay bright full-frame pictures instead of becoming graphics scenes on an empty ground
    renders = renders_share(spec) >= 0.15 or bool(_RENDER.search(src))
    ai = shape == "illustration" or renders or any(w in src for w in ("ai ", "generated", "illustrat", "drawn", "painting"))
    if shape == "map_world":
        if engine == "meridian":
            return {"offered": ["youtube", "stock", "maps", "sound", "spotlight"], "on": ["maps", "sound"] + (["youtube"] if yt else []),
                    "prefer": "youtube"}
        return {"offered": ["maps", "sound"], "on": ["maps", "sound"], "prefer": "maps"}
    on = ["motion", "sound"] + (["youtube"] if yt else []) + (["stock"] if stock or not (yt or ai) else []) + \
         (["ai_images"] if ai else [])
    if shape == "presenter":
        on.append("avatar")
    offered = sorted(set(on) | {"youtube", "stock", "ai_images", "motion", "sound"} | ({"avatar"} if shape == "presenter" else set()))
    return {"offered": offered, "on": on, "prefer": "youtube" if yt else ("stock" if stock else "youtube")}


# ── the channel's voice on paper: outline + script prompts carrying the reference's script shape ───────────────────
# final-check 10-13: the reference's own sponsor slot and plugs are the CHANNEL's business, not its style — a B1M copy's
# script shape said "sponsor integration (85-92%)" / "sponsor read-in, podcast cross-promo mention" and the sample
# ended "Today's episode is brought to you by [Sponsor]." Such parts are left out of the shape, and the prompts say so.
PLUG = re.compile(r"\b(sponsor\w*|ad[- ]?reads?|brought to you by|promo code|discount code|patreon|merch\w*|"
                  r"newsletter|podcast\w*|cross[- ]?promo\w*|affiliate|channel membership)\b", re.I)
NO_PLUGS = ("No sponsor read, no ad and no plug for a podcast, newsletter, Patreon, merch or another channel — those "
            "belonged to the reference channel (a product of the creator's own, when a video has one, comes with its "
            "own instructions).")


def no_plugs(text: str) -> str:
    """The comma/semicolon parts of a script-shape line that are not a sponsor slot or a plug."""
    parts = re.split(r"\s*[,;]\s*(?![^()]*\))", text or "")
    return ", ".join(x for x in parts if x.strip() and not PLUG.search(x)).strip()


def prompts(spec: dict, shape: str) -> dict:
    sc = spec.get("script") if isinstance(spec.get("script"), dict) else {}
    p = spec.get("pacing") if isinstance(spec.get("pacing"), dict) else {}
    wpm = round(max(110.0, min(220.0, _num(p.get("wpm"), 150.0))))
    one = _s(spec.get("one_line"), 300) or "a faceless documentary channel"
    struct, hook = no_plugs(_s(sc.get("structure"), 1500)), _s(sc.get("hook_shape"), 700)
    rules, chap, end = _s(sc.get("sentence_rules"), 900), _s(sc.get("chapter_shape"), 500), no_plugs(_s(sc.get("ending"), 400))
    show = {"map_world": "an animated map: every beat names the places, regions, routes and numbers the map can show",
            "illustration": "drawn pictures: every beat names a concrete scene a picture can show",
            "presenter": "a presenter between graphics: every beat has a line said to camera and a fact a graphic shows"
            }.get(shape, "real footage and motion graphics: every beat names a person, place, date, object or number "
                         "that footage or a graphic can show")
    outline = (f"You are the head writer of a YouTube channel: {one}.\n\nTITLE: [INSERT TITLE HERE]\nLENGTH: {LENGTH_TOKEN}\n\n"
               f"The narration runs at about {wpm} words a minute: give each beat its word budget from its share of "
               "LENGTH, and keep the whole plan inside LENGTH.\n\n"
               "Plan the video in plain prose as numbered beats (BEAT 1, BEAT 2, ...), each with the facts it states and "
               f"what is on screen. The picture is {show}.\n"
               + (f"\nTHE SHAPE OF THIS CHANNEL'S VIDEOS (copy the structure, never the reference's words or topic):\n{struct}\n" if struct else "")
               + (f"\nTHE HOOK:\n{hook}\n" if hook else "")
               + (f"\nCHAPTERS:\n{chap}\n" if chap else "")
               + (f"\nTHE ENDING:\n{end}\n" if end else "")
               + "\nEverything is real: real people, places, dates and numbers you are certain of; disputed figures are "
                 "rounded and said with \"around\". Never invent a quote.\n" + NO_PLUGS)
    script = ("Write the complete narration for this video from the plan below.\n\nTHE PLAN:\n[INSERT OUTLINE HERE]\n\n"
              "LENGTH: [INSERT TARGET LENGTH].\n\nHOW IT SOUNDS\n"
              f"- About {wpm} words a minute when read aloud: write to that rhythm.\n"
              + (f"- Sentence rules measured on the reference: {rules}\n" if rules else "")
              + (f"- The opening follows the hook shape: {hook}\n" if hook else "")
              + (f"- The ending: {end}\n" if end else "")
              + "- Every sentence carries something concrete the picture can show: a name, a place, a date, a number, an object.\n"
                "- Real facts only. No invented quotes or figures.\n"
                "- Plain spoken text only: no stage directions, no speaker labels, no lists. "
                + ("Chapter lines start with \"## \" on their own line.\n" if chap else "No headings.\n")
              + "- Write dates and numbers the way a narrator reads them aloud.\n"
                "- Never say \"in this video\"; never copy the reference video's wording, jokes or catchphrases.\n"
                f"- {NO_PLUGS}")
    return {"outline": outline, "script": script}


def craft_kind(spec: dict) -> str:
    blob = _s(spec.get("script"), 2000).lower()
    teach = sum(w in blob for w in ("how to", "steps", "tutorial", "tips", "you will learn", "explainer", "teach"))
    story = sum(w in blob for w in ("story", "cold open", "narrative", "character", "chronolog", "mystery", "history"))
    return "teaching" if teach > story else "story"


def card_text(spec: dict, shape: str) -> tuple:
    """(description, tagline, points) for the card and the art director — plain words: no snake_case ids, px, hex or
    coordinates, never cut mid-word, never the channel's own mark (identity devices are left out)."""
    one = _s(spec.get("one_line"), 600)
    gfx = devices(spec)
    names = [human(g.get("name") or g.get("type")).lower() for g in gfx[:8]]
    looks = [f"{human(g.get('name') or g.get('type'))} — {clip(human(g.get('look')), 50).lower()}" for g in gfx[:4]
             if g.get("look")]
    fo = spec.get("footage") if isinstance(spec.get("footage"), dict) else {}
    src = [str(x) for x in (fo.get("sources") if isinstance(fo.get("sources"), list) else [fo.get("sources")])
           if x and str(x).lower() not in ("none", "n/a")]
    cap = spec.get("captions") if isinstance(spec.get("captions"), dict) else {}
    g = spec.get("grade") if isinstance(spec.get("grade"), dict) else {}
    capmode = str(cap.get("mode") or "").lower()
    desc = " ".join(x for x in (
        clip(one, 300),
        ("Signature graphics: " + ", ".join(names) + ".") if names else "",
        ("Footage: " + ", ".join(src[:5]) + (f" — {clip(fo.get('treatment'), 160)}" if fo.get("treatment") else "")
         + ".") if src else "",
        ("Grade: " + clip(g.get("look"), 200).rstrip(".") + ".") if g.get("look") else "",
        ("No captions." if capmode in ("none", "off", "no") else (f"Captions: {capmode} at the bottom." if capmode else "")),
    ) if x)
    points = looks or [clip(one, 60)]
    pr = spec.get("presenter") if isinstance(spec.get("presenter"), dict) else {}
    if shape == "presenter" and _num(pr.get("per_min"), None):
        lays = [x for x in pr.get("layouts") or [] if x in AV_LAYOUTS]
        points.insert(0, f"AI presenter on screen about {int(round(_num(pr.get('per_min'), 18)))} s of every minute"
                         + (f" ({', '.join(lays)})" if lays else ""))
        desc = (f"An AI avatar style: a presenter talks to camera about {int(round(_num(pr.get('per_min'), 18)))} s of "
                "every minute, like the reference — you pick your own presenter. " + desc)
    share, rs = picture_share(spec)
    if shape != "map_world" and share:
        fs = max(0.0, share - rs)
        points.append("Picture: " + ", ".join(x for x in (f"about {fs:.0%} footage" if fs >= 0.05 else "",
                                                        f"about {rs:.0%} 3D renders" if rs >= 0.05 else "") if x))
    return clip(desc, 1400), clip(one, 120), [clip(p, 90) for p in points[:5] if p and not p.endswith(": ")]


SHAPE_WORDS = {"map_world": "animated map explainers", "footage_kit": "documentary explainers",
               "illustration": "illustrated explainers", "presenter": "AI avatar videos"}


def label_for(spec: dict, name: str, shape: str, engine: str) -> str:
    """'NAME — what it makes' like every shipped card (never '— copied style')."""
    sub = _s(spec.get("learned_name"), 60)
    if not sub or sub.lower() == name.lower():
        sub = {"meridian": "dark-satellite map explainers"}.get(engine) or SHAPE_WORDS.get(shape, "explainers")
    return f"{name.upper()} — {sub.lower()}"


def cost_line(shape: str, engine: str, feats: dict, av: dict = None) -> str:
    """One honest line like the shipped cards: TERRA / MERIDIAN copies cost what their engine costs; a kit style is
    priced from features.prices() for the switches it ticks (the services in this computer's .env)."""
    if engine in ("terra", "meridian"):
        try:
            c = json.loads((FR / "styles" / f"{engine}.json").read_text(encoding="utf-8")).get("cost")
            if c:
                return str(c)
        except (OSError, ValueError):
            pass
    try:
        import features as F
        P = F.prices()
        per = float((P.get("voice") or {}).get("per_min") or 0)
        parts = ["the voice"]
        for k in feats.get("on") or []:
            if k == "ai_images":
                per += 2.5 * float(P.get("picture") or 0.02)
                parts.append("AI pictures")
            elif k in ("youtube", "stock") and float(((P.get("features") or {}).get(k) or {}).get("per_min") or 0):
                per += float(((P.get("features") or {}).get(k) or {}).get("per_min") or 0)
                parts.append("footage watching" if k == "youtube" else "stock footage")
            elif k == "avatar" and av:
                # the presenter is billed by the second it is on screen: per_min seconds of every minute
                ps = float(((P.get("flat") or {}).get("avatar") or {}).get("per_second") or 0.0194)
                per += ps * float(av.get("per_min") or 18)
                parts.append(f"the presenter ~{int(av.get('per_min') or 18)} s a minute")
        return (f"about ${max(0.01, per):.2f} a minute ({', '.join(dict.fromkeys(parts))}); the copied graphics are "
                "drawn on your computer")
    except Exception:                                           # noqa: BLE001
        return "about $0.10-0.50 a minute (the voice and footage); the copied graphics are drawn on your computer"


def thumbnail(spec: dict, acc: list) -> dict:
    th = spec.get("thumbnail") if isinstance(spec.get("thumbnail"), dict) else {}
    brief = _s(th.get("brief") or th, 700) or (
        f"In the copied look: {clip(spec.get('one_line'), 160)}. Palette {', '.join(acc[:3])}; two to four words of "
        f"headline in the channel's title face; one clear subject; no logos, no channel names.")
    return {"brief": brief, "accent": acc[0], "note": "Send Claude five thumbnails you like and ask it to rewrite this brief."}


# ── an AI avatar style: the default AI avatar style's presenter, paced like the reference ────────────────────────
AV_LAYOUTS = ("full", "inset", "split")          # what avatar.assign_shots can lay out


def avatar_look(spec: dict) -> dict:
    """look.avatar for a presenter copy: the default AI avatar style's presenter settings (HeyGen, its camera
    set-ups), with the reference's MEASURED pace — seconds on screen per minute, how long one appearance lasts and the
    layouts it uses (spec.presenter, from measure.presenter_track). Never the reference's face: the user picks or makes
    their own presenter in AI Avatars."""
    try:
        ws = json.loads((FR / "styles" / "workshop.json").read_text(encoding="utf-8"))
        av = dict((ws.get("look") or {}).get("avatar") or {})
    except (OSError, ValueError):
        av = {}
    av.setdefault("provider", "heygen")
    pr = spec.get("presenter") if isinstance(spec.get("presenter"), dict) else {}
    per_min = _num(pr.get("per_min"), None)
    if per_min:
        av["per_min"] = int(round(max(6.0, min(45.0, per_min))))      # 45 s a minute: room left for the cutaways
    win = _num(pr.get("window_s"), None)
    if win:
        av["window_s"] = int(round(max(4.0, min(20.0, win))))
    lays = [x for x in (pr.get("layouts") or []) if x in AV_LAYOUTS]
    if lays:
        av["layouts"] = lays if "full" in lays else ["full"] + lays
    av.setdefault("per_min", 18)
    av.setdefault("window_s", 11)
    av.setdefault("layouts", ["full"])
    av["copied_pace"] = bool(per_min)
    return av


# ── the whole style file ───────────────────────────────────────────────────────────────────────────────────────────
SHAPES = ("footage_kit", "map_world", "illustration", "presenter")


def shape_of(spec: dict) -> str:
    s = str(spec.get("shape") or "").lower().strip()
    if s in SHAPES:
        return s
    maps = spec.get("maps") if isinstance(spec.get("maps"), dict) else {}
    return "map_world" if str(maps.get("use") or "").lower() in ("main", "always", "whole", "primary") else "footage_kit"


def safe_url(u) -> str:
    """Only an http(s) link reaches the card (it is rendered as an href): anything else is dropped."""
    u = str(u or "").strip()
    return u if re.match(r"^https?://[^\s\"'<>]{3,500}$", u, re.I) else ""


def style_json(spec: dict, slug: str, src: dict, job_id: str, depth: str, kit: str = "", mapcfg: dict = None) -> dict:
    shape = shape_of(spec)
    acc, warn, good, dark = accents(spec)
    pshare, _rs = picture_share(spec)
    if dark and shape in ("footage_kit", "presenter") and (pshare or 0) >= 0.5:
        dark = False                    # the dark swatch is a card's ground; the picture is footage / renders
    # the title face: SPEC_SHAPE's roles are hero | label | body | number | caption | mono
    tfam, _ = face(font_for(spec, ("hero", "title", "headline", "display", "heading")) or "Montserrat", "Montserrat")
    snd, music = sound(spec, shape)
    desc, tag, points = card_text(spec, shape)
    name = _s(spec.get("name"), 40) or slug
    engine = (mapcfg or {}).get("engine", "")
    tex = (_s(spec.get("grade")) + " " + _s(spec.get("frame"))).lower()
    skins = ["noir"] if dark else (["paper"] if re.search(r"paper|parchment|sepia", tex) else [])
    tk = transition_keys(spec)
    dv = dust_vignette(spec)
    if tk.get("leak"):
        dv["leak"] = True
    look = {"title_font": f"'{tfam}', sans-serif", "title_weight": "900" if heavy_file(tfam) else "700",
            "accent": acc, "warn": warn, "good": good, "skins": skins,
            "caption_accent": ass_bgr(acc[0]), "captions": captions(spec, acc),
            "footage_grade": grade_filter(spec.get("grade") or {}), **dv,
            "encode": {"preset": "medium", "tune": "animation" if shape != "footage_kit" else "film", "crf": 19},
            "cinema": cinema(spec, shape), "sound": snd}
    if tk.get("zoom"):
        look["zoom"] = tk["zoom"]
    if music:
        look["music"] = music
    if dark:
        look["dark"] = True
    if kit:
        look.update({"graphics": "kit", "kit": kit, "director": True})
    fo = spec.get("footage") if isinstance(spec.get("footage"), dict) else {}
    if shape in ("footage_kit", "presenter") and fo:
        avoid = [_s(a, 120) for a in spec.get("avoid") or [] if not IDENTITY.search(_s(a))][:6]
        look["footage_taste"] = (_s([fo.get("sources"), fo.get("treatment")], 500) + ". Never another channel's graphics, "
                                 "logos, watermarks or burned-in captions." + (" Avoid: " + "; ".join(avoid) if avoid else ""))
        hook = _num((spec.get("pacing") or {}).get("hook_s"), 60) or 60
        look["youtube"] = {"hook_s": int(hook), "hook_window_s": 16, "window_s": 30, "candidates": 3, "repeat": False}
    if shape == "presenter":
        look["avatar"] = avatar_look(spec)
    if shape == "map_world":
        look["maps"] = False
        look["cinema"] = {**look["cinema"], "chapter_cards": False, "labels": False}
        if engine:
            look[engine] = dict((mapcfg or {}).get("cfg") or {"on": True})
    look["options_note"] = (f"Copied style ({'AI avatar' if shape == 'presenter' else shape.replace('_', ' ')}): "
                            + (clip(spec.get("one_line"), 200) or name)
                            + ". Made by the style copier from your reference — refine it with Claude Code."
                            + (" Pick your own presenter in AI Avatars: the reference's presenter is never copied."
                               if shape == "presenter" else ""))
    feats = features(spec, shape, engine)
    st = {"name": slug, "order": 200, "label": label_for(spec, name, shape, engine), "description": desc,
          "tagline": tag, "points": points, "script_craft": craft_kind(spec), "cost": cost_line(shape, engine, feats, look.get("avatar")),
          "render_x": 8 if engine == "terra" else 6 if engine == "meridian" else 3.0, "language": "English",
          "voice": voice(spec), "features": feats, "look": look,
          "pacing": pacing(spec, shape), "stock_queries": [], "prompts": prompts(spec, shape),
          "thumbnail": thumbnail(spec, acc), "tab": "avatar" if shape == "presenter" else "production",
          "draft": True,
          "copied": {"source": src.get("kind") or "", "url": safe_url(src.get("url")), "title": _s(src.get("title"), 200),
                     "created": round(time.time(), 1), "depth": depth, "job": job_id, "shape": shape,
                     "engine": engine or ("kit" if kit else ""), "kit": kit, "fidelity": None}}
    if shape == "map_world" and engine == "meridian":
        st["chapters"] = {"pause_s": 4.0}
    names = [src.get("channel"), src.get("uploader"), src.get("handle")]
    return scrub_all(st, [n for n in names if n])
