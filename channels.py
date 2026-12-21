"""channels.py — the AI-avatar channel launcher: a channel that already works, rebuilt in another language (or a new
channel built from the ones that work), step by step. Frontier Studio → AI Avatars → Channels; routes in
channels_api.py.

Robin, 2026-10-12: "paste a link from a channel … select the language … create a new persona … the AI avatar, two
variants … plan the first five videos from the most popular ones … the offer and the landing page … learn how they
write … a new style … every day a new video from the plan … translate the thumbnails … a domain … a profile picture …
walk him through the whole setup." And: a brand-new channel, inspired by the library at avatarchannels.com.

WHERE THINGS LIVE
    ~/.frontier/channels/<id>/channel.json    the project: every step's result and state (one file, atomic writes)
    ~/.frontier/channels/<id>/source/         what was read from YouTube: thumbs/, transcripts/, info/
    ~/.frontier/channels/<id>/avatar/         the drawn variants, profile.jpg, banner.jpg
    ~/.frontier/channels/<id>/thumbs/         thumbnails redrawn in the new language
    assets/avatars/mine/                       the picked host joins the presenter library (avatar.library reads it)
    styles/ch-<name>.json                      the channel's own style, written when the creator approves it

THE STEPS — each one a background task the page polls, each can be run again
    research   the channel: its About text, every video with its views, the most popular and the newest, thumbnails,
               transcripts of the best three, and avatarchannels.com's analysis + offer + funnel when it is listed
    personas   three new hosts native to the language's market: name, channel name, handle, About text, look …
    avatar     two photographs of the picked host (16:9, the presenter-library recipe) → profile picture + banner
    style      what THEIR videos look like → OUR style in plain words; approved → styles/ch-<name>.json
    voice      voices in the language that fit the host
    craft      how they write (hooks, structure, the product mention), learned from their transcripts
    plan       the first five videos: the hits translated one to one, the rest adapted
    offer      their product → ours in the language (title, price, chapters, funnel lines, landing copy) + domains
    thumb      an original thumbnail redrawn with our host and the words in the language (the 10-12 way)
    thumbs     three thumbnails of a planned video with our host, in the strong channels' recipe — channels_thumbs.py
    build      every step at once with sensible picks (Robin 2026-10-21) — the default for a new channel

Nothing here renders a video: "Make this video" posts the same /api/run as Home, and the daily video is the Workflows
block channel.plan_next feeding the Workflows' own video.make block. A video sent to be made gets its thumbnails by
itself (after_made).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("FRONTIER_CHANNELS_DIR") or (Path.home() / ".frontier" / "channels"))
CACHE = Path.home() / ".frontier" / "cache"
LIB_BASE = (os.environ.get("AVATARCHANNELS_URL") or "https://avatarchannels.com").rstrip("/")
LIB_FILE = CACHE / "avatarchannels_export.json"
LIB_TTL_S = 12 * 3600
MINE = HERE / "assets" / "avatars" / "mine"
STYLE_DIR = HERE / "styles"
THUMB_REFS = HERE / "uploads" / "thumbrefs"
UA = {"User-Agent": "Mozilla/5.0 (Frontier channel launcher)"}
STEPS = ["script", "voiceover", "images", "pexels", "video"]   # no thumbnail (Robin 2026-10-14: "don't make them at all")

# name → (code, market, domain endings to try — the local one first, the currency the market pays in)
LANGS = {
    "German": ("de", "Germany, Austria and Switzerland", ["de", "com"], "EUR"),
    "Spanish": ("es", "Mexico, Spain and Latin America", ["com", "es", "mx"], "USD"),
    "Portuguese": ("pt", "Brazil and Portugal", ["com.br", "com"], "BRL"),
    "French": ("fr", "France, Belgium and Canada", ["fr", "com"], "EUR"),
    "Italian": ("it", "Italy", ["it", "com"], "EUR"),
    "Polish": ("pl", "Poland", ["pl", "com"], "PLN"),
    "Czech": ("cs", "Czechia and Slovakia", ["cz", "com"], "CZK"),
    "Dutch": ("nl", "the Netherlands and Belgium", ["nl", "com"], "EUR"),
    "Swedish": ("sv", "Sweden", ["se", "com"], "SEK"),
    "Romanian": ("ro", "Romania", ["ro", "com"], "RON"),
    "Hungarian": ("hu", "Hungary", ["hu", "com"], "HUF"),
    "Turkish": ("tr", "Turkey", ["com.tr", "com"], "TRY"),
    "Greek": ("el", "Greece and Cyprus", ["gr", "com"], "EUR"),
    "Japanese": ("ja", "Japan", ["jp", "com"], "JPY"),
    "Korean": ("ko", "South Korea", ["kr", "com"], "KRW"),
    "Hindi": ("hi", "India", ["in", "com"], "INR"),
    "Indonesian": ("id", "Indonesia", ["id", "com"], "IDR"),
    "Vietnamese": ("vi", "Vietnam", ["vn", "com"], "VND"),
    "Arabic": ("ar", "the Gulf states and Egypt", ["com"], "USD"),
    "English": ("en", "the United States, the UK, Canada and Australia", ["com"], "USD"),
}
CODE_TO_LANG = {v[0]: k for k, v in LANGS.items()}
STEP_NAMES = ("research", "personas", "avatar", "style", "voice", "craft", "plan", "offer", "launch")

_LOCKS: dict = defaultdict(threading.RLock)
_TASKS: dict = {}                                  # (cid, task) → thread, in THIS server process
_BOOT = f"{os.getpid()}-{int(time.time())}"


class ChannelError(RuntimeError):
    """A step that cannot go on, worded for the page."""


def log(msg: str) -> None:
    print(msg, flush=True)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# STORAGE
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, obj) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, p)


def ok_id(cid: str) -> bool:
    return bool(re.fullmatch(r"\d{6}-\d{6}-[0-9a-f]{4}", str(cid or "")))


def folder(cid: str) -> Path:
    if not ok_id(cid):
        raise ChannelError("No such channel.")
    return ROOT / cid


def exists(cid: str) -> bool:
    return ok_id(cid) and (ROOT / cid / "channel.json").exists()


def load(cid: str) -> dict:
    ch = _read_json(folder(cid) / "channel.json")
    if not isinstance(ch, dict):
        raise ChannelError("This channel is not on this computer any more.")
    return ch


def save(cid: str, ch: dict) -> dict:
    ch["updated"] = time.time()
    _write_json(folder(cid) / "channel.json", ch)
    return ch


def update(cid: str, fn) -> dict:
    """Read, change and write one channel under its lock — two tasks of one channel never lose each other's work."""
    with _LOCKS[cid]:
        ch = load(cid)
        fn(ch)
        return save(cid, ch)


def all_channels() -> list:
    out = []
    if not ROOT.is_dir():
        return out
    for d in ROOT.iterdir():
        if d.is_dir() and ok_id(d.name):
            ch = _read_json(d / "channel.json")
            if isinstance(ch, dict):
                out.append(card(ch))
    out.sort(key=lambda c: -(c.get("updated") or 0))
    return out


def name_of(ch: dict) -> str:
    p = (ch.get("persona") or {}).get("data") or {}
    return str(p.get("channel_name") or "").strip() or "New channel"


def card(ch: dict) -> dict:
    """What the channel list shows."""
    src = ch.get("source") or {}
    done = progress(ch)
    av = ch.get("avatar") or {}
    return {"id": ch["id"], "name": name_of(ch), "mode": ch.get("mode"), "language": ch.get("language"),
            "source_title": src.get("title") or "", "source_avatar": src.get("avatar") or "",
            "photo": f"/api/avatar-channels/{ch['id']}/file/avatar/profile.jpg" if av.get("profile") else "",
            "steps_done": sum(1 for k in STEP_NAMES if done.get(k)), "steps": len(STEP_NAMES),
            "updated": ch.get("updated") or ch.get("created"), "created": ch.get("created"),
            "running": [k for k, t in (ch.get("tasks") or {}).items() if task_alive(ch["id"], k, t)]}


def progress(ch: dict) -> dict:
    """Which steps are finished — the page's checklist and the channel list's count read this."""
    p = ch.get("persona") or {}
    av = ch.get("avatar") or {}
    st = ch.get("style") or {}
    plan = (ch.get("plan") or {}).get("videos") or []
    return {
        "research": bool((ch.get("source") or {}).get("videos")) or bool((ch.get("source") or {}).get("refs")),
        "personas": bool(p.get("data")),
        "avatar": bool(av.get("library_id")),
        "style": bool(st.get("name")) and (STYLE_DIR / f"{st.get('name')}.json").exists(),
        "voice": bool((ch.get("voice") or {}).get("voice_id")),
        "craft": bool((ch.get("craft") or {}).get("text")),
        "plan": len(plan) >= 1,
        "offer": bool((ch.get("offer") or {}).get("proposal")),
        "launch": bool((ch.get("launch") or {}).get("done")),
    }


def create(mode: str, language: str, url: str = "", lib_slug: str = "", idea: str = "", refs=None) -> dict:
    """A new channel project. mode "translate": one source channel (a link or a library channel); "new": an idea and
    up to 3 reference channels — library slugs or YouTube links, from any niche (none: research picks the closest)."""
    mode = "new" if mode == "new" else "translate"
    if language not in LANGS:
        raise ChannelError("Pick the language of the new channel.")
    src = {}
    if mode == "translate":
        row = lib_find(lib_slug) if lib_slug else None
        link = (url or "").strip() or (row or {}).get("youtube_url") or ""
        if not link:
            raise ChannelError("Paste the channel's link — youtube.com/@name — or pick one in the library.")
        src = {"input": link[:300], "library_slug": (row or {}).get("slug") or ""}
    else:
        idea = (idea or "").strip()
        if len(idea) < 8:
            raise ChannelError("Describe the channel in a sentence or two first.")
        keep = []
        for r in (refs or []):
            r = str(r or "").strip()[:300] if isinstance(r, str) else ""
            if not r:
                continue
            row = lib_find(r)
            if not row and not (_uc_of(r) or re.search(r"youtube\.com/|youtu\.be/|^@[\w.\-]{2,}$", r)):
                raise ChannelError(f"“{r[:60]}” isn't a YouTube channel — paste its link or @handle.")
            r = row["slug"] if row else r
            if r not in keep:
                keep.append(r)
        src = {"refs_input": keep[:3]}
    cid = time.strftime("%y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
    code, market, tlds, cur = LANGS[language]
    ch = {"id": cid, "mode": mode, "language": language, "lang_code": code, "market": market, "currency": cur,
          "idea": idea[:2000] if mode == "new" else "", "created": time.time(), "source": src, "tasks": {},
          "costs": [], "persona": {}, "avatar": {}, "style": {}, "voice": {}, "craft": {}, "plan": {}, "offer": {},
          "thumbs": {}, "launch": {}}
    folder(cid).mkdir(parents=True, exist_ok=True)
    save(cid, ch)
    return ch


def delete(cid: str) -> None:
    """The project goes to ~/.frontier/channels/_deleted (kept, never destroyed); its style and presenter stay."""
    d = folder(cid)
    if not d.exists():
        return
    bin_ = ROOT / "_deleted"
    bin_.mkdir(parents=True, exist_ok=True)
    shutil.move(str(d), str(bin_ / f"{cid}-{int(time.time())}"))


def add_cost(ch: dict, what: str, usd: float, measured: bool = False) -> None:
    ch.setdefault("costs", []).append({"what": what[:80], "usd": round(float(usd or 0), 4), "measured": measured,
                                       "at": time.time()})


def spent(ch: dict) -> float:
    return round(sum(float(c.get("usd") or 0) for c in ch.get("costs") or []), 2)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# TASKS — every step runs in a thread of the app; its state lives in channel.json so the page can poll it
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def task_alive(cid: str, name: str, t: dict = None) -> bool:
    th = _TASKS.get((cid, name))
    if th is not None and th.is_alive():
        return True
    return False


def tasks_view(ch: dict) -> dict:
    """Tasks as the page shows them: a task that says "running" but whose thread is gone (the app was restarted
    mid-step) is reported as stopped, so its button works again."""
    out = {}
    for k, t in (ch.get("tasks") or {}).items():
        t = dict(t)
        if t.get("state") == "running" and not task_alive(ch["id"], k):
            t["state"] = "error"
            t["error"] = t.get("error") or "Stopped — Frontier was restarted while this ran. Run it again."
        out[k] = t
    return out


def start(cid: str, name: str, fn, *args, **kw) -> dict:
    """Run fn(cid, *args, say=…, **kw) in a thread; one task of a kind per channel at a time."""
    if not exists(cid):
        raise ChannelError("This channel is not on this computer any more.")
    with _LOCKS[cid]:
        if task_alive(cid, name):
            raise ChannelError("That is already running — give it a moment.")

        def mark(ch):
            ch.setdefault("tasks", {})[name] = {"state": "running", "started": time.time(), "line": "Starting…",
                                                "lines": [], "boot": _BOOT}
        update(cid, mark)
        th = threading.Thread(target=_run, args=(cid, name, fn, args, kw), daemon=True, name=f"channel-{name}")
        _TASKS[(cid, name)] = th
        th.start()
    return load(cid)


def _run(cid, name, fn, args, kw):
    last = [0.0]

    def say(line: str):
        line = str(line)[:300]
        log(f"[channel {cid} · {name}] {line}")

        def put(ch):
            t = ch.setdefault("tasks", {}).setdefault(name, {})
            t["line"] = line
            t["lines"] = (t.get("lines") or [])[-30:] + [line]
        try:
            update(cid, put)
        except Exception:                                    # noqa: BLE001 - a log line never fails a step
            pass

    try:
        fn(cid, *args, say=say, **kw)

        def ok(ch):
            t = ch.setdefault("tasks", {}).setdefault(name, {})
            t.update(state="done", ended=time.time(), error="")
        update(cid, ok)
    except BaseException as e:                               # noqa: BLE001 - shown on the page, never lost
        msg = str(e) or e.__class__.__name__
        if not isinstance(e, ChannelError):
            log(f"[channel {cid} · {name}] FAILED: {msg}")
        msg = re.sub(r"\s+", " ", msg)[:400]

        def bad(ch):
            t = ch.setdefault("tasks", {}).setdefault(name, {})
            t.update(state="error", ended=time.time(), error=msg)
        try:
            update(cid, bad)
        except Exception:                                    # noqa: BLE001
            pass


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE LIBRARY — avatarchannels.com's public export (identity, analysis, offers, funnels; no YouTube statistics)
# ══════════════════════════════════════════════════════════════════════════════════════════════════
_LIB = {"rows": None, "at": 0.0}
_LIB_LOCK = threading.Lock()


def library(force: bool = False) -> list:
    """Every channel of the library. Cached on disk for 12 h; an old copy is used when the site can't be reached."""
    with _LIB_LOCK:
        if not force and _LIB["rows"] is not None and time.time() - _LIB["at"] < 600:
            return _LIB["rows"]
        fresh = LIB_FILE.exists() and time.time() - LIB_FILE.stat().st_mtime < LIB_TTL_S
        if force or not fresh:
            try:
                import requests
                r = requests.get(f"{LIB_BASE}/api/v1/export.json", headers=UA, timeout=60)
                if r.ok and isinstance((r.json() or {}).get("data"), list):
                    LIB_FILE.parent.mkdir(parents=True, exist_ok=True)
                    tmp = LIB_FILE.with_name(LIB_FILE.name + ".tmp")
                    tmp.write_bytes(r.content)
                    os.replace(tmp, LIB_FILE)
            except Exception as e:                           # noqa: BLE001 - the old copy still answers
                log(f"avatarchannels.com: export not refreshed ({str(e)[:120]})")
        d = _read_json(LIB_FILE, {}) or {}
        rows = [r for r in (d.get("data") or []) if isinstance(r, dict) and r.get("slug")]
        _LIB.update(rows=rows, at=time.time(), as_of=(d.get("meta") or {}).get("as_of") or "")
        return rows


def _uc_of(url: str) -> str:
    m = re.search(r"(UC[\w-]{22})", url or "")
    return m.group(1) if m else ""


def lib_find(key: str):
    """A library channel by its slug, UC id or @handle."""
    key = str(key or "").strip()
    if not key:
        return None
    k = key.lower().lstrip("@")
    uc = _uc_of(key)
    for r in library():
        if r.get("slug") == key or (uc and _uc_of(r.get("youtube_url") or "") == uc) \
                or str(r.get("handle") or "").lower().lstrip("@") == k:
            return r
    return None


def _first_offer(r: dict) -> dict:
    offers = [o for o in r.get("offers") or [] if isinstance(o, dict)]
    if not offers:
        return {}
    o = offers[0]
    pr = o.get("price") or {}
    cents = pr.get("amount_cents")
    return {"name": o.get("product_name") or "", "type": o.get("offer_type") or "", "pages": o.get("page_count"),
            "price": round(cents / 100, 2) if isinstance(cents, (int, float)) else None,
            "currency": pr.get("currency") or "USD", "platform": o.get("platform") or "", "domain": o.get("domain") or ""}


def lib_card(r: dict) -> dict:
    an = r.get("analysis") or {}
    pe = an.get("persona") or {}
    sch = r.get("schedule") or {}
    return {"slug": r["slug"], "title": r.get("title") or "", "handle": r.get("handle") or "",
            "avatar": r.get("avatar_url") or "", "youtube": r.get("youtube_url") or "", "library": r.get("library_url") or "",
            "language": r.get("language") or "", "country": r.get("country") or "",
            "niche": an.get("niche") or "", "tags": (an.get("niche_tags") or [])[:6],
            "gender": pe.get("gender") or "", "age": pe.get("age_band") or "", "archetype": pe.get("archetype") or "",
            "host": pe.get("name") or "", "avatar_style": (an.get("avatar") or {}).get("style") or "",
            "rate": sch.get("rate_label") or "", "length": sch.get("length_label") or "",
            "uploads_week": sch.get("uploads_per_week") or 0, "first_upload": r.get("first_upload_at") or "",
            "sells": (r.get("offer_summary") or {}).get("sells") or "unknown", "offer": _first_offer(r)}


def _fold(s: str) -> str:
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()


def lib_search(q: str = "", lang: str = "", gender: str = "", sells: str = "", age: str = "", sort: str = "new",
               offset: int = 0, limit: int = 48) -> dict:
    rows = library()
    words = [w for w in re.findall(r"[\w$]+", _fold(q)) if w]
    out = []
    for r in rows:
        c = lib_card(r)
        if lang and (c["language"] or "?") != lang:
            continue
        if gender and c["gender"] != gender:
            continue
        if sells == "yes" and c["sells"] != "yes":
            continue
        if age and c["age"] != age:
            continue
        if words:
            an = r.get("analysis") or {}
            hay = _fold(" ".join([c["title"], c["handle"], c["niche"], " ".join(an.get("niche_tags") or []),
                                  " ".join(an.get("content_pillars") or []), c["archetype"], c["host"],
                                  c["offer"].get("name") or "", c["offer"].get("type") or ""]))
            if not all(w in hay for w in words):
                continue
        out.append(c)
    key = {"new": lambda c: c["first_upload"] or "", "uploads": lambda c: c["uploads_week"] or 0,
           "name": lambda c: _fold(c["title"]), "price": lambda c: c["offer"].get("price") or 0}.get(sort)
    if key:
        out.sort(key=key, reverse=sort != "name")
    facets = {"lang": {}, "gender": {}, "age": {}}
    for c in out:
        facets["lang"][c["language"] or "?"] = facets["lang"].get(c["language"] or "?", 0) + 1
        if c["gender"]:
            facets["gender"][c["gender"]] = facets["gender"].get(c["gender"], 0) + 1
        if c["age"]:
            facets["age"][c["age"]] = facets["age"].get(c["age"], 0) + 1
    offset = max(0, int(offset or 0))
    limit = max(1, min(120, int(limit or 48)))
    return {"rows": out[offset:offset + limit], "total": len(out), "offset": offset, "limit": limit,
            "facets": facets, "as_of": _LIB.get("as_of") or "", "source": "avatarchannels.com"}


def lib_detail(slug: str) -> dict:
    r = lib_find(slug)
    if not r:
        raise ChannelError("That channel is not in the library.")
    return {"card": lib_card(r), "analysis": r.get("analysis") or {}, "offers": r.get("offers") or [],
            "funnel": r.get("funnel") or {}, "schedule": r.get("schedule") or {}, "links": (r.get("links") or [])[:8]}


_STOP = set("a an and the of for to in on with from by at as is are be or your you my our it its this that their they "
            "who what how why old new real everyday channel channels videos video tips tricks make makes made".split())


_SIM: dict = {"rows": None}


def _sim_words(text: str) -> set:
    words = {w for w in re.findall(r"[a-z]{3,}", _fold(text)) if w not in _STOP}
    return words | {w[:-1] for w in words if w.endswith("s") and len(w) > 4}


def _sim_index():
    """Every library channel's words, and in how many channels each word appears (for the weights)."""
    rows = library()
    if _SIM["rows"] is not rows:
        docs, df = [], defaultdict(int)
        for r in rows:
            an = r.get("analysis") or {}
            pe = an.get("persona") or {}
            hay = _sim_words(" ".join([an.get("niche") or "", " ".join(an.get("niche_tags") or []),
                                       " ".join(an.get("content_pillars") or []), pe.get("archetype") or "",
                                       pe.get("age_band") or "", pe.get("gender") or "", an.get("target_audience") or "",
                                       _first_offer(r).get("type") or "", r.get("title") or ""]))
            docs.append((r, hay))
            for w in hay:
                df[w] += 1
        _SIM.update(rows=rows, docs=docs, df=df)
    return _SIM["docs"], _SIM["df"], len(rows)


def similar(idea: str, k: int = 12) -> list:
    """The library channels nearest to an idea: the words they share, each weighted by how rare it is in the library —
    "dog" says more about a channel than "senior" or "advice" (2026-10-14: an old-dogs idea ranked healthy-ageing
    channels above the dog channels)."""
    want = _sim_words(idea)
    docs, df, n = _sim_index()
    scored = []
    for r, hay in docs:
        hit = want & hay
        if not hit:
            continue
        s = sum(math.log((n + 1) / (1 + df[w])) for w in hit)
        sells = (r.get("offer_summary") or {}).get("sells") == "yes"
        scored.append((s + (0.3 if sells else 0) + min(0.5, float((r.get("schedule") or {}).get("uploads_per_week") or 0) / 20), r))
    scored.sort(key=lambda x: -x[0])
    return [lib_card(r) for _, r in scored[:k]]


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# YOUTUBE — yt-dlp on this computer (Algrow's numbers instead when its key is there)
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _ytdlp() -> list:
    try:
        import youtube
        cmd = youtube.ytdlp()
    except Exception:                                        # noqa: BLE001
        cmd = [shutil.which("yt-dlp")] if shutil.which("yt-dlp") else []
    if not cmd:
        raise ChannelError("yt-dlp is not installed — Frontier reads YouTube with it (pip install yt-dlp).")
    return cmd


def _yt_run(args: list, timeout: int = 180, _again: bool = False) -> str:
    try:
        r = subprocess.run(_ytdlp() + ["--no-warnings", "--socket-timeout", "30"] + args, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ChannelError("YouTube did not answer in time — try again in a minute.")
    if r.returncode != 0 and not r.stdout.strip():
        err = (r.stderr or "").strip().splitlines()
        why = next((ln for ln in reversed(err) if "ERROR" in ln), err[-1] if err else "no answer")
        if "confirm you" in why.lower() and "bot" in why.lower():
            try:                                             # the user's proxy (Models & Keys → YouTube proxy) from now on
                import youtube
                was = youtube._proxy_on()
                youtube._proxy_switch(why)
                if not was and youtube._proxy_on() and not _again:
                    return _yt_run(args, timeout, _again=True)
            except Exception:                                # noqa: BLE001 - no proxy: the plain message
                pass
            raise ChannelError("YouTube asks this computer to prove it is not a bot — add your own proxy in Models & Keys → "
                               "YouTube proxy, then run it again.")
        raise ChannelError(f"YouTube: {why.replace('ERROR:', '').strip()[:200]}")
    return r.stdout


def channel_url(link: str) -> str:
    """Whatever was pasted (a channel link, @handle, UC id or one of its videos) → the channel's /videos page."""
    s = (link or "").strip()
    uc = _uc_of(s)
    if uc and ("/channel/" in s or s.startswith("UC")):
        return f"https://www.youtube.com/channel/{uc}/videos"
    m = re.search(r"(?:youtube\.com/)?(@[\w.\-]{2,})", s)
    if m:
        return f"https://www.youtube.com/{m.group(1)}/videos"
    m = re.search(r"youtube\.com/(c|user)/([\w.\-]+)", s)
    if m:
        return f"https://www.youtube.com/{m.group(1)}/{m.group(2)}/videos"
    vid = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})", s)
    if vid:
        import requests
        try:
            r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid.group(1)}",
                                                                       "format": "json"}, headers=UA, timeout=15)
            author = (r.json() or {}).get("author_url") or ""
            if author:
                return author.rstrip("/") + "/videos"
        except Exception:                                    # noqa: BLE001
            pass
    if re.fullmatch(r"[\w.\-]{3,}", s):
        return f"https://www.youtube.com/@{s}/videos"
    raise ChannelError("That isn't a YouTube channel link — paste youtube.com/@name or one of its videos.")


def _thumb_url(d: dict, kind: str) -> str:
    for t in d.get("thumbnails") or []:
        if str(t.get("id") or "") == kind and t.get("url"):
            return t["url"]
    return ""


def read_channel(link: str, limit: int = 300) -> dict:
    """The channel and its uploads (newest first) from one flat yt-dlp read: titles, lengths, some view counts."""
    url = channel_url(link)
    raw = _yt_run(["--flat-playlist", "--dump-single-json", "--playlist-end", str(limit), url], timeout=240)
    try:
        d = json.loads(raw)
    except ValueError:
        raise ChannelError("YouTube sent something that isn't a channel page — check the link.")
    uc = str(d.get("channel_id") or d.get("id") or "")
    if not uc.startswith("UC"):
        raise ChannelError("That link doesn't lead to a channel — paste youtube.com/@name.")
    vids = []
    for e in d.get("entries") or []:
        if not isinstance(e, dict) or not e.get("id") or len(str(e["id"])) != 11:
            continue
        vids.append({"id": e["id"], "title": str(e.get("title") or "")[:200],
                     "views": int(e["view_count"]) if isinstance(e.get("view_count"), (int, float)) else None,
                     "duration": int(e["duration"]) if isinstance(e.get("duration"), (int, float)) else None,
                     "date": "", "likes": None, "comments": None})
    avatar = _thumb_url(d, "avatar_uncropped")
    banner = _thumb_url(d, "banner_uncropped")
    return {"uc": uc, "url": f"https://www.youtube.com/channel/{uc}", "title": str(d.get("channel") or d.get("title") or "")[:120],
            "handle": str(d.get("uploader_id") or "")[:80], "description": str(d.get("description") or "")[:5000],
            "subs": d.get("channel_follower_count"), "avatar": avatar, "banner": banner, "videos": vids}


STATS_DIR = CACHE / "channel_stats"
STATS_TTL_S = 12 * 3600
_STATS_SLOTS = threading.BoundedSemaphore(3)       # yt-dlp reads at once for the new-channel window's cards


def _small_avatar(url: str, px: int = 88) -> str:
    """A channel picture at card size (YouTube's =s<px> suffix)."""
    return re.sub(r"=s\d+(-[\w-]+)?$", f"=s{px}-c-k-c0x00ffffff-no-rj", url) if url else ""


