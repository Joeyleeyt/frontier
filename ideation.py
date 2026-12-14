"""ideation.py — new video ideas for your channels, every day.

Studio → Ideation: paste a channel's link and Frontier reads it once a day through Algrow — the channel's own uploads,
the title formats and the subjects that worked on the channels most like it, what is over-performing in its niche
right now and this month's biggest outliers from other niches — and Claude turns that into finished titles the channel
has not made yet, written in the channel's own language. Click one and it becomes a video (ideation_api.py, the page
studio/js/pages/ideation.js).

How an idea is judged (IDEA_METHOD below — the creator's own ideation method):
  - the channel's own hits and flops come first: what the flops have in common filters everything else;
  - only formats and subjects the channel has not made yet;
  - a format × subject pair is judged on median_multiple and hit_channels, never on best_multiple (one lucky video);
    a format row and a subject row that share their example video are ONE video, not two signals, so that pair goes;
  - a row with many attempts and a median under 1 is a swing, not a bet.
The numbers shown beside an idea are copied from Algrow's own rows by this file, never retyped by the model, and the
bet/swing verdict and the pairing (different channels, same channel, same video) are worked out here, not trusted.

What it costs: Algrow's research endpoints are part of the Algrow subscription (no credits; ~6 requests per channel
per day against the plan's daily request cap). One Claude call per channel per day, through the same provider as the
scripts (the Claude Code you are signed into by default).

NexLev instead of Algrow (Robin 2026-10-22: "přidej nexlev mcp jako alternativu na algrow"): a scan asks its research
of Research — Algrow first, then NexLev's MCP server (ideation_nexlev.py → nexlev.py, the NexLev API key or the
NexLev sign-in); YT_DATA_PROVIDER=nexlev turns the order round. A source with a dead key, no credit, a used-up day or
an outage drops out for the rest of the scan and the other answers the same call. NexLev has no FORMATS / SUBJECTS
rows (they are Algrow's own), so a NexLev-only scan leans on the channel's own hits and flops, the niche's outliers
(NexLev's suggested-video catalogue, with outlier scores) and this month's outliers from other niches.

Where things live — outside the Frontier folder, so a cloud-synced Desktop never evicts what a background scan reads:
  ~/.frontier/ideation/channels.json              the channels and their settings (written by the app only)
  ~/.frontier/ideation/<UC id>/meta.json          the channel: name, picture, subscribers, language (scans update it)
  ~/.frontier/ideation/<UC id>/days/<date>.json   one day's ideas (a second scan the same day adds to them)
  ~/.frontier/ideation/<UC id>/scan.json, scan.log   the scan running now, or the last one
  ~/.frontier/ideation/<UC id>/marks.json         ideas dismissed, saved or made (written by the app only)
  ~/.frontier/ideation/runs/<id>.json, .log       an idea sent to the render farm
  ~/.frontier/ideation/_other_niches/<date>.json  this month's outliers from other niches, read once a day for all

Command line (the app runs the same commands in the background):
    python ideation.py scan <channel>        read one channel and write today's ideas (UC id, @handle or a link)
    python ideation.py due                   scan every daily channel that has no ideas for today yet
    python ideation.py make <ticket.json>    one idea: the script here, the render on the farm
    python ideation.py list                  the channels and their last scan
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import re
import statistics
import sys
import threading
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("FRONTIER_IDEATION_DIR") or (Path.home() / ".frontier" / "ideation"))
RUNS = ROOT / "runs"
OTHER_DIR = ROOT / "_other_niches"
SCAN_LOCK = ROOT / ".scan.lock"
EXT_RUNS = Path.home() / ".frontier" / "external_runs"   # app.py shows these in In Progress

AFFILIATE_URL = "https://go.algrow.online/tool"           # where someone without Algrow gets it
KEY_HELP_URL = "https://algrow.online/docs/api-keys"       # where an Algrow subscriber finds the API key
IDEAS_PER_DAY = 10
SCAN_HOUR = 6            # the daily scan runs from this local hour on (or whenever Frontier is next running)
MAX_PREV = 150           # earlier ideas the model is shown so it never suggests the same video twice
UA = {"User-Agent": "Frontier-Ideation/1.0"}

# English names the engine and the voice understand, by ISO 639-1 code (YouTube's default_language)
LANGUAGES = {
    "en": "English", "cs": "Czech", "sk": "Slovak", "pl": "Polish", "de": "German", "fr": "French",
    "es": "Spanish", "pt": "Portuguese", "it": "Italian", "nl": "Dutch", "ro": "Romanian", "hu": "Hungarian",
    "tr": "Turkish", "ru": "Russian", "uk": "Ukrainian", "sv": "Swedish", "no": "Norwegian", "nb": "Norwegian",
    "da": "Danish", "fi": "Finnish", "el": "Greek", "he": "Hebrew", "ar": "Arabic", "hi": "Hindi",
    "id": "Indonesian", "ms": "Malay", "vi": "Vietnamese", "th": "Thai", "ja": "Japanese", "ko": "Korean",
    "zh": "Chinese", "bg": "Bulgarian", "hr": "Croatian", "sr": "Serbian", "sl": "Slovenian", "lt": "Lithuanian",
    "lv": "Latvian", "et": "Estonian", "tl": "Filipino", "bn": "Bengali", "ur": "Urdu", "fa": "Persian",
}


class IdeationError(RuntimeError):
    """A reason a scan or a render cannot go on, worded for the person reading the page."""


class SourceError(IdeationError):
    """A research source (Algrow, NexLev) could not answer."""
    source = ""

    def __init__(self, msg: str, kind: str = "error", status: int = 0):
        super().__init__(msg)
        self.kind = kind          # auth | credits | not_found | not_enough | daily_limit | down | error
        self.status = status


class AlgrowError(SourceError):
    source = "algrow"


# ── small helpers ──────────────────────────────────────────────────────────────────────────────

def _read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, obj) -> None:
    """Atomic: a temp file beside it, then replace — a crash mid-write never leaves half a file."""
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def today() -> str:
    return _dt.date.today().isoformat()


def env() -> dict:
    """The keys as they are right now: the process environment overlaid with Frontier's .env read fresh, so a key
    pasted a minute ago works without a restart."""
    try:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import features
        return features._env()
    except Exception:                                            # noqa: BLE001
        out = dict(os.environ)
        f = HERE / ".env"
        try:
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    v = v.strip().strip('"').strip("'")
                    if v:
                        out[k.strip()] = v
        except OSError:
            pass
        return out


def algrow_key(e: dict = None) -> str:
    return ((e if e is not None else env()).get("ALGROW_API_KEY") or "").strip()


def pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            k32.GetExitCodeProcess(h, ctypes.byref(code))
            k32.CloseHandle(h)
            return code.value == 259                          # STILL_ACTIVE
        except Exception:                                        # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def language_name(code_or_name: str) -> str:
    """'de' / 'de-DE' / 'German' → 'German'; '' → ''."""
    s = (code_or_name or "").strip()
    if not s:
        return ""
    low = s.lower().replace("_", "-")
    if low.split("-")[0] in LANGUAGES and len(low.split("-")[0]) <= 3:
        return LANGUAGES[low.split("-")[0]]
    for name in LANGUAGES.values():
        if name.lower() == low:
            return name
    return s[:1].upper() + s[1:40]


# ── where a channel's files are ────────────────────────────────────────────────────────────────

_UC = re.compile(r"\bUC[\w-]{22}\b")


def ok_id(cid: str) -> bool:
    return bool(re.fullmatch(r"UC[\w-]{22}", cid or ""))


def chan_dir(cid: str) -> Path:
    if not ok_id(cid):
        raise IdeationError(f"not a channel id: {cid!r}")
    return ROOT / cid


def channels() -> list:
    rows = _read_json(ROOT / "channels.json", [])
    return [r for r in rows if isinstance(r, dict) and ok_id(r.get("id", ""))] if isinstance(rows, list) else []


def save_channels(rows: list) -> None:
    _write_json(ROOT / "channels.json", rows)


def channel(cid: str) -> dict:
    return next((c for c in channels() if c.get("id") == cid), {})


def meta(cid: str) -> dict:
    return _read_json(chan_dir(cid) / "meta.json", {}) or {}


def scan_state(cid: str) -> dict:
    return _read_json(chan_dir(cid) / "scan.json", {}) or {}


def day_file(cid: str, date: str) -> Path:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
        raise IdeationError(f"not a date: {date!r}")
    return chan_dir(cid) / "days" / f"{date}.json"


def days(cid: str, limit: int = 14) -> list:
    """The newest days first: [{date, ideas, read, ...}]."""
    d = chan_dir(cid) / "days"
    out = []
    for f in sorted(d.glob("*.json"), reverse=True)[:max(1, limit)]:
        j = _read_json(f, None)
        if isinstance(j, dict):
            out.append(j)
    return out


def language_of(cid: str, ch: dict = None, m: dict = None) -> str:
    """The language the channel's ideas (and its videos) are written in: what the creator set, else what the last
    scan read from the channel's own titles, else what YouTube says, else English."""
    ch = ch if ch is not None else channel(cid)
    m = m if m is not None else meta(cid)
    return (language_name(ch.get("language", "")) or language_name(m.get("detected_language", ""))
            or language_name(m.get("default_language", "")) or "English")


# ── Algrow ─────────────────────────────────────────────────────────────────────────────────────

def _base(e: dict) -> str:
    return (e.get("ALGROW_BASE") or "https://api.algrow.online").rstrip("/")


def _algrow_msg(data) -> str:
    if isinstance(data, dict):
        for k in ("error", "message", "detail"):
            v = data.get(k)
            if isinstance(v, dict):
                v = v.get("message") or v.get("code") or json.dumps(v)[:160]
            if isinstance(v, list) and v:
                v = v[0].get("msg") if isinstance(v[0], dict) else str(v[0])
            if v:
                return str(v)[:220]
    return ""


def algrow(path: str, *, key: str, base: str, params: dict = None, body: dict = None, want: str = "",
           timeout: int = 90, tries: int = 3) -> dict:
    """One Algrow call, with the patience its rate limits need. `want` names the key a good answer carries — an
    outage that answers 200 with an error body is retried like a 5xx instead of being read as an empty result."""
    import requests
    if not key:
        raise AlgrowError("No Algrow API key.", kind="auth")
    headers = {"Authorization": f"Bearer {key}", **UA}
    url = f"{base}{path}"
    last = ""
    for attempt in range(max(1, tries)):
        try:
            if body is None:
                r = requests.get(url, params=params or {}, headers=headers, timeout=timeout)
            else:
                r = requests.post(url, json=body, headers=headers, timeout=timeout)
        except requests.RequestException as ex:
            last = f"network: {ex.__class__.__name__}"
            time.sleep(5 * (attempt + 1))
            continue
        try:
            data = r.json()
        except ValueError:
            data = None
        msg = _algrow_msg(data) or (r.text or "").strip()[:160] or f"HTTP {r.status_code}"
        code = r.status_code
        if code == 429:
            if "daily" in msg.lower():
                raise AlgrowError(f"Algrow's daily request limit is used up ({msg}).", kind="daily_limit", status=429)
            m = re.search(r"(\d+)\s*s", msg)
            time.sleep(min(75, int(m.group(1)) + 1 if m else 20 * (attempt + 1)))
            last = msg
            continue
        if code in (401, 403):
            raise AlgrowError(f"Algrow did not accept the API key ({msg}). Check the key in Models & Keys and that "
                              "the Algrow subscription is active.", kind="auth", status=code)
        if code == 402:
            raise AlgrowError(f"Algrow says the account is out of credits ({msg}).", kind="credits", status=code)
        if code == 404:
            raise AlgrowError(msg, kind="not_found", status=code)
        if code == 422:
            blob = json.dumps(data or {}) if data is not None else (r.text or "")
            raise AlgrowError(msg, kind="not_enough" if "not_enough" in blob else "error", status=code)
        if code >= 500:
            last = f"HTTP {code}: {msg}"
            time.sleep(8 * (attempt + 1))
            continue
        if code != 200:
            raise AlgrowError(f"Algrow answered HTTP {code}: {msg}", status=code)
        if not isinstance(data, dict) or data.get("success") is False or (want and want not in data):
            last = msg or "an empty answer"
            time.sleep(6 * (attempt + 1))
            continue
        return data
    raise AlgrowError(f"Algrow is not answering right now ({last}). Frontier tries again later.", kind="down")


