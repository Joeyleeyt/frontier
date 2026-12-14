#!/usr/bin/env python3
"""xedit/director.py — the narration's beats -> XCOMP compositions (skill nodes), validated in code.

    timed(job)                                  -> (sents, words, total): the narration on the job's word clock
    direct(engine, job, palette, look, blocked, share, log) -> {"compositions": [...], "problems": [...], "calls": n}
    spec_of(comp, palette, assets_by_id, total) -> the XCOMP spec of one composition (xcomp.render takes it)

One Claude call per ~60 s of narration (engine.claude inside engine.claude_step("xedit.director")) gets the timed
narration (numbered words), the palette's skills with their contracts (palette.FAMILIES) and the rules; it answers
compositions = {beat, w0, w1, assets{id: request}, nodes[{skill, w, params}]}. The code checks every one: known skill of
the palette, allowed params and their types, nodes inside the composition's words, every on-screen word spoken in the
narration, a world first, transitions after a world, asset ids declared with the right kind, no blocked seconds (maps,
real pages, photo scenes of other DLCs) — then the assets are resolved (assets.py) and whatever failed (a person with no
real photo, a document that is not a genuine scan) goes back to Claude ONCE for a repair. What still fails is dropped.
Timing: a node lands LEAD (2 frames) before the onset of its word; a composition runs from its first node to the end of
its last word + a short tail, 1.8-8 s.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

from xedit import palette as P          # noqa: E402

FPS = 30
LEAD = 2 / FPS                          # the picture lands 0-4 frames before its word: 2
TAIL = 0.35                             # seconds held after the composition's last word
MIN_DUR, MAX_DUR = 1.8, 8.0
SHORT_MAX = 4.5                         # a composition with fewer than 3 events
EVENT_GAP = 1.2                         # an event (arrival, label, number, wipe) at least every 1.2 s
CHUNK_S = float(__import__("os").environ.get("XEDIT_DIRECTOR_CHUNK_S") or 180.0)   # R8: one director call per
#                                                   3 min of narration (was 60 s: 11 calls for a 3-min film, 2.7 min)
VERSION = "xedit-director-1"

BEATS = ("person_intro", "status_change", "list", "date_name", "place_change", "era_objects", "arrest",
         "chapter_break", "document", "number", "quote", "two_sides")


# ── the narration on the word clock ────────────────────────────────────────────────────────────────────────────────
def timed(job: Path):
    """(sents with t0/t1/hw, words [{w, s, e}], total seconds) — moments.py's helpers (onset clock when present)."""
    import moments
    import storyshape
    job = Path(job)
    script = moments._script(job)
    words = moments.job_words(job)
    if not script or not words:
        raise ValueError(f"xedit: {job} has no script or no words yet")
    sents = storyshape.narration(script)
    moments.align(sents, words)
    total = moments._duration(job, words)
    return sents, words, total, script


def _fold(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()
    return s


NUM_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
             "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
             "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
             "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "hundred": "100",
             "thousand": "1000", "million": "1000000", "first": "1", "second": "2", "third": "3"}
ORDINAL = re.compile(r"^(\d+)(st|nd|rd|th)$")


def tokens(text: str) -> list:
    """Folded word tokens of a text: 'September 6, 1976' -> ['september', '6', '1976']; '$10,000' -> ['10000']."""
    out = []
    raw = []
    for w in re.findall(r"[\w$€£%'’.,-]+", _fold(text)):
        raw += [x for x in re.split(r"(?<=[a-z])\.(?=[a-z])", w)] if re.search(r"[a-z]\.[a-z]", w) else [w]
    for w in raw:                                       # "H.W." -> "h", "w" (initials said as letters)
        w = w.strip(".,'’-")
        w = re.sub(r"^[$€£]", "", w).replace(",", "") if re.match(r"^[$€£]?\d", w) else w
        m = ORDINAL.match(w)
        if m:
            w = m.group(1)
        w = w.strip("%")
        if not w:
            continue
        for part in re.split(r"-(?=[a-z])", w):
            if part:
                out.append(part)
    return out


def spoken_set(script: str) -> set:
    """Every token of the narration (+ the digits of spelled numbers and the possessive/plural stems)."""
    toks = set()
    for t in tokens(script):
        toks.add(t)
        toks.add(NUM_WORDS.get(t, t))
        for suf in ("'s", "’s", "s", "es"):
            if t.endswith(suf) and len(t) > len(suf) + 2:
                toks.add(t[: -len(suf)])
    try:
        import moments
        for n in moments.numbers(script):                # spelled numbers as digits ("nineteen seventy-six" -> 1976)
            v = n.get("v") if isinstance(n, dict) else None
            if isinstance(v, (int, float)):
                toks.add(str(int(v)) if float(v).is_integer() else str(v))
    except Exception:                                    # noqa: BLE001 - the plain tokens then
        pass
    toks |= _ordinal_digits(tokens(script))              # R10: "sedmnáctého prosince" is the 17th (Czech / Polish)
    return toks


# R10 (Robin 10-16, a Czech film: the card "17. prosince 2011" was refused — the narrator says "sedmnáctého prosince"):
# ordinals said as words, folded, as stems -> their number. Longest stem first; a unit after a tens ordinal adds up
# ("dvacátého pátého" = 25).
_ORD_UNITS = {"prvn": 1, "druh": 2, "tret": 3, "ctvrt": 4, "pat": 5, "sest": 6, "sedm": 7, "osm": 8, "devat": 9,
              "pierwsz": 1, "drugi": 2, "drug": 2, "trzeci": 3, "czwart": 4, "piat": 5, "szost": 6, "siodm": 7,
              "dziewiat": 9}
_ORD_TEENS = {"desat": 10, "jedenact": 11, "dvanact": 12, "trinact": 13, "ctrnact": 14, "patnact": 15, "sestnact": 16,
              "sedmnact": 17, "osmnact": 18, "devatenact": 19, "dziesiat": 10, "jedenast": 11, "dwunast": 12,
              "trzynast": 13, "czternast": 14, "pietnast": 15, "szesnast": 16, "siedemnast": 17, "osiemnast": 18,
              "dziewietnast": 19}
_ORD_TENS = {"dvacat": 20, "tricat": 30, "dwudziest": 20, "trzydziest": 30}
_ORD_ALL = sorted(list(_ORD_UNITS.items()) + list(_ORD_TEENS.items()) + list(_ORD_TENS.items()),
                  key=lambda kv: -len(kv[0]))


def _ord_value(t: str):
    """The number of one folded ordinal word ("sedmnacteho" -> 17), else None. The stem plus at most 4 letters of
    ending, and no digits."""
    if len(t) < 3 or not t.isalpha():
        return None
    for stem, v in _ORD_ALL:
        if t.startswith(stem) and t[len(stem):] in _ORD_ENDINGS:
            return v
    return None


_ORD_ENDINGS = {"", "i", "y", "a", "e", "o", "u", "eho", "emu", "em", "ym", "ou", "ych", "ymi", "imi", "ich", "iho",
                "imu", "im", "ego", "emu", "ej", "ych", "ymi", "ega", "ego"}   # Czech / Polish ordinal endings, folded


def _ordinal_digits(toks: list) -> set:
    out = set()
    vals = [_ord_value(t) for t in toks]
    for i, v in enumerate(vals):
        if v is None:
            continue
        out.add(str(v))
        if v in (20, 30) and i + 1 < len(vals) and vals[i + 1] is not None and vals[i + 1] < 10:
            out.add(str(v + vals[i + 1]))
    return out


STOP_OK = {"the", "a", "an", "of", "and", "in", "on", "at", "to", "&", "-", "–", "—", "by", "for", "from", "s"}


_NAMES = {}


def _stands_alone(v, ctx: dict) -> bool:
    """R8 (the lead on v7: "PINNED PAST SCALE" is a narration fragment that means nothing on its own): a big title
    holds a NAMED ENTITY (a word the script capitalises mid-sentence: Chernobyl, Pravik, Reactor), a NUMBER (digits or a
    number word, with its unit), or two-plus words that are not a fragment (no dangling preposition / adverb ending)."""
    txt = " ".join(_texts(v)) if not isinstance(v, str) else v
    toks = [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9'.:-]*", str(txt))]
    if not toks:
        return False
    sp = ctx.get("spoken") or set()
    key = id(sp)
    if _NAMES.get("k") != key:
        names = set()
        try:
            script = str((ctx.get("pal") or {}).get("_text") or "") or \
                " ".join(str(w.get("w") or "") for w in ctx.get("words") or [])
            for m in re.finditer(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z]+(?:-[A-Z0-9][\w]*)?)", script):
                names.add(m.group(1).lower())
        except Exception:                                        # noqa: BLE001
            pass
        _NAMES.update(k=key, n=names)
    names = _NAMES.get("n") or set()
    low = [t.lower().strip(".:") for t in toks]
    if any(re.search(r"\d", t) for t in toks) or any(t in NUM_WORDS for t in low):
        return True
    if any(t in names for t in low):
        return True
    return False                                # anything else: titles_check (one cheap look per plan) decides


TITLES = """A documentary shows these big on-screen titles, each over the sentence the narrator says at that moment.
For each title decide whether it STANDS ALONE for a viewer: a name, a number with its unit, or a short phrase that
means something on its own (e.g. "THREE DAYS", "DEAD OF RADIATION SICKNESS"); a fragment of the sentence that means
nothing alone (e.g. "PINNED PAST SCALE", "EXPLOSIONS", "CRITICALLY UNSTABLE" without its subject) does not.
[ITEMS]
Return JSON only: {"titles": [{"i": 1, "ok": true|false}]}"""


def titles_check(engine, comps: list, words: list, pal: dict = None) -> dict:
    """{k: reason} for compositions whose big title (slot title / headline / word) is neither a name nor a number
    and does not stand alone — ONE cheap Claude look for the whole plan (R8 #6)."""
    items = []
    ctx = {"spoken": set(), "words": words, "pal": pal or {}}
    for c in comps:
        sl = c.get("slots") or {}
        for nm in ("title", "headline", "word"):
            v = sl.get(nm)
            if v in (None, "", []):
                continue
            if _stands_alone(v, ctx):                     # a name or a number: no question
                continue
            txt = " ".join(_texts(v)) if not isinstance(v, str) else v
            line = " ".join(str(words[i]["w"]) for i in range(int(c.get("w0") or 0),
                                                             min(len(words), int(c.get("w1") or 0) + 1)))
            items.append((c["k"], txt, line))
    if not items or engine is None or not hasattr(engine, "claude"):
        return {}
    ask = TITLES.replace("[ITEMS]", "\n".join(f"{i + 1}. \"{t}\" — narration: \"{ln[:160]}\""
                                               for i, (_k, t, ln) in enumerate(items)))
    try:
        step = engine.claude_step("xedit.titles") if hasattr(engine, "claude_step") else None
        model = getattr(engine, "SCRIPT_MODEL", "") or "claude-sonnet-5"
        if step is not None:
            with step:
                raw = engine.claude(ask, model, max_tokens=1200)
        else:
            raw = engine.claude(ask, model, max_tokens=1200)
        m = re.search(r"\{.*\}", str(raw or ""), re.S)
        d = json.loads(m.group(0)) if m else {}
    except Exception:                                            # noqa: BLE001 - unjudged = kept
        return {}
    out = {}
    for r in d.get("titles") or []:
        try:
            k, t, _ln = items[int(r.get("i")) - 1]
        except (TypeError, ValueError, IndexError):
            continue
        if r.get("ok") is False:
            out[k] = f"the title {t!r} does not stand alone (a fragment of the sentence) — a name, a number with its unit " \
                     f"or a self-contained phrase"
    return out


def _stem(w: str) -> str:
    """A crude English stem (R7: "POWER DROP" for the spoken "power dropped" is the narration's word): -ing/-ed/-es/-s/-d
    off, a doubled final consonant single ("dropp" -> "drop"); words under 4 letters as they are."""
    if len(w) < 4 or not w.isalpha():
        return w
    s_ = re.sub(r"(ing|ed|es|s|d)$", "", w)
    if len(s_) >= 4 and s_[-1] == s_[-2] and s_[-1] not in "aeiouls":
        s_ = s_[:-1]
    return s_ if len(s_) >= 3 else w


_STEMS = {}
_INFL = {}


def _inflected(t: str, spoken: set) -> bool:
    """R10 (Robin 10-16: a Czech film lost ~25 of its 26 compositions to "words the narration never says" — the card said
    "rakety", the narrator "raket"): an inflected form of a spoken word counts as spoken in ANY language. Two words are
    the same when they share all but their last 3 letters (and at least 4: rakety/raket, maršála/maršál, Kima/Kim,
    prosinec/prosince, cong-una/cong-un); a 2-3 letter token when a spoken word is it plus 1-2 letters (un/una).
    Digits never: a number on screen is the number said."""
    if len(t) < 2 or t.isdigit():
        return False
    key = (id(spoken), len(spoken))
    if _INFL.get("k") != key:
        idx = {}
        for w in spoken:
            if len(w) >= 2 and not w.isdigit():
                idx.setdefault(w[:2], []).append(w)
        _INFL.update(k=key, i=idx)
    n = len(t)
    for w in _INFL["i"].get(t[:2]) or ():
        if n <= 3:
            if (w.startswith(t) and len(w) - n <= 2) or (t.startswith(w) and n - len(w) <= 1):
                return True                               # un / una, both ways
            continue
        p = 0
        for a_, b_ in zip(t, w):
            if a_ != b_:
                break
            p += 1
        if p >= 4 and p >= min(n, len(w)) - 3:
            return True
    return False


def unspoken(text: str, spoken: set) -> list:
    """The words of an on-screen text that the narration never says (case/punctuation folded). R7: a time with a
    leading zero ("01:23") is the spoken "1:23"; an inflection of a spoken word (drop / dropped) counts as spoken."""
    key = id(spoken)
    if _STEMS.get("k") != key or _STEMS.get("n") != len(spoken):
        _STEMS.update(k=key, n=len(spoken), s={_stem(x) for x in spoken})
    stems = _STEMS["s"]
    out = []
    for t in tokens(text):
        if t in spoken or t in STOP_OK or NUM_WORDS.get(t, t) in spoken:
            continue
        if t.endswith("s") and t[:-1] in spoken:
            continue
        if t.isdigit() and len(t) > 1 and t.startswith("0") and (t.lstrip("0") or "0") in spoken:
            continue                                      # "01:23" is tokenised "01", "23": the spoken "1:23"
        if t.isalpha() and len(t) >= 4 and _stem(t) in stems:
            continue
        if _inflected(t, spoken):                         # R10: rakety / raket, Kima / Kim (any language)
            continue
        out.append(t)
    return out


# ── the prompt ─────────────────────────────────────────────────────────────────────────────────────────────────────
PROMPT = """You are the motion-design director of a premium documentary YouTube channel. The film is mostly real
footage; on the beats that deserve it, the edit cuts to a 2.5D COMPOSITION made by our compositor XCOMP (real photo
cut-outs in layered worlds, glowing titles, wipes, paper strips, prison bars...). You choose those beats and write each
composition as a short list of skill nodes. Title of the film: "[TITLE]".

THE STYLE OF THIS FILM: [FAMILY_LABEL]. Camera: [CAMERA]. Grade script: act 1 [G1], act 2 [G2], act 3 [G3].

SKILLS YOU MAY USE (nothing else):
[SKILLS]

PICTURES THIS FILM HAS (sourced and checked before you plan — plan with them, not against them):
[INVENTORY]

TEMPLATES — finished, tested compositions from the library (PREFER one whenever it fits the beat; it already carries
its own camera, timing, type and sound; you only fill its slots):
[TEMPLATES]
A template composition is {"template": "<id>", "beat": "...", "w0": N, "w1": M, "slots": {...}, "options": {...},
"assets": {...}}: an image slot (cutout_person, cutout_object, photo, place_photo, document, footage) takes the id of
an asset you declare in "assets" (cutout_person -> kind person, cutout_object -> prop, photo -> photo, place_photo ->
place, document -> doc, footage -> {"kind": "place", "footage": true, "query": "..."}); every text slot takes the
narration's own words; options only from the listed values.

[BIBLE]

ASSETS. Every picture a node uses is an asset you declare in the composition's "assets" with an id you invent:
  {"kind": "person", "name": "<full name>", "query": "<image search: name + role/era>"}  a REAL photo of a named
      person, cut out (we search and verify it; never drawn). Use only for people the narration names.
  {"kind": "face", ...same...}   the same, head only (game-piece tokens).
  {"kind": "photo", "query": "...", "era": "1976"}   a real photograph used whole (a card, a window): a machine, a
      building, an event. Write the query as an archive titles it: the exact model / designation / place name
      ("PGM-19 Jupiter missile", "Lockheed U-2", "USS Joseph P. Kennedy Jr."), not a description.
  {"kind": "place", "query": "...", "era": "...", "footage": false}   a backplate behind the people: a real photo of the
      place, else a frame of the film's own footage at these seconds ("footage": true asks for that frame directly).
      A real place, object or event is NEVER painted: when no real picture exists the node is dropped — choose a map
      move, a document page or the people involved instead. Only a NEUTRAL plate (texture, paper, sky, sea, smoke,
      light, a dark studio — no year, no name, no real thing) may be generated.
  {"kind": "prop", "query": "<object>", "era": "..."}   an object cut-out (a helmet, a passport, a radio).
  {"kind": "doc", "query": "<the real record>"}   ONLY a genuine scanned document that exists in an archive (we verify
      it; if it does not exist, the node is dropped) — for typed lists use the text skills instead.
  {"kind": "doc", "page": "<pgN>"}   one of the REAL PAGES AND POSTS listed under PICTURES THIS FILM HAS (a real
      tweet / YouTube page / article captured for this film) — never invent one.
A param that takes an asset gets its id (e.g. "subject": "belenko"). Reuse an id inside a composition; ids are local to
their composition.

RULES
- [COUNT] compositions in this part, each covering ONE beat of [MIN]-[MAX] seconds of narration (w0..w1 = the words it
  plays over). [GAP_RULE]
- Never place a composition on these words (other scenes are on screen there): [BLOCKED]
- Pick the beats that deserve a composition: a person's first appearance (name + photo), a status change of the same
  person, a list of charges/findings, a date + a name, a change of place, the era's objects, an arrest/prison, a
  chapter turn, a real document, a striking number, two sides facing off. Not every sentence: plain footage is good.
- The HOOK (the first [HOOK_S] s) is dense: 2-3 compositions there. Footage carries the rest.
- STRETCHES THE FILM HAS (almost) NO PICTURES FOR — it would hold one still there; a composition helps most here:
  [THIN]
- OVERLAYS ON FOOTAGE: a world whose plate is {"kind": "place", "footage": true, "query": "<what the film shows
  there>"} uses the film's OWN picture of those seconds; put a title / name / date / strips on it — a cheap, strong
  device (at least 2 of these in the film).
- Every composition starts with a WORLD skill on its first word (w = w0). Overlays and transitions come after it.
  2-5 nodes per composition; something new (a title, a name, a date, an arrival, a wipe) lands at least every
  1.2 seconds; a composition is at most 4.5 s unless it carries 3 or more nodes. The signature skill [SIGNATURE]
  should appear at least once in the film where it fits the meaning.
- A person asset is used only where that person is the subject (never as a backdrop); a place asset is a place.
  Never a frame/window skill without its picture. Never text on a black or empty ground.
- "w" of a node = the index of the word it lands on (the picture appears just before that word is said).
- FAMILIES: a skill marked [<other family> beat] is a world of a second style; a composition that opens with it
  uses only skills of that same family (never mix the two families inside one composition).
- A cut transition (blur_out_cut, smear_exit_cut, tear_away) goes right before the NEXT world of the same composition
  (two posters in one composition); never at the end.
- Texts stay on screen until the next world: per world at most ONE title-like text (title / strips / caption) OR one
  name stack, plus one small date/location tag. A WORLD poster that prints its own title, date, number or name
  already holds that slot (no big overlay on a date card or a title card). A second title needs its own composition.
- ON-SCREEN WORDS: every word of every text param must be SAID in the narration (same words; numbers as digits are
  fine: "1976", "6"); short: names, dates, 1-4 word titles, list lines of up to 7 words. Never invent a fact, a
  quote, a rank or a date. LANGUAGE: the narration is [LANG] — every on-screen word is the narrator's own [LANG]
  word, never a translation (a Czech film never shows "every move" for "každý jeho pohyb").
- NEW DESIGNS (Robin 10-16: "více těch animací udělaných custom"): [NEW_SHARE] of the compositions are NEW designs you
  compose yourself from the SKILLS listed — the other half templates. A new design: 3-5 nodes, a WORLD skill with a
  REAL picture (a photo, a person cut-out, the film's own footage) on its first word, then overlays (a name, a date,
  a number, a strip, an arrival) and a transition; one family per composition; the same brand and finish as the
  templates; one clear idea a beat. Never words on an empty or flat field.
[EMOTION]
[SURPRISE]
- Use the skill's meaning: a status change only for the same person in a new state; bars only for arrest/prison; a
  document only for a real record; a person asset only for someone the narration names.
- Params: only the ones listed for the skill; omit everything else (the skill has good defaults).

NARRATION OF THIS PART (wN = word index; [s] = seconds):
[NARRATION]

Return JSON only, no prose:
{"compositions": [{"beat": "person_intro", "w0": 12, "w1": 30, "why": "first appearance of the pilot",
  "assets": {"pilot": {"kind": "person", "name": "Full Name", "query": "Full Name pilot 1976"},
             "base": {"kind": "place", "query": "Soviet air base 1970s", "era": "1976"}},
  "nodes": [{"skill": "<world skill>", "w": 12, "plate": "base", "subject": "pilot"},
            {"skill": "<text skill>", "w": 14, "lines": ["Full", "Name"]}]}]}"""


# ── EDITQ 10-21: the film's edit language (xedit/bible.py) in every director prompt ──────────────────────────────────
# Robin 10-21 "nemá to identitu, nemá to flow ten edit, žádnou kreativitu, nic na sebe nenavazuje": R11 sent every part
# of a film the whole library and asked for a DIFFERENT family each time (EMOTION mapped feelings to families) — every
# part started from zero. A film with a bible keeps ONE look, a grammar (the same kind of beat = the same device), a
# running motif, a bookend and its signature moments; the R11 texts stay for films without one (XEDIT_BIBLE=0).
EMOTION_R11 = """- EMOTION (Robin 10-16: "ať to video dává emoce"): every composition carries the FEELING of its words and of its
  chapter's mood (the "— CHAPTER … · mood —" lines in the narration), not just their facts. Grief, death, loss,
  an ending -> EMBER (ink bleeding over a photo, the portrait title, the verdict tear, the epitaph); a reveal, a
  secret, a twist -> a fracture / glitch / decode device; a threat, violence, power -> ROSTER (blood drips,
  the versus lightning, the colour drain); money, fame, success -> META (neon sums, money burst, phone reveal); a
  mystery, a question -> DOSSIER (the question box, the year question); an investigation -> INTEL / CASEFILE; a
  journey, a place, an era -> GALLERY (portal pull-back, occluder dolly). PEOPLE AND POWER — who is connected to
  whom, a chain of command, the generals who decide, a family against an army, a list of suspects -> THE RED-STRING
  BOARD (Robin 10-16: "ty samolepky s těma provázkama na té boardě"): real prints pinned on cork / a dark board,
  red strings between them, sticky notes and tags (intel.red_strings, roster.string_board, intel.network_arrows,
  intel.evidence_board, intel.org_chart, intel.spy_ring, dossier.evidence_desk) — at least one board in a film about
  people and power, on the sentence that names the connection. Tech, internet and business films get
  the same emotional range — an EMBER beat on a founder's downfall is exactly right."""
SURPRISE_R11 = """- SURPRISE (Robin: "ať je ten user překvapenej"): give the film 2-3 SIGNATURE MOMENTS — the boldest designs you
  have (a replica sequence x_*, a person rising in front of their world, a versus, a fracture) — on its hook, its
  turning point and its climax; each a different family, never two alike; put "signature": true on them. Between
  them, contrast: a quiet real-footage stretch makes the next big moment land."""
EMOTION_BIBLE = """- EMOTION (Robin 10-16: "ať to video dává emoce"): every composition carries the FEELING of its words and of its
  chapter's mood (the "— CHAPTER … · mood —" lines in the narration) INSIDE the film's look: its grade, its pace, the
  weight of the device and of the words — grief stays slow and dark, a reveal lands hard, a threat closes in. The
  contrast look is for the signature moments only. PEOPLE AND POWER: the film's running board (its motif), on the
  sentence that names the connection — never a new board each time."""
SURPRISE_BIBLE = """- SURPRISE (Robin: "ať je ten user překvapenej"): the film's 2-3 signature moments are fixed in its edit language
  (hook / turn / climax); the part that holds one gives it the boldest composition, "signature": true. Between them
  contrast: a quiet real-footage stretch makes the next big moment land."""