def _stats_from(raw: str) -> dict:
    """One flat yt-dlp read of a channel's /videos page → its subscribers and newest long videos."""
    try:
        d = json.loads(raw)
    except ValueError:
        raise ChannelError("YouTube sent something that isn't a channel page — check the link.")
    uc = str(d.get("channel_id") or d.get("id") or "")
    if not uc.startswith("UC"):
        raise ChannelError("That link doesn't lead to a channel — paste youtube.com/@name.")
    latest = []
    for e in d.get("entries") or []:
        if not isinstance(e, dict) or len(str(e.get("id") or "")) != 11:
            continue
        ts = e.get("timestamp") or e.get("release_timestamp")       # approximate: YouTube's "2 weeks ago"
        latest.append({"id": e["id"], "title": str(e.get("title") or "")[:200],
                       "views": int(e["view_count"]) if isinstance(e.get("view_count"), (int, float)) else None,
                       "duration": int(e["duration"]) if isinstance(e.get("duration"), (int, float)) else None,
                       "ts": int(ts) if isinstance(ts, (int, float)) else None})
    subs = d.get("channel_follower_count")
    return {"uc": uc, "url": f"https://www.youtube.com/channel/{uc}",
            "title": str(d.get("channel") or d.get("title") or "")[:120], "handle": str(d.get("uploader_id") or "")[:80],
            "avatar": _small_avatar(_thumb_url(d, "avatar_uncropped") or _thumb_url(d, "0")),
            "subs": int(subs) if isinstance(subs, (int, float)) else None, "latest": latest, "at": time.time()}


def channel_stats(key: str, n: int = 4) -> dict:
    """A channel's subscribers and its newest long videos with their views — the numbers on the reference cards of the
    new-channel window (Robin 2026-10-14). key: a library slug, or anything channel_url() takes (a link, an @handle,
    a UC id, one of its videos). One flat yt-dlp read (about a second), kept 12 h on disk. "ref" is what create()
    takes for it: the library slug when avatarchannels.com lists the channel, else its /channel/UC… link."""
    key = str(key or "").strip()
    if not key:
        raise ChannelError("Paste a channel's link or @handle.")
    row = lib_find(key)
    url = channel_url((row or {}).get("youtube_url") or key)
    f = STATS_DIR / (hashlib.sha1(url.lower().encode()).hexdigest()[:20] + ".json")
    got = _read_json(f) if f.exists() and time.time() - f.stat().st_mtime < STATS_TTL_S else None
    if not isinstance(got, dict) or not got.get("uc"):
        with _STATS_SLOTS:
            raw = _yt_run(["--flat-playlist", "--dump-single-json", "--playlist-end", str(n),
                           "--extractor-args", "youtubetab:approximate_date", url], timeout=90)
        got = _stats_from(raw)
        _write_json(f, got)
    row = row or lib_find(got["uc"]) or (lib_find(got["handle"]) if got.get("handle") else None)
    out = dict(got, slug="", niche="")
    if row:
        c = lib_card(row)
        out.update(slug=c["slug"], niche=c["niche"], title=c["title"] or got["title"],
                   avatar=c["avatar"] or got["avatar"], handle=c["handle"] or got["handle"])
    out["ref"] = out["slug"] or got["url"]
    return out


def _algrow_numbers(uc: str, say) -> dict:
    """{video id: {views, date}} from Algrow when its key is in .env (one call, every upload), else from NexLev's MCP
    (its key or sign-in: the newest ~90 uploads) — else {} (yt-dlp reads them instead)."""
    try:
        import ideation as idea
        research = idea.Research(idea.env(), say=say)
        if not research.names:
            return {}
        rows = research.run("channel_videos", uc, 2000 if research.live[0] == "algrow" else 90)
        say(f"{idea.LABELS.get((research.used or [''])[0], 'The research service')}: {len(rows)} uploads with their views")
        return {r["id"]: {"views": r.get("v"), "date": r.get("d")} for r in rows if r.get("id")}
    except Exception as e:                                   # noqa: BLE001 - yt-dlp reads them instead
        say(f"the research service not used ({str(e)[:80]}) — reading the views from YouTube")
        return {}


def _read_elsewhere(link: str, work: Path, say, why) -> dict:
    """The channel in read_channel()'s shape from ytdata's sources — Algrow, NexLev's MCP, Wagami … — when YouTube
    refuses this computer (Robin 10-22: NexLev as the alternative to Algrow). Newest first, as yt-dlp lists them."""
    try:
        import ytdata
        y = ytdata.read_channel(link, work, say=say)
    except Exception as e:                                   # noqa: BLE001 - ytdata.DataError and the rest
        raise ChannelError(f"{why} — and no other source could read it ({str(e)[:200]})") from None
    say(f"read through {y.get('provider_label') or y.get('provider')} — YouTube refused this computer")
    rank = {vid: i for i, vid in enumerate(y.get("newest") or [])}
    vids = sorted(y["videos"], key=lambda v: v.get("date") or "", reverse=True)
    vids.sort(key=lambda v: rank.get(v["id"], len(rank)))
    return {"uc": y["uc"], "url": y["url"], "title": y["title"], "handle": y["handle"], "description": y["description"],
            "subs": y["subs"], "avatar": y["avatar"], "banner": y["banner"], "provider": y.get("provider") or "",
            "videos": [{"id": v["id"], "title": v["title"], "views": v["views"], "duration": v["duration"],
                        "date": v.get("date") or "", "likes": None, "comments": None} for v in vids]}


def video_meta(ids: list, work: Path, say, workers: int = 3) -> dict:
    """{id: {views, date, likes, comments, duration, description}} — yt-dlp's full info for each video (a few seconds
    each, three at once). Every info file is kept in work/info/, where youtube.transcript() reads its captions."""
    info_dir = work / "info"
    info_dir.mkdir(parents=True, exist_ok=True)
    out = {}

    def one(vid):
        f = info_dir / f"{vid}.info.json"
        if not f.exists() or time.time() - f.stat().st_mtime > 3 * 3600:
            try:
                _yt_run(["-q", "--skip-download", "--write-info-json", "-o", str(info_dir / vid),
                         f"https://www.youtube.com/watch?v={vid}"], timeout=120)
            except ChannelError as e:
                return vid, {"error": str(e)}
        d = _read_json(f, {}) or {}
        ud = str(d.get("upload_date") or "")
        return vid, {"views": d.get("view_count"), "likes": d.get("like_count"), "comments": d.get("comment_count"),
                     "duration": d.get("duration"), "date": f"{ud[:4]}-{ud[4:6]}-{ud[6:8]}" if len(ud) == 8 else "",
                     "description": str(d.get("description") or "")[:1500], "language": d.get("language") or ""}

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for vid, m in ex.map(one, ids):
            out[vid] = m
            done += 1
            if done % 6 == 0 or done == len(ids):
                say(f"read {done} of {len(ids)} videos")
    bad = [v for v, m in out.items() if m.get("error")]
    if ids and len(bad) == len(ids):
        raise ChannelError(out[bad[0]]["error"])
    return out


def _thumb(vid: str, dest: Path) -> bool:
    """YouTube's own thumbnail (the 1280 one when there is one)."""
    import requests
    if dest.exists() and dest.stat().st_size > 5000:
        return True
    for name in ("maxresdefault.jpg", "sddefault.jpg", "hqdefault.jpg"):
        try:
            r = requests.get(f"https://i.ytimg.com/vi/{vid}/{name}", headers=UA, timeout=20)
            if r.ok and len(r.content) > 5000:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(r.content)
                return True
        except Exception:                                    # noqa: BLE001
            continue
    return False


def _transcript(vid: str, work: Path) -> str:
    """What is said in one video: YouTube's captions, else ytdata's sources (NexLev / Algrow read it while YouTube
    refuses this machine — 10-16: Writing found no transcripts where Translate, through Algrow, did)."""
    try:
        import youtube
        rows = youtube.transcript(vid, work, original=True)
    except Exception:                                        # noqa: BLE001
        rows = []
    text = re.sub(r"\s+", " ", " ".join(str(t) for _, t in rows)).strip()
    if len(text.split()) > 40:
        return text
    try:
        import ytdata
        return re.sub(r"\s+", " ", ytdata.transcript(vid, work, say=lambda *_a: None) or "").strip() or text
    except Exception:                                        # noqa: BLE001
        return text


def _lib_summary(row: dict) -> dict:
    """The parts of avatarchannels.com's record a prompt needs."""
    if not row:
        return {}
    an = row.get("analysis") or {}
    return {"slug": row.get("slug"), "niche": an.get("niche"), "audience": an.get("target_audience"),
            "format": an.get("video_format"), "length": an.get("typical_length"), "persona": an.get("persona") or {},
            "avatar_look": (an.get("avatar") or {}).get("style_note"), "avatar_style": (an.get("avatar") or {}).get("style"),
            "pillars": an.get("content_pillars") or [], "title_patterns": an.get("title_patterns") or [],
            "thumbnail_style": an.get("thumbnail_style"), "why_it_works": an.get("why_it_works") or [],
            "tags": an.get("niche_tags") or [], "offers": [_first_offer({"offers": [o]}) for o in (row.get("offers") or [])[:3]],
            "offers_raw": (row.get("offers") or [])[:3], "funnel": (row.get("funnel") or {}).get("narrative") or "",
            "schedule": (row.get("schedule") or {}).get("rate_label") or "",
            "length_label": (row.get("schedule") or {}).get("length_label") or ""}


def _research_one(link: str, work: Path, say, n_meta: int = 40, n_transcripts: int = 3, n_thumbs: int = 12) -> dict:
    say("reading the channel on YouTube…")
    try:
        c = read_channel(link)
    except ChannelError as e:                                # refused ("not a bot") or down: the research services
        c = _read_elsewhere(link, work, say, e)
    say(f"{c['title']}: {len(c['videos'])} long videos")
    if not c["videos"]:
        raise ChannelError("That channel has no long videos to learn from.")
    nums = {} if c.get("provider") else _algrow_numbers(c["uc"], say)
    for v in c["videos"]:
        n = nums.get(v["id"])
        if n:
            v["views"] = n.get("views") if n.get("views") is not None else v["views"]
            v["date"] = n.get("date") or v["date"]
    need = [v["id"] for v in c["videos"][:n_meta] if v["views"] is None or not v["date"]]
    if need:
        say(f"reading views and dates of {len(need)} videos…")
        meta = video_meta(need, work, say)
        for v in c["videos"]:
            m = meta.get(v["id"]) or {}
            if m and not m.get("error"):
                for k in ("views", "likes", "comments", "duration", "date"):
                    if m.get(k) not in (None, ""):
                        v[k] = m[k]
    known = [v for v in c["videos"] if isinstance(v.get("views"), int)]
    popular = sorted(known, key=lambda v: -v["views"])[:12]
    latest = c["videos"][:8]
    c["popular"] = [v["id"] for v in popular]
    c["latest"] = [v["id"] for v in latest]
    say("saving thumbnails…")
    want = list(dict.fromkeys(c["popular"][:n_thumbs] + c["latest"][:6]))
    with ThreadPoolExecutor(max_workers=6) as ex:
        got = list(ex.map(lambda vid: (vid, _thumb(vid, work / "thumbs" / f"{vid}.jpg")), want))
    c["thumbs"] = [vid for vid, ok in got if ok]
    tx = {}
    for vid in c["popular"][:n_transcripts]:
        say(f"reading what is said in “{next((v['title'] for v in c['videos'] if v['id'] == vid), vid)[:60]}”…")
        text = _transcript(vid, work)
        if text:
            (work / "transcripts").mkdir(parents=True, exist_ok=True)
            (work / "transcripts" / f"{vid}.txt").write_text(text, encoding="utf-8")
            tx[vid] = len(text.split())
    c["transcripts"] = tx
    row = lib_find(c["uc"]) or (lib_find(c["handle"]) if c["handle"] else None)
    c["library"] = _lib_summary(row) if row else {}
    if row:
        say("avatarchannels.com knows this channel: its analysis, offer and funnel are in")
    c["read_at"] = time.time()
    return c


def research(cid: str, say=print) -> None:
    ch = load(cid)
    base = folder(cid) / "source"
    if ch["mode"] == "translate":
        link = (ch.get("source") or {}).get("input") or ""
        c = _research_one(link, base, say)
        keep = {k: (ch.get("source") or {}).get(k) for k in ("input", "library_slug")}

        def put(x):
            x["source"] = {**keep, **c}
        update(cid, put)
        say(f"done — {len(c['popular'])} popular videos, {len(c['transcripts'])} transcripts")
        return
    refs_in = (ch.get("source") or {}).get("refs_input") or []
    if not refs_in:
        say("no reference channels picked — finding the closest ones in the library…")
        refs_in = [r["slug"] for r in similar(ch.get("idea") or "", 3)]
    refs = []
    for i, key in enumerate(refs_in[:3]):
        row = lib_find(key)
        link = (row or {}).get("youtube_url") or key
        try:
            c = _research_one(link, base / f"ref{i + 1}", say, n_meta=24, n_transcripts=2, n_thumbs=8)
            c["dir"] = f"ref{i + 1}"
            refs.append(c)
        except ChannelError as e:
            say(f"skipped {key}: {e}")
    if not refs:
        raise ChannelError("None of the reference channels could be read — pick others and run it again.")

    def put(x):
        x["source"] = {"refs_input": refs_in, "refs": refs, "title": "", "avatar": refs[0].get("avatar") or ""}
    update(cid, put)
    say(f"done — {len(refs)} reference channels read")


# ── the source as prompts see it ───────────────────────────────────────────────────────────────────
def _sources(ch: dict) -> list:
    """The channels this one learns from, each with its folder: [(source dict, folder)]."""
    s = ch.get("source") or {}
    base = folder(ch["id"]) / "source"
    if ch["mode"] == "translate":
        return [(s, base)] if s.get("videos") else []
    return [(r, base / r.get("dir", "ref1")) for r in s.get("refs") or []]


def _fill_transcripts(cid: str, say=print) -> int:
    """Step 1 saved no transcripts (YouTube refused this machine): read them now through _transcript's other sources
    instead of sending the creator back to step 1. → how many were found."""
    ch = load(cid)
    found = {}
    for k, (src, base) in enumerate(_sources(ch)):
        tx = {}
        for vid in (src.get("popular") or [])[:3 if ch["mode"] == "translate" else 2]:
            title = next((v["title"] for v in src.get("videos") or [] if v["id"] == vid), vid)
            say(f"reading what is said in “{title[:60]}”…")
            text = _transcript(vid, base)
            if text:
                (base / "transcripts").mkdir(parents=True, exist_ok=True)
                (base / "transcripts" / f"{vid}.txt").write_text(text, encoding="utf-8")
                tx[vid] = len(text.split())
        if tx:
            found[k] = tx
    if not found:
        return 0

    def put(x):
        s = x.get("source") or {}
        if x["mode"] == "translate":
            s["transcripts"] = found.get(0) or s.get("transcripts") or {}
        for k, r in enumerate(s.get("refs") or [] if x["mode"] != "translate" else []):
            if found.get(k):
                r["transcripts"] = found[k]
    update(cid, put)
    return sum(len(v) for v in found.values())


def _vid_index(src: dict) -> dict:
    return {v["id"]: v for v in src.get("videos") or []}


def _fmt_views(n) -> str:
    if not isinstance(n, (int, float)):
        return "?"
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}K" if n >= 1e3 else str(int(n))


def _source_block(ch: dict, transcripts_words: int = 0) -> str:
    """Everything known about the source channel(s), for a prompt."""
    parts = []
    for k, (src, base) in enumerate(_sources(ch), 1):
        idx = _vid_index(src)
        lib = src.get("library") or {}
        about = re.sub(r"\s+", " ", src.get("description") or "")[:1500]
        head = f"REFERENCE CHANNEL {k}" if ch.get("mode") == "new" else "CHANNEL"
        lines = [f"{head}: {src.get('title')} ({src.get('handle') or src.get('url')}) — {_fmt_views(src.get('subs'))} subscribers",
                 f"ABOUT TEXT: {about}"]
        if lib:
            lines += [f"NICHE: {lib.get('niche')}", f"AUDIENCE: {lib.get('audience')}", f"FORMAT: {lib.get('format')}",
                      f"HOST: {json.dumps(lib.get('persona') or {}, ensure_ascii=False)} — looks: {lib.get('avatar_look')}",
                      "PILLARS: " + "; ".join(lib.get("pillars") or []),
                      "TITLE PATTERNS: " + "; ".join(lib.get("title_patterns") or []),
                      f"THUMBNAILS: {lib.get('thumbnail_style')}",
                      "WHY IT WORKS: " + " | ".join(lib.get("why_it_works") or []),
                      f"UPLOADS: {lib.get('schedule')}, {lib.get('length_label')}"]
        lines.append("MOST POPULAR VIDEOS:")
        for vid in src.get("popular") or []:
            v = idx.get(vid) or {}
            lines.append(f"- [{vid}] {v.get('title')} — {_fmt_views(v.get('views'))} views, "
                         f"{round((v.get('duration') or 0) / 60)} min")
        lines.append("NEWEST VIDEOS:")
        for vid in (src.get("latest") or [])[:6]:
            v = idx.get(vid) or {}
            lines.append(f"- [{vid}] {v.get('title')} — {_fmt_views(v.get('views'))} views")
        if transcripts_words:
            for vid in list((src.get("transcripts") or {}).keys())[:3]:
                f = base / "transcripts" / f"{vid}.txt"
                if f.exists():
                    words = f.read_text(encoding="utf-8").split()
                    lines.append(f"TRANSCRIPT of [{vid}] “{(idx.get(vid) or {}).get('title')}” "
                                 f"(first {min(len(words), transcripts_words)} of {len(words)} words):\n"
                                 + " ".join(words[:transcripts_words]))
        parts.append("\n".join(lines))
    return "\n\n".join(parts) or "(no source channel read yet)"


def _target_block(ch: dict) -> str:
    code, market, tlds, cur = LANGS[ch["language"]]
    return (f"THE NEW CHANNEL SPEAKS: {ch['language']} (code {code}). Its viewers live in {market}; they pay in {cur}.\n"
            f"Every line a viewer or buyer reads or hears is in {ch['language']} — never in any other language, whatever "
            "language you think the person asking speaks.")


def _named(prompt: str, ch: dict) -> str:
    """Every "the new language" of a prompt becomes the language's name. Claude Code tells the model the creator's
    e-mail address, and "…czech@…" was enough for an English channel's catchphrases and keywords to come back in
    Czech (Robin 2026-10-14) — a prompt that names the language leaves nothing to guess."""
    lang = ch["language"]
    return re.sub(r"(?i)\bthe new language\b", lambda m: lang.upper() if m.group(0).isupper() else lang, prompt)


def _idea_block(ch: dict) -> str:
    """A new channel: its topic, and what the reference channels are for. A reference may come from another niche
    (Robin 2026-10-14: learn from any channel, write the scripts for this type of channel) — its format carries over
    to our topic, its subject stays behind. "" for a translated channel."""
    if ch.get("mode") != "new":
        return ""
    return ("OUR CHANNEL'S TOPIC (the creator's idea): " + re.sub(r"\s+", " ", ch.get("idea") or "").strip()[:2000] + "\n"
            "WHAT THE REFERENCE CHANNELS ARE FOR: they prove what works with an AI host — the kind of host, the format, "
            "the hooks, the title patterns, the thumbnails, the pace, the product model. A reference may cover another "
            "topic or niche than ours: then carry its format over to our topic and leave its subject behind. "
            "Everything we make — titles, scripts, pictures, the product — is about OUR topic.")


def _persona_block(ch: dict) -> str:
    p = (ch.get("persona") or {}).get("data") or {}
    if not p:
        return "(no host chosen yet)"
    keys = ("channel_name", "handle", "host_name", "gender", "age", "origin", "backstory", "tone", "catchphrases",
            "look", "setting", "voice")
    return "THE HOST (a fictional AI character):\n" + "\n".join(f"- {k}: {p.get(k)}" for k in keys if p.get(k))


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# CLAUDE
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _mv():
    import make_video
    return make_video


_CZECH_ONLY = re.compile(r"[ěčřůťďňĚČŘŮŤĎŇ]")       # letters no other language of LANGS writes


def _stray_czech(got: dict, lang: str) -> bool:
    """True when an answer for a channel in another language has Czech in it (see _named)."""
    return bool(lang) and lang != "Czech" and bool(_CZECH_ONLY.search(json.dumps(got, ensure_ascii=False)))


def ask_json(prompt: str, max_tokens: int = 8000, images=None, tries: int = 3, lang: str = "") -> dict:
    """One Claude call (the engine's script model and provider), parsed as a JSON object; retried when it doesn't parse,
    and once when lines came back in Czech for a channel in `lang`."""
    mv = _mv()
    tail = ("\n\nIMPORTANT: reply with ONLY the JSON object — begin with '{' and end with '}'. No preamble, no markdown "
            "fences, no comments inside the JSON.")
    last = ""
    fixed = False
    for attempt in range(1, tries + 1):
        if images:
            raw = mv.claude_vision(prompt + tail, [str(p) for p in images][:10], max_tokens=max_tokens)
        else:
            raw = mv.claude(prompt + tail, mv.SCRIPT_MODEL, max_tokens=max_tokens, provider=mv.SCRIPT_PROVIDER)
        got = mv._json_obj(raw)
        if got and not fixed and attempt < tries and _stray_czech(got, lang):
            log(f"channels: lines came back in Czech for a channel in {lang} — asked again")
            prompt += (f"\n\nYOUR LAST ANSWER WROTE SOME LINES IN CZECH. Write every line for viewers and buyers in "
                       f"{lang}, the English notes in English — no Czech anywhere.")
            fixed = True
            continue
        if got:
            return got
        last = (raw or "")[-200:]
        time.sleep(2 * attempt)
    raise ChannelError(f"Claude did not answer in the expected shape — run it again. ({last[:120]})")


LANG_RULE = ("THE NEW LANGUAGE: write it as a native editor would publish it — flawless grammar, articles, gender, case "
             "and spelling (German: die Zutat, das Rezept), the language's own capitalisation (German capitalises nouns, "
             "never English Title Case) except words the source deliberately writes in CAPITALS, natural idioms, no "
             "machine-translation tone. Check every line twice.")

HONEST = ("HONESTY RULES (never bent): the host is an AI-generated character — never write that a real person exists "
          "behind it, never give the host real-world credentials or a profession that claims expertise in health, law or money "
          "(doctor, nurse, vet nurse, vet, pharmacist, lawyer, financial adviser, licensed or certified anything) — "
          "experience from living it is fine, a title is not; no "
          "invented awards, statistics, reviews or customer numbers, no fake scarcity. Never use a real or famous "
          "person's name. Never copy the source channel's name, host name, backstory or product title — learn what "
          "works and make it ours.")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# PERSONAS
# ══════════════════════════════════════════════════════════════════════════════════════════════════
PERSONA_PROMPT = """You create the host of a new YouTube channel presented by an AI-generated character.

[MODE]

[SOURCE]

[TARGET]

[NOTE]

Make THREE different hosts for the new channel. Each must be a believable person native to the new market — someone
viewers there would trust on this topic — and keep what makes the source work: the same kind of person (gender, age
band, role, where they are filmed), the same promise, the same warmth. Adapt everything to the culture: the name, the
place they come from, the dishes / tools / money / holidays they mention, the way they speak. Three distinct takes:
one closest to the source, one more regional and specific, one with a stronger hook.

The channel name follows the source's naming idea in the new language (a host's name + the topic, like "Otis's
Kitchen" → "Opa Ottos Küche"), short and easy to say. The handle is ASCII, lower case, no spaces, ≤ 24 letters.

[HONEST]
[LANG]

Return ONE JSON object — every user-facing text in the NEW language, the image/voice briefs in English:
{"proposals": [
 {"channel_name": "…", "handle": "@…", "host_name": "first and last name", "gender": "woman | man", "age": 70,
  "origin": "town and region, in English", "one_line": "max 15 words in English: who they are",
  "tagline": "max 8 words in the new language, for the channel banner",
  "backstory": "3-4 sentences in the new language: who they are and why they know this",
  "about": "the YouTube About text in the new language, 500-900 characters, the host speaking, like the source's",
  "tone": "max 20 words in English", "catchphrases": ["2-3 short lines in the new language"],
  "keywords": ["8-12 YouTube channel keywords in the new language"],
  "look": "English, for the image model: age, build, face, skin, hair, beard, glasses, clothes, one or two signature items — an ordinary non-model face. Describe the person; never write the word photorealistic (it pushes the picture towards a render)",
  "setting": "English: the specific lived-in room they are filmed in, with regional details; daylight",
  "voice": "English: their voice — age, warmth, pace, accent",
  "why": "max 20 words in English: why this host fits the market"}
]}"""


def personas(cid: str, note: str = "", say=print) -> None:
    ch = load(cid)
    if not _sources(ch):
        raise ChannelError("Read the source channel first (step 1).")
    say("Claude is creating three hosts…")
    mode = ("The NEW channel is a translation of the source channel below into another language and market."
            if ch["mode"] == "translate" else
            "The NEW channel is a brand-new channel.\n" + _idea_block(ch) +
            "\nLearn from the reference channels below, don't clone one. Our host must be someone viewers would trust on "
            "OUR topic — a reference host's kind of person carries over only where it fits the topic.")
    pe = (((_sources(ch) or [({}, None)])[0][0].get("library") or {}).get("persona") or {})
    if ch["mode"] == "translate" and pe.get("gender") in ("male", "female") and not note.strip():
        # the kind of person IS part of what works: all three keep it, unless the creator asks for another
        mode += (f"\nALL THREE hosts are {'women' if pe['gender'] == 'female' else 'men'}"
                 + (f", {str(pe.get('age_band') or '').replace('_', ' ')}" if pe.get("age_band") else "")
                 + " — like the source's host. Vary the name, the region and the angle, never the kind of person.")
    prompt = _named(PERSONA_PROMPT.replace("[MODE]", mode).replace("[SOURCE]", _source_block(ch))
                    .replace("[TARGET]", _target_block(ch)).replace("[HONEST]", HONEST).replace("[LANG]", LANG_RULE)
                    .replace("[NOTE]", f"THE CREATOR ASKS: {note.strip()[:600]}" if note.strip() else ""), ch)
    got = ask_json(prompt, max_tokens=9000, lang=ch["language"])
    props = [p for p in got.get("proposals") or [] if isinstance(p, dict) and p.get("channel_name")][:3]
    if not props:
        raise ChannelError("No hosts came back — run it again.")
    for p in props:
        p["gender"] = "woman" if str(p.get("gender") or "").lower() in ("woman", "female", "f") else "man"
        h = re.sub(r"[^a-z0-9._]", "", _fold(p.get("handle") or p.get("channel_name")).lstrip("@"))[:30]
        p["handle"] = "@" + (h or "channel")
        try:
            p["age"] = int(p.get("age") or 0)
        except (TypeError, ValueError):
            p["age"] = 0

    def put(x):
        x.setdefault("persona", {})["proposals"] = props
    update(cid, put)
    say(f"done — {', '.join(p['channel_name'] for p in props)}")


PERSONA_KEYS = ("channel_name", "handle", "host_name", "gender", "age", "origin", "one_line", "tagline", "backstory",
                "about", "tone", "catchphrases", "keywords", "look", "setting", "voice", "why")


def pick_persona(cid: str, data: dict) -> dict:
    clean = {}
    for k in PERSONA_KEYS:
        v = data.get(k)
        if k in ("catchphrases", "keywords"):
            v = [str(x).strip()[:160] for x in (v if isinstance(v, list) else str(v or "").split("\n")) if str(x).strip()][:12]
        elif k == "age":
            try:
                v = max(0, min(110, int(v or 0)))
            except (TypeError, ValueError):
                v = 0
        else:
            v = str(v or "").strip()[:2000]
        clean[k] = v
    if not clean["channel_name"] or not clean["host_name"]:
        raise ChannelError("The channel needs a name and its host a name.")
    clean["gender"] = "woman" if clean["gender"] in ("woman", "female") else "man"
    h = re.sub(r"[^a-z0-9._]", "", _fold(clean["handle"]).lstrip("@"))[:30]
    clean["handle"] = "@" + (h or re.sub(r"[^a-z0-9]", "", _fold(clean["channel_name"]))[:24])

    def put(x):
        old = (x.get("persona") or {}).get("data") or {}
        x.setdefault("persona", {})["data"] = clean
        # a new look or gender makes the drawn photos someone else: they stay, but the pick has to be made again
        if old and (old.get("look") != clean["look"] or old.get("gender") != clean["gender"]):
            x.setdefault("avatar", {})["stale"] = True
    ch = update(cid, put)
    _sync_style(cid)
    return ch


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# IMAGES — kie (nano-banana 2.1 / GPT Image Flare), WaveSpeed as the fallback; the engine's own image_gen last
# ══════════════════════════════════════════════════════════════════════════════════════════════════
KIE_T2I = "nano-banana-2-1"
KIE_EDIT = "nano-banana-2-1"
KIE_TEXT_EDIT = "gpt-image-2-5-flare-image-to-image"
# algrow_gpt2: 0.35 Algrow credits a picture (measured 2026-10-21) at ≈ $0.033 a credit; siray: its price list
PRICE = {"kie_nb": 0.03, "kie_flare": 0.05, "ws_nb": 0.062, "engine": 0.04, "ws_seedream": 0.22, "kie_gpt2": 0.05,
         "algrow_gpt2": 0.012, "siray": 0.004}
