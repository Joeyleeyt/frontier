"""quality — the one dial a member turns: how good vs how fast a video is made (Robin 2026-10-22: "if they select 10
out of 10 the render will be long, really long, but the quality will be insane; if they select low, the opposite").

The level is 1-10, picked per video in the Studio (run_spec.json "quality") or with FRONTIER_QUALITY; 7 is the default
and is TODAY'S behaviour, so nothing changes for a video that never sets it. What each tier is meant to change (each
part acts once its reader is merged — wired(); the Studio says only what acts):

    1-3  Fast       fewest rounds: footage Express, one review round, XEDIT on its tightest clock, the look from the
                    style library (no 12-22-min learn)
    4-6  Balanced   the speed levers that cost little quality (one review round, XEDIT 0.8x, the library look)
    7-8  High       default (7): every gate and round as Frontier made videos before the dial
    9-10 Insane     more compositions, more creative candidates, extra review rounds, a bigger learning budget — slow on
                    purpose

    import quality
    quality.level(job)          # 1..10 (run_spec "quality" > FRONTIER_QUALITY > 7)
    quality.tier(job)           # "fast" | "balanced" | "high" | "insane"
    quality.knob("xedit_budget_mult", job)   # a named setting of this level's profile
    quality.env_or_knob("AUTOSTYLE_LEARN", "autostyle_learn", job, "1")       # a hand-set env var first
    quality.knob_unless("XEDIT_BUDGET_S", "xedit_budget_mult", job, 1.0)      # the knob only when no env var is set

Modules read a knob instead of the raw level, so what each level does is written in ONE table (PROFILES) and the
Studio can show it (studio_info(): GET /api/channels "quality"). An env var a member or a test sets by hand always
wins over the level (the knob only fills defaults — env_or_knob / knob_unless), so every older switch keeps working.

The Studio promises only what a render really does: a knob counts once something reads it (wired(): READERS names
the file that reads each knob, and a knob is wired when that file names it). Each tier's line and its rough time
multiplier are built from its wired knobs alone (effects()), so a tier whose knobs nothing reads yet says it renders
like High, and merging a knob's reader turns its promise on by itself. A knob whose env var is set by hand
(OVERRIDES: AUTOSTYLE_LEARN=1 in .env, ...) is promised by no tier — the render follows the env var at every level.

Where the level comes from: the Studio's Quality pill (studio/js/draft.js, remembered per channel) -> POST /api/run
"quality" -> the spec and run_spec.json beside the job -> make_video.run_custom(quality=) -> start_run() puts it in
FRONTIER_QUALITY for the run (the self-review child, the timeline editor's re-render and every module read it from
there or from run_spec.json); run_custom puts FRONTIER_QUALITY back when it ends. The farm: the spec's "quality" and
the pod's env (app._farm_quality). FRONTIER_QUALITY_DIAL=0: the dial is off — every video is level 7, no level is
written anywhere, as before it. reuse_notes(): a faster run's Express footage is never taken by a later run without
Express (FRONTIER_EXPRESS_REPICK=0: it is, as before).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

DEFAULT = 7
NAMES = {1: "fast", 2: "fast", 3: "fast", 4: "balanced", 5: "balanced", 6: "balanced",
         7: "high", 8: "high", 9: "insane", 10: "insane"}
LABELS = {"fast": "Fast", "balanced": "Balanced", "high": "High", "insane": "Insane"}
ORDER = ("fast", "balanced", "high", "insane")

# What each tier changes. "high" = today's behaviour; a knob missing from a tier falls back to "high".
PROFILES: dict = {
    "high": {
        "xedit_budget_mult": 1.0,       # XEDIT's own clock (dlc.start_clock) x this
        "selfreview_rounds": 2,         # gates/selfreview rounds before the final mix
        "footage_express": False,       # youtube.express(): fewer searches/candidates, no top-up
        "judge_tries": None,            # footjudge candidates per slot (None = footjudge's own default)
        "creative_rounds": 0,           # extra creative passes (insane only)
        "autostyle_learn": None,        # reflearn.mode() when AUTOSTYLE_LEARN is not set (None = its own "on")
        "reflearn_budget_min": None,    # reflearn's learning clock when REFLEARN_BUDGET_MIN is not set (None = 22)
    },
    "fast": {
        "xedit_budget_mult": 0.6,
        "selfreview_rounds": 1,
        "footage_express": True,
        "judge_tries": 2,
        "creative_rounds": 0,
        "autostyle_learn": "library",   # a library kit when one fits, never the 12-22-min research
    },
    "balanced": {
        "xedit_budget_mult": 0.8,
        "selfreview_rounds": 1,
        "footage_express": False,
        "judge_tries": None,
        "creative_rounds": 0,
        "autostyle_learn": "library",
    },
    "insane": {
        "xedit_budget_mult": 2.5,
        "selfreview_rounds": 3,
        "footage_express": False,
        "judge_tries": None,
        "creative_rounds": 1,
        "autostyle_learn": "on",
        "reflearn_budget_min": 35.0,    # 22 -> 35 min for the reference research, the kit and its validation
        # the creative levers (night 22.-23. 10.; each module's default = today's value, so 1-8 never change):
        "xedit_share_mult": 1.5,        # director: compositions per minute x this (a ✨ 20-min film 0.20 -> 0.30)
        "xedit_max_mult": 1.75,         # director: the film's cap x this (20 min: 40 -> 70)
        "xedit_spread": True,           # director: the cap is shared by the parts by their length (today the first
                                        # parts take it all: the Concorde film had no composition after 11:16)
        "xedit_candidates": 2,          # director: two plans per part (the plain one + a bolder second take), judged
        "xedit_critic": 1,              # director: a creative critic reads the whole plan, the parts it flags are redone
        "xedit_hook_dense": True,       # director: the hook is told in 3-5 compositions, the film's boldest
        "xedit_max_tokens": 20000,      # director: room for the longer plans (10-22: 3 of 6 parts cut at 10000)
        "xedit_short_notes": True,      # director: at most 5 lines of notes before the plan (runaway notes hit the cap)
        "xedit_design_max": 4,          # director: one new-design shape (world + text skills) at most max(4, 0.3 x
                                        # minutes) times (20 min: 6), never twice within 60 s; the repairs keep templates
                                        # templates (10-23: 17 of 40 were diorama_scene + glow title)
        "xedit_keep_valid": True,       # director: a repaired part keeps the compositions that had passed every check
        "bible_moments": 5,             # bible: signature moments hook, inciting, midpoint, turn, climax (today 3)
        "bible_extra": 10,              # bible: menu templates beyond the grammar (today 6)
        "bible_motif_n": 4,             # bible: the running board's appearances in a film >= 10 min (today 3)
        "open_candidates": 3,           # cold open: every sequence that fits is built, a judge picks (today the first)
        "doctor_attempts": 4,           # script doctor: tries with the guard's reasons (today 2)
        "doctor_max_words": 6000,       # script doctor: longest draft it rewrites (today 3000: a 20-min film was over)
        "doctor_rounds": 2,             # script doctor: a second pass on the kept rewrite
        "hook_candidates": 3,           # script: cold-open rewrites judged blind against the draft's own (today 0)
        "claude_budget_mult": 2.5,      # make_video.budget_usd(): the "auto" per-video Claude budget x this (a
                                        # number set by hand wins); the extra director/critic/doctor calls need it
    },
}

# Who reads each knob: the file whose code names it (None = always read: app.py writes "footage_express" into
# run_spec.json for Fast and youtube.express() reads it; "" = nothing reads it yet, so it is never promised). The other
# readers are the hooks in c5_hooks.md (H2-H6), in files other changes own; the Insane creative levers are read by the
# director, the bible, the cold open, the script doctor and make_video.budget_usd.
_DIRECTOR = "xedit/director.py"
READERS = {
    "footage_express": None,
    "selfreview_rounds": "gates/selfreview.py",
    "xedit_budget_mult": "xedit/dlc.py",
    "judge_tries": "footjudge.py",
    "autostyle_learn": "reflearn.py",
    "reflearn_budget_min": "reflearn.py",
    "creative_rounds": "",
    "xedit_share_mult": _DIRECTOR, "xedit_max_mult": _DIRECTOR, "xedit_spread": _DIRECTOR,
    "xedit_candidates": _DIRECTOR, "xedit_critic": _DIRECTOR, "xedit_hook_dense": _DIRECTOR,
    "xedit_max_tokens": _DIRECTOR, "xedit_short_notes": _DIRECTOR, "xedit_design_max": _DIRECTOR,
    "xedit_keep_valid": _DIRECTOR,
    "bible_moments": "xedit/bible.py", "bible_extra": "xedit/bible.py", "bible_motif_n": "xedit/bible.py",
    "open_candidates": "xedit/dossier_open.py",
    "doctor_attempts": "scriptdoctor.py", "doctor_max_words": "scriptdoctor.py", "doctor_rounds": "scriptdoctor.py",
    "hook_candidates": "scriptdoctor.py",
    "claude_budget_mult": "make_video.py",
}

# The env var that decides a knob when someone sets it by hand (.env, Models & Keys, a shell): its reader then never
# asks the dial (env_or_knob / knob_unless / youtube.express / budget_usd), so no tier promises that knob while it is
# set (effects(), by_hand()).
OVERRIDES = {
    "footage_express": "FRONTIER_FOOTAGE_EXPRESS",
    "selfreview_rounds": "FRONTIER_SELFREVIEW_ROUNDS",
    "xedit_budget_mult": "XEDIT_BUDGET_S",
    "judge_tries": "FOOTJUDGE_TRIES",
    "autostyle_learn": "AUTOSTYLE_LEARN",
    "reflearn_budget_min": "REFLEARN_BUDGET_MIN",
    "claude_budget_mult": "FRONTIER_CLAUDE_BUDGET_USD",
}

# What a knob's value changes, in the Studio's words, and roughly how many minutes it moves a fresh 20-min film
# (REF_MIN, ODHAD: the Concorde run measured 10-22 took 128 min with its head cached; a fresh film ~130-139). Every
# number comes from that run (_speed6/NIGHT_PLAN_2026-10-23.md section 1): footage.watch 27.9 min and the top-up 4.1
# (Express watches 0.6 of the searches and skips the top-up: about -15), self-review R2 6.5 a round, XEDIT's 20-min
# clock 12 min, the style learn 21.6 (library mode: none), the learn's own budget 22 min. The Insane creative levers
# are NOT measured yet — guesses from the same run's director (39 calls, stage4.plan 13.9 min, the parts planned in
# parallel): two plans a part +6, a critic pass +5, 1.75x the compositions +6, 3 cold opens +3, the script doctored
# twice +3, 3 hook rewrites +2; the rest has no words (part of these) and the Claude budget no minutes.
REF_MIN = 135.0


def _effect(name: str, v):
    """(the Studio's words, minutes it moves a fresh 20-min film) for one knob's value, or None when it is today's."""
    try:
        if name == "footage_express":
            return ("fewer footage searches (Express)", -15.0) if v is True else None
        if name == "selfreview_rounds":
            r = int(v)
            return None if r == 2 else ("one review round" if r == 1 else f"{r} review rounds", (r - 2) * 6.5)
        if name == "xedit_budget_mult":
            m = float(v)
            return None if m == 1.0 else (f"XEDIT on {m:g}× its clock", (m - 1.0) * 12.0)
        if name == "autostyle_learn":
            return ("the look from your style library", -21.6) if str(v) == "library" else None
        if name == "reflearn_budget_min":
            b = float(v)
            return None if b == 22.0 else (f"a longer style learn ({b:g} min)", b - 22.0)
        if name == "xedit_max_mult":
            m = float(v)
            return None if m <= 1.0 else (f"up to {m:g}× the compositions", (m - 1.0) * 8.0)
        if name == "xedit_candidates":
            n = int(v)
            return None if n <= 1 else ("every XEDIT part planned twice" if n == 2 else
                                        f"every XEDIT part planned {n} times", (n - 1) * 6.0)
        if name == "xedit_critic":
            r = int(v)
            return None if r <= 0 else ("a critic pass on the plan" if r == 1 else f"{r} critic passes on the plan",
                                        r * 5.0)
        if name == "open_candidates":
            n = int(v)
            return None if n <= 1 else (f"{n} cold opens judged", (n - 1) * 1.5)
        if name == "doctor_rounds":
            return ("the script doctored twice", 3.0) if int(v) >= 2 else None
        if name == "hook_candidates":
            n = int(v)
            return None if n <= 0 else (f"{min(n, 4)} hook rewrites judged", 2.0)
        if name == "claude_budget_mult":
            m = float(v)
            return None if m == 1.0 else (f"up to {m:g}× the Claude budget", 0.0)
    except (TypeError, ValueError):
        return None
    return None          # judge_tries (part of Express for Fast), creative_rounds, the director's / bible's other
                         # levers, doctor_attempts / doctor_max_words: no words of their own


_HEAD = {"fast": "Quickest", "balanced": "Faster for little quality", "insane": "Slow on purpose"}
_TAIL = {"insane": " Best for a flagship video."}

_OFF = ("0", "false", "no", "off")


def on() -> bool:
    """The dial is on (FRONTIER_QUALITY_DIAL, default 1). Off: every video is level 7 — today's behaviour."""
    return (os.environ.get("FRONTIER_QUALITY_DIAL") or "1").strip().lower() not in _OFF


def _clamp(v) -> int | None:
    """1..10, or None: not a number, a bool, or 0 and below — a caller sending 0 means "not set", never Fast."""
    if isinstance(v, bool):
        return None
    try:
        n = int(round(float(v)))
    except (TypeError, ValueError, OverflowError):
        return None
    return min(10, n) if n >= 1 else None


def parse(v) -> int | None:
    """A level as a request or a caller gives it (7, "7", 7.4) -> 1..10 (above 10: 10), or None when it names none
    (0, a negative number, a bool, text)."""
    return _clamp(v)


def _spec_level(job) -> int | None:
    try:
        spec = json.loads((Path(job) / "run_spec.json").read_text(encoding="utf-8"))
        return _clamp(spec.get("quality")) if isinstance(spec, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def level(job=None) -> int:
    """This video's level: run_spec.json "quality" of the job, else FRONTIER_QUALITY, else DEFAULT (7)."""
    if not on():
        return DEFAULT
    if job:
        n = _spec_level(job)
        if n:
            return n
    return _clamp(os.environ.get("FRONTIER_QUALITY")) or DEFAULT


def tier(job=None, n: int = None) -> str:
    """"fast" | "balanced" | "high" | "insane" — of the job's level, or of level `n` when given."""
    return NAMES[_clamp(n) or level(job)] if n is not None else NAMES[level(job)]


def profile(job=None, n: int = None) -> dict:
    t = tier(job, n)
    return {**PROFILES["high"], **PROFILES.get(t, {})}


def knob(name: str, job=None, default=None, n: int = None):
    """One setting of this video's profile (default when no tier names it, or the tier's value is None)."""
    v = profile(job, n).get(name)
    return default if v is None else v


def env_or_knob(env: str, name: str, job=None, default=None):
    """The env var `env` when someone set it (by hand, in .env or a test: it always wins), else this level's knob,
    else `default`. Returns the env var's text as it is — the caller parses it as it always did. Never raises."""
    raw = os.environ.get(env)
    if raw is not None and str(raw).strip():
        return raw
    try:
        return knob(name, job, default)
    except Exception:                                            # noqa: BLE001 - a broken table never stops a video
        return default


def knob_unless(env: str, name: str, job=None, default=None):
    """This level's knob — or `default` when the env var `env` is set (the caller's own reading of that var then
    decides alone, e.g. XEDIT_BUDGET_S=900 is never scaled by the dial). Never raises."""
    raw = os.environ.get(env)
    if raw is not None and str(raw).strip():
        return default
    try:
        return knob(name, job, default)
    except Exception:                                            # noqa: BLE001
        return default


def start_run(asked=None, job=None) -> int:
    """make_video.run_custom's start: this video's level into FRONTIER_QUALITY for the run, so every module (and every
    child process, which copies the environment) reads it. `asked` = the caller's pick (the Studio's, through
    run_custom(quality=)); None = the job's run_spec.json, else FRONTIER_QUALITY as it is, else 7. A pick that differs
    from what an existing run_spec.json says is written there too (level(job) reads the file first — a CLI re-render
    with another level must not wear the old one); no file is created. Off (FRONTIER_QUALITY_DIAL=0): nothing is
    touched, 7. Returns the level."""
    if not on():
        return DEFAULT
    n = _clamp(asked)
    if n is None:
        n = level(job)
    elif job:
        f = Path(job) / "run_spec.json"
        try:
            spec = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(spec, dict) and _clamp(spec.get("quality")) != n:
                spec["quality"] = n
                f.write_text(json.dumps(spec, indent=1, default=str), encoding="utf-8")
        except (OSError, ValueError, TypeError):
            pass
    os.environ["FRONTIER_QUALITY"] = str(n)
    return n


_WIRED: dict = {}        # reader file -> (mtime_ns, the knobs it names)


def wired(root=None) -> set:
    """The knobs a render here really reads (READERS): their reader file names them ("selfreview_rounds" in
    gates/selfreview.py, ...). `root` = another Frontier folder (a test). Cached by each file's mtime."""
    base = Path(root) if root else Path(__file__).resolve().parent
    out = {k for k, rel in READERS.items() if rel is None}
    for rel in sorted({r for r in READERS.values() if r}):
        f = base / rel
        try:
            m = f.stat().st_mtime_ns
        except OSError:
            continue
        hit = _WIRED.get(str(f))
        if not hit or hit[0] != m:
            try:
                txt = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            hit = (m, {k for k, r in READERS.items() if r == rel and f'"{k}"' in txt})
            _WIRED[str(f)] = hit
        out |= hit[1]
    return out


def _hand_env(name: str) -> str:
    """The env var set by hand that decides knob `name` as its reader sees it (OVERRIDES; FRONTIER_FOOTAGE_EXPRESS:
    only a yes/no word; FRONTIER_CLAUDE_BUDGET_USD: anything but "auto"; the learn's budget also when AUTOSTYLE_LEARN
    by hand never researches), or ""."""
    env = OVERRIDES.get(name)
    raw = str(os.environ.get(env) or "").strip().lower() if env else ""
    if name == "footage_express":
        hit = raw in ("1", "true", "yes", "on") + _OFF
    elif name == "claude_budget_mult":
        hit = raw not in ("", "auto")
    else:
        hit = bool(raw)
    if not hit and name == "reflearn_budget_min" and str(os.environ.get("AUTOSTYLE_LEARN") or "").strip().lower() in (
            _OFF + ("library", "lib", "reuse")):
        return "AUTOSTYLE_LEARN"                                 # no research at all: its budget moves nothing
    return env if hit else ""


def by_hand(name: str) -> bool:
    """The knob `name` is decided by an env var set by hand (_hand_env) — the dial does not move it then."""
    return bool(_hand_env(name))


def _changes(t: str, root=None) -> list:
    """(knob, its value) of every wired knob tier `t` sets otherwise than High — High's knobs and the tier's own
    (Insane's creative levers are in no other tier: today's value there is the reader's default)."""
    w, prof, high = wired(root), {**PROFILES["high"], **PROFILES.get(t, {})}, PROFILES["high"]
    return [(k, prof.get(k)) for k in dict.fromkeys([*high, *PROFILES.get(t, {})])
            if k in w and prof.get(k) != high.get(k)]


def effects(t: str, root=None) -> list:
    """What tier `t` changes against High, its wired knobs only: [{knob, text, min}] (min = rough minutes it moves a
    fresh 20-min film, ODHAD). A knob whose env var is set by hand (by_hand) is no tier's change: the render follows
    the env var whatever the level."""
    out = []
    for k, v in _changes(t, root):
        e = None if by_hand(k) else _effect(k, v)
        if e:
            out.append({"knob": k, "text": e[0], "min": e[1]})
    return out


def held(t: str, root=None) -> list:
    """The env vars set by hand that keep tier `t` from changing what it would (effects() leaves those knobs out)."""
    return list(dict.fromkeys(_hand_env(k) for k, v in _changes(t, root) if by_hand(k) and _effect(k, v)))


def line(t: str, root=None) -> str:
    """The one line the Studio shows under a tier: what its time buys — only what a render here really does."""
    if t == "high":
        return "Every gate and review round, as Frontier has always made videos."
    ef = effects(t, root)
    if not ef:
        hv = held(t, root)
        if hv:
            return f"Renders like High here — what {LABELS.get(t, t)} changes is set by hand ({', '.join(hv)})."
        return f"Renders like High for now — what {LABELS.get(t, t)} changes comes with a later Frontier update."
    words = ", ".join(e["text"] for e in ef)
    return f"{_HEAD.get(t, LABELS.get(t, t))} — {words}.{_TAIL.get(t, '')}"


def time_mult(job=None, n: int = None, root=None) -> float:
    """How much longer (or shorter) than today's render this level takes — ROUGH (ODHAD from one measured film), said
    as an estimate: 1 + the minutes its wired knobs move a fresh 20-min film / REF_MIN. 1.0 for High."""
    try:
        t = tier(job, n)
        return round(max(0.2, 1.0 + sum(e["min"] for e in effects(t, root)) / REF_MIN), 2)
    except Exception:                                            # noqa: BLE001 - an estimate never breaks a page
        return 1.0


def describe(job=None, n: int = None) -> str:
    n = (_clamp(n) if n is not None else None) or level(job)
    return f"quality {n}/10 ({LABELS[NAMES[n]]})"


def headline(n: int) -> str:
    """The run log's one line for a level that is not 7: "Quality 3/10 (Fast): <what it changes>"."""
    t = tier(n=n)
    return f"Quality {_clamp(n) or DEFAULT}/10 ({LABELS[t]}): {line(t)}"


def studio_info(default=None) -> dict:
    """What the Studio's Quality pill shows (GET /api/channels "quality"): the tiers with their levels, their one line
    and their rough time multiplier (both from the wired knobs only; same_as_high: nothing it changes is read yet),
    this server's default level (`default`: the app's FRONTIER_QUALITY from its start, else 7) and whether the dial is
    on at all."""
    tiers, hand = [], {}
    for t in ORDER:
        lv = [k for k, v in NAMES.items() if v == t]
        ef = effects(t)
        hand.update(dict.fromkeys(held(t)))
        tiers.append({"key": t, "label": LABELS[t], "lo": min(lv), "hi": max(lv), "line": line(t),
                      "time_mult": time_mult(n=min(lv)), "effects": [e["text"] for e in ef],
                      "same_as_high": t != "high" and not ef})
    # by_hand: the env vars set by hand that decide a knob some tier would change (no tier promises it while set)
    return {"on": on(), "default": _clamp(default) or DEFAULT, "tiers": tiers, "by_hand": list(hand)}


# ── what a lower level left in the job folder ─────────────────────────────────────────────────────────────────────
RUNS_FILE = "quality_runs.json"      # <job>/: when an Express footage run / a library-look run of this job began


def _repick_on() -> bool:
    return (os.environ.get("FRONTIER_EXPRESS_REPICK") or "1").strip().lower() not in _OFF


def library_look(job=None) -> bool:
    """This video's ✨ look is learned the library way because of the dial (its level's autostyle_learn is "library",
    a reader of it is merged, AUTOSTYLE_LEARN is not set by hand): a look like that is never kept as the channel's
    look (stylereuse, c5_hooks.md H7) — a later video at High learns its own."""
    try:
        if by_hand("autostyle_learn"):
            return False
        return "autostyle_learn" in wired() and knob("autostyle_learn", job) == "library"
    except Exception:                                            # noqa: BLE001
        return False


def _runs(job: Path) -> dict:
    try:
        rec = json.loads((job / RUNS_FILE).read_text(encoding="utf-8"))
        return rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        return {}


def library_look_made(job, since: float) -> bool:
    """make_video.run_custom, right after the look is picked: did THIS run make the video's ✨ look the library way
    because of the dial (library_look)? Only when autostyle designed it now — job/auto_style.json written since `since`
    (the run's start), not the channel's look laid in by stylereuse (learned for an earlier title: auto "reused") and
    not a look a style learn researched ("learned" from "research"). A look kept from an earlier render is not made
    now. Noted in RUNS_FILE (the earliest such run, at `since`), so a later run at High or Insane says the look it
    keeps came from the library (reuse_notes). Returns whether it noted it. Never raises."""
    try:
        job = Path(job)
        if not library_look(job):
            return False
        look = job / "auto_style.json"
        if not look.is_file() or look.stat().st_mtime < float(since) - 2:      # exFAT keeps 2-s times
            return False
        st = json.loads(look.read_text(encoding="utf-8"))
        auto = st.get("auto") if isinstance(st, dict) and isinstance(st.get("auto"), dict) else {}
        g = auto.get("genome") if isinstance(auto.get("genome"), dict) else {}
        lr = g.get("learned") if isinstance(g.get("learned"), dict) else {}
        if auto.get("reused") or lr.get("from") == "research":
            return False
        rec = _runs(job)
        if rec.get("library_look_at") is None:
            rec["library_look_at"] = float(since)
            (job / RUNS_FILE).write_text(json.dumps(rec), encoding="utf-8")
        return True
    except Exception:                                            # noqa: BLE001 - a note, never worth the video
        return False


def reuse_notes(job, express: bool, n: int = None) -> list:
    """make_video.run_custom's start, after start_run: what an earlier, lower-level run of this job left that this run
    must not take as its own. Returns the lines for the run log.

    Footage: an Express run (Fast, or FRONTIER_FOOTAGE_EXPRESS=1) picks fewer clips, and youtube/clips.json + its
    clips.stamp do not say so — a later render of the same title at High would log "cached: N YouTube clips" and go
    out with the Fast footage. So an Express run notes when it began (the earliest one, in RUNS_FILE); the next run
    without Express whose youtube/clips.json was written since then makes clips.stamp disagree (youtube's cache check
    compares it whole), and its footage step picks again — a re-render may use its own moments again, so never-repeat
    holds. Clips that only an earlier High run picked (older than the Express run) are kept.
    FRONTIER_EXPRESS_REPICK=0: Express clips are reused as before.

    The look: a re-render keeps the look its first render gave it (job/auto_style.json, by design — Redo everything
    keeps it too). When a faster run made that look the library way (library_look_made noted it), a run that is not
    at a library tier says so once — deleting auto_style.json and style.txt in the job folder designs and learns one.
    Never raises."""
    out = []
    try:
        job = Path(job)
        f = job / RUNS_FILE
        rec = _runs(job)
        was = dict(rec)
        now = time.time()
        if express:
            rec.setdefault("express_at", now)
        elif rec.get("express_at") is not None:
            at = float(rec.pop("express_at"))
            clips, stamp = job / "youtube" / "clips.json", job / "youtube" / "clips.stamp"
            if _repick_on() and clips.is_file() and clips.stat().st_mtime >= at - 2:      # exFAT keeps 2-s times
                have = stamp.read_text(encoding="utf-8").strip() if stamp.is_file() else ""
                stamp.write_text((have + "\n" if have else "") + "picked the Express way — picked again without it",
                                 encoding="utf-8")
                out.append(f"footage: the clips on disk were picked the Express way (a faster run) — they are picked "
                           f"again at {describe(n=n)} (FRONTIER_EXPRESS_REPICK=0: keep them)")
        if not library_look(job) and rec.get("library_look_at") is not None:
            at = float(rec.pop("library_look_at"))
            look = job / "auto_style.json"
            if look.is_file() and look.stat().st_mtime >= at - 2:
                out.append(f"look: this video keeps the look its faster run gave it (from your style library, not "
                           f"learned for this title; Redo everything keeps it too) — to learn one at {describe(n=n)}, "
                           f"delete auto_style.json and style.txt in its job folder")
        if rec != was:
            if rec:
                f.write_text(json.dumps(rec), encoding="utf-8")
            else:
                f.unlink(missing_ok=True)
    except Exception:                                            # noqa: BLE001 - a note, never worth the video
        pass
    return out
