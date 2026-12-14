"""factcheck.py — the script is checked before a second of it is voiced.

A documentary channel lives on its facts, and a model writes confident, plausible, wrong sentences: a date a day
off, the famous version of a story instead of the true one, a quote that was never said in those words. Once the
voice is recorded, every fix costs a new voiceover and a new render. So the check runs on the finished script,
before the voice:

    1. the narration is cut into parts of about 550 words (chapter and clip lines stay with their paragraphs);
    2. every part is checked AT THE SAME TIME by its own Claude call that can search the web (Claude Code with
       WebSearch/WebFetch, or the API's web search tool) — a 35-minute script is checked in a few minutes;
    3. each call returns only real problems — a wrong date, number, name, place or attribution, a quote that is
       not word for word, a superlative nobody can support — with the exact words to replace and the fix, in the
       script's language;
    4. the fixes are applied by exact replacement; anything that cannot be found verbatim is reported, not guessed.

The original stays next to it as script.before-factcheck.txt and the report as factcheck.json. A script that was
already checked is not checked again (the report remembers what it checked). A channel switches it off with
"look": {"factcheck": false}; FRONTIER_FACTCHECK=0 switches it off everywhere.

The texts a look kit's graphics print (a card's paragraph, a stamp, a name's line) are written by the director after
the script was checked; check_texts() checks them the same way before the graphics are rendered.

Token diet (2026-10-12), each lever on unless FRONTIER_TOKEN_DIET=0 or its own switch is 0:
  - FRONTIER_TOKEN_FACTCHECK_CACHE: every part's answer is remembered in factcheck.json under the hash of its narration,
    the language and the prompt's version — an edited script checks only the parts that changed (a part the check
    fixed counts as checked, as the whole fixed script always did), and a part that did not answer is asked again on
    the next run, alone (also when the script handed in is the fixed text of that incomplete check).
A/B levers (they could change what the check finds: OFF unless set, each needs the gt.json eval of plan 5.3 —
requests/tokens-other-to-ui.md has the recipe; FRONTIER_TOKEN_DIET=0 turns them off too):
  - FRONTIER_TOKEN_AB_FACTCHECK_BUDGET=1 (plan lever 5a as one): a part's web check is asked to spend at most 4 web
    searches and 2 page fetches (FRONTIER_FACTCHECK_SEARCHES / _FETCHES), each fetch for the one to three sentences it
    needs; Claude Code stops it at CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION=6 (FRONTIER_FACTCHECK_MAX_SEARCHES; through
    the engine's claude_cli_env()) and at --max-turns 14 / --max-budget-usd 0.6 (FRONTIER_FACTCHECK_MAX_TURNS /
    _MAX_USD; through the engine's claude_cli_args()) — a no-op on an engine without the hooks. A part the caps stopped
    is asked once more with today's prompt, uncapped (factcheck.json "ab".cap_stopped_parts): a cap never leaves a
    part unchecked;
  - FRONTIER_TOKEN_AB_FACTCHECK_INHERIT=1: a language version of a story whose script was checked completely (F5,
    youtube.story_source) is compared with that checked script in ONE call without the web; the parts that state a
    fact the source does not hold, or a number the source does not have, are searched on the web. It drops the
    version's own, independent web check: OFF until the translation A/B on gt.json;
  - FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE=1: Claude Haiku 5.5 gathers the evidence with the web
    (factcheck.evidence), Sonnet judges the part by it without the web (factcheck.verdict, today's rules word for word);
    a stage that fails or answers no list -> that part gets today's one-stage check. Needs Claude Code 2.1.293+ on the
    Claude Code route (else today's check, one log line). =<model id> gathers with that model instead.
  An answer given under either lever is remembered under a prompt version of its own (never reused as the full
  check's, and back).
"""
import contextlib
import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

PART_WORDS = 550
WORKERS = int(os.environ.get("FRONTIER_FACTCHECK_WORKERS", "6"))
CACHE_MAX = 400                     # parts remembered in factcheck.json (the latest)
INHERIT_MIN_SHARE = 0.6             # a story source must align at least this share of the paragraphs


def _num_env(name: str, default: float) -> float:
    try:
        v = float(os.environ.get(name, "") or default)
        return v if v > 0 else default
    except ValueError:
        return default


MAX_TURNS = int(_num_env("FRONTIER_FACTCHECK_MAX_TURNS", 14))
MAX_USD = _num_env("FRONTIER_FACTCHECK_MAX_USD", 0.6)
# A/B FRONTIER_TOKEN_AB_FACTCHECK_BUDGET: the budget a part's web check is asked to keep, and Claude Code's hard stop
BUDGET_SEARCHES = int(_num_env("FRONTIER_FACTCHECK_SEARCHES", 4))
BUDGET_FETCHES = int(_num_env("FRONTIER_FACTCHECK_FETCHES", 2))
HARD_SEARCHES = int(_num_env("FRONTIER_FACTCHECK_MAX_SEARCHES", 6))
HAIKU_MODEL = "claude-haiku-5-5"                # A/B FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE: who gathers the evidence

PROMPT = """You are the fact-checker of a documentary YouTube channel whose whole promise is REAL FACTS. The video is
titled "[INSERT TITLE HERE]"; the narration is in [INSERT LANGUAGE HERE]. Below is part [INSERT N HERE] of [INSERT OF HERE] of
its script. Check EVERY factual statement in this part: dates, times, ages, numbers, durations, names, titles,
places, who said or did what, quotes, superlatives ("first", "only", "never", "the biggest") and causes. Search the
web for anything you are not certain of — do not rely on memory for specific facts, and do not trust the famous
version of a story over the documented one.

Report ONLY real problems:
- "error": the statement is false or a detail is wrong;
- "quote": words in quotation marks (or presented as someone's words) that are not what the person said, word for
  word — the fix gives the real words or turns it into reported speech;
- "hedge": presented as certain but disputed or resting on one weak or anonymous source — the fix says who says it;
- "invented": a decorative detail (a colour, a sound, a motive, a mood, a round number) no source supports — the fix
  removes it.
What your search cannot find is not automatically false: search in the language of the country the story is about
too. Never delete a named person, event, date or quote only because your search came up empty — if you cannot
confirm it and have no evidence against it, leave it alone (or, when it carries the story, add who says it).
Never report style or rhythm. Never "fix" what is right. Lines that start with "## " or "[[" are not narration.

Return ONLY a JSON array, [] when nothing is wrong — no "Sources" section and no text after it; put the source
in each item's "why":
[{"quote": "the exact wrong words, copied character for character from the part, long enough to be unique",
  "fix": "the words that take their place in the narration, in [INSERT LANGUAGE HERE] — finished narration that fits
  the sentence, never an instruction to an editor; numbers written the way the rest of the script writes them (spelled
  out when the script spells them out); an empty string deletes the words", "kind": "error|quote|hedge|invented",
  "why": "one line: what is true, and the source"}]

PART [INSERT N HERE]:
[INSERT PART HERE]"""
PROMPT_VERSION = hashlib.sha1(PROMPT.encode("utf-8")).hexdigest()[:8]     # a changed prompt checks every part again

