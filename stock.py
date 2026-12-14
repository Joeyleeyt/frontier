"""stock.py — free stock footage and photos behind the Stock switch: Pexels, Pixabay and Openverse.

Pexels stopped giving out API keys in October 2026 ("New API key issuance is currently paused" — by 10-21 eleven
customers could not turn stock on, and a new Frontier had none). Three libraries now stand behind the switch, asked in
this order (STOCK_PROVIDER puts one of them first; "off" turns stock off):

    Pexels     PEXELS_API_KEY        video + photo   Pexels License — free, commercial use, no credit needed
    Pixabay    PIXABAY_API_KEY       video + photo   Pixabay Content License — free, commercial use, no credit needed.
               free at                               Its terms: at most 100 requests a minute per key, every answer kept
               pixabay.com/api/docs                  24 hours (cached here), files downloaded, never hotlinked
    Openverse  no key needed         photo only      CC0, the public domain mark and CC BY (OPENVERSE_LICENSES; never
               (OPENVERSE_CLIENT_ID +                SA, NC or ND: a monetised video changes and sells what it shows).
               OPENVERSE_CLIENT_SECRET               CC BY asks to be credited: the description names every CC BY photo
               raise its limit)                      the finished video shows (credits_for)

Every search comes back in Pexels' own JSON (videos[].video_files, photos[].src), so make_video's stock code reads all
three the same way, and every id is a number in its library's own range — Pexels as it is, Pixabay + 10^12, Openverse
2 x 10^12 + a part of its uuid — so pexels_used.json stays the one registry of clips used before. A downloaded file
keeps its credit in <job>/stock_credits.json (remember). A library that fails — a refused key, 429, a 5xx, a timeout
(Openverse answered 504 after 60 s on 10-21) — is skipped for STOCK_SKIP_MIN (15 min) and the next one answers;
nothing here ever stops a video.
"""

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = Path(os.environ.get("FRONTIER_STOCK_CACHE") or (Path.home() / ".frontier" / "cache" / "stock"))
CREDITS = "stock_credits.json"
UA = {"User-Agent": "Frontier/6 (stock footage search for a video editor)"}
PIXABAY_BASE = 10 ** 12
OPENVERSE_BASE = 2 * 10 ** 12
CACHE_S = 24 * 3600                       # Pixabay's terms: an answer is kept 24 hours
TARGET_W = int(os.environ.get("VIDEO_W", "1920") or 1920)

PROVIDERS = {
    "pexels": {"label": "Pexels", "key": "PEXELS_API_KEY", "kinds": ("video", "photo"),
               "where": "https://www.pexels.com/api/", "licence": "Pexels License",
               "licence_url": "https://www.pexels.com/license/"},
    "pixabay": {"label": "Pixabay", "key": "PIXABAY_API_KEY", "kinds": ("video", "photo"),
                "where": "https://pixabay.com/api/docs/", "licence": "Pixabay Content License",
                "licence_url": "https://pixabay.com/service/license-summary/"},
    "openverse": {"label": "Openverse", "key": "", "kinds": ("photo",), "where": "https://openverse.org",
                  "licence": "CC0 / public domain / CC BY", "licence_url": "https://creativecommons.org/licenses/"},
}
ORDER = ("pexels", "pixabay", "openverse")
# Openverse's licence names -> what a credit calls them
_CC = {"cc0": "CC0 1.0", "pdm": "Public Domain Mark", "by": "CC BY"}
_LOCK = threading.Lock()
_SKIP: dict = {}                          # library -> (until, why): failing, skipped for a while (in this process)
_FAILS: dict = {}                         # library -> failures in a row (three skip it; a refused key at once)
_CALLS: dict = {}                         # library -> times of its recent requests (the rate gates)
_SEEN: dict = {}                          # a mapped id or a file link -> the item it came from (remember)
_SEEN_MAX = 20000
_TOKEN: dict = {}                         # Openverse's access token: {"token", "until"}


# ── settings ───────────────────────────────────────────────────────────────

def _env() -> dict:
    try:
        import features
        return features._env()
    except Exception:                                    # noqa: BLE001 - the process environment still works
        return dict(os.environ)


