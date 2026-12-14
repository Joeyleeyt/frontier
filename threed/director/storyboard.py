"""storyboard.py — the Frontier 3D director (v2, 26 Sep 2026 night): narration + 3D moments + the engine catalog + the
cookbook -> a validated storyboard ({throughline, money_shots, cast, moments:[{id, scenes:[spec...]}]}), the checks
that measure it against the v2 grammar (shot lengths, shots per moment, static cameras, repeats, the cold open,
interiors on the sea, seated figures, ship path corners, labels in the caption zone), and the review-and-fix step that
looks at contact sheets of 5-frame motion rows and returns scores plus fixed specs.

v2 pacing (Robin on the Titanic test: "terrible, slow, not creative ... fast, drone shots, FPV, cuts"): shots of
2-5 s, a moment of N s gets >= ceil(N/4) shots, a hard max of 8 s, every shot moves. The checks never cost a call:
their violations go to the next call (the review), which may restructure a moment (split, merge, re-time its shots).

Frontier-agnostic: the caller passes `ask(prompt, max_tokens) -> str` (Frontier's engine.claude with its provider
fallbacks) and `look(prompt, images, max_tokens) -> str` (Claude with vision). No code is generated per video — only
this JSON. Both calls are Opus-sized (thinking is spent out of max_tokens), so the budgets are large."""
import copy
import difflib
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE_MOVES = ["fpv_flythrough", "reveal_rise", "orbit", "push_in", "crane_down", "flyover_high", "follow", "pull_back",
              "through", "pov", "keys"]
MOVES = list(BASE_MOVES)                     # the engine's moves come from the catalog (moves_of) when it lists them
TRANSITIONS = ["warp", "whiteout", "cut", "dissolve"]
# v3 (V3_SPEC 2.1/2.3): engine transitions; a side may also be {kind, dur, by, frames} (occlude: out only, the lens enters
# `by`). The *_V3 names are accepted only when spelled exactly (_pick): the fuzzy fallback still snaps to the old pools, so
# a word like "fade" keeps becoming "cut" (not "flash") and today's boards validate exactly as before.
TRANSITIONS_V3 = ["negative", "flash", "burn", "leak", "iris", "occlude"]
TIMES = ["dawn", "morning", "noon", "afternoon", "golden", "dusk", "night", "overcast"]
SKIES = ["clear", "scattered", "overcast", "storm", "smoke", "storm_green"]
GRADES = ["neutral", "warm", "cold", "sepia", "bleach"]
GRADES_V3 = ["nocturne", "dossier", "void_red", "void_blue", "interior_warm", "archive_bw"]   # v3 scene grades (core/film.js, WP3)
LABEL_STYLES = ["stone", "bronze", "gold", "clay", "neon", "ice", "almanac", "almanac_sans"]
LABEL_STYLES_V3 = ["strip"]                                       # v3 typewriter paper strip (labels.js, WP2)
STORY_LABELS = ("almanac", "almanac_sans", "strip")
SCALES = ["extreme_wide", "wide", "medium", "close", "insert"]
SCALE_ALIASES = {"xw": "extreme_wide", "ews": "extreme_wide", "xws": "extreme_wide", "extreme wide": "extreme_wide",
                 "establishing": "extreme_wide", "aerial": "extreme_wide", "ws": "wide", "full": "wide",
                 "ms": "medium", "mid": "medium", "medium_wide": "medium", "cowboy": "medium", "mcu": "close",
                 "cu": "close", "closeup": "close", "close_up": "close", "ecu": "insert", "detail": "insert",
                 "extreme_close": "insert", "macro": "insert"}
DIRECTOR_KEYS = ("scale", "beat", "money", "pov", "power", "shows", "_dropped", "layers", "colour", "sync", "device")   # the director's notes: stripped before the engine sees it (v3 adds layers / colour / sync)
SEA_BIOMES = ("ocean", "open_sea", "coast")
INTERIOR_WORLD = {"biome": "plains", "relief": 0, "vegetation": 0}   # a closed set stands on plain dry ground
DIRECTOR_TOKENS = 32000
REVIEW_TOKENS = 32000

# the v2 grammar in numbers (prompt.md says the same; the checks below measure it)
MIN_SHOT = 2.0            # the engine's shortest scene (spec.js clamps dur); engine_min_shot() reads the live value
MAX_SHOT = 8.0            # hard max
HOLD_SHOT = 5.0           # a shot over this is an "emotional hold": one per minute of 3D
FIRST_MAX = 3.0           # the first shot of the video
COLD_OPEN_S = 10.0        # the cold open: >= COLD_OPEN_MIN shots in its first 10 s
COLD_OPEN_MIN = 3
SECONDS_PER_SHOT = 4.0    # a moment of N s gets >= ceil(N / 4) shots
STILL_MAX = 2.5           # a still frame only as a sting of <= 2.5 s
LABEL_EVERY_S = 10.0      # at most one story label per ~10 s
ZOOM_MIN, ARC_MIN, PAN_MIN = 0.15, 8.0, 8.0     # a keys shot changes size >= 15 %, or angle / view >= 8 deg (x dur/4)
SHIP_TURN_MAX = 10.0      # heading change per path point (deg) for ships
VEHICLE_TURN_MAX = 25.0
PERSON_MIN_FRAC = 0.15    # a person in a character shot: >= 15 % of the frame height
SHIP_MIN_FRAC = 0.30      # a ship in its hero shot: >= 30 % of the frame width
ASPECT = 16 / 9
DRONE = ("fpv_flythrough", "fpv_dive", "tracking_low", "reveal_rise", "orbit", "crane_down")   # Robin: drone + FPV
FPV = ("fpv_dive", "fpv_flythrough", "tracking_low")
# v3 FPV moves (core/fpvcam.js, WP1): counted only when the engine's catalog lists them (moves_of), so today's prompts stay as they are
FPV_V3 = ("freefall_follow", "chase", "proximity_pass", "orbit_reveal", "fpv_line", "cloud_tunnel")
DRONE += FPV_V3
FPV += FPV_V3
DRONE_EVERY_S = 10.0      # at least one drone move per ~10 s of exterior shots
OTHER_SHIPS = re.compile(r"\b(carpathia|californian|olympic|britannic|lusitania|rescue ship|another ship|second ship)\b", re.I)
POWER_EVERY_S = 15.0      # a 3D superpower at least every ~15 s of 3D, and one in the cold open
POWERS = ("bullet_time", "time_compression", "scale", "impossible_pov", "globe_dive", "then_now", "cutaway",
          "underwater", "wreck_today")
# ── v3 (fern grammar, WP7 4 Oct 2026) — everything below is used only when the catalog has the v3 kinds / moves, or when
# the caller switches real-footage slots on (storyboard(footage=True)); a pre-v3 engine sees today's prompts and checks
POWERS_V3 = ("one_take", "evidence", "void_stage")       # an FPV one-take with hidden cuts; real photos / film inside the
                                                          # 3D world; the black void stage for menace
V3_MARKERS = ("archive.desk", "stage.void", "light.spot", "para.jumper", "aircraft.halifax", "sky.cloud_layer",
              "label.strip", "figure.bust", "town.bohemian_village")
V3_ITEMS = ("archive.", "stage.", "light.", "fog.", "para.", "figure.bust", "aircraft.halifax", "sky.cloud_layer",
            "town.bohemian_village", "town.prague_1942", "landmark.prague_castle", "vehicle.mercedes_320",
            "vehicle.tram_prague")
CLOSED_V3 = ("archive.desk", "archive.wall", "archive.frame", "archive.projector", "archive.screen", "archive.tv",
             "archive.relief", "archive.paper_label", "archive.photo", "archive.filmstrip", "stage.void")
V3_GRADE_FALLBACK = {"nocturne": "cold", "dossier": "sepia", "void_red": "neutral", "void_blue": "cold",
                     "interior_warm": "warm", "archive_bw": "bleach"}
FOOTAGE_MIN, FOOTAGE_MAX = 0.8, 8.0     # s: a real-footage slot (fern's bursts: 0.7-1.6 s per clip, 2-22 clips)
FOOTAGE_SHARE = 0.5                      # a moment is at most half real footage (fern's cold open: 35 %)
FOOT_ID_STEP = 1000                      # the 2nd, 3rd... 3D piece of a moment split by footage: id + 1000, + 2000...
NEG_EVERY_S = 20.0                       # at most one negative flash per ~20 s of 3D (fern: hard pivots only)
WOW_EVERY_S = 20.0                       # at most one wow move (whip / crash zoom) per ~20-30 s
FACE_MIN_M = 1.0                         # never a lit mannequin face closer than 1 m (a bust: 1.2 m)
# the words that name something the detail kit can show (checked only when the catalog lists the kind)
DETAIL_WORDS = [
    (r"\b(\d{1,2}[:.]\d{2}|o'clock|midnight|(ten|twenty|quarter|half) past (one|two|three|four|eleven|twelve)|"
     r"(eleven|twelve|one|two|three|four) (ten|fifteen|twenty|thirty|forty|forty-five|fifty))\b",
     ("detail.wall_clock", "detail.watch", "detail.clock")),
    (r"\bbells?\b", ("detail.bell",)),
    (r"\b(telegraph|full astern|full speed|engine orders?|stop (the )?engines?)\b", ("detail.telegraph",)),
    (r"\b(distress (call|signal)|cqd|sos|wireless|marconi|morse)\b", ("detail.wireless",)),
    (r"\b(plans?|blueprints?|drawings?|compartments?|bulkheads?)\b", ("detail.papers",)),
    (r"\b(letter|telegram|newspaper|headlines?|chart)\b", ("detail.papers",)),
    (r"\b(lifebuoys?|life ?rings?|life ?belts?|life ?jackets?)\b", ("detail.lifebuoy",)),
    (r"\b(lanterns?)\b", ("detail.lantern",)),
    (r"\b(plates|china|dishes|cutlery|tableware|dinner)\b", ("detail.tableware",)),
]
NOT_PEOPLE = {"north", "south", "east", "west", "atlantic", "pacific", "new", "york", "april", "may", "june", "march",
              "january", "february", "july", "august", "september", "october", "november", "december", "monday",
              "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "the", "her", "his", "their", "at",
              "in", "on", "by", "subscribe", "white", "star", "line", "royal", "navy", "god"}
SIZES = {"ship.liner_1912": (269.0, 28.0), "ship.warship": (180.0, 26.0), "ship.sailing_ancient": (40.0, 10.0),
         "ship.troller": (12.0, 4.0), "ship.longtail": (10.0, 2.0), "ship.rowboat": (7.0, 2.0)}

SPEC_DOC = """{ "id": "m0_liner", "dur": 2.6, "scale": "extreme_wide|wide|medium|close|insert", "beat": "what the viewer sees and why",
  "look": {"time": "dawn|morning|noon|afternoon|golden|dusk|night|overcast", "sky": "clear|scattered|overcast|storm|smoke|storm_green",
           "fog": 0..1, "haze": 0..1, "grade": "neutral|warm|cold|sepia|bleach", "exposure": 1.0},
  "weather": {"rain": 0..1, "snow": 0..1, "dust": 0..1, "ash": 0..1, "embers": 0..1, "wind": 0..1},
  "world": {"biome": "<a biome>", "seed": 1, "relief": 0..1, "vegetation": 0..1, "season": "spring|summer|autumn|winter",
            "coast": {"sea": "east", "shore": 60, "cliffs": "none"}, "grass_radius": 80,
            "features": [{"type": "road|river|lake|ridge|valley|forest_edge|cliff", "from": [x,z], "to": [x,z], "at": [x,z]}]},
  "cast": [{"ref": "<cast id>", "at": [x,z], "heading": deg, "action": "<an action>", "path": [[x,z],...], "point_at": [x,z],
            "actions": [{"t": s, "action": "<an action>"}]}],
  "groups": [{"kind": "<figure.* kind>", "count": n, "formation": "column|line|square|crowd|scatter", "at": [x,z],
              "size": [w,d], "heading": deg, "action": "<an action>", "speed": m_per_s, "path": [[x,z],...], "params": {}}],
  "objects": [{"kind": "<kind>", "at": [x,z], "heading": deg, "action": "<an action>", "speed": m_per_s, "path": [[x,z],...], "params": {}}],
  "structures": [{"kind": "<kind>", "at": [x,z], "heading": deg, "size": "small|medium|large", "params": {}}],
  "labels": [{"text": "Place", "sub": "Date", "style": "almanac|almanac_sans|stone|bronze|gold|clay|neon|ice", "at": [x,z],
              "elev": m, "on": "ref:<id>|objects:N", "offset": [dx,dy,dz], "screen": 0.03, "t_in": s, "t_out": s,
              "reveal": "type|fade|rise|scale|ground"}],
  "camera": {"move": "[MOVES]",
             "speed": "slow|medium|fast", "altitude": [start_m, end_m],
             "target": "stage|ref:<id>|groups:N|objects:N|structures:N|labels:N|[x,z]",
             "side": "left|right|front|back", "passes": ["groups:0"], "end": "rise|continue|settle", "fov": 40,
             "keys": [{"t": 0, "at": [x,z], "alt": m, "look_at": [x,z], "look_h": m, "fov": 36}], "limits": "eye|macro", "strict": true,
             "lens": [{"t": 0, "fov": 40}], "dolly_zoom": {"t": [t0, t1], "fov": 24, "target": "ref:<id>"},
             "focus": [{"t": 0, "target": "ref:<id>", "fstop": 1.4}], "shake": [{"t": s, "amp": 0.6, "dur": 0.8, "freq": 8}],
             "handheld": 0.5},
  "clock": {"offset": world_s, "keys": [{"t": 0, "rate": 1}], "sync": {"t": s, "w": s}},
  "transition": {"in": "cut|warp|whiteout", "out": "cut|warp|whiteout"} }"""


def _read(name: str) -> str:
    try:
        return (HERE / name).read_text(encoding="utf-8")
    except OSError:
        return ""


# ── autostyle v2 look presets (engine core/presets.js; Frontier stamps look.preset on every scene in threed._video) ───
# looks.json: per preset the director's [LOOK] paragraph, the review's "the look is intentional" line (rubric), the QA
# line (qa notes) and a staging recipe (appended to the cookbook). documentary = today's text exactly; every prompt of a
# video without a preset is byte-identical to before.
DOC_LOOK = ("THE LOOK (fixed, it is the brand): stylized realism, a feature-film previz grown up. Faceless white mannequins for\n"
            "every person (never a human face), real materials and costumes, era-accurate ships, vehicles and buildings,\n"
            "atmospheric light, fog and weather. Captions live in the bottom quarter of the frame: keep it free of text and of the\n"
            "subject's key action.")


def _looks() -> dict:
    try:
        d = json.loads(_read("looks.json") or "{}")
    except ValueError:
        d = {}
    d = {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
    d.setdefault("documentary", {"director": DOC_LOOK})
    return d


LOOKS = _looks()
PRESETS = list(LOOKS)                        # the look presets the engine knows (threed._cfg validates against these)


def look_id(look) -> str:
    """a look preset id, or "" for documentary / none / an unknown name"""
    p = str(look or "").strip().lower()
    return p if p in LOOKS and p != "documentary" else ""


def look_text(look, part: str) -> str:
    """the preset's text for one prompt part: director | review | qa | cookbook ("" when there is none)"""
    p = look_id(look)
    if not p:
        return DOC_LOOK if part == "director" else ""
    return str(LOOKS[p].get(part) or (DOC_LOOK if part == "director" else ""))


def _kinds(catalog: dict) -> dict:
    return catalog.get("kinds", catalog) if isinstance(catalog, dict) else {}


def _exp(v) -> bool:
    """an engine feature marked "EXPERIMENTAL — do not use yet" in its catalog desc"""
    if isinstance(v, dict):
        v = v.get("desc", "")
    return isinstance(v, str) and v.strip().upper().startswith("EXPERIMENTAL")


def usable_kinds(catalog: dict) -> dict:
    return {k: v for k, v in _kinds(catalog).items() if not _exp(v)}


def exp_params(catalog: dict, kind: str) -> set:
    return {k for k, d in ((_kinds(catalog).get(kind) or {}).get("params") or {}).items() if _exp(d)}


def exp_camera_keys(catalog: dict) -> set:
    cam = (catalog or {}).get("camera") if isinstance(catalog, dict) else None
    return {k for k, v in (cam or {}).items() if _exp(v)}


def moves_of(catalog: dict) -> list:
    """the camera moves this engine has (its catalog), in the director's order"""
    cam = (catalog or {}).get("camera") if isinstance(catalog, dict) else None
    got = [m for m in (cam or {}).get("moves") or [] if isinstance(m, str) and m != "map_dive" and not _exp((cam or {}).get(m))]
    return list(dict.fromkeys(BASE_MOVES + got)) if got else list(BASE_MOVES)


ENGINE = HERE.parent / "engine"
_SRC = {}


def engine_src(rel: str) -> str:
    """a file of the synced engine (threed/engine/<rel>), read once"""
    if rel not in _SRC:
        try:
            _SRC[rel] = (ENGINE / rel).read_text(encoding="utf-8")
        except OSError:
            _SRC[rel] = ""
    return _SRC[rel]


def engine_min_shot() -> float:
    """the engine's shortest scene: spec.js clamps `dur` (2 s until E2 v2 allowed 1.5 s)"""
    m = re.search(r"dur\s*<\s*([0-9.]+)\s*\|\|\s*dur\s*>", engine_src("core/spec.js"))
    try:
        return max(1.0, min(3.0, float(m.group(1)))) if m else 2.0
    except ValueError:
        return 2.0


def anchor_targets() -> bool:
    """True when camera.target may name an anchor ('titanic.bow'): the engine's subjectOf resolves it"""
    src = engine_src("core/camera.js")
    a = src.find("export function subjectOf")
    if a < 0:
        return False
    b = src.find("\n}\n", a)                                    # the function's own closing brace (column 0)
    return "anchor" in src[a:b if b > 0 else a + 3000]


def has_feature(catalog: dict, need: str) -> bool:
    """`<!--needs:X-->` blocks: X = a kind (ship.iceberg), a kind prefix (fx.rocket*), ~part (a kind containing it),
    move:<name>, action:<kind>:<act>, param:<kind>:<param>, !X (only while X is missing), several joined by '+'"""
    kinds = usable_kinds(catalog)                           # EXPERIMENTAL kinds count as missing
    for one in [x.strip() for x in need.split("+") if x.strip()]:
        if "|" in one:                                       # a|b: any of them
            if not any(has_feature(catalog, alt) for alt in one.split("|") if alt.strip()):
                return False
            continue
        if one.startswith("!"):                              # shown only while the feature is missing
            if has_feature(catalog, one[1:]):
                return False
            continue
        if one.startswith("~"):                              # any kind whose name contains it
            if not any(one[1:] in k for k in kinds):
                return False
            continue
        if one.startswith("src:"):                           # src:<file under engine/>:<text in it> (a bug fix)
            _, rel, txt = (one.split(":", 2) + ["", ""])[:3]
            if not txt or txt not in engine_src(rel):
                return False
            continue
        if one == "footage":                                 # v3: the caller switched real-footage slots on
            if not (isinstance(catalog, dict) and catalog.get("_footage")):
                return False
            continue
        if one.startswith(("grade:", "transition:", "label:", "camkey:")):   # v3: the catalog's look / transition /
            if not _catalog_lists(catalog, one):                             # label / camera sections list it
                return False
            continue
        if one.startswith("move:"):
            if one[5:] not in moves_of(catalog):
                return False
        elif one.startswith("action:"):
            _, k, a = (one.split(":") + ["", ""])[:3]
            if a not in ((kinds.get(k) or {}).get("actions") or []):
                return False
        elif one.startswith("param:"):
            _, k, p = (one.split(":") + ["", ""])[:3]
            if p not in ((kinds.get(k) or {}).get("params") or {}) or p in exp_params(catalog, k):
                return False
        elif one.endswith("*"):
            if not any(k.startswith(one[:-1]) for k in kinds):
                return False
        elif one not in kinds:
            return False
    return True


def _catalog_lists(catalog: dict, need: str) -> bool:
    """v3 needs: grade:<g> (catalog look.grade), transition:<t> (transitions in/out), label:<style> (labels.styles),
    camkey:<key> (a camera key the catalog documents: whip, zoom, profile)"""
    if not isinstance(catalog, dict):
        return False
    sec, _, name = need.partition(":")
    if sec == "grade":
        return name in ((catalog.get("look") or {}).get("grade") or [])
    if sec == "transition":
        tr = catalog.get("transitions") or {}
        return name in (list(tr.get("in") or []) + list(tr.get("out") or []))
    if sec == "label":
        return name in ((catalog.get("labels") or {}).get("styles") or [])
    if sec == "camkey":
        cam = catalog.get("camera") or {}
        return name in cam and not _exp(cam.get(name))
    return False


def v3_engine(catalog: dict) -> bool:
    """the engine behind this catalog has the v3 (fern grade) kit: its kinds or its FPV moves"""
    kinds = usable_kinds(catalog or {})
    return any(k in kinds for k in V3_MARKERS) or any(m in moves_of(catalog or {}) for m in FPV_V3)


def _v3_item(it) -> bool:
    return isinstance(it, dict) and str(it.get("kind", "")).startswith(V3_ITEMS)


def _closed_v3(s: dict) -> bool:
    """a v3 closed set (no story clock, no exterior grammar): the dossier desk / a wall / a frame / the projector / a
    relief in the dark, the black void stage, a bust in its void, a world biome 'interior', a keys camera inside the
    bomber's hold"""
    if not isinstance(s, dict):
        return False
    items = [it for sec in ("objects", "structures") for it in s.get(sec) or [] if isinstance(it, dict)]
    for it in items:
        k = str(it.get("kind", ""))
        if k in CLOSED_V3 or (k == "figure.bust" and it.get("void")):
            return True
        if k == "aircraft.halifax" and it.get("interior") and (s.get("camera") or {}).get("move") == "keys":
            return True
    return str((s.get("world") or {}).get("biome", "")) == "interior" and any(_v3_item(it) for it in items)


def is_footage(s) -> bool:
    """a real-footage slot the director left free (v3): {"id", "dur", "footage": "what the real film shows"}"""
    return isinstance(s, dict) and (bool(s.get("footage")) or str(s.get("type", "")).lower() == "footage"
                                    or str(s.get("kind", "")).lower() == "footage")


def _biomes(catalog: dict) -> list:
    """the world biomes a scene may name; v3 adds 'interior' (world.interior: the archive sets' dark room)"""
    kinds = _kinds(catalog)
    out = sorted({k.split(".", 1)[1] for k in kinds if k.startswith("biome.")}) or ["plains"]
    if "world.interior" in kinds and v3_engine(catalog) and "interior" not in out:
        out.append("interior")
    return out


def _grade_ok(catalog: dict, g: str) -> bool:
    grades = (catalog or {}).get("look", {}).get("grade") if isinstance((catalog or {}).get("look"), dict) else None
    return g in grades if isinstance(grades, list) else True


def _trans_ok(catalog: dict, t: str, side: str) -> bool:
    tr = (catalog or {}).get("transitions") if isinstance(catalog, dict) else None
    lst = tr.get(side) if isinstance(tr, dict) else None
    return t in lst if isinstance(lst, list) else True


def filter_needs(text: str, catalog: dict) -> str:
    """drop the `<!--needs:X--> ... <!--/needs-->` blocks whose feature this engine does not have yet (the COOKBOOK
    documents the next engine's features before the main session syncs it; the director never sees them early)"""
    # innermost blocks first (a block holds no other opening tag), until none is left: blocks may nest
    pat = re.compile(r"<!--\s*needs:([^>]*?)\s*-->((?:(?!<!--\s*needs:).)*?)<!--\s*/needs\s*-->\n?", re.DOTALL)
    text = text or ""
    for _ in range(12):
        new = pat.sub(lambda m: m.group(2) if has_feature(catalog, m.group(1)) else "", text)
        if new == text:
            break
        text = new
    return text


def cookbook(catalog: dict, look=None) -> str:
    """COOKBOOK.md + every director/kits/*.md (D2: an engine kit's own director doc — E5's explosions — is dropped in
    there instead of editing the COOKBOOK; `<!--needs:...-->` blocks hide what this engine does not have yet).
    look: the video's look preset — its staging recipe (looks.json) is appended; none = today's text"""
    txt = _read("COOKBOOK.md")
    try:
        for f in sorted((HERE / "kits").glob("*.md")):
            if not f.name.startswith(("_", ".")):
                part = f.read_text(encoding="utf-8")
                if f.name.startswith("v3_") and not filter_needs(part, catalog).strip():
                    continue                    # a v3 kit doc whose features this engine lacks adds nothing (not even a blank line)
                txt += "\n\n" + part
    except OSError:
        pass
    out = filter_needs(txt, catalog).replace("[MIN SHOT]", f"{engine_min_shot():g}")
    if film_look(look):                         # FILM (4 Oct): THE FILM COOKBOOK, 41 devices (NOCTURNE only)
        out += "\n\n" + filter_needs(_read("film_cookbook.md"), catalog).strip()
    rec = look_text(look, "cookbook")
    return out + "\n\n" + rec if rec else out


NEW_MOVE_NOTES = {"fpv_dive": "fpv_dive (a steep FPV dive onto the subject)",
                  "tracking_low": "tracking_low (low and fast beside a moving subject)",
                  # v3 (fpvcam.js; listed only once the catalog has them)
                  "freefall_follow": "freefall_follow (falls with a falling subject, clouds streaming past)",
                  "chase": "chase (a lagged FPV chase behind a moving subject)",
                  "proximity_pass": "proximity_pass (skims past a wing / hull / tower with strong parallax)",
                  "orbit_reveal": "orbit_reveal (a spiral in or out around the subject, rising)",
                  "fpv_line": "fpv_line (a flown FPV line through waypoints)",
                  "cloud_tunnel": "cloud_tunnel (flies a corridor through the cloud layer onto the subject)"}


def catalog_text(catalog: dict, limit: int = 60000, look=None) -> str:
    """one line per kind: name — desc [actions] {params}. The limit must hold EVERY kind (it was 16000 chars: 72 of 176
    kinds — ships, the iceberg, space, towns, landmarks, props — never reached the director). A kind made for one look
    preset (its entry's `look`: lib/game's game.* for QUEST) is listed only to a director of that look."""
    kinds = usable_kinds(catalog)
    lk = look_id(look)
    rows = []
    for k in sorted(kinds):
        v = kinds[k] if isinstance(kinds[k], dict) else {}
        if v.get("look") and str(v.get("look")) != lk:
            continue
        acts = ",".join(v.get("actions", [])[:10])
        params = ",".join([x for x, d in (v.get("params") or {}).items() if not _exp(d)][:12])
        rows.append(f"{k} — {str(v.get('desc', ''))[:100]}" + (f" [{acts}]" if acts else "") + (f" {{{params}}}" if params else ""))
    return "\n".join(rows)[:limit]


def moves_doc(catalog: dict) -> str:
    """the engine's own docs of its camera moves (catalog["camera"][<move>]: E4's space moves carry their params there —
    without them the director filmed 6,720 m planets with generic orbits and the camera lost them)"""
    cam = (catalog or {}).get("camera") if isinstance(catalog, dict) else None
    rows = []
    for m in moves_of(catalog):
        doc = (cam or {}).get(m)
        if isinstance(doc, str) and doc.strip() and not _exp(doc):
            rows.append(f"{m}: {doc.strip()}")
    return "\n".join(rows)


def _moment_words(m: dict) -> str:
    """a moment's words with their start times (the director cuts on words); falls back to the plain text"""
    ws = m.get("words") or []
    if not ws:
        return "    " + m.get("text", "")
    out, line = [], "   "
    for w in ws:
        tok = f" {float(w[1]):.1f} {w[0]}"
        if len(line) + len(tok) > 116:
            out.append(line)
            line = "   "
        line += tok
    out.append(line)
    return "\n".join(out)


def _floor_text(m: dict) -> str:
    """the must-show floor of a moment for the director: the script's beats and the things the lexicon found"""
    try:
        fl = floor_musts(m)
    except Exception:                                           # noqa: BLE001
        return ""
    if not fl:
        return ""
    rows = [f"      {f['id']} {f['type']} '{f['text']}'" + (" (the script's beat — never skip)" if f["src"] == "script" else "")
            for f in fl]
    return ("\n    MUST-SHOW FLOOR (keep these ids in \"musts\"; add every other concrete thing the words name):\n"
            + "\n".join(rows))


def _moment_notes(m: dict) -> str:
    """the script writer's notes for the part of the film this moment is in (beats.md section prose)"""
    ns = [str(x) for x in m.get("notes") or [] if str(x).strip()]
    return ("\n    SCRIPT NOTES FOR THIS PART: " + " | ".join(ns)[:900]) if ns else ""


PHOTOS_HEAD = ("PHOTOS — real archival photographs of this story's people and places, ready for the archive.* kinds (desk\n"
               "prints, a pinned wall, a frame, a photo relief). Use one by its id: \"photo\": \"<id>\" where the kind takes \"src\"\n"
               "(Frontier puts the file in). A real face comes ONLY from these photos, never from a 3D figure; a photo is a print\n"
               "lying or hanging in the world (never pasted flat over the frame, never full screen).")


def photos_text(photos) -> str:
    """v3 (Frontier threed.photo_pool): the director's PHOTOS block — a ready text, or [(id, caption)] / {id: caption
    or {caption}}; "" for none (the prompt is then byte-identical to before)"""
    if not photos:
        return ""
    if isinstance(photos, str):
        return photos.strip()
    rows = []
    for x in (photos.items() if isinstance(photos, dict) else photos):
        pid, cap = (x[0], x[1]) if isinstance(x, (list, tuple)) and len(x) >= 2 else (x, "")
        if isinstance(cap, dict):
            cap = cap.get("caption") or cap.get("subject") or ""
        rows.append(f"  {pid} — {str(cap)[:160]}")
    return PHOTOS_HEAD + "\n" + "\n".join(rows) if rows else ""


def spec_doc(catalog: dict, moves: list) -> str:
    """THE SPEC block: SPEC_DOC, and on a v3 engine its grades / transitions / label styles / the director's v3 notes"""
    doc = SPEC_DOC.replace("[MOVES]", "|".join(moves))
    if not v3_engine(catalog):
        return doc
    g = [x for x in GRADES_V3 if _grade_ok(catalog, x)]
    if g:
        doc = doc.replace('"grade": "neutral|warm|cold|sepia|bleach", "exposure": 1.0}',
                          '"grade": "neutral|warm|cold|sepia|bleach|' + "|".join(g) + '", "exposure": 1.0, "dark": "pitch|low",\n'
                          '           "moon": {"az": deg, "el": deg}, "keep_hue": "#ff2a14"}')
    if has_feature(catalog, "label.strip"):
        doc = doc.replace('"style": "almanac|almanac_sans|stone|bronze|gold|clay|neon|ice", "at": [x,z],',
                          '"style": "strip|almanac|almanac_sans|stone|bronze|gold|clay|neon|ice", "text2": "role (strip)", "at": [x,z],')
    tv = [x for x in TRANSITIONS_V3 if _trans_ok(catalog, x, "out")]
    if tv:
        doc = doc.replace('"transition": {"in": "cut|warp|whiteout", "out": "cut|warp|whiteout"} }',
                          '"transition": {"in": "cut|warp|whiteout|' + "|".join(x for x in tv if x != "occlude") + '", "out": "cut|warp|whiteout|'
                          + "|".join(tv) + ' | {\"kind\": \"occlude\", \"by\": \"objects:N\", \"frames\": 6} | {\"kind\": \"negative\", \"dur\": 0.15}"},\n'
                          '  "layers": ["the moving subject", "the second moving layer: snow / smoke / clouds / dust / light"],\n'
                          '  "colour": "the beat\'s colour in the colour script (nocturne / dossier / void / warm / newsreel)" }')
    return doc


def photo_ids(photos) -> list:
    """the ids of the PHOTOS pool (a dict, a list of (id, caption), or the block text photos_text() made)"""
    if not photos:
        return []
    if isinstance(photos, str):
        return re.findall(r"^\s+(\S+) — ", photos, flags=re.M)
    if isinstance(photos, dict):
        return [str(k) for k in photos]
    return [str(x[0] if isinstance(x, (list, tuple)) else x) for x in photos]


def fix_photo_ids(board: dict, ids: list, warn: list) -> None:
    """v3: every "photo" the director wrote must be a PHOTOS id — a near miss ("heydrich_portrait") becomes the id
    it names, an invented one is removed (the print falls back to a document card, never a wrong face)"""
    ids = [str(i) for i in ids or []]

    def walk(o, sid):
        if isinstance(o, dict):
            ph = o.get("photo")
            if isinstance(ph, str) and ids and ph not in ids:
                hit = next((i for i in ids if i.startswith(ph) or ph.startswith(i.rsplit("_", 1)[0])), None) or \
                    (difflib.get_close_matches(ph, ids, n=1, cutoff=0.75) or [None])[0]
                if hit:
                    warn.append(f"{sid} photo {ph} -> {hit}")
                    o["photo"] = hit
                else:
                    warn.append(f"{sid} photo {ph} is not in PHOTOS — removed (never an invented face)")
                    o.pop("photo", None)
                    if not o.get("src") and o.get("kind") in (None, "photo"):
                        o["kind"] = "doc"
            for v in list(o.values()):
                walk(v, sid)
        elif isinstance(o, list):
            for v in o:
                walk(v, sid)
    for m in board.get("moments") or []:
        for sc in m.get("scenes") or []:
            walk(sc.get("objects"), sc.get("id"))


def build_prompt(title: str, lines: list, moments: list, catalog: dict, language_line: str,
                 context: str = "", section: str = "", notes: str = "", look=None, photos=None,
                 footage: bool = False, treatment: dict = None) -> str:
    # v3: footage=True (the caller has real archival for this video) shows the FOOTAGE SLOT blocks (<!--needs:footage-->)
    catalog = dict(catalog, _footage=True) if footage and isinstance(catalog, dict) else catalog
    look_txt = look_text(look, "director")
    if film_look(look):                           # FILM (4 Oct): THE FILMMAKER'S RULES right under the look (NOCTURNE)
        look_txt += "\n\n" + filter_needs(_read("film_rules.md"), catalog).strip()
    tpl = filter_needs(_read("prompt.md"), catalog).replace("[LOOK]", look_txt)   # the look preset
    if film_look(look) and treatment:             # FILM: the treatment, right before the narration and the moments
        tpl = tpl.replace("THE NARRATION (seconds and words):\n[LINES]",
                          treatment_text(treatment, moments) + "\n\nTHE NARRATION (seconds and words):\n[LINES]")
    ln = "\n".join(f"{a:7.1f}-{b:6.1f} {txt}" for a, b, txt in lines)
    mo = "\n".join(f"{m['id']}: {m['t0']:.1f}-{m['t1']:.1f} ({m['t1'] - m['t0']:.1f} s, >= "
                   f"{shots_needed(m['t1'] - m['t0'])} shots)\n{_moment_words(m)}{_floor_text(m)}{_moment_notes(m)}"
                   for m in moments)
    notes = (notes or "").strip() or "(none)"
    ph = photos_text(photos)                      # v3: real photos the director may lay on archive.* props
    if ph:
        context = f"{context or '(none)'}\n\n{ph}"
    if "[NOTES]" not in tpl:
        context = f"{context or '(none)'}\n\nTHE SCRIPT WRITER'S NOTES FOR THE WHOLE FILM:\n{notes}"
    moves = moves_of(catalog)
    extra = [NEW_MOVE_NOTES.get(x, x) for x in moves if x not in BASE_MOVES]
    tpl = tpl.replace("[MIN SHOT]", f"{engine_min_shot():g}")
    tpl = tpl.replace("[FPV MOVES]", " / ".join(f"`{m}`" for m in FPV if m in moves)) \
             .replace("[DRONE MOVES]", ", ".join(f"`{m}`" for m in DRONE if m in moves))
    return (tpl.replace("[LANGUAGE LINE]", language_line).replace("[TITLE]", title)
            .replace("[SPEC]", spec_doc(catalog, moves))
            .replace("[NEW MOVES]", ", ".join(extra) if extra else "and `keys` for a designed path")
            .replace("[MONEY KIT]", "").replace("[COOKBOOK]", cookbook(catalog, look))
            .replace("[CATALOG]", catalog_text(catalog, look=look) + ("\n\nCAMERA MOVES — the engine's own docs (use these params):\n"
                                                         + moves_doc(catalog) if moves_doc(catalog) else ""))
            .replace("[SECTION]", section or "the whole video").replace("[CONTEXT]", context or "(none)")
            .replace("[NOTES]", notes)
            .replace("[LINES]", ln[:60000]).replace("[MOMENTS]", mo))


def shots_needed(length: float) -> int:
    return max(1, int(math.ceil(length / SECONDS_PER_SHOT - 1e-6)))


def _json_fix(txt: str) -> str:
    """the usual syntax slips of a long generated JSON: trailing commas, a missing comma between objects / arrays /
    values on separate lines"""
    t = re.sub(r",\s*([}\]])", r"\1", txt)
    t = re.sub(r"}\s*{", "}, {", t)
    t = re.sub(r"]\s*\[", "], [", t)
    t = re.sub(r'(["}\]0-9el])\s*\n(\s*")', r"\1,\n\2", t)
    return t


def _json_object(raw: str):
    raw = raw or ""
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        raise ValueError("no JSON object in the reply")
    txt = m.group(0)
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        try:
            return json.loads(_json_fix(txt))
        except json.JSONDecodeError:
            pass
        # a trailing remark after the object: cut at the last brace that parses
        for end in range(len(txt), 0, -1):
            if txt[end - 1] == "}":
                try:
                    return json.loads(txt[:end])
                except json.JSONDecodeError:
                    continue
        raise


def _pick(name, pool: list, v3: list, default: str):
    """v3 names only when spelled exactly; anything else snaps to the old pool as before (_nearest)"""
    return (name, None) if isinstance(name, str) and name in v3 else _nearest(name, pool, default)


def _nearest(name, pool: list, default: str):
    name = str(name or "")
    if name in pool:
        return name, None
    hit = difflib.get_close_matches(name, pool, n=1, cutoff=0.4)
    return (hit[0], f"{name} -> {hit[0]}") if hit else (default, f"{name} -> {default}")


def _num(v, default: float) -> float:
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def scale_of(s: dict) -> str:
    raw = str(s.get("scale") or "").strip().lower().replace("-", "_")
    raw = SCALE_ALIASES.get(raw, raw)
    return raw if raw in SCALES else ""


def render_spec(s: dict) -> dict:
    """the scene as the engine gets it: the director's notes (scale, beat) stay in the board"""
    out = json.loads(json.dumps(s))
    for k in DIRECTOR_KEYS:
        out.pop(k, None)
    return out


def clean_scene(s: dict, kinds: dict, cast_ids: set, biomes: list, warn: list, moves: list = None,
                catalog: dict = None) -> dict:
    """fix one scene spec in place so the engine can load it; unknown kinds become the nearest catalog kind; an
    EXPERIMENTAL kind is dropped, an EXPERIMENTAL param or camera key is removed"""
    moves = moves or MOVES
    exp_k = {k for k, v in kinds.items() if _exp(v)}
    kinds = {k: v for k, v in kinds.items() if k not in exp_k}
    kind_names = list(kinds)
    sid = s.get("id")
    cam = s.setdefault("camera", {})
    if not isinstance(cam, dict):
        cam = s["camera"] = {}
    for key in exp_camera_keys(catalog or {}) & set(cam):
        warn.append(f"{sid} camera.{key} is experimental in this engine — removed")
        cam.pop(key, None)
    cam["move"], w = _nearest(cam.get("move", "fpv_flythrough"), moves, "fpv_flythrough")
    if w: warn.append(f"{sid} camera {w}")
    # camera.target takes whole items only (engine subjectOf): an anchor ('titanic.bow', 'objects:0.bow') falls back
    # to the stage — aim at its ship instead
    tg = cam.get("target")
    if isinstance(tg, str) and "." in tg and not tg.startswith("ref:") and not anchor_targets():
        head = tg.split(".", 1)[0]
        objs = s.get("objects") or []
        k = next((i for i, o in enumerate(objs) if isinstance(o, dict) and (o.get("id") == head or f"objects:{i}" == head)),
                 None)
        if k is not None:
            cam["target"] = f"objects:{k}"
            warn.append(f"{sid} camera.target {tg} -> objects:{k} (anchors are not camera targets; aim keys look_at there)")
    if cam["move"] == "keys" and not (isinstance(cam.get("keys"), list) and len(cam["keys"]) >= 2):
        cam["move"] = "push_in"
        warn.append(f"{sid} keys move without two keys -> push_in")
    look = s.setdefault("look", {})
    if not isinstance(look, dict):
        look = s["look"] = {}
    look.pop("preset", None)                 # the video's look preset is stamped by Frontier (threed._video), never per shot
    look["time"], _ = _nearest(look.get("time", "morning"), TIMES, "morning")
    look["sky"], _ = _nearest(look.get("sky", "scattered"), SKIES, "scattered")
    if isinstance(look.get("film"), dict):                # v3 look.film: the engine's ranges
        for key, lo, hi in (("grain_px", 1, 3), ("weave", 0, 1), ("flicker", 0, 1), ("halation", 0, 1), ("dirt", 0, 1),
                            ("vig_pow", 1, 2)):
            if isinstance(look["film"].get(key), (int, float)):
                look["film"][key] = max(lo, min(hi, look["film"][key]))
        if "matte" in look["film"] and look["film"]["matte"] not in (0, 2.0, 2.39):
            look["film"]["matte"] = 2.39 if _num(look["film"]["matte"], 0) > 2.2 else 2.0 if _num(look["film"]["matte"], 0) > 1 else 0
    elif "film" in look:
        look.pop("film", None)
    if "grade" in look:
        look["grade"], _ = _pick(look.get("grade"), GRADES, GRADES_V3, "neutral")
        if look["grade"] in GRADES_V3 and not _grade_ok(catalog or {}, look["grade"]):
            warn.append(f"{sid} grade {look['grade']} is not in this engine -> {V3_GRADE_FALLBACK[look['grade']]}")
            look["grade"] = V3_GRADE_FALLBACK[look["grade"]]
    world = s.setdefault("world", {})
    if not isinstance(world, dict):
        world = s["world"] = {}
    if "biome" not in world and "interior" in biomes:          # v3 engine: a scene that names no world
        world["biome"] = "interior" if _closed_v3(s) else "plains" if "plains" in biomes else biomes[0]
    world["biome"], w = _nearest(str(world.get("biome", biomes[0])).replace("biome.", ""), biomes, biomes[0])
    if w: warn.append(f"{sid} biome {w}")
    for sec in ("groups", "objects", "structures"):
        keep = []
        for it in s.get(sec, []) or []:
            if not isinstance(it, dict) or not it.get("kind"):
                continue
            if it["kind"] in exp_k:
                warn.append(f"{sid} dropped {it['kind']}: experimental in this engine")
                continue
            # an unknown kind is never mapped to a lookalike (29 Sep: "a lantern is not a flashlight"): only a spelling
            # slip (ratio >= 0.85) is corrected; anything else is dropped and noted, and the must checks send it to
            # the prop builder
            k, w = it["kind"], None
            if k not in kinds:
                hit = difflib.get_close_matches(str(k), kind_names, n=1, cutoff=0.85)
                if hit:
                    k, w = hit[0], f"{it['kind']} -> {hit[0]}"
                else:
                    k = ""
            if not k:
                warn.append(f"{sid} dropped an unknown {sec[:-1]} {it.get('kind')} (no such kind — build it with the "
                            f"prop builder, never a lookalike)")
                s.setdefault("_dropped", []).append(str(it.get("kind")))
                continue
            it["kind"] = k
            if w: warn.append(f"{sid} {sec} {w}")
            for prm in exp_params(catalog or {}, k):
                if prm in it or prm in (it.get("params") or {}):
                    it.pop(prm, None)
                    (it.get("params") or {}).pop(prm, None)
                    warn.append(f"{sid} {k}.{prm} is experimental in this engine — removed")
            acts = (kinds.get(k) or {}).get("actions") or []
            if acts and it.get("action") and it["action"] not in acts:
                a, _ = _nearest(it["action"], acts, acts[0])
                warn.append(f"{sid} {k} has no action '{it['action']}' -> {a}")
                it["action"] = a
            if sec == "groups":
                it["count"] = max(1, min(3000, int(_num(it.get("count"), 20))))
            keep.append(it)
        s[sec] = keep
    # interiors are closed sets (Robin: "water in the room with the guy"): never on a sea world
    if any(str(it.get("kind", "")).startswith("interior.") for it in s["structures"]) and world["biome"] in SEA_BIOMES:
        warn.append(f"{sid} interior on the {world['biome']} world -> {INTERIOR_WORLD['biome']} (closed set)")
        world.pop("coast", None)
        world.update(INTERIOR_WORLD)
    cast_acts = (kinds.get("cast") or {}).get("actions") or []
    keep = []
    for c in s.get("cast", []) or []:
        if not (isinstance(c, dict) and c.get("ref") in cast_ids):
            continue
        for holder in [c] + [a for a in (c.get("actions") or []) if isinstance(a, dict)]:
            if cast_acts and holder.get("action") and holder["action"] not in cast_acts:
                # never a lookalike action ('crawl' was mapped to 'cpr', 'throw' to 'sit_ground'): a spelling slip or
                # the same posture only, else idle — the must checks then flag the posture the words need
                want = str(holder["action"])
                hit = difflib.get_close_matches(want, cast_acts, n=4, cutoff=0.5)
                a = next((h for h in hit if difflib.SequenceMatcher(None, want, h).ratio() >= 0.85
                          or (_pclass(h) & _pclass(want) and not ({"stand"} >= _pclass(h)))), "idle")
                warn.append(f"{sid} {c['ref']} has no action '{want}' -> {a}")
                holder["action"] = a
        keep.append(c)
    s["cast"] = keep
    labels, look_ui = [], []
    for lb in s.get("labels", []) or []:
        # a look's own world-space UI (lib/game: game.tag, game.select — listed only under that look) keeps its params
        if isinstance(lb, dict) and (kinds.get(str(lb.get("kind") or "")) or {}).get("section") == "labels" \
                and (kinds.get(str(lb.get("kind") or "")) or {}).get("look"):
            look_ui.append(lb)
            continue
        if not isinstance(lb, dict) or not str(lb.get("text", "")).strip():
            continue
        lb["style"], _ = _pick(lb.get("style", "almanac"), LABEL_STYLES, LABEL_STYLES_V3, "almanac")
        if lb["style"] == "strip" and not has_feature(catalog or {}, "label.strip"):
            lb["style"] = "almanac"                 # v3 typewriter strip on an engine without it: the old stamp
        lb["text"] = str(lb["text"])[:48 if lb["style"] == "strip" else 40]
        if lb["style"] not in STORY_LABELS:
            lb["text"] = lb["text"][:28].upper()
        if lb["style"] == "strip":                  # v3: a screen-space paper strip (fern's date / name tag)
            if lb.get("text2") is not None:
                lb["text2"] = str(lb["text2"])[:60]
            if any(x.get("style") == "strip" for x in labels):
                warn.append(f"{sid} a second strip label dropped (one strip per shot)")
                continue
        labels.append(lb)
    s["labels"] = labels[:2] + look_ui[:4]
    tr = s.setdefault("transition", {})
    if not isinstance(tr, dict):
        tr = s["transition"] = {}
    for side in ("in", "out"):
        v = tr.get(side, "cut")
        if isinstance(v, dict):                 # v3: {kind, dur, by, frames}; an old kind becomes its plain string
            v = dict(v)
            v["kind"], _ = _pick(v.get("kind", "cut"), TRANSITIONS, TRANSITIONS_V3, "cut")
            tr[side] = v if v["kind"] in TRANSITIONS_V3 else v["kind"]
        else:
            tr[side], _ = _pick(v, TRANSITIONS, TRANSITIONS_V3, "cut")
        _v3_side(tr, side, cam, sid, warn, catalog)
    _v3_camera(cam, sid, warn, catalog)
    _v3_targets(s, cam, sid, warn)
    # a dissolve is made by the assembly between two shots of one moment (then/now): pair_dissolves() checks it
    sc = scale_of(s)
    if sc:
        s["scale"] = sc
    else:
        s.pop("scale", None)
    s.pop("version", None)
    return s


def _tkind(v) -> str:
    return str(v.get("kind") if isinstance(v, dict) else v or "cut")


def _v3_side(tr: dict, side: str, cam: dict, sid, warn: list, catalog: dict) -> None:
    """v3 transitions on one side of a shot: only what this engine lists; occlude only `out`, with its `by` (default:
    the camera target) and 3-10 frames; negative 0.12-0.2 s, flash 0.2, burn / leak 0.4-0.5, iris 0.5"""
    v = tr.get(side)
    k = _tkind(v)
    if k not in TRANSITIONS_V3:
        return
    if not _trans_ok(catalog or {}, k, side) or (k == "occlude" and side != "out"):
        warn.append(f"{sid} transition {side} {k} is not available here -> cut")
        tr[side] = "cut"
        return
    d = dict(v) if isinstance(v, dict) else {"kind": k}
    if k == "occlude":
        by = d.get("by") or cam.get("target")
        if not (isinstance(by, str) and re.match(r"^(ref:|objects:|structures:|groups:)", by)):
            warn.append(f"{sid} occlude without an object to fly into (by) -> cut")
            tr[side] = "cut"
            return
        d["by"] = by.split(".")[0] if by.startswith(("objects:", "structures:", "groups:")) else by
        d["frames"] = int(max(3, min(10, round(_num(d.get("frames"), 6)))))
        d.pop("dur", None)
    else:
        lo, hi = {"negative": (0.12, 0.2), "flash": (0.15, 0.3), "burn": (0.35, 0.6), "leak": (0.35, 0.6),
                  "iris": (0.4, 0.6)}[k]
        if "dur" in d:
            d["dur"] = round(max(lo, min(hi, _num(d.get("dur"), hi))), 3)
    tr[side] = d if (len(d) > 1) else k


def _v3_camera(cam: dict, sid, warn: list, catalog: dict) -> None:
    """v3 camera layers: at most 2 whips (0.15-0.35 s), 2 crash zooms (0.12-1 s), bank_max <= 30, profile fpv only"""
    if not isinstance(cam, dict):
        return
    if "bank_max" in cam:
        b = _num(cam.get("bank_max"), 18.0)
        cam["bank_max"] = round(max(0.0, min(30.0, b)), 1)
        if b > 25:
            warn.append(f"{sid} bank_max {b:g} -> {cam['bank_max']:g} (banks over 25 deg only in a real hard turn)")
    if "profile" in cam and str(cam.get("profile")) != "fpv":
        cam.pop("profile", None)
    for key, lo, hi in (("whip", 0.15, 0.35), ("zoom", 0.12, 1.0)):
        if key not in cam:
            continue
        if not has_feature(catalog or {}, f"camkey:{key}"):
            cam.pop(key, None)
            warn.append(f"{sid} camera.{key} is not in this engine — removed")
            continue
        lst = [dict(x) for x in (cam[key] if isinstance(cam[key], list) else [cam[key]]) if isinstance(x, dict)]
        for x in lst:
            if "dur" in x:
                x["dur"] = round(max(lo, min(hi, _num(x.get("dur"), hi))), 3)
        if len(lst) > 2:
            warn.append(f"{sid} camera.{key}: {len(lst)} -> 2 (one wow move per 20-30 s)")
        cam[key] = lst[:2]
        if not cam[key]:
            cam.pop(key, None)


def _v3_targets(s: dict, cam: dict, sid, warn: list) -> None:
    """v3 camera params the kit docs fix: a follow / chase on a para.stick names its jumper (objects:N alone frames the
    whole stick as one box: the lead leaves the frame) — jumper_0, rig_0 when it opens in the shot; a keys camera on a
    Halifax aims at its body anchor (a bare objects:N is measured from the ground 1.3 km below); FPV params in range"""
    if not isinstance(cam, dict):
        return
    move = str(cam.get("move") or "")
    tg = cam.get("target")
    m = re.match(r"^objects:(\d+)$", str(tg or ""))
    objs = s.get("objects") or []
    it = objs[int(m.group(1))] if m and int(m.group(1)) < len(objs) and isinstance(objs[int(m.group(1))], dict) else None
    if it is not None:
        k = str(it.get("kind", ""))
        if k == "para.stick" and move in ("freefall_follow", "chase", "orbit_reveal", "keys"):
            ph = [str(x) for x in it.get("phases") or []]
            anchor = "rig_0" if any(x in ph for x in ("deploy", "descent", "landing")) else "jumper_0"
            cam["target"] = f"{tg}.{anchor}"
            warn.append(f"{sid} camera.target {tg} (a whole para.stick) -> {cam['target']}")
        elif k == "aircraft.halifax" and move == "keys":
            cam["target"] = f"{tg}.body"
            warn.append(f"{sid} camera.target {tg} (the Halifax, keys) -> {cam['target']}")
    rng = {"freefall_follow": {"orbit": (-40, 40), "drift_in": (0, 1), "wobble": (0, 1), "look_up": (-30, 40)},
           "proximity_pass": {"clearance": (1.5, 8)}, "orbit_reveal": {"deg": (-300, 300)}}.get(move, {})
    for key, (lo, hi) in rng.items():
        if isinstance(cam.get(key), (int, float)) and not lo <= cam[key] <= hi:
            v = cam[key]
            cam[key] = max(lo, min(hi, v))
            warn.append(f"{sid} camera.{key} {v:g} -> {cam[key]:g} (the {move} range)")
    if move == "freefall_follow" and "rel" in cam and not (isinstance(cam["rel"], list) and len(cam["rel"]) == 3
                                                         and all(isinstance(v, (int, float)) for v in cam["rel"])):
        cam.pop("rel", None)
        warn.append(f"{sid} camera.rel is not [side, up, back] — the default is used")


def v3_transitions(scenes: list, warn: list, mid) -> None:
    """v3, inside one moment: flash / burn / leak / iris on both sides of their cut (out of A + in of B); a negative
    on ONE side only (the incoming shot keeps it); nothing changes on a board without v3 transitions"""
    for a, b in zip(scenes, scenes[1:]):
        ta, tb = a.setdefault("transition", {}), b.setdefault("transition", {})
        ka, kb = _tkind(ta.get("out")), _tkind(tb.get("in"))
        if ka == "negative" and kb == "negative":
            ta["out"] = "cut"
            warn.append(f"moment {mid}: a negative on both sides of {a['id']} | {b['id']} -> only on {b['id']}")
            continue
        for x, y, side in ((ka, kb, "in"), (kb, ka, "out")):
            if x in ("flash", "burn", "leak", "iris") and y in ("cut", "None", ""):
                (tb if side == "in" else ta)[side] = x
                warn.append(f"moment {mid}: {x} paired across {a['id']} | {b['id']}")


SIGNATURES = ("sash", "armband", "medals", "epaulettes", "scarf")


def clean_cast(cast: list) -> list:
    """CastDefs the engine can dress: `signature` keeps only the engine's named details (anything else is a warning)"""
    out = []
    for c in cast or []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        sig = [w for w in re.split(r"[ ,+]+", str(c.get("signature") or "").lower()) if w in SIGNATURES]
        if sig:
            c["signature"] = " ".join(dict.fromkeys(sig))
        else:
            c.pop("signature", None)
        out.append(c)
    return out


# ── geometry of a spec (no engine: flat ground, straight-line motion) — enough to measure a keys camera ───────────────
def _dirv(h: float) -> tuple:
    return math.sin(math.radians(h)), -math.cos(math.radians(h))


def _xz(v):
    if isinstance(v, (list, tuple)) and len(v) >= 2:
        return float(_num(v[0], 0)), float(_num(v[-1] if len(v) == 2 else v[2], 0))
    return 0.0, 0.0


def _along(path: list, dist: float) -> tuple:
    pts = [_xz(p) for p in path if isinstance(p, (list, tuple)) and len(p) >= 2]
    if not pts:
        return 0.0, 0.0
    for a, b in zip(pts, pts[1:]):
        seg = math.hypot(b[0] - a[0], b[1] - a[1])
        if dist <= seg and seg > 1e-6:
            u = dist / seg
            return a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
        dist -= seg
    return pts[-1]


def item_pos(it: dict, t: float) -> tuple:
    """where a cast/object item is at scene time t (straight-line approximation of its motion)"""
    speed = _num(it.get("speed"), 0.0)
    start = _num(it.get("start"), 0.0)
    tt = max(0.0, t - start)
    if isinstance(it.get("path"), list) and len(it["path"]) >= 2 and speed > 0:
        return _along(it["path"], speed * tt)
    x, z = _xz(it.get("at") or [0, 0])
    act = str(it.get("action") or "")
    if speed > 0 and act in ("sail", "drive", "fly", "walk", "run", "sprint", "march", "move"):
        dx, dz = _dirv(_num(it.get("heading"), 0.0))
        return x + dx * speed * tt, z + dz * speed * tt
    return x, z


# the liner's deck points (titanic.js anchors): metres forward of midship, metres to port, height above the sea
LINER_ANCHORS = {"bow": (130.5, 0, 15.0), "forecastle": (114.5, 0, 15.0), "crows_nest": (94.0, 0, 30.2),
                 "bridge": (72.7, 0, 20.0), "bridge_wing": (73.5, 14.3, 19.7), "bridge_wing_starboard": (73.5, -14.3, 19.7),
                 "well_deck": (88.5, 0, 11.0), "boat_deck": (14.5, 11.0, 19.8), "boat_deck_starboard": (14.5, -11.0, 19.8),
                 "stern_deck": (-120.5, 0, 14.0), "stern": (-131.5, 0, 13.5), "midship": (0, 0, 10.0)}


def anchor_pos(s: dict, ref: str, t: float):
    """(x, y, z) of a liner deck point '<id>.<anchor>' / 'objects:N.<anchor>' at time t (straight-line motion), or None"""
    m = re.match(r"^(.+)\.([a-z_0-9]+)$", str(ref or ""))
    if not m:
        return None
    objs = s.get("objects") or []
    head, name = m.group(1), m.group(2)
    mo = re.match(r"objects:(\d+)$", head)
    ship = objs[int(mo.group(1))] if mo and int(mo.group(1)) < len(objs) else next(
        (o for o in objs if isinstance(o, dict) and o.get("id") == head), None)
    if not ship or name not in LINER_ANCHORS or str(ship.get("kind")) != "ship.liner_1912":
        return None
    k = _num(ship.get("length"), 269.0) / 269.0
    fwd, port, y = LINER_ANCHORS[name]
    x0, z0 = item_pos(ship, t)
    h = _num(ship.get("heading"), 0.0)
    fx, fz = _dirv(h)
    px, pz = _dirv(h - 90)
    return x0 + fx * fwd * k + px * port, y * math.sqrt(k), z0 + fz * fwd * k + pz * port


def target_of(s: dict, ref, t: float):
    """(x, y, z, item, section) of a camera target at time t, or None"""
    if isinstance(ref, (list, tuple)) and len(ref) >= 2:
        x, z = _xz(ref)
        return x, 1.2, z, None, "point"
    ref = str(ref or "stage")
    if ref == "stage":
        return 0.0, 1.2, 0.0, None, "stage"
    m = re.match(r"(objects|structures|groups|labels):(\d+)", ref)
    if m:
        sec, k = m.group(1), int(m.group(2))
        lst = s.get(sec) or []
        if k < len(lst) and isinstance(lst[k], dict):
            it = lst[k]
            x, z = item_pos(it, t)
            kind = str(it.get("kind", ""))
            y = 12.0 if kind == "ship.liner_1912" else 1.0 if sec == "groups" else 2.0
            if _v3_item(it):                                # v3: a bomber at 1300 m, a stick at 1000 m, a desk top
                y = _num(it.get("y"), 0.76 if kind == "archive.desk" else 1.55 if kind.startswith(("figure.bust",
                                                                                                    "archive.relief")) else y)
            return x, y, z, it, sec
        return None
    if ref.startswith("ref:"):
        for c in s.get("cast") or []:
            if c.get("ref") == ref[4:]:
                place = c.get("on") if isinstance(c.get("on"), str) else c.get("at") if isinstance(c.get("at"), str) else None
                if place and place != "stage":                # a person on a ship's deck point
                    ap = anchor_pos(s, place, t)
                    if ap:
                        return ap[0], ap[1] - 0.6, ap[2], c, "cast"
                x, z = item_pos(c, t)
                return x, 1.1, z, c, "cast"
    ap = anchor_pos(s, ref, t)
    if ap:
        return ap[0], ap[1], ap[2], None, "anchor"
    return None


def _key_cam(k: dict, s: dict, cam: dict, t: float):
    """(pos, look, fov) of one camera key; look defaults to the target"""
    if isinstance(k.get("pos"), (list, tuple)) and len(k["pos"]) >= 3:
        pos = tuple(_num(v, 0) for v in k["pos"][:3])
    else:
        x, z = _xz(k.get("at") or [0, 0])
        pos = (x, _num(k.get("alt"), 2.0), z)
    if isinstance(k.get("look"), (list, tuple)) and len(k["look"]) >= 3:
        look = tuple(_num(v, 0) for v in k["look"][:3])
    elif isinstance(k.get("look_at"), (list, tuple)) and len(k["look_at"]) >= 2:
        x, z = _xz(k["look_at"])
        look = (x, _num(k.get("look_h"), 1.5), z)
    else:
        tg = target_of(s, cam.get("target"), t)
        look = (tg[0], tg[1], tg[2]) if tg else (0.0, 1.2, 0.0)
    return pos, look, _num(k.get("fov"), _num(cam.get("fov"), 40.0))


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _norm(a):
    return math.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2)


