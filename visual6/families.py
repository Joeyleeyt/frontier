"""The nine map FAMILIES (VISUAL_SYSTEMS.md §2.2) and who renders each one.

Renderer decision (2026-10-14, see ~/frontier_refs/v6/visual/LOG.md):
  M1 SAT-TINT, M2 FLAT TWO-TONE, M3 NETWORK GLOW, M4 NEON BOARD, M5 TWO-TONE TILTED, M7 PERIOD PLATES
      -> MERIDIAN (meridian/engine: persistent Mercator camera, fills, labels, routes, ghosts) with a v6 GROUND look
         (grounds.py) and the family's optics post (optics.py). One engine = one hop-camera law for every map run.
  M6 RELIEF + LAYERS -> MERIDIAN ground "v6relief" (hillshade from the DEM tiles MERIDIAN already caches, CPU) by
         default; TERRA (terra/, GPU) only for the 3D tabletop / extrusion variant when 3D is ON.
  M8 MAP-WITHOUT-A-MAP -> satzoom.py (dive) / satfx.py (flyover, then-now) / an establishing shot + stamp (no map).
  M9 GLOBE -> visual6/globe.py (satfx's tile sampler, orthographic on black).
  maps.py stays the legacy single-scene map (7 s, title block) for styles without look.v6.
Rotation class (bible §8 V6): "roll" families (satellite / tilted) and "ortho" families (flat brand / plates) never
mix inside one film — `film_set()` enforces it.
"""
from __future__ import annotations

ROLL, ORTHO = "roll", "ortho"

