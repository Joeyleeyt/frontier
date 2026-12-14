"""autostyle3.py — ✨ AI Style v3: a look per title as a GENERATIVE GRAMMAR (bible ~/frontier_refs/bibles/AUTOSTYLE_V3.md).

Pipeline (§7): concept() -> sample() -> choose() -> surface() -> sheet + gates() -> novelty (T0/T1/T2) -> bind().
  CONCEPT   Claude writes 3 material worlds for the title (materials with hexes, light, glyph + verbs, spine, players,
            roles, evidence, sound world, tone, hook fact, story modes); code checks C1-C5.
  SAMPLE    code draws 400 genomes per concept (one gene per organ, lookreg/grammar.py), priors from the concept, hard
            couplings (REQUIRES/FORBIDS/loud layers), PREFERS + recombination bonus, NOVELTY PRESSURE (T0 vs the whole
            atlas + the channel's last looks); keeps 8 mutually different cards.
  CHOOSE    Claude picks one card for taste (may swap <= 2 genes, re-validated), names it, writes LOOK.md.
  SURFACE   palette / fonts / sizes / motion + texture numbers derived from concept + genome inside measured ranges.
  SHEET     styleframe.py renders the 8-slot style sheet; code gates G1-G10; T1 vs every atlas sheet; T2 blind judge.
  BIND      job/auto_style.json {"auto": {"v": 3, concept, genome, surface, sheet, novelty, device_menu}} — v2 stays the
            live ✨ AI Style until the integrator switches (HOOKS/autostyle3.md).

    python autostyle3.py "Title" [--out DIR] [--lang en] [--minutes 12] [--offline] [--no-judge] [--3d] [--seed N]
    python autostyle3.py --batch titles.txt --out DIR      several titles generated together (T3 spread between them)
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lookreg import grammar as gr  # noqa: E402

V = 3
FILE = "auto_style.json"
N_SAMPLES = 400
KEEP = 8
LANGS = ("en", "cs", "pl", "de")
GENRE_WORDS = {
    "spy": r"spy|spie|agent|kgb|cia|fbi|mole|traitor|defect|espionage|intelligence",
    "crime": r"murder|killer|crime|heist|fraud|scam|mafia|cartel|police|prison|trial|case",
    "tech": r"ai\b|openai|microsoft|apple|google|tech|software|chip|internet|computer|robot|startup|chatgpt",
    "money": r"money|billion|rich|bank|debt|bankrupt|economy|market|stock|deal|empire|fortune|dubai|oil|trillion",
    "war": r"war|army|battle|soldier|military|bomb|invasion|nuclear|missile|regime",
    "history": r"histor|ancient|empire|king|queen|dynasty|19\d\d|18\d\d|century|medieval|roman|jfk|kennedy",
    "politics": r"president|election|government|minister|politic|conspirac|cover.?up|state|law|cia",
    "sea": r"ship|liner|ocean|sea|titanic|navy|submarine|sail|port|harbour|harbor",
    "science": r"science|planet|space|physics|biology|climate|energy|universe|atom",
    "geo": r"country|countries|city|border|map|island|desert|dubai|nation|world",
    "disaster": r"disaster|crash|sank|sinking|collapse|explosion|fire|flood|earthquake",
    "mystery": r"mystery|secret|vanish|unsolved|hidden|truth|conspirac",
    "culture": r"music|film|art|fashion|celebrity|sport|game",
    "biography": r"\bwho\b|man who|woman who|life of|family|founder|agent who",
}


def _jd(o):
    """json default: numpy scalars, sets, paths."""
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, (set, frozenset, tuple)):
        return sorted(o) if isinstance(o, (set, frozenset)) else list(o)
    return str(o)


def _seed(*parts) -> int:
    return int(hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:8], 16)


def slug(s: str) -> str:
    import unicodedata
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:72] or "untitled"


def genres(title: str, concept: dict = None) -> set:
    t = (title or "").lower() + " " + " ".join(str(x) for x in (concept or {}).get("MATERIALS") or []).lower()
    return {g for g, rx in GENRE_WORDS.items() if re.search(rx, t)}


def _json_obj(text) -> dict:
    t = re.sub(r"```(?:json)?", "", str(text or ""))
    dec = json.JSONDecoder()
    i = t.find("{")
    while i != -1:
        try:
            obj, _ = dec.raw_decode(t[i:])
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
        i = t.find("{", i + 1)
    return {}


def _hex(v) -> str:
    m = re.search(r"#[0-9A-Fa-f]{6}", str(v or ""))
    return m.group(0).upper() if m else ""


def ctx_of(concept: dict, title: str, lang: str = "en", minutes: int = 12, threed: bool = False, captions_off: bool = False) -> dict:
    """The sampler's context: what the concept + job say about evidence, places, modes, tone, 3D and language."""
    ev = [str(x).lower() for x in concept.get("EVIDENCE") or []]
    evd = {k: (1 if any(k in e for e in ev) else 0) for k in ("archive_film", "photos", "documents", "data", "maps", "interviews")}
    evd["stills"] = 30 if evd["photos"] and evd["archive_film"] else 12 if evd["photos"] else 0
    return {"tone": str(concept.get("TONE") or "").lower(), "threed": bool(threed), "lang": lang, "minutes": minutes,
            "evidence": evd, "places_in_hook": int(concept.get("PLACES_IN_HOOK") or 0), "modes": concept.get("MODES") or [],
            "reality": str(concept.get("REALITY") or "mixed").lower(), "music_led": False, "captions_off": captions_off,
            "genres": genres(title, concept), "font_classes": concept.get("FONT_CLASSES") or []}


# ═════════════════════════════════════════ CONCEPT (layer 1, bible §3) ══════════════════════════════════════════════
PROMPT_CONCEPT = """You design the visual identity of ONE premium documentary film. Before any design, invent the film's own MATERIAL WORLD — the physical stuff, light and objects native to this story — because two films must never share a material world.

TITLE: {title}
LANGUAGE: {lang} · LENGTH: {minutes} min{brief}

Write THREE concepts, mutually distinct (no two may share more than ONE material, and their LIGHT must differ). Every field is concrete nouns (<= 12 words), shootable or drawable in code (no "quantum aura"), with no brand, channel, logo or person names.

Fields per concept:
- NAME: 2-3 words, not a channel-like name
- MATERIALS: 3-5 items "material — #RRGGBB" (the colour of that physical material, e.g. "oilskin chart — #C9B98F")
- LIGHT: the practical light of that world (searchlight, desk lamp, sodium deck lamp, CRT glow, candle) + "#RRGGBB"
- GLYPH: one core metaphor object; VERBS: 5-7 verbs it can perform (lock, crack, sink, fill, split ...)
- SPINE: the recurring object that shows story progress (ledger, countdown, scorecard, logbook, depth gauge ...)
- PLAYERS: the form the actors take as objects (passport pages, crew cards, chess pieces, ballot slips ...)
- ROLES: 2-5 semantic colour roles the story needs, "role — #RRGGBB" (us / them / signal / insider / gain / loss ...)
- EVIDENCE: which REAL material exists for this story: any of archive_film, photos, documents, data, maps, interviews
- SOUND: 3-4 diegetic sounds of the materials (telex clicks, sonar ping, stamp thump ...)
- TONE: one of tragedy, menace, irony, wonder, scandal, triumph
- HOOK: the one image + one number the first 10 seconds must show
- MODES: 3-5 story modes the film switches between (PRESENT, ARCHIVE, EVIDENCE, MECHANISM, PAST, SYSTEM, SCENE, MEMORY ...)
- PLACES_IN_HOOK: how many named places the first 10 seconds can show (0-7)
- REALITY: modern, mixed or archive (archive = mostly black-and-white / old photographs)
- FONT_CLASSES: 2-3 of condensed_din, heavy_condensed, neo_grotesk, geometric, heavy_grotesk, mono_typewriter, mono_plain, pixel_mono, transitional_serif, old_style, didone, wedge_serif, slab, slab_heavy, stencil (era + material)

Answer with ONLY this JSON: {{"concepts": [{{...}}, {{...}}, {{...}}]}}"""

CONCEPT_FIELDS = ("NAME", "MATERIALS", "LIGHT", "GLYPH", "VERBS", "SPINE", "PLAYERS", "ROLES", "EVIDENCE", "SOUND", "TONE",
                  "HOOK", "MODES", "PLACES_IN_HOOK", "REALITY", "FONT_CLASSES")


