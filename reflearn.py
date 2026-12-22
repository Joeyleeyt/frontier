#!/usr/bin/env python3
"""reflearn.py — learn a title's style from a viral reference video of its niche (autostyle v22, "Let AI create the
style"), in about 20 minutes, the way the three hand runs of 2026-10-04 did it (autostyle2/build/v21/{ms,fbi,dubai}).

Robin, 2026-10-04: "když tam dá user ten title, tak uděláš rychle research na YouTube, najdeš nějaké virální video v tom
niche, podíváš se, jak to vypadalo, budeš na to mít třeba 20 minut, naučíš se ten styl a inspiruješ se tím." Fonts and
colours on the same templates are NOT a new style: the title gets its OWN motion graphics (a kit written for it), learned
from a reference that works on YouTube — the technique only, never the channel's name, logo or branding.

  0  library    Frontier/learned/<ref>/ (STYLE.md + meta.json {genre, niche_tags, fits, avoid, needs, threed_preset}
                + kit/): a reference of the title's OWN niche is reused in seconds (its kit copied into <job>/genkit/
                and re-addressed to this title and the creator's brief). Own niche = the title's first genre is the
                reference's genre AND the story shares one of its niche things (football, a league; spies, the KGB) —
                a genre label alone never reuses a kit; one channel's last 4 looks may use a reference once. The
                creator's brief decides too (brief_check): a channel it names is studied first, an axis it pinned
                must not clash, any other look brief is judged against STYLE.md by one small call (no answer = learn
                anew). A draft / off entry is listed but never picked; one that needs 3D only when the channel's 3D
                switch is on, one that needs archival film only for archive / mixed footage. A kit-less STYLE entry
                (fern_nocturne: a 3D preset + look keys) becomes <job>/genkit/look_overrides.json + genome wants. A
                language version reuses the reference its original learned from (or keeps an unlearned look).
  1  research   (<= 4 min) yt-dlp flat searches (youtube.ytdlp: cookies, js runtime), phrasings from the analysis and
                the creator's brief (a channel the brief names is studied first); long-form faceless documentaries
                whose views are far above their channel's norm; a video model glances at the first 90 s of the best 8
                (montages, presenters, podcasts out); Claude picks one and says why.
  2  watch      (<= 8 min) three sections only (the first ~3 min + two 45 s windows, <= 720p): cuts (youtube._cuts),
                mid-shot keyframes -> 4x4 contact sheets, 1 fps sheets over long uncut stretches (where the motion
                graphics live), a palette from full-range frames, the loudness envelope; ONE vision call -> a STYLE
                spec (signature edits with px / s / hex, fonts mapped to bundled cs/pl/de faces, pacing, footage,
                captions always at the bottom, sound, the lookreg.assets that match, the genome axes it wants).
                When YouTube refuses this machine ("Sign in to confirm you're not a bot"), the download (and a refused
                search) is tried once more through the residential proxy (YTDLP_PROXY_FALLBACK, as the footage cuts
                do); then a Gemini model watches the link itself and writes a shot-by-shot edit log; YouTube's
                thumbnail frames are the pictures.
  3  build      (<= 6 min) Claude writes kit.json + kit.js + look_overrides.json from the spec, the kit contract
                (kits.PAGE), one shipped learned kit as a worked example and the creator's brief.
  4  validate   (<= 3 min) headless Chromium, 3 frames of every scene type at 960x540 (Mac gate: memory level >= 40,
                >= 20 GB free, the shared render lock; a pod just runs) — else a node DOM-mock smoke test; JS errors,
                blank frames and clipped text -> one repair call; one vision critique (reference sheet vs ours) -> one
                patch call; the best valid version is kept, a type that still fails is left out of the kit.
                reflearn.RENDERER (optional) renders elsewhere (a RunPod pod for test runs: build/v22/reflearn/podcheck.py).
  5  wire       autostyle.make (AUTOSTYLE_LEARN, default on): <job>/genkit/ + the genome re-validated around the
                learned wants (around()): the kit's frame / grade / text / map / music axes live in the GENOME, never
                in look_overrides.json (split_axes), the brief's axes keep the design's choice (autostyle.brief_axes)
                and the identity repair leaves the learned axes alone; minutes and $ per step in
                <job>/reflearn/learn.json and the log; the new reference saved to the library. Any failure returns
                None: the video keeps the look it had (the creative kit / docgfx), a learn never fails a video; a
                title kit scene that throws in Chromium at render time is left out (kits._render_title_kit).
                learn.json says WHY a learn found nothing ("blocked", "failed", "retry", "access" — 2026-10-16): an
                ACCESS cause (YouTube refused, no video-model key, the render gate, the budget, the model calls) is
                tried again by autostyle.relearn_if_due on a later render once the cause may be gone.

Switches: AUTOSTYLE_LEARN = 1 (default) | 0 (off) | library (reuse only, no research) | fresh (research even when the
library fits). REFLEARN_BUDGET_MIN (22), REFLEARN_MODEL (the kit writer, default claude-opus-5-6, then the engine's
script model), REFLEARN_LIB_MIN (0.62, the library fit that is reused), REFLEARN_LOCK_WAIT_S (90),
REFLEARN_MIN_DISK_GB (20), REFLEARN_MIN_MEM_LEVEL (40), REFLEARN_LOCK_HELD=1 (the caller already holds the render lock;
a lock held by this job's own launcher, gpurun.py, is recognised by itself), REFLEARN_WATCH=remote (never download or
run ffmpeg here: the video model watches the link).
Speed 10-23 (Concorde: a 21.6-min learn that failed on a kit that never parsed): REFLEARN_FAILFAST (1) — kit.js is
linted against kits.PAGE before every check (lint_kit: a top-level `const parts`, Concorde's, becomes an assignment
only when a JS parser confirms the page redeclares it; REFLEARN_LINT=0 skips only the lint) and a page whose script
never ran fails at once instead of after the 45-s wait (REFLEARN_READY_S, 0: the wait after a page error that did not
stop the script); REFLEARN_REAL_CAUSE (1) — learn.json names the real cause, never _fallback's follow-on "budget" row
(so a kit that did not validate is not learned again on the next render), and a step skipped for lack of time (the kit
writer, the repair) records "budget" itself (a later render tries again); REFLEARN_MODEL=claude-sonnet-5 asks Sonnet
first (REFLEARN_BACKUP_WRITER=1: Opus as its backup writer, default 0: one writer, as before); REFLEARN_THINK_ROOM
(0) — extra max_tokens for a writer that cannot turn thinking off (Opus 5.5).

    python3 reflearn.py library                       the library and what each entry fits
    python3 reflearn.py seed                          copy tonight's three learned kits into the library (idempotent)
    python3 reflearn.py match "title" [--offline]     library scores for a title
    python3 reflearn.py match "title" --brief TEXT    ... and what the creator's brief allows
    python3 reflearn.py prove "title" --job DIR [--minutes N] [--brief TEXT] [--history FILE] [--pod NAME]
                                                      the whole "Let AI create the style" with learning, on a test job
                                                      (--pod: the engine's validate renders on a podcheck.py pod)
    python3 reflearn.py validate GENKIT_DIR [--out DIR]   render + check a kit folder (frames, sheet, report)
"""

import base64
import copy
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE / "learned"
KIT_DIR = HERE / "assets" / "kits"
FONT_DIRS = (HERE / "assets" / "fonts", HERE / "assets" / "kits" / "fonts")
VERSION = "1.1-reflearn"
WORK = "reflearn"                              # <job>/reflearn/: sheets, spec, kit versions, board, learn.json
GENKIT = "genkit"                              # = kits.GENKIT_DIR / autostyle.GENKIT

BUDGET_MIN = 22.0
STEP_MIN = {"library": 1.5, "research": 4.0, "watch": 8.0, "build": 6.5, "validate": 4.0}
LIB_MIN = 0.62
SECTION_S = (180.0, 45.0, 45.0)
MIN_REF_S, MAX_REF_S = 420, 4 * 3600
SHEET_W, SHEET_H = 384, 216                    # one cell of a 4x4 contact sheet (1536x864 sheet)
PRICES = {"opus": (4.0, 20.0), "sonnet": (3.0, 15.0), "haiku": (1.0, 5.0),   # $ / M tokens (input, output)
          "gemini": (0.5, 3.0)}
IMG_TOKENS = 1750
SEEDS = {   # tonight's hand-learned references (2026-10-04, wf_ba84536f-74a): library id -> (job slug, v21 folder)
    "business_brandglow": ("how-microsoft-swallowed-a-4-billion-ai-startup", "ms"),
    "espionage_void": ("the-fbi-agent-who-spied-for-moscow-for-22-years", "fbi"),
    "money_gulf_atlas": ("how-dubai-built-a-city-out-of-the-desert", "dubai"),
}
_LOCK = threading.Lock()
# why a learn stopped (learn.json "blocked", 2026-10-16): an ACCESS cause goes away once this computer has a key, a
# proxy or a free moment — autostyle.relearn_if_due then tries the title again on a later render; a CONTENT cause (no
# reference of the niche, a kit that did not validate) stays until the library holds a kit of the niche
ACCESS_KINDS = ("youtube_refused", "no_watch_key", "render_gate", "budget", "model_unavailable")
CONTENT_KINDS = ("no_reference", "not_watchable", "no_spec", "kit_invalid", "nothing_fits", "error")
FIX = {"youtube_refused": "YouTube refused this computer the reference video — a YouTube proxy (Models & Keys → YouTube "
                          "proxy) or a Gemini key (a video model then watches the link) lets a later render learn it",
       "no_watch_key": "no key for a video model that watches the reference — a Gemini key in Models & Keys lets a "
                       "later render learn it",
       "render_gate": "the computer was too busy to test the kit (memory, disk or another render) — a later render "
                      "tries again",
       "budget": "the learning time ran out — a later render tries again",
       "model_unavailable": "the model calls failed (a provider down or out of credits) — a later render tries again"}
_REFUSED_RX = re.compile(r"not a bot|sign in to confirm|cookies|429|too many requests", re.I)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# small tools
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _envf(name: str, default: float) -> float:
    try:
        return float(_env(name) or default)
    except ValueError:
        return default


def mode() -> str:
    """AUTOSTYLE_LEARN: "on" (default), "off", "library" (reuse only) or "fresh" (research even when the library fits)."""
    import quality                    # the Quality dial: Fast/Balanced = library, High as before, Insane on (env wins)
    v = str(quality.env_or_knob("AUTOSTYLE_LEARN", "autostyle_learn", None, "1")).strip().lower()
    if v in ("0", "false", "off", "no"):
        return "off"
    if v in ("library", "lib", "reuse"):
        return "library"
    if v in ("fresh", "force", "research"):
        return "fresh"
    return "on"


def enabled() -> bool:
    return mode() != "off"


def _slug(s: str, n: int = 40) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:n].strip("-") or "x"


def _json_obj(text):
    """The first JSON object in a reply (fences and prose tolerated), or {}."""
    if isinstance(text, dict):
        return text
    raw = re.sub(r"```(?:json)?", "", str(text or ""))
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", raw):
        try:
            val, _ = dec.raw_decode(raw, m.start())
        except ValueError:
            continue
        if isinstance(val, dict):
            return val
    return {}


def _json_with(text, key: str) -> dict:
    """Like _json_obj, but the object must carry `key` — a reply whose JSON holds JS code (edits) often breaks on one
    escape ("\\d" in a regex), and _json_obj then returns the first INNER object (an edit) instead of the reply
    (proof 18:30: critique None/10). Tries the reply, then the reply with lone backslashes doubled, then rebuilds it
    field by field (score / verdict by pattern, lists and edits object by object)."""
    raw = re.sub(r"```(?:json|js|javascript)?", "", str(text or ""))
    dec = json.JSONDecoder()
    fixed = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", raw)
    for src in (raw, fixed):
        for m in re.finditer(r"\{", src):
            try:
                val, _ = dec.raw_decode(src, m.start())
            except ValueError:
                continue
            if isinstance(val, dict) and key in val:
                return val
    out = {}
    for src in (raw, fixed):
        m = re.search(r'"score"\s*:\s*(\d+(?:\.\d+)?)', src)
        if m and "score" not in out:
            out["score"] = float(m.group(1)) if "." in m.group(1) else int(m.group(1))
        m = re.search(r'"verdict"\s*:\s*"((?:[^"\\]|\\.)*)"', src)
        if m and "verdict" not in out:
            out["verdict"] = m.group(1)[:400]
        m = re.search(r'"problems"\s*:\s*\[', src)
        if m and "problems" not in out:
            try:
                out["problems"] = dec.raw_decode(src, m.end() - 1)[0]
            except ValueError:
                pass
        if "edits" not in out:
            eds = []
            for m in re.finditer(r'\{\s*"find"', src):
                try:
                    v, _ = dec.raw_decode(src, m.start())
                except ValueError:
                    continue
                if isinstance(v, dict) and "find" in v:
                    eds.append(v)
            if eds:
                out["edits"] = eds
    return out


def _strs(v, n: int = 10, w: int = 80) -> list:
    out = []
    for x in v if isinstance(v, list) else []:
        if isinstance(x, (str, int, float)) and str(x).strip():
            out.append(str(x).strip()[:w])
    return out[:n]


def _write(p: Path, data, binary: bool = False) -> Path:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    if binary:
        tmp.write_bytes(data)
    else:
        tmp.write_text(data if isinstance(data, str) else json.dumps(data, indent=1, ensure_ascii=False),
                       encoding="utf-8")
    tmp.replace(p)
    return p


def _read_json(p: Path) -> dict:
    try:
        v = json.loads(Path(p).read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def _font_file(name: str) -> Path:
    for d in FONT_DIRS:
        if (d / name).is_file():
            return d / name
    return None


def _font_ok(name: str) -> bool:
    """A bundled face with every Czech, Polish and German letter (lookreg.fonts; unknown = trusted when it exists)."""
    if not _font_file(name):
        return False
    try:
        from lookreg import fonts as F
        row = next((r for r in F.load().get("fonts") or [] if Path(str(r.get("file") or "")).name == name), None)
        return row is None or not row.get("latin_only")
    except Exception:                                           # noqa: BLE001
        return True


class Clock:
    """Minutes and $ per step (the learn's own log): steps with their wall time, every model call with its estimated
    tokens and price (cash = what the provider bills; api = what the same call costs on Anthropic's API)."""

    def __init__(self, budget_min: float, log=print):
        self.t0 = time.time()
        self.budget = budget_min * 60.0
        self.log = log or print
        self.steps, self.calls = {}, []
        self._cur, self._t = None, 0.0
        self.blocked = []          # [{"kind", "why"}] what stopped the learn (ACCESS_KINDS / CONTENT_KINDS)
        self.fails = 0             # model calls that raised (a provider down, no credits)
        self.lib_best = 0.0        # the best library fit for the title (learn.json "access")

    def block(self, kind: str, why: str = "", then: bool = False) -> None:
        """Record why the learn could not go on (one row per kind, the first reason kept). `then`: a row that only
        follows from an earlier one (_fallback's "no time left for a library fallback" after a kit that did not
        validate) — failure() never takes it for the cause (speed 10-23, Fr-P3). A step the budget skipped (the kit
        writer, the repair) blocks "budget" itself, before its content row: the time is the cause then."""
        if not any(b["kind"] == kind for b in self.blocked):
            row = {"kind": kind, "why": re.sub(r"\s+", " ", str(why or "")).strip()[:240]}
            if then:
                row["then"] = True
            self.blocked.append(row)

    def left(self) -> float:
        return self.budget - (time.time() - self.t0)

    def step(self, name: str):
        self.end()
        self._cur, self._t = name, time.time()

    def step_end(self, margin_s: float = 0.0) -> float:
        """Epoch s when the current step's budget (STEP_MIN, + margin) or the whole budget runs out, whichever first."""
        own = (self._t + STEP_MIN.get(self._cur or "", 5.0) * 60.0 + margin_s) if self._cur else time.time() + 300
        return min(own, self.t0 + self.budget)

    def end(self):
        if self._cur:
            self.steps[self._cur] = round(self.steps.get(self._cur, 0.0) + (time.time() - self._t) / 60.0, 2)
        self._cur = None

    def cost(self, step: str, model: str, provider: str, chars_in: int, chars_out: int, images: int = 0,
             tokens_in: int = 0) -> float:
        m = str(model or "").lower()
        pin, pout = next((v for k, v in PRICES.items() if k in m), PRICES["sonnet"])
        tin, tout = chars_in / 3.6 + images * IMG_TOKENS + tokens_in, chars_out / 3.4
        api = (tin * pin + tout * pout) / 1e6
        prov = str(provider or "").lower()
        cash = 0.0 if prov == "claudecode" else api * (0.45 if prov == "kie" else _envf("REFLEARN_OPENLUX_RATIO", 1.0)
                                                         if prov == "openlux" else
                                                         _envf("REFLEARN_OPENLUX_GEMINI_RATIO", 0.07)
                                                         if prov == "openlux-gemini" else 1.0)
        self.calls.append({"step": step, "model": model, "provider": prov, "tokens_in": int(tin),
                           "tokens_out": int(tout), "images": images, "usd": round(cash, 4), "usd_api": round(api, 4)})
        return cash

    def report(self) -> dict:
        self.end()
        per = {}
        for c in self.calls:
            p = per.setdefault(c["step"], {"usd": 0.0, "usd_api": 0.0, "calls": 0})
            p["usd"] = round(p["usd"] + c["usd"], 4)
            p["usd_api"] = round(p["usd_api"] + c["usd_api"], 4)
            p["calls"] += 1
        return {"minutes": dict(self.steps), "total_min": round((time.time() - self.t0) / 60.0, 2),
                "cost": per, "total_usd": round(sum(c["usd"] for c in self.calls), 4),
                "total_usd_api": round(sum(c["usd_api"] for c in self.calls), 4), "calls": self.calls}


def _bounded_map(fn, items: list, workers: int, until: float, missing) -> list:
    """[fn(x) for x in items] in a thread pool, but never waiting past `until` (epoch s): an item still running then
    gives missing(x) and its thread is left to finish on its own (each call has its own timeout)."""
    from concurrent.futures import wait as _wait
    items = list(items)
    if not items:
        return []
    ex = ThreadPoolExecutor(max_workers=max(1, min(workers, len(items))))
    try:
        futs = [ex.submit(fn, x) for x in items]
        _wait(futs, timeout=max(1.0, until - time.time()))
        out = []
        for x, f in zip(items, futs):
            try:
                out.append(f.result(timeout=0) if f.done() else missing(x))
            except Exception:                                   # noqa: BLE001
                out.append(missing(x))
        return out
    finally:
        ex.shutdown(wait=False, cancel_futures=True)


def _provider_used(engine, explicit: str = "") -> str:
    p = str(explicit or getattr(engine, "CLAUDE_PROVIDER", "") or "").lower()
    if not explicit and p in (getattr(engine, "_DEAD_PROVIDERS", set()) or set()):
        p = str(getattr(engine, "CLAUDE_FALLBACK", "") or "anthropic").lower()
    if p == "anthropic" and str(getattr(engine, "CLAUDE_RELAY", "") or "").lower() == "openlux":
        p = "openlux"
    return p


def _ask(engine, clock: Clock, step: str, prompt: str, model: str = None, max_tokens: int = 8000,
         tries: int = 1) -> str:
    """One text call through the engine's Claude (its provider and fallback); "" on failure (never raises)."""
    model = model or getattr(engine, "UTILITY_MODEL", None) or getattr(engine, "SCRIPT_MODEL", "claude-sonnet-5")
    for k in range(max(1, tries)):
        try:
            out = engine.claude(prompt, model, max_tokens=max_tokens)
        except (Exception, SystemExit) as e:                    # noqa: BLE001 - claude() exits when all providers fail
            clock.log(f"  learn: {step} call failed — {type(e).__name__}: {str(e)[:140]}")
            clock.fails += 1
            out = ""
        if out:
            clock.cost(step, model, _provider_used(engine), len(prompt), len(out))
            return out
    return ""


def _see(engine, clock: Clock, step: str, prompt: str, images: list, max_tokens: int = 6000) -> str:
    """One vision call (make_video.claude_vision: Claude Code reads the files, else the Anthropic API); "" on failure."""
    imgs = [str(p) for p in images if p and Path(p).is_file()][:10]
    try:
        out = engine.claude_vision(prompt, imgs, max_tokens=max_tokens)
    except (Exception, SystemExit) as e:                        # noqa: BLE001
        clock.log(f"  learn: {step} vision call failed — {type(e).__name__}: {str(e)[:140]}")
        clock.fails += 1
        return ""
    prov = "claudecode" if str(getattr(engine, "CLAUDE_PROVIDER", "")).lower() == "claudecode" else \
        _provider_used(engine, "anthropic")
    model = getattr(engine, "CC_MODEL", "sonnet") if prov == "claudecode" else getattr(engine, "SCRIPT_MODEL", "")
    clock.cost(step, model, prov, len(prompt), len(out or ""), len(imgs))
    return out or ""


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# 0 — the library
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def library() -> list:
    """Every reference in Frontier/learned/ that carries a meta.json (the channel-copier studies without one are left
    alone): [{id, dir, status, niche_tags, fits, avoid, needs, threed_preset, kit (path or ""), ...}]."""
    out = []
    if not LIB.is_dir():
        return out
    for d in sorted(LIB.iterdir()):
        if not d.is_dir() or d.name.startswith((".", "_")):
            continue
        m = _read_json(d / "meta.json")
        if not m:
            continue
        m = dict(m)
        m["id"] = str(m.get("id") or d.name)
        m["dir"] = str(d)
        kj = d / "kit" / "kit.json"
        m["kit"] = str(kj) if kj.is_file() and (d / "kit" / "kit.js").is_file() else ""
        m["status"] = str(m.get("status") or "ok").lower()
        out.append(m)
    return out


def style_entry(entry: dict) -> bool:
    """A library reference without a graphics kit that carries a whole look instead (fern_nocturne: a 3D preset +
    look keys): reused as look_overrides + genome wants, never as a kit."""
    return not entry.get("kit") and (bool(entry.get("threed_preset")) or isinstance(entry.get("keys"), dict))


def style_overrides(keys: dict) -> dict:
    """meta.json "keys" {"look.a.b": value} -> look_overrides.json {"a": {"b": value}} (the engine checks every id)."""
    out = {}
    for k, v in (keys or {}).items():
        path = [p for p in str(k).split(".") if p]
        if path[:1] == ["look"]:
            path = path[1:]
        if not path:
            continue
        node = out
        for p in path[:-1]:
            node = node.setdefault(p, {}) if isinstance(node.get(p, {}), dict) else node
        if isinstance(node, dict):
            node[path[-1]] = copy.deepcopy(v)
    return out


def _title_tags(an: dict) -> set:
    """What a reference is matched against: genres, tones, the footage reality, decade / era words and the story's
    motif / noun words."""
    tags = set()
    for k in ("genre", "tone"):
        tags |= {str(x).lower() for x in an.get(k) or []}
    if an.get("tragedy"):
        tags.add("tragedy")
    if an.get("footage_reality"):
        tags.add(str(an["footage_reality"]))
    ys = [int(y) for y in re.findall(r"(1[5-9]\d\d|20[0-4]\d)", str(an.get("era") or ""))]
    if ys:
        tags.add("modern" if min(ys) >= 2000 else "cold_war" if 1946 <= min(ys) <= 1991 and max(ys) <= 1995 else
                 "ww2" if 1930 <= min(ys) <= 1945 else "history_old" if max(ys) < 1900 else "twentieth")
    for k in ("motifs", "nouns", "places", "brands"):
        for x in an.get(k) or []:
            tags |= {w for w in re.findall(r"[a-z]{4,}", str(x).lower())}
    return tags


def _job_3d(engine, channel: str, job=None) -> bool:
    """Whether this job will draw 3D scenes, as far as it is known when the look is designed: the 3d channel, the
    channel's own "3D scenes" switch (features.resolve: offered + on by default, the engine able to render it) or
    AUTOSTYLE_LEARN_3D=1. The Options tick of one job is resolved after the look (make_video._apply_features), so a job
    that turns 3D off later keeps a 3D look's grade and archive keys but draws no 3D scene."""
    try:
        if _env("AUTOSTYLE_LEARN_3D") in ("1", "on", "true"):
            return True
        try:                                    # one answer for the whole look: the job's own Options tick counts
            import autostyle as _as
            return bool(_as.job_3d(engine, channel, job))
        except Exception:                       # noqa: BLE001 - autostyle unavailable: the channel's switch
            pass
        if channel == "3d":
            return True
        info = (getattr(engine, "STYLE_INFO", {}) or {}).get(channel) or {}
        try:
            import features as _F
            return bool(_F.resolve(info, None).get("threed"))
        except Exception:                                       # noqa: BLE001 - read the lists by hand
            f = info.get("features") if isinstance(info.get("features"), dict) else {}
            offered = f.get("offered") if isinstance(f.get("offered"), list) else []
            on = f.get("on") if isinstance(f.get("on"), list) else offered
            return "threed" in offered and "threed" in on
    except Exception:                                           # noqa: BLE001
        return False


def _recent_refs(channel: str, slug: str) -> list:
    """The library refs the channel's last looks were learned from (anti-repeat: variety is Robin's taste too)."""
    try:
        import autostyle
        h = autostyle.load_history()
        out = []
        for e in autostyle.recent(channel, exclude_slug=slug, n=4):
            g = ((h.get("genomes") or {}).get(e.get("slug")) or {}).get("genome") or {}
            r = (g.get("learned") or {}).get("ref") if isinstance(g, dict) else ""
            if r:
                out.append(r)
        return out
    except Exception:                                           # noqa: BLE001
        return []


# words that say nothing about a niche (a "league title" is football, a "title" alone is not)
_GENERIC = {"story", "stories", "history", "historic", "historical", "life", "world", "film", "films", "documentary", "true",
            "title", "titles", "against", "about", "people", "great", "biggest", "greatest", "famous", "inside",
            "secret", "secrets", "power", "money", "case", "rise", "fall", "how", "why", "who", "what", "when", "the",
            "nostalgia", "nostalgic", "modern", "classic", "years", "year", "time", "times", "photo", "photos",
            "archive", "archival", "footage", "recap", "season", "underdog", "odds", "team", "lower", "third", "prints",
            "day", "days", "new", "old", "big", "one", "first", "last", "against", "billion", "million", "deal",
            # style words: what a reference LOOKS like is never its niche (a "film dust" tag must not match the Dust Bowl)
            "vintage", "grade", "graded", "grading", "cold", "warm", "light", "leak", "leaks", "dust", "projection",
            "16mm", "8mm", "35mm", "minimal", "minimalist", "readout", "data", "photography", "photograph", "testimony",
            "cinematic", "analog", "analogue", "vhs", "texture", "retro", "noir", "collage", "typography", "motion",
            "graphic", "graphics", "edit", "editing", "style", "look", "palette", "tone", "glow", "grain", "dark",
            "moody", "clean", "bold", "kinetic", "slam", "caption", "captions", "lower", "keyline", "hairline"}


def _stem(w: str) -> str:
    w = w.lower()
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def _story_words(an: dict, title: str = "") -> set:
    """The story's own words (title, motifs, nouns, places, brands, people), stemmed: what a niche tag must hit."""
    txt = " ".join([str(title or "")] + [str(x) for k in ("motifs", "nouns", "places", "brands", "people")
                                         for x in (an.get(k) or [])]
                   + [str(an.get(k) or "") for k in ("main_person", "first_place", "vibe")])
    out = {_stem(w) for w in re.findall(r"[a-z0-9]{3,}", _slug(txt, 4000).replace("-", " "))}
    ys = [int(y) for y in re.findall(r"(1[5-9]\d\d|20[0-4]\d)", str(an.get("era") or ""))]
    if ys and 1933 <= min(ys) and max(ys) <= 1946:
        out |= {"ww2", "wwii", "nazi"}
    if ys and 1946 <= min(ys) and max(ys) <= 1991:
        out.add("cold")                                 # a "cold war" tag (war itself is a genre name)
    return out


def _tag_words(tag: str) -> list:
    """The niche words of one tag ("premier league" -> premier, league; "sports biography" -> none: genre names)."""
    try:
        from autostyle import GENRES, TONES
    except Exception:                                           # noqa: BLE001
        GENRES, TONES = (), ()
    skip = set(GENRES) | set(TONES) | _GENERIC | {"sport", "sports", "crime", "biograph"}
    return [_stem(w) for w in re.findall(r"[a-z0-9]{3,}", _slug(tag, 80).replace("-", " "))
            if w not in skip and _stem(w) not in skip]


def niche_hits(entry: dict, an: dict, title: str = "") -> list:
    """The entry's niche tags this story really shares (every niche word of a tag among the story's words). Genre
    names never count: two films are of one niche when they share its THINGS (football, a league, a stadium; spies,
    the KGB, a mole), not a genre label."""
    words = _story_words(an, title)
    out = []
    for t in entry.get("niche_tags") or []:
        tw = _tag_words(str(t))
        if tw and all(w in words for w in tw):
            out.append(str(t))
    return out


def _primary(entry: dict) -> str:
    return str(entry.get("genre") or (entry.get("fits") or [""])[0] or "").lower()


def score(entry: dict, an: dict, job_3d: bool = False, title: str = "", recent_refs=()) -> tuple:
    """(fit 0..1 or -1 = never, why) of a library reference for a title's analysis.
    v22 fix: a reference is reused only for its OWN niche — the title's first genre is the genre the reference was
    learned for (0.5; its other fits 0.2-0.35) AND the story shares at least one of its niche tags' things (0.1 each,
    <= 0.3); a tone in common 0.1. Without a shared niche thing a reference scores <= 0.3 (never reused, not even as
    the fallback). The channel's last 4 looks: one use of it -0.2, two = never (Robin: variety)."""
    st = entry.get("status", "ok")
    if st in ("draft", "rejected", "off"):
        return -1.0, f"status {st}"
    if not entry.get("kit") and not style_entry(entry):
        return -1.0, "no kit"
    needs = entry.get("needs") if isinstance(entry.get("needs"), dict) else {}
    if needs.get("threed") and not job_3d:
        return -1.0, "needs 3D (the job's 3D is off)"
    if needs.get("archival") and an.get("footage_reality") not in ("archive", "mixed"):
        return -1.0, "needs real archival film of the story"
    geo = needs.get("geo") if isinstance(needs.get("geo"), dict) else None
    places = " ".join(str(x) for x in (an.get("places") or []) + [an.get("first_place") or ""]).lower()
    if geo and not any(str(w).lower() in places for w in geo.get("any") or []):
        return -1.0, f"its kit draws {geo.get('name') or 'one region'} only"
    tslug = _slug(title, 80)
    if tslug and tslug in [str(x) for x in entry.get("titles") or []]:
        return 1.0, "learned for this very title (a language version)"
    genres = [str(x).lower() for x in an.get("genre") or []]
    avoid = {str(x).lower() for x in entry.get("avoid") or []}
    if set(genres[:2]) & avoid or (an.get("tragedy") and "tragedy" in avoid):
        return -1.0, f"avoids {', '.join(sorted((set(genres[:2]) | {'tragedy'}) & avoid))}"
    fits = [str(x).lower() for x in entry.get("fits") or []]
    prim, g0 = _primary(entry), (genres[0] if genres else "")
    if g0 and g0 == prim:
        gfit = 0.5
    elif prim in genres and g0 in fits:
        gfit = 0.35
    elif prim in genres:
        gfit = 0.25
    elif g0 in fits:
        gfit = 0.2
    else:
        gfit = 0.0
    hits = niche_hits(entry, an, title)
    need = 2 if str(entry.get("kind") or "") == "reflearn" else 1     # a model-written tag list asks for two things
    tones = {str(x).lower() for x in an.get("tone") or []}
    tone_fit = 0.1 if tones & {str(x).lower() for x in entry.get("tones") or []} else 0.0
    s = min(1.0, gfit + min(0.3, 0.1 * len(hits)) + tone_fit)
    why = f"genre {g0 or '-'} vs its {prim or '-'} (fits {fits[:5]}); niche {hits[:5] or 'nothing in common'}"
    if len(hits) < need:
        s = min(s, 0.3)                                  # same genre label, another world (a football kit for Jobs)
        if hits:
            why += f" (one shared thing; this auto-learned entry needs {need})"
    rr = list(recent_refs or [])
    n_used = rr.count(entry.get("id"))
    if n_used >= 2:
        return -1.0, f"already the style of {n_used} of the channel's last {len(rr)} looks (variety)"
    if n_used:
        s -= 0.2
        why += "; used by one of the channel's last looks (-0.2)"
    return round(max(0.0, s), 3), why


def match(an: dict, title: str = "", engine=None, channel: str = "documentary", job=None) -> list:
    """[(score, why, entry)] best first."""
    j3 = _job_3d(engine, channel, job) if engine is not None else False
    rr = _recent_refs(channel, _slug(title, 80)) if engine is not None else []
    rows = [(score(e, an, j3, title, rr) + (e,)) for e in library()]
    return sorted(rows, key=lambda r: -r[0])


# ── the creator's brief on the library path (v22 fix: "make sure to use the extra instructions ... it's like a prompt")
# a stored kit is reused only when the brief allows it: a channel the brief names is studied first (unless the entry
# was learned from it), an axis the brief pinned must not clash with the entry's look, and any other look brief is
# judged against the entry's STYLE.md by one small call (no call, no reuse: the research learns with the brief)
LOOK_AXES = (("frame", ("fx", "frame")), ("grade", ("fx", "grade")), ("push", ("fx", "push")),
             ("glow", ("textfx", "glow", "family")), ("text_hero", ("textfx", "hero")),
             ("text_label", ("textfx", "label")), ("placement", ("textfx", "placement")),
             ("map_look", ("maps", "look")), ("sat_grade", ("maps", "sat_grade")),
             ("spot_ground", ("photofx", "spot_ground")), ("entrance", ("photofx", "entrance")),
             ("object_label", ("photofx", "label")), ("textcut", ("photofx", "textcut_style", "id")),
             ("headline_skin", ("headlines", "skin")), ("music_vibe", ("sound", "vibe")),
             ("sfx_flavor", ("sound", "sfx_flavor")), ("threed_preset", ("threed", "preset")))
_FOLLOW = ((("maps", "skin"), "map_look"), (("fx", "grade_acts"), "grade"))   # keys that go with an axis
_NAME_MARK = (r"(?:\blike\b|\bstyle of\b|\binspired by\b|\bsimilar to\b|\bin the vein of\b|\bà la\b|\ba la\b|"
              r"\bfollow(?:ing)?\b|\bve stylu\b|\bpo vzoru\b|\bjako (?:u|má|dělá|dělá to)\b|\bim stil(?: von)?\b|"
              r"\bw stylu\b|\bwie bei\b)")
_NOT_NAMES = {"vhs", "crt", "tv", "hd", "4k", "imax", "b&w", "a", "an", "the", "this", "that", "my", "our", "it",
              "old", "real", "super", "kodak", "polaroid", "instagram", "tiktok", "youtube", "apple"}


def _get(d, path):
    for p in path:
        if not isinstance(d, dict) or p not in d:
            return None
        d = d[p]
    return d


def _pop(d, path) -> None:
    """Remove d[path] (in place) and the dicts it leaves empty."""
    if not isinstance(d, dict):
        return
    if len(path) == 1:
        d.pop(path[0], None)
        return
    sub = d.get(path[0])
    if isinstance(sub, dict):
        _pop(sub, path[1:])
        if not sub:
            d.pop(path[0], None)


def split_axes(lo: dict) -> tuple:
    """(look_overrides without the genome's axes, {axis: id} they held). A learned kit's frame / grade / text devices /
    map look / music ... belong to the GENOME (reflearn.around() builds it around them, the brief's pins and the
    identity repair still decide): laid on afterwards by look_overrides.json they would overrule both (review 10-04:
    the log said film_gate, the render used the kit's full frame)."""
    lo = copy.deepcopy(lo) if isinstance(lo, dict) else {}
    wants = {}
    for ax, path in LOOK_AXES + (("glow", ("fx", "glow")), ("music_vibe", ("music", "vibe"))):   # + writers' aliases
        v = _get(lo, path)
        if isinstance(v, str) and v.strip():
            wants.setdefault(ax, v.strip())
        _pop(lo, path)
    for path, _ax in _FOLLOW:
        _pop(lo, path)
    return lo, wants


def _strip_axes_file(folder: Path) -> dict:
    """split_axes() on <folder>/look_overrides.json in place; returns the axes it held."""
    f = Path(folder) / "look_overrides.json"
    if not f.is_file():
        return {}
    lo, wants = split_axes(_read_json(f))
    if wants:
        _write(f, lo)
    return wants


def entry_look(entry: dict) -> dict:
    """{axis: id} a library reference brings: its spec's genome wants, then its kit's look_overrides axes, then a
    style entry's keys (fern_nocturne)."""
    d = Path(entry.get("dir") or "")
    out = {}
    out.update({k: v for k, v in ((_read_json(d / "spec.json").get("genome_wants") or {}).items()) if isinstance(v, str)})
    lo = _read_json(d / "kit" / "look_overrides.json") if entry.get("kit") else style_overrides(entry.get("keys") or {})
    for ax, v in split_axes(lo)[1].items():
        out.setdefault(ax, v)
    if entry.get("threed_preset"):
        out.setdefault("threed_preset", str(entry["threed_preset"]))
    return out


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _slug(s, 200))


