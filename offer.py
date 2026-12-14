#!/usr/bin/env python3
"""offer.py — a real product for an AI-presenter channel: the book, the landing page, the checkout, the launch guide.

A presenter channel that teaches something (barbecue, gardening, woodwork, money, fishing...) earns from its viewers
when it sells them the finished version of what the videos teach: a numbered, illustrated lesson book with the
numbers, the reasons, the mistakes and an index for the day something goes wrong. This tool makes that book, the
page that sells it, the Stripe checkout behind the page, the QR links the videos show, and a launch guide.
The bar it is held to is offer/PLAYBOOK.md — read it before changing anything here.

    python offer.py new  pit-book --channel https://www.youtube.com/@yourchannel --style workshop --presenter marcus
    python offer.py all  pit-book                 every step below, in order; each one is cached
    python offer.py status pit-book               what exists, what is missing, what it cost

The steps, each one runnable on its own (add --force to redo it):

    research   the channel's own videos (transcripts) and comments: what viewers keep asking
    plan       the product: title, persona, volumes, sections, every lesson title          -> offer.json
    review     an editor reads the contents: overlaps replaced, gaps filled (runs after plan)
    write      every lesson in five parts, with its numbers, problems and drawing brief      -> lessons/NNN.json
    check      an editor pass on every section + a web check of every safety claim         -> check/CHECK-LOG.md
    copy       the sales page text and the book's front matter, written from the real lessons
    draw       the covers, one engraving per lesson, the presenter holding the book
    book       the PDFs (one per volume + the one-page cheat sheet), lesson cards, sample pages -> product/
    site       the Vercel project: landing page, legal pages, Stripe checkout + download      -> site/
    guide      LAUNCH-GUIDE.pdf: Vercel, Stripe, the domain, the videos, the law

    python offer.py link pit-book --title "Why Your Brisket Is Dry"   the video's short link + QR (001, 002, ...)
    python offer.py attach pit-book --style workshop                  that channel's videos now sell this book
    python offer.py set pit-book site.domain=pitbook.com seller.name="Jane Doe" seller.country="United States"

Everything lands in <output folder>/offers/<name>/ (the output folder is FRONTIER_OUTPUT, else Frontier/output).
The Claude calls go through the same provider as the videos; pictures through the same image service.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
TPL = HERE / "offer"
STYLES = HERE / "styles"
AVATARS = HERE / "assets" / "avatars"

_ENGINE = None


def engine():
    """make_video, loaded on first use: it reads .env and knows every provider."""
    global _ENGINE
    if _ENGINE is None:
        # inside a render (python make_video.py) the engine is __main__: use it rather than loading a second copy
        main = sys.modules.get("__main__")
        if main is not None and hasattr(main, "image_gen") and hasattr(main, "OUTPUT_ROOT"):
            _ENGINE = main
        else:
            import make_video as mv
            _ENGINE = mv
    return _ENGINE


def log(msg: str) -> None:
    print(msg, flush=True)


# ── where an offer lives ─────────────────────────────────────────────────────────
def root() -> Path:
    try:
        base = Path(engine().OUTPUT_ROOT)
    except Exception:                                   # noqa: BLE001 - the engine not importable: still usable
        base = HERE / "output"
    d = base / "offers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def folder(slug: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        sys.exit(f"'{slug}' is not a usable name — lower-case letters, digits and dashes, e.g. pit-book")
    return root() / slug


def load(slug: str) -> dict:
    f = folder(slug) / "offer.json"
    if not f.exists():
        sys.exit(f"No offer called '{slug}' yet — start it with:  python offer.py new {slug} --channel <link>")
    return json.loads(f.read_text(encoding="utf-8"))


def _write_durable(f: Path, text: str) -> None:
    """Write, flush to the disk, then swap in — a crash (or an external drive pulled) never leaves half a file,
    and never loses a write the step already reported as done."""
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(f)


def save(slug: str, o: dict) -> None:
    _write_durable(folder(slug) / "offer.json", json.dumps(o, indent=2, ensure_ascii=False) + "\n")


def lessons(slug: str) -> list:
    """Every written lesson, in order."""
    d = folder(slug) / "lessons"
    out = []
    for f in sorted(d.glob("[0-9][0-9][0-9].json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            log(f"  ⚠ {f.name} is not valid JSON — run 'write' again for it")
    return out


def save_lesson(slug: str, les: dict) -> None:
    _write_durable(folder(slug) / "lessons" / f"{int(les['n']):03d}.json",
                   json.dumps(les, indent=2, ensure_ascii=False) + "\n")


def plan_lessons(o: dict) -> list:
    """(volume, section, lesson) for every planned lesson, in book order."""
    rows = []
    for v in o.get("volumes") or []:
        for s in v.get("sections") or []:
            for les in s.get("lessons") or []:
                rows.append((v, s, les))
    return rows


# ── the book's language (a channel launched in German sells a German book: channels.py) ───────────
_LANGUAGE = ""


def set_language(lang: str) -> None:
    """The language every reader-facing word is written in ("" or English = the default)."""
    global _LANGUAGE
    _LANGUAGE = re.sub(r"[^\w ()\-]", "", str(lang or "")).strip()[:40]


def _lang_block() -> str:
    if not _LANGUAGE or _LANGUAGE.lower() == "english":
        return ""
    return (f"LANGUAGE OF EVERYTHING A READER SEES: {_LANGUAGE}. Write every title, heading, lesson, recipe, step, "
            f"tip, sales line, FAQ answer and legal sentence in natural, flawless {_LANGUAGE}, as a native writer "
            f"would publish it — even where the instructions below say English. JSON keys and the requested format "
            f"stay exactly as asked. Units, money, ingredients and examples fit the {_LANGUAGE}-speaking market.\n\n")


_TEXT_NODE = re.compile(r">([^<>]*[^\W\d_][^<>]*)<", re.S)
_ALT_ATTR = re.compile(r"(\balt=)(['\"])([^'\"<>]*[^\W\d_][^'\"<>]*)\2")   # alt='A page from the book'
LANG_CODES = {"english": "en", "german": "de", "spanish": "es", "portuguese": "pt", "french": "fr", "italian": "it",
              "polish": "pl", "czech": "cs", "dutch": "nl", "swedish": "sv", "romanian": "ro", "hungarian": "hu",
              "turkish": "tr", "slovak": "sk", "danish": "da", "norwegian": "no", "finnish": "fi", "greek": "el",
              "japanese": "ja", "korean": "ko", "arabic": "ar", "hindi": "hi", "indonesian": "id", "russian": "ru",
              "ukrainian": "uk", "vietnamese": "vi", "thai": "th", "chinese": "zh"}


def lang_code(o: dict) -> str:
    """The <html lang> of the offer's pages: its language's code ("en" when English or unknown) — a German page that
    says lang='en' gets the browser's "translate from English?" bar and is indexed as English."""
    return LANG_CODES.get(str((o or {}).get("language") or "").strip().lower(), "en")