def _mat_name(m: str) -> str:
    return re.sub(r"\s*[—–-]+\s*#?[0-9A-Fa-f]{6}.*$", "", str(m)).strip().lower()


def validate_concepts(raw: list) -> tuple:
    """C1-C4 checks. Returns (kept concepts, problems)."""
    out, probs = [], []
    for c in raw or []:
        if not isinstance(c, dict):
            continue
        c = {k.upper(): v for k, v in c.items()}
        mats = [m for m in (c.get("MATERIALS") or []) if isinstance(m, str) and _hex(m)]
        if len(mats) < 3:
            probs.append(f"{c.get('NAME')}: < 3 materials with hexes (C2)")
            continue
        tone = str(c.get("TONE") or "").lower().strip()
        c["TONE"] = tone if tone in gr.TONES else "irony"
        c["MATERIALS"] = mats[:5]
        c["ROLES"] = [r for r in (c.get("ROLES") or []) if isinstance(r, str) and _hex(r)][:5]
        c["MODES"] = [str(m).upper().strip() for m in (c.get("MODES") or []) if str(m).strip()][:5]
        c["FONT_CLASSES"] = [f for f in (c.get("FONT_CLASSES") or []) if f in set(gr.FONT_CLASS.values())][:3]
        c["PLACES_IN_HOOK"] = max(0, min(7, int(c.get("PLACES_IN_HOOK") or 0)))
        if any(len(set(map(_mat_name, c["MATERIALS"])) & set(map(_mat_name, o["MATERIALS"]))) > 1 for o in out):
            probs.append(f"{c.get('NAME')}: shares > 1 material with another concept (C1)")
            continue
        out.append(c)
    return out, probs


def concepts(engine, title: str, lang: str = "en", minutes: int = 12, brief: str = "", log=print) -> list:
    """Three material worlds from Claude (one call); offline fallback when no engine or the reply is unusable."""
    if engine is not None:
        p = PROMPT_CONCEPT.format(title=title, lang=lang, minutes=minutes,
                                  brief=f"\nTHE CREATOR'S BRIEF (overrides everything, C5): {brief}" if brief else "")
        for attempt in range(2):
            try:
                raw = engine.claude(p if attempt == 0 else p + "\n\nOnly the JSON object.",
                                    getattr(engine, "SCRIPT_MODEL", None), max_tokens=6000)
            except Exception as e:                           # noqa: BLE001
                log(f"  concept call failed: {e}")
                break
            cs, probs = validate_concepts(_json_obj(raw).get("concepts"))
            if probs:
                log("  concept checks: " + "; ".join(probs))
            if cs:
                return cs
    return offline_concepts(title)


# offline material worlds (no model): name | genres | materials | light | glyph: verbs | spine | players | roles |
# evidence | sound | tone | modes | font classes | reality
_WORLDS = """
Redaction Ledger|spy politics crime mystery|carbon-copy memo #E8E1CF; microfilm reel #3A3A36; redaction tape #121212; evidence locker tag #D9B26A|microfilm reader lamp #F2E6B8|redaction bar: cover, peel, burn, stamp, release|declassification ledger|index cards|official #9A9A92; documented #E0A030; classified #151515|documents photos archive_film|reader whirr, stamp thump, paper peel|scandal|PRESENT ARCHIVE EVIDENCE|mono_typewriter condensed_din transitional_serif|mixed
Engine Room|sea disaster history|riveted hull plate #3F4A4E; brass telegraph #B08D57; blueprint linen #2C4A6B; oilskin chart #C9B98F|sodium deck lamp #F4A646|engine-order telegraph: full ahead, stop, astern, flood, finish|knots dial|crew cards|record #D9A441; rust #8E3B23; sea #5B7A8A|archive_film photos documents maps|telegraph bell, hull groan, sonar ping|tragedy|PRESENT PAST MECHANISM|condensed_din slab transitional_serif|archive
Cleanroom Glass|tech money science|server-rack steel #2B2F36; cleanroom glass #CFE3E8; term-sheet paper #F1EEE6; ticker LED #FF5A3C|monitor glow #7FB8FF|the cursor: blink, select, drag, copy, delete|ownership bar|chips on a board|founder #3D7BFF; investor #F2B33D; public #9AA3AE|documents data photos interviews|relay click, fan hum, key tap|irony|PRESENT SYSTEM EVIDENCE|neo_grotesk mono_plain|modern
Gold Leaf Sand|money geo history|desert sand #D8B98A; gold leaf #C9A23A; dredger steel #4E5A62; pearl shell #EDE6DA|low desert sun #FFB65C|the dredge bucket: scoop, pile, raise, pour, sink|skyline height bar|pearl boxes|old money #C9A23A; borrowed #4F8FC0; risk #C0392B|photos archive_film maps data|surf hiss, crane clank, coin chime|triumph|PAST PRESENT SYSTEM|didone geometric|mixed
Courtroom Linen|crime politics history|court ledger paper #EFE8D6; walnut bench #4A3426; red wax seal #A3241D; brass scale #B89B5E|tall window daylight #F3EBD9|the scale: tip, weigh, balance, break|verdict ledger|witness slips|prosecution #A3241D; defence #2F5C8A; jury #8C8C80|documents photos archive_film|gavel knock, page turn, pen scratch|scandal|SCENE EVIDENCE MEMORY|old_style mono_typewriter|archive
Ops Map Room|war politics geo history|plotting table felt #2F4A3A; acetate overlay #DDE7E2; grease pencil #E2462B; brass dividers #A88A4F|green-shaded lamp #CFE6A0|the grease-pencil arrow: advance, encircle, cut, retreat|front-line counter|unit blocks|own #3D6FB0; enemy #C8402E; neutral #B9B39A|maps archive_film photos documents|teleprinter chatter, map pin, distant shell|menace|PRESENT MAP ARCHIVE|stencil condensed_din mono_typewriter|archive
Neon Ledger Night|crime money tech|wet asphalt #1A1D22; neon tube glass #FF3E8A; cash band paper #C8D9B0; pager LCD #9FB88A|neon sign #FF3E8A|the cash band: wrap, split, launder, burn|laundering ladder|pager screens|dirty #FF3E8A; clean #3EE6C8; seized #F2C14E|documents data photos|pager beep, cash counter, rain hiss|menace|SCENE SYSTEM EVIDENCE|heavy_condensed pixel_mono|modern
Field Notebook|science history mystery|graph paper #EEF1EA; field notebook leather #6B4A2E; specimen glass #CFE0DC; pencil graphite #4A4A4A|north-light window #F2F4F0|the specimen pin: fix, label, compare, discard|observation log|specimen cards|known #4A7F5C; unknown #C8792E; disproved #9B9B9B|photos documents data|pencil scratch, glass clink, page flip|wonder|SCENE MECHANISM MEMORY|transitional_serif mono_plain|mixed
Concrete Bunker|war spy politics|poured concrete #8A8A84; steel blast door #4D5254; teletype paper #F0EBDD; red alert bulb #D7261E|caged bulb #FFD27A|the blast door: seal, wheel, open, breach|countdown clock|teletype strips|alert #D7261E; command #E8E2D0; target #F2A93B|archive_film documents photos maps|klaxon, door wheel, teletype|menace|PRESENT ARCHIVE SYSTEM|stencil mono_typewriter heavy_condensed|archive
Velvet Theatre|culture biography history|red velvet #6E1423; gilt frame #B8923A; programme paper #EFE3C8; spotlight gel #F7D9A0|follow spot #FFE8B0|the curtain: rise, fall, part, close|act counter|programme cards|star #F2C14E; rival #7A4FA0; public #D9CBB0|photos archive_film interviews documents|applause swell, curtain rope, piano key|triumph|SCENE MEMORY ARCHIVE|didone wedge_serif|mixed
Ice Core Lab|science disaster geo|ice core #CFE6F2; stainless bench #A7ADB2; sample tube #F4F4F0; thermal map #E8562F|cold LED panel #DDF1FF|the core sample: drill, cut, read, melt|temperature line|sample tubes|cold #4FA3D9; warm #E8562F; record #F2F2F2|data maps photos|drill whine, ice crack, wind|wonder|PRESENT MECHANISM PAST|geometric mono_plain|modern
Ballot Room|politics history culture|ballot paper #F2EFE6; tally board slate #2E3236; ink stamp #3A4FA0; party ribbon #C8402E|hall fluorescent #E8F0E8|the ballot slip: fold, cast, count, void|tally board|ballot slips|side A #3A4FA0; side B #C8402E; undecided #9E9E8E|documents photos archive_film data|stamp thud, crowd murmur, chalk tick|irony|SCENE SYSTEM ARCHIVE|slab condensed_din|mixed
"""
OFFLINE_WORLDS = []
for _ln in _WORLDS.strip().splitlines():
    _f = [x.strip() for x in _ln.split("|")]
    OFFLINE_WORLDS.append({
        "NAME": _f[0], "_genres": set(_f[1].split()), "MATERIALS": [m.strip().rsplit(" ", 1)[0] + " — " + m.strip().rsplit(" ", 1)[1] for m in _f[2].split(";")],
        "LIGHT": _f[3], "GLYPH": _f[4].split(":")[0], "VERBS": [v.strip() for v in _f[4].split(":")[1].split(",")], "SPINE": _f[5],
        "PLAYERS": _f[6], "ROLES": [r.strip().rsplit(" ", 1)[0] + " — " + r.strip().rsplit(" ", 1)[1] for r in _f[7].split(";")],
        "EVIDENCE": _f[8].split(), "SOUND": [s.strip() for s in _f[9].split(",")], "TONE": _f[10], "MODES": _f[11].split(),
        "FONT_CLASSES": _f[12].split(), "REALITY": _f[13], "PLACES_IN_HOOK": 3 if "geo" in _f[1] or "war" in _f[1] else 1,
        "HOOK": "the subject's defining object + the stake number", "_offline": True})


