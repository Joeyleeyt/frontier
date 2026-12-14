#!/usr/bin/env python3
"""autostyle.py — "Let AI create the style for you" (v2): a whole design system designed for one title.

v1 changed a few colours and a font on top of an unchanged look — every film still looked like every other one.
v2 designs the film's GENOME (SPEC 7.4) from the registries every module exports (lookreg/):

  A  analyse()   the title read closely (+ free probes: Wikipedia summary, a flat YouTube search): genre and tone
                 tags, era, places, people, brands, concrete nouns, how much real footage exists and how sharp,
                 the channels that hold it, tragedy or not, the title's language, its one honest colour
  B  concepts()  three DISTINCT visual concepts (a world, an opening, a hero device, a footage frame, a grade, a
                 glow, a music vibe); CODE picks the first that clears the anti-repeat memory
  C  genome      the chosen concept + menus PRE-FILTERED in code (fits / avoid / requires / excludes / tier /
                 tragedy / language / status) -> at most 10 overrides of the world's defaults + the per-title content
                 (footage brief, official channels, signature devices, music per act, notes). Validated, then
                 REPAIRED deterministically (next allowed id; identity repair for the anti-repeat distance)
  build()        the documentary channel's style + every lookreg.<ws>.adapt(genome) fragment merged (one writer per
                 look key; brain fallbacks only where a module has no adapt yet) + the brain's own keys: palette
                 (accent derived from the subject by code, WCAG >= 4.5), title face, an explicit look.cinema, the
                 opening as pacing.hook_notes, scene shares, real_share -> AI pictures, thumbnail, signature devices
  D  bind()      after the outline (called from director.draft): chapter moods -> grade per act + the music phrase
                 of every mood the writer used

Anti-repeat memory: ~/.frontier/autostyle_history.json — the last 12 looks per channel; a new genome differs on >= 6
of the 12 identity axes (lookreg.worlds.IDENTITY_AXES) from each of the last 5, and on >= 8 from plain Documentary
and from the v1 look. A language version of a title reuses its genome (key = slug of the source title:
AUTOSTYLE_SOURCE_TITLE or job/source_title.txt). job/auto_style.json carries "auto": {"v": 2, "genome", ...};
restore() re-registers it on a re-render and returns "" for a v1 file, so the run designs a v2 look instead.

v22 (2026-10-04) — the creator's brief and every asset:
  The creator's extra instructions (make_video._EXTRA) are the HIGHEST-priority input: lookreg.brief reads them (call
  A's brief_reading decides what is a LOOK — content such as "mention X" pins nothing; without a reading, only the
  creator's look sentences count); the pins win over the concept, C's overrides, world-only lists, the anti-repeat
  repair and the taste gates — never over lookreg.brief.HARD_RULES (truth, no burned-in source text, captions at the
  bottom, no repeated footage). A, B and C see the brief; genome["brief"] / auto_style.json "auto"."brief" record what
  was applied and what was not. restore() and genkit_sync() give an empty re-render its brief back (keep_brief).
  The genome also carries an ASSET PALETTE (lookreg.assets: light leak, film dust, VHS tape + scanlines, old TV sets,
  plus the film's skins) — 3-6 entries, each on a motivated where/when, validated by the catalog, never wallpaper
  unless the brief asks; build() turns it into look.overlay / overlay_png / dust / leak, look.cinema and fx
  transitions. A title kit's look_overrides.json may carry "assets" too. genkit_brief(job) = the block for a kit
  designer; genkit_brief(job, engine, "scenes") = the look note kits.design adds to its scene prompt.

v22 (2026-10-04) — the style LEARNED from a viral reference (reflearn.py, Robin: "najdeš virální video v tom niche ...
naučíš se ten styl"): make() calls learn_style() after the design — a fitting reference in Frontier/learned/ is reused
in seconds, else ~20 min of research -> watch -> STYLE spec -> a kit written for the title -> validation; the kit
becomes <job>/genkit/ (laid on by genkit()) and the genome is re-validated around the learned wants (the brief still
wins). genome["learned"] records the reference, minutes and $. AUTOSTYLE_LEARN=0 off, =library reuse only.

2026-10-16 (Robin on the plain Hamhung ✨ film: "the edit must be mega good"): every ✨ look carries the XEDIT edit
library (_xedit_default: look.v6.xedit; a film over 12 min stays measured — ~15 % compositions, no voice speed-up, its
own cut rhythm; AUTOSTYLE_XEDIT=0 off), an effects floor (_fx_floor: >= 2 transitions and >= 2 footage treatments), and
restore() brings an older look up to that once (upgrade(); AUTOSTYLE_XEDIT_UPGRADE=0 keeps it). A learn that found
nothing records why (genome["learned"] "failed"); one stopped for an ACCESS reason (YouTube refused, no video-model key,
the render gate, the budget, the model) is tried again on a later render once the cause may be gone (relearn_if_due;
AUTOSTYLE_LEARN_RETRY=0 never).

2026-10-23 (speed night, Fr-P4; AUTOSTYLE_LEARN_BG=1, default off): the learn in the BACKGROUND — make(background=True)
registers the designed look at once as the provisional look (final name, XEDIT palette + brand kit chosen once), the
learn runs in a thread while make_video writes the script and starts the voice and the footage, and join_learn() (one
join, before anything draws) lays the learned look on under the same name and brand kit, keeping the provisional value
of every key the script / voice / footage already read (look_digests, BG_PATHS; auto.learn_bg records it).

    python3 autostyle.py "How FTX Lost $8 Billion Overnight" ["another title" ...]   paid dry run (prints analysis,
                         the 3 concepts, the genome, identity distances, the style diff; nothing saved in the job)
    python3 autostyle.py --offline "title"      canned genome, no model call (keyword analysis + world defaults)
         options: --minutes N, --history PATH (default for the CLI: a test history next to the output), --out DIR,
                  --no-probes, --brief "the creator's extra instructions" (for the titles after it),
                  --channel NAME (default documentary; 3d = the reduced 3D genome), --3d / --no-3d (the job's 3D
                  switch; default the channel's own, job_3d())
    python3 autostyle.py --sheet OUT.jpg [run/*.json]   review sheet of every world (or of the genomes of a run)

Switch: the "Let AI create the style for you" toggle in the app, run_custom(auto_style=True/False), or AUTO_STYLE=0/1.
The 3d channel gets a reduced genome (3D preset, text, maps, music, palette) only with AUTOSTYLE_3D=1 or
"auto_style": true in styles/3d.json (plumbing; the threed workstream builds the presets).

3D + archival film (2026-10-04, Robin on fern's Anthropoid sample: "wtf to je extrémně dobrý"): the world
nocturne_dossier (lookreg.worlds — blue-night 3D reconstruction, clean B&W newsreel, dossier desk) is offered ONLY to a
job that draws 3D (job_3d(): the channel's 3D switch with the job's Options ticks from <job>/run_spec.json;
AUTOSTYLE_JOB_3D=1/0 for tests) AND a story with real archival film (footage_reality archive / mixed, 1914-1991) — its
entry "requires", checked in every world menu (_ctx "threed") and again wherever a world arrives without one (the brief,
a learned style, a kept genome: _world_needs_ok). On the reduced 3D genome it also keeps the fx + footage fragments
(mono grade, finish, film-gate treatment, footage floors) and its world look keys (look.threed archive keys, archive-first
sources, the corner credit) and switches YouTube on (features auto_own) — as for a genome that learned fern_nocturne.
"""

import copy
import colorsys
import hashlib
import inspect
import json
import os
import re
import sys
import threading
import time
import unicodedata
from pathlib import Path


def _claude_kind(engine, kind: str, job=None):
    """Token diet: `with _claude_kind(engine, "<kind>"):` names the kind of the Claude calls inside (the engine's
    claude_step, which meters them per kind); nothing on an engine without it."""
    cs = getattr(engine, "claude_step", None)
    if isinstance(cs, type):
        try:
            return cs(kind, job=job) if job is not None else cs(kind)
        except Exception:                                    # noqa: BLE001 - naming a call never stops it
            pass
    import contextlib
    return contextlib.nullcontext()


HERE = Path(__file__).resolve().parent
FONT_DIR = HERE / "assets" / "fonts"
KIT_DIR = HERE / "assets" / "kits"
MUSIC_DIR = HERE / "assets" / "music"
FILE = "auto_style.json"
PREFIX = "auto-"
V = 2
CHANNELS = ("documentary",)              # channels that design a look per title (a style can opt in: "auto_style": true)
THREED_CHANNELS = ("3d",)                # reduced genome, only when switched on (see offered())
NEVER = ("3d", "almanac", "strata", "folio")
PRESENTER_KITS = ("frontline", "pulse")
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
SAFE_FILTER = re.compile(r"^[a-z0-9=:.,_ -]{1,240}$")
MOOD_RX = re.compile(r"^[a-z]{3,16}$")
HISTORY_KEEP, RECENT_N, MIN_RECENT, MIN_BASE, MAX_OVERRIDES = 12, 5, 6, 8, 10
REAL_SHARES = (1.0, 0.9, 0.8, 0.7, 0.5)
REALITIES = ("modern", "mixed", "archive", "scarce")
LANGS = ("en", "cs", "pl", "de")
GENRES = ("true_crime", "espionage", "war", "history_old", "history_modern", "tech", "business", "finance_scandal",
          "science", "space", "disaster", "sports", "mystery", "biography", "geopolitics", "regime", "internet",
          "gaming", "nature", "health", "crime_org", "politics", "culture")
TONES = ("tragedy", "serious", "tense", "curious", "upbeat", "playful", "nostalgic")
REAL_ONLY_TAGS = {"regime", "politics", "true_crime"}          # SPEC 7.8: real footage only
CREATIVE_FOR_DOC = {"dateline": "date", "number": "number", "chart": "bar_chart", "timeline": "timeline",
                    "quote": "quote", "pivot": "statement", "question": "statement", "social": "social",
                    "place": "place", "pull": "quote", "table": "compare_table"}
# the creative kit draws a v2 look's graphics only when it can draw what docgfx draws today (numbers, timelines,
# charts, the social graphic Robin's standing rule needs) and its core scenes passed review (reviewer B1, 10-03)
CREATIVE_NEEDS = ("number", "timeline", "bar_chart", "social")
CREATIVE_CORE = ("title", "chapter", "person", "place", "date", "quote", "statement", "document", "evidence_board",
                 "list")
WORDFLASH_CAPTIONS = ("pill",)       # the said word lights up: a TikTok device (DOCUMENTARY-LOOK.md rule 10)
# axes the C reply / the concept / the identity repair may only move INSIDE the world's own lists (reviewer B3:
# glass_tower and trading_floor were overridden into scope bars they do not list); "off" captions and an in-bar
# caption position are always a real choice
WORLD_ONLY = {"frame": (), "grade": (), "captions_mode": ("off",), "captions_pos": ("in_bar",)}
# the identity axes a viewer SEES on every real shot / every graphic: a new film must change >= 3 of them against
# each of the last two films and against plain Documentary (the other axes alone cannot game the distance)
VISIBLE_AXES = ("frame", "grade", "text_hero", "map", "glow", "motion")
MIN_VISIBLE, MIN_OLDER = 3, 4        # ... and >= 4 of the 12 axes against every older film of the 12 remembered
DARK_MAP_SKINS = ("midnight", "terrain")                       # skins whose pin / route take the on-dark accent
LIGHT_MAP_SKINS = ("paper", "clean", "chart", "heat")          # ... the darker on-paper accent (film / twotone keep theirs)
TRAGIC_WORDS = re.compile(
    r"\b(chernobyl|fukushima|holocaust|genocide|massacre|massacred|killed|killing|deaths?|dead|dying|victims?|"
    r"disaster|tragedy|tragic|crash|sinking|sank|titanic|bombing|shooting|murders?|murdered|famine|plague|"
    r"pandemic|tsunami|earthquake|hiroshima|nagasaki|evacuation|meltdown|terror|atrocity|"
    r"katastrof\w*|tragédi\w*|zemřel\w*|vražd\w*|obět\w*|katastroph\w*|opfer|mord\w*)\b", re.I)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# small helpers
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _clip(v, n: int) -> str:
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    return v if len(v) <= n else v[: n - 1].rsplit(" ", 1)[0] + "…"


def _clean(v, n: int) -> str:
    return _clip(re.sub(r"[\x00-\x1f\x7f]+", " ", str(v or "")), n)


def _lines(v, n: int = 8, w: int = 260) -> list:
    if isinstance(v, str):
        v = v.splitlines()
    out = []
    for x in (v if isinstance(v, (list, tuple)) else []):
        x = re.sub(r"[\x00-\x1f\x7f]+", " ", str(x)).strip(" -•*\t")
        if x:
            out.append(_clip(x, w))
    return out[:n]


def _strs(v, n: int, w: int = 80) -> list:
    out = []
    for x in (v if isinstance(v, (list, tuple)) else []):
        if isinstance(x, (str, int, float)) and str(x).strip():
            s = _clean(x, w)
            if s and s.lower() not in {o.lower() for o in out}:
                out.append(s)
    return out[:n]


def _json_obj(text) -> dict:
    """The first JSON object in a reply, whatever surrounds it (fences, a sentence before it)."""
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


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _fold(s).lower()).strip("-")[:28].strip("-") or "look"


def title_slug(s: str) -> str:
    """The key a title (and every language version made from it) is remembered under."""
    return re.sub(r"[^a-z0-9]+", "-", _fold(s).lower()).strip("-")[:72].strip("-") or "untitled"


def _num(v, lo, hi, default):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _first(v, default=""):
    if isinstance(v, (list, tuple)):
        return v[0] if v else default
    return v if v not in (None, "") else default


# ── colour (stdlib) ──────────────────────────────────────────────────────────────────────────────────────────────
def _rgb(h: str) -> tuple:
    h = str(h).strip().lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _to_hex(rgb) -> str:
    return "#" + "".join(f"{int(round(max(0.0, min(1.0, c)) * 255)):02X}" for c in rgb)


def _lum(h: str) -> float:
    """WCAG relative luminance of #RRGGBB."""
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(h)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _mix(a: str, b: str, p: float) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return _to_hex([x + (y - x) * p for x, y in zip(ra, rb)])


def _hexok(v) -> str:
    s = str(v or "").strip()
    return s.upper() if HEX.match(s) else ""


def _ass(h: str) -> str:
    """#RRGGBB -> the subtitle renderer's &HBBGGRR&."""
    return f"&H{h[5:7]}{h[3:5]}{h[1:3]}&".upper()


def _lighten_to(c: str, ground: str, need: float, up: bool = True) -> str:
    """c moved in lightness (same hue and saturation) until it reaches `need` contrast on the ground."""
    r, g, b = _rgb(c)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    for _ in range(60):
        cand = _to_hex(colorsys.hls_to_rgb(h, l, s))
        if contrast(cand, ground) >= need:
            return cand
        l = min(0.97, l + 0.015) if up else max(0.03, l - 0.015)
    return _to_hex(colorsys.hls_to_rgb(h, l, s))


def _hue(h: str) -> tuple:
    r, g, b = _rgb(h)
    hh, _l, ss = colorsys.rgb_to_hls(r, g, b)
    return hh * 360.0, ss


def _near_hue(a: str, others) -> bool:
    """True when accent a sits within 28 degrees of hue of one of the other (saturated) accents."""
    ha, sa = _hue(a)
    for o in others or []:
        o = _hexok(o)
        if not o:
            continue
        ho, so = _hue(o)
        if sa > 0.2 and so > 0.2 and min(abs(ha - ho), 360 - abs(ha - ho)) < 28:
            return True
    return False


def derive_palette(world: dict, subject: dict, tragedy: bool, avoid=()) -> dict:
    """The film's palette from the world's family (SPEC 7.4): bg (dark), ink (light: type over footage), the accent
    from the subject's own colour when there is an honest one (brand, flag, era stock, material) — hue kept,
    saturation clamped to the world's range (and to 0.7 on a tragedy), lightness moved until the accent reads at
    WCAG 4.5 on the bg; glow = the accent hue lighter; light worlds also get paper + a darker accent for it.
    Without an honest subject colour the world's accent is used — or, when the last films on the channel already
    wore that hue (avoid = their accents), the world's next alternative accent (palette.alts)."""
    p = dict(((world or {}).get("params") or {}).get("palette") or {})
    bg = _hexok(p.get("bg")) or "#0E0E10"
    ink = _hexok(p.get("ink")) or "#F2EEE6"
    if contrast(ink, bg) < 4.5:
        ink = _lighten_to(ink, bg, 4.5, up=True)
    lo, hi = (p.get("sat") or [0.4, 0.85])[:2]
    if tragedy:
        hi = min(hi, 0.7)
    src = "world"
    acc = _hexok(p.get("accent")) or "#E3B25B"
    sc = subject if isinstance(subject, dict) else {}
    cand = _hexok(sc.get("hex"))
    if cand and str(sc.get("source") or "") not in ("", "none"):
        r, g, b = _rgb(cand)
        _h, _l, _s = colorsys.rgb_to_hls(r, g, b)
        if _s >= 0.18 and 0.08 <= _l <= 0.94:
            acc, src = cand, str(sc.get("source"))
    if src == "world" and _near_hue(acc, avoid):
        alt = next((x for x in (p.get("alts") or []) if _hexok(x) and not _near_hue(x, avoid)), None)
        if alt:
            acc, src = _hexok(alt), "world-alt"
    r, g, b = _rgb(acc)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    s = max(lo, min(hi, s))
    l = max(0.38, min(0.78, l))
    acc = _lighten_to(_to_hex(colorsys.hls_to_rgb(h, l, s)), bg, 4.5, up=True)
    r, g, b = _rgb(acc)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    glow = _to_hex(colorsys.hls_to_rgb(h, min(0.9, l + 0.14), s * 0.85))
    acc2 = _hexok(p.get("accent2")) or _mix(acc, ink, 0.6)
    if contrast(acc2, bg) < 3.0:
        acc2 = _lighten_to(acc2, bg, 3.0, up=True)
    out = {"bg": bg, "ink": ink, "accent": acc, "accent2": acc2, "glow": glow, "source": src}
    paper = _hexok(p.get("paper"))
    if paper:
        out["paper"] = paper
        out["accent_ground"] = acc if contrast(acc, paper) >= 4.5 else _lighten_to(acc, paper, 4.5, up=False)
        out["ink_ground"] = bg if contrast(bg, paper) >= 7 else "#1A1714"
    out["checks"] = {"ink_on_bg": round(contrast(ink, bg), 2), "accent_on_bg": round(contrast(acc, bg), 2)}
    return out


# ── language ─────────────────────────────────────────────────────────────────────────────────────────────────────
def lang_code(language) -> str:
    low = _fold(str(language or "")).strip().lower()
    for k, v in (("czech", "cs"), ("cestina", "cs"), ("cs", "cs"), ("cz", "cs"), ("polish", "pl"), ("polski", "pl"),
                 ("pl", "pl"), ("german", "de"), ("deutsch", "de"), ("de", "de"), ("slovak", "cs")):
        if low.startswith(k):
            return v
    return "en"


def title_lang(title: str) -> str:
    """The language a title is written in (en | cs | pl | de), by its letters and a few common words."""
    t = str(title or "").lower()
    if re.search(r"[ěřůťď]", t) or (re.search(r"[čšž]", t) and re.search(r"[áéíóúý]", t)):
        return "cs"
    if re.search(r"[ąćęłńśźż]", t):
        return "pl"
    if re.search(r"[äöüß]", t):
        return "de"
    words = set(re.findall(r"[^\W\d_]+", t))
    if words & {"proč", "který", "která", "nemá", "není", "když", "jsou", "byl", "byla"}:
        return "cs"
    if words & {"dlaczego", "który", "która", "gdzie", "jest"}:
        return "pl"
    # German needs two of its words: "Why 300 People Die on Everest" or "the Der Spiegel Affair" stay English
    if len(words & {"warum", "wie", "der", "die", "das", "und", "nicht", "wurde", "ist", "ein", "eine", "den",
                    "dem", "des", "von", "mit", "auf", "wird", "hat", "nach"}) >= 2:
        return "de"
    return "en"


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# registries
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _lr():
    import lookreg
    return lookreg


def _worlds_mod():
    m = _lr().load("worlds")
    if m is None:
        raise RuntimeError(f"lookreg.worlds unavailable: {_lr().ERRORS.get('worlds')}")
    return m


def _reg(ws: str, axis: str) -> dict:
    m = _lr().load(ws)
    return dict(((getattr(m, "REGISTRY", {}) or {}).get(axis) or {})) if m is not None else {}


def _tags(an: dict) -> set:
    return {str(x) for x in list(an.get("genre") or []) + list(an.get("tone") or [])}


def _ctx(an: dict, tier: str = "documentary", **kw) -> dict:
    # "threed": the JOB's 3D switch as design() saw it (an["job_3d"], job_3d()): a registry entry that requires
    # {"threed": ["on"]} (the 3D + archival world nocturne_dossier) is offered only to a job that draws 3D
    c = {"tags": _tags(an), "tragedy": bool(an.get("tragedy")), "tier": tier, "lang": an.get("language") or "en",
         "era": an.get("era") or "", "reality": an.get("footage_reality") or "",
         "threed": "on" if an.get("job_3d") is True else "off"}
    c.update({k: v for k, v in kw.items() if v is not None})
    return c


def _fit(e: dict, an: dict) -> float:
    fits = set((e or {}).get("fits") or [])
    genre = set(an.get("genre") or [])
    tone = set(an.get("tone") or [])
    s = 2.0 * len(fits & genre) + 0.5 * len(fits & tone) + (0.3 if "any" in fits else 0.0)
    main = (an.get("genre") or [None])[0]
    if main and main in fits:
        s += 1.0
    era = ((e or {}).get("params") or {}).get("era")       # a world made for an era (newsroom 1980s, cold war)
    ys = _years_of(an)
    if era and ys and (max(ys) < era[0] - 5 or min(ys) > era[1] + 5):
        s -= 3.0
    if "threed" in ((e or {}).get("requires") or {}) and an.get("job_3d") is True:
        s += 1.5            # a world made for a 3D job (its 3D and its archive designed together) leads when the job draws 3D
    return s


