#!/usr/bin/env python3
"""docgfx.py — the Documentary look's graphics: quiet, premium scenes that carry real information.

A channel whose style says `"look": {"graphics": "documentary"}` gets these instead of the
motion.py templates. They follow one rule above all: a graphic shows a real fact the voice does
not — a place and a date, a figure and its source, a comparison, a sequence, a documented quote —
or one short line at a real turn of the story. No stickers, icons, clip-art or retyped narration.

Scene types:
    dateline   ATLANTA, GEORGIA — a thin gold rule — April 23, 1985 (over soft-focus footage)
    number     one figure counting up, its unit, what it means, where it comes from
    chart      2-6 bars on warm paper, the one that matters highlighted, the source underneath
    timeline   3-5 dated events on a line the camera travels along
    quote      a documented quote, word by word, with who said it and when
    pivot      one short serif line where the story turns
    question   the question the next part answers, in a gold box

Look: EB Garamond for lines, numbers and quotes; Roboto Condensed for labels (both OFL, bundled
in assets/fonts). Cream ink, one gold accent, blurred real pictures from this video's own footage
behind the words, paper for data, slow eased motion, fine film grain. Colours and fonts come from
the style file's `look` (accent, title_font) and can be changed there.

Try every scene type without making a video (writes preview/docgfx/*.mp4):

    python docgfx.py preview
"""

import base64
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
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
FONTS = HERE / "assets" / "fonts"
W, H, FPS = 1920, 1080, 30
TYPES = ("dateline", "number", "chart", "timeline", "quote", "pivot", "question", "card", "step", "social", "chapter",
         "place", "pull", "table", "price", "wanted", "phone", "stats", "chat", "wheel", "inventory", "minimap",
         "yearmark", "typed")
LENGTH = {"dateline": 5.0, "number": 6.0, "chart": 8.0, "timeline": 8.5, "quote": 7.5, "pivot": 4.6, "question": 4.2,
          "card": 5.6, "step": 3.2, "social": 5.2, "chapter": 3.8, "place": 4.4, "pull": 6.5, "table": 7.5, "price": 4.6, "wanted": 5.2, "phone": 5.6, "stats": 4.8, "chat": 5.4, "wheel": 5.0, "inventory": 5.0, "minimap": 5.0,
          "yearmark": 5.0, "typed": 5.2}

SCENES_PROMPT = """You are the graphics designer of a premium documentary YouTube channel — the calm, expensive
look of a streaming documentary. The video is titled "[INSERT TITLE HERE]".

The narration is cut into PARTS below. For each part, design at most ONE graphic that adds real information
at one moment of that part, using one of these types:

- "dateline" — a new place or time begins:
  {"type": "dateline", "place": "ATLANTA, GEORGIA", "date": "April 23, 1985", "note": "Coca-Cola headquarters"}
- "number" — one figure that matters:
  {"type": "number", "value": "200000", "prefix": "", "suffix": "", "unit": "blind taste tests", "context": "before a single can was sold", "source": "Coca-Cola, 1985"}
- "chart" — a comparison with real numbers, 2 to 6 bars:
  {"type": "chart", "title": "U.S. cola market share, 1984", "unit": "%", "bars": [{"label": "Coca-Cola", "value": 21.8, "color": "#E4002B"}, {"label": "Pepsi", "value": 18.6, "color": "#004B93"}], "highlight": 0, "source": "Beverage Digest"}
- "timeline" — 3 to 5 dated events, in order:
  {"type": "timeline", "title": "Seventy-nine days", "events": [{"date": "April 23", "label": "New Coke launches"}, {"date": "July 11", "label": "Coca-Cola Classic returns"}]}
- "quote" — a documented quote, word for word:
  {"type": "quote", "quote": "...", "who": "Roberto Goizueta", "role": "Chairman, Coca-Cola", "year": "1985"}
- "pivot" — the story turns, at most 7 words: {"type": "pivot", "line": "But the numbers were wrong."}
- "question" — the question the next part answers, at most 6 words: {"type": "question", "line": "So what went wrong?"}
- "step" — the title card of one step of a routine, a list or a how-to:
  {"type": "step", "n": "2", "title": "Leave-in conditioner", "note": "on soaking-wet hair"}
- "card" — a practical tip or the exact words to say (to a barber, a doctor, a bank), 1 to 3 phrases highlighted:
  {"type": "card", "kicker": "Tell your barber", "text": "Keep the length and remove bulk with layers, not thinning shears.", "highlight": ["layers", "not thinning shears"]}
- "social" — two people follow or unfollow each other on social media (a split, a new couple, a feud going public):
  {"type": "social", "action": "unfollow", "from": "Lamine Yamal", "to": "Alex Padilla", "mutual": true, "note": "late 2024"}
- "place" — a new city or place the story moves to, as a big centred card over the footage:
  {"type": "place", "place": "CHICAGO", "sub": "ILLINOIS"}
- "pull" — one real sentence from a real article, over a darkened real photo, with the outlet, the writer and the date:
  {"type": "pull", "text": "LaRue Martin Jr. went from the bright lights of the NBA to making truck deliveries for UPS.", "outlet": "The Sun", "byline": "Jim Sheridan", "role": "US Sport Reporter", "date": "21 Mar 2023", "subject": "LaRue Martin"}
- "table" — a small table of real numbers (2 to 5 rows), for a stat line or a comparison:
  {"type": "table", "title": "", "columns": ["Statistic", "Career average"], "rows": [{"label": "Games played", "value": "67 games"}, {"label": "Points per game", "value": "18.2"}], "source": "Basketball-Reference"}
- {"type": "none"} — nothing real to add here. Fewer, better graphics beat a weak one.

Every graphic also has:
- "part": the part number
- "at": 3 to 8 words copied EXACTLY from that part's narration, where the graphic should appear

RULES
- Real facts only: numbers, dates, places, colours and quotes you are certain of — best, ones the narration
  itself states. When not certain, use a dateline, pivot, question or none instead. Never invent a quote.
- On-screen text adds what the voice does not say — a date, a place, a figure, a source, a name — or it is
  one short line at a real turn. Never retype the narration as a sentence.
- "pivot" and "question" together at most once in every four parts. Never the same type in neighbouring parts.
- A chart or number always has a real source (the organisation or publication, and the year when known).
- A part of a whole ("190 of 200 laps") is a number (value 190, unit "laps led", context "of 200 laps"), never a chart
  of the part against the whole; a chart compares three or more real things.
- A record or a "first" is true for its time: "a race record in 1965", never "fastest ever" unless it still stands.
- "color" only for a real brand, team, party or flag colour you know; otherwise leave it out.
- "value" and bar values are plain digits (a decimal point is allowed, no commas); a range stays the range the narration
  says, the two figures joined by a hyphen ("value": "80000-120000") — never one number from its middle, never split
  into "prefix" and "value"; all words are in [INSERT LANGUAGE HERE].
- Keep text short: place 32 characters, labels 28, note and context 60, title 48, quote 160.

Return ONLY a JSON array, one object per part, in order.
[INSERT EXTRA HERE]
PARTS:
[INSERT CHUNKS HERE]"""


# ── helpers ──────────────────────────────────────────────────────────────────
def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s)


def _clean(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


# ── figures: a range stays a range, every figure is written the way the video's language writes it ─────────────
# The model wrote a UN estimate of 80,000-120,000 as prefix "80 000–" + value 120000: the prefix was cut to four
# characters and the count-up printed "80 0120,000". A figure that is not ONE plain number (a range, a ratio,
# words around two numbers) is now shown as written, without a count, and never cut.
_FIG = re.compile(r"\d{1,3}(?:[ \u00a0\u2009]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*")
_SPACE_LANGS = ("czech", "češ", "cestin", "slovak", "sloven", "polish", "polsk", "german", "deutsch", "french",
                "françai", "francai", "russian", "ukrain", "swedish", "svensk", "norweg", "norsk", "finnish", "suomi",
                "hungar", "magyar", "bulgar", "estonian", "latvian", "lithuan", "croat", "serbian")
_DOT_LANGS = ("spanish", "español", "espanol", "italian", "portug", "dutch", "nederl", "danish", "dansk", "turkish",
              "türk", "indones", "romanian", "greek", "vietnam")


def seps(lang: str) -> list:
    """[thousands, decimal] of the video's language: English 1,234.5 — Czech, Polish, German, French 1 234,5 (a
    no-break space) — Spanish, Italian, Dutch 1.234,5."""
    low = str(lang or "").lower()
    if any(k in low for k in _SPACE_LANGS):
        return ["\u00a0", ","]
    if any(k in low for k in _DOT_LANGS):
        return [".", ","]
    return [",", "."]


def _group(v: float, lang: str) -> bool:
    """Whether a figure gets thousands separators: from 1,000 in English and German ("2 400"); in Czech, Polish and
    the other space-grouping languages from 10 000 (their typography leaves "1800" alone)."""
    low = str(lang or "").lower()
    four = seps(lang)[0] != "\u00a0" or any(k in low for k in ("german", "deutsch"))
    return len(str(int(abs(float(v))))) >= (4 if four else 5)


def fig(v: float, dec: int, lang: str, group: bool = None) -> str:
    """A figure in the video's language: 120000 -> "120 000" (Czech), "120,000" (English)."""
    th, dp = seps(lang)
    s = f"{abs(float(v)):,.{max(0, int(dec))}f}"
    if not (_group(v, lang) if group is None else group):
        s = s.replace(",", "")
    s = s.replace(",", "\x00").replace(".", dp).replace("\x00", th)
    return ("-" if float(v) < 0 else "") + s


def _fig_parse(tok: str, lang: str):
    """(value, decimals, grouped) of one figure as written ("600 000", "1,500", "62,5", "3.5"), or None."""
    th, dp = seps(lang)
    t = re.sub(r"[ \u00a0\u2009]", "", str(tok))
    grouped = t != str(tok)
    if "," in t and "." in t:                               # 1,234.5 / 1.234,5: the last one is the decimal point
        d = "," if t.rfind(",") > t.rfind(".") else "."
        t = t.replace("." if d == "," else ",", "").replace(d, ".")
        grouped = True
    elif "," in t or "." in t:
        ch = "," if "," in t else "."
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t) and (t.count(ch) > 1 or ch == "," or dp == ","):
            t, grouped = t.replace(ch, ""), True            # "800,000" anywhere, "35.000" where "," is the decimal
        else:
            t = t.replace(ch, ".")
    try:
        return float(t), (len(t.split(".")[1]) if "." in t else 0), grouped
    except ValueError:
        return None


def fig_text(text: str, lang: str) -> str:
    """Every figure in a line of text written in the language ("80,000" in Czech -> "80 000"; a figure already right
    is left alone, and a year is never split), a range joined by an en dash ("13-24" -> "13–24")."""
    def one(m):
        p = _fig_parse(m.group(0), lang)
        if p is None:
            return m.group(0)
        v, dec, grouped = p
        want = fig(v, dec, lang, group=grouped or len(str(int(abs(v)))) >= 5)
        flat = lambda s: re.sub(r"[ \u00a0\u2009]", " ", s)
        return m.group(0) if flat(want) == flat(m.group(0)) else want
    out = _FIG.sub(one, str(text or ""))
    return re.sub(r"(?<=\d)\s*[-‐‑−–—]\s*(?=\d)", "–", out)


def _cut(v, n: int) -> str:
    """Text cut to n characters at a word boundary — never inside a word or a figure."""
    t = re.sub(r"\s+", " ", str(v or "")).strip()
    if len(t) <= n:
        return t
    head = t[:n + 1].rsplit(" ", 1)[0] if " " in t[:n + 1] else t[:n]
    for _ in range(2):                                      # never ends on a dangling "mit", "of", "a"
        last = head.rsplit(" ", 1)
        if len(last) == 2 and re.fullmatch(r"[^\W\d_]{1,3}", last[1]) and last[1].islower():
            head = last[0]
    return head.rstrip(" ,;:–-")


# a range as the narration or a context line says it: "600 000 až 1 000 000", "80,000-120,000", "20 to 30"
_RANGE = re.compile(r"(" + _FIG.pattern + r")\s*(?:[-‐‑−–—]|\b(?:až|do|to|bis|and|und|i|a|lub|or|nebo)\b)\s*(" + _FIG.pattern + r")", re.I)


def ranges_in(text: str, lang: str) -> list:
    """[(low, high, "low–high" as the language writes it)] — every range a line of text states."""
    out = []
    for m in _RANGE.finditer(str(text or "")):
        a, b = _fig_parse(m.group(1), lang), _fig_parse(m.group(2), lang)
        if a and b and a[0] < b[0]:
            out.append((a[0], b[0], fig_text(f"{m.group(1)}–{m.group(2)}", lang)))
    return out


def without(text: str, shown: str, lang: str) -> str:
    """A line of text without the figures the big number already shows: "nejčastěji uváděný odhad: 600 000 až
    1 000 000" under "600 000–1 000 000" -> "nejčastěji uváděný odhad"."""
    have = set()
    for m in _FIG.finditer(str(shown or "")):
        p = _fig_parse(m.group(0), lang)
        if p:
            have.add(round(p[0], 6))

    def drop(m):
        nums = [_fig_parse(x.group(0), lang) for x in _FIG.finditer(m.group(0))]
        return "" if nums and all(n and round(n[0], 6) in have for n in nums) else m.group(0)
    out = re.sub(r"(?:" + _RANGE.pattern + r")|(?:" + _FIG.pattern + r")", drop, str(text or ""), flags=re.I)
    return re.sub(r"\s{2,}", " ", out).strip(" ,;:–—-")


def figure(value, prefix, suffix, lang: str, context: str = "") -> dict:
    """How a number scene shows its figure: {"value", "decimals", "group", "prefix", "suffix"} for ONE plain
    number, which counts up — or {"text"} for a range or anything with more than one number in it ("80000-120000",
    a model's "80 000–" prefix before 120000, "20" + "–30 thousand"), shown as written. None: no figure at all.
    A value sitting exactly in the middle of a range its own context states (800000 beside "600 000 až 1 000 000")
    is a midpoint nobody reported: the range is shown instead."""
    raw = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    pre, suf = _cut(prefix, 24), _cut(suffix, 24)
    toks = list(_FIG.finditer(raw))
    if not toks:
        return None
    one = re.fullmatch(r"([-−]?) ?(" + _FIG.pattern + r")", raw)
    # a count only for ONE plain figure: never with a second number, a dash or a word in front of it ("ca. 5")
    if one and not re.search(r"\d|[–—]| - |^-|-$", pre + suf) and not re.search(r"[^\W\d_]", pre):
        p = _fig_parse(one.group(2), lang)
        if p is None:
            return None
        v = -p[0] if one.group(1) else p[0]
        for lo, hi, txt in ranges_in(context, lang):
            if lo < v < hi and abs(v - (lo + hi) / 2) <= 0.005 * (hi - lo):
                return {"text": txt}
        p8, s12 = _cut(prefix, 8), _cut(suffix, 12)
        return {"value": v, "decimals": p[1], "group": p[2] or _group(v, lang),     # a word keeps its space: "ca. 5"
                "prefix": p8 + (" " if p8[-1:].isalpha() else ""), "suffix": (" " if s12[:1].isalpha() else "") + s12}
    gap = lambda x, y: " " if x and y and (x[-1].isalpha() or x[-1] == "." or y[0].isalpha()) else ""   # "20 tysięcy", "ca. 5"
    return {"text": fig_text(f"{pre}{gap(pre, raw)}{raw}{gap(raw, suf)}{suf}", lang)}


def plain(text: str, lang: str):
    """{"pre", "value", "decimals", "group", "post"} when a table cell holds ONE plain number (it counts up), else
    None (a range such as "8–10", a ratio, words with two numbers: shown as written)."""
    toks = list(_FIG.finditer(str(text or "")))
    if len(toks) != 1 or re.search(r"[–—]| - ", str(text)):     # "10 dni – miesiąc" is a range in words
        return None
    m = toks[0]
    p = _fig_parse(m.group(0), lang)
    if p is None or re.search(r"[^\W\d_]", text[:m.start()]):      # "co najmniej 2": words first, no count
        return None
    return {"pre": text[:m.start()], "value": p[0], "decimals": p[1], "group": p[2] or len(str(int(abs(p[0])))) >= 5,
            "post": text[m.end():]}


_EVER = re.compile(r"\s*\b(ever|of all time|all[- ]time|in history)\b", re.I)


def of_its_time(sc: dict, title: str) -> dict:
    """A story set decades ago: "the fastest Indy 500 ever run" was true in 1965, not today. The model keeps
    writing it, so a superlative with "ever" on a graphic of an old story is said as true for its time
    (a "first" stays first forever and is left alone)."""
    years = [int(y) for y in re.findall(r"\b(1[5-9]\d\d|20[0-2]\d)\b", str(title or ""))]
    if not years or min(years) > time.localtime().tm_year - 10:
        return sc
    for key in ("context", "unit", "title", "note", "line"):
        v = sc.get(key)
        if isinstance(v, str) and _EVER.search(v) and re.search(r"\b\w{2,}est\b|\b(best|worst|most|least|record)\b", v, re.I) and not re.search(r"\bfirst\b", v, re.I):
            sc[key] = _EVER.sub("", v).strip() + " at the time"
    return sc


def normalise(spec: dict, lang: str = "") -> dict:
    """A safe scene from loose model JSON — or None when there is nothing to draw. `lang`: the video's language,
    which writes its figures (thousands and decimal separators)."""
    if not isinstance(spec, dict):
        return None
    t = str(spec.get("type") or "").strip().lower()
    if t not in TYPES:
        return None
    out = {"type": t}
    if t == "dateline":
        out.update(place=_clean(spec.get("place"), 40).upper(), date=_clean(spec.get("date"), 40),
                   note=_clean(spec.get("note"), 70))
        if not (out["place"] or out["date"]):
            return None
    elif t == "wheel":
        # GTA6's weapon wheel: up to 8 slots (kind + name), the one meant, its name, a line, three stats 0-100
        kinds = ("pistol", "smg", "rifle", "shotgun", "sniper", "melee", "throwable", "heavy")
        slots = []
        for s in (spec.get("slots") or [])[:8]:
            if isinstance(s, dict):
                k = str(s.get("kind") or "").lower()
                slots.append({"kind": k if k in kinds else "pistol", "name": _clean(s.get("name"), 18)})
        if not slots:
            slots = [{"kind": k, "name": ""} for k in kinds]
        st = spec.get("stats") if isinstance(spec.get("stats"), dict) else {}
        stats = {k: max(0.0, min(100.0, _num(st.get(k)) or 50.0)) for k in ("damage", "rate", "range")}
        try:
            foc = int(float(spec.get("focus") or 0))
        except (TypeError, ValueError):
            foc = 0
        out.update(slots=slots, focus=max(0, min(7, foc)), title=_clean(spec.get("title"), 22), sub=_clean(spec.get("sub"), 24),
                   stats=stats)
        if not out["title"]:
            return None
    elif t == "inventory":
        # GTA6's inventory: a header, 3-15 items (name + count), the one meant, one line about it
        items = []
        for it in (spec.get("items") or [])[:15]:
            if isinstance(it, dict) and _clean(it.get("name"), 16):
                try:
                    cnt = max(1, int(float(it.get("count") or 1)))
                except (TypeError, ValueError):
                    cnt = 1
                items.append({"name": _clean(it.get("name"), 16), "count": cnt})
        if len(items) < 3:
            return None
        try:
            foc = int(float(spec.get("focus") or 0))
        except (TypeError, ValueError):
            foc = 0
        out.update(items=items, focus=max(0, min(len(items) - 1, foc)), title=_clean(spec.get("title"), 20),
                   desc=_clean(spec.get("desc"), 70))
    elif t == "minimap":
        # GTA6's minimap: a game tag (GTA V / GTA VI / RDR2) and the line it is about
        out.update(tag=_clean(spec.get("tag"), 12), label=_clean(spec.get("label"), 36))
        if not out["label"]:
            return None
    elif t == "stats":
        # GTA6's status bars: 1-4 bars (label, icon, value 0-100), the bracketed one, a line under them
        bars = []
        for b in (spec.get("bars") or [])[:4]:
            if not isinstance(b, dict) or not _clean(b.get("label"), 18):
                continue
            ic = str(b.get("icon") or "").lower()
            v = _num(b.get("value"))
            bars.append({"label": _clean(b.get("label"), 18), "value": max(0.0, min(100.0, v if v is not None else 60.0)),
                         "icon": ic if ic in ("heart", "bolt", "eye", "muscle", "star", "food", "money") else "star"})
        if not bars:
            return None
        try:
            foc = int(float(spec.get("focus") or 0))
        except (TypeError, ValueError):
            foc = 0
        out.update(bars=bars, focus=foc, label=_clean(spec.get("label"), 40))
    elif t == "chat":
        # GTA6's livestream chat: a channel name, a viewer count, 4-10 short messages
        msgs = [{"user": re.sub(r"[^A-Za-z0-9_]", "", str(m.get("user") or ""))[:18] or "viewer", "text": _clean(m.get("text"), 70)}
                for m in (spec.get("messages") or [])[:10] if isinstance(m, dict) and _clean(m.get("text"), 70)]
        if len(msgs) < 3:
            return None
        out.update(messages=msgs, channel=_clean(spec.get("channel"), 24), viewers=_clean(spec.get("viewers"), 12))
    elif t == "phone":
        # GTA6's phone app: its name and subtitle, the badge over its scanned picture, up to four feature rows
        icons = ("car", "money", "shield", "pin", "star", "eye", "user", "signal", "chat")
        rows = []
        for r in (spec.get("rows") or [])[:4]:
            if not isinstance(r, dict) or not _clean(r.get("title"), 22):
                continue
            ic = str(r.get("icon") or "").lower()
            try:
                lvl = max(0, min(3, int(float(r.get("level") or 0))))
            except (TypeError, ValueError):
                lvl = 0
            rows.append({"title": _clean(r.get("title"), 22), "sub": _clean(r.get("sub"), 22),
                         "icon": ic if ic in icons else "star", "level": lvl,
                         "kind": "money" if str(r.get("kind") or "").lower() == "money" else "dots"})
        ai = str(spec.get("app_icon") or "car").lower()
        out.update(app=_clean(spec.get("app"), 16), app_sub=_clean(spec.get("app_sub"), 24), badge=_clean(spec.get("badge"), 22),
                   app_icon=ai if ai in icons else "car", rows=rows,
                   layout="map" if str(spec.get("layout") or "").lower() == "map" else "scan")
        if not out["app"]:
            return None
    elif t == "wanted":
        # GTA6's wanted HUD: how many stars, which crime icon is bracketed, the line it is about
        try:
            stars = max(0, min(6, int(float(spec.get("stars") or 0))))
        except (TypeError, ValueError):
            stars = 0
        icons = ["camera", "witness", "outfit", "person", "gun"]
        foc = str(spec.get("focus") or "").lower()
        out.update(stars=stars, focus=next((i for i, n in enumerate(icons) if n in foc), 1),
                   label=_clean(spec.get("label"), 40), sub=_clean(spec.get("sub"), 50))
        if not out["label"]:
            return None
    elif t == "yearmark":
        # DISCOVERY: the dotted-paper timeline rolls to one year, a picture of the thing of that year above it and a
        # short label (the reference's "PACHACUTI" at 1450, "OCCUPATION BY AT LEAST 1420")
        try:
            year = int(re.sub(r"[^0-9-]", "", str(spec.get("year") or ""))[:5])
        except ValueError:
            return None
        if not 100 <= year <= 2100:
            return None
        out.update(year=year, label=_clean(spec.get("label"), 34).upper(), emblem=_clean(spec.get("emblem"), 160))
        if not out["label"]:
            return None
    elif t == "typed":
        # DISCOVERY: one sentence typed on a dark page — the key line of the moment (a source and its date, a claim)
        out.update(line=_clean(spec.get("line") or spec.get("text"), 150))
        if len(out["line"]) < 8:
            return None
    elif t == "price":
        # ROADSIDE's price card: the price as written ("$0.20") and its unit ("per slice")
        f = figure(spec.get("value"), spec.get("prefix"), spec.get("suffix"), lang, context=str(spec.get("unit") or ""))
        if f is None:
            return None
        txt = f.get("text") or f"{f.get('prefix') or ''}{fig(f['value'], f.get('decimals') or 0, lang)}{f.get('suffix') or ''}"
        if "$" not in txt and not re.search(r"[€£¥¢]|cent", txt):
            txt = "$" + txt
        out.update(text=_clean(txt, 14), unit=_clean(spec.get("unit"), 24))
    elif t == "number":
        # ONE plain figure counts up; a range ("80000-120000") or a figure with words around two numbers is shown as
        # written (figure) — a range is never cut into a prefix, never averaged into one number
        f = figure(spec.get("value"), spec.get("prefix"), spec.get("suffix"), lang,
                   context=f"{spec.get('context') or ''} {spec.get('unit') or ''}")
        if f is None:
            return None
        out.update(f)
        # a range shown big is not said again underneath ("odhad: 600 000 až 1 000 000" -> "odhad")
        ctx = without(spec.get("context"), f["text"], lang) if f.get("text") else spec.get("context")
        out.update(unit=_clean(spec.get("unit"), 40), context=_cut(ctx, 80), source=_clean(spec.get("source"), 60))
    elif t == "chart":
        bars = []
        for b in (spec.get("bars") or [])[:6]:
            if not isinstance(b, dict) or _num(b.get("value")) is None:
                continue
            col = str(b.get("color") or "").strip()
            bars.append({"label": _clean(b.get("label"), 30), "value": _num(b.get("value")),
                         "color": col if re.fullmatch(r"#[0-9a-fA-F]{6}", col) else ""})
        if len(bars) < 2 or max(b["value"] for b in bars) <= 0:
            return None
        hl = spec.get("highlight")
        out.update(title=_clean(spec.get("title"), 56), unit=_clean(spec.get("unit"), 12), bars=bars,
                   highlight=int(hl) if isinstance(hl, (int, float)) and 0 <= int(hl) < len(bars) else -1,
                   source=_clean(spec.get("source"), 60))
        # the ledger chart's big line ("WHO GOT THE MONEY", the title is then its small kicker) and a money sign before
        # the figures — only the ledger skin (look.docgfx.chart_skin) draws them; added only when given, so every other
        # chart's scene (and its cache key) stays exactly as it was
        for k_, n_ in (("headline", 40), ("prefix", 3)):
            if _clean(spec.get(k_), n_):
                out[k_] = _clean(spec.get(k_), n_)
        if out.get("headline") and out.get("unit", "")[:1] in "$£€¥" and not out.get("prefix"):
            out["prefix"], out["unit"] = out["unit"][:1], out["unit"][1:].strip()     # "$m" as the unit: "$800m"
    elif t == "card":
        text = _clean(spec.get("text"), 170)
        if not text:
            return None
        hl = [h for h in (_clean(x, 48) for x in (spec.get("highlight") or []) if isinstance(x, str))
              if h and h.lower() in text.lower()][:3]
        out.update(kicker=_clean(spec.get("kicker"), 30).upper(), text=text, highlight=hl)
    elif t == "step":
        title = _clean(spec.get("title"), 34).upper()
        if not title:
            return None
        out.update(n=_clean(spec.get("n"), 4), title=title, note=_clean(spec.get("note"), 60))
    elif t == "timeline":
        ev = [{"date": _clean(e.get("date"), 22), "label": _clean(e.get("label"), 60)}
              for e in (spec.get("events") or [])[:5] if isinstance(e, dict) and (e.get("date") or e.get("label"))]
        if len(ev) < 2:
            return None
        out.update(title=_clean(spec.get("title"), 48), events=ev)
    elif t == "social":
        a, b = _clean(spec.get("from"), 28), _clean(spec.get("to"), 28)
        action = str(spec.get("action") or "unfollow").strip().lower()
        if not (a and b) or action not in ("unfollow", "follow"):
            return None
        out.update(action=action, frm=a, to=b, mutual=bool(spec.get("mutual", action == "unfollow")),
                   note=_clean(spec.get("note"), 40), platform=_clean(spec.get("platform"), 16))
    elif t == "place":
        place = _clean(spec.get("place"), 28).upper()
        if not place:
            return None
        out.update(place=place, sub=_clean(spec.get("sub"), 34).upper())
    elif t == "pull":
        text = _clean(spec.get("text") or spec.get("quote"), 190).strip('"“”')
        if len(text.split()) < 3:
            return None
        out.update(text=text, outlet=_clean(spec.get("outlet"), 40), byline=_clean(spec.get("byline") or spec.get("who"), 40),
                   role=_clean(spec.get("role"), 40), date=_clean(spec.get("date") or spec.get("year"), 24),
                   subject=_clean(spec.get("subject"), 60), query=_clean(spec.get("query"), 90))
    elif t == "table":
        rows = []
        for r in (spec.get("rows") or [])[:5]:
            if isinstance(r, dict) and (r.get("label") or r.get("value")):
                val = fig_text(_cut(r.get("value"), 32), lang)       # wraps to a second line rather than lose words
                rows.append({"label": _clean(r.get("label"), 34), "value": val, "num": plain(val, lang)})
        if len(rows) < 2:
            return None
        cols = [_clean(c, 26) for c in (spec.get("columns") or [])[:2] if isinstance(c, str)]
        out.update(title=_clean(spec.get("title"), 48), columns=(cols + ["", ""])[:2], rows=rows,
                   source=_clean(spec.get("source"), 60))
    elif t == "quote":
        q = _clean(spec.get("quote"), 170).strip('"“”')
        if len(q.split()) < 3:
            return None
        out.update(quote=q, who=_clean(spec.get("who"), 40), role=_clean(spec.get("role"), 50),
                   year=_clean(spec.get("year"), 12))
    else:
        line = _clean(spec.get("line"), 70)
        if not line:
            return None
        out["line"] = line
    return out