def _angle(a, b) -> float:
    na, nb = _norm(a), _norm(b)
    if na < 1e-6 or nb < 1e-6:
        return 0.0
    c = max(-1.0, min(1.0, (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (na * nb)))
    return math.degrees(math.acos(c))


def _project(pos, look, fov, p):
    """normalised screen coordinates (x right, y up, -1..1) of a world point, or None behind the camera"""
    f = _sub(look, pos)
    fl = _norm(f) or 1.0
    f = (f[0] / fl, f[1] / fl, f[2] / fl)
    r = (f[1] * 0 - f[2] * 1, f[2] * 0 - f[0] * 0, f[0] * 1 - f[1] * 0)      # f x up(0,1,0)
    rl = _norm(r) or 1.0
    r = (r[0] / rl, r[1] / rl, r[2] / rl)
    u = (r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0])
    v = _sub(p, pos)
    zc = v[0] * f[0] + v[1] * f[1] + v[2] * f[2]
    if zc <= 0.1:
        return None
    th = math.tan(math.radians(fov) / 2)
    return ((v[0] * r[0] + v[1] * r[1] + v[2] * r[2]) / (zc * th * ASPECT),
            (v[0] * u[0] + v[1] * u[1] + v[2] * u[2]) / (zc * th))


def _keys_sorted(cam: dict, dur: float) -> list:
    ks = [k for k in cam.get("keys") or [] if isinstance(k, dict)]
    n = len(ks)
    out = []
    for i, k in enumerate(ks):
        t = _num(k.get("t"), dur * i / max(1, n - 1))
        out.append((max(0.0, min(dur, t)), k))
    return sorted(out, key=lambda x: x[0])


def camera_metrics(s: dict) -> dict:
    """how much a keys camera changes over the shot: subject size (zoom), angle around the look point (arc), view
    direction (pan), travel; its kind of motion; the hero's size in frame. Templates move by design."""
    cam = s.get("camera") or {}
    move = cam.get("move") or "fpv_flythrough"
    dur = _num(s.get("dur"), 4.0)
    out = {"move": move, "kind": move}
    if move != "keys":
        return out
    ks = _keys_sorted(cam, dur)
    if len(ks) < 2:
        return out
    (t0, k0), (t1, k1) = ks[0], ks[-1]
    p0, l0, f0 = _key_cam(k0, s, cam, t0)
    p1, l1, f1 = _key_cam(k1, s, cam, t1)
    # the subject: the camera's target where it is at each key (a sailing ship comes closer), else the look point
    tg0, tg1 = target_of(s, cam.get("target"), t0), target_of(s, cam.get("target"), t1)
    c0 = (tg0[0], tg0[1], tg0[2]) if tg0 and cam.get("target") not in (None, "stage") else l0
    c1 = (tg1[0], tg1[1], tg1[2]) if tg1 and cam.get("target") not in (None, "stage") else l1
    d0, d1 = max(0.3, _norm(_sub(c0, p0))), max(0.3, _norm(_sub(c1, p1)))
    zoom = (d0 / d1) * (math.tan(math.radians(f0) / 2) / max(1e-3, math.tan(math.radians(f1) / 2)))
    arc = _angle(_sub(p0, c0), _sub(p1, c1))
    pan = _angle(_sub(l0, p0), _sub(l1, p1))
    # the path's own bends (a 3-key arc returns to its start direction but still moved)
    travel = sum(_norm(_sub(_key_cam(b, s, cam, tb)[0], _key_cam(a, s, cam, ta)[0])) for (ta, a), (tb, b) in zip(ks, ks[1:]))
    for (ta, a) in ks[1:-1]:
        pm, lm, _ = _key_cam(a, s, cam, ta)
        pan = max(pan, _angle(_sub(l0, p0), _sub(lm, pm)))
        arc = max(arc, _angle(_sub(p0, c0), _sub(pm, c0)))
    scale_k = max(1.0, dur / 4.0)
    if _closed_v3(s):                                   # v3: a desk / void / relief push is slow by design (fern 2-3 %/s)
        scale_k *= 0.5
    need_z, need_a, need_p = ZOOM_MIN * scale_k, ARC_MIN * scale_k, PAN_MIN * scale_k
    zs, as_, ps = abs(math.log(max(1e-3, zoom))) / math.log(1 + need_z), arc / need_a, pan / need_p
    rise = (p1[1] - p0[1])
    best = max(zs, as_, ps)
    if best < 1.0:
        kind = "still" if best < 0.34 else "static"
    elif best == zs:
        kind = "push" if zoom > 1 else "pull"
    elif best == as_:
        kind = ("rise" if rise > 0 else "drop") if abs(rise) > 0.5 * max(1.0, math.hypot(p1[0] - p0[0], p1[2] - p0[2])) else "arc"
    else:
        kind = "pan"
    out.update({"kind": f"keys:{kind}", "zoom": round(zoom, 3), "arc": round(arc, 1), "pan": round(pan, 1),
                "travel": round(travel, 1), "dist": [round(d0, 1), round(d1, 1)], "motion": round(best, 2)})
    # the hero's size in frame (character shots and ship hero shots)
    tg = cam.get("target")
    sizes = []
    for (t, k) in (ks[0], ks[-1]):
        p, l, f = _key_cam(k, s, cam, t)
        tp = target_of(s, tg, t)
        if not tp:
            continue
        d = max(0.3, _norm(_sub((tp[0], tp[1], tp[2]), p)))
        if tp[4] == "cast":
            h = 1.8 * _num(((tp[3] or {}).get("build") or {}).get("height"), 1.0)
            sizes.append(("person_h", h / (2 * d * math.tan(math.radians(f) / 2))))
        elif tp[3] and str(tp[3].get("kind", "")) in SIZES:
            L, B = SIZES[str(tp[3]["kind"])]
            hx, hz = _dirv(_num(tp[3].get("heading"), 0.0))
            v = _sub((tp[0], tp[1], tp[2]), p)
            vl = math.hypot(v[0], v[2]) or 1.0
            cosang = abs((hx * v[0] + hz * v[2]) / vl)
            proj = L * math.sqrt(max(0.0, 1 - cosang ** 2)) + B * cosang
            hfov = 2 * math.atan(math.tan(math.radians(f) / 2) * ASPECT)
            sizes.append(("ship_w", proj / (2 * d * math.tan(hfov / 2))))
    if sizes:
        out["hero"] = sizes[0][0]
        out["hero_frac"] = round(max(v for _, v in sizes), 3)
    return out


def label_positions(s: dict) -> list:
    """(label index, screen x, screen y) of story labels that stand at a fixed place, sampled over their life (reveal
    +0.6 s, middle, end), for keys cameras"""
    cam = s.get("camera") or {}
    if cam.get("move") != "keys":
        return []
    dur = _num(s.get("dur"), 4.0)
    ks = _keys_sorted(cam, dur)
    if len(ks) < 2:
        return []
    out = []
    for i, lb in enumerate(s.get("labels") or []):
        if lb.get("on") or not isinstance(lb.get("at"), (list, tuple)):
            continue
        t_in = min(dur, _num(lb.get("t_in"), 0.0) + 0.6)
        t_out = min(dur, _num(lb.get("t_out"), dur))
        for t in sorted({round(t_in, 2), round((t_in + max(t_in, t_out)) / 2, 2), round(max(t_in, t_out - 0.1), 2)}):
            sp = _label_at(s, cam, ks, lb, t)
            if sp:
                out.append((i, round(sp[0], 2), round(sp[1], 2)))
    return out


def _label_at(s: dict, cam: dict, ks: list, lb: dict, t: float):
    """screen (x, y) of a fixed label at time t under a keys camera (linear between the keys around t)"""
    prev, nxt = ks[0], ks[-1]
    for a, b in zip(ks, ks[1:]):
        if a[0] <= t <= b[0]:
            prev, nxt = a, b
            break
    pa, la, fa = _key_cam(prev[1], s, cam, prev[0])
    pb, lb_, fb = _key_cam(nxt[1], s, cam, nxt[0])
    u = 0.0 if nxt[0] <= prev[0] else (t - prev[0]) / (nxt[0] - prev[0])
    pos = tuple(pa[j] + (pb[j] - pa[j]) * u for j in range(3))
    look = tuple(la[j] + (lb_[j] - la[j]) * u for j in range(3))
    x, z = _xz(lb["at"])
    return _project(pos, look, fa + (fb - fa) * u, (x, _num(lb.get("elev"), 2.0), z))


def path_turns(it: dict) -> float:
    """the sharpest heading change at a corner of an item's path (deg)"""
    pts = [_xz(p) for p in it.get("path") or [] if isinstance(p, (list, tuple)) and len(p) >= 2]
    worst = 0.0
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        h1 = math.degrees(math.atan2(b[0] - a[0], -(b[1] - a[1])))
        h2 = math.degrees(math.atan2(c[0] - b[0], -(c[1] - b[1])))
        worst = max(worst, abs((h2 - h1 + 540) % 360 - 180))
    return worst


SEATED = ("sit", "sit_ground")
STAND_UP = ("stand", "stand_up", "get_up", "rise", "attention", "walk", "run", "sprint", "march", "ride", "cheer",
            "take_cover", "struck_fall", "lie_back", "enter", "ski", "dig", "cpr")
_POSTURE = []


def posture_engine() -> bool:
    """True when the engine keeps a seated figure seated through upper-body actions (E1, Frontier 3D v2: look_up,
    speak, point, watch, wave play as seated variants; only an explicit stand or a whole-body action stands it up)"""
    if not _POSTURE:
        try:
            src = (HERE.parent / "engine" / "lib" / "human" / "cast.js").read_text(encoding="utf-8")
            _POSTURE.append("STAND_WORDS" in src and "seatOverlay" in src)
        except OSError:
            _POSTURE.append(False)
    return _POSTURE[0]
# furniture of the rooms at heading 0 (local x east, z south; engine/lib/human/interiors.js): name, centre, size x, z
FURNITURE = {"interior.study": [("the desk", 0.3, -0.6, 1.6, 0.8), ("the armchair", -1.1, 1.4, 0.95, 0.95),
                                ("the fireplace", 0.0, 2.95, 1.6, 0.5), ("the bookshelves", -2.3, 0.05, 0.35, 4.6)],
             "interior.office": [("the desk", 0.3, -0.6, 1.6, 0.8), ("the bookshelves", -2.3, -1.8, 0.35, 1.4),
                                 ("the filing cabinets", -2.2, 2.3, 0.5, 1.2)]}
TALL = ("the bookshelves",)     # solids over 1.8 m: the engine keeps the camera 0.6 m from them (and from the walls)
QA_MARGIN = 0.65


def _room_local(st: dict, x: float, z: float) -> tuple:
    """a world point in the room's own frame (the room turns by -heading: interiors.js place.rotation.y)"""
    ax, az = _xz(st.get("at") or [0, 0])
    h = math.radians(_num(st.get("heading"), 180.0))
    dx, dz = x - ax, z - az
    # world = R(-h) local  ->  local = R(h) world, with three.js y-rotation x' = x cos + z sin, z' = -x sin + z cos
    return dx * math.cos(h) + dz * math.sin(h), -dx * math.sin(h) + dz * math.cos(h)


def room_checks(s: dict) -> list:
    """figures inside the furniture or the walls of a known room; a camera key outside the room"""
    v = []
    kinds_fp = {"interior.study": (5, 6.5), "interior.office": (5, 7), "interior.cellar": (4, 6), "interior.bunker": (4, 6),
                "interior.storm_cellar": (3, 5.6), "interior.small_room": (2.2, 5.4), "interior.cell": (3.7, 4.2),
                "interior.palace_hall": (14, 34)}
    for st in s.get("structures") or []:
        k = str(st.get("kind", ""))
        if k not in kinds_fp:
            continue
        W, L = kinds_fp[k]
        who = [(f"{c.get('ref')}", c) for c in s.get("cast") or []]
        for name, c in who:
            lx, lz = _room_local(st, *_xz(c.get("at") or [0, 0]))
            if abs(lx) > W / 2 - 0.3 or abs(lz) > L / 2 - 0.3:
                v.append(f"figure_in_wall: {name} at {c.get('at')} is outside or inside the walls of {k} "
                         f"({W} x {L} m around {st.get('at')})")
                continue
            for fname, cx, cz, fw, fd in FURNITURE.get(k, []):
                if abs(lx - cx) < fw / 2 + 0.05 and abs(lz - cz) < fd / 2 + 0.05:
                    v.append(f"figure_in_furniture: {name} at {c.get('at')} stands inside {fname} of {k} — see the "
                             f"COOKBOOK's room layout (seated at the desk: [0.3, 0.15], heading 0, room heading 0)")
        cam = s.get("camera") or {}
        if cam.get("move") == "keys":
            for kk in cam.get("keys") or []:
                if not isinstance(kk, dict):
                    continue
                if isinstance(kk.get("pos"), (list, tuple)) and len(kk["pos"]) >= 3:
                    px, pz = _num(kk["pos"][0], 0), _num(kk["pos"][2], 0)
                else:
                    px, pz = _xz(kk.get("at") or [0, 0])
                lx, lz = _room_local(st, px, pz)
                if abs(lx) > W / 2 - 0.1 or abs(lz) > L / 2 - 0.1:
                    v.append(f"camera_outside_room: a camera key at [{px:.1f}, {pz:.1f}] is outside {k} ({W} x {L} m) — "
                             f"it films the back of the walls")
                    break
                near = [f for f in FURNITURE.get(k, []) if f[0] in TALL and abs(lx - f[1]) < f[3] / 2 + QA_MARGIN
                        and abs(lz - f[2]) < f[4] / 2 + QA_MARGIN]
                if abs(lx) > W / 2 - QA_MARGIN or abs(lz) > L / 2 - QA_MARGIN or near:
                    what = near[0][0] if near else "a wall"
                    v.append(f"camera_in_solid: a camera key at [{px:.1f}, {pz:.1f}] is within 0.6 m of {what} of {k} — "
                             f"the engine lifts it through the ceiling; see the COOKBOOK's free space")
                    break
        elif k.startswith("interior."):
            v.append(f"interior_move: {cam.get('move')} in {k} flies out of the room — use keys at eye level")
    return v


def engine_features(catalog: dict) -> dict:
    """what the engine behind this catalog already does by itself (so the checks don't flag it)"""
    return {"smooth_paths": has_feature(catalog or {}, "nature.iceberg"),       # E2: paths filleted by turn radius
            "wind_sea": has_feature(catalog or {}, "nature.iceberg")}           # E1/E2: sea state follows the wind