# the host's photographs: nano-banana airbrushes older faces into wax (Robin 2026-10-18 "gumový"). Same host, same
# prompt on 10-18: GPT Image 2 on kie gave real skin AND kept the framing (10 credits ≈ $0.05, but 258 s), Seedream 5 Pro
# on WaveSpeed real skin too ($0.08 measured, 58 s) — Robin picked GPT Image 2 first, Seedream when kie fails,
# nano-banana last. CHANNEL_HOST_KIE_MODEL= / CHANNEL_HOST_MODEL= (empty) skip that engine.
KIE_HOST_MODEL = os.environ.get("CHANNEL_HOST_KIE_MODEL", "gpt-image-2-text-to-image")
WS_HOST_MODEL = os.environ.get("CHANNEL_HOST_MODEL", "bytedance/seedream-v5.0-pro")
# GPT Image 2 through Algrow when kie can't draw (2026-10-21: kie, WaveSpeed and Siray all out of credit at once);
# CHANNEL_HOST_ALGROW= (empty) skips it
ALGROW_HOST = os.environ.get("CHANNEL_HOST_ALGROW", "gpt-image-2")


def _env(name: str) -> str:
    try:
        import features
        return str(features._env().get(name) or "").strip()
    except Exception:                                        # noqa: BLE001
        return str(os.environ.get(name) or "").strip()


def _kie_task(model: str, inp: dict, timeout_s: int = 600) -> str:
    """createTask → poll → the first result URL."""
    import requests
    key = _env("KIE_API_KEY")
    hdr = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    r = requests.post("https://api.kie.ai/api/v1/jobs/createTask", headers=hdr, json={"model": model, "input": inp},
                      timeout=60)
    d = r.json() if r.content else {}
    if r.status_code != 200 or d.get("code") != 200:
        msg = str(d.get("msg") or d.get("message") or r.text)[:200]
        if r.status_code == 402 or "insufficient" in msg.lower() or "credit" in msg.lower():
            raise ChannelError(f"kie.ai is out of credits — top up at kie.ai ({msg[:80]})")
        raise RuntimeError(f"kie {model}: {msg}")
    tid = (d.get("data") or {}).get("taskId")
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        time.sleep(4)
        try:
            g = requests.get("https://api.kie.ai/api/v1/jobs/recordInfo", headers=hdr, params={"taskId": tid}, timeout=30)
            data = (g.json() or {}).get("data") or {}
        except Exception:                                    # noqa: BLE001
            continue
        st = data.get("state")
        if st == "success":
            urls = (json.loads(data.get("resultJson") or "{}") or {}).get("resultUrls") or []
            if urls:
                return urls[0]
            raise RuntimeError("kie: finished without a picture")
        if st == "fail":
            raise RuntimeError(f"kie {model}: {str(data.get('failMsg') or 'failed')[:200]}")
    raise RuntimeError(f"kie {model}: no picture after {timeout_s // 60} min")


def _save_image(url: str, dest: Path, size=None) -> Path:
    import requests
    from PIL import Image
    import io
    r = requests.get(url, headers=UA, timeout=120)
    r.raise_for_status()
    im = Image.open(io.BytesIO(r.content)).convert("RGB")
    if size:
        im = _cover(im, size)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=92)
    return dest


def _cover(im, size):
    """Scale and centre-crop a PIL image to exactly `size`."""
    from PIL import Image
    w, h = size
    k = max(w / im.width, h / im.height)
    im = im.resize((max(w, round(im.width * k)), max(h, round(im.height * k))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def _host(path: Path) -> str:
    """A public link a provider can read a local picture from."""
    mv = _mv()
    if _env("KIE_API_KEY"):
        try:
            return mv._kie_upload_image(Path(path))
        except BaseException as e:                           # noqa: BLE001 - sys.exit inside included
            log(f"kie upload failed ({str(e)[:80]}) — trying WaveSpeed")
    if _env("WAVESPEED_API_KEY"):
        import wavespeed
        return wavespeed.upload(Path(path))
    url = mv.host_image(Path(path))
    if url:
        return url
    raise ChannelError("No image service could take the picture — add KIE_API_KEY or WAVESPEED_API_KEY in Models & Keys.")


# An account that answered "no credits" (or refused its key) is skipped for a while, so one empty wallet costs one
# failed call, not one per picture. Keyed by the account: "kie", "ws", "algrow", "siray", "custom".
_DEAD: dict = {}
DEAD_S = 900


def dead(acct: str) -> bool:
    return _DEAD.get(acct, 0) > time.time()


def kill(acct: str, why: str = "") -> None:
    _DEAD[acct] = time.time() + DEAD_S
    log(f"channels: {acct} skipped for {DEAD_S // 60} min ({str(why)[:100]})")


def broke(msg: str) -> bool:
    """Words of an answer that another try cannot change: no credits, no balance, a refused key."""
    low = str(msg or "").lower()
    return any(w in low for w in ("out of credits", "insufficient", "credits", "balance", "http 402", "http 401",
                                  "http 403", " 402", "unauthorized", "refused the key", "quota"))


def _public_link(path: Path) -> str:
    """A public link to a local picture for a provider that takes links only (Algrow): the farm's bucket, catbox or uguu
    (make_video.host_image, remembered by the picture's hash)."""
    try:
        url = _mv().host_image(Path(path))
    except SystemExit as e:                                  # make_video's way of saying no host answered
        url = ""
        log(f"channels: no image host took {Path(path).name} ({str(e)[:80]})")
    if not url:
        raise RuntimeError("no image host took the picture")
    return url


def _keep_picture(raw: Path, dest: Path, size=None) -> None:
    from PIL import Image
    im = Image.open(raw).convert("RGB")
    if size:
        im = _cover(im, size)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.suffix.lower() in (".jpg", ".jpeg"):
        im.save(dest, "JPEG", quality=92)
    else:
        im.save(dest, "PNG")


def _algrow_draw(prompt: str, dest: Path, refs=(), size=None) -> None:
    """GPT Image 2 on Algrow, 16:9 (1672×940): the references go as links. ChannelError when Algrow has no credits."""
    mv = _mv()
    urls = [_public_link(r) for r in refs]
    try:
        jid = mv._algrow_create(prompt[:5000], urls)
    except mv.AlgrowCreditsError as e:
        raise ChannelError(f"Algrow is out of credits ({str(e)[:80]})") from None
    raw = dest.with_name(dest.stem + ".algrow.raw")
    try:
        mv._download(mv._algrow_poll(jid), raw)
        _keep_picture(raw, dest, size)
    finally:
        raw.unlink(missing_ok=True)


def _siray_draw(prompt: str, dest: Path, refs=(), size=None) -> None:
    """GPT Image 2.5 Flare on Siray (OpenAI's model, resold): 1536×1024, cropped to `size`'s shape; the references go
    inline. ChannelError when Siray refuses for money or the key."""
    import base64
    import io
    import requests
    from PIL import Image
    key = _env("SIRAY_API_KEY")
    hdr = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    imgs = []
    for r in list(refs)[:4]:
        im = Image.open(r).convert("RGB")
        im.thumbnail((1536, 1536))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        imgs.append("data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode())
    body = {"model": "openai/gpt-image-2.5-flare-edit" if imgs else "openai/gpt-image-2.5-flare-t2i",
            "prompt": prompt[:3900], "size": "1536x1024"}
    if imgs:
        body["images"] = imgs
    r = requests.post("https://api.siray.ai/v1/images/generations/async", headers=hdr, json=body, timeout=120)
    if r.status_code in (401, 402, 403):
        raise ChannelError(f"Siray refused ({r.status_code}: {r.text[:80]})")
    r.raise_for_status()
    j = r.json() or {}
    task = j.get("task_id") or (j.get("data") or {}).get("task_id")
    if not task:
        raise RuntimeError(f"Siray gave no task ({r.text[:100]})")
    t0 = time.time()
    while time.time() - t0 < 600:
        time.sleep(4)
        try:
            g = requests.get(f"https://api.siray.ai/v1/images/generations/async/{task}", headers=hdr, timeout=60)
            d = (g.json() or {}).get("data") or {}
        except Exception:                                    # noqa: BLE001 - asked again in 4 s
            continue
        st = str(d.get("status") or "").upper()
        if st in ("SUCCESS", "SUCCEEDED", "COMPLETED"):
            urls = [u for u in d.get("outputs") or [] if u]
            if not urls:
                raise RuntimeError("Siray finished without a picture")
            _save_image(urls[0], dest, size or (1920, 1080))
            return
        if st in ("FAILURE", "FAILED", "ERROR"):
            msg = str(d.get("fail_reason") or "failed")[:160]
            raise (ChannelError if broke(msg) else RuntimeError)(f"Siray: {msg}")
    raise RuntimeError("Siray: no picture after 10 min")


def draw(prompt: str, dest: Path, refs=(), aspect: str = "16:9", text_heavy: bool = False, size=(1920, 1080)) -> dict:
    """One picture. Returns {"engine", "usd"}. refs = local pictures the model must follow (image 1, image 2 …).
    kie (nano-banana / GPT Image Flare), WaveSpeed's nano-banana, then GPT Image 2 on Algrow and GPT Image 2.5 Flare on
    Siray, the engine's own image_gen last — each only with its key. An empty wallet falls through to the next service
    (2026-10-21: kie and WaveSpeed both ran dry and every picture of a new channel failed at kie's "out of credits")."""
    errors, empty = [], []
    refs = [Path(r) for r in refs if r and Path(r).exists()]
    if _env("KIE_API_KEY") and not dead("kie"):
        models = [KIE_TEXT_EDIT, KIE_EDIT] if (refs and text_heavy) else [KIE_EDIT if refs else KIE_T2I]
        try:
            urls = [_host(r) for r in refs] if refs else []
        except Exception as e:                               # noqa: BLE001 - the other services take their own
            urls, models = [], []
            errors.append(f"kie upload: {str(e)[:100]}")
        for model in models:
            try:
                if model == KIE_TEXT_EDIT:
                    inp = {"prompt": prompt[:20000], "input_urls": urls, "aspect_ratio": aspect, "resolution": "2K"}
                else:
                    inp = {"prompt": prompt[:20000], "aspect_ratio": aspect, "resolution": "2K", "output_format": "jpg"}
                    if urls:
                        inp["image_input"] = urls
                _save_image(_kie_task(model, inp), dest, size)
                return {"engine": f"kie {model}", "usd": PRICE["kie_flare" if model == KIE_TEXT_EDIT else "kie_nb"]}
            except ChannelError as e:                        # out of credits: no kie model draws, the next service may
                empty.append(str(e))
                kill("kie", e)
                break
            except Exception as e:                           # noqa: BLE001 - the next engine may draw it
                errors.append(f"kie {model}: {str(e)[:120]}")
    if _env("WAVESPEED_API_KEY") and not dead("ws"):
        try:
            import wavespeed
            if refs:
                payload = {"prompt": prompt[:5000], "images": [wavespeed.upload(r) for r in refs],
                           "aspect_ratio": aspect, "resolution": "2k", "output_format": "jpeg"}
                model = "google/nano-banana-2.1/edit"
            else:
                payload = {"prompt": prompt[:5000], "aspect_ratio": aspect, "resolution": "2k", "output_format": "jpeg"}
                model = "google/nano-banana-2.1/text-to-image"
            raw = dest.with_name(dest.stem + ".ws.raw")
            wavespeed.run(model, payload, raw, label="channel picture")
            from PIL import Image
            im = Image.open(raw).convert("RGB")
            if size:
                im = _cover(im, size)
            dest.parent.mkdir(parents=True, exist_ok=True)
            im.save(dest, "JPEG", quality=92)
            raw.unlink(missing_ok=True)
            return {"engine": f"wavespeed {model}", "usd": PRICE["ws_nb"]}
        except Exception as e:                               # noqa: BLE001
            if broke(str(e)):
                empty.append(f"WaveSpeed: {str(e)[:100]}")
                kill("ws", e)
            else:
                errors.append(f"wavespeed: {str(e)[:120]}")
    if aspect == "16:9" and _env("ALGROW_API_KEY") and not dead("algrow"):
        try:
            _algrow_draw(prompt, dest, refs, size)
            return {"engine": "algrow gpt-image-2", "usd": PRICE["algrow_gpt2"]}
        except ChannelError as e:
            empty.append(str(e))
            kill("algrow", e)
        except Exception as e:                               # noqa: BLE001
            errors.append(f"algrow: {str(e)[:120]}")
    if _env("SIRAY_API_KEY") and not dead("siray"):
        try:
            _siray_draw(prompt, dest, refs, size)
            return {"engine": "siray gpt-image-2.5-flare", "usd": PRICE["siray"]}
        except ChannelError as e:
            empty.append(str(e))
            kill("siray", e)
        except Exception as e:                               # noqa: BLE001
            errors.append(f"siray: {str(e)[:120]}")
    if not refs and aspect == "16:9":
        try:
            mv = _mv()
            tmp = dest.with_name(dest.stem + ".engine.png")
            mv.image_gen(prompt, tmp, "channel picture", kie_create_fn=getattr(mv, "_kie_create", None))
            from PIL import Image
            im = _cover(Image.open(tmp).convert("RGB"), size)
            im.save(dest, "JPEG", quality=92)
            tmp.unlink(missing_ok=True)
            return {"engine": "engine image_gen", "usd": PRICE["engine"]}
        except BaseException as e:                           # noqa: BLE001 - sys.exit inside included
            errors.append(f"engine: {str(e)[:120]}")
    if not errors and not empty:
        raise ChannelError("No image service is set up — add a kie.ai, WaveSpeed, Algrow or Siray key in Models & Keys.")
    raise ChannelError("The picture could not be drawn — " + " · ".join(empty + errors)[:400])


def draw_host(prompt: str, dest: Path, size=(1920, 1080)) -> dict:
    """A host photograph: GPT Image 2 — on kie, else on Algrow —, then Seedream 5 Pro on WaveSpeed, then the rest of
    draw() (nano-banana …) — each one only when its key is there and the one before failed (out of credits included).
    Returns {"engine", "usd"}."""
    if _env("KIE_API_KEY") and KIE_HOST_MODEL and not dead("kie"):
        try:
            url = _kie_task(KIE_HOST_MODEL, {"prompt": prompt[:4000], "aspect_ratio": "16:9", "resolution": "2K"})
            _save_image(url, dest, size)
            return {"engine": f"kie {KIE_HOST_MODEL}", "usd": PRICE["kie_gpt2"]}
        except Exception as e:                               # noqa: BLE001 - ChannelError (credits) too: Seedream next
            if isinstance(e, ChannelError) or broke(str(e)):
                kill("kie", e)
            log(f"host photo on {KIE_HOST_MODEL} failed ({str(e)[:120]}) — trying the next")
    if _env("ALGROW_API_KEY") and ALGROW_HOST and not dead("algrow"):
        try:                                                 # the same GPT Image 2, through Algrow's credits
            _algrow_draw(prompt[:4000], dest, (), size)
            return {"engine": "algrow gpt-image-2", "usd": PRICE["algrow_gpt2"]}
        except Exception as e:                               # noqa: BLE001
            if isinstance(e, ChannelError):
                kill("algrow", e)
            log(f"host photo on Algrow failed ({str(e)[:120]}) — trying Seedream")
    key = _env("WAVESPEED_API_KEY")
    if key and WS_HOST_MODEL and not dead("ws"):
        try:
            import wavespeed
            from PIL import Image
            os.environ.setdefault("WAVESPEED_API_KEY", key)     # wavespeed reads the process env, not Frontier's .env
            raw = dest.with_name(dest.stem + ".ws.raw")
            wavespeed.run(WS_HOST_MODEL, {"prompt": prompt[:3900], "aspect_ratio": "16:9", "resolution": "2k",
                                          "output_format": "jpeg"}, raw, label="host photograph", log=log)
            dest.parent.mkdir(parents=True, exist_ok=True)
            _cover(Image.open(raw).convert("RGB"), size).save(dest, "JPEG", quality=92)
            raw.unlink(missing_ok=True)
            return {"engine": f"wavespeed {WS_HOST_MODEL}", "usd": PRICE["ws_seedream"]}
        except Exception as e:                               # noqa: BLE001 - nano-banana still draws one
            if broke(str(e)):
                kill("ws", e)
            log(f"host photo on {WS_HOST_MODEL} failed ({str(e)[:120]}) — drawing it with the next service")
    return draw(prompt, dest, aspect="16:9", size=size)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE HOST'S PHOTOGRAPH, PROFILE PICTURE AND BANNER
# ══════════════════════════════════════════════════════════════════════════════════════════════════
# the presenter library's recipe (assets/avatars/build_library.py): an ordinary face in a room that belongs to them,
# one window light, a propped-up phone, caught mid-sentence — the look viewers trust on AI-avatar channels
PHOTO_SHARED = (
    "Wide 16:9 frame from a camera on a tripod at chest height, the person seated or standing, chest-up to waist-up, "
    "placed slightly off-centre with their room clearly readable around them and only slightly soft. Caught "
    "mid-sentence: mouth slightly open, eyebrows a little raised, looking straight into the lens, hands relaxed and "
    "mostly out of frame. Soft daylight from a window to one side, warm bounce off the room, no other lighting. "
    "Captured on a good consumer camera: mild sensor noise in the shadows, natural skin with visible pores and lines, "
    "a touch of auto-white-balance warmth. Real skin, not a render: visible pores, fine lines, uneven tone, a few small "
    "moles, stray eyebrow hairs, slightly uneven teeth; worn clothes with creases and pilling. NOT smoothed, NOT waxy "
    "or plastic skin, NOT airbrushed, NOT HDR, NOT CGI — a candid frame from their own video, lit only by the window. "
    "An unedited frame from a real person's YouTube video. NOT studio lighting, "
    "NOT a softbox, NOT a seamless backdrop, NOT heavy bokeh, NOT cinematic grading, NOT retouched skin, NOT a stock "
    "photo, NOT a model. No readable text, letters, numbers, logos or brand names anywhere — labels, screens and "
    "posters are blank or blurred. A new, original person — not a celebrity and not anyone real.")
FRAMING = ["The person sits a little left of centre.", "The person sits a little right of centre, the room deeper behind."]
# what an older face has that nano-banana smoothed away — not given to a 30-year-old, whom it would only age
OLDER_SKIN = "Age spots, faint broken capillaries on the cheeks and nose."


def avatar_prompt(p: dict, k: int = 0, change: str = "") -> str:
    who = f"a {p.get('age') or ''}-year-old {('woman' if p.get('gender') == 'woman' else 'man')}".replace("a -year-old", "a")
    setting = str(p.get("setting") or "their own lived-in home").strip()
    setting = setting[:1].lower() + setting[1:] if re.match(r"(A|An|The)\b", setting) else setting
    return " ".join(x for x in [
        f"A photograph of {who}: {p.get('look') or ''}.",
        f"Filmed in {setting}.",
        f"Where they come from: {p.get('origin')}." if p.get("origin") else "",
        FRAMING[k % len(FRAMING)], PHOTO_SHARED, OLDER_SKIN if _age(p) >= 50 else "",
        f"Change requested by the creator: {change.strip()[:400]}" if change.strip() else ""] if x)


def _age(p: dict) -> int:
    m = re.search(r"\d+", str(p.get("age") or ""))
    return int(m.group(0)) if m else 0


def avatar(cid: str, n: int = 2, change: str = "", say=print) -> None:
    ch = load(cid)
    p = (ch.get("persona") or {}).get("data") or {}
    if not p:
        raise ChannelError("Pick the host first (step 2).")
    d = folder(cid) / "avatar"
    d.mkdir(parents=True, exist_ok=True)
    have = len((ch.get("avatar") or {}).get("variants") or [])
    made = []

    def one(k):
        dest = d / f"v{have + k + 1}.jpg"
        prompt = avatar_prompt(p, have + k, change)
        got = draw_host(prompt, dest)
        return {"file": f"avatar/{dest.name}", "prompt": prompt, "engine": got["engine"], "usd": got["usd"],
                "at": time.time()}
    say(f"drawing {n} photographs of {p.get('host_name')}…")
    errors = []
    with ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(one, k) for k in range(max(1, min(4, n)))]
        for f in futs:
            try:
                made.append(f.result())
            except Exception as e:                           # noqa: BLE001
                errors.append(str(e))
    if not made:
        raise ChannelError(errors[0] if errors else "No photograph came back.")

    def put(x):
        a = x.setdefault("avatar", {})
        a["variants"] = (a.get("variants") or []) + made
        a.pop("stale", None)
        for m in made:
            add_cost(x, "host photograph", m["usd"])
    update(cid, put)
    say(f"done — {len(made)} photograph{'s' if len(made) > 1 else ''}" + (f" ({len(errors)} failed)" if errors else ""))


def _slug(s: str, n: int = 32) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _fold(s)).strip("-")[:n].strip("-") or "channel"


def _library_rows() -> list:
    f = MINE / "avatars.json"
    rows = _read_json(f, [])
    return rows if isinstance(rows, list) else []


def pick_avatar(cid: str, k: int) -> dict:
    """The picked photograph joins the presenter library (assets/avatars/mine) — the channel's style speaks with it —
    and becomes the profile picture and the banner."""
    ch = load(cid)
    av = ch.get("avatar") or {}
    vs = av.get("variants") or []
    if not (0 <= k < len(vs)):
        raise ChannelError("Pick one of the photographs.")
    p = (ch.get("persona") or {}).get("data") or {}
    src = folder(cid) / vs[k]["file"]
    if not src.exists():
        raise ChannelError("That photograph is not on this computer any more — draw new ones.")
    aid = av.get("library_id") or f"ch-{_slug(p.get('host_name') or name_of(ch), 24)}-{cid[-4:]}"
    MINE.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    Image.open(src).convert("RGB").save(MINE / f"{aid}.png", "PNG")
    rows = [r for r in _library_rows() if r.get("id") != aid]
    rows.append({"id": aid, "gender": "female" if p.get("gender") == "woman" else "male",
                 "niches": [t for t in ((ch.get("source") or {}).get("library") or {}).get("tags", [])[:3]] or ["channel"],
                 "file": f"{aid}.png", "persona": f"{p.get('age') or ''} years old. {p.get('look') or ''}".strip(),
                 "room": p.get("setting") or "", "own": True, "channel": cid, "name": p.get("host_name") or ""})
    _write_json(MINE / "avatars.json", rows)
    prof = folder(cid) / "avatar" / "profile.jpg"
    _profile_picture(src, prof)
    ban = folder(cid) / "avatar" / "banner.jpg"
    try:      # the name card at once; the API then starts banner() for the host-in-their-world one
        _banner_save(_name_card(src, name_of(ch), str(p.get("tagline") or ""), "", BANNER_KITS["heritage"]), ban)
        banner_ok = True
    except Exception as e:                                   # noqa: BLE001 - the banner is a bonus
        log(f"banner not made: {str(e)[:120]}")
        banner_ok = False

    def put(x):
        a = x.setdefault("avatar", {})
        a.update(pick=k, library_id=aid, profile="avatar/profile.jpg", banner="avatar/banner.jpg" if banner_ok else "",
                 photo=vs[k]["file"])
        a.pop("stale", None)
    out = update(cid, put)
    _sync_style(cid)
    return out


def set_heygen_engine(cid: str, engine: str) -> dict:
    """The HeyGen engine this channel's host speaks with (step 3): "iii" Avatar III, "iv" Avatar IV, or "" = the one
    Models & Keys sets for every channel (HEYGEN_AVATAR_ENGINE, Avatar III by default). build_style puts it into the
    channel's style as look.avatar.heygen_engine; an approved style is rewritten at once."""
    e = str(engine or "").strip().lower()
    if e not in ("", "iii", "iv"):
        raise ChannelError("Pick Avatar III or Avatar IV.")

    def put(x):
        a = x.setdefault("avatar", {})
        if e:
            a["heygen_engine"] = e
        else:
            a.pop("heygen_engine", None)
    out = update(cid, put)
    _sync_style(cid)
    return out


def _profile_picture(src: Path, dest: Path) -> None:
    """A square portrait around the face (the face found by faceid; the upper middle when none is found)."""
    from PIL import Image
    im = Image.open(src).convert("RGB")
    box = None
    try:
        import faceid
        if faceid.available():
            f = faceid.faces(str(src))
            if f:
                box = f[0][1]
    except Exception:                                        # noqa: BLE001
        box = None
    if box:
        x, y, w, h = box
        cx, cy, side = x + w / 2, y + h / 2.1, max(w, h) * 2.5
    else:
        cx, cy, side = im.width / 2, im.height * 0.38, im.height * 0.8
    side = min(side, im.width, im.height)
    l = max(0, min(im.width - side, cx - side / 2))
    t = max(0, min(im.height - side, cy - side / 2))
    im.crop((int(l), int(t), int(l + side), int(t + side))).resize((800, 800), Image.LANCZOS).save(dest, "JPEG", quality=92)


def _font_for(text: str):
    """A bundled bold face that has every letter of `text` (checked with fontTools) — None when none has."""
    from fontTools.ttLib import TTFont
    need = {ord(c) for c in text if not c.isspace()}
    for name in ("Montserrat-ExtraBold.ttf", "Inter-ExtraBold.ttf", "Poppins-Bold.ttf", "Roboto-Condensed.ttf"):
        f = HERE / "assets" / "fonts" / name
        if not f.exists():
            continue
        try:
            cmap = TTFont(str(f), lazy=True).getBestCmap() or {}
        except Exception:                                    # noqa: BLE001
            continue
        if need <= set(cmap):
            return f
    return None


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# BANNER — YouTube channel art, 2560×1440
# ══════════════════════════════════════════════════════════════════════════════════════════════════
# Robin 2026-10-14: the old banner (a blurred copy of the photo behind the same photo, the name across the face)
# "doesn't work at all — learn it from the banners of the channels on avatarchannels". 40 real banners were measured
# (~/frontier_refs/banners_1014/BRIEF.md). What Frontier makes now is their recipe R4, "the host in their world": the
# host on the right where a phone still shows them, a calm side of their place for the words, the code placing the
# face for YouTube's crops and setting the type exactly. Since 2026-10-21 it starts from the host's own photo, put on
# the target by code, with the image model painting only the place around it; when that can't be used, the model
# redraws the photo as one wide picture (a "plate") that the code places. When neither works, R3, "the name card":
# a round portrait and the name on a flat colour.
BANNER_W, BANNER_H = 2560, 1440
B_STRIP = (508, 932)                 # y: what desktop and phones show (2560×423 through the middle)
B_SAFE = (507, 2053)                 # x: what a phone shows of that strip (1546 wide)
B_FACE = (0.64, 0.445)               # where R4 puts the middle of the face box (BRIEF §5: x 0.64, eye line 0.42)
B_FACE_H = 270                       # and how tall the box is (hairline to chin 230–290 px)
# the canvas the model paints around the host's own photo reaches 160/90 px past each edge of the banner: GPT Image 2
# frames the painting closer than it is asked (measured 2026-10-21: the whole scene 1.03–1.2× bigger for most photos)
# and the banner is cut from the painting where the face lands on the target, so this margin is what lets a closer
# painting still hold the whole banner
B_PAD = (160, 90)
B_FEATHER = 72                       # px over which the real photo fades into the painting, inward from its edge
# where the photo fades into the painting, the mean difference of the two (of 255) above which it shows: measured on
# 10-21 at full size, 9–28 on paintings whose seams don't show (GPT Image 2 redraws texture: chisels, bricks, knit),
# 43 where a rebuilt kitchen ghosted through (a cup and a shelf half there)
B_SEAM_MAX = 34

BANNER_SLOTS_PROMPT = """You set up a photograph for a YouTube channel banner.
The channel: [CHANNEL] — [NICHE]
The host: [HOST]
Where the host is filmed: [SETTING]
[TARGET]

Fill these slots, short and concrete — things that are really in that place:
{"calm_side": "English: a calm, plain part of the same place for the left side of the picture, e.g. 'dark wooden wall panelling with a plate rack'",
 "top_band": "English: what the upper third shows", "bottom_band": "English: what the lower third shows",
 "props": "English: 2-3 objects near the host that say what the channel is about",
 "light": "English: the light, e.g. 'soft window light from the right, warm and low'",
 "kit": "heritage (cooking, grandma, homestead, history, stories, faith, pets, antiques, travel) | trades (repairs, mechanics, security, prepping) | experts (health, money, golf, tech)",
 "kicker": "max 3 words in the channel's language, shown above the name: the host's name ('WITH MARJORIE') when the channel name lacks it, else what the channel is about — or ''"}"""

BANNER_PLATE_PROMPT = """Use the reference photo for the exact same person – same face, age, hair, skin, glasses and clothes – in the same place. Make a new wide 16:9 photograph of them for a YouTube channel banner.

Composition, strictly:
- Camera: a MEDIUM-WIDE shot from about three metres away. The person is seen from the waist up and fills only the right third of the picture. Their face is SMALL in the frame: from hairline to chin about 14% of the picture's height — never more than 18%.
- The person is RIGHT of centre: the middle of their face at 58% of the image width, their eyes at 42% of the image height, so a good part of the place shows above their head and on both sides of them.
- They look straight into the lens with a warm, natural, slight smile, mouth closed; body turned a little toward the left of the picture.
- The LEFT 45% of the picture is a calm part of the same place – {calm_side} – softly out of focus, darker and low in contrast: no window, no lamp, no bright spot, no object with writing, no other person.
- The place continues to all four edges. The top third shows {top_band}; the bottom third shows {bottom_band}. Nothing important there.
- In focus around the person: {props}.
Light: {light}. Documentary photograph, 35 mm lens, shallow depth of field, real skin texture, natural colours, no HDR, no glow.
Do not add any text, letters, numbers, signs, labels, logos, watermarks, frames, borders, rounded corners, picture-in-picture, collage, split screen, second person or extra hands."""

# R4 from the host's own photograph (2026-10-21). GPT Image 2 (Algrow, kie) draws the plate above with the face high
# and big: both plates failed the phone crop, the zoom-out rescued one channel in two and blew its 115 px face up
# 2.35×, soft. So the code lays the picked photo on a grey canvas with the face exactly on the R4 target, the model
# only paints the grey — the place around them — and the real photo goes back over its own place: the face is the
# photo's own pixels, sharp, and always where the phone shows it. (The trick widen.py and the hero cut-outs use.)
# Measured on 10-21 (Algrow): without "The framing is fixed … do not zoom in" GPT Image 2 drew the scene 1.06–1.2×
# closer in 5 paintings of 6; with it 1.00–1.14 (B_PAD and _banner_window take that). The banner slots (what the
# top, the bottom and the calm side show) are left out: they were written for a new scene, and asked of Sepp's
# kitchen they made the model rebuild the room behind him (2 paintings of 2; without them 0 of 2).
BANNER_OUTPAINT_PROMPT = """Extend this photograph outwards into one wide 16:9 photograph. The flat grey areas are empty canvas: paint ALL of them as a continuation of the real scene of the photo – the same place, the same light, colour, grain and depth of field – so the result reads as one continuous wide photograph taken from further back with the same camera at the same moment.
The framing is fixed: this is a WIDE shot and the result keeps exactly this framing. The photo stays exactly the same size and in exactly the same place in the frame – do not zoom in, crop, re-frame or re-centre anything; the person stays as small as they are now, right of centre, with all the space around them. Keep everything inside the photo exactly as it is: the same person with the same face, expression, pose and clothes, and the same place behind them. Where the photo's edge cuts the person off, continue their body and clothes naturally.
The part left of the photo simply continues the same place – calm, softly out of focus, a little darker: no window, no lamp, no bright spot, no object with writing.
Do not add any other person, face or hands, and no text, letters, numbers, signs, logos, watermarks, frames, borders, vignette or visible seams."""

# fonts by kit (every face carries Latin Extended: Czech, Polish, German, Spanish); colours on a dark / a light ground
BANNER_ZOOM_PROMPT = ("Zoom the camera out: the same photograph seen from further away, with the person smaller and nearer the "
                      "middle — their face about 14% of the picture's height, its middle at about 60% of the width — and "
                      "more of the same place on every side. Keep the person, their face, clothes, pose and expression, "
                      "the light and the place exactly as they are. No text, no frame, no border.")

BANNER_KITS = {
    "heritage": {"name": ("PlayfairDisplay.ttf", "Black"), "kicker": ("Lora.ttf", "Bold"), "tag": ("Lora-Italic.ttf", "Italic"),
                 "caps": False, "dark": ("#F3E9D7", "#D9B45A"), "light": ("#352415", "#AA5762"), "field": "#2A1A10"},
    "trades": {"name": ("Oswald-Bold.ttf", None), "kicker": ("BarlowCondensed-Bold.ttf", None),
               "tag": ("BarlowCondensed-SemiBold.ttf", None), "caps": True, "dark": ("#F7F6F4", "#DBAB0C"),
               "light": ("#11110F", "#B5651D"), "field": "#11110F"},
    "experts": {"name": ("InterDisplay-Black.ttf", None), "kicker": ("Inter-Bold.ttf", None), "tag": ("Inter-SemiBold.ttf", None),
                "caps": False, "dark": ("#FFFFFF", "#F5BA0F"), "light": ("#162646", "#1C6378"), "field": "#1C6378"},
}


def _kit_font(spec, px: int, text: str = ""):
    """A kit's font at `px`, its weight set; Inter when the face lacks a letter of `text`."""
    from PIL import ImageFont
    name, weight = spec
    path = HERE / "assets" / "fonts" / name
    if text and path.exists():
        try:
            from fontTools.ttLib import TTFont
            cmap = TTFont(str(path), lazy=True).getBestCmap() or {}
            if not {ord(c) for c in text if not c.isspace()} <= set(cmap):
                path, weight = HERE / "assets" / "fonts" / "Inter-Bold.ttf", None
        except Exception:                                    # noqa: BLE001
            pass
    f = ImageFont.truetype(str(path), max(8, int(px)))
    if weight:
        try:
            f.set_variation_by_name(weight)
        except Exception:                                    # noqa: BLE001 - a static face is already its weight
            pass
    return f


def _font_for_cap(spec, cap: float, text: str = ""):
    """The kit's font sized so a capital H is `cap` pixels tall."""
    probe = _kit_font(spec, 200, text)
    b = probe.getbbox("H")
    ratio = max(0.4, (b[3] - b[1]) / 200)
    return _kit_font(spec, cap / ratio, text)


def _wrap(draw, text: str, font, width: float, max_lines: int, tracking: float = 0.0):
    """Greedy word wrap → lines, or None when it needs more lines than allowed."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if _text_w(draw, t, font, tracking) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines or any(_text_w(draw, ln, font, tracking) > width for ln in lines):
        return None
    return lines


def _text_w(draw, text: str, font, tracking: float = 0.0) -> float:
    return draw.textlength(text, font=font) + tracking * max(0, len(text) - 1)


def _draw_tracked(draw, xy, text: str, font, fill, tracking: float = 0.0):
    if not tracking:
        draw.text(xy, text, font=font, fill=fill)
        return
    x, y = xy
    for ch_ in text:
        draw.text((x, y), ch_, font=font, fill=fill)
        x += draw.textlength(ch_, font=font) + tracking


def _lum(rgb) -> float:
    """Relative luminance (WCAG) of an (r, g, b) in 0–255."""
    def c(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb[:3]
    return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b)


def _contrast(a, b) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _hex(c: str):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _place_plate(im, box):
    """The plate scaled and moved so the face sits where the phone crop keeps it (face centre at 64 % across, a bit
    above the middle, ~270 px tall) without showing an edge → (canvas, face box on it) or None when it can't."""
    from PIL import Image
    x, y, w, h = box
    s = max(270 / max(h, 1), BANNER_W / im.width, BANNER_H / im.height)
    if s > 3.2 or h * s > 340:
        return None
    W, H = int(round(im.width * s)), int(round(im.height * s))
    fx, fy = (x + w / 2) * s, (y + h / 2) * s
    ox = min(0, max(BANNER_W - W, round(0.64 * BANNER_W - fx)))
    oy = min(0, max(BANNER_H - H, round(0.445 * BANNER_H - fy)))
    canvas = Image.new("RGB", (BANNER_W, BANNER_H))
    canvas.paste(im.resize((W, H), Image.LANCZOS), (int(ox), int(oy)))
    fb = (x * s + ox, y * s + oy, w * s, h * s)
    cx, cy = fb[0] + fb[2] / 2, fb[1] + fb[3] / 2
    if not (0.50 * BANNER_W <= cx <= 0.78 * BANNER_W and 0.36 * BANNER_H <= cy <= 0.56 * BANNER_H):
        return None
    if fb[0] < 0.47 * BANNER_W or fb[0] + fb[2] > 0.82 * BANNER_W or fb[1] + fb[3] > 0.68 * BANNER_H:
        return None
    return canvas, fb


def _place_photo(size, box):
    """Where the host's own photo goes on the banner so its face box lands on the R4 target (middle at B_FACE,
    B_FACE_H tall) → {"scale", "xy" (its top-left on the banner), "size" (scaled), "rect" (the part of the banner it
    covers), "face" (the face box on the banner), "fill" (the share of the banner the model paints)} — or None when the
    face is so small that the photo would have to grow more than 1.4× to make it 220 px (it would go soft)."""
    pw, ph = size
    x, y, w, h = box
    s = min(B_FACE_H / max(h, 1), 1.4)
    if h * s < 220:
        return None
    ox = round(B_FACE[0] * BANNER_W - (x + w / 2) * s)
    oy = round(B_FACE[1] * BANNER_H - (y + h / 2) * s)
    sw, sh = round(pw * s), round(ph * s)
    rect = (max(0, ox), max(0, oy), min(BANNER_W, ox + sw), min(BANNER_H, oy + sh))
    fill = 1 - (rect[2] - rect[0]) * (rect[3] - rect[1]) / (BANNER_W * BANNER_H)
    return {"scale": s, "xy": (ox, oy), "size": (sw, sh), "rect": rect, "fill": round(fill, 4),
            "face": (x * s + ox, y * s + oy, w * s, h * s)}


def _photo_canvas(photo, pl):
    """What the model paints: the banner plus B_PAD on every side, flat grey, the photo at its place on it."""
    from PIL import Image
    px, py = B_PAD
    canvas = Image.new("RGB", (BANNER_W + 2 * px, BANNER_H + 2 * py), (128, 128, 128))
    with Image.open(photo) as im:
        canvas.paste(im.convert("RGB").resize(pl["size"], Image.LANCZOS), (pl["xy"][0] + px, pl["xy"][1] + py))
    return canvas


class Redrawn(ChannelError):
    """The image model kept the person but painted the photo's room anew (the fit is found, but poor) — painting it
    again doesn't help: Sepp's kitchen, 10-21, fit 0.28–0.79 in 9 paintings of 12 (the other 3 framed him 1.4–1.6×
    closer); Anton's and Marjorie's photos ≥ 0.92 in 9 of 9."""


def _feather(size, rect, px: int):
    """A mask over `size` (w, h): 1 on `rect` (x0, y0, x1, y1), 0 off it, rising over `px` pixels inward from each
    edge of the rect that lies inside the picture (one on the picture's own border stays hard), smoothstep."""
    import numpy as np
    w, h = size
    x0, y0, x1, y1 = rect
    xs, ys = np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)
    fx = ((xs >= x0) & (xs < x1)).astype(np.float32)
    fy = ((ys >= y0) & (ys < y1)).astype(np.float32)
    if x0 > 0:
        fx = np.minimum(fx, np.clip((xs - x0 + 0.5) / px, 0, 1))
    if x1 < w:
        fx = np.minimum(fx, np.clip((x1 - 0.5 - xs) / px, 0, 1))
    if y0 > 0:
        fy = np.minimum(fy, np.clip((ys - y0 + 0.5) / px, 0, 1))
    if y1 < h:
        fy = np.minimum(fy, np.clip((y1 - 0.5 - ys) / px, 0, 1))
    m = np.outer(fy, fx)
    return m * m * (3 - 2 * m)