# ── the moment each graphic lands on ──────────────────────────────────────────────
def _moment(entries: list, words: str, lo: float, hi: float) -> float:
    """The start of the subtitle cue where `words` are spoken inside [lo, hi), or -1."""
    want = [w for w in _fold(words).split() if len(w) > 1]
    if not want:
        return -1.0
    best, best_t = 0.0, -1.0
    for i, (st, en, txt) in enumerate(entries):
        if st < lo - 1 or st >= hi:
            continue
        hay = set(_fold(" ".join(e[2] for e in entries[i:i + 2])).split())
        score = sum(1 for w in want if w in hay) / len(want)
        if score > best + 1e-6:
            best, best_t = score, st
    return best_t if best >= 0.5 else -1.0


# ── grounds: this video's own real pictures, blurred ─────────────────────────────
def _pictures(job: Path, total: float) -> list:
    """[(second, path)] — YouTube clips and stock clips placed near the words they were found for,
    then stills (second -1: anywhere)."""
    out = []
    words = 0
    try:
        words = len((job / "script.txt").read_text(encoding="utf-8").split())
    except OSError:
        pass
    clock = (words / 140.0 * 60.0) / total if words and total > 0 else 1.0
    clock = clock if 0.6 <= clock <= 1.6 else 1.0
    try:
        for r in json.loads((job / "youtube" / "clips.json").read_text(encoding="utf-8")):
            if Path(r["path"]).exists():
                out.append((float(r["t"]) / clock, Path(r["path"])))
    except (OSError, ValueError, KeyError):
        pass
    try:
        raw = json.loads((job / "broll_tags.json").read_text(encoding="utf-8"))
        win = float(raw.pop("_win_s", 0) or 0)
        if not win:
            rows = json.loads((job / "broll_queries.json").read_text(encoding="utf-8"))
            win = float((rows[0] if rows else {}).get("win_s") or 15)
        for name, w in raw.items():
            p = job / "pexels" / name
            if p.exists():
                out.append(((int(w) + 0.5) * win / clock, p))
    except (OSError, ValueError, TypeError, AttributeError, IndexError):
        pass
    for p in sorted((job / "images").glob("*.jpg")) if (job / "images").is_dir() else []:
        # pathlib's glob matches dot-files: on the T7 (exFAT) macOS writes an AppleDouble "._scene_00.jpg" beside every
        # still, it sorted first, and every WORKSHOP strip took one as its photo — three strips on black (v3 sample)
        if not p.name.startswith("."):
            out.append((-1.0, p))
    return out


def _frame(src: Path, tmp: Path) -> Path:
    if src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        return src
    import subprocess
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                       capture_output=True, text=True)
    try:
        d = float(p.stdout.strip() or 0)
    except ValueError:
        d = 0.0
    out = tmp / f"{src.stem}_{abs(hash(str(src))) % 99999}.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, d * 0.45):.2f}", "-i", str(src),
                    "-frames:v", "1", "-vf", "scale=1280:-2", "-q:v", "3", str(out)], capture_output=True)
    return out if out.exists() else None


def ground_uri(src: Path, blur: float, bright: float, tmp: Path, sat: float = 0.85) -> str:
    """A real picture made into a quiet ground: cover-cropped, desaturated a little, darkened, blurred."""
    from PIL import Image, ImageEnhance, ImageFilter
    f = _frame(src, tmp)
    if f is None:
        return ""
    try:
        im = Image.open(f).convert("RGB")
    except OSError:
        return ""
    tw, th = 1280, 720
    s = max(tw / im.width, th / im.height)
    im = im.resize((max(tw, int(im.width * s + 0.5)), max(th, int(im.height * s + 0.5))), Image.LANCZOS)
    x, y = (im.width - tw) // 2, (im.height - th) // 2
    im = im.crop((x, y, x + tw, y + th))
    im = ImageEnhance.Color(im).enhance(sat)
    im = ImageEnhance.Brightness(im).enhance(bright)
    if blur > 0:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


# ── the page ────────────────────────────────────────────────────────────────────
_FONT_CSS = {"css": None}


