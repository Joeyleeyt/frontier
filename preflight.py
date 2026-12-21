"""preflight — what a render needs, checked in seconds before it starts (VidLift spec §5, 2026-10-21).

A render that could not finish used to find out hours in: Algrow without credit, ai33 down, a Claude Code login that
had run out, a full disk, a style's engine folder missing. check(spec) builds the checks THIS job's steps need (a job
without graphics never asks for Chromium, a job with its own voice file never asks the voice service) and runs them
side by side through guard.preflight (FRONTIER_PREFLIGHT_BUDGET_S, 10 s):

    import preflight
    rows = preflight.check({"style": "north-korea", "minutes": 20, "voice": "...", "features": {...}})
    preflight.verdict(rows)        # "stop" | "warn" | "ok"

Rows: {need, level, ok, ms, text, fix}. "stop" = the start waits until it is fixed, "warn" = it starts and the report
says so. Only what is certain stops a start (no key at all for a step that needs one, a confirmed empty balance with
no backup, a disk below the watchdog's floor, an engine folder missing); anything that could not be checked warns.
Answers from the network are remembered for FRONTIER_PREFLIGHT_CACHE_S (900 s) in ~/.frontier/preflight_cache.json,
so a queue of videos asks once. Free probes only: nothing here spends credit (Claude's check is one tiny Haiku turn
on the subscription, at most once per cache period). FRONTIER_PREFLIGHT=0: no checks.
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

import guard

HERE = Path(__file__).resolve().parent
CACHE_S = float(os.environ.get("FRONTIER_PREFLIGHT_CACHE_S", "900") or 900)
_CACHE_LOCK = threading.Lock()


def _cache_file() -> Path:
    return Path(os.environ.get("FRONTIER_PREFLIGHT_CACHE") or (Path.home() / ".frontier" / "preflight_cache.json"))


def _cached(key: str, fn, ttl: float = None):
    """fn()'s (level, text, fix), remembered machine-wide for ttl seconds — only an "ok": a stop is asked again at
    the next start (it may have been fixed meanwhile), a warning may be something that could not be checked."""
    ttl = CACHE_S if ttl is None else float(ttl)
    f = _cache_file()
    now = time.time()
    with _CACHE_LOCK:
        try:
            got = json.loads(f.read_text(encoding="utf-8")).get(key)
            if got and now - float(got.get("t", 0)) < ttl:
                return tuple(got["v"])
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            pass
    out = fn()
    if isinstance(out, (tuple, list)) and len(out) == 3 and out[0] == "ok":
        with _CACHE_LOCK:
            try:
                d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
                if not isinstance(d, dict):
                    d = {}
            except (OSError, ValueError):
                d = {}
            d = {k: v for k, v in d.items() if isinstance(v, dict) and now - float(v.get("t", 0)) < max(ttl, 3600)}
            d[key] = {"t": now, "v": list(out)}
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_name(f.name + f".{os.getpid()}.tmp")
                tmp.write_text(json.dumps(d), encoding="utf-8")
                tmp.replace(f)
            except OSError:
                pass
    return out


def forget(key: str = None) -> None:
    """Drop the remembered answers (all, or one check's): after a fix the next start asks again."""
    f = _cache_file()
    with _CACHE_LOCK:
        try:
            if key is None:
                f.unlink(missing_ok=True)
                return
            d = json.loads(f.read_text(encoding="utf-8"))
            d.pop(key, None)
            f.write_text(json.dumps(d), encoding="utf-8")
        except (OSError, ValueError, AttributeError):
            pass


# ── the checks ──────────────────────────────────────────────────────────────────────────────────────────────────

def check_tools() -> tuple:
    """ffmpeg and ffprobe on this computer (every render needs both)."""
    missing = [t for t in ("ffmpeg", "ffprobe") if not shutil.which(t)]
    if missing:
        return ("stop", f"{' and '.join(missing)} not found on this computer",
                "Install ffmpeg (Frontier's installer does it; on a Mac: brew install ffmpeg) and start Frontier again")
    return "ok", "ffmpeg and ffprobe found", ""


_AUTH_RE = re.compile(r"oauth|authenticat|not logged in|log ?in again|/login|invalid api key|unauthori[sz]ed", re.I)


def _claude_words(out: str, mv=None) -> tuple:
    """(level, text, fix) from what `claude -p` answered. A plan limit is judged the way the engine judges it
    (make_video._limit_info / _limit_hit): a reset within FRONTIER_TOKEN_LIMIT_WAIT_S (5 h 10 min) is waited for (a
    warning); a later reset, a spend limit or a reset Frontier cannot read ends the render at its first Claude step
    (a stop) — unless CLAUDE_FALLBACK=pay_on_limit hands it to the paid API."""
    text = " ".join(str(out or "").split())[:200]
    if re.search(r"\bOK\b", text, re.I) and len(text) < 40:
        return "ok", "Claude Code is signed in and answers", ""
    login = ("If another Claude account of yours has room, sign in with it: Models & Keys → Claude (or `claude /login` "
             "in a terminal, the subscription option) — a terminal signed in to an older account said this before")
    info = None
    if mv is not None and hasattr(mv, "_limit_info"):
        try:
            info = mv._limit_info(text)
        except Exception:                                     # noqa: BLE001
            info = None
    if info:
        what, until, now = info.get("what") or "usage", info.get("until"), time.time()
        when = mv._limit_when(until) if until and hasattr(mv, "_limit_when") else ""
        try:
            max_wait = max(60.0, float(os.environ.get("FRONTIER_TOKEN_LIMIT_WAIT_S", "18600") or 18600))
        except ValueError:
            max_wait = 18600.0
        waits = bool(mv._token_on("LIMIT_WAIT")) if hasattr(mv, "_token_on") else True
        if getattr(mv, "CLAUDE_PAY_ON_LIMIT", False) or not waits:
            return ("warn", f"Claude Code is at its {what} limit" + (f" until {when}" if when else "")
                    + " — the paid API (CLAUDE_FALLBACK) takes its steps meanwhile", "")
        if info.get("hard"):
            return ("stop", f"Claude Code: {info.get('msg', text)[:120]} — a spend limit is raised by a person, "
                            "never waited for", "Raise it on claude.ai (Settings > Usage, or your admin). " + login)
        if not until:
            return ("stop", f"Claude Code is at its {what} limit and does not say when it resets — the render would "
                            "end at its first Claude step", login)
        if until - now > max_wait + 60:
            return ("stop", f"Claude Code is at its {what} limit until {when} — later than a render waits "
                            f"({int(max_wait // 3600)} h {int(max_wait % 3600 // 60):02d} min): it would end at its "
                            f"first Claude step", login)
        return ("warn", f"Claude Code is at its {what} limit until {when} — the render waits for it and goes on "
                        "by itself", login)
    if _AUTH_RE.search(text):
        return ("stop", "Claude Code is signed out (its login ran out)",
                "Sign in again: Models & Keys → Claude → Sign in (or `claude /login` in a terminal, the subscription "
                "option). So it never runs out again: `claude setup-token` in a terminal, then paste the token in "
                "Models & Keys → Claude Code token (lasts a year)")
    return "warn", f"Claude Code did not answer as expected: {text[:120] or 'nothing'}", ""


def check_claude(mv=None) -> tuple:
    """The claudecode provider (`claude -p`): signed in, not at a plan limit. One Haiku turn of a few tokens, through
    the engine's own executable and environment; remembered for CACHE_S."""
    def probe():
        exe = mv._claude_exe() if mv is not None and hasattr(mv, "_claude_exe") else shutil.which("claude")
        if not exe:
            return ("stop", "the Claude Code command (claude) is not installed",
                    "Install Claude Code (Models & Keys → Claude), then start again")
        env = mv._cc_env() if mv is not None and hasattr(mv, "_cc_env") else \
            {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        cmd = [exe, "-p", "--model", "claude-haiku-5-5", "--tools", "", "--strict-mcp-config", "--output-format",
               "text", "--no-session-persistence", "--disable-slash-commands"]
        try:
            r = subprocess.run(cmd, input="Reply with the single word OK.", text=True, capture_output=True, env=env,
                               timeout=float(os.environ.get("FRONTIER_PREFLIGHT_CLAUDE_S", "9") or 9),
                               encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            return "warn", "Claude Code did not answer within 9 s (not checked)", ""
        except OSError as e:
            return "warn", f"Claude Code could not be started ({e})", ""
        return _claude_words((r.stdout or "") + " " + (r.stderr or ""), mv)
    return _cached("claude", probe)


def check_writer(mv=None) -> tuple:
    """The providers that write the script (SCRIPT_PROVIDER) and do every other Claude step (CLAUDE_PROVIDER): Claude
    Code's sign-in and plan limit (check_claude) only when one of them is claudecode, else that provider's key."""
    roles = {}
    for role, name in (("writes the script", "SCRIPT_PROVIDER"), ("directs", "CLAUDE_PROVIDER")):
        prov = str(getattr(mv, name, "claudecode") or "claudecode").lower()
        roles.setdefault(prov, []).append(role)
    rows = []
    for prov, what in roles.items():
        does = " and ".join(what)
        if prov == "claudecode":
            level, text, fix = check_claude(mv)
            rows.append((level, text if level != "ok" else f"Claude Code {does} (signed in)", fix))
            continue
        try:
            usable = mv._claude_endpoint(prov) is not None
        except Exception:                                     # noqa: BLE001 - cannot tell: never a stop
            rows.append(("warn", f"{prov} could not be checked", ""))
            continue
        if not usable:
            rows.append(("stop", f"{prov} {does}, and it has no key", "Add its key in Models & Keys → Writing, or "
                                                                       "switch the provider back to Claude Code"))
        else:
            rows.append(("ok", f"{prov} {does}", ""))
    level = "stop" if any(r[0] == "stop" for r in rows) else "warn" if any(r[0] == "warn" for r in rows) else "ok"
    return (level, "; ".join(r[1] for r in rows if r[0] == level or level == "ok"),
            " ".join(r[2] for r in rows if r[2] and r[0] == level))


def _clock(t: float) -> str:
    return time.strftime("%H:%M" if time.strftime("%Y%m%d", time.localtime(t)) == time.strftime("%Y%m%d")
                         else "%a %H:%M", time.localtime(t))


def check_voice(mv, style: str) -> tuple:
    """The service that reads the narration (make_video._voice_provider) and the 6.0.2 backup voices behind it
    (voices.failover_order): a key at all, a balance that is not empty (Models & Keys' own free readers, side by
    side), a service found stuck lately. A stop only when no service with a key and credit is left."""
    import voices
    first = mv._voice_provider(style)
    order = list(voices.failover_order(mv, style, first))
    if not order:
        return ("stop", "no voice service has a key — the narration cannot be read",
                "Add a voice key in Models & Keys → Voice (ai84, ai33, Algrow, ElevenLabs, OpenRouter or WaveSpeed)")
    rows = {}
    try:
        import studio_api
        env = studio_api._env()
        table = {k: (fn, topup) for k, _label, _need, fn, topup in studio_api._PROVIDERS}
    except Exception:                                         # noqa: BLE001 - no balances: the keys are what we know
        env, table = {}, {}

    def read(p):
        fn, topup = table[p]
        try:
            rows[p] = dict(fn(env), topup=topup)
        except Exception as e:                                # noqa: BLE001 - a balance that cannot be read: unknown
            rows[p] = {"state": "error", "text": f"{type(e).__name__}", "topup": topup}
    threads = [threading.Thread(target=read, args=(p,), daemon=True) for p in order[:3] if p in table]
    for t in threads:
        t.start()
    for t in threads:
        t.join(7.0)
    name = voices.label
    empty = [p for p in order if (rows.get(p) or {}).get("state") == "empty"]
    usable = [p for p in order if p not in empty]
    lead = order[0]
    if not usable:
        top = (rows.get(lead) or {}).get("topup") or ""
        return ("stop", f"{name(lead)} has no credit left"
                + (", and no backup voice has any either" if len(order) > 1 else ", and there is no backup voice"),
                f"Top up {name(lead)}" + (f" ({top})" if top else "")
                + ", or add another voice in Models & Keys → Voice → Backup voice")
    reader, backups = usable[0], [p for p in usable[1:3]]
    lead_row = rows.get(lead) or {}
    then = f"; then {name(backups[0])} reads" if backups else ""
    out_at = 0.0
    try:
        out_at = float(voices.out_until(lead) or 0)
    except Exception:                                         # noqa: BLE001
        out_at = 0.0
    if lead in empty:
        return ("warn", f"{name(lead)} has no credit left — {name(reader)} reads this video",
                f"Top up {name(lead)}" + (f" ({lead_row.get('topup')})" if lead_row.get("topup") else ""))
    if out_at > time.time():
        return ("warn", f"{name(lead)} was found stuck lately and is skipped until {_clock(out_at)}"
                + (f" — {name(backups[0])} reads meanwhile" if backups else " — and there is no backup voice"), "")
    if lead_row.get("state") == "low":
        return ("warn", f"{name(lead)}: {lead_row.get('text') or 'little credit'} left — it may run out during the video"
                + then, f"Top up {name(lead)}" + (f" ({lead_row.get('topup')})" if lead_row.get("topup") else ""))
    have = f" ({lead_row['text']} left)" if lead_row.get("state") == "ok" and lead_row.get("text") else ""
    return ("ok", f"{name(lead)} reads it{have}"
            + (f"; backup: {', '.join(name(p) for p in backups)}" if backups else "; no backup voice"), "")


def check_footage(mv=None) -> tuple:
    """Where the footage comes from (warnings only: every source has a fallback): Wagami usable, the footage
    watchers' free day, a stock library with a key — and (speed 10-23, FRONTIER_PREFLIGHT_WATCHERS, on by default)
    which watchers will watch, their wallets read (check_watchers)."""
    notes, fixes, lanes = [], [], ""
    if os.environ.get("FRONTIER_PREFLIGHT_WATCHERS", "1").strip() != "0":
        try:
            lvl, txt, fix = check_watchers(mv)
            if lvl == "ok":
                lanes = txt
            else:
                notes.append(txt)
                if fix:
                    fixes.append(fix)
        except Exception:                                     # noqa: BLE001 - the other notes still stand
            pass
    try:
        import wagami
        w = wagami.why_off()
        if w and w not in ("no WAGAMI_API_KEY", "FRONTIER_FAST_WAGAMI=0"):
            notes.append(f"Wagami: {w} — clips come through yt-dlp instead (slower)")
    except Exception:                                         # noqa: BLE001
        pass
    try:
        import quotas
        st = quotas.status()
        if st and all(v.get("resting") for v in st.values()):
            notes.append("the footage watcher is resting: " + "; ".join(f"{k} {v['resting']}" for k, v in st.items()))
    except Exception:                                         # noqa: BLE001
        pass
    try:
        import stock
        s = stock.status()
        if not s.get("ok"):
            notes.append(s.get("why") or "no stock library has a key")
    except Exception:                                         # noqa: BLE001
        pass
    if notes:
        return "warn", "; ".join(notes)[:400], " ".join(fixes)
    return "ok", "footage sources ready" + (f" ({lanes})" if lanes else ""), ""


_WATCH_LABEL = {"gemini": "Gemini", "openlux": "OpenLux", "algrow": "Algrow", "wavespeed": "WaveSpeed", "kie": "kie.ai",
                "custom": "your own watcher"}
_WATCH_EMPTY_USD = 0.05          # WaveSpeed's balance row has no "empty": under this its uploads answer "Insufficient credits"


def check_watchers(mv=None) -> tuple:
    """_watchers(): an "ok" remembered for FRONTIER_PREFLIGHT_WATCHERS_CACHE_S (300 s) — a queue of videos asks once."""
    return _cached("watchers", lambda: _watchers(mv),
                   ttl=float(os.environ.get("FRONTIER_PREFLIGHT_WATCHERS_CACHE_S", "300") or 300))


def _watchers(mv=None) -> tuple:
    """Which footage watchers will watch this video (speed 10-23, F-P2, FRONTIER_PREFLIGHT_WATCHERS=0: not checked) —
    the wallets of the lanes with a key read with Models & Keys' own free balance readers (studio_api._PROVIDERS: kie,
    WaveSpeed, Algrow, OpenLux; side by side, FRONTIER_PREFLIGHT_WATCHERS_WAIT_S (6 s) at most for all of them),
    Gemini's spent day from breakers.json / quotas.json.
    Concorde 10-22 printed "footage sources ready" while Gemini's day was spent, OpenLux and WaveSpeed were out of credit
    and Algrow failed every upload: 27.9 min of watching, 64 % of it on lanes that could not answer. A wallet found
    empty is marked spent in breakers.json for FRONTIER_WALLET_RECHECK_S (300 s) when youtube's dead-lane check is on
    (FRONTIER_FAST_DEAD_LANES), so the render's first videos do not walk it either; one call asks it again after that.
    Warnings only: kie alone still watches (360p copies, slower), and Algrow's upload failures do not show in its
    credits — youtube.py rests it after three."""
    try:
        import youtube as yt
    except Exception as e:                                    # noqa: BLE001 - cannot tell: never a stop
        return "warn", f"the footage watchers could not be checked ({type(e).__name__})", ""
    lanes = yt.watchers()
    if not lanes:
        return ("warn", "no footage watcher has a key — real footage is only cut from shot logs already on this computer",
                "Add a watcher in Models & Keys → Footage (Gemini, OpenLux, Algrow, WaveSpeed or kie)")
    try:
        import studio_api
        env = studio_api._env()
        table = {k: (fn, topup) for k, _label, _need, fn, topup in studio_api._PROVIDERS}
    except Exception:                                         # noqa: BLE001 - no balances: the breakers are what we know
        env, table = {}, {}
    rows = {}

    def read(p):
        fn, topup = table[p]
        try:
            rows[p] = dict(fn(env), topup=topup)
        except Exception as e:                                # noqa: BLE001 - a balance that cannot be read: unknown
            rows[p] = {"state": "error", "text": f"{type(e).__name__}", "topup": topup}
        if p == "openlux" and rows[p].get("measure") == "used" and _openlux_probe(env) == "empty":
            rows[p].update(state="empty", text="its wallet answered 'quota is not enough'")
    threads = [threading.Thread(target=read, args=(p,), daemon=True) for p in lanes if p in table]
    for t in threads:
        t.start()
    end = time.time() + float(os.environ.get("FRONTIER_PREFLIGHT_WATCHERS_WAIT_S", "6") or 6)
    for t in threads:                                         # one deadline for all of them, not 6 s each: a slow
        t.join(max(0.0, end - time.time()))                   # reader is "unknown", the footage row stays in budget
    out, live, fixes, low = {}, [], [], []
    for p in lanes:                                           # out for this render: a refused key, a spent quota, no credit
        br = yt.breaker(p)
        row = rows.get(p) or {}
        amt = row.get("amount")
        why = ""
        if br.dead:
            why = "its key was refused"
        elif br.quota_left() > 0:
            why = f"its quota is spent until {_clock(time.time() + br.quota_left())}"
        empty = row.get("state") == "empty" or (
            p == "wavespeed" and isinstance(amt, (int, float)) and row.get("measure") == "left" and amt < _WATCH_EMPTY_USD)
        if not why and empty:
            why = f"no credit left ({row.get('text') or 'empty'})"
            fixes.append(f"Top up {_WATCH_LABEL.get(p, p)}" + (f" ({row['topup']})" if row.get("topup") else ""))
            if yt._fast("DEAD_LANES"):
                yt.breaker(p).spent(f"preflight: {_WATCH_LABEL.get(p, p)} has no credit left",
                                    yt._num_env("FRONTIER_WALLET_RECHECK_S", 300.0), wallet=True)
        out[p] = why
        if not why and p == "openlux" and row.get("state") == "low" and isinstance(amt, (int, float)):
            low.append((p, amt, row.get("topup")))
    # resting in quotas.py (a used free day, unusable answers): out too — except the last lane a video has, which
    # _log_one always asks (FRONTIER_FAST_DEAD_LANES: the last one not out above; 0: the last one not refused)
    reach = [p for p in lanes if not out[p]] if yt._fast("DEAD_LANES") else [p for p in lanes if not yt.breaker(p).dead]
    for p in lanes:
        if not out[p] and p != (reach or [""])[-1]:
            try:
                import quotas
                out[p] = "" if quotas.allow(p) else (quotas.why(p) or "resting")
            except Exception:                                 # noqa: BLE001
                pass
        if not out[p]:
            live.append(p)
    name = lambda p: _WATCH_LABEL.get(p, p)
    notes = []
    for p, amt, topup in low:                                 # low is not out: it watches until it runs dry
        if p in live:
            after = live[live.index(p) + 1:]
            notes.append(f"{name(p)} has only ${amt:.2f} left — it may run dry during this film"
                         + (f", then {name(after[0])} takes over" if after else ""))
            fixes.append(f"Top up {name(p)}" + (f" ({topup})" if topup else ""))
    out_txt = "; ".join(f"{name(p)} {w}" for p, w in out.items() if w)
    if not live:
        return ("warn", f"no footage watcher can watch right now ({out_txt}) — only shot logs already on this computer "
                        "are used", " ".join(fixes) or "Top up a watcher in Models & Keys → Footage")
    lead = f"{name(live[0])} watches" + (f", then {', '.join(name(p) for p in live[1:])}" if live[1:] else "")
    if out_txt:
        slow = " (360p copies, slower)" if all(p in ("kie", "wavespeed") for p in live) else ""
        return "warn", f"footage watchers: {lead}{slow} — out: {out_txt}" + "".join(f"; {x}" for x in notes), " ".join(fixes)
    if notes:
        return "warn", f"footage watchers: {lead} — {'; '.join(notes)}", " ".join(fixes)
    return "ok", lead, ""


def _openlux_probe(env: dict) -> str:
    """"empty" when OpenLux refuses a one-token request for want of credit, "ok" when it answers, "" when unknown.
    10-24: Frontier's OpenLux key has no limit of its own, so its balance row only shows what it used — q7d's start
    check said "OpenLux watches" and the wallet was dry after 73 of 123 videos. The probe costs ~10 tokens.
    FRONTIER_PREFLIGHT_OPENLUX_PROBE=0: not asked."""
    if (os.environ.get("FRONTIER_PREFLIGHT_OPENLUX_PROBE") or "1").strip().lower() in ("0", "false", "no", "off"):
        return ""
    try:
        import requests
        base = (env.get("OPENLUX_BASE_URL") or "https://api.openlux.ai").rstrip("/")
        model = env.get("OPENLUX_MODEL") or "gemini-3.5-flash-lite"
        r = requests.post(f"{base}/v1beta/models/{model}:generateContent",
                          headers={"Authorization": f"Bearer {env['OPENLUX_API_KEY']}", "Content-Type": "application/json"},
                          json={"contents": [{"role": "user", "parts": [{"text": "1"}]}],
                                "generationConfig": {"maxOutputTokens": 1}}, timeout=5)
    except Exception:                                         # noqa: BLE001 - cannot tell: the lane stays in
        return ""
    try:                                                      # the same rule youtube.py's lanes go out on
        import youtube as yt
        dry = bool(yt._WALLET.search(r.text or ""))
    except Exception:                                         # noqa: BLE001
        dry = "quota is not enough" in (r.text or "").lower()
    if r.status_code in (402, 403) and dry:
        return "empty"
    return "ok" if r.status_code == 200 else ""


def check_modules(mv, style: str, graphics: bool = True) -> tuple:
    """The engines this style draws with: MERIDIAN's map engine, TERRA's renderer, Chromium (Playwright) for the
    graphics. A missing one is a stop: the style's look would be missing from the video."""
    import importlib.util
    stops = []
    try:
        import meridian
        if meridian.enabled(mv, style) and not meridian.installed():
            stops.append("the MERIDIAN map engine (meridian/) is missing")
    except ImportError:
        pass
    except Exception:                                         # noqa: BLE001
        pass
    try:
        import terra
        if terra.enabled(mv, style):
            why = terra.can_render(terra.cfg_of(mv, style))
            if why:
                stops.append(f"TERRA cannot render here: {why}")
    except ImportError:
        pass
    except Exception:                                         # noqa: BLE001
        pass
    if graphics and importlib.util.find_spec("playwright") is None:
        stops.append("Playwright (Chromium) is not installed — the graphics cannot be drawn")
    if stops:
        return ("stop", "; ".join(stops),
                "Update Frontier (Settings → Update) or install it again; Playwright: pip install playwright, then "
                "playwright install chromium")
    return "ok", "the style's engines are here", ""


# ── one job's checks ────────────────────────────────────────────────────────────────────────────────────────────

_CLAUDE_STEPS = {"script", "images", "video", "thumbnail"}


def check(spec: dict, engine=None, budget_s: float = None) -> list:
    """The checks this job's steps need (spec = app.py's run spec: steps, style, minutes, byo_audio, use_motion,
    meta; voice_cached = every title already has its narration), side by side within budget_s. [] when
    FRONTIER_PREFLIGHT=0."""
    if os.environ.get("FRONTIER_PREFLIGHT", "1").strip() == "0":
        return []
    mv = engine
    spec = dict(spec or {})
    steps = set(spec.get("steps") or [])
    style = str(spec.get("style") or "")
    out_root = getattr(mv, "OUTPUT_ROOT", None) or Path.home()
    checks = [("disk", lambda: guard.check_disk(out_root, spec.get("minutes") or 0)), ("tools", check_tools)]
    if steps & _CLAUDE_STEPS or spec.get("meta"):
        checks.append(("claude", lambda: check_writer(mv)))
    if "voiceover" in steps and not spec.get("byo_audio") and not spec.get("voice_cached"):
        checks.append(("voice", lambda: check_voice(mv, style)))
    if "video" in steps:
        checks.append(("footage", lambda: check_footage(mv)))
        checks.append(("modules", lambda: check_modules(mv, style, bool(spec.get("use_motion", True)))))
    return guard.preflight(checks, budget_s)


def verdict(rows: list) -> str:
    return guard.preflight_verdict(rows)


def stop_message(rows: list) -> str:
    """One sentence for the start refusal: every stop with its fix."""
    stops = [r for r in rows or [] if r.get("level") == "stop"]
    if not stops:
        return ""
    return "Before this video can start: " + " · ".join(
        (r["text"][:1].upper() + r["text"][1:]) + (f". {r['fix']}" if r.get("fix") else "") for r in stops)