def offline_concepts(title: str) -> list:
    """Three distinct offline worlds ranked by genre fit, ties broken by the title's hash (no model, tests + audit)."""
    gs = genres(title)
    rs = random.Random(_seed("offline", title))
    ranked = sorted(OFFLINE_WORLDS, key=lambda w: (-len(w["_genres"] & gs), rs.random()))
    return [dict(w) for w in ranked[:3]]


# ═════════════════════════════════════════ SAMPLE (layer 2, bible §7 step C) ════════════════════════════════════════
SAMPLE_ORDER = ("stage", "map", "objects", "colour", "type", "container", "joint", "motion", "build", "captions",
                "texture", "structure", "hook", "info", "layout", "sound", "pacing", "frame")
_HINTS = (  # concept words -> genes they make more likely (the surface will be taken from that material)
    (r"paper|memo|ledger|card|linen|chart|notebook|ballot|programme|page|parchment|letter|file|dossier|receipt",
     {"A2", "A9", "B1", "B4", "I6", "J5", "M2", "K1", "K5", "D8"}, 1.6),
    (r"screen|monitor|led|crt|lcd|pager|ticker|glass|neon|cursor|terminal|display",
     {"A10", "A8", "B6", "B3", "I3", "I7", "J4", "J7", "D3", "M7"}, 1.6),
    (r"brass|steel|dial|gauge|telegraph|instrument|counter|clock|meter|scale|core|drill|door",
     {"B8", "M7", "K4", "A3", "K3", "B10"}, 1.5),
    (r"map|chart|route|border|coast|front|desert|sea|ocean|island|plotting", {"A5", "N2", "N5", "N9", "N1", "L3"}, 1.4),
    (r"board|wall|pin|string|cork|slate|tally", {"A11", "J8", "K3"}, 1.5),
    (r"film|reel|microfilm|newsreel|projector|negative", {"J6", "J2", "F7", "G7", "A10"}, 1.4),
    (r"velvet|gilt|marble|stone|plaster|bronze|statue|curtain", {"A7", "B10", "K8", "D6"}, 1.4),
    (r"sand|ice|water|smoke|fog|cloud|light|sun", {"A1", "G1", "F2", "N5", "H9"}, 1.3),
)
_EVIDENCE_HINTS = {"archive_film": {"J6", "J2", "J4", "F7", "G7", "L2"}, "documents": {"M10", "J7", "L5", "D2"},
                   "data": {"M1", "M2", "M7", "M6", "D10"}, "photos": {"B4", "J5", "N8", "B5"}, "maps": {"A5", "L3"},
                   "interviews": {"J4", "S3"}}
_MODE_STAGES = {"EVIDENCE": ("A2", "A9", "A11", "A10"), "MECHANISM": ("A3", "A4", "A1", "A8"), "SYSTEM": ("A3", "A8", "A1", "A5"),
                "ARCHIVE": ("A10", "A7", "A9"), "PAST": ("A10", "A7", "A2"), "MEMORY": ("A7", "A10", "A3"), "MAP": ("A5",),
                "TV-ERA": ("A10",), "INSIDE": ("A3", "A8")}
_PRESET_FREQ: dict = {}


def preset_freq() -> dict:
    """Share of shipped presets + v2 worlds + learned kits whose primary is each gene (the 80 % v3 must vary)."""
    if not _PRESET_FREQ:
        fps = [v for k, v in gr.atlas_fps().items() if not k.startswith("ref:")]
        for o in gr.ORDER:
            ps = [gr.prim(f, o) for f in fps if gr.prim(f, o) not in ("?",)]
            for gid in set(ps):
                _PRESET_FREQ[gid] = ps.count(gid) / max(1, len(ps))
    return _PRESET_FREQ


def priors(organ: str, ctx: dict, concept: dict, taste: dict = None) -> dict:
    text = " ".join(str(x) for k in ("MATERIALS", "LIGHT", "GLYPH", "SPINE", "PLAYERS") for x in
                    ([concept.get(k)] if isinstance(concept.get(k), str) else concept.get(k) or [])).lower()
    ev = ctx.get("evidence") or {}
    out = {}
    for gid, g in gr.GENES[organ].items():
        if g["path"] == "3D" and not ctx.get("threed"):
            continue
        if gid in ("V0", "V1", "V2", "V3", "V4", "OV1", "OV2", "OV3", "OV4", "KW") or "title_only" in g["tags"]:
            continue
        w = 1.0 + min(1.0, 0.35 * len(g["fits"] & set(ctx.get("genres") or ())))
        if ctx.get("tone") in g["avoid"] or (ctx.get("tone") == "tragedy" and gid in gr.TRAGEDY_BANS):
            continue
        for rx, genes, k in _HINTS:
            if gid in genes and re.search(rx, text):
                w *= 1 + (k - 1) * 0.6
        for e, genes in _EVIDENCE_HINTS.items():
            if gid in genes and ev.get(e):
                w *= 1.15
        if ctx.get("cpu_only"):
            w *= {"$$$": 0.4, "$$": 0.8}.get(g["cost"], 1.0)
        if organ not in ("captions", "frame"):                      # captions are Robin's rule (bottom), not identity
            w *= (1.0 - 0.3 * preset_freq().get(gid, 0.0))        # mild pressure off the presets' defaults (T0 does the rest)
        elif "loudcap" in g["tags"] and ctx.get("tone") not in ("irony", "scandal", "triumph"):
            w *= 0.4                                               # premium documentary captions stay calm
        w *= (taste or {}).get(gid, 1.0)
        out[gid] = max(0.02, w)
    if organ == "frame":
        out = {k: v * {"R1": 1.5, "R2": 0.8, "R3": 0.5}.get(k, 1.0) for k, v in out.items()}
    if organ == "captions":                                        # the calm sentence line is the premium default (y12, y15)
        out = {k: v * {"E1": 1.4, "E4": 0.6}.get(k, 1.0) for k, v in out.items()}
    if len(out) >= 6:                                              # G11 entropy floor: no gene > 22 % of an organ's prior mass
        for _ in range(3):
            tot = sum(out.values())
            out = {k: min(v, 0.22 * tot) for k, v in out.items()}
    if organ == "map":
        out["-"] = 0.6 if not (ev.get("maps") or ctx.get("places_in_hook", 0) >= 2) else 0.12
    if organ == "structure" and ctx.get("minutes", 12) < 6:
        out["-"] = 2.0
    return out


def _ok_so_far(g: dict, gid: str, organ: str, ctx: dict) -> bool:
    trial = dict(g)
    trial[organ] = {"p": gid, "s": []}
    r = gr.REQUIRES.get(gid)
    if r and not r[0](trial, ctx):
        return False
    allg = gr.ids(trial)
    for a, b, _why in gr.FORBIDS:
        if gid in a and allg & b or gid in b and allg & a:
            return False
    return len(gr.loud_layers(trial)) <= 2


def _pick(rs: random.Random, w: dict) -> str:
    tot = sum(w.values())
    x = rs.random() * tot
    for k, v in w.items():
        x -= v
        if x <= 0:
            return k
    return next(iter(w))