def _banner_window(c, fh: float, foot, slack: float = 16):
    """Which part of the painting becomes the banner, in canvas units: the face (middle `c`, `fh` tall on the canvas)
    on the R4 target — as tall as on the canvas when the painting has room for it, else the smallest that fits, up
    to 340 (what _place_plate allows a plate; BRIEF §5's banners are 230–290; at 340 the eyes and the chin still sit
    inside the strip anywhere in the band below), its middle within ±80 px across and ±40 px down of the target —
    inside `foot`, what the painting shows (x0, y0, x1, y1), give or take `slack` banner px at its very edge
    (mirrored there). → (face px, canvas units per banner px, window x0, window y0), or None."""
    cx, cy = c
    for face_px in range(round(fh), 341):
        k = fh / face_px
        ww, wh = BANNER_W * k, BANNER_H * k
        x0, y0, x1, y1 = foot[0] - slack * k, foot[1] - slack * k, foot[2] + slack * k, foot[3] + slack * k
        lo_x, hi_x = max(0.609, (cx - (x1 - ww)) / ww), min(0.672, (cx - x0) / ww)
        lo_y, hi_y = max(0.417, (cy - (y1 - wh)) / wh), min(0.473, (cy - y0) / wh)
        if lo_x <= hi_x and lo_y <= hi_y:
            fxr, fyr = min(max(B_FACE[0], lo_x), hi_x), min(max(B_FACE[1], lo_y), hi_y)
            return face_px, k, cx - fxr * ww, cy - fyr * wh
    return None


def _merge_outpaint(painted, photo, canvas, pl):
    """The model's painting under the real photo → (the 2560×1440 picture, the face box on it, the photo's rect on
    it, what was measured). GPT Image 2 keeps the photo but frames the picture its own way — measured 2026-10-21: the
    whole scene up to 1.5× bigger, the person nudged toward the middle —, so the photo is found in the painting (an
    affine fit) and the banner is cut from the painting where the face lands on the R4 target. The real photo goes
    back over its place straight from the file (sharp, never stretched), fading into the painting over B_FEATHER px,
    the painting's colour matched to it. ChannelError when the painting can't be used: another scene, no room for the
    face on the target, grey left, or a visible seam."""
    import cv2
    import numpy as np
    from PIL import Image
    W_, H_ = canvas.size
    px, py = (W_ - BANNER_W) // 2, (H_ - BANNER_H) // 2
    (ox, oy), (sw, sh) = pl["xy"], pl["size"]
    r = (max(0, ox + px), max(0, oy + py), min(W_, ox + px + sw), min(H_, oy + py + sh))
    with Image.open(painted) as im:
        raw = im.convert("RGB")
    got = {"painted": f"{raw.width}×{raw.height}"}
    # 1. the fit canvas → painting (the painting stretched to the canvas's size), coarse to fine, on the photo less
    #    24 px of its edge
    core = np.zeros((H_, W_), np.uint8)
    core[r[1] + 24:r[3] - 24, r[0] + 24:r[2] - 24] = 255
    warp, fit = np.eye(2, 3, dtype=np.float32), 0.0
    for k in (0.125, 0.25):
        size = (round(W_ * k), round(H_ * k))
        ga = np.asarray(canvas.convert("L").resize(size, Image.BOX), np.float32)
        gb = np.asarray(raw.convert("L").resize(size, Image.BOX), np.float32)
        mk = cv2.resize(core, size, interpolation=cv2.INTER_NEAREST)
        wk = warp.copy()
        wk[:, 2] *= k
        try:
            fit, wk = cv2.findTransformECC(ga, gb, wk, cv2.MOTION_AFFINE,
                                           (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), mk, 5)
        except cv2.error:                                    # no fit found at all (moved or zoomed far): again
            raise ChannelError("the painting doesn't keep the photo (no fit)") from None
        warp = wk.copy()
        warp[:, 2] /= k
    sv = np.linalg.svd(warp[:, :2], compute_uv=False)
    got.update(fit=round(float(fit), 3), scale=[round(float(v), 3) for v in sv])
    if fit < 0.8 or sv.max() / sv.min() > 1.08 or not 0.6 <= sv.min() <= sv.max() <= 2.0:
        raise Redrawn(f"the painting doesn't keep the photo (fit {fit:.2f}, scale {sv.min():.2f}–{sv.max():.2f})")
    # 2. where the banner is cut: what the painting shows, on the canvas, and the face on the target inside it
    cs = np.array([[0, 0, 1], [W_, 0, 1], [0, H_, 1], [W_, H_, 1]], np.float32) @ cv2.invertAffineTransform(warp).T
    foot = (max(cs[0, 0], cs[2, 0]), max(cs[0, 1], cs[1, 1]), min(cs[1, 0], cs[3, 0]), min(cs[2, 1], cs[3, 1]))
    fx, fy, fw, fh = pl["face"]
    win = _banner_window((fx + px + fw / 2, fy + py + fh / 2), fh, foot)
    if not win:
        raise ChannelError(f"the painting framed them too close (scale {sv.mean():.2f}): "
                           "no room for the face on the target")
    face_px, kc, wx, wy = win
    got.update(face=face_px, at=[round(float(v)) for v in (wx, wy)])
    # 3. the banner out of the painting: banner px → canvas → painting
    to_canvas = np.array([[kc, 0, wx], [0, kc, wy], [0, 0, 1]], np.float64)
    to_raw = (np.diag([raw.width / W_, raw.height / H_, 1.0]) @ np.vstack([warp, [0, 0, 1]]).astype(np.float64)
              @ to_canvas)
    paint = cv2.warpAffine(np.asarray(raw, np.float32), to_raw[:2], (BANNER_W, BANNER_H),
                           flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
    # 4. their photo at its place on the banner, resized once from the file
    s = (sw / kc, sh / kc)
    at = (round((ox + px - wx) / kc), round((oy + py - wy) / kc))
    with Image.open(photo) as im:
        ph = im.convert("RGB").resize((round(s[0]), round(s[1])), Image.LANCZOS)
    layer = Image.new("RGB", (BANNER_W, BANNER_H))
    layer.paste(ph, at)
    real = np.asarray(layer, np.float32)
    prect = (max(0, at[0]), max(0, at[1]), min(BANNER_W, at[0] + ph.width), min(BANNER_H, at[1] + ph.height))
    # 5. no grey left where the banner needed painting (flat mid-grey, no grain)
    todo = np.ones((BANNER_H, BANNER_W), bool)
    todo[prect[1]:prect[3], prect[0]:prect[2]] = False
    if todo.any():
        lum = paint.mean(axis=2)
        var = cv2.blur(lum * lum, (9, 9)) - cv2.blur(lum, (9, 9)) ** 2
        grey = float(((np.abs(paint - 128).max(axis=2) < 12) & (var < 9) & todo).sum() / todo.sum())
        got["grey"] = round(grey, 3)
        if grey > 0.05:
            raise ChannelError(f"the model left {grey:.0%} of the grey unpainted")
    # 6. the painting's colour matched to the photo's (GPT Image 2 warms and lifts what it redraws)
    inner = np.zeros((BANNER_H, BANNER_W), bool)
    inner[prect[1] + 24:prect[3] - 24, prect[0] + 24:prect[2] - 24] = True
    for c in range(3):
        ma, sa = real[..., c][inner].mean(), real[..., c][inner].std()
        mb, sb = paint[..., c][inner].mean(), paint[..., c][inner].std()
        paint[..., c] = (paint[..., c] - mb) * float(np.clip(sa / max(sb, 1e-3), 0.85, 1.18)) + ma
    paint = paint.clip(0, 255)
    # 7. where the photo fades into the painting, both have to show the same thing
    m = _feather((BANNER_W, BANNER_H), prect, B_FEATHER)
    band = (m > 0.02) & (m < 0.98)
    if band.any():
        diff = np.abs(cv2.GaussianBlur(real, (0, 0), 3) - cv2.GaussianBlur(paint, (0, 0), 3)).mean(axis=2)
        seam = float(diff[band].mean())
        got["seam"] = round(seam, 1)
        if seam > B_SEAM_MAX:
            raise ChannelError(f"the painting doesn't meet the photo (seam {seam:.0f})")
    out = paint * (1 - m[..., None]) + real * m[..., None]
    face = ((fx + px - wx) / kc, (fy + py - wy) / kc, fw / kc, fh / kc)
    return Image.fromarray(out.clip(0, 255).astype("uint8")), face, prect, got


def _banner_photo(cid: str, photo: Path, faceid, say) -> tuple:
    """Recipe R4 from the host's picked photograph: the face put on the target by code, the grey around the photo
    painted by the image model, the real photo laid back over its place → (picture, face box, usd, how), or
    (None, None, usd, why) when it can't be used."""
    from PIL import Image
    found = faceid.faces(str(photo))
    if not found:
        return None, None, 0.0, "no clear face in the photo"
    with Image.open(photo) as im:
        pl = _place_photo(im.size, found[0][1])
    if not pl:
        return None, None, 0.0, "the face in the photo is too small for the banner"
    canvas = _photo_canvas(photo, pl)
    px, py = B_PAD
    if pl["fill"] <= 0:                                     # the photo covers the whole banner: nothing to paint
        return canvas.crop((px, py, px + BANNER_W, py + BANNER_H)), pl["face"], 0.0, "their photo"
    av = folder(cid) / "avatar"
    sent, wide = av / "banner_canvas.jpg", av / "banner_wide.jpg"
    canvas.resize((1920, 1080), Image.LANCZOS).save(sent, "JPEG", quality=92)
    usd, why = 0.0, ""
    try:
        # GPT Image 2 now and then frames the whole picture much closer (1.6× measured) or moves the person: a second
        # painting costs one picture, the plates after it two or three
        for n in (1, 2):
            say(f"painting their place around the photo ({pl['fill']:.0%} of the banner)…" if n == 1
                else f"their photo: {why} — painting it again…")
            painted = av / f"banner_painted{n}.jpg"             # each try kept, to see what the model did
            try:
                drawn = draw(BANNER_OUTPAINT_PROMPT, painted, refs=[sent], aspect="16:9", size=None)
            except Exception as e:                           # noqa: BLE001 - the plates or the name card
                return None, None, usd, f"the painting failed ({str(e)[:80]})"
            usd += drawn["usd"]
            try:
                img, fb, (rx0, ry0, rx1, ry1), got = _merge_outpaint(painted, photo, canvas, pl)
            except Redrawn as e:
                return None, None, usd, str(e)
            except ChannelError as e:
                why = str(e)
                continue
            # the painting adds no one: the biggest face is theirs, where it was put, and the painted part has no
            # face of any size (one inside the photo was in the photo they picked)
            img.save(wide, "JPEG", quality=92)
            faces = faceid.faces(str(wide))
            if faces:
                x, y, w, h = faces[0][1]
                ix = (max(0, min(x + w, fb[0] + fb[2]) - max(x, fb[0]))
                      * max(0, min(y + h, fb[1] + fb[3]) - max(y, fb[1])))
                iou = ix / (w * h + fb[2] * fb[3] - ix)
            if not faces or iou < 0.5:
                why = "their face is not where it was put"
                continue
            if any(f[1][2] * f[1][3] > 0.2 * fb[2] * fb[3]
                   and not (rx0 + B_FEATHER <= f[1][0] + f[1][2] / 2 <= rx1 - B_FEATHER
                            and ry0 + B_FEATHER <= f[1][1] + f[1][3] / 2 <= ry1 - B_FEATHER) for f in faces[1:]):
                why = "the painting added another person"
                continue
            return img, fb, usd, (f"their photo, the place around it painted by {drawn['engine']}"
                                  f"{' (2nd try)' if n > 1 else ''}, face {got['face']} px, seam {got.get('seam')}")
        return None, None, usd, why
    finally:
        sent.unlink(missing_ok=True)


def _banner_type(canvas, face, name: str, tagline: str, kicker: str, kit: dict) -> dict:
    """Scrim + kicker, name, rule and tagline on the calm left side, inside the phone crop and clear of the face.
    Returns what was checked: sizes, contrast, the boxes."""
    import numpy as np
    from PIL import Image, ImageDraw
    x0 = 550
    x1 = int(min(0.52 * BANNER_W, face[0] - 100))
    width = x1 - x0
    if width < 560:
        raise ChannelError("no room for the words beside the face")
    arr = np.asarray(canvas).astype(np.float32)
    zone = arr[B_STRIP[0]:B_STRIP[1], x0:x1]
    mean_l = float(zone.mean()) / 255
    dark = mean_l < 0.6
    text_c, accent_c = kit["dark"] if dark else kit["light"]
    scrim = np.percentile(zone.reshape(-1, 3), 10, axis=0) * 0.55 if dark else np.array(_hex("#F3EBDD"), np.float32)
    caps = kit.get("caps") and len(name) <= 16
    shown = name.upper() if caps else name
    probe = ImageDraw.Draw(canvas)
    kick = kicker.upper() if kicker else ""
    kf = _font_for_cap(kit["kicker"], 34, kick) if kick else None
    track = 34 * 0.15
    # the block fits the 423 px strip: 28 px clear of each edge, room for the last line's descenders (g, y, j)
    MARGIN, NAME_GAP, TAG_GAP, RULE = 28, 0.30, 0.45, (20, 4, 20)

    def layout(cap_, tcap_, kick_):
        nf_ = _font_for_cap(kit["name"], cap_, shown)
        lines_ = _wrap(probe, shown, nf_, width, 2)
        tf_, tl_ = None, []
        if tagline:
            tf_ = _font_for_cap(kit["tag"], tcap_, tagline)
            tl_ = _wrap(probe, tagline, tf_, width, 2) or []
        h_ = (64 if kick_ else 0) + (cap_ * len(lines_) + cap_ * NAME_GAP * (len(lines_) - 1) if lines_ else 1e9) \
            + ((sum(RULE) + tcap_ * len(tl_) + tcap_ * TAG_GAP * (len(tl_) - 1)) if tl_ else 0)
        return nf_, lines_, tf_, tl_, h_ + 0.28 * (tcap_ if tl_ else cap_)
    # the name starts at a 140 px capital and gets smaller in 4 % steps (never under 84 px) until the block fits the
    # strip; then the tagline (never under 44 px); then the kicker goes
    cap, tcap = 140.0, 52.0
    while True:
        nf, lines, tf, tag_lines, total = layout(cap, tcap, kick)
        if lines and (not tagline or tag_lines) and total <= (B_STRIP[1] - B_STRIP[0]) - 2 * MARGIN:
            break
        if cap > 84:
            cap = max(84.0, cap * 0.96)
        elif tagline and tcap > 44:
            tcap = max(44.0, tcap * 0.94)
        elif kick:
            kick = ""
        else:
            raise ChannelError("the name doesn't fit the phone strip")
    gap_name = cap * NAME_GAP
    top = 0.49 * BANNER_H - total / 2
    top = max(B_STRIP[0] + MARGIN, min(top, B_STRIP[1] - MARGIN - total))
    checked = {"name_cap": round(cap), "tag_cap": round(tcap) if tag_lines else 0, "dark": dark}
    for alpha_max in (0.65, 0.75, 0.85):
        img = canvas.copy()
        a = np.clip((0.56 * BANNER_W - np.arange(BANNER_W)) / ((0.56 - 0.20) * BANNER_W), 0, 1) * alpha_max
        a = np.broadcast_to(a[None, :, None], arr.shape)
        out = arr * (1 - a) + scrim[None, None, :] * a
        img = Image.fromarray(out.clip(0, 255).astype("uint8"))
        d = ImageDraw.Draw(img)
        boxes, y = [], top
        if kick:
            _draw_tracked(d, (x0, y - kf.getbbox("H")[1]), kick, kf, accent_c, track)
            boxes.append((x0, y, x0 + _text_w(d, kick, kf, track), y + 34))
            y += 34 + 30
        for ln in lines:
            d.text((x0, y - nf.getbbox("H")[1]), ln, font=nf, fill=text_c)
            boxes.append((x0, y, x0 + d.textlength(ln, font=nf), y + cap))
            y += cap + gap_name
        y -= gap_name
        if tag_lines:
            y += RULE[0]
            d.rectangle([x0, y, x0 + 140, y + RULE[1]], fill=accent_c)
            y += RULE[1] + RULE[2]
            for ln in tag_lines:
                d.text((x0, y - tf.getbbox("H")[1]), ln, font=tf, fill=text_c)
                boxes.append((x0, y, x0 + d.textlength(ln, font=tf), y + tcap))
                y += tcap * (1 + TAG_GAP)
        # contrast of each line against what is under it (the scrimmed picture, before the letters)
        under = np.asarray(Image.fromarray(out.clip(0, 255).astype("uint8")))
        worst = min(_contrast(_hex(text_c), tuple(np.median(under[int(b[1]):int(b[3]) + 1, int(b[0]):int(b[2]) + 1]
                                                           .reshape(-1, 3), axis=0))) for b in boxes)
        checked.update(contrast=round(worst, 2), scrim=alpha_max, boxes=[[round(v) for v in b] for b in boxes])
        if worst >= 4.5:
            break
    fx0, fy0, fw, fh = face
    for b in checked["boxes"]:
        if b[0] < B_SAFE[0] or b[2] > B_SAFE[1] or b[1] < B_STRIP[0] or b[3] + 0.28 * (b[3] - b[1]) > B_STRIP[1]:
            raise ChannelError("the words would leave the phone crop")
        if b[2] > fx0 - 60 and b[1] < fy0 + fh + 60 and b[3] > fy0 - 60:
            raise ChannelError("the words would touch the face")
    checked["image"] = img
    return checked


def _name_card(photo, name: str, tagline: str, kicker: str, kit: dict):
    """Recipe R3: a round portrait left and the name on one flat colour (taken from the photo, darkened)."""
    import numpy as np
    from PIL import Image, ImageDraw
    im = Image.open(photo).convert("RGB")
    tone = np.percentile(np.asarray(im.resize((64, 36))).reshape(-1, 3), 15, axis=0) * 0.6
    field = tuple(int(v) for v in tone) if tone.mean() > 18 else _hex(kit["field"])
    canvas = Image.new("RGB", (BANNER_W, BANNER_H), field)
    tmp = Path(str(photo) + ".card.jpg")
    _profile_picture(Path(photo), tmp)
    face = Image.open(tmp).convert("RGB").resize((390, 390), Image.LANCZOS)
    tmp.unlink(missing_ok=True)
    ring = Image.new("L", (410, 410), 0)
    ImageDraw.Draw(ring).ellipse([0, 0, 409, 409], fill=255)
    mask = Image.new("L", (390, 390), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, 389, 389], fill=255)
    cx, cy = int(0.30 * BANNER_W), BANNER_H // 2
    canvas.paste(Image.new("RGB", (410, 410), (250, 247, 240)), (cx - 205, cy - 205), ring)
    canvas.paste(face, (cx - 195, cy - 195), mask)
    # the words right of the portrait, as if the portrait were the face of R4 mirrored
    d = ImageDraw.Draw(canvas)
    x0, x1 = cx + 205 + 90, int(0.79 * BANNER_W)
    text_c, accent_c = kit["dark"]
    shown = name.upper() if kit.get("caps") and len(name) <= 16 else name
    # the whole block fits the 423 px strip that desktops and phones show, 28 px clear of each edge (2026-10-21: a
    # two-line "Meister Gruber repariert" over a two-line tagline ran 59 px past it and a phone cut the name's top off):
    # the name from a 120 px capital down to 84, then the tagline from 52 down to 40, then the kicker goes
    room = (B_STRIP[1] - B_STRIP[0]) - 2 * 28
    cap, tcap = 120.0, 52.0
    kick = kicker.upper() if kicker else ""
    tag = tagline
    while True:
        nf = _font_for_cap(kit["name"], cap, shown)
        most = 2 if cap > 72 else 3                   # a long name gets a third line once it is small
        lines = _wrap(d, shown, nf, x1 - x0, most) or [shown]
        tf = _font_for_cap(kit["tag"], tcap, tag) if tag else None
        tl = (_wrap(d, tag, tf, x1 - x0, 2) or [tag]) if tag else []
        total = (64 if kick else 0) + cap * len(lines) + cap * 0.42 * (len(lines) - 1) \
            + ((60 + tcap * len(tl) + tcap * 0.55 * (len(tl) - 1)) if tl else 0)
        fits = _wrap(d, shown, nf, x1 - x0, most) is not None
        if total <= room and fits:
            break
        if cap > 84:
            cap = max(84.0, cap * 0.96)
        elif tl and tcap > 40:
            tcap = max(40.0, tcap * 0.94)
        elif kick:
            kick = ""
        elif not fits and cap > 60:          # a very long name: smaller, never past the edge
            cap = max(60.0, cap * 0.96)
        elif tag:                            # still too tall: the name stays, the tagline goes
            tag = ""
        else:
            break
    kf = _font_for_cap(kit["kicker"], 34, kick) if kick else None
    y = BANNER_H / 2 - total / 2
    if kick:
        _draw_tracked(d, (x0, y - kf.getbbox("H")[1]), kick, kf, accent_c, 34 * 0.15)
        y += 64
    for ln in lines:
        d.text((x0, y - nf.getbbox("H")[1]), ln, font=nf, fill=text_c)
        y += cap * 1.42
    y -= cap * 0.42
    if tl:
        y += 28
        d.rectangle([x0, y, x0 + 140, y + 4], fill=accent_c)
        y += 32
        for ln in tl:
            d.text((x0, y - tf.getbbox("H")[1]), ln, font=tf, fill=text_c)
            y += tcap * 1.55
    return canvas


