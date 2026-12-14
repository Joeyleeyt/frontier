"""quotas.py — what each footage watcher may still be asked today, so a fallback is chosen knowingly instead of found by
trying (Greg 10-17: Gemini's free quota ran out mid-render, OpenLux then answered empty, Algrow was rate-limited — about
7 of 9 minutes of watching went on fallbacks).

    allow(lane)              may this lane be asked now? (its free day not used up, not resting after unusable answers)
    record(lane, s, youtube) a usable answer: s seconds of video watched (only YouTube links count for Gemini's free day)
    bad_answer(lane, why, wait_s)  no usable answer — a spent day quota (off until midnight Pacific, for every Frontier
                             on this computer), an empty / unparsable answer (three in a row: 10 min off, in this
                             process); a per-minute 429, a timeout, a 5xx or a refused key is youtube.py's backoff and
                             breakers' business, not counted here
    next_lane(order)         the lanes in the order to ask them: the ones that may be asked first, the others last
    why(lane)                one line: why a lane is resting
    seconds_of(span, log)    how much video one answer covered: the stretch, else the shot log's last end
    status()                 for Models & Keys: Gemini's free hours used today and when they come back
    free(lane)               whether the lane's key is known to be on Gemini's free tier (speed 10-23, d1)
    mark_free(lane, why)     a 429 that names the free tier (quotaId ...-FreeTier, metric ..._free_tier_...): known free
                             for GEMINI_FREE_MARK_DAYS (3); a paid-shape quota 429 (no "FreeTier"): no longer
    take(lane, cap, wait) / give(lane)   one of `cap` calls at once on a free key (this process; a full key: False)

Google (ai.google.dev, video understanding, read 10-21): "For the free tier, you can't upload more than 8 hours of
YouTube video per day"; the paid tier has no limit on video length. So the day budget (GEMINI_FREE_VIDEO_H, 8; asked
until 95 % of it) only holds back a key known to be on the free tier — one that answered a per-day quota before, or
GEMINI_TIER=free. A paid key is never held back by a guess (GEMINI_TIER=paid: never). The day account is kept in
~/.frontier/quotas.json for every Frontier on this computer, on Google's day (midnight Pacific), one row per key: a key
is never written, only a short hash, so another key (a test's, a new one) has its own row and never touches this one.
"""

import contextlib
import datetime
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

try:
    import fcntl
except ImportError:                                      # pragma: no cover - Windows: the thread lock only
    fcntl = None

FILE = Path(os.environ.get("FRONTIER_QUOTAS_FILE") or (Path.home() / ".frontier" / "quotas.json"))
_FILE_AT_IMPORT = FILE            # (FILE set by a caller wins; else FRONTIER_QUOTAS_FILE as it is now — see _file)
KEYS = {"gemini": "GEMINI_API_KEY", "openlux": "OPENLUX_API_KEY", "algrow": "ALGROW_API_KEY",
        "wavespeed": "WAVESPEED_API_KEY", "kie": "KIE_API_KEY", "custom": "CUSTOM_WATCH_API_KEY"}
BAD_IN_A_ROW = 3                  # unusable answers in a row that rest a lane ...
BAD_REST_S = 600.0                # ... for this long (in this process)
DAY_SHARE = 0.95                  # a known free key is asked until this share of its day
KEYS_KEPT = 4                     # rows (keys) kept per lane in the file
_DAY = re.compile(r"PerDay|per[ _-]day|daily (limit|quota)|quota spent per day", re.I)
_UNUSABLE = re.compile(r"did not parse|not JSON|unusable|empty|said:|no candidates|SAFETY|blocked|finishReason", re.I)
_LOCK = threading.Lock()
_BAD: dict = {}                   # lane -> unusable answers in a row (this process)
_REST: dict = {}                  # lane -> (until, why): resting after unusable answers (this process)


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _now() -> float:
    return time.time()


def _pacific(ts: float) -> datetime.datetime:
    """`ts` on Google's quota clock (midnight Pacific); a fixed UTC-8 where the zone database is missing."""
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("America/Los_Angeles")
    except Exception:                                    # noqa: BLE001 - Windows without tzdata: an hour off at worst
        tz = datetime.timezone(datetime.timedelta(hours=-8))
    return datetime.datetime.fromtimestamp(ts, tz)


def day_of(ts: float = None) -> str:
    return _pacific(_now() if ts is None else ts).strftime("%Y-%m-%d")


def next_midnight(ts: float = None) -> float:
    p = _pacific(_now() if ts is None else ts)
    return (p.replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)).timestamp()


