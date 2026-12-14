"""Style copier, steps 3 + 4 — Claude studies the reference and writes the style (SPEC.md "brain.py").

analyse(job)     every depth: camera_track() first — cv2 ORB similarity fits between 2-fps frames -> zoom/roll/pan
                           (learned/camera_motion.json; its CAMERA line heads every prompt's MEASURED block)
                 quick:    one vision pass over contact sheets -> learned/quick/pass1.json
                 standard: an orientation pass, then 3-5 segment analysts (`claude -p`, briefs/SEGMENT.md)
                           -> learned/segments/segN.md
                 deep:     6-10 segment analysts, then 6 specialists (briefs/SPECIALIST.md + briefs/specialists/)
                           -> learned/specialists/<SLUG>.md
synthesise(job)  quick:    a second vision pass (close-up sheets around pass 1's devices) -> STYLE_SPEC.json + a
                           short STYLE_BIBLE.md; DEVICE_LIBRARY.md is written from the spec
                 standard: the synth agent (briefs/SYNTH.md) -> STYLE_BIBLE.md, DEVICE_LIBRARY.md, STYLE_SPEC.json
                 deep:     synth -> critic (briefs/CRITIC.md) -> patch (briefs/PATCH.md)
                 every depth: STYLE_SPEC.json is normalised and validated (SCHEMA below); one repair call on failure;
                           the channel's name is scrubbed and any ≥ 9-word run of its narration is cut (strip_narration).

Agentic stages run the user's own Claude Code: `claude -p` in stream-json, cwd = the job folder, --restricted with a
fixed allowlist (Read, Glob, Grep, Write/Edit under learned/ only, Bash only for `python -m stylecopy.tools …`, which
then refuses a JOB other than "." and an OUT outside learned/), ≤ 3 sessions at once (each also takes a place at make_video's machine-wide claude_slot door), a per-stage time
budget, one retry, short progress lines into job.json, and the process group killed on stop. No Claude Code: the
quick passes run through make_video.claude_vision (any depth falls back to quick). Never prints or stores a key.

    python -m stylecopy.brain analyse JOB | synthesise JOB | validate SPEC.json | prompt JOB <stage>
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .job import Job, Stopped, write_json

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
BRIEFS = HERE / "briefs"
SHAPES = ("footage_kit", "map_world", "illustration", "presenter")
SPECIALISTS = ("CAMERA_TRANSITIONS", "TYPE_CAPTIONS", "COLOUR_GRADE", "GRAPHICS_ICONS", "SOUND_PACING", "SCRIPT_SHAPE")
MAX_AGENTS = 3
# depth presets: segment analysts (min, max, seconds of reference per analyst), minutes per agent stage
PRESETS = {
    "quick":    {"segments": (0, 0, 0), "specialists": (), "critic": False,
                 "minutes": {}},
    "standard": {"segments": (3, 5, 200), "specialists": (), "critic": False,
                 "minutes": {"segment": 22, "synth": 25}},
    "deep":     {"segments": (6, 10, 80), "specialists": SPECIALISTS, "critic": True,
                 "minutes": {"segment": 32, "specialist": 28, "synth": 40, "critic": 22, "patch": 18}},
}
# Opus 5.5 costs ~1.3x Sonnet per token and sees type, hairlines and motion better: every agent stage defaults to it
MODELS = {"segment": "opus", "specialist": "opus", "synth": "opus", "critic": "opus", "patch": "opus",
          "orient": "opus"}
TOOLS = "Read,Glob,Grep,Write,Edit,Bash"
# Bash = Frontier's own tools only. No ffprobe: its -o writes anywhere and it opens URLs (`tools info .` reports the
# duration, size and fps). The tools refuse a JOB other than the cwd and an OUT outside learned/ (CONFINE below).
ALLOWED = ("Read", "Glob", "Grep", "Write(./learned/**)", "Edit(./learned/**)",
           "Bash(python -m stylecopy.tools *)", "Bash(/usr/bin/python3 -m stylecopy.tools *)")
CONFINE = "learned"                      # agent_env -> FRONTIER_STYLECOPY_CONFINE: where tools.py lets agents write
AGENT_SYSTEM = (
    "You are a senior motion designer and editor studying a reference video so a builder can copy its style 1:1. "
    "Your working directory is the job folder. Only `python -m stylecopy.tools …` runs (JOB is always `.`, every OUT "
    "a path under learned/); anything else is denied — never retry a denied command, use the listed tools. Several "
    "tool commands joined with `;` are fine; loops, pipes, redirects, mkdir and rm are denied (the tools create their "
    "output folders); make stills as .png. You may write only under learned/. Open images with the Read tool: you can "
    "see them. Work steadily through the brief and write your deliverable early and often. Never write the channel's "
    "name, logo text, watermark or narration sentences, and never list the channel's own watermark, wordmark or logo "
    "as a device (that is identity, not technique).")


def _env(name: str, default: str = "") -> str:
    return str(os.environ.get(name) or default).strip()


def _model(stage: str) -> str:
    return _env(f"FRONTIER_STYLECOPY_MODEL_{stage.upper()}") or _env("FRONTIER_STYLECOPY_MODEL") or MODELS[stage]


def _minutes(depth: str, stage: str) -> float:
    try:
        f = float(_env("FRONTIER_STYLECOPY_TIME_SCALE", "1") or 1)
    except ValueError:
        f = 1.0
    return max(1.0, PRESETS[depth]["minutes"].get(stage, 20) * f)


def mmss(t: float) -> str:
    t = max(0.0, float(t or 0))
    return f"{int(t // 60)}:{int(t % 60):02d}"


def _read(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _text(p: Path, n: int = 0) -> str:
    try:
        s = Path(p).read_text(encoding="utf-8", errors="replace")
        return s[:n] if n else s
    except OSError:
        return ""


def brief(name: str) -> str:
    return _text(BRIEFS / name)


def fill(tpl: str, **kw) -> str:
    """[KEY] tokens -> values (unknown tokens stay, so a brief can show literal brackets)."""
    for k, v in kw.items():
        tpl = tpl.replace(f"[{k}]", str(v))
    return tpl


def _json_obj(text) -> dict:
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
        if isinstance(val, dict) and len(val) >= 3:
            return val
    return {}


# ── Stop: never swallowed (run.py turns the first SIGTERM into Stopped, then latches and ignores the next one) ──────
_PASS = (Stopped, KeyboardInterrupt)       # every broad `except` below lets these through first


def _stopping(job: Job = None) -> bool:
    """Stop asked: run.py's latch is set (a Stopped some library swallowed still counts) or job.json "stop"."""
    for name in ("stylecopy.run", "__main__"):
        flag = getattr(sys.modules.get(name), "_STOPPING", None)
        if isinstance(flag, list) and flag and flag[0] is True:
            return True
    return bool(job is not None and job.read().get("stop"))


def _stop_now(job: Job = None) -> None:
    if _stopping(job):
        raise Stopped()


def _guarded(job: Job, fn, *a, **kw):
    """fn(*a, **kw) — a Claude call — in a daemon thread while THIS thread watches Stop, so a Stop lands within ~0.5 s
    even when the call catches broadly or retries inside (make_video's providers do); its `claude` child process goes
    with run.py's kill_children. The call's own exception (SystemExit too) is re-raised here."""
    _stop_now(job)
    box: dict = {}

    def work():
        try:
            box["out"] = fn(*a, **kw)
        except BaseException as e:                              # noqa: BLE001 - handed to the caller
            box["err"] = e
    th = threading.Thread(target=work, daemon=True, name="brain-claude-call")
    th.start()
    while th.is_alive():
        th.join(0.5)                                            # a SIGTERM's Stopped is raised right here
        if th.is_alive():
            _stop_now(job)
    _stop_now(job)                                              # a Stop the call swallowed: no retry after it
    if "err" in box:
        raise box["err"]
    return box.get("out")


# ── what the job holds ──────────────────────────────────────────────────────────────────────────────────────────────
def info(job: Job) -> dict:
    return _read(job.dir / "ref" / "info.json")


def duration(job: Job) -> float:
    d = info(job).get("duration") or job.source().get("duration") or _read(job.dir / "measure.json").get("duration")
    if not d and job.ref_video().exists():
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(job.ref_video())], capture_output=True, text=True, timeout=30)
            d = float(r.stdout.strip() or 0)
        except (OSError, ValueError, subprocess.SubprocessError):
            d = 0
    return float(d or 0)


def windows(job: Job) -> list:
    """The analysis windows [[a, b], ...] (ingest's info.json; measure.json's; else the whole video)."""
    for src in (info(job), _read(job.dir / "measure.json")):
        w = src.get("windows")
        if isinstance(w, list) and w and all(isinstance(x, (list, tuple)) and len(x) == 2 for x in w):
            return [[float(a), float(b)] for a, b in w if float(b) > float(a)]
    d = duration(job)
    return [[0.0, round(d, 2)]] if d else []


def remote(job: Job) -> bool:
    return bool(info(job).get("remote") or job.read().get("remote")) and not job.ref_video().exists()


def _trim(v, depth: int = 0):
    """measure.json made small for a prompt: long lists cut (head + count), floats rounded, deep nests flattened."""
    if isinstance(v, float):
        return round(v, 2)
    if isinstance(v, dict):
        return {k: _trim(x, depth + 1) for k, x in v.items() if not str(k).startswith("_")} if depth < 4 else "{…}"
    if isinstance(v, list):
        if len(v) > 16:
            return [_trim(x, depth + 1) for x in v[:12]] + [f"…(+{len(v) - 12} more)"]
        return [_trim(x, depth + 1) for x in v]
    if isinstance(v, str) and len(v) > 300:
        return v[:300] + "…"
    return v


def measure_summary(job: Job, n: int = 5000) -> str:
    """measure.json for a prompt: its own "summary" lines first, then the rest trimmed (lists cut, floats rounded)."""
    m = _read(job.dir / "measure.json")
    head = m.pop("summary", "")
    head = "\n".join(head) if isinstance(head, list) else str(head or "")
    for k in ("frames", "transcript", "segments_words", "secs", "version"):
        m.pop(k, None)
    if isinstance(m.get("words"), list):                     # the word list goes in on its own (transcript())
        m.pop("words")
    rest = json.dumps(_trim(m), ensure_ascii=False, separators=(",", ":"))
    cam = str(_read(job.learned / "camera_motion.json").get("summary") or "")
    head = "\n".join(x for x in (head, cam) if x)
    s = (head + "\nDETAIL: " + rest) if head else rest
    if remote(job):
        watch = _text(job.dir / "ref" / "remote_watch.md", 9000)
        s = (s[:2000] + "\nREMOTE WATCH LOG (YouTube refused the download; a video model watched the link and logged "
             "every shot):\n" + watch)
    return (s[:n] + "…") if len(s) > n else (s or "(no measurements)")


def words(job: Job) -> list:
    """[{w, s, e}] from measure.json / ref/words.json, or [] (then transcript() reads the text files)."""
    for src in (_read(job.dir / "measure.json").get("words"), _read(job.dir / "ref" / "words.json").get("words")):
        if isinstance(src, list) and src:
            return src
    try:
        w = json.loads((job.dir / "ref" / "words.json").read_text(encoding="utf-8"))
        return w if isinstance(w, list) else []
    except (OSError, ValueError):
        return []


