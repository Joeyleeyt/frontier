#!/usr/bin/env python3
"""creative.py — the CREATIVE kit (autostyle v2): one documentary design system per TITLE.

The look arrives as tokens in `look.creative` (written by lookreg.creative.adapt from the title's genome): the world
(ground), motion grammar, texture, glow family + strength, the font pairing, text animations, placement, palette roles,
the scene types the director may use and the hero scene. This module is the kit's Python half:

    KIT_ENTRY             kits.KITS["creative"] (fonts by alias, palette, types, min_s, libs, a prompt built from the
                          title's types_on — read through the running engine's style, so the director sees only them)
    tokens(look)          look.creative validated + default-filled (unknown ids fall back, colours checked, fonts
                          resolved to bundled files and weights) — the JS never sees an id it cannot draw
    reskin(kit, sc, look, js) -> (js, font_remap)
                          kits.build_html's hook: the creative kit gets S.tok / S.comp / S.d0; ANY other kit gets
                          look.kit_palette over its palette (P.* keys + its colour literals) and look.kit_fonts by alias
    media(engine, job, k, at, sc, pick, tmp, look, log)
                          kits.generate's ground builder for creative scenes: a 1920 still of the sharpest frame of
                          the footage at that moment, the real clip itself as VP9 for footage_moving, real photos of
                          the named people (photofx, one face per person per video); False = leave the scene out
    finish(job)           motion/kit_footage.json (the clips the moving grounds play: the timeline leaves them out)
                          and every scene's .sfx.json (quiet, motivated cues instead of the generic whoosh)
    sound_marks(sc)       [(second, cue, dB)] of one scene

    python3 creative.py sheet [--worlds a,b,c] [--scenes x,y] [--out DIR]   contact sheet: scene x world (960x540)
    python3 creative.py strip [--world w] [--out DIR]                      4-frame motion strips of every scene
    python3 creative.py check                                              one frame of every scene x world (JS errors)
    python3 creative.py motion                                             camera speed profile per motion grammar
"""
import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_DIR = HERE / "assets" / "kits"
FONT_DIRS = (HERE / "assets" / "fonts", KIT_DIR / "fonts")
W, H = 1920, 1080

try:
    from lookreg import creative as REG
except Exception:                                       # noqa: BLE001 - registry-less copy: defaults only
    REG = None

# ── fonts: the kit's CSS aliases, each a pairing slot; files resolved per title ───────────────────────────────────
ALIASES = {"Cr Head": "head", "Cr Body": "body", "Cr Cond": "cond", "Cr Serif": "serif", "Cr Mono": "mono",
           "Cr Display": "display", "Cr Stamp": "stamp", "Cr Hand": "hand"}
DEFAULT_FONTS = [
    ("Cr Head", "PlayfairDisplay.ttf", "100 900", "normal"), ("Cr Head", "PlayfairDisplay-Italic.ttf", "100 900", "italic"),
    ("Cr Body", "InterVar.ttf", "100 900", "normal"),
    ("Cr Cond", "BarlowCondensed-SemiBold.ttf", "100 650", "normal"), ("Cr Cond", "BarlowCondensed-Bold.ttf", "651 900", "normal"),
    ("Cr Serif", "EB-Garamond.ttf", "100 900", "normal"), ("Cr Serif", "EB-Garamond-Italic.ttf", "100 900", "italic"),
    ("Cr Mono", "CourierPrime.ttf", "100 599", "normal"), ("Cr Mono", "CourierPrime-Bold.ttf", "600 900", "normal"),
    ("Cr Display", "InterDisplay-Black.ttf", "100 900", "normal"),
    ("Cr Stamp", "SairaStencilOne.ttf", "100 900", "normal"),
    ("Cr Hand", "Caveat.ttf", "100 900", "normal"),
]
DEFAULT_FAMILIES = {"head": "Playfair Display", "body": "Inter SemiBold", "cond": "Barlow Condensed SemiBold",
                    "serif": "EB Garamond", "mono": "Courier Prime", "display": "Inter Display Black",
                    "stamp": "Saira Stencil One", "hand": "Caveat"}
# the weight a VARIABLE face is set at in each slot (static faces keep their own weight)
VAR_WEIGHT = {"head": 560, "body": 500, "cond": 560, "serif": 460, "mono": 420, "display": 820, "stamp": 400,
              "hand": 620}
VAR_FAMILY_WEIGHT = {("Cinzel", "head"): 620, ("EB Garamond", "head"): 520, ("Lora", "head"): 600,
                     ("Oswald", "head"): 560, ("Oswald", "cond"): 520, ("Roboto Condensed", "cond"): 620,
                     ("Roboto Slab", "head"): 640, ("Kode Mono", "mono"): 480, ("Playfair Display", "head"): 560}
_INTER_W = {"Inter": 700, "Inter SemiBold": 600, "Inter ExtraBold": 800, "Inter Black": 900}

# ── scene types (lookreg.creative.SCENES; kitdata adds data types through an optional creative_data.py) ──────────
_CORE = {"title": (4.6, 2.0), "chapter": (4.4, 2.0), "person": (5.2, 2.0), "place": (4.8, 2.0), "date": (4.0, 2.0),
         "quote": (6.0, 2.6), "statement": (4.2, 2.0), "document": (6.4, 3.0), "evidence_board": (7.0, 3.0),
         "list": (5.6, 2.6)}
if REG is not None:
    for _t, _e in REG.SCENES.items():
        if _e["params"].get("implemented") and _t in _CORE:
            _CORE[_t] = (float(_e["params"]["s"]), float(_e["params"]["min_s"]))
DATA = {}
try:                                                    # kitdata (wave 3): {type: {"s", "min_s", "prompt", "marks"}}
    import creative_data as _cd                         # noqa: E402
    DATA = dict(getattr(_cd, "TYPES", {}) or {})
except Exception:                                       # noqa: BLE001 - not built yet: the core types only
    _cd = None

TYPE_PROMPT = {
    "title": ("the film's title card, once, right after the cold open (text = the title as written, sub = place and "
              "year, kicker = a short line above it, or nothing)",
              '{"type": "title", "text": "Apollo 13", "sub": "Houston · April 1970", "kicker": "A failure in space"}'),
    "person": ("a REAL named person enters the story: subject = their full name, query = a precise photo search "
               "(name + year + occasion) — the kit shows their real photograph, never anyone else's",
               '{"type": "person", "name": "Gene Kranz", "role": "Flight director", "years": "Mission Control, 1970", '
               '"subject": "Gene Kranz", "query": "Gene Kranz flight director 1970"}'),
    "place": ("the story moves to a named place: the place, its region or country, the year, real coordinates when "
              "known (the footage of that moment stays visible under it)",
              '{"type": "place", "place": "Mission Control", "region": "Houston, Texas", "year": "1970", '
              '"coords": "29.559° N, 95.089° W"}'),
    "date": ("a date that turns the story — day month year as said, and what happened in a few words",
             '{"type": "date", "date": "13 April 1970", "label": "An oxygen tank explodes", "place": "200,000 miles '
             'from Earth"}'),
    "quote": ("words a real person said or wrote, quoted EXACTLY (never paraphrased, never invented) with who said "
              "it; subject + query fetch the speaker's real photo",
              '{"type": "quote", "text": "Houston, we\'ve had a problem.", "who": "Jim Lovell", "role": "Commander", '
              '"year": "1970", "mark": "a problem", "subject": "Jim Lovell", "query": "Jim Lovell Apollo 13 1970"}'),
    "statement": ("ONE hard fact in at most 12 words that the narration builds on — never the narration retyped, "
                  "never an opinion; key = the words that carry it",
                  '{"type": "statement", "line": "Three men. Four days. A spacecraft built for two.", '
                  '"key": "built for two"}'),
    "document": ("the key lines of a REAL document (a cable, memo, transcript, court filing, report) quoted from it; "
                 "mark = the line that matters; redact = words that were really redacted; stamp = its real marking",
                 '{"type": "document", "title": "Air-to-ground transcript", "from": "NASA", "date": "13 April 1970", '
                 '"lines": ["55:55:19 Swigert: Okay, Houston, we\'ve had a problem here.", "55:55:28 Houston: This is '
                 'Houston. Say again, please.", "55:55:35 Lovell: Houston, we\'ve had a problem."], "mark": '
                 '"we\'ve had a problem here", "redact": [], "stamp": ""}'),
    "evidence_board": ("how 3-6 real people, places or organisations connect (who knew whom, who paid whom): each "
                       "item a real name with subject + query for its photo; links = pairs of item indexes",
                       '{"type": "evidence_board", "title": "Who decided", "items": [{"label": "Gene Kranz", "sub": '
                       '"flight director", "subject": "Gene Kranz", "query": "Gene Kranz 1970"}, {"label": "Aquarius", '
                       '"sub": "the lunar module"}, {"label": "Odyssey", "sub": "the command module"}], '
                       '"links": [[0, 1], [0, 2]]}'),
    "list": ("3-6 real items the story counts (names, demands, charges, parts): strike = indexes the story crosses "
             "off, mark = the index that matters",
             '{"type": "list", "title": "What still worked", "items": ["Aquarius power", "Oxygen for 45 hours", '
             '"One radio link"], "strike": [], "mark": 1}'),
}