def _file() -> Path:
    """The account file: quotas.FILE when a caller set it (a test), else FRONTIER_QUOTAS_FILE as it is at this call —
    a test that sets it in setUp after another test imported quotas still gets its own file — else the import's."""
    if FILE != _FILE_AT_IMPORT:
        return Path(FILE)
    env = os.environ.get("FRONTIER_QUOTAS_FILE")
    return Path(env) if env else FILE


def _key_id(lane: str) -> str:
    k = _env(KEYS.get(lane, ""))
    return hashlib.sha256(k.encode("utf-8")).hexdigest()[:12] if k else ""


@contextlib.contextmanager
def _locked():
    with _LOCK:
        fh = None
        if fcntl is not None:
            try:
                f = _file()
                f.parent.mkdir(parents=True, exist_ok=True)
                fh = open(f.with_name(f.name + ".lock"), "a")
                fcntl.flock(fh, fcntl.LOCK_EX)
            except OSError:
                fh = None
        try:
            yield
        finally:
            if fh is not None:
                try:
                    fcntl.flock(fh, fcntl.LOCK_UN)
                    fh.close()
                except OSError:
                    pass


def _load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    try:
        f = _file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(f)
    except OSError:
        pass


def _row(d: dict, lane: str, now: float) -> dict:
    """The account of this lane's current key in `d` — its used seconds start again on a new day, what was learned about
    the key (free tier, a spent day) stays. At most KEYS_KEPT keys a lane, the least recently used go."""
    kid, today = _key_id(lane), day_of(now)
    rows = d.get(lane) if isinstance(d.get(lane), dict) else {}
    rows = {k: v for k, v in rows.items() if isinstance(v, dict)}
    r = rows.get(kid) or {}
    if r.get("day") != today:
        r.update(day=today, used_s=0.0)
    r["at"] = round(now)
    rows[kid] = r
    for k in sorted(rows, key=lambda k: rows[k].get("at") or 0)[:max(0, len(rows) - KEYS_KEPT)]:
        rows.pop(k, None)
    d[lane] = rows
    return r


def budget_s(lane: str) -> float:
    """Seconds of YouTube video the lane may watch on its free day; 0 = no day budget known."""
    if lane != "gemini":
        return 0.0
    try:
        return max(0.0, float(_env("GEMINI_FREE_VIDEO_H") or 8.0)) * 3600.0
    except ValueError:
        return 8.0 * 3600.0


def _free(lane: str, r: dict) -> bool:
    tier = _env("GEMINI_TIER").lower() if lane == "gemini" else ""
    if tier == "paid":
        return False
    return tier == "free" or bool(r.get("free"))


def allow(lane: str, now: float = None) -> bool:
    """Whether `lane` may be asked now: not resting (a spent day quota, unusable answers in a row) and — a key known to
    be on Gemini's free tier — not past DAY_SHARE of its free day. Never raises: True when unsure."""
    try:
        now = _now() if now is None else now
        if (_REST.get(lane) or (0.0, ""))[0] > now:
            return False
        with _locked():
            r = _row(_load(), lane, now)
        if float(r.get("off_until") or 0) > now:
            return False
        b = budget_s(lane)
        return not (b and _free(lane, r) and float(r.get("used_s") or 0) >= b * DAY_SHARE)
    except Exception:                                    # noqa: BLE001 - a lane is never lost to its accounting
        return True


def why(lane: str, now: float = None) -> str:
    """Why `lane` is resting now, "" when it is not."""
    try:
        now = _now() if now is None else now
        rest = _REST.get(lane) or (0.0, "")
        if rest[0] > now:
            return f"{rest[1]} — asked again at {_clock(rest[0])}"
        with _locked():
            r = _row(_load(), lane, now)
        if float(r.get("off_until") or 0) > now:
            return f"{r.get('off_why') or 'resting'} — asked again at {_clock(float(r['off_until']))}"
        b = budget_s(lane)
        if b and _free(lane, r) and float(r.get("used_s") or 0) >= b * DAY_SHARE:
            return (f"its free {b / 3600:.0f} h of YouTube a day are used ({float(r['used_s']) / 3600:.1f} h) — back at "
                    f"{_clock(next_midnight(now))}")
    except Exception:                                    # noqa: BLE001
        pass
    return ""


def _clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def record(lane: str, video_s: float = 0.0, youtube: bool = True, now: float = None) -> None:
    """A usable answer from `lane`: its unusable-answer count starts again, and the seconds of a YouTube link watched
    count against its free day. Never raises."""
    try:
        now = _now() if now is None else now
        _BAD[lane] = 0
        if not (youtube and video_s and video_s > 0):
            return
        with _locked():
            d = _load()
            r = _row(d, lane, now)
            r["used_s"] = round(float(r.get("used_s") or 0) + float(video_s), 1)
            _save(d)
    except Exception:                                    # noqa: BLE001
        pass