def job_3d(engine, channel: str = "documentary", job=None) -> bool:
    """Whether this job draws 3D scenes, as far as it is known when its look is designed (make_video resolves the
    job's Options AFTER the look: _pick_variant runs before _apply_features). AUTOSTYLE_JOB_3D=1 / 0 decides first
    (tests, the CLI); else the channel's own "3D scenes" switch through features.resolve — offered by the channel,
    ticked (the job's Options ticks when the app left them beside the job: <job>/run_spec.json "features", written
    before the run) and renderable here (threed/ + Playwright; the farm refuses 3D). Documentary does not offer 3D, so a
    Documentary look never gets a 3D-only world. Never raises (False)."""
    sw = os.environ.get("AUTOSTYLE_JOB_3D", "").strip().lower()
    if sw in ("1", "true", "yes", "on"):
        return True
    if sw in ("0", "false", "no", "off"):
        return False
    try:
        info = (getattr(engine, "STYLE_INFO", {}) or {}).get(channel) or {}
        asked = None
        if job:
            try:
                spec = json.loads((Path(job) / "run_spec.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                spec = {}
            if isinstance(spec, dict) and isinstance(spec.get("features"), dict) \
                    and str(spec.get("style") or channel) == channel:
                asked = {k: bool(v) for k, v in spec["features"].items()}
        import features as _features
        return bool(_features.resolve(info, asked).get("threed"))
    except Exception:                                   # noqa: BLE001 - no 3D-only look when unsure
        return False


def _world_needs_ok(wid: str, an: dict) -> bool:
    """Whether a world's JOB needs hold for this title (its entry "requires": the job's 3D switch, real archival film,
    the era — lookreg.allowed against _ctx). The menus check them already; this guards the ways a world arrives without
    a menu (the creator's brief, a learned style's wants, a kept genome): nocturne_dossier never reaches a job without
    3D, nor a story with no archival film."""
    try:
        e = _worlds_mod().WORLDS.get(str(wid or ""))
    except Exception:                                   # noqa: BLE001
        return False
    if not isinstance(e, dict):
        return False
    req = e.get("requires") or {}
    return not req or _lr().allowed({"requires": req}, _ctx(an or {}))


def _fallback_world(an: dict) -> str:
    """The best-fitting world this title may wear (its menu, else any documentary world whose job needs hold)."""
    W = _worlds_mod()
    tragedy = bool((an or {}).get("tragedy"))
    d, _n = _lr().prefilter("worlds", "worlds", _ctx(an, tier="documentary" if tragedy else "stylised"))
    d = {k: v for k, v in d.items() if _world_needs_ok(k, an)} or \
        {k: v for k, v in W.WORLDS.items() if v.get("tier") == "documentary" and _world_needs_ok(k, an)}
    return max(d, key=lambda k: (_fit(d[k], an), -list(d).index(k))) if d else "case_file"


def _brief_worlds(an: dict) -> list:
    """The worlds the creator's brief points at, best first (lookreg.brief pins), led by a world whose look IS a
    reference or cue the brief names (world params "brief_cues": "like fern" -> nocturne_dossier); a world whose job
    needs fail (no 3D on this job, no archival film) is left out — the brief's other worlds stand."""
    W = _worlds_mod()
    pins = _pins(an)
    cues = {str(c) for c in pins.get("cues") or []}
    lead = [k for k, e in W.WORLDS.items() if cues & set((e.get("params") or {}).get("brief_cues") or [])]
    out = []
    for w in lead + list(pins.get("worlds") or []):
        if w in W.WORLDS and w not in out and _world_needs_ok(w, an):
            out.append(w)
    return out


def _creative_ready() -> bool:
    """Whether a v2 look draws its graphics with the creative kit instead of the documentary graphics (docgfx, with
    the look's palette and title face). OFF unless AUTOSTYLE_CREATIVE=1 (until the kit is reviewed), and even then
    only when the kit is installed (assets/kits/creative.js + KITS['creative']), draws every type in CREATIVE_NEEDS
    (number, timeline, bar chart, social — docgfx draws them today) and its CREATIVE_CORE scenes are approved.
    AUTOSTYLE_CREATIVE=force skips the readiness checks (review renders of the kit only)."""
    sw = os.environ.get("AUTOSTYLE_CREATIVE", "0").strip().lower()
    if sw not in ("1", "true", "on", "yes", "force"):
        return False
    if not (KIT_DIR / "creative.js").is_file():
        return False
    if sw != "force":
        sc = _reg("creative", "scenes")
        if any(not ((sc.get(k) or {}).get("params") or {}).get("implemented") for k in CREATIVE_NEEDS):
            return False
        if any((sc.get(k) or {}).get("status") != "approved" for k in CREATIVE_CORE):
            return False
    try:
        import kits
        return "creative" in (getattr(kits, "KITS", {}) or {})
    except Exception:                                   # noqa: BLE001
        return False


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# the creator's brief (v22, Robin 2026-10-04: "make sure to use the extra instructions that the user writes there,
# it's like a prompt basically") — the HIGHEST-priority input of the design: lookreg.brief reads it (cue table + the
# model's reading in call A); its pins win over the concept, C's overrides, the world-only lists, the anti-repeat
# repair and the taste gates (never over lookreg.brief.HARD_RULES); every call A/B/C sees it; the genome records what
# was applied (genome["brief"], auto_style.json "auto" -> "brief")
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _brief_lr():
    return _lr().load("brief")


def creator_brief(engine=None, job=None) -> str:
    """The creator's extra instructions for this video ("" = none): the engine's (make_video._EXTRA — run_custom /
    run_pipeline set it before the look is picked), else AUTOSTYLE_BRIEF (the command line), else the brief this
    job's look was designed with (job/auto_style.json)."""
    txt = str(getattr(engine, "_EXTRA", "") or "").strip() if engine is not None else ""
    if not txt:
        txt = os.environ.get("AUTOSTYLE_BRIEF", "").strip()
    if not txt and job is not None:
        try:
            st = json.loads((Path(job) / FILE).read_text(encoding="utf-8"))
            txt = str(((st.get("auto") or {}).get("brief") or {}).get("text") or "").strip()
        except (OSError, ValueError, AttributeError):
            txt = ""
    refs = str(getattr(engine, "_REFS_LOOK", "") or "") if engine is not None else ""   # refs.look_block (10-16)
    return txt[:4000] + refs[:1800]


def read_brief(text: str, reading: dict = None) -> dict:
    """lookreg.brief.read(), or an empty reading when the module is missing (never raises)."""
    try:
        return _brief_lr().read(text, reading)
    except Exception:                                   # noqa: BLE001 - the design still runs without the pins
        return {"text": str(text or "")[:4000], "sha": _brief_sha(text), "wants": {}, "worlds": [], "assets": [],
                "fx": {}, "labels": []}


def _brief_sha(text: str) -> str:
    """lookreg.brief.sha() — the same 12 hex digits without the module (a missing lookreg.brief never costs a look)."""
    try:
        return _brief_lr().sha(text)
    except Exception:                                   # noqa: BLE001
        import hashlib
        return hashlib.sha1(re.sub(r"\s+", " ", str(text or "").strip()).encode("utf-8")).hexdigest()[:12]


def _brief_line(pins: dict) -> str:
    try:
        return _brief_lr().summary(pins)
    except Exception:                                   # noqa: BLE001
        return "(the brief reader is missing — the brief still reaches every prompt)"


def _brief_unlock(pins: dict) -> list:
    try:
        return list(_brief_lr().unlock_ids(pins))
    except Exception:                                   # noqa: BLE001
        return []


def _pins(an: dict) -> dict:
    b = (an or {}).get("brief")
    return b if isinstance(b, dict) else {}


# v22 reflearn fix (review 10-04): the axes the creator's brief GOVERNS — the ones lookreg.brief pinned, and the
# colour, sound and frame its look words talk about where the cue table pins nothing ("warm sepia", "calm piano
# music"). A title kit's look_overrides.json never overrules them (_gk_brief_lock); reflearn.around() leaves them to
# the design (call C designed them with the brief in mind).
_BA_COLOUR = re.compile(r"\b(?:colou?r(?:s|ed|ing|ful)?|grad(?:e|ed|ing)|sepia|black[- ]and[- ]white|b ?& ?w|b/w|"
                        r"monochrom\w*|desaturat\w*|saturat\w*|tint(?:ed)?|teal|duotone|"
                        r"(?:warm|cold|cool|golden|muted|pastel|neon|vivid|faded|washed[- ]out|dark) "
                        r"(?:tones?|colou?rs?|look|grade|light|palette|hues?)|barv\w*|černobíl\w*|sépi\w*|farb\w*|"
                        r"kolor\w*)\b", re.I)
_BA_SOUND = re.compile(r"\b(?:music\w*|soundtracks?|songs?|score|sfx|sound ?(?:effects?|design)|piano|strings|"
                       r"synth\w*|drums?|beats?|orchestra\w*|ambient|hudb\w*|zvuk\w*|musik\w*|muzyk\w*|klavír\w*)\b",
                       re.I)
_BA_FRAME = re.compile(r"\b(?:letter ?box\w*|black bars|cinema(?:tic)? bars|2[.,]39|anamorphic|widescreen|4:3|"
                       r"aspect ratio|pillar ?box\w*|film gate|full[- ]frame)\b", re.I)
_BA_CONTENT = re.compile(r"\b(?:mention\w*|talk\w*|explain\w*|focus\w*|cover\w*|tell\w*|say\w*|discuss\w*|"
                         r"describe\w*|zmiň\w*|zmín\w*|vysvětl\w*|popiš\w*|mluv\w*|erwähn\w*|erklär\w*)\b", re.I)


def brief_axes(an: dict) -> dict:
    """{axis: why} the creator's brief governs (see above); {} without a brief. Never raises."""
    try:
        pins = _pins(an)
        if not str(pins.get("text") or "").strip():
            return {}
        out = {ax: f"the brief pinned {v}" for ax, v in (pins.get("wants") or {}).items() if isinstance(v, str) and v}
        if pins.get("source") == "model":               # the model's English reading: its look words only
            texts = ([str(pins.get("look") or "")] + [str(x) for x in pins.get("must") or []]
                     + [str(x) for x in pins.get("must_not") or []]) if pins.get("about_look") else []
        else:                                           # the creator's own sentences that are not content orders
            texts = [s for s in re.split(r"(?<!\d)[.!?;:\n](?!\d)", str(pins.get("text") or ""))
                     if s.strip() and not _BA_CONTENT.search(s)]
        txt = " . ".join(texts)
        for rx, axes, what in ((_BA_COLOUR, ("grade", "sat_grade"), "its colour"),
                               (_BA_SOUND, ("music_vibe", "sfx_flavor"), "its music / sound"),
                               (_BA_FRAME, ("frame",), "its frame")):
            m = rx.search(txt)
            if m:
                for ax in axes:
                    out.setdefault(ax, f"the brief talks about {what} (\"{m.group(0)[:30]}\")")
        return out
    except Exception:                                   # noqa: BLE001
        return {}


def _brief_block(an: dict, stage: str) -> str:
    try:
        return _brief_lr().block(_pins(an), stage)
    except Exception:                                   # noqa: BLE001
        return ""


def genkit_brief(job=None, engine=None, stage: str = "genkit") -> str:
    """For a title-kit designer (genkit / a learned kit): the creator's brief as a prompt block, what the code pinned
    from it, and the asset palette this look chose (or the assets the title may use). "" when there is no brief and
    no look yet. stage "scenes" (kits.py's scene designer, which already has the raw words through _extra_block):
    only the look the code read from the brief, "" when the brief is not about the look."""
    st = {}
    if job is not None:
        try:
            st = json.loads((Path(job) / FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {}
    g = ((st.get("auto") or {}).get("genome") or {}) if isinstance(st, dict) else {}
    an = dict(g.get("analysis") or {})
    if not _pins(an).get("text"):
        txt = creator_brief(engine, job)
        if txt:
            an["brief"] = read_brief(txt)
    if stage == "scenes":                               # only a look this generator designed (a builtin style's
        return _brief_block(an, "scenes").strip() if g else ""   # kit keeps the raw words alone)
    out = _brief_block(an, "genkit")
    try:
        A = _lr().load("assets")
        pal = g.get("assets") or []
        out += ("\nTHE ASSET PALETTE of this look (use these, on these moments only): " + A.describe(pal)
                if pal else "\nASSETS this title may use (id @ when):\n" + A.menu_text(an, g, _pins(an)))
        ka = A.kit_assets()
        out += ("\nFiles a kit may embed from Frontier/assets (grounds / overlays): "
                + ", ".join(ka.get("grounds", [])[:12] + ka.get("overlays", [])[:4])
                + "\nThe kit's genkit/look_overrides.json may carry \"assets\": [{\"id\": \"...\", \"when\": \"...\"}] "
                  "(ids and rules from lookreg.assets; the same gates apply: never wallpaper unless the brief asks, "
                  "one overlay video, the brief's bans hold).")
    except Exception:                                   # noqa: BLE001
        pass
    return out.strip()


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# A — analyse
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _http_json(url: str, timeout: float = 6.0):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Frontier-autostyle/2 (documentary research)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:            # noqa: S310 - fixed https hosts
        return json.loads(r.read().decode("utf-8", "replace"))


def probe_wiki(title: str, lang: str = "en") -> dict:
    """The Wikipedia page that best matches the title: {page, extract (<= 1200 chars), lang} — {} on any failure."""
    import urllib.parse
    for host in dict.fromkeys([lang if lang in ("cs", "pl", "de") else "en", "en"]):
        try:
            q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": title, "srlimit": 1,
                                        "format": "json"})
            hits = (_http_json(f"https://{host}.wikipedia.org/w/api.php?{q}").get("query") or {}).get("search") or []
            if not hits:
                continue
            page = hits[0]["title"]
            s = _http_json(f"https://{host}.wikipedia.org/api/rest_v1/page/summary/"
                           + urllib.parse.quote(page.replace(" ", "_")))
            ext = _clean(s.get("extract"), 1200)
            if ext:
                return {"page": page, "extract": ext, "lang": host}
        except Exception:                               # noqa: BLE001 - a probe is a bonus, never a failure
            continue
    return {}


def probe_youtube(title: str, n: int = 8) -> list:
    """[{title, channel, duration}] of a flat YouTube search (no watching, no download) — [] on any failure."""
    import subprocess
    try:
        import youtube
        base = youtube.ytdlp()
    except Exception:                                   # noqa: BLE001
        return []
    if not base:
        return []
    try:
        r = subprocess.run(base + ["--flat-playlist", "-J", "--no-warnings", f"ytsearch{n}:{title}"],
                           capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
                           encoding="utf-8", errors="replace")
        d = json.loads(r.stdout or "{}")
    except Exception:                                   # noqa: BLE001
        return []
    out = []
    for e in (d.get("entries") or [])[:n]:
        if isinstance(e, dict) and e.get("title"):
            out.append({"title": _clean(e.get("title"), 120), "channel": _clean(e.get("channel") or e.get("uploader"),
                                                                                  60),
                        "duration": int(e.get("duration") or 0)})
    return out


def probes(title: str, lang: str = "en", log=print) -> dict:
    """The free context the analysis reads (AUTOSTYLE_PROBES=0 switches it off)."""
    if os.environ.get("AUTOSTYLE_PROBES", "1").strip().lower() in ("0", "false", "off", "no"):
        return {}
    from concurrent.futures import ThreadPoolExecutor
    out = {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        fw = ex.submit(probe_wiki, title, lang)
        fy = ex.submit(probe_youtube, title)
        try:
            out["wiki"] = fw.result(timeout=20)
        except Exception:                               # noqa: BLE001
            out["wiki"] = {}
        try:
            out["yt"] = fy.result(timeout=40)
        except Exception:                               # noqa: BLE001
            out["yt"] = []
    return out


PROMPT_A = """You are the research lead of a premium documentary YouTube channel. Before anyone designs the look of a film, you read its title closely.

TITLE: [TITLE]
CHANNEL LANGUAGE: [LANGUAGE] · LENGTH: [MINUTES]
[PROBES][BRIEF]
Return ONE JSON object and nothing else:
{"genre": ["1 to 3 of: [GENRES]"], "tone": ["1 or 2 of: [TONES]"],
 "era": "YYYY-YYYY — the years the story happens", "places": ["up to 5, most important first, with the country"],
 "people": ["up to 6 full names of real people at the centre"], "brands": ["up to 5 companies, products, organisations"],
 "nouns": ["up to 10 concrete things a camera can show: buildings, machines, documents, objects"],
 "footage_reality": "modern | mixed | archive | scarce",
 "min_height": 1080, "official": ["up to 6 YouTube channels that hold the ORIGINAL footage (the company, the broadcasters, the agencies, the archives)"],
 "tragedy": false, "tragedy_reason": "", "language": "en | cs | pl | de — the language the TITLE is written in",
 "vibe": "one sentence: how this story should feel", "motifs": ["3 to 6 visual motifs of the real story"],
 "subject_colour": {"hex": "#RRGGBB", "name": "", "source": "brand | flag | era | material | none"},
 "main_person": "the one person the story follows, or empty", "first_place": "the place the story opens in",
 "social": false,
 "brief_reading": {"about_look": false, "look": "", "must": [], "must_not": [], "reference": ""}}

Rules:
- brief_reading (only when THE CREATOR'S BRIEF is given above; empty otherwise), in English whatever the brief's language: about_look = the brief says how the film should LOOK or SOUND; look = that look in one sentence, in the creator's own terms (an era, a medium, a mood, a channel or film to follow); must = up to 8 concrete visual / sound wishes; must_not = up to 8 looks or sounds the creator rules out, each with its scope as written ("no light leaks on every cut" stays exactly that, never "no light leaks"); reference = the channel, creator or film named as the LOOK to follow, or empty.
- Most briefs are CONTENT, not a look: what to say or show — a topic, a fact, a person, a place, a product or company as the subject ("explain how neutron absorption failed", "focus on the dust storms of 1935", "talk about the VHS late fees and how Netflix killed Blockbuster", "mention the Kodak plant"). Content never goes into look / must / must_not / reference; a brief that is only content has about_look false and empty lists. A word that names a thing in the story (dust storms, VHS rentals, TV sets on sale, Netflix the company) is content; the same word as a look order ("a dusty film look", "make it look like a VHS tape", "like a Netflix documentary") is a look.
- tragedy = the story centres on deaths, victims, a disaster, a war's dead or abuse. A company collapsing, a fraud or a spy case without deaths is NOT a tragedy.
- footage_reality: modern = most of it happened after 2005 and HD footage exists; mixed = some archive, some modern; archive = told mostly with archive film and TV; scarce = a closed country or a story with very little footage.
- min_height = the sharpness the real footage can honestly reach: 1080 for a modern subject with plenty of HD uploads, 720 for mixed, 480 for archive or scarce.
- subject_colour = the ONE colour that belongs to the subject: a brand's own colour, a flag, a uniform, the film stock of the era, a material. "none" when no honest colour exists. Never invent one.
- social = true only when people following, unfollowing or posting on social media is part of the story.
- Facts only: if unsure of a name, leave it out."""


def _kw_genres(title: str) -> list:
    t = _fold(title).lower()
    table = (("tech", r"\b(ai|startup|software|chip|google|microsoft|apple|openai|internet|app|robot|computer)\b"),
             ("business", r"\b(company|startup|billion|million|ceo|founder|brand|empire|wework|deal|swallowed)\b"),
             ("finance_scandal", r"\b(fraud|ftx|crypto|bankrupt\w*|ponzi|scam|collapse|lost \$|\$\d)"),
             ("espionage", r"\b(spy|spies|kgb|cia|secrets?|agent|mole|espionage)\b"),
             ("disaster", r"\b(chernobyl|disaster|evacuation|meltdown|earthquake|tsunami|explosion|crash)\b"),
             ("war", r"\b(war|battle|army|invasion|soldiers?)\b"),
             ("regime", r"\b(north korea|severni korea|kim jong|dictator|regime|soviet)\b"),
             ("geopolitics", r"\b(korea|china|russia|border|sanctions|nation|country|internet)\b"),
             ("true_crime", r"\b(murder|killer|heist|case|crime|police)\b"),
             ("space", r"\b(nasa|space|moon|mars|apollo|rocket)\b"),
             ("science", r"\b(science|scientists?|nuclear|reactor|physics)\b"),
             ("sports", r"\b(nba|football|soccer|olympic\w*|league|champion\w*)\b"))
    return [g for g, rx in table if re.search(rx, t)][:3]


def validate_analysis(raw: dict, title: str, channel_lang: str = "en") -> dict:
    raw = raw if isinstance(raw, dict) else {}
    genre = [t for t in (raw.get("genre") or []) if t in GENRES][:3] or _kw_genres(title) or ["history_modern"]
    tone = [t for t in (raw.get("tone") or []) if t in TONES][:2] or ["serious"]
    tragedy = bool(raw.get("tragedy") is True or str(raw.get("tragedy")).lower() == "true"
                   or TRAGIC_WORDS.search(str(title or "")))
    if tragedy:
        tone = ["tragedy"] + [t for t in tone if t not in ("tragedy", "playful", "upbeat")][:1]
    else:
        tone = [t for t in tone if t != "tragedy"] or ["serious"]
    era = _clean(raw.get("era"), 24)
    years = [int(y) for y in re.findall(r"(1[5-9]\d\d|20[0-4]\d)", era)]
    reality = str(raw.get("footage_reality") or "").strip().lower()
    if reality not in REALITIES:
        reality = ("archive" if years and max(years) < 1995 else "modern" if years and min(years) >= 2005
                   else "mixed")
    try:
        mh = int(raw.get("min_height") or 0)
    except (TypeError, ValueError):
        mh = 0
    if mh not in (480, 720, 1080):
        mh = {"modern": 1080, "mixed": 720}.get(reality, 480)
    lang = str(raw.get("language") or "").strip().lower()
    detected = title_lang(title)
    lang = detected if detected != "en" else (lang if lang in LANGS else "en")
    sc = raw.get("subject_colour") if isinstance(raw.get("subject_colour"), dict) else {}
    src = str(sc.get("source") or "none").strip().lower()
    subject = {"hex": _hexok(sc.get("hex")), "name": _clean(sc.get("name"), 40),
               "source": src if src in ("brand", "flag", "era", "material") else "none"}
    if not subject["hex"]:
        subject["source"] = "none"
    return {"genre": genre, "tone": tone, "era": era or (f"{min(years)}-{max(years)}" if years else ""),
            "places": _strs(raw.get("places"), 5), "people": _strs(raw.get("people"), 6, 60),
            "brands": _strs(raw.get("brands"), 5, 60), "nouns": _strs(raw.get("nouns"), 10, 60),
            "footage_reality": reality, "min_height": mh, "official": _strs(raw.get("official"), 6, 60),
            "tragedy": tragedy, "tragedy_reason": _clean(raw.get("tragedy_reason"), 160),
            "language": lang, "channel_language": lang_code(channel_lang), "vibe": _clean(raw.get("vibe"), 200),
            "motifs": _strs(raw.get("motifs"), 6, 60), "subject_colour": subject,
            "main_person": _clean(raw.get("main_person"), 60), "first_place": _clean(raw.get("first_place"), 80),
            "social": bool(raw.get("social") is True)}


def _ask(engine, prompt: str, tries: int = 2) -> dict:
    """One brain call on the script model (generous budget; the JSON contract is in the prompt, parse tolerant)."""
    model = getattr(engine, "SCRIPT_MODEL", None) or getattr(engine, "UTILITY_MODEL", None)
    provider = getattr(engine, "SCRIPT_PROVIDER", None) or getattr(engine, "CLAUDE_PROVIDER", None)
    for attempt in range(tries):
        with _claude_kind(engine, "autostyle"):
            raw = engine.claude(prompt if attempt == 0 else prompt + "\n\nOnly the JSON object, please.",
                                model, max_tokens=16000, provider=provider)
        obj = _json_obj(raw)
        if obj:
            return obj
    return {}


def analyse(engine, title: str, language: str = "English", minutes: int = 0, probe: dict = None,
            brief: str = "") -> dict:
    """A — the title read closely (one call); with a creator's brief, the model also reads the brief
    (brief_reading) and an["brief"] holds the pins lookreg.brief takes from both."""
    probe = probe or {}
    lines = []
    w = probe.get("wiki") or {}
    if w.get("extract"):
        lines.append(f"FREE CONTEXT — Wikipedia ({w.get('lang')}), page \"{w.get('page')}\" (may be the wrong page; "
                     f"trust only what fits the title):\n{w['extract']}")
    yt = probe.get("yt") or []
    if yt:
        lines.append("FREE CONTEXT — a YouTube search for the title (video — channel):\n"
                     + "\n".join(f"- {v['title']} — {v['channel']}" for v in yt[:8]))
    prompt = (PROMPT_A.replace("[TITLE]", str(title).strip()).replace("[LANGUAGE]", language or "English")
              .replace("[MINUTES]", f"{int(minutes)} minutes" if minutes else "any length")
              .replace("[PROBES]", ("\n" + "\n\n".join(lines) + "\n") if lines else "")
              .replace("[BRIEF]", _brief_block({"brief": read_brief(brief)}, "analysis") if brief else "")
              .replace("[GENRES]", ", ".join(GENRES)).replace("[TONES]", ", ".join(TONES)))
    raw = _ask(engine, prompt)
    an = validate_analysis(raw, title, language)
    if yt and not an["official"]:
        an["official"] = _strs([v["channel"] for v in yt if v.get("channel")], 4, 60)
    if brief:
        rd = raw.get("brief_reading") if isinstance(raw, dict) else None
        an["brief"] = read_brief(brief, rd if isinstance(rd, dict) else None)
    return an


def offline_analysis(title: str, language: str = "English", brief: str = "") -> dict:
    """A without a model: keyword tags (the --offline CLI and the canned tests); a brief read by the cue table."""
    an = _offline_analysis(title, language)
    if brief:
        an["brief"] = read_brief(brief)
    return an


def _offline_analysis(title: str, language: str = "English") -> dict:
    g = _kw_genres(title)
    t = _fold(title).lower()
    years = re.findall(r"\b(1[89]\d\d|20[0-4]\d)\b", t)
    raw = {"genre": g, "tone": ["serious"], "era": "-".join(years[:2]) if years else "",
           "footage_reality": "archive" if re.search(r"chernobyl|soviet|cold war|kgb|1[89]\d\d", t) else
           "scarce" if re.search(r"north korea|severni korea", t) else "modern",
           "tragedy": bool(TRAGIC_WORDS.search(title or ""))}
    if "espionage" in g:
        raw["era"] = raw["era"] or "1985-2001"
        raw["footage_reality"] = "mixed"
    if re.search(r"chernobyl", t):
        raw["era"] = "1986"
    return validate_analysis(raw, title, language)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# the genome resolver (code): world defaults + wanted ids -> a coherent, gated genome
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# axis key -> (registry ws, registry axis, world params getter)
AXES = {
    "frame": ("fx", "frames", lambda p: p.get("frame")),
    "grade": ("fx", "grades", lambda p: p.get("grade")),
    "push": ("fx", "pushes", lambda p: p.get("push")),
    "glow": ("text", "glows", lambda p: (p.get("glow") or {}).get("family")),
    "motion": ("creative", "motions", lambda p: p.get("motion")),
    "texture": ("creative", "textures", lambda p: p.get("texture")),
    "pairing": ("pairings", "pairings", lambda p: p.get("pairing")),
    "text_hero": ("text", "devices", lambda p: (p.get("text") or {}).get("hero")),
    "text_label": ("text", "devices", lambda p: (p.get("text") or {}).get("label")),
    "placement": ("text", "placements", lambda p: (p.get("text") or {}).get("placement")),
    "captions_mode": ("text", "caption_modes", lambda p: (p.get("captions") or {}).get("mode")),
    "captions_pos": ("text", "caption_pos", lambda p: (p.get("captions") or {}).get("pos")),
    "map_look": ("maps", "looks", lambda p: (p.get("maps") or {}).get("look")),
    "sat_grade": ("maps", "sat_grades", lambda p: (p.get("maps") or {}).get("sat_grade")),
    "spot_ground": ("objects", "spot_grounds", lambda p: (p.get("objects") or {}).get("spot_ground")),
    "entrance": ("objects", "entrances", lambda p: (p.get("objects") or {}).get("entrance")),
    "object_label": ("objects", "object_labels", lambda p: (p.get("objects") or {}).get("label")),
    "textcut": ("objects", "textcuts", lambda p: (p.get("objects") or {}).get("textcut")),
    "headline_skin": ("objects", "headline_skins", lambda p: (p.get("headlines") or {}).get("skin")),
    "opening": ("worlds", "openings", lambda p: p.get("opening")),
    "music_vibe": ("sound", "vibes", lambda p: (p.get("music") or {}).get("vibe")),
    "sfx_flavor": ("sound", "sfx_flavors", lambda p: (p.get("music") or {}).get("sfx")),
    "threed_preset": ("threed", "presets", lambda p: p.get("threed")),
}
# the order the resolver decides them (later menus depend on earlier choices: frame -> placement / caption pos,
# glow -> text devices)
ORDER = ("frame", "grade", "push", "glow", "motion", "texture", "pairing", "text_hero", "text_label", "placement",
         "captions_mode", "captions_pos", "map_look", "sat_grade", "spot_ground", "entrance", "object_label",
         "textcut", "headline_skin", "opening", "music_vibe", "sfx_flavor", "threed_preset")
LOUD_CAPTIONS = ("shout", "pop", "comic", "cluster", "stack")
# identity axis -> the resolver axis the repair may move (world, music and the hero are not moved for distance:
# the music must match the vibe and the hero must match the story)
# the VISIBLE axes first (frame, grade, text hero, map, motion, glow); captions are never a repair lever (moving
# them to the top or the centre only games the count and collides with objects — reviewer 10-03)
REPAIR_ORDER = ("frame", "grade", "text_hero", "map_look", "motion", "glow", "placement", "opening")


def _years_of(an: dict) -> list:
    return [int(y) for y in re.findall(r"(1[5-9]\d\d|20[0-4]\d)", str(an.get("era") or ""))]


def _press_era(an: dict) -> bool:
    """Old newspapers (the press tool) belong to a story that happened before the internet era."""
    ys = _years_of(an)
    return bool(ys) and min(ys) <= 2004


def _opening_ok(oid: str, an: dict) -> bool:
    need = ((_reg("worlds", "openings").get(oid) or {}).get("params") or {}).get("needs")
    if need == "main_person":
        return bool(an.get("main_person") or an.get("people"))
    if need == "object":
        return bool(an.get("brands") or an.get("nouns"))
    return True


class _Picker:
    """Walks the axes in ORDER: each axis gets the wanted id when its (prefiltered, gated) menu has it, else the
    world's own list in order, else the best-fitting id of the menu. Notes what it changed and why."""

    def __init__(self, an: dict, world_id: str, tier: str):
        self.an, self.world_id, self.tier = an, world_id, tier
        self.world = _worlds_mod().WORLDS[world_id]
        self.p = self.world["params"]
        self.ctx = _ctx(an, tier=tier, world=world_id, ground=self.p.get("ground"))
        self.menus, self.notes, self.repairs = {}, [], []

    def menu(self, axis: str) -> dict:
        ws, ax, _get = AXES[axis]
        d, note = _lr().prefilter(ws, ax, self.ctx)
        if note:
            self.notes.append(note)
        if axis == "text_hero":
            d = {k: v for k, v in d.items() if (v.get("params") or {}).get("role", "both") in ("hero", "both")}
        elif axis == "text_label":
            d = {k: v for k, v in d.items() if (v.get("params") or {}).get("role", "both") in ("label", "both")}
        elif axis == "captions_mode" and (self.an.get("tragedy") or {"serious", "tragedy"} & set(self.an.get("tone") or [])
                                          or self.tier != "stylised"):
            d = {k: v for k, v in d.items() if k not in LOUD_CAPTIONS and k not in WORDFLASH_CAPTIONS}
        elif axis == "opening":
            d = {k: v for k, v in d.items() if _opening_ok(k, self.an)}
        elif axis == "threed_preset" and (self.an.get("tragedy") or self.tier != "stylised"):
            d = {k: v for k, v in d.items() if v.get("tier") != "stylised" and v.get("tragedy_ok", True)}
        elif axis == "pairing":
            try:
                pr = _lr().load("pairings")
                lg = self.an.get("language") or "en"
                d = {k: v for k, v in d.items()
                     if all(pr.family_ok(v.get(s) or "", lg) for s in ("head", "body", "cond", "caption"))}
            except Exception:                           # noqa: BLE001
                pass
        # v22: an id the creator's brief pinned for this axis passes the taste gates (tier, fits, avoid, era, world
        # list, status) — the registry must know it; captions stay at the bottom whatever the brief says
        pid = (_pins(self.an).get("wants") or {}).get(axis)
        if pid and pid not in d and axis != "captions_pos":
            full = _lr().menu(ws, ax, approved_only=False)
            if pid in full:
                d = dict(d)
                d[pid] = full[pid]
                self.notes.append(f"{axis}: {pid} — asked for by the creator's brief")
        if axis in WORLD_ONLY:
            # the world's own list (+ the always-real choices); the whole gated menu only if none of it passes
            wl = AXES[axis][2](self.p)
            wl = list(wl) if isinstance(wl, (list, tuple)) else ([wl] if wl else [])
            own = {k: v for k, v in d.items() if k in wl or k in WORLD_ONLY[axis] or (pid and k == pid)}
            if any(k in wl for k in own) or (pid and pid in own):
                d = own
        self.menus[axis] = d
        return d

    def pick(self, axis: str, want=None) -> str:
        d = self.menu(axis)
        wl = self.p and AXES[axis][2](self.p)
        wl = list(wl) if isinstance(wl, (list, tuple)) else ([wl] if wl else [])
        if want and want in d:
            got = want
        elif axis == "music_vibe" and d:
            # the music follows the STORY first (serious stays serious), the world second
            got = max(d, key=lambda k: (_fit(d[k], self.an) + (1.0 if k in wl else 0.0)
                                        + (0.3 if wl and k == wl[0] else 0.0), -list(d).index(k)))
            if want and want != got:
                self.repairs.append(f"{axis}: {want} -> {got} (not allowed for this title)")
        else:
            got = next((w for w in wl if w in d), None)
            if got is None and d:
                got = max(d, key=lambda k: (_fit(d[k], self.an), -list(d).index(k)))
            if got is None:
                got = wl[0] if wl else ""
            if want and want != got:
                why = "not in this world's own list" if axis in WORLD_ONLY else "not allowed for this title"
                self.repairs.append(f"{axis}: {want} -> {got} ({why})")
            elif wl and got != wl[0]:
                self.repairs.append(f"{axis}: world default {wl[0]} -> {got} (gated)")
        if axis in ("frame", "glow"):
            self.ctx[axis] = got
        return got

    def alternatives(self, axis: str) -> list:
        """The ids the identity repair may try for an axis: the world's own list, then the rest of the menu."""
        d = self.menus.get(axis) or self.menu(axis)
        wl = AXES[axis][2](self.p)
        wl = list(wl) if isinstance(wl, (list, tuple)) else ([wl] if wl else [])
        rest = sorted((k for k in d if k not in wl), key=lambda k: -_fit(d[k], self.an))
        return [w for w in wl if w in d] + rest


def signature_menu(an: dict, ctx: dict, creative: bool = False) -> dict:
    """{device: one-line description} — the signature devices this title may use (namespaced, SPEC 7.7)."""
    out = {"director:map": "an animated map of a place that matters (pin / region / route)",
           "director:map:zoom": "a satellite dive from space onto one exact place",
           "director:map:range": "rings of reach on a globe (a missile, a radius, a distance)",
           "director:map:then_now": "a place before and after a change (satellite, after 2014)",
           "director:map:night": "a region's real lights at night from space",
           "director:map:flyover": "a drone flight past several places of one city",
           "director:spotlight": "a real photo of a named public person, the rest darkened",
           "director:strip": "a Kodak contact strip of 2-3 real photos of a person",
           "director:matchcut": "a match cut of 6-10 real photos of the main person (once)",
           "director:textcut": "3-5 punches of the passage's facts over real photos (once)",
           "director:object": "a real product / thing cut out and flying in",
           "director:headline": "the real article behind a claim, the line highlighted",
           "director:vox": "a 7-14 s hand-cut paper collage moment"}
    if _press_era(an):
        out["director:press"] = "an old newspaper page of the era, camera pushing in on its headline"
    if creative:
        try:
            sc = _reg("creative", "scenes")
            for k, e in sc.items():
                if k not in ("title", "chapter") and (e.get("params") or {}).get("implemented"):
                    out[f"director:graphic:{k}"] = f"creative graphic: {_clip(e.get('desc'), 70)}"
        except Exception:                               # noqa: BLE001
            pass
    else:
        gd = {"dateline": "a dateline card (place + date)", "number": "one figure counting up with its unit",
              "chart": "a bar chart of three or more real values", "timeline": "dated events on a line",
              "quote": "a documented quote with its speaker", "question": "the open question of the story", "social": "a follow / unfollow social graphic",
              "place": "a big city card when the story moves", "pull": "one real printed sentence from an article",
              "table": "2-5 rows of real numbers"}
        out.update({f"director:graphic:{k}": v for k, v in gd.items()})
    for ws, ax in (("fx", "treatments"), ("fx", "transitions")):
        d, _n = _lr().prefilter(ws, ax, ctx)
        for k, e in d.items():
            out[f"fx:{k}"] = _clip(e.get("desc"), 80)
    d, _n = _lr().prefilter("text", "devices", ctx)
    for k, e in d.items():
        out[f"text:{k}"] = _clip(e.get("desc"), 80)
    if not an.get("social"):
        out.pop("director:graphic:social", None)
    if not (an.get("main_person") or an.get("people")):
        out.pop("director:matchcut", None)
        out.pop("director:strip", None)
    return out


VIBE_MUSIC = {   # local fallback per vibe (until the sound workstream's adapt writes look.sound): acts + avoid + shelf
    "serious_documentary": ([("opening", "dark cinematic documentary underscore", "dramatic"),
                             ("quiet", "melancholic ambient piano documentary", "quiet"),
                             ("resolve", "hopeful emotional cinematic documentary strings", "inspiring")],
                            [60, 100], "documentary"),
    "tense_investigation": ([("suspense", "dark investigative tension pulse documentary", "dramatic"),
                             ("pressure", "driving suspense strings ostinato", "dramatic"),
                             ("aftermath", "melancholic ambient piano documentary", "quiet")], [70, 110], "documentary"),
    "true_crime_dark": ([("noir", "dark noir upright bass jazz tension", "dramatic"),
                         ("dread", "dark ambient investigation drone", "quiet"),
                         ("grief", "sad solo cello piano", "quiet")], [60, 95], "documentary"),
    "cold_war_espionage": ([("cipher", "cold war espionage analog synth tension", "dramatic"),
                            ("pursuit", "tense spy thriller strings pulse", "dramatic"),
                            ("thaw", "melancholic orchestral strings", "quiet")], [70, 110], "documentary"),
    "tech_pulse": ([("pulse", "minimal electronic pulse documentary", "dramatic"),
                    ("build", "driving modern electronic build", "inspiring"),
                    ("glitch", "dark electronic tension", "dramatic")], [90, 124], "pulse"),
    "business_rise_fall": ([("ascent", "confident modern cinematic build", "inspiring"),
                            ("excess", "glamorous smooth lounge groove", "inspiring"),
                            ("collapse", "dark heavy cinematic tension", "dramatic")], [80, 120], "documentary"),
    "epic_history": ([("empire", "epic orchestral historical drums", "dramatic"),
                      ("loss", "melancholic orchestral strings historical drama", "quiet"),
                      ("triumph", "majestic orchestral strings historical epic", "inspiring")], [60, 110], "orchestral"),
    "disaster_dread": ([("dread", "dark cinematic tension pulses drone", "dramatic"),
                        ("impact", "intense cinematic suspense percussion", "dramatic"),
                        ("aftermath", "sad sentimental piano strings", "quiet")], [55, 95], "documentary"),
    "sports_drive": ([("drive", "driving percussion brass sports documentary", "dramatic"),
                      ("glory", "inspiring cinematic sports documentary", "inspiring"),
                      ("decline", "sentimental piano documentary", "quiet")], [90, 128], "courtside"),
    "mystery_drone": ([("unknown", "mysterious ambient drone textures", "dramatic"),
                       ("eerie", "eerie dark ambient", "quiet"),
                       ("wonder", "floating ambient pads", "inspiring")], [50, 90], "strata"),
    "nostalgic_retro": ([("memory", "warm retro synth nostalgia", "inspiring"),
                         ("prime", "70s funk soul instrumental", "dramatic"),
                         ("fade", "melancholic retro piano", "quiet")], [80, 115], "analog"),
    "uplifting_science": ([("discovery", "hopeful cinematic strings piano discovery", "inspiring"),
                           ("scale", "floating ambient synth wonder", "quiet"),
                           ("breakthrough", "uplifting orchestral", "inspiring")], [70, 110], "strata"),
    "gaming_synth": ([("level", "driving synthwave electronic", "dramatic"),
                      ("boss", "dark synth tension", "dramatic"),
                      ("credits", "dreamy retro synth", "quiet")], [95, 128], "hacker"),
    "regime_oppressive": ([("state", "heavy oppressive low brass drone", "dramatic"),
                           ("fear", "dark cinematic documentary tension suspense", "dramatic"),
                           ("cost", "melancholic ambient piano documentary", "quiet")], [55, 95], "documentary"),
}
AVOID_DEFAULT = ["comedy", "funny", "quirky", "cartoon", "kids", "children", "christmas", "happy", "edm", "trap"]


def _music(raw: dict, vibe: str, grades: dict, main_grade: str, chapters_on: bool, tragedy: bool) -> dict:
    acts_d, bpm_d, _shelf = VIBE_MUSIC.get(vibe) or VIBE_MUSIC["serious_documentary"]
    acts, seen = [], set()
    for a in (raw.get("acts") if isinstance(raw.get("acts"), list) else [])[:5]:
        if not isinstance(a, dict):
            continue
        mood = re.sub(r"[^a-z]", "", str(a.get("mood") or "").lower())
        if not MOOD_RX.match(mood) or mood in seen:
            continue
        phrase = re.sub(r"[^\w ,'&-]", " ", _clean(a.get("phrase"), 90)).strip()
        if not phrase:
            continue
        base = str(a.get("base") or "").lower()
        base = base if base in ("dramatic", "quiet", "inspiring") else "dramatic"
        g = str(a.get("grade") or "")
        seen.add(mood)
        acts.append({"mood": mood, "phrase": phrase, "base": base, "grade": g if g in grades else main_grade})
    if len(acts) < (3 if chapters_on else 1):
        for mood, phrase, base in acts_d:
            if mood not in seen and len(acts) < 4:
                seen.add(mood)
                acts.append({"mood": mood, "phrase": phrase, "base": base, "grade": main_grade})
    avoid = [w for w in (re.sub(r"[^a-z ]", "", str(x).lower()).strip() for x in (raw.get("avoid") or []))
             if 3 <= len(w) <= 20 and w not in ("vocals", "vocal")]
    if tragedy or vibe not in ("gaming_synth", "nostalgic_retro", "sports_drive"):
        avoid = list(dict.fromkeys(avoid + AVOID_DEFAULT))
    try:
        bpm = [int(x) for x in (raw.get("bpm") or [])][:2]
        bpm = [max(40, min(170, bpm[0])), max(40, min(180, bpm[1]))] if len(bpm) == 2 and bpm[0] < bpm[1] else bpm_d
    except (TypeError, ValueError):
        bpm = bpm_d
    return {"vibe": vibe, "acts": acts[:5], "avoid": avoid[:14], "bpm": bpm}


def _signature(raw, menu: dict, p: dict, minutes: int, hero_want: str = "") -> list:
    """1 hero + 2 (or 3) support devices, each with min AND max and a min gap; unknown devices dropped, a missing
    hero taken from the world's own list."""
    long = max(1.0, (minutes or 12) / 10.0)
    out, used = [], set()

    def tr(dev):
        """A documentary graphic type named while the creative kit draws the graphics: its creative equivalent."""
        dev = str(dev or "").strip()
        if dev in menu or not dev.startswith("director:graphic:"):
            return dev
        alt = CREATIVE_FOR_DOC.get(dev.split(":", 2)[2])
        return f"director:graphic:{alt}" if alt and f"director:graphic:{alt}" in menu else dev
    hero_want = tr(hero_want)
    raw = [dict(r, device=tr(r.get("device"))) for r in (raw if isinstance(raw, list) else []) if isinstance(r, dict)]
    rows = [r for r in (raw if isinstance(raw, list) else []) if isinstance(r, dict)]
    if hero_want and hero_want in menu:
        # the concept's hero stays the hero (it was chosen for the identity); the model's row for it keeps its
        # "when" / min / max, any other row it called hero becomes support
        mine = next((r for r in rows if r.get("device") == hero_want), None)
        rows = [dict(mine or {}, device=hero_want, role="hero")] + [dict(r, role="support") for r in rows
                                                                    if r is not mine]
    for r in rows:
        if not isinstance(r, dict):
            continue
        dev = str(r.get("device") or "").strip()
        if dev not in menu or dev in used:
            continue
        role = "hero" if r.get("role") == "hero" and not any(o["role"] == "hero" for o in out) else "support"
        mx = int(_num(r.get("max"), 1, 12, 3 if role == "hero" else 2))
        mn = int(_num(r.get("min"), 0, mx, 1 if role == "hero" else 0))
        gap = _num(r.get("min_gap_s"), 20, 600, 90 if role == "hero" else 120)
        once = dev in ("director:matchcut", "director:textcut")
        if once:
            mx, mn = 1, min(mn, 1)
        out.append({"device": dev, "role": role, "when": _clean(r.get("when"), 160), "min": mn,
                    "max": mx if once else int(min(12, round(mx * (long if role == "hero" else 1.0)))) or 1,
                    "min_gap_s": round(gap, 1)})
        used.add(dev)
    sig = {k: [tr(d) for d in v] for k, v in (p.get("signature") or {}).items()}
    if not any(o["role"] == "hero" for o in out):
        dev = next((d for d in sig.get("hero") or [] if d in menu and d not in used), None)
        if dev:
            out.insert(0, {"device": dev, "role": "hero", "when": "", "min": 1, "max": int(min(12, round(3 * long))),
                           "min_gap_s": 90.0})
            used.add(dev)
    for dev in sig.get("support") or []:
        if sum(1 for o in out if o["role"] == "support") >= 2:
            break
        if dev in menu and dev not in used:
            out.append({"device": dev, "role": "support", "when": "", "min": 0, "max": 2, "min_gap_s": 120.0})
            used.add(dev)
    hero = [o for o in out if o["role"] == "hero"][:1]
    return hero + [o for o in out if o["role"] == "support"][:3]


def fx_key(lst, k2: str) -> str:
    """'id@rule+id@rule' of a treatment list (k2 "rule") or 'id@at+...' of a transition list (k2 "at"); 'cuts' = none."""
    return "+".join(sorted(f"{t.get('id')}@{t.get(k2)}" for t in lst or [] if isinstance(t, dict))) or "cuts"


def _fx_palette(p: dict, ctx: dict) -> tuple:
    """(treatments, transitions) the WORLD's own palette offers this title: its defaults + *_alt, gated."""
    trm, _n1 = _lr().prefilter("fx", "treatments", ctx)
    txm, _n2 = _lr().prefilter("fx", "transitions", ctx)
    pt = [t for t in list(p.get("treatments") or []) + list(p.get("treatments_alt") or [])
          if isinstance(t, dict) and t.get("id") in trm]
    px = [t for t in list(p.get("transitions") or []) + list(p.get("transitions_alt") or [])
          if isinstance(t, dict) and t.get("id") in txm]
    return pt, px


def _fx_lists(raw_t, raw_x, p: dict, ctx: dict, rec: list = None) -> tuple:
    """(treatments, transitions) from the WORLD's own palette only (reviewer B3: every film wore the same layer):
    the model's lists when they name palette entries (id + its rule / moment from the palette — a rule the palette
    does not pair with that id falls back to the palette's own, so the world keeps its punctuation; the model may
    change max and gap), else the world's defaults. When a list equals what one of the last two films wore, the
    palette's alternatives swap in (anti-repeat)."""
    pt, px = _fx_palette(p, ctx)

    def pick(src, pal, k2, mx_hi, gap_d, n):
        out = []
        for t in src if isinstance(src, list) else []:
            if not isinstance(t, dict) or t.get("id") in {x["id"] for x in out}:
                continue
            same = [e for e in pal if e.get("id") == t.get("id")]
            if not same:
                continue
            pe = next((e for e in same if e.get(k2) == t.get(k2)), same[0])
            d = {"id": pe["id"], k2: pe.get(k2), "max": int(_num(t.get("max"), 0, mx_hi, pe.get("max") or 3))}
            gap = t.get("min_gap_s") if t.get("min_gap_s") is not None else pe.get("min_gap_s")
            if gap is not None:
                d["min_gap_s"] = _num(gap, 8, 600, gap_d)
            out.append(d)
        return out[:n]

    def treatments(src):
        return pick(src, pt, "rule", 20, 60, 3)

    def transitions(src):
        return pick(src, px, "at", 12, 90, 4)
    tr = treatments(raw_t) or treatments(p.get("treatments"))
    tx = transitions(raw_x) or transitions(p.get("transitions"))
    worn = [e.get("fx") for e in (rec or [])[-2:] if isinstance(e, dict) and isinstance(e.get("fx"), dict)]

    def vary(cur, alts, k2, key, by_id=False):
        # treatments compare by DEVICE (freeze + punch on other rules still looks the same on screen); the two
        # transitions compare with their moment
        norm = (lambda s: "+".join(sorted({x.split("@")[0] for x in str(s or "").split("+")}))) if by_id \
            else (lambda s: s)
        seen = {norm(w.get(key)) for w in worn}
        if norm(fx_key(cur, k2)) not in seen:
            return cur
        n = max(1, len(cur))
        trials = [([a] + [c for c in cur if c["id"] != a["id"]])[:n] if cur else [a] for a in alts]
        trials += [cur + [a] for a in alts if a["id"] not in {c["id"] for c in cur}]   # the whole palette
        trials += [cur[1:], cur[:-1]] if len(cur) > 1 else []                          # one device fewer
        for trial in trials:
            if norm(fx_key(trial, k2)) not in seen:
                return trial
        return cur
    tr = vary(tr, treatments(p.get("treatments_alt")), "rule", "treatments", by_id=True)
    tx = vary(tx, transitions(p.get("transitions_alt")), "at", "transitions")
    return tr, tx


def _brief_fx(tr: list, tx: list, pins: dict) -> tuple:
    """(treatments, transitions) with the brief's own devices first (any id the fx registry knows, whatever the
    world's palette — the creator asked for it) and the ones it rules out removed; caps 3 / 4 as before."""
    bfx, ban = pins.get("fx") or {}, set(pins.get("ban_fx") or [])
    trm = _lr().menu("fx", "treatments", approved_only=False)
    txm = _lr().menu("fx", "transitions", approved_only=False)
    rules, ats = _reg("fx", "rules"), _reg("fx", "transition_at")

    def merge(own, cur, reg, k2, okv, dflt, n):
        out = []
        for t in list(own or []) + list(cur or []):
            if not isinstance(t, dict) or t.get("id") not in reg or t["id"] in ban or t["id"] in {x["id"] for x in out}:
                continue
            d = {"id": t["id"], k2: t.get(k2) if t.get(k2) in okv else dflt,
                 "max": int(_num(t.get("max"), 0, 20, 3))}
            if t.get("min_gap_s") is not None:
                d["min_gap_s"] = _num(t.get("min_gap_s"), 8, 600, 90)
            out.append(d)
        return out[:n]
    return (merge(bfx.get("treatments"), tr, trm, "rule", rules, "any", 3),
            merge(bfx.get("transitions"), tx, txm, "at", ats, "sparse_any", 4))


# ── the effects floor (Robin 2026-10-16 on a 30-min ✨ film that wore a handful of dips: "no effects") ──────────────────
FX_FLOOR = {"transitions": 2, "treatments": 2}     # distinct devices every ✨ look wears at least
FX_CAP = {"transitions": 4, "treatments": 3}       # as _fx_lists / _brief_fx
FX_FAMILY = {   # an XEDIT family's own energy on the real cuts and shots (offered right after the world's own palette)
    "cobra": {"transitions": (("leak_burst", "chapter"), ("whip_blur", "reveal")),
              "treatments": (("freeze_punch", "person_named"),)},
    "intel": {"transitions": (("flash_white", "time_jump"), ("zoom_through", "hook_end")),
              "treatments": (("freeze_punch", "reveal"),)},
    "ember": {"transitions": (("leak_burst", "chapter"),), "treatments": (("halation_hot", "reveal"),)},
    "gambit": {"transitions": (("zoom_through", "reveal"), ("flash_white", "time_jump")),
               "treatments": (("halftone", "person_named"),)},
    "roster": {"transitions": (("whip_blur", "reveal"), ("flash_white", "time_jump")),
               "treatments": (("freeze_punch", "person_named"),)},
    "blueprint": {"transitions": (("zoom_through", "hook_end"), ("dip_black", "chapter")),
                  "treatments": (("punch_detail", "number"),)},
}
FX_WHERE = {    # an added device's moment (transition) / rule (treatment): the first one no other device of its list has
    "dip_black": ("chapter", "time_jump"), "flash_white": ("time_jump", "reveal", "hook_end"),
    "whip_blur": ("reveal", "time_jump"), "zoom_through": ("hook_end", "reveal"), "leak_burst": ("chapter", "time_jump"),
    "glitch_slice": ("reveal", "hook_end"), "crt_off": ("time_jump", "chapter"),
    "duotone_era": ("archive", "low_res"), "halftone": ("low_res", "person_named", "archive"),
    "film_gate_weave": ("archive", "low_res"), "vhs_tape": ("low_res",), "halation_hot": ("reveal", "chapter_turn"),
    "tiltshift_miniature": ("aerial",), "speed_ramp": ("reveal",),
    "freeze_punch": ("person_named", "reveal", "number", "time_jump"),
    "punch_detail": ("reveal", "number", "place_named", "person_named")}
# the creator's brief asks for no added effects ("no effects", "no transitions", "hard cuts only", "bez efektů")
_NO_FX = re.compile(r"\b(?:no|without|skip|bez|ohne)\s+(?:the\s+|any\s+)?(?:(?:edit(?:ing)?\s+)?effects?|transitions?|"
                    r"efekt\w*|effekt\w*|přechod\w*|übergäng\w*|przejś\w*)\b|\bplain\s+(?:edit|editing|cuts?)\b|"
                    r"\bhard\s+cuts\s+only\b|\bonly\s+hard\s+cuts\b", re.I)


def _xedit_family(look: dict) -> str:
    """The XCOMP family a look's compositions wear ("" without XEDIT)."""
    v6 = (look or {}).get("v6")
    x = v6.get("xedit") if isinstance(v6, dict) else None
    if not x or (isinstance(x, dict) and x.get("off") is True):
        return ""
    x = x if isinstance(x, dict) else {}
    pal = x.get("palette") if isinstance(x.get("palette"), dict) else {}
    fam = x.get("family_chosen") or pal.get("family") or x.get("family") or ""
    return "" if fam == "auto" else str(fam)


def _fx_floor(st: dict, g: dict, minutes: float = 0, log=None) -> list:
    """The effects floor of a ✨ look: at least FX_FLOOR distinct transition devices and footage treatments. It only
    ADDS (the world's own choice stays): the world's own palette and its alternatives first, then — with XEDIT on — the
    composition family's energy (FX_FAMILY: its whips / zooms / leaks pass the stylised tier there, never the tragedy,
    era or footage gates), then any approved registry device this title's gates allow, best fit to its genre first. The
    creator's bans and the brief's medium clash stay out. A long film's counts grow with its length (x minutes / 12, at
    most x2.5, from each device's own count: max0). Both the genome's lists (the anti-repeat memory) and look.fx (what
    devices.py draws, through lookreg.fx.adapt's gates) are updated. Returns what changed. Never raises."""
    out = []
    try:
        look = st.get("look") if isinstance(st, dict) and isinstance(st.get("look"), dict) else None
        foot = g.get("footage") if isinstance(g, dict) and isinstance(g.get("footage"), dict) else None
        if look is None or foot is None or not isinstance(look.get("fx"), dict):
            return out                                  # no footage layer here (the reduced 3D genome)
        fxm = _lr().load("fx")
        reg = getattr(fxm, "REGISTRY", None) or {}
        if not reg:
            return out
        an = g.get("analysis") or {}
        pins = _pins(an)
        m = _NO_FX.search(str(pins.get("text") or ""))
        if m:                                           # the creator asked for none: the world's own devices only
            if log:
                log(f"look: ✨ no effects floor — the creator's brief says \"{m.group(0)}\"")
            return out
        p = (_worlds_mod().WORLDS.get(str(g.get("world") or "")) or {}).get("params") or {}
        tragedy = bool(an.get("tragedy"))
        ctx = _ctx(an, tier=g.get("tier") or "documentary", world=g.get("world"), ground=g.get("ground"),
                   frame=foot.get("frame"))
        ban = set(pins.get("ban_fx") or [])
        try:
            clash = _lr().load("assets").medium_clash(pins) or {}
        except Exception:                               # noqa: BLE001
            clash = {}
        ban |= set(clash.get("treatments") or []) | set(clash.get("transitions") or [])
        fam, tags = _xedit_family(look), _tags(an)
        seed = str(g.get("title") or g.get("name") or "")
        scale = max(1.0, min(2.5, float(minutes or 0) / 12.0))
        for axis, k2, okv in (("transitions", "at", reg.get("transition_at") or {}),
                              ("treatments", "rule", reg.get("rules") or {})):
            areg = reg.get(axis) or {}
            cur = g.get("transitions") if axis == "transitions" else foot.get("treatments")
            lst = [dict(t) for t in (cur or []) if isinstance(t, dict) and t.get("id")]

            def gate(i, stylised=False):
                e = areg.get(i)
                if not isinstance(e, dict) or i in ban or e.get("status") != "approved":
                    return False
                return _lr().allowed(e, dict(ctx, tier="stylised") if stylised and not tragedy else ctx)

            def where(i, want=None):
                used = {t.get(k2) for t in lst}
                opts = [w for w in ([want] if want else []) + list(FX_WHERE.get(i) or ()) if w in okv]
                return next((w for w in opts if w not in used), opts[0] if opts else
                            ("sparse_any" if axis == "transitions" else "any"))

            def shown():
                """the devices a viewer gets: a transition on a moment an earlier one already takes never lands
                (devices.py gives each cut one transition, in list order)"""
                if axis != "transitions":
                    return [t for t in lst]
                seen, out_ = set(), []
                for t in lst:
                    if t.get(k2) == "sparse_any" or t.get(k2) not in seen:
                        out_.append(t)
                        seen.add(t.get(k2))
                return out_
            cands = [(e["id"], e.get(k2), e, "world") for e in list(p.get(axis) or []) + list(p.get(f"{axis}_alt") or [])
                     if isinstance(e, dict) and e.get("id") and gate(e["id"])]
            cands += [(i, w, None, f"XEDIT {fam.upper()}") for i, w in (FX_FAMILY.get(fam) or {}).get(axis) or ()
                      if gate(i, stylised=True)]
            ranked = []
            for i, e in areg.items():
                if gate(i):
                    fits, cls = set(e.get("fits") or []), (e.get("params") or {}).get("cls")
                    s = 2.0 * len(fits & tags) + (0.3 if "any" in fits else 0.0) + (1.0 if cls == "punct" else 0.0)
                    if cls == "rescue":                 # whole archive / low-res runs: only where such footage is
                        s += 1.5 if an.get("footage_reality") in ("archive", "mixed", "scarce") else -1.0
                    ranked.append((-s, hashlib.sha1(f"{seed}|{i}".encode("utf-8")).hexdigest(), i))
            cands += [(i, None, None, "registry") for _s, _h, i in sorted(ranked)]
            added = []
            for i, w, pe, src in cands:
                vis = shown()
                if len({t["id"] for t in vis}) >= FX_FLOOR[axis]:
                    break
                if i in {t["id"] for t in lst}:
                    continue
                at = where(i, w if w in okv else None)
                if axis == "transitions" and at != "sparse_any" and at in {t.get(k2) for t in vis}:
                    continue                            # every moment it may take is taken: it would never land
                if len(lst) >= FX_CAP[axis]:            # a full list: a device that never lands (or a repeat) goes
                    hid = [t for t in lst if t not in vis] or \
                          [t for t in reversed(lst) if [x["id"] for x in lst].count(t["id"]) > 1]
                    if not hid:
                        break
                    lst.remove(hid[-1])
                rescue = (areg[i].get("params") or {}).get("cls") == "rescue"
                d = {"id": i, k2: at, "max": int(pe["max"]) if pe and pe.get("max") is not None else (6 if rescue else 3)}
                if pe and pe.get("min_gap_s") is not None:
                    d["min_gap_s"] = float(pe["min_gap_s"])
                elif not rescue:
                    d["min_gap_s"] = 60.0 if axis == "transitions" else 45.0
                lst.append(d)
                added.append(f"{i}@{d[k2]} ({src})")
            for t in lst:                               # a long film: each device's count grows with its length
                base = t.get("max0", t.get("max"))
                base = int(base) if base is not None else (4 if axis == "transitions" else 6)
                if scale > 1.0 or "max0" in t:
                    t["max0"], t["max"] = base, min(12 if axis == "transitions" else 20, int(round(base * scale)))
            if axis == "transitions":
                g["transitions"] = lst
            else:
                foot["treatments"] = lst
            if added:
                out.append(f"{axis} +" + ", +".join(added))
        if scale > 1.0:
            out.append(f"counts x{scale:.1f} for {float(minutes):.0f} min")
        frag = (fxm.adapt(g, "en") or {}).get("fx") or {}
        fx = dict(look["fx"])
        fx["treatments"] = list(frag.get("treatments") or [])
        fx["transitions"] = list(frag.get("transitions") or [])
        look["fx"] = fx
        g["fx_floor"] = list(out)
        if log:
            log(f"look: ✨ footage effects — transitions {fx_key(fx['transitions'], 'at')} · treatments "
                f"{fx_key(fx['treatments'], 'rule')}" + (f" (floor: {'; '.join(out)})" if out else ""))
    except Exception as e:                              # noqa: BLE001 - the designed effects stand
        if log:
            log(f"look: the effects floor was skipped — {type(e).__name__}: {str(e)[:120]}")
    return out


def resolve(an: dict, world_id: str, wants: dict = None, content: dict = None, minutes: int = 0,
            rec: list = None) -> dict:
    """A complete, gated genome: the world's defaults, the wanted ids where the title allows them (wants), the
    per-title content (C's reply) validated. Pure code — the identity repair calls it again and again."""
    W = _worlds_mod()
    wants = dict(wants or {})
    c = content if isinstance(content, dict) else {}
    world = W.WORLDS[world_id]
    p = world["params"]
    tragedy = bool(an.get("tragedy"))
    # v22: the creator's brief wins over the concept's wants and C's overrides (its ids pass the taste gates in
    # _Picker.menu; the identity repair never moves them)
    pins = _pins(an)
    for k, v in (pins.get("wants") or {}).items():
        if k in AXES and isinstance(v, str) and v:
            wants[k] = v
    if pins.get("hero") and not str(wants.get("hero") or "").startswith(pins["hero"] + ":"):
        wants["hero"] = pins["hero"]                    # (a concept's director:map:night already is a map hero)
    bfin = [f for f in ((pins.get("fx") or {}).get("finish") or []) if isinstance(f, str)]
    if bfin:
        wants["finish"] = bfin
    tier = "stylised" if (world.get("tier") == "stylised" or pins.get("tier") == "stylised") and not tragedy \
        else "documentary"
    pk = _Picker(an, world_id, tier)
    ids = {axis: pk.pick(axis, wants.get(axis)) for axis in ORDER}
    # glow strength: the world's, capped by the world, <= 0.3 on paper worlds and tragedies (SPEC 7.6)
    gw = p.get("glow") or {}
    st = _num(c.get("glow_strength", wants.get("glow_strength")), 0.0, 1.0, float(gw.get("strength") or 0.4))
    st = min(st, float(gw.get("cap") if gw.get("cap") is not None else 1.0))
    if tragedy or p.get("ground") in ("paper_desk", "newsprint", "cork_board", "light_table"):
        st = min(st, 0.3)
        if ids["glow"] not in ("none", "halation") and ids["glow"] != (pins.get("wants") or {}).get("glow"):
            pk.repairs.append(f"glow: {ids['glow']} -> none (paper world / tragedy)")
            ids["glow"] = "none"
    if ids["glow"] == "none":
        st = 0.0
    # finish: the world's (or the wanted) FINISHES ids, one vignette at most
    fm, _n = _lr().prefilter("fx", "finishes", pk.ctx)
    if bfin:
        fm = dict(fm, **{f: e for f, e in _lr().menu("fx", "finishes", approved_only=False).items() if f in bfin})
    fin = [f for f in (wants.get("finish") or c.get("finish") or p.get("finish") or []) if f in fm]
    if not fin:
        fin = [f for f in p.get("finish") or [] if f in fm] or ["clean"]
    vig = [f for f in fin if f.startswith("vignette")]
    fin = [f for f in fin if not f.startswith("vignette")] + vig[:1]
    tr, tx = _fx_lists(c.get("treatments"), c.get("transitions"), p, pk.ctx, rec)
    if pins.get("fx") or pins.get("ban_fx"):
        tr, tx = _brief_fx(tr, tx, pins)
    creative = _creative_ready()
    smenu = signature_menu(an, pk.ctx, creative)
    sig = _signature(c.get("signature"), smenu, p, minutes, wants.get("hero", ""))
    # footage: real_share gates (SPEC 7.8) — real only for regimes / politics / true crime; a tragedy keeps real
    # footage unless no footage of the era exists; 0.5 only for history before 1900
    foot_c = c.get("footage") if isinstance(c.get("footage"), dict) else {}
    try:
        rs = float(foot_c.get("real_share") if foot_c.get("real_share") is not None else p.get("real_share", 1.0))
    except (TypeError, ValueError):
        rs = float(p.get("real_share", 1.0))
    rs = min(REAL_SHARES, key=lambda x: abs(x - rs))
    if foot_c.get("real_share") is None and an.get("footage_reality") in ("modern", "mixed"):
        rs = 1.0          # a world's own AI share is for stories that were never filmed: only C asks for it here
    if os.environ.get("AUTOSTYLE_REAL_ONLY", "").strip().lower() in ("1", "true", "yes", "on"):
        rs = 1.0          # the creator's switch: real footage only, whatever the look wants
    tags = _tags(an)
    if tags & REAL_ONLY_TAGS or (tragedy and not (an.get("footage_reality") in ("archive", "scarce")
                                                  and "history_old" in tags)):
        rs = 1.0
    if rs == 0.5 and "history_old" not in tags:
        rs = 0.7
    if rs == 0.7 and tags & {"true_crime", "politics", "regime"}:
        rs = 1.0
    try:
        mh = int(foot_c.get("min_height") or an.get("min_height") or 720)
    except (TypeError, ValueError):
        mh = 720
    mh = mh if mh in (480, 720, 1080) else 720
    cut = _num(foot_c.get("cut_s"), 2.5, 6.0, float(p.get("cut_s") or 4.0))
    chap_w = p.get("chapters") or {}
    ch = c.get("chapters") if isinstance(c.get("chapters"), dict) else {}
    chapters = {"on": bool(ch.get("on", chap_w.get("on", True))),
                "year_cards": bool(ch.get("year_cards", chap_w.get("year_cards", False))),
                "title_card": bool(chap_w.get("title_card", True))}
    if minutes and minutes < 3:
        chapters["on"] = False
    grades = pk.menus.get("grade") or {}
    music = _music(c.get("music") if isinstance(c.get("music"), dict) else {}, ids["music_vibe"], grades,
                   ids["grade"], chapters["on"], tragedy)
    pal = derive_palette(world, an.get("subject_colour") or {}, tragedy,
                         [e.get("accent") for e in (rec or [])[-3:] if isinstance(e, dict)])
    cap_size = int(_num((c.get("captions") or {}).get("size") if isinstance(c.get("captions"), dict) else None,
                        40, 64, (p.get("captions") or {}).get("size") or 48))
    hl = p.get("headlines") or {}
    press = hl.get("press")
    press = _press_era(an) if press == "era" else bool(press)
    if any(s["device"] == "director:press" for s in sig):
        press = True
    g = {"v": V, "world": world_id, "tier": tier, "ground": p.get("ground"), "opening": ids["opening"],
         "palette": pal, "fonts": {"pairing": ids["pairing"]}, "motion": ids["motion"], "texture": ids["texture"],
         "glow": {"family": ids["glow"], "strength": round(st, 2)},
         "text": {"hero": ids["text_hero"], "label": ids["text_label"], "placement": ids["placement"],
                  "case": (p.get("text") or {}).get("case") or "upper",
                  "captions": {"mode": ids["captions_mode"], "pos": ids["captions_pos"], "size": cap_size}},
         "graphics": dict({"engine": "creative" if creative else "documentary"},
                          **({"hero_scene": sig[0]["device"].split(":", 2)[2]} if creative and sig and
                             sig[0]["device"].startswith("director:graphic:") else {})),
         "creative": {"ground": p.get("ground"), "motion": ids["motion"], "texture": ids["texture"]},
         "footage": {"real_share": rs, "frame": ids["frame"], "grade": ids["grade"], "grade_acts": [],
                     "push": ids["push"], "treatments": tr, "cut_s": round(cut, 1), "min_height": mh,
                     "brief": _clean(foot_c.get("brief"), 400), "pick_taste": _clean(foot_c.get("pick_taste"), 300),
                     "official": _strs(foot_c.get("official") or an.get("official") or [], 8, 60)},
         "transitions": tx, "finish": fin, "signature": sig,
         "maps": {"look": ids["map_look"], "sat_grade": ids["sat_grade"],
                  "zoom": True, "fx": True},
         "objects": {"entrance": ids["entrance"], "glow": ids["glow"], "spot_ground": ids["spot_ground"],
                     "label": ids["object_label"], "textcut": ids["textcut"]},
         "headlines": {"skin": ids["headline_skin"], "press": press, "marker": pal["accent2"]},
         "threed": {"preset": ids["threed_preset"]},
         "music": music, "sfx": {"flavor": ids["sfx_flavor"]}, "chapters": chapters,
         "ai_look": p.get("ai_look") if rs < 1.0 else "", "vox": dict(p.get("vox") or {}),
         "pacing": {"scene_share_body": float(p.get("scene_share_body") or 0.38),
                    "scene_share_hook": float(((_reg("worlds", "openings").get(ids["opening"]) or {}).get("params")
                                               or {}).get("share") or p.get("scene_share_hook") or 0.6),
                    "hook_s": float(((_reg("worlds", "openings").get(ids["opening"]) or {}).get("params")
                                     or {}).get("hook_s") or 60), "cut_s": round(cut, 1)},
         "gate": sorted(set(pk.notes)), "repairs": pk.repairs, "_wants": wants}
    return g


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# identity + anti-repeat memory
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def history_path() -> Path:
    p = os.environ.get("AUTOSTYLE_HISTORY", "").strip()
    return Path(p).expanduser() if p else Path.home() / ".frontier" / "autostyle_history.json"


def load_history() -> dict:
    try:
        d = json.loads(history_path().read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("channels", {})
            d.setdefault("genomes", {})
            return d
    except (OSError, ValueError):
        pass
    return {"v": 1, "channels": {}, "genomes": {}}


def _save_history(d: dict) -> None:
    p = history_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass                                            # memory is a bonus: a read-only home never fails a render


def remember(genome: dict, channel: str, title: str, slug: str) -> None:
    W = _worlds_mod()
    d = load_history()
    lst = [e for e in d["channels"].get(channel) or [] if isinstance(e, dict) and e.get("slug") != slug]
    lst.append({"slug": slug, "title": str(title)[:160], "world": genome.get("world"),
                "accent": (genome.get("palette") or {}).get("accent"),
                "identity": W.identity(genome), "concept": str(genome.get("concept") or "")[:160],
                "fx": {"transitions": fx_key(genome.get("transitions"), "at"),
                       "treatments": fx_key((genome.get("footage") or {}).get("treatments"), "rule")},
                "made": time.strftime("%Y-%m-%d %H:%M")})
    d["channels"][channel] = lst[-HISTORY_KEEP:]
    gs = d["genomes"]
    gs.pop(slug, None)
    gs[slug] = {"title": str(title)[:160], "channel": channel, "made": time.strftime("%Y-%m-%d %H:%M"),
                "genome": genome}
    while len(gs) > 60:
        gs.pop(next(iter(gs)))
    _save_history(d)


def recent(channel: str, exclude_slug: str = "", n: int = RECENT_N) -> list:
    """[{slug, title, world, identity}] of the channel's last n looks (newest last), this title excluded."""
    lst = [e for e in load_history()["channels"].get(channel) or [] if isinstance(e, dict)
           and e.get("slug") != exclude_slug and isinstance(e.get("identity"), dict)]
    return lst[-n:]


def _visible(a: dict, b: dict) -> int:
    """How many of the VISIBLE identity axes differ."""
    a, b = a or {}, b or {}
    return sum(1 for k in VISIBLE_AXES if not a.get(k) or a.get(k) != b.get(k))


def deficit(ident: dict, rec: list) -> int:
    """How far an identity is from clearing the anti-repeat rule (0 = clears). rec = the channel's remembered films
    (up to 12, newest last): >= 6 of 12 axes from each of the last 5 and >= 4 from every older one; >= 8 from plain
    Documentary and from v1; >= 3 of the VISIBLE axes (frame, grade, text hero, map, glow, motion) from each of the
    last two films and from Documentary; never the frame either of the last two films wore; no grade two of the
    last three wore."""
    W = _worlds_mod()
    rec = [e for e in rec or [] if isinstance(e, dict) and isinstance(e.get("identity"), dict)]
    near, older = rec[-RECENT_N:], rec[:-RECENT_N]
    d = sum(max(0, MIN_RECENT - W.distance(ident, e["identity"])) for e in near)
    d += sum(max(0, MIN_OLDER - W.distance(ident, e["identity"])) for e in older)
    d += max(0, MIN_BASE - W.distance(ident, W.DOCUMENTARY_IDENTITY))
    d += max(0, MIN_BASE - W.distance(ident, W.V1_IDENTITY))
    d += max(0, MIN_VISIBLE - _visible(ident, W.DOCUMENTARY_IDENTITY))
    for e in rec[-2:]:
        d += max(0, MIN_VISIBLE - _visible(ident, e["identity"]))
        # the real footage is most of the picture (SPEC 7.5): its frame never repeats from either of the last two
        if ident.get("frame") and e["identity"].get("frame") == ident.get("frame"):
            d += 1
    if ident.get("grade") and sum(1 for e in rec[-3:] if e["identity"].get("grade") == ident.get("grade")) >= 2:
        d += 1
    return d


def repair_identity(an: dict, g: dict, rec: list, content: dict = None, minutes: int = 0) -> dict:
    """Deterministic identity repair: walk REPAIR_ORDER, try each axis's allowed alternatives (world list first) and
    keep the first that lowers the deficit; two passes at most. World, music and hero are never moved."""
    W = _worlds_mod()
    cur = g
    d0 = deficit(W.identity(cur), rec)
    if d0 == 0:
        return cur
    pk = _Picker(an, cur["world"], cur["tier"])
    pinned = set(_pins(an).get("wants") or {})          # v22: the creator's brief beats variety
    pinned |= {str(a) for a in (an or {}).get("_keep_axes") or []}   # v22 reflearn.around(): the learned style's axes
    for _pass in range(2):
        for axis in REPAIR_ORDER:
            if d0 == 0:
                break
            if axis in pinned:
                continue
            for alt in pk.alternatives(axis):
                wants = dict(cur.get("_wants") or {})
                if wants.get(axis) == alt:
                    continue
                wants[axis] = alt
                trial = resolve(an, cur["world"], wants, content, minutes, rec)
                d1 = deficit(W.identity(trial), rec)
                if d1 < d0:
                    trial["repairs"] = list(cur.get("repairs") or []) + [
                        f"identity: {axis} -> {alt} (anti-repeat deficit {d0} -> {d1})"]
                    cur, d0 = trial, d1
                    break
    return cur


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# B — concepts
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
PROMPT_B = """You are the creative director of a premium documentary YouTube channel. Every film gets its OWN visual identity — different worlds, different openings, different signature devices — so that no two films on the channel look alike. Real, high-quality footage of the actual events stays the hero of every film; the design decides how it sits on screen and what surrounds it.

TITLE: [TITLE]
THE ANALYSIS: [ANALYSIS]

THE WORLDS (each a complete, tested design system; "fits" = the stories it was made for):
[WORLDS]

OPENINGS (the first 60 seconds):
[OPENINGS]

HERO DEVICES (the one signature device the film keeps coming back to on its motivated beats):
[HEROES]

FOOTAGE FRAMES: [FRAMES]
GRADES (film stocks): [GRADES]
GLOW (one family per film): [GLOWS]
MUSIC VIBES: [VIBES]

RECENT FILMS ON THIS CHANNEL, newest last (the new film must look clearly different from every one of them, never
wear the footage frame of either of the last two, nor a grade two of the last three wore; a world's own frames and
grades only):
[RECENT]
[BRIEF]
Pitch THREE distinct concepts for this film — three different worlds, three different openings, three different hero devices. A concept is one visual idea for the WHOLE film (a metaphor the design keeps), not a template. Order them best first.
Taste: real things on screen; effects only on motivated beats (a reveal, a time jump, a chapter turn, a named person, place, object or number), never wallpaper; no stickers, no clip-art, no posed stock; a tragedy never gets a playful or glossy look; text on screen carries facts, names, numbers, dates and quotes — never the narration retyped.

Reply with ONE JSON object and nothing else:
{"concepts": [{"name": "2-4 words", "metaphor": "one sentence: the visual idea", "reference": "the channel family it borrows from", "world": "", "opening": "", "hero": "", "frame": "", "grade": "", "glow": "", "vibe": "", "why": "at most 20 words"}]}"""


def _brief_menu(d: dict, n: int = 70) -> str:
    return "; ".join(f"{k} ({_clip(e.get('desc'), n)})" for k, e in d.items())


def concepts(engine, title: str, an: dict, rec: list, offline: bool = False) -> list:
    """B — three distinct concepts (validated: real world / opening / hero ids, three different worlds)."""
    W = _worlds_mod()
    tragedy = bool(an.get("tragedy"))
    ctx = _ctx(an, tier="documentary" if tragedy else "stylised")
    worlds, _note = _lr().prefilter("worlds", "worlds", ctx)
    if not worlds:          # (a world with job needs — 3D + archival — only ever when they hold)
        worlds = {k: v for k, v in W.WORLDS.items() if v.get("tier") == "documentary" and _world_needs_ok(k, an)}
    # v22: the worlds the creator's brief points at are offered whatever their tier / status, and ranked first
    # (never past their job needs: _brief_worlds)
    bw = _brief_worlds(an)
    if bw:
        worlds = dict(worlds, **{w: W.WORLDS[w] for w in bw})
    ranked = bw + [k for k in sorted(worlds, key=lambda k: -_fit(worlds[k], an)) if k not in bw]
    raw = {}
    if not offline:
        ops, _n = _lr().prefilter("worlds", "openings", _ctx(an))
        ops = {k: v for k, v in ops.items() if _opening_ok(k, an)}
        heroes = signature_menu(an, _ctx(an), _creative_ready())
        frames, _n = _lr().prefilter("fx", "frames", _ctx(an))
        grades, _n = _lr().prefilter("fx", "grades", _ctx(an))
        glows, _n = _lr().prefilter("text", "glows", _ctx(an))
        vibes, _n = _lr().prefilter("sound", "vibes", _ctx(an))
        rows = []
        for k in ranked:
            e = worlds[k]
            pw = e.get("params") or {}
            rows.append(f"- {k}: {e['desc']} (fits: {', '.join(e.get('fits') or [])}; frames: "
                        f"{'/'.join(x for x in pw.get('frame') or [] if x in frames)}; grades: "
                        f"{'/'.join(x for x in pw.get('grade') or [] if x in grades)}; reference: "
                        f"{pw.get('reference', '')})")
        recent_txt = "\n".join(
            f"- \"{_clip(r.get('title'), 70)}\": world {r['identity'].get('world')}, opening "
            f"{r['identity'].get('opening')}, hero {r['identity'].get('hero')}, frame {r['identity'].get('frame')}, "
            f"grade {r['identity'].get('grade')}, glow {r['identity'].get('glow')}, map {r['identity'].get('map')}, "
            f"music {r['identity'].get('music')}" for r in rec[-RECENT_N:]) or "(none yet)"
        an_txt = json.dumps({k: an[k] for k in ("genre", "tone", "era", "places", "people", "brands", "nouns",
                                                 "footage_reality", "tragedy", "vibe", "motifs", "main_person",
                                                 "first_place") if k in an}, ensure_ascii=False)
        prompt = (PROMPT_B.replace("[TITLE]", title).replace("[ANALYSIS]", an_txt)
                  .replace("[WORLDS]", "\n".join(rows)).replace("[OPENINGS]", _brief_menu(ops, 110))
                  .replace("[HEROES]", "; ".join(f"{k} ({v})" for k, v in heroes.items()))
                  .replace("[FRAMES]", _brief_menu(frames, 60)).replace("[GRADES]", _brief_menu(grades, 50))
                  .replace("[GLOWS]", _brief_menu(glows, 50)).replace("[VIBES]", ", ".join(vibes))
                  .replace("[RECENT]", recent_txt).replace("[BRIEF]", _brief_block(an, "concepts")))
        raw = _ask(engine, prompt)
    out, used = [], set()
    for c in (raw.get("concepts") if isinstance(raw.get("concepts"), list) else [])[:5]:
        if not isinstance(c, dict):
            continue
        w = str(c.get("world") or "")
        if w not in worlds or w in used:
            w = next((k for k in ranked if k not in used), None)
            if w is None:
                continue
        used.add(w)
        out.append({"name": _clean(c.get("name"), 40) or w.replace("_", " ").title(),
                    "metaphor": _clean(c.get("metaphor"), 220), "reference": _clean(c.get("reference"), 80),
                    "world": w, "opening": str(c.get("opening") or ""), "hero": str(c.get("hero") or ""),
                    "frame": str(c.get("frame") or ""), "grade": str(c.get("grade") or ""),
                    "glow": str(c.get("glow") or ""), "vibe": str(c.get("vibe") or ""),
                    "why": _clean(c.get("why"), 160), "by": "model"})
        if len(out) == 3:
            break
    for k in ranked:                                    # fewer than three good concepts: the best-fitting worlds
        if len(out) >= 3:
            break
        if k in used:
            continue
        used.add(k)
        out.append({"name": k.replace("_", " ").title(), "metaphor": worlds[k]["desc"], "reference":
                    (worlds[k].get("params") or {}).get("reference", ""), "world": k, "opening": "", "hero": "",
                    "frame": "", "grade": "", "glow": "", "vibe": "", "why": "best fit by tags", "by": "code"})
    if bw and not any(c["world"] in bw for c in out):   # v22: the brief's world always stands among the candidates
        k = bw[0]
        cand = {"name": k.replace("_", " ").title(), "metaphor": W.WORLDS[k]["desc"],
                "reference": (W.WORLDS[k].get("params") or {}).get("reference", ""), "world": k, "opening": "",
                "hero": "", "frame": "", "grade": "", "glow": "", "vibe": "",
                "why": "the world the creator's brief describes", "by": "brief"}
        out = (out[:2] + [cand]) if len(out) >= 3 else out + [cand]
    return out


def _concept_wants(c: dict) -> dict:
    w = {"opening": c.get("opening"), "hero": c.get("hero"), "frame": c.get("frame"), "grade": c.get("grade"),
         "glow": c.get("glow"), "music_vibe": c.get("vibe")}
    return {k: v for k, v in w.items() if v}


def pick_concept(an: dict, cands: list, rec: list, minutes: int = 0) -> tuple:
    """(index, implied genome, deficit) — the first concept (the model's order) that clears the anti-repeat rule
    (after the deterministic identity repair), preferring a world that fits the title's tags; else the one closest
    to clearing."""
    W = _worlds_mod()
    best = None
    bw = _brief_worlds(an)
    for i, c in enumerate(cands):
        g = resolve(an, c["world"], _concept_wants(c), None, minutes, rec)
        g = repair_identity(an, g, rec, None, minutes)     # a concept that a small repair clears still counts
        d = deficit(W.identity(g), rec)
        fit = _fit(W.WORLDS[c["world"]], an)
        # v22: a world the creator's brief describes beats the anti-repeat memory (variety is the generator's taste)
        miss = int(bool(bw) and c["world"] not in bw)
        key = (miss, d > 0, d, fit <= 0 and not bw, i)     # among the brief's worlds the model's order decides
        c["deficit"], c["fit"] = d, round(fit, 2)
        if best is None or key < best[0]:
            best = (key, i, g, d)
    return best[1], best[2], best[3]


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# C — the genome
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
PROMPT_C = """You are the art director finishing the design of ONE documentary film. The concept is chosen; the world gives a complete, coherent design system. Keep the world's defaults unless THIS title is clearly better served by another allowed id — at most 10 changes in all — and write the parts only this title can have.

TITLE: [TITLE] · LENGTH: [MINUTES]
THE ANALYSIS: [ANALYSIS]
THE CONCEPT: [CONCEPT]
THE WORLD: [WORLD] — [WORLD_DESC]

EVERY AXIS: the world's default, then the other ids this title allows (already filtered for it — use no other id):
[AXES]

SIGNATURE DEVICES this film may use (1 hero + 2 support):
[SIGNATURE]

FOOTAGE TREATMENTS — this world's own palette, id @ its rule, defaults first (only on motivated shots; use no other id): [TREATMENTS]
TRANSITIONS — this world's own palette, id @ its moment, defaults first (cut-centred, only between two real shots; a hard cut stays the default; an empty list = hard cuts only): [TRANSITIONS]
TRANSITION MOMENTS: [ATS] · TREATMENT RULES: [RULES]
[BRIEF]
ASSET PALETTE — the asset files Frontier ships that THIS film may use, as id @ when: what the engine does — what it looks like. Pick 0 to 4, each on ONE motivated moment (a chapter turn, a jump in the years, a warm memory, the archive run); an asset with no such moment in this story stays out. whole_film / every_cut are wallpaper: they only appear in this list when the creator's brief asks for them (never on your own taste). One old TV set per film at most. The film's skins (headline, spotlight ground, map, sfx flavour) join the palette by themselves.
[ASSETS]

Reply with ONE JSON object and nothing else:
{"overrides": {"axis": "id"}, "why": {"axis": "at most 10 words"},
 "assets": [{"id": "", "when": "", "why": "at most 12 words: the beat in this story"}],
 "brief_applied": [{"instruction": "the creator's words", "how": "what this design does with it"}],
 "brief_ignored": [{"instruction": "the creator's words", "why": "the hard rule it breaks, or why nothing can draw it"}],
 "name": "2-4 words: the look's name",
 "footage": {"real_share": 1.0, "brief": "1-2 sentences in English: what the real footage must show (era, place, kind of shot)", "pick_taste": "1 sentence in English: wide vs close, people vs places, motion", "official": ["YouTube channels holding the original footage"], "min_height": 1080, "cut_s": 4.0},
 "treatments": [{"id": "", "rule": "", "max": 3}], "transitions": [{"id": "", "at": "", "max": 3}],
 "signature": [{"device": "", "role": "hero | support", "when": "the motivated beat in words, specific to this story", "min": 1, "max": 3, "min_gap_s": 90}],
 "music": {"acts": [{"mood": "one lowercase word, 3-16 letters", "phrase": "an Epidemic Sound search phrase for this act", "base": "dramatic | quiet | inspiring", "grade": "a grade id for this act"}], "avoid": ["words a wrong track would carry"], "bpm": [60, 100]},
 "chapters": {"on": true, "year_cards": false}, "glow_strength": 0.5,
 "director_notes": ["4 to 8 short lines for the editor of THIS film"],
 "script_notes": ["4 to 8 short lines for the writer of THIS film"],
 "thumbnail": "one or two sentences: the thumbnail of THIS film in this world"}

Rules:
- real_share = real footage / (real + AI pictures): 1.0 when real footage covers the story (always for regimes, politics, true crime and any tragedy); 0.9 / 0.8 only when parts of the story were never filmed; 0.7 or 0.5 only for eras before film.
- music acts: 3 to 4 moods in story order — the first plays under the cold open; the writer will tag every chapter with one of these exact words. Serious stories get serious music; the phrase names instruments and feel (e.g. "cold war espionage analog synth tension"), never "happy", "funny" or a genre that mocks the story.
- signature "when": the exact kind of moment (e.g. "every time a new sum of money moves", "the first time each agent is named"). The hero device needs at least 1 and at most a handful; a once-only device (matchcut, textcut) max 1.
- director_notes: which real footage, documents, places and objects carry this film; what to show the moment a name, a place or a number is said; where to hold on one picture; what never to put on screen. Concrete to this title.
- script_notes: the genre and tone, the cold-open scene (where and when, named outright), the turn, the human detail to look for in each act, how it ends, the facts to get exactly right. Never state a date, number, name or quote you are not certain of — say what to check instead.
- Nothing in the notes repeats a rule of the world; they add what only this title has.
- brief_applied / brief_ignored: only when THE CREATOR'S BRIEF is given — every instruction in it lands in exactly one of the two lists; a look the brief describes overrides the world's defaults, the 10-change limit and the channel's variety; director_notes and script_notes carry the brief's content wishes."""


def _axes_text(pk: "_Picker", g: dict) -> str:
    rows = []
    cur = {"frame": g["footage"]["frame"], "grade": g["footage"]["grade"], "push": g["footage"]["push"],
           "glow": g["glow"]["family"], "motion": g["motion"], "texture": g["texture"],
           "pairing": g["fonts"]["pairing"], "text_hero": g["text"]["hero"], "text_label": g["text"]["label"],
           "placement": g["text"]["placement"], "captions_mode": g["text"]["captions"]["mode"],
           "captions_pos": g["text"]["captions"]["pos"], "map_look": g["maps"]["look"],
           "sat_grade": g["maps"]["sat_grade"], "spot_ground": g["objects"]["spot_ground"],
           "entrance": g["objects"]["entrance"], "object_label": g["objects"]["label"],
           "textcut": g["objects"]["textcut"], "headline_skin": g["headlines"]["skin"], "opening": g["opening"],
           "music_vibe": g["music"]["vibe"], "sfx_flavor": g["sfx"]["flavor"],
           "threed_preset": g["threed"]["preset"]}
    for axis in ORDER:
        d = pk.menus.get(axis) or pk.menu(axis)
        others = [k for k in d if k != cur[axis]]
        desc = _clip((d.get(cur[axis]) or {}).get("desc"), 60)
        rows.append(f"- {axis}: {cur[axis]} ({desc})" + (f" | also: {', '.join(others)}" if others else ""))
    return "\n".join(rows)


def design_genome(engine, title: str, an: dict, concept: dict, base: dict, minutes: int = 0) -> dict:
    """C — the model's overrides + content for the chosen concept (raw, validated by resolve())."""
    W = _worlds_mod()
    pk = _Picker(an, base["world"], base["tier"])
    for axis in ORDER:
        pk.menu(axis)
    world = W.WORLDS[base["world"]]
    smenu = signature_menu(an, pk.ctx, _creative_ready())
    # the WORLD's own footage punctuation only (defaults first): the model may keep, drop or re-time them
    trm, _n = _lr().prefilter("fx", "treatments", pk.ctx)
    txm, _n = _lr().prefilter("fx", "transitions", pk.ctx)
    pt, px = _fx_palette(world["params"], pk.ctx)
    trm = {f"{t['id']} @ {t.get('rule')}": trm[t["id"]] for t in pt}
    txm = {f"{t['id']} @ {t.get('at')}": txm[t["id"]] for t in px}
    an_txt = json.dumps({k: an[k] for k in ("genre", "tone", "era", "places", "people", "brands", "nouns",
                                             "footage_reality", "min_height", "official", "tragedy", "vibe",
                                             "motifs", "main_person", "first_place", "social") if k in an},
                        ensure_ascii=False)
    prompt = (PROMPT_C.replace("[TITLE]", title)
              .replace("[MINUTES]", f"{int(minutes)} minutes" if minutes else "any length")
              .replace("[ANALYSIS]", an_txt)
              .replace("[CONCEPT]", json.dumps({k: concept.get(k) for k in ("name", "metaphor", "reference", "why")},
                                               ensure_ascii=False))
              .replace("[WORLD]", base["world"]).replace("[WORLD_DESC]", world["desc"])
              .replace("[AXES]", _axes_text(pk, base))
              .replace("[SIGNATURE]", "; ".join(f"{k} ({v})" for k, v in smenu.items()))
              .replace("[TREATMENTS]", _brief_menu(trm, 70)).replace("[TRANSITIONS]", _brief_menu(txm, 60))
              .replace("[ATS]", ", ".join(_reg("fx", "transition_at"))).replace("[RULES]", ", ".join(_reg("fx", "rules")))
              .replace("[BRIEF]", _brief_block(an, "genome")).replace("[ASSETS]", _assets_menu(an, base)))
    return _ask(engine, prompt)


def _assets_menu(an: dict, g: dict) -> str:
    try:
        return _lr().load("assets").menu_text(an, g, _pins(an))
    except Exception:                                   # noqa: BLE001 - no catalog: no palette menu
        return "(the asset catalog is not available)"


def _overrides(raw: dict) -> dict:
    ov = raw.get("overrides") if isinstance(raw.get("overrides"), dict) else {}
    out = {}
    for k, v in ov.items():
        if k in AXES and isinstance(v, str) and v.strip() and len(out) < MAX_OVERRIDES:
            out[k] = v.strip()
    return out


def validate(an: dict, concept: dict, raw_c: dict, rec: list, minutes: int = 0, title: str = "") -> dict:
    """The genome: the concept's wants + C's overrides resolved against the gated menus, the content validated,
    the identity repaired, everything recorded (why, repairs, gate notes, identity, distances)."""
    W = _worlds_mod()
    raw_c = raw_c if isinstance(raw_c, dict) else {}
    gate_note = ""
    if not _world_needs_ok(concept.get("world"), an):   # a world past its job needs (a learned style's wants, a brief)
        old, wid = concept.get("world"), _fallback_world(an)
        concept = dict(concept, world=wid, name=wid.replace("_", " ").title(), metaphor=W.WORLDS[wid]["desc"],
                       by="gate")
        gate_note = (f"world: {old} -> {wid} ({old} needs a job with 3D on and real archival film of the story)"
                     if old in W.WORLDS else f"world: {old} -> {wid} (unknown world)")
    wants = _concept_wants(concept)
    wants.update(_overrides(raw_c))
    g = resolve(an, concept["world"], wants, raw_c, minutes, rec)
    g = repair_identity(an, g, rec, raw_c, minutes)
    if gate_note:
        g["repairs"] = [gate_note] + list(g.get("repairs") or [])
    ident = W.identity(g)
    g["identity"] = ident
    g["distances"] = {"documentary": W.distance(ident, W.DOCUMENTARY_IDENTITY), "v1": W.distance(ident, W.V1_IDENTITY),
                      "recent": [{"title": r.get("title"), "d": W.distance(ident, r["identity"])} for r in rec]}
    g["deficit"] = deficit(ident, rec)
    g["analysis"] = an
    g["concept"] = concept.get("metaphor") or concept.get("name") or ""
    g["concept_meta"] = {k: concept.get(k) for k in ("name", "reference", "why", "by")}
    g["name"] = re.sub(r"[^A-Za-z0-9 &'.-]+", "", _fold(str(raw_c.get("name") or concept.get("name") or "")))\
        .strip()[:40] or concept["world"].replace("_", " ").title()
    why = raw_c.get("why") if isinstance(raw_c.get("why"), dict) else {}
    g["why"] = {k: _clip(v, 80) for k, v in why.items() if k in AXES and isinstance(v, str)}
    g["director_notes"] = _lines(raw_c.get("director_notes"), 10)
    g["script_notes"] = _lines(raw_c.get("script_notes"), 10)
    g["thumbnail"] = {"brief": _clean(raw_c.get("thumbnail"), 500)
                      or (W.WORLDS[g["world"]]["params"].get("thumbnail") or "")}
    g["title"] = str(title or "")
    g.pop("_wants", None)
    g["wants"] = wants
    _palette_and_brief(g, an, raw_c)
    return g


def _genome_ids(g: dict) -> dict:
    """{axis: id} of a resolved genome (the AXES keys + world and hero)."""
    f, t, m, o = g.get("footage") or {}, g.get("text") or {}, g.get("maps") or {}, g.get("objects") or {}
    return {"world": g.get("world"), "frame": f.get("frame"), "grade": f.get("grade"), "push": f.get("push"),
            "glow": (g.get("glow") or {}).get("family"), "motion": g.get("motion"), "texture": g.get("texture"),
            "pairing": (g.get("fonts") or {}).get("pairing"), "text_hero": t.get("hero"), "text_label": t.get("label"),
            "placement": t.get("placement"), "captions_mode": (t.get("captions") or {}).get("mode"),
            "captions_pos": (t.get("captions") or {}).get("pos"), "map_look": m.get("look"),
            "sat_grade": m.get("sat_grade"), "spot_ground": o.get("spot_ground"), "entrance": o.get("entrance"),
            "object_label": o.get("label"), "textcut": o.get("textcut"),
            "headline_skin": (g.get("headlines") or {}).get("skin"), "opening": g.get("opening"),
            "music_vibe": (g.get("music") or {}).get("vibe"), "sfx_flavor": (g.get("sfx") or {}).get("flavor"),
            "threed_preset": (g.get("threed") or {}).get("preset"),
            "hero": next((s.get("device") for s in g.get("signature") or [] if s.get("role") == "hero"), "")}


def _palette_and_brief(g: dict, an: dict, raw_c: dict) -> None:
    """v22, in place: the asset palette (lookreg.assets — the brief's asks, C's picks, the story's motivated defaults,
    the skins the film wears anyway) with its cut-side devices merged into the genome's transitions, and the record
    of the creator's brief: what was pinned, what landed, what did not and why (genome["brief"])."""
    pins = _pins(an)
    ban = set(pins.get("ban_fx") or [])
    brief_fx = []
    try:
        A = _lr().load("assets")
        pal, notes = A.palette(raw_c.get("assets"), an, g, pins)
        g["assets"], g["asset_notes"] = pal, notes[:20]
        add = A.realize(pal, an)["transitions"]
        brief_fx = [t["id"] for t in A.realize([o for o in pal if o.get("by") == "brief"], an)["transitions"]]
        if add:
            seen, out = set(), []
            for t in add + [t for t in g.get("transitions") or [] if isinstance(t, dict)]:
                k = (t.get("id"), t.get("at"))
                if k in seen or t.get("id") in ban:
                    continue
                seen.add(k)
                out.append(dict(t))
            g["transitions"] = out[:4]
        clash = A.medium_clash(pins)                    # a VHS-wrapped film loses the film weave, and back
        if clash:
            foot = g.get("footage") or {}
            foot["treatments"] = [t for t in foot.get("treatments") or [] if t.get("id") not in clash["treatments"]]
            g["transitions"] = [t for t in g.get("transitions") or [] if t.get("id") not in clash["transitions"]]
            g["finish"] = [f for f in g.get("finish") or [] if f not in clash["finish"]] or ["clean"]
            if foot.get("frame") in (clash.get("frames") or []):   # no projected film gate round a VHS picture
                new = "pillar_43_on_blurred_self" if an.get("footage_reality") == "archive" else "full"
                g["repairs"] = list(g.get("repairs") or []) + [f"frame: {foot['frame']} -> {new} (the brief's medium)"]
                foot["frame"] = new
                W = _worlds_mod()
                g["identity"] = W.identity(g)
                g["distances"]["documentary"] = W.distance(g["identity"], W.DOCUMENTARY_IDENTITY)
    except Exception as e:                              # noqa: BLE001 - the look stands without a palette
        g["assets"], g["asset_notes"] = [], [f"asset palette skipped — {type(e).__name__}: {str(e)[:100]}"]
    if not pins.get("text"):
        return
    rec = {k: copy.deepcopy(pins.get(k)) for k in ("text", "sha", "about_look", "source", "note", "look", "reference",
                                                    "labels", "cues", "banned_cues", "wants", "hero", "worlds", "tier",
                                                    "fx", "assets", "suggest", "ban_assets", "ban_pairs", "ban_fx",
                                                    "must", "must_not") if k in pins}
    ids, applied, missed = _genome_ids(g), [], []
    for axis, want in (pins.get("wants") or {}).items():
        got = ids.get(axis)
        if got == want:
            applied.append(f"{axis} = {want}")
        else:
            missed.append(f"{axis} = {want}: the look has {got} (the id is unknown or a hard rule keeps it out)")
    if pins.get("worlds"):
        (applied if g.get("world") in pins["worlds"] else missed).append(
            f"world {g.get('world')}" + ("" if g.get("world") in pins["worlds"] else
                                         f" (the brief pointed at {', '.join(pins['worlds'][:3])})"))
    if pins.get("hero"):
        hit = str(ids.get("hero") or "") == pins["hero"] or str(ids.get("hero") or "").startswith(pins["hero"] + ":")
        (applied if hit else missed).append(f"hero device {ids.get('hero') if hit else pins['hero']}")
    have_fx = {t.get("id") for t in list(g.get("transitions") or []) + list((g.get("footage") or {}).get("treatments")
                                                                             or []) if isinstance(t, dict)}
    for k in ("treatments", "transitions"):
        for t in (pins.get("fx") or {}).get(k) or []:
            (applied if t.get("id") in have_fx else missed).append(f"{k[:-1]} {t.get('id')}")
    have_a = {(o.get("id"), o.get("when")) for o in g.get("assets") or []}
    for a in pins.get("assets") or []:
        ok = (a[0], a[1] if len(a) > 1 else "") in have_a
        (applied if ok else missed).append(f"asset {a[0]} @ {a[1] if len(a) > 1 else '?'}")
    for b in pins.get("ban_assets") or []:
        (missed if any(o.get("id") == b for o in g.get("assets") or []) else applied).append(f"no {b}")
    for a in pins.get("ban_pairs") or []:               # a use ruled out ("no light leaks on every cut")
        (missed if tuple(a[:2]) in have_a else applied).append(f"no {a[0]} @ {a[1]}")
    # the look's taste ("a warm look" -> a warm-memory leak): offered through the gates, never counted as an order
    taste = [f"asset {o.get('id')} @ {o.get('when')}" for o in g.get("assets") or [] if o.get("by") == "brief_taste"]

    def rows(v, k2):
        return [{"instruction": _clip(r.get("instruction"), 160), k2: _clip(r.get(k2), 160)}
                for r in (v if isinstance(v, list) else []) if isinstance(r, dict) and r.get("instruction")][:12]
    rec.update(applied=applied, missed=missed, taste=taste, model_applied=rows(raw_c.get("brief_applied"), "how"),
               ignored=rows(raw_c.get("brief_ignored"), "why"),
               unlock=[x for x in dict.fromkeys(_brief_unlock(pins) + brief_fx) if x])
    g["brief"] = rec


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# build — genome -> style
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _font_row(family: str):
    """The assets/fonts file of a libass family (fonts.json), the boldest upright one."""
    try:
        rows = [r for r in (_lr().load("fonts").load().get("by_family") or {}).get(family) or []
                if (r.get("engines") or {}).get("libass") and not r.get("italic")]
    except Exception:                                   # noqa: BLE001
        rows = []
    rows = [r for r in rows if (HERE / str(r.get("file") or "")).is_file()]
    return max(rows, key=lambda r: int(r.get("weight") or 400)) if rows else None


def _css_stack(family: str) -> str:
    low = family.lower()
    if any(k in low for k in ("mono", "courier", "elite", "vt323")):
        return f"'{family}', 'Courier New', monospace"
    if any(k in low for k in ("garamond", "playfair", "serif", "cinzel", "lora", "slab", "zilla", "dm serif")):
        return f"'{family}', Georgia, serif"
    return f"'{family}', Helvetica, Arial, sans-serif"


def _is_serif(family: str) -> bool:
    return _css_stack(family).endswith("serif") and "sans-serif" not in _css_stack(family)


def _merge(look: dict, key: str, val) -> None:
    """One look key from a module's fragment: dicts the base already has are merged key by key (youtube, maps,
    photofx, headlines, sound, threed); everything else is the module's own value."""
    if key == "captions" and isinstance(val, dict) and not val.get("off") and not val.get("mode"):
        # line captions: the fragment's keys (font, size, position) over the base's, so the base's still-caption
        # keys survive (karaoke False, upper, outline, shadow, line_chars) — a whole-dict replace turned word-flash
        # karaoke ON (make_video: karaoke unless it is False; reviewer B2). Off / a kit mode are taken as they are.
        d = dict(look[key]) if isinstance(look.get(key), dict) and not look[key].get("off") \
            and not look[key].get("mode") else {}
        d.update(copy.deepcopy(val))
        d.setdefault("karaoke", False)
        look[key] = d
    elif key in ("youtube", "maps", "photofx", "headlines", "sound", "threed", "docgfx") and isinstance(val, dict) \
            and isinstance(look.get(key), dict):
        d = dict(look[key])
        d.update(copy.deepcopy(val))
        look[key] = d
    else:
        look[key] = copy.deepcopy(val)


def _hook_notes(g: dict, an: dict) -> str:
    op = (_reg("worlds", "openings").get(g.get("opening")) or {}).get("params") or {}
    lines = [str(op.get("notes") or "").strip()]
    first = an.get("first_place") or (an.get("places") or [""])[0]
    lines.append(f"Name the place on screen as soon as it is said ({first}): its map or a place label — the "
                 "viewer must know where this is within the first sentences." if first else
                 "The first place named gets its map or a place label on its name.")
    lines.append("A real page inside the first 40 seconds: " + ("an old newspaper (press) of the era"
                                                                if g["headlines"].get("press") else
                                                                "the real article (headline)")
                 + " on the first reported fact.")
    lines.append("A vox collage somewhere inside the intro, on the sentence that crowds the most facts together.")
    hero = next((s for s in g.get("signature") or [] if s.get("role") == "hero"), None)
    if hero and hero["device"].startswith("director:"):
        lines.append(f"This film's signature ({hero['device'].split(':', 1)[1]}) appears in the hook at least once"
                     + (f": {hero['when']}" if hero.get("when") else "") + ".")
    return " ".join(x for x in lines if x)


def _cinema(g: dict) -> dict:
    ch = g.get("chapters") or {}
    cin = {"chapter_cards": bool(ch.get("on")), "title_card": bool(ch.get("on") and ch.get("title_card", True)),
           "year_cards": bool(ch.get("year_cards")), "dust_on_archive": g["footage"]["frame"] != "film_gate",
           "pop_every": 0, "pop_max": 0, "tv_every": 0, "framed_every": 0, "labels": False,
           "strobe_guard": True, "dark": g.get("ground") not in ("newsprint", "light_table")}
    try:                                                # v22: the asset palette's cinema keys (old TV, VHS cards, dust)
        cin.update({k: v for k, v in _lr().load("assets").cinema_keys(g).items() if k != "chapter_cards"})
    except Exception:                                   # noqa: BLE001 - the look's own cinema keys stand
        pass
    return cin


def _chapter_block(g: dict, lang: str) -> tuple:
    """(outline block, script block) — the chapter + mood format of this film (prompts.DOC_CRAFT_CHAPTERS_*)."""
    try:
        import prompts
        o_t, s_t = prompts.DOC_CRAFT_CHAPTERS_OUTLINE, prompts.DOC_CRAFT_CHAPTERS_SCRIPT
    except (ImportError, AttributeError):
        return "", ""
    acts = (g.get("music") or {}).get("acts") or []
    moods = [a["mood"] for a in acts]
    if not moods:
        return "", ""
    help_ = "; ".join(f"{a['mood']} = {a['phrase']}" for a in acts)
    rep = lambda t: (t.replace("[MOODS]", ", ".join(moods)).replace("[FIRST_MOOD]", moods[min(1, len(moods) - 1)])  # noqa: E731
                     .replace("[MOOD_HELP]", help_))
    return rep(o_t), rep(s_t)


# ── 3D + archival film (nocturne_dossier, Robin 2026-10-04 on the fern Anthropoid sample: "wtf to je extrémně dobrý")
_WORLD_LOOK_SOFT = ("preset", "brief", "pick_taste")   # the genome's own value wins (its 3D preset, C's footage brief)


def _archival_3d(g: dict) -> dict:
    """The 3D + archival look a genome wears, or {}: its world's params (look / features_on / reduced_allow —
    nocturne_dossier), else the world a learned library style stands for (lookreg.worlds.LEARNED_WORLDS:
    fern_nocturne -> nocturne_dossier; reflearn lays that style's keys on through look_overrides.json, the build keeps
    its archival fragments and switches the footage on). Never raises."""
    try:
        W = _worlds_mod()
        has = lambda p: bool(p.get("look") or p.get("reduced_allow") or p.get("features_on"))   # noqa: E731
        wid = str((g or {}).get("world") or "")
        p = (W.WORLDS.get(wid) or {}).get("params") or {}
        if not has(p):
            lr = (g or {}).get("learned") if isinstance((g or {}).get("learned"), dict) else {}
            wid = (getattr(W, "LEARNED_WORLDS", {}) or {}).get(str(lr.get("ref") or ""), "")
            p = (W.WORLDS.get(wid) or {}).get("params") or {}
        if not has(p) or not _world_needs_ok(wid, (g or {}).get("analysis") or {}):
            return {}           # (a learned style on a job without 3D — reflearn's own switch read the channel — adds nothing)
        return {"world": wid, "look": copy.deepcopy(p.get("look") or {}), "features_on": list(p.get("features_on") or []),
                "allow": list(p.get("reduced_allow") or [])}
    except Exception:                                   # noqa: BLE001 - the look without it is still a look
        return {}


def _world_look(look: dict, wl: dict, preset: str = "") -> list:
    """A 3D + archival world's own look keys on top of the module fragments, in place (dicts key by key): look.threed
    gets the archive keys (archive_share, bursts, edge flash, desk photos, shares — threed._cfg reads a preset-only
    look.threed as a 10-15 % accent), look.youtube the archive-first sources and the archive floor (a floor is only
    ever LOWERED here), look.credits the corner credit. The genome's 3D preset and C's footage brief / pick taste win
    over the world's; strict text stays forced (Robin 10-03). Returns the look keys written."""
    done = []
    for key, val in (wl or {}).items():
        if not isinstance(val, dict):
            continue
        d = dict(look[key]) if isinstance(look.get(key), dict) else {}
        for k, v in val.items():
            if k in _WORLD_LOOK_SOFT and d.get(k):
                continue
            if k == "min_height" and isinstance(v, dict) and isinstance(d.get(k), dict):
                try:
                    v = dict(d[k], **{f: min(int(d[k].get(f) or h), int(h)) for f, h in v.items()})
                except (TypeError, ValueError):
                    v = dict(d[k])
            d[k] = copy.deepcopy(v)
        if key == "threed" and preset:
            d["preset"] = preset                        # the genome's preset (the brief may have pinned another)
        look[key] = d
        done.append(key)
    if isinstance(look.get("youtube"), dict):
        look["youtube"]["strict_text"] = True           # never burned-in text on YouTube footage, whatever a look says
    return done


def _features_on(st: dict, keys, log=None) -> list:
    """The switches a 3D + archival look turns on (world params features_on: YouTube, which also brings the archive.org
    films — threed._cfg drops the archive share on a job with YouTube off), only ones the channel offers. Recorded in
    features.auto_own, so features.resolve lets the look's choice win while the creator leaves that Options tick at the
    channel's default; a tick the creator changed still wins. In place; returns what it turned on."""
    feats = st.get("features") if isinstance(st.get("features"), dict) else None
    keys = [str(k) for k in keys or []]
    if feats is None or not keys or not isinstance(feats.get("on"), list):
        return []                                       # (no "on" list = everything offered is on already)
    offered = feats.get("offered") if isinstance(feats.get("offered"), list) else None
    on = list(feats["on"])
    add = [k for k in keys if (offered is None or k in offered) and k not in on]
    if not add:
        return []
    feats = copy.deepcopy(feats)
    feats["channel_on"] = list(feats["channel_on"]) if isinstance(feats.get("channel_on"), list) else on
    feats["on"] = on + add
    feats["auto_own"] = list(dict.fromkeys(list(feats.get("auto_own") or []) + add))
    st["features"] = feats
    if log:
        log(f"look: ✨ this look switches on {', '.join(add)} (real archival film between the 3D) — an Options tick "
            "changed from the channel's default still wins")
    return add


def build(genome: dict, info: dict, channel: str = "documentary", job=None, title: str = "", log=None) -> dict:
    """The style auto_style.json holds: the channel's own style (always the documentary base: features, prompts,
    youtube and voice come from it), every module's fragment merged, the brain's own keys on top."""
    log = log or (lambda *_a: None)
    g = genome
    an = g.get("analysis") or {}
    src = info.get(channel) or {}
    st = copy.deepcopy(src)
    for k in ("order", "builtin", "tagline", "points", "match", "tab", "tabs", "auto_style", "cost"):
        st.pop(k, None)
    look = st["look"] if isinstance(st.get("look"), dict) else {}
    st["look"] = look
    look.pop("sample", None)
    _drop_identity(look)                                 # 10-21: the channel's XEDIT identity is not the ✨ look's
    lang = an.get("language") if an.get("language") in ("cs", "pl", "de") else lang_code(src.get("language"))
    reduced = channel in THREED_CHANNELS
    # every module's own fragment (one writer per look key); a module without adapt yet returns {}
    frags = _lr().adapt_all(g, lang)
    errs = {k: v for k, v in (_lr().ERRORS or {}).items() if k.endswith(".adapt")}
    if errs:
        log(f"look: autostyle v2 — a registry's adapt failed, its look keys stay as they were: {errs}")
    allow = {"text", "maps", "sound", "threed"} if reduced else None
    arch = _archival_3d(g)          # 3D + archival (nocturne_dossier / the learned fern_nocturne look) or {}
    if allow is not None and arch:
        # its real archival film keeps the look's archival identity on the 3d channel too: fx (mono grade, finish,
        # film-gate treatment, the dip at a time jump) and footage (floors, strict text, the per-title brief)
        allow |= set(arch.get("allow") or ())
    for ws, frag in frags.items():
        if allow is not None and ws not in allow:
            continue
        for key, val in (frag or {}).items():
            _merge(look, key, val)
    if arch:
        done = _world_look(look, arch.get("look") or {}, (g.get("threed") or {}).get("preset"))
        log(f"look: ✨ 3D + archival film ({arch['world']}) — "
            + (f"look keys {', '.join(done)}; " if done else "")
            + f"archive {((look.get('threed') or {}).get('archive_share'))} of the video, sources "
            + f"{'/'.join((look.get('youtube') or {}).get('sources') or [])}")
    pal = g["palette"]
    accent = pal["accent"]
    look["accent"] = [accent, pal["ink"], pal["accent2"], look.get("warn") if isinstance(look.get("warn"), str)
                      else "#C4553F"]
    look["caption_accent"] = _ass(accent)
    # the title face: the pairing's head, embedded wherever a page draws it (docgfx title_font_file, map titles)
    try:
        heads = _lr().load("pairings").fonts_of(g["fonts"]["pairing"], lang)
    except Exception:                                   # noqa: BLE001
        heads = {}
    head = heads.get("head") or "Inter Display Black"
    row = _font_row(head)
    if row:
        look["title_font"] = _css_stack(head)
        look["title_weight"] = str(int(row.get("weight") or 700))
        look["title_font_file"] = Path(row["file"]).name
        if str(look.get("graphics") or "").lower() == "documentary" and not _is_serif(head):
            d = dict(look["docgfx"]) if isinstance(look.get("docgfx"), dict) else {}
            d.setdefault("serif", "'EB Garamond'")
            look["docgfx"] = d
    # fallbacks while a module has no adapt (wave 2 / 3 not shipped): the knobs the engine honours today
    if not frags.get("maps") and look.get("maps") is not False:
        m = dict(look["maps"]) if isinstance(look.get("maps"), dict) else {}
        skin = g["maps"]["look"]
        try:
            import maps as _maps
            skins = getattr(_maps, "SKINS", {})
        except Exception:                               # noqa: BLE001
            skins = {}
        if skin in skins or not skins:
            m["skin"] = skin
            if skin in DARK_MAP_SKINS:
                m["colors"] = {"pin": accent, "pinLight": pal["glow"], "route": pal["accent2"]}
            elif skin in LIGHT_MAP_SKINS:
                dark = pal.get("accent_ground") or _lighten_to(accent, "#E8DCC0", 4.5, up=False)
                m["colors"] = {"pin": dark, "pinLight": _mix(dark, "#FFFFFF", 0.3), "route": dark}
        look["maps"] = m
    if not frags.get("objects") and not reduced:
        h = dict(look["headlines"]) if isinstance(look.get("headlines"), dict) else {}
        if g["headlines"].get("press"):
            h["press"] = True
        mk = g["headlines"].get("marker")
        if mk and _lum(mk) > 0.3:
            h["marker"] = mk
        if h:
            look["headlines"] = h
    if not reduced and any(s["device"] == "director:strip" for s in g.get("signature") or []):
        pf = dict(look["photofx"]) if isinstance(look.get("photofx"), dict) else {}
        pf["strip"] = True
        look["photofx"] = pf
    music = g.get("music") or {}
    if not frags.get("sound"):
        snd = dict(look["sound"]) if isinstance(look.get("sound"), dict) else {}
        acts = music.get("acts") or []
        mus = {a["mood"]: a["phrase"] for a in acts}
        if acts:
            mus[""] = acts[0]["phrase"]
            for base in ("dramatic", "quiet", "inspiring"):
                a = next((a for a in acts if a["base"] == base), None)
                if a and base not in mus:
                    mus[base] = a["phrase"]
        ep = dict(snd.get("epidemic")) if isinstance(snd.get("epidemic"), dict) else {}
        ep.update({"music": mus, "avoid": list(music.get("avoid") or []), "bpm": list(music.get("bpm") or [])})
        snd["epidemic"] = ep
        snd["vibe"] = music.get("vibe")
        look["sound"] = snd
        shelf = (VIBE_MUSIC.get(music.get("vibe")) or VIBE_MUSIC["serious_documentary"])[2]
        if not (MUSIC_DIR / shelf).is_dir():
            shelf = channel if (MUSIC_DIR / channel).is_dir() else "documentary"
        look["music"] = {"shelf": shelf, "mood": []}
    if reduced:
        _features_on(st, arch.get("features_on"), log)  # 3D + archival: YouTube on (it brings the archive.org films)
        st["auto"] = _auto_block(g, channel, title)
        return _finish_style(st, g, channel, job, title)
    # the footage layer (cinema.py): an EXPLICIT dict, so a v2 look never inherits a base's TV / pop / frame mix
    look["cinema"] = _cinema(g)
    if g["chapters"].get("on"):
        o_b, s_b = _chapter_block(g, lang)
        if o_b:
            pr = dict(st.get("prompts") or {})
            pr["outline"] = str(pr.get("outline") or "") + o_b
            pr["script"] = str(pr.get("script") or "") + s_b
            st["prompts"] = pr
    # AI pictures (SPEC 7.8): real_share < 1.0 -> AI stills in the period look of the world, a few animated
    rs = float(g["footage"]["real_share"])
    feats = copy.deepcopy(st.get("features")) if isinstance(st.get("features"), dict) else {}
    chan_on = list(feats.get("on") or [])
    on = [k for k in chan_on if k not in ("ai_images", "depth")]
    if rs < 1.0:
        on.append("ai_images")
        W = _worlds_mod()
        look["still_suffix"] = W.AI_LOOKS.get(g.get("ai_look") or "photoreal_era", W.AI_LOOKS["photoreal_era"])
        mx = {0.9: 0, 0.8: 2, 0.7: 3, 0.5: 4}.get(rs, 0)
        if mx:
            look["animate"] = {"every": 3, "max": mx, "seconds": 5}
        pace = dict(st["pacing"]) if isinstance(st.get("pacing"), dict) else {}
        pace["mix"] = [round((1 - rs) * 70), round(rs * 70), 30]
        st["pacing"] = pace
        per_min = round((1 - rs) * 0.7 * 60.0 / max(2.5, float(g["footage"].get("cut_s") or 4.0)), 1)
        log(f"look: ✨ this look adds AI pictures (real footage {int(rs * 100)} %: about {per_min} AI stills a minute"
            + (f", {mx} animated" if mx else "") + ", a few cents a minute) where the story was never filmed — "
            "the look decides this unless the AI-pictures tick in Options is changed from the channel's default; "
            "AUTOSTYLE_REAL_ONLY=1 keeps real footage only")
    else:
        look.pop("animate", None)
    if feats:
        feats["on"] = on
        feats["auto_own"] = ["ai_images"]
        feats["channel_on"] = chan_on
        st["features"] = feats
    if arch:
        _features_on(st, arch.get("features_on"), log)
    pace = dict(st["pacing"]) if isinstance(st.get("pacing"), dict) else {}
    gp = g.get("pacing") or {}
    pace["scene_share_body"] = round(float(gp.get("scene_share_body") or 0.38), 2)
    pace["scene_share_hook"] = round(float(gp.get("scene_share_hook") or 0.6), 2)
    pace["hook_s"] = float(gp.get("hook_s") or 60)
    pace["cut_s"] = float(gp.get("cut_s") or 4.0)
    pace["hook_notes"] = _hook_notes(g, an)
    st["pacing"] = pace
    op = (_reg("worlds", "openings").get(g.get("opening")) or {}).get("params") or {}
    if op.get("soundups"):
        sb = dict(look["soundbites"]) if isinstance(look.get("soundbites"), dict) else {}
        sb["soundups"] = max(int(sb.get("soundups") or 0), int(op["soundups"]))
        look["soundbites"] = sb
    st["signature"] = copy.deepcopy(g.get("signature") or [])
    st["director_notes"] = list(g.get("director_notes") or [])
    st["script_notes"] = list(g.get("script_notes") or [])
    tb = dict(st["thumbnail"]) if isinstance(st.get("thumbnail"), dict) else {}
    if (g.get("thumbnail") or {}).get("brief"):
        tb["brief"] = g["thumbnail"]["brief"]
    tb["accent"] = accent
    st["thumbnail"] = tb
    st["auto"] = _auto_block(g, channel, title)
    return _finish_style(st, g, channel, job, title)


def _auto_block(g: dict, channel: str, title: str) -> dict:
    hero = next((s["device"] for s in g.get("signature") or [] if s.get("role") == "hero"), "")
    return {"v": V, "look": g.get("name"), "reason": _clip(g.get("concept"), 200), "base": channel,
            "world": g.get("world"), "borrow": "", "fields": [], "palette": [g["palette"]["accent"],
                                                                           g["palette"]["accent2"]],
            "title_font": (g.get("fonts") or {}).get("pairing"), "grade": g["footage"]["grade"],
            "map_skin": g["maps"]["look"], "music": [g["music"]["vibe"]], "pace": f"cut {g['footage']['cut_s']} s",
            "hero": hero, "title": str(title or ""), "made": time.strftime("%Y-%m-%d %H:%M"),
            "genome": g, "reg_versions": _lr().versions(), "assets": _palette_text(g), "brief": _brief_summary(g)}


def _palette_text(g: dict) -> str:
    try:
        return _lr().load("assets").describe(g.get("assets") or [])
    except Exception:                                   # noqa: BLE001
        return ""


def _brief_summary(g: dict) -> dict:
    """auto_style.json "auto" -> "brief": the creator's instructions this look was designed for and what was applied
    ({} without a brief). restore() reads "text" back."""
    b = g.get("brief") if isinstance(g.get("brief"), dict) else {}
    if not b.get("text"):
        return {}
    return {"text": b["text"], "sha": b.get("sha"), "look": b.get("look") or "; ".join(b.get("labels") or []),
            "about_look": bool(b.get("about_look")), "read_by": b.get("source") or "",
            "reference": b.get("reference") or "", "applied": list(b.get("applied") or []),
            "not_applied": list(b.get("missed") or []), "taste": list(b.get("taste") or []),
            "model_applied": list(b.get("model_applied") or []), "ignored": list(b.get("ignored") or [])}


def _lock_captions(st: dict, was: dict = None, log=None) -> list:
    """Robin 2026-10-04 ("a subtitles dávej dolů bro vždycky"): an auto look's captions ALWAYS sit at the bottom of
    the frame, whatever its genome or a genkit look_overrides.json asks (textfx.lock_look: the position goes to the
    bottom band of the look's fx frame, center_subtitles is dropped). In place; `was` (genkit's undo record) gets the
    pre-lock values so strip_genkit stays exact. Returns what moved. Never raises."""
    look = st.get("look") if isinstance(st, dict) else None
    if not isinstance(look, dict):
        return []
    before = {k: (copy.deepcopy(look[k]) if k in look else _GK_NONE) for k in ("captions", "center_subtitles")}
    try:
        import textfx
        notes = textfx.lock_look(look)
    except Exception as e:                              # noqa: BLE001 - the look itself is still usable
        (log or (lambda *_a: None))(f"look: caption position check failed — {type(e).__name__}: {str(e)[:100]}")
        return []
    if notes and isinstance(was, dict):
        for k, v in before.items():
            if k not in was and (copy.deepcopy(look[k]) if k in look else _GK_NONE) != v:
                was[k] = v
    if notes and log:
        log("look: captions kept at the bottom — " + "; ".join(notes)[:300])
    return notes


def _finish_style(st: dict, g: dict, channel: str, job, title: str) -> dict:
    _lock_captions(st)                                  # Robin 10-04: captions always at the bottom
    key = (Path(job).name if job else "") or str(title or g.get("name"))
    st["name"] = f"{PREFIX}{_slug(g.get('name') or 'look')}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:4]}"
    st["label"] = g.get("name") or "Custom Documentary"
    st["variant_of"] = channel
    json.dumps(st, ensure_ascii=False)                  # a style that cannot be saved never reaches the engine
    return st


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# D — bind (after the outline / script: called from director.draft)
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _nearest_act(mood: str, acts: list) -> dict:
    m = str(mood or "").lower()
    for a in acts:
        if a["mood"] == m:
            return a
    base = "quiet" if m in ("quiet", "sad", "grief", "loss", "calm", "melancholy", "aftermath") else \
        "inspiring" if m in ("inspiring", "hopeful", "triumphant", "hope", "lift", "rise") else "dramatic"
    return next((a for a in acts if a["base"] == base), acts[0] if acts else {})


def bind(engine, job, style: str, log=None) -> bool:
    """D — once the script's chapters exist: each chapter's mood -> its grade (look.fx.grade_acts, act 0 = the cold
    open) and every mood the writer used gets a music phrase (look.sound.epidemic.music). Code only, no model
    call; idempotent; saved into job/auto_style.json so a re-render keeps it. False when there is nothing to bind."""
    log = log or (getattr(engine, "log", None) or (lambda *_a: None))
    info = (getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}
    auto = info.get("auto") if isinstance(info.get("auto"), dict) else {}
    if int(auto.get("v") or 0) != V or not isinstance(auto.get("genome"), dict):
        return False
    job = Path(job)
    try:
        chapters = json.loads((job / "chapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        chapters = []
    chapters = [c for c in chapters if isinstance(c, dict)] if isinstance(chapters, list) else []
    g = auto["genome"]
    acts = ((g.get("music") or {}).get("acts")) or []
    look = info.get("look") if isinstance(info.get("look"), dict) else {}
    if not acts or not chapters:
        return False
    sig = json.dumps([c.get("mood") for c in chapters], ensure_ascii=False)
    if auto.get("bound") == sig:
        return False
    main = (g.get("footage") or {}).get("grade") or "natural"
    grade_acts = [acts[0].get("grade") or main]
    moods_used = []
    for c in chapters:
        a = _nearest_act(c.get("mood"), acts)
        grade_acts.append(a.get("grade") or main)
        if c.get("mood"):
            moods_used.append((re.sub(r"[^a-z]", "", str(c["mood"]).lower()), a))
    fx = look.get("fx") if isinstance(look.get("fx"), dict) else None
    changed = []
    if fx is not None and len(set(grade_acts)) > 1:
        fx["grade_acts"] = grade_acts
        changed.append(f"grade per act {grade_acts}")
    snd = look.get("sound") if isinstance(look.get("sound"), dict) else None
    ep = snd.get("epidemic") if isinstance(snd, dict) and isinstance(snd.get("epidemic"), dict) else None
    if ep is not None and isinstance(ep.get("music"), dict):
        for mood, a in moods_used:
            if mood and mood not in ep["music"] and a.get("phrase"):
                ep["music"][mood] = a["phrase"]
                changed.append(f"music '{mood}' -> {a['phrase']!r}")
    auto["bound"] = sig
    auto["bind"] = {"chapters": len(chapters), "grade_acts": grade_acts, "changed": changed,
                    "at": time.strftime("%Y-%m-%d %H:%M")}
    try:
        f = job / FILE
        saved = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(saved, dict) and saved.get("name") == info.get("name"):
            tmp = f.with_name(f.name + ".tmp")
            # saved as designed: a kit written for the title (genkit/) is laid over it again on every load
            tmp.write_text(json.dumps(without_genkit(info), ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(f)
    except (OSError, ValueError):
        pass
    if changed:
        log("look: ✨ bound to the chapters — " + "; ".join(changed)[:300])
    return bool(changed)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# v2.1 — a motion-graphics kit written for THIS title: <job>/genkit/ (kit.json + kit.js [+ fonts], look_overrides.json)
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Opt-in by the folder alone: a job without genkit/ renders exactly as before. The overlay is laid on the auto look in
# memory every time the look is loaded (restore / make / genkit_sync) and never saved into auto_style.json, so removing
# the folder gives the designed look back. Its paths are the job's own: a farm pod that unpacked the job finds it.
GENKIT = "genkit"                         # = kits.GENKIT_DIR
GENKIT_STAMP = "genkit_applied.json"      # what this job's graphics were last planned for (a new kit re-plans them)
_GK_NONE = "<genkit:none>"                # "was" marker: the key was not in the look before the overlay
_GK_OWN = ("graphics", "kit", "genkit")   # the kit sets these itself; look_overrides.json never does
_GK_EXTRA_KEYS = ("center_subtitles", "kit_palette", "kit_fonts")   # engine look keys no registry fragment writes
# id-valued fields checked against the registries: (look key, path, workstream, axis); "[]" walks a list
_GK_IDS = (
    ("fx", ("frame",), "fx", "frames"), ("fx", ("grade",), "fx", "grades"), ("fx", ("push",), "fx", "pushes"),
    ("fx", ("grade_acts", "[]"), "fx", "grades"), ("fx", ("treatments", "[]", "id"), "fx", "treatments"),
    ("fx", ("treatments", "[]", "rule"), "fx", "rules"), ("fx", ("transitions", "[]", "id"), "fx", "transitions"),
    ("fx", ("transitions", "[]", "at"), "fx", "transition_at"),
    ("textfx", ("hero",), "text", "devices"), ("textfx", ("label",), "text", "devices"),
    ("textfx", ("placement",), "text", "placements"), ("textfx", ("case",), "text", "cases"),
    ("textfx", ("glow", "family"), "text", "glows"), ("captions", ("mode",), "text", "caption_modes"),
    ("maps", ("look",), "maps", "looks"), ("maps", ("skin",), "maps", "looks"),
    ("maps", ("sat_grade",), "maps", "sat_grades"),
    ("photofx", ("spot_ground",), "objects", "spot_grounds"), ("photofx", ("spot_cam",), "objects", "spot_cams"),
    ("photofx", ("entrance",), "objects", "entrances"), ("photofx", ("label",), "objects", "object_labels"),
    ("photofx", ("textcut_style", "id"), "objects", "textcuts"), ("headlines", ("skin",), "objects", "headline_skins"),
    ("sound", ("vibe",), "sound", "vibes"), ("sound", ("sfx_flavor",), "sound", "sfx_flavors"),
    ("threed", ("preset",), "threed", "presets"),
)


def _gk_reg(ws: str, axis: str) -> set:
    try:
        return set(((getattr(_lr().load(ws), "REGISTRY", {}) or {}).get(axis)) or {})
    except Exception:                                   # noqa: BLE001 - a broken registry checks nothing
        return set()


def _gk_walk(node, old, path: tuple, ids: set, where: str, log) -> None:
    """Drop the unknown ids under `path` in `node` (in place): a list item goes, a field falls back to the look's own."""
    head, rest = path[0], path[1:]
    if head == "[]":
        if not isinstance(node, list):
            return
        keep = []
        for it in node:
            v = it if not rest else (it.get(rest[0]) if isinstance(it, dict) else None)
            if isinstance(v, str) and v not in ids:
                log(f"look: genkit override {where}{'[].' + rest[0] if rest else '[]'} — unknown id {v!r} dropped")
                continue
            keep.append(it)
        node[:] = keep
        return
    if not isinstance(node, dict) or head not in node:
        return
    if rest:
        _gk_walk(node[head], old.get(head) if isinstance(old, dict) else None, rest, ids, f"{where}.{head}", log)
        return
    v = node[head]
    if isinstance(v, str) and v not in ids:
        prev = old.get(head) if isinstance(old, dict) else None
        if isinstance(prev, str) and prev in ids:
            node[head] = prev
        else:
            node.pop(head, None)
        log(f"look: genkit override {where}.{head} — unknown id {v!r} dropped (the look keeps {prev!r})")


def _gk_merge(old, new):
    if isinstance(old, dict) and isinstance(new, dict):
        out = copy.deepcopy(old)
        for k, v in new.items():
            out[k] = _gk_merge(out[k], v) if k in out else copy.deepcopy(v)
        return out
    return copy.deepcopy(new)


def _gk_overrides(st: dict, f: Path, log) -> dict:
    """{look key: merged value} from look_overrides.json, every key and id checked against the registries."""
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
    except OSError:
        return {}
    except ValueError as e:
        log(f"look: genkit/look_overrides.json is not valid JSON — ignored ({str(e)[:80]})")
        return {}
    if isinstance(raw, dict) and set(raw) == {"look"} and isinstance(raw["look"], dict):
        raw = raw["look"]
    if not isinstance(raw, dict):
        return {}
    look = st.get("look") or {}
    g = (st.get("auto") or {}).get("genome")
    known = set(look) | set(_GK_EXTRA_KEYS)
    if isinstance(g, dict):
        try:
            lang = (g.get("analysis") or {}).get("language") or "en"
            for frag in _lr().adapt_all(g, lang).values():
                known |= set(frag or {})
        except Exception:                               # noqa: BLE001 - the look's own keys still count
            pass
    raw = dict(raw)
    pal_raw = raw.pop("assets", None)                   # v22: an asset palette, checked by lookreg.assets
    out = {}
    for k in _GK_ASSET_KEYS:                            # a raw overlay / leak / dust key: off is always fine; on
        if k in raw:                                    # becomes a palette entry (same gates: never wallpaper)
            v = _gk_asset_key(k, raw.pop(k), log)
            if isinstance(v, dict):
                pal_raw = (list(pal_raw) if isinstance(pal_raw, list) else []) + [v]
            elif v is not None:
                out[k] = v
    for k, v in raw.items():
        k = str(k)
        if k in _GK_OWN:
            log(f"look: genkit override '{k}' ignored — the kit sets it itself")
            continue
        if k not in known:
            log(f"look: genkit override '{k}' dropped — not a look key the registries know")
            continue
        old = look.get(k)
        if isinstance(old, dict) and not isinstance(v, dict) and v not in (False, None):
            log(f"look: genkit override '{k}' dropped — the look holds a dict there, not {type(v).__name__}")
            continue
        new = _gk_merge(old, v)
        for k_, path, ws, axis in _GK_IDS:
            ids = _gk_reg(ws, axis) if k_ == k else set()
            if ids:
                _gk_walk(new, old, path, ids, k, log)
        if k == "youtube" and isinstance(new, dict):
            new["strict_text"] = True                   # Robin 10-03: no burned-in text on YouTube footage, ever
        out[k] = new
    if pal_raw is not None:
        out.update(_gk_assets(st, g if isinstance(g, dict) else {}, pal_raw, out, log))
    return _gk_brief_lock(g if isinstance(g, dict) else {}, look, out, log)


# genome axis -> the look paths that carry it (reflearn.LOOK_AXES is the same map, read the other way)
_GK_AXIS_PATHS = {
    "frame": (("fx", "frame"),), "grade": (("fx", "grade"), ("fx", "grade_acts")), "push": (("fx", "push"),),
    "glow": (("textfx", "glow", "family"),), "text_hero": (("textfx", "hero"),), "text_label": (("textfx", "label"),),
    "placement": (("textfx", "placement"),), "map_look": (("maps", "look"), ("maps", "skin")),
    "sat_grade": (("maps", "sat_grade"),), "spot_ground": (("photofx", "spot_ground"),),
    "entrance": (("photofx", "entrance"),), "object_label": (("photofx", "label"),),
    "textcut": (("photofx", "textcut_style"),), "headline_skin": (("headlines", "skin"),),
    "music_vibe": (("sound", "vibe"),), "sfx_flavor": (("sound", "sfx_flavor"),), "threed_preset": (("threed", "preset"),),
}
_GK_MISSING = object()


def _gk_get(node, path):
    for p in path:
        if not isinstance(node, dict) or p not in node:
            return _GK_MISSING
        node = node[p]
    return node


def _gk_put(node, path, value) -> None:
    """node[path] = value (in place); _GK_MISSING removes the leaf."""
    for p in path[:-1]:
        if not isinstance(node.get(p), dict):
            if value is _GK_MISSING:
                return
            node[p] = {}
        node = node[p]
    if value is _GK_MISSING:
        node.pop(path[-1], None)
    else:
        node[path[-1]] = copy.deepcopy(value)


def _gk_brief_lock(g: dict, look: dict, out: dict, log) -> dict:
    """v22 reflearn fix (review 10-04): a title kit's look_overrides.json never overrules the creator's brief — on
    every axis the brief governs (brief_axes: pinned by lookreg.brief, or its colour / sound / frame in the brief's
    look words) the look keeps the value the design gave it, and a device the brief bans (ban_fx) leaves the kit's
    fx lists. In place on `out`; logged. Never raises."""
    try:
        an = g.get("analysis") if isinstance(g.get("analysis"), dict) else {}
        gov, pins = brief_axes(an), _pins(an)
        ban = set(pins.get("ban_fx") or [])
        if not gov and not ban:
            return out
        kept = []
        for ax, why in gov.items():
            for path in _GK_AXIS_PATHS.get(ax, ()):
                k = path[0]
                if not isinstance(out.get(k), dict):
                    continue
                new_v, old_v = _gk_get(out[k], path[1:]), _gk_get(look.get(k), path[1:])
                if new_v is _GK_MISSING or new_v == old_v:
                    continue
                _gk_put(out[k], path[1:], old_v)
                kept.append(f"{'.'.join(path)} {new_v!r} ({why[:60]})")
        if ban and isinstance(out.get("fx"), dict):
            for lk in ("treatments", "transitions"):
                lst = out["fx"].get(lk)
                if isinstance(lst, list):
                    gone = [t.get("id") for t in lst if isinstance(t, dict) and t.get("id") in ban]
                    if gone:
                        out["fx"][lk] = [t for t in lst if not (isinstance(t, dict) and t.get("id") in ban)]
                        kept.append(f"fx.{lk} {', '.join(gone)} (the brief bans it)")
        for k in [k for k in out if k in look and out[k] == look[k]]:
            out.pop(k)                                  # nothing of the kit's value is left there
        if kept:
            log("look: genkit overrides kept out for the creator's brief — " + "; ".join(kept)[:400])
    except Exception as e:                              # noqa: BLE001 - the overrides as they were
        log(f"look: brief check of the genkit overrides skipped — {type(e).__name__}: {str(e)[:100]}")
    return out


_GK_ASSET_KEYS = ("overlay", "overlay_png", "dust", "leak")


def _gk_asset_key(k: str, v, log):
    """A look_overrides.json overlay / overlay_png / dust / leak: switching one OFF is returned as the value (False /
    ""); switching one ON becomes a palette entry {id, when} (a catalogued file only) that _gk_assets validates like
    any other. None = dropped (logged)."""
    if v in (None, "", False):
        return False if k in ("dust", "leak") else ""
    if k in ("dust", "leak"):
        if v is True:
            return {"id": "overlay_dust", "when": "whole_film"} if k == "dust" else \
                {"id": "lightleak", "when": "every_cut"}
        log(f"look: genkit override '{k}' dropped — true or false only")
        return None
    try:
        A = _lr().load("assets")
        kind = "overlay_video" if k == "overlay" else "overlay_still"
        hit = next((i for i, e in A.CATALOG.items() if e.get("kind") == kind and str(v) in (e.get("files") or [])
                    and e.get("offer")), "")
    except Exception:                                   # noqa: BLE001
        hit = ""
    if hit and (HERE / "assets" / str(v)).is_file():
        return {"id": hit, "when": "whole_film"}
    log(f"look: genkit override '{k}' {v!r} dropped — not a catalogued {k} file (lookreg.assets)")
    return None


def _gk_assets(st: dict, g: dict, pal_raw, out: dict, log) -> dict:
    """look_overrides.json "assets": [{id, when}] — the kit's asset palette, validated by lookreg.assets (the
    creator's brief still wins: its asks join, its bans hold) and turned into look keys (overlay, overlay_png, dust,
    leak, cinema, the fx transitions it brings). Returns {look key: value}."""
    rows = [r for r in (pal_raw if isinstance(pal_raw, list) else []) if isinstance(r, dict) and r.get("id")]
    if not rows:
        return {}                                       # no entries: the look keeps the palette it was designed with
    try:
        A = _lr().load("assets")
        an = g.get("analysis") or {}
        pal, notes = A.palette(rows, an, g, _pins(an))
        r = A.realize(pal, an)
    except Exception as e:                              # noqa: BLE001 - the look keeps its own palette
        log(f"look: genkit asset palette ignored — {type(e).__name__}: {str(e)[:100]}")
        return {}
    look = st.get("look") or {}
    res = dict(r["look"])
    if r["cinema"]:
        cin = dict(out.get("cinema") or look.get("cinema") or {})
        cin.update({k: v for k, v in r["cinema"].items() if k != "chapter_cards"})
        res["cinema"] = cin
    if r["transitions"]:
        fx = copy.deepcopy(out.get("fx") or look.get("fx") or {})
        if isinstance(fx, dict):
            ban = set(_pins(g.get("analysis") or {}).get("ban_fx") or [])
            seen, txs = set(), []
            for t in r["transitions"] + [t for t in fx.get("transitions") or [] if isinstance(t, dict)]:
                key = (t.get("id"), t.get("at"))
                if key not in seen and t.get("id") not in ban:
                    seen.add(key)
                    txs.append(t)
            fx["transitions"] = txs[:4]
            res["fx"] = fx
    log("look: genkit asset palette — " + A.describe(pal) + (f" (dropped: {'; '.join(notes)[:200]})" if notes else ""))
    return res


def strip_genkit(st: dict) -> dict:
    """The look as designed (in place): the genkit overlay taken off again."""
    look = st.get("look") if isinstance(st, dict) else None
    gk = look.pop("genkit", None) if isinstance(look, dict) else None
    if isinstance(gk, dict):
        for k, v in (gk.get("was") or {}).items():
            if v == _GK_NONE:
                look.pop(k, None)
            else:
                look[k] = v
        if "sig_was" in gk:
            st["signature"] = gk["sig_was"]
    return st


def without_genkit(st: dict) -> dict:
    """A copy of the style without the genkit overlay (the style itself when it has none)."""
    lk = st.get("look") if isinstance(st, dict) else None
    return strip_genkit(copy.deepcopy(st)) if isinstance(lk, dict) and "genkit" in lk else st


def _genkit_stamp(job: Path, name: str, log) -> None:
    """A kit new to this job (or one taken away) re-plans its graphics: the director chose graphic types from the old
    menu (director_raw.json / director.json / motion/doc_scenes.json) and the kit drops types it does not have. A
    revised kit.js / kit.json draws its scenes again (motion/kit_*). No genkit and no stamp: nothing happens."""
    f = job / GENKIT_STAMP
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    if not name and old is None:
        return
    new = {"kit": name}
    if name:
        import kits
        d = job / GENKIT
        h = hashlib.sha1()
        for p in sorted(d.rglob("*")):         # what the scenes are drawn from (not notes, sheets or ._ files)
            if (p.is_file() and not p.name.startswith(".") and p.name != "look_overrides.json"
                    and p.suffix.lower() in (".json", ".js", ".ttf", ".otf", ".woff", ".woff2")):
                h.update(p.relative_to(d).as_posix().encode("utf-8"))
                h.update(p.read_bytes())
        new["types"] = sorted((kits.KITS.get(name) or {}).get("types") or {})
        new["sha"] = h.hexdigest()[:16]
    if old == new:
        return
    o = old if isinstance(old, dict) else {}
    replan = o.get("kit", "") != new["kit"] or o.get("types") != new.get("types")
    gone = 0
    mo = job / "motion"
    if mo.is_dir():
        for p in list(mo.glob("kit_*")):
            if p.is_file():
                p.unlink(missing_ok=True)
                gone += 1
    if replan:
        for p in (job / "director_raw.json", job / "director.json", mo / "doc_scenes.json"):
            if p.exists():
                p.unlink(missing_ok=True)
                gone += 1
    what = ("the title kit was taken away" if not name else "the kit written for this title is new here"
            if o.get("kit", "") != name else "the title kit was revised")
    log(f"look: ✨ {what} — " + ("the director plans the graphics again" if replan else "its scenes are drawn again")
        + (f" ({gone} cached file(s) cleared)" if gone else ""))
    try:
        if name:
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(json.dumps(new, indent=1), encoding="utf-8")
            tmp.replace(f)
        else:
            f.unlink(missing_ok=True)
    except OSError:
        pass


def genkit(st: dict, job, log=None, invalidate: bool = False) -> str:
    """Lay this job's own kit over an auto look, in place: look_overrides.json merged (each key and id checked against
    the registries, unknown ones dropped with a log line), then kit.json registered (kits.job_kit) and the look's
    graphics switched to it (graphics "kit", kit = its name; signature graphic types the kit lacks are left out).
    `invalidate` (render paths): a new or revised kit clears the caches planned for the old one (_genkit_stamp).
    Returns the kit's name ("" = the look keeps its own graphics). Never raises."""
    log = log or (lambda *_a: None)
    name = ""
    try:
        strip_genkit(st)
        if not isinstance(st, dict) or not str(st.get("name") or "").startswith(PREFIX) or not job:
            return ""
        job = Path(job)
        d = job / GENKIT
        if d.is_dir():
            look = st["look"] if isinstance(st.get("look"), dict) else {}
            st["look"] = look
            was, gk = {}, {}
            ov = _gk_overrides(st, d / "look_overrides.json", log) if (d / "look_overrides.json").is_file() else {}
            for k, v in ov.items():
                was[k] = copy.deepcopy(look[k]) if k in look else _GK_NONE
                look[k] = v
            _bg_keep_apply(st, ov)                      # Fr-P4: what the run already used stays over the overrides
            if ov:
                _lock_captions(st, was, log)            # Robin 10-04: a kit's captions / frame never lift them
            if (d / "kit.json").is_file():
                import kits
                name = kits.job_kit(job)
                if not name:
                    log("look: genkit/kit.json could not be loaded (it needs name, js, types and palette, and a name no "
                        "built-in kit has) — the look keeps its own graphics")
            if name:
                import kits
                for k in ("graphics", "kit"):
                    was[k] = copy.deepcopy(look[k]) if k in look else _GK_NONE
                look["graphics"], look["kit"] = "kit", name
                types = set(kits.durations(name))
                sig = st.get("signature")
                if isinstance(sig, list):
                    keep = [s for s in sig if not (isinstance(s, dict) and str(s.get("device") or "").startswith(
                        "director:graphic:") and str(s["device"]).split(":", 2)[2] not in types)]
                    if len(keep) != len(sig):
                        gk["sig_was"] = copy.deepcopy(sig)
                        st["signature"] = keep
            if was:
                look["genkit"] = dict(gk, kit=name, manifest=str(d / "kit.json") if name else "", was=was,
                                      overrides=sorted(ov))
                log(f"look: ✨ this title's own kit — "
                    + (f"{(kits.KITS.get(name) or {}).get('label') or name} ({len(kits.durations(name))} scene types)"
                       if name else "no kit")
                    + (f"; look overrides: {', '.join(sorted(ov))}" if ov else ""))
    except Exception as e:                              # noqa: BLE001 - the designed look is always right
        log(f"look: the title kit (genkit/) was not applied — {type(e).__name__}: {str(e)[:120]}")
        try:
            strip_genkit(st)
        except Exception:                               # noqa: BLE001
            pass
        name = ""
    if invalidate and job:
        try:
            _genkit_stamp(Path(job), name, log)
        except Exception as e:                          # noqa: BLE001 - a stale cache is a worse picture, not a crash
            log(f"look: genkit cache check failed — {type(e).__name__}: {str(e)[:100]}")
    return name


def genkit_sync(engine, job, name: str, log=None) -> bool:
    """For a look this process registered already (make_video._pick_variant's shortcut): its genkit laid on again, in
    case the kit was written or revised since. True when the look changed (it is then registered again)."""
    st = (getattr(engine, "STYLE_INFO", {}) or {}).get(name)
    if not isinstance(st, dict) or not str(name).startswith(PREFIX):
        return False
    log = log or getattr(engine, "log", None)
    keep_brief(engine, st, None)                        # v22: run_pipeline's set_extra("") must not drop the brief
    before = json.dumps((st.get("look") or {}).get("genkit"), sort_keys=True, default=str)
    genkit(st, job, log, invalidate=True)
    if json.dumps((st.get("look") or {}).get("genkit"), sort_keys=True, default=str) == before:
        return False
    register(st, engine)
    return True


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# into the engine, and back on a re-render
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def offered(style: str, info: dict) -> bool:
    """Whether a channel designs its look per title: Documentary, a style that says "auto_style": true, and the 3d
    channel only when AUTOSTYLE_3D=1 (its reduced genome is plumbing until the 3D presets ship)."""
    s = (info or {}).get(style) or {}
    if not s or s.get("variant_of"):
        return False
    if style in THREED_CHANNELS and s.get("auto_style") is not True:
        return os.environ.get("AUTOSTYLE_3D", "").strip().lower() in ("1", "true", "yes", "on")
    return style in CHANNELS or s.get("auto_style") is True


class _SwapView:
    """styles.apply_to_engine's view of the engine while other threads of the run read it (speed 10-23, Fr-P4: the
    background learn's join registers the final look beside the footage thread): its own STYLE_INFO, which
    apply_to_engine clears and refills, then copied into the engine's table key by key — never empty in between, the
    run's look swapped in one assignment. Every other table is the engine's own (apply_to_engine sets them per key)."""

    def __init__(self, engine):
        object.__setattr__(self, "_engine", engine)
        object.__setattr__(self, "STYLE_INFO", {})

    def __getattr__(self, k):
        return getattr(object.__getattribute__(self, "_engine"), k)

    def __setattr__(self, k, v):
        setattr(object.__getattribute__(self, "_engine"), k, v)


def register(st: dict, engine, motion_mod=None, swap: bool = False) -> str:
    """Make the style known to this run (and kept across a reload of the style files). `swap` (a run whose other
    threads read STYLE_INFO): the engine's table is updated in place, entry by entry (_SwapView)."""
    import styles as _st
    if motion_mod is None:
        import motion as motion_mod
    name = str(st["name"])
    if name.startswith(PREFIX):                         # Robin 10-04: every auto look's captions at the bottom
        _lock_captions(st, None, getattr(engine, "log", None))
    runtime = getattr(_st, "RUNTIME", None)
    if isinstance(runtime, dict):
        runtime[name] = st
    _st.STYLES[name] = st
    if swap and isinstance(getattr(engine, "STYLE_INFO", None), dict):
        view = _SwapView(engine)
        _st.apply_to_engine(view, motion_mod)
        info = engine.STYLE_INFO
        for k, v in view.STYLE_INFO.items():
            info[k] = v
        for k in [k for k in list(info) if k not in view.STYLE_INFO]:
            info.pop(k, None)
    else:
        _st.apply_to_engine(engine, motion_mod)
    if name.startswith(PREFIX):
        getattr(engine, "CENTER_SUB_STYLES", set()).discard(name)   # styles.apply_to_engine only ever adds
    return name


def save(job, st: dict) -> Path:
    f = Path(job) / FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    return f


def restore(engine, job, name: str = "", channel: str = "documentary") -> str:
    """The look this video was given on its first render (job/auto_style.json), registered again — "" if none, and
    "" for a v1 look (rejected by Robin: the run designs a v2 look instead; the v1 file is kept as
    auto_style.v1.json)."""
    f = Path(job) / FILE
    try:
        st = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(st, dict) or not str(st.get("name") or "").startswith(PREFIX) or (name and st["name"] != name):
        return ""
    auto = st.get("auto") if isinstance(st.get("auto"), dict) else {}
    try:
        v = int(auto.get("v") or 1)
    except (TypeError, ValueError):
        v = 1
    if v < V:
        try:
            old = f.with_name("auto_style.v1.json")
            if not old.exists():
                old.write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError:
            pass
        return ""
    look = st.get("look") if isinstance(st.get("look"), dict) else {}
    if look.get("footage_grade") and not SAFE_FILTER.match(str(look["footage_grade"])):
        look.pop("footage_grade", None)               # a hand-edited file never reaches ffmpeg unchecked
    st["variant_of"] = st.get("variant_of") or channel
    keep_brief(engine, st, getattr(engine, "log", None))   # v22: the creator's instructions the look was made for
    upgrade(engine, job, st, channel, getattr(engine, "log", None))   # 10-16: XEDIT + the effects floor, once (saved)
    relearn_if_due(engine, job, st, channel, getattr(engine, "log", None))   # 10-16: a learn refused for access
    genkit(st, job, getattr(engine, "log", None), invalidate=True)   # v2.1: the title's own kit (genkit/), if any
    return register(st, engine)


UPGRADE_V = 1           # auto_style.json "auto"."upgraded"."v": what a look has been brought up to (1 = XEDIT + fx floor)


def upgrade(engine, job, st: dict, channel: str = "documentary", log=None) -> list:
    """A ✨ look made before 2026-10-16 gets, on its next render, what every new look has: the XEDIT edit library
    (_xedit_default + this title's edit palette and brand kit, _xedit_palette; the long-film guard included) and the
    effects floor (_fx_floor) — once: auto_style.json is saved with "upgraded" {v, what, at}, so later renders keep the
    look as upgraded. AUTOSTYLE_XEDIT_UPGRADE=0 leaves old looks as they were (AUTOSTYLE_XEDIT=0: no XEDIT, the floor
    still comes). Never on a farm pod / burst worker. In place; returns what changed. Never raises."""
    log = log or (lambda *_a: None)
    done = []
    try:
        auto = st.get("auto") if isinstance(st, dict) and isinstance(st.get("auto"), dict) else None
        g = auto.get("genome") if auto and isinstance(auto.get("genome"), dict) else None
        if not g or not job or _on_worker() or _env_off("AUTOSTYLE_XEDIT_UPGRADE"):
            return done
        up = auto.get("upgraded") if isinstance(auto.get("upgraded"), dict) else {}
        try:
            if int(up.get("v") or 0) >= UPGRADE_V:
                return done
        except (TypeError, ValueError):
            pass
        base = str(auto.get("base") or channel or "documentary")
        minutes = _job_minutes(job)
        title = str(auto.get("title") or g.get("title") or "")
        look = st.get("look") if isinstance(st.get("look"), dict) else {}
        v6 = look.get("v6")
        if not (isinstance(v6, dict) and v6.get("xedit")):
            _xedit_default(st, g, base, minutes, log, brief=creator_brief(engine, job))
            v6 = look.get("v6")
            if isinstance(v6, dict) and v6.get("xedit"):
                _xedit_palette(engine, st, g, title, base, log)
                done.append("XEDIT")
        if _fx_floor(st, g, minutes, log):
            done.append("effects floor")
        auto["upgraded"] = {"v": UPGRADE_V, "what": done, "at": time.strftime("%Y-%m-%d %H:%M")}
        save(job, st)
        if done:
            log(f"look: ✨ this video's look was made before {' and the '.join(done)} came to every ✨ look — it wears "
                "them from this render on (AUTOSTYLE_XEDIT_UPGRADE=0 keeps older looks as they were)")
    except Exception as e:                              # noqa: BLE001 - the look as it was is still right
        log(f"look: bringing this video's look up to date was skipped — {type(e).__name__}: {str(e)[:120]}")
    return done


def keep_brief(engine, st: dict, log=None) -> str:
    """A re-render keeps the creator's brief (v22): the look in auto_style.json was designed for it, so when this run
    was started without extra instructions (a farm spec, a timeline re-render, an empty box) the engine gets them back
    (make_video.set_extra) for every prompt that is written again. A run WITH other instructions keeps those for the
    prompts and the look it was first given (logged). AUTOSTYLE_KEEP_BRIEF=0 turns this off. Returns the brief now in
    force ("" = none). Never raises."""
    try:
        b = (st.get("auto") or {}).get("brief") if isinstance(st, dict) else None
        txt = str((b or {}).get("text") or "").strip() if isinstance(b, dict) else ""
        cur = str(getattr(engine, "_EXTRA", "") or "").strip()
        if not txt:
            return cur
        if not cur:
            if os.environ.get("AUTOSTYLE_KEEP_BRIEF", "1").strip().lower() in ("0", "false", "off", "no"):
                return ""
            if callable(getattr(engine, "set_extra", None)):
                engine.set_extra(txt)
                if log:
                    log(f"look: ✨ the creator's instructions this look was designed for are kept for this re-render: "
                        f"\"{_clip(txt, 140)}\"")
            return txt
        if _brief_sha(cur) != b.get("sha") and log:
            log("look: the extra instructions changed since this look was designed — the prompts follow the new ones, "
                "the look stays as first designed (delete auto_style.json and style.txt to design it again)")
        return cur
    except Exception:                                   # noqa: BLE001 - the look itself is unaffected
        return str(getattr(engine, "_EXTRA", "") or "")


def _source_slug(title: str, job) -> str:
    src = os.environ.get("AUTOSTYLE_SOURCE_TITLE", "").strip()
    if not src and job is not None:
        try:
            src = (Path(job) / "source_title.txt").read_text(encoding="utf-8").strip().splitlines()[0]
        except (OSError, IndexError):
            src = ""
    return title_slug(src or title)


def design(engine, title: str, language: str = "English", minutes: int = 0, channel: str = "documentary",
           offline: bool = False, log=print, probe: dict = None, brief: str = None, threed: bool = None) -> dict:
    """A + B + C (+ validation and repair): the genome for a title. Returns {"genome", "concepts", "chosen"}.
    brief: the creator's extra instructions (None = the engine's, creator_brief()) — the highest-priority input.
    threed: whether the job draws 3D (None = job_3d(engine, channel): the channel's switch) — a world with job needs
    (nocturne_dossier: 3D + real archival film) is offered only when it holds; kept as analysis["job_3d"]."""
    lc = lang_code(language)
    t0 = time.time()
    brief = creator_brief(engine) if brief is None else str(brief or "").strip()[:4000]
    if offline:
        an = offline_analysis(title, language, brief=brief)
    else:
        pr = probe if probe is not None else probes(title, title_lang(title) if title_lang(title) != "en" else lc,
                                                    log)
        an = analyse(engine, title, language, minutes, pr, brief=brief)
    an["job_3d"] = job_3d(engine, channel) if threed is None else bool(threed)
    if brief and log:
        log("look: ✨ the creator's brief leads this design — " + _brief_line(_pins(an))[:300])
    slug = title_slug(title)
    rec = recent(channel, exclude_slug=slug, n=HISTORY_KEEP)     # all 12 kept: the last 5 strictly, older ones weakly
    cands = concepts(engine, title, an, rec, offline=offline)
    idx, base, _d = pick_concept(an, cands, rec, minutes)
    chosen = cands[idx]
    raw_c = {} if offline else design_genome(engine, title, an, chosen, base, minutes)
    g = validate(an, chosen, raw_c, rec, minutes, title)
    g["made_s"] = round(time.time() - t0, 1)
    return {"genome": g, "concepts": cands, "chosen": idx, "raw_c": raw_c}


def learn_style(engine, title: str, job, g: dict, d: dict = None, channel: str = "documentary", minutes: int = 0,
                log=print) -> dict:
    """v22 reflearn.py: the title's style LEARNED from a viral reference of its niche (the library first, else
    research -> watch -> spec -> a kit written for the title -> validate) into <job>/genkit/, which genkit() lays on
    after the save; with a fresh design `d`, the genome is re-validated around the learned wants (reflearn.around).
    AUTOSTYLE_LEARN=0 switches it off (library = reuse only, fresh = research even when the library fits). Returns
    the genome to build (genome["learned"] records the reference, minutes and $) — the given one on any failure: a
    learn never costs the look.
    A kept genome (`d` None: a language version of a title already designed) reuses the reference its look was
    learned from; one whose look learned nothing keeps that look as it is (no new research: every version of a title
    wears the same style) — unless that learn failed for an ACCESS reason that may be gone now (_relearn_due).
    2026-10-16: a learn that finds nothing is recorded in genome["learned"] (_learn_failure: why, retry, tries)."""
    try:
        import reflearn
        if not reflearn.enabled() or not job:
            return g
        if d is None and not ((g or {}).get("learned") or {}).get("ref"):
            due, why = _relearn_due(g, job, engine, title, channel)
            if not due:
                log("look: this title's look learned no style from a reference — this version keeps it as it is"
                    + (f" ({why})" if why else ""))
                return g
            log(f"look: ✨ this title's style could not be learned before — learning it now: {why}")
        t0 = time.time()
        rec = reflearn.learn(engine, title, job, g, log=log, minutes=minutes, channel=channel)
        if not rec:
            fail = _learn_failure(job, g, t0)
            if fail:
                g["learned"] = fail
            return g
        out = (reflearn.around(d, rec, channel=channel, minutes=minutes, title=title, log=log) if d else None) or g
        out["learned"] = reflearn.summary(rec)
        return out
    except (Exception, SystemExit) as e:                # noqa: BLE001 - the designed look is always right
        log(f"look: learning the style from a reference was skipped — {type(e).__name__}: {str(e)[:120]}")
        return g


# ── a learn that failed for an ACCESS reason is tried again (2026-10-16: the Hamhung film's learn was refused by
# YouTube with no Gemini key, and every re-render kept the unlearned look for ever) ────────────────────────────────────
LEARN_TRIES = 3                                         # learns per look, the first one included
_LEARN_TIME_KINDS = ("render_gate", "budget", "model_unavailable")


def _learn_failure(job, g: dict, t0: float = 0.0) -> dict:
    """genome["learned"] for a learn that found nothing, from <job>/reflearn/learn.json (written by this try, not an
    older one): the reasons, whether a later render should try again (an access cause: YouTube refused, no video-model
    key, the render gate, the time budget, the model calls), the tries so far and what access this computer had. {}
    when there is no fresh record."""
    try:
        f = Path(job) / "reflearn" / "learn.json"
        if f.stat().st_mtime < float(t0 or 0) - 2:
            return {}
        lj = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(lj, dict) or lj.get("result"):
        return {}
    prev = (g or {}).get("learned") if isinstance((g or {}).get("learned"), dict) else {}
    bl = [b for b in lj.get("blocked") or [] if isinstance(b, dict)]
    return {"failed": str(lj.get("failed") or (bl[0].get("kind") if bl else "unknown")), "blocked": bl[:8],
            "retry": bool(lj.get("retry")), "tries": int(prev.get("tries") or 0) + 1,
            "access": lj.get("access") if isinstance(lj.get("access"), dict) else {},
            "at": time.strftime("%Y-%m-%d %H:%M"), "t": round(time.time()), "v": str(lj.get("version") or "")}


def _relearn_due(g: dict, job, engine=None, title: str = "", channel: str = "documentary") -> tuple:
    """(due, why) — whether a look whose learn found nothing should learn again now. The record is genome["learned"]
    (_learn_failure), else the job's own reflearn/learn.json (a learn from before 2026-10-16 kept no reason: one more
    try). Due when the cause may be gone: a YouTube proxy or a video-model key this computer did not have then, the
    library now holding a kit of this niche (>= 0.35, also after a content failure), or — for the render gate, the time
    budget and the model calls — a later run (>= 30 min on). At most LEARN_TRIES tries; AUTOSTYLE_LEARN_RETRY=0 never.
    Not due: why is what would fix it ("" when nothing would)."""
    if _env_off("AUTOSTYLE_LEARN_RETRY"):
        return False, ""
    g = g if isinstance(g, dict) else {}
    lr = g.get("learned") if isinstance(g.get("learned"), dict) else {}
    if lr.get("ref"):
        return False, ""
    rec = lr if lr.get("failed") else {}
    if not rec and job:
        f = Path(job) / "reflearn" / "learn.json"
        try:
            lj = json.loads(f.read_text(encoding="utf-8"))
            t_lj = f.stat().st_mtime
        except (OSError, ValueError):
            lj, t_lj = None, 0.0
        if not isinstance(lj, dict) or lj.get("result"):
            return False, ""                            # never tried here (learning was off) / learned
        rec = {"failed": str(lj.get("failed") or "unknown"), "retry": lj.get("retry"), "access": lj.get("access"),
               "blocked": lj.get("blocked") or [], "tries": 0, "t": t_lj}
    if not rec:
        return False, ""
    blocked = [b for b in rec.get("blocked") or [] if isinstance(b, dict)]
    try:                                # speed 10-23 (Fr-P3): the real cause, never _fallback's follow-on budget row —
        import reflearn                 # Concorde's kit that did not validate was due again as "budget last time"
        if blocked and reflearn.real_cause_on():
            failed_, retry_ = reflearn.main_cause(blocked)
            rec = dict(rec, failed=failed_, retry=retry_ if rec.get("retry") is not None else None)
            blocked = reflearn.cause_rows(blocked) or blocked
    except Exception:                   # noqa: BLE001 - the record as it was written
        pass
    tries, unknown = int(rec.get("tries") or 0), rec.get("retry") is None
    kinds = {str(b.get("kind")) for b in blocked} | {str(rec.get("failed"))}
    if tries >= LEARN_TRIES or (unknown and tries >= 1):
        return False, f"{tries} learn(s) found nothing"
    try:
        import reflearn
        now = reflearn.access(g.get("analysis") or {}, title, engine, channel, job)
    except Exception:                                   # noqa: BLE001
        return False, ""
    then = rec.get("access") if isinstance(rec.get("access"), dict) else {}
    why = []
    if float(now.get("library") or 0) >= 0.35 > float(then.get("library") or 0):
        why.append(f"the style library now holds a kit of this niche (fit {now['library']:g})")
    if rec.get("retry") or unknown:
        if now.get("proxy") and not then.get("proxy"):
            why.append("a YouTube proxy is set (the downloads switch to it when YouTube refuses this computer)")
        if now.get("watch_key") and not then.get("watch_key"):
            why.append("a video-model key is set (it watches the reference when YouTube refuses)")
        if kinds & set(_LEARN_TIME_KINDS) and time.time() - float(rec.get("t") or 0) >= 1800:
            why.append(f"a later run ({', '.join(sorted(kinds & set(_LEARN_TIME_KINDS)))} last time)")
    if why:
        return True, "; ".join(why)
    if rec.get("retry"):
        try:
            import reflearn
            fix = reflearn.FIX.get(str(rec.get("failed")), "")
        except Exception:                               # noqa: BLE001
            fix = ""
        return False, fix or f"last time: {rec.get('failed')}"
    return False, ""


def relearn_if_due(engine, job, st: dict, channel: str = "documentary", log=None) -> bool:
    """On a re-render (restore): a ✨ look whose style learn found nothing for an ACCESS reason learns it now that the
    cause may be gone (_relearn_due) — instead of keeping the unlearned look for ever. The genome's palette and world
    stay (no reflearn.around: the look keeps its identity); only the kit is added (<job>/genkit/, laid on by genkit()
    right after, which re-plans the graphics for it) and genome["learned"] records the result or the failed try.
    Never on a farm pod / burst worker, never when the job has its own kit, never while the Quality dial puts the run
    in library mode (Fast / Balanced: the try and its cause stay for a run at High or Insane). Returns True when a kit
    was learned. Never raises."""
    log = log or (lambda *_a: None)
    try:
        auto = st.get("auto") if isinstance(st, dict) and isinstance(st.get("auto"), dict) else {}
        g = auto.get("genome") if isinstance(auto.get("genome"), dict) else None
        if not g or not job or _on_worker() or (Path(job) / GENKIT / "kit.json").is_file() or learn_pending(job):
            return False                                # (Fr-P4: this job's background learn is still running)
        import reflearn
        if not reflearn.enabled():
            return False
        title = str(auto.get("title") or g.get("title") or "")
        if not title:
            try:
                title = (Path(job) / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
            except (OSError, IndexError):
                title = ""
        due, why = _relearn_due(g, job, engine, title, channel)
        if not due:
            if why:
                log(f"look: this video's style was not learned — {why}")
            return False
        try:                            # the Quality dial: a Fast / Balanced run takes looks from the library and never
            import quality              # researches — a learn now would only record "nothing fits" and spend the retry
            dial_library = reflearn.mode() == "library" and quality.library_look(job)   # the cause kept for High
        except Exception:               # noqa: BLE001 - learn as before
            dial_library = False
        if dial_library:
            log(f"look: this video's style is learned again at High or Insane ({why}) — this run's Quality level "
                f"takes looks from your style library, so nothing is tried or recorded now")
            return False
        log(f"look: ✨ learning this video's style again — {why}")
        t0 = time.time()
        rec = reflearn.learn(engine, title, job, g, log=log, minutes=int(_job_minutes(job)), channel=channel)
        if rec:
            g["learned"] = reflearn.summary(rec)
        else:
            g["learned"] = _learn_failure(job, g, t0) or dict(g.get("learned") or {}, failed="unknown", retry=False,
                                                               tries=LEARN_TRIES)
        save(job, st)
        return bool(rec)
    except (Exception, SystemExit) as e:                # noqa: BLE001 - the look as it was is still right
        log(f"look: learning this video's style again was skipped — {type(e).__name__}: {str(e)[:120]}")
        return False


def make(engine, title: str, job, channel: str = "documentary", minutes: int = 0, log=print,
         background: bool = False) -> str:
    """Design (or reuse, for a language version), build, save and register this title's look. Returns its name, or
    "" (plain channel) on any failure. v22: the style is learned from a viral reference first (learn_style).
    `background` (speed 10-23, Fr-P4; only with AUTOSTYLE_LEARN_BG=1 and a fresh design): the designed look is
    registered at once as the PROVISIONAL look under its final name and the learn runs in a thread — the caller must
    call join_learn() before anything that draws with the look (_make_bg)."""
    try:
        lang = (getattr(engine, "STYLE_LANGUAGE", {}) or {}).get(channel) or \
               (engine.STYLE_INFO.get(channel) or {}).get("language") or "English"
        slug = _source_slug(title, job)
        kept = (load_history().get("genomes") or {}).get(slug)
        brief = creator_brief(engine)
        if brief and isinstance(kept, dict) and isinstance(kept.get("genome"), dict) and \
                ((kept["genome"].get("brief") or {}).get("sha") or "") != _brief_sha(brief):
            log("look: this title's earlier look was designed for other instructions — designing it again for the "
                "creator's brief")
            kept = None                                 # v22: a new brief is never swallowed by the reuse
        j3 = job_3d(engine, channel, job)               # this job's 3D switch (nocturne_dossier needs it on)
        if isinstance(kept, dict) and isinstance(kept.get("genome"), dict) and kept.get("channel") == channel and \
                not _world_needs_ok(kept["genome"].get("world"), dict(kept["genome"].get("analysis") or {}, job_3d=j3)):
            log(f"look: this title's earlier look ({kept['genome'].get('world')}) needs 3D scenes and this video has "
                "3D off — designing it again")
            kept = None
        if isinstance(kept, dict) and isinstance(kept.get("genome"), dict) and kept.get("channel") == channel:
            g = copy.deepcopy(kept["genome"])
            an = g.get("analysis") or {}
            an["job_3d"] = j3
            tl = title_lang(title)
            if tl != "en":
                an["language"] = tl
            log(f"look: ✨ the look of \"{kept.get('title')}\" — reused for this version of the title")
            g = learn_style(engine, title, job, g, None, channel, minutes, log)    # v22: its learned kit, if any
        else:
            log("look: designing this video's own look from the title (Let AI create the style, v2)…")
            # the job's 3D switch rides along as design(threed=) (a wrapped design() without that keyword — the v22
            # tests — reads the channel's own switch instead)
            kw = {"threed": j3} if "threed" in inspect.signature(design).parameters else {}
            d = design(engine, title, lang, minutes, channel=channel, log=log, **kw)
            if background and learn_bg_on() and _bg_can(job):
                return _make_bg(engine, title, job, channel, minutes, log, d, slug, brief)
            g = learn_style(engine, title, job, d["genome"], d, channel, minutes, log)   # v22 reflearn.py
        st = build(g, engine.STYLE_INFO, channel, job=job, title=title, log=log)
        mins = _job_minutes(job, minutes)
        st = _xedit_default(st, g, channel, mins, log, brief=brief)  # 10-16: XEDIT on for every ✨ look (long: measured)
        st = _xedit_palette(engine, st, g, title, channel, log)      # v4 edit palette (HOOKS/xedit.md)
        _fx_floor(st, g, mins, log)                     # 10-16: >= 2 transitions and >= 2 footage treatments
        if isinstance(st.get("auto"), dict):
            st["auto"]["upgraded"] = {"v": UPGRADE_V, "what": [], "at": time.strftime("%Y-%m-%d %H:%M")}
        save(job, st)
        remember(g, channel, title, slug)
        genkit(st, job, log, invalidate=True)           # v2.1: the title's own kit (genkit/), laid on after the save
        name = register(st, engine)
        _say_look(st, g, log)
        return name
    except (Exception, SystemExit) as e:                              # noqa: BLE001 - the channel's look is always right
        log(f"look: kept the plain {channel} look — the AI look failed ({type(e).__name__}: {str(e)[:120]})")
        return ""


def _say_look(st: dict, g: dict, log) -> None:
    """make()'s closing lines: the world, the assets, the learned style, the creator's brief."""
    if g.get("repairs"):
        log("look: repairs — " + "; ".join(g["repairs"])[:400])
    log(f"look: ✨ world {g['world']} · opening {g['opening']} · hero "
        f"{(st.get('auto') or {}).get('hero')} · frame {g['footage']['frame']} · grade {g['footage']['grade']} · "
        f"real {g['footage']['real_share']} · music {g['music']['vibe']} · differs from Documentary on "
        f"{(g.get('distances') or {}).get('documentary')}/12")
    log(f"look: ✨ asset palette — {_palette_text(g)}")
    lr = g.get("learned") if isinstance(g.get("learned"), dict) else {}
    if lr.get("kit"):
        log(f"look: ✨ learned style — {lr.get('style')} ({lr.get('from')}, ref {lr.get('ref')}), kit {lr.get('kit')}: "
            f"{', '.join(lr.get('types') or [])[:200]} · {lr.get('minutes')} min · ${lr.get('usd') or 0:.3f}")
    b = _brief_summary(g)
    if b and not b.get("about_look"):
        log("look: ✨ the creator's brief is about the content — it goes to the script and the director; the "
            "look follows the title")
    elif b:
        log(("look: ✨ the creator's brief — applied: " + ("; ".join(b["applied"]) or "nothing the code pins")
             + (" · not applied: " + "; ".join(b["not_applied"]) if b["not_applied"] else "")
             + (" · from the look's taste: " + "; ".join(b["taste"]) if b.get("taste") else ""))[:700])


# ── speed 10-23 (Fr-P4): the style learn in the BACKGROUND ─────────────────────────────────────────────────────────
# Concorde 10-22 (a fresh 20-min ✨ film): the learn took 21.6 min (and found nothing), and everything waited for it —
# the thumbnail, the script, the voice, the footage (28.0 min before stage 2, MEASURED). With AUTOSTYLE_LEARN_BG=1 the
# designed look is registered at once as the PROVISIONAL look (its final name, its XEDIT edit palette + brand kit chosen
# ONCE), the learn runs in a thread, and make_video starts the script, the voice and the footage catalogue on it; ONE
# join (join_learn) comes before anything that draws with the look (the director, the after-voice chain, the prewarm /
# XEDIT, AI stills, the thumbnail). At the join the final look (the learned genome rebuilt + the learned kit) replaces
# the provisional one, under the same name and with the same edit palette and brand kit — one brand kit per video.
# What was already made from the provisional look stays valid: where the final look differs on a key the script, the
# voice or the footage read (look_digests: the SCRIPT / VOICE / FOOTAGE projections, youtube.settings() and
# look.soundbites included), the final look keeps the provisional value of that key (pinned, logged, recorded in
# auto.learn_bg) — the cut length too when the footage pick may already have read it. Nothing is made twice.
_BG: dict = {}                                  # str(job) -> _LearnBG (this process's background learns)
_BG_LOCK = threading.Lock()
_BG_MISSING = object()
# the look keys each made-before-the-join part reads (paths into the style dict)
BG_PATHS = {
    "script": (("prompts",), ("script_craft",), ("doc_craft",), ("script_notes",), ("script_parts",),
               ("story_shape",), ("language",), ("label",), ("pacing", "wpm"), ("look", "offer"),
               ("look", "v6", "intros"), ("look", "v6", "story"), ("look", "v6", "all")),
    "voice": (("voice",), ("language",), ("pacing", "wpm"), ("look", "v6", "xedit", "pace"),
              ("look", "v6", "xedit", "edit_pace"), ("look", "fast"), ("look", "avatar")),
    "footage": (("look", "youtube"), ("look", "soundbites"), ("look", "footage_grade"), ("features",),
                ("pacing", "mix"), ("pacing", "scene_share_body"), ("pacing", "scene_share_hook"), ("pacing", "hook_s"),
                ("language",)),
}
BG_CUT = ("pacing", "cut_s")                    # read once, by the footage pick (youtube.fetch_clips)


def learn_bg_on() -> bool:
    """AUTOSTYLE_LEARN_BG=1 (default off: the learn runs before everything, as before)."""
    return os.environ.get("AUTOSTYLE_LEARN_BG", "").strip().lower() in ("1", "true", "on", "yes")


def _bg_can(job) -> bool:
    """A background learn only where a learn would run at all (reflearn on, a job, not a pod / burst worker, no kit
    of the job's own already — then reflearn.learn returns at once and the serial path costs nothing)."""
    try:
        import reflearn
        if not reflearn.enabled() or not job or _on_worker():
            return False
        return not (Path(job) / GENKIT / "kit.json").is_file() or \
            os.environ.get("REFLEARN_REPLACE", "").strip() in ("1", "true")
    except Exception:                                   # noqa: BLE001
        return False


class _LearnBG:
    """One background learn: the provisional look (as saved), the design it learns around, the thread's result."""

    def __init__(self, job, name: str, st0: dict, d: dict, title: str, channel: str, minutes: int, log, brief: str,
                 slug: str):
        self.job, self.name, self.st0, self.d = Path(job), name, st0, d
        self.title, self.channel, self.minutes, self.log = title, channel, minutes, log
        self.brief, self.slug = brief, slug
        self.done = threading.Event()
        self.g = None                           # the genome learn_style returned (the designed one on a failure)
        self.st1 = None                         # the final look, built in the thread (not saved, not registered)
        self.error = ""
        self.t0, self.t1 = time.time(), 0.0
        self.joined = None                      # join_learn's result, once


def learn_pending(job) -> bool:
    """A background learn of this job that has not been joined yet (make_video: defer what needs the final look)."""
    if not job:
        return False
    with _BG_LOCK:
        bg = _BG.get(str(Path(job)))
    return bool(bg) and bg.joined is None


def _make_bg(engine, title: str, job, channel: str, minutes: int, log, d: dict, slug: str, brief: str) -> str:
    """make()'s background path: the designed genome built, given XEDIT + its edit palette and brand kit (ONCE —
    xedit.palette.choose rotates the family across videos, so a second choice could be another kit) + the effects
    floor, saved, remembered and registered as the provisional look; the learn starts in a thread. Returns the name."""
    g0 = d["genome"]
    st = build(g0, engine.STYLE_INFO, channel, job=job, title=title, log=log)
    mins = _job_minutes(job, minutes)
    st = _xedit_default(st, g0, channel, mins, log, brief=brief)
    st = _xedit_palette(engine, st, g0, title, channel, log)
    _fx_floor(st, g0, mins, log)
    if isinstance(st.get("auto"), dict):
        st["auto"]["upgraded"] = {"v": UPGRADE_V, "what": [], "at": time.strftime("%Y-%m-%d %H:%M")}
        st["auto"]["learn_bg"] = {"state": "learning", "at": time.strftime("%Y-%m-%d %H:%M")}
    save(job, st)
    remember(g0, channel, title, slug)
    genkit(st, job, log, invalidate=True)
    name = register(st, engine)
    # the thread learns around its own copy of the design: the registered look's auto.genome IS d["genome"] (build
    # keeps it), and learn_style writes its failure record into the genome it was given
    bg = _LearnBG(job, name, copy.deepcopy(st), copy.deepcopy(d), title, channel, minutes, log, brief, slug)
    with _BG_LOCK:
        _BG[str(Path(job))] = bg
    threading.Thread(target=_bg_run, args=(engine, bg), name=f"look-learn {Path(job).name}"[:60], daemon=True).start()
    _say_look(st, g0, log)
    log(f"look: ✨ {st.get('label') or name} is this video's provisional look — its style is learned in the background "
        "(AUTOSTYLE_LEARN_BG=1): the script, the voice and the footage start now, nothing draws before the learn ends")
    return name


def _bg_run(engine, bg: _LearnBG) -> None:
    """The learn thread: learn_style around the design, then — when a style was learned — the final look built
    (not saved, not registered: join_learn does that on the caller's thread). Never raises."""
    try:
        # the serial learn ran before the video's Claude budget started counting (make_video._budget_start): in the
        # background its calls stay out of it, or the footage top-up / re-draft / wide pick would be left out
        with _outside_budget(engine), _claude_kind(engine, "autostyle"):
            g = learn_style(engine, bg.title, bg.job, bg.d["genome"], bg.d, bg.channel, bg.minutes, bg.log)
        bg.g = g
        if isinstance(g, dict) and ((g.get("learned") or {}).get("ref") or g is not bg.d["genome"]):
            bg.st1 = _bg_build(engine, bg, g)
    except BaseException as e:                          # noqa: BLE001 - the provisional look is always right
        bg.error = f"{type(e).__name__}: {str(e)[:160]}"
        bg.st1 = None
    finally:
        bg.t1 = time.time()
        bg.done.set()
        try:
            import speedlog
            speedlog.record("stage1.look_learn_bg", bg.t1 - bg.t0, job_dir=bg.job, t0=bg.t0,
                            learned=bool(bg.st1), error=bg.error or None)
        except Exception:                               # noqa: BLE001 - a timing line never costs the look
            pass


def _outside_budget(engine):
    """make_video.outside_budget(): the Claude calls of this thread do not count against the video's Claude budget
    (a no-op context on an engine without it)."""
    fn = getattr(engine, "outside_budget", None)
    if callable(fn):
        try:
            return fn()
        except Exception:                                # noqa: BLE001 - counted then, as any call
            pass
    import contextlib
    return contextlib.nullcontext()


def _bg_build(engine, bg: _LearnBG, g: dict) -> dict:
    """The final look from the learned genome: build, then the PROVISIONAL look's XEDIT decision — its switch, edit
    palette and brand kit laid on again, never chosen anew (_xedit_palette_again; _xedit_default only writes the
    switch), the effects floor; the provisional name kept."""
    st = build(g, engine.STYLE_INFO, bg.channel, job=bg.job, title=bg.title, log=bg.log)
    mins = _job_minutes(bg.job, bg.minutes)
    st = _xedit_palette_again(st, bg.st0, bg.log)
    _fx_floor(st, g, mins, bg.log)
    if isinstance(st.get("auto"), dict):
        st["auto"]["upgraded"] = {"v": UPGRADE_V, "what": [], "at": time.strftime("%Y-%m-%d %H:%M")}
    st["name"] = bg.name                                # style.txt, STYLE_NOW and every table hold this name
    return st


def _xedit_palette_again(st: dict, st0: dict, log=print) -> dict:
    """The final look of a background learn makes the provisional look's XEDIT decision again, never a new one: its
    look.v6.xedit as it was chosen (the switch, the edit palette, the voice pace — or no XEDIT at all), its brand kit
    pushed into every module's look keys and the faster edit genome — what xedit.palette.autostyle_hook did, WITHOUT
    the choice (choose() rotates the family across videos: a second call could pick another brand kit). One edit
    library and one brand kit per video, whatever the learned genome's own XEDIT default would have been."""
    look = st.get("look") if isinstance(st.get("look"), dict) else {}
    st["look"] = look
    v60 = ((st0.get("look") or {}).get("v6") if isinstance(st0, dict) else None) or {}
    x0 = v60.get("xedit") if isinstance(v60, dict) else None
    v6 = look.get("v6")
    v6 = {"all": True} if v6 is True else dict(v6) if isinstance(v6, dict) else {}
    ed0 = copy.deepcopy(v6["edit"]) if "edit" in v6 else _XE_NONE
    if x0 is None:
        if "xedit" in v6:
            v6.pop("xedit")
            look["v6"] = v6
        return st
    v6["xedit"] = copy.deepcopy(x0)
    look["v6"] = v6
    pal = x0.get("palette") if isinstance(x0, dict) else None
    if not isinstance(x0, dict) or x0.get("off") is True or not isinstance(pal, dict):
        return st
    from xedit import palette as _xp
    from xedit import brand as _xb
    try:
        _xb.apply(look, _xb.build(pal["family"], pal))
        v6["xedit"].setdefault("pace", {"wpm": 165})
        ed = v6.get("edit")
        v6["edit"] = dict(_xp.EDIT_PACE, **ed) if isinstance(ed, dict) else dict(_xp.EDIT_PACE)
    finally:
        _xedit_long_guard(st, ed0, log)
    log(f"look: ✨ the learned look keeps this video's edit palette and brand kit — {pal.get('family')} (chosen once)")
    return st


def _path_get(d, path: tuple):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return _BG_MISSING
        d = d[k]
    return d


def _path_put(d: dict, path: tuple, value) -> None:
    for k in path[:-1]:
        if not isinstance(d.get(k), dict):
            if value is _BG_MISSING:
                return
            d[k] = {}
        d = d[k]
    if value is _BG_MISSING:
        d.pop(path[-1], None)
    else:
        d[path[-1]] = copy.deepcopy(value)


def _prompts_core(st: dict):
    """st["prompts"] without the chapter-mood block build() appends (_chapter_block): moods that differ are bound
    to the look's acts after the outline (bind), so they never make a script wrong."""
    pr = st.get("prompts") if isinstance(st, dict) else None
    if not isinstance(pr, dict):
        return pr if pr is not None else _BG_MISSING
    pr = dict(pr)
    try:
        g = (st.get("auto") or {}).get("genome") or {}
        an = g.get("analysis") or {}
        lang = an.get("language") if an.get("language") in ("cs", "pl", "de") else lang_code(st.get("language"))
        if (g.get("chapters") or {}).get("on"):
            o_b, s_b = _chapter_block(g, lang)
            for k, blk in (("outline", o_b), ("script", s_b)):
                if blk and isinstance(pr.get(k), str):
                    pr[k] = pr[k].replace(blk, "")
    except Exception:                                   # noqa: BLE001 - compared whole then (stricter)
        pass
    return pr


def _yt_settings(st: dict, name: str):
    """youtube.settings() as the footage reads it from this look (a stand-in engine with only this style)."""
    try:
        import types
        import youtube
        shim = types.SimpleNamespace(STYLE_INFO={name: st})
        return youtube.settings(shim, name)
    except Exception as e:                              # noqa: BLE001 - the look keys alone then
        return f"unavailable: {type(e).__name__}"


def _projection(st: dict, part: str) -> dict:
    out = {}
    for path in BG_PATHS[part]:
        v = _prompts_core(st) if path == ("prompts",) else _path_get(st, path)
        out[".".join(path)] = None if v is _BG_MISSING else v
    if part == "footage":
        out["youtube.settings()"] = _yt_settings(st, str(st.get("name") or "look"))
    return out


def _sha(v) -> str:
    return hashlib.sha1(json.dumps(v, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


def look_digests(st: dict) -> dict:
    """{"script", "voice", "footage", "cut_s"}: what each part made before the join read from this look, hashed."""
    out = {part: _sha(_projection(st, part)) for part in BG_PATHS}
    cut = _path_get(st, BG_CUT)
    out["cut_s"] = _sha(None if cut is _BG_MISSING else cut)
    return out


def _bg_pins(cur: dict, st1: dict, part: str) -> list:
    """The keys of `part` on which the final look differs from the provisional one as it was used: each gets the
    provisional value (in place in st1). Returns their paths."""
    done = []
    p0, p1 = _projection(cur, part), _projection(st1, part)
    for path in BG_PATHS[part]:
        k = ".".join(path)
        if p0.get(k) == p1.get(k):
            continue
        _path_put(st1, path, _path_get(cur, path))
        done.append(k)
    return done


def _bg_keep_put(st1: dict, prov: dict, path: tuple) -> None:
    """A pinned look key the learned kit's look_overrides.json also sets (genkit laid it over the final look): the
    look as designed — genkit's "was", what auto_style.json saves and strip_genkit gives back — holds the provisional
    value too, and auto.learn_bg.keep lays it over the overrides again on every later genkit (a Continue, a burst or
    pod stage-4 restore)."""
    look = st1.get("look") if isinstance(st1.get("look"), dict) else {}
    gk = look.get("genkit") if isinstance(look.get("genkit"), dict) else {}
    if len(path) < 2 or path[0] != "look" or path[1] not in set(gk.get("overrides") or []):
        return
    v0 = _path_get(prov, path)
    was = gk.setdefault("was", {})
    tmp = {} if was.get(path[1], _GK_NONE) == _GK_NONE else {path[1]: copy.deepcopy(was[path[1]])}
    _path_put(tmp, path[1:], v0)
    was[path[1]] = tmp[path[1]] if path[1] in tmp else _GK_NONE
    auto = st1.setdefault("auto", {}) if isinstance(st1.get("auto", {}), dict) else {}
    keep = auto.setdefault("learn_bg", {}).setdefault("keep", {})
    keep[".".join(path)] = {"gone": True} if v0 is _BG_MISSING else {"v": copy.deepcopy(v0)}


def _bg_keep_apply(st: dict, ov: dict) -> None:
    """genkit's half of _bg_keep_put: every pin of a background learn whose look key the kit's overrides set is laid
    over them again. Nothing on a look without auto.learn_bg.keep (every serial look)."""
    lb = (st.get("auto") or {}).get("learn_bg") if isinstance(st.get("auto"), dict) else None
    keep = lb.get("keep") if isinstance(lb, dict) else None
    if not isinstance(keep, dict) or not ov:
        return
    for path_s, row in keep.items():
        path = tuple(str(path_s).split("."))
        if len(path) >= 2 and path[0] == "look" and path[1] in ov and isinstance(row, dict):
            _path_put(st, path, _BG_MISSING if row.get("gone") else row.get("v"))


def _bg_picked(picked):
    try:
        return picked() if callable(picked) else picked
    except Exception:                                   # noqa: BLE001 - unknown: the cut stays
        return None


def join_learn(engine, job, log=None, picked=None) -> dict:
    """The ONE join of a background learn (make_video, before the first step that draws with the look): waits for the
    learn, then on the caller's thread lays the learned kit on the final look (genkit), pins what the script, the voice
    and the footage already read (look_digests, on the look with the kit's overrides on — a pinned key the overrides
    also set holds over them on every later genkit, _bg_keep_put), decides the cut length (`picked` — a callable or
    bool: may the footage pick have read it already? None = unknown, pinned) right before it registers the final look
    under the same name (one assignment into STYLE_INFO, never an empty table: register(swap=True)) and asks again
    right after (a pick that began in between gets the provisional cut too), then saves the look as designed (without
    the overlay, as bind() does) and remembers it. A learn that found nothing keeps the provisional look (its failure
    recorded in auto_style.json). Idempotent; {} when this job has no background learn. {"changed", "pinned",
    "digests", "waited_s", "learn_min", "error", "channel", "name"} (channel / name: what make_video's deferred
    stylereuse.remember keeps). Never raises."""
    log = log or (lambda *_a: None)
    if not job:
        return {}
    with _BG_LOCK:
        bg = _BG.get(str(Path(job)))
    if not bg:
        return {}
    if bg.joined is not None:
        return bg.joined
    t_w = time.time()
    if not bg.done.is_set():
        log(f"look: waiting for the ✨ style learn ({(t_w - bg.t0) / 60:.1f} min in) — nothing draws before it ends")
    while not bg.done.wait(60):
        log(f"look: still learning the style ({(time.time() - bg.t0) / 60:.1f} min in)")
    res = {"changed": False, "pinned": [], "waited_s": round(time.time() - t_w, 1),
           "learn_min": round((bg.t1 - bg.t0) / 60.0, 2), "error": bg.error, "channel": bg.channel, "name": bg.name}
    try:
        cur = (getattr(engine, "STYLE_INFO", {}) or {}).get(bg.name) or bg.st0
        st1 = bg.st1
        if st1 is None:
            lr = (bg.g or {}).get("learned") if isinstance(bg.g, dict) else None
            for s_ in (bg.st0, cur):
                if isinstance(lr, dict) and isinstance((s_.get("auto") or {}).get("genome"), dict):
                    s_["auto"]["genome"]["learned"] = copy.deepcopy(lr)
                if isinstance(s_.get("auto"), dict):
                    s_["auto"]["learn_bg"] = {"state": "kept", "why": bg.error or "no style learned",
                                              "learn_min": res["learn_min"], "at": time.strftime("%Y-%m-%d %H:%M")}
            save(bg.job, without_genkit(bg.st0))
            if isinstance(bg.g, dict):
                remember(bg.g, bg.channel, bg.title, bg.slug)
            log("look: ✨ the background learn found no style"
                + (f" ({bg.error})" if bg.error else "") + " — the provisional look is this video's look")
        else:
            genkit(st1, bg.job, log, invalidate=True)
            # against the provisional look as it was registered (its own genkit included): what this run laid over
            # it since (the run's language, the creator's @tagged XEDIT families) make_video lays over the final look
            # the same way after the join
            prov = bg.st0
            if isinstance(st1.get("auto"), dict):
                st1["auto"]["learn_bg"] = {"state": "learned"}
            dg0, dg1 = look_digests(prov), look_digests(st1)
            for part in BG_PATHS:
                if dg0[part] != dg1[part]:
                    for k in _bg_pins(prov, st1, part):
                        res["pinned"].append(f"{part}:{k}")
                        _bg_keep_put(st1, prov, tuple(k.split(".")))
            cut_pin = dg0["cut_s"] != dg1["cut_s"] and _bg_picked(picked) is not False
            if cut_pin:                                 # the pick may have read the provisional cut: it stays
                _path_put(st1, BG_CUT, _path_get(prov, BG_CUT))
                res["pinned"].append("footage:pacing.cut_s")
            register(st1, engine, swap=True)
            res["changed"] = True                       # the final look is this run's look from here on
            if dg0["cut_s"] != dg1["cut_s"] and not cut_pin and _bg_picked(picked) is not False:
                # the pick began between the question and the swap: it read the provisional cut (in place: st1 is
                # the registered look)
                _path_put(st1, BG_CUT, _path_get(prov, BG_CUT))
                res["pinned"].append("footage:pacing.cut_s")
            res["digests"] = {"provisional": dg0, "final": dg1}
            if isinstance(st1.get("auto"), dict):
                st1["auto"]["learn_bg"] = dict(st1["auto"].get("learn_bg") or {}, state="learned",
                                               pinned=res["pinned"], learn_min=res["learn_min"],
                                               waited_s=res["waited_s"], digests=res["digests"],
                                               at=time.strftime("%Y-%m-%d %H:%M"))
            save(bg.job, without_genkit(st1))           # the look as designed (genkit lays the kit on at a restore)
            remember(bg.g, bg.channel, bg.title, bg.slug)
            _say_look(st1, bg.g, log)
            log(f"look: ✨ the learned style is on — {st1.get('label') or bg.name} (learn {res['learn_min']} min, "
                f"waited {res['waited_s']:.0f} s)"
                + (f"; kept from the provisional look (already used): {', '.join(res['pinned'])[:400]}"
                   if res["pinned"] else "; nothing made before the join reads a key it changed"))
    except Exception as e:                              # noqa: BLE001 - the provisional look is always right
        res["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        log(f"look: the learned look is on, but it was not saved — {res['error']}" if res["changed"] else
            f"look: the learned look was not applied — {res['error']}; the provisional look stays")
    bg.joined = res
    try:
        import speedlog
        speedlog.record("stage2.look_join", res["waited_s"], job_dir=bg.job, t0=t_w, changed=res["changed"],
                        pinned=len(res["pinned"]))
    except Exception:                                   # noqa: BLE001
        pass
    return res


# ── XEDIT on by default for every ✨ look (Robin 2026-10-16 on the plain Hamhung film: "the edit must be mega good") ──
XEDIT_SHARE, XEDIT_SHARE_LONG = 0.45, 0.20     # compositions on this share of a film's plain seconds (short / long; R11 10-16: 0.30/0.15 -> 0.45/0.20, Robin "nevyužíváš toho na 100 %")
_XE_NONE = object()                            # "the look had no look.v6.edit" (the long-film guard puts it back)
# the creator's brief rules the edit library out ("no effects", "only real footage", "bez efektů", "ohne Effekte")
_NO_XEDIT = re.compile(r"\b(?:no|without|skip|bez|ohne)\s+(?:the\s+|any\s+)?(?:x-?edit|xcomp|compositions?|"
                       r"(?:motion[ -]?)?graphics|(?:edit(?:ing)?\s+)?effects?|edit(?:ing)?\s+presets?|kompozic\w*|"
                       r"efekt\w*|effekt\w*|grafik\w*)\b|\b(?:only|just|pure)\s+(?:the\s+)?(?:real\s+)?footage\b|"
                       r"\bplain\s+(?:edit|editing|cut)\b", re.I)


def _env_off(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("0", "false", "off", "no")


def _on_worker() -> bool:
    """A farm pod or a cloud burst worker: it renders a look designed on the creator's computer and never changes it."""
    return os.environ.get("FRONTIER_BURST_WORKER", "").strip() == "1" or \
        any(os.environ.get(k) for k in ("FARM_JOB_KEY", "RUNPOD_POD_ID", "FARM_POD_ID"))


def _xedit_long_min() -> float:
    try:
        return float(os.environ.get("AUTOSTYLE_XEDIT_LONG_MIN") or 12.0)
    except ValueError:
        return 12.0


def _job_minutes(job, minutes=0) -> float:
    """The length this video was asked for, in minutes: the caller's, else the job's run_spec.json (the app's ask) or
    script_length.json (the script step's record); 0 = unknown."""
    try:
        m = float(minutes or 0)
    except (TypeError, ValueError):
        m = 0.0
    if m > 0 or not job:
        return m
    for name, key in (("run_spec.json", "minutes"), ("script_length.json", "minutes"), ("script_length.json", "est_min")):
        try:
            v = float((json.loads((Path(job) / name).read_text(encoding="utf-8")) or {}).get(key) or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            v = 0.0
        if v > 0:
            return v
    return 0.0


def _drop_identity(look: dict) -> None:
    """A channel's IDENTITY switch ("by": "identity", styles/*.json since 10-21: its home family + mix + its own brand
    kit) is the channel's, not a ✨ look's: the look decides its edit itself (its own palette and brand kit, or none)."""
    v6 = look.get("v6") if isinstance(look, dict) else None
    if isinstance(v6, dict) and isinstance(v6.get("xedit"), dict) and v6["xedit"].get("by") == "identity":
        v6.pop("xedit", None)
        if isinstance(look.get("brand"), dict) and look["brand"].get("by") == "style":
            look.pop("brand", None)


def _xedit_default(st: dict, g: dict, channel: str = "documentary", minutes: float = 0.0, log=None,
                   brief: str = "") -> dict:
    """Robin 2026-10-16: every ✨ AI Style look carries the XEDIT edit library (compositions, their SFX, one brand kit —
    look.v6.xedit, HOOKS/xedit.md); plain channels (Documentary itself) never get it from here. Not when
    AUTOSTYLE_XEDIT=0, the creator's brief rules it out ("no effects", "only real footage") or the video draws 3D.
    A film longer than AUTOSTYLE_XEDIT_LONG_MIN (12) minutes, or of unknown length, stays measured (the long-film
    guard, in the keys the palette and make_video read): compositions on ~15 % of the plain seconds and at most two a
    minute, pace false (no voice speed-up: the asked length stays) and edit_pace false (_xedit_palette keeps the look's
    own cut rhythm instead of the 26-cuts-a-minute genome). A channel whose look carries the switch already keeps its
    settings; the long-film guard still applies unless the switch says "long_guard": false. A channel's IDENTITY
    switch ("by": "identity", styles/*.json since 10-21: its home family + mix + its own brand kit) is not kept: a ✨
    look decides its edit itself (its own palette and brand kit, or none). In place; returns st."""
    log = log or (lambda *_a: None)
    look = st.get("look") if isinstance(st, dict) and isinstance(st.get("look"), dict) else None
    if look is None:
        return st
    _drop_identity(look)
    if _env_off("AUTOSTYLE_XEDIT"):
        log("look: ✨ the XEDIT edit library stays off for this look (AUTOSTYLE_XEDIT=0)")
        return st
    if channel in THREED_CHANNELS or ((g or {}).get("analysis") or {}).get("job_3d") is True:
        log("look: ✨ no XEDIT compositions — this video draws 3D scenes (its cold open and its shots are the 3D ones)")
        return st
    m = _NO_XEDIT.search(str(brief or ""))
    if m:
        log(f"look: ✨ no XEDIT compositions — the creator's brief says \"{m.group(0)}\"")
        return st
    v6 = look.get("v6")
    v6 = {"all": True} if v6 is True else (v6 if isinstance(v6, dict) else {})
    cur = v6.get("xedit")
    if isinstance(cur, dict) and cur.get("off") is True:
        return st                                       # a channel that switched it off on purpose
    mins = float(minutes or 0)
    long_ = not mins or mins > _xedit_long_min()
    if cur:
        if not long_ or (isinstance(cur, dict) and cur.get("long_guard") is False):
            return st                                   # the channel's own switch, as it is
        x = dict(cur) if isinstance(cur, dict) else {}
        what = "the channel's XEDIT switch"
    else:
        x = {"family": "auto", "intro": "pages", "share": XEDIT_SHARE, "by": "autostyle"}
        what = "XEDIT edit library on (the ✨ AI Style default)"
    if long_:
        x.update(share=min(float(x.get("share") or XEDIT_SHARE_LONG), XEDIT_SHARE_LONG), pace=False,
                 edit_pace=False, long=True)
        if mins and not x.get("max"):
            x["max"] = int(round(2 * mins))
    x["minutes"] = round(mins, 1)
    v6["xedit"] = x
    look["v6"] = v6
    if long_:
        log(f"look: ✨ {what} — {'a ' + format(mins, '.0f') + '-min film' if mins else 'length unknown'}, kept "
            f"measured: compositions on ~{x['share'] * 100:.0f} % of the plain seconds"
            + (f" (at most {x['max']})" if x.get("max") else "")
            + ", the voice at its own pace (the asked length stays), the look's own cut rhythm")
    else:
        log(f"look: ✨ {what} — compositions on ~{x['share'] * 100:.0f} % of the plain seconds, PAGES cold open, the "
            f"XEDIT voice pace and cut rhythm (a {mins:.0f}-min film)")
    return st


def _xedit_long_guard(st: dict, ed0, log=None) -> None:
    """After xedit.palette.autostyle_hook, for a switch that says edit_pace false (a long film, _xedit_default): the
    faster edit genome the hook lays on (look.v6.edit: 26 cuts a minute, no long holds) goes back to what the look had,
    and the voice pace stays off."""
    look = st.get("look") if isinstance(st, dict) else None
    v6 = look.get("v6") if isinstance(look, dict) else None
    x = v6.get("xedit") if isinstance(v6, dict) else None
    if not isinstance(x, dict) or x.get("edit_pace") is not False:
        return
    if ed0 is _XE_NONE:
        v6.pop("edit", None)
    else:
        v6["edit"] = ed0
    x["pace"] = False
    if log:
        log("look: ✨ long film — XEDIT keeps the look's own cut rhythm (not 26 cuts a minute) and the voice at its own "
            "pace (no speed-up: the asked length stays)")


def _xedit_palette(engine, st: dict, g: dict, title: str, channel: str, log=print) -> dict:
    """autostyle v4 (XEDIT, HOOKS/xedit.md): for a look that carries look.v6.xedit, this title's EDIT PALETTE (an XCOMP
    family, 6-12 skills, grades, fonts, camera), ONE BRAND KIT pushed into every module's look keys, the voice pace and
    a faster edit genome (xedit/palette.autostyle_hook). Every other look comes back untouched. A long film's switch
    (edit_pace false, _xedit_default) keeps the look's own edit genome and voice pace (_xedit_long_guard)."""
    try:
        look = st.get("look") if isinstance(st.get("look"), dict) else {}
        v6 = look.get("v6")
        x = v6.get("xedit") if isinstance(v6, dict) else None
        if not x or (isinstance(x, dict) and x.get("off") is True):
            return st
        from xedit import palette as _xp
        ed0 = copy.deepcopy(v6["edit"]) if "edit" in v6 else _XE_NONE
        try:
            return _xp.autostyle_hook(engine, st, g, title, channel, creator_brief(engine), log)
        finally:
            _xedit_long_guard(st, ed0, log)
    except Exception as e:                                       # noqa: BLE001 - the look without compositions then
        log(f"look: edit palette (XEDIT) skipped — {type(e).__name__}: {str(e)[:120]}")
    return st


def eligible(info: dict, channel: str = "documentary") -> dict:
    """v1 compatibility: {name: style} of the builtin looks (v2 always builds on the channel itself)."""
    return {channel: info[channel]} if isinstance((info or {}).get(channel), dict) else {}


def _engine():
    """make_video with every style applied (for the command line)."""
    import make_video as mv
    import motion
    import styles as _st
    _st.load_all()
    _st.apply_to_engine(mv, motion)
    return mv


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# command line (a dry run: nothing is saved in any job; the anti-repeat memory is a TEST history file)
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _flat(d, pre="") -> dict:
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flat(v, f"{pre}{k}."))
    else:
        out[pre[:-1]] = d
    return out


def style_diff(base: dict, st: dict) -> list:
    a = _flat({k: v for k, v in base.items() if k not in ("auto",)})
    b = _flat({k: v for k, v in st.items() if k not in ("auto",)})
    rows = []
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            rows.append(f"{k}: {_clip(json.dumps(a.get(k), ensure_ascii=False), 50)} -> "
                        f"{_clip(json.dumps(b.get(k), ensure_ascii=False), 90)}")
    return rows


def sheet(out, genomes: list = None) -> Path:
    """A review contact sheet (PIL, no Chromium): one row per world (or per genome when given): palette swatches
    with the alternatives, then the design system's main ids. Dev / review only (PIL is not a runtime need)."""
    from PIL import Image, ImageDraw, ImageFont
    W = _worlds_mod()
    rows = []
    if genomes:
        for g in genomes:
            pal = g.get("palette") or {}
            rows.append((f"{_clip(g.get('title') or g.get('name'), 58)}", [pal.get("bg"), pal.get("ink"), pal.get("accent"),
                         pal.get("accent2"), pal.get("glow")], [], [
                f"world {g['world']} · opening {g['opening']} · hero {g['identity'].get('hero')}",
                f"frame {g['footage']['frame']} · grade {g['footage']['grade']} · push {g['footage']['push']} · "
                f"glow {g['glow']['family']} · real {g['footage']['real_share']}",
                f"text {g['text']['hero']} / {g['text']['label']} @ {g['text']['placement']} · captions "
                f"{g['identity'].get('captions')} · map {g['maps']['look']}",
                f"music {g['music']['vibe']}: {', '.join(a['mood'] for a in g['music']['acts'])} · differs from "
                f"Documentary on {g.get('distances', {}).get('documentary')}/12",
                f"transitions {fx_key(g.get('transitions'), 'at')} · treatments "
                f"{fx_key(g['footage'].get('treatments'), 'rule')} · graphics {(g.get('graphics') or {}).get('engine')}"]))
    else:
        for wid, w in W.WORLDS.items():
            p = w["params"]
            pal = p["palette"]
            first = lambda v: v[0] if isinstance(v, list) and v else v          # noqa: E731
            rows.append((f"{wid}{'  (stylised)' if w.get('tier') == 'stylised' else ''}"
                         f"{'' if w.get('status') == 'approved' else '  [draft]'}",
                         [pal.get("bg"), pal.get("ink"), pal.get("paper"), pal.get("accent"), pal.get("accent2")],
                         pal.get("alts") or [], [
                _clip(w["desc"], 120),
                f"ground {p['ground']} · motion {first(p['motion'])} · frame {first(p['frame'])} · grade "
                f"{first(p['grade'])} · glow {first(p['glow']['family'])} · finish {', '.join(p['finish'])}",
                f"text {first(p['text']['hero'])} / {first(p['text']['label'])} @ {first(p['text']['placement'])} · "
                f"captions {first(p['captions']['mode'])}:{first(p['captions']['pos'])} · map {first(p['maps']['look'])}",
                f"opening {first(p['opening'])} · hero {first(p['signature']['hero'])} · music "
                f"{first(p['music']['vibe'])} · real {p['real_share']} · body share {p['scene_share_body']}",
                f"frames {'/'.join(p['frame'])} · transitions {fx_key(p['transitions'], 'at')} (alt "
                f"{fx_key(p.get('transitions_alt'), 'at')}) · treatments {fx_key(p['treatments'], 'rule')} (alt "
                f"{fx_key(p.get('treatments_alt'), 'rule')})"]))
    fdir = FONT_DIR
    def font(name, size):
        try:
            return ImageFont.truetype(str(fdir / name), size)
        except OSError:
            return ImageFont.load_default()
    f1, f2 = font("Roboto-Condensed.ttf", 30), font("Roboto-Condensed.ttf", 21)
    rh, w_ = 204, 2300
    im = Image.new("RGB", (w_, rh * len(rows) + 20), "#141414")
    d = ImageDraw.Draw(im)
    for i, (name, sw, alts, lines) in enumerate(rows):
        y = 10 + i * rh
        d.rectangle([10, y, w_ - 10, y + rh - 8], fill="#1E1E1E")
        x = 20
        for c in sw:
            if _hexok(c):
                d.rectangle([x, y + 12, x + 54, y + 66], fill=_hexok(c), outline="#555555")
                x += 60
        for c in alts:
            if _hexok(c):
                d.ellipse([x + 6, y + 22, x + 40, y + 56], fill=_hexok(c), outline="#555555")
                x += 42
        d.text((20, y + 74), name, font=f1, fill="#F2EEE6")
        for j, ln in enumerate(lines):
            d.text((560, y + 10 + j * 36), ln, font=f2, fill="#C9C4BA")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=88)
    return out


def _cli(argv: list) -> int:
    if argv[:1] == ["--sheet"]:
        out = Path(argv[1]).expanduser() if len(argv) > 1 else Path.cwd() / "sheet_worlds.jpg"
        gs = []
        for f in argv[2:]:
            try:
                gs.append(json.loads(Path(f).expanduser().read_text(encoding="utf-8"))["genome"])
            except (OSError, ValueError, KeyError):
                pass
        print(sheet(out, gs or None))
        return 0
    offline = "--offline" in argv
    no_probes = "--no-probes" in argv
    minutes, out_dir, hist, channel = 12, None, None, "documentary"
    threed = True if "--3d" in argv else False if "--no-3d" in argv else None    # the job's 3D switch (else the channel's)
    titles, i, briefs, cur_brief = [], 0, {}, os.environ.get("AUTOSTYLE_BRIEF", "")
    while i < len(argv):
        a = argv[i]
        if a in ("--minutes", "--out", "--history", "--brief", "--channel") and i + 1 < len(argv):
            if a == "--minutes":
                minutes = int(argv[i + 1])
            elif a == "--out":
                out_dir = Path(argv[i + 1]).expanduser()
            elif a == "--brief":                        # v22: the creator's extra instructions for the titles after it
                cur_brief = argv[i + 1]
            elif a == "--channel":                      # 3d = the reduced 3D genome (nocturne_dossier with --3d)
                channel = argv[i + 1]
            else:
                hist = Path(argv[i + 1]).expanduser()
            i += 2
            continue
        if not a.startswith("--"):
            titles.append(a)
            briefs[len(titles) - 1] = cur_brief
        i += 1
    if not titles:
        print(__doc__)
        return 2
    out_dir = out_dir or Path.cwd() / f"autostyle_run_{time.strftime('%H%M%S')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.environ["AUTOSTYLE_HISTORY"] = str(hist or out_dir / "test_history.json")
    if no_probes:
        os.environ["AUTOSTYLE_PROBES"] = "0"
    mv = _engine()
    W = _worlds_mod()
    base = mv.STYLE_INFO.get(channel) or {}
    if not base:
        print(f"no channel {channel!r}")
        return 2
    done = []
    for ti, t in enumerate(titles):
        print("=" * 110)
        print(f"TITLE: {t}")
        bt = briefs.get(ti, "")
        if bt:
            print(f"BRIEF: {bt}")
        res = design(mv, t, base.get("language") or "English", minutes, channel=channel, offline=offline, brief=bt,
                     threed=threed)
        g = res["genome"]
        print(f"CHANNEL: {channel} · JOB 3D: {g['analysis'].get('job_3d')}")
        b = _brief_summary(g)
        if b:
            print(f"BRIEF ABOUT THE LOOK: {b.get('about_look')} (read by {b.get('read_by') or '?'})")
            print("BRIEF APPLIED:", json.dumps(b["applied"], ensure_ascii=False))
            print("BRIEF NOT APPLIED:", json.dumps(b["not_applied"], ensure_ascii=False))
            print("BRIEF TASTE (gated):", json.dumps(b.get("taste") or [], ensure_ascii=False))
            print("BRIEF (model):", json.dumps(b["model_applied"] + [dict(r, ignored=True) for r in b["ignored"]],
                                               ensure_ascii=False)[:1500])
        print("ASSET PALETTE:", _palette_text(g))
        for o in g.get("assets") or []:
            print(f"   {o['id']}{'=' + o['variant'] if o.get('variant') else ''} @ {o['when']} ({o['by']}): {o['why']}")
        if g.get("asset_notes"):
            print("ASSET NOTES:", g["asset_notes"])
        print("ANALYSIS:", json.dumps(g["analysis"], ensure_ascii=False))
        for j, c in enumerate(res["concepts"]):
            print(f"CONCEPT {j + 1}{' (chosen)' if j == res['chosen'] else ''}: {c['name']} — world {c['world']}, "
                  f"opening {c['opening'] or '-'}, hero {c['hero'] or '-'}, deficit {c.get('deficit')}, fit "
                  f"{c.get('fit')} — {c['metaphor']}")
        print("IDENTITY:", json.dumps(g["identity"], ensure_ascii=False))
        print("DISTANCES:", json.dumps(g["distances"], ensure_ascii=False), "deficit", g["deficit"])
        print("REPAIRS:", g.get("repairs"))
        print(f"FOOTAGE: frame {g['footage']['frame']} · grade {g['footage']['grade']} · push {g['footage']['push']}"
              f" · transitions {fx_key(g.get('transitions'), 'at')} · treatments "
              f"{fx_key(g['footage'].get('treatments'), 'rule')} · real {g['footage']['real_share']} · graphics "
              f"{(g.get('graphics') or {}).get('engine')}")
        print("GATE:", g.get("gate"))
        st = build(g, mv.STYLE_INFO, channel, title=t, log=print)
        if callable(getattr(mv, "set_extra", None)):    # the brief the edit palette reads (as run_custom sets it)
            mv.set_extra(bt)
        st = _xedit_default(st, g, channel, minutes, print, brief=bt)   # as make(): XEDIT + the effects floor
        st = _xedit_palette(mv, st, g, t, channel, print)
        _fx_floor(st, g, minutes, print)
        v6 = (st.get("look") or {}).get("v6")
        v6 = v6 if isinstance(v6, dict) else {}
        xs = v6.get("xedit")
        print("XEDIT:", json.dumps({k: v for k, v in xs.items() if k != "palette"}, ensure_ascii=False)
              if isinstance(xs, dict) else "off", "· edit genome:", json.dumps(v6.get("edit")))
        print(f"EFFECTS: transitions {fx_key(g.get('transitions'), 'at')} · treatments "
              f"{fx_key(g['footage'].get('treatments'), 'rule')}")
        lk = st.get("look") or {}
        if isinstance(lk.get("threed"), dict) or _archival_3d(g):
            print(f"3D: look.threed {json.dumps(lk.get('threed'), ensure_ascii=False)} · fx grade "
                  f"{(lk.get('fx') or {}).get('grade')} · youtube sources {(lk.get('youtube') or {}).get('sources')} · "
                  f"features on {(st.get('features') or {}).get('on')} (auto_own "
                  f"{(st.get('features') or {}).get('auto_own')})")
        diff = style_diff(base, st)
        print(f"STYLE DIFF vs {channel} ({len(diff)} keys):")
        for r in diff[:80]:
            print("  ", r)
        slug = title_slug(t)
        (out_dir / f"{slug[:60]}.json").write_text(json.dumps({"title": t, "genome": g, "concepts": res["concepts"],
                                                               "raw_c": res.get("raw_c"), "style": st},
                                                              ensure_ascii=False, indent=1), encoding="utf-8")
        remember(g, channel, t, slug)
        done.append((t, g["identity"]))
    if len(done) > 1:
        print("=" * 110)
        print("IDENTITY DISTANCE MATRIX (axes that differ, of 12):")
        short = [re.sub(r"[^A-Za-z0-9]+", " ", t)[:22] for t, _ in done]
        print(" " * 24 + "".join(f"{s[:10]:>11}" for s in short) + "   doc   v1")
        for (t, a), s in zip(done, short):
            print(f"{s:<24}" + "".join(f"{W.distance(a, b):>11}" for _t, b in done)
                  + f"{W.distance(a, W.DOCUMENTARY_IDENTITY):>6}{W.distance(a, W.V1_IDENTITY):>5}")
    print(f"\nsaved: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
