#!/usr/bin/env python3
"""xedit/pages_intro.py — the PAGES cold open (Robin 10-15: "dej to do enginu jako styl na intra").

The film's first sentence(s) open on REAL captured pages (xedit/pagecap.py): the topic's Wikipedia article and the
official pages about it (archives.gov, presidential libraries, .gov / .mil, museums, the Library of Congress), every
highlight on the word the narrator is saying at that moment. No retyped text, no invented pages: a page is used only
when its own text contains a phrase of the narration, and the marker / brush lands on exactly those printed words.

    comps = build(engine, job, title, log)      # [] when no page answers the narration (the director plans as before)

Two library templates (library/pages.json) are used here:
  pages.date_headline   the spoken date types in over a blurred real photo, the camera dives onto the page and a red
                        brush wipes the printed phrase as the narrator says it (dur chosen so the brush = the word)
  pages.marker_read     the page tilted in 3D, a marker grows over the printed phrase word by word on the voice
                        (the highlighter's per-word times are the voice's word times: spec_of injects them)
The PAGES look is the only second look a film may carry, and only here (the cold open). Captures cached in
job/xedit/pages/ (+ the sidecar boxes pagecap measured); every page goes to the credits (url + capture time).
"""
from __future__ import annotations

import json
import os
import shutil
import hashlib
import re
import time
from pathlib import Path

ALLOWED = re.compile(r"(^|\.)(wikipedia\.org|archives\.gov|loc\.gov|si\.edu|jfklibrary\.org|history\.state\.gov|"
                     r"[a-z0-9-]+\.gov|[a-z0-9-]+\.mil|un\.org|nato\.int|europeana\.eu|nationalarchives\.gov\.uk|"
                     r"iwm\.org\.uk|[a-z0-9-]*library\.org|[a-z0-9-]*museum\.org|[a-z0-9-]*museum\.[a-z]{2,3})$", re.I)
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/141.0.0.0 Safari/537.36")
PCACHE = Path.home() / ".frontier" / "pages_cache"            # R7: page texts and captures shared across videos
CAP_V = "r6-clip"                                              # bump when the capture method changes

# page chrome hidden BEFORE the screenshot (never painted over afterwards): sticky headers, cookie / consent banners
CSS = """
.vector-sticky-header, #vector-sticky-header, .vector-page-toolbar, #siteNotice, .mw-dismissable-notice, #centralNotice,
#onetrust-consent-sdk, #onetrust-banner-sdk, .cc-window, .cookie-banner, .cookie-notice, #cookie-notice, #cookieConsent,
[id*="cookie-banner"], [class*="cookie-banner"], [aria-label*="cookie" i][role="dialog"], .usa-banner, #usa-banner,
.alert-banner, .site-alert, .modal-backdrop, [role="dialog"][aria-modal="true"] { display: none !important; }
html, body { overflow-x: clip !important; }
"""
# (R5: `overflow-x: hidden` on html AND body made the body its own scroll box — html's scrollHeight became the 900 px
#  viewport and a full-page screenshot of a phrase deep in a Wikipedia article came out blank; `clip` hides the same
#  sideways overflow without making a scroll box)
STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "at", "for", "by", "with", "from", "that", "this",
        "was", "were", "is", "are", "be", "been", "it", "its", "his", "her", "their", "as", "but", "not", "had", "has",
        "have", "he", "she", "they", "we", "you", "i", "so", "than", "then", "there", "what", "which", "who"}
COMMON = {"something", "nothing", "anything", "everything", "should", "would", "could", "might", "there", "these",
          "those", "where", "when", "while", "later", "earlier", "days", "years", "weeks", "months", "hours", "time",
          "after", "before", "about", "against", "between", "into", "over", "under", "every", "other", "another", "first",
          "second", "last", "next", "only", "also", "even", "still", "just", "very", "much", "many", "more", "most",
          "some", "such", "same", "made", "make", "said", "says", "told", "went", "came", "took", "gave", "being",
          "have", "having", "will", "shall", "must", "never", "always", "world", "people", "thing", "things", "back",
          "down", "away", "through", "without", "within", "two", "three", "four", "five", "began", "became"}
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
DATE_RX = re.compile(rf"\b({MONTHS})\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b", re.I)
MAX_S = 12.5                    # the cold open's reach (seconds of narration)