def bad_answer(lane: str, why_: str = "", wait_s: float = 0.0, now: float = None) -> str:
    """No usable answer from `lane`: what it means for asking it again. Returns the kind it was counted as — "day"
    (a spent day quota: off until midnight Pacific, or the server's hint when longer, for every Frontier here; Gemini's
    key is then known to be on the free tier), "unusable" (an empty / unparsable answer: BAD_IN_A_ROW in a row rest the
    lane BAD_REST_S in this process) or "" (a per-minute 429, a timeout, a 5xx, a refused key: youtube.py's backoff and
    breakers handle those). Never raises."""
    try:
        now = _now() if now is None else now
        text = " ".join(str(why_ or "").split())
        kind = "day" if _DAY.search(text) else "unusable" if _UNUSABLE.search(text) else ""
        if kind == "unusable":
            _BAD[lane] = _BAD.get(lane, 0) + 1
            if _BAD[lane] >= BAD_IN_A_ROW:
                _REST[lane] = (now + BAD_REST_S, f"{BAD_IN_A_ROW} answers in a row it could not use")
                _BAD[lane] = 0
        elif kind == "day":
            with _locked():
                d = _load()
                r = _row(d, lane, now)
                if lane == "gemini":
                    r["free"] = True
                new = max(next_midnight(now), now + max(0.0, float(wait_s or 0)))
                r.update(off_until=round(max(float(r.get("off_until") or 0), new)), off_why="its day quota is spent",
                         last_bad=text[:160])
                _save(d)
        return kind
    except Exception:                                    # noqa: BLE001
        return ""


# ── speed 10-23 (d1): a free Gemini key is a key of a few requests a minute ──────────────────────────────────────────
# fix1 (Concorde 20-min clone on the MacBook, whose key quotas.json knew as free): footjudge sent six sheets at once,
# Gemini answered 503 / 429 "You exceeded your current quota" (the per-minute limit) and every sheet sat out its wait.
# What a free key can take is learned from the answer itself — Google names the tier in every quota 429
# ("quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier", metric generate_content_free_tier_requests), so a
# key is known free from its first per-minute 429, not only from its first spent day — and how many calls one process
# sends it at once is counted here (take / give), for footjudge's eyes (FOOTJUDGE_GEMINI_FREE_PAR) and, switched on,
# the watcher (YT_GEMINI_FREE_PAR): the key's per-minute limit is one limit for both.
# Review 10-23 (d1 v2): the mark is the row's own "free_tier_at" — never the "free" a spent day sets, so the watcher's
# 8 h day budget (allow) starts exactly as before — and it is a dated note, not a verdict for ever: it counts for
# GEMINI_FREE_MARK_DAYS (3) after the last free-tier answer, and a later quota 429 of the paid shape (quotaIds without
# "FreeTier": the same key put on billing) ends it at once ("paid_at"). GEMINI_TIER=paid / free still decide outright.
FREE_TIER = re.compile(r"FreeTier|free[_ -]tier", re.I)
PAID_TIER = re.compile(r"paid[_ -]tier", re.I)
_QUOTA_ID = re.compile(r"quotaId\"?\s*:\s*\"([^\"]+)\"")
FREE_SEEN_S = 3600.0              # a key's tier note is written again at most this often per process (its date kept fresh)
_FREE_SEEN: dict = {}             # (lane, key id, "free" | "paid") -> when this process last wrote it down
_SLOTS: dict = {}                 # lane -> calls in flight that took a slot (this process)
_SLOT_CV = threading.Condition()


def _mark_days() -> float:
    try:
        return max(0.0, float(_env("GEMINI_FREE_MARK_DAYS") or 3.0))
    except ValueError:
        return 3.0


def free(lane: str, now: float = None) -> bool:
    """Whether `lane`'s key is known to be on Gemini's free tier: GEMINI_TIER=free; else a free-tier quota answer seen for
    this key (by any Frontier here) in the last GEMINI_FREE_MARK_DAYS, or the spent day that marked it free — unless a
    quota answer of the paid shape came later. Never with GEMINI_TIER=paid, never for another lane. Never raises."""
    if lane != "gemini" or not _env(KEYS.get(lane, "")):
        return False
    try:
        now = _now() if now is None else now
        with _locked():
            r = _row(_load(), lane, now)
        tier = _env("GEMINI_TIER").lower()
        if tier in ("paid", "free"):
            return tier == "free"
        seen = float(r.get("free_tier_at") or 0)
        if float(r.get("paid_at") or 0) > seen:
            return False                                 # the key's latest quota answer was a paid key's
        return bool(r.get("free")) or (seen > 0 and now - seen < _mark_days() * 86400.0)
    except Exception:                                    # noqa: BLE001 - unsure: not known free (no cap, as before)
        return False