# a language version of a checked story (token diet): ONE call, no web — the checked source against this version
TRANSLATE_PROMPT = """You are the fact-checker of a documentary YouTube channel whose whole promise is REAL FACTS. The video is
titled "[INSERT TITLE HERE]"; its narration (the VERSION below) is in [INSERT LANGUAGE HERE]. It tells the same story as
an earlier video in [INSERT SOURCE LANGUAGE HERE] whose narration (the SOURCE below) was fact-checked against the web
already, its corrections applied. Do not search: compare the facts of the VERSION with the SOURCE.

Check EVERY factual statement of the VERSION: dates, times, ages, numbers, durations, names, titles, places, who said
or did what, quotes, superlatives ("first", "only", "never", "the biggest") and causes. Report ONLY:
- "error": the VERSION states it differently from the SOURCE — a wrong number, date, name or place, a changed
  superlative, a lost negation, a quote that is not the SOURCE's quote, or a fact the SOURCE's check corrected (listed
  below) still stated the old way — the fix gives the SOURCE's fact;
- "new": the VERSION states a fact the SOURCE does not contain at all — copy its exact words into both "quote" and
  "fix" (it is checked on the web separately).
A faithful translation is right: never report style, rhythm, word choice or how a number is written. Lines that start
with "## " or "[[" are not narration.
[INSERT FIXES HERE]
Return ONLY a JSON array, [] when the VERSION states what the SOURCE states:
[{"quote": "the exact words of the VERSION, copied character for character, long enough to be unique",
  "fix": "the words that take their place in the narration, in [INSERT LANGUAGE HERE] — finished narration that fits
  the sentence; numbers written the way the rest of the VERSION writes them", "kind": "error|new",
  "why": "one line: what the SOURCE says"}]

SOURCE ([INSERT SOURCE LANGUAGE HERE], checked):
[INSERT SOURCE HERE]

VERSION ([INSERT LANGUAGE HERE]):
[INSERT VERSION HERE]"""

# A/B FRONTIER_TOKEN_AB_FACTCHECK_BUDGET: what a part's web check is asked to keep (put before "Return ONLY ...")
BUDGET_NOTE = """
Budget for this part: at most [INSERT S HERE] web searches and at most [INSERT F HERE] page fetches. Spend them on the
statements most likely to be wrong — exact figures, dates, superlatives, quotes, little-known names; a famous,
undisputed fact needs no search. Fetch a page only to read the exact sentences a search result points to, and ask the
fetch for just those one to three sentences, never the whole page."""

# A/B FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE: stage 1, with the web — evidence only, no verdict
EVIDENCE_PROMPT = """You gather the evidence for the fact-checker of a documentary YouTube channel whose whole promise is
REAL FACTS. The video is titled "[INSERT TITLE HERE]"; the narration is in [INSERT LANGUAGE HERE]. Below is part
[INSERT N HERE] of [INSERT OF HERE] of its script. Find EVERY factual statement in this part: dates, times, ages, numbers,
durations, names, titles, places, who said or did what, quotes, superlatives ("first", "only", "never", "the biggest")
and causes. Search the web for each one you are not certain of — do not rely on memory for specific facts, do not trust
the famous version of a story over the documented one, and search in the language of the country the story is about
too. Do NOT judge or rewrite anything: write down what the sources say. Lines that start with "## " or "[[" are not
narration.

Return ONLY a JSON array, one item per statement — no "Sources" section and no text after it:
[{"claim": "the statement's exact words, copied character for character from the part", "sources_say": "what the
  sources say about it, with the exact figure, date, name or words they give; when nothing was found, say so",
  "source": "the source's name or address", "match": "agrees|differs|disputed|not_found"}]

PART [INSERT N HERE]:
[INSERT PART HERE]"""

# stage 2, no web — the rules of PROMPT word for word, the web search sentences turned to the evidence
VERDICT_RULES = (PROMPT[PROMPT.index("Report ONLY real problems:"):PROMPT.index("PART [INSERT N HERE]:")]
                 .replace("What your search cannot find is not automatically false: search in the language of the "
                          "country the story is about\ntoo.", "What the evidence does not cover is not automatically "
                          "false.")
                 .replace("only because your search came up empty", "only because the evidence does not mention it"))
VERDICT_PROMPT = ("""You are the fact-checker of a documentary YouTube channel whose whole promise is REAL FACTS. The video is
titled "[INSERT TITLE HERE]"; the narration is in [INSERT LANGUAGE HERE]. Below is part [INSERT N HERE] of [INSERT OF HERE] of
its script and the EVIDENCE a researcher gathered on the web for its statements. You cannot search: judge EVERY factual
statement in this part — dates, times, ages, numbers, durations, names, titles, places, who said or did what, quotes,
superlatives and causes — by that evidence; a statement the evidence does not cover is reported only when you are
certain it is wrong. Do not trust the famous version of a story over the documented one.

""" + VERDICT_RULES + """THE EVIDENCE:
[INSERT EVIDENCE HERE]

PART [INSERT N HERE]:
[INSERT PART HERE]""")


def _lever(name: str) -> bool:
    """A lossless token-diet lever: on unless FRONTIER_TOKEN_DIET=0 or FRONTIER_TOKEN_<name>=0
    (make_video._token_on)."""
    if os.environ.get("FRONTIER_TOKEN_DIET", "1").strip() == "0":
        return False
    return os.environ.get(f"FRONTIER_TOKEN_{name}", "1").strip() != "0"


def _claude_kind(engine, kind: str, job=None):
    """`with _claude_kind(engine, "factcheck.part"):` names the kind of the Claude calls inside (the engine's
    claude_step, which meters them per kind); nothing on an engine without the token diet."""
    cs = getattr(engine, "claude_step", None)
    if isinstance(cs, type):
        try:
            return cs(kind, job=job) if job is not None else cs(kind)
        except Exception:                                    # noqa: BLE001 - naming a call never stops it
            pass
    return contextlib.nullcontext()


def _caps(engine):
    """The caps of one part's web check under A/B FRONTIER_TOKEN_AB_FACTCHECK_BUDGET — `claude -p --max-turns 14
    --max-budget-usd 0.6` through the engine's claude_cli_args(); a no-op with the lever off (today: uncapped) or on an
    engine without the hook. Never a silent stop: a part they stopped is asked again uncapped (_cap_stopped)."""
    hook = getattr(engine, "claude_cli_args", None)
    if not _token_ab("FACTCHECK_BUDGET") or not callable(hook):
        return contextlib.nullcontext()
    try:
        return hook(["--max-turns", str(MAX_TURNS), "--max-budget-usd", f"{MAX_USD:g}"])
    except Exception:                                        # noqa: BLE001 - uncapped, as before
        return contextlib.nullcontext()


# the engine's words for a run the caps ended (make_video.claude_research: "stopped at its cap", the CLI's subtypes)
_CAP_STOP = re.compile(r"stopped at its cap|error_max_turns|error_max_budget|max[_ -]?turns|max[_ -]?budget", re.I)