def _num(env: dict, name: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(str(env.get(name) or "").strip() or default)
    except ValueError:
        v = float(default)
    return max(lo, min(hi, v))


def _has(p: str, env: dict) -> bool:
    if p == "openverse":
        return str(env.get("OPENVERSE") or "").strip().lower() not in ("0", "off", "no", "false")
    return bool(str(env.get(PROVIDERS[p]["key"]) or "").strip())


def usable(kind: str = "video", env: dict = None) -> list:
    """The libraries that can answer a `kind` search ("video", "photo" or "any") now, in the order they are asked: the
    one STOCK_PROVIDER names first, then Pexels, Pixabay, Openverse — a library failing just now goes last."""
    env = _env() if env is None else env
    first = str(env.get("STOCK_PROVIDER") or "").strip().lower()
    if first in ("off", "none", "0", "no"):
        return []
    kinds = ("video", "photo") if kind == "any" else (kind,)
    have = [p for p in ORDER if any(k in PROVIDERS[p]["kinds"] for k in kinds) and _has(p, env)]
    if first in have:
        have.remove(first)
        have.insert(0, first)
    return [p for p in have if not _skipped(p)] + [p for p in have if _skipped(p)]


def ready(kind: str = "video", env: dict = None) -> bool:
    return bool(usable(kind, env))


def label(kind: str = "video", env: dict = None) -> str:
    """What the log calls the library that answers first: "Pexels" (as before), else "Stock footage (Pixabay)"."""
    got = usable(kind, env)
    if not got or got[0] == "pexels":
        return "Pexels"
    return f"Stock footage ({PROVIDERS[got[0]]['label']})"


def status(env: dict = None) -> dict:
    """For Options and Models & Keys: {"video": [labels], "photo": [labels], "ok": bool, "why": str}."""
    env = _env() if env is None else env
    vid = [PROVIDERS[p]["label"] for p in usable("video", env)]
    pho = [PROVIDERS[p]["label"] for p in usable("photo", env)]
    off = str(env.get("STOCK_PROVIDER") or "").strip().lower() in ("off", "none", "0", "no")
    why = "" if vid else ("Stock is off (STOCK_PROVIDER=off in Models & Keys → Stock footage)." if off else
                          "Add PIXABAY_API_KEY in Models & Keys — free at pixabay.com/api/docs (Pexels no longer gives "
                          "out new keys). Openverse photos need no key.")
    return {"video": vid, "photo": pho, "ok": bool(vid), "why": why}


# ── the libraries ──────────────────────────────────────────────────────────

def _skipped(p: str) -> bool:
    row = _SKIP.get(p)
    return bool(row and row[0] > time.time())


def _skip(p: str, why: str, minutes: float = None) -> None:
    m = _num(_env(), "STOCK_SKIP_MIN", 15.0, 1.0, 360.0) if minutes is None else minutes
    _SKIP[p] = (time.time() + m * 60.0, " ".join(str(why).split())[:160])
    _FAILS[p] = 0


def _failed(p: str, why: str, hard: bool = False, minutes: float = None) -> None:
    """One request that got no real answer: the third in a row skips the library (`hard`: this one already)."""
    _FAILS[p] = _FAILS.get(p, 0) + 1
    if hard or _FAILS[p] >= 3:
        _skip(p, why, minutes)


def skipped() -> dict:
    """{library: why} for the libraries skipped right now."""
    now = time.time()
    return {p: w for p, (u, w) in _SKIP.items() if u > now}


def _gate(p: str, per_min: int) -> None:
    """At most `per_min` requests a minute to one library from this process (Pixabay's limit is 100 per key)."""
    while True:
        with _LOCK:
            now = time.time()
            calls = [t for t in _CALLS.get(p, []) if now - t < 60.0]
            if len(calls) < per_min:
                calls.append(now)
                _CALLS[p] = calls
                return
            wait = 60.0 - (now - calls[0]) + 0.05
        time.sleep(min(5.0, max(0.1, wait)))


def _cached(p: str, url: str, params: dict) -> tuple:
    """(path of this request's cached answer, the answer when it is younger than a day or None)."""
    safe = {k: v for k, v in params.items() if k not in ("key",)}
    h = hashlib.sha1(f"{p}|{url}|{json.dumps(safe, sort_keys=True)}".encode("utf-8")).hexdigest()[:24]
    f = CACHE / f"{p}_{h}.json"
    try:
        if time.time() - f.stat().st_mtime < CACHE_S:
            return f, json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return f, None


def _keep(f: Path, d) -> None:
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(f)
    except (OSError, TypeError, ValueError):
        pass


def _get(p: str, url: str, params: dict, headers: dict = None, timeout=(10, 25)):
    """GET JSON from one library, or None (and the library skipped for a while) when it did not really answer. Never
    raises."""
    import requests
    try:
        r = requests.get(url, params=params, headers=dict(UA, **(headers or {})), timeout=timeout)
    except requests.RequestException as e:
        _failed(p, type(e).__name__)
        return None
    if r.status_code == 200:
        try:
            d = r.json()
        except ValueError:
            _failed(p, "an answer that is not JSON")
            return None
        _FAILS[p] = 0
        return d
    if r.status_code in (401, 403):
        _failed(p, f"HTTP {r.status_code}: the key was refused", hard=True, minutes=360.0)
    elif r.status_code == 429:
        try:
            wait = float(r.headers.get("Retry-After") or r.headers.get("X-RateLimit-Reset") or 0) / 60.0
        except ValueError:
            wait = 0.0
        _failed(p, "HTTP 429: too many requests", hard=True, minutes=min(60.0, max(wait, 1.0)))
    elif r.status_code >= 500:
        _failed(p, f"HTTP {r.status_code}")
    return {"_status": r.status_code, "_text": r.text[:200]}


def _pexels(url: str, params: dict, env: dict):
    """Pexels as before (make_video's _pexels_get): its own JSON, or None when it did not answer."""
    d = _get("pexels", url, params, {"Authorization": str(env.get("PEXELS_API_KEY") or "").strip()}, timeout=30)
    if d is None or "_status" in d:
        return None
    for row in (d.get("videos") or []) + (d.get("photos") or []):
        if isinstance(row, dict):
            row.setdefault("provider", "pexels")
            row.setdefault("licence", PROVIDERS["pexels"]["licence"])
            who = row.get("photographer") or (row.get("user") or {}).get("name") or "Pexels"
            row.setdefault("credit", f"Pexels — {who}")
    return d


def _pixabay(kind: str, q: str, per_page: int, page: int, orientation: str, env: dict) -> list:
    url = "https://pixabay.com/api/videos/" if kind == "video" else "https://pixabay.com/api/"
    params = {"key": str(env.get("PIXABAY_API_KEY") or "").strip(), "q": str(q or "")[:100],
              "per_page": max(3, min(200, int(per_page or 15))), "page": max(1, int(page or 1)), "safesearch": "true"}
    if kind == "video":
        params.update(video_type="film", min_width=1280)
    else:
        params.update(image_type="photo", min_width=1280,
                      orientation="horizontal" if orientation in ("landscape", "horizontal") else "all")
    f, d = _cached("pixabay", url, params)
    if d is None:
        _gate("pixabay", int(_num(env, "PIXABAY_PER_MIN", 90, 1, 100)))
        d = _get("pixabay", url, params)
        if isinstance(d, dict) and d.get("_status") == 400 and params["page"] > 1:
            params["page"] = 1                       # "page is out of valid range": a query with few results
            f, d = _cached("pixabay", url, params)
            if d is None:
                d = _get("pixabay", url, params)
        if isinstance(d, dict) and "_status" not in d:
            _keep(f, d)
    if not isinstance(d, dict) or "_status" in d:
        return []
    out = []
    for h in d.get("hits") or []:
        try:
            pid = int(h.get("id"))
        except (TypeError, ValueError):
            continue
        who = str(h.get("user") or "Pixabay")
        base = {"id": PIXABAY_BASE + pid, "provider": "pixabay", "source_id": str(pid), "url": h.get("pageURL") or "",
                "tags": h.get("tags") or "", "licence": PROVIDERS["pixabay"]["licence"],
                "licence_url": PROVIDERS["pixabay"]["licence_url"], "credit": f"Pixabay — {who}", "required": False}
        if kind == "video":
            files = []
            for size in ("large", "medium", "small", "tiny"):
                v = (h.get("videos") or {}).get(size) or {}
                if v.get("url") and int(v.get("width") or 0) > 0:
                    files.append({"link": v["url"], "width": int(v["width"]), "height": int(v.get("height") or 0),
                                  "file_type": "video/mp4", "quality": size})
            if not files:
                continue
            out.append(dict(base, duration=float(h.get("duration") or 0), user={"name": who}, video_files=files,
                            width=max(f_["width"] for f_ in files), height=max(f_["height"] for f_ in files)))
        else:
            big = h.get("imageURL") or h.get("fullHDURL") or h.get("largeImageURL") or ""
            large = h.get("largeImageURL") or big
            if not large:
                continue
            out.append(dict(base, photographer=who, alt=h.get("tags") or "", width=int(h.get("imageWidth") or 0),
                            height=int(h.get("imageHeight") or 0),
                            src={"large2x": h.get("fullHDURL") or large, "large": large, "original": big or large}))
    return out


def _openverse_token(env: dict) -> str:
    """An access token for the client OPENVERSE_CLIENT_ID / OPENVERSE_CLIENT_SECRET name (a higher limit), "" without
    them or when Openverse would not give one (anonymous then)."""
    cid, sec = str(env.get("OPENVERSE_CLIENT_ID") or "").strip(), str(env.get("OPENVERSE_CLIENT_SECRET") or "").strip()
    if not (cid and sec):
        return ""
    if _TOKEN.get("token") and _TOKEN.get("until", 0) > time.time() + 60:
        return _TOKEN["token"]
    import requests
    try:
        r = requests.post("https://api.openverse.org/v1/auth_tokens/token/", headers=UA, timeout=(10, 20),
                          data={"client_id": cid, "client_secret": sec, "grant_type": "client_credentials"})
        d = r.json() if r.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        d = {}
    tok = str(d.get("access_token") or "")
    if tok:
        _TOKEN.update(token=tok, until=time.time() + float(d.get("expires_in") or 3600))
    return tok


def _openverse(q: str, per_page: int, page: int, orientation: str, env: dict) -> list:
    url = "https://api.openverse.org/v1/images/"
    lic = ",".join(x for x in re.split(r"[,\s]+", str(env.get("OPENVERSE_LICENSES") or "cc0,pdm,by").lower())
                   if x in _CC) or "cc0,pdm,by"
    params = {"q": str(q or "")[:200], "license": lic, "page_size": max(1, min(20, int(per_page or 15))),
              "page": max(1, min(5, int(page or 1))), "mature": "false", "filter_dead": "false",
              "category": "photograph"}
    if orientation in ("landscape", "horizontal"):
        params["aspect_ratio"] = "wide"
    f, d = _cached("openverse", url, params)
    if d is None:
        tok = _openverse_token(env)
        _gate("openverse", int(_num(env, "OPENVERSE_PER_MIN", 60 if tok else 20, 1, 600)))
        d = _get("openverse", url, params, {"Authorization": f"Bearer {tok}"} if tok else None, timeout=(10, 20))
        if isinstance(d, dict) and "_status" not in d:
            _keep(f, d)
    if not isinstance(d, dict) or "_status" in d:
        return []
    out = []
    for x in d.get("results") or []:
        lic_ = str(x.get("license") or "").lower()
        img = str(x.get("url") or "")
        uid = re.sub(r"[^0-9a-f]", "", str(x.get("id") or "").lower())
        if lic_ not in _CC or not img or len(uid) < 10:
            continue
        if int(x.get("width") or 0) and int(x.get("width") or 0) < 1280:
            continue                                     # a still under 1280 px is no full-frame picture
        name = _CC[lic_] + (f" {x.get('license_version')}" if lic_ == "by" and x.get("license_version") else "")
        title = " ".join(str(x.get("title") or "").split())[:90] or "Untitled"
        who = " ".join(str(x.get("creator") or "").split())[:60] or "unknown"
        src = str(x.get("source") or x.get("provider") or "").replace("_", " ")
        credit = (f"“{title}” by {who} ({name}" + (f", via {src.title()}" if src else "") + ") — Openverse")
        out.append({"id": OPENVERSE_BASE + int(uid[:10], 16) % (10 ** 12), "provider": "openverse", "source_id": uid,
                    "url": x.get("foreign_landing_url") or "", "photographer": who, "alt": title,
                    "width": int(x.get("width") or 0), "height": int(x.get("height") or 0),
                    "src": {"large2x": img, "large": img, "original": img}, "licence": name,
                    "licence_url": x.get("license_url") or "", "credit": credit, "required": lic_ == "by",
                    "tags": " ".join(t.get("name", "") for t in (x.get("tags") or [])[:8] if isinstance(t, dict))})
    return out


# ── searching ──────────────────────────────────────────────────────────────

def search(kind: str, q: str, per_page: int = 15, page: int = 1, orientation: str = "landscape", only: str = "",
           skip=()) -> list:
    """Pexels-shaped items for a `kind` ("video" / "photo") search: from the first library that has some (`only`: just
    that one, `skip`: not those). Every item says its "provider", "credit", "licence" and whether the credit is
    required. Never raises."""
    env = _env()
    for p in ([only] if only else usable(kind, env)):
        if p in skip or kind not in PROVIDERS.get(p, {}).get("kinds", ()) or not _has(p, env) or _skipped(p):
            continue
        try:
            if p == "pexels":
                url = "https://api.pexels.com/videos/search" if kind == "video" else "https://api.pexels.com/v1/search"
                d = _pexels(url, {"query": q, "per_page": per_page, "page": page, "orientation": orientation}, env)
                rows = (d or {}).get("videos" if kind == "video" else "photos") or []
            elif p == "pixabay":
                rows = _pixabay(kind, q, per_page, page, orientation, env)
            else:
                rows = _openverse(q, per_page, page, orientation, env)
        except Exception as e:                           # noqa: BLE001 - one library is never worth the video
            _skip(p, f"{type(e).__name__}: {e}")
            rows = []
        if rows:
            if len(_SEEN) > _SEEN_MAX:                   # a long-running app: the oldest searches go first
                for k in list(_SEEN)[:len(_SEEN) // 2]:
                    _SEEN.pop(k, None)
            for r in rows:
                _SEEN[int(r["id"])] = r
                for f_ in r.get("video_files") or []:
                    _SEEN[str(f_.get("link"))] = r
                for u in (r.get("src") or {}).values():
                    _SEEN[str(u)] = r
            return rows
    return []


def get(url: str, params: dict) -> dict:
    """make_video's _pexels_get: a Pexels search URL and its parameters -> Pexels-shaped JSON from the first library
    that answers ({} when none does). A video search never reaches Openverse (it has no video)."""
    kind = "video" if "/videos/" in str(url) else "photo"
    p = dict(params or {})
    rows = search(kind, str(p.get("query") or ""), int(p.get("per_page") or 15), int(p.get("page") or 1),
                  str(p.get("orientation") or "landscape"))
    if not rows:
        return {}
    return {"videos": rows} if kind == "video" else {"photos": rows}


def pick_file(item: dict, max_w: int = None, min_w: int = 0) -> str:
    """The mp4 of a video item closest to (not above) the film's width — the widest under it — else the smallest."""
    top = max_w or TARGET_W
    files = [f for f in item.get("video_files") or [] if f.get("link") and f.get("file_type", "video/mp4") == "video/mp4"
             and int(f.get("width") or 0) >= min_w]
    if not files:
        return ""
    le = [f for f in files if int(f.get("width") or 0) <= top]
    f = max(le, key=lambda f: int(f.get("width") or 0)) if le else min(files, key=lambda f: int(f.get("width") or 0))
    return str(f["link"])


# ── credits ────────────────────────────────────────────────────────────────

def item(ref):
    """The item a mapped id or a file link came from in this process, or None."""
    return _SEEN.get(ref) or _SEEN.get(str(ref)) or (_SEEN.get(int(ref)) if str(ref).isdigit() else None)


def remember(job, file_name: str, ref) -> None:
    """Keep the credit of one downloaded stock file (`ref`: its mapped id or link) in <job>/stock_credits.json.
    Never raises."""
    it = item(ref)
    if not it or not job:
        return
    p = Path(job) / CREDITS
    with _LOCK:
        try:
            d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
            d = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            d = {}
        d[str(file_name)] = {"provider": it.get("provider", ""), "credit": it.get("credit", ""),
                             "page": it.get("url", ""), "licence": it.get("licence", ""),
                             "licence_url": it.get("licence_url", ""), "required": bool(it.get("required"))}
        try:
            tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(p)
        except OSError:
            pass


def credits_for(job) -> list:
    """[{credit, page}] for the description's FOOTAGE lines: every stock file the finished timeline (plan.json) shows
    whose licence asks to be credited (CC BY), each with its title, author and licence, then one line naming the
    libraries the rest came from. Never raises."""
    try:
        d = json.loads((Path(job) / CREDITS).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(d, dict) or not d:
        return []
    try:
        rows = json.loads((Path(job) / "plan.json").read_text(encoding="utf-8"))
        shown = {Path(str(r[1])).name for r in rows if isinstance(r, list) and len(r) > 1}
    except (OSError, ValueError, TypeError):
        shown = None                                     # no timeline to check: everything kept counts
    used = {k: v for k, v in d.items() if isinstance(v, dict) and (shown is None or k in shown)}
    # the work's page rides as `page`: the description links it only where SOURCE_LINKS allows (Robin's channels: never)
    need = [{"credit": v["credit"], "page": v.get("page", "")} for v in used.values()
            if v.get("required") and v.get("credit")]
    libs = sorted({PROVIDERS.get(v.get("provider"), {}).get("label", "") for v in used.values()
                   if not v.get("required")} - {""})
    rest = [{"credit": "Stock footage: " + ", ".join(libs), "page": ""}] if libs else []
    return need + rest