def mark_free(lane: str, why_: str = "", now: float = None) -> bool:
    """A quota answer from `lane`'s key: one that names the free tier (FREE_TIER) dates the key's free-tier note
    ("free_tier_at"), one of the paid shape (quotaIds, none of them "FreeTier") ends it ("paid_at"), for every Frontier
    on this computer. Only Gemini; written at most every FREE_SEEN_S per key and process. Returns whether the answer
    named the free tier. Never raises."""
    try:
        text = str(why_ or "")
        if lane != "gemini":
            return False
        ids = _QUOTA_ID.findall(text)
        kind = ("free" if FREE_TIER.search(text) else
                "paid" if PAID_TIER.search(text) or (ids and not any(FREE_TIER.search(i) for i in ids)) else "")
        kid = _key_id(lane)
        if not kind or not kid:
            return False
        now = _now() if now is None else now
        if now - _FREE_SEEN.get((lane, kid, kind), -1e18) < FREE_SEEN_S:
            return kind == "free"
        with _locked():
            d = _load()
            r = _row(d, lane, now)
            if kind == "free":
                r["free_tier_at"] = now              # (not rounded: a paid note a moment later is later)
                r["free_why"] = " ".join(text.split())[:160]
            else:
                r["paid_at"] = now
            _save(d)
        _FREE_SEEN[(lane, kid, kind)] = now
        _FREE_SEEN.pop((lane, kid, "paid" if kind == "free" else "free"), None)   # (the other note written afresh)
        return kind == "free"
    except Exception:                                    # noqa: BLE001
        return False


def take(lane: str, cap: int, wait: bool = False, timeout: float = 900.0) -> bool:
    """One of `cap` calls at once on `lane` in this process: True (taken — give() it back) or False (all `cap` are in
    flight). `wait`: the caller has no other lane — waits for a free one (at most `timeout` s, then goes anyway: a
    lost give() never stops a video). Callers with different caps share one count: the key's limit is one limit."""
    cap = max(1, int(cap or 1))
    end = time.time() + max(0.0, float(timeout))
    with _SLOT_CV:
        while _SLOTS.get(lane, 0) >= cap:
            if not wait:
                return False
            left = end - time.time()
            if left <= 0:
                break
            _SLOT_CV.wait(min(left, 5.0))
        _SLOTS[lane] = _SLOTS.get(lane, 0) + 1
        return True


def give(lane: str) -> None:
    """A slot take() handed out, given back (the call ended, answered or not)."""
    with _SLOT_CV:
        _SLOTS[lane] = max(0, _SLOTS.get(lane, 0) - 1)
        _SLOT_CV.notify_all()


def in_flight(lane: str) -> int:
    """Calls on `lane` holding a slot now (this process)."""
    with _SLOT_CV:
        return _SLOTS.get(lane, 0)


def next_lane(order, now: float = None) -> list:
    """`order` with the lanes that may be asked now first, the resting ones last (still a last resort)."""
    order = list(order or [])
    ok = {l: allow(l, now) for l in order}
    return [l for l in order if ok[l]] + [l for l in order if not ok[l]]


def _sec(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v or "").strip()
    try:
        if ":" in s:
            t = 0.0
            for part in s.split(":"):
                t = t * 60 + float(part)
            return t
        return float(s) if s else 0.0
    except ValueError:
        return 0.0


def seconds_of(span, log) -> float:
    """Seconds of video one answer covered: the stretch it was asked about, else the last end in its shot log."""
    if span and len(span) == 2:
        return max(0.0, _sec(span[1]) - _sec(span[0]))
    rows = (log or {}).get("shots") if isinstance(log, dict) else log
    ends = [_sec(x.get("end")) for x in rows or [] if isinstance(x, dict)]
    return max(ends) if ends else 0.0


def status(now: float = None) -> dict:
    """{lane: {"used_h", "budget_h", "free": True / None, "resting": why or "", "back": epoch}} for the lanes with a key."""
    now = _now() if now is None else now
    out = {}
    try:
        with _locked():
            d = _load()
            rows = {l: dict(_row(d, l, now)) for l in KEYS if _env(KEYS[l])}
        for l, r in rows.items():
            b = budget_s(l)
            out[l] = {"used_h": round(float(r.get("used_s") or 0) / 3600, 2), "budget_h": round(b / 3600, 1),
                      "free": True if _free(l, r) else None, "resting": why(l, now),
                      "back": float(r.get("off_until") or 0) if float(r.get("off_until") or 0) > now
                      else next_midnight(now)}
    except Exception:                                    # noqa: BLE001
        pass
    return out