# role inks per family. Satellite families tint by luminance (affine mul/add = gradient map dark->light), flat ones
# fill opaque. Values: bible §2.2 (sampled ranges; one value picked per role).
FAMILIES = {
    "M1": {
        "name": "SAT-TINT", "renderer": "meridian", "rotation": ROLL,
        "variants": {
            "crushed": {"ground": "v6crushed", "ref": "y01 02:13"},       # crushed water #060D10, natural land
            "greyteal": {"ground": "v6greyteal", "ref": "y03 00:42"},     # desat grey-teal land #3C4446, sea #040908
            "true": {"ground": "v6true", "ref": "y11 00:01", "rotation": ORTHO},  # true colour + bathymetry, flat push
        },
        "roles": {"ally": ("#1d3a66", "#8cc4ff"), "bloc": ("#5a2410", "#ffa070"), "aggressor": ("#2a0806", "#a0281f"),
                  "subject": ("#202020", "#ffffff"), "neutral": None},
        "outline": {"subject": "#F5D34E", "hostile": "#E0281E"},
        "optics": {"tilt": 0.16, "tiltshift": 0.10, "ca": 1.2, "vignette": 0.45},
        "drift": {"dz_per_s": 0.0058, "drot_per_s": 0.35},            # push 0.4 %/s + roll 0.2-0.6 deg/s (y01)
        "label": {"voice": "condensed", "size": 30, "color": "#ffffff", "anim": "fade", "tracking": 3},
        "route": {"style": "solid", "color": "#ffffff", "width": 3, "glow": 8},
        "uses": ["alliance", "era", "journey", "front", "border"],
    },
    "M2": {
        "name": "FLAT TWO-TONE BRAND", "renderer": "meridian", "rotation": ORTHO,
        "variants": {"brand": {"ground": "v6flat", "ref": "y04 01:28"},
                     "flythrough": {"ground": "v6flyteal", "ref": "y05 00:02"}},
        "roles": {"hostile": "#E04626", "friendly": "#0690CE", "neutral": None, "subject": "#E04626",
                  "fly_subject": "#820B1F"},
        "outline": {"fly_subject": "#E6E6E6"},
        "optics": {"tilt": 0.0, "vignette": 0.16},                     # orthographic, never rotated, corners 0.84
        "drift": {"dz_per_s": 0.0144, "drot_per_s": 0.0},             # flat creep 1 %/s
        "label": {"voice": "brand", "size": 40, "color": "#ffffff", "anim": "type", "tracking": 5, "dot": True},
        "route": {"style": "solid", "color": "#ffffff", "width": 4, "glow": 4},
        "uses": ["operation", "spy", "crime", "distance", "years"],
    },
    "M3": {
        "name": "NETWORK GLOW", "renderer": "meridian", "rotation": ROLL,
        "variants": {"network": {"ground": "v6net", "ref": "y12 00:00.6"}},
        "roles": {"us": "#144D7B", "them": "#CF849F", "subject": "#144D7B", "neutral": None},
        "optics": {"tilt": 0.20, "tiltshift": 0.16, "ca": 1.0, "vignette": 0.5},
        "drift": {"dz_per_s": 0.0058, "drot_per_s": 0.25},
        "label": {"voice": "ui", "size": 24, "color": "#ffffff", "anim": "fade", "tracking": 2},
        "route": {"style": "solid", "color": "#FFD6EC", "width": 1.6, "glow": 7, "tendril": True, "haze": "#CF849F",
                  "packet": "#ffffff"},
        "uses": ["money", "flow", "data", "people_flow", "network"],
    },
    "M4": {
        "name": "NEON BOARD", "renderer": "meridian", "rotation": ORTHO,
        "variants": {"board": {"ground": "v6neon", "ref": "y12 09:30"}},
        "roles": {"subject": "#0B5584", "actor_a": "#D58890", "actor_b": "#56C2D2", "neutral": None},
        "outline": {"subject": "#5691D2", "restricted": "#D58890"},
        "optics": {"tilt": 0.0, "vignette": 0.5},
        "drift": {"dz_per_s": 0.0100, "drot_per_s": 0.0},
        "label": {"voice": "ui", "size": 24, "color": "#ffffff", "anim": "fade", "tracking": 2},
        "route": {"style": "dot", "color": "#D58890", "width": 9, "glow": 10},
        "uses": ["mechanism", "handover", "exchange", "between_actors"],
    },
    "M5": {
        "name": "TWO-TONE TILTED", "renderer": "meridian", "rotation": ROLL,
        "variants": {"polar": {"ground": "v6twotone", "ref": "y14 01:20 / 19:30"}},
        "roles": {"subject": ("#8a8a90", "#ffffff"), "neutral": None},
        "optics": {"tilt": 0.07, "tiltshift": 0.12, "ca": 0.8, "vignette": 0.5, "roll_deg": -6},
        "drift": {"dz_per_s": 0.0080, "drot_per_s": 0.15},
        "label": {"voice": "wide", "size": 22, "color": "#F4F5FA", "anim": "fade", "tracking": 6,
                  "shadow": {"color": "rgba(10,16,40,0.9)", "blur": 12, "dx": 0, "dy": 0}},
        "route": {"style": "solid", "color": "#E8EAF6", "width": 3, "glow": 10, "beads": True},
        "uses": ["expedition", "sea_route", "polar", "voyage"],
    },
    "M6": {
        "name": "RELIEF + LAYERS", "renderer": "meridian", "renderer_3d": "terra", "rotation": ORTHO,
        "variants": {"relief": {"ground": "v6relief", "ref": "y15 00:12"},
                     "border_rise": {"ground": "v6relief", "ref": "y09 02:56"}},
        "roles": {"region_a": ("#3a0000", "#c81414"), "region_b": ("#06103a", "#2f5fe0"), "subject": ("#3a3020", "#fff2d8"),
                  "neutral": None},
        "outline": {"border": "#FFD1C0"},
        "optics": {"tilt": 0.0, "vignette": 0.55},
        "drift": {"dz_per_s": 0.0100, "drot_per_s": 0.0},
        "label": {"voice": "mono", "size": 20, "color": "#ffffff", "anim": "type", "tracking": 2, "box": True},
        "route": {"style": "solid", "color": "#F08A4B", "width": 3, "glow": 6},
        "uses": ["weather", "terrain", "border_wall", "river", "mountain"],
    },
    "M7": {
        "name": "PERIOD PLATES", "renderer": "meridian", "rotation": ORTHO, "edit": "plates",
        "variants": {"parchment": {"ground": "v6parch", "ref": "y12 06:05 / y08 18:52"},
                     "ink": {"ground": "v6parch", "ref": "y13 11:48", "ink": "#A3140E"}},
        "roles": {"subject": "#A3140E", "water": "#96B0B8", "neutral": None},
        "optics": {"tilt": 0.0, "vignette": 0.35, "letterbox": 0},
        "drift": {"dz_per_s": 0.0100, "drot_per_s": 0.0},
        "label": {"voice": "serif", "size": 30, "color": "#3B251A", "anim": "fade", "tracking": 3, "shadow": None},
        "route": {"style": "dash", "color": "#3B251A", "width": 3, "glow": 0},
        "uses": ["history", "origin", "expedition_old", "empire", "dynasty"],
    },
    "M8": {
        "name": "MAP-WITHOUT-A-MAP", "renderer": "satzoom", "rotation": ORTHO,
        "variants": {"dive": {"renderer": "satzoom", "ref": "satzoom.py (exists)"}, "flyover": {"renderer": "satfx"},
                     "site": {"renderer": "meridian", "ground": "v6true", "ref": "y05 05:38.6"},   # strokes ON the features
                     "stamp": {"renderer": "none", "ref": "y06 02:18"}},
        "roles": {"subject": None},
        "optics": {"tilt": 0.0, "vignette": 0.3},
        "drift": {"dz_per_s": 0.0100, "drot_per_s": 0.0},
        "label": {"voice": "condensed", "size": 34, "color": "#ffffff", "anim": "fade", "tracking": 3},
        "route": {"style": "solid", "color": "#F2D14B", "width": 5, "glow": 12},
        "uses": ["person", "site", "true_crime", "biography"],
    },
    "M9": {
        "name": "GLOBE", "renderer": "globe", "rotation": ORTHO,
        "variants": {"globe": {"ref": "y11 02:05"}},
        "roles": {"subject": "#FFC407", "others": "#ffffff"},
        "uses": ["global", "relation", "open_loop"],
    },
}

