#!/usr/bin/env python3
"""youtube.py — real footage from YouTube in the footage slots, found for the words it sits on.

A documentary shows the real thing: the actual press conference, the factory, the storm, the
match. Stock libraries do not have those; YouTube does. For each ~30 seconds of narration:

    1. need      Claude writes what real footage would show it, and the YouTube search that
                 finds it — names, events, companies, places and years welcome.
    2. search    Algrow's YouTube search (with ALGROW_API_KEY), or yt-dlp's own search (no key).
                 Shorts, reactions, podcasts and very long videos are skipped.
    3. log       a video model watches each candidate and logs every shot in it — times as
                 "MM:SS.s" strings, what it shows, whether it is a presenter, a graphic or has
                 text over it. Algrow and Gemini (GEMINI_API_KEY) take the YouTube link itself;
                 WaveSpeed's and kie's Gemini need the file, so a 360p copy is fetched first.
    4. pick      Claude reads the narration and the shot logs and chooses, for every stretch,
                 the shots that show what is being said — the right person, place and decade.
    5. cut       yt-dlp downloads only those seconds (≤1080p). ffmpeg finds the real cuts so a
                 clip starts and ends inside its shot, crops away black bars and burned-in logos,
                 mutes it and makes it 1920x1080.

The clips land in job/youtube/, tagged with the stretch of narration they were chosen for
(`broll_tags.json`, the same map stock footage uses), so the timeline puts each one under its
own words, for as long as the shot really lasts. Moments used in earlier videos are remembered
in youtube_used.json and not used again.

Try it without making a video:

    python youtube.py search "New Coke press conference 1985"
    python youtube.py shots a8j97dOLsyk

Footage belongs to the people who filmed it. The channel owner decides how it is used — fair use
(commentary, transformation, short excerpts), licences or permission. See README.
"""

import collections
import contextlib
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as _fwait
from pathlib import Path

import numpy as np
import requests

HERE = Path(__file__).resolve().parent
USED = HERE / "youtube_used.json"
W, H, FPS = 1920, 1080, 30

WINDOW_S = float(os.environ.get("YT_WINDOW_S", "30"))    # one need per this much narration
PER_NEED = int(os.environ.get("YT_PER_NEED", "8"))       # shots chosen for each stretch, at most
CANDIDATES = int(os.environ.get("YT_CANDIDATES", "3"))   # videos looked at per search (long ones only where they matter)
# a long video is watched where its own words touch the story (focus); a short one whole
FOCUS_WHOLE_S = float(os.environ.get("YT_FOCUS_WHOLE_S", "420"))   # this short or shorter: watched whole
SPARE_MIN = int(os.environ.get("YT_SPARE_MIN", "10"))   # usable shots a stretch needs before its spare candidates are skipped
FOCUS_MAX_S = float(os.environ.get("YT_FOCUS_MAX_S", "480"))       # the most of one long video that is watched
MAX_VIDEO_S = int(os.environ.get("YT_MAX_VIDEO_S", "900"))
SHOTS_PER_VIDEO = int(os.environ.get("YT_SHOTS_PER_VIDEO", "22"))   # the most relevant shots of a video Claude reads
WIDE_VIDEOS = int(os.environ.get("YT_WIDE_VIDEOS", "8"))
ARCHIVE_WATCH = int(os.environ.get("YT_ARCHIVE_WATCH", "8"))   # free-licence Archive films watched per video       # watched videos read for a stretch whose own search came up empty
CLIP_MAX_S = 7.0          # the longest a clip runs; a documentary shot rarely holds longer
CLIP_MIN_S = 2.2          # a clean stretch shorter than this is not used
# shot logs are cached per job and never re-read by the watcher: a log written since the ai/edit/subs flags
# (2026-09-30) carries "schema": 2; an older one has no subs flag at all, so a strict channel trusts only its
# text "none" shots (look.youtube.strict_text) — or watches it again (YT_REWATCH_FLAGLESS=1, costs a watch)
CATALOG_SCHEMA = 2
ARCHIVE_KINDS = ("archive", "still")       # shots judged by the archive resolution floor (old film, photographs)
ALGROW = "https://api.algrow.online"
SKIP_WORDS = re.compile(r"#shorts|\breaction\b|\breacts?\b|podcast|\blive ?stream|\bmemes?\b|\basmr\b|lyrics|"
                        r"karaoke|full movie|\bmusic video\b|\btiktok\b|\bprank\b|\bunboxing\b|\bgameplay\b|"
                        # stock libraries' previews carry a watermark across the picture — never usable
                        r"footage ?for ?pro|stock footage|royalty[- ]free|pond5|shutterstock|storyblocks|videoblocks|"
                        r"videvo|envato|artgrid|filmsupply|getty images|critical ?past", re.I)
USABLE_KINDS = ("archive", "news", "modern", "still", "aerial", "nature", "event", "game")
# look.youtube.no_drawn: a channel that takes computer-made shots ("animation") for its reconstructions still never
# takes a DRAWN one — an illustration, an engraving, a cartoon — judged by what the watcher says the shot shows
_DRAWN = re.compile(r"\b(illustrat\w*|drawn|drawings?|sketch\w*|cartoon\w*|engrav\w*|paint(ed|ing|ings)?|"
                    r"watercolou?r|comics?|doodle\w*|hand[- ]drawn|2d|stylized|stylised|clip ?art|infographic\w*|"
                    r"storybook|storyboard|whiteboard|ink|inked|hatch\w*|linework|line art|artwork|art style|"
                    r"motion graphic\w*|diagram\w*|map animation)\b", re.I)
# channels whose uploads are the original footage — studios, platforms, broadcasters, news agencies
OFFICIAL = re.compile(r"^(rockstar games|playstation|xbox|nintendo|ign|gamespot|netflix|bbc news|bbc|cnn|nbc news|abc news|"
                      r"cbs news|pbs newshour|reuters|associated press|ap archive|british path[eé]|the guardian|"
                      r"sky news|al jazeera english|bloomberg television|cnbc|nasa|wall street journal|"
                      r"the new york times|vox|nat geo|national geographic)$", re.I)
_LOCK = threading.Lock()
# channels and video ids never used as footage: AI-made "archive", other creators' edits, satire
BLOCKLIST = HERE / "youtube_blocklist.json"
_BLOCK = {"mtime": None, "names": (), "ids": frozenset()}


def blocked(vid: str = "", channel: str = "") -> bool:
    """Whether a video may never be used as footage: its id or its channel is on youtube_blocklist.json (AI-made
    "archive", another creator's collages and composites, satire). A channel name also blocks its sub-channels
    ("TomoNews" blocks "TomoNews US"). The file is read again whenever it changes."""
    try:
        mt = BLOCKLIST.stat().st_mtime
    except OSError:
        mt = None
    if mt != _BLOCK["mtime"]:
        names, ids = (), frozenset()
        if mt is not None:
            try:
                d = json.loads(BLOCKLIST.read_text(encoding="utf-8"))
                names = tuple(" ".join(str(n).lower().split()) for n in (d.get("channels") or {}) if str(n).strip())
                ids = frozenset(str(v).strip() for v in (d.get("videos") or {}) if str(v).strip())
            except (OSError, ValueError, AttributeError):
                pass
        _BLOCK.update(mtime=mt, names=names, ids=ids)
    if vid and str(vid) in _BLOCK["ids"]:
        return True
    ch = " ".join(str(channel or "").lower().split())
    return bool(ch) and any(ch == n or ch.startswith(n + " ") for n in _BLOCK["names"])


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _log(engine, msg: str) -> None:
    while _ROUTE_NOTES:                       # a switch to the proxy, said in the log of the job that logs next
        try:
            note = _ROUTE_NOTES.pop(0)
        except IndexError:
            break
        (engine.log if engine is not None else print)(note)
    (engine.log if engine is not None else print)(msg)


# ── tools ─────────────────────────────────────────────────────────────────────
def ytdlp(vid: str = "") -> list:
    """How to run yt-dlp here, or [] — YTDLP_BIN, then yt-dlp on PATH, then the Python module. `vid`: the video the
    call is about — on the residential proxy each video keeps its own exit address (see _proxy_on).

    YouTube hides most formats behind a JavaScript challenge. yt-dlp solves it with deno when deno
    is installed; with only Node.js (or bun) installed it has to be told, so that is added here.

    A long video asks YouTube for hundreds of things in an hour — a search for every window, a file of
    information for every candidate, a section for every clip — and YouTube answers a burst like that with
    "Sign in to confirm you're not a bot". Four settings in .env make the asking polite, and all of them are
    off unless you set them:

        YT_SLEEP=2                  seconds between requests (--sleep-requests)
        YT_WORKERS=2                how many yt-dlp runs at once (the default is 6 to 8)
        YTDLP_COOKIES_FROM_BROWSER=chrome     sign in as yourself, the way yt-dlp itself advises
        YTDLP_COOKIES=/path/cookies.txt       ...or an exported cookies file
        YTDLP_PLAYER_CLIENT=web_safari        last resort: another client, at the cost of resolution
                                              (web_safari 720p, mweb and tv_simply 360p — and anything
                                              under 480 lines is dropped as too small)
        YTDLP_PROXY=http://host:port          your own proxy, if you have one
        YTDLP_ARGS="--force-ipv4"             anything else you want passed through

    Use a spare Google account for the cookies, never the account your channel lives on."""
    b = _env("YTDLP_BIN") or shutil.which("yt-dlp")
    if b:
        cmd = [b]
    else:
        try:
            import yt_dlp  # noqa: F401
            cmd = [sys.executable, "-m", "yt_dlp"]
        except ImportError:
            return []
    if not shutil.which("deno"):
        for rt in ("node", "bun"):
            if shutil.which(rt):
                cmd += ["--js-runtimes", rt]
                break
    fallback = _proxy_on() and not _env("YTDLP_PROXY")
    # the spare account's cookies stay on the machine's own address: signed in from a hundred residential addresses
    # it would be locked (YTDLP_PROXY_COOKIES=1: sent anyway)
    if not fallback or _env("YTDLP_PROXY_COOKIES") == "1":
        if _env("YTDLP_COOKIES_FROM_BROWSER"):
            cmd += ["--cookies-from-browser", _env("YTDLP_COOKIES_FROM_BROWSER")]
        elif _env("YTDLP_COOKIES"):
            jar = _cookie_copy(_env("YTDLP_COOKIES"))
            if jar:
                cmd += ["--cookies", jar]
    if _num_env("YT_SLEEP") > 0 and not fallback:          # one address being polite; the proxy spreads the asking
        cmd += ["--sleep-requests", f"{_num_env('YT_SLEEP'):.1f}"]
    if _env("YTDLP_PLAYER_CLIENT"):
        cmd += ["--extractor-args", f"youtube:player_client={_env('YTDLP_PLAYER_CLIENT')}"]
    px = _proxy_args(vid)
    cmd += px
    if px and "--socket-timeout" not in _env("YTDLP_ARGS"):
        # a residential exit is someone's home connection: one that went quiet fails in 20 s (and the cut asks again
        # from another address) instead of holding the call for its whole 5-10 minute timeout
        cmd += ["--socket-timeout", f"{_num_env('FRONTIER_PROXY_SOCKET_S', 20.0):.0f}"]
    # ffmpeg 8.1 (yt-dlp's section downloader) soft-seeks behind a proxy by DRAINING the file up to the section: its
    # short-seek threshold falls back to the proxy layer's ENOSYS, compared unsigned (10-13: 133 MB read for a 6 s
    # shot). A threshold of its own makes it ask for the section's bytes instead; harmless without a proxy.
    cmd += ["--downloader-args", "ffmpeg_i:-short_seek_size 65536"]
    if _env("YTDLP_ARGS"):
        cmd += shlex.split(_env("YTDLP_ARGS"))
    return cmd


def _num_env(name: str, default: float = 0.0) -> float:
    try:
        return float(_env(name) or default)
    except ValueError:
        return default


def _pool(default: int) -> int:
    """How many yt-dlp runs may go at once: the step's own number, or the smaller YT_WORKERS when the
    channel's network is being told it looks like a robot."""
    want = int(_num_env("YT_WORKERS", 0))
    if want > 0 and _proxy_on() and not _env("YTDLP_PROXY"):
        # on the residential proxy every video leaves from its own address: YT_WORKERS (the machine's one address
        # being polite) does not apply, FRONTIER_PROXY_WORKERS (6) does
        want = int(_num_env("FRONTIER_PROXY_WORKERS", 6))
    return max(1, min(default, want)) if want > 0 else default


def installed() -> bool:
    return bool(ytdlp())


# ── speed (Frontier 6): the waits a server asks for, breakers, a log line for every wait ─────────────────────────
# Measured 2026-10-11 on a 32-minute film: the footage step waited far more than it worked — a fixed 25 + 55 + 90 s
# sleep on every 429 (silent), a yt-dlp height probe through the 2-slot door for every candidate, yt-dlp's own search
# whenever Algrow said "too many", and 900-second timeouts video after video while a relay was down. Every change
# here has a switch, FRONTIER_FAST_<NAME>=0, that restores the old behaviour; every wait, retry and breaker goes to
# <job>/_events.jsonl (speedlog) and to the log.
_FRONTIER_HOME = Path.home() / ".frontier"      # per-machine state: daily limits, the YouTube API units spent today
_BR_LOCK = threading.Lock()


def _fast(name: str, default: bool = True) -> bool:
    """A speed switch: FRONTIER_FAST_<name> (unset: `default`; 0 / false / no / off: the old behaviour)."""
    v = (os.environ.get("FRONTIER_FAST_" + name) or "").strip().lower()
    if not v:
        return default
    return v not in ("0", "false", "no", "off")


def _event(kind: str, job_dir=None, **fields) -> None:
    """One line in <job>/_events.jsonl (speedlog.event) — a wait, a retry, a breaker. Never fails the caller."""
    try:
        import speedlog
        speedlog.event(kind, job_dir=job_dir, **fields)
    except Exception:                                          # noqa: BLE001 - a log line is never worth the footage
        pass


def _say(text: str) -> None:
    """print() that never raises (speedlog.say: a Windows cp1252 console cannot print every character)."""
    try:
        import speedlog
        speedlog.say(text)
    except Exception:                                          # noqa: BLE001
        try:
            print(text.encode("ascii", "replace").decode("ascii"), flush=True)
        except Exception:                                      # noqa: BLE001
            pass


def _set_job(job_dir) -> None:
    """speedlog's default job for the events of calls that do not know their job (the watcher, the searches)."""
    try:
        import speedlog
        speedlog.set_job(job_dir)
    except Exception:                                          # noqa: BLE001
        pass



class Progress:
    """'  <label> k/N' lines while a pool works through N things — at most one every FRONTIER_PROGRESS_EVERY_S (15 s),
    and always the last — so Studio's In Progress page can draw how far a long step is (progress/stages.js reads them:
    "YouTube: searched 40/176", "YouTube: watched 86/145", "YouTube: watched more 5/43" (the spare videos for the
    stretches that found little), "YouTube: cut 12/120", "footage judge: 3/9")."""

    def __init__(self, engine, label: str, total: int, every: float = None):
        self.engine, self.label, self.total = engine, label, max(0, int(total or 0))
        self.n, self.at, self._lock = 0, 0.0, threading.Lock()
        self.every = float(every if every is not None else _num_env("FRONTIER_PROGRESS_EVERY_S", 15.0))
        if self.total:
            _log(engine, f"  {label} 0/{self.total}")

    def tick(self, value=None, k: int = 1):
        """One more done; hands `value` back, so it wraps a pool's map: ex.map(lambda x: prog.tick(f(x)), xs)."""
        with self._lock:
            self.n += k
            n, now = min(self.n, self.total), time.time()
            due = self.total and (n >= self.total or now - self.at >= self.every)
            if due:
                self.at = now
        if due:
            _log(self.engine, f"  {self.label} {n}/{self.total}")
        return value


def _gather(engine, ex, fn, items: list, what: str = "video", job=None, grace: float = None) -> list:
    """ex.map(fn, items) as a list — except that the render does not stand still on a straggler (FRONTIER_FAST_
    STRAGGLERS, on by default since 10-13: one Archive film the server sent at a crawl held a whole render for 10
    minutes). Once all but the slowest few are back (3 %, at least one), the rest get FRONTIER_STRAGGLER_S (90 s) more
    (`grace`: a caller's own); then the render goes on without them. A straggler's thread finishes on its own (its shot
    log still lands in the catalogue for the next video — and fetch_clips reads the ones that landed before its picks,
    FRONTIER_FAST_LATE_LOGS). The caller shuts the pool down with wait=False."""
    futs = [ex.submit(fn, it) for it in items]
    if not _fast("STRAGGLERS") or len(futs) < 2:
        return [f.result() for f in futs]
    grace = _num_env("FRONTIER_STRAGGLER_S", 90.0) if grace is None else max(0.0, float(grace))
    need = len(futs) - max(1, int(len(futs) * 0.03))
    t_need, pending = None, set(futs)
    while pending:
        _, pending = _fwait(pending, timeout=5.0, return_when=FIRST_COMPLETED)
        if t_need is None and len(futs) - len(pending) >= need:
            t_need = time.time()
        if pending and t_need is not None and time.time() - t_need >= grace:
            break
    if pending:
        late = [str(items[i])[:40] for i, f in enumerate(futs) if f in pending]
        for f in pending:
            f.cancel()
        _log(engine, f"  {len(late)} {what}(s) still out {grace:.0f} s after the rest — the render goes on without "
                     f"{'it' if len(late) == 1 else 'them'} ({', '.join(late[:3])}) (FRONTIER_FAST_STRAGGLERS=0: "
                     f"wait for every one)")
        _event("stragglers_left", job_dir=job, what=what, n=len(late), items=late[:5], grace_s=grace)
    return [f.result() for f in futs if f.done() and not f.cancelled()]


def _watch_grace() -> float:
    """The YouTube watch's straggler grace: FRONTIER_WATCH_STRAGGLER_S (speed 10-23, F-P4: 30 s measured enough on
    10-22 once late logs are read before the picks), else FRONTIER_STRAGGLER_S (90 s) as for every other _gather."""
    return _num_env("FRONTIER_WATCH_STRAGGLER_S", _num_env("FRONTIER_STRAGGLER_S", 90.0))


class _Step:
    """speedlog.step(name): the wall time of one footage phase in <job>/_timings.jsonl. Without speedlog (or when
    the timing itself fails) the work runs exactly the same."""

    def __init__(self, name: str, job_dir=None):
        self.name, self.job_dir, self.cm = name, job_dir, None

    def __enter__(self):
        try:
            import speedlog
            self.cm = speedlog.step(self.name, job_dir=self.job_dir)
            self.cm.__enter__()
        except Exception:                                      # noqa: BLE001
            self.cm = None
        return self

    def __exit__(self, *exc):
        if self.cm is not None:
            try:
                self.cm.__exit__(*exc)
            except Exception:                                  # noqa: BLE001
                pass
        return False


def _record(name: str, t0: float, job_dir=None) -> None:
    """speedlog.record: the wall time since `t0` as the footage phase `name` (one too long to wrap in a `with`)."""
    try:
        import speedlog
        speedlog.record(name, time.time() - t0, job_dir=job_dir, t0=t0)
    except Exception:                                          # noqa: BLE001 - a timing line never costs the footage
        pass


# ── token diet (2026-10-12): every Claude call named, the rules of a repeated prompt in the system prompt ────────────
# Every Claude call here names its kind (the engine's claude_step: the per-kind meter, the call policy). A prompt asked
# again and again for one video (the picks, wide, top-up, plan_beats) is cut where its per-call part starts: the part
# before it (the rules, the title, the creator's extra, the taste; for a wide / top-up pass ONE film catalogue) goes as
# a byte-identical system prompt — the CLI caches it, every later call reads it at a tenth — and only the rest as the
# message. That needs the engine's thread-local claude_system(text) (requests/tokens-footage-to-core.md) on a route that
# caches it (_system_cached: not a farm pod, not kie); without it, or with FRONTIER_TOKEN_FOOTAGE_SYSTEM=0, today's
# prompt goes byte for byte. The cut is an exact prefix of today's prompt: system + message IS the old prompt.
# FRONTIER_TOKEN_DIET=0 turns every lever off (README-TOKENS.md).
def _tok(name: str) -> bool:
    """A lossless token-diet lever (make_video._token_on): on unless FRONTIER_TOKEN_DIET=0 or FRONTIER_TOKEN_<name>=0."""
    if (os.environ.get("FRONTIER_TOKEN_DIET") or "1").strip() == "0":
        return False
    return (os.environ.get("FRONTIER_TOKEN_" + name) or "1").strip() != "0"


def _named(engine, kind: str, keep_outer: bool = False):
    """The engine's claude_step(kind) around a Claude call — `keep_outer`: only when no outer kind is named (a pick asked
    for the wide pass stays "wide"). A no-op for an engine that names nothing. Never `from make_video import`: the
    engine runs as __main__, and a second copy of make_video would name calls nobody reads."""
    cs = getattr(engine, "claude_step", None) if engine is not None else None
    if not callable(cs):
        return contextlib.nullcontext()
    try:
        ck = getattr(engine, "current_kind", None)
        if keep_outer and callable(ck) and ck():
            kind = ""
        return cs(kind)
    except Exception:                                          # noqa: BLE001 - a name is never worth the call
        return contextlib.nullcontext()


def _budget_ok(engine, kind: str) -> bool:
    """Token diet (integrator, 2026-10-12): may this OPTIONAL step ask Claude? The engine's budget_left(kind) — False when
    the token saver turns the top-up off or this video's Claude budget is spent (the engine writes the skip down for the
    report itself). True for an engine without it, and on any trouble: a budget never stops a video."""
    f = getattr(engine, "budget_left", None) if engine is not None else None
    if not callable(f):
        return True
    try:
        return bool(f(kind))
    except Exception:                                          # noqa: BLE001
        return True


def _has_system(engine) -> bool:
    """The engine can send a separate system prompt (make_video.claude_system) that this route really CACHES
    (_system_cached), and FRONTIER_TOKEN_FOOTAGE_SYSTEM is on. Anywhere else the prompt goes as one message, as before:
    a catalogue flattened in front of every message would only add input (review 2026-10-12)."""
    return (_tok("FOOTAGE_SYSTEM") and engine is not None and callable(getattr(engine, "claude_system", None))
            and _system_cached(engine))


_SYSTEM_ROUTES = ("claudecode", "anthropic", "openlux", "anthropic_direct")


def _system_cached(engine) -> bool:
    """Whether the engine's claude_system text goes as a CACHED system prompt on this run's Claude route: the engine's
    own system_cached() when it has one; else not on a farm pod (_HANDOFF_DIR: the text is put in front of the
    message), not with core's FRONTIER_TOKEN_SYSTEM=0, only on a provider that carries a system prompt (Claude Code,
    the Anthropic API, OpenLux — never kie), and on Claude Code not under the user's own DISABLE_PROMPT_CACHING=1."""
    f = getattr(engine, "system_cached", None)
    if callable(f):
        try:
            return bool(f())
        except Exception:                                      # noqa: BLE001 - unknown = not cached
            return False
    try:
        if str(getattr(engine, "_HANDOFF_DIR", "") or "").strip():
            return False
        tok = getattr(engine, "_token_on", None)
        if callable(tok) and not tok("SYSTEM"):
            return False
        prov = str(getattr(engine, "CLAUDE_PROVIDER", "") or "").strip().lower()
        if prov not in _SYSTEM_ROUTES:
            return False
        if prov == "claudecode" and (os.environ.get("DISABLE_PROMPT_CACHING") or "").strip().lower() \
                in ("1", "true", "yes", "on"):
            return False
        return True
    except Exception:                                          # noqa: BLE001
        return False


def _split_prompt(prompt: str, head: str) -> tuple:
    """(system, message), system + message == prompt: `head` when it really is the start of `prompt` (a title or an
    extra that holds a template's own marker can make it not one), else ("", prompt)."""
    if head and len(head) < len(prompt) and prompt.startswith(head):
        return head, prompt[len(head):]
    return "", prompt


@contextlib.contextmanager
def _asking(engine, kind: str, system: str = "", keep_outer: bool = False):
    """`with _asking(engine, "pick", system) as sent:` — the call named; `system` sent as the system prompt when the
    engine can (then `sent` is True and the caller sends only the message)."""
    with contextlib.ExitStack() as st:
        st.enter_context(_named(engine, kind, keep_outer))
        sent = False
        if system and _has_system(engine):
            try:
                st.enter_context(engine.claude_system(system))
                sent = True
            except Exception:                                  # noqa: BLE001 - the whole prompt as the message
                sent = False
        yield sent


# ── token diet, the LOSSY levers (footage step 2): each one changes what Claude reads or who answers, so a viewer could
# notice it — every one is OFF until its A/B on real titles (TOKEN_PLAN.md §5, Ověření V5) says otherwise.
# FRONTIER_TOKEN_AB_<NAME>=1 turns one on; FRONTIER_TOKEN_DIET=0 turns them all off (README-TOKENS.md lists them):
#   COMPACT_SHOTS    a shot's line in a pick "V3.12|3.4|news,T|what it shows" instead of "V3.12 | 3.4s | news, on-screen
#                    text | what it shows" — the same ids, the log's own words
#   WIDE_VIDEOS      a wide pass / top-up round of literal picks reads each beat's YT_WIDE_PER_BEAT (4) most relevant
#                    videos, every beat's best first, at most YT_WIDE_LITERAL_VIDEOS (12) — instead of the batch's 24
#   WIDE_SHOTS       ...and YT_WIDE_LITERAL_SHOTS (10) shots of each video instead of LITERAL_SHOTS (16)
#   BEAT_QUERIES     plan_beats asks 2 to 3 searches a beat instead of 2 to 4
#   HAIKU_NAMESAKES  the namesake check answered by Claude Haiku 5.5 (an answer that fails: asked on Sonnet as before)
#   footjudge.py: SHEET_RESIZE (Claude's contact sheets <= 1568 px), STRICT_GEMINI (a strict look's first eyes Gemini)
WIDE_PER_BEAT = int(os.environ.get("YT_WIDE_PER_BEAT", "4"))
WIDE_LITERAL_VIDEOS = int(os.environ.get("YT_WIDE_LITERAL_VIDEOS", "12"))
WIDE_LITERAL_SHOTS = int(os.environ.get("YT_WIDE_LITERAL_SHOTS", "10"))
HAIKU_MODEL = "claude-haiku-5-5"
_PASS = threading.local()          # the kind of picks_pass this thread is picking for ("wide" / "topup"), for WIDE_SHOTS


def _ab(name: str) -> str:
    """A LOSSY token-diet lever (make_video._token_ab): "" (off) unless FRONTIER_TOKEN_AB_<name> is set — "1" for
    1/on/yes/true, any other word as it is, lower case; FRONTIER_TOKEN_DIET=0 turns it off too."""
    if (os.environ.get("FRONTIER_TOKEN_DIET") or "1").strip() == "0":
        return ""
    v = (os.environ.get("FRONTIER_TOKEN_AB_" + name) or "").strip().lower()
    if v in ("", "0", "off", "no", "false"):
        return ""
    return "1" if v in ("1", "on", "yes", "true") else v


@contextlib.contextmanager
def _in_pass(kind: str):
    """Marks this thread's picks as a `kind` pass (picks_pass: "wide" / "topup") while inside."""
    before = getattr(_PASS, "kind", "")
    _PASS.kind = kind or ""
    try:
        yield
    finally:
        _PASS.kind = before


def _wide_shots() -> int:
    """How many shots of each video a literal pick reads: LITERAL_SHOTS, or WIDE_LITERAL_SHOTS inside a wide / top-up
    pass with FRONTIER_TOKEN_AB_WIDE_SHOTS."""
    if getattr(_PASS, "kind", "") in ("wide", "topup") and _ab("WIDE_SHOTS"):
        return max(1, min(LITERAL_SHOTS, WIDE_LITERAL_SHOTS))
    return LITERAL_SHOTS


def _pick_workers() -> int:
    """Claude calls of one footage step at once — the beats, the focus plan, the picks, the wide pass and the top-up:
    YT_PICK_WORKERS (default 6; Frontier 6 speed, Q4: 3 left the picks a chain of waits on one stalled call).
    FRONTIER_FAST_PICK_WIDE=0: 3, as before. The engine's own Claude limiter (FRONTIER_CLAUDE_SLOTS_*: 6 on Claude
    Code, 16 on the API) still caps what runs at once on this computer."""
    if not _fast("PICK_WIDE"):
        return 3
    try:
        return max(1, min(12, int(_env("YT_PICK_WORKERS") or 6)))
    except ValueError:
        return 6


def per_beat_videos(batch: list, cands: list, shows_of, own_of=None, per: int = 0, cap: int = 0) -> list:
    """FRONTIER_TOKEN_AB_WIDE_VIDEOS: the candidates (`cands`, any hashable keys, best-first ties kept in their order) a
    wide / top-up literal pick reads — for each beat its `per` most relevant (its own videos `own_of(beat)` first, then
    by how many of its words the shots' `shows_of(key)` texts share), taken round by round (every beat's best before
    any beat's second) up to `cap`. Every beat keeps its best video however many beats share the call."""
    per = max(1, int(per or WIDE_PER_BEAT))
    cap = max(1, int(cap or WIDE_LITERAL_VIDEOS))
    bag = lambda s_: {w for w in re.findall(r"[a-z0-9]+", str(s_).lower()) if len(w) > 3}
    have = set(cands)
    words = {c: [bag(s_) for s_ in shows_of(c)] for c in cands}
    lists = []
    for x in batch:
        want = bag(f"{x.get('text', '')} {x.get('need', '')} {x.get('q', '')} {x.get('q2', '')} "
                   f"{x.get('subject', '')} {' '.join(x.get('qs') or [])}")
        mine = list(dict.fromkeys(c for c in (own_of(x) if own_of else []) if c in have))
        rank = sorted((c for c in cands if c not in mine), key=lambda c: -sum(len(b & want) for b in words[c]))
        lists.append((mine + rank)[:per])
    out = []
    for r in range(per):
        for lst in lists:
            if r < len(lst) and lst[r] not in out:
                out.append(lst[r])
                if len(out) >= cap:
                    return out
    return out


def _haiku_model(engine) -> str:
    """The Haiku 5.5 model a call of this engine can be sent to ("" = none: kie or an unknown provider, a pod that hands
    its calls to another computer, a Claude Code CLI older than 2.1.293)."""
    if engine is None or not callable(getattr(engine, "claude", None)) or getattr(engine, "_HANDOFF_DIR", ""):
        return ""
    prov = str(getattr(engine, "CLAUDE_PROVIDER", "") or os.environ.get("CLAUDE_PROVIDER") or "claudecode").lower()
    if prov == "anthropic":
        return HAIKU_MODEL
    if prov == "claudecode":
        try:
            feats = getattr(engine, "cc_features", None)
            return HAIKU_MODEL if callable(feats) and feats().get("haiku55") else ""
        except Exception:                                      # noqa: BLE001 - not known: Sonnet as before
            return ""
    return ""


def _haiku_items(engine, prompt: str, max_tokens: int):
    """A JSON array from Claude Haiku 5.5 (one try, the engine's own JSON instruction and parser), or None — the caller
    then asks the engine's _json_items (Sonnet) as before."""
    model = _haiku_model(engine)
    if not model:
        return None
    strict = prompt + ("\n\nIMPORTANT: Output ONLY the JSON array. Begin your reply with "
                       "'[' and end with ']'. No preamble, no explanation, no markdown fences.")
    try:
        raw = engine.claude(strict, model, max_tokens=max_tokens)
    except (Exception, SystemExit):                            # noqa: BLE001 - Sonnet asks it then
        return None
    parse = getattr(engine, "_json_array", None)
    try:
        got = parse(raw) if callable(parse) else _json_in(raw)
    except Exception:                                          # noqa: BLE001
        got = None
    return got if isinstance(got, list) else None


def _headers_of(r) -> dict:
    try:
        return {str(k).lower(): str(v) for k, v in (getattr(r, "headers", None) or {}).items()}
    except Exception:                                          # noqa: BLE001
        return {}


def retry_after(r=None, text: str = "") -> float:
    """Seconds the server asked us to wait before trying again, 0 when it did not say: a Retry-After header (seconds or
    a date), Google's RetryInfo ("retryDelay": "27s"), a retry_after field, or "retry in 12 s" / "try again in 12s" /
    "resets in 12s" in the body. At most a day."""
    import email.utils
    v = _headers_of(r).get("retry-after", "").strip()
    if v:
        try:
            return min(86400.0, max(0.0, float(v)))
        except ValueError:
            try:
                return min(86400.0, max(0.0, email.utils.parsedate_to_datetime(v).timestamp() - time.time()))
            except (TypeError, ValueError, IndexError, OverflowError):
                pass
    body = text or ""
    if not body and r is not None:
        try:
            body = r.text or ""
        except Exception:                                      # noqa: BLE001
            body = ""
    body = str(body)[:4000]
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    if not m:
        m = re.search(r'"retry_?after(?:_?s(?:ec(?:ond)?s?)?)?"\s*:\s*"?(\d+(?:\.\d+)?)', body, re.I)
    if m:
        return min(86400.0, float(m.group(1)))
    m = (re.search(r"(?:retry|try again|wait|available|resets?)\w*\s+(?:in|after)\s+(\d+(?:\.\d+)?)\s*"
                   r"(ms|millis\w*|s|secs?|seconds?|m|mins?|minutes?|h|hours?)\b", body, re.I)
         or re.search(r"\bwait\s+(\d+(?:\.\d+)?)\s*(ms|s|secs?|seconds?|m|mins?|minutes?)\b", body, re.I)
         or re.search(r"\bin\s+(\d+(?:\.\d+)?)\s*(s|secs?|seconds?)\b", body, re.I))
    if not m:
        return 0.0
    n, unit = float(m.group(1)), m.group(2).lower()
    if unit.startswith("ms") or unit.startswith("milli"):
        n /= 1000.0
    elif unit.startswith("h"):
        n *= 3600.0
    elif unit.startswith("m"):
        n *= 60.0
    return min(86400.0, n)


class Backoff:
    """The waits between tries of one call a server throttled (429 / 503): never less than the server's own hint,
    else a growing wait with jitter (`base` doubling, at most `cap`), all inside `budget` seconds of waiting — and a
    hint longer than what is left gives up at once, so the next lane takes the call instead of a doomed wait.
    FRONTIER_FAST_BACKOFF=0: exactly the old fixed waits (`legacy`). wait() sleeps, logs and says whether to try
    again. `default`: the switch's value when FRONTIER_FAST_BACKOFF is unset — False for the waits the plan keeps as
    they were until a Q11-logged render has been compared (Q3: the watcher's 25/55/90, footjudge's 20/45/80)."""

    def __init__(self, who: str, budget: float = 170.0, legacy=(25, 55, 90), base: float = 10.0, cap: float = 90.0,
                 job_dir=None, default: bool = True):
        self.who, self.budget, self.legacy, self.base, self.cap, self.job_dir = who, budget, tuple(legacy), base, cap, job_dir
        self.n, self.waited = 0, 0.0
        self.fast = _fast("BACKOFF", default)

    def delay(self, r=None, text: str = "") -> float:
        """The next wait in seconds, or -1: give up."""
        if _fast("HINT_GIVEUP"):
            # A server that asks for longer than this call would ever wait (Gemini's spent free tier: "retryDelay":
            # "29709s") is answered at once — the next lane takes the call. The legacy 25 + 55 + 90 s ignored it and
            # every video of the 10-13 render sat out 170 s on a quota that was gone for eight hours.
            hint = retry_after(r, text)
            if hint > max(0.0, float(self.budget) - self.waited):
                return -1.0
        if not self.fast:
            return float(self.legacy[self.n]) if self.n < len(self.legacy) else -1.0
        import random
        left = float(self.budget) - self.waited
        if left < 1.0:
            return -1.0
        hint = retry_after(r, text)
        if hint > 0:
            return -1.0 if hint > left else min(left, hint + random.uniform(0.5, 2.0))
        d = min(float(self.cap), float(self.base) * (2 ** self.n)) * random.uniform(0.6, 1.0)
        return max(1.0, min(left, d))

    def wait(self, r=None, text: str = "", code=None) -> bool:
        status = code if code is not None else getattr(r, "status_code", None)
        d = self.delay(r, text)
        hint = retry_after(r, text) if self.fast else 0.0
        if d < 0:
            _event("backoff_give_up", self.job_dir, who=self.who, status=status, tries=self.n + 1,
                   waited_s=round(self.waited, 1), hint_s=round(hint, 1))
            if self.n or hint:
                _say(f"    ↻ {self.who}: still HTTP {status} after {self.waited:.0f} s of waiting"
                     + (f" (server asks {hint:.0f} s more)" if hint else "") + " — giving this one up")
            return False
        self.n += 1
        self.waited += d
        _event("backoff", self.job_dir, who=self.who, status=status, wait_s=round(d, 1), hint_s=round(hint, 1),
               attempt=self.n + 1, fast=self.fast)
        _say(f"    ↻ {self.who}: HTTP {status} — waiting {d:.0f} s"
             + (f" (the server asked {hint:.0f} s)" if hint else "") + f" before try {self.n + 1}")
        time.sleep(d)
        return True


class ProviderDown(RuntimeError):
    """A provider that did not really answer: an error inside a 200, an answer that is not JSON, a job that never
    finished. Counts against its breaker (a refusal of one video does not)."""


class NotAsked(RuntimeError):
    """A call that failed before it reached its provider (a lane that cannot take this link, a copy to upload that
    could not be made): no verdict on the provider — its breaker is released, neither closed nor counted."""


class Overflowed(NotAsked):
    """A throttled lane given up after _log_one's overflow cap (YT_OVERFLOW_AFTER_S) because another lane follows it:
    no verdict on the provider, and — FRONTIER_FAST_DEAD_LANES — it is asked once more without the cap when every lane
    after it failed too, so the cap never costs the video (Algrow's 429s, speed 10-23)."""


class ContentTimeout(TimeoutError):
    """A wait on one file that the provider did answer about (an upload still processing): this file's problem, not
    an outage."""


_KEY_REFUSED = re.compile(r"dunning|billing|api[ _-]?key|SERVICE_DISABLED|has not been used|denied access|"
                          r"CONSUMER_SUSPENDED|suspended|accessNotConfigured|keyInvalid|unregistered caller|"
                          r"insufficient (balance|credit|quota)|no (credit|balance)", re.I)


def failure_kind(e) -> str:
    """How a failed call counts for its provider's breaker: "dead" (the key is refused: 401, 402, a key / billing
    403, a refused upload), "outage" (no real answer: a timeout, a refused connection, a 5xx, ProviderDown) or ""
    (the provider answered — this video or request was the problem)."""
    if e is None or isinstance(e, (NotAsked, ContentTimeout)):
        return ""
    if isinstance(e, ProviderDown) or isinstance(e, (requests.Timeout, requests.ConnectionError, TimeoutError,
                                                      ConnectionError)):
        return "outage"
    msg = str(e)
    m = re.search(r"HTTP (\d{3})", msg)
    code = int(m.group(1)) if m else 0
    if code in (401, 402) or (code == 403 and (_KEY_REFUSED.search(msg) or "upload" in msg.lower())) or (
            code == 400 and re.search(r"API[_ ]KEY[_ ]INVALID|API key not valid", msg, re.I)):
        return "dead"
    # the provider no longer serves this route at all (kie 10-13: "The channel is not supported", retried 20 + 60 s on
    # every video): out for the rest of the run, like a refused key
    if _ROUTE_GONE.search(msg):
        return "dead"
    if code >= 500:
        return "outage"
    # A spent quota is not one video's problem. Gemini's free tier answers 429 "You exceeded your current quota" with
    # quotaId ...PerDay... and "retryDelay": "29709s": counted as an answer, the breaker never opened and every video
    # of the 10-13 render sat out 170 s on Gemini before OpenLux took it.
    #   "quota"  — gone for a long while (a per-day quota, a daily limit, a retry hint of 10 min or more): the breaker
    #              opens at once, until the hint (else FRONTIER_BREAKER_QUOTA_S), shared with every Frontier here;
    #   "outage" — a quota message without that (per minute): three in a row open it for the usual cooldown.
    if code == 429 or _QUOTA_TEXT.search(msg):
        if _QUOTA_LONG.search(msg) or retry_after(None, msg) >= 600:
            return "quota"
        if _QUOTA_TEXT.search(msg):
            return "outage"
    # An empty wallet (speed 10-23, FRONTIER_FAST_DEAD_LANES, on by default): the Concorde render of 10-22 walked ~100
    # videos each through OpenLux's 403 "user quota is not enough" and WaveSpeed's 400 "Insufficient credits. Please
    # top up" (a 360p copy fetched for every one first) — both counted as "the provider answered", 316 lane failures and
    # not one breaker. "wallet": skipped at once, shared with every Frontier here, and ONE call asks again after
    # FRONTIER_WALLET_RECHECK_S (300 s) — a wallet can be topped up mid-render (OpenLux came back at 14:14 and watched 39
    # videos in 110 s), so it is never a refused key for the rest of the run. Only a provider's own error says so: an
    # HTTP 400 / 403 body, or a gateway's error inside a 200 ("<host> said: ..."); never a model's answer quoted in
    # an error ("the shot log did not parse: ... Lehman Brothers ran out of credit ..." is that video's problem)
    if _fast("DEAD_LANES") and _WALLET.search(msg) and "did not parse" not in msg \
            and (code in (400, 403) or (code == 0 and " said: " in msg)):
        return "wallet"
    return ""


# (the exact texts of 10-22: OpenLux 'user quota is not enough', WaveSpeed 'Insufficient credits. Please top up your
# account to continue.'; the rest are the same messages other relays send)
_WALLET = re.compile(r"quota is not enough|user quota|insufficient (credits?|balance|funds|quota)|top up your|"
                     r"(balance|credits?) (is |are )?not enough|not enough (credits?|balance)|out of credits?", re.I)
_QUOTA_TEXT = re.compile(r"exceeded your current quota|RESOURCE_EXHAUSTED|quota exceeded|daily limit", re.I)
_ROUTE_GONE = re.compile(r"channel is not supported|model (is )?not supported|unsupported model|no available channel|"
                         r"model (has been )?(deprecated|discontinued|retired)", re.I)
_QUOTA_LONG = re.compile(r"PerDay|per[ _-]day|daily (limit|quota)|Daily limit reached|quota spent", re.I)


class Breaker:
    """One provider that keeps failing — timeouts, refused connections, 5xx, errors inside a 200 — is skipped for a
    while instead of being waited on call after call (a relay that hangs turned 900-second timeouts into hours):
    `fails` failures in a row open it for `cooldown` s, doubling on every trip up to `longest`; then ONE call tries it
    again (half-open) and a success closes it. A refused key (kill) stays out for the rest of the run. Any real
    answer, even a refusal of one video, counts as the provider being up. FRONTIER_FAST_BREAKERS=0: never opens."""

    def __init__(self, name: str, fails: int = 0, cooldown: float = 0.0, longest: float = 900.0):
        self.name = name
        self.fails = fails or max(1, int(_num_env("FRONTIER_BREAKER_FAILS", 3)))
        self.cooldown = cooldown or max(5.0, _num_env("FRONTIER_BREAKER_COOLDOWN_S", 120.0))
        self.longest = max(self.cooldown, longest)
        self._lock = threading.Lock()
        self.bad, self.until, self.trips, self.trial_until, self.since, self.dead = 0, 0.0, 0, 0.0, 0.0, ""
        self.trial = False
        self.quota_until, self._peeked = 0.0, 0.0
        self.qtrial_until = 0.0          # FRONTIER_FAST_DEAD_LANES: the one call asking again once a quota's time is up

    def _on(self) -> bool:
        return _fast("BREAKERS")

    def is_open(self) -> bool:
        return self._on() and bool(self.dead or (self.until and time.time() < self.until) or self.quota_left() > 0)

    def acquire(self, wait: bool = False) -> bool:
        """Whether a call may go to this provider now. Open: no — unless `wait` (the last lane a call has), which naps
        until the provider is tried again, for as long as the outage is younger than FRONTIER_OUTAGE_WAIT_S
        (default 900 s): a short outage costs a wait, a long one no longer stalls the whole film."""
        if not self._on():
            return True
        if self.quota_left() > 0:
            return False                               # a spent quota is never waited on, not even as the last lane
        cap = max(0.0, _num_env("FRONTIER_OUTAGE_WAIT_S", 900.0))
        with self._lock:                               # refused or resting from an outage: no quota trial claimed
            if self.dead or (not wait and self.until and (time.time() < self.until or time.time() < self.trial_until)):
                return False                           # (exactly what the loop below answers first)
        mine = self._quota_trial(wait, cap)
        if mine is None:
            return False                               # its time is up, and another call is asking it again right now
        logged = False
        while True:
            with self._lock:
                if self.dead:
                    self._give_back(mine)
                    return False
                now = time.time()
                if not self.until:
                    return True
                if now >= self.until and now >= self.trial_until:
                    self.trial_until = now + 960.0      # one trial call at a time; a lost trial frees it in 16 min
                    self.trial = True
                    return True
                left = (self.since + cap) - now
                nap = max(self.until, self.trial_until) - now
            if not wait or left <= 0:
                with self._lock:
                    self._give_back(mine)              # (the quota's trial never went: the next call may ask)
                return False
            if not logged:
                logged = True
                _event("breaker_wait", name=self.name, nap_s=round(min(nap, left), 1))
            time.sleep(max(0.5, min(nap, left, 15.0)))

    def _quota_trial(self, wait: bool = False, cap: float = None):
        """Once a spent quota's time is up, ONE call asks the provider again (half-open, FRONTIER_FAST_DEAD_LANES): the
        others keep skipping it until that call answers (ok() forgets the quota) or finds it still spent (spent() again).
        Without it every worker that had skipped the lane went at once when the time ran out — 16 WaveSpeed uploads of a
        360p copy each, every 5 minutes. `wait` (the last lane a call has): naps until that trial is decided instead of
        leaving the video unwatched, for at most `cap` s (FRONTIER_OUTAGE_WAIT_S, as an outage). A trial that never
        reports frees itself after FRONTIER_WALLET_TRIAL_S (300 s); acquire() gives it back at once when the call does
        not go after all (_give_back: an outage breaker open, a refused key).
        Returns None (skip it), 0.0 (no trial: go) or the trial's stamp (this call is the trial). 0 / no spent quota:
        every call goes, as before."""
        if not self.quota_until or not _fast("DEAD_LANES"):
            return 0.0
        end = time.time() + max(0.0, float(cap if cap is not None else _num_env("FRONTIER_OUTAGE_WAIT_S", 900.0)))
        while True:
            with self._lock:
                if not self.quota_until:
                    return 0.0                         # the trial answered: the quota is forgotten
                now = time.time()
                take = now >= self.qtrial_until
                if take:
                    self.qtrial_until = now + max(30.0, _num_env("FRONTIER_WALLET_TRIAL_S", 300.0))
                    stamp = self.qtrial_until
                nap = self.qtrial_until - now
            if take:
                _event("breaker_quota_trial", name=self.name)
                return stamp
            if not wait or self.quota_left() > 0 or now >= end:
                return None                            # (the trial found it still spent: skipped, as a spent quota is)
            time.sleep(max(0.5, min(nap, end - now, 5.0)))

    def _give_back(self, mine) -> None:
        """A quota trial this call claimed (_quota_trial's stamp) but never made: the next call may ask. (Lock held.)"""
        if mine and self.qtrial_until == mine:
            self.qtrial_until = 0.0

    def ok(self) -> None:
        with self._lock:
            was = bool(self.until)
            spent = bool(self.quota_until)
            self.bad, self.until, self.trips, self.trial_until, self.since = 0, 0.0, 0, 0.0, 0.0
            self.trial = False
            self.quota_until, self.qtrial_until = 0.0, 0.0
        if spent:
            _shared_put(self.name, 0.0, "")
        if was:
            _event("breaker_close", name=self.name)
            _say(f"    breaker: {self.name} answers again")

    def fail(self, why: str = "") -> None:
        if not self._on():
            return
        with self._lock:
            self.qtrial_until = 0.0              # a quota's trial call that hit an outage: no verdict on the wallet
            if self.until:
                if not self.trial:                # a call that left before it opened: nothing new about the provider
                    return
                self.trial, self.trial_until = False, 0.0       # the one trial call of an open breaker failed
            else:
                self.bad += 1
                if self.bad < self.fails:
                    return
            self.trips += 1
            cd = min(self.longest, self.cooldown * 2 ** (self.trips - 1))
            self.until = time.time() + cd
            self.since = self.since or time.time()
            self.bad = 0
        _event("breaker_open", name=self.name, cooldown_s=round(cd), trips=self.trips, why=str(why)[:160])
        _say(f"    breaker: {self.name} is failing ({' '.join(str(why).split())[:90]}) — skipped for {cd:.0f} s")

    def spent(self, why: str = "", wait_s: float = 0.0, wallet: bool = False) -> None:
        """A used-up quota: skipped at once — no three strikes, no waiting on it even as the last lane — until the
        provider said it comes back (else FRONTIER_BREAKER_QUOTA_S, default an hour), and every Frontier on this
        computer (another server, the next render) skips it too (~/.frontier/breakers.json). `wallet`: an empty wallet
        (failure_kind "wallet") — asked again after `wait_s`, by one call (_quota_trial)."""
        if not self._on():
            return
        cd = wait_s if wait_s and wait_s > 0 else _num_env("FRONTIER_BREAKER_QUOTA_S", 3600.0)
        cd = max(60.0, min(86400.0, float(cd)))
        why = " ".join(str(why).split())[:160]
        with self._lock:
            until = time.time() + cd
            if self.quota_until >= until - 60:
                return
            self.quota_until = until
            self.trial, self.trial_until = False, 0.0
            self.qtrial_until = 0.0
        _shared_put(self.name, until, why)
        _event("breaker_open", name=self.name, cooldown_s=round(cd), quota=True, why=why,
               **({"wallet": True} if wallet else {}))
        if wallet:
            _say(f"    breaker: {self.name} has no credit left ({why[:80]}) — skipped, one call asks again in "
                 f"{cd / 60:.0f} min; the next lane takes its calls")
            return
        _say(f"    breaker: {self.name} has used up its quota ({why[:80]}) — skipped for {cd / 60:.0f} min, "
             f"the next lane takes its calls")

    def quota_left(self) -> float:
        """Seconds this provider's spent quota keeps it out (0: not spent) — also when another Frontier found it."""
        now = time.time()
        if now - self._peeked > 20.0:                 # another process may have found it spent: look every 20 s
            self._peeked = now
            until = _shared_get(self.name)
            with self._lock:
                if until > self.quota_until:
                    self.quota_until = until
        return max(0.0, self.quota_until - now)

    def kill(self, why: str = "") -> None:
        if not self._on():
            return
        with self._lock:
            if self.dead:
                return
            self.dead = " ".join(str(why).split())[:160] or "refused"
        _event("breaker_dead", name=self.name, why=self.dead)
        _say(f"    breaker: {self.name} refused this key ({self.dead[:90]}) — not asked again in this run")

    def release(self) -> None:
        """A trial call that ended without a verdict on the provider (it never reached it): the next one may try."""
        with self._lock:
            self.trial, self.trial_until = False, 0.0
            self.qtrial_until = 0.0

    def record(self, e=None) -> None:
        """The outcome of one call: e=None (it answered), else what it raised (failure_kind decides)."""
        kind = failure_kind(e)
        if kind == "dead":
            self.kill(str(e))
        elif kind == "wallet":
            self.spent(str(e), _num_env("FRONTIER_WALLET_RECHECK_S", 300.0), wallet=True)
        elif kind == "quota":
            self.spent(str(e), retry_after(None, str(e)))
        elif kind == "outage":
            self.fail(str(e) if not isinstance(e, (requests.Timeout, requests.ConnectionError)) else type(e).__name__)
        else:
            self.ok()


_BREAKERS: dict = {}
_SHARED_BREAKERS = Path(os.environ.get("FRONTIER_BREAKERS_FILE") or (Path.home() / ".frontier" / "breakers.json"))
_SHARED_LOCK = threading.Lock()


def _shared_all() -> dict:
    try:
        d = json.loads(_SHARED_BREAKERS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _shared_get(name: str) -> float:
    """Until when another Frontier (or an earlier render) found this provider's quota spent; 0: it did not."""
    row = _shared_all().get(name) or {}
    try:
        until = float(row.get("until") or 0)
    except (TypeError, ValueError):
        return 0.0
    return until if until > time.time() else 0.0


def _shared_put(name: str, until: float, why: str) -> None:
    """Remember a spent quota for every Frontier on this computer (until=0 forgets it). Never fails the caller."""
    try:
        with _SHARED_LOCK:
            d = {k: v for k, v in _shared_all().items()
                 if isinstance(v, dict) and float(v.get("until") or 0) > time.time()}
            if until > time.time():
                d[name] = {"until": round(until), "why": str(why)[:200], "at": round(time.time())}
            else:
                d.pop(name, None)
            _SHARED_BREAKERS.parent.mkdir(parents=True, exist_ok=True)
            tmp = _SHARED_BREAKERS.with_name(_SHARED_BREAKERS.name + f".tmp-{os.getpid()}-{threading.get_ident()}")
            tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
            tmp.replace(_SHARED_BREAKERS)
    except (OSError, ValueError, TypeError):
        pass


def breaker(name: str) -> Breaker:
    """The breaker of one provider, shared by everything in this process that calls it (the watcher, footjudge,
    the soundbites): "gemini", "openlux", "algrow", "algrow-search", "wavespeed", "kie", "archive", "youtube-api"."""
    with _BR_LOCK:
        b = _BREAKERS.get(name)
        if b is None:
            b = _BREAKERS[name] = Breaker(name)
        return b


def through(who: str, call):
    """call() through the breaker of provider `who` (raises at once while it is open or its key was refused; counts
    the outcome). FRONTIER_FAST_BREAKERS=0: straight through."""
    br = breaker(who)
    if not br.acquire():
        raise RuntimeError(f"{who} is skipped for now (it keeps failing)")
    try:
        out = call()
    except Exception as e:                                     # noqa: BLE001 - counted, then raised as before
        br.release() if isinstance(e, NotAsked) else br.record(e)
        raise
    br.ok()
    return out


def _timeout(read: float):
    """requests' timeout: with the breakers on a dead host is noticed in 20 s (connect) — the read keeps its time."""
    return (20.0, read) if _fast("BREAKERS") else read


def _read_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def _next_utc_midnight() -> float:
    now = time.time()
    return (now // 86400 + 1) * 86400


def _pacific_now():
    """Now on Google's quota clock (midnight Pacific); a fixed UTC-8 where the zone database is missing (Windows
    without tzdata) — an hour off at worst."""
    import datetime
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("America/Los_Angeles"))
    except Exception:                                          # noqa: BLE001
        return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-8)))


def _next_pacific_midnight() -> float:
    import datetime
    now = _pacific_now()
    return (now.replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)).timestamp()


def day_blocked(key: str) -> str:
    """Why a provider is out for the rest of its day on this machine ("" = it is not): an Algrow daily limit, a spent
    YouTube API quota — kept in ~/.frontier/day_limits.json so the next job does not knock again."""
    if not _fast("BREAKERS"):
        return ""
    d = _read_json(_FRONTIER_HOME / "day_limits.json").get(key) or {}
    try:
        return str(d.get("why") or "limit") if float(d.get("until") or 0) > time.time() else ""
    except (TypeError, ValueError, AttributeError):
        return ""


def day_block(key: str, until: float, why: str) -> None:
    if not _fast("BREAKERS"):
        return
    def live(v):
        try:
            return isinstance(v, dict) and float(v.get("until") or 0) > time.time()
        except (TypeError, ValueError):
            return False
    with _BR_LOCK:
        f = _FRONTIER_HOME / "day_limits.json"
        d = {k: v for k, v in _read_json(f).items() if live(v)}
        d[key] = {"until": float(until), "why": " ".join(str(why).split())[:160]}
        _write_json(f, d)
    _event("day_block", key=key, until=round(float(until)), why=" ".join(str(why).split())[:160])
    _say(f"    {key}: daily limit reached ({' '.join(str(why).split())[:80]}) — not asked again until "
         f"{time.strftime('%H:%M', time.localtime(until))}")


_DOOR = collections.Counter()      # yt-dlp runs of this process by kind: count and seconds (door / slot waits included)


def _door_note(what: str, t0: float) -> None:
    """One yt-dlp run done: counted, and a slow one (YT_SLOW_CALL_S, default 30 s — a wait for a door slot, a stall)
    logged as an event."""
    s = time.time() - t0
    with _BR_LOCK:
        _DOOR[what + "_n"] += 1
        _DOOR[what + "_s"] += s
    if s >= _num_env("YT_SLOW_CALL_S", 30.0):
        _event("ytdlp_slow", what=what, s=round(s, 1))


def _door_since(before: dict) -> dict:
    with _BR_LOCK:
        now = dict(_DOOR)
    return {k: round(v - before.get(k, 0), 1) for k, v in now.items() if v - before.get(k, 0)}


# speed 10-23 (F-P14, diagnostics only): where a cut's time goes outside the yt-dlp door. Concorde 10-22 cut 27-29 clips
# a minute in every phase while the door slots sat a third busy: 18 workers at 28 a minute is ~38.6 s a cut in the worker
# against 8.0 s of yt-dlp (Little's law) — the rest is untimed (the post-slot queue, the scene/text-band decodes, the
# encode, the info probe, Wagami's try). FRONTIER_CUT_TIMERS=0: not counted.
_CUT_T = collections.Counter()      # cut-path phases of this process: count and seconds


def _cut_t(what: str, t0: float) -> float:
    """One phase of a cut done (since `t0`): counted in _CUT_T; returns the time now (the next phase's start)."""
    now = time.time()
    if (os.environ.get("FRONTIER_CUT_TIMERS") or "1").strip() != "0":
        with _BR_LOCK:
            _CUT_T[what + "_n"] += 1
            _CUT_T[what + "_s"] += now - t0
    return now


def _cut_t_since(before: dict) -> dict:
    with _BR_LOCK:
        now = dict(_CUT_T)
    return {k: round(v - before.get(k, 0), 1) for k, v in now.items() if v - before.get(k, 0)}


# ── F3: a cut holds a yt-dlp slot only while yt-dlp runs; its local ffmpeg work has its own, smaller pool ──────────
# Measured 2026-10-10: a section download takes ~7 s (median), the whole cut_clip 22.6 s — ~15 s of scene detection,
# text-band frames and a libx264 encode ran while the cut held one of only 2 workers (_pool(6) with YT_WORKERS=2), so
# the door sat idle two thirds of the time. FRONTIER_FAST_CUT_POOL=1 (default): a cutting pool of cut_workers()
# threads, at most cut_doors() of them inside yt-dlp at once (the old _pool(6)), at most post_slots() doing local
# ffmpeg (cpus.pool('cuts'): 3 on a Mac, up to 4) with the heavy ffmpeg runs at nice 10. 0: _pool(6) workers that do
# both, as before.
_GATES: dict = {}
_NICE: list = []


def _gate(name: str, size: int):
    """The process-wide semaphore `name` of `size` slots (a new size — YT_WORKERS changed — is a new semaphore)."""
    size = max(1, int(size))
    with _BR_LOCK:
        g = _GATES.get((name, size))
        if g is None:
            g = _GATES[(name, size)] = threading.BoundedSemaphore(size)
        return g


def _proxied() -> bool:
    """On the residential proxy (each video its own exit address), not one fixed proxy."""
    return _proxy_on() and not _env("YTDLP_PROXY")


def cut_doors() -> int:
    """yt-dlp runs the cut path may have going at once in this process: what take()'s pool had (_pool(6)) — on the
    residential proxy up to FRONTIER_PROXY_WORKERS (each run from its own address), at most 16; on a YTDLP_PROXIES
    list one per proxy in it (a fixed home address asked a dozen things at once is the one YouTube refuses)."""
    n = _proxy_list_n()
    return _pool(min(16, n) if n else 16 if _proxied() else 6)


def post_slots() -> int:
    """Cuts whose local ffmpeg work (scene cuts, text bands, the encode) may run at once: cpus.pool('cuts') — with the
    lighter cut (Frontier 6 speed, 10-16: no yt-dlp re-encode, our encode veryfast on 2 threads, FRONTIER_FAST_CUT_SLOTS=1
    with FRONTIER_FAST_CUT_ENC) cpus.pool('cuts', light=True): 6 on a 12-core Mac, 5 on a 10-core mini (3 and 2
    before). FRONTIER_POOL_CUTS=N still decides."""
    try:
        import cpus
    except Exception:                                          # noqa: BLE001 - cpus.py missing: the Mac's number
        return max(1, min(3, (os.cpu_count() or 4) // 4))
    try:
        if _fast("CUT_SLOTS") and _fast("CUT_ENC"):
            try:
                return max(1, int(cpus.pool("cuts", light=True)))
            except TypeError:                                  # an older cpus.py: its own number
                pass
        return max(1, int(cpus.pool("cuts")))
    except Exception:                                          # noqa: BLE001
        return max(1, min(3, (os.cpu_count() or 4) // 4))


def cut_workers() -> int:
    """Threads of a cutting pool (fetch_clips' take(), footjudge's replacement rounds): the yt-dlp slots plus the
    post-processing slots, at most 8 — FRONTIER_FAST_CUT_POOL=0: _pool(6), as before."""
    if not _fast("CUT_POOL"):
        return _pool(6)
    return max(1, min(20 if _proxied() else 8, cut_doors() + post_slots()))


class _Slot:
    """One slot of a gate for the length of a `with` (FRONTIER_FAST_CUT_POOL=0: no gate at all); a wait longer than
    YT_SLOW_CALL_S (30 s) is an event (cut_door_wait / cut_post_wait)."""

    def __init__(self, gate: str, size_fn, what: str = ""):
        self.gate, self.size_fn, self.what, self.sem = gate, size_fn, what, None

    def __enter__(self):
        if not _fast("CUT_POOL"):
            return self
        self.sem = _gate(self.gate, self.size_fn())
        t0 = time.time()
        self.sem.acquire()
        w = time.time() - t0
        if w >= _num_env("YT_SLOW_CALL_S", 30.0):
            _event(f"cut_{self.gate}_wait", what=self.what, s=round(w, 1))
        return self

    def __exit__(self, *exc):
        if self.sem is not None:
            self.sem.release()
            self.sem = None
        return False


def _door_slot(what: str = "cut") -> _Slot:
    """A yt-dlp slot of the cut path: held for the yt-dlp run only (the section download, or its info probe)."""
    return _Slot("door", cut_doors, what)


def _post_slot(what: str = "cut") -> _Slot:
    """A local post-processing slot of the cut path (no yt-dlp inside)."""
    return _Slot("post", post_slots, what)


def _nice(cmd: list) -> tuple:
    """(cmd, subprocess kwargs) for a heavy local ffmpeg of the cut path: at nice 10 (Windows: below-normal priority),
    so cuts never starve a render's Chromium or the voice; FRONTIER_FAST_CUT_POOL=0 or no `nice` binary: as is."""
    if not _fast("CUT_POOL"):
        return list(cmd), {}
    if os.name == "nt":
        flag = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        return list(cmd), ({"creationflags": flag} if flag else {})
    if not _NICE:
        _NICE.append(shutil.which("nice") or "")
    return ([_NICE[0], "-n", "10"] + list(cmd) if _NICE[0] else list(cmd)), {}


# ── F5 / N10 (Frontier 6): footage memory shared by every job on this machine ─────────────────────────────────────
# Measured 2026-10-11 on the Kim-day pair: the Polish cut told the Czech cut's story sentence for sentence and still
# spent 198 awake minutes on footage — its beats planned by Claude again, ~310 videos watched (the Czech catalog was
# linked by hand), every shot picked, cut through the yt-dlp door and judged again. FRONTIER_FAST_STORY_CACHE=1
# (default): a shot log any job made of a video is reused (~/.frontier/footage/catalog), a clip already cut under the
# same rules is cloned instead of cut again (~/.frontier/footage/clips, at most FRONTIER_CLIP_CACHE_GB), a search asked
# lately gets its answer again (FRONTIER_SEARCH_CACHE_H), and a language version of a story finished earlier (the
# "story source", story_source()) hands over its beats' searches and its picks wherever the sentences align — every
# clip is still judged against its own sentence by footjudge. 0: as before.
# FRONTIER_FAST_NEG_CACHE=1 (default, N10): what came back empty is remembered for FRONTIER_NEG_CACHE_DAYS (7) — a
# search without a result, a shot the cut rules drop for its own picture (burned-in text, crop, darkness, no clean
# stretch), an Archive search without a film, a video without captions — and not asked again. A refusal, a timeout or
# a failed download is never remembered. 0: as before.
CLIP_CACHE_V = 1                 # bump when cut_clip's output changes for the same inputs: every cached clip is cut again
_MEM = collections.Counter()     # what the memory saved in this process (fetch_clips logs the difference per job)
_SHARE: dict = {}                # job folder name -> the story's other versions, whose used moments count as its own
_SIB: dict = {}                  # (str(work), vid, start, end) -> (path, dur, meta): a clip the story source already cut
_STORY: dict = {}                # (str(job), script hash) -> the story source found for it in this process (or None)


def _foot_home() -> Path:
    """Where the footage memory lives: FRONTIER_FOOTAGE_CACHE, else ~/.frontier/footage."""
    v = (os.environ.get("FRONTIER_FOOTAGE_CACHE") or "").strip()
    return Path(v).expanduser() if v else _FRONTIER_HOME / "footage"


def _hash(*parts) -> str:
    import hashlib
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _mem(what: str, n: int = 1) -> None:
    with _BR_LOCK:
        _MEM[what] += n


class _Store:
    """Keyed entries in one append-only JSONL file under _foot_home(): read once per process, then only what other
    processes appended since; one line per put; compacted when dead lines outnumber the live ones. Two processes
    writing at once can only make one of them do the work again — never give a wrong answer."""

    def __init__(self, name: str, most: int = 20000):
        self.name, self.most = name, most
        self.lock = threading.Lock()
        self.data, self.path, self.off, self.lines = {}, None, 0, 0

    def _sync(self) -> Path:
        p = _foot_home() / f"{self.name}.jsonl"
        try:
            size = p.stat().st_size
        except OSError:
            size = 0
        if p != self.path or size < self.off:          # another folder (tests), or compacted by another process
            self.data, self.path, self.off, self.lines = {}, p, 0, 0
        if size > self.off:
            try:
                with open(p, "rb") as f:
                    f.seek(self.off)
                    chunk = f.read(size - self.off)
            except OSError:
                return p
            end = chunk.rfind(b"\n") + 1               # a line still being written is read next time
            for raw in chunk[:end].splitlines():
                try:
                    row = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                if isinstance(row, dict) and "k" in row:
                    self.lines += 1
                    if row.get("v") is None:
                        self.data.pop(row["k"], None)
                    else:
                        self.data.pop(row["k"], None)
                        self.data[row["k"]] = row      # re-inserted: the most recently written go last
            self.off += end
        return p

    def get(self, key: str):
        with self.lock:
            self._sync()
            row = self.data.get(key)
        if not row or (row.get("until") and float(row["until"]) < time.time()):
            return None
        return row.get("v")

    def rows(self) -> list:
        with self.lock:
            self._sync()
            return list(self.data.values())

    def put(self, key: str, value, ttl_s: float = 0.0) -> None:
        now = time.time()
        row = {"k": key, "v": value, "t": round(now, 1)}
        if ttl_s > 0:
            row["until"] = round(now + ttl_s, 1)
        with self.lock:
            p = self._sync()
            try:
                p.parent.mkdir(parents=True, exist_ok=True)
                with open(p, "ab") as f:
                    f.write((json.dumps(row, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
            except OSError:
                return
            self.data.pop(key, None)
            if value is not None:
                self.data[key] = row
            if self.lines > max(2000, 3 * len(self.data)) or len(self.data) > self.most:
                self._compact(p, now)

    def _compact(self, p: Path, now: float) -> None:
        live = [r for r in self.data.values() if not (r.get("until") and float(r["until"]) < now)][-self.most:]
        tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            with open(tmp, "wb") as f:
                for r in live:
                    f.write((json.dumps(r, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
            tmp.replace(p)
            self.data = {r["k"]: r for r in live}
            self.off, self.lines = p.stat().st_size, len(live)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass


_NEG = _Store("negative", 50000)
_SEARCHES = _Store("searches", 20000)
_CLIPS = _Store("clips", 20000)
_STORIES = _Store("stories", 2000)
_HEIGHTS = _Store("heights", 100000)


# ── N10: negative results ─────────────────────────────────────────────────────────────────────────────────────────
def _neg_days() -> float:
    return max(0.0, _num_env("FRONTIER_NEG_CACHE_DAYS", 7.0))


def known_empty(kind: str, *key):
    """N10 — {"why": ...} when `kind` asked with `key` (a search, a cut, an Archive search, a video's captions) came
    back empty within FRONTIER_NEG_CACHE_DAYS on this machine, else None. FRONTIER_FAST_NEG_CACHE=0: always None."""
    if not _fast("NEG_CACHE") or _neg_days() <= 0:
        return None
    v = _NEG.get(f"{kind}:{_hash(*key)}")
    if isinstance(v, dict):
        _mem(f"empty_{kind}")
        return v
    return None


def remember_empty(kind: str, *key, why: str = "") -> None:
    """N10 — `kind` asked with `key` came back empty for a reason that will not change by asking again (never a
    refusal, a timeout or a failed download)."""
    if not _fast("NEG_CACHE") or _neg_days() <= 0:
        return
    _NEG.put(f"{kind}:{_hash(*key)}", {"why": " ".join(str(why).split())[:160]}, ttl_s=_neg_days() * 86400)


# ── F5: searches ──────────────────────────────────────────────────────────────────────────────────────────────────
def search_memory(where: str, q: str, n: int):
    """The raw rows of the same search asked on this machine lately (FRONTIER_SEARCH_CACHE_H, default 72 h — a
    language version asks its sister's searches word for word), [] when it is known to find nothing (N10), else None."""
    k = " ".join(str(q).lower().split())
    if _fast("STORY_CACHE") and _num_env("FRONTIER_SEARCH_CACHE_H", 72.0) > 0:
        v = _SEARCHES.get(_hash(where, k, int(n)))
        if isinstance(v, list) and v:
            _mem("search_hit")
            return [dict(x) for x in v if isinstance(x, dict)]
    if known_empty("search", where, k, int(n)) is not None:
        return []
    return None


def search_keep(where: str, q: str, n: int, rows: list, sure_empty: bool = False) -> None:
    """Remember a search's raw rows (before the blocklist and the title rules, which may change), or — `sure_empty`:
    the search engine answered and found nothing — that it finds nothing."""
    k = " ".join(str(q).lower().split())
    if rows:
        h = _num_env("FRONTIER_SEARCH_CACHE_H", 72.0)
        if _fast("STORY_CACHE") and h > 0:
            _SEARCHES.put(_hash(where, k, int(n)), [dict(x) for x in rows if isinstance(x, dict)][:50], ttl_s=h * 3600)
    elif sure_empty:
        remember_empty("search", where, k, int(n), why="no result")


# ── F5: shot logs ─────────────────────────────────────────────────────────────────────────────────────────────────
def _union(spans) -> list:
    out = []
    for a, b in sorted((float(x[0]), float(x[1])) for x in spans or [] if len(x) >= 2 and float(x[1]) > float(x[0])):
        if out and a <= out[-1][1] + 0.5:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _covers(have, want) -> bool:
    """Whether the logged stretches `have` hold at least 90 % of every stretch asked for (`want`; None = the whole
    video, which only a whole log holds)."""
    if not want:
        return False
    got = _union(have)
    for a, b in want:
        a, b = float(a), float(b)
        inside = sum(max(0.0, min(b, y) - max(a, x)) for x, y in got)
        if inside < 0.9 * (b - a) - 1.0:
            return False
    return True


def _catalog_from_memory(vid: str, cat: Path, spans=None, cfg: dict = None) -> bool:
    """A shot log another job on this machine made of this video, copied into this job's catalog: a whole log for
    any request, a log of stretches when it holds the stretches asked for. Not when this job moved its own old log
    aside to watch the video again (catalog_v1), nor a log without the flags a strict title watches again for."""
    if not _fast("STORY_CACHE") or cat.exists() or (cat.parent.parent / "catalog_v1" / cat.name).exists():
        return False
    d = _read_json(_foot_home() / "catalog" / cat.name)
    if not d.get("shots") or (d.get("spans") and not _covers(d["spans"], spans)):
        return False
    if isinstance(cfg, dict) and cfg.get("rewatch_flagless") and not flagged(d):
        return False
    _write_json(cat, d)
    if cat.exists():
        _mem("catalog_hit")
        return True
    return False


def _catalog_to_memory(name: str, data: dict) -> None:
    """A fresh shot log into the machine's catalog: a whole log replaces a log of stretches; logs of other stretches
    of one video are merged."""
    if not _fast("STORY_CACHE") or not isinstance(data, dict) or not data.get("shots"):
        return
    g = _foot_home() / "catalog" / name
    old = _read_json(g)
    if data.get("spans") and old.get("shots"):
        if not old.get("spans"):
            return                                     # a whole log already holds every stretch
        have = _union(old["spans"])
        new = [s for s in data["shots"] if isinstance(s, dict)
               and not any(a - 0.5 <= _sec(s.get("start")) <= b + 0.5 for a, b in have)]
        data = dict(old, spans=[list(x) for x in old["spans"]] + [list(x) for x in data["spans"]],
                    shots=sorted([s for s in old["shots"] if isinstance(s, dict)] + new, key=lambda s: _sec(s.get("start"))))
    _write_json(g, data)
    _catalog_prune()


_PRUNED: set = set()


def _catalog_prune() -> None:
    """Once per process: the machine's catalog kept under FRONTIER_CATALOG_CACHE_MB (400), the oldest logs out."""
    d = _foot_home() / "catalog"
    if str(d) in _PRUNED:
        return
    _PRUNED.add(str(d))
    cap = _num_env("FRONTIER_CATALOG_CACHE_MB", 400.0) * 1e6
    try:
        files = [(f.stat().st_mtime, f.stat().st_size, f) for f in d.glob("*.json")]
    except OSError:
        return
    total = sum(s for _, s, _ in files)
    for _, s, f in sorted(files, key=lambda x: x[0]):
        if total <= 0.8 * cap:
            break
        try:
            f.unlink()
            total -= s
        except OSError:
            pass


# ── F5: cut clips ─────────────────────────────────────────────────────────────────────────────────────────────────
def _clone(src: Path, dst: Path, copy: bool = True) -> bool:
    """dst as a copy of src: an APFS clone on a Mac (no disk used until one of them changes), else a plain copy
    (`copy`=False: no plain copy — False when no clone could be made); written aside and moved in, so a reader never
    sees half a file."""
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.{threading.get_ident()}.part")
    try:
        if tmp.exists():
            tmp.unlink()
        done = False
        if sys.platform == "darwin":
            try:
                import ctypes
                lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
                done = lib.clonefile(os.fsencode(str(src)), os.fsencode(str(tmp)), 0) == 0
            except Exception:                                  # noqa: BLE001 - a plain copy below
                done = False
        if not done:
            if not copy:
                return False
            shutil.copyfile(str(src), str(tmp))
        tmp.replace(dst)
        return True
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return False


def _clip_key(vid: str, start: float, end: float, logo: bool, min_s: float, corner: str, cfg, kind: str) -> str:
    """Everything a cut depends on: the moment, the logo / corner / shortest length it was asked with, the shot's kind
    (it picks the floor) and the title's cut rules (floors, text check, band zoom) — a clip cut under other rules is
    never reused."""
    q = cfg if is_v2(cfg) else None
    rules = ({k: q.get(k) for k in ("min_height", "strict_text", "text_check", "band_zoom", "flagless_small")}
             if q else None)
    return _hash("clip", CLIP_CACHE_V, _RULES_V, W, H, FPS, str(vid), round(float(start), 2), round(float(end), 2),
                 bool(logo), round(float(min_s), 2), str(corner or ""), str(kind or ""), rules)


def _jsonable(meta) -> dict:
    out = {}
    for k, v in (meta or {}).items():
        try:
            json.dumps(v)
            out[k] = v
        except (TypeError, ValueError):
            continue
    return out


def _clip_from_memory(key: str, work: Path, vid: str, start: float, end: float, dest: Path, meta: dict):
    """The clip for `key` without cutting it: a shot known to fail the cut rules (N10) -> 0.0 with its reason; a clip
    the machine's clip cache holds, or one the story source already cut (identical rules) -> cloned to dest, its
    length. None: it has to be cut."""
    neg = known_empty("cut", key)
    if neg is not None:
        meta.update({str(neg.get("field") or "neg"): str(neg.get("why") or "known to fail")})
        return 0.0
    if not _fast("STORY_CACHE"):
        return None
    v = _CLIPS.get(key)
    if isinstance(v, dict) and v.get("f"):
        f = _foot_home() / "clips" / str(v["f"])
        if f.exists() and _clone(f, dest):
            meta.update(v.get("meta") or {})
            _CLIPS.put(key, v)                       # used again: the last to go
            _mem("clip_hit")
            return float(v.get("dur") or 0.0)
    sib = _SIB.get((str(work), str(vid), round(float(start), 2), round(float(end), 2)))
    if sib and Path(sib[0]).exists() and _clone(Path(sib[0]), dest):
        meta.update(sib[2] or {})
        _mem("clip_story")
        _clip_to_memory(key, dest, float(sib[1]), meta)
        return float(sib[1])
    return None


_CLIP_PUTS = collections.Counter()


def _clip_to_memory(key: str, dest: Path, got: float, meta: dict) -> None:
    """A finished cut into the machine's memory: a clip into the clip cache (an LRU of FRONTIER_CLIP_CACHE_GB, 3 by
    default; only as an APFS clone — a clip that would be a real copy (Windows, a pod, a job on another volume) is not
    kept unless FRONTIER_CLIP_CACHE_COPY=1; nothing new while the disk has under FRONTIER_CLIP_CACHE_FREE_GB, 10, free,
    and then the cache shrinks to a quarter of its cap; not a clip cut from a download under 720 lines), a shot the
    rules dropped for its own picture into the negative cache (a 'source NNNp under the floor' is YouTube's mood, not
    the shot's, and so is 'cropped to N lines' from a download under 1080 lines: a sharper serve may pass)."""
    if got <= 0:
        why, field = str(meta.get("why") or ""), "why"
        if not why:
            why, field = str(meta.get("neg") or ""), "neg"
        if why.startswith("cropped") and int(meta.get("src_h") or 0) < 1080:
            return              # the crop's lines follow the format YouTube served this time
        if why and not why.startswith("source") and _fast("NEG_CACHE") and _neg_days() > 0:
            _NEG.put(f"cut:{_hash(key)}", {"why": why[:160], "field": field}, ttl_s=_neg_days() * 86400)
        return
    cap = _num_env("FRONTIER_CLIP_CACHE_GB", 3.0) * 1e9
    if not _fast("STORY_CACHE") or cap <= 0 or not dest.exists():
        return
    if 0 < int(meta.get("src_h") or 0) < 720:
        return              # YouTube may have served a low format this time (bot-check pressure): cut it again later
    d = _foot_home() / "clips"
    try:
        d.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(str(d)).free < _num_env("FRONTIER_CLIP_CACHE_FREE_GB", 10.0) * 1e9:
            _clip_evict(d, cap, to=0.25)    # a disk this full: the cache gives space back, the oldest clips first
            return
        f = d / f"{key}.mp4"
        if not _clone(dest, f, copy=_num_env("FRONTIER_CLIP_CACHE_COPY", 0) > 0):
            return
        _CLIPS.put(key, {"f": f.name, "dur": round(float(got), 3), "size": f.stat().st_size, "meta": _jsonable(meta)})
    except OSError:
        return
    with _BR_LOCK:
        _CLIP_PUTS[str(d)] += 1
        due = _CLIP_PUTS[str(d)] % 25 == 1
    if due:
        _clip_evict(d, cap)


def _clip_evict(d: Path, cap: float, to: float = 0.85) -> None:
    """The clip cache back under `to` (85 %) of its cap, the least recently used first; files no entry names (a
    process that died between the copy and the index line) go after an hour."""
    rows = sorted(_CLIPS.rows(), key=lambda r: float(r.get("t") or 0))
    total = sum(int((r.get("v") or {}).get("size") or 0) for r in rows)
    if to < 0.85 and total > to * cap:
        _say(f"    footage memory: disk under the free-space floor — clip cache shrunk to {to * cap / 1e9:.2f} GB")
    for r in rows:
        if total <= to * cap:
            break
        v = r.get("v") or {}
        try:
            (d / str(v.get("f") or "")).unlink()
        except OSError:
            pass
        total -= int(v.get("size") or 0)
        _CLIPS.put(r["k"], None)
    named = {str((r.get("v") or {}).get("f") or "") for r in _CLIPS.rows()}
    try:
        for f in d.glob("*.mp4"):
            if f.name not in named and time.time() - f.stat().st_mtime > 3600:
                f.unlink()
    except OSError:
        pass


# ── F5: the story source — a language version of the same story, finished earlier ──────────────────────────────
def _fold(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "").lower().replace("ł", "l"))
    return "".join(c for c in s if not unicodedata.combining(c))


def _title_slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _fold(s)).strip("-")[:72].strip("-")


def _paras(script: str) -> list:
    """The script's paragraphs (beats_of splits on the same line breaks), whitespace folded."""
    return [" ".join(p.split()) for p in re.split(r"\n+", script or "") if p.strip()]


def _digits(text: str) -> list:
    return re.findall(r"\d+", str(text or ""))


def _gc_align(a: list, b: list, da: list = None, db: list = None, r: float = 0.0) -> list:
    """Gale-Church alignment of two sequences of texts given by their lengths in characters — `a` the story source's,
    `b` this job's — in order: [(source indices, own indices, cost)] groups of 1:1, 2:1, 1:2, 2:2, 3:1, 1:3 or a
    lone item on either side (1:0 / 0:1). A translation keeps the order of its sentences and roughly their length
    ratio; `da` / `db` (the digits each item holds — years, figures) make a pairing that disagrees on them cost more;
    `r`: the length ratio of the whole scripts (else this stretch's own, which an added sentence would skew)."""
    n, m = len(a), len(b)
    if not n or not m:
        return []
    r = r or (sum(b) or 1.0) / (sum(a) or 1.0)
    pa, pb = [0.0], [0.0]
    for x in a:
        pa.append(pa[-1] + x)
    for x in b:
        pb.append(pb[-1] + x)
    moves = ((1, 1, 0.0), (1, 0, 3.5), (0, 1, 3.5), (2, 1, 2.3), (1, 2, 2.3), (2, 2, 4.0), (3, 1, 4.6), (1, 3, 4.6))
    inf = float("inf")
    cost = [[inf] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            c0 = cost[i][j]
            if c0 == inf:
                continue
            for di, dj, prior in moves:
                i2, j2 = i + di, j + dj
                if i2 > n or j2 > m:
                    continue
                c = prior
                if di and dj:
                    la, lb = pa[i2] - pa[i], pb[j2] - pb[j]
                    delta = (lb - la * r) / math.sqrt(max(1.0, la * r) * 6.8)
                    c += delta * delta / 2.0
                    if da is not None and db is not None:
                        xa = sorted(d for k in range(i, i2) for d in da[k])
                        xb = sorted(d for k in range(j, j2) for d in db[k])
                        if xa != xb:
                            c += 3.0
                if c0 + c < cost[i2][j2]:
                    cost[i2][j2] = c0 + c
                    back[i2][j2] = (i, j, c)
    out, i, j = [], n, m
    while (i, j) != (0, 0):
        pi, pj, c = back[i][j]
        out.append((list(range(pi, i)), list(range(pj, j)), c))
        i, j = pi, pj
    return out[::-1]


def _locate(paras: list, texts: list) -> list:
    """The paragraph each beat text sits in (in order; None when it cannot be found)."""
    out, p = [], 0
    for t in texts:
        t = " ".join(str(t or "").split())
        at = None
        for probe in (t[:60], t[:25]):
            if not probe:
                continue
            for k in range(p, len(paras)):
                if probe in paras[k]:
                    at = k
                    break
            if at is not None:
                break
        out.append(at)
        if at is not None:
            p = at
    return out


GROUP_MAX_COST = 6.5          # a beat pairing that costs more is not trusted (its lengths or figures disagree)


def story_map(src_script: str, src_texts: list, script: str, texts: list) -> dict:
    """{own beat index: [story source beat indices]} for this job's beats (`texts`, from `script`) against the story
    source's (`src_texts`, from `src_script`): paragraphs aligned first (a translation keeps them), then the beats
    inside each paired paragraph group. A beat whose paragraph has no partner, or whose pairing costs more than
    GROUP_MAX_COST, is left out — it is planned and picked as before."""
    sp, np_ = _paras(src_script), _paras(script)
    sl, nl = _locate(sp, src_texts), _locate(np_, texts)
    ratio = (sum(len(x) for x in np_) or 1.0) / (sum(len(x) for x in sp) or 1.0)
    if not sp or not np_ or sum(x is None for x in sl) > 0.1 * max(1, len(sl)) \
            or sum(x is None for x in nl) > 0.1 * max(1, len(nl)):
        groups = [(list(range(len(src_texts))), list(range(len(texts))))]
    else:
        groups = []
        for ia, ib, c in _gc_align([len(x) for x in sp], [len(x) for x in np_], [_digits(x) for x in sp],
                                   [_digits(x) for x in np_], ratio):
            if ia and ib and c <= GROUP_MAX_COST + 2.0:
                sa, sb = set(ia), set(ib)
                groups.append(([k for k, x in enumerate(sl) if x in sa], [k for k, x in enumerate(nl) if x in sb]))
    out = {}
    for ga, gb in groups:
        if not ga or not gb:
            continue
        for ia, ib, c in _gc_align([len(str(src_texts[k])) for k in ga], [len(str(texts[k])) for k in gb],
                                   [_digits(src_texts[k]) for k in ga], [_digits(texts[k]) for k in gb], ratio):
            if ia and ib and c <= GROUP_MAX_COST:
                for k in ib:
                    out[gb[k]] = [ga[x] for x in ia]
    return out


def _job_title(j: Path) -> str:
    try:
        return (j / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        return ""


def _story_candidates(job: Path) -> list:
    """Finished jobs that could be this story's other language versions: the machine's story registry, and the job
    folders next to this one (<root>/<channel>/_work/<job>) changed in the last 45 days with literal needs."""
    me = str(Path(job).resolve())
    seen, out = set(), []

    def add(p):
        try:
            p = Path(p).resolve()
        except OSError:
            return
        if str(p) == me or str(p) in seen:
            return
        seen.add(str(p))
        if (p / "youtube" / "needs.json").exists() and (p / "script.txt").exists():
            out.append(p)
    for r in _STORIES.rows():
        add(r.get("k"))
    try:
        root = Path(job).resolve().parent.parent.parent
        near = sorted(root.glob("*/_work/*/youtube/needs.json"), key=lambda f: -f.stat().st_mtime)[:80]
        for f in near:
            if time.time() - f.stat().st_mtime < 45 * 86400:
                add(f.parent.parent)
    except OSError:
        pass
    return out


def _story_links(job: Path) -> tuple:
    """(paths, names, title slug) this job is explicitly linked to: FRONTIER_STORY_SOURCE (job folders), YT_SHARE_WITH
    (job folder names), the source title of a language version (AUTOSTYLE_SOURCE_TITLE or job/source_title.txt)."""
    paths = [Path(x.strip()).expanduser() for x in re.split(r"[,;" + re.escape(os.pathsep) + r"]",
                                                            os.environ.get("FRONTIER_STORY_SOURCE") or "") if x.strip()]
    names = {x.strip() for x in (os.environ.get("YT_SHARE_WITH") or "").split(",") if x.strip()}
    src = (os.environ.get("AUTOSTYLE_SOURCE_TITLE") or "").strip()
    if not src:
        try:
            src = (Path(job) / "source_title.txt").read_text(encoding="utf-8").strip().splitlines()[0]
        except (OSError, IndexError):
            src = ""
    return paths, names, _title_slug(src) if src else ""


def _structure(s_script: str, script: str) -> dict:
    """How much two scripts look like one story told in two languages: the share of paragraphs paired one to one
    ("one"), the mean cost of those pairings ("cost", Gale-Church: 0.05-0.45 for the measured CZ/PL pairs, 1.5-2.3
    for unrelated films of the same channels), and how alike their figures run ("digits": 0.95-1.0 against
    0.06-0.19; "nd": how many figures there are to compare)."""
    import difflib
    sp, np_ = _paras(s_script), _paras(script)
    g = _gc_align([len(x) for x in sp], [len(x) for x in np_], [_digits(x) for x in sp], [_digits(x) for x in np_])
    one = [c for ia, ib, c in g if len(ia) == 1 and len(ib) == 1]
    sd, nd = _digits(s_script), _digits(script)
    dr = difflib.SequenceMatcher(None, sd, nd, autojunk=False).ratio() if sd and nd else (0.0 if sd or nd else 1.0)
    return {"one": len(one) / max(1, len(sp), len(np_)), "cost": sum(one) / max(1, len(one)), "digits": dr,
            "nd": len(sd) + len(nd)}


def _looks_translated(st: dict, linked: bool) -> bool:
    """A linked version must still pair half its paragraphs one to one at a mean cost under 1.5; any other job four in
    five of them (0.8) under 1.0, with its figures (years, numbers) in the same order when there are six or more."""
    if linked:
        return st["one"] >= 0.5 and st["cost"] <= 1.5
    if st["nd"] >= 6 and st["digits"] < 0.7:
        return False
    return st["one"] >= 0.8 and st["cost"] <= 1.0


def _story_score(src: Path, script: str, texts: list, lit: bool) -> tuple:
    """(share of this job's beats — or paragraphs — the story source aligns, beat map) or (0, {})."""
    try:
        s_script = (src / "script.txt").read_text(encoding="utf-8")
        s_needs = json.loads((src / "youtube" / "needs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0.0, {}
    if lit and texts and is_literal(s_needs):
        m = story_map(s_script, [str(x.get("text") or "") for x in s_needs if isinstance(x, dict)], script, texts)
        return len(m) / max(1, len(texts)), m
    sp, np_ = _paras(s_script), _paras(script)
    good = sum(len(ib) for ia, ib, c in _gc_align([len(x) for x in sp], [len(x) for x in np_],
                                                   [_digits(x) for x in sp], [_digits(x) for x in np_])
               if ia and ib and c <= GROUP_MAX_COST)
    return good / max(1, len(np_)), {}


def story_source(engine, job: Path, title: str, script: str, texts: list = None, lit: bool = True) -> dict:
    """F5 — the language version of this story finished earlier on this machine, or None:
    {"job": its folder, "score": share of this job's beats it aligns, "map": {own beat: [its beats]} (literal footage),
    "kin": every version that matched}. Explicitly linked versions (FRONTIER_STORY_SOURCE, YT_SHARE_WITH, a source
    title) count from a third of the beats aligned; any other recent job only when its script has the same paragraphs
    and figures and FRONTIER_STORY_MIN_SHARE (0.6) of the beats align (FRONTIER_FAST_STORY_AUTO=0: links only).
    Found once per job and script in a process. FRONTIER_FAST_STORY_CACHE=0: None."""
    if not _fast("STORY_CACHE") or not script:
        return None
    key = (str(job), _hash(script, list(texts or []), bool(lit)))
    if key in _STORY:
        return _STORY[key]
    found = None
    try:
        found = _find_story(engine, Path(job), script, list(texts or []), lit)
    except Exception as e:                                     # noqa: BLE001 - footage as before
        _log(engine, f"  story memory: not used — {type(e).__name__}: {str(e)[:100]}")
    _STORY[key] = found
    return found


def _find_story(engine, job: Path, script: str, texts: list, lit: bool) -> dict:
    paths, names, slug = _story_links(job)
    me = Path(job).resolve()
    cands = _story_candidates(job)
    have, linked = {str(c) for c in cands}, set()
    for p in paths:
        try:
            p = p.resolve()
        except OSError:
            continue
        if p != me and (p / "youtube" / "needs.json").exists() and (p / "script.txt").exists():
            if str(p) not in have:
                cands.insert(0, p)
                have.add(str(p))
            linked.add(str(p))
    for c in cands:
        if c.name in names or (slug and _title_slug(_job_title(c)) == slug):
            linked.add(str(c))
    auto = _fast("STORY_AUTO")
    np_ = _paras(script)
    got = []
    for c in cands:
        is_link = str(c) in linked
        if not is_link and (not auto or len(np_) < 6):
            continue
        try:
            s_script = (c / "script.txt").read_text(encoding="utf-8")
        except OSError:
            continue
        sp = _paras(s_script)
        if not is_link and abs(len(sp) - len(np_)) > max(2, int(0.1 * len(np_))):
            continue                                   # cheap first: another paragraph count is another film
        if not _looks_translated(_structure(s_script, script), is_link):
            continue
        score, m = _story_score(c, script, texts, lit)
        need = 0.3 if str(c) in linked else _num_env("FRONTIER_STORY_MIN_SHARE", 0.6)
        if score >= need:
            n_clips = 0
            try:
                n_clips = len(json.loads((c / "youtube" / "clips.json").read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                pass
            got.append((score, n_clips, c, m))
    if not got:
        return None
    got.sort(key=lambda x: (-round(x[0], 2), -x[1]))
    score, n_clips, c, m = got[0]
    _log(engine, f"  story memory: {c.name} ({_job_title(c)[:50]!r}) tells this story — {score:.0%} of the "
                 f"{'beats' if m else 'paragraphs'} align" + (" (linked)" if str(c) in linked else ""))
    _event("story_source", source=c.name, share=round(score, 3), linked=str(c) in linked, kin=len(got))
    return {"job": c, "score": score, "map": m, "kin": [x[2] for x in got]}


def story_answers(engine, job: Path, title: str, script: str, texts: list) -> dict:
    """F5 for plan_beats — {beat index: an answer as Claude would give it} for the beats that align with the story
    source's literal beats: its mode, subject, person, need and searches (two source beats in one: the first one's,
    with the searches of both). {} without a story source."""
    st = story_source(engine, job, title, script, texts, True)
    if not st or not st.get("map"):
        return {}
    try:
        s_needs = [x for x in json.loads((Path(st["job"]) / "youtube" / "needs.json").read_text(encoding="utf-8"))
                   if isinstance(x, dict)]
    except (OSError, ValueError, TypeError):
        return {}
    out = {}
    for k, srcs in st["map"].items():
        xs = [s_needs[i] for i in srcs if 0 <= int(i) < len(s_needs)]
        if not xs or not (0 <= int(k) < len(texts)):
            continue
        qs = list(dict.fromkeys(str(q) for x in xs for q in (x.get("qs") or [x.get("q"), x.get("q2")]) if q))[:4]
        x0 = xs[0]
        out[int(k)] = {"b": int(k), "mode": str(x0.get("mode") or "literal"), "subject": str(x0.get("subject") or ""),
                       "person": str(x0.get("person") or ""), "need": str(x0.get("need") or ""), "queries": qs}
    if out:
        _event("story_beats", source=Path(st["job"]).name, reused=len(out), beats=len(texts))
    return out


def _story_line(src_line: str, src_text: str, text: str) -> str:
    """The words a reused pick's sentence starts with in this language: the sentence of this beat at the same place
    as the source line's sentence in the source beat (the edit finds the shot's moment on the voice by them)."""
    split = lambda t: [x.strip() for x in re.split(r"(?<=[.!?…])\s+", str(t or "")) if x.strip()]
    ss, ns = split(src_text), split(text)
    if not ns:
        return " ".join(str(text or "").split()[:6])
    toks = lambda t: re.findall(r"[a-z0-9]+", _fold(t))
    want = toks(src_line)[:6]
    idx = 0
    for k, s in enumerate(ss):
        if want and toks(s)[:len(want)] == want:
            idx = k
            break
    if len(ss) != len(ns) and ss:
        idx = int(round(idx * (len(ns) - 1) / max(1, len(ss) - 1)))
    return " ".join(ns[min(idx, len(ns) - 1)].split()[:6])


def story_open(engine, job: Path, title: str, script: str, needs: list, stamp: str, lit: bool) -> dict:
    """F5 in fetch_clips — with a story source: its shot logs copied into this job's catalog (what each video SHOWS
    does not depend on the language), its used moments shared (youtube_used.json), and — literal footage — its picks
    for every aligned beat: {"picks": {w: [(vid, start, end, line, row)]}, "info": {vid: {title, channel}}, "source"}.
    Its cut clips are cloned instead of cut again when both jobs cut under the same rules (clips.stamp). None: no
    story source (or FRONTIER_FAST_STORY_CACHE=0)."""
    texts = [str(x.get("text") or "") for x in needs] if lit else []
    st = story_source(engine, job, title, script, texts, lit)
    if not st:
        return None
    src, ydir = Path(st["job"]), Path(job) / "youtube"
    _SHARE[Path(job).name] = {Path(k).name for k in st.get("kin") or [src]}
    copied = 0
    for kin in [src] + [Path(k) for k in st.get("kin") or [] if Path(k) != src]:
        try:
            files = sorted((kin / "youtube" / "catalog").glob("*.json"))
        except OSError:
            files = []
        for f in files:
            dst = ydir / "catalog" / f.name
            if dst.exists():
                continue
            d = _read_json(f)
            if d.get("shots"):
                _write_json(dst, d)
                copied += 1
    out = {"source": src, "picks": {}, "info": {}}
    rows = []
    if lit and st.get("map"):
        try:
            rows = [r for r in json.loads((src / "youtube" / "clips.json").read_text(encoding="utf-8"))
                    if isinstance(r, dict) and r.get("video")]
        except (OSError, ValueError):
            rows = []
    try:
        s_needs = json.loads((src / "youtube" / "needs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s_needs = []
    s_text = {int(x.get("w") or 0): str(x.get("text") or "") for x in s_needs if isinstance(x, dict)}
    same_rules = _stamp_ok(src / "youtube" / "clips.stamp", stamp)
    by_src = collections.defaultdict(list)
    for r in rows:
        by_src[int(r.get("w") or 0)].append(r)
    # one source beat may stand for two of this job's beats (a sentence split differently): its picks are shared out
    # in their order, the first ones to the first beat
    takers = collections.defaultdict(list)
    w_of = [int(x.get("w") or 0) for x in needs]
    for pos, srcs in sorted(st["map"].items()):
        for sw in srcs:
            takers[int(sw)].append(int(pos))
    for sw, ws in takers.items():
        mine = sorted(by_src.get(sw, []), key=lambda r: (int(r.get("order") or 0), float(r.get("t") or 0)))
        for k, r in enumerate(mine):
            pos = ws[min(len(ws) - 1, k * len(ws) // max(1, len(mine)))]
            if pos >= len(w_of):
                continue
            out["picks"].setdefault(w_of[pos], []).append((str(r["video"]), float(r.get("start") or 0),
                                                           float(r.get("end") or 0),
                                                           _story_line(str(r.get("line") or ""), s_text.get(sw, ""),
                                                                       texts[pos]), r))
            out["info"].setdefault(str(r["video"]), {"id": str(r["video"]), "title": str(r.get("title") or ""),
                                                     "channel": str(r.get("channel") or "")})
            if same_rules and r.get("path") and Path(str(r["path"])).exists():
                meta = {k: r[k] for k in ("eff_h", "src_h") if r.get(k)}
                _SIB[(str(ydir), str(r["video"]), round(float(r.get("start") or 0), 2),
                      round(float(r.get("end") or 0), 2))] = (str(r["path"]), float(r.get("dur") or 0), meta)
    if lit and st.get("map") and _tok("VERDICT_CACHE"):
        # token diet (footjudge's verdict cache): a beat that tells a source beat in this language also looks its
        # verdicts up by the source's own words — the same moment under the same sentence was judged there already
        for pos, srcs in st["map"].items():
            sw_ = " ".join(s_text.get(int(k), "") for k in srcs).strip()
            if sw_ and 0 <= int(pos) < len(needs) and isinstance(needs[int(pos)], dict):
                needs[int(pos)]["_story_text"] = sw_
    n_p = sum(len(v) for v in out["picks"].values())
    _log(engine, f"  story memory: {copied} shot log(s) taken from {src.name}"
                 + (f"; {len(out['picks'])} of {len(needs)} beats take its {n_p} pick(s) — judged again here"
                    + ("" if same_rules else " (other cut rules: cut again)") if out["picks"] else ""))
    _event("story_open", source=src.name, logs=copied, beats=len(out["picks"]), picks=n_p, clone=bool(same_rules))
    try:
        (ydir / "story.json").write_text(json.dumps({"source": str(src), "share": round(float(st["score"]), 3),
                                                     "beats": len(out["picks"]), "picks": n_p, "logs": copied},
                                                    indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return out


def story_chosen(story: dict, needs: list, info: dict, notes: dict) -> list:
    """The story source's picks as this job's [(need, vid, start, end, text, line)]: only a shot this job's own rules
    still find usable in its log (the logged text flag and corner come from there)."""
    if not story or not story.get("picks"):
        return []
    by_w = {int(x["w"]): x for x in needs}
    out, lost = [], 0
    for w, picks in sorted(story["picks"].items()):
        need = by_w.get(int(w))
        if need is None:
            continue
        for vid, s, e, line, r in picks:
            u = next((u for u in (info.get(vid) or {}).get("usable") or []
                      if abs(float(u["start"]) - s) < 0.05 and abs(float(u["end"]) - e) < 0.05), None)
            if u is None:
                lost += 1
                continue
            text = u.get("text", "none") + (f"@{u['logo']}" if u.get("logo") else "")
            out.append((need, vid, float(u["start"]), float(u["end"]), text, line))
            if notes is not None and (r.get("match") or r.get("why")):
                notes[(vid, float(u["start"]), float(u["end"]))] = {"match": str(r.get("match") or ""),
                                                                    "why": str(r.get("why") or "")[:120]}
    if lost:
        _say(f"    story memory: {lost} of the source's pick(s) are not usable under this job's rules — left out")
    return out


def story_note(job: Path, title: str, lit: bool) -> None:
    """This job's footage is done: it may be the story source of a later language version."""
    if _fast("STORY_CACHE"):
        _STORIES.put(str(Path(job).resolve()), {"title": str(title or "")[:160], "lit": bool(lit)})


def _soundbites_early(engine, job: Path, style: str) -> None:
    """N8 — soundbites.early(): the script-only half of the interview-clip pass (who the film is about, the videos
    that say it, the montage and quote cuts) starts with the footage, while the voice is still being recorded;
    cinema.after_voice then only places the clips on the finished voice. FRONTIER_FAST_SOUNDBITES_EARLY=0: as before."""
    if not _fast("SOUNDBITES_EARLY") or not (HERE / "soundbites.py").exists():
        return
    try:
        import soundbites
        if hasattr(soundbites, "early"):
            soundbites.early(engine, job, style)
    except Exception as e:                                     # noqa: BLE001 - after_voice does it all then
        _log(engine, f"  soundbites: not started early — {type(e).__name__}: {str(e)[:100]}")


def memory_since(before: dict) -> dict:
    with _BR_LOCK:
        now = dict(_MEM)
    return {k: v - before.get(k, 0) for k, v in now.items() if v - before.get(k, 0)}


# ── N1: Algrow's search waits a "too many" out instead of handing it to yt-dlp's door ────────────────────────────
_DAILY_RE = re.compile(r"daily|per day|/day\b|today", re.I)


def algrow_search(q: str, n: int = 12) -> list:
    """Algrow's YouTube search: its raw results, or None when Algrow cannot answer now (no key, its daily limit, an
    open breaker, a 429 that outlasts YT_SEARCH_WAIT_S — default 180 s) — then the caller uses yt-dlp's own search.
    A 429 is waited out (the server's hint, else a growing wait): every yt-dlp search goes through the same 2-slot
    door the cuts need. FRONTIER_FAST_SEARCH_WAIT=0: one try, and anything but a 200 goes to yt-dlp, as before."""
    key = _env("ALGROW_API_KEY")
    if not key:
        return None
    fast = _fast("SEARCH_WAIT")
    br = breaker("algrow-search")
    if fast and (day_blocked("algrow:search") or not br.acquire()):
        return None
    bo = Backoff("Algrow search", budget=_num_env("YT_SEARCH_WAIT_S", 180.0), legacy=(), base=5.0, cap=60.0)
    while True:
        try:
            r = requests.get(f"{ALGROW}/api/search", params={"q": q, "type": "video", "limit": n},
                             headers={"Authorization": f"Bearer {key}"}, timeout=_timeout(45) if fast else 45)
        except requests.RequestException as e:
            if fast:
                br.record(e)
                _event("search_fallback", provider="algrow", why=type(e).__name__)
            return None
        if r.status_code == 429 and fast:
            if _DAILY_RE.search(r.text or ""):
                day_block("algrow:search", _next_utc_midnight(), f"Algrow search: {(r.text or '')[:100]}")
                br.ok()
                return None
            if bo.wait(r):
                continue
            br.fail("still 429 after the wait")
            _event("search_fallback", provider="algrow", why="429")
            return None
        if not r.ok:
            if fast:
                br.record(RuntimeError(f"Algrow search HTTP {r.status_code}: {(r.text or '')[:120]}"))
                _event("search_fallback", provider="algrow", why=f"HTTP {r.status_code}")
            return None
        try:
            got = list(r.json().get("results") or [])
        except (ValueError, AttributeError, TypeError):
            if fast:
                br.fail("answer was not JSON")
            return None
        if fast:
            br.ok()
        return got


# ── Frontier 6 speed (10-16): Wagami's YouTube data API (wagami.py, WAGAMI_API_KEY) ──────────────────────────────
# Measured on the Mac mini's 15.7-minute film (10-16): 188 searches took 5.9 minutes — Algrow answered "too many" with
# ~50 s hints — and the PL run's 56 yt-dlp height probes took 119 s through the residential proxy. Wagami answers a
# search in ~1.5 s and the heights, durations, chapters and caption languages of 50 videos in one call, without YouTube
# seeing this computer. FRONTIER_FAST_WAGAMI=1 (default, with a key): the searches, the candidates' heights and
# plan_focus's captions come from Wagami first; whatever it cannot answer goes the old way (Algrow, yt-dlp).
# FRONTIER_FAST_WAGAMI=0 (or no key): exactly as before.
_WMETA: dict = {}                    # video id -> Wagami's metadata of it (this process): heights, languages, chapters
_WMETA_KEEP = ("id", "title", "channel", "duration", "max_height", "resolutions", "chapters", "caption_langs",
               "auto_caption_langs", "audio_languages", "availability", "age_limit", "is_short")
_WCOUNT = collections.Counter()      # what Wagami answered in this process (searches, metadata, captions, fallbacks)


def _wagami():
    """wagami.py when it can be asked now (a key, FRONTIER_FAST_WAGAMI on, not refused / out of quota), else None."""
    if not _fast("WAGAMI"):
        return None
    try:
        import wagami
    except ImportError:
        return None
    try:
        return wagami if wagami.enabled() else None
    except Exception:                                          # noqa: BLE001 - the old path
        return None


def wagami_search(q: str, n: int = 12):
    """[{id, title, duration, channel}] from Wagami's YouTube search (Shorts and live streams left out), or None when
    Wagami cannot answer now — the caller then asks Algrow / yt-dlp as before. A 429 is waited out for at most
    WAGAMI_SEARCH_WAIT_S (20 s): the old search is quicker than a longer wait."""
    w = _wagami()
    if w is None:
        return None
    try:
        items = w.search(q, limit=max(1, min(100, int(n or 12))), kind="video",
                         budget=_num_env("WAGAMI_SEARCH_WAIT_S", 20.0), timeout=_num_env("WAGAMI_SEARCH_TIMEOUT_S", 30.0))
    except Exception as e:                                     # noqa: BLE001 - Algrow / yt-dlp take it
        with _BR_LOCK:
            _WCOUNT["search_fallback"] += 1
        _event("search_fallback", provider="wagami", why=str(getattr(e, "kind", "") or type(e).__name__)[:40])
        return None
    with _BR_LOCK:
        _WCOUNT["searches"] += 1
    rows = []
    for v in items:
        if v.get("is_short") or v.get("live") in (True, "is_live", "live", "upcoming", "is_upcoming"):
            continue
        try:
            dur = float(v.get("duration") or 0)
        except (TypeError, ValueError):
            dur = 0.0
        rows.append({"id": str(v["id"]), "title": str(v.get("title") or ""), "duration": dur,
                     "channel": str(v.get("channel") or "")})
    return rows


def _search_workers() -> int:
    """Searches at once: _pool(4) — yt-dlp's search leaves from the machine's one address; with Wagami answering (no
    yt-dlp) WAGAMI_SEARCH_WORKERS (4, the key's calls-at-once cap). A search Wagami cannot answer still reaches yt-dlp
    at most _pool(4) at a time (search() gates it). With the search split (_split_ok): Wagami's slots + yt-dlp's."""
    base = _pool(4)
    if _wagami() is None:
        return base
    n = max(base, int(_num_env("WAGAMI_SEARCH_WORKERS", 4)))
    if _split_ok():
        n = max(n, _wagami_slots() + _pool(4))
    return n


# ── footage express (10-21, FRONTIER_FAST_SEARCH_SPLIT): the searches split between Wagami and yt-dlp ──────────────────
# Measured on the PL film of 10-17 (82 searches): 182-204 s on a key of 2 calls at once (4.4 s a search, some 21-29 s
# while the key was asked 4 at once), while yt-dlp's flat search through the residential proxy answered in 2.3-4.0 s;
# of Wagami's top 5 videos yt-dlp's 12 held 29 of 40 (both are YouTube's own search). A search that finds every Wagami
# slot taken by other searches goes to yt-dlp — only while yt-dlp leaves from a proxy (YTDLP_PROXY_FIRST, a refusal's
# fallback, YTDLP_PROXY: never more yt-dlp calls from the Mac's own address); refused, failed, empty or its lanes busy:
# Wagami takes it as before.
_WS = {"busy": 0}                  # Wagami searches under way in this process


def _wagami_slots() -> int:
    w = _wagami()
    try:
        return max(1, int(w.calls_at_once())) if w is not None else 0
    except Exception:                                          # noqa: BLE001 - an older wagami.py
        return 2


def _split_ok() -> bool:
    return _fast("SEARCH_SPLIT") and _wagami() is not None and bool(ytdlp()) and _proxy_on()


def _split_search(q: str, n: int):
    """yt-dlp's flat search for `q` while Wagami's slots are busy: [{id, title, duration, channel}], or None (its lanes
    busy too, refused, failed, nothing found: Wagami then)."""
    gate = _gate("ytsearch", _pool(4))
    if not gate.acquire(blocking=False):
        return None
    try:
        t_ = time.time()
        p = subprocess.run(ytdlp() + ["--flat-playlist", "--no-warnings", "-j", f"ytsearch{n}:{q}"],
                           capture_output=True, text=True, timeout=60)
        _door_note("search", t_)
    except (subprocess.TimeoutExpired, OSError):
        return None
    finally:
        gate.release()
    if p.returncode != 0 or _REFUSED_RE.search(p.stderr or ""):
        return None
    rows = []
    for line in p.stdout.splitlines():
        try:
            v = json.loads(line)
        except ValueError:
            continue
        if v.get("id"):
            rows.append({"id": v["id"], "title": v.get("title") or "", "duration": float(v.get("duration") or 0),
                         "channel": v.get("channel") or v.get("uploader") or ""})
    if rows:
        with _BR_LOCK:
            _WCOUNT["search_split"] += 1
    return rows or None


def _search_split_or_wagami(q: str, n: int):
    """search()'s first engine: Wagami while one of its slots is free, else yt-dlp (_split_search), else Wagami after
    all (it waits for a slot). None: neither answered (Algrow / yt-dlp's own search then, as before)."""
    split = _split_ok()
    with _BR_LOCK:
        go_y = split and _WS["busy"] >= _wagami_slots()
    if go_y:
        got = _split_search(q, n)
        if got is not None:
            return got
    with _BR_LOCK:
        _WS["busy"] += 1
    try:
        return wagami_search(q, n)
    finally:
        with _BR_LOCK:
            _WS["busy"] -= 1


def wagami_meta(vids) -> dict:
    """{video id: Wagami's metadata} for YouTube ids (Archive films and anything else are left out) — wagami.videos:
    25 to a batch while the key's 2 batches a day last, then one by one (10-19) — remembered in this process; {} when
    Wagami cannot be asked. A video it could not read is simply missing."""
    w = _wagami()
    ids = [v for v in dict.fromkeys(str(x) for x in vids or ()) if _YT_ID.match(v)]
    if w is None or not ids:
        return {}
    with _BR_LOCK:
        todo = [v for v in ids if v not in _WMETA]
    if todo:
        try:
            got = w.videos(todo, budget=_num_env("WAGAMI_META_WAIT_S", 30.0),
                           timeout=_num_env("WAGAMI_META_TIMEOUT_S", 60.0))
        except Exception as e:                                 # noqa: BLE001 - yt-dlp probes them as before
            _event("wagami_meta_failed", n=len(todo), why=str(getattr(e, "kind", "") or type(e).__name__)[:40])
            got = {}
        with _BR_LOCK:
            if len(_WMETA) > 20000:                    # a server that runs for weeks: the oldest half goes
                for k in list(_WMETA)[:10000]:
                    _WMETA.pop(k, None)
            for v, it in (got or {}).items():
                if isinstance(it, dict) and not it.get("error"):
                    _WMETA[str(v)] = {k: it[k] for k in _WMETA_KEEP if k in it}
            _WCOUNT["meta"] += sum(1 for v in todo if v in _WMETA)
    with _BR_LOCK:
        return {v: _WMETA[v] for v in ids if v in _WMETA}


def wagami_heights(vids, cfg: dict = None, engine=None) -> dict:
    """{video id: the tallest picture it offers} from Wagami's metadata, for the candidates whose height then need not
    be probed with yt-dlp (FRONTIER_FAST_WAGAMI). A title with its own floors (look.youtube.min_height, judged by
    YouTube's quality label) leaves a height under its highest floor to the probe: a 1920x804 film may read 804 here and
    is a 1080p video by its label. {} without Wagami."""
    meta = wagami_meta(vids)
    if not meta:
        return {}
    fl = (cfg or {}).get("min_height") if isinstance(cfg, dict) else None
    top = max([int(v or 0) for v in fl.values()] or [0]) if isinstance(fl, dict) else 0
    out = {}
    for v, it in meta.items():
        try:
            h = int(it.get("max_height") or max([int(x) for x in it.get("resolutions") or []] or [0]))
        except (TypeError, ValueError):
            h = 0
        if h <= 0 or (top and h < top):
            continue
        out[v] = h
    if out:
        _log(engine, f"  heights: {len(out)} of {len(meta)} candidates read from Wagami — not probed with yt-dlp")
    return out


def _wagami_captions(vid: str, original: bool = False):
    """[(second, words)] of a YouTube video's captions from Wagami — English first, then the video's own language (its
    Wagami metadata; `original`: its own language first) — [] when Wagami says it has none, None when Wagami cannot
    answer (yt-dlp then). A "busy" answer (YouTube slow behind Wagami) is not waited on: yt-dlp is quicker then."""
    w = _wagami()
    if w is None or not _YT_ID.match(str(vid)):
        return None
    meta = _WMETA.get(str(vid))
    if meta is None and original:
        meta = wagami_meta([vid]).get(str(vid))
    meta = meta or {}
    own = []
    for lang in list(meta.get("audio_languages") or []) + list(meta.get("caption_langs") or []):
        lang = str(lang or "").split("-")[0].strip().lower()
        if lang and lang not in own:
            own.append(lang)
    langs = (own + ["en"]) if original else (["en"] + own)
    langs = list(dict.fromkeys(langs))[:3]
    none_ = 0
    for lang in langs:
        try:
            c = w.captions(vid, lang, budget=_num_env("WAGAMI_CAPTIONS_WAIT_S", 10.0),
                           timeout=_num_env("WAGAMI_CAPTIONS_TIMEOUT_S", 40.0), wait_busy=False)
        except Exception as e:                                 # noqa: BLE001
            if getattr(e, "kind", "") in ("not_found", "unavailable"):
                none_ += 1
                continue
            with _BR_LOCK:
                _WCOUNT["captions_fallback"] += 1
            return None
        rows = []
        for x in c.get("lines") or []:
            try:
                rows.append((round(float(x.get("t") or 0), 1), " ".join(str(x.get("text") or "").split())))
            except (TypeError, ValueError):
                continue
        rows = [r for r in rows if r[1]]
        if rows:
            with _BR_LOCK:
                _WCOUNT["captions"] += 1
            return rows
        none_ += 1
    # "none" only when its metadata agrees (no caption track at all); anything else is asked of yt-dlp
    has = bool(meta.get("caption_langs")) or bool(meta.get("auto_caption_langs"))
    return [] if none_ and meta and not has else None


def wagami_note(engine, before: dict = None) -> None:
    """One log line: what Wagami answered for this job (searches, metadata, captions, fallbacks)."""
    with _BR_LOCK:
        now = dict(_WCOUNT)
    d = {k: v - (before or {}).get(k, 0) for k, v in now.items() if v - (before or {}).get(k, 0)}
    if d:
        _event("wagami", **d)
        _log(engine, "  Wagami: " + ", ".join(f"{k.replace('_', ' ')} {n}" for k, n in sorted(d.items())))


# ── F4: HD or SD from the YouTube Data API instead of a yt-dlp probe of every candidate ─────────────────────────
YT_DATA_API = "https://www.googleapis.com/youtube/v3/videos"
_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def _api_units(units: int) -> bool:
    """Count YouTube Data API quota units against today's budget on this machine (YOUTUBE_API_DAILY_UNITS, default
    9000 of Google's 10,000 a day; the day as Google counts it, midnight Pacific). False: the budget is spent."""
    budget = int(_num_env("YOUTUBE_API_DAILY_UNITS", 9000))
    day = _pacific_now().strftime("%Y-%m-%d")
    with _BR_LOCK:
        f = _FRONTIER_HOME / "youtube_api_units.json"
        d = _read_json(f)
        try:
            used = int(d.get("units") or 0) if d.get("day") == day else 0
        except (TypeError, ValueError):
            used = 0
        if used + units > budget:
            return False
        _write_json(f, {"day": day, "units": used + units})
    return True


def _google_reason(r) -> str:
    try:
        e = (r.json() or {}).get("error") or {}
        errs = e.get("errors") or []
        return str((errs[0] or {}).get("reason") or e.get("status") or "") if errs else str(e.get("status") or "")
    except Exception:                                          # noqa: BLE001
        return ""


def definitions(ids) -> dict:
    """{YouTube id: "hd" | "sd"} from the YouTube Data API (videos.list part=contentDetails: 50 ids a call, 1 quota
    unit a call) — {} without YOUTUBE_API_KEY or with FRONTIER_FAST_YT_DATA_API=0; an id the API does not return
    (private, removed) and every id after a refusal, a spent quota or an outage is simply left out, so its height
    is probed with yt-dlp as before. Never raises. The key travels in a header, never in a URL."""
    out = {}
    try:
        _definitions(ids, out)
    except Exception as e:                                     # noqa: BLE001 - the probe is the fallback
        _event("yt_data_api_error", err=type(e).__name__)
    return out


def _definitions(ids, out: dict) -> None:
    key = _env("YOUTUBE_API_KEY")
    if not key or not _fast("YT_DATA_API"):
        return
    ids = [i for i in dict.fromkeys(str(x) for x in ids or ()) if _YT_ID.match(i)]
    br = breaker("youtube-api")
    calls = 0
    why = day_blocked("youtube-api")
    for k in range(0, len(ids) if not why else 0, 50):
        batch = ids[k:k + 50]
        if not _api_units(1):
            _say("    YouTube Data API: today's unit budget (YOUTUBE_API_DAILY_UNITS) is spent — heights are probed")
            _event("yt_data_api_budget", asked=len(ids))
            break
        if not br.acquire():
            break
        bo = Backoff("YouTube Data API", budget=30.0, legacy=(), base=2.0, cap=15.0)
        r = None
        while True:
            calls += 1
            try:
                r = requests.get(YT_DATA_API, params={"part": "contentDetails", "id": ",".join(batch),
                                                      "fields": "items(id,contentDetails/definition)"},
                                 headers={"x-goog-api-key": key, "Accept": "application/json"}, timeout=(10, 30))
            except requests.RequestException as e:
                br.record(e)
                r = None
                break
            if ((r.status_code in (429, 500, 503) and _reason_ok(r)) or _google_reason(r) in _YT_RATE) \
                    and bo.wait(r) and _api_units(1):
                continue
            break
        if r is None:
            continue
        if r.ok:
            try:
                items = list((r.json() or {}).get("items") or [])
            except (ValueError, AttributeError, TypeError):
                br.fail("answer was not JSON")
                continue
            br.ok()
            for it in items:
                d = str(((it or {}).get("contentDetails") or {}).get("definition") or "").lower()
                if d in ("hd", "sd") and it.get("id"):
                    out[str(it["id"])] = d
            continue
        reason = _google_reason(r)
        if reason in ("quotaExceeded", "dailyLimitExceeded", "dailyLimitExceededUnreg"):
            day_block("youtube-api", _next_pacific_midnight(), f"YouTube Data API {reason}")
            break
        if reason in _YT_RATE:                      # still too fast after the waits: these ids are probed
            br.fail(f"YouTube Data API {reason}")
            continue
        if r.status_code in (400, 401, 403):
            br.kill(f"YouTube Data API HTTP {r.status_code} {reason}".strip())
            _say("    YOUTUBE_API_KEY was refused — check that the key is valid and the YouTube Data API v3 is enabled "
                 "for its project; heights are probed with yt-dlp")
            break
        br.record(RuntimeError(f"YouTube Data API HTTP {r.status_code}"))
    _event("yt_data_api", asked=len(ids), calls=calls, hd=sum(1 for v in out.values() if v == "hd"),
           sd=sum(1 for v in out.values() if v == "sd"), blocked=why or "")


_YT_RATE = ("rateLimitExceeded", "userRateLimitExceeded")


def _reason_ok(r) -> bool:
    """A 403/429 that is the daily quota is not waited out (it lasts till midnight); a rate limit or a 5xx is."""
    return _google_reason(r) not in ("quotaExceeded", "dailyLimitExceeded", "dailyLimitExceededUnreg")


def hd_by_api(vids, ydir: Path, cfg: dict, engine=None, info: dict = None) -> dict:
    """F4 — {video id: 720} for the candidates whose height need not be probed with yt-dlp before watching: what the
    YouTube Data API calls "hd" (720 lines or more; YOUTUBE_API_KEY), and — without a key, or for an id the API did not
    answer — what has a maxres thumbnail on YouTube's image CDN (thumb_hd, FRONTIER_FAST_THUMB_HD: no key, no yt-dlp
    door; 90 % agreement measured on 80 videos, so such a video is probed again before it is cut: _THUMB_ONLY). Both
    answers are remembered per video on this machine for 30 days (~/.frontier/footage/heights.jsonl). Probed as before:
    an "sd" video (480p and 360p look the same to the API, and the 480 rule needs the real height), one without a
    maxres thumbnail, one whose info file is already on disk (free to read), every video when the title's floor is
    above 720 lines, and (`info`: the search rows by id) one longer than FOCUS_WHOLE_S — plan_focus reads its captions
    from its info file, and making that file there would run yt-dlp in plan_focus's own pool, outside the YT_WORKERS
    cap of the probe pool. FRONTIER_FAST_YT_DATA_API=0 and FRONTIER_FAST_THUMB_HD=0: {} (all probed)."""
    api_ok, thumb_ok = _fast("YT_DATA_API"), _fast("THUMB_HD")
    if not ((api_ok and _env("YOUTUBE_API_KEY")) or thumb_ok):
        return {}
    fl = (cfg or {}).get("min_height") if isinstance(cfg, dict) else None
    if fl and max([int(v or 0) for v in fl.values()] or [0]) > 720:
        _log(engine, "  HD check not used: this title's floor is above 720 lines — every height is probed")
        return {}
    todo = [v for v in vids if _YT_ID.match(str(v)) and not (ydir / "info" / f"{_safe(v)}.info.json").exists()]
    if info:
        todo = [v for v in todo if _sec((info.get(v) or {}).get("duration")) <= FOCUS_WHOLE_S]
    if not todo:
        return {}
    seen = {v: dict(_HEIGHTS.get(v) or {}) for v in todo}       # what this machine was told about each video
    n_mem = sum(1 for v in todo if (api_ok and seen[v].get("api")) or (thumb_ok and "thumb" in seen[v]))
    ask = [v for v in todo if not seen[v].get("api")] if api_ok and _env("YOUTUBE_API_KEY") else []
    why = day_blocked("youtube-api") if ask else ""
    if why:
        _log(engine, f"  YouTube Data API not used: {why} — until midnight Pacific the thumbnails decide")
        ask = []
    defs = definitions(ask) if ask else {}
    for v, d in defs.items():
        seen[v]["api"] = d
        _HEIGHTS.put(v, seen[v], ttl_s=30 * 86400)
    hd, n_api = {}, 0
    for v in todo:
        if api_ok and seen[v].get("api") == "hd":
            hd[v] = 720
            n_api += 1
    left = [v for v in todo if v not in hd and not (api_ok and seen[v].get("api") == "sd")]
    if thumb_ok and left:
        got = thumb_hd([v for v in left if "thumb" not in seen[v]])
        for v, ok in got.items():
            seen[v]["thumb"] = bool(ok)
            _HEIGHTS.put(v, seen[v], ttl_s=30 * 86400)
        for v in left:
            if seen[v].get("thumb") is True:
                hd[v] = 720
                with _BR_LOCK:
                    _THUMB_ONLY.add(v)
    if defs or len(hd) > n_api or n_mem:
        _log(engine, f"  HD check: {len(hd)} of {len(todo)} candidates are HD ({n_api} by the YouTube Data API, "
                     f"{len(hd) - n_api} by their thumbnail; {n_mem} known from earlier jobs) — not probed "
                     f"({len(todo) - len(hd)} probed with yt-dlp)")
    return hd


_THUMB_ONLY: set = set()      # videos called HD only by their maxres thumbnail: probed again before they are cut
YT_THUMB = "https://i.ytimg.com/vi/{}/maxresdefault.jpg"


def thumb_height_ok(vid: str, ydir: Path, cfg: dict = None, kind: str = "") -> tuple:
    """F4 — (ok, lines, needed) before a shot of `vid` is cut: a video called HD only by its thumbnail (_THUMB_ONLY)
    is measured from the info file the cut reads anyway (made through a cut door slot) and must clear the 480-line
    rule and the title's floor for this shot's kind (floor_for; a custom 1280x720 thumbnail on a 480p upload is not a
    720p video). Any other video, or a height that cannot be read: (True, 0, needed) — the cut decides, as before."""
    q = cfg if is_v2(cfg) else None
    need = max(480, floor_for(q, kind, vid))
    if vid not in _THUMB_ONLY:
        return True, 0, need
    try:
        _source(vid, ydir, door=_door_slot)
        h = _height(vid, ydir, label=bool((cfg or {}).get("min_height") if isinstance(cfg, dict) else False))
    except Exception:                                          # noqa: BLE001 - the cut decides, as before
        return True, 0, need
    return not (0 < h < need), h, need


def thumb_hd(ids) -> dict:
    """F4 without a key — {id: True (a maxresdefault.jpg exists: the upload has 720 lines or more, ~95 % of the time)
    | False (none: probed as before)} from YouTube's image CDN (i.ytimg.com, not youtube.com: neither the yt-dlp door
    nor the bot check), 8 at a time; an id it could not ask (an error, a 429) is left out. FRONTIER_FAST_THUMB_HD=0: {}."""
    if not _fast("THUMB_HD"):
        return {}
    ids = [i for i in dict.fromkeys(str(x) for x in ids or ()) if _YT_ID.match(i)]
    if not ids:
        return {}

    def one(v):
        try:
            r = requests.head(YT_THUMB.format(v), timeout=(5, 10), allow_redirects=False,
                              headers={"User-Agent": "Mozilla/5.0"})
        except requests.RequestException:
            return v, None
        return v, (True if r.status_code == 200 else False if r.status_code == 404 else None)
    out = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for v, ok in ex.map(one, ids):
            if ok is not None:
                out[v] = ok
    _event("yt_thumb_hd", asked=len(ids), hd=sum(1 for x in out.values() if x),
           none=sum(1 for x in out.values() if not x), unknown=len(ids) - len(out))
    return out


# cheapest first: Google's own Gemini (a free tier covers hours of YouTube a day), then a Gemini relay (OpenLux, a
# fraction of Google's price), then the rest — a watcher that fails (no credit, a quota) hands the video to the next
WATCHERS = (("gemini", "GEMINI_API_KEY"), ("openlux", "OPENLUX_API_KEY"), ("algrow", "ALGROW_API_KEY"),
            ("wavespeed", "WAVESPEED_API_KEY"), ("kie", "KIE_API_KEY"))
_PREFER = {"watcher": "", "kinds": (), "text_ok": (), "no_drawn": False}   # this job's channel: its first watcher (look.youtube.watcher),
# and the shot kinds / on-screen text it may show beyond the defaults (look.youtube.kinds, look.youtube.text_ok)


def _watch_workers(lane: str) -> int:
    """Videos watched at once: an API watcher (Gemini, the OpenLux relay, Algrow) is only a wait on the network, so
    YT_WATCH_WORKERS of them (default 5; Robin 2026-10-14 "max it out" → 8 in .env); any other lane 3.
    Frontier 6 speed (10-16, Q2): a Gemini or OpenLux lane that has not said "too many" in the last YT_WATCH_QUIET_S
    (600 s) watches YT_WATCH_WIDE (16, at most 24) at once — 124 videos on 8 lanes took 17.8 min on the mini; Algrow's
    status polls count against its 30 calls a minute, so it keeps YT_WATCH_WORKERS. FRONTIER_FAST_WATCH_WIDE=0: as
    before."""
    if lane == "custom":
        lane = "openlux"                                 # your own watcher is a network wait like the relay
    if lane not in ("algrow", "gemini", "openlux"):
        return 3
    try:
        n = max(1, min(16, int(_env("YT_WATCH_WORKERS") or 5)))
    except ValueError:
        n = 5
    if lane in ("gemini", "openlux") and _fast("WATCH_WIDE") \
            and time.time() - _WATCH_429.get(lane, 0.0) >= _num_env("YT_WATCH_QUIET_S", 600.0):
        n = max(n, max(1, min(24, int(_num_env("YT_WATCH_WIDE", 16)))))
    return n


_WATCH_429: dict = {}            # watcher lane -> when it last answered "too many" (429 / 503): the wide pool waits


# speed 10-23 (d1): a key on Gemini's free tier takes a few requests a minute — fix1's footage gate sent it six sheets
# at once and sat out 503s / per-minute 429s on every one (quotas.py's note). The watch has the same shape: a free key
# was asked YT_WATCH_WIDE (16) videos at once, and each one past its limit waited the server's hint (up to the 45 s
# overflow cap) before the next lane took it. FRONTIER_FAST_WATCH_FREE_PAR=1 (OFF by default: the videos past the cap go
# to the next watcher at once — a paid lane's log instead of the free one's): a key quotas.py knows is free watches
# YT_GEMINI_FREE_PAR (4) videos at once, the next lane takes the rest at once, and a video every later lane failed is
# asked again on Gemini, waiting for a free slot (as an overflowed one is). FRONTIER_FAST_GEMINI_FREE (on): the tier is
# learned from the 429 itself (gemini_tier), for footjudge's cap and this one.
def _watch_free_cap() -> int:
    """How many videos this process may send Google's own Gemini at once: YT_GEMINI_FREE_PAR (4; 0: no cap, as
    FOOTJUDGE_GEMINI_FREE_PAR) when the cap is on and the key is known free (quotas.free), else 0 (no cap, as before)."""
    if not _fast("WATCH_FREE_PAR", False):
        return 0
    try:
        import quotas
        if not quotas.free("gemini"):
            return 0
    except Exception:                                    # noqa: BLE001 - unsure: no cap
        return 0
    return max(0, int(_num_env("YT_GEMINI_FREE_PAR", 4)))


def gemini_tier(lane: str, r=None) -> bool:
    """A 429 from Google's own Gemini that names the free tier (FRONTIER_FAST_GEMINI_FREE, on by default): the key is
    known free in quotas.py for GEMINI_FREE_MARK_DAYS (quotas.mark_free; a paid-shape quota 429 ends it). Always True —
    it sits in a busy loop's condition, as _watch_busy does."""
    if lane == "gemini" and getattr(r, "status_code", None) == 429 and _fast("GEMINI_FREE"):
        try:
            import quotas
            quotas.mark_free("gemini", str(getattr(r, "text", "") or "")[:4000])
        except Exception:                                # noqa: BLE001 - accounting never costs the call
            pass
    return True


def _reachable(lanes: list) -> list:
    """The watcher lanes of `lanes` a call can still get an answer from — the last of them is the one _log_one waits
    for (no overflow cap, its outage waited on, never left out for resting): not refused (breakers) and, with
    FRONTIER_FAST_DEAD_LANES, whose quota / wallet is not spent either. Without that a spent lane after Algrow stayed
    "the last lane": Algrow gave a video on after the overflow cap to a lane that skips every call, and the video was
    never watched. 0: not refused only, as before."""
    spent = _fast("DEAD_LANES") and _fast("BREAKERS")
    return [w for w in lanes if not breaker(w).dead and not (spent and breaker(w).quota_left() > 0)]


def _watch_pool(prefer: str = None) -> int:
    """Videos watched at once in one watch step. FRONTIER_FAST_DEAD_LANES (on by default): the widest pool of the
    lanes that will take the videos — reachable (_reachable: not refused, quota / wallet not spent) and not resting
    in quotas.py (a used free day, unusable answers: _log_one asks such a lane only as the last one, so it counts only
    when every lane rests) — instead of the first lane's alone (analyst()): once dead lanes are recognised, OpenLux can
    be out before the pool is made, and sized from kie alone the 10-22 watch would have run 3 at once instead of 16
    (136 videos x ~58 s / 3 = 44 min). 0: _watch_workers(analyst()), as before."""
    if not _fast("DEAD_LANES"):
        return _watch_workers(analyst(prefer))
    lanes = watchers(prefer)
    live = _reachable(lanes)
    try:
        import quotas
        asked = [w for w in live if quotas.allow(w)] or live[-1:]
    except Exception:                                    # noqa: BLE001 - no accounting: every reachable lane
        asked = live
    return max([_file_workers() if w in ("kie", "wavespeed") else _watch_workers(w) for w in asked]
               or [_watch_workers(lanes[0] if lanes else "")])


def _file_workers() -> int:
    """A file lane's share of the watch pool (_watch_pool; kie, WaveSpeed: a 360p copy fetched with yt-dlp — outside
    the cut path's door, as every file-lane copy always was — uploaded, then watched. It is no slower to ask in parallel
    than the relay: 10-22's 16-wide OpenLux pool fell to kie and ran up to 10 kie watches at once without one 429, and
    it is the lane left when the others are out of credit): YT_WATCH_FILE_WORKERS, default as many copies at once as
    the cut path's yt-dlp slots (cut_doors(): 6 off the proxy), 3 to 12. (_watch_workers keeps its 3: the old pool when
    analyst() is a file lane.)"""
    auto = max(3, min(12, cut_doors()))
    try:
        return max(1, min(24, int(_env("YT_WATCH_FILE_WORKERS") or auto)))
    except ValueError:
        return auto


def custom_watcher() -> dict:
    """Your own Gemini-compatible watcher — {url, key, model, auth} when YT_ANALYST=custom and it is filled in, else {}.
    CUSTOM_WATCH_URL (e.g. https://my-gemini-relay.example), CUSTOM_WATCH_API_KEY, CUSTOM_WATCH_MODEL,
    CUSTOM_WATCH_AUTH (bearer | google = x-goog-api-key). Only a service that hands the request to Google's Gemini can
    watch a YouTube link."""
    if _env("YT_ANALYST").lower() != "custom":
        return {}
    url, model = _env("CUSTOM_WATCH_URL"), _env("CUSTOM_WATCH_MODEL")
    if not url or not re.fullmatch(r"[A-Za-z0-9._:/@+\-]{1,120}", model or ""):
        return {}
    try:
        import apisafe
        url = apisafe.check_url(url, resolve=False)
        if not _env("CUSTOM_WATCH_API_KEY") and not apisafe.is_loopback_name(url.split("/")[2].split(":")[0]):
            return {}
    except Exception:                                   # noqa: BLE001 - a bad address: no lane
        return {}
    return {"url": url, "key": _env("CUSTOM_WATCH_API_KEY"), "model": model,
            "auth": "google" if _env("CUSTOM_WATCH_AUTH").lower() == "google" else "bearer"}


def watchers(prefer: str = None) -> list:
    """Every video model with a key, the one the channel (or YT_ANALYST) prefers first. `prefer`: this job's own
    look.youtube.watcher, passed per call (None: the last job's, as before). Your own watcher (YT_ANALYST=custom) is
    first for every channel — a choice made in Models & Keys beats a style's."""
    have = [name for name, key in WATCHERS if _env(key)]
    if custom_watcher():
        have.append("custom")
        return _lane_order(sorted(have, key=lambda n: n != "custom"))
    first = ((_PREFER["watcher"] if prefer is None else prefer) or _env("YT_ANALYST")).lower()
    return _lane_order(sorted(have, key=lambda n: n != first))


def _lane_order(order: list) -> list:
    """The watcher lanes as they are tried: a lane whose key was refused in this run goes last (breakers), and with
    FRONTIER_FAST_WATCH_OVERFLOW=1 (default off: it moves paid watching to Google) the OpenLux relay goes first and
    Google's own Gemini right after it, as the overflow lane for videos the relay is too busy to take."""
    order = list(order)
    if _fast("WATCH_OVERFLOW", False) and "gemini" in order and "openlux" in order:
        order.remove("gemini")
        order.insert(order.index("openlux") + 1, "gemini")
    try:                                                 # 6.0.2 (quotas.py): a lane whose free day is used up or that
        import quotas                                    # keeps answering unusably goes last, not first
        order = quotas.next_lane(order)
    except Exception:                                    # noqa: BLE001 - the order as it was
        pass
    return sorted(order, key=lambda n: bool(breaker(n).dead) and _fast("BREAKERS"))


def analyst(prefer: str = None) -> str:
    """Which video model logs the footage: the preferred one, else the first whose key is set."""
    got = watchers(prefer)
    return got[0] if got else ""


def available() -> bool:
    return installed() and bool(analyst())


def _watch_url(vid: str) -> str:
    """The page a video id names: an "ia:" id is an Internet Archive film, anything else a YouTube video."""
    if str(vid).startswith("ia:"):
        import archiveorg
        return archiveorg.watch_url(vid)
    if str(vid).startswith("g6:"):             # a stream or post from the GTA 6 API's clip records (gta6api.py)
        import gta6api
        return gta6api.watch_url(vid) or str(vid)
    if str(vid).startswith("g6_"):
        # the same id read back from a file name (_safe turns "g6:" into "g6_"): 2026-11-22 two Twitch clips of the GTA
        # remake went to YouTube as "g6_live-twitch-…" and came back "This video is unavailable"
        import gta6api
        url = gta6api.watch_url("g6:" + str(vid)[3:])
        if url:
            return url
    return f"https://www.youtube.com/watch?v={vid}"


def _safe(vid: str) -> str:
    """A video id as a file name (an Archive id carries the file it names, slashes and all)."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(vid))[:110]


def _sec(v) -> float:
    """"MM:SS.s" (or H:MM:SS.s, or seconds) -> seconds; -1 when unreadable."""
    if isinstance(v, (int, float)):
        return float(v)
    parts = str(v or "").strip().split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(parts[0])
    except ValueError:
        return -1.0


def _json_in(text: str):
    m = re.search(r"\{.*\}|\[.*\]", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        # a long log cut off mid-way: keep every complete shot
        shots = re.findall(r"\{[^{}]*\"start\"[^{}]*\}", m.group(0))
        out = []
        for x in shots:
            try:
                out.append(json.loads(x))
            except ValueError:
                pass
        return {"shots": out} if out else None


def _mmss(t: float) -> str:
    return f"{int(t) // 60}:{int(t) % 60:02d}"


# ── 1. what each stretch of narration needs ───────────────────────────────────
NEEDS_PROMPT = """You are the footage researcher for a documentary YouTube video titled "[INSERT TITLE HERE]".
The narration below is cut into windows of about [INSERT WINDOW HERE] seconds. For each window, decide
what REAL footage on YouTube would show what the narrator is talking about in that window, and write
the YouTube search that finds it.

Return ONLY a JSON array, one object per window, in order:
[{"w": 0, "q": "the YouTube search", "q2": "a second, different search", "need": "the shot that should be on screen"}]

- q: 3 to 8 words someone would type into YouTube to find real footage of THIS — in ENGLISH whatever language the
  narration is in (most footage on YouTube is titled in English; a story local to one country may add its own words). Names of people,
  events, companies, products, places and years are welcome and usually necessary:
  "New Coke launch 1985 news", "Chernobyl control room archive footage", "Pepsi bottling plant 1980s".
  Add "footage", "archive", "news report" or "documentary" when that helps. Never a generic stock query.
- q2: a second search for what ELSE this window's sentences name — another person, place, object or event
  in it — so every sentence has footage; if the window has one subject, a wider search for it (the place,
  the company, the era: "Coca-Cola bottling plant 1980s"). Never a rewording of q.
- need: at most 15 words describing the picture: "Roberto Goizueta at a podium announcing New Coke".
- A window about an abstract idea still gets the most concrete real thing near it (the building, the
  product, the place, the person). Only a window that asks the viewer to subscribe or comment gets "q": "".
- Neighbouring windows about the same event may share a q; vary the need so they get different shots.
[INSERT EXTRA HERE]
THE WINDOWS:
[INSERT WINDOWS HERE]"""


def _on(v) -> bool:
    return v is True or str(v).strip().lower() in ("1", "true", "yes", "on")


def _quality(raw: dict) -> dict:
    """The per-title footage QUALITY keys of look.youtube (autostyle v2). Every key absent = today's footage:
    min_height    480 | 720 | 1080, or {"modern": 1080, "archive": 480}: the least quality label a source may
                  have (YouTube's "1080p": max(h, w*9/16), so widescreen films count as what they are; old film,
                  photographs and news dated before 2005 are judged by the archive floor, the rest by the modern
                  one); YouTube's 1080p formats are asked for first, the downloaded picture is checked, a video under
                  480 lines is used only where a stretch has nothing sharper, and a clip cropped too far (logo,
                  subtitle band) is dropped. YT_MIN_HEIGHT sets it for every channel.
    strict_text   burned-in text is never shown: a log written before the subs flag (2026-09-30) keeps only its
                  text "none" shots, "small" passes only as a logged corner logo (which is cropped away), and every
                  cut clip is checked for a subtitle / caption / ticker band — cropped out (at most band_zoom,
                  default 1.3x) or dropped. YT_STRICT_TEXT=1 sets it for every channel. text_check: false keeps the
                  log rules but skips the pixel check.
    brief         what the real footage of THIS title must show (era, place, kind) — read by the searches
    pick_taste    how to choose between good shots (wide vs close, people vs places, motion) — read by the edit
    official_extra  channel names that hold this title's original footage (the company, the agency, the
                  broadcaster): ranked like the built-in OFFICIAL broadcasters
    rewatch_flagless  strict + a pre-flag log: watch that video again (a paid or free-tier watch; never under
                  YT_CACHED_ONLY). YT_REWATCH_FLAGLESS=1 does it for every strict channel.
    flagless_small  strict + a pre-flag log: keep its "small" (corner logo) shots after all and leave them to the
                  logo crop and the pixel check (measured: text "none" alone keeps 397 of 684 shots of the NK-DE
                  job's old logs; with "small" too, 684 minus the large/lower_third ones)."""
    raw = raw if isinstance(raw, dict) else {}

    def floor(v) -> int:
        try:
            return max(0, min(1080, int(float(v))))
        except (TypeError, ValueError):
            return 0
    mh = raw.get("min_height")
    if mh is None and _env("YT_MIN_HEIGHT"):
        mh = _env("YT_MIN_HEIGHT")
    if isinstance(mh, dict):
        modern = floor(mh.get("modern") if mh.get("modern") is not None else mh.get("default"))
        archive = floor(mh["archive"]) if mh.get("archive") is not None else min(modern, 480)
    else:
        modern = floor(mh)
        archive = min(modern, 480)
    strict = _on(raw["strict_text"]) if raw.get("strict_text") is not None else _on(_env("YT_STRICT_TEXT"))
    try:
        zoom = min(1.4, max(1.0, float(raw.get("band_zoom") or 1.3)))
    except (TypeError, ValueError):
        zoom = 1.3
    off = raw.get("official_extra")
    names = {}
    for x in off if isinstance(off, (list, tuple)) else ():
        n = " ".join(str(x).split()) if isinstance(x, str) else ""
        if n:
            names.setdefault(n.lower(), n)          # one entry per channel, whatever its case
    off = tuple(names.values())[:16]
    return {"min_height": {"modern": modern, "archive": archive} if (modern or archive) else {},
            "strict_text": strict,
            "text_check": strict and (raw.get("text_check") is None or _on(raw.get("text_check"))),
            "band_zoom": zoom,
            "brief": " ".join(str(raw.get("brief") or "").split())[:500],
            "pick_taste": " ".join(str(raw.get("pick_taste") or "").split())[:400],
            "official_extra": off,
            "rewatch_flagless": strict and (_on(raw.get("rewatch_flagless")) or _on(_env("YT_REWATCH_FLAGLESS"))),
            "flagless_small": strict and _on(raw.get("flagless_small")),
            # which lookreg.footage policy wrote the keys (only logged: the keys themselves carry the rules)
            "policy": " ".join(str(raw.get("policy") or "").split())[:40]}


def is_v2(cfg) -> bool:
    """Whether a settings() dict asks for any of the per-title quality keys (otherwise: exactly today's path)."""
    c = cfg if isinstance(cfg, dict) else {}
    return bool(c.get("min_height") or c.get("strict_text") or c.get("brief") or c.get("pick_taste")
                or c.get("official_extra"))


def floor_for(cfg, kind: str = "", vid: str = "") -> int:
    """The resolution floor a shot of this kind must clear (0 = none): old film, photographs and Internet Archive
    films by the archive floor, everything else by the modern one."""
    f = (cfg or {}).get("min_height") if isinstance(cfg, dict) else None
    if not f:
        return 0
    archive = str(kind or "").lower() in ARCHIVE_KINDS or str(vid).startswith("ia:")
    return int(f.get("archive" if archive else "modern") or 0)


def _stamp(cfg, keys) -> str:
    """What of the per-title keys a cached step (needs.json, clips.json) was made with — "" when none is set."""
    c = cfg if isinstance(cfg, dict) else {}
    if not is_v2(c):
        return ""
    got = {k: c.get(k) for k in keys if c.get(k)}
    if got and keys is _STAMP_CLIPS:
        got["rules"] = _RULES_V        # how the cut judges them (label heights, edge bands, plates): a fix re-cuts
    return json.dumps(got, sort_keys=True, ensure_ascii=False, default=list) if got else ""


# what of the per-title keys each cached step depends on: the searches read the brief and the official channels,
# the clips everything
_STAMP_NEEDS = ("brief", "official_extra")
_STAMP_CLIPS = ("min_height", "strict_text", "text_check", "band_zoom", "brief", "pick_taste", "official_extra",
                "flagless_small", "rewatch_flagless")
_RULES_V = 2


def _stamp_ok(path: Path, want: str) -> bool:
    """A cached file may be reused: its stamp file says it was made with the same per-title keys (no stamp file
    and no keys = a job from before the keys existed, reused exactly as before)."""
    try:
        have = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    except OSError:
        have = ""
    return have == want


def _taste_block(cfg, step: str) -> str:
    """This title's own footage brief / editing taste as a prompt block for the searches ("needs") or the edit
    ("pick"); "" when the title has none, so the prompt stays exactly as it was."""
    c = cfg if isinstance(cfg, dict) else {}
    out = ""
    if c.get("brief"):
        out += ("\n\nFOOTAGE BRIEF FOR THIS FILM — the real footage it should show (era, place, kind of footage). Let it "
                "steer every " + ("search" if step == "needs" else "choice") + ", never at the cost of what the "
                "narration says in that window:\n" + c["brief"] + "\n")
    if step == "pick" and c.get("pick_taste"):
        out += ("\n\nEDITING TASTE FOR THIS FILM — between shots that fit the words equally well, choose by this:\n"
                + c["pick_taste"] + "\n")
    if step == "needs" and c.get("official_extra"):
        out += ("\nChannels that hold this story's original footage: " + ", ".join(c["official_extra"][:8])
                + " — a search may name one when that is where the real thing is.\n")
    return out


def _stamp_write(path: Path, want: str) -> None:
    try:
        if want:
            path.write_text(want, encoding="utf-8")
        elif path.exists():
            path.unlink()
    except OSError:
        pass


def settings(engine, style: str) -> dict:
    """The channel's look.youtube — how finely the narration is searched and how many videos a search watches:
    window_s (one search per this much narration), hook_s + hook_window_s (a finer grid over the opening),
    candidates (videos watched per search) and second_search (false: one search per window). A 30-minute
    documentary watches hundreds of videos on the defaults; wider windows and fewer candidates keep it affordable,
    and each wider window simply gets more shots."""
    look = ((((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {})
            if engine is not None else {})
    raw = look.get("youtube") if isinstance(look.get("youtube"), dict) else {}

    def num(key, default):
        try:
            return float(raw[key]) if raw.get(key) is not None else default
        except (TypeError, ValueError):
            return default
    window = max(10.0, num("window_s", WINDOW_S))
    sources = raw.get("sources")
    sources = [str(x).lower() for x in sources] if isinstance(sources, list) else ["youtube", "archive"]
    cfg = {"window_s": window, "hook_s": max(0.0, num("hook_s", 0.0)),
            "hook_window_s": max(10.0, num("hook_window_s", window)),
            "candidates": max(1, int(num("candidates", CANDIDATES))),
            "second_search": raw.get("second_search", True) is not False,
            "watcher": str(raw.get("watcher") or "").strip().lower(),
            # the Internet Archive: free films a monetised channel may show, watched when YouTube came up empty
            "sources": sources, "archive_watch": int(num("archive_watch", ARCHIVE_WATCH)),
            # XEDIT R2 (footage-first, opt-in): a literal film whose own names find no Archive film also asks for the
            # stretches' subjects WITHOUT the names (era + what is filmed); the pick still judges every shot
            "archive_broad": raw.get("archive_broad") is True,
            # XEDIT R5 (opt-in): a 24 / 25 fps source (British Pathé, film, PAL) is not padded to 30 fps by repeating
            # frames (a hitch every 0.2 s, judder every 0.4 s — Cuba v4): its own repeated frames are dropped and the
            # rest blended onto the 30 fps grid (mpdecimate + framerate: 0 hitches / 0 judder on the v4 clips)
            "smooth_fps": raw.get("smooth_fps") is True or _xedit_look(look),
            "archive_min_height": int(num("archive_min_height", 480)),
            # a channel ABOUT television may show its anchors and studios ("presenter", "studio") and their
            # own name captions ("lower_third"); every other channel keeps the defaults
            "kinds": tuple(str(x).lower() for x in (raw.get("kinds") or _env("YT_EXTRA_KINDS").split(",")) if str(x).strip()),
            "no_drawn": raw.get("no_drawn") is True,
            # "pillar": a narrower-than-16:9 film (4:3 newsreel, 8 mm) keeps its whole picture at full height on a
            # blurred copy of itself instead of being cropped to fill the frame; absent = cropped, as before
            "fit": str(raw.get("fit") or "").strip().lower(),
            # words in a title or channel name that keep a video out of this channel's search results
            "skip_words": [str(w).strip() for w in (raw.get("skip_words") or []) if str(w).strip()],
            "text_ok": tuple(str(x).lower() for x in (raw.get("text_ok") or _env("YT_TEXT_OK").split(",")) if str(x).strip()),
            # XEDIT R9 (the lead on v8: urbex / tourist footage and HBO "Chernobyl" scenes as B-roll for 1986): a story
            # set before 2000 searches the ARCHIVE first and never takes a dramatisation or today's footage
            "period_first": _xedit_look(look) and raw.get("period_first") is not False}
    # per-title quality (autostyle v2): every key absent = today's footage. Passed along with every call of
    # this job — never parked in a module global, so two jobs in one process cannot mix their settings
    cfg.update(_quality(raw))
    if cfg["min_height"] and raw.get("archive_min_height") is None:
        cfg["archive_min_height"] = max(cfg["archive_min_height"], cfg["min_height"]["archive"])
    # literal footage (Robin 2026-10-04 "nematchovalo to o cem se tam mluvilo"): one need per sentence with its literal
    # subject, the pick ranked by how literally a shot shows it, the judge holding every clip to its own sentence
    cfg["literal"] = literal_mode(raw, cfg)
    cfg["pick_verify"] = bool(raw.get("pick_verify")) if isinstance(raw, dict) else False   # verify_literal, opt-in
    # look.youtube.source_share {"every_s": 20, "per_win": 8}: how much one source video may give this channel's
    # films; absent = the defaults (PER_SOURCE_*). clip_min_s: the shortest clean stretch a cut keeps (2.2 s by default)
    share = raw.get("source_share") if isinstance(raw.get("source_share"), dict) else {}
    try:
        _SHARE_CAP["every_s"] = max(5.0, float(share.get("every_s") or PER_SOURCE_EVERY_S))
        _SHARE_CAP["per_win"] = max(1, int(share.get("per_win") or PER_SOURCE_PER_WIN))
    except (TypeError, ValueError):
        _SHARE_CAP.update(every_s=PER_SOURCE_EVERY_S, per_win=PER_SOURCE_PER_WIN)
    cfg["clip_min_s"] = max(1.2, min(CLIP_MIN_S, num("clip_min_s", CLIP_MIN_S)))
    # same_limit: how alike two cuts' pictures may be before the second is "the same picture" (0.8 by default; a
    # sitcom's shots share one set and read as one picture at 0.8). literal_videos / literal_shots: how many videos,
    # and shots of each, one literal pick reads (YT_LITERAL_VIDEOS / YT_LITERAL_SHOTS by default)
    cfg["same_limit"] = max(0.8, min(0.97, num("same_limit", 0.8)))
    cfg["literal_videos"] = int(num("literal_videos", LITERAL_VIDEOS))
    cfg["literal_shots"] = int(num("literal_shots", LITERAL_SHOTS))
    return cfg


# ── footage express (10-21, Robin: "takhle to dál nejde" — a 20-minute film's footage from ~90 min to ≤ 30) ─────────
EXPRESS_SHARE = max(0.2, min(1.0, float(_num_env("FRONTIER_EXPRESS_SHARE", 0.6))))   # of the searches / videos watched
_EXPRESS_SPEC: dict = {}           # run_spec.json path -> (its mtime, what it says)


def express(job=None) -> bool:
    """The Express option for this render's footage: FRONTIER_FOOTAGE_EXPRESS=1 (0: never), else the app's run_spec.json
    beside the job saying "footage_express": true — one render, never the whole process (the app renders several videos
    in one process). What it trades for time: EXPRESS_SHARE (0.6) of the searches and videos watched, at most 2
    candidates a search and one search a stretch, no second round of watching for thin stretches, no top-up, at most
    2 stand-ins tried for a rejected clip — the stretches left short get the director's photos, maps and headlines."""
    v = (os.environ.get("FRONTIER_FOOTAGE_EXPRESS") or "").strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off") or job is None:
        return False
    import quality                        # the Quality dial (Fast 1-3 = Express) when run_spec.json does not say
    f = Path(job) / "run_spec.json"
    try:
        m = f.stat().st_mtime
    except OSError:                       # no run_spec.json (a CLI run): the level in FRONTIER_QUALITY
        return bool(quality.knob("footage_express", job))
    with _BR_LOCK:
        hit = _EXPRESS_SPEC.get(str(f))
    if hit and hit[0] == m:
        return hit[1]
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        on = bool(isinstance(d, dict) and (d.get("footage_express") is True or (
            "footage_express" not in d and quality.knob("footage_express", job))))
    except (OSError, ValueError):
        on = False
    with _BR_LOCK:
        _EXPRESS_SPEC[str(f)] = (m, on)
    return on


def express_cfg(cfg: dict) -> dict:
    """This job's settings() under Express: at most 2 candidates a search, one search a stretch, at most 3 Archive films."""
    out = dict(cfg)
    out.update(candidates=min(int(cfg.get("candidates") or CANDIDATES), 2), second_search=False,
               archive_watch=min(int(cfg.get("archive_watch") or 0), 3), express=True)
    return out


_FILM_SEARCHES = ("official trailer", "movie clip HD", "best scene movieclips", "ending scene", "opening scene",
                  "fight scene clip")


def _entry_films(engine, needs: list, job: Path, style: str) -> int:
    """A ranked film list (look.movie_cut): every sentence of an entry is searched for ITS film. A search that does not
    name it goes, the film's own searches come instead when none is left — the entry a sentence belongs to comes from
    chapters.json, never from Claude (2026-11-23: a whole Terminator entry searched as "RoboCop official trailer"). The
    count of sentences put right."""
    look = ((((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}) if engine is not None else {})
    if not look.get("movie_cut") or job is None:
        return 0
    try:
        import posters
        chs = json.loads((Path(job) / "chapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, ImportError):
        return 0
    flat = lambda x: re.sub(r"[^a-z0-9]", "", (x or "").lower().replace("&", "and"))        # noqa: E731
    words = lambda x: re.findall(r"[a-z0-9']+", (x or "").lower())                          # noqa: E731
    films = [posters.split_title(c.get("title", "")) for c in chs]
    stream = [(w, k) for k, x in enumerate(needs) for w in words(x.get("text"))]
    ws, at, cur, n = [w for w, _ in stream], 0, None, 0
    first = {}                                             # need -> the entry that starts on it
    for c, (film, year) in zip(chs, films):
        for lead in (c.get("lead"), c.get("lead_alt")):
            lw = words(lead)[:7]
            hit = next((i for i in range(at, len(ws) - len(lw) + 1) if ws[i:i + len(lw)] == lw), None) if len(lw) >= 3 else None
            if hit is not None:
                first[stream[hit][1]] = (film, year)
                at = hit + 1
                break
    for k, x in enumerate(needs):
        cur = first.get(k, cur)
        if not cur or not cur[0] or x.get("mode") == "none":
            continue
        film, year = cur
        own = flat(film)
        bare = flat(film[4:]) if film.lower().startswith("the ") and len(film) > 8 else own
        mine = lambda q: own in flat(q) or bare in flat(q)                                   # noqa: E731
        others = [flat(f) for f, _ in films if f and flat(f) != own and flat(f) not in own]
        qs = [q for q in (x.get("qs") or []) if mine(q) or not any(o and o in flat(q) for o in others)]
        if any(mine(q) for q in qs) and (mine(x.get("subject")) or not any(o and o in flat(x.get("subject")) for o in others)):
            if qs != x.get("qs"):
                x["qs"], x["q"] = qs, qs[0]
                x["q2"] = qs[1] if len(qs) > 1 and x.get("q2") else ""
            continue
        name = f"{film} {year}".strip()
        own_qs = [f"{name} {_FILM_SEARCHES[(k + j) % len(_FILM_SEARCHES)]}" for j in range(3)]
        qs = list(dict.fromkeys([q for q in qs if mine(q)] + own_qs + [q for q in qs if not mine(q)]))[:4]
        wrong = any(o and o in flat(x.get("subject")) for o in others) and not mine(x.get("subject"))
        x.update(qs=qs, q=qs[0], q2=qs[1] if x.get("q2") or len(qs) > 1 else "")
        if wrong or not x.get("subject"):
            x["subject"] = f"{film}, {year}".strip(", ")
            x["need"] = f"a scene from {film} ({year})" if year else f"a scene from {film}"
            x["person"] = ""
        n += 1
    if n:
        _log(engine, f"  ranked films: {n} sentence(s) searched for their own entry's film")
    return n


def plan_needs(engine, script: str, job: Path, title: str, force: bool, wpm: float = 0.0, style: str = "") -> list:
    out = job / "youtube" / "needs.json"
    # the title's footage brief shapes the searches: a needs.json made with another brief is planned again
    stamp = _stamp(settings(engine, style), _STAMP_NEEDS)
    if out.exists() and not force and _stamp_ok(out.with_name("needs.stamp"), stamp):
        cached = json.loads(out.read_text(encoding="utf-8"))
        # literal footage (sentence beats) and the window path plan different needs: a job planned the other way
        # (a needs.json from before literal footage) is planned again when its clips are chosen again
        if is_literal(cached) == (settings(engine, style).get("literal", "off") != "off"):
            return cached
    words = (script or "").split()
    if not words:
        return []
    wpm = float(wpm or getattr(engine, "WPM", 140))
    cfg = settings(engine, style)
    if cfg.get("literal", "off") != "off":
        # one need per sentence (a long one: per phrase), each with its literal subject and searches of its own
        beats = plan_beats(engine, script, title, cfg, wpm, job=job)
        if beats:
            _entry_films(engine, beats, job, style)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(beats, indent=1, ensure_ascii=False), encoding="utf-8")
            _stamp_write(out.with_name("needs.stamp"), stamp)
            return beats
        _log(engine, "  footage needs: the sentence-by-sentence plan failed — one need per window instead")
    # windows of narration: a finer grid over the opening when the channel asks for one
    wins, i, t = [], 0, 0.0
    while i < len(words):
        dur = cfg["hook_window_s"] if t < cfg["hook_s"] else cfg["window_s"]
        per = max(10, int(round(wpm * dur / 60.0)))
        wins.append((i, min(len(words), i + per), t, dur))
        i, t = i + per, t + dur
    n = len(wins)
    chunks = [" ".join(words[a:b]) for a, b, _, _ in wins]
    body = "\n\n".join(f"WINDOW {k} ({_mmss(wins[k][2])}):\n{c[:1400]}" for k, c in enumerate(chunks))
    # the prompt reads "windows of about <grid> seconds"
    grid = (f"{int(cfg['hook_window_s'])} seconds over the first {int(cfg['hook_s'])} seconds, and "
            f"{int(cfg['window_s'])}" if cfg["hook_s"] and cfg["hook_window_s"] != cfg["window_s"]
            else str(int(cfg["window_s"])))
    extra = (engine._extra_block() if hasattr(engine, "_extra_block") else "") + _taste_block(cfg, "needs")
    _log(engine, f"Claude: what real footage each of {n} stretches of narration needs...")
    try:
        with _named(engine, "plan_beats.needs"):               # token diet: the kind of call (one per video)
            items = engine._json_items(NEEDS_PROMPT.replace("[INSERT TITLE HERE]", title or "")
                                       .replace("[INSERT WINDOW HERE]", grid)
                                       .replace("[INSERT EXTRA HERE]", extra)
                                       .replace("[INSERT WINDOWS HERE]", body), max_tokens=max(1600, n * 90))
    except SystemExit as e:                  # the engine's JSON helper exits when nothing parses
        _log(engine, f"  footage needs: Claude's answer did not parse — {str(e)[:100]}")
        return []
    # by the window number Claude wrote, not by position: one skipped or merged window must not shift
    # every search after it onto the wrong stretch of narration
    by_w = {}
    for k, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        try:
            w = int(str(it.get("w", k)).lstrip("Ww"))
        except ValueError:
            w = k
        by_w.setdefault(w, it)
    needs = []
    for i in range(n):
        it = by_w.get(i) or {}
        needs.append({"w": i, "t": round(wins[i][2], 1), "dur": wins[i][3], "q": str(it.get("q") or "").strip()[:90],
                      "q2": str(it.get("q2") or "").strip()[:90] if cfg["second_search"] else "",
                      "need": str(it.get("need") or "").strip()[:140], "text": chunks[i][:1400]})
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(needs, indent=1, ensure_ascii=False), encoding="utf-8")
    _stamp_write(out.with_name("needs.stamp"), stamp)
    for x in needs[:8]:
        _log(engine, f"  {_mmss(x['t'])}  {x['q'] or '—'}")
    return needs


# ── 1b. literal footage: one need per sentence ────────────────────────────────
# Robin 2026-10-04 on the Dubai autostyle sample: "musíš být více konkrétní podle toho o čem mluví, a měnit ty záběry"
# and "nematchovalo to o čem se tam mluvilo". One need per 30-second window named ONE picture for four to six subjects
# (Sheikh Rashid, the Kuwait loan, dredging the Creek, oil, the World Trade Centre — none of them found), so the window
# fell back on whatever its two searches returned, and the same dhow shot played under the Trade Centre and the Burj Al
# Arab. Now every sentence (a long one: every 8-12 s phrase) is a BEAT with its literal subject and 2-4 searches of its
# own; an abstract sentence says what real thing illustrates it. look.youtube.literal: false keeps the window path.
BEAT_MIN_S = float(os.environ.get("YT_BEAT_MIN_S", "2.0"))   # a sentence shorter than this joins its neighbour
BEAT_MAX_S = float(os.environ.get("YT_BEAT_MAX_S", "12"))    # a longer one is cut at its phrase boundaries
BEATS_PER_CALL = int(os.environ.get("YT_BEATS_PER_CALL", "26"))
_CONJ = {"and", "but", "while", "after", "before", "then", "when", "which", "where", "until", "because", "so"}


def literal_mode(raw: dict, cfg: dict = None) -> str:
    """"off" — the window path, as before (look.youtube.literal: false, or YT_LITERAL=0); "on" — every channel;
    "strict" — autostyle looks (any per-title quality key), literal: "strict" or YT_LITERAL=strict: more searches and
    watched videos per minute of film."""
    env = _env("YT_LITERAL").lower()
    v = raw.get("literal") if isinstance(raw, dict) else None
    if env in ("0", "off", "false", "no") or v is False or str(v).strip().lower() in ("off", "false", "0", "no"):
        return "off"
    if env == "strict" or str(v).strip().lower() == "strict" or (v is None and is_v2(cfg or {})):
        return "strict"
    return "on"


def _split_long(s: str, sec) -> list:
    """A sentence longer than BEAT_MAX_S, cut at its phrase boundaries (a comma, colon, dash, "and ...") into parts of
    about 8-12 s; no part under 3 s."""
    frags, cur = [], []
    for w in s.split():
        if cur and (w in ("—", "–", "-") or (w.lower() in _CONJ and len(cur) >= 4)):
            frags.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[,;:—–]$", w):
            frags.append(cur)
            cur = []
    if cur:
        frags.append(cur)
    parts, cur, target = [], [], BEAT_MAX_S * 0.72
    for f in frags:
        if cur and sec(" ".join(cur + f)) > BEAT_MAX_S and sec(" ".join(cur)) >= 3.0:
            parts.append(cur)
            cur = []
        cur = cur + f
        if sec(" ".join(cur)) >= target:
            parts.append(cur)
            cur = []
    if cur:
        if parts and sec(" ".join(cur)) < 3.0:
            parts[-1] = parts[-1] + cur
        else:
            parts.append(cur)
    return [" ".join(p) for p in parts if p]


def beats_of(script: str, wpm: float = 140.0) -> list:
    """[{"text", "t", "dur"}] — the script as beats on its word clock: one sentence each; a sentence under BEAT_MIN_S
    joins its neighbour in the paragraph ("How?" goes with the sentence before it); one over BEAT_MAX_S is cut at its
    phrase boundaries."""
    sec = lambda s: len(s.split()) / max(60.0, float(wpm or 140)) * 60.0
    out, t = [], 0.0
    for para in re.split(r"\n+", script or ""):
        sents = [x.strip() for x in re.split(r"(?<=[.!?…])[\"'”’)\]]*\s+", para.strip()) if x.strip()]
        merged = []
        for s in sents:
            if merged and (sec(s) < BEAT_MIN_S or sec(merged[-1]) < BEAT_MIN_S) \
                    and sec(merged[-1]) + sec(s) <= BEAT_MAX_S:
                merged[-1] = merged[-1] + " " + s
            else:
                merged.append(s)
        for s in merged:
            for p in (_split_long(s, sec) if sec(s) > BEAT_MAX_S else [s]):
                d = sec(p)
                out.append({"text": p, "t": round(t, 1), "dur": round(max(1.0, d), 1)})
                t += d
    return out


BEATS_PROMPT = """You are the footage researcher for a documentary YouTube video titled "[INSERT TITLE HERE]".
Below are BEATS of its narration — one sentence each (a long sentence cut into its phrases). Under every beat the edit
shows real footage of exactly what that beat says, at the second it is said. For EACH beat decide what the camera must
show and write the YouTube searches that find that footage.

Return ONLY a JSON array, one object per beat, in order:
[{"b": 0, "mode": "literal", "subject": "...", "person": "", "need": "...", "queries": ["...", "...", "..."]}]

- subject: the LITERAL visual subject the beat names, as specific as the words allow — the named person, the named place
  or building, the named object, the named event — with its year or era when the narration gives or implies one:
  "Sheikh Rashid bin Saeed Al Maktoum, ruler of Dubai, 1958-1990", "Dubai World Trade Centre tower, 1979", "dredgers
  building Palm Jumeirah, 2001", "Robert Hanssen arrested at Foxstone Park, February 2001". A beat that goes on about
  the beat before (he, it, there, that) names that subject explicitly.
- person: the one real person this beat is about, full name ("Neil Armstrong" for "he climbed down the ladder" and for
  "his wife watched from Houston"; "Margaret Hamilton" for "the code was written by a young engineer, Margaret
  Hamilton"), "" when the beat is not about a person (a building, a law, a number). On screen, a person under this beat
  may only be that person.
- mode: "literal" when the beat names or describes something a camera could have filmed (a person, place, building,
  object, event, process). "illustrative" when it is abstract — a number, a judgement, a summary, a feeling, a closing
  line: then subject = "illustrative of X: <the real thing that shows X best>" ("illustrative of the debt crisis: Dubai
  World headquarters and stalled towers, 2009"). "none" only for a call to subscribe, like or comment.
- need: at most 15 words — the shot that should be on screen.
- queries: 2 to 4 DIFFERENT YouTube searches in ENGLISH (3-9 words each) for real footage of THIS subject, the most
  specific first: name + event + year + place ("Sheikh Rashid Dubai 1960s archive footage", "Dubai Creek dredging 1959
  film", "Dubai World Trade Centre opening 1979"). Think where such footage lives and name it when it helps: news
  archives (AP Archive, British Pathé, Reuters, CBS News, NBC News), the official channel of the company, city or agency,
  a documentary about exactly this. Never a generic stock search ("city skyline 4k", "money cash"). An illustrative beat
  searches the real thing that illustrates it.
- Beats about the same subject use the SAME searches, word for word (a search runs once and serves them all); give
  them different needs so they get different shots.
[INSERT EXTRA HERE]
THE STORY (for context):
[INSERT STORY HERE]

THE BEATS:
[INSERT BEATS HERE]"""


def plan_beats(engine, script: str, title: str, cfg: dict, wpm: float = 0.0, job: Path = None) -> list:
    """The literal needs.json: one need per beat — {"w", "t", "dur", "q", "q2", "qs", "need", "subject", "mode",
    "text", "beat": True}. Claude reads BEATS_PER_CALL beats at a time (side by side); a batch that does not parse is
    asked once more, then its beats share the searches of the beat before. [] when most of it failed. `job` (F5):
    a beat that aligns with a beat of this story's other language version (story_source) takes that beat's subject,
    person, need and searches word for word — Claude plans only the others."""
    beats = beats_of(script, wpm or float(getattr(engine, "WPM", 140)))
    if not beats or engine is None or not hasattr(engine, "_json_items"):
        return []
    extra = (engine._extra_block() if hasattr(engine, "_extra_block") else "") + _taste_block(cfg, "needs")
    starts = list(range(0, len(beats), BEATS_PER_CALL))
    known = story_answers(engine, job, title, script, [b["text"] for b in beats]) if job is not None else {}
    if known:
        todo = [k for k in range(len(beats)) if k not in known]
        starts = [[k for k in todo if k // BEATS_PER_CALL == g] for g in sorted({k // BEATS_PER_CALL for k in todo})]
        _log(engine, f"Claude: the literal subject and searches of {len(todo)} of {len(beats)} sentence beats "
                     f"(the other {len(known)} as the story's other version planned them)...")
    else:
        _log(engine, f"Claude: the literal subject and searches of each of {len(beats)} sentence beats...")

    # token diet (lossy, FRONTIER_TOKEN_AB_BEAT_QUERIES): 2 to 3 searches a beat instead of 2 to 4 — fewer output tokens
    # and searches, maybe fewer shots found (V5.7: A/B first)
    nq = 3 if _ab("BEAT_QUERIES") else 4
    tpl = BEATS_PROMPT.replace("queries: 2 to 4 DIFFERENT", "queries: 2 to 3 DIFFERENT", 1) if nq == 3 else BEATS_PROMPT
    # token diet: the rules, the title, the extra and the story's opening are the same in every call of this video
    head0 = tpl[:tpl.index("[INSERT STORY HERE]")]

    def build(rng):
        """(system part, message, whole prompt) asking for the beats `rng` (system + message == prompt)."""
        a = rng[0]
        body = "\n".join(f"B{k} ({_mmss(beats[k]['t'])}, {beats[k]['dur']:.0f} s): {beats[k]['text']}" for k in rng)
        before = " ".join(beats[k]["text"] for k in range(max(0, a - 6), a))
        story = (script or "")[:1500] + (f"\n…\n(just before these beats) {before}" if a else "")
        prompt = (tpl.replace("[INSERT TITLE HERE]", title or "").replace("[INSERT EXTRA HERE]", extra)
                  .replace("[INSERT STORY HERE]", story).replace("[INSERT BEATS HERE]", body))
        head = (head0.replace("[INSERT TITLE HERE]", title or "").replace("[INSERT EXTRA HERE]", extra)
                + (script or "")[:1500])
        return _split_prompt(prompt, head) + (prompt,)

    def ask(a):
        rng = range(a, min(len(beats), a + BEATS_PER_CALL)) if not isinstance(a, list) else a
        a = rng[0] if isinstance(rng, list) else a
        system, msg, prompt = build(rng)
        first = {}
        for attempt in range(2):
            ask_r = rng
            if attempt:
                _event("retry", who="footage beats", beats=f"{a}-{rng[-1]}")
                miss = [k for k in rng if k not in first]
                at_ = [k_ for k_, k in enumerate(rng) if k not in first]
                if first and _tok("BEATS_MISSING") and miss and at_[-1] - at_[0] + 1 == len(at_):
                    # token diet: a cut-off answer is asked again for the beats it left out, not the whole batch —
                    # only when they are ONE run of the batch (its 6 beats before stand in front of it); beats left
                    # out here and there are asked with the whole batch, as before: each keeps the beat before it
                    # ("he", "there") in the prompt
                    ask_r = miss
                    system, msg, prompt = build(ask_r)
                    _event("beats_missing", who="footage beats", beats=f"{a}-{rng[-1]}", asked=len(ask_r),
                           of=len(rng))
            try:
                with _asking(engine, "plan_beats", system) as sent:
                    items = engine._json_items(msg if sent else prompt, max_tokens=max(2500, len(ask_r) * 170))
            except (Exception, SystemExit) as e:           # noqa: BLE001 - asked once more, then left to neighbours
                _log(engine, f"  footage beats {a}-{rng[-1]}: did not parse ({str(e)[:80]})")
                continue
            got = {}
            for k, it in enumerate(items or []):
                if not isinstance(it, dict):
                    continue
                try:
                    b = int(str(it.get("b", ask_r[k] if k < len(ask_r) else ask_r[0] + k)).strip().lstrip("Bb"))
                except ValueError:
                    b = ask_r[k] if k < len(ask_r) else ask_r[0] + k
                if b in ask_r:
                    got.setdefault(b, it)
            rows = [it for it in items or [] if isinstance(it, dict)]
            if not got and len(rows) == len(ask_r):
                # every beat answered, numbered from 0 (or 1) again instead of this batch's own numbers: in order
                # (2026-11-23: thrown away twice, and the Die Hard and Terminator entries were searched as RoboCop)
                got = dict(zip(ask_r, rows))
                _log(engine, f"  footage beats {a}-{rng[-1]}: numbered from the start again — taken in order")
            if ask_r is not rng:                           # the first answer's beats stay, the missing ones join them
                merged = dict(first)
                merged.update(got)
                got = merged
            if len(got) >= 0.6 * len(rng):
                return got
            if len(got) >= len(first):
                first = got
        if len(first) < 0.6 * len(rng):
            _log(engine, f"  footage beats {a}-{rng[-1]}: only {len(first)} of {len(rng)} answered")
        return first                                       # the beats it did answer are kept

    with ThreadPoolExecutor(max_workers=_pick_workers()) as ex:      # (Frontier 6 speed, Q4: 6 at once)
        answers = dict(known)
        for part in ex.map(ask, starts):
            answers.update(part)
    if len(answers) < 0.5 * len(beats):
        return []
    needs, prev = [], None
    for k, b in enumerate(beats):
        it = answers.get(k)
        mode = str((it or {}).get("mode") or "").strip().lower()
        if mode not in ("literal", "illustrative", "none"):
            mode = "literal" if it else "illustrative"
        qs = [" ".join(str(q).split())[:90] for q in ((it or {}).get("queries") or []) if isinstance(q, str) and q.strip()]
        qs = list(dict.fromkeys(qs))[:(4 if k in known else nq)]      # (the story's other version: word for word)
        subject = " ".join(str((it or {}).get("subject") or "").split())[:160]
        need = " ".join(str((it or {}).get("need") or "").split())[:140]
        person = _person_name((it or {}).get("person"))
        if not it and prev is not None:               # unanswered: the neighbour's subject and searches
            qs, subject, need, person = list(prev["qs"]), prev["subject"], prev["need"], prev.get("person", "")
        if mode == "none":
            qs = []
        x = {"w": k, "t": b["t"], "dur": b["dur"], "q": qs[0] if qs else "",
             "q2": qs[1] if len(qs) > 1 and cfg.get("second_search", True) else "", "qs": qs,
             "need": need or subject, "subject": subject, "mode": mode, "text": b["text"][:1400], "beat": True,
             "person": person}
        needs.append(x)
        if qs:
            prev = x
    for x in needs[:10]:
        _log(engine, f"  {_mmss(x['t'])}  [{x['mode'][:4]}] {x['subject'][:60] or '—'} — {x['q'] or '—'}")
    return needs


def is_literal(needs: list) -> bool:
    """Whether a needs list is the literal one (beats), not windows."""
    return any(isinstance(x, dict) and x.get("beat") for x in needs or [])


def literal_budget(cfg: dict, runtime: float) -> dict:
    """How far the literal search reaches, scaled with the film: distinct searches, videos watched (the shot logs are
    the cost), and how many results of each search are candidates. A 2.5-minute autostyle film: 40 searches, 35 videos
    (the window path: 10 and ~23); a 30-minute one tapers to half the per-minute rate (240 / 210)."""
    minutes = max(0.5, float(runtime or 0) / 60.0)
    strict = (cfg or {}).get("literal") == "strict"
    taper = max(0.5, 1.0 - max(0.0, minutes - 6.0) / 40.0)
    q_rate, v_rate = (16.0, 14.0) if strict else (12.0, 10.0)
    k = int((cfg or {}).get("candidates") or CANDIDATES)
    return {"searches": int(min(300, max(20, minutes * q_rate * taper))),
            "videos": int(min(320, max(24, minutes * v_rate * taper))),
            "k": k if minutes <= 8 else max(2, k - 1)}


def literal_queries(needs: list, budget: dict) -> list:
    """The searches to run: every beat's first search before any beat's second (literal beats before illustrative
    ones at each depth), the same search once, at most budget["searches"]."""
    depth = max([len(x.get("qs") or []) for x in needs] or [0])
    order, seen = [], set()
    for d in range(depth):
        for x in sorted(needs, key=lambda x: (x.get("mode") != "literal", float(x.get("t") or 0))):
            qs = x.get("qs") or []
            if d < len(qs):
                key = " ".join(qs[d].lower().split())
                if key not in seen:
                    seen.add(key)
                    order.append(qs[d])
    return order[:int(budget["searches"])]


def literal_candidates(needs: list, found: dict, budget: dict) -> None:
    """Each beat's candidate videos (x["videos"]) and spares (x["spare"]): the top budget["k"] results of each of its
    searches, taken in turn. The watch budget goes to coverage first — every beat's best video, then every beat's
    second — so no sentence is left without a video of its own while another watches its fifth."""
    k = int(budget["k"])
    for x in needs:
        lists = [[v["id"] for v in found.get(q, [])[:k]] for q in (x.get("qs") or [x.get("q"), x.get("q2")]) if q]
        mixed = []
        for i in range(max([len(l) for l in lists] or [0])):
            mixed += [l[i] for l in lists if i < len(l)]
        x["_all"] = list(dict.fromkeys(mixed))
    chosen, depth = [], 0
    while len(chosen) < budget["videos"]:
        more = False
        for x in sorted(needs, key=lambda x: (x.get("mode") != "literal", float(x.get("t") or 0))):
            if depth < len(x["_all"]):
                more = True
                v = x["_all"][depth]
                if v not in chosen:
                    chosen.append(v)
                    if len(chosen) >= budget["videos"]:
                        break
        if not more:
            break
        depth += 1
    ch = set(chosen)
    for x in needs:
        x["videos"] = [v for v in x["_all"] if v in ch]
        x["spare"] = [v for v in x["_all"] if v not in ch]
        x.pop("_all", None)


def literal_batches(needs: list, span_s: float = 70.0, most: int = 10) -> list:
    """Consecutive beats chosen together: up to `most` beats or about `span_s` seconds of narration per call."""
    out, cur, t0 = [], [], 0.0
    for x in needs:
        if cur and (len(cur) >= most or float(x.get("t") or 0) + float(x.get("dur") or 0) - t0 > span_s):
            out.append(cur)
            cur = []
        if not cur:
            t0 = float(x.get("t") or 0)
        cur.append(x)
    if cur:
        out.append(cur)
    return out


# ── 2. search ───────────────────────────────────────────────────────────────
def _official(channel: str, extra=()) -> bool:
    """A channel whose uploads are original footage: the built-in broadcasters and studios (OFFICIAL), or one of
    this title's own (look.youtube.official_extra — "Microsoft" also covers "Microsoft Research")."""
    if OFFICIAL.search(channel or ""):
        return True
    ch = " ".join(str(channel or "").lower().split())
    return bool(ch) and any(ch == n.lower() or ch.startswith(n.lower() + " ") for n in extra or ())


def search(q: str, n: int = 12, official: tuple = ()) -> list:
    """[{id, title, duration, channel}] for a query — Wagami's search (WAGAMI_API_KEY), else Algrow's, else yt-dlp's.
    `official`: this title's own original-footage channels (look.youtube.official_extra), ranked first like the built-in
    broadcasters."""
    rows = []
    # F5 / N10: the same search asked on this machine lately is answered from memory (search_memory)
    mem_ = search_memory("yt", q, n)
    said_ = False                               # an engine answered (an empty answer is then the truth, N10)
    w_said = False
    if mem_ is None:
        # Frontier 6 speed (10-16): Wagami's search first (FRONTIER_FAST_WAGAMI, WAGAMI_API_KEY) — Algrow and yt-dlp
        # only when it cannot answer (its answer is YouTube's own search: an empty one is not asked again elsewhere)
        # (footage express, 10-21: yt-dlp's flat search while every Wagami slot is busy — _search_split_or_wagami)
        got_w = _search_split_or_wagami(q, n)
        if got_w is not None:
            rows, said_, w_said = got_w, True, True
    key = _env("ALGROW_API_KEY") if mem_ is None and not w_said else ""
    if mem_:
        rows = mem_
    if key:
        # a 429 is waited out (N1, FRONTIER_FAST_SEARCH_WAIT): yt-dlp's search below goes through the cutting door
        try:
            got_ = algrow_search(q, n)
            said_ = got_ is not None
            for v in got_ or []:
                if v.get("type", "video") == "video" and v.get("video_id"):
                    rows.append({"id": v["video_id"], "title": v.get("title") or "",
                                 "duration": float(v.get("duration_seconds") or 0),
                                 "channel": v.get("channel_name") or ""})
        except (requests.RequestException, ValueError, AttributeError, TypeError):
            rows = []
    if not rows and mem_ is None and not w_said and ytdlp():
        try:
            t_ = time.time()
            # (with Wagami on, the search pool is wider than the machine's address may ask yt-dlp: _pool(4) at a time)
            with (_gate("ytsearch", _pool(4)) if _wagami() is not None else contextlib.nullcontext()):
                p = subprocess.run(ytdlp() + ["--flat-playlist", "--no-warnings", "-j", f"ytsearch{n}:{q}"],
                                   capture_output=True, text=True, timeout=120)
            _door_note("search", t_)
            if _REFUSED_RE.search(p.stderr or "") and not _proxy_on():
                _note_err(p.stderr)                          # refused: the proxy from now on (if there is one)
                if _proxy_on():
                    p = subprocess.run(ytdlp() + ["--flat-playlist", "--no-warnings", "-j", f"ytsearch{n}:{q}"],
                                       capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            _event("ytdlp_timeout", what="search", s=120)
            return []
        said_ = p.returncode == 0 and not _REFUSED_RE.search(p.stderr or "")
        for line in p.stdout.splitlines():
            try:
                v = json.loads(line)
            except ValueError:
                continue
            if v.get("id"):
                rows.append({"id": v["id"], "title": v.get("title") or "", "duration": float(v.get("duration") or 0),
                             "channel": v.get("channel") or v.get("uploader") or ""})
    if mem_ is None:
        search_keep("yt", q, n, rows, sure_empty=said_)
    rows = [v for v in rows if not blocked(v["id"], v["channel"])]      # youtube_blocklist.json
    # the two most relevant results may run to half an hour (a studio's full reveal, a long official film);
    # the rest stay short, so watching them stays cheap
    rows = [v for k, v in enumerate(rows) if v["duration"] <= (max(MAX_VIDEO_S, 1800) if k < 2 else MAX_VIDEO_S)]
    # "gameplay" in a title is someone playing with a facecam — unless it is the studio's own trailer or reveal
    rows = [v for v in rows if 25 <= v["duration"] and not (
        SKIP_WORDS.search(v["title"] + " | " + v["channel"]) and not (re.search(r"\bgameplay\b", v["title"], re.I)
                                               and re.search(r"\b(official|trailer|reveal)\b", v["title"], re.I)
                                               and not re.search(r"\b(reaction|reacts?|podcast|live ?stream)\b", v["title"], re.I)))]
    # YouTube's relevance order, but: a teaser under 45 seconds has little to show and goes last; a studio's,
    # broadcaster's or official upload goes before a re-upload; a video under ten minutes before a longer one
    is_off = lambda v: bool(re.search(r"\bofficial\b", v["title"], re.I)) or _official(v["channel"], official)
    return sorted(rows, key=lambda v: (v["duration"] < 45, not is_off(v), v["duration"] > 600))


# ── 2b. where a long video is worth watching: its own words ───────────────────────
def _label(w, h) -> int:
    """YouTube's quality label of a w x h picture: the height a 16:9 frame of its long side would have, or its short
    side if that is more — a 2.39 film at 1920x804, a 1.85 one at 1920x1038, a 4:3 1440x1080 transfer and a phone's
    1080x1920 are all "1080p". Only the per-title floors use it (the old 480 rule keeps the raw height)."""
    try:
        w, h = int(w or 0), int(h or 0)
    except (TypeError, ValueError):
        return 0
    return max(min(w, h), int(round(max(w, h) * 9 / 16))) if w > 0 and h > 0 else max(0, h)


def _height(vid: str, work: Path, label: bool = False) -> int:
    """The tallest picture a video offers (1080, 720, 360...), 0 when unknown. `label`: judged by YouTube's quality
    label (_label) instead of the raw height, so a widescreen film is not taken for a 804-line upload."""
    try:
        _source(vid, work)
        d = json.loads((work / "info" / f"{vid}.info.json").read_text(encoding="utf-8"))
        if label:
            return int(max([_label(f.get("width"), f.get("height")) for f in d.get("formats") or []
                            if (f.get("vcodec") or "none") != "none"] + [_label(d.get("width"), d.get("height"))]))
        return int(max([f.get("height") or 0 for f in d.get("formats") or []
                        if (f.get("vcodec") or "none") != "none"] + [d.get("height") or 0]))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):   # a probe that timed out: height unknown
        return 0


def transcript(vid: str, work: Path, original: bool = False) -> list:
    """[(second, words)] — what a video says, from YouTube's own captions (free: the info file lists them).
    English first when there is any (the shot log reads it); `original` puts the video's own language first,
    so a Czech documentary read as a source keeps its own names and numbers. [] for a video without captions
    (a music-only trailer). Cached in work/transcripts/."""
    out_f = work / "transcripts" / (f"{vid}.orig.json" if original else f"{vid}.json")
    if out_f.exists():
        try:
            cached = [tuple(x) for x in json.loads(out_f.read_text(encoding="utf-8"))]
            # an empty one without the info file was a refusal cached before 10-16 (see `known`): ask again
            if cached or (work / "info" / f"{vid}.info.json").exists():
                return cached
        except ValueError:
            pass
    rows, known = [], False     # known: YouTube answered. A video it refused to show is not "a video without captions"
    if not original and _wagami() is not None:
        # Frontier 6 speed (10-16): Wagami's captions first (FRONTIER_FAST_WAGAMI) — no yt-dlp probe through the proxy;
        # what it cannot answer is read from the info file as before
        got_w = _wagami_captions(vid)
        if got_w is not None:
            out_f.parent.mkdir(parents=True, exist_ok=True)
            out_f.write_text(json.dumps(got_w, ensure_ascii=False), encoding="utf-8")
            return got_w
    try:
        if _wagami() is not None and not (work / "info" / f"{vid}.info.json").exists():
            # (the candidates' heights came from Wagami, so this probe runs in plan_focus's pool: _pool(6) at a time,
            # the machine's own address kept polite as the probe pool kept it)
            with _gate("captions_probe", _pool(6)):
                _source(vid, work)
        else:
            _source(vid, work)
        d = json.loads((work / "info" / f"{vid}.info.json").read_text(encoding="utf-8"))
        subs, auto, lang = d.get("subtitles") or {}, d.get("automatic_captions") or {}, str(d.get("language") or "")
        order = [(subs, "en"), (auto, "en-orig"), (auto, "en")]
        if lang:
            own = [(subs, lang), (auto, f"{lang}-orig"), (auto, lang)]
            order = own + order if original else order + own
        order += [(auto, k) for k in auto if k.endswith("-orig")] + [(subs, k) for k in subs]
        fmt = None
        for table, key in order:
            fmt = next((f for f in table.get(key) or [] if f.get("ext") == "json3"), None)
            if fmt:
                break
        if fmt:
            r = requests.get(fmt["url"], timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            if r.ok:
                for e in (r.json().get("events") or []):
                    txt = " ".join("".join(x.get("utf8", "") for x in e.get("segs") or []).split())
                    if txt:
                        rows.append((round(float(e.get("tStartMs") or 0) / 1000.0, 1), txt))
                known = True
        else:
            known = True
    except (OSError, ValueError, requests.RequestException, subprocess.SubprocessError):
        rows = []
    if not known:
        # 10-16 (Mac mini): the bot check left no info file and an empty cache said "no captions" for good — a later
        # try (through the proxy, or once YouTube lets this computer in again) never asked again
        if original and _wagami() is not None:
            # (Frontier 6 speed: YouTube would not answer this computer — Wagami's captions in the video's own language)
            got_w = _wagami_captions(vid, original=True)
            if got_w:
                out_f.parent.mkdir(parents=True, exist_ok=True)
                out_f.write_text(json.dumps(got_w, ensure_ascii=False), encoding="utf-8")
                return got_w
        return rows
    out_f.parent.mkdir(parents=True, exist_ok=True)
    out_f.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


FOCUS_PROMPT = """You decide where to watch long YouTube videos for the footage of a video titled "[INSERT TITLE HERE]".

What the video needs, stretch by stretch:
[INSERT NEEDS HERE]

For each long video below you get its title, its length and what is said in it, twenty seconds at a time. In a
report, a documentary or an essay the pictures follow the words: where it talks about a person, event, place or
thing this video needs, it usually shows it. Choose the stretches of each video worth watching — wherever it
talks about anything this video needs (be generous: a good shot matters more than a minute saved), and its
opening minute when that is a montage of its best footage. Each stretch at least a minute; together at most
[INSERT MAX HERE] minutes of one video. A video that never touches what this video needs gets an empty list.

Return ONLY JSON: [{"id": "V1", "ranges": [["MM:SS", "MM:SS"]]}]

VIDEOS:
[INSERT VIDEOS HERE]"""


def plan_focus(engine, title: str, needs: list, videos: list, work: Path) -> dict:
    """{video id: None (watch it whole) | [[start, end], ...] (watch these stretches) | [] (skip it)}.

    A short video (a trailer, a news report) is watched whole, and so is one without captions. A long one is
    watched where its own words touch what the story needs — Claude reads its transcript — because a 25-minute
    essay may hold two usable minutes, and watching all of it cost twelve times as much. If the plan cannot be
    made, everything is watched whole, as before."""
    plan, long_ = {}, []
    tall = [v for v in videos if float(v.get("duration") or 0) > FOCUS_WHOLE_S]
    for v in videos:
        if v not in tall:
            plan[v["id"]] = None
    with ThreadPoolExecutor(max_workers=6) as ex:          # captions come from each video's info file, side by side
        said = dict(zip([v["id"] for v in tall], ex.map(lambda v: transcript(v["id"], work), tall)))
    for v in tall:
        if len(said.get(v["id"]) or []) < 8:
            plan[v["id"]] = None                   # nothing said to go by: watched whole, as before
            continue
        long_.append((v, said[v["id"]]))
    if not long_:
        return plan
    need_txt = "\n".join(f"- {x.get('need') or x.get('q')}: {str(x.get('text') or '')[:300]}" for x in needs)

    def block(k, v, words):
        buckets = {}
        for t, txt in words:
            buckets.setdefault(int(t // 20), []).append(txt)
        lines = [f"[{_mmss(b * 20)}] {' '.join(' '.join(x).split()[:28])}" for b, x in sorted(buckets.items())]
        return f"V{k} = \"{v['title'][:90]}\" ({v['channel'][:40]}, {_mmss(float(v.get('duration') or 0))})\n" + "\n".join(lines)

    def ask(chunk):
        ids = {f"V{k}": v for k, (v, _w) in enumerate(chunk, 1)}
        prompt = (FOCUS_PROMPT.replace("[INSERT TITLE HERE]", title or "")
                  .replace("[INSERT NEEDS HERE]", need_txt[:6000])
                  .replace("[INSERT MAX HERE]", str(int(FOCUS_MAX_S // 60)))
                  .replace("[INSERT VIDEOS HERE]", "\n\n".join(block(k, v, w) for k, (v, w) in enumerate(chunk, 1))))
        out = {}
        try:
            with _named(engine, "focus"):               # token diet: the kind of call (CALL_POLICY "focus")
                items = engine._json_items(prompt, max_tokens=1500)
        except (Exception, SystemExit) as e:        # noqa: BLE001 - no plan: those videos are watched whole
            _log(engine, f"  focus: no plan this time — watched whole ({str(e)[:80]})")
            return {v["id"]: None for v, _w in chunk}
        for it in items:
            v = ids.get(str((it or {}).get("id") or "")) if isinstance(it, dict) else None
            if v is None:
                continue
            dur, spans = float(v.get("duration") or 0), []
            for r in it.get("ranges") or []:
                if isinstance(r, (list, tuple)) and len(r) == 2:
                    a, b = _sec(r[0]), _sec(r[1])
                    if 0 <= a < b:
                        spans.append([max(0.0, a - 20.0), min(dur or b + 20.0, b + 20.0)])
            spans.sort()
            merged = []
            for a, b in spans:                       # stretches that touch become one
                if merged and a <= merged[-1][1] + 30.0:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            kept, total = [], 0.0
            for a, b in merged:                      # the story's own order: the first stretches first
                room = FOCUS_MAX_S - total
                if room < 45.0:
                    break
                b = min(b, a + room)
                kept.append([round(a, 1), round(b, 1)])
                total += b - a
            out[v["id"]] = kept
        for v, _w in chunk:
            out.setdefault(v["id"], None)            # not answered: watched whole
        return out

    chunks = [long_[i:i + 5] for i in range(0, len(long_), 5)]
    with ThreadPoolExecutor(max_workers=_pick_workers()) as ex:      # (Frontier 6 speed, Q4: 6 at once)
        for part in ex.map(ask, chunks):
            plan.update(part)
    return plan


# ── 3. log every shot of a video ───────────────────────────────────────────────
SHOTS_PROMPT = """You are logging real footage for a documentary. Watch the whole video itself, frame by frame.
ALL TIMES are strings "MM:SS.s" from the start of the video, e.g. "01:07.5" — never plain seconds.

Return ONLY JSON:
{"video": "one line: what this video is", "shots": [{"start": "MM:SS.s", "end": "MM:SS.s", "shows": "precise visual description, at most 20 words; name real people, places, products and years only if certain", "kind": "archive|news|modern|still|aerial|nature|event|game|presenter|interview|studio|graphic|title|screen|drama|animation", "text": "none|small|lower_third|large", "logo": "none|tl|tr|bl|br", "ai": false, "edit": false, "subs": false, "quality": 1-5}]}

Describe only what is on screen: never guess whether footage is official, leaked, fan-made or a concept.
List EVERY distinct shot longer than 1.5 seconds, in order. A new shot starts at every cut, dissolve,
fade or title card.
- kind: archive = old film or video of real events; news = news camera footage; modern = recent real
  footage; still = a photograph or document on screen; presenter = anyone speaking to camera; interview
  = a person being interviewed; studio = a news studio; game = footage of a video game itself (gameplay, an
  official trailer, an in-game cutscene); graphic/animation = other things made on a computer; drama = acted or
  reconstructed; screen = a phone or computer screen recording.
- text: small = a channel logo, bug or date stamp in a corner — however big the logo, if it sits in a corner
  (an AP or news logo) it is small, and its corner goes in "logo"; lower_third = a name caption; large = titles,
  subtitles, captions or tickers over the picture, and a watermark laid across the picture itself (a stock
  library's or film archive's name or web address over the middle: footageforpro.com, Pond5, Shutterstock, Getty,
  HUNTLEY) — look for it in every shot.
- logo: the corner a channel logo, bug or credit sits in: tl, tr, bl or br (top/bottom, left/right); none when
  there is none.
- ai: true when the picture looks AI-generated: waxy or melting faces, hands or lettering, shapes that morph,
  impossible detail or light, a too-perfect glossy "photo" of a historical scene.
- edit: true when the shot is another creator's own edit, not footage: a collage or split screen, a title,
  thumbnail or chapter card, a banner or graphic frame around the picture, circles, arrows or scribbles drawn
  on it, an animated explainer, a commentator or YouTuber on camera, a composite of people put side by side.
- subs: true when burned-in subtitles or captions in any language run over the picture (a news ticker too).
- quality: 5 = sharp, steady, well exposed; 1 = unwatchable."""


# Algrow's own side failing (speed 10-23, FRONTIER_FAST_DEAD_LANES): on 10-22 every video it took came back after a
# median 124 s (p90 315 s) of polling as "Failed to upload video for analysis." — its downloader blocked, 95 videos in
# restart 4 alone, 62 % of the watch's lane time. Counted as an outage (ProviderDown): three in a row rest the lane
# for FRONTIER_BREAKER_COOLDOWN_S (120 s, doubling), then one call tries it again. "yt-dlp queue is full" and "Video
# downloader is busy" (restarts 1-3) are the same downloader saying it is full: an outage at once. A failed upload can
# also be ONE video Algrow cannot fetch (private, age-gated) — and Algrow mostly gets the videos the lanes before it
# failed on — so it is an outage only from the FRONTIER_ALGROW_UPLOAD_STREAK-th (3rd) in a row with no finished
# analysis between (the breaker then opens at the 5th); the ones before are that video's answer, as before.
_ALGROW_DOWN = re.compile(r"downloader is busy|queue is full", re.I)
_ALGROW_UPLOAD = re.compile(r"failed to upload video", re.I)
_ALGROW_STREAK = [0]               # failed uploads in a row (a finished analysis starts it again)


def _algrow_upload_down() -> bool:
    """One more failed Algrow upload: whether the streak is long enough to call it Algrow's own outage."""
    with _BR_LOCK:
        _ALGROW_STREAK[0] += 1
        n = _ALGROW_STREAK[0]
    return n >= max(1, int(_num_env("FRONTIER_ALGROW_UPLOAD_STREAK", 3)))


_LANE_CAP = threading.local()      # _log_one's overflow cap for the call this thread is making (.s; None: no cap)


def _algrow_log(url: str, prompt: str, backoff_s: float = None) -> str:
    """Algrow's analyze-video for one YouTube link: the shot log's text. `backoff_s` (FRONTIER_FAST_DEAD_LANES; else
    _log_one's overflow cap YT_OVERFLOW_AFTER_S, 45 s, when another lane follows): its "too many" is waited on that
    long at most, then the next lane takes the video (Overflowed: no verdict on Algrow, and asked once more without the
    cap when every lane after it fails) — on 10-22 its 15 + 30 + 45 + 60 s of 429 waits came on top of the polling.
    None: the waits as before."""
    key = _env("ALGROW_API_KEY")
    h = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if backoff_s is None:
        backoff_s = getattr(_LANE_CAP, "s", None)
    cap = backoff_s if backoff_s is not None and _fast("DEAD_LANES") else None
    waited = 0.0
    for attempt in range(5):
        r = requests.post(f"{ALGROW}/api/analyze-video", headers=h, timeout=_timeout(90),
                          json={"video_url": url, "prompt": prompt[:4000], "media_resolution": "low"})
        if r.status_code != 429:
            break
        # Algrow allows 30 requests a minute (status checks included): wait as long as it says, then again
        m = re.search(r"in (\d+)\s*s", r.text or "")
        d = min(60, int(m.group(1)) + 2) if m else 15 * (attempt + 1)
        if cap is not None and waited + d > cap:
            _event("backoff_give_up", who="Algrow analyze-video", status=429, tries=attempt + 1,
                   waited_s=round(waited, 1), hint_s=int(m.group(1)) if m else 0)
            raise Overflowed(f"Algrow analyze-video HTTP 429 after {waited:.0f} s of waiting — the next watcher takes "
                             f"this one")
        _event("backoff", who="Algrow analyze-video", status=429, attempt=attempt + 2,
               wait_s=d, hint_s=int(m.group(1)) if m else 0)
        time.sleep(d)
        waited += d
    if not r.ok:
        raise RuntimeError(f"Algrow analyze-video HTTP {r.status_code}: {r.text[:160]}")
    jid = (r.json() or {}).get("job_id")
    t0 = time.time()
    while time.time() - t0 < 900:
        time.sleep(10)                     # several videos are watched at once; each check counts toward the limit
        try:
            g = requests.get(f"{ALGROW}/api/job-status/{jid}", headers=h, timeout=60).json()
        except (requests.RequestException, ValueError):
            continue
        st = str(g.get("status") or "").lower()
        if st == "completed":
            with _BR_LOCK:
                _ALGROW_STREAK[0] = 0
            return g.get("analysis_text") or ""
        if st in ("failed", "error", "cancelled"):
            why = str(g.get("error") or g)[:160]
            down = _fast("DEAD_LANES") and (bool(_ALGROW_DOWN.search(why))
                                             or (bool(_ALGROW_UPLOAD.search(why)) and _algrow_upload_down()))
            raise (ProviderDown if down else RuntimeError)(f"Algrow analysis failed: {why}")
    raise ProviderDown("Algrow analysis did not finish in 15 minutes")


GEMINI_MODELS = ("gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.5-flash", "gemini-2.5-flash")


OPENLUX_MODELS = ("gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash")

# Frontier 6 speed (10-16, Q2): Gemini 3 thinks at "high" when a request names no level — its slowest mode, and the
# shot log of a video is a looking job, not a reasoning one. The watcher (and footjudge's Gemini eyes) ask a Gemini 3
# Flash model for YT_WATCH_THINKING ("low"); Flash-Lite models think at "minimal" by default and are left alone; Gemini
# 2.x takes a thinking budget, not a level, and is left alone too. A model (or relay) that refuses the level (HTTP 400)
# is asked again without it and not offered it again in this process. FRONTIER_FAST_WATCH_THINK=0: as before.
_NO_THINK: set = set()


def gemini_thinking(model: str, base: str = "") -> dict:
    """The generationConfig.thinkingConfig for `model` on the endpoint `base` — {"thinkingLevel": "low"} — or {} (as
    before: nothing sent)."""
    m = str(model or "").strip().lower()
    level = (_env("YT_WATCH_THINKING") or "low").strip().lower()
    if not _fast("WATCH_THINK") or level in ("default", "off", "none", "0") or (str(base), m) in _NO_THINK:
        return {}
    if not re.match(r"(models/)?gemini-([3-9]|[1-9]\d)", m):
        return {}
    if "lite" in m and level != "minimal":
        return {}
    return {"thinkingLevel": level}


def gemini_no_think(base: str, model: str, r=None, who: str = "") -> None:
    """`model` on `base` refused a thinking level (HTTP 400): never offered it again in this process."""
    _NO_THINK.add((str(base), str(model or "").strip().lower()))
    _event("watch_think_refused", who=who or str(base)[:40], model=str(model)[:40],
           err=" ".join(str(getattr(r, "text", "") or "").split())[:140])


def _watch_busy(lane: str) -> bool:
    """Notes that this watcher lane answered "too many" just now (the wide watch pool narrows); always True."""
    _WATCH_429[str(lane)] = time.time()
    return True


def _gemini_upload(path: Path, key: str) -> str:
    """A local clip put on Gemini's Files API (free, kept 48 hours) — the only way a model that is not given a
    YouTube link can watch it. Returns the file uri to put in fileData."""
    meta = json.dumps({"file": {"display_name": path.name[:60]}})
    r = requests.post("https://generativelanguage.googleapis.com/upload/v1beta/files",
                      headers={"x-goog-api-key": key, "X-Goog-Upload-Protocol": "multipart"},
                      files={"metadata": (None, meta, "application/json"),
                             "file": (path.name, path.read_bytes(), "video/mp4")}, timeout=1800)
    if not r.ok:
        raise RuntimeError(f"Gemini upload HTTP {r.status_code}: {r.text[:160]}")
    f = (r.json() or {}).get("file") or {}
    name, uri = f.get("name"), f.get("uri")
    if not uri:
        raise RuntimeError(f"Gemini upload returned no file: {str(f)[:160]}")
    # a video is processed before it can be watched
    for _ in range(60):
        if str(f.get("state") or "").upper() == "ACTIVE":
            return uri
        time.sleep(5)
        g = requests.get(f"https://generativelanguage.googleapis.com/v1beta/{name}",
                         headers={"x-goog-api-key": key}, timeout=60)
        f = g.json() if g.ok else f
        if str(f.get("state") or "").upper() == "FAILED":
            raise RuntimeError("Gemini could not process the upload")
    raise ContentTimeout("Gemini is still processing the upload")


def _gemini_log(url: str, prompt: str, span: tuple = None, relay: bool = False, file: Path = None,
                backoff_s: float = None) -> str:
    """Google's own Gemini API, which takes a public YouTube link directly (a free tier covers hours of
    video a day) — and only a stretch of it when `span` is given. GEMINI_MODEL picks the model; without it the
    newest Flash that answers is used. `relay`: the same request through OpenLux, which speaks Google's native
    format (OPENLUX_API_KEY, OPENLUX_BASE_URL, OPENLUX_MODEL) at a fraction of the price. `backoff_s`: how long a
    throttled model is waited on (default 170 s, the old 25 + 55 + 90; shorter when an overflow lane is next)."""
    if relay == "custom":
        # your own Gemini-compatible watcher (Models & Keys → Footage watcher → Your own): its address is checked now
        # (https, never inside the network — apisafe), the key goes only in its own auth header, no redirect followed
        import apisafe
        cfg = custom_watcher()
        if not cfg:
            raise NotAsked("your own watcher is not set up — the next watcher takes this one")
        key, base = cfg["key"], apisafe.check_url(cfg["url"], resolve=True)
        headers = ({"x-goog-api-key": key} if cfg["auth"] == "google" else {"Authorization": f"Bearer {key}"}) \
            if key else {}
        headers["Content-Type"] = "application/json"
        models = [cfg["model"]]
    elif relay:
        key = _env("OPENLUX_API_KEY")
        base = (_env("OPENLUX_BASE_URL") or "https://api.openlux.ai").rstrip("/")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        models = [_env("OPENLUX_MODEL")] if _env("OPENLUX_MODEL") else list(OPENLUX_MODELS)
    else:
        key = _env("GEMINI_API_KEY")
        base = "https://generativelanguage.googleapis.com"
        headers = {"x-goog-api-key": key}
        models = [_env("GEMINI_MODEL")] if _env("GEMINI_MODEL") else list(GEMINI_MODELS)
    who = "your own watcher" if relay == "custom" else ("OpenLux" if relay else "Gemini")
    if file is not None:                             # not a YouTube link: the clip itself goes up first
        if relay:
            raise RuntimeError("a relay cannot take an uploaded file — the next watcher takes this one")
        video = {"fileData": {"fileUri": _gemini_upload(file, key), "mimeType": "video/mp4"}}
        span = None                                  # the copy is already cut to the stretch
    else:
        video = {"fileData": {"fileUri": url, "mimeType": "video/*"}}
    if span:
        video["videoMetadata"] = {"startOffset": f"{int(span[0])}s", "endOffset": f"{int(math.ceil(span[1]))}s"}
    body = {"contents": [{"parts": [video, {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                                 "mediaResolution": "MEDIA_RESOLUTION_LOW"}}
    last = ""
    lane = "custom" if relay == "custom" else ("openlux" if relay else "gemini")
    follow = relay != "custom"                         # your own address: a redirect could carry the key elsewhere
    for model in models:
        # Frontier 6 speed (Q2): a Gemini 3 Flash watches at YT_WATCH_THINKING ("low"), not at Gemini 3's default
        # "high" (gemini_thinking; FRONTIER_FAST_WATCH_THINK=0: nothing sent, as before)
        think = gemini_thinking(model, base)
        sent = dict(body, generationConfig=dict(body["generationConfig"], thinkingConfig=think)) if think else body
        r = requests.post(f"{base}/v1beta/models/{model}:generateContent", headers=headers, json=sent,
                          timeout=_timeout(900), allow_redirects=follow)
        if think and r.status_code == 400 and re.search(r"think", r.text or "", re.I):
            gemini_no_think(base, model, r, who)               # asked again as before, and never offered it again
            sent = body
            r = requests.post(f"{base}/v1beta/models/{model}:generateContent", headers=headers, json=sent,
                              timeout=_timeout(900), allow_redirects=follow)
        # the free tier counts requests per minute: a "too many" is waited out, not handed to a paid watcher — as
        # long as the server asks (its RetryInfo), else a growing wait — Q3, FRONTIER_FAST_BACKOFF=1 (default off until
        # a Q11-logged render is compared; the overflow lane's short budget turns it on): else 25, 55, 90 s as before
        bo = Backoff(f"{who} {model}", budget=170.0 if backoff_s is None else backoff_s, legacy=(25, 55, 90),
                     default=backoff_s is not None)
        while r.status_code in (429, 503) and _watch_busy(lane) and gemini_tier(lane, r) and bo.wait(r):
            r = requests.post(f"{base}/v1beta/models/{model}:generateContent", headers=headers, json=sent,
                              timeout=_timeout(900), allow_redirects=follow)
        # a model name this key, region or relay does not have: the next one
        if r.status_code == 404 or (r.status_code in (400, 403, 503) and re.search(r"model", r.text or "", re.I)
                                    and re.search(r"not (found|exist|support|available)|no available|invalid model",
                                                  r.text or "", re.I)):
            last = f"{model}: {r.text[:80]}"
            continue
        if not r.ok:
            extra = ""
            if r.status_code == 429:                 # the quota's scope and the server's own "come back in": the breaker
                hint = retry_after(r)
                scope = "per day" if re.search(r"PerDay", r.text or "") else ""
                extra = (f" (quota spent {scope}, retry in {hint:.0f} s)" if hint >= 600 or scope else
                         (f" (retry in {hint:.0f} s)" if hint else ""))
            body_txt = r.text[:160]
            if relay == "custom" and key:
                body_txt = body_txt.replace(key, "[key]")
            raise RuntimeError(f"{who} HTTP {r.status_code}{extra}: {body_txt}")
        try:
            d = r.json()
        except ValueError:
            raise ProviderDown(f"{who}: answer was not JSON")
        parts = (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text:                                 # a relay may answer 200 with an error body
            raise (ProviderDown if d.get("error") else RuntimeError)(f"{who} said: {str(d.get('error') or d)[:160]}")
        return text
    raise RuntimeError(f"no {who} model answered ({last}) — set {'OPENLUX' if relay else 'GEMINI'}_MODEL in .env")


def _copy_to_upload(vid: str, work: Path, span: tuple = None) -> Path:
    """_low_copy for a watcher lane: a copy that could not be made never reached the model (NotAsked)."""
    try:
        return _low_copy(vid, work, span)
    except Exception as e:                                     # noqa: BLE001 - the download's problem, not the model's
        raise NotAsked(str(e)) from e


def _low_copy(vid: str, work: Path, span: tuple = None) -> Path:
    """A small 360p copy (the first 20 minutes at most, or the stretch `span`) for the models that need the file."""
    a, b = (float(span[0]), float(span[1])) if span else (0.0, 1200.0)
    out = work / "low" / (f"{_safe(vid)}_{int(a)}_{int(b)}.mp4" if span else f"{_safe(vid)}.mp4")
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    if str(vid).startswith("ia:"):
        # an Archive film is one big file with no small format of its own — yt-dlp would fetch all 200 MB of it.
        # ffmpeg reads the stretch straight off the URL instead and writes a copy small enough to upload: ten
        # minutes at 360p and 10 frames a second is about 20 MB, and a shot log needs nothing more. A film the
        # Archive serves at a crawl is given FRONTIER_IA_COPY_S (150 s; 600 with FRONTIER_FAST_STRAGGLERS=0).
        b = min(b, a + 600.0)
        limit = _num_env("FRONTIER_IA_COPY_S", 150.0 if _fast("STRAGGLERS") else 600.0)
        proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-rw_timeout", "20000000", "-ss", f"{a:.1f}",
                                 "-i", _watch_url(vid), "-t", f"{b - a:.1f}", "-vf", "scale=-2:360", "-r", "10",
                                 "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", "-c:a", "aac", "-b:a", "48k",
                                 "-ac", "1", str(out)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            proc.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            # a film the Archive serves at a crawl (10-13: 10 minutes, then a second lane began it again): ffmpeg is
            # asked to stop ("q" — it finishes the file properly) and what came down so far is watched; the copy stays
            # for the next lane. The old way (FRONTIER_FAST_STRAGGLERS=0): killed and thrown away after 600 s.
            if _fast("STRAGGLERS"):
                try:
                    proc.stdin.write(b"q")
                    proc.stdin.close()
                    proc.wait(timeout=20)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            if proc.poll() is None:
                proc.kill()
                proc.wait()
                if out.exists():
                    out.unlink()
            if not out.exists() or out.stat().st_size <= 10000 or not _fast("STRAGGLERS"):
                if out.exists():
                    out.unlink()
                raise RuntimeError(f"{vid} came down too slowly to watch")
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        if out.exists() and out.stat().st_size > 10000:
            return out
        if out.exists():
            out.unlink()
        raise RuntimeError(f"could not fetch a small copy of {vid}")
    t_ = time.time()
    subprocess.run(ytdlp(vid) + ["-q", "--no-warnings", "-f", "bv*[height<=360]+ba/b[height<=360]/worst",
                              "--download-sections", f"*{a:.1f}-{b:.1f}", "--force-keyframes-at-cuts",
                              "--merge-output-format", "mp4",
                              "-o", str(out.with_suffix("")) + ".%(ext)s", _watch_url(vid)],
                   capture_output=True, text=True, timeout=900)
    _door_note("low_copy", t_)
    if not out.exists():
        raise RuntimeError(f"could not fetch a 360p copy of {vid}")
    return out


def _chat_log(endpoint: str, key: str, model: str, part: dict, prompt: str) -> str:
    body = {"messages": [{"role": "user", "content": [part, {"type": "text", "text": prompt}]}],
            "temperature": 0.2, "max_tokens": 12000}
    if model:
        body["model"] = model
    r = requests.post(endpoint, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                      json=body, timeout=_timeout(900))
    if not r.ok:
        raise RuntimeError(f"{endpoint.split('/')[2]} HTTP {r.status_code}: {r.text[:160]}")
    # some gateways answer 200 with an error body ({"code": 500, "msg": "..."}): that is a failure, not an
    # empty log — raising it lets the caller try again or hand the video to the next model
    try:
        d = r.json()
    except ValueError:
        raise ProviderDown(f"{endpoint.split('/')[2]}: answer was not JSON")
    text = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if not text:
        why = str(d.get("msg") or d.get("error") or d)[:160]
        down = bool(d.get("error")) or str(d.get("code") or "").startswith("5")
        raise (ProviderDown if down else RuntimeError)(f"{endpoint.split('/')[2]} said: {why}")
    return text


def _wavespeed_log(vid: str, prompt: str, work: Path, span: tuple = None) -> str:
    import wavespeed
    url = wavespeed.upload(_copy_to_upload(vid, work, span), work / "uploads.json")
    return _chat_log("https://llm.wavespeed.ai/v1/chat/completions", _env("WAVESPEED_API_KEY"),
                     _env("WAVESPEED_GEMINI_MODEL") or "google/gemini-3.7-flash",
                     {"type": "video_url", "video_url": {"url": url}}, prompt)


def _kie_upload(path: Path) -> str:
    import removebg
    name = removebg.kie_name(path)          # same name = same link on kie's host: name it by its content
    with open(path, "rb") as fh:
        r = requests.post("https://kieai.redpandaai.co/api/file-stream-upload",
                          headers={"Authorization": f"Bearer {_env('KIE_API_KEY')}"},
                          data={"uploadPath": "frontier", "fileName": name},
                          files={"file": (name, fh, "video/mp4")}, timeout=900)
    r.raise_for_status()
    d = (r.json() or {}).get("data") or {}
    url = d.get("downloadUrl") or d.get("fileUrl") or d.get("url")
    if not url:
        raise RuntimeError(f"kie upload returned no URL: {r.text[:160]}")
    return url


# kie.ai serves every Gemini model on a route of its own (api.kie.ai/<route>/v1/chat/completions) and takes old ones
# off its market: gemini-2.5-flash is gone, and a Windows buyer's 26-min render (10-22) got "The channel is not
# supported" from it on every video — the kie lane went dead for the whole run. The newest route kie still serves is
# used; one that answers "not supported" is left for the rest of the run and the next one is asked.
# KIE_WATCH_ROUTES (comma list, e.g. "gemini-3-8-flash-openai") replaces the list.
KIE_WATCH_ROUTES = ("gemini-3-8-flash-openai", "gemini-3-7-flash-openai", "gemini-3-6-flash-openai",
                    "gemini-3-5-flash-openai")
_KIE_ROUTES_GONE: set = set()
_KIE_CITE = re.compile(r"\s*\[cite:\s*[\d,\s]*\]")


def _kie_routes() -> list:
    raw = _env("KIE_WATCH_ROUTES")
    routes = [r.strip().strip("/") for r in raw.split(",") if r.strip()] if raw else list(KIE_WATCH_ROUTES)
    return [r for r in routes if r not in _KIE_ROUTES_GONE]


def _kie_log(vid: str, prompt: str, work: Path, span: tuple = None) -> str:
    # kie's gateway answers a busy minute with {"code": 500, "msg": "Network error, please try again later."}.
    # The upload is the slow part, so it is done once and only the watching is tried again.
    url = _kie_upload(_copy_to_upload(vid, work, span))
    last = None
    for route in _kie_routes():
        for wait in (0, 20, 60):
            if wait:
                _event("retry", who="kie watch", wait_s=wait, why=str(last)[:120])
                time.sleep(wait)
            try:
                text = _chat_log(f"https://api.kie.ai/{route}/v1/chat/completions", _env("KIE_API_KEY"), "",
                                 {"type": "image_url", "image_url": {"url": url}}, prompt)
                return _KIE_CITE.sub("", text)        # 3.8 Flash on kie tags lines "[cite: 1]" (live 10-22)
            except RuntimeError as e:                           # noqa: PERF203 - three tries, then the next model
                last = e
                if "HTTP 4" in str(e) or _ROUTE_GONE.search(str(e)):  # a route kie no longer serves is not retried
                    break
        if last is None or not _ROUTE_GONE.search(str(last)):
            break                                               # an answer about this video, an outage or a key: not the route
        _KIE_ROUTES_GONE.add(route)
        _event("kie_route_gone", route=route, why=str(last)[:120])
    if last is None:                                            # read as a dead lane (_ROUTE_GONE), like the answer itself
        raise RuntimeError("api.kie.ai said: The channel is not supported (every route in KIE_WATCH_ROUTES, earlier "
                           "in this run)")
    raise last


# Frontier 6 speed (10-16, Q2): an Internet Archive film is a file, not a YouTube link — Google's own Gemini takes an
# upload of it, WaveSpeed and kie a 360p copy, the OpenLux relay fetches it itself and stops at 64 MB, Algrow never.
# The PL run (10-16) sent 8 Archive films to the relay and got 2 usable shots in ~5 minutes. FRONTIER_FAST_IA_LANES=1
# (default): the relay is skipped for a film over OPENLUX_FILE_MB (60) or of unknown size, and a film no lane here can
# watch is not fetched at all (its cached shot log is still read). 0: as before.
_IA_SIZE: dict = {}              # Archive id -> the size of its file in MB (archiveorg.details), for the relay's limit


def _relay_takes(vid: str) -> bool:
    """Whether the OpenLux relay may be handed this non-YouTube file (FRONTIER_FAST_IA_LANES=0: always, as before)."""
    if not _fast("IA_LANES"):
        return True
    try:
        mb = float(_IA_SIZE.get(str(vid)) or 0)
    except (TypeError, ValueError):
        mb = 0.0
    return 0 < mb <= _num_env("OPENLUX_FILE_MB", 60.0)


def ia_lanes(vid: str = "", prefer: str = None) -> list:
    """The watcher lanes that could watch the Archive film `vid` now: those with a key that take a file (Gemini's
    upload, WaveSpeed, kie; the relay only for a small film), minus a lane whose key was refused or whose quota is
    spent. A lane cooling down after an outage still counts (it is tried again in minutes)."""
    out = []
    for who in watchers(prefer):
        if who in ("algrow", "custom") or (who == "openlux" and not _relay_takes(vid)):
            continue
        br = breaker(who)
        if _fast("BREAKERS") and (br.dead or br.quota_left() > 0):
            continue
        out.append(who)
    return out


def _ia_cached(vid: str, work: Path) -> bool:
    """A shot log of this film is on disk already (this job's catalog, or the machine's footage memory)."""
    cat = Path(work) / "catalog" / f"{_safe(vid)}.json"
    if cat.exists():
        return True
    try:
        return bool(_catalog_from_memory(vid, cat)) or cat.exists()
    except Exception:                                          # noqa: BLE001
        return False


def ia_watchable(films: list, work: Path, engine=None, prefer: str = None) -> list:
    """`films` (archiveorg candidates: id, size_mb…) less those no watcher here could watch (FRONTIER_FAST_IA_LANES):
    their size noted for the relay's limit; a film with a cached shot log always stays."""
    for c in films or []:
        if c.get("size_mb"):
            _IA_SIZE[str(c.get("id"))] = c.get("size_mb")
    if not _fast("IA_LANES"):
        return list(films or [])
    keep, out = [], []
    for c in films or []:
        (keep if (_ia_cached(c.get("id"), work) or ia_lanes(c.get("id"), prefer)) else out).append(c)
    if out:
        _log(engine, f"  Internet Archive: {len(out)} film(s) not watched — no watcher here takes a file that size "
                     f"(the OpenLux relay stops at 64 MB; Google's own Gemini, WaveSpeed or kie would) "
                     f"(FRONTIER_FAST_IA_LANES=0: try anyway)")
        _event("ia_unwatchable", n=len(out), films=[str(c.get("id"))[:60] for c in out[:5]])
    return keep


def focus_analysts(prefer: str = None) -> list:
    """The video models that can watch a stretch of a video, best first (Algrow takes whole YouTube links only).
    YT_FOCUS_ANALYST puts one first; `prefer` is this job's own look.youtube.watcher (None: the last job's)."""
    have = [n for n, key in (("gemini", "GEMINI_API_KEY"), ("openlux", "OPENLUX_API_KEY"), ("wavespeed", "WAVESPEED_API_KEY"),
                             ("kie", "KIE_API_KEY"))
            if _env(key)]
    if custom_watcher():                                 # your own watcher takes a stretch the way Gemini does
        have.append("custom")
        return _lane_order(sorted(have, key=lambda n: n != "custom"))
    first = (_env("YT_FOCUS_ANALYST") or (_PREFER["watcher"] if prefer is None else prefer)).lower()
    return _lane_order(sorted(have, key=lambda n: n != first))


def _log_one(vid: str, work: Path, prompt: str, span: tuple = None, prefer: str = None) -> dict:
    url = _watch_url(vid)
    text, last = None, None
    # a stretch goes to a model that can watch just that stretch; a whole video to the preferred watcher — and when
    # one fails (no credit left, a timeout), the next model with a key takes over
    lanes = focus_analysts(prefer) if span else watchers(prefer)
    # the last lane left (no overflow cap, its outage waited on, never left out for resting). FRONTIER_FAST_DEAD_LANES:
    # looked at again before every lane — one found spent while this video walked the lanes no longer counts as the
    # last one (_reachable); 0: the lanes not refused when the video began, as before
    dyn = _fast("DEAD_LANES")
    live = _reachable(lanes) or [""]
    last_lane = (lambda: (_reachable(lanes) or [""])[-1]) if dyn else (lambda: live[-1])
    try:
        import quotas                                    # 6.0.2: what each watcher may still be asked today
    except ImportError:                                  # pragma: no cover - shipped together
        quotas = None
    data = None
    tries = [(w, True) for w in lanes]                   # (lane, whether the overflow cap may apply)
    free_cap = _watch_free_cap() if quotas is not None and "gemini" in lanes else 0   # (speed 10-23 d1; 0: no cap)
    k = 0
    while k < len(tries):
        who, may_cap = tries[k]
        k += 1
        end = last_lane()
        if quotas is not None and who != end and may_cap and not quotas.allow(who):
            last = last or RuntimeError(f"{who} is resting ({quotas.why(who)})")
            continue
        # breakers (FRONTIER_FAST_BREAKERS): a provider that keeps failing is skipped for a while — the last lane left
        # waits for it, at most FRONTIER_OUTAGE_WAIT_S of the outage — and a refused key for the rest of the run
        br = breaker(who)
        if not br.acquire(wait=who == end):
            last = last or RuntimeError(f"{who} is skipped for now (it keeps failing)")
            continue
        # speed 10-23 (d1, FRONTIER_FAST_WATCH_FREE_PAR=1): a free Gemini key watches YT_GEMINI_FREE_PAR videos at
        # once; one that finds them taken goes to the next lane at once, and comes back here — waiting for a slot —
        # only when every lane after it failed (as an overflowed one does). Taken after the breaker (review 10-23): a
        # call napping through an outage never holds a slot the judge and the other videos share.
        held = False
        if free_cap and who == "gemini":
            held = quotas.take("gemini", free_cap, wait=who == end or not may_cap)
            if not held:
                br.release()                             # (a trial it claimed never went: the next call may try)
                last = last or RuntimeError(f"gemini is watching {free_cap} videos at once on its free tier — the next "
                                            f"watcher takes this one")
                _event("watch_free_full", who=who, vid=str(vid)[:40], cap=free_cap)
                tries.append((who, False))
                continue
        # a throttled lane is waited on only YT_OVERFLOW_AFTER_S (45 s) when another lane follows it — the video goes
        # to that lane instead of sleeping out the rest (FRONTIER_FAST_WATCH_CAP, on by default since 10-13: a render
        # must not stand still on one provider while another could watch; FRONTIER_FAST_WATCH_OVERFLOW=1 also puts
        # the OpenLux relay first)
        bo_s = (_num_env("YT_OVERFLOW_AFTER_S", 45.0)
                if (_fast("WATCH_CAP") or _fast("WATCH_OVERFLOW", False)) and who != end and may_cap else None)
        try:
            if who == "algrow":
                if "youtube.com" not in url:         # Algrow watches YouTube links only
                    raise NotAsked("not a YouTube link — the next watcher takes this one")
                _LANE_CAP.s = bo_s                   # (the overflow cap, read by _algrow_log)
                try:
                    text = _algrow_log(url, prompt)
                finally:
                    _LANE_CAP.s = None
            elif who == "gemini":
                # only YouTube can be watched by its link; an Archive film is uploaded (free) instead
                if "youtube.com" not in url:
                    text = _gemini_log(url, prompt, span, file=_copy_to_upload(vid, work, span))
                else:
                    try:
                        text = _gemini_log(url, prompt, span, backoff_s=bo_s)
                    except RuntimeError as e:
                        # some videos are closed to the API (age gate, embedding off): "403 PERMISSION_DENIED".
                        # A 360p copy of them is uploaded instead, which costs nothing but the download.
                        if "403" not in str(e) and "PERMISSION_DENIED" not in str(e):
                            raise
                        if failure_kind(e) in ("dead", "wallet") and _fast("BREAKERS"):
                            raise                    # the key itself is refused (billing): no copy through the door
                        # (Gemini answered — a 403 for this video: the provider is up whatever the copy does)
                        text = _gemini_log(url, prompt, span, file=_low_copy(vid, work, span))
            elif who == "openlux":
                if "youtube.com" not in url and not _relay_takes(vid):
                    # Frontier 6 speed (Q2): the relay fetches a non-YouTube file itself and stops at 64 MB ("64 MB
                    # limit", the PL run's 8 Archive films) — a film over OPENLUX_FILE_MB, or of unknown size, goes
                    # straight to the next watcher instead
                    raise NotAsked("the OpenLux relay fetches at most 64 MB of a file — the next watcher takes this one")
                text = _gemini_log(url, prompt, span, relay=True, backoff_s=bo_s)
            elif who == "custom":
                if "youtube.com" not in url:
                    raise NotAsked("your own watcher takes YouTube links only — the next watcher takes this one")
                text = _gemini_log(url, prompt, span, relay="custom", backoff_s=bo_s)
            elif who == "wavespeed":
                text = _wavespeed_log(vid, prompt, work, span)
            elif who == "kie":
                text = _kie_log(vid, prompt, work, span)
            data = _json_in(text)                        # 6.0.2: parsed here, so an unusable answer (OpenLux's prose
            if isinstance(data, list):                   # or an empty log) goes to the next lane instead of ending
                data = {"shots": data}                   # the video after the loop
            if not isinstance(data, dict) or not data.get("shots"):
                raise RuntimeError(f"{who}: the shot log did not parse: {str(text)[:120]}")
            br.ok()
            if quotas is not None:                       # its seconds count against Gemini's free day (YouTube only)
                quotas.record(who, quotas.seconds_of(span, data), youtube="youtube.com" in url)
            break
        except Exception as e:                                  # noqa: BLE001 - the next model may still answer
            last, text = e, None
            br.release() if isinstance(e, NotAsked) else br.record(e)
            if quotas is not None and not isinstance(e, NotAsked):
                quotas.bad_answer(who, str(e), retry_after(None, str(e)))   # a day quota, a rate limit, unusable
            _event("watch_lane_failed", who=who, vid=str(vid)[:40],
                   failure="not_asked" if isinstance(e, NotAsked) else (failure_kind(e) or "answer"),
                   err=" ".join(str(e).split())[:140])
            if isinstance(e, Overflowed) and may_cap:
                tries.append((who, False))       # every lane after it failed too: asked once more, without the cap
        finally:
            if held:
                quotas.give("gemini")            # (d1: the free key's slot, answered or not)
    if text is None:
        raise last or RuntimeError("no video model key (ALGROW_API_KEY, GEMINI_API_KEY, WAVESPEED_API_KEY or KIE_API_KEY)")
    return data


def can_focus() -> bool:
    """Whether a stretch of a long video can be watched on its own (a Gemini, WaveSpeed or kie key)."""
    return bool(focus_analysts())


def flagged(log) -> bool:
    """Whether a shot log carries the watcher's ai/edit/subs flags (written since 2026-09-30, "schema": 2). An older
    log has no subs flag at all — a missing flag is not a "no"."""
    if not isinstance(log, dict):
        return False
    try:
        if int(log.get("schema") or 0) >= CATALOG_SCHEMA:
            return True
    except (TypeError, ValueError):
        pass
    return any(isinstance(s, dict) and "subs" in s for s in log.get("shots") or [])


def shots(vid: str, work: Path, spans: list = None, cfg: dict = None) -> dict:
    """{"video": str, "shots": [{start, end, shows, kind, text, quality}]} — the shot log of one video (or of
    the stretches `spans` of it, each watched on its own and put back on the video's clock), cached in
    work/catalog/. The log does not depend on the story, so it is made once. `cfg`: this job's settings() —
    its watcher, and (strict_text + rewatch_flagless) a log from before the subs flag watched once more; the old
    log is kept in work/catalog_v1/ and used again if the new watch fails."""
    cat = work / "catalog" / f"{_safe(vid)}.json"
    prefer = cfg.get("watcher") if isinstance(cfg, dict) else None
    cached_only = _env("YT_CACHED_ONLY") in ("1", "true", "yes", "on")
    _catalog_from_memory(vid, cat, spans, cfg)        # F5: a log another job on this machine made of this video
    if cat.exists():
        try:
            log = json.loads(cat.read_text(encoding="utf-8"))
        except ValueError:
            log = None
        if log is not None:
            if not (isinstance(cfg, dict) and cfg.get("rewatch_flagless") and not cached_only and not flagged(log)):
                return log
            keep = work / "catalog_v1" / cat.name
            keep.parent.mkdir(parents=True, exist_ok=True)
            cat.replace(keep)
            try:
                return shots(vid, work, spans, dict(cfg, rewatch_flagless=False))
            except Exception:                                  # noqa: BLE001 - the old log is better than none
                if not cat.exists():
                    keep.replace(cat)
                return log
    # YT_CACHED_ONLY=1: build the video out of the shot logs already on disk and never pay a video
    # model for a new one — for finishing a render when the credit for watching has run out
    if cached_only:
        raise RuntimeError("not watched: only the videos already in the catalog are used (YT_CACHED_ONLY)")
    if not spans or not can_focus():
        data = _log_one(vid, work, SHOTS_PROMPT, prefer=prefer)
    else:
        def stretch(span):
            a, b = span
            got, summary, reach, tries = [], "", a, 0
            # a model can stop logging before the clip ends: the part it left out is watched once more
            while b - reach >= 8.0 and tries < 2:
                tries += 1
                a1 = max(a, reach - 1.0) if got else a
                part = _log_one(vid, work, SHOTS_PROMPT.replace(
                    "Watch the whole video itself, frame by frame.",
                    f"This clip is {_mmss(b - a1)} long, cut from a longer video. Watch all of it to its very last "
                    f"second, frame by frame.").replace("from the start of the video", "from the start of THIS CLIP"),
                    (a1, b), prefer=prefer)
                rows = [x for x in part.get("shots") or [] if isinstance(x, dict)]
                starts = [_sec(x.get("start")) for x in rows]
                # a model may still answer on the whole video's clock: the reading that puts the shots inside the stretch wins
                inside = lambda off: sum(1 for t in starts if a1 - 3 <= t + off <= b + 3)
                off = a1 if inside(a1) >= inside(0.0) else 0.0
                ends = []
                for x in rows:
                    s0, e0 = _sec(x.get("start")) + off, _sec(x.get("end")) + off
                    if s0 < 0 or e0 <= s0 or (got and s0 < reach - 1.0):
                        continue
                    got.append(dict(x, start=_clock(s0), end=_clock(min(e0, b))))
                    ends.append(e0)
                summary = summary or str(part.get("video") or "")
                if not ends:
                    break
                reach = max(ends)
            return got, summary

        data = {"video": "", "shots": [], "spans": spans}
        with ThreadPoolExecutor(max_workers=min(3, len(spans))) as ex:
            for got, summary in ex.map(stretch, spans):
                data["shots"] += got
                data["video"] = data["video"] or summary
        data["shots"].sort(key=lambda x: _sec(x.get("start")))
        for f in (work / "low").glob(f"{_safe(vid)}_*.mp4") if (work / "low").is_dir() else []:
            f.unlink(missing_ok=True)
        if not data["shots"]:
            raise RuntimeError("no shot in the watched stretches")
    cat.parent.mkdir(parents=True, exist_ok=True)
    # an Archive id holds a slash and a space, and the file it is cached in cannot: the id itself is written
    # inside, so a later job reading the catalogue back knows what to ask yt-dlp for
    data["id"] = vid
    data["schema"] = CATALOG_SCHEMA          # logged with the ai/edit/subs flags: a missing flag now means "no"
    cat.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    _catalog_to_memory(cat.name, data)       # F5: every later job on this machine reads it instead of watching again
    low = work / "low" / f"{_safe(vid)}.mp4"
    if low.exists():
        low.unlink()
    return data


def _res_tag(v: dict) -> str:
    """", 1080p" for the pick prompt — ", HD" when the YouTube Data API said HD and the height was never probed (F4)."""
    if not v.get("height"):
        return ""
    return ", HD" if v.get("hd_api") else ", " + str(v["height"]) + "p"


def _clock(t: float) -> str:
    return f"{int(t) // 60:02d}:{t - (int(t) // 60) * 60:04.1f}"


_GAME = re.compile(r"\b(game ?play|in-game|video ?game|trailer|cutscene|gta|grand theft auto|rockstar|playstation|xbox|"
                   r"leonida|vice city|los santos|red dead)\b", re.I)


def usable(log: dict, title: str = "", channel: str = "", vid: str = "", cfg: dict = None, height: int = 0,
           why: dict = None) -> list:
    """The shots a documentary can show: real footage, no presenter, no big text, long enough — and a video
    game's own footage (logs made before the "game" kind called it animation: a game video's animation is
    the game). Nothing from a blocked channel or video (youtube_blocklist.json), and no shot the watcher
    flagged as AI-looking, another creator's edit or subtitled (logs made before those flags: none flagged).
    `cfg`: this job's settings() — its kinds / text_ok / no_drawn, passed per call (without it: the last job's, as
    before) and its quality keys: strict_text (a log without the subs flag keeps only text "none"; "small" only as
    a logged corner logo) and min_height (a video `height` lines tall, 0 = unknown, below the floor for the
    shot's kind is out). `why`: a dict that counts why shots were left out (for audits)."""
    pref = cfg if isinstance(cfg, dict) else _PREFER
    strict = bool(isinstance(cfg, dict) and cfg.get("strict_text"))
    has_flags = flagged(log) if strict else True

    def drop(reason):
        if why is not None:
            why[reason] = why.get(reason, 0) + 1
    if blocked(vid or str(log.get("id") or ""), channel):
        drop("blocked")
        return []
    out = []
    about = f"{title} {log.get('video') or ''}"
    game_video = bool(_GAME.search(about))
    # a fan's concept trailer or a mod is not the game — judged by the video's real title and channel (the shot
    # log's own one-line summary calls an official cinematic trailer "conceptual" often enough)
    not_real = bool(title) and bool(re.search(r"\b(concept|fan[- ]?made|fanmade|unofficial|recreat\w*|remake|mods?|fake|"
                                              r"ai[- ]generated|what if)\b", title, re.I))
    for i, s in enumerate(log.get("shots") or []):
        if not isinstance(s, dict):
            continue
        a, b = _sec(s.get("start")), _sec(s.get("end"))
        kind = str(s.get("kind") or "").lower()
        if kind == "animation" and game_video:
            kind = "game"
        if kind == "game" and not_real:
            continue
        text = str(s.get("text") or "none").lower()
        try:
            q = float(s.get("quality") or 3)
        except (TypeError, ValueError):
            q = 3.0
        if pref.get("no_drawn") and kind in ("animation", "graphic", "still") and _DRAWN.search(str(s.get("shows") or "")):
            drop("drawn")
            continue
        if any(str(s.get(k)).strip().lower() in ("true", "yes", "1") for k in ("ai", "edit", "subs")):
            drop("flag")
            continue
        if (a < 0 or b - a < float(pref.get("clip_min_s") or CLIP_MIN_S) + 0.3 or kind not in USABLE_KINDS + tuple(pref.get("kinds") or ())
                or text not in ("none", "small") + tuple(pref.get("text_ok") or ()) or q < 3):
            drop("kind" if kind not in USABLE_KINDS + tuple(pref.get("kinds") or ()) else
                 "text" if text not in ("none", "small") + tuple(pref.get("text_ok") or ()) else
                 "quality" if q < 3 else "short")
            continue
        corner = str(s.get("logo") or "").strip().lower()
        old_small = not has_flags and bool(cfg.get("flagless_small")) if strict else False
        if strict and text == "small" and not (corner in _CORNERS if has_flags else old_small):
            # "small" is a corner logo only when the log says which corner (and it is cropped away there); in an
            # old log, or without a corner, it was as often a caption along the bottom
            drop("text_small_unplaced" if has_flags else "text_flagless")
            continue
        if (strict and not has_flags and text not in ("none",) + (("small",) if old_small else ())
                + tuple(pref.get("text_ok") or ())):
            drop("text_flagless")
            continue
        # old TV news (a shot or, when the shot names no year, its video dated before 2005) is judged by the archive
        # floor: the 1980s broadcast exists only at SD
        old_news = bool(isinstance(cfg, dict) and cfg.get("min_height") and kind == "news" and _old_news(s, about))
        fl = (floor_for(cfg, "archive" if old_news else kind, vid or str(log.get("id") or ""))
              if isinstance(cfg, dict) else 0)
        if fl and height and height < fl:
            drop("height")
            continue
        out.append({"i": i, "start": a, "end": b, "shows": str(s.get("shows") or "")[:160], "kind": kind,
                    "text": text, "logo": corner if corner in _CORNERS else ""})
        if old_news:
            out[-1]["era"] = "old"
    return out


def _years(text) -> list:
    """The years 1800-2049 a text names ("1983", "the 1950s")."""
    return [int(y) for y in re.findall(r"(?<!\d)(1[89]\d\d|20[0-4]\d)(?!\d)", str(text or ""))]


_ARCHIVAL = re.compile(r"\b(archiv\w*|vintage (?:news|tv|footage|broadcast)|old (?:news|footage|broadcast)|"
                       r"black[- ]and[- ]white|grainy|vhs|newsreel|period (?:news|footage))\b", re.I)
_BROADCAST = re.compile(r"\b(news\w*|report\w*|broadcast\w*|bulletin|segment|telecast|tv|television)\b", re.I)


def _old_news(shot: dict, about: str) -> bool:
    """A news shot from before 2005: the shot names such a year and calls itself archive footage, or names no year
    while its video is a broadcast that names one and no later year ("1985 WBZ-TV news report"). A modern report
    ABOUT the past ("a 1950s style studio", "Machinists Lodge 1947") stays modern."""
    ys = _years(shot.get("shows"))
    if ys:
        return min(ys) < 2005 and bool(_ARCHIVAL.search(str(shot.get("shows") or "")))
    ys = _years(about)
    return bool(ys) and max(ys) < 2005 and bool(_BROADCAST.search(about or ""))


# ── 3b. namesakes: a video about someone else with the same name is out, whole ──────────────
NAMESAKE_PROMPT = """A documentary titled "[INSERT TITLE HERE]" is about the people, places and events in this narration:
[INSERT NARRATION HERE]

Below are YouTube videos found for its footage (title, channel, what the video is). Which of them are about a
DIFFERENT person, place or thing that only shares a name (or a surname) with what this documentary is about?
Examples: the American mafia killer Richard Kuklinski "The Iceman" in a film about the Polish colonel Ryszard
Kukliński; a band, a film, a ship or a city named after the subject; another man with the same surname. A video
that is about the subject itself, its era or its places is NOT a namesake, even when it spells the name differently.
Only a SHARED NAME makes a namesake: a video about any person, place, building or time the narration names anywhere
(the city in that year, the prison where he died, the agency he worked for) is NOT one, and neither is a video that
merely seems off-topic but shares no name with anything here — choosing among those is the editor's job, not yours.

VIDEOS:
[INSERT VIDEOS HERE]

For EVERY video answer one object, in order:
{"n": 1, "verdict": "same", "name": "", "theirs": "who or what the video is really about, at most 8 words"}
- "same": about this documentary's own subject, people, places, organisations or era — any place, building or time
  the narration names counts (the city in that year, the prison, the agency's headquarters).
- "namesake": about a DIFFERENT person, place or thing that shares a name with one in the narration; "name" = that
  shared name, written as the video writes it.
- "other": anything else — off-topic, generic, unclear. It is NOT left out: the editor decides.
Return ONLY the JSON array."""


def namesakes(engine, title: str, script: str, videos: list) -> set:
    """The ids of the candidate videos that are about a namesake of the story's subject — another man with the same
    surname, a film or a band named after it — asked once for all of them. Such a video is out as a whole: every shot
    of the Iceman interview is the wrong Kukliński, however well a single shot might seem to fit a sentence.
    [{id, title, channel, summary}] in; an unanswered call keeps them all (and says so).

    Speed 10-23 (FRONTIER_FAST_NAMESAKES_PAR=1, default off until the offline replay on Concorde's 116 videos gives
    the same flagged ids): the videos in chunks of FRONTIER_NAMESAKES_CHUNK (30), four calls at once, the same prompt
    and narration for each — the verdict is per video against the story's subject, so a chunk keeps its inputs; one
    call of 116 videos wrote 5,000 tokens for 37.5 s. An unanswered chunk keeps its own videos."""
    rows = [v for v in videos if v.get("id")]
    if not rows or engine is None or not hasattr(engine, "_json_items"):
        return set()
    size = max(5, int(_num_env("FRONTIER_NAMESAKES_CHUNK", 30)))
    if _fast("NAMESAKES_PAR", False) and len(rows) > size:
        chunks = [rows[i:i + size] for i in range(0, len(rows), size)]
        with ThreadPoolExecutor(max_workers=max(1, min(4, len(chunks)))) as ex_n:
            parts = list(ex_n.map(lambda c_: _namesakes_of(engine, title, script, c_, say=False), chunks))
        out = set().union(*parts)
        if out:
            _log(engine, f"  {len(out)} video(s) about a namesake left out: "
                         + "; ".join(str(v.get("title") or v["id"])[:50] for v in rows if v["id"] in out)
                         + f" ({len(chunks)} checks at once, FRONTIER_FAST_NAMESAKES_PAR)")
        return out
    return _namesakes_of(engine, title, script, rows)


def _namesakes_of(engine, title: str, script: str, rows: list, say: bool = True) -> set:
    """namesakes() for one call's videos `rows` (each with an id): the ids it flags; `say`: log them."""
    lines = "\n".join(f"{k}. \"{str(v.get('title') or '')[:100]}\" ({str(v.get('channel') or '')[:40]}) — "
                      f"{str(v.get('summary') or '')[:160]}" for k, v in enumerate(rows, 1))
    prompt = (NAMESAKE_PROMPT.replace("[INSERT TITLE HERE]", title or "")
              .replace("[INSERT NARRATION HERE]", str(script or "")[:2500]).replace("[INSERT VIDEOS HERE]", lines))
    try:
        with _named(engine, "namesakes"):                   # token diet: the kind of call (one per video)
            got = None
            if _ab("HAIKU_NAMESAKES"):
                # token diet (lossy, V5.4: a safety check — A/B first): Haiku 5.5 answers; no Haiku on this route, or
                # an answer that fails, and Sonnet asks as before
                got = _haiku_items(engine, prompt, max(800, 45 * len(rows)))
                _log(engine, "  namesake check: " + ("Claude Haiku 5.5 answered (FRONTIER_TOKEN_AB_HAIKU_NAMESAKES)"
                                                    if got is not None else "Haiku 5.5 not available or no answer "
                                                    "— asked on the usual model"))
            if got is None:
                got = engine._json_items(prompt, max_tokens=max(800, 45 * len(rows)))
    except (Exception, SystemExit) as e:                    # noqa: BLE001 - the pick still has its own rule
        _log(engine, f"  namesake check skipped — {str(e)[:100]}")
        return set()
    # a namesake must really SHARE a name with the narration: asked for numbers alone, the check also threw out what
    # merely looked off-topic to it — "Moscow-1979" under the 1979 GRU sentence, "ADX Florence supermax" under the
    # prison he died in, "The Palm Jumeirah Project Video" in the Dubai film (2026-10-04); now every video gets a
    # verdict with an "other" way out, and a namesake's shared name is checked in both texts
    import unicodedata
    fold = lambda t: "".join(c for c in unicodedata.normalize("NFKD", str(t or "").lower().replace("ł", "l"))
                             if not unicodedata.combining(c))
    story = set(re.findall(r"[a-z0-9]{3,}", fold(f"{title} {script}")))
    out, other = set(), 0
    for k_, x in enumerate(got or [], 1):
        if isinstance(x, dict):
            try:
                k = int(x.get("n", k_))
            except (TypeError, ValueError):
                continue
            verdict = str(x.get("verdict") or "").strip().lower()
            if verdict == "other":
                other += 1
            if verdict != "namesake" or not 1 <= k <= len(rows):
                continue
            v = rows[k - 1]
            name = set(re.findall(r"[a-z0-9]{3,}", fold(x.get("name"))))
            theirs = set(re.findall(r"[a-z0-9]{3,}", fold(f"{v.get('title')} {v.get('channel')} {v.get('summary')}")))
            if name and name & story and name & theirs:
                out.add(v["id"])
            continue
        try:
            k = int(x)                                   # an answer in the old form: the numbers of the namesakes
        except (TypeError, ValueError):
            continue
        if 1 <= k <= len(rows):
            out.add(rows[k - 1]["id"])
    if out and say:
        _log(engine, f"  {len(out)} video(s) about a namesake left out: "
                     + "; ".join(str(v.get("title") or v["id"])[:50] for v in rows if v["id"] in out))
    return out


# ── 4. Claude chooses the shots ────────────────────────────────────────────────
PICK_PROMPT = """You are the editor of a documentary YouTube video titled "[INSERT TITLE HERE]". Below are
stretches of its narration and a log of real footage shots found on YouTube for them.

Edit the footage sentence by sentence: for every window, choose up to [INSERT N HERE] shots, each for the ONE
sentence of that window whose words it shows on screen — the viewer should see what they are hearing.
- A shot must show the actual person, place, event, object or era the words are about; failing that,
  something unmistakably about the same moment of the story. Sharing a brand name or a city is not
  enough: a stunt on a company's sign does not illustrate its market share. Never a shot that
  contradicts the words: the wrong country, the wrong decade, a different person, a different product.
- Every shot id is used at most once in the whole answer. Shots that seem to show the same photograph,
  document or moment count as one shot: choose only one of them. Picks for one window should differ
  from each other (a wide shot, a close shot, a different subject).
- Spread the edit over many videos. Never two shots of one continuous camera move (one drone flight, one pan, one
  long take of the same place): on screen they look like the same shot. More than three shots of one video in this
  answer only when no other video shows those sentences.
- This edit cuts every [INSERT CUT HERE] seconds: when the log has shots that fit, give each window at
  least [INSERT MIN HERE]. A sentence can get two or three shots in a row; a sentence nothing in the log shows gets none.
- Fewer shots, or none, is better than a poor match: moments without footage get maps, photos and graphics.
- Between two shots that show the same thing equally well, take the one from the sharper video (the p number).
- A sentence about the video's main subject that nothing in the log shows (a rumour, a private moment, a
  statement) may get a plain shot of that subject from the same period — never one tied to a different, dated
  event (a 2024 trophy ceremony under a 2026 sentence), and never a shot that shows another named person.
- Never a shot from a video about a namesake: another person, place or thing that only shares a name with the
  subject (the American killer Richard Kuklinski is not the Polish colonel Ryszard Kukliński).
- Video game footage (kind game) only when the narration is about that game — then it is the best footage there is.
  For a game not yet released, only the studio's own trailers and footage are real (and news reports showing
  them): another channel's "gameplay trailer", "concept" or "leaked gameplay" of it is fan-made or leaked — never.
[INSERT EXTRA HERE]
Return ONLY a JSON array, the shots of each window in the order they should play:
[{"w": <window number>, "shots": [{"id": "V2.7", "line": "the first 3 to 6 words of the sentence it shows, copied exactly"}]}]

WINDOWS:
[INSERT WINDOWS HERE]

SHOTS (id | seconds | kind | what it shows):
[INSERT SHOTS HERE]"""


def _own_line(line: str, text: str) -> str:
    """The sentence a pick names, as the narration really words it. The "line" (the first words of the sentence
    a shot shows) is how the edit finds that sentence on the voice; a line Claude paraphrased or half-translated
    matched nothing, and the shot fell back to an estimate. The window's own sentence that shares the most words
    with the line stands in — its first six words, verbatim — and a line that shares fewer than two words with
    any of them is left as it was."""
    import unicodedata
    fold = lambda t: "".join(c for c in unicodedata.normalize("NFKD", (t or "").lower().replace("ł", "l"))
                             if not unicodedata.combining(c))
    toks = lambda t: re.findall(r"[a-z0-9]+", fold(t))
    want = toks(line)
    if not want or not text:
        return line
    sents = [x.strip() for x in re.split(r"(?<=[.!?…])\s+", text) if x.strip()]
    head = " ".join(want[:6])
    for x in sents:                                   # verbatim already: keep it
        if " ".join(toks(x)[:len(want[:6])]) == head:
            return line
    best, score = None, 1
    for x in sents:
        tx = toks(x)
        sc = len(set(want[:8]) & set(tx[:14]))
        if sc > score:
            best, score = x, sc
    return " ".join(best.split()[:6]) if best else line


def _api_tag(v: dict) -> str:
    """GTA 6 LIVE: a source from Frontier's GTA 6 API (the official films, the logged stream clips) is marked so the
    editor takes it over a YouTube upload showing the same thing (the boss 2026-11-22: the script and the footage must
    match, and the API's footage is what the script was written to)."""
    if not v.get("gta6api"):
        return ""
    if v.get("official") is False:
        # the API's own rule for these: "play sparingly (one or two a video)"
        return (" [GTA 6 API stream clip: a player's moment from a stream — at most one or two in the whole video, "
                "only where no official Rockstar shot shows it]")
    return " [GTA 6 API footage: Rockstar's official film — the script was written to these shots, prefer them]"


def _pick(engine, title: str, needs: list, videos: list, cut_s: float = 4.0, cfg: dict = None) -> list:
    """[(need, vid, start, end, text, line)] — Claude's choice for one batch of windows. `cfg`: this job's
    settings() — the title's footage brief, editing taste and own official channels reach the editor."""
    ids, lines = {}, []
    # a full race broadcast logs hundreds of shots: Claude reads the ones whose words touch this stretch
    words = lambda t: {w for w in re.findall(r"[a-z0-9]+", str(t).lower()) if len(w) > 3}
    want = words(" ".join(f"{x.get('text', '')} {x.get('need', '')} {x.get('q', '')} {x.get('q2', '')}" for x in needs))
    guess = re.compile(r"\b(fan[- ]?made|conceptual|concept|unofficial|fake)\s*", re.I)
    for k, v in enumerate(videos, 1):
        lines.append(f'V{k} = "{v["title"][:90]}" ({v["channel"][:40]}{_res_tag(v)}){_api_tag(v)}')
        shots_ = sorted(v["usable"], key=lambda s_: (-len(words(s_["shows"]) & want), s_["start"]))[:SHOTS_PER_VIDEO]
        official = _official(v.get("channel") or "", (cfg or {}).get("official_extra") or ())
        for s in sorted(shots_, key=lambda s_: s_["start"]):
            sid = f"V{k}.{s['i']}"
            ids[sid] = (v["id"], s["start"], s["end"], s.get("text", "none") + (f"@{s['logo']}" if s.get("logo") else ""))
            # the video model guesses "fan-made concept" for a studio's own unreleased-game trailer: from the
            # studio's channel that guess is noise, and it made Claude skip the best footage there was
            shows = guess.sub("", s["shows"]) if official else s["shows"]
            lines.append(f"{sid}|{s['end'] - s['start']:.1f}|{s['kind']}|{shows}" if _ab("COMPACT_SHOTS") else
                         f"{sid} | {s['end'] - s['start']:.1f}s | {s['kind']} | {shows}")   # (token diet, lossy)
    if not ids:
        return []
    wins = "\n".join(f"W{x['w']} ({_mmss(x['t'])}) — footage wanted: {x['need'] or x['q']}\n  narration: {x['text'][:1400]}"
                     for x in needs)
    extra = (engine._extra_block() if hasattr(engine, "_extra_block") else "") + _taste_block(cfg, "pick")
    span = max(float(x.get("dur") or WINDOW_S) for x in needs)      # a wider window gets more shots
    per = max(PER_NEED, int(round(span / max(1.5, cut_s) * 1.2)))
    prompt = (_shots_head(PICK_PROMPT).replace("[INSERT TITLE HERE]", title or "").replace("[INSERT N HERE]", str(per))
              .replace("[INSERT CUT HERE]", f"{max(1.5, cut_s - 1):.0f} to {cut_s + 1:.0f}")
              .replace("[INSERT MIN HERE]", str(max(4, int(span / (cut_s + 1)))))
              .replace("[INSERT EXTRA HERE]", extra).replace("[INSERT WINDOWS HERE]", wins)
              .replace("[INSERT SHOTS HERE]", "\n".join(lines)))
    # token diet: the rules, the title, the extra and the taste (and the cut grid of windows this wide) as the system
    # prompt, the windows and their shots as the message
    head = (PICK_PROMPT[:PICK_PROMPT.index("WINDOWS:\n[INSERT WINDOWS HERE]")]
            .replace("[INSERT TITLE HERE]", title or "").replace("[INSERT N HERE]", str(per))
            .replace("[INSERT CUT HERE]", f"{max(1.5, cut_s - 1):.0f} to {cut_s + 1:.0f}")
            .replace("[INSERT MIN HERE]", str(max(4, int(span / (cut_s + 1))))).replace("[INSERT EXTRA HERE]", extra))
    system, msg = _split_prompt(prompt, head)
    try:
        with _asking(engine, "pick", system, keep_outer=True) as sent:
            items = engine._json_items(msg if sent else prompt, max_tokens=max(1200, len(needs) * 120))
    except SystemExit as e:
        _log(engine, f"  footage picks did not parse — {str(e)[:100]}")
        return []
    by_w = {x["w"]: x for x in needs}
    out, taken = [], set()
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            need = by_w.get(int(str(it.get("w")).lstrip("Wmw")))
        except ValueError:
            continue
        if need is None:
            continue
        for sh in (it.get("shots") or [])[:per]:
            sid = str(sh.get("id") if isinstance(sh, dict) else sh).strip()
            line = _own_line(str(sh.get("line") or "")[:80] if isinstance(sh, dict) else "", need.get("text") or "")
            if sid in ids and sid not in taken:
                taken.add(sid)
                out.append((need,) + ids[sid] + (line,))
    return out


PICK_LITERAL_PROMPT = """You are the editor of a documentary YouTube video titled "[INSERT TITLE HERE]". Below are the BEATS
of its narration — one sentence (or one phrase of a long sentence) each, with the subject it names — and a log of real
footage shots found on YouTube for them.

For every beat choose the shots that show THAT beat's subject as literally as possible: the viewer must see what they
are hearing, at that second. Rank, best first:
1. LITERAL — the very subject the beat names: the named person (only when the source video's title or channel, or the
   log's words for that shot, name that person — never a look-alike or another person of the same job), the named
   place or building (that one, not another tower or another city), the named object, the named event, in the right
   year or era.
2. ILLUSTRATIVE — the SAME subject in another year, the process the words describe in that same place (dredgers pumping
   sand under "pumping sand from the Gulf"), the institution the words name (its headquarters under "twenty-five years
   with the FBI"). Never across: another country's or city's film for a named place (a Dutch polder film under "they
   drained the Thames marshes"), another institution (the Pentagon for the CIA, the KGB for military intelligence),
   another case or another person's press conference, a decade other than a year the beat names (1990s tourists or
   modern drone footage under "1966") — those are WRONG, not illustrative.
3. GENERIC — b-roll of the film's topic (a skyline, a street, a facade of the same city) — ONLY for a beat marked
   [illustrative] (an abstract sentence: a number, a judgement, a closing line), and only one that contradicts nothing.
PEOPLE — a beat about a person (its "person") may show a person only when the source's title or channel, or the log's
words for that shot, name THAT person. Anyone else is WRONG under it — a portrait of the agency's director, an official
at a podium from another case, a reporter or a guide on location — and so is a person nobody names (a man smoking, an
agent at a desk, a figure walking): the viewer takes him for the person the words name. Such a beat may show the
places, things and documents of its story instead, or nothing.
Never a shot of another beat's subject, another person, another building, another event or another decade than the
beat's own. A [literal] beat that no shot shows literally or illustratively gets NO shots: a real photo, a map or the
real headline takes it — never unrelated b-roll.
- A beat of D seconds gets about D / [INSERT CUT HERE] shots (at least one when one fits), each different: another
  angle, scale or source. Never two shots of one continuous camera move (one drone flight, one pan, one long take).
- Every shot id at most once in the whole answer; shots that seem to show the same photograph or moment count as one —
  the same portrait shown by two news reports is one photograph.
- Spread the edit over many videos; more than two shots of one video only when nothing else shows those beats.
- Between two shots that show the subject equally literally, take the one without on-screen text, then the sharper
  video (the p number), then the taste below.
- Sharing a brand name or a city is not enough: a stunt on a company's sign does not illustrate its market share.
  Never a shot tied to a different, dated event (a 2024 trophy ceremony under a 2026 sentence).
- Never a shot from a video about a namesake (another person or place that only shares a name with the subject).
- Video game footage (kind game) only when the narration is about that game — then it is the best footage there is.
  For a game not yet released, only the studio's own trailers and footage are real (and news reports showing them):
  another channel's "gameplay trailer", "concept" or "leaked gameplay" of it is fan-made or leaked — never.
[INSERT EXTRA HERE]
For each beat give "person" (the one person it is about, full name; "" when none). For each shot give "match"
("literal", "illustrative" or "generic"), "person" (who the shot shows: the name its source or log gives; "unnamed" for
a person nobody names; "" when no one person is in the picture), "why" (at most 12 words: what in the picture is the
beat's subject) and "line" (the first 3 to 6 words of the beat — or of the part of a long beat it shows — copied
exactly).
Return ONLY a JSON array, the shots of each beat in the order they should play:
[{"b": <beat number>, "person": "", "shots": [{"id": "V2.7", "match": "literal", "person": "", "why": "...", "line": "..."}]}]

BEATS:
[INSERT BEATS HERE]

SHOTS (id | seconds | kind | what it shows):
[INSERT SHOTS HERE]"""
LITERAL_VIDEOS = int(os.environ.get("YT_LITERAL_VIDEOS", "24"))     # videos one literal pick reads, most relevant first
LITERAL_SHOTS = int(os.environ.get("YT_LITERAL_SHOTS", "16"))       # ...and the most relevant shots of each


def _subject_words(x: dict) -> set:
    stop = {"footage", "archive", "video", "film", "shot", "shots", "view", "illustrative", "with", "from", "the", "and",
            "that", "this", "their", "over", "into", "news", "report", "documentary"}
    return {w for w in re.findall(r"[a-z0-9]+", str(x).lower()) if len(w) > 3 and w not in stop}


# literal footage — who and when is on screen (review of the 2026-10-04 Dubai/FBI measurement): the editor called a
# J. Edgar Hoover portrait "illustrative" of "Hanssen joined the FBI in 1976", an unnamed man smoking played right before
# the real photo of Brian Kelley, a 1949 land-reclamation film stood for "dredge the Creek, 1959 to 1961" and 1980s faces
# for 1966. Its own labels are not enough: these checks run on what it answered and on the shot log's words.
_NO_PERSON = {"", "none", "no one", "nobody", "n/a", "na", "-", "no person", "nothing", "null"}
_HONORIFIC = {"an", "sheikh", "shaikh", "bin", "ibn", "bint", "al", "el", "mr", "mrs", "ms", "dr", "sir", "saint", "st", "de",
              "da", "van", "von", "der", "the", "president", "king", "queen", "prince", "princess", "general", "colonel",
              "agent", "officer", "director", "senator", "judge", "pope", "emir", "his", "her", "highness", "jr", "sr",
              "fbi", "cia", "kgb", "special", "former", "late", "of", "and"}
# a person the log does not name: "an FBI official speaks", "a man smoking", "the elderly man walking"
_ANON = re.compile(r"\b(?:a|an|the|one|single|lone|two|three|several)\s+(?:[\w'-]+\s+){0,3}?(?:man|men|woman|women|person|"
                   r"official|officials|agent|agents|officer|officers|guide|presenter|reporter|journalist|"
                   r"speaker|interviewee|narrator|host|guy|boy|girl|spokes(?:man|woman|person)|suspect|detective|"
                   r"soldier|worker|businessman|politician|diplomat|figure|individual|lawyer|attorney)\b", re.I)
_FACE = re.compile(r"\b(?:portrait|headshot|head shot|mug ?shot|booking photo|close-up of (?:a|an|the|his|her) face)\b",
                   re.I)
ERA_GAP = int(os.environ.get("YT_ERA_GAP", "8"))    # years between a beat's year and its footage's that still pass
_DECADE = re.compile(r"(?<!\d)(1[89]\d0|20[0-4]0)'?s\b")
_MODERN = re.compile(r"\b(modern|present[- ]day|contemporary|today'?s|nowadays|4k|8k|uhd|drone)\b", re.I)
_STILL = re.compile(r"\b(portrait|photo|photos|photograph\w*|mug ?shot|headshot|snapshot|still image|picture of)\b", re.I)
_MOVE = re.compile(r"\b(aerial|drone|fly ?over|flying over|fly-?through|bird'?s[- ]eye|helicopter|time-?lapse|pan|pans|"
                   r"panning|tracking)\b", re.I)


def _person_name(v) -> str:
    """A person's name as the editor or researcher answered it — "" for "none", "nobody" and the like."""
    s = " ".join(str(v or "").split())[:80].strip(" .")
    return "" if s.lower() in _NO_PERSON else s


def _unnamed(sp: str) -> bool:
    """Whether the editor's answer for who a shot shows is no name at all ("unnamed", "an FBI official", "a man")."""
    sp = str(sp or "").strip()
    if re.match(r"^(unnamed|unknown|unidentified|anonymous|not named|no name)\b", sp, re.I):
        return True
    return bool(re.match(r"^(a|an|the|some|one|two|several)\s", sp, re.I)) and \
        not re.search(r"\b[A-Z][a-z]{2,}\s+(?:[A-Z]\.\s+)?[A-Z][a-z]{2,}", sp)


def _name_toks(name: str) -> list:
    import unicodedata
    fold = "".join(c for c in unicodedata.normalize("NFKD", str(name or "").lower()) if not unicodedata.combining(c))
    raw = re.findall(r"[a-z]+", fold)
    # a patronymic names the father: "Mohammed bin Rashid" is not Rashid ("bin Rashid" left out of the match)
    return [t for i, t in enumerate(raw) if len(t) > 1 and t not in _HONORIFIC
            and not (i and raw[i - 1] in ("bin", "ibn", "bint"))]


def same_person(a: str, b: str) -> bool:
    """Whether two names are one person: the same first name (titles left out) and a shared later name, or one bare name
    that is the other's first or last ("Hanssen" = "Robert Philip Hanssen", "Sheikh Rashid" = "Rashid bin Saeed Al
    Maktoum"; "Sheikh Mohammed bin Rashid" is not "Sheikh Rashid", "J. Edgar Hoover" is not "Robert Hanssen")."""
    x, y = _name_toks(a), _name_toks(b)
    if not x or not y:
        return False
    if len(x) == 1 or len(y) == 1:
        one, other = (x, y) if len(x) == 1 else (y, x)
        return one[0] in (other[0], other[-1])
    return x[0] == y[0] and bool(set(x[1:]) & set(y[1:]))


def named_in(person: str, *texts) -> bool:
    """Whether any of `texts` names `person` (a capitalised name in it is that person, or the person's own last name of
    five letters or more stands in it as a word)."""
    if not person:
        return False
    toks = _name_toks(person)
    for t in texts:
        t = str(t or "")
        if not t:
            continue
        for cand in re.findall(r"(?:[A-Z][\w'.-]*\.?\s+){0,4}[A-Z][\w'.-]+", t):
            if same_person(cand, person):
                return True
        if toks and len(toks[-1]) >= 5 and toks[-1] in _name_toks(t):
            return True
    return False


def person_clash(beat_person: str, beat_text: str, shot_person, shows: str, source: str) -> str:
    """"" when a shot may play under a beat about `beat_person`; else why not. `shot_person` is who the editor said the
    shot shows (None: not answered). A beat about a person shows that person — named by the shot log, or by the source
    while the log names no stranger — or no person at all: never another named person, never a face nobody names."""
    if not beat_person:
        return ""
    sp = _person_name(shot_person) if shot_person is not None else ""
    if sp and _unnamed(sp) and not named_in(beat_person, sp):
        return f"a person nobody names, under a sentence about {beat_person}"
    kin = bool(re.search(r"\b(wife|husband|son|daughter|father|mother|brother|sister|family|children|parents)\b",
                         str(beat_text or ""), re.I))
    if sp and not same_person(sp, beat_person) and not named_in(sp, beat_text) \
            and not (kin and _name_toks(sp)[-1:] == _name_toks(beat_person)[-1:]):
        return f"{sp[:40]}, not {beat_person}"
    shows = str(shows or "")
    if (_ANON.search(shows) or _FACE.search(shows) or (sp and same_person(sp, beat_person))) \
            and not named_in(beat_person, shows) and not (named_in(beat_person, source) and not _ANON.search(shows)):
        return f"a person the source does not name as {beat_person}"
    return ""


def _year_spans(text) -> list:
    """[(first, last)] for every year and decade a text names ("1966", "the 1980s", "1959 to 1961")."""
    t = str(text or "")
    out = [(int(d), int(d) + 9) for d in _DECADE.findall(t)]
    return out + [(y, y) for y in _years(_DECADE.sub(" ", t))]


def era_clash(beat_text: str, subject: str, shows: str, source: str) -> str:
    """"" unless the footage's own year (the shot log's, else its video title's) lies more than ERA_GAP years from every
    year the beat names, or modern footage (4K, drone, "modern") plays under a beat set before 1995."""
    bs = _year_spans(f"{beat_text} {re.sub(r'^illustrative of [^:]*:', '', str(subject or ''), flags=re.I)}")
    if not bs:
        return ""
    ss = _year_spans(shows) or _year_spans(source)
    span = lambda sp: f"{min(a for a, _ in sp)}" + (f"-{max(b for _, b in sp)}" if max(b for _, b in sp) > min(a for a, _ in sp) else "")
    if ss:
        gap = min(max(0, max(a[0], b[0]) - min(a[1], b[1])) for a in bs for b in ss)
        return f"{span(ss)} footage under {span(bs)}" if gap > ERA_GAP else ""
    if max(b for _, b in bs) < 1995 and _MODERN.search(f"{shows} {source}"):
        # a building that still stands is the same subject in another year (the World Trade Centre's facade today under
        # "in 1979 he opened the World Trade Centre"); a place that changed (the Creek, a city) is not
        same = _subject_words(subject) & _subject_words(shows)
        if len(same) >= 3 or (len(same) >= 2 and same & _STRUCTURE):
            return ""
        return f"modern footage under {span(bs)}"
    return ""


_STRUCTURE = {"tower", "towers", "centre", "center", "building", "hotel", "bridge", "footbridge", "prison", "palace",
              "mosque", "cathedral", "church", "station", "headquarters", "stadium", "museum", "courthouse", "embassy",
              "monument", "statue", "castle", "fort", "dam", "lighthouse", "terminal"}


def _bag_of(shows: str) -> set:
    stop = {"the", "and", "with", "from", "into", "onto", "over", "photo", "photos", "photograph", "portrait", "image",
            "picture", "shot", "view", "close", "archive", "footage", "black", "white", "showing", "shows", "his", "her",
            "its", "their", "aerial", "wide", "low", "angle", "high", "drone", "pan", "panning"}
    return {w for w in re.findall(r"[a-z0-9]+", str(shows or "").lower()) if len(w) > 2 and w not in stop}


def literal_variety(engine, chosen: list, info: dict, runtime: float, notes: dict = None, say: bool = True) -> list:
    """The literal picks of all pick calls made varied before anything is cut (each call saw only its own beats): one
    photograph shown by two videos is one picture (the same smiling portrait from two news reports), one camera move is
    one shot (two cuts of one drone flight 12 s apart), and a source gives the film at most max(2, source_cap) picks —
    the editor's weakest first, never a beat's last one. The cut's own look check still runs after this."""
    shows_of = lambda vid, s, e: next((u.get("shows", "") for u in (info.get(vid) or {}).get("usable") or []
                                       if u["start"] == s and u["end"] == e), "")
    seen, out, gone = [], [], collections.Counter()
    for p in chosen:
        need, vid, s, e = p[0], p[1], float(p[2]), float(p[3])
        sh = shows_of(vid, p[2], p[3])
        b = _bag_of(sh)
        why = ""
        for vid2, s2, sh2, b2 in seen:
            if _STILL.search(sh) and _STILL.search(sh2) and b and b2 and len(b & b2) / len(b | b2) >= 0.6:
                why = "photograph"
                break
            if vid2 == vid and abs(s2 - s) < 30.0 and _MOVE.search(sh) and _MOVE.search(sh2):
                why = "camera move"
                break
        if why:
            gone[why] += 1
            continue
        seen.append((vid, s, sh, b))
        out.append(p)
    cap = max(2, source_cap(runtime))
    per_w = collections.Counter(int(p[0].get("w") or 0) for p in out)
    by_v = collections.defaultdict(list)
    for i, p in enumerate(out):
        by_v[p[1]].append(i)
    drop = set()
    for vid, idx in by_v.items():
        extra = len(idx) - cap
        if extra <= 0:
            continue
        rank = lambda i: (((notes or {}).get(tuple(out[i][1:4])) or {}).get("match") == "literal", -float(out[i][0].get("t") or 0))
        for i in sorted(idx, key=rank):
            if extra <= 0:
                break
            w = int(out[i][0].get("w") or 0)
            if per_w[w] > 1:
                drop.add(i)
                per_w[w] -= 1
                extra -= 1
    if drop:
        gone["over its source's share"] += len(drop)
        out = [p for i, p in enumerate(out) if i not in drop]
    if gone and say:                 # (say=False: CUT_EARLY's look ahead; the final pass says what went)
        _log(engine, "  literal variety: " + ", ".join(f"{n} pick(s) out ({k})" for k, n in gone.items()))
    return out


def _literal_cands(needs: list, videos: list, cfg: dict = None) -> list:
    """[(video, its shots by start)] — what one literal pick reads for `needs`: the LITERAL_VIDEOS videos most relevant
    to its beats, most relevant first, each with its LITERAL_SHOTS most relevant shots (_pick_literal; a film catalogue
    holds every call's)."""
    words = lambda t: {w for w in re.findall(r"[a-z0-9]+", str(t).lower()) if len(w) > 3}
    want = words(" ".join(f"{x.get('text', '')} {x.get('subject', '')} {' '.join(x.get('qs') or [])}" for x in needs))
    subj = set().union(*[_subject_words(x.get("subject") or "") for x in needs])

    def rel(v):
        hits = sorted((len(words(s_["shows"]) & want) for s_ in v["usable"]), reverse=True)[:6]
        return sum(hits) + 3 * len(words(f"{v.get('title', '')} {v.get('channel', '')}") & subj)
    out = []
    n_shots = _wide_shots()                  # token diet (lossy, FRONTIER_TOKEN_AB_WIDE_SHOTS): fewer in a wide / top-up
    if (cfg or {}).get("literal_shots") and n_shots == LITERAL_SHOTS:
        n_shots = max(1, int(cfg["literal_shots"]))          # the channel's own (look.youtube.literal_shots)
    for v in sorted(videos, key=lambda v: -rel(v))[:int((cfg or {}).get("literal_videos") or LITERAL_VIDEOS)]:
        shots_ = sorted(v["usable"], key=lambda s_: (-len(words(s_["shows"]) & want), s_["start"]))[:n_shots]
        out.append((v, sorted(shots_, key=lambda s_: s_["start"])))
    return out


_GUESS = re.compile(r"\b(fan[- ]?made|conceptual|concept|unofficial|fake)\s*", re.I)


def _literal_video(k, v: dict) -> str:
    """A video's line in a literal pick's shot list (and in a film catalogue)."""
    return f'V{k} = "{v["title"][:90]}" ({v["channel"][:40]}{_res_tag(v)}){_api_tag(v)}'


def _literal_line(sid: str, s: dict, official: bool) -> str:
    """A shot's line: id | seconds | kind[, on-screen text] | what it shows — the video model's guess "fan-made concept"
    left out for a studio's own channel."""
    shows = _GUESS.sub("", s["shows"]) if official else s["shows"]
    texty = str(s.get("text") or "none").startswith(("small", "large"))
    if _ab("COMPACT_SHOTS"):                 # token diet (lossy): "V3.12|3.4|news,T|what it shows" (SHOTS_HEAD_COMPACT)
        return f"{sid}|{s['end'] - s['start']:.1f}|{s['kind']}{',T' if texty else ''}|{shows}"
    return f"{sid} | {s['end'] - s['start']:.1f}s | {s['kind']}{', on-screen text' if texty else ''} | {shows}"


# the header over a pick's shot list, and its compact form (FRONTIER_TOKEN_AB_COMPACT_SHOTS)
SHOTS_HEAD = "SHOTS (id | seconds | kind | what it shows):"
SHOTS_HEAD_COMPACT = "SHOTS (id|seconds|kind|what it shows; \",T\" after the kind = on-screen text):"


def _shots_head(tpl: str) -> str:
    """A pick prompt template with the compact shot-list header when FRONTIER_TOKEN_AB_COMPACT_SHOTS is on."""
    return tpl.replace(SHOTS_HEAD, SHOTS_HEAD_COMPACT, 1) if _ab("COMPACT_SHOTS") else tpl


# token diet — ONE film catalogue for a wide pass or a top-up round: every video and shot any call of the pass would read
# (the same _literal_cands choice each call makes, so none is dropped), numbered once, in the cached system prompt; each
# call's message names only its own shots. FRONTIER_TOKEN_FOOTAGE_CATALOG=0: every call lists its shots itself.
CATALOG_HEAD = ("FILM CATALOGUE — the real footage found for this film: a line per video (V<n> = \"title\" (channel)), its "
                "shots under it (id | seconds | kind | what it shows). Every request below names the shots its beats may "
                "use; choose only from those.\n")
CATALOG_HEAD_COMPACT = CATALOG_HEAD.replace("(id | seconds | kind | what it shows)",
                                            "(id|seconds|kind|what it shows; \",T\" after the kind = on-screen text)")
CATALOG_ASK = "\n\nSHOTS for these beats — only these ids of the FILM CATALOGUE above, videos most relevant first:\n"


def literal_catalog(asks: list, cfg: dict = None) -> dict:
    """The film catalogue of a pass of literal picks `asks` [(beats, videos)]: {"text" (byte-identical for every call
    of the pass), "sid": {(video, shot i): "V<n>.<i>"}, "videos", "shots", "listing" (characters the calls' own shot
    lists would send), "ids" (characters of the calls' id lists)}."""
    order, shots, vids, listing, per_call = [], {}, {}, 0, []
    for batch, videos in asks:
        cands = _literal_cands(batch, videos, cfg) if batch and videos else []
        per_call.append(cands)
        for k, (v, shots_) in enumerate(cands, 1):
            vid = v["id"]
            if vid not in shots:
                order.append(vid)
                shots[vid], vids[vid] = {}, v
            listing += len(_literal_video(k, v)) + 1
            official = _official(v.get("channel") or "", (cfg or {}).get("official_extra") or ())
            for s in shots_:
                shots[vid].setdefault(s["i"], s)
                listing += len(_literal_line(f"V{k}.{s['i']}", s, official)) + 1
    lines, sid = [], {}
    for n, vid in enumerate(order, 1):
        v = vids[vid]
        lines.append(_literal_video(n, v))
        official = _official(v.get("channel") or "", (cfg or {}).get("official_extra") or ())
        for s in sorted(shots[vid].values(), key=lambda s_: (s_["start"], s_["i"])):
            sid[(vid, s["i"])] = f"V{n}.{s['i']}"
            lines.append(_literal_line(sid[(vid, s["i"])], s, official))
    ids = sum(len(_catalog_ask(cands, sid)) for cands in per_call)
    head = CATALOG_HEAD_COMPACT if _ab("COMPACT_SHOTS") else CATALOG_HEAD
    return {"text": head + "\n".join(lines) + "\n", "sid": sid, "videos": len(order),
            "shots": len(sid), "listing": listing, "ids": ids}


def _catalog_ask(cands: list, sid: dict) -> str:
    """One call's shots as catalogue ids, a line per video, its videos most relevant first (CATALOG_ASK follows)."""
    rows = []
    for v, shots_ in cands:
        got = [sid.get((v["id"], s["i"])) for s in shots_]
        if got and all(got):
            rows.append(got[0].split(".")[0] + ": " + " ".join(got))
    return "\n".join(rows)


def catalog_pays(cat: dict, calls: int) -> bool:
    """Whether one cached catalogue costs less than every call's own shot list, at the API's prompt-cache weights
    (written once at 1.25x, read by the other calls at 0.1x; the id lists written at 1.25x) against the own lists at
    1.0x — a call without a shared system prompt is not cached at all (DISABLE_PROMPT_CACHING=1), so that is the
    baseline it has to beat."""
    if not cat or calls < 2 or not cat.get("shots"):
        return False
    c = len(cat.get("text") or "")
    with_ = 1.25 * c + 0.1 * c * (calls - 1) + 1.25 * float(cat.get("ids") or 0)
    return with_ < 0.9 * float(cat.get("listing") or 0)


def _pick_literal(engine, title: str, needs: list, videos: list, cut_s: float = 4.0, cfg: dict = None,
                  notes: dict = None, catalog: dict = None) -> list:
    """[(need, vid, start, end, text, line)] like _pick, for literal beats: shots ranked by how literally they show
    each beat's own subject; a generic shot only for an [illustrative] beat. `notes` gets {(vid, start, end): {"match",
    "why"}} — clips.json records why each pick shows its sentence. `catalog` (literal_catalog, token diet): this
    pass's film catalogue goes in the system prompt and the message names only this call's shots — the same shots."""
    if not needs or not videos:
        return []
    cands = _literal_cands(needs, videos, cfg)
    ids, lines, about = {}, [], {}
    for k, (v, shots_) in enumerate(cands, 1):
        lines.append(_literal_video(k, v))
        official = _official(v.get("channel") or "", (cfg or {}).get("official_extra") or ())
        for s in shots_:
            sid = f"V{k}.{s['i']}"
            ids[sid] = (v["id"], s["start"], s["end"], s.get("text", "none") + (f"@{s['logo']}" if s.get("logo") else ""))
            about[sid] = (str(s.get("shows") or ""), f"{v.get('title') or ''} {v.get('channel') or ''}")
            lines.append(_literal_line(sid, s, official))
    if not ids:
        return []
    cut = max(1.5, float(cut_s or 4.0))
    beats = "\n".join(f"B{x['w']} ({_mmss(x['t'])}, {float(x.get('dur') or 0):.0f} s) [{x.get('mode') or 'literal'}] — "
                      f"subject: {x.get('subject') or x.get('need') or x.get('q')}"
                      + (f"; person: {x['person']}" if x.get("person") else "")
                      + f"\n  narration: \"{x['text'][:600]}\""
                      for x in needs)
    extra = (engine._extra_block() if hasattr(engine, "_extra_block") else "") + _taste_block(cfg, "pick")
    prompt = (_shots_head(PICK_LITERAL_PROMPT).replace("[INSERT TITLE HERE]", title or "")
              .replace("[INSERT CUT HERE]", f"{cut:.0f}")
              .replace("[INSERT EXTRA HERE]", extra).replace("[INSERT BEATS HERE]", beats)
              .replace("[INSERT SHOTS HERE]", "\n".join(lines)))
    # token diet: the rules, the title, the extra and the taste (the same for every pick of this video) as the system
    # prompt; the beats and their shots as the message
    head = (PICK_LITERAL_PROMPT[:PICK_LITERAL_PROMPT.index("BEATS:\n[INSERT BEATS HERE]")]
            .replace("[INSERT TITLE HERE]", title or "").replace("[INSERT CUT HERE]", f"{cut:.0f}")
            .replace("[INSERT EXTRA HERE]", extra))
    system, msg = _split_prompt(prompt, head)
    cat_ids = None
    sid_of = (catalog or {}).get("sid") or {}
    if system and sid_of and all((v["id"], s["i"]) in sid_of for v, shots_ in cands for s in shots_):
        # the pass's film catalogue: the same shots, numbered as the catalogue numbers them
        cat_ids, cat_about = {}, {}
        for k, (v, shots_) in enumerate(cands, 1):
            for s in shots_:
                cat_ids[sid_of[(v["id"], s["i"])]] = ids[f"V{k}.{s['i']}"]
                cat_about[sid_of[(v["id"], s["i"])]] = about[f"V{k}.{s['i']}"]
        system = head + catalog["text"]
        msg = "BEATS:\n" + beats + CATALOG_ASK + _catalog_ask(cands, sid_of)
    try:
        with _asking(engine, "pick", system, keep_outer=True) as sent:
            items = engine._json_items(msg if sent else prompt, max_tokens=max(1500, len(needs) * 260))
    except (Exception, SystemExit) as e:                     # noqa: BLE001 - this batch then has no footage
        _log(engine, f"  footage picks did not parse — {str(e)[:100]}")
        return []
    if sent and cat_ids is not None:
        ids, about = cat_ids, cat_about
    by_w = {int(x["w"]): x for x in needs}
    out, taken, generic_out, refused = [], set(), 0, collections.Counter()
    for it in items or []:
        if not isinstance(it, dict):
            continue
        try:
            need = by_w.get(int(str(it.get("b", it.get("w"))).strip().lstrip("BbWw")))
        except ValueError:
            continue
        if need is None:
            continue
        # the person this beat is about: the researcher's (needs.json) or, for beats planned before it asked, the
        # editor's — kept on the need, so supply.json, footjudge and the director's photo know it too
        bp = _person_name(need.get("person"))
        if not bp:
            # the editor's answer counts only when the beat's words point at a person (his name, or "he", "his wife")
            ed = _person_name(it.get("person"))
            if ed and not _unnamed(ed) and (named_in(ed, need.get("text") or "", need.get("subject") or "") or re.search(
                    r"\b(he|she|him|her|his|hers|himself|herself)\b", str(need.get("text") or ""), re.I)):
                bp = ed
        if bp and not need.get("person"):
            need["person"] = bp
        per = max(2, int(round(float(need.get("dur") or 0) / cut)) + 1)
        for sh in (it.get("shots") or [])[:per]:
            if not isinstance(sh, dict):
                continue
            sid = str(sh.get("id") or "").strip()
            match = str(sh.get("match") or "").strip().lower()
            if match not in ("literal", "illustrative", "generic"):
                match = "illustrative"
            if match == "generic" and need.get("mode") != "illustrative":
                generic_out += 1                              # a named subject never gets topic b-roll
                continue
            if sid not in ids or sid in taken:
                continue
            shows_, source_ = about.get(sid, ("", ""))
            # who is on screen: under a beat about a person, that person (named by the log, or by the source while the
            # log names no stranger) or nobody — whatever the editor labelled the match
            why_not = person_clash(bp, need.get("text") or "", sh.get("person") if "person" in sh else None, shows_,
                                   source_)
            # when: the footage's own year against the beat's (a confirmed shot of the beat's person is exempt: his
            # 2001 news portrait still shows the man who joined the FBI in 1976)
            if not why_not and not (bp and same_person(_person_name(sh.get("person")), bp) and named_in(bp, shows_)):
                why_not = era_clash(need.get("text") or "", need.get("subject") or "", shows_, source_)
            if why_not:
                refused["person" if (" not " in why_not or "names" in why_not) else "era"] += 1
                if notes is not None:
                    notes.setdefault("_refused", []).append({"w": need.get("w"), "video": ids[sid][0],
                                                             "start": ids[sid][1], "why": why_not[:120]})
                continue
            taken.add(sid)
            line = _own_line(str(sh.get("line") or "")[:80], need.get("text") or "")
            out.append((need,) + ids[sid] + (line,))
            if notes is not None:
                notes[ids[sid][:3]] = {"match": match, "why": " ".join(str(sh.get("why") or "").split())[:120],
                                       **({"person": _person_name(sh.get("person"))[:60]}
                                          if _person_name(sh.get("person")) else {})}
    if generic_out:
        _log(engine, f"  literal pick: {generic_out} generic shot(s) refused for sentences that name their subject")
    if refused:
        _log(engine, "  literal pick: " + ", ".join(f"{n} refused ({'wrong or unnamed person' if k == 'person' else 'wrong era'})"
                                                     for k, n in refused.items()))
    return out


# the editor labels its own picks generously: in the 2026-10-04 Dubai/FBI measurement a Moscow apartment block was
# "illustrative" of "he approached Soviet military intelligence", an FBI official from another spy case of "twenty-five
# years with the FBI", a talking head about the Rosenberg execution of "at least one agent was executed". A second,
# strict reading of every pick before anything is downloaded — a sentence left without a shot gets a real photo, map or
# headline from the director (supply.json "bare") instead of b-roll that only shares its topic
PICK_VERIFY_PROMPT = """You check an editor's footage picks for a documentary titled "[INSERT TITLE HERE]". For each pick:
the sentence it plays under, that sentence's subject, the source video's title, and what a logger wrote the shot shows.
Class each pick STRICTLY against its own sentence:
- LITERAL: the shot shows the very subject the sentence names — that person (the source is about them), that place or
  building, that object, that event — and nothing contradicts the year or era.
- ILLUSTRATIVE: the same subject in another year; the process the sentence describes (dredgers pumping sand under
  "pumping sand from the Gulf"); the institution it names (its headquarters); the person the sentence is about under a
  sentence about his life; for an abstract sentence (marked illustrative) a fitting real picture of the film's subject.
- GENERIC: topic b-roll that does not show what THIS sentence is about — a street, a building, a skyline, a crowd of the
  right city or country that is not the named place; a person speaking who is not the sentence's subject.
- WRONG: another named person (someone from a different case or event), another building, place, event or decade.
[INSERT EXTRA HERE]
Answer ONLY a JSON array, one object per pick: [{"id": "P1", "class": "GENERIC", "reason": "at most 12 words"}]

PICKS:
[INSERT PICKS HERE]"""


def verify_literal(engine, title: str, got: list, videos: list, notes: dict = None, cfg: dict = None) -> list:
    """The picks of one literal pick call read once more, strictly (PICK_VERIFY_PROMPT): WRONG goes; GENERIC goes under
    a sentence that names its subject when that sentence keeps a better shot, else stays marked. `notes` gets each
    pick's "verified" class (clips.json). An unanswered check keeps every pick.
    OFF unless YT_PICK_VERIFY=1 (or look.youtube.pick_verify: true): in the 2026-10-04 Dubai/FBI measurement it took
    3-10 of 24-38 picks and the films came out no more literal (Dubai 82 -> 73-54 %, FBI 62 -> 55-80 %, a text judge
    with +-10-20 points of noise) while holds grew — footjudge on the real frames stays the check that counts."""
    on = _env("YT_PICK_VERIFY").lower() in ("1", "on", "yes", "true") or bool((cfg or {}).get("pick_verify"))
    if not on or not got or engine is None or not hasattr(engine, "_json_items"):
        return got
    by_v = {v["id"]: v for v in videos or []}
    lines = []
    for k, (need, vid, s, e, _text, _line) in enumerate(got, 1):
        v = by_v.get(vid) or {}
        shows = next((u.get("shows", "") for u in v.get("usable") or [] if u["start"] == s and u["end"] == e), "")
        lines.append(f'P{k} — sentence: "{str(need.get("text") or "")[:300]}" | subject: '
                     f'{need.get("subject") or need.get("need") or "?"} ({need.get("mode") or "literal"} sentence) | '
                     f'source: "{str(v.get("title") or "")[:100]}" ({str(v.get("channel") or "")[:40]}) | shot: {shows[:200]}')
    extra = _taste_block(cfg, "pick") if cfg else ""
    prompt = (PICK_VERIFY_PROMPT.replace("[INSERT TITLE HERE]", title or "").replace("[INSERT EXTRA HERE]", extra)
              .replace("[INSERT PICKS HERE]", "\n".join(lines)))
    try:
        with _named(engine, "pick.verify"):                  # token diet: the kind of call (off by default)
            items = engine._json_items(prompt, max_tokens=max(800, 40 * len(got)))
    except (Exception, SystemExit) as e:                     # noqa: BLE001 - the judge after the cut still looks
        _log(engine, f"  literal check skipped — {str(e)[:100]}")
        return got
    cls = {}
    for k, it in enumerate(items or [], 1):
        if isinstance(it, dict):
            try:
                n = int(str(it.get("id", k)).strip().lstrip("Pp"))
            except ValueError:
                continue
            c = str(it.get("class") or "").strip().upper()
            if c in ("LITERAL", "ILLUSTRATIVE", "GENERIC", "WRONG"):
                cls[n] = c
    if len(cls) < 0.6 * len(got):
        _log(engine, f"  literal check: only {len(cls)} of {len(got)} picks answered — all kept")
        return got
    # WRONG always goes. GENERIC under a sentence that names its subject goes when that sentence keeps a better shot;
    # as its only shot it stays, marked — supply_note then counts the sentence bare, so the director's real photo, map
    # or headline goes on it first and the generic shot only fills what is left (dropping them all left the FBI sim
    # 14 of 24 cuts and 11-17 s frozen holds, worse than topic b-roll)
    better = {int(p[0].get("w") or 0) for k, p in enumerate(got, 1) if cls.get(k) in ("LITERAL", "ILLUSTRATIVE")}
    out, gone = [], collections.Counter()
    for k, p in enumerate(got, 1):
        c = cls.get(k, "")
        if notes is not None and c:
            notes.setdefault(p[1:4], {})["verified"] = c.lower()
        if c == "WRONG" or (c == "GENERIC" and p[0].get("mode") != "illustrative"
                            and int(p[0].get("w") or 0) in better):
            gone[c.lower()] += 1
            continue
        out.append(p)
    if gone:
        _log(engine, f"  literal check: {sum(gone.values())} of {len(got)} pick(s) out ("
                     + ", ".join(f"{n} {k}" for k, n in gone.items()) + ") — their sentences get a photo, map or "
                     "headline instead")
    return out


# ── 5. cut a clean clip ────────────────────────────────────────────────────────
def _probe(path: Path) -> tuple:
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", str(path)], capture_output=True, text=True)
    try:
        j = json.loads(p.stdout or "{}")
    except ValueError:
        return 0, 0, 0.0
    s = (j.get("streams") or [{}])[0]
    return int(s.get("width") or 0), int(s.get("height") or 0), float((j.get("format") or {}).get("duration") or 0)


def _cuts(path: Path) -> list:
    """Cuts, dissolves and fades in a section, as (first, last) second spans.

    A frame that looks nothing like the frame two before it — while the frames around it look like
    their neighbours — is a cut. Comparing across two frames catches the short dissolves news footage
    is full of, which a frame-to-frame scene score misses entirely. Going to or from black counts too."""
    size = 96 * 54
    cmd_, kw_ = _nice(["ffmpeg", "-v", "error", "-i", str(path), "-an", "-vf", "fps=30,scale=96:54,format=gray",
                       "-f", "rawvideo", "-"])                  # F3: a full decode of the section, at nice 10
    p = subprocess.run(cmd_, capture_output=True, **kw_)
    if len(p.stdout) < size * 6:
        return []
    f = np.frombuffer(p.stdout[: len(p.stdout) // size * size], np.uint8).reshape(-1, size).astype(np.float32)
    n = len(f)
    lum = f.mean(1)
    # pixels that never change — black bars, a burned-in logo — look the same across any cut and hide it
    live = f.std(0) > 2.0
    g = f[:, live] if live.sum() > size * 0.1 else f
    x = g - g.mean(1)[:, None]
    nrm = np.linalg.norm(x, axis=1) + 1e-3
    c = np.ones(n)
    c[2:] = (x[2:] * x[:-2]).sum(1) / (nrm[2:] * nrm[:-2])
    # grainy archive film never correlates as well as a clean digital shot: both thresholds follow the section's
    # own level, so a noisy transfer is not read as a cut every second (and clean footage keeps the old numbers)
    med = float(np.median(c[2:])) if n > 2 else 1.0
    thr = min(0.6, med * 0.85)
    drop = max(0.2, (1.0 - med) * 0.55)
    marks = [i for i in range(2, n)
             if c[i] < thr and c[i] < float(np.median(c[max(2, i - 12):min(n, i + 12)])) - drop]
    dark = lum < 18
    marks += [i for i in range(1, n) if dark[i] != dark[i - 1]]
    # A slow dissolve changes the picture too gently for either test. Inside one, a frame is a mix
    # of the frames a third of a second before and after it — two pictures that are not alike —
    # which camera motion inside a single shot never is.
    # A pan fits that loosely too, so a dissolve must also look like one over time: the two pictures
    # really differ, the mix is close, and the old picture's share falls while the new one's rises.
    k, soft, share = 10, [], {}
    for i in range(k, n - k):
        a0, b0, c0 = x[i - k], x[i + k], x[i]
        if float(a0 @ b0) / (nrm[i - k] * nrm[i + k]) > 0.5:
            continue
        m = np.array([[a0 @ a0, a0 @ b0], [a0 @ b0, b0 @ b0]], dtype=np.float64)
        w = np.linalg.lstsq(m, np.array([a0 @ c0, b0 @ c0], dtype=np.float64), rcond=None)[0]
        if 0.15 < w[0] < 0.85 and 0.15 < w[1] < 0.85 and \
                float(np.linalg.norm(c0 - w[0] * a0 - w[1] * b0)) < 0.45 * float(nrm[i]):
            soft.append(i)
            share[i] = float(w[0])
    runs = []
    for i in soft:
        if runs and i - runs[-1][1] <= 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    for a, b in runs:
        if b - a >= 3 and share[a] - share[b] > 0.12:     # lasts, and hands over from old to new
            marks += list(range(max(0, a - k // 2), min(n, b + k // 2 + 1)))
    spans = []
    for i in sorted(set(marks)):
        if spans and i - spans[-1][1] <= 3:
            spans[-1][1] = i
        else:
            spans.append([i, i])
    return [((a - 2) / 30.0, b / 30.0) for a, b in spans]


def _active(path: Path, w: int, h: int, s: float, length: float) -> tuple:
    """The picture inside any pillarbox or letterbox bars, over the part of the section that is used."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{s:.2f}", "-t", f"{length:.2f}", "-i", str(path),
                        "-vf", "cropdetect=limit=28:round=2:reset=0", "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", p.stderr)
    if m:
        cw, ch, cx, cy = map(int, m[-1])
        if cw > w * 0.5 and ch > h * 0.5:
            return cw, ch, cx, cy
    return w, h, 0, 0


_CORNERS = ("tl", "tr", "bl", "br")


def _window(path: Path, a: float, b: float, area: tuple, dur: float = 0.0, logo: bool = False, corner: str = "") -> tuple:
    """The window the edge search finds (_window_found), moved or pushed in until it leaves the corner the shot log
    saw a logo in out of frame (_clear_corner). A log without a corner keeps the edge search alone."""
    return _clear_corner(_window_found(path, a, b, area, dur, logo), area, corner)


def _clear_corner(win: tuple, area: tuple, corner: str, m: float = 1 - 1 / 1.18) -> tuple:
    """A window that leaves the logged logo corner out: the corner's share m of the picture's width and height (what a
    1.18 push-in anchored to the opposite corner removes), whatever the edge search found — a bug it could not see, or
    one it cleared only in part (an AP logo cut in half at the top edge). The least zoom that does it, the window slid
    away from the corner in one direction if that is enough, in both if not."""
    if corner not in _CORNERS:
        return win
    cw, ch, cx, cy = win
    aw, ah, ax, ay = area
    left, top = corner in ("tl", "bl"), corner in ("tl", "tr")
    zx = ax + m * aw if left else ax + aw - m * aw          # the inner edges of the logo's corner
    zy = ay + m * ah if top else ay + ah - m * ah

    def clear(x, y, w_, h_):
        return (x >= zx if left else x + w_ <= zx) or (y >= zy if top else y + h_ <= zy)
    if clear(cx, cy, cw, ch):
        return win
    base_w = min(aw, ah * 16 / 9)
    for z in np.arange(max(1.0, base_w / max(cw, 1)), 1.6, 0.01):
        w_, h_ = int(base_w / z) // 2 * 2, int(base_w * 9 / 16 / z) // 2 * 2
        mid_x = min(max(cx + cw / 2 - w_ / 2, ax), ax + aw - w_)
        mid_y = min(max(cy + ch / 2 - h_ / 2, ay), ay + ah - h_)
        far_x = ax + aw - w_ if left else ax
        far_y = ay + ah - h_ if top else ay
        for x, y in ((mid_x, far_y), (far_x, mid_y), (far_x, far_y)):
            x, y = int(math.floor(x)), int(math.floor(y))
            if clear(x, y, w_, h_):
                return w_, h_, x, y
    return win


def _window_found(path: Path, a: float, b: float, area: tuple, dur: float = 0.0, logo: bool = False) -> tuple:
    """The least-zoomed 16:9 window inside the picture that clears burned-in logos and tickers:
    pixels that stay put while the picture changes and carry hard edges, near the borders. Frames
    come from the whole section — its padding usually holds the shots either side, so a channel logo
    is the one thing that never changes even when the shot itself is still. A still shot the log says
    has a logo, with nothing else to tell it apart, is pushed in far enough to lose the corners."""
    aw, ah, ax, ay = area
    base_w = min(aw, ah * 16 / 9)
    base_h = base_w * 9 / 16
    frames = []
    times = list(np.linspace(a + 0.1, max(a + 0.2, b - 0.1), 8))
    if dur > b - a + 0.5:
        times += list(np.linspace(0.05, max(0.1, dur - 0.1), 8))
    for t in times:
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1", "-vf",
                            f"crop={aw}:{ah}:{ax}:{ay},scale=240:{max(2, int(round(240 * ah / aw / 2)) * 2)},format=gray",
                            "-f", "rawvideo", "-"], capture_output=True)
        if p.stdout:
            frames.append(p.stdout)
    moved = False
    if len(frames) >= 4 and len(set(len(x) for x in frames)) == 1 and len(frames[0]) % 240 == 0:
        hh = len(frames[0]) // 240
        f = np.stack([np.frombuffer(x, np.uint8).reshape(hh, 240) for x in frames]).astype(np.float32)
        moved = float(f.std(0).mean()) > 3.0
        if moved:                                   # a picture that changes: static edges are overlays
            mean = f.mean(0)
            edges = np.maximum(np.abs(np.diff(mean, axis=1, prepend=mean[:, :1])),
                               np.abs(np.diff(mean, axis=0, prepend=mean[:1])))
            mask = (f.std(0) < 4.0) & (edges > 24)
            if logo:
                # a translucent channel bug changes brightness with the picture under it, so it is not still —
                # but its outline stays put in nearly every frame while the picture's edges move on
                g = np.maximum(np.abs(np.diff(f, axis=2, prepend=f[:, :, :1])), np.abs(np.diff(f, axis=1, prepend=f[:, :1, :])))
                mask |= (g > 16).mean(0) >= 0.85
            border = np.zeros_like(mask)
            border[: int(hh * 0.2)], border[int(hh * 0.8):] = True, True
            border[:, :29], border[:, 211:] = True, True
            mask &= border
            ii = np.pad(mask.astype(np.int32).cumsum(0).cumsum(1), ((1, 0), (1, 0)))

            def hits(x0, y0, x1, y1):
                c0, r0 = int(x0 * 240 / aw), int(y0 * hh / ah)
                c1, r1 = min(240, int(math.ceil(x1 * 240 / aw))), min(hh, int(math.ceil(y1 * hh / ah)))
                return int(ii[r1, c1] - ii[r0, c1] - ii[r1, c0] + ii[r0, c0])
            if hits(0, 0, aw, ah) > 2:
                for z in np.arange(1.0, 1.46, 0.025):
                    cw, ch = base_w / z, base_h / z
                    best = None
                    for fy in np.linspace(0, 1, 17):
                        for fx in np.linspace(0, 1, 17):
                            x0, y0 = (aw - cw) * fx, (ah - ch) * fy
                            if hits(x0, y0, x0 + cw, y0 + ch) <= 2:
                                off = abs(fx - 0.5) + abs(fy - 0.42) * 1.2
                                if best is None or off < best[0]:
                                    best = (off, x0, y0)
                    if best:
                        return int(cw) // 2 * 2, int(ch) // 2 * 2, int(ax + best[1]), int(ay + best[2])
    if logo:
        # the log saw a logo the edges did not show — a translucent channel bug, a watermark over moving
        # footage: a still shot is pushed in far enough to lose the corners, a moving one a little less
        z = 1.24 if moved else 1.28
        cw, ch = base_w / z, base_h / z
        return int(cw) // 2 * 2, int(ch) // 2 * 2, int(ax + (aw - cw) / 2), int(ay + (ah - ch) * 0.45)
    return int(base_w) // 2 * 2, int(base_h) // 2 * 2, int(ax + (aw - base_w) / 2), int(ay + (ah - base_h) * 0.42)


_INFO_LOCKS: dict = {}


_YTDLP_ERR: list = []       # the first error yt-dlp printed in this run's cutting
_YTDLP_REFUSED: list = []   # every "not a bot" / rate-limit refusal of this run (a count: the first error may be another)
_REFUSED_RE = re.compile(r"not a bot|sign in to confirm you|429|too many requests", re.I)


# ── a residential proxy when YouTube refuses this machine's address ──────────────────────────────────────────────
# 10-13: after a day of searches, probes and cuts YouTube answered every yt-dlp call from the Mac with "Sign in to
# confirm you're not a bot" — with the spare account's cookies, without them, from every client — and a render's 220
# cuts all failed. YTDLP_PROXY_FALLBACK (a residential proxy URL, {session} where the provider takes a session id —
# Evomi: http://USER:PASS_session-{session}_lifetime-240@core-residential.evomi.com:1000) is used from the first
# refusal on, for FRONTIER_PROXY_HOLD_S (6 h, shared by every Frontier on this machine through
# ~/.frontier/youtube_route.json); then the machine's own address is tried again. On the proxy every video keeps its
# own session (exit address) through a local relay (proxyrelay.py — ffmpeg's proxy CONNECT carries no credentials),
# no cookies, no --sleep-requests, FRONTIER_PROXY_WORKERS (6) yt-dlp runs at once. YTDLP_PROXY (always on) keeps its
# old meaning; with {session} in it, it goes through the relay too. The proxy URL is never logged.
_ROUTE_FILE = Path(os.environ.get("FRONTIER_ROUTE_FILE") or (Path.home() / ".frontier" / "youtube_route.json"))
_ROUTE = {"on": False, "peek": 0.0, "until": 0.0, "since": 0.0}
_ROUTE_NOTES: list = []


_JAR_LOCK = threading.Lock()


def _cookie_copy(src: str) -> str:
    """A private copy of the cookies file for ONE yt-dlp run ("" when there is no file). yt-dlp writes its cookie jar
    back when it exits, and a dozen runs at once writing the same file can leave it half written (2026-11-22, the
    server's spare-account cookies): every run gets its own copy, the master is only read. Copies older than an hour
    are cleared."""
    p = Path(src).expanduser()
    if not p.is_file() or p.stat().st_size < 50:
        return ""
    import tempfile
    d = Path(tempfile.gettempdir()) / "frontier_yt_jars"
    try:
        with _JAR_LOCK:
            d.mkdir(parents=True, exist_ok=True)
            now = time.time()
            for old in d.glob("jar_*.txt"):
                try:
                    if now - old.stat().st_mtime > 3600:
                        old.unlink()
                except OSError:
                    pass
            fd, name = tempfile.mkstemp(prefix="jar_", suffix=".txt", dir=str(d))
            with os.fdopen(fd, "wb") as f:
                f.write(p.read_bytes())
        return name
    except OSError:
        return str(p)


def _proxy_on() -> bool:
    """Whether yt-dlp goes through a proxy now: YTDLP_PROXY always, YTDLP_PROXY_FALLBACK while YouTube refuses us —
    or always with YTDLP_PROXY_FIRST=1 (Robin 2026-10-14: "more clips at once, through the proxies": every video from
    its own residential address, so a dozen cuts at once never make the Mac's own address look like a robot).
    YTDLP_PROXIES (a list of fixed proxies, Webshare's ip:port:user:pass lines — what the Discovery worker uses on
    Fly, where YouTube refuses the datacentre's own address) always: each video keeps one of them, and one YouTube
    refuses is benched (proxyrelay.Relay.refused)."""
    if _env("YTDLP_PROXY") or _env("YTDLP_PROXIES"):
        return True
    if not _env("YTDLP_PROXY_FALLBACK"):
        return False
    if _env("YTDLP_PROXY_FIRST").lower() in ("1", "true", "on", "yes"):
        return True
    now = time.time()
    if now - _ROUTE["peek"] >= 30:                            # another Frontier here may have switched
        _ROUTE["peek"] = now
        try:
            d = json.loads(_ROUTE_FILE.read_text(encoding="utf-8"))
            until, since = float(d.get("until") or 0), float(d.get("since") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            until, since = 0.0, 0.0
        if until > _ROUTE["until"]:
            _ROUTE.update(on=True, until=until, since=since)
    return bool(_ROUTE["on"]) and now < _ROUTE["until"]


def _proxy_switch(why: str) -> None:
    """YouTube refused this machine: the fallback proxy from now on, here and in every Frontier on this machine."""
    if not _env("YTDLP_PROXY_FALLBACK") or _env("YTDLP_PROXY"):
        return
    now = time.time()
    hold = max(600.0, _num_env("FRONTIER_PROXY_HOLD_S", 6 * 3600.0))
    with _BR_LOCK:
        if _ROUTE["on"] and now < _ROUTE["until"]:
            return
        _ROUTE.update(on=True, until=now + hold, since=now, peek=now)
    try:
        _ROUTE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _ROUTE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"since": now, "until": now + hold, "why": str(why)[:200]}), encoding="utf-8")
        os.replace(tmp, _ROUTE_FILE)
    except OSError:
        pass
    _event("youtube_proxy_on", why=str(why)[:200], hold_s=hold)
    _ROUTE_NOTES.append(f"  ⚠ YouTube refused this machine's address — the residential proxy (YTDLP_PROXY_FALLBACK) "
                        f"takes every YouTube call for the next {hold / 3600:.0f} h, each video from its own address")


def _proxy_url() -> str:
    """the proxy address (or YTDLP_PROXIES list) yt-dlp goes through now, "" on the machine's own address"""
    return _env("YTDLP_PROXY") or _env("YTDLP_PROXIES") or (_env("YTDLP_PROXY_FALLBACK") if _proxy_on() else "")


def _relay():
    """the local relay (proxyrelay.py) the proxy goes through — one with a {session}, or a YTDLP_PROXIES list — or
    None for one fixed address handed to yt-dlp as it is"""
    url = _proxy_url()
    if not url or ("{session}" not in url and url != _env("YTDLP_PROXIES")):
        return None
    import proxyrelay
    return proxyrelay.relay(url, int(_num_env("FRONTIER_PROXY_SESSIONS", 16)))


def _proxy_list_n() -> int:
    """how many proxies the YTDLP_PROXIES list holds while it is the route (0: none)"""
    if _env("YTDLP_PROXY") or not _env("YTDLP_PROXIES"):
        return 0
    import proxyrelay
    return len(proxyrelay.pool(_env("YTDLP_PROXIES")))


def _proxy_args(vid: str = "") -> list:
    """--proxy for a yt-dlp call about `vid` (its own session), or [] on the machine's own address."""
    url = _proxy_url()
    if not url:
        return []
    try:
        r = _relay()
        return ["--proxy", r.url_for(vid) if r is not None else url]
    except Exception as e:                                     # noqa: BLE001 - a broken relay: the own address
        _event("proxy_relay_failed", err=f"{type(e).__name__}: {str(e)[:120]}")
        return []


def _route_key(vid: str) -> str:
    """the address a video's info file was fetched from ("home", or the proxy session it keeps): YouTube binds the
    links inside an info file to that address"""
    if not _proxy_url():
        return "home"
    try:
        r = _relay()
        return "proxy:" + r.session_for(str(vid)) if r is not None else "proxy"
    except Exception:                                          # noqa: BLE001
        return "proxy"


def _proxy_refused(key: str) -> None:
    """YouTube refused a call made through the proxy for `key` (a video id, or the id#attempt a second try uses):
    that exit is set aside — a YTDLP_PROXIES proxy for FRONTIER_PROXY_BENCH_S (30 min), a provider session gets a
    new id — so the key's next call, and every other video on that exit, leaves from another address."""
    if not key or not _proxy_on():
        return
    try:
        r = _relay()
        if r is not None:
            r.refused(str(key), _num_env("FRONTIER_PROXY_BENCH_S", 1800.0))
            _event("proxy_refused", vid=str(key)[:40], benched=sum(1 for t in r.benched.values() if t > time.time()))
    except Exception:                                          # noqa: BLE001
        pass


def _note_err(stderr: str, key: str = "") -> None:
    """Keep yt-dlp's first ERROR line: when YouTube refuses every download ("Sign in to confirm you're not a bot"),
    the summary otherwise blamed the shots ("29 without a clean 2.2s") and nobody knew to fix the access. `key`: the
    video the call was about — a refusal through the proxy moves that video to another exit."""
    line = next((ln.strip() for ln in (stderr or "").splitlines() if "ERROR" in ln), "")
    if line and not _YTDLP_ERR:
        _YTDLP_ERR.append(line[:240])
    if line and _REFUSED_RE.search(line):
        _YTDLP_REFUSED.append(line[:240])
        _proxy_refused(key)
        _proxy_switch(line)


def refused_now() -> bool:
    """YouTube refuses this machine and nothing gets around it: every further download will fail. Not so once the
    proxy fallback is on — a refusal from before the switch (still the run's first error) says nothing about the
    cuts after it (10-13: footjudge read that first error and called off all 38 replacement shots)."""
    if _proxy_on():
        return False
    return bool(_YTDLP_REFUSED) or bool(_YTDLP_ERR and _REFUSED_RE.search(_YTDLP_ERR[0]))


def last_error() -> str:
    """What yt-dlp said when this run's clips would not download, with the setting that usually fixes it; "" if
    nothing failed."""
    if not _YTDLP_ERR:
        return ""
    err = _YTDLP_ERR[0]
    if re.search(r"not a bot|sign in to confirm|429|too many requests", err, re.I):
        return (f"yt-dlp: {err} — YouTube wants a signed-in session from this address: set "
                f"YTDLP_COOKIES_FROM_BROWSER=chrome (a spare Google account) and YT_SLEEP=2 in .env")
    return f"yt-dlp: {err}"


def access_hint() -> str:
    """The customer-facing reason a run's footage came up short, with what fixes it — "" when YouTube refused nothing.
    (Repeat audit 2026-10-07: a short supply was logged as "FOOTAGE IS SHORT ... no shot is shown twice", while the
    cause — YouTube's bot check refusing most downloads — sat in a log line nobody connects with repeated footage.)"""
    n = len(_YTDLP_REFUSED)
    if not n and not (_YTDLP_ERR and _REFUSED_RE.search(_YTDLP_ERR[0])):
        return ""
    return (f"YouTube blocked {max(1, n)} download(s) (\"Sign in to confirm you're not a bot\"): add cookies "
            f"(YTDLP_COOKIES_FROM_BROWSER=chrome, signed in with a spare Google account, or YTDLP_COOKIES=cookies.txt) "
            f"or a proxy (YTDLP_PROXY) to .env, and YT_SLEEP=2, then run the video again")


def _source(vid: str, work: Path, door=None) -> list:
    """What yt-dlp is pointed at for a video: its info file once one exists. Reading YouTube's page (and
    solving its JavaScript challenge) takes seconds; doing it once per video instead of once per shot
    is most of the cutting time on a long video. The links inside stay valid for hours.
    `door` (cut_clip: _door_slot): a slot taken only around the probe itself, after the video's own lock."""
    info = work / "info" / f"{_safe(vid)}.info.json"
    route = info.with_name(f"{_safe(vid)}.route")
    with _LOCK:
        lock = _INFO_LOCKS.setdefault(vid, threading.Lock())
    with lock:
        # an info file fetched from another address carries links YouTube only serves to that address
        if info.exists() and not str(vid).startswith("ia:"):
            try:
                was = route.read_text(encoding="utf-8").strip() if route.exists() else "home"
            except OSError:
                was = "home"
            if was != _route_key(vid):
                info.unlink(missing_ok=True)
        if not info.exists():
            info.parent.mkdir(parents=True, exist_ok=True)
            import contextlib
            with (door("probe") if door is not None else contextlib.nullcontext()):
                t_ = time.time()
                key_ = _route_key(vid)
                r = subprocess.run(ytdlp(vid) + ["-q", "--no-warnings", "--skip-download", "--write-info-json",
                                                 "-o", str(info.parent / _safe(vid)), _watch_url(vid)],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
                _door_note("probe", t_)
            if not info.exists():
                _note_err(r.stderr, vid)
            else:
                try:
                    route.write_text(key_ + "\n", encoding="utf-8")
                except OSError:
                    pass
    # the info file is there to skip YouTube's JavaScript challenge; an Archive film is a plain file, and cutting
    # a stretch out of it works from the link itself (a loaded info file makes yt-dlp refuse the section)
    if info.exists() and not str(vid).startswith("ia:") and time.time() - info.stat().st_mtime < 4 * 3600:
        return ["--load-info-json", str(info)]
    return [_watch_url(vid)]


# ── burned-in text: subtitles, captions, name captions, tickers, banners ───────────────────────────────────────
# The watcher logs a video at ~1 frame a second and low resolution: a thin caption bar, or word-by-word captions
# that come and go inside a shot, slip past it (and logs from before 2026-09-30 have no subs flag at all). So a
# strict channel looks at the cut picture itself — pure numpy, no OCR, the same on a Mac, Windows or a Linux pod.
# Overlay type is crisp: dense, very hard vertical stroke edges in ONE ink colour, in a band of rows with knife-
# sharp top and bottom edges, along the bottom (subtitles, lower thirds, tickers) or the top (banners, bugs). A
# crowd, a grille or a document page has dense edges too, but they spill over the band or fill the picture.
# Measured on the 390 clips of two shipped jobs (Apollo 13, NK-DE): 24 acted on, 22 of them real burned-in text.
TB_W, TB_H = 640, 360
_FMT_HD = ("bv*[height>=1000][height<=1080][vcodec^=avc1]/bv*[width>=1900][width<=1920][vcodec^=avc1]/"
           "bv*[height>=1000][height<=1080][vcodec!*=av01]/bv*[width>=1900][width<=1920][vcodec!*=av01]/"
           "bv*[height>=1000][height<=1080]/")      # a 1080p picture first, whatever codec carries it
_FMT = ("bv*[height<=1080][vcodec^=avc1]/bv*[height<=1080][vcodec!*=av01]/bv*[height<=1080]/b[height<=1080]/b")


def _band_frames(path: Path, s: float, length: float, win: tuple = None, n: int = 6) -> list:
    """`n` gray TB_W x TB_H frames spread over [s, s + length] of a file, inside the window `win` (cw, ch, cx, cy)."""
    vf = (f"crop={win[0]}:{win[1]}:{win[2]}:{win[3]}," if win else "") + f"scale={TB_W}:{TB_H},format=gray"
    try:
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, s):.3f}", "-t", f"{max(0.2, length):.3f}",
                            "-i", str(path), "-an", "-threads", "2", "-vf", f"fps={n / max(0.2, length):.5f},{vf}",
                            "-frames:v", str(n), "-f", "rawvideo", "-"], capture_output=True, timeout=180)
    except (subprocess.TimeoutExpired, OSError):
        return []
    k = len(p.stdout) // (TB_W * TB_H)
    return [np.frombuffer(p.stdout[i * TB_W * TB_H:(i + 1) * TB_W * TB_H], np.uint8).reshape(TB_H, TB_W)
            for i in range(k)]


def _band_runs(f) -> list:
    """Rows of one gray frame where crisp overlay type may sit: [(y0, y1, zone, features)]."""
    f = f.astype(np.float32)
    h, w = f.shape
    gx = np.abs(f[:, 2:] - f[:, :-2])               # stride-2 difference: a 2-3 px letter stroke is one strong edge
    x0, x1 = int(w * 0.03), int(w * 0.97) - 2
    strong = gx[:, x0:x1] > 60
    dens = np.convolve(strong.mean(1), np.ones(3) / 3, mode="same")
    base = float(np.percentile(dens[int(h * 0.15):int(h * 0.62)], 60))      # the picture's own texture level
    # (capped: a name caption under a busy fence or crowd is no denser than the fence itself — the band tests
    # below, not the density alone, tell the two apart)
    cand = dens > max(0.045, min(2.5 * base + 0.02, 0.09))
    out, y = [], 0
    while y < h:
        if not cand[y]:
            y += 1
            continue
        a, gap = y, 0
        while y < h and (cand[y] or gap < 2):
            gap = 0 if cand[y] else gap + 1
            y += 1
        b = y - gap
        if not (6 if 1 < a and b < h - 1 else 3) <= b - a <= 56:      # type cut in half by the frame edge: 3 rows
            continue
        zone = "bottom" if a >= h * 0.62 else ("top" if b <= h * 0.22 else "")
        st = strong[a:b]
        n_st = int(st.sum())
        if not zone or n_st < 20:
            continue
        lvl = float(dens[a:b].mean())
        above = float(dens[max(0, a - 10):max(0, a - 3)].mean()) if a > 3 else 0.0
        below = float(dens[min(h, b + 3):min(h, b + 10)].mean()) if b < h - 3 else 0.0
        hi = np.maximum(f[a:b, 2:], f[a:b, :-2])[:, x0:x1][st]
        top_half = hi[hi > np.percentile(hi, 50)]
        cols = st.any(0)
        ci = np.nonzero(st.mean(0) > 0.05)[0]
        up = float(strong[max(0, a - 6):max(0, a - 2)][:, cols].mean()) if a > 6 else 0.0
        dn = float(strong[min(h, b + 2):min(h, b + 6)][:, cols].mean()) if b < h - 6 else 0.0
        prof = st.mean(0) - st.mean(0).mean()
        den = float((prof * prof).sum()) + 1e-6
        out.append((a, b, zone, {
            "per": max(float((prof[:-k] * prof[k:]).sum()) / den for k in range(3, 60)),   # roof tiles repeat, words not
            "L": lvl,                                                  # how much of the row is letter edges
            "er": max(above, below) / (lvl + 1e-6),                    # >0.3: the "band" is texture spilling over
            "vs": float((gx[a:b, x0:x1] > 110).sum()) / n_st,          # very hard edges: printed type
            "bstd": float(top_half.std()) if top_half.size > 10 else 99.0,     # one ink colour
            "vext": max(up, dn),                                       # strokes that run on past the band: a grille
            "Lloc": float(st[:, ci[int(len(ci) * 0.03)]:ci[int(len(ci) * 0.97) - 1] + 1].mean()) if len(ci) >= 10 else 0.0,
            # where along the row the type sits (fractions of the width): a band beside the window is not in it
            "x0": (x0 + int(ci[0])) / float(w) if len(ci) else 0.0,
            "x1": (x0 + int(ci[-1]) + 2) / float(w) if len(ci) else 1.0}))
    return out


def _texty(ft: dict, zone: str, loose: bool = False) -> bool:
    if ft["per"] >= 0.88:          # a strictly periodic band — roof tiles, a fence, a grille — is not lettering
        return False
    if loose:          # the same rows in most frames with knife-sharp edges: softer type (no outline) passes too
        return ((ft["L"] >= 0.09 or ft["Lloc"] >= 0.2) and ft["er"] <= 0.12 and ft["vext"] <= 0.1
                and ft["vs"] >= (0.2 if zone == "bottom" else 0.4) and ft["bstd"] <= 24)
    if zone == "bottom":
        return (ft["L"] >= 0.12 and (ft["er"] <= 0.3 or (ft["L"] >= 0.25 and ft["er"] <= 0.45))
                and ft["vext"] <= 0.15 and ft["vs"] >= 0.3 and ft["bstd"] <= 18)
    return ft["L"] >= 0.11 and ft["er"] <= 0.2 and ft["vext"] <= 0.12 and ft["vs"] >= 0.3 and ft["bstd"] <= 14


def _text_band(frames: list) -> dict:
    """{"bottom": (y0, y1) | None, "top": (y0, y1) | None, "strong": {zone: bool}, "n": {zone: frames}} — the burned-in
    text bands (as fractions of the picture height) over a few frames of ONE shot. A band counts when two frames
    agree on its rows, or one frame shows very dense hard type (word-by-word captions come and go)."""
    res = {"bottom": None, "top": None, "strong": {}, "n": {}}
    if not frames:
        return res
    runs = [(k, a, b, zone, ft) for k, f in enumerate(frames) for a, b, zone, ft in _band_runs(f)]
    hits = {"bottom": [], "top": []}
    for k, a, b, zone, ft in runs:
        same = {k2 for k2, a2, b2, z2, f2 in runs if z2 == zone and min(b, b2) - max(a, a2) > 2 and f2["er"] <= 0.12}
        if _texty(ft, zone) or (len(same) >= max(3, len(frames) - 2) and _texty(ft, zone, loose=True)):
            hits[zone].append((k, a, b, ft))
    h = float(frames[0].shape[0])
    for zone, hs in hits.items():
        # bands at overlapping rows are one band; a two-line subtitle or a name over its title line is two —
        # every band two frames agree on (or one very dense one) is cleared, so the crop clears them all
        groups = []
        for g in sorted(hs, key=lambda g: g[1]):
            for grp in groups:
                if any(min(g[2], o[2]) - max(g[1], o[1]) > 2 for o in grp):
                    grp.append(g)
                    break
            else:
                groups.append([g])
        keep = [grp for grp in groups if len({o[0] for o in grp}) >= 2
                or any(o[3]["L"] >= 0.2 and o[3]["vs"] >= 0.5 for o in grp)]
        if not keep:
            continue
        res[zone] = (round(min(o[1] for grp in keep for o in grp) / h, 3),
                     round(max(o[2] for grp in keep for o in grp) / h, 3))
        res.setdefault("x", {})[zone] = (round(min(o[3].get("x0", 0.0) for grp in keep for o in grp), 3),
                                         round(max(o[3].get("x1", 1.0) for grp in keep for o in grp), 3))
        res["n"][zone] = max(len({o[0] for o in grp}) for grp in keep)
        res["strong"][zone] = any(len({o[0] for o in grp}) >= 3 and any(
            o[3]["L"] >= 0.15 and o[3]["er"] <= 0.2 and o[3]["vs"] >= 0.4 and o[3]["bstd"] <= 12 for o in grp)
            for grp in keep)
    return res


def _clear_band(win: tuple, band: dict, max_zoom: float = 1.3, margin: float = 0.015):
    """The 16:9 window inside `win` that leaves the text bands out (top band above it, bottom band below it), or
    None when that would push in further than max_zoom."""
    cw, ch, cx, cy = win
    top = band["top"][1] + margin if band.get("top") else 0.0
    bot = band["bottom"][0] - margin if band.get("bottom") else 1.0
    keep = bot - top
    if keep <= 0 or 1.0 / keep > max_zoom:
        return None
    h2 = int(ch * keep) // 2 * 2
    w2 = int(cw * h2 / max(1, ch)) // 2 * 2
    return w2, h2, cx + (cw - w2) // 2, cy + int(ch * top)


def _plate_top(frames: list, y0: float, reach: float = 0.12) -> float:
    """Where the graphic PLATE of a lower third starts above its text band (y0: fraction of the picture height) —
    rows just above the type whose edges stay put in nearly every frame while the picture's own edges move on (a
    translucent swoosh, a name bar's frame, a photo inset). The picture's own still edges set the bar, so a locked-off
    interview does not grow a plate. y0 itself when there is none (a plain subtitle)."""
    if len(frames) < 4:
        return y0
    f = np.stack([x.astype(np.float32) for x in frames])
    h, w = f.shape[1], f.shape[2]
    g = np.maximum(np.abs(np.diff(f, axis=2, prepend=f[:, :, :1])), np.abs(np.diff(f, axis=1, prepend=f[:, :1, :])))
    rows = ((g > 16).mean(0) >= 0.83)[:, int(w * 0.03):int(w * 0.97)].mean(1)
    thr = max(0.03, 4.0 * float(np.median(rows[int(h * 0.15):int(h * 0.6)])))
    a = int(y0 * h)
    top, miss = a, 0
    for k in range(a - 1, max(-1, a - 1 - int(reach * h)), -1):
        if rows[k] >= thr:
            top, miss = k, 0
        else:
            miss += 1
            if miss > 5:
                break
    return round(top / float(h), 3)


def _clear_edge(win: tuple, area: tuple, band: dict, max_zoom: float = 1.3, margin: float = 0.02):
    """`win` (source pixels) shrunk so that no text band found over the WHOLE picture `area` reaches into it or comes
    within `margin` of its height of its edge — a subtitle the edge search cut in half leaves the tops of its letters
    along the bottom of the window, where the window's own frames cannot see a band. The window keeps its top (or
    bottom) and its centre; None when that would push in past max_zoom (of `win`)."""
    cw, ch, cx, cy = win
    aw, ah, ax, ay = area
    m = margin * ch
    top, bot = float(cy), float(cy + ch)

    def beside(zone):            # type that sits entirely left or right of the window is not in it
        x0, x1 = (band.get("x") or {}).get(zone, (0.0, 1.0))
        return ax + x1 * aw <= cx or ax + x0 * aw >= cx + cw
    if band.get("bottom") and not beside("bottom"):
        r0, r1 = ay + band["bottom"][0] * ah, ay + band["bottom"][1] * ah
        if r1 > top and r0 < bot + m:
            bot = min(bot, r0 - m)
    if band.get("top") and not beside("top"):
        r0, r1 = ay + band["top"][0] * ah, ay + band["top"][1] * ah
        if r0 < bot and r1 > top - m:
            top = max(top, r1 + m)
    if top <= cy and bot >= cy + ch:
        return win
    h2 = int(bot - top) // 2 * 2
    if h2 <= 0 or ch / float(h2) > max_zoom:
        return None
    w2 = int(cw * h2 / max(1, ch)) // 2 * 2
    return w2, h2, cx + (cw - w2) // 2, int(math.ceil(top))


def _corner_bands(frames: list, sw: float = 0.25) -> list:
    """Text labels and lettered channel bugs in a CORNER (REUTERS, AGENCY, NATIONAL GEOGRAPHIC, a ship's name card) —
    too narrow for the full-width band test: the same test on the left and right quarter of the picture, kept when
    three frames agree and the type touches the top or bottom tenth. [(zone, y0, y1, x0, x1)] as fractions. Measured
    on 390 shipped clips: 16 found, ~11 of them real bugs or labels; the rest a document's or photo's edge (a crop)."""
    if not frames:
        return []
    w = frames[0].shape[1]
    k = int(w * sw) // 2 * 2
    out = []
    for x0 in (0, w - k):
        b = _text_band([f[:, x0:x0 + k] for f in frames])
        for z in ("top", "bottom"):
            if not b[z] or b["n"].get(z, 0) < 3:
                continue
            y0, y1 = b[z]
            if (z == "top" and y0 > 0.1) or (z == "bottom" and y1 < 0.9):
                continue
            bx0, bx1 = (b.get("x") or {}).get(z, (0.0, 1.0))
            out.append((z, y0, y1, round((x0 + bx0 * k) / w, 3), round((x0 + bx1 * k) / w, 3)))
    return out


def _clear_box(win: tuple, area: tuple, box: tuple, max_zoom: float = 1.3, margin: float = 0.02):
    """`win` shrunk (16:9, inside itself) until the corner box (zone, y0, y1, x0, x1 as fractions of `area`) and a
    `margin` of its height around it are out of it — by ending above / starting below the box, or ending left /
    starting right of it, whichever keeps the bigger window. None when that pushes in past max_zoom (of `win`)."""
    cw, ch, cx, cy = win
    aw, ah, ax, ay = area
    zone, y0, y1, x0, x1 = box
    bx0, bx1, by0, by1 = ax + x0 * aw, ax + x1 * aw, ay + y0 * ah, ay + y1 * ah
    m = margin * ch
    if bx1 <= cx - m or bx0 >= cx + cw + m or by1 <= cy - m or by0 >= cy + ch + m:
        return win
    cands = []
    top, bot = (cy, min(cy + ch, by0 - m)) if zone == "bottom" else (max(cy, by1 + m), cy + ch)
    h2 = int(bot - top) // 2 * 2
    if h2 > 0:
        w2 = int(cw * h2 / max(1, ch)) // 2 * 2
        cands.append((w2, h2, cx + (cw - w2) // 2, int(math.ceil(top))))
    left = (bx0 + bx1) / 2 < cx + cw / 2
    lft, rgt = (max(cx, bx1 + m), cx + cw) if left else (cx, min(cx + cw, bx0 - m))
    w2 = int(rgt - lft) // 2 * 2
    if w2 > 0:
        h2 = int(w2 * ch / max(1, cw)) // 2 * 2
        cands.append((w2, h2, int(math.ceil(lft)) if left else int(rgt) - w2, cy + (ch - h2) // 2))
    best = max(cands, key=lambda c: c[1], default=None)
    if best is None or best[1] <= 0 or ch / float(best[1]) > max_zoom:
        return None
    return best


_DRAMA_RX = re.compile(r"\b(hbo|sky atlantic|mini-?series|tv series|series|season \d+|episode|ep\.? ?\d+|scene|trailer|"
                       r"teaser|movie|feature film|film clip|re-?enact\w*|dramati[sz]\w*|drama|actors?|actress|"
                       r"behind the scenes|cgi|animation|animated|simulation|game|gameplay)\b", re.I)
_TODAY_RX = re.compile(r"\b(urbex|drone|fpv|4k|walk-?through|walking tour|tour|tourists?|vlog|stalker|exploring|"
                       r"explorer|exploration|today|nowadays|now|abandoned|what'?s left|still inside|inside .{0,30}"
                       r"(today|now)|20[12]\d)\b", re.I)


def _story_year(script: str) -> int:
    """The year a story is set in when it is before 2000 (the most named 19xx year of the script), else 0."""
    ys = re.findall(r"\b(1[89]\d\d)\b", script or "")
    if not ys:
        return 0
    from collections import Counter
    return int(Counter(ys).most_common(1)[0][0])


def _period_queries(qs: list, year: int) -> list:
    """R9: the archive's searches first — '<q> <year> archival footage', '<q> AP Archive' — then the beat's own."""
    out = []
    for q in [str(x) for x in qs if x][:2]:
        base = re.sub(r"\b(footage|video|today|now|drone|aerial)\b", "", q, flags=re.I).strip()
        out.append(" ".join((base + ("" if str(year) in base else f" {year}") + " archival footage").split())[:90])
        if len(out) == 1:
            out.append(" ".join((base + " AP Archive").split())[:90])
    out += [str(x) for x in qs if x]
    return list(dict.fromkeys(out))[:4]


def _not_period(v: dict, said: str = "") -> bool:
    """R9: a search result that is a dramatisation (series, film, trailer, re-enactment) or today's footage (urbex,
    drone, tours, vlogs) by its title / channel — unless the narration itself speaks of a re-enactment / today."""
    t = f"{v.get('title') or ''} {v.get('channel') or ''}"
    if _DRAMA_RX.search(t) and not re.search(r"re-?enact|dramati|series|film", said):
        return True
    if _TODAY_RX.search(t):                     # (a sentence about today gets its picture from the film's other
        return True                             # material — never a stranger's urbex / tour video)
    return False


def _xedit_look(look: dict) -> bool:
    """look.v6.xedit set (and not off) — the XEDIT engine's opt-in (HOOKS/xedit.md)."""
    v6 = (look or {}).get("v6") if isinstance(look, dict) else None
    x = v6.get("xedit") if isinstance(v6, dict) else None
    return bool(x) and not (isinstance(x, dict) and x.get("off") is True)


SMOOTH_DECIMATE = "mpdecimate=hi=64*8:lo=64*5:frac=0.5"     # R7: a noisy near-duplicate (d 0.06) slipped the 64*4 bar


def src_fps(path) -> float:
    """The video stream's own frame rate (r_frame_rate), 0 when unknown."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                            "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=30)
        n, d = (r.stdout.strip() or "0/1").split("/")
        return float(n) / max(1.0, float(d))
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0.0


def smooth_conform(path, fps: int = 30) -> str:
    """The filter that brings a source onto the `fps` grid without judder: the source loses its own repeated frames
    and is blended onto the grid (framerate). Whatever rate the file reports — a 25 fps PAL scan doubles one frame in
    five at 30, and an archive upload already AT 29.97/30 often carries the doubled frames of an old telecine baked in
    (Cuba v5 cuts, 10-15: 13-34 hitches in 30 fps uploads). A clean 30 fps source has nothing to drop: the same
    picture. Only a file whose rate cannot be read keeps the plain fps filter."""
    f = src_fps(path)
    if f <= 0:
        return f"fps={fps}"
    return f"{SMOOTH_DECIMATE},framerate=fps={fps}"


def clip_text_band(path: Path) -> dict:
    """The burned-in text bands of a finished clip (for audits: `python youtube.py textcheck`)."""
    w, h, dur = _probe(Path(path))
    if not w or dur <= 0:
        return {"bottom": None, "top": None, "strong": {}, "n": {}, "plate": None, "corners": []}
    frames = _band_frames(Path(path), 0.0, dur)
    res = _text_band(frames)
    res["plate"] = _plate_top(frames, res["bottom"][0]) if res["bottom"] else None
    res["corners"] = _corner_bands(frames)
    return res


# ── Frontier 6 speed (10-16, Q1): the cut path without its second encode ─────────────────────────────────────────
# Measured on the PL run (10-16): 126 waits of 30 s or more for a local cutting slot (median 88 s) and 316 yt-dlp cut
# runs worth 138 thread-minutes. --force-keyframes-at-cuts makes yt-dlp drop `-c copy`, so ffmpeg re-encoded every
# section with its default libx264 (medium, crf 23 — one more lossy generation, ~12 CPU-seconds a 9-s section) — up to
# 12 of them at once on the proxy at normal priority — and then our own libx264 medium crf 18 encoded the clip again on
# every core, in only 3 local slots (2 on a 10-core mini).
def _section_args(copy: bool) -> list:
    """yt-dlp's arguments after --download-sections. FRONTIER_FAST_CUT_COPY=1 (default): no --force-keyframes-at-cuts —
    the section is copied as it is, into an MP4 (-f mp4: a WebM cannot carry the edit list) without its sound. ffmpeg's
    input seek takes in the keyframe before the cut and an edit list starts the file on the very frame asked for
    (measured 10-16 on ffmpeg 8.1: 20 random sections of real 1080p H.264 and frame-numbered fragmented H.264 / VP9
    sources — every first frame identical to an accurate seek of the source). The same bytes come down either way.
    0 (or a section that would not copy): the old re-encoded section."""
    if not copy or "ffmpeg_o" in _env("YTDLP_ARGS"):
        # (the user's own output arguments for yt-dlp's ffmpeg stand — and with them the old re-encoded section, whose
        # first frame does not depend on the container they choose)
        return ["--force-keyframes-at-cuts"]
    return ["--downloader-args", "ffmpeg_o:-f mp4 -an"]


def _cut_enc() -> list:
    """x264 settings of a cut clip — an intermediate: the segment render encodes it again in the look's own settings.
    FRONTIER_FAST_CUT_ENC=1 (default): YT_CUT_PRESET veryfast at YT_CUT_CRF 13 on cpus.ffmpeg_threads(post_slots())
    threads (2 with 6 slots on 12 cores) — 43-58 % of the CPU of medium crf 18, at an SSIM against the source as high or
    higher on every sample (measured 10-16 on 5 real 1080p sections: 0.9952 / 0.9977 / 0.9743 / 0.9783 / 0.9654 against
    0.9951 / 0.9975 / 0.9733 / 0.9773 / 0.9641), files 1.3-2x as large; and six cuts' x264 threads no longer fight over
    the cores. 0: medium crf 18 on every core, as before."""
    if not _fast("CUT_ENC"):
        return ["-preset", "medium", "-crf", "18"]
    out = ["-preset", _env("YT_CUT_PRESET") or "veryfast", "-crf", _env("YT_CUT_CRF") or "13"]
    try:
        import cpus
        out += ["-threads", str(max(2, int(cpus.ffmpeg_threads(post_slots()))))]
    except Exception:                                          # noqa: BLE001 - x264's own thread count
        pass
    return out


def _wagami_clip(vid: str, a: float, b: float, sec: Path, floor: int = 0) -> bool:
    """Wagami clips (the default since 10-16; WAGAMI_CLIPS=0 off): the section [a, b] cut on this computer from Wagami's
    link to the video's picture stream (10-21: the links flow — wagami.clip; no door, no proxy, no YouTube page read
    here; the cut is a stream copy like the yt-dlp one, FRONTIER_FAST_CUT_COPY=0 an encode). Kept only as a picture whose
    length matches the section (to the video's end) within 0.35 s and that clears the title's floor; anything else goes
    to yt-dlp, as before. YouTube ids only, at most wagami.clip_max_s() (60 s). A failure logs Wagami's own status,
    class and message (wagami_clip_failed: msg, status, cls — JamesWatson 10-19: the log only said "error")."""
    try:
        import wagami
    except ImportError:
        return False
    info = {}
    try:
        if not _YT_ID.match(str(vid)) or not wagami.clips_on():
            return False
        wagami.clip(vid, a, b, sec, height=1080, copy=_fast("CUT_COPY"), info=info)
    except Exception as e:                                     # noqa: BLE001 - yt-dlp cuts it
        sec.unlink(missing_ok=True)
        _event("wagami_clip_failed", vid=str(vid)[:40], why=str(getattr(e, "kind", "") or type(e).__name__)[:40],
               status=int(getattr(e, "status", 0) or 0), cls=str(getattr(e, "cls", "") or "")[:40],
               msg=getattr(wagami, "_clean", str)(e)[:160], rid=str(getattr(e, "rid", "") or "")[:40], s=info.get("s"))
        with _BR_LOCK:
            _WCOUNT["clips_failed"] += 1
        return False
    w, h, dur = _probe(sec)
    want = float(info.get("expect_s") or (b - a))
    why = ("no picture" if not w else f"{dur:.2f} s for a {want:.2f} s section" if abs(dur - want) > 0.35
           else f"{_label(w, h)}p under the {floor}p floor" if floor and 0 < _label(w, h) < floor else "")
    if why:
        sec.unlink(missing_ok=True)
        _event("wagami_clip_refused", vid=str(vid)[:40], why=why, how=str(info.get("how") or ""))
        return False
    with _BR_LOCK:
        _WCOUNT["clips"] += 1
        if info.get("how") and info["how"] != "links":
            _WCOUNT["clips_" + str(info["how"])] += 1          # links_reused / files / files_trimmed
    return True


def cut_clip(vid: str, start: float, end: float, dest: Path, work: Path, logo: bool = False,
             min_s: float = CLIP_MIN_S, corner: str = "", cfg: dict = None, kind: str = "", meta: dict = None) -> float:
    """The shot [start, end] of a video as a clean, muted 1920x1080 clip (_cut_clip_now). Returns its length, 0 if
    none. F5 / N10: a clip this machine already cut under the same rules (or the story source cut) is cloned, and a
    shot known to fail the cut rules for its picture is not fetched again (_clip_from_memory); every fresh result is
    remembered (_clip_to_memory). FRONTIER_FAST_STORY_CACHE=0 and FRONTIER_FAST_NEG_CACHE=0: cut as before."""
    info = meta if isinstance(meta, dict) else {}
    if not corner:                   # R11: a source the footage judge caught with a channel bug is cut clean at once
        try:
            import footjudge as _fj
            c_ = _fj.known_logos(work).get(str(vid))
            if c_:
                logo, corner = True, c_
        except Exception:            # noqa: BLE001 - cut as logged
            pass
    key = _clip_key(vid, start, end, logo, min_s, corner, cfg, kind) if (_fast("STORY_CACHE") or _fast("NEG_CACHE")) \
        else ""
    if key:
        got = _clip_from_memory(key, work, vid, start, end, dest, info)
        if got is not None:
            return got
    got = _cut_clip_now(vid, start, end, dest, work, logo, min_s, corner, cfg, kind, info)
    if key:
        _clip_to_memory(key, dest, got, info)
    return got


# 10-18 (Greg, #bugs): "yt-dlp tried 62 clip cuts … most failed with an ffmpeg crash code. One video was retried about 14
# times" — every shot of a source whose sections will not come down ran its own two tries. After CUT_FAIL_MAX failed
# sections of one video in this run, its other shots are skipped at once (the pick moves on to other sources).
CUT_FAIL_MAX = int(os.environ.get("YT_CUT_FAIL_MAX") or 2)
_CUT_FAILS: dict = {}
_CUT_FAILS_LOCK = threading.Lock()


def _cut_failed(vid: str) -> None:
    with _CUT_FAILS_LOCK:
        _CUT_FAILS[str(vid)] = _CUT_FAILS.get(str(vid), 0) + 1


def _cut_dead(vid: str) -> bool:
    with _CUT_FAILS_LOCK:
        return _CUT_FAILS.get(str(vid), 0) >= CUT_FAIL_MAX


def _cut_try_s(attempt: int, vid: str = "") -> float:
    """How long one yt-dlp section download may take: the first try YT_CUT_TRY_S (120 s; footage express 10-21,
    FRONTIER_FAST_CUT_STALL — on the PL film two cuts through the residential proxy hung 256 and 271 s and held the
    whole cut step, while the slowest of 25 others took 74 s), the second (from another address) 600 s as before.
    A GTA 6 API stream clip (Twitch / Kick / X): 90 s, then 180 s — a stream recording that will not give its seconds
    is skipped, the video goes on (2026-11-22)."""
    if str(vid).startswith(("g6:", "g6_")):
        return 90.0 if attempt == 0 else 180.0
    if attempt == 0 and _fast("CUT_STALL"):
        return max(20.0, _num_env("YT_CUT_TRY_S", 120.0))
    return 600.0


def _run_cut(cmd: list, timeout: float):
    """subprocess.run for a yt-dlp section download, in a process group of its own: past `timeout` yt-dlp AND the
    ffmpeg it runs are killed (subprocess.run's own timeout killed yt-dlp only — its ffmpeg went on writing the
    section). A CompletedProcess, or None on the timeout."""
    posix = os.name == "posix"
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace", **({"start_new_session": True} if posix else {}))
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            if posix:
                import signal
                os.killpg(p.pid, signal.SIGKILL)
            else:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            p.kill()
            p.communicate(timeout=10)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        return None
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


# A section asked of YouTube (--download-sections) is read by ffmpeg over one long connection, and YouTube throttles
# that to a crawl: a 6-second shot took 5-8 minutes on a home line (2026-10-13) while yt-dlp's own chunked
# downloader fetched the whole 44 MB video in 10 s. So a YouTube source is downloaded whole, once per job, and every
# shot is cut from it here. YT_CUT_LOCAL=0 goes back to sections; a video over YT_CUT_LOCAL_MB is cut as a section.
CUT_LOCAL = os.environ.get("YT_CUT_LOCAL", "1").strip().lower() not in ("0", "false", "no", "off")
CUT_LOCAL_MB = float(os.environ.get("YT_CUT_LOCAL_MB", "1500"))
_WHOLE_LOCKS: dict = {}
_WHOLE_FAILED: set = set()


def _whole_file(vid: str, work: Path, fmt: str):
    """The whole video (picture only) in work/whole/, downloaded once by yt-dlp's own downloader — or None. The
    download holds a slot of the cutting pool's door (_door_slot), like a section download."""
    if not CUT_LOCAL or str(vid).startswith(("ia:", "g6:", "g6_")):
        # (a GTA 6 API stream clip: its source is an hours-long Twitch / Kick recording — downloaded whole it ran 30 min
        # and timed out, 2026-11-22; its few seconds come down as a section)
        return None
    d = work / "whole"
    with _LOCK:
        lock = _WHOLE_LOCKS.setdefault(vid, threading.Lock())
    with lock:
        got = [p for p in d.glob(f"{_safe(vid)}.*") if p.suffix not in (".part", ".ytdl", ".json")] if d.exists() else []
        if got:
            return got[0]
        if vid in _WHOLE_FAILED:
            return None
        d.mkdir(parents=True, exist_ok=True)
        src = _source(vid, work, door=_door_slot)
        r = None
        with _door_slot("cut"):
            # _run_cut: past the time yt-dlp AND its ffmpeg end (subprocess.run's timeout left ffmpeg downloading for an
            # hour, 2026-11-22); None on the timeout
            r = _run_cut(ytdlp(vid) + ["-q", "--no-warnings", "-f", fmt, "--max-filesize",
                                       f"{int(CUT_LOCAL_MB)}M", "-o", str(d / _safe(vid)) + ".%(ext)s"] + src, 1800)
        got = [p for p in d.glob(f"{_safe(vid)}.*") if p.suffix not in (".part", ".ytdl", ".json")]
        if not got:
            if r is not None:
                _note_err(r.stderr, vid)
            _WHOLE_FAILED.add(vid)
            return None
        return got[0]


def _cut_local(vid: str, a: float, b: float, sec: Path, work: Path, fmt: str) -> bool:
    """[a, b] of the whole video cut on this machine into `sec` (re-encoded, so it starts on its own frame)."""
    src = _whole_file(vid, work, fmt)
    if src is None:
        return False
    tmp = sec.with_name(sec.stem + ".cut.mp4")
    try:
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a:.3f}", "-i", str(src), "-t", f"{b - a:.3f}",
                            "-map", "0:v:0", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                            "-pix_fmt", "yuv420p", str(tmp)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        tmp.unlink(missing_ok=True)
        return False
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 1000:
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(sec)
    return True


def _cut_clip_now(vid: str, start: float, end: float, dest: Path, work: Path, logo: bool = False,
                  min_s: float = CLIP_MIN_S, corner: str = "", cfg: dict = None, kind: str = "", meta: dict = None) -> float:
    """The shot [start, end] of a video as a clean, muted 1920x1080 clip. Returns its length, 0 if none.
    `logo`: the shot log saw a channel logo in a corner — cropped out even when the shot does not move.
    `corner`: which corner it sits in (tl/tr/bl/br): that corner leaves the frame whatever the edges show.
    `cfg`: this job's settings(); with the per-title quality keys a 1080p format is asked for first, the source's
    quality label (_label: a 1920x804 film is 1080p) must clear min_height for the shot's `kind`, a crop may cost
    25 % of the source's own 16:9 picture (40 % archive), and with strict_text burned-in text is looked for over
    the WHOLE picture (bands the edge search half-cut, a lower third's plate, lettered corner bugs) and in the
    window — cropped away (at most band_zoom in all) or the shot is dropped. Without them: exactly as before.
    `meta`: a dict filled with what the cut found — src_w/src_h (the downloaded picture), eff_h (source lines that
    fill the 1080 frame after bar, logo and band crops), zoom, the text bands, and why a shot was dropped."""
    q = cfg if is_v2(cfg) else None
    floor = floor_for(q, kind, vid) if q else 0
    info = meta if isinstance(meta, dict) else {}
    pad = 1.2
    a, b = max(0.0, start - pad), end + pad
    sec = work / "sections" / f"{_safe(vid)}_{a:.1f}_{b:.1f}.mp4"
    sec.parent.mkdir(parents=True, exist_ok=True)
    if not sec.exists() and _cut_dead(vid):
        info["why"] = f"{CUT_FAIL_MAX} earlier sections of this video failed to download — skipped"
        return 0.0
    t_w = time.time()
    g6_crop = None
    if not sec.exists() and str(vid).startswith(("g6:", "g6_")):
        # a GTA 6 API stream clip: the API's own recipe — the stream's video address, the seconds, the crop that leaves
        # out the streamer's camera and chat (2026-11-22: cut from the page instead, 6 of 10 clips showed a face-cam,
        # a chat or a "commercial break" card and were thrown away). A recipe with no address (Twitch): the page's
        # section comes down as before and the crop is laid on it below.
        try:
            import gta6api
            rc_ = gta6api._recut_for(vid, a, b)
            if rc_ and rc_.get("media"):
                if not gta6api.cut(vid, a, b, sec):
                    info["why"] = "the stream would not give these seconds (its recording may have expired)"
                    return 0.0
            elif rc_ and gta6api.crop_filter(rc_):
                g6_crop = rc_
        except Exception:                               # noqa: BLE001 - the page download below, uncropped
            pass
    if not sec.exists() and _fast("WAGAMI") and _wagami_clip(vid, a, b, sec, floor):
        pass                                                # (the section came from Wagami)
    if _fast("WAGAMI"):
        _cut_t("wagami_try", t_w)
    if not sec.exists() and _cut_local(vid, a, b, sec, work, (_FMT_HD + _FMT) if q else _FMT):
        # the whole video came down once at full speed and the shot was cut from it on this machine
        if floor and 0 < _label(*_probe(sec)[:2]) < floor:
            sec.unlink(missing_ok=True)              # below the floor: the section download may find a sharper format
    if not sec.exists():
        copy_ = _fast("CUT_COPY")                           # Frontier 6 speed (Q1): the section as stream copy
        for attempt in range(2):
            t_src = time.time()
            src = _source(vid, work, door=_door_slot) if attempt == 0 else [_watch_url(vid)]
            if attempt == 0:
                _cut_t("source", t_src)
            with _door_slot("cut"):                         # F3: the slot is held while yt-dlp runs, no longer
                t_ = time.time()
                # the second try on the proxy leaves from another address (the first one's may have gone quiet)
                r = _run_cut(ytdlp(vid if attempt == 0 else f"{vid}#{attempt}") +
                             ["-q", "--no-warnings", "-f", (_FMT_HD + _FMT) if q else _FMT,
                              "--download-sections", f"*{a:.2f}-{b:.2f}"] + _section_args(copy_) +
                             ["-o", str(sec.with_suffix("")) + ".%(ext)s"] + src, _cut_try_s(attempt, vid))
                _door_note("cut", t_)
            if r is None:                                   # hung past its time: the next try, from another address
                for f_ in sec.parent.glob(sec.stem + ".*"):
                    f_.unlink(missing_ok=True)
                _event("ytdlp_cut_stalled", vid=str(vid)[:40], attempt=attempt, s=round(time.time() - t_, 1))
                continue
            got = sorted(sec.parent.glob(sec.stem + ".*"))
            if not got:
                _note_err(r.stderr, vid if attempt == 0 else f"{vid}#{attempt}")
                if copy_ and not _REFUSED_RE.search(r.stderr or ""):
                    # a section that would not come down as a stream copy (a container that does not take the stream):
                    # the second try is the old re-encoded section
                    copy_ = False
                    _event("cut_copy_failed", vid=str(vid)[:40], err=" ".join((r.stderr or "").split())[-140:])
            if got:
                if got[0] != sec:
                    got[0].rename(sec)
                # YouTube under bot-check pressure may serve a 360p format whatever the video has: below the
                # floor (by its quality label — a 1920x804 film is 1080p), the section is asked for once more
                # straight from the watch page
                if floor and attempt == 0 and 0 < _label(*_probe(sec)[:2]) < floor:
                    sec.unlink(missing_ok=True)
                    continue
                break
        if not sec.exists():
            _cut_failed(vid)
    if g6_crop is not None and sec.exists():
        try:
            import gta6api
            if not gta6api.crop_file(sec, g6_crop):
                sec.unlink(missing_ok=True)             # uncropped it would show the streamer's camera and chat
                info["why"] = "the stream clip could not be cropped to its game picture"
        except Exception:                               # noqa: BLE001
            sec.unlink(missing_ok=True)
    if not sec.exists():
        return 0.0
    post_ = _post_slot("cut")                               # F3: the local ffmpeg work, in its own smaller pool
    t_pw = time.time()
    post_.__enter__()
    t_post = _cut_t("post_wait", t_pw)                      # (F-P14: where a cut's ~30 s outside yt-dlp go)
    try:
        w, h, dur = _probe(sec)
        if not w or dur < min_s:
            return 0.0
        info.update(src_w=w, src_h=h)
        if floor and _label(w, h) < floor:
            # judged by the quality label: a 2.39 1920x804 or a 1.85 1920x1038 film is a 1080p source
            info["why"] = f"source {_label(w, h)}p under the {floor}p floor"
            return 0.0
        lo, hi = start - a, min(dur, end - a)
        cuts = [c for c in _cuts(sec) if c[1] > 0.05 and c[0] < dur - 0.05]
        t_ph = _cut_t("post_scan", t_post)
        # the model's bounds are good to about half a second: a real cut within a second moves them onto it
        dist = lambda c, t: 0.0 if c[0] <= t <= c[1] else min(abs(c[0] - t), abs(c[1] - t))
        near = lambda t: min((c for c in cuts if dist(c, t) <= 1.0), key=lambda c: dist(c, t), default=None)
        s0, e0 = near(lo), near(hi)
        # no cut within a second of a bound: the shot runs past it, or its edge is too soft to see —
        # a small margin either way
        lo = (s0[1] + 0.1) if s0 is not None else lo + 0.15
        hi = (e0[0] - 0.1) if e0 is not None else hi - 0.15
        # a cut still inside: the longest clean stretch between cuts
        free = [(lo, hi)]
        for c0, c1 in cuts:
            nxt = []
            for f0, f1 in free:
                if c1 + 0.1 <= f0 or c0 - 0.1 >= f1:
                    nxt.append((f0, f1))
                    continue
                nxt += [(f0, c0 - 0.1), (c1 + 0.1, f1)]
            free = [(f0, f1) for f0, f1 in nxt if f1 > f0]
        if not free:
            info["neg"] = "no clean stretch between the cuts"
            return 0.0
        lo, hi = max(free, key=lambda x: x[1] - x[0])
        room = hi - lo
        if room < min_s:
            info["neg"] = f"clean stretch {room:.1f} s, under {min_s:.1f} s"
            return 0.0
        length = min(room, CLIP_MAX_S)
        s = lo + (room - length) / 2
        slow = 1.12 if length < 4.0 else 1.0          # a short shot plays a touch slower, as in the edit
        area = _active(sec, w, h, s, length)
        cw, ch, cx, cy = _window(sec, s, s + length, area, dur, logo, corner)
        t_ph = _cut_t("post_frame", t_ph)
        if q and q.get("text_check"):
            # burned-in text in the window that will be shown: cropped out above (or below) its bands, at most
            # band_zoom in all, and looked at again; text that cannot be cropped away drops the shot (a strict
            # title loses a roof or a grille now and then rather than show a subtitle)
            win0 = win = (cw, ch, cx, cy)
            zmax = q.get("band_zoom", 1.3)
            # first the WHOLE picture: a subtitle or name caption the edge search cut in half leaves a sliver of
            # letter tops along the window's edge that the window's own frames cannot see as a band; a lower
            # third's graphic plate above its type goes with it. The window ends above (starts below) every such
            # band, or the shot is dropped
            whole = _band_frames(sec, s, length, area)
            edge = _text_band(whole)
            if edge["bottom"]:
                pt = _plate_top(whole, edge["bottom"][0])
                if pt < edge["bottom"][0]:
                    info["plate"] = pt
                    if edge["bottom"][0] - pt >= 0.06:
                        # a plate this tall is a designed lower-third graphic (a sports swoosh, a photo inset), not a
                        # name bar: its translucent tips run on above anything a crop could clear (measured on 390
                        # shipped clips: 3 shots, one of them a roof)
                        info["edge_band"] = {"bottom": (pt, edge["bottom"][1])}
                        info["why"] = f"burned-in text on a graphic plate bottom {pt:.2f}-{edge['bottom'][1]:.2f}"
                        return 0.0
                    edge["bottom"] = (pt, edge["bottom"][1])
            if edge["bottom"] or edge["top"]:
                new = _clear_edge(win, area, edge, zmax)
                if new is None:
                    info["edge_band"] = {z: edge[z] for z in ("bottom", "top") if edge[z]}
                    info["why"] = "burned-in text at the edge " + ", ".join(
                        f"{z} {edge[z][0]:.2f}-{edge[z][1]:.2f}{' (sure)' if edge['strong'].get(z) else ''}"
                        for z in ("bottom", "top") if edge[z])
                    return 0.0
                if new != win:
                    info["edge_band"] = {z: edge[z] for z in ("bottom", "top") if edge[z]}
                    win = new
            # lettered corner bugs and labels (REUTERS, AGENCY, a place card) the full-width test is too wide to see:
            # the window leaves each one out (above/below it or beside it, whichever costs less), or the shot goes
            for box in _corner_bands(whole):
                new = _clear_box(win, area, box, zmax * win[1] / max(1, win0[1]))
                if new is None:
                    info["corner_band"] = box
                    info["why"] = (f"burned-in text in a corner {box[0]} {box[1]:.2f}-{box[2]:.2f} "
                                   f"x {box[3]:.2f}-{box[4]:.2f}")
                    return 0.0
                if new != win:
                    info.setdefault("corner_bands", []).append(box)
                    win = new
            for tries in range(3):
                band = _text_band(_band_frames(sec, s, length, win))
                if not (band["bottom"] or band["top"]):
                    break
                info["text_band"] = {z: band[z] for z in ("bottom", "top") if band[z]}
                new = _clear_band(win, band, q.get("band_zoom", 1.3) * win[1] / max(1, win0[1])) if tries < 2 else None
                if new is None:
                    info["why"] = "burned-in text " + ", ".join(
                        f"{z} {band[z][0]:.2f}-{band[z][1]:.2f}{' (sure)' if band['strong'].get(z) else ''}"
                        for z in ("bottom", "top") if band[z])
                    return 0.0
                win = new
            cw, ch, cx, cy = win
            t_ph = _cut_t("post_bands", t_ph)
        # how many source lines fill the 1080 frame once bars, logos and text bands are cropped away
        base_h = min(area[1], area[0] * 9 / 16)
        info.update(eff_h=int(min(ch, h)), zoom=round(base_h / max(1, ch), 3))
        old_kind = str(kind).lower() in ARCHIVE_KINDS or str(vid).startswith("ia:")
        # a crop is judged against the source's OWN 16:9 picture (a 2.39 film's is 804 lines tall): it may cost 25 %
        # of it (40 % archive); and that picture itself must hold 70 % of the floor (50 % archive) — a phone's
        # 1080x1920 has a 607-line 16:9 picture: fine for a 720 floor, not for a 1080 one
        if floor and (ch < min(floor, base_h) * (0.6 if old_kind else 0.75) or base_h < floor * (0.5 if old_kind else 0.7)):
            info["why"] = f"cropped to {int(ch)} lines, under the {floor}p floor"
            return 0.0
        conform = f"fps={FPS}"
        if (cfg or {}).get("smooth_fps"):
            conform = smooth_conform(sec, FPS)
        vf = ((f"setpts=PTS*{slow:.3f}," if slow > 1.0 else "") +
              f"crop={cw}:{ch}:{cx}:{cy},scale={W}:{H}:flags=lanczos,setsar=1,{conform},format=yuv420p")
        aw, ah, ax, ay = area
        if (isinstance(cfg, dict) and cfg.get("fit") == "pillar" and not logo and not corner
                and ah > 0 and aw / ah < 1.6 and ch >= int(aw * 9 / 16) - 4):
            # the film's whole 4:3 picture at full height, on a blurred, darkened copy of itself — only when the
            # window found nothing to crop away (a smaller window hid a logo, a bug or burned-in text)
            info["fit"] = "pillar"
            vf = ((f"setpts=PTS*{slow:.3f}," if slow > 1.0 else "") +
                  f"crop={aw}:{ah}:{ax}:{ay},setsar=1,split=2[fa][fb];"
                  f"[fa]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=36,"
                  f"eq=brightness=-0.10:saturation=0.85[bg];"
                  f"[fb]scale=-2:{H}:flags=lanczos,setsar=1[fg];"
                  f"[bg][fg]overlay=(W-w)/2:0,{conform},format=yuv420p")
        enc_, kw_ = _nice(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.3f}", "-t", f"{length:.3f}", "-i", str(sec),
                           "-an", "-vf", vf, "-c:v", "libx264"] + _cut_enc() + ["-pix_fmt", "yuv420p", str(dest)])
        p = subprocess.run(enc_, capture_output=True, text=True, **kw_)
        got = _probe(dest)[2] if p.returncode == 0 and dest.exists() else 0.0
        t_ph = _cut_t("post_encode", t_ph)
        if got > 0:
            try:
                # press-camera strobes: one or two white frames at 60 fps read as a glitch once the clip is 30 fps
                import cinema
                cinema.unflash(dest)
            except Exception:                                  # noqa: BLE001 - the clip stays as it was cut
                pass
            if not info.get("fit"):
                _trim_black_side(dest, got)
        if got > 0 and _too_dark(dest, got):
            dest.unlink(missing_ok=True)
            info["neg"] = "too dark"
            _cut_t("post_after", t_ph)
            return 0.0
        _cut_t("post_after", t_ph)
        if 0 < got < min_s - 0.1:
            info["neg"] = f"cut {got:.1f} s, under {min_s:.1f} s"
        return got if got >= min_s - 0.1 else 0.0
    finally:
        sec.unlink(missing_ok=True)
        post_.__exit__(None, None, None)
        _cut_t("post_work", t_post)


def _trim_black_side(path: Path, dur: float) -> bool:
    """A black strip left at the side (or the top or the bottom) of a finished cut is cropped away and the picture filled
    again: a vignetted still hides its bar from cropdetect, and a window pushed off a corner logo keeps the bar on the
    other side (HOMETOWN, 2026-12-16: a Faygo bottle and an old shop with 250 black pixels on the left). Only a strip
    that is black in every frame and ends in a hard edge counts, so a dark room stays as it is."""
    w, h, frames = 192, 108, []
    for t in (0.06, 0.28, 0.5, 0.72, 0.94):
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{dur * t:.2f}", "-i", str(path), "-frames:v", "1", "-vf",
                            f"scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        if len(p.stdout) == w * h:
            frames.append(np.frombuffer(p.stdout, np.uint8).reshape(h, w).astype(np.float32))
    if len(frames) < 3:
        return False
    f = np.stack(frames)

    def strip(lines) -> int:
        """How many of these lines (frames x lines x pixels, from the edge inwards) are a black bar."""
        dark = np.percentile(lines, 97, axis=2).max(0) < 14.0
        n = int(np.argmin(dark)) if not dark.all() else 0
        if n < 2 or n > lines.shape[1] * 0.22:
            return 0
        inner = lines[:, n + 1:n + 4].mean()                  # a hard edge: the picture starts at once
        return n + 1 if inner > 34.0 else 0
    cols, rows = f.transpose(0, 2, 1), f
    l, r, t_, b = strip(cols), strip(cols[:, ::-1]), strip(rows), strip(rows[:, ::-1])
    if not (l or r or t_ or b):
        return False
    pw, ph = W * (1 - (l + r) / w), H * (1 - (t_ + b) / h)
    cw = min(pw, ph * W / H)
    ch = cw * H / W
    x, y = W * l / w + (pw - cw) / 2, H * t_ / h + (ph - ch) / 2
    tmp = path.with_name(path.stem + "_edge.mp4")
    enc_, kw_ = _nice(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-an", "-vf",
                       f"crop={int(cw) // 2 * 2}:{int(ch) // 2 * 2}:{int(x)}:{int(y)},scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p",
                       "-c:v", "libx264"] + _cut_enc() + ["-pix_fmt", "yuv420p", str(tmp)])
    p = subprocess.run(enc_, capture_output=True, text=True, **kw_)
    if p.returncode == 0 and tmp.exists() and abs(_probe(tmp)[2] - dur) < 0.3:
        tmp.replace(path)
        return True
    tmp.unlink(missing_ok=True)
    return False


def _too_dark(path: Path, dur: float) -> bool:
    """A night scene that reads as a black screen: three frames all darker than a dim room."""
    lum = []
    for t in (dur * 0.2, dur * 0.5, dur * 0.8):
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                            "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        if len(p.stdout) == 64 * 36:
            lum.append(sum(p.stdout) / (64 * 36))
    return bool(lum) and max(lum) < 18


def _signature(path: Path, dur: float):
    """What a clip shows, small enough to compare: for two of its frames, the whole picture and 45
    zoomed-in crops of it. Two clips of one photograph — pushed in on it by different amounts, as
    documentaries do — still match one of each other's crops."""
    from PIL import Image
    fulls, crops = [], []
    for t in (dur * 0.3, dur * 0.7):
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(path), "-frames:v", "1",
                            "-vf", "scale=160:90,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        if len(p.stdout) != 160 * 90:
            continue
        img = Image.frombytes("L", (160, 90), p.stdout)
        for z in (1.0, 0.85, 0.72, 0.6, 0.5):
            cw, ch = int(160 * z), int(90 * z)
            for oy in sorted({0, (90 - ch) // 2, 90 - ch}):
                for ox in sorted({0, (160 - cw) // 2, 160 - cw}):
                    v = np.asarray(img.crop((ox, oy, ox + cw, oy + ch)).resize((40, 22), Image.BILINEAR), np.float32).ravel()
                    v = v - v.mean()
                    v = v / (float(np.linalg.norm(v)) + 1e-3)
                    (fulls if z == 1.0 else crops).append(v)
    if not fulls:
        return None
    return np.stack(fulls), np.stack(fulls + crops)


def _same_picture(a, b, limit: float = 0.8) -> bool:
    return bool((a[0] @ b[1].T).max() > limit or (b[0] @ a[1].T).max() > limit)


def samepic_note(ydir: Path, dest: Path, what: tuple, sig, sigs: list, sig_of: dict, rows: list) -> None:
    """FRONTIER_SAMEPIC_LOG=1 (speed 10-23, F-P15, diagnostics only — nothing decided here): a clip take() drops as the
    same picture as a kept one leaves its evidence in youtube/rejected/samepic/ — one frame of each (320x180, 30 % in)
    and a samepic.jsonl row with both sources and the match score — before it is deleted. Concorde 10-22 dropped 95 of
    300 first picks this way (4-11 % on 13 other runs): re-uploads of one archive film, or false matches? Never fails."""
    try:
        hit = next((o for o in sigs if _same_picture(sig, o)), None)
        if hit is None:
            return
        kept = next((k for k, v in sig_of.items() if v is hit), "")
        row = next((r for r in rows if r.get("path") == kept), {})
        score = float(max((sig[0] @ hit[1].T).max(), (hit[0] @ sig[1].T).max()))
        out = Path(ydir) / "rejected" / "samepic"
        out.mkdir(parents=True, exist_ok=True)
        n = len(list(out.glob("*_drop.jpg"))) + 1
        for src, name in ((dest, f"{n:03d}_drop.jpg"), (Path(kept) if kept else None, f"{n:03d}_kept.jpg")):
            if src is None or not Path(src).exists():
                continue
            d_ = _probe(Path(src))[2]
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, d_ * 0.3):.2f}", "-i", str(src),
                            "-frames:v", "1", "-vf", "scale=320:180", str(out / name)], capture_output=True, timeout=60)
        vid, s, e, w = what
        rec = {"n": n, "score": round(score, 3), "drop": {"video": vid, "start": s, "end": e, "w": w,
                                                         "clip": Path(dest).name},
               "kept": {"video": row.get("video", ""), "start": row.get("start"), "end": row.get("end"),
                        "w": row.get("w"), "clip": Path(kept).name if kept else ""},
               "same_source": bool(row) and row.get("video") == vid, "t": round(time.time(), 1)}
        with _LOCK:
            with open(out / "samepic.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:                                          # noqa: BLE001 - a diagnostic never costs the footage
        pass


# ── one source, many cuts (Robin 2026-10-04: "hrozně stejných záběrů … nemáš používat tolik stejných clips") ──────
# A 3-minute sample showed one night drone flight five times: two cuts of ONE continuous flight (its shot log split it
# at 4:55, so _overlaps saw two moments) plus the timeline's replays. Two cuts of one source must be visibly different
# shots, one source may not fill the film, and the timeline never puts two of its cuts side by side
# (make_video._build_astro_motion_plan). Measured on real clips (build/fixes/norepeat/LOG.md): the continuous flight
# scores colour 0.93; the most alike genuinely different cuts of one source (Apollo cabin interiors) 0.84.
# (2026-10-07: 50 s allowed 30-48 cuts of ONE source in a 25-40 minute film — "at most 30 per source in this film")
PER_SOURCE_EVERY_S = float(os.environ.get("YT_PER_SOURCE_EVERY_S", "90"))   # a source gives one cut per this much film
PER_SOURCE_WIN_S = float(os.environ.get("YT_PER_SOURCE_WIN_S", "300"))      # ...and at most PER_SOURCE_PER_WIN cuts
PER_SOURCE_PER_WIN = int(os.environ.get("YT_PER_SOURCE_PER_WIN", "3"))      #    inside any stretch this long
LOOKS_V = 1
_LW, _LH = 64, 36


def _look_feats(f) -> tuple:
    """(64-bin colour histogram, 16x9 grey layout) of one 64x36 RGB frame — the layout mean-free and unit length."""
    q = (f // 64).astype(np.int64)
    h = np.bincount((q[..., 0] * 16 + q[..., 1] * 4 + q[..., 2]).ravel(), minlength=64).astype(np.float32)
    lay = f.mean(axis=2).reshape(9, 4, 16, 4).mean(axis=(1, 3)).ravel()
    lay = lay - lay.mean()
    return h / max(1.0, float(h.sum())), lay / (float(np.linalg.norm(lay)) + 1e-3)


def look_sig(path: Path, dur: float = 0.0):
    """What a clip looks like, small and cheap — ffmpeg + numpy, no model, so it runs on pods and Windows: for three
    frames (a quarter, half and three quarters in) a colour histogram and a grey layout. None when no frame was read."""
    path = Path(path)
    dur = float(dur or 0) or _probe(path)[2]
    if dur <= 0:
        return None
    marks = [max(0.0, dur * f) for f in (0.25, 0.5, 0.75)]
    frames = []
    cmd = ["ffmpeg", "-v", "error"]
    for m in marks:
        cmd += ["-ss", f"{m:.2f}", "-i", str(path)]
    cmd += ["-filter_complex", "".join(f"[{k}:v]scale={_LW}:{_LH},setsar=1,format=rgb24[f{k}];" for k in range(3))
            + "[f0][f1][f2]hstack=inputs=3", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=90)
        if len(p.stdout) == 3 * _LW * _LH * 3:
            row = np.frombuffer(p.stdout, np.uint8).reshape(_LH, 3 * _LW, 3).astype(np.float32)
            frames = [row[:, k * _LW:(k + 1) * _LW] for k in range(3)]
        else:                                                # one seek past the end: frame by frame
            for m in marks:
                p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{m:.2f}", "-i", str(path), "-frames:v", "1",
                                    "-vf", f"scale={_LW}:{_LH}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                   capture_output=True, timeout=60)
                if len(p.stdout) == _LW * _LH * 3:
                    frames.append(np.frombuffer(p.stdout, np.uint8).reshape(_LH, _LW, 3).astype(np.float32))
    except (OSError, subprocess.SubprocessError):
        return None
    if not frames:
        return None
    feats = [_look_feats(f) for f in frames]
    return np.stack([h for h, _ in feats]), np.stack([g for _, g in feats])


def same_look(a, b, same_source: bool = True) -> bool:
    """Whether two clips look like the same shot on screen. Two cuts of ONE source: the same colours (a night flight,
    one press-conference podium), or alike colours in the same layout, or the same layout at another zoom. Clips of
    different sources only when colours and layout both match (the same picture uploaded twice)."""
    if a is None or b is None:
        return False
    hist = float(np.minimum(a[0][:, None, :], b[0][None, :, :]).sum(axis=-1).mean())
    lay = float((a[1] @ b[1].T).max())
    if same_source:
        return hist >= 0.90 or (hist >= 0.80 and lay >= 0.65) or lay >= 0.90
    return hist >= 0.85 and lay >= 0.90


# speed 10-23 (F-P9, FRONTIER_FAST_LOOKS_AT_CUT, on by default): a kept clip's look signature is made in the cut worker
# that wrote it (fetch_clips' cut(): the CPU work moves into the cut phase, outside the post slots) and remembered
# here under the same key looks() caches by — the path, its size and mtime, and the seconds it is read with — so
# diversify finds it instead of making ~200 of them on 4 threads after the cuts (Concorde 10-22: 32.5 s on the path).
# The same function and the same key: a clip changed since (a logo re-crop) has a new mtime and is looked at again.
_LOOK_MEMO: dict = {}


def _look_key(path: Path):
    try:
        st = Path(path).stat()
    except OSError:
        return None
    return f"{st.st_size}:{int(st.st_mtime)}"


def look_at_cut(path: Path, dur: float) -> None:
    """look_sig of a clip just cut, kept for looks() (FRONTIER_FAST_LOOKS_AT_CUT). Never fails the cut."""
    try:
        key = _look_key(path)
        if not key:
            return
        with _gate("looks", 4):                           # (as many at once as diversify's own pool made them)
            sig = look_sig(path, dur)
        if sig is None:
            return
        with _BR_LOCK:
            if len(_LOOK_MEMO) > 4000:                    # a server that runs for weeks: the oldest half goes
                for k in list(_LOOK_MEMO)[:2000]:
                    _LOOK_MEMO.pop(k, None)
            _LOOK_MEMO[(str(Path(path)), key, round(float(dur or 0), 2))] = sig
    except Exception:                                          # noqa: BLE001 - diversify makes it then
        pass


def looks(items: list, cache: Path = None, workers: int = 4) -> dict:
    """{clip name: look_sig} for [(path, seconds)] — cached in `cache` (youtube/looks.json) by size and mtime (and
    made already by the cut worker, look_at_cut)."""
    store = {}
    if cache is not None:
        try:
            store = json.loads(Path(cache).read_text(encoding="utf-8"))
            store = store if store.get("v") == LOOKS_V else {}
        except (OSError, ValueError, AttributeError):
            store = {}
    clips = store.setdefault("clips", {})
    store["v"] = LOOKS_V
    out, todo = {}, []
    for p, d in items:
        p = Path(p)
        try:
            st = p.stat()
        except OSError:
            continue
        key = f"{st.st_size}:{int(st.st_mtime)}"
        got = clips.get(p.name)
        if isinstance(got, dict) and got.get("k") == key:
            out[p.name] = (np.asarray(got["h"], np.float32), np.asarray(got["g"], np.float32)) if got.get("h") else None
        else:
            todo.append((p, float(d or 0), key))
    if todo:
        def sig_of(x):
            with _BR_LOCK:
                got = _LOOK_MEMO.pop((str(x[0]), x[2], round(float(x[1] or 0), 2)), None)
            return got if got is not None else look_sig(x[0], x[1])
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            for (p, _d, key), sig in zip(todo, ex.map(sig_of, todo)):
                out[p.name] = sig
                clips[p.name] = {"k": key, "h": np.round(sig[0], 4).tolist() if sig else None,
                                 "g": np.round(sig[1], 4).tolist() if sig else None}
        if cache is not None:
            try:
                Path(cache).write_text(json.dumps(store), encoding="utf-8")
            except OSError:
                pass
    return out


def look_twins(rows: list, ydir: Path = None) -> dict:
    """{clip name: {names of the other clips that look the same}} for clips.json rows: two cuts of one source that are
    not visibly different shots, or two clips of any sources that show the same picture (same_look)."""
    items = [(Path(r["path"]), float(r.get("dur") or 0)) for r in rows if r.get("path") and Path(r["path"]).exists()]
    sig = looks(items, (Path(ydir) / "looks.json") if ydir else None)
    src = {Path(r["path"]).name: str(r.get("video") or "") for r in rows if r.get("path")}
    names = [p.name for p, _ in items if sig.get(p.name) is not None]
    out = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if same_look(sig[a], sig[b], bool(src.get(a)) and src.get(a) == src.get(b)):
                out.setdefault(a, set()).add(b)
                out.setdefault(b, set()).add(a)
    return out


# the share of the channel now rendering (settings() sets it from look.youtube.source_share; jobs render one at a
# time, and the timeline asks over_cap without a style). A celebrity biography's footage lives in a few long sources
# - whole episodes, long interviews - and the default share of each in a short film starved it.
_SHARE_CAP = {"every_s": PER_SOURCE_EVERY_S, "per_win": PER_SOURCE_PER_WIN}


def source_cap(runtime: float) -> int:
    """How many cuts one source video may give a film this long: one per `every_s` (PER_SOURCE_EVERY_S by default)."""
    return max(1, int(round(float(runtime or 0) / _SHARE_CAP["every_s"])))


def over_cap(times: list, t: float, runtime: float) -> bool:
    """Whether one more cut of a source, at second `t`, is past its share: `times` are where its cuts already play."""
    return (len(times) >= source_cap(runtime)
            or sum(1 for x in times if abs(float(x) - float(t)) < PER_SOURCE_WIN_S / 2) >= _SHARE_CAP["per_win"])


def _runtime(needs: list) -> float:
    return max((float(x.get("t") or 0) + float(x.get("dur") or WINDOW_S) for x in needs if isinstance(x, dict)),
               default=0.0)


def want_seconds(engine, style: str, runtime: float, job: Path = None) -> float:
    """About how many seconds of footage slots a film this long wants: what the director's scenes leave. With `job`
    and its director.json, the seconds its planned scenes really leave free (the share a style asks for overstated the
    scenes a director places: an ANALOG film read "671 s for about 679 s" while its timeline wanted 830 s); else
    pacing.scene_share_body (0.42 by default)."""
    if job is not None:
        try:
            # the first plan, when the director already planned again for short footage (its scenes cover more, and
            # measured against them the footage would stop counting as short)
            first = Path(job) / "director.before_short.json"
            scenes = json.loads((first if first.exists() else Path(job) / "director.json").read_text(
                encoding="utf-8")).get("scenes") or []
            spans = sorted((float(s.get("t") or 0), float(s.get("end") or 0)) for s in scenes if isinstance(s, dict))
            covered, reach = 0.0, 0.0
            for a, b in spans:
                a, b = max(a, reach), min(b, float(runtime or 0))
                if b > a:
                    covered += b - a
                    reach = b
            if spans and runtime:
                return max(0.0, float(runtime) - covered)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    pace = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("pacing") or {}
    try:
        share = float(pace.get("scene_share_body") or 0.42)
    except (TypeError, ValueError):
        share = 0.42
    return float(runtime or 0) * (1.0 - share)


def diversify(engine, rows: list, ydir: Path, runtime: float, want_s: float = 0.0, share: bool = True) -> list:
    """The clips of one film made varied. A cut that looks like an earlier-ranked cut of its source (or shows the same
    picture as any other clip) goes. With `share`, a cut over its source's share (over_cap) goes too when its stretch
    keeps another clip AND the film keeps enough footage without it (want_s x 1.2): when footage is short a different
    shot of a busy source beats a hold or a repeat, and the timeline still keeps such a cut for last (make_video, soft
    share). The editor's ranking (window, order) decides which one stays. Dropped clips move to youtube/rejected/
    (rejected/diversify.json says why)."""
    if len(rows) < 2:
        return rows
    order = sorted(rows, key=lambda r: (int(r.get("w") or 0), int(r.get("order") or 0)))
    try:
        twins = look_twins(order, ydir)
    except Exception as e:                                     # noqa: BLE001 - the share rule still holds
        _log(engine, f"  footage variety: look check skipped — {type(e).__name__}: {str(e)[:100]}")
        twins = {}
    why, keep = {}, []
    for r in order:
        n = Path(r["path"]).name
        hit = sorted(twins.get(n, set()) & {Path(k["path"]).name for k in keep})
        if hit:
            why[n] = "looks like " + ", ".join(hit)
        else:
            keep.append(r)
    times, over = {}, []
    for r in (keep if share else []):
        v = str(r.get("video") or "")
        ts = times.setdefault(v, [])
        if v and over_cap(ts, float(r.get("t") or 0), runtime):
            over.append(r)
        else:
            ts.append(float(r.get("t") or 0))
    in_w = collections.Counter(int(r.get("w") or 0) for r in keep)
    left = sum(float(r.get("dur") or 0) for r in keep)
    kept_over = 0
    for r in reversed(over):                                   # the lowest-ranked first
        w, d = int(r.get("w") or 0), float(r.get("dur") or 0)
        if in_w[w] > 1 and (not want_s or left - d >= 1.2 * want_s):
            why[Path(r["path"]).name] = f"over its source's share ({r.get('video')}: {source_cap(runtime)} per film, " \
                                        f"{_SHARE_CAP['per_win']} per {PER_SOURCE_WIN_S / 60:.0f} min)"
            in_w[w] -= 1
            left -= d
        else:
            kept_over += 1                                     # its stretch's only clip, or footage would run short
    if kept_over:
        _log(engine, f"  footage variety: {kept_over} cut(s) over their source's share kept — their stretch has "
                     f"nothing else, or the film would run short of footage (the timeline uses them last)")
    if not why:
        return rows
    rej = Path(ydir) / "rejected"
    rej.mkdir(parents=True, exist_ok=True)
    try:
        old = json.loads((rej / "diversify.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    for n in why:
        try:
            os.replace(Path(ydir) / n, rej / n)
        except OSError:
            pass
    old.update(why)
    (rej / "diversify.json").write_text(json.dumps(old, indent=1, ensure_ascii=False), encoding="utf-8")
    alike = sum(1 for w in why.values() if w.startswith("looks"))
    _log(engine, f"  footage variety: {len(why)} cut(s) out — {alike} looked like another cut, {len(why) - alike} over "
                 f"their source's share (at most {source_cap(runtime)} per source in this film, "
                 f"{_SHARE_CAP['per_win']} per {PER_SOURCE_WIN_S / 60:.0f} minutes)")
    return [r for r in rows if Path(r["path"]).name not in why]


# ── short supply: pick again from what was already watched (repeat audit 2026-10-07) ─────────────────────────────────
# A film whose clips fall short of its footage slots ends in holds and, when even those run out, in real shots shown
# twice (a 40-minute 5.3 film: 43 of 155 real slots). The shortfall was rarely the catalogue's: five short real jobs had
# 400-900 usable shots never picked, 2000-4800 s, from sources that DID download — four to eight times what they
# lacked. The editor had picked up to YT_PER_NEED a stretch, YouTube refused part of the downloads, and only stretches
# that lost EVERY pick were picked again. The top-up asks the editor once more for the stretches furthest below their
# share, from the watched videos' shots nobody tried (sources that downloaded first; only those, and the Internet
# Archive, while YouTube refuses this machine). No new watching; a few pick calls and the downloads.
TOPUP_ROUNDS = int(_num_env("YT_TOPUP", 1))                    # passes when the supply is short (0 = off)
TOPUP_MAX_CLIPS = int(_num_env("YT_TOPUP_MAX", 120))           # the most new picks one pass may cut
TOPUP_TO = float(_num_env("YT_TOPUP_TO", 1.0))                 # top up to this share of the seconds the slots want
TOPUP_NEAR_S = float(_num_env("YT_TOPUP_NEAR_S", 6))          # a new shot this close to a cut one is its shot again


def lacking(needs: list, rows: list, want_s: float) -> dict:
    """{stretch w: seconds of clips it lacks for its share of `want_s`} — only stretches short by a usable clip or more;
    {} when the film as a whole has its `want_s`."""
    if not needs or not want_s:
        return {}
    share = min(1.0, float(want_s) / (_runtime(needs) or 1.0))
    have = collections.Counter()
    for r in rows:
        have[int(r.get("w") or 0)] += float(r.get("dur") or 0)
    if sum(have.values()) >= float(want_s):
        return {}
    out = {}
    for x in needs:
        if isinstance(x, dict):
            d = share * float(x.get("dur") or WINDOW_S) - have[int(x.get("w") or 0)]
            if d >= CLIP_MIN_S:
                out[int(x.get("w") or 0)] = d
    return out


def topup_asks(needs: list, info: dict, rows: list, tried: dict, want_s: float, refused: bool = False,
               lit: bool = False, most: int = 0) -> list:
    """[(batch of stretches, [video dicts with only their untried usable shots])] — what the short-supply top-up asks the
    editor: the stretches whose clips are furthest below their share of `want_s` (the most lacking first, up to about
    half of `most` new picks' worth), each batch with the videos found for it and then the watched videos whose shots
    speak most about it. `tried`: {video: [(start, end)]} already picked. `refused`: YouTube is refusing this machine —
    only sources that downloaded (a row of theirs) and the Internet Archive. [] when nothing lacks or nothing is left."""
    lack = lacking(needs, rows, want_s)
    if not lack:
        return []                                              # the film has its footage: nothing to top up
    ok_src = {str(r.get("video") or "") for r in rows}
    pool = {}
    for v, iv in info.items():
        usable_ = (iv or {}).get("usable") or []
        if not usable_ or (refused and not (str(v) in ok_src or str(v).startswith("ia:"))):
            continue
        # never the scene of a clip already cut (within TOPUP_NEAR_S in its source): on screen it is that clip again
        near_ = [(a - TOPUP_NEAR_S, b + TOPUP_NEAR_S) for a, b in tried.get(v, [])]
        left = [s for s in usable_ if not _overlaps(near_, float(s["start"]), float(s["end"]))]
        if left:
            pool[v] = dict(iv, usable=left)
    if not pool:
        return []
    most = int(most or TOPUP_MAX_CLIPS)
    short = sorted((x for x in needs if isinstance(x, dict) and int(x.get("w") or 0) in lack),
                   key=lambda x: -lack[int(x.get("w") or 0)])[:max(1, most // 2)]
    short.sort(key=lambda x: float(x.get("t") or 0))
    bag = lambda s_: {w for w in re.findall(r"[a-z0-9]+", str(s_).lower()) if len(w) > 3}
    batches = literal_batches(short) if lit else [short[i:i + 4] for i in range(0, len(short), 4)]
    out = []
    for b in batches:
        own = [v for x in b for v in list(x.get("videos") or []) + list(x.get("spare") or []) if v in pool]
        want = bag(" ".join(f"{x.get('text', '')} {x.get('need', '')} {x.get('q', '')} {x.get('q2', '')} "
                            f"{x.get('subject', '')}" for x in b))
        rank = sorted((v for v in pool if v not in own),
                      key=lambda v: -sum(len(bag(s_.get("shows", "")) & want) for s_ in pool[v]["usable"]))
        vids = list(dict.fromkeys(own + rank))[:(LITERAL_VIDEOS if lit else WIDE_VIDEOS)]
        if lit and _ab("WIDE_VIDEOS"):
            # token diet (lossy): each short beat's own and most relevant videos, every beat's best first, at most 12
            vids = per_beat_videos(b, list(pool), lambda v: [s_.get("shows", "") for s_ in pool[v]["usable"]],
                                   lambda x: list(x.get("videos") or []) + list(x.get("spare") or []))
        vids.sort(key=lambda v: not (str(v) in ok_src or str(v).startswith("ia:")))   # stable: what downloads first
        if vids:
            out.append((b, [pool[v] for v in vids]))
    return out


def _cuts_while_refused(vid, ydir: Path) -> bool:
    """Whether a top-up pick of `vid` can still be cut while YouTube refuses this machine (token diet, TOPUP_SKIP): an
    Internet Archive film, or a YouTube video whose info file is fresh enough for _source to load it (under 4 hours,
    as _source decides) — its sections come without reading YouTube's page, which is what is being refused."""
    v = str(vid or "")
    if not v:
        return False
    if v.startswith("ia:"):
        return True
    try:
        info = Path(ydir) / "info" / f"{_safe(v)}.info.json"
        return info.exists() and time.time() - info.stat().st_mtime < 4 * 3600
    except OSError:
        return False


def picks_pass(engine, asks: list, pick, kind: str, lit: bool, cfg: dict = None, what: str = "") -> list:
    """Every (beats, videos) of `asks` picked by `pick(beats, videos)` under the call kind `kind`, three calls at a
    time, the picks in the order of `asks`. Token diet (FRONTIER_TOKEN_FOOTAGE_CATALOG): literal picks of a pass of two
    or more calls, with an engine whose route caches a system prompt (_has_system), share ONE film catalogue there
    when it costs less than every call's own shot list (`pick(beats, videos, catalog)`); the first call then goes
    alone, so the others read the catalogue it cached instead of all writing it at once."""
    cat = None
    if lit and len(asks) >= 2 and _tok("FOOTAGE_CATALOG") and _has_system(engine):
        try:
            with _in_pass(kind):                               # (the same shots per video as the calls read)
                cat = literal_catalog(asks, cfg)
            if catalog_pays(cat, len(asks)):
                _log(engine, f"  film catalogue for {len(asks)} {what or kind} pick call(s): {cat['videos']} videos, "
                             f"{cat['shots']} shots, {len(cat['text']) // 1000}k characters cached once instead of "
                             f"{cat['listing'] // 1000}k in the calls' own lists")
                _event("film_catalog", step=kind, calls=len(asks), videos=cat["videos"], shots=cat["shots"],
                       chars=len(cat["text"]), listing=cat["listing"])
            else:
                cat = None
        except Exception as e:                                 # noqa: BLE001 - each call lists its own shots then
            _log(engine, f"  film catalogue not used — {type(e).__name__}: {str(e)[:100]}")
            cat = None

    def one(a):
        with _named(engine, kind), _in_pass(kind):
            return pick(a[0], a[1], cat) if cat is not None else pick(a[0], a[1])
    out = []
    rest = list(asks)
    if cat is not None and rest:
        out.append(one(rest.pop(0)))
    with ThreadPoolExecutor(max_workers=_pick_workers()) as ex:      # (Frontier 6 speed, Q4: 6 at once)
        out += list(ex.map(one, rest))
    return [p for part in out for p in part]


def topup(engine, job: Path, rows: list, needs: list, info: dict, jobs: list, spans: dict, pick, take, cfg: dict,
          lit: bool, style: str = "", title: str = "", archive=None, fresh: bool = False) -> list:
    """fetch_clips' short-supply top-up (TOPUP_ROUNDS passes): while the clips fall short of TOPUP_TO x the seconds the
    footage slots want, the editor picks again (`pick(batch, videos)`) for the stretches topup_asks names, from the
    watched videos' untried shots; `take(jobs)` cuts them into `rows` (the very list given here — take appends to it);
    footjudge judges the new clips, diversify keeps the film varied. `jobs` and `spans` (fetch_clips' picks and cut
    moments) grow with what is tried. `archive(stretches)`: while YouTube refuses this machine, the Internet Archive is
    asked for the most lacking stretches first (free films, _archive_into). Returns the rows to keep. Anything that
    fails leaves the clips already cut. `fresh` (fetch_clips' force): footjudge takes no verdict from its cache."""
    if TOPUP_ROUNDS <= 0:
        return rows
    ydir = Path(job) / "youtube"
    try:
        want_ = want_seconds(engine, style, _runtime(needs), job)
        for _round in range(TOPUP_ROUNDS):
            have_ = sum(float(r.get("dur") or 0) for r in rows)
            if not want_ or have_ >= TOPUP_TO * want_:
                break
            if not _budget_ok(engine, "topup"):
                # token diet: the token saver (Pro) leaves the top-up out, and so does a spent Claude budget — the
                # clips already cut stand, the short stretches keep their scenes and holds (engine.budget_left wrote it down)
                _log(engine, f"  footage top-up left out — the token saver / this video's Claude budget "
                             f"(FRONTIER_TOKEN_SAVER=off, FRONTIER_CLAUDE_BUDGET_USD=0: ask anyway); "
                             f"{have_:.0f} s of clips, about {want_:.0f} s wanted")
                _event("topup_skipped", job, why="saver_or_budget", have_s=round(have_, 1), want_s=round(want_, 1))
                break
            tried = {}
            for _n, vid, s, e, _t, _l in jobs:
                tried.setdefault(vid, []).append((s, e))
            refused_ = refused_now()             # not while the proxy reaches YouTube (a refusal before the switch)
            added_ = None
            if refused_ and archive is not None:
                lack_ = lacking(needs, rows, TOPUP_TO * want_)
                short_ = sorted((x for x in needs if isinstance(x, dict) and int(x.get("w") or 0) in lack_),
                                key=lambda x: -lack_[int(x.get("w") or 0)])[:24]
                added_ = []
                try:
                    added_ = archive(sorted(short_, key=lambda x: float(x.get("t") or 0))) or []
                except Exception as e:                         # noqa: BLE001 - YouTube's own sources still count
                    _log(engine, f"  footage top-up: Internet Archive skipped — {type(e).__name__}: {str(e)[:100]}")
            asks = topup_asks(needs, info, rows, tried, TOPUP_TO * want_, refused=refused_, lit=lit)
            if not asks:
                break
            if (added_ is not None and not added_ and _tok("TOPUP_SKIP")
                    and not any(_cuts_while_refused((v or {}).get("id"), ydir) for _b, vs in asks for v in vs)):
                # token diet: YouTube refuses this machine's downloads, the Archive brought no film and no candidate
                # can be cut without reading YouTube's page again (no Archive film, no source whose info file
                # _source still loads) — every pick could only be a download that is refused again (run_cz: "0 s of
                # clips added"). A source that downloaded and still has a fresh info file is asked for, as before.
                _log(engine, f"  footage top-up skipped: YouTube refuses this machine's downloads, the Internet "
                             f"Archive added nothing and no candidate source can be cut without YouTube — "
                             f"{sum(len(b) for b, _v in asks)} short stretch(es) keep their scenes and holds "
                             f"(FRONTIER_TOKEN_TOPUP_SKIP=0: ask anyway)")
                _event("topup_skipped", job, why="refused", stretches=sum(len(b) for b, _v in asks))
                break
            again = picks_pass(engine, asks, pick, "topup", lit, cfg, what="top-up")
            # every short stretch's first new pick before any stretch's second (then cut to TOPUP_MAX_CLIPS)
            rank_, ordered = collections.Counter(), []
            for j_ in again:
                w_ = int(j_[0].get("w") or 0)
                ordered.append((rank_[w_], float(j_[0].get("t") or 0), j_))
                rank_[w_] += 1
            more_jobs = []
            for _r, _t, (need, vid, s, e, text, line) in sorted(ordered, key=lambda x: (x[0], x[1])):
                if len(more_jobs) >= TOPUP_MAX_CLIPS or _overlaps(spans.get(vid, []), s, e):
                    continue
                spans.setdefault(vid, []).append((s, e))
                more_jobs.append((need, vid, s, e, text, line))
            if not more_jobs:
                break
            n0 = len(rows)
            jobs += more_jobs
            take(more_jobs)
            new_rows = rows[n0:]
            del rows[n0:]
            if new_rows:
                try:
                    import footjudge
                    new_rows = footjudge.judge_new(engine, job, new_rows, needs, info, cfg, title,
                                                   **({"fresh": True} if fresh else {}))
                except Exception as e:                         # noqa: BLE001 - an unjudged clip beats no footage
                    _log(engine, f"  footage judge (top-up) skipped — {type(e).__name__}: {str(e)[:120]}")
                # in place: `take` appends to this very list in the next pass
                rows[:] = diversify(engine, rows + new_rows, ydir, _runtime(needs), want_s=want_)
            got_ = sum(float(r.get("dur") or 0) for r in rows) - have_
            _log(engine, f"  footage top-up: {len(more_jobs)} more shot(s) picked from the videos already watched for "
                         f"{sum(len(b) for b, _v in asks)} short stretch(es) — {max(0.0, got_):.0f} s of clips added "
                         f"({have_:.0f} s before, about {want_:.0f} s wanted"
                         + (", YouTube refusing: only sources that downloaded" if refused_ else "") + ")")
            if got_ <= 0:
                break
    except Exception as e:                                     # noqa: BLE001 - the clips already cut still stand
        _log(engine, f"  footage top-up skipped — {type(e).__name__}: {str(e)[:120]}")
    return rows


def supply_note(engine, job: Path, rows: list, style: str = "", needs: list = None) -> dict:
    """How much fresh real footage this film has against what its footage slots want — youtube/supply.json, read by
    director.plan (a short supply lets the scenes cover more of each stretch) — said in the run log, loudly when short."""
    ydir = Path(job) / "youtube"
    if needs is None:
        try:
            needs = json.loads((ydir / "needs.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            needs = []
    runtime = _runtime(needs or [])
    secs = sum(float(r.get("dur") or 0) for r in rows)
    # the director's own scenes once it has planned (make_video._replan_for_short_footage asks again then)
    want = want_seconds(engine, style, runtime, job)
    from_ = "director" if any((Path(job) / n).exists() for n in ("director.json", "director.before_short.json")) \
        else "pacing"
    note = {"clips": len(rows), "sources": len({str(r.get("video") or "") for r in rows}), "seconds": round(secs, 1),
            "runtime_s": round(runtime, 1), "want_s": round(want, 1), "want_from": from_,
            "short": bool(runtime and secs * 1.2 < want)}
    if is_literal(needs):
        # literal footage: the sentences no real footage shows (their subject was not found, or every pick was refused
        # or judged wrong) — the director gives them a real photo, a map or the headline first (director.plan), and the
        # timeline never covers them with a shot of another sentence's subject
        # (a sentence that names its subject and kept only shots the literal check called generic counts as bare too:
        # the director's photo, map or headline goes on it first, the generic shot only fills what is left)
        served = {int(r.get("w") or 0) for r in rows
                  if not (r.get("verified") == "generic" and r.get("mode") != "illustrative")}
        bare = [x for x in needs if isinstance(x, dict) and x.get("beat") and x.get("q")
                and x.get("mode") in ("literal", "illustrative") and int(x.get("w") or 0) not in served]
        note["literal"] = True
        note["bare"] = [{"w": int(x["w"]), "t": float(x.get("t") or 0), "dur": float(x.get("dur") or 0),
                         "mode": x.get("mode"), "subject": str(x.get("subject") or "")[:160],
                         "words": " ".join(str(x.get("text") or "").split()[:8]), "text": str(x.get("text") or "")[:300],
                         **({"person": str(x["person"])[:80]} if x.get("person") else {})}
                        for x in bare]
        note["bare_s"] = round(sum(float(x.get("dur") or 0) for x in bare), 1)
        # ...and the sentences that DO have footage of their own subject (a clip picked as literal or illustrative, not
        # judged otherwise): the director keeps its collages and graphics off them (director.plan, lit_spans)
        good = collections.Counter(int(r.get("w") or 0) for r in rows
                                   if str(r.get("judged") or r.get("verified") or r.get("match") or "").lower()
                                   in ("literal", "illustrative"))
        note["lit"] = [{"w": int(x["w"]), "t": float(x.get("t") or 0), "dur": float(x.get("dur") or 0),
                        "clips": good[int(x["w"])], "subject": str(x.get("subject") or "")[:120],
                        "words": " ".join(str(x.get("text") or "").split()[:8])}
                       for x in needs if isinstance(x, dict) and x.get("beat") and good.get(int(x.get("w") or 0))]
    try:
        ydir.mkdir(parents=True, exist_ok=True)
        (ydir / "supply.json").write_text(json.dumps(note, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    if note.get("bare"):
        _log(engine, f"  ⚠ {len(note['bare'])} sentence(s) ({note['bare_s']:.0f} s) have no real footage of their own "
                     f"subject — the director gives them a real photo, map or headline first: "
                     + "; ".join(f"{_mmss(b['t'])} {b['subject'][:40]}" for b in note["bare"][:6]))
    if note["short"]:
        # (it said "no shot is shown twice" — then the timeline replayed 36-43 shots in a 40-minute film: say what happens)
        _log(engine, f"  ⚠ FOOTAGE IS SHORT: {secs:.0f} s of real clips ({len(rows)} clips, {note['sources']} sources) "
                     f"for about {want:.0f} s of footage slots — more scenes, holds and early scenes cover the rest; a "
                     f"real shot comes back only when nothing else is left (footage_replays.json)")
    elif runtime:
        _log(engine, f"  footage supply: {secs:.0f} s of real clips for about {want:.0f} s of footage slots")
    return note


# ── the registry of moments already used ────────────────────────────────────────
def _used() -> dict:
    try:
        return json.loads(USED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# Across videos (repeat audit 2026-10-07): the registry kept only the last 500 source videos — four to ten films'
# worth (one film uses 40-150) — and blocked only the exact seconds used. On one channel (the same viewers) later films
# showed 9-28 % of their real footage as moments an earlier film had shown, and 5-15 % within 20 s of one.
USED_MAX = int(os.environ.get("YT_USED_MAX", "20000"))          # source videos remembered (the least recently used go)
USED_NEAR_S = float(os.environ.get("YT_USED_NEAR_S", "15"))     # another video's moment blocks this much around it too


def _overlaps(spans, s: float, e: float, job: str = "") -> bool:
    """Whether [s, e] overlaps a moment already used — by another video; a re-render of the same
    video may use its own moments again, and so may the other language versions of it named in YT_SHARE_WITH
    (job folder names, comma-separated): a Polish cut of a Czech video should show the same best shots. A moment
    another video used (a registry span, tagged with its job) blocks USED_NEAR_S around it as well: the next shot of
    the same scene reads as the same footage to a viewer of both films. Untagged spans (this job's own picks) count
    exactly."""
    share = {x.strip() for x in (os.environ.get("YT_SHARE_WITH") or "").split(",") if x.strip()}
    share |= _SHARE.get(job, set()) if job else set()        # F5: the story's other language versions (story_open)
    for x in spans:
        if len(x) > 2 and ((job and x[2] == job) or x[2] in share):
            continue
        m = USED_NEAR_S if len(x) > 2 else 0.0
        if not (e <= x[0] - m or s >= x[1] + m):
            return True
    return False


def _remember(picks: list, job: str = "") -> None:
    with _LOCK:
        used = _used()
        for vid, s, e in picks:
            spans = [x for x in used.pop(vid, []) if not (len(x) > 2 and x[2] == job and not (e <= x[0] or s >= x[1]))]
            used[vid] = spans + [[round(s, 1), round(e, 1), job]]       # re-inserted: the most recently used go last
        if len(used) > USED_MAX:                 # the least recently used videos go (500 forgot a channel's older films)
            used = dict(list(used.items())[-USED_MAX:])
        USED.write_text(json.dumps(used), encoding="utf-8")


# a stretch that reads like history: a year, an era, a word only an archive film really answers
_ERA = re.compile(r"\b(1[89]\d\d|200\d)\b|archiv|newsreel|historic|cold war|soviet|ussr|kgb|world war|"
                  r"nuclear test|propaganda|famine|reactor|liquidator|refugee|border guard|labor camp|labour camp",
                  re.I)


def _bag(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", str(text).lower()) if len(w) > 3}


# words a footage search adds to its subject ("Dubai Creek 1966 archival footage", "... British Pathé"): never the
# story's subject. The literal searches carry them in most queries, so the Archive's must-words for the Dubai test came
# out "dubai, footage, archive" and let in David Bowie, a Moloch ceremony and "Archival Footage from LOC" (2026-10-04)
_SEARCH_FILLER = {"footage", "archive", "archival", "archives", "video", "videos", "films", "documentary", "newsreel",
                  "newsreels", "aerial", "drone", "timelapse", "lapse", "interview", "report", "reports", "reuters",
                  "pathe", "british", "stock", "clips", "scene", "scenes", "official", "history", "historic",
                  "historical", "opening", "original", "rare", "colour", "color", "black", "white", "photos"}


def _story_words(needs: list, n: int = 3) -> list:
    """The story's own subject for an Archive search: the words its footage searches ask for most (over 4 letters),
    search filler left out."""
    counted = collections.Counter(w for x in needs for w in _bag(x.get("q") or "")
                                  if len(w) > 4 and w not in _SEARCH_FILLER)
    return [w for w, _ in counted.most_common(n)]


# literal footage: the Archive is asked for each sentence's own subject, not for the story's most repeated words — the
# 3D session's NOCTURNE runs (2026-10-04) searched "pegasus" + "bridge" and watched a 1965 cartoon, "radar" brought 1950s
# training films, and the NARA "Normandy, the Airborne Invasion of Fortress Europe" was never searched
_IA_COMMON = {"creek", "park", "river", "city", "coast", "gulf", "office", "headquarters", "building", "tower", "towers",
              "bridge", "footbridge", "island", "street", "school", "house", "prison", "field", "station", "centre",
              "center", "trade", "world", "national", "united", "states", "new", "old", "north", "south", "east", "west",
              "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
              "november", "december", "illustrative", "the", "and", "his", "her", "their"}
_IA_WEAK = {"washington", "york", "virginia", "moscow", "london", "paris", "berlin", "america", "american", "americans",
            "soviet", "soviets", "russia", "russian", "britain", "british", "england", "english", "germany", "german",
            "france", "french", "europe", "european", "catholic", "mass", "church", "army", "navy", "war", "robert", "john",
            "james", "william", "michael", "david", "george", "richard", "thomas", "charles", "joseph", "mohammed",
            "muhammad", "ahmed", "ali", "abdullah", "fbi", "cia", "kgb", "police"}
_BEAT_FILL = {"the", "and", "for", "with", "from", "over", "into", "onto", "after", "before", "his", "her", "its", "their",
              "that", "this", "these", "those", "back", "about", "under", "while", "during"}


def _archive_asks(needs: list, want: int) -> list:
    """The Archive searches of a literal film: [{"q", "must", "w", "years"}] — one per sentence beat with a subject a
    camera could have filmed (the beats set before 2005 first: the Archive holds the old era), spread over the film,
    plus the person most of the beats are about. "must": the beat's own proper names (an item must name one of them in
    its title or description); "years": the beat's years, for the film's own year to be checked against."""
    rows = []
    for x in needs:
        if not isinstance(x, dict) or x.get("mode") not in ("literal", "illustrative") or not x.get("subject"):
            continue
        subj = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(x["subject"]), flags=re.I)
        years = _year_spans(f"{x.get('text', '')} {subj}")
        plain = re.sub(r"\b(1[89]\d\d|20[0-4]\d)s?\b|[(),;:]", " ", subj)
        words = [w for w in re.findall(r"[A-Za-z][\w'-]{2,}", plain) if w.lower() not in _SEARCH_FILLER
                 and w.lower() not in _BEAT_FILL]
        proper = [re.sub(r"'s$", "", w.lower()) for w in words if w[0].isupper() and w.lower() not in _IA_COMMON
                  and w.lower() not in _HONORIFIC]
        if not words:
            continue
        rows.append({"q": " ".join(words[:7]), "must": list(dict.fromkeys(proper)) or None, "w": x.get("w"),
                     "years": years, "old": bool(years) and min(a for a, _ in years) < 2005})
    order = [r for r in rows if r["old"]] + [r for r in rows if not r["old"]]
    step = max(1, len(order) // max(1, want * 2))
    asked = [order[i] for i in range(0, len(order), step)][:want * 3]
    people = collections.Counter(str(x.get("person")) for x in needs if isinstance(x, dict) and x.get("person"))
    if people:
        top, n_ = people.most_common(1)[0]
        last = (_name_toks(top) or [""])[-1]
        if n_ >= 3 and len(last) >= 4:
            asked = [{"q": top, "must": [last], "w": None, "years": [], "old": True}] + asked
    return asked


def _archive_broad_asks(needs: list, want: int) -> list:
    """XEDIT R2 (look.youtube.archive_broad): the sentence beats' subjects without the people's names — what a camera
    filmed and when ("Soviet air base fighter jets", "Japanese airport runway") — for the films no name finds."""
    rows, seen = [], set()
    for x in needs:
        if not isinstance(x, dict) or x.get("mode") not in ("literal", "illustrative") or not x.get("subject"):
            continue
        names = {t.lower() for t in _name_toks(str(x.get("person") or ""))}
        years = _year_spans(f"{x.get('text', '')} {x['subject']}")
        plain = re.sub(r"\b(1[89]\d\d|20[0-4]\d)s?\b|[(),;:']", " ", str(x["subject"]))
        words = [w for w in re.findall(r"[A-Za-z][\w-]{2,}", plain) if w.lower() not in _SEARCH_FILLER
                 and w.lower() not in _BEAT_FILL and w.lower() not in names and w.lower() not in _HONORIFIC]
        q = " ".join(words[:4])
        if len(words) >= 2 and q.lower() not in seen:
            seen.add(q.lower())
            rows.append({"q": q, "w": x.get("w"), "years": years})
    step = max(1, len(rows) // max(1, want))
    return rows[::step][:want]


_IA_PD = re.compile(r"^ia:(gov\.|prelinger|fedflix|usgovfilms|nasa|dod|universal_?newsreel|newsreel|"
                    r"\d{4}-\d\d-\d\d_|UniversalNewsreel)", re.I)    # 1962-10-22_The_Red_Threat = Universal Newsreels (PD)


def _ia_try(archiveorg, q: str, cfg: dict) -> list:
    """Broad asks only take the truly public-domain government / newsreel collections, and a film whose TITLE shares a
    content word with the ask (a name-less search otherwise brings lectures and cartoons)."""
    try:
        got = archiveorg.candidates(str(q)[:90], n=4, min_height=cfg["archive_min_height"])
    except Exception:                                          # noqa: BLE001 - a search is never worth the video
        return []
    want = {w for w in re.findall(r"[a-z]{4,}", str(q).lower())}
    return [c for c in got if _IA_PD.search(str(c.get("id") or ""))
            and want & set(re.findall(r"[a-z]{4,}", str(c.get("title") or "").lower()))][:2]


def _ia_era_ok(c: dict, years: list, gap: int = 16, must: list = None) -> bool:
    """Whether an Archive film can show a beat: its own year within `gap` of the beat's `years` (no year on either side:
    yes), and — with `must`, the beat's proper names — its TITLE names one of them (two when the beat has three or more):
    a description that merely mentions "FBI" brought an Aaron Swartz talk, a first name "Mohammed" another sheikh."""
    if must:
        head = set(re.findall(r"[a-z0-9']+", str(c.get("title") or "").lower()))
        if sum(1 for w in must if w in head) < (1 if len(must) <= 2 else 2):
            return False
        # a big city, a country or a first name alone is no subject ("Washington" brought a 1996 home movie, "Catholic
        # Mass" a 1944 invasion film for Hanssen's daily Mass): the beat's own specific name must be in the title
        strong = [w for w in must if w not in _IA_WEAK]
        if strong and not any(w in head for w in strong):
            return False
        if not strong and sum(1 for w in must if w in head) < min(2, len(must)):
            return False
    ys = _years(str(c.get("year") or "")[:4])
    if not ys or not years:
        return True
    return min(max(0, max(a, ys[0]) - min(b, ys[0])) for a, b in years) <= gap


_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")
_NEWSREEL_STOP = {"the", "and", "for", "with", "from", "that", "this", "days", "day", "years", "year", "story", "history",
                  "secret", "inside", "true", "real", "untold", "every", "what", "when", "who", "how", "why", "thirteen",
                  "fastest", "biggest", "last", "first", "never", "ever", "world", "people", "man", "men", "time"}


def _newsreel_films(archiveorg, needs: list, cfg: dict, job: Path, want: int = 4) -> list:
    """XEDIT R3 (look.youtube.archive_broad): a historical story's OWN newsreels — the public-domain Universal Newsreels
    (archive.org collection universal_newsreels, ids like 1962-10-22_The_Red_Threat) released in the months the
    script names (and the month after: a newsreel came out days after the event), ranked by how many of the story's
    words their titles and descriptions carry. Run 5 (Cuba): the per-sentence asks brought a 1961 JFK speech, a
    1960 debate and a Twitch stream while The Red Threat / The Cuban Crisis / Crisis Eases sat in the collection —
    a newsreel's title is a headline ("The Red Threat"), so the month finds it, not the title words.
    Only items with the collection's explicit public-domain licence. [] when the script names no newsreel-era date."""
    texts = [" ".join(str(x.get(k) or "") for k in ("subject", "text", "need", "q", "q2"))
             for x in needs if isinstance(x, dict)]
    try:
        title = (Path(job) / "title.txt").read_text(encoding="utf-8").strip()
    except OSError:
        title = ""
    years_all = collections.Counter(int(y) for t in texts + [title] for y in re.findall(r"\b(19[0-6]\d)\b", t))
    if not years_all:
        return []
    main_year = years_all.most_common(1)[0][0]
    months = []
    for t in texts:
        tl = t.lower()
        ys = [int(y) for y in re.findall(r"\b(19[0-6]\d)\b", t)]
        for mi, name in enumerate(_MONTHS, 1):
            if re.search(rf"\b{name}\b", tl) and not (name == "may" and not re.search(r"\bmay\s+\d", tl)):
                y = ys[0] if ys else main_year
                for ym in ((y, mi), (y + (mi == 12), 1 if mi == 12 else mi + 1)):
                    if ym not in months:
                        months.append(ym)
    # the story's words: the title's and the sentences' proper names / content words, most frequent first
    cnt = collections.Counter()
    for t in [title] * 3 + texts:
        for w in re.findall(r"[A-Za-z][A-Za-z'-]{3,}", t):
            wl = w.lower().strip("'")
            if wl in _NEWSREEL_STOP or wl in _SEARCH_FILLER or wl in _BEAT_FILL or wl in _MONTHS:
                continue
            cnt[wl] += 1
    kws = [w for w, _n in cnt.most_common(12)]
    if not kws:
        return []

    def hits(hay: str) -> int:
        toks = set(re.findall(r"[a-z]{4,}", hay.lower()))
        return sum(1 for k in kws if any(t.startswith(k) or k.startswith(t) for t in toks if min(len(t), len(k)) >= 4))

    fl = ("identifier", "title", "year", "date", "licenseurl", "downloads", "description")
    asks = [(f"collection:(universal_newsreels) AND identifier:{y}-{m:02d}-*", 1) for y, m in months[:6]]
    if not months:
        ors = " OR ".join(kws[:6])
        asks.append((f"collection:(universal_newsreels) AND identifier:{main_year}-* AND (title:({ors}) OR "
                     f"description:({ors}))", 2))
    import urllib.parse
    rows, seen = [], set()
    for q, need_hits in asks:
        p = {"q": q, "rows": 80, "page": 1, "output": "json"}
        url = f"{archiveorg.SEARCH}?" + urllib.parse.urlencode(p) + "".join(f"&fl[]={x}" for x in fl)
        try:
            docs = archiveorg._get(url)["response"]["docs"]
        except Exception:                                      # noqa: BLE001 - a search is never worth the video
            continue
        for d in docs:
            ident = str(d.get("identifier") or "")
            lic = str(d.get("licenseurl") or "")
            if not ident or ident in seen or not archiveorg.free_licence(lic):
                continue
            h = hits(f"{d.get('title') or ''} {d.get('description') or ''}")
            if h < need_hits:
                continue
            seen.add(ident)
            day = re.match(r"(\d{4})-(\d\d)-(\d\d)", ident)
            dist = min((abs((int(day.group(1)) - y) * 12 + int(day.group(2)) - m) for y, m in months), default=0) \
                if day else 99
            rows.append({"id": f"ia:{ident}", "identifier": ident, "title": str(d.get("title") or "")[:120],
                         "year": str(d.get("year") or d.get("date") or "")[:10], "licence": lic,
                         "page": f"{archiveorg.DETAILS}/{ident}", "downloads": int(archiveorg._num(d.get("downloads"))),
                         "hits": h, "tier": 0, "trusted": True, "_dist": dist,
                         # (speed 10-24: what the relevance gate reads, ia_relevant)
                         "description": (archiveorg.plain(d.get("description"), 300) if hasattr(archiveorg, "plain")
                                         else str(d.get("description") or "")[:300]),
                         "collections": ["universal_newsreels"]})
    rows.sort(key=lambda r: (-r["hits"], r["_dist"], r["identifier"]))
    out = []
    for r in rows:
        got = archiveorg.details(r["identifier"], cfg["archive_min_height"], 5400.0)
        if not got:
            continue
        got["page"] = r["page"]
        out.append({k: v for k, v in dict(r, **got).items() if k != "_dist"})
        if len(out) >= want:
            break
    return out


# ── speed 10-24 (FRONTIER_FAST_ARCHIVE_RELEVANCE, on): every Internet Archive film judged against the story BEFORE it
# is downloaded or watched. Measured 10-24 on a fresh 20-min Victor Lustig film ("The Man Who Sold the Eiffel Tower
# Twice"): the two Archive passes watched 'Home Movies: Can 11303: Dearborn, Michigan', 'Holt of the Secret Service
# Part 1 (1941)', 'Fine Young Cannibals - Suspicious Minds', 'Bridging San Francisco Bay (ca. 1937)', 'Meet Your
# Federal Government (1946)' and 'Life of a- very suspicious party but NSF (2022)' — 518 s and 594 s of the footage
# step, 102 "usable" shots and one 5-s clip in the film — because a beat's must-words ("Suspicious", "Secret Service")
# sat in their titles. The gate reads what a film IS (title, year, collection, description, subjects): one batched
# call per pass for every candidate without a verdict, the verdicts kept in the job (youtube/ia_relevance.json, per
# story). An unanswered call, or a film the answer leaves out, keeps the film, as before. 0: no gate.
# Review fix (10-24): the gate reads EVERY proper name the narration uses ("Names and places", not a 40-subject sample —
# Vienna, Alcatraz, the Secret Service and New York were missing from it), each film beside the sentence whose search
# found it ("found for: ..."), the generic-word examples never one of the story's own names (the Secret Service caught
# Lustig; "tower" is the Eiffel Tower), and it keeps a film when unsure.
ARCHIVE_RELEVANCE_PROMPT = """You screen Internet Archive films for the documentary "[INSERT TITLE HERE]" before any
of them is downloaded. Only a film whose own footage can show this story is worth watching.

What the narration names — its people, places, years and events:
[INSERT STORY HERE]

The candidate films (number. title (year) [collection] — description | subjects — found for: what the sentence whose
search found the film shows, its years and the names it uses):
[INSERT FILMS HERE]

For every film decide "keep":
- true when the film itself can show at least one of: a person the narration names; a place, building, institution
  or agency the narration names (see "Names and places" and the sentence it was found for), filmed in or near the
  story's years; an event the narration names; or the story's own era AND setting (the street life of that city in
  that decade, that prison, that agency at work in those years).
- a word the film's title shares with the story counts only when it means the same thing there: a generic word
  ([INSERT GENERIC HERE]) or a common first name never counts — a song, a band, a home movie or a show whose title
  happens to carry the word is out. A name of the story inside a longer name counts only for that same person, place
  or agency.
- false for fiction: a feature film, a serial, a dramatisation, a cartoon, a comedy sketch; and for a lecture, a
  talk, a podcast, a slideshow.
- false for a film of a place the narration never names (unless it shows a person or event the narration names),
  however good its footage; and for a film of the story's places in an era so far from the story's years that they
  looked different then.
- keep when unsure: a film whose title or description names a person, place, agency or event of the story (or that
  setting in the story's years) stays, even when it does not say more. A year alone, or a word alone, is not enough.
Answer ONLY a JSON array, one item per film, in order: [{"n": 1, "keep": false, "why": "at most 8 words"}]"""
IA_REL_VERSION = "2"               # in the cache's key: a verdict an older prompt gave is asked again
IA_REL_GENERIC = ("suspicious", "secret", "service", "tower", "money", "party", "deal", "minds", "home")
IA_REL_TIMEOUT_S = 60.0            # FRONTIER_ARCHIVE_RELEVANCE_S: how long a pass waits for the gate's answer
IA_REL_FILE = "ia_relevance.json"
IA_REL_MAX = 80                    # films one relevance call reads (more stay unjudged: kept, as before)
_IA_REL_LOCK = threading.Lock()
_IA_WATCHING: dict = {}            # str(job) -> the Archive film ids being watched right now (no other pass asks for them)


def _ia_key(c: dict) -> str:
    """An Archive candidate's item ("ia:<identifier>/<file>" -> "<identifier>"): what a verdict is kept under."""
    ident = str((c or {}).get("identifier") or "").strip()
    if not ident:
        ident = str((c or {}).get("id") or "").split(":", 1)[-1].split("/", 1)[0].strip()
    return ident


def _ia_title(job, title: str = "") -> str:
    """The story's title for the relevance gate: the first line of <job>/title.txt, else `title`."""
    try:
        first = (Path(job) / "title.txt").read_text(encoding="utf-8").strip().splitlines()
        if first and first[0].strip():
            return first[0].strip()[:160]
    except (OSError, TypeError):
        pass
    return str(title or "").strip()[:160]


def _story_needs(job, needs: list) -> list:
    """The whole story's stretches for the relevance gate: the job's youtube/needs.json (plan_needs wrote every one of
    them) — a top-up or a repick hands _archive_films only its short stretches — else `needs`."""
    try:
        saved = json.loads((Path(job) / "youtube" / "needs.json").read_text(encoding="utf-8"))
        if isinstance(saved, list) and any(isinstance(x, dict) for x in saved):
            return saved
    except (OSError, ValueError, TypeError):
        pass
    return list(needs or [])


# words a capitalised sentence often starts with — never a name on their own (a name is kept when it also stands
# capitalised inside a sentence anywhere in the story)
_NAME_STARTERS = {"the", "a", "an", "in", "inside", "on", "at", "by", "for", "from", "with", "without", "he", "she", "it",
                  "they", "we", "you", "i", "his", "her", "their", "its", "this", "that", "these", "those", "there",
                  "then", "when", "while", "after", "before", "but", "and", "or", "so", "yet", "as", "if", "one", "two",
                  "three", "what", "who", "which", "where", "how", "why", "no", "not", "every", "each", "some", "all",
                  "most", "many", "few", "only", "even", "just", "now", "later", "years", "months", "days", "close",
                  "establishing", "period", "vintage", "men", "man", "women", "woman", "people", "hands", "here",
                  "within", "across", "behind", "under", "over", "until", "once", "still", "nobody", "everyone",
                  "someone", "nothing", "everything", "instead", "because", "though", "although", "yes", "illustrative",
                  "wide", "aerial", "interior", "exterior", "black", "white", "macro", "shot", "scene"}
_NAME_LINK = {"de", "la", "le", "du", "des", "of", "von", "van", "der", "den", "di", "da", "del", "sur"}   # ("of the")


_NAME_ABBR = {"st", "dr", "mr", "mrs", "ms", "jr", "sr", "mt", "ft", "gen", "col", "capt", "lt", "sgt", "rev", "no"}


def _caps_phrases(text: str) -> list:
    """[(phrase, starts a sentence)] — the runs of capitalised words in `text` ("Hôtel de Crillon", "U.S. Secret
    Service" -> "Secret Service", "New York"), joined over the small words names carry ("de", "of", "von", "of the");
    a possessive ends a run ("Lustig's American partner" -> "Lustig")."""
    out, cur, link, start, initial, prev = [], [], [], False, True, ""

    def flush():
        if cur:
            out.append((" ".join(cur), start))
    for tok in re.findall(r"[^\W\d_][\w'’-]*|\d+|[^\w\s]", str(text or "")):
        word = tok[0].isalpha()
        if tok == "." and (len(prev) == 1 and prev.isalpha() or prev.lower() in _NAME_ABBR):
            prev = tok
            continue                                           # ("U.S.", "St.", "Dr.": no sentence ends there)
        prev = tok
        low = tok.lower()
        if word and tok[0].isupper():
            own = re.sub(r"['’]s$", "", tok)
            if cur:
                cur += link + [own]
            else:
                cur, start = [own], initial
            link = []
            if own != tok:                                     # (a possessive: the name ends here)
                flush()
                cur = []
        elif word and cur and (low in _NAME_LINK or (low == "the" and link and link[-1].lower() == "of")):
            link.append(tok)
        else:
            flush()
            cur, link = [], []
        initial = (not word and tok in ".!?:;\"“”(") or (initial and not word and tok in ",-–—'’")
    flush()
    return out


def _story_names(beats: list, people: bool = True, cap: int = 120) -> list:
    """Every proper name the narration's sentences use — their subjects and words (and, `people`, the person each beat is
    about) — each once, the most used first: the relevance gate's "Names and places" (review 10-24: a 40-subject sample
    left out Vienna, Alcatraz, the Secret Service and New York). A sentence's capitalised first word counts only when
    the story also capitalises it inside a sentence, or when the rest of its name is not one the story knows ("But
    Lustig" -> "Lustig", "Reportedly" -> nothing, "Secret Service" stays); a subject's first word unless it is one a
    caption starts with ("Close", "Period")."""
    rows, inside = [], set()
    for x in beats or []:
        if not isinstance(x, dict):
            continue
        subj = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(x.get("subject") or ""), flags=re.I)
        texts = [("subject", subj), ("text", str(x.get("text") or ""))] + \
            ([("person", str(x.get("person") or ""))] if people else [])
        for kind, t_ in texts:
            for ph, initial in _caps_phrases(t_):
                words = ph.split()
                at_start = initial and kind != "person"
                rows.append((words, at_start, kind))
                inside.update(w.lower() for w in (words[1:] if at_start else words))
    cnt, form, order = collections.Counter(), {}, {}
    for words, at_start, kind in rows:
        words = list(words)
        if at_start and words:
            w0 = words[0].lower()
            rest_known = len(words) > 1 and all(w.lower() in inside for w in words[1:])
            if w0 in _NAME_STARTERS or (kind == "text" and w0 not in inside and (len(words) == 1 or rest_known)):
                words = words[1:]                              # (a sentence's first word, not a name)
        ph = " ".join(words).strip(" '’-")
        key = ph.lower()
        if len(key) < 2:
            continue
        if " " not in key and (key in _IA_COMMON or key in _SEARCH_FILLER or key in _HONORIFIC or key in _BEAT_FILL
                               or key in _NAME_STARTERS):
            continue
        cnt[key] += 1
        form.setdefault(key, ph)
        order.setdefault(key, len(order))
    return [form[k] for k in sorted(cnt, key=lambda k: (-cnt[k], order[k]))][:cap]


def _story_brief(needs: list, title: str = "", people: bool = True) -> str:
    """What the relevance gate reads about the story: the title, the people the beats are about, every proper name the
    sentences use, the years they name and what the sentences show (their subjects, spread over the whole film, at most
    40). `people`=False: without the people — the cache's key (the picks write the people they found into needs.json
    after the first pass)."""
    beats = [x for x in needs or [] if isinstance(x, dict)]
    who = collections.Counter(str(x.get("person") or "").strip() for x in beats if str(x.get("person") or "").strip()) \
        if people else collections.Counter()
    spans = [sp for x in beats for sp in _year_spans(f"{x.get('text', '')} {x.get('subject', '')}")]
    subs, seen = [], set()
    for x in beats:
        s = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(x.get("subject") or ""), flags=re.I).strip() \
            or str(x.get("need") or "").strip() or str(x.get("text") or "").strip()
        s = " ".join(s.split())[:100]
        if s and s.lower() not in seen:
            seen.add(s.lower())
            subs.append(s)
    if len(subs) > 40:
        step = len(subs) / 40.0
        subs = [subs[int(i * step)] for i in range(40)]
    lines = [f"Title: {title or '-'}"]
    if who:
        lines.append("People named: " + "; ".join(p for p, _n in who.most_common(10)))
    names = _story_names(beats, people=people)
    if names:
        lines.append("Names and places the narration uses: " + "; ".join(names))
    if spans:
        top = collections.Counter(a for a, _b in spans).most_common(4)
        lines.append(f"Years named: {min(a for a, _ in spans)}-{max(b for _, b in spans)} (most often "
                     + ", ".join(str(y) for y, _n in top) + ")")
    lines.append("What the sentences show, in order:")
    lines += [f"- {s}" for s in subs]
    return "\n".join(lines)


def _beat_index(needs: list) -> dict:
    """{str(w): stretch} — what an Archive ask's "w" names, for _ia_for."""
    return {str(x.get("w")): x for x in needs or [] if isinstance(x, dict) and x.get("w") is not None}


def _ia_for(x: dict, beats: dict) -> str:
    """What the relevance gate reads beside a film about the ask that found it (review 10-24: the gate was never told
    which sentence found a film): "found for: <what that sentence shows> (<its years>), names: <its own names>"; a
    whole-story ask says so. `beats`: _beat_index of the stretches the asks were made for."""
    if not isinstance(x, dict):
        return ""
    b = beats.get(str(x.get("w"))) if x.get("w") is not None else None
    if not isinstance(b, dict):
        q = " ".join(str(x.get("q") or "").split())[:70]
        return f"found for: the whole story (search \"{q}\")" if q else ""
    subj = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(b.get("subject") or ""), flags=re.I).strip() \
        or str(b.get("need") or "").strip() or str(b.get("text") or "").strip()
    years = x.get("years") or _year_spans(f"{b.get('text', '')} {b.get('subject', '')}")
    names = [str(m) for m in (x.get("must") or [])] or _story_names([b], people=True, cap=5)
    out = "found for: " + " ".join(subj.split())[:100]
    if years:
        out += f" ({min(a for a, _ in years)}" + (f"-{max(b_ for _, b_ in years)}" if max(b_ for _, b_ in years)
                                                   != min(a for a, _ in years) else "") + ")"
    if names:
        out += ", names: " + ", ".join(names[:5])
    return out


def _ia_rel_read(ydir: Path, story: str) -> dict:
    """The job's relevance verdicts for this story ({} for another story's file, or none)."""
    try:
        d = json.loads((Path(ydir) / IA_REL_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict) or d.get("story") != story or not isinstance(d.get("films"), dict):
        return {}
    return {str(k): v for k, v in d["films"].items() if isinstance(v, dict) and isinstance(v.get("keep"), bool)}


def _ia_rel_cap():
    """FRONTIER_ARCHIVE_RELEVANCE_S (review 10-24): how long an Archive pass waits for the gate's answer, in seconds —
    unset: IA_REL_TIMEOUT_S; 0 or negative: until it comes. A late answer is kept for the next pass."""
    v = _env("FRONTIER_ARCHIVE_RELEVANCE_S")
    if not v:
        return IA_REL_TIMEOUT_S
    try:
        f = float(v)
    except ValueError:
        return IA_REL_TIMEOUT_S
    return f if f > 0 else None


def _ia_generic(names: list) -> str:
    """The generic-word examples of the gate's prompt, never a word of one of the story's own names."""
    own = {w for n in names or [] for w in re.findall(r"[a-z]+", str(n).lower())}
    return ", ".join(f'"{w}"' for w in IA_REL_GENERIC if w not in own) or '"suspicious"'


def ia_relevant(engine, job, needs: list, films: list, title: str = "") -> set:
    """speed 10-24 (FRONTIER_FAST_ARCHIVE_RELEVANCE, on): the keys (_ia_key) of `films` — Internet Archive candidates —
    whose own footage can show this story (the people, places, era or events the script names), judged in ONE Claude
    call for every film without a verdict in the job's cache. Every key when the switch is off, when there is nothing
    to ask or no Claude, and when the call goes unanswered or takes over FRONTIER_ARCHIVE_RELEVANCE_S (a film then
    stays, as before; a late answer is kept for the next pass); a film the answer skips stays too. A candidate's
    "_ia_for" (_ia_for) is read beside it. What is left out is said in one log line."""
    films = [c for c in films or [] if isinstance(c, dict) and _ia_key(c)]
    keys = list(dict.fromkeys(_ia_key(c) for c in films))
    if not keys or not _fast("ARCHIVE_RELEVANCE"):
        return set(keys)
    first, why_ = {}, {}
    for c in films:
        first.setdefault(_ia_key(c), c)
        f_ = str(c.get("_ia_for") or "").strip()
        if f_ and f_ not in why_.setdefault(_ia_key(c), []) and len(why_[_ia_key(c)]) < 2:
            why_[_ia_key(c)].append(f_)
    ydir = Path(job) / "youtube"
    whole = _story_needs(job, needs)
    brief = _story_brief(whole, _ia_title(job, title))
    import hashlib
    story = hashlib.sha1((f"v{IA_REL_VERSION}\n" + _story_brief(whole, _ia_title(job, title), people=False))
                         .encode("utf-8")).hexdigest()[:16]
    with _IA_REL_LOCK:
        verdicts = _ia_rel_read(ydir, story)
    cached_n = sum(1 for k in keys if k in verdicts)
    ask = [k for k in keys if k not in verdicts][:IA_REL_MAX]
    new, failed, late = {}, "", False
    rows = [first[k] for k in ask]

    def parse(got) -> dict:
        out_ = {}
        for k_, x in enumerate(got or [], 1):
            if not isinstance(x, dict):
                continue
            try:
                n = int(x.get("n", k_))
            except (TypeError, ValueError):
                continue
            keep = x.get("keep")
            if isinstance(keep, str):
                keep = keep.strip().lower() in ("true", "yes", "1", "keep")
            if not isinstance(keep, bool) or not 1 <= n <= len(rows):
                continue
            out_[_ia_key(rows[n - 1])] = {"keep": keep, "why": str(x.get("why") or "")[:80],
                                         "title": str(rows[n - 1].get("title") or "")[:80]}
        return out_

    def save(new_: dict) -> None:
        with _IA_REL_LOCK:                                   # (both Archive passes may judge at once: merged)
            merged = dict(_ia_rel_read(ydir, story), **new_)
            try:
                ydir.mkdir(parents=True, exist_ok=True)
                (ydir / IA_REL_FILE).write_text(json.dumps({"story": story, "films": merged}, indent=1,
                                                           ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass

    if ask and engine is not None and callable(getattr(engine, "_json_items", None)):
        lines = "\n".join(
            f"{n}. {str(c.get('title') or '')[:110]} ({str(c.get('year') or '')[:4] or '?'})"
            + (f" [{', '.join(str(x) for x in (c.get('collections') or [])[:2])}]" if c.get("collections") else "")
            + f" — {str(c.get('description') or '')[:220] or '(no description)'}"
            + (f" | {str(c.get('subjects') or '')[:100]}" if c.get("subjects") else "")
            + (f" — {' / '.join(why_[_ia_key(c)])}" if why_.get(_ia_key(c)) else "")
            for n, c in enumerate(rows, 1))
        prompt = (ARCHIVE_RELEVANCE_PROMPT.replace("[INSERT TITLE HERE]", _ia_title(job, title) or "-")
                  .replace("[INSERT STORY HERE]", brief).replace("[INSERT FILMS HERE]", lines)
                  .replace("[INSERT GENERIC HERE]", _ia_generic(_story_names(whole))))
        # review 10-24: the call in its own thread, waited for FRONTIER_ARCHIVE_RELEVANCE_S at most — _json_items retries
        # and falls back to another route (this very run's log: "anthropic after 332s: stream: stalled"), and a stall
        # here held the picks or the cuts. Past the limit every film stays, as for an unanswered call; the answer, when
        # it lands, is written to the job's cache for the next pass
        box, lk, done = {}, threading.Lock(), threading.Event()

        def call():
            try:
                with _named(engine, "namesakes.archive"):    # token diet: a safety check's family (thinking off)
                    box["got"] = engine._json_items(prompt, max_tokens=max(600, 40 * len(rows)))
            except (Exception, SystemExit) as e:             # noqa: BLE001 - every film stays, as before
                box["err"] = e
            with lk:
                box["done"] = True
                gone_late = bool(box.get("late"))
            done.set()
            if gone_late:
                try:
                    got_late = parse(box.get("got"))
                    if got_late:
                        save(got_late)
                except Exception:                            # noqa: BLE001 - a cache, never worth a crash
                    pass
        run = call
        try:
            bind = getattr(getattr(engine, "claude_step", None), "bind", None)
            if callable(bind):
                run = bind(call)                             # (the caller's kind and job, on the gate's thread)
        except Exception:                                    # noqa: BLE001
            run = call
        cap = _ia_rel_cap()
        threading.Thread(target=run, name="footage-archive-relevance", daemon=True).start()
        done.wait(cap)
        with lk:
            if not box.get("done"):
                box["late"] = late = True
        if late:
            failed = f"no answer in {cap:.0f} s — FRONTIER_ARCHIVE_RELEVANCE_S"
        elif box.get("err") is not None:
            failed = f"{type(box['err']).__name__}: {str(box['err'])[:100]}"
        else:
            new = parse(box.get("got"))
            if not new:
                failed = "no verdict in the answer"
    elif ask:
        failed = "no Claude here"
    if new:
        save(new)
        verdicts.update(new)
    out = {k for k in keys if verdicts.get(k, {}).get("keep", True)}
    gone = [k for k in keys if k not in out]
    if gone:
        _log(engine, f"  Internet Archive relevance: {len(gone)} of {len(keys)} film(s) left out before any download — "
                     + "; ".join(f"{str(first[k].get('title') or k)[:44]} ({str(verdicts[k].get('why') or 'unrelated')[:40]})"
                                 for k in gone[:6]) + (f" and {len(gone) - 6} more" if len(gone) > 6 else "")
                     + (f" ({cached_n} verdict(s) from the job's cache)" if cached_n else "")
                     + " (FRONTIER_FAST_ARCHIVE_RELEVANCE=0: watch them)")
    if failed:
        _log(engine, f"  Internet Archive relevance check unanswered ({failed}) — "
                     + (f"{len(ask)} film(s) without a verdict kept, as before" if gone else "every film kept, as before"))
    _event("ia_relevance", job, films=len(keys), asked=len(ask), dropped=len(gone), failed=bool(failed),
           timed_out=late, items=[str(first[k].get("title") or k)[:60] for k in gone[:6]])
    return out


def _archive_into(engine, needs: list, info: dict, ydir: Path, cfg: dict, used: dict, job: Path,
                  about_games: bool = False) -> list:
    """Free-licence films from the Internet Archive, watched before Claude picks, and handed to every stretch
    whose words they answer. The historical stretches are searched first, spread over the whole script so the
    films do not all land in one chapter. Returns the ids added to `info`."""
    return _archive_assign(engine, needs, info, _archive_films(engine, needs, {str(v) for v in info}, ydir, cfg, used,
                                                               job, about_games))


def _archive_assign(engine, needs: list, info: dict, got: list) -> list:
    """_archive_films' films into `info`, each handed to every stretch it can really answer; the ids added."""
    added = []
    for c, rows in got or []:
        entry = {"id": c["id"], "title": c["_title"], "channel": "Internet Archive",
                 "height": int(c.get("height") or 0), "usable": rows,
                 "credit": c.get("credit"), "licence": c.get("licence"), "page": c.get("page")}
        prev = info.get(c["id"])
        if isinstance(prev, dict) and "page" not in prev:
            # speed 10-24 (review fix): a bare catalogue entry of this film (fetch_clips' catalogue scan: no title, no
            # credit) is filled in place — the pool that holds it then reads the film's title and its credit line
            prev.clear()
            prev.update(entry)
        else:
            info[c["id"]] = entry
        added.append(c["id"])
        # every stretch this film can really answer gets it as a candidate
        shown = _bag(" ".join(s["shows"] for s in rows) + " " + c["title"])
        for x in needs:
            asked_for = x.get("q") and c.get("for_w") == x.get("w")
            if asked_for or len(_bag(f"{x.get('q', '')} {x.get('need', '')}") & shown) >= 2:
                x["videos"] = list(dict.fromkeys(list(x.get("videos") or []) + [c["id"]]))
    if added:
        _log(engine, f"  Internet Archive: {sum(len(info[v]['usable']) for v in added)} usable shot(s) from "
                     f"{len(added)} film(s)")
    return added


def _archive_films(engine, needs: list, seen: set, ydir: Path, cfg: dict, used: dict, job: Path,
                   about_games: bool = False) -> list:
    """The search and the watching of _archive_into, touching nothing it shares with the caller (footage express,
    10-21: it runs beside the watch-more round): [(film with its "_title", its usable shots)]; `seen`: the ids the
    fetch has already (never a film twice)."""
    if "archive" not in cfg["sources"] or cfg["archive_watch"] <= 0 or not needs:
        return []
    try:
        import archiveorg
    except ImportError:
        return []
    want = int(cfg["archive_watch"])
    era = [x for x in needs if _ERA.search(f"{x.get('q', '')} {x.get('q2', '')} {x.get('need', '')} {x.get('text', '')}")]
    order = era or needs
    # spread: the script is cut into as many parts as there are films to fetch, one stretch from each
    step = max(1, len(order) // max(1, want))
    asked = [order[i] for i in range(0, len(order), step)][:want * 3]
    # the story's own subject, taken from the words its searches keep asking for (the searches are English
    # whatever the narration speaks): two whole-subject queries stand at the front, because a film about the
    # subject serves the whole video, not one stretch
    subject = _story_words(needs)
    topic = " ".join(subject[:2])
    lit = is_literal(needs)
    if lit:
        # literal footage: each sentence's own subject and era (_archive_asks), never the story's most repeated words
        asked = _archive_asks(needs, want)
    elif topic:
        asked = [{"q": f"{topic} newsreel", "w": None}, {"q": f"{topic} film", "w": None}] + asked

    def look(x):
        try:
            # the film has to be about this story's own subject: a stretch asking for "prisoners released"
            # must not come back with a film about a court case on the other side of the world
            return archiveorg.candidates(str(x.get("q") or x.get("need") or "")[:90], n=2,
                                         min_height=cfg["archive_min_height"],
                                         must=(x.get("must") if lit else subject) or None)
        except Exception:                                      # noqa: BLE001 - a search is never worth the video
            return []

    seen, films = set(seen or ()), []
    with _LOCK:                                  # speed 10-24: a film another pass is watching right now is not asked for
        seen |= set(_IA_WATCHING.get(str(job)) or ())
    rel = _fast("ARCHIVE_RELEVANCE")             # speed 10-24: every candidate judged against the story (ia_relevant)
    if lit and cfg.get("archive_broad"):
        # XEDIT R3: the story's own newsreels first (the months the script names); with two or more of them the
        # per-sentence asks only add a few films (run 5 Cuba: they brought a Twitch stream and a 1960 debate)
        try:
            # (with the relevance gate: twice as many read, the gate's first min(4, want) kept)
            reels = _newsreel_films(archiveorg, needs, cfg, job, want=min(4, want) * (2 if rel else 1))
        except Exception as e:                                 # noqa: BLE001 - a search is never worth the video
            reels = []
            _log(engine, f"    Internet Archive newsreels: search failed — {str(e)[:120]}")
        if rel and reels:
            reels = [c for c in reels if c["id"] not in seen]
            ok_r = ia_relevant(engine, job, needs, [dict(c, _ia_for="found for: the story's own weeks (a newsreel of "
                                                                    "the months the script names)") for c in reels])
            reels = [c for c in reels if _ia_key(c) in ok_r][:min(4, want)]
        for c in reels:
            if c["id"] not in seen:
                seen.add(c["id"])
                films.append(dict(c, for_w=None))
        if films:
            _log(engine, f"    Internet Archive newsreels of the story's own weeks: "
                         + ", ".join(f"{c['title'][:48]}" for c in films))
        if len(films) >= 2:
            want = min(want, len(films) + 3)
            asked = asked[:max(0, want - len(films)) * 2]
    with ThreadPoolExecutor(max_workers=4) as ex:
        found = list(ex.map(look, asked))
    ok_ = None
    idx_ = _beat_index(needs) if rel else {}
    if rel:
        # speed 10-24: one relevance call for every candidate the rules below could take — a film left out lets its
        # ask take its next candidate instead (before, the first one that named a must-word was watched); each film
        # read beside the sentence whose search found it (_ia_for)
        ok_ = ia_relevant(engine, job, needs, [dict(c, _ia_for=_ia_for(x, idx_)) for x, cands in zip(asked, found)
                                               for c in cands if c["id"] not in seen and (not lit or _ia_era_ok(
                                                   c, x.get("years") or [], must=x.get("must")))])
    for x, cands in zip(asked, found):
        for c in cands:
            if c["id"] in seen or (lit and not _ia_era_ok(c, x.get("years") or [], must=x.get("must"))) \
                    or (ok_ is not None and _ia_key(c) not in ok_):
                continue
            seen.add(c["id"])
            films.append(dict(c, for_w=x.get("w")))
            break
        if len(films) >= want:
            break
    if lit and cfg.get("archive_broad") and len(films) < want:
        broad = _archive_broad_asks(needs, want * 2)
        with ThreadPoolExecutor(max_workers=4) as ex2:
            found2 = list(ex2.map(lambda x: _ia_try(archiveorg, x["q"], cfg), broad))
        ok2 = None
        if rel:
            ok2 = ia_relevant(engine, job, needs, [dict(c, _ia_for=_ia_for(x, idx_)) for x, cands in zip(broad, found2)
                                                   for c in cands if c["id"] not in seen
                                                   and _ia_era_ok(c, x.get("years") or [])])
        for x, cands in zip(broad, found2):
            for c in cands:
                if c["id"] in seen or not _ia_era_ok(c, x.get("years") or []) \
                        or (ok2 is not None and _ia_key(c) not in ok2):
                    continue
                seen.add(c["id"])
                films.append(dict(c, for_w=x.get("w")))
                break
            if len(films) >= want:
                break
    films = ia_watchable(films, ydir, engine, cfg.get("watcher") if isinstance(cfg, dict) else None)
    if not films:
        return []
    with _LOCK:                                  # (another Archive pass, beside this one, never asks for these)
        _IA_WATCHING.setdefault(str(job), set()).update(str(c["id"]) for c in films)
    _log(engine, f"  Internet Archive: watching {len(films)} free-licence film(s) — "
                 + ", ".join(f"{c['title'][:40]} ({c['year'] or '?'})" for c in films[:4]))

    def watch_ia(c):
        try:
            return c, shots(c["id"], ydir, cfg=cfg)
        except Exception as e:                                 # noqa: BLE001 - one film is never worth the rest
            _log(engine, f"    {c['identifier'][:40]}: not watched — {str(e)[:100]}")
            return c, {}

    got = []
    ex = ThreadPoolExecutor(max_workers=3)
    try:
        watched = _gather(engine, ex, watch_ia, films, what="Archive film", job=job)
    finally:
        ex.shutdown(wait=False)
        # review fix 10-24: every film of this pass leaves the in-flight set once the pass hands its films back — a
        # straggler _gather went on without too (it stayed for the whole job: no later pass asked for it again, a change
        # with every switch off). Kept until here, so that while this pass waits for a straggler its films already
        # watched are not read as bare catalogue entries (fetch_clips, FRONTIER_ARCHIVE_JOIN_S)
        with _LOCK:
            _IA_WATCHING.get(str(job), set()).difference_update(str(c["id"]) for c in films)
    for c, lg in watched:
        rows = [s for s in usable(lg, c["title"], cfg=cfg, height=int(c.get("height") or 0))
                if about_games or s["kind"] != "game"
                if not _overlaps(used.get(c["id"], []), s["start"], s["end"], job.name)]
        if not rows:
            continue
        # what the film really is, in the watcher's own words ("firefighters at an air base in Alaska"),
        # not the two words an uploader typed ("Firefighters Respond to Fire") — the choosing reads this,
        # and a documentary must not cut to the wrong country because a title was vague
        told = str(lg.get("video") or "").strip()
        got.append((dict(c, _title=(f"{told} — {c['title']}" if told else c["title"])[:160]), rows))
    return got


def _archive_join_cap():
    """speed 10-24 (FRONTIER_ARCHIVE_JOIN_S): how long the picks wait for the first Archive pass once the YouTube watch
    is done, in seconds — None (unset, empty or negative): until it ends, as before. What lands later is handed to the
    stretches before the second Archive pass, or at the judge / top-up (fetch_clips), never thrown away."""
    v = _env("FRONTIER_ARCHIVE_JOIN_S")
    if not v:
        return None
    try:
        f = float(v)
    except ValueError:
        return None
    return f if f >= 0 else None


def _archive_second_asks(engine, empty: list, needs: list, seen: set, ydir: Path, cfg: dict, job: Path, lit: bool,
                         title: str = "") -> list:
    """The second Archive pass's search (fetch_clips: for the stretches the picks left empty) — the films to watch,
    each with "for_w" (the stretch whose ask found it; None for a whole-story ask). The asks four at once
    (FRONTIER_FAST_IA_ASKS_PAR), the relevance gate over every candidate (FRONTIER_FAST_ARCHIVE_RELEVANCE), the watchers'
    size limit (FRONTIER_FAST_IA_LANES). Touches nothing it shares with the caller (FRONTIER_FAST_ARCHIVE_BESIDE_CUTS
    runs the watch beside the cuts). `seen`: the ids never asked again."""
    try:
        import archiveorg
    except ImportError:
        archiveorg = None
    want_ia = []
    subject = _story_words(needs)
    t_ia = time.time()
    if archiveorg is not None:
        seen_ia = {str(v) for v in seen or ()}
        # literal footage: the empty beats' own subjects, proper names and era (_archive_asks)
        asks_ = _archive_asks(empty, int(cfg["archive_watch"])) if lit else [
            {"q": str(x.get("q") or x.get("need") or ""), "must": subject or None, "years": [], "w": x.get("w")}
            for x in empty]
        ask_ia = lambda x: archiveorg.candidates(str(x.get("q") or "")[:90], n=2,
                                                 min_height=cfg["archive_min_height"], must=x.get("must") or None)

        def ask_ia_safe(x):
            try:
                return ask_ia(x)
            except Exception:                                  # noqa: BLE001 - a search is never worth the video
                return []
        found_ia = None
        gate = _fast("ARCHIVE_RELEVANCE")
        if _fast("IA_ASKS_PAR") and len(asks_) > 1:
            # footage express (10-21, FRONTIER_FAST_IA_ASKS_PAR): the asks four at once, as _archive_films asks
            # them — one after the other they held the main thread 142-182 s of the PL film's first 7 minutes;
            # read in the same order below, so the same films are chosen
            with ThreadPoolExecutor(max_workers=4) as ex_ia:
                found_ia = list(ex_ia.map(ask_ia_safe, asks_))
        elif gate and asks_:
            found_ia = [ask_ia_safe(x) for x in asks_]          # (every ask's candidates before the one gate call)
        ok_ = None
        if gate and found_ia is not None:
            # speed 10-24: one relevance call for every candidate the rules below could take, each film beside the
            # sentence whose search found it (_ia_for)
            idx_ = _beat_index(list(needs or []) + list(empty or []))
            ok_ = ia_relevant(engine, job, needs, [dict(c, _ia_for=_ia_for(x, idx_)) for x, cands in zip(asks_, found_ia)
                                                   for c in cands if c["id"] not in seen_ia and (not lit or _ia_era_ok(
                                                       c, x.get("years") or [], must=x.get("must")))], title=title)
        for k_ia, x in enumerate(asks_):
            if len(want_ia) >= cfg["archive_watch"]:
                break
            for c in (found_ia[k_ia] if found_ia is not None else ask_ia(x)):
                if c["id"] in seen_ia or (lit and not _ia_era_ok(c, x.get("years") or [], must=x.get("must"))) \
                        or (ok_ is not None and _ia_key(c) not in ok_):
                    continue
                seen_ia.add(c["id"])
                want_ia.append(dict(c, for_w=x.get("w")))
                break
    _record("footage.archive_asks", t_ia, job)
    return ia_watchable(want_ia, ydir, engine, cfg.get("watcher"))      # (FRONTIER_FAST_IA_LANES)


def _archive_second_watch(engine, want_ia: list, ydir: Path, cfg: dict, used: dict, job: Path) -> list:
    """The second Archive pass's films watched, three at once and every one of them, as before:
    [(film, its usable shots, what the watcher says it is)] — each shot held to the registry `used`."""
    if not want_ia:
        return []
    _log(engine, f"  Internet Archive: {len(want_ia)} free-licence film(s) — "
                 + ", ".join(f"{c['title'][:40]} ({c['year'] or '?'})" for c in want_ia[:4]))

    def watch_ia(c):
        try:
            return c, shots(c["id"], ydir, cfg=cfg)
        except Exception as e:                                 # noqa: BLE001 - one film is never worth the rest
            _log(engine, f"    {c['identifier'][:40]}: not watched — {str(e)[:100]}")
            return c, {}
    out = []
    with _Step("footage.archive", job), ThreadPoolExecutor(max_workers=3) as ex:
        for c, lg in ex.map(watch_ia, want_ia):
            rows_ = [s for s in usable(lg, c["title"], cfg=cfg, height=int(c.get("height") or 0))
                     if not _overlaps(used.get(c["id"], []), s["start"], s["end"], job.name)]
            if rows_:
                out.append((c, rows_, str((lg or {}).get("video") or "").strip()))
    return out


# words a search, a need or an Archive description carries whatever it shows ("archive footage", "period", "1920s"):
# never what makes a stretch wait for a film (review 10-24: 86 of the 189 measured searches said "archive", 84 "footage")
_WAIT_FILL = _SEARCH_FILLER | _BEAT_FILL | {"film", "period", "vintage", "era", "close", "shot", "shots", "establishing",
                                           "illustrative", "recreation", "reenactment", "silent", "early", "late",
                                           "years", "decade", "public", "domain", "movie", "movies", "camera", "people",
                                           "shows", "showing", "includes"}


def _wait_bag(text: str) -> set:
    """_bag without _WAIT_FILL and without years ("1925", "1920s")."""
    return {w for w in _bag(text) if w not in _WAIT_FILL and not re.fullmatch(r"\d+s?", w)}


def _archive_waiting(want_ia: list, empty: list) -> set:
    """FRONTIER_FAST_ARCHIVE_BESIDE_CUTS: the empty stretches (w) the second pass's films may answer — the one that
    asked for a film, and every one whose words share two with a film's title and description (_archive_assign's rule,
    before the shots are known; search filler and years never count). Their wide pick waits for the films, so it reads
    them as the old order did; a stretch this leaves out that a film answers after all still gets its pick then
    (archive_late: every stretch without a clip that _archive_assign hands a film)."""
    out = set()
    for c in want_ia or []:
        if c.get("for_w") is not None:
            out.add(c["for_w"])
        hay = _wait_bag(f"{c.get('title', '')} {c.get('description', '')}")
        for x in empty:
            if len(_wait_bag(f"{x.get('q', '')} {x.get('need', '')} {x.get('subject', '')}") & hay) >= 2:
                out.add(x["w"])
    return out


# ── the whole step ─────────────────────────────────────────────────────────────
_EARLY_CUTS: dict = {}       # str(job youtube dir) -> fetch_clips' CUT_EARLY thread while it runs


def fetch_clips(engine, script: str, job: Path, style: str, force: bool, title: str = "") -> list:
    """[{path, t, dur, video, start, end, need}] in narration order — `t` is the second of narration
    the clip was chosen for, `dur` how long the clip really runs."""
    _soundbites_early(engine, job, style)      # N8: the interview clips are found while the voice is being recorded
    ydir = job / "youtube"
    manifest = ydir / "clips.json"
    # the title's quality keys (floor, strict text, brief, taste, channels) choose the clips: clips.json made with
    # other keys is chosen again (the shot logs stay cached); a job without the keys reuses it exactly as before
    stamp = _stamp(settings(engine, style), _STAMP_CLIPS)
    refused_mark = ydir / "clips.refused"
    redo_refused = (refused_mark.exists() and _fast("REFUSED_REDO")
                    and bool(_env("YTDLP_PROXY") or _env("YTDLP_PROXIES") or _env("YTDLP_PROXY_FALLBACK")))
    if redo_refused:
        # 10-13: a run whose downloads YouTube refused kept 35 clips from the clip cache, and the next run took that
        # list as finished footage. With a proxy to reach YouTube now, the picks are cut again (the shot logs stay).
        _log(engine, "  the last run's footage came out short — YouTube refused its downloads; picking and cutting "
                     "again through the proxy (FRONTIER_FAST_REFUSED_REDO=0: keep it)")
    if manifest.exists() and not force and not redo_refused and _stamp_ok(ydir / "clips.stamp", stamp):
        rows = [r for r in json.loads(manifest.read_text(encoding="utf-8")) if Path(r["path"]).exists()]
        if rows:
            _log(engine, f"cached: {len(rows)} YouTube clips")
            try:
                supply_note(engine, job, rows, style)          # the director reads it (youtube/supply.json)
                short_warning(engine, job)
            except Exception:                                  # noqa: BLE001 - a note, never worth the clips
                pass
            return rows
    if not available():
        _log(engine, "YouTube footage: yt-dlp or a video-model key is missing — skipped")
        return []
    ydir.mkdir(parents=True, exist_ok=True)
    (ydir / "supply.json").unlink(missing_ok=True)       # the last run's supply: the director must not plan on it
    _YTDLP_ERR.clear()
    _YTDLP_REFUSED.clear()
    with _LOCK:
        _IA_WATCHING.pop(str(job), None)       # speed 10-24: the films this job's first Archive pass is watching
    if force:
        # speed 10-24 (review fix): "Redo everything" asks the Archive relevance gate again (a wrong verdict never
        # outlives a redo); the verdicts this run gives are kept for its own later passes
        with _IA_REL_LOCK:
            (ydir / IA_REL_FILE).unlink(missing_ok=True)
    cfg = settings(engine, style)
    xp = express(job)                           # footage express (10-21): the Express option of this render
    if xp:
        cfg = express_cfg(cfg)
        _log(engine, f"  footage EXPRESS: {EXPRESS_SHARE:.0%} of the searches and videos watched, "
                     f"{cfg['candidates']} candidate(s) a search, no second watching round, no top-up, at most 2 "
                     f"stand-ins a rejected clip — short stretches get photos / maps / headlines")
        _event("footage_express", job, share=EXPRESS_SHARE, candidates=cfg["candidates"])
    _PREFER.update(watcher=cfg["watcher"], kinds=cfg["kinds"], text_ok=cfg["text_ok"], no_drawn=cfg["no_drawn"])
    if is_v2(cfg):
        mh_ = cfg["min_height"] or {}
        _log(engine, f"  footage quality: policy {cfg.get('policy') or '-'}, floor {mh_.get('modern', 0)}p modern / "
                     f"{mh_.get('archive', 0)}p archive, strict text {'on' if cfg['strict_text'] else 'off'}"
                     + (", own brief" if cfg["brief"] else "") + (", official: " + ", ".join(cfg["official_extra"][:4])
                                                                  if cfg["official_extra"] else ""))
    with _Step("footage.needs", job):           # (10-21: the steps between the timed ones are timed too)
        needs = [x for x in plan_needs(engine, script, job, title, force,
                                       float((getattr(engine, "STYLE_WPM", {}) or {}).get(style) or 0), style)
                 if x.get("q")]
    if not needs:
        return []
    t0 = time.time()
    _set_job(job)                               # the watcher's and the searches' waits land in this job's _events.jsonl
    door0_ = _door_since({})                    # yt-dlp runs (door waits included) before this job's footage
    cut0_ = _cut_t_since({})                    # F-P14: the cut path's phases before this job's footage
    mem0_ = memory_since({})                    # F5 / N10: what the machine's footage memory saves this job
    # literal footage: needs are sentence beats with 2-4 searches each — every beat's first search before any second,
    # within a budget that grows with the film (literal_budget)
    lit = cfg.get("literal", "off") != "off" and is_literal(needs)
    # F5: a language version of this story finished earlier — its shot logs, its used moments and (literal footage)
    # its picks for every beat whose sentence aligns; those beats are not searched, watched or picked again here
    story = story_open(engine, job, title, script, needs, stamp, lit)
    reused = (story or {}).get("picks") or {}
    rest = [x for x in needs if x["w"] not in reused] if reused else needs
    lit_budget = literal_budget(cfg, _runtime(needs) if not reused else
                                sum(float(x.get("dur") or 0) for x in rest)) if lit else {}
    if lit and xp:                              # footage express: a share of the searches and of the videos watched
        lit_budget = dict(lit_budget, searches=max(10, int(lit_budget["searches"] * EXPRESS_SHARE)),
                          videos=max(12, int(lit_budget["videos"] * EXPRESS_SHARE)), k=min(int(lit_budget["k"]), 2))
    if lit:
        queries = literal_queries(rest, lit_budget)
        _log(engine, f"  literal footage ({cfg['literal']}): {len(rest)} sentence beats, {len(queries)} searches, "
                     f"up to {lit_budget['videos']} videos watched"
                     + (f" ({len(reused)} more beats reuse the story's other version)" if reused else ""))
    else:
        queries = sorted({q for x in needs for q in (x["q"], (x.get("q2") or "") if cfg["second_search"] else "") if q})
    year = _story_year(script) if cfg.get("period_first") else 0
    if year:                                    # R9: archival searches first ("... 1986 archival footage", AP Archive)
        for x in needs:
            x["qs"] = _period_queries(x.get("qs") or [x.get("q")], year)
            x["q"] = x["qs"][0] if x["qs"] else x.get("q")
            x["q2"] = x["qs"][1] if len(x["qs"]) > 1 and cfg["second_search"] else ""
        if lit:
            queries = literal_queries(rest, lit_budget)
        else:
            queries = sorted({q for x in needs for q in (x["q"], (x.get("q2") or "") if cfg["second_search"] else "")
                              if q})
        _log(engine, f"  footage (XEDIT R9): a {year} story — archival searches first, dramatisations and today's "
                     f"footage left out by their titles")
    w0_ = dict(_WCOUNT)                         # Frontier 6 speed: what Wagami answers for this job (wagami_note)
    if _wagami() is not None:
        # (10-21: the key's own calls-at-once cap read before the first search, not at the first clip — Robin's key of
        # 2 was asked 4 at once and kept the other two waiting on the server, then 429; GET /v1/limits is free)
        try:
            _wagami().caps()
        except Exception:                                      # noqa: BLE001 - the defaults stand
            pass
    if "youtube" not in cfg["sources"]:
        # look.youtube.sources without "youtube" (GTA 6 LIVE, the boss 2026-11-22: "all GTA footage goes through the
        # API itself"): nobody's uploads are searched or watched — the footage is only what the listed sources give
        # (gta6api: Rockstar's films and the API's stream/post clips, cut from the links the API names)
        _log(engine, f"  footage: YouTube search off for this channel — only {', '.join(cfg['sources']) or 'nothing'}")
        queries = []
    with _Step("footage.search", job), ThreadPoolExecutor(max_workers=_search_workers()) as ex:
        prog_s = Progress(engine, "YouTube: searched", len(queries))
        found = dict(zip(queries, ex.map(lambda q_: prog_s.tick(search(q_, official=cfg["official_extra"])), queries)))
    if cfg.get("skip_words"):
        # the channel's own kinds of video never watched (look.youtube.skip_words): collector reviews, unboxings,
        # reenactors — judged by title and channel before a watcher is paid for them
        skip_re = re.compile("|".join(rf"\b{re.escape(w)}" for w in cfg["skip_words"]), re.I)
        dropped = {v["id"] for rows_ in found.values() for v in rows_ if skip_re.search(v["title"] + " | " + v["channel"])}
        found = {q_: [v for v in rows_ if v["id"] not in dropped] for q_, rows_ in found.items()}
        if dropped:
            _log(engine, f"  {len(dropped)} video(s) left out by the channel's skip words (reviews, collectors, reenactors…)")
    if year:
        said = (script or "").lower()
        n0 = sum(len(v) for v in found.values())
        found = {q: [v for v in rows if not _not_period(v, said)] for q, rows in found.items()}
        _log(engine, f"  footage (XEDIT R9): {n0 - sum(len(v) for v in found.values())} of {n0} search results left out "
                     f"(series / film / trailer / re-enactment / urbex / drone / tour titles)")
    if lit:
        literal_candidates(rest, found, lit_budget)
        for x in needs:
            if x["w"] in reused:                # its videos: the ones its reused picks come from (in the catalog)
                x["videos"], x["spare"] = list(dict.fromkeys(p_[0] for p_ in reused[x["w"]])), []
    for x in ([] if lit else needs):
        # the best videos of both searches taken in turn (q #1, q2 #1, q #2, q2 #2 …): each search's top results carry
        # its stretch, its fourth-best almost never does — and every video watched is a free-tier Gemini request
        a = [v["id"] for v in found.get(x["q"], [])[:cfg["candidates"]]]
        b = [v["id"] for v in found.get(x.get("q2") or "", [])[:cfg["candidates"]]] if cfg["second_search"] else []
        mixed = list(dict.fromkeys([v for pair in zip(a, b) for v in pair] + a[len(b):] + b[len(a):]))
        # every candidate is watched up front (YT_FIRST_ROUND=0). A first round of candidates+1 with the rest kept as
        # spares for stretches that log too little saved a third of the watching, but in a 3.5-minute test it left
        # two of eight stretches without footage (19 clips instead of 26) — quality first until that is tuned.
        cap = int(os.environ.get("YT_FIRST_ROUND") or 0) or len(mixed)
        x["videos"], x["spare"] = mixed[:cap], mixed[cap:]
    info = {v["id"]: v for rows in found.values() for v in rows}
    for v_, i_ in ((story or {}).get("info") or {}).items():
        info.setdefault(v_, dict(i_))
    vids = list(dict.fromkeys(v for x in needs for v in x["videos"] + x.get("spare", [])))
    # a blurry 240p upload is not worth watching: every candidate's sharpest picture, from its info file (read
    # once — the captions and the cutting use the same file), and anything under 480 lines is left out wherever
    # a sharper video was found for the same stretch
    # (F4, YOUTUBE_API_KEY: what the YouTube Data API calls "hd" is not probed — hd_by_api)
    # (F5: a reused pick's video was cut by the story's other version — it is probed only if it is cut again)
    # (Frontier 6 speed, FRONTIER_FAST_WAGAMI: the heights Wagami reads — 50 videos a call — are not probed at all)
    with _Step("footage.meta", job):            # (10-21: the heights read before any probe, timed on their own)
        wh_ = wagami_heights([v for v in vids if v not in ((story or {}).get("info") or {})], cfg, engine)
        hd_ = hd_by_api([v for v in vids if v not in ((story or {}).get("info") or {}) and v not in wh_], ydir, cfg,
                        engine, info=info)
    with _Step("footage.height_probe", job), ThreadPoolExecutor(max_workers=_pool(8)) as ex:
        # (a title with its own floor judges by YouTube's quality label: a 1920x804 film is a 1080p video)
        lab_ = bool(cfg["min_height"])
        probe_ = [v for v in vids if v not in hd_ and v not in wh_ and v not in ((story or {}).get("info") or {})]
        for vid, hgt in zip(probe_, ex.map(lambda v: _height(v, ydir, label=lab_), probe_)):
            info[vid]["height"] = hgt
        for vid, hgt in hd_.items():
            info[vid].update(height=hgt, hd_api=True, **({"hd_thumb": True} if vid in _THUMB_ONLY else {}))
        for vid, hgt in wh_.items():
            info[vid].update(height=hgt, wagami_h=True)
    # a title with its own floor (look.youtube.min_height): a video whose sharpest picture is under the lowest floor
    # any of its shots could pass is out wherever it was found, and — as without a floor — a video under 480 lines
    # only where the stretch found nothing sharper (no "best of the blurry" fallback under the floor); an unknown
    # height is judged on the downloaded clip
    lo = min(cfg["min_height"].values()) if cfg["min_height"] else 0
    for x in needs:
        if lo:
            hd = lambda v, f: not info[v].get("height") or info[v]["height"] >= f
            x["videos"] = [v for v in x["videos"] if hd(v, max(lo, 480))] or [v for v in x["videos"] if hd(v, lo)]
            x["spare"] = ([v for v in x.get("spare", []) if hd(v, max(lo, 480))]
                          or [v for v in x.get("spare", []) if hd(v, lo)])
            continue
        sharp = [v for v in x["videos"] if info[v].get("height", 0) >= 480 or not info[v].get("height")]
        x["videos"] = sharp or sorted(x["videos"], key=lambda v: -info[v].get("height", 0))[:1]
        x["spare"] = [v for v in x.get("spare", []) if info[v].get("height", 0) >= 480 or not info[v].get("height")]
    blurry = [v for v in vids if not any(v in x["videos"] or v in x.get("spare", []) for x in needs)]
    if blurry:
        _log(engine, f"  {len(blurry)} low-resolution video(s) left out (under {max(lo, 480)} lines)")
    vids = list(dict.fromkeys(v for x in needs for v in x["videos"]))
    _log(engine, f"YouTube: {len(queries)} searches — {analyst(cfg['watcher'])} is watching {len(vids)} videos...")

    # where to watch: a short video whole, a long one where its own words touch the story (plan_focus)
    # (F5: a reused pick's video is in the catalog already — its log is read, never watched: no focus plan)
    with _Step("footage.focus", job):
        focus = plan_focus(engine, title, needs, [info[v] for v in vids if v in info
                                                  and v not in ((story or {}).get("info") or {})], ydir)
    if not can_focus():
        focus = {v: (None if s else s) for v, s in focus.items()}
    whole = [v for v in vids if focus.get(v) is None]
    parts = {v: s for v, s in focus.items() if s}
    skipped = [v for v, s in focus.items() if s == []]
    long_min = sum(float(info[v].get("duration") or 0) for v in list(parts) + skipped) / 60
    part_min = sum(b - a for s in parts.values() for a, b in s) / 60
    if parts or skipped:
        _log(engine, f"  focus: {len(whole)} watched whole, {len(parts)} long ones only where they talk about the story "
                     f"({part_min:.0f} of {long_min:.0f} min), {len(skipped)} off-topic skipped")
    whole_min = sum(float(info[v].get("duration") or 0) for v in whole if v in info) / 60
    _log(engine, f"  watch budget: {len(whole) + len(parts)} video(s), about {whole_min + part_min:.0f} min of video "
                 f"for the watcher ({len(needs)} stretches)")

    def watch(vid):
        if focus.get(vid) == []:
            return vid, {}
        try:
            return vid, shots(vid, ydir, focus.get(vid), cfg=cfg)
        except Exception as e:                                 # noqa: BLE001 - one video is never worth the rest
            _log(engine, f"  {vid}: not watched — {str(e)[:120]}")
            return vid, {}

    first = list(dict.fromkeys(v for x in needs for v in x["videos"]))
    # a video game's footage belongs in a video about games — a "simulated World Cup final" from a football
    # game must never stand in for the real match
    about_games = bool(_GAME.search(f"{title} {script[:3000]}")) or bool(re.search(r"\b(game|gaming|gamer)s?\b", title, re.I))

    def usable_of(vid):
        """A watched video's usable shots for this film: usable()'s rules, games only in a film about games, and
        never a moment another video used (the registry as read after the watch)."""
        return [s for s in usable(logs.get(vid) or {}, f"{info[vid].get('title', '')} {info[vid].get('channel', '')}",
                                  channel=info[vid].get("channel", ""), vid=vid, cfg=cfg,
                                  height=int(info[vid].get("height") or 0))
                if about_games or s["kind"] != "game"
                if not _overlaps(used.get(vid, []), s["start"], s["end"], job.name)]

    # footage express (10-21, FRONTIER_FAST_ARCHIVE_EARLY): the Internet Archive's films are looked for and watched
    # beside the watch-more round below instead of after it (on the PL film of 10-17 the two and the namesake check
    # took 6.2 min one after the other); they are handed to the stretches once both are done (_archive_assign).
    # Speed 10-23 (FRONTIER_FAST_ARCHIVE_BESIDE_WATCH, on by default): started before the YouTube watch itself —
    # _archive_films reads nothing the watch makes (the stretches, the ids already found, the registry, the title), and
    # on Concorde 10-22 its 100 s sat between the watch and the namesake check. The films it brings are the same ones;
    # their shots are held to the registry once more as read after the watch, so the result is the old one exactly.
    ia_t, ia_box = None, {}

    def start_ia(used):
        nonlocal ia_t
        seen_ = {str(v) for v in info}

        def _ia_early():
            try:
                with _Step("footage.archive_first", job):
                    ia_box["got"] = _archive_films(engine, rest, seen_, ydir, cfg, used, job, about_games)
            except Exception as e_:                            # noqa: BLE001 - the picks go on without the Archive
                ia_box["err"] = e_
        ia_t = threading.Thread(target=_ia_early, name="footage-archive-early", daemon=True)
        ia_t.start()

    if _fast("ARCHIVE_EARLY") and _fast("ARCHIVE_BESIDE_WATCH"):
        ia_box["beside"] = True
        start_ia(_used())
    with _Step("footage.watch", job):
        ex = ThreadPoolExecutor(max_workers=_watch_pool(cfg["watcher"]))
        try:
            prog_w = Progress(engine, "YouTube: watched", len(first))
            # (FRONTIER_WATCH_STRAGGLER_S: this watch's own straggler grace — FRONTIER_STRAGGLER_S, 90 s, unless set)
            logs = dict(_gather(engine, ex, lambda v_: prog_w.tick(watch(v_)), first, job=job,
                                grace=_watch_grace()))
        finally:
            ex.shutdown(wait=False)              # a straggler left behind finishes on its own
    used = _used()
    for vid in first:
        info[vid]["usable"] = usable_of(vid)
    if ia_t is None and _fast("ARCHIVE_EARLY"):
        start_ia(used)
    # a second round only where it is needed: a stretch whose first videos logged fewer than SPARE_MIN usable shots
    # watches its spare candidates too. Watching every candidate of every stretch up front spent a free Gemini tier
    # on stretches that already had plenty; watching fewer everywhere left half a test video's stretches empty.
    # (footage express: only a stretch whose videos logged nothing usable at all watches its spares)
    thin = [x for x in needs if x.get("spare") and
            sum(len(info.get(v, {}).get("usable") or []) for v in x["videos"]) < (1 if xp else 3 if lit else SPARE_MIN)]
    more = [v for v in dict.fromkeys(v for x in thin for v in x["spare"]) if v not in logs and v in info]
    if lit:
        # a beat is one sentence: a few usable shots of its own are enough, and the spares share one extra budget
        more = more[:max(4, int(0.3 * lit_budget["videos"]))]
    if more:
        focus2 = plan_focus(engine, title, thin, [info[v] for v in more], ydir)
        if not can_focus():
            focus2 = {v: (None if s_ else s_) for v, s_ in focus2.items()}
        focus.update(focus2)
        _log(engine, f"  {len(thin)} stretch(es) found little — watching {len(more)} more video(s)")
        ex = ThreadPoolExecutor(max_workers=_watch_pool(cfg["watcher"]))
        try:
            with _Step("footage.watch_more", job):
                prog_m = Progress(engine, "YouTube: watched more", len(more))
                logs.update(dict(_gather(engine, ex, lambda v_: prog_m.tick(watch(v_)), more, job=job,
                                         grace=_watch_grace())))
        finally:
            ex.shutdown(wait=False)
        for vid in more:
            info[vid]["usable"] = usable_of(vid)
        for x in thin:
            x["videos"] = list(dict.fromkeys(x["videos"] + [v for v in x["spare"] if v in logs]))
    order_ = list(dict.fromkeys(vids + more))
    vids = [v for v in order_ if v in logs]
    n_yt = len(vids)
    n_ok = sum(len(info[v].get("usable") or []) for v in vids)
    # the Internet Archive before the choosing, not only after it: its films are free to fetch and free to
    # watch, and they hold the real era YouTube cannot show
    # speed 10-24: the Archive's late films (FRONTIER_ARCHIVE_JOIN_S, FRONTIER_FAST_ARCHIVE_BESIDE_CUTS) — "late": the
    # first pass is still at work after the picks went on; "second": the second pass's watch (beside the cuts) is in
    ia_state = {"late": False, "second": False, "unpicked": [], "ready2": False, "lost": set()}
    ia_needs = rest                              # (the stretches the Archive serves; `rest` names the cuts' jobs later)

    def ia_first_hold(late: bool = False) -> None:
        """The first Archive pass's films (ia_box["got"]) made ready for _archive_assign: each shot held to the registry
        as it reads now (searched before the watch, or `late`: read once more — a moment another video took meanwhile
        is out too). `late` (after the picks): a film the catalogue has meanwhile is not added twice, and the namesake
        check the picks' films had is asked for these."""
        if ia_box.get("err") is not None:
            _log(engine, f"  Internet Archive skipped — {type(ia_box['err']).__name__}: {str(ia_box['err'])[:120]}")
        got_ = ia_box.get("got") or []
        if (ia_box.get("beside") or late) and got_:
            # (searched before the watch: every shot held to the registry as it reads now, as the old order held it)
            reg_ = _used() if late else used
            held = []
            for c, shots_ in got_:
                if late and c["id"] in info and "page" in info[c["id"]]:
                    continue                     # (a bare catalogue entry of it is filled in place: _archive_assign)
                shots_ = [s for s in shots_ if not _overlaps(reg_.get(c["id"], []), s["start"], s["end"], job.name)]
                if shots_:
                    held.append((c, shots_))
            got_ = held
            if late and got_:
                alike_l = namesakes(engine, title, script, [{"id": c["id"], "title": c.get("_title") or c.get("title"),
                                                             "channel": "Internet Archive", "summary": ""}
                                                            for c, _s in got_])
                for v_ in alike_l:
                    if isinstance(info.get(v_), dict):
                        info[v_]["usable"] = []  # (its bare catalogue entry, if the scan made one, is out too)
                got_ = [(c, s_) for c, s_ in got_ if c["id"] not in alike_l]
            ia_box["got"] = got_

    if ia_t is not None:
        cap_ = _archive_join_cap()
        t_join = time.time()
        ia_t.join(cap_)                          # (None: until it ends, as before)
        _record("footage.archive_wait", t_join, job)
        if ia_t.is_alive():
            ia_state["late"] = True
            n_ia = len(_IA_WATCHING.get(str(job)) or ())
            _log(engine, f"  Internet Archive: still at work {cap_:.0f} s after the YouTube watch"
                         + (f" ({n_ia} film(s) being watched)" if n_ia else " (still searching)")
                         + " — the picks go on without it; its films join the stretches before the second Archive "
                           "pass or at the judge / top-up (FRONTIER_ARCHIVE_JOIN_S unset: wait for it)")
            _event("archive_join_cap", job, cap_s=cap_, films=n_ia)
        else:
            ia_first_hold()
            vids += _archive_assign(engine, rest, info, ia_box.get("got") or [])
    else:
        with _Step("footage.archive_first", job):
            vids += _archive_into(engine, rest, info, ydir, cfg, used, job, about_games)
    if "gta6api" in cfg["sources"]:
        # GTA 6 LIVE: the official films and the stream clips from Frontier's GTA 6 API, already logged (gta6api.py)
        try:
            import gta6api
            with _Step("footage.gta6api", job):
                vids += [v for v in gta6api.into(engine, needs, info, ydir, cfg, job) if v not in vids]
        except Exception as e:                                 # noqa: BLE001 - the YouTube footage stands alone
            _log(engine, f"  GTA 6 API: footage not added — {type(e).__name__}: {str(e)[:140]}")
    ia_ids = vids[n_yt:]
    # speed 10-23 (FRONTIER_FAST_LATE_LOGS, on by default): a straggler the watch went on without (_gather) whose shot
    # log has landed in the catalogue meanwhile is read now, before the namesake check and the picks, with the same
    # rules — on 10-22 one of the two stragglers landed 20 s after the grace and was never used, though paid for (the
    # wide pass skips any id already found). One that lands later still waits for the next video, as before.
    if _fast("LATE_LOGS"):
        late_ = []
        for vid in [v for v in order_ if v not in logs and focus.get(v) != [] and v in info]:
            try:
                log_ = json.loads((ydir / "catalog" / f"{_safe(vid)}.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue                         # not landed yet (or half written): the next video reads it
            if isinstance(log_, dict) and log_.get("shots"):
                logs[vid] = log_
                info[vid]["usable"] = usable_of(vid)
                late_.append(vid)
        if late_:
            for x in thin:
                x["videos"] = list(dict.fromkeys(x["videos"] + [v for v in x["spare"] if v in late_]))
            vids = [v for v in order_ if v in logs] + ia_ids
            _log(engine, f"  {len(late_)} late shot log(s) read after all ({', '.join(late_[:3])}) — "
                         f"{sum(len(info[v]['usable']) for v in late_)} usable shot(s) (FRONTIER_FAST_LATE_LOGS=0: not)")
            _event("late_logs", job, n=len(late_), items=late_[:5])
    # a video about a namesake (the Iceman interview in a film about the colonel Kukliński) is out as a whole
    with _Step("footage.namesakes", job):
        alike_ = namesakes(engine, title, script, [dict(info[v], summary=(logs.get(v) or {}).get("video", ""))
                                                   for v in vids if info.get(v, {}).get("usable")])
    for v in alike_:
        info[v]["usable"] = []
    n_ok = sum(len(info[v]["usable"]) for v in vids)
    _log(engine, f"  {n_ok} usable shots logged in {time.time() - t0:.0f}s — Claude is choosing...")
    try:
        # scarcity, said early: what the logged shots could give at most against what the footage slots want
        want_ = want_seconds(engine, style, _runtime(needs), job)
        could_ = sum(min(CLIP_MAX_S, max(0.0, float(s_["end"]) - float(s_["start"])))
                     for v in vids for s_ in (info.get(v, {}).get("usable") or []))
        if want_ and could_ < 1.5 * want_:
            _log(engine, f"  ⚠ footage may run short: the usable shots hold at most {could_:.0f} s for about "
                         f"{want_:.0f} s of footage slots ({len([v for v in vids if info.get(v, {}).get('usable')])} "
                         f"videos) — expect holds and more scenes, never a repeat")
    except (TypeError, ValueError, KeyError):
        pass

    # Claude chooses in batches of four windows, each batch seeing the videos found for its windows (literal: up to ten
    # sentence beats, about a minute of narration)
    batches = literal_batches(rest) if lit else [needs[i:i + 4] for i in range(0, len(needs), 4)]

    # how often the channel cuts (style pacing.cut_s): a gaming edit every two or three seconds, a documentary every four
    cut_s = float(((getattr(engine, "STYLE_INFO", {}) or {}).get(style, {}).get("pacing") or {}).get("cut_s") or 4.0)
    notes = {}                       # literal: (video, start, end) -> {"match", "why"} of each pick, for clips.json

    def pick(batch, videos, catalog=None):
        if lit:
            # literal footage: every pick call's choices read once more, strictly, before anything is downloaded
            # (`catalog`, token diet: the wide / top-up pass's film catalogue — picks_pass)
            kw_ = {"catalog": catalog} if catalog is not None else {}
            return verify_literal(engine, title, _pick_literal(engine, title, batch, videos, cut_s, cfg, notes, **kw_),
                                  videos, notes, cfg)
        return _pick(engine, title, batch, videos, cut_s, cfg)

    def choose(batch):
        bv = list(dict.fromkeys(v for x in batch for v in x["videos"] if info.get(v, {}).get("usable")))
        with _named(engine, "pick"):                           # token diet: the kind of call
            return pick(batch, [info[v] for v in bv])

    with _Step("footage.pick", job), ThreadPoolExecutor(max_workers=_pick_workers()) as ex:      # (Frontier 6 speed, Q4: 6 at once)
        chosen = [p for part in ex.map(choose, batches) for p in part]
    if reused:
        # F5: the story source's picks for the aligned beats (first: they keep their moments), judged again below
        chosen = story_chosen(story, needs, info, notes) + chosen

    per_w, metas = {}, {}
    started = set()                  # (video, start, end) of every cut begun
    v2 = is_v2(cfg)

    def kind_of(vid, s, e):
        """The logged kind of a chosen shot (archive / news / modern ...): it picks the resolution floor (old TV news,
        dated before 2005, is judged as archive — usable() marked it era "old")."""
        return next(("archive" if u.get("era") == "old" else u["kind"]
                     for u in (info.get(vid) or {}).get("usable") or [] if u["start"] == s and u["end"] == e), "")

    def number(item):
        """A pick's clip number in its stretch (yt_<w>_<j>.mp4, the window's order)."""
        k = per_w.setdefault(item[0]["w"], [0])
        with _LOCK:
            j = k[0]
            k[0] += 1
        return j

    def cut(item, j=None):
        need, vid, s, e, text, _line = item
        started.add((vid, float(s), float(e)))
        if j is None:
            j = number(item)
        dest = ydir / f"yt_{need['w']:03d}_{j}.mp4"
        # a game trailer cuts every second or two by design: its shots are used as short as they come
        quick = bool(_GAME.search(f"{info.get(vid, {}).get('title', '')}")) and bool(
            re.search(r"\b(trailer|reveal|extended look|teaser)\b", info.get(vid, {}).get("title", ""), re.I))
        meta = {}
        if (info.get(vid) or {}).get("hd_thumb"):
            # F4: called HD by its thumbnail only (right ~95 % of the time) — its real height, from the info file the
            # cut reads anyway, must clear the 480-line rule and this shot's floor before anything is cut
            ok_, h_, need_ = thumb_height_ok(vid, ydir, cfg, kind_of(vid, s, e))
            if not ok_:
                _log(engine, f"  {vid}: {h_} lines, under the {need_}p this shot needs (its thumbnail said HD)"
                             f" — not cut")
                metas[str(dest)] = {"why": f"source {h_}p (its thumbnail said HD)", "vid": vid, "w": need["w"]}
                return item, dest, j, 0.0
        t_cut = time.time()
        try:
            # (a strict title's "small" carries its logged corner — usable() saw to that — except an old log's "small"
            # under flagless_small, which is cut as before (pushed in like a logo shot); a caption along the bottom
            # logged "small" is then caught by the text-band check over the whole picture, which ends the window
            # above it, so it is never shown as a half-cut sliver)
            got = cut_clip(vid, s, e, dest, ydir, logo=str(text).startswith("small"), min_s=1.4 if quick else cfg.get("clip_min_s", CLIP_MIN_S),
                           corner=str(text).partition("@")[2], cfg=cfg if v2 else None, kind=kind_of(vid, s, e),
                           meta=meta)
        except Exception as ex_:                               # noqa: BLE001
            _log(engine, f"  {vid} {_mmss(s)}: not cut — {str(ex_)[:100]}")
            got = 0.0
        _cut_t("cut_worker", t_cut)
        metas[str(dest)] = dict(meta, vid=vid, w=need["w"])
        if got > 0 and _fast("LOOKS_AT_CUT"):
            look_at_cut(dest, round(got, 2))        # F-P9: diversify's look signature, made here in the worker
        return item, dest, j, got

    rows, sigs, cnt = [], [], {"short": 0, "same": 0}
    sig_of = {}                      # a kept clip's path -> its picture signature (CUT_EARLY drops it again)
    # footage express (10-21, FRONTIER_FAST_JUDGE_STREAM): the judge's first look while the clips are being cut
    # (footjudge.Prejudge; judge_new takes its verdicts) — the PL film of 10-17 spent 6.4 min on it after the last cut
    pre = None
    if _fast("JUDGE_STREAM") and _env("FOOTJUDGE").lower() not in ("0", "false", "no", "off"):
        try:
            import footjudge
            pre = footjudge.Prejudge(engine, job, needs, info, cfg, title, fresh=force)
        except Exception as e:                                 # noqa: BLE001 - judged after the cuts, as before
            _log(engine, f"  footjudge: no judging while cutting — {type(e).__name__}: {str(e)[:100]}")
            pre = None

    def take(batch):
        if _fast("CUT_POOL") and batch:
            # F3: more threads than yt-dlp slots, so the slots never wait on local ffmpeg; the clips are numbered in
            # pick order before any thread starts (with more threads the race for a number would reorder a window)
            _log(engine, f"  cutting {len(batch)} shot(s): {cut_workers()} workers, {cut_doors()} yt-dlp slot(s), "
                         f"{post_slots()} local ffmpeg slot(s) at nice 10")
        with ThreadPoolExecutor(max_workers=cut_workers()) as ex:
            res_ = (ex.map(cut, batch, [number(it) for it in batch]) if _fast("CUT_POOL")
                    else ex.map(cut, batch))
            prog_c = Progress(engine, "YouTube: cut", len(batch))
            for (need, vid, s, e, _text, line), dest, j, got in res_:
                prog_c.tick()
                t_sp = time.time()
                sig = _signature(dest, got) if got > 0 else None
                # the same photograph shown twice in a source video is still the same picture
                if got <= 0 or (sig is not None and any(_same_picture(sig, o, (cfg or {}).get("same_limit", 0.8)) for o in sigs)):
                    cnt["short"] += got <= 0
                    cnt["same"] += got > 0
                    if got > 0 and sig is not None and _env("FRONTIER_SAMEPIC_LOG") in ("1", "true", "yes", "on"):
                        samepic_note(ydir, dest, (vid, s, e, need["w"]), sig, sigs, sig_of, rows)
                    dest.unlink(missing_ok=True)
                    _cut_t("samepic_check", t_sp)
                    continue
                _cut_t("samepic_check", t_sp)
                if sig is not None:
                    sigs.append(sig)
                    sig_of[str(dest)] = sig
                m = metas.get(str(dest)) or {}
                rows.append({"path": str(dest), "w": need["w"], "t": need["t"], "order": j, "dur": round(got, 2),
                             "video": vid, "start": s, "end": e, "need": need["need"], "line": line,
                             # the source, for a style that credits borrowed footage on screen (look.credits)
                             "title": str((info.get(vid) or {}).get("title") or "")[:160],
                             "channel": str((info.get(vid) or {}).get("channel") or "")[:80],
                             # source lines that fill the 1080 frame after every crop (fx: quality rescue < 720) —
                             # GEOMETRIC (an upscaled-SD 1080p re-upload counts 1080: fx takes min with its detail
                             # measure); only a title with the quality keys writes them, old jobs' rows stay as they were
                             **({"eff_h": int(m["eff_h"]), "src_h": int(m.get("src_h") or 0)}
                                if v2 and m.get("eff_h") else {}),
                             # literal footage: the sentence's subject and why this shot shows it (the timeline keeps a
                             # shot under the words about its subject; the audits read the match)
                             **({"subject": need.get("subject", ""), "mode": need.get("mode", ""),
                                 "match": (notes.get((vid, s, e)) or {}).get("match", ""),
                                 "verified": (notes.get((vid, s, e)) or {}).get("verified", ""),
                                 "why": (notes.get((vid, s, e)) or {}).get("why", "")} if lit else {})})
                if pre is not None:
                    pre.add(rows[-1])            # (a no-op once the judge has begun: the top-up judges its own)

    def moments(picks: list, spans: dict) -> list:
        """The picks to cut: one moment is never cut twice, even when two batches chose it (`spans`, {video: [(s, e)]},
        grows with every moment kept)."""
        out = []
        for need, vid, s, e, text, line in picks:
            if _overlaps(spans.get(vid, []), s, e):
                continue
            spans.setdefault(vid, []).append((s, e))
            out.append((need, vid, s, e, text, line))
        return out

    def take_timed(batch, step, err=None):
        with _Step(step, job):
            if err is None:
                take(batch)
                return
            try:
                take(batch)
            except BaseException as e_:                         # noqa: BLE001 - raised again where the cuts are joined
                err.append(e_)

    # Frontier 6 speed (10-16, FRONTIER_FAST_CUT_EARLY): the first picks are cut while the Internet Archive and the wide
    # pass still look for the stretches nothing was found for — measured 10-16 on a 22-min film, the wide pass alone
    # held every cut back 11 min, and long films leave 90-157 stretches to it. The wide picks are cut after; an early
    # clip the final variety lets go (its source over its share) is deleted again. 0: every cut after the wide pass.
    early, early_t, early_err = [], None, []
    left_over = _EARLY_CUTS.pop(str(ydir), None)
    if left_over is not None and left_over.is_alive():
        left_over.join()                     # an earlier run of this job that failed while its first cuts ran: they end first
    served_early = {need["w"] for need, *_ in chosen}
    if _fast("CUT_EARLY") and chosen and any(x["w"] not in served_early for x in needs):
        early = moments(literal_variety(engine, chosen, info, _runtime(needs), notes, say=False) if lit else list(chosen), {})
        if early:
            _log(engine, f"  cutting the first {len(early)} pick(s) while the empty stretches are looked for")
            early_t = threading.Thread(target=take_timed, args=(early, "footage.cut_early", early_err),
                                       name="footage-cut-early", daemon=True)
            _EARLY_CUTS[str(ydir)] = early_t
            early_t.start()

    # speed 10-24 (FRONTIER_ARCHIVE_JOIN_S): a first Archive pass the picks went on without, ended meanwhile — its films
    # join the catalogue and the stretches now, so the wide pass and the second Archive pass read them
    if ia_state["late"] and not ia_t.is_alive():
        ia_state["late"] = False
        ia_first_hold(late=True)
        vids += _archive_assign(engine, ia_needs, info, ia_box.get("got") or [])
    # A stretch whose own search found nothing usable would fall back on graphics, while videos already
    # watched for other stretches sit there unused. Those stretches get a second pass over the whole
    # catalogue — the watched videos whose shots speak most about that stretch — which costs no watching
    # at all and keeps the edit from repeating a clip just to fill the hole.
    served = {need["w"] for need, *_ in chosen}
    empty = [x for x in needs if x["w"] not in served]
    pool = [info[v] for v in vids if info.get(v, {}).get("usable")]
    # videos watched for an earlier cut of this job are in the catalogue even when today's search no longer
    # returns them (YouTube's results drift from day to day) — their shot logs are paid for, so they join the
    # pool too, with only what the log itself says about them
    if empty:
        with _LOCK:
            # speed 10-24 (review fix, FRONTIER_ARCHIVE_JOIN_S): a film the first Archive pass is still at work on (its
            # watched films' logs are in the catalogue while it waits for a straggler) comes in with its title, credit
            # and namesake check at the hand-over, never as a bare entry here (empty with every switch off)
            in_flight_ = set(_IA_WATCHING.get(str(job)) or ())
        for cat in sorted((ydir / "catalog").glob("*.json")):
            try:
                log_ = json.loads(cat.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            vid_ = str(log_.get("id") or cat.stem)
            if not log_.get("id") and log_.get("from") == "gta6api" and vid_.startswith("g6_"):
                vid_ = "g6:" + vid_[3:]                  # a GTA 6 API stream clip's own id (its file name has "_")
            if vid_ in info or vid_ in in_flight_:
                continue
            rows_ = [s for s in usable(log_, vid=vid_, cfg=cfg)
                     if about_games or s["kind"] != "game"
                     if not _overlaps(used.get(vid_, []), s["start"], s["end"], job.name)]
            if rows_:
                info[vid_] = {"id": vid_, "title": "", "channel": "Internet Archive" if vid_.startswith("ia:") else "",
                              "usable": rows_}
                pool.append(info[vid_])
    # the Internet Archive: government films, newsreels and other free-licence footage YouTube does not have.
    # It costs nothing to fetch, so it is asked for exactly the stretches nothing else could show.
    # (speed 10-24: the search and its relevance gate in _archive_second_asks, the watch in _archive_second_watch)
    ia2_t, ia2_box, ia2_wait = None, {}, set()
    if empty and "archive" in cfg["sources"] and cfg["archive_watch"] > 0:
        seen2_ = {str(v) for v in info}
        with _LOCK:                              # (a film the first pass is still watching: FRONTIER_ARCHIVE_JOIN_S)
            seen2_ |= set(_IA_WATCHING.get(str(job)) or ())
        want_ia = _archive_second_asks(engine, empty, needs, seen2_, ydir, cfg, job, lit, title)
        if want_ia and _fast("ARCHIVE_BESIDE_CUTS"):
            # speed 10-24 (FRONTIER_FAST_ARCHIVE_BESIDE_CUTS, on): the films are watched beside the wide pass and the
            # cuts — 10-24 the watch held every cut after the first picks 594 s. The empty stretches these films may
            # answer (_archive_waiting) are left out of the wide pass and pick at the judge / top-up from the same
            # catalogue WITH the films (archive_late), as the old order read them; every Archive shot is held to the
            # registry again and judged like every other clip. The download repick reads the films too (archive_in;
            # it waits for them when YouTube refuses this machine — review fix 10-24)
            ia2_wait = _archive_waiting(want_ia, empty)
            used2_ = used

            with _LOCK:                          # (in flight: a repick / top-up Archive search skips them)
                _IA_WATCHING.setdefault(str(job), set()).update(str(c["id"]) for c in want_ia)

            def _ia_second():
                try:
                    ia2_box["got"] = _archive_second_watch(engine, want_ia, ydir, cfg, used2_, job)
                except BaseException as e_:                    # noqa: BLE001 - the cuts go on without the Archive
                    ia2_box["err"] = e_
                finally:
                    with _LOCK:
                        _IA_WATCHING.get(str(job), set()).difference_update(str(c["id"]) for c in want_ia)
            ia2_t = threading.Thread(target=_ia_second, name="footage-archive-second", daemon=True)
            ia_state["second"] = True
            ia2_t.start()
            _log(engine, f"  Internet Archive: {len(want_ia)} film(s) watched beside the cuts — {len(ia2_wait)} empty "
                         f"stretch(es) they may answer pick after them (FRONTIER_FAST_ARCHIVE_BESIDE_CUTS=0: before the "
                         f"wide pass)")
            _event("archive_beside_cuts", job, films=len(want_ia), waiting=len(ia2_wait))
        else:
            for c, rows_, _told in _archive_second_watch(engine, want_ia, ydir, cfg, used, job):
                info[c["id"]] = {"id": c["id"], "title": c["title"], "channel": "Internet Archive",
                                 "height": int(c.get("height") or 0), "usable": rows_,
                                 "credit": c.get("credit"), "licence": c.get("licence"), "page": c.get("page")}
                pool.append(info[c["id"]])
            if want_ia:
                _log(engine, f"  Internet Archive: "
                             f"{sum(len(info[v]['usable']) for v in info if str(v).startswith('ia:'))} usable shot(s) added")
    bag = lambda s_: {w for w in re.findall(r"[a-z0-9]+", str(s_).lower()) if len(w) > 3}

    def wide_videos(batch):
        if lit and _ab("WIDE_VIDEOS"):
            # token diet (lossy): each empty beat's most relevant videos, every beat's best first, at most 12
            return [pool[i] for i in per_beat_videos(batch, list(range(len(pool))),
                                                     lambda i: [s_["shows"] for s_ in pool[i]["usable"]])]
        want = bag(" ".join(f"{x.get('text', '')} {x.get('need', '')} {x.get('q', '')} {x.get('q2', '')}"
                            + (f" {x.get('subject', '')} {' '.join(x.get('qs') or [])}" if lit else "")
                            for x in batch))
        rank = sorted(pool, key=lambda v: -sum(len(bag(s_["shows"]) & want) for s_ in v["usable"]))
        return rank[:(LITERAL_VIDEOS if lit else WIDE_VIDEOS)]

    empty_w = [x for x in empty if x["w"] not in ia2_wait]       # (the ones waiting for the Archive pick later)
    if empty_w and len(pool) > 1 and not _budget_ok(engine, "wide"):
        # token diet: this video's Claude budget is spent — the wide pass (an optional second chance) is left out; the
        # stretches that found nothing keep the director's photo / map / headline first (engine.budget_left wrote it down)
        _log(engine, f"  {len(empty_w)} stretch(es) found nothing of their own — the wide pick is left out: this video's "
                     f"Claude budget is spent (FRONTIER_CLAUDE_BUDGET_USD=0: no budget)")
    elif empty_w and len(pool) > 1:
        _log(engine, f"  {len(empty_w)} stretch(es) found nothing of their own — looking through all "
                     f"{len(pool)} watched video(s)...")
        wide = literal_batches(empty_w) if lit else [empty_w[i:i + 4] for i in range(0, len(empty_w), 4)]
        # (token diet: the pass's calls may share one film catalogue in the system prompt — picks_pass)
        with _Step("footage.wide", job):
            more = picks_pass(engine, [(b, wide_videos(b)) for b in wide], pick, "wide", lit, cfg)
        if more:
            _log(engine, f"  {len(more)} more shot(s) for {len({m[0]['w'] for m in more})} of those stretches")
        chosen += more

    def save_persons():
        """The person each beat is about (the editor's answer for beats planned without one), kept in needs.json for the
        judge, the director's photo and the audits."""
        who = {int(x.get("w") or 0): x["person"] for x in needs if x.get("person")}
        if who:
            try:
                saved = json.loads((ydir / "needs.json").read_text(encoding="utf-8"))
                if any(isinstance(n, dict) and n.get("beat") and not n.get("person") and int(n.get("w") or 0) in who
                       for n in saved):
                    for n in saved:
                        if isinstance(n, dict) and n.get("beat") and not n.get("person") and int(n.get("w") or 0) in who:
                            n["person"] = who[int(n.get("w") or 0)]
                    (ydir / "needs.json").write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
            except (OSError, TypeError, ValueError):
                pass

    if lit:
        # literal footage: one photograph, one camera move and a source's share counted over ALL pick calls (each saw only
        # its own beats); the person each beat is about (the editor's answer for beats planned without one) is kept in
        # needs.json for the judge, the director's photo and the audits
        chosen = literal_variety(engine, chosen, info, _runtime(needs), notes)
        save_persons()

    if early_t is not None:
        early_t.join()
        _EARLY_CUTS.pop(str(ydir), None)
        if early_err:
            raise early_err[0]
    # one moment is never cut twice, even when two batches chose it
    spans = {}
    jobs = moments(chosen, spans)
    if early_t is None:
        take_timed(jobs, "footage.cut")
    else:
        keep = {(vid, float(s), float(e)) for _n, vid, s, e, *_ in jobs}
        gone = [r for r in rows if (r["video"], float(r["start"]), float(r["end"])) not in keep]
        for r in gone:                         # the final variety let these early picks go (a source over its share)
            rows.remove(r)
            Path(r["path"]).unlink(missing_ok=True)
            s_ = sig_of.get(r["path"])
            if s_ is not None:                 # by identity: a signature is a numpy array ("in" / remove() compare
                for k_, o_ in enumerate(sigs):  # them element-wise -> "truth value of an array is ambiguous", which
                    if o_ is s_:               # ended Armáda's footage step 10-16: the video had NO footage)
                        del sigs[k_]
                        break
        for _n, vid, s, e, *_ in early:        # a moment cut and let go stays taken for the repicks below
            if (vid, float(s), float(e)) not in keep:
                spans.setdefault(vid, []).append((s, e))
        rest = [j for j in jobs if (j[1], float(j[2]), float(j[3])) not in started]
        if gone:
            _log(engine, f"  {len(gone)} early clip(s) let go by the final variety")
        take_timed(rest, "footage.cut")
    def archive_in(wait: bool) -> list:
        """speed 10-24: the Archive films that came after the picks — a first pass that outlived FRONTIER_ARCHIVE_JOIN_S,
        the second pass watched beside the cuts (FRONTIER_FAST_ARCHIVE_BESIDE_CUTS) — into the catalogue, the pool and
        every stretch they answer (each shot held to the registry as it reads now); their ids also wait in
        ia_state["unpicked"] for archive_late's picks. `wait`: a pass still at work is waited for; else only what has
        ended. The ids added."""
        added = []
        if ia_state["late"]:
            if wait:
                with _Step("footage.archive_late_wait", job):
                    ia_t.join()
            if not ia_t.is_alive():
                ia_state["late"] = False
                ia_first_hold(late=True)
                added += _archive_assign(engine, ia_needs, info, ia_box.get("got") or [])
        if ia_state["second"]:
            if wait:
                with _Step("footage.archive_late_wait", job):
                    ia2_t.join()
            if not ia2_t.is_alive():
                ia_state["second"], ia_state["ready2"] = False, True
                if ia2_box.get("err") is not None:
                    _log(engine, f"  Internet Archive (second pass) skipped — {type(ia2_box['err']).__name__}: "
                                 f"{str(ia2_box['err'])[:120]}")
                reg_ = _used()
                held = []
                for c, rows_, told in ia2_box.get("got") or []:
                    if c["id"] in info and "page" in info[c["id"]]:
                        continue
                    rows_ = [s for s in rows_ if not _overlaps(reg_.get(c["id"], []), s["start"], s["end"], job.name)]
                    if rows_:
                        held.append((dict(c, _title=(f"{told} — {c['title']}" if told else c["title"])[:160]), rows_))
                added += _archive_assign(engine, ia_needs, info, held)
        for v in added:
            iv = info.get(v) or {}
            if iv.get("usable") and not any(p_ is iv for p_ in pool):
                pool.append(iv)
        ia_state["unpicked"] += added
        return added

    def repick_all(asks_: list) -> list:
        """The repick calls [(batch, its videos)], their picks in batch order. Speed 10-23 (FRONTIER_FAST_REPICK_PAR,
        on by default): _pick_workers() at once, as footage.pick asks — no batch ever saw another's answer, and the
        overlap check runs on the whole list after (Concorde 10-22: 15 calls one after the other, 80 s). 0: one by one."""
        def one(a_):
            with _named(engine, "pick.repick"):        # token diet: the kind of call
                return pick(*a_)
        if not _fast("REPICK_PAR") or len(asks_) < 2:
            return [p_ for a_ in asks_ for p_ in one(a_)]
        with ThreadPoolExecutor(max_workers=_pick_workers()) as ex_r:
            return [p_ for part in ex_r.map(one, asks_) for p_ in part]

    # a title with its own floor or strict text: a stretch that lost every clip to them (a 360p download, a crop
    # too deep, a subtitle that would not crop away) is chosen once more from what is left of its videos
    t_rep = time.time()
    if v2 and (cfg["min_height"] or cfg["strict_text"]):
        served = {r["w"] for r in rows}
        hit = {m["w"] for m in metas.values() if m.get("why")}
        lost = [x for x in needs if x["w"] in hit and x["w"] not in served]
        if lost:
            # a video YouTube served under the floor is not asked again; nor is any moment already tried
            low = {m["vid"] for m in metas.values() if str(m.get("why", "")).startswith("source")}
            tried = {}
            for _n, vid, s, e, _t, _l in jobs:
                tried.setdefault(vid, []).append((s, e))
            asks_ = []
            for i in range(0, len(lost), 4):
                batch = lost[i:i + 4]
                ws = {x["w"] for x in batch}
                vv = list(dict.fromkeys([v for x in batch for v in x["videos"]] +
                                        [vid for n_, vid, *_ in jobs if n_["w"] in ws]))
                pool_ = []
                for v in vv:
                    if v in low or not (info.get(v) or {}).get("usable"):
                        continue
                    left = [u for u in info[v]["usable"] if not _overlaps(tried.get(v, []), u["start"], u["end"])]
                    if left:
                        pool_.append(dict(info[v], usable=left))
                if pool_:
                    asks_.append((batch, pool_))
            again = repick_all(asks_)
            more_jobs = []
            for need, vid, s, e, text, line in again:
                if _overlaps(spans.get(vid, []), s, e):
                    continue
                spans.setdefault(vid, []).append((s, e))
                more_jobs.append((need, vid, s, e, text, line))
            if more_jobs:
                _log(engine, f"  {len(lost)} stretch(es) lost every clip to the quality rules — "
                             f"{len(more_jobs)} other shot(s) tried")
                jobs += more_jobs
                take(more_jobs)
    # a stretch whose picks all failed to DOWNLOAD (not the quality rules): YouTube refusing this machine ("Sign in to
    # confirm you're not a bot") left the 3D session's NOCTURNE runs with 0 clips while 140 usable Internet Archive
    # shots sat watched and cuttable (2026-10-04). Picked again from what CAN be cut — the Archive's films first (its
    # own search for those stretches when YouTube refuses), and sources that did download
    try:
        rows_by_w = {r["w"] for r in rows}
        tried_w = {need["w"] for need, *_ in jobs}
        q_hit = {m["w"] for m in metas.values() if m.get("why")}
        lost_dl = [x for x in needs if x["w"] in tried_w and x["w"] not in rows_by_w and x["w"] not in q_hit]
        if lost_dl and _env("YT_REPICK_DL") not in ("0", "off", "no", "false"):
            refused = refused_now() or (not _proxy_on() and bool(
                re.search(r"not a bot|sign in to confirm|429|too many requests|login", last_error(), re.I))) \
                or not any(not str(r.get("video", "")).startswith("ia:") for r in rows)
            ok_src = {r["video"] for r in rows}
            if ia_state["late"] or ia_state["second"]:
                # speed 10-24 (review fix): the Archive films that came after the picks reach this repick too — when
                # YouTube refuses this machine they are all it can cut, so a pass still at work is waited for (the old
                # order had them here); else only what has ended. A stretch this repick leaves without a clip while a
                # pass is still out gets its pick when the films come in (archive_late)
                try:
                    archive_in(wait=refused)
                except Exception as e_:                        # noqa: BLE001 - the repick goes on without them
                    _log(engine, f"  Internet Archive hand-over skipped — {type(e_).__name__}: {str(e_)[:120]}")
                if ia_state["late"] or ia_state["second"]:
                    ia_state["lost"] |= {x["w"] for x in lost_dl}
            if refused and "archive" in cfg["sources"] and cfg["archive_watch"] > 0:
                _archive_into(engine, lost_dl, info, ydir, cfg, used, job, about_games)
            tried = {}
            for _n, vid, s, e, _t, _l in jobs:
                tried.setdefault(vid, []).append((s, e))
            pool_ = []
            for v, iv in info.items():
                ia = str(v).startswith("ia:")
                if not (iv or {}).get("usable") or not (ia or v in ok_src or not refused):
                    continue
                left = [u for u in iv["usable"] if not _overlaps(tried.get(v, []), u["start"], u["end"])]
                if left:
                    pool_.append(dict(iv, usable=left))
            pool_.sort(key=lambda v: not str(v.get("id", "")).startswith("ia:"))     # the Archive first
            again = []
            if pool_:
                again = repick_all([(batch, pool_[:(LITERAL_VIDEOS if lit else WIDE_VIDEOS)] if not lit else pool_)
                                    for batch in (literal_batches(lost_dl) if lit else
                                                  [lost_dl[i:i + 4] for i in range(0, len(lost_dl), 4)])])
            more_jobs = []
            for need, vid, s, e, text, line in again:
                if _overlaps(spans.get(vid, []), s, e):
                    continue
                spans.setdefault(vid, []).append((s, e))
                more_jobs.append((need, vid, s, e, text, line))
            _log(engine, f"  {len(lost_dl)} stretch(es) lost every pick to a failed download"
                         + (" (YouTube refuses this machine)" if refused else "") + f" — {len(more_jobs)} shot(s) "
                         f"picked again from {sum(1 for v in pool_ if str(v.get('id', '')).startswith('ia:'))} "
                         f"Internet Archive film(s) and {sum(1 for v in pool_ if not str(v.get('id', '')).startswith('ia:'))}"
                         f" other video(s)")
            if more_jobs:
                jobs += more_jobs
                take(more_jobs)
    except Exception as e:                                     # noqa: BLE001 - the clips already cut still stand
        _log(engine, f"  re-pick after failed downloads skipped — {type(e).__name__}: {str(e)[:120]}")
    _record("footage.repick", t_rep, job)

    def archive_late(wait: bool) -> list:
        """speed 10-24: the picks for the Archive films that came after the picks (archive_in, here or at the download
        repick): the stretches that waited for them (_archive_waiting), that lost every pick to a failed download while
        a pass was still out, or that they answer, and still have no clip — the wide pass's pick over the whole
        catalogue with these films first, the literal variety counted with every earlier pick, never a moment already
        cut. [(need, vid, s, e, text, line)] to cut. `wait` (the top-up's turn): a pass still at work is waited for (its
        own straggler rules end it); else (the judge's turn) only what has ended. [] when nothing came."""
        archive_in(wait)
        new_, ready2 = set(ia_state["unpicked"]), ia_state["ready2"]
        if not new_ and not ready2:
            return []
        added = list(ia_state["unpicked"])
        ia_state["unpicked"], ia_state["ready2"] = [], False
        have_w = {r["w"] for r in rows}
        bare = [x for x in needs if x["w"] not in have_w
                and ((ready2 and x["w"] in ia2_wait) or x["w"] in ia_state["lost"] or new_ & set(x.get("videos") or []))]
        if not bare or not pool:
            return []
        if not _budget_ok(engine, "wide"):
            _log(engine, f"  {len(bare)} stretch(es) waited for the Internet Archive — the wide pick is left out: this "
                         f"video's Claude budget is spent (FRONTIER_CLAUDE_BUDGET_USD=0: no budget)")
            return []
        cap_v = LITERAL_VIDEOS if lit else WIDE_VIDEOS
        asks_ = []
        for b in (literal_batches(bare) if lit else [bare[i:i + 4] for i in range(0, len(bare), 4)]):
            own = [info[v] for v in dict.fromkeys(v for x in b for v in x.get("videos") or [] if v in new_)
                   if (info.get(v) or {}).get("usable")]
            ids_ = {v["id"] for v in own}
            vs_ = own + [v for v in wide_videos(b) if v.get("id") not in ids_]
            asks_.append((b, vs_[:max(cap_v, len(own))]))
        with _Step("footage.wide_late", job):
            more_ = picks_pass(engine, asks_, pick, "wide", lit, cfg)
        if lit and more_:
            kept_ = literal_variety(engine, chosen + more_, info, _runtime(needs), notes, say=False)
            more_ = [p for p in kept_ if any(p is q for q in more_)]
            save_persons()
        out = []
        for need, vid, s, e, text, line in more_:
            if _overlaps(spans.get(vid, []), s, e):
                continue
            spans.setdefault(vid, []).append((s, e))
            out.append((need, vid, s, e, text, line))
        _log(engine, f"  Internet Archive: {len(added)} film(s) in after the picks — {len(out)} shot(s) picked for "
                     f"{len(bare)} stretch(es) still without a clip ({'at the top-up' if wait else 'before the judge'})")
        _event("archive_late", job, films=len(added), stretches=len(bare), picks=len(out), wait=bool(wait))
        return out

    if ia_state["late"] or ia_state["second"] or ia_state["unpicked"] or ia_state["ready2"]:
        # the judge's turn: what has come in by now is cut and judged with every other clip
        try:
            late_jobs = archive_late(wait=False)
        except Exception as e:                                 # noqa: BLE001 - the clips already cut still stand
            late_jobs = []
            _log(engine, f"  Internet Archive hand-over skipped — {type(e).__name__}: {str(e)[:120]}")
        if late_jobs:
            chosen += late_jobs
            jobs += late_jobs
            take(late_jobs)
    short, same = cnt["short"], cnt["same"]
    dropped_q = collections.Counter(str(m.get("why", "")).split(" ")[0] for m in metas.values() if m.get("why"))
    if dropped_q:
        _log(engine, "  quality rules dropped: " + ", ".join(f"{n} ({k})" for k, n in dropped_q.most_common()))
    # one source, many cuts: a cut that looks like another cut of its source goes before anyone judges it (diversify;
    # the share rule waits for the judge, who may take clips away too) — again after footjudge, whose stand-ins come
    # from the same catalogue, then with a source's share where the film keeps enough footage
    with _Step("footage.diversify", job):
        rows = diversify(engine, rows, ydir, _runtime(needs), share=False)
    # footjudge: every cut clip's PICTURE checked against its words (the wrong person or place, another channel's bug
    # in a corner) — rejects out, the catalogue's next best shot cut, checked and put in; FOOTJUDGE=0 turns it off
    try:
        import footjudge
        with _Step("footage.judge", job):
            pre_v = {}
            if pre is not None:
                with _Step("footage.judge_stream_wait", job):
                    pre_v = pre.finish()         # the sheets judged while cutting (those under way finish first)
            # (Redo everything: no verdict from the token diet's verdict cache — every clip looked at again)
            rows = footjudge.judge_new(engine, job, rows, needs, info, cfg, title, **({"fresh": True} if force else {}),
                                       **({"pre": pre_v} if pre_v else {}))
    except Exception as e:                                     # noqa: BLE001 - an unjudged clip beats no footage
        _log(engine, f"  footage judge skipped — {type(e).__name__}: {str(e)[:120]}")
    with _Step("footage.diversify", job):
        rows = diversify(engine, rows, ydir, _runtime(needs), want_s=want_seconds(engine, style, _runtime(needs), job))
    if ia_state["late"] or ia_state["second"] or ia_state["unpicked"] or ia_state["ready2"]:
        # speed 10-24, the top-up's turn: the Archive passes still at work are waited for now (never thrown away); the
        # clips picked from their films are judged and made varied like the top-up's own, and the top-up reads them
        try:
            late_jobs = archive_late(wait=True)
        except Exception as e:                                 # noqa: BLE001 - the clips already cut still stand
            late_jobs = []
            _log(engine, f"  Internet Archive hand-over skipped — {type(e).__name__}: {str(e)[:120]}")
        if late_jobs:
            chosen += late_jobs
            jobs += late_jobs
            n0_ = len(rows)
            take(late_jobs)
            new_rows = rows[n0_:]
            del rows[n0_:]
            if new_rows:
                try:
                    import footjudge
                    with _Step("footage.judge_late", job):
                        new_rows = footjudge.judge_new(engine, job, new_rows, needs, info, cfg, title,
                                                       **({"fresh": True} if force else {}))
                except Exception as e:                         # noqa: BLE001 - an unjudged clip beats no footage
                    _log(engine, f"  footage judge (Archive, late) skipped — {type(e).__name__}: {str(e)[:120]}")
                with _Step("footage.diversify", job):
                    rows = diversify(engine, rows + new_rows, ydir, _runtime(needs),
                                     want_s=want_seconds(engine, style, _runtime(needs), job))
    # short supply: the editor picks again from the shots already watched, before the timeline has to hold or replay
    # (topup, topup_asks); the new clips are judged and made varied like the rest. YT_TOPUP=0 turns it off.
    if xp:                                      # footage express: the short stretches go to the director's pictures
        _log(engine, "  footage top-up left out (Express): the stretches still short get photos / maps / headlines")
    else:
        with _Step("footage.topup", job):
            rows = topup(engine, job, rows, needs, info, jobs, spans, pick, take, cfg, lit, style, title,
                         archive=lambda xs: _archive_into(engine, xs, info, ydir, cfg, used, job, about_games),
                         **({"fresh": True} if force else {}))
    # in each window the clips follow the order Claude ranked them, spread across the window
    rows.sort(key=lambda r: (r["w"], r["order"]))
    win_s = {x["w"]: float(x.get("dur") or WINDOW_S) for x in needs}
    for w in {r["w"] for r in rows}:
        mine = [r for r in rows if r["w"] == w]
        for k, r in enumerate(mine):
            r["t"] = round(r["t"] + k * win_s.get(w, WINDOW_S) / max(1, len(mine)), 1)
    _remember([(r["video"], r["start"], r["end"]) for r in rows], job.name)
    manifest.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    _stamp_write(ydir / "clips.stamp", stamp)
    try:
        # YouTube refused more downloads than came through: this footage is not the run's real footage — the next
        # run cuts again when a proxy can reach YouTube (clips.refused; see the cache check at the top)
        # R11 (10-16, Armáda: 85 refusals the proxy then got round, 40 good clips — every re-run picked and cut all
        # over again, 5-9 min each): only footage that really came out SHORT (under 40 % of the narration) is redone
        secs_ = sum(float(r.get("dur") or 0) for r in rows)
        try:
            short_ = secs_ < 0.4 * float(_runtime(needs) or 0)
        except Exception:                                    # noqa: BLE001 - the old rule then
            short_ = True
        if len(_YTDLP_REFUSED) > max(5, len(rows)) and short_:
            (ydir / "clips.refused").write_text(json.dumps({"refused": len(_YTDLP_REFUSED), "clips": len(rows),
                                                            "t": time.time()}), encoding="utf-8")
        else:
            (ydir / "clips.refused").unlink(missing_ok=True)
    except OSError:
        pass
    story_note(job, title, lit)                 # F5: a later language version of this story may build on it
    try:
        supply_note(engine, job, rows, style, needs)           # short footage, said with numbers (youtube/supply.json)
    except Exception:                                          # noqa: BLE001 - a note, never worth the clips
        pass
    # what the video owes a credit line: every Archive film it ended up using (the licences ask for it)
    credits_ = {}
    for r in rows:
        v = info.get(r.get("video")) or {}
        if str(r.get("video", "")).startswith("ia:") and v.get("credit"):
            credits_[r["video"]] = {"credit": v["credit"], "licence": v.get("licence", ""), "page": v.get("page", "")}
    if credits_:
        (job / "footage_credits.json").write_text(json.dumps(list(credits_.values()), indent=1, ensure_ascii=False),
                                                  encoding="utf-8")
    shutil.rmtree(ydir / "sections", ignore_errors=True)
    shutil.rmtree(ydir / "info", ignore_errors=True)
    covered = len({r["w"] for r in rows})
    _log(engine, f"YouTube: {len(rows)} clips for {covered} of {len(needs)} stretches in {time.time() - t0:.0f}s "
                 f"({len(chosen)} chosen, {short} without a clean {CLIP_MIN_S:.1f}s, {same} showing the same picture)")
    mem_ = memory_since(mem0_)
    if mem_:
        _event("footage_memory", job, **mem_)
        _log(engine, "  footage memory (F5/N10): " + ", ".join(f"{k.replace('_', ' ')} {n}" for k, n in sorted(mem_.items())))
    door_ = _door_since(door0_)
    if door_:
        _event("ytdlp_door", job, **door_)
        _log(engine, "  yt-dlp runs (door waits included): " + ", ".join(
            f"{k[:-2]} {int(door_.get(k[:-2] + '_n', 0))}× {door_[k] / 60:.1f} min" for k in sorted(door_) if k.endswith("_s")))
    cut_ = _cut_t_since(cut0_)
    if cut_:
        _event("cut_timers", job, **cut_)
        _log(engine, "  cut path (summed over the workers): " + ", ".join(
            f"{k[:-2]} {int(cut_.get(k[:-2] + '_n', 0))}× {cut_[k] / 60:.1f} min" for k in sorted(cut_) if k.endswith("_s")))
    wagami_note(engine, w0_)                    # Frontier 6 speed: what Wagami answered for this job
    if short and last_error():
        _log(engine, f"  {'most' if rows else 'all'} of those did not download — {last_error()}")
    short_warning(engine, job, len(needs), covered)
    return rows


def short_warning(engine, job: Path, stretches: int = 0, covered: int = 0) -> str:
    """The line a customer sees on the Real footage step when the footage came up short — why, and what fixes it (the
    UI shows the footage step's last line that names YouTube). "" when the supply is not short."""
    try:
        sup = json.loads((Path(job) / "youtube" / "supply.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sup = {}
    hint = access_hint()
    thin = bool(stretches) and covered < 0.8 * stretches
    if not (sup.get("short") or (hint and thin)):
        return ""
    msg = (f"⚠ YouTube footage is short: {float(sup.get('seconds') or 0):.0f} s of real clips for about "
           f"{float(sup.get('want_s') or 0):.0f} s of footage slots"
           + (f" ({covered} of {stretches} stretches have a clip)" if stretches else "") + " — "
           + (hint if hint else "scenes, holds and photos cover the rest, and a real shot comes back only when nothing "
                                 "else is left (footage_replays.json); more footage: look.youtube.sources with "
                                 "\"archive\", or a broader title"))
    _log(engine, "  " + msg)
    return msg


def audit_text(paths: list, sheet: Path = None, max_zoom: float = 1.3) -> list:
    """The burned-in text check over finished clips (files or folders of .mp4): [{clip, bottom, top, action}] —
    action "clean", "crop 1.12x" or "drop"; `sheet`: a contact sheet (jpg) of every clip with its bands outlined,
    to look at before trusting the numbers."""
    files = []
    for p in map(Path, paths):
        try:
            files += sorted(f for f in p.glob("*.mp4") if not f.name.startswith("._")) if p.is_dir() else [p]
        except OSError:
            continue
    out, thumbs = [], []
    for f in files:
        band = clip_text_band(f)
        # the same whole-picture decisions as a strict cut: a tall graphic plate drops, bands and corner labels crop
        full = (1920, 1080, 0, 0)
        edge = dict(band)
        pl = band.get("plate")
        if band["bottom"] and pl is not None and pl < band["bottom"][0]:
            edge["bottom"] = (pl, band["bottom"][1])
        new = full
        if band["bottom"] and pl is not None and band["bottom"][0] - pl >= 0.06:
            new = None
        elif band["bottom"] or band["top"]:
            new = _clear_edge(full, full, edge, max_zoom)
        for box in band.get("corners") or []:
            new = _clear_box(new, full, box, max_zoom * new[1] / 1080.0) if new else None
        act = ("clean" if new == full else f"crop {1080 / new[1]:.2f}x" if new else "drop")
        out.append({"clip": str(f), "bottom": band["bottom"], "top": band["top"], "plate": pl,
                    "corners": band.get("corners") or [], "action": act})
        if sheet:
            from PIL import Image, ImageDraw
            w_, h_, d_ = _probe(f)
            p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{d_ * 0.5:.2f}", "-i", str(f), "-frames:v", "1",
                                "-vf", "scale=480:270", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
            im = (Image.frombytes("RGB", (480, 270), p.stdout) if len(p.stdout) == 480 * 270 * 3
                  else Image.new("RGB", (480, 270)))
            dr = ImageDraw.Draw(im)
            for z in ("bottom", "top"):
                if band[z]:
                    dr.rectangle([0, int(band[z][0] * 270), 479, int(band[z][1] * 270)], outline=(255, 40, 40), width=2)
            if band["bottom"] and pl is not None and pl < band["bottom"][0]:
                dr.line([0, int(pl * 270), 479, int(pl * 270)], fill=(255, 140, 0), width=1)      # the plate's top
            for _z, y0, y1, x0, x1 in band.get("corners") or []:
                dr.rectangle([int(x0 * 480), int(y0 * 270), int(x1 * 480), int(y1 * 270)], outline=(0, 200, 255), width=2)
            dr.rectangle([0, 0, 479, 14], fill=(0, 0, 0))
            dr.text((3, 2), f"{f.stem[:40]}  {act}", fill=(255, 230, 0))
            thumbs.append(im)
    if sheet and thumbs:
        from PIL import Image
        cols = 4
        canvas = Image.new("RGB", (cols * 480, ((len(thumbs) + cols - 1) // cols) * 270), (16, 16, 16))
        for i, im in enumerate(thumbs):
            canvas.paste(im, ((i % cols) * 480, (i // cols) * 270))
        Path(sheet).parent.mkdir(parents=True, exist_ok=True)
        canvas.save(sheet, quality=82)
    return out


if __name__ == "__main__":
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env")
    except ImportError:
        pass
    cmd, *args = sys.argv[1:] or ["help"]
    if cmd == "textcheck":
        # python youtube.py textcheck <clip.mp4 | folder> ... [--sheet out.jpg]: burned-in text in finished clips
        sheet_ = args[args.index("--sheet") + 1] if "--sheet" in args else None
        items = [a for i, a in enumerate(args) if a != "--sheet" and (i == 0 or args[i - 1] != "--sheet")]
        rows_ = audit_text(items, Path(sheet_) if sheet_ else None)
        for r in rows_:
            print(f"{r['action']:<11} {Path(r['clip']).name:<40} bottom {r['bottom']}  top {r['top']}"
                  + (f"  plate {r['plate']}" if r.get("plate") is not None and r["bottom"] and r["plate"] < r["bottom"][0] else "")
                  + (f"  corners {[(c[0], c[1], c[2], c[3], c[4]) for c in r['corners']]}" if r.get("corners") else ""))
        print(f"{sum(r['action'] != 'clean' for r in rows_)} of {len(rows_)} clips carry burned-in text")
        sys.exit(0)
    if cmd == "search":
        for v in search(" ".join(args)):
            print(f"{v['id']}  {int(v['duration']):>5}s  {v['channel'][:24]:<24}  {v['title'][:80]}")
    elif cmd == "shots":
        log = shots(args[0], HERE / "preview" / "youtube")
        ok = {s["i"] for s in usable(log)}
        for i, s in enumerate(log.get("shots") or []):
            print(f"{'+' if i in ok else ' '} {s.get('start')}-{s.get('end')}  {s.get('kind', ''):<9} {s.get('shows', '')[:90]}")
    else:
        print(__doc__)