def _banner_save(img, dest: Path) -> None:
    """banner.jpg (2560×1440, under 6 MB) and what desktop and phones show of it."""
    q = 90
    while True:
        img.save(dest, "JPEG", quality=q, optimize=True)
        if dest.stat().st_size <= 6_000_000 or q <= 70:
            break
        q -= 5
    img.crop((0, B_STRIP[0], BANNER_W, B_STRIP[1])).save(dest.with_name("banner_desktop.jpg"), "JPEG", quality=88)
    img.crop((B_SAFE[0], B_STRIP[0], B_SAFE[1], B_STRIP[1])).save(dest.with_name("banner_phone.jpg"), "JPEG", quality=88)


def _banner_slots(ch: dict) -> dict:
    p = (ch.get("persona") or {}).get("data") or {}
    lib = (_sources(ch) or [({}, None)])[0][0].get("library") or {}
    niche = ((ch.get("topic") or {}).get("topic") or lib.get("niche") or ch.get("idea") or "")[:300]
    prompt = (BANNER_SLOTS_PROMPT.replace("[CHANNEL]", name_of(ch)).replace("[NICHE]", niche)
              .replace("[HOST]", f"{p.get('host_name')}, {p.get('age') or ''}, {p.get('one_line') or ''}")
              .replace("[SETTING]", str(p.get("setting") or "their home")).replace("[TARGET]", _target_block(ch)))
    try:
        got = ask_json(prompt, max_tokens=1200, lang=ch.get("language") or "")
    except ChannelError:
        got = {}
    return {"calm_side": str(got.get("calm_side") or "a plain wall of the same room")[:160],
            "top_band": str(got.get("top_band") or "the upper part of the same room")[:160],
            "bottom_band": str(got.get("bottom_band") or "a table in the same room")[:160],
            "props": str(got.get("props") or "a few objects from the room")[:160],
            "light": str(got.get("light") or "soft daylight from the right")[:120],
            "kit": got.get("kit") if got.get("kit") in BANNER_KITS else "heritage",
            "kicker": re.sub(r"\s+", " ", str(got.get("kicker") or "")).strip()[:28]}


def banner(cid: str, say=print) -> None:
    """The channel banner → avatar/banner.jpg + banner_desktop.jpg + banner_phone.jpg: recipe R4 from the host's own
    photo (the place around it painted), else R4 from new plates, else R3."""
    ch = load(cid)
    av = ch.get("avatar") or {}
    p = (ch.get("persona") or {}).get("data") or {}
    if not av.get("photo"):
        raise ChannelError("Pick the host's photograph first.")
    photo = folder(cid) / av["photo"]
    dest = folder(cid) / "avatar" / "banner.jpg"
    say("planning the banner…")
    slots = _banner_slots(ch)
    kit = BANNER_KITS[slots["kit"]]
    name, tagline = name_of(ch), re.sub(r"\s+", " ", str(p.get("tagline") or "")).strip()
    kicker = slots["kicker"] if slots["kicker"] and _fold(slots["kicker"]) not in _fold(name) else ""
    usd, made, how = 0.0, None, ""
    pictures = any(_env(k) for k in ("KIE_API_KEY", "WAVESPEED_API_KEY", "ALGROW_API_KEY", "SIRAY_API_KEY"))
    faceid, fid, same_min = None, False, 0.0
    if pictures:
        try:
            import faceid
            fid, same_min = faceid.available(), faceid.SAME
        except Exception:                                    # noqa: BLE001
            faceid, fid = None, False
    if pictures and fid:
        # 1. their own photo, the face put on the target by code and the place around it painted: one picture, and
        #    the face is always where the phone shows it, at the photo's own sharpness
        img, face, paid, why = _banner_photo(cid, photo, faceid, say)
        usd += paid
        if img is None:
            say(f"their photo: {why} — drawing new plates")
        else:
            try:
                done = _banner_type(img, face, name, tagline, kicker, kit)
                made, how = done["image"], f"R4 host in their world ({why}; contrast {done['contrast']})"
            except ChannelError as e:
                say(f"their photo: {e} — drawing new plates")
    if made is None and pictures:
        # 2. a new wide picture of them drawn by the model, then placed by code (two at once, then one zoom-out)
        say("drawing the host in their world, wide (two tries at once)…")
        prompt = BANNER_PLATE_PROMPT.format(**{k: slots[k] for k in ("calm_side", "top_band", "bottom_band", "props", "light")})
        plates = [folder(cid) / "avatar" / f"banner_plate{i}.jpg" for i in (1, 2)]

        def one(pth):
            try:
                return draw(prompt, pth, refs=[photo], aspect="16:9", size=None)
            except Exception as e:                           # noqa: BLE001 - the other plate or the name card
                say(f"a plate failed ({str(e)[:80]})")
                return None
        with ThreadPoolExecutor(max_workers=2) as ex:
            got = list(ex.map(one, plates))
        usd += sum(g["usd"] for g in got if g)
        best = None
        from PIL import Image
        zoomable = []

        def judge(pth, label):
            faces = faceid.faces(str(pth)) if fid else []
            if not faces:
                say(f"{label}: no clear face")
                return None
            same = faceid.score(str(photo), str(pth)) if fid else 1.0
            if same < same_min:
                say(f"{label} drew another person (likeness {same:.2f}) — not used")
                return None
            placed = _place_plate(Image.open(pth).convert("RGB"), faces[0][1])
            if not placed:
                say(f"{label}: the face is too big or too far right for the phone crop")
                zoomable.append((same, pth))
                return None
            return same, placed
        cands = [(pth, judge(pth, f"plate {i}")) for i, (pth, g) in enumerate(zip(plates, got), 1) if g and pth.exists()]
        if not any(c for _, c in cands) and zoomable:
            say("zooming the best plate out…")
            src_z = max(zoomable)[1]
            zp = folder(cid) / "avatar" / "banner_plate_zoom.jpg"
            try:
                usd += draw(BANNER_ZOOM_PROMPT, zp, refs=[src_z], aspect="16:9", size=None)["usd"]
                cands.append((zp, judge(zp, "the zoomed plate")))
            except Exception as e:                           # noqa: BLE001
                say(f"the zoom failed ({str(e)[:80]})")
        for pth, c in cands:
            if not c:
                continue
            same, placed = c
            try:
                done = _banner_type(placed[0], placed[1], name, tagline, kicker, kit)
            except ChannelError as e:
                say(f"one plate: {e} — not used")
                continue
            rank = same + done["contrast"] / 10
            if not best or rank > best[0]:
                best = (rank, done, same)
        if best:
            made, how = best[1]["image"], f"R4 host in their world (likeness {best[2]:.2f}, contrast {best[1]['contrast']})"
    if made is None:
        say("making the name-card banner…")
        made, how = _name_card(photo, name, tagline, kicker, kit), "R3 name card"
    _banner_save(made, dest)

    def put(x):
        a = x.setdefault("avatar", {})
        a.update(banner="avatar/banner.jpg", banner_phone="avatar/banner_phone.jpg",
                 banner_desktop="avatar/banner_desktop.jpg", banner_how=how, banner_at=time.time())
        if usd:
            add_cost(x, "banner", usd)
    update(cid, put)
    say(f"done — {how}")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# STYLE — what their videos look like → ours, in plain words; approved → styles/ch-<name>.json
# ══════════════════════════════════════════════════════════════════════════════════════════════════
FONTS = {"Oswald": "'Oswald', Impact, sans-serif", "Montserrat": "'Montserrat', 'Inter', sans-serif",
         "Bebas Neue": "'Bebas Neue', Impact, sans-serif", "Anton": "'Anton', Impact, sans-serif",
         "Playfair Display": "'Playfair Display', Georgia, serif", "Lora": "'Lora', Georgia, serif",
         "Roboto Slab": "'Roboto Slab', Georgia, serif", "Barlow Condensed": "'Barlow Condensed', 'Oswald', sans-serif",
         "Poppins": "'Poppins', 'Inter', sans-serif", "Archivo Black": "'Archivo Black', Impact, sans-serif"}

WATCH_PROMPT = """Watch this YouTube video's opening and describe HOW it is made — the technique only, never its words.
Return ONE JSON object:
{"presenter": "how much of the time the host is on screen and how they are framed",
 "broll": "what fills the screen when the host is not on it (real footage, AI pictures, close-ups, stock …)",
 "graphics": "text on screen, lists, arrows, labels, maps, charts — what and how often",
 "animation_3d": "any 3D animation or game-like renders: what they show (or 'none')",
 "captions": "subtitles or none", "music": "music and sound effects", "pace": "average shot length, cuts per minute",
 "signature": ["3-5 things a viewer would recognise this channel by"]}"""

STYLE_PROMPT = """You are the art director of a new AI-avatar YouTube channel. Study how the SOURCE channel's videos look
(its thumbnails are attached; the notes below describe its videos), then design OUR channel's look so it keeps what
works — and is our own.

[SOURCE]
[IDEA]

WHAT A VIDEO MODEL SAW IN THEIR TOP VIDEO (may be empty): [WATCHED]

[TARGET]
[PERSONA]

[NOTE]

WHAT FRONTIER CAN MAKE (the only building blocks you may use):
- the AI host on camera (HeyGen), a share of every minute (presenter_per_min: seconds of host per minute, 8-30), from
  several camera set-ups of the same room;
- real footage from YouTube (youtube), stock footage (stock), photorealistic AI pictures in the host's world (ai_images),
  depth/photo effects on stills (photofx), hand-made motion graphics: lists, labels, arrows, numbered chapters (graphics);
- 3D scenes rebuilt in real time — places, objects, faceless figures, a ball's flight, a swing path (threed) — only when
  their videos really use 3D or an animation that 3D would carry; it needs a graphics card and makes renders slower;
- maps (maps) when places matter; a music bed and sound effects (always).
Fonts you may pick: [FONTS]

Return ONE JSON object (user-facing text in English, short — creators skim it):
{"their_look": {"summary": "2 sentences: what their videos look like", "presenter": "…", "broll": "…",
                "graphics": "…", "animation_3d": "none | what", "thumbnails": "…", "pace": "…"},
 "proposal": {"name": "2-3 word name for our look", "pitch": "max 60 words to the creator: what OUR videos will look like",
   "points": ["5-7 bullets, max 14 words each: what every video will have"],
   "presenter_per_min": 18, "youtube": true, "stock": false, "ai_images": true, "photofx": true, "maps": false,
   "threed": false, "threed_why": "", "threed_ideas": ["0-4 3D scenes we would build, if threed"],
   "palette": ["#hex", "#hex", "#hex", "#hex"], "title_font": "one of the fonts",
   "stills": "max 30 words: what the AI pictures show, in the host's world",
   "thumbnail": "max 40 words: our thumbnail recipe, from theirs, with our host",
   "music": "max 8 words: music mood", "differs": "max 25 words: what we do differently from them"}}"""


def style(cid: str, note: str = "", say=print) -> None:
    ch = load(cid)
    srcs = _sources(ch)
    if not srcs:
        raise ChannelError("Read the source channel first (step 1).")
    watched = ""
    src, base = srcs[0]
    top = (src.get("popular") or [None])[0]
    if top and (_env("GEMINI_API_KEY") or _env("OPENLUX_API_KEY")):
        say("a video model is watching their most popular video…")
        try:
            import reflearn
            got = reflearn._gemini_watch(f"https://www.youtube.com/watch?v={top}", WATCH_PROMPT, (0, 150),
                                         deadline=time.time() + 240)
            watched = (got[0] if isinstance(got, tuple) else str(got))[:3000]
        except Exception as e:                               # noqa: BLE001 - thumbnails and notes still decide
            say(f"the video model could not watch it ({str(e)[:80]}) — thumbnails and notes decide")
    thumbs = [base / "thumbs" / f"{v}.jpg" for v in (src.get("popular") or [])[:6]]
    thumbs = [t for t in thumbs if t.exists()]
    say("Claude is designing the style…")
    prompt = _named(STYLE_PROMPT.replace("[SOURCE]", _source_block(ch)).replace("[IDEA]", _idea_block(ch))
                    .replace("[WATCHED]", watched or "(nothing)")
                    .replace("[TARGET]", _target_block(ch)).replace("[PERSONA]", _persona_block(ch))
                    .replace("[FONTS]", ", ".join(FONTS))
                    .replace("[NOTE]", f"THE CREATOR ASKS: {note.strip()[:600]}" if note.strip() else ""), ch)
    got = ask_json(prompt, max_tokens=6000, images=thumbs or None, lang=ch["language"])
    prop = got.get("proposal") or {}
    if not prop.get("pitch"):
        raise ChannelError("No style came back — run it again.")
    prop["presenter_per_min"] = max(8, min(30, int(float(prop.get("presenter_per_min") or 18))))
    prop["palette"] = [c for c in prop.get("palette") or [] if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c))][:4]
    if prop.get("title_font") not in FONTS:
        prop["title_font"] = "Oswald"

    def put(x):
        s = x.setdefault("style", {})
        s.update(their_look=got.get("their_look") or {}, proposal=prop, watched=bool(watched), designed=time.time())
    update(cid, put)
    say(f"done — “{prop.get('name')}”")


def gpu_ok() -> bool:
    try:
        import features
        caps = features.capabilities() or {}
        return bool(((caps.get("features") or {}).get("threed") or {}).get("ok"))
    except Exception:                                        # noqa: BLE001
        return False


OUTLINE_T = """You are the writer for the YouTube channel "{channel}".

TITLE: [INSERT TITLE HERE]
LENGTH: [INSERT LENGTH — e.g., 15 minutes, 20 minutes, 25 minutes]

{host}

THE CHANNEL'S FORMAT (modelled on a channel that already works in another language): {format}

{craft}

Plan the video in plain prose: an opening, five to seven numbered parts (each one thing the viewer will use), and a
close. The opening is {first} on camera making the promise of the title in the first sentences — no greeting, no
channel name. Every part names real, specific things (amounts, temperatures, tools, places, years) and is honest
about what is not known. The close pays the title off and points to the next video."""

SCRIPT_T = """Write the complete narration from the plan below, in the voice of the channel's host.

THE PLAN:
[INSERT OUTLINE HERE]

{host}

HOW THE HOST SOUNDS: {tone}. Short sentences, one person talking to one viewer; the catchphrases may come back, never
more than once each: {catch}.

{craft}

Rules: the first sentences are spoken to camera — the promise and why it matters. Never invent a study, a statistic or a
quote. The host is a fictional character: in character they may tell their own small stories, but never claim a real
person's credentials. Write only the spoken words — no headings, no stage directions."""


# WORKSHOP's stills photographer, with this channel's host in place of its tradesman ("older dark-skinned working
# hands" in a cooking grandmother's video would be a stranger's hands)
SCENE_T = """You are the stills photographer on the channel "{channel}", where {host} talks to camera about {niche}.

CHANNEL: [INSERT CHANNEL HERE]

Below is the full spoken SCRIPT. Design [INSERT COUNT HERE] photographs that carry this video.

THE ONE RULE ABOUT PEOPLE: the host is the only person this channel has. A scene either shows {them_up} — and then it
is {them} and nobody else — or it shows no face at all: the thing itself, a pair of hands at work, the place. Never
another person, never a crowd, never a stranger. A second person in a one-host channel reads as stock footage.

THE SECOND RULE: each category below may be used AT MOST ONCE per ten scenes. Work through the script in order and take
the category that has gone longest unused.

 1. THE THING ITSELF, CLOSE — the object, the dish, the surface, filling the frame.
 2. THE PLACE, WIDE — the host's place, lit by whatever light it really has, empty of people.
 3. HANDS AT WORK — one pair of hands mid-action, no face.
 4. THE TOOL — the implement of this subject where it lives.
 5. THE MISTAKE — the wrong version, photographed plainly.
 6. THE RIGHT RESULT — the same thing done properly, undramatic and believable.
 7. THE DETAIL NOBODY PHOTOGRAPHS — the seam, the drip, the scuff, the worn edge.
 8. THE MEASURE — the dial, the gauge, the clock, read at the moment it matters (no readable digits).
 9. THE MATERIAL BEFORE IT IS USED — raw, stacked, waiting.
10. WHAT IT IS FOR — the finished thing where it will be used, nobody in frame.

THIS CHANNEL'S PICTURES: {stills}

REAL PHOTOGRAPHS
- Each prompt describes ONE frame of a real home video the host filmed in {their} own place — what is in frame, how
  close the phone is, whose hands are working (only the host's: {hands}), what clutter sits at the edges, and the
  light the place really has. Never name a lens, a focal length, 'macro', 'cinematic' or 'bokeh'.
- Never put an object in a picture for its colour: no colour-coded props, no palette.

ALSO
- Each scene illustrates a MOMENT the narrator actually reaches, in the script's order.
- No text, letters, numbers, labels or packaging writing anywhere in frame.
- A real lived-in place: worn handles, everyday clutter. Never a showroom, a studio or a stock photo.
- Vary the distance — wide, middle, close.

Return ONLY a JSON array of [INSERT COUNT HERE] objects:

  {{"text": "<the line of narration this scene belongs to>",
   "prompt": "<a complete image-generation prompt>"}}

SCRIPT:
[INSERT SCRIPT HERE]"""


def _is_food(lib: dict, ch: dict) -> bool:
    hay = _fold(" ".join([str(lib.get("niche") or ""), " ".join(lib.get("tags") or []), ch.get("idea") or ""]))
    return any(w in hay for w in ("cook", "recipe", "food", "kitchen", "bak", "meal", "dinner", "supper", "grill", "bbq"))


def scene_prompt(channel: str, p: dict, prop: dict, lib: dict) -> str:
    woman = p.get("gender") == "woman"
    age = p.get("age") or ""
    hands = f"the hands of a {age}-year-old {'woman' if woman else 'man'}".replace("a -year-old", "an") + \
            (f" — {p['look'][:160]}" if p.get("look") else "")
    return SCENE_T.format(channel=channel, host=f"{p.get('host_name') or 'the host'} ({p.get('one_line') or ''})".replace(" ()", ""),
                          niche=lib.get("niche") or "what the channel teaches", them_up="HER" if woman else "HIM",
                          them="her" if woman else "him", their="her" if woman else "his", hands=hands,
                          stills=str(prop.get("stills") or "the host's own place, tools and results, as they really are")[:400])


def _style_name(ch: dict) -> str:
    st = ch.get("style") or {}
    if st.get("name"):
        return st["name"]
    base = "ch-" + _slug(name_of(ch), 30)
    name, k = base, 2
    while (STYLE_DIR / f"{name}.json").exists() and (_read_json(STYLE_DIR / f"{name}.json", {}) or {}).get(
            "channel_launcher", {}).get("channel") != ch["id"]:
        name, k = f"{base}-{k}", k + 1
    return name


def build_style(ch: dict) -> dict:
    """The channel's style file: WORKSHOP's presenter engine, with this channel's host, voice, language, look and
    writing. Pure — channels_api writes it and reloads the styles."""
    base = _read_json(STYLE_DIR / "workshop.json")
    if not isinstance(base, dict):
        raise ChannelError("styles/workshop.json is missing — Frontier's AI-avatar engine is needed for a channel.")
    p = (ch.get("persona") or {}).get("data") or {}
    prop = ((ch.get("style") or {}).get("proposal")) or {}
    av = ch.get("avatar") or {}
    lib = ((ch.get("source") or {}).get("library")) or {}
    craft = ((ch.get("craft") or {}).get("text") or "").strip()
    st = copy.deepcopy(base)
    name = _style_name(ch)
    channel = name_of(ch)
    st.update(name=name, order=950, label=channel, builtin=False,
              tagline=str(p.get("one_line") or prop.get("name") or "")[:120],
              description=str(prop.get("pitch") or "")[:900],
              points=[str(x)[:160] for x in prop.get("points") or []][:8] or base.get("points"),
              language=ch["language"], script_craft=base.get("script_craft", "story"),
              cost=base.get("cost"), stock_queries=[])
    st.pop("hidden", None)
    host = (f"THE HOST: {p.get('host_name')}, {p.get('age') or ''} — {p.get('origin') or ''}. "
            f"{p.get('backstory') or ''}").strip()
    first = p.get("host_name") or "the host"
    craft_block = ("THE CHANNEL'S SCRIPT CRAFT (learned from the original channel's own videos — follow it):\n" + craft) if craft else ""
    st["prompts"] = {
        "outline": OUTLINE_T.format(channel=channel, host=host, format=lib.get("format") or prop.get("pitch") or "",
                                    craft=craft_block, first=first),
        "script": SCRIPT_T.format(host=host, tone=p.get("tone") or "warm, plain, certain",
                                  catch=" / ".join(p.get("catchphrases") or []) or "(none)", craft=craft_block)}
    # the voice: the picked one (voice_picks.json lays it over this block), the host's sex either way
    v = dict(st.get("voice") or {})
    v["gender"] = "female" if p.get("gender") == "woman" else "male"
    pick = ch.get("voice") or {}
    if pick.get("voice_id") and pick.get("provider") in ("ai33", "ai84", "algrow", "wavespeed", "elevenlabs"):
        v.update(provider=pick["provider"], voice_id=pick["voice_id"], voice_name=pick.get("name") or pick["voice_id"])
    v["note"] = f"{first}'s voice ({p.get('voice') or ''})"[:300]
    st["voice"] = v
    # the switches
    feats = copy.deepcopy(st.get("features") or {})
    on = set(feats.get("on") or [])
    offered = list(feats.get("offered") or [])
    for key, want in (("youtube", prop.get("youtube", True)), ("stock", prop.get("stock", False)),
                      ("ai_images", prop.get("ai_images", True)), ("depth", prop.get("photofx", True)),
                      ("maps", prop.get("maps", False))):
        if want:
            on.add(key)
            if key not in offered:
                offered.append(key)
        else:
            on.discard(key)
    if prop.get("threed") and gpu_ok():
        on.add("threed")
        if "threed" not in offered:
            offered.append("threed")
    on.add("avatar")
    feats["on"] = [k for k in offered if k in on] + [k for k in on if k not in offered]
    feats["offered"] = offered
    st["features"] = feats
    look = st.setdefault("look", {})
    if prop.get("palette"):
        pal = list(prop["palette"]) + list(look.get("accent") or [])[len(prop["palette"]):]
        look["accent"] = pal[:4]
        look["warn"] = pal[0]
    if prop.get("title_font") in FONTS:
        look["title_font"] = FONTS[prop["title_font"]]
    a = dict(look.get("avatar") or {})
    a["per_min"] = int(prop.get("presenter_per_min") or a.get("per_min") or 18)
    # Speed (Robin 2026-10-14: "2.5 hours for a 13-minute video is too much — under an hour"): the same share of the host
    # in fewer, longer appearances — ~12 HeyGen clips instead of ~20 for 13 minutes, each a wait in HeyGen's queue
    a["window_s"] = 18
    if av.get("library_id"):
        a["id"] = av["library_id"]
        a["seconds"] = 14.0
    # step 3's HeyGen engine (set_heygen_engine, Robin 2026-10-23); none = Models & Keys → Presenter → HeyGen engine
    if av.get("heygen_engine") in ("iii", "iv"):
        a["heygen_engine"] = av["heygen_engine"]
    else:
        a.pop("heygen_engine", None)
    look["avatar"] = a
    # ...and far fewer YouTube searches: WORKSHOP searches every 20 s of narration (151 needs, 448 cuts and an
    # hour of judging for the 13-minute sample); on a host-led channel the host and the AI pictures of the host's
    # world carry most of the picture, so one search a minute, two videos watched each, no second search
    look["youtube"] = dict(look.get("youtube") or {}, window_s=60, hook_s=30, hook_window_s=30, candidates=2,
                           second_search=False)
    # the depth pop only on a person or an animal big in the frame, and rarer (Robin 2026-10-14: "only on photos of
    # a dog or a person — sometimes it doesn't fit at all"); WORKSHOP's own "any" lifted rooms and objects too
    look["photofx"] = dict(look.get("photofx") or {}, depth_subjects="living", depth_every=4)
    look["scene_prompt"] = scene_prompt(channel, p, prop, lib)
    if not _is_food(lib, ch) and isinstance(look.get("still_suffix"), str):
        look["still_suffix"] = look["still_suffix"].replace(
            " Food as it really looks while cooking: uneven slices, opaque white fat, crumbs, spills.", "")
    st["thumbnail"] = {"brief": " ".join(x for x in [str(prop.get("thumbnail") or lib.get("thumbnail_style") or ""),
                                                      f"The host: {p.get('look') or ''}"] if x)[:900],
                       "accent": (prop.get("palette") or [((base.get("thumbnail") or {}).get("accent") or "#B3301F")])[0]}
    sound = look.get("sound") or {}
    if prop.get("music") and isinstance(sound.get("epidemic"), dict):
        mus = dict(sound["epidemic"].get("music") or {})
        mus[""] = str(prop["music"])[:80]
        sound["epidemic"]["music"] = mus
    st["channel_launcher"] = {"channel": ch["id"], "made": time.strftime("%Y-%m-%d %H:%M"),
                              "source": (ch.get("source") or {}).get("url") or "", "base": "workshop",
                              "threed_asked": bool(prop.get("threed")), "threed_used": "threed" in on}
    return st