def scene_checks(s: dict, feats: dict = None, money: set = None) -> tuple:
    """-> (metrics, [violation strings]) of one scene against the v2 grammar"""
    feats = feats or {}
    money = money or set()
    v = []
    dur = _num(s.get("dur"), 4.0)
    met = camera_metrics(s)
    met["dur"] = round(dur, 2)
    met["scale"] = scale_of(s) or "?"
    if dur > MAX_SHOT + 0.05:
        v.append(f"shot_long: {dur:.1f} s is over the {MAX_SHOT:.0f} s maximum — split it into 2-3 shots")
    if not scale_of(s):
        v.append("no_scale: declare the shot scale (extreme_wide|wide|medium|close|insert)")
    kind = met.get("kind", "")
    if kind in ("keys:static", "keys:still") and not (kind == "keys:still" and dur <= STILL_MAX):
        v.append(f"static_camera: the keys barely move (size x{met.get('zoom', 1):.2f}, arc {met.get('arc', 0):.0f}°, "
                 f"view {met.get('pan', 0):.0f}° over {dur:.1f} s) — push >= {int(ZOOM_MIN * 100 * max(1, dur / 4))} %, "
                 f"or arc/pan >= {ARC_MIN * max(1, dur / 4):.0f}°, or use a move template")
    frac = met.get("hero_frac")
    sc = scale_of(s)
    if frac is not None and met.get("hero") == "person_h" and sc in ("medium", "close", "insert") and frac < PERSON_MIN_FRAC:
        v.append(f"subject_small: the person is {100 * frac:.0f} % of the frame height in a {sc} shot (>= "
                 f"{100 * PERSON_MIN_FRAC:.0f} %): closer or a longer lens")
    if frac is not None and met.get("hero") == "ship_w" and (sc == "wide" or s.get("id") in money) and frac < SHIP_MIN_FRAC:
        v.append(f"subject_small: the ship fills {100 * frac:.0f} % of the frame width (hero shots >= "
                 f"{100 * SHIP_MIN_FRAC:.0f} %): closer, or fov 20-30")
    world = s.get("world") or {}
    if str(world.get("biome", "")) in SEA_BIOMES and "wind" not in (s.get("weather") or {}) \
            and not any(str(it.get("kind", "")).startswith("interior.") for it in s.get("structures") or []):
        v.append("sea_state: a sea scene without weather.wind — set it (0 glassy calm, 0.35 gentle, 0.5 chop, 1 storm; "
                 "the Titanic night is 0)")
    if any(str(it.get("kind", "")).startswith("interior.") for it in s.get("structures") or []) \
            and str(world.get("biome", "")) in SEA_BIOMES:
        v.append("interior_water: an interior on a sea world shows water in the room — use a land world")
    for c in s.get("cast") or []:
        acts = [c.get("action")] + [a.get("action") for a in c.get("actions") or [] if isinstance(a, dict)]
        acts = [a for a in acts if a]
        if any(a in SEATED for a in acts):
            # E1's engine keeps a seated figure seated through upper-body actions; the older one stands it up for any
            standing = [a for a in acts if a not in SEATED and (a in STAND_UP or not posture_engine())]
            if standing:
                v.append(f"seated_stands: {c.get('ref')} sits and then does {', '.join(standing)} — the figure stands "
                         f"up where it sits (inside the desk or chair); keep one posture per shot, cut to show him rise")
    for sec in ("objects", "groups"):
        for i, it in enumerate(s.get(sec) or []):
            k = str(it.get("kind", ""))
            lim = SHIP_TURN_MAX if k.startswith("ship.") else VEHICLE_TURN_MAX if k.startswith(("vehicle.", "aircraft.")) else None
            if lim and isinstance(it.get("path"), list) and len(it["path"]) >= 3 and not feats.get("smooth_paths"):
                turn = path_turns(it)
                if turn > lim:
                    v.append(f"heading_snap: {sec}:{i} ({k}) turns {turn:.0f}° at one path point (max {lim:.0f}°) — "
                             f"more points on a wide arc")
    v += room_checks(s)
    cam = s.get("camera") or {}
    tg = cam.get("target")
    things = [o for o in s.get("objects") or [] if not str(o.get("kind", "")).startswith(("space.starfield", "water."))]
    if (tg in (None, "", "stage") or isinstance(tg, (list, tuple))) and not _interior(s):
        v.append("no_hero: the camera has no hero — name it as camera.target (a person, the ship, the boat, the berg, "
                 "the prop); an empty sea is not a shot" + ("" if (s.get("cast") or s.get("groups") or things) else
                                                            " and there is nothing in it"))
    head = str(tg or "").split(".")[0] if isinstance(tg, str) else ""
    mo = re.match(r"objects:(\d+)$", head)
    objs = s.get("objects") or []
    ship = objs[int(mo.group(1))] if mo and int(mo.group(1)) < len(objs) else next(
        (o for o in objs if isinstance(o, dict) and head and o.get("id") == head), None)
    if ship and str(ship.get("action")) == "sink" and str(ship.get("final", "under")) == "under":
        sk = dict(ship.get("sink") or {}, **{k: ship[k] for k in ("t0", "dur") if k in ship})
        gone = _num(sk.get("t0"), 0.0) + 0.97 * _num(sk.get("dur"), 20.0)
        w0 = _num((s.get("clock") or {}).get("offset"), 0.0)
        if w0 >= gone:
            v.append(f"no_hero: the camera looks at {tg}, but she is already under water by world time {w0:.0f} s "
                     f"(her sink ends at {gone:.0f} s) — an empty sea; aim at what is left (the boats, the people, the "
                     f"wreckage) or start the world earlier")
    details = [o for o in s.get("objects") or [] if str(o.get("kind", "")).startswith("detail.")]
    if scale_of(s) == "insert" and len(details) > 1:
        v.append(f"insert_crowded: {len(details)} details in one insert — one idea per insert, its readable face big")
    seen_lb = set()
    for i, x, y in label_positions(s):
        if i in seen_lb:
            continue
        top = 100 * (1 - (y + 1) / 2)
        if y < -0.5:
            seen_lb.add(i)
            v.append(f"label_low: labels:{i} reaches {top:.0f} % from the top — in the caption zone; raise it (elev) "
                     f"or aim the camera lower")
        elif y > 0.72 or abs(x) > 0.85:
            seen_lb.add(i)
            v.append(f"label_edge: labels:{i} drifts to the frame edge ({top:.0f} % from the top, x {x:+.2f}) as the "
                     f"camera moves — keep stamps 15-70 % from the top for their whole life")
    for i, lb in enumerate(s.get("labels") or []):
        if str(lb.get("reveal")) == "rise" and _num(lb.get("elev"), 0) > 30:
            v.append(f"label_edge: labels:{i} rises in high in the sky — use reveal type or fade for high stamps")
    # night readability: an extreme wide at night needs a readable silhouette on the horizon
    if str((s.get("look") or {}).get("time")) == "night" and scale_of(s) == "extreme_wide":
        frac = met.get("hero_frac")
        if frac is None or frac < 0.2:
            v.append("night_void: an extreme wide at night reads as a tiny ship in a blue void — make it wide, or a low "
                     "camera with the lit hero >= 20 % of the frame width on the horizon line")
    # wrong stand-ins: a second Titanic model, or the Titanic model named as another ship, up close
    liners = [o for o in s.get("objects") or [] if str(o.get("kind")) == "ship.liner_1912"]
    own = lambda o: any(k in o or k in (o.get("params") or {}) for k in ("funnels", "length", "livery"))
    cam0 = None
    ks0 = _keys_sorted(s.get("camera") or {}, _num(s.get("dur"), 4.0)) if (s.get("camera") or {}).get("move") == "keys" else []
    if ks0:
        cam0 = _key_cam(ks0[0][1], s, s.get("camera") or {}, ks0[0][0])[0]
    near = lambda o: cam0 is None or math.hypot(cam0[0] - _xz(o.get("at") or [0, 0])[0],
                                                cam0[2] - _xz(o.get("at") or [0, 0])[1]) < 4000
    others = liners[1:] if len(liners) > 1 else (liners if OTHER_SHIPS.search(str(s.get("beat") or "")) else [])
    for o in others:
        if not own(o) and near(o):
            v.append("wrong_standin: the four-funnel Titanic model stands in for another ship — give it its own "
                     "funnels/length/livery (COOKBOOK) or keep it a line of lights > 4 km away")
            break
    return met, v


def power_backed(s: dict, pw: str, nxt: dict = None, prv: dict = None) -> str:
    """"" when the declared superpower is really in the spec, else why not"""
    clock = s.get("clock") or {}
    rates = [_num(k.get("rate"), 1) for k in clock.get("keys") or [] if isinstance(k, dict)]
    if pw == "bullet_time":
        if clock.get("freeze_at") is not None or _num(clock.get("rate"), 1) <= 0.05 or any(r <= 0.05 for r in rates):
            return ""
        return "needs a frozen world: clock freeze_at, or rate 0, or keys easing to 0"
    if pw == "time_compression":
        if _num(clock.get("rate"), 1) >= 4 or any(r >= 4 for r in rates):
            return ""
        return "needs the world to race: clock rate >= 4 (10–60 for hours in seconds)"
    if pw == "globe_dive":
        return "" if any(str(o.get("kind")) == "space.earth" for o in s.get("objects") or []) else \
            "needs the Earth in the shot (space.earth) and a whiteout into the next"
    if pw == "then_now":
        tr = s.get("transition") or {}
        return "" if "dissolve" in (tr.get("in"), tr.get("out")) or nxt is not None else \
            "needs its partner shot (the same camera, another time) right after it"
    if pw == "scale":
        big = any(_num(g.get("count"), 0) >= 150 for g in s.get("groups") or [])
        many = max([sum(1 for o in s.get("objects") or [] if o.get("kind") == k)
                    for k in {o.get("kind") for o in s.get("objects") or []}] or [0]) >= 8
        return "" if big or many else "needs the data made physical: a crowd of >= 150 or >= 8 of one object"
    if pw == "one_take":
        cam = s.get("camera") or {}
        occl = _tkind((s.get("transition") or {}).get("out")) == "occlude" or _tkind((s.get("transition") or {}).get("in")) == "occlude"
        occl = occl or (prv is not None and _tkind((prv.get("transition") or {}).get("out")) == "occlude")
        return "" if cam.get("move") in FPV_V3 or occl else "needs an FPV move (cloud_tunnel / freefall_follow / fpv_line / chase...) or an occlude hidden cut"
    if pw == "evidence":
        return "" if any(str(o.get("kind", "")).startswith("archive.") for o in s.get("objects") or []) else \
            "needs the real photos / film inside the 3D world (an archive.* kind)"
    if pw == "void_stage":
        return "" if any(str(o.get("kind", "")) in ("stage.void", "figure.bust", "archive.relief") for o in s.get("objects") or []) \
            else "needs the black void stage (stage.void, figure.bust or archive.relief)"
    return ""                                                   # impossible_pov, cutaway, underwater, wreck: as declared


TIME_CUE = re.compile(r"\b(dawn|sunrise|sun|morning|daybreak|daylight|first light|sunset|dusk|evening|noon|"
                      r"afternoon|next day|days? (earlier|later))\b", re.I)
DAYISH = ("dawn", "dusk", "golden", "morning", "noon", "afternoon", "overcast")
INSERT_MAX_M = 1.4        # an insert frames the prop's readable face from macro distance
INSERT_TO_M = 0.8
HERO_FRAC_NAMED = 0.12    # a name label needs its person >= ~12 % of the frame height


def _shot_words(m: dict, t0: float, t1: float) -> str:
    return " ".join(str(w[0]) for w in m.get("words") or [] if t0 - 0.05 <= float(w[1]) < t1 - 0.05)


def _frames_person(s: dict, cid: str) -> bool:
    """the shot has the person and its camera is on them (target) or, for keys, holds them >= ~12 % of the frame"""
    if cid not in [str(c.get("ref")) for c in s.get("cast") or []]:
        return False
    cam = s.get("camera") or {}
    if str(cam.get("target")) != f"ref:{cid}":
        return False
    if cam.get("move") != "keys":
        return True                                             # a template move frames its target
    met = camera_metrics(s)
    if met.get("hero_frac") is not None and met["hero_frac"] < HERO_FRAC_NAMED:
        return False
    # keys look where they say: the person must project inside the frame at a key (not behind the lens, not off it)
    ks = _keys_sorted(cam, _num(s.get("dur"), 3.0))
    for t, k in ks:
        pos, look, fov = _key_cam(k, s, cam, t)
        tp = target_of(s, f"ref:{cid}", t)
        sp = _project(pos, look, fov, (tp[0], tp[1], tp[2])) if tp else None
        if sp and abs(sp[0]) < 0.9 and abs(sp[1]) < 0.9:
            return True
    return False


def autofix(board: dict, catalog: dict, warn: list) -> list:
    """the mechanical fixes made before any review round (they must not cost a round): the time of day follows the
    story clock, a name label goes to a shot that frames its person (or goes), an insert camera comes in to macro
    distance. -> the notes of what was changed (also appended to warn)"""
    notes = []
    castdefs = {str(c.get("id")): c for c in board.get("cast") or [] if isinstance(c, dict) and c.get("id")}
    kinds = _kinds(catalog or {})
    prev_clock = None
    for m in board.get("moments") or []:
        sc = m.get("scenes") or []
        # 1. time of day: the moment's clock = the majority of its exterior shots; a shot off the clock with no word
        #    naming a change of light is put back on it; a twilight/day moment right after night, with no such word,
        #    stays night
        ext = [s for s in sc if not _interior(s) and not _enclosed_spec(s, catalog)]
        times = [str((s.get("look") or {}).get("time") or "") for s in ext if (s.get("look") or {}).get("time")]
        if times and film_look(board.get("look")):
            # FILM 1 (5 Oct 2026): a film's light is its treatment's colour script (Washington at night cut against the
            # Hornet's storm-dark 8:20 AM deck); forcing the moment's majority clock put the B-25 launch under the moon
            times = []
        if times:
            clock = max(set(times), key=times.count)
            words = " ".join(str(w[0]) for w in m.get("words") or []) or str(m.get("text") or "")
            if clock in DAYISH and prev_clock == "night" and not TIME_CUE.search(words):
                clock = "night"
            t = _num(m.get("t0"), 0)
            for s in sc:
                look = s.setdefault("look", {})
                cur = str(look.get("time") or "")
                sw = _shot_words(m, t, t + _num(s.get("dur"), 0))
                if cur and cur != clock and not _interior(s) and not _enclosed_spec(s, catalog) and not TIME_CUE.search(sw):
                    look["time"] = clock
                    if clock == "night" and look.get("sky") not in (None, "clear"):
                        look["sky"] = "clear"
                    notes.append(f"{s['id']}: time_jump fixed — {cur} -> {clock} (the story clock of moment {m['id']})")
                t += _num(s.get("dur"), 0)
            prev_clock = clock
        # 2. a name label needs its person framed: move it to the moment's shot that frames them, else drop it
        for s in sc:
            keep = []
            for lb in s.get("labels") or []:
                on = str(lb.get("on") or "")
                cid = on[4:] if on.startswith("ref:") else None
                if not cid and not film_look(board.get("look")):
                    # (FILM 1, 5 Oct 2026: a film's typed strips are dates, counts and titles — "THE DOOLITTLE RAID" was
                    # read as Doolittle's name tag and dropped from the ending; a film's name label says `on` itself)
                    txt = f"{lb.get('text', '')} {lb.get('sub', '')}".lower()
                    for i, c in castdefs.items():
                        last = str(c.get("name") or "").split()[-1:] or [""]
                        if last[0] and last[0].lower() in txt:
                            cid = i
                            break
                if not cid or _frames_person(s, cid):
                    keep.append(lb)
                    continue
                home = next((x for x in sc if x is not s and _frames_person(x, cid)), None)
                if home is not None and not home.get("labels"):
                    ln = max(1.2, _num(lb.get("t_out"), 2.0) - _num(lb.get("t_in"), 0.3))
                    lb["t_in"] = 0.3
                    lb["t_out"] = round(min(_num(home.get("dur"), 2.0) - 0.2, 0.3 + ln), 2)
                    home["labels"] = [lb]
                    notes.append(f"{s['id']}: label_no_person fixed — '{lb.get('text')}' moved to {home['id']}, which "
                                 f"frames {cid}")
                else:
                    notes.append(f"{s['id']}: label_no_person — '{lb.get('text')}' dropped: no shot frames {cid} "
                                 f"(put a close shot on him first)")
            s["labels"] = keep
        # 3. inserts: the camera comes in to macro distance on the prop's readable face
        for s in sc:
            cam = s.get("camera") or {}
            tg = str(cam.get("target") or "")
            mo = re.match(r"objects:(\d+)$", tg)
            obj = (s.get("objects") or [None] * 99)[int(mo.group(1))] if mo and int(mo.group(1)) < len(s.get("objects") or []) else None
            is_detail = bool(obj) and str(obj.get("kind", "")).startswith("detail.")
            if cam.get("move") != "keys" or not (scale_of(s) == "insert" or is_detail):
                continue
            moved = False
            for k in cam.get("keys") or []:
                if not isinstance(k, dict) or not isinstance(k.get("at"), (list, tuple)):
                    continue
                if isinstance(k.get("look_at"), (list, tuple)):
                    lx, lz = _xz(k["look_at"])
                    ly = _num(k.get("look_h"), 1.0)
                elif obj is not None:
                    lx, lz = _xz(obj.get("at") or [0, 0])
                    ly = _num(k.get("look_h"), 0.5)
                else:
                    continue
                cx, cz = _xz(k["at"])
                cy = _num(k.get("alt"), 1.0)
                d = math.sqrt((cx - lx) ** 2 + (cy - ly) ** 2 + (cz - lz) ** 2)
                if d > INSERT_MAX_M:
                    f = INSERT_TO_M / d
                    k["at"] = [round(lx + (cx - lx) * f, 3), round(lz + (cz - lz) * f, 3)]
                    k["alt"] = round(max(0.2, ly + (cy - ly) * f), 3)
                    moved = True
            if moved:
                notes.append(f"{s['id']}: insert camera brought in to ~{INSERT_TO_M} m of the prop's face")
    warn.extend(notes)
    return notes


def _enclosed_spec(s: dict, catalog: dict = None) -> bool:
    """a closed underground / enclosed set (a tunnel, a crawlspace, a cave, a bunker): like an interior, its darkness is
    not the story clock"""
    for it in (s.get("structures") or []) + (s.get("objects") or []):
        if isinstance(it, dict) and it.get("kind"):
            if _hits(_kind_identity(catalog or {}, str(it["kind"]))[0], ("tunnel", "underground", "crawlspace", "crawl space",
                                                                       "cellar", "bunker", "cave interior", "sewer")):
                return True
    return False


def _interior(s: dict) -> bool:
    return any(str(it.get("kind", "")).startswith("interior.") for it in s.get("structures") or []) or _closed_v3(s)


def board_checks(board: dict, moments_meta: list = None, catalog: dict = None) -> dict:
    """the whole storyboard against the v2 grammar -> {"scenes": {id: [violations]}, "moments": {id: [...]},
    "board": [...], "metrics": {id: {...}}, "stats": {...}}"""
    res = {"scenes": {}, "moments": {}, "board": [], "metrics": {}, "stats": {}}
    seq = []
    for m in board.get("moments") or []:
        length = _num(m.get("t1"), 0) - _num(m.get("t0"), 0)
        sc = m.get("scenes") or []
        mv = []
        # v3: a piece of a moment split around real-footage slots counts its own length; a single held desk / void
        # piece up to 6.5 s is one shot by design (the slots were the moment's other cuts)
        need_n = 1 if (m.get("split_from") is not None and length <= 6.5) else shots_needed(length)
        if length > 0 and len(sc) < need_n:
            mv.append(f"too_few_shots: {len(sc)} shot(s) for {length:.1f} s — needs >= {need_n} "
                      f"(restructure the moment: return it under \"moments\")")
        t = _num(m.get("t0"), 0)
        feats = engine_features(catalog)
        money = {str(x.get("scene")) for x in board.get("money_shots") or [] if isinstance(x, dict)}
        for s in sc:
            met, v = scene_checks(s, feats, money)
            met["t0"] = round(t, 2)
            res["metrics"][s["id"]] = met
            res["scenes"][s["id"]] = v
            seq.append((m, s, t))
            t += _num(s.get("dur"), 0)
        if mv:
            res["moments"][m["id"]] = mv
    # neighbours: the same move / kind of keys motion / scale twice in a row (inside a moment, and across moments that
    # touch)
    for (ma, a, ta), (mb, b, tb) in zip(seq, seq[1:]):
        if abs(tb - (ta + _num(a.get("dur"), 0))) > 0.5:
            continue
        ka, kb = res["metrics"][a["id"]].get("kind"), res["metrics"][b["id"]].get("kind")
        if ka and ka == kb:
            res["scenes"][b["id"]].append(f"repeat_move: the same move as the shot before ({kb}) — change it")
        sa, sb = scale_of(a), scale_of(b)
        if sa and sa == sb:
            res["scenes"][b["id"]].append(f"repeat_scale: {sb} after {sa} — climb or descend the scale ladder")
    # the cold open: the first 3D moment of the video
    if seq and _num(seq[0][2], 99) < 1.0:
        first = seq[0][1]
        if _num(first.get("dur"), 0) > FIRST_MAX + 0.05:
            res["scenes"][first["id"]].append(f"first_shot_long: the first shot of the video is {first['dur']:.1f} s "
                                              f"(<= {FIRST_MAX:.0f} s, the hero big within 1 s)")
        t_open = seq[0][2]
        n_open = sum(1 for _, s, t in seq if t < t_open + COLD_OPEN_S - 0.05)
        if n_open < COLD_OPEN_MIN:
            res["board"].append(f"cold_open_slow: {n_open} shot(s) start in the first {COLD_OPEN_S:.0f} s (>= "
                                f"{COLD_OPEN_MIN})")
    # the ending is the payoff: bright, readable, composed
    if seq:
        last = seq[-1][1]
        lk = last.get("look") or {}
        if str(lk.get("time")) in ("night", "dusk") and not _interior(last):
            res["scenes"][last["id"]].append("ending_dark: the final image is the payoff — bright, readable, composed "
                                             "(e.g. a lifeboat silhouetted against the dawn glow, the rescue ship "
                                             "arriving); not a dark frame")
        elif str(lk.get("time")) in ("dawn", "golden") and _num(lk.get("exposure"), 1.0) < 1.1:
            res["scenes"][last["id"]].append("ending_dark: a dawn ending needs exposure >= 1.1 and the glow in frame (the "
                                             "camera facing the sunrise, the boats silhouetted against it)")
    # Robin: drone shots and FPV. The cold open's first or second shot is an FPV move on the hero; every ~10 s of
    # exterior shots has a drone move
    if seq and _num(seq[0][2], 99) < 1.0:
        firsts = [x[1] for x in seq[:2] if not _interior(x[1])]
        if firsts and not any((x.get("camera") or {}).get("move") in FPV for x in firsts):
            res["scenes"][firsts[0]["id"]].append("cold_open_no_fpv: the cold open's first or second shot must be an "
                                                  "FPV move on the hero (fpv_dive / fpv_flythrough / tracking_low)")
    run_s, run_ids = 0.0, []
    for _, s, _t in seq:
        if _interior(s):
            run_s, run_ids = 0.0, []
            continue
        if (s.get("camera") or {}).get("move") in DRONE:
            run_s, run_ids = 0.0, []
            continue
        run_s += _num(s.get("dur"), 0)
        run_ids.append(s["id"])
        if run_s > DRONE_EVERY_S + 0.05:
            res["scenes"][s["id"]].append(f"no_drone: {run_s:.0f} s of exterior shots ({', '.join(run_ids)}) without a "
                                          f"drone move — make one of them fpv_*/tracking_low/reveal_rise/orbit/crane_down")
            run_s, run_ids = 0.0, []
    # the story: a named object the kit can show gets its insert; a named person is on screen or seen through
    kinds = set(_kinds(catalog or {}))
    castdefs = [c for c in board.get("cast") or [] if isinstance(c, dict)]
    for m in board.get("moments") or []:
        sc = m.get("scenes") or []
        ws = m.get("words") or []
        text = " ".join(str(w[0]) for w in ws) if ws else str(m.get("text") or "")
        if not text or not sc:
            continue
        shown = {str(o.get("kind")) for s in sc for o in (s.get("objects") or []) + (s.get("structures") or [])}
        if any(k.startswith("detail.") for k in kinds):
            for pat, cands in DETAIL_WORDS:
                have = [k for k in cands if k in kinds]
                hit = re.search(pat, text, re.I)
                if not have or not hit:
                    continue
                if not (set(have) & shown):
                    res["moments"].setdefault(m["id"], []).append(
                        f"detail_missing: the words name \"{hit.group(0)}\" and no insert shows it — cut to a "
                        f"{have[0]} insert (1.5–2.5 s, macro, shallow focus) at that word")
                    break                                       # one insert asked per moment ("sometimes")
        # people named in the words: CastDef names, and First-Last capitalised pairs
        named = []
        for c in castdefs:
            last = str(c.get("name") or c.get("id") or "").split()[-1:] or [""]
            if last[0] and re.search(rf"\b{re.escape(last[0])}\b", text):
                named.append((last[0], c.get("id")))
        placey = " ".join(f"{x.get('text', '')} {x.get('words', '')}" for x in m.get("musts") or []
                          if isinstance(x, dict) and x.get("type") not in ("posture", "light")).lower()
        for a, b in re.findall(r"\b([A-Z][a-z]+) ([A-Z][a-z]+)\b", text):
            if a.lower() in NOT_PEOPLE or b.lower() in NOT_PEOPLE or a.lower() in ("operation", "viet", "battle", "fort", "mount", "lake", "cape", "port") \
                    or b.lower() in ("war", "cong", "crater", "river", "sea", "ocean", "bay", "island", "street", "square"):
                continue
            if f"{a} {b}".lower() in placey:
                continue                                        # a place, a thing or an operation the musts name
            if not any(b == n for n, _ in named):
                named.append((b, None))
        for last, cid in named:
            low = last.lower()
            seen = False
            for s in sc:
                refs = [str(x.get("ref")) for x in s.get("cast") or []]
                if cid and cid in refs:
                    seen = True
                if any(low in str(d.get("name", "")).lower() and str(d.get("id")) in refs for d in castdefs):
                    seen = True
                if low in str(s.get("pov") or "").lower() or (cid and str(s.get("pov")) == str(cid)):
                    seen = True
                if low in str(s.get("beat") or "").lower():
                    seen = True
                if any(low in json.dumps(o, ensure_ascii=False).lower() for o in s.get("objects") or []
                       if isinstance(o, dict) and str(o.get("kind", "")).startswith(("archive.", "figure.bust"))):
                    seen = True                             # v3: his real photo / typed name on the desk, his bust
            if not seen:
                res["moments"].setdefault(m["id"], []).append(
                    f"no_pov: the words name {last} and no shot shows him or his view — put him on screen (cast; on a "
                    f"ship at its deck point) or give a shot his \"pov\"")
    # 3D superpowers: one every ~15 s and one in the cold open, each backed by its syntax
    since, first_power = 0.0, None
    for i, (m, s, t) in enumerate(seq):
        pw = str(s.get("power") or "").split()[0].strip(",.;:").lower() if s.get("power") else ""
        if pw:
            why = power_backed(s, pw, seq[i + 1][1] if i + 1 < len(seq) else None, seq[i - 1][1] if i else None)
            if why:
                res["scenes"][s["id"]].append(f"power_unbacked: \"{pw}\" {why}")
            else:
                since = 0.0
                if first_power is None:
                    first_power = t
                continue
        since += _num(s.get("dur"), 0)
        if since > POWER_EVERY_S + 0.05:
            res["scenes"][s["id"]].append(f"no_superpower: {since:.0f} s without a 3D superpower (bullet time, time "
                                          f"compression, scale, an impossible POV, a globe dive, then/now...)")
            since = 0.0
    if seq and _num(seq[0][2], 99) < 1.0 and (first_power is None or first_power > seq[0][2] + COLD_OPEN_S):
        res["board"].append("cold_open_no_power: the cold open has no 3D superpower in its first 10 s")
    # holds and labels per minute of 3D
    total = sum(_num(s.get("dur"), 0) for _, s, _ in seq)
    holds = [s for _, s, _ in seq if _num(s.get("dur"), 0) > HOLD_SHOT + 0.05]
    allowed = max(1, int(round(total / 60.0)))
    if len(holds) > allowed:
        res["board"].append(f"too_many_holds: {len(holds)} shots over {HOLD_SHOT:.0f} s "
                            f"({', '.join(s['id'] for s in holds)}) — {allowed} allowed for {total:.0f} s; cut them")
    n_labels = sum(len(s.get("labels") or []) for _, s, _ in seq)
    if n_labels > max(1, int(total / LABEL_EVERY_S) + 1):
        res["board"].append(f"too_much_text: {n_labels} labels in {total:.0f} s (<= one per ~{LABEL_EVERY_S:.0f} s)")
    ids = {s["id"] for _, s, _ in seq}
    ms = board.get("money_shots") or []
    if not ms:
        res["board"].append("no_money_shots: list the 3-6 images the audience expects and the scene of each")
    for x in ms:
        if isinstance(x, dict) and x.get("scene") and x["scene"] not in ids and "closest" not in str(x.get("kit", "")):
            res["board"].append(f"money_shot_missing: '{str(x.get('image', ''))[:60]}' names scene {x['scene']}, "
                                f"which does not exist")
    if v3_engine(catalog or {}):                                # v3: the fern grammar (soft: the review fixes them)
        try:
            v3_board_checks(board, seq, res, catalog)
        except Exception as e:                                  # noqa: BLE001 - a check bug never stops a video
            res["board"].append(f"v3_checks_failed: {type(e).__name__}: {str(e)[:120]}")
    if board.get("look") in FILM_LOOKS:                      # FILM (4 Oct): the filmmaker's hard pacing (NOCTURNE boards)
        try:
            film_board_checks(board, seq, res, catalog)
        except Exception as e:                              # noqa: BLE001 - a check bug never stops a video
            res["board"].append(f"film_checks_failed: {type(e).__name__}: {str(e)[:120]}")
    # the must-shows (29 Sep): every concrete thing the words name is on screen in its sentence — hard fails
    try:
        mc = must_checks(board, catalog)
    except Exception as e:                                      # noqa: BLE001 - a check bug never stops a video
        mc = {"musts": {}, "scenes": {}, "moments": {}, "shots": set(), "restructure": set()}
        res["board"].append(f"must_checks_failed: {type(e).__name__}: {str(e)[:120]}")
    for sid, v in mc["scenes"].items():
        res["scenes"].setdefault(sid, []).extend(v)
    for mid, v in mc["moments"].items():
        res["moments"].setdefault(mid, []).extend(v)
    res["musts"] = mc["musts"]
    res["restructure"] = sorted(mc["restructure"], key=str)
    try:                                                        # D2: readable, real heroes (cheap_hero, no_subject)
        for sid, v in hero_checks(board, catalog).items():
            res["scenes"].setdefault(sid, []).extend(v)
    except Exception as e:                                      # noqa: BLE001 - a check bug never stops a video
        res["board"].append(f"hero_checks_failed: {type(e).__name__}: {str(e)[:120]}")
    durs = [_num(s.get("dur"), 0) for _, s, _ in seq]
    kinds = {}
    for _, s, _ in seq:
        k = res["metrics"][s["id"]].get("kind", "?")
        kinds[k] = kinds.get(k, 0) + 1
    res["stats"] = {"shots": len(seq), "seconds": round(total, 2),
                    "avg": round(total / max(1, len(seq)), 2), "max": round(max(durs or [0]), 2),
                    "min": round(min(durs or [0]), 2), "moves": dict(sorted(kinds.items(), key=lambda x: -x[1])),
                    "violations": sum(len(v) for v in res["scenes"].values()) + sum(len(v) for v in res["moments"].values())
                    + len(res["board"]),
                    "musts": len(res["musts"]), "musts_failing": sum(1 for v in res["musts"].values() if v.get("ok") is False),
                    "musts_by_eye": sum(1 for v in res["musts"].values() if v.get("ok") is None)}
    if "film" in res:
        res["stats"]["film"] = res["film"]
    return res


MOVING_ACTS = ("walk", "run", "sprint", "march", "charge", "cheer", "wave", "point", "speak", "aim", "aim_pistol",
               "aim_pistol_2h", "throw", "crawl", "belly_crawl", "climb_down", "dig", "operate", "hatch_jump", "freefall",
               "tumble", "hang", "salute", "look_up", "kneel_aim", "struck_fall", "enter", "ski", "ride")


def moving_layers(s: dict) -> list:
    """v3: what moves in a shot besides the camera (fern: >= 2 moving layers — the subject + atmosphere, particles,
    light or a second motion), measured from the spec"""
    got = []
    add = lambda x: got.append(x) if x not in got else None
    for c in s.get("cast") or []:
        acts = [c.get("action")] + [a.get("action") for a in c.get("actions") or [] if isinstance(a, dict)]
        if c.get("path") or len([a for a in acts if a]) > 1 or any(a in MOVING_ACTS for a in acts if a):
            add("people")
    for g in s.get("groups") or []:
        if str(g.get("action")) in ("walk", "run", "march", "charge", "cheer", "aim") or g.get("path"):
            add("crowd")
    for it in (s.get("objects") or []) + (s.get("structures") or []):
        if not isinstance(it, dict):
            continue
        k = str(it.get("kind", ""))
        if k.startswith(("para.", "fx.", "creature.")) or (_num(it.get("speed"), 0) > 0 or it.get("path")
                                                           or str(it.get("action")) in ("fly", "drive", "sail", "sink", "drift", "circle")):
            add(k.split(".")[0] if not k.startswith("para.") else "paratroopers")
        if k == "aircraft.halifax" and (it.get("keys") or it.get("exhaust") or it.get("static_lines") or it.get("jump_light")):
            add("the bomber's own life (props, exhaust, lines, jump light)")
        if k == "sky.cloud_layer" and (it.get("wind") or it.get("streaks") or it.get("fog_in") or it.get("tunnel")):
            add("clouds streaming")
        if k == "fog.volume" and (it.get("drift") or it.get("keys") or it.get("fade")):
            add("drifting smoke")
        if k == "stage.void" and (it.get("rise") or any(isinstance(gw, dict) and (gw.get("keys") or gw.get("fade"))
                                                          for gw in (it.get("glow") if isinstance(it.get("glow"), list) else [it.get("glow")]))):
            add("the void's glow / figures rising")
        if k == "light.spot" and (it.get("sweep") or it.get("keys") or it.get("flicker") or it.get("fade")
                                  or (_num(it.get("dust"), 0) > 0 and _num(it.get("beam"), 0) > 0)):
            add("light (a sweep, a flicker, dust in the beam)")
        if k == "light.practical" and (it.get("flicker") or it.get("t_switch") is not None or it.get("practical") == "jump"):
            add("a practical flickering / switching")
        if k == "light.rig" and it.get("fade"):
            add("rims fading up")
        if k == "archive.desk":
            if _num(it.get("dust"), 0) > 0:
                add("dust in the lamp light")
            if _num(it.get("clutter"), 0) >= 0.5:
                add("the ashtray's smoke")
            if any(isinstance(x, dict) and x.get("enter_t") is not None for x in it.get("items") or []):
                add("a print sliding in")
            if any(isinstance(x, dict) and x.get("label2_t") is not None for x in it.get("items") or []):
                add("the epithet decoding")
        if k in ("archive.projector", "archive.screen", "archive.tv", "archive.filmstrip"):
            add("the real film playing")
        if k == "archive.wall" and it.get("strings"):
            add("red strings drawing")
        if k == "archive.relief" and (it.get("slit_t") or it.get("slit_sweep")):
            add("the slit sliding across the face")
        if k == "archive.relief" and _num(it.get("haze"), 0.6) > 0:
            add("dust glowing in the slit")
        if k == "figure.bust":
            if it.get("flank"):
                add("the heroes rising behind him")
            if _num(it.get("dust"), 0) > 0:
                add("dust in the slit")
        if k.startswith("town.") and (_num(it.get("smoke"), 0) > 0 or it.get("trams")):
            add("chimney smoke / trams")
        if k.startswith("vehicle.") and str(it.get("action")) == "drive":
            add("a vehicle driving")
    w = s.get("weather") or {}
    if any(_num(w.get(k), 0) > 0 for k in ("rain", "snow", "dust", "ash", "embers")):
        add("weather (snow / rain / dust)")
    if str((s.get("world") or {}).get("biome", "")) in SEA_BIOMES and _num(w.get("wind"), 0.35) > 0:
        add("the sea")
    if any(isinstance(lb, dict) and lb.get("style") == "strip" for lb in s.get("labels") or []):
        pass                                                    # text is not a moving layer
    return got


def v3_board_checks(board: dict, seq: list, res: dict, catalog: dict) -> None:
    """the fern grammar in numbers (v3 engines only): a dated / stamped cold open, >= 2 moving layers per shot, a
    negative flash at most every ~20 s, one wow move (whip / crash zoom) per ~20 s, never a mannequin face < 1 m"""
    if not seq:
        return
    total = sum(_num(s.get("dur"), 0) for _, s, _ in seq)
    if _num(seq[0][2], 99) < 1.0 and has_feature(catalog, "label.strip"):
        open_shots = [s for _, s, t in seq if t < seq[0][2] + 4.0]
        if not any(lb.get("style") in ("strip", "almanac", "almanac_sans") for x in open_shots for lb in x.get("labels") or []
                   if isinstance(lb, dict)):
            res["scenes"][seq[0][1]["id"]].append(
                "cold_open_unstamped: fern's cold open drops us into ONE dated moment — a strip label with the date "
                "(and time or place) types in at ~0.5 s of the first shot and stays 3-5 s (fact-checked)")
    negs = [s["id"] for _, s, _ in seq if "negative" in (_tkind((s.get("transition") or {}).get("in")),
                                                         _tkind((s.get("transition") or {}).get("out")))]
    if len(negs) > max(1, int(round(total / NEG_EVERY_S))):
        res["board"].append(f"too_many_negatives: {len(negs)} negative flashes in {total:.0f} s ({', '.join(negs)}) — "
                            f"fern keeps them for the hard pivots (a name, a death, the turn to the target): <= one "
                            f"per ~{NEG_EVERY_S:.0f} s")
    wows = [s["id"] for _, s, _ in seq for key in ("whip", "zoom") for _x in ((s.get("camera") or {}).get(key) or [])]
    if len(wows) > max(1, int(round(total / WOW_EVERY_S))):
        res["board"].append(f"too_many_wows: {len(wows)} whips / crash zooms in {total:.0f} s ({', '.join(wows)}) — "
                            f"at most one wow move per 20-30 s; emotional lines get a held slow shot")
    for _, s, _t in seq:
        mv = str((s.get("camera") or {}).get("move") or "")
        if mv in FPV_V3 and _num(s.get("dur"), 3.0) < 2.4:
            res["scenes"][s["id"]].append(f"fpv_short: a {mv} of {_num(s.get('dur'), 0):.1f} s — an FPV line needs 2.5-5 s "
                                          f"to read (shorter: a hard cut on a held image instead)")
        lay = moving_layers(s)
        if len(lay) < 2:
            res["scenes"][s["id"]].append(
                f"one_layer: only {lay[0] if lay else 'the camera'} moves — every shot has >= 2 moving layers (the "
                f"subject + snow / drifting smoke (fog.volume drift) / dust in a beam / clouds streaming / a print "
                f"sliding in / a second craft); never a postcard")
        cam = s.get("camera") or {}
        # a cloud deck looked UP at from below is flat bright lumps when it is thick (tested: top <= base + 400 reads)
        for o in s.get("objects") or []:
            if isinstance(o, dict) and str(o.get("kind")) == "sky.cloud_layer" and cam.get("move") != "cloud_tunnel":
                base, top = _num(o.get("base"), 900), _num(o.get("top"), 1500)
                below = cam.get("move") == "freefall_follow" or any(
                    _key_cam(k, s, cam, t)[0][1] < base - 20 for t, k in _keys_sorted(cam, _num(s.get("dur"), 3.0))
                    if isinstance(k.get("pos"), (list, tuple)))
                if below and top - base > 600:
                    res["scenes"][s["id"]].append(
                        f"thick_deck_from_below: the camera looks up at a {top - base:.0f} m thick cloud deck — from below "
                        f"it renders as flat bright lumps; make it thin (top <= base + 400, base 150-200 m above the "
                        f"subject) or drop it for a space.starfield night sky (COOKBOOK 12 A)")
        # a keys camera whose target is outside the frame at its first AND last key (v3 items have their real height)
        if cam.get("move") == "keys" and isinstance(cam.get("target"), str) and not _closed_v3(s):
            ks = _keys_sorted(cam, _num(s.get("dur"), 3.0))
            outs = []
            for t, k in (ks[:1] + ks[-1:]) if len(ks) >= 2 else []:
                tp = target_of(s, cam["target"], t)
                it = (tp[3] or {}) if tp else {}
                ph = [str(x) for x in it.get("phases") or []]
                if not tp or not (tp[3] is None or _v3_item(tp[3])) or it.get("road") \
                        or (tp[3] is not None and not (it.get("at") or it.get("path"))) \
                        or (str(it.get("kind", "")).startswith("para.") and ph[:1] != ["descent"]):
                    outs = []                               # a road vehicle / a falling stick: no reliable position
                    break
                ty = tp[1] - (_num(it.get("descent"), 5.5) * t if ph[:1] == ["descent"] else 0.0)
                pos, look, fov = _key_cam(k, s, cam, t)
                sp = _project(pos, look, fov, (tp[0], ty, tp[2]))
                outs.append(sp is None or abs(sp[0]) > 1.05 or abs(sp[1]) > 1.05)
            if outs and all(outs):
                res["scenes"][s["id"]].append(
                    f"target_offscreen: camera.target {cam['target']} is outside the frame at the first and the last key "
                    f"— frame the thing the words name (aim the keys' look at it, or move the camera behind / above it)")
        if cam.get("move") == "keys":
            for t, k in _keys_sorted(cam, _num(s.get("dur"), 3.0)):
                pos = _key_cam(k, s, cam, t)[0]
                close = None
                for o in s.get("objects") or []:
                    if isinstance(o, dict) and str(o.get("kind")) == "figure.bust":
                        bx, bz = _xz(o.get("at") or [0, 0])
                        d = _norm(_sub(pos, (bx, 1.55, bz)))
                        if d < 1.2:
                            close = f"{d:.2f} m from the bust's face (>= 1.2; frame a bust from 2.4-2.8 m, fov 24-28)"
                for c in s.get("cast") or []:
                    if isinstance(c, dict) and not isinstance(c.get("on"), str):
                        fx, fz = item_pos(c, t)
                        d = math.hypot(pos[0] - fx, pos[2] - fz)
                        if d < FACE_MIN_M and pos[1] < 2.2:
                            close = f"{d:.2f} m from {c.get('ref')} (a lit mannequin face < 1 m)"
                if close:
                    res["scenes"][s["id"]].append(f"face_close: a camera key at t {t:.1f} s is {close}")
                    break