def _add(g: dict, organ: str, gid: str, ctx: dict) -> bool:
    """Add a secondary gene if the organ has room and every coupling still holds."""
    if not gid or gid == gr.prim(g, organ) or gid in gr.secs(g, organ) or len(gr.secs(g, organ)) >= gr.ORGANS[organ][3]:
        return False
    trial = json.loads(json.dumps(g))
    trial[organ]["s"].append(gid)
    r = gr.REQUIRES.get(gid)
    if r and not r[0](trial, ctx):
        return False
    allg = gr.ids(trial)
    if any(allg & a and allg & b for a, b, _ in gr.FORBIDS) or len(gr.loud_layers(trial)) > 2:
        return False
    g[organ]["s"].append(gid)
    return True


def draw_genome(rs: random.Random, concept: dict, ctx: dict, taste: dict = None) -> dict:
    g = {}
    for organ in SAMPLE_ORDER:
        w = {k: v for k, v in priors(organ, ctx, concept, taste).items() if k == "-" or _ok_so_far(g, k, organ, ctx)}
        g[organ] = {"p": _pick(rs, w) if w else "-", "s": []}
    if ctx.get("threed"):
        g["threed"] = {"p": _pick(rs, {q: 1.0 for q in gr.GENES["threed"]}), "s": []}
    modes = [m for m in ctx.get("modes") or [] if m in _MODE_STAGES]
    for k, m in enumerate(modes[:2]):                                    # mode stages tied to a named story role (A-R2)
        if rs.random() < (0.6 if k == 0 else 0.3):
            _add(g, "stage", rs.choice(_MODE_STAGES[m]), ctx)
    if rs.random() < 0.3:
        _add(g, "objects", _pick(rs, priors("objects", ctx, concept, taste)), ctx)
    for gid, p in (("D10", 0.45), ("D8", 0.35), (rs.choice(("D9", "D11")), 0.3)):
        if rs.random() < p:
            _add(g, "build", gid, ctx)
    _add(g, "captions", rs.choice(("OV1", "OV2", "OV3", "OV4")), ctx)    # other voices always get their own system
    if ctx.get("tone") != "tragedy" and rs.random() < 0.25:
        _add(g, "captions", "KW", ctx)
    if rs.random() < 0.5:
        _add(g, "joint", rs.choice(("F5", "F6", "F7", "F8", "F9", "F11")), ctx)
    if (ctx.get("evidence") or {}).get("archive_film") and rs.random() < 0.15:
        _add(g, "motion", "G7", ctx)
    _add(g, "texture", "V4" if "A9" in gr.ids(g, "stage") else _pick(rs, {"V0": 0.35, "V1": 0.2, "V2": 0.3, "V3": 0.15}), ctx)
    if rs.random() < 0.5:
        _add(g, "container", rs.choice(("J5", "J4", "J7", "J2")), ctx)
    if rs.random() < 0.3:
        _add(g, "info", _pick(rs, priors("info", ctx, concept, taste)), ctx)
    if rs.random() < 0.25:
        _add(g, "sound", _pick(rs, priors("sound", ctx, concept, taste)), ctx)
    return g


def concept_use(g: dict) -> list:
    """G7: organs that take a surface from the concept (stage plate, object family, glyph motif, spine, sound world)."""
    used = []
    if gr.prim(g, "stage") not in ("A6", "-"):
        used.append("stage<-MATERIALS")
    if gr.prim(g, "objects") not in ("-", "?"):
        used.append("objects<-PLAYERS")
    if gr.prim(g, "joint") in ("F4", "F9", "F3", "F11", "F6") or gr.prim(g, "build") in ("D8", "D11", "D12"):
        used.append("joint/build<-GLYPH")
    if gr.prim(g, "structure") != "-":
        used.append("structure<-SPINE")
    if gr.prim(g, "sound") != "-":
        used.append("sound<-SOUND")
    if gr.prim(g, "colour") in ("H1", "H4", "H5", "H6"):
        used.append("colour<-ROLES/MODES")
    return used


def card(g: dict) -> str:
    return " · ".join(gr.label(gr.prim(g, o)) + "".join(f"+{x}" for x in gr.secs(g, o)) for o in gr.ORDER
                      if gr.prim(g, o) not in ("-",))


def sample(concept: dict, ctx: dict, n: int = N_SAMPLES, keep: int = KEEP, seed: int = 0, history: list = (),
           mates: list = (), taste: dict = None) -> dict:
    """Draw n genomes, reject on couplings / T0 / T0c / batch-mates (T3), score, keep `keep` mutually different cards."""
    import novelty as nv
    atlas = gr.atlas_fps()
    rs = random.Random(seed)
    pri = {o: priors(o, ctx, concept, taste) for o in gr.ORDER}
    cands, seen = [], set()
    st = {"drawn": 0, "coupling": 0, "t0": 0, "t0c": 0, "mates": 0, "dupe": 0, "valid": 0}
    for _ in range(n):
        g = draw_genome(rs, concept, ctx, taste)
        st["drawn"] += 1
        if not gr.check(g, ctx)["ok"]:
            st["coupling"] += 1
            continue
        key = json.dumps(g, sort_keys=True)
        if key in seen:
            st["dupe"] += 1
            continue
        seen.add(key)
        t = nv.t0(g, history=list(history), atlas=atlas)
        if not t["t0c"]["pass"]:
            st["t0c"] += 1
            continue
        if t["fails"]:
            st["t0"] += 1
            continue
        md = min((nv.d0(g, m) for m in mates), default=1.0)
        if md < 0.50:
            st["mates"] += 1
            continue
        st["valid"] += 1
        pref = gr.prefer_score(g)
        use = concept_use(g)
        ll = 0.0
        for o in gr.ORDER:
            pw = pri.get(o) or {}
            if pw and gr.prim(g, o) in pw:
                ll += math.log(pw[gr.prim(g, o)] / (sum(pw.values()) / len(pw)))
        score = pref["score"] + 3 * min(t["margin"], 0.25) + 0.3 * len(use) + 0.15 * ll + 2 * min(md, 1.0) * bool(mates)
        cands.append({"genome": g, "score": round(score, 2), "t0": t, "use": use, "prefer": pref, "mates_d0": round(md, 3)})
    cands.sort(key=lambda c: -c["score"])
    kept = []
    for c in cands:
        if all(nv.d0(c["genome"], k["genome"]) >= 0.25 for k in kept):
            kept.append(c)
        if len(kept) >= keep:
            break
    return {"cards": kept, "stats": st}


# ═════════════════════════════════════════ CHOOSE (Claude's taste, §7 step D) ═══════════════════════════════════════
PROMPT_CHOOSE = """You are the art director of a premium documentary channel. The film's material world is chosen; code has drawn 8 valid style genomes from a grammar of measured techniques (every gene is a technique measured in a reference film). Pick the ONE that will make the best, most distinctive premium documentary for this title — taste, coherence with the material world, legibility, restraint. Not a template, not a TikTok edit.

TITLE: {title}
CONCEPT: {concept}

CARDS (organ gene: what it does):
{cards}

You may swap at most 2 genes of your pick for other gene ids of the SAME organ named in any card (code re-validates them). Name the look in 2-3 words (not a channel-like name). Write LOOK.md: one concept paragraph, 3 signature moments (when and how they appear), and notes for the director's device menu.

Answer with ONLY JSON: {{"pick": <card number>, "swaps": [{{"organ": "...", "gene": "..."}}], "name": "...", "look_md": "...", "why": "one sentence"}}"""


def _card_text(i: int, c: dict) -> str:
    g = c["genome"]
    rows = [f"CARD {i + 1} (score {c['score']}, nearest preset {c['t0']['nearest'][0][0]} d0 {c['t0']['nearest'][0][1]}):"]
    for o in gr.ORDER:
        p = gr.prim(g, o)
        if p in ("-", "?"):
            continue
        ge = gr.gene(p)
        extra = "".join(f" +{x}" for x in gr.secs(g, o))
        rows.append(f"  {o}: {p} {ge.get('name', '')}{extra} — {ge.get('recipe', '')[:110]}")
    return "\n".join(rows)


def _concept_text(c: dict) -> str:
    return json.dumps({k: c.get(k) for k in CONCEPT_FIELDS if c.get(k)}, ensure_ascii=False)