_STYLE_LOCK = threading.Lock()


def write_style(cid: str) -> str:
    """Approve: write styles/<name>.json (atomic) and remember its name."""
    ch = load(cid)
    if not ((ch.get("style") or {}).get("proposal")):
        raise ChannelError("Design the style first.")
    if not ((ch.get("persona") or {}).get("data")):
        raise ChannelError("Pick the host first (step 2).")
    with _STYLE_LOCK:                   # the build's steps can rewrite it at the same time (one tmp name per process)
        st = build_style(load(cid))
        _write_json(STYLE_DIR / f"{st['name']}.json", st)

        def put(x):
            x.setdefault("style", {}).update(name=st["name"], approved=time.time())
        update(cid, put)
    pick = ch.get("voice") or {}
    if pick.get("voice_id") and pick.get("provider"):
        _voice_pick(st["name"], pick)
    return st["name"]


def _sync_style(cid: str) -> None:
    """A change to the host, the photo, the voice or the writing reaches an approved style at once."""
    try:
        ch = load(cid)
        if (ch.get("style") or {}).get("name") and (ch.get("style") or {}).get("approved"):
            write_style(cid)
            reload_styles()
    except Exception as e:                                   # noqa: BLE001 - the step itself already succeeded
        log(f"channel {cid}: style not refreshed ({str(e)[:120]})")


def reload_styles() -> None:
    try:
        import styles
        import make_video
        import motion
        styles.load_all()
        styles.apply_to_engine(make_video, motion)
    except Exception as e:                                   # noqa: BLE001
        log(f"styles not reloaded: {str(e)[:120]}")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# VOICE
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def voice_options(cid: str) -> dict:
    """Voices in the channel's language that fit the host's sex, from every voice service with a key."""
    ch = load(cid)
    p = (ch.get("persona") or {}).get("data") or {}
    import voices
    have = voices.available()
    code = LANGS[ch["language"]][0]
    gender = "female" if p.get("gender") == "woman" else "male" if p.get("gender") == "man" else ""
    out, errors = [], []
    for prov in ("elevenlabs", "ai84", "ai33", "algrow"):
        if not have.get(prov):
            continue
        try:
            d = voices.library(prov, "", "", gender, code, 1)
            for v in (d.get("voices") or [])[:14]:
                if v.get("preview"):
                    out.append({**v, "provider": prov, "provider_label": voices.PROVIDERS[prov]["label"]})
        except Exception as e:                               # noqa: BLE001
            errors.append(f"{voices.PROVIDERS[prov]['label']}: {str(e)[:100]}")
        if len(out) >= 24:
            break
    try:
        old = int(p.get("age") or 0) >= 55
    except (TypeError, ValueError):
        old = False
    seen, rows = set(), []
    for v in out:                                      # ai33's "elevenlabs_<id>" is the same voice as ElevenLabs' <id>
        base = re.sub(r"^elevenlabs_", "", str(v.get("id") or ""))
        if base in seen:
            continue
        seen.add(base)
        rows.append(v)
    bad = ("monster", "demon", "villain", "creature", "robot", "horror", "evil", "menacing", "cartoon", "child", "kid",
           "anime", "whisper", "asmr", "game character", "wizard", "pirate", "goblin", "orc", "alien", "zombie")

    def score(v):
        txt = _fold(f"{v.get('name')} {v.get('age')} {v.get('description')} {' '.join(v.get('tags') or [])}")
        sc = 0.0
        lang = _fold(v.get("language") or "")
        if lang == code:
            sc += 6
        elif lang and lang != code:
            sc -= 4
        if any(w in txt for w in bad):
            sc -= 12
        age = _fold(v.get("age") or "")                # ElevenLabs: "young", "middle aged", "old"
        if old:
            if age == "old" or any(w in txt for w in ("elderly", "grandpa", "grandfather", "grandma", "grandmother",
                                                      "senior", "old man", "old woman")):
                sc += 4
            elif "middle" in age:
                sc += 1
            elif "young" in age:
                sc -= 3
        elif "young" in age or "middle" in age:
            sc += 2
        elif age == "old":
            sc -= 1
        if any(w in txt for w in ("warm", "narrat", "story", "calm", "friendly", "gentle", "conversational", "kind")):
            sc += 1
        return sc
    rows.sort(key=lambda v: -score(v))
    clean = [v for v in rows if not any(w in _fold(f"{v.get('name')} {v.get('description')}") for w in bad)]
    rows = clean if len(clean) >= 4 else rows                 # a monster or a cartoon never narrates a channel
    native = [v for v in rows if _fold(v.get("language") or "") == code]
    for v in rows:
        v["native"] = _fold(v.get("language") or "") == code
    out = (native + [v for v in rows if not v["native"]])[:24] if native else rows[:24]
    return {"voices": out[:24], "picked": ch.get("voice") or {}, "language": ch["language"], "gender": gender,
            "errors": errors, "providers": {k: voices.PROVIDERS[k]["label"] for k, ok in have.items() if ok}}


def _voice_pick(style_name: str, pick: dict) -> None:
    try:
        import voices
        voices.set_pick(style_name, pick["provider"], pick["voice_id"], pick.get("name") or "", pick.get("gender") or "")
    except Exception as e:                                   # noqa: BLE001
        log(f"voice pick not kept for {style_name}: {str(e)[:120]}")


def pick_voice(cid: str, provider: str, voice_id: str, name: str = "", gender: str = "", preview: str = "") -> dict:
    if provider not in ("elevenlabs", "ai33", "ai84", "algrow", "wavespeed") or not re.fullmatch(r"[\w.\- ]{1,100}", voice_id or ""):
        raise ChannelError("Pick one of the voices.")

    def put(x):
        x["voice"] = {"provider": provider, "voice_id": voice_id, "name": str(name or voice_id)[:90],
                      "gender": gender if gender in ("male", "female") else "", "preview": str(preview or "")[:500],
                      "at": time.time()}
    ch = update(cid, put)
    if (ch.get("style") or {}).get("name"):
        _voice_pick(ch["style"]["name"], ch["voice"])
        _sync_style(cid)
    return ch


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# CRAFT — how they write
# ══════════════════════════════════════════════════════════════════════════════════════════════════
# The script engine (Robin 2026-10-14: "learn from the scripts of successful videos in the library, so you have an engine
# inside, and then adapt it for each channel"): channels_engine/ holds what the full transcripts of the strongest
# AI-avatar channels in the avatarchannels.com library have in common, and what the failing ones do instead —
# SCRIPT_ENGINE.md (the craft) and formats.json (the proven video formats with their beat skeletons). Every channel's
# Writing step starts from it and specialises it; the plan picks a format for each video.
ENGINE_DIR = HERE / "channels_engine"
_ENGINE: dict = {"at": 0.0}


def engine() -> dict:
    """{"craft": the engine's text, "formats": [{id, name, title_patterns, skeleton, …}]} — empty when not there."""
    md, fj = ENGINE_DIR / "SCRIPT_ENGINE.md", ENGINE_DIR / "formats.json"
    at = max((f.stat().st_mtime for f in (md, fj) if f.exists()), default=0.0)
    if at != _ENGINE["at"]:
        fm = _read_json(fj, {}) or {}
        _ENGINE.update(at=at, craft=md.read_text(encoding="utf-8") if md.exists() else "",
                       formats=[f for f in (fm.get("formats") if isinstance(fm, dict) else fm) or [] if isinstance(f, dict)])
    return {"craft": _ENGINE.get("craft") or "", "formats": _ENGINE.get("formats") or []}


def _engine_block(chars: int = 14000) -> str:
    e = engine()
    if not e["craft"]:
        return ""
    return ("THE SCRIPT ENGINE — what the scripts of the most successful AI-avatar channels in our library share, "
            "learned from their full transcripts (and what the failing channels do instead):\n" + e["craft"][:chars])


def _skeleton(f: dict) -> str:
    return " → ".join(f"{b.get('beat')} {round(float(b.get('share') or 0) * 100)}%" for b in f.get("skeleton") or []
                      if isinstance(b, dict))


def _formats_block() -> str:
    fs = engine()["formats"]
    if not fs:
        return ""
    lines = ["THE PROVEN FORMATS (from the engine — the structure a video takes; the subject always comes from OUR "
             "channel's idea):"]
    for f in fs[:16]:
        lines.append(f"- [{f.get('id')}] {f.get('name')}: titles like " + " | ".join(f"“{t}”" for t in (f.get("title_patterns") or [])[:3])
                     + (f" — beats: {_skeleton(f)}" if f.get("skeleton") else ""))
    return "\n".join(lines)


def _format_of(fid: str) -> dict:
    return next((f for f in engine()["formats"] if str(f.get("id")) == str(fid or "")), {})


CRAFT_PROMPT = """You are a script doctor. [ENGINE_INTRO] Below are also the transcripts of the most-watched videos of this
channel's reference channels with an AI-generated host. Work out HOW they are written — the craft, not the content — so
a writer can write NEW videos for OUR channel (its language and topic are below) with the same pull. Quote at most a few
words at a time.

[ENGINE]

[SOURCE]
[IDEA]

[TARGET]
[PERSONA]

Write the SCRIPT CRAFT as plain text with these headings (700-1100 words in all, English, with example lines for OUR
channel in the new language, about OUR topic, where it helps). Start from the engine; take from the references what they
do best; make every rule fit OUR topic and host:
THE FIRST 30 SECONDS — the exact pattern of the hook (what is said first, second, third), with timings.
THE SHAPE OF A VIDEO — the beats in order and roughly how long each runs.
THE HOST'S VOICE — person, tense, sentence length, how they address the viewer, humour, signature moves.
HOW THEY KEEP PEOPLE WATCHING — open loops, lists, payoffs, callbacks.
THE PRODUCT MENTION — where in the video, how often, in what words (their pattern), and how OUR host should say it.
THE ENDING — how a video closes and what it points to.
NEVER — 5 things this channel never does.
THE FORMATS — [FORMATS_ASK]

Return ONE JSON object: {"craft": "the full text with the headings", "summary": "max 30 words"}"""


def craft(cid: str, say=print) -> None:
    ch = load(cid)
    srcs = _sources(ch)
    if not srcs:
        raise ChannelError("Read the source channel first (step 1).")
    if not any(s.get("transcripts") for s, _ in srcs):
        _fill_transcripts(cid, say)                     # step 1 read them while YouTube refused this machine
        ch = load(cid)
        srcs = _sources(ch)
    if not any(s.get("transcripts") for s, _ in srcs):
        raise ChannelError("No transcripts were found for their videos — not in YouTube's captions, nor through Algrow "
                           "or NexLev. Run step 1 again later, or write the craft notes yourself below.")
    say("Claude is reading how they write…")
    eng = _engine_block()
    prompt = _named(CRAFT_PROMPT.replace("[ENGINE_INTRO]", "Below is our SCRIPT ENGINE: what the scripts of the most "
                                         "successful AI-avatar channels share." if eng else "")
                    .replace("[ENGINE]", eng)
                    .replace("[FORMATS_ASK]", ("the 3-5 formats from the engine's list below that suit this channel, each "
                                               "with a title pattern for OUR topic and its beats:\n" + _formats_block())
                             if engine()["formats"] else "the 3-5 video formats this channel uses, each with a title "
                                                         "pattern for OUR topic and its beats.")
                    .replace("[SOURCE]", _source_block(ch, transcripts_words=2400))
                    .replace("[IDEA]", _idea_block(ch))
                    .replace("[TARGET]", _target_block(ch)).replace("[PERSONA]", _persona_block(ch)), ch)
    got = ask_json(prompt, max_tokens=9000, lang=ch["language"])
    text = str(got.get("craft") or "").strip()
    if len(text) < 200:
        raise ChannelError("The craft notes came back empty — run it again.")

    def put(x):
        x["craft"] = {"text": text[:12000], "summary": str(got.get("summary") or "")[:300], "made": time.time()}
    update(cid, put)
    _sync_style(cid)
    say("done")


def set_craft(cid: str, text: str) -> dict:
    def put(x):
        c = x.setdefault("craft", {})
        c.update(text=str(text or "").strip()[:12000], edited=time.time())
        if c["text"] and ((x.get("tasks") or {}).get("craft") or {}).get("state") == "error":
            x["tasks"].pop("craft")                 # notes written by hand after a failed read: the step is done
    ch = update(cid, put)
    _sync_style(cid)
    return ch


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# TOPIC — a new channel's idea, as the creator means it, and what is viral in it on YouTube
# ══════════════════════════════════════════════════════════════════════════════════════════════════
# Robin 2026-10-14: "Old dogs — The Last Gift You Can Give an Old Dog" got five videos about guard dogs for seniors,
# copied from the reference channels. A new channel's plan now starts from its topic: the videos that went viral in
# exactly that topic. The references only lend their format.
TOPIC_PROMPT = """A creator starts a new YouTube channel presented by an AI host. Their idea, in their own words:
[IDEA]

Work out the TOPIC exactly as the creator means it. Read the words literally and carefully — "old dogs" means dogs
that are old (senior dogs), not dogs for old people; an example title shows the kind of video they want. Then write
the YouTube searches that find the most-watched long videos on exactly this topic.

Return ONE JSON object:
{"topic": "one sentence, English: what every video of the channel is about",
 "audience": "max 15 words, English: who watches these videos",
 "examples": ["every example title the creator gave, verbatim — or []"],
 "queries": ["5 short English YouTube searches, 2-5 words each, for viral videos on exactly this topic"]}"""


KEEP_PROMPT = """A new YouTube channel's idea, in the creator's words: [IDEA]
Its topic: [TOPIC]

These long YouTube videos came up for the channel's searches:
[ROWS]

Keep only the videos that are about exactly this topic, as the creator means it — the ones the channel's own viewers
would click. Read words with two meanings the creator's way: when the channel is about OLD dogs, "senior dogs" are old
dogs, and a video about choosing a dog for senior people is off topic. Drop anything about another animal, another
subject, a rescue story when the topic isn't rescues, religion, news or a compilation on something else.
Return ONE JSON object: {"keep": ["the ids in [brackets] of the videos to keep, best first"]}"""


def _viral_rows(queries: list, say) -> list:
    """Long videos on the topic's searches, those that beat their own channel first — the research service's viral
    search when one is connected (Algrow, else NexLev's MCP: views, the channel's usual, the outlier score), else
    yt-dlp's search (views only)."""
    research = None
    try:
        import ideation as idea
        research = idea.Research(idea.env(), say=say)
    except Exception:                                        # noqa: BLE001
        idea = None
    if research is not None and research.names:
        try:
            rows = research.run("english_niche", queries, set(), say=say)
            out = idea.niche_outliers(rows)
            ids = {r["id"] for r in out}
            out += sorted((r for r in rows if r["id"] not in ids), key=lambda r: -r["v"])[:max(0, 24 - len(out))]
            if out:
                return [{"id": r["id"], "title": r["t"], "channel": r["ch"], "views": r["v"], "outlier": r["o"] or None,
                         "subs": r["subs"] or None, "date": r["d"], "duration": r["s"] or None} for r in out[:30]]
        except Exception as ex:                              # noqa: BLE001 - YouTube's own search still answers
            say(f"the viral search did not answer ({str(ex)[:80]}) — searching YouTube directly")
    rows, seen = [], set()
    for q in queries[:5]:
        try:
            d = json.loads(_yt_run(["--flat-playlist", "--dump-single-json", f"ytsearch25:{q}"], timeout=90))
        except (ChannelError, ValueError) as ex:
            say(f"the search “{q}” was skipped ({str(ex)[:60]})")
            continue
        for e in d.get("entries") or []:
            if not isinstance(e, dict) or len(str(e.get("id") or "")) != 11 or e["id"] in seen:
                continue
            dur, views = e.get("duration"), e.get("view_count")
            if not isinstance(views, (int, float)) or (isinstance(dur, (int, float)) and dur < 180):
                continue
            seen.add(e["id"])
            rows.append({"id": e["id"], "title": str(e.get("title") or "")[:200],
                         "channel": str(e.get("channel") or e.get("uploader") or "")[:80], "views": int(views),
                         "outlier": None, "subs": None, "date": "",
                         "duration": int(dur) if isinstance(dur, (int, float)) else None})
    rows.sort(key=lambda r: -r["views"])
    return rows[:30]


def _on_topic(idea: str, topic: str, rows: list, say=print) -> list:
    """Only the found videos on exactly the topic (a search for "old dog end of life" also finds cats, rescues, sermons
    and dogs for seniors), the strongest first. The list as it was when Claude can't say."""
    try:
        keep = ask_json(KEEP_PROMPT.replace("[IDEA]", re.sub(r"\s+", " ", idea or "")[:1000])
                        .replace("[TOPIC]", topic[:400]).replace(
            "[ROWS]", "\n".join(f"- [{r['id']}] {r['title']} ({r.get('channel') or '?'})" for r in rows)),
            max_tokens=1500).get("keep") or []
    except ChannelError as ex:
        say(f"the list was not filtered ({str(ex)[:60]})")
        return rows
    by_id = {r["id"]: r for r in rows}
    kept = [by_id[k] for k in dict.fromkeys(re.sub(r"[\[\]\s]", "", str(x)) for x in keep) if k in by_id]
    if len(kept) < 3:
        return rows
    return sorted(kept, key=lambda r: (-(r.get("outlier") or 0), -(r.get("views") or 0)))


def topic_research(cid: str, say=print, force: bool = False) -> dict:
    """The topic of a new channel and the viral videos in it — kept in channel.json["topic"] until the idea changes."""
    ch = load(cid)
    t = ch.get("topic") or {}
    if not force and t.get("idea") == ch.get("idea") and t.get("viral"):
        return t
    say("working out your topic…")
    got = ask_json(TOPIC_PROMPT.replace("[IDEA]", (ch.get("idea") or "").strip()[:2000]), max_tokens=1500)
    queries = [re.sub(r"\s+", " ", str(q)).strip()[:60] for q in got.get("queries") or [] if str(q).strip()][:5]
    if not queries:
        queries = [re.sub(r"\s+", " ", ch.get("idea") or "").strip()[:60]]
    say("searching what went viral in it: " + " · ".join(queries))
    rows = _viral_rows(queries, say)
    if len(rows) > 3:
        say(f"{len(rows)} found — keeping those on exactly your topic…")
        rows = _on_topic(ch.get("idea") or "", str(got.get("topic") or ch.get("idea") or ""), rows, say)
    work = folder(cid) / "source" / "viral" / "thumbs"
    with ThreadPoolExecutor(max_workers=6) as ex:
        saved = list(ex.map(lambda r: (r["id"], _thumb(r["id"], work / f"{r['id']}.jpg")), rows[:24]))
    t = {"idea": ch.get("idea"), "topic": str(got.get("topic") or "")[:300], "audience": str(got.get("audience") or "")[:200],
         "examples": [str(x).strip()[:160] for x in got.get("examples") or [] if str(x).strip()][:5],
         "queries": queries, "viral": rows, "thumbs": [vid for vid, ok in saved if ok], "at": time.time()}

    def put(x):
        x["topic"] = t
    update(cid, put)
    say(f"{len(rows)} proven videos in your topic")
    return t


def _topic_block(t: dict) -> str:
    """The topic and its viral videos, for the plan prompt."""
    if not t:
        return ""
    lines = [f"OUR TOPIC, AS THE CREATOR MEANS IT: {t.get('topic')}" + (f" — watched by {t['audience']}" if t.get("audience") else "")]
    if t.get("examples"):
        lines.append("THE CREATOR'S EXAMPLE TITLES: " + " | ".join(f"“{x}”" for x in t["examples"]))
    if t.get("viral"):
        lines.append("WHAT WENT VIRAL ON YOUTUBE IN OUR TOPIC (real long videos — views, and how many times their channel's "
                     "usual views they got):")
        for r in t["viral"][:24]:
            lines.append(f"- [{r['id']}] {r['title']} — {_fmt_views(r.get('views'))} views"
                         + (f", {r['outlier']:g}× the channel's usual" if r.get("outlier") else "")
                         + (f", channel {_fmt_views(r['subs'])} subscribers" if r.get("subs") else "")
                         + (f", {round(r['duration'] / 60)} min" if r.get("duration") else ""))
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# PLAN — the first five videos
# ══════════════════════════════════════════════════════════════════════════════════════════════════
PLAN_PROMPT = """You plan the first videos of a new AI-avatar YouTube channel. [GOAL]

[SOURCE]
[IDEA]
[TOPIC]

[TARGET]
[PERSONA]
[OFFER]

[FORMATS]

[DONE]

Plan [N] videos.
- [ONE_TO_ONE]
- The rest: [REST]
- Titles are written the way a native YouTube creator in the new language writes them — natural, punchy, never a word
  for word machine translation; keep the proven devices (CAPITALISED key words, numbers, "never … again").
- Adapt everything local: dishes, units, money, places, holidays, laws.
- Length: about the length of the video it is built on.
[HONEST]
[LANG]

Return ONE JSON object:
{"videos": [{"title": "in the new language", "title_en": "what it means, in English", "based_on": "the id in [brackets] of the video it is built on, or ''",
  "approach": "[APPROACH]", "why": "max 20 words, English", "hook": "the first 2 sentences the host says, in the new language",
  "outline": ["5-7 beats, English, max 14 words each"], "cta": "the product line the host says, in the new language ('' when there is no product)",
  "thumb_text": "2-5 words for the thumbnail, in the new language", "minutes": 15, "format": "the [id] of the proven format it takes, or ''"}]}"""

ONE_PROMPT = """You plan one video of a new AI-avatar YouTube channel. [ASK]

[SOURCE]
[IDEA]
[TOPIC]

[TARGET]
[PERSONA]
[OFFER]
[FORMATS]
[HONEST]
[LANG]

Return ONE JSON object:
{"title": "in the new language", "title_en": "what it means, in English", "why": "max 20 words, English", "format": "the [id] of the proven format it takes, or ''",
 "hook": "the first 2 sentences the host says, in the new language", "outline": ["5-7 beats, English, max 14 words each"],
 "cta": "the product line the host says, in the new language ('' when there is no product)",
 "thumb_text": "2-5 words for the thumbnail, in the new language", "minutes": 15}"""

# one to one · adapted · another channel's format on our topic · built on a viral video in our topic · the creator's title
APPROACHES = ("translate", "adapt", "transfer", "viral", "own")


def _offer_brief(ch: dict) -> str:
    pr = ((ch.get("offer") or {}).get("proposal") or {}).get("offer") or {}
    if pr.get("title"):
        return (f"OUR PRODUCT: “{pr.get('title')}” — {pr.get('promise')} ({pr.get('kind')}, {pr.get('price')} "
                f"{pr.get('currency')}). Each video mentions it once, naturally, where the source mentions theirs.")
    srcs = _sources(ch)
    offers = ((srcs[0][0].get("library") or {}).get("offers") if srcs else None) or []
    if offers:
        o = offers[0]
        return (f"THE SOURCE SELLS: “{o.get('name')}” ({o.get('type')}, {o.get('price')} {o.get('currency')}). Our product "
                "is not made yet — leave 'cta' as a short generic line pointing to 'the link in the description'.")
    return "NO PRODUCT YET — 'cta' is ''."


def _plan_index(ch: dict) -> dict:
    """Every video a planned one can be built on: the source / reference channels' and the topic's viral ones."""
    idx = {}
    for s, _ in _sources(ch):
        idx.update(_vid_index(s))
    for r in (ch.get("topic") or {}).get("viral") or []:
        idx.setdefault(r["id"], {"id": r["id"], "title": r["title"], "views": r.get("views"), "duration": r.get("duration"),
                                 "outlier": r.get("outlier"), "channel": r.get("channel")})
    return idx


def _planned(v: dict, idx: dict, approach: str = "") -> dict:
    """One video of Claude's answer → a row of the plan."""
    b = re.sub(r"[\[\]\s]", "", str(v.get("based_on") or ""))
    src = idx.get(b) or {}
    try:
        minutes = int(round(float(v.get("minutes") or 0)))
    except (TypeError, ValueError):
        minutes = 0
    minutes = max(3, min(60, minutes)) if minutes > 0 else max(4, min(40, round((src.get("duration") or 900) / 60)))
    ap = approach or str(v.get("approach") or "").strip().lower()
    fid = re.sub(r"[\[\]\s]", "", str(v.get("format") or ""))
    return {"key": secrets.token_hex(3), "title": str(v["title"]).strip()[:140],
            "title_en": str(v.get("title_en") or "")[:200], "based_on": b if src else "",
            "based_title": src.get("title") or "", "based_views": src.get("views"), "based_outlier": src.get("outlier"),
            "approach": ap if ap in APPROACHES else "adapt",
            "why": str(v.get("why") or "")[:200], "hook": str(v.get("hook") or "")[:600],
            "outline": [str(x)[:160] for x in (v.get("outline") or [])][:8],
            "cta": str(v.get("cta") or "")[:300], "thumb_text": str(v.get("thumb_text") or "")[:60],
            "format": fid if _format_of(fid) else "",
            "minutes": minutes, "state": "planned"}