def _cap_stopped(e: BaseException) -> bool:
    """True when the error is the caps of _caps() ending a part's web check (that part is then asked again uncapped)."""
    return bool(_CAP_STOP.search(str(e) or ""))


# ── speed 10-24 (e1): FRONTIER_FAST_FACTCHECK_WATCH (default on; a strict fix — the render is never held by a part that
# does not answer). Every part is still asked as before (WORKERS at once), now each under its own limits:
# FRONTIER_FACTCHECK_PART_S (480 s a call, not counting a wait for a place at the Claude door; the slowest part measured
# answered in 77 s on the MacBook's Claude Code and 41 s on the API, the Mac mini's whole check took 255 s). A part that
# got no answer (an error, a timeout, a stalled `claude -p`) is asked once more (FRONTIER_FACTCHECK_RETRY=1) while its
# wall leaves a minute; a straggler — still running when half the parts answered, past max(FRONTIER_FACTCHECK_STRAGGLER_S
# 240 s, 3x the slowest answer) — is stopped and asked anew. FRONTIER_FACTCHECK_WALL_S (720 s) is each part's own wall,
# counted from its first start (review 10-24: one wall for the whole check cut the third round of parts of a long video
# that were answering normally — 8 parts on 2 workers kept 5); a part past it keeps the draft's words, unchecked
# (factcheck.json: incomplete — a later run asks it again only while no voice is recorded). 0 = no wall / no part limit.
# Before: a part could hold the render for CC_TIMEOUT (900 s) and then the API route's own 900 s (Mac mini q7b 10-23: 3 of
# 5 parts, 900 s, no answer). =0: the pool as before; a render-farm pod's relay (CLAUDE_HANDOFF_DIR) keeps the pool too —
# the relay takes no deadline. FACTCHECK_EFFORT=low…max (A/B, OFF unless set): `--effort` for a part's `claude -p`,
# thinking adaptive at that effort on the API route (thinking off there today).
class _PartFailed(RuntimeError):
    """A part's web check got no answer (an error, a timeout, a stall): the watched pool may ask it once more."""


def _watch_on(engine) -> bool:
    """The watched pool, on an engine that can bound a part's calls (claude_deadline) and asks Claude itself (not a
    pod's relay, review 10-24); another engine keeps the pool."""
    if not callable(getattr(engine, "claude_deadline", None)) or getattr(engine, "_HANDOFF_DIR", ""):
        return False
    sp = getattr(engine, "_speed_on", None)
    if callable(sp):
        return bool(sp("FACTCHECK_WATCH"))
    return (os.environ.get("FRONTIER_FAST_FACTCHECK_WATCH") or "1").strip().lower() not in ("0", "false", "no", "off")


def _limits() -> dict:
    """The watched pool's limits, read at call time (FRONTIER_FACTCHECK_PART_S / _WALL_S / _RETRY / _STRAGGLER_S);
    a part or wall limit of 0 is none (None)."""
    def num(name, default):
        try:
            v = float(os.environ.get(name, "") or default)
        except ValueError:
            return float(default)
        return v if v >= 0 else float(default)
    part, wall = num("FRONTIER_FACTCHECK_PART_S", 480), num("FRONTIER_FACTCHECK_WALL_S", 720)
    return {"part": part or None, "wall": wall or None, "retry": int(num("FRONTIER_FACTCHECK_RETRY", 1)),
            "straggler": num("FRONTIER_FACTCHECK_STRAGGLER_S", 240)}


def _effort(engine):
    """FACTCHECK_EFFORT (see above) around one part's web check; nothing when unset or on an engine without the hooks.
    Enter it inside _caps(): the caps' own flags are kept."""
    lv = (os.environ.get("FACTCHECK_EFFORT") or "").strip().lower()
    if lv not in ("low", "medium", "high", "xhigh", "max"):
        return contextlib.nullcontext()
    stack = contextlib.ExitStack()
    try:
        if callable(getattr(engine, "claude_cli_args", None)):
            cur = engine.current_cli_args() if callable(getattr(engine, "current_cli_args", None)) else []
            stack.enter_context(engine.claude_cli_args(list(cur) + ["--effort", lv]))
        if callable(getattr(engine, "claude_effort", None)):
            stack.enter_context(engine.claude_effort(lv))
    except Exception:                                        # noqa: BLE001 - the check as today then
        pass
    return stack


_NO_LIMIT_S = 10 * 365 * 86400.0                            # a deadline that never comes (the cancel still works)


def _run_watched(engine, todo: list, one, log, workers: int) -> dict:
    """{part index: (issues, answered)} for the parts in `todo`, `workers` at once under FRONTIER_FAST_FACTCHECK_WATCH's
    limits (above). `one(k)` checks part k and raises _PartFailed when it got no answer."""
    lim = _limits()
    dl = getattr(engine, "claude_deadline", None)
    out, tries, took, starts, first, running = {}, {}, [], {}, {}, {}
    ex = ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo))))

    def left(k, now):
        """What is left of part k's wall (None: no wall, or it has not started)."""
        if lim["wall"] is None or k not in first:
            return None
        return first[k] + lim["wall"] - now

    def submit(k):
        cancel = threading.Event()

        def task():
            now = time.time()
            starts[k] = now
            first.setdefault(k, now)                         # its wall counts from its first start, not the check's
            room = left(k, now)
            limit = min(x for x in (lim["part"], room, _NO_LIMIT_S) if x is not None)
            with (dl(max(1.0, limit), cancel=cancel) if callable(dl) else contextlib.nullcontext()):
                return one(k)
        tries[k] = tries.get(k, 0) + 1
        starts.pop(k, None)
        running[ex.submit(task)] = (k, cancel)

    def room_for_retry(k, now):
        r = left(k, now)
        return r is None or r >= 60

    for k in todo:
        submit(k)
    try:
        while running:
            done, _ = wait(list(running), timeout=1.0, return_when=FIRST_COMPLETED)
            now = time.time()
            for f in done:
                k, _c = running.pop(f)
                try:
                    out[k] = f.result()
                    if out[k][1]:
                        took.append(now - starts.get(k, now))
                except Exception as e:                       # noqa: BLE001 - _PartFailed, or what one() let out
                    why = str(e)[:120]
                    if tries[k] <= lim["retry"] and room_for_retry(k, now):
                        log(f"  fact check: part {k + 1} got no answer ({why}) — asked once more")
                        submit(k)
                    else:
                        log(f"  fact check: part {k + 1} not checked — {why}")
                        out[k] = ([], False)
            if not running:
                break
            for f, (k, c) in list(running.items()):
                r = left(k, now)
                if r is not None and r <= 0 and not f.done():
                    c.set()                                  # its `claude -p` ends; the render goes on without it
                    running.pop(f)
                    out[k] = ([], False)
                    log(f"  fact check: part {k + 1} not checked — no answer within FRONTIER_FACTCHECK_WALL_S "
                        f"({lim['wall']:.0f} s from its start); it keeps the draft's words (factcheck.json: incomplete)")
            if lim["straggler"] > 0 and took and 2 * len(took) >= len(todo):
                late = max(lim["straggler"], 3 * max(took))
                for _f, (k, c) in running.items():
                    s = starts.get(k)
                    if s and not c.is_set() and now - s > late and tries[k] <= lim["retry"] \
                            and room_for_retry(k, now):
                        c.set()                              # its `claude -p` ends; the done path asks it anew
                        log(f"  fact check: part {k + 1} still runs after {now - s:.0f} s (the others answered "
                            f"within {max(took):.0f} s) — stopped and asked anew")
    finally:
        for _f, (_k, c) in running.items():                  # an error above: nothing left running for nobody
            c.set()
        try:
            ex.shutdown(wait=False, cancel_futures=True)
        except TypeError:                                    # Python < 3.9
            ex.shutdown(wait=False)
    return out