def choose(engine, title: str, concept: dict, cards: list, ctx: dict, log=print) -> dict:
    """Claude's pick (+ <= 2 swaps, re-validated by code); offline = the top-scored card."""
    import novelty as nv
    pick = {"i": 0, "genome": cards[0]["genome"] if cards else {}, "name": "", "look_md": "", "swaps": [],
            "why": "offline: drawn among the cards by score (no taste without a model)"}
    if engine is None and cards:                              # offline: softmax over the scores, seeded by the title
        rs = random.Random(_seed("choose", title))
        ws = [math.exp(c["score"] - cards[0]["score"]) for c in cards]
        pick["i"] = _pick(rs, {i: w for i, w in enumerate(ws)})
        pick["genome"] = cards[pick["i"]]["genome"]
    if engine is None or not cards:
        pick["name"] = " ".join(str(concept.get("NAME", "Look")).split()[:3])
        return pick
    p = PROMPT_CHOOSE.format(title=title, concept=_concept_text(concept),
                             cards="\n\n".join(_card_text(i, c) for i, c in enumerate(cards)))
    try:
        raw = _json_obj(engine.claude(p, getattr(engine, "SCRIPT_MODEL", None), max_tokens=5000))
    except Exception as e:                                   # noqa: BLE001
        log(f"  choose call failed: {e}")
        raw = {}
    i = int(raw.get("pick") or 1) - 1
    i = i if 0 <= i < len(cards) else 0
    g = json.loads(json.dumps(cards[i]["genome"]))
    done = []
    for sw in (raw.get("swaps") or [])[:2]:
        o, gid = str((sw or {}).get("organ", "")), str((sw or {}).get("gene", ""))
        if o in gr.ORDER and gid in gr.GENES.get(o, {}):
            trial = json.loads(json.dumps(g))
            trial[o]["p"] = gid
            trial[o]["s"] = [x for x in trial[o]["s"] if x != gid]
            if gr.check(trial, ctx)["ok"] and nv.t0(trial)["pass"]:
                g = trial
                done.append(f"{o}->{gid}")
            else:
                log(f"  swap {o}->{gid} rejected (couplings or T0)")
    return {"i": i, "genome": g, "name": str(raw.get("name") or concept.get("NAME") or "Look")[:40],
            "look_md": str(raw.get("look_md") or ""), "why": str(raw.get("why") or ""), "swaps": done}


# ═════════════════════════════════════════ SURFACE (layer 3, bible §5) ══════════════════════════════════════════════
LIGHT_STAGES = {"A2", "A7", "A8", "A9"}


def _lab(h: str):
    import numpy as np
    import novelty as nv
    from styleframe import rgb
    return nv.srgb_to_lab(np.array([rgb(h)], float))[0]


def _from_lch(L: float, C: float, hdeg: float) -> str:
    """CIELAB LCh -> sRGB hex (clipped)."""
    a, b = C * math.cos(math.radians(hdeg)), C * math.sin(math.radians(hdeg))
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200

    def inv(t):
        return t ** 3 if t ** 3 > 0.008856 else (t - 16 / 116) / 7.787
    X, Y, Z = 0.95047 * inv(fx), inv(fy), 1.08883 * inv(fz)
    r = 3.2404542 * X - 1.5371385 * Y - 0.4985314 * Z
    g = -0.9692660 * X + 1.8760108 * Y + 0.0415560 * Z
    bb = 0.0556434 * X - 0.2040259 * Y + 1.0572252 * Z

    def gam(c):
        c = max(0.0, min(1.0, c))
        return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return "#%02X%02X%02X" % tuple(int(round(gam(c) * 255)) for c in (r, g, bb))


def _lch(h: str) -> tuple:
    L, a, b = _lab(h)
    return float(L), float(math.hypot(a, b)), float(math.degrees(math.atan2(b, a)) % 360)


def de(a: str, b: str) -> float:
    import numpy as np
    import novelty as nv
    return float(nv.ciede2000(np.array([_lab(a)]), np.array([_lab(b)]))[0, 0])


def _sat(h: str) -> float:
    import colorsys
    from styleframe import rgb
    r, g, b = [x / 255 for x in rgb(h)]
    return colorsys.rgb_to_hsv(r, g, b)[1]


def _saturate(h: str, need: float) -> str:
    import colorsys
    from styleframe import rgb
    r, g, b = [x / 255 for x in rgb(h)]
    hh, s, v = colorsys.rgb_to_hsv(r, g, b)
    if s >= need:
        return h
    r, g, b = colorsys.hsv_to_rgb(hh, need, max(v, 0.55))
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def palette(concept: dict, genome: dict, rs: random.Random) -> dict:
    """§5.1: base from the concept's materials inside the measured range, ink, 1-2 accents, roles; grade numbers."""
    mats = [(_mat_name(m), _hex(m)) for m in concept.get("MATERIALS") or [] if _hex(m)] or [("plate", "#1B2A30")]
    light = gr.prim(genome, "stage") in LIGHT_STAGES
    lo, hi, cmax = (82, 95, 22) if light else (6, 22, 18)
    src = min(mats, key=lambda m: abs(_lch(m[1])[0] - (lo + hi) / 2) - 8 * (_lch(m[1])[1] > 4))
    L0, C0, h0 = _lch(src[1])
    base = _from_lch(min(hi, max(lo, L0)), min(cmax, C0), h0)
    ink = _from_lch(10 if light else 94, min(7, C0 * 0.4), h0)
    cands = [_hex(r) for r in concept.get("ROLES") or []] + [_hex(concept.get("LIGHT"))] + [m[1] for m in mats]
    need = 0.55 if light else 0.7
    acc = []
    for c in [c for c in cands if c]:
        c2 = _saturate(c, need)
        if de(c2, base) >= 30 and de(c2, ink) >= 30 and all(abs((_lch(c2)[2] - _lch(a)[2] + 180) % 360 - 180) >= 90 for a in acc):
            acc.append(c2)
        if len(acc) == 2:
            break
    if not acc:
        acc = [_from_lch(62, 70, (h0 + 160) % 360)]
    roles = {}
    if gr.prim(genome, "colour") in ("H1", "H5", "H6", "H4"):
        for r in concept.get("ROLES") or []:
            hx = _hex(r)
            if not hx:
                continue
            nm = _mat_name(r) or f"role{len(roles)}"
            tries = 0
            while any(de(hx, o) < 25 for o in list(roles.values()) + [base]) and tries < 12:
                Lr, Cr, hr = _lch(hx)                        # keep the meaning (hue): move lightness first, hue last
                hx = _from_lch(max(8, Lr - 12) if light else min(92, Lr + 12), max(Cr, 35), hr) if tries < 4 else \
                    _from_lch(Lr, max(Cr, 35), (hr + 47) % 360)
                tries += 1
            roles[nm] = hx
    h = gr.prim(genome, "colour")
    grade = {"floor_p1": rs.randint(10, 26) if h in ("H7", "H9") else rs.randint(2, 5), "p99": rs.randint(185, 232),
             "own_sat": round(rs.uniform(0.19, 0.35), 2), "archive": "untouched"}
    return {"base": base, "base_source": f"{src[0]} {src[1]}", "ink": ink, "accent": acc[0],
            "accent2": acc[1] if len(acc) > 1 else None, "roles": roles, "grade": grade, "light": light}


TYPE_ROLES = {   # type architecture (organ C) -> which class speaks which role
    "C1": {"display": "fact", "label": "fact", "caption": "fact", "quote": "fact"},
    "C2": {"display": "fact", "label": "fact", "caption": "caption", "quote": "human"},
    "C3": {"display": "document", "label": "document", "caption": "caption", "quote": "human"},
    "C4": {"display": "fact", "label": "human", "caption": "caption", "quote": "human"},
}