# English Title Case leaks into other languages from the English viral titles a plan is built on (2026-10-21: "35 Geheime
# Schreiner-Tricks, Die Dir Hunderte Euro Im Jahr Sparen") although LANG_RULE forbids it. A small word written with a
# capital in the middle of a sentence gives it away; Claude then fixes the letter case only, and nothing else may change.
_SMALL_WORDS = {
    "German": "der die das den dem des ein eine einen einem einer und oder im in am an auf aus bei mit nach von vor zu zum "
              "zur für über unter es man sich dir dich du dein deine ihr wie was wenn dass nicht nie so noch nur",
    "Dutch": "de het een en of in op van met voor naar bij je jouw niet nooit zo",
    "Polish": "i w we z ze na do od się jak co że nie to po za dla twój twoja twoje",
    "Czech": "a i v ve z ze na do od se jak co že ne to po za pro tvůj tvoje už",
    "Spanish": "el la los las un una y o de del en con por para que tu tus nunca no",
    "Portuguese": "o a os as um uma e ou de do da dos das em no na com por para que seu sua nunca não",
    "French": "le la les un une et ou de du des en au aux avec pour que ton ta tes ne pas jamais",
    "Italian": "il lo la i gli le un una e o di del della in con per che non mai",
    "Swedish": "en ett och eller i på av med för att inte aldrig din ditt",
    "Romanian": "și sau în pe la cu de din pentru că nu niciodată tău ta",
    "Hungarian": "a az egy és vagy ne nem soha",
    "Turkish": "ve veya bir ile için de da ne asla",
}


def _title_cased(title: str, lang: str) -> bool:
    """True when a title in `lang` writes a small word with a capital in mid-sentence — English Title Case."""
    small = set((_SMALL_WORDS.get(lang) or "").split())
    if not small:
        return False
    words = re.findall(r"[\w'’-]+|[.!?:]", title)
    for i, w in enumerate(words[1:], 1):
        if words[i - 1] in (".", "!", "?", ":") or not w[:1].isupper() or w.isupper():
            continue
        if w.lower() in small:
            return True
    return False


def fix_title_case(vids: list, lang: str) -> int:
    """Title Case in a language that has none → its own letter case (Claude, one call for all of them); a fix that
    changes anything but the case is not taken. → how many were fixed."""
    bad = [v for v in vids if _title_cased(v.get("title") or "", lang)]
    if not bad:
        return 0
    prompt = (f"These YouTube titles are in {lang} but written in English Title Case. Write each one with {lang}'s own "
              f"capitalisation ({'nouns and the first word capitalised, every other word lower case' if lang == 'German' else 'sentence case'}), "
              "keeping any word that is in ALL CAPITALS for emphasis exactly as it is. Change nothing else — not one letter "
              "besides the case, not the punctuation. Return ONE JSON object: {\"titles\": [the titles, in the same order]}\n\n"
              + "\n".join(f"{i + 1}. {v['title']}" for i, v in enumerate(bad)))
    try:
        got = [str(t) for t in ask_json(prompt, max_tokens=1500).get("titles") or []]
    except ChannelError:
        return 0
    n = 0
    for v, t in zip(bad, got):
        t = re.sub(r"^\d+\.\s*", "", t.strip())
        if t != v["title"] and t.lower() == v["title"].lower():
            v["title"] = t
            n += 1
    return n


def plan(cid: str, n: int = 5, more: bool = False, say=print) -> None:
    ch = load(cid)
    if not _sources(ch):
        raise ChannelError("Read the source channel first (step 1).")
    new = ch["mode"] == "new"
    topic = topic_research(cid, say) if new else {}
    ch = load(cid)
    old = ((ch.get("plan") or {}).get("videos") or []) if more else []
    done_titles = [v.get("title_en") or v.get("title") for v in old] + \
                  [v.get("title_en") or v.get("title") for v in (ch.get("plan") or {}).get("made") or []]
    used = {v.get("based_on") for v in old if v.get("based_on")}
    say(f"Claude is planning {n} videos…")
    if new:
        # Robin 2026-10-14: "follow the source — what the person puts in, the idea … you can find outliers and take
        # the format or the structure from them, but not the idea itself"
        goal = ("Every video idea grows from the creator's idea below — it is the source, read it literally, and every "
                "video must be one only this channel would make. The viral videos in our topic show what this "
                "audience clicks: borrow their FORMAT and STRUCTURE (the title pattern, the kind of promise, the list "
                "size, the emotional frame, the length), never their subject or angle. The reference channels lend "
                "the format that works with an AI host.")
        if topic.get("viral"):
            one = ("Video 1 is the creator's example title when they gave one — word for word, polished only where it "
                   "needs it (approach \"own\"). Every other video is a NEW idea that comes from the creator's idea, "
                   "shaped like one of the proven viral formats (approach \"viral\", based_on the [id] whose format it "
                   "takes). Prefer formats far above their channel's usual — they won on the format, not on a big channel.")
        else:
            one = ("Video 1 is the creator's example title when they gave one (approach \"own\"). The others are new "
                   "ideas from the creator's idea, in the reference channels' proven formats (approach \"transfer\").")
        rest = ("new ideas from the creator's idea, each in the format of another viral video — never a viral video's "
                "subject, never a reference channel's subject.")
        approach = "own | viral | transfer"
    else:
        goal = "The fastest start is to make the videos that already won for the source channel, for the new audience."
        one = ("The two most-viewed source videos become our first two videos, translated one to one (same promise, same "
               "shape) — they are proven hits.")
        rest = "adapted from other proven titles, using the source's title patterns, about things this audience cares about."
        approach = "translate | adapt"
    if more and used:
        one = ("Build on videos not used yet — " + ", ".join(sorted(used)) + " are already used. "
               + ("Every video is about our topic, built on a viral video in it." if new else ""))
    prompt = _named(PLAN_PROMPT.replace("[GOAL]", goal).replace("[SOURCE]", _source_block(ch))
                    .replace("[IDEA]", _idea_block(ch)).replace("[TOPIC]", _topic_block(topic))
                    .replace("[TARGET]", _target_block(ch))
                    .replace("[PERSONA]", _persona_block(ch)).replace("[OFFER]", _offer_brief(ch)).replace("[N]", str(n))
                    .replace("[ONE_TO_ONE]", one).replace("[REST]", rest).replace("[APPROACH]", approach)
                    .replace("[FORMATS]", _formats_block())
                    .replace("[HONEST]", HONEST).replace("[LANG]", LANG_RULE)
                    .replace("[DONE]", ("ALREADY PLANNED OR MADE — do not repeat: " + "; ".join(t for t in done_titles if t))
                             if done_titles else ""), ch)
    got = ask_json(prompt, max_tokens=9000, lang=ch["language"])
    idx = _plan_index(load(cid))
    vids = [_planned(v, idx) for v in got.get("videos") or []
            if isinstance(v, dict) and str(v.get("title") or "").strip()]
    fixed = fix_title_case(vids, ch["language"])
    if fixed:
        say(f"{fixed} title{'s' if fixed > 1 else ''} set in {ch['language']} letter case")
    if not vids:
        raise ChannelError("No videos came back — run it again.")

    def put(x):
        p = x.setdefault("plan", {})
        p["videos"] = (old + vids) if more else vids
        p["made_at"] = time.time()
    update(cid, put)
    say(f"done — {len(vids)} videos")


def plan_one(cid: str, title: str = "", based_on: str = "", say=print) -> None:
    """One more video in the plan: the creator's own title (Robin 2026-10-14: "a option to pick your own title"), or
    our version of one viral video of the topic. Claude writes its hook, beats, product line and thumbnail words."""
    ch = load(cid)
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:160]
    idx = _plan_index(ch)
    base = idx.get(based_on) if based_on else None
    if not title and not base:
        raise ChannelError("Write the video's title first.")
    if title:
        ask = (f"The creator chose this title: “{title}”. Keep it — fix only spelling and grammar, and translate it "
               "naturally when it is not in the new language. Plan the video that title promises.")
        approach = "own"
    else:
        ask = (f"Make a NEW video idea for our channel in the format of this proven viral video: “{base['title']}” "
               f"({_fmt_views(base.get('views'))} views) — its title pattern, structure and kind of promise, but a "
               "subject that comes from our channel's idea, not this video's subject.")
        approach = "viral" if ch["mode"] == "new" else "adapt"
    say("Claude is planning the video…")
    prompt = _named(ONE_PROMPT.replace("[ASK]", ask).replace("[SOURCE]", _source_block(ch))
                    .replace("[IDEA]", _idea_block(ch)).replace("[TOPIC]", _topic_block(ch.get("topic") or {}))
                    .replace("[TARGET]", _target_block(ch)).replace("[PERSONA]", _persona_block(ch))
                    .replace("[OFFER]", _offer_brief(ch)).replace("[FORMATS]", _formats_block())
                    .replace("[HONEST]", HONEST).replace("[LANG]", LANG_RULE), ch)
    got = ask_json(prompt, max_tokens=4000, lang=ch["language"])
    if not str(got.get("title") or "").strip():
        raise ChannelError("No video came back — try again.")
    v = _planned(dict(got, based_on=based_on if base else ""), idx, approach)
    fix_title_case([v], ch["language"])

    def put(x):
        p = x.setdefault("plan", {})
        p["videos"] = [v] + (p.get("videos") or [])
        p["made_at"] = time.time()
    update(cid, put)
    say(f"done — “{v['title']}”")


def edit_video(cid: str, key: str, data: dict) -> dict:
    def put(x):
        for v in (x.get("plan") or {}).get("videos") or []:
            if v.get("key") == key:
                for k in ("title", "hook", "cta", "thumb_text"):
                    if k in data:
                        v[k] = str(data[k] or "").strip()[:600 if k != "title" else 140]
                if "minutes" in data:
                    try:
                        v["minutes"] = max(1, min(60, int(data["minutes"])))
                    except (TypeError, ValueError):
                        pass
                if isinstance(data.get("outline"), list):
                    v["outline"] = [str(o)[:160] for o in data["outline"] if str(o).strip()][:10]
                return
        raise ChannelError("That video is not in the plan any more.")
    return update(cid, put)


def drop_video(cid: str, key: str) -> dict:
    def put(x):
        p = x.setdefault("plan", {})
        p["videos"] = [v for v in p.get("videos") or [] if v.get("key") != key]
    return update(cid, put)


def _saved_thumb(ch: dict, vid: str):
    """The thumbnail of a source, reference or viral video as saved on this computer, or None."""
    dirs = [base / "thumbs" for _, base in _sources(ch)] + [folder(ch["id"]) / "source" / "viral" / "thumbs"]
    return next((d / f"{vid}.jpg" for d in dirs if (d / f"{vid}.jpg").exists()), None)


def _thumb_ref(cid: str, v: dict) -> str:
    """The source video's thumbnail as a "Match a thumbnail" reference (uploads/thumbrefs/<video id>.jpg): our
    thumbnails are drawn on its layout, with our host."""
    vid = v.get("based_on") or ""
    if not re.fullmatch(r"[\w-]{11}", vid):
        return ""
    f = _saved_thumb(load(cid), vid)
    if not f:
        return ""
    THUMB_REFS.mkdir(parents=True, exist_ok=True)
    dest = THUMB_REFS / f"{vid}.jpg"
    if not dest.exists():
        from PIL import Image
        Image.open(f).convert("RGB").save(dest, "JPEG", quality=90)
        _write_json(THUMB_REFS / f"{vid}.json", {"source": "youtube", "video_id": vid, "title": v.get("based_title") or "",
                                                 "url": f"https://www.youtube.com/watch?v={vid}", "at": time.time()})
    return vid


def video_extra(ch: dict, v: dict) -> str:
    """What the writer is told about this planned video (the Extra instructions of /api/run)."""
    lines = [f"This video was planned for the channel “{name_of(ch)}”."]
    if v.get("approach") == "own":
        lines.append("The creator chose this title — deliver exactly what it promises.")
    if v.get("based_title") and v.get("approach") == "viral":
        lines.append(f"Its format comes from a video that went viral in our topic: “{v['based_title']}”"
                     + (f" ({_fmt_views(v['based_views'])} views)" if v.get("based_views") else "")
                     + " — use its structure, beats and kind of promise; the subject is this video's own.")
    elif v.get("based_title") and v.get("approach") == "transfer":
        lines.append(f"It borrows the format of a proven video from a channel about another topic: “{v['based_title']}” "
                     "— keep its promise structure, shape and pace, but every word is about this video's own topic; "
                     "nothing from that video's subject.")
    elif v.get("based_title"):
        lines.append(f"It is modelled on a proven video of another channel: “{v['based_title']}” "
                     f"({'a one-to-one version for our audience' if v.get('approach') == 'translate' else 'adapted'}) — "
                     "same promise and shape, our own words, our host, local details.")
    f = _format_of(v.get("format") or "")
    if f:
        lines.append(f"THE FORMAT: {f.get('name')} — beats in order with their share of the runtime: {_skeleton(f)}."
                     + (f" Inside each item: {f['item_anatomy']}" if f.get("item_anatomy") else ""))
    if v.get("hook"):
        lines.append(f"OPEN WITH (in your own words, to camera): {v['hook']}")
    if v.get("outline"):
        lines.append("THE BEATS: " + " / ".join(v["outline"]))
    if v.get("cta"):
        lines.append(f"THE PRODUCT LINE (say it once, naturally, where it fits): {v['cta']}")
    return "\n".join(lines)[:3900]


def run_payload(cid: str, key: str, minutes=None) -> dict:
    """The /api/run body for one planned video — the same shape Home sends."""
    ch = load(cid)
    st = (ch.get("style") or {}).get("name")
    if not st or not (STYLE_DIR / f"{st}.json").exists():
        raise ChannelError("Approve the channel's style first (step 4) — the video is made in it.")
    if not (ch.get("avatar") or {}).get("library_id"):
        raise ChannelError("Pick the host's photograph first (step 3).")
    v = next((x for x in (ch.get("plan") or {}).get("videos") or [] if x.get("key") == key), None)
    if not v:
        raise ChannelError("That video is not in the plan any more.")
    try:
        mins = max(1, min(60, int(minutes or v.get("minutes") or 12)))
    except (TypeError, ValueError):
        mins = 12
    body = {"title": v["title"], "style": st, "minutes": mins, "steps": list(STEPS), "language": ch["language"],
            "extra": video_extra(ch, v), "thumb_count": 0, "desc": True, "chapters": 8, "sources": 0,
            "burn_subs": True}
    prod = (ch.get("offer") or {}).get("product") or ""
    if prod:
        body["offer"], body["offer_plugs"] = prod, 2
    return body


def mark_made(cid: str, key: str, slug: str = "", how: str = "local", state: str = "made") -> dict:
    """A planned video was sent to be made (state "made"), or put back into the plan (state "planned")."""
    def put(x):
        p = x.setdefault("plan", {})
        for v in p.get("videos") or []:
            if v.get("key") == key:
                if state == "planned":
                    v.update(state="planned")
                    for k in ("slug", "made_at", "how"):
                        v.pop(k, None)
                else:
                    v.update(state="made", slug=str(slug or "")[:120], made_at=time.time(), how=how)
    return update(cid, put)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# OFFER — their product → ours, the funnel lines, the landing copy, domains
# ══════════════════════════════════════════════════════════════════════════════════════════════════
OFFER_PROMPT = """You are the offer strategist of a new AI-avatar YouTube channel. The source channel's product is
PROVEN — viewers buy it. Make OUR version for the new audience: the same kind of product, the same promise and size
class, priced for the new market, honest in every line.

[SOURCE_OFFER]

[SOURCE]
[IDEA]

[TARGET]
[PERSONA]

WHAT FRONTIER CAN BUILD AS THE PRODUCT ("kind" must be one of these):
[KINDS]
"cookbook" is ONLY for food. Every other numbered how-to is a "lesson-book" (set "unit" to its word).

[HONEST]
Also: every line must be TRUE of a book Frontier writes with AI — researched and fact-checked, by a channel whose host
is an AI character. Never claim recipes/lessons were cooked, tested or "from real families", never promise results.
A launch price with a real end date and a real guarantee — yes; a countdown that resets — never.
[LANG]
In every line for buyers write DOMAIN where the shop's domain goes — never a domain name itself.

Return ONE JSON object (texts for buyers in the NEW language, notes for the creator in English):
{"theirs": "max 30 words, English: what they sell and how",
 "offer": {"kind": "cookbook | lesson-book", "title": "2-6 words", "subtitle": "max 12 words", "promise": "max 15 words",
           "unit": "the word for one piece, e.g. Rezept", "units": "plural", "size": 80, "chapters": ["5-8, 2-5 words each"],
           "price": 29, "anchor": null, "currency": "[CUR]", "price_usd": 32, "guarantee_days": 14, "format": "PDF",
           "who": "max 15 words, English: who buys it"},
 "funnel": {"about_link": "2-5 words", "description_first_line": "📖 max 15 words : DOMAIN",
            "pinned_comment": "max 40 words", "mention_lines": ["2 lines the host says, max 25 words each"],
            "lead_magnet": "max 15 words"},
 "landing": {"headline": "max 10 words", "subheadline": "max 25 words", "bullets": ["5, max 12 words each"],
             "faq": [{"q": "…", "a": "max 30 words"}], "guarantee": "max 25 words", "button": "max 4 words",
             "ai_line": "one sentence: the host is an AI character"},
 "domains": ["12 short candidates, ≤ 20 letters before the ending, easy to say: [TLDS]"],
 "why": "max 30 words, English: why this mirrors what already sells"}"""


def _source_offer(ch: dict) -> str:
    lines = []
    for src, _ in _sources(ch):
        lib = src.get("library") or {}
        for o in lib.get("offers_raw") or []:
            pr = o.get("price") or {}
            cents = pr.get("amount_cents")
            lines.append(f"- “{o.get('product_name')}” — {o.get('offer_type')}, "
                         f"{(cents / 100) if isinstance(cents, (int, float)) else '?'} {pr.get('currency') or ''}"
                         + (f" (shown against {pr['anchor_cents'] / 100})" if pr.get("anchor_cents") else "")
                         + (f", {o.get('page_count')} pages" if o.get("page_count") else "")
                         + (f", {o.get('guarantee_days')}-day guarantee" if o.get("guarantee_days") else "")
                         + f", sold on {o.get('platform')} at {o.get('store_url') or o.get('domain') or '?'}"
                         + (f" — note: {pr.get('note')}" if pr.get("note") else ""))
        if lib.get("funnel"):
            lines.append("THEIR FUNNEL: " + lib["funnel"])
    if not lines:
        return ("THE SOURCE'S PRODUCT: not known (the channel is not in the avatarchannels.com library or sells nothing "
                "found). Propose the product channels like this sell — a numbered book of what the channel teaches.")
    return "THE SOURCE'S PRODUCT (verified by avatarchannels.com):\n" + "\n".join(lines)


_DOMAIN_RX = re.compile(r"\b(?:https?://)?(?:www\.)?[a-z0-9][a-z0-9-]{1,60}\.(?:com\.br|com\.tr|com|de|es|mx|fr|it|pl|cz|nl|se|ro|hu|"
                        r"gr|jp|kr|in|id|vn|net|org|shop|store)\b(?:/\S*)?", re.I)


def offer(cid: str, note: str = "", say=print) -> None:
    ch = load(cid)
    if not _sources(ch):
        raise ChannelError("Read the source channel first (step 1).")
    import offer as O
    import offer_pack
    code, market, tlds, cur = LANGS[ch["language"]]
    kinds = "\n".join(f"- {k}: {v['label']} (numbered {v['units']})" for k, v in O.KINDS.items())
    say("Claude is making the offer…")
    idea = _idea_block(ch)
    if idea:
        idea += ("\nOur product is about OUR topic: keep the references' kind of product, size class and price level, "
                 "never their subject.")
    prompt = _named(OFFER_PROMPT.replace("[SOURCE_OFFER]", _source_offer(ch)).replace("[SOURCE]", _source_block(ch))
                    .replace("[IDEA]", idea).replace("[TARGET]", _target_block(ch)).replace("[PERSONA]", _persona_block(ch))
                    .replace("[KINDS]", kinds).replace("[HONEST]", HONEST).replace("[CUR]", cur).replace("[LANG]", LANG_RULE)
                    .replace("[TLDS]", ", ".join("." + t for t in tlds)), ch)
    if note.strip():
        prompt += f"\n\nTHE CREATOR ASKS: {note.strip()[:600]}"
    got = ask_json(prompt, max_tokens=8000, lang=ch["language"])
    o = got.get("offer") or {}
    if not o.get("title"):
        raise ChannelError("No offer came back — run it again.")
    o["kind"] = o.get("kind") if o.get("kind") in O.KINDS else "lesson-book"
    say("checking which domains are free…")
    names = []
    for dmn in got.get("domains") or []:
        dmn = re.sub(r"[^a-z0-9.-]", "", _fold(str(dmn)))
        if dmn and "." in dmn:
            names.append(dmn)
    checked = offer_pack.check_domains(names[:14])
    for x in checked:
        if x.get("free") is None:
            x["free"] = whois_free(x["domain"])
    for x in checked:
        x["buy"] = offer_pack.vercel_buy_url(x["domain"])
    fun = got.get("funnel") or {}
    for k, v in list(fun.items()):
        if isinstance(v, str):
            fun[k] = _DOMAIN_RX.sub("DOMAIN", v)
        elif isinstance(v, list):
            fun[k] = [_DOMAIN_RX.sub("DOMAIN", str(x)) for x in v]
    proposal = {"theirs": got.get("theirs") or "", "offer": o, "funnel": fun,
                "landing": got.get("landing") or {}, "why": got.get("why") or "", "made": time.time()}

    def put(x):
        x.setdefault("offer", {}).update(proposal=proposal, domains=checked, domain_note=offer_pack.PRICE_NOTE)
    update(cid, put)
    free = sum(1 for x in checked if x.get("free"))
    say(f"done — “{o['title']}”, {free} of {len(checked)} domains available")


# (server, what an unregistered name answers) — the country registries RDAP's bootstrap does not cover
WHOIS = {"de": ("whois.denic.de", "status: free"), "pl": ("whois.dns.pl", "no information available"),
         "cz": ("whois.nic.cz", "no entries found"), "it": ("whois.nic.it", "available"),
         "nl": ("whois.domain-registry.nl", "is free"), "se": ("whois.iis.se", "not found"),
         "ro": ("whois.rotld.ro", "no entries found"), "hu": ("whois.nic.hu", "no match"),
         "com.br": ("whois.registro.br", "no match for"), "jp": ("whois.jprs.jp", "no match!!"),
         "fr": ("whois.nic.fr", "no entries found"), "mx": ("whois.mx", "object_not_found")}


def whois_free(domain: str):
    """True when the registry's whois says nobody has the name, False when it shows a record, None when unsure."""
    import socket
    d = str(domain or "").lower().strip()
    tld = next((t for t in sorted(WHOIS, key=len, reverse=True) if d.endswith("." + t)), "")
    if not tld:
        return None
    host, free_mark = WHOIS[tld]
    q = (f"-T dn,ace {d}" if tld == "de" else d) + "\r\n"
    try:
        with socket.create_connection((host, 43), timeout=8) as sk:
            sk.sendall(q.encode())
            data = b""
            while len(data) < 65536:
                chunk = sk.recv(4096)
                if not chunk:
                    break
                data += chunk
    except OSError:
        return None
    txt = data.decode("utf-8", "replace").lower()
    if not txt.strip() or "limit exceeded" in txt or "too many" in txt:
        return None
    if free_mark in txt:
        return True
    if tld == "it" and "status:" in txt:
        return False
    if any(k in txt for k in ("status: connect", "registrar", "created", "registered", "nserver", "holder", "domain:")):
        return False
    return None


def set_offer(cid: str, data: dict) -> dict:
    """Edits to our offer, the picked domain, or the product built from it."""
    def put(x):
        of = x.setdefault("offer", {})
        if isinstance(data.get("offer"), dict) and of.get("proposal"):
            o = of["proposal"].setdefault("offer", {})
            for k in ("title", "subtitle", "promise", "unit", "units", "currency", "format"):
                if k in data["offer"]:
                    o[k] = str(data["offer"][k] or "").strip()[:200]
            for k in ("price", "anchor", "guarantee_days", "size"):
                if k in data["offer"]:
                    try:
                        o[k] = float(data["offer"][k]) if data["offer"][k] not in (None, "") else None
                    except (TypeError, ValueError):
                        pass
        if "domain" in data:
            dmn = re.sub(r"^https?://", "", str(data.get("domain") or "").strip().lower()).split("/")[0]
            if dmn and not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", dmn):
                raise ChannelError("That doesn't look like a domain — e.g. opaottoskueche.de")
            of["domain"] = dmn
        if "product" in data:
            prod = re.sub(r"[^a-z0-9-]", "", str(data.get("product") or "").lower())[:60]
            of["product"] = prod
    return update(cid, put)


def build_payload(cid: str) -> dict:
    """The /api/products/build body for our offer (offer.py writes and draws the book and its landing page)."""
    ch = load(cid)
    pr = ((ch.get("offer") or {}).get("proposal") or {})
    o = pr.get("offer") or {}
    if not o.get("title"):
        raise ChannelError("Make the offer first.")
    p = (ch.get("persona") or {}).get("data") or {}
    try:
        price_usd = float(o.get("price_usd") or o.get("price") or 29)
    except (TypeError, ValueError):
        price_usd = 29.0
    idea = {"kind": o.get("kind") or "lesson-book", "title": o["title"], "promise": o.get("promise") or "",
            "format": o.get("format") or "PDF", "size": int(float(o.get("size") or 60)), "unit": o.get("unit") or "",
            "price_usd": price_usd, "who": o.get("who") or "", "why": pr.get("why") or "",
            "mention": " ".join((pr.get("funnel") or {}).get("mention_lines") or [])[:300],
            "chapters": o.get("chapters") or [], "price": o.get("price"), "currency": o.get("currency") or "",
            "guarantee_days": o.get("guarantee_days")}
    return {"idea": idea, "channel": name_of(ch), "channel_name": name_of(ch),
            "presenter": (ch.get("avatar") or {}).get("library_id") or "",
            "niche": (((ch.get("source") or {}).get("library") or {}).get("niche") or ch.get("idea") or "")[:600],
            "domain": (ch.get("offer") or {}).get("domain") or "",
            "host": {"name": p.get("host_name") or "", "gender": p.get("gender") or "", "why": p.get("one_line") or ""},
            "language": ch["language"], "style": (ch.get("style") or {}).get("name") or ""}


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THUMBNAILS IN THE NEW LANGUAGE
# ══════════════════════════════════════════════════════════════════════════════════════════════════
THUMB_PROMPT = ("Image 1 is a YouTube thumbnail. Make a NEW 16:9 YouTube thumbnail with the same layout, composition, "
                "colours, lighting, arrows and text placement as image 1, with two changes: (1) the person in it is the "
                "person from image 2 — the same face, age, hair, beard, skin and clothes — replacing the original person "
                "completely, in the same pose and expression; (2) every piece of text is replaced by exactly this text, "
                "letter for letter, in the same lettering style: «{text}». No other words, letters or numbers anywhere. "
                "Photorealistic, sharp, high contrast, made to be read at a small size.")

THUMB_TOPIC = (" One more change, because this video only borrows image 1's format from a channel about another topic: "
               "everything else shown — objects, animals, food, places — belongs to this video's own topic instead: "
               "«{topic}». Keep image 1's layout, never its subject.")

READ_PROMPT = ("Read every word printed on this thumbnail, exactly as written, in reading order. Return ONE JSON "
               "object: {\"text\": \"…\"}")


def _same_words(a: str, b: str) -> bool:
    fa = re.findall(r"[a-z0-9]+", _fold(a))
    fb = re.findall(r"[a-z0-9]+", _fold(b))
    return bool(fa) and fa == fb