def _token_ab(name: str) -> str:
    """Token diet A/B lever (make_video._token_ab): OFF unless FRONTIER_TOKEN_AB_<NAME> is set ("1"/"on" -> "1", any
    other word as it is, lower case); FRONTIER_TOKEN_DIET=0 = off. "" = off."""
    if os.environ.get("FRONTIER_TOKEN_DIET", "1").strip() == "0":
        return ""
    v = (os.environ.get(f"FRONTIER_TOKEN_AB_{name}") or "").strip().lower()
    if v in ("", "0", "off", "no", "false"):
        return ""
    return "1" if v in ("1", "on", "yes", "true") else v


def _with_budget(prompt: str) -> str:
    """A web-check prompt with the search budget (A/B FRONTIER_TOKEN_AB_FACTCHECK_BUDGET) before its answer format."""
    note = (BUDGET_NOTE.replace("[INSERT S HERE]", str(BUDGET_SEARCHES))
            .replace("[INSERT F HERE]", str(BUDGET_FETCHES)))
    return prompt.replace("\n\nReturn ONLY a JSON array", "\n" + note + "\n\nReturn ONLY a JSON array", 1)


def _search_cap(engine):
    """A/B FRONTIER_TOKEN_AB_FACTCHECK_BUDGET: Claude Code stops a web loop at CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION
    (HARD_SEARCHES) — through the engine's claude_cli_env(); a no-op without it (the budget in the prompt stays)."""
    hook = getattr(engine, "claude_cli_env", None)
    if not _token_ab("FACTCHECK_BUDGET") or not callable(hook):
        return contextlib.nullcontext()
    try:
        return hook({"CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION": str(HARD_SEARCHES)})
    except Exception:                                        # noqa: BLE001 - the prompt's budget alone then
        return contextlib.nullcontext()


def _two_stage_model(engine, log=print):
    """The model that gathers the evidence under A/B FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE (Claude Haiku 5.5, or the
    model id it is set to), or None: the lever is off, or Claude Code answers the web check and is older than 2.1.293
    (no Haiku 5.5 there: today's one-stage check, one log line)."""
    v = _token_ab("FACTCHECK_TWO_STAGE")
    if not v:
        return None
    model = v if v.startswith("claude-") else HAIKU_MODEL
    cc = "claudecode" in (str(getattr(engine, "CLAUDE_PROVIDER", "") or "").lower(),
                          str(getattr(engine, "SCRIPT_PROVIDER", "") or "").lower())
    if cc and not getattr(engine, "_HANDOFF_DIR", None) and model.startswith("claude-haiku-5"):
        feats = {}
        try:
            feats = engine.cc_features() if callable(getattr(engine, "cc_features", None)) else {}
        except Exception:                                    # noqa: BLE001 - not known: not assumed
            feats = {}
        if not (isinstance(feats, dict) and feats.get("haiku55")):
            log("fact check: the two-stage check (A/B) needs Claude Code 2.1.293 or newer for Haiku 5.5 "
                "(`claude update`) — checked in one stage as before")
            return None
    return model


def _prompt_version(two=None) -> str:
    """PROMPT_VERSION, or — with an A/B lever on — a version of its own: an answer given under a search budget or by the
    two-stage check is never reused as the full check's answer (and back)."""
    tags = []
    if _token_ab("FACTCHECK_BUDGET"):
        tags.append(f"budget:{BUDGET_SEARCHES}/{BUDGET_FETCHES}/{HARD_SEARCHES}/{MAX_TURNS}/{MAX_USD:g}:"
                    + hashlib.sha1(BUDGET_NOTE.encode("utf-8")).hexdigest()[:6])
    if two:
        tags.append(f"two-stage:{two}:" + hashlib.sha1((EVIDENCE_PROMPT + VERDICT_PROMPT).encode("utf-8")).hexdigest()[:6])
    if not tags:
        return PROMPT_VERSION
    return hashlib.sha1("|".join([PROMPT_VERSION] + tags).encode("utf-8")).hexdigest()[:8]


def _evidence(reply: str, prompt: str):
    """The evidence items of a stage-1 reply ([{"claim", "sources_say", "source", "match"}]), or None when it is no
    list of them (prose, a repeated prompt, an empty list: that part is then checked in one stage)."""
    probe = next((ln.strip() for ln in prompt.splitlines() if ln.strip().startswith("Return ONLY a JSON array")), "")
    if probe and probe[:60] in (reply or ""):
        return None
    got = _first_array(reply)
    items = [x for x in (got or []) if isinstance(x, dict) and str(x.get("claim") or "").strip()]
    return items or None


def _evidence_text(items: list, limit: int = 14000) -> str:
    """The evidence as the verdict reads it: one line per statement."""
    lines = []
    for x in items:
        lines.append(f"- \"{str(x.get('claim') or '').strip()}\" — [{str(x.get('match') or '?').strip()}] "
                     f"{' '.join(str(x.get('sources_say') or '').split())}"
                     + (f" (source: {' '.join(str(x.get('source')).split())})" if x.get("source") else ""))
    out = "\n".join(lines)
    return out if len(out) <= limit else out[:limit].rsplit("\n", 1)[0] + "\n(...)"