def _active_look() -> dict:
    """The look of the style the running engine is making a video for ({} outside a run)."""
    for name in ("make_video", "__main__"):
        mv = sys.modules.get(name)
        if mv is None or not hasattr(mv, "STYLE_INFO"):
            continue
        st = str(getattr(mv, "_STYLE_NOW", "") or "")
        look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(st) or {}).get("look") or {}
        if isinstance(look, dict) and look:
            return look
    return {}


def types_on(look: dict) -> list:
    cre = (look or {}).get("creative") if isinstance((look or {}).get("creative"), dict) else {}
    have = list(_CORE) + list(DATA)
    want = [t for t in (cre.get("types_on") or []) if t in have and t != "chapter"]
    return want or [t for t in _CORE if t not in ("chapter", "evidence_board")]


def prompt_for(look: dict) -> str:
    """The director's block for this title: only the types it allows, one JSON example each (kits.samples reads them)."""
    cre = (look or {}).get("creative") if isinstance((look or {}).get("creative"), dict) else {}
    on = types_on(look) if look else [t for t in _CORE if t != "chapter"]
    hero = str(cre.get("hero") or "")
    lines = []
    for t in on:
        desc, ex = TYPE_PROMPT.get(t) or (str((DATA.get(t) or {}).get("desc") or t), str((DATA.get(t) or {}).get("prompt") or ""))
        if not ex:
            continue
        lines.append(f"- {t}{' (THIS FILM’S SIGNATURE: use it where it is earned, a few times)' if t == hero else ''}: {desc}")
        lines.append(ex)
    head = ("Real footage is the hero of this film: most parts get NO graphic. A graphic only where a name, a place, "
            "a date, a quote, a document or one hard fact is said — and never the same type twice in a row. Every text "
            "is real (names, numbers, dates, quotes as said or written); a person scene needs subject + query.")
    return head + "\n" + "\n".join(lines)


def _label(look: dict) -> str:
    cre = (look or {}).get("creative") if isinstance((look or {}).get("creative"), dict) else {}
    g = str(cre.get("ground") or "")
    desc = ((REG.GROUNDS.get(g) or {}).get("desc") if REG is not None else "") or "a quiet cinematic documentary look"
    concept = str(cre.get("concept") or "").strip()
    return f"CREATIVE — {concept + ' — ' if concept else ''}{desc.split(' — ')[0]}"


class _KitEntry(dict):
    """kits.KITS["creative"]: a plain dict whose prompt and label follow the title the engine is working on."""

    def __getitem__(self, k):
        if k == "prompt":
            return prompt_for(_active_look())
        if k == "label":
            return _label(_active_look())
        return dict.__getitem__(self, k)

    def get(self, k, d=None):
        if k in ("prompt", "label"):
            return self[k]
        return dict.get(self, k, d)


_TYPES = {t: s for t, (s, _m) in _CORE.items()}
_TYPES.update({t: float((v or {}).get("s") or 5.0) for t, v in DATA.items()})
_MIN = {t: m for t, (_s, m) in _CORE.items()}
_MIN.update({t: float((v or {}).get("min_s") or 2.0) for t, v in DATA.items()})
KIT_ENTRY = _KitEntry({
    "label": "CREATIVE",
    "fonts": DEFAULT_FONTS,
    "palette": {"ground": "#060606", "ink": "#F1EDE4", "accent": "#C9A45C"},
    "types": _TYPES,
    "min_s": _MIN,
    "libs": ["lib/cr_core.js", "lib/cr_ground.js", "lib/cr_text.js", "lib/cr_parts.js", "creative_data.js"],
    "prompt": "",
    # one Chromium page at a time for this kit (kits.generate reads it): its pages embed 12 faces and, for the moving
    # world, a VP9 clip (3-8 MB) — the Mac kernel-panicked under parallel Chromium renders; raise it once a full-quality
    # render has been measured
    "max_workers": 1,
})

# ── token validation ─────────────────────────────────────────────────────────────────────────────────────────────
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_GRADES = ("clean709", "natural", "bleach_bypass", "kodachrome_warm", "cold_steel", "tungsten_night", "teal_steel",
           "golden_hour", "mono_silver", "archive_sepia")


def _fonts_rows() -> dict:
    try:
        from lookreg import fonts as _f
        return _f.load()
    except Exception:                                   # noqa: BLE001
        return {}


def _ignored(rel: str) -> bool:
    try:
        from lookreg import pairings as _p
        return bool(_p._ignored(rel))
    except Exception:                                   # noqa: BLE001
        return False


def _font_file(name: str) -> Path:
    for d in FONT_DIRS:
        f = d / Path(name).name
        if f.exists():
            return f
    return None


def _wt(desc) -> int:
    nums = [int(x) for x in re.findall(r"\d+", str(desc))]
    return int(sum(nums) / len(nums)) if nums else 400


def _resolve(family_or_file: str, weight: int, italic: bool) -> str:
    """A bundled font file (name) for a family at a weight / style, or "" when nothing ships for it."""
    v = str(family_or_file or "").strip()
    if not v:
        return ""
    if v.lower().endswith((".ttf", ".otf")):
        f = _font_file(v)
        return f.name if f is not None and not _ignored(str(f.relative_to(HERE))) else ""
    if v in _INTER_W:                                   # every Inter weight comes from the one variable face
        return "InterVar.ttf" if _font_file("InterVar.ttf") else ""
    rows = [r for r in (_fonts_rows().get("by_family") or {}).get(v) or []
            if (r.get("engines") or {}).get("chromium") and not _ignored(r.get("file") or "")]
    if not rows:
        return ""
    def score(r):
        it = bool(r.get("italic")) or "italic" in str(r.get("style") or "").lower()
        return (0 if it == italic else 1, 0 if r.get("variable") else 1, abs(int(r.get("weight") or 400) - weight))
    best = sorted(rows, key=score)[0]
    return Path(best["file"]).name


def _weight_of(family: str, slot: str) -> int:
    if family in _INTER_W:
        return _INTER_W[family]
    rows = (_fonts_rows().get("by_family") or {}).get(family) or []
    if any(r.get("variable") for r in rows):
        return VAR_FAMILY_WEIGHT.get((family, slot), VAR_WEIGHT.get(slot, 500))
    ws = [int(r.get("weight") or 400) for r in rows if not r.get("italic")]
    return max(ws) if ws else VAR_WEIGHT.get(slot, 500)


