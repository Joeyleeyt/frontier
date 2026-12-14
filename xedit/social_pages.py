#!/usr/bin/env python3
"""xedit/social_pages.py — REAL posts and pages for MODERN topics (R11, Robin 10-16).

"ty MrBeast type animace … používej u takových topics — moderní, trending, youtubeři, streameři, celebrity, značky —
a na tyhle niches dělej research pro ty tweety". A modern film is cut in the PAGES family (real page captures on
tilted 3D planes, word-locked highlights) + META (phones, web cards); this module researches and captures the real
pages those templates stand on:

    from xedit import social_pages as SP
    if SP.modern_topic(title, script, analysis):              # YouTubers, streamers, celebrities, brands, tech …
        docs = SP.research(engine, job, title, script, people=[...], log=log)   # [] when nothing real was found
        SP.inventory_lines(docs)                                # the director prompt's REAL PAGES AND POSTS rows
        SP.fits(docs[0], "pages.marker_read")                   # can this capture be the template's page?
        SP.can_fill("pages.post_over_page", docs)               # {"post": "pg1", "page": "pg3"} | None

Sources, each guarded and time-boxed (one gated headless Chromium for all captures, opened only when a candidate
exists): (a) X posts — pagecap.find_tweets for every named person / brand (their own handles first) → pagecap tweet()
(oEmbed: a deleted / private post raises and is dropped); (b) YouTube — the subject's channel page when a handle can be
told for free (an @handle of the script, the channel of the film's own footage via YouTube oEmbed, or a guessed
handle whose channel page carries the subject's name) and the watch page of a video the script names (a URL, or a
quoted title that matches one of the film's own footage videos — no paid search); (c) news — headlines.bing_news for
the title / subject, captured with page CSS (banners hidden) and KEPT ONLY when the page prints a phrase of the
script (the highlight 'hl' = exactly those printed words); (d) the subject's Wikipedia article, the same rule.

NEVER fabricated: every capture is a real URL rendered in a browser and screenshotted (pagecap sidecar + captions.json
credit). Records: job/xedit/pages/inventory.json (assets.page_record resolves {"kind": "doc", "page": "pgN"}),
captures in job/xedit/pages/inv/. A second research() returns the saved inventory without capturing.
XEDIT_SOCIAL=0 switches the research off; XEDIT_SOCIAL_BUDGET_S (default 720) bounds it.
"""
from __future__ import annotations

import bisect
import hashlib
import html as _html
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

from xedit import pagecap                     # noqa: E402 - stdlib only at import (Playwright starts in Browser)
from xedit import pages_intro as PI           # noqa: E402

LIB = HERE / "library"
EMPTY_TTL_S = 12 * 3600                       # an empty research is retried after this long

# ── modern_topic ──────────────────────────────────────────────────────────────────────────────────────────────────
# folded (ASCII, lowercase) patterns; STRONG = the topic is internet / creator / brand / tech culture, WEAK = a hint
_STRONG = [r"you ?tub\w*", r"streamer\w*", r"livestream\w*", r"streaming\w*", r"twitch\w*", r"tik ?tok\w*",
           r"instagram\w*", r"influencer\w*", r"subscriber\w*", r"odberatel\w*", r"subskrybent\w*", r"abonnent\w*",
           r"viral\w*", r"viraln\w*", r"wiraln\w*", r"memes?", r"memy", r"memu", r"celebrit\w*", r"celebryt\w*",
           r"brands", r"branding", r"znack\w*", r"start-?ups?", r"apps", r"aplikac\w*", r"chatgpt", r"openai",
           r"iphone\w*", r"smartphone\w*", r"gaming", r"gamer\w*", r"e-?sport\w*", r"podcast\w*", r"crypto\w*",
           r"krypto\w*", r"bitcoin\w*", r"netflix\w*", r"spotify", r"onlyfans", r"vlog\w*", r"youtuber\w*",
           r"social media", r"socialni\w* sit\w*", r"media spolecznosciow\w*", r"sozialen? medien", r"internet\w* \w*kultur\w*",
           r"silicon valley", r"umel\w* inteligenc\w*", r"sztuczn\w* inteligencj\w*", r"kunstlich\w* intelligenz",
           r"artificial intelligence"]
_WEAK = [r"brand", r"marka", r"marki", r"marke", r"app", r"tech\w*", r"internet\w*", r"online", r"algorit\w*",
         r"follower\w*", r"sledujic\w*", r"obserwuj\w*", r"fans?", r"fanousk\w*", r"trend\w*", r"milliard\w*",
         r"miliard\w*", r"billion\w*", r"firma", r"company", r"companies", r"konzern\w*", r"produkt\w*", r"product\w*"]
# famous creators / celebrities / brands (strong) — a title that names one is modern
_NAMES = [r"mr ?beast", r"pewdiepie", r"ishowspeed", r"kai cenat", r"xqc", r"logan paul", r"jake paul", r"ksi",
          r"markiplier", r"mkbhd", r"marques brownlee", r"casey neistat", r"emma chamberlain", r"charli d.?amelio",
          r"khaby lame", r"addison rae", r"andrew tate", r"elon musk", r"mark zuckerberg", r"jeff bezos", r"bill gates",
          r"steve jobs", r"sam altman", r"taylor swift", r"kardashian\w*", r"kanye", r"drake", r"beyonce", r"rihanna",
          r"justin bieber", r"selena gomez", r"billie eilish", r"bad bunny", r"dua lipa", r"nike", r"adidas", r"apple",
          r"tesla", r"spacex", r"google", r"microsoft", r"nvidia", r"samsung", r"coca-?cola", r"pepsi", r"mcdonald\w*",
          r"starbucks", r"red bull", r"lego", r"ikea", r"disney", r"marvel", r"fortnite", r"minecraft", r"roblox",
          r"playstation", r"xbox", r"nintendo", r"uber", r"airbnb", r"amazon prime", r"feastables", r"prime hydration",
          r"beast games", r"t-?series", r"dream smp", r"twitter", r"facebook", r"whatsapp", r"snapchat", r"reddit"]