def _two_stage(engine, job: Path, parts: list, k: int, title: str, lang: str, model: str, log):
    """(issues, True) for part k by A/B FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE — `model` gathers the evidence with the web
    (factcheck.evidence), SCRIPT_MODEL judges the part by it without the web (factcheck.verdict) — or None when a stage
    failed or answered no list (the part then gets today's one-stage check)."""
    fill = lambda t: (t.replace("[INSERT TITLE HERE]", title or "").replace("[INSERT LANGUAGE HERE]", lang)
                      .replace("[INSERT N HERE]", str(k + 1)).replace("[INSERT OF HERE]", str(len(parts)))
                      .replace("[INSERT PART HERE]", parts[k]))
    ev_prompt = fill(EVIDENCE_PROMPT)
    if _token_ab("FACTCHECK_BUDGET"):
        ev_prompt = _with_budget(ev_prompt)
    try:
        with _claude_kind(engine, "factcheck.evidence", job=job), _caps(engine), _search_cap(engine):
            reply = engine.claude_research(ev_prompt, model=model)
    except (Exception, SystemExit) as e:                    # noqa: BLE001 - today's check then
        log(f"  fact check: part {k + 1} — no evidence gathered ({str(e)[:100]}); checked in one stage")
        return None
    ev = _evidence(reply, ev_prompt)
    if not ev:
        log(f"  fact check: part {k + 1} — the evidence was not a list; checked in one stage")
        return None
    v_prompt = fill(VERDICT_PROMPT).replace("[INSERT EVIDENCE HERE]", _evidence_text(ev))
    try:
        with _claude_kind(engine, "factcheck.verdict", job=job):
            reply = engine.claude(v_prompt, getattr(engine, "SCRIPT_MODEL", None) or getattr(engine, "UTILITY_MODEL", ""),
                                  max_tokens=4000, provider=getattr(engine, "SCRIPT_PROVIDER", None))
        issues, ok = _issues(reply, v_prompt)
    except (Exception, SystemExit) as e:                    # noqa: BLE001 - today's check then
        log(f"  fact check: part {k + 1} — no verdict ({str(e)[:100]}); checked in one stage")
        return None
    if not ok:
        log(f"  fact check: part {k + 1} — the verdict was not a list of fixes; checked in one stage")
        return None
    return issues, True


def enabled(engine, style: str) -> bool:
    if os.environ.get("FRONTIER_FACTCHECK", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {})
    return look.get("factcheck", True) is not False


def _parts(script: str) -> list:
    """The script in parts of about PART_WORDS spoken words, cut between paragraphs."""
    paras = [p for p in re.split(r"\n\s*\n", script.strip()) if p.strip()]
    parts, cur, n = [], [], 0
    for p in paras:
        w = 0 if re.match(r"^\s*(##|\[\[)", p) else len(p.split())
        if cur and n + w > PART_WORDS and n >= PART_WORDS * 0.5:
            parts.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(p)
        n += w
    if cur:
        parts.append("\n\n".join(cur))
    return parts


# heading, clip and mood lines are not narration: they neither count, nor get checked, nor are ever rewritten
MARK = re.compile(r"^\s*(#{1,3}\s*\S|\[\[\s*(clip|mood)\s*:)", re.I)


def _narration(t: str) -> str:
    return " ".join(" ".join(ln.split()) for ln in (t or "").splitlines() if ln.strip() and not MARK.match(ln))


def _sig(t: str) -> str:
    """The same for the marked script and its clean copy (chapter lines taken out, whitespace aside)."""
    return hashlib.sha256(_narration(t).encode("utf-8")).hexdigest()[:16]


def _issues(text: str, prompt: str = "") -> tuple:
    """([issues], parsed) — the FIRST complete JSON array in the reply: web search likes to append a list of
    source links, whose brackets must not swallow the answer. A reply that repeats the prompt is no answer: a relay
    once echoed it, and its "[] when nothing is wrong" read as "checked, nothing wrong" on a script with ten errors."""
    if prompt and text:
        probe = next((ln.strip() for ln in prompt.splitlines() if ln.strip().startswith("Return ONLY a JSON array")), "")
        if probe and probe[:60] in text:
            return [], False
    dec = json.JSONDecoder()
    for m in re.finditer(r"\[", text or ""):
        try:
            got, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(got, list) and (not got or any(isinstance(x, dict) for x in got)):
            return [x for x in got if isinstance(x, dict) and str(x.get("quote") or "").strip() and "fix" in x], True
    return [], False


# a "fix" that talks to an editor instead of being narration ("Remove the quote…", "Nahraďte…", "Usuń…")
EDITOR_TALK = re.compile(r"^\W*(remove|replace|delete|change|consider|rephrase|reword|rewrite|add|cut|drop|use|say|"
                         r"odstra\w*|nahra\w*|smaž\w*|vyma\w*|změ\w*|přepi\w*|usu\w*|zamie\w*|zmie\w*|popraw\w*|"
                         r"entfern\w*|ersetz\w*|supprim\w*|remplac\w*|elimin\w*|sustitu\w*)\b", re.I)


def _apply(part: str, q: str, fx: str) -> str:
    """The part with q replaced by fx — only when q is on a narration line, appears once, the fix is narration (not
    an instruction to an editor) and not a rewrite of far more than it replaces; None otherwise."""
    if not q or q == fx or part.count(q) != 1 or len(fx) > 3 * len(q) + 200:
        return None
    if EDITOR_TALK.match(fx) and not EDITOR_TALK.match(q):
        return None
    if any(q in ln for ln in part.splitlines() if MARK.match(ln)):
        return None
    out = part.replace(q, fx, 1)
    if not fx:
        # a claim cut out entirely leaves its lead-in behind: "breakfasts — ." / "over toast, ." (VINTAGE 2026-11-17,
        # read aloud as a stop in mid-air) — the dangling dash or comma goes, the sentence ends where it now ends
        out = re.sub(r"[ \t]*[\u2014\u2013,;:][ \t]*([.!?])", r"\1", out)
        out = re.sub(r"[ \t]{2,}", " ", out)
    return out