def _fold(s: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()


def _tok(w: str) -> str:
    return re.sub(r"[^a-z0-9-]", "", _fold(w)).strip("-")


def topic_of(title: str) -> str:
    t = re.split(r"[:–—|]", str(title or ""))[0]
    t = re.sub(r"^\s*(the|a|an)\s+", "", t, flags=re.I).strip()
    return t or str(title or "")


def wiki_url(topic: str, lang: str = "en") -> str:
    """The topic's Wikipedia article in `lang` (opensearch: the first exact-ish title)."""
    import requests
    try:
        r = requests.get(f"https://{lang}.wikipedia.org/w/api.php", params={"action": "opensearch", "search": topic, "limit": 3,
                                                                      "namespace": 0, "format": "json"},
                         headers={"User-Agent": "Frontier-XEDIT/1.0 (documentary research)"}, timeout=20)
        d = r.json()
        urls = d[3] if isinstance(d, list) and len(d) > 3 else []
        return urls[0] if urls else ""
    except Exception:                                            # noqa: BLE001
        return ""


def _lang_of(engine, job) -> tuple:
    """(code, English name) of the narration — job/language.json through engine.video_language; ("en", "English")."""
    try:
        import langs
        nm = engine.video_language("", job) if hasattr(engine, "video_language") else ""
        return (langs.code(nm) or "en"), (langs.name(nm) or "English")
    except Exception:                                            # noqa: BLE001
        return "en", "English"


def wiki_topics(engine, title: str, head: str, lang_name: str, n: int = 3, log=print) -> list:
    """Exact titles of Wikipedia articles in the narration's language that the cold open is about (10-16: a title like
    "Armáda, která rozhodne, kdo bude vládnout po Kim Čong-unovi" is no article — "Korejská lidová armáda" is)."""
    if engine is None or not hasattr(engine, "claude"):
        return []
    ask = (f"Name up to {n} EXISTING articles of the {lang_name} Wikipedia about the subject of this film's opening — its "
           f"main organisation, person, place or event — by their exact {lang_name} article titles.\nFilm title: "
           f"\"{title}\"\nIts first sentences: \"{head[:500]}\"\nReturn ONLY JSON: {{\"titles\": [\"…\"]}}")
    try:
        step = getattr(engine, "claude_step", None)
        if step:
            with step("xedit.pages"):
                txt = engine.claude(ask, getattr(engine, "UTILITY_MODEL", "claude-sonnet-5"), max_tokens=600)
        else:
            txt = engine.claude(ask, getattr(engine, "UTILITY_MODEL", "claude-sonnet-5"), max_tokens=600)
        m = re.search(r"\{.*\}", str(txt or ""), re.S)
        got = json.loads(m.group(0)).get("titles") if m else []
        return [str(t).strip() for t in got if str(t).strip()][:n] if isinstance(got, list) else []
    except Exception as e:                                       # noqa: BLE001
        log(f"    pages intro: no {lang_name} article titles ({str(e)[:90]})")
        return []


def official_urls(engine, topic: str, line: str, n: int = 3, log=print) -> list:
    """Official pages about the topic (archives / presidential libraries / .gov / museums) found by the engine's Claude
    with web search; only allowed domains, each answering HTTP 200."""
    if engine is None or not hasattr(engine, "claude_research"):
        return []
    ask = (f"Find up to {n * 2} OFFICIAL web pages about {topic}: the U.S. National Archives (archives.gov), "
           f"presidential libraries (e.g. jfklibrary.org), history.state.gov, the Library of Congress, other .gov / .mil "
           f"sites, or national museums. Prefer pages whose own text describes this: \"{line[:300]}\". "
           f"Reply with ONLY the full URLs, one per line, that you actually saw. No commentary.")
    try:
        txt = engine.claude_research(ask) or ""
    except Exception as e:                                       # noqa: BLE001
        log(f"    pages intro: research failed ({str(e)[:100]})")
        return []
    out = []
    import requests
    from urllib.parse import urlparse
    for u in re.findall(r"https?://[^\s<>\"')\]]+", txt):
        u = u.rstrip(".,;")
        host = urlparse(u).hostname or ""
        if not ALLOWED.search(host) or "wikipedia.org" in host or u in out:
            continue
        try:
            r = requests.get(u, headers={"User-Agent": UA}, timeout=20, allow_redirects=True)
            if r.status_code == 200 and "text/html" in r.headers.get("content-type", ""):
                out.append(u)
        except Exception:                                        # noqa: BLE001
            continue
        if len(out) >= n:
            break
    return out


def _window(words: list, sents: list) -> int:
    """Index of the last word of the cold open: MAX_S seconds of narration from its FIRST word (v4: a 9 s archive
    soundbite opened the film, the narration began at 9.3 s)."""
    end, first = 0, float(words[0].get("s") or 0) if words else 0.0
    for i, w in enumerate(words):
        if float(w.get("s") or 0) > first + MAX_S:
            break
        end = i
    return end


def _fold_map(text: str) -> tuple:
    """(text folded to ASCII like _tok, index of each folded character in `text`): a phrase is matched without its
    diacritics and highlighted as printed — the folded tokens never matched "Korejská" on a Czech page (10-16)."""
    out, back = [], []
    for k, ch in enumerate(text):
        for c in (_fold(ch) if ord(ch) > 127 else ch):
            out.append(c)
            back.append(k)
    return "".join(out), back


def _phrases(page_text: str, words: list, w_lo: int, w_hi: int) -> list:
    """[(i, n, needle as printed)] narration phrases (words i..i+n-1) the page prints verbatim (2-7 words, at least one
    content word), longest first."""
    toks = [_tok(w["w"]) for w in words]
    folded, back = _fold_map(page_text)
    out, used = [], set()
    for n in range(7, 1, -1):
        for i in range(w_lo, max(w_lo, w_hi - n + 2)):
            seg = toks[i:i + n]
            content = [t for t in seg if len(t) >= 4 and t not in STOP and t not in COMMON]
            # a phrase worth a highlight: two content words or one long one, never ending on "and" / "the"
            # (v5b brushed "Cuba and")
            if any(not t for t in seg) or not content or (len(content) < 2 and max(len(t) for t in content) < 6) \
                    or seg[-1] in STOP or seg[0] in STOP and n == 2 or any(k in used for k in range(i, i + n)):
                continue
            rx = r"(?<![A-Za-z0-9])" + r"[\s\W_]{1,3}".join(re.escape(t).replace(r"\-", r"[-‐-― ]?") for t in seg) \
                + r"(?![A-Za-z0-9])"
            m = re.search(rx, folded, re.I)
            if m and m.end() > m.start():
                out.append((i, n, page_text[back[m.start()]:back[m.end() - 1] + 1].strip()))
                used.update(range(i, i + n))
    return sorted(out, key=lambda x: (-x[1], x[0]))


class _Pages:
    """One gated browser for the reads and the captures of this cold open."""

    def __init__(self, folder: Path, log):
        self.folder, self.log, self.text, self.b = folder, log, {}, None

    def __enter__(self):
        from xedit import pagecap
        self.pc = pagecap
        self.b = pagecap.Browser(viewport=(1600, 900), scale=2.0).__enter__()
        return self

    def __exit__(self, *a):
        if self.b is not None:
            self.b.__exit__(*a)

    def _open(self, url: str):
        ctx, pg = self.b.page("light", cookies=[])
        pg.goto(url, wait_until="domcontentloaded", timeout=90000)
        time.sleep(3.5)
        try:
            pg.add_style_tag(content=CSS)
        except Exception:                                        # noqa: BLE001
            pass
        time.sleep(0.6)
        return ctx, pg

    def read(self, url: str) -> str:
        """The page's main text (article / main / body) — R7: kept for every later video (~/.frontier/pages_cache)."""
        if url in self.text:
            return self.text[url]
        gt = PCACHE / f"text_{hashlib.sha1(url.encode()).hexdigest()[:20]}.txt"
        if gt.exists() and time.time() - gt.stat().st_mtime < 14 * 86400:
            self.text[url] = gt.read_text(encoding="utf-8")
            return self.text[url]
        txt = ""
        try:
            ctx, pg = self._open(url)
            try:
                txt = pg.evaluate("""() => { const m = document.querySelector('#mw-content-text, article, main, [role=main]')
                    || document.body; return (m.innerText || '').slice(0, 60000); }""") or ""
            finally:
                ctx.close()
        except Exception as e:                                   # noqa: BLE001
            self.log(f"    pages intro: {url[:70]} not read ({type(e).__name__})")
        self.text[url] = txt
        if txt:
            try:
                PCACHE.mkdir(parents=True, exist_ok=True)
                gt.write_text(txt, encoding="utf-8")
            except OSError:
                pass
        return txt

    def capture(self, url: str, key: str, needle: str, out: Path) -> dict:
        """The page with `key` = the printed phrase (words + box measured by DOM Ranges), clipped round it."""
        if out.exists() and Path(str(out) + ".json").exists():
            rec = json.loads(Path(str(out) + ".json").read_text(encoding="utf-8"))
            if rec.get("url") == url and needle in str((rec.get("texts") or {}).get(key, "")):
                return rec
        gk = PCACHE / f"cap_{hashlib.sha1(f'{url}|{key}|{needle}|{CAP_V}'.encode()).hexdigest()[:20]}.png"
        if gk.exists() and Path(str(gk) + ".json").exists():     # R7: captured for another video already
            shutil.copy2(gk, out)
            shutil.copy2(str(gk) + ".json", str(out) + ".json")
            return json.loads(Path(str(out) + ".json").read_text(encoding="utf-8"))
        rec = self._capture(url, key, needle, out)
        try:
            PCACHE.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out, gk)
            shutil.copy2(str(out) + ".json", str(gk) + ".json")
        except OSError:
            pass
        return rec

    def _capture(self, url: str, key: str, needle: str, out: Path) -> dict:
        ctx, pg = self._open(url)
        try:
            root = "#mw-content-text" if "wikipedia.org" in url else "body"
            m = self.b.measure(pg, boxes={"h1": "h1"}, texts={key: (root, needle)})
            if key not in (m.get("boxes") or {}):
                raise ValueError(f"'{needle[:40]}' not found on the page")
            x, y, w, h = m["boxes"][key]
            # R5: Wikipedia's <html> reports the viewport (900) as its scrollHeight — the body holds the 45 000 px
            # page — so a phrase deep in the article was clipped to the page TOP and the camera flew to a box below
            # the picture (v5: a black cold open). The tallest of html / body / the phrase itself.
            doc_h = float(pg.evaluate("Math.max(document.documentElement.scrollHeight, document.body ? "
                                      "document.body.scrollHeight : 0)") or 1500)
            doc_h = max(doc_h, y + h + 600.0)
            top = max(0.0, min(y - 520.0, doc_h - 1500.0))
            clip = [0, top, 1600, min(1500.0, doc_h - top)]
            rec = self.b.shoot(pg, out, url, "light", m, clip=clip,
                               shows=f"{url} — '{needle[:60]}' (marked as the narrator says it)")
            bx = (rec.get("boxes") or {}).get(key) or [0, -1, 0, 0]
            if not (0 <= bx[1] and bx[1] + bx[3] <= rec["size"][1] and 0 <= bx[0] and bx[0] + bx[2] <= rec["size"][0]):
                raise ValueError(f"'{needle[:40]}' lies outside the captured picture ({bx}, {rec['size']})")
            return rec
        finally:
            ctx.close()