# ── FILM: the NOCTURNE filmmaker director (4 Oct 2026) ──────────────────────────────────────────────────────────────────
# Robin on the hand-made Anthropoid sample: "be mega creative in this style, like this sample, don't limit yourself —
# you are simply an extremely good filmmaker". The first NOCTURNE production run (Pearl Harbor e2e, f3d_v3/prod/judge3e)
# came out static: six props on the same black stage, four desks in a row (one held 15 s with blank papers), maps held
# 5 s — every shot 2-4 s long, but the SETS never changed and nothing counted them. For a FILM look (FILM_LOOKS) the
# director now gets: a creative TREATMENT first (one small call: concept, motifs, set pieces, a beat plan, colour script,
# archival / dossier / void windows, wows — treatment.md), THE FILMMAKER'S RULES at the top of its prompt
# (film_rules.md), THE FILM COOKBOOK (film_cookbook.md: 41 devices) in its cookbook, deterministic repairs in validate()
# and the hard pacing in board_checks() (the review must fix every breach). Every other look: nothing here runs and every
# prompt, check and board is byte-identical to before (verified with f3d_v3/wp7/tools/identity.py).
FILM_LOOKS = ("nocturne",)
TREATMENT_TOKENS = 20000
FILM_AVG = (2.0, 3.5)          # the average shot of every moment piece and of the film
FILM_SHOT_MAX = 5.0            # no shot longer, except a judgement hold in the void
FILM_DESK_MAX = 3.5            # a desk / dossier shot
FILM_DESK_WINDOW = 20.0        # ... at most FILM_DESK_PER_WINDOW desk shots in any window of this many seconds
FILM_DESK_PER_WINDOW = 2
FILM_MAP_MAX = 3.0             # a map in 3D (a desk / wall map, a route on the land)
FILM_VOID_MAX = 6.0            # the void: menace / judgement only
FILM_VOID_EVERY_S = 15.0       # ... at most one void per ~15 s (the typed title card excepted)
FILM_SAME_SET = 2              # never more than 2 consecutive shots in the same set
FILM_FPV_EVERY_S = 10.0        # >= 1 FPV / drone move per ~10 s of 3D (flagged past 12 s)
FILM_WOW_EVERY_S = 30.0        # one wow per 20-30 s (flagged past 30 s of 3D without one)
FILM_LIGHTCUT_EVERY_S = 15.0   # FILM 2: a white light cut (whiteout / flash) at most once per ~15-20 s
FILM_FLOWN = ("fpv_flythrough", "fpv_dive", "tracking_low", "reveal_rise", "orbit", "crane_down", "flyover_high",
              "follow", "through", "pull_back") + FPV_V3
FILM_FLOWN_KEYS_M = 12.0       # a `keys` line that travels this far (or flies with profile fpv) counts as flown
FILM_HELPERS = ("fog.", "light.", "sky.", "label.", "marker.", "creature.", "water.", "debris.", "flora.", "feature.",
                "detail.", "prop.", "fx.", "map.")
FILM_PAPERS = ("doc", "folder", "telegram")
FILM_GERMAN = ("akte", "geheim", "abschrift", "geheime reichssache", "telegramm", "protektorat")
FILM_NOT_KINDS = ("label.verdict_board", "label.blast_clock", "label.log_scale", "label.readout", "map.blast_ring",
                  "scale.tnt", "figure.witness", "label.almanac", "label.almanac_sans")   # other series' devices: not this look
FILM_KIND_NOTE = {"detail.phone": "a modern smartphone filming", "fx.fireball": "a meteor entering the air, not a blast",
                  "fx.explosion": "any blast by yield", "detail.wireless": "a Marconi Morse key desk",
                  "detail.telegraph": "a ship's engine telegraph", "prop.tv": "a modern flat TV",
                  "fx.flare": "distress rockets", "fx.distress_rocket": "distress rockets", "fx.nuke": "a nuclear blast",
                  "landmark.harbour_1917": "Halifax 1917 only", "landmark.beirut_port": "Beirut 2020 only",
                  "interior.hangar12": "Beirut 2020 only", "town.hiroshima_1945": "Hiroshima only",
                  "prop.build": "any small object from a recipe; presets", "ship.liner_1912": "the Titanic-class liner",
                  "interior.small_room": "a bathroom / closet / hallway", "detail.lifebuoy": "a tabletop insert, not afloat",
                  "fog.volume": "local smoke: small or pale (a big dark box is a black block)",
                  "interior.palace_hall": "a palace hall with columns", "detail.papers": "a tabletop insert",
                  "ship.carrier": "USS Hornet CV-8 1942 with its B-25 deck load, the launch", "aircraft.b25": "the Doolittle B-25B Mitchell",
                  "aircraft.bomber_ww2": "a B-17-like four-engine bomber",
                  "aircraft.u2": "the CIA U-2C spy plane of 1960, the SA-2 shoot-down (hit)",
                  "landmark.glienicke": "the Glienicke Bridge of the 1962 spy exchange, its white line",
                  "archive.tv": "a period console TV playing a FILMS newsreel", "archive.projector": "a screening: beam + newsreel",
                  "archive.screen": "a screen glowing with a FILMS newsreel"}
# FILM 1 (5 Oct): a machine the catalog has, built from prop.build boxes instead (the Doolittle round-1 toys): the words
# in a prop.build name -> the kind to use (only when the catalog has it)
FILM_MACHINES = ((r"\b(aircraft )?carrier|flight deck|uss hornet|cv-8", "ship.carrier"), (r"\bb-?25|mitchell", "aircraft.b25"),
                 (r"\bu-?2\b|spy ?plane|lockheed", "aircraft.u2"), (r"glienicke|bridge truss|truss bridge", "landmark.glienicke"),
                 (r"halifax", "aircraft.halifax"), (r"battleship|warship|cruiser|destroyer", "ship.warship"),
                 (r"\bbomber\b", "aircraft.bomber_ww2"), (r"fighter|\bzero\b|mustang", "aircraft.fighter_ww2"),
                 (r"\btank\b|sherman", "vehicle.tank_ww2"), (r"\btruck\b", "vehicle.truck_ww2"), (r"\bjeep\b", "vehicle.jeep"))
_DEV_RE = re.compile(r"^- (D\d+) ([^\[\n—]+?)\s*(?:\[|—)", re.M)


def film_look(look) -> bool:
    """the look preset is one the filmmaker director serves (NOCTURNE)"""
    return look_id(look) in FILM_LOOKS


def _film_kinds(s: dict) -> list:
    return [str(o.get("kind", "")) for o in (s.get("objects") or []) + (s.get("structures") or []) if isinstance(o, dict)]


def film_set(s: dict) -> str:
    """the SET of a shot (R5 counts runs of it): the closed archive set or the void by name, an interior by its kind,
    inside a craft, else the world (biome) + the family of its hero (aircraft / ship / vehicle / town...)"""
    if is_footage(s):
        return "footage"
    ks = _film_kinds(s)
    for k, name in (("archive.desk", "desk"), ("archive.wall", "wall"), ("archive.projector", "screen"),
                    ("archive.screen", "screen"), ("archive.tv", "screen"), ("archive.relief", "void"),
                    ("figure.bust", "void"), ("stage.void", "void"), ("archive.float", "float"),
                    ("archive.filmstrip", "filmstrip"), ("archive.frame", "frame")):
        if k in ks:
            return name
    for k in ks:
        if k.startswith("interior."):
            return k
    for o in s.get("objects") or []:
        if isinstance(o, dict) and o.get("interior"):
            return f"{o.get('kind')}:inside"
    biome = str((s.get("world") or {}).get("biome") or "world")
    hero = next((k for k in ks if not k.startswith(FILM_HELPERS)), "")
    if not hero:
        hero = "people" if s.get("cast") or s.get("groups") else next((k for k in ks), "land")
    fam = hero.split(".")[0] if hero.startswith(("aircraft.", "ship.", "vehicle.", "para.", "figure.", "town.")) else hero
    return f"{biome}:{fam}"


def film_is_desk(s: dict) -> bool:
    return "archive.desk" in _film_kinds(s)


def film_is_void(s: dict) -> bool:
    return film_set(s) == "void"


def film_is_title(s: dict) -> bool:
    """the typed title card (D37): the void with a big / centred strip, no figure, bust or portrait to look at"""
    ks = _film_kinds(s)
    if "stage.void" not in ks or s.get("cast") or any(k in ks for k in ("figure.bust", "archive.relief", "archive.float")):
        return False
    return any(isinstance(lb, dict) and lb.get("style") == "strip" and (
        _num(lb.get("size"), 0) >= 0.04 or 0.35 <= _num((lb.get("screen") or [0, 0.83])[1] if isinstance(lb.get("screen"), list)
                                                        and len(lb.get("screen")) > 1 else 0.83, 0.83) <= 0.65)
        for lb in s.get("labels") or [])


def film_is_map(s: dict) -> bool:
    """a map in 3D: a route / pin on the land, the blast-ring map, a map wall, a chart insert, or a desk shot whose hero
    (camera target or focus) is a map item"""
    ks = _film_kinds(s)
    if any(k.startswith("marker.") or k == "map.blast_ring" for k in ks):
        return True
    for o in (s.get("objects") or []) + (s.get("structures") or []):
        if not isinstance(o, dict):
            continue
        k = str(o.get("kind", ""))
        if k == "archive.wall" and str(o.get("board")) == "map":
            return True
        if k == "detail.papers" and str(o.get("content")) in ("chart", "map"):
            return True
        if k == "archive.desk":
            cam = s.get("camera") or {}
            refs = [str(cam.get("target") or "")] + [str(f.get("target") or "") for f in cam.get("focus") or [] if isinstance(f, dict)]
            for i, it in enumerate(o.get("items") or []):
                if isinstance(it, dict) and str(it.get("kind")) == "map" and any(r.endswith(f"item_{i}") for r in refs):
                    return True
    return False


def film_is_flown(s: dict, met: dict = None) -> bool:
    """an FPV / drone move (R6): a flown move, any move with profile fpv, or a keys line that really travels"""
    cam = s.get("camera") or {}
    if str(cam.get("move")) in FILM_FLOWN or str(cam.get("profile")) == "fpv":
        return True
    if str(cam.get("move")) == "keys":
        if met is None:
            try:
                met = camera_metrics(s)
            except Exception:                                   # noqa: BLE001
                met = {}
        return _num((met or {}).get("travel"), 0) >= FILM_FLOWN_KEYS_M
    return False


def film_is_wow(s: dict) -> bool:
    cam = s.get("camera") or {}
    clk = s.get("clock") if isinstance(s.get("clock"), dict) else {}
    tr = s.get("transition") or {}
    return bool(cam.get("whip") or cam.get("zoom") or cam.get("dolly_zoom") or str(cam.get("move")) == "proximity_pass"
                or clk.get("freeze_at") is not None or clk.get("keys") or (clk.get("rate") is not None and _num(clk.get("rate"), 1) != 1)
                or any(_tkind(tr.get(x)) in ("occlude", "flash", "burn") for x in ("in", "out"))
                or str(s.get("power") or "").split(" ")[0] in ("bullet_time", "one_take", "time_compression"))


def _film_cap(s: dict) -> float:
    if film_is_void(s):
        return FILM_VOID_MAX
    if film_is_map(s):
        return FILM_MAP_MAX
    if film_is_desk(s):
        return FILM_DESK_MAX
    return FILM_SHOT_MAX


def _film_words(board: dict) -> dict:
    """{scene id: the words spoken under it} from each moment's word clock (else its text)"""
    out = {}
    for m in board.get("moments") or []:
        t = _num(m.get("t0"), 0)
        ws = [w for w in m.get("words") or [] if isinstance(w, (list, tuple)) and len(w) >= 2]
        for s in m.get("scenes") or []:
            d = _num(s.get("dur"), 0)
            got = [str(w[0]) for w in ws if t - 0.05 <= _num(w[1], 0) < t + d - 0.05]
            out[s.get("id")] = " ".join(got) if got else str(m.get("text") or "")
            t += d
    return out


def _film_year(board: dict) -> str:
    txt = " ".join(str(m.get("text") or "") + " " + " ".join(str(w[0]) for w in m.get("words") or []
                                                         if isinstance(w, (list, tuple)) and w)
                   for m in board.get("moments") or [])
    y = re.search(r"\b(1[5-9]\d\d|20[0-4]\d)\b", txt)
    return y.group(1) if y else ""


def _film_name(text: str) -> str:
    """the first proper-noun phrase of a line (2-4 capitalised words, or one long one) — a paper's title"""
    toks = re.findall(r"[^\W\d_][\w'’.-]*", text or "")
    runs, cur = [], []
    for i, w in enumerate(toks + [""]):
        if w[:1].isupper() and (i > 0 or len(toks) == 1):
            cur.append(w.strip(" .,;:"))
            if w[-1:] in ".,;:":                            # a sentence / clause ends inside the run
                runs.append(cur)
                cur = []
            continue
        if cur:
            runs.append(cur)
        cur = []
    best = next((r for r in runs if len(r) >= 2), None) or next((r for r in runs if len(r[0]) >= 6), None) or []
    return " ".join(best[:4]).strip(" .,;:")


def film_papers(board: dict, warn: list, language: str = "") -> int:
    """R8: every doc / folder / telegram on a desk or a wall carries a title, a stamp and 2-4 typed lines in the story's
    language — what the director left out is filled from the narration under the shot (the engine's German defaults
    never show up in a story that is not German). Fills only what is missing; -> papers fixed"""
    words = _film_words(board)
    year = _film_year(board)
    english = not language or language.strip().lower().startswith("english")
    fixed = 0
    for m in board.get("moments") or []:
        for s in m.get("scenes") or []:
            said = words.get(s.get("id")) or str(m.get("text") or "")
            name = _film_name(said) or _film_name(str(m.get("text") or "")) or " ".join(said.split()[:3])
            chunks, cur = [], ""
            for w in said.split():
                if len(cur) + len(w) + 1 > 34 and cur:
                    chunks.append(cur)
                    cur = w
                else:
                    cur = (cur + " " + w).strip()
            if cur:
                chunks.append(cur)
            chunks = chunks[:3] or [name]
            for o in s.get("objects") or []:
                if not isinstance(o, dict) or str(o.get("kind")) not in ("archive.desk", "archive.wall"):
                    continue
                for it in o.get("items") or []:
                    if not isinstance(it, dict) or str(it.get("kind")) not in FILM_PAPERS:
                        continue
                    k, did = str(it.get("kind")), []
                    if not str(it.get("title") or "").strip():
                        it["title"] = (name.upper() if k != "folder" else name)[:40] or (year or "—")
                        did.append("title")
                    if k in ("doc", "folder") and not str(it.get("stamp") or "").strip() and it.get("stamp") is not False:
                        it["stamp"] = year or (name.split()[0].upper() if name else "—")
                        did.append("stamp")
                    if k in ("doc", "telegram") and not str(it.get("text") or "").strip():
                        lines = [c.upper() + (" STOP" if english else "") for c in chunks] if k == "telegram" else \
                            chunks + ([year] if year and year not in " ".join(chunks) else [])
                        it["text"] = "|".join(lines[:4])
                        did.append("text")
                    if did:
                        fixed += 1
                        warn.append(f"{s.get('id')}: R8 a {k} had no {'/'.join(did)} — typed from the narration "
                                    f"('{it.get('title')}')")
    return fixed


def film_retime(board: dict, warn: list) -> int:
    """R1-R4: a desk over 3.5 s, a map over 3 s, a void over 6 s, any other shot over 5 s is cut to its cap and the
    seconds go to the other shots of its moment that have room (each up to 3.5 s, then up to its cap); what nobody can
    take stays on the long shot (the check names it). -> shots shortened"""
    n = 0
    for m in board.get("moments") or []:
        sc = [s for s in m.get("scenes") or [] if not is_footage(s)]
        if len(sc) < 2:
            continue
        over = [s for s in sc if _num(s.get("dur"), 0) > _film_cap(s) + 0.02]
        if not over:
            continue
        excess = sum(_num(s.get("dur"), 0) - _film_cap(s) for s in over)
        given = 0.0
        for soft in (FILM_AVG[1], None):
            donors = [s for s in sc if s not in over and _num(s.get("dur"), 0) < (soft or _film_cap(s)) - 0.02]
            room = sum((soft or _film_cap(s)) - _num(s.get("dur"), 0) for s in donors)
            if room <= 0:
                continue
            take = min(room, excess - given)
            for s in donors:
                cap = soft or _film_cap(s)
                add = take * (cap - _num(s.get("dur"), 0)) / room
                old = _num(s.get("dur"), 0)
                s["dur"] = round(old + add, 3)
                retime_scene(s, s["dur"] / old if old > 0 else 1.0)
            given += take
            if given >= excess - 1e-6:
                break
        if given <= 1e-6:
            continue
        for s in over:
            old = _num(s.get("dur"), 0)
            cut = (old - _film_cap(s)) * given / excess
            s["dur"] = round(old - cut, 3)
            retime_scene(s, s["dur"] / old if old > 0 else 1.0)
            n += 1
            warn.append(f"{s.get('id')}: R1-R4 {old:.1f} s -> {s['dur']:.1f} s ({'void' if film_is_void(s) else 'map' if film_is_map(s) else 'desk' if film_is_desk(s) else 'shot'} cap "
                        f"{_film_cap(s):.1f} s); the moment's other shots took the time")
        length = _num(m.get("t1"), 0) - _num(m.get("t0"), 0)
        tot = sum(_num(s.get("dur"), 0) for s in m.get("scenes") or [])
        if length > 0 and abs(tot - length) > 0.001:            # the rounding goes to the longest non-capped shot
            last = max((s for s in sc if s not in over), key=lambda s: _num(s.get("dur"), 0), default=sc[-1])
            last["dur"] = round(_num(last.get("dur"), 0) + (length - tot), 3)
    return n


def film_layers(board: dict, warn: list) -> int:
    """R7 for the closed sets the engine knows well: a desk gets its dust in the lamp and the ashtray's smoke, a void
    with fewer than 2 moving layers gets the kit's drifting smoke box behind its subject. Exteriors are left to the
    director and the review (snow where it never snowed would be a lie). -> shots given layers"""
    n = 0
    for m in board.get("moments") or []:
        for s in m.get("scenes") or []:
            if is_footage(s) or len(moving_layers(s)) >= 2:
                continue
            did = False
            for o in s.get("objects") or []:
                if isinstance(o, dict) and str(o.get("kind")) == "archive.desk":
                    if _num(o.get("dust"), 0) < 0.5:
                        o["dust"] = 0.6
                        did = True
                    if _num(o.get("clutter"), 0) < 0.7:
                        o["clutter"] = 0.8
                        did = True
            if film_is_void(s) and not any(isinstance(o, dict) and str(o.get("kind")) == "fog.volume"
                                           for o in s.get("objects") or []):
                s.setdefault("objects", []).append(
                    {"kind": "fog.volume", "shape": "box", "at": [0, -0.95], "y": 1.55, "size": [3.4, 2.4, 1.1],
                     "density": 0.22, "noise": 1.0, "color": "blue", "glow": 0.3, "drift": [0.17, 0.035, 0.0], "scale": 1.3})
                did = True
            if did:
                n += 1
                warn.append(f"{s.get('id')}: R7 one moving layer — the set's own layers added (dust / smoke)")
    return n


def _film_yield_kg(v) -> float:
    """fx.explosion's yield as kg ("60 t", "1 kt", "500 kg", 2.5 = t)"""
    m = re.match(r"\s*([0-9.]+)\s*(kg|t|kt|mt)?\s*$", str(v or "").lower())
    if not m:
        return 0.0
    return float(m.group(1)) * {"kg": 1.0, "t": 1e3, "kt": 1e6, "mt": 1e9}.get(m.group(2) or "t", 1e3)