def _first_array(text: str):
    """The first complete JSON array in a reply (as _issues reads it), or None."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"\[", text or ""):
        try:
            got, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(got, list) and (not got or any(isinstance(x, dict) for x in got)):
            return got
    return None


def _part_key(part: str, lang: str, ver: str = None) -> str:
    """A part's place in the check cache: its narration (whitespace and marker lines aside), the language, the prompt
    (ver: _prompt_version(), PROMPT_VERSION when no A/B lever is on)."""
    ver = PROMPT_VERSION if ver is None else ver
    return hashlib.sha1(f"{_narration(part)}\n{lang}\n{ver}".encode("utf-8")).hexdigest()[:16]


# a number written in digits: thousands groups and a decimal part kept together, never the digits inside a word
_NUM = re.compile(r"(?<!\w)\d+(?:[ \u00a0\u202f.,]\d{3}(?!\d))*(?:[.,]\d+)?")


def _numbers(text: str) -> set:
    """The numbers a narration writes in digits, separators aside ("1,200" = "1 200" = "1200", "3.5" = "3,5")."""
    return {re.sub(r"\D", "", m) for m in _NUM.findall(_narration(text))}


def _inherit_source(engine, job: Path, title: str, script: str):
    """{"job", "script", "report", "lang"} of the language version of this story finished earlier (F5,
    youtube.story_source: at least INHERIT_MIN_SHARE of the paragraphs align) whose script.txt is exactly the text its
    check returned and whose check answered for every part; None otherwise."""
    try:
        import youtube
        got = youtube.story_source(engine, Path(job), title, script, None, False)
    except Exception:                                        # noqa: BLE001 - checked on the web then
        return None
    if not isinstance(got, dict) or not got.get("job") or float(got.get("score") or 0) < INHERIT_MIN_SHARE:
        return None
    src = Path(got["job"])
    try:
        s_script = (src / "script.txt").read_text(encoding="utf-8")
        rep = json.loads((src / "factcheck.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(rep, dict) or rep.get("incomplete") or not s_script.strip() or rep.get("result") != _sig(s_script):
        return None
    s_lang = ""
    try:
        s_style = (src / "style.txt").read_text(encoding="utf-8").strip()
        s_lang = str(((getattr(engine, "STYLE_INFO", {}) or {}).get(s_style) or {}).get("language") or "")
    except OSError:
        pass
    return {"job": src, "script": s_script, "report": rep, "lang": s_lang or "its own language"}


def _inherit(engine, job: Path, script: str, parts: list, todo: list, lang: str, title: str, log):
    """The check of a language version (token diet): its parts `todo` compared with the story source's checked script
    in ONE call without the web. {"source", "issues": {part: [issues]}, "web": [parts to search on the web]} — a part
    that states a fact the source does not hold is checked on the web as before; None when there is no checked source
    or the comparison did not answer (every part is then checked on the web)."""
    src = _inherit_source(engine, job, title, script)
    if not src:
        return None
    fixes = [a for a in (src["report"].get("applied_before") or []) + (src["report"].get("applied") or [])
             if isinstance(a, dict) and a.get("quote")][-40:]
    fixes_txt = ("THE SOURCE'S CHECK CORRECTED:\n" + "\n".join(
        f"- \"{a.get('quote')}\" -> \"{a.get('fix') or ''}\" ({str(a.get('why') or '')[:140]})" for a in fixes) + "\n"
        if fixes else "")
    prompt = (TRANSLATE_PROMPT.replace("[INSERT TITLE HERE]", title or "").replace("[INSERT LANGUAGE HERE]", lang)
              .replace("[INSERT SOURCE LANGUAGE HERE]", src["lang"]).replace("[INSERT FIXES HERE]", fixes_txt)
              .replace("[INSERT SOURCE HERE]", src["script"].strip())
              .replace("[INSERT VERSION HERE]", "\n\n".join(parts[k] for k in todo)))
    log(f"fact check: this script tells the story of {src['job'].name}, checked already — compared with it, "
        f"without web search...")
    try:
        with _claude_kind(engine, "factcheck.translate", job=job):
            reply = engine.claude(prompt, getattr(engine, "SCRIPT_MODEL", None) or getattr(engine, "UTILITY_MODEL", ""),
                                  max_tokens=8000, provider=getattr(engine, "SCRIPT_PROVIDER", None))
        _items, ok = _issues(reply, prompt)
    except (Exception, SystemExit) as e:                    # noqa: BLE001 - checked on the web then
        log(f"  fact check: the comparison did not answer ({str(e)[:100]}) — checked on the web instead")
        return None
    if not ok:
        log("  fact check: the comparison was not a list of fixes — checked on the web instead")
        return None
    flat = lambda s: " ".join(str(s or "").split())
    issues, web = {k: [] for k in todo}, set()
    # every item of the answer: a "new" fact counts even without its "fix" (_issues keeps only items that have one)
    for it in [x for x in (_first_array(reply) or []) if isinstance(x, dict) and str(x.get("quote") or "").strip()]:
        q = str(it.get("quote") or "").strip()
        homes = [k for k in todo if q and q in parts[k]] or \
                [k for k in todo if q and flat(q)[:40] and flat(q)[:40] in flat(parts[k])]
        if str(it.get("kind") or "").strip().lower() == "new":
            if not homes:
                log("  fact check: the comparison named a fact it could not place — checked on the web instead")
                return None
            web.update(homes)
            continue
        if "fix" in it:
            issues[homes[0] if homes else todo[0]].append(it)   # not found: reported as left alone, like any fix
    # a number the comparison let through: a part that, with its fixes, writes a number in digits the checked source
    # does not have is searched on the web too (separators aside; a number spelled out in words is not seen here)
    have, nums = _numbers(src["script"]), []
    for k in todo:
        if k in web:
            continue
        t = parts[k]
        for it in issues[k]:
            got = _apply(t, str(it.get("quote") or "").strip(), str(it.get("fix") or "").strip())
            t = got if got is not None else t
        if not _numbers(t) <= have:
            nums.append(k)
    web.update(nums)
    out = {"source": src["job"].name, "issues": {k: v for k, v in issues.items() if k not in web},
           "web": sorted(k + 1 for k in web), "numbers": sorted(k + 1 for k in nums)}
    log(f"  fact check: {sum(len(v) for v in out['issues'].values())} difference(s) from the checked script"
        + (f"; {len(web)} part(s) state facts or numbers it does not hold — those are searched on the web" if web
           else ""))
    return out


def _run_language(engine, style: str) -> str:
    """The run's language — engine.STYLE_LANGUAGE (FRONTIER_LANGUAGE over the channel's) — not the style file's: a
    Polish ✨ script copied from Documentary was checked "in English", so its fixes could come back in English (10-16)."""
    sl = getattr(engine, "STYLE_LANGUAGE", None)
    own = sl.get(style) if sl is not None else None
    return str(own or ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("language") or "English")


def check(engine, job: Path, script: str, style: str, title: str, workers: int = None) -> str:
    """The script with the fixes applied (the same text when nothing was wrong or the check is off). `workers` (speed
    10-24): at most that many parts at once instead of WORKERS (the check beside the doctor leaves the doctor its
    place at the Claude door)."""
    log = getattr(engine, "log", print)
    if not script.strip() or not enabled(engine, style):
        return script
    report_f = job / "factcheck.json"
    parts = _parts(script)
    try:
        done = json.loads(report_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        done = {}
    # token diet: the fixed text of an INCOMPLETE check (what script.txt holds after it) is not "done" — it goes on to
    # the per-part cache below, which keeps every answered part and asks the unanswered one(s) again
    resume = bool(done and done.get("incomplete") and _sig(script) == done.get("result")
                  and _lever("FACTCHECK_CACHE") and isinstance(done.get("cache"), dict))
    if done and _sig(script) == done.get("result") and not resume:
        return script                                       # already the checked text
    if done and _sig(script) == done.get("checked") and not done.get("incomplete"):
        out = list(parts)                                   # the same script again: its fixes, not a new check
        for a in done.get("applied") or []:
            k = int(a.get("part") or 0) - 1
            if 0 <= k < len(out):
                got = _apply(out[k], str(a.get("quote") or ""), str(a.get("fix") or ""))
                out[k] = got if got is not None else out[k]
        return "\n\n".join(out)
    lang = _run_language(engine, style)
    t0 = time.time()
    # token diet: the parts checked before (the same narration, language and prompt) keep their answer
    use_cache = _lever("FACTCHECK_CACHE")
    cache = dict(done.get("cache")) if use_cache and isinstance(done.get("cache"), dict) else {}
    budget = bool(_token_ab("FACTCHECK_BUDGET"))           # A/B levers (default off): the search budget, two stages
    two = _two_stage_model(engine, log) if _token_ab("FACTCHECK_TWO_STAGE") else None
    ver = _prompt_version(two)
    keys = [_part_key(p, lang, ver) for p in parts]
    found = [None] * len(parts)                             # (issues, answered) of every part
    for k, key in enumerate(keys):
        hit = cache.get(key)
        if isinstance(hit, dict) and isinstance(hit.get("issues"), list):
            found[k] = ([x for x in hit["issues"] if isinstance(x, dict) and str(x.get("quote") or "").strip()
                         and "fix" in x], True)
    reused = sum(1 for f in found if f is not None)
    todo = [k for k in range(len(parts)) if found[k] is None]
    via, inherited = {}, None
    if todo and _token_ab("FACTCHECK_INHERIT"):
        # A/B: a language version of a story checked before: its checked script instead of the web
        inherited = _inherit(engine, job, script, parts, todo, lang, title, log)
        if inherited:
            for k, iss in inherited.pop("issues").items():
                found[k] = (iss, True)
                via[k] = "translation"
            todo = [k for k in todo if found[k] is None]
            inherited["parts"] = sorted(k + 1 for k in via)
    if reused:
        log(f"fact check: {reused} of {len(parts)} part(s) unchanged since they were checked — their answer is kept")
    if todo:
        if reused or inherited:
            log(f"fact check: {len(todo)} part(s) of the script checked side by side, with web search...")
        else:
            log(f"fact check: {len(parts)} part(s) of the script checked side by side, with web search...")

    one_stage = []                                          # A/B two stages: the parts that fell back to one
    cap_stopped = []                                        # A/B budget: the parts its caps stopped (asked again)
    watched = bool(todo) and _watch_on(engine)              # speed 10-24: limits, a retry, never held (above)

    def one(k, capped=True):
        if two and capped:
            got = _two_stage(engine, job, parts, k, title, lang, two, log)
            if got is not None:
                return got
            one_stage.append(k + 1)
        prompt = (PROMPT.replace("[INSERT TITLE HERE]", title).replace("[INSERT LANGUAGE HERE]", lang)
                  .replace("[INSERT N HERE]", str(k + 1)).replace("[INSERT OF HERE]", str(len(parts)))
                  .replace("[INSERT PART HERE]", parts[k]))
        if budget and capped:
            prompt = _with_budget(prompt)
        no = contextlib.nullcontext
        try:
            with _claude_kind(engine, "factcheck.part", job=job), (_caps(engine) if capped else no()), \
                    (_search_cap(engine) if capped else no()), _effort(engine):
                reply = engine.claude_research(prompt)
            issues, ok = _issues(reply, prompt)
            if not ok:
                log(f"  fact check: part {k + 1} — the answer was not a list of fixes, it stays unchecked")
            return issues, ok
        except (Exception, SystemExit) as e:                # noqa: BLE001 - one part failing never costs the video
            if capped and budget and _cap_stopped(e):
                # the A/B caps ended this part's web check: asked once more as today, uncapped — never left unchecked
                log(f"  fact check: part {k + 1} — stopped at the A/B caps ({MAX_TURNS} turns / ${MAX_USD:g}); "
                    f"checked again without them")
                cap_stopped.append(k + 1)
                return one(k, capped=False)
            if watched:                                     # speed 10-24: the watched pool logs it, may ask again
                raise _PartFailed(str(e)[:200] or type(e).__name__) from None
            log(f"  fact check: part {k + 1} not checked — {str(e)[:120]}")
            return [], False

    n_workers = WORKERS if not workers else max(1, min(WORKERS, int(workers)))
    if todo and watched:
        got_w = _run_watched(engine, todo, one, log, n_workers)
        for k in todo:
            found[k] = got_w.get(k, ([], False))
    elif todo:
        with ThreadPoolExecutor(max_workers=max(1, min(n_workers, len(todo)))) as ex:
            for k, got in zip(todo, ex.map(one, todo)):
                found[k] = got
    out, applied, skipped = list(parts), [], []
    for k, (issues, _ok) in enumerate(found):
        for it in issues:
            q, fx = str(it["quote"]).strip(), str(it.get("fix") or "").strip()
            got = _apply(out[k], q, fx)
            if got is None:
                skipped.append({"part": k + 1, "quote": q, "why": it.get("why"),
                                "reason": "not found once in its part, on a marker line, or a rewrite too long"})
                continue
            out[k] = got
            applied.append({"part": k + 1, **{x: it.get(x) for x in ("quote", "fix", "kind", "why")},
                            **({"via": via[k]} if k in via else {})})
    fixed = "\n\n".join(out) if applied else script
    incomplete = not all(ok for _, ok in found)
    if applied:
        before = job / "script.before-factcheck.txt"
        if not before.exists():
            before.write_text(script, encoding="utf-8")
    rep = {"checked": _sig(script), "result": _sig(fixed), "incomplete": incomplete,
           "parts": len(parts), "seconds": round(time.time() - t0),
           "applied": applied, "skipped": skipped}
    if resume:                                              # the fixes made before this text (already in it)
        rep["applied_before"] = [a for a in (done.get("applied_before") or []) + (done.get("applied") or [])
                                 if isinstance(a, dict)]
    if use_cache:
        stamp = int(time.time())
        for k, (issues, ok) in enumerate(found):
            if not ok or k in via:                          # an unanswered part is asked again; a compared one too
                continue
            cache.pop(keys[k], None)
            cache[keys[k]] = {"issues": issues, "t": stamp}
            if out[k] != parts[k]:                          # the part as fixed is a checked part too
                kf = _part_key(out[k], lang, ver)
                cache.pop(kf, None)
                cache[kf] = {"issues": [], "t": stamp, "fixed": True}
        rep.update({"prompt_version": ver, "reused": reused,
                    "cache": dict(list(cache.items())[-CACHE_MAX:])})
    if inherited:
        rep["inherited"] = inherited
    if budget or two:                                       # A/B: what this check ran with (the eval reads it)
        rep["ab"] = {"budget": [BUDGET_SEARCHES, BUDGET_FETCHES, HARD_SEARCHES] if budget else None,
                     "two_stage": two, "one_stage_parts": sorted(one_stage)}
        if budget:
            rep["ab"].update({"caps": [MAX_TURNS, MAX_USD], "cap_stopped_parts": sorted(cap_stopped)})
    report_f.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds = {}
    for a in applied:
        kinds[a.get("kind") or "fix"] = kinds.get(a.get("kind") or "fix", 0) + 1
    log(f"fact check: {len(applied)} fix(es) in {time.time() - t0:.0f} s"
        + (f" — {', '.join(f'{v} {k}' for k, v in kinds.items())}" if kinds else " — nothing wrong found")
        + (f"; {len(skipped)} left as they were (factcheck.json)" if skipped else "")
        + ("; some parts could not be checked" if incomplete else ""))
    for a in applied[:12]:
        log(f"  ✓ {str(a.get('why') or '')[:140]}")
    return fixed


# ════════════════════════════════════════════════════════════════════════════
# THE GRAPHICS' TEXTS — what a look kit prints on screen, checked like the script
# ════════════════════════════════════════════════════════════════════════════
# The director writes the graphics after the script was checked: a card's paragraph, a bar's line under a name, a
# stamp. Those words are on screen for five seconds and were never checked — ALMANAC's first test printed "die-cast"
# for a sand-cast block. They are checked in one call, fixed by exact replacement inside their own text, and the
# report (motion/factcheck_texts.json) remembers the fixes, so a re-run applies them again without asking.

TEXTS_PROMPT = """You are the fact-checker of a documentary YouTube channel whose whole promise is REAL FACTS. The video is
titled "[INSERT TITLE HERE]"; it is in [INSERT LANGUAGE HERE]. Its narration was checked already. Below are the texts
its graphics print on screen (titles, dates, figures, captions, names), one per line, each with its id. Check EVERY
factual statement in them: dates, numbers, names, titles, places, who did what, materials and methods, superlatives.
Search the web for anything you are not certain of — do not trust the famous version of a story over the
documented one. A text that repeats a fact of the narration still has to be true.

