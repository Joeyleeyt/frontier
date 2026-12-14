#!/usr/bin/env python3
"""wagami.py — Wagami's YouTube data API (https://wagami.fun): search, metadata, captions, storyboards, channels.

Frontier 6 speed (2026-10-16, Robin: "a 15-minute video took 1.5–2.5 hours — make one in about half an hour"). The
footage search went through Algrow, whose "too many" answers made the 188 searches of a 15-minute film take 6 minutes
(~50 s waits), and every candidate's height and captions came from a yt-dlp probe through the residential proxy.
Wagami answers a search in ~1.5 s and the metadata of 50 videos (durations, heights, chapters, caption languages) in
one call, without this computer asking YouTube anything.

    import wagami
    wagami.enabled()                                  # WAGAMI_API_KEY set, FRONTIER_FAST_WAGAMI on, the key not refused
    wagami.search("New Coke launch 1985", limit=12)   # [{id, title, duration, channel, channel_id, views, is_short, …}]
    wagami.videos(["a8j97dOLsyk", …])                 # {id: {…, max_height, resolutions, chapters, caption_langs, …}}
    wagami.video(ref) · captions(ref, lang) · transcript(ref, lang) · storyboard(ref) · related(ref, limit)
    wagami.channel(ref) · channel_videos(ref, tab, sort, limit) · limits() · caps()
    wagami.clip(ref, start, end, dest, height)        # the clips too (default on; WAGAMI_CLIPS=0 off)
    wagami.download(ref, dest) · audio(ref, dest)     # a whole video / its sound (links, joined here)

The key's caps (GET /v1/limits, read 10-21): a member key 180 calls a minute, 6 at once, 10,000 a day (reset 00:00
UTC), 1,200 downloads a day, clips up to 600 s; Robin's own key 60 a minute, 2 at once, 1,000 a day, 20 downloads, 180 s.
This process keeps to them (WAGAMI_CONCURRENCY, WAGAMI_PER_MIN, within the key's own caps once caps() has read them). A
429, a 503 "busy" or a 504 is waited out for as long as the server asks (Retry-After) within the call's budget
(WAGAMI_WAIT_S, 60 s); a spent daily quota turns Wagami off until midnight UTC for every Frontier on this computer
(~/.frontier/wagami_state.json); a 422 is YouTube's own answer about that video (not found, members only, age
restricted…) and is never asked again; a 401/403 turns Wagami off for this process; three failures in a row in a short
while rest it for WAGAMI_REST_S (300 s). Every failure raises WagamiError and the callers do what they did before
(Algrow, yt-dlp). The key travels in the Authorization header only and is never logged or put in a message.

Media since 2026-10-18 23:58 UTC (Wagami's "links" flow): every /v1/clip, /v1/download and /v1/audio sends
"delivery": "links" and gets the picture / sound as links (no key, 5 hours, byte ranges); ffmpeg here reads just the
range it needs. No total timeout on a link — only WAGAMI_STALL_S (60 s) without a byte, then the read resumes with a
Range from the byte it had. See the media section below.

    python3 wagami.py limits | caps | search "query" [n] | video ID | captions ID [lang] | storyboard ID
                      clip ID START END OUT.mp4
"""

import collections
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests

BASE = (os.environ.get("WAGAMI_BASE_URL") or "https://wagami.fun").rstrip("/")
STATE_FILE = Path.home() / ".frontier" / "wagami_state.json"
LINKS_FILE = Path.home() / ".frontier" / "wagami_links.json"   # the media links ordered on this computer (5 h each)
UA = "Frontier (wagami.py)"


class WagamiError(RuntimeError):
    """A call Wagami could not answer. kind: off (no key / switched off / refused) | quota (daily limit) | busy (still
    429 / 503 / 504 after the budget) | network | not_found | unavailable (any other 422) | bad (400) | too_long |
    clips_off | gone (a media link that ended) | slots (every media slot busy here) | denied (403 not_permitted on a call
    made with `endpoint_only`: this key may not make this one call) | credits (402 on such a call) | error. `retry`: asking again
    later may work; `wait_s`: how long the
    server asked to wait; `cls`: Wagami's class; `rid`: the X-Request-Id of this thread's last answer (Wagami traces a
    problem by it — "send us the time and the ID")."""

    def __init__(self, msg: str, kind: str = "error", retry: bool = False, wait_s: float = 0.0, cls: str = "",
                 status: int = 0):
        super().__init__(msg)
        self.kind, self.retry, self.wait_s, self.cls, self.status = kind, retry, float(wait_s or 0), cls, int(status or 0)
        self.rid = str(getattr(_TL, "rid", "") or "")


# ── settings ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _num(name: str, default: float) -> float:
    try:
        return float(_env(name) or default)
    except ValueError:
        return float(default)


def _key() -> str:
    return _env("WAGAMI_API_KEY")


def _switch_on() -> bool:
    """FRONTIER_FAST_WAGAMI (default on): Wagami answers first wherever it can; 0 / off: never asked."""
    return (_env("FRONTIER_FAST_WAGAMI") or "1").lower() not in ("0", "false", "no", "off")


# ── process state: concurrency, the per-minute window, what is switched off ─────────────────────────────────────────
_LOCK = threading.Lock()
_SEMS: dict = {}                       # size -> semaphore (calls in flight)
_WINDOW = collections.deque()          # start times of the calls of the last 60 s
_STATE = {"dead": "", "rest_until": 0.0, "fails": [], "clips_dead": "", "quota_until": 0.0, "quota_why": "",
          "clip_quota_until": 0.0, "peek": 0.0, "clip_errs": 0, "clip_rest_until": 0.0, "files_only_until": 0.0,
          "told_update": False}
_CAPS = {"t": 0.0, "caps": {}}         # the key's own caps (GET /v1/limits) and when they were read
_COUNT = collections.Counter()         # calls / waits / errors made in this process (count())
_TL = threading.local()


def _inc(name: str) -> None:
    with _LOCK:
        _COUNT[name] += 1


def _cap(name: str) -> int:
    """One of the key's caps as caps() last read them (0: not read / none) — never asks the server."""
    try:
        return max(0, int((_CAPS["caps"] or {}).get(name) or 0))
    except (TypeError, ValueError):
        return 0


def calls_at_once() -> int:
    """Calls this process sends Wagami at once: WAGAMI_CONCURRENCY (4), within the key's max_concurrent once caps() has
    read it (Robin's own key: 2)."""
    n = max(1, int(_num("WAGAMI_CONCURRENCY", 4)))
    if _cap("max_concurrent") and not _env("WAGAMI_CONCURRENCY"):
        n = min(n, _cap("max_concurrent"))     # a key of 2 at once makes a third call wait 40 s on the server, then 429
    return n


def _sem() -> threading.BoundedSemaphore:
    n = calls_at_once()
    with _LOCK:
        s = _SEMS.get(n)
        if s is None:
            s = _SEMS[n] = threading.BoundedSemaphore(n)
        return s


# media orders + their cuts at once (3 before 10-21: JamesWatson asked for 6; measured 10-21: five cuts side by side
# from one link, on a key of 2 calls at once, none refused — the orders themselves still go through _sem)
_FILE_SEM = threading.BoundedSemaphore(max(1, int(_num("WAGAMI_FILES", 6))))


class _MediaSlot:
    """One of the WAGAMI_FILES media slots, waited for at most WAGAMI_SLOT_WAIT_S (90 s): a cut that would wait longer
    goes to yt-dlp (kind slots — not Wagami's failure, never counted toward its rest), so slow media never holds up the
    cutting threads that are not inside Wagami. (90, not 30, since 10-21: on the 18 cutting threads of a proxied Mac two
    cuts gave up after 30 s and went to yt-dlp, which YouTube then refused — a slot frees every 10-40 s.)"""

    def __enter__(self):
        if not _FILE_SEM.acquire(timeout=max(0.0, _num("WAGAMI_SLOT_WAIT_S", 90.0))):
            _inc("slot_waits")
            raise WagamiError("Wagami: every media slot is busy", kind="slots", retry=True)
        return self

    def __exit__(self, *exc):
        _FILE_SEM.release()
        return False


def _event(kind: str, **fields) -> None:
    """A line in the job's _events.jsonl (speedlog), never with the key; never fails the caller."""
    try:
        import speedlog
        speedlog.event(kind, **fields)
    except Exception:                                          # noqa: BLE001 - a log line is never worth the call
        pass


def _say(text: str) -> None:
    try:
        import speedlog
        speedlog.say(text)
    except Exception:                                          # noqa: BLE001
        try:
            print(text, flush=True)
        except Exception:                                      # noqa: BLE001
            pass