def _film_dark(c) -> bool:
    m = re.match(r"^#?([0-9a-f]{6})$", str(c or "").strip().lower())
    if not m:
        return str(c or "").lower() in ("black", "dark", "soot", "oil")
    r, g, b = (int(m.group(1)[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.3


def film_black_blocks(board: dict, warn: list) -> int:
    """R13: a big or dark fog.volume BOX renders as a solid black block (PH preview m3_arizona): it becomes a pale
    drifting layer of the same footprint (its height capped at 8 m). -> boxes changed"""
    n = 0
    for m in board.get("moments") or []:
        for s in m.get("scenes") or []:
            if film_set(s) == "void":
                continue                                    # the void's smoke box behind a figure is the kit's recipe
            for o in s.get("objects") or []:
                if not isinstance(o, dict) or str(o.get("kind")) != "fog.volume" or str(o.get("shape", "box")) != "box":
                    continue
                size = [(_num(v, 0)) for v in (o.get("size") or [])[:3]]
                if size and (max(size) > 12 or (_film_dark(o.get("color")) and max(size) > 4)):
                    o["shape"] = "layer"
                    o["h"] = round(min(8.0, size[1] if len(size) > 1 else 4.0), 2)
                    o.pop("size", None)
                    if _film_dark(o.get("color")):
                        o.pop("color", None)
                    o["density"] = min(0.2, _num(o.get("density"), 0.2))
                    n += 1
                    warn.append(f"{s.get('id')}: R13 a {max(size):.0f} m smoke box (a black block on screen) -> a pale drifting layer")
    return n


FILM_FACING = ("archive.frame", "archive.wall", "archive.relief", "archive.tv", "archive.screen")


def film_facing(board: dict, warn: list) -> int:
    """FILM 1 (5 Oct 2026): an archive frame / wall / relief / screen turned AWAY from the lens (archive.* heading 0 = its
    face toward +z, 90 = toward -x — not the world's compass) shows its back: Hap Arnold's frame was a black square in
    two Doolittle runs. The lens's first key decides; the set turns 180 deg when the lens is behind its face."""
    n = 0
    for m in board.get("moments") or []:
        for s in m.get("scenes") or []:
            keys = ((s.get("camera") or {}).get("keys") or []) if isinstance(s.get("camera"), dict) else []
            k0 = keys[0] if keys and isinstance(keys[0], dict) else None
            if not k0:
                continue
            if isinstance(k0.get("pos"), list) and len(k0["pos"]) >= 3:
                cx, cz = _num(k0["pos"][0], 0), _num(k0["pos"][2], 0)
            elif isinstance(k0.get("at"), list) and len(k0["at"]) >= 2:
                cx, cz = _num(k0["at"][0], 0), _num(k0["at"][1], 0)
            else:
                continue
            for o in s.get("objects") or []:
                if not isinstance(o, dict) or str(o.get("kind")) not in FILM_FACING or not isinstance(o.get("at"), list) \
                        or len(o["at"]) < 2:
                    continue
                h = _num(o.get("heading"), 0)
                fx, fz = -math.sin(math.radians(h)), math.cos(math.radians(h))
                dx, dz = cx - _num(o["at"][0], 0), cz - _num(o["at"][1], 0)
                if fx * dx + fz * dz < -0.05 * math.hypot(dx, dz):
                    o["heading"] = round((h + 180.0) % 360.0, 1)
                    n += 1
                    warn.append(f"{s.get('id')}: {o.get('kind')} faced away from the lens (heading {h:g}) -> {o['heading']:g}")
    return n


def film_repairs(board: dict, warn: list, language: str = "") -> dict:
    """the deterministic part of the filmmaker's rules (validate, and Frontier after the review): papers typed from the
    narration (R8), over-long desk / map / void / shots cut to their caps with the time given to their moment (R1-R4),
    the closed sets' own moving layers (R7). What needs a new image (a third shot in one set, a stretch with no FPV,
    two desks in 20 s) is left to the checks -> the review."""
    return {"papers": film_papers(board, warn, language), "retimed": film_retime(board, warn),
            "layers": film_layers(board, warn), "blocks": film_black_blocks(board, warn), "facing": film_facing(board, warn)}


def _film_windows(board: dict, key: str) -> list:
    tr = board.get("treatment") if isinstance(board.get("treatment"), dict) else {}
    out = []
    for x in tr.get(key) or []:
        if isinstance(x, dict):
            a, b = _num(x.get("t0"), -1), _num(x.get("t1"), -1)
            if b > a >= 0:
                out.append((a, b, str(x.get("kind") or "")))
    return out


def film_board_checks(board: dict, seq: list, res: dict, catalog: dict = None) -> None:
    """THE FILMMAKER'S RULES in numbers (FILM_LOOKS boards only): R1 pace, R2 desks, R3 maps, R4 the void on menace
    lines, R5 sets, R6 FPV, R8 papers, R10 wows — each a violation the review must fix; res["film"] = the numbers"""
    if not seq:
        return
    met = res.get("metrics") or {}
    sv = lambda s, msg: res["scenes"].setdefault(s["id"], []).append(msg)
    total = sum(_num(s.get("dur"), 0) for _, s, _ in seq)
    sets = [film_set(s) for _, s, _ in seq]
    # R1 pace: every moment piece, the film, the long shots
    for m in board.get("moments") or []:
        sc = [s for s in m.get("scenes") or [] if not is_footage(s)]
        ln = sum(_num(s.get("dur"), 0) for s in sc)
        if len(sc) >= 1 and ln / len(sc) > FILM_AVG[1] + 0.05 and not (len(sc) == 1 and (film_is_void(sc[0]) and ln <= FILM_VOID_MAX + 0.05 or ln <= FILM_AVG[1] + 0.05)):
            res["moments"].setdefault(m["id"], []).append(
                f"film_slow: {len(sc)} shot(s) for {ln:.1f} s = {ln / len(sc):.1f} s a shot — R1 wants 2-3.5 s: add shots (a new world, an insert, a "
                f"reaction) — return the moment whole under \"moments\"")
    for _, s, _ in seq:
        d = _num(s.get("dur"), 0)
        cap = _film_cap(s)
        if d > cap + 0.05:
            what = ("void" if film_is_void(s) else "map" if film_is_map(s) else "desk" if film_is_desk(s) else "shot")
            rule = {"void": 4, "map": 3, "desk": 2}.get(what, 1)
            sv(s, f"film_{what}_long: {d:.1f} s — R{rule} caps a {what} at {cap:.1f} s; cut it and give the time to a new image")
    # R2 desks: <= 2 in any 20 s, never two in a row
    desks = [(t, s) for _, s, t in seq if film_is_desk(s)]
    for i, (t, s) in enumerate(desks):
        inwin = [x for x in desks if t - 1e-6 <= x[0] < t + FILM_DESK_WINDOW]
        if len(inwin) > FILM_DESK_PER_WINDOW:
            sv(inwin[-1][1], f"film_desk_dense: {len(inwin)} desk shots in {FILM_DESK_WINDOW:.0f} s ({', '.join(x[1]['id'] for x in inwin)}) — R2 allows "
                             f"{FILM_DESK_PER_WINDOW}: show the number / the vote / the order as a real place or a physical image (D21-D23), not a desk")
            break
    # R5 sets (and R2's two desks in a row): runs of adjacent shots in one set
    run = 1
    for i in range(1, len(seq)):
        (_, a, ta), (_, b, tb) = seq[i - 1], seq[i]
        adj = abs(tb - (ta + _num(a.get("dur"), 0))) <= 0.5
        run = run + 1 if adj and sets[i] == sets[i - 1] and sets[i] != "footage" else 1
        if adj and sets[i] == sets[i - 1] == "desk":
            sv(b, f"film_desk_twice: two desk shots in a row ({a['id']}, {b['id']}) — R2: one desk, then a new world")
        if run == FILM_SAME_SET + 1:
            sv(b, f"film_same_set: the {run}rd shot in a row in the set '{sets[i]}' ({', '.join(x[1]['id'] for x in seq[i - run + 1:i + 1])}) — "
                  f"R5: change the world (the treatment's worlds: sky, sea, the place from the air, a real room, the street, the film...)")
    # R4 the void: only where the treatment marks menace / judgement / symbol / title, at most one per ~15 s
    wins = _film_windows(board, "void")
    last_void = None
    for _, s, t in seq:
        if not film_is_void(s):
            continue
        d = _num(s.get("dur"), 0)
        if film_is_title(s):
            continue
        if wins and not any(a - 0.8 < t + d and b + 0.8 > t for a, b, _k in wins):
            sv(s, f"film_void_off_plan: a black-stage shot at {t:.1f}-{t + d:.1f} s where the treatment plans no menace / judgement line — R4: "
                  f"put this thing in its real place (a room, a hut, the deck) or make it real film / a real photo")
        if last_void is not None and t - last_void < FILM_VOID_EVERY_S - 0.05:
            sv(s, f"film_void_often: a second void {t - last_void:.0f} s after the last — R4: at most one per ~{FILM_VOID_EVERY_S:.0f} s")
        last_void = t
    # R6 FPV / drone every ~10 s of 3D
    since, ids, flown, prev_end = 0.0, [], 0, None
    for _, s, _t in seq:
        if prev_end is not None and _t - prev_end >= 1.5:
            since, ids = 0.0, []                                # a real-film burst / a map between: its own energy
        prev_end = _t + _num(s.get("dur"), 0)
        if film_is_flown(s, met.get(s["id"])):
            flown += 1
            since, ids = 0.0, []
            continue
        since += _num(s.get("dur"), 0)
        ids.append(s["id"])
        if since > FILM_FPV_EVERY_S + 2.0:
            res["board"].append(f"film_no_fpv: {since:.0f} s of 3D ({', '.join(ids)}) without an FPV / drone move — R6: fly one of them "
                                f"(chase, proximity_pass, fpv_line, orbit_reveal, freefall_follow, crane_down... or keys with profile fpv)")
            since, ids = 0.0, []
    # R10 one wow per 20-30 s
    since, wows = 0.0, 0
    for _, s, _t in seq:
        if film_is_wow(s):
            wows += 1
            since = 0.0
            continue
        since += _num(s.get("dur"), 0)
        if since > FILM_WOW_EVERY_S + 0.05:
            sv(s, f"film_no_wow: {since:.0f} s of 3D without a wow — R10: one per 20-30 s (D4 pass, D7/D31 whip, D25 freeze, D32 crash zoom, "
                  f"D13 light cut, D2 hidden cut)")
            since = 0.0
    # R8 papers: a blank or engine-default paper on a non-German story
    blank = 0
    for _, s, _t in seq:
        for o in s.get("objects") or []:
            if not isinstance(o, dict) or str(o.get("kind")) not in ("archive.desk", "archive.wall"):
                continue
            for it in o.get("items") or []:
                if isinstance(it, dict) and str(it.get("kind")) in FILM_PAPERS and (
                        not str(it.get("title") or "").strip() or (str(it.get("kind")) != "folder" and not str(it.get("text") or "").strip())):
                    blank += 1
                    sv(s, f"film_papers_blank: a {it.get('kind')} with no {'title' if not it.get('title') else 'text'} — R8: its own title, "
                          f"stamp and 2-4 typed lines from the story")
                    break
    # R9 proof is real: the treatment planned real-film slots inside the 3D (only when the video has spare film) and the
    # board left none
    tr = board.get("treatment") if isinstance(board.get("treatment"), dict) else {}
    planned = [b for b in tr.get("beats") or [] if isinstance(b, dict) and b.get("slot")]
    if planned and not board.get("footage"):
        res["board"].append(f"film_no_archival: the treatment planned {len(planned)} real-film slot(s) on named people / events "
                            f"({', '.join(str(b.get('words', ''))[:40] for b in planned[:3])}) and the board has none — R9: leave the "
                            f"footage slot, the 3D bookends it")
    # R9 (FILM 2): the FILMS newsreels (threed.film_pool -> board["newsreels"]) — each plays once, only a listed id, and a
    # film that has them plays at least one (the real proof of the named people)
    reels = [str(x) for x in board.get("newsreels") or []]
    if reels:
        played = {}
        for _, s, _t in seq:
            for o in s.get("objects") or []:
                if isinstance(o, dict) and isinstance(o.get("newsreel"), str):
                    nid = o["newsreel"].strip().lower().replace("films/", "").strip("/")
                    if nid not in reels:
                        sv(s, f"film_newsreel_unknown: newsreel '{o['newsreel']}' is not in FILMS — R9: use a listed id ({', '.join(reels[:6])})")
                    elif nid in played:
                        sv(s, f"film_newsreel_twice: newsreel {nid} already plays in {played[nid]} — never the same film twice")
                    else:
                        played[nid] = s["id"]
        if not played:
            res["board"].append(f"film_newsreel_unused: FILMS lists {len(reels)} real newsreel shot(s) of this story's people and events "
                                f"and no shot plays one — R9 / D41: give each its beat on the line that names it (archive.tv / "
                                f"archive.projector / archive.screen with \"newsreel\": \"<id>\")")
    # R10 / D13 (FILM 2): a white light cut (whiteout / flash) is a device, once per ~20 s — not punctuation
    last_w, tt = None, 0.0
    for i, (_, s, _t) in enumerate(seq):
        tr_ = s.get("transition") if isinstance(s.get("transition"), dict) else {}
        def _wk(x):
            k = x.get("kind") if isinstance(x, dict) else x
            return str(k or "").lower() in ("whiteout", "flash")
        prev_out = seq[i - 1][1].get("transition", {}).get("out") if i and isinstance(seq[i - 1][1].get("transition"), dict) else None
        if _wk(tr_.get("in")) or (i and _wk(prev_out)):
            if last_w is not None and tt - last_w < FILM_LIGHTCUT_EVERY_S:
                sv(s, f"film_lightcut_often: a white light cut {tt - last_w:.0f} s after the last — D13 is one device per ~{FILM_LIGHTCUT_EVERY_S:.0f} s "
                      f"(the sample has one); make this a hard cut, a hidden cut (D2) or a negative pivot (D30)")
            last_w = tt
        tt += _num(s.get("dur"), 0)
    # R13 engine traps the previews showed
    for _, s, _t in seq:
        biome = str((s.get("world") or {}).get("biome") or "")
        for o in (s.get("objects") or []) + (s.get("structures") or []):
            if not isinstance(o, dict):
                continue
            k = str(o.get("kind", ""))
            if k == "fx.explosion" and _film_yield_kg(o.get("yield")) >= 1000:
                sv(s, f"film_mushroom: fx.explosion yield {o.get('yield')} grows a mushroom cloud — R13: a ship's magazine / a bomb hit is "
                      f"200-800 kg (or the ship's own fire when the kit has it)")
            if k.startswith("detail.") and (biome in SEA_BIOMES or biome in ("snowfield", "plains", "desert", "forest", "farmland", "jungle")
                                            and not _interior(s)) and k not in ("detail.wall_clock",):
                sv(s, f"film_insert_outside: {k} is a tabletop insert with its own plank surface / wall — R13: never on the sea or open "
                      f"ground (frame the real thing: wreckage, a prop.build, or the place itself)")
            if k == "interior.small_room":
                sv(s, "film_small_room: interior.small_room is a bathroom / closet / hallway — R13: build the hut / van / radio room "
                      "(stage.void floor matte + a prop.build wall with a window light) or use interior.office / cell / bunker")
    # R11 the story's machines: a prop.build named as a machine the catalog has (THE FILM COOKBOOK I)
    have = set((catalog or {}).get("kinds") or {}) if isinstance(catalog, dict) else set()
    for _, s, _t in seq:
        for o in (s.get("objects") or []) + (s.get("structures") or []):
            if not isinstance(o, dict) or str(o.get("kind")) != "prop.build" or o.get("preset"):
                continue
            nm = str(o.get("name") or o.get("what") or "").lower()
            use = next((k for pat, k in FILM_MACHINES if k in have and re.search(pat, nm)), None)
            if use:
                sv(s, f"film_built_machine: prop.build '{str(o.get('name') or '')[:60]}' is a machine the catalog has — R11: use {use} "
                      f"(THE FILM COOKBOOK I: boxes and cylinders read as a toy)")
                break
    # R1 the whole film
    avg = total / max(1, len(seq))
    if avg > FILM_AVG[1] + 0.05:
        res["board"].append(f"film_slow: the average 3D shot is {avg:.1f} s — R1 wants 2-3.5 s")
    n_sets = len(set(x for x in sets if x != "footage"))
    res["film"] = {"sets": n_sets, "set_list": sets, "desks": len(desks), "voids": sum(1 for _, s, _ in seq if film_is_void(s)),
                   "flown": flown, "wows": wows, "maps": sum(1 for _, s, _ in seq if film_is_map(s)),
                   "devices": sorted({str(s.get("device")) for _, s, _ in seq if s.get("device")}), "avg": round(avg, 2),
                   "blank_papers": blank}


# ── FILM: the treatment (one small call before the storyboard sections) ──────────────────────────────────────────────
def device_index(catalog: dict) -> str:
    """THE FILM COOKBOOK's device ids and names (the treatment plans with them; the storyboard gets the recipes)"""
    txt = filter_needs(_read("film_cookbook.md"), catalog or {})
    return "\n".join(f"{a} {b.strip()}" for a, b in _DEV_RE.findall(txt))


def kinds_index(catalog: dict) -> str:
    """the catalog's usable kinds by family, names only (the treatment's palette of worlds)"""
    fam = {}
    for k in sorted(usable_kinds(catalog or {})):
        if k.startswith(("game.", "biome.")) or "." not in k or k in FILM_NOT_KINDS:
            continue
        a, b = k.split(".", 1)
        fam.setdefault(a, []).append(b + (f" ({FILM_KIND_NOTE[k]})" if k in FILM_KIND_NOTE else ""))
    return "\n".join(f"{a}: {' '.join(v)}" for a, v in fam.items())


def treatment_prompt(title: str, lines: list, moments: list, catalog: dict, language_line: str, context: str = "",
                     notes: str = "", photos=None, footage: bool = False) -> str:
    tpl = _read("treatment.md")
    ln = "\n".join(f"{a:7.1f}-{b:6.1f} {txt}" for a, b, txt in lines)
    mo = "\n".join(f"{m['id']}: {m['t0']:.1f}-{m['t1']:.1f} ({m['t1'] - m['t0']:.1f} s)\n{_moment_words(m)}" for m in moments)
    foot = ("; this video HAS spare real film: you may also plan FOOTAGE SLOTS (0.8-5 s, \"slot\": true) inside the 3D moments "
            "on named real people, crowds and events — the storyboard leaves them as slots and Frontier fills them with real film"
            if footage else "; no spare real film for extra slots: plan none inside the 3D moments (the 3D carries them)")
    return (tpl.replace("[LANGUAGE LINE]", language_line).replace("[TITLE]", title)
            .replace("[RULES]", filter_needs(_read("film_rules.md"), catalog or {}).strip())
            .replace("[FOOTAGE]", foot).replace("[DEVICES]", device_index(catalog) or "(none)")
            .replace("[KINDS]", kinds_index(catalog) or "(none)")
            .replace("[PHOTOS]", photos_text(photos) or "(none — no real photos for this video: no dossier print, no relief)")
            .replace("[CONTEXT]", context or "(none: the 3D carries the whole video)")
            .replace("[NOTES]", (notes or "").strip() or "(none)").replace("[LINES]", ln[:30000]).replace("[MOMENTS]", mo))


def clean_treatment(tr, moments: list) -> dict:
    """the treatment as the storyboard and the checks read it: known fields only, beats on real moments, in time order"""
    if not isinstance(tr, dict):
        return {}
    by = {str(m["id"]): m for m in moments}
    s = lambda v, n=400: str(v or "").strip()[:n]
    out = {k: s(tr.get(k)) for k in ("concept", "metaphor", "opening", "ending") if s(tr.get(k))}
    for k, n in (("motifs", 6), ("acts", 5), ("colour_script", 30), ("archival", 20), ("dossier", 10), ("void", 10),
                 ("wows", 12)):
        v = [x for x in tr.get(k) or [] if isinstance(x, dict)][:n]
        if v:
            out[k] = v
    av = [s(x, 200) for x in tr.get("avoid") or [] if s(x)]
    if av:
        out["avoid"] = av[:8]
    beats = []
    for b in tr.get("beats") or []:
        if not isinstance(b, dict) or str(b.get("moment")) not in by:
            continue
        m = by[str(b.get("moment"))]
        a = max(m["t0"], min(m["t1"], _num(b.get("t0"), m["t0"])))
        z = max(a, min(m["t1"], _num(b.get("t1"), a)))
        if z - a < 0.3:
            continue
        beats.append(dict({k: v for k, v in b.items() if k not in ("t0", "t1")}, t0=round(a, 2), t1=round(z, 2)))
    if beats:
        out["beats"] = sorted(beats, key=lambda b: b["t0"])[:120]
    return out


def treatment(ask, title: str, lines: list, moments: list, catalog: dict, language_line: str = "Write in English.",
              context: str = "", notes: str = "", photos=None, footage: bool = False, log=print) -> dict:
    """FILM looks: the treatment call (concept, motifs, acts, the beat plan, colour script, archival / dossier / void
    windows, wows). {} when it fails twice — the storyboard then goes on without it (never fatal)"""
    prompt = treatment_prompt(title, lines, moments, catalog, language_line, context, notes, photos, footage)
    for k in range(2):
        try:
            raw = ask(prompt if k == 0 else prompt + "\n\nYour previous reply was not valid JSON. Output ONLY the JSON object.",
                      TREATMENT_TOKENS)
            tr = clean_treatment(_json_object(raw), moments)
            if tr.get("beats"):
                return tr
            log(f"  3D treatment: no usable beats in the reply (try {k + 1}/2)")
        except (ValueError, json.JSONDecodeError) as e:
            log(f"  3D treatment: the reply did not parse ({str(e)[:80]}) (try {k + 1}/2)")
        except Exception as e:                                  # noqa: BLE001 - a failed treatment never stops the 3D
            log(f"  3D treatment: failed ({type(e).__name__}: {str(e)[:100]})")
            break
    return {}


def treatment_text(tr: dict, moments: list = None) -> str:
    """THE TREATMENT block for the storyboard and the review prompts ("" without one); the beats of `moments` are marked *"""
    if not tr:
        return ""
    mine = {str(m["id"]) for m in moments or []}
    j = lambda v: ", ".join(str(x) for x in v) if isinstance(v, list) else str(v or "")
    rows = ["THE TREATMENT — the plan of the whole film, written before the storyboard. FOLLOW IT (R12): its concept, its "
            "motifs, the set piece and the worlds of each act, the beat plan (one beat ~ one shot; the device, the set, the "
            "kinds, the image), the colour script, the real-film / dossier / void windows, the wows, the opening and the ending."]
    for k in ("concept", "metaphor", "opening", "ending"):
        if tr.get(k):
            rows.append(f"{k.upper()}: {tr[k]}")
    for x in tr.get("motifs") or []:
        rows.append(f"MOTIF {x.get('id', '')}: {x.get('image', '')} (plant {x.get('plant', '?')}, returns {j(x.get('returns'))}"
                    f"{': ' + str(x.get('change')) if x.get('change') else ''})")
    for x in tr.get("acts") or []:
        rows.append(f"ACT {x.get('name', '')} {_num(x.get('t0'), 0):.1f}-{_num(x.get('t1'), 0):.1f} s: set piece {x.get('set_piece', '')}; "
                    f"worlds {j(x.get('worlds'))}" + (f"; one-take {x.get('one_take')}" if x.get("one_take") else "")
                    + (f"; feel {x.get('feel')}" if x.get("feel") else ""))
    if tr.get("beats"):
        rows.append("BEAT PLAN (* = a moment of this call):")
        for b in tr["beats"]:
            rows.append(f" {'*' if str(b.get('moment')) in mine else ' '} m{b.get('moment')} {b['t0']:5.1f}-{b['t1']:5.1f} "
                        f"{b.get('device', '')} [{b.get('set', '')}] {j(b.get('kinds'))} — {b.get('image', '')}"
                        + (f" | {b.get('move')}" if b.get("move") else "") + (f" | {b.get('grade')}" if b.get("grade") else "")
                        + (f" | layers {j(b.get('layers'))}" if b.get("layers") else "")
                        + (" | FOOTAGE SLOT" if b.get("slot") else "") + (f" | words: \"{str(b.get('words'))[:80]}\"" if b.get("words") else ""))
    for k, head in (("colour_script", "COLOUR"), ("archival", "REAL FILM"), ("dossier", "DOSSIER"), ("void", "VOID"),
                    ("wows", "WOW")):
        for x in tr.get(k) or []:
            when = (f"{_num(x.get('t'), 0):.1f}" if "t" in x and "t0" not in x
                    else f"{_num(x.get('t0'), 0):.1f}-{_num(x.get('t1'), 0):.1f}")
            rest = "; ".join(f"{kk} {vv}" for kk, vv in x.items() if kk not in ("t", "t0", "t1") and vv not in (None, "", []))
            rows.append(f"{head} {when}: {rest}")
    if tr.get("avoid"):
        rows.append("AVOID: " + " | ".join(tr["avoid"]))
    return "\n".join(rows)


def film_review_context(board: dict, catalog: dict = None) -> str:
    """the review of a FILM board sees the rules and the treatment it must keep ("" for every other board)"""
    if board.get("look") not in FILM_LOOKS:
        return ""
    return (filter_needs(_read("film_rules.md"), catalog or {}).strip() + "\n\n" + treatment_text(board.get("treatment") or {})).strip()


def checks_text(chk: dict, ids: list = None) -> str:
    """the violations as lines for a prompt (only the scenes/moments in `ids` when given)"""
    rows = list(chk.get("board") or [])
    for mid, v in (chk.get("moments") or {}).items():
        rows += [f"moment {mid}: {x}" for x in v]
    for sid, v in (chk.get("scenes") or {}).items():
        if ids is not None and sid not in ids:
            continue
        rows += [f"{sid}: {x}" for x in v]
    return "\n".join(rows)


def validate(board: dict, moments: list, catalog: dict, footage: bool = False, look=None, language: str = "") -> tuple:
    """fix what can be fixed, report what was changed; raises only when the board is unusable. v3 `footage`: the
    director's real-footage slots are kept (each moment is split around them; board["footage"] lists them) — without
    it a footage slot is dropped and its seconds go to the 3D shots around it"""
    warn = []
    board["cast"] = clean_cast(board.get("cast"))
    kinds = _kinds(catalog)
    moves = moves_of(catalog)
    biomes = _biomes(catalog)
    cast_ids = {c.get("id") for c in board.get("cast", []) or [] if isinstance(c, dict) and c.get("id")}
    cast_ids.add("witness")
    by_id = {str(m["id"]): m for m in moments}
    out_moments, seen, spans = [], set(), []
    for bm in board.get("moments", []) or []:
        if not isinstance(bm, dict) or str(bm.get("id")) not in by_id:
            continue
        m = by_id[str(bm["id"])]
        length = m["t1"] - m["t0"]
        scenes = [s for s in bm.get("scenes", []) or [] if isinstance(s, dict)]
        if any(is_footage(s) for s in scenes) and not footage:
            warn.append(f"moment {m['id']}: {sum(1 for s in scenes if is_footage(s))} footage slot(s) dropped (no real "
                        f"footage for this video) — the 3D shots around them take their seconds")
            scenes = [s for s in scenes if not is_footage(s)]
        if not scenes or all(is_footage(s) for s in scenes) and not footage:
            continue
        for i, s in enumerate(scenes):
            sid = re.sub(r"[^A-Za-z0-9_]", "_", str(s.get("id") or f"m{m['id']}s{i}"))[:40]
            if sid in seen:
                sid = f"{sid}_{m['id']}_{i}"
            seen.add(sid)
            s["id"] = sid
            s["_designed_dur"] = _num(s.get("dur"), length / len(scenes))
            if is_footage(s):
                scenes[i] = s = _clean_footage(s)
                continue
            s["dur"] = max(engine_min_shot(), min(24.0, s["_designed_dur"]))
            clean_scene(s, kinds, cast_ids, biomes, warn, moves, catalog)
        scenes = fit_durations(scenes, length, warn, m["id"])
        for x in scenes:
            x.pop("_designed_dur", None)
        om = {"id": m["id"], "t0": m["t0"], "t1": m["t1"], "scenes": scenes,
              **({"words": m["words"]} if m.get("words") else {}), **({"text": m["text"]} if m.get("text") else {}),
              **({"beats": m["beats"]} if m.get("beats") else {})}
        raw_musts = bm.get("musts") or [x for x in board.get("musts") or [] if isinstance(x, dict)
                                        and str(x.get("moment")) == str(m["id"])]
        clean_musts(raw_musts, om, warn)                    # the director's musts + the floor, timed on the words
        if any(is_footage(x) for x in scenes):
            parts, fsp = split_footage(om, warn)            # v3: the 3D pieces around the real-footage slots
            for x in parts:
                pair_dissolves(x["scenes"], warn, x["id"])
                v3_transitions(x["scenes"], warn, x["id"])
            out_moments += parts
            spans += fsp
            continue
        pair_dissolves(scenes, warn, m["id"])
        v3_transitions(scenes, warn, m["id"])
        out_moments.append(om)
    if not out_moments:
        raise ValueError("the storyboard has no usable moment")
    covered = {str(x["id"]) for x in out_moments} | {str(x.get("moment")) for x in spans}
    missing = [m["id"] for m in moments if str(m["id"]) not in covered]
    if missing: warn.append(f"moments without scenes: {missing}")
    ms = [x for x in board.get("money_shots") or [] if isinstance(x, dict) and x.get("image")]
    motifs = [x for x in board.get("motifs") or [] if isinstance(x, dict)]
    out = {"throughline": board.get("throughline", ""), "money_shots": ms, "motifs": motifs,
           "cast": board.get("cast", []) or [], "moments": out_moments}
    if spans:
        out["footage"] = spans
    if isinstance(board.get("colour_script"), list) and board["colour_script"]:
        out["colour_script"] = [x for x in board["colour_script"] if isinstance(x, (dict, str))][:24]
    if film_look(look):                                    # FILM (4 Oct): the board is a NOCTURNE film; the rules'
        out["look"] = look_id(look)                        # deterministic part (papers, caps, closed-set layers)
        film_repairs(out, warn, language)
    autofix(out, catalog, warn)
    keys_keep_moving(out, warn)                            # D2: never fail the camera QA as "still at the end"
    keys_keep_turning(out, warn)                           # v3: a closed set's slow push still moves at its ends
    keys_clear_figures(out, warn)                          # D2: never fail the camera QA for standing too close
    return out, warn


def _clean_footage(s: dict) -> dict:
    """a footage slot as the board keeps it: id, dur, what the real film shows (+ the director's notes)"""
    what = s.get("footage")
    what = what if isinstance(what, str) and what.strip() else str(s.get("beat") or s.get("want") or "real archival film")
    out = {"id": s["id"], "dur": max(FOOTAGE_MIN, min(FOOTAGE_MAX, _num(s.get("_designed_dur"), 1.5))),
           "footage": what.strip()[:240], "_designed_dur": s.get("_designed_dur")}
    for k in ("beat", "shows", "credit", "clips", "colour", "sync"):
        if s.get(k) not in (None, "", []):
            out[k] = s[k]
    return out


def split_footage(om: dict, warn: list) -> tuple:
    """v3: a moment with real-footage slots -> (its 3D pieces as moments, the slots as spans). The first piece keeps
    the moment's id, the next ones get id + 1000, + 2000 (unique ints: Frontier names a moment's clip threed_<id>.mp4);
    each piece carries its own words, and every must goes to the piece its words fall in — a must whose words lie in a
    slot is shown by the real footage there (listed on the span, never held against the 3D)"""
    mid = om["id"]
    t = _num(om.get("t0"), 0.0)
    runs = []                                               # [(is_footage, [scenes], t0, t1)]
    for s in om["scenes"]:
        d = _num(s.get("dur"), 0.0)
        f = is_footage(s)
        if runs and runs[-1][0] == f:
            runs[-1][1].append(s)
            runs[-1][3] = t + d
        else:
            runs.append([f, [s], t, t + d])
        t += d
    words = [w for w in om.get("words") or [] if isinstance(w, (list, tuple)) and len(w) >= 2]
    pieces, spans, k = [], [], 0
    for f, scs, a, b in runs:
        ws = [w for w in words if a - 0.05 <= _num(w[1], 0.0) < b - 0.05]
        if f:
            t0 = a
            for x in scs:
                d = _num(x.get("dur"), 0.0)
                spans.append({"moment": mid, "id": x["id"], "t0": round(t0, 3), "t1": round(t0 + d, 3),
                              "footage": x.get("footage", ""), "words": " ".join(str(w[0]) for w in words
                                                                                if t0 - 0.05 <= _num(w[1], 0) < t0 + d - 0.05),
                              **{kk: x[kk] for kk in ("beat", "credit", "clips") if x.get(kk)}, "shows": []})
                t0 += d
            continue
        pid = mid if k == 0 else (mid + FOOT_ID_STEP * k if isinstance(mid, int) else f"{mid}_{k}")
        k += 1
        pieces.append({"id": pid, "t0": round(a, 3), "t1": round(b, 3), "scenes": scs,
                       **({"words": ws} if ws else {}),
                       "text": " ".join(str(w[0]) for w in ws) if ws or words else str(om.get("text") or ""),
                       "split_from": mid, "musts": []})
    for x in om.get("musts") or []:
        w0 = _num(x.get("w0"), _num(x.get("a"), _num(om.get("t0"), 0.0)))
        sp = next((y for y in spans if y["t0"] - 0.3 <= w0 < y["t1"]), None)
        if sp is not None:
            sp["shows"].append(f"{x.get('id')} {x.get('text', '')}".strip())
            continue
        pc = min(pieces, key=lambda p: 0.0 if p["t0"] <= w0 < p["t1"] else min(abs(w0 - p["t0"]), abs(w0 - p["t1"])),
                 default=None)
        if pc is None:
            continue
        y = dict(x)
        y["a"] = round(max(_num(y.get("a"), pc["t0"]), pc["t0"]), 2)
        y["b"] = round(min(_num(y.get("b"), pc["t1"]), pc["t1"]), 2)
        if y["b"] - y["a"] < 0.3:
            y["a"], y["b"] = pc["t0"], pc["t1"]
        pc["musts"].append(y)
    fs = sum(y["t1"] - y["t0"] for y in spans)
    ln = _num(om.get("t1"), 0.0) - _num(om.get("t0"), 0.0)
    warn.append(f"moment {mid}: {len(spans)} real-footage slot(s), {fs:.1f} s of {ln:.1f} s -> 3D piece(s) "
                f"{', '.join(str(p['id']) for p in pieces) or '(none)'}")
    if ln > 0 and fs > FOOTAGE_SHARE * ln + 0.05:
        warn.append(f"moment {mid}: real footage takes {100 * fs / ln:.0f} % (> {100 * FOOTAGE_SHARE:.0f} %) — the 3D is "
                    f"the film; footage is the proof")
    return pieces, spans


def pair_dissolves(scenes: list, warn: list, mid) -> None:
    """a dissolve joins two shots of one moment: `out` of the first and `in` of the next both say so; a dissolve at a
    moment's edge (another clip, footage or a map on the other side) becomes a cut"""
    for i, s in enumerate(scenes):
        tr = s.setdefault("transition", {})
        nxt = scenes[i + 1] if i + 1 < len(scenes) else None
        if tr.get("out") == "dissolve" or (nxt and (nxt.get("transition") or {}).get("in") == "dissolve"):
            if nxt:
                tr["out"] = "dissolve"
                nxt.setdefault("transition", {})["in"] = "dissolve"
            else:
                tr["out"] = "cut"
                warn.append(f"moment {mid}: a dissolve out of its last shot {s['id']} -> cut (dissolves join two shots "
                            f"of one moment)")
    if scenes and (scenes[0].get("transition") or {}).get("in") == "dissolve":
        scenes[0]["transition"]["in"] = "cut"
        warn.append(f"moment {mid}: a dissolve into its first shot {scenes[0]['id']} -> cut")


def retime_scene(s: dict, k: float) -> None:
    """a shot whose length changed by the factor k: every time track of the SCENE clock scales with it (camera keys,
    lens, focus pulls, shakes, dolly zoom, clock keys / freeze_at / sync, labels, cast and group action times), so the
    camera still moves to the end and the text still lands inside the shot (world-time params — a sink's t0, an FX —
    are left: they belong to the world clock)"""
    if abs(k - 1.0) < 0.01:
        return
    sc = lambda v: round(float(v) * k, 3) if isinstance(v, (int, float)) else v
    cam = s.get("camera") or {}
    for key in ("keys", "lens", "focus", "shake"):
        for x in cam.get(key) or []:
            if isinstance(x, dict) and "t" in x:
                x["t"] = sc(x["t"])
    dz = cam.get("dolly_zoom")
    if isinstance(dz, dict) and isinstance(dz.get("t"), list):
        dz["t"] = [sc(v) for v in dz["t"]]
    for key in ("glances", "stumbles"):
        if isinstance(cam.get(key), list):
            cam[key] = [sc(v) for v in cam[key]]
    clock = s.get("clock")
    if isinstance(clock, dict):
        for x in clock.get("keys") or []:
            if isinstance(x, dict):
                x["t"] = sc(x.get("t"))
        if "freeze_at" in clock:
            clock["freeze_at"] = sc(clock["freeze_at"])
        if isinstance(clock.get("sync"), dict):
            clock["sync"]["t"] = sc(clock["sync"].get("t"))
    for lb in s.get("labels") or []:
        for key in ("t_in", "t_out"):
            if key in lb:
                lb[key] = sc(lb[key])
        if isinstance(lb.get("t"), list):
            lb["t"] = [sc(v) for v in lb["t"]]
    for it in (s.get("cast") or []) + (s.get("groups") or []):
        if isinstance(it, dict):
            if "start" in it:
                it["start"] = sc(it["start"])
            for a in it.get("actions") or []:
                if isinstance(a, dict) and "t" in a:
                    a["t"] = sc(a["t"])


def fit_durations(scenes: list, length: float, warn: list, mid) -> list:
    """the scene durations of a moment must fill it exactly, every shot >= the engine's shortest: drop shots that
    cannot fit, scale, lift short shots to the minimum from the longer ones, then fix the rounding on the last scene"""
    MIN_SHOT = engine_min_shot()
    mn = lambda x: FOOTAGE_MIN if is_footage(x) else MIN_SHOT        # v3: a real-footage slot may be short
    designed = {id(x): _num(x.get("_designed_dur"), 0) or x["dur"] for x in scenes}
    while len(scenes) > 1 and sum(mn(x) for x in scenes) > length + 1e-6:
        warn.append(f"moment {mid}: {len(scenes)} shots cannot fit {length:.1f} s at >= {MIN_SHOT:.0f} s — dropped "
                    f"{scenes[-1]['id']}")
        scenes = scenes[:-1]
    tot = sum(s["dur"] for s in scenes) or 1.0
    k = length / tot
    if abs(tot - length) > 0.02:
        for s in scenes:
            s["dur"] = s["dur"] * k
        if abs(k - 1) > 0.1: warn.append(f"moment {mid} durations scaled x{k:.2f}")
    for _ in range(4):
        short = [s for s in scenes if s["dur"] < mn(s) - 1e-6]
        if not short:
            break
        need = sum(mn(s) - s["dur"] for s in short)
        for s in short:
            s["dur"] = mn(s)
        donors = [s for s in scenes if s["dur"] > mn(s) + 1e-6]
        room = sum(s["dur"] - mn(s) for s in donors) or 1.0
        for s in donors:
            s["dur"] -= need * (s["dur"] - mn(s)) / room
    for s in scenes:
        s["dur"] = round(s["dur"], 3)
    if len(scenes) == 1:
        scenes[0]["dur"] = round(length, 3)
    else:
        scenes[-1]["dur"] = round(length - sum(s["dur"] for s in scenes[:-1]), 3)
    for x in scenes:                              # the camera, text and actions keep pace with the new length
        d0 = designed.get(id(x)) or x["dur"]
        if d0 > 0:
            retime_scene(x, x["dur"] / d0)
    return scenes


def storyboard(ask, title: str, lines: list, moments: list, catalog: dict, language_line: str = "Write in English.",
               log=print, context: str = "", section: str = "", notes: str = "", extra: str = "", look=None,
               photos=None, footage: bool = False, treatment: dict = None) -> dict:
    """one director call (+ one repair call if the JSON does not parse); returns the validated board. Its grammar
    violations are measured here and handed to the review (the next call) — never an extra director call.
    `notes`: the script writer's global notes (beats.md header); `extra`: text appended to the prompt (the redo's QA
    notes: what the final render of these moments got wrong); `look`: the video's look preset (looks.json);
    `photos`: v3, the real photos the director may use (photos_text); None = today's prompt.
    `footage`: v3, real archival film exists for this video: the director may leave "footage" slots (fern's bursts on
    named people and events) — the moment is split around them and they are listed in board["footage"]."""
    film = film_look(look)                                  # FILM (4 Oct): the treatment goes in, the board is checked as a film
    prompt = build_prompt(title, lines, moments, catalog, language_line, context, section, notes, look=look,
                          photos=photos, **({"footage": True} if footage else {}),
                          **({"treatment": treatment} if film and treatment else {})) + (extra or "")
    raw = ask(prompt, DIRECTOR_TOKENS)
    try:
        board = _json_object(raw)
    except (ValueError, json.JSONDecodeError) as e:
        # a syntax slip in a long answer: the cheap repair call first (the same JSON, fixed), then the full question
        log(f"  3D director: the storyboard did not parse ({str(e)[:80]}) — asking for the same JSON, fixed")
        try:
            board = _json_object(ask("The JSON object below does not parse (" + str(e)[:120] + "). Return the SAME object "
                                     "with only its syntax fixed — valid JSON, nothing else, no prose, no fences.\n\n"
                                     + (raw or "")[-120000:], DIRECTOR_TOKENS))
        except (ValueError, json.JSONDecodeError) as e2:
            log(f"  3D director: still no valid JSON ({str(e2)[:80]}) — asking once more from the start")
            raw = ask(prompt + "\n\nYour previous reply was not valid JSON. Output ONLY the JSON object.", DIRECTOR_TOKENS)
            board = _json_object(raw)
    lang = (re.search(r"\bin ([A-Z][a-z]+)\.?\s*$", language_line or "") or [None, "English"])[1]
    board, warn = validate(board, moments, catalog, **({"footage": True} if footage else {}),
                           **({"look": look, "language": lang} if film else {}))
    if film and treatment:
        board["treatment"] = treatment
    if photos:
        fix_photo_ids(board, photo_ids(photos), warn)
    for w in warn[:30]:
        log(f"  3D director: {w}")
    return board


# ── MUST-SHOWS: the narration, thing by thing (29 Sep 2026) ────────────────────────────────────────────────────────────
# Robin: "when the voiceover talks about traps or grenades, make a scene with grenades; when it talks about a surgery,
# make a surgery on a table — do everything specifically according to the voiceover, even if it takes longer". The
# Cu Chi test (f3d/specificity/CUCHI.md) lost four classes of beats: an unreadable spatial relation (the base ABOVE
# the tunnels, the entrance a rock cave), a swapped prop (a lantern for the flashlight, no .45), a contradicted posture
# and light (upright in a roomy lit tunnel for "crawling blind into pitch darkness"), and named hazards covered with
# generic exploring. Now the director writes each moment's MUSTS first — every concrete thing its words name — and marks
# the shots that show them ("shows"); a FLOOR of musts is found here without a call (the script's beats.md, a lexicon of
# unmistakable things) and merged in; the checks below hold every must to its words. HARD FAILS:
#   beat_missing          a must is not on screen long enough inside its window: its sentence ± 0.5 s, or — when the
#                         sentence names several things — its SLOT (from its words to the next thing's words, ± 0.5 s),
#                         so four hazards in 12 s are four shots in the narrated order. A named thing (object, hazard,
#                         action) needs >= min(2 s, half its slot), a place/relation/count >= min(1 s, half its slot).
#                         Also: a shot that claims a must ("shows") but holds nothing that IS it.
#   prop_substituted      the thing on screen is a lookalike (a lantern for a flashlight, a rock cave for a tunnel
#                         entrance, a rifle for a handgun), or the kind the director chose for it is not that thing, or
#                         nothing in the catalog is it and the prop builder was not used (unknown things go there).
#   posture_contradiction the person the words put in a posture (crawling, kneeling, swimming...) does something else in
#                         that sentence (walks upright), or crawls in a passage tall enough to walk in.
#   light_contradiction   the named light is contradicted in its sentence: daylight, a lantern or a lamp in "pitch
#                         darkness", a sunlit frame at "night"; or the named light source (the flashlight) is missing.
#   relation_unreadable   a spatial relation (the base ABOVE the tunnels) has no shot that holds both parts and reads the
#                         relation: above/below needs a cutaway or cross-section seen from the side, never a close shot
#                         or a straight look down.
SPEC_HARD = ("beat_missing", "prop_substituted", "posture_contradiction", "light_contradiction", "relation_unreadable",
             "cheap_hero", "no_subject")                 # D2 (30 Sep): readable, real heroes (hero_checks below)
MUST_TYPES = ("object", "hazard", "action", "place", "relation", "count", "posture", "light")
MUST_TYPE_ALIASES = {"prop": "object", "thing": "object", "weapon": "object", "tool": "object", "vehicle": "object",
                     "animal": "object", "creature": "object", "document": "object", "trap": "hazard", "danger": "hazard",
                     "threat": "hazard", "event": "action", "fx": "action", "effect": "action", "location": "place",
                     "setting": "place", "spatial": "relation", "spatial_relation": "relation", "scale": "count",
                     "number": "count", "quantity": "count", "size": "count", "pose": "posture", "stance": "posture",
                     "light_condition": "light", "lighting": "light", "time": "light"}
THING_TYPES = ("object", "hazard", "action")        # a named thing: on screen >= min(THING_MIN_S, half its slot)
COND_TYPES = ("posture", "light")                   # a condition: holds over its whole sentence
SENTENCE_TYPES = COND_TYPES + ("place",)            # timed on their whole sentence (the others on their slot)
MUST_TOL = 0.5          # s: the tolerance around a must's window
THING_MIN_S = 2.0       # s: a named thing is on screen at least this long in its slot (or half a shorter slot)
PLACE_MIN_S = 1.0

# the lexicon of things: canonical -> type, what names it (matching), what TRIGGERS a floor must (unmistakable
# phrases only: a floor must is asked even if the director forgets it) and its lookalikes (a thing on screen that
# carries one of those names but none of its own is a substitution)
THINGS = {
    "flashlight": {"type": "object", "aka": ["flashlight", "electric torch", "torchlight", "torch light", "hand torch",
                                             "flash light", "pocket torch"],
                   "floor": r"flash ?lights?|electric torch(es)?", "not": ["lantern", "lamp", "candle", "oil lamp",
                                                                            "brazier", "flame", "fire"]},
    "lantern": {"type": "object", "aka": ["lantern", "hurricane lamp", "oil lamp", "kerosene lamp"],
                "floor": r"lanterns?|kerosene lamps?|oil lamps?", "not": ["flashlight", "electric torch"]},
    "candle": {"type": "object", "aka": ["candle", "candlelight", "candlestick"], "floor": r"candles?",
               "not": ["flashlight", "lantern"]},
    "handgun": {"type": "object", "aka": ["handgun", "pistol", "revolver", "sidearm", "side arm", "colt", "m1911",
                                          "45 caliber", "forty five caliber", "45 calibre", "forty five calibre", "45"],
                "floor": r"hand ?guns?|pistols?|revolvers?|side ?arms?|(forty-? ?five|\.?45)[- ]calib(er|re)",
                "not": ["rifle", "carbine", "musket", "shotgun", "machine gun", "sword"]},
    "rifle": {"type": "object", "aka": ["rifle", "carbine", "m16", "ak 47", "kalashnikov", "musket"],
              "floor": r"rifles?|carbines?|muskets?|kalashnikovs?|ak-?47s?|m-?16s?", "not": ["pistol", "handgun"]},
    "machine_gun": {"type": "object", "aka": ["machine gun", "machinegun"], "floor": r"machine ?guns?", "not": []},
    "grenade": {"type": "object", "aka": ["grenade"], "floor": r"grenades?", "not": []},
    "knife": {"type": "object", "aka": ["knife", "bayonet", "machete", "dagger"],
              "floor": r"knife|knives|bayonets?|machetes?|daggers?", "not": []},
    "landmine": {"type": "hazard", "aka": ["landmine", "land mine", "mine field", "minefield", "booby trap"],
                 "floor": r"land ?mines?|mine ?fields?|booby[- ]traps?", "not": []},
    "bomb": {"type": "object", "aka": ["bomb", "explosive", "dynamite", "warhead"],
             "floor": r"dynamite|warheads?", "not": []},              # 'thirty Hiroshima bombs' is a unit, not a thing
    "tripwire": {"type": "hazard", "aka": ["tripwire", "trip wire"], "floor": r"trip ?-?wires?", "not": []},
    "trapdoor": {"type": "object", "aka": ["trap door", "trapdoor", "hatch", "hidden door"],
                 "floor": r"trap ?-?doors?", "not": []},
    "punji": {"type": "hazard", "aka": ["punji", "punji stake", "punji pit", "sharpened bamboo", "bamboo stake",
                                        "spiked pit", "stake", "spike"],
              "floor": r"punji( stakes?| pits?)?", "not": ["fence", "picket", "post"]},
    "water_lock": {"type": "hazard", "aka": ["water lock", "water trap", "flooded tunnel", "flooded passage", "sump",
                                             "u bend", "drowning trap"],
                   "floor": r"water ?-?locks?|water traps?", "not": []},
    "snake": {"type": "hazard", "aka": ["viper", "snake", "cobra", "serpent", "pit viper", "bamboo viper", "krait",
                                        "python", "rattlesnake"],
              "floor": r"vipers?|snakes?|cobras?|serpents?|kraits?|rattlesnakes?", "not": ["rope", "vine", "cable", "hose"]},
    "scorpion": {"type": "hazard", "aka": ["scorpion"], "floor": r"scorpions?", "not": []},
    "whip_trap": {"type": "hazard", "aka": ["bamboo whip", "whip trap", "spring loaded whip", "whip"],
                  "floor": r"bamboo whips?|whip traps?|spring-?loaded (bamboo )?whips?", "not": []},
    "mace": {"type": "hazard", "aka": ["mace", "spiked mace", "spiked ball", "mace trap", "morning star"],
             "floor": r"(spiked )?maces?|spiked balls?", "not": ["rock", "boulder", "stone"]},
    "tunnel": {"type": "place", "aka": ["tunnel", "tunnel network", "tunnel system", "underground passage",
                                        "crawlspace", "crawl space", "passage"],
               "floor": r"tunnels?|tunnel (network|system)s?", "not": ["cave", "cavern", "rock shelter", "grotto"]},
    "tunnel_entrance": {"type": "place", "aka": ["tunnel entrance", "spider hole", "shaft", "entrance", "hole", "tunnel"],
                        "floor": r"tunnel entrances?|spider holes?", "not": ["cave", "rock shelter", "cliff", "grotto"]},
    "base": {"type": "place", "aka": ["military base", "army base", "base camp", "firebase", "fire base", "base",
                                      "camp", "compound", "outpost", "barracks"],
             "floor": r"military bases?|army bases?|air ?bases?|fire ?bases?|base camps?", "not": []},
    "jungle": {"type": "place", "aka": ["jungle", "rainforest", "rain forest", "canopy", "undergrowth", "tropical"],
               "floor": r"jungles?|rain ?forests?", "not": ["desert", "snow", "tundra"]},
    "operating_table": {"type": "object", "aka": ["operating table", "surgery", "surgical", "surgeon",
                                                  "operating theatre", "operating theater", "operating room", "scalpel",
                                                  "operation table"],
                        "floor": r"operating (tables?|theat(re|er)s?|rooms?)|surgery|surgeries|surgeons?|scalpels?",
                        "not": ["desk", "dining table", "kitchen table", "study", "office", "bed"]},
    "hospital": {"type": "place", "aka": ["hospital", "ward", "clinic", "infirmary", "field hospital"],
                 "floor": r"hospitals?|infirmar(y|ies)|field hospitals?", "not": []},
    "window": {"type": "object", "aka": ["window", "windowpane", "window pane", "glass pane", "pane", "glass"],
               "floor": r"windows?|window ?panes?", "not": []},
    "asteroid": {"type": "object", "aka": ["asteroid", "meteor", "meteoroid", "meteorite", "bolide", "space rock",
                                           "comet", "fireball", "shooting star"],
                 "floor": r"asteroids?|meteors?|meteoroids?|meteorites?|bolides?|comets?", "not": ["boulder", "rock rock"]},
    "airburst": {"type": "action", "aka": ["airburst", "air burst", "exploded in the air", "exploded above",
                                           "detonated above", "detonation"],
                 "floor": r"air ?-?bursts?", "not": []},
    "shockwave": {"type": "action", "aka": ["shockwave", "shock wave", "blast wave", "pressure wave"],
                  "floor": r"shock ?waves?|blast waves?", "not": []},
    "crater": {"type": "object", "aka": ["crater"], "floor": r"craters?", "not": []},
    "tsunami": {"type": "action", "aka": ["tsunami", "tidal wave", "megatsunami"], "floor": r"(mega)?tsunamis?|tidal waves?",
                "not": []},
    "dinosaur": {"type": "object", "aka": ["dinosaur", "t rex", "tyrannosaurus", "triceratops", "sauropod", "theropod",
                                           "pterosaur"],
                 "floor": r"dinosaurs?|t\.? ?rex|tyrannosaur(us|s)?|triceratops", "not": ["lizard", "crocodile"]},
    "fireball_fx": {"type": "action", "aka": ["plasma trail", "smoke trail", "trail", "contrail"],
                    "floor": None, "not": []},
    "helicopter": {"type": "object", "aka": ["helicopter", "huey", "chopper"], "floor": r"helicopters?|hueys?|choppers?",
                   "not": ["airliner", "biplane", "fighter"]},
    "truck": {"type": "object", "aka": ["truck", "lorry", "convoy"], "floor": r"trucks?|lorr(y|ies)|convoys?", "not": []},
    "airliner": {"type": "object", "aka": ["airliner", "passenger jet", "jetliner", "jet", "passenger plane", "airplane",
                                           "aeroplane", "plane", "aircraft"],
                 "floor": r"airliners?|passenger (jets?|planes?)|jetliners?", "not": []},
    "tank": {"type": "object", "aka": ["tank"], "floor": r"tanks?", "not": []},
    "jeep": {"type": "object", "aka": ["jeep"], "floor": r"jeeps?", "not": []},
    "parachute": {"type": "object", "aka": ["parachute", "paratrooper"], "floor": r"parachutes?|paratroopers?", "not": []},
    "rope": {"type": "object", "aka": ["rope", "ladder"], "floor": r"rope ladders?", "not": []},
    "map": {"type": "object", "aka": ["map", "chart"], "floor": r"maps?", "not": []},
    "people": {"type": "object", "aka": ["soldier", "troop", "force", "army", "infantry", "man", "men", "people", "crowd",
                                         "guerrilla", "fighter", "crew", "passenger", "worker", "surgeon", "doctor",
                                         "nurse", "patient", "civilian", "villager", "person", "figure"],
               "floor": None, "not": []},
}
PEOPLE_KITS = ("ww1_soldier", "ww2", "civil_war", "napoleonic", "roman_legion", "medieval_knight", "cavalry", "soldier",
               "para_soe", "ss_officer")                    # v3 (kit_ww2.js): the paratroopers, the SS officer
BODY = " person people figure man men woman body face head hand arm shoulder finger foot leg skin eye back chest "
# what a CastDef kit carries by itself (E1 KINDS.md §3): the tunnel rat's flashlight and .45 need no accessories list
KIT_CARRIES = {"tunnel_rat": ["flashlight", "pistol", "handgun"], "vietnam_us": ["m16", "rifle", "helmet"],
               "viet_cong": ["ak47", "rifle"], "surgeon": ["surgical mask", "scrub cap", "gloves", "gown"]}
# posture classes: what the words say -> the engine actions that play it (regex over the action name)
POSTURES = {
    "crawl": (r"crawl|prone|creep|belly|slither|commando", r"\bcrawl(s|ing|ed)?\b|\bcrept\b|\bcreep(s|ing)?\b|on (their|his|her) bell(y|ies)|hands and knees"),
    "kneel": (r"kneel|crouch|take_cover|blanket_crouch|squat|dig|probe|cpr", r"\bkneel(s|ing)?\b|\bknelt\b|\bcrouch(es|ing|ed)?\b"),
    "lie": (r"lie|lying|prone|struck_fall|dead|fall|float", r"\blying\b|\blay (down|still|dead|on)\b|\bprone\b"),
    "sit": (r"^sit|seat", r"\bsitting\b|\bseated\b"),
    "run": (r"run|sprint|charge|flee", r"\brunning\b|\bran\b|\bsprint(s|ing|ed)?\b|\bfled\b|\bflee(s|ing)?\b"),
    "climb": (r"climb|ladder", r"\bclimb(s|ing|ed)?\b"),
    "swim": (r"swim|tread|float|dive", r"\bswim(s|ming)?\b(?! (pool|suit|costume|trunks|lane)s?)|\bswam\b|\btread(ing)? water\b"),
    "walk": (r"walk|march|patrol|wander|enter", r"\bwalk(s|ing|ed)?\b|\bmarch(es|ing|ed)?\b"),
    "stand": (r"stand|attention|idle|watch|salute|point|speak|look_up|wave|^aim|aim_pistol|cheer|stand_up|shield_face|tap_helmet|operate|throw",
              r"\bstood\b|\bstanding\b|\bupright\b"),
}
POSTURE_CLASH = {"crawl": ("stand", "walk", "run", "sit", "climb"), "kneel": ("walk", "run"),
                 "lie": ("stand", "walk", "run", "climb"), "sit": ("walk", "run", "crawl"),
                 "run": ("sit", "lie", "crawl", "kneel"), "climb": ("sit", "lie"), "swim": ("walk", "run", "sit", "stand"),
                 "walk": ("sit", "lie", "crawl"), "stand": ("sit", "lie", "crawl")}
POSTURE_FLOOR = ("crawl", "kneel", "swim", "climb")            # unmistakable enough to ask without the director
CRAWL_MAX_H = 1.4        # m: a passage taller than this is walked, not crawled
# light classes: the words -> what satisfies / contradicts them
LIGHTS = {
    "dark": r"pitch[- ](black|dark(ness)?)|\bdarkness\b|\bin the dark\b|\bblind(ly)?\b|\blightless\b|\bno light\b|\bunlit\b",
    "night": r"\bnight(time|fall)?\b|\bmidnight\b|\bafter dark\b",
    "dawn": r"\bdawn\b|\bsunrise\b|\bfirst light\b|\bdaybreak\b",
    "dusk": r"\bdusk\b|\bsunset\b|\btwilight\b",
    "day": r"\bbroad daylight\b|\bmidday\b|\bnoon\b|\bblazing sun\b|\bscorching sun\b",
    "fire": r"\bablaze\b|\bin flames\b|\bburning\b|\binferno\b|\bon fire\b",
}
LIGHT_FLOOR = ("dark",)
DAYLIT = ("morning", "noon", "afternoon", "golden", "overcast", "dawn", "dusk")
PRACTICALS = ("lantern", "lamp", "candle", "flame", "fire", "brazier", "chandelier", "campfire", "bonfire", "floodlight",
              "spotlight", "street light", "streetlight", "torch")
ENCLOSED = ("tunnel", "underground", "crawlspace", "crawl space", "cave", "cellar", "bunker", "interior", "shaft",
            "sewer", "mine", "burrow", "passage", "vault", "crypt", "chamber")
SECTION_VIEW = ("cutaway", "cut away", "cross section", "section", "x ray", "xray", "diorama", "cutout", "cut out",
                "cross sectional", "side section")
SECTION_KEYS = ("cutaway", "section", "cross_section", "xray", "x_ray", "cut", "reveal_below")
VERTICAL = r"\b(above|below|beneath|under|underneath|on top of|atop|over|underground|below ground|overhead|directly over)\b"
NAMING_KEYS = ("name", "what", "is", "label", "title", "variant", "content", "shape", "style", "part", "mode", "type",
               "species", "model", "holds", "hold", "carry", "carries", "prop", "props", "accessory", "accessories",
               "item", "items", "trap", "hazard", "weapon", "posture", "preset", "ref")
WEAK_KEYS = ("text", "sub", "desc", "note", "notes")
PROP_BUILDERS = ("prop.build", "prop.builder", "prop.generic", "prop.custom", "prop.recipe", "prop.primitive",
                 "prop.primitives", "prop.make", "prop.kit", "prop.any")
_STOP = set(("a an the of and or to in on at by for with from into onto over under above below behind their his her its "
             "our your my this that these those some any every each all little more than just only very so as up down "
             "out off there here it they he she we you i was were is are be been being had has have do did does not no "
             "nor but if then than too also still even about across through set rigged tethered capable engineered "
             "deliberate venomous grim entire whole vast roughly nearly almost around level chest foot long pound "
             "instantly seconds second minute minutes which who whose what when where while made making make").split())


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ches", "shes", "sses", "xes", "zes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def _toks(text) -> list:
    t = str(text or "").lower().replace("’", "'").replace("‘", "'")
    t = re.sub(r"(\d),(\d)", r"\1\2", t)
    t = re.sub(r"[^a-z0-9.']+", " ", t)
    out = []
    for w in t.split():
        w = w.strip(".'")
        if w.endswith("'s"):
            w = w[:-2]
        if w:
            out.append(_stem(w))
    return out


def _tstr(*texts) -> str:
    return " " + " ".join(t for x in texts for t in _toks(x)) + " "


_TERM = {}


def _has(hay: str, term: str) -> bool:
    t = _TERM.get(term)
    if t is None:
        t = _TERM[term] = " " + " ".join(_toks(term)) + " " if _toks(term) else ""
    return bool(t) and t in hay


def _hits(hay: str, terms) -> list:
    return [t for t in terms if _has(hay, t)]


def _canon(text: str) -> list:
    """the lexicon things a text names (a longer name hides a shorter one it contains: 'tunnel entrance' is not also
    'tunnel'; 'people' only when nothing else is named)"""
    toks = _toks(text)
    spans = []
    for c, d in THINGS.items():
        for a in d["aka"]:
            at = _toks(a)
            n = len(at)
            if not n:
                continue
            for i in range(len(toks) - n + 1):
                if toks[i:i + n] == at:
                    spans.append((i, i + n, c))
    keep, taken = [], set()
    for i, j, c in spans:
        if any((i2 <= i and j <= j2) and (j2 - i2) > (j - i) and c2 != c for i2, j2, c2 in spans):
            continue
        if (i, j) in taken and c not in keep:
            continue                                            # the same words name one thing: the first entry
        taken.add((i, j))
        if c not in keep:
            keep.append(c)
    if len(keep) > 1 and "people" in keep:
        keep.remove("people")
    return keep


def _head(text: str) -> str:
    """the head noun of a short noun phrase ('chest-level punji stakes' -> 'stake'): its last content word before a
    preposition or a relative clause"""
    t = re.split(r"\b(behind|with|in|on|at|from|into|onto|over|under|above|below|beneath|that|which|who|set|rigged|"
                 r"tethered|capable|engineered|to|for|by|than|like|as|of)\b", str(text or "").lower())[0]
    ws = [w for w in _toks(t) if w not in _STOP and len(w) > 2 and not w.isdigit()]
    return ws[-1] if ws else ""


def must_type(v) -> str:
    t = str(v or "").strip().lower().replace(" ", "_").replace("-", "_")
    t = MUST_TYPE_ALIASES.get(t, t)
    return t if t in MUST_TYPES else "object"


POSTURE_SYN = {"crouch": "kneel", "crouching": "kneel", "duck": "kneel", "ducking": "kneel", "hide": "kneel",
               "hiding": "kneel", "cower": "kneel", "cowering": "kneel", "take_cover": "kneel", "kneeling": "kneel",
               "squat": "kneel", "under": "kneel", "prone": "lie", "lying": "lie", "lie_down": "lie", "flat": "lie",
               "lie_flat": "lie", "seated": "sit", "sitting": "sit", "crawling": "crawl", "belly_crawl": "crawl",
               "running": "run", "fleeing": "run", "standing": "stand", "upright": "stand", "walking": "walk",
               "swimming": "swim", "climbing": "climb", "get_down": "kneel", "down": "kneel"}


def posture_of(text: str) -> str:
    low = str(text or "").lower()
    key = low.strip().replace(" ", "_")
    if key in POSTURES:
        return key
    if key in POSTURE_SYN:
        return POSTURE_SYN[key]
    if re.search(r"\b(under (the |their |his |her |a )?(desks?|tables?|beds?)|take cover|duck(ed|ing)?|crouch|get down|hid(e|ing))\b", low):
        return "kneel"
    if re.search(r"\b(lie flat|lying flat|flat on (the|their|your) (ground|floor|stomach|face))\b", low):
        return "lie"
    for k, (_, words) in POSTURES.items():
        if re.search(words, low):
            return k
    for k in POSTURES:
        if k in low:
            return k
    return ""


def light_of(text: str) -> str:
    low = str(text or "").lower()
    for k, pat in LIGHTS.items():
        if re.search(pat, low):
            return k
    for k in LIGHTS:
        if re.search(rf"\b{k}\b", low):                     # a word, not a substring ("FRIDAY" is not day light)
            return k
    return ""


NUM_WORDS = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
             "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
             "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "dozen": 12, "dozens": 24}
NUM_SCALE = {"hundred": 100, "hundreds": 200, "thousand": 1000, "thousands": 2000, "million": 1000000,
             "millions": 2000000, "billion": 1000000000}


def number_of(text: str):
    """the first number a phrase says ('roughly a hundred men' -> 100, '1,500' -> 1500, 'forty-five' -> 45)"""
    low = str(text or "").lower().replace(",", "")
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*(hundred|thousand|million|billion)?\b", low)
    if m:
        v = float(m.group(1)) * (NUM_SCALE.get(m.group(2) or "", 1))
        return int(v) if v == int(v) else v
    ws = re.findall(r"[a-z]+", low.replace("-", " "))
    val, cur, got = 0, 0, False
    for w in ws:
        if w in NUM_WORDS and not (w in ("a", "an") and got):
            if w in ("a", "an"):
                cur = max(cur, 1)
                continue
            cur += NUM_WORDS[w]
            got = True
        elif w in NUM_SCALE and (got or cur):
            cur = max(cur, 1) * NUM_SCALE[w]
            val += cur
            cur = 0
            got = True
        elif got:
            break
        else:
            cur = 0
    total = val + (cur if got else 0)
    return total if got and total > 0 else None


# ── the time of each must ──────────────────────────────────────────────────────────────────────────────────────────
def sentences_of(m: dict) -> list:
    """[(t0, t1, text)] the sentences inside a moment from its word clock (ends on . ! ? …); a sentence runs from its
    first word to the next sentence's first word (the moment's edges at the ends)"""
    ws = [(str(w[0]), _num(w[1], 0.0)) for w in m.get("words") or [] if isinstance(w, (list, tuple)) and len(w) >= 2]
    t0, t1 = _num(m.get("t0"), 0.0), _num(m.get("t1"), 0.0)
    if not ws:
        return [(t0, t1, str(m.get("text") or ""))]
    groups, cur = [], []
    for i, (w, _a) in enumerate(ws):
        cur.append(i)
        if re.search(r"[.!?…][\"'”’)\]]*$", w):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    out = []
    for k, idx in enumerate(groups):
        a = ws[idx[0]][1] if k else t0
        b = ws[groups[k + 1][0]][1] if k + 1 < len(groups) else t1
        out.append((round(a, 2), round(b, 2), " ".join(ws[i][0] for i in idx)))
    return out


def _flat(m: dict) -> tuple:
    """the moment's words as stemmed tokens -> (tokens, [word index of each token], [(word, start)])"""
    ws = [(str(w[0]), _num(w[1], 0.0)) for w in m.get("words") or [] if isinstance(w, (list, tuple)) and len(w) >= 2]
    toks, idx = [], []
    for i, (w, _a) in enumerate(ws):
        for t in _toks(w):
            toks.append(t)
            idx.append(i)
    return toks, idx, ws


def locate_phrase(m: dict, phrase: str, near: float = None):
    """(w0, w1) of the words of a phrase inside a moment (fuzzy: the best-matching run of its tokens), or None"""
    toks, idx, ws = _flat(m)
    tgt = _toks(phrase)
    if not toks or not tgt or not ws:
        return None
    n = len(tgt)
    best, bi, bl = 0.0, -1, n
    for L in {max(1, n - 1), n, n + 1}:
        for i in range(0, max(1, len(toks) - L + 1)):
            r = difflib.SequenceMatcher(None, tgt, toks[i:i + L]).ratio()
            if near is not None:
                r -= 0.02 * abs(ws[idx[i]][1] - near) / 10.0
            if r > best + 1e-9:
                best, bi, bl = r, i, L
    if best < 0.5 or bi < 0:
        return None
    a = ws[idx[bi]][1]
    last = idx[min(len(idx) - 1, bi + bl - 1)]
    b = ws[last + 1][1] if last + 1 < len(ws) else max(a + 0.5, _num(m.get("t1"), a + 0.5))
    return round(a, 2), round(max(a + 0.3, b), 2)


def _sent_index(sents: list, t: float) -> int:
    for k, (a, b, _x) in enumerate(sents):
        if a - 0.01 <= t < b - 0.01:
            return k
    return len(sents) - 1 if sents and t >= sents[-1][0] else 0


def locate_musts(m: dict) -> None:
    """every must of a moment gets its words' times (w0, w1), its sentence window (t0, t1) and its WINDOW (a, b): the
    slot for things cut to at their words, the sentence for conditions — the checks allow MUST_TOL around it"""
    sents = sentences_of(m)
    for x in m.get("musts") or []:
        ph = x.get("words") or x.get("text") or ""
        got = locate_phrase(m, ph, near=_num(x.get("t"), None) if x.get("t") is not None else None)
        if not got and x.get("text") and x.get("words"):
            got = locate_phrase(m, x["text"])
        if not got:
            for c in _canon(f"{x.get('text', '')} {x.get('words', '')}") or []:
                for a in THINGS[c]["aka"]:
                    got = locate_phrase(m, a)
                    if got:
                        break
                if got:
                    break
        if got:
            x["w0"], x["w1"] = got
            x.pop("unlocated", None)
        else:
            x["w0"] = round(_num(x.get("t"), _num(m.get("t0"), 0.0)), 2)
            x["w1"] = round(x["w0"] + 1.0, 2)
            x["unlocated"] = True
        k = _sent_index(sents, x["w0"])
        x["sent"] = k
        x["t0"], x["t1"] = sents[k][0], sents[k][1]
    by_sent = {}
    for x in m.get("musts") or []:
        if x.get("skip"):
            continue
        if x["type"] in SENTENCE_TYPES:
            x["a"], x["b"] = x["t0"], x["t1"]                  # a condition or a place holds over its sentence
        else:
            by_sent.setdefault(x["sent"], []).append(x)
    for k, grp in by_sent.items():
        grp.sort(key=lambda y: (y["w0"], y["id"]))
        # things named in the same breath share a slot (a flashlight AND a handgun: one insert may hold both)
        starts = sorted({round(y["w0"], 1) for y in grp})
        s0, s1 = sents[k][0], sents[k][1]
        for y in grp:
            j = starts.index(round(y["w0"], 1))
            y["a"] = s0 if j == 0 else round(max(s0, y["w0"] - MUST_TOL), 2)
            y["b"] = s1 if j == len(starts) - 1 else round(min(s1, starts[j + 1] + MUST_TOL), 2)


# ── the floor: musts found without a call ─────────────────────────────────────────────────────────────────────────
# D2: the writer's text / graphic devices ("a stamp: 24 KM", "SIZE LADDER rung 8", "a counter: 48 TONNES / DAY", "the
# SURVIVED clock") compete with the one-text-per-10-s rule and the 3D's own devices: a soft must the review judges by
# eye, never a hard fail (they made 5 of the 8 failing musts of the section-11 dry run)
TEXT_DEVICE = re.compile(r"^\s*(?:an?\s+|the\s+)?(?:stamps?|labels?|captions?|title card|lower[- ]third|readouts?|counters?|"
                         r"hud|size ladder|ladder rung|rungs?|verdict board|board|cards?|arrival timeline|timeline|"
                         r"survived|chyron|text|on-screen text|number)\b", re.I)
WORLD_FEATURE_WORDS = ("crater", "lake", "river", "valley", "ridge", "cliff", "road", "canyon", "basin", "coast", "shore",
                       "beach", "hill", "mountain")


def floor_musts(m: dict) -> list:
    """the musts a moment gets even if the director forgets them: the script's beats (m["beats"], from beats.md) and
    the lexicon's unmistakable things, postures and darkness in its words (ids f1.., b1..)"""
    out = []
    for i, bt in enumerate(m.get("beats") or []):
        if not isinstance(bt, dict) or not str(bt.get("text") or "").strip():
            continue
        txt = str(bt["text"]).strip()
        c = _canon(txt)
        typ = must_type(bt.get("type")) if bt.get("type") else (
            "posture" if posture_of(txt) and not c else "light" if light_of(txt) and not c else
            THINGS[c[0]]["type"] if c else "object")
        out.append({"id": str(bt.get("id") or f"b{i + 1}"), "type": typ, "text": txt[:120],
                    "words": str(bt.get("words") or txt)[:200], "src": "script",
                    **({"soft": True} if TEXT_DEVICE.search(txt) else {}),
                    **({"t": bt["t"]} if isinstance(bt.get("t"), (int, float)) else {})})
    text = " ".join(str(w[0]) for w in m.get("words") or []) or str(m.get("text") or "")
    low = text.lower()
    k = 0
    seen = set()
    for c, d in THINGS.items():
        if not d.get("floor"):
            continue
        for mm in re.finditer(rf"\b({d['floor']})\b", low):
            if c in seen:
                break
            orig = text[mm.start():mm.end()]
            before = text[:mm.start()].rstrip()
            if orig[:1].isupper() and before and not re.search(r"[.!?;\"“]$", before):
                continue                                        # a name or a title ('Tunnel Rat'), not the thing
            seen.add(c)
            k += 1
            out.append({"id": f"f{k}", "type": d["type"], "text": mm.group(0), "words": mm.group(0), "src": "auto"})
    for p in POSTURE_FLOOR:
        mm = re.search(POSTURES[p][1], low)
        if mm:
            k += 1
            out.append({"id": f"f{k}", "type": "posture", "text": mm.group(0), "words": mm.group(0), "posture": p,
                        "src": "auto"})
    for lt in LIGHT_FLOOR:
        mm = re.search(LIGHTS[lt], low)
        if mm:
            k += 1
            out.append({"id": f"f{k}", "type": "light", "text": mm.group(0), "words": mm.group(0), "light": lt,
                        "src": "auto"})
    return out


def _same_must(a: dict, b: dict) -> bool:
    """two musts name the same thing (the floor's 'flashlight' and the director's 'a lit flashlight in his fist')"""
    if a.get("type") in COND_TYPES or b.get("type") in COND_TYPES:
        if a.get("type") != b.get("type"):
            return False
        if a["type"] == "posture":
            return (a.get("posture") or posture_of(a.get("text"))) == (b.get("posture") or posture_of(b.get("text")))
        return (a.get("light") or light_of(a.get("text"))) == (b.get("light") or light_of(b.get("text")))
    ca, cb = set(_canon(f"{a.get('text', '')} {a.get('words', '')}")), set(_canon(f"{b.get('text', '')} {b.get('words', '')}"))
    if ca and cb:
        return bool(ca & cb)
    ha, hb = _head(a.get("text")), _head(b.get("text"))
    if ha and hb and (ha == hb or _has(_tstr(b.get("text"), b.get("words")), ha) or _has(_tstr(a.get("text"), a.get("words")), hb)):
        return True
    return difflib.SequenceMatcher(None, _toks(a.get("text")), _toks(b.get("text"))).ratio() >= 0.7


def clean_musts(raw, m: dict, warn: list) -> list:
    """the director's musts of one moment + its floor -> clean musts with types, ids and times. A floor must the
    director did not list is added (it keeps the floor's id); a floor must the director skipped with a reason is
    dropped only if the lexicon found it (a beat of the script is never dropped)"""
    out, ids = [], set()
    for i, x in enumerate(raw or []):
        if not isinstance(x, dict):
            continue
        y = {k: v for k, v in x.items() if k in ("id", "type", "text", "words", "kind", "show", "who", "posture", "light",
                                                  "source", "parts", "rel", "n", "act", "t", "skip", "src", "why", "soft")}
        y["id"] = re.sub(r"[^A-Za-z0-9_]", "", str(y.get("id") or f"k{i + 1}"))[:12] or f"k{i + 1}"
        if y["id"] in ids:
            y["id"] = f"{y['id']}_{i}"
        ids.add(y["id"])
        y["type"] = must_type(y.get("type"))
        y["text"] = str(y.get("text") or y.get("words") or "")[:120]
        if not y["text"] and not y.get("skip"):
            continue
        if y["type"] == "posture":
            pg = str(y.get("posture") or "").strip().lower()
            y["posture"] = (pg if pg in POSTURES else POSTURE_SYN.get(pg.replace(" ", "_")) or posture_of(pg)
                            or posture_of(f"{y['text']} {y.get('words', '')}") or pg)
        if y["type"] == "light":
            y["light"] = str(y.get("light") or light_of(f"{y['text']} {y.get('words', '')}") or "")
        if y["type"] == "count" and y.get("n") is None:
            y["n"] = number_of(f"{y.get('words', '')} {y['text']}")
        out.append(y)
    for f in floor_musts(m):
        same = next((y for y in out if y["id"] == f["id"]), None) or next((y for y in out if _same_must(y, f)), None)
        if same is not None:
            if same.get("skip") and f["src"] == "script":
                same.pop("skip", None)
                warn.append(f"moment {m.get('id')}: the script's must '{f['text']}' cannot be skipped — kept")
            same.setdefault("src", f["src"])
            if f.get("soft"):
                same["soft"] = True
            continue
        if f["id"] in ids:
            f["id"] = f"{f['id']}x"
        ids.add(f["id"])
        out.append(dict(f, added=True))
        warn.append(f"moment {m.get('id')}: must {f['id']} '{f['text']}' added ({'the script' if f['src'] == 'script' else 'the words name it'}"
                    f"; the director did not list it)")
    keep = []
    for y in out:
        if y.get("skip"):
            if y.get("src") == "script":
                y.pop("skip", None)
            else:
                warn.append(f"moment {m.get('id')}: must {y['id']} '{y.get('text')}' skipped — {str(y.get('skip'))[:80]}")
                continue
        keep.append(y)
    m["musts"] = keep
    locate_musts(m)
    return keep


# ── what is in a shot ─────────────────────────────────────────────────────────────────────────────────────────────
_KID = {}


def _kind_identity(catalog: dict, kind: str) -> tuple:
    """(strong, weak) token strings of a kind: its name + tags (what it IS) / its description (what it has)"""
    key = (id(catalog), kind)
    if key not in _KID:
        v = _kinds(catalog or {}).get(kind) or {}
        v = v if isinstance(v, dict) else {}
        tags = " ".join(str(t) for t in v.get("tags") or [])
        strong = _tstr(kind.replace(".", " ").replace("_", " "), tags)
        weak = _tstr(v.get("desc", ""))
        if kind.startswith(("figure.", "cast", "crowd.")) or kind == "cast":
            strong += BODY
        if kind.startswith(("vehicle.", "aircraft.", "ship.")) and "war" in tags.split():
            strong += " force army troop military convoy "        # 'Allied forces pushing through': their trucks
            if any(p in kind for p in PEOPLE_KITS):
                strong += " soldier troop force army infantry "
        _KID[key] = (strong, weak)
    return _KID[key]


def prop_builder(catalog: dict) -> str:
    """the engine's generic prop builder kind (a primitive recipe for anything the catalog lacks), or ''"""
    kinds = usable_kinds(catalog or {})
    for n in PROP_BUILDERS:
        if n in kinds:
            return n
    for k, v in kinds.items():
        tags = [str(t).lower() for t in (v.get("tags") or [])] if isinstance(v, dict) else []
        if "builder" in tags or "recipe" in tags or "primitives" in tags:
            return k
    return ""


def _vals(x: dict, keys) -> list:
    out = []
    for k in keys:
        v = x.get(k) if isinstance(x, dict) else None
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, (list, tuple)):
            out += [str(i) for i in v if isinstance(i, (str, int, float))]
            out += [str(i.get("name") or i.get("what") or i.get("kind") or "") for i in v if isinstance(i, dict)]
    return out


def shot_things(s: dict, board: dict, catalog: dict) -> list:
    """everything a shot holds, each with what it IS (strong words) and what it has (weak words): objects, structures,
    groups, the cast (their CastDef and scene accessories), the world, the labels"""
    castdefs = {str(c.get("id")): c for c in (board or {}).get("cast") or [] if isinstance(c, dict)}
    builder = prop_builder(catalog)
    out = []
    for sec in ("objects", "structures", "groups"):
        for i, it in enumerate(s.get(sec) or []):
            if not isinstance(it, dict):
                continue
            k = str(it.get("kind") or "")
            st, wk = _kind_identity(catalog, k)
            prm = it.get("params") if isinstance(it.get("params"), dict) else {}
            own = _tstr(*(_vals(it, NAMING_KEYS) + _vals(prm, NAMING_KEYS)))
            if builder and k == builder:
                st, wk = " prop ", "  "                         # the builder IS only what its name / preset says
            if k.startswith("archive.") or k == "figure.bust":  # v3: real photos / film of a person or a place
                subs = [x for x in (it.get("items") or []) if isinstance(x, dict)] + [it]
                own += _tstr(*[str(x.get(f)) for x in subs for f in ("label", "label2", "title", "text", "photo", "src",
                                                                       "caption", "name", "ref", "kit") if x.get(f)])
                own += " photograph photo portrait print film footage document dossier " if k.startswith("archive.") else ""
            out.append({"ref": f"{sec}:{i}", "kind": k, "strong": st + own, "weak": wk + _tstr(*(_vals(it, WEAK_KEYS) + _vals(prm, WEAK_KEYS))),
                        "builder": bool(builder) and k == builder, "own": own, "item": it, "sec": sec,
                        "figure": k.startswith(("figure.", "crowd.")) or sec == "groups"})
    for i, c in enumerate(s.get("cast") or []):
        if not isinstance(c, dict):
            continue
        cd = castdefs.get(str(c.get("ref"))) or {}
        acc = _vals(cd, ("accessories", "props", "holds", "hold", "carry")) + _vals(c, ("accessories", "props", "holds", "hold", "carry", "prop", "item"))
        acc += KIT_CARRIES.get(str(cd.get("kit") or "").lower(), [])
        out.append({"ref": f"ref:{c.get('ref')}", "kind": "cast", "strong": _tstr(*acc) + BODY
                    + (" soldier troop force army infantry " if any(p in str(cd.get("kit", "")) for p in PEOPLE_KITS) else ""),
                    "weak": _tstr(cd.get("kit", ""), cd.get("headwear", ""), cd.get("name", ""), cd.get("signature", ""),
                                  cd.get("role", ""), c.get("ref", "")),
                    "acc": _tstr(*acc), "acc_list": [str(a) for a in acc], "item": c, "sec": "cast", "figure": True,
                    "builder": False, "own": ""})
    w = s.get("world") or {}
    feats = " ".join(str(f.get("type", "")) for f in w.get("features") or [] if isinstance(f, dict))
    out.append({"ref": "world", "kind": "world", "strong": _tstr(str(w.get("biome", "")).replace("_", " "), feats),
                "weak": "  ", "item": w, "sec": "world", "figure": False, "builder": False, "own": ""})
    film = (board or {}).get("look") in FILM_LOOKS               # FILM: a strip's second line counts too (text2)
    for i, lb in enumerate(s.get("labels") or []):
        if isinstance(lb, dict):
            t2 = str(lb.get("text2") or "") if film else ""
            out.append({"ref": f"labels:{i}", "kind": "label", "strong": _tstr(lb.get("text", ""), lb.get("sub", ""), *([t2] if t2 else [])),
                        "raw": f"{lb.get('text', '')} {lb.get('sub', '')}" + (f" {t2}" if t2 else ""), "weak": "  ", "item": lb, "sec": "labels",
                        "figure": False, "builder": False, "label": True, "own": "", **({"film": True} if film else {})})
    return out


def _terms_of(text: str) -> tuple:
    """(canonicals, [head noun]) of a must's name"""
    c = _canon(text)
    return c, ([] if c else [h for h in [_head(text)] if h])


def _match_thing(th: dict, canon: str = None, head: str = None, allow_label: bool = False,
                 allow_world: bool = False) -> str:
    """'strong' / 'weak' / '' — does this thing BE the canonical (or the head noun)?"""
    if th.get("label") and not allow_label:
        return ""
    if th["sec"] == "world" and not allow_world:
        return ""
    if canon:
        d = THINGS.get(canon) or {}
        if canon == "people":
            return "strong" if (th.get("figure") or _hits(th["strong"], ("force", "army", "troop"))) else ""
        if _hits(th["strong"], d.get("aka") or []):
            return "strong"
        if _hits(th["weak"], [a for a in d.get("aka") or [] if len(_toks(a)) > 1 or len(a) > 4]):
            return "weak"
        return ""
    if head:
        if _has(th["strong"], head):
            return "strong"
        if _has(th["weak"], head):
            return "weak"
    return ""


def _lookalike(th: dict, canon: str) -> str:
    """the lookalike name this thing carries in place of the canonical (a lantern for a flashlight), or ''"""
    d = THINGS.get(canon) or {}
    if not d.get("not") or th.get("label") or th["sec"] == "world":
        return ""
    if _hits(th["strong"], d.get("aka") or []):
        return ""
    got = _hits(th.get("acc") or th["strong"], d["not"])
    if th["sec"] == "cast" and not th.get("acc"):
        return ""
    return got[0] if got else ""


def _need(x: dict) -> float:
    slot = max(0.0, _num(x.get("b"), 0) - _num(x.get("a"), 0))
    if x["type"] in THING_TYPES:
        return round(max(1.0, min(THING_MIN_S, 0.5 * slot)), 2)
    return round(max(0.8, min(PLACE_MIN_S, 0.5 * slot)), 2)


def _shows(s: dict, mid, xid: str) -> bool:
    got = s.get("shows") or []
    got = [got] if isinstance(got, str) else got
    for g in got:
        g = str(g).strip()
        if g == xid or g.split(":")[-1] == xid or g == f"m{mid}:{xid}" or g == f"{mid}:{xid}":
            return True
    return False


def _figures_actions(s: dict, who: str = None) -> list:
    """[(ref, [actions over the shot])] of the people a posture must is about: `who` if given, else the camera's
    target person, else every cast figure (groups when there is no cast)"""
    cast = [c for c in s.get("cast") or [] if isinstance(c, dict)]
    tg = str((s.get("camera") or {}).get("target") or "")
    who = str(who or "").replace("ref:", "").strip()
    grp = [(f"groups:{i}", [str(g.get("action") or "idle")] + [str(y.get("action")) for y in g.get("actions") or []
                                                              if isinstance(y, dict) and y.get("action")])
           for i, g in enumerate(s.get("groups") or []) if isinstance(g, dict)]
    if who and (who.startswith(("groups", "figure.", "crowd.")) or re.search(
            r"\b(children|kids|class|pupils|students|crowd|people|men|women|soldiers|troops|everyone|they|workers|"
            r"passengers|villagers|group|crew)\b", who.lower())):
        return grp or [(f"ref:{c.get('ref')}", [str(c.get("action") or "stand")]) for c in cast]
    if who and who not in ("hero", "all"):
        return [(f"ref:{c.get('ref')}", [str(a) for a in [c.get("action") or "stand"] + [y.get("action") for y in c.get("actions") or [] if isinstance(y, dict)] if a])
                for c in cast if str(c.get("ref")) == who]       # the posture is about him: other people may stand
    pick = [c for c in cast if f"ref:{c.get('ref')}" == tg] if tg.startswith("ref:") else []
    if not pick:
        pick = cast
    out = []
    for c in pick:
        acts = [c.get("action") or "stand"] + [a.get("action") for a in c.get("actions") or [] if isinstance(a, dict)]
        out.append((f"ref:{c.get('ref')}", [str(a) for a in acts if a]))
    if not out:
        for i, g in enumerate(s.get("groups") or []):
            if isinstance(g, dict):
                out.append((f"groups:{i}", [str(g.get("action") or "idle")]))
    return out


def _pclass(action: str) -> set:
    """every posture class an engine action plays ('prone' is both a crawl and lying down)"""
    a = str(action or "").lower()
    return {k for k, (acts, _w) in POSTURES.items() if re.search(acts, a)}


def _tall_passage(things: list) -> str:
    """a passage in the shot tall enough to walk in (its height param), or ''"""
    for th in things:
        if th["sec"] not in ("objects", "structures") or not _hits(th["strong"], ("tunnel", "passage", "crawlspace", "corridor", "shaft")):
            continue
        it = th["item"]
        prm = it.get("params") if isinstance(it.get("params"), dict) else {}
        for k in ("height", "h", "clearance", "ceiling"):
            v = it.get(k, prm.get(k))
            if isinstance(v, (int, float)) and v > CRAWL_MAX_H:
                return f"{th['ref']} ({th['kind']}) is {v:g} m high"
    return ""


def _is_enclosed(s: dict, things: list) -> bool:
    return _interior(s) or any(th["sec"] in ("objects", "structures") and _hits(th["strong"], ENCLOSED) for th in things)


def _practicals(things: list, source_canon: str = None) -> list:
    out = []
    for th in things:
        if th.get("label") or th["sec"] == "world":
            continue
        if th["sec"] == "cast":                                 # each thing he carries on its own: a lantern AND a flashlight
            for a in th.get("acc_list") or []:
                ha = _tstr(a)
                g = _hits(ha, PRACTICALS)
                if g and not _hits(ha, THINGS["flashlight"]["aka"]):
                    out.append(f"{th['ref']} carries a {a}")
            continue
        if source_canon and _match_thing(th, source_canon) == "strong":
            continue
        hay = th["strong"]
        got = _hits(hay or "  ", PRACTICALS)
        if got and not _hits(hay or "  ", THINGS["flashlight"]["aka"]):
            out.append(f"{th['ref']} ({got[0]})")
        it = th.get("item") or {}
        prm = it.get("params") if isinstance(it.get("params"), dict) else {}
        for k in ("lit", "lights", "lamps", "lighting"):
            v = it.get(k, prm.get(k))
            if th["sec"] in ("objects", "structures") and _hits(th["strong"], ENCLOSED) and (v is True or v == "on" or (isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0)):
                out.append(f"{th['ref']} ({k} on)")
    return out


def _section_view(things: list) -> str:
    for th in things:
        if th.get("label") or th["sec"] == "world":
            continue
        if _hits(th["strong"], SECTION_VIEW):
            return th["ref"]
        it = th.get("item") or {}
        prm = it.get("params") if isinstance(it.get("params"), dict) else {}
        for k in SECTION_KEYS:
            v = it.get(k, prm.get(k))
            if v not in (None, False, 0, "", "none", "off"):
                return th["ref"]
    return ""


def _looks_down(s: dict) -> bool:
    cam = s.get("camera") or {}
    if cam.get("move") == "flyover_high":
        return True
    if cam.get("move") != "keys":
        return False
    for t, k in _keys_sorted(cam, _num(s.get("dur"), 3.0)):
        pos, look, _fov = _key_cam(k, s, cam, t)
        dx, dy, dz = look[0] - pos[0], look[1] - pos[1], look[2] - pos[2]
        horiz = math.hypot(dx, dz)
        if horiz < 1e-6 or math.degrees(math.atan2(-dy, horiz)) > 65:
            return True
    return False


def _content(x: dict, s: dict, things: list, catalog: dict, builder: str) -> tuple:
    """does shot s hold must x? -> (status, detail): 'ok' | 'weak' (by a description only) | 'lookalike' | 'wrong_kind'
    | 'need_builder' | 'missing' | 'contradiction'"""
    typ = x["type"]
    text = f"{x.get('text', '')}"
    if str(x.get("kind") or "").startswith("label") and typ != "posture":
        # FILM boards (NOCTURNE): a date, a time, a count, a name or a place the director TYPES on a strip is shown by the
        # strip — its digits ("7:02") or one of its words (5-letter prefix: "Calif." = California) on a typed label
        film_labels = [th for th in things if th.get("label") and th.get("film")]
        if film_labels:
            raw = " ".join(str(th.get("raw") or "") for th in film_labels).lower()
            nums = re.findall(r"\d+(?:[:.,]\d+)*", text)
            words = [w for w in re.findall(r"[^\W\d_]{4,}", text.lower()) if w not in _STOP]
            if any(n in raw for n in nums) or any(w[:5] in raw for w in words):
                return "ok", f"typed on {film_labels[0]['ref']} (a strip)"
    if typ == "posture":
        want = x.get("posture") or posture_of(text)
        figs = _figures_actions(s, x.get("who"))
        if not figs:
            return "missing", "nobody in the shot"
        good, bad = [], []
        for ref, acts in figs:
            cls = [_pclass(a) for a in acts]
            if want and any(want in c for c in cls):
                good.append(ref)
            clash = [a for a, c in zip(acts, cls) if c and want not in c and c & set(POSTURE_CLASH.get(want, ()))]
            if clash:
                bad.append(f"{ref} {', '.join(dict.fromkeys(clash))}")
        tall = _tall_passage(things) if want == "crawl" else ""
        if bad and not good:
            return "contradiction", f"{'; '.join(bad)} (the words: {want})"
        if good and tall:
            return "contradiction", f"crawling in a passage too tall for it: {tall} (a crawlspace is ~0.8 m)"
        if bad:
            return "contradiction", f"{'; '.join(bad)} while the words say {want}"
        return ("ok", ", ".join(good)) if good else ("missing", f"no figure {want}s (actions: " +
                                                     "; ".join(f"{r} {', '.join(a)}" for r, a in figs) + ")")
    if typ == "light":
        want = x.get("light") or light_of(text)
        look = s.get("look") or {}
        tm = str(look.get("time") or "")
        src = _canon(str(x.get("source") or ""))
        src = src[0] if src else None
        enclosed = _is_enclosed(s, things)
        pitch = str(look.get("dark") or "").lower() in ("pitch", "true", "1") or bool(look.get("pitch_dark"))
        lit_set = [th["ref"] for th in things if th["sec"] in ("objects", "structures") and _hits(th["strong"], ENCLOSED)
                   and (th.get("item") or {}).get("dark") is False]
        if want == "dark":
            why = []
            if tm in DAYLIT and not enclosed and not pitch:
                why.append(f"a {tm} exterior")
            if lit_set:
                why.append(f"{', '.join(lit_set)} lit on purpose (dark: false)")
            pr = _practicals(things, src)
            if pr:
                why.append("practical light " + ", ".join(pr[:3]))
            if _num(look.get("exposure"), 1.0) > 1.6:
                why.append(f"exposure {_num(look.get('exposure'), 1.0):.1f} washes the dark out")
            if why:
                return "contradiction", "; ".join(why) + " — the words say pitch dark"
            if src and not any(_match_thing(th, src) == "strong" for th in things):
                return "contradiction", f"no {src} in the shot: in the dark only the {src} lights it"
            return ("ok", "dark") if (enclosed or tm == "night" or pitch) else ("missing", "not dark (no night, no enclosed set, no look.dark pitch)")
        if want in ("night", "dawn", "dusk", "day"):
            ok = {"night": ("night",), "dawn": ("dawn", "golden"), "dusk": ("dusk", "golden"),
                  "day": ("morning", "noon", "afternoon", "golden", "overcast")}[want]
            if _interior(s) or not tm:
                return "ok", "interior" if _interior(s) else "no time set"
            if tm in ok:
                return "ok", tm
            if want == "night" and tm in DAYLIT or want != "night" and tm == "night":
                return "contradiction", f"look.time {tm} while the words say {want}"
            return "missing", f"look.time {tm}"
        if want == "fire":
            fire = [th["ref"] for th in things if _hits(th["strong"], ("fire", "flame", "wildfire", "burning", "ember", "blaze"))]
            if fire or _num((s.get("weather") or {}).get("embers"), 0) > 0:
                return "ok", ", ".join(fire) or "embers"
            return "missing", "no fire in the shot"
        return "ok", "no light class"
    if typ == "count":
        n = x.get("n")
        if not isinstance(n, (int, float)) or n <= 0:
            return "ok", "no number"
        unit = re.search(r"\b(seconds?|minutes?|hours?|days?|years?|centur(y|ies)|metres?|meters?|kilometres?|kilometers?|km|"
                         r"miles?|feet|foot|tonnes?|tons?|kilos?|kg|pounds?|megatons?|kilotons?|degrees?|percent|%)\b",
                         f"{text} {x.get('words', '')}".lower())
        if unit:
            # a duration or a measure: a stamp with a number, a clock / timer, a scale comparison, or the size itself
            for th in things:
                raw = str(th.get("raw") or "")
                if th.get("label") and re.search(r"\d", raw):
                    return "ok", f"{th['ref']} says {raw.strip()[:30]}"
                if _hits(th["strong"], ("clock", "watch", "timer", "stopwatch", "scale", "comparison", "gauge", "thermometer")):
                    return "ok", f"{th['ref']} ({th['kind']})"
                it = th.get("item") or {}
                if any(isinstance(it.get(k2), (int, float)) for k2 in ("diameter", "size", "length", "width", "height", "radius")):
                    return "ok", f"{th['ref']} ({th['kind']} with its size)"
            return "unverified", f"'{text}' is a measure — a stamp with the number or a scale shot; the review checks it"
        nums = {int(n)} if n == int(n) else set()
        for th in things:
            if th.get("label"):
                raw = str(th.get("raw") or "").replace(",", "")
                ln = number_of(raw)
                if ln and abs(ln - n) <= 0.15 * n + 0.5:
                    return "ok", f"{th['ref']} says {raw.strip()[:30]}"
                if any(str(v) in raw for v in nums):
                    return "ok", f"{th['ref']} says {raw.strip()[:30]}"
        cnts = [int(_num((th["item"] or {}).get("count"), 0)) for th in things if th["sec"] == "groups"]
        if any(0.6 * n <= c <= 1.6 * n for c in cnts) or (n > 3000 and any(c >= 1000 for c in cnts)):
            return "ok", f"a group of {max(cnts)}"
        head = _head(text)
        same = [th for th in things if head and _match_thing(th, head=head) == "strong"]
        if n <= 12 and len(same) >= n:
            return "ok", f"{len(same)} x {head}"
        return "missing", f"nothing shows {n:g} (no label with the number, no group of ~{n:g})"
    if typ == "relation":
        parts = [p for p in (x.get("parts") or []) if str(p).strip()][:2]
        if len(parts) < 2:
            mm = re.split(VERTICAL + r"|\b(behind|beside|next to|in front of|inside|around|across)\b", text, maxsplit=1, flags=re.I)
            parts = [mm[0], mm[-1]] if len(mm) >= 3 else [text, text]
        found = []
        for p in parts:
            cs, hs = _terms_of(str(p))
            person = bool(re.search(r"\b(you|he|she|they|him|her|them|we|us|me|i|man|woman|people|teacher|child|children|"
                                    r"soldier|figure|person)\b", str(p).lower())) or \
                any(str(c.get("ref")) == str(p).replace("ref:", "").strip() for c in s.get("cast") or [] if isinstance(c, dict))
            hit = None
            for th in things:
                r = (th.get("figure") if person and not cs else
                     any(_match_thing(th, canon=c, allow_world=True) for c in cs) if cs else
                     any(_match_thing(th, head=h, allow_world=True) for h in hs))
                if r:
                    hit = th["ref"]
                    break
            found.append(hit)
        if not all(found):
            miss = [p for p, f in zip(parts, found) if not f]
            return ("missing" if not any(found) else "unreadable"), f"no {' / '.join(str(m) for m in miss)} in the shot"
        vertical = bool(re.search(VERTICAL, f"{x.get('rel', '')} {text} {x.get('words', '')}", re.I))
        if vertical and any(str(th.get("kind", "")).startswith(("aircraft.halifax", "para.", "sky.cloud_layer"))
                            for th in things):
            vertical = False                                    # v3: in the air "above / below" is the sky shot itself
        if vertical:
            sec = _section_view(things)
            if not sec:
                return "unreadable", "above/below needs a cutaway or cross-section (the ground cut open) — none in the shot"
            if _looks_down(s):
                return "unreadable", "the camera looks straight down: the layers stack out of sight"
        if scale_of(s) in ("close", "insert"):
            return "unreadable", f"a {scale_of(s)} shot cannot hold both parts"
        return "ok", f"{found[0]} + {found[1]}"
    # things: object, hazard, action, place
    cs, hs = _terms_of(text)
    if not cs and not hs:
        cs, hs = _terms_of(str(x.get("words") or ""))
    k = str(x.get("kind") or "")
    if typ == "action":
        hs = []                                                 # a verb phrase has no head noun: its actor / kind
        if not cs:
            if k and k in _kinds(catalog or {}):
                items = [th for th in things if th.get("kind") == k]
                if not items:
                    return "missing", f"no {k} in the shot (the actor of '{x.get('text')}')"
                act = str(x.get("act") or "")
                acts = (_kinds(catalog).get(k) or {}).get("actions") or []
                if act and act in acts:
                    it = items[0]["item"]
                    done = [it.get("action")] + [y.get("action") for y in it.get("actions") or [] if isinstance(y, dict)]
                    if act not in done:
                        return "missing", f"{items[0]['ref']} ({k}) is there but does not {act} (give it action '{act}')"
                return "ok", f"{items[0]['ref']} ({k})"
            return "ok", "an action: the review checks it"
    if not cs and not hs:
        return "ok", "nothing to match: the review checks it"
    if typ == "place" and not cs:
        # a named place ('Chelyabinsk, Russia', 'Binh Duong'): any of its words on a stamp or in a kind / the world
        names = [w for w in _toks(text) if w not in _STOP and len(w) > 2 and not w.isdigit()]
        for th in things:
            for w in names:
                r = _match_thing(th, head=w, allow_label=True, allow_world=True)
                if r == "strong":
                    return "ok", f"{w}: {th['ref']}"
        for th in things:
            for w in names:
                if _match_thing(th, head=w, allow_label=True, allow_world=True) == "weak":
                    return "weak", f"{w}: {th['ref']} ({th['kind']}, by its description)"
        return "missing", f"nothing names or shows {text} (a place stamp, or its kind)"
    allow_label = typ == "place"
    allow_world = typ == "place" or any(w in _toks(f"{x.get('text', '')}") for w in WORLD_FEATURE_WORDS)   # a crater carved in the world
    if not cs:
        # no lexicon thing (only the director's words): its chosen kind in the shot is trusted (the review checks it
        # by eye); else its head noun, else any of its words; never a wrong_kind verdict on synonyms
        if k and any(th.get("kind") == k for th in things) and not (builder and k == builder):
            return "ok", f"{k} (the kind chosen for it)"
        words_all = [w for w in _toks(text) if w not in _STOP and len(w) > 2 and not w.isdigit()]
        for th in things:
            if hs and _match_thing(th, head=hs[0], allow_label=allow_label, allow_world=allow_world) == "strong":
                return "ok", f"{hs[0]}: {th['ref']}"
        for th in things:
            if any(_match_thing(th, head=w, allow_label=allow_label, allow_world=allow_world) for w in words_all):
                return "weak", f"{th['ref']} ({th['kind']}) names part of '{text}'"
    missing, weak, looks, have = [], [], [], []
    for c in cs or [None]:
        best = ""
        who = None
        for th in things:
            r = _match_thing(th, canon=c, head=(None if c else (hs[0] if hs else None)),
                             allow_label=allow_label, allow_world=allow_world)
            if r == "strong":
                best, who = "strong", th
                break
            if r == "weak" and not best:
                best, who = "weak", th
        name = c or (hs[0] if hs else x.get("text"))
        if best == "strong":
            have.append(f"{name}: {who['ref']}")
        elif best == "weak":
            weak.append(f"{name}: {who['ref']} ({who['kind']}, by its description)")
        else:
            lk = [f"{th['ref']} ({th['kind']}: {_lookalike(th, c)})" for th in things if c and _lookalike(th, c)]
            (looks if lk else missing).append((name, lk))
    # the kind the director chose for it must BE it (judged in the shots that use it)
    if cs and k and k in _kinds(catalog or {}) and k != builder and k != "cast" and any(th.get("kind") == k for th in things):
        st, wk = _kind_identity(catalog, k)
        fake = {"strong": st, "weak": wk, "sec": "objects", "label": False}
        ok_kind = any(_match_thing(fake, canon=c) for c in cs) if cs else any(_match_thing(fake, head=h) for h in hs)
        if not ok_kind and (cs or hs):
            return "wrong_kind", f"{k} is not a {x.get('text')}"
    if looks:
        n, lk = looks[0]
        return "lookalike", f"{', '.join(lk[:2])} stands in for the {n}"
    if missing:
        n, _ = missing[0]
        known = False
        if n in THINGS:
            known = any(_match_thing({"strong": _kind_identity(catalog, kk)[0], "weak": "  ", "sec": "objects"}, canon=n)
                        for kk in usable_kinds(catalog or {}) if kk != builder)
        elif n:
            known = any(_has(_kind_identity(catalog, kk)[0], n) for kk in usable_kinds(catalog or {}) if kk != builder)
        builder_here = [th for th in things if th.get("builder")]
        if not known and not builder:
            return "unverified", f"no kind is a {n} and this engine has no prop builder — the review checks it by eye"
        if not cs:                                              # no lexicon thing, only a head noun
            if k and builder and k == builder and builder_here:
                return "weak", f"{builder_here[0]['ref']} ({builder}: '{builder_here[0].get('own', '').strip()}')"
            if not known and not k:
                return "unverified", f"no kind names '{n}' — the review checks it by eye"
        if not known and typ in ("object", "hazard") and not builder_here:
            return ("need_builder" if builder else "missing"), (
                f"nothing in the catalog is a {n}: build it with {builder} (COOKBOOK 8c)" if builder else
                f"no {n} in the shot and none in the catalog")
        return "missing", f"no {n} in the shot" + (" (" + "; ".join(have) + " are there)" if have else "")
    if weak and not have:
        return "weak", "; ".join(weak)
    return "ok", "; ".join(have + weak)


def must_checks(board: dict, catalog: dict = None) -> dict:
    """every must of the board against its shots -> {"musts": {key: verdict}, "scenes": {sid: [violations]},
    "moments": {mid: [violations]}, "shots": set(hard shot ids), "restructure": set(moment ids)}"""
    res = {"musts": {}, "scenes": {}, "moments": {}, "shots": set(), "restructure": set()}
    builder = prop_builder(catalog or {})
    for m in board.get("moments") or []:
        musts = [x for x in m.get("musts") or [] if isinstance(x, dict) and not x.get("skip")]
        if not musts:
            continue
        if any("a" not in x for x in musts):
            locate_musts(m)
        t = _num(m.get("t0"), 0.0)
        shots = []
        for s in m.get("scenes") or []:
            d = _num(s.get("dur"), 0.0)
            shots.append((s, t, t + d))
            t += d
        things = {s["id"]: shot_things(s, board, catalog) for s, _a, _b in shots}
        mid = m.get("id")
        for x in musts:
            key = f"{mid}:{x['id']}"
            a, b = _num(x.get("a"), _num(m.get("t0"), 0)), _num(x.get("b"), _num(m.get("t1"), 0))
            wa, wb = a - MUST_TOL, b + MUST_TOL
            need = _need(x)
            v = {"key": key, "id": x["id"], "type": x["type"], "text": x.get("text", ""), "words": x.get("words", ""),
                 "win": [round(a, 2), round(b, 2)], "need": need, "shots": [], "covered": 0.0, "codes": [], "why": [],
                 "src": x.get("src", "director")}
            per = []
            for s, sa, sb in shots:
                ov = max(0.0, min(sb, wb) - max(sa, wa))
                decl = _shows(s, mid, x["id"])
                if ov <= 0.05 and not decl:
                    continue
                st, det = _content(x, s, things[s["id"]], catalog, builder)
                per.append((s, sa, sb, ov, decl, st, det))
            # a thing only a kind's description has (the office "has" a window) counts half unless the shot claims it
            cov = sum(ov if (st == "ok" or (st == "weak" and decl)) else 0.5 * ov if st == "weak" else 0.0
                      for s, sa, sb, ov, decl, st, det in per)
            v["covered"] = round(cov, 2)
            v["shots"] = [s["id"] for s, sa, sb, ov, decl, st, det in per if st in ("ok", "weak") and ov > 0.05 and (decl or st == "ok")]
            codes = {}                                          # sid -> [(code, text)]

            def add(sid, code, txt):
                codes.setdefault(sid, []).append((code, txt))
                v["codes"].append(code)
                v["why"].append(f"{sid}: {txt}")
            wtxt = (', words "' + str(x.get('words'))[:50] + '"') if x.get('words') else ''
            label = f"{key} {x['type']} '{x.get('text', '')}' ({a:.1f}-{b:.1f} s{wtxt})"
            # contradictions: every shot in the window, conditions only
            if x["type"] in COND_TYPES:
                for s, sa, sb, ov, decl, st, det in per:
                    if st == "contradiction" and ov >= 0.5:
                        add(s["id"], "posture_contradiction" if x["type"] == "posture" else "light_contradiction",
                            f"{label}: {det}")
            # claimed but wrong
            for s, sa, sb, ov, decl, st, det in per:
                if x["type"] in COND_TYPES:
                    continue
                tgt = str((s.get("camera") or {}).get("target") or "")
                on_it = st == "lookalike" and tgt and tgt.split(".")[0] in det
                if st in ("lookalike", "wrong_kind", "need_builder") and (decl or (on_it and ov >= 0.5 * need)):
                    add(s["id"], "prop_substituted", f"{label}: {det}")
                elif x["type"] == "relation" and st == "unreadable" and decl:
                    add(s["id"], "relation_unreadable", f"{label}: {det}")
                elif decl and st == "missing":
                    add(s["id"], "beat_missing", f"{label}: the shot claims it but {det}")
                elif decl and st in ("ok", "weak") and ov < min(need, 0.5 * _num(s.get("dur"), 2.0)) - 0.05:
                    # soft: showing it early/late is only a problem where other words are spoken — those musts fail
                    res["scenes"].setdefault(s["id"], []).append(
                        f"beat_offsync: {label}: shown at {sa:.1f}-{sb:.1f} s, outside its words ({a:.1f}-{b:.1f} s "
                        f"± {MUST_TOL:g}) — move it to its words")
            unver = any(r[5] == "unverified" for r in per) and cov + 0.05 < need and not v["codes"]
            if unver:
                res["moments"].setdefault(mid, []).append(
                    f"must_unverified: {label} — no kind in the catalog names it; show it at its words and the review "
                    f"checks it by eye (build it with {builder or 'the prop builder'} and name it)")
                v["ok"] = None
                v["why"].append("by eye: no kind names it")
                res["musts"][key] = v
                continue
            if cov + 0.05 < need and not any(c in ("posture_contradiction", "light_contradiction") for c in v["codes"]):
                over = sorted(per, key=lambda r: -r[3])
                there = "; ".join(f"{s['id']} ({sa:.1f}-{sb:.1f} s: {det[:60]})" for s, sa, sb, ov, decl, st, det in over[:3] if ov > 0.05) \
                    or "no shot in the window"
                code = "relation_unreadable" if (x["type"] == "relation" and any(r[5] == "unreadable" for r in per)) else \
                    "light_contradiction" if x["type"] == "light" else "beat_missing"
                txt = (f"{label} is on screen {cov:.1f} s of the {need:.1f} s it needs inside its window — "
                       f"{'cut to it AT its words (a shot or a frame-filling insert of ' + ('>= %.1f s' % need) + ')' if x['type'] not in COND_TYPES else 'show it over its sentence'}; there now: {there}")
                res["moments"].setdefault(mid, []).append(f"{code}: {txt}")
                v["codes"].append(code)
                v["why"].append(txt)
                if code == "beat_missing":
                    res["restructure"].add(mid)
                tgt = [r[0]["id"] for r in over if r[3] > 0.05][:2]
                for sid in tgt:
                    codes.setdefault(sid, []).append((code, f"{label} is missing here ({cov:.1f}/{need:.1f} s) — "
                                                            f"make this shot show it, or split it"))
            if v["codes"] and (x.get("soft") or TEXT_DEVICE.search(str(x.get("text") or ""))):
                # a text / graphic device (D2): the review's eyes judge it — never a hard fail of a shot
                res["moments"][mid] = [ln for ln in res["moments"].get(mid, []) if key not in ln]
                if not res["moments"][mid]:
                    res["moments"].pop(mid, None)
                res["moments"].setdefault(mid, []).append(
                    f"must_unverified: {label} — a text / graphic device of the script (one text per ~10 s): show it where "
                    f"it earns its place; the review judges it")
                v["ok"], v["codes"] = None, []
                v["why"].append("by eye: a text / graphic device")
                res["musts"][key] = v
                continue
            for sid, lst in codes.items():
                for code, txt in lst:
                    res["scenes"].setdefault(sid, []).append(f"{code}: {txt}")
                    res["shots"].add(sid)
            v["ok"] = not v["codes"]
            v["codes"] = list(dict.fromkeys(v["codes"]))
            # the review SAW it in the frames (x["review"], a shot that is still there, in the window): a coverage
            # miss of the specs is overruled — never a lookalike, a posture or a light the specs contradict
            rv = x.get("review") or {}
            if not v["ok"] and rv.get("ok") is True and set(v["codes"]) <= {"beat_missing"} and \
                    any(s["id"] == rv.get("shot") and max(0.0, min(sb, wb) - max(sa, wa)) > 0.5 for s, sa, sb in shots):
                v["ok"], v["codes"] = True, []
                v["why"] = [f"the review saw it in {rv.get('shot')}"]
                for sid in list(codes):
                    res["scenes"][sid] = [ln for ln in res["scenes"].get(sid, []) if key not in ln]
                    if not res["scenes"][sid]:
                        res["scenes"].pop(sid, None)
                res["moments"][mid] = [ln for ln in res["moments"].get(mid, []) if key not in ln]
                if not res["moments"][mid]:
                    res["moments"].pop(mid, None)
            res["musts"][key] = v
        if not any("beat_missing" in (res["musts"].get(f"{mid}:{x['id']}") or {}).get("codes", []) for x in musts):
            res["restructure"].discard(mid)
    return res


def musts_text(board: dict, checks: dict = None, mids=None) -> str:
    """the musts of the moments, sentence by sentence, with the validator's verdict — for the review"""
    rows = []
    verdicts = (checks or {}).get("musts") or {}
    for m in board.get("moments") or []:
        if mids is not None and m.get("id") not in mids:
            continue
        musts = [x for x in m.get("musts") or [] if isinstance(x, dict) and not x.get("skip")]
        if not musts:
            continue
        sents = sentences_of(m)
        for k, (a, b, txt) in enumerate(sents):
            here = [x for x in musts if x.get("sent") == k]
            if not here:
                continue
            rows.append(f"moment {m['id']}, {a:.1f}-{b:.1f} s: \"{txt[:200]}\"")
            for x in sorted(here, key=lambda y: (y.get("w0", 0), y["id"])):
                v = verdicts.get(f"{m['id']}:{x['id']}") or {}
                bits = [f"  {m['id']}:{x['id']} {x['type']} '{x.get('text', '')}'",
                        f"window {_num(x.get('a'), a):.1f}-{_num(x.get('b'), b):.1f} s"]
                for key in ("posture", "light", "source", "kind", "who"):
                    if x.get(key):
                        bits.append(f"{key} {x[key]}")
                if x.get("parts"):
                    bits.append(f"parts {' / '.join(str(p) for p in x['parts'][:2])}")
                if x.get("show"):
                    bits.append(f"to show: {str(x['show'])[:110]}")
                if v:
                    bits.append(("OK in " + ", ".join(v.get("shots") or [])) if v.get("ok") else
                                "NO KIND NAMES IT — CHECK BY EYE" if v.get("ok") is None else
                                ("FAIL " + ", ".join(v.get("codes") or []) + ": " + " | ".join(str(w)[:140] for w in (v.get("why") or [])[:2])))
                rows.append(" — ".join(bits))
    return "\n".join(rows)


def musts_table(board: dict, checks: dict) -> list:
    """[(key, type, text, window, shots, verdict)] rows for a report"""
    out = []
    for m in board.get("moments") or []:
        for x in m.get("musts") or []:
            v = (checks.get("musts") or {}).get(f"{m['id']}:{x['id']}") or {}
            rv = x.get("review") or {}
            out.append({"key": f"{m['id']}:{x['id']}", "type": x.get("type"), "text": x.get("text"),
                        "src": x.get("src", "director"), "win": v.get("win"), "shots": v.get("shots"),
                        "check": "ok" if v.get("ok") else "by eye" if v.get("ok") is None else ",".join(v.get("codes") or []) or "?",
                        "review": ("ok" if rv.get("ok") else (rv.get("code") or "fail")) if rv else "",
                        "why": " | ".join(v.get("why") or [])[:300], "see": rv.get("see", "")})
    return out


def spec_hard(checks: dict) -> tuple:
    """(shot ids with a must hard fail, moment ids a must hard fail may restructure)"""
    shots = set()
    for sid, v in (checks.get("scenes") or {}).items():
        if any(str(x).split(":")[0] in SPEC_HARD for x in v):
            shots.add(sid)
    return shots, set(checks.get("restructure") or ())


# ── READABLE, REAL HEROES (D2, 30 Sep 2026) ─────────────────────────────────────────────────────────────────────────────
# Robin on the asteroid video: a kettle that was "a blue cylinder with a black ring", the meteorite / station as a black
# cube, the vapour as grey balls on a white ball, the trading post as a black box with a flame (cheap prop.build heroes);
# empty grass where the moldavite drops should be, a pale empty sky for "wider than the atmosphere is deep" (no subject).
#   cheap_hero   the shot's hero (its camera target, or the prop an insert shows) is a prop.build recipe that is not a
#                real object: fewer than HERO_MIN_PARTS part definitions, fewer than HERO_MIN_SHAPES shapes or
#                HERO_MIN_MATS materials, or a building / plume / landscape (> BUILD_MAX_M) made of a few primitives —
#                those have catalog kinds (landmark.*, town.*, fx.*, space.*). A named preset is detailed (fine).
#   no_subject   nothing but the ground, the sky or the sea is framed (no hero item at all), or the hero is so small for
#                its camera that it will be a speck (a 1 m prop under a drone move, a keys camera 60 m from a pebble).
#                threed.py adds the MEASURED no_subject from the preview stills (the target under 1 % of the frame).
HERO_MIN_PARTS = 8          # part definitions of a prop.build hero (counted into groups; copies add up to 4 each)
HERO_MIN_SHAPES = 3         # distinct shapes (box, cylinder, lathe, torus, tube...)
HERO_MIN_MATS = 2           # distinct materials / colours
BUILD_MAX_M = 6.0           # a recipe hero bigger than this is a building / plume / landscape: use the catalog
BUILD_BIG_PARTS = 16        # ...unless its recipe is really detailed
SPECK_M = 1.5               # a hero smaller than this under a far drone move reads as a speck
HERO_MIN_FRAC = 0.04        # a keys camera holds its (sized) hero at >= 4 % of the frame height at some key
FAR_MOVES = ("flyover_high", "crane_down", "reveal_rise", "fpv_flythrough", "fpv_dive", "orbit", "follow", "pull_back",
             "tracking_low")
SMALL_KINDS = {"detail.": 0.5, "prop.pistol": 0.25, "prop.grenade": 0.12, "prop.flashlight": 0.25, "prop.rifle": 1.0,
               "prop.instrument_tray": 0.6, "prop.sign": 1.2, "prop.tv": 0.7, "rock.rock": 0.8}
EMPTY_KINDS = ("marker.", "label", "space.starfield", "water.", "biome.", "world.")


def _pt(v, d=(0.0, 0.0, 0.0)) -> tuple:
    if isinstance(v, (list, tuple)) and len(v) >= 3:
        return tuple(_num(v[i], d[i]) for i in range(3))
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return (_num(v[0], d[0]), d[1], _num(v[1], d[2]))
    if isinstance(v, (int, float)):
        return (float(v),) * 3
    return tuple(d)


def recipe_stats(it: dict) -> dict:
    """a prop.build item's recipe: {preset, parts (definitions + copies, capped), shapes, mats, extent m (largest
    dimension, roughly), big} — enough to tell a real object from a primitive blob"""
    P = it.get("params") if isinstance(it.get("params"), dict) else {}
    parts = it.get("parts") if isinstance(it.get("parts"), list) else P.get("parts") if isinstance(P.get("parts"), list) else []
    preset = str(it.get("preset") or P.get("preset") or "")
    st = {"preset": preset, "parts": 0, "defs": 0, "shapes": set(), "mats": set(), "lo": [1e9] * 3, "hi": [-1e9] * 3}

    def grow(c, r):
        for i in range(3):
            st["lo"][i] = min(st["lo"][i], c[i] - r[i])
            st["hi"][i] = max(st["hi"][i], c[i] + r[i])

    def walk(lst, off, depth=0):
        for p in lst or []:
            if not isinstance(p, dict) or depth > 6:
                continue
            sh = str(p.get("shape") or "box").lower()
            pos = _pt(p.get("pos"))
            c = (off[0] + pos[0], off[1] + pos[1], off[2] + pos[2])
            if sh == "group":
                walk(p.get("parts"), c, depth + 1)
                continue
            copies = 1
            for key in ("repeat", "ring", "sphere"):
                if isinstance(p.get(key), dict):
                    copies *= max(1, int(_num(p[key].get("n"), 1)))
            if isinstance(p.get("grid"), dict):
                n = p["grid"].get("n")
                copies *= max(1, int(_num(n[0], 1)) * int(_num(n[-1], 1))) if isinstance(n, list) and n else 1
            st["defs"] += 1
            st["parts"] += 1 + min(4, copies - 1)
            st["shapes"].add(sh)
            st["mats"].add(f"{p.get('mat') or ''}|{str(p.get('color') or '').lower()}")
            sc = _pt(p.get("scale"), (1.0, 1.0, 1.0))
            if sh == "box":
                s3 = _pt(p.get("size"), (0.1, 0.1, 0.1))
                r = (s3[0] / 2 * sc[0], s3[1] / 2 * sc[1], s3[2] / 2 * sc[2])
            elif sh in ("plane",):
                s2 = p.get("size") if isinstance(p.get("size"), list) else [0.1, 0.1]
                r = (_num(s2[0], 0.1) / 2, _num(s2[-1], 0.1) / 2, 0.01)
            elif isinstance(p.get("from"), list) and isinstance(p.get("to"), list):
                a, b = _pt(p["from"]), _pt(p["to"])
                ctr = tuple((a[i] + b[i]) / 2 for i in range(3))
                c = (c[0] + ctr[0], c[1] + ctr[1], c[2] + ctr[2])          # from / to are in the part's frame
                rr = _num(p.get("r") if not isinstance(p.get("r"), list) else max(p["r"]), 0.02)
                r = tuple(abs(a[i] - b[i]) / 2 + rr for i in range(3))
            elif sh in ("lathe", "tube", "extrude", "rope") and isinstance(p.get("points") or p.get("outline"), list):
                pts = [q for q in (p.get("points") or p.get("outline")) if isinstance(q, (list, tuple)) and len(q) >= 2]
                m = max([abs(_num(q[0], 0)) for q in pts] + [abs(_num(q[1], 0)) for q in pts] + [0.05])
                r = (m, m, m)
            else:
                rv = p.get("r")
                rr = max(_num(x, 0.05) for x in rv) if isinstance(rv, list) and rv else _num(rv, 0.05)
                rr += _num(p.get("tube"), 0)
                hh = _num(p.get("h"), 2 * rr) / 2
                r = (rr * sc[0], max(rr, hh) * sc[1], rr * sc[2])
            for key in ("repeat", "grid"):
                q = p.get(key) if isinstance(p.get(key), dict) else None
                if q and isinstance(q.get("step"), list):
                    stp = _pt(q["step"]) if len(q["step"]) != 2 else (_num(q["step"][0], 0), 0.0, _num(q["step"][-1], 0))
                    n = int(_num(q.get("n") if not isinstance(q.get("n"), list) else max(q["n"]), 1))
                    grow((c[0] + stp[0] * (n - 1), c[1] + stp[1] * (n - 1), c[2] + stp[2] * (n - 1)), r)
            for key in ("ring", "sphere"):
                q = p.get(key) if isinstance(p.get(key), dict) else None
                if q:
                    R = _num(q.get("r"), 0)
                    r = (r[0] + R, r[1] + R, r[2] + R)
            grow(c, r)
    walk(parts, (0.0, 0.0, 0.0))
    ext = max((st["hi"][i] - st["lo"][i]) for i in range(3)) if st["defs"] else 0.0
    size = _num(it.get("size") if "size" in it else P.get("size"), 0.0)
    if size > 0:
        ext = size                                      # `size` scales the recipe to its largest dimension
    return {"preset": preset, "parts": st["parts"], "defs": st["defs"], "shapes": len(st["shapes"]),
            "mats": len(st["mats"]), "extent": round(ext, 2)}


def _hero_items(s: dict) -> list:
    """(section, index, item) of the shot's hero: its camera target item, and for an insert / close shot every prop the
    shot's objects hold when the target is not an item"""
    cam = s.get("camera") or {}
    tg = str(cam.get("target") or "")
    m = re.match(r"(objects|structures|groups):(\d+)", tg)
    out = []
    if m:
        lst = s.get(m.group(1)) or []
        k = int(m.group(2))
        if k < len(lst) and isinstance(lst[k], dict):
            out.append((m.group(1), k, lst[k]))
    if not out and scale_of(s) in ("insert", "close"):
        out += [("objects", i, o) for i, o in enumerate(s.get("objects") or []) if isinstance(o, dict)
                and not str(o.get("kind", "")).startswith(EMPTY_KINDS)][:2]
    return out


def _small_size(kind: str, it: dict, builder: str):
    """a hero's rough size in metres when it is small and known (a prop, a detail, a recipe), else None"""
    if builder and kind == builder:
        e = recipe_stats(it)["extent"]
        return e if e > 0 else None
    for k, v in SMALL_KINDS.items():
        if kind == k or (k.endswith(".") and kind.startswith(k)):
            return v * max(0.2, _num(it.get("scale") or (it.get("params") or {}).get("scale"), 1.0))
    return None


def hero_checks(board: dict, catalog: dict = None) -> dict:
    """{shot id: [violations]} — cheap_hero and no_subject (see above), measured from the specs"""
    out = {}
    builder = prop_builder(catalog or {}) or "prop.build"
    for m in board.get("moments") or []:
        for s in m.get("scenes") or []:
            v = []
            cam = s.get("camera") or {}
            move = str(cam.get("move") or "")
            # no_subject (a): nothing in the frame but the world
            things = [it for sec in ("objects", "structures", "groups") for it in s.get(sec) or []
                      if isinstance(it, dict) and not str(it.get("kind", "")).startswith(EMPTY_KINDS)]
            feats = [f for f in (s.get("world") or {}).get("features") or [] if isinstance(f, dict)
                     and str(f.get("type", "")) in ("crater", "lake", "river", "cliff", "ridge", "valley")]
            if not things and not s.get("cast") and not _interior(s) and not feats:
                v.append("no_subject: nothing is in this shot but the ground, the sky or the sea (no person, object, "
                         "building or effect) — Robin: an empty frame is never a shot; put the thing the words name "
                         "in it, big, as camera.target")
            heroes = _hero_items(s)
            seen_h = {(sec, k) for sec, k, _ in heroes}
            # a big recipe anywhere in the frame dominates it (a 60 m "station", an 8 m "trading post" of boxes)
            heroes += [("objects", i, o) for i, o in enumerate(s.get("objects") or []) if isinstance(o, dict)
                       and str(o.get("kind", "")) == builder and ("objects", i) not in seen_h
                       and recipe_stats(o)["extent"] > BUILD_MAX_M]
            for sec, k, it in heroes:
                kind = str(it.get("kind", ""))
                if kind == builder:
                    rs = recipe_stats(it)
                    name = str(it.get("name") or (it.get("params") or {}).get("name") or rs["preset"] or "the prop")[:40]
                    if not rs["preset"]:
                        why = []
                        if rs["defs"] == 0:
                            why.append("no parts at all")
                        else:
                            if rs["parts"] < HERO_MIN_PARTS:
                                why.append(f"{rs['parts']} parts (>= {HERO_MIN_PARTS})")
                            if rs["shapes"] < HERO_MIN_SHAPES:
                                why.append(f"{rs['shapes']} shape kind(s) (>= {HERO_MIN_SHAPES})")
                            if rs["mats"] < HERO_MIN_MATS:
                                why.append(f"{rs['mats']} material(s) (>= {HERO_MIN_MATS})")
                        big = rs["extent"] > BUILD_MAX_M
                        if big and rs["parts"] < BUILD_BIG_PARTS:
                            why.append(f"a {rs['extent']:.0f} m {name} from {rs['parts']} primitives is a building / plume "
                                       f"/ landscape: use the catalog (landmark.*, town.*, fx.*, space.*)")
                        if why:
                            role = "is the hero" if (sec, k) in seen_h else "dominates the frame"
                            v.append(f"cheap_hero: {sec}:{k} '{name}' {role} and reads as a primitive blob, not a real "
                                     f"object — " + "; ".join(why) + ". Pick the catalog kind that IS it, or build a real "
                                     "recipe (COOKBOOK 8d: the silhouette parts, 2+ materials, a preset when one fits)")
                # no_subject (b): a small hero under a far drone move is a speck
                size = _small_size(kind, it, builder)
                if (sec, k) not in seen_h:
                    continue                                    # a big recipe in the frame: cheap_hero only
                alt = cam.get("altitude") if isinstance(cam.get("altitude"), list) else []
                lo = min([_num(a, 0) for a in alt] or [0])
                # far: a move that never comes near a small hero (a crane_down / pull_back / reveal_rise is judged by
                # its closest altitude; an FPV pass is a blur on anything small)
                far = size is not None and (move in ("flyover_high", "fpv_flythrough", "fpv_dive") or
                                            (move in FAR_MOVES and lo > max(4.0, 6 * size)))
                if size is not None and size < SPECK_M and far and scale_of(s) not in ("wide", "extreme_wide"):
                    v.append(f"no_subject: the hero {sec}:{k} ({kind}, ~{size:.2f} m) under a {move} is a speck — film a "
                             f"prop with keys at macro / close distance (0.4-1.5 m, fov 24-35), or make the shot about "
                             f"something big")
                elif size is not None and size < SPECK_M and far:
                    v.append(f"no_subject: the hero {sec}:{k} ({kind}, ~{size:.2f} m) cannot read in a {scale_of(s)} "
                             f"{move} — frame the thing the words name at close / insert distance")
                # no_subject (c): a keys camera that never comes near its sized hero
                if size is not None and move == "keys":
                    ks = _keys_sorted(cam, _num(s.get("dur"), 3.0))
                    fr = []
                    for t, kk in ks:
                        pos, look, fov = _key_cam(kk, s, cam, t)
                        tp = target_of(s, f"{sec}:{k}", t)
                        if not tp:
                            continue
                        d = max(0.05, _norm(_sub((tp[0], tp[1], tp[2]), pos)))
                        fr.append(size / (2 * d * math.tan(math.radians(max(5.0, fov)) / 2)))
                    if fr and max(fr) < HERO_MIN_FRAC:
                        v.append(f"no_subject: the hero {sec}:{k} ({kind}, ~{size:.2f} m) is at most {100 * max(fr):.1f} % "
                                 f"of the frame height from these keys — bring the camera to ~{size * 3:.1f}-{size * 6:.1f} m "
                                 f"of it (or a longer lens)")
            if v:
                out[s["id"]] = v
    return out


def keys_clear_figures(board: dict, warn: list = None, need: float = 1.4) -> list:
    """autofix (no round spent): a keys camera key closer than `need` m (horizontally, below 2.2 m) to a standing cast
    figure is pushed straight out from the figure to `need` m — the engine fails a camera within 1.2 m of a figure
    (15 of 42 camera-QA failures of the asteroid board's first previews)"""
    notes = []
    for m in board.get("moments") or []:
        for s in m.get("scenes") or []:
            cam = s.get("camera") or {}
            if cam.get("move") != "keys" or cam.get("limits") == "macro":
                continue
            dur = _num(s.get("dur"), 3.0)
            moved = []
            keep_keys = copy.deepcopy(cam.get("keys"))
            walls0 = {x for x in room_checks(s) if x.startswith("camera_")}
            for t, k in _keys_sorted(cam, dur):
                if isinstance(k.get("pos"), (list, tuple)) and len(k["pos"]) >= 3:
                    px, py, pz = _num(k["pos"][0], 0), _num(k["pos"][1], 1.6), _num(k["pos"][2], 0)
                    rel = False
                elif isinstance(k.get("at"), (list, tuple)):
                    px, pz = _xz(k["at"])
                    py, rel = _num(k.get("alt"), 2.0), True
                else:
                    continue
                if (rel and py > 2.2) or (not rel and py > 2.2 and abs(py) > 2.2):
                    continue
                for c in s.get("cast") or []:
                    if not isinstance(c, dict) or isinstance(c.get("on"), str):
                        continue
                    fx, fz = item_pos(c, t)
                    d = math.hypot(px - fx, pz - fz)
                    if d >= need - 1e-3:
                        continue
                    ux, uz = ((px - fx) / d, (pz - fz) / d) if d > 1e-3 else (0.0, 1.0)
                    nx, nz = round(fx + ux * need, 3), round(fz + uz * need, 3)
                    if rel:
                        k["at"] = [nx, nz]
                    else:
                        k["pos"] = [nx, round(py, 3), nz]
                    px, pz = nx, nz
                    moved.append(f"{d:.2f} m from {c.get('ref')}")
            if moved and {x for x in room_checks(s) if x.startswith("camera_")} - walls0:
                cam["keys"] = keep_keys                         # it would put the camera in a wall: the review fixes it
                moved = []
            if moved:
                notes.append(f"{s['id']}: camera key(s) {', '.join(moved[:3])} pushed out to {need} m (the engine fails a "
                             f"camera within 1.2 m of a figure)")
    if warn is not None:
        warn.extend(notes)
    return notes


def keys_keep_moving(board: dict, warn: list = None, v_min: float = 0.13) -> list:
    """autofix (no round spent): a keys camera that barely travels (a 0.15 m push on a clock over 2.5 s) moves under the
    engine's 0.08 m/s floor at its ends and fails the camera QA as "camera still at the start/end" (18 of 42 failures
    of the asteroid board's first previews). Its FIRST key goes back along the path's first segment until the camera
    travels >= v_min m/s on average: the same push / pull / arc, longer (the last framing is kept)."""
    notes = []
    for m in board.get("moments") or []:
        for s in m.get("scenes") or []:
            cam = s.get("camera") or {}
            if cam.get("move") != "keys" or _closed_v3(s):
                continue
            dur = _num(s.get("dur"), 3.0)
            ks = _keys_sorted(cam, dur)
            if len(ks) < 2 or dur <= 0:
                continue
            pts = [_key_cam(k, s, cam, t) for t, k in ks]
            travel = sum(_norm(_sub(b[0], a[0])) for a, b in zip(pts, pts[1:]))
            turn = _angle(_sub(pts[0][1], pts[0][0]), _sub(pts[-1][1], pts[-1][0]))
            if travel / dur >= v_min or turn / dur >= 4.0:
                continue
            t0, k0 = ks[0]
            p0, l0, _f = pts[0]
            # extend the path BACKWARDS along its own first segment (a push stays a push, a pull a pull, an arc an
            # arc); a camera that does not travel at all backs away from its look point (it becomes a push-in)
            seg = _sub(pts[1][0], p0)
            ns = _norm(seg)
            back = (-seg[0], -seg[1], -seg[2]) if ns > 0.02 else _sub(p0, l0)
            nb = _norm(back)
            if nb < 1e-3:
                continue
            need = v_min * 1.3 * dur - travel
            u = (back[0] / nb, back[1] / nb, back[2] / nb)
            k_old = copy.deepcopy(k0)
            walls0 = {x for x in room_checks(s) if x.startswith("camera_")}
            if isinstance(k0.get("pos"), (list, tuple)) and len(k0["pos"]) >= 3:
                k0["pos"] = [round(p0[0] + u[0] * need, 3), round(p0[1] + u[1] * need, 3), round(p0[2] + u[2] * need, 3)]
            elif isinstance(k0.get("at"), (list, tuple)):
                k0["at"] = [round(p0[0] + u[0] * need, 3), round(p0[2] + u[2] * need, 3)]
                k0["alt"] = round(max(0.2, _num(k0.get("alt"), 2.0) + u[1] * need), 3)
            else:
                continue
            if {x for x in room_checks(s) if x.startswith("camera_")} - walls0:
                k0.clear()
                k0.update(k_old)                                # it would put the camera in a wall: the review fixes it
                continue
            notes.append(f"{s['id']}: the keys camera travelled {travel:.2f} m in {dur:.1f} s (the engine fails a camera "
                         f"still at its ends) — its first key moved {need:.2f} m back along its path")
    if warn is not None:
        warn.extend(notes)
    return notes


END_SPEED, END_TURN = 0.10, 1.6          # v3 closed sets: an end segment moves >= 0.10 m/s or turns >= 1.6 deg/s


def _rot_look(k: dict, pos: tuple, look: tuple, away: tuple, deg: float) -> bool:
    """turn a key's view by `deg` toward `away` (a direction), moving its look point; False if it has no own look"""
    d = _sub(look, pos)
    dist = _norm(d) or 1.0
    f = (d[0] / dist, d[1] / dist, d[2] / dist)
    # the side to turn to: `away` without its part along the view; a vertical view with no hint turns along x
    dot = away[0] * f[0] + away[1] * f[1] + away[2] * f[2]
    u = (away[0] - dot * f[0], away[1] - dot * f[1], away[2] - dot * f[2])
    if _norm(u) < 1e-4:
        u = (1.0, 0.0, 0.0) if abs(f[0]) < 0.9 else (0.0, 0.0, 1.0)
        dot = u[0] * f[0] + u[1] * f[1] + u[2] * f[2]
        u = (u[0] - dot * f[0], u[1] - dot * f[1], u[2] - dot * f[2])
    nu = _norm(u) or 1.0
    sh = dist * math.tan(math.radians(deg))
    new = tuple(look[i] + u[i] / nu * sh for i in range(3))
    if isinstance(k.get("look"), (list, tuple)) and len(k["look"]) >= 3:
        k["look"] = [round(v, 3) for v in new]
    elif isinstance(k.get("look_at"), (list, tuple)):
        k["look_at"] = [round(new[0], 3), round(new[2], 3)]
        k["look_h"] = round(new[1], 3)
    else:
        return False
    return True


def keys_keep_turning(board: dict, warn: list = None) -> list:
    """v3 autofix (no round spent): a closed set's slow push (a desk, a void, a relief, the hold) must still MOVE at its
    ends or the engine refuses it ("camera still at start/end": < 0.08 m/s and < 1 deg/s). An end segment slower than
    END_SPEED that turns less than END_TURN first gets a small extension of its key along its own path (<= 0.12 m), else
    a view turn at that key (the look point slides sideways: the framing stays, the view turns — fern's desk drift)"""
    notes = []
    for m in board.get("moments") or []:
        for s in m.get("scenes") or []:
            cam = s.get("camera") or {}
            if cam.get("move") != "keys" or not _closed_v3(s):
                continue
            ks = _keys_sorted(cam, _num(s.get("dur"), 3.0))
            if len(ks) < 2:
                continue
            for end in ("start", "end"):
                (ta, a), (tb, b) = (ks[0], ks[1]) if end == "start" else (ks[-2], ks[-1])
                dt = max(0.2, tb - ta)
                pa, la, _ = _key_cam(a, s, cam, ta)
                pb, lb, _ = _key_cam(b, s, cam, tb)
                v = _norm(_sub(pb, pa)) / dt
                turn = _angle(_sub(la, pa), _sub(lb, pb)) / dt
                if v >= END_SPEED or turn >= END_TURN:
                    continue
                k, p0, l0, sign = (a, pa, la, -1.0) if end == "start" else (b, pb, lb, 1.0)
                need = (END_SPEED * 1.15 - v) * dt
                seg = _sub(pb, pa)
                if need <= 0.12 and _norm(seg) > 0.01 and isinstance(k.get("pos"), (list, tuple)):
                    u = tuple(sign * x / _norm(seg) for x in seg)
                    k["pos"] = [round(p0[i] + u[i] * need, 3) for i in range(3)]
                    notes.append(f"{s['id']}: the closed-set camera crawled at its {end} ({v:.3f} m/s) — its key moved "
                                 f"{need:.2f} m along its path (the engine refuses a still {end})")
                    continue
                # turn the view at that key: try both sides of the view (and the path's own drift), keep the smallest
                # shift that reaches END_TURN over the segment
                want = END_TURN * 1.15
                base = copy.deepcopy(k)
                hint = _sub(lb, la) if _norm(_sub(lb, la)) > 1e-3 else _sub(pb, pa)
                best = None
                for side in (1.0, -1.0):
                    for deg in (1, 2, 3, 4, 5, 6, 8, 10, 12):
                        k.clear()
                        k.update(copy.deepcopy(base))
                        if not _rot_look(k, p0, l0, tuple(side * x for x in hint), deg):
                            break
                        qa, ma, _ = _key_cam(a, s, cam, ta)
                        qb, mb, _ = _key_cam(b, s, cam, tb)
                        got = _angle(_sub(ma, qa), _sub(mb, qb)) / dt
                        if got >= want:
                            if best is None or deg < best[0]:
                                best = (deg, side, got)
                            break
                k.clear()
                k.update(base)
                if best and _rot_look(k, p0, l0, tuple(best[1] * x for x in hint), best[0]):
                    notes.append(f"{s['id']}: the closed-set camera was still at its {end} ({v:.3f} m/s, "
                                 f"{turn:.2f} deg/s) — its view turns {best[0]} deg there ({best[2]:.1f} deg/s, framing kept)")
    if warn is not None:
        warn.extend(notes)
    return notes


# ── beats.md: the script writer's must-show list (optional, <job>/beats.md) ─────────────────────────────────────────────
BEAT_HEAD = re.compile(r"^\s*(?:[-*+•]\s+)?(?:\*\*)?(?:#?[A-Za-z]{0,2}\d{1,4}[.):]?\s+|\(?\[?\d{1,2}:\d{2}(?::\d{2})?"
                       r"(?:[.,]\d+)?\]?\)?\s+)?(?:\*\*)?[\"“]([^\"”]{2,}?)[\"”](?:\*\*)?\s*(.*)$")
MUST_TAIL = re.compile(r"^\s*(?:[-—–:→>=]+\s*)?(?:\*\*)?\s*(?:must[- ]?shows?|shows?|musts?)\s*:?\s*(?:\*\*)?\s*", re.I)


def parse_beats_doc(text: str) -> dict:
    """beats.md -> {"beats": [{"sentence", "items", "section"}], "notes": [global lines], "sections": {i: {"title",
    "notes"}}}. D2 (30 Sep): the writer's structured format — `001 "The sentence…" Must-show:` followed by `- item;`
    bullets (at any indent), `## section` headings with prose under them, a header of recurring devices before the
    first beat — was mis-parsed (every beat got the item "001 Must-show:" and its bullets became fake beats: 104
    "no caption sentence matches" lines, the director never saw the script's shot list). A file with >= 3 such beat
    lines is read structurally: each bullet under a beat is ONE item (commas stay inside it), prose and bullets
    outside beats are notes (global before the first beat, else the section's). Other files: the tolerant parser."""
    lines = (text or "").splitlines()
    heads = [ln for ln in lines if BEAT_HEAD.match(ln) and len(BEAT_HEAD.match(ln).group(1)) >= 3
             and (MUST_TAIL.match(BEAT_HEAD.match(ln).group(2) or "") or not (BEAT_HEAD.match(ln).group(2) or "").strip())]
    if len(heads) < 3:
        beats = parse_beats_loose(text)
        return {"beats": beats, "notes": [], "sections": {}, "mode": "loose"}
    beats, notes, sections = [], [], {}
    cur, sec, gap = None, None, False
    bullet = re.compile(r"^\s*(?:[-*+•]|\d{1,2}[.)])\s+(.*)$")
    clean = lambda x: re.sub(r"\s+", " ", re.sub(r"\*\*|`", "", x)).strip().strip(";").strip()

    def note(x):
        x = clean(x)
        if len(x) < 3:
            return
        if sec is None and not beats:
            notes.append(x)
        elif sec is not None:
            sections.setdefault(sec, {"title": "", "notes": []})["notes"].append(x)
        else:
            notes.append(x)
    for raw in lines:
        st = raw.strip()
        if not st:
            gap = True
            continue
        if st.startswith(("---", "===")) and set(st) <= set("-=| :"):
            cur = None
            continue
        if st.startswith("#"):
            cur = None
            title = clean(st.lstrip("#"))
            sec = len(sections)
            sections[sec] = {"title": title, "notes": []}
            continue
        mh = BEAT_HEAD.match(raw)
        if mh and len(mh.group(1)) >= 3 and (MUST_TAIL.match(mh.group(2) or "") or not (mh.group(2) or "").strip()):
            tail = MUST_TAIL.sub("", mh.group(2) or "", count=1)
            cur = {"sentence": clean(mh.group(1)).rstrip("…").rstrip("."), "items": [clean(x) for x in re.split(r"\s*;\s*", tail)
                                                                                      if len(clean(x)) > 2],
                   "section": sec}
            beats.append(cur)
            gap = False
            continue
        mb = bullet.match(raw)
        if mb and cur is not None:
            for x in re.split(r"\s*;\s+(?=[a-zA-Z])", mb.group(1)):
                if len(clean(x)) > 2:
                    cur["items"].append(clean(x)[:160])
            gap = False
            continue
        if st.startswith("|") and cur is None:
            cells = [c.strip() for c in st.strip("|").split("|") if c.strip() and not set(c.strip()) <= set("-: ")]
            if cells:
                note(" | ".join(cells))
            continue
        cur = None                                                   # prose ends a beat's bullet list
        note(mb.group(1) if mb else st)
    beats = [b for b in beats if b["sentence"] and b["items"]]
    for b in beats:
        b["items"] = [x.rstrip(".") for x in b["items"]]
    # the sections before the first beat are the file's header (the look, recurring devices, don'ts): global notes
    first = min([b["section"] for b in beats if b.get("section") is not None] or [10 ** 6])
    for k in sorted(sections):
        if k < first:
            v = sections.pop(k)
            if v.get("notes"):
                notes += ([f"[{v['title']}]"] if v.get("title") else []) + v["notes"]
    return {"beats": beats, "notes": notes, "sections": sections, "mode": "structured"}


def parse_beats(text: str) -> list:
    """beats.md -> [{"sentence": str, "items": [str]}] (see parse_beats_doc: structured when the file is)"""
    return parse_beats_doc(text)["beats"]


def notes_text(doc: dict, limit: int = 7000) -> str:
    """the writer's global notes (recurring devices, outfits, markers, readouts, don'ts) for every director call"""
    rows = [f"- {x}" for x in (doc or {}).get("notes") or []]
    txt = "\n".join(rows)
    return txt[:limit] + ("\n- (… notes cut)" if len(txt) > limit else "")


def parse_beats_loose(text: str) -> list:
    """beats.md -> [{"sentence": str, "items": [str]}]. Tolerant: a beat is a line (or a bullet block) that quotes or
    starts with its sentence, followed by the things to show — after a dash / arrow / colon / 'must show', in a
    bracket, or as the sub-bullets under it. Headings and blank lines are ignored."""
    out = []
    cur = None
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        st = line.strip()
        if not st or st.startswith(("---", "===", "|---", "| ---", "|:--", "| :--")):
            continue
        if st.startswith("#"):                                      # a heading: a sentence only if it quotes one
            h = st.lstrip("#").strip()
            if not (re.search(r"[\"“][^\"”]{8,}[\"”]", h) or (len(h) >= 30 and not re.match(r"(?i)(chapter|part|section|act)\b", h))):
                continue
            line = h
        ind = len(line) - len(line.lstrip())
        body = line.strip()
        for _ in range(3):                                          # bullets, numbers, ids and timestamps in front
            body = re.sub(r"^(?:[-*+•]|\d+[.)]|[A-Za-z]?\d+[:.)]|S\d+\b[:.)]?|#\d+|\(?\[?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\]?\)?)\s*", "", body).strip()
        if body.startswith("|"):                                    # a markdown table row: | sentence | musts |
            cells = [c.strip() for c in body.strip("|").split("|")]
            cells = [c for c in cells if c and not re.fullmatch(r"[\d:.\s#-]+", c)]
            if any(re.search(r"(?i)\bsentence|\bline\b|\bnarration", c) for c in cells) and \
                    any(re.search(r"(?i)must|show|visual", c) for c in cells):
                continue                                            # the header row
            if len(cells) >= 2:
                out.append({"sentence": cells[0].strip('"“”'), "items": _split_items(" ; ".join(cells[1:]))})
            continue
        q = re.search(r"[\"“]([^\"”]{8,})[\"”]", body)
        rest = ""
        if q:
            sent = q.group(1)
            rest = (body[:q.start()] + " " + body[q.end():]).strip()
        else:
            mm = re.split(r"\s+(?:—|–|->|→|=>|::)\s+|\s*\bmust[- ]show:?\s*|\s*\bshow:\s*|\s*\bmusts?:\s*", body, maxsplit=1,
                          flags=re.I)
            sent, rest = (mm[0], mm[1]) if len(mm) == 2 else (body, "")
        rest = re.sub(r"^\s*(?:—|–|->|→|=>|:|\bmust[- ]show:?|\bshow:|\bmusts?:)\s*", "", rest, flags=re.I)
        is_sub = ind >= 2 and cur is not None and not q and len(body) < 90
        if is_sub:
            cur["items"] += _split_items(body)
            continue
        if cur is not None and not cur["items"] and not q and len(sent) < 90 and not re.search(r"[.!?]$", sent):
            cur["items"] += _split_items(body)                   # an items line right under its sentence
            continue
        cur = {"sentence": sent.strip().strip('"“”'), "items": _split_items(rest)}
        out.append(cur)
    return [b for b in out if b["sentence"] and b["items"]]


def _split_items(s: str) -> list:
    s = re.sub(r"^\s*(?:must[- ]show|show|musts?)\s*:\s*", "", str(s or ""), flags=re.I)
    s = re.sub(r"[\[\]{}]", ";", s)
    parts = re.split(r"\s*(?:;|•|\||,(?![^()]*\))|\s\+\s)\s*", s)
    out = []
    for p in parts:
        p = p.strip().strip("\"“”.").strip()
        p = re.sub(r"^(?:[-*+]|\d+[.)])\s*", "", p)
        p = re.sub(r"^\(?(object|hazard|action|place|relation|count|posture|light|prop|trap)\)?\s*[:=-]\s*", "", p, flags=re.I)
        if 2 < len(p) <= 120:
            out.append(p)
    return out


def attach_beats(moments: list, sents: list, beats: list, log=print, sections: dict = None) -> int:
    """give each moment the script's beats whose sentence lies inside it (matched by text to the caption sentences:
    the best overlap of words, first words weighted) -> the number of beats placed. `sections` (parse_beats_doc): the
    notes of a beat's section go to its moment as `notes` (the director reads them with the moment). Unmatched beats
    are logged once, as a count with three examples (they were 104 separate lines)."""
    placed = 0
    norm = [(a, b, _toks(t)) for a, b, t in sents]
    missed = []
    for i, bt in enumerate(beats):
        want = _toks(bt.get("sentence"))
        if not want:
            continue
        best, bj = 0.0, -1
        for j, (a, b, toks) in enumerate(norm):
            if not toks:
                continue
            r = difflib.SequenceMatcher(None, want, toks).ratio()
            head = difflib.SequenceMatcher(None, want[:6], toks[:6]).ratio()
            inter = len(set(want) & set(toks)) / max(1, min(len(set(want)), len(set(toks))))
            sc = 0.45 * r + 0.3 * head + 0.25 * inter
            if sc > best:
                best, bj = sc, j
        if bj < 0 or best < 0.45:
            missed.append(f"\"{str(bt.get('sentence'))[:50]}\" ({best:.2f})")
            continue
        a, b, _t = sents[bj]
        mid = 0.5 * (a + b)
        m = next((m for m in moments if _num(m.get("t0"), 0) - 0.05 <= mid < _num(m.get("t1"), 0) + 0.05), None)
        if m is None:
            continue
        for k, it in enumerate(bt.get("items") or []):
            m.setdefault("beats", []).append({"id": f"b{i + 1}{chr(97 + k) if k < 26 else k}", "text": it,
                                              "sentence": sents[bj][2][:200], "t": round(a, 2)})
        sec = (sections or {}).get(bt.get("section")) if bt.get("section") is not None else None
        if sec and (sec.get("title") or sec.get("notes")):
            txt = (sec.get("title") or "") + (": " + " ".join(sec.get("notes") or []) if sec.get("notes") else "")
            txt = txt[:700]
            if txt not in (m.get("notes") or []):
                m.setdefault("notes", []).append(txt)
        placed += 1
    if missed:
        log(f"3D: beats.md — {len(missed)} beat(s) match no caption sentence (not in the 3D's narration, or cut from "
            f"the voice): " + "; ".join(missed[:3]))
    return placed


# ── review and fix ─────────────────────────────────────────────────────────────────────────────────────────────────
LOOK_MARK = "<!-- LOOK PRESETS"               # QUALITY.md: the presets section starts here (sent only with a preset)


def _quality(look=None) -> str:
    """the rubric: QUALITY.md up to its look-presets section; with a look preset, that section (the look is
    intentional + the preset thresholds) and the preset's own review line follow"""
    try:
        txt = (HERE.parent / "QUALITY.md").read_text(encoding="utf-8")
    except OSError:
        return "(QUALITY.md missing: score story, subject, motion, craft, life 0-2 each)"
    i = txt.find("\n" + LOOK_MARK)
    base, extra = (txt[:i], txt[i + 1:]) if i >= 0 else (txt, "")
    if not look_id(look):
        return base
    extra = re.sub(r"<!--.*?-->\n?", "", extra, flags=re.DOTALL).strip()
    line = look_text(look, "review")
    return base + ("\n" + extra + "\n" if extra else "") + ("\n" + line + "\n" if line else "")


def sequence_text(board: dict, chk: dict) -> str:
    """the whole film's shot list, one line per shot (repetition and rhythm are judged over the whole film)"""
    rows = []
    for m in board.get("moments") or []:
        t = _num(m.get("t0"), 0)
        for s in m.get("scenes") or []:
            met = (chk.get("metrics") or {}).get(s["id"], {})
            extra = "".join(f" [{k} {s[k]}]" for k in ("pov", "power") if s.get(k))
            if s.get("shows"):
                extra += " [shows " + ",".join(str(x) for x in (s["shows"] if isinstance(s["shows"], list) else [s["shows"]])) + "]"
            rows.append(f"{t:6.1f} {s['id']:<22} {_num(s.get('dur'), 0):4.1f}s {met.get('kind', '?'):<16} "
                        f"{scale_of(s) or '?':<12} {str(s.get('beat', ''))[:90]}{extra}")
            t += _num(s.get("dur"), 0)
    return "\n".join(rows)


def metrics_line(met: dict) -> str:
    bits = [f"{met.get('dur', 0):.1f} s", str(met.get("kind", "?")), f"scale {met.get('scale', '?')}"]
    if "zoom" in met:
        bits.append(f"size x{met['zoom']:.2f}, arc {met['arc']:.0f}°, view {met['pan']:.0f}°, travel {met['travel']:.0f} m")
    if met.get("hero_frac") is not None:
        bits.append(("person" if met.get("hero") == "person_h" else "ship") + f" {100 * met['hero_frac']:.0f} % of the frame")
    return ", ".join(bits)


def review_prompt(title: str, board: dict, sheet_rows: list, words: dict, issues: dict, round_no: int, rounds: int,
                  language_line: str = "Write in English.", context: str = "", checks: dict = None,
                  full_board: dict = None, catalog: dict = None, look=None) -> str:
    tpl = filter_needs(_read("review.md"), catalog or {})
    checks = checks or {"scenes": {}, "moments": {}, "board": [], "metrics": {}}
    scenes = [s for m in board["moments"] for s in m["scenes"]]
    ids = {s["id"] for s in scenes}
    narr = "\n".join(f"{s['id']} ({s['dur']:.1f} s): {words.get(s['id'], '')}" for s in scenes)
    iss = "\n".join(f"{sid}: {'; '.join(v)}" for sid, v in issues.items() if v) or "(none)"
    met = "\n".join(f"{s['id']}: {metrics_line(checks['metrics'].get(s['id'], {}))}" for s in scenes)
    mids = {m["id"] for m in board["moments"]}
    vio = [x for x in checks.get("board") or []]
    vio += [f"moment {mid}: {x}" for mid, v in (checks.get("moments") or {}).items() if mid in mids for x in v]
    vio += [f"{sid}: {x}" for sid, v in (checks.get("scenes") or {}).items() if sid in ids for x in v]
    moms = "\n".join(f"moment {m['id']}: {m['t0']:.1f}-{m['t1']:.1f} s ({m['t1'] - m['t0']:.1f} s, >= "
                     f"{shots_needed(m['t1'] - m['t0'])} shots): " + ", ".join(s["id"] for s in m["scenes"])
                     for m in board["moments"])
    money = [x for x in (full_board or board).get("money_shots") or [] if isinstance(x, dict)]
    moms = ("money shots: " + ("; ".join(f"'{x.get('image', '')}' -> {x.get('scene') or '(none)'}"
                                         + (f" [{x.get('kit')}]" if x.get("kit") else "") for x in money)
                               if money else "(none listed — name them and give each a hero shot)") + "\n" + moms)
    spec = json.dumps({"throughline": board.get("throughline", ""), "money_shots": board.get("money_shots", []),
                       "cast": board.get("cast", []), "scenes": scenes}, ensure_ascii=False)
    fsp = [x for x in (full_board or board).get("footage") or [] if isinstance(x, dict)]
    if fsp:                                                     # v3: the director's real-footage slots
        context = ((context or "(none)") + "\n\nREAL-FOOTAGE SLOTS THE DIRECTOR LEFT (real archival film owns these seconds "
                   "— never fill them with 3D; the shots around them are its bookends):\n"
                   + "\n".join(f"{_num(x.get('t0'), 0):6.1f}-{_num(x.get('t1'), 0):6.1f} {x.get('footage', '')}: "
                               f"\"{x.get('words', '')}\"" for x in fsp))
    ftxt = film_review_context(full_board or board, catalog)   # FILM (4 Oct): "" for every board that is not a film
    if ftxt:
        context = (context or "(none)") + "\n\n" + ftxt
    moves = moves_of(catalog or {})
    tpl = tpl.replace("[DRONE MOVES]", ", ".join(m for m in DRONE if m in moves))
    try:
        mtxt = musts_text(board, checks, mids)
    except Exception as e:                                      # noqa: BLE001
        mtxt = f"(the must list could not be built: {str(e)[:80]})"
    tpl = tpl.replace("[MUSTS]", mtxt or "(no musts in these moments)")
    return (tpl.replace("[LANGUAGE LINE]", language_line).replace("[TITLE]", title)
            .replace("[ROUND]", f"{round_no}/{rounds}").replace("[SHEET]", "\n".join(sheet_rows))
            .replace("[LAST ROUND]", LAST_ROUND if round_no >= rounds else "")
            .replace("[NARRATION]", narr).replace("[ISSUES]", iss).replace("[METRICS]", met)
            .replace("[VIOLATIONS]", "\n".join(vio) or "(none)").replace("[MOMENTS]", moms)
            .replace("[SEQUENCE]", sequence_text(full_board or board, checks))
            .replace("[CONTEXT]", context or "(none)").replace("[RUBRIC]", _quality(look))
            .replace("[COOKBOOK]", cookbook(catalog or {}, look)).replace("[SPECS]", spec))


LAST_ROUND = ("- THIS IS THE LAST ROUND — A HARD-FAIL REPAIR ROUND: nothing you change now is previewed again before the "
              "final render. Return ONLY shots that have a hard fail, each with the smallest safe fix (camera "
              "distance, altitude, lens, target, exposure, timing — and for a MUST: the kind that IS the thing or the "
              "prop builder, the crawl action, the dark look, the cutaway); no new moves. A moment whose must has NO "
              "shot at all (beat_missing in GRAMMAR VIOLATIONS under that moment) may still be returned whole under "
              "\"moments\" with the missing shot added at its words; no other moment is restructured. Everything "
              "else stays as it is (changes to other shots are ignored).")


def _scores(reply: dict) -> dict:
    """{scene id: {"total": 0-10, "hard": [...], ...}} — the total is recomputed from the five criteria and capped at 4
    by a hard fail (QUALITY.md)"""
    out = {}
    for x in reply.get("scores") or []:
        if not isinstance(x, dict) or not x.get("id"):
            continue
        parts = [max(0.0, min(2.0, _num(x.get(k), 1.0))) for k in ("story", "subject", "motion", "craft", "life")]
        hard = [str(h) for h in (x.get("hard") or []) if str(h).strip()]
        total = sum(parts) if any(k in x for k in ("story", "subject", "motion", "craft", "life")) else _num(x.get("total"), 0)
        if hard:
            total = min(total, 4.0)
        out[str(x["id"])] = {"total": round(total, 1), "hard": hard, "see": str(x.get("see") or x.get("fix") or "")[:200],
                             "parts": parts}
    return out


def _keep_drone(old: dict, new: dict, flagged, warn: list) -> None:
    """Robin asked for drone shots: a drone move the engine did not flag stays a drone move (its camera block comes
    back; every other fix of the reviewer is kept)"""
    if flagged is None or not old or not new:
        return
    om, nm = (old.get("camera") or {}).get("move"), (new.get("camera") or {}).get("move")
    if om in DRONE and nm == "keys" and old.get("id") not in flagged:
        new["camera"] = copy.deepcopy(old["camera"])
        warn.append(f"{new.get('id')}: kept the drone move {om} (the engine did not flag it; fix its numbers instead)")


def _must_verdicts(new: dict, reply: dict, scores_in: dict, rnd=None) -> list:
    """the reviewer's per-sentence alignment ("musts": [{id, ok, code, shot, see}]): each verdict is stored on its must;
    a failed must with a hard code becomes a hard fail of its shot (so the lean rounds keep it open and the last round
    may still fix it). -> the failing ones as lines"""
    by = {}
    for m in new.get("moments") or []:
        for x in m.get("musts") or []:
            by[f"{m['id']}:{x.get('id')}"] = x
            by.setdefault(str(x.get("id")), x)
    bad = []
    for v in reply.get("musts") or []:
        if not isinstance(v, dict) or not v.get("id"):
            continue
        key = str(v["id"]).replace("m", "", 1) if re.match(r"^m\d+:", str(v["id"])) else str(v["id"])
        x = by.get(key)
        ok = v.get("ok")
        ok = (str(ok).lower() in ("true", "yes", "ok", "1")) if not isinstance(ok, bool) else ok
        code = str(v.get("code") or "").split(":")[0].strip()
        if x is not None:
            x["review"] = {"ok": ok, "code": code, "shot": str(v.get("shot") or ""), "see": str(v.get("see") or "")[:200],
                           **({"round": rnd} if rnd is not None else {})}
        if not ok:
            code = code if code in SPEC_HARD else "beat_missing"
            sid = str(v.get("shot") or "")
            line = f"{code} {key}: {str(v.get('see') or '')[:120]}"
            bad.append(f"{sid or '?'} {line}")
            if sid in scores_in:
                if not any(code in h for h in scores_in[sid]["hard"]):
                    scores_in[sid]["hard"].append(line)
                    scores_in[sid]["total"] = min(scores_in[sid]["total"], 4.0)
            elif sid:
                scores_in[sid] = {"total": 4.0, "hard": [line], "see": str(v.get("see") or "")[:200], "parts": [1] * 5}
    return bad


def apply_review(board: dict, reply: dict, catalog: dict, log=print, flagged: set = None, last_round: bool = False,
                 restructure_ok: set = None) -> tuple:
    """merge the reviewer's work into the board: `moments` replaces a moment's whole shot list (split, merge,
    re-time: the durations are fitted to the moment), `scenes` replaces single scenes by id (their dur stays).
    `restructure_ok`: moments whose must hard fail needs a new shot — they may be restructured even in the last round.
    Returns (new board, number of scenes changed, verdict, scores, ids of changed moments)."""
    new = copy.deepcopy(board)
    kinds = _kinds(catalog)
    moves = moves_of(catalog)
    biomes = _biomes(catalog)
    if isinstance(reply.get("cast"), list) and reply["cast"]:
        ids = {c.get("id") for c in new.get("cast", []) if isinstance(c, dict)}
        for c in reply["cast"]:
            if isinstance(c, dict) and c.get("id"):
                if c["id"] in ids:
                    new["cast"] = [c if (isinstance(o, dict) and o.get("id") == c["id"]) else o for o in new["cast"]]
                else:
                    new["cast"].append(c)
    new["cast"] = clean_cast(new.get("cast"))
    if isinstance(reply.get("money_shots"), list) and reply["money_shots"]:
        new["money_shots"] = [x for x in reply["money_shots"] if isinstance(x, dict) and x.get("image")]
    cast_ids = {c.get("id") for c in new.get("cast", []) if isinstance(c, dict) and c.get("id")} | {"witness"}
    changed, warn, touched = 0, [], set()
    all_ids = {s["id"] for m in new["moments"] for s in m["scenes"]}
    scores_in = _scores(reply)
    bad_musts = _must_verdicts(new, reply, scores_in)
    if bad_musts:
        warn.append(f"musts failing by eye: {len(bad_musts)} — " + " | ".join(b[:90] for b in bad_musts[:4]))
    if last_round:
        # the last round repairs hard fails only: no restructured moments, no change to a shot without a hard fail
        # (the reviewer's own or the engine's) — nothing it changes is seen again before the final render. A moment
        # whose must has no shot at all (beat_missing) may still be restructured: that is the fix
        hard_ids = {k for k, v in scores_in.items() if v.get("hard")} | set(flagged or ())
        ok_m = {str(x) for x in (restructure_ok or ())}
        keep_m = [x for x in reply.get("moments") or [] if isinstance(x, dict) and str(x.get("id")) in ok_m]
        if len(keep_m) < len(reply.get("moments") or []):
            warn.append(f"last round: {len(reply['moments']) - len(keep_m)} restructured moment(s) ignored (hard-fail "
                        f"repairs only)")
        reply = dict(reply, moments=keep_m, scenes=[x for x in reply.get("scenes") or []
                                                    if isinstance(x, dict) and str(x.get("id")) in hard_ids])
    # 1. restructured moments
    by_mid = {str(m["id"]): m for m in new["moments"]}
    for rm in reply.get("moments") or []:
        if not isinstance(rm, dict) or str(rm.get("id")) not in by_mid:
            continue
        m = by_mid[str(rm["id"])]
        scs = [copy.deepcopy(s) for s in rm.get("scenes") or [] if isinstance(s, dict)]
        if any(is_footage(s) for s in scs):                 # v3: only the director leaves real-footage slots
            warn.append(f"moment {m['id']}: the review's footage slot(s) ignored — its 3D shots take the time")
            scs = [s for s in scs if not is_footage(s)]
        if not scs:
            continue
        own = {s["id"] for s in m["scenes"]}
        prev = {s["id"]: s for s in m["scenes"]}
        for x in scs:
            _keep_drone(prev.get(str(x.get("id"))), x, flagged, warn)
        seen = set()
        for i, s in enumerate(scs):
            sid = re.sub(r"[^A-Za-z0-9_]", "_", str(s.get("id") or f"m{m['id']}r{i}"))[:40]
            if sid in seen or (sid in all_ids and sid not in own):
                sid = f"{sid}_r{i}"
            seen.add(sid)
            s["id"] = sid
            s["_designed_dur"] = _num(s.get("dur"), (m["t1"] - m["t0"]) / len(scs))
            s["dur"] = max(engine_min_shot(), min(24.0, s["_designed_dur"]))
            clean_scene(s, kinds, cast_ids, biomes, warn, moves, catalog)
        scs = fit_durations(scs, m["t1"] - m["t0"], warn, m["id"])
        for x in scs:
            x.pop("_designed_dur", None)
        pair_dissolves(scs, warn, m["id"])
        v3_transitions(scs, warn, m["id"])
        old = {s["id"]: s for s in m["scenes"]}
        n_changed = sum(1 for s in scs if json.dumps(s, sort_keys=True) != json.dumps(old.get(s["id"]), sort_keys=True))
        if n_changed or len(scs) != len(m["scenes"]):
            changed += max(n_changed, 1)
            m["scenes"] = scs
            touched.add(m["id"])
            all_ids = {s["id"] for mm in new["moments"] for s in mm["scenes"]}
    # 2. single scenes (not inside a moment restructured above)
    fixed = {str(s.get("id")): s for s in reply.get("scenes", []) or [] if isinstance(s, dict) and s.get("id")}
    for m in new["moments"]:
        if m["id"] in touched:
            continue
        for i, s in enumerate(m["scenes"]):
            f = fixed.get(s["id"])
            if not f:
                continue
            f = copy.deepcopy(f)
            f["id"], f["dur"] = s["id"], s["dur"]
            _keep_drone(s, f, flagged, warn)
            clean_scene(f, kinds, cast_ids, biomes, warn, moves, catalog)
            if json.dumps(f, sort_keys=True) != json.dumps(s, sort_keys=True):
                changed += 1
                m["scenes"][i] = f
                touched.add(m["id"])
    fixes = autofix(new, catalog, [])
    fixes += keys_keep_moving(new)
    fixes += keys_keep_turning(new)
    fixes += keys_clear_figures(new)
    if fixes:
        warn.append(f"auto-fixed after the review: {len(fixes)} — " + " | ".join(f[:80] for f in fixes[:4]))
    for w in warn[:20]:
        log(f"  3D review: {w}")
    return new, changed, str(reply.get("verdict") or ("fixed" if changed else "ok")).lower(), scores_in, touched