def _font_css() -> str:
    if _FONT_CSS["css"] is None:
        faces = [("Doc Serif", "normal", "400 800", "EB-Garamond.ttf"),
                 ("Doc Serif", "italic", "400 800", "EB-Garamond-Italic.ttf"),
                 ("Doc Sans", "normal", "100 900", "Roboto-Condensed.ttf"),
                 ("Doc Sans", "italic", "100 900", "Roboto-Condensed-Italic.ttf"),
                 ("Doc Display", "normal", "100 900", "InterDisplay-Black.ttf"),
                 ("Doc Body", "normal", "700", "Inter-Bold.ttf"),
                 ("Doc Body", "normal", "600", "Inter-SemiBold.ttf"),
                 ("Doc Type", "normal", "100 900", "CourierPrime-Bold.ttf"),   # the countdown card's typed title
                 ("Doc Typer", "normal", "100 900", "CourierPrime.ttf"),       # DISCOVERY's typed line
                 ("Doc Bold", "normal", "850 900", "Montserrat-Black.ttf"),   # the "boxes" item card
                 ("Doc Bold", "normal", "100 849", "Montserrat-ExtraBold.ttf"),
                 ("Doc Play", "normal", "400 900", "PlayfairDisplay.ttf"),   # ROADSIDE's cards
                 ("Doc Cond", "normal", "100 900", "Oswald-Bold.ttf")]   # VOLTAGE's neon number card
        css = []
        for fam, style, wt, name in faces:
            f = FONTS / name
            if f.exists():
                css.append(f"@font-face{{font-family:'{fam}';font-style:{style};font-weight:{wt};"
                           f"src:url(data:font/ttf;base64,{base64.b64encode(f.read_bytes()).decode()});font-display:block}}")
        _FONT_CSS["css"] = "".join(css)
    return _FONT_CSS["css"]


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><style>
__FONTS__
html,body{margin:0;width:1920px;height:1080px;overflow:hidden;background:#0D0C0A}
*{box-sizing:border-box}
#cam{position:absolute;inset:0;overflow:hidden;transform-origin:50% 50%}
#ground{position:absolute;left:-60px;top:-34px;width:2040px;height:1148px;background-size:cover;background-position:center;transform-origin:50% 50%}
#shade,#grain,#vig{position:absolute;inset:0;pointer-events:none}
#grain{opacity:var(--grain);mix-blend-mode:overlay;background-size:512px 512px}
.serif{font-family:__SERIF__}
.display{font-family:__DISPLAY__}
.body{font-family:'Doc Body','Inter',Arial,sans-serif}
.sans{font-family:'Doc Sans','Roboto Condensed','Arial Narrow',sans-serif}
.type{font-family:'Doc Type','Courier Prime','Courier New',monospace}
.typer{font-family:'Doc Typer','Courier Prime','Courier New',monospace}
.bold{font-family:'Doc Bold','Montserrat','Arial Black',sans-serif}
.play{font-family:'Doc Play','Playfair Display',Georgia,serif}
.cond{font-family:'Doc Cond','Oswald','Arial Narrow',sans-serif}
#ground2{position:absolute;left:-60px;top:-34px;width:2040px;height:1148px;background-size:cover;background-position:center;transform-origin:50% 50%;pointer-events:none}
.ghost{position:absolute;left:0;top:0;width:100%;pointer-events:none;mix-blend-mode:screen}
.lining{font-variant-numeric:lining-nums tabular-nums;font-feature-settings:"lnum" 1,"tnum" 1}
.ink{color:var(--ink)} .soft{color:var(--soft)} .gold{color:var(--accent)}
.mask{overflow:hidden;display:block;padding-bottom:.08em;margin-bottom:-.08em}
.line{display:block}
.abs{position:absolute}
</style></head><body><div id="cam"><div id="ground"></div><div id="ground2"></div><div id="shade"></div><div id="scene"></div><div id="vig"></div></div><div id="grain"></div>
<script>
const S = __SCENE__;
const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));
const seg=(t,a,b)=>clamp((t-a)/(b-a));
const eo5=x=>1-Math.pow(1-x,5), eo3=x=>1-Math.pow(1-x,3), eio3=x=>x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2, eSine=x=>-(Math.cos(Math.PI*x)-1)/2;
const $=(h)=>{const d=document.createElement('div');d.innerHTML=h.trim();return d.firstChild};
const esc=s=>String(s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const root=document.documentElement.style;
root.setProperty('--ink',S.ink); root.setProperty('--soft',S.soft); root.setProperty('--accent',S.accent);
root.setProperty('--grain',S.paper?'.09':'.08');
const scene=document.getElementById('scene'), ground=document.getElementById('ground'), shade=document.getElementById('shade');
const D=S.duration, OUT=Math.max(0.2,D-0.5);
let parts={};
// a figure in the video's language: S.sep = [thousands, decimal] (English 1,234.5 — Czech 1 234,5); grp false = no groups
function fmt(v,dec,grp){const sp=S.sep||[',','.'];const p=Math.abs(Number(v)).toFixed(dec).split('.');if(grp!==false)p[0]=p[0].replace(/\B(?=(\d{3})+(?!\d))/g,sp[0]);return (Number(v)<0&&/[1-9]/.test(p.join(''))?'-':'')+p.join(sp[1])}

// film grain: one noise tile, moved every other frame
(function(){const c=document.createElement('canvas');c.width=c.height=512;const x=c.getContext('2d');const im=x.createImageData(512,512);
 let s=1234567;for(let i=0;i<im.data.length;i+=4){s=(s*16807)%2147483647;const v=(s&255);im.data[i]=im.data[i+1]=im.data[i+2]=v;im.data[i+3]=255}
 x.putImageData(im,0,0);document.getElementById('grain').style.backgroundImage=`url(${c.toDataURL()})`})();

function lines(el){   // wrap each rendered line of words in a mask, for the line-by-line rise
  const words=el.textContent.split(/\s+/).filter(Boolean); el.innerHTML=words.map(w=>`<span class="w">${esc(w)} </span>`).join('');
  const rows=[];let top=null;for(const sp of el.querySelectorAll('.w')){if(top===null||Math.abs(sp.offsetTop-top)>4){rows.push([]);top=sp.offsetTop}rows[rows.length-1].push(sp.textContent)}
  el.innerHTML=rows.map(r=>`<span class="mask"><span class="line">${esc(r.join('').trim())}</span></span>`).join('');
  return [...el.querySelectorAll('.line')];
}

function crumple(col,op,seed){   // crumpled paper: fractal noise lit from one side, on its own layer
  return `<svg style="position:absolute;left:0;top:0;will-change:transform;opacity:${op}" width="2040" height="1148"><filter id="crf${seed}" x="0" y="0" width="100%" height="100%"><feTurbulence type="turbulence" baseFrequency="0.0045" numOctaves="6" seed="${seed}"/><feDiffuseLighting lighting-color="${col}" surfaceScale="10"><feDistantLight azimuth="235" elevation="48"/></feDiffuseLighting></filter><rect width="2040" height="1148" filter="url(#crf${seed})"/></svg>`}

function build(){
  if(S.ground){ground.style.backgroundImage=`url(${S.ground})`}
  else if(S.paper&&S.paper_img){ground.style.background=`url(${S.paper_img}) center / cover no-repeat`}
  else if(S.paper){ground.style.background='radial-gradient(ellipse at 45% 38%,#F1EBDD 0%,#E7DFCE 55%,#D8CDB7 100%)'}
  else {ground.style.background='radial-gradient(ellipse at 38% 30%,#221E19 0%,#15130F 45%,#0A0907 100%)'}
  document.getElementById('vig').style.background=S.paper?'radial-gradient(ellipse at 50% 45%,rgba(0,0,0,0) 55%,rgba(60,40,20,.20) 100%)':'radial-gradient(ellipse at 50% 45%,rgba(0,0,0,0) 50%,rgba(0,0,0,.42) 100%)';
  const t=S.type;
  if(t==='pivot'){
    shade.style.background='linear-gradient(90deg,rgba(8,7,6,.66) 0%,rgba(8,7,6,.30) 55%,rgba(8,7,6,.08) 100%)';
    scene.innerHTML=`<div class="abs" style="left:132px;top:360px;width:1180px">
      <div id="rule" style="height:3px;background:var(--accent);width:0;margin-bottom:44px"></div>
      <div id="txt" class="serif ink" style="font-size:104px;line-height:1.06;font-weight:470;letter-spacing:-.014em">${esc(S.line)}</div></div>`;
    parts.lines=lines(document.getElementById('txt')); parts.rule=document.getElementById('rule');
  }
  if(t==='question'){
    shade.style.background='linear-gradient(90deg,rgba(8,7,6,.5) 0%,rgba(8,7,6,.22) 70%,rgba(8,7,6,.12) 100%)';
    if(S.vhs){
      // the tape look carries no coloured box (a box read as a template): the question in the display face,
      // white, under a short accent rule — the same voice as the centred labels
      scene.innerHTML=`<div class="abs" style="left:132px;top:0;height:1080px;display:flex;align-items:center">
        <div style="max-width:1400px"><div id="rule" style="height:4px;background:var(--accent);width:0;margin-bottom:34px"></div>
        <div id="box" class="display" style="color:#FFFFFF;font-size:86px;line-height:1.04;letter-spacing:-.01em;text-shadow:0 2px 18px rgba(0,0,0,.55)">${esc(S.line)}</div></div></div>`;
      parts.rule=document.getElementById('rule');
    } else {
      scene.innerHTML=`<div class="abs" style="left:132px;top:0;height:1080px;display:flex;align-items:center">
        <div id="box" class="sans" style="background:var(--accent);color:#16120D;font-weight:700;font-size:76px;line-height:1.02;padding:20px 34px 26px;letter-spacing:-.005em;max-width:1300px">${esc(S.line)}</div></div>`;
    }
    parts.box=document.getElementById('box');
  }
  if(t==='card'){
    shade.style.background='rgba(8,7,6,.22)';
    let html=esc(S.text), i=0;
    (S.highlight||[]).forEach(h=>{const k=html.toLowerCase().indexOf(esc(h).toLowerCase());
      if(k>=0){html=html.slice(0,k)+`<span class="hl" data-i="${i++}">`+html.slice(k,k+esc(h).length)+'</span>'+html.slice(k+esc(h).length)}});
    scene.innerHTML=`<style>.hl{background-image:linear-gradient(transparent 14%,#FFE14D 14%,#FFE14D 90%,transparent 90%);background-repeat:no-repeat;background-size:0% 100%;padding:0 .08em;margin:0 -.08em}</style>
      <div class="abs" style="left:0;top:0;width:1920px;height:1080px;display:flex;align-items:center;justify-content:center">
      <div id="card" style="background:#FFFFFF;border-radius:28px;padding:46px 60px 52px;max-width:1240px;box-shadow:0 30px 80px rgba(0,0,0,.35)">
        ${S.kicker?`<div class="sans" style="font-size:30px;font-weight:700;letter-spacing:.16em;color:#7A7A7A;margin-bottom:18px">${esc(S.kicker)}</div>`:''}
        <div class="sans" style="font-size:60px;line-height:1.2;font-weight:600;color:#141414">&ldquo;${html}&rdquo;</div></div></div>`;
    parts.card=document.getElementById('card'); parts.hl=[...document.querySelectorAll('.hl')];
  }
  if(t==='step'){
    ground.style.background='#5E6064'; ground.style.backgroundImage='none';
    document.getElementById('vig').style.background='radial-gradient(ellipse at 50% 45%,rgba(0,0,0,0) 60%,rgba(0,0,0,.18) 100%)';
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px;display:flex;flex-direction:column;align-items:center;justify-content:center">
      <div id="kick" class="sans" style="font-size:34px;font-weight:700;letter-spacing:.2em;color:var(--accent);margin-bottom:14px">${S.n?'STEP '+esc(S.n):''}</div>
      <div id="ttl" class="sans" style="font-size:66px;font-weight:700;letter-spacing:.02em;color:#FFFFFF;margin-bottom:34px;text-align:center;max-width:1500px">${esc(S.title)}</div>
      <div id="pic" style="width:380px;height:380px;border-radius:22px;background:#3E4044 center/cover no-repeat;box-shadow:0 22px 50px rgba(0,0,0,.35)${S.ground?`;background-image:url(${S.ground})`:''}"></div>
      ${S.note?`<div id="note" class="sans" style="font-size:36px;color:rgba(255,255,255,.82);margin-top:30px">${esc(S.note)}</div>`:'<div id="note"></div>'}</div>`;
    parts.kick=document.getElementById('kick'); parts.ttl=document.getElementById('ttl'); parts.pic=document.getElementById('pic'); parts.note=document.getElementById('note');
  }
  if(t==='social'){
    shade.style.background='rgba(8,7,6,.52)';
    const ini=n=>esc(String(n||'').split(/\s+/).filter(Boolean).slice(0,2).map(w=>w[0]).join('').toUpperCase());
    const on=S.action==='unfollow';           // an unfollow starts as "Following" and ends as "Follow"
    const card=(name,x,i)=>`<div class="sc abs" data-i="${i}" style="left:${x}px;top:372px;width:700px;height:270px;background:#FFFFFF;border-radius:34px;box-shadow:0 34px 90px rgba(0,0,0,.42);display:flex;align-items:center;padding:0 44px;gap:32px;opacity:0">
        <div style="flex:none;width:150px;height:150px;border-radius:50%;padding:6px;background:conic-gradient(from 210deg,#FEDA75,#FA7E1E,#D62976,#962FBF,#4F5BD5,#FEDA75)">
          <div class="sans" style="width:100%;height:100%;border-radius:50%;border:5px solid #fff;background:linear-gradient(135deg,#2B2B2B,#5A5A5A);color:#fff;display:flex;align-items:center;justify-content:center;font-size:56px;font-weight:700">${ini(name)}</div></div>
        <div style="flex:1;min-width:0">
          <div class="sans" style="font-size:50px;font-weight:700;color:#121212;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(name)}</div>
          <div class="btn sans" data-i="${i}" style="margin-top:20px;display:inline-flex;align-items:center;justify-content:center;width:270px;height:74px;border-radius:18px;font-size:36px;font-weight:700;background:${on?'#EFEFEF':'#0095F6'};color:${on?'#121212':'#FFFFFF'}">${on?'Following':'Follow'}</div></div></div>`;
    scene.innerHTML=`${card(S.frm,200,0)}${card(S.to,1020,1)}
      <svg class="abs" style="left:0;top:0" width="1920" height="1080">
        <line id="tieL" x1="900" y1="507" x2="900" y2="507" stroke="#FFFFFF" stroke-width="4" stroke-dasharray="12 10" stroke-linecap="round"/>
        <line id="tieR" x1="1020" y1="507" x2="1020" y2="507" stroke="#FFFFFF" stroke-width="4" stroke-dasharray="12 10" stroke-linecap="round"/>
        <g id="heart" transform="translate(960 507)">
          <g id="hl"><path d="M0,26 C-8,18 -40,-2 -40,-22 C-40,-36 -30,-46 -18,-46 C-9,-46 -3,-41 0,-35 L0,26 Z" fill="#FF3040"/></g>
          <g id="hr"><path d="M0,26 C8,18 40,-2 40,-22 C40,-36 30,-46 18,-46 C9,-46 3,-41 0,-35 L0,26 Z" fill="#FF3040"/></g></g>
        <g id="cursor" opacity="0"><path d="M0,0 L0,46 L12,35 L21,56 L30,52 L21,32 L37,32 Z" fill="#FFFFFF" stroke="#121212" stroke-width="3" stroke-linejoin="round"/></g>
        <circle id="ripple" cx="0" cy="0" r="0" fill="none" stroke="#FFFFFF" stroke-width="4" opacity="0"/>
      </svg>
      <div id="snote" class="abs serif ink" style="left:0;width:1920px;top:704px;text-align:center;font-size:58px;font-style:italic;opacity:0">${esc([S.note,S.platform].filter(Boolean).join(' · '))}</div>`;
    parts.cards=[...document.querySelectorAll('.sc')]; parts.btns=[...document.querySelectorAll('.btn')];
    parts.tieL=document.getElementById('tieL'); parts.tieR=document.getElementById('tieR');
    parts.heart=document.getElementById('heart'); parts.hl=document.getElementById('hl'); parts.hr=document.getElementById('hr');
    parts.cursor=document.getElementById('cursor'); parts.ripple=document.getElementById('ripple'); parts.note=document.getElementById('snote');
    // where the clicks land: the button of each card, measured once the fonts are in
    parts.btnXY=parts.btns.map(b=>{const r=b.getBoundingClientRect();return [r.left+r.width*0.5,r.top+r.height*0.55]});
  }
  if(t==='wheel'){
    // GTA6 (the second reference 0:54): a weapon wheel — eight dark sectors round a centre, a weapon in each, the one
    // the narration means lit in lime; the centre names it and shows three stats
    shade.style.background='radial-gradient(ellipse at 50% 50%,rgba(0,0,0,.55) 0%,rgba(0,0,0,.35) 45%,rgba(0,0,0,.2) 100%)';
    const GL={pistol:'M -26 -10 L 22 -10 L 22 -1 L 2 -1 L -3 5 L -9 5 L -13 18 L -24 18 L -19 -1 L -26 -1 Z',
      smg:'M -34 -9 L 26 -9 L 26 -1 L 8 -1 L 4 16 L -4 16 L -2 -1 L -14 -1 L -18 10 L -26 10 L -24 -1 L -34 -1 Z',
      rifle:'M -44 -7 L 40 -7 L 40 -1 L 12 -1 L 9 14 L 1 14 L 3 -1 L -16 -1 L -22 9 L -44 9 Z',
      shotgun:'M -46 -8 L 42 -8 L 42 2 L -10 2 L -16 12 L -46 12 Z',
      sniper:'M -48 -4 L 46 -4 L 46 1 L 10 1 L 6 12 L -2 12 L 0 1 L -18 1 L -26 10 L -48 10 Z M -10 -14 L 14 -14 L 14 -8 L -10 -8 Z',
      melee:'M -40 14 L 30 -12 Q 38 -15 40 -9 Q 41 -3 34 -1 L -36 22 Z',
      throwable:'M 0 -6 A 14 14 0 1 1 -0.1 -6 Z M -4 -16 L 6 -16 L 6 -8 L -4 -8 Z',
      heavy:'M -46 -10 L 38 -10 L 46 -4 L 46 4 L 38 10 L -46 10 Z M -10 10 L -2 10 L -4 22 L -12 22 Z'};
    const slots=(S.slots||[]).slice(0,8); while(slots.length<8) slots.push({kind:'pistol',name:''});
    const R=330, r0=118, cx=960, cy=540;
    let secs='';
    slots.forEach((s,i)=>{const a0=(-90-22.5+i*45)*Math.PI/180, a1=(-90+22.5+i*45)*Math.PI/180, am=(-90+i*45)*Math.PI/180;
      const p=(r,a)=>`${(cx+r*Math.cos(a)).toFixed(1)} ${(cy+r*Math.sin(a)).toFixed(1)}`;
      secs+=`<g class="ws" data-i="${i}"><path d="M ${p(r0+6,a0)} L ${p(R,a0)} A ${R} ${R} 0 0 1 ${p(R,a1)} L ${p(r0+6,a1)} A ${r0+6} ${r0+6} 0 0 0 ${p(r0+6,a0)} Z" fill="rgba(14,16,18,.78)" stroke="rgba(255,255,255,.16)" stroke-width="2"/>
        <g transform="translate(${(cx+(R+r0)/2*Math.cos(am)).toFixed(1)} ${(cy+(R+r0)/2*Math.sin(am)).toFixed(1)}) scale(1.35)"><path d="${GL[s.kind]||GL.pistol}" fill="#E9ECEF"/></g></g>`});
    const st=S.stats||{};
    const bar=(lab,v,i)=>`<div style="display:flex;align-items:center;gap:10px;margin-top:6px"><div class="sans" style="width:84px;font-size:15px;font-weight:700;letter-spacing:.1em;color:rgba(255,255,255,.7);text-transform:uppercase">${lab}</div>
        <div style="width:96px;height:7px;background:rgba(255,255,255,.18)"><div class="wbf" data-v="${clamp((v||0)/100)}" style="height:100%;width:0;background:#C6F432"></div></div></div>`;
    scene.innerHTML=`<svg id="wsvg" class="abs" style="left:0;top:0;transform-origin:960px 540px" width="1920" height="1080">
        <g id="wsel"></g>${secs}<circle cx="${cx}" cy="${cy}" r="${r0}" fill="rgba(10,12,14,.9)" stroke="rgba(255,255,255,.2)" stroke-width="2"/></svg>
      <div id="wctr" class="abs" style="left:${cx-110}px;top:${cy-92}px;width:220px;text-align:center;opacity:0">
        <div class="body" style="font-size:22px;font-weight:700;color:#FFFFFF;text-transform:uppercase;letter-spacing:.04em;line-height:1.1">${esc(S.title||'')}</div>
        <div class="sans" style="font-size:16px;font-weight:700;color:#C6F432;letter-spacing:.14em;text-transform:uppercase;margin:4px 0 6px">${esc(S.sub||'')}</div>
        <div style="display:inline-block;text-align:left">${bar('Damage',st.damage,0)}${bar('Fire rate',st.rate,1)}${bar('Range',st.range,2)}</div></div>`;
    parts.ws=[...document.querySelectorAll('.ws')]; parts.wsvg=document.getElementById('wsvg'); parts.wctr=document.getElementById('wctr');
    parts.wbf=[...document.querySelectorAll('.wbf')]; parts.sel=document.getElementById('wsel'); parts.R=R; parts.r0=r0;
  }
  if(t==='inventory'){
    // GTA6 (the second reference 2:31): an inventory — a header, a grid of item slots with counts, the one the narration
    // means bracketed in lime, its name and one line about it under the grid
    shade.style.background='rgba(0,0,0,.5)';
    const items=(S.items||[]).slice(0,15), C=5, cw=150, gp=14, rows=Math.ceil(Math.max(items.length,10)/C);
    const gw=C*cw+(C-1)*gp, x0=960-gw/2, y0=250;
    let cells='';
    for(let i=0;i<rows*C;i++){const it=items[i], x=x0+(i%C)*(cw+gp), y=y0+Math.floor(i/C)*(cw+gp);
      cells+=`<div class="iv abs" data-i="${i}" style="left:${x}px;top:${y}px;width:${cw}px;height:${cw}px;background:rgba(18,20,22,.86);border:2px solid rgba(255,255,255,.14);opacity:0">
        ${it?`<div class="body" style="position:absolute;left:10px;right:10px;top:50%;transform:translateY(-50%);text-align:center;font-size:19px;font-weight:700;color:#EDEFF2;line-height:1.15;text-transform:uppercase">${esc(it.name)}</div>
        ${it.count>1?`<div class="body" style="position:absolute;right:8px;bottom:6px;font-size:18px;font-weight:700;color:#C6F432">x${it.count}</div>`:''}`:''}</div>`}
    const fi=Math.max(0,Math.min(items.length-1,S.focus|0)), fx=x0+(fi%C)*(cw+gp), fy=y0+Math.floor(fi/C)*(cw+gp), k=26;
    scene.innerHTML=`<div id="ivh" class="display abs" style="left:${x0}px;top:${y0-92}px;font-size:56px;color:#FFFFFF;text-transform:uppercase;opacity:0">${esc(S.title||'Inventory')}</div>
      ${cells}
      <svg id="ivb" class="abs" style="left:${fx-10}px;top:${fy-10}px;overflow:visible;opacity:0" width="${cw+20}" height="${cw+20}"><g fill="none" stroke="#C6F432" stroke-width="6">
        <path d="M 0 ${k} L 0 0 L ${k} 0"/><path d="M ${cw+20-k} 0 L ${cw+20} 0 L ${cw+20} ${k}"/><path d="M 0 ${cw+20-k} L 0 ${cw+20} L ${k} ${cw+20}"/><path d="M ${cw+20-k} ${cw+20} L ${cw+20} ${cw+20} L ${cw+20} ${cw+20-k}"/></g></svg>
      <div id="ivd" class="abs" style="left:${x0}px;top:${y0+rows*(cw+gp)+10}px;width:${gw}px;opacity:0">
        <div class="body" style="font-size:30px;font-weight:700;color:#C6F432;text-transform:uppercase">${esc((items[fi]||{}).name||'')}</div>
        <div class="body" style="font-size:24px;font-weight:600;color:rgba(255,255,255,.82);margin-top:4px">${esc(S.desc||'')}</div></div>`;
    parts.iv=[...document.querySelectorAll('.iv')]; parts.ivh=document.getElementById('ivh'); parts.ivb=document.getElementById('ivb'); parts.ivd=document.getElementById('ivd');
  }
  if(t==='minimap'){
    // GTA6 (the second reference 2:04): the game's minimap — water, land and roads in a framed panel, the route drawn in
    // purple to a waypoint, the player arrow on it, the health and armour bars under it, lime corner brackets, a game tag
    shade.style.background='rgba(0,0,0,.62)';
    let h=7; for(const c of String(S.label||'x')) h=(h*31+c.charCodeAt(0))%9973;
    const rr=i=>{const v=Math.sin((i+1)*12.9898+h*78.233)*43758.5453; return v-Math.floor(v)};
    const PW=900, PH=540, px=(1920-PW)/2, py=200;
    let land=''; for(let i=0;i<5;i++){const cx=80+rr(i)*740, cy=60+rr(i+9)*400, s=120+rr(i+20)*170, pts=[];
      for(let k=0;k<9;k++){const a=k/9*Math.PI*2, rad=s*(.6+.5*rr(i*13+k));pts.push(`${(cx+rad*Math.cos(a)).toFixed(0)},${(cy+rad*.7*Math.sin(a)).toFixed(0)}`)}
      land+=`<polygon points="${pts.join(' ')}" fill="#E7DEC0" stroke="#D2C79F" stroke-width="3"/>`}
    let roads=''; for(let i=0;i<7;i++){const y=40+i*70+rr(i+40)*20; roads+=`<path d="M 0 ${y} C 300 ${y-40+rr(i)*80} 600 ${y-40+rr(i+3)*80} 900 ${y}" fill="none" stroke="rgba(255,255,255,.75)" stroke-width="${i%3?3:6}"/>`}
    for(let i=0;i<6;i++){const x=60+i*150+rr(i+60)*30; roads+=`<path d="M ${x} 0 C ${x+40} 200 ${x-40} 340 ${x+20} 540" fill="none" stroke="rgba(255,255,255,.6)" stroke-width="3"/>`}
    const route=`M 450 300 C 520 280 560 220 640 210 S 760 150 800 110`;
    scene.innerHTML=`<div id="mmw" class="abs" style="left:${px}px;top:${py}px;width:${PW}px;height:${PH}px;border-radius:14px;overflow:hidden;box-shadow:0 30px 70px rgba(0,0,0,.6);opacity:0">
        <svg width="${PW}" height="${PH}"><rect width="${PW}" height="${PH}" fill="#8FC1D4"/>${land}${roads}
          <path id="mmr" d="${route}" fill="none" stroke="#B45CF5" stroke-width="9" stroke-linecap="round"/>
          <g id="mmp" transform="translate(800 110)"><circle r="16" fill="#F5D445" stroke="#fff" stroke-width="4"/></g>
          <g id="mma" transform="translate(450 300)"><path d="M 0 -20 L 14 16 L 0 8 L -14 16 Z" fill="#FFFFFF" stroke="#222" stroke-width="2"/></g></svg>
        <div style="position:absolute;left:0;right:0;bottom:0;height:16px;display:flex;gap:6px;padding:0 0 0 0;background:#1B1D1F">
          <div style="flex:2;background:#55B04A"></div><div style="flex:2;background:#4B8FD6"></div><div style="flex:1;background:#E8C14B"></div></div></div>
      <svg id="mmb" class="abs" style="left:${px-22}px;top:${py-22}px;overflow:visible;opacity:0" width="${PW+44}" height="${PH+44}"><g fill="none" stroke="#C6F432" stroke-width="6">
        <path d="M 0 40 L 0 0 L 40 0"/><path d="M ${PW+4} 0 L ${PW+44} 0 L ${PW+44} 40"/><path d="M 0 ${PH+4} L 0 ${PH+44} L 40 ${PH+44}"/><path d="M ${PW+4} ${PH+44} L ${PW+44} ${PH+44} L ${PW+44} ${PH+4}"/></g></svg>
      ${S.tag?`<div id="mmt" class="body abs" style="left:${px+18}px;top:${py+18}px;background:#FFFFFF;color:#111;font-size:22px;font-weight:700;padding:4px 12px;opacity:0">${esc(S.tag)}</div>`:'<div id="mmt"></div>'}
      <div id="mml" class="display abs" style="left:${px}px;top:${py+PH+40}px;width:${PW}px;text-align:center;font-size:54px;color:#FFFFFF;text-transform:uppercase;opacity:0">${esc(S.label||'')}</div>`;
    parts.mmw=document.getElementById('mmw'); parts.mmb=document.getElementById('mmb'); parts.mmt=document.getElementById('mmt'); parts.mml=document.getElementById('mml');
    parts.mmr=document.getElementById('mmr'); parts.mma=document.getElementById('mma'); parts.mmL=parts.mmr.getTotalLength();
    parts.mmr.style.strokeDasharray=parts.mmL; parts.mmr.style.strokeDashoffset=parts.mmL;
  }
  if(t==='stats'){
    // GTA6 (the second reference 2:28 / 3:33): the game's status bars rebuilt — an icon and a coloured bar for each stat,
    // filling to its level; one bracketed in lime; a single stat ("MUSCLE") sits small bottom left over the footage
    const one=(S.bars||[]).length===1;
    shade.style.background=one?'linear-gradient(0deg,rgba(0,0,0,.45) 0%,rgba(0,0,0,0) 35%)':'linear-gradient(90deg,rgba(6,8,7,.6) 0%,rgba(6,8,7,.2) 60%,rgba(6,8,7,0) 100%)';
    const IC={heart:'<path d="M 0 9 C -14 -1 -11 -11 -5 -11 C -2 -11 0 -8 0 -6 C 0 -8 2 -11 5 -11 C 11 -11 14 -1 0 9 Z"/>',
      bolt:'<path d="M 3 -12 L -8 2 L -1 2 L -3 12 L 8 -2 L 1 -2 Z"/>',
      eye:'<path d="M -12 0 Q 0 -10 12 0 Q 0 10 -12 0 Z" fill="none" stroke="currentColor" stroke-width="2.6"/><circle r="3.6"/>',
      muscle:'<path d="M -11 6 Q -12 -6 -4 -9 Q 2 -11 3 -5 Q 9 -7 11 0 Q 12 8 2 9 Z"/>',
      star:'<path d="M 0 -11 L 3.2 -3.5 L 11 -3.4 L 5 1.8 L 7 10 L 0 5.6 L -7 10 L -5 1.8 L -11 -3.4 L -3.2 -3.5 Z"/>',
      food:'<path d="M -6 -11 L -6 11 M -9 -11 L -9 -3 Q -6 0 -3 -3 L -3 -11 M 6 11 L 6 -11 Q 11 -6 6 0" fill="none" stroke="currentColor" stroke-width="2.4"/>',
      money:'<rect x="-12" y="-7" width="24" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="2.4"/><circle r="3.5"/>'};
    const COL=['#F07AA8','#52D6C2','#8E6BFF','#FFB84D'];
    const bars=(S.bars||[]).slice(0,4);
    const x0=one?84:150, y0=one?930:260, gap=one?0:96, len=one?330:620, th=one?14:24;
    let h='';
    bars.forEach((b,i)=>{const y=y0+i*gap, col=one?'#C6F432':(b.color||COL[i%COL.length]);
      h+=`<div class="sb abs" data-i="${i}" style="left:${x0}px;top:${y}px;height:44px;display:flex;align-items:center;gap:18px;opacity:0">
        <svg width="44" height="44" viewBox="-22 -22 44 44" style="color:${col};fill:${col}">${IC[b.icon]||IC.star}</svg>
        <div style="position:relative;width:${len}px;height:${th}px;background:rgba(255,255,255,.12)"><div class="sbf" style="position:absolute;left:0;top:0;bottom:0;width:0;background:${col}"></div></div>
        ${one?`<div class="sans" style="font-size:24px;font-weight:700;letter-spacing:.14em;color:#FFFFFF;text-transform:uppercase;margin-left:6px">${esc(b.label||'')}</div>`:''}</div>`;
      if(!one) h+=`<div class="sbl sans abs" data-i="${i}" style="left:${x0+64}px;top:${y+38}px;font-size:22px;font-weight:700;letter-spacing:.16em;color:rgba(255,255,255,.75);text-transform:uppercase;opacity:0">${esc(b.label||'')}</div>`});
    const fi=Math.max(0,Math.min(bars.length-1,S.focus|0)), fy=y0+fi*gap;
    if(!one) h+=`<svg id="sbk" class="abs" style="left:0;top:0;overflow:visible;opacity:0" width="1920" height="1080"><g fill="none" stroke="#C6F432" stroke-width="5">
        <path d="M ${x0-14} ${fy-12} L ${x0-24} ${fy-12} L ${x0-24} ${fy+56} L ${x0-14} ${fy+56}"/><path d="M ${x0+64+len+14} ${fy-12} L ${x0+64+len+24} ${fy-12} L ${x0+64+len+24} ${fy+56} L ${x0+64+len+14} ${fy+56}"/></g>
        <rect x="${x0+64+len+34}" y="${fy-12}" width="16" height="6" fill="#C6F432"/></svg>`;
    if(!one&&S.label) h+=`<div id="sbt" class="display abs" style="left:${x0}px;top:${y0+bars.length*gap+40}px;font-size:64px;line-height:1.05;text-transform:uppercase;color:#FFFFFF;text-shadow:0 6px 24px rgba(0,0,0,.6);opacity:0">${esc(S.label)}</div>`;
    scene.innerHTML=h;
    parts.sb=[...document.querySelectorAll('.sb')]; parts.sbf=[...document.querySelectorAll('.sbf')]; parts.sbl=[...document.querySelectorAll('.sbl')];
    parts.sbk=document.getElementById('sbk'); parts.sbt=document.getElementById('sbt'); parts.len=len; parts.bars=bars;
  }
  if(t==='chat'){
    // GTA6 (the second reference 0:40): an in-game livestream — a LIVE badge and a viewer count, the chat on the right
    // over the footage, messages arriving one after another and the older ones pushed up
    shade.style.background='linear-gradient(270deg,rgba(0,0,0,.62) 0%,rgba(0,0,0,.25) 30%,rgba(0,0,0,0) 45%)';
    const COL=['#FF6B9A','#5FD3FF','#C6F432','#FFB84D','#B98BFF','#7CF2C0'];
    const msgs=(S.messages||[]).slice(0,10);
    let h=`<div id="clive" class="body abs" style="left:1380px;top:212px;display:flex;align-items:center;gap:12px;opacity:0">
        <div style="background:#E8213B;color:#fff;font-size:22px;font-weight:700;padding:4px 12px;border-radius:6px;letter-spacing:.06em">LIVE</div>
        <div style="color:#fff;font-size:22px;font-weight:700;text-shadow:0 2px 8px rgba(0,0,0,.7)">${esc(S.viewers||'')}</div>
        <div style="color:rgba(255,255,255,.85);font-size:22px;font-weight:600;text-shadow:0 2px 8px rgba(0,0,0,.7)">${esc(S.channel||'')}</div></div>
      <div id="cbox" class="abs" style="left:1380px;top:272px;width:470px;height:740px;overflow:hidden">`;
    msgs.forEach((m,i)=>{h+=`<div class="cm body" data-i="${i}" style="position:absolute;left:0;width:470px;font-size:24px;line-height:1.25;color:#F4F6FA;text-shadow:0 2px 6px rgba(0,0,0,.85);opacity:0">
        <span style="font-weight:700;color:${COL[i%COL.length]}">@${esc(m.user||'viewer')}</span> <span style="font-weight:600">${esc(m.text||'')}</span></div>`});
    h+='</div>';
    scene.innerHTML=h;
    parts.cm=[...document.querySelectorAll('.cm')]; parts.clive=document.getElementById('clive');
    let y=0; parts.cy=parts.cm.map(c=>{const v=y; y+=c.offsetHeight+16; return v}); parts.ch=y;
  }
  if(t==='zoommark'){
    // GTA6 (the boss 11-19: "it should have zooming effect inside the box"): the screenshot full frame, the lime box or
    // circle pops onto the detail the narration names, then the camera zooms into it, the box zooming with the picture
    ground.style.background='#000'; ground.style.backgroundImage='none'; shade.style.background='none';
    document.getElementById('grain').style.opacity='0'; document.getElementById('vig').style.background='none';
    const circ=S.shape==='circle';
    scene.innerHTML=`<div id="zc" class="abs" style="left:0;top:0;width:1920px;height:1080px;transform-origin:0 0">
      <img src="${S.image}" style="position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover">
      ${circ?`<div id="zr" style="position:absolute;left:${S.rx}px;top:${S.ry}px;width:${S.rw}px;height:${S.rh}px;border:7px solid #C6F432;border-radius:50%;box-shadow:0 0 0 2px rgba(0,0,0,.35),inset 0 0 0 2px rgba(0,0,0,.25);transform-origin:50% 50%;opacity:0"></div>`
        :(()=>{const w=S.rw, h=S.rh, k=Math.max(22,Math.min(70,Math.min(w,h)*.28)), L=(d)=>`<path d="${d}" fill="none" stroke="#C6F432" stroke-width="7" stroke-linecap="square"/>`;
          // the second reference (GameSpot, 2:53): lime corner brackets, not a full box
          return `<svg id="zr" style="position:absolute;left:${S.rx}px;top:${S.ry}px;overflow:visible;transform-origin:50% 50%;opacity:0;filter:drop-shadow(0 0 2px rgba(0,0,0,.6))" width="${w}" height="${h}">
            ${L(`M 0 ${k} L 0 0 L ${k} 0`)}${L(`M ${w-k} 0 L ${w} 0 L ${w} ${k}`)}${L(`M 0 ${h-k} L 0 ${h} L ${k} ${h}`)}${L(`M ${w-k} ${h} L ${w} ${h} L ${w} ${h-k}`)}</svg>`})()}</div>`;
    parts.zc=document.getElementById('zc'); parts.zr=document.getElementById('zr');
  }
  if(t==='phone'){
    // GTA6 (the boss's screenshot of the reference): a phone tilted in 3D on the right over the footage, blurred; an
    // in-game app — its icon, name and subtitle; a screenshot being scanned (blue corner brackets, a sweep, then a
    // "SCAN COMPLETE" badge); rows of features, each with an icon and a level ($$$ in lime or blue dots)
    shade.style.background='linear-gradient(90deg,rgba(0,0,0,.15) 0%,rgba(0,0,0,.35) 100%)';
    const IC={car:'<path d="M -11 3 L -8 -5 Q -7 -7 -5 -7 L 5 -7 Q 7 -7 8 -5 L 11 3 L 11 8 L -11 8 Z" fill="none" stroke="currentColor" stroke-width="2.4"/><circle cx="-6" cy="8" r="2.5"/><circle cx="6" cy="8" r="2.5"/>',
      money:'<rect x="-12" y="-7" width="24" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="2.4"/><circle r="3.5" fill="none" stroke="currentColor" stroke-width="2.2"/>',
      shield:'<path d="M 0 -11 L 10 -7 L 10 0 Q 10 8 0 12 Q -10 8 -10 0 L -10 -7 Z" fill="none" stroke="currentColor" stroke-width="2.4"/><path d="M -4 0 L -1 3 L 5 -4" fill="none" stroke="currentColor" stroke-width="2.4"/>',
      pin:'<path d="M 0 12 Q -10 1 -10 -3 A 10 10 0 1 1 10 -3 Q 10 1 0 12 Z" fill="none" stroke="currentColor" stroke-width="2.4"/><circle cy="-3" r="3.5"/>',
      star:'<path d="M 0 -11 L 3.2 -3.5 L 11 -3.4 L 5 1.8 L 7 10 L 0 5.6 L -7 10 L -5 1.8 L -11 -3.4 L -3.2 -3.5 Z" fill="none" stroke="currentColor" stroke-width="2.2"/>',
      eye:'<path d="M -12 0 Q 0 -10 12 0 Q 0 10 -12 0 Z" fill="none" stroke="currentColor" stroke-width="2.4"/><circle r="3.5"/>',
      user:'<circle cy="-5" r="5" fill="none" stroke="currentColor" stroke-width="2.4"/><path d="M -10 11 Q 0 -1 10 11" fill="none" stroke="currentColor" stroke-width="2.4"/>',
      signal:'<rect x="-10" y="2" width="4" height="8"/><rect x="-3" y="-3" width="4" height="13"/><rect x="4" y="-8" width="4" height="18"/>',
      chat:'<path d="M -11 -8 L 11 -8 L 11 5 L -2 5 L -8 10 L -8 5 L -11 5 Z" fill="none" stroke="currentColor" stroke-width="2.4"/>'};
    const ico=n=>`<svg width="38" height="38" viewBox="-19 -19 38 38" style="color:#3DA9FF;fill:#3DA9FF">${IC[n]||IC.star}</svg>`;
    const lv=(r)=>{const n=Math.max(0,Math.min(3,r.level|0)); if(r.kind==='money'){let s='';for(let i=0;i<3;i++)s+=`<span class="lvi" style="color:${i<n?'#B8F02E':'rgba(255,255,255,.22)'}">$</span>`;return `<div class="bold" style="font-size:34px;font-weight:900;letter-spacing:-.02em">${s}</div>`}
      let s='';for(let i=0;i<3;i++)s+=`<span class="lvi" style="display:inline-block;width:18px;height:18px;border-radius:4px;margin-left:7px;background:${i<n?'#3DA9FF':'rgba(255,255,255,.14)'}"></span>`;return `<div>${s}</div>`};
    const rows=(S.rows||[]).slice(0,4).map((r,i)=>`<div class="prow" style="display:flex;align-items:center;gap:16px;height:82px;margin:0 0 14px;padding:0 20px;border-radius:16px;background:rgba(255,255,255,.055);border:1.5px solid rgba(255,255,255,.08)">
        ${ico(r.icon)}<div style="flex:1;min-width:0"><div class="body" style="font-size:24px;font-weight:700;color:#F2F5FA;letter-spacing:.02em;text-transform:uppercase;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(r.title)}</div>
        <div class="body" style="font-size:15px;font-weight:600;color:rgba(220,230,245,.55);letter-spacing:.08em;text-transform:uppercase">${esc(r.sub||'')}</div></div>${lv(r)}</div>`).join('');
    const br=(x,y,sx,sy)=>`<path d="M ${x} ${y+sy*26} L ${x} ${y} L ${x+sx*26} ${y}" fill="none" stroke="#3DA9FF" stroke-width="4"/>`;
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px;perspective:1600px">
      <div id="ph" class="abs" style="left:1170px;top:70px;width:470px;height:950px;border-radius:72px;background:linear-gradient(135deg,#2A3A55 0%,#0E1626 40%,#1B2B45 100%);padding:14px;box-shadow:0 40px 80px rgba(0,0,0,.55),inset 0 0 0 3px rgba(150,180,220,.35);transform-origin:50% 50%">
        <div style="position:relative;width:100%;height:100%;border-radius:60px;overflow:hidden;background:linear-gradient(180deg,#0F1D33 0%,#0A1424 55%,#09111D 100%)">
          <div style="position:absolute;left:50%;top:16px;width:128px;height:36px;margin-left:-64px;border-radius:20px;background:#04070C"></div>
          <svg style="position:absolute;left:34px;top:24px" width="30" height="18"><rect x="0" y="12" width="5" height="6" fill="#E8EEF7"/><rect x="8" y="8" width="5" height="10" fill="#E8EEF7"/><rect x="16" y="4" width="5" height="14" fill="#E8EEF7"/><rect x="24" y="0" width="5" height="18" fill="#E8EEF7"/></svg>
          <div style="position:absolute;right:34px;top:26px;width:34px;height:16px;border-radius:4px;border:2px solid #E8EEF7"><div style="width:70%;height:100%;background:#E8EEF7"></div></div>
          <div id="phui" style="position:absolute;left:24px;right:24px;top:84px">
            <div id="phhd" style="display:flex;align-items:center;gap:14px;margin-bottom:22px">
              <div style="width:62px;height:62px;border-radius:16px;background:linear-gradient(135deg,#3DA9FF,#1B6FE0);display:flex;align-items:center;justify-content:center"><svg width="40" height="40" viewBox="-20 -20 40 40" style="color:#fff;fill:#fff">${IC[S.app_icon]||IC.car}</svg></div>
              <div><div class="display" style="font-size:42px;line-height:1;color:#FFFFFF">${esc(S.app||'')}</div>
              <div class="body" style="font-size:17px;font-weight:700;letter-spacing:.14em;color:rgba(220,230,245,.7);text-transform:uppercase;margin-top:6px">${esc(S.app_sub||'')}</div></div></div>
            <div id="phpic" style="position:relative;height:250px;border-radius:20px;overflow:hidden;margin-bottom:24px;background:#132033 ${S.picture&&S.layout!=='map'?`url(${S.picture})`:''} center/cover no-repeat">
              ${S.layout==='map'?`<svg style="position:absolute;left:0;top:0" width="394" height="250"><rect width="394" height="250" fill="#0E1B2E"/>
                <g stroke="rgba(120,150,190,.28)" stroke-width="7">${[40,95,150,205].map(y=>`<line x1="0" y1="${y}" x2="394" y2="${y}"/>`).join('')}${[50,130,210,290,350].map(x=>`<line x1="${x}" y1="0" x2="${x}" y2="250"/>`).join('')}</g>
                <path id="mroute" d="M 50 205 L 130 205 L 130 95 L 290 95 L 290 40 L 350 40" fill="none" stroke="#FF9A3D" stroke-width="7" stroke-linejoin="round"/>
                <circle cx="50" cy="205" r="9" fill="#3DA9FF"/><g id="mpin"><circle cx="350" cy="40" r="11" fill="#FF9A3D"/><circle cx="350" cy="40" r="4" fill="#fff"/></g></svg>`:''}
              <svg style="position:absolute;left:0;top:0" width="394" height="250">${br(14,14,1,1)}${br(380,14,-1,1)}${br(14,236,1,-1)}${br(380,236,-1,-1)}
                <rect id="scan" x="0" y="0" width="394" height="5" fill="#3DA9FF" opacity=".85"/></svg>
              <div id="badge" class="body" style="position:absolute;left:50%;bottom:12px;transform:translateX(-50%);background:#2F7BF0;color:#fff;font-size:17px;font-weight:700;letter-spacing:.1em;padding:6px 16px;border-radius:9px;white-space:nowrap;text-transform:uppercase">${esc(S.badge||'Scan complete')}</div></div>
            ${rows}</div>
          <div style="position:absolute;left:50%;bottom:16px;width:150px;height:6px;margin-left:-75px;border-radius:3px;background:rgba(255,255,255,.75)"></div>
        </div></div></div>`;
    parts.ph=document.getElementById('ph'); parts.hd=document.getElementById('phhd'); parts.pic=document.getElementById('phpic');
    parts.scan=document.getElementById('scan'); parts.badge=document.getElementById('badge');
    parts.rows=[...document.querySelectorAll('.prow')]; parts.lvi=parts.rows.map(r=>[...r.querySelectorAll('.lvi')]);
  }
  if(t==='chapter'&&S.layout==='wall'){
    // GTA6 (2026-11-19, the GTAbites reference 0:30-0:43): every screenshot of the video in a dark grid, this part's
    // lit up in colour, lime lines between them, "PART 01" and the part's name big and embossed over the wall; at the
    // end the camera flies into the first lit screenshot
    ground.style.background='radial-gradient(ellipse at 50% 40%,#18211B 0%,#0D120F 60%,#070908 100%)'; ground.style.backgroundImage='none';
    shade.style.background='none'; document.getElementById('grain').style.opacity='.05';
    document.getElementById('vig').style.background='radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 50%,rgba(0,0,0,.55) 100%)';
    const th=S.thumbs||[], hi=new Set(S.hi||[]), C=8, R=5, cw=196, ch=110, gp=18, x0=(1920-(C*cw+(C-1)*gp))/2, y0=118;
    let cells='';
    for(let i=0;i<C*R;i++){const c=i%C, r=Math.floor(i/C), x=x0+c*(cw+gp), y=y0+r*(ch+gp), src=th.length?th[i%th.length]:'';
      cells+=`<div class="wc abs" data-i="${i}" style="left:${x}px;top:${y}px;width:${cw}px;height:${ch}px;background:#1A1F1C ${src?`url(${src})`:''} center/cover no-repeat;border:2px solid rgba(255,255,255,.10);transform-origin:50% 50%"></div>`}
    scene.innerHTML=`<div id="wall" class="abs" style="left:0;top:0;width:1920px;height:1080px;transform-origin:50% 50%">${cells}
      <svg id="wl" class="abs" style="left:0;top:0;overflow:visible" width="1920" height="1080"></svg></div>
      <div id="wk" class="sans abs" style="left:0;width:1920px;top:770px;text-align:center;font-size:30px;font-weight:700;letter-spacing:.42em;color:rgba(230,236,230,.55)">${esc(S.kicker)}</div>
      <div id="wt" class="display abs" style="left:0;width:1920px;top:808px;text-align:center;font-size:120px;line-height:1;letter-spacing:.02em;text-transform:uppercase;color:#D9DDD8;text-shadow:0 2px 0 #FFFFFF,0 -2px 0 #3A3F3B,0 10px 30px rgba(0,0,0,.8)">${esc(S.title)}</div>`;
    const wt=document.getElementById('wt'); for(let fs=120;fs>60&&wt.scrollWidth>1700;){fs-=6;wt.style.fontSize=fs+'px'}
    parts.cells=[...document.querySelectorAll('.wc')]; parts.wall=document.getElementById('wall');
    parts.wk=document.getElementById('wk'); parts.wt=wt;
    // the lit cells: the ones the part asked for, spread over the wall
    const lit=[...hi].map(i=>i%(C*R)).slice(0,5); parts.lit=lit;
    const ctr=i=>[x0+(i%C)*(cw+gp)+cw/2, y0+Math.floor(i/C)*(ch+gp)+ch/2];
    let d=''; for(let k=1;k<lit.length;k++){const [ax,ay]=ctr(lit[k-1]), [bx,by]=ctr(lit[k]); d+=`<path class="wln" d="M ${ax} ${ay} Q ${(ax+bx)/2} ${Math.min(ay,by)-120} ${bx} ${by}" fill="none" stroke="#C6F432" stroke-width="3" stroke-linecap="round" opacity=".9"/>`}
    document.getElementById('wl').innerHTML=d; parts.lines=[...document.querySelectorAll('.wln')];
    parts.lines.forEach(l=>{const L=l.getTotalLength(); l.style.strokeDasharray=L; l.style.strokeDashoffset=L; l.dataset.L=L});
    parts.focus=lit.length?ctr(lit[0]):[960,540];
  }
  if(t==='wanted'){
    // GTA6 (the reference 0:51): the game's wanted HUD rebuilt — a row of stars (the count lit), the five crime icons
    // in red circles, one bracketed in lime, and the line it is about
    shade.style.background='linear-gradient(90deg,rgba(6,8,7,.82) 0%,rgba(6,8,7,.55) 55%,rgba(6,8,7,.35) 100%)';
    const star='M 0 -46 L 13.5 -14.6 L 47.6 -14.2 L 21.9 7.6 L 29.4 41.3 L 0 23.4 L -29.4 41.3 L -21.9 7.6 L -47.6 -14.2 L -13.5 -14.6 Z';
    const ic=[ // camera, witnesses, outfit, person, gun (simple glyphs, white)
      '<rect x="-20" y="-11" width="30" height="22" rx="4"/><path d="M 10 -6 L 22 -12 L 22 12 L 10 6 Z"/>',
      '<circle cx="-9" cy="-10" r="7"/><circle cx="10" cy="-10" r="7"/><path d="M -22 14 Q -9 -4 4 14 Z"/><path d="M -3 14 Q 10 -4 23 14 Z"/>',
      '<path d="M 0 -18 Q 5 -18 5 -13 Q 5 -9 0 -7 L 0 -4 L 22 10 L 22 14 L -22 14 L -22 10 L 0 -4" fill="none" stroke="#fff" stroke-width="4"/>',
      '<circle cx="0" cy="-10" r="9"/><path d="M -16 16 Q 0 -4 16 16 Z"/>',
      '<path d="M -22 -10 L 20 -10 L 20 -2 L 2 -2 L -4 16 L -14 16 L -10 -2 L -22 -2 Z"/>'];
    let stars=''; for(let i=0;i<6;i++){const on=i<S.stars;
      stars+=`<g class="st" data-i="${i}" transform="translate(${1000+i*118} 300)"><path d="${star}" fill="${on?'#F4F4F2':'none'}" stroke="#F4F4F2" stroke-width="${on?0:4}" opacity="${on?1:.6}"/></g>`}
    let icons=''; ic.forEach((g,i)=>{icons+=`<g class="ic" data-i="${i}" transform="translate(${1060+i*134} 470)"><circle r="50" fill="#B3232D" stroke="#FFFFFF" stroke-width="4"/><g fill="#FFFFFF" transform="scale(1.35)">${g}</g></g>`});
    const fx=1060+(S.focus||0)*134;
    scene.innerHTML=`<svg class="abs" style="left:0;top:0" width="1920" height="1080">${stars}${icons}
        <g id="brk" fill="none" stroke="#C6F432" stroke-width="6" stroke-linecap="square"><path d="M ${fx-70} ${470-50} L ${fx-70} ${470-70} L ${fx-50} ${470-70}"/><path d="M ${fx+50} ${470-70} L ${fx+70} ${470-70} L ${fx+70} ${470-50}"/><path d="M ${fx-70} ${470+50} L ${fx-70} ${470+70} L ${fx-50} ${470+70}"/><path d="M ${fx+50} ${470+70} L ${fx+70} ${470+70} L ${fx+70} ${470+50}"/></g></svg>
      <div id="wlab" class="display abs" style="left:130px;top:620px;width:1660px;text-align:right;font-size:76px;line-height:1.05;text-transform:uppercase;color:#FFFFFF;text-shadow:0 6px 24px rgba(0,0,0,.7)">${esc(S.label||'')}</div>
      <div id="wsub" class="sans abs" style="left:130px;top:712px;width:1660px;text-align:right;font-size:34px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:#C6F432">${esc(S.sub||'')}</div>`;
    parts.st=[...document.querySelectorAll('.st')]; parts.ic=[...document.querySelectorAll('.ic')];
    parts.brk=document.getElementById('brk'); parts.wlab=document.getElementById('wlab'); parts.wsub=document.getElementById('wsub');
  }
  if(t==='price'){
    // ROADSIDE (Loom note 6, 1:08 of the reference): a white page; a thick black arrow swings in at the bottom left
    // with a dashed line running up to the right; a light grid square; the money stack slides down into it, blurred
    // as it moves; the price pill drops in from the top edge; its unit is typed under it
    ground.style.background='#FFFFFF'; ground.style.backgroundImage='none'; shade.style.background='none';
    document.getElementById('grain').style.opacity='0'; document.getElementById('vig').style.background='none';
    let gl=''; for(let x=0;x<=1000;x+=100) gl+=`<div class="abs" style="left:${x}px;top:0;width:2px;height:760px;background:#DADADA"></div>`;
    for(let y=0;y<=700;y+=100) gl+=`<div class="abs" style="left:0;top:${y}px;width:1000px;height:2px;background:#DADADA"></div>`;
    scene.innerHTML=`<div id="pg" class="abs" style="left:700px;top:330px;width:1002px;height:760px;-webkit-mask-image:radial-gradient(ellipse at 50% 45%,#000 55%,transparent 80%)">${gl}</div>
      <svg class="abs" style="left:0;top:0" width="1920" height="1080">
        <defs><clipPath id="dl"><rect id="dlr" x="0" y="0" width="0" height="1080"/></clipPath></defs>
        <line x1="40" y1="1000" x2="1920" y2="560" stroke="#5A5A5A" stroke-width="3" stroke-dasharray="24 18" clip-path="url(#dl)"/>
        <g id="arw"><path d="M 400 700 L -20 1000 L 400 1300" fill="none" stroke="#0A0A0A" stroke-width="92" stroke-linecap="round" stroke-linejoin="round"/></g>
      </svg>
      ${S.object?`<img id="obj" class="abs" src="${S.object}" style="left:${1170-430}px;top:330px;width:860px;filter:drop-shadow(0 26px 22px rgba(0,0,0,.22))">`:'<div id="obj"></div>'}
      <div id="pill" class="bold abs" style="left:60px;top:84px;height:126px;border-radius:63px;background:#0D4A2A;color:#F3E24E;font-size:94px;font-weight:900;line-height:126px;padding:0 52px;white-space:nowrap">${esc(S.text||'')}</div>
      <div id="pnote" class="sans abs" style="left:66px;top:222px;font-size:92px;font-weight:300;letter-spacing:.07em;color:#262626;white-space:nowrap;text-transform:uppercase"></div>`;
    const nt=document.getElementById('pnote'); nt.innerHTML=[...String(S.unit||'')].map(c=>`<span class="ch" style="visibility:hidden;white-space:pre">${esc(c)}</span>`).join('');
    parts.chs=[...nt.querySelectorAll('.ch')]; parts.pill=document.getElementById('pill'); parts.obj=document.getElementById('obj');
    parts.pg=document.getElementById('pg'); parts.arw=document.getElementById('arw'); parts.dlr=document.getElementById('dlr');
    for(let fs=94;fs>50&&parts.pill.offsetWidth>900;){fs-=4;parts.pill.style.fontSize=fs+'px'}
  }
  if(t==='chapter'&&S.layout==='ribbon'){
    // ROADSIDE (2026-11-18, the boss's Loom note 4 — "Chapter 25 / 4 A.M. Fuel for the Night Shift" at 0:33 of the
    // reference): black crumpled paper; "Chapter 25" in gold serif in a dark box with a thin gold edge, wiped open from
    // the left; under it a torn cream paper strip opening from its middle, the name typed onto it, a pen line under it
    ground.style.background='#0C0B0A'; ground.style.backgroundImage='none'; ground.innerHTML=crumple('#5f594f',.55,7);
    shade.style.background='none'; document.getElementById('grain').style.opacity='.05';
    document.getElementById('vig').style.background='radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 40%,rgba(0,0,0,.62) 100%)';
    let h=11; for(const c of String(S.title||'x')) h=(h*31+c.charCodeAt(0))%9973;
    const rr=i=>{const v=Math.sin((i+1)*12.9898+h*78.233)*43758.5453; return v-Math.floor(v)};
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px">
      <div id="strip" class="abs" style="left:960px;top:512px;height:156px;transform-origin:50% 50%;filter:drop-shadow(0 10px 18px rgba(0,0,0,.55))">
        <div id="sp" class="abs" style="left:0;top:0;right:0;bottom:0;background:repeating-linear-gradient(93deg,rgba(110,90,60,.05) 0 2px,rgba(0,0,0,0) 2px 9px),radial-gradient(ellipse at 40% 35%,#F4EFE4 0%,#EAE3D4 60%,#DDD4C1 100%)"></div>
        <div id="stt" class="play abs" style="left:60px;top:0;height:156px;display:flex;align-items:center;white-space:nowrap;font-size:64px;font-weight:500;color:#1D1915"></div>
        <svg id="pen" class="abs" style="left:0;top:0;overflow:visible" width="10" height="156"><path id="penp" d="" fill="none" stroke="#9A7A3A" stroke-width="3.2" stroke-linecap="round"/></svg>
      </div>
      <div id="cbox" class="play abs" style="top:420px;left:960px;transform:translateX(-50%);background:#16110B;border:2px solid #8D6C30;color:#D0A84F;font-size:62px;font-weight:500;line-height:1;padding:14px 46px 20px;white-space:nowrap;box-shadow:0 8px 24px rgba(0,0,0,.6)">${esc(S.kicker)}</div></div>`;
    const stt=document.getElementById('stt'), name=String(S.title||'');
    stt.innerHTML=[...name].map(c=>`<span class="ch" style="visibility:hidden;white-space:pre">${esc(c)}</span>`).join('');
    let fs=64; while(stt.scrollWidth>1500&&fs>40){fs-=2;stt.style.fontSize=fs+'px'}
    const tw=stt.scrollWidth, sw=tw+120, strip=document.getElementById('strip');
    strip.style.width=sw+'px'; strip.style.left=(960-sw/2)+'px';
    // torn top and bottom edges, the same on every render of this card
    const N=Math.max(12,Math.round(sw/38)), top=[], bot=[];
    for(let i=0;i<=N;i++){const x=i*sw/N; top.push(`${x.toFixed(1)}px ${(rr(i)*9).toFixed(1)}px`); bot.push(`${x.toFixed(1)}px ${(156-rr(i+70)*9).toFixed(1)}px`)}
    document.getElementById('sp').style.clipPath=`polygon(${top.join(',')},${bot.reverse().join(',')})`;
    const y0=122, pts=[]; for(let i=0;i<=8;i++){pts.push(`${(58+i*(tw+4)/8).toFixed(1)},${(y0+Math.sin(i*1.7+h)*2.2+(i%2?1:-1)*.8).toFixed(1)}`)}
    const pp=document.getElementById('penp'); document.getElementById('pen').setAttribute('width',sw);
    pp.setAttribute('d','M'+pts.join(' L')); const L=pp.getTotalLength(); pp.style.strokeDasharray=L; pp.style.strokeDashoffset=L;
    parts.penL=L; parts.pp=pp; parts.cbox=document.getElementById('cbox'); parts.strip=strip; parts.chs=[...stt.querySelectorAll('.ch')];
  }
  if(t==='typed'){
    // DISCOVERY (the reference's 1:00): a near-black page with faint contour lines, one sentence typed letter by letter
    // in white typewriter type, centred, a cursor at its end
    ground.style.background='#0B0B0C'; ground.style.backgroundImage='none'; shade.style.background='none';
    document.getElementById('grain').style.opacity='.05';
    document.getElementById('vig').style.background='radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 45%,rgba(0,0,0,.55) 100%)';
    let h=5; for(const c of String(S.line||'x')) h=(h*31+c.charCodeAt(0))%9973;
    let paths='';
    for(let i=0;i<22;i++){
      const y0=-60+i*58, a=18+((h*(i+3))%23), f=.0026+((h+i*7)%9)*.00022, ph=(h%97)/9+i*.7;
      let d=`M -40 ${y0.toFixed(1)}`;
      for(let x=-40;x<=1960;x+=40){const y=y0+a*Math.sin(x*f+ph)+a*.45*Math.sin(x*f*2.3+ph*1.7); d+=` L ${x} ${y.toFixed(1)}`}
      paths+=`<path d="${d}" fill="none" stroke="rgba(255,255,255,${i%4?'.09':'.15'})" stroke-width="1.8"/>`;
    }
    ground.innerHTML=`<svg style="position:absolute;left:0;top:0" width="2040" height="1148">${paths}</svg>`;
    scene.innerHTML=`<div class="abs" style="left:210px;top:0;width:1500px;height:1080px;display:flex;align-items:center;justify-content:center">
      <div id="tx" class="typer" style="font-size:66px;line-height:1.32;color:#F2EFE8;text-align:center;letter-spacing:.005em"></div></div>`;
    const tx=document.getElementById('tx');
    tx.innerHTML=[...String(S.line||'')].map(c=>`<span class="ch" style="visibility:hidden">${esc(c)}</span>`).join('')+'<span id="cur" style="display:inline-block;width:.55em;height:.08em;background:#F2EFE8;margin-left:.06em;vertical-align:baseline"></span>';
    for(let fs=66;fs>40&&tx.offsetHeight>560;){fs-=4;tx.style.fontSize=fs+'px'}
    parts.chs=[...tx.querySelectorAll('.ch')]; parts.cur=document.getElementById('cur');
  }
  if(t==='opener'||t==='yearmark'){
    // ROADSIDE (Loom note 1, the reference's first five seconds): white crumpled paper with a dot grid; a timeline of
    // years scrolls under a fixed green marker to the year the story starts, that year darkens, then the subject's
    // vintage emblem pops up above the line with a green label under it
    ground.style.background='#F2F1ED'; ground.style.backgroundImage='none';
    ground.innerHTML=crumple('#ffffff',.3,5)+`<div style="position:absolute;left:0;top:0;right:0;bottom:0;background-image:radial-gradient(rgba(70,70,70,.30) 1.5px,rgba(0,0,0,0) 1.8px);background-size:22px 22px"></div>`;
    shade.style.background='none'; document.getElementById('grain').style.opacity='.04';
    document.getElementById('vig').style.background='radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 60%,rgba(60,50,40,.12) 100%)';
    const Y=Math.round(S.year), F=Math.round(S.from||Y-7); let yrs='';
    for(let y=F-6;y<=Y+7;y++) yrs+=`<div class="yr sans abs" data-y="${y}" style="top:664px;width:220px;text-align:center;font-size:36px;font-weight:500;color:#6a6a6a;letter-spacing:.02em">${y}</div>`;
    scene.innerHTML=`<div class="abs" style="left:0;top:642px;width:1920px;height:3px;background:#1B1B1B"></div>${yrs}
      <div id="mk" class="abs" style="left:960px;top:812px;width:44px;height:44px;background:${S.mk_color||'#1F5E3A'};border-radius:4px"></div>
      ${S.picture?`<img id="pic" class="abs" src="${S.picture}" style="left:960px;top:96px;height:400px;transform-origin:50% 100%;mix-blend-mode:multiply;filter:${S.colour_pic?'contrast(1.05)':'grayscale(1) contrast(1.15)'}">`:'<div id="pic"></div>'}
      <div id="lab" class="body abs" style="left:960px;top:${S.picture?516:420}px;transform-origin:50% 50%;background:${S.mk_color||'#1F5E3A'};color:#FFFFFF;font-size:28px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;padding:9px 26px 10px;border-radius:24px;white-space:nowrap">${esc(S.label||'')}</div>`;
    parts.years=[...document.querySelectorAll('.yr')]; parts.mk=document.getElementById('mk');
    parts.pic=document.getElementById('pic'); parts.lab=document.getElementById('lab');
    if(!S.label) parts.lab.style.display='none';
  }
  if(t==='number'&&S.skin==='box'){
    // ROADSIDE (Loom note 7, "$0.25" at 1:19 of the reference): the photo itself, sharp; a black box in the middle with
    // the figure rising into it, the unit in small capitals under the box a moment later
    shade.style.background='radial-gradient(ellipse at 50% 46%,rgba(0,0,0,.16) 0%,rgba(0,0,0,0) 62%)';
    const val=S.text?S.text:(S.prefix||'')+fmt(S.value,S.decimals,S.group)+(S.suffix||'');
    // look.docgfx.number_box (GTA6): the box in the channel's colours and face — lime, black heavy sans
    scene.innerHTML=`<div id="nb" class="${S.boxfont==='display'?'display':'play'} abs" style="left:960px;top:404px;transform:translateX(-50%);background:${S.boxbg||'#0B0B0B'};padding:2px 38px 8px;overflow:hidden;white-space:nowrap">
        <div id="nv" class="lining" style="font-size:98px;font-weight:800;line-height:1.14;color:${S.boxfg||'#FFFFFF'}">${esc(val)}</div></div>
      <div id="nu" class="play abs" style="left:0;width:1920px;text-align:center;top:560px;font-size:30px;font-weight:700;letter-spacing:.09em;color:#FFFFFF;text-transform:uppercase;text-shadow:0 2px 10px rgba(0,0,0,.8)">${esc(S.unit||'')}</div>`;
    parts.nb=document.getElementById('nb'); parts.nv=document.getElementById('nv'); parts.nu=document.getElementById('nu');
    for(let fs=98;fs>56&&parts.nb.offsetWidth>1500;){fs-=6;parts.nv.style.fontSize=fs+'px'}
    parts.nu.style.top=(404+parts.nb.offsetHeight+22)+'px';
  }
  if(t==='chapter'&&S.layout==='boxes'){
    // the numbered item of a nostalgia countdown (look.cinema.chapter_layout "boxes", VINTAGE 2026-11-17): the dish
    // itself full frame and bright, "NUMBER 40" in a purple box top left, the dish's name in a white box bottom right,
    // each sliding in from its own edge; a sheet of old paper torn in two opens the card
    shade.style.background='none'; document.getElementById('grain').style.opacity='0';
    document.getElementById('vig').style.background='radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 62%,rgba(0,0,0,.22) 100%)';
    const box=S.box||'var(--accent)', nl=String(S.title||'').length, ts=nl>44?52:nl>32?60:nl>20?68:76;
    // the tear: one jagged line top to bottom a little off centre, the same for this card on every render
    let h=7; for(const c of String(S.title||'x')) h=(h*31+c.charCodeAt(0))%9973;
    const rr=i=>{const v=Math.sin((i+1)*12.9898+h*78.233)*43758.5453; return v-Math.floor(v)};
    const N=40, pts=[]; for(let i=0;i<=N;i++){const y=-30+i*(1140/N);
      pts.push([880+(rr(i)-.5)*46+Math.sin(i*.5+h)*58+(i/N)*110,y])}
    const P=(a,dx)=>a.map((q,i)=>(q[0]+dx(i)).toFixed(1)+'px '+q[1].toFixed(1)+'px').join(',');
    const L=`polygon(-300px -30px,${P(pts,()=>0)},-300px 1110px)`, R=`polygon(${P(pts,()=>0)},2220px 1110px,2220px -30px)`;
    const LE=`polygon(-300px -30px,${P(pts,i=>5+rr(i+50)*9)},-300px 1110px)`, RE=`polygon(${P(pts,i=>-5-rr(i+90)*9)},2220px 1110px,2220px -30px)`;
    const ppr='background:repeating-linear-gradient(97deg,rgba(120,96,60,.035) 0 2px,rgba(0,0,0,0) 2px 7px),radial-gradient(ellipse at 30% 25%,#F5EEDC 0%,#EADFC5 55%,#DACBAA 100%)';
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px">
      <div id="bn" class="bold abs" style="left:0;top:92px;background:${box};color:#FFFFFF;font-size:86px;font-weight:900;line-height:1;padding:24px 50px 26px 66px;letter-spacing:.01em;text-transform:uppercase;white-space:nowrap;box-shadow:0 12px 34px rgba(0,0,0,.28)">${esc(S.kicker)}</div>
      <div id="bt" class="bold abs" style="right:0;bottom:100px;background:#FFFFFF;color:#141414;font-size:${ts}px;font-weight:800;line-height:1.1;padding:24px 66px 26px 46px;max-width:1420px;text-transform:uppercase;letter-spacing:.005em;box-shadow:0 12px 34px rgba(0,0,0,.28)">${esc(S.title)}</div>
      <div id="pl" class="abs" style="left:0;top:0;width:1920px;height:1080px;filter:drop-shadow(10px 0 16px rgba(0,0,0,.38))">
        <div class="abs" style="inset:0;background:#FBF8F0;clip-path:${LE}"></div><div class="abs" style="inset:0;${ppr};clip-path:${L}"></div></div>
      <div id="pr" class="abs" style="left:0;top:0;width:1920px;height:1080px;filter:drop-shadow(-10px 0 16px rgba(0,0,0,.38))">
        <div class="abs" style="inset:0;background:#FBF8F0;clip-path:${RE}"></div><div class="abs" style="inset:0;${ppr};clip-path:${R}"></div></div></div>`;
    parts.bn=document.getElementById('bn'); parts.bt=document.getElementById('bt');
    parts.pl=document.getElementById('pl'); parts.pr=document.getElementById('pr');
  }
  if(t==='chapter'&&S.layout==='countdown'){
    // the countdown card (look.cinema.chapter_layout "countdown", a numbered list of recipes, tips, places): the
    // item's number huge and hollow behind, its name typed big, a short accent rule, "Number Twenty-Five" under it
    shade.style.background='radial-gradient(ellipse at 50% 46%,rgba(22,15,9,.78) 0%,rgba(12,8,5,.9) 62%,rgba(4,3,2,.97) 100%)';
    const nl=String(S.title||'').length, ts=nl>30?96:nl>22?112:nl>14?128:140;
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px">
      ${S.numeral?`<div id="num" class="serif" style="position:absolute;left:0;top:70px;width:1920px;text-align:center;font-size:600px;line-height:1;font-weight:700;color:transparent;-webkit-text-stroke:5px rgba(201,146,62,.55)">${esc(S.numeral)}</div>`:'<div id="num"></div>'}
      <div class="abs" style="left:0;top:0;width:1920px;height:1080px;display:flex;flex-direction:column;align-items:center;justify-content:center;padding-top:60px">
        <div id="ep"></div>
        <div style="position:relative"><div id="ctt" class="type ink" style="font-size:${ts}px;line-height:1.08;font-weight:700;letter-spacing:-.01em;max-width:1600px;text-align:center;text-shadow:0 6px 36px rgba(0,0,0,.6)">${esc(S.title)}</div></div>
        <div id="rl" style="height:4px;width:0;background:var(--accent);margin:30px 0 34px;border-radius:2px"></div><div id="rr" style="display:none"></div>
        <div id="kick" class="serif gold" style="font-size:58px;font-weight:500;letter-spacing:.015em;white-space:nowrap">${esc(S.kicker)}</div></div></div>`;
    parts.lines=lines(document.getElementById('ctt')); parts.kick=document.getElementById('kick');
    parts.rl=document.getElementById('rl'); parts.rr=document.getElementById('rr'); parts.ep=document.getElementById('ep');
    parts.num=document.getElementById('num'); parts.lines.forEach(l=>{l.parentElement.style.textAlign='center'});
  }
  if(t==='chapter'&&S.layout==='poster'){
    // the rank card of a movie countdown (look.cinema.chapter_layout "poster", MOVIE COUNTDOWN 2026-11-20, after Top
    // Movies' "50 Greatest R-Rated Sci-Fi Movies"): the film's own artwork blurred behind, an editing-suite timecode
    // ruler across it, the artwork in a thick white frame tilted a little, "50TH PLACE" over it, a blue tab with the
    // title and year on its bottom-left corner
    shade.style.background='radial-gradient(ellipse at 50% 50%,rgba(6,8,16,.12) 0%,rgba(6,8,16,.34) 60%,rgba(3,4,9,.72) 100%)';
    document.getElementById('grain').style.opacity='0';
    const pw=+S.pw||1200, ph=+S.ph||675, sc_=Math.min(1180/pw,640/ph), fw=Math.round(pw*sc_), fh=Math.round(ph*sc_);
    const fx=Math.round(960-fw/2), fy=Math.round(575-fh/2), tab=S.tab_bg||'#4F6FA8';
    let nums=''; for(let i=0;i<44;i++){nums+=`<span style="display:inline-block;width:62px">${String((i%31)+1).padStart(2,'0')}</span>`}
    let ticks=''; for(let i=0;i<=96;i++){const x=i*20; ticks+=`<line x1="${x}" y1="0" x2="${x}" y2="${i%5?7:14}" stroke="rgba(190,200,220,.38)" stroke-width="1.5"/>`}
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px">
      <div class="abs" style="left:0;top:0;width:1920px;height:1080px;background:repeating-linear-gradient(90deg,rgba(150,170,210,.05) 0 1px,rgba(0,0,0,0) 1px 160px),repeating-linear-gradient(0deg,rgba(150,170,210,.04) 0 1px,rgba(0,0,0,0) 1px 160px)"></div>
      <div id="rul" class="sans abs" style="left:0;top:${fy-38}px;white-space:nowrap;font-size:19px;font-weight:500;letter-spacing:.04em;color:rgba(200,210,230,.42)">${nums}</div>
      <div class="abs" style="left:0;top:${fy-8}px;width:1920px;height:1px;background:rgba(200,210,230,.22)"></div>
      <svg id="tk" class="abs" style="left:0;top:${fy+fh+46}px" width="1940" height="16">${ticks}</svg>
      <div class="abs" style="left:0;top:${fy+fh+46}px;width:1920px;height:1px;background:rgba(200,210,230,.3)"></div>
      <div id="pf" class="abs" style="left:${fx-14}px;top:${fy-14}px;width:${fw+28}px;height:${fh+28}px;transform-origin:50% 50%">
        <div class="abs" style="left:0;top:0;width:${fw+28}px;height:${fh+28}px;background:#FFFFFF;box-shadow:0 26px 60px rgba(0,0,0,.6)"></div>
        <div class="abs" style="left:14px;top:14px;width:${fw}px;height:${fh}px;background:#111 url(${S.poster||S.ground||''}) center/cover no-repeat"></div>
        <div id="pt" class="bold abs" style="left:18px;bottom:-12px;width:max-content;background:${tab};color:#FFFFFF;font-size:30px;font-weight:850;line-height:1;padding:12px 26px 13px;letter-spacing:.02em;white-space:nowrap;text-transform:uppercase;transform:rotate(-1.6deg);box-shadow:0 8px 20px rgba(0,0,0,.35)">${esc(S.tab||S.title||'')}</div>
      </div>
      <div id="pk" class="bold abs" style="left:0;width:1920px;text-align:center;top:${fy-108}px;font-size:58px;font-weight:850;letter-spacing:.015em;color:#FFFFFF;text-transform:uppercase;text-shadow:0 4px 18px rgba(0,0,0,.75)">${esc(S.kicker||'')}</div>
      <div id="pfl" class="abs" style="left:0;top:0;width:1920px;height:1080px;background:#FFFFFF;opacity:0"></div></div>`;
    parts.pf=document.getElementById('pf'); parts.pt=document.getElementById('pt'); parts.pk=document.getElementById('pk');
    parts.rul=document.getElementById('rul'); parts.tk=document.getElementById('tk'); parts.pfl=document.getElementById('pfl');
    // the tab fits the frame (a portrait poster is narrow): max-content, so the width measured is the text's own
    for(let fs=30;fs>14&&parts.pt.offsetWidth>Math.max(fw-10,300);){fs-=2;parts.pt.style.fontSize=fs+'px'}
  }
  if(t==='chapter'&&S.layout==='neon'){
    // the item card of a tech countdown (look.cinema.chapter_layout "neon", VOLTAGE 2026-12-14, learned from the
    // e-bike countdown channels): a dark green data ground with falling dots and code columns, "NUMBER 24" typed on
    // at the top, the item's photo in a thin white frame tilted a few degrees, a rough neon brush stroke across the
    // photo's foot with the item's name wiping in on it; a colour flash in, a digital glitch out
    const neon=S.neon||'#39FF14';
    shade.style.background='radial-gradient(ellipse at 50% 46%,rgba(4,22,12,.86) 0%,rgba(2,12,7,.94) 60%,rgba(0,4,2,.99) 100%)';
    document.getElementById('grain').style.opacity='0'; ground.style.filter='saturate(.2) brightness(.55) hue-rotate(60deg)';
    document.getElementById('vig').style.background='radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 55%,rgba(0,0,0,.55) 100%)';
    let h=11; for(const c of String(S.title||'x')+String(S.kicker||'')) h=(h*31+c.charCodeAt(0))%9973;
    const rr=i=>{const v=Math.sin((i+1)*12.9898+h*78.233)*43758.5453; return v-Math.floor(v)};
    // the brush stroke: a ragged band, the same for this card on every render
    const BW=1180, BH=128, top=[], bot=[]; for(let i=0;i<=36;i++){const x=i*(BW/36);
      top.push(`${x.toFixed(1)},${(10+rr(i)*14+Math.sin(i*.7+h)*4).toFixed(1)}`);
      bot.push(`${(BW-x).toFixed(1)},${(BH-8-rr(i+60)*16-Math.sin(i*.5+h)*5).toFixed(1)}`)}
    const ends=`${BW+18},${BH*.35} ${BW-6},${BH*.55} ${BW+12},${BH*.8}`, lend=`-16,${BH*.7} 8,${BH*.5} -12,${BH*.28}`;
    const pts=top.join(' ')+' '+ends+' '+bot.join(' ')+' '+lend;
    // code columns: a few short lines of hex and register names, dim green
    const hex=k=>{let o='';for(let i=0;i<8;i++){o+='0123456789ABCDEF'[Math.floor(rr(k*13+i)*16)]}return o};
    let code=''; for(let b=0;b<4;b++){const x=[70,1560,90,1530][b], y=[170,190,720,700][b]; let ln='';
      for(let i=0;i<7;i++) ln+=`${['MOV','LDR','CMP','JMP','ADD','XOR','STR'][(b+i)%7]} 0x${hex(b*20+i)} ${hex(b*20+i+7).slice(0,4)}<br>`;
      code+=`<div class="cd sans abs" style="left:${x}px;top:${y}px;font-size:19px;line-height:1.45;letter-spacing:.08em;color:${neon};opacity:.0;white-space:nowrap">${ln}</div>`}
    const pw=1040, ph=585, nl=String(S.title||'').length, ts=nl>34?58:nl>26?68:nl>18?80:90;
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px">
      <canvas id="mx" class="abs" width="1920" height="1080" style="left:0;top:0;width:1920px;height:1080px"></canvas>
      ${code}
      <div id="nk" class="cond abs" style="left:0;width:1920px;top:58px;text-align:center;font-size:120px;font-weight:700;letter-spacing:.02em;color:#FFFFFF;text-transform:uppercase;white-space:nowrap;text-shadow:0 0 26px rgba(57,255,20,.28),0 6px 18px rgba(0,0,0,.7)"></div>
      <div id="np" class="abs" style="left:${960-pw/2-12}px;top:${598-ph/2-12}px;width:${pw+24}px;height:${ph+24}px;transform-origin:50% 50%">
        <div class="abs" style="left:0;top:0;width:${pw+24}px;height:${ph+24}px;background:#F4F6F2;box-shadow:0 30px 70px rgba(0,0,0,.7)"></div>
        <div id="npi" class="abs" style="left:12px;top:12px;width:${pw}px;height:${ph}px;background:#0b130e url(${S.photo||S.ground||''}) center/cover no-repeat"></div>
        <div id="nb" class="abs" style="left:${(pw+24-BW)/2}px;top:${ph-62}px;width:${BW}px;height:${BH}px">
          <svg class="abs" style="left:0;top:0;overflow:visible" width="${BW}" height="${BH}"><polygon points="${pts}" fill="${neon}"/></svg>
          <div id="nt" class="cond abs" style="left:0;top:0;width:${BW}px;height:${BH}px;display:flex;align-items:center;justify-content:center;font-size:${ts}px;font-weight:700;color:#FFFFFF;text-transform:uppercase;letter-spacing:.02em;white-space:nowrap;text-shadow:0 3px 0 rgba(0,40,10,.55),0 0 14px rgba(0,30,8,.45)"><span id="nts" style="white-space:nowrap">${esc(S.title)}</span></div>
        </div>
      </div>
      <div id="ngl" class="abs" style="left:0;top:0;width:1920px;height:1080px;pointer-events:none"></div>
      <div id="nfl" class="abs" style="left:0;top:0;width:1920px;height:1080px;background:linear-gradient(115deg,${neon} 0%,#E6FF3A 45%,#FF7A1A 100%);mix-blend-mode:screen;opacity:0"></div></div>`;
    parts.mx=document.getElementById('mx'); parts.nk=document.getElementById('nk'); parts.np=document.getElementById('np');
    parts.nb=document.getElementById('nb'); parts.nt=document.getElementById('nt'); parts.nfl=document.getElementById('nfl');
    parts.ngl=document.getElementById('ngl'); parts.cd=[...document.querySelectorAll('.cd')]; parts.rr=rr; parts.neon=neon;
    const nts=document.getElementById('nts'); for(let fs=ts;fs>26&&nts.offsetWidth>BW-110;){fs-=2;parts.nt.style.fontSize=fs+'px'}
  }
  if(t==='chapter'&&S.layout!=='countdown'&&S.layout!=='boxes'&&S.layout!=='ribbon'&&S.layout!=='wall'&&S.layout!=='poster'&&S.layout!=='neon'){
    // a chapter card (cinema.py): the kicker between two hairlines, the title rising line by line; the first
    // chapter also carries the episode's own title above it
    shade.style.background=S.vhs?'radial-gradient(ellipse at 50% 50%,rgba(6,7,7,.30) 0%,rgba(3,4,4,.62) 70%,rgba(0,0,0,.84) 100%)'
                                :S.dark?'radial-gradient(ellipse at 50% 50%,rgba(6,7,7,.62) 0%,rgba(3,4,4,.9) 70%,rgba(0,0,0,.96) 100%)'
                                 :'radial-gradient(ellipse at 50% 50%,rgba(10,9,8,.52) 0%,rgba(6,5,4,.84) 72%,rgba(0,0,0,.93) 100%)';
    const face=S.vhs?'display':'serif';
    const ep=S.episode?`<div id="ep" class="${face} ink" style="font-size:${S.vhs?(S.episode.length>44?72:88):(S.episode.length>44?82:98)}px;${S.vhs?'text-transform:uppercase;letter-spacing:.01em;':''}line-height:1.04;font-weight:520;letter-spacing:.005em;max-width:1560px;text-align:center;margin-bottom:54px;text-shadow:0 6px 40px rgba(0,0,0,.6)">${esc(S.episode)}</div>`:'<div id="ep"></div>';
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px;display:flex;flex-direction:column;align-items:center;justify-content:center">
      ${ep}
      <div style="display:flex;align-items:center;gap:30px;margin-bottom:30px">
        <div id="rl" style="height:1.5px;width:0;background:var(--accent)"></div>
        <div id="kick" class="sans gold" style="font-size:32px;font-weight:600;letter-spacing:.46em;padding-left:.46em;white-space:nowrap">${esc(S.kicker)}</div>
        <div id="rr" style="height:1.5px;width:0;background:var(--accent)"></div></div>
      <div style="position:relative"><div id="ctt" class="${face} ink" style="font-size:${S.vhs?(S.episode?78:112):(S.episode?84:118)}px;line-height:1.05;font-weight:${S.vhs?900:(S.episode?430:470)};font-style:${S.episode&&!S.vhs?'italic':'normal'};letter-spacing:${S.vhs?'.01em':'-.006em'};${S.vhs?'text-transform:uppercase;':''}max-width:1500px;text-align:center;text-shadow:0 6px 36px rgba(0,0,0,.55)">${esc(S.title)}</div>
      ${S.vhs?`<div class="ghost gr" style="color:rgba(255,40,40,.7);font-size:${S.episode?78:112}px;line-height:1.05;font-weight:900;letter-spacing:.01em;text-transform:uppercase;text-align:center" ><span class="${face}">${esc(S.title)}</span></div><div class="ghost gc" style="color:rgba(40,220,255,.7);font-size:${S.episode?78:112}px;line-height:1.05;font-weight:900;letter-spacing:.01em;text-transform:uppercase;text-align:center"><span class="${face}">${esc(S.title)}</span></div>`:''}</div></div>`;
    parts.lines=lines(document.getElementById('ctt')); parts.kick=document.getElementById('kick');
    parts.gr=document.querySelector('.gr'); parts.gc=document.querySelector('.gc');
    parts.rl=document.getElementById('rl'); parts.rr=document.getElementById('rr'); parts.ep=document.getElementById('ep');
    parts.lines.forEach(l=>{l.parentElement.style.textAlign='center'});
  }
  if(t==='place'){
    // the city card: the footage sharp in a band across the middle, soft above and below (a tilt-shift), the name
    // huge and centred in the display face, the region small and tracked under it; it lands with a quick settle
    // and — on the VHS look — a chroma split that snaps together
    const g2=document.getElementById('ground2');
    if(S.ground_soft){g2.style.backgroundImage=`url(${S.ground_soft})`;
      g2.style.maskImage=g2.style.webkitMaskImage='linear-gradient(180deg,#000 0%,#000 22%,transparent 42%,transparent 58%,#000 78%,#000 100%)'}
    shade.style.background='radial-gradient(ellipse at 50% 50%,rgba(6,6,6,.28) 0%,rgba(6,6,6,.5) 60%,rgba(0,0,0,.7) 100%)';
    const big=S.place.length>12?118:S.place.length>8?146:172;
    const title=(cls,extra)=>`<div class="${cls} display" style="font-size:${big}px;line-height:.95;letter-spacing:.015em;color:#fff;white-space:nowrap;${extra||''}">${esc(S.place)}</div>`;
    scene.innerHTML=`<div id="pc" class="abs" style="left:0;top:0;width:1920px;height:1080px;display:flex;flex-direction:column;align-items:center;justify-content:center;transform-origin:50% 50%">
      <div style="position:relative">${title('pt')}<div class="ghost gr" style="color:rgba(255,60,60,.0)"></div><div class="ghost gc"></div></div>
      ${S.sub?`<div id="ps" class="sans" style="font-size:${Math.round(big*.22)}px;font-weight:700;letter-spacing:.42em;padding-left:.42em;color:rgba(255,255,255,.92);margin-top:${Math.round(big*.06)}px">${esc(S.sub)}</div>`:'<div id="ps"></div>'}</div>`;
    const pt=document.querySelector('.pt');
    for(const [cls,col] of [['gr','rgba(255,40,40,.75)'],['gc','rgba(40,220,255,.75)']]){const gh=document.querySelector('.'+cls);gh.innerHTML=title('','color:'+col+';');gh.style.top='0';gh.style.left='0'}
    parts.pc=document.getElementById('pc'); parts.pt=pt; parts.ps=document.getElementById('ps');
    parts.gr=document.querySelector('.gr'); parts.gc=document.querySelector('.gc');
  }
  if(t==='pull'){
    // one sentence from a real article, over the real photo darkened: the line in a bold grotesque, centred, and the
    // paper's own byline and date under it — the words are the article's, never the narration's
    shade.style.background='rgba(6,6,7,.5)';
    const size=S.text.length>150?58:S.text.length>110?64:S.text.length>70?72:82;
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px;display:flex;flex-direction:column;align-items:center;justify-content:center">
      <div id="txt" class="body" style="font-size:${size}px;line-height:1.16;font-weight:700;letter-spacing:-.012em;color:#fff;text-align:center;max-width:1500px;text-shadow:0 4px 30px rgba(0,0,0,.5)">${esc(S.text)}</div>
      <div id="by" style="display:flex;justify-content:space-between;width:1500px;margin-top:54px;opacity:0">
        <div class="body" style="font-size:31px;color:#fff"><b>${esc(S.byline)}</b>${S.role?` <span style="color:rgba(255,255,255,.78)">, ${esc(S.role)}</span>`:''}${S.outlet&&!S.byline?`<b>${esc(S.outlet)}</b>`:''}</div>
        <div class="body" style="font-size:31px;color:#fff">${S.date?`<b>Published</b>: <span style="color:rgba(255,255,255,.85)">${esc(S.date)}</span>`:''}${S.outlet&&S.byline?`<span style="color:rgba(255,255,255,.6);margin-left:26px">${esc(S.outlet)}</span>`:''}</div></div></div>`;
    parts.lines=lines(document.getElementById('txt')); parts.by=document.getElementById('by');
    parts.lines.forEach(l=>{l.parentElement.style.textAlign='center'});
  }
  if(t==='table'){
    // a small table of real numbers on the darkened footage: a heading row, hairlines, each row rising in as the
    // one before lands, the figures counting up
    shade.style.background='rgba(6,6,7,.52)';
    const rows=S.rows.map((r,i)=>`<div class="tr" data-i="${i}" style="display:grid;grid-template-columns:1fr 1fr;gap:80px;padding:22px 0;border-top:1.5px solid rgba(255,255,255,.55);opacity:0">
        <div class="body" style="font-size:44px;font-weight:700;color:#fff;text-align:right">${esc(r.label)}</div>
        <div class="tv body lining" data-v="${esc(r.value)}" style="font-size:44px;font-weight:700;color:#fff;text-align:left">${esc(r.value)}</div></div>`).join('');
    scene.innerHTML=`<div class="abs" style="left:0;top:0;width:1920px;height:1080px;display:flex;flex-direction:column;align-items:center;justify-content:center">
      ${S.title?`<div id="tt" class="sans" style="font-size:32px;font-weight:700;letter-spacing:.3em;color:var(--accent);margin-bottom:34px;opacity:0">${esc(S.title).toUpperCase()}</div>`:'<div id="tt"></div>'}
      <div style="width:1000px">
        <div id="th" style="display:grid;grid-template-columns:1fr 1fr;gap:80px;padding:0 0 20px;opacity:0">
          <div class="body" style="font-size:40px;font-weight:700;color:#fff;text-align:right">${esc(S.columns[0])}</div>
          <div class="body" style="font-size:40px;font-weight:700;color:#fff;text-align:left">${esc(S.columns[1])}</div></div>
        ${rows}</div>
      ${S.source?`<div id="src" class="sans" style="margin-top:40px;font-size:23px;letter-spacing:.16em;text-transform:uppercase;color:var(--soft);opacity:0">Source: ${esc(S.source)}</div>`:'<div id="src"></div>'}</div>`;
    parts.tt=document.getElementById('tt'); parts.th=document.getElementById('th'); parts.src=document.getElementById('src');
    parts.trs=[...document.querySelectorAll('.tr')]; parts.tvs=[...document.querySelectorAll('.tv')];
  }
  if(t==='dateline'){
    shade.style.background='linear-gradient(0deg,rgba(8,7,6,.8) 0%,rgba(8,7,6,.34) 42%,rgba(8,7,6,0) 100%)';
    const place=[...S.place].map(c=>`<span class="ch" style="opacity:0">${esc(c)}</span>`).join('');
    scene.innerHTML=`<div class="abs" style="left:132px;bottom:168px;width:1500px">
      <div id="place" class="sans ink" style="font-size:42px;font-weight:500;letter-spacing:.24em;white-space:nowrap">${place}</div>
      <div id="rule" style="height:2px;background:var(--accent);width:0;margin:26px 0 30px"></div>
      <div id="date" class="serif ink" style="font-size:72px;font-style:italic;font-weight:420;line-height:1">${esc(S.date)}</div>
      <div id="note" class="sans soft" style="font-size:28px;letter-spacing:.06em;margin-top:22px">${esc(S.note)}</div></div>`;
    parts.chars=[...document.querySelectorAll('#place .ch')]; parts.rule=document.getElementById('rule');
    parts.date=document.getElementById('date'); parts.note=document.getElementById('note');
    parts.ruleW=Math.min(640,Math.max(220,document.getElementById('place').scrollWidth*0.62));
  }
  if(t==='number'&&S.skin!=='box'){
    shade.style.background=S.ground?'linear-gradient(90deg,rgba(8,7,6,.74) 0%,rgba(8,7,6,.42) 60%,rgba(8,7,6,.22) 100%)':'none';
    scene.innerHTML=`<div class="abs" style="left:132px;top:0;height:1080px;display:flex;flex-direction:column;justify-content:center;width:1500px">
      <div id="unit" class="sans gold" style="font-size:40px;font-weight:600;letter-spacing:.2em;text-transform:uppercase;margin-bottom:6px">${esc(S.unit)}</div>
      <div id="val" class="serif ink lining" style="font-size:250px;line-height:.92;font-weight:460;letter-spacing:-.02em;white-space:nowrap">${S.text?esc(S.text):`${esc(S.prefix)}<span id="n">0</span>${esc(S.suffix)}`}</div>
      <div id="ctx" class="serif soft" style="font-size:52px;font-style:italic;line-height:1.15;margin-top:26px;max-width:1200px">${esc(S.context)}</div></div>
      <div id="src" class="abs sans" style="left:132px;bottom:92px;display:flex;align-items:center;gap:18px;color:var(--soft);font-size:23px;letter-spacing:.16em;text-transform:uppercase">
      <span style="display:inline-block;width:46px;height:1.5px;background:var(--soft)"></span>${S.source?'Source: '+esc(S.source):''}</div>`;
    parts.n=document.getElementById('n'); parts.unit=document.getElementById('unit'); parts.ctx=document.getElementById('ctx');
    parts.src=document.getElementById('src'); parts.val=document.getElementById('val');
    if(!S.source) parts.src.style.display='none';
    // a long figure (a range, a big number and its unit) shrinks until it fits the frame, measured at its final width
    if(parts.n) parts.n.textContent=fmt(S.value,S.decimals,S.group);
    for(let fs=250;fs>110&&parts.val.scrollWidth>1620;){fs-=10;parts.val.style.fontSize=fs+'px'}
  }
  if(t==='chart'&&S.ledger){
    // the ledger chart (look.docgfx.chart_skin "ledger", the DECLASSIFIED reference): a near-black ground ruled by hand,
    // a small red kicker, the big condensed line, the source top right; one row at a time — the label, a grey bar
    // growing, the figure landing at its end
    const n=S.bars.length, max=Math.max(...S.bars.map(b=>b.value)), rowH=Math.min(124,560/n), top=Math.round(600-rowH*n/2);
    // money reads like the reference: "$1.4bn" (a short unit sits on the figure), "49 %" (a word or % keeps a space)
    const U=(/^(bn|m|k|tn|mn)$/i.test(S.unit)?'':(/^[A-Za-z%]/.test(S.unit)?' ':''))+S.unit, x0=640, len=860;
    parts.U=U; parts.len=len; parts.top_v=max; parts.x0=x0; parts.P=S.prefix||'';
    const kick=S.headline?S.title:'', head=S.headline||S.title;
    let rows='';S.bars.forEach((b,i)=>{const y=top+i*rowH, hi=(S.highlight===i);
      rows+=`<div class="lr abs" data-i="${i}" style="left:150px;width:460px;top:${y}px;height:${rowH}px;display:flex;align-items:center;font:600 27px/1.1 'Ledger Cond','Doc Sans',sans-serif;letter-spacing:.11em;text-transform:uppercase;color:${hi?'#E2DDD3':'#AFA99F'};opacity:0">${esc(b.label)}</div>
      <div class="bar abs" data-i="${i}" style="left:${x0}px;top:${y+rowH/2-13}px;height:26px;width:0;background:${hi?'#E6E1D7':'#B4AEA4'}"></div>
      <div class="val abs lining" data-i="${i}" style="left:${x0}px;top:${y}px;height:${rowH}px;display:flex;align-items:center;font:700 60px/1 'Ledger Cond','Doc Sans',sans-serif;color:#F4EFE6;white-space:nowrap;opacity:0">0</div>`});
    scene.innerHTML=`<div id="kick" class="abs" style="left:150px;top:188px;font:600 27px/1 'Ledger Cond','Doc Sans',sans-serif;letter-spacing:.17em;text-transform:uppercase;color:#C8352C;opacity:0">${esc(kick)}</div>
      <div id="title" class="abs" style="left:150px;top:${kick?226:200}px;font:700 64px/1 'Ledger Cond','Doc Sans',sans-serif;letter-spacing:.03em;text-transform:uppercase;color:#F1ECE3;opacity:0">${esc(head)}</div>
      <div id="src" class="abs" style="right:150px;top:190px;max-width:460px;text-align:right;font:600 21px/1.25 'Ledger Cond','Doc Sans',sans-serif;letter-spacing:.06em;color:#8C857C;opacity:0">${S.source?'SOURCE: '+esc(S.source):''}</div>
      ${rows}`;
    parts.bars=[...document.querySelectorAll('.bar')]; parts.vals=[...document.querySelectorAll('.val')];
    parts.lrs=[...document.querySelectorAll('.lr')]; parts.title=document.getElementById('title');
    parts.kick=document.getElementById('kick'); parts.src=document.getElementById('src');
    parts.dec=Math.max(...S.bars.map(b=>(String(b.value).split('.')[1]||'').length));
  }
  if(t==='chart'&&!S.ledger){
    const n=S.bars.length, max=Math.max(...S.bars.map(b=>b.value)), areaH=560, rowH=Math.min(n<=3?170:128,areaH/n);
    const top=Math.round(560-rowH*n/2), U=(/^[A-Za-z]/.test(S.unit)?' ':'')+S.unit, big=n<=3;
    parts.U=U;
    const nice=(()=>{const raw=max/4, p=Math.pow(10,Math.floor(Math.log10(raw))), m=raw/p;const st=(m<=1?1:m<=2?2:m<=2.5?2.5:m<=5?5:10)*p;return st})();
    const top_v=Math.ceil(max/nice)*nice, x0=620, len=(big?960:1080);
    let grid='';for(let v=0;v<=top_v+1e-9;v+=nice){const x=x0+len*v/top_v;
      grid+=`<div class="gl abs" style="left:${x}px;top:${top-24}px;height:${rowH*n+30}px;border-left:1.5px ${v?'dashed':'solid'} ${S.paper?`rgba(38,33,28,${v?'.16':'.45'})`:`rgba(243,238,228,${v?'.12':'.38'})`}"></div>
      <div class="gl abs sans" style="left:${x-90}px;width:180px;text-align:center;top:${top+rowH*n+18}px;font-size:26px;color:${S.paper?'#857B6F':'#A8A39A'};letter-spacing:.04em">${fmt(v,v%1?1:0)}${v+nice>top_v+1e-9?esc(U):''}</div>`}
    let rows='';S.bars.forEach((b,i)=>{const y=top+i*rowH, bh=Math.round(rowH*(big?.56:.5)), hi=(S.highlight===i);
      const col=b.color||(hi?(S.paper?'#B8472F':S.accent):(S.paper?'#8E857A':'#77797B'));
      rows+=`<div class="abs serif" style="left:110px;width:480px;top:${y}px;height:${rowH}px;display:flex;align-items:center;justify-content:flex-end;text-align:right;line-height:1.05;font-size:${big?50:40}px;color:${S.paper?'#231E19':S.ink};font-weight:${hi?600:450}">${esc(b.label)}</div>
      <div class="bar abs" data-i="${i}" style="left:${x0}px;top:${y+(rowH-bh)/2}px;height:${bh}px;width:0;background:linear-gradient(180deg,${col} 0%,${col} 100%);box-shadow:inset 0 1px 0 rgba(255,255,255,.18)"></div>
      <div class="val abs sans lining" data-i="${i}" style="left:${x0}px;top:${y}px;height:${rowH}px;display:flex;align-items:center;font-size:${big?50:38}px;font-weight:700;color:${S.paper?(hi?'#B8472F':'#3A332C'):(hi?S.accent:S.ink)};white-space:nowrap">0</div>`});
    scene.innerHTML=`<div class="abs" style="left:150px;top:118px">
       <div id="title" class="sans" style="font-size:54px;font-weight:700;font-style:italic;letter-spacing:.03em;text-transform:uppercase;color:${S.paper?'#231E19':S.ink}">${esc(S.title)}</div>
       <div id="trule" style="height:2px;background:${S.paper?'#B8472F':S.accent};width:0;margin-top:18px"></div></div>
       ${grid}${rows}
       <div id="src" class="abs sans" style="left:150px;bottom:74px;font-size:23px;letter-spacing:.16em;text-transform:uppercase;color:${S.paper?'#857B6F':'#A8A39A'}">${S.source?'Source: '+esc(S.source):''}</div>`;
    parts.bars=[...document.querySelectorAll('.bar')]; parts.vals=[...document.querySelectorAll('.val')];
    parts.grid=[...document.querySelectorAll('.gl')]; parts.title=document.getElementById('title');
    parts.trule=document.getElementById('trule'); parts.src=document.getElementById('src'); parts.len=len; parts.top_v=top_v;
    parts.dec=Math.max(...S.bars.map(b=>(String(b.value).split('.')[1]||'').length));
  }
  if(t==='quote'){
    shade.style.background='linear-gradient(90deg,rgba(8,7,6,.76) 0%,rgba(8,7,6,.48) 60%,rgba(8,7,6,.3) 100%)';
    const words=S.quote.split(/\s+/).map(w=>`<span class="qw" style="opacity:0">${esc(w)} </span>`).join('');
    scene.innerHTML=`<div id="mark" class="abs serif gold" style="left:112px;top:118px;font-size:300px;line-height:1;opacity:0">“</div>
      <div class="abs" style="left:172px;top:300px;width:1380px">
      <div class="serif ink" style="font-size:${S.quote.length<=24?128:S.quote.length<=60?92:64}px;font-style:italic;line-height:1.14;font-weight:440">${words}</div>
      <div id="who" style="margin-top:48px;display:flex;align-items:center;gap:22px;opacity:0">
        <span style="display:inline-block;width:64px;height:2px;background:var(--accent)"></span>
        <span class="sans ink" style="font-size:30px;font-weight:600;letter-spacing:.18em;text-transform:uppercase">${esc(S.who)}</span>
        <span class="serif soft" style="font-size:32px;font-style:italic">${esc([S.role,S.year].filter(Boolean).join(', '))}</span></div></div>`;
    parts.words=[...document.querySelectorAll('.qw')]; parts.mark=document.getElementById('mark'); parts.who=document.getElementById('who');
  }
  if(t==='timeline'){
    const n=S.events.length, gap=Math.max(470,Math.min(640,1500/(n-1||1))), x0=260, y=610;
    parts.world=x0+gap*(n-1)+Math.min(gap-70,520)+150; parts.gap=gap; parts.x0=x0;
    let ev='';S.events.forEach((e,i)=>{const x=x0+i*gap;
      ev+=`<div class="ev abs" data-i="${i}" style="left:${x}px;top:0;width:0">
        <div class="dot abs" style="left:-9px;top:${y-9}px;width:18px;height:18px;border-radius:50%;background:var(--accent);transform:scale(0)"></div>
        <div class="dt abs sans ink lining" style="left:-2px;top:${y-118}px;font-size:50px;font-weight:600;letter-spacing:.06em;white-space:nowrap;opacity:0">${esc(e.date)}</div>
        <div class="lb abs serif soft" style="left:-2px;top:${y+44}px;width:${Math.min(gap-70,520)}px;font-size:42px;line-height:1.18;opacity:0">${esc(e.label)}</div></div>`});
    scene.innerHTML=`<div id="title" class="abs sans gold" style="left:132px;top:120px;font-size:34px;font-weight:600;letter-spacing:.24em;text-transform:uppercase;z-index:3">${esc(S.title)}</div>
      <div id="world" class="abs" style="left:0;top:0;height:1080px;width:${parts.world}px">
      <div id="track" class="abs" style="left:${x0-120}px;top:${y-1}px;height:2px;width:0;background:${S.paper?'rgba(36,29,21,.42)':'rgba(243,238,228,.34)'}"></div>${ev}</div>`;
    parts.evs=[...document.querySelectorAll('.ev')]; parts.track=document.getElementById('track');
    parts.worldEl=document.getElementById('world'); parts.title=document.getElementById('title'); parts.y=y;
  }
  if(S.paper) shade.style.background='none';   // a paper sheet needs no darkening behind its ink
}

window.renderFrame=function(t){
  const out=1-eio3(seg(t,OUT,D));           // words leave in the last half second; the picture stays
  const push=S.paper?1+0.022*seg(t,0,D):1.0+0.055*eio3(seg(t,0,D));
  ground.style.transform=`scale(${push})`;
  const g=document.getElementById('grain'); const k=Math.floor(t*15); g.style.backgroundPosition=`${(k*197)%512}px ${(k*331)%512}px`;
  const ty=S.type;
  if(ty==='pivot'){
    parts.rule.style.width=(96*eo5(seg(t,.15,.85)))+'px'; parts.rule.style.opacity=out;
    parts.lines.forEach((l,i)=>{const p=eo5(seg(t,.3+i*.17,1.25+i*.17));l.style.transform=`translateY(${(1-p)*105}%)`;l.style.opacity=out});
  }
  if(ty==='question'){
    const p=eio3(seg(t,.2,.85)); parts.box.style.clipPath=`inset(0 ${(1-p)*100}% 0 0)`; parts.box.style.opacity=out;
    if(parts.rule){parts.rule.style.width=(96*eo5(seg(t,.1,.7)))+'px'; parts.rule.style.opacity=out}
  }
  if(ty==='card'){
    const p=eo5(seg(t,.12,.75)); parts.card.style.opacity=p*out; parts.card.style.transform=`translateY(${(1-p)*28}px) scale(${.965+.035*p})`;
    parts.hl.forEach((h,i)=>{h.style.backgroundSize=`${100*eo3(seg(t,.95+i*.45,1.55+i*.45))}% 100%`});
  }
  if(ty==='step'){
    const pk=eo3(seg(t,.05,.5)); parts.kick.style.opacity=pk*out;
    const pt=eo5(seg(t,.15,.7)); parts.ttl.style.opacity=pt*out; parts.ttl.style.transform=`translateY(${(1-pt)*18}px)`;
    const pp=eo5(seg(t,.3,.95)); parts.pic.style.opacity=pp*out; parts.pic.style.transform=`scale(${.9+.1*pp+.03*eio3(seg(t,.95,D))})`;
    parts.note.style.opacity=eo3(seg(t,.8,1.4))*out;
  }
  if(ty==='social'){
    const unf=S.action==='unfollow', clicks=S.mutual?[1.05,1.75]:[1.05];
    parts.cards.forEach((c,i)=>{const p=eo5(seg(t,.05+i*.12,.6+i*.12));c.style.opacity=p*out;c.style.transform=`translateY(${(1-p)*40}px)`});
    // the tie between the two: drawn in, then (unfollow) snapped apart after the last click
    const tie=eo5(seg(t,.35,.85)), last=clicks[clicks.length-1]+.25, cut=unf?eio3(seg(t,last,last+.6)):0, join=unf?1:eo5(seg(t,last,last+.5));
    const reach=60*(unf?tie*(1-cut):join);
    parts.tieL.setAttribute('x2',900+reach); parts.tieR.setAttribute('x2',1020-reach);
    parts.tieL.style.opacity=parts.tieR.style.opacity=out*(unf?1:join);
    const hs=unf?eo5(seg(t,.55,.95)):eo5(seg(t,last+.1,last+.6)); const pop=1+.18*Math.sin(Math.PI*seg(t,unf?.55:last+.1,unf?.95:last+.6));
    parts.heart.setAttribute('transform',`translate(960 507) scale(${1.15*hs*pop})`);
    const split=unf?eo3(seg(t,last,last+.7)):0;
    parts.hl.setAttribute('transform',`translate(${-34*split} ${22*split}) rotate(${-24*split})`);
    parts.hr.setAttribute('transform',`translate(${34*split} ${22*split}) rotate(${24*split})`);
    parts.heart.style.opacity=out*(1-.85*seg(t,last+.5,last+1.2));
    // the cursor travels to each button and clicks it
    const pts=[[1500,980]].concat(parts.btnXY.slice(0,clicks.length)); let cx=pts[0][0], cy=pts[0][1];
    clicks.forEach((c,i)=>{const p=eio3(seg(t,c-.55,c-.05)); cx=cx+(pts[i+1][0]-cx)*p; cy=cy+(pts[i+1][1]-cy)*p});
    const press=clicks.some(c=>t>=c&&t<c+.12)?.9:1;
    parts.cursor.setAttribute('transform',`translate(${cx} ${cy}) scale(${press})`);
    parts.cursor.style.opacity=eo3(seg(t,.45,.7))*(1-seg(t,last+.3,last+.7))*out;
    const cur=clicks.filter(c=>t>=c).pop();
    if(cur!==undefined){const k=seg(t,cur,cur+.45);parts.ripple.setAttribute('cx',cx);parts.ripple.setAttribute('cy',cy);
      parts.ripple.setAttribute('r',8+46*eo3(k));parts.ripple.style.opacity=(1-k)*out}
    parts.btns.forEach((b,i)=>{const c=clicks[i]; if(c===undefined) return; const done=t>=c;
      const now=unf?!done:done;             // "Following" while they still follow each other
      b.textContent=now?'Following':'Follow'; b.style.background=now?'#EFEFEF':'#0095F6'; b.style.color=now?'#121212':'#FFFFFF';
      const k=seg(t,c,c+.3); b.style.transform=`scale(${1+.1*Math.sin(Math.PI*k)})`});
    const pn=eo5(seg(t,last+.35,last+1.0)); parts.note.style.opacity=pn*out; parts.note.style.transform=`translateY(${(1-pn)*16}px)`;
  }
  if(ty==='chapter'&&S.layout==='poster'){
    // a white flash and the framed artwork snapping in from a little larger (overshoot, then still), the place
    // dropping in over it, the tab sliding out from under the frame's corner; the ruler drifts all the while; out:
    // a fast push-in through the frame into the cut
    const back=x=>{const c1=1.5,c3=c1+1;return 1+c3*Math.pow(x-1,3)+c1*Math.pow(x-1,2)};
    const pin=seg(t,0,.42), o=eio3(seg(t,D-.28,D));
    parts.pfl.style.opacity=(.55*(1-eo3(seg(t,0,.16))))+'';
    const s=(1.16-.16*back(pin))*(1+.025*eSine(seg(t,.42,D-.28)))*(1+.5*o*o);
    parts.pf.style.transform=`rotate(${-1.9+1.2*eSine(seg(t,0,D))}deg) translateY(${(10-18*eSine(seg(t,0,D))).toFixed(2)}px) scale(${s})`;
    parts.pf.style.opacity=Math.min(1,seg(t,0,.1)*1.6)*(1-o);
    const k=eo3(seg(t,.18,.5)); parts.pk.style.opacity=k*(1-o); parts.pk.style.transform=`translateY(${(1-k)*-26}px)`;
    const tb=eo3(seg(t,.38,.72)); parts.pt.style.clipPath=`inset(0 ${((1-tb)*100).toFixed(1)}% 0 0)`;
    parts.rul.style.transform=`translateX(${(-20-34*t).toFixed(2)}px)`; parts.tk.style.transform=`translateX(${(-(14*t)%20).toFixed(2)}px)`;
    ground.style.transform=`scale(${1.08+.05*eSine(seg(t,0,D))+.25*o*o})`;
  }
  if(ty==='chapter'&&S.layout==='neon'){
    // in: a one-frame colour flash, the photo snapping in a little large and settling at -4 degrees, the number typed
    // letter by letter, the brush stroke wiping across, the name after it; held: the dots fall, the photo pushes in;
    // out: the title and frame tear into green glitch slices in the last third of a second, then the cut
    const rr=parts.rr, neon=parts.neon, gs=Math.max(.5,D-.42), ge=D-.1;   // the last frames clean: a card the timeline holds freezes on its last frame
    parts.nfl.style.opacity=(.92*(1-eo3(seg(t,0,.14))))+'';
    const back=x=>{const c1=1.7,c3=c1+1;return 1+c3*Math.pow(x-1,3)+c1*Math.pow(x-1,2)};
    const pin=seg(t,.04,.46), s=(1.14-.14*back(pin))*(1+.045*eSine(seg(t,.46,D)));
    parts.np.style.transform=`rotate(${(-4+.8*eSine(seg(t,0,D))).toFixed(3)}deg) scale(${s.toFixed(4)})`;
    parts.np.style.opacity=Math.min(1,seg(t,.04,.14)*1.4)+'';
    const word=String(S.kicker||'').toUpperCase(), n=Math.round(word.length*seg(t,.1,.62));
    parts.nk.textContent=word.slice(0,n)+(t<.7&&Math.floor(t*12)%2===0?'_':'');
    const bw=eo3(seg(t,.42,.74)); parts.nb.style.clipPath=`inset(-30px ${((1-bw)*100).toFixed(1)}% -30px -30px)`;
    const tw=eo3(seg(t,.56,.92)); parts.nt.style.clipPath=`inset(-20px ${((1-tw)*100).toFixed(1)}% -20px -20px)`;
    parts.cd.forEach((c,i)=>{c.style.opacity=(.42*seg(t,.2+i*.08,.5+i*.08))+''; c.style.transform=`translateY(${(-18*t).toFixed(2)}px)`});
    const cx=parts.mx.getContext('2d'); cx.clearRect(0,0,1920,1080);
    for(let i=0;i<96;i++){const x=10+i*20, sp=70+rr(i+200)*260, len=6+Math.floor(rr(i+300)*14), y0=rr(i+400)*1300;
      for(let k=0;k<len;k++){const y=((y0+sp*t-k*18)%1300+1300)%1300-110; const a=(1-k/len)*(.16+.5*rr(i+k+500));
        cx.fillStyle=k===0?`rgba(210,255,200,${(a*1.2).toFixed(3)})`:`rgba(57,255,20,${a.toFixed(3)})`; cx.fillRect(x,y,3,3)}}
    // the glitch out: slices of the frame shoved sideways, a green block over the title, every other frame
    if(t>=gs&&t<ge){const f=Math.floor(t*30), on=f%2===0; let g='';
      for(let k=0;k<5;k++){const y=Math.floor(rr(f*7+k)*1000), hh=14+Math.floor(rr(f*5+k+9)*70);
        g+=`<div class="abs" style="left:${Math.floor((rr(f+k*3)-.5)*160)}px;top:${y}px;width:1920px;height:${hh}px;background:${k%2?neon:'rgba(0,0,0,.8)'};opacity:${on?.85:.45};mix-blend-mode:${k%2?'screen':'normal'}"></div>`}
      g+=`<div class="abs" style="left:${560+Math.floor(rr(f+77)*300)}px;top:${72+Math.floor(rr(f+31)*40)}px;width:${300+Math.floor(rr(f+5)*500)}px;height:${46+Math.floor(rr(f+6)*40)}px;background:${neon}"></div>`;
      parts.ngl.innerHTML=g; parts.nk.style.transform=`translateX(${Math.floor((rr(f+11)-.5)*60)}px)`;
      parts.np.style.transform+=` translateX(${Math.floor((rr(f+13)-.5)*40)}px)`}
    else{parts.ngl.innerHTML=''; parts.nk.style.transform='none'}
  }
  if(ty==='chapter'&&S.layout!=='boxes'&&S.layout!=='ribbon'&&S.layout!=='wall'&&S.layout!=='poster'&&S.layout!=='neon'){
    // soft: the card breathes up out of black over most of a second and settles, the picture behind it pushing in
    // slowly; the title rises on a long ease in-out and sharpens from a slight blur; the rules open unhurried
    const fin=eio3(seg(t,0,.8)), fout=1-eio3(seg(t,D-.7,D));
    document.getElementById('cam').style.opacity=Math.min(fin,fout);
    ground.style.transform=`scale(${1.04+0.05*eSine(seg(t,0,D))})`;
    if(parts.ep&&S.episode){const pe=eio3(seg(t,.15,1.4));parts.ep.style.opacity=pe*out;parts.ep.style.transform=`translateY(${(1-pe)*18}px) scale(${.985+.015*pe})`;
      parts.ep.style.filter=`blur(${(1-pe)*6}px)`}
    const k0=S.episode?.9:.25;
    parts.kick.style.opacity=eio3(seg(t,k0,k0+.7))*out;
    const rw=150*eio3(seg(t,k0+.1,k0+1.0)); parts.rl.style.width=rw+'px'; parts.rr.style.width=rw+'px';
    parts.rl.style.opacity=parts.rr.style.opacity=out;
    // the title rises ONCE (0.8 s), sharpening as it lands; the ghosts sit on the landed title, so the chroma split
    // snaps at the landing — shown earlier, on the final position, they read as a second entrance
    const lastLine=parts.lines.length-1, land=k0+.95+lastLine*.12;
    parts.lines.forEach((l,i)=>{const p=eio3(seg(t,k0+.15+i*.12,k0+.95+i*.12));l.style.transform=`translateY(${(1-p)*104}%)`;l.style.opacity=out;
      l.style.filter=`blur(${(1-p)*5}px)`});
    if(S.vhs&&parts.gr){const g=(1-eio3(seg(t,land-.1,land+.3)))*seg(t,land-.1,land-.02);
      parts.gr.style.transform=`translate(${-6*g}px,0)`; parts.gc.style.transform=`translate(${6*g}px,0)`;
      parts.gr.style.opacity=parts.gc.style.opacity=g>0.02?.4*g*out:0}
  }
  if(ty==='wheel'){
    const k=eo3(seg(t,0,.4)); parts.wsvg.style.transform=`scale(${(.86+.14*k).toFixed(3)})`; parts.wsvg.style.opacity=k*out;
    parts.ws.forEach((g,i)=>{g.style.opacity=t>=.1+i*.05?1:0});
    const fi=Math.max(0,Math.min(7,S.focus|0)), from=(fi+5)%8, p=eio3(seg(t,.6,1.4)), ang=(-90+(from+(((fi-from+8)%8))*p)*45);
    const R=parts.R, r0=parts.r0, a0=(ang-22.5)*Math.PI/180, a1=(ang+22.5)*Math.PI/180, P=(r,a)=>`${(960+r*Math.cos(a)).toFixed(1)} ${(540+r*Math.sin(a)).toFixed(1)}`;
    parts.sel.innerHTML=t>=.55?`<path d="M ${P(r0+6,a0)} L ${P(R+14,a0)} A ${R+14} ${R+14} 0 0 1 ${P(R+14,a1)} L ${P(r0+6,a1)} A ${r0+6} ${r0+6} 0 0 0 ${P(r0+6,a0)} Z" fill="rgba(198,244,50,.28)" stroke="#C6F432" stroke-width="5"/>`:'';
    const c=eo3(seg(t,1.3,1.7)); parts.wctr.style.opacity=c*out;
    parts.wbf.forEach((b,i)=>{b.style.width=(100*(+b.dataset.v)*eio3(seg(t,1.5+i*.12,2.2+i*.12))).toFixed(1)+'%'});
  }
  if(ty==='inventory'){
    parts.ivh.style.opacity=eo3(seg(t,0,.35))*out;
    parts.iv.forEach((c,i)=>{const k=eo3(seg(t,.1+i*.035,.35+i*.035)); c.style.opacity=k*out; c.style.transform=`scale(${(.9+.1*k).toFixed(3)})`});
    const b=seg(t,1.0,1.25); parts.ivb.style.opacity=(b>0?1:0)*out; parts.ivb.style.transform=`scale(${(1.25-.25*eo3(b)).toFixed(3)})`;
    const d=eo3(seg(t,1.3,1.8)); parts.ivd.style.opacity=d*out; parts.ivd.style.transform=`translateY(${((1-d)*16).toFixed(1)}px)`;
  }
  if(ty==='minimap'){
    const k=eo3(seg(t,0,.45)); parts.mmw.style.opacity=k*out; parts.mmw.style.transform=`scale(${(.94+.06*k).toFixed(3)})`;
    const b=seg(t,.35,.6); parts.mmb.style.opacity=(b>0?1:0)*out; parts.mmb.style.transform=`scale(${(1.06-.06*eo3(b)).toFixed(3)})`;
    if(parts.mmt.style) parts.mmt.style.opacity=eo3(seg(t,.45,.8))*out;
    const r=eio3(seg(t,.6,1.8)); parts.mmr.style.strokeDashoffset=parts.mmL*(1-r);
    const pt=parts.mmr.getPointAtLength(parts.mmL*.35*eio3(seg(t,1.8,D))); parts.mma.setAttribute('transform',`translate(${pt.x.toFixed(1)} ${pt.y.toFixed(1)})`);
    parts.mml.style.opacity=eo3(seg(t,1.0,1.5))*out;
  }
  if(ty==='stats'){
    parts.sb.forEach((b,i)=>{const k=eo3(seg(t,.15+i*.15,.5+i*.15)); b.style.opacity=k*out; b.style.transform=`translateX(${((1-k)*-30).toFixed(1)}px)`;
      const f=eio3(seg(t,.4+i*.15,1.4+i*.15)); parts.sbf[i].style.width=(clamp((parts.bars[i].value||0)/100)*100*f).toFixed(2)+'%'});
    parts.sbl.forEach((l,i)=>{l.style.opacity=eo3(seg(t,.35+i*.15,.7+i*.15))*out});
    if(parts.sbk){const k=seg(t,1.5,1.8); parts.sbk.style.opacity=(k>0?1:0)*out}
    if(parts.sbt){const k=eo3(seg(t,1.7,2.2)); parts.sbt.style.opacity=k*out; parts.sbt.style.transform=`translateY(${((1-k)*24).toFixed(1)}px)`}
  }
  if(ty==='chat'){
    parts.clive.style.opacity=eo3(seg(t,0,.3))*out;
    const n=parts.cm.length, step=Math.max(.28,Math.min(.6,(D-1.2)/Math.max(1,n))), H=740;
    let shown=0; parts.cm.forEach((c,i)=>{if(t>=.3+i*step) shown=i+1});
    const bottom=shown?parts.cy[shown-1]+parts.cm[shown-1].offsetHeight:0, off=Math.max(0,bottom-H+20);
    parts.cm.forEach((c,i)=>{const k=eo3(seg(t,.3+i*step,.3+i*step+.25)); c.style.opacity=(t>=.3+i*step?k:0)*out;
      c.style.top=(parts.cy[i]-off+(1-k)*18).toFixed(1)+'px'});
  }
  if(ty==='zoommark'){
    ground.style.transform='none';
    const t1=S.t1, t2=S.t2, a=clamp((t-t1)/(t2-t1)), e=a*a*(3-2*a);
    const z=(1+.03*Math.min(t,t1)/t1)*(1+(S.zt-1)*e)*(1+.015*Math.max(0,t-t2)/Math.max(.5,D-t2));
    const fx=960+(S.cx-960)*e, fy=540+(S.cy-540)*e;
    let tx=960-fx*z, ty_=540-fy*z; tx=Math.min(0,Math.max(1920-1920*z,tx)); ty_=Math.min(0,Math.max(1080-1080*z,ty_));
    parts.zc.style.transform=`translate(${tx.toFixed(2)}px,${ty_.toFixed(2)}px) scale(${z.toFixed(5)})`;
    const b=seg(t,S.tb,S.tb+.22); parts.zr.style.opacity=b>0?1:0;
    parts.zr.style.transform=`scale(${(1.35-.35*eo3(b)).toFixed(3)})`;
  }
  if(ty==='phone'){
    // the phone swings in from the right and settles tilted; the app fills in top to bottom; the scan sweeps twice
    const p=eo3(seg(t,0,.65)), fl=eSine(seg(t,.65,D));
    parts.ph.style.transform=`translate(${(560*(1-p)).toFixed(1)}px,${(14*fl).toFixed(1)}px) rotateY(${(-14-30*(1-p)).toFixed(2)}deg) rotateZ(${(2.2+3*(1-p)).toFixed(2)}deg)`;
    parts.ph.style.opacity=clamp(p*2)*out;
    const h=eo3(seg(t,.5,.85)); parts.hd.style.opacity=h; parts.hd.style.transform=`translateY(${((1-h)*14).toFixed(1)}px)`;
    const pc=eo3(seg(t,.7,1.05)); parts.pic.style.opacity=pc;
    const sw=seg(t,.9,2.1); parts.scan.setAttribute('y',(245*((sw*2)%1)).toFixed(1)); parts.scan.style.opacity=S.layout==='map'?0:(sw>0&&sw<1?.85:0);
    const mr=document.getElementById('mroute'); if(mr){const L=mr.getTotalLength(); mr.style.strokeDasharray=L; mr.style.strokeDashoffset=L*(1-eio3(seg(t,.9,2.0)))}
    const b=seg(t,2.1,2.35); parts.badge.style.opacity=b>0?1:0; parts.badge.style.transform=`translateX(-50%) scale(${(b<1?.6+.5*eo3(b):1.1-.1*eo3(seg(t,2.35,2.5))).toFixed(3)})`;
    parts.rows.forEach((r,i)=>{const k=eo3(seg(t,1.1+i*.22,1.45+i*.22)); r.style.opacity=k; r.style.transform=`translateX(${((1-k)*30).toFixed(1)}px)`;
      parts.lvi[i].forEach((d,j)=>{d.style.opacity=t>=1.6+i*.22+j*.12?1:.25})});
  }
  if(ty==='chapter'&&S.layout==='wall'){
    ground.style.transform='none';
    const fin=eo3(seg(t,0,.35)); parts.cells.forEach((c,i)=>{const isLit=parts.lit.indexOf(i), k=isLit>=0?eo3(seg(t,.35+isLit*.16,.6+isLit*.16)):0;
      c.style.opacity=fin*clamp(.35+(i%7)*.09+seg(t,0,.5));
      c.style.filter=isLit>=0&&k>0?`grayscale(${1-k}) brightness(${.55+.45*k})`:'grayscale(1) brightness(.55)';
      c.style.borderColor=isLit>=0&&k>0?`rgba(235,245,225,${(.1+.8*k).toFixed(2)})`:'rgba(255,255,255,.10)';
      c.style.transform=`scale(${(1+.1*k).toFixed(3)})`; c.style.zIndex=isLit>=0?2:1});
    parts.lines.forEach((l,i)=>{l.style.strokeDashoffset=(+l.dataset.L)*(1-eio3(seg(t,.7+i*.15,1.4+i*.15)))});
    const pt=eo3(seg(t,.4,.95)), z=eio3(seg(t,D-.75,D));
    parts.wk.style.opacity=pt*(1-z); parts.wt.style.opacity=pt*(1-z); parts.wt.style.transform=`translateY(${((1-pt)*30).toFixed(1)}px)`;
    const [fx,fy]=parts.focus; parts.wall.style.transformOrigin=`${fx}px ${fy}px`;
    parts.wall.style.transform=`scale(${(1+.04*eSine(seg(t,0,D))+5*z*z).toFixed(4)})`;
  }
  if(ty==='wanted'){
    parts.st.forEach((s,i)=>{const k=seg(t,.15+i*.09,.4+i*.09), sc=k<1?eo3(k)*1.15:1.15-.15*eo3(seg(t,.4+i*.09,.55+i*.09));
      s.style.opacity=k>0?1:0; s.setAttribute('transform',s.getAttribute('transform').replace(/ scale\([^)]*\)/,'')+` scale(${sc.toFixed(3)})`)});
    parts.ic.forEach((s,i)=>{const k=seg(t,.75+i*.1,1.0+i*.1), sc=k<1?eo3(k)*1.12:1.12-.12*eo3(seg(t,1.0+i*.1,1.15+i*.1));
      s.style.opacity=(k>0?1:0)*out; s.setAttribute('transform',s.getAttribute('transform').replace(/ scale\([^)]*\)/,'')+` scale(${sc.toFixed(3)})`)});
    const b=seg(t,1.45,1.75); parts.brk.style.opacity=(b>0?1:0)*out; parts.brk.style.transformOrigin=`${1060+(S.focus||0)*134}px 470px`;
    parts.brk.style.transform=`scale(${(1.5-.5*eo3(b)).toFixed(3)})`;
    const l=eo3(seg(t,1.6,2.1)); parts.wlab.style.opacity=l*out; parts.wlab.style.transform=`translateX(${((1-l)*40).toFixed(1)}px)`;
    parts.wsub.style.opacity=eo3(seg(t,1.9,2.4))*out;
    parts.st.forEach(s=>{s.style.opacity=(+s.style.opacity)*out});
  }
  if(ty==='price'){
    ground.style.transform='none';
    const a=eo3(seg(t,.05,.6)); parts.arw.setAttribute('transform',`translate(${(-260*(1-a)).toFixed(1)} ${(120*(1-a)).toFixed(1)}) rotate(${(-70*(1-a)).toFixed(2)} -20 1000)`);
    parts.pg.style.opacity=eo3(seg(t,.3,.75));
    const m=eo3(seg(t,.35,1.15)); parts.obj.style.transform=`translateY(${(-360*(1-m)).toFixed(1)}px)`; parts.obj.style.opacity=clamp(m*1.6);
    parts.obj.style.filter=`blur(${(14*(1-m)).toFixed(2)}px) drop-shadow(0 26px 22px rgba(0,0,0,${(.22*m).toFixed(3)}))`;
    parts.dlr.setAttribute('width',(1920*eio3(seg(t,.5,1.45))).toFixed(1));
    const p=eo3(seg(t,.65,1.05)); parts.pill.style.transform=`translateY(${(-220*(1-p)).toFixed(1)}px)`;
    const n=parts.chs.length; parts.chs.forEach((c,i)=>{c.style.visibility=t>=.9+.6*i/Math.max(1,n)?'visible':'hidden'});
  }
  if(ty==='chapter'&&S.layout==='ribbon'){
    // the gold box wipes open from the left; the strip opens from its middle; the name is typed; the pen line runs
    ground.style.transform=`scale(${1.0+0.03*eSine(seg(t,0,D))})`;
    const w=eio3(seg(t,.05,.6)); parts.cbox.style.clipPath=`inset(-20px ${((1-w)*100).toFixed(2)}% -20px -20px)`;
    const o=eio3(seg(t,.3,1.05)); parts.strip.style.transform=`scaleX(${(.04+.96*o).toFixed(4)})`; parts.strip.style.opacity=t>=.3?1:0;
    const n=parts.chs.length, t1=1.05, t2=Math.max(t1+.5,Math.min(D-1.2,t1+Math.max(.9,n*.045)));
    parts.chs.forEach((c,i)=>{c.style.visibility=t>=t1+(t2-t1)*i/n?'visible':'hidden'});
    parts.pp.style.strokeDashoffset=parts.penL*(1-eo3(seg(t,t2,t2+.6)));
  }
  if(ty==='typed'){
    // the line types in over the first ~55% of the scene (never faster than 26 letters a second), the cursor blinks
    const n=parts.chs.length, t1=.35, t2=Math.max(t1+.6,Math.min(D*.58,t1+n/26));
    let k=0; parts.chs.forEach((c,i)=>{const on=t>=t1+(t2-t1)*i/Math.max(1,n); c.style.visibility=on?'visible':'hidden'; if(on)k=i+1});
    const tx=document.getElementById('tx'); tx.insertBefore(parts.cur,parts.chs[k]||null);   // the cursor follows the last letter
    parts.cur.style.opacity=(t<t2||Math.floor(t*2.2)%2===0)?out:0;
    document.getElementById('tx').style.opacity=out;
  }
  if(ty==='opener'||ty==='yearmark'){
    ground.style.transform=`scale(${1.0+0.02*eSine(seg(t,0,D))})`;
    const p=eio3(seg(t,.15,1.7)), F=Math.round(S.from||S.year-7), cur=F+(Math.round(S.year)-F)*p;
    parts.years.forEach(e=>{const y=+e.dataset.y, x=960+(y-cur)*270, on=y===Math.round(S.year)?eo3(seg(t,1.6,1.95)):0;
      e.style.left=(x-110)+'px'; e.style.color=on>.5?'#111111':'#6a6a6a'; e.style.fontWeight=on>.5?800:500;
      e.style.fontSize=(36+10*on)+'px'; e.style.opacity=clamp(1-Math.abs(x-960)/1100)});
    parts.mk.style.transform=`translate(-50%,-50%) rotate(45deg) scale(${eo3(seg(t,0,.35))})`;
    const a=seg(t,1.8,2.2), s=a<1?eo3(a)*1.08:1.08-.08*eo3(seg(t,2.2,2.45));
    parts.pic.style.transform=`translateX(-50%) scale(${s})`; parts.pic.style.opacity=a>0?1:0;
    const b=seg(t,2.2,2.55), sl=b<1?eo3(b)*1.06:1.06-.06*eo3(seg(t,2.55,2.75));
    parts.lab.style.transform=`translateX(-50%) scale(${sl})`; parts.lab.style.opacity=b>0?1:0;
  }
  if(ty==='number'&&S.skin==='box'){
    const b=eo3(seg(t,.1,.35)); parts.nb.style.opacity=out; parts.nb.style.clipPath=`inset(${((1-b)*50).toFixed(2)}% 0 ${((1-b)*50).toFixed(2)}% 0)`;
    const v=eo3(seg(t,.3,.85)); parts.nv.style.transform=`translateY(${((1-v)*100).toFixed(2)}%)`;
    parts.nu.style.opacity=eo3(seg(t,1.4,1.9))*out;
  }
  if(ty==='chapter'&&S.layout==='boxes'){
    // the paper rips open in half a second (the pieces fly off their own sides), then the boxes slide in; they slide
    // back out in the last third of a second, the dish pushing in slowly under them the whole time
    ground.style.transform=`scale(${1.0+0.06*eSine(seg(t,0,D))})`;
    const op=eio3(seg(t,.05,.55));
    parts.pl.style.transform=`translate(${-1300*op}px,${50*op}px) rotate(${-8*op}deg)`;
    parts.pr.style.transform=`translate(${1300*op}px,${-40*op}px) rotate(${7*op}deg)`;
    parts.pl.style.display=parts.pr.style.display=op>=1?'none':'block';
    const a=eo3(seg(t,.45,.85)), b=eo3(seg(t,.58,.98)), o=eio3(seg(t,D-.34,D));
    parts.bn.style.transform=`translateX(${-(1-a)*112-o*112}%)`;
    parts.bt.style.transform=`translateX(${(1-b)*112+o*112}%)`;
  }
  if(ty==='chapter'&&S.layout==='countdown'){
    // the hollow number settles from a little larger as the card comes up; the rule runs out under the name
    if(parts.num){const pn=eio3(seg(t,0,1.1)); parts.num.style.opacity=pn*out;
      parts.num.style.transform=`scale(${1.06-.06*pn})`}
    parts.rl.style.width=(560*eio3(seg(t,.55,1.45)))+'px';
  }
  if(ty==='place'){
    // a quick settle from 1.14 to 1 (fast, then soft), the chroma split snapping shut in the first third of a second
    const p=eo5(seg(t,0,.55)); parts.pc.style.transform=`scale(${1.14-.14*p})`; parts.pc.style.opacity=Math.min(1,seg(t,0,.12)*4)*out;
    const g=1-eo3(seg(t,0,.34)); const jit=(Math.floor(t*15)%3-1)*3*g;
    const dx=(S.vhs?18:0)*g; parts.gr.style.transform=`translate(${-dx+jit}px,0)`; parts.gc.style.transform=`translate(${dx-jit}px,0)`;
    parts.gr.style.opacity=parts.gc.style.opacity=g>0.02?1:0; parts.pt.style.opacity=1;
    const ps=eo3(seg(t,.25,.8)); parts.ps.style.opacity=ps*out; parts.ps.style.transform=`translateY(${(1-ps)*10}px)`;
    document.getElementById('ground2').style.transform=ground.style.transform;
  }
  if(ty==='pull'){
    parts.lines.forEach((l,i)=>{const p=eo5(seg(t,.25+i*.14,1.0+i*.14));l.style.transform=`translateY(${(1-p)*105}%)`;l.style.opacity=out});
    const n=parts.lines.length, pb=eo3(seg(t,.55+n*.14,1.25+n*.14)); parts.by.style.opacity=pb*out; parts.by.style.transform=`translateY(${(1-pb)*12}px)`;
  }
  if(ty==='table'){
    parts.tt.style.opacity=eo3(seg(t,.05,.6))*out;
    const ph=eo5(seg(t,.15,.75)); parts.th.style.opacity=ph*out; parts.th.style.transform=`translateY(${(1-ph)*14}px)`;
    parts.trs.forEach((r,i)=>{const p=eo5(seg(t,.45+i*.22,1.1+i*.22)); r.style.opacity=p*out; r.style.transform=`translateY(${(1-p)*16}px)`;
      const v=parts.tvs[i], nm=(S.rows[i]||{}).num, c=eo3(seg(t,.45+i*.22,1.5+i*.22));
      if(nm){v.textContent=c>=1?S.rows[i].value:nm.pre+fmt(nm.value*c,nm.decimals,nm.group)+nm.post}
      else if(nm===undefined){const raw=v.dataset.v, m=raw.match(/^([^0-9]*)([0-9][0-9,]*\.?[0-9]*)(.*)$/);   // a scene not normalised (the preview)
        if(m){const num=parseFloat(m[2].replace(/,/g,'')); if(!isNaN(num)){const dec=(m[2].split('.')[1]||'').length; v.textContent=m[1]+fmt(num*c,dec)+m[3]}}}});
    parts.src.style.opacity=eo3(seg(t,.6+parts.trs.length*.22,1.3+parts.trs.length*.22))*out;
  }
  if(ty==='dateline'){
    const nC=parts.chars.length; parts.chars.forEach((c,i)=>{c.style.opacity=seg(t,.25+i*.035,.33+i*.035)*out});
    parts.rule.style.width=(parts.ruleW*eo5(seg(t,.55,1.45)))+'px'; parts.rule.style.opacity=out;
    const p=eo5(seg(t,.95,1.85)); parts.date.style.opacity=p*out; parts.date.style.transform=`translateY(${(1-p)*16}px)`;
    parts.note.style.opacity=eo3(seg(t,1.5,2.3))*out;
  }
  if(ty==='number'&&S.skin!=='box'){
    if(parts.n){const c=eo3(seg(t,.35,2.2)); parts.n.textContent=fmt(S.value*c,S.decimals,S.group)}
    const pv=eo5(seg(t,.1,.9)); parts.val.style.opacity=pv*out; parts.val.style.transform=`translateY(${(1-pv)*18}px)`;
    parts.unit.style.opacity=eo3(seg(t,.5,1.2))*out;
    const pc=eo5(seg(t,1.5,2.4)); parts.ctx.style.opacity=pc*out; parts.ctx.style.transform=`translateY(${(1-pc)*14}px)`;
    parts.src.style.opacity=eo3(seg(t,2.1,2.9))*out;
  }
  if(ty==='chart'&&S.ledger){
    document.getElementById('cam').style.transform=`scale(${1+0.015*eio3(seg(t,0,D))})`;
    parts.kick.style.opacity=eo3(seg(t,.15,.6))*out; parts.title.style.opacity=eo3(seg(t,.3,.8))*out;
    parts.src.style.opacity=eo3(seg(t,.7,1.3))*out;
    const n=S.bars.length, step=Math.min(1.1,Math.max(.55,(D-3.4)/n));
    // (seg here is seg(t, start, END))
    S.bars.forEach((b,i)=>{const t0=1.1+i*step, p=eo5(seg(t,t0,t0+.85)), w=parts.len*b.value/parts.top_v*p;
      parts.lrs[i].style.opacity=eo3(seg(t,t0-.2,t0+.2))*out;
      parts.bars[i].style.width=w+'px'; parts.bars[i].style.opacity=out;
      const v=parts.vals[i]; v.style.left=(parts.x0+w+30)+'px'; v.textContent=parts.P+fmt(b.value*p,parts.dec)+parts.U;
      v.style.opacity=eo3(seg(t,t0+.25,t0+.75))*out});
  }
  if(ty==='chart'&&!S.ledger){
    document.getElementById('cam').style.transform=`scale(${1+0.018*eio3(seg(t,0,D))})`;
    parts.title.style.opacity=eo3(seg(t,.1,.7))*out; parts.trule.style.width=(160*eo5(seg(t,.3,1.1)))+'px'; parts.trule.style.opacity=out;
    parts.grid.forEach(g=>g.style.opacity=eo3(seg(t,.4,1.1))*out);
    S.bars.forEach((b,i)=>{const p=eo5(seg(t,.9+i*.14,2.5+i*.14)); const w=parts.len*b.value/parts.top_v*p;
      parts.bars[i].style.width=w+'px'; parts.bars[i].style.opacity=out;
      const v=parts.vals[i]; v.style.left=(620+w+20)+'px'; v.textContent=fmt(b.value*p,parts.dec)+parts.U;
      const land=seg(t,2.5+i*.14,2.9+i*.14); v.style.opacity=clamp(p*3)*out;
      v.style.transform=(S.highlight===i)?`scale(${1+0.08*Math.sin(Math.PI*land)})`:'none'; v.style.transformOrigin='0 50%'});
    parts.src.style.opacity=eo3(seg(t,2.6,3.4))*out;
  }
  if(ty==='quote'){
    parts.mark.style.opacity=eo3(seg(t,.1,.8))*out;
    const n=parts.words.length, span=Math.min(3.4,Math.max(1.4,n*.16));
    parts.words.forEach((w,i)=>{w.style.opacity=eo3(seg(t,.45+span*i/n,.45+span*i/n+.45))*out});
    const pw=eo5(seg(t,.6+span,1.4+span)); parts.who.style.opacity=pw*out; parts.who.style.transform=`translateY(${(1-pw)*12}px)`;
  }
  if(ty==='timeline'){
    // events arrive one after another; the camera travels so the newest one stays in view
    const n=S.events.length, over=Math.max(0,parts.world-1920), step=(D-2.6)/Math.max(1,n-1);
    const cx=over*eio3(seg(t,.5,.5+step*(n-1)+.6));
    parts.worldEl.style.transform=`translateX(${-cx}px)`; parts.title.style.opacity=eo3(seg(t,.1,.8))*out;
    const reachX=parts.x0+parts.gap*(n-1)*eio3(seg(t,.3,.45+step*(n-1)))+120;
    parts.track.style.width=Math.max(0,reachX-(parts.x0-120))+'px'; parts.track.style.opacity=out;
    parts.evs.forEach((e,i)=>{const p=eo5(seg(t,.45+i*step,1.25+i*step));
      const edge=clamp((parts.x0+i*parts.gap-cx-60)/220);        // an event leaving the frame fades, never half cut
      e.querySelector('.dot').style.transform=`scale(${p})`; e.querySelector('.dot').style.opacity=out*edge;
      const dt=e.querySelector('.dt'), lb=e.querySelector('.lb');
      dt.style.opacity=p*out*edge; dt.style.transform=`translateY(${(1-p)*14}px)`; lb.style.opacity=eo3(seg(t,.7+i*step,1.5+i*step))*out*edge});
  }
};
Promise.all([...document.fonts].map(f=>f.load().catch(()=>null))).then(()=>document.fonts.ready).then(()=>{build();window.renderFrame(0);window.__ready=true});
</script></body></html>"""


def _yearmark_dress(engine, job, sc: dict, look: dict) -> None:
    """A yearmark's colour (the channel's first accent) and its picture: the thing of that year drawn once as a period
    engraving on white (motion/yearmark_<key>.png, cached), laid on the dotted paper. No picture → the label alone."""
    import hashlib
    acc = (look or {}).get("accent")
    sc["mk_color"] = acc[0] if isinstance(acc, list) and acc else "#C9262C"
    sc["from"] = int(sc["year"]) - 7
    sc["picture"] = ""
    emblem = str(sc.get("emblem") or "").strip()
    if not emblem or not hasattr(engine, "image_gen"):
        return
    key = hashlib.sha256(f"{emblem}|{sc['year']}".encode("utf-8")).hexdigest()[:10]
    pic = Path(job) / "motion" / f"yearmark_{key}.png"
    if not pic.exists():
        prompt = (f"An engraving-style illustration of {emblem}, as it was around {sc['year']}: fine black ink lines and "
                  "light cross-hatching with a few muted watercolour tints, like a plate in an old history book, the "
                  "subject alone and centred on a pure plain white background with nothing around it. No frame, no "
                  "text, no letters, no shadow on the background, no watermark.")
        try:
            pic.parent.mkdir(parents=True, exist_ok=True)
            engine.image_gen(prompt, pic, label=f"year marker {sc['year']}")
        except Exception as e:                              # noqa: BLE001 - the timeline and its label alone then
            try:
                engine.log(f"  docgfx: no picture for the {sc['year']} marker — {str(e)[:100]}")
            except Exception:                               # noqa: BLE001
                pass
            return
    try:
        import io
        from PIL import Image
        im = Image.open(pic).convert("RGB")
        im.thumbnail((900, 900))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        sc["picture"] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        sc["colour_pic"] = True
    except Exception:                                       # noqa: BLE001
        sc["picture"] = ""


def build_html(scene: dict, look: dict = None) -> str:
    look = look or {}
    acc = look.get("accent") or ["#E3B25B"]
    serif = str(look.get("title_font") or "")
    serif_css = (f"{serif},'Doc Serif',Georgia,serif" if serif and "garamond" not in serif.lower()
                 and "newsreader" not in serif.lower() else "'Doc Serif','EB Garamond',Georgia,serif")
    doc = look.get("docgfx") if isinstance(look.get("docgfx"), dict) else {}
    # the channel may keep the documentary serif for lines and quotes and use its own display face for the big cards
    if doc.get("serif"):
        serif_css = f"{doc['serif']},'Doc Serif',Georgia,serif"
    display_css = (f"{serif},'Doc Display','Inter Display Black',sans-serif" if serif else "'Doc Display','Inter Display Black',sans-serif")
    sc = dict(scene)
    sc["vhs"] = str(doc.get("skin") or "").lower() == "vhs"
    sc.setdefault("ink", "#F3EEE4")
    sc.setdefault("soft", "rgba(243,238,228,.72)")
    sc.setdefault("accent", acc[0] if isinstance(acc, list) and acc else "#E3B25B")
    sc["paper"] = scene.get("type") == "chart" and not doc.get("chart_dark")     # look.docgfx.chart_dark: charts stay dark
    if scene.get("type") == "chart" and doc.get("chart_dark") and not sc.get("ground"):
        try:                                            # on the channel's dark table, the same one its photos lie on
            import frames
            sc["ground"] = "data:image/jpeg;base64," + base64.b64encode(frames.table_ground().read_bytes()).decode()
        except Exception:                               # noqa: BLE001 - the plain dark ground then
            pass
    # look.docgfx.ground "paper": the explaining graphics (a figure, a chart, a timeline, a quote) sit on a paper
    # sheet in dark ink instead of the video's blurred footage; the lines over footage (dateline, pivot, ...) stay
    if str(doc.get("ground") or "").lower() == "paper" and scene.get("type") in PAPER_TYPES:
        sc["paper"] = True
        sc.pop("ground", None)
        sc["ink"] = str(doc.get("paper_ink") or "#241D15")
        sc["soft"] = str(doc.get("paper_soft") or "rgba(36,29,21,.74)")
        sc["accent"] = str(doc.get("paper_accent") or "#9E3B26")
        sc["paper_img"] = _paper_uri(doc.get("paper_image"))
    extra_css = ""
    if scene.get("type") == "chart" and str(doc.get("chart_skin") or "").lower() == "ledger":
        # look.docgfx.chart_skin "ledger" (DECLASSIFIED): the reference's chart — its own hand-ruled near-black ground
        # and Barlow Condensed; every other chart is drawn exactly as before
        try:
            import frames
            sc.update(ledger=True, paper=False,
                      ground="data:image/jpeg;base64," + base64.b64encode(frames.ledger_ground().read_bytes()).decode())
            extra_css = _ledger_faces()
        except Exception:                               # noqa: BLE001 - the chart as before then
            pass
    sc.setdefault("sep", [",", "."])                    # [thousands, decimal] of the video's language (seps)
    return (PAGE.replace("__FONTS__", _font_css() + _title_face(serif, look.get("title_font_file")) + extra_css)
            .replace("__SERIF__", serif_css).replace("__DISPLAY__", display_css)
            .replace("__SCENE__", json.dumps(sc, ensure_ascii=False)))


_LEDGER_CSS: list = []


def _ledger_faces() -> str:
    """@font-face rules for the ledger chart's Barlow Condensed (semibold and bold), embedded once per process."""
    if not _LEDGER_CSS:
        css = []
        for wt, name in ((600, "BarlowCondensed-SemiBold.ttf"), (700, "BarlowCondensed-Bold.ttf")):
            f = HERE / "assets" / "fonts" / name
            if f.is_file():
                css.append(f"@font-face{{font-family:'Ledger Cond';font-style:normal;font-weight:{wt};"
                           f"src:url(data:font/ttf;base64,{base64.b64encode(f.read_bytes()).decode()}) format('truetype')}}")
        _LEDGER_CSS.append("".join(css))
    return _LEDGER_CSS[0]


PAPER_TYPES = {"number", "chart", "timeline", "quote"}
_PAPER_URI: dict = {}


def _paper_uri(name) -> str:
    """look.docgfx.paper_image (a file under assets/, e.g. "textures/aged_paper.jpg") as a data URI, or "" for the
    drawn cream sheet."""
    f = HERE / "assets" / str(name or "")
    if not name or not f.is_file():
        return ""
    if str(f) not in _PAPER_URI:
        mime = "image/png" if f.suffix.lower() == ".png" else "image/jpeg"
        _PAPER_URI[str(f)] = f"data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()}"
    return _PAPER_URI[str(f)]


def _title_face(css: str, file) -> str:
    """The channel's own title face, embedded when its file ships in assets/fonts (look.title_font_file — a look made
    for one title picks it, autostyle.py): Chromium never sees the fonts installed on the machine, only these."""
    fam = str(css or "").split(",")[0].strip().strip("'\"")
    f = FONTS / Path(str(file or "x")).name
    if not fam or not file or not f.is_file() or not re.match(r"^[A-Za-z0-9 ]+$", fam):
        return ""
    key = f"{fam}|{f.name}"
    if key not in _FONT_CSS:
        _FONT_CSS[key] = (f"@font-face{{font-family:'{fam}';font-style:normal;font-weight:100 900;"
                          f"src:url(data:font/ttf;base64,{base64.b64encode(f.read_bytes()).decode()});font-display:block}}")
    return _FONT_CSS[key]


def render(jobs: list, workers: int = 2, look: dict = None) -> list:
    """jobs = [(scene, out_mp4)] — Chromium, one screenshot per frame, the same loop every Frontier scene uses."""
    if jobs and (HERE / "burst" / "scenes.py").exists():
        try:                                                # Burst: a video that asked for the cloud has these pages
            from burst import scenes as _bscenes            # drawn on Modal; what came back is skipped below
            _bscenes.render_pages("docgfx", jobs, look=look)
        except Exception as e:                              # noqa: BLE001 - drawn here, as always
            print(f"  docgfx: cloud drawing skipped — {type(e).__name__}: {str(e)[:160]}", flush=True)
    import motion
    from playwright.sync_api import sync_playwright
    tmp = Path(tempfile.mkdtemp(prefix="docgfx_"))
    prepared = [(build_html(sc, look), float(sc.get("duration", 6.0)), Path(out), tmp / f"f{i:03d}")
                for i, (sc, out) in enumerate(jobs)]
    workers = max(1, min(workers, len(prepared)))
    pipe_on = bool(getattr(motion, "frame_pipe_on", lambda who="": False)("docgfx"))

    def one(chunk):
        last = None
        for attempt in range(3):
            pw = None
            try:
                with motion._PW_START:
                    pw = sync_playwright().start()
                browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu",
                                                   "--font-render-hinting=none"])
                for html, dur, out, fdir in chunk:
                    if out.exists() and out.stat().st_size > 10_000:
                        continue
                    fdir.mkdir(parents=True, exist_ok=True)
                    page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
                    page.set_content(html, wait_until="load")
                    page.wait_for_function("window.__ready===true", timeout=60000)
                    pipe = motion.FramePipe(out, FPS) if pipe_on else None   # C2 (Frontier 6): no JPEG files
                    try:
                        for k in range(max(1, int(round(dur * FPS)))):
                            page.evaluate("(t)=>window.renderFrame(t)", k / FPS)
                            if pipe is not None:
                                pipe.write(page.screenshot(type="jpeg", quality=94,
                                                           clip={"x": 0, "y": 0, "width": W, "height": H}))
                            else:
                                page.screenshot(path=str(fdir / f"f_{k:05d}.jpg"), type="jpeg", quality=94,
                                                clip={"x": 0, "y": 0, "width": W, "height": H})
                        if pipe is not None:
                            pipe.close()
                            pipe = None
                        else:
                            motion._frames_to_mp4(fdir, out, FPS)
                    finally:
                        if pipe is not None:
                            pipe.abort()
                    shutil.rmtree(fdir, ignore_errors=True)
                    page.close()
                browser.close()
                return
            except Exception as e:                              # noqa: BLE001 - driver flakiness
                last = e
                time.sleep(3.0 * (attempt + 1))
            finally:
                if pw is not None:
                    try:
                        pw.stop()
                    except Exception:                           # noqa: BLE001
                        pass
        raise RuntimeError(f"docgfx: rendering failed: {last}")

    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(one, [prepared[i::workers] for i in range(workers)]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return [Path(o) for _, o in jobs]


def sound_marks(sc: dict) -> list:
    """[(second, sound, gain dB)] — where sfx.py puts its sounds under this graphic, from its own timing."""
    t, d = sc["type"], float(sc.get("duration", 6.0))
    if t == "wheel":                        # the wheel opens, the selection sweeps round and clicks
        return [(0.0, "whoosh", -8.0), (0.6, "riser", -15.0), (1.4, "hit", -8.0)]
    if t == "inventory":                    # the slots tick in, the bracket lands
        return [(0.1, "whoosh", -9.0), (0.4, "tap", -12.0), (0.7, "tap", -12.0), (1.0, "hit", -9.0)]
    if t == "minimap":                      # the map opens, the route draws
        return [(0.0, "whoosh", -8.0), (0.6, "riser", -16.0), (1.8, "tap", -10.0)]
    if t == "phone":                        # the phone swings in, the scan, the badge, the rows tick in
        return [(0.0, "whoosh", -7.0), (0.9, "riser", -14.0), (2.1, "hit", -9.0)] + \
            [(round(1.1 + i * 0.22, 2), "tap", -11.0) for i in range(len(sc.get("rows") or []))]
    if t == "wanted":                       # the stars and icons pop in, the bracket clicks onto one
        return [(0.15, "whoosh", -8.0)] + [(round(0.75 + i * 0.1, 2), "tap", -10.0) for i in range(5)] + [(1.45, "hit", -8.0)]
    if t == "price":                        # the arrow swings in, the money lands, the pill drops, the keys
        return [(0.05, "whoosh", -7.0), (0.9, "hit", -9.0), (0.95, "tap", -6.0)]
    if t in ("opener", "yearmark"):         # the years roll, the emblem pops, its label lands
        return [(0.05, "whoosh", -9.0), (1.8, "hit", -6.0), (2.2, "tap", -8.0)]
    if t == "typed":                        # a key every couple of letters while the line types
        n = len(sc.get("line") or "")
        d = float(sc.get("duration") or LENGTH["typed"])
        t1, t2 = 0.35, max(0.95, min(d * 0.58, 0.35 + n / 26))
        return [(round(t1 + (t2 - t1) * i / max(1, n), 3), "typekey", -16.0) for i in range(0, n, 2)
                if (sc["line"][i] or " ").strip()]
    if t == "number" and sc.get("skin") == "box":
        return [(0.1, "tap", -6.0), (0.3, "whoosh", -10.0), (1.4, "tap", -10.0)]
    if t == "number":
        if sc.get("text"):                              # a range lands as it rises in, no count to wait for
            return [(0.0, "whoosh", -3.0), (0.9, "hit", -5.0)]
        return [(0.0, "whoosh", -3.0), (2.2, "hit", -5.0)]
    if t == "chart":
        return [(0.0, "whoosh", -3.0), (2.5, "hit", -9.0)]
    if t == "dateline":
        return [(0.0, "whoosh", -3.0), (0.95, "hit", -7.0)]
    if t == "question":
        return [(0.2, "riser", -6.0), (0.22, "hit", -4.0)]
    if t == "pivot":
        return [(0.0, "whoosh", -4.0), (0.35, "hit", -7.0)]
    if t == "card":
        return [(0.1, "whoosh", -5.0)] + [(round(0.95 + i * 0.45, 2), "tap", -8.0) for i in range(len(sc.get("highlight") or []))]
    if t == "step":
        return [(0.0, "whoosh", -4.0), (0.3, "hit", -8.0)]
    if t == "social":
        clicks = [1.05, 1.75] if sc.get("mutual") else [1.05]
        return [(0.05, "whoosh", -5.0)] + [(c, "tap", -5.0) for c in clicks] + [(clicks[-1] + 0.3, "hit", -9.0)]
    if t == "chapter":
        if sc.get("layout") == "boxes":       # the paper rips open, the two boxes slide in quietly
            return [(0.02, "tear", -2.0)]
        if sc.get("layout") == "wall":        # the wall comes up, the lit screenshots tick on, the fly-in
            return [(0.0, "whoosh", -8.0), (0.35, "tap", -9.0), (0.51, "tap", -10.0), (0.67, "tap", -10.0),
                    (max(0.5, float(sc.get("duration", 3.4)) - 0.75), "whoosh", -6.0)]
        if sc.get("layout") == "poster":      # the flash and the frame's snap, the tab, the push-in out
            return [(0.0, "whoosh", -4.0), (0.12, "hit", -5.0), (0.42, "tap", -10.0),
                    (max(0.5, float(sc.get("duration", 3.4)) - 0.3), "whoosh", -9.0)]
        if sc.get("layout") == "neon":        # the flash, the typed number, the brush stroke, the glitch out
            d_ = float(sc.get("duration", 3.4))
            return ([(0.0, "flash", -5.0), (0.02, "glitch", -4.0)]
                    + [(round(0.12 + i * 0.07, 2), "typekey", -13.0) for i in range(6)]
                    + [(0.42, "whoosh", -10.0), (max(0.5, d_ - 0.42), "glitch", -5.0)])
        if sc.get("layout") == "ribbon":      # the box wipes, the paper strip slides open, the pen line
            return [(0.05, "whoosh", -7.0), (0.3, "paper", -5.0)]
        if sc.get("vhs"):
            return [(0.0, "tape", -7.0), (0.3 if not sc.get("episode") else 0.85, "hit", -3.0)]
        return [(0.0, "whoosh", -6.0), (0.25 if not sc.get("episode") else 0.8, "hit", -3.0)]
    if t == "place":
        return [(0.0, "whoosh", -4.0), (0.08, "hit", -6.0)]
    if t == "pull":
        return [(0.0, "paper", -6.0), (0.3, "hit", -10.0)]
    if t == "table":
        n = len(sc.get("rows") or [])
        return [(0.0, "whoosh", -4.0)] + [(round(0.5 + i * 0.22, 2), "tap", -8.0) for i in range(n)]
    if t == "timeline":
        n = len(sc.get("events") or [])
        step = (d - 2.6) / max(1, n - 1)
        return [(0.0, "whoosh", -3.0)] + [(round(0.45 + i * step, 2), "tap", -6.0) for i in range(n)]
    return [(0.0, "whoosh", -6.0)]


# ── the whole step ─────────────────────────────────────────────────────────────
def design(engine, srt: Path, job: Path, total: float, force: bool, style: str, step_s: float,
           title: str = "") -> list:
    """Claude's design for every part (motion/doc_scenes.json). Needs only the subtitles, so the
    engine can run it while footage is still being found."""
    log = engine.log
    mo_dir = job / "motion"
    mo_dir.mkdir(exist_ok=True)
    entries = engine._parse_srt_full(srt.read_text(encoding="utf-8"))
    n = max(1, int(math.ceil(total / step_s)))
    spec_file = mo_dir / "doc_scenes.json"
    if spec_file.exists() and not force:
        try:
            specs = json.loads(spec_file.read_text(encoding="utf-8"))
            if isinstance(specs, dict) or len(specs) >= n:      # a dict is the director's plan (director.py)
                return specs
        except ValueError:
            pass
    chunks = ["" for _ in range(n)]
    for a, b, txt in entries:
        i = int(a // step_s)
        if 0 <= i < n:
            chunks[i] += " " + txt
    if not title and (job / "title.txt").exists():
        title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0]
    body = "\n\n".join(f"PART {i + 1} ({int(i * step_s) // 60}:{int(i * step_s) % 60:02d}):\n"
                        f"{(chunks[i].strip() or '(quiet)')[:1500]}" for i in range(n))
    log(f"Claude: designing documentary graphics for {n} parts...")
    try:
        with _claude_kind(engine, "docgfx.design"):
            specs = engine._json_items(SCENES_PROMPT.replace("[INSERT TITLE HERE]", title or "")
                                       .replace("[INSERT LANGUAGE HERE]", engine._job_language(job, style))
                                       .replace("[INSERT EXTRA HERE]", engine._extra_block())
                                       .replace("[INSERT CHUNKS HERE]", body), max_tokens=max(4000, n * 260))
    except SystemExit as e:
        log(f"docgfx: Claude's answer did not parse — no graphics this time ({str(e)[:100]})")
        return []
    spec_file.write_text(json.dumps(specs, indent=1, ensure_ascii=False), encoding="utf-8")
    return specs


# ── Frontier 6, plan item P1: graphics named by their content ──────────────────────────────────────────────────
# doc_<k>_<type>.mp4 numbered a graphic by its place in the plan, and a file that existed was used. After the director
# planned again (the short-footage re-plan), the 8th graphic of the new plan found the 8th of the old one — same type,
# other words — and the film showed it (fixture kimday_cz: 8 of 35 datelines/numbers from the plan before). Now a
# graphic is doc_h<key>_<type>.mp4, the key a hash of its whole page (motion.page_key), so the same graphic is found
# wherever it moves and a changed one is drawn again; <name>.spec.json keeps the plan's item for the timeline editor.
# The "doc_" prefix and the "_<type>" ending stay (sfx, cinema, timeline and make_video read those). A doc_<k>_<type>
# file drawn after the current doc_scenes.json is still used (a job rendered before Frontier 6, same plan).

def _keys_on() -> bool:
    try:
        import motion
        return bool(motion.scene_keys_on())
    except Exception:                                       # noqa: BLE001 - numbered names as before
        return False


def _keyed_out(mo_dir: Path, k: int, sc: dict, look: dict, plan_t, force: bool, log=None) -> Path:
    """The file this graphic is drawn to (or found in)."""
    import motion
    try:
        key = motion.page_key(build_html(sc, look), float(sc.get("duration", 6.0)), FPS, W, H, "docgfx")
    except Exception as e:                                  # noqa: BLE001 - numbered as before
        if log:
            log(f"  docgfx: graphic {k} keeps a numbered name — {type(e).__name__}: {str(e)[:80]}")
        return mo_dir / f"doc_{k:02d}_{sc['type']}.mp4"
    new = mo_dir / f"doc_h{key}_{sc['type']}.mp4"
    if force or new.exists():
        return new
    old = mo_dir / f"doc_{k:02d}_{sc['type']}.mp4"
    try:
        if plan_t is not None and old.exists() and old.stat().st_size > 10_000 and old.stat().st_mtime > plan_t:
            return old
    except OSError:
        pass
    return new


def _write_spec(out: Path, sc: dict, item, at: float) -> None:
    """<name>.spec.json: what the timeline editor needs to draw this graphic again (the plan's own item)."""
    try:
        f = out.with_suffix(".spec.json")
        data = {"type": sc.get("type"), "at": round(float(at), 2),
                "item": item if isinstance(item, dict) else {k: v for k, v in sc.items()
                                                              if k not in ("ground", "ground_soft")}}
        text = json.dumps(data, ensure_ascii=False)
        if not f.exists() or f.read_text(encoding="utf-8") != text:
            f.write_text(text, encoding="utf-8")
    except (OSError, TypeError, ValueError):
        pass


def _sweep_keyed(job: Path, mo_dir: Path, keep: set) -> int:
    """Remove keyed graphics no plan uses any more: not this placement, not plan.json, not the editor's undo history."""
    refs, hist = [], job / "_timeline" / "history"
    for f in [job / "plan.json", job / "_timeline" / "base.json", job / "_timeline" / "segs.json"] \
            + (sorted(hist.glob("*.json")) if hist.is_dir() else []):
        try:
            refs.append(f.read_text(encoding="utf-8"))
        except OSError:
            pass
    ref = "\n".join(refs)
    gone = 0
    for f in mo_dir.glob("doc_h*_*.mp4"):
        if str(f) in keep or f.name in ref:
            continue
        for x in (f, f.with_suffix(".sfx.json"), f.with_suffix(".spec.json")):
            try:
                x.unlink(missing_ok=True)
            except OSError:
                pass
        gone += 1
    return gone


def _xedit_precheck(engine, job: Path, style: str):
    """S3-08 (night plan 10-23): in an XEDIT look, a card is checked with XEDIT's own card rules BEFORE it is drawn —
    XEDIT removes it from the timeline after drawing otherwise (Concorde stage 3: 9 of 10 cards drawn, then removed;
    base1 the same 9). Applied: the words test of xedit.dlc._no_unspoken_cards on the very item its .spec.json carries
    (a keyed doc_h card — the only kind that test reads), and a card with no picture under it (the timeline: always on
    black, the "text on black is banned" rule of _no_dark_cards; Concorde and base1 both removed it). The frame-based
    checks (dark / flat) still run after drawing. Returns fn(sc, out, item) -> why not to draw ("" = draw), or None
    (not an XEDIT look, or DOCGFX_XEDIT_PRECHECK=0)."""
    if os.environ.get("DOCGFX_XEDIT_PRECHECK", "1") == "0":
        return None
    try:
        if not engine._xedit_on(style) or "xedit" in (getattr(engine, "_DLC_OFF", None) or set()):
            return None
        from xedit import dlc as _xd
        from xedit import director as _xdir
        spoken = _xdir.spoken_set((Path(job) / "script.txt").read_text(encoding="utf-8"))
    except Exception:                                       # noqa: BLE001 - drawn and judged after, as before
        return None

    def check(sc: dict, out: Path, item) -> str:
        if sc.get("type") == "timeline" and not sc.get("ground"):
            return "a card on a black ground (text on black is banned)"
        if Path(out).name.startswith("doc_h"):
            it = item if isinstance(item, dict) else {k: v for k, v in sc.items() if k not in ("ground", "ground_soft")}
            bad = _xd.card_unspoken(it, spoken)
            if bad:
                return f"its card shows words the narration never says ({', '.join(bad[:4])})"
        return ""
    return check


def generate(engine, srt: Path, job: Path, total: float, force: bool, style: str, step_s: float,
             seg_dur: float, title: str = "") -> list:
    """[(start, path, dur)] — the documentary graphics for one video, each on the words it belongs to."""
    log = engine.log
    st = engine.STYLE_INFO.get(style) or {}
    look = st.get("look") or {}
    max_s = float((st.get("pacing") or {}).get("graphic_max_s") or 9.0)
    if not title and (job / "title.txt").exists():
        title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    mo_dir = job / "motion"
    mo_dir.mkdir(exist_ok=True)
    entries = engine._parse_srt_full(srt.read_text(encoding="utf-8"))
    n = max(1, int(math.ceil(total / step_s)))
    specs = design(engine, srt, job, total, force, style, step_s, title)
    if not specs:
        return []
    try:
        lang = engine._job_language(job, style)             # the language every figure on screen is written in
    except Exception:                                       # noqa: BLE001 - English separators then
        lang = ""

    placed, last_end = [], -3.0
    src_items = []              # P1: the plan's own item behind each placed graphic (written to <name>.spec.json)
    if isinstance(specs, dict):
        # the director placed every graphic on its words already (director.py): keep its timing
        skip = {str(x).lower() for x in ((look.get("docgfx") or {}).get("skip") or [])}   # look.docgfx.skip: never these types
        for raw in specs.get("items") or []:
            if isinstance(raw, dict) and str(raw.get("type") or "").lower() == "price" \
                    and not (look.get("docgfx") or {}).get("price_card"):
                raw = dict(raw, type="number")        # only a channel with the price card draws one
            sc = normalise(raw, lang)
            if sc is None or str(sc.get("type") or "").lower() in skip:
                continue
            if sc["type"] == "price":                 # the money stack drawn once (assets/kits/frames/price_money.png)
                obj = HERE / "assets" / "kits" / "frames" / "price_money.png"
                sc["object"] = ("data:image/png;base64," + base64.b64encode(obj.read_bytes()).decode()) if obj.is_file() else ""
            if sc["type"] == "yearmark":
                _yearmark_dress(engine, job, sc, look)
            sc = of_its_time(sc, title)
            dur = min(max_s, LENGTH[sc["type"]])
            if sc["type"] == "quote" and len(sc.get("quote") or "") <= 40:
                dur = 4.6
            if raw.get("dur"):
                dur = min(max_s, max(3.0, float(raw["dur"])))
            at = max(float(raw.get("at_s") or 0) - 0.15, last_end + 1.0, 0.0)
            if at + dur > total - 0.5:
                continue
            sc["duration"] = dur
            placed.append((at, sc))
            src_items.append(raw)
            last_end = at + dur
    else:
        # one graphic per part, on the words it names
        stream = engine._spoken_stream(entries) if hasattr(engine, "_spoken_stream") else None
        for i, raw in enumerate(specs[:n]):
            sc = normalise(raw, lang)
            if sc is None:
                continue
            sc = of_its_time(sc, title)
            part = int(raw.get("part") or (i + 1)) - 1 if str(raw.get("part") or "").isdigit() else i
            lo, hi = part * step_s, (part + 1) * step_s
            at = engine._find_line(stream, raw.get("at") or "", lo, lo, hi) if stream else None
            at = at if at is not None else _moment(entries, raw.get("at") or "", lo, hi)
            at = at if at is not None and at >= 0 else lo + step_s * 0.35
            dur = min(max_s, LENGTH[sc["type"]])
            at = max(at - 0.15, last_end + 3.0, 0.0)
            if at + dur > min(hi + step_s * 0.5, total - 1.0):
                continue
            sc["duration"] = dur
            placed.append((at, sc))
            src_items.append(raw)
            last_end = at + dur

    # grounds: this video's own pictures, nearest in time, each used once where possible
    pics = _pictures(job, total)
    pre = _xedit_precheck(engine, job, style)
    used, tmp = set(), Path(tempfile.mkdtemp(prefix="docgfx_g_"))
    render_jobs, segs = [], []
    keyed, queued = _keys_on(), set()
    try:
        plan_t = (mo_dir / "doc_scenes.json").stat().st_mtime    # an old-name file drawn after it is from this plan
    except OSError:
        plan_t = None
    try:
        for k, (at, sc) in enumerate(placed):
            sc["sep"] = seps(lang)
            if sc["type"] not in ("chart", "price"):
                timed = sorted((p for p in pics if p[0] >= 0 and str(p[1]) not in used), key=lambda p: abs(p[0] - at))
                still = [p for p in pics if p[0] < 0 and str(p[1]) not in used]
                pick = (timed or still or [None])[0]
                if pick is None and sc["type"] != "timeline":
                    # Robin 2026-10-15: "text on black is banned" — reuse the nearest picture of this video rather
                    # than fall back to the dark gradient; no picture at all → the card is not drawn
                    pick = (sorted((p for p in pics if p[0] >= 0), key=lambda p: abs(p[0] - at))
                            or [p for p in pics if p[0] < 0] or [None])[0]
                    if pick is None:
                        log(f"  docgfx: {sc['type']} at {at:.1f}s skipped — no picture to put it on (text on black is banned)")
                        continue
                if pick is not None and not (sc["type"] == "timeline"):
                    used.add(str(pick[1]))
                    blur, bright = {"dateline": (3.5, 0.9), "number": (6, 0.62), "quote": (6, 0.58),
                                    "pivot": (5, 0.66), "question": (7, 0.66), "card": (0, 0.84),
                                    "step": (0, 1.0), "social": (9, 0.55), "place": (0, 0.9),
                                    "pull": (1.5, 0.62), "table": (4, 0.6)}.get(sc["type"], (8, 0.5))
                    if sc["type"] == "pull":
                        # the real photo of the person the article is about, when one can be found
                        try:
                            import photofx
                            photo = photofx.source_photo(engine, sc.get("subject") or "", sc.get("query") or "",
                                                         job / "photofx" / f"pull_{k:02d}")
                        except Exception as e:                    # noqa: BLE001 - the footage frame does instead
                            photo = None
                            log(f"  docgfx: pull line keeps a footage ground — {str(e)[:100]}")
                        if photo:
                            pick = (at, Path(photo))
                    if str((look.get("docgfx") or {}).get("skin") or "").lower() == "vhs":
                        bright = min(1.0, bright + 0.12)          # the tape look already darkens the frame twice
                    if sc["type"] == "number" and str((look.get("docgfx") or {}).get("number_skin") or "") == "box":
                        sc["skin"] = "box"                         # ROADSIDE: the black box on the sharp photo
                        blur, bright = 0, 0.97
                        nbx = (look.get("docgfx") or {}).get("number_box")
                        if isinstance(nbx, dict):                  # GTA6: the box in lime, the figure in black
                            sc.update(boxbg=str(nbx.get("bg") or ""), boxfg=str(nbx.get("fg") or ""),
                                      boxfont=str(nbx.get("font") or ""))
                    if sc["type"] == "chat" or (sc["type"] == "stats" and len(sc.get("bars") or []) == 1):
                        blur, bright = 0, 0.95                # GTA6: the chat and a single stat sit on the sharp footage
                    elif sc["type"] == "stats":
                        blur, bright = 12, 0.6
                    if sc["type"] == "phone":                 # GTA6: the footage blurred behind, the picture on the phone
                        blur, bright = 16, 0.78
                        sc["picture"] = ground_uri(pick[1], 0, 1.0, tmp)
                    sc["ground"] = ground_uri(pick[1], blur, bright, tmp, sat=0.6 if sc["type"] == "pull" else 0.85)
                    if sc["type"] == "place":
                        sc["ground_soft"] = ground_uri(pick[1], 11, 0.86, tmp)
            out = mo_dir / f"doc_{k:02d}_{sc['type']}.mp4"
            if keyed:
                out = _keyed_out(mo_dir, k, sc, look, plan_t, force, log)
                if out.name.startswith("doc_h"):
                    _write_spec(out, sc, src_items[k] if k < len(src_items) else None, at)
            why_not = pre(sc, out, src_items[k] if k < len(src_items) else None) if pre else ""
            if why_not:                                   # S3-08: XEDIT would take it off the timeline after drawing
                log(f"  docgfx: {sc['type']} at {at:.1f}s not drawn — {why_not} (the XEDIT look removes such a card; "
                    f"DOCGFX_XEDIT_PRECHECK=0 draws it)")
                continue
            if force:
                out.unlink(missing_ok=True)
            out.with_suffix(".sfx.json").write_text(json.dumps(sound_marks(sc)), encoding="utf-8")
            segs.append((round(at, 2), str(out), sc["duration"]))
            if not out.exists() and str(out) not in queued:
                queued.add(str(out))
                render_jobs.append((sc, out))
        if keyed:
            gone = _sweep_keyed(job, mo_dir, {p for _, p, _ in segs})
            reused = sum(1 for _, p, _ in segs if str(p) not in queued)
            if reused or gone:
                log(f"docgfx: {reused} graphic(s) kept from an earlier render (same content), {len(render_jobs)} to "
                    f"draw" + (f", {gone} of an older plan removed" if gone else "")
                    + " (FRONTIER_FAST_SCENE_KEYS=0 numbers them as before)")
        if render_jobs:
            log(f"docgfx: rendering {len(render_jobs)} documentary graphics in Chromium...")
            render(render_jobs, workers=max(1, min(3, getattr(engine, "MOTION_WORKERS", 2))), look=look)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    kinds = [Path(p).stem.split("_", 2)[-1] for _, p, _ in segs]
    log(f"docgfx: {len(segs)} graphics — {', '.join(kinds[:10])}{' ...' if len(kinds) > 10 else ''}")
    return segs


# ── preview ────────────────────────────────────────────────────────────────────
SAMPLES = [
    {"type": "dateline", "place": "SARAJEVO, BOSNIA", "date": "June 28, 1914", "note": "Archduke Franz Ferdinand arrives",
     "duration": 5.0},
    {"type": "number", "value": 600000000, "decimals": 0, "prefix": "", "suffix": "", "unit": "people watched it live",
     "context": "about one in six people alive in 1969", "source": "NASA", "duration": 6.0},
    {"type": "chart", "title": "The world's tallest buildings", "unit": " m", "highlight": 0, "source": "CTBUH",
     "bars": [{"label": "Burj Khalifa", "value": 828, "color": ""}, {"label": "Merdeka 118", "value": 679, "color": ""},
              {"label": "Shanghai Tower", "value": 632, "color": ""},
              {"label": "Makkah Clock Tower", "value": 601, "color": ""}], "duration": 8.0},
    {"type": "timeline", "title": "Apollo 11", "duration": 8.5,
     "events": [{"date": "July 16, 1969", "label": "Launch from Cape Kennedy"},
                {"date": "July 20", "label": "The Eagle lands on the Moon"},
                {"date": "July 21", "label": "Armstrong's first step"},
                {"date": "July 24", "label": "Splashdown in the Pacific"}]},
    {"type": "quote", "quote": "That's one small step for man, one giant leap for mankind.",
     "who": "Neil Armstrong", "role": "Commander, Apollo 11", "year": "1969", "duration": 7.5},
    {"type": "pivot", "line": "But the numbers were wrong.", "duration": 4.6},
    {"type": "question", "line": "So what went wrong?", "duration": 4.2},
    {"type": "social", "action": "unfollow", "frm": "Lamine Yamal", "to": "Alex Padilla", "mutual": True,
     "note": "late 2024", "platform": "", "duration": 5.2},
    {"type": "place", "place": "CHICAGO", "sub": "ILLINOIS", "duration": 4.4},
    {"type": "pull", "text": "LaRue Martin Jr. went from the bright lights of the NBA to making truck deliveries for UPS.",
     "outlet": "The Sun", "byline": "Jim Sheridan", "role": "US Sport Reporter", "date": "21 Mar 2023", "duration": 6.5},
    {"type": "table", "title": "", "columns": ["Statistic", "Career average / total"], "source": "Basketball-Reference",
     "rows": [{"label": "Games played", "value": "67 games"}, {"label": "Points per game", "value": "18.2"},
              {"label": "Rebounds per game", "value": "15.9"}], "duration": 7.5},
    {"type": "chapter", "n": "2", "kicker": "CHAPTER 2", "title": "The Man Who Sued the League", "episode": "", "dark": True,
     "duration": 3.8},
]


def _preview(argv: list) -> None:
    out = HERE / "preview" / "docgfx"
    out.mkdir(parents=True, exist_ok=True)
    style = {}
    name = next((a.split("=", 1)[1] for a in argv if a.startswith("--style=")), "documentary")
    try:
        style = json.loads((HERE / "styles" / f"{name}.json").read_text(encoding="utf-8")).get("look") or {}
    except (OSError, ValueError):
        pass
    ground = next((Path(a) for a in argv if Path(a).exists()), None)
    tmp = Path(tempfile.mkdtemp(prefix="docgfx_p_"))
    jobs = []
    for i, sc in enumerate(SAMPLES):
        sc = dict(sc)
        if ground is not None and sc["type"] not in ("chart", "timeline"):
            blur, bright = {"dateline": (3.5, 0.9), "number": (6, 0.62), "quote": (6, 0.58),
                            "pivot": (5, 0.66), "question": (7, 0.66), "social": (9, 0.55), "place": (0, 0.9),
                            "pull": (1.5, 0.62), "table": (4, 0.6), "chapter": (14, 0.4)}[sc["type"]]
            sc["ground"] = ground_uri(ground, blur, bright, tmp)
            if sc["type"] == "place":
                sc["ground_soft"] = ground_uri(ground, 11, 0.86, tmp)
        dest = out / f"{i + 1}_{sc['type']}.mp4"
        dest.unlink(missing_ok=True)
        jobs.append((sc, dest))
    t0 = time.time()
    render(jobs, workers=3, look=style)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(jobs)} graphics in {time.time() - t0:.0f}s -> {out}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["preview"]:
        _preview(sys.argv[2:])
    else:
        print(__doc__)