def ref_key(name: str) -> str:
    """A channel's name as a short hash (the library remembers WHICH channel taught a style without storing its name
    where the kit could show it)."""
    a = _alnum(name)
    return hashlib.sha1(a.encode("utf-8")).hexdigest()[:12] if len(a) >= 3 else ""


def named_reference(pins: dict) -> str:
    """The channel / creator / film the creator's brief names as the look to follow: lookreg.brief's known references
    ("Johnny Harris", "LEMMiNO" ...), else a capitalised name after "like / in the style of / inspired by / ve stylu ..."
    or before "-style" in the brief or in the model's reading of it. "" when none."""
    p = pins if isinstance(pins, dict) else {}
    if str(p.get("reference") or "").strip():
        return str(p["reference"]).strip()[:80]
    texts = [str(p.get("text") or ""), str(p.get("look") or "")] + [str(x) for x in p.get("must") or []]
    name_rx = r"((?:[A-Z0-9][\w'’.&-]*|of|the|de|von)(?:\s+(?:[A-Z0-9][\w'’.&-]*|of|the|de|von)){0,3})"
    for t in texts:
        for m in list(re.finditer("(?i:" + _NAME_MARK + r"\s+(?:the\s+|an?\s+)?)" + name_rx, t)) + \
                list(re.finditer(name_rx + r"(?i:[-\s](?:style|styled|esque)\b)", t)):
            words = re.sub(r"[’']s$", "", m.group(m.lastindex).strip(" .,'’")).split()
            while words and words[0].lower() in _NOT_NAMES | {"of", "de", "von"}:
                words = words[1:]                          # "a Vox-style doc" -> Vox
            while words and words[-1].lower() in {"of", "the", "de", "von"}:
                words = words[:-1]
            n = " ".join(words)
            if not words or all(w.lower() in _NOT_NAMES for w in words):
                continue
            if not any(c.isupper() for c in n) or len(_alnum(n)) < 3:
                continue
            return n[:80]
    return ""


def _entry_ref_keys(entry: dict) -> set:
    keys = {str(entry.get("channel_key") or "")}
    for s in (str(entry.get("reference") or "").split(" — ")[0], str(entry.get("channel") or "")):
        if s and not entry.get("channel_hidden"):
            keys.add(ref_key(s))
    return {k for k in keys if k}


BRIEF_FIT_PROMPT = """A creator wrote these extra instructions for ONE documentary, "[TITLE]" — they are the
highest-priority input of its look:
\"\"\"[BRIEF]\"\"\"
What the code read from them: [PINS]

A graphics style learned earlier from another film of the same niche could be reused for this film as it is (its kit
code does not change; only its example texts are rewritten for the new story). The style:
[STYLE]
Its look axes: [AXES]

Does this style, as it is, give the film the LOOK and SOUND the instructions ask for, with nothing in it that the
instructions rule out or contradict (colours, type, devices, textures, mood, music)? Wishes about the CONTENT (what to
say or show) never decide this. When in doubt, answer false: a new style is then learned with the instructions in mind.
Return ONE JSON object: {"fits": true or false, "why": "one sentence"}"""


def brief_check(entry: dict, an: dict, title: str = "", engine=None, clock: "Clock" = None,
                judge: bool = True) -> tuple:
    """(may this library reference be reused under the creator's brief?, why). No brief -> yes. A brief that only asks
    for content -> yes (the re-addressed examples follow it). The brief names a channel -> only the entry learned from
    it. A pinned axis that clashes with the entry's look -> no. Any other look brief -> one small judging call when
    `judge` (no answer = no), else yes."""
    pins = an.get("brief") if isinstance(an.get("brief"), dict) else {}
    if not str(pins.get("text") or "").strip():
        return True, "no brief"
    if pins.get("sha") and pins["sha"] in (entry.get("briefs") or []):
        return True, "learned for this very brief"
    named = named_reference(pins)
    if named:
        if ref_key(named) in _entry_ref_keys(entry):
            return True, f"learned from {named}, the reference the brief names"
        if judge:
            return False, f"the brief names {named} as the look to follow — the research studies it first"
    try:
        import autostyle
        governed = autostyle.brief_axes(an)
    except Exception:                                           # noqa: BLE001
        governed = {k: "pinned" for k in (pins.get("wants") or {})}
    if not pins.get("about_look") and not governed:
        return True, "the brief asks for content only (the examples follow it)"
    look = entry_look(entry)
    clash = [f"{ax} {v} (the style has {look[ax]})" for ax, v in (pins.get("wants") or {}).items()
             if look.get(ax) and look[ax] != v]
    if clash:
        return False, "the brief pins " + "; ".join(clash)
    if not judge:
        return True, "no axis the brief pinned clashes with it"
    if engine is None or clock is None:
        return False, "the brief describes a look and nothing can judge the stored style against it"
    style = ""
    try:
        style = (Path(entry.get("dir") or "") / "STYLE.md").read_text(encoding="utf-8")[:2600]
    except OSError:
        style = str(entry.get("style_name") or entry.get("id"))
    try:
        import autostyle
        pins_line = autostyle._brief_line(pins)
    except Exception:                                           # noqa: BLE001
        pins_line = ", ".join(f"{k}={v}" for k, v in (pins.get("wants") or {}).items()) or "-"
    raw = _ask(engine, clock, "library", BRIEF_FIT_PROMPT.replace("[TITLE]", title)
               .replace("[BRIEF]", str(pins.get("text") or "")[:1500]).replace("[PINS]", pins_line[:400])
               .replace("[STYLE]", style).replace("[AXES]", json.dumps(look)[:600]), max_tokens=600)
    j = _json_obj(raw)
    why = str(j.get("why") or "")[:200]
    if j.get("fits") is True:
        return True, "judged to serve the brief" + (f": {why}" if why else "")
    return False, ("the brief asks for a look this style does not have" + (f": {why}" if why else "")
                   if j else "the brief describes a look and the judging call gave no answer")


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# 1 — research
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
BROADCAST = re.compile(r"\b(national geographic|nat geo|bbc|cnn|nbc|abc news|cbs|fox news|pbs|discovery|history channel|"
                       r"smithsonian|channel 4|itv|dw documentary|vice|60 minutes|cnbc|bloomberg|reuters|al jazeera|"
                       r"sky news|netflix|hbo|espn|nfl|nba|fifa|uefa)\b", re.I)
NOT_DOC = re.compile(r"#shorts|\breaction\b|\breacts?\b|podcast|\blive ?stream|\bfull episode\b|\bs\d+\s*e\d+\b|"
                     r"\bepisode \d+\b|\blyrics\b|\btrailer\b|\bcompilation\b|\bmovie\b|\bfull film\b|\bnews\b", re.I)


def _ytdlp(vid: str = "") -> list:
    """youtube.ytdlp(vid): cookies, JS runtime and — while YouTube refuses this machine — the residential proxy, each
    video from its own exit address."""
    try:
        import youtube
        return youtube.ytdlp(vid)
    except Exception:                                           # noqa: BLE001
        b = shutil.which("yt-dlp")
        return [b] if b else []


def _proxy_retry(cmd: list, vid: str, err: str) -> list:
    """YouTube refused this machine ("Sign in to confirm you're not a bot"): the yt-dlp command for ONE more try through
    the residential proxy (YTDLP_PROXY_FALLBACK) — the route every Frontier on this machine then takes for a few hours
    (youtube._proxy_switch), as a render's cuts and the style copier do. [] when this call already went through a proxy
    or none is set (2026-10-16: the learn gave up on a refusal the footage stage then got round)."""
    if "--proxy" in cmd:
        return []
    try:
        import youtube
        if not youtube._env("YTDLP_PROXY_FALLBACK") or youtube._env("YTDLP_PROXY"):
            return []
        if not youtube._proxy_on():
            youtube._proxy_switch(f"style learn: {str(err).strip()[-160:]}")
        new = youtube.ytdlp(vid) if youtube._proxy_on() else []
    except Exception:                                           # noqa: BLE001 - no proxy route: the refusal stands
        return []
    return new if "--proxy" in new else []