def _script_timed(script: str, heard: list) -> list:
    """The SCRIPT's words on the voice's clock (R5): the speech recogniser heard "U-2 spy plane" as "YouTube spy
    plane" / "spy playing", so a page phrase matched against the heard words was never found (v5 lost its date
    headline). Script and heard tokens are aligned (difflib); a script word takes its heard word's times, a run the
    recogniser misheard shares out the span between its matched neighbours. [] when the two cannot be aligned."""
    import difflib
    from xedit import director as D
    toks = re.findall(r"\S+", script or "")
    if not toks or not heard:
        return []
    sf = ["".join(D.tokens(t)) for t in toks]
    hf = ["".join(D.tokens(str(w.get("w") or ""))) for w in heard]
    sm = difflib.SequenceMatcher(None, sf, hf, autojunk=False)
    times = [None] * len(toks)
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            times[a + k] = (float(heard[b + k]["s"]), float(heard[b + k]["e"]))
    if sum(1 for x in times if x) < 0.6 * len(toks):
        return []
    i = 0
    while i < len(toks):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(toks) and times[j] is None:
            j += 1
        lo = times[i - 1][1] if i > 0 else max(0.0, (times[j][0] if j < len(toks) else 0.0) - 0.3 * (j - i))
        hi = times[j][0] if j < len(toks) else lo + 0.3 * (j - i)
        step = max(0.01, (hi - lo) / (j - i))
        for k in range(i, j):
            times[k] = (round(lo + (k - i) * step, 3), round(lo + (k - i + 1) * step, 3))
        i = j
    return [{"w": toks[k].strip("\"“”()"), "s": times[k][0], "e": times[k][1]} for k in range(len(toks))]