def algrow_check(key: str, base: str) -> dict:
    """Is this key alive? → {ok, plan, why}. /api/credits is free and says the plan."""
    try:
        d = algrow("/api/credits", key=key, base=base, want="", tries=1, timeout=10)
        return {"ok": True, "plan": str(d.get("plan") or ""), "why": ""}
    except AlgrowError as ex:
        return {"ok": False, "plan": "", "why": str(ex), "kind": ex.kind}


def _https(u) -> str:
    """A link from Algrow's data, only if it is an ordinary https one (it ends up in the page's href and src)."""
    u = str(u or "").strip()
    return u if re.match(r"^https://[\w.-]+(/|$)", u) else ""


def _video_id(s: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})", s or "")
    return m.group(1) if m else ""


def resolve(link: str, *, key: str, base: str) -> str:
    """A pasted link, @handle or id → the channel's UC id."""
    s = (link or "").strip()
    if not s:
        raise IdeationError("Paste the channel's link — youtube.com/@name, or any of its videos.")
    m = _UC.search(s)
    if m and ("/channel/" in s or s.startswith("UC")):
        return m.group(0)
    err = None
    try:
        d = algrow("/api/channels/resolve", key=key, base=base, body={"input": s}, want="channel_id", tries=2)
        cid = str(d.get("channel_id") or "")
        if ok_id(cid):
            return cid
    except AlgrowError as ex:
        if ex.kind in ("auth", "daily_limit"):
            raise
        err = ex
    vid = _video_id(s)
    if vid:
        # a video link: YouTube's own oEmbed names the channel, no key needed
        try:
            import requests
            r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}",
                             "format": "json"}, headers=UA, timeout=15)
            author = (r.json() or {}).get("author_url") or ""
            if author:
                d = algrow("/api/channels/resolve", key=key, base=base, body={"input": author}, want="channel_id")
                cid = str(d.get("channel_id") or "")
                if ok_id(cid):
                    return cid
        except Exception:                                        # noqa: BLE001
            pass
    raise IdeationError("Couldn't find that channel" + (f" ({err})" if err else "") +
                        " — paste its link (youtube.com/@name) or one of its videos.")


def _raw(v):
    if isinstance(v, dict):
        v = v.get("raw")
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def about(cid: str, *, key: str, base: str) -> dict:
    d = algrow(f"/api/channels/{cid}/about", key=key, base=base, want="channel")
    c = d.get("channel") or {}
    country = c.get("country") or {}
    joined = c.get("joined") or {}
    return {
        "id": cid,
        "title": str(c.get("title") or "")[:120],
        "handle": str(c.get("handle") or "")[:80],
        "avatar": _https(c.get("avatar_url")),
        "url": _https(c.get("url")) or f"https://www.youtube.com/channel/{cid}",
        "subs": _raw(c.get("subscriber_count")),
        "views": _raw(c.get("view_count")),
        "videos": _raw(c.get("video_count")),
        "avg_views": _raw(c.get("avg_views_per_video")),
        "country": str((country.get("name") if isinstance(country, dict) else country) or "")[:60],
        "default_language": str(c.get("default_language") or "")[:12],
        "joined": str((joined.get("iso") if isinstance(joined, dict) else joined) or "")[:10],
        "description": re.sub(r"\s+", " ", str(c.get("description") or ""))[:500],
        "keywords": str(c.get("keywords") or "")[:240],
        "topics": [str(t)[:40] for t in (c.get("topic_categories") or [])][:6],
        "about_at": time.time(),
    }


def channel_videos(cid: str, *, key: str, base: str, limit: int = 2000) -> list:
    """Every longform upload, as little as the method needs: title, views, date, length."""
    d = algrow(f"/api/channels/{cid}/videos", key=key, base=base, params={"limit": limit}, want="videos", timeout=120)
    out = []
    for v in d.get("videos") or []:
        if not isinstance(v, dict) or not v.get("title"):
            continue
        date = str(v.get("published_at") or v.get("upload_date") or "")[:10]
        out.append({"id": str(v.get("video_id") or "")[:16], "t": str(v["title"])[:200],
                    "v": int(v.get("view_count") or 0), "d": date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else "",
                    "s": int(v.get("duration_seconds") or v.get("duration") or 0)})
    return out


def _row(r: dict) -> dict:
    url = _https(r.get("example_url"))
    return {
        "name": str(r.get("name") or "")[:160],
        "variants": [str(x)[:140] for x in (r.get("variants") or [])][:3],
        "videos": int(r.get("videos") or 0), "channels": int(r.get("channels") or 0),
        "hits": int(r.get("hits") or 0), "hit_channels": int(r.get("hit_channels") or 0),
        "median": round(float(r.get("median_multiple") or 0), 2),
        "best": round(float(r.get("best_multiple") or 0), 2),
        "best_views": int(r.get("best_views") or 0),
        "ex_id": _video_id(url), "ex_url": url.split("&")[0][:120],
        "ex_title": str(r.get("example_title") or "")[:160],
        "ex_channel": str(r.get("example_channel") or "")[:80],
        "ex_thumb": _https(r.get("example_thumbnail"))[:240],
    }


def channel_ideas(cid: str, kind: str, *, key: str, base: str, limit: int = 200) -> dict:
    """What worked on the channels most like this one: kind 'formats' (title shapes) or 'subjects' (topics)."""
    d = algrow("/api/viral-videos/channel-ideas", key=key, base=base, want="results", timeout=120,
               params={"channel": cid, "kind": kind, "sort": "proven", "limit": limit})
    return {"rows": [_row(r) for r in d.get("results") or [] if isinstance(r, dict) and r.get("name")],
            "peer_channels": int(d.get("peer_channels") or 0), "peer_videos": int(d.get("peer_videos") or 0)}


def ingest(cid: str, *, key: str, base: str, wait_s: int = 180, say=print) -> bool:
    """Ask Algrow to read a channel it holds too little about (POST /api/process-channel) and wait for it."""
    try:
        d = algrow("/api/process-channel", key=key, base=base, body={"channel": cid, "type": "longform",
                   "idempotency_key": f"frontier-ideation-{cid}"}, want="job_id", tries=2)
    except AlgrowError as ex:
        say(f"  Algrow could not queue the channel for reading: {ex}")
        return False
    job = d.get("job_id")
    t0 = time.time()
    while time.time() - t0 < wait_s:
        try:
            s = algrow(f"/api/process-channel/{job}", key=key, base=base, params={"wait_seconds": 30}, want="status",
                       timeout=45, tries=2)
        except AlgrowError:
            return False
        if s.get("status") == "completed":
            return True
        if s.get("status") == "failed":
            say(f"  Algrow could not read the channel: {str(s.get('error') or '')[:160]}")
            return False
    return False


def _video_row(v: dict) -> dict:
    return {"id": str(v.get("video_id") or "")[:16], "t": str(v.get("title") or "")[:200],
            "ch": str(v.get("channel_name") or "")[:80], "cid": str(v.get("channel_id") or ""),
            "v": int(v.get("view_count") or 0), "o": round(float(v.get("outlier_score") or 0), 1),
            "d": str(v.get("upload_date") or "")[:10], "subs": int(v.get("subscriber_count") or 0),
            "s": int(v.get("duration") or 0)}


def niche_search(cid: str, *, key: str, base: str) -> list:
    """Videos like this channel's own, from the last 90 days (Algrow's per-title seeded search: it reads the channel's
    recent titles and finds what is close to each — across languages)."""
    rows = []
    for attempt in range(2):
        d = algrow("/api/viral-videos/search", key=key, base=base, want="videos", timeout=90,
                   params={"q": cid, "content_type": "longform", "max_upload_date": 90, "per_page": 50})
        rows = []
        for v in d.get("videos") or []:
            if isinstance(v, dict) and v.get("title"):
                r = _video_row(v)
                r["sim"] = int(v.get("similarity_score") or 0)
                rows.append(r)
        if not d.get("degraded") or rows:
            break
    return [r for r in rows if r["cid"] != cid]


def niche_now(rows: list) -> list:
    """What is over-performing in the niche right now: the search's rows that beat their own channel."""
    out = [r for r in rows if r["o"] >= 1.0]
    out.sort(key=lambda r: (-r["o"], -r["v"]))
    return out[:30]


def proxy_channels(rows: list, limit: int = 3) -> list:
    """The channels that keep turning up beside this one in the niche search — the closest channels Algrow knows,
    in whatever language. [(channel id, name)], best first."""
    by = {}
    for r in rows:
        if not r.get("cid"):
            continue
        b = by.setdefault(r["cid"], {"name": r["ch"], "n": 0, "sim": 0, "subs": r.get("subs") or 0})
        b["n"] += 1
        b["sim"] += r.get("sim") or 0
    ranked = sorted(by.items(), key=lambda kv: (-(kv[1]["n"] * (1 + kv[1]["sim"] / max(1, kv[1]["n"]) / 100)),
                                                -kv[1]["subs"]))
    return [(cid, b["name"]) for cid, b in ranked if b["n"] >= 2 or b["sim"] >= 60][:limit]


# Titles and channels that are not packaging another channel could borrow: sport, streams, official channels.
_JUNK_TITLE = re.compile(
    r"(?i)#shorts?\b|\bhighlights?\b|\bfull (game|match|fight|episode|performance|panel|interview|show|movie)\b"
    r"|\bvs\.?\s|\blive\b|\blivestream|\bstream(ing|ed)?\b|\bepisode\b|\bep\.?\s?\d|\bpodcast\b|\bremarks\b"
    r"|\btrailer\b|\bofficial (video|trailer|music|audio)\b|\blyrics?\b|\bgameplay\b|\bsimulator\b|\bwalkthrough\b"
    r"|\bvods?\b|\bpress (conference|briefing)\b|\bsermon\b|\bpart \d|\bmatch\b|\bgrand final\b|\bpostseason\b")
_JUNK_CHANNEL = re.compile(
    r"(?i)football|soccer|\bnba\b|\bnfl\b|\bmlb\b|\bnhl\b|\bafl\b|\bufc\b|\bwwe\b|\bleague\b|\bfc\b|federation"
    r"|department|ministry|government|web services|\btour\b|\bcup\b|olympic")


def _latin_share(s: str) -> float:
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if "LATIN" in unicodedata.name(c, "")) / len(letters)


def other_niches(*, key: str, base: str) -> list:
    """This month's biggest outliers anywhere on YouTube, minus what no channel could borrow a title shape from.
    The same for every channel, so it is read once a day and kept."""
    f = OTHER_DIR / f"{today()}.json"
    got = _read_json(f, None)
    if isinstance(got, list):
        return got
    rows, seen_ch = [], set()
    for page in (1, 2):
        try:
            d = algrow("/api/viral-videos/search", key=key, base=base, want="videos", timeout=90, params={
                "content_type": "longform", "sort_by": "outlier_score", "max_upload_date": 30,
                "min_video_views": 300000, "min_duration": 8, "max_duration": 120, "min_subs": 20000,
                "min_uploads": 20, "per_page": 50, "page": page})
        except AlgrowError as ex:
            if ex.kind in ("auth", "daily_limit") or page == 1:
                raise
            break
        for v in d.get("videos") or []:
            if not isinstance(v, dict) or not v.get("title"):
                continue
            r = _video_row(v)
            if _JUNK_TITLE.search(r["t"]) or _JUNK_CHANNEL.search(r["ch"]) or _latin_share(r["t"]) < 0.6:
                continue
            if r["cid"] in seen_ch:
                continue
            seen_ch.add(r["cid"])
            rows.append(r)
    rows.sort(key=lambda r: -r["o"])
    rows = rows[:60]
    _write_json(f, rows)
    for old in sorted(OTHER_DIR.glob("*.json"))[:-7]:          # a week is plenty
        try:
            old.unlink()
        except OSError:
            pass
    return rows