def fonts(concept: dict, genome: dict, rs: random.Random, avoid_pairs: set = frozenset()) -> dict:
    """§5.2: classes from the type gene + the concept's era/material classes; faces from the vetted pool covering
    en/cs/pl/de (language versions reuse the genome); pair novelty against the nearest presets; caps-only faces only
    where strings stay <= 4 words (display/labels)."""
    import styleframe as sf
    pool = {f for f in sf.font_pool("cs") if f in sf.font_pool("pl") and f in sf.font_pool("de")} - gr.LATIN_BANNED - {"Bangers", "Patrick Hand", "Caveat"}
    by_class = {}
    for f in sorted(pool):
        by_class.setdefault(gr.FONT_CLASS.get(f, ""), []).append(f)
    if gr.prim(genome, "type") == "C1":                     # one family for every word: it needs 2-3 weights + lowercase
        multi = {f for f, e in sf._scan().items() if len(e["faces"]) >= 2 or e.get("variable")}
        sans = {f for f in pool if f in multi and f not in gr.CAPS_ONLY and gr.FONT_CLASS.get(f) in ("neo_grotesk", "geometric", "condensed_din")}
        full = dict(by_class)
        by_class = {}
        for f in sorted(sans):
            by_class.setdefault(gr.FONT_CLASS.get(f, ""), []).append(f)
        for c in ("mono_typewriter", "mono_plain", "pixel_mono", "transitional_serif", "old_style", "didone"):
            by_class.setdefault(c, full.get(c, []))           # sources (mono) and quotes keep their own faces
    want = [c for c in concept.get("FONT_CLASSES") or [] if by_class.get(c)]
    roles = TYPE_ROLES.get(gr.prim(genome, "type"), TYPE_ROLES["C2"])

    def pick(job: str, prefer: list, exclude=()) -> str:
        allowed = [c for c in gr.CLASS_FAMILY[job] if by_class.get(c)]
        order = [c for c in prefer if c in allowed] + [c for c in allowed if c not in prefer]
        for c in order[:3] if prefer else order:
            fs = [f for f in by_class[c] if f not in exclude]
            if fs:
                return rs.choice(fs)
        return "Inter"
    disp = pick("display" if roles["display"] == "fact" else roles["display"], want if gr.prim(genome, "type") != "C1" else
                [c for c in want if c in ("neo_grotesk", "geometric", "condensed_din")] or ["condensed_din", "neo_grotesk", "geometric"])
    for _ in range(6):                                       # pair novelty (v2's trap: one approved pairing for every title)
        cap = disp if gr.prim(genome, "type") == "C1" else pick("caption", ["neo_grotesk", "geometric", "condensed_din"], exclude=(disp,) + tuple(gr.CAPS_ONLY))
        if (disp, cap) not in avoid_pairs:
            break
        disp = pick("display", [c for c in want if c != gr.FONT_CLASS.get(disp)] or want, exclude=(disp,))
    label = disp if roles["label"] == "fact" and gr.prim(genome, "type") in ("C1", "C2") else \
        pick(roles["label"] if roles["label"] in gr.CLASS_FAMILY else "fact", want, exclude=(disp,))
    mono = pick("document", [c for c in want if c.startswith("mono") or c == "pixel_mono"])
    quote = pick("human", [c for c in want if c in ("transitional_serif", "old_style", "didone")])
    if gr.prim(genome, "captions") == "E4" and gr.FONT_CLASS.get(cap) not in ("condensed_din", "heavy_condensed"):
        cap = rs.choice(by_class.get("condensed_din") or ["Oswald"])       # E4 needs a narrow face (<= 15 chars/line)
    cls = gr.FONT_CLASS.get(disp, "")
    case = "upper" if cls in ("condensed_din", "heavy_condensed", "stencil", "wedge_serif", "slab_heavy", "heavy_grotesk") else "title"
    tracking = {"condensed_din": 0.06, "heavy_condensed": 0.03, "stencil": 0.08, "wedge_serif": 0.12, "geometric": 0.02,
                "neo_grotesk": 0.0, "didone": 0.0, "old_style": 0.02, "slab": 0.02}.get(cls, 0.04)
    weight = 900 if cls in ("heavy_grotesk", "heavy_condensed", "slab_heavy") else 700 if cls in ("condensed_din", "geometric", "neo_grotesk") else 500
    return {"fonts": {"display": disp, "label": label, "caption": cap, "mono": mono, "quote": quote},
            "case": case, "tracking": tracking, "display_weight": weight,
            "families_on_screen_max": 2, "families_per_film": len({disp, label, cap, quote}) + 0}


def width_test(fonts_: dict, words: list, px: int = 64, max_w: int = 860) -> list:
    """§5.2.3: the longest words in the label face must fit a card; returns the words that overflow."""
    import styleframe as sf
    fo = sf.font(fonts_["label"], px, 700)
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    return [w for w in sorted(words, key=len, reverse=True)[:10] if d.textlength(w.upper(), font=fo) > max_w]


def surface(concept: dict, genome: dict, seed: int, avoid_pairs: set = frozenset()) -> dict:
    """§5: palette + fonts + sizes + motion + texture numbers, deterministic from the seed."""
    rs = random.Random(seed)
    pal = palette(concept, genome, rs)
    f = fonts(concept, genome, rs, avoid_pairs)
    big = gr.prim(genome, "stage") in ("A3", "A4", "A1") or gr.prim(genome, "joint") in ("F3", "F4", "F9")
    mo = gr.prim(genome, "motion")
    tx = gr.prim(genome, "texture")
    return {**pal, **f,
            "sizes_1080": {"title": rs.randint(160, 345) if big else rs.randint(75, 170), "label": rs.randint(29, 105),
                           "caption": rs.randint(31, 46), "source": rs.randint(10, 13), "year_to_month": 1.6,
                           "label_to_number": 0.52, "keyword_to_line": 2.4},
            "motion": {"drift_pct_s": round(rs.uniform(0.4, 1.3) if mo == "G5" else rs.uniform(0.8, 3.0), 2),
                       "pop_frames": rs.randint(3, 10), "overshoot_pct": rs.randint(3, 8) if mo == "G4" else 0,
                       "entrance_s": round(rs.uniform(0.6, 1.1), 2), "whip_s": 2.85 if mo == "G1" else round(rs.uniform(0.5, 1.1), 2),
                       "dissolve": "1 s linear" if gr.prim(genome, "joint") == "F2" else f"{rs.randint(1, 3)} f",
                       "stepped_fps": rs.choice((7.5, 10, 12)) if mo in ("G2", "G3") else None, "blur_above_pct_w_per_f": 1.5},
            "texture_n": {"halftone_px": round(rs.uniform(3.4, 9), 1) if tx in ("I1", "I2") else None, "angle": rs.randint(35, 45),
                          "mesh_px": round(rs.uniform(4.5, 7), 1) if tx == "I3" else None,
                          "scanline_px": round(rs.uniform(3, 4.5), 1) if tx in ("I4",) else None,
                          "grain_std": round(rs.uniform(0.4, 2.8), 2),
                          "vignette": {"V0": None, "V1": 0.45, "V2": 0.36, "V3": None, "V4": 0.19}.get(
                              next((x for x in gr.secs(genome, "texture") if x.startswith("V")), "V0"))},
            "seed": seed}


# ═════════════════════════════════════════ GATES (bible §8.1) ═══════════════════════════════════════════════════════
KIT_SHARE = {"A6": 0.05, "A1": 0.30, "A2": 0.30, "A8": 0.30, "A9": 0.30, "A10": 0.30, "A11": 0.30, "A3": 0.30,
             "A5": 0.50, "A7": 0.80, "A4": 0.80}


def render_estimate(genome: dict, minutes: int = 20) -> dict:
    share = KIT_SHARE.get(gr.prim(genome, "stage"), 0.3)
    if gr.prim(genome, "joint") == "F3":
        share = max(share, 0.8)
    if gr.prim(genome, "motion") in ("G2", "G3"):
        share *= 0.6                                        # stepped genes render only the unique frames
    f = minutes * 60 * 30 * share
    return {"kit_share": round(share, 2), "gpu_min": round(f * 0.22 / 60, 1), "cpu_min": round(f * 0.5 / 60, 1),
            "basis": "estimate from measured per-frame costs (README-TERRA), not an end-to-end benchmark"}


