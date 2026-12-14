# -*- coding: utf-8 -*-
"""fast/sources.py — the SHOT SUPPLY of the FAST style (SURGE): a real picture for every cut of a 120-150 changes/min
edit, never the same frames twice (Robin's never-repeat rule; bible FAST_STYLE.md §6 + §13.3).

The FAST timeline is RHYTHM-FIRST (cuts every 0.4-0.7 s); each shot carries the most concrete noun spoken inside its
span. This module turns that cut list into media:

  topics      every noun -> how many pictures / seconds it needs, its picture class (§6), which sources to ask
  sources     (1) YouTube through youtube.py (search, proxy route, info file): ONE section download -> its own cuts
                  (youtube._cuts) -> a logo window per section + burned-in text bands per scene (youtube helpers) ->
                  0.3-3 s pieces; a 2nd/3rd slice of one continuous scene only when it LOOKS different
              (2) Pexels video + photo (PEXELS_API_KEY)
              (3) Wikipedia page images (Commons-hosted = free licence only) + Commons search — the literal-noun
                  source for real people, places, companies
              (4) archive.org free films (archiveorg.py) for eras / events
  dedupe      look features (youtube._look_feats / same_look) + a 64-bit dHash over every piece of the job
  judge       contact sheets of 12 cells (picture + its lower 30 % zoomed 2x, for subtitles) -> footjudge.ask
              (Gemini, then the OpenLux relay, then Claude): shows, match literal / illustrative / generic / wrong
              (judged on what is VISIBLE), overlay text + where, ok; a description naming another of the film's
              names is "wrong"
  salvage     a channel bug the eyes place in a corner: every piece of that source is re-cut with it out
  2nd pass    a noun thin on literal pictures asks the sources it has not asked yet, judged the same way
  assign      per shot: match > class source preference > length fit > source spread; bursts get N distinct
              same-noun pictures; nothing is used twice
  report      literal / illustrative / generic / missing per shot, per source, spend, cache hits
  rules (fix-sources 10-14, review of the v6 sample; _unfit / _blocked / face_rule / identity_pass):
              a FILE shows once (a stock clip / photo once; a YouTube / Archive video 1 scene per 45 s, 12 s apart,
              once in the hook); a stranger's face never stands for the story's people (YuNet faces + the judge's
              "person" flag under era / event / abstract / object nouns, specific groups, the hook, portrait-size
              faces anywhere); under a person noun the face must BE that person (SFace vs the Wikipedia lead photo)
              and the source must name them; staged stock with people is out; a named place / company shows its
              name or comes from a source that names it, and never another place (place_clash on the Commons
              description); no other brand on a non-literal picture; no name built on the noun's word ("Silicon
              Valley" under "silicon"); never another creator's video on this story; a still under 1280 px is a
              1-4 f burst image only; a portrait a 16:9 crop would cut becomes a card on the family's ground
  literal (r3 10-14, Robin: "sometimes I don't know what is on screen"; v2 47/102 literal): the eyes are strict
              (literal = the thing is the main subject, big, near the middle; "junk" = other brands / signs /
              sign fragments / casino / merch / burned-in titles / CGI; "names" = every readable name), a verified
              face (SFace) under a person noun is literal; a noun under LITERAL_WANT literal units asks every
              source again, deeper (Commons category of the name, 40 Pexels results); a picture of another noun is
              judged again for the noun that borrows it (cross_judge); assign never takes "illustrative" when a
              literal picture is eligible; report literal_by_kind / not_literal

API
    supply(cutlist, job, engine=None, title="", budget=None, sources=None, judge_on=True, log=print, workers=3,
           remember=False, keep_raw=False) -> dict
        cutlist: [{id, t0, t1 | f_in, f_out, kind, noun, desc, class, entity, words, n, frames, reveal}] or
                 {"items"|"shots"|"edl": [...]} (fast/timeline.plan items work as they are: src canvas / fx / doc /
                 composite / owned:* / kit:* and kind breath are other builders' and skipped).
        returns {"shots": [{id, t0, t1, kind, noun, class, n, status, media: [{path, type, in, dur, frames, source,
                 src_id, src_t, match, shows, credit, url, piece}]}], "report": {...}} and writes
                 <job>/fast/sources/{supply,report,pool}.json.
        media: `path` is a muted 1920x1080 30 fps BT.709 clip that starts at 0 (type video; play it from `in`, the
        centred stretch the shot needs — never loop it) or a 16:9 JPEG with push room (type image); `frames` = the
        burst image's length; `match` literal | illustrative | generic | unjudged | borrowed-<match>.
        status per shot: literal / illustrative / generic (the median of its media) or missing (the timeline fills it
        with a canvas / kit card); a burst short of pictures says "(got/n)".

    media_map(result) -> {item id | "<id>.<j>": {path, type, ss}}  — fast/timeline.render_cuts' media argument
    prune(job) -> MB    after delivery: unused pieces, raw downloads and contact sheets go

CLI
    /usr/bin/python3 fast/sources.py <job_dir> <cutlist.json> [--title T] [--no-judge] [--sources yt,pexels,wiki,ia]
Heavy work (yt-dlp sections, ffmpeg pieces) runs at nice 10; on the shared Mac start it through
    /usr/bin/python3 ~/pharos3d/gpurun.py fast-sources nice -n 10 /usr/bin/python3 fast/sources.py ...
"""
import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SRC_V = 11                                    # bump when a piece's cut or the judge prompt changes for the same input
#                                               (r3 10-14: strict literal, "junk" + "names" fields)
FPS = 30
W, H = 1920, 1080
PIECE_MIN_S = 0.30                            # the shortest clean scene that still gives a piece
SLICE_S = 1.5                                 # a slice of a long, changing scene
PIECE_MAX_S = 3.0                             # one piece never runs longer (a hold is 1.3-2.9 s)
SECTION_S = float(os.environ.get("FAST_SRC_SECTION_S", "50"))     # seconds of one YouTube / Archive video cut
OVERSUPPLY = float(os.environ.get("FAST_SRC_OVERSUPPLY", "2.2"))  # candidates per needed picture (judge losses)
TILE_W, TILE_H, TILES = 400, 225, 12          # one contact sheet = 12 cells = one vision call
UA = {"User-Agent": "Frontier/6 (fast sources; footage research)"}

# §6: the picture class of a noun -> the sources asked, best first (the literal-noun rule: a named person, company or
# place comes from Wikipedia / YouTube, a thing from stock macros)
CLASS_SOURCES = {
    "person":  ("wiki", "yt", "ia"),
    "company": ("yt", "wiki", "pexels"),
    "place":   ("pexels", "yt", "wiki"),
    "event":   ("yt", "ia", "wiki"),
    "era":     ("ia", "yt", "wiki"),
    "product": ("yt", "pexels", "wiki"),
    "money":   ("pexels", "yt"),
    "object":  ("pexels", "yt", "wiki"),
    "tech":    ("pexels", "yt"),
    "nature":  ("pexels", "yt"),
    "people":  ("pexels", "yt"),
    "abstract": ("pexels", "yt"),
}
DEFAULT_BUDGET = {
    "yt_videos": 0,           # 0 = auto: one video per 3.5 s of film, at least 4
    "yt_mb": 900,             # MB of YouTube sections (the residential proxy is paid per GB)
    "pexels_calls": 140,      # Pexels allows 200/h (r3 10-14: 80 -> 140, the literal second pass asks every noun again)
    "pexels_videos": 0,       # 0 = auto: one per 2 s of film
    "pexels_mb": 700,
    "wiki_calls": 180,        # (r3 10-14: + Commons categories of named things)
    "ia_videos": 3,
    "vision_calls": 100,      # contact sheets (r3 10-14: a strict re-judge + borrowed pictures judged for their new noun)
    "audit_calls": 240,       # fix-v4 10-14: 5 looks per held shot (the pick + alternatives vs the words said)
    "pieces_per_video": 40,
}
MATCH_RANK = {"literal": 3, "illustrative": 2, "generic": 1, "unjudged": 1, "wrong": -9}
SKIP_KINDS = {"canvas", "kit", "breath", "composite", "type", "title", "card", "black", "paper", "slam"}
NOT_MINE = {"canvas", "fx", "composite", "doc", "graphic", "color"}   # timeline items other builders fill
_LOCK = threading.Lock()
# fix-sources 10-14 (review of the v6 sample): strangers' faces under "1993" / "three engineers", the same Pexels file
# twice 1.6 s apart, a 645-px forehead crop of Jensen Huang, an 825-px purple aerial on the payoff line
FACE_MIN = 0.09               # a face this tall (share of the frame height) is a PERSON of the story to the viewer
SINGLE_SOURCES = ("pexels", "wiki")   # one file = one shot: shown once per film, whatever slice of it
SRC_GAP_S = 12.0              # two scenes of one YouTube / Archive video at least this far apart ...
SRC_PER_S = 45.0              # ... and at most one per this many seconds of film (a 37 s film: one per video)
CARD_GROUND = "#130D11"       # a portrait whose face a 16:9 crop would cut becomes a card on this ground (surge sets it)
MIN_STILL_W = 1280            # a still under this (after its 16:9 crop) is a 1-4 f burst image only
# r3 10-14 (Robin: "sometimes I don't know what is on screen"; v2 had 47/102 literal pictures): a noun asks its sources
# again until it has this many LITERAL units per picture it needs, and a picture of another noun is judged again
# for the noun that borrows it
LITERAL_WANT = 1.3
FACE_ID = 0.45                # SFace cosine at which a big face IS the named person (literal; refs 0.63-1.0, strangers < 0.36)


def _load_env() -> None:
    """Frontier's .env into os.environ (values never printed); what the shell set wins."""
    p = ROOT / ".env"
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and v and not os.environ.get(k):
                    os.environ[k] = v
    except OSError:
        pass


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _h(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


def _rj(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _wj(p: Path, data) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


class Spend:
    """The job's budget and what was spent of it (yt_videos, yt_mb, pexels_calls, ... — DEFAULT_BUDGET's keys)."""

    def __init__(self, budget: dict, runtime: float):
        self.b = dict(DEFAULT_BUDGET, **(budget or {}))
        if not self.b["yt_videos"]:
            # fix-sources 10-14: a short film takes ONE scene per video (the per-file rule), so it needs twice the videos
            self.b["yt_videos"] = max(4, int(math.ceil(runtime / 3.5)) * (2 if runtime < 120 else 1))
        if not self.b["pexels_videos"]:
            self.b["pexels_videos"] = max(6, int(math.ceil(runtime / 1.2)))   # (r3 10-14: was /2.0)
        self.n = {k: 0.0 for k in self.b}
        self.n.update(cache_hits=0, refused=0)

    def ok(self, key: str, add: float = 1.0) -> bool:
        with _LOCK:
            return self.n.get(key, 0) + add <= self.b.get(key, 1e9)

    def take(self, key: str, add: float = 1.0) -> bool:
        with _LOCK:
            if self.n.get(key, 0) + add > self.b.get(key, 1e9):
                return False
            self.n[key] = self.n.get(key, 0) + add
            return True

    def note(self, key: str, add: float = 1.0) -> None:
        with _LOCK:
            self.n[key] = self.n.get(key, 0) + add

    def summary(self) -> dict:
        return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in self.n.items()}


# ── the cut list -> shots -> topics ──────────────────────────────────────────────────────────────────────────────
_MONEY = re.compile(r"[$€£]|\b(dollars?|money|cash|banknotes?|bills|coins?|wealth|fortune|profits?|revenue|salary|"
                    r"price|debt|billions?|millions?|trillions?|korun|złot|euros?)\b", re.I)
_TECH = re.compile(r"\b(ai|chips?|software|computers?|code|internet|servers?|data|algorithms?|robots?|phones?|"
                   r"smartphones?|screens?|apps?|semiconductors?|gpus?|processors?|network)\b", re.I)
_NATURE = re.compile(r"\b(ocean|sea|forest|mountains?|river|storm|sky|sun|earth|planet|space|galaxy|stars?|desert|"
                     r"volcano|weather|ice|fire)\b", re.I)
_PEOPLE = re.compile(r"\b(people|crowds?|workers?|employees|engineers|experts|children|families|everyone|investors|"
                     r"traders|customers|users|scientists|soldiers)\b", re.I)
_YEAR = re.compile(r"\b(1[6-9]\d\d)\b")
STOP = set("""a an the and or but so of to in on at by for with from into onto over under as is are was were be been
it its this that these those he she they them his her their we you your i me my our us not no do does did have has
had will would can could should may might must just only also very more most than then there here what which who
whom whose when where why how all any some every each one about up out if because while again ever never""".split())


def guess_class(noun: str, desc: str = "") -> str:
    """§6 picture class when the director gave none (a fallback; the director's class wins)."""
    text = f"{noun} {desc}"
    if _YEAR.search(text):
        return "era"
    if _MONEY.search(text):
        return "money"
    words = [w for w in re.findall(r"[\w'-]+", noun) if w]
    caps = [w for w in words if w[:1].isupper() and w.lower() not in STOP]
    if caps and len(caps) == len(words):
        if re.search(r"\b(founder|ceo|president|man|woman|he|she|his|her|born|portrait|actor|singer)\b", desc, re.I):
            return "person"
        if re.search(r"\b(city|country|island|river|mountain|capital|state|region)\b", desc, re.I):
            return "place"
        return "company"
    if _TECH.search(text):
        return "tech"
    if _NATURE.search(text):
        return "nature"
    if _PEOPLE.search(text):
        return "people"
    return "object"


def _num(x, default=0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def shots_of(cutlist) -> list:
    """The cut list (timeline EDL items or plain dicts) as shots that want a picture, in film order."""
    rows = cutlist
    if isinstance(cutlist, dict):
        rows = cutlist.get("items") or cutlist.get("shots") or cutlist.get("edl") or []
    out = []
    for k, r in enumerate(rows or []):
        if not isinstance(r, dict):
            continue
        kind = str(r.get("kind") or "footage").lower()
        src = str(r.get("src") or "footage").lower()
        if (kind in SKIP_KINDS or src in NOT_MINE or src.startswith(("owned:", "kit:"))) and not r.get("needs_media"):
            continue                               # canvases, kit cards, owned energy clips, composites, documents
        t0 = _num(r["t0"]) if "t0" in r else _num(r.get("f_in")) / FPS
        t1 = _num(r["t1"]) if "t1" in r else _num(r.get("f_out")) / FPS
        noun = str(r.get("noun") or r.get("subject") or r.get("query") or "").strip()
        if t1 <= t0 or not noun:
            continue
        desc = str(r.get("desc") or r.get("search") or (r.get("query") if r.get("noun") else "") or "").strip()
        frames = r.get("frames") if isinstance(r.get("frames"), list) else []
        n = int(r.get("n") or len(frames) or 1) if kind == "burst" else 1
        out.append({"id": str(r.get("id", k)), "t0": round(t0, 3), "t1": round(t1, 3), "dur": round(t1 - t0, 3),
                    "kind": kind, "noun": noun, "desc": desc, "words": str(r.get("words") or ""),
                    "cls": str(r.get("class") or r.get("pic_class") or guess_class(noun, desc)).lower(),
                    "entity": str(r.get("entity") or "") if r.get("entity") not in (True, False) else
                    (noun if r.get("entity") else ""), "n": max(1, n), "frames": frames,
                    "reveal": bool(r.get("reveal")), "queries": r.get("queries") or {},
                    "want": "image" if kind == "burst" or src in ("still", "photo") else "video"})
    return sorted(out, key=lambda s: s["t0"])


def topic_key(noun: str) -> str:
    return " ".join(re.findall(r"[\w$€£%.,'-]+", noun.lower()))[:60]


def topics_of(shots: list) -> dict:
    """{key: {noun, desc, cls, entity, need_n, need_s, shots, queries}} — one per noun the film says."""
    tops = {}
    for s in shots:
        k = topic_key(s["noun"])
        t = tops.setdefault(k, {"key": k, "noun": s["noun"], "desc": "", "cls": s["cls"], "entity": "",
                                "need_n": 0, "need_s": 0.0, "shots": [], "queries": {}})
        t["need_n"] += s["n"]
        t["need_s"] = max(t["need_s"], s["dur"] if s["kind"] != "burst" else 0.2)
        t["shots"].append(s["id"])
        t["desc"] = t["desc"] or s["desc"]
        t["entity"] = t["entity"] or s["entity"]
        for src, q in (s.get("queries") or {}).items():
            t["queries"].setdefault(src, q if isinstance(q, list) else [q])
    return tops


_NUMWORDS = set("""zero one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty
hundred hundreds thousand thousands million millions billion billions trillion trillions half quarter a an and over
about nearly almost more than less of tens dozens dozen few several many lots""".split())
#   (r3 10-14: "tens of thousands of its chips" borrowed a "ten thousand dollar currency strap" on the word "ten")
_CURRENCY = {"usd": r"\$|dollars?|usd", "eur": r"€|euros?", "gbp": r"£|pounds? sterling|\bgbp", "jpy": r"¥|\byen\b",
             "cny": r"yuan|renminbi|rmb", "inr": r"rupees?", "pln": r"z[łl]oty|złotych", "rub": r"roubles?|rubles?",
             "krw": r"\bwon\b", "czk": r"korun|koruna|czk", "chf": r"swiss francs?", "mxn": r"pesos?"}


def currency_clash(t: dict, shows: str) -> str:
    """another currency than the money noun's in the picture (run 3: "macro close up of euro banknote" judged literal
    for "worth over $5 trillion" although the eyes' own rule says at best generic) — "" when none"""
    want = {c for c, rx in _CURRENCY.items() if re.search(rx, f'{t.get("noun")} {t.get("desc")}', re.I)}
    if not want:
        return ""
    got = {c for c, rx in _CURRENCY.items() if re.search(rx, str(shows or ""), re.I)}
    return "" if not got or got & want else sorted(got)[0]


def plain_noun(noun: str) -> str:
    """The noun without its figures ("four trillion dollars" -> "dollars", "$3M" -> "")."""
    return " ".join(w for w in re.findall(r"[A-Za-z][\w'-]*", noun) if w.lower() not in _NUMWORDS)


def clean_desc(noun: str, desc: str) -> str:
    """A search description from a timeline query: "bankrupt: headquarters facade, low angle, years" -> "bankrupt
    headquarters facade"; "years later, Three years, bankrupt" -> "years later"; the noun alone -> ""."""
    d = " ".join(str(desc or "").split())
    if ":" in d:
        head, tail = d.split(":", 1)
        d = f"{head.strip()} {tail.split(',')[0].strip()}".strip()
    elif "," in d:
        d = d.split(",")[0].strip()
    return "" if d.lower() == str(noun).lower() else d


def names_of(entity: str) -> list:
    """the proper names one noun stands for: "Jensen Huang, Chris Malachowsky and Curtis Priem" -> three people (the
    founders under "three engineers"); a one-word part means one name with '&' / 'and' in it ("Johnson & Johnson")"""
    e = " ".join(str(entity or "").split())
    parts = [p.strip() for p in re.split(r"\s*(?:,|;|&|\band\b)\s*", e) if p.strip()]
    return parts if len(parts) > 1 and all(len(p.split()) > 1 for p in parts) else ([e] if e else [])


def names_in(text: str, names: list) -> bool:
    """one of the names is in the text (all its words: "Jensen Huang" in "Jensen Huang at Computex 2016")"""
    t = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text or "")).replace("_", " ")   # "JensenHuangSC18" -> "Jensen Huang"
    have = _toks(t) | {w.lower() for w in re.findall(r"[A-Za-z]+", t)}
    return any(_toks(n) and _toks(n) <= have for n in names)


# places a noun can tie a picture to ("TSMC's factories in Taiwan": a Commons photo categorised "Phoenix, Arizona" is
# another place). Each name -> the regions it lies in; a clash = the picture names places and none of them is the noun's.
_US = ("Alabama Alaska Arizona Arkansas California Colorado Connecticut Delaware Florida Hawaii Idaho Illinois "
       "Indiana Iowa Kansas Kentucky Louisiana Maine Maryland Massachusetts Michigan Minnesota Mississippi Missouri "
       "Montana Nebraska Nevada Ohio Oklahoma Oregon Pennsylvania Tennessee Texas Utah Vermont Virginia "
       "Wisconsin Wyoming").split()          # (not Georgia / Washington: a country, a name)
_COUNTRIES = ("Taiwan|China|Japan|South Korea|North Korea|Korea|Vietnam|Thailand|Malaysia|Singapore|Indonesia|"
              "Philippines|India|Pakistan|Bangladesh|Israel|Iran|Iraq|Turkey|Egypt|Saudi Arabia|Qatar|"
              "United Arab Emirates|Russia|Ukraine|Belarus|Poland|Czechia|Czech Republic|Slovakia|Hungary|Romania|"
              "Bulgaria|Greece|Germany|Austria|Switzerland|France|Belgium|Netherlands|Luxembourg|Italy|Spain|Portugal|"
              "Ireland|United Kingdom|England|Scotland|Sweden|Norway|Finland|Denmark|Estonia|Latvia|Lithuania|"
              "Canada|Mexico|Brazil|Argentina|Chile|Colombia|Peru|Australia|New Zealand|South Africa|Nigeria|Kenya|"
              "United States").split("|")
_CITIES = {"Taiwan": "Taipei|Hsinchu|Tainan|Taichung|Kaohsiung|Taoyuan",
           "China": "Beijing|Shanghai|Shenzhen|Nanjing|Guangzhou|Wuhan|Chengdu|Tianjin|Xiamen",
           "Japan": "Tokyo|Osaka|Kyoto|Kumamoto|Yokohama", "South Korea": "Seoul|Busan|Pyeongtaek|Incheon",
           "North Korea": "Pyongyang", "Germany": "Berlin|Munich|Frankfurt|Hamburg|Dresden|Cologne|Stuttgart|Magdeburg",
           "United Kingdom": "London|Manchester|Edinburgh", "France": "Paris|Lyon|Marseille", "Czechia": "Prague|Brno",
           "Poland": "Warsaw|Krakow|Gdansk|Wroclaw", "Netherlands": "Amsterdam|Eindhoven|Veldhoven|Rotterdam",
           "Arizona": "Phoenix|Chandler|Tempe|Tucson", "Texas": "Austin|Dallas|Houston",
           "California": "Santa Clara|Silicon Valley|San Jose|San Francisco|Los Angeles|Cupertino|Palo Alto",
           "New York": "Manhattan|Brooklyn", "Vietnam": "Hanoi|Saigon|Ho Chi Minh City",
           "India": "Mumbai|Delhi|Bangalore|Bengaluru", "Israel": "Haifa|Jerusalem|Yokneam"}