# history / war / regimes (Robin's NK, Cold War, WW2 channels must never flip to the modern cut)
_NEG = [r"wars?", r"valk\w*", r"valec\w*", r"wojn\w*", r"wojenn\w*", r"krieg\w*", r"sieges?", r"obleh\w*", r"oblez\w*",
        r"belager\w*", r"army", r"armies", r"armad\w*", r"armi[aeiy]\w*", r"armee\w*", r"soldier\w*", r"vojak\w*",
        r"vojsk\w*", r"zolnierz\w*", r"soldat\w*", r"soviet\w*", r"sovet\w*", r"sssr", r"ussr", r"sowiec\w*",
        r"sowjet\w*", r"radzieck\w*", r"stalin\w*", r"hitler\w*", r"nazi\w*", r"nacist\w*", r"nazist\w*", r"ww ?[12i]+",
        r"world war", r"cold war", r"north korea\w*", r"kldr\w*", r"severni kore\w*", r"kore\w* polnocn\w*",
        r"polnocn\w* kore\w*", r"nordkorea\w*", r"kim (?:cong|jong|ir|il)\w*", r"pyongyang", r"pchjongjang\w*",
        r"phenian\w*", r"leningrad\w*", r"emperor\w*", r"cisar\w*", r"kaiser\w*",
        r"pharaoh\w*", r"farao\w*", r"ancient", r"antick\w*", r"starovek\w*", r"medieval", r"stredovek\w*",
        r"sredniowiecz\w*", r"mittelalter\w*",
        r"battle\w*", r"bitv\w*", r"bitw\w*", r"schlacht\w*",
        r"dictator\w*", r"diktator\w*", r"dyktator\w*", r"gulag\w*", r"holocaust", r"holokaust\w*", r"genocid\w*",
        r"communis\w*", r"komunis\w*", r"kommunis\w*", r"spy", r"spies", r"spion\w*", r"szpieg\w*", r"kgb", r"stasi",
        r"gestapo", r"nuclear", r"atom\w*", r"jadern\w*", r"jadrow\w*", r"missile\w*", r"invasion\w*", r"invaz\w*",
        r"inwazj\w*", r"okupac\w*", r"occupation", r"assassinat\w*", r"atentat\w*", r"execution\w*", r"poprav\w*",
        r"egzekuc\w*", r"hinricht\w*", r"regime\w*", r"rezim\w*", r"propagand\w*", r"chernobyl", r"cernobyl\w*",
        r"czarnobyl\w*", r"tschernobyl\w*", r"titanic"]
_GENRE_POS = re.compile(r"internet|gaming|tech|culture|celebr|creator|social|youtube|stream|influenc|business|brand|pop", re.I)
_GENRE_NEG = re.compile(r"history|histor|war|military|ancient|politic|regime|true crime", re.I)


def _rx(pats: list) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(pats) + r")(?![a-z0-9])")


_RX_STRONG, _RX_WEAK, _RX_NAMES, _RX_NEG = _rx(_STRONG), _rx(_WEAK), _rx(_NAMES), _rx(_NEG)
_RX_AI = re.compile(r"(?<![\w-])(?:AI|KI|A\.I\.)(?![\w-])")          # case-sensitive: "AI" / German "KI"


def _hits(rx: re.Pattern, text: str) -> int:
    return len({m.group(0) for m in rx.finditer(text)})


def modern_score(title: str, script: str = "", analysis: dict = None) -> float:
    """The modern_topic score (≥ 3 = modern): title hits ×3 (names / strong words) or ×1 (weak), script hits capped
    at 4, history / war / regime words subtract (title ×4, script capped at 4), analysis hints ±3."""
    t, s = PI._fold(title or ""), PI._fold((script or "")[:8000])
    score = 3 * (_hits(_RX_STRONG, t) + _hits(_RX_NAMES, t) + (1 if _RX_AI.search(title or "") else 0)) + _hits(_RX_WEAK, t)
    score += min(4.0, _hits(_RX_STRONG, s) + _hits(_RX_NAMES, s) + (1 if _RX_AI.search((script or "")[:8000]) else 0)
                 + 0.5 * _hits(_RX_WEAK, s))
    score -= 4 * _hits(_RX_NEG, t) + min(4, _hits(_RX_NEG, s))
    a = analysis if isinstance(analysis, dict) else {}
    genre = " ".join(str(v) for v in (a.get("genre"), a.get("niche"), a.get("category")) if v)
    if genre and _GENRE_POS.search(genre):
        score += 3
    if genre and _GENRE_NEG.search(genre):
        score -= 3
    fr = str(a.get("footage_reality") or "").lower()
    if fr == "modern":
        score += 3
    elif fr in ("archival", "historic", "historical"):
        score -= 2
    if a.get("social"):
        score += 3
    return score


def modern_topic(title: str, script: str = "", analysis: dict = None) -> bool:
    """True for YouTubers, streamers, TikTok / Twitch / Instagram, influencers, celebrities, brands / companies /
    products, viral / memes, apps / tech / AI, internet culture (CZ / PL / DE / EN keywords + analysis hints); false
    for history / war / North Korea titles."""
    try:
        return modern_score(title, script, analysis) >= 3
    except Exception:                                            # noqa: BLE001 - not modern then
        return False


# ── the script's words, the narration's clock ─────────────────────────────────────────────────────────────────────
def _job_words(job) -> list:
    """The heard words [{w, s, e}] of the job (director.timed), [] before the voice exists."""
    try:
        from xedit import director as D
        return list(D.timed(Path(job))[1] or [])
    except Exception:                                            # noqa: BLE001
        return []


def _align(script: str, heard: list) -> list:
    """The script's tokens on the voice's clock (pages_intro._script_timed), [] when they cannot be aligned."""
    try:
        return PI._script_timed(script, heard) or []
    except Exception:                                            # noqa: BLE001
        return []


class _Script:
    """The whole script as words ({w}) + the map of a script phrase to the job's (heard) word indexes."""

    def __init__(self, script: str, job=None):
        self.toks = re.findall(r"\S+", script or "")
        self.words = [{"w": t} for t in self.toks]
        self.heard = _job_words(job) if job is not None else []
        self.timed = _align(script, self.heard) if self.heard else []
        if len(self.timed) != len(self.toks):
            self.timed = []
        self.starts = [float(w.get("s") or 0) for w in self.heard]

    def _near(self, t: float) -> int:
        j = bisect.bisect_left(self.starts, t)
        c = [k for k in (j - 1, j) if 0 <= k < len(self.starts)]
        return min(c, key=lambda k: abs(self.starts[k] - t)) if c else 0

    def span(self, i: int, n: int):
        """(w0, w1, s, e) in job words of script words i..i+n-1, or None without a voice clock."""
        if not self.timed or not self.heard:
            return None
        s, e = float(self.timed[i]["s"]), float(self.timed[i + n - 1]["e"])
        w0 = self._near(s)
        w1 = max(w0, self._near(float(self.timed[i + n - 1]["s"])))
        return w0, w1, round(s, 3), round(e, 3)