# ── reading the channel itself ─────────────────────────────────────────────────────────────────

def _date(s: str):
    try:
        return _dt.date.fromisoformat(s[:10])
    except (TypeError, ValueError):
        return None


def own_read(videos: list, on: _dt.date = None) -> dict:
    """The channel's hits, flops and newest uploads, each with its multiple of the channel's median views.

    Videos younger than 14 days never count as flops — their views are still coming in, so a week-old upload would
    always read as one — and the median is taken over the older ones. A young video already well above that median
    is a hit all the same."""
    on = on or _dt.date.today()
    rows = []
    for v in videos:
        d = _date(v.get("d", ""))
        rows.append({**v, "age": (on - d).days if d else 9999})
    mature = [r for r in rows if r["age"] >= 14] or rows
    views = [r["v"] for r in mature if r["v"] >= 0]
    med = statistics.median(views) if views else 0
    for r in rows:
        r["x"] = round(r["v"] / med, 2) if med else 0.0
    ranked = sorted(mature, key=lambda r: -r["x"])
    hits = sorted([r for r in rows if r["x"] >= 1.3], key=lambda r: -r["x"])[:25] or ranked[:min(10, len(ranked))]
    flops = [r for r in reversed(ranked) if r["x"] <= 0.7][:25] if len(mature) >= 8 else []
    recent = sorted(rows, key=lambda r: r.get("d") or "", reverse=True)[:20]
    # the videos to double down on: 2x the channel's median or more, whatever their age
    outliers = sorted([r for r in rows if r["x"] >= 2.0], key=lambda r: -r["x"])[:8]
    dated = [r for r in rows if r["age"] < 9999]
    week8 = sum(1 for r in dated if r["age"] <= 56)
    lens = [r["s"] for r in rows if r.get("s")]
    return {
        "count": len(rows), "median_views": int(med), "mature": len(mature),
        "per_week": round(week8 / 8, 1),
        "first": min((r["d"] for r in dated), default=""), "last": max((r["d"] for r in dated), default=""),
        "avg_min": round(statistics.median(lens) / 60, 1) if lens else 0,
        "hits": hits, "flops": flops, "recent": recent, "rows": rows, "outliers": outliers,
    }


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[‐-―−]", "-", s)
    return re.sub(r"\s+", " ", s).strip()


def _words(s: str) -> set:
    return {w for w in re.findall(r"\w+", _norm(s)) if len(w) > 2}