def _flat(target: str, n: int = 15, timeout: int = 90) -> list:
    """yt-dlp --flat-playlist rows (id, title, view_count, duration, channel, channel_id) of a search or a channel. A
    search YouTube refuses is asked once more through the residential proxy (_proxy_retry)."""
    cmd = _ytdlp()
    if not cmd:
        return []
    rows = []
    for attempt in (0, 1):
        try:
            p = subprocess.run(cmd + ["--flat-playlist", "--no-warnings", "-j", "--playlist-end", str(n), target],
                               capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        except (subprocess.TimeoutExpired, OSError):
            return []
        for line in p.stdout.splitlines():
            try:
                v = json.loads(line)
            except ValueError:
                continue
            if v.get("id"):
                rows.append({"id": v["id"], "title": str(v.get("title") or ""), "views": int(v.get("view_count") or 0),
                             "duration": float(v.get("duration") or 0),
                             "channel": str(v.get("channel") or v.get("uploader") or v.get("playlist_channel") or ""),
                             "channel_id": str(v.get("channel_id") or v.get("playlist_channel_id") or "")})
        if rows or not _REFUSED_RX.search(p.stderr or ""):
            break
        cmd = _proxy_retry(cmd, "", p.stderr or "") if attempt == 0 else []
        if not cmd:
            _YT_REFUSED.append(time.time())                     # refused, and no proxy gets round it
            break
    return rows


def _channel_norm(cid: str) -> tuple:
    """(median views of the channel's last ~30 uploads, how many) — (0, 0) when unknown."""
    if not cid:
        return 0, 0
    rows = _flat(f"https://www.youtube.com/channel/{cid}/videos", 30, 60)
    vals = sorted(r["views"] for r in rows if r["views"] > 0)
    if not vals:
        return 0, 0
    return vals[len(vals) // 2], len(vals)


QUERIES_PROMPT = """You find YouTube reference videos for a documentary channel. The new film is titled:
"[TITLE]"
What it is about: [ABOUT]
[BRIEF]
Write 5 YouTube search phrasings that find LONG-FORM, FACELESS, high-view documentaries (narration over footage and
motion graphics, no presenter on camera) in this film's niche: 2 about this very story, 3 about the genre or niche
(how a viral YouTube documentary of this kind would be titled). If the creator's brief names a channel or a film to
follow, the first phrasing is that channel's name plus the topic. Plain words, no quotes, no operators.
Return ONE JSON object: {"queries": ["...", "...", "...", "...", "..."], "niche": "the niche in 2-4 words"}"""

PICK_PROMPT = """You choose ONE reference video whose editing style a documentary channel will learn from (the
technique only: pacing, motion graphics, type, colour, sound — never the channel's name, logo or branding).
The new film: "[TITLE]" — [ABOUT]
[BRIEF]
Candidates (views, the channel's median views of its recent uploads, the ratio = how far above its own norm):
[ROWS]

Pick the video that is (1) a long-form FACELESS documentary (narration + footage + motion graphics; NOT a presenter on
camera, a podcast, a TV broadcaster's episode, a news report, a compilation or a kids' cartoon), (2) in this film's
niche (the same story is a bonus), (3) far above its channel's norm (a viral outlier beats a big channel's average
upload), (4) recent-looking and visually distinctive (an edit style one could recognise at a glance).
If the creator's brief names a channel to follow, prefer that channel's video.
Return ONE JSON object: {"pick": "<video id>", "backup": "<another id or empty>", "why": "one sentence",
"faceless": true, "niche": "2-4 words"}"""


def _about(an: dict) -> str:
    bits = [", ".join(an.get("genre") or []), ", ".join(an.get("tone") or []), str(an.get("era") or ""),
            "; ".join((an.get("places") or [])[:2]), "; ".join((an.get("people") or [])[:2]), str(an.get("vibe") or "")]
    return " · ".join(b for b in bits if b)[:500]


def _brief_text(engine, an: dict, genome: dict = None) -> str:
    """The creator's brief as a prompt block: the code's reading of it (lookreg.brief via autostyle) + the raw words."""
    raw = str(getattr(engine, "_EXTRA", "") or "").strip()
    block = ""
    try:
        import autostyle
        block = autostyle._brief_block(an, "genkit")
    except Exception:                                           # noqa: BLE001
        block = ""
    if raw and raw[:60] not in block:
        block = (block + "\n" if block else "") + f"THE CREATOR'S EXTRA INSTRUCTIONS (highest priority, a prompt): {raw[:1500]}"
    return block.strip()


def _brief_reference(an: dict, genome: dict = None) -> str:
    """The channel / film the creator's brief names as the look to follow (studied first by the research)."""
    for src in ((genome or {}).get("brief") or {}, (an or {}).get("brief") or {}):
        if isinstance(src, dict) and str(src.get("reference") or "").strip():
            return str(src["reference"]).strip()[:80]
    for src in ((an or {}).get("brief") or {}, (genome or {}).get("brief") or {}):
        n = named_reference(src) if isinstance(src, dict) else ""
        if n:
            return n
    return ""


def research(engine, title: str, an: dict, genome: dict, clock: Clock, work: Path) -> dict:
    """{"pick": row, "backup": row, "why", "rows": [...], "queries": [...]} or {} — the viral reference to learn."""
    log = clock.log
    t_end = time.time() + STEP_MIN["research"] * 60
    brief = _brief_text(engine, an, genome)
    ref = _brief_reference(an, genome)
    qraw = _json_obj(_ask(engine, clock, "research", QUERIES_PROMPT.replace("[TITLE]", title)
                          .replace("[ABOUT]", _about(an)).replace("[BRIEF]", brief[:1200]), max_tokens=1500))
    queries = _strs(qraw.get("queries"), 6, 90)
    base = re.sub(r"[\"“”']", "", title)
    if not queries:
        g0 = (an.get("genre") or ["history"])[0].replace("_", " ")
        queries = [f"{base} documentary", f"{an.get('main_person') or base} story documentary",
                   f"{g0} documentary", f"the story of {(an.get('motifs') or [base])[0]} documentary"]
    if ref and not any(ref.lower() in q.lower() for q in queries):
        queries.insert(0, f"{ref} {(an.get('genre') or [''])[0].replace('_', ' ')}".strip())
    rows, seen = [], set()
    to = int(max(20, min(90, t_end - time.time() - 60)))
    for q, got in zip(queries, _bounded_map(lambda q: _flat(f"ytsearch15:{q}", 15, to), queries, 5,
                                            time.time() + to + 5, lambda q: [])):
        for r in got:
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            r["query"] = q
            rows.append(r)
    log(f"  learn: research — {len(queries)} searches, {len(rows)} videos")
    if not rows:
        return {}
    keep = [r for r in rows if MIN_REF_S <= r["duration"] <= MAX_REF_S and r["views"] >= 30000
            and not NOT_DOC.search(r["title"]) and not BROADCAST.search(r["channel"] + " " + r["title"])]
    try:
        import youtube
        keep = [r for r in keep if not youtube.blocked(r["id"], r["channel"])]
    except Exception:                                           # noqa: BLE001
        pass
    keep.sort(key=lambda r: -r["views"])
    keep = keep[:14]
    if not keep:
        log("  learn: research — no long-form documentary with real views in the results")
        return {}
    cids = sorted({r["channel_id"] for r in keep if r["channel_id"]})
    norms = {}
    if time.time() < t_end - 60:
        for cid, nv in zip(cids, _bounded_map(_channel_norm, cids, 6, min(t_end - 45, time.time() + 70),
                                              lambda c: (0, 0))):
            norms[cid] = nv
    for r in keep:
        med, n = norms.get(r["channel_id"], (0, 0))
        r["median"] = med
        r["ratio"] = round(r["views"] / med, 2) if med else 0.0
        hit_ref = bool(ref) and (ref.lower() in r["channel"].lower() or _alnum(ref) == _alnum(r["channel"]))
        r["named"] = hit_ref                            # the brief's channel: kept even with a presenter on camera
        r["rank"] = (2.0 if hit_ref else 0.0) + min(r["ratio"], 25) / 5.0 + math.log10(max(r["views"], 1)) / 3.0
    keep.sort(key=lambda r: -r["rank"])
    keep = _screen(keep, clock, t_end)
    table = "\n".join(f"- {r['id']} | {r['title'][:90]} | {r['channel'][:40]} | {r['views']:,} views | median "
                      f"{r['median']:,} | ratio {r['ratio']} | {int(r['duration'] // 60)} min"
                      + (f" | watched: {r['screen'].get('format')}, motion graphics {r['screen'].get('graphics')}/10, "
                         f"distinct {r['screen'].get('distinct')}/10 — {str(r['screen'].get('look') or '')[:90]}"
                         if r.get("screen") else "") for r in keep[:12])
    pk = _json_obj(_ask(engine, clock, "research", PICK_PROMPT.replace("[TITLE]", title).replace("[ABOUT]", _about(an))
                        .replace("[BRIEF]", brief[:1000]).replace("[ROWS]", table), max_tokens=1500))
    by = {r["id"]: r for r in keep}
    pick = by.get(str(pk.get("pick") or "").strip()) or keep[0]
    backup = by.get(str(pk.get("backup") or "").strip())
    if not backup or backup["id"] == pick["id"]:
        backup = next((r for r in keep if r["id"] != pick["id"]), None)
    why = str(pk.get("why") or f"highest views over its channel's norm ({pick['ratio']}x)")[:300]
    _write(work / "research.json", {"queries": queries, "rows": keep, "pick": pick, "backup": backup, "why": why,
                                    "niche": pk.get("niche") or qraw.get("niche") or ""})
    log(f"  learn: reference — \"{pick['title'][:80]}\" ({pick['views']:,} views, {pick['ratio']}x its channel's "
        f"norm, {int(pick['duration'] // 60)} min): {why[:160]}")
    return {"pick": pick, "backup": backup, "why": why, "rows": keep, "queries": queries,
            "niche": str(pk.get("niche") or qraw.get("niche") or "")[:40]}


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# 2 — watch
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
SCREEN_PROMPT = """Watch the first 90 seconds of this YouTube video. Return ONE JSON object:
{"format": "documentary | montage | highlights | interview | presenter | news | podcast | other",
 "narrated": true, "presenter_on_camera": false,
 "graphics": 0-10 (how much DESIGNED on-screen motion graphics: maps, type, cut-out photos, data, animated layouts),
 "distinct": 0-10 (how recognisable and premium the edit style is), "look": "the edit style in one sentence"}"""


def _screen(rows: list, clock: Clock, t_end: float, n: int = 8) -> list:
    """A video model glances at the first 90 s of the best candidates (no download; ~$0.001 each): montages,
    highlight reels, presenters and podcasts leave; the rest carry what was seen. Rows unchanged without a watcher."""
    if not (_env("GEMINI_API_KEY") or _env("OPENLUX_API_KEY")) or time.time() > t_end - 30:
        return rows
    head, tail = rows[:n], rows[n:]

    def one(r):
        try:
            text, prov, model = _gemini_watch(f"https://www.youtube.com/watch?v={r['id']}", SCREEN_PROMPT, (0, 90),
                                              deadline=t_end)
            clock.cost("research", model, prov, len(SCREEN_PROMPT), len(text), tokens_in=90 * 300)
            return r, _json_obj(text)
        except Exception:                                       # noqa: BLE001
            return r, {}
    seen = _bounded_map(one, head, 4, t_end + 5, lambda r: (r, {}))
    good, bad = [], []
    for r, j in seen:
        if j:
            r["screen"] = {k: j.get(k) for k in ("format", "narrated", "presenter_on_camera", "graphics", "distinct",
                                                  "look")}
        ok = not j or r.get("named") or (str(j.get("format") or "documentary").lower() in ("documentary", "other")
                       and j.get("presenter_on_camera") is not True and j.get("narrated") is not False)
        (good if ok else bad).append(r)
    if bad:
        clock.log("  learn: research — not faceless documentaries (seen by a video model): "
                  + "; ".join(f"{r['title'][:40]} ({(r.get('screen') or {}).get('format')})" for r in bad)[:300])
    try:
        good.sort(key=lambda r: -(r["rank"] + 0.25 * float((r.get("screen") or {}).get("graphics") or 0)
                                  + 0.15 * float((r.get("screen") or {}).get("distinct") or 0)))
    except (TypeError, ValueError):
        pass
    return (good + tail) if good else rows


def _sections(dur: float) -> list:
    a = min(SECTION_S[0], max(60.0, dur * 0.4))
    b0 = max(a + 30.0, dur * 0.40)
    c0 = max(b0 + SECTION_S[1] + 30.0, dur * 0.72)
    out = [(0.0, a)]
    if b0 + SECTION_S[1] < dur - 20:
        out.append((round(b0, 1), round(b0 + SECTION_S[1], 1)))
    if c0 + SECTION_S[2] < dur - 20:
        out.append((round(c0, 1), round(c0 + SECTION_S[2], 1)))
    return out


_YT_REFUSED = []                               # this process was refused by YouTube's bot check: watch remotely
_VIA_PROXY = []                                # videos downloaded through the residential proxy after a refusal


def _download(vid: str, a: float, b: float, dest: Path, timeout: int = 300) -> Path:
    cmd = _ytdlp(vid)
    if not cmd:
        raise RuntimeError("yt-dlp is not installed")
    if _YT_REFUSED and time.time() - _YT_REFUSED[-1] < 1800 and "--proxy" not in cmd:
        raise RuntimeError("YouTube refused this machine a moment ago (bot check)")
    fmt = ("bv*[height<=720][height>=360]+ba/b[height<=720][height>=360]/bv*[height<=720]+ba/b[height<=720]/"
           "bv*+ba/b")
    out = dest.with_suffix("")
    for attempt in (0, 1):                     # a refusal comes back in seconds: the proxy try gets the whole timeout
        try:
            p = subprocess.run(cmd + ["-q", "--no-warnings", "--no-playlist", "-f", fmt, "--download-sections",
                                      f"*{a:.1f}-{b:.1f}", "-o", f"{out}.%(ext)s",
                                      f"https://www.youtube.com/watch?v={vid}"],
                               capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
            err = (p.stderr or "").strip()
        except subprocess.TimeoutExpired:
            err = "timed out"
        got = sorted((x for x in out.parent.glob(out.name + ".*") if x.suffix in (".mp4", ".mkv", ".webm")
                      and not x.name.startswith("._")
                      and x.stat().st_size > 50_000), key=lambda x: -x.stat().st_size)
        if got:
            if attempt:
                _VIA_PROXY.append(vid)
            return got[0]
        if not _REFUSED_RX.search(err):
            raise RuntimeError(f"yt-dlp: {err[-200:] or 'no file'}")
        cmd = _proxy_retry(cmd, vid, err) if attempt == 0 else []   # the residential proxy, once (2026-10-16)
        if not cmd:
            break
    _YT_REFUSED.append(time.time())
    raise RuntimeError("YouTube's bot check refused the download (\"Sign in to confirm you're not a bot\")")


def _ffmpeg(args: list, timeout: int = 180) -> bool:
    try:
        p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "2"] + args, capture_output=True, timeout=timeout,
                           **({"preexec_fn": lambda: os.nice(10)} if os.name != "nt" else {}))
        return p.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _frames2fps(src: Path, out: Path, k: int) -> list:
    """2 fps full-range JPEG grabs of a section (480x270): [(second, path)]."""
    out.mkdir(parents=True, exist_ok=True)
    pat = out / f"s{k}_%05d.jpg"
    _ffmpeg(["-i", str(src), "-an", "-vf", "fps=2,scale=480:270:force_original_aspect_ratio=decrease:out_range=full,"
             "pad=480:270:(ow-iw)/2:(oh-ih)/2,format=yuvj420p", "-q:v", "4", str(pat)], timeout=240)
    files = sorted(f for f in out.glob(f"s{k}_*.jpg") if not f.name.startswith("._"))
    return [(i * 0.5 + 0.25, f) for i, f in enumerate(files)]


def _shots(src: Path, length: float) -> list:
    """[(start, end)] shots of a section: youtube._cuts (cuts, dissolves, fades) — one shot when it cannot run."""
    try:
        import youtube
        cuts = youtube._cuts(src)
    except Exception:                                           # noqa: BLE001
        cuts = []
    edges, last = [0.0], 0.0
    for a, b in cuts:
        m = (a + b) / 2.0
        if m - last >= 0.35:                                    # a glitch passage fakes many cuts (fbi LOG)
            edges.append(m)
            last = m
    edges.append(length)
    return [(round(edges[i], 2), round(edges[i + 1], 2)) for i in range(len(edges) - 1) if edges[i + 1] > edges[i]]


def _probe_len(src: Path) -> float:
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                           capture_output=True, text=True, timeout=30)
        return float(p.stdout.strip() or 0)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return 0.0


