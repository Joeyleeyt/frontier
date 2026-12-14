"""intros/whois/pages.py — the real pages of the P12 WHO IS intro, found and photographed automatically.

    find(mv, who, key, work, lang="en", log=print, aliases=None, about="") ->
        {"heads": [H1, H2, H3, H4], "post": R or None, "notes": [...]}

H1 = a headline with the person's NAME (box black), H2 = the name on another outlet in another font (box red),
H3 = a headline with the KEY word (box black), H4 = the key word on another outlet (box red), R = a public forum / Q&A
page whose title has the key word (box black). Every slot: {"png", "json", "box", "url", "outlet", "headline", "spares"}.
The PNG is DSF 6, 1440 CSS px wide, clipped 160 CSS px above the headline's first line to 260 below its last; the JSON
has key_rects, key_ink_rects, line_rects, standfirst_rects (PNG px), url, outlet, headline_text, font_family, ...

How (learned on "Kim Yo Jong" / "powerful", 2026-10-15):
* search: Bing News RSS (free, no key), the language's market (en-US, cs-CZ, pl-PL, de-DE) plus site: searches on
  outlets whose pages photograph well; English pages when the language has too few. Forum posts: Quora (searched in
  the browser) and Hacker News (Algolia API). Reddit, X, Facebook… are never used (they answer with bot checks).
* capture (pagecap.py): one Chromium for the whole batch, inside the machine's GPU lock, time-boxed. A page that shows
  a bot check, a paywall or another headline is skipped. Consent banners are hidden, never accepted.
* picking rules: the boxed word must sit MID-LINE (words on both sides; a key that starts or ends its line loses to any
  mid-line one), the name on ONE line, a LIGHT page (dark pages only as a last resort), glyphs >= 60 px tall at DSF 6,
  no photo behind the headline, the page must name the person (and mention `about`'s words, so namesakes drop out),
  four different outlets and four different fonts; H3 prefers a condensed face, H4 a bold sans. Each slot keeps spares.
* cache: everything lives under `work` (search answers, photographs, picks) — a re-run costs nothing.
* env: WHOIS_PAGES_BUDGET_S (default 480), WHOIS_PAGES_LOCK_WAIT_S (600), WHOIS_PAGES_NO_LOCK=1 when the caller already
  holds the GPU lock (the lock is a flock: taking it twice in one process would wait for itself), WHOIS_PAGES_OFFLINE=1
  to re-pick from the cache only (no browser, no lock).

CLI (from ~/Desktop/Frontier):  python3 -m intros.whois.pages "Sam Altman" --key powerful --work /tmp/x
                                [--lang en] [--aliases "Samuel Altman"] [--about "OpenAI chief executive"] [--budget 480]
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import html as _html
import itertools
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import pagecap as PC

UA = PC.UA
BUDGET_S = 480                    # the whole call (search + photographs), seconds
LOCK_WAIT_S = 600                 # how long to wait for another job's browser to finish (then: cached pages only)
POST_RESERVE_S = 75               # the end of the budget is kept for the forum post
SEARCH_TTL_S = 7 * 86400
FAIL_TTL_S = 86400                # a page that failed is not retried for a day
MIN_INK_PX = 60                   # glyph height of the boxed word at DSF 6

MARKET = {"en": ("en", "US", "en-US"), "cs": ("cs", "CZ", "cs-CZ"), "pl": ("pl", "PL", "pl-PL"), "de": ("de", "DE", "de-DE")}
# outlets whose article pages photograph well (clean headline, no hard wall) — searched with site:
OUTLETS = {
    "en": ["cnn.com", "nypost.com", "foxnews.com", "thesun.co.uk", "aljazeera.com", "france24.com", "nbcnews.com",
           "cbsnews.com", "abcnews.go.com", "cnbc.com", "businessinsider.com", "fortune.com", "time.com", "newsweek.com",
           "theverge.com", "techcrunch.com", "axios.com", "bbc.com", "independent.co.uk", "express.co.uk",
           "dailymail.co.uk", "mirror.co.uk", "thedailybeast.com", "news.sky.com", "theguardian.com", "politico.com",
           "vox.com", "semafor.com", "scmp.com", "euronews.com", "dw.com", "ibtimes.co.uk"],
    "cs": ["novinky.cz", "idnes.cz", "seznamzpravy.cz", "irozhlas.cz", "aktualne.cz", "denik.cz", "blesk.cz",
           "ct24.ceskatelevize.cz", "echo24.cz", "forbes.cz", "e15.cz", "lidovky.cz", "info.cz", "reflex.cz", "extra.cz",
           "cnn.iprima.cz", "tn.nova.cz", "expres.cz"],
    "pl": ["onet.pl", "wp.pl", "interia.pl", "gazeta.pl", "tvn24.pl", "rmf24.pl", "polsatnews.pl", "wprost.pl",
           "fakt.pl", "rp.pl", "money.pl", "natemat.pl", "dziennik.pl", "o2.pl", "se.pl", "businessinsider.com.pl"],
    "de": ["spiegel.de", "zeit.de", "sueddeutsche.de", "bild.de", "welt.de", "n-tv.de", "t-online.de", "focus.de",
           "stern.de", "tagesschau.de", "handelsblatt.com", "merkur.de", "rnd.de", "watson.de", "tz.de", "faz.net"],
}
# never photographed: portals, socials (bot checks), hard paywalls, and outlets that refused headless Chromium on 10-15
SKIP = ("msn.com", "bing.com", "yahoo.com", "aol.com", "news.google.", "google.com", "youtube.com", "facebook.com",
        "x.com", "twitter.com", "instagram.com", "tiktok.com", "reddit.com", "linkedin.com", "pinterest.", "apple.news",
        "flipboard.com", "newsbreak.com", "ground.news", "inkl.com", "pressreader.com", "nytimes.com", "wsj.com", "ft.com",
        "bloomberg.com", "economist.com", "washingtonpost.com", "theathletic.com", "barrons.com", "newyorker.com",
        "telegraph.co.uk", "thetimes.co.uk", "thetimes.com", "haaretz.com", "theinformation.com", "reuters.com", "upi.com",
        "usnews.com", "kansascity.com", "miamiherald.com", "sacbee.com", "newsobserver.com", "charlotteobserver.com",
        "star-telegram.com", "mcclatchydc.com", "firstpost.com", "asiasociety.org", "thestandard.ke", "wikipedia.org",
        "quora.com", "news.ycombinator.com")
FORUM_SEL = {"quora.com": ".puppeteer_test_question_title", "news.ycombinator.com": "span.titleline > a"}
CONDENSED = re.compile(r"condensed|narrow|compressed|\bcond\b|bebas|oswald|thesun|knockout|druk|anton\b|league gothic|"
                       r"fjalla|pathway gothic|teko|antonio|six caps|big shoulders|alternate gothic|impact|"
                       r"tungsten|sharp grotesk.*(?:20|15)|gt america.*(?:cn|compressed)", re.I)
SERIF = re.compile(r"georgia|times|merriweather|lyon|droid ?serif|frank ruhl|newsreader|source ?serif|baskerville|cardo|"
                   r"tiempos|publico|guardian ?(?:egyptian|headline|text)|chronicle|miller|caslon|garamond|playfair|lora|"
                   r"noto ?serif|pt ?serif|domine|slab|bodoni|didot|century|cheltenham|imperial|reckless|canela|"
                   r"freight|sentinel|charter|tinos", re.I)
STOP = set("the and for that with was were are from this have has had his her its their into than then which who what "
           "when where after before about over also but not all one two she him they them there these those been being "
           "would could should will just only very more most some such while thus upon a an of in on to is as at by "
           "former current chief known best".split())


# ════════════════════════════════════════════════════════════════════════════
# small helpers
# ════════════════════════════════════════════════════════════════════════════
def _fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _domain(url: str) -> str:
    return re.sub(r"^www\.", "", urllib.parse.urlparse(url).netloc.lower())


def _site(dom: str) -> str:
    """The registrable part (cnn.com, bbc.co.uk) — two pages on one outlet count as one outlet."""
    parts = dom.split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "ac", "gov") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _skip(url: str) -> bool:
    d = _domain(url)
    return any(d == s or d.endswith("." + s) or (s.endswith(".") and s in d) for s in SKIP)


def _js_escape(s: str) -> str:
    """Escape for a JS RegExp with the u flag (no identity escapes of non-syntax characters)."""
    return re.sub(r"([\^$\\.*+?()\[\]{}|/])", r"\\\1", s)


def _name_js(names: list) -> str:
    alts = []
    for n in names:
        toks = [t for t in re.split(r"[\s\-‐‑]+", n.strip()) if t]
        if toks:
            alts.append(r"[\s\-‐‑]*".join(_js_escape(t) for t in toks))
    alts = sorted(set(alts), key=len, reverse=True)
    return r"(?<![\p{L}\p{N}])(?:" + "|".join(alts) + r")(?![\p{L}\p{N}])"


def _stem(word: str, lang: str) -> tuple:
    """(stem, how many letters may follow): Czech/Polish/German inflect ("mocný" -> "mocného", "mächtig" -> "mächtigen"),
    so their last vowel goes and up to four letters may follow; English keeps the word (+3: "powerfully")."""
    if lang != "en" and len(word) > 4 and word[-1].lower() in "aeiouyáéíóúýěůąęó":
        return word[:-1], 4
    return word, (4 if lang != "en" else 3)


def _key_js(key: str, lang: str = "en") -> str:
    toks = [t for t in key.split() if t]
    if not toks:
        return ""
    stem, extra = _stem(toks[-1], lang)
    body = r"\s+".join([_js_escape(t) for t in toks[:-1]] + [_js_escape(stem)])
    return r"(?<![\p{L}\p{N}])" + body + r"\p{L}{0,%d}(?![\p{L}\p{N}])" % extra


def _name_py(names: list):
    alts = []
    for n in names:
        toks = [t for t in re.split(r"[\s\-]+", _fold(n)) if t]
        if toks:
            alts.append(r"[\s\-]*".join(re.escape(t) for t in toks))
    return re.compile(r"\b(?:" + "|".join(sorted(set(alts), key=len, reverse=True)) + r")\b")


def _key_py(key: str, lang: str = "en"):
    toks = _fold(key).split()
    stem, extra = _stem(toks[-1], lang) if toks else ("", 3)
    return re.compile(r"\b" + r"\s+".join([re.escape(t) for t in toks[:-1]] + [re.escape(stem)]) + r"[a-z]{0,%d}\b" % extra)


def _cid(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:12]


def _get(url: str, timeout: float = 15.0, accept: str = "application/rss+xml,text/html,*/*") -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8", "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _family(ff: str) -> str:
    f = (ff or "").split(",")[0].strip().strip("\"'").lower()
    m = re.match(r"^__(.+?)_[0-9a-f]{5,}$", f)
    if m:
        f = m.group(1)
    return re.sub(r"[-_ ]?fallback$", "", f).strip()


FOREIGN_EN = set("le la les des du et un une pour avec sur dans contre selon sont est el los las del por para con una "
                 "que su sus der die das und mit fur von zu den dem ist il di della che per non em do da os na ao com "
                 "nie jest sie na za od jak co to se je ze ktery ktera".split())
THING_NOUNS = set("ai model models tool tools technology tech system systems chip chips weapon weapons computer computers "
                  "software machine machines government governments company companies than force forces engine".split())
PERSON_NOUNS = set("man woman person people figure figures ceo leader leaders executive sister brother boss billionaire "
                   "founder men women player voice name names insider operator dealmaker".split())


def _lang_ok(title: str, lang: str, names: list) -> bool:
    """For an English run: an English title (no accented letters outside the person's name, not two foreign function
    words). Other languages accept their own titles and English ones (the English fallback)."""
    if lang != "en":
        return True
    t = title
    for n in names:
        t = re.sub(re.escape(n), " ", t, flags=re.I)
    if re.search(r"[À-ÖØ-öø-ÿĀ-žА-я]", t):
        return False
    return sum(1 for w in _fold(t).split() if w in FOREIGN_EN) < 2


def _key_about_person(title: str, key_rx, name_rx) -> bool:
    """"most powerful people", "Altman is becoming … powerful", "powerful sister": the key word says something about a
    person, not about a thing ("powerful AI")."""
    t = _fold(title)
    m = key_rx.search(t)
    if not m:
        return False
    after = t[m.end():].split()[:3]
    before = t[:m.start()].split()
    if after and after[0] in THING_NOUNS:                  # "powerful AI", "powerful tool"
        return False
    if any(w in PERSON_NOUNS for w in after):
        return True
    return bool(name_rx.search(" ".join(before[-8:]))) and any(
        w in ("is", "more", "most", "so", "becoming", "become", "looks", "grows", "grown", "less", "be", "too")
        for w in before[-2:])


# ════════════════════════════════════════════════════════════════════════════
# SEARCH — Bing News RSS (market by language), site: searches, Hacker News; all cached under work/search
# ════════════════════════════════════════════════════════════════════════════
def _cached(work: Path, name: str, fn, ttl: float = SEARCH_TTL_S):
    p = work / "search" / f"{_cid(name)}.json"
    if p.exists() and time.time() - p.stat().st_mtime < ttl:
        try:
            return json.loads(p.read_text())["data"]
        except Exception:                                   # noqa: BLE001
            pass
    data = fn()
    if data:                                                # an empty answer may be a passing failure: ask again next time
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"query": name, "data": data}, ensure_ascii=False))
    return data


def bing_news(query: str, lang: str = "en") -> list:
    setlang, cc, mkt = MARKET.get(lang, MARKET["en"])
    try:
        x = _get("https://www.bing.com/news/search?format=rss&setlang=" + setlang + "&cc=" + cc + "&mkt=" + mkt +
                 "&count=30&q=" + urllib.parse.quote(query))
    except Exception:                                       # noqa: BLE001 - no answer is an empty answer
        return []
    out = []
    for it in re.findall(r"<item>(.*?)</item>", x, re.S):
        def tag(n):
            m = re.search(rf"<{n}>(.*?)</{n}>", it, re.S)
            return _html.unescape(m.group(1)).strip() if m else ""
        link = tag("link")
        url = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [link])[0]
        if url.startswith("http"):
            out.append({"title": re.sub(r"<[^>]+>", "", tag("title")), "url": url, "outlet": tag("News:Source"),
                        "date": tag("pubDate"), "q": query, "lang": lang})
    return out


def hn_stories(query: str) -> list:
    try:
        d = json.loads(_get("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
            {"query": query, "tags": "story", "hitsPerPage": 40}), accept="application/json"))
    except Exception:                                       # noqa: BLE001
        return []
    return [{"title": h.get("title") or "", "url": f"https://news.ycombinator.com/item?id={h['objectID']}",
             "outlet": "Hacker News", "points": h.get("points") or 0, "comments": h.get("num_comments") or 0}
            for h in d.get("hits", []) if h.get("title")]


def search(who: str, names: list, key: str, work: Path, lang: str, log) -> dict:
    """Candidate pages: {"name": [...], "key": [...], "forum": [...]} — titles checked, skipped domains dropped."""
    name_rx, key_rx = _name_py(names), _key_py(key, lang)
    surname = _fold(who).split()[-1] if _fold(who) else ""
    surname_rx = re.compile(r"\b" + re.escape(surname) + r"\b") if surname else None

    def run(queries, lg):
        with ThreadPoolExecutor(4) as ex:
            res = list(ex.map(lambda q: _cached(work, f"bing|{lg}|{q}", lambda: bing_news(q, lg)), queries))
        return [it for r in res for it in r]

    def collect(lg):
        qn = [n for n in names] + [f"{n} news" for n in names[:1]]
        qk = [f"{n} {key}" for n in names] + [f'"{key}" {names[0]}']
        sites = OUTLETS.get(lg, OUTLETS["en"])
        qk += [f"site:{d} {names[0]} {key}" for d in sites]
        qn += [f"site:{d} {names[0]}" for d in sites[:12]]
        return run(qn, lg), run(qk, lg)

    items_n, items_k = collect(lang)
    pools = {"name": {}, "key": {}}

    def add(items):
        for it in items:
            if _skip(it["url"]):
                continue
            t = _fold(it["title"])
            if len(t) < 20 or not _lang_ok(it["title"], lang, names):
                continue
            u = it["url"].split("#")[0]
            if name_rx.search(t):
                pools["name"].setdefault(u, it)
            if key_rx.search(t) and (name_rx.search(t) or (surname_rx and surname_rx.search(t))):
                pools["key"].setdefault(u, it)

    add(items_n + items_k)
    if lang != "en" and (len(pools["name"]) < 6 or len(pools["key"]) < 6):
        log(f"  pages: only {len(pools['name'])} name / {len(pools['key'])} key pages in '{lang}' — adding English pages")
        en_n, en_k = collect("en")
        add(en_n + en_k)
    # forum: Hacker News stories whose title has the key and the person
    forum = []
    for q in [f"{names[0]} {key}"] + [f"{n} {key}" for n in names[1:2]]:
        for h in _cached(work, f"hn|{q}", lambda q=q: hn_stories(q)):
            t = _fold(h["title"])
            if key_rx.search(t) and (name_rx.search(t) or (surname_rx and surname_rx.search(t))):
                forum.append(h)
    seen, forum_u = set(), []
    for h in sorted(forum, key=lambda h: -h["points"]):
        if h["url"] not in seen:
            seen.add(h["url"])
            forum_u.append(h)
    return {"name": list(pools["name"].values()), "key": list(pools["key"].values()), "forum": forum_u[:4]}


def _rank_title(it: dict, rx, preferred: set, name_rx=None) -> float:
    """Before any page is opened: the word mid-title, a 2-3 line length, an outlet known to photograph well, and for
    the key word: it describes the person."""
    t = _fold(it["title"])
    m = rx.search(t)
    s = 0.0
    if name_rx is not None and _key_about_person(it["title"], rx, name_rx):
        s += 1.5
    if m:
        s += 2 if m.start() > 3 and m.end() < len(t) - 3 else 0
    s += 1 if 45 <= len(t) <= 130 else 0
    s += 1 if _site(_domain(it["url"])) in preferred else 0
    return s


# ════════════════════════════════════════════════════════════════════════════
# THE MACHINE LOCK — the same lock file and memory rule as ~/pharos3d/gpulock.py, with a time limit
# ════════════════════════════════════════════════════════════════════════════
@contextlib.contextmanager
def machine_lock(name: str, wait_s: float, log):
    gl = None
    try:
        sys.path.insert(0, str(Path.home() / "pharos3d"))
        import gpulock as gl                                # noqa: F401  (Robin's machine-wide GPU lock)
    except Exception:                                       # noqa: BLE001
        gl = None
    finally:
        if sys.path and sys.path[0] == str(Path.home() / "pharos3d"):
            sys.path.pop(0)
    path = getattr(gl, "LOCK", None) or os.path.expanduser(os.environ.get("FRONTIER_RENDER_LOCK", ""))
    if not path or os.environ.get("WHOIS_PAGES_NO_LOCK") == "1":     # no machine lock here, or the caller holds it
        yield "nolock"
        return
    f = open(path, "a+")
    t0, said, got = time.time(), False, False
    while time.time() - t0 < wait_s:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            got = True
            break
        except BlockingIOError:
            if not said:
                f.seek(0)
                log(f"  pages: waiting for the GPU lock ({f.read().strip() or 'another job'})")
                said = True
            time.sleep(0.5)                                 # gpulock has no queue: poll often enough to get a turn
    if got and gl is not None:                              # gpulock's memory rule: level 1, or level 2 with >= 30 % free
        while time.time() - t0 < wait_s:
            lv = gl.pressure_level()
            if lv <= 1 or (lv == 2 and gl.free_percent() >= 30):
                break
            log(f"  pages: memory pressure level {lv}, waiting")
            time.sleep(5)
    if not got:
        f.close()
        yield False
        return
    try:
        f.seek(0)
        f.truncate()
        f.write(f"{name} pid {os.getpid()} since {time.strftime('%H:%M:%S')}\n")
        f.flush()
        yield True
    finally:
        f.seek(0)
        f.truncate()
        f.flush()
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


# ════════════════════════════════════════════════════════════════════════════
# PHOTOGRAPHS — one browser, time-boxed, cached per page
# ════════════════════════════════════════════════════════════════════════════
class _Browser:
    def __init__(self, log, gated: bool = True):
        self.log, self.pw, self.browser, self.gated = log, None, None, gated

    def get(self):
        if self.browser is None:
            from playwright.sync_api import sync_playwright
            gate = contextlib.nullcontext()
            if self.gated:                                  # no GPU lock on this computer: Frontier's own browser gate
                try:
                    import motion
                    gate = motion._PW_START
                except Exception:                           # noqa: BLE001
                    pass
            with gate:
                self.pw = sync_playwright().start()
            self.browser = self.pw.chromium.launch(args=["--disable-gpu", "--force-color-profile=srgb"])
        return self.browser

    def close(self):
        try:
            if self.browser is not None:
                self.browser.close()
            if self.pw is not None:
                self.pw.stop()
        except Exception:                                   # noqa: BLE001
            pass
        self.browser = self.pw = None


def _shoot(br: _Browser, work: Path, it: dict, kind: str, key_js: str, name_js: str, timeout_s: float) -> dict:
    """One page through the cache: work/cap/<id>.png + .json (a failure is remembered for a day)."""
    rx = name_js if kind == "name" else key_js
    cid = _cid(it["url"], rx, name_js, PC.DSF, PC.ABOVE, PC.BELOW)
    jp, pp = work / "cap" / f"{cid}.json", work / "cap" / f"{cid}.png"
    if jp.exists():
        rec = json.loads(jp.read_text())
        if rec.get("ok") and pp.exists():
            return rec
        if not rec.get("ok") and time.time() - jp.stat().st_mtime < FAIL_TTL_S:
            return rec
    jp.parent.mkdir(parents=True, exist_ok=True)
    rec = PC.capture(br.get(), it["url"], pp, key_re=rx, name_re=name_js, expect=it.get("title", ""),
                     sel=it.get("sel", ""), post=(kind == "post"), timeout_s=timeout_s)
    rec.update({"id": cid, "kind": kind, "key": "name" if kind == "name" else "key word",
                "search_title": it.get("title", ""), "search_outlet": it.get("outlet", "")})
    jp.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    return rec


def _quora_links(br: _Browser, query: str, key_rx, name_rx, surname_rx, log, guess: list = None) -> list:
    """Quora questions for `query`: Quora's own search page, then a Bing web search limited to quora.com. A page that
    answers with a bot check is skipped."""
    found = []
    urls = [("quora", "https://www.quora.com/search?type=question&q=" + urllib.parse.quote(query)),
            ("bing", "https://www.bing.com/search?setlang=en&cc=US&q=" + urllib.parse.quote("site:quora.com " + query))]
    for src, u in urls:
        ctx = br.get().new_context(viewport={"width": 1280, "height": 900}, user_agent=UA, locale="en-US")
        page = ctx.new_page()
        try:
            page.goto(u, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_timeout(2500)
            body = page.evaluate("() => (document.body.innerText || '').slice(0, 3000)")
            if PC.BOT_TITLE.search(page.title() or "") or PC.BOT_BODY.search(body or ""):
                log(f"  pages: {src} search answered with a bot check — skipped")
                continue
            links = page.evaluate("""() => [...document.querySelectorAll('a[href]')].map(a => ({href: a.href,
                                       text: (a.innerText || '').replace(/\\s+/g, ' ').trim()}))""")
            for a in links:
                h = a["href"]
                if src == "bing" and "bing.com/ck/" in h:
                    continue
                if not re.match(r"https://(www\.)?quora\.com/[A-Za-z0-9][^/?#]{8,}$", h.split("?")[0]):
                    continue
                if re.search(r"quora\.com/(profile|topic|search|answer|unanswered|spaces?|q/|about|careers|press)", h):
                    continue
                t = _fold(a["text"]) or _fold(h.rsplit("/", 1)[-1].replace("-", " "))
                if key_rx.search(t) and (name_rx.search(t) or (surname_rx and surname_rx.search(t))):
                    found.append({"title": a["text"] or h.rsplit("/", 1)[-1].replace("-", " "),
                                  "url": h.split("?")[0], "outlet": "Quora"})
        except Exception as e:                              # noqa: BLE001
            log(f"  pages: {src} search failed ({type(e).__name__})")
        finally:
            ctx.close()
        log(f"  pages: {src} search for Quora questions: {len(found)} with the key word")
        if found:
            break
    if not found and guess:                                 # questions people ask in this exact form
        for t in guess:
            found.append({"title": t, "url": "https://www.quora.com/" + re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-"),
                          "outlet": "Quora", "guessed": True})
    seen, out = set(), []
    for f in found:
        if f["url"] not in seen:
            seen.add(f["url"])
            out.append(f)
    return out[:4]


# ════════════════════════════════════════════════════════════════════════════
# PICKING — the rules, as code
# ════════════════════════════════════════════════════════════════════════════
def _lum(rgb) -> float:
    if not rgb:
        return 255.0
    r, g, b = rgb[:3]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _rgb(css: str):
    m = re.findall(r"[\d.]+", css or "")
    return [float(v) for v in m[:3]] if len(m) >= 3 else None


_KEY_RX = [None]                  # the key word's pattern for features() (set by find)


def features(rec: dict, names_rx, about_terms: list, surname_rx) -> dict:
    """What the rules look at, from one capture record."""
    f = {"ok": bool(rec.get("ok")), "why": []}
    if not f["ok"]:
        return f
    k = rec["key_rects"][0]
    ink = (rec.get("key_ink_rects") or [{}])[0]
    dsf = rec.get("dsf", 6)
    em = (rec.get("font_size_css") or 20) * dsf
    cy = k["y"] + k["h"] / 2
    line = min(rec["line_rects"], key=lambda l: abs(l["y"] + l["h"] / 2 - cy)) if rec["line_rects"] else k
    left, right = k["x"] - line["x"], (line["x"] + line["w"]) - (k["x"] + k["w"])
    f["mid"] = left >= 1.2 * em and right >= 1.2 * em
    f["edge_gaps"] = [round(left), round(right)]
    f["one_line"] = bool(rec.get("key_one_line"))
    f["ink_h"] = ink.get("h", 0)
    f["visible"] = bool(ink.get("h")) and rec.get("headline_opacity", 1) > 0.5
    bg = ink.get("bg_rgb") or rec.get("background_rgb_sampled")
    f["light"] = _lum(bg) >= 200 and _lum(_rgb(rec.get("color"))) < 140
    f["hero"] = bool(rec.get("hero_behind_headline"))
    col = _rgb(rec.get("color")) or [0, 0, 0]
    f["colored_text"] = (max(col) - min(col)) > 60          # e.g. the Guardian's dark-red opinion headlines
    f["lines"] = len(rec["line_rects"])
    fam = _family(rec.get("font_family"))
    f["font"] = fam
    f["site"] = _site(rec.get("domain") or _domain(rec["url"]))
    ff = rec.get("font_family") or ""
    fams = [x.strip().strip("\"'").lower() for x in ff.split(",") if x.strip()]
    first, generic = (fams[0] if fams else ""), (fams[-1] if fams else "")
    f["serif"] = bool(SERIF.search(first)) or generic == "serif" or ("serif" in first and "sans" not in first)
    try:
        f["weight"] = int(float(rec.get("font_weight") or 400))
    except ValueError:
        f["weight"] = 700 if "bold" in str(rec.get("font_weight")) else 400
    upper = (rec.get("text_transform") == "uppercase") or k["text"].isupper()
    aspect = (ink.get("w", 0) / max(1, len(k["text"].replace(" ", "")) * max(1, ink.get("h", 1)))) if ink.get("h") else 1
    f["condensed"] = bool(CONDENSED.search(ff)) or (not upper and aspect < 0.50)
    sfs = rec.get("standfirst_style") or {}
    sfc = _rgb(sfs.get("color"))
    f["standfirst"] = bool(rec.get("standfirst_rects"))
    f["grey_italic_sf"] = f["standfirst"] and (sfs.get("font_style") == "italic" or (sfc and 90 < _lum(sfc) < 190))
    head = _fold(rec.get("headline_text"))
    body = _fold(rec.get("body_text_sample"))
    f["names_in_head"] = bool(names_rx.search(head))
    f["surname_in_head"] = bool(surname_rx and surname_rx.search(head))
    f["name_mentions"] = len(names_rx.findall(body))
    f["about_ok"] = (not about_terms) or any(re.search(r"\b" + re.escape(t) + r"\b", body) for t in about_terms)
    f["person_ok"] = f["names_in_head"] or f["name_mentions"] >= 2
    f["key_about_person"] = _key_about_person(rec.get("headline_text", ""), _KEY_RX[0], names_rx) if _KEY_RX[0] else False
    return f


def score(f: dict, slot: str) -> float:
    if not f.get("ok"):
        return -99.0
    s = 0.0
    s += 3 if f["mid"] else -4                       # a key at the start or end of its line loses to any mid-line one
    s += 0 if f["one_line"] else -8
    s += 2 if f["light"] else -5                     # dark pages only as a last resort
    if f.get("colored_text"):                        # the box is drawn over the text: black/white text only
        s -= 6 if slot in ("H2", "H4") else 3
    s += 0 if f["ink_h"] >= MIN_INK_PX else -6
    s += -10 if f["hero"] or not f["visible"] else 0
    s += 1 if 2 <= f["lines"] <= 3 else 0
    s += 0 if f["about_ok"] else -6                  # a namesake or an off-topic page
    s += 0 if f["person_ok"] else -6
    if slot in ("H1", "H2"):
        s += 0 if f["serif"] else 1
        s += 0.5 if f["standfirst"] else 0
    elif slot in ("H3", "H4"):
        s += 2 if f["names_in_head"] else (1 if f["surname_in_head"] else 0)
        s += 2 if f.get("key_about_person") else 0
        if slot == "H3":
            s += 2.5 if f["condensed"] else 0
            s += 1 if f["grey_italic_sf"] else 0
        else:
            s += 1 if (not f["serif"] and f["weight"] >= 600) else 0
    elif slot == "R":
        s += 2 if f["names_in_head"] else 0
        s += 2 if f.get("key_about_person") else 0
    return s


def eligible(f: dict) -> bool:
    return (f.get("ok") and f["mid"] and f["one_line"] and f["light"] and f["ink_h"] >= MIN_INK_PX and not f["hero"]
            and f["visible"] and f["about_ok"] and f["person_ok"] and not f.get("colored_text"))


def pick(name_recs: list, key_recs: list, feats: dict) -> tuple:
    """(H1, H2, H3, H4) maximising the slot scores with four different outlets and fonts; a slot may be None when
    there are too few pages. Returns (picks, notes)."""
    notes = []
    N = sorted([r for r in name_recs if feats[r["id"]]["ok"]], key=lambda r: -score(feats[r["id"]], "H1"))[:14]
    K = sorted([r for r in key_recs if feats[r["id"]]["ok"]],
               key=lambda r: -max(score(feats[r["id"]], "H3"), score(feats[r["id"]], "H4")))[:16]

    def pairs(P, s1, s2):
        out = []
        for a, b in itertools.permutations(P, 2):
            fa, fb = feats[a["id"]], feats[b["id"]]
            pen = (4 if fa["site"] == fb["site"] else 0) + (1.5 if fa["font"] == fb["font"] else 0)
            out.append((score(fa, s1) + score(fb, s2) - pen, a, b))
        return sorted(out, key=lambda x: -x[0])[:60]

    best, best_s = None, -1e9
    for sn, a, b in pairs(N, "H1", "H2"):
        for sk, c, d in pairs(K, "H3", "H4"):
            four = (a, b, c, d)
            if len({x["id"] for x in four}) < 4:
                continue
            sites = {feats[x["id"]]["site"] for x in four}
            fonts = {feats[x["id"]]["font"] for x in four}
            sc = sn + sk - 4 * (4 - len(sites)) - 1.5 * (4 - len(fonts))
            if sc > best_s:
                best_s, best = sc, four
    if best is None:                                     # too few pages for a full set: fill what can be filled
        used, picks = set(), []
        for slot, P in (("H1", N), ("H2", N), ("H3", K), ("H4", K)):
            cand = [r for r in sorted(P, key=lambda r: -score(feats[r["id"]], slot)) if r["id"] not in used]
            picks.append(cand[0] if cand else None)
            if cand:
                used.add(cand[0]["id"])
        best = tuple(picks)
        notes.append("too few usable pages for a full set — " +
                     ", ".join(sl for sl, r in zip(("H1", "H2", "H3", "H4"), best) if r is None) + " empty"
                     if None in best else "too few pages for four different outlets")
    for slot, r in zip(("H1", "H2", "H3", "H4"), best):
        if r is None:
            continue
        f = feats[r["id"]]
        miss = [w for w, ok in (("key not mid-line", f["mid"]), ("dark page", f["light"]),
                                (f"glyphs {f['ink_h']} px < {MIN_INK_PX}", f["ink_h"] >= MIN_INK_PX),
                                ("name wraps", f["one_line"]), ("coloured headline text", not f.get("colored_text")),
                                ("namesake/off-topic risk", f["about_ok"] and f["person_ok"])) if not ok]
        if miss:
            notes.append(f"{slot}: best available still has: {', '.join(miss)}")
    picked = [r for r in best if r is not None]
    if len({feats[r["id"]]["site"] for r in picked}) < len(picked):
        notes.append("two slots share an outlet (not enough different outlets)")
    if len({feats[r["id"]]["font"] for r in picked}) < len(picked):
        notes.append("two slots share a font")
    if best[2] is not None and not feats[best[2]["id"]]["condensed"]:
        notes.append("H3: no condensed headline face among the pages found")
    return best, notes


# ════════════════════════════════════════════════════════════════════════════
# find()
# ════════════════════════════════════════════════════════════════════════════
def find(mv, who: str, key: str, work: Path, lang: str = "en", log=print, aliases: list = None, about: str = "") -> dict:
    """who = the person's name ("Kim Yo Jong"), aliases = other spellings ("Kim Yo-jong"), about = one line on who they
    are (rejects namesakes/off-topic pages), key = the key word the voice line says ("powerful").
    Returns {"heads": [H1, H2, H3, H4], "post": R or None, "notes": [...]} — each slot = {"png": path (DSF 6, clipped 160
    CSS px above the headline to 260 below), "json": path (key_rects, key_ink_rects, line_rects, standfirst_rects, url,
    outlet, headline_text, font_family …), "box": "black"|"red", "spares": [...]}. mv (make_video or None) is not needed:
    every choice here is a rule."""
    t0 = time.time()
    work = Path(work).expanduser()
    work.mkdir(parents=True, exist_ok=True)
    budget = float(os.environ.get("WHOIS_PAGES_BUDGET_S", BUDGET_S))
    deadline = t0 + budget
    names = [who] + [a for a in (aliases or []) if a and _fold(a) != _fold(who)]
    names_rx, key_rx = _name_py(names), _key_py(key, lang)
    _KEY_RX[0] = key_rx
    name_js, key_js = _name_js(names), _key_js(key, lang)
    surname = _fold(who).split()[-1] if _fold(who) else ""
    surname_rx = re.compile(r"\b" + re.escape(surname) + r"\b") if surname else None
    about_terms = [w for w in _fold(about).split() if len(w) >= 4 and w not in STOP and w not in _fold(" ".join(names)).split()]
    notes = []

    log(f"  pages: searching for {who!r} / {key!r} ({lang})")
    found = search(who, names, key, work, lang, log)
    preferred = {_site(d) for d in OUTLETS.get(lang, []) + OUTLETS["en"]}
    pool_n = sorted(found["name"], key=lambda it: -_rank_title(it, names_rx, preferred))
    pool_k = sorted(found["key"], key=lambda it: -_rank_title(it, key_rx, preferred, names_rx))

    def per_site(pool, cap):
        seen, out = {}, []
        for it in pool:
            s = _site(_domain(it["url"]))
            if seen.get(s, 0) < 2:
                seen[s] = seen.get(s, 0) + 1
                out.append(it)
        return out[:cap]

    pool_n, pool_k = per_site(pool_n, 14), per_site(pool_k, 18)
    (work / "candidates.json").write_text(json.dumps({"name": pool_n, "key": pool_k, "forum": found["forum"]},
                                                     indent=1, ensure_ascii=False))
    log(f"  pages: {len(pool_n)} name pages, {len(pool_k)} key-word pages, {len(found['forum'])} Hacker News posts")
    if len(pool_k) < 3:
        notes.append(f"few headlines with {key!r} ({len(pool_k)}) — consider another key word")

    recs_n, recs_k, recs_p, feats = [], [], [], {}
    queue = [x for pair in itertools.zip_longest([("name", it) for it in pool_n], [("key", it) for it in pool_k])
             for x in pair if x]

    def enough():
        ok_n = {feats[r["id"]]["site"] for r in recs_n if eligible(feats[r["id"]])}
        ok_k = {feats[r["id"]]["site"] for r in recs_k if eligible(feats[r["id"]])}
        cond = any(feats[r["id"]]["condensed"] and eligible(feats[r["id"]]) for r in recs_k)
        return len(ok_n) >= 4 and len(ok_k) >= 4 and (cond or time.time() > t0 + budget * 0.6)

    lock_wait = float(os.environ.get("WHOIS_PAGES_LOCK_WAIT_S", LOCK_WAIT_S))
    offline = os.environ.get("WHOIS_PAGES_OFFLINE") == "1"     # re-pick from the cache: no browser, no lock
    cached_only = False
    with (contextlib.nullcontext(False) if offline else machine_lock(f"whois_pages {who}", lock_wait, log)) as got:
        # holding the GPU lock (which already waited for memory) the browser starts at once; Frontier's gate (up to
        # 30 min for room) is only used where there is no GPU lock — never while holding one, which would block others
        br = _Browser(log, gated=(got == "nolock"))
        if not got:
            notes.append("offline: only pages already in the cache were used" if offline else
                         "the GPU lock stayed busy — only pages already in the cache were used")
            cached_only = True
        t_lock = time.time()
        deadline = max(deadline, t_lock + budget * 0.75)    # waiting for the lock does not eat the photographs' time
        try:
            for kind, it in queue:
                if enough() or time.time() > deadline - POST_RESERVE_S:
                    break
                rec = _shoot_cached_only(work, it, kind, key_js, name_js) if cached_only else \
                    _shoot(br, work, it, kind, key_js, name_js, timeout_s=min(30, max(8, deadline - time.time() - 60)))
                if rec is None:
                    continue
                feats[rec["id"]] = features(rec, names_rx, about_terms, surname_rx)
                (recs_n if kind == "name" else recs_k).append(rec)
                fe = feats[rec["id"]]
                log(f"  pages: {'ok ' if fe['ok'] else 'no '}{kind:4s} {_domain(it['url'])[:28]:28s} "
                    + (f"mid={fe['mid']} light={fe['light']} ink={fe['ink_h']} font={fe['font'][:22]}"
                       if fe["ok"] else rec.get("why", "")[:80]))
            # the forum post: Quora (searched in the browser) and Hacker News
            post_items = []
            if not cached_only and time.time() < deadline:
                guess = [f"How {key} is {who}", f"Why is {who} so {key}", f"Is {who} {key}"]
                post_items += [dict(q, sel=FORUM_SEL["quora.com"]) for q in
                               _quora_links(br, f"{who} {key}", key_rx, names_rx, surname_rx, log, guess=guess)[:3]]
            post_items += [dict(h, sel=FORUM_SEL["news.ycombinator.com"]) for h in found["forum"]]
            for it in post_items:
                if time.time() > deadline + 30:
                    break
                rec = _shoot_cached_only(work, it, "post", key_js, name_js) if cached_only else \
                    _shoot(br, work, it, "post", key_js, name_js, timeout_s=25)
                if rec is None:
                    continue
                feats[rec["id"]] = features(rec, names_rx, about_terms, surname_rx)
                recs_p.append(rec)
                fe = feats[rec["id"]]
                log(f"  pages: {'ok ' if fe['ok'] else 'no '}post {_domain(it['url'])[:28]:28s} "
                    + (f"mid={fe['mid']} ink={fe['ink_h']}" if fe["ok"] else rec.get("why", "")[:80]))
                if fe["ok"] and eligible(fe) and "quora" in fe["site"]:
                    break
        finally:
            br.close()

    best, pnotes = pick(recs_n, recs_k, feats)
    notes += pnotes
    out_dir = work / "slots"
    out_dir.mkdir(parents=True, exist_ok=True)

    used_spares = set()

    def slot_out(slot, rec, box, pool, taken_sites):
        f = feats[rec["id"]]
        spares = []
        for r in sorted((r for r in pool if r["id"] != rec["id"] and feats[r["id"]]["ok"] and r["id"] not in used_spares
                         and r["id"] not in picked_ids),
                        key=lambda r: -(score(feats[r["id"]], slot) - (3 if feats[r["id"]]["site"] in taken_sites else 0))):
            if len(spares) >= 2:
                break
            used_spares.add(r["id"])
            spares.append({"png": str(work / "cap" / f"{r['id']}.png"), "json": str(work / "cap" / f"{r['id']}.json"),
                           "url": r["url"], "outlet": r.get("outlet"), "headline": r.get("headline_text"),
                           "score": round(score(feats[r["id"]], slot), 2)})
        png, js = out_dir / f"{slot}.png", out_dir / f"{slot}.json"
        src = work / "cap" / f"{rec['id']}.png"
        if png.exists() or png.is_symlink():
            png.unlink()
        try:
            os.link(src, png)
        except OSError:
            shutil.copy2(src, png)
        j = dict(rec)
        j.pop("body_text_sample", None)
        j.update({"slot": slot, "box": box, "features": f, "score": round(score(f, slot), 2), "spares": spares})
        js.write_text(json.dumps(j, indent=1, ensure_ascii=False))
        return {"slot": slot, "png": str(png), "json": str(js), "box": box, "url": rec["url"], "outlet": rec.get("outlet"),
                "headline": rec.get("headline_text"), "key_rect": rec["key_rects"][0], "font": f["font"],
                "score": round(score(f, slot), 2), "spares": spares}

    picked_ids = {r["id"] for r in (best or ()) if r is not None}
    heads = []
    if best:
        taken = {feats[r["id"]]["site"] for r in best if r is not None}
        for slot, rec, box, pool in zip(("H1", "H2", "H3", "H4"), best, ("black", "red", "black", "red"),
                                        (recs_n, recs_n, recs_k, recs_k)):
            if rec is not None:
                heads.append(slot_out(slot, rec, box, pool, taken))
    post = None
    okp = sorted([r for r in recs_p if feats[r["id"]]["ok"]],
                 key=lambda r: -(score(feats[r["id"]], "R") + (1 if "quora" in feats[r["id"]]["site"] else 0)))
    if okp:
        post = slot_out("R", okp[0], "black", recs_p, set())
        fp = feats[okp[0]["id"]]
        if not eligible(fp):
            notes.append("R: the best forum page still breaks a rule (mid-line / size / light)")
    else:
        notes.append("R: no forum page with the key word in its title could be photographed (Quora/HN)")
    res = {"who": who, "key": key, "lang": lang, "heads": heads, "post": post, "notes": notes,
           "seconds": round(time.time() - t0, 1), "captured": len(recs_n) + len(recs_k) + len(recs_p)}
    (work / "pages.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    try:
        if heads or post:
            res["sheet"] = str(sheet(res, work / "sheet.jpg"))
    except Exception as e:                                  # noqa: BLE001 - a missing contact sheet never fails the call
        notes.append(f"contact sheet failed: {e}")
    log(f"  pages: done in {res['seconds']} s — " + ", ".join(f"{h['slot']}={h['outlet']}" for h in heads)
        + (f", R={post['outlet']}" if post else ", no R"))
    return res


def _shoot_cached_only(work: Path, it: dict, kind: str, key_js: str, name_js: str):
    rx = name_js if kind == "name" else key_js
    jp = work / "cap" / f"{_cid(it['url'], rx, name_js, PC.DSF, PC.ABOVE, PC.BELOW)}.json"
    if jp.exists():
        rec = json.loads(jp.read_text())
        if rec.get("ok") and jp.with_suffix(".png").exists():
            return rec
    return None


# ════════════════════════════════════════════════════════════════════════════
# CONTACT SHEET — every pick and spare, key rect red, headline lines blue
# ════════════════════════════════════════════════════════════════════════════
def sheet(res: dict, out: Path, W: int = 860) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    def font(sz):
        for f in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"):
            try:
                return ImageFont.truetype(f, sz)
            except OSError:
                pass
        return ImageFont.load_default()

    items = []
    for s in res["heads"] + ([res["post"]] if res.get("post") else []):
        items.append((s["slot"], s["png"], s["json"], s["box"]))
        for i, sp in enumerate(s.get("spares", [])):
            items.append((f"{s['slot']} spare {i + 1}", sp["png"], sp["json"], "grey"))
    tiles = []
    for label, png, js, box in items:
        j = json.loads(Path(js).read_text())
        im = Image.open(png).convert("RGB")
        sc = W / im.width
        t = im.resize((W, max(1, round(im.height * sc))), Image.LANCZOS)
        d = ImageDraw.Draw(t)
        for r in j.get("line_rects", []):
            d.rectangle([r["x"] * sc, r["y"] * sc, (r["x"] + r["w"]) * sc, (r["y"] + r["h"]) * sc], outline=(40, 110, 255), width=1)
        for r in j.get("key_rects", []):
            d.rectangle([r["x"] * sc - 1, r["y"] * sc - 1, (r["x"] + r["w"]) * sc + 1, (r["y"] + r["h"]) * sc + 1],
                        outline=(255, 0, 0), width=3)
        lab = Image.new("RGB", (W, 40), (20, 20, 20))
        ld = ImageDraw.Draw(lab)
        ld.text((8, 2), f"{label} [{box}]  {j.get('outlet', '')}"[:80], font=font(16), fill=(255, 230, 0))
        ld.text((8, 22), f"{_family(j.get('font_family'))} {j.get('font_weight')}  {j.get('headline_text', '')}"[:120],
                font=font(12), fill=(220, 220, 220))
        tile = Image.new("RGB", (W, t.height + 40))
        tile.paste(lab, (0, 0))
        tile.paste(t, (0, 40))
        tiles.append(tile)
    cols = 3
    rows = [tiles[i:i + cols] for i in range(0, len(tiles), cols)]
    hs = [max(t.height for t in r) for r in rows]
    canvas = Image.new("RGB", (cols * W + (cols + 1) * 8, sum(hs) + (len(rows) + 1) * 8), (60, 60, 60))
    y = 8
    for r, h in zip(rows, hs):
        x = 8
        for t in r:
            canvas.paste(t, (x, y))
            x += W + 8
        y += h + 8
    canvas.save(out, quality=85)
    return out


def _cli():
    import argparse
    ap = argparse.ArgumentParser(description="P12 WHO IS: find and photograph the real pages (H1-H4 + R)")
    ap.add_argument("who")
    ap.add_argument("--key", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--aliases", default="", help="other spellings, comma-separated")
    ap.add_argument("--about", default="", help="one line on who the person is (rejects namesakes)")
    ap.add_argument("--budget", type=float, default=None, help=f"seconds for the whole call (default {BUDGET_S})")
    a = ap.parse_args()
    if a.budget:
        os.environ["WHOIS_PAGES_BUDGET_S"] = str(a.budget)
    try:
        os.nice(10)                                         # the browser inherits it
    except OSError:
        pass
    res = find(None, a.who, a.key, Path(a.work), lang=a.lang, aliases=[s.strip() for s in a.aliases.split(",") if s.strip()],
               about=a.about)
    for s in res["heads"] + ([res["post"]] if res["post"] else []):
        print(f"{s['slot']:3s} {s['box']:5s} {s['outlet'][:24]:24s} {s['font'][:22]:22s} score={s['score']:5.1f} | "
              f"{s['headline'][:90]}\n    {s['url']}\n    key {s['key_rect']} | {s['png']}")
    for n in res["notes"]:
        print("note:", n)
    print("sheet:", res.get("sheet"), "| pages.json:", Path(a.work) / "pages.json", f"| {res['seconds']} s")


if __name__ == "__main__":
    _cli()