def gates(genome: dict, surf: dict, sheet: dict, ctx: dict, concept: dict) -> dict:
    import numpy as np
    from PIL import Image
    import styleframe as sf
    out = {}
    chk = gr.check(genome, ctx)
    out["G1_couplings"] = {"pass": chk["ok"], "why": chk["requires"] + chk["forbids"], "loud": chk["loud"]}
    fams = set(surf["fonts"].values())
    bad = [f for f in fams if not all(sf.font_probe(f, l) for l in LANGS)]
    per_frame = [len({b["font"] for b in s["boxes"] if b["role"] not in ("source", "map_label")}) for s in sheet["boxes"].values()]
    out["G2_fonts"] = {"pass": not bad and max(per_frame or [0]) <= 3 and len(fams - {surf["fonts"]["mono"]}) <= 3,
                       "faces": sorted(fams), "fail_lang": bad, "max_families_in_a_frame": max(per_frame or [0])}
    low = [(k, b["role"], b["contrast"]) for k, s in sheet["boxes"].items() for b in s["boxes"]
           if not b.get("partial") and b["role"] not in ("caption", "map_label", "source") and b["contrast"] < 4.5]
    out["G3_contrast"] = {"pass": not low, "low": low[:8]}
    hi = []
    for k, p in enumerate(sheet["frames"]):
        if k in (2, 6, 7):
            continue                                        # S3 / S7 / S8 carry the test footage and the test page
        a = np.asarray(Image.open(p).convert("L"), np.float32)
        if np.percentile(a, 99) > 235 and not sheet["boxes"][f"S{k + 1}"]["events"]:
            hi.append((f"S{k + 1}", int(np.percentile(a, 99))))
    out["G4_highlights"] = {"pass": len(hi) <= 1, "clipped": hi}
    fam_counts = []
    for k, p in enumerate(sheet["frames"]):
        if k in (2, 7):
            continue                                        # S3 / S8 = the test footage (not designed colour)
        hsv = np.asarray(Image.open(p).convert("HSV").resize((240, 135)), np.float32) / 255
        m = (hsv[..., 1] > 0.35) & (hsv[..., 2] > 0.15)
        if m.mean() < 0.01:
            fam_counts.append(0)
            continue
        hist = np.histogram(hsv[..., 0][m], bins=12, range=(0, 1))[0] / m.sum()
        fam_counts.append(int((hist > 0.08).sum()))
    out["G5_accents"] = {"pass": max(fam_counts or [0]) <= 3 and np.mean(fam_counts or [0]) <= 2.2, "hue_families": fam_counts}
    capb = []                                               # one caption track per frame: its union box
    for k, s in sheet["boxes"].items():
        bs = [b["box"] for b in s["boxes"] if b["role"] == "caption"]
        if bs:
            capb.append((k, [min(x[0] for x in bs), min(x[1] for x in bs), max(x[2] for x in bs), max(x[3] for x in bs)]))
    offc = [(k, round((bx[1] + bx[3]) / 2 / sf.H, 3)) for k, bx in capb if (bx[1] + bx[3]) / 2 < 0.80 * sf.H]
    intr = [(k, b["role"]) for k, s in sheet["boxes"].items() if any(c[0] == k for c in capb) for b in s["boxes"]
            if b["role"] not in ("caption", "source") and b["box"][3] > 0.80 * sf.H]
    out["G6_caption_band"] = {"pass": not offc and not intr, "off_band": offc, "labels_in_band": intr}
    use = concept_use(genome)
    out["G7_concept_used"] = {"pass": len(use) >= 4, "organs": use}
    paperish = gr.ids(genome) & {"A2", "A9", "B1", "B4", "J5", "A7"}
    out["G8_material_texture"] = {"pass": not (gr.prim(genome, "texture") == "I6" and not paperish)}
    est = render_estimate(genome, ctx.get("minutes", 20))
    out["G9_render_budget"] = {"pass": est["gpu_min"] <= 120, "estimate": est,
                               "cpu_only_offer_burst": est["cpu_min"] > 120}
    ev = ctx.get("evidence") or {}
    need = [x for x, k in (("M10", "documents"), ("J7", "documents"), ("N8", "photos"), ("B4", "photos")) if x in gr.ids(genome) and not ev.get(k)]
    out["G10_assets"] = {"pass": not need, "missing_material_for": need}
    hard = ("G1_couplings", "G2_fonts", "G3_contrast", "G6_caption_band", "G7_concept_used")
    out["pass"] = all(out[k]["pass"] for k in hard)
    out["soft_fail"] = [k for k in out if isinstance(out[k], dict) and not out[k].get("pass", True) and k not in hard]
    return out


# ═════════════════════════════════════════ VISION CRITIC (§8.2) — optional, one call ════════════════════════════════
PROMPT_CRITIC = ("This is the 8-frame style sheet of one documentary film look (hook, chapter device, narrator caption, "
                 "label mid-build, information device, map, document, a transition frozen mid-way). Score 1-5: "
                 "ONE_FILM (do the frames read as one designed film?), PREMIUM (would it pass next to premium documentary "
                 "channels, not a template?), LEGIBLE (at phone size), CONCEPT (can the title's world be guessed? title: {title}). "
                 "List AI_FLAGS seen (floating particles, lens flares, glossy gradients with no material, fake documents, "
                 "stroke+shadow+glow on one text, slide-deck layouts, same luminance everywhere) or []. "
                 'Answer ONLY JSON: {{"ONE_FILM": n, "PREMIUM": n, "LEGIBLE": n, "CONCEPT": n, "AI_FLAGS": [], "fix": "one sentence"}}')


def critic(engine, sheet_path: str, title: str) -> dict:
    try:
        raw = _json_obj(engine.claude_vision(PROMPT_CRITIC.format(title=title), [sheet_path], max_tokens=600))
    except Exception as e:                                   # noqa: BLE001
        return {"error": str(e)[:200], "pass": True}
    ok = int(raw.get("ONE_FILM") or 0) >= 4 and int(raw.get("PREMIUM") or 0) >= 4 and not raw.get("AI_FLAGS")
    return dict(raw, **{"pass": ok})


# ═════════════════════════════════════════ REPAIR after a judge verdict (§9.5) ═════════════════════════════════════
NO_REPAIR = ("captions", "frame")                             # Robin-rule / default organs are never pushed by the judge


def repair(genome: dict, against: list, concept: dict, ctx: dict, seed: int, history: list = (), mates: list = ()) -> tuple:
    """The judge called the look the same as `against` (atlas fingerprints): re-sample every organ the look shares
    with them (identical genes), keep the rest, re-validate couplings + T0 + T3. Returns (genome or None, organs)."""
    import novelty as nv
    same = [o for o in SAMPLE_ORDER if o not in NO_REPAIR and gr.prim(genome, o) not in ("-", "?")
            and any(nv.organ_d(genome, fp, o) == 0.0 or gr.prim(genome, o) == gr.prim(fp, o) for fp in against)]
    if not same:
        return None, same
    rs = random.Random(seed)
    for _ in range(80):
        h = json.loads(json.dumps(genome))
        for o in same:
            ban = {gr.prim(fp, o) for fp in against} | {gr.prim(genome, o)}
            h[o] = {"p": "-", "s": [x for x in h[o]["s"] if x not in ban]}
            w = {k: v for k, v in priors(o, ctx, concept).items() if k not in ban and k != "-" and _ok_so_far(
                {kk: vv for kk, vv in h.items() if kk != o}, k, o, ctx)}
            if w:
                h[o]["p"] = _pick(rs, w)
        if any(gr.prim(h, o) == "-" for o in same):
            continue
        if gr.check(h, ctx)["ok"] and nv.t0(h, history=list(history))["pass"] and \
                min((nv.d0(h, m) for m in mates), default=1.0) >= 0.50:
            return h, same
    return None, same


# ═════════════════════════════════════════ the pipeline (§7) ════════════════════════════════════════════════════════
def _atlas(log=print):
    import novelty as nv
    if not (nv.ATLAS_DIR / "features.json").exists():
        log("  building the preset atlas (first run, ~40 s) …")
        nv.build_atlas(log=log)
    return nv.load_atlas()


def look_of(name: str, genome: dict, surf: dict) -> dict:
    return {"name": name, "genome": genome, "surface": surf}