def phrases(page_text: str, words: list) -> list:
    """pages_intro._phrases over the WHOLE script, fast: [(i, n, needle as printed)] — narration phrases (2-7 words,
    content words) the page prints verbatim, longest first. A phrase whose tokens the page never prints is skipped
    before any regex (a 6000-word script × a 60 kB article)."""
    if not page_text or not words:
        return []
    toks = [PI._tok(w["w"]) for w in words]
    folded, back = PI._fold_map(page_text)
    have = set(re.findall(r"[a-z0-9]+", folded.lower()))
    ok = [bool(t) and all(p in have for p in t.split("-") if p) for t in toks]
    out, used = [], set()
    for n in range(7, 1, -1):
        for i in range(0, max(0, len(words) - n + 1)):
            if not all(ok[i:i + n]) or any(k in used for k in range(i, i + n)):
                continue
            seg = toks[i:i + n]
            content = [t for t in seg if len(t) >= 4 and t not in PI.STOP and t not in PI.COMMON]
            if not content or (len(content) < 2 and max(len(t) for t in content) < 6) or seg[-1] in PI.STOP \
                    or (seg[0] in PI.STOP and n == 2):
                continue
            rx = r"(?<![A-Za-z0-9])" + r"[\s\W_]{1,3}".join(re.escape(t).replace(r"\-", r"[-‐-― ]?") for t in seg) \
                + r"(?![A-Za-z0-9])"
            m = re.search(rx, folded, re.I)
            if m and m.end() > m.start():
                out.append((i, n, page_text[back[m.start()]:back[m.end() - 1] + 1].strip()))
                used.update(range(i, i + n))
    return sorted(out, key=lambda x: (-x[1], -len(x[2]), x[0]))


# ── subjects (named people / brands) ──────────────────────────────────────────────────────────────────────────────
_UP = "A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽĄĆĘŁŃŚŹŻÄÖÜ"
_CAPRUN = re.compile(rf"(?<![\w@#$])[{_UP}][\w'’&.-]*(?:\s+[{_UP}][\w'’&.-]*){{0,3}}")
_LEAD = {"the", "a", "an", "der", "die", "das", "ein", "eine", "le", "la", "les", "el", "un", "i", "my", "we", "he",
         "she", "it", "this", "that", "jak", "proc", "kdo", "co", "jak", "dlaczego", "warum", "wie", "why", "how", "what",
         "who", "when", "ale", "a", "v", "na", "to", "ten", "ta", "kdyz", "but", "and", "so", "then", "in", "on", "at"}


def _compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", PI._fold(s))


def _same(a: str, b: str) -> bool:
    """Same name / handle ("MrBeast" ~ "@MrBeast" ~ "Mr Beast"), or one contains the other (≥ 4 letters)."""
    x, y = _compact(a), _compact(b)
    if not x or not y:
        return False
    return x == y or (min(len(x), len(y)) >= 4 and (x in y or y in x))


def _camel(tok: str) -> bool:
    return bool(re.search(r"[a-z][A-Z]", tok) or re.fullmatch(rf"[{_UP}0-9]{{2,6}}", tok) or re.search(r"-[A-Z]", tok))


def names_in(title: str, script: str, n: int = 3) -> list:
    """The film's named people / brands by a cheap regex: runs of Capitalised words (2-4, not sentence-initial),
    camelCase / CAPS tokens (MrBeast, PewDiePie, T-Series) and capitalised title words the script also capitalises —
    ranked by how often the script names them (title names first)."""
    script = script or ""
    counts, first = {}, {}

    def runs(text: str) -> list:
        out = []
        for m in _CAPRUN.finditer(text):
            before = text[:m.start()].rstrip()
            # a run never crosses a sentence end ("… Donaldson. He …"); a sentence's first word may be no name
            # ("Pak MrBeast koupil"): a sentence-initial run counts as itself (≥ 2 words / camelCase, not led by a
            # stop word) AND as its tail
            for si, seg in enumerate(re.split(r"(?<=[.!?…])\s+", m.group(0))):
                ws = [w for w in (w.strip(".’'-&…,") for w in seg.split()) if w]
                n0 = len(ws)
                while ws and ws[0].lower() in _LEAD:
                    ws = ws[1:]
                if not ws:
                    continue
                initial = (si > 0 or not before or before[-1] in ".!?:;\"“„«(\n—–-…") and len(ws) == n0
                if not initial or len(ws) >= 2 or _camel(ws[0]):
                    out.append(" ".join(ws))
                if initial and len(ws) >= 2:
                    out.append(" ".join(ws[1:]))
        return out

    def generic(r: str) -> bool:                                 # "Twitch Streamer" is a kind of person, not one
        return all(_RX_STRONG.fullmatch(PI._fold(w)) or _RX_WEAK.fullmatch(PI._fold(w)) for w in r.split())

    for r in runs(script):
        if len(r.split()) >= 2 or _camel(r):
            counts[r] = counts.get(r, 0) + 1
            first.setdefault(r, len(first))
    lower_title = []
    for r in runs(title or "") + [w for w in re.findall(r"\S+", title or "") if _camel(w.strip(",.:!?…"))]:
        r = r.strip(",.:!?…")
        if not r or r.lower() in _LEAD or generic(r):
            continue
        hits = len(re.findall(r"(?<![\w])" + re.escape(r) + r"(?![\w])", script)) if script else 1
        if hits or len(r.split()) >= 2 or _camel(r):
            lower_title.append(r)
    ranked = sorted(counts, key=lambda r: (-counts[r], first[r]))
    out = []
    for r in lower_title + [r for r in ranked if counts[r] >= 2 and not generic(r)]:
        if not any(_same(r, o) for o in out) and len(_compact(r)) >= 2:
            out.append(r)
        if len(out) >= n:
            break
    return out


def _subjects(title: str, script: str, people=None, subjects=None, n: int = 3) -> list:
    """[{name, handles}] — subjects param, else title names, people (the inventory's), script names."""
    handles = re.findall(r"(?<![\w.])@([A-Za-z0-9_]{2,15})\b", script or "")
    out = []

    def add(name, hs=None):
        name = str(name or "").strip()
        if not name or any(_same(name, o["name"]) for o in out):
            return
        own = [h for h in handles if _same(h, name)]
        guess = re.sub(r"[^A-Za-z0-9_]", "", name)
        hs = list(hs or []) + own + ([guess] if 2 <= len(guess) <= 15 else [])
        out.append({"name": name, "handles": list(dict.fromkeys(h.lstrip("@") for h in hs if h))})

    for s in subjects or []:
        if isinstance(s, dict):
            add(s.get("name"), s.get("handles"))
        else:
            add(s)
    if not out:
        auto = names_in(title, script, n)
        title_names = [a for a in auto if PI._fold(a) in PI._fold(title or "")]
        for a in title_names:
            add(a)
        for p in people or []:
            add(p)
        for a in auto:
            add(a)
    return out[:n]


# ── time-boxed calls ──────────────────────────────────────────────────────────────────────────────────────────────
def _bounded(fn, *a, timeout: float = 60.0, default=None, what: str = "", log=print, **kw):
    """fn(*a, **kw) in a daemon thread, at most `timeout` seconds; `default` on a timeout or an error (logged)."""
    box = {}

    def run():
        try:
            box["v"] = fn(*a, **kw)
        except BaseException as e:                               # noqa: BLE001
            box["e"] = e

    th = threading.Thread(target=run, daemon=True, name=f"social:{what}")
    th.start()
    th.join(max(0.1, timeout))
    if th.is_alive():
        log(f"    social pages: {what} timed out after {timeout:.0f}s")
        return default
    if "e" in box:
        log(f"    social pages: {what} failed ({type(box['e']).__name__}: {str(box['e'])[:100]})")
        return default
    return box.get("v", default)