def transcript(job: Job, n: int = 3000) -> str:
    """The narration with [m:ss] marks, cut to n chars (start, middle and end) — for the script shape only."""
    ws, out, mark = words(job), [], -99.0
    for x in ws:
        if not isinstance(x, dict):
            continue
        t = float(x.get("s") or x.get("start") or 0)
        if t - mark >= 20:
            out.append(f"\n[{mmss(t)}]")
            mark = t
        out.append(str(x.get("w") or x.get("word") or "").strip())
    text = " ".join(out).strip()
    if not text:
        for p in ("ref/transcript.txt", "measure/transcript.txt", "ref/ref.txt"):
            text = _text(job.dir / p).strip()
            if text:
                break
    if not text:
        for p in sorted((job.dir / "ref").glob("*.vtt")) + sorted((job.dir / "ref").glob("*.srt")):
            raw = _text(p)
            text = " ".join(ln for ln in raw.splitlines() if ln.strip() and "-->" not in ln
                            and not ln.strip().isdigit() and not ln.startswith(("WEBVTT", "Kind:", "Language:")))
            break
    if len(text) <= n:
        return text or "(no transcript)"
    a, b = int(n * 0.45), int(n * 0.25)
    mid = len(text) // 2
    return text[:a] + "\n…\n" + text[mid - b // 2: mid + b // 2] + "\n…\n" + text[-(n - a - b):]


def _frame_count(job: Job, src: str) -> int:
    d = job.dir / "frames" / src
    return sum(1 for _ in d.glob("*.jpg")) if d.is_dir() else 0


def files_note(job: Job) -> str:
    """The FILES list for a brief: only what this job really has."""
    L, inf = [], info(job)
    if job.ref_video().exists():
        sz = inf.get("size") or ["?", "?"]
        L.append(f"- `ref/ref.mp4` — the reference ({mmss(duration(job))}, {sz[0]}x{sz[1]}, {inf.get('fps') or '?'} fps)."
                 " Study only the analysis windows: " + ", ".join(f"{a:g}-{b:g} s" for a, b in windows(job)) + ".")
    for src, what in (("f2", "2 fps, 640 px wide"), ("f5", "5 fps, 960 px wide, around transitions and busy moments")):
        k = _frame_count(job, src)
        if k:
            L.append(f"- `frames/{src}/` — {k} frames, {what} (the `sheet` tool reads them; use it rather than opening "
                     "single frames).")
    sheets = sorted(p.name for p in (job.dir / "sheets").glob("*.jpg")) if (job.dir / "sheets").is_dir() else []
    if sheets:
        L.append(f"- `sheets/` — overview contact sheets made by the measuring step ({len(sheets)}: "
                 + ", ".join(sheets[:8]) + (" …" if len(sheets) > 8 else "") + ").")
    if words(job):
        L.append("- word timings: `measure.json` \"words\" or `ref/words.json` ([{w, s, e}], ±0.1 s).")
    for p in ("ref/transcript.txt", "ref/remote_watch.md", "ref/audio.wav", "ref/secondary.mp4"):
        if (job.dir / p).exists():
            L.append(f"- `{p}`" + (" — a second video of the same channel (first 3 min) for cross-checks."
                                   if p.endswith("secondary.mp4") else ""))
    if (job.dir / "learned" / "camera_motion.json").exists():
        L.append("- `learned/camera_motion.json` — MEASURED camera: zoom, roll (+ = clockwise) and pan for every 0.5 s "
                 "(\"pairs\"), the roll \"swings\" and the \"fast\" moves. Trust it over your eye for camera numbers.")
    if (job.dir / "learned" / "quick" / "pass1.json").exists():
        L.append("- `learned/quick/pass1.json` — a first fast look over the whole video (an orientation, not truth).")
    return "\n".join(L) or "- (only measure.json)"


def fonts_line() -> str:
    try:
        import reflearn
        return reflearn._fonts_line()
    except _PASS:
        raise
    except Exception:                                           # noqa: BLE001
        return ("Montserrat, Inter, Poppins, Oswald, Bebas Neue, Anton, Roboto Condensed, Barlow Condensed, EB Garamond, "
                "Playfair Display, DM Serif Display, Lora, Courier Prime, Special Elite, Space Mono, Caveat, Patrick Hand")


def ctx(job: Job, measure_chars: int = 5000) -> dict:
    """The tokens every brief shares."""
    inf = info(job)
    sz = inf.get("size") or [inf.get("width") or 1920, inf.get("height") or 1080]
    return {"REF_TITLE": str(inf.get("title") or job.source().get("title") or "the reference")[:160],
            "DURATION_MMSS": mmss(duration(job)), "RES": f"{sz[0]}x{sz[1]}, {inf.get('fps') or 30:g} fps",
            # "." not the absolute folder: the cwd IS the job (tools.py refuses any other), and a Windows path's
            # backslashes would be eaten by Git Bash when unquoted
            "JOB": ".", "PY": "python", "FILES": files_note(job),
            "MEASURE": measure_summary(job, measure_chars), "FONTS": fonts_line(),
            "SPEC_SHAPE": brief("SPEC_SHAPE.md").strip(), "CHECKLIST": brief("CHECKLIST.md").strip()}


def channel_name(job: Job) -> str:
    return str(info(job).get("channel") or job.source().get("channel") or "").strip()


def scrub(text: str, job: Job) -> str:
    """The reference channel's name never reaches the style (technique, not identity)."""
    ch = channel_name(job)
    if len(ch) >= 3:
        text = re.sub(re.escape(ch), "the reference", text, flags=re.I)
    return text


_NARR: dict = {}


def _narration_grams(job: Job, n: int) -> set:
    """Every n-word run of the reference's narration (lower case), cached per job."""
    key = (str(job.dir), n)
    if key not in _NARR:
        ws = [str(x.get("w") or x.get("word") or "") for x in words(job) if isinstance(x, dict)]
        text = " ".join(ws) or _text(job.dir / "ref" / "transcript.txt")
        toks = [t.lower() for t in re.findall(r"[A-Za-z0-9']+", re.sub(r"\[[^\]]*\]", " ", text))]
        _NARR[key] = {tuple(toks[i:i + n]) for i in range(max(0, len(toks) - n + 1))}
    return _NARR[key]


def strip_narration(text: str, job: Job, n: int = 9, keep: int = 6) -> str:
    """Never the channel's words: any run of ≥ n words that is also in the narration is cut to its first `keep`
    words + "…" (quotes of ≤ 8 words, which anchor timestamps, stay)."""
    grams = _narration_grams(job, n)
    if not grams or not text:
        return text
    toks = [(m.start(), m.end(), m.group(0).lower()) for m in re.finditer(r"[A-Za-z0-9']+", text)]
    cuts, i = [], 0
    while i <= len(toks) - n:
        if tuple(t[2] for t in toks[i:i + n]) in grams:
            j = i + n
            while j < len(toks) and tuple(t[2] for t in toks[j - n + 1:j + 1]) in grams:
                j += 1
            cuts.append((toks[i + keep - 1][1], toks[j - 1][1]))
            i = j
        else:
            i += 1
    for a, b in reversed(cuts):
        text = text[:a] + "…" + text[b:]
    return text


def _strip_all(v, job: Job):
    if isinstance(v, str):
        return strip_narration(v, job)
    if isinstance(v, list):
        return [_strip_all(x, job) for x in v]
    if isinstance(v, dict):
        return {k: _strip_all(x, job) for k, x in v.items()}
    return v


# ── Claude Code sessions ────────────────────────────────────────────────────────────────────────────────────────────
_MV: list = []
_LIVE: set = set()
_LIVE_LOCK = threading.Lock()


def _mv():
    """make_video (its Claude plumbing), imported once; None when it cannot load."""
    if not _MV:
        try:
            if str(FRONTIER) not in sys.path:
                sys.path.insert(0, str(FRONTIER))
            import make_video
            _MV.append(make_video)
        except _PASS:
            raise
        except BaseException as e:                              # noqa: BLE001 - SystemExit from a broken .env too
            _MV.append(None)
            print(f"brain: make_video not available ({type(e).__name__}: {str(e)[:120]})", file=sys.stderr)
    return _MV[0]


def claude_exe() -> str:
    mv = _mv()
    try:
        return mv._claude_exe() if mv else (shutil.which("claude") or "")
    except _PASS:
        raise
    except Exception:                                           # noqa: BLE001
        return ""


def _shim_files(exe: str, nt: bool) -> dict:
    """{file name: body} of the `python` shim. Everywhere a `#!/bin/sh` script named plain `python`: Claude Code's Bash
    tool is Git Bash on Windows, which runs `python` / `python.exe` from PATH (a shebang file counts as executable
    there) and never a .cmd — without it Git Bash found the Microsoft Store stub or an interpreter without numpy/cv2.
    The exe path gets forward slashes (Git Bash eats backslashes). Windows also keeps python.cmd for cmd.exe."""
    files = {"python": '#!/bin/sh\nexec "' + (exe.replace("\\", "/") if nt else exe) + '" "$@"\n'}
    if nt:
        files["python.cmd"] = f'@"{exe}" %*\r\n'
    return files


def _shim() -> Path:
    """A `python` on PATH that is this interpreter (the allowlist says `python -m stylecopy.tools`; a Mac may have
    no `python`, and /usr/bin/python3 is a launcher that cannot be symlinked)."""
    from .job import ROOT
    d = ROOT / ".bin"
    d.mkdir(parents=True, exist_ok=True)
    for name, body in _shim_files(sys.executable or "python3", os.name == "nt").items():
        p, raw = d / name, body.encode("utf-8")              # bytes: no CRLF in the sh script on Windows
        try:
            same = p.read_bytes() == raw
        except OSError:
            same = False
        if not same:
            p.write_bytes(raw)
            if not name.endswith(".cmd"):
                p.chmod(0o755)
    return d


def agent_env() -> dict:
    mv = _mv()
    env = mv._cc_env() if mv else {k: v for k, v in os.environ.items()
                                    if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    # connected with an API key instead of a Claude login (as the desktop app's agent does): the CLI uses that key
    if mv and str(getattr(mv, "CLAUDE_PROVIDER", "")).lower() == "anthropic" and os.environ.get("ANTHROPIC_API_KEY"):
        env["ANTHROPIC_API_KEY"] = os.environ["ANTHROPIC_API_KEY"]
    from .job import ROOT
    env["PATH"] = str(_shim()) + os.pathsep + env.get("PATH", "")
    env["PYTHONPATH"] = str(FRONTIER) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["FRONTIER_STYLECOPY_DIR"] = str(ROOT)
    env["FRONTIER_STYLECOPY_CONFINE"] = CONFINE            # tools.py: JOB = the cwd, every OUT under learned/
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    return env


_HELP: list = []


def _cli_has(flag: str) -> bool:
    """Does this Claude Code know `flag`? (`claude --help`, read once; an old CLI without --restricted still runs, with
    every file tool scoped to the job folder by its permission rules instead)."""
    if not _HELP:
        try:
            _HELP.append(subprocess.run([claude_exe(), "--help"], capture_output=True, text=True, timeout=30,
                                        env=agent_env()).stdout or "")
        except (OSError, subprocess.SubprocessError):
            _HELP.append("")
    return flag in _HELP[0]


def agent_cmd(model: str) -> list:
    if _cli_has("--restricted"):
        safe, allowed = ["--restricted"], list(ALLOWED)
    else:
        safe = []
        allowed = [("Read(./**)" if x == "Read" else "Glob(./**)" if x == "Glob" else "Grep(./**)" if x == "Grep" else x)
                   for x in ALLOWED]
    return [claude_exe(), "-p", "--model", model, *safe, "--tools", TOOLS, "--allowedTools", *allowed,
            "--permission-mode", "dontAsk", "--strict-mcp-config", "--output-format", "stream-json", "--verbose",
            "--no-session-persistence", "--disable-slash-commands", "--append-system-prompt", AGENT_SYSTEM]


def _kill(proc, grace: float = 4.0) -> None:
    """End a session and everything it started (its own process group)."""
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=20)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


def stop_children() -> None:
    """Kill every Claude Code session this process started (run.py's kill_children reaches them too)."""
    with _LIVE_LOCK:
        procs = list(_LIVE)
    for p in procs:
        _kill(p)


def _take_slot(stop: threading.Event, who=None):
    """One place at make_video's machine-wide Claude Code door (the same flock files as make_video.claude_slot), waited
    for while watching Stop; None = no door on this machine (or 30 min of waiting: go without, as claude_slot does)."""
    mv = _mv()
    if not mv or not all(hasattr(mv, x) for x in ("_slot_dir", "_slot_lock", "_claude_slot_count")):
        return None
    try:
        if hasattr(mv, "_speed_on") and not mv._speed_on("CLAUDE_SLOTS"):
            return None
        d, n = mv._slot_dir(), mv._claude_slot_count("cli")
        d.mkdir(parents=True, exist_ok=True)
    except _PASS:
        raise
    except Exception:                                           # noqa: BLE001
        return None
    t0, said = time.time(), False
    while time.time() - t0 < 1800:
        for k in range(n):
            if stop.is_set():
                raise Stopped()
            try:
                fh = open(d / f"cli.{k + 1}.lock", "a+", encoding="utf-8")
            except OSError:
                return None
            if mv._slot_lock(fh):
                return fh
            fh.close()
        if who is not None and not said and time.time() - t0 > 20:
            who.line, said = "waiting for a free Claude Code place on this computer", True
        time.sleep(1.0)
    return None


def _give_slot(fh) -> None:
    if fh is None:
        return
    mv = _mv()
    try:
        mv._slot_unlock(fh)
    except Exception:                                           # noqa: BLE001
        pass
    try:
        fh.close()
    except OSError:
        pass


def _say_tool(name: str, inp: dict) -> str:
    """One short progress line for a tool call."""
    inp = inp if isinstance(inp, dict) else {}
    if name == "Bash":
        c = str(inp.get("command") or "")
        m = re.search(r"stylecopy\.tools\s+(\w+)\s+\S+\s+([\d.]+)(?:\s+([\d.]+))?", c)
        if m and m.group(1) == "sheet" and m.group(3):
            return f"contact sheet {mmss(float(m.group(2)))}–{mmss(float(m.group(3)))}"
        if m and m.group(1) == "still":
            return f"frame at {float(m.group(2)):.2f} s"
        if m and m.group(1) == "clip":
            return f"clip from {mmss(float(m.group(2)))}"
        return "measuring" if "stylecopy.tools" in c else "checking a file"
    p = Path(str(inp.get("file_path") or inp.get("path") or inp.get("pattern") or ""))
    if name == "Read":
        return f"looking at {p.name}" if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else f"reading {p.name}"
    if name in ("Write", "Edit"):
        return f"writing {p.name}"
    return name.lower()


class Agent:
    """One `claude -p` session for one brief, run in a worker thread (one retry); the main thread reads .line etc."""

    def __init__(self, job: Job, name: str, label: str, prompt: str, stage: str, expect: Path, min_bytes: int = 1500):
        self.job, self.name, self.label, self.prompt, self.stage = job, name, label, prompt, stage
        self.expect, self.min_bytes = Path(expect), min_bytes
        self.model = _model(stage)
        self.minutes = _minutes(job.depth, stage)
        self.state, self.line, self.error, self.text = "waiting", "", "", ""
        self.tools, self.usd, self.tin, self.tout, self.turns = 0, 0.0, 0, 0, 0
        self.t0 = self.t_end = 0.0
        self.fatal = False                       # login / plan limit: no retry, the caller falls back
        self.proc = None
        self._log = job.dir / "learned" / "agents" / f"{name}.log"

    def produced(self) -> bool:
        try:
            return self.expect.stat().st_size >= self.min_bytes
        except OSError:
            return False

    def share(self) -> float:
        """How far this agent is, 0..1, for the progress bar (time-based; done = 1)."""
        if self.state in ("done", "failed"):
            return 1.0
        if not self.t0:
            return 0.0
        return min(0.95, (time.time() - self.t0) / max(60.0, self.minutes * 60.0))

    def _note(self, s: str) -> None:
        try:
            self._log.parent.mkdir(parents=True, exist_ok=True)
            with open(self._log, "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + s.replace("\n", " ")[:400] + "\n")
        except OSError:
            pass

    def run(self, stop: threading.Event) -> bool:
        for attempt in range(2):
            if stop.is_set():
                raise Stopped()
            budget = self.minutes * (1.0 if attempt == 0 else 0.6)
            prompt = self.prompt if attempt == 0 else self.prompt + (
                "\n\nNOTE: a previous attempt stopped early. Read what it already wrote under learned/ (your "
                "deliverable may exist) and carry on from there instead of starting over.")
            ok = self._once(prompt, budget, stop)
            if ok or self.fatal or stop.is_set():
                break
            self._note(f"attempt {attempt + 1} failed: {self.error}")
        self.state = "done" if self.produced() else ("stopped" if stop.is_set() else "failed")
        self.t_end = time.time()
        return self.state == "done"

    def _once(self, prompt: str, minutes: float, stop: threading.Event) -> bool:
        exe = claude_exe()
        if not exe:
            self.error, self.fatal = "Claude Code is not installed", True
            return False
        fh = _take_slot(stop, self)
        try:
            return self._spawn(prompt, minutes, stop)
        finally:
            _give_slot(fh)

    def _spawn(self, prompt: str, minutes: float, stop: threading.Event) -> bool:
        kw = {"start_new_session": True} if os.name != "nt" else {
            "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | 0x08000000}
        err_path = self.job.dir / "learned" / "agents" / f"{self.name}.err"
        err_path.parent.mkdir(parents=True, exist_ok=True)
        self.expect.parent.mkdir(parents=True, exist_ok=True)
        self.state, self.t0, self.line = "running", self.t0 or time.time(), "starting"
        self._note(f"start · {self.model} · budget {minutes:.0f} min")
        with open(err_path, "a", encoding="utf-8") as err:
            try:
                proc = subprocess.Popen(agent_cmd(self.model), cwd=str(self.job.dir), env=agent_env(),
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True,
                                        encoding="utf-8", errors="replace", bufsize=1, **kw)
            except OSError as e:
                self.error, self.fatal = f"Claude Code could not start: {e}", True
                return False
            self.proc = proc
            with _LIVE_LOCK:
                _LIVE.add(proc)
            result: dict = {}
            reader = threading.Thread(target=self._read, args=(proc, result), daemon=True)
            reader.start()
            try:
                proc.stdin.write(prompt)
                proc.stdin.close()
            except OSError:
                pass
            deadline, timed_out = time.time() + minutes * 60.0, False
            try:
                while proc.poll() is None:
                    if stop.is_set():
                        _kill(proc)
                        raise Stopped()
                    if time.time() > deadline:
                        timed_out = True
                        self._note("time budget over — stopping the session")
                        _kill(proc)
                        break
                    time.sleep(0.5)
            finally:
                if proc.poll() is None:
                    _kill(proc)
                with _LIVE_LOCK:
                    _LIVE.discard(proc)
            reader.join(timeout=15)
        if result:
            self.text = str(result.get("result") or "")[:4000]
            self.usd += float(result.get("total_cost_usd") or 0)
            u = result.get("usage") or {}
            self.tin += int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0) \
                + int(u.get("cache_creation_input_tokens") or 0)
            self.tout += int(u.get("output_tokens") or 0)
            self.turns += int(result.get("num_turns") or 0)
            self._meter(result)
        bad = (not result) or bool(result.get("is_error"))
        why = (str(result.get("result") or "") if result.get("is_error") else "") or _text(err_path)[-400:]
        if re.search(r"log ?in|authenticat|oauth|usage limit|limit reached|credit balance", why, re.I):
            self.fatal = True
        if timed_out:
            self.error = f"ran past its {minutes:.0f}-minute budget"
        elif bad:
            self.error = (why.strip().splitlines() or [f"exit {proc.returncode}"])[-1][:240]
        self._note(f"end · ok={not bad} · tools {self.tools} · ${self.usd:.2f} · {self.error or 'fine'}")
        if self.text:
            self._note("final: " + self.text[:1500])
        return self.produced() and (not bad or timed_out)

    def _read(self, proc, result: dict) -> None:
        """The session's stream-json, line by line: tool calls -> progress lines, the result -> `result`."""
        for raw in proc.stdout:
            raw = raw.strip()
            if not raw.startswith("{"):
                continue
            try:
                m = json.loads(raw)
            except ValueError:
                continue
            t = m.get("type")
            if t == "assistant" and not m.get("parent_tool_use_id"):
                for b in (m.get("message") or {}).get("content") or []:
                    if b.get("type") == "tool_use":
                        self.tools += 1
                        self.line = _say_tool(str(b.get("name") or ""), b.get("input") or {})
                        self._note(f"{b.get('name')}: " + json.dumps(b.get("input") or {}, ensure_ascii=False)[:300])
            elif t == "user" and not m.get("parent_tool_use_id"):
                for b in (m.get("message") or {}).get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                        c = b.get("content")
                        c = c if isinstance(c, str) else json.dumps(c, ensure_ascii=False)
                        self._note("tool error: " + c[:300])
            elif t == "result":
                result.clear()
                result.update(m)

    def _meter(self, result: dict) -> None:
        """Frontier's own token meter counts this session like its other `claude -p` calls (never fatal)."""
        mv = _mv()
        try:
            if mv and hasattr(mv, "meter_cli_reply"):
                mv.meter_cli_reply(json.dumps(result), route="research", model=self.model, t0=self.t0,
                                   prompt=self.prompt[:2000])
        except Exception:                                       # noqa: BLE001
            pass


def _record(job: Job, agents: list) -> None:
    """job.json "brain": every session's model, minutes, tools, tokens and API-equivalent $; cost.usd grows by it."""
    d = job.read().get("brain") or {}
    st = d.get("stages") or {}
    add = 0.0
    for a in agents:
        prev = st.get(a.name) or {}
        add += max(0.0, a.usd - float(prev.get("usd") or 0))
        st[a.name] = {"stage": a.stage, "model": a.model, "state": a.state, "usd": round(a.usd, 4),
                      "tokens_in": a.tin, "tokens_out": a.tout, "tools": a.tools, "turns": a.turns,
                      "minutes": round(((a.t_end or time.time()) - a.t0) / 60.0, 1) if a.t0 else 0,
                      "error": a.error[:200]}
    d["stages"] = st
    d["usd_api"] = round(sum(float(s.get("usd") or 0) for s in st.values()), 4)
    job.update(brain=d)
    if add > 0:
        job.cost(usd=add)


def _record_call(job: Job, name: str, model: str, chars_in: int, chars_out: int, images: int, t0: float) -> None:
    """A single quick-pass call: estimated tokens and API-equivalent $ (reflearn's prices)."""
    pin, pout = (4.0, 20.0) if "opus" in str(model) else (3.0, 15.0)
    tin, tout = int(chars_in / 3.6 + images * 1750), int(chars_out / 3.4)
    usd = round((tin * pin + tout * pout) / 1e6, 4)
    d = job.read().get("brain") or {}
    st = d.get("stages") or {}
    st[name] = {"stage": "quick", "model": model, "state": "done" if chars_out else "failed", "usd": usd,
                "tokens_in": tin, "tokens_out": tout, "images": images, "minutes": round((time.time() - t0) / 60, 1)}
    d["stages"] = st
    d["usd_api"] = round(sum(float(s.get("usd") or 0) for s in st.values()), 4)
    job.update(brain=d)
    job.cost(usd=usd)


def run_agents(job: Job, agents: list, p0: float, p1: float, what: str) -> list:
    """Run the sessions, ≤ MAX_AGENTS at once; the MAIN thread reports progress (job.progress = the stop check) and
    the latest tool line. Stop / SIGTERM (run.py raises Stopped) kills every session. -> the agents that delivered."""
    if not agents:
        return []
    stop = threading.Event()
    ex = ThreadPoolExecutor(max_workers=min(MAX_AGENTS, len(agents)))
    futs = [ex.submit(a.run, stop) for a in agents]
    job.log(f"{what}: {len(agents)} Claude Code session(s), up to {min(MAX_AGENTS, len(agents))} at once "
            f"({agents[0].model}, ≤ {agents[0].minutes:.0f} min each)")
    last_line, last_t, said = "", 0.0, set()
    try:
        while True:
            done = [f.done() for f in futs]
            frac = sum(a.share() for a in agents) / len(agents)
            job.progress(p0 + (p1 - p0) * frac)
            for a, d in zip(agents, done):
                if d and a.name not in said:
                    said.add(a.name)
                    if a.state == "done":                       # resume skips it even if a later one is stopped
                        _done_mark(job, a.name).write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
                    job.log(f"{a.label}: " + ("done" if a.state == "done" else f"no result ({a.error or 'empty'})")
                            + f" · {a.tools} tool calls · ≈ ${a.usd:.2f}")
                    _record(job, agents)
            if all(done):
                break
            live = [a for a in agents if a.state == "running" and a.line]
            if live and time.time() - last_t >= 3:
                a = max(live, key=lambda x: x.tools)
                line = f"{a.label} · {a.line}"
                if line != last_line:
                    job.update(line=line)
                    last_line, last_t = line, time.time()
            time.sleep(1.0)
        for a, f in zip(agents, futs):
            exc = f.exception()
            if isinstance(exc, Stopped):
                raise exc
            if exc is not None:                                 # a bug in the runner, not the session: say so
                a.state, a.error = "failed", f"{type(exc).__name__}: {str(exc)[:160]}"
                job.log(f"{a.label}: the session runner crashed — {a.error}")
    except BaseException:
        stop.set()
        stop_children()
        for a in agents:
            if a.state in ("waiting", "running"):
                a.state = "stopped"
        raise
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
        _record(job, agents)
    return [a for a in agents if a.state == "done"]


# ── STYLE_SPEC.json: the machine contract between brain and build (SPEC.md) ────────────────────────────────────────
HEX = r"^#[0-9A-Fa-f]{6}$"
CAPTION_MODES = ("none", "still", "karaoke", "pop", "cluster", "typewriter", "shout", "comic", "pill", "stack")
_S, _N, _B = {"type": "string"}, {"type": "number"}, {"type": "boolean"}
_SL = {"type": "array", "items": _S}


def _obj(props: dict, req=None, **kw) -> dict:
    return {"type": "object", "properties": props, "required": list(req if req is not None else props), **kw}


SCHEMA = _obj({
    "name": _S, "one_line": _S, "shape": {"type": "string", "enum": list(SHAPES)}, "shape_evidence": _S,
    "palette": {"type": "object", "minProperties": 3, "additionalProperties": {"type": "string", "pattern": HEX}},
    "fonts": {"type": "array", "minItems": 1, "items": _obj({"role": _S, "look": _S, "bundled_face": _S})},
    "captions": _obj({"mode": {"type": "string", "enum": list(CAPTION_MODES)},
                      "position": {"type": "string", "enum": ["bottom", "lower_third", "center", "top"]},
                      "size": _N, "colours": {"type": "object"}, "per_word": _B}),
    "grade": _obj({"look": _S}, ["look"]),
    "frame": {"type": "object"},
    "transitions": {"type": "array", "items": _obj({"name": _S, "when": _S, "dur": _N, "ease": _S})},
    "camera": _obj({"idle": _S, "moves": {"type": "array"}}, ["idle"]),
    "graphics": {"type": "array", "minItems": 4, "items": _obj({
        "type": {"type": "string", "pattern": r"^[a-z][a-z0-9_]{1,39}$"}, "name": _S, "look": _S, "motion": _S,
        "timing": _S, "when_used": _S, "priority": {"type": "string", "enum": ["A", "B", "C"]},
        "refs": {"type": "array", "items": _N}}, ["type", "look", "motion", "timing", "when_used", "priority"])},
    "text_treatments": {"type": "array", "items": _obj({"name": _S, "look": _S}, ["name", "look"])},
    "footage": _obj({"share": _N, "sources": _SL, "treatment": _S}),
    "maps": _obj({"use": {"type": "string", "enum": ["none", "occasional", "core"]},
                  "engine": {"type": "string", "enum": ["terra", "meridian", "maps"]}, "palette": {"type": "object"}},
                 ["use", "engine"]),
    "pacing": _obj({"wpm": _N, "cuts_per_min": _N, "events_per_10s": _N, "hook_s": _N, "longest_hold_s": _N}),
    "sound": _obj({"music_moods": _SL, "sfx_kit": {"type": "array", "items": _obj({"name": _S, "when": _S})},
                   "mix": _obj({"voice_lufs": _N, "bed_lu_under": _N})}),
    "voice": _obj({"character": _S, "gender": {"type": "string", "enum": ["male", "female", "any"]},
                   "pace": {"type": "string", "enum": ["slow", "measured", "brisk", "fast"]}}),
    "script": _obj({"structure": _S, "hook_shape": _S, "sentence_rules": _SL, "chapter_shape": _S, "ending": _S}),
    "avoid": _SL, "fidelity_notes": _SL,
}, ["name", "one_line", "shape", "palette", "fonts", "captions", "grade", "frame", "transitions", "camera", "graphics",
    "text_treatments", "footage", "maps", "pacing", "sound", "voice", "script", "avoid", "fidelity_notes"])

_TYPES = {"string": str, "number": (int, float), "boolean": bool, "object": dict, "array": list}


def _check(v, sch: dict, path: str, errs: list) -> None:
    t = sch.get("type")
    if t:
        ok = isinstance(v, _TYPES[t]) and not (t == "number" and isinstance(v, bool))
        if not ok:
            errs.append(f"{path}: should be {t}, is {type(v).__name__}")
            return
    if "enum" in sch and v not in sch["enum"]:
        errs.append(f"{path}: {v!r} is not one of {sch['enum']}")
    if "pattern" in sch and isinstance(v, str) and not re.match(sch["pattern"], v):
        errs.append(f"{path}: {v!r} does not match {sch['pattern']}")
    if isinstance(v, dict):
        for k in sch.get("required", []):
            if k not in v:
                errs.append(f"{path}.{k}: missing")
        for k, s in (sch.get("properties") or {}).items():
            if k in v:
                _check(v[k], s, f"{path}.{k}", errs)
        if isinstance(sch.get("additionalProperties"), dict):
            for k, x in v.items():
                _check(x, sch["additionalProperties"], f"{path}.{k}", errs)
        if len(v) < sch.get("minProperties", 0):
            errs.append(f"{path}: needs at least {sch['minProperties']} entries")
    if isinstance(v, list):
        if len(v) < sch.get("minItems", 0):
            errs.append(f"{path}: needs at least {sch['minItems']} items")
        if isinstance(sch.get("items"), dict):
            for i, x in enumerate(v[:60]):
                _check(x, sch["items"], f"{path}[{i}]", errs)


def validate(spec) -> list:
    """[] when the spec keeps the contract, else plain error lines (path: what is wrong)."""
    errs: list = []
    if not isinstance(spec, dict):
        return ["the spec is not a JSON object"]
    _check(spec, SCHEMA, "spec", errs)
    g = spec.get("graphics") if isinstance(spec.get("graphics"), list) else []
    if g and sum(1 for x in g if isinstance(x, dict) and x.get("priority") == "A") < 2:
        errs.append("spec.graphics: at least 2 devices must be priority A (the signatures)")
    return errs


def _num(v, default=None):
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return v
    m = re.search(r"-?\d+(?:\.\d+)?", str(v or ""))
    return float(m.group(0)) if m else default


def _hex(v) -> str:
    m = re.search(r"#?\b([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})\b", str(v or ""))
    if not m:
        return ""
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h.upper()


def _snake(v, n: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(v or "").lower()).strip("_")
    s = re.sub(r"^[^a-z]+", "", s)[:n].strip("_")
    return s or "device"


def _strs(v) -> list:
    if isinstance(v, str):
        return [v] if v.strip() else []
    return [str(x) if not isinstance(x, (dict, list)) else json.dumps(x, ensure_ascii=False) for x in (v or [])
            if x not in (None, "")] if isinstance(v, list) else []


def _str(v) -> str:
    if isinstance(v, str):
        return v
    if v is None:
        return ""
    return "; ".join(_strs(v)) if isinstance(v, list) else json.dumps(v, ensure_ascii=False)


def font_files() -> dict:
    """{family: [file stems]} of Frontier's bundled faces (reflearn's list)."""
    out = {}
    for fam, files in re.findall(r"(?:^|; )([^;(]+?) \(([^)]*)\)", fonts_line()):
        out[fam.strip()] = [Path(f.strip()).stem for f in files.split(",") if f.strip()]
    return out or {"Montserrat": ["Montserrat-Black"], "Inter": ["Inter-Bold"]}


def bundled_families() -> list:
    return list(font_files())


_WEIGHTS = ("extrabold", "semibold", "black", "bold", "medium", "light", "book", "italic")


def _face(v: str, look: str = "") -> str:
    """The bundled face a spec font means: "Family" or "Family Weight" when that weight's file is bundled (build's
    face() reads both)."""
    files = font_files()
    s = re.sub(r"[-_]", " ", str(v or "").lower()).strip()
    fam = next((f for f in files if f.lower() == s), "") or next(
        (f for f in sorted(files, key=len, reverse=True) if s and f.lower() in s), "")
    if fam:
        blob = s + " " + str(look or "").lower().replace("-", "")
        for w in _WEIGHTS:
            if w in blob.replace(" ", ""):
                st = next((x for x in files[fam] if x.lower().replace("-", "").endswith(w)), "")
                if st:
                    return st.replace("-", " ")
        return fam
    low = (s + " " + str(look).lower())
    for keys, f in ((("serif", "garamond", "times", "didone", "editorial"), "EB Garamond"),
                    (("condensed", "compressed", "narrow", "impact", "bebas"), "Bebas Neue"),
                    (("mono", "typewriter", "courier", "code"), "Courier Prime"),
                    (("hand", "script", "marker", "brush"), "Caveat"), (("slab",), "Roboto Slab"),
                    (("rounded", "poppins"), "Poppins"), (("geometric",), "Montserrat")):
        if any(k in low for k in keys) and f in files:
            return f
    return "Montserrat" if "Montserrat" in files else next(iter(files))


def _enum(v, allowed: tuple, syn: dict, default: str) -> str:
    s = str(v or "").strip().lower().replace("-", "_").replace(" ", "_")
    s = syn.get(s, s)
    if s in allowed:
        return s
    return next((a for a in allowed if a in s), default)


# the channel's own mark is identity, never technique (SPEC.md rules) — the B1M run listed its wordmark as A device #1
_MARK = re.compile(r"water ?mark|word ?mark|logo ?bug|channel (?:bug|logo|mark|brand(?:ing)?|name|ident)|"
                   r"station (?:bug|ident)|(?:persistent|corner|own|channel|brand) logo|end ?card brand", re.I)
_MARK_CTX = re.compile(r"persistent|whole video|entire video|every (?:shot|frame|scene)|throughout|corner|\bown\b|"
                       r"always[ -]on|at all times|channel's|water ?mark", re.I)   # a logo ON footage is not a mark
MARK_AVOID = "never the reference channel's own watermark, wordmark or logo (identity, not technique)"


def identity_mark(g) -> bool:
    """Is this device (graphics / text_treatments entry, or a library header line) the channel's own watermark,
    wordmark or logo bug? A logo device counts only when its look says it is the persistent / channel's own one."""
    if isinstance(g, str):
        head, body = re.sub(r"[_\-`]+", " ", g), ""
    elif isinstance(g, dict):
        head = re.sub(r"[_\-]+", " ", " ".join(str(g.get(k) or "") for k in ("type", "id", "name")))
        body = " ".join(str(g.get(k) or "") for k in ("look", "when_used", "when", "motion", "timing"))
    else:
        return False
    return bool(_MARK.search(head) or (re.search(r"\blogo\b", head, re.I) and _MARK_CTX.search(body)))


def drop_marks(spec: dict) -> list:
    """Takes identity devices out of graphics / text_treatments (in place) -> their ids; avoid + fidelity_notes say so."""
    out = []
    for key in ("graphics", "text_treatments"):
        rows = spec.get(key)
        if isinstance(rows, list):
            keep = [g for g in rows if not identity_mark(g)]
            out += [str(g.get("type") or g.get("name") or "device") for g in rows if identity_mark(g)]
            spec[key] = keep
    if out:
        av = spec["avoid"] = _strs(spec.get("avoid"))
        if not any(re.search(r"water ?mark|word ?mark|\blogo\b", a, re.I) for a in av):
            av.append(MARK_AVOID)
        fn = spec["fidelity_notes"] = _strs(spec.get("fidelity_notes"))
        line = "left out " + ", ".join(f"`{x}`" for x in out) + " — the channel's own mark (identity, not technique)"
        if line not in fn:
            fn.append(line)
    return out


def normalise(spec: dict, job: Job = None) -> dict:
    """Types, cases, hex and enums made to fit SCHEMA without changing what the spec says; the channel's name and its
    own mark (watermark / wordmark / logo bug) out."""
    s = dict(spec or {})
    for k in ("name", "one_line", "shape_evidence"):
        s[k] = _str(s.get(k)).strip()
    s["shape"] = _enum(s.get("shape"), SHAPES, {"footage": "footage_kit", "map": "map_world", "maps": "map_world",
                                                "animation": "illustration", "talking_head": "presenter"}, "footage_kit")
    pal = s.get("palette") if isinstance(s.get("palette"), dict) else {}
    s["palette"] = {_snake(k, 24): _hex(v) for k, v in pal.items() if _hex(v)}
    fonts = []
    for f in s.get("fonts") or []:
        if isinstance(f, dict):
            fonts.append({"role": _str(f.get("role") or "label"), "look": _str(f.get("look")),
                          "bundled_face": _face(f.get("bundled_face") or f.get("font"), _str(f.get("look")))})
    s["fonts"] = fonts
    cap = s.get("captions") if isinstance(s.get("captions"), dict) else {}
    pw = cap.get("per_word", cap.get("per-word", False))
    cap.update(mode=_enum(cap.get("mode"), CAPTION_MODES, {"off": "none", "no": "none", "subtitles": "still",
                                                          "word": "karaoke", "highlight": "karaoke"}, "still"),
               position=_enum(cap.get("position"), ("bottom", "lower_third", "center", "top"),
                              {"centre": "center", "middle": "center", "lower": "lower_third"}, "bottom"),
               size=_num(cap.get("size"), 46), per_word=bool(pw) if not isinstance(pw, str) else pw.lower() in
               ("true", "yes", "1"))
    cap["per-word"] = cap["per_word"]                          # SPEC.md spells it per-word
    cap["colours"] = {k: _hex(v) or _str(v) for k, v in (cap.get("colours") or {}).items()} \
        if isinstance(cap.get("colours"), dict) else {"fill": _hex(cap.get("colours")) or "#FFFFFF"}
    s["captions"] = cap
    for k in ("grade", "frame", "camera", "footage", "maps", "pacing", "sound", "voice", "script"):
        if not isinstance(s.get(k), dict):
            s[k] = {"look": _str(s.get(k))} if k == "grade" and s.get(k) else {}
    s["grade"]["look"] = _str(s["grade"].get("look"))
    s["camera"]["idle"] = _str(s["camera"].get("idle"))
    s["camera"]["moves"] = [m for m in (s["camera"].get("moves") or []) if isinstance(m, dict)]
    s["transitions"] = [{**t, "name": _snake(t.get("name")), "when": _str(t.get("when")),
                         "dur": _num(t.get("dur"), 0.5), "ease": _str(t.get("ease") or "inOutCubic")}
                        for t in (s.get("transitions") or []) if isinstance(t, dict)]
    seen, gfx = set(), []
    for g in s.get("graphics") or []:
        if not isinstance(g, dict):
            continue
        t, k = _snake(g.get("type") or g.get("id") or g.get("name"), 36), 1
        while t in seen:
            k += 1
            t = f"{_snake(g.get('type') or g.get('id') or g.get('name'), 36)}_{k}"
        seen.add(t)
        pr = str(g.get("priority") or "B").strip().upper()[:1]
        gfx.append({**g, "type": t, "name": _str(g.get("name") or t.replace("_", " ")),
                    **{k: _str(g.get(k)) for k in ("look", "motion", "timing", "when_used")},
                    "priority": pr if pr in "ABC" else "B",
                    "refs": [x for x in (_num(r) for r in (g.get("refs") or [])) if x is not None][:6]})
    s["graphics"] = sorted(gfx, key=lambda g: "ABC".index(g["priority"]))
    s["text_treatments"] = [{**t, "name": _snake(t.get("name")), "look": _str(t.get("look"))}
                            for t in (s.get("text_treatments") or []) if isinstance(t, dict)]
    ft = s["footage"]
    ft.update(share=max(0.0, min(1.0, _num(ft.get("share"), 0.0))), sources=_strs(ft.get("sources")),
              treatment=_str(ft.get("treatment")))
    mp = s["maps"]
    mp["use"] = _enum(mp.get("use"), ("none", "occasional", "core"), {"always": "core", "some": "occasional",
                                                                       "rare": "occasional", "no": "none"},
                      "core" if s["shape"] == "map_world" else "none")
    mp["engine"] = _enum(mp.get("engine"), ("terra", "meridian", "maps"), {}, "terra" if s["shape"] == "map_world"
                         else "maps")
    sh = _num(mp.get("share"))
    mp["share"] = round(max(0.0, min(1.0, sh / 100 if sh and sh > 1 else sh)), 2) if sh is not None else \
        (0.9 if s["shape"] == "map_world" else 0.0)
    if isinstance(mp.get("palette"), dict):
        mp["palette"] = {_snake(k, 24): _hex(v) for k, v in mp["palette"].items() if _hex(v)}
    pc, notes = s["pacing"], _strs(s.get("fidelity_notes"))
    for k, dflt in (("wpm", 150), ("cuts_per_min", 6), ("events_per_10s", 4), ("hook_s", 30), ("longest_hold_s", 6)):
        if _num(pc.get(k)) is None:
            notes.append(f"pacing.{k} was not given — a default of {dflt} stands in")
        pc[k] = _num(pc.get(k), dflt)
    s["fidelity_notes"] = notes
    so = s["sound"]
    so["music_moods"] = _strs(so.get("music_moods"))
    so["sfx_kit"] = [{"name": _str(x.get("name")), "when": _str(x.get("when"))} if isinstance(x, dict)
                     else {"name": _str(x), "when": ""} for x in (so.get("sfx_kit") or [])]
    mix = so.get("mix") if isinstance(so.get("mix"), dict) else {}
    so["mix"] = {**mix, "voice_lufs": _num(mix.get("voice_lufs"), -16), "bed_lu_under": _num(mix.get("bed_lu_under"), 18)}
    vo = s["voice"]
    vo.update(character=_str(vo.get("character")), gender=_enum(vo.get("gender"), ("male", "female", "any"),
                                                               {"m": "male", "f": "female"}, "any"),
              pace=_enum(vo.get("pace"), ("slow", "measured", "brisk", "fast"), {"medium": "measured"}, "measured"))
    sc = s["script"]
    sc.update({k: _str(sc.get(k)) for k in ("structure", "hook_shape", "chapter_shape", "ending")},
              sentence_rules=_strs(sc.get("sentence_rules")))
    s["avoid"] = _strs(s.get("avoid"))
    drop_marks(s)
    if job is not None:
        s = _strip_all(json.loads(scrub(json.dumps(s, ensure_ascii=False), job)), job)
    return s


def _path(d, path: tuple):
    """d[path[0]][path[1]]… (ints index lists) as a number, or None."""
    for k in path:
        if isinstance(k, int) and isinstance(d, list) and len(d) > k:
            d = d[k]
        elif isinstance(d, dict) and k in d:
            d = d[k]
        else:
            return None
    return float(d) if isinstance(d, (int, float)) and not isinstance(d, bool) else None


# where measure.py puts each pacing number (its own layout first, flat keys as a fallback)
MEASURED = {"wpm": (("words", "wpm"), ("wpm",)), "cuts_per_min": (("cuts", "per_min"), ("cuts_per_min",)),
            "events_per_10s": (("events", "per_10s"), ("events_per_10s",)),
            "longest_hold_s": (("cuts", "longest", 0, "len_s"), ("longest_hold_s",))}


def measured_pacing(spec: dict, job: Job) -> dict:
    """Pacing numbers measure.py measured beat the model's reading of a contact sheet."""
    m = _read(job.dir / "measure.json")
    pc = spec.setdefault("pacing", {})
    took = []
    for k, paths in MEASURED.items():
        v = next((x for x in (_path(m, p) for p in paths) if x is not None), None)
        if v is not None and v > 0:
            pc[k] = round(v, 2)
            took.append(k)
    if took:
        spec["fidelity_notes"] = [n for n in spec.get("fidelity_notes") or [] if not any(
            n.startswith(f"pacing.{k} ") for k in took)]
        spec.setdefault("measured", {})["pacing"] = took
    return spec


def measured_presenter(job: Job) -> dict:
    """measure.json's presenter check; a study measured before the check existed gets it now (and keeps it)."""
    p = job.dir / "measure.json"
    m = _read(p)
    pr = m.get("presenter") if isinstance(m.get("presenter"), dict) else None
    if pr is None and m and not m.get("remote"):
        try:
            from . import measure as _meas
            pr = _meas.presenter_track(job)
            m["presenter"] = pr
            line = _meas.presenter_line(pr)
            if line and line not in str(m.get("summary") or ""):
                m["summary"] = (str(m.get("summary") or "") + "\n" + line).strip()
            write_json(p, m)
        except Exception as e:                                 # noqa: BLE001 - the check never stops a copy
            job.log(f"presenter check skipped ({type(e).__name__}: {str(e)[:120]})")
            pr = {}
    return pr or {}


def apply_presenter(spec: dict, job: Job) -> dict:
    """A measured presenter beats the model's reading of the sheets: shape = presenter, with the reference's own
    share of screen time, appearance length and layouts (build_style turns them into look.avatar). Only upgrades —
    a presenter the measurement missed (remote mode, no face models) stays the model's call."""
    pr = measured_presenter(job)
    if not pr.get("checked"):
        return spec
    spec.setdefault("measured", {})["presenter"] = {k: pr.get(k) for k in (
        "presenter", "share", "frontal_share", "window_s", "per_min", "appearances", "layouts")}
    if not pr.get("presenter"):
        return spec
    was = spec.get("shape")
    spec["shape"] = "presenter"
    ev = (f"measured: one recurring face talks to camera in {int(pr.get('share', 0) * 100)} % of the frames "
          f"(median appearance {pr.get('window_s')} s)")
    if ev not in str(spec.get("shape_evidence") or ""):
        spec["shape_evidence"] = (ev + ("; " + str(spec.get("shape_evidence")) if spec.get("shape_evidence") else ""))[:600]
    lays = [k for k, v in (pr.get("layouts") or {}).items() if (v or 0) >= 0.1] or ["full"]
    spec["presenter"] = {"share": pr.get("share"), "per_min": pr.get("per_min"), "window_s": pr.get("window_s"),
                         "layouts": lays, "appearances": pr.get("appearances")}
    if was and was != "presenter":
        note = f"shape set to presenter by measurement (the sheets read {was}): an AI avatar style"
        fn = spec.setdefault("fidelity_notes", [])
        if note not in fn:
            fn.insert(0, note)
        job.log(note)
    return spec


def _ask_text(prompt: str, max_tokens: int = 12000, job: Job = None) -> str:
    mv = _mv()
    if not mv:
        return ""
    try:
        return _guarded(job, mv.claude, prompt, getattr(mv, "SCRIPT_MODEL", "claude-sonnet-5"),
                        max_tokens=max_tokens) or ""
    except _PASS:
        raise
    except BaseException as e:                                  # noqa: BLE001 - claude() exits when every provider fails
        print(f"brain: text call failed ({type(e).__name__}: {str(e)[:120]})", file=sys.stderr)
        return ""


def repair(spec: dict, errors: list, job: Job) -> dict:
    """One text call that makes the spec keep the contract (same content, fixed shape)."""
    t0 = time.time()
    prompt = ("The JSON below is a STYLE_SPEC for Frontier's style copier but it breaks the contract. Fix ONLY what the "
              "errors name (fill a missing field from what the rest of the JSON and the notes say; never invent a "
              "channel name). Keep every other value as it is.\n\nERRORS:\n- " + "\n- ".join(errors[:40]) +
              "\n\nTHE CONTRACT:\n" + brief("SPEC_SHAPE.md") + "\n\nTHE JSON:\n" +
              json.dumps(spec, ensure_ascii=False)[:60000] + "\n\nReturn the corrected JSON object only.")
    out = _ask_text(prompt, 16000, job)
    _record_call(job, "repair", "sonnet", len(prompt), len(out), 0, t0)
    fixed = _json_obj(out)
    return fixed if fixed.get("graphics") else spec


def finish_spec(job: Job, spec: dict, note: str = "") -> dict:
    """normalise -> validate -> (one repair call) -> write learned/STYLE_SPEC.json. Never raises for a schema detail;
    raises only when there is no usable spec at all (no graphics)."""
    spec = apply_presenter(measured_pacing(normalise(spec, job), job), job)
    errs = validate(spec)
    if errs:
        job.log(f"Style spec: {len(errs)} problem(s) — asking Claude to repair it")
        spec = apply_presenter(measured_pacing(normalise(repair(spec, errs, job), job), job), job)
        errs = validate(spec)
    if errs:
        spec.setdefault("fidelity_notes", []).append("schema left unrepaired: " + "; ".join(errs[:8]))
    if not spec.get("graphics"):
        raise RuntimeError("Claude could not describe this video's graphics. Press Resume to try the analysis again.")
    user = str(job.read().get("name") or "").strip()
    if user and user != spec.get("name"):
        spec["learned_name"], spec["name"] = spec.get("name") or "", user
    src, data = job.source(), job.read()
    spec["copied"] = {"source": src.get("kind") or "", "url": src.get("reference") or src.get("url") or "",
                      "depth": job.depth, "job": job.id, "created": round(time.time(), 1),
                      "schema_errors": len(errs)}
    asked, why = data.get("depth_asked"), (data.get("brain") or {}).get("fallback")
    if asked and asked != job.depth:                           # the honest depth (see _fall_back)
        spec["copied"].update(depth_asked=asked, fallback=str(why or ""))
        line = f"Quick study instead of {DEPTH_LABEL.get(asked, asked)}: {why or 'the deeper study could not run'}"
        if line not in spec.get("fidelity_notes", []):
            spec.setdefault("fidelity_notes", []).insert(0, line)
    if note:
        spec["copied"]["note"] = note
    write_json(job.learned / "STYLE_SPEC.json", spec)
    return spec


def library_md(spec: dict) -> str:
    """DEVICE_LIBRARY.md written from the spec (quick depth, or when the synth agent did not write one)."""
    L = [f"# {spec.get('name')} — DEVICE LIBRARY", "", "A = signature (must be in the kit and the sample), B = used "
         "regularly, C = rare. Times = seconds of the reference. Sizes px at 1920x1080, motion in frames at 30 fps.", ""]
    n = 0
    for sec, rows in (("§G GRAPHICS", spec.get("graphics") or []), ("§X TEXT", spec.get("text_treatments") or []),
                      ("§T TRANSITIONS", spec.get("transitions") or []),
                      ("§C CAMERA", (spec.get("camera") or {}).get("moves") or [])):
        if not rows:
            continue
        L += [f"## {sec}", ""]
        for g in rows:
            n += 1
            gid = g.get("type") or g.get("name") or "device"
            L.append(f"### {n:02d} `{gid}` — {g.get('name') or gid} [{g.get('priority') or 'B'}]")
            for k in ("when_used", "when", "look", "motion", "timing", "dur", "ease", "max_words"):
                if g.get(k) not in (None, ""):
                    L.append(f"- {k.replace('_', ' ')}: {g[k]}")
            if g.get("refs"):
                L.append("- reference times: " + ", ".join(f"{float(t):.1f} s" for t in g["refs"]))
            L.append("")
    a = [g.get("type") for g in spec.get("graphics") or [] if g.get("priority") == "A"]
    L += ["## §S A-list", "", ", ".join(f"`{x}`" for x in a) or "(none)", ""]
    return "\n".join(L)


def bible_md(spec: dict, job: Job) -> str:
    """A short STYLE_BIBLE.md from the spec alone (when no model wrote one)."""
    src = job.source()
    L = [f"# {spec.get('name')} — STYLE BIBLE ({job.depth} copy)", "",
         f"Copied from {src.get('reference') or src.get('url') or 'an uploaded video'} — technique only.", "",
         "## 0. Concept", spec.get("one_line") or "", "", f"Shape: **{spec.get('shape')}** — {spec.get('shape_evidence')}",
         "", "## 1. Palette + grade", ", ".join(f"{k} `{v}`" for k, v in (spec.get("palette") or {}).items()), ""]
    L += [f"- {k}: {v}" for k, v in (spec.get("grade") or {}).items()]
    L += ["", "## 2. Type + captions"] + [f"- {f.get('role')}: {f.get('bundled_face')} — {f.get('look')}"
                                          for f in spec.get("fonts") or []]
    L += [f"- captions: {json.dumps(spec.get('captions'), ensure_ascii=False)}", "", "## 3. Camera + transitions",
          f"- idle: {(spec.get('camera') or {}).get('idle')}"]
    L += [f"- {t.get('name')}: {t.get('when')} ({t.get('dur')} s, {t.get('ease')})" for t in spec.get("transitions") or []]
    L += ["", "## 4. Graphics (see DEVICE_LIBRARY.md)"] + [
        f"- [{g.get('priority')}] `{g.get('type')}` — {g.get('when_used')}" for g in spec.get("graphics") or []]
    L += ["", "## 5. Pacing + sound", f"- pacing: {json.dumps(spec.get('pacing'), ensure_ascii=False)}",
          f"- sound: {json.dumps(spec.get('sound'), ensure_ascii=False)}",
          f"- voice: {json.dumps(spec.get('voice'), ensure_ascii=False)}", "", "## 6. Script shape"]
    L += [f"- {k}: {v}" for k, v in (spec.get("script") or {}).items()]
    L += ["", "## 7. Avoid"] + [f"- {a}" for a in spec.get("avoid") or []]
    L += ["", "## 8. Fidelity notes"] + [f"- {a}" for a in spec.get("fidelity_notes") or []]
    return "\n".join(str(x) for x in L) + "\n"


# ── contact sheets for the quick passes ────────────────────────────────────────────────────────────────────────────
def _have_tools() -> bool:
    return (HERE / "tools.py").exists() or (HERE / "tools" / "__init__.py").exists()


def _pil_sheet(job: Job, a: float, b: float, step: float, out: Path, src: str = "f2", cols: int = 4,
               w: int = 480) -> Path:
    """A timestamped sheet from frames/<src>/f_%05d.jpg (frame k at t = (k-1)/fps) — the fallback when the tools
    module cannot make one."""
    from PIL import Image, ImageDraw, ImageFont
    fps = 5 if src == "f5" else 2
    ims, t = [], a
    while t <= b + 1e-6 and len(ims) < 48:
        p = job.dir / "frames" / src / f"f_{int(round(t * fps)) + 1:05d}.jpg"
        if p.exists():
            im = Image.open(p).convert("RGB")
            im = im.resize((w, int(im.height * w / im.width)))
            d = ImageDraw.Draw(im)
            try:
                f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 18)
            except OSError:
                f = ImageFont.load_default()
            d.rectangle([0, 0, 92, 24], fill=(0, 0, 0))
            d.text((4, 2), f"{t:7.2f}s", fill=(255, 255, 0), font=f)
            ims.append(im)
        t += step
    if not ims:
        raise FileNotFoundError(f"no frames in frames/{src} for {a:.1f}-{b:.1f} s")
    rows = (len(ims) + cols - 1) // cols
    cw, ch = ims[0].size
    sheet = Image.new("RGB", (cols * (cw + 4) + 4, rows * (ch + 4) + 4), (20, 20, 20))
    for i, im in enumerate(ims):
        sheet.paste(im, (4 + (i % cols) * (cw + 4), 4 + (i // cols) * (ch + 4)))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=85)
    return out


def make_sheet(job: Job, a: float, b: float, step: float, out: Path, src: str = "f2", cols: int = 4,
               w: int = 480) -> Path:
    """`python -m stylecopy.tools sheet` (it makes missing frames on demand), else the PIL fallback; None on failure."""
    if out.exists():
        return out
    if _have_tools():
        try:
            subprocess.run([sys.executable, "-m", "stylecopy.tools", "sheet", str(job.dir), f"{a:.2f}", f"{b:.2f}",
                            f"{step:.2f}", str(out), "--src", src, "--cols", str(cols), "--w", str(w)],
                           cwd=str(FRONTIER), capture_output=True,
                           timeout=180, env={**os.environ, "PYTHONPATH": str(FRONTIER)})
            if out.exists():
                return out
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        return _pil_sheet(job, a, b, step, out, src, cols, w)
    except _PASS:
        raise
    except Exception:                                           # noqa: BLE001
        return None


def _spread(items: list, n: int) -> list:
    if len(items) <= n:
        return list(items)
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)] if n > 1 else items[:1]


def overview_sheets(job: Job, n: int = 6) -> list:
    """The measuring step's overview + shot sheets (or our own over the windows), at most n."""
    d = job.dir / "sheets"
    files = sorted(list(d.glob("*.jpg")) + list(d.glob("*.png"))) if d.is_dir() else []
    files = [p for p in files if not p.name.startswith("brain_")]
    ov = [p for p in files if p.name.startswith(("ov", "overview"))]
    shots = [p for p in files if "shot" in p.name]
    rest = [p for p in files if p not in ov and p not in shots]
    if remote(job):
        rest += sorted((job.dir / "ref" / "ref_frames").glob("*.jpg"))[:4] if (job.dir / "ref" / "ref_frames").is_dir() else []
    pick = _spread(ov, max(2, n - 2)) + _spread(shots, max(0, n - min(len(ov), max(2, n - 2))))
    pick += [p for p in rest if p not in pick][: max(0, n - len(pick))]
    if len(pick) >= 2 or remote(job):
        return pick[:n]
    own = []                                                    # nothing usable: our own, one frame every ~4 s
    for wi, (a, b) in enumerate(windows(job)):
        span, k = b - a, max(1, round((b - a) / 160))
        for i in range(k):
            s0, s1 = a + span * i / k, a + span * (i + 1) / k
            p = make_sheet(job, s0, s1, max(0.5, (s1 - s0) / 40), job.dir / "sheets" / f"brain_ov_{wi}_{i}.jpg")
            if p:
                own.append(p)
    return _spread(own, n)


def closeup_sheets(job: Job, spec: dict, n: int = 8) -> list:
    """5-fps sheets (0.2 s per cell) around the devices pass 1 cited (A first) and a few transitions."""
    if remote(job) or not job.ref_video().exists() and not _frame_count(job, "f5"):
        return []
    times = []
    for g in (spec.get("graphics") or []) + (spec.get("transitions") or []):
        for t in (g.get("refs") or [])[:1] if isinstance(g, dict) else []:
            t = _num(t)
            if t is not None:
                times.append(float(t))
    try:
        cuts = [float(x) for x in _text(job.dir / "ref" / "cuts.txt").split() if re.match(r"^\d+(\.\d+)?$", x)]
    except ValueError:
        cuts = []
    times += _spread(cuts, 2)
    wins, out = windows(job), []
    total = sum(y - x for x, y in wins)
    probes = [wins[0][0] + total * f for f in (0.31, 0.57, 0.83)] if len(wins) == 1 else []
    times = times[: max(1, n - len(probes))] + probes          # blind probes: what pass 1 never named
    for t in times:
        if len(out) >= n:
            break
        if any(abs(t - u) < 3.0 for u in out) or not any(a <= t <= b for a, b in wins):
            continue
        out.append(t)
    sheets = []
    for i, t in enumerate(out):
        a = max(0.0, round((t - 0.8) * 5) / 5)
        p = make_sheet(job, a, a + 2.2, 0.2, job.dir / "sheets" / f"brain_close_{i:02d}_{a:.1f}.jpg", "f5", 3, 640)
        if p:
            sheets.append(p)
    return sheets


def _see(job: Job, name: str, prompt: str, images: list, max_tokens: int) -> str:
    mv = _mv()
    if not mv:
        raise RuntimeError("Frontier's Claude connection could not load — open Models & Keys, then press Resume.")
    t0 = time.time()
    try:
        out = _guarded(job, mv.claude_vision, prompt, [str(p) for p in images], max_tokens=max_tokens) or ""
    except _PASS:                                               # a Stop is never "the vision call failed" + a retry
        raise
    except BaseException as e:                                  # noqa: BLE001 - SystemExit when every provider fails
        job.log(f"{name}: the vision call failed — {type(e).__name__}: {str(e)[:140]}")
        out = ""
    model = getattr(mv, "CC_MODEL", "sonnet") if str(getattr(mv, "CLAUDE_PROVIDER", "")) == "claudecode" \
        else getattr(mv, "SCRIPT_MODEL", "")
    _record_call(job, name, model, len(prompt), len(out), len(images), t0)
    return out


def _quick_prompt(job: Job, sheets_note: str, task: str, ret: str, measure_chars: int = 5000) -> str:
    c = ctx(job, measure_chars)
    return fill(brief("QUICK.md"), **{**c, "SHEETS_NOTE": sheets_note, "TASK": task, "RETURN": ret,
                                      "TRANSCRIPT": transcript(job, 2600)})


def quick_pass1(job: Job) -> dict:
    """One vision call over the overview sheets -> learned/quick/pass1.json (the orientation for every depth)."""
    out = job.learned / "quick" / "pass1.json"
    if _read(out).get("graphics"):
        return _read(out)
    imgs = overview_sheets(job, 8)
    if not imgs:
        raise RuntimeError("There are no frames of the reference to study — press Resume to measure it again.")
    note = ("Most sheets show one frame every few seconds over the whole video; sheets named *shots* show one frame "
            "per shot (its start time and length burned in).")
    if remote(job):
        note = ("YouTube refused the download, so a video model WATCHED the reference and wrote the edit log in "
                "MEASURED below (every shot and device it saw); the images are YouTube's own frames of the video.")
    prompt = _quick_prompt(job, note, "This is pass 1 of 2: cover the WHOLE video. Give every graphics and transitions "
                           "entry 1-3 `refs` (seconds where it is clearly visible on the sheets) — pass 2 studies "
                           "5-fps close-ups at those times.", "Return ONE JSON object and nothing else, exactly this "
                           "shape:", 9000 if remote(job) else 5000)
    spec = {}
    for attempt in range(2):
        raw = _see(job, f"quick_pass1{'_retry' if attempt else ''}", prompt if not attempt else
                   prompt + "\n\nOnly the JSON object, please.", imgs, 12000)
        spec = _json_obj(raw)
        if spec.get("graphics"):
            break
    if not spec.get("graphics"):
        raise RuntimeError("Claude could not read the contact sheets (no answer with graphics). Press Resume to try again.")
    spec = normalise(spec, job)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json(out, spec)
    return spec


BIBLE_SPLIT = "=== STYLE_BIBLE ==="


def quick_pass2(job: Job, pass1: dict) -> tuple:
    """Close-ups around pass 1's devices: (corrected spec, bible markdown or "")."""
    close = closeup_sheets(job, pass1, 8)
    imgs = close + overview_sheets(job, 2)[: max(0, 10 - len(close))]
    note = ("Sheets named brain_close_* are 5-fps close-ups: consecutive cells are 0.2 s apart (count cells for "
            "durations); the others are overview sheets.") if close else "The sheets are the overview again."
    task = ("This is pass 2 of 2. Pass 1 wrote this spec from overview sheets:\n" +
            json.dumps(pass1, ensure_ascii=False)[:14000] + "\n\nCheck it against the close-ups: correct looks, hex, "
            "sizes, timing and easing; add devices pass 1 missed (always-on layers, small repeated pops, transitions); "
            "drop anything the frames contradict; keep the A-list honest (6-12 signatures).")
    ret = (f"Return the corrected JSON object first (exactly this shape), then a line `{BIBLE_SPLIT}`, then the "
           "STYLE_BIBLE in markdown (700-1400 words): 0 concept (what the whole video IS, visually) · 1 laws (6-10 "
           "non-negotiable rules) · 2 palette + grade + texture · 3 type + captions · 4 camera + transitions · 5 the "
           "graphics system · 6 pacing + sound · 7 script shape as a template for a NEW video. Measured numbers, '~' "
           "on estimates, technique only. The JSON shape:")
    raw = _see(job, "quick_pass2", _quick_prompt(job, note, task, ret, 4000), imgs, 16000)
    head, _, tail = raw.partition(BIBLE_SPLIT)
    spec = _json_obj(head)
    bible = tail.strip()
    if bible.startswith("```"):
        bible = re.sub(r"^```\w*\n?|```\s*$", "", bible).strip()
    return (spec if spec.get("graphics") else pass1), (scrub(bible, job) if len(bible) > 400 else "")


# ── camera motion, measured (ORB similarity fits on the 2-fps frames) ──────────────────────────────────────────────
def camera_track(job: Job, max_pairs: int = 2400) -> dict:
    """Zoom, roll and pan between consecutive 2-fps frames (cv2 ORB + RANSAC similarity), so analysts never have to
    guess a camera roll from a contact sheet (the standard runs said "no roll" where the reference turns 10-25° per
    reposition). -> learned/camera_motion.json {pairs, summary, swings, fast}; {} without cv2 or frames."""
    out_p = job.learned / "camera_motion.json"
    if _read(out_p).get("summary"):
        return _read(out_p)
    try:
        import cv2
        import numpy as np
    except ImportError:
        return {}
    d = job.dir / "frames" / "f2"
    if not d.is_dir():
        return {}
    ks = sorted(int(p.stem[2:]) for p in d.glob("f_*.jpg") if p.stem[2:].isdigit())
    orb, bf = cv2.ORB_create(700), cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    prev, pairs = None, []
    for k in ks[: max_pairs + 1]:
        g = cv2.imread(str(d / f"f_{k:05d}.jpg"), cv2.IMREAD_GRAYSCALE)
        if g is None:
            prev = None
            continue
        kp, des = orb.detectAndCompute(g, None)
        cur = (k, kp, des, g.shape[1])
        if prev and prev[0] == k - 1 and des is not None and prev[2] is not None and len(kp) > 30:
            m = bf.match(prev[2], des)
            if len(m) >= 20:
                a = np.float32([prev[1][x.queryIdx].pt for x in m])
                b = np.float32([kp[x.trainIdx].pt for x in m])
                M, inl = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=3.0)
                n_in = int(inl.sum()) if inl is not None else 0
                if M is not None and n_in >= 20 and n_in / len(m) >= 0.35:
                    s = float(np.hypot(M[0, 0], M[1, 0]))
                    rot = float(np.degrees(np.arctan2(M[1, 0], M[0, 0])))
                    px = 1920.0 / cur[3]
                    pairs.append({"t": round((k - 2) / 2.0, 2), "zoom": round(s, 4), "roll": round(rot, 2),
                                  "pan": round(float(np.hypot(M[0, 2], M[1, 2])) * px, 1), "inl": n_in})
        prev = cur
    if len(pairs) < 10:
        return {}
    roll = np.array([p["roll"] for p in pairs]) * 2.0                    # deg per second
    zoom = (np.array([p["zoom"] for p in pairs]) - 1.0) * 200.0          # % per second
    pan = np.array([p["pan"] for p in pairs]) * 2.0                       # px per second at 1080p
    still = float(np.mean((np.abs(roll) < 0.2) & (np.abs(zoom) < 0.3) & (pan < 4)))
    swings, cur_s = [], None                                              # contiguous turns > 1.5 °/s
    for p, r in zip(pairs, roll):
        if abs(r) > 1.5 and (cur_s is None or (np.sign(r) == np.sign(cur_s["deg"]) and p["t"] - cur_s["end"] <= 0.6)):
            cur_s = cur_s or {"start": p["t"], "deg": 0.0, "end": p["t"]}
            cur_s["deg"] += r / 2.0
            cur_s["end"] = p["t"] + 0.5
        else:
            if cur_s and abs(cur_s["deg"]) >= 4:
                swings.append(cur_s)
            cur_s = {"start": p["t"], "deg": r / 2.0, "end": p["t"] + 0.5} if abs(r) > 1.5 else None
    if cur_s and abs(cur_s["deg"]) >= 4:
        swings.append(cur_s)
    fast = [p["t"] for p, z, q in zip(pairs, zoom, pan) if abs(z) > 30 or q > 900]
    pct = lambda a, q: round(float(np.percentile(np.abs(a), q)), 2)      # noqa: E731
    span = (pairs[-1]["t"] - pairs[0]["t"]) / 60.0 or 1.0
    summ = (f"CAMERA (measured: ORB similarity fits between consecutive 2-fps frames, {len(pairs)} pairs): fully still "
            f"{int(still * 100)} % of the time; roll median {pct(roll, 50)} °/s, p90 {pct(roll, 90)} °/s; zoom median "
            f"{pct(zoom, 50)} %/s, p90 {pct(zoom, 90)} %/s; pan median {pct(pan, 50)} px/s, p90 {pct(pan, 90)} px/s; "
            f"{len(swings)} roll swings ≥ 4° ({round(len(swings) / span, 1)}/min; + = clockwise on screen), e.g. "
            + ", ".join(f"{s['deg']:+.0f}° {s['start']:.1f}-{s['end']:.1f} s" for s in
                        sorted(swings, key=lambda s: -abs(s["deg"]))[:6])
            + f"; {len(fast)} fast moves (> 30 %/s zoom or > 900 px/s pan)" + (
                ", e.g. at " + ", ".join(f"{t:.1f}" for t in fast[:8]) + " s" if fast else "") + ".")
    data = {"summary": summ, "swings": [{**s, "deg": round(s["deg"], 1)} for s in swings], "fast": fast,
            "still_share": round(still, 3), "pairs": pairs}
    write_json(out_p, data)
    return data


# ── the agentic depths ─────────────────────────────────────────────────────────────────────────────────────────────
def plan_segments(job: Job) -> list:
    """[[[a, b], ...], ...]: n equal slices of the ANALYSED time (a slice may join two windows), borders moved to a
    nearby cut (±4 s) so no shot is split."""
    lo, hi, per = PRESETS[job.depth]["segments"]
    wins = windows(job)
    total = sum(b - a for a, b in wins)
    if not total or not hi:
        return []
    n = int(max(lo, min(hi, round(total / per))))
    n = max(1, min(n, int(total // 20)))
    try:
        cuts = sorted(float(x) for x in _text(job.dir / "ref" / "cuts.txt").split() if re.match(r"^\d+(\.\d+)?$", x))
    except ValueError:
        cuts = []

    def at(x: float) -> float:                                 # analysed seconds -> reference time
        for a, b in wins:
            if x <= b - a:
                return a + x
            x -= b - a
        return wins[-1][1]
    marks = [at(total * i / n) for i in range(n + 1)]
    for i in range(1, n):
        near = [c for c in cuts if abs(c - marks[i]) <= 4.0]
        marks[i] = round(min(near, key=lambda c: abs(c - marks[i])) if near else marks[i], 1)
    segs = []
    for i in range(n):
        s0, s1 = marks[i], marks[i + 1]
        pieces = [[round(max(a, s0), 1), round(min(b, s1), 1)] for a, b in wins if min(b, s1) - max(a, s0) > 0.5]
        segs.append(pieces)
    return segs


def _range(pieces: list) -> str:
    return " and ".join(f"{a:g} s to {b:g} s" for a, b in pieces)


def _overview(p1: dict) -> str:
    if not p1:
        return "(no overview)"
    g = "; ".join(f"`{x.get('type')}` {x.get('name')} [{x.get('priority')}]" for x in (p1.get("graphics") or [])[:16])
    t = ", ".join(f"`{x.get('name')}`" for x in (p1.get("transitions") or [])[:8])
    return (f"{p1.get('one_line')} (shape guess: {p1.get('shape')}). A first fast pass over sparse overview sheets "
            f"saw these devices — reuse these ids when you meet the same device, add new ones freely, and correct "
            f"them where your frames disagree (it has never seen motion): {g}. Transitions: {t or 'none listed'}.")


def _done_mark(job: Job, name: str) -> Path:
    return job.dir / "learned" / "agents" / f"{name}.done"


def _fresh(job: Job, agents: list) -> list:
    """Skip the sessions a previous run already finished (resume)."""
    return [a for a in agents if not (_done_mark(job, a.name).exists() and a.produced())]


def _mark(job: Job, agents: list) -> None:
    for a in agents:
        if a.state == "done":
            _done_mark(job, a.name).write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")


def segment_agents(job: Job, p1: dict) -> list:
    segs, c, out = plan_segments(job), ctx(job), []
    for i, pieces in enumerate(segs):
        prompt = fill(brief("SEGMENT.md"), **c, N_SEG=len(segs), SEG=i, RANGE=_range(pieces),
                      OVERVIEW=_overview(p1), MINUTES=int(_minutes(job.depth, "segment")))
        out.append(Agent(job, f"seg{i}", f"Segment {i + 1}/{len(segs)} ({mmss(pieces[0][0])}–{mmss(pieces[-1][1])})",
                         prompt, "segment", job.learned / "segments" / f"seg{i}.md", 2500))
    return out


def specialist_agents(job: Job) -> list:
    c, out = ctx(job), []
    n_seg = len(list((job.learned / "segments").glob("seg*.md")))
    for name in PRESETS[job.depth]["specialists"]:
        focus = fill(_text(BRIEFS / "specialists" / f"{name}.md"), FONTS=c["FONTS"]).strip()
        topic = name.replace("_", " + ").title().replace("Type + Captions", "Typography + captions")
        prompt = fill(brief("SPECIALIST.md"), **c, TOPIC=topic, SLUG=name.lower(), FOCUS=focus, N_SEG=n_seg,
                      MINUTES=int(_minutes(job.depth, "specialist")))
        out.append(Agent(job, f"sp_{name.lower()}", topic, prompt, "specialist",
                         job.learned / "specialists" / f"{name.lower()}.md", 2500))
    return out


DEPTH_LABEL = {"quick": "Quick", "standard": "Standard", "deep": "Deep 1:1"}


def _fall_back(job: Job, why: str) -> None:
    """The study becomes a Quick one — and job.json says so: "depth" turns "quick" (the job tile, the build budgets and
    the style card's "Study" row all read it), "depth_asked" keeps the order, brain.fallback the reason. A Standard
    order in remote mode used to run the 79-s quick pass while the card still said "Study: Standard"."""
    data = job.read()
    d = data.get("brain") or {}
    asked = data.get("depth_asked") or data.get("depth") or "standard"
    upd = {"brain": {**d, "mode": "quick", "fallback": why}}
    if data.get("depth") != "quick":
        upd.update(depth="quick", depth_asked=asked)
    job.update(**upd)
    job.log(f"{why} — so this becomes a Quick study instead of {DEPTH_LABEL.get(asked, asked)} (lower fidelity; "
            "the style card will say Quick).")


def analyse(job: Job) -> dict:
    """Step "analyse" (run.py wraps it in job.step; job.progress takes 0..1 of this step)."""
    t0 = time.time()
    job.progress(0.005, "Measuring the camera (zoom, roll, pan between frames)")
    try:
        cam = camera_track(job)
        if cam.get("summary"):
            job.log(f"Camera: still {int(cam['still_share'] * 100)} % of the time, {len(cam['swings'])} roll swings, "
                    f"{len(cam['fast'])} fast moves")
    except _PASS:
        raise
    except Exception as e:                                      # noqa: BLE001 - a measurement is never worth the job
        job.log(f"Camera measurement skipped ({type(e).__name__}: {str(e)[:100]})")
    job.progress(0.01, "Claude is looking over the whole video")
    p1 = quick_pass1(job)
    job.progress(0.08 if job.depth != "quick" else 1.0,
                 f"First look: {len(p1.get('graphics') or [])} devices, shape {p1.get('shape')}")
    if job.depth == "quick":
        return {"mode": "quick"}
    if remote(job):
        _fall_back(job, "YouTube refused the download, so there are no frames for the analysts")
        return {"mode": "quick"}
    if not claude_exe():
        _fall_back(job, "Claude Code is not installed on this computer")
        return {"mode": "quick"}
    if job.read().get("brain", {}).get("mode") == "quick":
        return {"mode": "quick"}
    deep = job.depth == "deep"
    agents = segment_agents(job, p1)
    run = _fresh(job, agents)
    run_agents(job, run, 0.08, 0.7 if deep else 0.98, "Segment analysts")
    _mark(job, run)
    ok = [a for a in agents if a.produced()]
    if not ok:
        why = next((a.error for a in run if a.error), "no analyst delivered")
        _fall_back(job, f"The Claude Code analysts did not deliver ({why[:120]})")
        return {"mode": "quick"}
    if deep:
        sp = specialist_agents(job)
        run2 = _fresh(job, sp)
        run_agents(job, run2, 0.7, 0.98, "Specialists")
        _mark(job, run2)
    job.progress(1.0, f"Analysis done in {round((time.time() - t0) / 60)} min — "
                      f"{len(ok)}/{len(agents)} segment logs" + (", specialists done" if deep else ""))
    return {"mode": job.depth, "segments": len(ok)}


def _inputs(job: Job) -> list:
    return sorted(job.learned.glob("segments/seg*.md")) + sorted(job.learned.glob("specialists/*.md"))


def synth_agent(job: Job) -> Agent:
    c = ctx(job)
    ins = _inputs(job)
    n_seg = sum(1 for p in ins if p.parent.name == "segments")
    sp = [p for p in ins if p.parent.name == "specialists"]
    prompt = fill(brief("SYNTH.md"), **c, N_SEG=n_seg, MINUTES=int(_minutes(job.depth, "synth")),
                  SPECIALISTS_NOTE=(f", and {len(sp)} specialists studied one craft each across the whole video"
                                    if sp else ""),
                  INPUTS=", ".join(f"`{p.relative_to(job.dir)}`" for p in ins),
                  BIBLE_WORDS="6000-10000" if job.depth == "deep" else "3000-5000")
    return Agent(job, "synth", "Writing the style bible", prompt, "synth", job.learned / "STYLE_SPEC.json", 1500)


def _spots(job: Job, n: int = 16) -> list:
    wins = windows(job)
    total = sum(b - a for a, b in wins)
    out, x = [], 0.0
    for i in range(n):
        x = total * (i + 0.5) / n
        for a, b in wins:
            if x <= b - a:
                out.append(round(a + x, 1))
                break
            x -= b - a
    return out


def critic_patch(job: Job) -> None:
    c = ctx(job)
    spots = _spots(job, 16)
    crit = Agent(job, "critic", "Checking the bible against the frames",
                 fill(brief("CRITIC.md"), **c, N_SPOTS=len(spots), SPOTS=", ".join(f"{t:g} s" for t in spots),
                      MINUTES=int(_minutes(job.depth, "critic"))), "critic", job.learned / "CRITIC.md", 800)
    run_agents(job, _fresh(job, [crit]), 0.55, 0.75, "Critic")
    _mark(job, [crit])
    if not crit.produced():
        return
    patch = Agent(job, "patch", "Applying the critic's fixes",
                  fill(brief("PATCH.md"), **c, MINUTES=int(_minutes(job.depth, "patch"))), "patch",
                  job.learned / "PATCH_LOG.md", 200)
    run_agents(job, _fresh(job, [patch]), 0.75, 0.95, "Patch")
    _mark(job, [patch])


def _spec_from_files(job: Job, base: dict) -> dict:
    """The synth wrote the bible but no usable STYLE_SPEC.json: one text call turns the bible + library into it."""
    t0 = time.time()
    prompt = ("Write Frontier's STYLE_SPEC.json for the style described below (a STYLE_BIBLE and a DEVICE_LIBRARY "
              "written from frame-by-frame analysis). Take every value from these documents; graphics = the library's "
              "A and B devices (type = its snake_id). Exactly this shape:\n" + brief("SPEC_SHAPE.md") +
              "\n\nA FIRST-PASS SPEC (lower fidelity, use only to fill gaps):\n" + json.dumps(base, ensure_ascii=False)[:8000] +
              "\n\nSTYLE_BIBLE.md:\n" + _text(job.learned / "STYLE_BIBLE.md", 60000) +
              "\n\nDEVICE_LIBRARY.md:\n" + _text(job.learned / "DEVICE_LIBRARY.md", 60000) +
              "\n\nReturn the JSON object only.")
    out = _ask_text(prompt, 16000, job)
    _record_call(job, "spec_from_bible", "sonnet", len(prompt), len(out), 0, t0)
    spec = _json_obj(out)
    return spec if spec.get("graphics") else base


def _drop_md_marks(text: str) -> str:
    """DEVICE_LIBRARY.md without the sections of identity devices (`### NN `id` — name [A]` up to the next heading of
    level ≤ 3) — the kit agent builds from this file."""
    out, skip = [], False
    for ln in text.splitlines(keepends=True):
        level = len(ln) - len(ln.lstrip("#"))
        if 1 <= level <= 3 and ln[level:level + 1] == " ":
            skip = level == 3 and identity_mark(ln[4:])
        if skip:
            continue
        if len(re.findall(r"`[a-z][a-z0-9_]*`", ln)) >= 2:      # an id list (the A-list): the mark's id out of it
            new = re.sub(r"`([a-z][a-z0-9_]*)`(?:,[ \t]*)?", lambda m: "" if identity_mark(m.group(1)) else m.group(0),
                         ln)
            ln = re.sub(r",[ \t]*(\r?\n)?$", lambda m: m.group(1) or "", new) if new != ln else ln
        out.append(ln)
    return "".join(out)


def _write_md(job: Job, name: str, text: str) -> None:
    if name == "DEVICE_LIBRARY.md":
        text = _drop_md_marks(text)
    (job.learned / name).write_text(strip_narration(scrub(text, job), job), encoding="utf-8")


def _summary(job: Job, spec: dict, t0: float) -> None:
    a = [g["type"] for g in spec.get("graphics") or [] if g.get("priority") == "A"]
    d = job.read().get("brain") or {}
    job.update(brain={**d, "shape": spec.get("shape"), "a_list": a, "devices": len(spec.get("graphics") or []),
                      "name": spec.get("name"), "synth_min": round((time.time() - t0) / 60, 1),
                      "files": [p.name for p in (job.learned / "STYLE_BIBLE.md", job.learned / "DEVICE_LIBRARY.md",
                                                 job.learned / "STYLE_SPEC.json") if p.exists()],
                      # the analysts' named reference stills (learned/stills/<who>_<device>.png) for verify/compare
                      "stills": sorted(p.name for p in (job.learned / "stills").glob("*.png"))[:80]
                      if (job.learned / "stills").is_dir() else []})
    job.progress(1.0, f"Style bible written — “{spec.get('name')}”, {spec.get('shape')}, {len(a)} signature devices")


def _cleanup(job: Job) -> None:
    shutil.rmtree(job.learned / "tmp", ignore_errors=True)


def synthesise(job: Job) -> dict:
    """Step "synthesise": STYLE_SPEC.json (+ STYLE_BIBLE.md, DEVICE_LIBRARY.md) in learned/."""
    t0 = time.time()
    p1 = _read(job.learned / "quick" / "pass1.json") or quick_pass1(job)
    quick = job.depth == "quick" or (job.read().get("brain") or {}).get("mode") == "quick" \
        or not list(job.learned.glob("segments/seg*.md")) or not claude_exe()
    if quick:
        job.progress(0.05, "Claude is checking the close-ups and writing the style bible")
        spec, bible = quick_pass2(job, p1)
        spec = finish_spec(job, spec)
        _write_md(job, "STYLE_BIBLE.md", bible or bible_md(spec, job))
        _write_md(job, "DEVICE_LIBRARY.md", library_md(spec))
        _cleanup(job)
        _summary(job, spec, t0)
        return spec
    deep = job.depth == "deep"
    syn = synth_agent(job)
    run_agents(job, _fresh(job, [syn]), 0.0, 0.5 if deep else 0.9, "Synthesis")
    _mark(job, [syn])
    raw = _read(job.learned / "STYLE_SPEC.json")
    if not raw.get("graphics") and (job.learned / "STYLE_BIBLE.md").exists():
        raw = _spec_from_files(job, p1)
    if not raw.get("graphics"):
        _fall_back(job, f"The synthesis session did not write a usable spec ({syn.error or 'empty'})")
        return synthesise(job)
    spec = finish_spec(job, raw)
    if deep:
        critic_patch(job)
        spec = finish_spec(job, _read(job.learned / "STYLE_SPEC.json") or spec)
        m = re.findall(r"(\d+(?:\.\d+)?)\s*/\s*10", _text(job.learned / "CRITIC.md", 4000))
        if m:
            d = job.read().get("brain") or {}
            job.update(brain={**d, "critic_scores": [float(x) for x in m[:6]]})
    for name, fn in (("STYLE_BIBLE.md", lambda: bible_md(spec, job)), ("DEVICE_LIBRARY.md", lambda: library_md(spec))):
        p = job.learned / name
        _write_md(job, name, _text(p) if p.exists() and p.stat().st_size > 800 else fn())
    _cleanup(job)
    _summary(job, spec, t0)
    return spec


def prompt_for(job: Job, stage: str) -> str:
    """The filled brief of one stage (debugging: python -m stylecopy.brain prompt JOB seg0|sp_<name>|synth|quick1)."""
    p1 = _read(job.learned / "quick" / "pass1.json")
    if stage.startswith("seg"):
        return next(a.prompt for a in segment_agents(job, p1) if a.name == stage)
    if stage.startswith("sp_"):
        return next(a.prompt for a in specialist_agents(job) if a.name == stage)
    if stage == "synth":
        return synth_agent(job).prompt
    if stage == "quick1":
        return _quick_prompt(job, "(sheets)", "(pass 1 task)", "(return)")
    raise ValueError(f"unknown stage {stage}")


def _open(arg: str) -> Job:
    p = Path(arg).expanduser()
    if p.is_dir() and (p / "job.json").exists():
        j = Job.__new__(Job)
        j.id, j.dir, j.path = p.resolve().name, p.resolve(), p.resolve() / "job.json"
        return j
    return Job(arg)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) >= 2 and argv[0] == "validate":
        spec = _read(Path(argv[1]))
        errs = validate(normalise(spec))
        print("\n".join(errs) or "valid")
        return 1 if errs else 0
    if len(argv) >= 2 and argv[0] in ("analyse", "synthesise", "prompt"):
        job = _open(argv[1])
        if argv[0] == "prompt":
            print(prompt_for(job, argv[2] if len(argv) > 2 else "seg0"))
            return 0
        try:
            out = (analyse if argv[0] == "analyse" else synthesise)(job)
        finally:
            stop_children()
        print(json.dumps(out, ensure_ascii=False)[:2000])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
