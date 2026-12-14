"""ytdata.py — what Frontier reads about a YouTube channel, from the best source this computer has.

Robin, 2026-10-15 (Translate a channel): "you will go to their MCP. Use any MCP or any YouTube data that they need. They
will need Algrow or NexLev MCP for this feature, or for ideation too." YouTube itself refuses this computer more and more
often ("Sign in to confirm you're not a bot"), so the sources are tried in this order:

    1. Algrow's REST API     ALGROW_API_KEY — ideation.py's client: resolve, about, every long upload, transcripts
    2. NexLev's MCP server   nexlev.py, straight from Frontier (no Claude Code): NEXLEV_API_KEY or the NexLev sign-in
                             (Models & Keys → Connect NexLev, every NexLev plan) — about, videos, transcripts, watching
                             (Robin 10-22: "přidej nexlev mcp jako alternativu na algrow"; Algrow's credits ran out)
    3. NexLev's REST API     NEXLEV_API_KEY (Bearer) — https://prod.dashboard.nexlev.io/api/external/…  (1 quota a call;
                             Pro has 200 a month, so it only answers when the MCP's daily allowance is used up)
    4. Wagami                WAGAMI_API_KEY (wagami.py)
    5. an MCP in the user's own Claude Code — NexLev's or Algrow's: `claude -p` with ONLY that server's tools allowed,
       answering in JSON
    6. YouTube directly      yt-dlp (channels.read_channel) — free, blocked often
    YT_DATA_PROVIDER (Models & Keys → YouTube data) = nexlev | algrow puts that one first; the rest still take over.

    read_channel(link, say)            → one dict, the same shape whichever source answered (see _channel_shape)
    transcript(vid, work, say)         → what is said in a video, plain text ("" when no source has it)
    watch(vid, prompt, span, say)      → (what a video model saw in it, who watched): Gemini / OpenLux (free tier first),
                                         then NexLev's MCP watch tool, then Algrow's analyze-video (credits, opt-in)
    status()                           → which sources are connected — the chips on the Translate page
    save_key(provider, key)            → NEXLEV_API_KEY / ALGROW_API_KEY into .env

Nothing here renders or writes outside ~/.frontier/cache (the MCP check's answer).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = Path.home() / ".frontier" / "cache"
MCP_FILE = CACHE / "mcp_servers.json"
MCP_TTL_S = 3600
UA = {"User-Agent": "Mozilla/5.0 (Frontier YouTube data)"}

NEXLEV_BASE = (os.environ.get("NEXLEV_BASE") or "https://prod.dashboard.nexlev.io").rstrip("/")
NEXLEV_MCP_URL = "https://prod.dashboard.nexlev.io/api/claude-mcp"
NEXLEV_MCP_ADD = f"claude mcp add -s user --transport http nexlev {NEXLEV_MCP_URL}"
NEXLEV_KEY_URL = "https://dashboard.nexlev.io/nexlev-api/create-api-key"
ALGROW_KEY_URL = "https://go.algrow.online/tool"

LABEL = {"nexlev": "NexLev API", "algrow": "Algrow", "nexlev_direct": "NexLev MCP",
         "nexlev_mcp": "NexLev MCP (Claude Code)", "algrow_mcp": "Algrow MCP (Claude Code)",
         "youtube": "YouTube (yt-dlp)", "wagami": "Wagami"}
SHORT_S = 70                                   # a video this short is a Short, never "a long video"


class DataError(RuntimeError):
    """A source that cannot answer, worded for the page. kind: auth | quota | not_found | down | none | error."""

    def __init__(self, msg: str, kind: str = "error"):
        super().__init__(msg)
        self.kind = kind


def log(msg: str) -> None:
    print(msg, flush=True)


def env() -> dict:
    """The keys as they are now: the environment overlaid with Frontier's .env read fresh (a key pasted a minute ago
    works without a restart)."""
    try:
        import features
        return features._env()
    except Exception:                                        # noqa: BLE001
        out = dict(os.environ)
        try:
            for line in (HERE / ".env").read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    v = v.strip().strip('"').strip("'")
                    if v:
                        out[k.strip()] = v
        except OSError:
            pass
        return out


def nexlev_key(e: dict = None) -> str:
    return str((e if e is not None else env()).get("NEXLEV_API_KEY") or "").strip()


def algrow_key(e: dict = None) -> str:
    return str((e if e is not None else env()).get("ALGROW_API_KEY") or "").strip()


def nexlev_signed_in() -> bool:
    """The NexLev sign-in (Models & Keys → Connect NexLev) is on this computer (~/.frontier/nexlev.json)."""
    try:
        import nexlev
        return nexlev.signed_in()
    except Exception:                                        # noqa: BLE001
        return False


def nexlev_ready(e: dict = None) -> str:
    """How NexLev's MCP server can be asked straight from Frontier: "key" | "signin" | ""."""
    return "key" if nexlev_key(e) else "signin" if nexlev_signed_in() else ""


def preferred(e: dict = None) -> str:
    """The YouTube data source picked in Models & Keys (YT_DATA_PROVIDER): "nexlev" | "algrow" | "" (automatic)."""
    p = str((e if e is not None else env()).get("YT_DATA_PROVIDER") or "").strip().lower()
    return p if p in ("nexlev", "algrow") else ""


def _read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, obj) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# LINKS
# ══════════════════════════════════════════════════════════════════════════════════════════════════
_UC = re.compile(r"(UC[\w-]{22})")
_VID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})")


def video_id(s: str) -> str:
    m = _VID.search(s or "")
    return m.group(1) if m else ""