def build(engine, job: Path, title: str, log=print) -> list:
    """The PAGES cold-open compositions (normalised like director comps, t0/t1 in film seconds) — [] when nothing
    real answers the first sentences."""
    from xedit import director as D
    job = Path(job)
    sents, words, total, script = D.timed(job)
    if not words:
        return []
    sw = _script_timed(script, words)
    if sw:
        words = sw                          # the phrases and the date are matched on what the narrator READ
    w_hi = _window(words, sents)
    head = " ".join(str(w["w"]) for w in words[:w_hi + 1])
    topic = topic_of(title)
    urls = []
    lc, lname = _lang_of(engine, job)
    if lc != "en":                          # the narration's own Wikipedia first: its pages print what is said
        for t_ in wiki_topics(engine, title, head, lname, log=log):
            u_ = wiki_url(t_, lc)
            if u_ and u_ not in urls:
                urls.append(u_)
    wu = wiki_url(topic)
    if wu and wu not in urls:
        urls.append(wu)
    if lc == "en":                          # the official pages are English: they print an English narration's words
        urls += official_urls(engine, topic, head, log=log)
    if not urls:
        log("xedit pages intro: no page found for the cold open")
        return []
    folder = job / "xedit" / "pages"
    folder.mkdir(parents=True, exist_ok=True)
    comps = []
    with _Pages(folder, log) as P:
        found = []                                                # (url, i, n, needle)
        for u in urls:
            txt = P.read(u)
            for i, n, needle in _phrases(txt, words, 0, w_hi):
                found.append((u, i, n, needle))
        if not found:
            log(f"xedit pages intro: {len(urls)} page(s) read, none prints a phrase of the first sentences")
            return []
        found.sort(key=lambda f: (words[f[1]]["s"], -f[2]))
        # R7: the date anywhere in the FIRST SENTENCE (Chernobyl v7: "Ukraine, the night of April 25th into April 26th,
        # 1986" — the date is words 8-10, the first-8-words search missed it and the film opened on a chapter card)
        n_head = 8
        if sents:
            try:
                n_head = max(8, min(20, sum(1 for w in words if float(w["s"]) < float(sents[0].get("t1") or 0) + 0.05)))
            except (TypeError, ValueError, KeyError, AttributeError):
                n_head = 8
        head8 = [str(w["w"]) for w in words[:min(len(words), n_head)]]
        dm = DATE_RX.search(" ".join(head8))
        t_free = max(0.0, float(words[0]["s"]) - 0.5)
        # A: the spoken date types in AS IT IS SAID, the dive lands on a printed phrase as that is said (the brush at
        # 0.585 of the composition), so the composition starts a breath before the date's first word
        if dm:
            k_date = len(" ".join(head8)[:dm.start()].split())
            ta = max(0.0, float(words[min(k_date, len(words) - 1)]["s"]) - 0.25)
            # R8 (the lead on v7: "0:00-0:03 a blurred grey page with a lone 'A' — frame 0 must already show a sharp
            # picture"): the cold open is the REAL page, sharp from frame 0, the marker running over its own print of
            # the date as the date is said (pages.marker_read at 0.0); the typed date over a defocused page only
            # with XEDIT_DATE_HEADLINE=1
            k_end0 = k_date + len(dm.group(0).split()) - 1
            said0 = float(words[min(k_end0, len(words) - 1)].get("e") or words[min(k_end0, len(words) - 1)]["s"])
            for u in urls:
                needle = _printed_date(P.read(u), dm.group(0))
                if not needle:
                    continue
                try:
                    png = folder / f"marker_{len(comps)}.png"
                    rec = P.capture(u, "hl", needle, png)
                except Exception as e:                           # noqa: BLE001
                    log(f"    pages intro: date capture failed ({str(e)[:90]})")
                    continue
                n_sp = len(dm.group(0).split())
                n_page = len((rec.get("words") or {}).get("hl") or []) or n_sp
                wt = _word_times(words, k_date, n_sp, n_page, 0.0)
                dur = round(min(5.0, max(2.5, said0 + 0.8)), 3)
                w1 = max(k_end0, _word_at(words, dur - 0.05))
                comps.append(_comp(words, "pages.marker_read", 0, w1, 0.0, dur, {"page": str(png)},
                                   {"look": "pg_white", "marker": "red"}, u, needle, wt))
                t_free = dur
                log(f"    pages intro: the cold open marks the page's own '{needle}' from frame 0")
                break
            # the phrase whose dive gives the composition the length nearest 5 s (3.4-7 s; v5's faster read put the
            # first printed phrase 1.5 s after the date — 4-6.5 s found nothing and the film lost its cold open)
            cands = [] if comps or os.environ.get("XEDIT_DATE_HEADLINE") != "1" else sorted(((abs((float(words[i]["s"]) - ta) / 0.585 - 5.0), (u, i, n, needle)) for u, i, n, needle
                            in found if 3.4 <= (float(words[i]["s"]) - ta) / 0.585 <= 7.0 and i > k_date + 2),
                           key=lambda c: c[0])
            for _d, (u, i, n, needle) in cands:
                on = float(words[i]["s"])
                dur = (on - ta) / 0.585
                if True:
                    try:
                        png = folder / f"date_{len(comps)}.png"
                        P.capture(u, "headline", needle, png)
                    except Exception as e:                       # noqa: BLE001
                        log(f"    pages intro: capture failed ({str(e)[:90]})")
                        continue
                    back = _backdrop(job)
                    slots = {"page": str(png), "date": dm.group(0).replace(" ,", ",")}
                    if back:
                        slots["backdrop"] = back
                    w1 = max(i + n - 1, _word_at(words, ta + dur))
                    comps.append(_comp(words, "pages.date_headline", _word_at(words, ta + 0.05), w1, round(ta, 3),
                                       round(ta + dur, 3), slots, {"look": "pg_white"}, u, needle, None))
                    t_free = ta + dur
                    found = [f for f in found if f[0] != u or f[1] >= i + n]
                    break
            if not comps and os.environ.get("XEDIT_DATE_HEADLINE") == "1":
                # R7: no spoken phrase lands the dive in 3.4-7 s — the dive lands on the page's OWN PRINT of the date
                # being said ("26 April 1986" in the lead), so the cold open still opens on the date
                k_end = k_date + len(dm.group(0).split()) - 1
                said = float(words[min(k_end, len(words) - 1)].get("e") or words[min(k_end, len(words) - 1)]["s"])
                dur = round(min(6.5, max(4.0, (said + 0.35 - ta) / 0.585)), 3)
                for u in urls:
                    needle = _printed_date(P.read(u), dm.group(0))
                    if not needle:
                        continue
                    try:
                        png = folder / f"date_{len(comps)}.png"
                        P.capture(u, "headline", needle, png)
                    except Exception as e:                       # noqa: BLE001
                        log(f"    pages intro: date capture failed ({str(e)[:90]})")
                        continue
                    back = _backdrop(job)
                    slots = {"page": str(png), "date": dm.group(0).replace(" ,", ",")}
                    if back:
                        slots["backdrop"] = back
                    w1 = max(k_end, _word_at(words, ta + dur))
                    comps.append(_comp(words, "pages.date_headline", _word_at(words, ta + 0.05), w1, round(ta, 3),
                                       round(ta + dur, 3), slots, {"look": "pg_white"}, u, needle, None))
                    t_free = ta + dur
                    log(f"    pages intro: the date dive lands on the page's own '{needle}'")
                    break
        # B: a marker over the next printed phrase, word by word on the voice (another page when there is one) —
        # never over a primary-source clip's seconds (R6: soundbites.json; the timeline would move it off its words)
        try:
            bites = [(float(r["t"]), float(r["t"]) + float(r["dur"])) for r in
                     json.loads((job / "soundbites.json").read_text(encoding="utf-8")) if r.get("dur")]
        except (OSError, ValueError, KeyError, TypeError):
            bites = []
        used_url = comps[0]["page_url"] if comps else ""
        later = [f for f in found if float(words[f[1]]["s"]) >= t_free + 0.6]
        later.sort(key=lambda f: (f[0] == used_url, float(words[f[1]]["s"]), -f[2]))
        for u, i, n, needle in later[:3]:
            on, end = float(words[i]["s"]), float(words[i + n - 1]["e"])
            t0 = max(t_free, on - 0.9)
            for b0, b1 in bites:                          # start after a primary-source clip it would overlap
                if t0 < b1 + 0.05 and b0 < t0 + 5.0:
                    t0 = max(t0, b1 + 0.05)
            if t0 > on - 0.15:
                continue
            dur = min(5.0, max(2.0, end - t0 + 0.7))
            if t0 + dur > float(words[0]["s"]) + MAX_S + 1.5:
                continue
            try:
                png = folder / f"marker_{len(comps)}.png"
                rec = P.capture(u, "hl", needle, png)
            except Exception as e:                               # noqa: BLE001
                log(f"    pages intro: capture failed ({str(e)[:90]})")
                continue
            n_page = len((rec.get("words") or {}).get("hl") or []) or n
            wt = _word_times(words, i, n, n_page, t0)
            w0 = _word_at(words, t0 + 0.05)
            w1 = max(i + n - 1, _word_at(words, t0 + dur - 0.05))
            comps.append(_comp(words, "pages.marker_read", w0, w1, round(t0, 3), round(t0 + dur, 3),
                               {"page": str(png)}, {"look": "pg_white", "marker": "red"}, u, needle, wt))
            break
    for k, c in enumerate(comps):
        c["k"] = k
    if comps:
        log("xedit pages intro: " + "; ".join(f"{c['template']} {c['t0']:.1f}-{c['t1']:.1f}s on {c['page_url'][:60]} "
                                              f"('{c['needle'][:40]}')" for c in comps))
        (folder / "intro.json").write_text(json.dumps(comps, indent=1, ensure_ascii=False), encoding="utf-8")
    return comps