# type voices for in-plane labels (on disk, OFL, Latin-Ext checked by `python -m visual6.families fonts`).
# Saira Condensed (the bible's brand face) is not on disk yet -> Barlow Condensed SemiBold +0.12 em (bible §8 V4).
VOICES = {
    "condensed": ("BarlowCondensed-SemiBold.ttf", "600"),
    "brand": ("BarlowCondensed-SemiBold.ttf", "600"),
    "ui": ("Inter-SemiBold.ttf", "600"),
    "wide": ("InterDisplay-Bold.ttf", "700"),
    "mono": ("KodeMono.ttf", "500"),               # ShareTechMono lacks ě č ř ů ą ę ń ś ź ż (checked)
    "serif": ("Gelasio-SemiBoldItalic.ttf", "600"),
    "heavy": ("Montserrat-ExtraBold.ttf", "800"),
}


def hex_rgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def affine_for(role_ink) -> dict | None:
    """a luminance-preserving role tint as MERIDIAN's affine fill (R' = mul*R + add): a gradient map from the dark ink
    (black pixels) to the light ink (white pixels), so relief/texture stays visible (bible G4, M1)."""
    if not role_ink or isinstance(role_ink, str):
        return None
    d, l = hex_rgb(role_ink[0]), hex_rgb(role_ink[1])
    return {"mul": [round((l[i] - d[i]) / 255.0, 4) for i in range(3)], "add": [d[i] for i in range(3)]}


# ---------------------------------------------------------------- sentence types -> edit + family (§2.3 / §2.5)
import re  # noqa: E402

_MOVE = r"\b(sail\w*|flew|fly|flown|flight|fled|flee\w*|travel\w*|march\w*|drove|driv\w*|cross\w*|smuggl\w*|ship\w*|" \
        r"sent|moved? to|walk\w*|escap\w*|defect\w*|invad\w*|advanc\w*|retreat\w*|voyage|journey|route|headed)\b"
_FLOW = r"\b(paid|pay\w*|transfer\w*|funnel\w*|export\w*|import\w*|wired|launder\w*|sold|sell\w*|bought|trade\w*|" \
        r"money|cash|funds?|billions?|millions?|flows?|network|supply|pipeline)\b"
_MECH = r"\b(handed|hand\w* over|exchang\w*|swap\w*|deal|broker\w*|middle ?man|smuggler|courier|code)\b"
_ALLY = r"\b(alliance|allies|ally|bloc|nato|pact|warsaw|soviet union|empire|occupied|annex\w*|front ?line|border|" \
        r"invasion|territor\w*|joined|members?)\b"
_POLAR = r"\b(arctic|antarctic|polar|ice|expedition|north ?west passage|strait|glacier|sea route)\b"
_TERRAIN = r"\b(storm|typhoon|hurricane|cyclone|mountains?|terrain|valley|river|desert|volcano|weather|wall)\b"
_HISTORY = r"\b(ancient|dynasty|century|centuries|medieval|empire|kingdom|1[0-8]\d\d|how it began|origins?)\b"
_GLOBAL = r"\b(worldwide|across the world|around the world|global\w*|continents?|halfway around)\b"
_SITE = r"\b(base|palace|airport|prison|camp|compound|factory|mansion|embassy|bunker|runway|square|building)\b"