def resolve(link: str) -> dict:
    """Whatever was pasted (a channel link, @handle, UC id or one of its videos) → {"uc", "handle", "url"}, as far as
    can be told without a key: a video asks YouTube's oEmbed (no key, rarely refused) whose channel it is."""
    s = (link or "").strip()
    if not s:
        raise DataError("Paste the channel's link — youtube.com/@name, or one of its videos.", "not_found")
    m = _UC.search(s)
    if m and ("/channel/" in s or s.startswith("UC")):
        return {"uc": m.group(1), "handle": "", "url": f"https://www.youtube.com/channel/{m.group(1)}"}
    h = re.search(r"(?:youtube\.com/)?(@[\w.\-]{2,})", s)
    if h:
        return {"uc": "", "handle": h.group(1), "url": f"https://www.youtube.com/{h.group(1)}"}
    lg = re.search(r"youtube\.com/(c|user)/([\w.\-]+)", s)
    if lg:
        url = f"https://www.youtube.com/{lg.group(1)}/{lg.group(2)}"
        return {"uc": _uc_from_page(url), "handle": "", "url": url}
    vid = video_id(s)
    if vid:
        import requests
        try:
            r = requests.get("https://www.youtube.com/oembed", headers=UA, timeout=15,
                             params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"})
            author = str((r.json() or {}).get("author_url") or "") if r.ok else ""
        except Exception:                                    # noqa: BLE001
            author = ""
        if author:
            got = resolve(author)
            got["video"] = vid
            return got
        raise DataError("That video's channel could not be found — paste the channel's own link (youtube.com/@name).",
                        "not_found")
    if re.fullmatch(r"[\w.\-]{3,}", s):
        return {"uc": "", "handle": "@" + s, "url": f"https://www.youtube.com/@{s}"}
    raise DataError("That isn't a YouTube channel link — paste youtube.com/@name or one of its videos.", "not_found")


def _uc_from_page(url: str) -> str:
    """The channel id in the channel page's own HTML (no key; YouTube's consent page skipped with its cookies)."""
    import requests
    try:
        r = requests.get(url, headers={**UA, "Accept-Language": "en"}, timeout=20,
                         cookies={"CONSENT": "YES+cb", "SOCS": "CAI"})
        for rx in (r'"externalId":"(UC[\w-]{22})"', r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                   r'"channelId":"(UC[\w-]{22})"'):
            m = re.search(rx, r.text or "")
            if m:
                return m.group(1)
    except Exception:                                        # noqa: BLE001
        pass
    return ""


def bigger_picture(url: str, px: int = 800) -> str:
    """A yt3 profile picture at `px` (YouTube's =s<px> suffix)."""
    if not url:
        return ""
    if re.search(r"=s\d+", url):
        return re.sub(r"=s\d+[^/]*$", f"=s{px}-c-k-c0x00ffffff-no-rj", url)
    return url


def _int(v):
    """'1,234,567 views' / '1.2M' / 1234 / {'raw': 1234} → 1234567 … (None when there is no number)."""
    if isinstance(v, dict):
        v = v.get("raw") if v.get("raw") is not None else v.get("value")
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v or "").strip().lower().replace(",", "").replace(" ", " ")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([kmb])?\b", s)
    if not m:
        return None
    n = float(m.group(1)) * {"k": 1e3, "m": 1e6, "b": 1e9}.get(m.group(2) or "", 1)
    return int(n)