def _hl():
    import headlines                                             # the HEADLINES DLC (numpy / PIL at import)
    return headlines


def _wiki_url(topic: str, lang: str) -> str:
    return PI.wiki_url(topic, lang)


def _fetch_text(url: str) -> str:
    """The page's text by plain HTTP (no browser) — a pre-filter only: '' when it cannot be read."""
    import requests
    try:
        r = requests.get(url, headers={"User-Agent": pagecap.UA, "Accept-Language": "en-US,en;q=0.8"}, timeout=12,
                         allow_redirects=True)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", "html"):
            return ""
        h = re.sub(r"(?is)<(script|style|noscript|svg|template)\b.*?</\1>", " ", r.text[:2_000_000])
        return re.sub(r"\s+", " ", _html.unescape(re.sub(r"(?s)<[^>]+>", " ", h))).strip()[:200_000]
    except Exception:                                            # noqa: BLE001
        return ""


def _yt_handle_ok(handle: str, name: str) -> bool:
    """A free check: youtube.com/<handle> answers 200 and its channel title is the subject's name."""
    import requests
    try:
        r = requests.get(f"https://www.youtube.com/{handle}", timeout=15, allow_redirects=True,
                         headers={"User-Agent": pagecap.UA, "Accept-Language": "en"},
                         cookies={"CONSENT": "YES+cb", "SOCS": "CAI"})
        if r.status_code != 200:
            return False
        m = re.search(r'<meta property="og:title" content="([^"]+)"', r.text) or \
            re.search(r"<title>(.*?) - YouTube</title>", r.text)
        return bool(m) and _same(_html.unescape(m.group(1)), name)
    except Exception:                                            # noqa: BLE001
        return False


def _video_handle(vid: str) -> str:
    """The @handle of a video's channel (YouTube oEmbed via ytdata.resolve — free, no key)."""
    try:
        import ytdata
        return str((ytdata.resolve(f"https://www.youtube.com/watch?v={vid}") or {}).get("handle") or "")
    except Exception:                                            # noqa: BLE001
        return ""


def _clips(job) -> list:
    try:
        rows = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
        return [r for r in rows if isinstance(r, dict) and r.get("video")] if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


_QUOTED = re.compile(r"[\"“„«»]([^\"“”„«»\n]{6,140})[\"”“»«]")
_VIDURL = re.compile(r"(?:youtube\.com/(?:watch\?v=|shorts/|live/)|youtu\.be/)([\w-]{11})")


def _named_videos(script: str, clips: list, n: int = 2) -> list:
    """[(video id, title, channel)] the script names: a YouTube URL, or a quoted title that is one of the film's own
    footage videos (youtube/clips.json — no search, no cost)."""
    out = [(v, "", "") for v in _VIDURL.findall(script or "")]
    seen_t = {}
    for r in clips:
        t = str(r.get("title") or "")
        if t and r["video"] not in seen_t:
            seen_t[r["video"]] = (t, str(r.get("channel") or ""))
    for q in _QUOTED.findall(script or ""):
        qt = [x for x in (PI._tok(w) for w in q.split()) if x]
        if len(qt) < 2:
            continue
        best, bs = None, 0.0
        for vid, (t, ch) in seen_t.items():
            tt = [x for x in (PI._tok(w) for w in t.split()) if x]
            if not tt:
                continue
            common = len(set(qt) & set(tt))
            sc = min(common / len(set(qt)), common / len(set(tt)) + 0.25)
            if sc > bs:
                best, bs = (vid, t, ch), sc
        if best and bs >= 0.7:
            out.append(best)
    res, seen = [], set()
    for v in out:
        if v[0] not in seen:
            seen.add(v[0])
            res.append(v)
    return res[:n]


def _count(s: str) -> float:
    m = re.search(r"([\d.,]+)\s*([KMB])?", str(s or ""), re.I)
    if not m:
        return 0.0
    try:
        v = float(m.group(1).replace(",", ""))
    except ValueError:
        return 0.0
    return v * {"k": 1e3, "m": 1e6, "b": 1e9}.get((m.group(2) or "").lower(), 1.0)