def _next_utc_midnight(now: float = None) -> float:
    d = datetime.datetime.fromtimestamp(now if now is not None else time.time(), datetime.timezone.utc)
    nxt = (d + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
    return nxt.timestamp()


def _shared_read() -> dict:
    try:
        d = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _shared_put(**fields) -> None:
    try:
        d = _shared_read()
        d.update(fields)
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_name(STATE_FILE.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass


def _quota_off() -> str:
    """Why Wagami is resting until midnight UTC (its daily quota is spent here or in another Frontier), else ''."""
    now = time.time()
    if _STATE["quota_until"] > now:
        return _STATE["quota_why"] or "daily quota spent"
    if now - _STATE["peek"] >= 30:
        _STATE["peek"] = now
        d = _shared_read()
        try:
            until = float(d.get("quota_until") or 0)
        except (TypeError, ValueError):
            until = 0.0
        if until > now:
            _STATE.update(quota_until=until, quota_why=str(d.get("quota_why") or "daily quota spent")[:160])
            return _STATE["quota_why"]
    return ""


def why_off() -> str:
    """'' when Wagami can be asked now, else the reason (no key, switched off, refused key, quota, resting)."""
    if not _key():
        return "no WAGAMI_API_KEY"
    if not _switch_on():
        return "FRONTIER_FAST_WAGAMI=0"
    if _STATE["dead"]:
        return _STATE["dead"]
    q = _quota_off()
    if q:
        return q
    if _STATE["rest_until"] > time.time():
        return f"resting after failures ({_STATE['rest_until'] - time.time():.0f} s left)"
    return ""


def enabled() -> bool:
    """Wagami can be asked now (a key, the switch on, not refused, not out of quota, not resting)."""
    return not why_off()


def clips_on() -> bool:
    """Wagami cuts the clips too — the DEFAULT since 2026-10-16 (Robin: "dal bych wagami jako default, je to rychlejší";
    WAGAMI_CLIPS=0 turns it off) — while Wagami is usable for media: a key whose downloads the provider has not
    switched on answers the first clip with a refusal, `clips_dead` is set and every later clip goes to yt-dlp. Five clips
    in a row that failed for Wagami's own reasons rest them for WAGAMI_CLIP_REST_S (600 s, _clip_err)."""
    if _env("WAGAMI_CLIPS").lower() in ("0", "false", "no", "off"):
        return False
    now = time.time()
    return (enabled() and not _STATE["clips_dead"] and _STATE["clip_quota_until"] <= now
            and _STATE["clip_rest_until"] <= now)


def count() -> dict:
    """What this process asked Wagami (calls, waits, errors by kind) — for the job's log line."""
    with _LOCK:
        return dict(_COUNT)


def reset() -> None:
    """Forget this process's state (tests; a new key saved)."""
    with _LOCK:
        _WINDOW.clear()
        _COUNT.clear()
        _STATE.update(dead="", rest_until=0.0, fails=[], clips_dead="", quota_until=0.0, quota_why="",
                      clip_quota_until=0.0, peek=0.0, clip_errs=0, clip_rest_until=0.0, files_only_until=0.0,
                      told_update=False)
        _CAPS.update(t=0.0, caps={})
        _LINKS.clear()
        _PENDING.clear()


def _minute_slot() -> None:
    """Wait until this call fits the per-minute cap (WAGAMI_PER_MIN, 120: a sliding 60-second window)."""
    cap = max(1, int(_num("WAGAMI_PER_MIN", 120)))
    if _cap("per_min") and not _env("WAGAMI_PER_MIN"):
        cap = min(cap, _cap("per_min"))
    while True:
        with _LOCK:
            now = time.time()
            while _WINDOW and now - _WINDOW[0] >= 60.0:
                _WINDOW.popleft()
            if len(_WINDOW) < cap:
                _WINDOW.append(now)
                return
            wait = 60.0 - (now - _WINDOW[0]) + 0.05
        _inc("minute_waits")
        time.sleep(max(0.05, min(wait, 5.0)))


def _ok() -> None:
    with _LOCK:
        _STATE["fails"] = []


def _failed(why: str) -> None:
    """A network failure or a server error: three in WAGAMI_REST_WINDOW_S (120 s) rest Wagami for WAGAMI_REST_S (300 s)."""
    now = time.time()
    with _LOCK:
        f = [t for t in _STATE["fails"] if now - t < _num("WAGAMI_REST_WINDOW_S", 120.0)] + [now]
        _STATE["fails"] = f
        rest = len(f) >= max(1, int(_num("WAGAMI_REST_FAILS", 3)))
        if rest:
            _STATE["rest_until"] = now + _num("WAGAMI_REST_S", 300.0)
            _STATE["fails"] = []
    if rest:
        _event("wagami_rest", why=why[:140], rest_s=_num("WAGAMI_REST_S", 300.0))


def _kill(why: str) -> None:
    with _LOCK:
        first = not _STATE["dead"]
        _STATE["dead"] = why
    if first:
        _event("wagami_off", why=why[:160])
        _say(f"    Wagami: {why} — not asked again in this run (the old path takes over)")


def _retry_after(r, default: float = 5.0) -> float:
    try:
        v = float((r.headers or {}).get("Retry-After") or (r.headers or {}).get("retry-after") or 0)
    except (TypeError, ValueError, AttributeError):
        v = 0.0
    return v if v > 0 else default


def _session():
    s = getattr(_TL, "s", None)
    if s is None:
        s = requests.Session()
        _TL.s = s
    return s


def _http(method: str, url: str, **kw):
    """One HTTP request (a thread's own keep-alive session). The tests replace this function."""
    return _session().request(method, url, **kw)


def _body(r) -> dict:
    try:
        d = r.json()
        return d if isinstance(d, dict) else {"ok": False, "error": str(d)[:200]}
    except (ValueError, AttributeError):
        return {}


def _daily(msg: str) -> bool:
    return bool(re.search(r"\bdaily\b|\bper day\b|\btoday\b|\bday\b", msg or "", re.I))


def _limits_left() -> dict:
    """GET /v1/limits (free) — {} when it cannot be read."""
    try:
        r = _http("GET", f"{BASE}/v1/limits", headers=_headers(), timeout=(10, 20))
        d = _body(r)
        return d.get("limits") or {} if r.status_code == 200 else {}
    except requests.RequestException:
        return {}


def _headers() -> dict:
    return {"Authorization": f"Bearer {_key()}", "Accept": "application/json", "User-Agent": UA}


def _call(method: str, path: str, body: dict = None, budget: float = None, timeout: float = None,
          wait_busy: bool = True, media: bool = False, stream: bool = False, endpoint_only: bool = False):
    """One API call: the parsed JSON (dict), or the response itself with `stream`. Raises WagamiError.
    `budget`: seconds this call may spend waiting out 429 / 503 answers (WAGAMI_WAIT_S, 60). `wait_busy`: a 503 "busy"
    (YouTube slow behind Wagami) is waited out too — False hands it straight back (the caller has a quicker way).
    `endpoint_only`: a call the render can do without (images()): a 403 not_permitted ("denied") or a 402 ("credits")
    stops only this call — it never switches Wagami off for the run. Its network errors, 5xx and answers without data
    are raised at once (no retry: the caller has another source) and never touch the shared failure count that rests
    Wagami — the footage and clips of the same render keep Wagami while only the image search is broken."""
    why = why_off()
    if why:
        raise WagamiError(f"Wagami not asked: {why}", kind="quota" if "quota" in why else "off")
    budget = _num("WAGAMI_WAIT_S", 60.0) if budget is None else float(budget)
    deadline = time.time() + max(0.0, budget)
    # requests' read timeout: the seconds WITHOUT A BYTE, never a cap on the whole answer. 100 s by default (90 before
    # 10-21): Wagami ends a data call that runs past 90 s itself with a 504 and a Retry-After, which is waited out below
    read_s = _num("WAGAMI_TIMEOUT_S", 100.0) if timeout is None else float(timeout)
    url = f"{BASE}{path}"
    tries = 0
    while True:
        tries += 1
        _TL.rid = ""
        _minute_slot()
        sem = _sem()
        sem.acquire()
        t0 = time.time()
        try:
            _inc("calls")
            r = _http(method, url, headers=_headers(), json=body if method == "POST" else None,
                      timeout=(10, read_s), stream=stream)
        except requests.RequestException as e:
            r = e
        finally:
            # every way out gives the slot back (10-21: an exception that was not a RequestException kept it, and once
            # the slots were gone every later Wagami call of the process waited forever)
            sem.release()
        if isinstance(r, requests.RequestException):
            e = r
            _inc("network")
            if not endpoint_only:
                _failed(type(e).__name__)
            if (tries < 2 and not endpoint_only and time.time() + 2.0 < deadline and not isinstance(e, requests.Timeout)
                    and not why_off()):
                time.sleep(2.0)
                continue
            raise WagamiError(f"Wagami {path}: {type(e).__name__}", kind="network", retry=True)
        st = r.status_code
        try:
            _TL.rid = str((r.headers or {}).get("X-Request-Id") or (r.headers or {}).get("x-request-id") or "")[:40]
        except (AttributeError, TypeError):
            _TL.rid = ""
        if 200 <= st < 300:
            if stream:
                _ok()
                return r
            d = _body(r)
            if d.get("ok") is False or (not d and st != 204):
                if not endpoint_only:
                    _failed("200 without an answer")
                raise WagamiError(f"Wagami {path}: {str(d.get('error') or 'no answer')[:160]}", kind="error",
                                  cls=str(d.get("class") or ""), status=st)
            if not endpoint_only:
                _ok()
            _inc("ok")
            if time.time() - t0 >= 20:
                _event("wagami_slow", path=path, s=round(time.time() - t0, 1))
            return d
        d = _body(r)
        msg = " ".join(str(d.get("error") or r.text or "").split())[:200] if hasattr(r, "text") else ""
        cls = str(d.get("class") or "")
        if st in (429, 503, 504):
            wait = _retry_after(r, 5.0 if st == 429 else 10.0)
            if st == 429 and cls.replace("account_", "") == "endpoint_quota":
                # one endpoint's own daily cap (10-19: two /v1/videos batches a day): the others keep working, so nothing
                # is switched off — the caller takes another route (videos(): single lookups)
                _inc("endpoint_quota")
                if media:
                    with _LOCK:
                        _STATE["clip_quota_until"] = _next_utc_midnight()
                raise WagamiError(f"Wagami {path}: this endpoint's daily cap is spent ({msg[:80]})", kind="quota",
                                  cls=cls, status=st)
            if st == 429 and (_daily(msg) or cls.replace("account_", "") in ("quota", "daily", "daily_quota",
                                                                             "download_quota")):
                # the free /v1/limits decides; only when it cannot be read does the message alone (a "daily" that
                # does not also speak of the minute or of calls at once)
                left = _limits_left()
                dl = left.get("daily_downloads_left") if media else left.get("daily_requests_left")
                spent = (isinstance(dl, (int, float)) and not isinstance(dl, bool) and dl <= 0) or (
                    not left and not re.search(r"minute|at once|concurren|in flight", msg, re.I))
                if spent:
                    until = _next_utc_midnight()
                    if media:
                        with _LOCK:
                            _STATE["clip_quota_until"] = until
                        raise WagamiError(f"Wagami: today's downloads are spent ({msg[:80]})", kind="quota",
                                          status=st)
                    with _LOCK:
                        _STATE.update(quota_until=until, quota_why=f"daily quota spent ({msg[:80]})")
                    _shared_put(quota_until=until, quota_why=f"daily quota spent ({msg[:80]})")
                    _event("wagami_quota", why=msg[:140])
                    raise WagamiError(f"Wagami: today's quota is spent ({msg[:80]})", kind="quota", status=st)
            if st in (503, 504) and not wait_busy:
                _inc("busy")
                raise WagamiError(f"Wagami {path}: busy ({msg[:100]})", kind="busy", retry=True, wait_s=wait,
                                  cls=cls, status=st)
            if time.time() + wait <= deadline:
                _inc("waits")
                _event("wagami_wait", path=path, status=st, wait_s=round(wait, 1))
                time.sleep(wait)
                continue
            _inc("busy")
            raise WagamiError(f"Wagami {path}: HTTP {st} after waiting ({msg[:100]})", kind="busy", retry=True,
                              wait_s=wait, cls=cls, status=st)
        if st == 422:
            _inc("unavailable")
            kind = "not_found" if cls in ("not_found", "no_tab") else ("too_long" if cls == "too_long" else "unavailable")
            raise WagamiError(f"Wagami {path}: {cls or 'unavailable'} — {msg[:120]}", kind=kind, cls=cls, status=st)
        if endpoint_only and (st == 402 or (st == 403 and cls == "not_permitted")):
            # this key may not make this call, or the account cannot pay for it (out_of_credits, key_credit_cap…):
            # the YouTube calls of the same render keep working (a 403 below switches Wagami off for the whole run)
            kind = "credits" if st == 402 else "denied"
            raise WagamiError(f"Wagami {path}: HTTP {st} {cls + ' ' if cls else ''}{msg[:120]}", kind=kind, cls=cls,
                              status=st)
        if st in (401, 403):
            if media and (cls == "media_off" or re.search(r"download", msg, re.I)):
                with _LOCK:
                    _STATE["clips_dead"] = msg or "downloads are not enabled for this key"
                raise WagamiError(f"Wagami: downloads are off for this key ({msg[:100]})", kind="clips_off",
                                  cls=cls, status=st)
            _kill(f"the key was refused (HTTP {st}: {msg[:100]})")
            raise WagamiError(f"Wagami refused the key: HTTP {st} {msg[:100]}", kind="off", cls=cls, status=st)
        if st in (400, 404, 411, 413):
            raise WagamiError(f"Wagami {path}: HTTP {st} {msg[:120]}", kind="bad", cls=cls, status=st)
        if st in (409, 410):
            if cls == "links_only" or d.get("update_required"):
                # the API moved again: Wagami's answer names the call to send instead — its fields go to the log once
                # (the 5-in-a-row rule rests the clips meanwhile and yt-dlp cuts them)
                ex = d.get("example")
                with _LOCK:
                    first = not _STATE.get("told_update")
                    _STATE["told_update"] = True
                if first:
                    _event("wagami_update_required", path=path, cls=cls, msg=msg[:160],
                           example=sorted(ex)[:20] if isinstance(ex, dict) else _clean(ex)[:200])
            raise WagamiError(f"Wagami {path}: HTTP {st} {cls + ' ' if cls else ''}{msg[:120]}", kind="error",
                              retry=st == 409, cls=cls, status=st)
        if not endpoint_only:
            _failed(f"HTTP {st}")
        if st >= 500 and not endpoint_only and time.time() + 3.0 < deadline and tries < 3 and not why_off():
            time.sleep(3.0)
            continue
        raise WagamiError(f"Wagami {path}: HTTP {st} {msg[:120]}", kind="error", retry=st >= 500, cls=cls, status=st)


# ── the endpoints ───────────────────────────────────────────────────────────────────────────────────────────────────
def search(query: str, limit: int = 20, kind: str = "video", duration: str = "", sort: str = "", upload: str = "",
           features=None, budget: float = None, timeout: float = None) -> list:
    """YouTube's search: [{id, title, duration (s), channel, channel_id, views, published_ts, is_short, live,
    thumbnail, url}] in YouTube's order. duration: short (<4 min) | medium (4–20) | long (>20); sort: relevance |
    views | date | rating; upload: hour | today | week | month | year; features: [hd, 4k, subtitles, creative_commons…]."""
    body = {"query": str(query or "")[:300], "kind": kind or "video", "limit": max(1, min(100, int(limit or 20)))}
    for k, v in (("duration", duration), ("sort", sort), ("upload", upload)):
        if v:
            body[k] = v
    if features:
        body["features"] = list(features)
    d = _call("POST", "/v1/search", body, budget=budget, timeout=timeout)
    return [x for x in (d.get("items") or []) if isinstance(x, dict) and x.get("id")]


def images(query: str, limit: int = 30, safe: str = "off", budget: float = None, timeout: float = None,
           **filters) -> list:
    """Image search, POST /v1/images (10-25): [{id, title, url (the picture's own address), page (the page it is on),
    host, width, height, format, thumb, fetch}]. 4 credits ($2 per 1,000) when it finds a picture, nothing when it finds
    none. `thumb` is a small preview (free) and `fetch` the full picture through Wagami (3 credits, once per link); both
    are signed links that need no key and end after 24 hours. safe: strict | moderate (Wagami's default) | off.
    filters: size, type, layout, color, license, time, people, min_width, min_height, format, page (Wagami's names).
    A key without the images.search permission (WagamiError "denied") or without credits ("credits") stops only this."""
    body = {"query": str(query or "")[:200], "limit": max(1, min(100, int(limit or 30)))}
    if safe:
        body["safe"] = safe
    body.update({k: v for k, v in filters.items() if v not in (None, "")})
    d = _call("POST", "/v1/images", body, budget=budget, timeout=timeout, endpoint_only=True)
    return [x for x in (d.get("items") or []) if isinstance(x, dict) and str(x.get("url") or "").startswith("http")]


def video(ref: str, page: bool = False, budget: float = None, timeout: float = None) -> dict:
    """One video's metadata: title, channel, duration, upload_date, views, chapters, heatmap, tags, availability,
    caption_langs, auto_caption_langs, audio_languages, max_height, resolutions, has_storyboard…"""
    body = {"ref": str(ref)}
    if page:
        body["page"] = True
    d = _call("POST", "/v1/video", body, budget=budget, timeout=timeout)
    v = d.get("video")
    if not isinstance(v, dict):
        raise WagamiError(f"Wagami /v1/video: no video for {str(ref)[:40]}", kind="error")
    return v


def _utc_day() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def _batch_take() -> bool:
    """One of today's batch calls (POST /v1/videos: WAGAMI_BATCHES_PER_DAY, 2 a key a day since 10-19), counted for
    every Frontier on this computer (~/.frontier/wagami_state.json); False once today's are spent."""
    day = _utc_day()
    with _LOCK:
        d = _shared_read()
        used = int(_f(d.get("batch_used"))) if d.get("batch_day") == day else 0
        if used >= max(0, int(_num("WAGAMI_BATCHES_PER_DAY", 2))):
            return False
        _shared_put(batch_day=day, batch_used=used + 1)
    return True


def videos(refs, page: bool = False, budget: float = None, timeout: float = None, workers: int = 0) -> dict:
    """{id: metadata} for many videos. Wagami 10-19 (Zavy; docs "Videos (batch)"): a batch call takes up to 25 videos
    and a key gets 2 of them a day, while single lookups (POST /v1/video) are not counted against that — the old 50 a
    call failed past the second batch and every height went to a yt-dlp probe. So up to WAGAMI_SINGLE_MAX (4) videos
    are looked up one by one, more go in batches of WAGAMI_BATCH (25) while today's batch calls last (_batch_take; a
    refused batch spends them), and the rest one by one, side by side up to the calls-at-once cap (at most
    WAGAMI_SINGLE_LIMIT, 400, a call: the caller probes the others as before). A video Wagami could not read comes back
    as {"id", "error": {"class", "error"}}; one that failed otherwise is left out (raised only when nothing came back)."""
    ids = list(dict.fromkeys(str(x) for x in refs or () if str(x).strip()))
    if not ids:
        return {}
    out, errs, singles = {}, [], []
    if len(ids) <= max(0, int(_num("WAGAMI_SINGLE_MAX", 4))):
        singles = list(ids)
    else:
        size = max(1, min(25, int(_num("WAGAMI_BATCH", 25))))
        for k in range(0, len(ids), size):
            b = ids[k:k + size]
            if not _batch_take():
                singles += b
                continue
            body = {"refs": b}
            if page:
                body["page"] = True
            try:
                d = _call("POST", "/v1/videos", body, budget=budget, timeout=timeout)
            except WagamiError as e:
                if e.kind == "quota" or (e.status == 429 and e.wait_s > 300):
                    _shared_put(batch_day=_utc_day(), batch_used=10 ** 6)   # the server counts them: no more today
                singles += b                                              # (a failed batch never loses its videos)
                continue
            for it in d.get("items") or []:
                if isinstance(it, dict) and it.get("id"):
                    out[str(it["id"])] = it
    singles = [v for v in singles if v not in out][:max(0, int(_num("WAGAMI_SINGLE_LIMIT", 400)))]
    if singles:
        def one(v):
            try:
                return v, video(v, page=page, budget=budget, timeout=timeout)
            except WagamiError as e:
                if e.status == 422:                                  # YouTube's own answer about that video
                    return v, {"id": v, "error": {"class": e.cls, "error": str(e)[:160]}}
                return v, e
        # footage express (10-21): many single lookups get WAGAMI_SINGLES_BUDGET_S in all — measured on the PL film's
        # 164 candidates, each /v1/video answered in 20-58 s on a key of 2 calls at once: 14.3 min for the heights
        # alone. What is not back by then is left out: the caller reads those heights the old way (thumbnail, API, probe).
        # Speed 10-23 (F-P5): 8 s, not 45 — on Concorde 10-22 the 45 s were a flat wait in all 3 restarts (180 asked, 60
        # answered, 6 heights usable at its 1080 floor, ~4 s of probing). A height not read here is probed with yt-dlp;
        # a video's caption languages not read here leave plan_focus's Wagami captions at "en" and, when Wagami has no
        # English track, the info file's own order (English, then the video's language) — the same order.
        # WAGAMI_SINGLES_BUDGET_S=45: as before; 0: no cap
        cap_s = _num("WAGAMI_SINGLES_BUDGET_S", 8.0) if len(singles) > max(0, int(_num("WAGAMI_SINGLE_MAX", 4))) else 0
        n = max(1, min(len(singles), 8, int(workers or _num("WAGAMI_CONCURRENCY", 4))))
        t0, got = time.time(), []
        if n == 1:
            for v in singles:
                if cap_s and time.time() - t0 > cap_s:
                    break
                got.append(one(v))
        else:
            from concurrent.futures import ThreadPoolExecutor, wait
            ex = ThreadPoolExecutor(max_workers=n)
            futs = [ex.submit(one, v) for v in singles]
            done, _late = wait(futs, timeout=cap_s or None)
            for f in futs:
                if f not in done:
                    f.cancel()                                       # (the calls under way end on their own)
            ex.shutdown(wait=False)
            got = [f.result() for f in futs if f in done]
        if len(got) < len(singles):
            _inc("singles_left")
            _event("wagami_singles_left", asked=len(singles), answered=len(got), budget_s=cap_s)
        for v, it in got:
            if isinstance(it, WagamiError):
                errs.append(it)
            elif isinstance(it, dict):
                out[str(it.get("id") or v)] = it
    if errs and not out:
        raise errs[0]
    return out


def captions(ref: str, lang: str = "en", budget: float = None, timeout: float = None, wait_busy: bool = True) -> dict:
    """Timed captions, the manual track first, then the automatic one: {"id", "lang", "kind", "lines": [{t, d, text}]}.
    A video without captions in `lang` raises WagamiError(kind="not_found" | "unavailable")."""
    d = _call("POST", "/v1/captions", {"ref": str(ref), "lang": lang or "en"}, budget=budget, timeout=timeout,
              wait_busy=wait_busy)
    c = d.get("captions")
    if not isinstance(c, dict):
        raise WagamiError(f"Wagami /v1/captions: no captions for {str(ref)[:40]} ({lang})", kind="not_found")
    c["lines"] = [x for x in (c.get("lines") or []) if isinstance(x, dict) and str(x.get("text") or "").strip()]
    return c


def transcript(ref: str, lang: str = "en", budget: float = None, timeout: float = None) -> str:
    """The captions as plain text ('' when the answer holds none)."""
    d = _call("POST", "/v1/transcript", {"ref": str(ref), "lang": lang or "en"}, budget=budget, timeout=timeout)
    return " ".join(str(d.get("transcript") or "").split())


def storyboard(ref: str, budget: float = None, timeout: float = None) -> dict:
    """YouTube's preview sprites: {"id", "duration", "rows", "cols", "frame_width", "frame_height", "sheets": [urls]}."""
    d = _call("POST", "/v1/storyboard", {"ref": str(ref)}, budget=budget, timeout=timeout)
    sb = d.get("storyboard")
    if not isinstance(sb, dict) or not sb.get("sheets"):
        raise WagamiError(f"Wagami /v1/storyboard: none for {str(ref)[:40]}", kind="not_found")
    return sb


def storyboard_frames(sb: dict) -> list:
    """[(seconds, sheet url, column, row)] — where each tile of a storyboard sits on the video's clock (the tiles are
    spread evenly over its duration, cols x rows to a sheet)."""
    try:
        cols, rows, dur = int(sb.get("cols") or 0), int(sb.get("rows") or 0), float(sb.get("duration") or 0)
        sheets = list(sb.get("sheets") or [])
    except (TypeError, ValueError):
        return []
    per = cols * rows
    if per <= 0 or dur <= 0 or not sheets:
        return []
    total = per * len(sheets)
    step = dur / total
    out = []
    for k in range(total):
        out.append((round(k * step, 2), sheets[k // per], (k % per) % cols, (k % per) // cols))
    return out


def related(ref: str, limit: int = 20, budget: float = None, timeout: float = None) -> list:
    d = _call("POST", "/v1/related", {"ref": str(ref), "limit": max(1, min(50, int(limit or 20)))}, budget=budget,
              timeout=timeout)
    return [x for x in (d.get("items") or []) if isinstance(x, dict) and x.get("id")]


def channel(ref: str, budget: float = None, timeout: float = None) -> dict:
    """A channel's about facts: {id, title, handle, subscribers, views, video_count, joined, country, links, avatar,
    banner, description…}."""
    d = _call("POST", "/v1/channel", {"ref": str(ref)}, budget=budget, timeout=timeout)
    c = d.get("channel")
    if not isinstance(c, dict):
        raise WagamiError(f"Wagami /v1/channel: nothing for {str(ref)[:60]}", kind="not_found")
    return c


def channel_videos(ref: str, tab: str = "videos", sort: str = "newest", limit: int = 60, budget: float = None,
                   timeout: float = None) -> list:
    """One channel tab: [{id, title, views, duration, published_ts, is_short, live, thumbnail, url}]."""
    d = _call("POST", "/v1/channel/videos", {"ref": str(ref), "tab": tab or "videos", "sort": sort or "newest",
                                             "limit": max(1, min(1000, int(limit or 60)))}, budget=budget,
              timeout=timeout)
    return [x for x in (d.get("items") or []) if isinstance(x, dict) and x.get("id")]


def limits() -> dict:
    """GET /v1/limits (free): {"limits": {per_min_left, daily_requests_left, daily_downloads_left}, "caps": {…}}."""
    if not _key():
        raise WagamiError("no WAGAMI_API_KEY", kind="off")
    r = _http("GET", f"{BASE}/v1/limits", headers=_headers(), timeout=(10, 30))
    d = _body(r)
    if r.status_code != 200:
        raise WagamiError(f"Wagami /v1/limits: HTTP {r.status_code} {str(d.get('error') or '')[:100]}", kind="error",
                          status=r.status_code)
    return d


# ── media (on by default since 10-16; WAGAMI_CLIPS=0 off; a key without downloads falls back to yt-dlp) ─────────
# Wagami 2026-10-18 23:58 UTC (Zavy, #general-chat 1561528959211020428 / 1561529035786559661): media moved to the
# caller's side. /v1/clip, /v1/download and /v1/audio must send "delivery": "links" — without it a 409 links_only — and
# answer at once with the picture and the sound as links (no key needed, 5 hours, byte ranges); this computer reads the
# range it needs and cuts it. Frontier 6.0.1 still ordered files: every clip came back 409 and went to yt-dlp
# (JamesWatson 10-19: 355 wagami_clip_failed in ~20 videos). Measured 10-21 on a real link: the order answers in ~5 s;
# a 5.6-s cut takes 6.6-21 s (two range requests: the index, then the data from the keyframe before the start, at the
# 1.7-3 Mbit/s one connection gets); five cuts side by side from one link, on a key of 2 calls at once, none refused.
# A clip order's link is the video's WHOLE picture stream, so every later section of that video in the next hours is
# cut from it without another order (one download a video, not one a shot; WAGAMI_LINK_REUSE=0: an order every clip).
# The old file flow stays only for a server that answers 409 files_only (its links switched off for a while).
_LINKS: dict = {}          # (video, height) -> {"url", "until", "duration", …}: its picture stream's link
_LINK_LOCKS: dict = {}     # (video, height) -> a lock: two cuts of one video wait for one order, not two
_PENDING: dict = {}        # (video, start, end, height) -> (file id, until): a files_only order not ready in time
_DISK_LOCK = threading.Lock()


# footage express (10-21): the links outlive the process. A link is the video's whole picture stream for 5 hours and
# "never counts again", so a render restarted, a replacement round in another process, the next video of a series from
# the same sources or a measurement run cuts from the link already ordered instead of spending another of the key's
# daily downloads (Robin's own key: 20 a day). LINKS_FILE keeps them per key (a short hash of it, never the key),
# readable by this user only; WAGAMI_LINK_CACHE=0: links live in this process only, as before.
def _links_on() -> bool:
    return _env("WAGAMI_LINK_CACHE").lower() not in ("0", "false", "no", "off") and \
        _env("WAGAMI_LINK_REUSE").lower() not in ("0", "false", "no", "off")


def _links_path() -> Path:
    return Path(_env("WAGAMI_LINKS_FILE") or LINKS_FILE)


def _kid() -> str:
    import hashlib
    return hashlib.sha256(_key().encode("utf-8")).hexdigest()[:12]


def _disk_links(update=None) -> dict:
    """This key's links on disk ({"video|height": link}), the expired ones left out; with `update(links)` the links are
    changed and written back (one writer at a time: a lock file, then a whole-file replace). Never raises."""
    f = _links_path()
    kid = _kid()
    try:
        import fcntl
    except ImportError:                                        # Windows: the thread lock alone
        fcntl = None
    with _DISK_LOCK:
        lk = None
        try:
            if update is not None:
                f.parent.mkdir(parents=True, exist_ok=True)
                lk = open(str(f) + ".lock", "a")
                if fcntl is not None:
                    fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                d = d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                d = {}
            now = time.time()
            mine = {k: v for k, v in (d.get(kid) or {}).items() if isinstance(v, dict) and _f(v.get("until")) > now}
            if update is None:
                return mine
            update(mine)
            d = {k_: {n: v for n, v in rows.items() if isinstance(v, dict) and _f(v.get("until")) > now}
                 for k_, rows in d.items() if isinstance(rows, dict) and k_ != kid}
            d[kid] = mine
            tmp = f.with_name(f.name + f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)                           # a link is a bearer token for 5 hours
            except OSError:
                pass
            os.replace(tmp, f)
            return mine
        except Exception:                                      # noqa: BLE001 - the links stay in memory then
            return {}
        finally:
            if lk is not None:
                try:
                    lk.close()
                except OSError:
                    pass


def _clean(text) -> str:
    """A message fit for a log line: one line, no media link, nothing like a key."""
    t = " ".join(str(text or "").split())
    t = re.sub(r"/v1/media/[^\s\"'<>,)]+", "/v1/media/…", t)
    t = re.sub(r"\bytg_[A-Za-z0-9_\-]+", "ytg_…", t)
    k = _key()
    return (t.replace(k, "…") if k else t)[:240]


def _f(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def caps(refresh: bool = False) -> dict:
    """The key's own caps from GET /v1/limits (free; read again after 30 min, after 5 when the read failed): per_min,
    max_concurrent, daily_downloads, max_seconds (0: none), max_height… — {} when they cannot be read. Once read, they
    bound the calls at once, the calls a minute (unless WAGAMI_CONCURRENCY / WAGAMI_PER_MIN are set) and the clip length."""
    now = time.time()
    with _LOCK:
        c, t = dict(_CAPS["caps"] or {}), _CAPS["t"]
    if not refresh and t and now - t < (1800.0 if c else 300.0):
        return c
    if not _key():
        return {}
    try:
        r = _http("GET", f"{BASE}/v1/limits", headers=_headers(), timeout=(10, 20))
        d = _body(r) if r.status_code == 200 else {}
    except Exception:                                          # noqa: BLE001 - the defaults stand
        d = {}
    got = d.get("caps") if isinstance(d.get("caps"), dict) else {}
    with _LOCK:
        _CAPS.update(t=now, caps=dict(got))
    return dict(got)


def clip_max_s() -> float:
    """The longest clip asked of Wagami: WAGAMI_CLIP_MAX_S (60 s; 30 before 10-21 — the docs allow 600: JamesWatson's 14
    too_long went to yt-dlp), within the key's own max_seconds once caps() has read it (Robin's own key: 180)."""
    m = _num("WAGAMI_CLIP_MAX_S", 60.0)
    k = _cap("max_seconds")
    return min(m, float(k)) if k > 0 else m


def _media_path(u) -> str:
    """A stream's link as a path on Wagami ('/v1/media/…'), else '' — a link to any other host is never fetched."""
    u = str(u or "").strip()
    if u.startswith(BASE + "/"):
        u = u[len(BASE):]
    ok = re.fullmatch(r"/v1/media/[A-Za-z0-9_\-.~%=]+(?:/[A-Za-z0-9_\-.~%=]+)*(?:\?[A-Za-z0-9_\-.~%=&]*)?", u)
    return u if ok and ".." not in u else ""


def _streams(d: dict, kind: str) -> list:
    """The answer's streams of one kind (video / audio) whose link is on Wagami."""
    out = []
    for s in (d.get("streams") or []) if isinstance(d, dict) else []:
        if isinstance(s, dict) and s.get("kind") == kind and _media_path(s.get("url")):
            out.append(dict(s, url=_media_path(s.get("url"))))
    return out


def _probe(path) -> tuple:
    """(width, height, seconds) of a file's picture; (0, 0, seconds) for sound alone; (0, 0, 0.0) when unreadable."""
    try:
        p = subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type,width,height:format=duration", "-of", "json", str(path)],
                           capture_output=True, text=True, timeout=60)
        j = json.loads(p.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0, 0, 0.0
    v = next((s for s in j.get("streams") or [] if s.get("codec_type") == "video"), {})
    return int(v.get("width") or 0), int(v.get("height") or 0), _f((j.get("format") or {}).get("duration"))


def _net_args(stall: float) -> list:
    """ffmpeg's HTTP rules for a media link: a read that gets no byte for `stall` seconds is dropped and the link asked
    again with a Range from the byte it had (measured 10-21 against a link that stalls / drops halfway: without
    -reconnect ffmpeg ENDS WITH EXIT CODE 0 and a third of the clip; with it, the whole clip, resumed at that byte)."""
    return ["-rw_timeout", str(int(max(1.0, stall) * 1e6)), "-reconnect", "1", "-reconnect_on_network_error", "1",
            "-reconnect_on_http_error", "5xx", "-reconnect_delay_max", "10",
            "-reconnect_max_retries", str(max(1, int(_num("WAGAMI_RESUMES", 8)))), "-user_agent", UA]


def _watched(cmd: list, out: Path, stall: float) -> tuple:
    """(exit code, why it was stopped or '', its last error line) of an ffmpeg that writes `out`. Stopped only when
    `out` has not grown for 2 x `stall` seconds (a link that trickles under ffmpeg's own stall rule) or past
    WAGAMI_CUT_CEILING_S (1800 s, a last resort no moving clip reaches) — never a total timeout on a moving transfer."""
    ceiling = _num("WAGAMI_CUT_CEILING_S", 1800.0)
    with tempfile.TemporaryFile() as err:
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
        except OSError as e:
            return 127, "", f"ffmpeg would not start ({type(e).__name__})"
        t0 = last_t = time.time()
        last, why = -1, ""
        while True:
            try:
                p.wait(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                pass
            now = time.time()
            try:
                size = out.stat().st_size
            except OSError:
                size = 0
            if size != last:
                last, last_t = size, now
            elif now - last_t > 2 * stall:
                why = f"no new bytes for {now - last_t:.0f} s"
            if now - t0 > ceiling:
                why = f"still running after {ceiling:.0f} s"
            if why:
                p.kill()
                p.wait()
                break
        err.seek(0)
        tail = [x for x in err.read()[-4000:].decode("utf-8", "replace").splitlines() if x.strip()]
    return p.returncode, why, (tail[-1] if tail else "")


def _cut(src: str, a: float, b: float, dest: Path, copy: bool = True, audio: bool = False) -> float:
    """[a, b] of the stream at `src` (a link on Wagami) into `dest` (MP4): ffmpeg seeks in the stream's own index and
    reads just that range. `copy` (WAGAMI_CUT_COPY, default): the packets as they are — the keyframe before `a` comes
    along and an edit list starts the file on the very frame asked for (measured 10-21: first frame identical to an
    accurate seek, 6.000 s for 6 s; the yt-dlp copy path works the same way) — no encode at all; else, or when a copy
    will not make a good file, libx264 veryfast crf 13 (an intermediate: the clip's own encode follows). A result is
    kept only at the length asked for within 0.35 s (a connection lost for good leaves exit code 0 on a short file); a
    short run is tried once more from the same link, a stalled one is not (the link is dead: yt-dlp is quicker).
    Returns its length; raises WagamiError (kind gone: the link ended — order again; network: stalled; error)."""
    want = b - a
    stall = _num("WAGAMI_STALL_S", 60.0)
    cap = int(_num("WAGAMI_CLIP_MAX_MB", 300.0) * 1048576)       # R11: an unverified provider never fills the disk
    part = dest.with_name(dest.name + ".part.mp4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    pick = ["-map", "0:a:0", "-vn"] if audio else ["-map", "0:v:0", "-an", "-sn", "-dn"]
    last = ""
    for mode in (["copy"] if audio else ["copy", "encode"] if copy else ["encode"]):
        enc = ["-c", "copy"] if mode == "copy" else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "13",
                                                     "-pix_fmt", "yuv420p"]
        for _ in range(2):
            part.unlink(missing_ok=True)
            cmd = ([shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y"] +
                   _net_args(stall) + ["-ss", f"{a:.3f}", "-t", f"{want:.3f}", "-i", src] + pick + enc +
                   ["-fs", str(cap), "-f", "mp4", str(part)])
            rc, stopped, tail = _watched(cmd, part, stall)
            w, h, got = _probe(part) if part.exists() else (0, 0, 0.0)
            if rc == 0 and not stopped and (w or audio) and abs(got - want) <= 0.35:
                os.replace(part, dest)
                return got
            part.unlink(missing_ok=True)
            if stopped:
                raise WagamiError(f"Wagami media link stalled ({stopped})", kind="network", retry=True)
            if rc != 0:
                last = f"ffmpeg exit {rc}: {tail}"
                if re.search(r"\b(404|410)\b", tail):
                    raise WagamiError(f"Wagami media link ended ({_clean(tail)[:120]})", kind="gone")
                if re.search(r"protocol not found|unsupported protocol|would not start", tail, re.I):
                    # an ffmpeg without https (or none at all): no link will ever cut here — yt-dlp for this run
                    with _LOCK:
                        _STATE["clips_dead"] = f"ffmpeg here cannot read the links ({_clean(tail)[:80]})"
                    raise WagamiError(f"Wagami clips: {_STATE['clips_dead']}", kind="clips_off")
                break                                          # not the network: the next mode, or the end
            last = f"{got:.2f} s for a {want:.2f} s cut" if (w or audio) else "no picture in the cut"
    raise WagamiError(f"Wagami cut failed: {_clean(last)[:160]}", kind="error")


def _size_of(r, pos: int):
    """The whole length of what an answer sends (its Content-Range total, else Content-Length + `pos`), or None."""
    h = getattr(r, "headers", None) or {}
    m = re.search(r"/(\d+)\s*$", str(h.get("Content-Range") or h.get("content-range") or ""))
    if m:
        return int(m.group(1))
    try:
        cl = h.get("Content-Length") or h.get("content-length")
        return pos + int(cl) if cl is not None else None
    except (TypeError, ValueError):
        return None


def _fetch(url: str, dest: Path, headers: dict = None, cap_mb: float = 0.0) -> Path:
    """`url` saved to `dest`, resumed with a Range request from the byte it had whenever the connection drops or no byte
    comes for WAGAMI_STALL_S (60 s) — never a total timeout (Zavy 10-18: "a large video takes as long as your connection
    needs … resume it with a Range request from where it left off rather than ordering again"). At most WAGAMI_RESUMES
    (8) resumes; a 404 / 410 raises kind gone (order again)."""
    stall = _num("WAGAMI_STALL_S", 60.0)
    cap = int((cap_mb or _num("WAGAMI_FETCH_MAX_MB", 4000.0)) * 1048576)
    part = dest.with_name(dest.name + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    pos, size, resumes = 0, None, 0
    try:
        with open(part, "wb") as fh:
            while True:
                h = dict({"User-Agent": UA}, **(headers or {}))
                if pos:
                    h["Range"] = f"bytes={pos}-"
                why, r = "", None
                try:
                    r = _http("GET", url, headers=h, timeout=(10, stall), stream=True)
                except requests.RequestException as e:
                    why = type(e).__name__
                if r is not None:
                    try:
                        st = r.status_code
                        if st in (404, 410):
                            raise WagamiError(f"Wagami: the link or file ended (HTTP {st})", kind="gone", status=st)
                        if st == 416 and size is not None and pos >= size:
                            break
                        if st in (429, 503, 504):
                            why = f"HTTP {st}"
                            time.sleep(min(30.0, _retry_after(r, 5.0)))
                        elif st not in (200, 206):
                            raise WagamiError(f"Wagami fetch: HTTP {st}", kind="error", status=st)
                        else:
                            if st == 200 and pos:                  # the whole file again: from its first byte
                                fh.seek(0)
                                fh.truncate()
                                pos = 0
                            m = re.match(r"\s*bytes\s+(\d+)-", str((r.headers or {}).get("Content-Range") or ""))
                            if st == 206 and m and int(m.group(1)) != pos:
                                raise WagamiError(f"Wagami fetch: asked from byte {pos}, sent from {m.group(1)}",
                                                  kind="error", status=st)
                            size = _size_of(r, pos) or size
                            try:
                                for chunk in r.iter_content(1 << 20):
                                    if chunk:
                                        fh.write(chunk)
                                        pos += len(chunk)
                                        if pos > cap:
                                            raise WagamiError(f"Wagami fetch: over {cap // 1048576} MB — refused",
                                                              kind="error")
                            except requests.RequestException as e:  # (no byte for `stall` s lands here too)
                                why = type(e).__name__
                    finally:
                        try:
                            r.close()
                        except Exception:                      # noqa: BLE001
                            pass
                if size is not None and pos >= size:
                    break
                if size is None and not why:
                    break                                      # no length given: the end of the answer is the end
                why = why or f"ended at byte {pos} of {size}"
                resumes += 1
                if resumes > max(1, int(_num("WAGAMI_RESUMES", 8))):
                    raise WagamiError(f"Wagami fetch: {why} — gave up after {resumes - 1} resumes", kind="network")
                _inc("resumes")
                _event("wagami_resume", at=pos, of=size or 0, why=why[:60])
        os.replace(part, dest)
    except OSError as e:
        raise WagamiError(f"Wagami fetch: could not write it ({type(e).__name__})", kind="error")
    finally:
        part.unlink(missing_ok=True)
    return dest


def _clip_ok() -> None:
    with _LOCK:
        _STATE["clip_errs"] = 0


def _clip_err(e: "WagamiError") -> None:
    """A clip that failed for Wagami's own reasons (error / network / busy — not the video's, not a quota): five in a row
    (WAGAMI_CLIP_ERRORS, JamesWatson 10-19) rest the clips for WAGAMI_CLIP_REST_S (600 s) — yt-dlp cuts them meanwhile,
    and the next good clip starts the count again."""
    if e.kind not in ("error", "network", "busy"):
        return
    now = time.time()
    with _LOCK:
        _STATE["clip_errs"] += 1
        n = _STATE["clip_errs"]
        rest = n >= max(1, int(_num("WAGAMI_CLIP_ERRORS", 5)))
        if rest:
            _STATE["clip_errs"] = 0
            _STATE["clip_rest_until"] = now + _num("WAGAMI_CLIP_REST_S", 600.0)
    if rest:
        _event("wagami_clips_rest", errors=n, rest_s=_num("WAGAMI_CLIP_REST_S", 600.0), why=e.kind, status=e.status,
               cls=e.cls, msg=_clean(e)[:160], rid=e.rid)          # (not kind=: speedlog.event's own first argument)
        _say(f"    Wagami clips: {n} failures in a row ({_clean(e)[:90]}) — yt-dlp cuts them for the next "
             f"{_num('WAGAMI_CLIP_REST_S', 600.0) / 60:.0f} min")


def _link(ref: str, a: float, b: float, height, info: dict, fresh: bool = False) -> dict:
    """The picture stream's link of a video: the one ordered earlier when it still has WAGAMI_LINK_MARGIN_S (900 s) to
    live, else POST /v1/clip with "delivery": "links" and "audio": false (the picture alone: the cut is silent anyway),
    waiting out 429 / 503 answers for at most WAGAMI_CLIP_ORDER_WAIT_S (60 s). The order is made when the cut needs it,
    never ahead in a batch (Zavy 10-18)."""
    k = (str(ref), str(height or "best"))
    with _LOCK:
        lk = _LINK_LOCKS.setdefault(k, threading.Lock())
    with lk:
        with _LOCK:
            e = _LINKS.get(k)
        reuse = _env("WAGAMI_LINK_REUSE").lower() not in ("0", "false", "no", "off")
        margin = _num("WAGAMI_LINK_MARGIN_S", 900.0)
        if e and not fresh and reuse and e["until"] - time.time() > margin:
            info["how"] = "links_reused"
            _inc("links_reused")
            return e
        if not fresh and _links_on():                          # (ordered by another process of this computer)
            de = _disk_links().get(f"{k[0]}|{k[1]}")
            if de and _f(de.get("until")) - time.time() > margin and _media_path(de.get("url")):
                with _LOCK:
                    _LINKS[k] = de
                info["how"] = "links_reused"
                _inc("links_reused")
                _inc("links_from_disk")
                return de
        body = {"ref": str(ref), "start": round(a, 3), "end": round(b, 3), "audio": False, "delivery": "links"}
        if height not in (None, "", "best"):
            body["height"] = int(height)
        d = _call("POST", "/v1/clip", body, budget=_num("WAGAMI_CLIP_ORDER_WAIT_S", 60.0),
                  timeout=_num("WAGAMI_STALL_S", 60.0), media=True)
        _inc("clips")
        v = (_streams(d, "video") or [{}])[0]
        if not v.get("url"):
            raise WagamiError("Wagami clip: no picture stream in the answer", kind="error")
        life = _f(d.get("expires_in"), 18000.0) or 18000.0
        e = {"url": v["url"], "until": time.time() + max(60.0, min(life, 18000.0)),
             "duration": _f((d.get("video") or {}).get("duration")), "width": int(_f(v.get("width"))),
             "height": int(_f(v.get("height"))), "fps": _f(v.get("fps")), "codec": str(v.get("codec") or "")[:40]}
        with _LOCK:
            if len(_LINKS) >= 4000:                            # a server that runs for days: the oldest half goes
                for old in list(_LINKS)[:2000]:
                    _LINKS.pop(old, None)
                    _LINK_LOCKS.pop(old, None)
            _LINKS[k] = e
        if _links_on():
            _disk_links(lambda m: m.__setitem__(f"{k[0]}|{k[1]}", e))
        info["how"] = "links"
        return e


def _clip_links(ref: str, a: float, b: float, dest: Path, height, copy: bool, info: dict) -> Path:
    """The links flow of clip(): the stream's link (_link), then the cut here (_cut) — a section that runs past the
    video's end is cut to that end. A link that ended, or a reused one that would not cut, is ordered once more."""
    for attempt in range(2):
        e = _link(ref, a, b, height, info, fresh=attempt > 0)
        end, dur = b, e.get("duration") or 0.0
        if dur > 0:
            if a >= dur - 0.2:
                raise WagamiError(f"Wagami clip: {a:.1f} s is past the video's end ({dur:.1f} s)", kind="unavailable")
            end = min(b, dur)
        info.update(expect_s=round(end - a, 3), src_w=e.get("width"), src_h=e.get("height"))
        try:
            _cut(BASE + e["url"], a, end, dest, copy=copy)
            return dest
        except WagamiError as x:
            if attempt == 0 and (x.kind == "gone" or (x.kind == "error" and info.get("how") == "links_reused")):
                with _LOCK:
                    _LINKS.pop((str(ref), str(height or "best")), None)
                if _links_on():                                # (nor does any other process cut from it again)
                    _disk_links(lambda m: m.pop(f"{ref}|{height or 'best'}", None))
                continue
            if x.kind == "gone":
                x.kind = "error"
            raise
    raise WagamiError("Wagami clip: no link would cut", kind="error")


def _health_wait() -> float:
    """GET /v1/health (free): about how long a file ordered now would wait (media_queue.wait_s), 0 when unknown."""
    try:
        r = _http("GET", f"{BASE}/v1/health", headers=_headers(), timeout=(10, 20))
        return _f(((_body(r).get("media_queue") or {}) if r.status_code == 200 else {}).get("wait_s"))
    except Exception:                                          # noqa: BLE001
        return 0.0


def _delete_file(fid: str) -> None:
    try:
        _http("POST", f"{BASE}/v1/files/{fid}/delete", headers=_headers(), json={}, timeout=(10, 20))
    except Exception:                                          # noqa: BLE001 - it expires on the server anyway
        pass


def _trim_head(path: Path, want: float, info: dict) -> None:
    """A file longer than its section by 0.35 to WAGAMI_PREROLL_MAX_S (10 s) seconds loses them at its start — copied
    with an edit list, so its first frame is the one at that point; anything else stays as it is (the caller judges)."""
    w, h, got = _probe(path)
    extra = got - want
    if not w or not (0.35 < extra <= _num("WAGAMI_PREROLL_MAX_S", 10.0)):
        return
    out = path.with_name(path.name + ".head.mp4")
    try:
        subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y",
                        "-ss", f"{extra:.3f}", "-i", str(path), "-map", "0:v:0", "-an", "-c", "copy", "-f", "mp4",
                        str(out)], capture_output=True, timeout=300)
        w2, h2, got2 = _probe(out)
        if w2 and abs(got2 - want) <= 0.35:
            os.replace(out, path)
            info.update(how="files_trimmed", trimmed_s=round(extra, 2))
            _inc("clips_trimmed")
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        out.unlink(missing_ok=True)


def _clip_files(ref: str, a: float, b: float, dest: Path, height, budget, info: dict) -> Path:
    """The old file flow — only while Wagami answers 409 files_only: POST /v1/clip without `delivery`, the file's status
    asked again after the poll_after_s seconds each answer names (1-30 s; a fixed 1.5 s before) for up to
    WAGAMI_CLIP_WAIT_S (600 s; 240 before — Zavy 10-18: "keep checking for up to 10 minutes"), unless /v1/health says a
    file asked for now would wait over WAGAMI_QUEUE_MAX_S (120 s: yt-dlp is quicker then). A file that failed as busy
    is ordered once more; one not ready in time is NOT deleted (it stays for a later ask of the same clip — the old
    client deleted it and the next order went to the back of the line); a fetched one is deleted at once. The old server
    cut from a keyframe before `start` and kept the end (verified 10-21: 5 of 5 refused clips of the PL film of 10-17
    began on a real keyframe of the source within 0.03-0.06 s and ended at the section's end — 433 such clips went to
    yt-dlp in that film), so a file with extra seconds loses them at its start (_trim_head) instead of being refused."""
    wait_total = _num("WAGAMI_CLIP_WAIT_S", 600.0) if budget is None else float(budget)
    q = _health_wait()
    if q > _num("WAGAMI_QUEUE_MAX_S", 120.0):
        raise WagamiError(f"Wagami clip: the media queue is {q:.0f} s long", kind="busy", retry=True)
    key = (str(ref), round(a, 2), round(b, 2), str(height or "best"))
    body = {"ref": str(ref), "start": round(a, 3), "end": round(b, 3)}
    if height not in (None, "", "best"):
        body["height"] = int(height)
    deadline = time.time() + wait_total
    with _LOCK:
        fid, until = _PENDING.pop(key, ("", 0.0))
    if until <= time.time():
        fid = ""
    reorders = 0
    while True:
        if not fid:
            d = _call("POST", "/v1/clip", body, budget=60.0, timeout=_num("WAGAMI_STALL_S", 60.0), media=True)
            f0 = (d.get("file") or {}) if isinstance(d, dict) else {}
            fid = str(f0.get("id") or "")
            if not re.fullmatch(r"[A-Za-z0-9_\-]{3,80}", fid):
                raise WagamiError("Wagami clip: no file id in the answer", kind="error")
            _inc("clips")
            if str(f0.get("status") or "") != "ready" and _f(f0.get("poll_after_s")) > 0:
                time.sleep(max(0.0, min(min(30.0, max(1.0, _f(f0.get("poll_after_s")))), deadline - time.time())))
        st = _call("GET", f"/v1/files/{fid}", budget=30.0, timeout=_num("WAGAMI_STALL_S", 60.0), media=True)
        f = st.get("file") if isinstance(st.get("file"), dict) else {}
        status = str(f.get("status") or "")
        if status == "ready":
            break
        if status in ("failed", "expired", "deleted"):
            busy = "busy" in f"{f.get('class') or ''} {st.get('class') or ''} {f.get('error') or ''}".lower()
            fid = ""
            if (busy or status != "failed") and reorders == 0:
                reorders += 1                                  # Zavy: "failed with class busy: order it once more"
                continue
            raise WagamiError(f"Wagami clip: the file {status}{' (busy)' if busy else ''}",
                              kind="busy" if busy else "unavailable")
        if time.time() >= deadline:
            with _LOCK:
                _PENDING[key] = (fid, time.time() + 1800.0)
            raise WagamiError(f"Wagami clip: not ready in {wait_total:.0f} s (kept for a later ask)", kind="busy",
                              retry=True)
        time.sleep(max(0.0, min(min(30.0, max(1.0, _f(f.get("poll_after_s"), 3.0))), deadline - time.time())))
    try:
        _fetch(f"{BASE}/v1/files/{fid}/content", dest, headers=_headers(), cap_mb=_num("WAGAMI_CLIP_MAX_MB", 300.0))
    except WagamiError as e:
        if e.kind == "gone":
            e.kind = "unavailable"
        raise
    finally:
        _delete_file(fid)                     # fetched, or failed for good: either way no longer wanted
    if dest.stat().st_size < 1000:
        dest.unlink(missing_ok=True)
        raise WagamiError("Wagami clip: an empty file", kind="error")
    info.update(how="files", expect_s=round(b - a, 3))
    _trim_head(dest, b - a, info)
    return dest


def clip(ref: str, start: float, end: float, dest, height="best", budget: float = None, copy: bool = None,
         info: dict = None) -> Path:
    """The stretch [start, end] of a video's picture as an MP4 at `dest` (no sound): the links flow (_clip_links) — or,
    while Wagami answers 409 files_only, the old file flow (_clip_files). Unless WAGAMI_CLIPS=0; at most clip_max_s()
    (60 s) a clip, WAGAMI_FILES (6) at once. `info` (a dict) gets how (links / links_reused / files / files_trimmed),
    expect_s (the length the cut has: the section, shorter where the video ends) and s (seconds spent). Raises
    WagamiError (kind clips_off / too_long / quota / busy / unavailable / network / error); five failures in a row of
    Wagami's own (error / network / busy) rest the clips for WAGAMI_CLIP_REST_S (600 s)."""
    if not clips_on():
        raise WagamiError("Wagami clips are off (WAGAMI_CLIPS=0, no key, resting, or the provider refused downloads "
                          "for it)", kind="clips_off")
    caps()
    a, b = max(0.0, float(start)), float(end)
    if b - a > clip_max_s() + 1e-6 or b <= a:
        raise WagamiError(f"Wagami clip of {b - a:.1f} s: over the {clip_max_s():.0f}-s cap", kind="too_long")
    dest = Path(dest)
    info = info if isinstance(info, dict) else {}
    if copy is None:
        copy = _env("WAGAMI_CUT_COPY").lower() not in ("0", "false", "no", "off")
    t0 = time.time()
    try:
        with _MediaSlot():
            if _STATE["files_only_until"] <= time.time():
                try:
                    _clip_links(ref, a, b, dest, height, copy, info)
                    _clip_ok()
                    return dest
                except WagamiError as e:
                    if e.cls != "files_only":
                        raise
                    with _LOCK:
                        _STATE["files_only_until"] = time.time() + _num("WAGAMI_FILES_ONLY_S", 900.0)
                    _event("wagami_files_only", msg=_clean(e)[:160], rid=e.rid)
            _clip_files(ref, a, b, dest, height, budget, info)
            _clip_ok()
            return dest
    except WagamiError as e:
        _clip_err(e)
        raise
    except OSError as e:
        err = WagamiError(f"Wagami clip: could not write it ({type(e).__name__})", kind="error")
        _clip_err(err)
        raise err
    finally:
        info["s"] = round(time.time() - t0, 2)


def download(ref: str, dest, height="best", audio: bool = True) -> Path:
    """A whole video as one MP4 at `dest`: POST /v1/download with "delivery": "links", each stream fetched here
    (resumable, _fetch) and the picture and the sound joined without re-encoding. One of the key's daily downloads."""
    if not clips_on():
        raise WagamiError("Wagami downloads are off (WAGAMI_CLIPS=0, no key, resting, or refused for the key)",
                          kind="clips_off")
    dest = Path(dest)
    body = {"ref": str(ref), "audio": bool(audio), "delivery": "links"}
    if height not in (None, "", "best"):
        body["height"] = int(height)
    parts = []
    with _MediaSlot():
        d = _call("POST", "/v1/download", body, budget=_num("WAGAMI_CLIP_ORDER_WAIT_S", 60.0),
                  timeout=_num("WAGAMI_STALL_S", 60.0), media=True)
        _inc("downloads")
        streams = _streams(d, "video")[:1] + (_streams(d, "audio")[:1] if audio else [])
        if not streams:
            raise WagamiError("Wagami download: no stream in the answer", kind="error")
        try:
            for s in streams:
                ext = re.sub(r"[^a-z0-9]", "", str(s.get("ext") or "mp4").lower())[:5] or "mp4"
                parts.append(_fetch(BASE + s["url"], dest.with_name(f"{dest.stem}.{s['kind']}.{ext}")))
            if len(parts) == 1:
                os.replace(parts[0], dest)
            else:
                tmp = dest.with_name(dest.name + ".join.mp4")
                r = subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y",
                                    "-i", str(parts[0]), "-i", str(parts[1]), "-map", "0:v:0", "-map", "1:a:0", "-c",
                                    "copy", "-movflags", "+faststart", "-f", "mp4", str(tmp)],
                                   capture_output=True, text=True, timeout=1800)
                if r.returncode != 0 or not _probe(tmp)[0]:
                    tmp.unlink(missing_ok=True)
                    raise WagamiError(f"Wagami download: joining failed ({_clean(r.stderr)[-120:]})", kind="error")
                os.replace(tmp, dest)
        except OSError as e:
            raise WagamiError(f"Wagami download: could not write it ({type(e).__name__})", kind="error")
        finally:
            for p in parts:
                p.unlink(missing_ok=True)
    return dest


def audio(ref: str, dest, start: float = None, end: float = None) -> Path:
    """A video's sound as an M4A at `dest`: POST /v1/audio with "delivery": "links" — the whole track fetched as it is
    (resumable), or [start, end] read from the link and copied (no re-encode). One of the key's daily downloads."""
    if not clips_on():
        raise WagamiError("Wagami downloads are off (WAGAMI_CLIPS=0, no key, resting, or refused for the key)",
                          kind="clips_off")
    dest = Path(dest)
    body = {"ref": str(ref), "delivery": "links"}
    if start is not None and end is not None:
        body.update(start=round(max(0.0, float(start)), 3), end=round(float(end), 3))
    with _MediaSlot():
        d = _call("POST", "/v1/audio", body, budget=_num("WAGAMI_CLIP_ORDER_WAIT_S", 60.0),
                  timeout=_num("WAGAMI_STALL_S", 60.0), media=True)
        _inc("audio")
        s = (_streams(d, "audio") or [{}])[0]
        if not s.get("url"):
            raise WagamiError("Wagami audio: no sound stream in the answer", kind="error")
        if "start" in body:
            _cut(BASE + s["url"], body["start"], body["end"], dest, audio=True)
        else:
            _fetch(BASE + s["url"], dest)
    return dest


# ── command line ────────────────────────────────────────────────────────────────────────────────────────────────────
def _main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(__doc__)
        return 2
    try:
        if a[0] == "limits":
            print(json.dumps(limits(), indent=1))
        elif a[0] == "caps":
            print(json.dumps(caps(refresh=True), indent=1))
        elif a[0] == "clip" and len(a) > 4:
            info = {}
            out = clip(a[1], float(a[2]), float(a[3]), a[4], height=1080, info=info)
            w, h, d = _probe(out)
            print(f"{out}  {w}x{h}  {d:.2f} s  ({info.get('how')}, {info.get('s')} s)")
        elif a[0] == "search" and len(a) > 1:
            for v in search(a[1], limit=int(a[2]) if len(a) > 2 else 10):
                print(f"{v.get('id')}  {int(v.get('duration') or 0):>5}s  {str(v.get('channel') or '')[:24]:<24}  "
                      f"{str(v.get('title') or '')[:80]}")
        elif a[0] == "video" and len(a) > 1:
            v = video(a[1])
            print(json.dumps({k: v.get(k) for k in ("id", "title", "channel", "duration", "max_height", "resolutions",
                                                     "chapters", "caption_langs", "audio_languages", "availability")},
                             indent=1, ensure_ascii=False))
        elif a[0] == "captions" and len(a) > 1:
            c = captions(a[1], a[2] if len(a) > 2 else "en")
            print(f"{c.get('kind')} {c.get('lang')}: {len(c.get('lines') or [])} lines")
            for x in (c.get("lines") or [])[:10]:
                print(f"  {float(x.get('t') or 0):7.1f}  {x.get('text')}")
        elif a[0] == "storyboard" and len(a) > 1:
            print(json.dumps(storyboard(a[1]), indent=1)[:2000])
        else:
            print(__doc__)
            return 2
    except WagamiError as e:
        print(f"Wagami: {e} ({e.kind})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(_main())