def tokens(look: dict) -> dict:
    """look.creative -> the tokens the JS reads (S.tok). Every id is checked against the registry; anything unknown or
    unsafe falls back to the world's own default, so a page never throws on a token."""
    look = look or {}
    cre = look.get("creative") if isinstance(look.get("creative"), dict) else {}
    G = dict(REG.GROUNDS) if REG is not None else {}
    if REG is not None:
        G.update(getattr(REG, "PARKED", {}) or {})       # parked worlds stay drawable when a style names one
    ground = str(cre.get("ground") or "")
    if REG is not None:
        ground = (getattr(REG, "RETIRED", {}) or {}).get(ground, ground)     # a retired world is drawn as its twin
    ground = ground if ground in G else "void_black"
    gp = (G.get(ground) or {}).get("params") or {}

    def ok(axis, v, dflt):
        reg = (REG.REGISTRY.get(axis) if REG is not None else {}) or {}
        e = reg.get(v)
        if not e:
            return dflt
        req = (e.get("requires") or {}).get("world")
        return v if not req or ground in req else dflt

    tok = {"ground": ground,
           "motion": ok("motions", str(cre.get("motion") or ""), gp.get("motion", "smooth_drift")),
           "texture": ok("textures", str(cre.get("texture") or ""), gp.get("texture", "grain"))}
    gl = cre.get("glow") if isinstance(cre.get("glow"), dict) else {"family": cre.get("glow")}
    fam = str(gl.get("family") or "none")
    fam = fam if REG is None or fam in REG.GLOW_FAMILIES else "none"
    try:
        stn = max(0.0, min(1.0, float(gl.get("strength", 0.6))))
    except (TypeError, ValueError):
        stn = 0.6
    cap = float(gp.get("glow_cap", 1.0))
    if REG is not None and ground in REG.PAPER + ("cork_board",) and fam not in ("none", "halation"):
        fam = "none"
    tok["glow"] = {"family": fam, "strength": round(min(stn, cap), 3)}
    pal = cre.get("palette") if isinstance(cre.get("palette"), dict) else {}
    if REG is not None:
        roles = {k: v for k, v in pal.items() if k in ("ground", "ink", "paper", "sink", "accent", "accent2", "glow")
                 and isinstance(v, str) and _HEX.match(v)}
        given = {"bg": pal.get("bg"), "ink": pal.get("ink"), "accent": pal.get("accent"),
                 "accent2": pal.get("accent2"), "glow": pal.get("glow")}
        base = REG.palette(ground, {k: v for k, v in given.items() if isinstance(v, str)})
        for k, v in roles.items():                      # explicit roles (adapt already checked them) win
            base[k] = v.upper()
        if REG.contrast(base["ink"], base["ground"]) < 4.5:
            base["ink"] = gp["palette"]["ink"]
        if REG.contrast(base["sink"], base["paper"]) < 4.5:
            base["sink"] = gp["palette"]["sink"]
        tok["palette"] = base
    ta = cre.get("text_anim") if isinstance(cre.get("text_anim"), dict) else {}
    ret = (getattr(REG, "RETIRED_ANIMS", {}) or {}) if REG is not None else {}
    th, tl = str(ta.get("hero") or ""), str(ta.get("label") or "")
    tok["text_anim"] = {"hero": ok("text_anims", ret.get(th, th), gp.get("hero_anim", "mask_wipe")),
                        "label": ok("text_anims", ret.get(tl, tl), gp.get("label_anim", "mask_wipe"))}
    plc = str(cre.get("placement") or "lower_left")
    tok["placement"] = plc if REG is None or plc in REG.PLACEMENTS else "lower_left"
    case = str(cre.get("case") or "upper")
    tok["case"] = case if case in ("upper", "title", "sentence") else "upper"
    tok["hero"] = str(cre.get("hero") or "")
    lg = str(cre.get("lang") or look.get("language") or "en").strip().lower()[:2]
    tok["lang"] = lg if lg in ("en", "cs", "pl", "de") else "en"       # the few words the kit prints itself
    grade = str(cre.get("grade") or ((look.get("fx") or {}).get("grade") if isinstance(look.get("fx"), dict) else "")
                or "")
    tok["grade"] = grade if grade in _GRADES else ""
    fonts = dict(DEFAULT_FAMILIES)
    for slot, fam_ in (cre.get("fonts") or {}).items() if isinstance(cre.get("fonts"), dict) else []:
        if slot in fonts and isinstance(fam_, str) and _resolve(fam_, 500, False):
            fonts[slot] = fam_
    tok["fonts"] = fonts
    tok["fw"] = {slot: _weight_of(f, slot) for slot, f in fonts.items()}
    return tok


def font_remap(kit: str, look: dict, tok: dict = None) -> dict:
    """{(css family, file): new file} — the kit's faces swapped per title (kits._font_css cache key per tuple)."""
    entries = (DEFAULT_FONTS if kit == "creative" else None)
    if entries is None:
        try:
            import kits as _k
            entries = list((_k.KITS.get(kit) or {}).get("fonts") or [])
        except Exception:                               # noqa: BLE001
            entries = []
    if kit == "creative":
        fams = (tok or tokens(look))["fonts"]
        want = {alias: fams.get(slot) for alias, slot in ALIASES.items()}
    else:
        kf = (look or {}).get("kit_fonts") if isinstance((look or {}).get("kit_fonts"), dict) else {}
        want = {str(a): str(v) for a, v in kf.items() if isinstance(v, str) and v.strip()}
    out = {}
    for fam, name, wt, st in entries:
        v = want.get(fam)
        if not v:
            continue
        w = _wt(wt)
        if kit == "creative" and tok and str(wt).strip() == "100 900":   # one face for the alias: the slot's weight
            w = int((tok.get("fw") or {}).get(ALIASES.get(fam, ""), w))
        f = _resolve(v, w, st == "italic")
        if f and f != name:
            out[(fam, name)] = f
    return out


# ── re-skin of the existing kits: palette keys + colour literals ─────────────────────────────────────────────────
LITERALS = {   # extra literals a kit draws a palette role with (":light" / ":core" / ":dim" = derived shades)
    "horizon": {"red": ["#E0434C", "#FF8A93:light"], "amber": ["#F2B84B"], "navy": ["#070E14"]},
    "dossier": {"red": ["#E3231B"], "gold": ["#D9B25F"], "marker": ["#F5E14A"]},
    "hacker": {"green": ["#2FD84A", "#2BE36A", "#3FD35A", "#C8FFC2:core", "#1E6B2E:dim"],
               "red": ["#E8243C", "#FF2340", "#FF8A96:core", "#6B1420:dim"],
               "blue": ["#2F8BFF", "#3C9BFF", "#BFE0FF:core", "#183E6E:dim"]},
}


def _mix(a: str, b: str, p: float) -> str:
    ra = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    rb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(round(x + (y - x) * p)):02X}" for x, y in zip(ra, rb))


def _chromatic(h: str) -> bool:
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    mx, mn = max(r, g, b), min(r, g, b)
    return mx >= 0.2 and (mx - mn) / max(mx, 1e-6) >= 0.25


def _swap(js: str, old: str, new: str) -> str:
    js = re.sub(re.escape(old) + r"(?![0-9A-Fa-f])", new, js, flags=re.I)
    r, g, b = (int(old[i:i + 2], 16) for i in (1, 3, 5))
    nr, ng, nb = (int(new[i:i + 2], 16) for i in (1, 3, 5))
    return re.sub(rf"(rgba?\(\s*){r}\s*,\s*{g}\s*,\s*{b}(?=\s*[,)])", rf"\g<1>{nr},{ng},{nb}", js)


def remap_literals(kit: str, js: str, orig: dict, new: dict) -> str:
    """The kit's JS with the colour literals of every re-skinned palette key replaced (hex and rgb/rgba forms)."""
    extra = LITERALS.get(kit) or {}
    for key, nv in new.items():
        nv = nv.upper()
        lits = []
        ov = str(orig.get(key) or "")
        if _HEX.match(ov) and (_chromatic(ov) or key in extra):
            lits.append((ov.upper(), ""))
        for lit in extra.get(key) or []:
            h, _, how = lit.partition(":")
            lits.append((h.upper(), how))
        done = set()
        for old, how in lits:
            if old in done:
                continue
            done.add(old)
            to = {"": nv, "light": _mix(nv, "#FFFFFF", 0.45), "core": _mix(nv, "#FFFFFF", 0.72),
                  "dim": _mix(nv, "#000000", 0.55)}.get(how, nv)
            js = _swap(js, old, to)
    return js