def design(engine, title: str, lang: str = "en", minutes: int = 12, threed: bool = False, history: list = (),
           mates: list = (), out_dir=None, judge_on: bool = True, critic_on: bool = True, brief: str = "",
           concepts_in: list = None, log=print) -> dict:
    import novelty as nv
    import styleframe as sf
    t_start = time.time()
    out_dir = Path(out_dir or HERE / "output" / "autostyle3" / slug(title))
    out_dir.mkdir(parents=True, exist_ok=True)
    atlas, feats = _atlas(log)
    cal = atlas["calibration"]
    cs = concepts_in or concepts(engine, title, lang, minutes, brief, log=log)
    log(f"  concepts: {[c.get('NAME') for c in cs]}" + (" (offline)" if cs and cs[0].get("_offline") else ""))
    tries = []
    for ci, concept in enumerate(cs):
        ctx = ctx_of(concept, title, lang, minutes, threed)
        smp = sample(concept, ctx, seed=_seed(title, ci), history=list(history), mates=list(mates))
        log(f"  concept {ci + 1} {concept.get('NAME')!r}: {smp['stats']} -> {len(smp['cards'])} cards")
        if not smp["cards"]:
            continue
        ch = choose(engine, title, concept, smp["cards"], ctx, log=log)
        order = [ch["genome"]] + [c["genome"] for k, c in enumerate(smp["cards"]) if k != ch["i"]]
        queue = order[:3]
        attempt = -1
        while queue and attempt < 5:
            genome = queue.pop(0)
            attempt += 1
            t0 = nv.t0(genome, history=list(history))
            near_presets = [n for n, _ in t0["nearest"] if not n.startswith("ref:")][:3]
            pairs = {(atlas["entries"][n]["surface"]["fonts"]["display"], atlas["entries"][n]["surface"]["fonts"]["caption"]) for n in near_presets}
            surf = surface(concept, genome, _seed(title, ci, attempt), pairs)
            name = ch["name"] if attempt == 0 else f"{ch['name']} ({attempt + 1})"
            sdir = out_dir / f"c{ci + 1}_a{attempt + 1}"
            sheet = sf.render(look_of(name, genome, surf), sdir, f"{name} — {title}")
            g = gates(genome, surf, sheet, ctx, concept)
            rec = nv.features(sheet["frames"], sheet["boxes"], surf)
            t1 = nv.t1(rec, feats, cal)
            res = {"title": title, "concept": concept, "genome": genome, "surface": surf, "name": name, "choice": ch,
                   "sheet": sheet["sheet"], "frames": sheet["frames"], "gates": g, "t0": t0, "t1": t1, "t2": None,
                   "critic": None, "stats": smp["stats"], "concept_i": ci, "attempt": attempt}
            log(f"    try {attempt + 1}: gates {'PASS' if g['pass'] else 'FAIL ' + str([k for k in g if isinstance(g[k], dict) and not g[k].get('pass', True)])}"
                f" · T0 min d0 {t0['min_d0']} ({t0['nearest'][0][0]}) · T1 {t1['min_d1']} vs q25 {t1['q25']} ({t1['nearest'][0][0]})")
            tries.append({k: res[k] for k in ("name", "concept_i", "attempt")} | {"gates": g["pass"], "t1": t1["pass"], "t0": t0["pass"]})
            if not (g["pass"] and t0["pass"] and t1["pass"]):
                continue
            if engine is not None and judge_on:
                res["t2"] = nv.judge(engine, sheet["sheet"], [n for n, _ in t1["nearest"]], t1["far"],
                                     lambda n: str(nv.ATLAS_DIR / "sheets" / f"{n.replace(':', '_')}.jpg"), sdir)
                log(f"    T2 judge: {[r['answer'] + (':' + r['same_as'] if r['same_as'] else '') for r in res['t2']['runs']]}"
                    + "".join(f"\n      why: {r['why'][:220]!r}" for r in res["t2"]["runs"] if r["answer"] != "NONE"))
                tries[-1]["t2"] = [(r["answer"], r["same_as"]) for r in res["t2"]["runs"]]
                if not res["t2"]["pass"]:
                    named = sorted({r["same_as"] for r in res["t2"]["runs"] if r["same_as"]})
                    afp = gr.atlas_fps()
                    fixed, organs = repair(genome, [afp[n] for n in named if n in afp], concept, ctx,
                                           _seed(title, ci, attempt, "repair"), history, mates)
                    if fixed is not None:
                        log(f"    repair: re-sampled {organs} away from {named}")
                        queue.insert(0, fixed)
                    continue
            if engine is not None and critic_on:
                res["critic"] = critic(engine, sheet["sheet"], title)
                log(f"    critic: {json.dumps({k: res['critic'].get(k) for k in ('ONE_FILM', 'PREMIUM', 'LEGIBLE', 'CONCEPT', 'AI_FLAGS')})}")
            res["device_menu"] = gr.device_menu(genome, concept)
            res["render_estimate"] = render_estimate(genome, max(minutes, 20))
            res["seconds"] = round(time.time() - t_start, 1)
            res["tries"] = tries
            return res
    return {"title": title, "error": "no look passed the gates and novelty tests", "tries": tries,
            "seconds": round(time.time() - t_start, 1)}


# ═════════════════════════════════════════ BIND (§7 step H) ═════════════════════════════════════════════════════════
def bind(job, res: dict, live: bool = False) -> Path:
    """job/auto_style_v3.json (live=False, the default until the integrator switches) or job/auto_style.json with
    {"auto": {"v": 3, ...}}; LOOK.md beside it. Never touches a running job: callers pass a test job folder."""
    job = Path(job)
    job.mkdir(parents=True, exist_ok=True)
    keep = ("title", "name", "concept", "genome", "surface", "sheet", "gates", "device_menu", "render_estimate")
    auto = {k: res.get(k) for k in keep}
    auto["impl"] = impl_map(res.get("genome") or {})
    auto.update({"v": V, "reg_version": gr.VERSION, "captions_pos": "bottom",
                 "novelty": {"t0": res.get("t0"), "t1": res.get("t1"), "t2": res.get("t2"), "critic": res.get("critic")}})
    auto["concept"] = {k: v for k, v in (auto.get("concept") or {}).items() if not k.startswith("_")}
    p = job / (FILE if live else "auto_style_v3.json")
    p.write_text(json.dumps({"auto": auto}, ensure_ascii=False, indent=1, default=_jd), encoding="utf-8")
    ch = res.get("choice") or {}
    (job / "LOOK.md").write_text(f"# {res.get('name')} — {res.get('title')}\n\n{ch.get('look_md') or ''}\n\n"
                                 f"Genome: {card(res.get('genome') or {})}\n", encoding="utf-8")
    return p


def impl_map(genome: dict) -> dict:
    """Which genes today's renderers already draw (grammar 'impl' = the v2 id: text:typewriter, fx:flash_white,
    maps:twotone, terra, meridian …) and which need the gram runtime (bible §12.1-12.2). For the integrator."""
    have, need = {}, []
    for gid in sorted(gr.ids(genome)):
        im = gr.gene(gid).get("impl")
        if im:
            have[gid] = im
        else:
            need.append(gid)
    return {"rendered_today": have, "needs_gram_runtime": need,
            "share_ready": round(len(have) / max(1, len(have) + len(need)), 2)}


# ═════════════════════════════════════════ command line ═════════════════════════════════════════════════════════════
def _engine():
    import make_video as mv
    return mv


def _cli(argv: list) -> int:
    import novelty as nv
    opts = {"--out": None, "--lang": "en", "--minutes": "12", "--seed": "0", "--batch": None}
    titles, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a in opts and i + 1 < len(argv):
            opts[a] = argv[i + 1]
            i += 2
            continue
        if not a.startswith("--"):
            titles.append(a)
        i += 1
    if opts["--batch"]:
        titles += [t.strip() for t in Path(opts["--batch"]).read_text(encoding="utf-8").splitlines() if t.strip()]
    if not titles:
        print(__doc__)
        return 2
    out = Path(opts["--out"] or Path.cwd() / f"autostyle3_run_{time.strftime('%H%M%S')}")
    out.mkdir(parents=True, exist_ok=True)
    engine = None if "--offline" in argv else _engine()
    done, mates = [], []
    for t in titles:
        print("=" * 100 + f"\nTITLE: {t}")
        res = design(engine, t, opts["--lang"], int(opts["--minutes"]), threed="--3d" in argv, mates=mates,
                     out_dir=out / slug(t)[:60], judge_on="--no-judge" not in argv, critic_on="--no-judge" not in argv)
        if res.get("error"):
            print("  FAILED:", res["error"], res.get("tries"))
            continue
        bind(out / slug(t)[:60] / "job", res)
        mates.append(res["genome"])
        done.append(res)
        print(f"  LOOK: {res['name']} · {card(res['genome'])}\n  sheet: {res['sheet']} ({res['seconds']} s)")
    if len(done) > 1:
        sp = nv.spread([r["genome"] for r in done])
        print("T3 pairwise d0:", json.dumps([[round(x, 2) for x in row] for row in sp["matrix"]]), "min", round(sp["min"], 3))
    (out / "summary.json").write_text(json.dumps([{k: r.get(k) for k in ("title", "name", "genome", "surface", "sheet", "t0",
                                                                           "t1", "t2", "critic", "gates", "seconds", "tries",
                                                                           "stats", "concept", "choice", "render_estimate")}
                                                  for r in done], ensure_ascii=False, indent=1, default=_jd), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