def sentence_type(text: str, n_places: int, places_far_km: float = 0.0) -> str:
    """LIST | JOURNEY | FLOW | MECHANISM | ALLIANCE | POLAR | TERRAIN | HISTORY | GLOBAL | SITE | PLACE"""
    t = (text or "").lower()
    has = lambda rx: bool(re.search(rx, t))          # noqa: E731
    if n_places >= 3 and not has(_MOVE) and not has(_FLOW):
        return "LIST"                                    # a roll-call in one breath: hard cut per name
    if has(_GLOBAL) or places_far_km > 9000:
        return "GLOBAL"
    if has(_MECH):
        return "MECHANISM"
    if has(_FLOW) and n_places >= 2:
        return "FLOW"
    if has(_POLAR):
        return "POLAR"
    if has(_MOVE) or re.search(r"\bfrom\b.+\bto\b", t):
        return "JOURNEY"
    if has(_HISTORY):
        return "HISTORY"
    if has(_ALLY):
        return "ALLIANCE"
    if has(_TERRAIN):
        return "TERRAIN"
    if n_places == 1 and has(_SITE):
        return "SITE"
    return "PLACE"


EDIT = {"LIST": "cut", "JOURNEY": "hop", "FLOW": "hop", "MECHANISM": "hold", "ALLIANCE": "reframe", "POLAR": "hop",
        "TERRAIN": "hold", "HISTORY": "plates", "GLOBAL": "hold", "SITE": "dive", "PLACE": "reframe"}

# which family a sentence type wants, per film rotation class (the film keeps ONE class)
_PICK = {
    ROLL: {"JOURNEY": "M1", "LIST": "M1", "ALLIANCE": "M1", "FLOW": "M3", "POLAR": "M5", "PLACE": "M1",
           "MECHANISM": "M3", "TERRAIN": "M1", "HISTORY": "M1", "GLOBAL": "M9", "SITE": "M8"},
    ORTHO: {"JOURNEY": "M2", "LIST": "M2", "ALLIANCE": "M2", "FLOW": "M4", "MECHANISM": "M4", "POLAR": "M2",
            "TERRAIN": "M6", "HISTORY": "M7", "PLACE": "M2", "GLOBAL": "M9", "SITE": "M8"},
}


def story_class(story_kind: str) -> str:
    """the film's rotation class from what the story is about (one per film, bible §8 V6)"""
    k = (story_kind or "").lower()
    if any(w in k for w in ("spy", "crime", "heist", "operation", "brand", "history", "empire", "weather", "money")):
        return ORTHO
    return ROLL


def pick(stype: str, rotation: str = ROLL, person_story: bool = False, threed: bool = False) -> dict:
    """-> {family, variant, edit, renderer}. A person story tells place by an establishing shot + stamp (M8 stamp):
    y06 ran zero animated maps in 37 min (bible §2.5)."""
    if person_story and stype in ("PLACE", "SITE", "LIST"):
        return {"family": "M8", "variant": "stamp", "edit": "stamp", "renderer": "none"}
    fam = _PICK.get(rotation, _PICK[ROLL]).get(stype, "M1" if rotation == ROLL else "M2")
    F = FAMILIES[fam]
    var = next(iter(F["variants"]))
    if fam == "M1" and rotation == ORTHO:
        var = "true"
    ren = F["variants"][var].get("renderer") or F["renderer"]
    if fam == "M6" and threed:
        ren = F["renderer_3d"]
    return {"family": fam, "variant": var, "edit": EDIT.get(stype, "reframe"), "renderer": ren}


def film_set(families: list) -> list:
    """problems with a film's family set: mixed rotation classes break the system (bible §2.3, §8 V6)"""
    cls = {FAMILIES[f]["rotation"] for f in families if f in FAMILIES and f not in ("M8", "M9")}
    errs = []
    if len(cls) > 1:
        errs.append(f"mixed rotation classes {sorted(cls)}: keep one (roll = satellite/tilted, ortho = flat/plates)")
    if len({f for f in families if f not in ("M8", "M9")}) > 3:
        errs.append("more than 3 map families in one film: one closed vocabulary (law 2)")
    return errs