_PLACE_OF = {}
for _c in _COUNTRIES:
    _PLACE_OF[_c.lower()] = {_c, "North Korea", "South Korea"} if _c == "Korea" else {_c}   # NK never takes Seoul
for _s in _US + ["New York"]:
    _PLACE_OF[_s.lower()] = {_s, "United States"}
for _c, _cs in _CITIES.items():
    for _m in _cs.split("|"):
        _PLACE_OF[_m.lower()] = set(_PLACE_OF.get(_c.lower(), {_c})) | {_m}
_PLACE_OF.update({"usa": {"United States"}, "u.s.": {"United States"}, "america": {"United States"},
                  "uk": {"United Kingdom"}, "czech republic": {"Czechia"}})
_PLACE_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(k) for k in _PLACE_OF), key=len, reverse=True)) + r")\b",
                       re.I)


def places_in(text: str) -> set:
    """the regions a text names ("Phoenix, Arizona" -> {Phoenix, Arizona, United States})"""
    out = set()
    for m in _PLACE_RE.findall(str(text or "")):
        out |= _PLACE_OF.get(m.lower(), set())
    return out


def place_clash(t: dict, provenance: str) -> str:
    """the place a picture's own source names when the noun ties it to ANOTHER one ("" = no clash)"""
    want = places_in(" ".join(str(t.get(k) or "") for k in ("noun", "desc", "entity")))
    if not want:
        return ""
    got = places_in(provenance)
    return "" if not got or got & want else sorted(got)[0]


def _spans(text: str) -> list:
    """the years a text names as (from, to): "1993" -> (1993, 1993), "1960s" -> (1960, 1969)"""
    out = []
    for y, dec in re.findall(r"\b(1[6-9]\d\d|20[0-4]\d)(s?)\b", str(text or "")):
        y = int(y)
        out.append((y, y + 9) if dec and y % 10 == 0 else (y, y))
    return out


def era_clash(t: dict, provenance: str) -> str:
    """r3 10-14: the decade a picture's own source names when the noun ties it to another time ("" = none) — run 1
    took "Bank of Computers, Circuit Boards, Wires, 1960s Tech" (judged literal) under 'In 1993'."""
    want = _spans(" ".join(str(t.get(k) or "") for k in ("noun", "desc")))
    got = _spans(provenance)
    if not want or not got:
        return ""
    near = any(a - 4 <= d and c <= b + 4 for a, b in want for c, d in got)
    return "" if near else f"{got[0][0]}" + ("s" if got[0][1] > got[0][0] else "")


def queries_of(t: dict) -> dict:
    """{source: [query]} for one topic: the director's own queries first, else built from the noun + description.
    A description already names the picture, so it goes to YouTube as is (+ b-roll / footage); a named company or
    product goes to Pexels by name first (Pexels has brand photos), a figure only by its unit."""
    noun, cls = t["noun"], t["cls"]
    desc = clean_desc(noun, t["desc"])
    q = {k: list(v) for k, v in (t.get("queries") or {}).items()}
    tail = " footage" if cls in ("person", "event", "era") else " b-roll"
    if cls == "person":
        tail = " interview footage"
    pn = plain_noun(noun)
    if t.get("entity") and cls in ("tech", "product") and pn:   # r3 10-14: "its chips" asked Pexels for snacks
        pn = " ".join([t["entity"]] + [w for w in pn.split() if w.lower() not in STOP   # -> "Nvidia chips"
                                       and w.lower() not in _toks(t["entity"])])
    yq = [desc + (" archive footage" if cls == "era" else tail)] if desc else []
    if cls == "person" and names_of(t.get("entity")):    # "<Name> portrait photo wearing ..." finds no video at all
        yq = [f"{n} interview" for n in names_of(t.get("entity"))[:2]] + yq
    # (fix-sources 10-14: an abstract phrase by its own words found "30 ROLLS IN 30 DAYS" for "thirty days from going
    #  broke" — an abstract noun goes to YouTube by the director's concrete description only)
    if not desc or (pn and pn.lower() not in desc.lower() and cls not in ("money", "era", "abstract")):
        yq.append((noun if cls != "money" else pn or noun) + {"company": " headquarters b-roll"}.get(cls, tail))
    lead = [w for w in re.findall(r"[A-Za-z][\w'-]*", noun) if w.lower() not in STOP and w.lower() not in _NUMWORDS]
    if cls == "people" and len(lead) >= 3:         # fix-sources 10-14: "Crypto miners emptied the shelves" -> the
        yq = [" ".join(lead[:2]) + " b-roll"] + yq   # doers first ("Crypto miners"), not the desc's warehouse
    q.setdefault("yt", yq)
    plain = " ".join(w for w in re.findall(r"[\w'-]+", desc) if not (w[:1].isupper() and cls in ("person", "company")))
    named = bool(t.get("entity")) or bool(re.match(r"[A-Z0-9]", noun))   # sample 10-14: by its name only when it is
    #   a NAMED product (Pexels has brand photos); "chips for video games" by its words brought potato chips + poker
    pq = ([t.get("entity") or noun] if cls in ("company", "product") and named else []) + ([plain] if plain else []) + \
         ([pn] if pn and cls not in ("company", "product") and pn.lower() != plain.lower()
          and (cls != "money" or _MONEY.search(pn)) else [])   # r3 10-14: "worth over $5 trillion" asked Pexels for
#                                                                "worth" -> felt letters spelling "worthy"
    if cls == "people" and len(lead) >= 3:
        pq = [" ".join(lead[:2])] + pq
    if cls == "money" and re.search(r"\$|dollar", f"{noun} {desc}", re.I) and "us dollar bills" not in \
            [x.lower() for x in pq]:
        pq.append("US dollar bills")               # r3 10-14: a 14-flash money hook ran out of its one query's photos
    q.setdefault("pexels", [x for x in pq if x][:2] or [noun])
    if t.get("entity") or cls in ("person", "company", "place", "event", "product"):
        q.setdefault("wiki", names_of(t.get("entity"))[:4] or [noun])   # each founder of "three engineers"
        where = sorted(places_in(f"{noun} {desc}") - places_in(t.get("entity") or ""))
        if t.get("entity") and cls in ("place", "company") and where and len(q["wiki"]) == 1:
            q["wiki"].append(f'{t["entity"]} {where[0]}')   # "TSMC Taiwan": the fabs at home, not only the article
    elif cls in ("object", "tech") and pn:
        q.setdefault("wiki", [desc or pn])          # the article the description lands on ("GPU", "Leather jacket")
    if cls in ("era", "event"):
        q.setdefault("ia", [desc or noun])
    return q


# ── media helpers: pieces, stills, looks ─────────────────────────────────────────────────────────────────────────
def _yt():
    import youtube
    return youtube


def _ff(cmd: list, timeout: float = 300):
    """ffmpeg at nice 10 (the shared Mac: one heavy job at a time, never starving a render)."""
    return subprocess.run(["nice", "-n", "10"] + list(cmd), capture_output=True, timeout=timeout)


_VF709 = "setsar=1,fps=%d,format=yuv420p" % FPS
_TAG709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def encode_piece(src: Path, s: float, length: float, win: tuple, dest: Path) -> float:
    """[s, s+length] of a section, cropped to `win` (cw, ch, cx, cy), as a muted 1920x1080 30 fps BT.709 clip."""
    cw, ch, cx, cy = win
    vf = (f"crop={cw}:{ch}:{cx}:{cy},scale={W}:{H}:flags=lanczos:in_color_matrix=auto:out_color_matrix=bt709,"
          + _VF709)
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = _ff(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.3f}", "-t", f"{length:.3f}", "-i", str(src), "-an",
             "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"] + _TAG709
            + [str(dest)])
    if r.returncode != 0 or not dest.exists():
        dest.unlink(missing_ok=True)
        return 0.0
    return _yt()._probe(dest)[2]


_FACE = {"det": None, "lock": threading.Lock()}


def face_boxes(rgb) -> list:
    """[(x, y, w, h)] of the faces in an RGB array, biggest first — YuNet (the OpenCV model zoo detector faceid.py keeps
    in ~/.frontier/models); [] when the model is missing or OpenCV fails (the face rules then stay off)"""
    try:
        import cv2
        with _FACE["lock"]:
            if _FACE["det"] is None:
                model = Path.home() / ".frontier" / "models" / "face_detection_yunet_2023mar.onnx"
                if not model.exists():
                    try:
                        import faceid
                        model = faceid.DETECTOR if faceid.available() else model
                    except Exception:                          # noqa: BLE001 - no model, no face rules
                        pass
                _FACE["det"] = cv2.FaceDetectorYN.create(str(model), "", (320, 320), 0.7, 0.3, 5000) \
                    if Path(model).exists() else False
            det = _FACE["det"]
            if not det:
                return []
            a = np.ascontiguousarray(np.asarray(rgb, np.uint8)[:, :, ::-1])
            h, w = a.shape[:2]
            k = min(1.0, 1280.0 / max(h, w))
            if k < 1.0:
                a = cv2.resize(a, (max(1, int(w * k)), max(1, int(h * k))))
            det.setInputSize((a.shape[1], a.shape[0]))
            _, found = det.detect(a)
    except Exception:                                          # noqa: BLE001
        return []
    if found is None:
        return []
    return sorted((tuple(float(v) / k for v in f[:4]) for f in found), key=lambda b: b[2] * b[3], reverse=True)


def _hex_rgb(c: str) -> tuple:
    c = str(c or "#130D11").lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if len(c) == 6 else (19, 13, 17)


def _card(im, ground: str, max_h: int = 1440):
    """a portrait as a card on the family's card ground (bible M1: GLOW a soft white glow on plum-black, PAPER a soft
    shadow on white) — a 16:9 crop of a head-and-shoulders photo leaves a forehead strip (fix-sources 10-14)"""
    from PIL import Image, ImageFilter
    w, h = im.size
    Hc = max(1080, min(max_h, int(h / 0.92)))
    Wc = int(Hc * 16 / 9)
    ch = int(Hc * 0.92)
    cw = max(1, int(ch * w / h))
    g = _hex_rgb(ground)
    dark = sum(g) < 384
    canvas = Image.new("RGB", (Wc, Hc), g)
    halo = Image.new("L", (Wc, Hc), 0)
    x0, y0 = (Wc - cw) // 2, (Hc - ch) // 2
    off = 0 if dark else int(Hc * 0.012)
    halo.paste(255, (x0 + off, y0 + off, x0 + cw + off, y0 + ch + off))
    halo = halo.filter(ImageFilter.GaussianBlur(Hc * (0.035 if dark else 0.012)))
    tint = Image.new("RGB", (Wc, Hc), (255, 255, 255) if dark else (0, 0, 0))
    canvas = Image.composite(tint, canvas, halo.point(lambda v: int(v * (0.22 if dark else 0.45))))
    canvas.paste(im.resize((cw, ch), Image.LANCZOS), (x0, y0))
    return canvas, ch / float(h)


def still_piece(src: Path, dest: Path, max_w: int = 2560) -> dict:
    """A photo as a 16:9 JPEG with push room: a cover crop placed on its faces (hair to chin inside the frame) or,
    without faces, a portrait cropped from its upper part; a portrait whose face a 16:9 crop would cut becomes a card
    on CARD_GROUND. "lowres": under MIN_STILL_W after the crop (or a card blown up > 1.35x) = a 1-4 f burst image only."""
    from PIL import Image, ImageOps
    with Image.open(src) as im0:
        im = ImageOps.exif_transpose(im0).convert("RGB")
    w, h = im.size
    boxes = face_boxes(np.asarray(im))
    big = [b for b in boxes if b[3] >= 0.5 * boxes[0][3]] if boxes else []
    top = min(b[1] - 0.55 * b[3] for b in big) if big else 0.0          # hair ...
    bot = max(b[1] + 1.45 * b[3] for b in big) if big else 0.0          # ... chin and neck
    cx = (min(b[0] for b in big) + max(b[0] + b[2] for b in big)) / 2 if big else w / 2
    if w / h <= 16 / 9:
        tw, th = w, int(w * 9 / 16)
        x0 = 0
        y0 = int((h - th) * (0.22 if h > w else 0.5))
        if big and bot - top > th * 1.02:
            card, up = _card(im, CARD_GROUND)
            dest.parent.mkdir(parents=True, exist_ok=True)
            card.save(dest, "JPEG", quality=92)
            return {"w": card.size[0], "h": card.size[1], "src_w": w, "src_h": h, "lowres": up > 1.35,
                    "card": True, "faces": len(boxes)}
        if big:
            y0 = int(min(max(0.0, (top + bot) / 2 - th * 0.45), h - th))
    else:
        tw, th = int(h * 16 / 9), h
        x0 = int(min(max(0.0, cx - tw / 2), w - tw)) if big else (w - tw) // 2
        y0 = 0
    im = im.crop((x0, y0, x0 + tw, y0 + th))
    if tw > max_w:
        im = im.resize((max_w, int(max_w * 9 / 16)), Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=92)
    return {"w": im.size[0], "h": im.size[1], "src_w": w, "src_h": h, "lowres": tw < MIN_STILL_W, "card": False,
            "faces": len(boxes)}


def _frames_rgb(path: Path, times: list, w: int = 64, h: int = 36) -> list:
    out = []
    for t in times:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(path), "-frames:v", "1",
                            "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True, timeout=60)
        if len(r.stdout) == w * h * 3:
            out.append(np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3).astype(np.float32))
    return out


def _dhash(rgb) -> int:
    from PIL import Image
    g = Image.fromarray(rgb.astype(np.uint8)).convert("L").resize((9, 8), Image.BILINEAR)
    a = np.asarray(g, np.int16)
    bits = (a[:, 1:] > a[:, :-1]).ravel()
    return int("".join("1" if b else "0" for b in bits), 2)