def thumb(cid: str, key: str = "", vid: str = "", text: str = "", say=print) -> None:
    """One source thumbnail redrawn: our host, the words in the new language (read back by Claude to check)."""
    ch = load(cid)
    av = ch.get("avatar") or {}
    if not av.get("photo"):
        raise ChannelError("Pick the host's photograph first (step 3).")
    v = None
    if key:
        v = next((x for x in (ch.get("plan") or {}).get("videos") or [] if x.get("key") == key), None)
        if not v:
            raise ChannelError("That video is not in the plan any more.")
        vid = vid or v.get("based_on") or ""
        text = text or v.get("thumb_text") or ""
    if not vid:
        raise ChannelError("This video isn't based on one of theirs — there is no thumbnail to translate.")
    src_f = _saved_thumb(ch, vid)
    if not src_f:
        raise ChannelError("That thumbnail wasn't saved — run step 1 again.")
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:80]
    if not text:
        raise ChannelError("Write the thumbnail's words first.")
    out = folder(cid) / "thumbs" / f"{key or vid}.jpg"
    ask = THUMB_PROMPT.format(text=text)
    if v and v.get("approach") == "transfer":
        ask += THUMB_TOPIC.format(topic=re.sub(r"\s+", " ", v.get("title_en") or v.get("title") or "")[:160])
    say("drawing the thumbnail with your host…")
    got = draw(ask, out, refs=[src_f, folder(cid) / av["photo"]], text_heavy=True, size=(1280, 720))
    usd = got["usd"]
    read = ""
    try:
        read = str(ask_json(READ_PROMPT, max_tokens=400, images=[out]).get("text") or "")
    except Exception:                                        # noqa: BLE001 - the check is a bonus
        read = ""
    ok = _same_words(read, text) if read else None
    if ok is False:
        say(f"it reads “{read[:60]}” — drawing it once more…")
        out2 = out.with_name(out.stem + ".try2.jpg")
        try:
            got2 = draw(ask, out2, refs=[src_f, folder(cid) / av["photo"]], text_heavy=True, size=(1280, 720))
            usd += got2["usd"]
            read2 = str(ask_json(READ_PROMPT, max_tokens=400, images=[out2]).get("text") or "")
            if _same_words(read2, text):
                os.replace(out2, out)
                read, ok = read2, True
            else:
                out2.unlink(missing_ok=True)
        except Exception as e:                               # noqa: BLE001
            say(f"second try failed ({str(e)[:80]})")
            out2.unlink(missing_ok=True)

    def put(x):
        x.setdefault("thumbs", {})[key or vid] = {"file": f"thumbs/{out.name}", "text": text, "source": vid,
                                                  "read": read[:120], "ok": ok, "at": time.time()}
        add_cost(x, "thumbnail", usd)
    update(cid, put)
    say("done" + ("" if ok is not False else f" — check the spelling: it reads “{read[:60]}”"))


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# LAUNCH — what to paste into YouTube, and the daily video
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def launch_kit(cid: str) -> dict:
    ch = load(cid)
    p = (ch.get("persona") or {}).get("data") or {}
    pr = (ch.get("offer") or {}).get("proposal") or {}
    fun = pr.get("funnel") or {}
    dom = (ch.get("offer") or {}).get("domain") or ""
    first = (fun.get("description_first_line") or "").replace("DOMAIN", dom or "your-domain.com")
    about = p.get("about") or ""
    if dom and dom not in about:
        about = (about.rstrip() + f"\n\n{fun.get('about_link') or ''} {('https://' + dom)}").strip()
    return {"channel_name": name_of(ch), "handle": p.get("handle") or "", "about": about,
            "keywords": p.get("keywords") or [], "tagline": p.get("tagline") or "",
            "profile": (ch.get("avatar") or {}).get("profile") or "", "banner": (ch.get("avatar") or {}).get("banner") or "",
            "description_first_line": first, "pinned_comment": (fun.get("pinned_comment") or "").replace("DOMAIN", dom or "your-domain.com"),
            "domain": dom, "language": ch["language"]}


CLAUDE_CODE_PROMPT = """I'm launching a YouTube channel with Frontier. Everything is in {folder} (channel.json holds the
host, the style, the plan, the offer). Help me finish the launch:
1. Read channel.json and tell me in 5 lines what is done and what is missing.
2. If the avatarchannels.com MCP is not connected, connect it (claude mcp add --transport http avatarchannels
   https://avatarchannels.com/mcp) and compare my channel with 3 similar channels that sell (search_channels, get_channel).
3. If I have an Algrow key or MCP, check which of my planned titles fit what is growing in this niche right now.
4. Then build my landing page from the offer in channel.json (in {language}), with the AI disclosure, Stripe checkout and
   my domain {domain} — ask me before you deploy anything."""


def claude_prompt(cid: str) -> str:
    ch = load(cid)
    return CLAUDE_CODE_PROMPT.format(folder=folder(cid), language=ch["language"],
                                     domain=(ch.get("offer") or {}).get("domain") or "(not chosen yet)")


def set_launch(cid: str, data: dict) -> dict:
    def put(x):
        lc = x.setdefault("launch", {})
        if isinstance(data.get("checked"), dict):
            lc["checked"] = {str(k)[:40]: bool(v) for k, v in data["checked"].items()}
        if "done" in data:
            lc["done"] = bool(data["done"])
    return update(cid, put)


# ── Workflows: the daily video ────────────────────────────────────────────────────────────────────
def next_video(cid: str, extend: bool = True, say=print) -> dict:
    """The next planned video that has not been made; when the plan is used up, five more are planned first."""
    ch = load(cid)
    v = next((x for x in (ch.get("plan") or {}).get("videos") or [] if x.get("state") == "planned"), None)
    if v is None and extend:
        say("the plan is used up — planning five more videos")
        plan(cid, 5, more=True, say=say)
        ch = load(cid)
        v = next((x for x in (ch.get("plan") or {}).get("videos") or [] if x.get("state") == "planned"), None)
    if v is None:
        raise ChannelError("No planned video is left — plan more in the channel's Videos step.")
    return v


def wf_plan_next(config: dict, inp: dict, ctx) -> dict:
    """Workflows block "Next video from a channel's plan": its output is the title shape video.make consumes."""
    try:
        import workflows
        StepError = workflows.StepError
    except Exception:                                        # noqa: BLE001
        StepError = RuntimeError
    cid = str((config or {}).get("channel") or "")
    if not exists(cid):
        raise StepError("Pick one of your channels in this block.")
    say = getattr(ctx, "say", print)
    try:
        v = next_video(cid, extend=True, say=say)
        body = run_payload(cid, v["key"])
    except ChannelError as e:
        raise StepError(str(e))
    ch = load(cid)

    def put(x):
        for y in (x.get("plan") or {}).get("videos") or []:
            if y.get("key") == v["key"]:
                y.update(state="sent", made_at=time.time(), how="workflow")
    update(cid, put)
    after_made(cid, v["key"])                # its thumbnails, drawn while the video is made
    out = {"title": body["title"], "title_en": v.get("title_en") or "", "language": ch["language"],
           "style": body["style"], "minutes": body["minutes"], "extra": body["extra"], "channel_title": name_of(ch),
           "why": v.get("why") or "", "note": f"{name_of(ch)}: {body['title']}"}
    for k in ("offer", "offer_plugs", "thumb_ref"):
        if body.get(k):
            out[k] = body[k]
    return out


def register_workflow_blocks() -> bool:
    """Register (again — the channel list is part of the block) the Workflows block and template. False when the
    Workflows module isn't installed."""
    try:
        import workflows
    except Exception:                                        # noqa: BLE001
        return False
    opts = [{"value": c["id"], "label": f"{c['name']} · {c.get('language') or ''}"} for c in all_channels()]
    try:
        workflows.register_node("channel.plan_next", {
            "label": "Next video from a channel's plan", "group": "Channels", "icon": "avatar", "order": 10,
            "description": "Takes the next planned video of one of your AI-avatar channels (AI Avatars → Channels) — "
                           "its title, style, host, product and thumbnail reference. Plans five more when it runs out.",
            "inputs": 1, "outputs": 1,
            "fields": [{"key": "channel", "label": "Channel", "kind": "select", "default": opts[0]["value"] if opts else "",
                        "options": opts or [{"value": "", "label": "No channel yet — make one in AI Avatars"}]}]},
            wf_plan_next)

        def build():
            first = opts[0]["value"] if opts else ""
            return {"name": "One video a day from my channel's plan",
                    "nodes": [{"id": "n1", "type": "trigger.schedule", "x": 80, "y": 120,
                               "config": {"time": "08:00", "days": [1, 2, 3, 4, 5, 6, 7], "catch_up": True}},
                              {"id": "n2", "type": "channel.plan_next", "x": 380, "y": 120, "config": {"channel": first}},
                              {"id": "n3", "type": "video.make", "x": 680, "y": 120, "config": {}}],
                    "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}]}
        workflows.register_template("channel.daily", "One video a day from a channel's plan",
                                    "Every morning the next planned video of your AI-avatar channel is made.", build)
        return True
    except Exception as e:                                   # noqa: BLE001
        log(f"channels: Workflows block not registered ({str(e)[:160]})")
        return False


def autopilot(cid: str, on: bool, at: str = "08:00", where: str = "") -> dict:
    """Make (or switch off) this channel's daily workflow: a schedule → the next planned video → video.make."""
    try:
        import workflows as wf
    except Exception:                                        # noqa: BLE001
        raise ChannelError("Workflows is not in this Frontier yet — update Frontier to get the daily video.")
    ch = load(cid)
    if on:
        run_payload_check = (ch.get("style") or {}).get("name") and (ch.get("avatar") or {}).get("library_id")
        if not run_payload_check:
            raise ChannelError("Approve the style and pick the host's photograph first — the daily video needs both.")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at or ""):
        at = "08:00"
    register_workflow_blocks()
    wid = (ch.get("autopilot") or {}).get("workflow") or ""
    w = wf.load(wid) if wid else None
    if not on:
        if w:
            wf.save(wf.clean(w, {"enabled": False}))
    else:
        make_cfg = {}
        if where in ("local", "cloud"):
            make_cfg["where"] = where
        graph = {"name": f"Daily video · {name_of(ch)}", "enabled": True,
                 "nodes": [{"id": "n1", "type": "trigger.schedule", "x": 80, "y": 120,
                            "config": {"time": at, "days": [1, 2, 3, 4, 5, 6, 7], "catch_up": True}},
                           {"id": "n2", "type": "channel.plan_next", "x": 380, "y": 120, "config": {"channel": cid}},
                           {"id": "n3", "type": "video.make", "x": 680, "y": 120, "config": make_cfg}],
                 "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}]}
        if not w:
            w = wf.create(graph["name"], "")
        w = wf.save(wf.clean(w, graph))
        wid = w["id"]

    def put(x):
        prev = x.get("autopilot") or {}
        x["autopilot"] = {"workflow": wid, "on": bool(on), "time": at if on else (prev.get("time") or at),
                          "where": where if on else prev.get("where", ""), "at": time.time()}
    return update(cid, put)


def after_made(cid: str, key: str) -> None:
    """A planned video was sent to be made: its thumbnails go with it — drawn now when it has none (Robin 2026-10-21:
    every later video of the channel gets them automatically), copied into its job folder when it has.
    CHANNEL_AUTO_THUMBS=0 leaves them to the Make thumbnails button."""
    try:
        import channels_thumbs as T
        ch = load(cid)
        if T.variants((ch.get("thumbs") or {}).get(key)):
            T.deliver(cid, key)
        elif (ch.get("avatar") or {}).get("photo") and os.environ.get("CHANNEL_AUTO_THUMBS", "1") != "0" \
                and not task_alive(cid, f"thumbs:{key}"):
            start(cid, f"thumbs:{key}", T.make, key=key)
    except Exception as e:                                   # noqa: BLE001 - the video is made either way
        log(f"channel {cid}: thumbnails for {key} not started ({str(e)[:120]})")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# EVERYTHING AT ONCE
# ══════════════════════════════════════════════════════════════════════════════════════════════════
# Robin 2026-10-21: "když budou dělat nového AI avatara, ať jim to automaticky udělá všechno, bez proklikávání Continue
# na další stránku … Ať to všechno udělá najednou." build() runs every step by itself — each as its own task, so each
# step's page shows it working as when it is started by hand — with the choices a careful creator makes: the first host
# (the one closest to what works), the more natural of two photographs, the style as designed, the voice ranked first,
# five videos, the first video's thumbnails. Photo, style, voice, writing and product run side by side. It stops only
# when a step everything needs fails (the source, the host); any other miss is noted and the rest goes on. Every choice
# stays editable in its step afterwards, and running it again picks up only what is missing.
BUILD_STEPS = ("research", "personas", "avatar", "style", "voice", "craft", "offer", "plan", "thumbs", "video")
BUILD_LABEL = {"research": "Reading the channels", "personas": "Creating the host", "avatar": "Drawing the host",
               "style": "Designing the style", "voice": "Choosing the voice", "craft": "Learning how they write",
               "offer": "Making the product", "plan": "Planning the first videos", "thumbs": "Thumbnails for video 1",
               "video": "Making the first video"}


class _Skip(Exception):
    """A step that cannot run here (no voice service, no photo): noted, the build goes on."""


class _Stopped(Exception):
    pass


def _wait(cid: str, name: str, fn, *a, **kw) -> str:
    """Run one step as its own task and wait for it → "" when it ended well, else its error."""
    try:
        start(cid, name, fn, *a, **kw)
    except ChannelError as e:
        if "already running" not in str(e):
            return str(e)
    th = _TASKS.get((cid, name))
    if th is not None:
        th.join()
    t = (load(cid).get("tasks") or {}).get(name) or {}
    return "" if t.get("state") == "done" else (t.get("error") or "it stopped")


PHOTO_PICK_PROMPT = """These are [N] photographs of the same AI-generated host of a YouTube channel — [HOST]. The one you
pick becomes the face of every video, the profile picture and the thumbnails. Pick the one that looks most like a real
frame from this person's own video: real skin, natural eyes, teeth and hands, believable light and room, the face clear
and turned to the camera, nothing odd or uncanny. Return ONE JSON object: {"best": the picture number, "why": "max 15 words"}"""


def best_photo(cid: str) -> tuple:
    """(index, why) of the photograph to use among the newest two: one clear face (faceid), then Claude's eye for the
    most natural frame."""
    ch = load(cid)
    vs = (ch.get("avatar") or {}).get("variants") or []
    idx = [i for i in range(len(vs)) if (folder(cid) / vs[i]["file"]).exists()][-2:]
    if not idx:
        raise ChannelError("No photograph of the host is on this computer — draw them again.")
    clear = []
    try:
        import faceid
        if faceid.available():
            from PIL import Image
            for i in idx:
                p = folder(cid) / vs[i]["file"]
                f = faceid.faces(str(p))
                with Image.open(p) as im:
                    h = im.height
                if len(f) == 1 and f[0][1][3] >= 0.10 * h:
                    clear.append(i)
    except Exception:                                        # noqa: BLE001 - Claude still decides
        clear = []
    cands = clear or idx
    if len(cands) == 1:
        return cands[0], "the one clear face"
    p = (ch.get("persona") or {}).get("data") or {}
    try:
        got = ask_json(PHOTO_PICK_PROMPT.replace("[N]", str(len(cands))).replace(
            "[HOST]", f"{p.get('host_name')}, {p.get('age') or ''}, {p.get('one_line') or ''}"), max_tokens=400,
            images=[str(folder(cid) / vs[i]["file"]) for i in cands])
        k = int(got.get("best") or 1) - 1
        return cands[k if 0 <= k < len(cands) else 0], str(got.get("why") or "")[:120]
    except (ChannelError, TypeError, ValueError):
        return cands[0], ""


def _bset(cid: str, name: str = "", **kw) -> None:
    def put(x):
        b = x.setdefault("build", {})
        if name:
            b.setdefault("steps", {}).setdefault(name, {}).update(kw, at=time.time())
        else:
            b.update(kw)
    update(cid, put)


def build(cid: str, make_first: bool = False, make_fn=None, say=print) -> None:
    """Every step of a new channel at once (the task "build"). make_fn(body) → slug queues a video the way /api/run
    does — channels_api hands it in; the first video is made only when make_first asks for it."""
    t0 = time.time()

    def init(x):
        old = x.get("build") or {}
        x["build"] = {"state": "running", "started": t0, "ended": None, "make_first": bool(make_first), "stop": False,
                      "spent_before": spent(x), "runs": int(old.get("runs") or 0) + 1,
                      "steps": {k: {"state": "waiting"} for k in BUILD_STEPS if k != "video" or make_first}}
    update(cid, init)
    missed = []

    def step(name, fn) -> bool:
        if (load(cid).get("build") or {}).get("stop"):
            raise _Stopped()
        _bset(cid, name, state="running", note="")
        say(f"{BUILD_LABEL[name]}…")
        try:
            note = fn() or ""
            _bset(cid, name, state="done", note=str(note)[:200])
            return True
        except _Stopped:
            raise
        except _Skip as e:
            _bset(cid, name, state="skipped", note=str(e)[:300])
            missed.append(name)
        except Exception as e:                               # noqa: BLE001 - noted on the step, the build goes on
            _bset(cid, name, state="error", note=(str(e) or e.__class__.__name__)[:300])
            missed.append(name)
            log(f"[channel {cid} · build] {name} failed: {str(e)[:160]}")
        return False

    def need(err: str) -> None:
        if err:
            raise ChannelError(err)

    def s_research():
        if progress(load(cid))["research"]:
            return "kept"
        need(_wait(cid, "research", research))
        s = load(cid).get("source") or {}
        return s.get("title") or ", ".join(r.get("title") or "" for r in s.get("refs") or [])

    def s_personas():
        ch = load(cid)
        if progress(ch)["personas"]:
            return "kept"
        if not (ch.get("persona") or {}).get("proposals"):
            need(_wait(cid, "personas", personas))
        props = (load(cid).get("persona") or {}).get("proposals") or []
        if not props:
            raise ChannelError("No hosts came back.")
        pick_persona(cid, props[0])                          # the first take: the closest to what works
        return f"{props[0].get('host_name')} — {props[0].get('channel_name')}"

    def s_avatar():
        ch = load(cid)
        av = ch.get("avatar") or {}
        if progress(ch)["avatar"] and not av.get("stale"):
            return "kept"
        if len(av.get("variants") or []) < 2 or av.get("stale"):
            err = _wait(cid, "avatar", avatar, n=2)
            if err and not (load(cid).get("avatar") or {}).get("variants"):
                raise ChannelError(err)
        k, why = best_photo(cid)
        pick_avatar(cid, k)
        reload_styles()
        try:                    # the banner (another picture model, minutes) draws while the plan is made; waited at the end
            start(cid, "banner", banner)
        except ChannelError:
            pass
        return f"photo {k + 1}" + (f" — {why}" if why else "")

    def s_style():
        ch = load(cid)
        if progress(ch)["style"]:
            return "kept"
        if not (ch.get("style") or {}).get("proposal"):
            need(_wait(cid, "style", style))
        write_style(cid)
        reload_styles()
        return ((load(cid).get("style") or {}).get("proposal") or {}).get("name") or ""

    def s_voice():
        ch = load(cid)
        if progress(ch)["voice"]:
            return "kept"
        opts = voice_options(cid)
        vs = opts.get("voices") or []
        if not vs:
            raise _Skip(f"No {ch['language']} voice was found" + (f" — {'; '.join(opts.get('errors') or [])[:160]}"
                                                                  if opts.get("errors") else
                                                                  " — add an ElevenLabs or ai33 key in Models & Keys"))
        v = vs[0]
        pick_voice(cid, v["provider"], v["id"], v.get("name") or "", v.get("gender") or "", v.get("preview") or "")
        reload_styles()
        return f"{v.get('name')} ({v.get('provider_label') or v['provider']})"

    def s_craft():
        if progress(load(cid))["craft"]:
            return "kept"
        need(_wait(cid, "craft", craft))
        return (load(cid).get("craft") or {}).get("summary") or ""

    def s_offer():
        if progress(load(cid))["offer"]:
            return "kept"
        need(_wait(cid, "offer", offer))
        return (((load(cid).get("offer") or {}).get("proposal") or {}).get("offer") or {}).get("title") or ""

    def s_plan():
        if progress(load(cid))["plan"]:
            return "kept"
        need(_wait(cid, "plan", plan, n=5))
        return f"{len((load(cid).get('plan') or {}).get('videos') or [])} videos"

    def first_video(ch):
        vids = (ch.get("plan") or {}).get("videos") or []
        return next((v for v in vids if v.get("state") == "planned"), vids[0] if vids else None)

    def s_thumbs():
        import channels_thumbs as T
        ch = load(cid)
        if not (ch.get("avatar") or {}).get("photo"):
            raise _Skip("No host photograph — pick one in step 3, then make the thumbnails in First videos.")
        v = first_video(ch)
        if not v:
            raise _Skip("No video is planned.")
        if T.variants((ch.get("thumbs") or {}).get(v["key"])):
            return "kept"
        need(_wait(cid, f"thumbs:{v['key']}", T.make, key=v["key"]))
        th = (load(cid).get("thumbs") or {}).get(v["key"]) or {}
        return f"{len(T.variants(th))} for “{v['title'][:60]}”"

    def s_video():
        ch = load(cid)
        if make_fn is None:
            raise _Skip("Make it in First videos.")
        v = first_video(ch)
        if not v or v.get("state") != "planned":
            return "already sent"
        body = run_payload(cid, v["key"])
        slug = make_fn(body)
        mark_made(cid, v["key"], slug=slug or "", how="build")
        after_made(cid, v["key"])
        return f"“{v['title'][:60]}” is in the queue"

    try:
        if not step("research", s_research) or not step("personas", s_personas):
            _bset(cid, state="error", ended=time.time())
            raise ChannelError(((load(cid).get("build") or {}).get("steps") or {}).get(missed[-1], {}).get("note")
                               or "The build stopped.")
        say("photo, style, voice, writing and product at the same time…")
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = [ex.submit(step, n, f) for n, f in (("avatar", s_avatar), ("style", s_style), ("voice", s_voice),
                                                       ("craft", s_craft), ("offer", s_offer))]
            for f in futs:
                f.result()
        step("plan", s_plan)
        step("thumbs", s_thumbs)
        th = _TASKS.get((cid, "banner"))
        if th is not None and th.is_alive():
            say("finishing the banner…")
            th.join()
        if make_first:
            ok = not any(m in missed for m in ("avatar", "style", "plan"))
            if ok:
                step("video", s_video)
            else:
                _bset(cid, "video", state="skipped", note="The photo, the style and the plan are needed first.")
                missed.append("video")
        reload_styles()
    except _Stopped:
        def halt(x):
            b = x.setdefault("build", {})
            b.update(state="stopped", ended=time.time())
            for s in (b.get("steps") or {}).values():
                if s.get("state") in ("waiting", "running"):
                    s["state"] = "waiting"
        update(cid, halt)
        say("stopped — every finished step is kept")
        return
    ch = load(cid)
    b = ch.get("build") or {}
    cost = round(spent(ch) - float(b.get("spent_before") or 0), 2)
    if b.get("state") == "error":
        return
    _bset(cid, state="attention" if missed else "done", ended=time.time(), cost=cost)
    mins = max(1, round((time.time() - t0) / 60))
    say(f"done in {mins} min, ${cost:.2f}" + (f" — {len(missed)} step{'s' if len(missed) > 1 else ''} need you: "
                                              + ", ".join(BUILD_LABEL[m] for m in missed) if missed else ""))


def stop_build(cid: str) -> dict:
    """Stop after the steps now running (they finish; nothing new starts)."""
    def put(x):
        x.setdefault("build", {})["stop"] = True
    return update(cid, put)


def build_view(ch: dict) -> dict:
    """The build as the page shows it: "running" without its thread (Frontier was restarted) reads as "stopped"."""
    b = dict(ch.get("build") or {})
    if not b:
        return {}
    if b.get("state") == "running" and not task_alive(ch["id"], "build"):
        b["state"] = "stopped"
        b["note"] = "Frontier was restarted while it built — continue, and only what is missing is done."
    steps = {}
    for k, s in (b.get("steps") or {}).items():
        s = dict(s)
        if s.get("state") == "running" and b["state"] != "running":
            s["state"] = "waiting"
        steps[k] = s
    b["steps"] = steps
    b["order"] = [k for k in BUILD_STEPS if k in steps]
    b["labels"] = {k: BUILD_LABEL[k] for k in b["order"]}
    return b


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE PAGE'S VIEW
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def view(cid: str) -> dict:
    """Everything the workspace shows, in one answer."""
    ch = load(cid)
    out = dict(ch)
    out["tasks"] = tasks_view(ch)
    out["progress"] = progress(ch)
    out["name"] = name_of(ch)
    out["spent"] = spent(ch)
    out["gpu"] = gpu_ok()
    out["build"] = build_view(ch)
    try:
        import channels_thumbs as T
        out["thumb_engines"] = [T.LABEL[e] for e in T.engines()]
    except Exception:                                        # noqa: BLE001
        out["thumb_engines"] = []
    src = ch.get("source") or {}
    if src.get("videos"):
        idx = _vid_index(src)
        out["source"] = dict(src)
        out["source"]["popular_rows"] = [idx[v] for v in src.get("popular") or [] if v in idx]
        out["source"]["latest_rows"] = [idx[v] for v in src.get("latest") or [] if v in idx]
        out["source"].pop("videos", None)
        out["source"]["video_count"] = len(src.get("videos") or [])
    if src.get("refs"):
        out["source"] = dict(src)
        refs = []
        for r in src["refs"]:
            idx = _vid_index(r)
            rr = {k: v for k, v in r.items() if k != "videos"}
            rr["popular_rows"] = [idx[v] for v in r.get("popular") or [] if v in idx][:8]
            rr["video_count"] = len(r.get("videos") or [])
            refs.append(rr)
        out["source"]["refs"] = refs
    st = ch.get("style") or {}
    if st.get("name"):
        out["style_exists"] = (STYLE_DIR / f"{st['name']}.json").exists()
    ap = ch.get("autopilot") or {}
    if ap.get("workflow"):
        try:
            import workflows as wf
            w = wf.load(ap["workflow"])
            out["autopilot"] = dict(ap, exists=bool(w), enabled=bool(w and w.get("enabled")))
        except Exception:                                    # noqa: BLE001
            pass
    out["languages"] = list(LANGS)
    return out


def file_path(cid: str, rel: str) -> Path:
    """A picture of this channel, by its path inside the channel folder — never anything outside it."""
    rel = str(rel or "").strip("/")
    if not re.fullmatch(r"(avatar|thumbs(/[\w\-]{1,40})?|source(/ref[1-3]|/viral)?/thumbs)/[\w.\-]+\.(jpg|jpeg|png|webp)", rel):
        raise ChannelError("not found")
    root = folder(cid).resolve()
    p = (root / rel).resolve()
    if root not in p.parents or not p.is_file():
        raise ChannelError("not found")
    return p


def _cli(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="The AI-avatar channel launcher (Frontier Studio → AI Avatars → Channels).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="your channels")
    s = sub.add_parser("library", help="search avatarchannels.com's library")
    s.add_argument("q", nargs="?", default="")
    s.add_argument("--lang", default="")
    s = sub.add_parser("new", help="start a channel: translate one, or a new one from an idea")
    s.add_argument("--link", default="")
    s.add_argument("--idea", default="")
    s.add_argument("--language", required=True)
    for name in ("research", "personas", "craft", "plan", "offer", "style"):
        s = sub.add_parser(name, help=f"run the {name} step")
        s.add_argument("cid")
    s = sub.add_parser("show", help="the channel as JSON")
    s.add_argument("cid")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for c in all_channels():
            print(f"{c['id']}  {c['name']:<34} {c['language']:<10} {c['steps_done']}/{c['steps']}")
    elif a.cmd == "library":
        for c in lib_search(a.q, a.lang)["rows"][:30]:
            print(f"{c['slug']:<32} {c['language'] or '?':<3} {c['title'][:40]:<40} {c['niche'][:60]}")
    elif a.cmd == "new":
        ch = create("new" if a.idea else "translate", a.language, url=a.link, idea=a.idea)
        print(ch["id"])
    elif a.cmd == "show":
        print(json.dumps(view(a.cid), indent=1, ensure_ascii=False, default=str)[:20000])
    else:
        fn = {"research": research, "personas": personas, "craft": craft, "plan": plan, "offer": offer, "style": style}[a.cmd]
        fn(a.cid, say=print)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