def _printed_date(text: str, spoken: str) -> str:
    """The spoken date as the page prints it ("April 26th, 1986" -> "26 April 1986" / "April 26, 1986"), or ""."""
    m = re.match(rf"({MONTHS})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", str(spoken or "").strip(), re.I)
    if not m or not text:
        return ""
    mon, day, year = m.group(1), str(int(m.group(2))), m.group(3)
    for pat in (rf"\b{day}\s+{mon}\s+{year}\b", rf"\b{mon}\s+{day},?\s+{year}\b", rf"\b{day}(?:st|nd|rd|th)\s+{mon}\s+{year}\b"):
        f = re.search(pat, text, re.I)
        if f:
            return f.group(0)
    return ""


def _word_at(words: list, t: float) -> int:
    k = 0
    for i, w in enumerate(words):
        if float(w.get("s") or 0) <= t:
            k = i
    return k


def _word_times(words: list, i: int, n: int, n_page: int, t0: float) -> list:
    """The highlighter's [[start, end]] per printed word, relative to the composition: the voice's own word times when
    the counts agree, else the phrase's span shared out."""
    if n_page == n:
        return [[round(float(words[i + k]["s"]) - t0, 3), round(float(words[i + k]["e"]) - t0, 3)] for k in range(n)]
    a, b = float(words[i]["s"]) - t0, float(words[i + n - 1]["e"]) - t0
    step = (b - a) / max(1, n_page)
    return [[round(a + k * step, 3), round(a + (k + 1) * step, 3)] for k in range(n_page)]


def _backdrop(job: Path) -> str:
    """A real picture of the first sentence for the date's blurred ground: the first real still, else nothing."""
    try:
        rows = json.loads((Path(job) / "real_stills.json").read_text(encoding="utf-8"))
        for r in sorted(rows, key=lambda r: int(r.get("w") or 0)):
            p = Path(str(r.get("path") or ""))
            if p.exists():
                return str(p)
    except (OSError, ValueError):
        pass
    return ""


def _comp(words, tid, w0, w1, t0, t1, slots, options, url, needle, word_times) -> dict:
    return {"k": 0, "beat": "PAGES cold open", "why": f"real page {url} prints '{needle}'", "w0": int(w0), "w1": int(w1),
            "t0": float(t0), "t1": float(t1), "family": "pages", "template": tid, "slots": slots, "options": options,
            "assets": {}, "recs": {}, "nodes": [{"skill": f"template:{tid}", "w": int(w0)}], "fatal": False,
            "line": " ".join(str(words[i]["w"]) for i in range(int(w0), min(len(words), int(w1) + 1))),
            "intro": True, "page_url": url, "needle": needle, "word_times": word_times}