def _secs(v):
    """'2:37' / '1:02:03' / 157 / 'PT2M37S' → seconds (None when unknown)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v)
    s = str(v or "").strip()
    if re.fullmatch(r"\d+(:\d{1,2}){1,2}", s):
        n = 0
        for part in s.split(":"):
            n = n * 60 + int(part)
        return n
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s)
    if m and any(m.groups()):
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)
    return int(s) if s.isdigit() else None


def _date(v) -> str:
    s = str(v or "")[:10]
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else ""


def _channel_shape(**kw) -> dict:
    """The one shape every source answers in."""
    vids, seen = [], set()
    for v in kw.get("videos") or []:
        vid = str(v.get("id") or "")
        if len(vid) != 11 or vid in seen:
            continue
        seen.add(vid)
        dur = v.get("duration")
        if isinstance(dur, int) and 0 < dur < SHORT_S:
            continue                                         # a Short
        vids.append({"id": vid, "title": re.sub(r"\s+", " ", str(v.get("title") or "")).strip()[:200],
                     "views": v.get("views") if isinstance(v.get("views"), int) else None,
                     "date": _date(v.get("date")), "duration": dur if isinstance(dur, int) else None})
    kws = kw.get("keywords") or []
    if isinstance(kws, str):
        kws = [k.strip('" ') for k in re.findall(r'"[^"]+"|\S+', kws)]
    uc = str(kw.get("uc") or "")
    return {"uc": uc, "url": f"https://www.youtube.com/channel/{uc}" if uc else str(kw.get("url") or ""),
            "title": str(kw.get("title") or "")[:120], "handle": str(kw.get("handle") or "")[:80],
            "description": str(kw.get("description") or "")[:5000],
            "subs": kw.get("subs") if isinstance(kw.get("subs"), int) else None,
            "avatar": bigger_picture(str(kw.get("avatar") or "")), "banner": str(kw.get("banner") or ""),
            "keywords": [str(k)[:60] for k in kws if str(k).strip()][:30], "country": str(kw.get("country") or "")[:60],
            "joined": _date(kw.get("joined")), "video_count": kw.get("video_count") if isinstance(kw.get("video_count"), int) else None,
            "videos": vids, "provider": kw.get("provider") or "", "provider_label": LABEL.get(kw.get("provider") or "", ""),
            "read_at": time.time()}


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# NEXLEV — REST (https://docs.nexlev.io/docs/api/quickstart): Authorization: Bearer <key>; 1 quota a call
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _nexlev(path: str, params: dict, key: str, timeout: int = 60, tries: int = 3):
    import requests
    if not key:
        raise DataError("No NexLev API key.", "auth")
    last = ""
    for attempt in range(max(1, tries)):
        try:
            r = requests.get(f"{NEXLEV_BASE}{path}", params=params, timeout=timeout,
                             headers={"Authorization": f"Bearer {key}", **UA})
        except Exception as e:                               # noqa: BLE001
            last = f"network: {e.__class__.__name__}"
            time.sleep(4 * (attempt + 1))
            continue
        try:
            data = r.json()
        except ValueError:
            data = None
        msg = ""
        if isinstance(data, dict):
            msg = str(data.get("details") or data.get("error") or data.get("message") or data.get("msg") or "")[:200]
        if r.status_code in (401, 403):
            raise DataError(f"NexLev did not accept the API key ({msg or r.status_code}) — check it in Models & Keys.",
                            "auth")
        if r.status_code == 429:
            raise DataError("NexLev's API quota is used up for now" + (f" ({msg})" if msg else "") +
                            " — it comes back with your plan's cycle; Algrow or the NexLev MCP can read the channel instead.",
                            "quota")
        if r.status_code == 404:
            raise DataError(msg or "NexLev doesn't know that channel or video.", "not_found")
        if r.status_code >= 500:
            last = f"HTTP {r.status_code} {msg}".strip()
            time.sleep(6 * (attempt + 1))
            continue
        if r.status_code != 200:
            raise DataError(f"NexLev answered HTTP {r.status_code}" + (f": {msg}" if msg else ""), "error")
        if isinstance(data, dict) and data.get("error") and not data.get("data") and not data.get("channelId"):
            raise DataError(f"NexLev: {msg}", "error")
        return data
    raise DataError(f"NexLev is not answering right now ({last}).", "down")


def _nexlev_rows(items) -> list:
    out = []
    for x in items or []:
        if not isinstance(x, dict):
            continue
        out.append({"id": x.get("videoId") or x.get("id"), "title": x.get("title"), "views": _int(x.get("viewCount")),
                    "date": x.get("publishDate") or x.get("publishedAt"),
                    "duration": _secs(x.get("lengthSeconds") or x.get("lengthText"))})
    return out


def _first_url(pics) -> str:
    if isinstance(pics, list):
        best = sorted((p for p in pics if isinstance(p, dict) and p.get("url")), key=lambda p: -(p.get("width") or 0))
        return str(best[0]["url"]) if best else ""
    return str(pics or "")


def nexlev_channel(link: str, key: str, say=print, pages: int = 2) -> dict:
    """About + the most popular long videos (two pages) + the newest page: 4 quota."""
    ident = resolve(link)
    params = {"id": ident["uc"]} if ident["uc"] else {"forUsername": ident["handle"]}
    if not ident["uc"] and not ident["handle"]:
        raise DataError("That channel could not be found — paste its youtube.com/@name link.", "not_found")
    say("NexLev: the channel…")
    about = _nexlev("/api/external/channels/about", params, key)
    if not isinstance(about, dict):
        raise DataError("NexLev sent no channel.", "not_found")
    uc = str(about.get("channelId") or ident["uc"] or "")
    if not _UC.fullmatch(uc or ""):
        raise DataError("NexLev doesn't know that channel.", "not_found")
    vids, token = [], ""
    for page in range(max(1, pages)):
        say(f"NexLev: the most popular videos{' (more)' if page else ''}…")
        q = {"id": uc, "sort_by": "popular"}
        if token:
            q["token"] = token
        d = _nexlev("/api/external/channels/videos", q, key)
        vids += _nexlev_rows((d or {}).get("data"))
        token = str((d or {}).get("continuation") or "")
        if not token:
            break
    try:
        say("NexLev: the newest videos…")
        d = _nexlev("/api/external/channels/videos", {"id": uc, "sort_by": "latest"}, key)
        latest = _nexlev_rows((d or {}).get("data"))
    except DataError as e:
        if e.kind in ("auth", "quota"):
            raise
        latest = []
    newest = [v["id"] for v in latest if v.get("id")]
    out = _channel_shape(uc=uc, title=about.get("title"), handle=about.get("channelHandle"),
                         description=about.get("description"), subs=_int(about.get("subscriberCount")),
                         avatar=_first_url(about.get("avatar")), banner=_first_url(about.get("banner")),
                         keywords=about.get("keywords") or [], country=about.get("country"),
                         joined=about.get("joinedDate"), video_count=_int(about.get("videosCount")),
                         videos=latest + vids, provider="nexlev")
    out["newest"] = newest
    return out


def nexlev_transcript(vid: str, key: str) -> str:
    d = _nexlev("/api/external/videos/transcript", {"videoId": vid}, key, timeout=90, tries=2)
    row = d[0] if isinstance(d, list) and d else d if isinstance(d, dict) else {}
    parts = [str(s.get("text") or "") for s in (row.get("transcript") or []) if isinstance(s, dict)]
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# NEXLEV MCP — NexLev's MCP server straight from Frontier (nexlev.py): the API key or the NexLev sign-in, no Claude
# Code in between. Each tool has a daily allowance on the NexLev plan; a used-up one answers "quota" at once.
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _nx():
    import nexlev
    return nexlev


def _nx_error(e) -> DataError:
    kind = {"auth": "auth", "quota": "quota", "not_found": "not_found", "down": "down", "none": "auth"}.get(
        str(getattr(e, "kind", "") or ""), "error")
    return DataError(str(e), kind)


def nexlev_mcp_channel(link: str, say=print, pages: int = 2) -> dict:
    """About + the newest long videos + the most popular ones (sorted by views when the videos tool sorts, else the
    channel's outliers): 4–5 calls of NexLev's daily allowance."""
    nx = _nx()
    ident = resolve(link)
    ref = ident["uc"] or ident["handle"]
    if not ref:
        raise DataError("That channel could not be found — paste its youtube.com/@name link.", "not_found")
    try:
        say("NexLev MCP: the channel…")
        a = nx.about(ref)
        uc = a["uc"]
        say("NexLev MCP: the newest videos…")
        latest = nx.videos(uc, pages=pages)
        popular = []
        if nx.takes("youtube_channel_videos", "sort_by") is not False:
            say("NexLev MCP: the most popular videos…")
            try:
                popular = nx.videos(uc, pages=pages, sort="popular")
            except nx.NexlevError as e:
                if e.kind == "auth":
                    raise
            if [v["id"] for v in popular[:5]] == [v["id"] for v in latest[:5]]:
                popular = []                                 # the sort was ignored: newest first again
        if not popular:
            say("NexLev MCP: the videos that beat the channel's average…")
            try:
                popular = nx.outliers(uc)["rows"]
            except nx.NexlevError as e:
                if e.kind == "auth":
                    raise
                say(f"NexLev MCP: no outliers ({str(e)[:80]}) — the newest videos only")
    except nx.NotConnected as e:
        raise DataError(str(e), "auth")
    except nx.NexlevError as e:
        raise _nx_error(e)
    rows = [{"id": v["id"], "title": v["title"], "views": v["views"], "date": v["date"], "duration": v["duration"]}
            for v in latest + popular if not v.get("short")]
    out = _channel_shape(uc=uc, title=a["title"], handle=a["handle"] or ident["handle"], description=a["description"],
                         subs=a["subs"], avatar=a["avatar"], banner=a["banner"], keywords=a["keywords"],
                         country=a["country"], joined=a["joined"], video_count=a["video_count"], videos=rows,
                         provider="nexlev_direct")
    out["newest"] = [v["id"] for v in latest if not v.get("short")][:15]
    return out


def nexlev_mcp_transcript(vid: str) -> str:
    nx = _nx()
    try:
        return nx.transcript(vid)
    except nx.NotConnected as e:
        raise DataError(str(e), "auth")
    except nx.NexlevError as e:
        raise _nx_error(e)


def nexlev_mcp_watch(vid: str, prompt: str, span=(0, 180)) -> str:
    nx = _nx()
    try:
        return nx.watch(vid, prompt, span)
    except nx.NotConnected as e:
        raise DataError(str(e), "auth")
    except nx.NexlevError as e:
        raise _nx_error(e)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# ALGROW — REST through ideation.py's client (the same key Ideation, voices and pictures use)
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _idea():
    import ideation
    return ideation


def _algrow_call(path: str, key: str, base: str, **kw):
    idea = _idea()
    try:
        return idea.algrow(path, key=key, base=base, **kw)
    except idea.AlgrowError as e:
        kind = {"auth": "auth", "daily_limit": "quota", "credits": "quota", "not_found": "not_found",
                "down": "down"}.get(getattr(e, "kind", ""), "error")
        raise DataError(str(e), kind)


def algrow_channel(link: str, key: str, say=print) -> dict:
    """resolve → about → every long upload with views, dates and lengths (one call, ~10 s for 600 videos)."""
    idea = _idea()
    base = idea._base(env())
    say("Algrow: finding the channel…")
    try:
        uc = idea.resolve(link, key=key, base=base)
    except idea.AlgrowError as e:
        raise DataError(str(e), "auth" if getattr(e, "kind", "") == "auth" else "error")
    except Exception as e:                                   # noqa: BLE001 - IdeationError: not found
        raise DataError(str(e) or "Algrow couldn't find that channel.", "not_found")
    say("Algrow: the channel…")
    a = (_algrow_call(f"/api/channels/{uc}/about", key, base, want="channel") or {}).get("channel") or {}
    say("Algrow: every video with its views…")
    d = _algrow_call(f"/api/channels/{uc}/videos", key, base, params={"limit": 2000}, want="videos", timeout=150)
    vids = []
    for v in d.get("videos") or []:
        if not isinstance(v, dict):
            continue
        vids.append({"id": v.get("video_id"), "title": v.get("title"), "views": _int(v.get("view_count")),
                     "date": str(v.get("published_at") or "")[:10], "duration": _secs(v.get("duration_seconds"))})
    country = a.get("country")
    out = _channel_shape(uc=uc, title=a.get("title"), handle=a.get("handle"), description=a.get("description"),
                         subs=_int(a.get("subscriber_count")), avatar=a.get("avatar_url"), banner=a.get("banner_url"),
                         keywords=a.get("keywords") or "",
                         country=(country.get("name") if isinstance(country, dict) else country) or "",
                         joined=(a.get("joined") or {}).get("iso") if isinstance(a.get("joined"), dict) else a.get("joined"),
                         video_count=_int(a.get("video_count")), videos=vids, provider="algrow")
    out["newest"] = [v["id"] for v in sorted(out["videos"], key=lambda v: v.get("date") or "", reverse=True)[:15]]
    return out


def algrow_transcript(vid: str, key: str) -> str:
    idea = _idea()
    d = _algrow_call(f"/api/videos/{vid}/transcript", key, idea._base(env()), want="", timeout=90, tries=2)
    if not d.get("hasTranscript", True):
        return ""
    return re.sub(r"\s+", " ", str(d.get("text") or "")).strip()


def algrow_watch(vid: str, prompt: str, key: str, say=print, timeout_s: int = 600) -> tuple:
    """Algrow's analyze-video (a video model watches the whole video): (text, credits). Costs credits — about one per
    four minutes of video at the low resolution — so only when the creator has no free watcher."""
    idea = _idea()
    base = idea._base(env())
    d = _algrow_call("/api/analyze-video", key, base, body={"video_url": f"https://www.youtube.com/watch?v={vid}",
                                                            "prompt": prompt[:3900], "media_resolution": "low"},
                     want="job_id", timeout=60, tries=2)
    job, credits = str(d.get("job_id") or ""), d.get("credits_charged")
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        time.sleep(6)
        try:
            s = _algrow_call(f"/api/job-status/{job}", key, base, want="", timeout=30, tries=2)
        except DataError:
            continue
        st = str(s.get("status") or "")
        if st == "completed":
            return str(s.get("analysis_text") or ""), credits
        if st in ("failed", "error", "cancelled"):
            raise DataError(f"Algrow's video analysis failed ({str(s.get('error') or st)[:120]}).", "error")
        say("Algrow is watching the video…")
    raise DataError("Algrow's video analysis took too long.", "down")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# MCP — NexLev's or Algrow's server in the user's own Claude Code
# ══════════════════════════════════════════════════════════════════════════════════════════════════
_MCP = {"rows": None, "at": 0.0, "running": False, "error": ""}
_MCP_LOCK = threading.Lock()


def claude_exe() -> str:
    found = shutil.which("claude")
    if not found:
        for cand in ("/opt/homebrew/bin/claude", "/usr/local/bin/claude", str(Path.home() / ".local/bin/claude"),
                     str(Path.home() / ".claude/local/claude"), os.path.expandvars(r"%USERPROFILE%\.local\bin\claude.exe")):
            if os.access(cand, os.X_OK):
                return cand
    return found or ""


def _kind_of(name: str, url: str) -> str:
    hay = f"{name} {url}".lower()
    return "nexlev" if "nexlev" in hay else "algrow" if "algrow" in hay else ""


def _prefix(name: str) -> str:
    """The tool-name prefix Claude Code gives a server's tools ("claude.ai Nexlev" → mcp__claude_ai_Nexlev)."""
    return "mcp__" + re.sub(r"[^A-Za-z0-9_-]", "_", name)


def _config_servers() -> list:
    """NexLev / Algrow servers in Claude Code's own config (user and this folder's project scope) — instant, no auth
    check: [{"kind", "name", "url", "where"}]."""
    rows = []
    cj = _read_json(Path.home() / ".claude.json", {}) or {}
    blocks = [("user", cj.get("mcpServers") or {})]
    proj = (cj.get("projects") or {}).get(str(HERE)) or {}
    blocks.append(("project", proj.get("mcpServers") or {}))
    blocks.append(("project", (_read_json(HERE / ".mcp.json", {}) or {}).get("mcpServers") or {}))
    for where, servers in blocks:
        for name, cfg in (servers or {}).items():
            url = str((cfg or {}).get("url") or (cfg or {}).get("command") or "")
            kind = _kind_of(name, url)
            if kind:
                rows.append({"kind": kind, "name": name, "url": url, "where": where})
    return rows


def _parse_mcp_list(text: str) -> list:
    """`claude mcp list` lines → [{"kind", "name", "url", "state"}] for NexLev / Algrow servers."""
    rows = []
    for ln in (text or "").splitlines():
        m = re.match(r"^(.+?):\s+(\S+)(?:\s+\((\w+)\))?\s+-\s+(.+)$", ln.strip())
        if not m:
            continue
        name, url, state = m.group(1).strip(), m.group(2), m.group(4).lower()
        kind = _kind_of(name, url)
        if not kind:
            continue
        st = ("connected" if "connected" in state and "tools fetch failed" not in state else
              "needs_auth" if "auth" in state else "failed" if ("fail" in state or "error" in state) else state[:40])
        rows.append({"kind": kind, "name": name, "url": url, "state": st})
    return rows


def _mcp_check() -> None:
    """`claude mcp list` (it health-checks every server, ~30–90 s) → the cache file."""
    exe = claude_exe()
    rows, err = [], ""
    if exe:
        try:
            e = dict(os.environ)
            e.pop("ANTHROPIC_API_KEY", None)
            r = subprocess.run([exe, "mcp", "list"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=150, env=e, cwd=str(HERE))
            rows = _parse_mcp_list(r.stdout)
            if r.returncode != 0 and not rows:
                err = ((r.stderr or "").strip().splitlines() or ["claude mcp list failed"])[-1][:200]
        except subprocess.TimeoutExpired:
            err = "Claude Code took too long to list its MCP servers."
        except OSError as ex:
            err = str(ex)[:200]
    else:
        err = "Claude Code (the `claude` command) is not installed."
    with _MCP_LOCK:
        _MCP.update(rows=rows, at=time.time(), running=False, error=err)
    try:
        _write_json(MCP_FILE, {"rows": rows, "at": time.time(), "error": err})
    except OSError:
        pass


def mcp_status(fresh: bool = False, wait: bool = False) -> dict:
    """{"nexlev": server|None, "algrow": server|None, "checked_at", "checking", "error"} — a server is
    {"name", "url", "where", "state": connected | needs_auth | failed | configured, "prefix"}. The slow `claude mcp list`
    runs in the background when the answer is older than an hour (or `fresh`); `wait` blocks until it is back."""
    with _MCP_LOCK:
        if _MCP["rows"] is None:
            got = _read_json(MCP_FILE, {}) or {}
            _MCP.update(rows=got.get("rows") or [], at=float(got.get("at") or 0), error=got.get("error") or "")
        stale = fresh or time.time() - _MCP["at"] > MCP_TTL_S
        start = stale and not _MCP["running"]
        if start:
            _MCP["running"] = True
    if start:
        th = threading.Thread(target=_mcp_check, daemon=True, name="mcp-list")
        th.start()
        if wait:
            th.join(160)
    elif wait and _MCP["running"]:
        t0 = time.time()
        while _MCP["running"] and time.time() - t0 < 160:
            time.sleep(1)
    with _MCP_LOCK:
        listed = list(_MCP["rows"] or [])
        out = {"checked_at": _MCP["at"], "checking": _MCP["running"], "error": _MCP["error"], "claude": bool(claude_exe())}
    for kind in ("nexlev", "algrow"):
        best = None
        for r in listed:
            if r["kind"] == kind and (best is None or (r["state"] == "connected" and best["state"] != "connected")):
                best = dict(r, where="claude.ai" if r["name"].startswith("claude.ai") else "claude code")
        if best is None:
            cfg = next((r for r in _config_servers() if r["kind"] == kind), None)
            if cfg:
                best = dict(cfg, state="configured")
        if best:
            best["prefix"] = _prefix(best["name"])
        out[kind] = best
    out["direct"] = {"nexlev": nexlev_ready()}                # NexLev's MCP from Frontier itself (nexlev.py)
    return out


def _mcp_usable(s) -> bool:
    return bool(s) and s.get("state") in ("connected", "configured")


def _claude_json(prompt: str, server: dict, minutes: float = 6.0, model: str = "sonnet"):
    """`claude -p` with ONLY this MCP server's tools allowed → the JSON its answer ends with (dict / list / str)."""
    exe = claude_exe()
    if not exe:
        raise DataError("Claude Code is not installed — the MCP is reached through it.", "none")
    cmd = [exe, "-p", prompt, "--output-format", "json", "--no-session-persistence", "--model", model,
           "--permission-mode", "dontAsk", "--allowedTools", server["prefix"], "--max-turns", "18"]
    e = dict(os.environ)
    e.pop("ANTHROPIC_API_KEY", None)                       # the signed-in plan, not an API key left in .env
    cwd = HERE if server.get("where") == "project" else (Path.home() / ".frontier")
    cwd.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=e,
                           cwd=str(cwd), timeout=int(minutes * 60))
    except subprocess.TimeoutExpired:
        raise DataError(f"{server['name']} through Claude Code took more than {minutes:g} minutes.", "down")
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        d = {"result": r.stdout}
    text = str(d.get("result") or "")
    if r.returncode != 0 or d.get("is_error"):
        why = text or ((r.stderr or "").strip().splitlines() or ["no answer"])[-1]
        kind = "auth" if re.search(r"auth|sign.?in|log.?in|unauthori", why, re.I) else "error"
        raise DataError(f"{server['name']} (MCP): {why[:240]}", kind)
    if re.search(r"\b(needs? (authentication|to authenticate)|not authenticated|unauthori[sz]ed)\b", text, re.I) \
            and not re.search(r"[\[{]", text):
        raise DataError(f"{server['name']} needs a sign-in: run `claude`, type /mcp, pick it and Authenticate.", "auth")
    return _json_tail(text)


def _json_tail(text: str):
    """The last JSON object or array in a reply (fences and prose around it ignored); the text when there is none."""
    t = re.sub(r"```(?:json)?", "", text or "")
    for opener, closer in (("{", "}"), ("[", "]")):
        end = t.rfind(closer)
        while end != -1:
            start = t.rfind(opener, 0, end)
            while start != -1:
                try:
                    return json.loads(t[start:end + 1])
                except ValueError:
                    start = t.rfind(opener, 0, start)
            end = t.rfind(closer, 0, end)
    return text


MCP_CHANNEL = """Use ONLY the {label} tools (their names start with {prefix}) to read this YouTube channel: {link}

1. Find the channel and its channel id (UC…).
2. Get its information: title, @handle, description, subscriber count, profile picture (avatar) URL, banner URL,
   keywords, country.
3. Get its LONG videos (not Shorts) sorted by POPULARITY (most viewed first) — as many as the tools give in two calls,
   at least 40 when they allow it — each with its video id, title, view count, publish date and length in seconds.
4. Get its 15 NEWEST long videos the same way.

Then answer with ONLY one JSON object — nothing before or after it, no markdown:
{{"channel_id": "UC…", "title": "", "handle": "@…", "description": "", "subscribers": 0, "avatar": "https://…",
  "banner": "", "keywords": [], "country": "",
  "videos": [{{"id": "the 11-character video id", "title": "", "views": 0, "date": "YYYY-MM-DD", "seconds": 0}}],
  "newest": ["video ids of the newest videos, newest first"]}}
Numbers are plain integers. List each video once. When a tool fails, add "error": "what failed" and give what you have."""

MCP_TRANSCRIPTS = """Use ONLY the {label} tools (their names start with {prefix}) to get the transcripts of these YouTube
videos: {ids}

Answer with ONLY one JSON object — nothing before or after it: {{"<video id>": "what is said in the video, its first
{words} words as plain text"}}. A video with no transcript gets ""."""

MCP_WATCH = """Use the {label} tool that watches a YouTube video and answers questions about it (its name starts with
{prefix}) on https://www.youtube.com/watch?v={vid} — ask it exactly this:

{prompt}

Then answer with ONLY what the tool answered, word for word."""


def mcp_channel(link: str, server: dict, say=print) -> dict:
    label = LABEL.get(server["kind"], server["name"])
    say(f"{label} MCP (through Claude Code): reading the channel — about a minute…")
    got = _claude_json(MCP_CHANNEL.format(label=label, prefix=server["prefix"], link=link), server, minutes=7)
    if not isinstance(got, dict) or not (got.get("videos") or got.get("channel_id")):
        raise DataError(f"{label} MCP did not return the channel" + (f" ({str(got)[:120]})" if got else "") + ".", "error")
    uc = str(got.get("channel_id") or "")
    if not _UC.fullmatch(uc):
        uc = resolve(link).get("uc") or _uc_from_page(resolve(link).get("url", "")) or ""
    vids = [{"id": v.get("id") or v.get("video_id"), "title": v.get("title"), "views": _int(v.get("views")),
             "date": v.get("date"), "duration": _secs(v.get("seconds") or v.get("duration"))}
            for v in got.get("videos") or [] if isinstance(v, dict)]
    out = _channel_shape(uc=uc, title=got.get("title"), handle=got.get("handle"), description=got.get("description"),
                         subs=_int(got.get("subscribers")), avatar=got.get("avatar"), banner=got.get("banner"),
                         keywords=got.get("keywords") or [], country=got.get("country"), videos=vids,
                         provider=f"{server['kind']}_mcp")
    out["newest"] = [str(x) for x in got.get("newest") or [] if len(str(x)) == 11]
    if got.get("error"):
        out["note"] = str(got["error"])[:200]
    return out


def mcp_transcripts(vids: list, server: dict, words: int = 2500) -> dict:
    label = LABEL.get(server["kind"], server["name"])
    got = _claude_json(MCP_TRANSCRIPTS.format(label=label, prefix=server["prefix"], ids=", ".join(vids), words=words),
                       server, minutes=6)
    if not isinstance(got, dict):
        return {}
    return {k: re.sub(r"\s+", " ", str(v or "")).strip() for k, v in got.items() if k in vids}


def mcp_watch(vid: str, prompt: str, server: dict) -> str:
    label = LABEL.get(server["kind"], server["name"])
    got = _claude_json(MCP_WATCH.format(label=label, prefix=server["prefix"], vid=vid, prompt=prompt), server, minutes=8)
    return json.dumps(got, ensure_ascii=False) if isinstance(got, (dict, list)) else str(got or "")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# YOUTUBE DIRECTLY — yt-dlp, as the AI-avatar channels read it (channels.read_channel)
# ══════════════════════════════════════════════════════════════════════════════════════════════════
# ══════════════════════════════════════════════════════════════════════════════════════════════════
# WAGAMI — wagami.py (WAGAMI_API_KEY, Frontier 6 speed 10-16): channel facts, its tab rows with views, dates and lengths,
# captions — YouTube's own data without this computer asking YouTube. Tried after a NexLev / Algrow key, before the MCPs
# and yt-dlp; FRONTIER_FAST_WAGAMI=0 leaves it out.
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _wagami():
    """wagami.py when it can be asked now (its key in this process, the switch on, not refused / out of quota)."""
    try:
        import wagami
        return wagami if wagami.enabled() else None
    except Exception:                                        # noqa: BLE001
        return None


def _wagami_kind(e) -> str:
    return {"not_found": "not_found", "unavailable": "not_found", "quota": "quota", "off": "auth",
            "busy": "down", "network": "down"}.get(str(getattr(e, "kind", "") or ""), "error")


def wagami_channel(link: str, say=print) -> dict:
    """About + the channel's long videos: the newest 400 and the 100 most popular (three calls)."""
    w = _wagami()
    if w is None:
        raise DataError("Wagami is not connected.", "auth")
    ident = resolve(link)
    ref = ident["uc"] or ident["handle"] or ident["url"]
    if not ref:
        raise DataError("That channel could not be found — paste its youtube.com/@name link.", "not_found")
    try:
        say("Wagami: the channel…")
        c = w.channel(ref, budget=30.0, timeout=60.0)
        say("Wagami: its videos…")
        newest = w.channel_videos(ref, tab="videos", sort="newest", limit=400, budget=30.0, timeout=150.0)
        try:
            popular = w.channel_videos(ref, tab="videos", sort="popular", limit=100, budget=30.0, timeout=150.0)
        except w.WagamiError as e:
            if e.kind in ("quota", "off"):
                raise
            popular = []
    except w.WagamiError as e:
        raise DataError(f"Wagami: {e}", _wagami_kind(e))
    rows = []
    for v in list(newest) + list(popular):
        if not isinstance(v, dict) or v.get("is_short") or v.get("live") in (True, "is_live", "live", "upcoming"):
            continue
        ts = v.get("published_ts")
        date = time.strftime("%Y-%m-%d", time.gmtime(int(ts))) if isinstance(ts, (int, float)) and ts > 0 else ""
        rows.append({"id": v.get("id"), "title": v.get("title"), "views": _int(v.get("views")), "date": date,
                     "duration": _secs(v.get("duration"))})
    uc = str(c.get("id") or ident["uc"] or "")
    out = _channel_shape(uc=uc if _UC.fullmatch(uc or "") else ident["uc"], title=c.get("title"),
                         handle=c.get("handle") or ident["handle"], description=c.get("description"),
                         subs=_int(c.get("subscribers")), avatar=c.get("avatar"), banner=c.get("banner"),
                         keywords=c.get("keywords") or [], country=c.get("country"), joined=c.get("joined"),
                         video_count=_int(c.get("video_count")), videos=rows, provider="wagami",
                         url=ident["url"])
    out["newest"] = [str(v.get("id")) for v in newest[:15] if isinstance(v, dict) and v.get("id")]
    return out


def wagami_transcript(vid: str) -> str:
    """What is said in a video, in its own language first (youtube._wagami_captions); '' when Wagami has nothing."""
    try:
        import youtube
        rows = youtube._wagami_captions(vid, original=True) or []
    except Exception:                                        # noqa: BLE001
        rows = []
    return re.sub(r"\s+", " ", " ".join(str(t) for _, t in rows)).strip()


def youtube_channel(link: str, work: Path, say=print) -> dict:
    import channels as CH
    say("YouTube: reading the channel…")
    try:
        c = CH.read_channel(link, limit=400)
        need = [v["id"] for v in c["videos"][:40] if v.get("views") is None or not v.get("date")]
        if need:
            say(f"YouTube: views and dates of {len(need)} videos…")
            meta = CH.video_meta(need, Path(work), say)          # it keeps them in work/info/ (youtube.transcript reads them)
            for v in c["videos"]:
                m = meta.get(v["id"]) or {}
                if m and not m.get("error"):
                    for k in ("views", "duration", "date"):
                        if m.get(k) not in (None, ""):
                            v[k] = m[k]
    except CH.ChannelError as e:
        raise DataError(str(e), "error")
    out = _channel_shape(uc=c["uc"], title=c["title"], handle=c["handle"], description=c["description"], subs=c["subs"],
                         avatar=c["avatar"], banner=c["banner"], videos=c["videos"], provider="youtube")
    out["newest"] = [v["id"] for v in c["videos"][:15]]
    return out


def youtube_transcript(vid: str, work: Path) -> str:
    try:
        import youtube
        rows = youtube.transcript(vid, Path(work), original=True)
    except Exception:                                        # noqa: BLE001
        rows = []
    return re.sub(r"\s+", " ", " ".join(str(t) for _, t in rows)).strip()


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE ENTRY POINTS
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def order(prefer: str = "") -> list:
    """The sources to try, best first: [(kind, how)] with how = "key" | "mcp" | server dict | "yt-dlp". `prefer`
    (or YT_DATA_PROVIDER) moves that source — with its other ways in ("nexlev" → its MCP, API and Claude Code MCP) —
    to the front."""
    e = env()
    mcp = mcp_status()
    out = []
    if algrow_key(e):
        out.append(("algrow", "key"))
    if nexlev_key(e) or (mcp.get("direct") or {}).get("nexlev") == "signin":
        out.append(("nexlev_direct", "mcp"))
    if nexlev_key(e):
        out.append(("nexlev", "key"))
    if _wagami() is not None:
        out.append(("wagami", "key"))
    for kind in ("nexlev", "algrow"):
        if _mcp_usable(mcp.get(kind)):
            out.append((f"{kind}_mcp", mcp[kind]))
    out.append(("youtube", "yt-dlp"))
    prefer = prefer or preferred(e)
    if prefer:
        out.sort(key=lambda x: not (x[0] == prefer or x[0].startswith(prefer + "_")))
    return out


def read_channel(link: str, work: Path, say=print, prefer: str = "") -> dict:
    """The channel from the first source that answers; what the others said is kept in "tried"."""
    tried = []
    for kind, how in order(prefer):
        try:
            if kind == "nexlev":
                c = nexlev_channel(link, nexlev_key(), say)
            elif kind == "algrow":
                c = algrow_channel(link, algrow_key(), say)
            elif kind == "wagami":
                c = wagami_channel(link, say)
            elif kind == "nexlev_direct":
                c = nexlev_mcp_channel(link, say)
            elif kind.endswith("_mcp"):
                c = mcp_channel(link, how, say)
            else:
                c = youtube_channel(link, work, say)
        except DataError as e:
            tried.append(f"{LABEL.get(kind, kind)}: {e}")
            say(f"{LABEL.get(kind, kind)} could not read it — {str(e)[:120]}")
            if e.kind == "not_found" and kind in ("nexlev", "algrow"):
                continue
            continue
        except Exception as e:                               # noqa: BLE001 - the next source still may
            tried.append(f"{LABEL.get(kind, kind)}: {str(e)[:160]}")
            say(f"{LABEL.get(kind, kind)} failed — {str(e)[:120]}")
            continue
        if not c.get("videos"):
            tried.append(f"{LABEL.get(kind, kind)}: no long videos")
            continue
        c["tried"] = tried
        return c
    raise DataError("No source could read this channel — " + " · ".join(tried)[:600], "none")


def transcript(vid: str, work: Path, say=print, provider: str = "") -> str:
    """What is said in one video: the source that read the channel first (quota is per source), then the one picked in
    Models & Keys, then the others."""
    e = env()
    tried = []
    kinds = ["algrow", "wagami", "nexlev_direct", "nexlev", "youtube"]
    if preferred(e) == "nexlev":
        kinds = ["nexlev_direct", "nexlev"] + [k for k in kinds if not k.startswith("nexlev")]
    if provider in kinds:
        kinds.remove(provider)
        kinds.insert(0, provider)
    for kind in kinds:
        try:
            if kind == "nexlev" and nexlev_key(e):
                t = nexlev_transcript(vid, nexlev_key(e))
            elif kind == "algrow" and algrow_key(e):
                t = algrow_transcript(vid, algrow_key(e))
            elif kind == "wagami" and _wagami() is not None:
                t = wagami_transcript(vid)
            elif kind == "nexlev_direct" and nexlev_ready(e):
                t = nexlev_mcp_transcript(vid)
            elif kind == "youtube":
                t = youtube_transcript(vid, work)
            else:
                continue
        except DataError as ex:
            tried.append(f"{LABEL[kind]}: {str(ex)[:80]}")
            continue
        except Exception as ex:                              # noqa: BLE001
            tried.append(f"{LABEL[kind]}: {str(ex)[:80]}")
            continue
        if t and len(t.split()) > 40:
            return t
    if tried:
        log(f"ytdata: no transcript for {vid} ({' · '.join(tried)[:200]})")
    return ""


def watch(vid: str, prompt: str, span=(0, 180), say=print, allow_paid: bool = False, deadline: float = 0.0) -> tuple:
    """(what a video model saw, who watched it) — ("", "") when nobody could. Free first: Gemini / OpenLux watch the link
    themselves (Google fetches YouTube, so a blocked Mac doesn't matter); then NexLev's MCP watch tool; then — only with
    `allow_paid` — Algrow's analyze-video (credits)."""
    e = env()
    if e.get("GEMINI_API_KEY") or e.get("OPENLUX_API_KEY"):
        say("a video model (Gemini) is watching their most popular video…")
        try:
            import reflearn
            got = reflearn._gemini_watch(f"https://www.youtube.com/watch?v={vid}", prompt, span,
                                         deadline=deadline or time.time() + 210)
            text = got[0] if isinstance(got, tuple) else str(got or "")
            if text and len(text) > 80:
                return text[:6000], (got[1] if isinstance(got, tuple) and len(got) > 1 else "gemini")
        except Exception as ex:                              # noqa: BLE001
            say(f"Gemini could not watch it ({str(ex)[:90]})")
    direct = nexlev_ready(e)
    if direct:
        say("NexLev's MCP is watching the video…")
        try:
            text = nexlev_mcp_watch(vid, prompt, span)
            if text and len(text) > 80:
                return text[:6000], "nexlev_direct"
        except DataError as ex:
            say(f"NexLev's MCP could not watch it ({str(ex)[:90]})")
    mcp = mcp_status()
    if _mcp_usable(mcp.get("nexlev")) and not direct:       # the same NexLev account's allowance as above
        say("NexLev's MCP is watching the video…")
        try:
            text = mcp_watch(vid, prompt, mcp["nexlev"])
            if text and len(text) > 80:
                return text[:6000], "nexlev_mcp"
        except DataError as ex:
            say(f"NexLev's MCP could not watch it ({str(ex)[:90]})")
    if allow_paid and algrow_key(e):
        say("Algrow is watching the video (a few credits)…")
        try:
            text, credits = algrow_watch(vid, prompt, algrow_key(e), say)
            if text:
                return text[:6000], f"algrow:{credits or ''}"
        except DataError as ex:
            say(f"Algrow could not watch it ({str(ex)[:90]})")
    return "", ""


def status(fresh: bool = False) -> dict:
    """Which sources this computer has — the Translate page's chips and its "connect" window."""
    e = env()
    mcp = mcp_status(fresh=fresh)
    try:
        import channels as CH
        CH._ytdlp()
        yt = True
    except Exception:                                        # noqa: BLE001
        yt = False
    direct = nexlev_ready(e)
    out = {"nexlev": {"key": bool(nexlev_key(e)), "signin": nexlev_signed_in(), "direct": direct, "mcp": mcp.get("nexlev")},
           "algrow": {"key": bool(algrow_key(e)), "mcp": mcp.get("algrow")},
           "wagami": {"key": bool(str(e.get("WAGAMI_API_KEY") or "").strip()), "ok": _wagami() is not None},
           "youtube": {"ok": yt, "cookies": bool(e.get("YTDLP_COOKIES"))},
           "watch": {"gemini": bool(e.get("GEMINI_API_KEY")), "openlux": bool(e.get("OPENLUX_API_KEY"))},
           "mcp": {"checked_at": mcp.get("checked_at"), "checking": mcp.get("checking"), "error": mcp.get("error"),
                   "claude": mcp.get("claude")},
           "links": {"nexlev_add": NEXLEV_MCP_ADD, "nexlev_key": NEXLEV_KEY_URL, "algrow_key": ALGROW_KEY_URL,
                     "nexlev_docs": "https://docs.nexlev.io/docs/mcp/quickstart"}}
    for k in ("nexlev", "algrow"):
        m = out[k]["mcp"]
        out[k]["ok"] = out[k]["key"] or _mcp_usable(m) or (k == "nexlev" and bool(direct))
        out[k]["how"] = ("key" if out[k]["key"] else "signin" if k == "nexlev" and direct else
                         "mcp" if _mcp_usable(m) else "")
    pref = preferred(e)
    best = next((k for k in (("nexlev", "algrow") if pref == "nexlev" else ("algrow", "nexlev")) if out[k]["ok"]),
                "youtube" if yt else "")
    out["best"] = best
    out["prefer"] = pref
    out["best_label"] = {"nexlev": "NexLev MCP" + {"key": " (API key)", "signin": " (sign-in)"}.get(
                             out["nexlev"]["how"], " (Claude Code)"),
                         "algrow": "Algrow" + (" (API key)" if out["algrow"]["key"] else " (MCP)"),
                         "youtube": "YouTube directly (may be blocked)", "": "nothing"}[best]
    out["connected"] = best in ("nexlev", "algrow")
    return out


def save_key(provider: str, key: str) -> None:
    """NEXLEV_API_KEY / ALGROW_API_KEY into Frontier's .env (Studio's own writer: atomic, keeps every other line)."""
    name = {"nexlev": "NEXLEV_API_KEY", "algrow": "ALGROW_API_KEY"}.get(provider)
    key = str(key or "").strip()
    if not name:
        raise DataError("Pick NexLev or Algrow.", "error")
    if not re.fullmatch(r"[A-Za-z0-9_\-.:]{12,200}", key):
        raise DataError("That doesn't look like an API key — copy the whole key.", "error")
    import studio_api
    studio_api.write_env(studio_api.ENV_FILE, {name: key}, remove=[])
    # ytdata and Ideation read .env fresh, but the engine read its keys at start: Studio's "Restart now" must show —
    # never copy the key into os.environ here (that hid the restart prompt while videos still ran without the key)
    try:
        studio_api._RESTART["pending"] = True
    except Exception:                                        # noqa: BLE001
        pass


if __name__ == "__main__":                                   # python ytdata.py <link>  — what each source says
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "status":
        print(json.dumps(status(fresh="--fresh" in sys.argv), indent=1))
    elif len(sys.argv) > 1:
        c = read_channel(sys.argv[1], CACHE / "ytdata_cli", say=print)
        top = sorted((v for v in c["videos"] if v.get("views")), key=lambda v: -v["views"])[:10]
        print(json.dumps({k: v for k, v in c.items() if k != "videos"}, indent=1, ensure_ascii=False)[:2000])
        for v in top:
            print(f"{v['views']:>12,}  {v['id']}  {v['title'][:80]}")
    else:
        print("python ytdata.py status [--fresh] | <channel link>")