def comp_of(t: str, tok: dict, sc: dict = None) -> str:
    """The composition a scene type takes for these tokens (a scene's own "comp" wins; then a placement that asks for
    one huge block; then the world's own layout) — the JS keeps the same table as its fallback."""
    if sc and sc.get("comp"):
        return str(sc["comp"])
    if REG is None:
        return ""
    return str((REG.PLACE_COMP.get(t) or {}).get(tok.get("placement") or "") or
               (REG.LAYOUT.get(t) or {}).get(tok.get("ground") or "") or "")


# compositions that need extra libraries in the page (prepended to the kit's JS for that scene only)
_COMP_LIBS = {("place", "globe"): "globe"}


def reskin(kit: str, sc: dict, look: dict, js: str):
    """kits.build_html's hook: (js, font remap or None). The scene dict is changed in place."""
    look = look or {}
    if kit == "creative":
        tok = tokens(look)
        if sc.get("tok_ground") in ((REG.GROUNDS if REG is not None else {}) or {}):
            tok["ground"] = sc.pop("tok_ground")         # a footage world with no footage at this moment
        sc["tok"] = tok
        t = str(sc.get("type") or "")
        sc.setdefault("d0", float(_TYPES.get(t, sc.get("duration") or 5.0)))
        comp = comp_of(t, tok, sc)
        if comp:
            sc["comp"] = comp
        if _COMP_LIBS.get((t, comp)) == "globe":         # real land for the turning globe (d3-geo + Natural Earth)
            try:
                import hacker
                js = hacker.libs("globe") + "\n;\n" + js
            except Exception:                           # noqa: BLE001 - no map data: the page falls back to coordinates
                pass
        return js, (font_remap(kit, look, tok) or None)
    kp = look.get("kit_palette") if isinstance(look.get("kit_palette"), dict) else {}
    kp = {str(k): str(v).upper() for k, v in kp.items() if isinstance(v, str) and _HEX.match(v)}
    if kp:
        try:
            import kits as _k
            orig = dict((_k.KITS.get(kit) or {}).get("palette") or {})
        except Exception:                               # noqa: BLE001
            orig = {}
        sc.setdefault("palette", {}).update(kp)
        js = remap_literals(kit, js, orig, kp)
    remap = font_remap(kit, look) if look.get("kit_fonts") else {}
    return js, (remap or None)


# ── grounds and photos (kits.generate -> media) ──────────────────────────────────────────────────────────────────
_VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
_SHOWN: dict = {}                                       # job -> {"clips": set(names), "scenes": {k: sc}}


def _ff(*args) -> list:
    th = os.environ.get("CREATIVE_FF_THREADS", "").strip()
    return ["ffmpeg", "-y", "-v", "error"] + (["-threads", th] if th.isdigit() else []) + [str(a) for a in args]


def _duration(src: Path) -> float:
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                           capture_output=True, text=True, timeout=60)
        return float(p.stdout.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def _cover(im, w: int = W, h: int = H):
    from PIL import Image
    s = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * s + 0.5)), max(h, int(im.height * s + 0.5))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def _sharpness(im) -> float:
    import numpy as np
    g = np.asarray(im.convert("L").resize((480, max(1, int(480 * im.height / max(1, im.width))))), dtype=np.float32)
    lap = g[1:-1, 1:-1] * -4 + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    return float(lap.var())