def film_bible(job: Path, pal: dict, look: dict = None, inventory: dict = None, log=print) -> dict:
    """The film's bible (xedit/bible.py), built once per plan in code and saved as job/xedit/bible.json; {} when off
    (XEDIT_BIBLE=0) or when it fails (the director then plans as R11 did)."""
    if os.environ.get("XEDIT_BIBLE", "1") == "0":
        return {}
    try:
        from xedit import bible as BB
        _s, _w, total, _sc = timed(job)
        weak = weak_templates()
        tpls = {k: v for k, v in lib_templates(pal).items() if k not in weak}
        try:
            rows = json.loads((Path(job) / "chapters.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows = []
        cards = bool(((look or {}).get("cinema") or {}).get("chapter_cards")) if isinstance((look or {}).get("cinema"), dict) else False
        try:
            title = (Path(job) / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
        except (OSError, IndexError):
            title = str(pal.get("_title") or "")
        b = BB.build(job, pal, tpls, total, inventory, rows if isinstance(rows, list) else [], cards,
                     str(pal.get("_intro") or ""), pal.get("_cfg") or {}, robust=robust, needs=template_needs,
                     title=title, text=str(pal.get("_text") or ""), recent=pal.get("_recent"))
        if not b or not b.get("grammar"):                        # no playbook (library/playbook.json) / nothing ranked
            log("xedit bible: none — no playbook ranks for this film's look; the R11 menu")
            return {}
        BB.save(job, b)
        log(f"xedit bible: look {b['look']} + {b['look2']} · reference "
            f"{(b.get('reference') or {}).get('id') or '-'} · grammar "
            + ", ".join(f"{k}={v[0]}" for k, v in (b.get("grammar") or {}).items())[:420]
            + f" · motif {(b.get('motif') or {}).get('template') or '-'} · moments "
            + (", ".join(f"{m['at']}={m['template']}" for m in b.get("moments") or []) or "-")
            + f" · bookend {(b.get('bookend') or {}).get('template') or '-'} · menu {len(b.get('menu') or [])}")
        return b
    except Exception as e:                                       # noqa: BLE001 - the R11 director then
        log(f"xedit bible: skipped — {type(e).__name__}: {str(e)[:160]}")
        return {}


def _bible_of(pal: dict, job) -> dict:
    if not pal.get("_bible_menu") or job is None or os.environ.get("XEDIT_BIBLE", "1") == "0":
        return {}
    try:
        from xedit import bible as BB
        return BB.load(job)
    except Exception:                                            # noqa: BLE001
        return {}


def _rules(pal: dict, job=None, t0=None, t1=None, last: bool = False) -> dict:
    """{placeholder: text} of the prompt's edit-language rules: the bible's (a part's lines when t0/t1 are given, the
    grammar alone otherwise), or R11's for a film without one."""
    bible = _bible_of(pal, job)
    if not bible:
        return {"[BIBLE]": "", "[NEW_SHARE]": "about HALF", "[EMOTION]": EMOTION_R11, "[SURPRISE]": SURPRISE_R11}
    from xedit import bible as BB
    text = BB.part_text(bible, t0, t1, last) if t0 is not None else BB.grammar_text(bible)
    return {"[BIBLE]": text, "[NEW_SHARE]": "about a THIRD (beats the film's edit language does not cover)",
            "[EMOTION]": EMOTION_BIBLE, "[SURPRISE]": SURPRISE_BIBLE}


def _fill(prompt: str, rules: dict) -> str:
    for k, v in rules.items():
        prompt = prompt.replace(k, v)
    return prompt

REPAIR = """Your compositions had these problems:
[PROBLEMS]

Fix them and return the WHOLE corrected JSON (same format, all compositions of this part). Drop a composition you
cannot fix. When an asset could not be found (no real photo, no genuine document), use another asset kind or another
skill that does not need it (e.g. a place backplate with "footage": true and a text skill), or drop that node.
Your previous answer:
[PREVIOUS]"""


def _param_line(skill: str, c: dict, reg: dict) -> str:
    defaults = (reg.get(skill) or {}).get("params") or {}
    parts = []
    for k in c.get("allow") or []:
        kind = (c.get("assets") or {}).get(k) or next((v for a, v in (c.get("assets") or {}).items()
                                                        if a.split(".")[0] == k), None)
        if kind:
            parts.append(f"{k}=<{kind.rstrip('?')} asset{' or null' if kind.endswith('?') else ''}>")
        elif k in (c.get("text") or []) or any(t.split(".")[0] == k for t in c.get("text") or []):
            ex = defaults.get(k)
            shape = ('["<spoken line>", ...]' if isinstance(ex, list) and (not ex or isinstance(ex[0], str)) else
                     '[{"text": "<spoken words>"}, ...]' if isinstance(ex, list) else
                     '[["<spoken label>", 0.5], ...]' if k == "levels" else '"<spoken words>"')
            parts.append(f"{k}={shape}")
        elif k == "grade":
            parts.append("grade=<one of " + "|".join(GRADES) + ">")
        elif k == "particles":
            parts.append("particles=<null|dust|snow|ash|embers|leaves>")
        elif k == "occluder":
            parts.append("occluder=<null|\"tree\">")
        else:
            parts.append(f"{k}={json.dumps(defaults.get(k), ensure_ascii=False)[:60]}")
    return ", ".join(parts) or "(no params)"


CUT_TRANSITIONS = {"blur_out_cut", "smear_exit_cut", "tear_away"}
WORLD_TEXT = {"gb_title_card": ("big",), "gb_date_card": ("big",), "gb_person_intro": ("name", "small"),
              "gb_two_worlds": ("small",), "gb_versus_ring": ("big",), "gb_timeline_chips": ("big",),
              "gb_escalation_meter": ("big",), "redaction_memo": ("big",), "ember_person_intro": ("name",),
              "portrait_ink_title_card": ("big",), "ember_number_card": ("big",), "ember_date_card": ("big",)}
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")


def _semantic(sk: str, n: dict) -> str:
    """'' or why a node's text cannot mean what the skill shows (a year as a day, a date without a date)."""
    if sk == "gb_date_card":
        day, month = str(n.get("day") or "").strip(), str(n.get("month") or "").lower()
        if not day.isdigit() or not 1 <= int(day) <= 31:
            return f"day must be the spoken day of the month (1-31), not {day!r}"
        if not any(m in month for m in MONTHS):
            return f"month must be the spoken month (+ year), not {n.get('month')!r}"
    if sk == "digit_focus_in" and not re.fullmatch(r"[0-9][0-9.,]*", str(n.get("text") or "").strip()):
        return "text must be a spoken number or year in digits"
    if sk == "type_date" and not re.search(r"\d", str(n.get("text") or "")):
        return "text must be a spoken date (with its digits)"
    return ""


KIT_IMAGES = {"gambit": {"pawn": "assets/gambit/pawn.png", "pieces_left": "assets/gambit/pieces_left.png",
                          "pieces_right": "assets/gambit/pieces_right.png", "mic": "assets/gambit/mic.png",
                          "tv": "assets/gambit/tv.png"}}
BIG_TEXT = {"glow_serif_title", "doc_strips_float", "letter_pop_rise", "ember_caption", "text_behind_subject",
            "digit_focus_in"}
NAME_TEXT = {"stack_name_cascade"}
SMALL_TEXT = {"type_date", "typewriter_smear_reveal"}
GRADES = ("none", "teal_past", "dusk_gold", "warm_film", "cold_blue", "red_alert", "night_blue", "sepia_archive",
          "bw_contrast", "dim", "green_money")


def skills_menu(pal: dict) -> str:
    fams = P.available()
    reg = P._registry()
    lines = []
    ids = list(pal.get("skills") or [])
    for f in pal.get("mix") or []:
        ids += [k for k in pal.get("mix_skills") or [] if k in fams.get(f, {}).get("skills", {})]
    seen = set()
    for k in ids:
        if k in seen:
            continue
        seen.add(k)
        fam = P.family_of(k)
        c = P.contract(k, fam)
        if not c:
            continue
        tag = c["role"].upper()
        d = c.get("dur") or (1, 3)
        mix_note = f" [{fams[fam]['label']} beat]" if fam != pal.get("family") else ""
        lines.append(f"- {k} [{tag}, {c['cat']}, {d[0]:g}-{d[1]:g} s]{mix_note}: {c.get('note', '')}\n"
                     f"    params: {_param_line(k, c, reg)}")
    return "\n".join(lines)


def chapter_marks(job: Path) -> list:
    """R11 EMOTION: [(second, "CHAPTER n «title» · mood: X")] of job/chapters.json (the script's own acts + moods)."""
    try:
        rows = json.loads((Path(job) / "chapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and r.get("t") is not None:
            out.append((float(r["t"]), f"CHAPTER {r.get('n', '')} «{str(r.get('title') or '')[:60]}»"
                                       + (f" · mood: {r['mood']}" if r.get("mood") else "")))
    return sorted(out)


def narration_text(sents: list, words: list, w0: int, w1: int, marks: list = None) -> str:
    """The SCRIPT's words (the truth: whisper may hear "Victor" for "Viktor") numbered by the heard word each was
    said as (wN = its index on the word clock), one sentence a line, with the sentence's start second. R11: `marks`
    ((second, label) — chapter_marks) are set as a line before the first sentence at or after their second."""
    out = []
    marks = list(marks or [])
    for s in sents:
        if s.get("h0") is None or s["h1"] < w0 or s["h0"] >= w1:
            continue
        t_s = float(words[max(w0, s["h0"])]["s"])
        while marks and marks[0][0] <= t_s + 0.3:
            out.append(f"— {marks.pop(0)[1]} —")
        toks = [f"w{h}:{tok}" for tok, h in zip(s.get("toks") or [], s.get("hw") or []) if h is not None and w0 <= h < w1]
        if not toks:
            a, b = max(w0, s["h0"]), min(w1 - 1, s["h1"])
            toks = [f"w{i}:{words[i]['w']}" for i in range(a, b + 1)]
        out.append(f"[{float(words[max(w0, s['h0'])]['s']):.1f}s] " + " ".join(toks))
    return "\n".join(out)


def chunks(words: list, total: float) -> list:
    """[(w0, w1)] word ranges of ~CHUNK_S seconds, cut after a sentence end."""
    out, a = [], 0
    for i in range(1, len(words)):
        if words[i]["s"] - words[a]["s"] >= CHUNK_S and re.search(r"[.!?…]['\"”)]*$", str(words[i - 1]["w"])):
            out.append((a, i))
            a = i
    out.append((a, len(words)))
    if len(out) > 1 and words[out[-1][1] - 1]["e"] - words[out[-1][0]]["s"] < CHUNK_S * 0.4:
        out[-2:] = [(out[-2][0], out[-1][1])]
    return out


def _parse(raw: str) -> dict:
    t = re.sub(r"```(?:json)?", "", raw or "")
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        return {}
    for fix in (lambda x: x, lambda x: re.sub(r",\s*([}\]])", r"\1", x)):
        try:
            got = json.loads(fix(t[a:b + 1]))
            return got if isinstance(got, dict) else {}
        except ValueError:
            continue
    return {}


# S3-05 (night plan 10-23, Robin "20min video za hodinu"): a part's FIRST reply that runs past max_tokens is no longer
# thrown away. Concorde stage 3: parts 4-6 wrote 21.8-26.7k chars, were cut at 10000 tokens after 93-123 s and asked
# again (24-45 s more each) — base1 (HEAD, footage cached) lost 4 replies the same way in its stage-2 round (~120 s
# each). The whole compositions of a cut reply are kept (every balanced {...} of its "compositions" array that
# json.loads takes) when at least n_want - 1 came back AND they reach the part's last quarter (a run-on reply that
# bunched them at the start is asked again); after two cut replies the one reaching farther is kept instead of nothing.
# A part's first call is capped at XEDIT_DIRECTOR_MAX_TOKENS (7500: base1's and Concorde's 25 complete part replies were
# 2.9-5.3k output tokens, every other one ran on to the 10000 cap in 114-121 s; 7500 leaves 40 % for a language that
# takes more tokens, and a run-on reply ends at ~88 s). Repairs and re-plans are untouched (10000 / 4000 tokens, a
# reply that is not the plan asked again, then nothing — the part's valid compositions stay). On the claudecode lane
# xedit.director keeps its own token policy, so the cap does not apply there. Read at call time:
# XEDIT_DIRECTOR_SALVAGE=0 / XEDIT_DIRECTOR_MAX_TOKENS=10000 = as before.
REPAIR_MAX_TOKENS = 10000


def _env_int(name: str, default: int) -> int:
    """An integer switch read now; a value that is not a number is the default (never an import error)."""
    try:
        return int(float(str(os.environ.get(name) or default).strip()))
    except (TypeError, ValueError):
        return int(default)


def _salvage_on() -> bool:
    return str(os.environ.get("XEDIT_DIRECTOR_SALVAGE", "1")).strip() != "0"


def _part_max_tokens() -> int:
    return max(1000, _env_int("XEDIT_DIRECTOR_MAX_TOKENS", 7500))


def _reach(comps: list) -> int:
    """The last word a list of raw compositions reaches (its largest w1; -1 when none says)."""
    out = -1
    for c in comps or []:
        try:
            out = max(out, int(c.get("w1") if c.get("w1") is not None else c.get("w0")))
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def _salvage(raw: str) -> list:
    """The complete compositions of a reply cut short: each balanced {...} element of its "compositions" array that
    json.loads accepts (a trailing comma forgiven), in order; [] when the reply has no such array."""
    t = re.sub(r"```(?:json)?", "", raw or "")
    m = re.search(r'"compositions"\s*:\s*\[', t)
    if not m:
        return []
    out, i, depth, start, in_str, esc = [], m.end(), 0, -1, False, False
    while i < len(t):
        ch = t[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start >= 0:
                frag = t[start:i + 1]
                for fix in (lambda x: x, lambda x: re.sub(r",\s*([}\]])", r"\1", x)):
                    try:
                        got = json.loads(fix(frag))
                    except ValueError:
                        continue
                    if isinstance(got, dict):
                        out.append(got)
                    break
                start = -1
        elif ch == "]" and depth == 0:
            break                                                # the array closed: the reply was not cut there
        i += 1
    return out


def _ask(engine, prompt: str, log, max_tokens: int = 10000, n_want: int = 0, span: tuple = None) -> dict:
    """The director's JSON reply, asked twice at most. n_want > 0 = a part's FIRST ask (S3-05): a reply cut at
    max_tokens keeps its whole compositions when they are at least n_want - 1 and reach the last quarter of the part
    (span = its (w0, w_end) word range, w_end exclusive); else it is asked again, and after two cut replies the one
    reaching farther is kept instead of nothing. n_want = 0 (repairs, re-plans): as before."""
    model = getattr(engine, "SCRIPT_MODEL", "") or "claude-sonnet-5"
    salvage = int(n_want or 0) > 0 and _salvage_on()
    best = []
    for attempt in range(2):
        step = engine.claude_step("xedit.director") if hasattr(engine, "claude_step") else None
        if step is not None:
            with step:
                raw = engine.claude(prompt, model, max_tokens=max_tokens)
        else:
            raw = engine.claude(prompt, model, max_tokens=max_tokens)
        got = _parse(raw)
        if isinstance(got.get("compositions"), list):
            return got
        if salvage:                                              # S3-05: the whole compositions of a cut reply
            part = _salvage(raw)
            reach = _reach(part)
            far = not span or reach >= int(span[1]) - 1 - 0.25 * (int(span[1]) - int(span[0]))
            if part and len(part) >= max(1, int(n_want) - 1) and far:
                log(f"xedit director: the answer was cut short — {len(part)} whole composition(s) kept from it, up to "
                    f"w{reach} (attempt {attempt + 1}; XEDIT_DIRECTOR_SALVAGE=0 asks again)")
                return {"compositions": part, "salvaged": len(part)}
            if part:
                log(f"xedit director: the answer was cut short — {len(part)} whole composition(s) up to w{reach}, "
                    + ("too few" if far else "short of the part's end") + f" (attempt {attempt + 1})")
            if (reach, len(part)) > (_reach(best), len(best)):
                best = part
        log(f"xedit director: the answer was not the JSON plan (attempt {attempt + 1})")
        prompt += "\n\nIMPORTANT: answer with the JSON object only, beginning with '{' and ending with '}'."
    if best:                                                     # two cut first replies: the farther one's compositions
        log(f"xedit director: {len(best)} whole composition(s) kept from a cut answer, up to w{_reach(best)} (fewer "
            f"than wanted)")
        return {"compositions": best, "salvaged": len(best)}
    return {"compositions": []}


# ── validation ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _type_ok(v, d) -> bool:
    if d is None:
        return v is None or isinstance(v, (str, int, float, list, dict, bool))
    if isinstance(d, bool):
        return isinstance(v, bool)
    if isinstance(d, (int, float)):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if isinstance(d, str):
        return isinstance(v, str) or v is None
    if isinstance(d, list):
        return isinstance(v, list)
    if isinstance(d, dict):
        return isinstance(v, dict)
    return True


def _texts(v) -> list:
    """Every string in a text param (str, [str], [{text}], [[label, x]])."""
    if isinstance(v, str):
        return [v]
    out = []
    if isinstance(v, list):
        for x in v:
            if isinstance(x, str):
                out.append(x)
            elif isinstance(x, dict) and isinstance(x.get("text"), str):
                out.append(x["text"])
            elif isinstance(x, dict) and isinstance(x.get("date"), str):
                out.append(x["date"])
            elif isinstance(x, list) and x and isinstance(x[0], str):
                out.append(x[0])
    return out


def _asset_refs(node: dict, c: dict) -> list:
    """[(param path, asset id, kind)] a node references (nested: next.plate, a.face, items.photo, people.src)."""
    out = []
    for path, kind in (c.get("assets") or {}).items():
        parts = path.split(".")
        v = node.get(parts[0])
        if len(parts) == 1:
            vals = v if isinstance(v, list) and kind.startswith("[") else [v]
        elif isinstance(v, dict):
            vals = [v.get(parts[1])]
            vals = vals[0] if isinstance(vals[0], list) and kind.startswith("[") else vals
        elif isinstance(v, list):
            vals = [x.get(parts[1]) if isinstance(x, dict) else x for x in v]
        else:
            vals = []
        for x in vals:
            if isinstance(x, str) and x:
                out.append((path, x, kind.strip("[]?")))
    return out


def _onset(words: list, i: int) -> float:
    return float(words[max(0, min(i, len(words) - 1))]["s"])


def _end(words: list, i: int) -> float:
    return float(words[max(0, min(i, len(words) - 1))]["e"])


# ── the template library (xedit/library: template ids + typed slots; no per-video code) ────────────────────────────
# library families whose templates re-skin to any video's brand and sit on real pictures (case files, pages, named
# tags, verdict panels): offered beside the palette's own family. EMBER / GAMBIT stay with their own looks.
LIB_ANY = ("showcase", "heads", "roster")            # roster (r13): list / versus / board / cards templates re-skin to any brand
ONE_LOOK_ONLY = ("blueprint",)   # R11: a full-screen flat-graphic explainer world — only a BLUEPRINT film takes it
MENU_ROBUST = 40                 # R11: templates the director sees per film (all families, a different slice per title)
MENU_CUT = 14
USE_MAX = 2                      # R11: one template at most twice per film
BOARDS = ("intel.red_strings", "roster.string_board", "intel.network_arrows", "intel.evidence_board", "intel.org_chart",
          "intel.spy_ring", "dossier.evidence_desk")               # R11: the red-string investigation boards
ARCHIVAL_LOOKS = ("dossier", "intel", "casefile", "heads")   # R11: a modern film takes one of each at most (EMBER
#                                                              stays: Robin 10-16 "buď kreativní při tech videích, ember")
STICKERS = ("showcase.notes_on_photo", "showcase.facts_on_photo")
STICKER_MAX = 2                  # paper notes / typed facts on a photo — at most twice per film together
SLOT_ASSET = {"cutout_person": "person", "cutout_object": "prop", "photo": "photo", "place_photo": "place",
              "document": "doc", "footage": "place"}
TEXT_SLOTS = ("text", "text_lines", "date", "number", "place_name", "quote")


def _lib():
    try:
        from xedit.library import expand as LX
        return LX
    except Exception:                                            # noqa: BLE001 - no library yet: raw skills only
        return None


def lib_templates(pal: dict) -> dict:
    """{id: template} of the palette's families (main + mix) — {} while the library has none."""
    LX = _lib()
    if LX is None:
        return {}
    fam = pal.get("family")
    extra = set(pal.get("extra_templates") or [])                # R10: the cold open / a minute's showcase moment may
    #                                                              take any family's sequence (re-skinned to the brand)
    if os.environ.get("XEDIT_ONE_FAMILY") == "1":
        # the 10-15 reading of "one look per film": the main family + its mix (+ the COBRA-styled shared ones)
        fams = [fam] + list(pal.get("mix") or []) + (list(LIB_ANY) if fam in ("cobra", "roster", "pages") else [])
        keep = lambda f, k: f in fams or k in extra             # noqa: E731
    else:
        # R11 (Robin 10-16, 'Armáda…': 28 of 253 templates offered, 6 of 10 on screen were paper notes — "z těch stylů
        # co jsme replikovali jsi tam nic nedal"): ONE BRAND per film (fonts + palette, brand_skin), MANY DEVICES —
        # every family's templates are the film's library; only a full-screen look of its own (BLUEPRINT) stays with
        # its films, and the main family's / mix families' templates come first in the menu (_film_menu)
        own = {fam, *(pal.get("mix") or [])}
        keep = lambda f, k: (f not in ONE_LOOK_ONLY or f in own) or k in extra   # noqa: E731
    try:
        out = {k: v for k, v in LX.load().items() if keep(v.get("family") or k.split(".")[0], k)}
    except Exception:                                            # noqa: BLE001
        return {}
    bad = gate_failures()
    if bad:                                                      # a template the gate audit still finds frozen / black
        out = {k: v for k, v in out.items() if k not in bad}     # (xedit/library_gates.json) is not offered
    flat = flat_templates()                                      # R8: word cards on a flat ground are never offered
    if flat:
        out = {k: v for k, v in out.items() if k not in flat}

    if fam == "blueprint" and not BLUEPRINT_MAP_PLACES.search(str(pal.get("_text") or "")):
        out = {k: v for k, v in out.items()                    # the relief-map kit covers Ukraine / Belarus only
               if not any(str(n).startswith("m_ua_") for n in (v.get("slots") or {}))}
    return out


def weak_templates() -> set:
    """R10: templates the stills gate failed in at least 3 of their last 4+ looks across films (xedit/dlc.gate_stat,
    ~/.frontier/xedit_gate_stats.json) — not offered until XEDIT_GATE_STATS=0 or the record improves."""
    import os
    if os.environ.get("XEDIT_GATE_STATS", "1") == "0":
        return set()
    try:
        d = json.loads((Path.home() / ".frontier" / "xedit_gate_stats.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {k for k, v in d.items() if isinstance(v, list) and len(v) >= 4 and sum(v[-8:]) / len(v[-8:]) < 0.25}


_FLAT = {}


def flat_templates() -> dict:
    """{template id: why} — R8 (the lead on v7: DYATLOV, PRAVIK, 200 MW, PINNED PAST SCALE were words on a flat blue
    field; "text on flat colour is the worst"): a template whose library preview shows TEXT ON A FLAT GROUND (designed
    text with < 25 % picture) or an EMPTY frame in 2 of its 3 preview frames is a word card — not offered to the
    director. Judged once per preview (xedit/framegate.py; cached in xedit/library_flat.json by preview mtime).
    XEDIT_ALLOW_WORD_CARDS=1 offers them again."""
    import os
    if os.environ.get("XEDIT_ALLOW_WORD_CARDS") == "1":
        return {}
    prev = HERE / "library" / "previews"
    cf = HERE / "library_flat.json"
    try:
        cache = json.loads(cf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if _FLAT.get("n") == len(cache) and _FLAT.get("res") is not None and not _FLAT.get("dirty"):
        return _FLAT["res"]
    todo = []
    for f in sorted(prev.glob("*.jpg")):
        m = f.stat().st_mtime
        if (cache.get(f.stem) or {}).get("mtime") != m:
            todo.append((f, m))
    if todo:
        try:
            import tempfile
            from PIL import Image
            from xedit import framegate as FG
            with tempfile.TemporaryDirectory(prefix="flatlib_") as td:
                files, own = [], {}
                for f, m in todo:
                    with Image.open(f) as im:
                        if im.size != (1926, 390):
                            cache[f.stem] = {"mtime": m, "flat": False, "why": "no 3-frame strip"}
                            continue
                        for k, x in enumerate((0, 643, 1286)):
                            o = Path(td) / f"{f.stem}__{k}.jpg"
                            im.crop((x, 30, x + 640, 390)).save(o, quality=90)
                            files.append(o)
                            own[str(o)] = (f.stem, m)
                per = {}
                for o, v in FG.check_files(files):
                    per.setdefault(own[str(o)], []).append(v)
                for (stem, m), vs in per.items():
                    n_bad = sum(1 for v in vs if v["empty"] or v["text_on_flat"])
                    cache[stem] = {"mtime": m, "flat": n_bad >= 2,
                                   "why": "; ".join(FG.why(v) for v in vs if FG.why(v))[:200]}
            cf.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
        except Exception:                                        # noqa: BLE001 - the library as it is then
            return {}
    res = {k: v.get("why") or "flat" for k, v in cache.items() if v.get("flat")}
    _FLAT.update(n=len(cache), res=res, dirty=False)
    return res


_GATES = {}


def gate_failures() -> dict:
    """{template id: why} the template-level gate audit (frontier_refs/xedit/integration/tools/motion_audit.py: the
    example at its MAX duration, gates.scan's rules on a 0.5 s grid) still fails — written to xedit/library_gates.json."""
    f = HERE / "library_gates.json"
    try:
        st = f.stat().st_mtime
    except OSError:
        return {}
    if _GATES.get("mtime") != st:
        try:
            _GATES.update(mtime=st, fail=dict(json.loads(f.read_text(encoding="utf-8")).get("fail") or {}))
        except (OSError, ValueError):
            _GATES.update(mtime=st, fail={})
    return _GATES.get("fail") or {}


BLUEPRINT_MAP_PLACES = re.compile(r"\b(ukrain\w*|chernobyl|chornobyl|pripyat|prypiat|kyiv|kiev|belarus\w*|minsk|zhytomyr|"
                                  r"polesi\w*|crimea\w*|dnipro|kharkiv|odesa|odessa|lviv|donbas\w*|mariupol)\b", re.I)


CUTOUT_SLOTS = ("cutout_person", "cutout_object")
SCARCE_SLOTS = ("document",)                     # a real scan exists for few beats


def template_needs(tpl: dict) -> dict:
    """{slot type: how many REQUIRED slots of it} — what the template cannot do without."""
    out = {}
    for sdef in (tpl.get("slots") or {}).values():
        if sdef.get("required"):
            t = str(sdef.get("type") or "")
            out[t] = out.get(t, 0) + 1
    return out


def robust(tpl: dict) -> bool:
    """Works with ordinary assets: no required cut-out and no required document scan (Robin 10-15 run 4: every
    cut-out-heavy composition failed — crumpled jets, people cut by the photo's edge)."""
    need = template_needs(tpl)
    return not any(need.get(t) for t in CUTOUT_SLOTS + SCARCE_SLOTS)


_PB = {}


def playbook() -> tuple:
    """(playbook.json, _meta.json) of the library — R7: the library owner's beat -> ranked templates per LOOK GROUP,
    and per template its looks, cost_ms_per_frame and needs (cut-outs, plates, pages, $). ({}, {}) while missing."""
    out = []
    for name in ("playbook.json", "_meta.json"):
        f = HERE / "library" / name
        try:
            st = f.stat().st_mtime
        except OSError:
            out.append({})
            continue
        if (_PB.get(name) or (None,))[0] != st:
            try:
                _PB[name] = (st, json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                _PB[name] = (st, {})
        out.append(_PB[name][1] if isinstance(_PB[name][1], dict) else {})
    return tuple(out)


def look_group(pal: dict, tpls: dict) -> str:
    """The film's look group (playbook 'looks': flat-graphic, page, diorama ...) — the one most of its main family's
    templates carry in _meta.json."""
    _pb, meta = playbook()
    fam, cnt = pal.get("family"), {}
    for k in tpls:
        if k.split(".")[0] != fam:
            continue
        for g in (meta.get(k) or {}).get("looks") or []:
            cnt[g] = cnt.get(g, 0) + 1
    return max(cnt, key=cnt.get) if cnt else ""


def _needs_text(m: dict) -> str:
    """What a template must SOURCE before it can be drawn (never its slots: v7c's director read "needs: none" as "no
    slots to fill" and sent 9 compositions with their text slots empty)."""
    nd = (m or {}).get("needs") or {}
    parts = [f"{int(v)} {k}" for k, v in nd.items() if k != "usd" and v]
    return "nothing to search for" if not parts else "must find " + ", ".join(parts)


def beat_guide(pal: dict, tpls: dict) -> str:
    """The playbook's beats for this film's look group: beat (seconds) -> its templates, best first (only those in this
    film's library), and the render-time rules — '' without a playbook."""
    pb, meta = playbook()
    g = look_group(pal, tpls)
    if not pb or not g:
        return ""
    rows = [f"PLAYBOOK — advice only, for CHOOSING a template (the library's ranking for the '{g}' look; your JSON, the "
            f"'beat' field and every slot rule stay exactly as specified above). Beat -> its templates, best first; a "
            f"template twice in 90 s never:"]
    for beat, b in (pb.get("beats") or {}).items():
        ranked = [t for t in ((b.get("rank") or {}).get(g) or []) if t in tpls]
        if not ranked:
            continue
        d = b.get("dur") or []
        rows.append(f"- {beat}" + (f" ({float(d[0]):g}-{float(d[1]):g} s)" if len(d) == 2 else "") + ": "
                    + ", ".join(ranked) + (f" — {str(b.get('doc'))[:110]}" if b.get("doc") else ""))
    cost = [(float((meta.get(k) or {}).get("cost_ms_per_frame") or 0), k) for k in tpls if (meta.get(k) or {}).get(
        "cost_ms_per_frame")]
    if cost:
        cheap = [k for _c, k in sorted(cost)[:4]]
        rows.append(f"RENDER TIME: each template's render cost is its ms per frame (in its catalog line); a beat longer than "
                    f"5 s takes a cheap one ({', '.join(cheap)}); keep the costly ones (> 150 ms) for the hook and the "
                    f"turns. Prefer 'sourcing: nothing to search for' — no picture to find or wait for (its text slots are "
                    f"still required).")
    return "\n".join(rows) if len(rows) > 1 else ""


def _catalog_line(tid: str, tpl: dict) -> str:
    # R7: a slot's character limit and its doc (allowed names: "icon names ... block school ferris ...") are in the line
    # — v7c's director filled icon_row with "blast", "cover", "core" (nothing drawn) and labels past their limit
    mins = MIN_PICTURES.get(tid) or {}
    slots = ", ".join(f"{k}:{v.get('type')}{'!' if v.get('required') else ''}"
                      + (f"(>={max(int(v.get('min') or 1), mins.get(k, 0))} different)"
                         if v.get("multiple") and max(int(v.get("min") or 1), mins.get(k, 0)) > 1 else "")
                      + (f"(<={v['max']})" if v.get("max") else "")
                      + (f"[<={int(v['max_chars'])} chars]" if v.get("max_chars") else "")
                      + (f" <{str(v['doc'])[:90]}>" if v.get("doc") and v.get("required") and not v.get("kit") else "")
                      for k, v in (tpl.get("slots") or {}).items())
    opts = ", ".join(f"{k}={'/'.join(map(str, o.get('values') or []))}" for k, o in (tpl.get("options") or {}).items()
                     if o.get("values"))
    d = tpl.get("dur") or [2, 5]
    m = playbook()[1].get(tid) or {}
    extra = (f" | render ~{float(m['cost_ms_per_frame']):.0f} ms/frame, sourcing: {_needs_text(m)} (its slots above are "
             f"still filled as listed)" if m.get("cost_ms_per_frame") else "")
    return f"{tid} | {tpl.get('use_when', '')} | {d[0]:g}-{d[1]:g}s | {slots}" + (f" | options: {opts}" if opts else "") \
        + extra


def _rank_order(pal: dict, items: list) -> list:
    """[(id, tpl)] ranked templates of the playbook first (best rank over all beats), the rest after, by cost."""
    pb, meta = playbook()
    g = look_group(pal, dict(items))
    best = {}
    for b in (pb.get("beats") or {}).values():
        for i, t in enumerate((b.get("rank") or {}).get(g) or []):
            best[t] = min(best.get(t, 99), i)
    return sorted(items, key=lambda kt: (best.get(kt[0], 99), float((meta.get(kt[0]) or {}).get("cost_ms_per_frame")
                                                                     or 999)))


def _film_menu(pal: dict, items: list, n: int) -> list:
    """R11: the film's slice of the WHOLE library — round-robin over the families (the main one first in every round),
    inside a family the playbook's best-ranked templates (over every beat and look group) first with a per-title
    shuffle, so two films never get the same menu. The main family's own look group still leads the ranking."""
    if len(items) <= n:
        return _rank_order(pal, items)
    pb, _meta = playbook()
    best = {}
    for b in (pb.get("beats") or {}).values():
        for _g, lst in (b.get("rank") or {}).items():
            for i, t in enumerate(lst or []):
                best[t] = min(best.get(t, 99), i)
    seed = str(pal.get("_title") or pal.get("why") or pal.get("family") or "")
    rnd = lambda k: int(hashlib.md5(f"{k}|{seed}".encode()).hexdigest()[:6], 16) / float(0xFFFFFF)   # noqa: E731
    ranked = {k: i for i, (k, _t) in enumerate(_rank_order(pal, items))}
    fams = {}
    for kt in sorted(items, key=lambda kt: min(best.get(kt[0], 12), 12) + 6.0 * rnd(kt[0]) + 0.02 * ranked[kt[0]]):
        fams.setdefault(kt[0].split(".")[0], []).append(kt)
    main = [f for f in (pal.get("family"), *(pal.get("mix") or [])) if f in fams]
    order = main + sorted((f for f in fams if f not in main), key=rnd)
    if pal.get("modern"):                        # R11 MODERN: PAGES + META take two places in every round, the
        order = [f for f in main if f in ("pages", "meta")] + order          # dark-archival looks one template each
        for f in ARCHIVAL_LOOKS:
            if f in fams and f not in main:
                fams[f] = fams[f][:1]
    out = []
    while len(out) < n and any(fams[f] for f in order):
        for f in order:
            if fams[f] and len(out) < n:
                out.append(fams[f].pop(0))
    return out


def templates_menu(pal: dict, inventory: dict = None, robust_only: bool = False) -> str:
    """The library for this film: ROBUST templates first (they always work with real photos + text), cut-out templates
    only while the job holds a clean cut-out (the inventory says so) — and never in robust_only mode (a re-plan).
    R7: the playbook's beat guide for the film's look group on top, the templates in its rank order, each with its
    render cost and needs."""
    tpls = lib_templates(pal)
    weak = weak_templates()                                      # R10: the stills gate's own record across films —
    if weak:                                                     # not OFFERED (a plan that has one still finds it)
        tpls = {k: v for k, v in tpls.items() if k not in weak}
    try:                                                         # Robin 10-21/22: never text in a box — the BOXY
        from xedit import bible as BB                            # devices are offered by no menu, a cover minute's
        tpls = {k: v for k, v in tpls.items() if k not in BB.BOXY}   # or a film's without a bible included
    except Exception:                                            # noqa: BLE001
        pass
    if not tpls:
        return "(none yet for this style — use the skills below)"
    inv = inventory or {}
    clean = [n for n, r in (inv.get("people") or {}).items() if r.get("cutout")]
    used = pal.get("_used") or {}                                # R11: what this film already shows
    spent = {k for k, n in used.items() if n >= USE_MAX}
    if sum(used.get(k, 0) for k in STICKERS) >= STICKER_MAX:
        spent |= set(STICKERS)
    tpls = {k: v for k, v in tpls.items() if k not in spent} or tpls
    bmenu = [k for k in (pal.get("_bible_menu") or []) if k in tpls]
    if bmenu and os.environ.get("XEDIT_BIBLE", "1") != "0":     # EDITQ 10-21: the film's own menu (its bible)
        return _bible_menu_text(pal, {k: tpls[k] for k in bmenu}, inventory, robust_only)
    # R11: a device that needs the SAME print with the person retouched out ("photo_gone") exists for a documented
    # erasure only — 9 of 9 tries in 'Armáda…' failed; it is not offered (a plan naming it is still valid)
    tpls = {k: v for k, v in tpls.items()
            if not any(str(n).endswith("_gone") and (d or {}).get("required") for n, d in (v.get("slots") or {}).items())}
    rob = _film_menu(pal, [(k, t) for k, t in tpls.items() if robust(t)], MENU_ROBUST)
    have_ = {k for k, _t in rob}                                 # R11: the red-string boards are always on the menu
    for k in BOARDS:
        if k in tpls and k not in have_ and robust(tpls[k]) and sum(1 for b in BOARDS if b in have_) < 3:
            rob.append((k, tpls[k]))
            have_.add(k)
    cut = _film_menu(pal, [(k, t) for k, t in tpls.items() if not robust(t)], MENU_CUT)
    guide = beat_guide(pal, tpls)
    out = ["VARIETY (Robin 10-16): this film is cut like our X-EDIT showcase — one brand (its fonts and colours are "
           "applied to every template), MANY devices. Every composition uses a DIFFERENT template, ideally of another "
           "family than the one before (ROSTER, META, GALLERY, DOSSIER, INTEL, CASEFILE, COBRA, EMBER, GAMBIT, "
           "SHOWCASE...); a template at most twice per film; paper notes / typed facts on a photo at most twice per "
           "film. Pick the device whose 'use when' matches the beat: a person -> a portrait / dossier / polaroid device, "
           "two sides -> versus, a list -> wall / polaroid line / string board, a place -> place card / occluder dolly / "
           "map, a number -> counter, a quote -> serif quote / quote page, a turn -> glitch cut / portal / whip."]
    if used:
        out.append("ALREADY IN THIS FILM: " + ", ".join(f"{k} x{n}" for k, n in sorted(used.items(), key=lambda x: -x[1])))
    out.append("ROBUST (prefer these — they always work with the film's real photos and text):")
    out += [_catalog_line(k, t) for k, t in rob]
    # R11 SURPRISE: the replica sequences (x_*) are the film's signature moments — up to 4 of different families
    shown = {k for k, _t in rob} | {k for k, _t in cut}
    seed_ = str(pal.get("_title") or "")
    seq = sorted((kt for kt in tpls.items() if ".x_" in kt[0] and kt[0] not in shown and robust(kt[1])),
                 key=lambda kt: hashlib.md5(f"{kt[0]}|{seed_}".encode()).hexdigest())
    pick_, fams_ = [], set()
    for k, t in seq:
        f = k.split(".")[0]
        if f not in fams_ and len(pick_) < 4:
            pick_.append((k, t))
            fams_.add(f)
    if pick_:
        out.append("SIGNATURE SEQUENCES (for the 2-3 signature moments — hook, turn, climax):")
        out += [_catalog_line(k, t) for k, t in pick_]
    if cut and not robust_only:
        ok_cut = []
        for k, t in cut:
            need = template_needs(t)
            if need.get("cutout_person") and len(clean) < need["cutout_person"]:
                continue                                         # no clean cut-out of anyone: not offered
            if need.get("cutout_object"):
                continue                                         # an object cut-out is not known before sourcing (run
                #                                                  5a-3: 9 props asked, the AI budget gone, 3 comps lost)
            if need.get("document") and not inv.get("documents"):
                continue
            if need.get("document") and k.startswith("pages."):
                try:                                     # R11: a PAGES template only when a capture has its boxes
                    from xedit import social_pages as SP
                    if not SP.can_fill(k, inv.get("documents") or []):   # a different capture for every slot
                        continue
                except Exception:                        # noqa: BLE001
                    pass
            ok_cut.append((k, t))
        if ok_cut:
            out.append("CUT-OUT TEMPLATES (only with a clean cut-out: people listed as cut-out YES):")
            out += [_catalog_line(k, t) for k, t in ok_cut]
    if guide:                                   # R7: the playbook AFTER the catalog — advice, never the format
        out += ["", guide]
    return "\n".join(out)


def _bible_menu_text(pal: dict, tpls: dict, inventory: dict = None, robust_only: bool = False) -> str:
    """EDITQ 10-21: the film's menu = its bible's templates (grammar, alternates, motif, moments, bookend, a few
    others), in the bible's order — no round-robin over the whole library, no automatic boards (the motif is the
    board). Cut-out templates only with a clean cut-out, document templates only with a real document, as before."""
    inv = inventory or {}
    clean = [n for n, r in (inv.get("people") or {}).items() if r.get("cutout")]
    used = pal.get("_used") or {}
    out = ["THE FILM'S MENU — its edit language (see THE FILM'S EDIT LANGUAGE below): the grammar devices, their "
           "alternates, its motif, moments and bookend, and a few others. Use these templates (or a new design in the "
           "same brand); one brand everywhere — its fonts and colours are applied to every template."]
    if used:
        out.append("ALREADY IN THIS FILM: " + ", ".join(f"{k} x{n}" for k, n in sorted(used.items(), key=lambda x: -x[1])))
    rob = [(k, t) for k, t in tpls.items() if robust(t)]
    out.append("ROBUST (they always work with the film's real photos and text):")
    out += [_catalog_line(k, t) for k, t in rob]
    cut = []
    if not robust_only:
        for k, t in tpls.items():
            if robust(t):
                continue
            need = template_needs(t)
            if need.get("cutout_person") and len(clean) < need["cutout_person"]:
                continue
            if need.get("cutout_object"):
                continue
            if need.get("document") and not inv.get("documents"):
                continue
            if need.get("document") and k.startswith("pages."):
                try:
                    from xedit import social_pages as SP
                    if not SP.can_fill(k, inv.get("documents") or []):
                        continue
                except Exception:                                # noqa: BLE001
                    pass
            cut.append((k, t))
    if cut:
        out.append("CUT-OUT TEMPLATES (only with a clean cut-out: people listed as cut-out YES):")
        out += [_catalog_line(k, t) for k, t in cut]
    return "\n".join(out)


def inventory_text(inv: dict) -> str:
    if not inv:
        return "(not sourced yet)"
    rows = []
    for name, r in (inv.get("people") or {}).items():
        rows.append(f"- {name}: real photo {'YES' if r.get('photo') else 'NO'}, clean cut-out "
                    f"{'YES' if r.get('cutout') else 'NO'}" + (f" ({r['why']})" if r.get("why") else "")
                    + ("" if r.get("cutout") else " -> show this person as a whole photo (card / window / plate),"
                       " never as a cut-out" if r.get("photo") else " -> do not show this person"))
    docs = inv.get("documents") or []
    if docs:                                     # R11 MODERN: the real pages / posts captured for this film
        try:
            from xedit import social_pages as SP
            lines = SP.inventory_lines(docs)
        except Exception:                        # noqa: BLE001
            lines = "\n".join(f"{d.get('id')} {d.get('kind')} {d.get('url')}" for d in docs)
        rows.append("REAL PAGES AND POSTS (captured from the web for this film — a PAGES template's document slot, or a "
                    "META screen / photo slot, takes one as {\"kind\": \"doc\", \"page\": \"<id>\"}; put it on the words "
                    "it prints or is about):\n" + lines)
    return "\n".join(rows) or "(no named people)"


def thin_text(job: Path, words: list, a: int, b: int) -> str:
    """Word ranges whose narration window has no real clip and at most one real still (youtube/needs.json windows +
    clips.json + real_stills.json): where the timeline would hold a still for many seconds."""
    try:
        needs = json.loads((Path(job) / "youtube" / "needs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "(unknown)"
    if bank_wait(job) and not (Path(job) / "youtube" / "clips.json").exists():
        # e5 (XEDIT_EARLY_AT=bank): planned while the footage is cut — every stretch would read "no clip"; the
        # stretches with nothing to show get their own compositions once it is in (dlc.finish_pending -> top_up)
        return "(not known yet: the footage is still being cut)"
    try:
        clips = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        clips = []
    try:
        stills = json.loads((Path(job) / "real_stills.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stills = []
    out = []
    for i, n in enumerate(needs if isinstance(needs, list) else []):
        if not isinstance(n, dict):
            continue
        t0 = float(n.get("t") or 0)
        t1 = t0 + float(n.get("dur") or 0)
        if t1 - t0 < 3.0:
            continue
        has_clip = any(t0 - 0.5 <= float(c.get("t") or -9) < t1 for c in clips if isinstance(c, dict))
        n_st = sum(1 for r in stills if isinstance(r, dict) and int(r.get("w", -1)) == int(n.get("w", i)))
        if has_clip or n_st > 1:
            continue
        ws = [k for k in range(a, b) if t0 <= float(words[k]["s"]) < t1]
        if ws:
            out.append(f"w{ws[0]}-w{ws[-1]} ({t1 - t0:.0f} s, {n_st} still)")
    return ", ".join(out) or "(none)"


def library_heavy(pal: dict) -> bool:
    """Template-only mode (Frontier 6: the director picks template ids + fills slots) once the library is big."""
    return len(lib_templates(pal)) >= 10


def lib_brand(brand: dict) -> dict:
    """xedit/brand.py's kit in the library's keys."""
    if not brand:
        return {}
    return {"display_font": brand.get("display"), "text_font": brand.get("text"), "ink": brand.get("ink"),
            "accent": brand.get("accent"), "accent2": brand.get("accent2"), "ground": brand.get("ground")}


def _validate_template(comp: dict, ctx: dict) -> tuple:
    words, pal, k = ctx["words"], ctx["pal"], ctx["k"]
    tpls = lib_templates(pal)
    tid = str(comp.get("template") or "")
    tpl = tpls.get(tid)
    if not tpl:
        return None, [f"composition {k}: template {tid!r} is not in this film's library"]
    probs = []
    try:
        w0, w1 = int(comp.get("w0")), int(comp.get("w1"))
    except (TypeError, ValueError):
        return None, [f"composition {k}: w0/w1 must be word indices"]
    lo, hi = ctx["range"]
    if not (lo <= w0 <= w1 < hi):
        return None, [f"composition {k}: w{w0}-w{w1} is outside this part (w{lo}-w{hi - 1})"]
    dmin, dmax = (list(tpl.get("dur") or [2.0, 6.0]) + [6.0])[:2]
    if ".x_" not in tid:                            # R8: nothing on screen longer than 5 s — a replica SEQUENCE
        dmax = min(float(dmax), 5.0)                # (x_*: its own cuts every 1-3 s) runs its designed length (R10)
    dmin = min(float(dmin), dmax)
    t0 = max(0.0, _onset(words, w0) - LEAD)
    while w1 > w0 and _end(words, w1) + TAIL - t0 > dmax:
        w1 -= 1
    while _end(words, w1) + TAIL - t0 < dmin and w1 + 1 < hi:
        w1 += 1
    t1 = min(ctx["total"], _end(words, w1) + TAIL)
    fatal = False
    for b0, b1, why in ctx["blocked"]:
        if t0 < b1 + 0.2 and b0 < t1 + 0.2:
            probs.append(f"composition {k} (w{w0}-w{w1}) overlaps {why} on screen at {b0:.1f}-{b1:.1f} s")
            fatal = True
            break
    assets = comp.get("assets") if isinstance(comp.get("assets"), dict) else {}
    slots = comp.get("slots") if isinstance(comp.get("slots"), dict) else {}
    clean_assets, used = {}, set()
    for name, sdef in (tpl.get("slots") or {}).items():
        typ = str(sdef.get("type") or "")
        v = slots.get(name)
        if v in (None, "", []):
            if sdef.get("required"):
                probs.append(f"composition {k} {tid}: slot {name!r} ({typ}) is required")
                fatal = True
            continue
        if typ in SLOT_ASSET:
            ids = v if isinstance(v, list) else [v]
            for aid in ids:
                req = assets.get(aid) if isinstance(aid, str) else None
                want = SLOT_ASSET[typ]
                if not isinstance(req, dict) or str(req.get("kind")) not in P.ASSET_KINDS:
                    probs.append(f"composition {k} {tid}: slot {name!r} needs an asset id declared in assets")
                    fatal = fatal or bool(sdef.get("required"))
                    continue
                if want == "photo" and req["kind"] in ("person", "face") and req.get("name"):
                    # R8 (person = real face): a person in a PHOTO slot is that person's verified whole photograph
                    # (photofx: named in its caption) — v7 lost every person intro to "needs a photo asset, 'pravik'
                    # is a person" and showed the name as a word card instead
                    req = {"kind": "photo", "name": req["name"], "query": req.get("query") or req["name"],
                           "era": req.get("era") or ""}
                    assets[aid] = req
                if req["kind"] != want and not ({req["kind"], want} <= {"person", "face"}) and \
                        not (want == "photo" and req["kind"] in ("place", "doc")) and \
                        not (want == "place" and req["kind"] == "photo"):
                    probs.append(f"composition {k} {tid}: slot {name!r} needs a {want} asset, {aid!r} is a {req['kind']}")
                    continue
                if req["kind"] in ("person", "face") and unspoken(req.get("name"), ctx["spoken"]) and \
                        str(req.get("name") or "").strip().lower() not in (ctx.get("people") or ()):
                    # R10: the inventory's people ARE the narration's (sourced from it); "Kim Jong-un" in an asset is
                    # the narrator's "Kim Čong-un" — a transliteration, not an invented person
                    probs.append(f"composition {k}: person asset {aid!r} ({req.get('name')}) is not named in the narration")
                    continue
                clean_assets[aid] = {x: req[x] for x in ("kind", "name", "query", "era", "footage", "describe", "real", "page")
                                     if req.get(x) not in (None, "")}
                used.add(aid)
        elif typ in TEXT_SLOTS:
            for txt in _texts(v if not isinstance(v, dict) else [v.get("text") or v.get("name") or ""]):
                bad = unspoken(txt, ctx["spoken"])
                if bad:
                    probs.append(f"composition {k} {tid}: slot {name!r} text {txt!r} has words the narration never says: "
                                 f"{', '.join(bad[:5])}")
                elif typ == "date":
                    # a date on screen is the date of THESE words (run 5b-3: "October 14, 1962" on Kennedy's intro,
                    # which the narration puts two days later) — spoken within the composition or just before it
                    near = {str(t_).lower() for i in range(max(0, w0 - 14), min(len(words), w1 + 1))
                            for t_ in tokens(str(words[i]["w"]))}
                    miss = [t_ for t_ in tokens(txt) if t_ not in near and NUM_WORDS.get(t_, t_) not in near
                            and t_ not in STOP_OK]
                    if miss:
                        probs.append(f"composition {k} {tid}: slot {name!r} date {txt!r} is not spoken at these words "
                                     f"(w{max(0, w0 - 14)}-w{w1}) — show the date these words are about, or none")
                        fatal = fatal or bool(sdef.get("required"))
    norm = {"k": k, "beat": str(comp.get("beat") or tid.split(".")[-1])[:30], "why": str(comp.get("why") or "")[:160],
            "w0": w0, "w1": w1, "t0": round(t0, 3), "t1": round(t1, 3), "family": tpl.get("family"), "template": tid,
            "slots": slots, "options": comp.get("options") if isinstance(comp.get("options"), dict) else {},
            "assets": clean_assets, "nodes": [{"skill": f"template:{tid}", "w": w0}], "fatal": fatal,
            "line": " ".join(str(words[i]["w"]) for i in range(w0, min(len(words), w1 + 1)))}
    return norm, probs


def template_slots(comp: dict) -> dict:
    """The comp's slots with every asset id replaced by its resolved file (what expand.py takes)."""
    recs = comp.get("recs") or {}
    out = {}
    for name, v in (comp.get("slots") or {}).items():
        if isinstance(v, str) and v in recs:
            out[name] = recs[v]["src"]
        elif isinstance(v, list) and v and all(isinstance(x, str) and x in recs for x in v):
            out[name] = [recs[x]["src"] for x in v]
        else:
            out[name] = v
    return out


MIN_PICTURES = {"roster.versus_split": {"left": 2, "right": 2}}   # R11: a camp is 2-3 prints (the r13 look), never 1
BACKDROP_SLOT = re.compile(r"plate|backdrop|blur|bg|ground|board|wall|desk|slate|cork|place", re.I)


def picture_problems(comp: dict) -> list:
    """R11 (Robin 10-16, 'Armáda…': a versus with the SAME Kim photo on both sides, small in a black field): one picture
    once per composition, and the picture counts a template needs to read as designed (MIN_PICTURES)."""
    if not comp.get("template"):
        return []
    sl = template_slots(comp)
    seen, out = {}, []
    for name, v in sl.items():
        if BACKDROP_SLOT.search(str(name)):
            continue                     # a blurred plate / backdrop may be the shown photo again (meta's counter)
        for f in (v if isinstance(v, list) else [v]):
            if isinstance(f, str) and "/" in f and Path(f).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                key = Path(f).resolve().as_posix()
                if key in seen and seen[key] != name or (key in seen and isinstance(v, list) and v.count(f) > 1):
                    out.append(f"the same picture is in slot {seen[key]!r} and {name!r} — every slot its own picture")
                seen.setdefault(key, name)
    for name, n in (MIN_PICTURES.get(str(comp["template"])) or {}).items():
        v = sl.get(name)
        got = len({x for x in v}) if isinstance(v, list) else (1 if v else 0)
        if got < n:
            out.append(f"slot {name!r} holds {got} picture(s), this device needs {n} different ones")
    return [f"composition {comp.get('k')} {comp['template']}: {p}" for p in out[:3]]


def _pictures_ok(comp: dict, log, probs: list = None) -> bool:
    pp = picture_problems(comp)
    if pp:
        log(f"  xedit director: composition {comp.get('k')} ({comp.get('template')}) dropped — {pp[0][:160]}")
        if probs is not None:
            probs += pp
    return not pp


def name_problems(k, nodes: list, assets: dict) -> list:
    """10-22 Armáda: 'Kim / Jo-čong' cascaded over Kim Jong-un's cut-out ("beside him stands Kim Jo-čong") — the name a
    composition types belongs to a person it SHOWS: with person / face pictures among its assets, a typed name that is
    none of them (transliterations matched) is a problem the repair is told about."""
    from xedit import assets as A
    shown = [str(a.get("name") or "").strip() for a in (assets or {}).values()
             if isinstance(a, dict) and a.get("kind") in ("person", "face") and str(a.get("name") or "").strip()]
    if not shown:
        return []
    out = []
    for n in nodes or []:
        if n.get("skill") not in NAME_TEXT or n.get("_bad"):
            continue
        typed = " ".join(str(x) for x in n["lines"]) if isinstance(n.get("lines"), list) else str(n.get("name") or "")
        if typed.strip() and not any(A.same_person(typed, s_) for s_ in shown):
            out.append(f"composition {k}: the name {typed.strip()!r} is typed over a picture of {', '.join(shown)} — "
                       f"show that person's own picture (a person asset named {typed.strip()!r}) or type the name of "
                       f"the person shown")
            n["_bad"] = True
    return out


def template_problems(comp: dict) -> list:
    LX = _lib()
    if LX is None or not comp.get("template"):
        return []
    try:
        return [f"composition {comp['k']} {comp['template']}: {p}" for p in
                LX.check_slots(comp["template"], template_slots(comp), options=comp.get("options") or {})]
    except Exception as e:                                       # noqa: BLE001
        return [f"composition {comp['k']} {comp['template']}: {str(e)[:160]}"]


def _template_form(comp: dict, pal: dict) -> dict:
    """A template written the skill way -> the template form. Run 5a's re-plans came back as
    {"nodes": [{"skill": "cobra.iris_flashback", "photo": "pilot_photo", "date": "..."}]} and as
    {"template": "cobra.iris_flashback", "nodes": [{"photo": ..., "date": ...}]} — both read as a skill outside the
    palette / missing required slots, so a failed composition got NOTHING instead of the next-best template."""
    if not isinstance(comp, dict):
        return comp
    tpls = lib_templates(pal)
    if not tpls:
        return comp
    nodes = [n for n in (comp.get("nodes") or []) if isinstance(n, dict)]
    tid = str(comp.get("template") or "")
    tid = tid[len("template:"):] if tid.startswith("template:") else tid
    if not tid:
        for n in nodes:
            s_ = str(n.get("template") or n.get("skill") or "")
            s_ = s_[len("template:"):] if s_.startswith("template:") else s_
            if s_ in tpls:
                tid = s_
                break
    if tid not in tpls:
        return comp
    tpl = tpls[tid]
    c = dict(comp)
    c["template"] = tid
    slots = dict(c["slots"]) if isinstance(c.get("slots"), dict) else {}
    opts = dict(c["options"]) if isinstance(c.get("options"), dict) else {}
    names = list((tpl.get("slots") or {}).keys())
    onames = list((tpl.get("options") or {}).keys()) if isinstance(tpl.get("options"), dict) else []
    for src in nodes + [{k: v for k, v in comp.items() if k not in ("template", "beat", "w0", "w1", "assets",
                                                                     "options", "slots", "nodes", "why")}]:
        for name in names:
            if slots.get(name) in (None, "", []) and src.get(name) not in (None, "", []):
                slots[name] = src[name]
        for name in onames:
            if name not in opts and src.get(name) not in (None, "", []):
                opts[name] = src[name]
    c["slots"], c["options"] = slots, opts
    return c


def validate(comp: dict, ctx: dict) -> tuple:
    comp = _template_form(comp, ctx.get("pal") or {})
    if isinstance(comp, dict) and comp.get("template"):
        return _validate_template(comp, ctx)
    """(normalised composition or None, [problems]). Small things are fixed here (unknown params dropped, a world's
    word moved onto w0, a too-long span trimmed); what needs judgement is a problem for the repair."""
    words, pal, k = ctx["words"], ctx["pal"], ctx["k"]
    probs = []
    if not isinstance(comp, dict):
        return None, [f"composition {k}: not an object"]
    try:
        w0, w1 = int(comp.get("w0")), int(comp.get("w1"))
    except (TypeError, ValueError):
        return None, [f"composition {k}: w0/w1 must be word indices"]
    lo, hi = ctx["range"]
    if not (lo <= w0 <= w1 < hi):
        return None, [f"composition {k}: w{w0}-w{w1} is outside this part (w{lo}-w{hi - 1})"]
    t0 = max(0.0, _onset(words, w0) - LEAD)
    n_ev = len([n for n in (comp.get("nodes") or []) if isinstance(n, dict) and n.get("skill")])
    max_dur = MAX_DUR if n_ev >= 3 else SHORT_MAX       # Robin 10-15: <= 4.5 s unless it carries >= 3 events
    while w1 > w0 and _end(words, w1) + TAIL - t0 > max_dur:
        w1 -= 1
    while _end(words, w1) + TAIL - t0 < MIN_DUR and w1 + 1 < hi:
        w1 += 1
    t1 = min(ctx["total"], _end(words, w1) + TAIL)
    for b0, b1, why in sorted(ctx["blocked"]):                    # a tail that runs into another scene is trimmed
        if t0 + MIN_DUR < b0 - 0.2 < t1 + 0.2:
            while w1 > w0 and _end(words, w1) + TAIL > b0 - 0.25:
                w1 -= 1
            t1 = min(ctx["total"], _end(words, w1) + TAIL, b0 - 0.25)
    fatal = False
    if t1 - t0 < MIN_DUR - 0.05:
        probs.append(f"composition {k}: only {t1 - t0:.1f} s long (needs {MIN_DUR}-{MAX_DUR} s)")
        fatal = True
    for b0, b1, why in ctx["blocked"]:
        if t0 < b1 + 0.2 and b0 < t1 + 0.2:
            probs.append(f"composition {k} (w{w0}-w{w1}, {t0:.1f}-{t1:.1f} s) overlaps {why} on screen at "
                         f"{b0:.1f}-{b1:.1f} s — move it to other words or drop it")
            fatal = True
            break
    assets = comp.get("assets") if isinstance(comp.get("assets"), dict) else {}
    clean_assets = {}
    for aid, req in assets.items():
        if not isinstance(req, dict) or str(req.get("kind") or "") not in P.ASSET_KINDS:
            probs.append(f"composition {k}: asset {aid!r} needs a kind of {', '.join(P.ASSET_KINDS)}")
            continue
        if req["kind"] in ("person", "face") and not str(req.get("name") or "").strip():
            probs.append(f"composition {k}: person asset {aid!r} needs the person's full name")
            continue
        if req["kind"] in ("person", "face") and unspoken(req.get("name"), ctx["spoken"]):
            probs.append(f"composition {k}: person asset {aid!r} ({req.get('name')}) is not named in the narration")
            continue
        if req["kind"] != "person" and req["kind"] != "face" and not (req.get("query") or req.get("footage")):
            probs.append(f"composition {k}: asset {aid!r} needs a query")
            continue
        clean_assets[str(aid)] = {x: req[x] for x in ("kind", "name", "query", "era", "footage", "describe", "real", "page")
                                  if req.get(x) not in (None, "")}
    nodes = comp.get("nodes") if isinstance(comp.get("nodes"), list) else []
    fams = P.available()
    allowed = set(pal.get("skills") or []) | set(pal.get("mix_skills") or [])
    try:                                                         # R11: the custom designs' wider palette
        _own, _mix, _ms = custom_palette(pal)
        allowed |= set(_own) | set(_ms)
    except Exception:                                            # noqa: BLE001
        pass
    out_nodes, fam_of_world = [], ""
    for j, n in enumerate(nodes[:8]):
        if not isinstance(n, dict) or not n.get("skill"):
            probs.append(f"composition {k} node {j}: not a {{skill, w}} node")
            continue
        sk = str(n["skill"])
        fam = P.family_of(sk)
        c = P.contract(sk, fam)
        if not c or sk not in allowed:
            probs.append(f"composition {k} node {j}: skill {sk!r} is not in this film's palette")
            continue
        try:
            w = int(n.get("w", w0))
        except (TypeError, ValueError):
            w = w0
        if not w0 <= w <= w1:
            probs.append(f"composition {k} node {j} {sk}: w{w} is outside w{w0}-w{w1}")
            w = min(max(w, w0), w1)
        reg = (P._registry().get(sk) or {}).get("params") or {}
        n = dict(n)
        for path in (c.get("assets") or {}):                    # "a": "id" for a.face / "next": "id" for next.plate
            top, _, sub = path.partition(".")
            if sub and isinstance(n.get(top), str) and isinstance(reg.get(top), (dict, type(None))):
                n[top] = {sub: n[top]}
            elif sub and isinstance(n.get(top), list) and isinstance(reg.get(top), list):
                n[top] = [{sub: x} if isinstance(x, str) else x for x in n[top]]
        clean = {"skill": sk, "w": w}
        n_probs = len(probs)
        for p_, v in n.items():
            if p_ in ("skill", "w") or p_ not in (c.get("allow") or []):
                continue
            if p_ in reg and not _type_ok(v, reg[p_]) and not any(a.split(".")[0] == p_ for a in c.get("assets") or {}):
                probs.append(f"composition {k} node {j} {sk}: {p_} should be like {json.dumps(reg[p_])[:60]}")
                continue
            if p_ == "grade" and v not in GRADES:
                v = None
            clean[p_] = v
        for q, tp in enumerate(c.get("text") or []):             # a skill's default text never reaches the screen
            top = tp.split(".")[0]
            if clean.get(top) in (None, "", []):
                if q == 0:
                    probs.append(f"composition {k} node {j} {sk}: needs its {top} (spoken words)")
                    clean["_bad"] = True
                else:
                    d0 = reg.get(top)
                    clean[top] = [] if isinstance(d0, list) else ""
        for tp in c.get("text") or []:
            v = clean.get(tp.split(".")[0])
            for s in _texts(v):
                bad = unspoken(s, ctx["spoken"])
                if bad:
                    probs.append(f"composition {k} node {j} {sk}: on-screen text {s!r} has words the narration never "
                                 f"says: {', '.join(bad[:5])}")
                if c.get("words") and len(s.split()) > int(c["words"]) + (1 if sk == "doc_strips_float" else 0):
                    probs.append(f"composition {k} node {j} {sk}: {s!r} is longer than {c['words']} words")
        bad_sem = _semantic(sk, clean)
        if bad_sem:
            probs.append(f"composition {k} node {j} {sk}: {bad_sem}")
            clean["_bad"] = True
        for path, aid, kind in _asset_refs(clean, c):
            have = clean_assets.get(aid)
            if not have:
                probs.append(f"composition {k} node {j} {sk}: {path}={aid!r} is not declared in the assets")
            elif have["kind"] != kind and not ({have["kind"], kind} <= {"person", "face"}) and \
                    not (kind == "photo" and have["kind"] in ("place", "doc")) and \
                    not (kind == "place" and have["kind"] == "photo"):
                probs.append(f"composition {k} node {j} {sk}: {path} needs a {kind} asset, {aid!r} is a {have['kind']}")
        if c["role"] == "world" and not fam_of_world:
            fam_of_world = fam
        if len(probs) > n_probs:
            clean["_bad"] = True
        out_nodes.append(clean)
    out_nodes.sort(key=lambda x: x["w"])
    worlds = [n for n in out_nodes if P.contract(n["skill"])["role"] == "world"]
    if not worlds:
        probs.append(f"composition {k}: no WORLD skill — every composition starts with one on w{w0}")
        fatal = True
    else:
        first = out_nodes.index(worlds[0])
        if first > 0:
            pre = out_nodes[:first]
            if any(P.contract(n["skill"])["role"] == "transition" for n in pre):
                probs.append(f"composition {k}: a transition comes before the first world")
                for n in pre:
                    if P.contract(n["skill"])["role"] == "transition":
                        n["_bad"] = True
            for n in pre:
                n["w"] = max(n["w"], worlds[0]["w"])
        worlds[0]["w"] = w0
        out_nodes.sort(key=lambda x: (x["w"], 0 if P.contract(x["skill"])["role"] == "world" else 1))
        fam_of_world = P.family_of(worlds[0]["skill"])
        has_subject = False
        for n in out_nodes:
            c = P.contract(n["skill"])
            if P.family_of(n["skill"]) != fam_of_world:
                probs.append(f"composition {k}: {n['skill']} is not of the {fam_of_world} family of its world")
                n["_bad"] = True
            if c["role"] == "world":
                has_subject = bool(n.get("subject") or n.get("person") or n.get("people") or n.get("left"))
            if c.get("needs_subject") and not has_subject:
                probs.append(f"composition {k}: {n['skill']} needs a person in the world before it")
                n["_bad"] = True
            if n["skill"] in ("swap_wipe", "rise_in_subject"):
                has_subject = True
    # an event at least every ~1.2 s (a world skill carries its own arrivals for ~1.5 s): long empty stretches go back
    ev_t = sorted({_onset(words, n["w"]) - LEAD for n in out_nodes} | {t1})
    gaps = [b - a for a, b in zip(ev_t, ev_t[1:])]
    if out_nodes and gaps and max(gaps) > EVENT_GAP + 1.3:
        probs.append(f"composition {k}: {max(gaps):.1f} s without a new event — add a node (label, name, date, wipe, "
                     f"arrival) every ~1.2 s or end the composition sooner")
    # a cut transition (blur/smear/tear) only exists between two posters: without a world after it, it goes
    for i_, n in enumerate(out_nodes):
        if n["skill"] in CUT_TRANSITIONS and not any(P.contract(x["skill"]).get("role") == "world"
                                                      for x in out_nodes[i_ + 1:]):
            n["_bad"] = n["_drop"] = True
    out_nodes = [n for n in out_nodes if not n.get("_drop")]
    # one text treatment at a time: texts live until the next WORLD (COBRA's type/name stay on screen), so a world
    # carries at most one big text (title / strips / caption), one name stack, one small tag — never a big text and
    # a name together (they collide: the 10-15 test sheet had a title over the name)
    seg = {}
    for n in out_nodes:
        sk = n["skill"]
        if P.contract(sk).get("role") == "world":
            seg = {x: True for x in WORLD_TEXT.get(sk, ())}     # a poster that carries its own title/name
            continue
        kind = "big" if sk in BIG_TEXT else "name" if sk in NAME_TEXT else "small" if sk in SMALL_TEXT else ""
        if not kind:
            continue
        if seg.get(kind) or (kind == "big" and seg.get("name")) or (kind == "name" and seg.get("big")):
            probs.append(f"composition {k}: {sk} would sit on top of another text of the same world — one title "
                         f"OR one name (+ one date tag) per world; give it its own composition or drop it")
            n["_bad"] = True
            continue
        seg[kind] = True
    if len(out_nodes) > 6:
        out_nodes = out_nodes[:6]
    used = {aid for n in out_nodes for _, aid, _ in _asset_refs(n, P.contract(n["skill"]))}
    probs += name_problems(k, out_nodes, {a: r for a, r in clean_assets.items() if a in used})
    norm = {"k": k, "beat": str(comp.get("beat") or "")[:30], "why": str(comp.get("why") or "")[:160],
            "w0": w0, "w1": w1, "t0": round(t0, 3), "t1": round(t1, 3), "family": fam_of_world or pal.get("family"),
            "assets": {a: r for a, r in clean_assets.items() if a in used}, "nodes": out_nodes, "fatal": fatal,
            "line": " ".join(str(words[i]["w"]) for i in range(w0, min(len(words), w1 + 1)))}
    return norm, probs


def _no_overlap(comps: list, log, gap: float = 1.0) -> list:
    keep = []
    for c in sorted(comps, key=lambda c: c["t0"]):
        if keep and gap <= 0 and keep[-1]["t1"] > c["t0"] >= keep[-1]["t0"] + MIN_DUR:
            keep[-1]["t1"] = c["t0"]                             # back to back (full-look): the earlier one ends here
            continue_ok = True
        else:
            continue_ok = False
        if keep and not continue_ok and c["t0"] < keep[-1]["t1"] + gap:
            log(f"  xedit director: composition at {c['t0']:.1f}s dropped — it touches the one at {keep[-1]['t0']:.1f}s")
            continue
        keep.append(c)
    return keep


# ── assets for the compositions ────────────────────────────────────────────────────────────────────────────────────
# e5 10-24 (XEDIT_EARLY_AT=bank, xedit.dlc.bank_begin): the plan is made BESIDE the footage step. No template or skill
# needs footage (tonight: 24 templates + 10 skills, none with a footage slot) — only the picture finder answers some
# requests from the film's own footage first (assets.resolve: an unnamed photo / a place from the job's pool, a
# "footage" plate, every composition's _footage fallback plate). While the bank phase runs (assets.bank_phase) those
# requests are NOT sourced: they take a STAND-IN (a grey file, rec "bank_wait") so the director's checks, repairs and
# variety run exactly as with the picture there, and the composition lists them in c["bank_wait"]. Once the footage is
# in, dlc.finish_pending sources them for real (resolve_assets(only=...)) and runs the checks that drop a composition
# (_drop_unresolved / _pictures_ok / template_problems / _ai_only) on what came back. People, named photos, documents,
# props and pages are sourced now. A stand-in is never drawn (dlc.render skips a composition still waiting).
def footage_first(req: dict, family: str = "") -> bool:
    """e5: True for a request assets.resolve answers from the film's own footage / job pool before anything else."""
    kind = str((req or {}).get("kind") or "").lower()
    if (req or {}).get("page"):
        return False
    if req.get("footage") or req.get("only_footage"):
        return True
    if kind == "photo":
        return not req.get("name") or bool(req.get("query_only"))
    if kind == "place":
        return not (str(family or "") == "ember" and not req.get("real"))      # EMBER paints its sets
    return False


def bank_wait(job) -> bool:
    """e5: the job's picture bank is being sourced beside the footage step (never with the switch off)."""
    try:
        from xedit import assets as A
        return A.in_bank(job)
    except Exception:                                            # noqa: BLE001
        return False


def _standin(job, c: dict, aid: str, req: dict) -> dict:
    """e5: a grey stand-in file for a request that waits for the footage (one per composition and id, so the
    director's checks see as many different pictures as the composition will get)."""
    key = hashlib.sha1(json.dumps([round(float(c.get("t0") or 0), 3), aid, req], sort_keys=True,
                                  default=str).encode("utf-8")).hexdigest()[:14]
    d = Path(job) / "xedit" / "assets" / "_bank"
    f = d / f"wait_{key}.jpg"
    if not f.exists():
        d.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        tmp = f.with_name(f.name + ".tmp.jpg")
        Image.new("RGB", (1920, 1080), (96, 96, 96)).save(tmp, quality=60)
        tmp.replace(f)
    kind = str(req.get("kind") or "place") if not req.get("only_footage") else "place"
    return {"src": str(f), "kind": kind, "w": 1920, "h": 1080, "person": False, "old": False, "source": "bank wait",
            "url": "", "credit": "", "req": dict(req), "bank_wait": True}


def _wait_for(c: dict, aid: str) -> None:
    lst = c.setdefault("bank_wait", [])
    if aid not in lst:
        lst.append(aid)


def resolve_assets(engine, job: Path, comps: list, look: dict, log, cold: bool = False, only: dict = None,
                   workers: int = None) -> list:
    """Resolve every declared asset (assets.py, cached per job); comp["recs"] = {id: record}; returns problems.
    cold: the cold open's own (assets.cold_open — d3: XEDIT_CEILING's 60-% rule spares it).
    e5 (XEDIT_EARLY_AT=bank): during the bank phase the footage-first requests and the fallback plate take stand-ins;
    only = {id(comp): [asset ids]} sources just those (and the plates still missing) — the bank's footage pass;
    workers: side by side (default 4 plates / 3 requests, as before)."""
    from concurrent.futures import ThreadPoolExecutor
    from xedit import assets as A
    people = sorted({r.get("name") for c in comps for r in c["assets"].values() if r.get("kind") in ("person", "face")
                     and r.get("name")})
    wait = only is None and bank_wait(job)                      # e5: the footage step is still running
    todo = []
    for c in comps:
        c.setdefault("recs", {})
        for aid, req in c["assets"].items():
            if only is not None and aid not in (only.get(id(c)) or ()):
                continue
            if wait and aid not in c["recs"] and footage_first(req, c.get("family")):
                c["recs"][aid] = _standin(job, c, aid, req)
                _wait_for(c, aid)
                continue
            if aid not in c["recs"]:
                todo.append((c, aid, req))

    def one(item):
        c, aid, req = item
        with A.cold_open(cold):                                  # per pool thread
            return item, A.resolve(engine, job, req, c["family"], look, at=c["t0"], log=log, people=people)

    def footage(c):                                              # a frame of the film's own footage: the fallback plate
        return c, A.resolve(engine, job, {"kind": "place", "only_footage": True, "query": f"footage at {c['t0']:.1f}s",
                                          "line": c.get("line") or c.get("why") or c.get("beat")},
                            c["family"], look, at=c["t0"] + 0.5, log=lambda *_: None)

    probs = []
    if wait:                                                     # e5: the plate waits for the footage too
        for c in comps:
            if "_footage" not in c["recs"]:
                c["recs"]["_footage"] = _standin(job, c, "_footage", {"kind": "place", "only_footage": True})
                _wait_for(c, "_footage")
    else:
        # R11: every family gets the footage plate; 10-22 (Robin "hlavní je rychlost"): looked up side by side (each one
        # is a vision look of its frame), not one composition after another — the hand-outs are atomic (assets._claim)
        with ThreadPoolExecutor(max_workers=workers or 4) as ex:
            for c, fr in ex.map(footage, [c for c in comps if "_footage" not in c["recs"]]):
                if fr:
                    c["recs"]["_footage"] = fr
    with ThreadPoolExecutor(max_workers=workers or 3) as ex:
        for (c, aid, req), rec in ex.map(one, todo):
            if rec:
                c["recs"][aid] = rec
            else:
                db = A._db(job).get(A._key(req, c["family"])) or {}
                probs.append(f"composition {c['k']}: asset {aid!r} ({req.get('kind')} "
                             f"{req.get('name') or req.get('query')!r}) could not be found — "
                             f"{str(db.get('error') or 'no usable picture')[:120]}")
    # R5 NO REPEATS: one person's asset is sourced once per film, so two compositions of the same person showed the
    # same photograph (Cuba v5: JFK's cut-out at 15 s and again at 23 s). A later composition takes ANOTHER verified
    # photograph of them (alt sourcing, the earlier ones excluded); none -> the asset is reported and repaired.
    seen = {}
    for c in (sorted(comps, key=lambda c: float(c.get("t0") or 0)) if only is None else []):   # e5: people were done
        for aid, rec in list((c.get("recs") or {}).items()):
            if not isinstance(rec, dict) or rec.get("kind") not in ("person", "face"):
                continue
            name = str(((rec.get("req") or {}).get("name")) or (c["assets"].get(aid) or {}).get("name") or "").lower()
            orig = str(rec.get("orig") or rec.get("src") or "")
            if not name or not orig:
                continue
            if name not in seen:
                seen[name] = [orig]
                continue
            from xedit import stills as _st          # the same photograph downloaded twice (two families, two
            if not any(_st.same_pic(orig, x) for x in seen[name]):    # folders: v5b's JFK at 15 s and 23 s)
                seen[name].append(orig)
                continue
            req = dict(c["assets"].get(aid) or rec.get("req") or {}, alt=len(seen[name]), exclude=list(seen[name]))
            with A.cold_open(cold):
                alt = A.resolve(engine, job, req, c["family"], look, at=c["t0"], log=log, people=people)
            if alt and not any(_st.same_pic(str(alt.get("orig") or alt.get("src")), x) for x in seen[name]):
                c["recs"][aid] = alt
                seen[name].append(str(alt.get("orig") or alt.get("src")))
                log(f"  xedit assets: composition {c['k']} shows another photograph of {name.title()} "
                    f"(the film already shows {Path(orig).name})")
            else:
                c["recs"].pop(aid, None)
                probs.append(f"composition {c['k']}: asset {aid!r} (person {name!r}) — the film already shows that "
                             f"photograph and no other verified one was found")
    return probs


def _ai_only(c: dict, log=None) -> bool:
    """R10 (Robin 10-16, the Kim film: three "facts" cards typed over a blurred AI smoke plate — the cheapest look there
    is): True for a template composition whose every picture is an AI plate (no real picture at all) — not made.
    R11: an AI plate in a photo / place / footage slot first gives way to the film's own footage frame (recs["_footage"],
    one slot per composition) — only a composition still without a real picture is dropped."""
    if not c.get("template"):
        return False
    recs = c.get("recs") or {}
    tpl = lib_templates({"family": c.get("family") or str(c["template"]).split(".")[0]}).get(c["template"]) or {}
    slots = tpl.get("slots") or {}

    def pictures() -> list:
        out = []
        for name, sdef in slots.items():
            v = (c.get("slots") or {}).get(name)
            if str(sdef.get("type")) in SLOT_ASSET and v not in (None, "", []):
                out += [recs.get(x) for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x in recs]
        return out

    pics = pictures()
    bad = bool(pics) and all(isinstance(r, dict) and r.get("ai") for r in pics)
    fr = recs.get("_footage")
    used = any(x == "_footage" for w in (c.get("slots") or {}).values() for x in (w if isinstance(w, list) else [w]))
    if bad and isinstance(fr, dict) and not fr.get("ai") and fr.get("src") and not used:
        for name, sdef in slots.items():
            v = (c.get("slots") or {}).get(name)
            if str(sdef.get("type")) not in ("photo", "place_photo", "footage") or v in (None, "", []):
                continue
            ids = v if isinstance(v, list) else [v]
            ai = [x for x in ids if isinstance(x, str) and isinstance(recs.get(x), dict) and recs[x].get("ai")]
            if not ai:
                continue
            c["slots"][name] = [("_footage" if x == ai[0] else x) for x in ids] if isinstance(v, list) else "_footage"
            if log:
                log(f"  xedit director: composition {c.get('k')} ({c['template']}) — the film's own footage instead of "
                    f"the AI plate in {name!r}")
            break
        pics = pictures()
        bad = bool(pics) and all(isinstance(r, dict) and r.get("ai") for r in pics)
    if bad and log:
        log(f"  xedit director: composition {c.get('k')} ({c['template']}) dropped — only AI plates, no real picture")
    if bad:
        try:                                                     # R11: its pictures may stand in another composition
            from xedit import assets as A
            A.release(recs, c.get("t0"))
        except Exception:                                        # noqa: BLE001
            pass
    return bad


def _drop_unresolved(c: dict, log) -> dict:
    """After the repair: nodes whose assets are missing go; a world that lost its plate takes the footage frame.
    R11: a photo slot takes the footage frame too (one slot per composition); a dropped composition gives its
    pictures back (assets.release) so another composition may show them."""
    recs = c.get("recs") or {}

    def gone():
        try:
            from xedit import assets as A
            A.release(c.get("recs") or {}, c.get("t0"))
        except Exception:                                        # noqa: BLE001
            pass
        return None

    if c.get("template"):                                        # a template: every required picture or nothing
        tpl = lib_templates({"family": c.get("family")}).get(c["template"]) or {}
        for name, sdef in (tpl.get("slots") or {}).items():
            v = (c.get("slots") or {}).get(name)
            if str(sdef.get("type")) not in SLOT_ASSET or v in (None, "", []):
                continue
            ids = v if isinstance(v, list) else [v]
            if all(isinstance(x, str) and x in recs for x in ids):
                continue
            taken = any(x == "_footage" for k, w in (c.get("slots") or {}).items() if k != name
                        for x in (w if isinstance(w, list) else [w]))
            if str(sdef.get("type")) in ("place_photo", "footage", "photo") and "_footage" in recs and not taken:
                if isinstance(v, list):                          # the first missing picture -> the footage frame
                    mi = next(i for i, x in enumerate(ids) if not (isinstance(x, str) and x in recs))
                    c["slots"][name] = [("_footage" if i == mi else x) for i, x in enumerate(ids)
                                        if i == mi or (isinstance(x, str) and x in recs)]
                else:
                    c["slots"][name] = "_footage"
                continue
            if sdef.get("required"):
                log(f"  xedit director: composition {c['k']} ({c['template']}) dropped — no picture for {name!r}")
                return gone()
            c["slots"].pop(name, None)
        if _ai_only(c, log):
            return gone()
        return c if not template_problems(c) else gone()
    keep = []
    for n in c["nodes"]:
        ct = P.contract(n["skill"])
        missing = [(p, a) for p, a, _ in _asset_refs(n, ct) if a not in recs]
        if not missing:
            keep.append(n)
            continue
        if ct["role"] == "world" and n["skill"] == "diorama_scene":
            for p, a in missing:
                if p == "subject":
                    n["subject"] = None
                elif p == "plate":
                    n["plate"] = "_footage" if "_footage" in recs else None
            if n.get("plate"):
                keep.append(n)
                continue
        log(f"  xedit director: composition {c['k']} drops {n['skill']} (missing {', '.join(a for _, a in missing)})")
    c["nodes"] = keep
    worlds = [n for n in keep if P.contract(n["skill"])["role"] == "world"]
    return c if worlds and keep[0] is worlds[0] else gone()


def bank_lost(c: dict, ids) -> list:
    """e5 (XEDIT_EARLY_AT=bank, dlc.finish_pending): the pictures that waited for the footage (`ids`) and came back
    empty in a slot that SHOWS them — a photo / place / footage slot that is no plate or backdrop (BACKDROP_SLOT).
    _drop_unresolved would put the film's own footage frame there, the shot the timeline plays right beside it (R6,
    never repeat footage); in direct() the part repair chose another subject first and the frame was the last resort.
    Such a composition is re-planned once / takes its minute's spare / is dropped instead. Problems ([] = none)."""
    if not c.get("template"):
        return []
    recs = c.get("recs") or {}
    miss = {a for a in ids or () if a != "_footage" and a not in recs}
    if not miss:
        return []
    tpl = lib_templates({"family": c.get("family") or str(c["template"]).split(".")[0]}).get(c["template"]) or {}
    out = []
    for name, sdef in (tpl.get("slots") or {}).items():
        if str(sdef.get("type")) not in ("place_photo", "footage", "photo") or BACKDROP_SLOT.search(str(name)):
            continue
        v = (c.get("slots") or {}).get(name)
        hit = [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x in miss]
        if hit:
            out.append(f"composition {c.get('k')} {c['template']}: no picture of its own for {name!r} ({hit[0]}) once "
                       f"the footage was in — not the footage frame beside it")
    return out


# ── direct: the whole film ─────────────────────────────────────────────────────────────────────────────────────────
def used_of(comps: list) -> dict:
    """{template id: times} of a film's compositions (R11 variety)."""
    out = {}
    for c in comps or []:
        t = str(c.get("template") or "")
        if t:
            out[t] = out.get(t, 0) + 1
    return out


def _variety(part: list, used: dict, before: list, bible: dict = None) -> tuple:
    """R11 (Robin 10-16: six paper-note stickers in one 4-minute film): (kept, problems) — a template at most USE_MAX
    times per film, the paper notes / typed facts together at most STICKER_MAX; the later ones go back for a repair.
    EDITQ 10-21: a film's grammar device (its bible) may return up to the bible's grammar_max — that is its identity —
    and no template follows itself (the running motif excepted)."""
    cnt = dict(used or {})
    kept, probs = [], []
    gram = {lst[0] for lst in ((bible or {}).get("grammar") or {}).values() if lst}
    gmax = int((bible or {}).get("grammar_max") or USE_MAX)
    motif = ((bible or {}).get("motif") or {}).get("template")
    first = min((float(c.get("t0") or 0) for c in part), default=0.0)
    earlier = [c for c in (before or []) if float(c.get("t0") or 0) < first]
    prev = str(max(earlier, key=lambda c: float(c.get("t0") or 0)).get("template") or "") if earlier else ""
    for c in sorted(part, key=lambda c: float(c.get("t0") or 0)) if bible else part:
        t = str(c.get("template") or "")
        if t:
            stick = sum(cnt.get(x, 0) for x in STICKERS)
            cap = gmax if t in gram or t == motif else USE_MAX
            if bible and t == prev and t != motif:
                probs.append(f"composition {c.get('k')}: {t} right after itself — use the beat's alternate or another "
                             f"device of the menu")
                continue
            if cnt.get(t, 0) >= cap or (t in STICKERS and stick >= STICKER_MAX):
                probs.append(f"composition {c.get('k')}: {t} is already used {cnt.get(t, 0) if t not in STICKERS else stick}x "
                             f"in this film — choose a DIFFERENT template, of another family, for this beat")
                continue
            cnt[t] = cnt.get(t, 0) + 1
            prev = t
        kept.append(c)
    return kept, probs


def film_language(job: Path) -> str:
    """The narration's language as a name for the prompts ("Czech"), from job/language.json."""
    try:
        d = json.loads((Path(job) / "language.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "English"
    names = {"cs": "Czech", "sk": "Slovak", "pl": "Polish", "de": "German", "en": "English", "fr": "French",
             "es": "Spanish", "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "ru": "Russian", "uk": "Ukrainian",
             "hu": "Hungarian", "ro": "Romanian", "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish",
             "tr": "Turkish", "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "ar": "Arabic", "hi": "Hindi"}
    code = str(d.get("code") or "en").lower()
    return str(d.get("name") or names.get(code) or code)


CUSTOM_FAMILIES = 3              # R11: a custom design may come from the main family + this many more (by the mood)


_CUSTOM = {}


def custom_palette(pal: dict) -> tuple:
    """R11: (own skills, mix families, mix skills) a NEW design may use — the film's main family's skills plus the
    worlds, texts, people and transitions of the CUSTOM_FAMILIES families that fit its genre / tone best (cached per
    title + family). The director's menu shows them; validate() allows them."""
    key = (str(pal.get("_title") or ""), str(pal.get("family") or ""), tuple(pal.get("skills") or ()),
           tuple(pal.get("mix") or ()))
    if key in _CUSTOM:
        return _CUSTOM[key]
    fams = P.available()
    an = dict(pal.get("analysis") or {})
    main = pal.get("family")
    rng = int(hashlib.md5(str(pal.get("_title") or "").encode()).hexdigest()[:6], 16)
    own = list(pal.get("skills") or [])
    if not own and main in fams and fams[main].get("skills"):
        own = P._pick_skills(main, fams[main], an, "", rng)
    others = sorted((f for f, v in fams.items() if f != main and v.get("skills")),
                    key=lambda f: -P._score(fams[f], an))[:CUSTOM_FAMILIES]
    mix, mix_skills = list(pal.get("mix") or []), list(pal.get("mix_skills") or [])
    for f in others:
        sk = fams[f]["skills"]
        picks = P._pick_skills(f, fams[f], an, "", rng)
        keep = [k for k in picks if sk[k].get("role") == "world"][:3]
        keep += [k for k in picks if sk[k].get("cat") in ("text", "person", "document", "number")][:4]
        keep += [k for k in picks if sk[k].get("role") == "transition"][:2]
        if keep:
            mix.append(f)
            mix_skills += [k for k in keep if k not in mix_skills]
    _CUSTOM[key] = (own, mix, mix_skills)
    return _CUSTOM[key]


def new_skills_menu(pal: dict) -> str:
    """R11 (Robin 10-16: "nemusíš se limitovat jenom podle té knihovny, můžeš vymyslet nové" … "příště tam dej více
    těch animací udělaných custom"): the skills a NEW design may use (custom_palette), each tagged [<family> beat];
    one family per composition."""
    try:
        own, mix, mix_skills = custom_palette(pal)
        menu = skills_menu(dict(pal, skills=own, mix=mix, mix_skills=mix_skills))
    except Exception:                                            # noqa: BLE001
        try:
            menu = skills_menu(pal)
        except Exception:                                        # noqa: BLE001
            menu = ""
    return menu or "(templates only for this style)"


# S3-07 (night plan 10-23; R10 "každou minutu aspoň něco"): the plan's cap (look.v6.xedit max, e.g. 40) was a time-
# ordered PREFIX after _no_overlap — Concorde's 40 kept ended at 724.4 s although valid compositions at 778-990 s had
# passed, and after the gate drops minutes 12:04-19:26 had none (stage4.plan: 16 of its 21 "nothing at all to show"
# holds after 11:42). The cap is spread now: the COLD OPEN (t0 < dlc.INTRO_S) keeps every composition the director
# gave it, as the prefix did; the rest of the film at most ceil(max / film minutes) a minute (the opening minute +1, the
# cold open counted in it), the strongest beats first (dlc._beat_score on the composition's words; in the opening minute
# the earliest first, as the cover ranks it), the cap filled up from what is left, thinnest minute first; when over the
# cap, the fullest later minute gives one back (never the cold open, the opening minute last). The rest stay in the plan
# as SPARES (validated, pictures resolved) — an empty minute, the cold open, or a gate failure the re-plan cannot fix
# takes one of its minute's (dlc.cover, dlc._spare_for). XEDIT_CAP_SPREAD=0: the first max in time, no spares.
def _cap(comps: list, max_n: int, total: float, words: list, log=print) -> tuple:
    """(kept, spares) of comps (sorted by t0) under the cap max_n."""
    if not max_n or len(comps) <= max_n:
        return comps, []
    if os.environ.get("XEDIT_CAP_SPREAD", "1") == "0":
        return comps[:max_n], []
    import math
    from xedit import dlc as _dlc
    intro_s = float(getattr(_dlc, "INTRO_S", 20.0) or 0.0)
    minute = lambda c: int(float(c["t0"]) // 60.0)

    def score(c):
        w0, w1 = int(c.get("w0") or 0), int(c.get("w1") or 0)
        toks = [str(words[i]["w"]) for i in range(max(0, w0), min(len(words or []), w1 + 1))]
        return _dlc._beat_score({"toks": toks, "t0": float(c["t0"]), "t1": float(c["t1"])}, minute(c) == 0)

    for c in comps:
        c["_score"] = round(float(score(c)), 3)
    opening = [c for c in comps if float(c["t0"]) < intro_s]
    if len(opening) >= max_n:                    # the cold open alone fills the cap: the first in time, as before
        kept = comps[:max_n]
        ids = {id(c) for c in kept}
        return kept, [c for c in comps if id(c) not in ids]
    per = max(1, int(math.ceil(max_n / max(1, int(math.ceil(float(total or 0) / 60.0))))))
    by_min = {}
    for c in comps:
        if float(c["t0"]) >= intro_s:
            by_min.setdefault(minute(c), []).append(c)
    rank = lambda c: (-float(c["_score"]), float(c["t0"]))
    kept = list(opening)
    for m, lst in by_min.items():
        room = max(0, per + 1 - len(opening)) if m == 0 else per
        kept += sorted(lst, key=rank)[:room]
    ids = {id(c) for c in kept}
    n_of = {}
    for c in kept:
        n_of[minute(c)] = n_of.get(minute(c), 0) + 1
    left = sorted((c for c in comps if id(c) not in ids), key=rank)
    while left and len(kept) < max_n:            # the cap filled up: the thinnest minute's strongest first
        c = min(left, key=lambda x: (n_of.get(minute(x), 0),) + rank(x))
        left = [x for x in left if x is not c]
        kept.append(c)
        ids.add(id(c))
        n_of[minute(c)] = n_of.get(minute(c), 0) + 1
    fixed = {id(c) for c in opening}
    while len(kept) > max_n:                     # too many: the weakest of the fullest later minute goes — never the
        n_of = {}                                # cold open, never a minute's last, the opening minute only at the end
        for c in kept:
            n_of[minute(c)] = n_of.get(minute(c), 0) + 1
        free = [c for c in kept if id(c) not in fixed]
        pool = [c for c in free if minute(c) != 0 and n_of[minute(c)] > 1] or \
            [c for c in free if n_of[minute(c)] > 1] or free
        if not pool:
            break
        drop = min(pool, key=lambda c: (-n_of[minute(c)], float(c["_score"]), -float(c["t0"])))
        kept = [x for x in kept if x is not drop]
        ids.discard(id(drop))
    kept.sort(key=lambda c: float(c["t0"]))
    spares = [c for c in comps if id(c) not in ids]
    mins = sorted({minute(c) for c in kept})
    log(f"xedit director: the cap of {max_n} spread over the film ({per} a minute, the cold open's {len(opening)} "
        f"kept) — {len(kept)} kept in {len(mins)} minute(s), {len(spares)} spare(s) for the gates and empty minutes "
        f"(XEDIT_CAP_SPREAD=0: the first {max_n} in time)")
    return kept, spares


def _direct_sequential(engine, job: Path, pal: dict, look: dict = None, blocked: list = None, share: float = 0.35,
                       title: str = "", log=print, max_n: int = 0, inventory: dict = None) -> dict:
    """The film's compositions, one part after another (XEDIT_DIRECTOR_PAR=0: the R11 loop)."""
    job = Path(job)
    robust_only = False
    sents, words, total, script = timed(job)
    spoken = spoken_set(script)
    fams = P.available()
    fam = fams.get(pal.get("family")) or fams["cobra"]
    blocked = list(blocked or [])
    t_start = time.time()
    calls, all_probs, comps = 0, [], []
    k = 0
    pal = dict(pal, _title=title or pal.get("_title") or "", _used=used_of(pal.get("_prior") or []))
    lang = film_language(job)
    for (a, b) in chunks(words, total):
        part_s = float(words[b - 1]["e"]) - float(words[a]["s"])
        free = part_s - sum(max(0.0, min(b1, float(words[b - 1]["e"])) - max(b0, float(words[a]["s"])))
                            for b0, b1, _ in blocked)
        n_want = max(1, min(12, int(round(share * max(0.0, free) / (5.0 if share >= 0.8 else 3.6)))))
        if max_n:
            n_want = min(n_want, max_n)
        blk = []
        for b0, b1, why in blocked:
            ws = [i for i in range(a, b) if float(words[i]["s"]) < b1 + 0.3 and b0 - 0.3 < float(words[i]["e"])]
            if ws:
                blk.append(f"w{ws[0]}-w{ws[-1]} ({why})")
        acts = (pal.get("grades") or {})
        prompt = (PROMPT.replace("[TITLE]", title or "").replace("[FAMILY_LABEL]", fam["label"])
                  .replace("[CAMERA]", pal.get("camera") or fam["camera"])
                  .replace("[G1]", str(acts.get("act1") or "none")).replace("[G2]", str(acts.get("act2") or "none"))
                  .replace("[G3]", str(acts.get("act3") or "none")).replace("[SKILLS]", new_skills_menu(pal))
                  .replace("[TEMPLATES]", templates_menu(pal, inventory, robust_only))
                  .replace("[INVENTORY]", inventory_text(inventory))
                  .replace("[THIN]", thin_text(job, words, a, b)).replace("[LANG]", lang)
                  .replace("[COUNT]", f"{max(1, n_want - 1)}-{n_want + 1}").replace("[MIN]", "2").replace("[MAX]", "6")
                  .replace("[BLOCKED]", ", ".join(blk) or "(none)").replace("[SIGNATURE]", pal.get("signature") or "-")
                  .replace("[NARRATION]", narration_text(sents, words, a, b, chapter_marks(job)))
                  .replace("[HOOK_S]", f"{min(30.0, max(12.0, 0.25 * total)):.0f}")
                  .replace("[GAP_RULE]", "Compositions may follow each other directly (this film is told in "
                           "compositions; real footage only where none fits)." if share >= 0.8 else
                           "Compositions never touch each other: leave at least 6 words of plain footage between two."))
        prompt = _fill(prompt, _rules(pal, job, float(words[a]["s"]), float(words[b - 1]["e"]), b >= len(words)))
        if hasattr(engine, "_extra_block"):
            try:
                prompt += engine._extra_block()
            except Exception:                                    # noqa: BLE001 - the brief is a bonus here
                pass
        got = _ask(engine, prompt, log, max_tokens=_part_max_tokens(), n_want=n_want, span=(a, b))
        calls += 1
        ctx = {"words": words, "pal": pal, "range": (a, b), "total": total, "blocked": blocked, "spoken": spoken,
               "people": {str(n).strip().lower() for n in ((inventory or {}).get("people") or {})}}
        part, probs = [], []
        for c in got.get("compositions") or []:
            ctx["k"] = k
            norm, pr = validate(c, ctx)
            k += 1
            probs += pr
            if norm and not norm["fatal"]:
                part.append(norm)
        good = [c for c in part if not any(n.get("_bad") for n in c["nodes"])]
        good, vp = _variety(good, pal["_used"], comps)
        probs += vp
        probs += resolve_assets(engine, job, good, look or {}, log)
        good = [c for c in good if _pictures_ok(c, log, probs)]   # R11: one picture once, enough prints
        for c in good:                                           # the library's own slot rules (lengths, types)
            probs += template_problems(c)
        if probs:
            log(f"xedit director: {len(probs)} problem(s) in w{a}-w{b - 1} — one repair: " + " | ".join(probs[:4])[:400])
            prev = json.dumps(got, ensure_ascii=False)[:14000]
            rp = prompt + "\n\n" + REPAIR.replace("[PROBLEMS]", "\n".join(f"- {p}" for p in probs[:30])) \
                .replace("[PREVIOUS]", prev)
            got2 = _ask(engine, rp, log, max_tokens=REPAIR_MAX_TOKENS)   # a repair: no salvage, as before
            calls += 1
            if not got2.get("compositions"):                     # no usable repair: what passed the first time stays
                log("  xedit director: the repair gave nothing — keeping the compositions that were already valid")
                comps += [x for x in (_drop_unresolved(c, log) for c in good) if x]
                all_probs += probs
                pal["_used"] = used_of(comps)
                continue
            part, probs2 = [], []
            for c in got2.get("compositions") or []:
                ctx["k"] = k
                norm, pr = validate(c, ctx)
                k += 1
                probs2 += pr
                if norm and not norm["fatal"]:
                    bad = [n["skill"] for n in norm["nodes"] if n.get("_bad")]
                    if bad:
                        log(f"  xedit director: composition {norm['k']} drops {', '.join(bad)} (still invalid)")
                    norm["nodes"] = [n for n in norm["nodes"] if not n.get("_bad")]
                    part.append(norm)
            part, vp2 = _variety(part, pal["_used"], comps)
            probs2 += vp2
            probs2 += resolve_assets(engine, job, part, look or {}, log)
            all_probs += probs2
            part = [x for x in (_drop_unresolved(c, log) for c in part) if x and _pictures_ok(x, log, all_probs)]
        else:
            all_probs += probs
        comps += part
        pal["_used"] = used_of(comps)
    comps = _no_overlap([c for c in comps if c.get("nodes") and not _ai_only(c, log)], log,
                        gap=0.0 if share >= 0.8 else 1.0)
    comps, spares = _cap(comps, max_n, total, words, log)
    for i, c in enumerate(comps):
        c["k"] = i
    for j, c in enumerate(spares):
        c.update(k=-1 - j, spare=True)
    log(f"xedit director: {len(comps)} composition(s) — " + ", ".join(f"{c['t0']:.1f}s {c['beat']}" for c in comps)
        + f" ({calls} Claude call(s), {time.time() - t_start:.0f} s)")
    return {"version": VERSION, "total": round(total, 3), "compositions": comps, "problems": all_probs[:60],
            "calls": calls, "spares": spares}


def _lane_slots(engine):
    """The Claude door's places on the lane the director's calls travel (make_video._claude_slot_count); None when the
    engine does not say."""
    try:
        return int(engine._claude_slot_count(engine._claude_lane(getattr(engine, "CLAUDE_PROVIDER", "") or "")))
    except Exception:                                            # noqa: BLE001 - a stub / another engine
        return None


def _footage_in(job) -> bool:
    """The footage step is over for this job: youtube/supply.json is written when it ends (Mac mini q7 10-23: 16:36:15,
    the footage step's last second)."""
    try:
        return bool(job) and (Path(job) / "youtube" / "supply.json").is_file()
    except (OSError, TypeError, ValueError):
        return False


def _par(engine=None, job=None) -> int:
    """EDITQ 10-21: parts asked side by side (XEDIT_DIRECTOR_PAR; 0 = one after another). S3-05 (10-23): unset, 6 on a
    lane with room — a 20-min film's 6-7 parts in one wave (base1 stage 2, anthropic lane: 3 at a time, the long parts
    dominated wherever they started; round 1 took 310 s) — and 3, as before, on a lane with fewer than 9 places (Claude
    Code: 6, 3 with the token saver), so the footage step's own calls keep their places at the door.
    Mac mini 10-23 (XEDIT_DIRECTOR_PAR_FREE, default on): once the footage step is over (_footage_in) nobody waits at the
    door for those places — up to 6 parts in one wave on any lane (q7 / fix2: six parts of 400-680 s each, 3 at a time,
    took two waves, 17-25 min)."""
    raw = str(os.environ.get("XEDIT_DIRECTOR_PAR") or "").strip()
    if raw:
        try:
            return int(float(raw))
        except ValueError:
            pass
    slots = _lane_slots(engine)
    if slots is None:
        return 6
    if slots < 9 and _footage_in(job) and \
            str(os.environ.get("XEDIT_DIRECTOR_PAR_FREE") or "1").strip().lower() not in ("0", "false", "no", "off"):
        return max(3, min(6, slots))
    return max(3, min(6, slots - 3))


def _part_prompt(engine, job, pal, fam, title, words, sents, total, blocked, share, inventory, robust_only, lang,
                 marks, a: int, b: int, max_n: int = 0) -> tuple:
    """(prompt, n_want) of one part w[a]..w[b-1] — the same text the R11 loop builds, plus the film's edit language."""
    part_s = float(words[b - 1]["e"]) - float(words[a]["s"])
    free = part_s - sum(max(0.0, min(b1, float(words[b - 1]["e"])) - max(b0, float(words[a]["s"])))
                        for b0, b1, _ in blocked)
    n_want = max(1, min(12, int(round(share * max(0.0, free) / (5.0 if share >= 0.8 else 3.6)))))
    if max_n:
        n_want = min(n_want, max_n)
    blk = []
    for b0, b1, why in blocked:
        ws = [i for i in range(a, b) if float(words[i]["s"]) < b1 + 0.3 and b0 - 0.3 < float(words[i]["e"])]
        if ws:
            blk.append(f"w{ws[0]}-w{ws[-1]} ({why})")
    acts = (pal.get("grades") or {})
    base = PROMPT
    if a == 0 and _q("xedit_hook_dense", job, False):            # insane: the hook told in compositions
        base = PROMPT.replace(HOOK_RULE, HOOK_DENSE)
    prompt = (base.replace("[TITLE]", title or "").replace("[FAMILY_LABEL]", fam["label"])
              .replace("[CAMERA]", pal.get("camera") or fam["camera"])
              .replace("[G1]", str(acts.get("act1") or "none")).replace("[G2]", str(acts.get("act2") or "none"))
              .replace("[G3]", str(acts.get("act3") or "none")).replace("[SKILLS]", new_skills_menu(pal))
              .replace("[TEMPLATES]", templates_menu(pal, inventory, robust_only))
              .replace("[INVENTORY]", inventory_text(inventory))
              .replace("[THIN]", thin_text(job, words, a, b)).replace("[LANG]", lang)
              .replace("[COUNT]", f"{max(1, n_want - 1)}-{n_want + 1}").replace("[MIN]", "2").replace("[MAX]", "6")
              .replace("[BLOCKED]", ", ".join(blk) or "(none)").replace("[SIGNATURE]", pal.get("signature") or "-")
              .replace("[NARRATION]", narration_text(sents, words, a, b, marks))
              .replace("[HOOK_S]", f"{min(30.0, max(12.0, 0.25 * total)):.0f}")
              .replace("[GAP_RULE]", "Compositions may follow each other directly (this film is told in "
                       "compositions; real footage only where none fits)." if share >= 0.8 else
                       "Compositions never touch each other: leave at least 6 words of plain footage between two."))
    prompt = _fill(prompt, _rules(pal, job, float(words[a]["s"]), float(words[b - 1]["e"]), b >= len(words)))
    if hasattr(engine, "_extra_block"):
        try:
            prompt += engine._extra_block()
        except Exception:                                        # noqa: BLE001 - the brief is a bonus here
            pass
    return prompt, n_want


def _ask_all(engine, prompts: list, log, par: int, max_tokens: int = None, wants: list = None,
             spans: list = None) -> list:
    """Every prompt asked side by side (at most par at once), answers in the prompts' order. wants (S3-05) = each
    part's n_want for its FIRST ask (capped at XEDIT_DIRECTOR_MAX_TOKENS, a cut reply's whole compositions kept when
    enough reach far enough — spans = the parts' word ranges); without wants (the repairs) every call is as before.
    max_tokens: a quality level's own room (xedit_max_tokens, insane 20000) — it wins over the cap when it is larger
    than the repairs' 10000; the repairs take it as their limit."""
    if wants is None:
        rep = int(max_tokens or REPAIR_MAX_TOKENS)
        one = lambda i: _ask(engine, prompts[i], log, max_tokens=rep)
    else:
        cap = int(max_tokens) if max_tokens and int(max_tokens) > REPAIR_MAX_TOKENS else _part_max_tokens()
        one = lambda i: _ask(engine, prompts[i], log, max_tokens=cap, n_want=int(wants[i] or 0),
                             span=(spans[i] if spans else None))
    if len(prompts) <= 1 or par <= 1:
        return [one(i) for i in range(len(prompts))]
    with ThreadPoolExecutor(max_workers=min(par, len(prompts)), thread_name_prefix="xdirector") as ex:
        return list(ex.map(one, range(len(prompts))))


# ── quality 9-10 ("insane", Robin 10-22: "if they select 10 out of 10 the render will be long, really long, but the quality
# will be insane … mainly the creativity thing is really important"). Every lever reads its knob from quality.py; the
# default is today's value, so levels 1-8 plan exactly as before.
def _q(name: str, job, default):
    """One knob of this video's quality level; the default (today's behaviour) when the dial is not there."""
    try:
        import quality
        return quality.knob(name, job, default)
    except Exception:                                            # noqa: BLE001 - level 7 = today's behaviour
        return default


def _dialled(job, share: float, max_n: int, log) -> tuple:
    """(share, max_n) of this quality level: insane asks for more compositions per minute and a higher cap."""
    sm = float(_q("xedit_share_mult", job, 1.0) or 1.0)
    mm = float(_q("xedit_max_mult", job, 1.0) or 1.0)
    if sm == 1.0 and mm == 1.0:
        return share, max_n
    s2 = round(min(1.0, share * sm), 3)
    m2 = int(round(max_n * mm)) if max_n else 0
    log(f"xedit director: {_level_label(job)} — share {share:g} -> {s2:g}, cap {max_n or '-'} -> {m2 or '-'}")
    return s2, m2


def _level_label(job) -> str:
    try:
        import quality
        return quality.describe(job)
    except Exception:                                            # noqa: BLE001
        return "quality"


def spread_caps(parts: list, words: list, max_n: int) -> list:
    """The film's cap shared by its parts by their length (largest remainder): today comps[:max_n] kept the FIRST
    compositions, so a 20-min film planned 70 and showed none after 11:16 (Concorde, 10-22)."""
    lens = [max(0.0, float(words[b - 1]["e"]) - float(words[a]["s"])) for a, b in parts]
    tot = sum(lens) or 1.0
    raw = [max_n * x / tot for x in lens]
    caps = [int(r) for r in raw]
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - caps[i], reverse=True)[:max(0, max_n - sum(caps))]:
        caps[i] += 1
    return [max(1, c) for c in caps]


def thin_even(comps: list, max_n: int) -> list:
    """At most max_n compositions, the ones that crowd their neighbours most leaving first (never a signature one),
    so the cut never empties the end of the film."""
    keep = sorted(comps, key=lambda c: float(c.get("t0") or 0))
    while len(keep) > max_n:
        def crowd(i):
            a = float(keep[i]["t0"]) - (float(keep[i - 1]["t1"]) if i > 0 else -1e9)
            b = (float(keep[i + 1]["t0"]) if i + 1 < len(keep) else 1e9) - float(keep[i]["t1"])
            return min(a, b) + (1e6 if keep[i].get("signature") else 0)
        keep.pop(min(range(len(keep)), key=crowd))
    return keep


HOOK_RULE = "- The HOOK (the first [HOOK_S] s) is dense: 2-3 compositions there. Footage carries the rest."
HOOK_DENSE = ("- The HOOK (the first [HOOK_S] s) decides whether the viewer stays: tell it in 3-5 compositions with only "
              "a breath of footage (about 6 words) between them — the film's boldest designs (a signature x_* sequence, a "
              "person rising in front of their world, a map move, a real page, a number that lands on its picture), each "
              "a different device, each on a REAL picture of what its words name. Footage carries the rest.")

# 10-22/23 (live, claude-sonnet-5, thinking off): a part's answer sometimes opens with pages of "let me re-check…" notes
# and is cut at max_tokens (3 of 6 parts at 10000, 3 of 12 at 20000) — then the whole call is asked again (~2-4 min)
SHORT_NOTES = """

Before the JSON write at most 5 short lines of notes (what this part must carry), then the JSON object — nothing
after it."""

SECOND_TAKE = """

SECOND TAKE (a bolder director plans this part next to the first one; the better plan of the two is used): the same
rules, the same edit language and pictures — but find what an obvious first plan misses. Choose the beats with the
strongest images and feelings (a reveal, a loss, a number that hurts, two sides colliding, a place the story travels
to), give each the device that SHOWS its meaning (a map move for a journey, a real record for a document, a versus for
two sides, a person rising in front of their world for an entrance, a signature x_* sequence where the story turns),
never the same device twice in a row, never a generic card. Bold is never breaking a rule above."""

JUDGE = """You judge two plans for the same part of a documentary's edit — which one makes the better film? Film:
"[TITLE]", narration in [LANG]. Each plan lists its compositions: the words they play over, the template or skills,
the on-screen words and the pictures they need.

WHAT THIS PART MUST CARRY (the film's edit language):
[BIBLE]

STRETCHES OF THIS PART WITH (almost) NO PICTURES (a composition helps most here):
[THIN]

[PLANS]

Judge as the channel's owner does (Robin): a composition must SHOW what its words say (a real photo of the named
person, a map for a journey, the real record for a document, the real object) — never a generic device; creative and
surprising, varied devices, signature moments where the story turns; it carries the feeling of its words; documentary
look: real pictures, no text in boxes, no typed notes or stickers, no words on an empty ground; on-screen words are the
narrator's own; its pictures can really be found (a named person's archive photo, a real place, a real object — not an
exotic shot that will be dropped); the part's fixed items (moments, motif, chapter openers) are honoured. More is not
better by itself: a plan with fewer, stronger compositions beats one with filler.
Return JSON only: {"scores": {"A": 0-10, "B": 0-10}, "pick": "A" or "B", "why": "at most 25 words"}"""

CRITIC = """You are the creative critic of a documentary's edit plan — the last read before it is rendered. Film:
"[TITLE]", [MIN] min, narration in [LANG]. The film's edit language:
[BIBLE]

THE PLAN (time, words, composition):
[PLAN]

STRETCHES WITH NO COMPOSITION FOR OVER 60 S (plain footage only):
[GAPS]

DEVICES THE PLAN USES MOST (template, or a new design's world + text skills):
[REPEATS]

Find what would make the channel's owner (Robin) say "this is cheap" or "this is boring" — at most [N] problems, the
worst first: a composition that does not SHOW its words (generic device, wrong picture kind, a person's photo for a
place), a device repeated so often it gets dull, a missed beat that deserves a composition (a reveal, a death, a
number, a journey, a famous name's first appearance, the turn of the story) — especially inside the long plain
stretches and the film's last third, a signature moment that is not bold, text in a box or on an empty ground, an
emotion the composition misses. Name the words (w-indices) and the fix in one line. Do not ask for more compositions
where footage should breathe; do not repeat the plan.
Return JSON only: {"problems": [{"w0": N, "w1": M, "k": <composition k or null>, "problem": "...", "fix": "..."}]}"""


# 10-23 live (Concorde, both levels): 37 of 40 / 46 of 55 compositions were NEW designs, all diorama_scene, 17-19 of them
# diorama_scene + glow_serif_title — the director wrote 8 of 12 beats as library templates, their slots failed
# validation and the part's repair turned them into the safe design. Insane keeps templates templates and caps a shape.
TEMPLATES_KEEP = """
QUALITY 9-10 — VARIETY: keep every TEMPLATE composition a template: fix its slots with the EXACT slot names of its menu
line (an image slot takes an asset id you declare, a text slot the narrator's words); when one cannot be filled, choose
ANOTHER TEMPLATE of the menu for that beat — never turn it into a diorama_scene design. A new design whose shape (world
skill + text skills) the film already used [DMAX] times is not allowed again: a template instead."""


def keep_passed(part: list, good: list, log) -> list:
    """The repaired part + the first answer's compositions that had already passed validation, variety, sourcing and
    the picture check (a part with ONE problem was re-planned whole and the repair turned its passed library templates
    into the safe diorama design, 10-23): a passed template wins over a repaired new design on the same words, a passed
    composition with nothing over its words comes back."""
    out = list(part)
    back = 0
    for g in good or []:
        g0, g1 = float(g["t0"]), float(g["t1"])
        hit = [c for c in out if float(c["t0"]) < g1 + 1.0 and g0 < float(c["t1"]) + 1.0]
        if not hit:
            out.append(g)
            back += 1
        elif g.get("template") and all(not c.get("template") for c in hit):
            out = [c for c in out if c not in hit] + [g]
            back += 1
    if back:
        log(f"  xedit director: {back} composition(s) that had passed every check kept over the repair")
    return sorted(out, key=lambda c: float(c.get("t0") or 0))


def design_shape(c: dict) -> str:
    """A NEW design's shape: its world skill + its other skills except camera moves and transitions ("" = a template)."""
    if not isinstance(c, dict) or c.get("template"):
        return ""
    sk = [str(n.get("skill") or "") for n in c.get("nodes") or [] if isinstance(n, dict) and n.get("skill")]
    if not sk or sk[0].startswith("template:"):
        return ""
    core = sorted({x for x in sk[1:] if x not in CUT_TRANSITIONS and "camera" not in x and "wipe" not in x})
    return "+".join([sk[0]] + core)


DESIGN_GAP_S = 60.0                     # quality 9-10: the same new-design shape never twice within 60 s


def design_variety(part: list, before: list, dmax: int) -> tuple:
    """(kept, problems): a new design's shape at most dmax times in the film and never twice within DESIGN_GAP_S (the
    later ones go back for a repair)."""
    cnt, last = {}, {}
    for c in sorted(before or [], key=lambda c: float(c.get("t0") or 0)):
        sh = design_shape(c)
        if sh:
            cnt[sh] = cnt.get(sh, 0) + 1
            last.setdefault(sh, []).append(float(c.get("t0") or 0))
    kept, probs = [], []
    for c in sorted(part, key=lambda c: float(c.get("t0") or 0)):
        sh = design_shape(c)
        t0 = float(c.get("t0") or 0)
        near = [t for t in last.get(sh, []) if abs(t - t0) < DESIGN_GAP_S] if sh else []
        if sh and (cnt.get(sh, 0) >= dmax or near):
            probs.append(f"composition {c.get('k')}: the new design {sh} is already in this film {cnt[sh]}x"
                         + (f", {abs(t0 - near[0]):.0f} s away" if near else "")
                         + " — use a TEMPLATE of the menu (another device) for this beat")
            continue
        if sh:
            cnt[sh] = cnt.get(sh, 0) + 1
            last.setdefault(sh, []).append(t0)
        kept.append(c)
    return kept, probs


def _ask_json(engine, prompt: str, log, step: str, max_tokens: int = 4000) -> dict:
    """One judging call (not a plan): its JSON object, {} when there is none."""
    model = getattr(engine, "SCRIPT_MODEL", "") or "claude-sonnet-5"
    try:
        st = engine.claude_step(step) if hasattr(engine, "claude_step") else None
        if st is not None:
            with st:
                raw = engine.claude(prompt, model, max_tokens=max_tokens)
        else:
            raw = engine.claude(prompt, model, max_tokens=max_tokens)
    except BaseException as e:                                   # noqa: BLE001 - the plan as it is then
        log(f"  xedit {step}: no answer — {type(e).__name__}: {str(e)[:120]}")
        return {}
    return _parse(raw)


def _fmt_s(s: float) -> str:
    s = max(0, int(round(float(s or 0))))
    return f"{s // 60}:{s % 60:02d}"


def plan_lines(comps: list, words: list) -> str:
    """A plan in a few words per composition (judge / critic): when, which words, which device, what text, what
    pictures."""
    rows = []
    for c in comps or []:
        if not isinstance(c, dict):
            continue
        try:
            w0, w1 = int(c.get("w0")), int(c.get("w1"))
            said = " ".join(str(w["w"]) for w in words[w0:w1 + 1])[:160]
            when = f"{_fmt_s(words[w0]['s'])} w{w0}-w{w1}"
        except (TypeError, ValueError, IndexError):
            said, when = str(c.get("line") or "")[:160], "?"
        dev = str(c.get("template") or "") or "+".join(str(n.get("skill")) for n in c.get("nodes") or []
                                                      if isinstance(n, dict))[:120]
        texts, ids = [], set((c.get("assets") or {}).keys())
        for v in list((c.get("slots") or {}).values()) + [n.get(x) for n in c.get("nodes") or [] if isinstance(n, dict)
                                                          for x in ("text", "lines", "date", "number", "quote")]:
            texts += [t for t in _texts(v) if t and t not in ids][:3] if v else []
        pics = []
        for aid, a in (c.get("assets") or {}).items():
            if isinstance(a, dict):
                pics.append(f"{a.get('kind')} '{a.get('name') or a.get('query') or a.get('page') or aid}'"[:70])
        rows.append(f"- k{c.get('k', '?')} {when} «{said}» -> {dev}"
                    + (" [signature]" if c.get("signature") else "")
                    + (f"; on screen: {' / '.join(texts[:4])[:120]}" if texts else "")
                    + (f"; pictures: {', '.join(pics[:4])}" if pics else "")
                    + (f"; why: {str(c.get('why'))[:80]}" if c.get("why") else ""))
    return "\n".join(rows) or "- (no compositions)"


def _prevalid(got: dict, ctx: dict) -> int:
    """How many of a plan's compositions pass validation as written (a copy: the plan is not touched)."""
    n, ctx = 0, dict(ctx)
    for i, c in enumerate((got or {}).get("compositions") or []):
        ctx["k"] = 900 + i
        try:
            norm, _pr = validate(copy.deepcopy(c), ctx)
        except Exception:                                        # noqa: BLE001 - not valid then
            norm = None
        if norm and not norm.get("fatal"):
            n += 1
    return n


def _judge_pairs(engine, job, title: str, lang: str, pairs: list, log, par: int, step: str = "xedit.judge") -> list:
    """pairs = [(bible text, thin text, plan A lines, plan B lines, seed)] -> ["A"|"B"|"" ...]; the plans are shown in
    a seeded order (position bias), the answer mapped back."""
    prompts, flips = [], []
    for bt, thin, pa, pb, seed in pairs:
        flip = bool(int(hashlib.md5(f"{title}|{seed}".encode()).hexdigest(), 16) % 2)
        one, two = (pb, pa) if flip else (pa, pb)
        prompts.append(JUDGE.replace("[TITLE]", title or "").replace("[LANG]", lang or "English")
                       .replace("[BIBLE]", bt or "-").replace("[THIN]", thin or "-")
                       .replace("[PLANS]", f"PLAN A:\n{one}\n\nPLAN B:\n{two}"))
        flips.append(flip)
    if len(prompts) <= 1 or par <= 1:
        got = [_ask_json(engine, p, log, step) for p in prompts]
    else:
        with ThreadPoolExecutor(max_workers=min(par, len(prompts)), thread_name_prefix="xjudge") as ex:
            got = list(ex.map(lambda p: _ask_json(engine, p, log, step), prompts))
    out = []
    for g, flip in zip(got, flips):
        pick = str((g or {}).get("pick") or "").strip().upper()[:1]
        if pick not in ("A", "B"):
            out.append(("", g or {}))
            continue
        sc = (g or {}).get("scores")
        if flip and isinstance(sc, dict):                       # the record speaks of the plans, not of the order shown
            g = dict(g, scores={"A": sc.get("B"), "B": sc.get("A")})
        if g:                                                    # its "why" still names the order shown
            g = dict(g, shown_first="B" if flip else "A")
        out.append(({"A": "B", "B": "A"}[pick] if flip else pick, g))
    return out


def _thin_of(job, words: list, a: int, b: int) -> str:
    try:
        return thin_text(job, words, a, b)
    except Exception:                                            # noqa: BLE001 - no footage plan to read
        return "-"


def _part_text_of(pal: dict, job, words: list, a: int, b: int) -> str:
    try:
        return _rules(pal, job, float(words[a]["s"]), float(words[b - 1]["e"]), b >= len(words)).get("[BIBLE]") or ""
    except Exception:                                            # noqa: BLE001
        return ""


def best_of(engine, job, pal: dict, title: str, lang: str, parts: list, built: list, words: list, ctx0: dict,
            log, par: int, max_tokens: int, n_cand: int = 2) -> tuple:
    """(answers, calls, record): every part planned twice — the plain prompt and a SECOND TAKE — and the better plan
    kept: a plan none of whose compositions validates loses at once, else a judge reads both."""
    prompts = [p for p, _n in built] + [p + SECOND_TAKE for p, _n in built]
    got = _ask_all(engine, prompts, log, par, max_tokens)
    n = len(built)
    firsts, seconds = got[:n], got[n:]
    answers, rec, pairs, idx = list(firsts), [], [], []
    for i, ((a, b), fa, fb) in enumerate(zip(parts, firsts, seconds)):
        ctx = dict(ctx0, range=(a, b))
        va, vb = _prevalid(fa, ctx), _prevalid(fb, ctx)
        if not vb or not va:
            answers[i] = fa if va >= vb else fb
            rec.append({"part": i, "valid": [va, vb], "pick": "A" if va >= vb else "B", "by": "validation"})
            continue
        pairs.append((_part_text_of(pal, job, words, a, b), _thin_of(job, words, a, b),
                      plan_lines(fa.get("compositions"), words), plan_lines(fb.get("compositions"), words), i))
        idx.append((i, va, vb))
    verdicts = _judge_pairs(engine, job, title, lang, pairs, log, par) if pairs else []
    for (i, va, vb), (pick, g) in zip(idx, verdicts):
        if not pick:                                             # no verdict: the plan with more valid compositions
            pick = "A" if va >= vb else "B"
        answers[i] = firsts[i] if pick == "A" else seconds[i]
        rec.append({"part": i, "valid": [va, vb], "pick": pick, "by": "judge" if g else "validation",
                    "scores": (g or {}).get("scores"), "why": str((g or {}).get("why") or "")[:200]})
    rec.sort(key=lambda r: r["part"])
    log("xedit director: two plans per part — " + ", ".join(f"part {r['part'] + 1} {r['pick']}" for r in rec)
        + f" (B = the bolder second take; {len(pairs)} judged)")
    return answers, len(prompts) + len(pairs), rec


def repeats_text(comps: list) -> str:
    from collections import Counter
    cnt = Counter(str(c.get("template") or design_shape(c) or "?") for c in comps or [])
    return "\n".join(f"- {k}: {v}x" for k, v in cnt.most_common(8) if v > 1) or "- none twice"


def local_merge(old: list, new: list, spans: list) -> list:
    """The critic's redo touches only what it flagged: the old compositions outside the flagged spans stay, the redo's
    compositions inside them come in (10-23: a whole re-planned part came back with 4 of its 9 compositions)."""
    def inside(c):
        return any(s0 <= float(c["t0"]) <= s1 or s0 <= float(c["t1"]) <= s1 or float(c["t0"]) <= s0 <= float(c["t1"])
                   for s0, s1 in spans)
    keep = [c for c in old if not inside(c)]
    add = [c for c in new if inside(c) and not any(float(c["t0"]) < float(k["t1"]) + 1.0 and
                                                   float(k["t0"]) < float(c["t1"]) + 1.0 for k in keep)]
    return sorted(keep + add, key=lambda c: float(c.get("t0") or 0))


def gaps_of(comps: list, words: list, blocked: list, total: float, min_gap: float = 60.0) -> list:
    """[(t0, t1, w0, w1)] stretches longer than min_gap with no composition and no other scene."""
    spans = sorted([(float(c["t0"]), float(c["t1"])) for c in comps if c.get("t0") is not None] +
                   [(float(b0), float(b1)) for b0, b1, *_r in blocked or []])
    out, t = [], 0.0
    for s0, s1 in spans + [(total, total)]:
        if s0 - t >= min_gap:
            ws = [i for i, w in enumerate(words) if t <= float(w["s"]) < s0]
            if ws:
                out.append((t, s0, ws[0], ws[-1]))
        t = max(t, s1)
    return out


def critic_round(engine, job, pal: dict, title: str, lang: str, parts: list, built: list, words: list, sents: list,
                 comps: list, ctx0: dict, look: dict, blocked: list, total: float, bible: dict, log, par: int,
                 max_tokens: int, k: int, n_max: int = 8, dmax: int = 0) -> tuple:
    """(comps, calls, record): the creative critic reads the whole plan; each part it flags is planned again with its
    notes (the REPAIR prompt), and a judge keeps the new part only when it is the better one."""
    gaps = gaps_of(comps, words, blocked, total)
    gtxt = "\n".join(f"- {_fmt_s(g0)}-{_fmt_s(g1)} w{a}-w{b}: «"
                      + " ".join(str(w['w']) for w in words[a:min(b + 1, a + 40)])[:200] + "…»"
                      for g0, g1, a, b in gaps) or "- none"
    try:
        from xedit import bible as BB
        btxt = BB.grammar_text(bible) if bible else "-"
    except Exception:                                            # noqa: BLE001
        btxt = "-"
    got = _ask_json(engine, CRITIC.replace("[TITLE]", title or "").replace("[MIN]", f"{total / 60:.0f}")
                    .replace("[LANG]", lang or "English").replace("[BIBLE]", btxt)
                    .replace("[PLAN]", plan_lines(sorted(comps, key=lambda c: float(c.get("t0") or 0)), words))
                    .replace("[GAPS]", gtxt).replace("[REPEATS]", repeats_text(comps)).replace("[N]", str(n_max)),
                    log, "xedit.critic", max_tokens)
    calls = 1
    probs = [p for p in (got.get("problems") or []) if isinstance(p, dict)][:n_max]
    flagged, spans = {}, {}
    for pr in probs:
        try:
            w0 = int(pr.get("w0"))
        except (TypeError, ValueError):
            kk = pr.get("k")
            hit = [c for c in comps if c.get("k") == kk]
            if not hit:
                continue
            w0 = int(hit[0]["w0"])
        try:
            w1 = max(w0, int(pr.get("w1")))
        except (TypeError, ValueError):
            w1 = w0
        for i, (a, b) in enumerate(parts):
            if a <= w0 < b:
                flagged.setdefault(i, []).append(f"{str(pr.get('problem') or '')[:200]} — fix: "
                                                 f"{str(pr.get('fix') or '')[:200]} (w{pr.get('w0')}-w{pr.get('w1')})")
                spans.setdefault(i, []).append((_onset(words, w0) - 3.0, _end(words, min(w1, len(words) - 1)) + 3.0))
                break
    rec = {"problems": probs, "gaps": [[round(g0, 1), round(g1, 1)] for g0, g1, _a, _b in gaps], "parts": []}
    if not flagged:
        log(f"xedit critic: {len(probs)} note(s), no part to redo")
        return comps, calls, rec
    order = sorted(flagged)
    reps = []
    for i in order:
        a, b = parts[i]
        mine = [c for c in comps if a <= int(c.get("w0", -1)) < b]
        prev = json.dumps({"compositions": [{kk: c.get(kk) for kk in ("beat", "w0", "w1", "why", "template", "slots",
                                                                       "options", "assets", "nodes", "signature")
                                             if c.get(kk) is not None and not (kk == "nodes" and c.get("template"))}
                                            for c in mine]}, ensure_ascii=False)
        reps.append(built[i][0] + "\n\n" + REPAIR.replace("[PROBLEMS]", "\n".join(
            f"- {x}" for x in ["THE FILM'S CREATIVE CRITIC READ THE WHOLE PLAN:"] + flagged[i]))
            .replace("[PREVIOUS]", prev[:14000]) + (TEMPLATES_KEEP.replace("[DMAX]", str(dmax)) if dmax else ""))
    seconds = _ask_all(engine, reps, log, par, max_tokens)
    calls += len(reps)
    cands = []
    for i, got2 in zip(order, seconds):
        a, b = parts[i]
        ctx = dict(ctx0, range=(a, b))
        others = [c for c in comps if not (a <= int(c.get("w0", -1)) < b)]
        part, pp = [], []
        for c in got2.get("compositions") or []:
            ctx["k"] = k
            norm, pr = validate(c, ctx)
            k += 1
            pp += pr
            if norm and not norm["fatal"]:
                norm["nodes"] = [n for n in norm["nodes"] if not n.get("_bad")]
                if norm["nodes"]:
                    part.append(norm)
        part, vp = _variety(part, used_of(others), others, bible)
        pp += vp
        if dmax:
            part, vp = design_variety(part, others, dmax)
            pp += vp
        pp += resolve_assets(engine, job, part, look or {}, log)
        part = [x for x in (_drop_unresolved(c, log) for c in part) if x and _pictures_ok(x, log, pp)]
        mine = [c for c in comps if a <= int(c.get("w0", -1)) < b]
        cands.append((i, mine, local_merge(mine, part, spans.get(i) or [])))
    pairs = [(_part_text_of(pal, job, words, parts[i][0], parts[i][1]),
              _thin_of(job, words, parts[i][0], parts[i][1]), plan_lines(mine, words), plan_lines(part, words),
              f"critic{i}") for i, mine, part in cands if part]
    verdicts = iter(_judge_pairs(engine, job, title, lang, pairs, log, par, "xedit.critic_judge") if pairs else [])
    calls += len(pairs)
    for i, mine, part in cands:
        pick, g = next(verdicts) if part else ("A", {})
        if part and pick == "B" and len(part) >= max(1, len(mine) - 1):
            a, b = parts[i]
            comps = [c for c in comps if not (a <= int(c.get("w0", -1)) < b)] + part
        rec["parts"].append({"part": i, "notes": flagged[i], "before": len(mine), "after": len(part),
                             "kept": "new" if part and pick == "B" and len(part) >= max(1, len(mine) - 1) else "old",
                             "why": str((g or {}).get("why") or "")[:200]})
    comps.sort(key=lambda c: float(c.get("t0") or 0))
    log("xedit critic: " + "; ".join(f"part {r['part'] + 1} {r['kept']} ({r['before']} -> {r['after']})"
                                     for r in rec["parts"]) + f" — {len(probs)} note(s), {calls} call(s)")
    return comps, calls, rec


def direct(engine, job: Path, pal: dict, look: dict = None, blocked: list = None, share: float = 0.35,
           title: str = "", log=print, max_n: int = 0, inventory: dict = None) -> dict:
    """The film's compositions (validated, assets resolved). blocked = [(t0, t1, why)] seconds other scenes hold.
    EDITQ 10-21: the parts are asked side by side (PAR at once) — 4.3 s of a 3:52 film cost two 110-s calls one after
    another, a 35-min film twelve or more — then validated in film order (variety needs the film so far), the parts with
    problems repaired side by side, and the film checked once more as a whole (its bible: no template twice in a row,
    90 s apart). XEDIT_DIRECTOR_PAR=0 = the R11 loop (_direct_sequential)."""
    par = _par(engine, job)
    if par <= 0:
        return _direct_sequential(engine, job, pal, look, blocked, share, title, log, max_n, inventory)
    job = Path(job)
    robust_only = False
    sents, words, total, script = timed(job)
    spoken = spoken_set(script)
    fams = P.available()
    fam = fams.get(pal.get("family")) or fams["cobra"]
    blocked = list(blocked or [])
    t_start = time.time()
    pal = dict(pal, _title=title or pal.get("_title") or "", _used=used_of(pal.get("_prior") or []))
    lang = film_language(job)
    marks = chapter_marks(job)
    bible = _bible_of(pal, job)
    parts = chunks(words, total)
    share, max_n = _dialled(job, share, max_n, log)              # quality 9-10: more compositions, a higher cap,
    mt = int(_q("xedit_max_tokens", job, 10000) or 10000)       # shared by the parts; two plans a part, judged
    spread = bool(_q("xedit_spread", job, False)) and max_n > 0
    n_cand = max(1, int(_q("xedit_candidates", job, 1) or 1))
    dmax = int(_q("xedit_design_max", job, 0) or 0)
    if dmax:                                                     # per film: 6 for 20 min (10-23: 4 left a 20-min film
        dmax = max(dmax, int(round(total / 60.0 * 0.3)))         # 40 compositions and 2.4 min without one at its end)
    keep_valid = bool(_q("xedit_keep_valid", job, False))
    caps = spread_caps(parts, words, max_n) if spread else [max_n] * len(parts)
    built = [_part_prompt(engine, job, pal, fam, title, words, sents, total, blocked, share, inventory, robust_only,
                          lang, marks, a, b, cap) for (a, b), cap in zip(parts, caps)]
    if _q("xedit_short_notes", job, False):                      # quality 9-10: no runaway notes before the plan
        built = [(p + SHORT_NOTES, n) for p, n in built]
    insane = {}
    if n_cand > 1:
        people = {str(n).strip().lower() for n in ((inventory or {}).get("people") or {})}
        ctx0 = {"words": words, "pal": pal, "total": total, "blocked": blocked, "spoken": spoken, "people": people}
        firsts, calls, insane["judged"] = best_of(engine, job, pal, title, lang, parts, built, words, ctx0, log,
                                                  min(6, max(par, 1) * 2), mt, n_cand)
    else:
        firsts = _ask_all(engine, [p for p, _n in built], log, par, max_tokens=mt,
                          wants=[n for _p, n in built], spans=parts)
        calls = len(parts)
    people = {str(n).strip().lower() for n in ((inventory or {}).get("people") or {})}
    comps, all_probs, k, pending = [], [], 0, []
    for (a, b), (prompt, _n), got in zip(parts, built, firsts):
        ctx = {"words": words, "pal": pal, "range": (a, b), "total": total, "blocked": blocked, "spoken": spoken,
               "people": people}
        part, probs = [], []
        for c in got.get("compositions") or []:
            ctx["k"] = k
            norm, pr = validate(c, ctx)
            k += 1
            probs += pr
            if norm and not norm["fatal"]:
                part.append(norm)
        good = [c for c in part if not any(n.get("_bad") for n in c["nodes"])]
        good, vp = _variety(good, pal["_used"], comps, bible)
        probs += vp
        if dmax:                                                 # quality 9-10: one new-design shape <= dmax times
            good, vp = design_variety(good, comps + [g for *_x, g0 in pending for g in g0], dmax)
            probs += vp
        probs += resolve_assets(engine, job, good, look or {}, log)
        good = [c for c in good if _pictures_ok(c, log, probs)]
        for c in good:
            probs += template_problems(c)
        if probs:
            log(f"xedit director: {len(probs)} problem(s) in w{a}-w{b - 1} — one repair: " + " | ".join(probs[:4])[:400])
            pending.append(((a, b), prompt, got, probs, good))
        else:
            all_probs += probs
        comps += good if not probs else []
        pal["_used"] = used_of(comps)
    try:
        from xedit import dlc as _dlc
        late = bool(pending) and _dlc.hurry(job)
    except Exception:                                            # noqa: BLE001
        late = False
    if late:                                                     # 10-22: past XEDIT's time budget no repair round —
        log("xedit director: the time budget is spent — no repair round; the valid compositions stay")
        for _ab, _p, _got, _probs, good in pending:              # what passed validation stays, the rest goes
            keep = [x for x in (_drop_unresolved(c, log) for c in good) if x]
            keep, vp = _variety(keep, pal["_used"], comps, bible)
            comps += keep
            all_probs += _probs + vp
            pal["_used"] = used_of(comps)
        pending = []
    if pending:                                                  # the repairs, side by side
        reps = [p + "\n\n" + REPAIR.replace("[PROBLEMS]", "\n".join(f"- {x}" for x in probs[:30]))
                .replace("[PREVIOUS]", json.dumps(got, ensure_ascii=False)[:14000])
                + (TEMPLATES_KEEP.replace("[DMAX]", str(dmax)) if dmax else "")
                for _ab, p, got, probs, _g in pending]
        seconds = _ask_all(engine, reps, log, par, max_tokens=mt)   # repairs: the level's room, no salvage
        calls += len(reps)
        for ((a, b), _p, _got, _probs, good), got2 in zip(pending, seconds):
            ctx = {"words": words, "pal": pal, "range": (a, b), "total": total, "blocked": blocked, "spoken": spoken,
                   "people": people}
            if not got2.get("compositions"):                     # no usable repair: what passed the first time stays
                log("  xedit director: the repair gave nothing — keeping the compositions that were already valid")
                keep = [x for x in (_drop_unresolved(c, log) for c in good) if x]
                keep, vp = _variety(keep, pal["_used"], comps, bible)
                comps += keep
                all_probs += _probs + vp
                pal["_used"] = used_of(comps)
                continue
            part, probs2 = [], []
            for c in got2.get("compositions") or []:
                ctx["k"] = k
                norm, pr = validate(c, ctx)
                k += 1
                probs2 += pr
                if norm and not norm["fatal"]:
                    bad = [n["skill"] for n in norm["nodes"] if n.get("_bad")]
                    if bad:
                        log(f"  xedit director: composition {norm['k']} drops {', '.join(bad)} (still invalid)")
                    norm["nodes"] = [n for n in norm["nodes"] if not n.get("_bad")]
                    part.append(norm)
            part, vp2 = _variety(part, pal["_used"], comps, bible)
            probs2 += vp2
            if dmax:                                             # quality 9-10: past the cap after the repair: out
                part, vp2 = design_variety(part, comps, dmax)
                probs2 += vp2
            probs2 += resolve_assets(engine, job, part, look or {}, log)
            all_probs += probs2
            part = [x for x in (_drop_unresolved(c, log) for c in part) if x and _pictures_ok(x, log, all_probs)]
            if keep_valid:                                       # quality 9-10: what already passed every check stays
                part = keep_passed(part, good, log)
                if dmax:                                         # (the cap still holds)
                    part, _vp = design_variety(part, comps, dmax)
            comps += part
            pal["_used"] = used_of(comps)
    rounds = int(_q("xedit_critic", job, 0) or 0)
    if rounds > 0 and comps:                                     # quality 9-10: a creative critic reads the whole plan
        try:
            from xedit import dlc as _dlc
            late = _dlc.hurry(job)
        except Exception:                                        # noqa: BLE001
            late = False
        ctx0 = {"words": words, "pal": pal, "total": total, "blocked": blocked, "spoken": spoken, "people": people}
        for _r in range(rounds if not late else 0):
            try:
                comps, c2, rec = critic_round(engine, job, pal, title, lang, parts, built, words, sents, comps, ctx0,
                                              look, blocked, total, bible, log, min(6, max(_par(engine, job), 1) * 2), mt, k,
                                              dmax=dmax)
                k += 100
                calls += c2
                insane.setdefault("critic", []).append(rec)
            except Exception as e:                               # noqa: BLE001 - the plan as it is then
                log(f"xedit critic: skipped — {type(e).__name__}: {str(e)[:160]}")
                break
        pal["_used"] = used_of(comps)
    if bible:                                                    # the film as a whole: no template twice in a row,
        try:                                                     # never twice within 90 s (the later one leaves)
            from xedit import bible as BB
            drop = {kk for kk, _why in BB.problems(comps, bible)}
            for kk, why in BB.problems(comps, bible):
                log(f"  xedit director: composition {kk} left out — {why}")
            comps = [c for c in comps if c.get("k") not in drop]
        except Exception as e:                                   # noqa: BLE001 - the film as planned
            log(f"  xedit director: the film check was skipped — {type(e).__name__}: {str(e)[:120]}")
    comps = _no_overlap([c for c in comps if c.get("nodes") and not _ai_only(c, log)], log,
                        gap=0.0 if share >= 0.8 else 1.0)
    if spread and os.environ.get("XEDIT_CAP_SPREAD", "1") == "0":
        comps, spares = (thin_even(comps, max_n) if max_n else comps), []
    else:
        comps, spares = _cap(comps, max_n, total, words, log)
    for i, c in enumerate(comps):
        c["k"] = i
    for j, c in enumerate(spares):
        c.update(k=-1 - j, spare=True)
    log(f"xedit director: {len(comps)} composition(s) — " + ", ".join(f"{c['t0']:.1f}s {c['beat']}" for c in comps)
        + f" ({calls} Claude call(s) in {2 if pending else 1} round(s) of up to {par} side by side, "
        f"{time.time() - t_start:.0f} s)")
    out = {"version": VERSION, "total": round(total, 3), "compositions": comps, "problems": all_probs[:60],
           "calls": calls, "bible": bool(bible), "spares": spares}
    if insane:                                                   # quality 9-10: what the judges and the critic did
        out["insane"] = dict(insane, level=_level_label(job), share=share, max=max_n, caps=caps)
        try:
            (Path(job) / "xedit").mkdir(parents=True, exist_ok=True)
            (Path(job) / "xedit" / "insane.json").write_text(json.dumps(out["insane"], indent=1, ensure_ascii=False),
                                                             encoding="utf-8")
        except OSError:
            pass
    return out


REPLACE = """ONE composition of this film failed its quality check after rendering:
  words w[W0]-w[W1] ("[LINE]"), it used: [USED]
  why it failed: [WHY]
Write ONE new composition for the same words (w0 = [W0], w1 <= [W1]) with a DIFFERENT template (one of the ROBUST
ones: real photos + typography, strips, cards, maps, numbers — no cut-outs) or a different picture, so the failure
cannot happen again. R11: the film's own verified photos and footage are now found for every slot (PICTURES THIS
FILM HAS) — prefer a template whose frame is MOSTLY A REAL PICTURE (a photo card, a portrait, a polaroid line, a
versus, a place card, footage under a title); a template that is mostly words on a dark or flat field fails the frame
gate ("text on a flat ground") — Armáda run 1 lost 6 re-plans that way. Fill EVERY slot it lists from the spoken
words, and keep the text short (a title of 1-2 short words per line).
Return the same JSON format with exactly one composition."""


FILL = """ONE stretch of this film has NOTHING to show — no footage, no photo, no composition — words w[W0]-w[W1]
("[LINE]"): the viewer would watch a held picture for [WHY]. Design ONE composition for these words (w0 >= [W0],
w1 <= [W1]) from the ROBUST templates above: R11 prefer one whose frame is MOSTLY A REAL PICTURE (the film's own
photos and footage are found for every slot), fill EVERY slot from the spoken words (short titles, 1-2 words a line),
and do not repeat a template the film already uses. R8: the frame must be mostly PICTURE — a real photo, a map, footage or a
large drawn object; never words on a flat field; R9: build it on a REAL PERIOD PHOTOGRAPH of what the words name (an
archive photo from the story's own years), never today's picture and never one the film already shows; a big title is a name, a number with its unit or a phrase that
stands alone. Return the same JSON format with exactly one composition."""


# 10-18 (thomasb, Discord): a buyer's 28-minute video spent 7 hours in stage 2 — once the job's AI-picture and vision
# budget was gone, every re-plan still asked Claude, searched photos, made a "neutral plate" and failed ("no usable
# re-plan"), composition 59 about twenty times, 56 / 58 / 71 the same. A re-plan that cannot get a picture is skipped,
# and the same words are re-planned at most REPLAN_MAX times in one run; the stretch keeps what it has.
REPLAN_MAX = int(os.environ.get("XEDIT_REPLAN_MAX") or 2)
_REPLANS: dict = {}                     # {(job, run, w0, w1): failed re-plans}

# 10-21 (Discord: thomasb's stage 2 ran 418 min and Claude cost $33.33 on a $10 budget; JamesWatson's XEDIT > 3 h): the
# cap above counts per WORDS, but cover() and top_up() ask about a new stretch every time, and the next composition keeps
# its k until one lands — "composition 59 about twenty times" was twenty different stretches. Per RUN of a job now
# (assets' run id; xedit_early starts a new one):
#   - REPLAN_STREAK re-plans in a row whose pictures could not be sourced close the re-plans for the run (Robin's
#     server7860 log, 6 runs: the doomed one failed 16 in a row; in the 5 healthy ones a success still came after 4-5
#     but never after 6) — every 12 failures in a row of any kind as well;
#   - at most REPLAN_TOTAL re-plans a run (default 60 + 6 a minute of film: the busiest healthy run made 78 on 3:52);
#   - the video's Claude budget is asked BEFORE each re-plan with what one costs here (the meter's average) plus
#     REPLAN_RESERVE of the budget kept for what comes after XEDIT, so they stop short of the budget, not past it.
# Closed, replace() asks nothing: dlc.cover then gives the minutes the sure compositions made in code.
REPLAN_STREAK = int(os.environ.get("XEDIT_REPLAN_STREAK") or 6)
REPLAN_STREAK_ANY = int(os.environ.get("XEDIT_REPLAN_STREAK_ANY") or 12)
REPLAN_RESERVE = float(os.environ.get("XEDIT_REPLAN_RESERVE") or 0.25)
REPLAN_USD = 0.15                       # one re-plan before the meter has one (Opus list price, ~11k tokens in)
_RUNSTATE: dict = {}                    # {(job, run): {"calls", "streak", "streak_any", "closed", "skipped"}}
_RUNLOCK = threading.Lock()


def _run_key(job: Path) -> tuple:
    try:
        from xedit import assets as _A
        run = _A._run_of(job)
    except Exception:                                    # noqa: BLE001 - one run per process then
        run = ""
    return str(Path(job).resolve()), run


def _run_state(job: Path) -> dict:
    with _RUNLOCK:
        return _RUNSTATE.setdefault(_run_key(job), {"calls": 0, "streak": 0, "streak_any": 0, "closed": "",
                                                    "skipped": 0})


def replan_total(job: Path) -> int:
    """XEDIT_REPLAN_TOTAL (0 = no cap), else 60 + 6 a minute of the film."""
    raw = (os.environ.get("XEDIT_REPLAN_TOTAL") or "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    try:
        total = float(json.loads((Path(job) / "xedit" / "plan.json").read_text(encoding="utf-8")).get("total") or 0)
    except (OSError, ValueError, AttributeError):
        total = 0.0
    return 60 + int(6 * total / 60.0)


def _replan_usd(engine) -> float:
    """What one re-plan costs in this process: the meter's xedit.director calls (their average), else REPLAN_USD."""
    try:
        d = engine._meter_snapshot().get("xedit.director") or {}
        if int(d.get("calls") or 0) >= 2:
            return max(0.005, float(d.get("usd") or 0.0) / int(d["calls"]))
    except Exception:                                    # noqa: BLE001 - no meter: the list-price guess
        pass
    return REPLAN_USD


def _close(job: Path, st: dict, why: str, log) -> None:
    try:                                                 # 10-23: closed before the job had any footage (stage 2)
        from xedit import assets as _A
        blind = _A._no_footage_yet(Path(job))
    except Exception:                                    # noqa: BLE001
        blind = False
    with _RUNLOCK:
        if st["closed"]:
            return
        st["closed"] = why
        st["blind"] = bool(blind)
    log(f"  xedit: no more re-plans in this run — {why}; what is left of the film keeps its footage and the minutes "
        f"get compositions made in code (XEDIT_REPLAN_STREAK / XEDIT_REPLAN_TOTAL / XEDIT_REPLAN_RESERVE)")


def replan_open(job: Path, engine=None, log=print) -> bool:
    """May this run still ask the director for a new composition? False once the run's re-plans are closed: too many
    failed in a row, the run's cap, this run's picture budget, or the video's Claude budget (asked with the price of
    the next call and the reserve, never only after it is crossed)."""
    st = _run_state(job)
    if st["closed"]:
        return False
    cap = replan_total(job)
    if cap and st["calls"] >= cap:
        _close(job, st, f"{st['calls']} re-plans asked (the cap for this film is {cap})", log)
        return False
    try:
        from xedit import assets as _A
        lg = _A.ledger(job)
        if lg.get("vision", 0) >= _A.MAX_VISION and lg.get("ai_images", 0) >= _A.MAX_AI:
            _close(job, st, f"this run's picture budget is used up (vision {lg.get('vision')}, AI pictures "
                            f"{lg.get('ai_images')})", log)
            return False
    except Exception:                                    # noqa: BLE001 - no ledger: decide on the rest
        pass
    try:
        if engine is not None and hasattr(engine, "budget_left"):
            b = engine.budget_usd() if hasattr(engine, "budget_usd") else None
            est = _replan_usd(engine) + (REPLAN_RESERVE * float(b) if b else 0.0)
            if not engine.budget_left("xedit.replan", est):
                _close(job, st, f"the next one would take this video's Claude spend past {100 - REPLAN_RESERVE * 100:.0f} %"
                                f" of its ${float(b or 0):.2f} budget", log)
                return False
    except Exception:                                    # noqa: BLE001 - a budget never stops a step by accident
        pass
    return True


def _replan_blocked(job: Path, comp: dict, log, engine=None) -> bool:
    """True when this re-plan cannot help or may not be paid for: the run's re-plans are closed (replan_open: a streak
    of failures, the run's cap, the picture budget, the Claude budget before it is crossed), or these words failed
    REPLAN_MAX times in this run."""
    if not replan_open(job, engine, log):
        st = _run_state(job)
        with _RUNLOCK:
            st["skipped"] += 1
        return True
    k = _run_key(job) + (int(comp.get("w0", -1)), int(comp.get("w1", -1)))
    if _REPLANS.get(k, 0) >= REPLAN_MAX:
        log(f"  xedit replace: composition {comp.get('k')} — skipped, these words failed {_REPLANS[k]} re-plans already")
        return True
    return False


def _replan_asked(job: Path) -> None:
    st = _run_state(job)
    with _RUNLOCK:
        st["calls"] += 1


def _replan_failed(job: Path, comp: dict, pictures: bool = False, log=print) -> None:
    k = _run_key(job) + (int(comp.get("w0", -1)), int(comp.get("w1", -1)))
    _REPLANS[k] = _REPLANS.get(k, 0) + 1
    st = _run_state(job)
    with _RUNLOCK:
        if st.get("aside"):                              # e5: the picture bank's re-plans (streak_aside) never close
            return                                       # the re-plans stage 3's gates, top-up and cover rely on
        st["streak_any"] += 1
        if pictures:
            st["streak"] += 1
        n, n_any = st["streak"], st["streak_any"]
    if REPLAN_STREAK and n >= REPLAN_STREAK:
        _close(job, st, f"{n} re-plans in a row found no pictures", log)
    elif REPLAN_STREAK_ANY and n_any >= REPLAN_STREAK_ANY:
        _close(job, st, f"{n_any} re-plans in a row gave nothing usable", log)


def _replan_landed(job: Path) -> None:
    st = _run_state(job)
    with _RUNLOCK:
        if st.get("aside"):                              # e5: neither counted nor reset (streak_aside)
            return
        st["streak"] = st["streak_any"] = 0


@contextlib.contextmanager
def streak_aside(job: Path):
    """e5 (XEDIT_EARLY_AT=bank, dlc.finish_pending / the bank's top-up): the re-plans made inside — beside the footage
    step, before any gate — are asked and capped as every other (replan_open, REPLAN_MAX, REPLAN_TOTAL), but their
    failures never count towards REPLAN_STREAK / REPLAN_STREAK_ANY and a success never resets them: six waiting
    pictures that never came must not close the run's re-plans for stage 3's gates (tonight: 21 gate re-plans). In
    the plan the same picture failures are the part repair's, which never counts either."""
    st = _run_state(job)
    with _RUNLOCK:
        st["aside"] = int(st.get("aside") or 0) + 1
    try:
        yield
    finally:
        with _RUNLOCK:
            st["aside"] = max(0, int(st.get("aside") or 1) - 1)


def reopen_blind(job: Path, log=print) -> bool:
    """S3-02 (d), XEDIT_CLOCK=footage: re-plans this run closed while the job had NO footage yet (Concorde's stage-2
    pass: "6 re-plans in a row found no pictures" — no clip existed; stage 3 then dropped its 11 stills-gate failures
    "not asked") are opened again once the footage is there. True when they were."""
    st = _run_state(job)
    try:
        from xedit import assets as _A
        if _A._no_footage_yet(Path(job)):
            return False
    except Exception:                                    # noqa: BLE001
        return False
    with _RUNLOCK:
        if not (st.get("closed") and st.get("blind")):
            return False
        why = st["closed"]
        st.update(closed="", blind=False, streak=0, streak_any=0)
    log(f"  xedit: re-plans open again — they were closed before the job had footage ({why})")
    return True


def replan_stats(job: Path) -> dict:
    """{"calls", "closed", "skipped"} of this run's re-plans (for the XEDIT summary line)."""
    st = _run_state(job)
    return {"calls": st["calls"], "closed": st["closed"], "skipped": st["skipped"]}


def replace(engine, job: Path, pal: dict, comp: dict, why: list, look: dict = None, blocked: list = None,
            title: str = "", log=print, inventory: dict = None, robust_only: bool = True, ask: str = None):
    """A failed composition re-planned ONCE (another skill / picture), validated and its assets resolved — or None.
    R7: `ask` replaces the REPLACE text (the stage-3 top-up of a stretch with nothing to show, dlc.top_up)."""
    job = Path(job)
    try:                                         # d3 (XEDIT_CEILING): past this run's time budget no new director round
        from xedit import dlc as _dlc            # starts — whoever asks (a top-up, a minute's cover); the cover's cold
        if _dlc.ceiling(job, comp, log):         # open keeps its own (XEDIT_COLD_OPEN_ALWAYS). Not a failure: no streak
            st = _run_state(job)
            with _RUNLOCK:
                st["skipped"] += 1
            return None
    except Exception:                            # noqa: BLE001 - asked as before then
        pass
    if _replan_blocked(job, comp, log, engine):
        return None
    sents, words, total, script = timed(job)
    fams = P.available()
    fam = fams.get(pal.get("family")) or fams["cobra"]
    w0, w1 = int(comp["w0"]), int(comp["w1"])
    a, b = max(0, w0 - 2), min(len(words), w1 + 3)
    line = " ".join(str(words[i]["w"]) for i in range(w0, min(len(words), w1 + 1)))
    acts = pal.get("grades") or {}
    prompt = (PROMPT.replace("[TITLE]", title or "").replace("[FAMILY_LABEL]", fam["label"])
              .replace("[CAMERA]", pal.get("camera") or fam["camera"])
              .replace("[G1]", str(acts.get("act1") or "none")).replace("[G2]", str(acts.get("act2") or "none"))
              .replace("[G3]", str(acts.get("act3") or "none")).replace("[SKILLS]", new_skills_menu(pal))
              .replace("[TEMPLATES]", templates_menu(pal, inventory, robust_only))
                  .replace("[INVENTORY]", inventory_text(inventory))
                  .replace("[THIN]", thin_text(job, words, a, b)).replace("[LANG]", film_language(job))
              .replace("[COUNT]", "1").replace("[MIN]", "2").replace("[MAX]", "5")
              .replace("[BLOCKED]", "(none)").replace("[SIGNATURE]", "-")
              .replace("[NARRATION]", narration_text(sents, words, a, b, chapter_marks(job))).replace("[HOOK_S]", "0")
              .replace("[GAP_RULE]", ""))
    prompt = _fill(prompt, _rules(pal, job))
    prompt += "\n\n" + ((ask or REPLACE).replace("[W0]", str(w0)).replace("[W1]", str(w1)).replace("[LINE]", line[:200])
                         .replace("[USED]", ", ".join(n["skill"] for n in comp.get("nodes") or []) or "-")
                         .replace("[WHY]", "; ".join(why)[:600]))
    _replan_asked(job)
    got = _ask(engine, prompt, log, max_tokens=4000)
    ctx = {"words": words, "pal": pal, "range": (a, b), "total": total, "blocked": list(blocked or []),
           "spoken": spoken_set(script), "k": comp["k"],
           "people": {str(n).strip().lower() for n in ((inventory or {}).get("people") or {})}}
    why_not = []
    for c in got.get("compositions") or []:
        norm, pr = validate(c, ctx)
        if not norm or norm["fatal"]:
            why_not += pr[:3] or ["not valid"]
            continue
        unsaid = [x for x in pr if "never says" in x]
        if unsaid:                                   # R11: a re-plan with unsaid / translated words is no re-plan
            why_not += unsaid[:2]
            continue
        over = _variety([norm], pal.get("_used") or {}, [], _bible_of(pal, job))[1]
        if over:                                     # R11: the film already shows that template twice
            why_not += over[:1]
            continue
        norm["nodes"] = [n for n in norm["nodes"] if not n.get("_bad")]
        resolve_assets(engine, job, [norm], look or {}, log, cold=str(comp.get("beat") or "") == "intro")
        norm = _drop_unresolved(norm, log)
        if norm and norm.get("nodes") and not _pictures_ok(norm, log, why_not):
            continue
        if norm and norm.get("nodes"):
            norm["k"] = comp["k"]
            norm["replaced"] = True
            _replan_landed(job)
            log(f"  xedit {'fill' if ask else 'replace'}: composition {comp['k']} -> "
                f"{norm.get('template') or '+'.join(n['skill'] for n in norm['nodes'])}")
            return norm
        why_not.append("its pictures could not be sourced")
    log(f"  xedit replace: composition {comp['k']} — no usable re-plan ({'; '.join(why_not)[:240] or 'empty answer'})")
    _replan_failed(job, comp, pictures="its pictures could not be sourced" in why_not, log=log)
    return None


# ── spec: one composition -> the XCOMP spec ────────────────────────────────────────────────────────────────────────
_FONT_FILES = None


def _font_file(family: str, weight: int = 400):
    global _FONT_FILES
    if _FONT_FILES is None:
        try:
            _FONT_FILES = json.loads((HERE / "kit.json").read_text(encoding="utf-8")).get("fonts") or []
        except (OSError, ValueError):
            _FONT_FILES = []
    best = None
    for fam, f, w, style in _FONT_FILES:
        if fam == family and style == "normal":
            lo, _, hi = str(w).partition(" ")
            if int(lo) <= weight <= int(hi or lo) or best is None:
                best = f
    for d in (FRONTIER / "assets" / "fonts", FRONTIER / "assets" / "kits" / "fonts"):
        if best and (d / best).exists():
            return d / best
    return None


def text_width(text: str, family: str, size: float, weight: int = 400) -> float:
    """Pixel width of one line at `size` (PIL with the kit's own font file; ~0.55 em a glyph without it)."""
    f = _font_file(family, weight)
    if f:
        try:
            from PIL import ImageFont
            ft = ImageFont.truetype(str(f), max(8, int(size)))
            try:
                ft.set_variation_by_axes([weight])
            except Exception:                                    # noqa: BLE001 - not a variable font
                pass
            return float(ft.getlength(str(text)))
        except Exception:                                        # noqa: BLE001
            pass
    return 0.55 * size * len(str(text))


def fit_size(lines, family: str, size: float, max_w: float, weight: int = 400, lo: float = 48) -> int:
    lines = [lines] if isinstance(lines, str) else list(lines or [])
    widest = max([text_width(s, family, size, weight) for s in lines] or [0])
    return int(max(lo, min(size, size * max_w / widest))) if widest > 0 else int(size)


def _bbox(path: str) -> list:
    """The opaque part of a cut-out in fractions [x0, y0, x1, y1] (alpha > 40)."""
    from PIL import Image
    try:
        im = Image.open(path)
        if im.mode != "RGBA":
            return [0, 0, 1, 1]
        bb = im.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
        return [bb[0] / im.width, bb[1] / im.height, bb[2] / im.width, bb[3] / im.height] if bb else [0, 0, 1, 1]
    except OSError:
        return [0, 0, 1, 1]


def fit_person(rec: dict, face_y: float = 0.36, face_h: float = 0.1, bottom: float = 1.03, max_face: float = 0.26):
    """(params) that place a cut-out person so its bottom edge never shows inside the frame: the face at face_y with
    a face height big enough that the cut-out's bottom lands below the frame, or — no face found / a full figure —
    placed by height with its feet/bust edge off the bottom."""
    from xedit import xcomp
    fi = xcomp.face_info(Path(rec["src"])) if rec else None
    bb = _bbox(rec["src"]) if rec else [0, 0, 1, 1]
    if not fi:
        return {"by": "height", "h_frac": 0.86, "bottom": bottom}
    x, y, w, h = fi["box"]
    cy = y + h / 2
    below = max(0.02, bb[3] - cy)                     # cut-out bottom under the face centre, in picture heights
    need = (bottom - face_y) * h / below              # face height (frame fraction) that puts the bottom at `bottom`
    if need <= max_face:
        return {"by": "face", "face_y": face_y, "face_h": round(max(face_h, need), 4)}
    if bb[3] < 0.97:                                  # a whole figure (feet inside the picture): stand it on the floor
        return {"by": "height", "h_frac": 0.88, "bottom": 0.97}
    return {"by": "face", "face_y": round(max(0.22, bottom - max_face * below / h), 3), "face_h": max_face}


def _act_grade(pal: dict, t: float, total: float) -> str:
    g = pal.get("grades") or {}
    f = t / max(1.0, total)
    return str(g.get("act1" if f < 0.34 else "act2" if f < 0.72 else "act3") or "none")


def spec_of(comp: dict, pal: dict, total: float, words: list = None) -> dict:
    """The XCOMP spec of a composition (images from comp["recs"]; node times from the word clock). A library template
    expands through xedit/library/expand.py with the video's brand."""
    if comp.get("template"):
        LX = _lib()
        spec = LX.expand(comp["template"], template_slots(comp), brand=lib_brand(pal.get("brand") or {}),
                         dur=round(float(comp["t1"]) - float(comp["t0"]), 3), t0=0.0, strict=False,
                         options=comp.get("options") or {})
        spec["seed"] = 11 + int(str(comp.get("k") or 0).lstrip("t") or 0) * 7
        for n in spec.get("timeline") or []:                     # each strip line once (the 10-15 gate: "the same
            if n.get("skill") == "doc_strips_float" and isinstance(n.get("lines"), list):   # label twice, overlapping")
                n["n"] = max(1, len(n["lines"]))
            if n.get("skill") == "highlighter_swipe" and comp.get("word_times"):   # PAGES: every printed word marked
                n["times"] = [list(map(float, x)) for x in comp["word_times"]]    # as the voice says it
        return spec
    fams = P.available()
    fam = fams.get(comp["family"]) or fams["cobra"]
    recs = comp.get("recs") or {}
    t0, t1 = float(comp["t0"]), float(comp["t1"])
    D = round(t1 - t0, 3)
    font = (pal.get("fonts") or {}).get("title") or "EB Garamond"
    images = {}
    for aid, r in recs.items():
        person = r.get("kind") in ("person", "face")
        images[aid] = {"src": r["src"], "person": person, "max": 1800 if person else 2400}
    kit_imgs = fam.get("kit_images") or (KIT_IMAGES.get(comp["family"]) or {})
    for kid, f in kit_imgs.items():                              # the family's own generic props (AI, no people)
        if kid not in images and (HERE / f).exists():
            images[kid] = {"src": str(HERE / f), "max": 1400}
    tl = [dict(g) for g in fam.get("globals") or []]
    nodes = sorted(comp["nodes"], key=lambda n: n["w"])
    times = []
    for i, n in enumerate(nodes):
        t = 0.0 if i == 0 else max(0.0, (_onset(words, n["w"]) - LEAD - t0) if words else 0.0)
        times.append(round(min(t, max(0.0, D - 0.3)), 3))
    worlds = [i for i, n in enumerate(nodes) if P.contract(n["skill"])["role"] == "world"]
    grade_now = _act_grade(pal, t0, total)
    for i, n in enumerate(nodes):
        sk, c = n["skill"], P.contract(n["skill"])
        reg = (P._registry().get(sk) or {})
        t = times[i]
        nxt_world = next((times[j] for j in worlds if j > i), None)
        if c["role"] == "world":
            dur = (nxt_world if nxt_world is not None else D) - t
        else:
            d = float(reg.get("duration") or c["dur"][0])
            dur = min(max(d, c["dur"][0]), c["dur"][1], max(0.2, D - t))
        if sk in CUT_TRANSITIONS and nxt_world is not None:      # the cut lands exactly on the next poster
            t = round(max(0.0, nxt_world - dur), 3)
        node = {k: v for k, v in n.items() if not k.startswith("_") and k != "w"}
        node.update(t=t, dur=round(max(0.2, dur), 3))
        _family_params(node, sk, comp, pal, recs, font, grade_now, D, t, i == 0)
        if pal.get("brand"):                                     # ONE identity: the video's brand fonts/colours
            from xedit import brand as _B
            node.update(_B.node_colors(sk, pal["brand"]))
        tl.append(node)
    post = {"grade": [{"t": 0, "preset": "none"}]}
    post.update(fam.get("texture") or {})
    spec = {"duration": D, "seed": 11 + int(comp.get("k") or 0) * 7, "packs": list(fam["packs"]), "images": images,
            "camera": [{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1}], "timeline": tl, "post": post}
    for k2, v in (fam.get("keys") or {}).items():
        if k2 == "post":
            spec["post"].update(v)
        else:
            spec[k2] = v
    return spec


def _family_params(node: dict, sk: str, comp: dict, pal: dict, recs: dict, font: str, grade: str, D: float, t: float,
                   first: bool) -> None:
    """Defaults that make a director node right for a composition cut into a documentary (in place)."""
    rem = max(0.3, D - t)
    if sk == "diorama_scene":
        node.setdefault("grade", grade)
        if not node.get("grade"):
            node["grade"] = grade
        node["occluder"] = "tree" if node.get("occluder") == "tree" else None
        if node.get("particles") not in ("dust", "snow", "ash", "embers", "leaves"):
            node["particles"] = None
        node["fade_in"] = 0.12 if first else 0.0
        node["replace"] = True
        node.setdefault("push", 0.035)
        node.setdefault("drift", 6 if any(x["skill"] in SMALL_TEXT | NAME_TEXT for x in comp["nodes"]) else 12)
        if node.get("subject") in recs:
            node.update(fit_person(recs[node["subject"]], face_y=0.36, face_h=0.11))
            node.setdefault("subject_x", 0.42)
        else:                                   # a place on its own: the photo IS the picture — sharp, not a backdrop
            node["subject"] = None
            node.update(plate_z=1.6, plate_dof=0.0)
    elif sk == "rise_in_subject" and node.get("subject") in recs:
        node.update(fit_person(recs[node["subject"]], face_y=0.4, face_h=0.12, bottom=1.04))
    elif sk == "swap_wipe":
        node.setdefault("grade_b", grade if grade != "none" else "dusk_gold")
        if node.get("subject_b") in recs:
            fp = fit_person(recs[node["subject_b"]])
            node["anchor_bottom"] = fp.get("by") == "face" and fp.get("face_h", 0) > 0.11
    elif sk == "occluder_pan":
        nx = node.get("next") if isinstance(node.get("next"), dict) else {}
        nn = {"plate": nx.get("plate") if nx.get("plate") in recs else None,
              "subject": nx.get("subject") if nx.get("subject") in recs else None,
              "grade": nx.get("grade") if nx.get("grade") in GRADES else grade, "occluder": None, "particles": None,
              "push": 0.03, "drift": 8, "occluder_side": "left"}
        if nn["subject"]:
            nn.update(fit_person(recs[nn["subject"]]))
        node["next"] = nn
    elif sk == "tilt_to_flatlay":
        nx = node.get("next") if isinstance(node.get("next"), dict) else {}
        props = [p for p in (nx.get("props") or []) if p in recs][:8]
        node["next"] = {"props": props, "ground": nx.get("ground") if nx.get("ground") in recs else None,
                        "dur": round(rem, 3), "grade": "warm_film"}
    elif sk in ("glow_serif_title",):
        node["font"] = font
        node["size"] = fit_size(node.get("text") or "", font, 205, 0.86 * 1920, 500)
    elif sk == "type_date":
        node["font"] = font
        node["pos"] = [0.1, 0.88]
        node["size"] = fit_size(node.get("text") or "", font, 132, 0.78 * 1920, 500)
    elif sk == "stack_name_cascade":
        node["font"] = font
        lines = [str(x) for x in node.get("lines") or []][:3]
        node["lines"] = lines
        node["size"] = fit_size(lines, font, 205, (0.96 - 0.47) * 1920 - 80, 600)
    elif sk == "doc_strips_float":
        node["lines"] = [str(x) for x in node.get("lines") or []][:10]
        node.update(seal=0, globe=False, hold=round(max(1.2, rem - 0.2), 2), n=max(1, len(node["lines"])))
    elif sk == "floating_doc_card":
        node.update(fields=None, title="", name="")
    elif sk == "bars_close":
        node.setdefault("hold", min(0.7, max(0.2, rem - 1.0)))
    elif sk == "gb_date_card":
        node["month"] = str(node.get("month") or "").upper()
        node.update(day2=str(node.get("day") or ""), tear_at=round(D + 5.0, 2))     # one spoken day: no tear to another
    elif sk.startswith("gb_") or sk in ("letter_pop_rise", "typewriter_smear_reveal", "redaction_memo"):
        for k in ("title", "name", "role", "month", "left_tag", "right_tag", "text"):
            if isinstance(node.get(k), str):
                node[k] = node[k].upper()
        if isinstance(node.get("lines"), list) and sk == "redaction_memo":
            node["lines"] = [str(x).upper() for x in node["lines"]][:4]
    elif sk == "ember_caption":
        ls = node.get("lines") or []
        if ls and isinstance(ls[0], str):
            node["lines"] = [{"text": s, "cap": 0.06 if i < len(ls) - 1 else 0.085, "weight": 500 if i < len(ls) - 1
                              else 700} for i, s in enumerate(ls[:3])]
    elif sk == "ember_scene":
        ppl = []
        for p in node.get("people") or []:
            src = p.get("src") if isinstance(p, dict) else p
            if src in recs:
                ppl.append({"src": src, "x": float((p or {}).get("x", 0.5)) if isinstance(p, dict) else 0.5,
                            "y": 1.05, "h": 0.75, "z": 0.94})
        node["people"] = ppl[:3]