def signature(path: Path, kind: str, dur: float = 0.0) -> dict:
    """{"hist": 3x64, "lay": 3x144, "dh": int} — youtube's look features of 3 frames + a dHash of the middle one."""
    if kind == "image":
        from PIL import Image
        with Image.open(path) as im:
            f = np.asarray(im.convert("RGB").resize((64, 36), Image.BILINEAR), np.float32)
        frames = [f, f, f]
    else:
        dur = dur or _yt()._probe(path)[2]
        frames = _frames_rgb(path, [dur * 0.2, dur * 0.5, dur * 0.8])
    if not frames:
        return {}
    feats = [_yt()._look_feats(f) for f in frames]
    return {"hist": np.round(np.stack([a for a, _ in feats]), 4).tolist(),
            "lay": np.round(np.stack([b for _, b in feats]), 4).tolist(),
            "dh": _dhash(frames[len(frames) // 2]), "luma": round(float(np.mean([f.mean() for f in frames])), 1)}


def same_picture(a: dict, b: dict, same_source: bool) -> bool:
    """Two pieces that would read as the same shot on screen (never both in one film)."""
    if not a or not b:
        return False
    if bin(int(a["dh"]) ^ int(b["dh"])).count("1") <= 5:
        return True
    la = (np.asarray(a["hist"], np.float32), np.asarray(a["lay"], np.float32))
    lb = (np.asarray(b["hist"], np.float32), np.asarray(b["lay"], np.float32))
    return bool(_yt().same_look(la, lb, same_source=same_source))


# ── one downloaded video -> many distinct pieces ─────────────────────────────────────────────────────────────────
def clean_window(sec: Path, s: float, length: float, area: tuple, win0: tuple) -> tuple:
    """(window, why): the 16:9 window of one scene with no burned-in text — youtube's cut rules (edge bands, a lower
    third's plate, lettered corner bugs, bands inside the window), cropped away up to 1.3x or the scene is dropped."""
    yt = _yt()
    whole = yt._band_frames(sec, s, length, area)
    win = win0
    edge = yt._text_band(whole)
    if edge["bottom"]:
        pt = yt._plate_top(whole, edge["bottom"][0])
        if pt < edge["bottom"][0]:
            if edge["bottom"][0] - pt >= 0.06:
                return None, "text on a graphic plate"
            edge["bottom"] = (pt, edge["bottom"][1])
    if edge["bottom"] or edge["top"]:
        win = yt._clear_edge(win, area, edge, 1.3)
        if win is None:
            return None, "text at the edge"
    for box in yt._corner_bands(whole):
        win = yt._clear_box(win, area, box, 1.3 * win[1] / max(1, win0[1]))
        if win is None:
            return None, "text in a corner"
    for tries in range(2):
        band = yt._text_band(yt._band_frames(sec, s, length, win))
        if not (band["bottom"] or band["top"]):
            return win, ""
        win = yt._clear_band(win, band, 1.3 * win[1] / max(1, win0[1])) if tries == 0 else None
        if win is None:
            return None, "text band"
    return win, ""


def scenes_of(sec: Path, dur: float) -> list:
    """[(start, end)] of the clean stretches between the section's own cuts, dissolves and fades (youtube._cuts)."""
    cuts = sorted(c for c in _yt()._cuts(sec) if c[1] > 0.05 and c[0] < dur - 0.05)
    bounds = [(0.0, 0.0)] + cuts + [(dur, dur)]
    out = []
    for (_, a1), (b0, _) in zip(bounds, bounds[1:]):
        s, e = a1 + 0.07, b0 - 0.07
        if e - s >= PIECE_MIN_S:
            out.append((round(s, 3), round(e, 3)))
    return out


def slices_of(s: float, e: float) -> list:
    """One piece per scene (its middle, at most PIECE_MAX_S); a long scene offers up to 3 slices of SLICE_S, kept
    later only when each LOOKS different (a pan, a reveal) — a continuous shot cut twice is one shot."""
    length = e - s
    if length < 2 * SLICE_S + 0.6:
        l2 = min(length, PIECE_MAX_S)
        mid = (s + e) / 2
        return [(mid - l2 / 2, mid + l2 / 2)]
    n = min(3, int(length // (SLICE_S + 0.3)))
    seg = length / n
    return [(s + k * seg + (seg - SLICE_S) / 2, s + k * seg + (seg + SLICE_S) / 2) for k in range(n)]


def harvest(sec: Path, meta: dict, pdir: Path, max_pieces: int) -> tuple:
    """([piece], {why: n}) — every clean, text-free, distinct piece of one downloaded section."""
    yt = _yt()
    w, h, dur = yt._probe(sec)
    why = {}
    if not w or dur < PIECE_MIN_S + 0.2:
        return [], {"unreadable": 1}
    scenes = scenes_of(sec, dur)
    area = yt._active(sec, w, h, 0.0, dur)
    win0 = yt._window(sec, 0.0, dur, area, dur, logo=bool(meta.get("logo")))
    pieces = []
    for s, e in scenes:
        if len(pieces) >= max_pieces:
            why["over the per-video cap"] = why.get("over the per-video cap", 0) + 1
            continue
        win, bad = clean_window(sec, s, e - s, area, win0)
        if win is None:
            why[bad] = why.get(bad, 0) + 1
            continue
        if win[1] < 300:
            why["under 300 lines"] = why.get("under 300 lines", 0) + 1
            continue
        kept = []
        for a, b in slices_of(s, e):
            dest = pdir / f"{meta['sid']}_{a:08.2f}.mp4"
            got = yt._probe(dest)[2] if dest.exists() else encode_piece(sec, a, b - a, win, dest)
            if got < PIECE_MIN_S - 0.05:
                why["encode failed"] = why.get("encode failed", 0) + 1
                continue
            sg = signature(dest, "video", got)
            if not sg or any(same_picture(sg, k, True) for k in kept):
                dest.unlink(missing_ok=True)
                why["same shot sliced again"] = why.get("same shot sliced again", 0) + 1
                continue
            if sg.get("luma", 99) < 12:
                dest.unlink(missing_ok=True)
                why["black"] = why.get("black", 0) + 1
                continue
            kept.append(sg)
            pieces.append(dict({k: meta.get(k) for k in ("source", "src_id", "title", "channel", "url", "credit",
                                                         "licence", "topic", "query")},
                               id=f"{meta['sid']}@{a:.2f}", path=str(dest), type="video", start=round(a, 3),
                               dur=round(got, 3), scene=[s, e], eff_h=int(min(win[1], h)), sig=sg,
                               raw=str(sec), win=list(win), area=list(area)))
    return pieces, why


# ── (1) YouTube and (4) archive.org: one section per video, cut into many pieces ─────────────────────────────────
_YT_BAD = re.compile(r"\b(reaction|reacts?|explained|podcast|vlog|tier list|ranking|top \d+|i tried|unboxing|review|"
                     r"tutorial|how to|lyrics|asmr|live ?stream|full episode|shorts|meme|animation|animated|cartoon|"
                     r"minecraft|roblox|ai generated|fan ?made|concept|3d cinematic|3d animation|3d render|cgi)\b",
                     re.I)                     # (fix-sources 10-14: "Crypto Mining Farm - 3D Cinematic" = a render)
_YT_GOOD = re.compile(r"\b(b-?roll|footage|4k|stock|cinematic|drone|aerial|archive|archival|time-?lapse|inside|"
                      r"factory|official|newsreel|close-?up|macro)\b", re.I)


def _toks(s: str) -> set:
    return {w.lower().removesuffix("'s") for w in re.findall(r"[\w'-]+", str(s)) if w.lower() not in STOP and len(w) > 1}


_TIMEWORDS = _NUMWORDS | set("""day days week weeks month months year years decade decades hour hours minute minutes
second seconds today now later ago once time times first last next""".split())


def on_topic(title: str, must: str, q: str) -> bool:
    """A video is about the topic: every token of a named entity (`must`: "Jensen Huang", "Nvidia") is in its title or
    channel; for a common noun at least one content word of the query is ("Inside Google's HQ" never serves Nvidia)."""
    have = _toks(title)
    if must:
        return any(_toks(n) <= have for n in names_of(must) or [must])
    want = _toks(q) - {"b-roll", "broll", "4k", "footage", "archive", "interview", "headquarters", "close", "up"}
    # fix-sources 10-14: numbers and time words never make a video on topic ("30 ROLLS IN 30 DAYS" for "thirty days
    # from going broke"); a long description needs two of its words in the title
    want = {w for w in want if w not in _TIMEWORDS and not re.fullmatch(r"[\d$€£%.,]+", w)}
    if not want:
        return True
    return any(w in have or w.rstrip("s") in have or w + "s" in have for w in want)   # (2 words lost "GAMING B-ROLL")


STORY = {"main": set(), "words": set(), "names": set(), "family": set()}   # supply() sets them: the film's main
#   name + its nouns' words (+ r3: every entity word of the film; "family" = the words written beside an entity's name
#   in the pool's titles / descriptions: GeForce, RTX next to Nvidia)


def same_story(title: str) -> bool:
    """another creator's video on THIS story ("How NVIDIA Went From a Denny's Booth to $5 Trillion" for a Nvidia film
    that opens in a Denny's booth): its main name + 2 more of the film's nouns — never cut from it (fix-sources 10-14:
    it gave frame 1)"""
    have = _toks(title)
    return bool(STORY["main"]) and STORY["main"] <= have and len((have & STORY["words"]) - STORY["main"]) >= 2


def yt_videos(q: str, n: int, taken: set, cls: str = "", must: str = "", reject=None) -> list:
    """The best `n` YouTube videos for a query: on topic, no reactions/explainers/vlogs, b-roll-like titles first."""
    rows = _yt().search(q, n=12)
    bad = _YT_BAD if cls != "person" else re.compile(_YT_BAD.pattern.replace("|explained", ""), re.I)
    ok = [v for v in rows if v["id"] not in taken and 20 <= v["duration"] <= 1800 and not bad.search(v["title"])
          and on_topic(v.get("title", "") + " " + v.get("channel", ""), must, q) and not same_story(v["title"])
          and not (reject and reject(v["title"]))]
    ok.sort(key=lambda v: (not _YT_GOOD.search(v["title"]), v["duration"] > 900))
    return ok[:n]


def section(vid: str, dur: float, work: Path, spend: Spend, key: str = "yt") -> Path:
    """One SECTION_S stretch of a video (YouTube id or an "ia:" Archive id), downloaded once per job and kept.
    yt-dlp through youtube.ytdlp (JS runtime, cookies, the residential proxy when YouTube refuses this machine)."""
    yt = _yt()
    a = min(max(2.0, dur * 0.08), max(0.0, dur - SECTION_S - 1.0)) if dur > 0 else 2.0
    b = (min(dur - 0.5, a + SECTION_S) if dur > 0 else a + SECTION_S)
    sec = work / "raw" / f"{key}_{yt._safe(vid)[:60]}_{a:.0f}_{b:.0f}.mp4"
    if sec.exists() and sec.stat().st_size > 10000:
        spend.note("cache_hits")
        return sec
    mb_key = "yt_mb" if key == "yt" else "ia_mb"
    if not spend.ok(mb_key, 20) or not spend.take(f"{key}_videos"):
        return None
    sec.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(2):
        src = yt._source(vid, work) if attempt == 0 else [yt._watch_url(vid)]
        cmd = yt.ytdlp(vid if attempt == 0 else f"{vid}#{attempt}") + [
            "-q", "--no-warnings", "-f", yt._FMT, "--download-sections", f"*{a:.2f}-{b:.2f}",
            "-o", str(sec.with_suffix("")) + ".%(ext)s"] + src
        with yt._door_slot("cut"):
            try:
                r = subprocess.run(["nice", "-n", "10"] + cmd, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=600)
            except subprocess.TimeoutExpired:
                continue
        got = sorted(p for p in sec.parent.glob(sec.stem + ".*") if not p.name.endswith((".part", ".ytdl")))
        if got:
            if got[0] != sec:
                os.replace(got[0], sec)
            spend.note(mb_key, sec.stat().st_size / 1e6)
            return sec
        yt._note_err(r.stderr)
        if yt.refused_now():
            spend.note("refused")
            break
    return None


def ia_films(q: str, n: int, taken: set) -> list:
    """Free-licence Archive films for a query (archiveorg.candidates: PD / CC0 / CC BY / CC BY-SA only)."""
    try:
        import archiveorg
        got = archiveorg.candidates(q, n=n, min_height=360, max_seconds=3600, skip=taken)
    except Exception:                                          # noqa: BLE001 - the Archive is a bonus source
        return []
    return [{"id": c["id"], "title": c.get("title", ""), "duration": float(c.get("seconds") or 0),
             "channel": "Internet Archive", "licence": c.get("licence", ""), "credit": c.get("credit", ""),
             "url": c.get("page", "")} for c in got]


# ── (2) Pexels video + photo ─────────────────────────────────────────────────────────────────────────────────────
def _cached_get(url: str, params: dict, work: Path, spend: Spend, budget_key: str, headers: dict = None) -> dict:
    """GET JSON once per job (work/search/<hash>.json); a call is spent only when it goes out."""
    import requests
    p = work / "search" / f"{_h(url, json.dumps(params, sort_keys=True))}.json"
    got = _rj(p)
    if got is not None:
        spend.note("cache_hits")
        return got
    if not spend.take(budget_key):
        return {}
    d = {}
    for attempt in range(4):                       # r3 10-14: Wikimedia answers bursts with 429 (rate limit) — an
        try:                                       # empty answer then cost a noun its literal photos silently
            r = requests.get(url, params=params, headers=dict(UA, **(headers or {})), timeout=30)
        except Exception:                                      # noqa: BLE001 - one source down is not fatal
            return {}
        if r.status_code in (429, 503) and attempt < 3:
            try:
                wait = float(r.headers.get("retry-after") or 0)
            except ValueError:
                wait = 0.0
            time.sleep(min(30.0, max(wait, 4.0 * (attempt + 1))))
            continue
        try:
            d = r.json() if r.status_code == 200 else {}
        except ValueError:
            d = {}
        break
    if isinstance(d, dict) and not d.get("error"):
        _wj(p, d)
    return d if isinstance(d, dict) else {}


def _pexels_used() -> set:
    """Pexels ids any Frontier video already used (make_video's registry) — asked last, never refused."""
    try:
        return {int(x) for x in json.loads((ROOT / "pexels_used.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError, TypeError):
        return set()


def _stock(kind: str, q: str, spend: Spend, per: int) -> list:
    """6.1 — the other stock libraries (stock.py: Pixabay; Openverse's CC0 / CC BY photos), Pexels-shaped, when Pexels
    has no key (it stopped giving out new ones) or found too little; one budget call per search."""
    try:
        import stock
    except ImportError:                                        # pragma: no cover - shipped together
        return []
    if not [p for p in stock.usable(kind) if p != "pexels"] or not spend.take("pexels_calls"):
        return []
    return stock.search(kind, q, per, 1, "landscape", skip=("pexels",))


def _stock_on() -> bool:
    """A "pexels" source can answer: Pexels' key, or another stock library (stock.py)."""
    if _env("PEXELS_API_KEY"):
        return True
    try:
        import stock
        return stock.ready("any")
    except ImportError:                                        # pragma: no cover
        return False


def pexels_videos(q: str, n: int, work: Path, spend: Spend, taken: set, per: int = 15) -> list:
    d = (_cached_get("https://api.pexels.com/videos/search", {"query": q, "per_page": per, "orientation": "landscape"},
                     work, spend, "pexels_calls", {"Authorization": _env("PEXELS_API_KEY")})
         if _env("PEXELS_API_KEY") else {})
    used, out = _pexels_used(), []
    for v in d.get("videos") or []:
        files = [f for f in v.get("video_files") or [] if f.get("file_type") == "video/mp4" and f.get("link")
                 and 1280 <= (f.get("width") or 0) <= 1920]
        if not files or f"pexels:{v.get('id')}" in taken:
            continue
        f = max(files, key=lambda f: ((f.get("width") or 0), -(f.get("fps") or 30)))
        out.append({"id": f"pexels:{v['id']}", "link": f["link"], "duration": float(v.get("duration") or 0),
                    "title": (v.get("url") or "").rstrip("/").split("/")[-1][:80], "url": v.get("url") or "",
                    "channel": ((v.get("user") or {}).get("name") or ""), "fresh": int(v["id"]) not in used,
                    "credit": f"Pexels — {((v.get('user') or {}).get('name') or 'Pexels')}", "licence": "Pexels"})
    if len(out) < n:
        import stock
        for v in _stock("video", q, spend, per):
            sid, link = f"{v['provider']}:{v.get('source_id') or v['id']}", stock.pick_file(v, 1920, 1280)
            if not link or sid in taken:
                continue
            out.append({"id": sid, "link": link, "duration": float(v.get("duration") or 0),
                        "title": str(v.get("tags") or "")[:80], "url": v.get("url") or "",
                        "channel": ((v.get("user") or {}).get("name") or ""), "fresh": int(v["id"]) not in used,
                        "credit": v.get("credit") or "", "licence": v.get("licence") or ""})
    out.sort(key=lambda c: not c["fresh"])
    return out[:n]


def pexels_photos(q: str, n: int, work: Path, spend: Spend, taken: set, per: int = 15) -> list:
    d = (_cached_get("https://api.pexels.com/v1/search", {"query": q, "per_page": per, "orientation": "landscape"},
                     work, spend, "pexels_calls", {"Authorization": _env("PEXELS_API_KEY")})
         if _env("PEXELS_API_KEY") else {})
    out = []
    for p in d.get("photos") or []:
        if f"pexels:p{p.get('id')}" in taken:
            continue
        out.append({"id": f"pexels:p{p['id']}", "img": (p.get("src") or {}).get("large2x") or "",
                    "title": p.get("alt") or "", "url": p.get("url") or "", "channel": p.get("photographer") or "",
                    "credit": f"Pexels — {p.get('photographer') or 'Pexels'}", "licence": "Pexels"})
    out = [c for c in out if c["img"]]
    if len(out) < n:
        for p in _stock("photo", q, spend, per):
            sid = f"{p['provider']}:p{p.get('source_id') or p['id']}"
            img = (p.get("src") or {}).get("large2x") or ""
            if not img or sid in taken:
                continue
            out.append({"id": sid, "img": img, "title": p.get("alt") or "", "url": p.get("url") or "",
                        "channel": p.get("photographer") or "", "credit": p.get("credit") or "",
                        "licence": p.get("licence") or ""})
    return out[:n]


def download(url: str, dest: Path, cap_mb: float = 80.0) -> float:
    """A file by URL (streamed, at most cap_mb), MB written; 0 on failure."""
    import requests
    if dest.exists() and dest.stat().st_size > 2000:
        return 0.0001
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    try:
        for attempt in range(3):                   # r3 10-14: upload.wikimedia.org answers bursts with 429 too
            r = requests.get(url, headers=UA, stream=True, timeout=60)
            if r.status_code not in (429, 503) or attempt == 2:
                break
            r.close()
            time.sleep(5.0 * (attempt + 1))
        with r:
            if r.status_code != 200:
                return 0.0
            n = 0
            with open(tmp, "wb") as fh:
                for chunk in r.iter_content(1 << 16):
                    fh.write(chunk)
                    n += len(chunk)
                    if n > cap_mb * 1e6:
                        break
        if n < 2000:
            tmp.unlink(missing_ok=True)
            return 0.0
        os.replace(tmp, dest)
        return n / 1e6
    except Exception:                                          # noqa: BLE001
        tmp.unlink(missing_ok=True)
        return 0.0


# ── (3) Wikipedia + Wikimedia Commons: the literal noun (real people, places, companies) ────────────────────────
_WIKI_SKIP = re.compile(r"logo|icon|flag|map|coat[_ ]of|seal|signature|diagram|chart|graph|locator|commons-|wiki|"
                        r"symbol|banner|emblem|crest|portal|stub|question|nuvola|increase|decrease|industry\d|noun-|"
                        r"revenue|income|_by_|template|button|arrow|sound|audio|\.svg|\.gif|\.tif", re.I)


def commons_category_files(name: str, work: Path, spend: Spend, limit: int = 80) -> list:
    """File titles of the Commons category of a name ("Category:Denny's" + up to 6 of its subcategories that carry the
    name: "Denny's restaurants in Texas") — r3 10-14: a named thing's own category is where its literal photos are
    (v2's hook had 11 Denny's photos for 14 flashes, two of them junk)"""
    api = "https://commons.wikimedia.org/w/api.php"
    cats = [f"Category:{name}"]
    cs = _cached_get(api, {"action": "query", "format": "json", "list": "search", "srsearch": name, "srnamespace": 14,
                           "srlimit": 3}, work, spend, "wiki_calls")
    cats += [x["title"] for x in (cs.get("query") or {}).get("search") or []
             if names_in(x.get("title", "")[9:], [name]) and x.get("title") not in cats][:2]
    files, subs, alias = [], [], [name]
    for c in cats:
        d = _cached_get(api, {"action": "query", "format": "json", "list": "categorymembers", "cmtitle": c,
                              "cmtype": "file|subcat", "cmlimit": 200}, work, spend, "wiki_calls")
        if not (d.get("query") or {}).get("categorymembers") and c == cats[0]:
            # an empty category is often a redirect ("Category:Jensen Huang" -> "Category:Jen-Hsun Huang")
            r = _cached_get(api, {"action": "query", "format": "json", "titles": c, "prop": "revisions",
                                  "rvprop": "content", "rvslots": "main"}, work, spend, "wiki_calls")
            txt = " ".join(str(((rv.get("slots") or {}).get("main") or {}).get("*") or rv.get("*") or "")
                           for pg in ((r.get("query") or {}).get("pages") or {}).values()
                           for rv in pg.get("revisions") or [])
            m = re.search(r"\{\{\s*(?:category redirect|cat redirect|seecat|categoryredirect)\s*\|\s*(?:category:)?"
                          r"([^}|]+)", txt, re.I)
            if m:
                alias.append(m.group(1).strip())   # its subcategories carry the target's name ("Jen-Hsun Huang in 2016")
                d = _cached_get(api, {"action": "query", "format": "json", "list": "categorymembers",
                                      "cmtitle": "Category:" + m.group(1).strip(), "cmtype": "file|subcat",
                                      "cmlimit": 200}, work, spend, "wiki_calls")
        for m in (d.get("query") or {}).get("categorymembers") or []:
            t = m.get("title", "")
            if m.get("ns") == 6 and t not in files:
                files.append(t)
            elif m.get("ns") == 14 and names_in(t[9:], alias) and t not in subs and t not in cats:
                subs.append(t)
    subs.sort(key=lambda c: -max([int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", c)] or [0]))   # recent first
    for c in subs[:6]:
        if len(files) >= limit:
            break
        d = _cached_get(api, {"action": "query", "format": "json", "list": "categorymembers", "cmtitle": c,
                              "cmtype": "file", "cmlimit": 30}, work, spend, "wiki_calls")
        files += [m["title"] for m in (d.get("query") or {}).get("categorymembers") or [] if m.get("title") not in files]
    return files[:limit]


def wiki_images(name: str, n: int, work: Path, spend: Spend, commons_only: bool = False, deep: bool = False) -> list:
    """[{img, title, url, licence, credit}] — the Wikipedia article's own photos (lead image first) that live on
    Commons (free licences only: a file missing from Commons is a local non-free one), then a Commons search.
    commons_only: the Commons search alone ("TSMC Taiwan" lands on the same article as "TSMC"). deep (r3 10-14, a
    noun short on literal pictures): + the name's Commons category and the search's second page."""
    api = "https://en.wikipedia.org/w/api.php"
    d = {} if commons_only else _cached_get(api, {"action": "query", "format": "json", "generator": "search",
                                                  "gsrsearch": name, "gsrlimit": 1, "prop": "pageimages|images",
                                                  "piprop": "original", "imlimit": 60, "redirects": 1},
                                            work, spend, "wiki_calls")
    pages = list(((d.get("query") or {}).get("pages") or {}).values())
    files, page, lead_of = [], "", ("", "")
    if pages:
        pg = pages[0]
        page = "https://en.wikipedia.org/wiki/" + str(pg.get("title", "")).replace(" ", "_")
        lead = ((pg.get("original") or {}).get("source") or "").split("?")[0]
        if lead:
            files.append("File:" + lead.rsplit("/", 1)[-1].replace("_", " "))
            lead_of = (files[0], str(pg.get("title", "")))   # the article's own lead photo shows its subject
            #                                                  ("Jen-Hsun Huang 2025.jpg" = the "Jensen Huang" article)
        files += [i["title"] for i in pg.get("images") or [] if i.get("title") not in files]
    from urllib.parse import unquote
    if commons_only or len(files) < n:             # fix-sources 10-14: Commons search titles go through the same
        cs = _cached_get("https://commons.wikimedia.org/w/api.php", {   # licence / size / description pass (the
            "action": "query", "format": "json", "list": "search", "srsearch": name, "srnamespace": 6,
            "srlimit": min(50, max(10, 2 * n))}, work, spend, "wiki_calls")   # "Roundtable" copy of a portrait
        files += [x["title"] for x in (cs.get("query") or {}).get("search") or [] if x.get("title") not in files]
    via_cat = set()
    if deep:
        via_cat = {f for f in commons_category_files(name, work, spend) if f not in files}
        files[1:1] = [f for f in commons_category_files(name, work, spend) if f in via_cat]   # after the lead photo
        cs = _cached_get("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "format": "json", "list": "search", "srsearch": name, "srnamespace": 6,
            "srlimit": 50, "sroffset": 50}, work, spend, "wiki_calls")
        files += [x["title"] for x in (cs.get("query") or {}).get("search") or [] if x.get("title") not in files]
    files = [unquote(f) for f in files if not _WIKI_SKIP.search(f)
             and not re.search(r"\.(pdf|djvu|webm|ogv|ogg|mp3|wav|stl)$", f, re.I)][:120 if deep else 60]
    out = []
    for k in range(0, len(files), 20):
        c = _cached_get("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "format": "json", "titles": "|".join(files[k:k + 20]), "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 2400}, work, spend, "wiki_calls")
        got = {p.get("title"): p for p in ((c.get("query") or {}).get("pages") or {}).values()}
        for f in files[k:k + 20]:
            p = got.get(f) or {}
            ii = (p.get("imageinfo") or [{}])[0]
            em = ii.get("extmetadata") or {}
            lic = str((em.get("LicenseShortName") or {}).get("value") or "")
            if "missing" in p or not ii or not str(ii.get("mime", "")).startswith("image/") \
                    or re.search(r"fair use|non-free", lic, re.I) or min(ii.get("width") or 0, ii.get("height") or 0) < 500:
                continue
            artist = re.sub(r"<[^>]+>", "", str((em.get("Artist") or {}).get("value") or ""))[:60]
            about = " | ".join(" ".join(re.sub(r"<[^>]+>", " ", str((em.get(k) or {}).get("value") or "")).split())
                               for k in ("ImageDescription", "Categories"))[:400]   # where it is ("Phoenix, Arizona")
            if lead_of[0] and f == lead_of[0]:
                about = f"lead photo of {lead_of[1]} | {about}"
            elif unquote(f) in via_cat or f in via_cat:
                about = f"Commons category of {name} | {about}"   # its own category names it (a person's photos
                #                                                   filed under "Jen-Hsun Huang")
            out.append({"id": "wiki:" + _h(f), "img": ii.get("thumburl") or ii.get("url"), "title": f[5:],
                        "about": about, "url": ii.get("descriptionurl") or page, "channel": artist,
                        "licence": lic or "Commons",
                        "credit": f"Wikimedia Commons — {artist or f[5:60]} ({lic or 'free licence'})"})
    if len(out) < n and spend.take("wiki_calls"):
        try:
            import photofx
            for c in photofx.commons_search(name, n=max(10, min(30, n))):
                out.append({"id": "wiki:" + _h(c["title"]), "img": c["url"], "title": c["title"], "url": c["url"],
                            "channel": "", "licence": "Commons", "credit": f"Wikimedia Commons — {c['title'][:60]}"})
        except Exception:                                      # noqa: BLE001
            pass
    seen, uniq = set(), []
    for c in out:
        if c["id"] not in seen:
            seen.add(c["id"])
            uniq.append(c)
    return uniq[:n]


# ── one topic: ask its sources in class order until it has enough candidates ─────────────────────────────────────
def _meta(source: str, c: dict, t: dict, q: str) -> dict:
    return {"source": source, "src_id": c["id"], "sid": f"{source}_{_h(c['id'])}", "title": c.get("title", ""),
            "channel": c.get("channel", ""), "url": c.get("url", ""), "credit": c.get("credit", ""),
            "licence": c.get("licence", ""), "topic": t["key"], "query": q}


def _still(c: dict, source: str, t: dict, q: str, work: Path, spend: Spend) -> list:
    m = _meta(source, c, t, q)
    raw = work / "raw" / f"{m['sid']}.img"
    # fix-sources 10-14: the face-placed crop / card is a new cut of the same file ("_f2"); its facts live next to it
    # (a cached piece came back "lowres": False — the 825-px aerial under "Today Nvidia is worth")
    dest = work / "pieces" / f"{m['sid']}_f2.jpg"
    meta_f = dest.with_suffix(".json")
    info = _rj(meta_f) if dest.exists() else None
    if not info:
        if not raw.exists():
            spend.note("img_mb", download(c["img"], raw, 25))
        if not raw.exists():
            return []
        try:
            info = still_piece(raw, dest)
        except Exception:                                      # noqa: BLE001 - not an image after all
            return []
        _wj(meta_f, info)
    sg = signature(dest, "image")
    if not sg or sg.get("luma", 99) < 10:
        return []
    return [dict({k: m[k] for k in ("source", "src_id", "title", "channel", "url", "credit", "licence", "topic",
                                    "query")}, id=m["sid"], path=str(dest), type="image", start=0.0, dur=0.0,
                 lowres=bool(info.get("lowres")), card=bool(info.get("card")), about=str(c.get("about") or ""),
                 sig=sg)]


def harvest_cached(meta: dict, fetch, work: Path, cap: int, spend: Spend):
    """harvest() of one source video, remembered in work/harvest/<sid>.json: a re-run (or a run whose raw downloads
    were cleaned away) takes the pieces again without downloading. None when the download failed."""
    mf = work / "harvest" / f"{meta['sid']}.json"
    d = _rj(mf)
    if d and d.get("pieces") is not None and all(Path(x["path"]).exists() for x in d["pieces"]):
        spend.note("cache_hits")
        return [dict(x, topic=meta["topic"], query=meta["query"]) for x in d["pieces"]], {}
    raw = fetch()
    if raw is None:
        return None
    ps, why = harvest(Path(raw), meta, work / "pieces", cap)
    _wj(mf, {"pieces": ps, "why": why, "cap": cap, "at": time.time()})
    return ps, why


def gather(t: dict, work: Path, spend: Spend, srcs: tuple, taken: set, log=print, skip=(), want_n: int = 0,
           deep: bool = False) -> tuple:
    """([piece], {why: n}) for one topic: its class's sources in order (CLASS_SOURCES) until ~OVERSUPPLY x need.
    `skip`: sources already asked (the second pass); `want_n`: fill to this many instead. Asked sources are noted in
    t["tried"]. deep (r3 10-14, a noun short on LITERAL pictures): every source again, further down its results
    (the Commons category of a name, 40 Pexels results a query, more photos), Pexels for any non-person noun."""
    want = want_n or max(3, int(math.ceil(t["need_n"] * OVERSUPPLY)))
    order = [s for s in CLASS_SOURCES.get(t["cls"], CLASS_SOURCES["object"]) if s in srcs]
    if "wiki" in order and (t.get("entity") or t["cls"] in ("person", "company", "event", "product")):
        order.remove("wiki")                       # a named thing: its own article's photos first (cheap, literal)
        order.insert(0, "wiki")
    order = [s for s in order if s not in skip]
    if deep and t["cls"] != "person" and "pexels" in srcs and "pexels" not in order:
        order.append("pexels")
    if not order and want_n and t["cls"] != "person" and "pexels" in srcs and "pexels" not in skip:
        order = ["pexels"]                         # fix-sources 10-14: an era the Archive / YouTube / Wikipedia left
        #                                            empty ("Then AI arrived": 0) still gets real stock of the thing
    q = queries_of(t)
    pieces, why = [], {}

    def add(ps, w=None):
        pieces.extend(ps)
        for k, v in (w or {}).items():
            why[k] = why.get(k, 0) + v

    for k, src in enumerate(order):
        # the class's first source fills to OVERSUPPLY x need; a later (dearer) one only tops a thin pool up — the
        # YouTube budget is kept for the nouns only YouTube can show
        if k and not want_n:
            want = max(3, int(math.ceil(t["need_n"] * 1.5)))
        if not deep and units(pieces, t.get("vid_cap", 1)) >= want:   # fix-sources 10-14: 7 scenes of one promo
            break                                                      # = 1 picture
        base = len(pieces) if deep else 0          # r3 10-14: deep asks EVERY source for its own `want` (v2/run 1: a
        #                                            person's 12 Commons photos stopped YouTube's interviews, and they
        #                                            failed the face rules -> 4 Jensen shots missing)
        t.setdefault("tried", []).append(src)
        if src == "wiki":
            person = t["cls"] == "person"
            names = q.get("wiki", [])[:4] if person else q.get("wiki", [])[:2]   # each founder; "TSMC" + "TSMC Taiwan"
            for j, name in enumerate(names):
                n_ = min(30, max(6, int(math.ceil(want / len(names))) if person else want))   # (r3: 4 -> 6 a person)
                if deep:                           # (a person's photos serve every noun of that person: 30)
                    n_ = 30 if person else min(60, max(12, 2 * want))   # (run 3: 28 asked -> 11 literal Denny's)
                for c in wiki_images(name, n_, work, spend, commons_only=bool(j) and not person,
                                     deep=deep and not (j and not person)):
                    add(_still(c, "wiki", t, name, work, spend))
                if person and j < 2:                   # Commons keeps far more photos of a person than the article
                    for c in wiki_images(name, n_, work, spend, commons_only=True):
                        add(_still(c, "wiki", t, name, work, spend))
        elif src == "pexels" and _stock_on():              # Pexels, or Pixabay / Openverse (stock.py)
            for qq in q.get("pexels", [])[:2]:
                if units(pieces[base:], t.get("vid_cap", 1)) >= want:
                    break
                for v in pexels_videos(qq, max(2, (want - units(pieces[base:], t.get("vid_cap", 1)) + 1) // 2), work, spend, taken,
                                       per=40 if deep else 15):
                    taken.add(v["id"])
                    raw = work / "raw" / f"{v['id'].replace(':', '_')}.mp4"     # pexels_123 as before, pixabay_123

                    def fetch(v=v, raw=raw):
                        if raw.exists() and raw.stat().st_size > 2000:
                            return raw
                        if not spend.ok("pexels_mb", 15) or not spend.take("pexels_videos"):
                            return None
                        spend.note("pexels_mb", download(v["link"], raw, 60))
                        return raw if raw.exists() else None
                    got = harvest_cached(_meta("pexels", v, t, qq), fetch, work, 3, spend)
                    if got is None and not spend.ok("pexels_videos"):
                        break
                    add(*(got or ([], {})))
                for p in pexels_photos(qq, max(2, (want - units(pieces[base:], t.get("vid_cap", 1)) + (1 if deep else 2))
                                           // (2 if deep else 3)), work, spend, taken, per=40 if deep else 15):
                    taken.add(p["id"])
                    add(_still(p, "pexels", t, qq, work, spend))
        elif src in ("yt", "ia"):
            for qq in q.get(src, [])[:2]:
                if units(pieces[base:], t.get("vid_cap", 1)) >= want:
                    break
                must = (t.get("entity") or (t["noun"] if t["cls"] in ("person", "company") else "")).strip()
                if not spend.ok(f"{src}_videos"):
                    why[f"{src} budget spent"] = why.get(f"{src} budget spent", 0) + 1
                    break
                vc = max(1, int(t.get("vid_cap", 1)))   # one scene per video in a short film: ask more videos
                nv = min(3, max(1 if t["need_n"] < 8 else 2, int(math.ceil((want - units(pieces[base:], vc)) / vc))))
                vids = yt_videos(qq, nv, taken, t["cls"], must, reject=None if t.get("entity") else
                                 (lambda title: bool(_name_on_word(title, t)))) if src == "yt" \
                    else ia_films(qq, 1, taken)
                for v in vids:
                    taken.add(v["id"])
                    cap = min(int(spend.b["pieces_per_video"]), max(8, 2 * want - len(pieces) + base))
                    got = harvest_cached(_meta(src, v, t, qq), lambda v=v: section(v["id"], v["duration"], work,
                                                                                    spend, key=src), work, cap, spend)
                    if got is None:
                        why["download failed"] = why.get("download failed", 0) + 1
                        continue
                    add(*got)
    per = ", ".join("%s:%d" % (s, sum(1 for p in pieces if p["source"] == s)) for s in order)
    log(f"  sources: '{t['noun']}' ({t['cls']}, needs {t['need_n']}) -> {len(pieces)} candidates [{per}]")
    return pieces, why


def units(pieces: list, vid_cap: int = 1) -> int:
    """the pictures a pool can really give one film: a stock file once, a video up to vid_cap scenes"""
    per, single = {}, set()
    for p in pieces:
        per[p["src_id"]] = per.get(p["src_id"], 0) + 1
        if p["source"] in SINGLE_SOURCES or p["type"] == "image":
            single.add(p["src_id"])
    return sum(1 if sid in single else min(n, vid_cap) for sid, n in per.items())


def face_pass(pool: list, work: Path) -> int:
    """p["faces"] = [[height, width, cx, cy] as shares of the frame] for every piece (YuNet on the 960x540 middle
    frame), cached in work/faces.json; how many were looked at"""
    from PIL import Image
    cache = _rj(work / "faces.json", {}) or {}
    n = 0
    for p in pool:
        f = Path(p["path"])
        k = f"{f.name}:{f.stat().st_size if f.exists() else 0}"
        if k not in cache:
            rgb = None
            try:
                if p["type"] == "image":
                    with Image.open(f) as im:
                        rgb = np.asarray(im.convert("RGB").resize((960, 540)))
                else:
                    got = _frames_rgb(f, [float(p.get("dur") or 1.0) * 0.5], 960, 540)
                    rgb = got[0].astype(np.uint8) if got else None
            except Exception:                                  # noqa: BLE001 - unreadable = no faces seen
                rgb = None
            cache[k] = [[round(b[3] / 540, 3), round(b[2] / 960, 3), round((b[0] + b[2] / 2) / 960, 3),
                         round((b[1] + b[3] / 2) / 540, 3)] for b in face_boxes(rgb)] if rgb is not None else []
            n += 1
        p["faces"] = cache[k]
    _wj(work / "faces.json", cache)
    return n


def dedupe(pieces: list) -> tuple:
    """(kept, dropped) — a piece that reads as the same picture as one kept before it (any source) goes. Kept order:
    as given (callers pass the better candidates first)."""
    kept, dropped = [], []
    for p in pieces:
        if any(same_picture(p["sig"], k["sig"], p["src_id"] == k["src_id"]) for k in kept):
            dropped.append(p)
        else:
            kept.append(p)
    return kept, dropped


# ── the eyes: does the picture show the noun? (contact sheets, footjudge.ask: Gemini, OpenLux, Claude) ──────────
JUDGE_PROMPT = """You check pictures for a fast-cut documentary titled "[TITLE]". The attached contact sheet has one CELL
per picture: a grey label strip (P1, P2 ...) ABOVE the picture, the picture, and under it, between magenta lines, the
LOWER 30 % OF THE SAME PICTURE ZOOMED 2x (left half, then right half) — look there for subtitles, captions and lower
thirds. Labels, strips and magenta lines are ours, not part of the picture. Each picture will be on screen for about
half a second while the narrator says the NOUN given for it below.

Judge ONLY what is VISIBLE in each picture. For EVERY cell, in this order:
- "shows": 3-8 plain words of what is in the picture (name a brand / place only when its name is readable in it).
- "names": EVERY name, brand, logo or sign word readable anywhere in the picture, also small ones at the edges
  (["Denny's", "Times"]); [] when none.
- "match": "literal" = the noun's thing is THE MAIN SUBJECT: big (it fills a good part of the frame), near the middle,
  sharp, recognisable in half a second: that company's name or logo on its building / product / sign, that place's
  recognisable landmark or its named building, that object or thing itself (money -> banknotes or coins, chips -> a
  chip), that person (see PEOPLE). Be strict: the same thing small, far away, cut off at the edge, half hidden, blurred
  or one detail of a busy scene is at best "illustrative". "illustrative" = clearly tied to the noun, a viewer connects
  it at once (the inside of its own building, its product, its people at work, the process, the same class of object).
  "generic" = mood b-roll that does not show the noun (a parking lot, a corridor, a mall, an office, a skyline under a
  company name). "wrong" = another named thing, brand, person, place or era is visible, or it contradicts the noun.
  The source line only says where the picture comes from: a picture without the noun in it is never "literal"
  because its video is about the noun.
- "why": when match is not "literal", at most 8 words why.
- "text": true when lettering is LAID OVER the picture: subtitles, captions, lower thirds, an editor's title, a news
  ticker, a channel / stock-site watermark or logo bug in any corner, a timecode. Text that is part of the filmed
  scene (a sign, a label, a screen, a document) is false.
- "where": when "text" is true: "tl", "tr", "bl", "br" (a small bug / watermark in that corner), "top", "bottom" or
  "middle" (a caption, band or title); else "".
- "ok": false when the picture is black, broken, frozen mush, heavily blurred, a split screen, a cartoon, game or
  AI-looking render shown as real, an editor's graphic / chart / slide / title card (designed, not filmed), a
  presenter / vlogger / reaction face talking to camera, or EMPTY: a flat texture, a bare wall or surface, fog or
  darkness with nothing to recognise.
- "staged": true when people ACT OR POSE for a stock camera: models in a styled set, couples or teams performing a
  little scene, a posed group or business team, people in matching outfits on a studio backdrop. People filmed doing
  their real work or at a real event are false.
- "person": true when a person (a face, or a body seen as the subject, also in profile or from behind) is a main subject
  of the picture; false for hands only, a far crowd, tiny figures.
- "junk": true when the picture carries readable lettering or a logo that is NOT the noun's own name and not a plain
  part of the noun's thing: another brand, another company's or shop's sign anywhere in the frame (a parking
  company's sign beside the noun's restaurant), a cut-off piece of a sign or poster (letters like "SINO" from a casino
  sign), letter tiles or cut-out words, a slogan, price tags, website / app / ad text; or casino / gambling things
  (slot machines, poker chips, roulette, casino neon); or merchandise / sponsorship of the name (a sponsored race car,
  a mug, a T-shirt) instead of the real thing. The noun's own name (its sign, its logo on its product) and markings
  that belong to the thing (a chip's print, a bank strap on banknotes) are false.
INTERVIEWS: someone talking in an interview set-up is at best "generic" unless the noun is that very person.
MEANING: the meaning line only tells which SENSE of the word is meant. A picture of another sense of the same word is
  "wrong" (potato, corn or poker chips under computer "chips"; a dinner plate under a satellite "dish"; a product of a
  company NAMED with the word, like a Silicon Graphics trackball under "silicon"). It is not a
  shot list: another view of the same thing (its exterior, its sign, another room, another angle, another moment) is
  still "literal" or "illustrative". Money in another currency than the noun's (zloty or euro notes under "$40,000")
  is at best "generic".
ADS AND LOGO CARDS: a logo or wordmark on a plain, gradient or designed background, a brand's advert / promo end card,
  a packshot with slogan text, a sponsor card = "ok": false, even when it is the noun's own brand. A logo is literal
  only on a filmed building, sign, product or vehicle.
SCREENS AND BILLBOARDS: a readable screen, ticker, billboard or advertising wall that shows OTHER brands, coins,
  tickers, websites or URLs (a city square of ad screens, a crypto screener) = "wrong".
PLACES: when the noun or its meaning names a place (a country, a city), a picture visibly somewhere else (signs in
  another country's language or script, another country's brands, a desert under "Taiwan") or whose source line names
  another place = "wrong".
A PHRASE: when the noun is a phrase ("crypto miners emptied the shelves"), the picture must show its SUBJECT (the
  miners or their rigs); the rest of the phrase alone in another context (empty grocery shelves) is "generic".
A NAMED THING AND A PART OF IT ("Denny's booth", "TSMC's factories", "its chips" of a named company): the named
  thing itself with its name readable (its restaurant with the sign, its fab with the logo) or with a source line that
  names it is "literal"; the part with no sign of the name (an anonymous diner booth) is "illustrative". An ACTION
  at a named place ("washed dishes at Denny's"): the action itself as the main subject (dirty dishes in a sink) is
  "literal" too.
ABSTRACT PHRASES with nothing to photograph ("thirty days from going broke", "the first one flopped"): the meaning
  line names the picture. "literal" = the meaning line's concrete thing is the main subject (overdue bills stamped
  final notice); a loose mood around it (a desk with a calculator, someone counting money) is "illustrative".
ERAS: under a year or era noun a picture is "literal" / "illustrative" only when it shows the film's own subject or
  its field in that time (its people, products, technology, places). An old film, cartoon, puppet show, drama or
  newsreel about something else is "wrong", however old it looks.
PEOPLE: never identify anyone by their face. Under a person noun a face is "literal" only when the cell's source line
(title / channel / file name) is about that person; otherwise it is "generic" (unnamed person) or "wrong".
Answer ONLY a JSON array, one object per cell, every cell once:
[{"id": "P1", "shows": "close-up of banknotes", "match": "literal", "why": "", "text": false, "where": "", "ok": true,
  "staged": false, "person": false, "junk": false, "names": []}]

CELLS:
[TILES]"""


BAND_H = 2 * int(TILE_W * 0.3 * 1080 / 960)     # the zoomed lower band under each tile (two half-width rows)


def _tile(p: dict):
    """(picture TILE_W x TILE_H, lower band): the bottom 30 % of the frame at twice the tile's scale, left half above
    right half — burned-in subtitles and lower thirds are a few pixels tall on a 400-px tile (10-14: a TSMC clip's
    two-line subtitle passed both the band detector and a tile-only look)."""
    from PIL import Image
    big = None
    try:
        if p["type"] == "image":
            with Image.open(p["path"]) as im:
                big = im.convert("RGB").resize((1920, 1080), Image.BILINEAR)
        else:
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, float(p['dur']) * 0.5):.2f}", "-i",
                                p["path"], "-frames:v", "1", "-vf", "scale=1920:1080", "-f", "image2pipe", "-vcodec",
                                "mjpeg", "-q:v", "4", "-"], capture_output=True, timeout=60)
            big = Image.open(io.BytesIO(r.stdout)).convert("RGB")
    except Exception:                                          # noqa: BLE001
        big = Image.new("RGB", (1920, 1080))
    band = Image.new("RGB", (TILE_W, BAND_H), (255, 0, 255))
    hh = BAND_H // 2 - 2
    band.paste(big.crop((0, 756, 960, 1080)).resize((TILE_W, hh)), (0, 0))
    band.paste(big.crop((960, 756, 1920, 1080)).resize((TILE_W, hh)), (0, hh + 4))
    return big.resize((TILE_W, TILE_H), Image.BILINEAR), band


def contact_sheet(batch: list, dest: Path) -> Path:
    from PIL import Image, ImageDraw
    import footjudge
    cols = 4
    rows = int(math.ceil(len(batch) / cols))
    sh = 30
    cell = TILE_H + BAND_H + sh + 8
    im = Image.new("RGB", (cols * (TILE_W + 8), rows * cell), (20, 20, 20))
    d = ImageDraw.Draw(im)
    font = footjudge._font(24)
    for k, p in enumerate(batch):
        x, y = (k % cols) * (TILE_W + 8), (k // cols) * cell
        pic, band = _tile(p)
        d.rectangle([x, y, x + TILE_W, y + sh], fill=(200, 200, 200))
        d.text((x + 8, y + 2), f"P{k + 1}", fill=(0, 0, 0), font=font)
        im.paste(pic, (x, y + sh))
        im.paste(band, (x, y + sh + TILE_H + 2))
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=85)
    return dest


def other_entity(shows: str, t: dict, topics: dict) -> str:
    """The name of ANOTHER named noun of this film that the judge's own description reads in the picture ("exterior
    of Denny's restaurant" judged literal for "Nvidia" on a 16-tile sheet), "" when none."""
    have = _toks(shows)
    own = _toks(t.get("entity") or t["noun"])
    if own and own <= have:
        return ""                                  # its own name is in the picture too ("Nvidia chip made in Taiwan")
    for o in topics.values():
        name = o.get("entity") or (o["noun"] if o["cls"] in ("person", "company", "product", "place") else "")
        if not name or o is t:
            continue
        toks = {w for w in _toks(name) if len(w) > 3} - own
        if toks and toks <= have:
            return name
    return ""


# r3 10-14: v2's hook showed a casino sign crop ("SINO") from the Neon Museum's Denny's sign, banknotes on
# "BUSINESSES" letter tiles and a Denny's-sponsored race car — the eyes' "junk" flag, and these words in what they
# saw or in the file's title, keep such a picture off every shot (unless the noun itself says the word)
_JUNK_RE = re.compile(r"\b(casinos?|slot[- ]machines?|poker|roulette|lottery|betting|gambling|letter[- ]tiles?|scrabble|"
                      r"tiles?[- ]spelling|spelled[- ]with|cut-?out[- ]letters|race[- ]?cars?|stock[- ]?cars?|nascar|"
                      r"racing[- ]experience|neon[- ]museum|merchandise|t-?shirts?|mugs?|billboards?|adverts?|"
                      r"advertisements?|advertising|promo(?:tion|tional)?|coupons?|price[- ]tags?|watermark|"
                      r"with (?:large |big |bold |white |overlaid )?text|text overlay|overlaid text|title card|"
                      r"graphic(?!s?[- ]cards?)|illustration|animated|animation|3d render|rendering|cgi|"
                      r"futuristic|digital art|hologram|holographic|"
                      r"bound in chains|in chains|chained|handcuffed|puppet strings?|chess pieces?|light ?bulb)\b", re.I)
# (run 4: "hands bound in chains holding a phone that says GAMERS" stood as literal under "Gamers kept it alive" — a
#  staged metaphor confuses more than it shows)
# (run 1: "hand holding silicon wafer with text" = a YouTube title "SILICON IT" burned over it; "glowing circuit board
#  graphic" = a designed animation — both passed as ok)


def junk_of(text: str, t: dict) -> str:
    """the junk word a picture's description / title carries that its noun does not ("" = none)"""
    own = {w.lower() for w in re.findall(r"[a-z]+", f'{t.get("noun")} {t.get("desc")}', re.I)}
    for m in _JUNK_RE.finditer(str(text or "")):
        if not {w.lower() for w in re.findall(r"[a-z]+", m.group(0), re.I)} <= own:
            return m.group(0).lower()
    return ""


def judge(pieces: list, topics: dict, title: str, work: Path, spend: Spend, engine=None, log=print) -> dict:
    """{piece id: {match, text, ok, shows, eyes}} — cached per job in work/verdicts.json (piece + noun + SRC_V)."""
    import footjudge
    vfile = work / "verdicts.json"
    cache = _rj(vfile, {}) or {}
    key = lambda p: _h(p["id"], topics[p["topic"]]["noun"], SRC_V)
    res = {p["id"]: cache[key(p)] for p in pieces if key(p) in cache}
    for p in pieces:                               # r3 10-14: the junk words may have grown since the verdict was cached
        v = res.get(p["id"])
        if v and "shows" in v:
            jw = junk_of(f'{v.get("shows", "")} {p.get("title", "")}', topics[p["topic"]])
            eyes = v.get("junk_eyes", bool(v.get("junk")) and not v.get("junk_word"))
            res[p["id"]] = dict(v, junk=bool(eyes or jw), junk_word=jw, junk_eyes=eyes)
    todo = [p for p in pieces if p["id"] not in res]
    if res:
        spend.note("cache_hits", len(res))
    batches = [todo[k:k + TILES] for k in range(0, len(todo), TILES)]

    def one(bi_batch):
        bi, batch = bi_batch
        if not spend.take("vision_calls"):
            return {}
        sheet = contact_sheet(batch, work / "sheets" / f"sheet_{_h(*[p['id'] for p in batch])}.jpg")
        lines = []
        for k, p in enumerate(batch, 1):
            t = topics[p["topic"]]
            named = t["cls"] in ("person", "company", "event", "product", "era") or t.get("entity")
            mean = " ".join(str(t.get("desc") or "").split())[:80]   # the director's sense of the word (10-14 sample:
            mean = f' meaning "{mean}"' if mean and mean.lower() != t["noun"].lower() else ""   # poker chips for "chips")
            lines.append(f'P{k}: noun "{t["noun"]}" ({t["cls"]}){mean}'
                         + (f' | source: {p["source"]} "{p.get("title", "")[:70]}"'
                            + (f' ({p.get("channel", "")[:40]})' if p.get("channel") else "")
                            + (f' about "{p["about"][:90]}"' if p.get("about") else "") if named
                            else f' | source: {p["source"]}'))
        prompt = JUDGE_PROMPT.replace("[TITLE]", title or "a documentary").replace("[TILES]", "\n".join(lines))
        try:
            raw, eyes = footjudge.ask(engine, prompt, [sheet], prefer=_env("FAST_SRC_VISION") or "gemini")
        except Exception as e:                                 # noqa: BLE001
            log(f"  sources: judge sheet {bi} failed — {str(e)[:120]}")
            return {}
        got = {}
        for x in footjudge._json_list(raw):
            m = re.match(r"P(\d+)$", str(x.get("id") or "").strip().upper())
            if not m or not 1 <= int(m.group(1)) <= len(batch):
                continue
            p = batch[int(m.group(1)) - 1]
            mt = str(x.get("match") or "").lower()
            where = str(x.get("where") or "").lower().strip()
            shows = str(x.get("shows") or "")
            if mt in ("literal", "illustrative") and other_entity(shows, topics[p["topic"]], topics):
                mt = "wrong"                       # it names another of this film's brands / people / places
            jw = junk_of(f'{shows} {p.get("title", "")}', topics[p["topic"]])
            got[p["id"]] = {"match": mt if mt in MATCH_RANK else "generic", "text": bool(x.get("text")),
                            "where": where if x.get("text") else "", "ok": x.get("ok") is not False,
                            "staged": x.get("staged") is True, "person": x.get("person") is True,
                            "junk": x.get("junk") is True or bool(jw), "junk_word": jw,
                            "junk_eyes": x.get("junk") is True,
                            "names": [str(n)[:40] for n in (x.get("names") or [])
                                      if isinstance(x.get("names"), list)][:8],
                            "shows": str(x.get("shows") or "")[:80], "why": str(x.get("why") or "")[:80], "eyes": eyes}
        return got

    with ThreadPoolExecutor(max_workers=2) as ex:
        for got in ex.map(one, list(enumerate(batches))):
            res.update(got)
            for p in todo:
                if p["id"] in got:
                    cache[key(p)] = got[p["id"]]
    _wj(vfile, cache)
    for p in pieces:
        res.setdefault(p["id"], {"match": "unjudged", "text": False, "ok": True, "shows": "", "eyes": ""})
    return res


def salvage_corners(pool: list, verdicts: dict, log=print) -> int:
    """A channel bug the cut rules could not see (a translucent "WSJ" in a corner): the eyes name its corner, and every
    piece of that source is cut again from its section with that corner out (youtube._clear_corner: the least push,
    anchored away from the bug, ~1.18x) — a persistent bug sits on every shot of the video. Pieces with other text
    (a caption band) stay out. Returns how many pieces came back."""
    corners, middle = {}, set()
    for p in pool:
        v = verdicts.get(p["id"]) or {}
        where = v.get("where") if v.get("text") else v.get("salvaged")
        if p["type"] == "video" and where in ("tl", "tr", "bl", "br") and p.get("raw"):
            c = corners.setdefault(p["src_id"], {})
            c[where] = c.get(where, 0) + 1
        elif p["type"] == "video" and v.get("text") and v.get("where") == "middle":
            middle.add(p["src_id"])
    # sample 10-14: a big translucent watermark ("CNN Collection" across the middle) was named "tl" on 9 pieces and
    # "middle" on 1 -> the corner re-cut only enlarged it. A source the eyes see lettered in a corner AND in the middle
    # carries a watermark no crop removes: every piece of it stays out.
    for src in [s for s in corners if s in middle]:
        n = 0
        for p in pool:
            if p["src_id"] == src and p["type"] == "video":
                verdicts[p["id"]] = dict(verdicts.get(p["id"]) or {}, text=True, where="watermark", ok=False)
                n += 1
        corners.pop(src)
        log(f"sources: {src} carries a watermark across the frame (corner + middle) — its {n} piece(s) stay out")
    back = 0
    for src, cs in corners.items():
        corner = max(cs, key=cs.get)
        for p in pool:
            v = verdicts.get(p["id"]) or {}
            if p["src_id"] != src or p["type"] != "video" or not p.get("win"):
                continue
            if v.get("text") and v.get("where") != corner:
                continue
            win = _yt()._clear_corner(tuple(p["win"]), tuple(p["area"]), corner)
            stem = re.sub(r"__corner-\w+$", "", Path(p["path"]).stem)
            dest = Path(p["path"]).with_name(f"{stem}__corner-{corner}.mp4")
            if not dest.exists() and not Path(p.get("raw", "")).exists():
                continue                           # the section was cleaned away and this cut never made
            got = _yt()._probe(dest)[2] if dest.exists() else encode_piece(Path(p["raw"]), p["start"], p["dur"], win, dest)
            if got >= PIECE_MIN_S - 0.05:
                p.update(path=str(dest), salvaged=corner, win=list(win))
                if v.get("text"):
                    verdicts[p["id"]] = dict(v, text=False, where="", salvaged=corner)
                    back += 1
    if back:
        log(f"sources: {back} piece(s) with a channel bug in a corner re-cut without it")
    return back


# ── assignment: every shot its own picture, nothing twice ────────────────────────────────────────────────────────
USED_FILE = Path.home() / ".frontier" / "fast_used.json"     # pieces earlier FAST videos showed (asked last)


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z0-9$€£]+", str(s).lower()) if w not in STOP and len(w) > 2}


# sample 10-14 (2): a borrowed picture must show the shot's OWN thing. Borrowing on any shared word of noun + desc let
# the camera words of a variant desc ("..., close-up") pull banknotes under "Jensen Huang" and an Intel sign under
# "Nvidia" ("sign"). Camera / framing words never count; a noun word in the picture does; else two desc words.
CAMERA_WORDS = set("""close closeup wide shot angle different detail above below low high macro view aerial exterior
interior b-roll broll footage photo photos picture image portrait establishing scene front side back day night
dark bright young old new modern vintage archival archive""".split())


def _stem(w: str) -> str:
    if w.endswith("ing") and len(w) > 5:
        return w[:-3]
    if w.endswith("es") and len(w) > 4 and w[-3] in "shx":
        return w[:-2]
    if w.endswith("ed") and len(w) > 4:
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def _stems(s: str) -> set:
    return {_stem(w) for w in _words(s) if w not in CAMERA_WORDS and not re.fullmatch(r"[\d$€£,.]+", w)}


_STARTS = set("""close closeup aerial a an the two three four five several many man men woman women person people hand
hands large small big modern old vintage stack stacks pile macro view interior exterior white black red blue green
dark bright empty busy rows row group crowd detailed detail top front side back city street office server servers
computer stock rough shiny scattered stacked several multiple various single one high low wide night day historic
historical archival portrait cars car worker workers team abstract""".split())
BIG_BRANDS = set("""google alphabet apple microsoft amazon aws meta facebook instagram whatsapp intel amd samsung ibm oracle
sony huawei xiaomi dell lenovo asus msi acer gigabyte qualcomm broadcom cisco tencent alibaba baidu openai anthropic
youtube tiktok netflix twitter coca-cola pepsi mcdonald mcdonalds walmart starbucks kfc burger wendy waffle ihop
visa mastercard paypal shell bp exxon toyota ford bmw mercedes volkswagen""".split())
PLAIN_BIG = set("""google microsoft facebook instagram intel amd samsung ibm huawei xiaomi lenovo asus msi acer gigabyte
qualcomm broadcom cisco tencent alibaba baidu youtube tiktok netflix pepsi mcdonalds walmart starbucks paypal mastercard
exxon toyota bmw volkswagen""".split())     # brands the eyes write in lower case too ("nvidia and intel stickers")
_GENERIC_NAMES = set("""federal reserve note notes united states america bank dollar dollars cent cents one two five ten
twenty fifty hundred thousand million billion trillion god we trust series legal tender open closed exit entrance
welcome sale push pull""".split())


def _name_toks(v: dict) -> set:
    """lower-case ASCII words of the names the eyes read in a picture (their "names" list), generic words out"""
    out = set()
    for n in v.get("names") or []:
        for w in re.findall(r"[A-Za-z][A-Za-z0-9&'-]*", str(n)):
            w = w.lower().removesuffix("'s")
            if len(w) > 1 and w not in STOP and w not in _NOT_BRANDS and w not in _GENERIC_NAMES:
                out.add(w)
    return out


_DICT = {}


def _plain_word(w: str) -> bool:
    """an ordinary English word (macOS /usr/share/dict/words): "Super", "Built", "Monster" on a picture are no brand"""
    if "w" not in _DICT:
        try:
            _DICT["w"] = {x.strip().lower() for x in open("/usr/share/dict/words", encoding="utf-8", errors="ignore")}
        except OSError:
            _DICT["w"] = set()
    d = _DICT["w"]
    return w in d or (w.endswith("s") and w[:-1] in d) or (w.endswith("es") and w[:-2] in d) or \
        (w.endswith("ing") and (w[:-3] in d or w[:-3] + "e" in d))


def _foreign_name(v: dict, own: set, plain_ok: bool) -> str:
    """the first word of a name the eyes read in a picture that is not the noun's own (nor its family's): model
    numbers (PG520, B200), short all-caps marks and tickers (CE, UKCA, DAX, SAP) and generic words never count; with
    plain_ok an ordinary English word does not count either (run 3: "RTX 2080 SUPER", "Built for ...")"""
    for name in v.get("names") or []:
        raw = re.findall(r"[A-Za-z][A-Za-z0-9&'-]*", str(name))
        toks = [w.lower().removesuffix("'s") for w in raw]
        if any(w in own for w in toks):
            continue
        for w_raw, w in zip(raw, toks):
            if len(w) < 3 or w in STOP or w in _NOT_BRANDS or w in _GENERIC_NAMES or any(c.isdigit() for c in w):
                continue
            if w not in BIG_BRANDS and ((w_raw.isupper() and len(w) <= 4) or (plain_ok and _plain_word(w))):
                continue
            return w
    return ""


_NOT_BRANDS = {"us", "usd", "u", "s", "cpu", "gpu", "ai", "pc", "led", "tv", "crt", "i", "a", "the", "rgb", "uk", "eu",
               "id", "american", "european", "chinese", "japanese", "korean", "german", "taiwanese", "russian",
               "british", "french", "indian", "asian", "african", "english", "western"}


def _brands(shows: str) -> set:
    """lower-case words of the names the judge read in a picture (it names a brand / place only when readable): the
    capitalised words after the first one ("three NVIDIA GeForce RTX graphics cards" -> {nvidia, geforce, rtx})"""
    ws = re.findall(r"[A-Za-z][A-Za-z0-9&'-]*", str(shows or ""))
    first = ws[:1] if ws and ((ws[0].isupper() and len(ws[0]) > 1) or (len(ws) > 1 and ws[1][:1].isupper())
                              or (ws[0][:1].isupper() and ws[0].lower().split("-")[0] not in _STARTS)) else []
    return {w.lower().removesuffix("'s") for w in first + ws[1:] if w[:1].isupper()} - _NOT_BRANDS


def _may_borrow(s: dict, mine: dict, theirs: dict, v: dict, hook_topics: set) -> int:
    """0 = no; 1 = yes when its own judge did not call it wrong; 2 = yes even then (it shows this shot's noun words)."""
    shows = _stems(v.get("shows", ""))
    nn = _stems(plain_noun(s["noun"]))
    ent = lambda t: re.sub(r"[^a-z0-9]", "", str(t.get("entity") or "").lower())   # noqa: E731
    if mine.get("cls") == "person" and mine.get("entity"):
        return 1 if {n.lower() for n in names_of(mine["entity"])} & {n.lower() for n in names_of(theirs.get("entity"))} \
            else 0   # fix-sources 10-14: "man in the leather jacket" (= Jensen Huang)
        #                                               took "red leather diner booths" on the word "leather"
    br = _brands(v.get("shows", ""))
    own = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", f'{s["noun"]} {s["desc"]} {mine.get("entity") or ""}')}
    if br and not (br & own):
        return 0                                   # another brand readable in it (a Goldman Sachs sign under "German
        #                                            stock market", borrowed on "stock")
    hit = nn & shows
    if hit:
        if v.get("match") == "wrong" and hit & _stems(plain_noun(theirs.get("noun") or "")):
            return 0                               # final 10-14: its own judge already rejected that word's sense
        return 2                                   # (poker chips judged wrong for "its chips" came back under
        #                                            "chips for video games" on the shared word "chips")
    if ent(mine) and ent(mine) == ent(theirs) and not (
            mine.get("cls") in ("tech", "object", "product", "money") and nn - _stems(mine.get("entity") or "")
            and s["kind"] not in ("burst", "hook")):
        return 1                                   # the same named thing ("Nvidia value" in the hook -> "Nvidia");
        #                                            final 10-14: not for a held shot of a thing of that name ("One
        #                                            server rack" of Nvidia took two RTX 2080 cards as "literal" for
        #                                            a 1.7 s hold); a montage's 2-4 f cards still may
    if s["kind"] == "hook" and theirs.get("key") in hook_topics:
        return 1                                   # sentence 1's burst: any picture of sentence 1's claim
    if s["kind"] == "hook" and not br and not theirs.get("entity") and theirs.get("cls") not in ("person", "people",
                                                                                                 "era", "event") \
            and v.get("match") == "literal":           # (literal only: kitchen shelves were "illustrative" dishes)
        return 1                                   # fix-sources 10-14: a 1-4 f hook image may take what the film
        #                                            left of its own things (chips, banknotes, server rooms) — no name,
        #                                            no face — when one picture per file left sentence 1 short
    dd = _stems(clean_desc(s["noun"], s["desc"])) - nn
    return 1 if len(dd & shows) >= 2 else 0


def group_of(p: dict) -> str:
    """Pictures that read as one shot even when the frames differ: slices of one continuous scene, one stock
    photographer's photo series of one noun."""
    if p["source"] == "pexels" and p.get("channel"):
        return f'pexels:{p["channel"]}'             # one stock creator's series (photos and clips) reads as one shoot
    if p["type"] == "video":
        return f'{p["src_id"]}#{p.get("scene", [0])[0]}'
    if p["source"] == "wiki":                      # r3 10-14: one photographer's numbered series of one place / event
        stem = re.sub(r"\.\w{3,4}$", "", str(p.get("title") or "")).lower()   # ("Frankfurt Borse (Ank Kumar) 01/02",
        cut = re.sub(r"[\s_-]+\d{1,3}[a-z]?$", "", stem)                    # the same trading floor twice; a
        if cut != stem and len(cut) >= 6:                                  # Flickr id / 4-digit number is no series)
            return f"wiki:{cut}"
    return p["id"]


def _score(p: dict, v: dict, s: dict, cls: str, recent: list, per_src: dict, cap: int, used_before: set,
           groups: set = frozenset()) -> float:
    order = CLASS_SOURCES.get(cls, CLASS_SOURCES["object"])
    sc = 40.0 * MATCH_RANK.get(v["match"], 0)     # r3 10-14 (was 10x): a literal picture always beats an illustrative
    #                                              one — the spread penalties below (at most 22) only order a tier
    sc += (len(order) - order.index(p["source"])) if p["source"] in order else 0
    ent = [w for w in re.findall(r"[a-z0-9]+", str(s.get("entity") or "").lower()) if len(w) > 2]
    if ent and all(w in str(p.get("title") or "").lower() for w in ent):
        sc += 6                                    # sample 10-14: provenance — a Commons file "TSMC AP2 building" over
        #                                            a Pexels "industrial factory" judged the same for "TSMC's factories"
    if s.get("want") == "image" or s["kind"] == "burst":
        sc += 2 if p["type"] == "image" else 0
    else:
        sc += 2 if p["type"] == "video" else 0
        if p["type"] == "video":
            sc -= min(2.0, max(0.0, float(p["dur"]) - s["dur"]) * 0.5)    # a long piece for a short shot wastes it
    if p["src_id"] in recent:
        sc -= 6
    if per_src.get(p["src_id"], 0) >= cap:
        sc -= 8
    if p.get("lowres"):
        sc -= 3
    if p["id"] in used_before:
        sc -= 5
    g = group_of(p)
    if g in groups:                                # a look-alike of a picture already in the film: a last resort
        sc -= 5 if g.startswith("pexels:") else 12   # (one stock creator: often the same shoot, sometimes not)
    return sc


def _eligible(p: dict, v: dict, s: dict, frames: int = 0, borrowed: bool = False) -> bool:
    if not v.get("ok", True) or v.get("text") or v.get("junk") or (v.get("match") == "wrong" and not borrowed):
        return False                               # (r3 10-14: "junk" — another brand / a sign fragment / casino)
    if p["type"] == "video":
        need = (frames / FPS) if frames else (s["dur"] if s["kind"] != "burst" else 0.1)
        return float(p["dur"]) >= need - 1.0 / FPS
    return True


_GROUP = re.compile(r"\b(two|three|four|five|both|pair|couple|founders?|co-?founders?|brothers|sisters|partners|duo|"
                    r"trio)\b", re.I)


FACE_CLASSES = ("era", "event", "abstract", "object")   # story moments: a stranger's face reads as the story's
#                                                         people ("washed dishes at Denny's": a chef = Jensen Huang)
FACE_CLOSE = 0.20                              # a portrait-sized face reads as a person of the story under any noun


FACE_SAME = 0.363                              # SFace's own same-person line (faceid.py)


def identity_pass(pool: list, tops: dict, work: Path, log=print) -> int:
    """p["who"] = {name: SFace cosine of its biggest face vs that person's reference photos} for every piece with a big
    face under a person noun. References: the Wikipedia lead photo of the person ("lead photo of <Name>"), else
    Commons photos titled with that one name, one face each. A YouTube interview of "Jensen Huang" also shows its host
    (fix-sources 10-14: CNN's Anderson Cooper, a Silicon Valley panel under "three engineers"). Pieces checked."""
    try:
        import faceid
        if not faceid.available():
            return 0
    except Exception:                                          # noqa: BLE001 - no recogniser: provenance only
        return 0
    cache = _rj(work / "who.json", {}) or {}

    def cos(a, b) -> float:
        import cv2
        _, rec = faceid._load()
        with faceid._NET:
            return float(rec.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))

    def feat(p):
        try:
            if p["type"] == "image":
                return faceid.feature(p["path"])
            got = _frames_rgb(Path(p["path"]), [float(p.get("dur") or 1.0) * 0.5], 960, 540)
            return faceid.feature(np.ascontiguousarray(got[0][:, :, ::-1].astype(np.uint8))) if got else None
        except Exception:                                      # noqa: BLE001
            return None
    names = sorted({n for t in tops.values() if t["cls"] == "person" for n in names_of(t.get("entity") or t["noun"])})
    refs = {}
    for n in names:
        lead = [p for p in pool if p["type"] == "image" and names_in(str(p.get("about") or "")[:80], [n])
                and str(p.get("about") or "").startswith("lead photo of") and len(p.get("faces") or []) == 1]
        solo = [p for p in pool if p["type"] == "image" and p["source"] == "wiki" and names_in(p.get("title", ""), [n])
                and not any(names_in(p.get("title", ""), [m]) for m in names if m != n)
                and len([f for f in p.get("faces") or [] if f[0] >= FACE_MIN]) == 1]
        refs[n] = [f for f in (feat(p) for p in (lead + solo)[:3]) if f is not None]
    n_done = 0
    for p in pool:
        t = tops.get(p["topic"]) or {}
        if not any(f[0] >= FACE_MIN for f in p.get("faces") or []):
            continue
        want = [n for n in names if refs.get(n)]
        if not want:
            continue
        k = f'{Path(p["path"]).name}|{",".join(want)}'
        if k not in cache:
            f = feat(p)
            cache[k] = {n: round(max(cos(r, f) for r in refs[n]), 3) for n in want} if f is not None else {}
            n_done += 1
        p["who"] = cache[k]
    _wj(work / "who.json", cache)
    log(f"sources: faces checked against {sum(1 for n in names if refs.get(n))}/{len(names)} named people's photos "
        f"({n_done} new)")
    return n_done


def face_rule(p: dict, t: dict, film_people: list, v: dict = None, hook: bool = False) -> str:
    """why a picture's faces make it wrong for this noun ("" = fine). Review of v6: a CBC "Internet 1993" man under
    "1993" and posed models under "three engineers" read as Nvidia's founders; Josep Borrell shared "Jensen Huang"."""
    fs = [f for f in (p.get("faces") or []) if f[0] >= FACE_MIN]
    if not fs and not (v or {}).get("person"):     # YuNet misses profiles ("man at a 1993 terminal"): the judge's
        return ""                                  # "person" flag counts too
    prov = " ".join(str(p.get(k) or "") for k in ("title", "channel", "about"))
    if t.get("cls") == "person":
        names = names_of(t.get("entity") or t.get("noun"))
        if not names_in(prov, names):
            return "a stranger's face under a person's name"
        sims = [v_ for n, v_ in (p.get("who") or {}).items() if n in names]
        if sims and max(sims) < FACE_SAME:
            return "the face is not the named person"   # an interview's host, a panel's other guests
        if not sims and p["type"] == "video":
            return "a face nobody could check"     # a video of a name with no reference photo (a panel of four)
        big = [f for f in fs if f[0] >= 0.6 * fs[0][0]] if fs else []
        if len(big) > max(1, sum(1 for n in names if names_in(prov, [n]))):
            return "a second person as big as the named one"   # Borrell beside Jensen, also under "three engineers"
        return ""
    if t.get("cls") == "people" and not _GROUP.search(str(t.get("noun") or "")):
        return ""                                  # gamers, a crowd, workers: their faces are the picture
    if not hook and t.get("cls") not in FACE_CLASSES + ("people",) and not any(f[0] >= FACE_CLOSE for f in fs):
        return ""                                  # cleanroom workers at their machines under "rooms cleaner than..."
    if film_people and names_in(prov, film_people):
        return ""                                  # a named person of this film (its founder on stage under "Nvidia")
    return "a stranger's face reads as a person of the story"


def _blocked(p: dict, s: dict, src_t: dict, groups: set, vid_cap: int) -> bool:
    """Robin's never-repeat rule per FILE (v6: one Pexels board twice 1.6 s apart, one promo 7x in the hook): a stock
    clip / photo shows once; a YouTube / Archive video gives other scenes only SRC_GAP_S apart, at most vid_cap of
    them, and one picture per video in the hook"""
    ts = src_t.get(p["src_id"]) or []
    if not ts:
        return False
    if p["source"] in SINGLE_SOURCES or p["type"] == "image":
        return True
    if group_of(p) in groups or len(ts) >= vid_cap or s["kind"] == "hook":
        return True
    return any(abs(s["t0"] - t) < SRC_GAP_S for t in ts)


NAME_WORDS = set("""valley graphics labs lab inc corp corporation systems technologies technology motors records studios
media group bank airlines island city street park games entertainment pictures foods energy solutions software capital
ventures partners university college""".split())


def _name_on_word(text: str, t: dict) -> str:
    """a proper name made of the noun's own word + a name-making word ("Silicon Valley" under "the silicon")"""
    mine = {w.lower() for w in re.findall(r"[A-Za-z]+", plain_noun(t.get("noun") or "")) if w.lower() not in STOP}
    words = {w.lower() for w in re.findall(r"[A-Za-z]+", f'{t.get("noun")} {t.get("desc")}')}
    for a, b in re.findall(r"\b([A-Z][a-z]+)\s+([A-Z][a-z]+)\b", str(text or "")):
        if a.lower() in mine and b.lower() in NAME_WORDS and b.lower() not in words:
            return f"{a} {b}"
    return ""


_BIG_FIG = re.compile(r"\b(trillions?|billions?|millions?|bn|tn)\b|\$\s?\d+(\.\d+)?\s?[mbt]\b", re.I)
_STACKY = re.compile(r"\b(stacks?|stacked|bundles?|bundled|piles?|pallets?|vaults?|bricks?|heaps?|wads?|bales?|"
                     r"hundreds of|lots of|hundred[- ]dollar|100[- ]dollar|\$100)\b")
_FEW_BILLS = re.compile(r"\b(one|two|five|ten|twenty|fifty|single|few|several|1|2|5|10|20|50)[- ]dollar|\bstraps?\b|"
                        r"\bbands?\b|\$\s?\d|scattered|\bloose\b|\bsingle\b|a few\b|\bone (us )?(dollar )?bill|"
                        r"texture|\bfan of\b|near a glass|wallet|coins?\b")


def _unfit(p: dict, v: dict, s: dict, t: dict, film_people: list, frames: int = 0) -> str:
    """why a picture cannot stand under this shot ("" = it can): staged stock, a small still on a held shot, generic
    mood in the hook, a picture of another place, a stranger's face"""
    if v.get("staged") and (v.get("person") or any(f[0] >= FACE_MIN for f in p.get("faces") or [])):
        return "staged stock"                      # posed people (a styled desk of bills alone stays)
    short = (frames and frames <= 4) or s["dur"] <= 4.5 / FPS
    if p.get("lowres") and p["type"] == "image" and not short:
        return "low resolution for a held shot"
    if s["kind"] == "hook" and v.get("match") == "generic":
        return "generic in the hook"
    if t:
        prov = " ".join(str(p.get(k) or "") for k in ("title", "about"))
        clash = place_clash(t, prov)
        if clash:
            return f"another place ({clash})"
        if t.get("cls") in ("era", "event"):
            clash = era_clash(t, f'{p.get("title") or ""} {v.get("shows") or ""}')
            if clash:
                return f"another time ({clash})"
        clash = currency_clash(t, f'{v.get("shows") or ""} {" ".join(v.get("names") or [])}')
        if clash:
            return f"another currency ({clash})"
        if _BIG_FIG.search(str(t.get("noun") or "")) and (t.get("cls") == "money" or _MONEY.search(t["noun"])):
            sh = str(v.get("shows") or "").lower()     # fix-v4 10-14: "$5 trillion" over $1 / $5 / $10 bills and a
            if _FEW_BILLS.search(sh) or not _STACKY.search(sh):   # "$10,000" band, "$3 million" as three bills on
                return "a few bills for a big figure"             # wood (v3); run 7: $20s counted in a hand
        if t.get("cls") == "person" and names_of(t.get("entity")) and \
                not names_in(f'{prov} {p.get("channel") or ""}', names_of(t["entity"])):
            return "not the named person"          # (a Commons search for "Curtis Priem" gives the EMPAC building)
        if t.get("entity") and t.get("cls") not in ("person", "people", "product", "money") and \
                not (t.get("cls") not in ("place", "company") and v.get("match") == "literal") and \
                not (s["kind"] == "hook" and p.get("topic") != t.get("key") and v.get("match") == "literal") and \
                not names_in(f'{prov} {p.get("channel") or ""} {v.get("shows") or ""}', names_of(t["entity"])) and \
                not (t.get("cls") not in ("place", "company") and _family_named(p, v, t)):   # (run 4: a "GeForce RTX"
            #                                        card is Nvidia's chip without the word "Nvidia")
            return "not the named place"           # a Pexels "industrial park" under "TSMC's factories in Taiwan":
            #                                        a named place / company shows its name, sign or own photos; under
            #                                        "washed dishes at Denny's" a dish macro (literal) yes, a kitchen
            #                                        in Seoul no
        if not t.get("entity"):
            hom = _name_on_word(f'{p.get("title") or ""} {v.get("shows") or ""}', t)
            if hom:
                return f"a name built on the word ({hom})"   # "Silicon Valley" / "Silicon Graphics" under "silicon"
        br = _brands(v.get("shows", ""))
        own = {w.lower().removesuffix("'s") for w in re.findall(r"[A-Za-z0-9']+",
                                                                f'{t.get("noun")} {t.get("desc")} {t.get("entity")}')}
        own_bf = own | STORY.get("brand_family", {}).get(_ent(t), set())   # (run 4: "GeForce" under Nvidia)
        if br and v.get("match") != "literal" and not br & own_bf and not (film_people and names_in(" ".join(br),
                                                                                                      film_people)):
            return f"another brand ({sorted(br)[0]})"   # a Google server, MSI laptops, an AMD chip in a Nvidia story
        nt = _name_toks(v)                         # (+ the eyes' "names": every readable name / sign word)
        big = ((br | (nt & BIG_BRANDS) | (_toks(v.get("shows", "")) & PLAIN_BIG)) & BIG_BRANDS) - own - \
            STORY.get("names", set())
        if big:                                    # r3 10-14: v2 kept "Google server unit with G logo" as literal
            return f"another brand ({sorted(big)[0]})"   # under "Then AI arrived" (the rule above skips literal ones);
            #                                            run 2: "laptop palm rest with nvidia and intel stickers"
        fam = STORY.get("family", set()) | STORY.get("names", set())
        if t.get("entity") and t.get("cls") != "person":
            if br and not br & own and not br <= fam:
                return f"another brand ({sorted(br - fam)[0]})"   # run 1: "SK hynix RAM chips" judged literal under
                #                                    Nvidia's "tens of thousands of its chips" (a GeForce card stays:
                #                                    the pool's own titles / descriptions name GeForce beside Nvidia)
            f = "" if nt & (own | fam) else _foreign_name(v, own | fam, plain_ok=True)
            if f:                                  # a readable name that is no word and not the noun's (TechCrunch);
                return f"another brand ({f})"      # beside the noun's own name a product line stays ("Blackwell")
            if t.get("cls") in ("place", "company") and not (nt & (own | fam)):
                f = _foreign_name(v, own | fam, plain_ok=False)
                if f:                              # run 2: a "Denny's" photo whose only readable sign is a "Times"
                    return f"another sign ({f})"   # car park (the eyes still called it literal)
        return face_rule(p, t, film_people, v, hook=s["kind"] == "hook")
    return ""


def identity_literal(p: dict, t: dict) -> bool:
    """r3 10-14: under a person noun, a picture whose big face IS one of the noun's people (SFace >= FACE_ID against
    their reference photos, identity_pass) and whose source names that person shows the thing said — literal, whatever
    the eyes called it (they never identify faces: Jensen Huang's own Commons photos were "generic" under "three
    engineers founded it" and "the man in the leather jacket")"""
    if t.get("cls") != "person" or not any(f[0] >= FACE_MIN for f in p.get("faces") or []):
        return False
    prov = " ".join(str(p.get(k) or "") for k in ("title", "channel", "about"))
    who = p.get("who") or {}
    return any(who.get(n, 0) >= FACE_ID and names_in(prov, [n]) for n in names_of(t.get("entity") or t.get("noun")))


def settle(p: dict, v: dict, t: dict) -> dict:
    """a verdict after the rules the eyes cannot apply: a verified face is literal; a named place / company is literal
    only with its name in the picture or its source (fix-sources 10-14: an empty diner booth for "Denny's booth")"""
    if not v or v.get("match") in (None, "unjudged", "wrong"):
        return v
    if v.get("match") != "literal" and v.get("ok", True) and not v.get("text") and identity_literal(p, t):
        return dict(v, match="literal", why="face verified")
    if t.get("entity") and t.get("cls") in ("place", "company") and v.get("match") == "literal" and not names_in(
            " ".join(str(x or "") for x in (v.get("shows"), p.get("title"), p.get("about"), p.get("channel"))),
            names_of(t["entity"])):
        return dict(v, match="illustrative")
    return v


def _ent(t: dict) -> str:
    return re.sub(r"[^a-z0-9]", "", str(t.get("entity") or "").lower())


def assign(shots: list, tops: dict, pool: list, verdicts: dict, used_before: set = (), xv: dict = None) -> list:
    """Each shot -> its media. Priority: reveals and holds, then film order, bursts last; a shot takes the best
    eligible piece of its own noun, else a piece of another noun whose judged picture shows its words ("borrowed"),
    else nothing ("missing": the timeline fills it with a canvas / kit / still). xv (r3 10-14, cross_judge):
    {(noun key, piece id): verdict} — a picture of another noun judged again FOR this noun stands as its own (no
    borrow penalty, its own match); a borrowed picture without one never counts above "illustrative", and a shot looks
    past its own "illustrative" pick for a literal one."""
    xv = xv or {}
    by_topic = {}
    for p in pool:
        by_topic.setdefault(p["topic"], []).append(p)
    used, per_src, out, groups = set(), {}, {}, set()
    cap = max(3, len(shots) // 6)
    src_t = {}                                     # fix-sources 10-14: src_id -> the shot times that show it
    runtime = max((s["t1"] for s in shots), default=0.0) - min((s["t0"] for s in shots), default=0.0)
    vid_cap = max(1, int(math.ceil(runtime / SRC_PER_S)))
    film_people = [n for t in tops.values() if t.get("cls") == "person" for n in names_of(t.get("entity") or t["noun"])]
    timeline = sorted(shots, key=lambda s: s["t0"])
    pos = {s["id"]: k for k, s in enumerate(timeline)}
    prio = sorted(shots, key=lambda s: (s["kind"] in ("burst", "hook"), not (s["reveal"] or s["dur"] >= 1.3), s["t0"]))
    # (sample 10-14: the 1-4-frame hook images go last with the bursts — they took the Nvidia HQ photos that "Today
    #  Nvidia is worth..." needed, and any picture of sentence 1 serves a 2-frame flash)
    hook_topics = {topic_key(s["noun"]) for s in shots if s["kind"] == "hook"}

    def recent_of(s):
        k = pos[s["id"]]
        near = [timeline[j]["id"] for j in range(max(0, k - 2), min(len(timeline), k + 3)) if j != k]
        return {m["src_id"] for i in near for m in out.get(i, {}).get("media", [])}

    for s in prio:
        cls, key = s["cls"], topic_key(s["noun"])
        frames = list(s["frames"]) if s["frames"] else []
        n = s["n"]
        recent = recent_of(s)
        own = [p for p in by_topic.get(key, []) if p["id"] not in used]
        my_names = names_of((tops.get(key) or {}).get("entity"))
        lend = {p["id"]: _may_borrow(s, tops.get(key) or {}, tops[p["topic"]], verdicts.get(p["id"], {}), hook_topics)
                for p in pool if p["id"] not in used and p["topic"] != key}
        other = [p for p in pool if lend.get(p["id"]) or (key, p["id"]) in xv]
        media = []
        for i in range(n):
            fr = frames[i] if i < len(frames) else 0
            best, best_sc, how, best_v = None, -1e9, "", {}
            for group, label in ((own, ""), (other, "borrowed")):
                for p in group:
                    xvv = xv.get((key, p["id"])) if label else None
                    v = xvv or verdicts.get(p["id"], {"match": "unjudged", "ok": True})
                    if p["id"] in used or not _eligible(p, v, s, fr, bool(label) and not xvv) or \
                            _blocked(p, s, src_t, groups, vid_cap):
                        continue
                    lab = "lent" if xvv else label
                    if lab == "borrowed" and v.get("match") == "wrong":
                        if lend.get(p["id"], 0) < 2:
                            continue                           # wrong for its own noun and not showing this one
                        v = dict(v, match="illustrative")     # wrong for its own noun, but it shows these words
                    if _unfit(p, v, s, tops.get(key) or {}, film_people, fr):
                        continue
                    kin = label and _ent(tops.get(key) or {}) and _ent(tops.get(key) or {}) == _ent(tops[p["topic"]])
                    vs = dict(v, match="illustrative") if lab == "borrowed" and v.get("match") == "literal" else v
                    sc = _score(p, vs, s, cls, recent, per_src, cap, used_before, groups) - \
                        ((4 if kin else 12) if lab == "borrowed" else 0)   # fix-sources 10-14: the same named thing
                    #                                  fetched under another noun ("at Denny's" <- Denny's photos);
                    #                                  r3: literal for ANOTHER noun scores as illustrative here
                    if sc > best_sc:
                        best, best_sc, how, best_v = p, sc, lab, v
                if best is not None and best_v.get("match") == "literal" and not (my_names and not names_in(
                        " ".join(str(best.get(k) or "") for k in ("title", "about", "channel")), my_names)):
                    break                                  # (a named noun looks further when its own pick lacks it;
                    #                                        r3: an own "illustrative" pick looks for a lent literal)
            if best is None:
                break
            used.add(best["id"])
            src_t.setdefault(best["src_id"], []).append(s["t0"])
            groups.add(group_of(best))
            per_src[best["src_id"]] = per_src.get(best["src_id"], 0) + 1
            recent.add(best["src_id"])
            v = dict(best_v)
            if how == "borrowed" and v.get("match") == "wrong":
                v["match"] = "illustrative"
            span = (fr / FPS) if fr else (s["dur"] if s["kind"] != "burst" else 0.1)
            media.append({"path": best["path"], "type": best["type"], "source": best["source"],
                          "src_id": best["src_id"], "src_t": best["start"], "dur": best["dur"],
                          "in": round(max(0.0, (float(best["dur"]) - span) / 2) * FPS) / FPS
                          if best["type"] == "video" else 0.0,
                          "frames": fr or None, "match": "borrowed-" + v.get("match", "unjudged") if how == "borrowed"
                          else v.get("match", "unjudged"), "shows": v.get("shows", ""), "credit": best.get("credit"),
                          "url": best.get("url"), "piece": best["id"]}
                         | ({"lent": best["topic"], "why": v.get("why", "")} if how else {}))
        if not media:
            status = "missing"
        else:
            ranks = [MATCH_RANK.get(m["match"].replace("borrowed-", ""), 0) - (1 if "borrowed" in m["match"] else 0)
                     for m in media]
            r = sorted(ranks)[len(ranks) // 2]
            status = "literal" if r >= 3 else "illustrative" if r >= 2 else "generic"
            if len(media) < n:
                status += f" ({len(media)}/{n})"
        out[s["id"]] = {"id": s["id"], "t0": s["t0"], "t1": s["t1"], "kind": s["kind"], "noun": s["noun"],
                        "class": cls, "n": n, "status": status, "media": media}
    return [out[s["id"]] for s in timeline]


def _set_family(pool: list, verdicts: dict, tops: dict) -> None:
    """STORY["family"]: every word written beside a film entity's name in the pool's titles / descriptions / the eyes'
    words ("nvidia geforce rtx 3080 ..." -> geforce, rtx): those are the entity's own brands, not 'another brand'."""
    ents = [_toks(t["entity"]) for t in tops.values() if t.get("entity") and t["cls"] != "person"]
    fam = set()
    for p in pool:
        for text in ((verdicts.get(p["id"]) or {}).get("shows"), p.get("title"), p.get("about")):
            tk = _toks(re.sub(r"[-_]", " ", str(text or "")))
            if any(e and e <= tk for e in ents):
                fam |= tk
    STORY["family"] = fam
    bf = {}                                        # each entity's own BRAND words: names the eyes read beside the
    for t in tops.values():                        # entity's name in 2+ pictures that are no plain word ("GeForce",
        e = _toks(t.get("entity") or "")           # "RTX", "DGX" beside "Nvidia")
        if not e or t["cls"] == "person" or _ent(t) in bf:
            continue
        seen = {}
        for p in pool:
            v = verdicts.get(p["id"]) or {}
            words = _brands(v.get("shows", "")) | _name_toks(v)
            if e <= words:
                for w in words - e:
                    if len(w) >= 3 and not any(c.isdigit() for c in w) and not _plain_word(w) and \
                            w not in BIG_BRANDS and w not in _MODERN and w.lower() not in _PLACE_OF:
                        seen[w] = seen.get(w, 0) + 1
        bf[_ent(t)] = {w for w, n in seen.items() if n >= 2}
    STORY["brand_family"] = bf


_MODERN = set("""laptop laptops smartphone smartphones ceo cto app apps online website websites email wifi usb gpu gpus cpu
cpus ai ui pc pcs led leds lcd hdmi rgb logo logos inc ltd corp llc tech""".split())


def _family_named(p: dict, v: dict, t: dict) -> bool:
    """the picture names one of the noun entity's own brands (STORY["brand_family"]) in what the eyes read or in its
    title"""
    words = _brands(v.get("shows", "")) | _name_toks(v) | _toks(re.sub(r"[-_]", " ", str(p.get("title") or "")))
    return bool(words & STORY.get("brand_family", {}).get(_ent(t), set()))


def literal_units(k: str, t: dict, pool: list, verdicts: dict, film_people: list, vid_cap: int) -> int:
    """the literal pictures a noun's own pool can really give (a file once; past the face / place / staged rules)"""
    held = {"kind": "body", "dur": 1.0}
    return units([p for p in pool if p["topic"] == k and _eligible(p, verdicts.get(p["id"]) or {}, held, 1)
                  and (verdicts.get(p["id"]) or {}).get("match") == "literal"
                  and not _unfit(p, verdicts[p["id"]], held, t, film_people, 1)], vid_cap)


def cross_judge(shots: list, tops: dict, pool: list, verdicts: dict, title: str, work: Path, spend: Spend,
                engine=None, log=print) -> dict:
    """{(noun key, piece id): verdict} — r3 10-14: pictures of OTHER nouns judged again for a noun short on literal
    pictures (v2 counted 13 "borrowed-literal" pictures that showed another noun literally: banknotes under "booth", a
    cleanroom under "$5 trillion"). Candidates: what the borrow rules (_may_borrow) would lend it, best first, at most
    3 per missing picture; a person noun takes a verified face of its own people without the eyes."""
    hook_topics = {topic_key(s["noun"]) for s in shots if s["kind"] == "hook"}
    film_people = [n for t in tops.values() if t.get("cls") == "person" for n in names_of(t.get("entity") or t["noun"])]
    vid_cap = max([t.get("vid_cap", 1) for t in tops.values()] or [1])
    reps = {}
    for s in shots:
        reps.setdefault(topic_key(s["noun"]), {}).setdefault(s["kind"], s)    # one shot of each kind per noun
    xv, todo = {}, []
    for k, t in tops.items():
        need = int(math.ceil(t["need_n"] * LITERAL_WANT))
        have = literal_units(k, t, pool, verdicts, film_people, vid_cap)
        if have >= need:
            continue
        cands = []
        for p in pool:
            v = verdicts.get(p["id"]) or {}
            if p["topic"] == k or not v.get("ok", True) or v.get("text") or v.get("junk") or \
                    v.get("match") in (None, "unjudged"):
                continue
            lv = max(_may_borrow(s, t, tops[p["topic"]], v, hook_topics) for s in reps.get(k, {}).values())
            if not lv or (v.get("match") == "wrong" and lv < 2):
                continue
            if t["cls"] == "person":
                if identity_literal(p, t):
                    xv[(k, p["id"])] = dict(v, match="literal", why="face verified")
                continue
            kin = 3 if _ent(t) and _ent(t) == _ent(tops[p["topic"]]) else 0   # the same named thing first
            cands.append((-10 * (kin + lv) - MATCH_RANK.get(v.get("match"), 0), len(cands), p))
        cands.sort(key=lambda c: c[:2])
        todo += [dict(p, id=f'{p["id"]}@{_h(k)}', topic=k, orig=p["id"])
                 for _, _, p in cands[:max(6, 3 * (need - have))]]
    if todo:
        log(f"sources: {len(todo)} picture(s) of other nouns judged again for "
            f"{len({c['topic'] for c in todo})} noun(s) short on literal pictures")
        got = judge(todo, tops, title, work, spend, engine, log)
        for c in todo:
            v = got.get(c["id"]) or {}
            if v.get("match") not in (None, "unjudged"):
                xv[(c["topic"], c["orig"])] = settle(c, v, tops[c["topic"]])
    return xv


# ── the whole supply ─────────────────────────────────────────────────────────────────────────────────────────────
def _np_sig(p: dict) -> dict:
    sg = p.get("sig") or {}
    if sg and not isinstance(sg.get("hist"), np.ndarray):
        sg["hist"], sg["lay"] = np.asarray(sg["hist"], np.float32), np.asarray(sg["lay"], np.float32)
    return p


def report_of(shots: list, out: list, pool: list, dropped: list, verdicts: dict, why: dict, spend: Spend,
              tops: dict, secs: float) -> dict:
    changes = sum(s["n"] for s in shots)
    st = {}
    for o in out:
        base = o["status"].split(" (")[0]
        st[base] = st.get(base, 0) + 1
    pics = [m for o in out for m in o["media"]]
    by_match = {}
    for m in pics:
        by_match[m["match"]] = by_match.get(m["match"], 0) + 1
    lit = sum(1 for m in pics if m["match"] == "literal")
    ill = sum(1 for m in pics if m["match"] in ("illustrative", "borrowed-literal", "borrowed-illustrative"))
    srcs = sorted({p["source"] for p in pool})
    vv = [verdicts.get(p["id"], {}) for p in pool]
    return {
        "picture_changes": changes, "shots": len(shots), "pictures_supplied": len(pics),
        "missing_pictures": changes - len(pics),
        "literal": lit, "illustrative": ill, "generic": len(pics) - lit - ill,
        "literal_share": round(lit / max(1, changes), 3),
        "literal_or_illustrative_share": round((lit + ill) / max(1, changes), 3),
        "by_match": by_match, "shot_status": st,
        "per_source": {s: {"candidates": sum(1 for p in pool if p["source"] == s),
                           "literal": sum(1 for p, v in zip(pool, vv) if p["source"] == s and v.get("match") == "literal"),
                           "used": sum(1 for m in pics if m["source"] == s)} for s in srcs},
        "candidates": len(pool), "duplicates_dropped": len(dropped),
        "judge": {"text": sum(1 for v in vv if v.get("text")), "not_ok": sum(1 for v in vv if v.get("ok") is False),
                  "wrong": sum(1 for v in vv if v.get("match") == "wrong"),
                  "unjudged": sum(1 for v in vv if v.get("match") == "unjudged")},
        "harvest_drops": why,
        "topics": {k: {"need": t["need_n"], "class": t["cls"],
                       "got": sum(len(o["media"]) for o in out if topic_key(o["noun"]) == k),
                       "candidates": sum(1 for p in pool if p["topic"] == k)} for k, t in tops.items()},
        "spend": spend.summary(), "budget": spend.b, "seconds": round(secs, 1),
        "unique_pieces": len({m["piece"] for m in pics}) == len(pics),
        # r3 10-14: where the literal share is lost (hook flashes / bursts / held body shots) and what stands instead
        "literal_by_kind": {kk: {"pictures": sum(o["n"] for o in out if kind_of(o) == kk),
                                 "literal": sum(1 for o in out if kind_of(o) == kk for m in o["media"]
                                                if m["match"] == "literal")}
                            for kk in ("hook", "body", "burst")},
        "lent_literal": sum(1 for m in pics if m.get("lent") and m["match"] == "literal"),
        "not_literal": [f'{o["id"]} {o["noun"][:28]}: {m["match"]} - {m["shows"][:50]}' for o in out
                        for m in o["media"] if m["match"] != "literal"][:80],
    }


def kind_of(o: dict) -> str:
    return "hook" if o["kind"] == "hook" else "burst" if o["kind"] == "burst" else "body"


# ── fix-v4 10-14: the AUDIT — every held picture judged again against the WORDS said under it ───────────────────────
# review-v3: the noun judge passed 64/69 pictures as literal, by eye 25/40 held body pictures showed the words (a car
# dashboard under "going broke?", a full warehouse under "emptied the shelves", three $1/$5 bills for "$3 million",
# a Nasdaq set under "one bet:", a Chinese tool maker's logo in the cleanroom). The audit shows the pick beside up to
# AUDIT_ALTS other candidates (its own noun's and those of the nouns its sentence names) with the words said NOW and
# their sentence; the best "clear" picture stays, else the best "weak" one, else the shot is marked for a fallback.
AUDIT_ON = os.environ.get("FAST_SRC_AUDIT", "1") != "0"
AUDIT_V = 8
AUDIT_ASKS = 5                  # looks per shot (median fit; the eyes are noisy run to run: 3 still flipped)
AUDIT_ALTS = 5
AUDIT_KINDS = ("body", "reveal", "hold")
AUDIT_FIT = {"clear": "literal", "weak": "illustrative", "no": "generic"}
AUDIT_PROMPT = """You are the picture editor of a fast-cut documentary titled "[TITLE]". At ONE moment of the film the
narrator says the words below and ONE picture is on screen for [DUR] s while they are said. The attached contact sheet
has one CELL per candidate: a grey label strip (P1, P2 ...) above it, the picture, and under it between magenta lines
the lower 30 % of the same picture zoomed 2x. Labels, strips and magenta lines are ours, not part of the pictures.

NARRATOR, NOW: "[NOW]"[REVEAL]
THE WHOLE SENTENCE (context only): "[SENT]"

A viewer hears the words said NOW and sees the picture for well under a second. For EVERY cell:
- "reads_as": what a viewer takes the picture for in half a second (3-8 plain words).
- "names": every readable name, brand, logo or sign word anywhere in the picture, also small ones ([] when none).
- "unrelated_name": the first of those names that has nothing to do with the sentence ("" when none; a name the
  sentence says, its own products and places, and plain words like "PAST DUE" are related).
- "fit": "clear" = the viewer instantly recognises a thing the words said NOW name (a thing, a person, a place, the
  figure said) as the big, sharp main subject near the middle, and nothing in the picture fights the words. Only when
  the words said now name nothing that can be pictured ("Its name:", "and one bet:") may the picture show the
  sentence's subject instead. "weak" = related, but a viewer would not know what it is or why it is shown (a detail
  or texture, blurred, small, cut off, a generic room or object of the right kind with nothing to recognise it by, or
  the sentence's subject while the words said now name something else). "no" = unrelated, wrong, or it contradicts
  the words.
- "why": at most 10 words when not "clear".
Strict rules:
- NAMED THINGS: when the words said NOW name a company, a restaurant chain, a place or a person ("at Denny's", "TSMC",
  "Jensen Huang"), the picture needs THAT one: its sign, logo, building or product, his face. A generic kitchen under
  "at Denny's" = "weak". A name said only elsewhere in the sentence does not count here ("washed dishes at": dishes).
- CONTRADICTION: never the opposite of what THE WHOLE SENTENCE says (full or stocked shelves, pallets of goods under
  "Crypto miners emptied the shelves", even while only "the shelves." is said now).
- AMOUNT: a sum or quantity must look that size: a few single banknotes ($1, $5) under "$3 million" or "trillion" =
  "no"; thick bundles, stacks or pallets of cash = "clear". A picture showing ANOTHER figure (a "$10,000" band) = "no".
- ERA: a year or era ("In 1993") needs something that clearly belongs to that time; modern equipment = "no".
- PEOPLE: a face is "clear" only when its cell says the face was verified as a person the sentence names; an unnamed
  face = "no". A verified person named by the sentence's group ("three engineers") is "clear".
- TEXT AND LOGOS: an unrelated name, logo or sign anywhere in the frame (an exchange logo on a TV set, a machine
  maker's name in a factory) = "no"; anything laid over the picture (tracking boxes, coordinates, HUD lines, captions,
  watermarks) = "no".
- SUBJECT: when half the frame or more is an empty wall, ceiling, floor, sky or the plain side of a box or panel, or
  the subject sits small in a corner = "no".
Then "best": the cell a good editor puts here ("" when no cell is "clear").
Answer ONLY a JSON object: {"cells": [{"id": "P1", "reads_as": "...", "names": [], "unrelated_name": "", "fit": "clear",
"why": ""}], "best": "P1"}

CELLS:
[TILES]"""


def _sentence_at(words: list, t0: float, t1: float) -> tuple:
    """(the words said in [t0, t1), their whole sentence) from the EDL's [[w, s, e], ...]"""
    W = [(str(w[0]), float(w[1]), float(w[2])) for w in words or [] if isinstance(w, (list, tuple)) and len(w) >= 3]
    if not W:
        return "", ""
    now = [k for k, (_w, s, e) in enumerate(W) if t0 - 0.1 <= s < t1 or s < t0 < e - 0.05]
    now = now or [min(range(len(W)), key=lambda j: abs(W[j][1] - t0))]
    end = lambda w: re.sub(r"[\"”’')\]]+$", "", w).endswith((".", "?", "!"))       # noqa: E731
    a, b = now[0], now[-1]
    while a > 0 and not end(W[a - 1][0]):
        a -= 1
    while b < len(W) - 1 and not end(W[b][0]):
        b += 1
    return " ".join(W[k][0] for k in now), " ".join(W[k][0] for k in range(a, b + 1))


def _media_of(p: dict, v: dict, s: dict, fr: int = 0, lent: str = "") -> dict:
    """one supplied picture (assign's media entry)"""
    span = (fr / FPS) if fr else s["dur"]
    return {"path": p["path"], "type": p["type"], "source": p["source"], "src_id": p["src_id"], "src_t": p["start"],
            "dur": p["dur"], "in": round(max(0.0, (float(p["dur"]) - span) / 2) * FPS) / FPS
            if p["type"] == "video" else 0.0, "frames": fr or None, "match": v.get("match", "unjudged"),
            "shows": v.get("shows", ""), "credit": p.get("credit"), "url": p.get("url"), "piece": p["id"]} \
        | ({"lent": lent} if lent else {})


def _json_obj(raw: str) -> dict:
    import footjudge
    raw = re.sub(r"```(?:json)?", "", str(raw or ""))
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if m:
        try:
            got = json.loads(m.group(0))
            if isinstance(got, dict) and isinstance(got.get("cells"), list):
                return got
        except ValueError:
            pass
    return {"cells": [x for x in footjudge._json_list(raw) if x.get("id")], "best": ""}


def verified(p: dict) -> list:
    """the named people whose reference photos this picture's big face matches (identity_pass, SFace >= FACE_ID)"""
    return [n for n, c in sorted((p.get("who") or {}).items(), key=lambda x: -x[1]) if c >= FACE_ID]


def _audit_sheet(batch: list, dest: Path, tw: int = 600) -> Path:
    """the audit's contact sheet: 3 columns of 600-px tiles (v3: a cleanroom's JIETAI machine logo and LPCVD sign were
    unreadable on the judge's 400-px tiles) + the lower 30 % zoomed 2x under each"""
    from PIL import Image, ImageDraw
    import footjudge
    th, bh, sh, cols = tw * 9 // 16, 2 * int(tw * 0.3 * 1080 / 960), 30, 3
    cell = th + bh + sh + 8
    im = Image.new("RGB", (cols * (tw + 8), int(math.ceil(len(batch) / cols)) * cell), (20, 20, 20))
    d = ImageDraw.Draw(im)
    font = footjudge._font(24)
    for k, p in enumerate(batch):
        x, y = (k % cols) * (tw + 8), (k // cols) * cell
        try:
            if p["type"] == "image":
                from PIL import Image as _I
                with _I.open(p["path"]) as q:
                    big = q.convert("RGB").resize((1920, 1080), Image.BILINEAR)
            else:
                r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, float(p['dur']) * 0.5):.2f}", "-i",
                                    p["path"], "-frames:v", "1", "-vf", "scale=1920:1080", "-f", "image2pipe",
                                    "-vcodec", "mjpeg", "-q:v", "3", "-"], capture_output=True, timeout=60)
                big = Image.open(io.BytesIO(r.stdout)).convert("RGB")
        except Exception:                                      # noqa: BLE001
            big = Image.new("RGB", (1920, 1080))
        band = Image.new("RGB", (tw, bh), (255, 0, 255))
        hh = bh // 2 - 2
        band.paste(big.crop((0, 756, 960, 1080)).resize((tw, hh)), (0, 0))
        band.paste(big.crop((960, 756, 1920, 1080)).resize((tw, hh)), (0, hh + 4))
        d.rectangle([x, y, x + tw, y + sh], fill=(200, 200, 200))
        d.text((x + 8, y + 2), f"P{k + 1}", fill=(0, 0, 0), font=font)
        im.paste(big.resize((tw, th), Image.LANCZOS), (x, y + sh))
        im.paste(band, (x, y + sh + th + 2))
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=88)
    return dest


def _audit_cands(s: dict, cur: str, out: list, tops: dict, pool: list, verdicts: dict, xv: dict, film_people: list,
                 vid_cap: int, said: str, byid: dict, now: str = "") -> list:
    """[the current pick] + up to AUDIT_ALTS unused candidates of the shot's noun and of the nouns its sentence names
    that pass every rule assign applies (eligible, unblocked, fit), literal first, one per look-alike group"""
    key = topic_key(s["noun"])
    t = tops.get(key) or {}
    taken, src_t, groups = set(), {}, set()
    for o in out:
        for m in o["media"]:
            taken.add(m["piece"])
            if o["id"] != s["id"]:
                src_t.setdefault(m["src_id"], []).append(o["t0"])
                if m["piece"] in byid:
                    groups.add(group_of(byid[m["piece"]]))
    st = _stems(said)

    def near(k, tt):
        if k == key:
            return True
        if tt.get("entity") and names_in(said, names_of(tt["entity"])):
            return True
        nn = _stems(plain_noun(tt.get("noun") or ""))
        return bool(nn) and len(nn & st) >= min(2, len(nn))
    rel = {k for k, tt in tops.items() if near(k, tt)}
    fr = int(s["frames"][0]) if s.get("frames") else 0
    cs = []
    for p in pool:
        if p["topic"] not in rel or p["id"] in taken:
            continue
        v = (xv.get((key, p["id"])) if p["topic"] != key else None) or verdicts.get(p["id"]) or {}
        if v.get("match") not in ("literal", "illustrative") or not _eligible(p, v, s, fr) or \
                _blocked(p, s, src_t, groups, vid_cap) or _unfit(p, v, s, t, film_people, fr):
            continue
        sc = MATCH_RANK[v["match"]] + (0.5 if p["topic"] == key else 0) + (0.6 if verified(p) else 0) + \
            (0.3 if (p["type"] == "video") == (s.get("want") == "video") else 0)
        cs.append((sc, p))
    # fix-v4 (run 1): one topic's pictures filled every slot (5 Jensen photos beside the kitchen under "at Denny's.",
    # the Denny's photos never shown) -> round robin over the topics, the ones the words said NOW name first
    now_st = _stems(now)
    said_now = lambda k: k == key or bool(tops[k].get("entity") and names_in(now, names_of(tops[k]["entity"]))) \
        or bool(_stems(plain_noun(tops[k].get("noun") or "")) & now_st)                         # noqa: E731
    by_t = {}
    for _sc, p in sorted(cs, key=lambda c: -c[0]):
        if group_of(p) not in {group_of(q) for q in by_t.get(p["topic"], [])}:
            by_t.setdefault(p["topic"], []).append(p)
    order = sorted(by_t, key=lambda k: (not said_now(k), k != key, -max(MATCH_RANK.get(
        ((verdicts.get(q["id"]) or {}).get("match")), 0) for q in by_t[k])))
    pick, seen, r = [], set(), 0
    while len(pick) < AUDIT_ALTS and any(len(by_t[k]) > r for k in order):
        for k in order:
            if len(by_t[k]) > r and group_of(by_t[k][r]) not in seen and len(pick) < AUDIT_ALTS:
                seen.add(group_of(by_t[k][r]))
                pick.append(by_t[k][r])
        r += 1
    return ([byid[cur]] if cur in byid else []) + pick


def audit(shots: list, out: list, tops: dict, pool: list, verdicts: dict, xv: dict, words: list, title: str,
          work: Path, spend: Spend, engine=None, log=print) -> dict:
    """the WORDS judge (see AUDIT_PROMPT) on every held single-picture shot; `out` is changed in place: a better
    "clear" candidate replaces the pick, each picture's match becomes the audit's (clear literal / weak illustrative /
    no generic), a shot with nothing that is not "no" loses its picture and gets o["fallback"] ("hero": an era /
    money reveal becomes its hero word; "runon": the picture before runs on). Cached in work/audit.json."""
    import footjudge
    byid = {p["id"]: p for p in pool}
    film_people = [n for t in tops.values() if t["cls"] == "person" for n in names_of(t.get("entity") or t["noun"])]
    runtime = max((s["t1"] for s in shots), default=0.0) - min((s["t0"] for s in shots), default=0.0)
    vid_cap = max(1, int(math.ceil(runtime / SRC_PER_S)))
    cache = _rj(work / "audit.json", {}) or {}
    o_by = {o["id"]: o for o in out}
    jobs = []
    for s in shots:
        o = o_by.get(s["id"])
        if o is None or s["kind"] not in AUDIT_KINDS or s["n"] != 1 or s["dur"] < 0.3:
            continue
        now, sent = _sentence_at(words, s["t0"], s["t1"])
        cur = o["media"][0]["piece"] if o["media"] else ""
        cands = _audit_cands(s, cur, out, tops, pool, verdicts, xv, film_people, vid_cap, f"{now} {sent}", byid, now)
        if cands:
            jobs.append((s, o, now, sent, cands, _h(AUDIT_V, s["noun"], now, sent, [p["id"] for p in cands])))

    def ask1(s, now, sent, cands, k, r):
        """one look at the candidates (rotated by r: the eyes favour the first cells) -> {cells by piece id, best}"""
        if not spend.take("audit_calls"):
            return None
        rot = (2 * r) % len(cands)
        order = cands[rot:] + cands[:rot]
        sheet = _audit_sheet(order, work / "audit" / f"a_{k}_{r}.jpg")
        lines = []
        for j, p in enumerate(order, 1):
            who = verified(p)
            lines.append(f'P{j}: source {p["source"]} "{str(p.get("title") or "")[:70]}"'
                         + (f' — face verified as {", ".join(who)}' if who else ""))
        prompt = (AUDIT_PROMPT.replace("[TITLE]", title or "a documentary").replace("[DUR]", f"{s['dur']:.1f}")
                  .replace("[NOW]", now).replace("[SENT]", sent).replace("[TILES]", "\n".join(lines))
                  .replace("[REVEAL]", "\n(This is a REVEAL: the picture must show exactly what is said now.)"
                           if s.get("reveal") else ""))
        try:
            raw, eyes = footjudge.ask(engine, prompt, [sheet], prefer=_env("FAST_SRC_VISION") or "gemini")
        except Exception as e:                                 # noqa: BLE001 - the noun judge's pick stays
            log(f"  sources: audit of {s['id']} failed — {str(e)[:120]}")
            return None
        got = _json_obj(raw)
        cells = {}
        for x in got.get("cells") or []:
            m = re.match(r"P(\d+)$", str(x.get("id") or "").strip().upper())
            if m and 1 <= int(m.group(1)) <= len(order):
                f = str(x.get("fit") or "").lower()
                un = str(x.get("unrelated_name") or "").strip()
                cells[order[int(m.group(1)) - 1]["id"]] = {"fit": f if f in AUDIT_FIT else "weak",
                                                           "unrelated": "" if un.lower() in ("none", "n/a", "-")
                                                           else un[:40],
                                                           "reads_as": str(x.get("reads_as") or "")[:60],
                                                           "why": str(x.get("why") or "")[:80],
                                                           "names": [str(n)[:30] for n in x.get("names") or []
                                                                     if isinstance(x.get("names"), list)][:6]}
        b = re.match(r"P(\d+)$", str(got.get("best") or "").strip().upper())
        return {"cells": cells, "best": order[int(b.group(1)) - 1]["id"] if b and 1 <= int(b.group(1)) <= len(order)
                else "", "eyes": eyes} if cells else None

    def one(job_):
        """AUDIT_ASKS looks (run 2-4: one look flipped the same ChatGPT phone from "clear" to "no: awkward framing"
        between runs) -> per picture the MEDIAN fit, an unrelated name only when most looks read it, the best most
        looks agree on"""
        s, _o, now, sent, cands, k = job_
        if k in cache:
            return cache[k]
        looks = [x for x in (ask1(s, now, sent, cands, k, r) for r in range(AUDIT_ASKS)) if x]
        if not looks:
            return None
        rank = {"no": 0, "weak": 1, "clear": 2}
        cells = {}
        for p in cands:
            cs = [lk["cells"][p["id"]] for lk in looks if p["id"] in lk["cells"]]
            if not cs:
                continue
            fs = sorted(rank.get(c["fit"], 1) for c in cs)
            f = {v: kk for kk, v in rank.items()}[fs[(len(fs) - 1) // 2]]      # the median (the lower of two)
            uns = [c["unrelated"] for c in cs if c.get("unrelated")]
            un = max(set(uns), key=uns.count) if len(uns) * 2 > len(cs) else ""
            pick_c = next((c for c in cs if c["fit"] == f), cs[0])
            con = next((c for c in cs if c["fit"] == "no" and re.search(r"contradict", c.get("why") or "", re.I)), None)
            if con is not None:                        # a contradiction one look sees is one (run 11: a forklift in
                f, pick_c = "no", con                  # a full warehouse "clear" 2:1 under "emptied the shelves")
            cells[p["id"]] = dict(pick_c, fit=f, unrelated=un, looks=[c["fit"] for c in cs],
                                  whys=[c.get("why", "")[:60] for c in cs])
        bests = [lk["best"] for lk in looks if lk.get("best")]
        best = max(set(bests), key=bests.count) if bests and bests.count(max(set(bests), key=bests.count)) * 2 > \
            len(looks) else ""
        ans = {"cells": cells, "best": best, "eyes": looks[0].get("eyes"), "looks": len(looks)}
        if cells:
            cache[k] = ans
        return ans

    with ThreadPoolExecutor(max_workers=3) as ex:
        answers = list(ex.map(one, jobs))
    _wj(work / "audit.json", cache)
    return _audit_apply(jobs, answers, tops, verdicts, xv, log, out)


def _said_now(k: str, now: str, tops: dict) -> bool:
    """the words said now name topic k (its entity, or its noun's words)"""
    t = tops.get(k) or {}
    return bool(t.get("entity") and names_in(now, names_of(t["entity"]))) or \
        bool(_stems(plain_noun(t.get("noun") or "")) & _stems(now))


def _audit_veto(name: str, s: dict, sent: str, tops: dict) -> bool:
    """the eyes' "unrelated name" counts only when it is a real foreign name: not a number / short mark / plain word,
    not a word of the sentence, the noun or any of the film's names, not a word the pool reads beside the film's names
    (run 2 vetoed TecDAX on the Frankfurt floor, "CES" behind Jensen Huang, "2788" on Nvidia's HQ, "tsmc" under TSMC)"""
    own = {w.lower().removesuffix("'s") for w in re.findall(r"[A-Za-z][A-Za-z0-9&'-]*",
                                                           f'{sent} {s.get("noun")} {s.get("desc")} {s.get("entity")}')}
    own |= {w.lower().removesuffix("'s") for t in tops.values()
            for w in re.findall(r"[A-Za-z][A-Za-z0-9&'-]*", f'{t.get("entity") or ""} {t.get("noun") or ""}')}
    own |= set(STORY.get("family") or ()) | set(STORY.get("names") or ()) | set(STORY.get("main") or ())
    for fam in (STORY.get("brand_family") or {}).values():
        own |= set(fam)
    return bool(_foreign_name({"names": [name]}, own, plain_ok=True))


def _second_clear(jobs: list, answers: list, a: int, out: list, chosen_src: set, need: float = 0.0):
    """another unused picture of shot a's own noun the looks called "clear" for shot a's words (not its pick, not
    the same file / look-alike group), or None"""
    sa, oa, _now, _sent, cands, _k = jobs[a]
    cells = (answers[a] or {}).get("cells") or {}
    used = {m["piece"] for o in out for m in o.get("media") or []} | \
        {m["piece"] for o in out for m in o.get("kept_media") or []}
    cur = next((p for p in cands if (oa.get("media") or [{}])[0].get("piece") == p["id"]), None)
    for p in cands:
        if (cells.get(p["id"]) or {}).get("fit") == "clear" and p["id"] not in used and \
                p["topic"] == topic_key(sa["noun"]) and p["src_id"] not in chosen_src and \
                (p["type"] == "image" or float(p.get("dur") or 0) >= need - 1.0 / FPS) and (cur is None or (p["src_id"] != cur["src_id"] and group_of(p) != group_of(cur))):
            return p
    return None


def _audit_apply(jobs: list, answers: list, tops: dict, verdicts: dict, xv: dict, log=print, out=None) -> dict:
    """the audit's answers on the shots, reveals and holds first, then film order; a candidate goes to one shot"""
    rep = {"audited": 0, "clear": 0, "weak": 0, "no": 0, "swapped": [], "fallback": [], "rows": []}
    chosen, chosen_src = set(), set()
    order = sorted(range(len(jobs)), key=lambda j: (not (jobs[j][0]["reveal"] or jobs[j][0]["kind"] == "hold"),
                                                    jobs[j][0]["t0"]))
    for j in order:
        s, o, now, _sent, cands, _k = jobs[j]
        ans = answers[j]
        if not ans or not ans.get("cells"):
            continue
        rep["audited"] += 1
        cells = {pid: (dict(c, fit="no", why=f"unrelated name: {c['unrelated']}") if c.get("unrelated") and
                       _audit_veto(c["unrelated"], s, _sent, tops) else c) for pid, c in ans["cells"].items()}
        own_k = topic_key(s["noun"])
        own_now = bool((_stems(plain_noun(s["noun"])) or _stems(s["noun"])) & _stems(now))
        ent_ = _ent(tops.get(own_k) or {})
        capped = {p["id"] for p in cands if p["topic"] != own_k and own_now and not _said_now(p["topic"], now, tops)
                  and not (ent_ and _ent(tops.get(p["topic"]) or {}) == ent_)}
        # (run 3: server racks lent by "One server rack costs about" stood "clear" under the reveal "$3 million.",
        #  a ChatGPT novelty heatsink under "thousands of its chips." — the shot's own noun is said now: another
        #  noun's picture is at best "weak" unless that noun is said now too or names the same thing)
        fit = lambda p: "weak" if p["id"] in capped and (cells.get(p["id"]) or {}).get("fit") == "clear" else \
            (cells.get(p["id"]) or {}).get("fit", "")                                   # noqa: E731
        cur = cands[0] if o["media"] and cands[0]["id"] == o["media"][0]["piece"] else None
        free = [p for p in cands if p is cur or (p["id"] not in chosen and not (
            p["src_id"] in chosen_src and (p["source"] in SINGLE_SOURCES or p["type"] == "image")))]
        clear = [p for p in free if fit(p) == "clear"]
        stranger = lambda p: not verified(p) and any(f[0] >= FACE_MIN for f in p.get("faces") or [])   # noqa: E731
        weak = sorted((p for p in free if fit(p) == "weak" and (p is cur or not stranger(p))),
                      key=lambda p: (p["id"] in capped, p["topic"] != own_k))   # (run 6: an unnamed elderly man in
        #                                                                         a suit under "and one bet:")
        if cur is not None and fit(cur) == "clear":
            pick = cur
        elif clear:                                    # own noun first, the eyes' "best" breaks a tie
            pick = sorted(clear, key=lambda p: (p["topic"] != own_k, p["id"] != ans.get("best")))[0]
        else:
            pick = cur if cur is not None and fit(cur) == "weak" else (weak[0] if weak else None)
        row = f'{s["t0"]:6.2f} {now[:34]:34} '
        cls = (tops.get(topic_key(s["noun"])) or {}).get("cls", "")
        hero_ok = cls == "era" and re.search(r"\b(1[6-9]\d\d|20\d\d)\b", s["noun"]) or \
            s["reveal"] and (cls == "money" or re.search(r"\d", s["noun"]))
        year_only = cls == "era" and re.fullmatch(r"(in|by|since|back in)?\s*(1[6-9]\d\d|20\d\d)s?",
                                                  s["noun"].strip().lower())
        if pick is not None and (fit(pick) != "clear" and hero_ok or year_only):
            pick = None                                # a year / a sum with no clear picture: its hero word says it
            #                                            ("In 1993": the year itself, v3's rack of cables read as nothing)
        if pick is None:
            fb = "hero" if hero_ok else "runon"
            o.update(kept_media=o["media"], media=[], status="missing", fallback=fb, audit="no")
            rep["no"] += 1
            rep["fallback"].append([s["id"], s["t0"], fb, now])
            rep["rows"].append(row + f"NO -> {fb} ({'; '.join((cells.get(p['id']) or {}).get('reads_as', '') for p in cands[:3])})")
            continue
        f = fit(pick)
        if cur is None or pick["id"] != cur["id"]:
            key = topic_key(s["noun"])
            v = (xv.get((key, pick["id"])) if pick["topic"] != key else None) or verdicts.get(pick["id"]) or {}
            fr = int(s["frames"][0]) if s.get("frames") else 0
            old = (cells.get(cur["id"]) or {}).get("reads_as", "") if cur is not None else "-"
            o["media"] = [_media_of(pick, v, s, fr, pick["topic"] if pick["topic"] != key else "")]
            rep["swapped"].append([s["id"], s["t0"], old, (cells.get(pick["id"]) or {}).get("reads_as", "")])
        chosen.add(pick["id"])
        chosen_src.add(pick["src_id"])
        m = o["media"][0]
        m.update(match=AUDIT_FIT[f], audit=f, reads_as=(cells.get(pick["id"]) or {}).get("reads_as", ""))
        if verified(pick):
            m["who"] = verified(pick)
        o["status"], o["audit"] = AUDIT_FIT[f], f
        rep[f] += 1
        rep["rows"].append(row + f'{f:5} {m["reads_as"][:50]}' + (" (swapped)" if cur is None or pick is not cur else ""))
    # a "weak" picture right after a "clear" one of the same noun: the clear one runs on over it (v3: tea and $1 bills
    # under "broke? Its name:" after the empty wallet) — surge._audit_fallbacks keeps the weak one when it cannot
    film = sorted(range(len(jobs)), key=lambda j: jobs[j][0]["t0"])
    for a, b in zip(film, film[1:]):
        sa, oa = jobs[a][0], jobs[a][1]
        sb, ob = jobs[b][0], jobs[b][1]
        ea = oa.get("eff_audit") or oa.get("audit")            # a run-on shot shows the clear picture before it
        if ob.get("audit") == "weak" and ea == "clear" and sa["noun"] == sb["noun"] and \
                not re.search(r"[.?!][\"”’')]*\s+\S", jobs[a][2]) and \
                abs(sa["t1"] - sb["t0"]) < 0.02 and sb["kind"] == "body" and not sb["reveal"]:
            p2 = _second_clear(jobs, answers, a, out or [], chosen_src, sb["dur"])
            if p2 is not None:                         # final run: a run-on made 1.4-1.7 s holds and took the body
                key = topic_key(sb["noun"])            # to 103 changes/min — a 2nd clear picture of the same noun
                v = verdicts.get(p2["id"]) or {}       # (judged clear for the words just before) keeps the pace
                fr = int(sb["frames"][0]) if sb.get("frames") else 0
                ob["kept_media"] = ob["media"]
                ob["media"] = [dict(_media_of(p2, v, sb, fr, p2["topic"] if p2["topic"] != key else ""),
                                    match="literal", audit="clear", reads_as=answers[a]["cells"][p2["id"]].get(
                                        "reads_as", ""))]
                ob.update(status="literal", eff_audit="clear", second=True)
                chosen.add(p2["id"])
                chosen_src.add(p2["src_id"])
                rep["fallback"].append([sb["id"], sb["t0"], "2nd clear picture of the noun", jobs[b][2]])
                continue
            ob.update(kept_media=ob["media"], media=[], status="missing", fallback="runon", eff_audit="clear")
            rep["fallback"].append([sb["id"], sb["t0"], "runon (weak after clear)", jobs[b][2]])
        elif ob.get("audit") == "weak" and ea == "clear" and abs(sa["t1"] - sb["t0"]) < 0.02 and \
                sb["kind"] == "body" and not sb["reveal"] and re.match(r"^\S+[.?!][\"”’')]*\s+\S", jobs[b][2]):
            # run 7: e-waste cut in on "games." (the cut leads "The first one flopped" while the last word of the
            # sentence before is still said) read as "video games = garbage": the picture before runs on
            ob.update(kept_media=ob["media"], media=[], status="missing", fallback="runon", runon_any=True,
                      eff_audit="clear")
            rep["fallback"].append([sb["id"], sb["t0"], "runon (weak, starts on the last word before)", jobs[b][2]])
    log(f"sources: audit — {rep['audited']} held pictures judged against their words: clear {rep['clear']}, weak "
        f"{rep['weak']}, no {rep['no']}; {len(rep['swapped'])} swapped, fallbacks {len(rep['fallback'])}")
    return rep


def supply(cutlist, job, engine=None, title: str = "", budget: dict = None, sources=None, judge_on: bool = True,
           log=print, workers: int = 3, remember: bool = False, keep_raw: bool = False, card_ground: str = "") -> dict:
    """The cut list's media: {"shots": [...], "report": {...}} (see the module doc). Cached per job: a second run
    re-uses every search, download, piece and verdict under <job>/fast/sources/. card_ground: the family's card
    ground for portraits a 16:9 crop would cut (GLOW #130D11, PAPER #FEFEFE)."""
    global CARD_GROUND
    if card_ground:
        CARD_GROUND = card_ground
    t_0 = time.time()
    _load_env()
    job = Path(job)
    work = job / "fast" / "sources"
    work.mkdir(parents=True, exist_ok=True)
    shots = shots_of(cutlist)
    if not shots:
        return {"shots": [], "report": {"picture_changes": 0}}
    runtime = max(s["t1"] for s in shots) - min(s["t0"] for s in shots)
    tops = topics_of(shots)
    vid_cap = max(1, int(math.ceil(runtime / SRC_PER_S)))
    for t in tops.values():
        t["vid_cap"] = vid_cap                     # scenes one video may give this film (assign's per-file rule)
    ents = [str(t.get("entity") or "") for t in tops.values() if t.get("entity") and t["cls"] != "person"]
    main = max(set(ents), key=ents.count) if ents else ""
    STORY.update(main=_toks(main), words={w for t in tops.values() if t["cls"] != "person"
                                          for w in _toks(plain_noun(t["noun"]))},
                 names={w for t in tops.values() for w in _toks(t.get("entity") or "")})
    film_people = [n for t in tops.values() if t["cls"] == "person" for n in names_of(t.get("entity") or t["noun"])]
    spend = Spend(budget, runtime)
    srcs = tuple(sources or ("yt", "pexels", "wiki", "ia"))
    taken = set()
    log(f"sources: {len(shots)} shots, {sum(s['n'] for s in shots)} picture changes, {len(tops)} nouns, "
        f"{runtime:.1f} s — sources {','.join(srcs)}")
    # nouns only real footage can show (names, companies, eras, events) go first: they get the YouTube budget
    first = ("person", "company", "event", "era", "product")
    order = sorted(tops.values(), key=lambda t: (t["cls"] not in first and not t.get("entity"), -t["need_n"]))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        got = list(ex.map(lambda t: gather(t, work, spend, srcs, taken, log), order))
    why = {}
    pool = []
    for ps, w in got:
        pool += [_np_sig(p) for p in ps]
        for k, v in w.items():
            why[k] = why.get(k, 0) + v
    # fix-sources 10-14: of two copies of one photo the one that names its subject stays ("Chris Malachowsky
    # (54986972670).jpg" over "NVIDIA Roundtable (54986972670).jpg")
    pool.sort(key=lambda p: not names_in(" ".join(str(p.get(k) or "") for k in ("title", "about", "channel")),
                                         names_of(tops.get(p["topic"], {}).get("entity"))))
    pool, dropped = dedupe(pool)
    log(f"sources: {len(pool)} distinct candidates ({len(dropped)} look-alikes dropped)")
    face_pass(pool, work)
    verdicts = judge(pool, tops, title, work, spend, engine, log) if judge_on else {}
    salvaged = salvage_corners(pool, verdicts, log) if judge_on else 0
    if judge_on:
        identity_pass(pool, tops, work, log)       # r3 10-14: a verified face is literal before the pool is counted
        for p in pool:
            verdicts[p["id"]] = settle(p, verdicts.get(p["id"]) or {}, tops.get(p["topic"]) or {})
        _set_family(pool, verdicts, tops)
        # second pass: a noun whose judged pool is thin on pictures that show it asks its sources again (Pexels gave
        # graphics cards for "crypto miners": YouTube may have the mining rigs). r3 10-14: thin = under LITERAL_WANT
        # literal pictures per picture it needs (was: under half), and every source is asked again, deeper (deep)
        weak = []
        held = {"kind": "body", "dur": 1.0}          # fix-sources 10-14: count what assign may really use — pictures
        for k, t in tops.items():                  # that pass the face / place / staged / size rules, a file once
            good = [p for p in pool if p["topic"] == k and _eligible(p, verdicts.get(p["id"]) or {}, held, 1)
                    and verdicts[p["id"]].get("match") in ("literal", "illustrative")
                    and not _unfit(p, verdicts[p["id"]], held, t, film_people)]
            lit = literal_units(k, t, pool, verdicts, film_people, vid_cap)
            if units(good, vid_cap) < t["need_n"] or lit < math.ceil(t["need_n"] * LITERAL_WANT):
                weak.append(t)
        if weak:
            log(f"sources: second pass for {len(weak)} noun(s) thin on literal pictures: "
                + ", ".join(t["noun"] for t in weak))
            with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
                more = list(ex.map(lambda t: gather(t, work, spend, srcs, taken, log, want_n=max(
                    4, int(math.ceil(t["need_n"] * 2.0))), deep=True), weak))
            new = []
            for ps, w in more:
                new += [_np_sig(p) for p in ps]
                for k, v in w.items():
                    why[k] = why.get(k, 0) + v
            kept, dropped2 = dedupe(pool + new)
            dropped += dropped2
            new = [p for p in kept if p["id"] not in {q["id"] for q in pool}]
            face_pass(new, work)
            verdicts.update(judge(new, tops, title, work, spend, engine, log))
            salvaged += salvage_corners(new, verdicts, log)
            pool = kept
            identity_pass(pool, tops, work, log)
            for p in new:
                verdicts[p["id"]] = settle(p, verdicts.get(p["id"]) or {}, tops.get(p["topic"]) or {})
    try:
        used_before = set((_rj(USED_FILE, {}) or {}).get("pieces", []))
    except AttributeError:
        used_before = set()
    if not judge_on:
        identity_pass(pool, tops, work, log)
    for p in pool:                                 # fix-sources 10-14: "literal" for a named place / company needs its
        if verdicts.get(p["id"]):                  # name in the picture or its source (an empty diner booth for
            verdicts[p["id"]] = settle(p, verdicts[p["id"]], tops.get(p["topic"]) or {})   # "Denny's booth")
    _set_family(pool, verdicts, tops)
    xv = cross_judge(shots, tops, pool, verdicts, title, work, spend, engine, log) if judge_on else {}
    out = assign(shots, tops, pool, verdicts, used_before, xv)
    aud = {}
    if judge_on and AUDIT_ON:                      # fix-v4 10-14: every held picture judged against its words
        words = (_rj(job / "fast" / "edl.json", {}) or {}).get("words") or []
        aud = audit(shots, out, tops, pool, verdicts, xv, words, title, work, spend, engine, log)
    byid = {p["id"]: p for p in pool}
    for o in out:                                  # fix-v4: who a picture shows (the label chips name him there)
        for m in o["media"]:
            who = verified(byid.get(m["piece"]) or {})
            if who:
                m["who"] = who
    rep = report_of(shots, out, pool, dropped, verdicts, why, spend, tops, time.time() - t_0)
    rep["audit"] = {k: v for k, v in aud.items() if k != "rows"}
    rep["audit_rows"] = aud.get("rows", [])
    rep["corner_bugs_salvaged"] = salvaged
    unfit = {p["id"]: _unfit(p, verdicts.get(p["id"], {}), {"kind": "body", "dur": 1.0}, tops.get(p["topic"]) or {},
                             film_people) for p in pool}
    rep["unfit"] = {}
    for why_ in unfit.values():
        if why_:
            rep["unfit"][why_] = rep["unfit"].get(why_, 0) + 1     # pictures kept off their own noun, by rule
    rep["repeats"] = len([m["src_id"] for o in out for m in o["media"]]) - \
        len({m["src_id"] for o in out for m in o["media"]})       # files shown twice (scenes of one video count)
    _wj(work / "pool.json", [{k: v for k, v in p.items() if k != "sig"} | {"verdict": verdicts.get(p["id"]),
                                                                          "unfit": unfit.get(p["id"], "")}
                             for p in pool])
    _wj(work / "supply.json", {"v": SRC_V, "title": title, "shots": out})
    if not keep_raw:
        rep["raw_cleaned_mb"] = round(clean_raw(work), 1)
    _wj(work / "report.json", rep)
    if remember:
        d = _rj(USED_FILE, {}) or {}
        d["pieces"] = (list(d.get("pieces", [])) + [m["piece"] for o in out for m in o["media"]])[-20000:]
        _wj(USED_FILE, d)
    log(f"sources: {rep['pictures_supplied']}/{rep['picture_changes']} pictures — literal {rep['literal']}, "
        f"illustrative {rep['illustrative']}, generic {rep['generic']}, missing {rep['missing_pictures']} "
        f"({rep['seconds']:.0f} s)")
    return {"shots": out, "report": rep}


def media_map(result: dict) -> dict:
    """supply()'s answer as fast/timeline.render_cuts media: {item id: spec, "<id>.<j>": spec per burst image},
    spec = {path, type: video|image, ss}."""
    out = {}
    for o in result.get("shots", []):
        specs = [{"path": m["path"], "type": m["type"], "ss": m.get("in", 0.0)} for m in o.get("media", [])]
        if not specs:
            continue
        out[o["id"]] = specs[0] if len(specs) == 1 else specs
        if len(specs) > 1:
            out.update({f'{o["id"]}.{j}': sp for j, sp in enumerate(specs)})
    return out


def clean_raw(work: Path) -> float:
    """Deletes the downloaded sections / stock files once their pieces exist (harvest manifests keep re-runs free of
    downloads; youtube.cut_clip drops its sections the same way). MB freed."""
    mb = 0.0
    for f in (Path(work) / "raw").glob("*"):
        if f.is_file():
            mb += f.stat().st_size / 1e6
            f.unlink(missing_ok=True)
    return mb


def prune(job) -> float:
    """After delivery (Robin: intermediates go once the video is out): every piece supply.json does not use, the raw
    downloads and the contact sheets. Searches, manifests and verdicts stay (small). MB freed."""
    work = Path(job) / "fast" / "sources"
    used = {m["path"] for o in (_rj(work / "supply.json", {}) or {}).get("shots", []) for m in o.get("media", [])}
    mb = clean_raw(work)
    for d in ("pieces", "sheets"):
        for f in (work / d).glob("*"):
            if f.is_file() and str(f) not in used and str(f.with_suffix(".jpg")) not in used:
                mb += f.stat().st_size / 1e6
                f.unlink(missing_ok=True)
    return mb


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="FAST shot supply: cut list -> media per shot")
    ap.add_argument("job")
    ap.add_argument("cutlist")
    ap.add_argument("--title", default="")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--sources", default="yt,pexels,wiki,ia")
    ap.add_argument("--budget", default="", help="json, e.g. '{\"yt_videos\": 6}'")
    ap.add_argument("--keep-raw", action="store_true", help="keep the downloaded sections / stock files")
    a = ap.parse_args(argv)
    cut = _rj(Path(a.cutlist))
    res = supply(cut, a.job, title=a.title, budget=json.loads(a.budget) if a.budget else None,
                 sources=[s for s in a.sources.split(",") if s], judge_on=not a.no_judge,
                 log=lambda m: print(m, flush=True), keep_raw=a.keep_raw)
    print(json.dumps(res["report"], indent=1, ensure_ascii=False)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