def jpeg_uri(im, q: int = 90) -> str:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=q)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def sharp_still(src: Path, tmp: Path, at: float = None, n: int = 5):
    """(1920x1080 PIL image of the sharpest of n frames of a clip, its second) — or the picture itself, cover-cropped."""
    from PIL import Image
    src = Path(src)
    if src.suffix.lower() not in _VIDEO:
        try:
            return _cover(Image.open(src).convert("RGB")), 0.0
        except OSError:
            return None, 0.0
    d = _duration(src)
    if d <= 0:
        return None, 0.0
    tmp.mkdir(parents=True, exist_ok=True)
    best, best_s, best_t = None, -1.0, 0.0
    for i in range(n):
        t = d * (0.12 + 0.76 * i / max(1, n - 1)) if at is None else max(0.0, min(d - 0.05, at + (i - n // 2) * 0.4))
        out = tmp / f"cr_{abs(hash((str(src), i))) % 10 ** 8}.png"
        subprocess.run(_ff("-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", "-vf", "scale=1920:-2:flags=lanczos", out),
                       capture_output=True, timeout=120)
        if not out.exists():
            continue
        try:
            im = Image.open(out).convert("RGB")
            s = _sharpness(im)
        except OSError:
            continue
        finally:
            out.unlink(missing_ok=True)
        if s > best_s:
            best, best_s, best_t = im, s, t
    return (_cover(best), best_t) if best is not None else (None, 0.0)


def moving_clip(src: Path, dur: float, tmp: Path, start: float = 0.0) -> str:
    """The real clip as a VP9 webm data URI (1920x1080, the scene's length): the page seeks it frame by frame."""
    tmp.mkdir(parents=True, exist_ok=True)
    out = tmp / f"cr_{abs(hash((str(src), dur, start))) % 10 ** 8}.webm"
    have = _duration(src)
    st = max(0.0, min(start, max(0.0, have - dur - 0.1)))
    vf = "scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,crop=1920:1080,setsar=1,fps=30"
    subprocess.run(_ff("-ss", f"{st:.3f}", "-i", src, "-t", f"{dur + 0.25:.3f}", "-an", "-vf", vf,
                       "-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-g", "15", "-deadline", "good",
                       "-cpu-used", "4", "-row-mt", "1", "-pix_fmt", "yuv420p", out),
                   capture_output=True, timeout=900)
    if not out.exists() or out.stat().st_size < 2000:
        return ""
    uri = "data:video/webm;base64," + base64.b64encode(out.read_bytes()).decode()
    out.unlink(missing_ok=True)
    return uri


def photo_uri(path, max_side: int = 1400) -> str:
    from PIL import Image
    try:
        im = Image.open(path).convert("RGB")
    except OSError:
        return ""
    s = min(1.0, max_side / max(im.width, im.height))
    if s < 1.0:
        im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    return jpeg_uri(im, 90)


def _person_photo(engine, job: Path, folder: str, who: str, query: str, log=print) -> str:
    """A real photo of `who` (path) — one face per person per video, like kits' tracker / chapter."""
    try:
        import kits as _k
        import photofx
        seen = _k._seen_faces.setdefault(str(job), {})
        photo = photofx.source_photo(engine, who, query, job / "photofx" / folder)
        if photo and str(photo) in seen.get(who.lower(), set()):
            return ""
        if photo:
            seen.setdefault(who.lower(), set()).add(str(photo))
        return str(photo or "")
    except Exception as e:                              # noqa: BLE001 - no photo: the scene keeps its plate / footage
        log(f"  creative: no photo of {who!r} — {str(e)[:100]}")
        return ""


def media(engine, job: Path, k: int, at: float, sc: dict, pick, tmp: Path, look: dict = None, log=print) -> bool:
    """Build the grounds and pictures of one creative scene in place. False = leave it out."""
    t = str(sc.get("type") or "")
    if t == "chapter":
        return False                                    # cinema.py draws the chapter cards on the voice's pause
    tok = tokens(look or {})
    ground = tok["ground"]
    rec = _SHOWN.setdefault(str(job), {"clips": set(), "scenes": {}})
    if k == 0 or rec.get("_k", -1) >= k:
        rec["clips"], rec["scenes"] = set(), {}
    rec["_k"] = k
    src = Path(str(pick[1])) if pick is not None else None
    if t in ("person", "quote") and not sc.get("photo"):
        who = str(sc.get("subject") or (sc.get("name") if t == "person" else sc.get("who")) or "").strip()
        if who and (sc.get("subject") or sc.get("query")):
            p = _person_photo(engine, job, f"kit_{k:02d}", who, str(sc.get("query") or ""), log)
            if p:
                sc["photo"] = photo_uri(p)
    if t == "evidence_board":
        n = 0
        for i, it in enumerate(sc.get("items") or []):
            if not isinstance(it, dict) or it.get("photo") or n >= 4:
                continue
            who = str(it.get("subject") or "").strip()
            if who:
                p = _person_photo(engine, job, f"kit_{k:02d}_{i}", who, str(it.get("query") or ""), log)
                n += 1
                if p:
                    it["photo"] = photo_uri(p, 900)
    if src is not None and src.exists():
        cache = Path(job) / "motion" / "creative_cache"
        try:
            sc["still"] = _cached(cache, ("still", str(src), src.stat().st_size), ".jpg",
                                  lambda: (lambda im: jpeg_uri(im, 90) if im is not None else "")(sharp_still(src, tmp)[0]))
        except Exception as e:                          # noqa: BLE001 - a missing still never costs the scene
            log(f"  creative: no still for {t} — {str(e)[:100]}")
        if ground == "footage_moving" and src.suffix.lower() in _VIDEO:
            dur = float(sc.get("duration") or 5.0)
            uri = _cached(cache, ("clip", str(src), src.stat().st_size, round(dur, 2)), ".webm",
                          lambda: moving_clip(src, dur, tmp))
            if uri:
                sc["clip"] = uri
                rec["clips"].add(src.name)
    if ground in ("footage_sharp", "footage_moving") and not sc.get("still") and not sc.get("clip"):
        sc["tok_ground"] = "charcoal_light"             # no footage at this moment: the quiet charcoal world
    if t in DATA and _cd is not None and hasattr(_cd, "media"):
        try:                                            # kitdata: a data scene fetches / checks its own numbers
            if _cd.media(engine, job, k, at, sc, pick, tmp, look, log=log) is False:
                return False
        except Exception as e:                          # noqa: BLE001 - a broken data hook leaves the scene out
            log(f"  creative: {t} left out — {type(e).__name__}: {str(e)[:100]}")
            return False
    g_now = sc.get("tok_ground") or ground
    rec["scenes"][k] = {"type": t, "duration": sc.get("duration"), "stamp": sc.get("stamp") or "",
                        "items": len(sc.get("items") or []), "_ground": g_now,
                        "_photo": bool(sc.get("photo") or sc.get("still")),
                        "_comp": comp_of(t, dict(tok, ground=g_now), sc), "_anim": dict(tok.get("text_anim") or {}),
                        "_text": {f: sc.get(f) for f in ("text", "title", "sub", "kicker", "name", "role", "years",
                                                         "place", "region", "year", "coords", "date", "label",
                                                         "lines", "who") if sc.get(f)},
                        "_list": [str(x.get("text") or x.get("label") or x.get("name") or "") if isinstance(x, dict)
                                  else str(x) for x in (sc.get("items") or []) if x] if t == "list" else []}
    if t in DATA:                                       # a data scene's marks read its own fields
        rec["scenes"][k].update({kk: v for kk, v in sc.items() if kk not in ("still", "clip", "photo")})
    _stamp(job, k, t, sc, tok)
    return True


KIT_VERSION = "1.1"           # 1.1 (fix round 10-03): every world its own compositions; a new version redraws the clips


def _stamp(job: Path, k: int, t: str, sc: dict, tok: dict) -> None:
    """The scene's cache stamp (SPEC rule 8): the title's tokens + the scene's own fields and pictures. kits.generate
    keeps an existing kit_NN_<type>.mp4 — when the stamp changed (a new look, other words, another picture) the old
    clip is removed here, so the scene is drawn again in the new design."""
    import hashlib
    out = Path(job) / "motion" / f"kit_{int(k):02d}_{t}.mp4"
    st = out.with_name(out.stem + ".cr.json")
    body = json.dumps({"v": KIT_VERSION, "tok": tok, "sc": sc}, sort_keys=True, ensure_ascii=False, default=str)
    key = hashlib.sha1(body.encode("utf-8")).hexdigest()
    try:
        old = st.read_text(encoding="utf-8").strip() if st.exists() else ""
        if out.exists() and old != key:
            out.unlink(missing_ok=True)
        st.write_text(key, encoding="utf-8")
    except OSError:
        pass


def _cached(folder: Path, key: tuple, ext: str, make) -> str:
    """A data URI made once per job and key (the sharp still, the VP9 clip), kept as the raw file (not base64): a
    re-run does not encode again."""
    import hashlib
    mime = {".jpg": "image/jpeg", ".webm": "video/webm"}.get(ext, "application/octet-stream")
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / (hashlib.sha1(json.dumps(key, default=str).encode("utf-8")).hexdigest()[:20] + ext)
    if f.exists() and f.stat().st_size > 100:
        return f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode()
    uri = make() or ""
    if uri.startswith("data:") and ";base64," in uri:
        part = f.with_name(f.name + ".part")
        part.write_bytes(base64.b64decode(uri.split(";base64,", 1)[1]))
        part.replace(f)
    return uri


def finish(job: Path, log=print) -> None:
    """After kits.generate placed every creative scene: the clips its moving grounds play (the timeline leaves them
    out, make_video._kit_footage) and each scene's sound cues (overwriting the generic whoosh)."""
    rec = _SHOWN.pop(str(job), None) or {"clips": set(), "scenes": {}}
    mo = Path(job) / "motion"
    mo.mkdir(parents=True, exist_ok=True)
    (mo / "kit_footage.json").write_text(json.dumps(sorted(set(rec["clips"])), indent=1), encoding="utf-8")
    for k, sc in rec["scenes"].items():
        f = mo / f"kit_{int(k):02d}_{sc.get('type')}.sfx.json"
        try:
            f.write_text(json.dumps(sound_marks(sc)), encoding="utf-8")
        except OSError:
            pass


# compositions where a sheet, a card or a notice LANDS (a paper cue when it touches down, at that second)
_LANDS = {("title", "report"): 0.12, ("title", "stencil"): 0.9, ("person", "file_card"): 0.0,
          ("place", "wall"): 0.6, ("date", "typed_dateline"): 0.0, ("quote", "typed"): 0.0, ("statement", "banner"): 0.0,
          ("document", "sheet"): 0.0, ("document", "cable"): 0.0, ("list", "ledger"): 0.0, ("evidence_board", "cork"): 0.0,
          ("chapter", "tab"): 0.0, ("chapter", "slide"): 0.0, ("place", "postcard"): 0.0}


def _typing(t: str, comp: str, d: float, tx: dict, anim: dict, ground: str) -> list:
    """[(start, seconds)] of the type the composition really TYPES (typewriter), from the same timings the JS uses
    (beats scaled like CR.at; characters per second as in creative.js) — keys sound only while letters appear."""
    d0 = float(_TYPES.get(t, d) or d)
    ts = max(0.62, min(1.0, d / max(0.1, d0)))
    at = lambda s: s * ts                                # noqa: E731 - CR.at
    n = lambda f: len(str(tx.get(f) or ""))              # noqa: E731
    hero = str((anim or {}).get("hero") or "")
    out = []
    if t == "title" and comp == "report":
        if hero in ("typewriter", ""):
            out.append((at(0.7), n("text") / 20))
        if n("sub"):
            out.append((at(0.7) + n("text") / 20 + 0.3, n("sub") / 30))
    elif t == "title" and comp == "stencil" and n("sub"):
        out.append((at(1.3), n("sub") / 28))
    elif t == "title" and comp == "title_block":
        if n("kicker"):
            out.append((at(0.5), n("kicker") / 30))
        if n("sub"):
            out.append((at(1.1), n("sub") / 30))
    elif t == "person" and comp == "file_card":
        s = at(0.6)
        for f in ("name", "role", "years"):
            if n(f):
                out.append((s, n(f) / 30))
                s += n(f) / 30 + 0.15
    elif t == "place" and comp == "postcard" and ground == "paper_desk":
        out.append((at(0.8), n("place") / 24))
        rest = len(" — ".join(str(tx.get(f)) for f in ("region", "year") if tx.get(f)))
        if rest:
            out.append((at(0.8) + n("place") / 24 + 0.1, rest / 30))
    elif t == "place" and comp in ("dateline", "coordinates", "globe", "cutline") and n("coords"):
        out.append(({"dateline": at(1.0), "coordinates": at(0.9), "globe": min(at(0.05) + 2.8, d * .55) - 0.2,
                     "cutline": at(1.1)}[comp], n("coords") / 38))
    elif t == "place" and comp == "wall":
        rest = len("   ·   ".join(str(tx.get(f)) for f in ("region", "year", "coords") if tx.get(f)))
        if rest:
            out.append((at(1.0), rest / 34))
    elif t == "date" and comp == "typed_dateline":
        out.append((at(0.35), n("date") / 16))
    elif t == "quote" and comp == "typed":
        out.append((at(0.5), min(max(1.4, d * 0.58), max(1.2, n("text") / 30))))
    elif t == "document" and comp in ("sheet", "cable"):
        lines = tx.get("lines") or []
        total = sum(len(str(x)) for x in lines) if isinstance(lines, list) else len(str(lines))
        if n("title"):
            out.append((at(0.55 if comp == "sheet" else 0.45), n("title") / (34 if comp == "sheet" else 30)))
        if total:
            out.append((at(0.9), max(1.6, d * (0.55 if comp == "sheet" else 0.5))))
    elif t == "list" and comp == "ledger":
        s = at(0.4)
        if n("title"):
            out.append((s, n("title") / 30))
        s = at(0.9)
        for it in tx.get("_list") or []:
            out.append((s, (len(it) + 5) / 36))
            s += (len(it) + 5) / 36 + 0.18
    elif t == "evidence_board" and comp == "cork" and n("title"):
        out.append((at(0.3), n("title") / 30))
    return [(round(a, 3), round(b, 3)) for a, b in out if b > 0.05 and a < d - 0.2]


def sound_marks(sc: dict) -> list:
    """[(second, cue, dB)] — quiet and motivated by what the composition really does: paper when a sheet lands, keys
    only while letters are typed (the typing windows of THIS composition), a hit when a stamp lands, a shutter on a
    photograph, taps as evidence lands, a riser under a title or statement on the dark worlds. Cue names from
    lookreg.common.SOUNDS (existing)."""
    t, d = str(sc.get("type") or ""), float(sc.get("duration") or 5.0)
    if t in DATA and _cd is not None and hasattr(_cd, "marks"):
        try:
            return list(_cd.marks(sc))
        except Exception:                               # noqa: BLE001
            return []
    tok = sc.get("tok") or {}
    ground = str(sc.get("_ground") or tok.get("ground") or "")
    comp = str(sc.get("_comp") or sc.get("comp") or comp_of(t, dict(tok, ground=ground), None) or "")
    tx = dict(sc.get("_text") or {})
    if sc.get("_list"):
        tx["_list"] = sc["_list"]
    out = []
    land = _LANDS.get((t, comp))
    if land is not None and not (t == "place" and comp == "postcard" and ground == "newsprint"):
        out.append((round(land + 0.02, 3), "paper", -16.0))
    if t in ("person", "quote") and (sc.get("_photo") or sc.get("photo")):
        out.append((0.15, "shutter", -20.0))
    keys = []
    for a, b in _typing(t, comp, d, tx, sc.get("_anim") or tok.get("text_anim") or {}, ground):
        k = max(1, int(b * 9))
        keys += [round(a + i * (b / k), 3) for i in range(k)]
    if len(keys) > 30:                                  # long typing: thinner keys over the whole window, not a cut-off
        keys = keys[::math.ceil(len(keys) / 30)]
    out += [(s, "typekey", -22.0) for s in keys if s < d - 0.1]
    if t == "date" and comp == "stamp":
        out.append((round(0.55 * max(0.62, min(1.0, d / _TYPES.get("date", 4.0))), 3), "hit", -14.0))
    if sc.get("stamp") and t == "document" and comp in ("sheet", "cable"):
        out.append((round(max(0.6, d - 1.6), 3), "hit", -15.0))
    if t == "evidence_board":
        out += [(round(0.25 + i * 0.22, 3), "tap", -19.0) for i in range(int(sc.get("items") or 4))]
    if t in ("title", "statement") and ground not in ("paper_desk", "newsprint", "light_table", "concrete"):
        out.append((0.0, "riser", -24.0))
    return sorted(out)


def reskin_stamp(out: Path, look: dict) -> None:
    """The cache stamp of a RE-SKINNED old-kit clip (SPEC rule 8): kits.generate keeps an existing kit_NN_<type>.mp4,
    so a new look.kit_palette / look.kit_fonts must remove the clip drawn in the old colours. kits.py calls this only
    when the look has those keys or the clip already carries a stamp (a re-skin taken away again): keys absent and no
    stamp = today's behaviour exactly."""
    import hashlib
    out = Path(out)
    st = out.with_suffix(".rs.json")
    look = look or {}
    kp = look.get("kit_palette") if isinstance(look.get("kit_palette"), dict) else {}
    kf = look.get("kit_fonts") if isinstance(look.get("kit_fonts"), dict) else {}
    key = hashlib.sha1(json.dumps({"p": kp, "f": kf, "v": KIT_VERSION}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest() \
        if (kp or kf) else ""
    try:
        old = st.read_text(encoding="utf-8").strip() if st.exists() else ""
        if out.exists() and old != key:
            out.unlink(missing_ok=True)                 # drawn in another skin (or in none): draw it again
        if key:
            st.write_text(key, encoding="utf-8")
        else:
            st.unlink(missing_ok=True)
    except OSError:
        pass


# ── demo / CLI: contact sheets of every scene in several worlds, motion strips, JS check (Chromium) ────────────────
DEMO_OUT = Path.home() / ".frontier-learn" / "autostyle2" / "build" / "kit"


def _demo_media():
    """Sample pictures for the sheets: the golden fixture's Apollo 13 photos and an Apollo clip (T7) when present."""
    fx = Path.home() / ".frontier-learn" / "autostyle2" / "build"
    imgs = [fx / "golden" / "fixture" / "img" / n for n in ("photo.jpg", "photo2.jpg")]
    clip = fx / "fx" / "fixtures" / "ap_yt_002_4.mp4"
    imgs = [p for p in imgs if p.exists()] or [KIT_DIR / "preview_ground.jpg"]
    return imgs, (clip if clip.exists() else None)


def demo_scenes(photo: str, photo2: str) -> list:
    """Sample scenes with real Apollo 13 facts (the fixture's photos show the flight-control team, not one person:
    the person card names the team — the kit never puts a name on a face it cannot vouch for)."""
    return [
        {"type": "title", "text": "Apollo 13", "sub": "Houston · April 1970", "kicker": "The failure that came home"},
        {"type": "chapter", "n": "2", "kicker": "Chapter 2", "title": "Fifty-five hours out", "episode": ""},
        {"type": "person", "name": "The White Team", "role": "Flight control, Houston", "years": "April 1970", "photo": photo},
        {"type": "place", "place": "Mission Control", "region": "Houston, Texas", "year": "1970",
         "coords": "29.559° N, 95.089° W"},
        {"type": "date", "date": "13 April 1970", "label": "Oxygen tank two explodes", "place": "200,000 miles from Earth"},
        {"type": "quote", "text": "Houston, we've had a problem.", "who": "Jim Lovell", "role": "Commander",
         "year": "1970", "mark": "a problem"},
        {"type": "statement", "line": "Three men. Four days. A lifeboat built for two.", "key": "built for two"},
        {"type": "document", "title": "Air-to-ground transcript", "from": "NASA", "date": "13 April 1970",
         "lines": ["55:55:19 Swigert: Okay, Houston, we've had a problem here.",
                   "55:55:28 Houston: This is Houston. Say again, please.",
                   "55:55:35 Lovell: Houston, we've had a problem.",
                   "55:55:42 Lovell: We've had a Main B Bus Undervolt."],
         "mark": "we've had a problem here", "redact": [], "stamp": ""},
        {"type": "evidence_board", "title": "Who kept them alive",
         "items": [{"label": "Mission Control", "sub": "Houston", "photo": photo}, {"label": "Aquarius", "sub": "lunar module"},
                   {"label": "Odyssey", "sub": "command module"}, {"label": "The console", "sub": "flight control", "photo": photo2}],
         "links": [[0, 1], [0, 2], [0, 3], [1, 2]]},
        {"type": "list", "title": "What still worked", "items": ["Aquarius: 2 days of power", "Oxygen: 45 hours",
                                                              "Radio: one link", "Water: 4 pints each"], "strike": [], "mark": 1},
    ]


DEMO_PAIRING = {"paper_desk": "case_file", "newsprint": "newsprint_slab",
                "light_table": "garamond_editorial", "void_black": "garamond_editorial", "navy_falloff": "newsmagazine",
                "charcoal_light": "playfair_magazine", "glass_dark": "grotesk_tech", "blueprint": "stencil_ops",
                "concrete": "frontline", "footage_sharp": "newsmagazine", "footage_moving": "documentary_classic"}


def demo_look(world: str, **kw) -> dict:
    """A look for one world, through the real adapt() path (genome -> look.creative)."""
    g = {"analysis": {"genre": ["space", "history_modern"], "tone": ["tense"], "era": "1970", "language": "en"},
         "world": world, "graphics": {"engine": "creative", "types_on": list(_CORE)},
         "fonts": {"pairing": DEMO_PAIRING.get(world, "documentary_classic")},
         "tier": kw.pop("tier", "documentary")}
    g.update(kw)
    frag = REG.adapt(g, "en") if REG is not None else {}
    look = {"graphics": "kit", "kit": "creative", "creative": dict(frag.get("creative") or {}, ground=world)}
    look["creative"].update(kw.get("creative") or {})
    return look


def _render_frames(jobs: list, scale: float = 0.5, log=print) -> list:
    """jobs = [(scene, look, [t...])] -> [[PIL frames]] (Chromium, one page, device_scale_factor = scale)."""
    import kits
    from PIL import Image
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"])
        for i, (sc, look, times) in enumerate(jobs):
            # one page per scene, as kits.render does: set_content keeps the old window (and its __ready) alive
            page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=scale)
            frames = []
            try:
                page.set_content(kits.build_html("creative", dict(sc), look), wait_until="load")
                page.wait_for_function("window.__ready===true", timeout=60000)
                err = page.evaluate("window.__err||''")
                if err:
                    raise RuntimeError(err[:300])
                for t in times:
                    page.evaluate("async (t)=>{ await window.renderFrame(t); }", float(t))
                    frames.append(Image.open(io.BytesIO(page.screenshot(type="jpeg", quality=90))).convert("RGB"))
            except Exception as e:                      # noqa: BLE001 - the sheet shows the failure in its cell
                log(f"  FAIL {sc.get('type')} / {(look.get('creative') or {}).get('ground')}: {str(e)[:200]}")
                frames = [None] * len(times)
            page.close()
            out.append(frames)
        browser.close()
    return out


def _font(size: int):
    from PIL import ImageFont
    for f in (HERE / "assets" / "fonts" / "Inter-SemiBold.ttf", HERE / "assets" / "fonts" / "Roboto-Condensed.ttf"):
        try:
            return ImageFont.truetype(str(f), size)
        except OSError:
            continue
    return ImageFont.load_default()


def _sheet(rows: list, cols: list, cells: list, out: Path, cw: int = 640, title: str = "") -> Path:
    from PIL import Image, ImageDraw
    ch, lw, th = int(cw * 9 / 16), 170, 46
    im = Image.new("RGB", (lw + len(cols) * (cw + 8), th + 40 + len(rows) * (ch + 8)), (24, 24, 26))
    d = ImageDraw.Draw(im)
    d.text((12, 10), title, fill=(235, 235, 235), font=_font(26))
    for j, c in enumerate(cols):
        d.text((lw + j * (cw + 8) + 6, th + 6), c, fill=(200, 200, 200), font=_font(20))
    for i, r in enumerate(rows):
        y = th + 40 + i * (ch + 8)
        d.text((10, y + ch // 2 - 12), r, fill=(220, 220, 220), font=_font(22))
        for j in range(len(cols)):
            f = cells[i][j] if i < len(cells) and j < len(cells[i]) else None
            x = lw + j * (cw + 8)
            if f is None:
                d.rectangle([x, y, x + cw, y + ch], outline=(200, 60, 60), width=3)
                d.text((x + 20, y + ch // 2), "FAILED", fill=(230, 80, 80), font=_font(28))
            else:
                im.paste(f.resize((cw, ch)), (x, y))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=88)
    return out


def demo(argv: list) -> int:
    """CLI: sheet | strip | check | motion (see the module docstring)."""
    import tempfile
    cmd = argv[0] if argv else "sheet"
    opt = {}
    for i, a in enumerate(argv[1:]):
        if a.startswith("--") and i + 2 < len(argv) + 1:
            opt[a[2:]] = argv[i + 2] if i + 2 < len(argv) else ""
    out_dir = Path(opt.get("out") or (DEMO_OUT if DEMO_OUT.exists() else HERE / "preview" / "creative"))
    if cmd == "layouts":
        return _layout_check()
    imgs, clip = _demo_media()
    tmp = Path(tempfile.mkdtemp(prefix="creative_demo_"))
    try:
        photo = photo_uri(imgs[0], 1200)
        photo2 = photo_uri(imgs[-1], 1200)
        still, clip_uri = "", ""
        if clip is not None:
            im, _ = sharp_still(clip, tmp)
            still = jpeg_uri(im, 88) if im is not None else ""
        if not still:
            from PIL import Image
            still = jpeg_uri(_cover(Image.open(imgs[-1]).convert("RGB")), 88)
        scenes = demo_scenes(photo, photo2)
        only = [s for s in (opt.get("scenes") or "").split(",") if s]
        if only:
            scenes = [s for s in scenes if s["type"] in only]
        worlds = [w for w in (opt.get("worlds") or "paper_desk,void_black,blueprint").split(",") if w]
        if cmd == "motion":
            return _motion_report(out_dir)
        if cmd == "registry":
            return _registry_sheets(out_dir, scenes, still)
        if "footage_moving" in worlds and clip is not None:
            clip_uri = moving_clip(clip, 5.0, tmp)
        jobs, keys = [], []
        for sc in scenes:
            for w in worlds:
                s = dict(sc, duration=float(opt.get("dur") or _TYPES.get(sc["type"], 5.0)), seed=11 + 7 * len(jobs))
                s["still"] = still
                if w == "footage_moving" and clip_uri:
                    s["clip"] = clip_uri
                if cmd == "strip":
                    d = s["duration"]
                    times = [round(d * f, 3) for f in (0.08, 0.25, 0.5, 0.97)]
                elif cmd == "check":
                    times = [0.0, s["duration"] * 0.5, s["duration"] - 0.05]
                else:
                    times = [round(min(s["duration"] - 0.1, max(2.2, s["duration"] * 0.72)), 3)]
                jobs.append((s, demo_look(w), times))
                keys.append((sc["type"], w))
        frames = _render_frames(jobs)
        bad = sum(1 for fr in frames if not fr or fr[0] is None)
        tag = opt.get("tag") or "_".join(worlds)[:60]
        if cmd == "sheet":
            rows = [sc["type"] for sc in scenes]
            cells = [[frames[i * len(worlds) + j][0] for j in range(len(worlds))] for i in range(len(rows))]
            p = _sheet(rows, worlds, cells, out_dir / f"sheet_scenes_{tag}.jpg", title=f"creative kit — scenes x worlds ({tag})")
            print(f"sheet -> {p} ({bad} failed)")
        elif cmd == "strip":
            for j, w in enumerate(worlds):
                rows = [sc["type"] for sc in scenes]
                cells = [frames[i * len(worlds) + j] for i in range(len(rows))]
                p = _sheet(rows, ["8 %", "25 %", "50 %", "97 %"], cells, out_dir / f"strip_{w}.jpg", cw=480,
                           title=f"creative kit — motion strips, {w} ({demo_look(w)['creative'].get('motion')})")
                print(f"strip -> {p}")
        elif cmd == "check":
            for (t, w), fr in zip(keys, frames):
                print(("ok   " if fr and fr[0] is not None else "FAIL ") + f"{t} / {w}")
            print(f"{len(frames) - bad}/{len(frames)} ok")
        return 1 if bad else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _js_layouts() -> dict:
    """{scene: {world: comp}} as creative.js declares its fallback layout tables (parsed, no browser)."""
    js = (KIT_DIR / "creative.js").read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r"CR\.scene\('(\w+)',\s*\{\s*s:\s*[\d.]+,\s*layout:\s*\{([^}]*)\}", js):
        out[m.group(1)] = dict(re.findall(r"(\w+):\s*'(\w+)'", m.group(2)))
    comps = {}
    for m in re.finditer(r"CR\.scene\('(\w+)'", js):
        nxt = js.find("CR.scene('", m.end())
        body = js[m.end(): nxt if nxt > 0 else len(js)]
        comps[m.group(1)] = set(re.findall(r"^\s{6}(\w+): \{ build\(\)", body, flags=re.M))
    return {"layout": out, "comps": comps}


def _layout_check() -> int:
    """No two offered worlds share more than 3 of the 10 core scenes' layouts (the close pairs at most 1); every
    composition the registry names is drawn by creative.js; the JS fallback tables equal lookreg.creative.LAYOUT."""
    if REG is None:
        print("no registry")
        return 1
    worlds = [w for w in REG._WORLDS if w in REG.GROUNDS]
    bad = 0
    close = {("navy_falloff", "glass_dark"), ("paper_desk", "newsprint"), ("charcoal_light", "concrete"),
             ("void_black", "navy_falloff"), ("void_black", "glass_dark")}
    print("shared layouts per pair of offered worlds (limit 3; close pairs 1):")
    for i, a in enumerate(worlds):
        for b in worlds[i + 1:]:
            sh = REG.shared(a, b)
            lim = 1 if (a, b) in close or (b, a) in close else 3
            if len(sh) > lim:
                bad += 1
                print(f"  TOO MANY {a} / {b}: {len(sh)} {sh}")
            elif sh:
                print(f"  {a} / {b}: {len(sh)} {sh}")
    js = _js_layouts()
    for sc, row in REG.LAYOUT.items():
        jrow = js["layout"].get(sc) or {}
        for w, c in row.items():
            if c not in js["comps"].get(sc, set()):
                bad += 1
                print(f"  MISSING in creative.js: {sc} / {c} (world {w})")
            if jrow.get(w) != c:
                bad += 1
                print(f"  JS fallback differs: {sc} / {w}: js {jrow.get(w)!r} vs registry {c!r}")
    for name, e in REG.COMPOSITIONS.items():
        sc, c = e["params"]["scene"], e["params"]["comp"]
        if sc in js["comps"] and c not in js["comps"][sc]:
            bad += 1
            print(f"  registry composition not drawn: {name}")
    print("layouts OK" if not bad else f"{bad} layout problem(s)")
    return 1 if bad else 0


def _registry_sheets(out_dir: Path, scenes: list, still: str) -> int:
    """One sheet per registry axis the scene sheets do not show: glows, textures, text animations, placements."""
    by = {sc["type"]: sc for sc in scenes}
    bad = 0

    def run(rows, cols, make, name, title, times=None):
        nonlocal bad
        jobs = []
        for r in rows:
            for c in cols:
                sc, look = make(r, c)
                sc = dict(sc, duration=_TYPES.get(sc["type"], 5.0), seed=17, still=still)
                t = times(c, sc["duration"]) if times else sc["duration"] - 0.2
                jobs.append((sc, look, [t]))
        fr = _render_frames(jobs)
        bad += sum(1 for f in fr if not f or f[0] is None)
        cells = [[fr[i * len(cols) + j][0] for j in range(len(cols))] for i in range(len(rows))]
        print(_sheet([str(r) for r in rows], [str(c) for c in cols], cells, out_dir / name, title=title))

    def look_of(world, **cre):
        lk = demo_look(world)
        lk["creative"].update(cre)
        return lk
    glows = list(REG.GLOW_FAMILIES) if REG is not None else ["none"]
    run(glows, ["void_black", "glass_dark"], lambda g, w: (dict(by["statement"], comp="stack"),
        look_of(w, glow={"family": g, "strength": 0.8})), "sheet_glows.jpg", "creative kit — glow families (strength .8)")
    # one world per column, so a row shows the texture alone (paper is a paper-world texture: on footage it falls back)
    tex = ["none", "grain", "paper", "film_gate", "halftone", "vhs"]
    run(tex, ["light_table", "footage_sharp"], lambda t, w: (dict(by["quote"], comp="portrait"), look_of(w, texture=t)),
        "sheet_textures.jpg", "creative kit — textures (quote; light_table | footage_sharp)")
    anims = list(REG.TEXT_ANIMS) if REG is not None else ["mask_wipe"]
    # stamp is a paper / concrete animation: shown on concrete; the rest on charcoal
    # 8 %: slam / stamp mid-move (they are done by 15 %)
    run(anims, ["8 %", "15 %", "30 %", "100 %"], lambda a, c: (dict(by["title"], comp="monolith"),
        look_of("concrete" if a == "stamp" else "charcoal_light", text_anim={"hero": a, "label": "mask_wipe"})),
        "sheet_text_anims.jpg", "creative kit — text animations (title, monolith; stamp on concrete)",
        times=lambda c, d: {"8 %": 0.08 * d, "15 %": 0.15 * d, "30 %": 0.3 * d, "100 %": d - 0.2}[c])
    places = list(REG.PLACEMENTS) if REG is not None else ["lower_left"]
    run(places, ["title", "person", "place", "statement"], lambda pl, c: (dict(by[c]),
        look_of("footage_sharp", placement=pl)), "sheet_placements.jpg", "creative kit — placements (footage_sharp)")
    return 1 if bad else 0


def _motion_report(out_dir: Path) -> int:
    """Peak / average camera speed of every motion grammar, measured in the page (no screenshots)."""
    import kits
    from playwright.sync_api import sync_playwright
    rows, worst = [], 0.0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--disable-gpu"])
        for m, w in (("smooth_drift", "void_black"), ("parallax_push", "paper_desk"), ("slow_orbit", "glass_dark"),
                     ("stepped_12", "paper_desk"), ("snap_punch", "void_black"), ("locked", "concrete")):
            look = demo_look(w, creative={"motion": m})
            look["creative"]["motion"] = m
            sc = {"type": "statement", "line": "Three men. Four days.", "key": "Four days", "duration": 5.0}
            page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=0.25)
            page.set_content(kits.build_html("creative", sc, look), wait_until="load")
            page.wait_for_function("window.__ready===true", timeout=60000)
            vals = page.evaluate("""async () => { const out = []; for (let k = 0; k <= 150; k++) { await window.renderFrame(k / 30);
                const m = new DOMMatrix(getComputedStyle(document.getElementById('ground')).transform);
                const s = new DOMMatrix(getComputedStyle(CR.L.front).transform);
                out.push([m.a, m.e, m.f, s.a, s.e]); } return out; }""")
            page.close()
            sp = []
            for a, b in zip(vals, vals[1:]):
                sp.append(math.hypot((b[0] - a[0]) * 1000, b[1] - a[1], b[2] - a[2]) + math.hypot((b[3] - a[3]) * 1000, b[4] - a[4]))
            moving = [s for s in sp if s > 1e-6]
            avg = sum(sp) / len(sp) if sp else 0.0
            peak = max(sp) if sp else 0.0
            ratio = (peak / avg) if avg > 1e-9 else 0.0
            mavg = sum(moving) / len(moving) if moving else 0.0
            in_move = (peak / mavg) if mavg > 1e-9 else 0.0
            # stepped_12 moves its camera smoothly now (only elements step); snap_punch is ONE move inside the scene
            # and is judged inside that move (smoothstep: 1.5x)
            if m == "snap_punch":
                worst = max(worst, in_move)
            elif m != "locked":
                worst = max(worst, ratio)
            rows.append({"motion": m, "world": w, "avg": round(avg, 4), "peak": round(peak, 4),
                         "peak_over_avg": round(ratio, 3), "peak_over_move_avg": round(in_move, 3),
                         "moving_frames": len(moving)})
        browser.close()
    (out_dir / "motion_report.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for r in rows:
        print(r)
    print(f"worst peak/avg = {worst:.3f} (limit 1.5)")
    return 0 if worst <= 1.505 else 1


if __name__ == "__main__":
    sys.exit(demo(sys.argv[1:]))