Report ONLY real problems — "error": false; "invented": a detail no source supports; "hedge": stated as certain but
disputed. What your search cannot find is not automatically false. Never report style. Keep every fix about as long
as the words it replaces: it is printed in the same space.

Return ONLY a JSON array, [] when nothing is wrong:
[{"id": "the text's id", "quote": "the exact wrong words, copied character for character from that text", "fix": "the
words that take their place, in [INSERT LANGUAGE HERE]; an empty string deletes the words", "kind":
"error|invented|hedge", "why": "one line: what is true, and the source"}]

THE ON-SCREEN TEXTS:
[INSERT TEXTS HERE]

THE NARRATION (context):
[INSERT SCRIPT HERE]"""

# keys of a graphic that hold a picture, a search, a timing or a setting — never printed as a fact
_NOT_TEXT = {"type", "kit", "subject", "query", "thing", "words", "photo", "cutout", "portrait", "image", "media",
             "footage", "ground", "frame", "palette", "seed", "shutter", "duration", "skin", "side", "anchor", "icon",
             "colour", "color", "camera", "band", "grade", "src", "kind", "prefix", "suffix", "group", "point", "hero",
             "open", "open_at", "pull_at", "stamp_at", "split_at", "sub_at", "at", "at_s", "dur", "cue", "logo", "cut",
             "bill", "stack", "prop", "board", "wall", "variant", "decimals", "tally_seed", "misregister", "trim"}


def _text_leaves(v, path=()):
    """[(path, text)] — every string a graphic prints (and a tally's plain value), at any depth."""
    out = []
    if isinstance(v, dict):
        for k, x in v.items():
            if k in _NOT_TEXT and not (k == "value" and not path):
                continue
            if k == "value" and not path and isinstance(x, (int, float)) and not isinstance(x, bool):
                out.append(((k,), str(x)))
            else:
                out += _text_leaves(x, path + (k,))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            out += _text_leaves(x, path + (i,))
    elif isinstance(v, str) and re.search(r"\w", v) and not v.startswith(("data:", "http://", "https://")) \
            and not re.search(r"\.(png|jpe?g|webp|gif|mp4|mov|json)$", v, re.I):
        out.append((path, v))
    return out


def _set_leaf(sc: dict, path: tuple, value) -> None:
    cur = sc
    for k in path[:-1]:
        cur = cur[k]
    cur[path[-1]] = value


def check_texts(engine, job: Path, scenes: list, style: str, title: str) -> int:
    """Fix the facts in the texts `scenes` (a look kit's graphics, as dicts) will print — in place. Returns the number
    of fixes applied. Off with the script's check (look.factcheck false, FRONTIER_FACTCHECK=0)."""
    log = getattr(engine, "log", print)
    if not scenes or not enabled(engine, style):
        return 0
    rows = [(f"{n + 1}.{'.'.join(str(p) for p in path)}", path, n, text)
            for n, sc in enumerate(scenes) for path, text in _text_leaves(sc)]
    if not rows:
        return 0
    sig = hashlib.sha256(json.dumps([(i, t) for i, _, _, t in rows], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    report_f = job / "motion" / "factcheck_texts.json"
    try:
        done = json.loads(report_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        done = {}
    by_id = {i: (path, n, text) for i, path, n, text in rows}
    fresh = not (done.get("checked") == sig and not done.get("incomplete"))
    if fresh:
        lang = _run_language(engine, style)
        script = ""
        try:
            script = _narration((job / "script.txt").read_text(encoding="utf-8"))[:24000]
        except OSError:
            pass
        prompt = (TEXTS_PROMPT.replace("[INSERT TITLE HERE]", title or "").replace("[INSERT LANGUAGE HERE]", lang)
                  .replace("[INSERT TEXTS HERE]", "\n".join(f"[{i}] {t}" for i, _, _, t in rows))
                  .replace("[INSERT SCRIPT HERE]", script or "(not available)"))
        t0 = time.time()
        log(f"fact check: the {len(rows)} texts of {len(scenes)} graphic(s), with web search...")
        try:
            with _claude_kind(engine, "factcheck.texts", job=job):
                reply = engine.claude_research(prompt)
            issues, ok = _issues(reply, prompt)
        except (Exception, SystemExit) as e:                # noqa: BLE001 - the check never costs the video
            log(f"  fact check: the graphics' texts were not checked — {str(e)[:120]}")
            issues, ok = [], False
        issues = [x for x in issues if str(x.get("id") or "").strip("[] ") in by_id]
        for x in issues:
            x["id"] = str(x["id"]).strip("[] ")
        done = {"checked": sig, "incomplete": not ok, "seconds": round(time.time() - t0),
                "applied": [{k: x.get(k) for k in ("id", "quote", "fix", "kind", "why")} for x in issues]}
    applied, skipped = 0, []
    for x in done.get("applied") or []:
        path, n, text = by_id.get(str(x.get("id")), (None, None, None))
        q, fx = str(x.get("quote") or "").strip(), str(x.get("fix") or "").strip()
        if path is None or not q or q == fx:
            continue
        if path == ("value",):
            # a tally's figure: only a plain number replaces it (kits reads the rest of the figure the same way)
            try:
                import kits
                got = kits._tally_value(fx)
            except Exception:                               # noqa: BLE001
                got = None
            if got is None:
                skipped.append(x)
                continue
            _set_leaf(scenes[n], path, got[0])
            applied += 1
            continue
        if text.count(q) != 1 or len(fx) > 2 * len(q) + 40 or (EDITOR_TALK.match(fx) and not EDITOR_TALK.match(q)):
            skipped.append(x)
            continue
        _set_leaf(scenes[n], path, text.replace(q, fx, 1))
        applied += 1
    if fresh:
        done["skipped"] = skipped
        report_f.parent.mkdir(parents=True, exist_ok=True)
        report_f.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"fact check: {applied} fix(es) in the graphics' texts"
            + (f"; {len(skipped)} left as they were" if skipped else "")
            + ("; the check did not answer — the texts stay unchecked" if done.get("incomplete") else ""))
        for x in (done.get("applied") or [])[:8]:
            log(f"  ✓ {str(x.get('why') or '')[:140]}")
    return applied