def localize_html(slug: str, o: dict, html: str) -> str:
    """The template's own English words (headings, labels, legal pages) in the offer's language: one Claude call per
    new batch of snippets, remembered in offer.json["ui_words"] so a rebuild asks nothing. Words already in the
    language (the written lessons) come back unchanged. English offers are returned as they are."""
    lang = str(o.get("language") or "").strip()
    if not lang or lang.lower() == "english" or not html:
        return html
    hidden = re.sub(r"(?is)<(script|style)\b.*?</\1>", lambda m: " " * len(m.group(0)), html)
    nodes = []
    for m in _TEXT_NODE.finditer(hidden):
        t = re.sub(r"\s+", " ", m.group(1)).strip()
        if 2 <= len(t) <= 400 and re.search(r"[A-Za-z]{2}", t):
            nodes.append(t)
    for m in _ALT_ATTR.finditer(hidden):                    # image descriptions (screen readers, search) too
        t = re.sub(r"\s+", " ", m.group(3)).strip()
        if 2 <= len(t) <= 400 and re.search(r"[A-Za-z]{2}", t):
            nodes.append(t)
    words = o.setdefault("ui_words", {}) if isinstance(o.get("ui_words"), dict) else o.setdefault("ui_words", {})
    todo = [t for t in dict.fromkeys(nodes) if t not in words]
    # 10-23: a batch of 200 asked back word for word (the book's own German lessons included) ran past max_tokens on
    # every try and the German book and page kept their English headings — only what changes comes back now
    for i in range(0, len(todo), 120):
        batch = todo[i:i + 120]
        prompt = (f"These text snippets come from a product page / book for buyers who read {lang}. The page's "
                  f"template was English, the content was written in {lang}. Translate the English snippets "
                  f"into natural {lang} (UI labels short, legal text precise). Leave out every snippet that stays "
                  f"as it is: already {lang}, a name, a brand, an email, a URL or a number.\n\n"
                  "Return ONE JSON object {\"snippet\": \"its " + lang + " version\"} with ONLY the snippets you "
                  "translated as keys, copied exactly ({\"_none\": true} when none needs it). The snippets:\n"
                  + json.dumps(batch, ensure_ascii=False))
        try:
            got = ask(prompt, max_tokens=16000)
        except Exception as e:                              # noqa: BLE001 - an English label is better than no page
            log(f"  ⚠ template words not translated ({str(e)[:90]})")
            break
        for k in batch:
            v = got.get(k)
            words[k] = str(v) if isinstance(v, str) and v.strip() else k
    if todo:
        try:
            save(slug, o)
        except Exception:                                   # noqa: BLE001
            pass

    def swap(m):
        raw = m.group(1)
        t = re.sub(r"\s+", " ", raw).strip()
        if t in words and words[t] != t:
            lead = raw[:len(raw) - len(raw.lstrip())]
            tail = raw[len(raw.rstrip()):]
            return ">" + lead + html_escape(words[t]) + tail + "<"
        return m.group(0)
    def swap_alt(m):
        t = re.sub(r"\s+", " ", m.group(3)).strip()
        if t in words and words[t] != t:
            q = m.group(2)
            return m.group(1) + q + html_escape(words[t]).replace(q, "&#39;" if q == "'" else "&quot;") + q
        return m.group(0)

    def both(chunk):
        return _ALT_ATTR.sub(swap_alt, _TEXT_NODE.sub(swap, chunk))
    out, pos = [], 0
    for m in re.finditer(r"(?is)<(script|style)\b.*?</\1>", html):
        out.append(both(html[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(both(html[pos:]))
    return re.sub(r"(?i)<html lang='en'>", f"<html lang='{lang_code(o)}'>", "".join(out), count=1)


def html_escape(t: str) -> str:
    """A translated snippet as HTML text: & < > escaped, entities the template already used kept."""
    t = re.sub(r"&(?![a-zA-Z]+;|#\d+;)", "&amp;", t)
    return t.replace("<", "&lt;").replace(">", "&gt;")


# ── Claude ───────────────────────────────────────────────────────────────────────
def ask(prompt: str, max_tokens: int = 16000, want: str = "object", tries: int = 3):
    """One Claude call on the script model, parsed as JSON. Retried when the reply does not parse."""
    mv = engine()
    tail = ("\n\nIMPORTANT: reply with ONLY the JSON " + ("array — begin with '[' and end with ']'"
            if want == "array" else "object — begin with '{' and end with '}'") +
            ". No preamble, no markdown fences, no comments inside the JSON.")
    last = ""
    for attempt in range(1, tries + 1):
        raw = mv.claude(_lang_block() + prompt + tail, mv.SCRIPT_MODEL, max_tokens=max_tokens, provider=mv.SCRIPT_PROVIDER)
        got = mv._json_array(raw) if want == "array" else mv._json_obj(raw)
        if got:
            return got
        last = (raw or "")[-300:]
        log(f"  the reply did not parse as JSON (attempt {attempt}/{tries}) — asking again")
        time.sleep(2 * attempt)
    raise RuntimeError(f"Claude did not return usable JSON: …{last}")


def research_call(prompt: str) -> str:
    """Claude with web search, for checking facts against official sources."""
    return engine().claude_research(prompt)


# ── the persona ──────────────────────────────────────────────────────────────────
def presenter_photo(who: str) -> Path:
    """A presenter from the library (assets/avatars/<id>.png) or a picture path."""
    if not who:
        return Path()
    p = Path(who).expanduser()
    if p.is_file():
        return p.resolve()
    for lib in (AVATARS / f"{who}.png", AVATARS / "mine" / f"{who}.png"):   # mine/: a channel's own host (channels.py)
        if lib.is_file():
            return lib
    return Path()


def presenter_text(who: str) -> str:
    try:
        data = json.loads((AVATARS / "avatars.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    rows = data if isinstance(data, list) else (data.get("avatars") or list(data.values()))
    for a in rows:
        if isinstance(a, dict) and a.get("id") == who:
            return f"{a.get('persona', '')}. Seen in: {a.get('room', '')}"
    return ""


def gender_word(g) -> str:
    """'woman' / 'man' / '' from whatever a model or the presenter library wrote (female, male, W, M)."""
    g = str(g or "").strip().lower()
    return "woman" if g in ("woman", "female", "f", "w") else "man" if g in ("man", "male", "m") else ""


def ascii_fold(s: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()


def presenter_gender(who: str) -> str:
    """'woman' / 'man' for a library presenter (avatars.json), '' for a picture path or an unknown id."""
    try:
        data = json.loads((AVATARS / "avatars.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    rows = data if isinstance(data, list) else (data.get("avatars") or list(data.values()))
    for a in rows:
        if isinstance(a, dict) and who and a.get("id") == who:
            return gender_word(a.get("gender"))
    return ""


def name_host(o: dict, name: str, gender: str = "", who: str = "") -> str:
    """The Offer generator names the channel after its host, so the book's host gets exactly that name (plan keeps
    it). A library presenter of the other sex is dropped: the cover shows the host's initial instead of a man above a
    woman's name. Returns a note when it dropped one."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:80]
    if not name:
        return ""
    gender = gender_word(gender)
    pers = o.setdefault("persona", {})
    pers["fixed_name"] = name
    line = " ".join(x for x in [f"Full name: {name} — the channel is named after the host, so keep it letter for letter.",
                                {"woman": "A woman.", "man": "A man."}.get(gender, ""), str(who or "").strip()[:200]] if x)
    old = "\n".join(ln for ln in str(pers.get("given") or "").splitlines() if not ln.startswith("Full name:"))
    pers["given"] = line + ("\n" + old if old.strip() else "")
    pg = presenter_gender(pers.get("presenter") or "")
    if gender and pg and pg != gender:
        dropped = pers.pop("presenter", "")
        pers.pop("photo", None)
        return f"{dropped} is a {pg} and {name} a {gender} — the book is made without that presenter's picture"
    return ""


def style_info(name: str) -> dict:
    f = STYLES / f"{name}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if name and f.exists() else {}
    except ValueError:
        return {}


# ════════════════════════════════════════════════════════════════════════════════
# 1. RESEARCH — what the viewers of this niche keep asking
# ════════════════════════════════════════════════════════════════════════════════
def _ytdlp() -> list:
    try:
        import youtube
        cmd = youtube.ytdlp()
        if cmd:
            return cmd
    except Exception:                                   # noqa: BLE001
        pass
    b = shutil.which("yt-dlp")
    return [b] if b else []


def _vtt_text(path: Path) -> str:
    lines, prev = [], ""
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "-->" in ln or not ln.strip() or ln.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        t = re.sub(r"<[^>]+>", "", ln).strip()
        if t and t != prev:
            lines.append(t)
            prev = t
    text = " ".join(lines)
    return re.sub(r"\s+", " ", text).strip()


def _is_question(t: str) -> bool:
    low = t.lower().strip()
    return "?" in t or bool(re.match(r"^(how|what|why|when|where|can|could|should|do|does|did|is|are|any|which|"
                                      r"would|will|has|have)\b", low))


def research(slug: str, channel: str = "", learn_from: list = None, videos: int = 12, comments: int = 60,
             force: bool = False) -> dict:
    """Transcripts and comments. `channel` is the creator's OWN channel — its comments may be quoted on the page.
    `learn_from` are other channels in the niche — read for questions only, never quoted, never copied."""
    d = folder(slug) / "research"
    out = d / "research.json"
    if out.exists() and not force:
        log(f"cached: research ({out})")
        return json.loads(out.read_text(encoding="utf-8"))
    base = _ytdlp()
    if not base:
        log("  ⚠ yt-dlp is not installed — the plan is made from the niche alone (pip install yt-dlp)")
    d.mkdir(parents=True, exist_ok=True)
    sources = ([(channel, True)] if channel else []) + [(u, False) for u in (learn_from or []) if u]
    result = {"channels": [], "videos": [], "comments": [], "questions": []}
    for url, own in sources:
        if not base:
            break
        u = url.rstrip("/")
        if "/videos" not in u and "watch?v=" not in u:
            u += "/videos"
        log(f"research: listing {'YOUR channel' if own else 'reference channel'} {url}")
        try:
            r = subprocess.run(base + ["--flat-playlist", "-J", "--playlist-end", "60", u], capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=240)
            meta = json.loads(r.stdout or "{}")
        except (subprocess.TimeoutExpired, ValueError) as e:
            log(f"  ⚠ could not list it ({type(e).__name__}) — skipped")
            continue
        if not isinstance(meta, dict):                  # a channel's NAME, not its link (channels.build_payload): null
            log(f"  ⚠ {url!r} did not list as a channel — skipped")
            continue
        entries = [e for e in (meta.get("entries") or []) if isinstance(e, dict) and e.get("id")]
        result["channels"].append({"url": url, "own": own, "name": meta.get("channel") or meta.get("uploader") or "",
                                   "handle": meta.get("uploader_id") or "",
                                   "subscribers": meta.get("channel_follower_count"), "videos": len(entries)})
        top = sorted(entries, key=lambda e: -(e.get("view_count") or 0))[:videos]
        for e in entries[:3]:                           # the newest ones as well: where the channel is going
            if e not in top:
                top.append(e)
        for e in top:
            vid = e["id"]
            info = d / f"{vid}.info.json"
            if not info.exists() or force:
                args = ["--skip-download", "--write-info-json", "--write-auto-subs", "--write-subs",
                        "--sub-langs", "en.*,en", "--sub-format", "vtt", "--write-comments",
                        "--extractor-args", f"youtube:max_comments={comments},all,0,0;comment_sort=top",
                        "-o", str(d / "%(id)s.%(ext)s"), f"https://www.youtube.com/watch?v={vid}"]
                try:
                    subprocess.run(base + args, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=300)
                except subprocess.TimeoutExpired:
                    log(f"  ⚠ {vid}: timed out")
            subs = sorted(d.glob(f"{vid}*.vtt"))
            text = _vtt_text(subs[0]) if subs else ""
            if text:
                (d / f"{vid}.txt").write_text(text, encoding="utf-8")
            row = {"id": vid, "title": e.get("title") or "", "views": e.get("view_count"), "own": own,
                   "duration": e.get("duration"), "transcript": bool(text), "words": len(text.split())}
            result["videos"].append(row)
            try:
                inf = json.loads(info.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                inf = {}
            for c in inf.get("comments") or []:
                if not isinstance(c, dict) or c.get("parent") not in (None, "root"):
                    continue
                txt = str(c.get("text") or "").strip()
                if not txt or len(txt) > 600:
                    continue
                cm = {"id": c.get("id"), "video": vid, "author": c.get("author") or "", "text": txt,
                      "likes": c.get("like_count") or 0, "own": own}
                result["comments"].append(cm)
                if _is_question(txt):
                    result["questions"].append({"text": txt, "likes": cm["likes"], "video": vid})
            log(f"  {vid}: {row['words']} words of transcript, "
                f"{sum(1 for c in result['comments'] if c['video'] == vid)} comments — {row['title'][:60]}")
    result["questions"].sort(key=lambda q: -q["likes"])
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"research: {len(result['videos'])} videos, {len(result['comments'])} comments, "
        f"{len(result['questions'])} viewer questions -> {out}")
    return result


def _research_brief(slug: str, words: int = 9000) -> str:
    """What the planner and the writers are shown: titles, the questions, transcript excerpts."""
    f = folder(slug) / "research" / "research.json"
    if not f.exists():
        return ""
    r = json.loads(f.read_text(encoding="utf-8"))
    vids = r.get("videos") or []
    lines = ["VIDEOS (most watched first):"] + [f"- {v['title']} ({v.get('views') or '?'} views)"
                                                 for v in sorted(vids, key=lambda v: -(v.get('views') or 0))[:20]]
    qs = r.get("questions") or []
    if qs:
        lines += ["", "WHAT VIEWERS ASK IN THE COMMENTS (word for word, most liked first):"]
        lines += [f"- {q['text'][:240]}" for q in qs[:120]]
    budget = words
    d = f.parent
    ex = []
    for v in sorted(vids, key=lambda v: -(v.get('views') or 0)):
        t = d / f"{v['id']}.txt"
        if not t.exists() or budget <= 0:
            continue
        w = t.read_text(encoding="utf-8").split()
        take = w[:min(len(w), 1400, budget)]
        budget -= len(take)
        ex.append(f"--- {v['title']}\n" + " ".join(take))
    if ex:
        lines += ["", "TRANSCRIPT EXCERPTS (auto-captions — use for the knowledge and the questions, never copy "
                      "sentences, names, places or stories):"] + ex
    return "\n".join(lines)


# ════════════════════════════════════════════════════════════════════════════════
# 2. PLAN — the product, the persona and every lesson title
# ════════════════════════════════════════════════════════════════════════════════
COOKBOOK_SHAPE = """THE SHAPE
- [VOLUMES] volume(s), [PER_VOLUME] recipes each, in 6-8 chapters the way this kitchen eats: by meal and by course
  (breakfast, soups, rice and beans, everyday dinners, salsas, feast days, sweets...), 6-12 recipes a chapter.
- Each recipe is ONE real dish people in this cuisine cook at home, under its real name (the dish's own name, with
  plain English where it helps: "Huevos a la Mexicana", "Migas from Stale Tortillas", "Caldo de Res").
- The book is the kitchen written down: the everyday dishes first, then the ones for Sundays and feast days. The
  dishes the channel's videos cook must all be in it, so a video can send people to their page.
- No duplicates, no "basics" filler. A base (the salsa, the beans, the rice) is its own recipe that others point to.
- Recipes are numbered straight through the volumes. In the JSON below each recipe goes in a section's "lessons"
  list, and a section is a chapter."""

WRITE_COOKBOOK = """You are writing recipes for a paid family cookbook. Readers paid real money for it, so every recipe
must work the first time in an ordinary home kitchen: exact measures, the cue to look for at each step, the reason
behind the step that matters, and what to do when it goes wrong.

THE BOOK: [TITLE] — [SUBTITLE]
THE COOK (a fictional character, the book's narrator): [PERSONA]
UNITS: [UNITS]
THE WHOLE BOOK, so recipes can point at each other and never overlap:
[TOC]

[RESEARCH]

WRITE THESE RECIPES NOW (chapter "[SECTION]"):
[LESSONS]

Each recipe has the same parts, so a cook always knows where to look:
- "lede": 2-3 sentences in the cook's voice — when this was made, who ate it, what it is for. Specific, no clichés.
- "yield" (e.g. "Serves 4") and "time" (e.g. "35 minutes, 10 of them hands-on").
- "need": the ingredients, one per line, in the order they are used, each with its measure in [UNITS] and how it is
  cut ("1 medium white onion (about 200 g), finely chopped"). Name the common substitute in brackets when the
  original is hard to find.
- "steps": 4-9 numbered steps, imperative, one action each, with heat level, time AND the cue ("until the pan is
  dry again", "until the edges turn gold").
- "why": the one or two things that make this dish work, in plain words (2-4 sentences).
- "mistakes": 2-4 ways it goes wrong, each with the sign and the fix ("eggs rubbery — the fire was too high").
- "limits": swaps and variations that work, and what NOT to swap.
- "keeps": how long it keeps, how to store and reheat it safely.
- "voice": one line from the cook — something her mother said, a family rule.

RULES
- Accuracy first: real proportions, real times, safe temperatures for meat, eggs, leftovers and canning (current
  USDA / FDA guidance in the US). Never invent a study, an expert or a brand.
- Warm, plain, a little bossy, in the cook's voice in "lede" and "voice"; clear second person in the steps.
- "numbers" are the 0-4 values a cook wants on a cheat sheet ("chicken thighs done" → "175°F (79°C)").
- "problems" are how a cook would describe the failure ("rice came out mushy", "beans still hard after 3 hours").
- "card" is the drawing for the recipe, in this style: [ART]. 1-3 panels: the finished dish as it is served, and the
  one step that matters most (hands at work, the pan, the texture to look for). Never a face, never any text. Each
  panel's "label" is a 2-6 word caption, "sub" an optional second line.
- "claims": every food-safety claim in the recipe as one short checkable sentence.

Return a JSON ARRAY with one object per recipe, in order:
{"n": 12, "title": "...", "lede": "...", "yield": "...", "time": "...", "need": ["..."], "steps": ["..."],
 "why": "...", "mistakes": [{"wrong": "...", "fix": "..."}], "limits": "...", "keeps": "...", "voice": "...",
 "numbers": [{"what": "...", "value": "..."}], "problems": ["..."], "see": [14, 22],
 "card": {"head": "SHORT HEADLINE IN CAPITALS", "layout": "steps | versus | single",
          "panels": [{"draw": "...", "label": "...", "sub": "..."}], "caption": "one short line under the drawing"},
 "safety": true, "claims": ["..."]}"""

# A KIND is what the product is: its shape, how each piece is written, what the book calls the parts, and how the
# videos mention it (offer_cta.py): "numbered" = "that's lesson 41 in my book" + the card with the QR code;
# "page" = an early mention with the domain said aloud, then "my book says…" / "page 259 of my book" through the video.
KINDS = {
    "lesson-book": {"label": "Illustrated lesson book", "unit": "lesson", "units": "lessons", "format": "book",
                    "plug": "numbered", "shape": "[LESSON_SHAPE]", "write": "WRITE_PROMPT",
                    "parts": ["What you need", "How it goes", "Why it works", "How people ruin it",
                              "Where it doesn't hold"]},
    "cookbook": {"label": "Family cookbook", "unit": "recipe", "units": "recipes", "format": "cookbook",
                 "plug": "page", "shape": COOKBOOK_SHAPE, "write": "WRITE_COOKBOOK",
                 "parts": ["What you need", "How to make it", "Why it works", "How it goes wrong",
                           "Swaps and variations"]},
}


LESSON_SHAPE = 'THE SHAPE\n- [VOLUMES] volume(s), [PER_VOLUME] lessons each, 6 sections per volume (7-12 lessons a section).\n- Volume One is the foundation, in the order a beginner needs it. A later volume goes further (the equipment\n  itself, advanced cuts or techniques, feeding a crowd, the rest of the craft) — never a repeat.\n- Each lesson is ONE skill, test, problem or decision. Titles are 2-5 words, concrete and memorable, the way the\n  host would say them: "The Knock Test", "Why 3-2-1 Overcooks", "Coals First", "The Dial on the Lid Lies".\n- Cover the questions viewers actually ask. Every frequent question must have a lesson that answers it.\n- No overlap between lessons. No "introduction", "conclusion", "final thoughts" or motivational lessons.\n- Lessons are numbered straight through the volumes (Volume Two starts where One ended).'


def kind_of(o: dict) -> dict:
    """The product's kind (offer.json "kind"), lesson-book when it does not say."""
    k = KINDS.get(str(o.get("kind") or "lesson-book")) or KINDS["lesson-book"]
    if k["shape"] == "[LESSON_SHAPE]":
        k = dict(k, shape=LESSON_SHAPE)
    return k


PLAN_PROMPT = """You are planning a paid digital book for a YouTube channel whose host is an AI-generated presenter.
The book is sold to the channel's viewers. It must be genuinely worth its price: the finished, ordered, complete
version of what the channel teaches, built for the day something goes wrong. Read the playbook rules carefully.

THE CHANNEL
[CHANNEL]

THE PRESENTER (how they look on screen)
[PRESENTER]

[PERSONA_NOTE]

WHAT WE KNOW ABOUT THE AUDIENCE
[RESEARCH]

[SHAPE]

THE PERSONA
The host is a FICTIONAL character and the book says so plainly. Give them a full name, an age, a home town and a
working life that fits how they look and what the channel teaches — with the specific, unglamorous details of a
real life (a job, a year, a place, a person who taught them). Never reuse a real person's name, and never borrow
another channel's persona, places, family names or catchphrases from the transcripts.

Return ONE JSON object:
{
 "product": {"title": "THE BOOK'S TITLE, 2-5 words, sounds like a real old book", "short": "how the host calls it in a sentence: 'my pit book'",
             "format": "what it is in one or two words: book, recipe book, field guide, workbook", "unit": "what ONE numbered piece is called, lower case: lesson, recipe, rule, trick", "units": "its plural",
             "subtitle": "one line: N lessons from ... (specific)", "kicker": "Digital books from the <channel name> channel",
             "quote": "one line the host lives by, in their voice — the book's motto", "quote_by": "who said it to them, when (e.g. 'what my grandmother told me at nine')",
             "promise": "one sentence: what the reader can do after the book that they cannot do now",
             "audience": "who buys this, specifically"},
 "persona": {"name": "...", "age": 0, "place": "town, state/region", "years": "the number that proves it, e.g. '60 years on one pit'",
             "bio": ["4-6 short factual lines of their life, specific"], "voice": "how they talk, in one line",
             "taught_by": "the person who taught them"},
 "badges": ["3 short proof chips in capitals, e.g. '60 YEARS ON ONE PIT', '41 PITS BUILT BY HAND'"],
 "volumes": [{"n": 1, "name": "Volume One", "title": "a 3-6 word subtitle for this volume", "badge": "2-4 words for the cover roundel",
              "tagline": "the ribbon line on the cover, 3-6 words", "lead": "one sentence: what this volume covers",
              "sections": [{"n": 1, "title": "Section Title", "blurb": "one line listing what it covers, concrete",
                            "lessons": [{"n": 1, "title": "Lesson Title", "goal": "one line: what the reader can do after it",
                                         "answers": "the viewer question it answers, or empty"}]}]}],
 "theme": {"paper": "#hex warm page colour", "ink": "#hex text colour", "accent": "#hex the one accent colour",
           "accent2": "#hex a quiet second colour for ticks"},
 "units": "us or metric — what the audience uses",
 "art": "one sentence describing ONE illustration style for every lesson drawing that fits this niche (for a craft: '19th-century engraving, black ink hatching with a light hand-tinted wash of [colour] on the main subject')"
}"""


def plan(slug: str, volumes: int = 1, per_volume: int = 60, force: bool = False) -> dict:
    o = load(slug)
    if o.get("volumes") and not force:
        log(f"cached: plan ({sum(1 for _ in plan_lessons(o))} lessons) — --force to plan again")
        return o
    st = style_info(o.get("style") or "")
    chan = o.get("channel") or {}
    channel = "\n".join(x for x in [
        f"Name: {chan.get('name') or '(not given)'}", f"Link: {chan.get('url') or '(none yet)'}",
        f"Niche: {o.get('niche') or st.get('description') or ''}",
        f"Frontier style: {st.get('label') or ''} — {st.get('description') or ''}"] if x)
    who = (o.get("persona") or {}).get("presenter") or ""
    persona_note = ""
    if o.get("idea"):
        persona_note += ("THE PRODUCT WE ARE MAKING (picked by the creator — keep its title, promise, size and chapters "
                         "unless one is plainly weak):\n" + json.dumps(o["idea"], ensure_ascii=False) + "\n\n")
    if (o.get("persona") or {}).get("given"):
        persona_note += ("THE CREATOR ALREADY DECIDED WHO THE HOST IS — keep every fact of this and only fill in what "
                         "is missing:\n" + o["persona"]["given"])
    prompt = (PLAN_PROMPT.replace("[CHANNEL]", channel)
              .replace("[PRESENTER]", presenter_text(who) or o.get("presenter_text") or "(not given)")
              .replace("[PERSONA_NOTE]", persona_note)
              .replace("[RESEARCH]", _research_brief(slug) or "(no research — plan from the niche)")
              .replace("[SHAPE]", kind_of(o)["shape"].strip())
              .replace("[VOLUMES]", str(volumes)).replace("[PER_VOLUME]", str(per_volume)))
    log(f"Claude: planning the book ({volumes} volume(s) × {per_volume} lessons)...")
    got = ask(prompt, max_tokens=24000)
    # numbered straight through, whatever the model counted
    n = 0
    for vi, v in enumerate(got.get("volumes") or [], 1):
        v["n"] = vi
        v.setdefault("name", f"Volume {['One', 'Two', 'Three', 'Four'][vi - 1] if vi <= 4 else vi}")
        for si, s in enumerate(v.get("sections") or [], 1):
            s["n"] = si
            for les in s.get("lessons") or []:
                n += 1
                les["n"] = n
        lns = [les for s in v.get("sections") or [] for les in s.get("lessons") or []]
        v["first"], v["last"] = (lns[0]["n"], lns[-1]["n"]) if lns else (0, 0)
    keep_persona = {k: v for k, v in (o.get("persona") or {}).items()
                    if k in ("presenter", "photo", "given", "fixed_name")}
    o.update({k: got[k] for k in ("product", "badges", "volumes", "theme", "units", "art") if k in got})
    kd = kind_of(o)
    prod = o.setdefault("product", {})
    for key in ("unit", "units", "format"):                 # what the parts are called comes from the kind
        if not str(prod.get(key) or "").strip() or o.get("kind"):
            prod[key] = kd[key]
    o.setdefault("plug", kd["plug"])
    o["persona"] = {**(got.get("persona") or {}), **keep_persona}
    if o["persona"].get("fixed_name"):                      # the channel's name, picked in the Offer generator
        o["persona"]["name"] = o["persona"]["fixed_name"]
    o.setdefault("pricing", default_pricing(len(o.get("volumes") or [])))
    save(slug, o)
    log(f"plan: '{(o.get('product') or {}).get('title')}' — {n} lessons in {len(o.get('volumes') or [])} volume(s), "
        f"host {o['persona'].get('name')} -> offer.json (edit it freely, then run 'write')")
    review_plan(slug, force=True)
    return load(slug)


REVIEW_PROMPT = """You are the editor-in-chief reviewing the PLAN of a paid lesson book before it is written. A buyer
reads the contents page first: two lessons that teach the same thing, or an obvious question nobody answers, make
the whole book look padded. Fix the plan.

THE BOOK: [TITLE] — [SUBTITLE]
[RESEARCH]
THE PLAN (volume / section / lesson number. title — goal):
[TOC]

Find and fix:
- two lessons that teach the same thing, or one that is a sub-case of another — keep the better one and REPLACE the
  other with a lesson this book is missing;
- obvious gaps — what a buyer of this book will certainly need and no lesson covers (safety and temperatures, buying
  or setting up equipment, planning and timing, troubleshooting, storing and reheating, scaling up);
- vague, clever or clickbait titles, and titles longer than five words;
- a lesson that is plainly in the wrong section;
- titles taken from another channel's video titles — say it in this book's own words.
Every lesson keeps its NUMBER (the slot). You may change the title and goal of any slot, nothing else.

Return {"changes": [{"n": 60, "title": "New Title", "goal": "one line", "why": "what was wrong",
"rewrite": true}], "verdict": "one paragraph"}. "rewrite" is false when only the wording of the title changes and
the lesson still teaches the same thing. An empty list is fine for a plan that is already right."""


def review_plan(slug: str, force: bool = False) -> list:
    """The contents page, read by an editor before anything is written. Changed slots lose their written lesson,
    so the next 'write' fills them from the new title."""
    o = load(slug)
    f = folder(slug) / "check" / "plan_review.json"
    if f.exists() and not force:
        log("cached: plan review")
        return json.loads(f.read_text(encoding="utf-8")).get("changes") or []
    toc = "\n".join(f"V{v['n']} / {s['title']} / {les['n']}. {les['title']} — {les.get('goal', '')}"
                    for v, s, les in plan_lessons(o))
    p = o.get("product") or {}
    prompt = (REVIEW_PROMPT.replace("[TITLE]", p.get("title", "")).replace("[SUBTITLE]", p.get("subtitle", ""))
              .replace("[TOC]", toc).replace("[RESEARCH]", ("WHAT VIEWERS ASK:\n" + _research_brief(slug, words=0)[:6000])
                                                if _research_brief(slug, words=0) else ""))
    log("Claude: an editor reviews the contents before writing...")
    got = ask(prompt, max_tokens=8000)
    by_n = {int(les["n"]): les for _, _, les in plan_lessons(o)}
    changed = []
    for c in got.get("changes") or []:
        try:
            n = int(c.get("n"))
        except (TypeError, ValueError):
            continue
        les = by_n.get(n)
        if not les or not str(c.get("title") or "").strip():
            continue
        old = les["title"]
        les["title"] = str(c["title"]).strip()
        if c.get("goal"):
            les["goal"] = str(c["goal"]).strip()
        les.pop("answers", None)
        changed.append({"n": n, "from": old, "to": les["title"], "why": c.get("why", "")})
        lf = folder(slug) / "lessons" / f"{n:03d}.json"
        if lf.exists() and c.get("rewrite") is False:           # same lesson, better title: keep the text
            try:
                les_w = json.loads(lf.read_text(encoding="utf-8"))
                les_w["title"] = les["title"]
                save_lesson(slug, les_w)
                continue
            except ValueError:
                pass
        if lf.exists():
            lf.replace(lf.with_suffix(".replaced"))            # kept for reference; 'write' fills the slot again
    save(slug, o)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"changes": changed, "verdict": got.get("verdict", "")}, indent=2, ensure_ascii=False),
                 encoding="utf-8")
    for c in changed:
        log(f"  {c['n']}: {c['from']}  ->  {c['to']}   ({str(c['why'])[:80]})")
    log(f"plan review: {len(changed)} lesson(s) changed")
    return changed


def default_pricing(vols: int) -> dict:
    """One price per volume, a bundle when there are two or more. Cents, so Stripe gets exact numbers."""
    p = {"currency": "usd", "single": 3800, "guarantee_days": 14}
    if vols >= 2:
        p["bundle"] = 4900
    return p


# ════════════════════════════════════════════════════════════════════════════════
# 3. WRITE — every lesson in five parts
# ════════════════════════════════════════════════════════════════════════════════
WRITE_PROMPT = """You are writing lessons for a paid book. Readers paid real money for it, so every lesson must teach
something they could not get from the first page of search results: the real numbers, the test that tells them it
worked, the reason, and the ways people ruin it.

THE BOOK: [TITLE] — [SUBTITLE]
THE HOST (a fictional character, the book's narrator): [PERSONA]
UNITS: [UNITS]
THE WHOLE BOOK, so lessons can point at each other and never overlap:
[TOC]

[RESEARCH]

WRITE THESE LESSONS NOW (section "[SECTION]"):
[LESSONS]

Each lesson has the same five parts, so a reader always knows where to look:
1. need — what you need: plain equipment, 2-6 items, nothing exotic. (A probe thermometer is always fine.)
2. steps — how it goes: 4-8 steps, imperative, one action each, with the real numbers (temperatures, times,
   weights, amounts, distances) and the CUE to look or feel for ("until the bark doesn't smear when you touch it").
3. why — why it works: the mechanism in plain words, 2-4 sentences per idea, so they can fix it without the book.
4. mistakes — how people ruin it: 2-4 named mistakes, each with the visible symptom and the fix.
5. limits — where it doesn't hold: when the method stops working, the conditions it needs, and when a modern
   tool or a different method beats the old way. Honest.

RULES
- Accuracy first. Use well-established numbers; give ranges where practitioners differ and say what moves them.
  Anything about food safety, health, money or danger follows current official guidance (USDA/FDA for food in
  the US, the regulator for money, CDC/NHS for health). Where tradition disagrees with that guidance, say so and
  give the safe number.
- Never invent a study, a statistic, an expert, a quote or a brand. No product names — describe the thing.
- Plain, warm, direct English. Second person ("you") for instructions. The host's own voice shows in "lede" (one
  or two sentences, may use "I") and in "voice". No hype, no "game-changer", no emoji, no "in this lesson".
- 380-520 words per lesson across all fields. Dense, not padded.
- "problems" are how a reader would DESCRIBE the failure when it happens ("brisket came out dry", "pit won't hold
  temperature") — these build the index at the back.
- "numbers" are the 0-4 values a reader would want on a cheat sheet, each short ("pull pork shoulder" → "195-203°F (90-95°C), probe slides in like butter").
- "card" is the drawing for the lesson, in this style: [ART]. 1-3 panels side by side: a sequence of steps, or
  wrong vs right, or one object with its parts. Each panel's "draw" says exactly what is drawn — objects, cuts,
  tools, hands at work; never a face, never any text, letters, numbers or labels. Each panel's "label" is the
  typeset caption under it, 2-6 words, and "sub" an optional second line of up to 5 words.
- "claims" lists every specific safety, health or money claim in the lesson as one short checkable sentence each.

Return a JSON ARRAY with one object per lesson, in order:
{"n": 12, "title": "...", "lede": "...", "need": ["..."], "steps": ["..."], "why": "...",
 "mistakes": [{"wrong": "...", "fix": "..."}], "limits": "...", "voice": "one line in the host's voice",
 "numbers": [{"what": "...", "value": "..."}], "problems": ["..."], "see": [14, 22],
 "card": {"head": "SHORT HEADLINE IN CAPITALS", "layout": "steps | versus | single",
          "panels": [{"draw": "...", "label": "...", "sub": "..."}], "caption": "one short line under the drawing"},
 "safety": true, "claims": ["..."]}"""


def _toc_text(o: dict) -> str:
    out = []
    for v in o.get("volumes") or []:
        out.append(f"{v.get('name')}: {v.get('title')}")
        for s in v.get("sections") or []:
            out.append(f"  {s['title']}: " + "; ".join(f"{les['n']}. {les['title']}" for les in s.get("lessons") or []))
    return "\n".join(out)


def _persona_line(o: dict) -> str:
    p = o.get("persona") or {}
    return "; ".join(str(x) for x in [p.get("name"), f"{p.get('age')}" if p.get("age") else "", p.get("place"),
                                      p.get("years"), p.get("voice")] if x)


def _units_text(o: dict) -> str:
    return ("US: °F first with °C in brackets (225°F (107°C)), pounds and ounces with metric in brackets the first "
            "time" if (o.get("units") or "us") == "us" else "metric: °C, kg, g, cm (°F in brackets where useful)")


def write(slug: str, force: bool = False, workers: int = 3, only: list = None) -> list:
    o = load(slug)
    if not o.get("volumes"):
        sys.exit("No plan yet — run:  python offer.py plan " + slug)
    have = {int(les["n"]) for les in lessons(slug)} if not force else set()
    jobs = []
    for v in o["volumes"]:
        for s in v.get("sections") or []:
            todo = [les for les in s.get("lessons") or [] if int(les["n"]) not in have
                    and (not only or int(les["n"]) in only)]
            # sections are written in chunks of up to 6, so a reply is never long enough to be cut off
            for i in range(0, len(todo), 6):
                jobs.append((v, s, todo[i:i + 6]))
    if not jobs:
        log(f"cached: all {len(have)} lessons are written — --force to write them again")
        return lessons(slug)
    research_brief = _research_brief(slug, words=2500)
    toc = _toc_text(o)

    def one(job):
        v, s, todo = job
        ask_list = "\n".join(f"{les['n']}. {les['title']} — {les.get('goal', '')}"
                             + (f" (answers: {les['answers']})" if les.get("answers") else "") for les in todo)
        tmpl = globals()[kind_of(o)["write"]]
        prompt = (tmpl.replace("[TITLE]", (o.get("product") or {}).get("title", ""))
                  .replace("[SUBTITLE]", (o.get("product") or {}).get("subtitle", ""))
                  .replace("[PERSONA]", _persona_line(o)).replace("[UNITS]", _units_text(o))
                  .replace("[TOC]", toc).replace("[SECTION]", s["title"]).replace("[LESSONS]", ask_list)
                  .replace("[ART]", o.get("art") or "an old almanac engraving")
                  .replace("[RESEARCH]", ("WHAT THE AUDIENCE ASKS (for focus only):\n" + research_brief[:9000])
                           if research_brief else ""))
        got = ask(prompt, max_tokens=20000, want="array")
        by_n = {}
        for les in got:
            if isinstance(les, dict) and str(les.get("n", "")).isdigit():
                by_n[int(les["n"])] = les
        done = 0
        for want_l in todo:
            les = by_n.get(int(want_l["n"]))
            if not les:
                log(f"  ⚠ lesson {want_l['n']} came back missing — run 'write' again to fill it")
                continue
            les.update({"n": int(want_l["n"]), "title": want_l["title"], "section": s["n"], "volume": v["n"],
                        "section_title": s["title"]})
            save_lesson(slug, les)
            done += 1
        log(f"  wrote {done}/{len(todo)} lessons of '{s['title']}' ({todo[0]['n']}–{todo[-1]['n']})")
        return done

    log(f"Claude: writing {sum(len(j[2]) for j in jobs)} lessons in {len(jobs)} calls ({workers} at a time)...")
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        list(ex.map(one, jobs))
    out = lessons(slug)
    words = sum(_lesson_words(les) for les in out)
    log(f"write: {len(out)} lessons, {words:,} words")
    return out


def _lesson_words(les: dict) -> int:
    parts = [les.get("lede", ""), les.get("why", ""), les.get("limits", ""), les.get("voice", "")]
    parts += [str(x) for x in (les.get("steps") or [])]
    parts += [f"{m.get('wrong', '')} {m.get('fix', '')}" for m in les.get("mistakes") or [] if isinstance(m, dict)]
    return sum(len(str(p).split()) for p in parts)


# ════════════════════════════════════════════════════════════════════════════════
# 4. CHECK — an editor on every section, the web on every safety claim
# ════════════════════════════════════════════════════════════════════════════════
EDIT_PROMPT = """You are the technical editor of a paid how-to book. Your job is to make sure every lesson below is
correct, specific, safe and worth paying for — and to fix what is not. You are strict and you know the craft.

THE BOOK: [TITLE]. UNITS: [UNITS]
THE WHOLE BOOK (for cross-references):
[TOC]

LESSONS TO EDIT:
[LESSONS]

Check every lesson for:
- wrong or doubtful numbers (temperatures, times, ratios, weights) — correct them to well-established values;
- anything unsafe or against current official guidance (food safety, fire, health, money) — fix it and say why;
- vague steps with no number or no cue — make them concrete;
- a "mistakes" item without a visible symptom or a fix, a "limits" that is not honest about where it fails;
- contradictions with another lesson; "see" references that point at the wrong lesson;
- invented studies, statistics, experts or brand names — remove them;
- a card panel that asks for text, a face or something impossible to draw clearly.

Return a JSON object: {"patches": [{"n": 12, "field": "steps", "value": <the full new value of that field>,
"why": "what was wrong"}], "verdict": "one paragraph on the quality of this section"}.
Allowed fields: lede, need, steps, why, mistakes, limits, voice, numbers, problems, see, card, claims, safety.
Only patch what is actually wrong or weak. An empty patch list is a fine answer for a good section."""

FACT_PROMPT = """Check these statements from a how-to book against CURRENT official guidance and reliable references,
using web search. For food: USDA FSIS and FDA (Food Code). For health: CDC / NHS / NIH. For money: the regulator
(SEC, IRS, FCA...). For fire and equipment: NFPA or the manufacturer's safety guidance.

[CLAIMS]

Return a JSON ARRAY, one object per statement, in order:
{"i": 1, "ok": true or false, "correct": "if not ok: the corrected statement, same length", "source": "the source
you checked, by name (no links)", "note": "short"}
Mark "ok": false only when the statement is wrong or unsafe as written, not when it is merely less precise."""


def _apply_patches(slug: str, patches: list, log_lines: list, by_n: dict) -> int:
    allowed = {"lede", "need", "steps", "why", "mistakes", "limits", "voice", "numbers", "problems", "see", "card",
               "claims", "safety"}
    n_done = 0
    for p in patches or []:
        try:
            n, field = int(p.get("n")), str(p.get("field"))
        except (TypeError, ValueError):
            continue
        if n not in by_n or field not in allowed or "value" not in p:
            continue
        les = by_n[n]
        les[field] = p["value"]
        les.setdefault("edits", []).append({"field": field, "why": str(p.get("why") or "")[:300]})
        save_lesson(slug, les)
        log_lines.append(f"- **{n}. {les.get('title')}** — `{field}`: {p.get('why') or ''}")
        n_done += 1
    return n_done


_OFFICIAL = re.compile(r"\b(USDA|FSIS|FDA|Food Code|CDC|NHS|NIH|WHO|EFSA|FSA|NFPA|CPSC|EPA|OSHA|SEC|IRS|FCA|FINRA|"
                       r"CFPB|HMRC|Health Canada|CFIA|Food Standards)\b")


def official_sources(sources) -> list:
    """The sources a reader can trust by name (the page and the book print these), shortest form, no duplicates."""
    out, seen = [], set()
    for src in sorted({str(x).strip() for x in sources if str(x).strip()}, key=len):
        key = re.sub(r"[^a-z]", "", re.sub(r"\(.*?\)|\s/\s.*$", "", src.lower()))
        if _OFFICIAL.search(src) and len(src) <= 90 and key not in seen:
            seen.add(key)
            out.append(src)
    return sorted(out)[:8]


def check(slug: str, force: bool = False, web: bool = True, workers: int = 3) -> None:
    o = load(slug)
    all_l = lessons(slug)
    if not all_l:
        sys.exit("Nothing written yet — run:  python offer.py write " + slug)
    d = folder(slug) / "check"
    d.mkdir(parents=True, exist_ok=True)
    by_n = {int(les["n"]): les for les in all_l}
    toc = _toc_text(o)
    sections = {}
    for les in all_l:
        sections.setdefault((les.get("volume", 1), les.get("section", 1)), []).append(les)

    def edit(key):
        f = d / f"edit_v{key[0]}_s{key[1]}.json"
        if f.exists() and not force:
            return json.loads(f.read_text(encoding="utf-8"))
        group = sections[key]
        prompt = (EDIT_PROMPT.replace("[TITLE]", (o.get("product") or {}).get("title", ""))
                  .replace("[UNITS]", _units_text(o)).replace("[TOC]", toc)
                  .replace("[LESSONS]", json.dumps(group, ensure_ascii=False, indent=1)))
        got = ask(prompt, max_tokens=16000)
        f.write_text(json.dumps(got, indent=2, ensure_ascii=False), encoding="utf-8")
        return got

    log(f"Claude: editing {len(sections)} sections ({workers} at a time)...")
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        results = list(ex.map(edit, sorted(sections)))
    lines = [f"# Check log — {(o.get('product') or {}).get('title', slug)}", "",
             f"{len(all_l)} lessons, edited section by section, then every safety claim checked against "
             f"official guidance on the web.", "", "## Editor"]
    patched = 0
    for key, res in zip(sorted(sections), results):
        title = sections[key][0].get("section_title") or f"Section {key[1]}"
        lines += ["", f"### Volume {key[0]} · {title}", "", str(res.get("verdict") or "").strip(), ""]
        if res.get("_applied"):
            lines.append(f"(patches applied earlier: {res['_applied']})")
            continue
        k = _apply_patches(slug, res.get("patches") or [], lines, by_n)
        patched += k
        res["_applied"] = k
        (d / f"edit_v{key[0]}_s{key[1]}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False),
                                                           encoding="utf-8")
    log(f"check: the editor changed {patched} field(s)")

    # the web check: every safety claim, in batches
    sources = set()
    if web:
        claims = [(les["n"], c) for les in sorted(by_n.values(), key=lambda x: x["n"])
                  if les.get("safety") for c in (les.get("claims") or []) if str(c).strip()]
        lines += ["", "## Safety claims checked on the web", ""]
        fact_f = d / "facts.json"
        facts = json.loads(fact_f.read_text(encoding="utf-8")) if fact_f.exists() and not force else []
        done_keys = {(f.get("n"), f.get("claim")) for f in facts}
        todo = [(n, c) for n, c in claims if (n, c) not in done_keys]
        for i in range(0, len(todo), 25):
            batch = todo[i:i + 25]
            log(f"Claude + web: checking {len(batch)} safety claims ({i + 1}-{i + len(batch)} of {len(todo)})...")
            text = "\n".join(f"{k + 1}. {c}" for k, (_, c) in enumerate(batch))
            try:
                raw = research_call(FACT_PROMPT.replace("[CLAIMS]", text) +
                                    "\n\nReply with ONLY the JSON array.")
                got = engine()._json_array(raw) or []
            except Exception as e:                      # noqa: BLE001 - the editor pass already ran
                log(f"  ⚠ web check failed ({str(e)[:100]}) — those claims stay as the editor left them")
                got = []
            for row in got:
                try:
                    k = int(row.get("i")) - 1
                except (TypeError, ValueError):
                    continue
                if 0 <= k < len(batch):
                    n, c = batch[k]
                    facts.append({"n": n, "claim": c, "ok": bool(row.get("ok", True)),
                                  "correct": row.get("correct") or "", "source": row.get("source") or "",
                                  "note": row.get("note") or ""})
            fact_f.write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")
        wrong = [f for f in facts if not f.get("ok") and not f.get("fixed")]
        for f in facts:
            if f.get("source"):
                sources.add(str(f["source"]).strip())
        if wrong:
            log(f"check: {len(wrong)} claim(s) were wrong — the lessons are corrected")
            groups = {}
            for f in wrong:
                groups.setdefault(f["n"], []).append(f)
            fix_prompt = ("These lessons contain statements that a check against official guidance found wrong. "
                          "Rewrite ONLY the fields that contain them so the lesson states the corrected fact "
                          "naturally, keeping everything else.\n\n")
            for n, fs in groups.items():
                fix_prompt += (f"LESSON {n}:\n{json.dumps(by_n.get(n), ensure_ascii=False)}\nWRONG -> RIGHT:\n" +
                               "\n".join(f"- {x['claim']} -> {x['correct']} ({x['source']})" for x in fs) + "\n\n")
            fix_prompt += ('Return {"patches": [{"n": 12, "field": "steps", "value": <full new value>, '
                           '"why": "..."}]}')
            try:
                res = ask(fix_prompt, max_tokens=12000)
                _apply_patches(slug, res.get("patches") or [], lines, by_n)
                for f in wrong:
                    f["fixed"] = True
                fact_f.write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception as e:                      # noqa: BLE001
                log(f"  ⚠ could not apply the corrections ({str(e)[:100]}) — see check/facts.json")
        for f in facts:
            mark = "✓" if f.get("ok") else "✗ corrected"
            lines.append(f"- {mark} ({f['n']}) {f['claim']}" + (f" → {f['correct']}" if not f.get("ok") else "")
                         + (f" — *{f['source']}*" if f.get("source") else ""))
    o = load(slug)
    o["checked"] = {"at": time.strftime("%Y-%m-%d"), "sources": official_sources(sources), "web": bool(web),
                    "all_sources": sorted(sources)[:40]}
    save(slug, o)
    (d / "CHECK-LOG.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"check: log -> {d / 'CHECK-LOG.md'}")


# ════════════════════════════════════════════════════════════════════════════════
# 5. COPY — the sales page and the front matter, from the real lessons
# ════════════════════════════════════════════════════════════════════════════════
COPY_PROMPT = """Write the sales page and the book's front matter for this product. The page sells to YouTube viewers
who already like the host. The tone is calm, specific and honest — like a good old shop sign, never like a funnel.
Read the facts below; every claim on the page must be true of THIS book.

THE PRODUCT: [PRODUCT]
THE HOST (fictional, AI-generated — the page says so): [PERSONA]
THE CHANNEL: [CHANNEL]
PRICES: [PRICES]
DELIVERY: [DELIVERY]
THE BOOK, every lesson:
[TOC]
SAMPLE LESSONS (real text from the book):
[SAMPLES]
THE NUMBERS (exact — use each only for what its name says: "problems_in_index" = symptoms listed in the
"look up the failure" index at the back; "mistakes_named" = mistakes with their fix inside the lessons;
"numbers_in_reference" = values in the numbers section): [COUNTS]

RULES
- Every number you state about the book must match THE NUMBERS above.
- No invented reviews, ratings, sales counts, scarcity, "as seen on", or claims about results ("lose 10 pounds").
- "arithmetic" only when the niche has a real money comparison (cooking at home vs buying it, doing the job
  yourself vs paying a tradesman). Use typical figures, round, and say in "foot" that they are typical and vary.
  Otherwise return null.
- The FAQ must include: what do I get; which volume first (ONLY when there is more than one volume — never ask
  it for a single book); how do I get it after paying; can
  I print it; is the host a real person (answer honestly: an AI-generated character, methods real, numbers
  checked); is the advice safe; what if it isn't useful (the guarantee); how do I pay.
- "origin" is a short story in the host's own voice of why the book got written down (6-9 sentences), signed with
  the first name. Specific, human, no clichés. It is fiction consistent with the persona.

Return ONE JSON object:
{"ticker": "one line for the bar at the very top: lessons · prices · guarantee",
 "hero": "one paragraph (60-90 words): what's inside, concretely, ending on what it doesn't need",
 "not_recipe": {"kicker": "2-4 words", "head": "a headline", "body": "2-3 sentences: the moment this book is for"},
 "parts": [PARTS_JSON],
   (these are the five parts EVERY [UNIT] has — each "line" says, in under 14 words, what that part of a lesson
   gives the reader, e.g. "How people ruin it": "The common mistakes, named, each with the sign it's happening and the fix")
 "different": [{"head": "Look up the failure", "body": "..."}, {"head": "...", "body": "..."}, {"head": "...", "body": "..."}, {"head": "...", "body": "..."}],
 "arithmetic": {"kicker": "THE ARITHMETIC", "head": "...", "body": "...", "foot": "..."} or null,
 "outcomes": ["5 concrete things the reader will be able to do"],
 "volume_heads": [{"n": 1, "kicker": "VOLUME ONE · SIX PARTS", "head": "From X to Y", "intro": "one or two sentences"}],
 "inside": {"head": "Every lesson has a drawing", "body": "one sentence"},
 "origin": {"kicker": "WHY THIS GOT WRITTEN DOWN", "head": "a quoted line", "body": ["paragraphs"], "sign": "— Name"},
 "about": {"kicker": "WHO'S TALKING", "body": ["2-3 short paragraphs"], "quote": "a closing line in their voice"},
 "for_you": ["5-6 specific situations"], "not_for_you": ["3 honest ones"],
 "faq": [{"q": "...", "a": "..."}],
 "final": {"head": "a short closing headline", "body": "one or two sentences"},
 "how_to_use": ["3-4 short paragraphs for the book's 'How to use this book' page, in the host's voice"],
 "meta": {"title": "the page <title>", "description": "150 characters for search and sharing"}}"""


def copy_text(slug: str, force: bool = False) -> dict:
    o = load(slug)
    f = folder(slug) / "copy.json"
    if f.exists() and not force:
        log(f"cached: copy ({f.name})")
        return json.loads(f.read_text(encoding="utf-8"))
    ls = lessons(slug)
    if not ls:
        sys.exit("Write the lessons first:  python offer.py write " + slug)
    pr = o.get("pricing") or default_pricing(len(o.get("volumes") or []))
    vols = o.get("volumes") or []
    prices = f"each volume {money(pr['single'], pr['currency'])}" + (
        f", all {len(vols)} together {money(pr['bundle'], pr['currency'])}" if pr.get("bundle") and len(vols) > 1
        else "") + f"; {pr.get('guarantee_days', 14)}-day money-back guarantee"
    mode = ((o.get("checkout") or {}).get("mode") or "stripe")
    delivery = ("Stripe checkout (card, Apple Pay, Google Pay); the download page opens right after payment and the "
                "PDF links work from it" if mode == "stripe" else
                "the checkout platform takes the payment and emails the PDF")
    samples = []
    step = max(1, len(ls) // 6)
    for les in ls[::step][:6]:
        samples.append(json.dumps({k: les.get(k) for k in ("n", "title", "lede", "steps", "mistakes", "limits")},
                                  ensure_ascii=False))
    counts = book_counts(o, ls)
    chan = o.get("channel") or {}
    prompt = (COPY_PROMPT.replace("[PRODUCT]", json.dumps(o.get("product") or {}, ensure_ascii=False))
              .replace("[PERSONA]", json.dumps({k: v for k, v in (o.get("persona") or {}).items()
                                                if k not in ("photo", "presenter")}, ensure_ascii=False))
              .replace("[CHANNEL]", f"{chan.get('name') or ''} {chan.get('url') or ''}".strip() or "(new channel)")
              .replace("[PRICES]", prices).replace("[DELIVERY]", delivery).replace("[TOC]", _toc_text(o))
              .replace("[SAMPLES]", "\n".join(samples)).replace("[COUNTS]", json.dumps(counts))
              .replace("[PARTS_JSON]", "[" + ", ".join(json.dumps({"name": n, "line": "..."})
                                                      for n in kind_of(o)["parts"]) + "]")
              .replace("[UNIT]", str((o.get("product") or {}).get("unit") or kind_of(o)["unit"]).upper()))
    log("Claude: writing the sales page and the front matter...")
    got = ask(prompt, max_tokens=16000)
    f.write_text(json.dumps(got, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"copy: {len(got.get('faq') or [])} questions, {len(got.get('outcomes') or [])} outcomes -> {f.name}")
    return got


def book_counts(o: dict, ls: list = None) -> dict:
    ls = ls if ls is not None else []
    probs = {p.strip().lower() for les in ls for p in (les.get("problems") or []) if str(p).strip()}
    return {"lessons": len(ls) or sum(1 for _ in plan_lessons(o)), "volumes": len(o.get("volumes") or []),
            "sections": sum(len(v.get("sections") or []) for v in o.get("volumes") or []),
            "problems_in_index": len(probs), "drawings": len(ls) or sum(1 for _ in plan_lessons(o)),
            "mistakes_named": sum(len(les.get("mistakes") or []) for les in ls),
            "numbers_in_reference": sum(len(les.get("numbers") or []) for les in ls),
            "guarantee_days": (o.get("pricing") or {}).get("guarantee_days", 14)}


def money(cents: int, currency: str = "usd") -> str:
    sym = {"usd": "$", "eur": "€", "gbp": "£", "cad": "CA$", "aud": "A$"}.get((currency or "usd").lower(), "")
    v = int(cents) / 100
    s = f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"
    return f"{sym}{s}" if sym else f"{s} {currency.upper()}"


# ════════════════════════════════════════════════════════════════════════════════
# 6. DRAW — one engraving per lesson, the presenter holding the book
# ════════════════════════════════════════════════════════════════════════════════
DRAW_STYLE = (" Laid out as one wide sheet: the vignettes sit side by side in a single row, evenly spaced, each "
              "centred in its own third (or half), with generous plain paper around and between them. "
              "NO text, letters, numbers, labels, captions, arrows with words, signatures or borders anywhere. "
              "No faces — hands and forearms only where a person is needed. Plain off-white paper background, "
              "no scenery behind the objects, no frame.")


def _card_prompt(o: dict, les: dict) -> str:
    card = les.get("card") or {}
    panels = [p for p in (card.get("panels") or []) if isinstance(p, dict) and p.get("draw")][:3]
    art = o.get("art") or ("19th-century engraving, black ink with fine hatching and cross-hatching, a light "
                           "hand-tinted wash of muted rust red on the main subject only")
    if not panels:
        panels = [{"draw": les.get("title", "")}]
    if len(panels) == 1:
        what = f"One single drawing, centred: {panels[0]['draw'].rstrip('. ')}."
    else:
        what = f"{len(panels)} separate drawings side by side, left to right: " + " ".join(
            f"({i}) {p['draw'].rstrip('. ')}." for i, p in enumerate(panels, 1))
    niche = str(o.get("niche") or "").strip().rstrip(".")
    about = f" about {niche[:160]}" if niche else ""
    return (f"An illustration for a printed how-to book{about} — every object is the one this craft really uses "
            f"(read each word in that sense), drawn as {art}. {what}{DRAW_STYLE}")


def draw(slug: str, force: bool = False, workers: int = 4, only: list = None, qa: bool = True) -> None:
    o = load(slug)
    ls = lessons(slug)
    if not ls:
        sys.exit("Write the lessons first:  python offer.py write " + slug)
    import offer_render as R
    whole = force and not only                          # --only 14 --force redraws lesson 14, not the host
    por = portrait(slug, force=whole)
    cv = folder(slug) / "build" / "covers" / "volume-1.png"
    stale = cv.exists() and por.exists() and por.stat().st_mtime > cv.stat().st_mtime
    R.covers(slug, load(slug), force=whole or stale)    # typeset, no AI: the title is always spelled right
    d = folder(slug) / "art"
    d.mkdir(parents=True, exist_ok=True)
    todo = [les for les in ls if (force or not (d / f"{int(les['n']):03d}.png").exists())
            and (not only or int(les["n"]) in only)]
    mv = engine()

    def one(les):
        dest = d / f"{int(les['n']):03d}.png"
        try:
            mv.image_gen(_card_prompt(o, les), dest, f"lesson {les['n']}",
                         kie_create_fn=getattr(mv, "_kie_create", None))
            return 1
        except BaseException as e:                      # noqa: BLE001 - one drawing never stops the book
            log(f"  ⚠ lesson {les['n']}: no drawing ({str(e)[:120]}) — run 'draw' again later")
            return 0

    if todo:
        log(f"drawing {len(todo)} lesson illustrations ({workers} at a time, provider "
            f"{mv._image_provider()})...")
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            got = sum(ex.map(one, todo))
        # a busy image service drops parallel calls: whatever failed gets one calm pass, one at a time
        missed = [les for les in todo if not (d / f"{int(les['n']):03d}.png").exists()]
        if missed:
            log(f"draw: {len(missed)} failed in parallel — trying them again one by one")
            for les in missed:
                time.sleep(8)
                got += one(les)
        log(f"draw: {got}/{len(todo)} new drawings")
        o = load(slug)
        o.setdefault("spend", {})["images"] = int(o.get("spend", {}).get("images", 0)) + got
        save(slug, o)
    else:
        log("cached: every lesson has its drawing")
    if qa:
        qa_drawings(slug)
    holding(slug, force=whole)


QA_PROMPT = """You are the art editor of an illustrated how-to book about [NICHE]. Below are [N] drawings, in order.
For each one, this is what it was supposed to show, panel by panel, left to right:

[BRIEFS]

Check every drawing: does it show those things, recognisably, as this craft really uses them (a smoker's firebox,
not a house stove; a brisket, not a ham)? Is there any text, letters or numbers in it? Is anything grotesque,
broken or unusable in a printed book (melted hands, extra fingers, a face where none was asked)?
Return a JSON array, one object per drawing in order: {"n": <lesson number>, "ok": true or false,
"fix": "if not ok: one sentence telling the illustrator what to draw differently"}"""


def qa_drawings(slug: str, force: bool = False, batch: int = 6, _round: int = 1) -> list:
    """Claude looks at every drawing against its brief; a wrong one is drawn again with the correction and looked at
    once more (two rounds — a third rarely fixes what two did not)."""
    o = load(slug)
    f = folder(slug)
    qf = f / "check" / "drawings.json"
    try:
        done = {} if force else {int(k): v for k, v in json.loads(qf.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError):
        done = {}
    ls = [les for les in lessons(slug) if (f / "art" / f"{int(les['n']):03d}.png").exists()]
    todo = [les for les in ls if int(les["n"]) not in done or
            (f / "art" / f"{int(les['n']):03d}.png").stat().st_mtime > float(done[int(les["n"])].get("at", 0))]
    if not todo:
        return []
    from PIL import Image
    mv = engine()
    tmp = f / "build" / "qa"
    tmp.mkdir(parents=True, exist_ok=True)
    redo = []
    log(f"Claude looks at {len(todo)} drawing(s), {batch} at a time...")
    for i in range(0, len(todo), batch):
        group = todo[i:i + batch]
        paths = []
        for les in group:                                   # small copies: the check needs the content, not the detail
            p = tmp / f"{int(les['n']):03d}.jpg"
            Image.open(f / "art" / f"{int(les['n']):03d}.png").convert("RGB").resize((768, 432)).save(p, quality=80)
            paths.append(str(p))
        briefs = "\n".join(f"{k + 1}. lesson {les['n']} ({les.get('title')}): " + " | ".join(
            str(pn.get("draw") or "") for pn in ((les.get("card") or {}).get("panels") or []) if isinstance(pn, dict))
            for k, les in enumerate(group))
        prompt = (QA_PROMPT.replace("[NICHE]", str(o.get("niche") or "a craft")[:160]).replace("[N]", str(len(group)))
                  .replace("[BRIEFS]", briefs) + "\n\nReply with ONLY the JSON array.")
        try:
            got = mv._json_array(mv.claude_vision(prompt, paths, max_tokens=2000)) or []
        except Exception as e:                              # noqa: BLE001 - the check is a bonus, not a gate
            log(f"  ⚠ drawing check skipped for {group[0]['n']}–{group[-1]['n']} ({str(e)[:80]})")
            continue
        for k, row in enumerate(got[:len(group)]):
            if not isinstance(row, dict):
                continue
            les = group[k]
            n = int(les["n"])
            done[n] = {"ok": bool(row.get("ok", True)), "fix": str(row.get("fix") or ""), "at": time.time()}
            if not done[n]["ok"]:
                redo.append((les, done[n]["fix"]))
    for les, fix in redo:
        n = int(les["n"])
        log(f"  lesson {n}: drawn again — {fix[:100]}")
        try:
            mv.image_gen(_card_prompt(o, les) + " CORRECTION FROM THE ART EDITOR: " + fix, f / "art" / f"{n:03d}.png",
                         f"lesson {n} (again)", kie_create_fn=getattr(mv, "_kie_create", None))
            # round one: checked again next round (at 0); the last round accepts it
            done[n] = {"ok": True, "fix": fix, "redrawn": True, "at": (time.time() + 1) if _round >= 2 else 0}
        except BaseException as e:                          # noqa: BLE001
            log(f"  ⚠ lesson {n}: could not redraw ({str(e)[:80]})")
    qf.parent.mkdir(parents=True, exist_ok=True)
    qf.write_text(json.dumps({str(k): v for k, v in sorted(done.items())}, indent=2, ensure_ascii=False),
                  encoding="utf-8")
    log(f"drawing check (round {_round}): {len(todo) - len(redo)} fine, {len(redo)} drawn again")
    if redo and _round < 2:
        return redo + qa_drawings(slug, batch=batch, _round=_round + 1)
    return redo


PORTRAIT_PROMPT = ("The same person as in the reference image — exactly the same face, age, skin, hair, beard, "
                   "headwear and clothes, in the same place with the same light — photographed for the cover of their "
                   "book: head and shoulders, facing the camera, calm and steady, mouth closed, a quiet confident look. "
                   "Photorealistic, natural daylight, the same camera look as the reference. No text, no watermark.")


def portrait(slug: str, force: bool = False) -> Path:
    """A calm cover portrait of the host from the presenter's picture (a talking frame looks wrong on a book)."""
    o = load(slug)
    dest = folder(slug) / "art" / "portrait.png"
    photo = Path((o.get("persona") or {}).get("photo") or "")
    if (dest.exists() and not force) or not photo.is_file():
        return dest
    mv = engine()
    url = mv.host_image(photo)
    if not url:
        return dest
    log("drawing the cover portrait of the host...")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        mv.image_gen(PORTRAIT_PROMPT, dest, "cover portrait", ref_urls=[url],
                     kie_create_fn=getattr(mv, "_kie_create", None))
    except BaseException as e:                          # noqa: BLE001 - the presenter's own picture stands in
        log(f"  ⚠ cover portrait failed ({str(e)[:100]}) — the presenter picture is used as it is")
    return dest


HOLD_PROMPT = ("The person from the reference image — exactly the same face, beard, hair, skin, headwear and clothes, "
               "in the same place with the same light — holds a closed paperback book up to the camera in both hands "
               "at chest height — the whole book inside the frame, with some of his shirt visible below it. The book's "
               "front cover faces the camera squarely, flat and fully visible, and is ONE "
               "FLAT UNIFORM PURE BRIGHT GREEN colour (#00FF00, like a chroma-key screen) with nothing printed on it — "
               "no title, no picture, no texture. His fingers hold the edges and may overlap the cover a little. He looks "
               "into the camera, calm and serious. Photorealistic, the same camera and lens as the reference, 16:9.")


def _largest_blob(mask, step: int = 4):
    """The largest connected region of a boolean mask (found on a 1/step grid, returned full size)."""
    import numpy as np
    small = mask[::step, ::step]
    h, w = small.shape
    seen = np.zeros_like(small, dtype=bool)
    best, best_n = None, 0
    for y0, x0 in zip(*np.nonzero(small)):
        if seen[y0, x0]:
            continue
        stack, pts = [(y0, x0)], []
        seen[y0, x0] = True
        while stack:
            y, x = stack.pop()
            pts.append((y, x))
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < h and 0 <= xx < w and small[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True
                    stack.append((yy, xx))
        if len(pts) > best_n:
            best, best_n = pts, len(pts)
    keep = np.zeros_like(small, dtype=bool)
    if best:
        ys, xs = zip(*best)
        keep[list(ys), list(xs)] = True
    big = np.kron(keep, np.ones((step, step), dtype=bool))[:mask.shape[0], :mask.shape[1]]
    return mask & big


def _green_quad(im):
    """The four corners (tl, tr, br, bl) of the green cover and its mask, or (None, None). Only saturated
    chroma green counts (leaves outside the shed are green too), only the largest patch of it, and a book
    cut off by the bottom of the frame gets its full height back from the cover's 2:3 shape."""
    import numpy as np
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mask = (g > 150) & (g - np.maximum(r, b) > 90)
    if mask.sum() < im.width * im.height * 0.02:
        return None, None
    mask = _largest_blob(mask)
    ys, xs = np.nonzero(mask)
    if len(xs) < im.width * im.height * 0.02:              # no cover, or a sliver of one
        return None, None
    s, d = xs + ys, xs - ys
    tl = (int(xs[s.argmin()]), int(ys[s.argmin()]))
    br = (int(xs[s.argmax()]), int(ys[s.argmax()]))
    tr = (int(xs[d.argmax()]), int(ys[d.argmax()]))
    bl = (int(xs[d.argmin()]), int(ys[d.argmin()]))
    if ys.max() >= im.height - 3:                          # the frame cuts the book: rebuild its bottom edge
        w = ((tr[0] - tl[0]) ** 2 + (tr[1] - tl[1]) ** 2) ** 0.5
        ux, uy = (tr[0] - tl[0]) / w, (tr[1] - tl[1]) / w
        h = w * 1.5
        bl = (tl[0] - uy * h, tl[1] + ux * h)
        br = (tr[0] - uy * h, tr[1] + ux * h)
    w = ((tr[0] - tl[0]) + (br[0] - bl[0])) / 2
    h = ((bl[1] - tl[1]) + (br[1] - tr[1])) / 2
    if h <= 0 or not 0.45 <= w / h <= 0.95:                # a book stands taller than it is wide
        return None, None
    return (tl, tr, br, bl), mask


def _paste_cover(photo, cover, quad, mask):
    """The typeset cover into the green quad, under his fingers, lit like the green was."""
    import numpy as np
    from PIL import Image, ImageFilter
    W, H = photo.size
    cw, ch = cover.size
    src = [(0, 0), (cw, 0), (cw, ch), (0, ch)]
    # PIL's PERSPECTIVE maps an OUTPUT pixel to an INPUT pixel: solve for the 8 coefficients
    A, B = [], []
    for (x, y), (u, v) in zip(quad, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); B.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); B.append(v)
    coef = np.linalg.solve(np.array(A, float), np.array(B, float))
    warped = cover.convert("RGB").transform((W, H), Image.PERSPECTIVE, tuple(coef), Image.BICUBIC)
    a = np.asarray(photo.convert("RGB")).astype(np.float32)
    g = a[..., 1]
    m = mask.astype(np.float32)
    lum = np.median(g[mask]) or 1.0
    shade = np.clip(g / lum, 0.62, 1.12)[..., None]          # the light across the green, laid on the cover
    out_c = np.asarray(warped).astype(np.float32) * shade
    m_img = Image.fromarray((m * 255).astype("uint8"))
    grown = m_img.filter(ImageFilter.MaxFilter(5))           # 2 px past the hard edge: the green's soft rim too
    soft = (np.asarray(grown.filter(ImageFilter.GaussianBlur(0.8))) / 255.0)[..., None]
    out = a * (1 - soft) + out_c * soft
    # green spill on the fingers and the book's edges: around the cover nothing may stay greener than red/blue allow
    band = np.asarray(m_img.filter(ImageFilter.MaxFilter(15))) > 0
    o = out.copy()
    cap = np.maximum(o[..., 0], o[..., 2]) + 4
    o[..., 1] = np.where(band, np.minimum(o[..., 1], cap), np.minimum(o[..., 1], cap * 1.08 + 6))
    return Image.fromarray(np.clip(o, 0, 255).astype("uint8"))


def holding(slug: str, force: bool = False, tries: int = 3) -> Path:
    """The host holding volume one — the taped photograph the videos open the mention with. The image model draws
    him with a blank green book; the real typeset cover is laid into it here, because a model asked to copy a
    cover invents its own title (it drew "The Long Road Home — James Carter" for this book)."""
    from PIL import Image
    o = load(slug)
    f = folder(slug)
    dest = f / "art" / "holding.png"
    if dest.exists() and not force:
        return dest
    photo = Path((o.get("persona") or {}).get("photo") or "")
    cover = f / "build" / "covers" / "volume-1.png"
    if not photo.is_file() or not cover.is_file():
        log("  holding photo: skipped (no presenter picture or no cover yet)")
        return Path()
    mv = engine()
    ref = mv.host_image(photo)
    if not ref:
        log("  holding photo: skipped — the presenter picture could not be put online for the image service")
        return Path()
    raw = f / "art" / "holding_green.png"
    for attempt in range(1, tries + 1):
        log(f"drawing the host holding the book (attempt {attempt})...")
        try:
            mv.image_gen(HOLD_PROMPT, raw, "host holding the book", ref_urls=[ref],
                         kie_create_fn=getattr(mv, "_kie_create", None))
        except BaseException as e:                      # noqa: BLE001
            log(f"  ⚠ {str(e)[:120]}")
            continue
        im = Image.open(raw)
        quad, mask = _green_quad(im)
        if quad is None:
            log("  the green cover was not found cleanly — drawing it again")
            continue
        _paste_cover(im, Image.open(cover), quad, mask).save(dest)
        log(f"  holding photo: cover laid in -> {dest.name}")
        return dest
    log("  ⚠ no usable holding photo — the video mention shows the cover on paper instead")
    if dest.exists():
        dest.unlink()
    return Path()


# ════════════════════════════════════════════════════════════════════════════════
# LINKS — one short link and QR per video
# ════════════════════════════════════════════════════════════════════════════════
def links_file(slug: str) -> Path:
    return folder(slug) / "links.json"


def video_link(slug: str, title: str) -> dict:
    """The short link of one video: the same title always gets the same number."""
    o = load(slug)
    lf = links_file(slug)
    try:
        data = json.loads(lf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {"next": 1, "videos": {}}
    key = re.sub(r"\s+", " ", (title or "").strip().lower())
    row = data["videos"].get(key)
    if not row:
        num = f"{int(data.get('next', 1)):03d}"
        data["next"] = int(data.get("next", 1)) + 1
        row = {"n": num, "title": title.strip(), "created": time.strftime("%Y-%m-%d %H:%M")}
        data["videos"][key] = row
        lf.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    domain = site_domain(o)
    url = f"https://{domain}/{row['n']}" if domain else ""
    qr_png = folder(slug) / "links" / f"{row['n']}.png"
    if url and not qr_png.exists():
        import offer_render as R
        R.qr_files(url, qr_png)
    return {"n": row["n"], "url": url, "short": f"{domain}/{row['n']}" if domain else "", "qr": str(qr_png)
            if qr_png.exists() else "", "line": description_line(o, row["n"])}


def site_domain(o: dict) -> str:
    d = str((o.get("site") or {}).get("domain") or "").strip().lower()
    d = re.sub(r"^https?://", "", d).strip("/")
    return d


def description_line(o: dict, num: str) -> str:
    """The first line of every video description."""
    p = o.get("product") or {}
    pr = o.get("pricing") or {}
    n = sum(1 for _ in plan_lessons(o))
    vols = len(o.get("volumes") or [])
    price = (f"{money(pr['bundle'], pr.get('currency', 'usd'))} for both" if pr.get("bundle") and vols > 1
             else money(pr.get("single", 3800), pr.get("currency", "usd")))
    dom = site_domain(o)
    where = f"{dom}/{num}" if dom else "(link — set site.domain)"
    what = f"{n} illustrated lessons" + (f", {vols} volumes" if vols > 1 else "")
    return f"📖 {_title_case(p.get('title', 'The Book'))} — {what}, {price}: {where}"


_SMALL = {"a", "an", "and", "the", "of", "on", "in", "for", "to", "at", "by", "or", "with", "from"}


def _title_case(t: str) -> str:
    """'THE PITMAN'S PRIMER' -> 'The Pitman's Primer' (str.title() would give 'Pitman'S')."""
    if not t.isupper():
        return t
    words = t.lower().split()
    return " ".join(w if (i and w in _SMALL) else w[:1].upper() + w[1:] for i, w in enumerate(words))


# ════════════════════════════════════════════════════════════════════════════════
# IDEAS — what this channel could sell (the Product studio's first step)
# ════════════════════════════════════════════════════════════════════════════════
IDEAS_PROMPT = """You design digital products for YouTube channels whose host is an AI-generated presenter. The best of
them sell ONE thing their viewers already ask for in the comments: the finished, written-down version of what the
channel teaches, in a form they keep by the stove, the pit, the bench or the desk. Examples that sell: a
60-lesson illustrated pit book ($38, two volumes $49) for a pitmaster channel; a 550-page family cookbook with every
recipe and measure ($39.99) for a grandmother's kitchen channel, plus a cleaning book for her second channel.

THE CHANNEL: [CHANNEL]
THE NICHE: [NICHE]
THE HOST: [PRESENTER]
(The niche decides who the host is. When this presenter contradicts it — a woman's channel and a man here, a room
that has nothing to do with the niche — ignore the presenter.)
WHAT THE VIEWERS WATCH AND ASK:
[RESEARCH]

The kinds this tool can build (pick only these):
[KINDS]
"cookbook" is ONLY for food and cooking. Every other numbered how-to is a "lesson-book" (its "unit" can be job, fix,
rule ...).

Propose [N] different products this channel could sell, the strongest first. For each, be concrete and honest:
who buys it, why they would pay when the videos are free (the finished version, the order, the numbers, the index,
the page by the stove), and how the host would mention it in a video without sounding like an ad.

Return a JSON ARRAY of objects:
{"kind": "lesson-book | cookbook", "title": "the product's name, 2-5 words, sounds like a real book",
 "promise": "one sentence: what the buyer can do after it", "format": "book / cookbook / field guide ...",
 "size": 60, "unit": "lesson / recipe / rule ...", "price_usd": 38,
 "who": "who buys it, specifically", "why": "why they pay — tied to what viewers actually ask",
 "mention": "one line the host could say in a video",
 "chapters": ["5-8 chapter names, concrete"], "risk": "the one thing that could make it weak, honestly"}"""


def ideas(niche: str = "", channel: str = "", presenter: str = "", n: int = 5, slug_for_research: str = "") -> list:
    """N product ideas for a channel. Reads the channel's research when an offer folder already holds it."""
    brief = _research_brief(slug_for_research, words=3000) if slug_for_research else ""
    kinds = "\n".join(f"- {k}: {v['label']} (numbered {v['units']})" for k, v in KINDS.items())
    prompt = (IDEAS_PROMPT.replace("[CHANNEL]", channel or "(not given)").replace("[NICHE]", niche or "(not given)")
              .replace("[PRESENTER]", presenter_text(presenter) or presenter or "(not chosen)")
              .replace("[RESEARCH]", brief or "(no research yet — reason from the niche)")
              .replace("[KINDS]", kinds).replace("[N]", str(n)))
    log(f"Claude: {n} product ideas for {niche or channel or 'this channel'}...")
    got = ask(prompt, max_tokens=8000, want="array")
    out = []
    for it in got:
        if isinstance(it, dict) and it.get("title"):
            it["kind"] = it.get("kind") if it.get("kind") in KINDS else "lesson-book"
            out.append(it)
    d = root() / "_ideas"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps(
        {"niche": niche, "channel": channel, "presenter": presenter, "ideas": out}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    return out


def from_idea(idea: dict, channel: str = "", presenter: str = "", niche: str = "", slug: str = "") -> str:
    """Start an offer from a picked idea: the plan keeps its title, promise, size and chapters."""
    slug = slug or re.sub(r"[^a-z0-9]+", "-", str(idea.get("title") or "product").lower()).strip("-")[:40] or "product"
    base, k = slug, 2
    while (root() / slug / "offer.json").exists():
        slug, k = f"{base}-{k}", k + 1
    new(slug, channel, "", presenter, niche or idea.get("who", ""), "", [], idea.get("kind") or "lesson-book")
    o = load(slug)
    o["idea"] = {k: idea.get(k) for k in ("title", "promise", "format", "size", "unit", "price_usd", "who", "why",
                                          "mention", "chapters") if idea.get(k)}
    try:
        # a channel launched in German sells in its market's money (channels.LANGS: 27 EUR), not a USD conversion
        cur = str(idea.get("currency") or "").strip().lower()
        if re.fullmatch(r"[a-z]{3}", cur) and cur != "usd" and float(idea.get("price") or 0) > 0:
            o["pricing"] = {"currency": cur, "single": int(round(float(idea["price"]) * 100)),
                            "guarantee_days": int(idea.get("guarantee_days") or 14)}
        else:
            o["pricing"] = {"currency": "usd", "single": int(round(float(idea.get("price_usd") or 38) * 100)),
                            "guarantee_days": 14}
    except (TypeError, ValueError):
        pass
    save(slug, o)
    return slug


# ════════════════════════════════════════════════════════════════════════════════
# THE LIBRARY — every product made on this machine, for the app's "Your product" step
# ════════════════════════════════════════════════════════════════════════════════
def catalogue() -> list:
    """Every saved product, newest first: what the app shows as a card and what a video needs to sell it."""
    out = []
    try:
        dirs = [d for d in root().iterdir() if d.is_dir() and not d.name.startswith((".", "_"))]
    except OSError:
        return out
    for d in dirs:
        f = d / "offer.json"
        if not f.exists():
            continue
        try:
            o = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        p = o.get("product") or {}
        planned = sum(1 for _ in plan_lessons(o))
        written = len(list((d / "lessons").glob("[0-9][0-9][0-9].json"))) if (d / "lessons").exists() else 0
        pdfs = [x for x in (d / "product").glob("*.pdf") if not x.name.startswith("._")] if (d / "product").exists() else []
        pr = o.get("pricing") or {}
        many = str(p.get("units") or (str(p.get("unit") or "lesson") + "s"))
        if pdfs and site_domain(o):
            state = "ready"
        elif pdfs:
            state = "needs a domain"
        elif written:
            state = f"{written}/{planned} written"
        else:
            state = "planned" if planned else "new"
        out.append({
            "slug": d.name, "title": _title_case(p.get("title") or d.name), "format": p.get("format") or "book",
            "kind": kind_of(o)["label"], "plug": o.get("plug") or kind_of(o)["plug"],
            "line": p.get("subtitle") or p.get("promise") or "", "size": f"{planned} {many}" if planned else "",
            "price": money(pr.get("single", 3800), pr.get("currency", "usd")) if pr else "",
            "host": (o.get("persona") or {}).get("name") or "", "presenter": (o.get("persona") or {}).get("presenter") or "",
            "domain": site_domain(o), "state": state, "ready": state == "ready",
            "cover": (d / "build" / "covers" / "volume-1.png").exists(), "mtime": f.stat().st_mtime,
            # the sales video at the top of its page (offer_vsl.py): switched on, and made
            "vsl": {"on": _vsl_on(o), "made": (d / "vsl" / "vsl.mp4").exists()}})
    return sorted(out, key=lambda r: -r["mtime"])


def _vsl_on(o: dict) -> bool:
    import offer_vsl
    return offer_vsl.is_on(o)


def cover_file(slug: str) -> Path:
    return folder(slug) / "build" / "covers" / "volume-1.png"


# ════════════════════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════════════════════
def new(slug: str, channel: str = "", style: str = "", presenter: str = "", niche: str = "", persona: str = "",
        learn_from: list = None, kind: str = "") -> dict:
    f = folder(slug)
    if (f / "offer.json").exists():
        log(f"'{slug}' already exists — continuing with it")
        o = load(slug)
    else:
        o = {"slug": slug, "created": time.strftime("%Y-%m-%d")}
    st = style_info(style)
    who = presenter or ""
    photo = presenter_photo(who)
    o.update({k: v for k, v in {
        "style": style or o.get("style", ""),
        "niche": niche or o.get("niche") or st.get("description", ""),
        "channel": {**(o.get("channel") or {}), **({"url": channel} if channel else {})},
        "learn_from": learn_from if learn_from else o.get("learn_from", []),
    }.items()})
    pers = o.get("persona") or {}
    if who:
        pers["presenter"] = who
    if photo:
        pers["photo"] = str(photo)
    if persona:
        pers["given"] = persona
    o["persona"] = pers
    if kind:
        if kind not in KINDS:
            sys.exit(f"no product kind '{kind}' — one of: {', '.join(KINDS)}")
        o["kind"] = kind
    o.setdefault("checkout", {"mode": "stripe"})
    o.setdefault("site", {"domain": "", "support_email": "", "youtube": channel})
    o.setdefault("seller", {"name": "", "country": "", "address": ""})
    save(slug, o)
    log(f"offer '{slug}' -> {f}")
    if not photo:
        log("  ⚠ no presenter picture — pass --presenter <library id or image path> so the covers show the host")
    return o


def set_values(slug: str, pairs: list) -> None:
    """offer.py set slug site.domain=x.com pricing.single=2900 — dotted keys, numbers kept as numbers."""
    o = load(slug)
    for pair in pairs:
        if "=" not in pair:
            sys.exit(f"'{pair}' is not key=value")
        k, v = pair.split("=", 1)
        val = int(v) if re.fullmatch(r"-?\d+", v) else v
        cur = o
        parts = k.split(".")
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = val
        log(f"  {k} = {val!r}")
    save(slug, o)


def attach(slug: str, style: str, off: bool = False) -> None:
    """Make every video of a channel sell this book: description line, the mention in the script, the CTA."""
    f = STYLES / f"{style}.json"
    if not f.exists():
        sys.exit(f"No style '{style}' in styles/")
    st = json.loads(f.read_text(encoding="utf-8"))
    look = st.setdefault("look", {})
    if off:
        if isinstance(look.get("offer"), dict):
            look["offer"]["slug"] = ""                 # the channel keeps its settings, it just sells nothing now
        log(f"{style}: no longer sells a book")
    else:
        load(slug)
        prev = look.get("offer") if isinstance(look.get("offer"), dict) else {}
        look["offer"] = {**{"mention": True, "cta": True, "end_line": True, "at": [0.35, 0.55]}, **prev,
                         "slug": slug}
        log(f"{style}: every new video now sells '{slug}' (description line, a mention in the script, the CTA)")
    _write_durable(f, json.dumps(st, indent=1, ensure_ascii=False) + "\n")


def status(slug: str) -> None:
    o = load(slug)
    f = folder(slug)
    ls = lessons(slug)
    planned = sum(1 for _ in plan_lessons(o))
    arts = len(list((f / "art").glob("[0-9][0-9][0-9].png"))) if (f / "art").exists() else 0
    pdfs = sorted([x for x in (f / "product").glob("*.pdf") if not x.name.startswith("._")]) if (f / "product").exists() else []
    print(f"\n{(o.get('product') or {}).get('title') or slug}  ({f})")
    print(f"  host        {(o.get('persona') or {}).get('name') or '-'}   style {o.get('style') or '-'}")
    print(f"  lessons     {len(ls)}/{planned} written, {arts} drawn, "
          f"{'checked ' + o['checked']['at'] if o.get('checked') else 'NOT CHECKED'}")
    print(f"  copy        {'yes' if (f / 'copy.json').exists() else 'no'}")
    for p in pdfs:
        print(f"  product     {p.name}  ({p.stat().st_size / 1e6:.1f} MB)")
    print(f"  site        {'built' if (f / 'site' / 'index.html').exists() else 'not built'}   "
          f"domain {site_domain(o) or 'NOT SET'}")
    missing = [k for k, v in {"site.domain": site_domain(o), "site.support_email": (o.get("site") or {}).get(
        "support_email"), "seller.name": (o.get("seller") or {}).get("name"),
        "seller.country": (o.get("seller") or {}).get("country")}.items() if not v]
    if missing:
        print(f"  ⚠ missing   {', '.join(missing)}   ->  python offer.py set {slug} " +
              " ".join(f'{m}="..."' for m in missing))
    try:
        lk = json.loads(links_file(slug).read_text(encoding="utf-8"))
        print(f"  videos      {len(lk.get('videos') or {})} with a short link")
    except (OSError, ValueError):
        pass
    print()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="A product for your channel: the book, the page, the checkout.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("new", help="start an offer")
    a.add_argument("slug")
    a.add_argument("--channel", default="", help="your YouTube channel link")
    a.add_argument("--learn-from", nargs="*", default=[], help="other channels in the niche (questions only)")
    a.add_argument("--style", default="", help="the Frontier style the channel uses, e.g. workshop")
    a.add_argument("--presenter", default="", help="presenter id from assets/avatars or a picture path")
    a.add_argument("--niche", default="")
    a.add_argument("--persona", default="", help="who the host is, if you already decided (free text)")
    a.add_argument("--kind", default="", choices=[""] + list(KINDS), help="what the product is (default lesson-book)")
    for name in ("research", "plan", "review", "write", "check", "copy", "draw", "book", "site", "guide", "all"):
        p = sub.add_parser(name)
        p.add_argument("slug")
        p.add_argument("--force", action="store_true")
        if name in ("plan", "all"):
            p.add_argument("--volumes", type=int, default=1)
            p.add_argument("--lessons", type=int, default=60, help="lessons per volume")
        if name in ("write", "draw"):
            p.add_argument("--only", type=int, nargs="*", help="lesson numbers")
        if name in ("check", "all"):
            p.add_argument("--no-web", action="store_true", help="skip the web check of safety claims")
        if name == "site":
            p.add_argument("--new-token", action="store_true", help="move the PDFs to a new secret folder")
    p = sub.add_parser("link")
    p.add_argument("slug")
    p.add_argument("--title", required=True)
    p = sub.add_parser("attach")
    p.add_argument("slug")
    p.add_argument("--style", required=True)
    p.add_argument("--off", action="store_true")
    p = sub.add_parser("set")
    p.add_argument("slug")
    p.add_argument("pairs", nargs="+")
    p = sub.add_parser("status")
    p.add_argument("slug")
    p = sub.add_parser("list")
    args = ap.parse_args(argv)

    if args.cmd == "list":
        for d in sorted(root().iterdir()):
            if (d / "offer.json").exists():
                print(d.name)
        return
    if args.cmd == "new":
        new(args.slug, args.channel, args.style, args.presenter, args.niche, args.persona, args.learn_from, args.kind)
        return
    if args.cmd == "set":
        set_values(args.slug, args.pairs)
        return
    if args.cmd == "status":
        status(args.slug)
        return
    if args.cmd == "attach":
        attach(args.slug, args.style, args.off)
        return
    if args.cmd == "link":
        got = video_link(args.slug, args.title)
        print(json.dumps(got, indent=2, ensure_ascii=False))
        return
    s, force = args.slug, args.force
    try:
        set_language(load(s).get("language") or "")         # a German channel's book is written in German
    except SystemExit:
        pass
    if args.cmd in ("research", "all"):
        o = load(s)
        if (o.get("channel") or {}).get("url") or o.get("learn_from"):
            research(s, (o.get("channel") or {}).get("url", ""), o.get("learn_from") or [], force=force and
                     args.cmd == "research")
    if args.cmd in ("plan", "all"):
        plan(s, args.volumes, args.lessons, force=force and args.cmd == "plan")
    if args.cmd == "review":
        review_plan(s, force=True)
    if args.cmd in ("write", "all"):
        write(s, force=force and args.cmd == "write", only=getattr(args, "only", None))
    if args.cmd in ("check", "all"):
        check(s, force=force and args.cmd == "check", web=not args.no_web)
    if args.cmd in ("copy", "all"):
        copy_text(s, force=force and args.cmd == "copy")
    if args.cmd in ("draw", "all"):
        draw(s, force=force and args.cmd == "draw", only=getattr(args, "only", None))
    if args.cmd in ("book", "site", "guide", "all"):
        import offer_render as R
    if args.cmd in ("book", "all"):
        R.book(s, force=force)
    import offer_vsl
    if args.cmd == "all" and offer_vsl.is_on(load(s)):
        try:                                                # the sales video at the top of the page (offer_vsl.py)
            offer_vsl.make(s, site=False)
        except (Exception, SystemExit) as e:                # noqa: BLE001 - the page goes up without it
            log(f"  ⚠ sales video not made ({str(e)[:160]}) — the page is made without it; again later with:  "
                f"python offer_vsl.py make {s}")
    if args.cmd in ("site", "all"):
        R.site(s, new_token=getattr(args, "new_token", False))
    if args.cmd in ("guide", "all"):
        R.guide(s)
    if args.cmd == "all":
        try:                                                # the prompt that builds the landing page in Claude Code
            import offer_pack
            log(f"landing page prompt: {offer_pack.landing_prompt(s)}")
        except Exception as e:                              # noqa: BLE001
            log(f"  ⚠ no landing page prompt ({str(e)[:100]})")
    if args.cmd == "all":
        status(s)


if __name__ == "__main__":
    main()