def _loudness(src: Path) -> dict:
    """RMS per 0.1 s (dBFS): drops to silence, hits, the spread — the sound's shape without listening."""
    try:
        import numpy as np
        p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                           capture_output=True, timeout=90)
        x = np.frombuffer(p.stdout[: len(p.stdout) // 2 * 2], np.int16).astype(np.float32) / 32768.0
        if len(x) < 8000:
            return {}
        n = len(x) // 800
        rms = np.sqrt((x[: n * 800].reshape(n, 800) ** 2).mean(1) + 1e-12)
        db = 20 * np.log10(rms + 1e-9)
        med = float(np.median(db))
        sil = db < max(-50.0, med - 25)
        drops, run = [], 0
        for i, s in enumerate(sil):
            run = run + 1 if s else 0
            if run == 3:
                drops.append(round((i - 2) * 0.1, 1))
        peaks = int(((db[1:] - db[:-1]) > 9).sum())
        return {"median_db": round(med, 1), "p95_db": round(float(np.percentile(db, 95)), 1),
                "spread_db": round(float(np.percentile(db, 95) - np.percentile(db, 10)), 1),
                "silence_drops_s": drops[:12], "hits_per_min": round(peaks / (n * 0.1 / 60.0), 1)}
    except Exception:                                           # noqa: BLE001
        return {}


def _palette(paths: list, k: int = 7) -> dict:
    """k-means colours of the keyframes (full-range grabs), with shares; dark / saturated shares."""
    try:
        import numpy as np
        from PIL import Image
        px = []
        for p in paths[:60]:
            im = Image.open(p).convert("RGB").resize((96, 54))
            px.append(np.asarray(im, np.float32).reshape(-1, 3))
        x = np.concatenate(px) if px else None
        if x is None or len(x) < k * 10:
            return {}
        rng = np.random.default_rng(7)
        x = x[rng.choice(len(x), min(len(x), 40000), replace=False)]
        c = x[rng.choice(len(x), k, replace=False)]
        for _ in range(18):
            d = ((x[:, None, :] - c[None, :, :]) ** 2).sum(2)
            lab = d.argmin(1)
            for j in range(k):
                if (lab == j).any():
                    c[j] = x[lab == j].mean(0)
        share = np.bincount(lab, minlength=k) / len(lab)
        order = np.argsort(-share)
        lum = 0.2126 * x[:, 0] + 0.7152 * x[:, 1] + 0.0722 * x[:, 2]
        mx, mn = x.max(1), x.min(1)
        sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)
        return {"colours": [{"hex": "#%02X%02X%02X" % tuple(int(v) for v in c[j]), "share": round(float(share[j]), 3)}
                            for j in order],
                "dark_share": round(float((lum < 40).mean()), 3), "bright_share": round(float((lum > 215).mean()), 3),
                "mean_sat": round(float(sat.mean()), 3)}
    except Exception:                                           # noqa: BLE001
        return {}


def _font(size: int):
    from PIL import ImageFont
    for n in ("Inter-SemiBold.ttf", "Montserrat-Book.ttf", "Oswald.ttf"):
        f = _font_file(n)
        if f:
            try:
                return ImageFont.truetype(str(f), size)
            except OSError:
                continue
    return ImageFont.load_default()


def contact_sheet(cells: list, out: Path, cols: int = 4, rows: int = 4, label: str = "") -> Path:
    """cells = [(caption, image path)] -> a cols x rows sheet of 384x216 cells, captions burned top-left."""
    from PIL import Image, ImageDraw
    cw, ch = SHEET_W, SHEET_H
    top = 34 if label else 0
    sheet = Image.new("RGB", (cols * cw, rows * ch + top), (14, 14, 16))
    d = ImageDraw.Draw(sheet)
    if label:
        d.text((10, 6), label[:150], fill=(235, 235, 235), font=_font(20))
    f = _font(15)
    for i, (cap, p) in enumerate(cells[: cols * rows]):
        try:
            im = Image.open(p).convert("RGB")
        except OSError:
            continue
        im.thumbnail((cw, ch))
        x, y = (i % cols) * cw, top + (i // cols) * ch
        sheet.paste(im, (x + (cw - im.width) // 2, y + (ch - im.height) // 2))
        if cap:
            tw = int(d.textlength(cap, font=f)) + 10
            d.rectangle([x + 4, y + 4, x + 4 + tw, y + 24], fill=(0, 0, 0))
            d.text((x + 9, y + 6), cap, fill=(255, 220, 90), font=f)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "JPEG", quality=86)
    return out


def _mmss(t: float) -> str:
    t = max(0, int(t))
    return f"{t // 60}:{t % 60:02d}"


def watch(pick: dict, clock: Clock, work: Path) -> dict:
    """Download three sections, measure them, make the sheets. {"sheets": [...], "measures": {...}, "frames": [...]}."""
    log = clock.log
    vid, dur = pick["id"], float(pick.get("duration") or 0) or 1200.0
    secs = _sections(dur)
    if _env("REFLEARN_WATCH") == "remote":              # no download / ffmpeg on this machine (a gated Mac)
        return watch_remote(pick, clock, work, secs)
    tmp = Path(tempfile.mkdtemp(prefix="reflearn_"))
    files = {}
    try:
        def one(k):
            a, b = secs[k]
            try:
                return k, _download(vid, a, b, tmp / f"sec{k}.mp4", timeout=int(min(330, max(90, clock.left() - 600))))
            except Exception as e:                              # noqa: BLE001
                return k, e
        with ThreadPoolExecutor(max_workers=3) as ex:
            errs = []
            for k, got in ex.map(one, range(len(secs))):
                if isinstance(got, Path):
                    files[k] = got
                else:
                    errs.append(f"section {k + 1}: {str(got)[:140]}")
            if errs:
                log("  learn: watch — not downloaded: " + ("; ".join(dict.fromkeys(e.split(": ", 1)[1] for e in errs))
                                                         if len({e.split(': ', 1)[1] for e in errs}) == 1 and
                                                         len(errs) == len(secs) else "; ".join(errs)))
        if vid in _VIA_PROXY:
            log("  learn: watch — YouTube refused this machine: downloaded through the residential proxy")
        if 0 not in files:
            refused = [e for e in errs if re.search(r"bot check|refused this machine", e)]
            if refused:
                clock.block("youtube_refused", refused[0].split(": ", 1)[-1])
            return watch_remote(pick, clock, work, secs)
        log(f"  learn: watch — {len(files)} section(s) downloaded "
            f"({sum(f.stat().st_size for f in files.values()) // 1_000_000} MB)")
        fr_dir = tmp / "frames"
        measures = {"sections": []}
        cells_all, long_sheets, key_paths, by_sec = [], [], [], {}
        for k in sorted(files):
            src = files[k]
            length = _probe_len(src) or (secs[k][1] - secs[k][0])
            shots = _shots(src, length)
            grabs = _frames2fps(src, fr_dir, k)
            if not grabs:
                continue
            lens = [b - a for a, b in shots]
            med = sorted(lens)[len(lens) // 2] if lens else length
            first30 = [b - a for a, b in shots if a < 30]
            longest = sorted(((b - a, a, b) for a, b in shots), reverse=True)[:3]
            off = secs[k][0]
            measures["sections"].append({
                "from": _mmss(off), "to": _mmss(off + length), "shots": len(shots),
                "median_shot_s": round(med, 2), "cuts_per_min": round(len(shots) / max(length / 60.0, 0.1), 1),
                "first_30s_median_s": round(sorted(first30)[len(first30) // 2], 2) if first30 else None,
                "longest_uncut_s": [round(x[0], 1) for x in longest]})

            def near(t):
                return min(grabs, key=lambda g: abs(g[0] - t))[1]
            for a, b in shots:
                p = near((a + b) / 2.0)
                cells_all.append((f"{_mmss(off + a)} {b - a:.1f}s", p))
                by_sec.setdefault(k, []).append(cells_all[-1])
                key_paths.append(p)
            for ln, a, b in longest[:1]:
                if ln >= 10.0 and len(long_sheets) < 2:     # where the motion graphics live: 1 fps over the stretch
                    step = max(1.0, ln / 16.0)
                    cells = [(f"{_mmss(off + t)}", near(t)) for t in [a + 0.3 + i * step for i in range(16)] if t < b]
                    long_sheets.append(contact_sheet(cells, work / f"ref_long{k}.jpg", label=f"uncut {ln:.0f} s from "
                                                     f"{_mmss(off + a)} (1 frame per {step:.1f} s)"))
        if not cells_all:
            return {}
        # sheet 1 = the cold open shot by shot; sheet 2 = the rest of the opening section, sampled; sheet 3 = the two
        # windows from the middle and the late part of the film
        sheets = []
        a = by_sec.get(0) or []
        groups = [a[:16]]
        if len(a) > 16:
            rest_a = a[16:]
            groups.append(rest_a[:: max(1, math.ceil(len(rest_a) / 16))][:16])
        mid = [c for k in sorted(by_sec) if k > 0 for c in by_sec[k][:: max(1, math.ceil(len(by_sec[k]) / 8))][:8]]
        if mid:
            groups.append(mid[:16])
        for i, cells in enumerate(g for g in groups if g):
            sheets.append(contact_sheet(cells, work / f"ref_sheet{i + 1}.jpg",
                                        label="reference: one frame per shot (time, shot length)"))
        measures["palette"] = _palette(key_paths)
        measures["sound"] = _loudness(files[0])
        allshots = sum(s["shots"] for s in measures["sections"])
        measures["summary"] = (f"{allshots} shots in {len(measures['sections'])} sections; median shot "
                               + ", ".join(f"{s['median_shot_s']}s ({s['from']}-{s['to']})" for s in measures["sections"]))
        # a few keyframes kept for the board and the critique (small JPEGs)
        keep = work / "ref_frames"
        keep.mkdir(parents=True, exist_ok=True)
        kept = []
        for i, p in enumerate(key_paths[:: max(1, len(key_paths) // 12)][:12]):
            q = keep / f"k{i:02d}.jpg"
            shutil.copyfile(p, q)
            kept.append(str(q))
        _write(work / "measures.json", measures)
        return {"sheets": [str(s) for s in sheets], "long": [str(s) for s in long_sheets], "measures": measures,
                "frames": kept}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── watching without a download (YouTube refuses this machine: "Sign in to confirm you're not a bot") ─────────
WATCH_PROMPT = """You are a motion-graphics director logging the EDIT STYLE of this YouTube video between [A] and [B]
(watch that stretch closely, frame by frame where graphics animate). Log every shot and every on-screen graphic device:
where it sits (positions / sizes at 1920x1080), its type (serif / sans / mono / handwritten, weight, case, colour, rough
size in px), how it moves (what arrives when, in seconds; easing; how it leaves), its colours (hex guesses), what it
shows (a real photo, a map, a document, a number, a name ...), and how real footage is treated (grade, framing, texture).
List EVERY distinct graphic device you see (aim for 6-12: title and chapter cards, name tags, maps, photo treatments,
number / data graphics, quote or document cards, transitions, overlays, textures) — the devices are what we learn.
Return ONE JSON object:
{"format": "documentary | montage | highlights | interview | presenter | other", "narrated": true,
 "presenter_on_camera": false, "shots": [{"t": "m:ss", "len_s": 2.5, "kind": "footage | archive | photo | graphic |
 map | text | 3d | other", "what": "...", "graphic": "the device, its layout, type, motion, colours — or empty"}],
 "devices": [{"name": "...", "layout": "...", "type": "...", "motion": "...", "colours": "..."}],
 "captions": "subtitles or on-screen narration text: where, how", "palette": ["#RRGGBB"], "pacing": "...",
 "sound": "music, hits, risers, silences"}"""


def _thumbs(vid: str, work: Path) -> list:
    """The video's own thumbnail and YouTube's three automatic frames (i.ytimg.com: no bot check)."""
    out = []
    d = work / "ref_frames"
    d.mkdir(parents=True, exist_ok=True)
    for n in ("maxresdefault", "hq1", "hq2", "hq3", "sddefault"):
        p = d / f"yt_{n}.jpg"
        try:
            req = urllib.request.Request(f"https://i.ytimg.com/vi/{vid}/{n}.jpg", headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=20).read()
            if len(data) > 3000:
                p.write_bytes(data)
                out.append(str(p))
        except Exception:                                       # noqa: BLE001
            continue
    return out


WATCH_MODELS = ("gemini-3.5-flash", "gemini-2.5-pro")     # the edit log needs a model that reads type and layout


def _gemini_watch(url: str, prompt: str, span: tuple, models: tuple = (), deadline: float = 0.0) -> tuple:
    """(text, provider) — a Gemini model watches the YouTube link itself (Google fetches the video): the direct key,
    then the OpenLux relay. MEDIUM media resolution: type and layout must stay readable. `deadline` (epoch s): no
    request starts after it and none waits past it (review 10-04: a hung relay call held the step for 10 minutes)."""
    import requests
    import youtube
    tries = []
    if _env("GEMINI_API_KEY") and _env("REFLEARN_GEMINI_DIRECT", "1") != "0":
        tries.append(("gemini", "https://generativelanguage.googleapis.com", {"x-goog-api-key": _env("GEMINI_API_KEY")},
                      list(dict.fromkeys(list(models) + ([_env("GEMINI_MODEL")] if _env("GEMINI_MODEL")
                                                         else list(youtube.GEMINI_MODELS))))))
    if _env("OPENLUX_API_KEY"):
        tries.append(("openlux-gemini", (_env("OPENLUX_BASE_URL") or "https://api.openlux.ai").rstrip("/"),
                      {"Authorization": f"Bearer {_env('OPENLUX_API_KEY')}", "Content-Type": "application/json"},
                      list(dict.fromkeys(list(models) + ([_env("OPENLUX_MODEL")] if _env("OPENLUX_MODEL")
                                                         else list(youtube.OPENLUX_MODELS))))))
    video = {"fileData": {"fileUri": url, "mimeType": "video/*"},
             "videoMetadata": {"startOffset": f"{int(span[0])}s", "endOffset": f"{int(math.ceil(span[1]))}s"}}
    body = {"contents": [{"parts": [video, {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                                 "mediaResolution": "MEDIA_RESOLUTION_MEDIUM"}}
    last = ""
    for prov, base, headers, models in tries:
        for model in models:
            wait = 600.0 if not deadline else min(600.0, deadline - time.time())
            if wait < 15:
                last = last or "the step's time is up"
                break
            try:
                r = requests.post(f"{base}/v1beta/models/{model}:generateContent", headers=headers, json=body,
                                  timeout=(15, wait))
            except requests.RequestException as e:
                last = f"{prov}: {e}"
                break
            if r.status_code == 404 or (r.status_code in (400, 403, 503) and re.search(r"model", r.text or "", re.I)
                                        and re.search(r"not (found|exist|support|available)|no available|invalid model",
                                                      r.text or "", re.I)):
                last = f"{prov} {model}: {r.text[:80]}"
                continue
            if not r.ok:
                last = f"{prov} HTTP {r.status_code}: {r.text[:120]}"
                break
            try:
                d = r.json()
            except ValueError:
                last = f"{prov}: not JSON"
                break
            parts = (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            if text:
                return text, prov, model
            last = f"{prov}: {str(d.get('error') or d)[:120]}"       # a relay answers 200 with an error body
            break
    raise RuntimeError(last or "no Gemini key")


def _watch_fail(msg: str) -> str:
    """The kind of a video-model watch that failed (ACCESS_KINDS): no key at all or a key the provider rejects, the
    step's time up, else the model / provider itself."""
    m = str(msg or "")
    if re.search(r"no Gemini key|HTTP (401|403)\b|API[ _-]?key|PERMISSION_DENIED|unauthori[sz]ed|forbidden", m, re.I):
        return "no_watch_key"
    if re.search(r"time is up|no answer in time", m, re.I):
        return "budget"
    return "model_unavailable"


def watch_remote(pick: dict, clock: Clock, work: Path, secs: list) -> dict:
    """The reference watched by a video model straight from its YouTube link (no download): an edit log of the opening
    and one later window, plus YouTube's own thumbnail frames as the pictures. Same shape as watch()."""
    log = clock.log
    vid, url = pick["id"], f"https://www.youtube.com/watch?v={pick['id']}"
    spans = [secs[0]] + [(a, min(b + 15, a + 60)) for a, b in secs[1:2]]
    logs, fmt = [], {}

    t_end = clock.step_end(margin_s=60)

    def one(span):
        try:
            return span, _gemini_watch(url, WATCH_PROMPT.replace("[A]", _mmss(span[0])).replace("[B]", _mmss(span[1])),
                                       span, WATCH_MODELS, deadline=t_end)
        except Exception as e:                                  # noqa: BLE001
            return span, e
    for span, got in _bounded_map(one, spans, 2, t_end + 5, lambda sp: (sp, RuntimeError("no answer in time"))):
        if isinstance(got, Exception):
            log(f"  learn: watch — the video model could not watch {_mmss(span[0])}-{_mmss(span[1])} "
                f"({str(got)[:160]})")
            clock.block(_watch_fail(str(got)), f"the video model, {_mmss(span[0])}-{_mmss(span[1])}: {str(got)[:160]}")
            continue
        text, prov, model = got
        clock.cost("watch", model, prov, len(WATCH_PROMPT), len(text), tokens_in=int((span[1] - span[0]) * 300))
        j = _json_obj(text)
        if j:
            j["span"] = [_mmss(span[0]), _mmss(span[1])]
            logs.append(j)
            fmt = fmt or j
    if not logs:
        try:                                                    # the paid watcher, when Gemini cannot
            import youtube
            if _env("ALGROW_API_KEY"):
                text = youtube._algrow_log(url, WATCH_PROMPT.replace("[A]", "0:00").replace("[B]", _mmss(spans[0][1])))
                clock.cost("watch", "gemini-algrow", "algrow", 0, len(text or ""))
                j = _json_obj(text)
                if j:
                    logs.append(dict(j, span=["0:00", _mmss(spans[0][1])]))
                    fmt = j
        except Exception as e:                                  # noqa: BLE001
            log(f"  learn: watch — Algrow could not watch it either ({str(e)[:120]})")
            clock.block(_watch_fail(str(e)), f"Algrow: {str(e)[:160]}")
    if not logs:
        return {}
    if pick.get("named"):
        pass                                            # the creator asked for this channel: presenter or not
    elif str(fmt.get("format") or "documentary").lower() not in ("documentary", "other") or \
            fmt.get("presenter_on_camera") is True or fmt.get("narrated") is False:
        log(f"  learn: watch — not a faceless narrated documentary ({fmt.get('format')}, narrated "
            f"{fmt.get('narrated')}, presenter {fmt.get('presenter_on_camera')}): the next candidate")
        clock.block("not_watchable", f"not a faceless narrated documentary ({fmt.get('format')})")
        return {}
    thumbs = _thumbs(vid, work)
    sheet = contact_sheet([(n, p) for n, p in zip(("thumbnail", "25 %", "50 %", "75 %", "thumb"), thumbs)],
                          work / "ref_sheet1.jpg", cols=2, rows=2,
                          label="reference: its thumbnail + YouTube's frames at 25 / 50 / 75 % (no download)") \
        if thumbs else None
    shots = [x for lg in logs for x in (lg.get("shots") or []) if isinstance(x, dict)]
    lens = sorted(float(x.get("len_s") or 0) for x in shots if _num_ok(x.get("len_s")) and float(x["len_s"]) > 0)
    kinds = {}
    for x in shots:
        kinds[str(x.get("kind") or "other")] = kinds.get(str(x.get("kind") or "other"), 0) + 1
    measures = {"watched_by": "a video model (no download: YouTube refused this machine)",
                "sections": [{"from": lg["span"][0], "to": lg["span"][1], "shots": len(lg.get("shots") or [])}
                             for lg in logs],
                "median_shot_s": lens[len(lens) // 2] if lens else None,
                "kinds": kinds, "edit_log": [{k: lg.get(k) for k in ("span", "devices", "captions", "palette", "pacing",
                                                                     "sound", "format")} for lg in logs],
                "shots_logged": [{k: x.get(k) for k in ("t", "len_s", "kind", "graphic")} for x in shots
                                 if x.get("graphic")][:40]}
    _write(work / "measures.json", measures)
    log(f"  learn: watch — watched by a video model (YouTube refuses downloads here): {len(shots)} shots, "
        f"{sum(len(lg.get('devices') or []) for lg in logs)} devices logged")
    return {"sheets": [str(sheet)] if sheet else [], "long": [], "measures": measures, "frames": thumbs,
            "remote": True}


# ── the spec (one vision call) ──────────────────────────────────────────────────────────────────────────────────
SPEC_PROMPT = """You are a motion-graphics director learning an EDIT STYLE from a viral YouTube documentary, so that a
new documentary can be cut in that style. The attached images are contact sheets of the reference: one frame per shot
(time + shot length burned in) and 1-fps sheets over its longest uncut stretches (that is where its motion graphics
live). Study them closely: the graphic devices, their layout, type, colour, motion, how footage is treated, the
pacing, what text appears and where.

THE NEW FILM: "[TITLE]" — [ABOUT]
THE REFERENCE: "[REF_TITLE]" ([REF_VIEWS] views, [REF_RATIO]x its channel's norm). Learn its TECHNIQUE only: never its
channel name, logo, intro sting, mascot, watermark or wording.
MEASURED: [MEASURES]
[BRIEF]

Rules of the house (Robin, the owner — non-negotiable):
- A documentary shows REAL things: real people's photos, real places, real documents, numbers. No stickers, no posed
  stock, no cartoon icons unless the reference's whole grammar is drawn. Text names facts (names, places, dates,
  numbers, 1-6 key words) — never the narration retyped.
- Each signature edit must be a NEW motion-graphics device with its own layout and motion — not a font or colour swap of
  a generic title card. Be extremely creative within what the reference actually does.
- Captions (subtitles) always sit at the bottom of the frame: keep the bottom 13 % free of graphic text.
- No burned-in text from source footage. Never repeat a clip. Smooth camera moves (smoothstep), no bounce on type.
- Fonts: only these bundled faces (all have Czech, Polish, German letters): [FONTS]

Return ONE JSON object and nothing else:
{"style_name": "2-4 evocative words naming the TECHNIQUE (never the channel)",
 "grammar": "one paragraph: how the edit works",
 "rules": ["5-8 short rules of the style"],
 "palette": {"ground": "#RRGGBB", "ink": "#RRGGBB", "accent": "#RRGGBB", "accent2": "#RRGGBB", "muted": "#RRGGBB"},
 "type": {"hero": {"font": "<bundled family>", "weight": 800, "case": "upper|lower|title", "size_px": 140, "look": "..."},
          "label": {"font": "<bundled family>", "weight": 500, "case": "upper|lower|title", "size_px": 38, "look": "..."},
          "mono": {"font": "<bundled family or empty>", "look": "..."}},
 "signatures": [{"id": "snake_case scene type name (2-12 letters)", "name": "...", "serves": "which narration moment it shows (a person named, a date, a number, a place, a turn...)",
                 "layout": "positions and sizes in px at 1920x1080", "motion": "the timing in seconds: what arrives when, how it moves, how it leaves",
                 "colour": "hex values", "type": "fonts, sizes, case", "ground": "void | footage blurred | footage sharp | map | paper | photo",
                 "needs": "photo | footage | none", "seconds": 5.0}],
 "pacing": {"median_shot_s": 3.0, "hook_s": 40, "graphics_share": 0.3, "cold_open": "...", "body": "...", "chapters": "..."},
 "footage": {"treatment": "grade, framing, texture of real footage", "literalness": "...", "credits": "..."},
 "captions": {"reference": "what the reference does", "ours": "bottom, small, ..."},
 "sound": {"vibe": "...", "hits": "where the hits / risers / silences fall"},
 "assets": [{"id": "<id from ASSETS>", "when": "<when key>"}],
 "genome_wants": {[AXES_KEYS]},
 "niche_tags": ["6-12 lower-case THINGS of this film's niche: subjects, objects, places, events (e.g. dam, flood, alpine valley) — never style words (film, grade, minimal, light leak, nostalgia)"], "fits": ["genres of films this style suits, from: [GENRES]"],
 "avoid_genres": ["genres it would be wrong for"], "faceless": true, "presenter_on_camera": false}

signatures: 6 to 9, the reference's most recognisable devices first, each one a scene the new film can use (adapted to
its story). Take them from what the reference really does; where it has fewer devices than you need, derive the rest
IN ITS visual language (its type, colours, textures, grounds, motion) for this film's moments — never a generic
template (a plain lower-third pill, a centred title with a rule, a count-up on a flat ground) that any channel has. genome_wants: one id per axis from these menus (or leave the axis out):
[AXES]
ASSETS (id @ when — only what this reference's look really carries; 0-4 entries):
[ASSETS]"""

WANT_AXES = ("frame", "grade", "push", "glow", "motion", "text_hero", "text_label", "map_look", "music_vibe",
             "sfx_flavor", "headline_skin")


def _axis_menus(an: dict) -> dict:
    """{axis: {id: short desc}} — the ids a spec may want, from the registries (autostyle.AXES), plus the WORLD and
    the OPENING among those this title allows (lookreg prefilter: the same menus call B offers). Review 10-04: the
    learned caption-slam sports style kept the concept's newsroom_1980s world and press_stack opening — the world
    (grounds, maps, headlines, type pairing) should carry the reference's look too."""
    out = {}
    try:
        import autostyle
        for ax in WANT_AXES:
            ws, reg, _f = autostyle.AXES[ax]
            m = autostyle._reg(ws, reg) or {}
            out[ax] = {i: str((e or {}).get("desc") or "")[:70] for i, e in m.items()
                       if str((e or {}).get("status") or "approved") != "rejected"}
        for ax, reg in (("world", "worlds"), ("opening", "openings")):
            m, _n = autostyle._lr().prefilter("worlds", reg, autostyle._ctx(an))
            if m:
                out[ax] = {i: str((e or {}).get("desc") or "")[:70] for i, e in m.items()}
    except Exception:                                           # noqa: BLE001
        pass
    return out


def _fonts_line() -> str:
    try:
        from lookreg import fonts as F
        fams = {}
        for r in F.load().get("fonts") or []:
            if r.get("latin_only"):
                continue
            fam = r.get("typo_family") or r.get("family")
            fams.setdefault(fam, []).append(Path(r["file"]).name)
        return "; ".join(f"{k} ({', '.join(sorted(set(v))[:4])})" for k, v in sorted(fams.items()))
    except Exception:                                           # noqa: BLE001
        return "Inter (InterVar.ttf), Montserrat (MontserratVar.ttf), Oswald (Oswald.ttf), EB Garamond (EB-Garamond.ttf)"


def _assets_menu(an: dict, genome: dict) -> str:
    try:
        import autostyle
        A = autostyle._lr().load("assets")
        return A.menu_text(an, genome, autostyle._pins(an), 60)
    except Exception:                                           # noqa: BLE001
        return "(none)"


def learn_spec(engine, title: str, an: dict, genome: dict, ref: dict, seen: dict, clock: Clock, work: Path) -> dict:
    menus = _axis_menus(an)
    axes_txt = "\n".join(f"- {ax}: " + (", ".join(f"{i} ({d[:50]})" for i, d in list(m.items())[:20])
                                         if ax in ("world", "opening") else ", ".join(f"{i}" for i in list(m)[:40]))
                         for ax, m in menus.items() if m)
    from autostyle import GENRES
    meas = json.dumps(seen.get("measures") or {}, ensure_ascii=False)[:9000 if seen.get("remote") else 2600]
    prompt = (SPEC_PROMPT.replace("[TITLE]", title).replace("[ABOUT]", _about(an))
              .replace("[REF_TITLE]", str(ref.get("title") or "")[:120]).replace("[REF_VIEWS]", f"{ref.get('views', 0):,}")
              .replace("[REF_RATIO]", str(ref.get("ratio") or "?")).replace("[MEASURES]", meas)
              .replace("[BRIEF]", _brief_text(engine, an, genome)[:1500]).replace("[FONTS]", _fonts_line())
              .replace("[AXES_KEYS]", ", ".join(f'"{a}": "<id>"' for a in menus))
              .replace("[GENRES]", ", ".join(GENRES)).replace("[AXES]", axes_txt or "(none)")
              .replace("[ASSETS]", _assets_menu(an, genome)))
    imgs = (seen.get("sheets") or [])[:3] + (seen.get("long") or [])[:2]
    if seen.get("remote"):
        prompt = prompt.replace(
            "The attached images are contact sheets of the reference: one frame per shot\n(time + shot length burned in) "
            "and 1-fps sheets over its longest uncut stretches (that is where its motion graphics\nlive).",
            "YouTube refused the download, so a video model WATCHED the reference and wrote the edit log in MEASURED "
            "(every shot and graphic device it saw); the attached image is the video's thumbnail and YouTube's frames at "
            "25/50/75 %.")
    spec = {}
    for attempt in range(2):
        raw = _see(engine, clock, "watch", prompt if attempt == 0 else prompt + "\n\nOnly the JSON object, please.", imgs)
        spec = _json_obj(raw)
        if spec.get("signatures"):
            break
    if not spec.get("signatures"):
        return {}
    spec = _clean_spec(spec, menus, ref, an, title)
    _write(work / "spec.json", spec)
    return spec


def _clean_spec(spec: dict, menus: dict, ref: dict, an: dict = None, title: str = "") -> dict:
    """The spec as the build step may trust it: ids from the menus only, a scene type name per signature, the
    channel's name out of every string (technique, not identity — unless the channel is the story's own subject)."""
    s = copy.deepcopy(spec)
    ch = scrub_name(ref.get("channel"), an or {}, title)

    def scrub(v):
        if isinstance(v, str):
            return _scrub(v, ch)
        if isinstance(v, list):
            return [scrub(x) for x in v]
        if isinstance(v, dict):
            return {k: scrub(x) for k, x in v.items()}
        return v
    s = scrub(s)
    sigs, seen = [], set()
    for g in s.get("signatures") or []:
        if not isinstance(g, dict):
            continue
        t = re.sub(r"[^a-z0-9_]", "", str(g.get("id") or g.get("name") or "").lower().replace(" ", "_"))[:14] or "scene"
        while t in seen:
            t += "2"
        seen.add(t)
        g["id"] = t
        try:
            g["seconds"] = round(min(12.0, max(2.5, float(g.get("seconds") or 5.0))), 1)
        except (TypeError, ValueError):
            g["seconds"] = 5.0
        lay = str(g.get("layout") or "")
        ys = [int(v) for v in re.findall(r"y\s*[=:]?\s*(?:\d{1,4}\s*[-–]\s*)?(\d{3,4})", lay)]
        if any(y > 940 for y in ys):                    # the reference's bottom text would sit on our captions
            g["layout"] = lay + (" — MOVE every text of this device above y = 940: the engine's captions own the "
                                 "bottom 13 % of the frame (a bottom bar may stay, empty or as a picture edge).")
        sigs.append(g)
    s["signatures"] = sigs[:10]
    gw = s.get("genome_wants") if isinstance(s.get("genome_wants"), dict) else {}
    s["genome_wants"] = {k: str(v) for k, v in gw.items() if k in menus and str(v) in menus[k]}
    s["captions"] = dict(s.get("captions") or {}, ours="bottom (locked by the engine), small, never over the graphics")
    s["style_name"] = re.sub(r"[^\w &'-]", "", str(s.get("style_name") or "Learned")).strip()[:40] or "Learned"
    return s


def _scrub(text: str, channel: str) -> str:
    if not channel or len(channel) < 3:
        return text
    return re.sub(re.escape(channel), "the reference", text, flags=re.I)


def scrub_name(channel: str, an: dict, title: str = "") -> str:
    """The reference channel's name when it must be kept off screen — "" when the channel IS part of the story (an
    official club / company / broadcaster channel: "Leicester City" learning for a Leicester City film is content,
    not branding, and scrubbing it would erase the subject)."""
    ch = str(channel or "").strip()
    if len(ch) < 3:
        return ""
    story = " ".join([str(title or "")] + [str(x) for k in ("people", "brands", "places", "nouns", "motifs")
                                            for x in (an or {}).get(k) or []]
                     + [str((an or {}).get(k) or "") for k in ("main_person", "first_place")]).lower()
    words = [w for w in re.findall(r"[a-z0-9]{3,}", ch.lower()) if w not in ("the", "official", "channel", "tv", "fc")]
    if ch.lower() in story or (words and all(w in story for w in words)):
        return ""
    return ch


def style_md(spec: dict, ref: dict, meta: dict) -> str:
    """STYLE.md for the library (and the reviewer): the spec in words."""
    L = [f"# {spec.get('style_name', 'Learned')} — a learned edit style ({VERSION})", "",
         f"Reference: \"{ref.get('title', '')}\" (youtu.be/{ref.get('id', '')}, {ref.get('views', 0):,} views, "
         f"{ref.get('ratio', '?')}x its channel's median of {ref.get('median', 0):,}). Technique only — no channel name, "
         f"logo, sting or wording is reused. Learned {meta.get('written', '')} for \"{meta.get('first_title', '')}\".", "",
         "## The grammar", str(spec.get("grammar") or ""), "", "## Rules"]
    L += [f"{i + 1}. {r}" for i, r in enumerate(spec.get("rules") or [])]
    L += ["", "## Palette", ", ".join(f"{k} `{v}`" for k, v in (spec.get("palette") or {}).items()), "", "## Type"]
    for k, v in (spec.get("type") or {}).items():
        if isinstance(v, dict):
            L.append(f"- {k}: {v.get('font', '')} {v.get('weight', '')} {v.get('case', '')} {v.get('size_px', '')} px — "
                     f"{v.get('look', '')}")
    L += ["", "## Signature edits (1920x1080, seconds from the scene start)"]
    for g in spec.get("signatures") or []:
        L.append(f"**{g.get('id')} — {g.get('name', '')}** ({g.get('seconds')} s; serves: {g.get('serves', '')}; "
                 f"ground: {g.get('ground', '')}). Layout: {g.get('layout', '')} Motion: {g.get('motion', '')} "
                 f"Colour: {g.get('colour', '')} Type: {g.get('type', '')}")
    for k in ("pacing", "footage", "captions", "sound"):
        v = spec.get(k)
        if isinstance(v, dict):
            L += ["", f"## {k.title()}"] + [f"- {a}: {b}" for a, b in v.items()]
    if spec.get("assets"):
        L += ["", "## Assets", ", ".join(f"{a.get('id')} @ {a.get('when')}" for a in spec["assets"] if isinstance(a, dict))]
    if spec.get("genome_wants"):
        L += ["", "## Genome wants", ", ".join(f"{k} {v}" for k, v in spec["genome_wants"].items())]
    return "\n".join(L) + "\n"


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# 3 — build the kit
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
CONTRACT = """THE KIT CONTRACT (Frontier kits.py — read every line; a kit that breaks it renders nothing):
Each scene is one HTML page rendered frame by frame in headless Chromium at 1920x1080, 30 fps. Your kit.js is pasted
into the page AFTER these globals (do not redeclare them):
  S        the scene JSON: the fields of your prompt examples (as the director filled them) + "type", "duration",
           "palette" (= kit.json palette), "seed"; media the engine adds: S.ground (data URI JPEG of the real footage at
           that moment, blurred / dimmed by kit.json "grounds"), S.photo (data URI of a REAL photo of S.subject, only for
           "photo_types" — MAY BE MISSING: then lay the scene out in type, never an empty frame or initials),
           S.frame (data URI of the sharp footage frame, only for "frame_types").
           Never read S.words, S.cue, S.at, S.part, S.dur (the engine strips them). Every field may be missing: default it.
  P = S.palette, W=1920, H=1080, D = S.duration, OUT = D-0.45 (the exit starts)
  clamp(x,a=0,b=1), seg(t,a,b) (0..1 progress), lerp(a,b,p), eo5 eo3 eio3 ei3 (easings), rnd() (seeded random),
  $(html) -> element, esc(s), fmt(v,dec) (thousands separators), typed(s,n) (first n chars + cursor), lines(el)
  (wrap words into line masks for a line rise), fit(el,maxW,big,small) (shrink one line to fit), grain(opacity),
  scene (the div to build into), ground (div behind: S.ground is already its background-image), vig (vignette div),
  parts = {} (your scratch object).
You MUST define:  function build() { ... }   (lay the scene out once; switch on S.type)
                  function frame(t) { ... }  (set every animated property from t alone, 0 <= t <= D)
Deterministic: everything a function of t (no Date, no Math.random — use rnd() in build(), no CSS transitions /
animations, no requestAnimationFrame, no fetch, no external URLs). Images from data URIs: decode with
`window.__wait = Promise.all([...])` set inside build() so the page waits before frame 0.
Fonts: only the families you declare in kit.json "fonts" (CSS family name you choose -> a bundled file).
Text on screen comes ONLY from S fields (the director writes them in the narration's language: Czech, Polish, German
or English): never print a fixed English word yourself. Long strings must fit: use fit() or measured wrapping.
Keep y > 940 free of text (captions live there). Smoothstep / ease-in-out for anything that moves the frame (peak
speed <= 1.5x the average), no bounce or elastic on type, no flips; a slow continuous camera drift is good.
Every scene must read complete at its min_s (it may be cut short) and may leave on the last 0.45 s (OUT..D).
Grounds: a scene sits either on its own designed ground (set ground.style.background / build canvases) or on the
footage (S.ground / S.frame); the reference decides which per device.

kit.json (one JSON object):
{"name": "[NAME]", "js": "kit.js", "label": "[LABEL]",
 "fonts": [["CSS Family", "File.ttf", "100 900", "normal"], ...],      (files from the bundled list only)
 "palette": {"ground": "#...", "ink": "#...", "accent": "#...", ...},
 "types": {"<type>": seconds, ...},  "min_s": {"<type>": seconds, ...},
 "photo_types": ["<types that show a real person's photo>"], "frame_types": ["<types drawn on the sharp footage>"],
 "grounds": {"<type>": [blur_px, brightness, saturation]},             (how S.ground is prepared per type)
 "sounds": {"<type>": [[second, "sfx", dB], ...]},   (negative second = from the end; sfx names: [SOUNDS])
 "prompt": "<see below>"}
The "prompt" string teaches the director: first line "- graphic — a [LABEL] scene: <one sentence of the grammar>.
One of:", then ONE line per type, each a complete JSON example ON ITS OWN LINE starting with {"tool": "graphic",
"cue": N, "words": "...", "type": "<type>", ...fields your JS reads...} with REAL values from THIS film's story,
then 3-6 lines of placement rules (which narration moment each type serves, how often, never two of the same type in
a row, where the title goes). Field names must match what kit.js reads (and never "words", "part", "at", "dur").
A person's photo arrives only when the example carries "subject" (the person's full name) and "query" (a photo search).

look_overrides.json (optional engine look keys, ids are checked by the engine; omit what you are unsure of):
{"fx": {"grade": "<grade id>", "frame": "full", "push": "<push id>", "transitions": [{"id": "<id>", "at": "chapter",
 "max": 3}]}, "assets": [{"id": "<asset id>", "when": "<when key>"}]} — never captions, never graphics/kit keys."""

BUILD_PROMPT = """You are the motion designer of a premium faceless documentary channel. Build the graphics KIT for ONE
film, in the edit style learned from a viral reference (the STYLE spec below). Robin, the owner: "be EXTREMELY
creative, make the best edit you can — invent the motion graphics"; parameter variety (another font / colour on the
same templates) is NOT a new style: every type below is a device with its own layout, motion and ground.

THE FILM: "[TITLE]" — [ABOUT]
People: [PEOPLE] · Places: [PLACES] · Era: [ERA] · Language of the narration: [LANG]
[BRIEF]

THE LEARNED STYLE (technique only; never the reference channel's name, logo or branding):
[SPEC]

[CONTRACT]

A WORKED EXAMPLE of a finished learned kit (another film, another style — it shows the contract and the craft level,
NOT the look you should make; your look comes from the spec above):
=== kit.json (excerpt) ===
[EX_JSON]
=== kit.js (excerpt) ===
[EX_JS]

Write the kit now: [NTYPES] scene types — one per signature edit of the spec (its id as the type name), plus a "title"
type when the spec has no title device. kit.js 20-45 KB, complete, careful JavaScript (every field defaulted, every
array checked). Reply with exactly three fenced files and nothing else:
=== kit.json ===
```json
...
```
=== kit.js ===
```js
...
```
=== look_overrides.json ===
```json
...
```"""


def _example_kit() -> tuple:
    """(kit.json excerpt, kit.js excerpt) of a learned kit from the library — the contract and the craft level."""
    for d in [LIB / "espionage_void" / "kit", LIB / "business_brandglow" / "kit"] + \
             [Path(e["kit"]).parent for e in library() if e.get("kit")]:
        try:
            kj = json.loads((d / "kit.json").read_text(encoding="utf-8"))
            js = (d / "kit.js").read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        if len(js) > 400_000:
            continue
        ex = {k: kj[k] for k in ("name", "js", "label", "fonts", "palette", "types", "min_s", "photo_types",
                                 "frame_types", "grounds") if k in kj}
        ex["sounds"] = {k: v for k, v in list((kj.get("sounds") or {}).items())[:3]}
        ex["prompt"] = "\n".join(str(kj.get("prompt") or "").splitlines()[:9]) + "\n  ..."
        return json.dumps(ex, ensure_ascii=False)[:5000], js[:26000] + "\n/* ... (the rest of the example kit) */"
    return "{}", "/* no example */"


def _files(reply: str) -> dict:
    """{"kit.json": text, "kit.js": text, "look_overrides.json": text} from a reply with fenced files."""
    out = {}
    for m in re.finditer(r"===\s*([A-Za-z_.]+)\s*===\s*```[a-zA-Z]*\s*\n(.*?)```", reply or "", re.S):
        out[m.group(1).strip()] = m.group(2)
    if "kit.js" not in out:
        js = re.findall(r"```(?:js|javascript)\s*\n(.*?)```", reply or "", re.S)
        if js:
            out["kit.js"] = max(js, key=len)
    if "kit.json" not in out:
        for blk in re.findall(r"```json\s*\n(.*?)```", reply or "", re.S):
            v = _json_obj(blk)
            if v.get("types"):
                out["kit.json"] = blk
            elif v and "look_overrides.json" not in out:
                out["look_overrides.json"] = blk
    return out


def kit_name(title: str) -> str:
    return "gen_" + _slug(title, 18).replace("-", "_") + "_" + hashlib.sha1(title.encode("utf-8")).hexdigest()[:4]


def _sounds() -> list:
    try:
        from lookreg import common
        return sorted(common.SOUNDS)
    except Exception:                                           # noqa: BLE001
        return ["whoosh", "hit", "riser", "tap", "paper", "shutter", "click", "static", "typekey", "sub_drop", "flash"]


def fix_manifest(kj: dict, name: str, label: str, channel: str = "") -> tuple:
    """kit.json made safe for kits.register_gen_kit: our name, fonts that exist, sane durations, examples that parse,
    subsets that exist, known sound names. (manifest, [notes])."""
    notes = []
    kj = dict(kj) if isinstance(kj, dict) else {}
    kj["name"], kj["js"] = name, "kit.js"
    kj["label"] = (_scrub(str(kj.get("label") or label), channel) or label)[:60]
    fonts = []
    for f in kj.get("fonts") or []:
        if isinstance(f, (list, tuple)) and len(f) >= 2 and _font_ok(str(f[1])):
            fonts.append([str(f[0]), str(f[1]), str(f[2] if len(f) > 2 else "400"), str(f[3] if len(f) > 3 else "normal")])
        elif isinstance(f, (list, tuple)) and len(f) >= 2:
            notes.append(f"font {f[1]} is not bundled with cs/pl/de letters — dropped")
    if not fonts:
        fonts = [["Kit Sans", "InterVar.ttf", "100 900", "normal"]]
    kj["fonts"] = fonts
    types = {}
    for t, d in (kj.get("types") or {}).items() if isinstance(kj.get("types"), dict) else []:
        tt = re.sub(r"[^a-z0-9_]", "", str(t).lower())
        try:
            types[tt] = round(min(14.0, max(2.0, float(d))), 2)
        except (TypeError, ValueError):
            continue
    kj["types"] = types
    ms = kj.get("min_s") if isinstance(kj.get("min_s"), dict) else {}
    kj["min_s"] = {t: round(min(types[t], max(1.6, float(ms.get(t) or types[t] * 0.7))), 2) for t in types
                   if _num_ok(ms.get(t, 0))}
    for k in ("photo_types", "frame_types"):
        kj[k] = [t for t in (kj.get(k) or []) if t in types]
    gr = kj.get("grounds") if isinstance(kj.get("grounds"), dict) else {}
    kj["grounds"] = {t: [float(v[0]), float(v[1]), float(v[2])] for t, v in gr.items()
                     if t in types and isinstance(v, (list, tuple)) and len(v) == 3 and all(_num_ok(x) for x in v)}
    snd = kj.get("sounds") if isinstance(kj.get("sounds"), dict) else (kj.get("sound") or {})
    names = set(_sounds())
    clean = {}
    for t, marks in (snd.items() if isinstance(snd, dict) else []):
        if t not in types or not isinstance(marks, list):
            continue
        keep = [[float(m[0]), str(m[1]), float(m[2])] for m in marks if isinstance(m, (list, tuple)) and len(m) == 3
                and _num_ok(m[0]) and _num_ok(m[2]) and str(m[1]) in names]
        if keep:
            clean[t] = keep[:10]
    kj["sounds"] = clean
    kj.pop("sound", None)
    pal = kj.get("palette") if isinstance(kj.get("palette"), dict) else {}
    kj["palette"] = {str(k): str(v) for k, v in pal.items() if re.match(r"^#[0-9A-Fa-f]{6}$", str(v))} or \
        {"ground": "#0B0B0C", "ink": "#F2F2F2", "accent": "#E8B23A"}
    # the director's examples: one JSON line per type, never the stripped fields as the kit's own
    lines, have = [], set()
    for line in str(kj.get("prompt") or "").splitlines():
        s = line.strip()
        if s.startswith("{"):
            v = _json_obj(s)
            if not v or str(v.get("type") or "") not in types:
                notes.append(f"example dropped: {s[:60]}")
                continue
            v.setdefault("tool", "graphic")
            have.add(v["type"])
            line = "  " + json.dumps(v, ensure_ascii=False)
        lines.append(_scrub(line, channel))
    kj["prompt"] = "\n".join(lines)
    for t in types:
        if t not in have:
            notes.append(f"type {t} has no example in the prompt (the director cannot ask for it)")
    kj["learned"] = True
    return kj, notes


def _num_ok(v) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


BUILD_TOKENS = 32000
OPUS_WRITER = "claude-opus-5-6"
# models whose API route cannot turn thinking off (make_video._claude_try6 drops "thinking: disabled" when it is
# refused): their thinking is spent out of max_tokens (memory sonnet5-thinking-eats-max-tokens)
THINKERS = r"opus-5-[56]|sonnet-5-[56]|haiku-5-5|fable"


def writers(engine) -> list:
    """The kit writers, in order: REFLEARN_MODEL (claude-opus-5-6), then the engine's script model. Speed 10-23 (Fr-P1,
    REFLEARN_MODEL=claude-sonnet-5): the script model asked first leaves ONE writer (the list is de-duplicated), as
    before; REFLEARN_BACKUP_WRITER=1 (default 0 until the A/B: a creator who picked the Style learner chose its cost)
    adds Opus as the second writer then, as Sonnet was Opus's."""
    first = _env("REFLEARN_MODEL", OPUS_WRITER)
    models = list(dict.fromkeys(m for m in (first, getattr(engine, "SCRIPT_MODEL", "")) if m))
    if len(models) == 1 and models[0] != OPUS_WRITER and \
            _env("REFLEARN_BACKUP_WRITER", "0").lower() in ("1", "true", "on", "yes"):
        models.append(OPUS_WRITER)
    return models


def build_tokens(model: str) -> int:
    """max_tokens of the kit writer's call: 32000, plus REFLEARN_THINK_ROOM (default 0, at most 64000 in all) for a
    writer that thinks whatever it is asked (THINKERS, REFLEARN_THINKERS). Concorde 10-22: Opus 5.5 refused
    "thinking: disabled", thought through most of its 32000 and stopped at max_tokens with 22806 chars of a kit and no
    usable files; Sonnet then wrote the kit (6.6 min for the build). The room is opt-in until an A/B shows the Opus
    kit is worth its minutes."""
    room = max(0, int(_envf("REFLEARN_THINK_ROOM", 0)))
    if room and re.search(_env("REFLEARN_THINKERS", THINKERS), str(model or ""), re.I):
        return min(64000, BUILD_TOKENS + room)
    return BUILD_TOKENS


def _cut_short(reply: str) -> bool:
    """A reply that ends inside a fenced file (an odd number of ``` fences): it ran out of max_tokens."""
    return bool(reply) and str(reply).count("```") % 2 == 1


def build_kit(engine, title: str, an: dict, genome: dict, spec: dict, clock: Clock, out: Path,
              channel: str = "") -> dict:
    """Claude writes the kit into `out` (kit.json, kit.js, look_overrides.json). {"name", "notes"} or {}."""
    name = kit_name(title)
    label = f"{spec.get('style_name', 'Learned').upper()} (learned)"
    ex_json, ex_js = _example_kit()
    sigs = spec.get("signatures") or []
    ntypes = f"{max(5, min(9, len(sigs)))}-{max(6, min(10, len(sigs) + 1))}"
    spec_txt = json.dumps({k: v for k, v in spec.items() if k not in ("niche_tags", "fits", "avoid_genres")},
                          ensure_ascii=False, indent=0)[:14000]
    lang = str(an.get("language") or an.get("channel_language") or "en")
    contract = (CONTRACT.replace("[NAME]", name).replace("[LABEL]", label)
                .replace("[SOUNDS]", ", ".join(_sounds())))
    prompt = (BUILD_PROMPT.replace("[TITLE]", title).replace("[ABOUT]", _about(an))
              .replace("[PEOPLE]", ", ".join(an.get("people") or []) or "-")
              .replace("[PLACES]", ", ".join(an.get("places") or []) or "-").replace("[ERA]", str(an.get("era") or "-"))
              .replace("[LANG]", lang).replace("[BRIEF]", _brief_text(engine, an, genome)[:1500])
              .replace("[SPEC]", spec_txt).replace("[CONTRACT]", contract + "\nBundled fonts: " + _fonts_line())
              .replace("[EX_JSON]", ex_json).replace("[EX_JS]", ex_js).replace("[NTYPES]", ntypes))
    files = {}
    for model in writers(engine):
        if clock.left() < 240:
            if real_cause_on():         # speed 10-23 (Fr-P3): not asked for lack of time — a later render tries again
                clock.block("budget", f"{max(0, round(clock.left()))} s left: no time to ask the kit writer {model}")
            break
        reply = _ask(engine, clock, "build", prompt, model=model, max_tokens=build_tokens(model))
        files = _files(reply)
        if files.get("kit.js") and _json_obj(files.get("kit.json") or "").get("types"):
            break
        clock.log(f"  learn: build — {model} gave no usable kit files"
                  + (f" ({len(reply)} chars" + ("; the reply was cut short — it ran out of max_tokens, and a writer "
                                                "that cannot turn its thinking off spends them thinking "
                                                "(REFLEARN_MODEL=claude-sonnet-5 or REFLEARN_THINK_ROOM)"
                                                if _cut_short(reply) else "") + ")" if reply else ""))
        files = {}
    if not files:
        return {}
    ch = scrub_name((spec.get("_ref") or {}).get("channel"), an, title)
    kj, notes = fix_manifest(_json_obj(files["kit.json"]), name, label, ch)
    js = _scrub(files["kit.js"], ch)
    lo = _json_obj(files.get("look_overrides.json") or "{}")
    out.mkdir(parents=True, exist_ok=True)
    _write(out / "kit.js", js)
    _write(out / "kit.json", kj)
    lo2, lo_wants = split_axes(overrides(lo, kj, spec))
    _write(out / "look_overrides.json", lo2)
    return {"name": name, "notes": notes, "wants": lo_wants}


def overrides(lo: dict, kj: dict, spec: dict) -> dict:
    """look_overrides.json: the model's look keys (the engine checks every id), never captions or the kit's own keys;
    the learned palette kept (no reskin); the docgfx chapter / title cards off when the kit draws its own; the spec's
    asset palette. The genome's axes in it (frame, grade, text devices, music ...) are moved to the genome's wants by
    split_axes() before the file is written: the genome is built around them and the creator's brief wins there."""
    lo = dict(lo) if isinstance(lo, dict) else {}
    if set(lo) == {"look"} and isinstance(lo["look"], dict):
        lo = dict(lo["look"])
    for k in ("captions", "center_subtitles", "graphics", "kit", "genkit", "pacing", "youtube", "accent",
              "caption_accent"):
        lo.pop(k, None)
    lo["kit_palette"], lo["kit_fonts"] = False, False
    types = set(kj.get("types") or {})
    cin = dict(lo.get("cinema") or {}) if isinstance(lo.get("cinema"), dict) else {}
    if types & {"chapter", "part", "act"} or any(t.startswith("chap") for t in types):
        cin["chapter_cards"] = False
    if "title" in types or any(t.startswith("title") for t in types):
        cin["title_card"] = False
    if cin:
        lo["cinema"] = cin
    if not lo.get("assets") and spec.get("assets"):
        lo["assets"] = [a for a in spec["assets"] if isinstance(a, dict) and a.get("id")][:4]
    return lo


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# 4 — validate
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
OVERFLOW_JS = r"""(()=>{const out=[];const all=document.querySelectorAll('#scene *');
const vis=(e)=>{let r=e.getBoundingClientRect();let L=r.left,T=r.top,R=r.right,B=r.bottom;let x=e.parentElement;
 while(x&&x!==document.body){const cs=getComputedStyle(x);if(cs.overflow!=='visible'||cs.overflowX!=='visible'||cs.overflowY!=='visible'||cs.clipPath!=='none'){
  const q=x.getBoundingClientRect();L=Math.max(L,q.left);T=Math.max(T,q.top);R=Math.min(R,q.right);B=Math.min(B,q.bottom);}x=x.parentElement;}
 return [L,T,R,B,r];};
for(const e of all){let txt='';for(const n of e.childNodes){if(n.nodeType===3)txt+=n.textContent;}txt=txt.trim();if(!txt)continue;
let op=1,x=e;while(x&&x!==document.body){const cs=getComputedStyle(x);op*=parseFloat(cs.opacity||1);if(cs.display==='none'||cs.visibility==='hidden'){op=0;break;}x=x.parentElement;}
if(op<0.3)continue;const [L,T,R,B,r]=vis(e);if(R-L<3||B-T<3)continue;
if(r.width<3||r.height<3)continue;
const clip=(L<-3&&R>3)||(R>1923&&L<1917)||(T<-3&&B>3)||(B>1083&&T<1077);
const cs=getComputedStyle(e);const box=(cs.overflow==='hidden'||cs.overflowX==='hidden')&&e.scrollWidth>e.clientWidth+6;
const low=B>950&&T<1078&&R>0&&L<1920;
if(clip||box)out.push({kind:clip?'clipped':'overflow',text:txt.slice(0,48),box:[L|0,T|0,R|0,B|0]});
else if(low)out.push({kind:'caption_zone',text:txt.slice(0,48),box:[L|0,T|0,R|0,B|0]});}
return out.slice(0,10);})()"""


def _test_media(kit: str, sc: dict, media: dict, tmp: Path) -> dict:
    """A test scene with grounds / photo / frame like the engine would give it (docgfx.ground_uri)."""
    import kits
    sc = dict(sc)
    try:
        import docgfx
        g = media.get("ground")
        if g:
            b, br, sa = kits._grounds(kit, sc["type"])
            sc["ground"] = docgfx.ground_uri(Path(g), b, br, tmp, sat=sa)
            if sc["type"] in (kits.KITS[kit].get("frame_types") or ()):
                sc["frame"] = docgfx.ground_uri(Path(g), 0, 1.0, tmp, sat=1.0)
        if sc["type"] in (kits.KITS[kit].get("photo_types") or ()) and media.get("photo"):
            import motion
            sc["photo"] = motion.image_data_uri(Path(media["photo"]))
    except Exception:                                           # noqa: BLE001
        pass
    sc["seed"] = 11
    return sc


def _times(d: float) -> list:
    return [round(min(1.3, d * 0.3), 2), round(d * 0.58, 2), round(max(d * 0.8, d - 0.7), 2)]


def gate(log=print) -> tuple:
    """(ok, why, lock file handle or None) — may a Chromium render run on this machine now? A pod (Linux, RUNPOD_*)
    just runs; a Mac needs memory level >= REFLEARN_MIN_MEM_LEVEL (40), >= REFLEARN_MIN_DISK_GB (20) GB free on / and
    the shared render lock (FRONTIER_RENDER_LOCK, the 3D renderer's gpu lock) within REFLEARN_LOCK_WAIT_S (90 s)."""
    if sys.platform != "darwin":
        return True, "not a Mac", None
    try:
        lv = int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True,
                                timeout=10).stdout.strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        lv = 100
    free = shutil.disk_usage("/").free / 1e9
    need_lv, need_gb = _envf("REFLEARN_MIN_MEM_LEVEL", 40), _envf("REFLEARN_MIN_DISK_GB", 20)
    if lv < need_lv or free < need_gb:
        return False, f"Mac gate: memory level {lv} (needs {need_lv:g}), {free:.0f} GB free (needs {need_gb:g})", None
    if _env("REFLEARN_LOCK_HELD") in ("1", "true", "yes") or _env("FRONTIER_GPU_LOCK_HELD") == "1":
        return True, "render lock held by the caller", None
    path = Path(_env("FRONTIER_RENDER_LOCK") or (Path.home() / "pharos3d" / ".gpu.lock"
                                                  if (Path.home() / "pharos3d").is_dir()
                                                  else Path.home() / ".frontier" / "render.lock"))
    held = _held_by_ancestor(path)
    if held:                                            # a job started under gpurun.py: the lock is ours already
        return True, f"render lock held by this job's own launcher ({held})", None
    try:
        import fcntl
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "a+")
        t0, holder = time.time(), ""
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not holder:
                    fh.seek(0)
                    holder = fh.read().strip()[:80]
                if time.time() - t0 > _envf("REFLEARN_LOCK_WAIT_S", 90):
                    fh.close()
                    return False, f"the render lock is held ({holder or 'another render'})", None
                time.sleep(2)
        fh.seek(0)
        fh.truncate()
        fh.write(f"reflearn validate pid {os.getpid()} since {time.strftime('%H:%M:%S')}\n")
        fh.flush()
        return True, "gate open", fh
    except (OSError, ImportError) as e:
        return True, f"no lock ({e})", None


def _held_by_ancestor(path: Path) -> str:
    """The lock's holder line when the holder is this process or one of its ancestors (gpurun.py -> gate.sh -> this
    python, or the app's render worker): taking the lock again would wait for ourselves (review 10-04: every learn
    under gpurun waited 90 s and fell back to the DOM mock). "" otherwise."""
    try:
        holder = Path(path).read_text(encoding="utf-8").strip()
        m = re.search(r"pid (\d+)", holder)
        if not m:
            return ""
        want, pid = int(m.group(1)), os.getpid()
        for _ in range(8):
            if pid == want:
                return holder[:80]
            pid = int(subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True,
                                     timeout=5).stdout.strip() or 0)
            if pid <= 1:
                return ""
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return ""


def _release(fh) -> None:
    if fh is None:
        return
    try:
        import fcntl
        fh.seek(0)
        fh.truncate()
        fh.flush()
        fcntl.flock(fh, fcntl.LOCK_UN)
        fh.close()
    except Exception:                                           # noqa: BLE001
        pass


def failfast_on() -> bool:
    """REFLEARN_FAILFAST (speed 10-23, Fr-P2; default on): a kit page whose script never ran fails at once instead of
    after the 45-s wait, and the kit.js lint (REFLEARN_LINT, default on) runs before every check. =0: as before."""
    return _env("REFLEARN_FAILFAST", "1").lower() not in ("0", "false", "off", "no")


_JS_KEYWORDS_BEFORE_RX = {"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw",
                          "yield", "await", "instanceof"}


def _js_top_decls(src: str) -> list:
    """Top-level declarations of a classic script: [(keyword, name, offset, column, first)] for const / let / var /
    function / class at brace, paren and bracket depth 0 — every name of a `const a = 1, b = 2` list (first = False
    after the first, offset = the name's), strings, template literals, comments and regex literals skipped. A small
    scanner, not a parser: enough to find a redeclared page global."""
    out, i, n = [], 0, len(src)
    depth = 0                       # (, [, { together: a declaration counts only at 0
    tpl = []                        # the depth at which an open ${ of a template literal returns to the template
    prev = ""                       # the last significant token (for "is this / a regex?")
    decl = ""                       # the const / let / var whose declarator list is open at depth 0
    while i < n:
        c = src[i]
        if c in " \t\r\n":
            if c == "\n" and decl and depth == 0 and not (len(prev) == 1 and prev in ",=+-*/%&|?:<>!^~([."):
                decl = ""           # automatic semicolon insertion ends the list
            i += 1
            continue
        if c == ";" and depth == 0:
            decl = ""
        if c == "," and depth == 0 and decl:
            k = i + 1
            while k < n and src[k] in " \t\r\n":
                k += 1
            m = re.match(r"[A-Za-z_$][\w$]*", src[k:])
            if m:
                out.append((decl, m.group(0), k, k - (src.rfind("\n", 0, k) + 1), False))
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c in "'\"":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            i, prev = j + 1, "str"
            continue
        if c == "`" or (c == "}" and tpl and tpl[-1] == depth):
            if c == "}":
                tpl.pop()
            j = i + 1
            while j < n:
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "`":
                    break
                if src[j] == "$" and j + 1 < n and src[j + 1] == "{":
                    break
                j += 1
            if j < n and src[j] == "$":
                tpl.append(depth)
                i, prev = j + 2, "("
            else:
                i, prev = j + 1, "str"
            continue
        if c == "/" and (prev == "" or prev in _JS_KEYWORDS_BEFORE_RX or
                         (len(prev) == 1 and prev in "(,=:[!&|?{};+-*%<>~^")):
            j, cls = i + 1, False
            while j < n and src[j] != "\n":
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "[":
                    cls = True
                elif src[j] == "]":
                    cls = False
                elif src[j] == "/" and not cls:
                    break
                j += 1
            j += 1
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            i, prev = j, "str"
            continue
        if c in "([{":
            depth += 1
            i, prev = i + 1, c
            continue
        if c in ")]}":
            depth = max(0, depth - 1)
            i, prev = i + 1, c
            continue
        if c.isalpha() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            word = src[i:j]
            dotted = prev == "."
            expr = word in ("function", "class") and (prev in _JS_KEYWORDS_BEFORE_RX or
                                                      (len(prev) == 1 and prev in "=(,:?!&|+-*/%<>[~^"))
            if depth == 0 and not dotted and not expr and word in ("const", "let", "var", "function", "class"):
                k = j
                while k < n and src[k] in " \t\r\n*":
                    k += 1
                m = re.match(r"[A-Za-z_$][\w$]*", src[k:])
                if m and not (word == "let" and src[k:k + 1] in "=("):
                    col = i - (src.rfind("\n", 0, i) + 1)
                    out.append((word, m.group(0), i, col, True))
                    decl = word if word in ("const", "let", "var") else ""
            i, prev = j, word
            continue
        i, prev = i + 1, c
    return out


def _page_prelude() -> str:
    """kits.PAGE's script up to where kit.js is pasted in (a scene of {}): what the kit is parsed after."""
    import kits
    page = kits.PAGE
    a = page.index("<script>") + len("<script>")
    return page[a:page.index("__KITJS__")].replace("__SCENE__", "{}")


def _prelude_globals() -> dict:
    """{name: "lexical" | "function" | "var"} — what kits.PAGE declares before the kit is pasted in."""
    try:
        src = _page_prelude()
    except Exception:                                           # noqa: BLE001
        return {}
    return {name: ("function" if kw == "function" else "var" if kw == "var" else "lexical")
            for kw, name, _o, _c, _f in _js_top_decls(src)}


def _node() -> str:
    """A node binary for the kit.js parse check: PATH's, else the one Playwright ships with its driver (it is there
    wherever Chromium can run); "" when there is none."""
    n = shutil.which("node")
    if n:
        return n
    try:
        import playwright
        d = Path(playwright.__file__).resolve().parent / "driver"
        for p in (d / "node", d / "node.exe"):
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
    except Exception:                                           # noqa: BLE001
        pass
    return ""


# compiles (never runs) a file as a CLASSIC script, as the page's <script> is: `const module` is legal there (it is
# not in node's CommonJS wrapper) and a top-level `return` is not
_PARSE_JS = ("try{new (require('vm').Script)(require('fs').readFileSync(process.argv[1],'utf8'),{filename:'page.js'})}"
             "catch(e){process.stderr.write(String(e&&e.stack||e));process.exit(3)}")


def js_redeclared(js: str) -> tuple:
    """What a JS parser says of kit.js pasted into kits.PAGE's script (compiled, never run): (verdict, line) — ""
    when it parses, the name of an identifier declared twice ("Identifier 'parts' has already been declared") with
    the kit.js line of that declaration (0 = not known), "?" for another SyntaxError; (None, 0) when no parser could
    run here (no node)."""
    node = _node()
    if not node:
        return None, 0
    tmp = Path(tempfile.mkdtemp(prefix="reflearn_lint_"))
    try:
        pre = _page_prelude()
        p = tmp / "page.js"
        p.write_text(pre + js + "\n", encoding="utf-8")
        r = subprocess.run([node, "-e", _PARSE_JS, str(p)], capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            return "", 0
        if r.returncode != 3:
            return None, 0                                      # node itself failed, not the kit
        m = re.search(r"Identifier '([^']+)' has already been declared", r.stderr or "")
        if not m:
            return "?", 0
        ln = re.match(r"\s*page\.js:(\d+)", r.stderr or "")
        return m.group(1), max(0, int(ln.group(1)) - pre.count("\n")) if ln else 0
    except Exception:                                           # noqa: BLE001 - no verdict: nothing is rewritten
        return None, 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _lint_scan(js: str, page_globals: dict) -> tuple:
    """(edits, fatal) — the scanner's reading of kit.js against the page globals: edits [(name, offset, length,
    line, kw)] that turn a top-level declaration of an assignable page global into an assignment, fatal lines for
    what cannot be rewritten."""
    edits, fatal, seen = [], [], {}
    for kw, name, off, col, first in _js_top_decls(js):
        line = js.count("\n", 0, off) + 1
        lexical = kw in ("const", "let", "class")
        g = page_globals.get(name)
        if g:
            assignable = g in ("function", "var") or (g == "lexical" and name in _ASSIGNABLE_PAGE_LETS)
            if kw in ("const", "let", "var") and first and col == 0 and assignable and \
                    not (kw == "var" and g in ("function", "var")):
                edits.append((name, off, len(kw) + len(re.match(r"\s*", js[off + len(kw):]).group(0)), line, kw))
            elif kw == "var" and g in ("function", "var"):
                pass                                            # legal in a classic script
            elif kw == "function" and g == "function":
                pass                                            # the kit's own version of a page helper: legal
            else:
                fatal.append(f"kit.js line {line}: '{kw} {name}' redeclares the page global '{name}' (kits.PAGE) — "
                             f"the whole page script is a SyntaxError; rename the kit's {name} (e.g. {name}_)")
        elif name in seen and (lexical or seen[name] in ("const", "let", "class")):
            fatal.append(f"kit.js line {line}: '{kw} {name}' declares {name} a second time (first: '{seen[name]} "
                         f"{name}') — a SyntaxError; keep one of them")
        seen.setdefault(name, kw)
    return edits, fatal


def _lint_apply(js: str, edits: list) -> tuple:
    """(js, fixed) with the declaration keyword of each edit dropped (from the end, so the offsets hold)."""
    fixed = []
    for name, off, ln, line, kw in sorted(edits, key=lambda e: -e[1]):
        js = js[:off] + js[off + ln:]
        fixed.insert(0, f"kit.js line {line}: '{kw} {name}' redeclared the page's own {name} — now an assignment")
    return js, fixed


def lint_kit(js: str, page_globals: dict = None, parse=js_redeclared) -> tuple:
    """(js, fixed, fatal) — kit.js against the page it is pasted into (kits.PAGE), before any Chromium runs. A
    top-level const / let / var of a page global that may simply be assigned (the prelude's `let parts={}`, its
    `function fit/lines/grain`) becomes a plain assignment, which is what the kit meant: Concorde's learned kit.js
    line 63 `const parts = window.parts = window.parts || {};` was a SyntaxError ("Identifier 'parts' has already
    been declared") that no type survived, and the repair call did not fix it (8 -> 8 failing). A declaration is
    rewritten only when `parse` (js_redeclared: node compiles the page script) names exactly that identifier, on
    that line, as declared twice — a kit that parses is never touched, whatever the scanner thinks (a regex literal
    after `)` can fool it), and one declaration at a time (the parser reports the first). The page's `let _s`
    (rnd()'s seed state) is never assigned over. What cannot be rewritten — a page CONST redeclared (S, P, D, lerp,
    esc ...), a kit name declared twice, a function / class over a page `let` — comes back in `fatal` with its line,
    for the problems list the repair reads ("rename it"); nothing in `fatal` when the parser says the page parses. No
    parser here (None): nothing is rewritten, the scanner's edits come back as hints. `parse=None`: the scanner alone
    (tests)."""
    page_globals = _prelude_globals() if page_globals is None else page_globals
    if parse is None:
        edits, fatal = _lint_scan(js, page_globals)
        js, fixed = _lint_apply(js, edits)
        return js, fixed, fatal
    fixed, verdict = [], None
    for _ in range(8):
        got = parse(js)
        verdict, at = got if isinstance(got, tuple) else (got, 0)
        if not verdict or verdict == "?":
            break
        edits = [e for e in _lint_scan(js, page_globals)[0] if e[0] == verdict and (not at or e[3] == at)]
        if not edits:
            break
        js, f = _lint_apply(js, edits[:1])
        fixed += f
    if verdict == "":
        return js, fixed, []
    edits, fatal = _lint_scan(js, page_globals)
    if verdict is None:
        fatal = fatal + [f"kit.js line {line}: '{kw} {name}' may redeclare the page's own {name} (kits.PAGE) — if the "
                         f"page reports \"Identifier '{name}' has already been declared\", write it as an assignment "
                         f"({name} = ...)" for name, _o, _l, line, kw in edits]
    return js, fixed, fatal


_ASSIGNABLE_PAGE_LETS = ("parts",)      # the page's `let` globals a kit may simply assign (never _s: rnd()'s state)


def render_check(kit: str, scenes: list, out: Path, log=print) -> dict:
    """Chromium: 3 frames of each test scene (960x540 JPEG), the JS error, blank frames, clipped text.
    {type: {"frames": [...], "err", "blank", "static", "text": [...]}}."""
    import kits
    import numpy as np
    from PIL import Image
    from playwright.sync_api import sync_playwright
    try:                                                        # the engine's browser gate (a pod: a plain lock)
        import motion
        start_gate = motion._PW_START
    except Exception:                                           # noqa: BLE001
        start_gate = _LOCK
    out.mkdir(parents=True, exist_ok=True)
    res = {}
    pw = None
    with start_gate:
        pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"])
        for sc in scenes:
            t = sc["type"]
            if t in res and (res[t].get("err") or res[t].get("blank")):
                continue                                        # a type with two examples: its failure stands
            r = {"frames": [], "err": "", "blank": False, "static": False, "text": []}
            res[t] = r
            # a fresh page per scene, as kits.render does: set_content into a used page re-declares the page's
            # globals ("Identifier 'S' has already been declared") and the old window.__ready answers for it
            page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            perr = []
            page.on("pageerror", lambda e, perr=perr: perr.append(str(e)[:300]))
            try:
                page.set_content(kits.build_html(kit, sc), wait_until="load", timeout=60000)
                if perr and failfast_on() and page.evaluate("typeof window.renderFrame") != "function":
                    # speed 10-23 (Fr-P2): the page script died at its top level (a SyntaxError such as Concorde's
                    # "Identifier 'parts' has already been declared", or a throw before renderFrame is set), so
                    # window.__ready can never turn true: the same failure as the 45-s timeout below, without the wait
                    # (Concorde: 8 types x 45 s = 6 min per check, twice). REFLEARN_FAILFAST=0 waits as before.
                    r["err"] = perr[0]
                    continue
                ready_s = _envf("REFLEARN_READY_S", 0)
                page.wait_for_function("window.__ready===true",
                                       timeout=int(ready_s * 1000) if perr and ready_s > 0 else 45000)
                r["err"] = page.evaluate("window.__err||''") or (perr[0] if perr else "")
                arrs = []
                for i, tt in enumerate(_times(float(sc.get("duration") or 5))):
                    if r["err"]:
                        break
                    page.evaluate("(t)=>window.renderFrame(t)", tt)
                    r["err"] = page.evaluate("window.__err||''")
                    raw = page.screenshot(type="jpeg", quality=88, clip={"x": 0, "y": 0, "width": 1920, "height": 1080})
                    im = Image.open(io.BytesIO(raw)).convert("RGB").resize((960, 540), Image.LANCZOS)
                    p = out / f"{t}_{i}.jpg"
                    im.save(p, "JPEG", quality=86)
                    r["frames"].append(str(p))
                    arrs.append(np.asarray(im.resize((192, 108)), np.float32))
                    if i == 1:
                        r["text"] = page.evaluate(OVERFLOW_JS) or []
                if arrs:
                    r["blank"] = float(arrs[min(1, len(arrs) - 1)].std()) < 3.0
                    r["static"] = len(arrs) > 1 and float(np.abs(arrs[0] - arrs[-1]).mean()) < 0.3
                if perr and not r["err"]:
                    r["err"] = perr[0]
            except Exception as e:                              # noqa: BLE001 - a scene that times out is a failure
                r["err"] = r["err"] or (perr[0] if perr else "") or f"{type(e).__name__}: {str(e)[:300]}"
            finally:
                try:
                    page.close()
                except Exception:                               # noqa: BLE001
                    pass
        browser.close()
    finally:
        try:
            pw.stop()
        except Exception:                                       # noqa: BLE001
            pass
    return res


MOCK_JS = r"""
globalThis.window = globalThis; globalThis.self = globalThis;
function __style(){ const o={}; return new Proxy(o,{get:(t,k)=>{ if(k in t) return t[k]; if(k==='setProperty') return (a,b)=>{t[a]=b}; if(k==='getPropertyValue') return (a)=>t[a]||''; if(k==='removeProperty') return ()=>''; return ''; }, set:(t,k,v)=>{t[k]=v; return true;}}); }
function __ctx(){ const o={canvas:null}; return new Proxy(o,{get:(t,k)=>{ if(k in t) return t[k];
  if(k==='measureText') return (s)=>({width:String(s||'').length*20, actualBoundingBoxAscent:30, actualBoundingBoxDescent:8});
  if(k==='createImageData'||k==='getImageData') return (a,b,c,d)=>{const w=(typeof a==='number'?(c||a):1)|0, h=(typeof b==='number'?(d||b):1)|0; return {width:w,height:h,data:new Uint8ClampedArray(Math.max(1,w*h*4))}};
  if(k==='createLinearGradient'||k==='createRadialGradient'||k==='createConicGradient'||k==='createPattern') return ()=>({addColorStop(){}});
  if(k==='getTransform') return ()=>({a:1,b:0,c:0,d:1,e:0,f:0,invertSelf(){return this}});
  if(k==='getLineDash') return ()=>[]; if(k==='isPointInPath') return ()=>false;
  return function(){}; }, set:(t,k,v)=>{t[k]=v; return true;}}); }
function __el(tag){ const kids=[]; const attrs={}; const o={tagName:String(tag||'div').toUpperCase(), nodeName:String(tag||'div').toUpperCase(), nodeType:1, style:__style(), children:kids, childNodes:kids, dataset:{},
  classList:{add(){},remove(){},toggle(){},contains(){return false}}, offsetWidth:400, offsetHeight:80, clientWidth:400, clientHeight:80, scrollWidth:400, scrollHeight:80, offsetLeft:0, offsetTop:0,
  width:1920, height:1080, naturalWidth:1000, naturalHeight:800, videoWidth:1280, videoHeight:720, complete:true, src:'', _html:'', _text:'', parentNode:null, parentElement:null};
  const api={ appendChild(c){kids.push(c); try{c.parentNode=p; c.parentElement=p;}catch(e){} return c}, append(...cs){cs.forEach(c=>api.appendChild(c))}, prepend(c){kids.unshift(c)}, before(){}, after(){},
    insertBefore(c){kids.unshift(c); return c}, removeChild(c){const i=kids.indexOf(c); if(i>=0) kids.splice(i,1); return c}, remove(){}, replaceChildren(){kids.length=0}, replaceWith(){},
    insertAdjacentHTML(){kids.push(__el('div'))}, insertAdjacentElement(w,e){kids.push(e); return e},
    setAttribute(k,v){attrs[k]=String(v)}, getAttribute(k){return k in attrs?attrs[k]:null}, removeAttribute(k){delete attrs[k]}, setAttributeNS(n,k,v){attrs[k]=String(v)}, hasAttribute(k){return k in attrs},
    querySelector(){return __el('div')}, querySelectorAll(){return []}, getElementsByTagName(){return []}, getElementsByClassName(){return []}, closest(){return null}, matches(){return false},
    getBoundingClientRect(){return {x:0,y:0,left:0,top:0,right:400,bottom:80,width:400,height:80}}, getClientRects(){return []},
    getContext(){const c=__ctx(); return c}, toDataURL(){return 'data:image/png;base64,'}, addEventListener(){}, removeEventListener(){}, dispatchEvent(){return true},
    animate(){return {cancel(){},finish(){},pause(){},play(){},currentTime:0}}, getAnimations(){return []}, getTotalLength(){return 1000}, getPointAtLength(){return {x:0,y:0}},
    getBBox(){return {x:0,y:0,width:400,height:80}}, getComputedTextLength(){return 400}, cloneNode(){return __el(tag)}, focus(){}, blur(){}, decode(){return Promise.resolve()}, contains(){return false},
    play(){return Promise.resolve()}, pause(){}, load(){}, transferControlToOffscreen(){return __el('canvas')} };
  const p=new Proxy(o,{ get(t,k){ if(k in api) return api[k]; if(k==='innerHTML'||k==='outerHTML') return t._html; if(k==='textContent'||k==='innerText') return t._text;
      if(k==='firstChild'||k==='firstElementChild') return kids[0]||null; if(k==='lastChild'||k==='lastElementChild') return kids[kids.length-1]||null;
      if(k==='nextSibling'||k==='previousSibling'||k==='nextElementSibling'||k==='previousElementSibling'||k==='offsetParent') return null;
      if(k==='childElementCount') return kids.length; if(k==='sheet') return {insertRule(){},cssRules:[]};
      return t[k]; },
    set(t,k,v){ if(k==='innerHTML'||k==='outerHTML'){t._html=String(v); kids.length=0; const n=(String(v).match(/<[a-zA-Z]/g)||[]).length; for(let i=0;i<Math.min(n,1);i++){const c=__el('div'); c.parentNode=p; kids.push(c);} return true}
      if(k==='textContent'||k==='innerText'){t._text=String(v); return true} t[k]=v; return true; } });
  return p; }
var __byId={};
globalThis.document={ createElement:__el, createElementNS:(n,t)=>__el(t), createTextNode:(s)=>({nodeType:3,textContent:String(s)}), createDocumentFragment:()=>__el('frag'),
  getElementById:(id)=>__byId[id]||(__byId[id]=__el('div')), querySelector:()=>__el('div'), querySelectorAll:()=>[], getElementsByTagName:()=>[], getElementsByClassName:()=>[],
  body:__el('body'), head:__el('head'), documentElement:__el('html'), addEventListener(){}, removeEventListener(){},
  fonts:Object.assign([], {ready:Promise.resolve(), load:()=>Promise.resolve([]), check:()=>true, add(){}, delete(){}}) };
globalThis.Image = class { constructor(w,h){ const e=__el('img'); e.width=w||1000; e.height=h||800; return e; } };
globalThis.FontFace = class { constructor(){ this.loaded=Promise.resolve(this);} load(){return Promise.resolve(this)} };
globalThis.Path2D = class { constructor(){} moveTo(){} lineTo(){} bezierCurveTo(){} quadraticCurveTo(){} arc(){} arcTo(){} ellipse(){} rect(){} roundRect(){} closePath(){} addPath(){} };
globalThis.DOMMatrix = class { constructor(){ Object.assign(this,{a:1,b:0,c:0,d:1,e:0,f:0,m11:1,m12:0,m21:0,m22:1,m41:0,m42:0}); } translate(){return this} scale(){return this} rotate(){return this} multiply(){return this} inverse(){return this} transformPoint(p){return p||{x:0,y:0}} };
globalThis.OffscreenCanvas = class { constructor(w,h){ const e=__el('canvas'); e.width=w; e.height=h; return e; } };
globalThis.XMLSerializer = class { serializeToString(){ return '<svg/>'; } };
globalThis.Blob = class { constructor(){} };
globalThis.ResizeObserver = class { observe(){} disconnect(){} };
globalThis.URL = { createObjectURL:()=> 'blob:x', revokeObjectURL(){} };
globalThis.getComputedStyle = ()=>__style(); globalThis.requestAnimationFrame = (f)=>0; globalThis.cancelAnimationFrame = ()=>{};
globalThis.performance = {now:()=>0}; globalThis.devicePixelRatio = 1; globalThis.innerWidth = 1920; globalThis.innerHeight = 1080; globalThis.navigator = {userAgent:'node'};
globalThis.location = {href:'about:blank'}; globalThis.CSS = {supports:()=>true, escape:(s)=>s}; globalThis.matchMedia = ()=>({matches:false, addListener(){}});
globalThis.addEventListener = ()=>{}; globalThis.removeEventListener = ()=>{};
globalThis.btoa = (s)=>Buffer.from(String(s),'binary').toString('base64'); globalThis.atob = (s)=>Buffer.from(String(s),'base64').toString('binary');
"""

MOCK_RUNNER = r"""
const fs=require('fs'), vm=require('vm');
const jobs=JSON.parse(fs.readFileSync(process.argv[2],'utf8')); const MOCK=fs.readFileSync(process.argv[3],'utf8');
const out=[];
for (const j of jobs){
  const ctx={console:{log(){},warn(){},error(){},info(){}}, setTimeout:()=>0, clearTimeout(){}, setInterval:()=>0, clearInterval(){}, Buffer,
    Promise, Math, JSON, Date, Array, Object, String, Number, Boolean, RegExp, Map, Set, WeakMap, WeakSet, Symbol, Error, TypeError, RangeError, Proxy, Reflect,
    parseInt, parseFloat, isNaN, isFinite, Infinity, NaN, Uint8ClampedArray, Uint8Array, Uint16Array, Int32Array, Float32Array, Float64Array, ArrayBuffer, DataView,
    encodeURIComponent, decodeURIComponent, escape, unescape, Intl};
  vm.createContext(ctx);
  try { vm.runInContext(MOCK, ctx, {timeout:5000});
        vm.runInContext(fs.readFileSync(j.path,'utf8'), ctx, {timeout:20000, filename:'scene.js'}); out.push({type:j.type, ok:true}); }
  catch(e){ const st=String(e && e.stack || ''); const at=(st.match(/scene\.js:\d+(:\d+)?/)||[''])[0];
            out.push({type:j.type, ok:false, err:(String(e && e.name || 'Error')+': '+String(e && e.message || e)).slice(0,400)+(at?' @ '+at:'')}); }
}
console.log(JSON.stringify(out));
"""


def _prelude(sc: dict) -> str:
    """kits.PAGE's script up to the kit (the helpers every kit sees), with the scene filled in."""
    import kits
    page = kits.PAGE
    a = page.index("const S = __SCENE__;")
    b = page.index("__KITJS__")
    return page[a:b].replace("__SCENE__", json.dumps(sc, ensure_ascii=False))


def mock_check(kit: str, scenes: list, work: Path) -> dict:
    """node + a DOM mock: build() and frame(t) every 0.1 s for every scene — catches JS errors (a missing field, a
    typo) when no browser may run. {type: {"err": str}} ({} when node is not installed)."""
    node = shutil.which("node")
    if not node:
        return {}
    import kits
    js_path = (kits.KITS.get(kit) or {}).get("js_path")
    if not js_path:
        return {}
    js = Path(js_path).read_text(encoding="utf-8")
    libs = "".join((KIT_DIR / p).read_text(encoding="utf-8") + "\n" for p in (kits.KITS[kit].get("libs") or ())
                   if (KIT_DIR / p).is_file())                    # as kits.build_html prepends them
    tmp = Path(tempfile.mkdtemp(prefix="reflearn_mock_"))
    try:
        jobs = []
        for i, sc in enumerate(scenes):
            sc = dict(sc)
            sc.setdefault("palette", dict(kits.KITS[kit]["palette"]))
            pre = _prelude(sc) + libs
            code = (pre + js + f"\n;build(); for (let t=0; t<=D+1e-6; t+=0.1) {{ frame(t); }}\n")
            p = tmp / f"s{i}.js"
            p.write_text(code, encoding="utf-8")
            jobs.append({"type": sc["type"], "path": str(p), "offset": pre.count("\n")})
        (tmp / "jobs.json").write_text(json.dumps(jobs), encoding="utf-8")
        (tmp / "mock.js").write_text(MOCK_JS, encoding="utf-8")
        (tmp / "run.js").write_text(MOCK_RUNNER, encoding="utf-8")
        p = subprocess.run([node, str(tmp / "run.js"), str(tmp / "jobs.json"), str(tmp / "mock.js")],
                           capture_output=True, text=True, timeout=120)
        rows = json.loads((p.stdout or "[]").strip().splitlines()[-1]) if p.stdout.strip() else []
        res = {}
        offs = {j["type"]: j["offset"] for j in jobs}
        for r in rows:
            err = r.get("err") or ""
            m = re.search(r"scene\.js:(\d+)", err)
            if m:                                               # the line inside kit.js, not inside the page
                ln = int(m.group(1)) - offs.get(r["type"], 0)
                if 0 < ln <= len(js.splitlines()):
                    err += f" [kit.js line {ln}: {js.splitlines()[ln - 1].strip()[:160]}]"
            if not (res.get(r["type"]) or {}).get("err"):        # a type with two examples: any failure counts
                res[r["type"]] = {"err": err if not r.get("ok") else ""}
        return res
    except (subprocess.TimeoutExpired, OSError, ValueError) as e:
        return {"_": {"err": f"mock runner failed: {e}"}}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _register(gk: Path) -> str:
    import kits
    return kits.register_gen_kit(gk / "kit.json")


def test_scenes(kit: str, media: dict, tmp: Path) -> list:
    import kits
    return [_test_media(kit, sc, media, tmp) for sc in kits.samples(kit)]


RENDERER = None    # optional remote renderer(kit name, kit folder, scenes, out dir) -> render_check's dict (a pod, when
                   # the Mac's gate is shut: autostyle2/build/v22/reflearn/podcheck.py sets it for test runs)


def _lint_file(js_path, log=print) -> tuple:
    """lint_kit on the kit.js a check is about to render, rewritten in place when a redeclared page global could be
    turned into an assignment. (fixed, fatal); ([], []) with REFLEARN_FAILFAST=0 / REFLEARN_LINT=0 or no file."""
    if not js_path or not failfast_on() or _env("REFLEARN_LINT", "1").lower() in ("0", "false", "off", "no"):
        return [], []
    try:
        p = Path(js_path)
        js = p.read_text(encoding="utf-8")
        js2, fixed, fatal = lint_kit(js)
        if js2 != js:
            _write(p, js2)
        for x in fixed:
            log(f"  learn: lint — {x}")
        for x in fatal[:3]:
            log(f"  learn: lint — {x}")
        return fixed, fatal
    except Exception as e:                                      # noqa: BLE001 - the check runs on the kit as it is
        log(f"  learn: lint skipped — {type(e).__name__}: {str(e)[:120]}")
        return [], []


def check(gk: Path, media: dict, out: Path, log=print, browser: bool = None) -> dict:
    """Validate a kit folder: {"name", "browser": bool, "why", "types": {type: {...}}, "bad": [types], "problems": [..]}."""
    name = _register(gk)
    if not name:
        return {"name": "", "bad": ["*"], "problems": ["kit.json could not be registered (name, js, types, palette)"],
                "types": {}, "browser": False, "why": ""}
    import kits
    lint_fixed, lint_fatal = _lint_file(kits.KITS[name].get("js_path"), log)
    tmp = Path(tempfile.mkdtemp(prefix="reflearn_t_"))
    try:
        scenes = test_scenes(name, media, tmp)
        missing = [t for t in kits.KITS[name]["types"] if t not in {s["type"] for s in scenes}]
        ok, why, fh = gate(log) if browser is not False and RENDERER is None else \
            (False, "browser off" if browser is False else "remote renderer", None)
        res, used_browser = {}, False
        if RENDERER is not None and browser is not False:
            try:
                res = RENDERER(name, gk, scenes, out) or {}
                used_browser = bool(res)
                why = "remote Chromium"
            except Exception as e:                              # noqa: BLE001
                why = f"remote renderer failed: {type(e).__name__}: {str(e)[:160]}"
                res = {}
        elif ok:
            try:
                res = render_check(name, scenes, out, log)
                used_browser = True
            except Exception as e:                              # noqa: BLE001 - no Chromium here: the mock decides
                why = f"Chromium failed: {type(e).__name__}: {str(e)[:160]}"
                res = {}
            finally:
                _release(fh)
        if not used_browser:
            res = mock_check(name, scenes, out)
        problems, bad = [], []
        for t in missing:
            problems.append(f"{t}: no example line in kit.json prompt (the director can never ask for it)")
        for t, r in res.items():
            if t == "_":
                problems.append(r.get("err") or "")
                continue
            if r.get("err"):
                bad.append(t)
                problems.append(f"{t}: JS error — {r['err'][:500]}")
            elif r.get("blank"):
                bad.append(t)
                problems.append(f"{t}: the middle test frame is blank (one flat colour: nothing drawn mid-scene)")
            for x in r.get("text") or []:
                if x.get("kind") in ("clipped", "overflow"):
                    problems.append(f"{t}: text '{x.get('text')}' is {x.get('kind')} at box {x.get('box')}")
                elif x.get("kind") == "caption_zone":
                    problems.append(f"{t}: text '{x.get('text')}' sits in the caption zone (y > 940) at {x.get('box')}")
            if r.get("static"):
                problems.append(f"{t}: nothing moves between the first and the last test frame")
        if not res and not used_browser:
            problems.append("no check could run (no browser allowed and no node)")
        if lint_fatal and bad:          # the repair reads the exact line first, ahead of every type's copy of the error
            problems = lint_fatal[:4] + problems
        out_ = {"name": name, "browser": used_browser, "why": why, "types": res, "bad": sorted(set(bad)),
                "problems": problems, "n_types": len(kits.KITS[name]["types"])}
        if lint_fixed or lint_fatal:
            out_["lint"] = {"fixed": lint_fixed, "fatal": lint_fatal}
        return out_
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


REPAIR_PROMPT = """You wrote this documentary graphics kit (kit.js) for Frontier. The test renders found problems:
[PROBLEMS]

kit.json types and example fields:
[EXAMPLES]

kit.js:
```js
[JS]
```
Fix every problem with the smallest edits. Return ONE JSON object and nothing else:
{"edits": [{"find": "an exact, unique substring of kit.js (a few lines)", "replace": "its replacement"}], "note": "..."}
Each find must occur exactly once in kit.js. Keep the look; fix errors, blank scenes, clipped or overflowing text
(shrink with fit() or wrap), text in the caption zone (move it above y=940)."""

CRITIQUE_PROMPT = """Two images: [REF] is a contact sheet of a viral reference documentary (the edit style we learned);
[OURS] is our new kit's scenes (three frames per scene type, labelled). The kit should feel like the REFERENCE's
technique applied to a new story — premium, documentary, legible, never cheap (no sticker cards, no posed stock, no
narration retyped, no empty frames, no text cut off at the edges). The pictures under OUR graphics are STAND-IN test
images (a placeholder footage frame, a test portrait): judge layout, type, colour, motion and legibility, never which
picture is shown.
List up to 6 concrete problems in OURS (which type, what is wrong, how the reference does it), then give find/replace
edits to kit.js that fix the worst ones (layout sizes, timing, colours, missing elements, legibility).

kit.js:
```js
[JS]
```
Return ONE JSON object and nothing else:
{"score": 0-10, "verdict": "one sentence", "problems": ["..."], "edits": [{"find": "exact unique substring", "replace": "..."}]}"""


RESCORE_PROMPT = """Two images: [REF] is a contact sheet of a viral reference documentary (the edit style we learned);
[OURS] is our kit's scenes after a revision (three frames per scene type, labelled; the pictures under the graphics are
stand-in test images — judge layout, type, colour, motion and legibility only). Score how well OURS applies the
reference's technique, premium and legible, never cheap. Return ONE JSON object and nothing else:
{"score": 0-10, "verdict": "one sentence"}"""


def _rescore(engine, clock: Clock, ref_sheet: str, chk: dict, work: Path) -> dict:
    """The patched kit scored again (one small vision call, no edits): the patch is kept only when it is not worse
    (review 10-04: the 17-edit patch was never re-scored). None when no score came back."""
    ours = _ours_sheet(chk, work / "ours_sheet_after.jpg", "ours after the patch: three frames per scene type")
    if not ours:
        return None
    j = _json_with(_see(engine, clock, "validate", RESCORE_PROMPT.replace("[REF]", Path(ref_sheet).name)
                        .replace("[OURS]", Path(ours).name), [ref_sheet, str(ours)], max_tokens=2000), "score")
    return {"score": j.get("score"), "verdict": str(j.get("verdict") or "")[:300]} if j.get("score") is not None \
        else None


def apply_edits(js: str, edits) -> tuple:
    """(new js, applied, skipped) — an edit lands only when its find text occurs exactly once."""
    applied = skipped = 0
    for e in edits if isinstance(edits, list) else []:
        if not isinstance(e, dict):
            continue
        f, r = str(e.get("find") or ""), e.get("replace")
        if not f or not isinstance(r, str) or js.count(f) != 1:
            skipped += 1
            continue
        js = js.replace(f, r, 1)
        applied += 1
    return js, applied, skipped


def drop_types(gk: Path, bad: list) -> list:
    """Leave the types that still fail out of kit.json (types, min_s, examples, photo / frame types, grounds,
    sounds). Returns the types left."""
    kj = _read_json(gk / "kit.json")
    bad = set(bad)
    kj["types"] = {t: d for t, d in (kj.get("types") or {}).items() if t not in bad}
    for k in ("min_s", "grounds", "sounds"):
        if isinstance(kj.get(k), dict):
            kj[k] = {t: v for t, v in kj[k].items() if t not in bad}
    for k in ("photo_types", "frame_types"):
        kj[k] = [t for t in kj.get(k) or [] if t not in bad]
    lines = []
    for line in str(kj.get("prompt") or "").splitlines():
        v = _json_obj(line) if line.strip().startswith("{") else {}
        if v and str(v.get("type")) in bad:
            continue
        lines.append(line)
    kj["prompt"] = "\n".join(lines)
    _write(gk / "kit.json", kj)
    return list(kj["types"])


def _examples(gk: Path) -> str:
    kj = _read_json(gk / "kit.json")
    return "\n".join(l.strip() for l in str(kj.get("prompt") or "").splitlines() if l.strip().startswith("{"))[:4000]


def _ours_sheet(chk: dict, out: Path, label: str) -> Path:
    cells = []
    for t, r in (chk.get("types") or {}).items():
        for i, f in enumerate(r.get("frames") or []):
            cells.append((f"{t} {i + 1}", f))
    if not cells:
        return None
    rows = max(1, math.ceil(len(cells) / 3))
    return contact_sheet(cells, out, cols=3, rows=min(rows, 14), label=label)


def validate(engine, gk: Path, media: dict, clock: Clock, work: Path, ref_sheet: str = "") -> dict:
    """Check -> one repair -> check -> one vision critique + patch -> check; the best valid version stays in gk/.
    Returns the last check (+ "critique")."""
    log = clock.log
    chk = check(gk, media, work / "frames_v1", log)
    log(f"  learn: validate — {'Chromium' if chk['browser'] else 'DOM mock'}"
        + (f" ({chk['why']})" if chk.get("why") and not chk["browser"] else "")
        + f": {chk.get('n_types', 0) - len(chk['bad'])}/{chk.get('n_types', 0)} types ok"
        + (f"; problems: {'; '.join(chk['problems'])[:300]}" if chk["problems"] else ""))
    if chk["bad"] == ["*"]:
        return chk
    js0 = (gk / "kit.js").read_text(encoding="utf-8")
    if chk["problems"] and clock.left() > 150:
        raw = _ask(engine, clock, "validate", REPAIR_PROMPT.replace("[PROBLEMS]", "\n".join(f"- {p}" for p in
                                                                                         chk["problems"][:16]))
                   .replace("[EXAMPLES]", _examples(gk)).replace("[JS]", js0[:90000]),
                   model=getattr(engine, "SCRIPT_MODEL", None), max_tokens=12000)
        js1, a, s = apply_edits(js0, _json_with(raw, "edits").get("edits"))
        if a:
            _write(gk / "kit.js", js1)
            chk2 = check(gk, media, work / "frames_v2", log)
            if len(chk2["bad"]) <= len(chk["bad"]) and len(chk2["problems"]) <= len(chk["problems"]) + 1:
                log(f"  learn: validate — repair: {a} edit(s) applied, {len(chk['bad'])} -> {len(chk2['bad'])} failing types")
                chk = chk2
            else:
                _write(gk / "kit.js", js0)
                log(f"  learn: validate — repair made it worse ({len(chk2['bad'])} failing): reverted")
                _register(gk)
        else:
            log(f"  learn: validate — repair: no edit applied ({s} skipped)")
    elif chk["problems"] and chk["bad"] and real_cause_on():
        # speed 10-23 (Fr-P3): failing types and no time for the repair — if the kit does not validate, the budget
        # is the cause (a later render tries again), not the kit
        clock.block("budget", f"{max(0, round(clock.left()))} s left: no time to repair the kit "
                              f"({len(chk['bad'])} failing types)")
    # one vision critique against the reference (only with real frames)
    if chk["browser"] and ref_sheet and Path(ref_sheet).is_file() and clock.left() > 120:
        ours = _ours_sheet(chk, work / "ours_sheet.jpg", "ours: three frames per scene type")
        if ours:
            js_c = (gk / "kit.js").read_text(encoding="utf-8")
            raw = _see(engine, clock, "validate", CRITIQUE_PROMPT.replace("[REF]", Path(ref_sheet).name)
                       .replace("[OURS]", Path(ours).name).replace("[JS]", js_c[:90000]), [ref_sheet, str(ours)],
                       max_tokens=12000)
            _write(work / "critique_raw.txt", raw or "")
            crit = _json_with(raw, "score")
            chk["critique"] = {k: crit.get(k) for k in ("score", "verdict", "problems")}
            js2, a, s = apply_edits(js_c, crit.get("edits"))
            if a:
                _write(gk / "kit.js", js2)
                chk3 = check(gk, media, work / "frames_v3", log)
                after = _rescore(engine, clock, ref_sheet, chk3, work) \
                    if len(chk3["bad"]) <= len(chk["bad"]) and chk3["browser"] and clock.left() > 75 else None
                try:
                    worse = after is not None and float(after.get("score")) < float(crit.get("score"))
                except (TypeError, ValueError):
                    worse = False
                if len(chk3["bad"]) <= len(chk["bad"]) and not worse:
                    log(f"  learn: validate — critique {crit.get('score')}/10 ({str(crit.get('verdict'))[:120]}): "
                        f"{a} patch edit(s) kept" + (f"; re-scored {after.get('score')}/10 after the patch"
                                                     if after else ""))
                    chk3["critique"] = dict(chk["critique"], after=after) if after else chk["critique"]
                    chk = chk3
                elif worse:
                    _write(gk / "kit.js", js_c)
                    _register(gk)
                    chk["critique"] = dict(chk["critique"], after=after, reverted=True)
                    log(f"  learn: validate — the patch scored {after.get('score')}/10, below the "
                        f"{crit.get('score')}/10 before it: reverted (the better version stays)")
                else:
                    _write(gk / "kit.js", js_c)
                    _register(gk)
                    log(f"  learn: validate — critique patch broke {len(chk3['bad'])} type(s): reverted")
            else:
                log(f"  learn: validate — critique {crit.get('score')}/10: {str(crit.get('verdict'))[:160]}")
    if chk["bad"]:
        left = drop_types(gk, chk["bad"])
        log(f"  learn: validate — {len(chk['bad'])} type(s) still fail and are left out: {', '.join(chk['bad'])}; "
            f"{len(left)} kept")
        _register(gk)
        chk["kept"] = left
    else:
        chk["kept"] = list(_read_json(gk / "kit.json").get("types") or {})
    return chk


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# the board, the library, re-addressing a reused kit
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def board(out: Path, title: str, spec: dict, ref: dict, chk: dict, ref_frames: list, report: dict) -> Path:
    """The style board: the reference's keyframes on top, our scene frames below, the numbers at the foot."""
    from PIL import Image, ImageDraw
    W_ = 1920
    ours = [(t, r.get("frames") or []) for t, r in (chk.get("types") or {}).items() if r.get("frames")]
    rows_o = len(ours)
    h = 120 + 30 + 2 * 162 + 40 + rows_o * 182 + 120
    im = Image.new("RGB", (W_, h), (16, 16, 18))
    d = ImageDraw.Draw(im)
    d.text((24, 18), f"{spec.get('style_name', 'Learned')} — learned style for \"{title}\""[:110], fill=(245, 245, 245),
           font=_font(34))
    d.text((24, 66), (f"reference: \"{str(ref.get('title') or '')[:80]}\" · {ref.get('views', 0):,} views · "
                      f"{ref.get('ratio', '?')}x its channel's norm · technique only")[:170], fill=(200, 200, 200),
           font=_font(20))
    y = 120
    d.text((24, y), "REFERENCE (one frame per shot)", fill=(255, 210, 90), font=_font(20))
    y += 30
    refs = []
    for p in ref_frames:
        if Path(p).name.startswith("._"):
            continue
        try:
            refs.append(Image.open(p).convert("RGB"))
        except OSError:
            continue
    for i, t in enumerate(refs[:12]):
        t.thumbnail((288, 162))
        im.paste(t, (24 + (i % 6) * 312 + (288 - t.width) // 2, y + (i // 6) * 162 + (162 - t.height) // 2))
    y += 2 * 162 + 10
    d.text((24, y), "OURS (the kit written for this title: three moments of every scene type)", fill=(255, 210, 90),
           font=_font(20))
    y += 30
    for t, frames in ours:
        d.text((24, y + 70), t[:14], fill=(235, 235, 235), font=_font(22))
        for j, p in enumerate(frames[:3]):
            try:
                fr = Image.open(p).convert("RGB")
            except OSError:
                continue
            fr.thumbnail((320, 180))
            im.paste(fr, (220 + j * 336, y))
        bad = (chk.get("types") or {}).get(t, {})
        note = "JS ERROR" if bad.get("err") else ("blank" if bad.get("blank") else "ok")
        d.text((220 + 3 * 336 + 10, y + 70), note, fill=(120, 230, 140) if note == "ok" else (255, 90, 90),
               font=_font(22))
        y += 182
    mins = report.get("minutes") or {}
    d.text((24, y + 10), "minutes: " + " · ".join(f"{k} {v}" for k, v in mins.items())
           + f" · total {report.get('total_min')}", fill=(200, 200, 200), font=_font(20))
    d.text((24, y + 44), f"cost: ${report.get('total_usd', 0):.3f} billed (API-equivalent ${report.get('total_usd_api', 0):.3f})"
           + (f" · critique {chk.get('critique', {}).get('score')}/10" if chk.get("critique") else "")
           + (f" -> {((chk.get('critique') or {}).get('after') or {}).get('score')}/10 after the patch"
              + (" (reverted)" if (chk.get("critique") or {}).get("reverted") else "")
              if ((chk.get("critique") or {}).get("after") or {}).get("score") is not None else ""),
           fill=(200, 200, 200), font=_font(20))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=86)
    return out


def library_meta(ref_id: str, spec: dict, ref: dict, an: dict, title: str) -> dict:
    """The library's record of a freshly learned reference — TIGHT on purpose (review 10-04: the spec model's loose
    "fits" made a football kit the default for every biography): its genre is the title's first genre, its other fits
    only genres this title also has, its niche tags only tags with a niche word in them (a genre name or "nostalgia"
    alone matches any story), the channel remembered as a hash (ref_key) so a brief that names it finds it, and the
    brief it was learned under (a look brief: reused for that brief without asking)."""
    try:
        from autostyle import GENRES
    except Exception:                                           # noqa: BLE001
        GENRES = ()
    genres = [str(g) for g in an.get("genre") or [] if not GENRES or g in GENRES]
    prim = genres[0] if genres else ((_strs(spec.get("fits"), 1, 30) or ["history_modern"])[0])
    fits = [prim] + [g for g in _strs(spec.get("fits"), 6, 30) if g in genres and g != prim]
    avoid = [g for g in _strs(spec.get("avoid_genres"), 8, 30) if (not GENRES or g in GENRES) and g not in fits]
    tags = [t for t in _strs(spec.get("niche_tags"), 14, 30) if _tag_words(t)]
    pins = an.get("brief") if isinstance(an.get("brief"), dict) else {}
    briefs = [pins["sha"]] if pins.get("sha") and (pins.get("about_look") or pins.get("wants")) else []
    return {"id": ref_id, "status": "auto", "kind": "reflearn", "version": VERSION, "genre": prim,
            "niche_tags": tags, "fits": fits, "avoid": avoid, "tones": list(an.get("tone") or []),
            "needs": {"threed": False, "archival": False}, "threed_preset": "",
            "style_name": spec.get("style_name"), "reference": f"{ref.get('title', '')} ({ref.get('id', '')})",
            "video": ref.get("id"), "views": ref.get("views"), "ratio": ref.get("ratio"), "channel_hidden": True,
            "channel_key": ref_key(str(ref.get("channel") or "")), "briefs": briefs,
            "first_title": title, "titles": [_slug(title, 80)]}


def save_library(ref_id: str, spec: dict, ref: dict, gk: Path, work: Path, title: str, an: dict, chk: dict,
                 report: dict) -> Path:
    """learned/<ref_id>/: STYLE.md, spec.json, meta.json, kit/ (kit.js, kit.json, look_overrides.json), sheets/."""
    d = LIB / ref_id
    (d / "kit").mkdir(parents=True, exist_ok=True)
    for f in ("kit.js", "kit.json", "look_overrides.json"):
        if (gk / f).is_file():
            shutil.copyfile(gk / f, d / "kit" / f)
    meta = library_meta(ref_id, spec, ref, an, title)
    meta.update({"written": time.strftime("%Y-%m-%d %H:%M"),
                 "valid": {"browser": chk.get("browser"), "kept": chk.get("kept"), "critique": chk.get("critique")},
                 "minutes": report.get("total_min"), "usd": report.get("total_usd")})
    old = _read_json(d / "meta.json")                   # the same reference learned again: keep who used it
    if old.get("titles"):
        meta["titles"] = list(dict.fromkeys(list(old["titles"]) + meta["titles"]))[-40:]
    if old.get("briefs"):
        meta["briefs"] = list(dict.fromkeys(list(old["briefs"]) + meta["briefs"]))[-20:]
    _write(d / "meta.json", meta)
    _write(d / "spec.json", spec)
    _write(d / "STYLE.md", style_md(spec, ref, dict(meta, first_title=title)))
    (d / "sheets").mkdir(exist_ok=True)
    for p in [q for q in list(work.glob("ref_sheet*.jpg")) + list(work.glob("ref_long*.jpg"))
              + list(work.glob("board*.jpg")) if not q.name.startswith("._")]:
        shutil.copyfile(p, d / "sheets" / p.name)
    return d


READDRESS_PROMPT = """A documentary graphics kit learned for one film is reused for a NEW film of the same niche. Rewrite
the director's examples (the JSON lines) so every value belongs to the NEW film's story (real names, places, dates,
numbers from what is known about it; same fields, same types, one line per type), and adapt the first sentence and the
rules to the new film. Never invent facts: when a value is unknown, use a short neutral one of the same shape.
NEW FILM: "[TITLE]" — [ABOUT]
People: [PEOPLE] · Places: [PLACES] · Era: [ERA]
[BRIEF]
The kit's prompt:
[PROMPT]

Return ONE JSON object and nothing else: {"prompt": "the whole new prompt text, one example JSON per line"}"""


def readdress(engine, gk: Path, title: str, an: dict, clock: Clock, label: str = "") -> bool:
    """A reused kit's prompt examples rewritten for this title (one small call); the kit's name made this job's."""
    kj = _read_json(gk / "kit.json")
    if not kj:
        return False
    old = str(kj.get("prompt") or "")
    brief = _brief_text(engine, an)
    if brief:                                           # the creator's words shape the examples (v22 fix)
        brief = ("\n" + brief[:1500] + "\nThe examples and rules must serve these instructions: what they ask the "
                 "film to SAY or SHOW decides which moments, people and numbers the examples use; a look wish is "
                 "written into the rules as how the director should use the kit's types (never a type the kit lacks).\n")
    raw = _ask(engine, clock, "library", READDRESS_PROMPT.replace("[TITLE]", title).replace("[ABOUT]", _about(an))
               .replace("[BRIEF]", brief)
               .replace("[PEOPLE]", ", ".join(an.get("people") or []) or "-")
               .replace("[PLACES]", ", ".join(an.get("places") or []) or "-").replace("[ERA]", str(an.get("era") or "-"))
               .replace("[PROMPT]", old[:9000]), max_tokens=6000)
    new = str(_json_obj(raw).get("prompt") or "")
    kj2, _notes = fix_manifest(dict(kj, prompt=new or old), kit_name(title), label or str(kj.get("label") or ""))
    have = {(_json_obj(l) or {}).get("type") for l in kj2["prompt"].splitlines() if l.strip().startswith("{")}
    if new and len(have) < max(1, len(kj2["types"]) - 1):
        kj2, _notes = fix_manifest(dict(kj, prompt=old), kit_name(title), label or str(kj.get("label") or ""))
    _write(gk / "kit.json", kj2)
    return True


def _media(engine, an: dict, job: Path, work: Path, fetch: bool = True) -> dict:
    """Test media for the validation renders: the shipped preview ground and, for a person scene, a real photo of the
    title's main person (photofx, at most 45 s; `fetch` False = the drawn stand-in, for a quick library reuse)."""
    media = {"ground": str(KIT_DIR / "preview_ground.jpg") if (KIT_DIR / "preview_ground.jpg").is_file() else ""}
    who = str(an.get("main_person") or (an.get("people") or [""])[0] or "").strip()
    got = {}
    if who and engine is not None and fetch:
        # speed 10-23 (Fr-P4): a learn outside the video's Claude budget (make_video.outside_budget, a thread flag)
        # keeps its photo picks (photofx asks Claude's vision) outside it in this thread too
        outside = getattr(engine, "outside_budget", None)
        carry = bool(outside is not None and getattr(outside, "now", lambda: False)())

        def fetch():
            import contextlib
            try:
                with (outside() if carry else contextlib.nullcontext()):
                    import photofx
                    p = photofx.source_photo(engine, who, f"{who} portrait", work / "photo")
                if p and Path(p).is_file():
                    got["p"] = str(p)
            except Exception:                                   # noqa: BLE001
                pass
        th = threading.Thread(target=fetch, daemon=True)
        th.start()
        th.join(45)
    if not got:
        try:
            from PIL import Image, ImageDraw
            im = Image.new("RGB", (900, 1100), (58, 60, 64))
            d = ImageDraw.Draw(im)
            d.ellipse([300, 180, 600, 520], fill=(150, 146, 140))
            d.rounded_rectangle([170, 560, 730, 1200], radius=200, fill=(92, 94, 100))
            (work / "photo").mkdir(parents=True, exist_ok=True)
            p = work / "photo" / "standin.jpg"
            im.save(p, "JPEG", quality=85)
            got["p"] = str(p)
        except Exception:                                       # noqa: BLE001
            pass
    media["photo"] = got.get("p", "")
    if got.get("p") and "standin" not in got["p"]:
        media["ground"] = got["p"]                       # a picture of the story under the test graphics
    return media


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# the run
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _install(src: Path, gk: Path) -> None:
    """A validated kit folder becomes <job>/genkit/ (an older genkit/ is kept as genkit.before-reflearn/)."""
    if gk.exists():
        old = gk.with_name("genkit.before-reflearn")
        if old.exists():
            shutil.rmtree(old, ignore_errors=True)
        gk.rename(old)
    gk.mkdir(parents=True, exist_ok=True)
    for f in ("kit.js", "kit.json", "look_overrides.json"):
        if (src / f).is_file():
            shutil.copyfile(src / f, gk / f)


def learn(engine, title: str, job, genome: dict, log=print, minutes: int = 0, channel: str = "documentary") -> dict:
    """Learn this title's style (library first, else research -> watch -> spec -> build -> validate) into
    <job>/genkit/. Returns the record (ref, from, spec, minutes, cost, kit, board ...) or None — never raises."""
    log = log or print
    if mode() == "off" or not job:
        return None
    job = Path(job)
    if (job / GENKIT / "kit.json").is_file() and _env("REFLEARN_REPLACE") not in ("1", "true"):
        log("look: this job already has its own kit (genkit/) — the style is not learned again")
        return None
    import quality                    # the Quality dial: Insane learns with 35 min (REFLEARN_BUDGET_MIN set: as is)
    clock = Clock(_envf("REFLEARN_BUDGET_MIN", float(quality.knob("reflearn_budget_min", job, BUDGET_MIN))), log)
    work = job / WORK
    an = dict((genome.get("analysis") if isinstance(genome, dict) else None) or {})
    try:
        work.mkdir(parents=True, exist_ok=True)
        rec = _learn(engine, title, job, genome or {}, an, clock, work, channel, minutes)
    except (Exception, SystemExit) as e:                        # noqa: BLE001 - a learn never fails the video
        import traceback
        log(f"look: learning the style failed — {type(e).__name__}: {str(e)[:160]}")
        clock.block("model_unavailable" if isinstance(e, SystemExit) else "error", f"{type(e).__name__}: {e}")
        try:
            _write(work / "error.txt", traceback.format_exc())
        except OSError:
            pass
        rec = None
    rep = clock.report()
    fail = {} if rec else failure(clock, an, title, engine, channel, job)
    try:
        _write(work / "learn.json", dict({"title": title, "result": rec, "report": rep, "version": VERSION}, **fail))
    except OSError:
        pass
    if rec:
        rec["report"] = {k: rep[k] for k in ("minutes", "total_min", "cost", "total_usd", "total_usd_api")}
        log(f"look: ✨ style learned ({rec['from']}) — {rec.get('style_name')}: {rec.get('kit_label') or 'no kit, a look'} · "
            f"{rep['total_min']} min · ${rep['total_usd']:.3f} billed (API-equivalent ${rep['total_usd_api']:.3f}) · "
            + " · ".join(f"{k} {v}" for k, v in rep["minutes"].items()))
    else:
        why_ = next((str(b.get("why") or "") for b in fail.get("blocked") or []
                     if isinstance(b, dict) and b.get("kind") == fail.get("failed")), "") if real_cause_on() else ""
        log(f"look: no learned style this time ({rep['total_min']} min) — the look keeps its own graphics"
            + (f" · {FIX[fail['failed']]}" if fail.get("retry") and fail.get("failed") in FIX else
               f" · why: {fail.get('failed')}" + (f" ({why_[:160]})" if why_ else "") if fail.get("failed") else ""))
    return rec


def access(an: dict = None, title: str = "", engine=None, channel: str = "documentary", job=None,
           lib: float = None) -> dict:
    """What this computer has for learning a style right now (learn.json "access"; autostyle.relearn_if_due tries a
    failed learn again when it grew): a YouTube proxy set (downloads switch to it when YouTube refuses), a key for a
    video model that watches a link (Gemini / OpenLux / Algrow), the library's best fit for the title (`lib`, else
    match()). Never raises."""
    if lib is None:
        try:
            lib = max([r[0] for r in match(an or {}, title, engine, channel, job)] or [0.0])
        except Exception:                                       # noqa: BLE001
            lib = 0.0
    return {"proxy": bool(_env("YTDLP_PROXY") or _env("YTDLP_PROXY_FALLBACK")),
            "watch_key": bool(_env("GEMINI_API_KEY") or _env("OPENLUX_API_KEY") or _env("ALGROW_API_KEY")),
            "library": round(max(0.0, float(lib or 0.0)), 3)}


def failure(clock: Clock, an: dict = None, title: str = "", engine=None, channel: str = "documentary",
            job=None) -> dict:
    """learn.json's record of a learn that found nothing: "blocked" (every reason, in order), "failed" (the main one:
    an access cause first), "retry" (an access cause — a later render may learn it once that is fixed) and "access"
    (what this computer had, so a later run can tell whether the cause is gone)."""
    bl = list(clock.blocked) or [{"kind": "error", "why": "the learn stopped without a reason"}]
    failed, retry = main_cause(bl)
    return {"blocked": bl, "failed": failed, "retry": retry,
            "access": access(an, title, engine, channel, job, lib=clock.lib_best)}


FALLBACK_BUDGET_WHY = "no time left for a library fallback"


def real_cause_on() -> bool:
    """REFLEARN_REAL_CAUSE=0: the cause as before 10-23 (any access row first, _fallback's budget row included)."""
    return _env("REFLEARN_REAL_CAUSE", "1").lower() not in ("0", "false", "off", "no")


def main_cause(blocked: list) -> tuple:
    """(failed, retry) from learn.json's "blocked" rows: an access cause first (a later render may learn it once that
    is fixed), else the first row. Speed 10-23 (Fr-P3, Concorde): _fallback adds a "budget" row when <= 90 s are left
    AFTER the real cause — a kit that did not validate (0/8 types) was logged as "the learning time ran out — a later
    render tries again", and the restart learned again for 21 min. Such a follow-on row (marked "then", or — in a
    learn.json written before the mark — the fallback's own reason behind a kit that was written and checked: "N
    working types") is never the cause. A step the time budget skipped records its own "budget" row (build_kit,
    validate), so a learn the time cut short still retries. REFLEARN_REAL_CAUSE=0 keeps the old reading."""
    bl = cause_rows(blocked)
    if not bl:
        return "unknown", False
    kinds = [str(b["kind"]) for b in bl]
    return next((k for k in kinds if k in ACCESS_KINDS), kinds[0]), any(k in ACCESS_KINDS for k in kinds)


def cause_rows(blocked: list) -> list:
    """learn.json's "blocked" rows that can be the cause (main_cause): without the follow-on rows, unless
    REFLEARN_REAL_CAUSE=0 (then every row). A row written before the "then" mark is a follow-on only behind a kit
    that was written and checked ("kit_invalid: N working types"): before 10-23 a kit writer the time skipped was
    recorded as "kit_invalid: the kit could not be written" too — that one keeps the budget as its cause."""
    bl = [b for b in blocked or [] if isinstance(b, dict) and b.get("kind")]
    if not real_cause_on():
        return bl
    marked = any("then" in b for b in bl)

    def follow_on(i: int, b: dict) -> bool:
        if b.get("then"):
            return True
        if marked or not i or b["kind"] != "budget" or str(b.get("why") or "") != FALLBACK_BUDGET_WHY:
            return False
        return any(x["kind"] == "kit_invalid" and re.search(r"\d+ working types", str(x.get("why") or ""))
                   for x in bl[:i])
    own = [b for i, b in enumerate(bl) if not follow_on(i, b)]
    return own or bl


def _learn(engine, title, job, genome, an, clock, work, channel, minutes) -> dict:
    log = clock.log
    gk = job / GENKIT
    # 0 — the library
    clock.step("library")
    rows = match(an, title, engine, channel, job)
    clock.lib_best = max([r[0] for r in rows] or [0.0])
    if rows:
        log("  learn: library — " + "; ".join(f"{e['id']} {s:g}" for s, _w, e in rows[:4]))
    want_ref = ((genome.get("learned") or {}).get("ref") if isinstance(genome.get("learned"), dict) else "") or ""
    pick = None
    if want_ref:        # this title's look was learned before (a language version): the same reference, whatever it scores
        e = next((r[2] for r in rows if r[2]["id"] == want_ref), None)
        if e and e.get("status") not in ("draft", "rejected", "off") and (e.get("kit") or style_entry(e)):
            pick = (1.0, "the reference this title's look was learned from (the same look in every language)", e)
    lib_min, judged = _envf("REFLEARN_LIB_MIN", LIB_MIN), 0
    if not pick and mode() != "fresh":
        for r in rows:                              # the best fit the creator's brief allows (v22 fix)
            if r[0] < lib_min or judged >= 2:
                break
            ok, why = brief_check(r[2], an, title, engine, clock)
            judged += 1 if why.startswith(("judged", "the brief asks for a look", "the brief describes")) else 0
            if ok:
                if why != "no brief":
                    log(f"  learn: library — {r[2]['id']} and the creator's brief: {why[:200]}")
                pick = r
                break
            log(f"  learn: library — {r[2]['id']} ({r[0]:g}) not reused: {why[:200]}")
    if pick or mode() == "library":
        if not pick:
            log("  learn: library — nothing fits this title well enough (AUTOSTYLE_LEARN=library: no research)")
            clock.block("nothing_fits", "AUTOSTYLE_LEARN=library and no library kit fits this title")
            return None
        got = _reuse(engine, title, an, pick, clock, work, gk)
        if got or mode() == "library":
            if not got:
                clock.block("kit_invalid", f"the library kit {pick[2].get('id')} did not validate for this title")
            return got
    # 1 — research
    clock.step("research")
    found = research(engine, title, an, genome, clock, work)
    if not found:
        if any(t >= clock.t0 for t in _YT_REFUSED):     # the searches themselves were refused (no proxy got round it)
            clock.block("youtube_refused", "YouTube refused this computer's searches")
        else:
            clock.block("no_reference", "no long-form faceless documentary of this niche with real views")
        return _fallback(engine, title, an, rows, clock, work, gk, "no reference found")
    # 2 — watch (the pick, then its backup)
    clock.step("watch")
    seen, ref = {}, None
    cands = [found["pick"], found.get("backup")] + [r for r in found.get("rows") or []][:6]
    tried = set()
    n_block = len(clock.blocked)
    for cand in cands:
        if not cand or cand["id"] in tried or len(tried) >= 4 or clock.left() < 9 * 60:
            continue
        tried.add(cand["id"])
        seen = watch(cand, clock, work)
        if seen.get("sheets") or (seen.get("measures") or {}).get("edit_log"):
            ref = cand
            break
    if not ref:
        if clock.left() < 9 * 60:
            clock.block("budget", f"{len(tried)} reference(s) tried before the learning time ran low")
        elif len(clock.blocked) == n_block:
            clock.block("not_watchable", f"none of {len(tried)} reference(s) could be watched")
        return _fallback(engine, title, an, rows, clock, work, gk, "the reference could not be watched")
    fails = clock.fails
    spec = learn_spec(engine, title, an, genome, ref, seen, clock, work)
    if not spec:
        clock.block("model_unavailable" if clock.fails > fails else "no_spec",
                    "the spec call failed" if clock.fails > fails else "the style could not be read from the sheets")
        return _fallback(engine, title, an, rows, clock, work, gk, "the style could not be read from the sheets")
    spec["_ref"] = {"id": ref["id"], "channel": ref.get("channel")}
    log(f"  learn: spec — {spec.get('style_name')}: {len(spec['signatures'])} signature edits ("
        + ", ".join(g["id"] for g in spec["signatures"]) + ")")
    # 3 — build
    clock.step("build")
    stage = work / "kit"
    if stage.exists():
        shutil.rmtree(stage, ignore_errors=True)
    fails = clock.fails
    built = build_kit(engine, title, an, genome, spec, clock, stage, str(ref.get("channel") or ""))
    if not built:
        clock.block("model_unavailable" if clock.fails > fails else "kit_invalid",
                    "the kit writer's call failed" if clock.fails > fails else "the kit could not be written")
        return _fallback(engine, title, an, rows, clock, work, gk, "the kit could not be written")
    # 4 — validate
    clock.step("validate")
    media = _media(engine, an, job, work)
    chk = validate(engine, stage, media, clock, work, (seen.get("sheets") or [""])[0])
    kept = chk.get("kept") or []
    if chk.get("bad") == ["*"] or len(kept) < 3:
        gated = not chk.get("browser") and re.search(r"Mac gate|render lock|Chromium failed|no check could run",
                                                     f"{chk.get('why')} {' '.join(chk.get('problems') or [])}")
        clock.block("render_gate" if gated else "kit_invalid",
                    f"{len(kept)} working types ({chk.get('why') or 'Chromium'})")
        return _fallback(engine, title, an, rows, clock, work, gk,
                         f"the kit did not validate ({len(kept)} working types)")
    clock.end()
    wants = dict(built.get("wants") or {})
    wants.update(_strip_axes_file(stage))               # a repair / patch that put an axis back into the overrides
    wants.update(spec.get("genome_wants") or {})        # the spec's reading of the reference comes first
    _install(stage, gk)
    rep = clock.report()
    b = board(work / "board.jpg", title, spec, ref, chk, seen.get("frames") or [], rep)
    ref_id = _slug(f"{(an.get('genre') or ['doc'])[0]}-{spec.get('style_name', '')}-{ref['id']}", 60).replace("-", "_")
    spec_public = {k: v for k, v in spec.items() if k != "_ref"}
    spec_public["genome_wants"] = dict(wants)
    lib = save_library(ref_id, spec_public, ref, gk, work, title, an, chk, rep)
    kj = _read_json(gk / "kit.json")
    return {"ref": ref_id, "from": "research", "style_name": spec.get("style_name"), "kit": kj.get("name"),
            "kit_label": kj.get("label"), "types": list(kj.get("types") or {}), "why": found.get("why"),
            "reference": {"id": ref["id"], "title": ref.get("title"), "views": ref.get("views"),
                          "ratio": ref.get("ratio")},
            "wants": wants, "cut_s": (spec.get("pacing") or {}).get("median_shot_s"),
            "with_brief": bool(str(((an.get("brief") or {}) if isinstance(an.get("brief"), dict) else {}).get("text")
                                   or "").strip()),
            "board": str(b), "library": str(lib), "browser": chk.get("browser"), "critique": chk.get("critique"),
            "problems": chk.get("problems", [])[:12]}


def _reuse_style(title, an, row, clock, work, gk) -> dict:
    """A kit-less library reference (a whole look: fern_nocturne's 3D preset + archival keys) -> <job>/genkit/
    look_overrides.json and the genome wants; the video keeps its own graphics."""
    s, why, e = row
    lo = style_overrides(e.get("keys") or {})
    if not lo and not e.get("threed_preset"):
        return None
    if (gk / "kit.json").is_file():
        return None
    gk.mkdir(parents=True, exist_ok=True)
    lo, wants = split_axes(lo)                          # its grade / 3D preset go to the genome (the brief wins there)
    _write(gk / "look_overrides.json", lo)
    if e.get("threed_preset"):
        wants.setdefault("threed_preset", str(e["threed_preset"]))
    clock.log(f"  learn: library — reused the look {e['id']} ({s:g}: {why[:120]}); no kit: its look keys "
              f"({', '.join(sorted(lo))}) and wants {wants}")
    return {"ref": e["id"], "from": "library", "style_name": e.get("style_name") or e["id"], "kit": None,
            "kit_label": "", "types": [], "why": why, "reference": {"title": e.get("reference")}, "wants": wants,
            "cut_s": None, "board": "", "library": e["dir"], "browser": None, "critique": None, "problems": [],
            "style_keys": sorted(lo)}


def _reuse(engine, title, an, row, clock, work, gk) -> dict:
    s, why, e = row
    log = clock.log
    if style_entry(e):
        return _reuse_style(title, an, row, clock, work, gk)
    src = Path(e["kit"]).parent
    stage = work / "kit"
    if stage.exists():
        shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True, exist_ok=True)
    for f in ("kit.js", "kit.json", "look_overrides.json"):
        if (src / f).is_file():
            shutil.copyfile(src / f, stage / f)
    lo_wants = _strip_axes_file(stage)                  # the genome holds the axes (around(); the brief wins there)
    readdress(engine, stage, title, an, clock)
    clock.step("validate")
    media = _media(engine, an, Path(work).parent, work, fetch=False)
    chk = validate(engine, stage, media, clock, work)
    if chk.get("bad") == ["*"] or len(chk.get("kept") or []) < 3:
        log(f"  learn: library — {e['id']} did not validate for this title")
        return None
    clock.end()
    _install(stage, gk)
    spec = _read_json(Path(e["dir"]) / "spec.json")
    try:                                                        # the library remembers every title that used it
        m = _read_json(Path(e["dir"]) / "meta.json")
        m["titles"] = list(dict.fromkeys(list(m.get("titles") or []) + [_slug(title, 80)]))[-40:]
        _write(Path(e["dir"]) / "meta.json", m)
    except OSError:
        pass
    rep = clock.report()
    b = board(work / "board.jpg", title, spec or {"style_name": e.get("style_name") or e["id"]},
              {"title": e.get("reference"), "views": e.get("views") or 0, "ratio": e.get("ratio")}, chk,
              sorted(str(p) for p in (Path(e["dir"]) / "sheets").glob("*.jpg") if not p.name.startswith("._"))[:2],
              rep)
    kj = _read_json(gk / "kit.json")
    log(f"  learn: library — reused {e['id']} ({s:g}: {why[:120]})")
    wants = dict(lo_wants)
    wants.update(_strip_axes_file(stage))
    wants.update({k: v for k, v in ((spec or {}).get("genome_wants") or {}).items() if isinstance(v, str)})
    return {"ref": e["id"], "from": "library", "style_name": e.get("style_name") or e["id"], "kit": kj.get("name"),
            "kit_label": kj.get("label"), "types": list(kj.get("types") or {}), "why": why,
            "reference": {"title": e.get("reference")}, "wants": wants,
            "with_brief": bool((an.get("brief") or {}).get("sha")) and (an.get("brief") or {}).get("sha") in
            (e.get("briefs") or []),
            "cut_s": ((spec or {}).get("pacing") or {}).get("median_shot_s"), "board": str(b),
            "library": e["dir"], "browser": chk.get("browser"), "critique": chk.get("critique"),
            "problems": chk.get("problems", [])[:12]}


def _fallback(engine, title, an, rows, clock, work, gk, why) -> dict:
    """The research path failed: a weaker library fit (>= 0.35) is better than no learned style; else None."""
    clock.log(f"  learn: {why}")
    if clock.left() <= 90 or mode() == "fresh":
        if clock.left() <= 90:
            # a consequence, not the cause: the cause (kit_invalid, no_spec ...) was blocked before _fallback ran
            clock.block("budget", FALLBACK_BUDGET_WHY, then=bool(clock.blocked))
        return None
    for r in rows:                                      # same niche (score > 0.3 needs a shared niche thing) and
        if r[0] < 0.35:                                 # nothing the creator's brief pinned against it
            break
        ok, bwhy = brief_check(r[2], an, title, engine, clock, judge=False)
        if not ok:
            clock.log(f"  learn: not falling back to {r[2]['id']} — {bwhy[:160]}")
            continue
        clock.log(f"  learn: falling back to the library's closest reference {r[2]['id']} ({r[0]:g})")
        return _reuse(engine, title, an, r, clock, work, gk)
    return None


def summary(rec: dict) -> dict:
    """genome["learned"]: what autostyle records about the learned style (small)."""
    if not isinstance(rec, dict):
        return {}
    rep = rec.get("report") or {}
    return {"ref": rec.get("ref"), "from": rec.get("from"), "style": rec.get("style_name"), "kit": rec.get("kit"),
            "types": rec.get("types"), "reference": rec.get("reference"), "wants": rec.get("wants"),
            "minutes": rep.get("total_min"), "usd": rep.get("total_usd"), "usd_api": rep.get("total_usd_api"),
            "board": rec.get("board"), "v": VERSION}


def around(design: dict, rec: dict, channel: str = "documentary", minutes: int = 0, title: str = "", log=None) -> dict:
    """The genome re-validated AROUND the learned style: the learned wants (frame, grade, glow, music vibe as the
    concept's; motion, text, map, sfx, headline skin ... as C's overrides, taking the place of C's own choice on
    those axes) and its median shot as the cut length. The creator's brief wins: an axis it pinned or talks about
    (autostyle.brief_axes: its colour, its sound, its frame) keeps the design's choice — call C designed it with the
    brief in mind — and resolve applies the pins last. The identity repair moves only the other axes (the learned ones
    are the style). The learned kit's look_overrides.json carries none of these axes (split_axes), so the genome is
    what renders. None when nothing changes."""
    try:
        import autostyle
        if not isinstance(design, dict) or not isinstance(design.get("genome"), dict) or not rec:
            return None
        wants = dict(rec.get("wants") or {})
        cut = rec.get("cut_s")
        if not wants and not cut:
            return None
        g0 = design["genome"]
        an = g0.get("analysis") or {}
        try:
            governed = autostyle.brief_axes(an)
        except Exception:                                       # noqa: BLE001
            governed = {}
        if rec.get("with_brief"):           # learned WITH this brief (the spec and the kit writer read it): only the
            pinned = set(autostyle._pins(an).get("wants") or {})          # code's pins stay the design's
            governed = {ax: why for ax, why in governed.items() if ax in pinned}
        kept_for_brief = {ax: wants.pop(ax) for ax in list(wants) if ax in governed}
        if kept_for_brief and log:
            log("look: ✨ the creator's brief keeps " + ", ".join(f"{ax} (learned {v}; {governed[ax]})"
                                                              for ax, v in kept_for_brief.items())[:300])
        concept = dict((design.get("concepts") or [{}])[design.get("chosen") or 0] or {})
        if not concept.get("world"):
            concept["world"] = g0.get("world")
        raw_c = copy.deepcopy(design.get("raw_c") or {})
        ov = dict(raw_c.get("overrides") or {}) if isinstance(raw_c.get("overrides"), dict) else {}
        W = autostyle._worlds_mod()
        bw = [w for w in (autostyle._pins(an).get("worlds") or []) if w in W.WORLDS]
        if wants.get("world") in W.WORLDS and not bw and wants["world"] != concept.get("world"):
            concept["world"] = wants["world"]               # the reference's look carries the world (grounds, maps,
        wants.pop("world", None)                            # headlines, type) — a world the brief names stays
        for ax, cid in (("frame", "frame"), ("grade", "grade"), ("glow", "glow"), ("music_vibe", "vibe"),
                        ("opening", "opening")):
            if wants.get(ax):
                concept[cid] = wants[ax]
                ov.pop(ax, None)
        learned_ov = {ax: v for ax, v in wants.items() if ax not in ("frame", "grade", "glow", "music_vibe", "opening")}
        for ax in learned_ov:
            ov.pop(ax, None)
        raw_c["overrides"] = dict(list(learned_ov.items()) + list(ov.items()))
        if cut:
            try:
                foot = dict(raw_c.get("footage") or {}) if isinstance(raw_c.get("footage"), dict) else {}
                foot["cut_s"] = round(min(6.0, max(2.5, float(cut))), 1)
                raw_c["footage"] = foot
            except (TypeError, ValueError):
                pass
        rec_h = autostyle.recent(channel, exclude_slug=autostyle.title_slug(title), n=autostyle.HISTORY_KEEP)
        an_k = dict(an, _keep_axes=sorted(wants))           # repair_identity leaves the learned axes alone
        g = autostyle.validate(an_k, concept, raw_c, rec_h, minutes, title)
        g["analysis"] = an
        for k in ("made_s",):
            if k in g0:
                g[k] = g0[k]
        ids0, ids1 = autostyle._genome_ids(g0), autostyle._genome_ids(g)
        moved = [f"{k} {ids0.get(k)}->{ids1.get(k)}" for k in ids1 if ids0.get(k) != ids1.get(k)]
        g["learned_moved"] = moved
        missed = [f"{ax} {v} (the look has {ids1.get(ax)})" for ax, v in wants.items()
                  if ax in ids1 and ids1.get(ax) != v]
        if missed:
            g["learned_missed"] = missed                    # a gate refused the id for this title (logged, kept)
        if kept_for_brief:
            g["learned_brief_kept"] = sorted(kept_for_brief)
        if log:
            log("look: ✨ the genome follows the learned style — " + ("; ".join(moved)[:400] or "no axis moved")
                + (" · not taken (gates): " + "; ".join(missed)[:200] if missed else ""))
        return g
    except Exception as e:                                      # noqa: BLE001 - the designed genome is always right
        if log:
            log(f"look: the genome was kept as designed (learned wants not applied: {type(e).__name__}: {str(e)[:100]})")
        return None


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# seeding the library with tonight's hand-learned references
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
SEED_META = {
    "business_brandglow": {
        "style_name": "Brand Glow", "fits": ["business", "tech", "finance_scandal", "internet"],
        "niche_tags": ["business", "tech", "corporate", "power", "brand", "startup", "billion", "deal", "ceo",
                       "acquisition", "silicon", "company"],
        "avoid": ["history_old", "war", "disaster", "nature", "tragedy", "regime"], "tones": ["serious", "tense", "curious"],
        "reference": "MagnatesMedia — The INSANE Truth About OpenAI (dsDcQmJHwQc)", "video": "dsDcQmJHwQc",
        "views": 1230000, "ratio": 1.6, "first_title": "How Microsoft Swallowed a $4 Billion AI Startup",
        "note": "its 'brand' / 'tracker' types draw Microsoft's four-pane mark only when the scene says mark: microsoft"},
    "espionage_void": {
        "style_name": "Void", "fits": ["espionage", "true_crime", "crime_org", "mystery", "politics"],
        "niche_tags": ["spy", "agent", "double", "betrayal", "fbi", "kgb", "cia", "mole", "secret", "traitor",
                       "cold_war", "intelligence", "case"],
        "avoid": ["playful", "upbeat", "nature", "sports", "gaming", "history_old"], "tones": ["tense", "serious"],
        "reference": "ViPPR — How the FBI Caught America's Greatest Traitor (4eLVEJbaFHY)", "video": "4eLVEJbaFHY",
        "views": 1660000, "ratio": 20.0, "first_title": "The FBI Agent Who Spied for Moscow for 22 Years"},
    "money_gulf_atlas": {
        "style_name": "Gulf Money Atlas", "fits": ["business", "geopolitics", "history_modern", "biography"],
        "niche_tags": ["money", "dynasty", "city", "desert", "oil", "gulf", "emirate", "skyline", "megaproject",
                       "dubai", "trade", "rulers"],
        "avoid": ["tragedy", "war", "espionage", "true_crime", "tech"], "tones": ["curious", "serious", "upbeat"],
        "needs": {"geo": {"name": "the Gulf (lon 32-68, lat 12-36: its relief, outlines and streets are baked in)",
                          "any": ["dubai", "abu dhabi", "uae", "emirates", "qatar", "doha", "kuwait", "bahrain",
                                  "oman", "saudi", "riyadh", "gulf", "iran", "iraq"]}},
        "reference": "FINAiUS — Al Maktoums, Trillionaire Family That Built Dubai (SnoGHGFTnzo)", "video": "SnoGHGFTnzo",
        "views": 1200000, "ratio": 2.0, "first_title": "How Dubai Built a City Out of the Desert"},
}


def seed(jobs_root: Path = None, v21: Path = None, log=print) -> list:
    """Copy tonight's three hand-learned kits (+ STYLE.md, DESIGN.md) into the library with their meta (idempotent:
    an existing entry keeps its meta's titles)."""
    jobs_root = Path(jobs_root or "/Volumes/T7/Frontier output/documentary/_work")
    v21 = Path(v21 or Path.home() / ".frontier-learn" / "autostyle2" / "build" / "v21")
    done = []
    for rid, (slug, key) in SEEDS.items():
        src = jobs_root / slug / GENKIT
        if not (src / "kit.json").is_file():
            log(f"seed: {rid} — {src} has no kit.json, skipped")
            continue
        d = LIB / rid
        (d / "kit").mkdir(parents=True, exist_ok=True)
        for f in ("kit.js", "kit.json", "look_overrides.json", "DESIGN.md", "pacing.json"):
            if (src / f).is_file():
                shutil.copyfile(src / f, d / "kit" / f)
        if (v21 / key / "STYLE.md").is_file():
            shutil.copyfile(v21 / key / "STYLE.md", d / "STYLE.md")
        old = _read_json(d / "meta.json")
        sm = SEED_META[rid]
        meta = {"id": rid, "status": "ok", "kind": "reflearn-seed", "version": VERSION, "genre": sm["fits"][0],
                "channel_key": ref_key(sm["reference"].split(" — ")[0]),
                "niche_tags": sm["niche_tags"], "fits": sm["fits"], "avoid": sm["avoid"], "tones": sm["tones"],
                "needs": dict({"threed": False, "archival": False}, **(sm.get("needs") or {})), "threed_preset": "",
                "style_name": sm["style_name"], "reference": sm["reference"], "video": sm["video"],
                "views": sm["views"], "ratio": sm["ratio"], "first_title": sm["first_title"],
                "titles": list(dict.fromkeys(list(old.get("titles") or []) + [_slug(sm["first_title"], 80)])),
                "written": "2026-10-04", "learned_by": "hand run wf_ba84536f-74a (autostyle2/build/v21/" + key + ")",
                "note": sm.get("note", "")}
        spec = _read_json(d / "spec.json")
        if not spec:
            pac = _read_json(src / "pacing.json")
            spec = {"style_name": sm["style_name"], "genome_wants": {}, "pacing": {"median_shot_s": pac.get("cut_s")}
                    if pac.get("cut_s") else {}}
            _write(d / "spec.json", spec)
        _write(d / "meta.json", meta)
        (d / "sheets").mkdir(exist_ok=True)
        for p in [q for q in sorted((v21 / key).glob("compare_*.jpg")) if not q.name.startswith("._")][:4] + \
                [q for q in sorted((v21 / key).glob("sheet_*.jpg")) if not q.name.startswith("._")][:4]:
            if not p.name.startswith("._"):
                shutil.copyfile(p, d / "sheets" / p.name)
        done.append(rid)
        log(f"seed: {rid} <- {src} ({len(_read_json(d / 'kit' / 'kit.json').get('types') or {})} types)")
    return done


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# command line
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _cli(argv: list) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]

    def opt(name, default=None):
        if name in rest:
            i = rest.index(name)
            v = rest[i + 1] if i + 1 < len(rest) else default
            del rest[i:i + 2]
            return v
        return default
    if cmd == "library":
        for e in library():
            print(f"{e['id']:28s} {e['status']:6s} kit={'yes' if e['kit'] else 'no ':3s} fits={','.join(e.get('fits') or [])}"
                  f" needs={e.get('needs')}")
        return 0
    if cmd == "seed":
        print(seed())
        return 0
    if cmd == "match":
        offline = "--offline" in rest
        rest = [r for r in rest if r != "--offline"]
        brief = opt("--brief", "") or ""
        import autostyle
        for t in rest:
            an = autostyle.offline_analysis(t, brief=brief) if offline else \
                autostyle.design(autostyle._engine(), t, brief=brief)["genome"]["analysis"]
            print(t, an.get("genre"), an.get("tone"), "| brief:", autostyle._brief_line(autostyle._pins(an))[:160]
                  if brief else "-")
            for s, why, e in match(an, t):
                ok, bwhy = brief_check(e, an, t, judge=False) if s >= _envf("REFLEARN_LIB_MIN", LIB_MIN) else (None, "")
                print(f"   {s:6.3f} {e['id']:42s} {why}"
                      + (f"\n          brief: {'reuse allowed' if ok else 'NOT reused'} — {bwhy}" if ok is not None else ""))
        return 0
    if cmd == "validate":
        out = Path(opt("--out", "") or Path(rest[0]).parent / "reflearn_check")
        gk = Path(rest[0])
        media = {"ground": str(KIT_DIR / "preview_ground.jpg"), "photo": opt("--photo", "") or ""}
        chk = check(gk, media, out, print)
        sheet = _ours_sheet(chk, out / "ours_sheet.jpg", f"{gk}: three frames per scene type")
        print(json.dumps({k: chk[k] for k in ("name", "browser", "why", "bad", "problems")}, indent=1)[:4000])
        print("sheet:", sheet)
        return 1 if chk["bad"] else 0
    if cmd == "prove":
        job = Path(opt("--job"))
        minutes = int(opt("--minutes", "12") or 12)
        brief = opt("--brief", "")
        hist = opt("--history", str(job.parent / "test_history.json"))
        pod = opt("--pod", "")
        os.environ["AUTOSTYLE_HISTORY"] = hist
        import autostyle
        eng = autostyle._engine()
        if pod:                                         # proof runs: the engine's own validate renders on a pod
            sys.path.insert(0, _env("REFLEARN_PODCHECK_DIR") or str(Path.home() / ".frontier-learn" / "autostyle2" /
                                                                     "build" / "v22" / "reflearn"))
            import podcheck
            import reflearn as _engine_copy             # the module autostyle imports (this file runs as __main__)
            _engine_copy.RENDERER = podcheck.renderer(pod)
        if brief:
            eng.set_extra(brief)
        title = rest[0]
        job.mkdir(parents=True, exist_ok=True)
        (job / "title.txt").write_text(f"{title}\n{minutes} minutes\n", encoding="utf-8")
        t0 = time.time()
        name = autostyle.make(eng, title, job, "documentary", minutes, log=lambda m: print(m, flush=True))
        print(f"\nlook: {name or '(plain)'} in {(time.time() - t0) / 60:.1f} min; genkit: "
              f"{sorted(p.name for p in (job / GENKIT).glob('*')) if (job / GENKIT).is_dir() else 'none'}")
        return 0 if name else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