def _date(s: str) -> str:
    """'2024-06-02T…' / 'Wed, 15 Oct 2026 12:00:00 GMT' / 'June 2, 2024' / 'Oct 5, 2024' → 'YYYY-MM-DD' ('' else)."""
    import datetime as dt
    s = str(s or "").strip()
    if re.match(r"\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(s).date().isoformat()
    except Exception:                                            # noqa: BLE001
        pass
    for f in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return dt.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            continue
    return ""


# ── captures (one gated browser) ──────────────────────────────────────────────────────────────────────────────────
_JS_ROOT = """/*root*/ () => { for (const s of ['#mw-content-text', 'article', 'main', '[role=main]']) {
  const e = document.querySelector(s); if (e && (e.innerText || '').length > 400) return s; } return 'body'; }"""
_JS_TEXT = "/*text*/ (s) => ((document.querySelector(s) || document.body).innerText || '').slice(0, 120000)"
_JS_H1 = "/*h1*/ () => { const h = document.querySelector('h1'); return h ? ((h.innerText || '').trim().split('\\n')[0] || '') : ''; }"
_JS_DOCH = "/*doch*/ () => Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0)"
_JS_FIND = "(a) => window.__pc.find(a[0], a[1], 0)"


class _Skip(Exception):
    """A page that is not used (prints no phrase, a broken / foreign page)."""


def _css() -> str:
    try:
        return _hl().HIDE_CSS + PI.CSS                            # consent / ad / newsletter overlays hidden too
    except Exception:                                            # noqa: BLE001
        return PI.CSS


def _cap_text_page(b, url: str, out: Path, sc: _Script, shows: str = "") -> tuple:
    """An article / wiki page captured round the first narration phrase it prints (DOM-measured: 'hl' = the printed
    words; 'headline' = its h1 when in the picture). Raises _Skip when it prints none."""
    texts, got = {}, {}

    def actions(pg):
        pg.evaluate(pagecap.JS_HELPERS)
        root = pg.evaluate(_JS_ROOT) or "body"
        txt = pg.evaluate(_JS_TEXT, root) or ""
        for i, n, needle in phrases(txt, sc.words)[:8]:
            r = pg.evaluate(_JS_FIND, [root, needle])
            if r and (r.get("box") or [0, 0, 0, 0])[2] > 0:
                texts["hl"] = (root, needle)
                got.update(i=i, n=n, needle=needle)
                break
        if not got:
            raise _Skip("prints no phrase of the narration")
        h1 = str(pg.evaluate(_JS_H1) or "").strip()
        if h1 and h1 != got["needle"]:
            texts["headline"] = ("h1", h1[:300])

    def clip(pg, m):
        x, y, w, h = m["boxes"]["hl"]
        doc_h = max(float(pg.evaluate(_JS_DOCH) or 1500), y + h + 600.0)
        hb = (m.get("boxes") or {}).get("headline")
        if hb and hb[1] < y and y + h - hb[1] < 1250:             # the headline above in reach: both in the picture
            top = max(0.0, hb[1] - 140.0)
        else:
            top = max(0.0, min(y - 520.0, doc_h - 1500.0))
        return [0, top, 1600, min(1500.0, doc_h - top)]

    cap = b.capture(url, out, theme="light", css=_css(), wait_s=4.0, actions=actions, texts=texts, clip=clip,
                    shows=shows or f"{url} — the printed phrase the narrator says")
    return cap, got


def _inside(r, W, H, tol=2.0) -> bool:
    return len(r) >= 4 and r[2] > 0 and r[3] > 0 and r[0] >= -tol and r[1] >= -tol and r[0] + r[2] <= W + tol \
        and r[1] + r[3] <= H + tol


def _sidecar(png: Path) -> dict:
    try:
        return json.loads(Path(str(png) + ".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _tidy(meta: dict) -> bool:
    """Drops the boxes / words / chars / lines that lie outside the picture (a page clipped round its phrase) —
    a template must never aim at a box the picture does not show. True when something changed."""
    W, H = (meta.get("size") or [0, 0])[:2]
    if not W or not H:
        return False
    changed = False
    for k, r in list((meta.get("boxes") or {}).items()):
        if not _inside(r, W, H):
            meta["boxes"].pop(k)
            changed = True
    for grp in ("words", "chars", "lines"):
        for k, v in list((meta.get(grp) or {}).items()):
            keep = [q for q in v or [] if _inside(q, W, H)]
            if len(keep) != len(v or []):
                changed = True
                if keep and grp != "words":
                    meta[grp][k] = keep
                else:                                            # a phrase is all its words or nothing
                    meta[grp].pop(k)
                    if grp == "words":
                        for g2 in ("boxes", "chars", "lines"):
                            (meta.get(g2) or {}).pop(k, None)
    return changed


def _record(kind: str, png: Path, sc: _Script, *, who: str = "", date: str = "", subject: str = "", text: str = "",
            got: dict = None, extra: dict = None) -> dict:
    """The inventory record of one capture (its sidecar tidied; 'hl' aliased to the text key that prints the
    narration's phrase when the capture has none)."""
    meta = _sidecar(png)
    changed = _tidy(meta)
    texts = meta.get("texts") or {}
    words = meta.get("words") or {}
    best = None                                                  # (i, n, needle, key)
    if got and got.get("needle"):
        best = (got["i"], got["n"], got["needle"], "hl")
    else:
        pool = [(k, str(v)) for k, v in texts.items() if v]
        if kind == "tweet" and meta.get("text"):
            pool.insert(0, ("hl" if "hl" in words else "", str(meta["text"])))
        for k, t in pool:
            ph = phrases(t, sc.words)
            if ph and (best is None or (ph[0][1], len(ph[0][2])) > (best[1], len(best[2]))):
                best = ph[0] + (k,)
        if best and "hl" not in words and best[3] in words:      # the marker on the line that prints it
            for grp in ("boxes", "words", "chars", "lines", "texts"):
                g = meta.get(grp) or {}
                if best[3] in g:
                    g["hl"] = g[best[3]]
            changed = True
    if changed:
        Path(str(png) + ".json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    words = meta.get("words") or {}
    keys = sorted(set(meta.get("boxes") or {}) | {k for k, v in words.items() if v})
    rec = {"kind": kind, "src": str(png), "url": meta.get("url", ""), "keys": keys,
           "chars": sorted(k for k, v in (meta.get("chars") or {}).items() if v), "parts": bool(meta.get("parts")),
           "phrase": best[2] if best else "", "who": who, "date": date, "subject": subject, "text": (text or "")[:240],
           "size": meta.get("size"), "theme": meta.get("theme", ""), "captured": meta.get("captured", "")}
    if best:
        sp = sc.span(best[0], best[1])
        if sp:
            rec.update({"w0": sp[0], "w1": sp[1], "s": sp[2], "e": sp[3]})
        more = []                                                # the other places the script says the same words
        for i, n, needle in phrases(best[2], sc.words):
            if n == best[1] and i != best[0]:
                sp2 = sc.span(i, n)
                if sp2:
                    more.append([sp2[0], sp2[1]])
        if more:
            rec["spans"] = more[:5]
    if meta.get("length"):
        rec["length"] = int(meta["length"])
    rec.update(extra or {})
    return rec


def _key(title: str, script: str) -> str:
    return hashlib.sha1(f"{title}\n{script}".encode("utf-8")).hexdigest()[:16]


def _cached(inv_f: Path, key: str = ""):
    """The saved inventory (records whose capture still exists), or None to research (again): another script /
    title (inventory_meta.json key), every capture trashed, or an empty research older than EMPTY_TTL_S."""
    try:
        rows = json.loads(inv_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(rows, list):
        return None
    try:
        made = json.loads(inv_f.with_name("inventory_meta.json").read_text(encoding="utf-8"))
        if key and made.get("key") and made["key"] != key:
            return None
    except (OSError, ValueError, AttributeError):
        pass
    keep = [r for r in rows if isinstance(r, dict) and r.get("src") and Path(str(r["src"])).exists()]
    if rows and not keep:
        return None                                              # the captures were trashed: research again
    if not rows and time.time() - inv_f.stat().st_mtime > EMPTY_TTL_S:
        return None
    return keep


def _save(inv_f: Path, rows: list, key: str = "") -> None:
    inv_f.parent.mkdir(parents=True, exist_ok=True)
    tmp = inv_f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, inv_f)
    try:
        inv_f.with_name("inventory_meta.json").write_text(json.dumps({"key": key, "made": time.time(), "n": len(rows)}),
                                                         encoding="utf-8")
    except OSError:
        pass


def research(engine, job, title: str, script: str, people=None, subjects=None, log=print, max_items: int = 8,
             force: bool = False) -> list:
    """Real X posts, YouTube channel / watch pages, news articles and the Wikipedia article of a modern film's
    subjects, captured as real page images → inventory records [{id, kind, src, url, keys, chars, parts, phrase,
    w0, w1, s, e, who, date, subject, text, …}] (job/xedit/pages/inventory.json; captures in …/pages/inv/).
    Cached: a second call returns the saved inventory without capturing (force=True researches again)."""
    job = Path(job)
    folder = job / "xedit" / "pages"
    inv_dir, inv_f = folder / "inv", folder / "inventory.json"
    if os.environ.get("XEDIT_SOCIAL", "1") == "0":
        return []
    key = _key(title, script or "")
    if not force:
        got = _cached(inv_f, key)
        if got is not None:
            log(f"xedit social pages: {len(got)} saved page(s) / post(s) (inventory.json)")
            return got
    t_start = time.time()
    budget = float(os.environ.get("XEDIT_SOCIAL_BUDGET_S") or 720)
    deadline = t_start + budget
    script = script or ""
    lc, _lname = PI._lang_of(engine, job)
    sc = _Script(script, job)
    subs = _subjects(title, script, people, subjects)
    topic = PI.topic_of(title)
    log(f"xedit social pages: researching {', '.join(s['name'] for s in subs) or topic} ({lc})")
    mv = engine if engine is not None and hasattr(engine, "claude_research") else None

    # (a) X posts — the subject's own account first; find_tweets verifies each through oEmbed
    tweets, seen_ids = [], set()
    t_tw = time.time() + min(300.0, budget * 0.4)
    for k, s in enumerate(subs):
        left = t_tw - time.time()
        if left < 10:
            break
        rows = _bounded(pagecap.find_tweets, s["name"], topic, n=3 if k == 0 else 2, handles=s["handles"], mv=mv,
                        timeout=min(150.0, left), default=[], what=f"X posts of {s['name']}", log=log) or []
        for r in rows:
            m = pagecap.STATUS_RE.search(str(r.get("url") or ""))
            if not m or m.group(2) in seen_ids:
                continue
            seen_ids.add(m.group(2))
            tweets.append(dict(r, subject=s["name"], sid=m.group(2)))
    tweets.sort(key=lambda r: (not r.get("own"), subs.index(next(s for s in subs if s["name"] == r["subject"]))))

    # (b) YouTube — a channel page for a subject with a verifiable handle; the watch page of a video the script names
    clips = _clips(job)
    channels = []
    for s in subs[:2]:
        if time.time() > deadline - 60:
            break
        cand, why = [], {}
        for h in re.findall(r"(?<![\w.])@([\w.\-]{3,30})", script):
            if _same(h, s["name"]):
                cand.append("@" + h)
                why.setdefault("@" + h, "script")
        for r in clips:
            if r.get("channel") and _same(str(r["channel"]), s["name"]):
                h = _bounded(_video_handle, r["video"], timeout=20, default="", what="channel of a footage video", log=log)
                if h:
                    cand.append(h)
                    why.setdefault(h, "footage")
                break
        for h in [t.get("handle") for t in tweets if t.get("subject") == s["name"] and t.get("own")] + s["handles"]:
            if h:
                cand.append("@" + str(h).lstrip("@"))
        for h in list(dict.fromkeys(cand))[:3]:
            if why.get(h) or _bounded(_yt_handle_ok, h, s["name"], timeout=20, default=False, what=f"YouTube {h}", log=log):
                channels.append({"handle": h, "subject": s["name"], "why": why.get(h, "name")})
                break
    videos = [{"vid": v, "title": t, "channel": ch} for v, t, ch in _named_videos(script, clips)]

    # (c) news + (d) Wikipedia — kept only when they print a phrase of the script (plain-HTTP pre-filter first)
    news, seen_u, seen_d = [], set(), set()
    try:
        H = _hl()
    except Exception as e:                                       # noqa: BLE001
        H = None
        log(f"    social pages: no news search ({type(e).__name__})")
    queries = list(dict.fromkeys([topic] + [s["name"] for s in subs[:2]]))
    fetched = 0
    for lang in list(dict.fromkeys([lc, "en"])):
        for q in queries:
            if H is None or time.time() > deadline - 120 or len(news) >= 8:
                break
            for r in _bounded(H.bing_news, q, lang, 8, timeout=25, default=[], what=f"news '{q[:40]}'", log=log) or []:
                u = str(r.get("url") or "")
                dom = re.sub(r"^www\.", "", (re.match(r"https?://([^/]+)", u) or [None, ""])[1].lower())
                if not u or u in seen_u or dom in seen_d or re.search(r"(^|\.)(x|twitter|youtube|youtu)\.(com|be)$", dom):
                    continue
                if len(news) >= 8 or fetched >= 20 or time.time() > deadline - 120:
                    break
                seen_u.add(u)
                fetched += 1
                txt = _bounded(_fetch_text, u, timeout=15, default="", what="article text", log=log) or ""
                if len(txt) >= 1500 and not phrases(txt, sc.words):
                    continue                                     # the server's own text prints no narration phrase
                seen_d.add(dom)
                news.append(dict(r, lang=lang))
    wikis = []
    main = subs[0]["name"] if subs else topic
    for lang in list(dict.fromkeys([lc, "en"])):
        u = _bounded(_wiki_url, main, lang, timeout=20, default="", what="Wikipedia", log=log) or ""
        if u:
            txt = _bounded(_fetch_text, u, timeout=15, default="", what="Wikipedia text", log=log) or ""
            if not (len(txt) >= 1500 and not phrases(txt, sc.words)):
                wikis.append({"url": u, "lang": lang})
                break

    cands = ([("tweet", t) for t in tweets] + [("youtube_channel", c) for c in channels]
             + [("youtube_watch", v) for v in videos] + [("news", n_) for n_ in news] + [("wiki", w) for w in wikis])
    if not cands:
        log("xedit social pages: nothing real found to capture")
        _save(inv_f, [], key)
        return []
    quota = {"tweet": max(2, round(max_items * 0.4)), "youtube_channel": 1, "youtube_watch": 1, "news": 3, "wiki": 1}
    tries = {"news": 6, "wiki": 2}
    records, count, tried, done = [], {}, {}, set()
    inv_dir.mkdir(parents=True, exist_ok=True)
    with pagecap.Browser() as b:
        for pass_ in (1, 2):
            for j, (kind, c) in enumerate(cands):
                if len(records) >= max_items or time.time() > deadline:
                    break
                if j in done or (pass_ == 1 and count.get(kind, 0) >= quota.get(kind, 1)) \
                        or tried.get(kind, 0) >= tries.get(kind, 99):
                    continue
                done.add(j)
                tried[kind] = tried.get(kind, 0) + 1
                try:
                    rec = _capture_one(b, kind, c, inv_dir, sc, log)
                except _Skip as e:
                    log(f"    social pages: {kind} {str(c.get('url') or c.get('handle') or c.get('vid'))[:70]} dropped — {e}")
                    continue
                except Exception as e:                           # noqa: BLE001 - deleted / private / unreachable
                    log(f"    social pages: {kind} {str(c.get('url') or c.get('handle') or c.get('vid'))[:70]} "
                        f"dropped — {type(e).__name__}: {str(e)[:100]}")
                    continue
                if rec:
                    rec = dict({"id": f"pg{len(records) + 1}"}, **rec)
                    records.append(rec)
                    count[kind] = count.get(kind, 0) + 1
    _save(inv_f, records, key)
    log(f"xedit social pages: {len(records)} real page(s) / post(s) in {time.time() - t_start:.0f}s — "
        + ", ".join(f"{r['id']} {r['kind']} {r.get('who') or ''}".strip() for r in records))
    return records


def _capture_one(b, kind: str, c: dict, inv_dir: Path, sc: _Script, log) -> dict:
    if kind == "tweet":
        png = inv_dir / f"tw_{c['sid']}.png"
        cap = b.tweet(c["url"], png, theme="dark")
        if not str(cap.get("text") or cap.get("text_rendered") or "").strip() and not cap.get("boxes"):
            raise _Skip("an empty post card")
        handle = str(cap.get("handle") or c.get("handle") or "")
        return _record("tweet", png, sc, who=f"@{handle}" if handle else str(cap.get("author") or ""),
                       date=_date(cap.get("date_rendered")) or _date(cap.get("date") or c.get("date")),
                       subject=c.get("subject", ""), text=str(cap.get("text") or c.get("text") or ""),
                       extra={"author": cap.get("author") or c.get("author") or "", "own": bool(c.get("own"))})
    if kind == "youtube_channel":
        h = c["handle"]
        png = inv_dir / f"ytc_{re.sub(r'[^A-Za-z0-9_.-]', '', h.lstrip('@')) or 'channel'}.png"
        cap = b.youtube_channel(h, png, theme="dark")
        bx, tx = cap.get("boxes") or {}, cap.get("texts") or {}
        if not (bx.get("header") or bx.get("avatar")):
            raise _Skip("no channel header (a missing / foreign page)")
        if c.get("why") == "name" and _count(tx.get("subs")) < 100_000:
            raise _Skip(f"{h}: under 100K subscribers — not taken for {c.get('subject')}'s own channel")
        return _record("youtube_channel", png, sc, who=str(tx.get("handle") or h), subject=c.get("subject", ""),
                       text=str(tx.get("subs") or ""))
    if kind == "youtube_watch":
        png = inv_dir / f"ytw_{c['vid']}.png"
        cap = b.youtube_watch(c["vid"], png)
        tx = cap.get("texts") or {}
        if not (cap.get("boxes") or {}).get("player") or not str(tx.get("title") or "").strip():
            raise _Skip("no player / title (unavailable or private video)")
        return _record("youtube_watch", png, sc, who=c.get("channel") or "", date=_date(tx.get("date")),
                       subject=c.get("channel") or "", text=str(tx.get("title") or c.get("title") or ""))
    if kind in ("news", "wiki"):
        u = c["url"]
        png = inv_dir / f"{'news' if kind == 'news' else 'wiki'}_{hashlib.sha1(u.encode()).hexdigest()[:10]}.png"
        cap, got = _cap_text_page(b, u, png, sc)
        meta = cap.get("texts") or {}
        who = str(c.get("outlet") or "") if kind == "news" else "Wikipedia"
        if not who:
            who = re.sub(r"^www\.", "", (re.match(r"https?://([^/]+)", u) or [None, ""])[1])
        rec = _record(kind, png, sc, who=who, date=_date(c.get("date")) if kind == "news" else "",
                      text=str(meta.get("headline") or c.get("title") or ""), got=got)
        if "hl" not in rec["keys"]:
            raise _Skip("the printed phrase lies outside the picture")
        return rec
    raise _Skip(f"unknown kind {kind}")


# ── which PAGES templates a record fills ──────────────────────────────────────────────────────────────────────────
_TPLS: dict = {}
_FALLBACK = {                                                    # when library/pages.json cannot be read
    "pages.marker_read": {"page": {"hl"}}, "pages.photo_card": {"page": {"hl"}}, "pages.quote_select": {"page": {"quote"}},
    "pages.whip_pair": {"page": {"hl"}, "page2": {"hl"}}, "pages.date_headline": {"page": {"headline"}},
    "pages.headline_brush": {"page": {"headline"}}, "pages.portrait_reveal": {"page": {"avatar"}},
    "pages.date_portrait_open": {"page": {"avatar"}}, "pages.number_count": {"page": {"num", "parts"}},
    "pages.strike_correction": {"page": {"hl", "strike", "circle"}}, "pages.title_type": {"page": {"title", "chars:title"}},
    "pages.censor_scroll": {"page": {"quote", "blur0"}}, "pages.scan_closeup": {"page": {"figure"}, "scan": {"hl"}},
    "pages.post_over_page": {"page": {"hl"}, "post": {"hl", "kind:tweet"}},
    "pages.progress_race": {"page": {"bar", "dur", "player", "parts", "kind:youtube_watch"}},
}


def _family(fam: str) -> dict:
    if fam not in _TPLS:
        try:
            rows = json.loads((LIB / f"{fam}.json").read_text(encoding="utf-8"))
            _TPLS[fam] = {t["id"]: t for t in rows if isinstance(t, dict) and t.get("id")}
        except (OSError, ValueError, KeyError, TypeError):
            _TPLS[fam] = {}
    return _TPLS[fam]


def _tid(template) -> str:
    if isinstance(template, dict):
        return str(template.get("id") or "")
    t = str(template or "").replace("template:", "")
    return t if "." in t else "pages." + t


def slot_needs(slot: dict) -> set:
    """The capture keys one document slot reads, from its definition: the quoted box / words keys of its doc
    (not 'optional …' ones, not '… for the edit option', not the 'blurN' placeholder), focus_box, '+ parts' →
    'parts', 'chars' → 'chars:<key>', 'pagecap.tweet / youtube_watch capture' → 'kind:<kind>'."""
    doc = str(slot.get("doc") or "")
    need = set()
    km = re.search(r"pagecap\.(tweet|youtube_watch|youtube_channel)\b", doc)
    if km:
        need.add("kind:" + km.group(1))
    if re.search(r"\bhi-res scan\b", doc, re.I):                  # a scan of the document — never a web capture
        need.add("kind:scan")
    for m in re.finditer(r"'([A-Za-z][\w]*)'", doc):
        k = m.group(1)
        if re.fullmatch(r"[a-z]+N", k):                          # 'blurN' — the range's placeholder
            continue
        before = doc[max(0, m.start() - 16):m.start()].lower()
        stop = doc.find(";", m.end())
        after = doc[m.end():stop if stop >= 0 else len(doc)].lower()
        if "optional" in before or re.search(r"\bfor the [\w ]+ option\b", after):
            continue
        need.add(k)
    if slot.get("focus_box"):
        need.add(str(slot["focus_box"]))
    if re.search(r"\bparts\b", doc):
        need.add("parts")
    if re.search(r"\bchars\b", doc):
        need |= {"chars:" + k for k in list(need) if ":" not in k and k != "parts"}
    return need


def _doc_slots(template) -> dict:
    """{slot: needs} of a template's required picture slots a capture can fill (PAGES: document slots; other families
    — META phones / web cards: document or non-kit photo slots, no key needs)."""
    tid = _tid(template)
    tpl = template if isinstance(template, dict) else _family(tid.split(".", 1)[0]).get(tid)
    if not tpl:
        return {k: set(v) for k, v in _FALLBACK.get(tid, {}).items()}
    pages = tid.startswith("pages.")
    out = {}
    for name, s in (tpl.get("slots") or {}).items():
        if not isinstance(s, dict) or s.get("kit"):
            continue
        typ = s.get("type")
        if typ == "document" and (s.get("required") or not pages):
            out[name] = slot_needs(s) if pages else set()
        elif not pages and typ == "photo" and s.get("required"):
            out[name] = set()
    return out


def _anchor(slots: dict) -> str:
    """The template's most demanding capture slot (post_over_page → 'post', progress_race → 'page')."""
    return max(slots, key=lambda k: (len([t for t in slots[k] if t.startswith("kind:")]), len(slots[k]),
                                     -list(slots).index(k))) if slots else ""


def needs_of(template_id, slot: str = None) -> set:
    """What a capture must carry to fill the template (its anchor slot, or `slot`): box / word keys ('hl',
    'headline', 'bar' …), 'parts', 'chars:<key>', 'kind:<tweet|youtube_watch|…>'."""
    slots = _doc_slots(template_id)
    return set(slots.get(slot if slot else _anchor(slots), set()))


def _rec_view(rec: dict) -> tuple:
    keys, chars, parts = rec.get("keys"), rec.get("chars"), rec.get("parts")
    if keys is None and rec.get("src"):                           # an older record: read its sidecar
        meta = _sidecar(Path(str(rec["src"])))
        keys = sorted(set(meta.get("boxes") or {}) | set(meta.get("words") or {}))
        chars = sorted(k for k, v in (meta.get("chars") or {}).items() if v)
        parts = bool(meta.get("parts"))
    return set(keys or ()), set(chars or ()), bool(parts)


def _meets(rec: dict, need: set) -> bool:
    if not isinstance(rec, dict) or not rec.get("src"):
        return False
    keys, chars, parts = _rec_view(rec)
    for t in need:
        if t.startswith("kind:"):
            if rec.get("kind") != t[5:]:
                return False
        elif t == "parts":
            if not parts:
                return False
        elif t.startswith("chars:"):
            if t[6:] not in chars:
                return False
        elif t not in keys:
            return False
    return True


def slots_for(record: dict, template) -> list:
    """The template's capture slots this record can fill."""
    return [k for k, need in _doc_slots(template).items() if _meets(record, need)]


def fits(record: dict, template, slot: str = None) -> bool:
    """Can this capture be the template's page? (its anchor slot — the post of post_over_page, the watch page of
    progress_race — or `slot`). A whole template's assignment: can_fill()."""
    slots = _doc_slots(template)
    if not slots:
        return False
    k = slot if slot else _anchor(slots)
    return k in slots and _meets(record, slots[k])


def can_fill(template, records: list):
    """{slot: record id} filling every required capture slot of the template with DIFFERENT records (the most
    constrained slot first), or None."""
    slots = _doc_slots(template)
    if not slots:
        return None
    order = sorted(slots, key=lambda k: (-len([t for t in slots[k] if t.startswith("kind:")]), -len(slots[k])))
    used, out = set(), {}
    for k in order:
        r = next((r for r in records or [] if r.get("id") not in used and _meets(r, slots[k])), None)
        if r is None:
            return None
        used.add(r.get("id"))
        out[k] = r.get("id")
    return out


def templates_for(record: dict) -> list:
    """The PAGES template ids this record can anchor."""
    return [tid for tid in (_family("pages") or {t: {} for t in _FALLBACK}) if fits(record, tid)]


def _relevant_keys() -> set:
    out = set()
    for tid in _family("pages") or _FALLBACK:
        for need in _doc_slots(tid).values():
            out |= {t for t in need if ":" not in t and t != "parts"}
    return out | {"title", "text", "avatar", "subs"}


def inventory_lines(records: list) -> str:
    """One line per record for the director prompt:
    pg1  tweet  @MrBeast 2024-05-01  https://x.com/…  prints: "…"  w120-w131  keys: hl  fits: marker_read, post_over_page"""
    rel = _relevant_keys()
    rows = []
    for r in records or []:
        if not isinstance(r, dict):
            continue
        head = "  ".join(x for x in (str(r.get("id") or ""), str(r.get("kind") or ""),
                                     " ".join(x for x in (str(r.get("who") or ""), str(r.get("date") or "")) if x)) if x)
        bits = [head, str(r.get("url") or "")]
        if r.get("phrase"):
            bits.append(f'prints: "{str(r["phrase"])[:90]}"')
            if r.get("w0") is not None:
                bits.append(f"w{r['w0']}-w{r['w1']}" + (f" (+{len(r['spans'])} more)" if r.get("spans") else ""))
        if r.get("text") and str(r.get("text")) != str(r.get("phrase")):
            t = re.sub(r"\s+", " ", str(r["text"])).strip()
            bits.append(f'shows: "{t[:90]}{"…" if len(t) > 90 else ""}"')
        if not r.get("phrase") and r.get("subject"):
            bits.append(f"about: {r['subject']}")
        keys, _chars, parts = _rec_view(r)
        ks = sorted(k for k in keys if k in rel)
        bits.append("keys: " + (",".join(ks) or "-") + (" +parts" if parts else ""))
        if r.get("length"):
            bits.append(f"length {int(r['length'])}s")
        tp = []                                                  # anchored templates; a second slot as name(slot)
        for tid in (_family("pages") or _FALLBACK):
            sl = slots_for(r, tid)
            if sl:
                nm = tid.split(".", 1)[1]
                tp.append(nm if _anchor(_doc_slots(tid)) in sl else f"{nm}({'/'.join(sl)})")
        bits.append("fits: " + (", ".join(tp) if tp else "META photo / screen slots"))
        rows.append("  ".join(b for b in bits if b))
    return "\n".join(rows)


def main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="social_pages")
    sub = ap.add_subparsers(dest="cmd")
    a1 = sub.add_parser("modern"); a1.add_argument("title"); a1.add_argument("--script", default="")
    a2 = sub.add_parser("lines"); a2.add_argument("job")
    a3 = sub.add_parser("needs"); a3.add_argument("template"); a3.add_argument("--slot")
    a = ap.parse_args(argv)
    if a.cmd == "modern":
        print(json.dumps({"modern": modern_topic(a.title, a.script), "score": modern_score(a.title, a.script)}))
    elif a.cmd == "lines":
        print(inventory_lines(json.loads((Path(a.job) / "xedit" / "pages" / "inventory.json").read_text(encoding="utf-8"))))
    elif a.cmd == "needs":
        print(sorted(needs_of(a.template, a.slot)), {k: sorted(v) for k, v in _doc_slots(a.template).items()})
    else:
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