def _similar(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def _template_re(template: str):
    """A title format ('How {place} Was {outcome} – The {thing}') as a pattern that matches titles of that shape."""
    t = _norm(template)
    parts = re.split(r"\{[^}]*\}", t)
    if len(parts) < 2:
        return None
    if sum(len(re.sub(r"\W", "", p)) for p in parts) < 5:
        return None                     # nearly all slots: it would match anything
    rx = r".{1,90}?".join(re.escape(p.strip(" ")) if p.strip(" ") else "" for p in parts)
    rx = re.sub(r"(\\ )+", r"\\s*", rx)
    try:
        return re.compile(r"^\W*" + rx + r"\W*$", re.S)
    except re.error:
        return None


def made_count(row: dict, own_titles: list) -> int:
    """How many of the channel's own titles already have this format's shape."""
    pats = [p for p in (_template_re(x) for x in [row.get("name", "")] + list(row.get("variants") or [])) if p]
    if not pats:
        return 0
    return sum(1 for t in own_titles if any(p.match(_norm(t)) for p in pats))


def subject_made(row: dict, own_titles: list) -> int:
    """How many own titles carry every word of this subject (Algrow already drops what the channel made;
    this only catches what slipped through)."""
    need = _words(row.get("name", ""))
    if len(need) < 2:
        return 0
    return sum(1 for t in own_titles if need <= _words(t))


def shared_examples(formats: list, subjects: list) -> list:
    """(format index, subject index, video id) for every pair whose two rows show the same example video:
    their best_multiple and best_views are one result reported twice."""
    by_vid = {}
    for j, s in enumerate(subjects):
        if s.get("ex_id"):
            by_vid.setdefault(s["ex_id"], []).append(j)
    out = []
    for i, f in enumerate(formats):
        for j in by_vid.get(f.get("ex_id") or "", []):
            out.append((i, j, f["ex_id"]))
    return out


# ── the niche, read in English ─────────────────────────────────────────────────────────────────

NICHE_BRIEF = """\
Below are a YouTube channel's name, description and video titles (any language). Answer in ENGLISH, as JSON only:
{
  "core": "the channel's core niche in one line, e.g. \\"North Korea: life under the Kim regime\\"",
  "core_short": "1-3 words, e.g. \\"North Korea\\"",
  "share": "the share of its videos that are about the core niche, a number from 0 to 1",
  "queries": ["5 English YouTube searches that find the most-watched English videos of exactly this niche: short (2-5 words), the way an English viewer types them, e.g. \\"life in North Korea\\", \\"Kim Jong Un\\", \\"North Korean defector\\""],
  "adjacent": ["up to 3 adjacent topics the channel itself already touches, or none"],
  "language": "the language its titles are written in, in English (e.g. \"Polish\")"
}
"""


def niche_brief(m: dict, vids: list, say=print) -> dict:
    """The channel's core niche and the English searches that find it, read from its own titles (any language) by
    one small Claude call; kept for a week, or until five new videos are out."""
    cur = m.get("niche") or {}
    if cur.get("queries") and time.time() - float(cur.get("at") or 0) < 7 * 86400 \
            and abs(int(cur.get("videos") or 0) - len(vids)) < 5:
        return cur
    top = [v["t"] for v in sorted(vids, key=lambda r: -r["v"])[:40]]
    new = [v["t"] for v in sorted(vids, key=lambda r: r.get("d") or "", reverse=True)[:20]]
    titles = list(dict.fromkeys(top + new))[:50]
    if not titles:
        return cur
    prompt = (NICHE_BRIEF + f"\nCHANNEL: {m.get('title') or ''}\nABOUT: {(m.get('description') or '')[:500]}\n"
              "TITLES:\n" + "\n".join(f"- {t}" for t in titles))
    try:
        text, _ = _claude(prompt, say=say)
    except IdeationError as ex:
        say(f"  (the niche could not be read: {ex})")
        return cur
    d = _json_object(text) or {}
    queries = [re.sub(r"\s+", " ", str(q)).strip()[:60] for q in (d.get("queries") or []) if str(q).strip()][:6]
    if not queries:
        return cur
    try:
        share = max(0.0, min(1.0, float(str(d.get("share") or 0).strip("% ")) / (100 if "%" in str(d.get("share")) else 1)))
    except ValueError:
        share = 0.0
    return {"core": str(d.get("core") or "")[:140], "core_short": str(d.get("core_short") or "")[:40],
            "share": share, "queries": queries, "adjacent": [str(x)[:40] for x in (d.get("adjacent") or [])][:3],
            "language": language_name(str(d.get("language") or "")), "at": time.time(), "videos": len(vids)}


def _ascii_share(s: str) -> float:
    letters = [c for c in s if c.isalpha()]
    return sum(1 for c in letters if c.isascii()) / len(letters) if letters else 0.0


def english_niche(queries: list, exclude: set, *, key: str, base: str, say=print) -> list:
    """The niche on English-language YouTube, whatever language the channel speaks: Algrow's search for each English
    query, last 12 months, English titles only, no sport or streams."""
    rows, seen = [], set()
    for q in (queries or [])[:5]:
        try:
            d = algrow("/api/viral-videos/search", key=key, base=base, want="videos", timeout=90,
                       params={"q": q, "content_type": "longform", "max_upload_date": 365, "per_page": 50})
        except AlgrowError as ex:
            if ex.kind in ("auth", "daily_limit"):
                raise
            say(f"  (search “{q}” skipped: {ex})")
            continue
        for v in d.get("videos") or []:
            if not isinstance(v, dict) or not v.get("title"):
                continue
            r = _video_row(v)
            r["sim"], r["q"] = int(v.get("similarity_score") or 0), q
            if r["id"] in seen or r["cid"] in exclude or _ascii_share(r["t"]) < 0.97 \
                    or _JUNK_TITLE.search(r["t"]) or _JUNK_CHANNEL.search(r["ch"]):
                continue
            seen.add(r["id"])
            rows.append(r)
    for r in rows:
        dd = _date(r.get("d") or "")
        r["recent"] = bool(dd and (_dt.date.today() - dd).days <= 90)
    return rows


def niche_outliers(rows: list) -> list:
    """The niche's videos that beat their own channel by 1.5x or more — the newest weigh a little more."""
    out = [r for r in rows if r["o"] >= 1.5 and r["v"] >= 10000]
    out.sort(key=lambda r: (-(r["o"] * (1.3 if r.get("recent") else 1.0)), -r["v"]))
    return out[:40]


def linked_outliers(cid: str, ch: dict, *, key: str = "", base: str = "", say=print, research=None) -> list:
    """The outliers of the creator's own channels in the same niche in other languages (Ideation's linked channels):
    from the last six months, or the two biggest ever when nothing recent blew up. `research` (a scan's Research)
    reads them from whichever source answers; else Algrow with key and base."""
    out = []
    cut = (_dt.date.today() - _dt.timedelta(days=180)).isoformat()
    for lid in [x for x in (ch.get("links") or []) if ok_id(x) and x != cid][:3]:
        f = chan_dir(lid) / "data" / "videos.json"
        vids = None
        try:
            if f.exists() and time.time() - f.stat().st_mtime < 20 * 3600:
                vids = _read_json(f, None)
        except OSError:
            vids = None
        if not vids:
            try:
                vids = (research.run("channel_videos", lid, 300) if research is not None
                        else channel_videos(lid, key=key, base=base, limit=300))
                _write_json(f, vids)
            except SourceError as ex:
                if ex.kind in ("auth", "daily_limit"):
                    raise
                say(f"  (linked channel {lid} skipped: {ex})")
                continue
        lm, lc = meta(lid), channel(lid)
        r = own_read(vids)
        recent = [o for o in r["outliers"] if (o.get("d") or "") >= cut]
        for o in (recent[:4] or r["outliers"][:2]):
            out.append({**o, "channel": lm.get("title") or lid, "cid": lid, "lang": language_of(lid, lc, lm)})
    out.sort(key=lambda r: -r["x"])
    return out[:8]


# ── where the research comes from: Algrow, else NexLev's MCP (ideation_nexlev.py) ──────────────

LABELS = {"algrow": "Algrow", "nexlev": "NexLev"}
DROP_KINDS = ("auth", "credits", "daily_limit", "down")      # a source that says one of these sits out the scan


def nexlev_signed_in() -> bool:
    """The NexLev sign-in (Models & Keys → Connect NexLev) is on this computer."""
    try:
        import nexlev
        return nexlev.signed_in()
    except Exception:                                            # noqa: BLE001
        return False


def nexlev_ready(e: dict = None) -> str:
    """"key" | "signin" | "" — NexLev's MCP server can be asked (nexlev.py)."""
    e = e if e is not None else env()
    return "key" if (e.get("NEXLEV_API_KEY") or "").strip() else "signin" if nexlev_signed_in() else ""


def sources(e: dict = None) -> list:
    """The research sources this computer has, in the order a scan asks them: Algrow, then NexLev — NexLev first
    when YT_DATA_PROVIDER=nexlev (Models & Keys → YouTube data)."""
    e = e if e is not None else env()
    have = [s for s, ok in (("algrow", bool(algrow_key(e))), ("nexlev", bool(nexlev_ready(e)))) if ok]
    if str(e.get("YT_DATA_PROVIDER") or "").strip().lower() == "nexlev":
        have.sort(key=lambda s: s != "nexlev")
    return have


def research_available(e: dict = None) -> bool:
    return bool(sources(e))


class _Algrow:
    """Algrow's research calls with its key bound (the functions above)."""

    def __init__(self, key: str, base: str):
        self.key, self.base = key, base

    def resolve(self, link):
        return resolve(link, key=self.key, base=self.base)

    def about(self, cid):
        return about(cid, key=self.key, base=self.base)

    def channel_videos(self, cid, limit=2000):
        return channel_videos(cid, key=self.key, base=self.base, limit=limit)

    def english_niche(self, queries, exclude, say=print):
        return english_niche(queries, exclude, key=self.key, base=self.base, say=say)

    def niche_search(self, cid):
        return niche_search(cid, key=self.key, base=self.base)

    def channel_ideas(self, cid, kind):
        return channel_ideas(cid, kind, key=self.key, base=self.base)

    def ingest(self, cid, say=print):
        return ingest(cid, key=self.key, base=self.base, say=say)

    def other_niches(self):
        return other_niches(key=self.key, base=self.base)


class Research:
    """A scan's research calls, each asked of the first source that answers. A source that fails with a dead key, no
    credit, a used-up day or an outage sits out the rest of the scan (`dead`), and the next one answers the same call;
    a channel or video one source doesn't know is asked of the next for that call only. A call no remaining source
    has (FORMATS / SUBJECTS and the ingest are Algrow's own) raises SourceError(kind="not_enough")."""

    def __init__(self, e: dict = None, say=print, names: list = None):
        self.e = e if e is not None else env()
        self.say = say
        self.names = list(names) if names is not None else sources(self.e)
        self.dead: dict = {}
        self.used: list = []
        self._impl = {}

    @property
    def live(self) -> list:
        return [n for n in self.names if n not in self.dead]

    def impl(self, name: str):
        if name not in self._impl:
            if name == "algrow":
                self._impl[name] = _Algrow(algrow_key(self.e), _base(self.e))
            else:
                import ideation_nexlev                           # given THIS module: a scan runs as __main__
                self._impl[name] = ideation_nexlev.Source(sys.modules[__name__])
        return self._impl[name]

    def has(self, what: str) -> bool:
        return any(callable(getattr(self.impl(n), what, None)) for n in self.live)

    def run(self, what: str, *a, **k):
        last = None
        for name in self.live:
            fn = getattr(self.impl(name), what, None)
            if not callable(fn):
                continue
            try:
                got = fn(*a, **k)
            except SourceError as ex:
                if ex.kind == "not_enough":
                    raise                                        # the source's own answer, not a failure
                last = ex
                if ex.kind in DROP_KINDS:
                    self.dead[name] = (ex.kind, str(ex)[:300])
                    nxt = next((n for n in self.live if callable(getattr(self.impl(n), what, None))), "")
                    if nxt:
                        self.say(f"  {LABELS.get(name, name)}: {str(ex)[:160]} — {LABELS.get(nxt, nxt)} takes over")
                continue
            except IdeationError as ex:                          # resolve(): a channel this source can't find
                last = ex
                continue
            if name not in self.used:
                self.used.append(name)
            return got
        if last is not None:
            raise last
        if not self.names:
            raise IdeationError("Ideation reads YouTube through Algrow or NexLev — add ALGROW_API_KEY, or connect "
                                "NexLev (Connect NexLev or NEXLEV_API_KEY) in Models & Keys.")
        if not self.live:                                        # every source dropped out earlier in this scan
            kind, msg = list(self.dead.values())[-1]
            raise SourceError(msg, kind=kind)
        raise SourceError(f"{' and '.join(LABELS.get(n, n) for n in self.live)} has no {what} for this.",
                          kind="not_enough")

    def label(self) -> str:
        return "+".join(self.used) or (self.live[0] if self.live else "")



# ── the prompt ─────────────────────────────────────────────────────────────────────────────────

IDEA_METHOD = """\
How to work (do it all in your head; only the JSON at the end is read):

1. Read the channel itself first — it decides everything. CORE NICHE says what the channel is about: at least
   {min_core} of the ideas stay inside it, with new specific subjects, people, events and angles within it (a channel
   about North Korea gets North Korea videos, not a tour of other countries). At most {max_adj} may touch an adjacent
   topic, and only one the channel itself already covers.

2. OWN OUTLIERS are the channel's videos that beat its median by 2x or more. Double down on them: at least {min_dd}
   ideas take an outlier's exact title structure, angle or format and give it the next subject the audience is
   asking for — the sequel, the next episode, the same promise about a new person, role or place. Then read OWN HITS
   and OWN FLOPS: what the flops have in common is the filter for everything else.

3. LINKED CHANNELS are the creator's own channels in the same niche in other languages. A video that blew up there
   and that this channel has not made yet comes here — rewritten the way this channel's audience would say it, not
   translated word for word: up to {max_linked} ideas, one per such outlier.

4. NICHE OUTLIERS are the videos over-performing in this niche on English-language YouTube in the last 12 months
   ("recent" = the last 90 days). They show which subjects and angles the niche's audience rewards right now: turn
   the strongest into this channel's own videos in its own shape — never copy a title.

5. FORMATS and SUBJECTS come from the English channels closest to this niche. Drop every format the channel already
   uses (rows marked "made N") and every subject it has made. A format row and a subject row showing the same example
   video (SHARED EXAMPLES) are ONE result reported twice: ignore their best and best_views. Judge a format × subject
   pair on med (the middle result of every attempt) and hc (separate channels with a 2x video), never on best — best
   is one lucky video. A row with many videos and a median below 1 is a format where most attempts sink: a swing, not
   a bet. Different channels behind the two rows is the strongest pairing; the same channel is one creator's formula
   (one signal); the same video on both sides is not a pair — drop it.

6. OTHER NICHES are this month's biggest outliers anywhere on YouTube: at most {max_other} idea may borrow a title
   SHAPE from one of them (never its topic), filled with this channel's core niche. That is a swing.

7. Write {n} finished titles with the real person, place, thing, number and hook filled in — no templates, no
   placeholders, no {{slots}}. Each must be a real video: if you cannot name the specific story behind it, cut it.

How the tags must be used:
- "format": a FORMATS tag (F12) only when the title IS that template — its fixed words kept, only the {{slots}}
  replaced ({format_note}); "OWN: <template with {{slots}}>" for the channel's own series shape; an OTHER NICHES tag
  (X3) together with "shape": the template you took from that X title, in its own words with {{slots}}; else "".
- "subject": a SUBJECTS tag (S7), or "".
- "double_down": the OWN OUTLIERS tag the idea doubles down on (O2), or "". "linked": the LINKED CHANNELS tag (L1),
  or "". "niche": the NICHE OUTLIERS tag behind it (N4), or "".
- "group": a 2-4 word ENGLISH label that ideas of the same kind share ("Your bodyguard series", "Kim family secrets",
  "Escape stories", "From your Czech channel"), so similar ideas sit together.
"""

TITLE_RULES = """\
Rules for every title:
- Sound like this channel: its own hits are the model for length, capitalisation, punctuation and tone.
- Usually 40-70 characters; never over 95.
- Every fact a title states or implies must be true — the video will be researched and fact-checked. No invented
  events, numbers or quotes. A dramatic angle is fine; a false premise is not.
- No emoji unless the channel's own titles use them.
- Never repeat a title from PREVIOUSLY SUGGESTED, and never a video the channel has already made (the same subject
  told the same way — its titles are under OWN). A new subject in a shape it already uses is not a repeat: that is
  doubling down.
"""


def _k(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1e6:.1f}M"
    if n >= 1000:
        return f"{n / 1e3:.0f}k"
    return str(n)


def _fmt_row(tag: str, r: dict, made: int = 0) -> str:
    var = f" | also: {' / '.join(r['variants'][:2])}" if r.get("variants") else ""
    mk = f" | made {made}" if made else ""
    return (f"{tag} | {r['name']}{var} | videos {r['videos']} ch {r['channels']} hits {r['hits']} hc {r['hit_channels']}"
            f" | med {r['median']} | best {r['best']} ({_k(r['best_views'])}) | ex {r['ex_id'] or '-'}"
            f" \"{r['ex_title'][:80]}\" — {r['ex_channel'][:40]}{mk}")


def build_prompt(ch: dict, m: dict, own: dict, formats: list, subjects: list, niche: list, other: list,
                 previous: list, n: int, language: str, language_sure: bool, thin: str = "",
                 brief: dict = None, linked: list = None, extra: str = "") -> str:
    """Everything the model needs, compact: rows are numbered (O1…, L1…, N1…, F1…, S1…, X1…) so the answer can name
    them and every number can be copied back from the data instead of retyped."""
    brief = brief or {}
    linked = linked or []
    outliers = own.get("outliers") or []
    max_other = 1
    core_share = float(brief.get("share") or 0)
    min_core = math.ceil(n * (0.8 if (brief.get("core") and core_share >= 0.6) else 0.6))
    min_dd = math.ceil(n * 0.35) if outliers else 0
    max_linked = min(len(linked), max(1, math.ceil(n * 0.3))) if linked else 0
    format_note = ("a template in another language than the title: its fixed words translated naturally, the shape "
                   "kept" if language != "English" or not language_sure else "word for word")
    if language_sure:
        lang = (f"LANGUAGE — THIS OVERRIDES EVERYTHING BELOW: write every title in {language}, the language this "
                f"channel publishes in, the way a native {language} YouTuber writes titles — never translated word for "
                f"word from English. Everything else you write — story, why, group, read — is in ENGLISH."
                + ("" if language == "English" else " Add title_en: the same title in plain English."))
    else:
        lang = ("LANGUAGE — THIS OVERRIDES EVERYTHING BELOW: write every title in the language this channel's OWN "
                "titles are written in (most of them decide). Report that language in English as \"language\" (e.g. "
                "\"Czech\") with its ISO code. If it is not English, add title_en: the same title in plain English. "
                "Everything else you write — story, why, group, read — is in ENGLISH.")
    line = lambda r: f"{r.get('d') or '?'} | {_k(r['v'])} | {r['x']}x | {r['t']}"
    parts = [lang, ""]
    if (ch.get("brief") or "").strip():
        parts += ["THE CREATOR'S OWN INSTRUCTIONS FOR THESE IDEAS — FOLLOW THEM ABOVE EVERYTHING BELOW (the language "
                  "rule stays):", ch["brief"].strip()[:1500], ""]
    if (extra or "").strip():                       # a Workflows block's own instructions, for this scan only
        parts += ["THE CREATOR'S EXTRA INSTRUCTIONS FOR THIS SCAN — FOLLOW THEM TOO, ABOVE EVERYTHING BELOW (the "
                  "language rule stays):", extra.strip()[:1500], ""]
    parts += ["You are the head of ideation for a YouTube channel. Find the videos it should make next and has not "
              "made yet.", "",
              f"CHANNEL: {m.get('title') or ch.get('id')} ({m.get('handle') or ''}) — {_k(m.get('subs') or 0)} "
              f"subscribers, {own['count']} longform videos, median {_k(own['median_views'])} views, "
              f"{own['per_week']} uploads a week lately, typical length {own['avg_min']} min."
              + (f" Country: {m['country']}." if m.get("country") else "")
              + (f" About: {m['description'][:300]}" if m.get("description") else "")]
    if brief.get("core"):
        parts += [f"CORE NICHE (read from its own titles): {brief['core']} — about {round(core_share * 100)} % of its "
                  f"videos." + (f" Researched in English as: {'; '.join(brief.get('queries') or [])}." if
                                brief.get("queries") else "")
                  + (f" Adjacent topics it touches: {', '.join(brief.get('adjacent') or [])}." if
                     brief.get("adjacent") else "")]
    parts += [""]
    if thin:
        parts += [f"NOTE: {thin}", ""]
    parts += ["OWN OUTLIERS (the videos to double down on | x the channel's median | views | date | title):"]
    parts += [f"O{i + 1} | {r['x']}x | {_k(r['v'])} | {r.get('d') or '?'} | {r['t']}" for i, r in enumerate(outliers)] \
        or ["(none yet — no video has reached 2x the channel's median)"]
    parts += ["", "OWN HITS (date | views | x the channel's median | title):"]
    parts += [line(r) for r in own["hits"]] or ["(none yet)"]
    parts += ["", "OWN FLOPS:"] + ([line(r) for r in own["flops"]] or ["(too few videos to call)"])
    parts += ["", "NEWEST (views still coming in for the last two weeks):"]
    parts += [line(r) for r in own["recent"]] or ["(none)"]
    if linked:
        parts += ["", "LINKED CHANNELS (the creator's channels in this niche in other languages — their outliers | "
                      "channel (language) | x its median | views | date | title):"]
        parts += [f"L{i + 1} | {r['channel']} ({r['lang']}) | {r['x']}x | {_k(r['v'])} | {r.get('d') or '?'} | {r['t']}"
                  for i, r in enumerate(linked)]
    if niche:
        parts += ["", "NICHE OUTLIERS (English-language YouTube, last 12 months | x its channel's average | views | "
                      "date | channel | title):"]
        parts += [f"N{i + 1} | {r['o']}x | {_k(r['v'])} | {r.get('d') or '?'}{' recent' if r.get('recent') else ''} | "
                  f"{r['ch'][:40]} | {r['t']}" for i, r in enumerate(niche)]
    if formats:
        parts += ["", "FORMATS — title shapes that worked on the English channels closest to this niche "
                      "(tag | template | videos, channels, hits, hc = hit channels | med | best (best views) | example):"]
        parts += [_fmt_row(f"F{i + 1}", r, r.get("_made", 0)) for i, r in enumerate(formats)]
    if subjects:
        parts += ["", "SUBJECTS — topics that worked on those channels, without what this channel made (same columns):"]
        parts += [_fmt_row(f"S{i + 1}", r) for i, r in enumerate(subjects)]
    shared = shared_examples(formats, subjects)
    if shared:
        parts += ["", "SHARED EXAMPLES (format and subject rows showing the same example video):"]
        parts += [f"F{i + 1} + S{j + 1} share video {vid}" for i, j, vid in shared[:120]]
    if other:
        parts += ["", "OTHER NICHES (this month's biggest outliers anywhere | x its channel's average | views | "
                      "channel | title):"]
        parts += [f"X{i + 1} | {r['o']}x | {_k(r['v'])} | {r['ch'][:40]} | {r['t']}" for i, r in enumerate(other)]
    if previous:
        parts += ["", "PREVIOUSLY SUGGESTED (never again):"]
        parts += [f"- {p['title']}" for p in previous[:MAX_PREV]]
    parts += ["", IDEA_METHOD.format(n=n, max_other=max_other, format_note=format_note, min_core=min_core,
                                     max_adj=max(0, n - min_core), min_dd=min_dd, max_linked=max_linked),
              TITLE_RULES, f"""\
Return ONLY this JSON — no prose before or after it:
{{
  "language": "the language the titles are in, in English (e.g. \\"German\\")",
  "language_code": "its ISO 639-1 code",
  "read": {{
    "hits": "2-3 sentences in English: the title shapes and subjects that are this channel's hits and outliers",
    "flops": "2-3 sentences in English: what the flops have in common",
    "filter": ["short English rules every idea had to pass, from the flops"]
  }},
  "ideas": [
    {{
      "title": "the finished title",
      "title_en": "the same in English (only when the title is not English)",
      "group": "2-4 word English label shared with similar ideas",
      "double_down": "O-tag or \\"\\"", "linked": "L-tag or \\"\\"", "niche": "N-tag or \\"\\"",
      "format": "F-tag, OWN: <template>, X-tag, or \\"\\"", "shape": "only with an X-tag",
      "subject": "S-tag or \\"\\"",
      "story": "1-2 sentences in English: the actual story — who, what happened, the turn",
      "why": "1-2 sentences in English: why this will work — the data behind it (the outlier it doubles down on, the niche outlier, the format's median) and why this audience wants it. Name videos by their title, never by a tag like O2 or N15",
      "verdict": "bet or swing"
    }}
  ]
}}
Exactly {n} ideas, best first."""]
    return "\n".join(parts)


# ── the answer ─────────────────────────────────────────────────────────────────────────────────

def _json_object(text: str):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return None
    blob = t[i:j + 1]
    for attempt in (blob, re.sub(r",\s*([}\]])", r"\1", blob)):
        try:
            d = json.loads(attempt)
            return d if isinstance(d, dict) else None
        except ValueError:
            continue
    return None


def _tag(s, prefix: str, rows: list):
    m = re.fullmatch(rf"\s*{prefix}\s*(\d+)\s*", str(s or ""), re.I)
    if not m:
        return None
    k = int(m.group(1)) - 1
    return rows[k] if 0 <= k < len(rows) else None


def _side(r: dict) -> dict:
    """The numbers of one row, as the page shows them."""
    if not r:
        return None
    return {"name": r["name"], "median": r["median"], "hit_channels": r["hit_channels"], "channels": r["channels"],
            "videos": r["videos"], "hits": r["hits"], "best": r["best"], "best_views": r["best_views"],
            "ex_id": r["ex_id"], "ex_url": r["ex_url"], "ex_title": r["ex_title"], "ex_channel": r["ex_channel"],
            "ex_thumb": r.get("ex_thumb", ""), "own": bool(r.get("own"))}


def _untag(text: str, outliers: list, niche: list, linked: list, formats: list, subjects: list) -> str:
    """The tags the model is given (O2, N15, F12…) mean nothing on the page: each becomes the video or row it names."""
    tables = {"O": [r.get("t", "") for r in outliers or []], "N": [r.get("t", "") for r in niche or []],
              "L": [r.get("t", "") for r in linked or []], "F": [r.get("name", "") for r in formats or []],
              "S": [r.get("name", "") for r in subjects or []]}

    def one(mt):
        rows = tables.get(mt.group(1)) or []
        k = int(mt.group(2)) - 1
        if not 0 <= k < len(rows) or not rows[k]:
            return mt.group(0)
        name = rows[k] if len(rows[k]) <= 60 else rows[k][:57].rstrip() + "…"
        return f"“{name}”"
    return re.sub(r"\b([ONLFS])(\d{1,3})\b", one, text or "")


def _sinks(r: dict) -> bool:
    return bool(r) and r.get("videos", 0) >= 4 and r.get("median", 0) < 1


def _lit_words(template: str) -> list:
    """The fixed words of a template, in order ('Why {place} Can Become the Next {thing}' → why can become the next)."""
    return [w for part in re.split(r"\{[^}]*\}", _norm(template)) for w in re.findall(r"\w+", part)]


def shape_score(template: str, title: str) -> float:
    """How much of a template's fixed wording the title keeps, in order (1.0 = all of it)."""
    lits = _lit_words(template)
    if not lits:
        return 1.0
    words = re.findall(r"\w+", _norm(title))
    j = hit = 0
    for w in lits:
        k = j
        while k < len(words) and words[k] != w:
            k += 1
        if k < len(words):
            hit += 1
            j = k + 1
    return hit / len(lits)


def fits_format(row: dict, title: str, vocab: set) -> bool:
    """Does the title really have this format's shape? Checked only when the template is in the title's language
    (most of its fixed words occur in the channel's own titles); a translated template is taken on trust."""
    templates = [row.get("name", "")] + list(row.get("variants") or [])
    lits = [w for w in _lit_words(row.get("name", "")) if len(w) > 1]
    if lits and sum(1 for w in lits if w in vocab) / len(lits) < 0.6:
        return True
    return max(shape_score(t, title) for t in templates if t) >= 0.75


def _evidence(r: dict) -> float:
    """One row's strength for ranking: its median, pulled toward 1x when few videos stand behind it and capped (one
    channel's 17x on two videos is not 17x), times how many separate channels made it work."""
    if not r:
        return 0.0
    v = max(0, int(r.get("videos") or 0))
    med = 1 + (float(r.get("median") or 0) - 1) * v / (v + 2.0)
    return max(0.05, min(med, 8.0)) * (1 + 0.35 * min(int(r.get("hit_channels") or 0), 6))



def _common(titles: list) -> set:
    """Words that recur across a channel's titles (its series skeleton, its standing subject, the language's small
    words): they say nothing about which video a title is."""
    from collections import Counter
    cnt = Counter(w for t in titles for w in _words(t))
    k = max(2, math.ceil(0.08 * len(titles)))
    return {w for w, c in cnt.items() if c >= k} | _STOP


# question and function words of the languages channels title in most — never what makes two titles the same video
_STOP = set("""the and for with from that this what why how when who where which are was were will can could would
its it's into about after before than then them they their there here just only even still really every never your
you our not but all one two new now out over under more most very much many any some has have had been being does
dlaczego jak czy nie się jest jego jej ich tak też już jeszcze przez przed oraz albo które który która gdzie kiedy
proč jak jsou není nebo také ještě který která které kde kdy jeho jejich tak než pro před přes jako
warum wie was wer wo wann der die das den dem des ist sind nicht und ein eine einen einem einer mit von für auf aus
por qué cómo cuando dónde los las una uno del con para sin más pero como esto este esta
pourquoi comment quand les une des est sont pas pour avec dans sur plus mais qui que
porque como quando onde uma dos das são não para com mais mas que
perché come quando dove una gli delle sono non per con più che""".split())


def same_video(a: str, b: str, common: set) -> bool:
    """Are two titles the same video? Compared on what is left after the channel's recurring words, so the next
    episode of its own hit series ("You Are Kim's Pilot" after "You Are Kim's Bodyguard") is a new video."""
    # Deliberately strict: only a near-copy counts. "…tells its children about Japan" after "…about America" is the
    # next episode, not a repeat, and no word count can tell a subject from a filler word in every language — the
    # model sees every own title and is told never to repeat one; this only catches what slips through.
    ca, cb = _words(a) - common, _words(b) - common
    if not ca or not cb:
        return _similar(a, b) >= 0.85
    return len(ca & cb) / len(ca | cb) >= 0.75


def own_series(template: str, rows: list):
    """The channel's own titles of one shape ('OWN: You Are {role}. This Is Your Life.'), measured as a row: how many
    videos, their median multiple of the channel's median, the best one. None when no own title has that shape."""
    template = re.sub(r"\s+", " ", template or "").strip().strip('"“”')
    if "{" not in template:
        return None
    rx = _template_re(template)
    got = [r for r in rows if (rx is not None and rx.match(_norm(r.get("t", "")))) or shape_score(template, r.get("t", "")) >= 0.8]
    if not got:
        return None
    xs = [float(r.get("x") or 0) for r in got]
    best = max(got, key=lambda r: float(r.get("x") or 0))
    return {"name": template[:160], "variants": [], "videos": len(got), "channels": 1,
            "hits": sum(1 for x in xs if x >= 2), "hit_channels": 1 if any(x >= 2 for x in xs) else 0,
            "median": round(statistics.median(xs), 2), "best": round(max(xs), 2), "best_views": int(best.get("v") or 0),
            "ex_id": best.get("id") or "",
            "ex_url": f"https://www.youtube.com/watch?v={best['id']}" if best.get("id") else "",
            "ex_title": str(best.get("t") or "")[:160], "ex_channel": "this channel", "own": True}


def finish(answer: dict, formats: list, subjects: list, niche: list, other: list, own_titles: list,
           previous: list, n: int, own_rows: list = None, outliers: list = None, linked: list = None) -> tuple:
    """The model's ideas, checked: numbers copied from the rows (or measured on the channel's own videos), the
    pairing and the verdict worked out here, a format the title does not really follow taken off it, placeholders,
    repeats and videos the channel already made dropped; the best n kept. → (ideas, cut)"""
    ideas, cut, seen = [], [], []
    prev_titles = [p.get("title", "") for p in previous]
    prev_pairs = {(p.get("format") or "", p.get("subject") or "") for p in previous if p.get("format")}
    vocab = {w for t in own_titles for w in re.findall(r"\w+", _norm(t))}
    common = _common(own_titles + prev_titles)
    for raw in answer.get("ideas") or []:
        if not isinstance(raw, dict):
            continue
        title = re.sub(r"\s+", " ", str(raw.get("title") or "")).strip().strip('"“”').strip()
        if not title:
            continue
        why = ""
        if re.search(r"[{}\[\]]|<[a-z]+>", title):
            why = "still has a placeholder in it"
        elif not 12 <= len(title) <= 110:
            why = "too short or too long for a title"
        elif any(same_video(title, t, common) for t in own_titles):
            why = "the channel already made this video"
        elif any(same_video(title, t, common) for t in prev_titles + seen):
            why = "suggested before"
        fraw = str(raw.get("format") or "").strip()
        f = x = o = None
        if fraw.upper().startswith("OWN"):
            o = own_series(fraw.split(":", 1)[1] if ":" in fraw else "", own_rows or [])
        else:
            f = _tag(fraw, "F", formats)
            x = _tag(fraw, "X", other)
        s = _tag(raw.get("subject"), "S", subjects)
        nn = _tag(raw.get("niche"), "N", niche)
        dd = _tag(raw.get("double_down"), "O", outliers or [])
        lk = _tag(raw.get("linked"), "L", linked or [])
        loose = ""
        if f and not fits_format(f, title, vocab):
            loose, f = f["name"], None              # the numbers must belong to the title they are shown with
        if o and not fits_format(o, title, vocab):
            loose, o = o["name"], None
        if x:
            shape = str(raw.get("shape") or "")
            if not shape or shape_score(shape, x["t"]) < 0.6:
                x = None                             # a shape that is not in that video's title is not borrowed from it
        fmt = f or o
        if not why and f and s and f.get("ex_id") and f["ex_id"] == s.get("ex_id"):
            why = "its format and its subject are the same single video"
        if not why and fmt and s and (fmt["name"], s["name"]) in prev_pairs:
            why = "the same format with the same subject was suggested before"
        if why:
            cut.append({"title": title, "why": why})
            continue
        if f and s:
            relation = "same channel" if (f.get("ex_channel") and f["ex_channel"] == s.get("ex_channel")) \
                else "different channels"
        else:
            relation = ""
        source = ("double_down" if dd else "linked" if lk else "own" if o else "other_niche" if (x and not fmt)
                  else "peers" if (f or s) else "niche" if nn else "free")
        if (dd and dd["x"] >= 2) or (lk and lk["x"] >= 2):
            swing = _sinks(s)                       # it already blew up once, on this audience or a sister channel
        elif o:
            # the channel's own series: a bet when it has held up on this audience more than once
            swing = not (o["videos"] >= 2 and o["median"] >= 1.0) or _sinks(s)
        else:
            # rule 5 decides, not the model's own word — except for an idea with only one row behind it
            swing = (source in ("other_niche", "free") or _sinks(f) or _sinks(s)
                     or (str(raw.get("verdict") or "").lower().startswith("swing") and not (f and s)))
        ef, es = _evidence(fmt), _evidence(s)
        score = math.sqrt(ef * es) if (fmt and s) else ((ef or es) * 0.6 if (fmt or s) else 0.6)
        if dd:
            score = max(score, min(float(dd["x"]), 6.0) * 1.8)
        if lk:
            score = max(score, min(float(lk["x"]), 6.0) * 1.6)
        if nn:
            score *= 1 + 0.06 * min(float(nn.get("o") or 0), 10)    # what the niche rewards right now
        if relation == "same channel":
            score *= 0.85
        if swing:
            score *= 0.5
        idea = {
            "title": title[:110],
            "title_en": re.sub(r"\s+", " ", str(raw.get("title_en") or "")).strip()[:140],
            "format": _side(fmt),
            "subject": _side(s),
            "borrowed": ({"title": x["t"], "channel": x["ch"], "id": x["id"], "outlier": x["o"], "views": x["v"],
                          "shape": str(raw.get("shape") or "")[:160]} if x and not fmt else None),
            "timely": ({"title": nn["t"], "channel": nn["ch"], "id": nn["id"], "outlier": nn["o"], "views": nn["v"]}
                       if nn else None),
            "double_down": ({"title": dd["t"], "x": dd["x"], "views": dd["v"], "id": dd.get("id", ""),
                             "date": dd.get("d", "")} if dd else None),
            "linked": ({"title": lk["t"], "x": lk["x"], "views": lk["v"], "id": lk.get("id", ""),
                        "channel": lk["channel"], "channel_id": lk.get("cid", ""), "lang": lk.get("lang", "")}
                       if lk else None),
            "relation": relation,
            "source": source,
            "verdict": "swing" if swing else "bet",
            "group": re.sub(r"\s+", " ", str(raw.get("group") or "")).strip()[:40],
            "story": _untag(str(raw.get("story") or "").strip(), outliers, niche, linked, formats, subjects)[:600],
            "why": _untag(str(raw.get("why") or raw.get("survives") or "").strip(), outliers, niche, linked, formats,
                          subjects)[:600],
            "score": round(score, 3),
        }
        if loose:
            idea["loose_format"] = loose
        ideas.append(idea)
        seen.append(title)
    ideas.sort(key=lambda i: (i["verdict"] != "bet", -i["score"]))
    for extra in ideas[max(1, n):]:
        cut.append({"title": extra["title"], "why": "not among the best of the day"})
    return ideas[:max(1, n)], cut


# ── Claude ─────────────────────────────────────────────────────────────────────────────────────

def _claude(prompt: str, say=print) -> tuple:
    """(text, model). The engine's own Claude call: the scripts' provider and model unless IDEATION_MODEL /
    IDEATION_PROVIDER say otherwise. Imported here, in the scan's own process, never in the app's."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import make_video as mv
    model = (os.environ.get("IDEATION_MODEL") or getattr(mv, "SCRIPT_MODEL", "") or "claude-sonnet-5").strip()
    provider = (os.environ.get("IDEATION_PROVIDER") or getattr(mv, "SCRIPT_PROVIDER", "") or "").strip() or None
    try:
        return mv.claude(prompt, model, max_tokens=16000, provider=provider), model
    except SystemExit as ex:                       # the engine ends a job this way when every provider failed
        raise IdeationError(f"Claude did not answer: {str(ex)[:220]}")


# ── a scan ─────────────────────────────────────────────────────────────────────────────────────

def previous_ideas(cid: str, days_back: int = 30) -> list:
    out = []
    cutoff = (_dt.date.today() - _dt.timedelta(days=days_back)).isoformat()
    for d in days(cid, limit=days_back + 2):
        if (d.get("date") or "") < cutoff:
            continue
        for i in d.get("ideas") or []:
            out.append({"title": i.get("title", ""), "format": ((i.get("format") or {}).get("name") or ""),
                        "subject": ((i.get("subject") or {}).get("name") or "")})
    return out


class _Lock:
    """One scan at a time on this computer: they share Algrow's per-minute limit and Claude."""

    def __init__(self, say):
        self.say, self.held = say, False

    def __enter__(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        waited = False
        t0 = time.time()
        while True:
            try:
                fd = os.open(str(SCAN_LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, json.dumps({"pid": os.getpid(), "at": time.time()}).encode())
                os.close(fd)
                self.held = True
                return self
            except FileExistsError:
                held = _read_json(SCAN_LOCK, {}) or {}
                if not pid_alive(held.get("pid")) or time.time() - float(held.get("at") or 0) > 3600:
                    try:
                        SCAN_LOCK.unlink()
                    except OSError:
                        pass
                    continue
                if not waited:
                    self.say("waiting for another channel's scan to finish…")
                    waited = True
                if time.time() - t0 > 45 * 60:
                    raise IdeationError("Another scan has been running for 45 minutes — try again later.")
                time.sleep(5)

    def __exit__(self, *a):
        if self.held:
            try:
                SCAN_LOCK.unlink()
            except OSError:
                pass


def scan(cid_or_link: str, n: int = None, say=print, if_due: bool = False, extra: str = "") -> dict:
    """Read one channel and add a batch of ideas to today's file. → the day's file. if_due (the daily timer): give up
    quietly when the channel got today's ideas while this scan waited for its turn (two Frontiers on one computer)."""
    e = env()
    research = Research(e, say=say)
    if not research.names:
        raise IdeationError("Ideation reads YouTube through Algrow or NexLev — add ALGROW_API_KEY, or connect NexLev "
                            "(Connect NexLev or NEXLEV_API_KEY) in Models & Keys.")
    cid = cid_or_link if ok_id(cid_or_link) else research.run("resolve", cid_or_link)
    folder = chan_dir(cid)
    folder.mkdir(parents=True, exist_ok=True)
    state = {"state": "running", "pid": os.getpid(), "started": time.time(), "step": "Starting", "error": ""}

    def step(text: str) -> None:
        state["step"] = text
        state["updated"] = time.time()
        _write_json(folder / "scan.json", state)
        say(f"· {text}")

    step("Waiting for the scan before it")
    try:
        with _Lock(say):
            if if_due and ((meta(cid).get("last_scan") or {}).get("date") == today()):
                state.update(state="done", step="Done", finished=time.time(), error="", added=0, date=today())
                _write_json(folder / "scan.json", state)
                say("today's ideas are already here")
                return _read_json(day_file(cid, today()), {}) or {}
            return _scan(cid, n, research, step, say, state, extra)
    except BaseException as ex:                                  # noqa: BLE001 - the page has to hear why
        state.update(state="error", error=(str(ex) or ex.__class__.__name__)[:400], finished=time.time(),
                     kind=getattr(ex, "kind", ""))
        _write_json(folder / "scan.json", state)
        raise


def _scan(cid, n, research, step, say, state, extra: str = "") -> dict:
    folder = chan_dir(cid)
    ch = channel(cid)
    n = max(3, min(25, int(n or ch.get("ideas") or IDEAS_PER_DAY)))

    step("Reading the channel")
    m = meta(cid)
    try:
        m.update(research.run("about", cid))
        _write_json(folder / "meta.json", m)
    except SourceError as ex:
        if ex.kind in ("auth", "daily_limit", "credits") or not m:
            raise
        say(f"  (the About page did not come: {ex} — using what was read before)")
    vids = research.run("channel_videos", cid)
    _write_json(folder / "data" / "videos.json", vids)
    own = own_read(vids)
    own_titles = [v["t"] for v in vids]

    step("Working out the niche in English")
    brief = niche_brief(m, vids, say=say)
    if brief:
        m["niche"] = brief
        if brief.get("language") and not m.get("detected_language"):
            m["detected_language"] = brief["language"]     # the first scan of a Polish channel already reads English
        _write_json(folder / "meta.json", m)
    links = {x for x in (ch.get("links") or []) if ok_id(x)}

    step("Finding the niche's outliers on English YouTube")
    rows = []
    if brief:
        try:
            rows = research.run("english_niche", brief.get("queries") or [], links | {cid}, say=say)
        except SourceError as ex:
            if ex.kind in ("auth", "daily_limit", "credits"):
                raise
            say(f"  (the English niche was skipped: {ex})")
    if not rows:
        try:                                     # no English searches: the search seeded with the own titles
            rows = research.run("niche_search", cid)
        except SourceError as ex:
            if ex.kind in ("auth", "daily_limit", "credits"):
                raise
            say(f"  (niche search skipped: {ex})")
    niche = niche_outliers(rows) if brief.get("queries") else niche_now(rows)

    step("Reading the English channels closest to the niche")
    english = language_of(cid, ch, m) == "English"
    pulls = {"formats": None, "subjects": None}
    if english and research.has("channel_ideas"):
        # an English channel has its own peers on Algrow; another language reads the English niche (proxies below)
        for kind in ("formats", "subjects"):
            try:
                pulls[kind] = research.run("channel_ideas", cid, kind)
            except SourceError as ex:
                if ex.kind != "not_enough":
                    raise
        if (pulls["formats"] is None or pulls["subjects"] is None) and not m.get("ingested_at") \
                and research.has("ingest"):
            step("Asking Algrow to read this channel first (takes a minute or two)")
            m["ingested_at"] = time.time()
            _write_json(folder / "meta.json", m)
            try:
                ingested = research.run("ingest", cid, say=say)
            except SourceError:
                ingested = False
            if ingested:
                for kind in ("formats", "subjects"):
                    if pulls[kind] is None:
                        try:
                            pulls[kind] = research.run("channel_ideas", cid, kind)
                        except SourceError as ex:
                            if ex.kind != "not_enough":
                                raise
    learned = []
    if (pulls["formats"] is None or pulls["subjects"] is None) and research.has("channel_ideas"):
        for pid, pname in proxy_channels(rows):
            if pid in links or pid == cid:
                continue
            got = {}
            for kind in ("formats", "subjects"):
                if pulls[kind] is not None and not pulls[kind].get("proxy"):
                    continue                            # the channel's own rows came: only the missing kind
                try:
                    got[kind] = research.run("channel_ideas", pid, kind)
                except SourceError as ex:
                    if ex.kind in ("auth", "daily_limit", "credits"):
                        raise
            if not any((g or {}).get("rows") for g in got.values()):
                continue
            learned.append(pname)
            for kind, g in got.items():
                if pulls[kind] is None:
                    pulls[kind] = {"rows": [], "peer_channels": 0, "peer_videos": 0, "proxy": True}
                if pulls[kind].get("proxy"):
                    have = {r["name"] for r in pulls[kind]["rows"]}
                    pulls[kind]["rows"] += [r for r in g.get("rows") or [] if r["name"] not in have]
                    pulls[kind]["peer_channels"] = max(pulls[kind]["peer_channels"], g.get("peer_channels", 0))
                    pulls[kind]["peer_videos"] = max(pulls[kind]["peer_videos"], g.get("peer_videos", 0))
            if len(learned) >= 2:
                break
        for kind in ("formats", "subjects"):
            if (pulls.get(kind) or {}).get("proxy"):
                pulls[kind]["rows"].sort(key=lambda r: (-r["hit_channels"], -r["median"]))
    thin = ""
    if not (pulls["formats"] or {}).get("rows") and not (pulls["subjects"] or {}).get("rows"):
        thin = ("Algrow holds no channel close enough to this one, so there are no FORMATS/SUBJECTS today — lean on "
                "OWN OUTLIERS, the channel's own hits and NICHE OUTLIERS." if "algrow" in research.live else
                "Today's research came from NexLev, which has no FORMATS/SUBJECTS rows — lean on OWN OUTLIERS, the "
                "channel's own hits and NICHE OUTLIERS.")
    formats = (pulls["formats"] or {}).get("rows") or []
    subjects = (pulls["subjects"] or {}).get("rows") or []
    _write_json(folder / "data" / "formats.json", pulls["formats"] or {})
    _write_json(folder / "data" / "subjects.json", pulls["subjects"] or {})
    for r in formats:
        r["_made"] = made_count(r, own_titles)
    # what the channel already made goes before the model sees it (step 2 of the method); the channel itself and the
    # niche decide, so the peers' rows are only the best 60 of each
    formats_new = [r for r in formats if not r["_made"]][:60]
    subjects_new = [r for r in subjects if not subject_made(r, own_titles)][:60]

    linked = []
    if links:
        step("Checking your linked channels")
        linked = linked_outliers(cid, ch, say=say, research=research)

    step("Finding outliers from other niches")
    try:
        other = research.run("other_niches")
    except SourceError as ex:
        if ex.kind in ("auth", "daily_limit", "credits"):
            raise
        other = []
        say(f"  (other niches skipped: {ex})")

    ch_lang = language_name(ch.get("language", ""))
    known = ch_lang or language_name(m.get("detected_language", ""))
    language = known or "English"
    previous = previous_ideas(cid)
    # a few more than the day keeps: the checks below drop some, and the best n are what stays
    prompt = build_prompt(ch, m, own, formats_new, subjects_new, niche, other, previous, n + 3, language,
                          language_sure=bool(known), thin=thin, brief=brief, linked=linked, extra=extra)
    _write_json(folder / "data" / "prompt.json", {"at": time.time(), "chars": len(prompt), "prompt": prompt})

    step(f"Writing {n} ideas" + (f" in {language}" if known else ""))
    text, model = _claude(prompt, say=say)
    answer = _json_object(text)
    if answer is None:
        say("  the answer was not clean JSON — asking once more")
        text, model = _claude("Turn this into the JSON object it was meant to be. Return ONLY valid JSON, nothing "
                              "else, keeping every field and value:\n\n" + text[:30000], say=say)
        answer = _json_object(text)
    if answer is None:
        raise IdeationError("Claude's answer could not be read as ideas — try New ideas now again.")

    kw = dict(own_rows=own["rows"], outliers=own["outliers"], linked=linked)
    ideas, cut = finish(answer, formats_new, subjects_new, niche, other, own_titles, previous, n, **kw)
    if len(ideas) < max(1, n // 2):
        # most of the answer was repeats or made videos: once more, told exactly which ones not to write again
        step("Writing more ideas — some were repeats")
        rejected = "\n".join(f"- {c['title']} ({c['why']})" for c in cut[-40:])
        text, model = _claude(prompt + f"\n\nTHESE WERE REJECTED — never write them or anything close again:\n"
                              f"{rejected}\n\nWrite {n + 3} other ideas.", say=say)
        again = _json_object(text)
        if again is not None:
            more, cut2 = finish(again, formats_new, subjects_new, niche, other, own_titles,
                                previous + [{"title": i["title"]} for i in ideas], n - len(ideas), **kw)
            ideas, cut = ideas + more, cut + cut2
            answer.setdefault("read", again.get("read") or {})
    if not ideas:
        raise IdeationError("Every idea Claude wrote was a repeat or a video the channel already made — "
                            "try New ideas now again.")
    detected = language_name(str(answer.get("language") or "")) or language_name(str(answer.get("language_code") or ""))
    if detected and not ch_lang:
        m["detected_language"] = detected
    m["last_scan"] = {"date": today(), "at": time.time(), "ideas": len(ideas), "model": model}
    _write_json(folder / "meta.json", m)
    lang_now = ch_lang or detected or language

    f = day_file(cid, today())
    day = _read_json(f, None) or {"date": today(), "ideas": []}
    batch = 1 + max([int(i.get("batch") or 1) for i in day.get("ideas") or []] or [0])
    start = len(day.get("ideas") or [])
    for k, idea in enumerate(ideas):
        idea.update(id=f"{today()}-{start + k + 1:02d}", batch=batch, at=time.time(), language=lang_now)
    day["ideas"] = list(day.get("ideas") or []) + ideas
    rd = answer.get("read") if isinstance(answer.get("read"), dict) else {}
    day.update(language=lang_now, model=model, at=time.time(),
               read={"hits": str(rd.get("hits") or "")[:900], "flops": str(rd.get("flops") or "")[:900],
                     "filter": [str(x)[:200] for x in (rd.get("filter") or [])][:8]},
               cut=(day.get("cut") or []) + cut,
               stats={"own_videos": len(vids), "median_views": own["median_views"],
                      "outliers": len(own["outliers"]), "linked": len(linked),
                      "core": (brief or {}).get("core_short") or "", "core_share": (brief or {}).get("share") or 0,
                      "queries": (brief or {}).get("queries") or [],
                      "formats": len(formats), "formats_untried": len(formats_new),
                      "subjects": len(subjects), "subjects_untried": len(subjects_new),
                      "peer_channels": max((pulls.get(k) or {}).get("peer_channels", 0) for k in pulls),
                      "peer_videos": max((pulls.get(k) or {}).get("peer_videos", 0) for k in pulls),
                      "niche": len(niche), "other": len(other), "thin": bool(thin),
                      "learned_from": learned, "source": research.label(),
                      "dropped": {LABELS.get(k, k): why for k, (_kind, why) in research.dead.items()}})
    _write_json(f, day)
    state.update(state="done", step="Done", finished=time.time(), error="", added=len(ideas), date=today())
    _write_json(folder / "scan.json", state)
    say(f"✓ {len(ideas)} ideas for {m.get('title') or cid} ({lang_now}); cut {len(cut)}")
    return day


def due(on: _dt.datetime = None) -> list:
    """The daily channels with no ideas for today yet (in order), once it is past SCAN_HOUR — a channel that has
    never been scanned is due at once."""
    on = on or _dt.datetime.now()
    hour = int(os.environ.get("IDEATION_HOUR") or SCAN_HOUR)
    out = []
    for c in channels():
        if c.get("daily", True) is False:
            continue
        m = _read_json(ROOT / c["id"] / "meta.json", {}) or {}
        last = ((m.get("last_scan") or {}).get("date")) or ""
        if last == on.date().isoformat():
            continue
        if last and on.hour < hour:
            continue
        out.append(c["id"])
    return out


# ── one title for today (Workflows → "Pick one title") ────────────────────────────────────────

def candidates(cid: str, avoid_made: bool = True, days_back: int = 3) -> list:
    """The ideas still open: today's, or the last few days' when today has none; never a dismissed one, and not one
    already made unless asked."""
    marks = _read_json(chan_dir(cid) / "marks.json", {}) or {}
    out = []
    for d in days(cid, limit=days_back + 1):
        for i in d.get("ideas") or []:
            st = (marks.get(i.get("id")) or {}).get("state")
            if st == "dismissed" or (avoid_made and st == "made"):
                continue
            out.append(i)
        if out and d.get("date") == today():
            break
    return out


def pick_simple(cid: str, strategy: str = "best", avoid_made: bool = True):
    """The top-ranked bet — or, for 'outlier' / 'linked', the best idea of that kind (the best of all when none)."""
    cands = candidates(cid, avoid_made)
    pool = ([i for i in cands if i.get("double_down")] if strategy == "outlier" else
            [i for i in cands if i.get("linked")] if strategy == "linked" else []) or cands
    if not pool:
        return None
    best = sorted(pool, key=lambda i: (i.get("verdict") != "bet", -float(i.get("score") or 0)))[0]
    why = {"outlier": "it doubles down on an outlier", "linked": "it blew up on a linked channel"}.get(strategy,
                                                                                                     "the top-ranked bet")
    return {**best, "reason": why}


PICK_PROMPT = """\
You choose the ONE video a YouTube channel makes today, from the ideas below. Read its latest uploads first: how each
is doing (x = views as a multiple of the channel's median; the newest are still growing).

Choose the idea that is most likely to over-perform NOW:
- prefer a bet over a swing, and an idea that doubles down on an outlier or on what the latest uploads show is working;
- never the same subject, person or angle as one of the last five uploads (the audience just had it);
- if the newest upload is clearly taking off, its topic family is a strong pick — with a different subject.
Answer in English, JSON only: {"id": "<the idea id>", "reason": "1-2 sentences: why this one today"}
"""


def pick_smart(cid: str, avoid_made: bool = True, say=print, extra: str = "", strategy: str = "smart"):
    """Claude reads the channel's latest uploads and the open ideas and picks one (falls back to the top bet).
    extra: the Workflows block's instructions for the pick; strategy outlier / linked: Claude picks among those."""
    cands = candidates(cid, avoid_made)
    if strategy in ("outlier", "linked"):
        cands = [i for i in cands if i.get("double_down" if strategy == "outlier" else "linked")] or cands
    cands = cands[:25]
    if not cands:
        return None
    vids = _read_json(chan_dir(cid) / "data" / "videos.json", []) or []
    own = own_read(vids) if vids else {"recent": [], "outliers": []}
    lines = [PICK_PROMPT, ""]
    if (extra or "").strip():
        lines += ["THE CREATOR'S INSTRUCTIONS FOR TODAY'S PICK — FOLLOW THEM ABOVE THE RULES ABOVE:",
                  extra.strip()[:1500], ""]
    lines += ["LATEST UPLOADS (date | views | x | title):"]
    lines += [f"{r.get('d') or '?'} | {_k(r['v'])} | {r['x']}x | {r['t']}" for r in own["recent"][:12]] or ["(none)"]
    lines += ["", "OUTLIERS (x | title):"] + ([f"{r['x']}x | {r['t']}" for r in own["outliers"][:6]] or ["(none)"])
    lines += ["", "IDEAS (id | bet or swing | title | why):"]
    lines += [f"{i['id']} | {i.get('verdict')} | {i.get('title')}" + (f" ({i['title_en']})" if i.get("title_en") else "")
              + f" | {i.get('why') or ''}" for i in cands]
    try:
        text, _ = _claude("\n".join(lines), say=say)
        d = _json_object(text) or {}
    except IdeationError as ex:
        say(f"  (smart pick failed: {ex})")
        d = {}
    chosen = next((i for i in cands if i.get("id") == str(d.get("id") or "").strip()), None)
    if not chosen:
        return pick_simple(cid, strategy if strategy in ("outlier", "linked") else "best", avoid_made)
    return {**chosen, "reason": str(d.get("reason") or "").strip()[:400] or "the best fit for today"}



# ── an idea → a video on the render farm ───────────────────────────────────────────────────────

def _ext_register(run_id: str, spec: dict, log: Path) -> None:
    """Show the render in In Progress (app.py's external runs), with a bar that follows the farm's log."""
    try:
        _write_json(EXT_RUNS / f"ideation-{run_id}.json", {
            "slug": spec["slug"], "title": spec["title"], "style": spec.get("style", ""), "started": time.time(),
            "logs": [{"path": str(log)}],
            "marks": [[r"preparing", 0.05], [r"(?m)^\s*script", 0.12], [r"voice", 0.2], [r"bundle|code", 0.3],
                      [r"▶ ", 0.4], [r"\d+ min ", 0.5], [r"render", 0.6], [r"upload", 0.9]],
            "done_mark": r"(?m)^1/1 rendered",
            "error_mark": r"(?m)^(✗ .*|0/1 rendered.*|IDEATION ERROR: .*)$",
        })
    except OSError:
        pass


def _rehydrate(say) -> None:
    """macOS with the Desktop in iCloud: on a nearly full disk the system evicts Frontier's own files ("dataless"),
    and the farm reads all of them to pack the code it sends up. One read at a time fetches them one by one, for
    hours; asking for every missing file at once (brctl download) takes a minute or two."""
    import shutil
    import subprocess
    if sys.platform != "darwin" or not shutil.which("brctl"):
        return
    skip = {"output", "samples", "learned", "__pycache__", "farm_queue", "uploads", "node_modules"}
    todo = []
    for root, dirs, files in os.walk(HERE):
        dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".") and not (root == str(HERE) and d.startswith("_"))]
        for f in files:
            path = os.path.join(root, f)
            try:
                if getattr(os.lstat(path), "st_flags", 0) & 0x40000000:      # SF_DATALESS: the bytes are in iCloud
                    todo.append(path)
            except OSError:
                pass
    if not todo:
        return
    say(f"  {len(todo)} Frontier files are only in iCloud — downloading them first")
    for i in range(0, len(todo), 50):
        try:
            subprocess.run(["brctl", "download", *todo[i:i + 50]], capture_output=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            return
    t0 = time.time()
    left = todo
    while time.time() - t0 < 900:
        left = [x for x in left if os.path.exists(x) and getattr(os.lstat(x), "st_flags", 0) & 0x40000000]
        if not left:
            say("  every file is back on this computer")
            return
        time.sleep(5)
    say(f"  {len(left)} files are still coming down — the upload reads them as it goes")


def make(ticket_path: str) -> int:
    """One idea, start to finish: the script, the voice and the plan here, the render on a rented machine."""
    t = _read_json(Path(ticket_path), None)
    if not isinstance(t, dict) or not t.get("run_id"):
        print("IDEATION ERROR: not a ticket")
        return 2
    run_id = re.sub(r"[^\w-]", "", str(t["run_id"]))[:60]
    run_f = RUNS / f"{run_id}.json"

    def st(**kw) -> None:
        cur = _read_json(run_f, {}) or {}
        cur.update(kw, updated=time.time(), pid=os.getpid())
        _write_json(run_f, cur)

    outcome = {"done": False, "summary": ""}

    def say(line) -> None:
        line = str(line)
        print(line, flush=True)
        if re.match(r"^\d+/\d+ rendered", line.strip()):
            outcome["summary"] = line.strip()
            outcome["done"] = line.strip().startswith("1/1")
        elif line.startswith(("▶", "✓", "✗")) or re.match(r"^\s+\S+\s+\d+ min", line):
            st(line=line.strip()[:200])

    os.environ.update(env())                      # .env as it is now: the farm reads its keys from the environment
    lang = language_name(t.get("language") or "")
    if lang:
        os.environ["FRONTIER_LANGUAGE"] = lang      # the script, graphics and captions speak the channel's language
    else:
        os.environ.pop("FRONTIER_LANGUAGE", None)
    try:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        from farm import farm as farmlib
        from farm import spec as jobspec
        from farm.config import Config
        cfg = Config()
        miss = cfg.missing_for_mac() + cfg.missing_for_render()
        if miss:
            raise IdeationError("Cloud render is not set up — missing " + "; ".join(miss[:4]))
        spec = jobspec.build(
            t["title"], t["style"], minutes=max(1, min(60, int(t.get("minutes") or 10))),
            extra=str(t.get("extra") or "")[:4000], thumb_count=2, burn_subs=True, force=False,
            features=t.get("features") or None, auto_style=t.get("auto_style"),
            avatar_id=str(t.get("avatar_id") or ""), avatar_s=float(t.get("avatar_s") or 0),
            avatar_count=int(t.get("avatar_count") or 1),
            steps=["video", "thumbnail"] if t.get("thumb", True) else ["video"])
        st(state="preparing", slug=spec["slug"], step="Writing the script and the voiceover on this computer")
        done = farmlib.finished_already(spec["slug"])
        if done is not None:
            raise IdeationError(f"This title is already a finished video ({done.name}) — change the title a little.")
        _ext_register(run_id, spec, RUNS / f"{run_id}.log")
        _rehydrate(say)
        say(f"preparing {spec['title']!r} here ({lang or 'the style’s language'})")
        spec["script_text"] = farmlib.write_script_here(spec, sink=say)
        if not spec["script_text"]:
            say("  (no script came out here — the machine writes it)")
        bad = jobspec.problems(spec)
        if bad:
            raise IdeationError("; ".join(bad))
        if lang:
            # after preparing: assets.prepare hands every spec key to run_custom, which has no `env`
            spec["env"] = {"FRONTIER_LANGUAGE": lang}
        _write_json(RUNS / f"{run_id}.spec.json", spec)
        st(state="rendering", step="Rendering on a cloud machine — it switches itself off when the video is up",
           words=len((spec.get("script_text") or "").split()))
        farmlib.run_queue(cfg, [spec], 1, sink=say)
        if outcome["done"]:
            st(state="done", step="Finished — the video is in Cloud Render", finished=time.time())
            return 0
        raise IdeationError(f"The cloud machine did not finish the video ({outcome['summary'] or 'no result'}) — "
                            "the log on Cloud Render says why.")
    except BaseException as ex:                                  # noqa: BLE001 - the page has to hear why
        msg = (str(ex) or ex.__class__.__name__)[:400]
        print(f"IDEATION ERROR: {msg}", flush=True)
        st(state="error", error=msg, finished=time.time())
        return 1


# ── command line ───────────────────────────────────────────────────────────────────────────────

def _nice() -> None:
    try:
        if hasattr(os, "nice"):
            os.nice(10)
    except OSError:
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ideation.py", description="New video ideas for your channels, every day.")
    sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("scan", help="read one channel and write today's ideas")
    a.add_argument("channel")
    a.add_argument("-n", type=int, default=0, help="how many ideas (default: the channel's setting, else 10)")
    a.add_argument("--if-due", action="store_true", help="only when the channel has no ideas for today yet")
    a.add_argument("--extra", default="", help="extra instructions for this scan's ideas (on top of the channel's)")
    sub.add_parser("due", help="scan every daily channel with no ideas for today yet")
    b = sub.add_parser("make", help="one idea: the script here, the render on the farm")
    b.add_argument("ticket")
    sub.add_parser("list", help="the channels and their last scan")
    c = sub.add_parser("pick", help="the one title to make today (prints PICK {json})")
    c.add_argument("channel")
    c.add_argument("--any", action="store_true", help="ideas already made may be picked too")
    c.add_argument("--strategy", default="smart", choices=["smart", "best", "outlier", "linked"])
    c.add_argument("--extra", default="", help="instructions Claude follows when it picks (any strategy)")
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles
    except (AttributeError, ValueError):
        pass
    if args.cmd == "scan":
        _nice()
        try:
            scan(args.channel, n=args.n or None, if_due=args.if_due, extra=args.extra)
            return 0
        except Exception as ex:                                  # noqa: BLE001
            print(f"IDEATION ERROR: {ex}", flush=True)
            return 1
    if args.cmd == "due":
        _nice()
        bad = 0
        for cid in due():
            try:
                scan(cid, if_due=True)
            except Exception as ex:                              # noqa: BLE001
                print(f"IDEATION ERROR ({cid}): {ex}", flush=True)
                bad += 1
        return 1 if bad else 0
    if args.cmd == "make":
        _nice()
        return make(args.ticket)
    if args.cmd == "pick":
        _nice()
        got = (pick_smart(args.channel, not args.any, extra=args.extra, strategy=args.strategy)
               if args.strategy == "smart" or args.extra.strip()
               else pick_simple(args.channel, args.strategy, not args.any))
        print("PICK " + json.dumps({k: (got or {}).get(k, "") for k in ("id", "title", "title_en", "why", "story",
                                                                           "language", "reason")}, ensure_ascii=False)
              if got else "PICK {}", flush=True)
        return 0 if got else 1
    if args.cmd == "list":
        for c in channels():
            m = meta(c["id"])
            last = (m.get("last_scan") or {})
            print(f"{c['id']}  {m.get('title') or c.get('link')}  [{language_of(c['id'], c, m)}]  "
                  f"last scan {last.get('date') or 'never'}  daily={'on' if c.get('daily', True) else 'off'}")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
