"""stylecopy/build.py — the study becomes a usable Frontier style (SPEC.md "build.py"):

  build(job)    learned/STYLE_SPEC.json -> styles/<slug>.json (build_style.py: real look keys) and its graphics:
                footage_kit / illustration / presenter -> a kit written by a Claude Code agent (claude -p --restricted,
                cwd = the job, writes only build/kit, Bash only `python -m stylecopy.build check`) to the kits.py contract,
                validated like reflearn
                and installed in learned/copies/<slug>/kit/ (styles.copied_kits() registers it whenever styles load);
                map_world -> a TERRA or MERIDIAN preset (build_map.py), no new engine.
  verify(job)   <= 3 rounds: our scenes / probe stills beside the reference (build/compare_*.jpg), a vision critic
                scores every device 0-10 and lists fixes, an agent (kit) or the preset fit (map) applies them; the best
                round is kept; scores in job.json "verify".
  publish(job)  the style ready (or draft when the sample failed), job.json style + state done, big leftovers deleted.

  python -m stylecopy.build check KIT_DIR [--out DIR]      the agent's test: 3 frames per scene type + problems (JSON)
  python -m stylecopy.build build|verify|publish JOB_ID      one step by hand
  python -m stylecopy.build unpublish SLUG                   a copied style out of the library (into the Trash)
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

FR = Path(__file__).resolve().parent.parent
if str(FR) not in sys.path:
    sys.path.insert(0, str(FR))

from stylecopy import build_map, build_style                       # noqa: E402
from stylecopy.job import Job, Stopped, fast, write_json             # noqa: E402

STYLES = FR / "styles"
COPIES = FR / "learned" / "copies"
KIT_MODEL = os.environ.get("STYLECOPY_KIT_MODEL", "claude-opus-5-5")
KIT_MIN = {"quick": 22, "standard": 35, "deep": 55}                 # the kit agent's budget (minutes)
FIX_MIN = {"quick": 10, "standard": 14, "deep": 20}
FIX_MIN_FAST = {"quick": 7, "standard": 9, "deep": 13}             # FAST FIX_BUDGET (2026-10-23, measured below)
PLATEAU_GAIN = 0.3               # FAST PLATEAU: a fix round that lifts the mean by less than this ends the rounds
ROUNDS = {"quick": 2, "standard": 3, "deep": 3}
PASS = 8.0
# the share of the whole job's progress bar each step owns (run.py may map its own; these are the fallback)
SHARE = {"ingest": (0.0, 0.06), "measure": (0.06, 0.14), "analyse": (0.14, 0.50), "synthesise": (0.50, 0.58),
         "build": (0.58, 0.76), "verify": (0.76, 0.88), "sample": (0.88, 0.98), "publish": (0.98, 1.0)}


# ── small helpers ──────────────────────────────────────────────────────────────────────────────────────────────────
def stepped(job: Job, name: str):
    """job.step(name) unless run.py already opened it (a nested open would end it twice)."""
    d = job.read()
    if d.get("step") == name and ((d.get("steps") or {}).get(name) or {}).get("state") == "running":
        return contextlib.nullcontext(job)
    return job.step(name)


def prog(job: Job, step: str, frac: float, line: str = None) -> None:
    """The step's own progress 0..1. Under run.py (job.progress bound by run._bind to the step's span) it goes
    through as it is; a step run by hand (python -m stylecopy.build verify JOB) maps it onto SHARE itself."""
    frac = max(0.0, min(1.0, float(frac)))
    if "progress" in vars(job):                     # run._bind replaced the method on this Job: it maps the span
        job.progress(frac, line)
        return
    a, b = SHARE.get(step, (0.0, 1.0))
    job.progress(a + (b - a) * frac, line)


def detail(job: Job, text: str) -> None:
    """A technical line for log.txt only (raw errors, engine output, paths) — never the status line the UI shows."""
    try:
        with open(job.dir / "log.txt", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + " ".join(str(text).split())[:2000] + "\n")
    except OSError:
        pass


def nice_cmd() -> list:
    """['nice', '-n', '10'] where nice exists (macOS / Linux) — Windows has none, the command runs as it is."""
    return ["nice", "-n", "10"] if os.name != "nt" and shutil.which("nice") else []


SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$")


def valid_slug(slug) -> str:
    """The style name as a path part: [a-z0-9-], 1-40 chars — anything else (a '../..' or a quote written into
    job.json) is refused before it can become a file path, a .shipignore line or a command argument."""
    s = str(slug or "")
    if not SLUG_RE.match(s):
        raise RuntimeError(f"the style name {s[:60]!r} in job.json is not a valid style name")
    return s


def job_slug(job: Job) -> str:
    """job.json build.slug, checked (build has run)."""
    s = (job.read().get("build") or {}).get("slug")
    if not s:
        raise RuntimeError("build has not run")
    return valid_slug(s)


def read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if default is None else default


def spec_of(job: Job) -> dict:
    p = job.dir / "learned" / "STYLE_SPEC.json"
    spec = read_json(p)
    if not spec:
        raise RuntimeError("learned/STYLE_SPEC.json is missing or broken — the analysis did not finish")
    return spec


def names_to_scrub(job: Job) -> list:
    src = job.source()
    info = read_json(job.dir / "ref" / "info.json")
    return [x for x in (src.get("channel"), info.get("channel"), info.get("uploader"), info.get("uploader_id"),
                        info.get("channel_id")) if x]


_ENGINE = {}


def engine():
    """make_video with every style applied (claude / claude_vision through Frontier's own provider)."""
    if "mv" not in _ENGINE:
        import make_video as mv
        import motion
        import styles
        styles.load_all()
        styles.apply_to_engine(mv, motion)
        _ENGINE["mv"] = mv
    return _ENGINE["mv"]


def json_in(text: str, key: str = "") -> dict:
    """The last JSON object in a reply that has `key` (any object when key is empty)."""
    best = {}
    for m in re.finditer(r"\{", text or ""):
        depth = 0
        for j in range(m.start(), len(text)):
            depth += text[j] == "{"
            depth -= text[j] == "}"
            if depth == 0:
                try:
                    v = json.loads(text[m.start():j + 1])
                except ValueError:
                    break
                if isinstance(v, dict) and (not key or key in v):
                    best = v
                break
    return best


# ── a Claude Code session (claude -p): restricted, a fixed tool allowlist, writes only into build/kit ─────────────────
# The kit / fix agents read a study made from someone else's video (frames, transcript, title): a prompt injected into
# that video must not reach this computer. So: --restricted (no user settings / plugins; file tools confined to the
# job folder), --tools without WebFetch, dontAsk (anything not allowed is denied), Write/Edit only under build/kit/,
# Bash only for the kit check and `node --check`, and an environment without the keys Frontier's .env holds.
PY = "python"                                   # a shim on the agent's PATH (brain._shim): this very interpreter
CHECK_CMD = f"{PY} -m stylecopy.build check"
AGENT_TOOLS = "Read,Glob,Grep,Write,Edit,Bash"
TOOLS = ["Read", "Glob", "Grep", "Write(./build/kit/**)", "Edit(./build/kit/**)",
         f"Bash({CHECK_CMD}:*)", f"Bash({CHECK_CMD} *)", "Bash(node --check:*)", "Bash(node --check *)"]
BASH_NOTE = (f"Bash runs only `{CHECK_CMD} build/kit` and `node --check build/kit/kit.js` — one command per call; "
             "everything else is denied (read files with Read, find them with Glob / Grep; never retry a denied "
             "command). You may write only inside build/kit/. Your working directory is already the job folder.")
_SECRET = re.compile(r"(KEY|TOKEN|SECRET|PASSW|COOKIE|CREDENTIAL|PROXY|AUTH|SESSION|PRIVATE)", re.I)
_KEEP_ENV = {"CLAUDE_CODE_OAUTH_TOKEN", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "http_proxy",
             "https_proxy", "no_proxy", "all_proxy"}


def _dotenv_names() -> set:
    names = set()
    try:
        for ln in (FR / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", ln)
            if m:
                names.add(m.group(1))
    except OSError:
        pass
    return names


def _shim_dir() -> Path:
    """A folder with `python` = this interpreter, first on the agent's PATH, so the allowlist names plain `python`
    on every computer (a Windows path with backslashes and spaces never matches a Bash rule): brain's shim, plus an
    extensionless sh launcher on Windows for Git Bash (brain writes python.cmd only)."""
    try:
        from stylecopy import brain
        d = brain._shim()
    except Exception:                                               # noqa: BLE001
        from stylecopy.job import ROOT
        d = ROOT / ".bin"
        d.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            p = d / "python"
            body = f'#!/bin/sh\nexec "{sys.executable}" "$@"\n'
            if not p.is_file() or p.read_text(encoding="utf-8") != body:
                p.write_text(body, encoding="utf-8")
                p.chmod(0o755)
    if os.name == "nt":
        p = d / "python"
        body = f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n'
        try:
            if not p.is_file() or p.read_text(encoding="utf-8") != body:
                p.write_bytes(body.encode("utf-8"))
        except OSError:
            pass
    return d


def agent_env(job: Job) -> dict:
    """The agent's environment: no key from .env and nothing that looks like a secret (a CLI login keeps its own
    token); PATH starts with the python shim; PYTHONPATH = Frontier."""
    keep_api = False
    try:
        mv = engine()
        keep_api = str(getattr(mv, "CLAUDE_PROVIDER", "")).lower() == "anthropic" and bool(os.environ.get("ANTHROPIC_API_KEY"))
    except BaseException:                                           # noqa: BLE001
        pass
    drop = {n for n in _dotenv_names() if not (n.startswith("FRONTIER_") or n == "MAX_THINKING_TOKENS")}
    env = {k: v for k, v in os.environ.items()
           if k in _KEEP_ENV or (k not in drop and not _SECRET.search(k))}
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(k, None)
    if keep_api:                                                    # connected with an API key, not a Claude login
        env["ANTHROPIC_API_KEY"] = os.environ["ANTHROPIC_API_KEY"]
    env["PATH"] = str(_shim_dir()) + os.pathsep + env.get("PATH", "")
    env["PYTHONPATH"] = str(FR)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", STYLECOPY_JOB=job.id)
    try:
        from stylecopy.job import ROOT
        env["FRONTIER_STYLECOPY_DIR"] = str(ROOT)
    except Exception:                                               # noqa: BLE001
        pass
    return env


def _claude_exe() -> str:
    try:
        from stylecopy import brain
        exe = brain.claude_exe()
        if exe:
            return exe
    except Exception:                                               # noqa: BLE001
        pass
    try:
        import workflow_custom
        return workflow_custom.claude_exe()
    except Exception:                                               # noqa: BLE001
        return shutil.which("claude") or "/opt/homebrew/bin/claude"


def _restricted_ok() -> bool:
    try:
        from stylecopy import brain
        return bool(brain._cli_has("--restricted"))
    except Exception:                                               # noqa: BLE001
        return False


def agent_cmd(model: str, write_dir: str = "build/kit") -> list:
    """The claude -p command line of a kit / fix session (see the comment above the section); a part designer
    (KIT_SPLIT) may write only its own build/kitparts/pN/."""
    tools = TOOLS if write_dir == "build/kit" else \
        [f"Write(./{write_dir}/**)" if x.startswith("Write(") else f"Edit(./{write_dir}/**)" if x.startswith("Edit(")
         else x for x in TOOLS]
    if _restricted_ok():
        safe, allowed = ["--restricted"], list(tools)
    else:                                                           # an old CLI: every file tool scoped by its rule
        safe = []
        allowed = [{"Read": "Read(./**)", "Glob": "Glob(./**)", "Grep": "Grep(./**)"}.get(x, x) for x in tools]
    return [_claude_exe(), "-p", "--model", model, *safe, "--tools", AGENT_TOOLS, "--allowedTools", *allowed,
            "--permission-mode", "dontAsk", "--strict-mcp-config", "--output-format", "stream-json", "--verbose",
            "--no-session-persistence", "--disable-slash-commands"]


def _doing(label: str, tool: str, what: str) -> str:
    """A tool call as a plain status line ('Claude Code is building the graphics — testing them in Chromium')."""
    who = "building the graphics" if label.startswith("kit") else f"improving the graphics (round {label[3:] or '1'})"
    w = str(what or "")
    if tool == "Bash" and "stylecopy.build check" in w:
        act = "testing the scenes in Chromium"
    elif tool == "Bash":
        act = "checking the code"
    elif tool in ("Write", "Edit"):
        act = f"writing {Path(w).name}" if w else "writing"
    elif tool == "Read" and re.search(r"\.(png|jpe?g)$", w, re.I):
        act = "looking at the reference frames"
    else:
        act = "reading the study"
    return f"Claude Code is {who} — {act}"


def run_agent(job: Job, prompt: str, minutes: float, label: str, model: str = KIT_MODEL, step: str = "build",
              frac: tuple = (0.0, 1.0), write_dir: str = "build/kit") -> dict:
    """{"text", "ok", "cost", "minutes"} — the prompt to `claude -p` in the job folder (agent_cmd); its tool calls
    become plain progress lines; Stop kills its process group; the budget ends it (the files it wrote stay). Its
    API-equivalent price goes into job.json cost like the analysis agents' (brain.py)."""
    cmd = agent_cmd(model, write_dir)
    log_path = job.sub("build") / f"agent_{label}.jsonl"
    t0, text, cost, tools_n, denied = time.time(), "", None, 0, 0
    job.log(f"Claude Code is {'building the graphics' if label.startswith('kit') else 'improving the graphics'}"
            + (f" — designer {label[5:]}" if label.startswith("kit_p") else "") + f" (up to {minutes:.0f} min)")
    with open(log_path, "a", encoding="utf-8") as lf:
        proc = subprocess.Popen(cmd, cwd=str(job.dir), env=agent_env(job), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                start_new_session=True)
        flags = {}

        def watch():                                                 # a silent session (long thinking) is still bounded
            while proc.poll() is None:
                if time.time() - t0 > minutes * 60 + 30:
                    flags["budget"] = True
                    _killpg(proc)
                    return
                if job.read().get("stop"):
                    flags["stop"] = True
                    _killpg(proc)
                    return
                time.sleep(5)

        import threading
        threading.Thread(target=watch, daemon=True).start()
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
            last_line = 0.0
            for line in proc.stdout:
                try:
                    ev = json.loads(line) if line.startswith("{") else {}
                except ValueError:
                    ev = {}
                if ev.get("subtype") != "thinking_tokens":            # the log keeps events, not pictures or ticks
                    lf.write(line if len(line) < 20000 else line[:20000] + ' …"}\n')
                if ev.get("type") == "assistant":
                    for c in (ev.get("message") or {}).get("content") or []:
                        if c.get("type") == "tool_use":
                            tools_n += 1
                            inp = c.get("input") or {}
                            what = inp.get("file_path") or inp.get("command") or inp.get("pattern") or ""
                            if time.time() - last_line > 20:
                                last_line = time.time()
                                el = (time.time() - t0) / 60.0
                                prog(job, step, frac[0] + (frac[1] - frac[0]) * min(0.95, el / max(1.0, minutes)),
                                     _doing(label, str(c.get("name") or ""), str(what)))
                        elif c.get("type") == "text" and c.get("text"):
                            text = c["text"]
                elif ev.get("type") == "user":
                    for c in (ev.get("message") or {}).get("content") or []:
                        if isinstance(c, dict) and c.get("is_error") and "permission" in str(c.get("content")).lower():
                            denied += 1
                elif ev.get("type") == "result":
                    text = str(ev.get("result") or text)
                    cost = ev.get("total_cost_usd")
                if time.time() - t0 > minutes * 60:
                    detail(job, f"{label}: the {minutes:.0f}-minute budget is used up — stopping the session")
                    _killpg(proc)
                    break
                try:
                    job.check_stop()
                except Stopped:
                    _killpg(proc)
                    raise
        finally:
            if proc.poll() is None:
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    _killpg(proc)
    if flags.get("stop"):
        raise Stopped()
    if flags.get("budget"):
        detail(job, f"{label}: the {minutes:.0f}-minute budget is used up — the session was stopped")
    mins = (time.time() - t0) / 60.0
    try:
        usd = float(cost or 0.0)
    except (TypeError, ValueError):
        usd = 0.0
    # API-equivalent dollars, like brain.py's agents (on a Claude plan the plan pays; the figure says what it used)
    job.cost(usd=round(usd, 4), minutes=round(mins, 2))
    detail(job, f"{label}: done in {mins:.1f} min, {tools_n} tool calls, {denied} denied"
                + (f", ≈ ${usd:.2f} API-equivalent" if usd else ""))
    return {"text": text, "ok": proc.returncode == 0, "cost": cost, "minutes": round(mins, 2), "denied": denied}


def _killpg(proc, grace: float = 5.0) -> None:
    """End a child and everything it started: its process group on macOS / Linux, taskkill /T on Windows (no
    os.killpg there). Never raises."""
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=30)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, AttributeError, ValueError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


# ── names ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def slug_for(job: Job, spec: dict) -> str:
    """A unique style name: kept across resumes (job.json build.slug, or a style file this job already wrote)."""
    have = (job.read().get("build") or {}).get("slug")
    if have:
        return valid_slug(have)
    import styles as _st
    from stylecopy.job import slugify
    base = slugify(job.read().get("name") or spec.get("name") or "copied-style", 32)
    taken = {p.stem for p in STYLES.glob("*.json")} | set(_st.BUILTIN) | {p.name for p in COPIES.glob("*")}
    try:
        import kits
        taken |= set(kits.KITS)
    except Exception:                                               # noqa: BLE001
        pass
    slug, n = base, 2
    while slug in taken and (read_json(STYLES / f"{slug}.json").get("copied") or {}).get("job") != job.id:
        slug, n = f"{base}-{n}", n + 1
    return valid_slug(slug)


def kit_name(slug: str) -> str:
    return "copy_" + re.sub(r"[^a-z0-9_]", "_", slug.lower())[:40]


def build_info(job: Job, **kw) -> dict:
    b = dict(job.read().get("build") or {})
    b.update(kw)
    job.update(build=b)
    return b


# ── build ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def build(job: Job) -> dict:
    with stepped(job, "build"):
        spec = spec_of(job)
        shape = build_style.shape_of(spec)
        slug = slug_for(job, spec)
        build_info(job, slug=slug, shape=shape)
        prog(job, "build", 0.02, f"Building the style '{slug}' ({shape.replace('_', ' ')})")
        kit, mapcfg = "", None
        if shape == "map_world":
            mapcfg = build_map_preset(job, spec)
        else:
            kit = build_kit(job, spec, slug)
        st = build_style.style_json(spec, slug, job.source(), job.id, job.depth, kit=kit, mapcfg=mapcfg)
        st = build_style.scrub_all(st, names_to_scrub(job))
        write_json(STYLES / f"{slug}.json", st)
        job.update(verify={})                       # a (re)built style starts its verify rounds again
        ok = check_style(slug)
        build_info(job, slug=slug, shape=shape, kit=kit, engine=(mapcfg or {}).get("engine", "kit" if kit else ""),
                   style_file=str(STYLES / f"{slug}.json"), loads=ok)
        prog(job, "build", 1.0, f"Style '{slug}' written" + ("" if ok else " (it did not load — see the log)"))
        return {"slug": slug, "kit": kit, "shape": shape}


def check_style(slug: str) -> bool:
    """CLAUDE.md: a written style must load into the engine (a child process: never this job's engine globals). The
    name travels as an argument, never inside the code."""
    code = ("import sys, make_video as mv, motion, styles; slug = sys.argv[1]; n = styles.apply_to_engine(mv, motion); "
            "import kits; s = mv.STYLE_INFO[slug]; k = kits.kit_of(s.get('look') or {}); print('OK', slug in n, k)")
    r = subprocess.run([sys.executable, "-c", code, valid_slug(slug)], cwd=str(FR), capture_output=True, text=True,
                       timeout=300, encoding="utf-8", errors="replace")
    return r.returncode == 0 and "OK True" in r.stdout


def build_map_preset(job: Job, spec: dict) -> dict:
    eng = build_map.choose_engine(spec)
    frames = ref_frames(job, 16)
    if eng == "meridian":
        cfg = build_map.meridian_cfg(spec)
    else:
        cfg = build_map.terra_cfg(spec, frames)
    write_json(job.sub("build") / "map_preset.json", {"engine": eng, "cfg": cfg})
    job.log(f"Map style: {'TERRA (animated relief map)' if eng == 'terra' else 'MERIDIAN (dark satellite map)'} "
            "with the reference's colours and devices")
    detail(job, f"map preset: {eng} " + (json.dumps(cfg.get("fit", {}).get("targets", {}))
                                         if eng == "terra" else f"maps on {cfg.get('share')} % of the film"))
    return {"engine": eng, "cfg": cfg}


def is_remote(job) -> bool:
    """Remote mode: YouTube refused the download, so the study was made from a video model's watch log and
    YouTube's thumbnails — there are no frames of the video on this computer (brain.remote's test)."""
    jd = Path(job.dir if isinstance(job, Job) else job)
    d = read_json(jd / "job.json")
    info = read_json(jd / "ref" / "info.json")
    if not (d.get("remote") or info.get("remote")) or (jd / "ref" / "ref.mp4").is_file():
        return False
    return not ((jd / "frames").is_dir() and any((jd / "frames").rglob("*.jp*g")))


def thumb_frames(job) -> list:
    """YouTube's own frames of the video (remote mode): yt_hq1..3 / mq / sd 1..3 are stills YouTube takes at about
    a quarter, half and three quarters of the video — real frames, unlike the custom thumbnail (maxres / sddefault)."""
    jd = Path(job.dir if isinstance(job, Job) else job)
    out = []
    for d in (jd / "ref" / "ref_frames", jd / "learned"):
        if d.is_dir():
            out += sorted(str(p) for p in d.glob("yt_*.jpg") if re.search(r"yt_(?:hq|mq|sd)?[1-3]$", p.stem))
    return list(dict.fromkeys(out))


def ref_frames(job, n: int = 12) -> list:
    """n reference frames spread over the analysis windows (frames/f2, else frames/*, else stills from ref.mp4, else
    — remote mode — YouTube's own frames of the video). `job` is a Job or a job folder."""
    jd = Path(job.dir if isinstance(job, Job) else job)
    for d in (jd / "frames" / "f2", jd / "frames", jd / "learned" / "stills"):
        fs = sorted(p for p in d.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")) if d.is_dir() else []
        if len(fs) >= 3:
            step = max(1, len(fs) // n)
            return [str(p) for p in fs[step // 2::step][:n]]
    ref = jd / "ref" / "ref.mp4"
    if not ref.is_file():
        return thumb_frames(jd)[:n]
    if ref.is_file():
        out = jd / "build" / "refstills"
        dur = probe_len(ref)
        got = []
        for i in range(n):
            t = dur * (i + 0.5) / n
            p = out / f"ref_{t:07.2f}.jpg"
            if p.is_file() or ff_still(ref, t, p):
                got.append(str(p))
        return got
    return []


def probe_len(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def ff_still(src: Path, t: float, out: Path, width: int = 960) -> bool:
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(src), "-frames:v", "1",
                        "-vf", f"scale={width}:-2", "-q:v", "3", str(out)], capture_output=True, timeout=120)
    return r.returncode == 0 and out.is_file()


# ── the copied kit ─────────────────────────────────────────────────────────────────────────────────────────────────
KIT_BRIEF = """# Build the graphics KIT of a copied style: [LABEL]

You are a senior motion designer. Frontier, a faceless-video generator, copies the LOOK and the EDIT of a reference
video 1:1 so a creator can make new videos in it. The study of the reference is finished; your job is its graphics.

READ FIRST (all inside this folder):
- learned/STYLE_SPEC.json — the machine contract: palette, fonts, grade, frame, transitions, camera, graphics[] (every
  device with look / motion / timing / when_used / priority A|B|C), text_treatments, pacing, avoid, fidelity_notes.
[EXTRA_READS]
- Reference pictures — LOOK at them with the Read tool (they are images): [REF_PICS]

YOUR DELIVERABLE: build/kit/kit.json and build/kit/kit.js — one scene TYPE per device of priority A and B in
graphics[] (a C device only when it is cheap and clearly part of the look), the type named after the device's type id
(lower case, a-z 0-9 _). Each type must read as the reference device: the same layout and sizes (px at 1920x1080), the
same colours (hex), the closest bundled type faces, the same motion (entry / hold / exit timing and easing), the same
ground (its own designed ground, or the footage frame S.ground / S.frame when the reference lays it over footage).
The kit name is exactly "[KIT]" and its label "[LABEL]".

NEVER: the reference channel's name, logo, watermark, mascot or presenter; its narration text; any fixed English word
printed by the JS (all text comes from S fields the director fills, in the video's language). The prompt examples in
kit.json tell a NEW, REAL story of the same niche (never the reference video's story), with real names and real quotes:
a device that shows someone's words or a publication (post, chat, quote, bubble, note, headline, document) must say in
its rule line that it is used only for words the narration quotes or reports as published — never invented text or
accounts. Copy the DRAWING STYLE of the reference's characters and icons, not its cast: a figure drawn for the
reference's own story (a specific enemy, uniform, mascot or person) becomes a variant the director chooses by an S field
(e.g. "figure": hooded / suited / masked / uniformed / crowd), so a new story never wears the old story's people.
A credit / source / "courtesy of" line is drawn only from an S field the director fills with the REAL source of the clip
or page it shows; the prompt examples leave that field out (the director does not know where a stock clip came from, so
a fixed "courtesy of …" would be a false credit). [LEFT_OUT]

[BASH]

TEST AS YOU GO: run `[CHECK] build/kit` (it renders 3 frames of every type in Chromium — or a DOM mock when the
machine is busy — and prints JSON with "bad", "problems" and the frame files in build/kit_check/). LOOK at those
frames next to the reference pictures and fix what differs. Write a first complete kit.js early, then improve it: the
kit must work whenever your [MINUTES]-minute budget runs out. Keep every Write under ~600 lines; build kit.js in parts
(Write the first part, then Edit to append) if it grows large.[TYPES_TIP]

[CONTRACT]
Bundled fonts (only these files exist): [FONTS]
Skip look_overrides.json (the style file carries the look keys).

A WORKED EXAMPLE of a finished kit (another style — it shows the contract and the craft level, NOT this look):
build/kitref/example_kit.json and build/kitref/example_kit.js.

When you are done, end your reply with one line:
RESULT {"types": ["..."], "notes": "what is copied faithfully, what is approximated and why"}
"""


TYPES_TIP = (" While you work on a few types, `[CHECK] build/kit --types a,b` renders only those (much faster); "
             "run the full check at least once at the end.")
TYPES_ARG = " --types <the types you changed>"
TYPES_END = " Run the full check (without --types) once before you finish."


def _types_tip(text: str, check_cmd: str = None) -> str:
    """FAST CHECK_TYPES: the briefs teach `--types` (a check of the types a session changed, not the whole kit)."""
    on = fast("CHECK_TYPES")
    return (text.replace("[TYPES_TIP]", TYPES_TIP if on else "").replace("[TYPES_ARG]", TYPES_ARG if on else "")
            .replace("[TYPES_END]", TYPES_END if on else "").replace("[CHECK]", check_cmd or CHECK_CMD))


def _ref_pics(job: Job) -> list:
    pics = []
    for d in (job.dir / "learned" / "stills", job.dir / "sheets"):
        if d.is_dir():
            pics += sorted(str(p.relative_to(job.dir)) for p in d.rglob("*") if p.suffix.lower() in (".jpg", ".png"))
    return pics[:40]


def kit_brief(job: Job, spec: dict, kit: str, label: str, minutes: float) -> str:
    import reflearn
    ref = job.sub("build", "kitref")
    ex_json, ex_js = reflearn._example_kit()
    (ref / "example_kit.json").write_text(ex_json, encoding="utf-8")
    (ref / "example_kit.js").write_text(ex_js, encoding="utf-8")
    extra = []
    for name in ("STYLE_BIBLE.md", "DEVICE_LIBRARY.md"):
        if (job.dir / "learned" / name).is_file():
            extra.append(f"- learned/{name} — the study in words (every device measured: px, hex, frames).")
    for d in ("specialists", "segments"):
        if (job.dir / "learned" / d).is_dir():
            extra.append(f"- learned/{d}/*.md — the analysts' notes (read the graphics / typography / colour ones).")
    pics = _ref_pics(job)
    contract = (reflearn.CONTRACT.replace("[NAME]", kit).replace("[LABEL]", label)
                .replace("[SOUNDS]", ", ".join(reflearn._sounds())))
    return (KIT_BRIEF.replace("[LABEL]", label).replace("[KIT]", kit).replace("[EXTRA_READS]", "\n".join(extra))
            .replace("[REF_PICS]", ", ".join(pics) if pics else "(none: use the spec's numbers)")
            .replace("[CHECK]", CHECK_CMD).replace("[MINUTES]", f"{minutes:.0f}").replace("[CONTRACT]", contract)
            .replace("[TYPES_TIP]", _types_tip("[TYPES_TIP]"))
            .replace("[BASH]", BASH_NOTE)
            .replace("[LEFT_OUT]", ("Left out on purpose — the reference channel's own mark, never a scene type: "
                                    + ", ".join(build_style.left_out(spec)) + ".") if build_style.left_out(spec) else "")
            .replace("[FONTS]", reflearn._fonts_line()))


def build_kit(job: Job, spec: dict, slug: str) -> str:
    kit = kit_name(slug)
    label = f"{(build_style._s(spec.get('name'), 30) or slug).upper()} (copied)"
    gk = job.sub("build", "kit")
    minutes = float(os.environ.get("STYLECOPY_KIT_MIN") or KIT_MIN.get(job.depth, 35))
    if not ((gk / "kit.js").is_file() and (gk / "kit.json").is_file() and (job.read().get("build") or {}).get("kit_agent")):
        brief = kit_brief(job, spec, kit, label, minutes)
        (job.dir / "build" / "KIT_BRIEF.md").write_text(brief, encoding="utf-8")
        groups = kit_groups(spec) if fast("KIT_SPLIT") else []
        if len(groups) >= 2 and build_kit_split(job, spec, kit, label, minutes, groups, gk):
            pass                                        # the designers' parts joined into build/kit
        else:
            got = run_agent(job, brief, minutes, "kit", step="build", frac=(0.05, 0.8))
            build_info(job, kit_agent={"minutes": got["minutes"], "ok": got["ok"], "result": json_in(got["text"], "types")})
    if not (gk / "kit.js").is_file() or not (gk / "kit.json").is_file():
        raise RuntimeError("the kit agent left no build/kit/kit.js + kit.json")
    prog(job, "build", 0.85, "Checking the kit in Chromium")
    chk = finish_kit(job, gk, kit, label)
    install_kit(gk, slug)
    write_json(COPIES / slug / "copy.json", {"style": slug, "kit": kit, "job": job.id, "job_dir": str(job.dir),
                                             "source": job.source(), "built": time.strftime("%Y-%m-%d %H:%M")})
    build_info(job, kit_types=chk.get("kept"), kit_problems=(chk.get("problems") or [])[:12])
    if not chk.get("kept"):
        raise RuntimeError("no scene type of the kit renders — " + "; ".join((chk.get("problems") or [])[:3]))
    return kit


# ── KIT_SPLIT (2026-10-23): two designers build half the devices each, side by side, joined into one kit ────────────
SPLIT_MIN = 6                    # fewer A/B devices than this: one designer (a split would cost more than it saves)
SPLIT_PARTS = 2
SPLIT_COVER = 0.7                # the joined parts must cover this share of the devices, else one designer does it all

PART_NOTE = """
YOU ARE ONE OF [N] DESIGNERS working AT THE SAME TIME from this same study. YOUR devices — build a scene type for each
of these and for nothing else: [MINE]. [OTHERS] are built by the other designer[S]; the parts are joined into ONE kit
afterwards (each part's kit.js runs in its own scope), so a viewer must not see where one designer stops: take the
palette, the faces, the grounds, the label and number styles, the easing and the timings from the study exactly as
written, never your own variant of a shared element.
[SHARED]Your folder is [DIR]/ — write kit.json and kit.js there (kit name "[KIT]", label "[LABEL]"); your prompt examples
and placement rules cover only your types. Test with `[CHECK] [DIR]` (frames in [DIR]_check/).
"""
SHARED_NOTE = ("SHARED LOOK ELEMENTS — [LIST] — are part of many scenes, not only a scene of their own: apply them in EVERY "
               "one of your types exactly as the study writes them (ground, texture, grain, bloom, camera move); "
               "[OWNER] their own scene type when the study gives them one.\n")
SHARED_RX = re.compile(r"ground|grain|texture|paper|bloom|glow|camera|grade|vignette|dust|light_?leak|film_?(?:look|burn)",
                       re.I)


def shared_devices(spec: dict) -> list:
    """The devices that are a layer of every scene (a ground, grain, bloom, camera travel …) rather than a scene."""
    return [_tid(g.get("type")) for g in build_style.devices(spec, ("A", "B", "C"))
            if SHARED_RX.search(_tid(g.get("type")))]


def _tid(v) -> str:
    return re.sub(r"[^a-z0-9_]", "", str(v or "").lower())


def kit_groups(spec: dict, parts: int = SPLIT_PARTS) -> list:
    """The devices (identity marks left out) in `parts` balanced groups: A devices weigh 2, B 1, C 0.5 (a C device is
    built only when it is cheap — the brief's own rule); a family (the same first word: lower_third_name /
    lower_third_place) stays in one group, and so do the shared look elements (shared_devices: every designer applies
    them, one also builds their scene). [] when there are fewer than SPLIT_MIN A/B devices."""
    devs = [g for g in build_style.devices(spec, ("A", "B", "C")) if _tid(g.get("type"))]
    if sum(1 for g in devs if str(g.get("priority") or "B").upper() in ("A", "B")) < SPLIT_MIN:
        return []
    shared = set(shared_devices(spec))
    w = lambda x: {"A": 2.0, "C": 0.5}.get(str(x.get("priority") or "B").upper(), 1.0)   # noqa: E731
    fam = {}
    for g in devs:
        fam.setdefault("\0shared" if _tid(g["type"]) in shared else _tid(g["type"]).split("_")[0], []).append(g)
    groups, weight = [[] for _ in range(parts)], [0.0] * parts
    for members in sorted(fam.values(), key=lambda m: -sum(w(x) for x in m)):
        i = weight.index(min(weight))
        groups[i] += [_tid(x["type"]) for x in members]
        weight[i] += sum(w(x) for x in members)
    groups = [list(dict.fromkeys(g)) for g in groups if g]
    return groups if len(groups) >= 2 and min(len(g) for g in groups) >= 2 else []


def part_brief(brief: str, groups: list, i: int, kit: str, label: str, shared: list = ()) -> str:
    d = f"build/kitparts/p{i + 1}"
    others = [t for j, g in enumerate(groups) if j != i for t in g]
    shared = [t for t in shared if any(t in g for g in groups)]
    own = next((j for j, g in enumerate(groups) for t in shared if t in g), 0)
    sh = SHARED_NOTE.replace("[LIST]", ", ".join(f"`{t}`" for t in shared)).replace(
        "[OWNER]", "you also build" if own == i else f"designer {own + 1} also builds") if shared else ""
    note = (PART_NOTE.replace("[SHARED]", sh).replace("[N]", str(len(groups)))
            .replace("[MINE]", ", ".join(f"`{t}`" for t in groups[i]))
            .replace("[OTHERS]", ", ".join(f"`{t}`" for t in others)).replace("[S]", "s" if len(groups) > 2 else "")
            .replace("[DIR]", d).replace("[KIT]", f"{kit}_p{i + 1}").replace("[LABEL]", label).replace("[CHECK]", CHECK_CMD))
    out = brief.replace("build/kit/kit.json and build/kit/kit.js", f"{d}/kit.json and {d}/kit.js")
    out = out.replace(f"`{CHECK_CMD} build/kit`", f"`{CHECK_CMD} {d}`").replace("build/kit_check/", f"{d}_check/")
    out = out.replace(f"`{CHECK_CMD} build/kit --types", f"`{CHECK_CMD} {d} --types")
    out = out.replace("`node --check build/kit/kit.js`", f"`node --check {d}/kit.js`")
    out = out.replace("You may write only inside build/kit/.", f"You may write only inside {d}/.")
    out = out.replace(f'The kit name is exactly "{kit}"', f'The kit name is exactly "{kit}_p{i + 1}"')
    head, sep, rest = out.partition("YOUR DELIVERABLE:")
    return head + note + "\n" + sep + rest if sep else out + note


def _wrap_part(js: str, i: int) -> str:
    return (f"// ── part {i + 1} (its own scope) ──\n__KIT_PARTS[{i}] = (function () {{\n{js}\n;return {{"
            "build: typeof build === 'function' ? build : function () {}, "
            "frame: typeof frame === 'function' ? frame : function () {}};\n})();\n")


def merge_kit_parts(dirs: list, gk: Path, kit: str, label: str) -> dict:
    """The parts (build/kitparts/pN/kit.json + kit.js) -> one kit in gk: each part's JS in its own scope, build() and
    frame(t) handed to the part that owns S.type (a type two parts made stays with the first); kit.json: the types,
    durations, grounds, sounds, photo/frame types of their owners, the faces and the palette joined (first part first),
    the prompt = the first part's grammar line + every owned example + every part's placement rules. -> {type: part}"""
    owner, kjs, codes = {}, [], []
    gk.mkdir(parents=True, exist_ok=True)
    for i, d in enumerate(dirs):
        kj = read_json(d / "kit.json")
        try:
            js = (d / "kit.js").read_text(encoding="utf-8")
        except OSError:
            continue
        if not isinstance(kj.get("types"), dict) or not kj["types"] or not js.strip():
            continue
        n = len(codes)
        for t in kj["types"]:
            owner.setdefault(_tid(t), n)
        kjs.append(kj)
        codes.append(js)
        for f in d.iterdir():                                        # a face or picture the part brought along
            if f.is_file() and f.suffix.lower() in (".ttf", ".otf", ".png", ".jpg"):
                shutil.copy2(f, gk / f.name)
    if not codes:
        return {}
    js = (f"// {kit} — joined from {len(codes)} designers' parts (stylecopy.build.merge_kit_parts)\n"
          f"var __KIT_PARTS = [];\n" + "".join(_wrap_part(c, i) for i, c in enumerate(codes)) +
          f"var __KIT_OWNER = {json.dumps(owner)};\n"
          "function __kitPart() { var i = __KIT_OWNER[(S && S.type) || '']; return __KIT_PARTS[i === undefined ? 0 : i]; }\n"
          "function build() { return __kitPart().build(); }\n"
          "function frame(t) { return __kitPart().frame(t); }\n")
    (gk / "kit.js").write_text(js, encoding="utf-8")
    out = {"name": kit, "js": "kit.js", "label": label, "fonts": [], "palette": {}, "types": {}, "min_s": {},
           "photo_types": [], "frame_types": [], "grounds": {}, "sounds": {}}
    seen_fonts, head, examples, rules = set(), "", [], []
    for i, kj in enumerate(kjs):
        for k, v in kj.items():
            if k not in out and k not in ("prompt",):
                out[k] = v                                           # any other key: the first part's
        for f in kj.get("fonts") or []:
            if isinstance(f, (list, tuple)) and f and str(f[0]) not in seen_fonts:
                seen_fonts.add(str(f[0]))
                out["fonts"].append(f)
        for k, v in (kj.get("palette") or {}).items():
            out["palette"].setdefault(k, v)
        for key in ("types", "min_s", "grounds", "sounds"):
            for t, v in (kj.get(key) or {}).items() if isinstance(kj.get(key), dict) else []:
                if owner.get(_tid(t)) == i:
                    out[key][_tid(t)] = v
        for key in ("photo_types", "frame_types"):
            out[key] += [_tid(t) for t in kj.get(key) or [] if owner.get(_tid(t)) == i and _tid(t) not in out[key]]
        for line in str(kj.get("prompt") or "").splitlines():
            st_ = line.strip()
            if not st_:
                continue
            if st_.startswith("{"):
                ex = json_in(st_, "type")
                if owner.get(_tid(ex.get("type"))) == i:
                    examples.append(st_)
            elif st_.startswith("- graphic") and not head:
                head = st_
            elif not st_.startswith("- graphic") and st_ not in rules:
                rules.append(st_)
    if not head:
        head = f"- graphic — a {label} scene. One of:"
    out["prompt"] = "\n".join([head] + examples + rules)
    write_json(gk / "kit.json", out)
    return owner


def build_kit_split(job: Job, spec: dict, kit: str, label: str, minutes: float, groups: list, gk: Path) -> bool:
    """KIT_SPLIT: one designer per group, side by side (their Chromium checks take turns at the machine lock), the
    parts joined into build/kit. False (nothing joined) when the parts cover too few devices — build_kit then runs the
    single designer as before."""
    from concurrent.futures import ThreadPoolExecutor
    brief = (job.dir / "build" / "KIT_BRIEF.md").read_text(encoding="utf-8")
    pd = job.sub("build", "kitparts")
    dirs = [pd / f"p{i + 1}" for i in range(len(groups))]
    done = (job.read().get("build") or {}).get("kit_parts") or {}
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
    job.log(f"The graphics: {len(groups)} designers build {sum(len(g) for g in groups)} devices side by side "
            f"({' | '.join(', '.join(g) for g in groups)})")

    def one(i):
        if done.get(str(i + 1), {}).get("ok") and (dirs[i] / "kit.js").is_file():
            return done[str(i + 1)]
        b = part_brief(brief, groups, i, kit, label, shared_devices(spec))
        (pd / f"BRIEF_p{i + 1}.md").write_text(b, encoding="utf-8")
        got = run_agent(job, b, minutes, f"kit_p{i + 1}", step="build", frac=(0.05, 0.8),
                        write_dir=f"build/kitparts/p{i + 1}")
        return {"minutes": got["minutes"], "ok": got["ok"], "result": json_in(got["text"], "types")}
    with ThreadPoolExecutor(max_workers=len(groups)) as ex:
        res = list(ex.map(one, range(len(groups))))
    build_info(job, kit_parts={str(i + 1): r for i, r in enumerate(res)}, kit_groups=groups)
    owner = merge_kit_parts(dirs, gk, kit, label)
    want = [t for g in groups for t in g]
    cover = sum(1 for t in want if t in owner) / max(1, len(want))
    detail(job, f"kit split: {len(owner)} types joined from {len(dirs)} parts, {cover:.0%} of the devices; "
                + "; ".join(f"p{i + 1} {r.get('minutes')} min ok={r.get('ok')}" for i, r in enumerate(res)))
    if cover < SPLIT_COVER:
        job.log(f"The graphics: the designers' parts cover only {cover:.0%} of the devices — one designer builds "
                "the whole kit instead")
        for f in ("kit.js", "kit.json"):
            (gk / f).unlink(missing_ok=True)
        return False
    build_info(job, kit_agent={"minutes": max(float(r.get("minutes") or 0) for r in res), "ok": True,
                               "split": len(groups), "result": {"types": sorted(owner)}})
    return True


TRUTH_RULE = ("Truth rule: a scene that shows someone's words or a publication (a post, chat, quote, speech bubble, "
              "note, headline, document or page) carries ONLY words the narration itself quotes or reports as published, "
              "from the real account or outlet — never invented text, accounts, handles or figures, never slurs; when the "
              "narration quotes nothing, choose another type or leave the bubbles out.")


CREDIT_RULE = ("Credit rule: credit / source / courtesy fields name only the real source of the very clip or page on "
               "screen when the narration itself names it — otherwise leave the field out (never a platform, uploader "
               "or outlet you were not given).")
CREDIT_KEYS = re.compile(r"^(credit|credits|courtesy|source|via|attribution|uploader|handle|by_line|byline)$", re.I)


def credit_examples(prompt: str) -> tuple:
    """(prompt with every credit-like field taken out of its JSON examples, [the literal values removed]) — an
    example's fixed credit ('Courtesy of the uploader via TikTok') is copied word for word onto stock footage."""
    out, found = [], []
    for ln in str(prompt or "").splitlines():
        st = ln.strip()
        if st.startswith("{") and st.endswith("}"):
            try:
                ex = json.loads(st)
            except ValueError:
                ex = None
            if isinstance(ex, dict):
                bad = [k for k in ex if CREDIT_KEYS.match(str(k)) and isinstance(ex[k], str) and ex[k].strip()]
                if bad:
                    found += [f"{k}: {ex[k]}" for k in bad]
                    for k in bad:
                        ex.pop(k)
                    ln = ln[:len(ln) - len(ln.lstrip())] + json.dumps(ex, ensure_ascii=False)
        out.append(ln)
    return "\n".join(out), found


PUB_TYPE = re.compile(r"post|quote|tweet|clipping|headline|news|chat|message|bubble|document|letter|comment|review|"
                      r"article|screenshot|press|statement|testimony|speech", re.I)
TEXT_KEYS = re.compile(r"^(text|quote|quotes|headline|body|message|messages|bubble|bubbles|lines|excerpt|standfirst|"
                       r"said|outlet|publication|paper|newspaper|account|author|who|speaker)$", re.I)


def truth_fields(prompt: str, js: str, types) -> tuple:
    """({type: [fields]}, {type: [fields]}) for kits.py _truthful: a publication device's words and outlet must be
    said by the narration (truth), a credit / source line is dropped unless the narration names it (blank)."""
    truth, blank = {}, {}
    js_credit = set(re.findall(r"S\.(credit|credits|courtesy|source|via|attribution|uploader|handle|byline)\b", js or ""))
    for ln in str(prompt or "").splitlines():
        st = ln.strip()
        if not (st.startswith("{") and st.endswith("}")):
            continue
        try:
            ex = json.loads(st)
        except ValueError:
            continue
        t = str(ex.get("type") or "") if isinstance(ex, dict) else ""
        if not t:
            continue
        if PUB_TYPE.search(t):
            truth.setdefault(t, set()).update(k for k in ex if TEXT_KEYS.match(str(k)))
        blank.setdefault(t, set()).update(k for k in ex if CREDIT_KEYS.match(str(k)))
    for t in types or ():
        if js_credit:
            blank.setdefault(t, set()).update(js_credit)
    return ({t: sorted(v) for t, v in truth.items() if v}, {t: sorted(v) for t, v in blank.items() if v})


def fix_kit_manifest(gk: Path, kit: str, label: str, channel_names=()) -> list:
    """reflearn.fix_manifest (our name, bundled fonts, sane durations, examples that parse) + the reference channel's
    name scrubbed + credit fields out of the examples + Frontier's truth and credit rules in the director's prompt (a
    copied post/quote device never invents words, a credit line never names a source nobody gave)."""
    import reflearn
    kj = read_json(gk / "kit.json")
    fixed, notes = reflearn.fix_manifest(kj, kit, label)
    for n in channel_names:
        fixed["prompt"] = build_style.scrub(fixed.get("prompt") or "", [n])
    js = (gk / "kit.js").read_text(encoding="utf-8", errors="replace") if (gk / "kit.js").is_file() else ""
    tf, bf = truth_fields(fixed.get("prompt") or "", js, (fixed.get("types") or {}).keys())
    tf0, bf0 = fixed.get("truth_fields") or {}, fixed.get("blank_fields") or {}   # kept across re-runs (examples
    for t, v in tf0.items():                                                     # lose their credits on the first)
        tf[t] = sorted(set(tf.get(t, [])) | set(v))
    for t, v in bf0.items():
        bf[t] = sorted(set(bf.get(t, [])) | set(v))
    fixed["truth_fields"], fixed["blank_fields"] = tf, bf
    prompt, gone = credit_examples(fixed.get("prompt") or "")
    if gone:
        notes = list(notes) + [f"example credit taken out of the prompt: {g[:80]}" for g in gone[:4]]
    lines = [l for l in prompt.splitlines() if not l.startswith(("Truth rule:", "Credit rule:"))]
    fixed["prompt"] = "\n".join(lines).rstrip() + "\n" + TRUTH_RULE + "\n" + CREDIT_RULE
    write_json(gk / "kit.json", fixed)
    return notes


def _one_hue(path) -> bool:
    """A picture most of which is one saturated hue — a coloured card or a tinted composite, not footage: >= 55 % of
    the pixels saturated (s > 0.35) and >= 65 % of those within +-25 degrees of the commonest hue."""
    import numpy as np
    from PIL import Image
    try:
        hsv = np.asarray(Image.open(path).convert("HSV").resize((160, 90)), dtype=np.float32)
    except OSError:
        return False
    sat = hsv[..., 1] > 0.35 * 255
    if sat.mean() < 0.55:
        return False
    hue = hsv[..., 0][sat] * (360.0 / 255.0)
    hist, _ = np.histogram(hue, bins=36, range=(0, 360))
    peak = int(hist.argmax())
    near = sum(int(hist[(peak + k) % 36]) for k in (-2, -1, 0, 1, 2))
    return near >= 0.65 * max(1, int(sat.sum()))


def clean_ground(frames: list):
    """The reference frame to lay our test scenes over: no line of the reference's own text or graphics on it (its
    captions, labels and cards would sit under ours and the critic would score a mix), enough picture to read (not a
    black breath, not a flat plate), nearest the middle of the video on a tie. VidReaper's lesson (10-21): its style
    preview runs over clean clips of the reference, with no text on them. None when nothing qualifies."""
    import numpy as np
    from PIL import Image
    from stylecopy import measure
    best = None
    for i, f in enumerate(frames):
        try:
            g = np.asarray(Image.open(f).convert("L").resize((320, 180)), dtype=np.float32)
        except OSError:
            continue
        if g.mean() < 28 or g.std() < 18:
            continue                                            # dark or flat: a breath or a plate, not footage
        if _one_hue(f):
            continue                                            # a tinted plate (a card, a graded composite)
        # footage carries detail almost everywhere; a cut-out or a card on a blurred plate only in its middle
        blocks = g[:180 - 180 % 20, :320].reshape(9, 20, 16, 20).std(axis=(1, 3))
        busy = float((blocks > 12).mean())
        cells = measure.text_lines(f)
        n_text = int(cells.sum()) if cells is not None else 99
        key = (busy < 0.55, n_text, -round(busy, 1), abs(i - (len(frames) - 1) / 2.0))
        if best is None or key < best[0]:
            best = (key, f)
    return best[1] if best else None


def test_media(job_dir: Path) -> dict:
    """A clean reference frame (clean_ground: no text of its own, real picture) as the footage under the test scenes —
    closest to what the critic compares — + a stand-in photo."""
    import reflearn
    work = job_dir / "build"
    media = reflearn._media(None, {}, job_dir, work, fetch=False)
    frames = ref_frames(job_dir, 24)
    if frames:
        try:
            media["ground"] = clean_ground(frames) or frames[len(frames) // 2]
        except Exception:                                       # noqa: BLE001 - no cv2 / numpy: the middle frame
            media["ground"] = frames[len(frames) // 2]
    return media


def kit_check(gk: Path, out: Path, media: dict = None, job_dir: Path = None) -> dict:
    """reflearn.check on a kit folder: Chromium through the machine lock (else the DOM mock), 3 frames per type."""
    import reflearn
    os.environ.setdefault("REFLEARN_MIN_DISK_GB", "6")              # SPEC: the copier refuses below 6 GB, not 20
    os.environ.setdefault("REFLEARN_LOCK_WAIT_S", "600")
    if out.is_dir():
        shutil.rmtree(out, ignore_errors=True)
    media = media if media is not None else test_media(job_dir or gk.parent.parent)
    return reflearn.check(gk, media, out, log=lambda m: None)


def finish_kit(job: Job, gk: Path, kit: str, label: str) -> dict:
    """The agent's kit made safe (manifest), then reflearn.validate: a repair call for what still fails, types that
    never render left out. Returns the last check (+ "kept")."""
    import reflearn
    notes = fix_kit_manifest(gk, kit, label, names_to_scrub(job))
    for n in notes[:8]:
        detail(job, f"kit: {n}")
    os.environ.setdefault("REFLEARN_MIN_DISK_GB", "6")
    os.environ.setdefault("REFLEARN_LOCK_WAIT_S", "600")
    clock = reflearn.Clock(12.0, log=lambda m: detail(job, f"kit validate: {m}"))
    work = job.sub("build", "validate")
    chk = reflearn.validate(engine(), gk, test_media(job.dir), clock, work, ref_sheet="")
    job.log(f"The graphics: {len(chk.get('kept') or [])} scene types render"
            + (f"; left out (they would not render): {', '.join(chk.get('bad') or [])}" if chk.get("bad") else ""))
    _remember_check(job, gk, chk)
    return chk


def kit_hash(gk: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    for name in ("kit.json", "kit.js"):
        try:
            h.update((gk / name).read_bytes())
        except OSError:
            h.update(b"-")
    return h.hexdigest()[:24]


def _remember_check(job: Job, gk: Path, chk: dict) -> None:
    """build/validate/last_check.json: the last Chromium check of the kit as build left it (its hash, every type's
    frames) — verify's round 1 renders exactly this kit with the same test media (FAST REUSE_CHECK)."""
    if not chk.get("browser"):
        return
    keep = {"browser": True, "why": chk.get("why"), "bad": chk.get("bad") or [], "problems": chk.get("problems") or [],
            "types": {t: {k: v for k, v in r.items() if k in ("frames", "err", "blank", "static", "text")}
                      for t, r in (chk.get("types") or {}).items() if isinstance(r, dict)}}
    write_json(job.sub("build", "validate") / "last_check.json", {"hash": kit_hash(gk), "check": keep,
                                                                    "made": round(time.time(), 1)})


def reused_check(job: Job, gk: Path):
    """The check build made of this very kit (same kit.json + kit.js, every frame still on disk), limited to the types
    kit.json still lists — or None."""
    if not fast("REUSE_CHECK"):
        return None
    got = read_json(job.dir / "build" / "validate" / "last_check.json")
    chk = got.get("check") if isinstance(got, dict) else None
    if not chk or got.get("hash") != kit_hash(gk) or not chk.get("browser"):
        return None
    types = set((read_json(gk / "kit.json").get("types") or {}).keys())
    res = {t: r for t, r in (chk.get("types") or {}).items() if t in types}
    if not res or any(not Path(f).is_file() for r in res.values() for f in r.get("frames") or []):
        return None
    return {**chk, "types": res, "bad": [t for t in chk.get("bad") or [] if t in types], "reused": True}


def install_kit(gk: Path, slug: str) -> Path:
    """build/kit -> learned/copies/<slug>/kit/ (kit.json, kit.js, own fonts) and registered in this process."""
    dst = COPIES / slug / "kit"
    dst.mkdir(parents=True, exist_ok=True)
    for f in gk.iterdir():
        if f.is_file() and (f.name in ("kit.json", "kit.js") or f.suffix.lower() in (".ttf", ".otf", ".png", ".jpg")):
            shutil.copy2(f, dst / f.name)
    import kits
    kits.register_gen_kit(dst / "kit.json")
    return dst


def subset_kit(gk: Path, dst: Path, types: list) -> list:
    """gk's kit with only `types` (kit.json trimmed like reflearn.drop_types, kit.js as it is) in dst: a check of the
    few types a fix changed renders those, not the whole kit. -> the types kept."""
    kj = read_json(gk / "kit.json")
    want = [t for t in (_tid(x) for x in types) if t in (kj.get("types") or {})]
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True, exist_ok=True)
    for f in gk.iterdir():
        if f.is_file() and f.name != "kit.json":
            shutil.copy2(f, dst / f.name)
    keep = set(want)
    kj["types"] = {t: d for t, d in kj["types"].items() if t in keep}
    for k in ("min_s", "grounds", "sounds"):
        if isinstance(kj.get(k), dict):
            kj[k] = {t: v for t, v in kj[k].items() if t in keep}
    for k in ("photo_types", "frame_types"):
        kj[k] = [t for t in kj.get(k) or [] if t in keep]
    kj["prompt"] = "\n".join(l for l in str(kj.get("prompt") or "").splitlines()
                             if not l.strip().startswith("{") or _tid(json_in(l.strip(), "type").get("type")) in keep)
    write_json(dst / "kit.json", kj)
    return want


def check_cli(argv: list) -> int:
    """`python -m stylecopy.build check KIT_DIR [--out DIR] [--types a,b]` (the kit agent's test, cwd = the job
    folder); --types renders only those types (FAST CHECK_TYPES: a fix session tests what it changed)."""
    gk = Path(argv[0]).resolve()
    out = Path(argv[argv.index("--out") + 1]).resolve() if "--out" in argv and argv.index("--out") + 1 < len(argv) \
        else gk.parent / ("kit_check" if gk.name == "kit" else f"{gk.name}_check")
    job_dir = gk.parent.parent if gk.parent.name != "kitparts" else gk.parent.parent.parent
    base = (Path.cwd() / "build").resolve()
    for pth in (gk, out):                    # the agent's check stays inside the job's build/ (out is emptied first)
        try:
            inside = pth.relative_to(base) != Path(".")
        except ValueError:
            inside = False
        if not inside:
            print(json.dumps({"bad": ["*"], "problems": [f"{pth} is outside build/ — run it as `{CHECK_CMD} build/kit` "
                                                          "from the job folder"]}))
            return 2
    kj = read_json(gk / "kit.json")
    if not kj or not (gk / "kit.js").is_file():
        print(json.dumps({"bad": ["*"], "problems": ["build/kit/kit.json and build/kit/kit.js must both exist"]}))
        return 1
    import reflearn
    name = str(kj.get("name") or "copy_kit")
    fixed, notes = reflearn.fix_manifest(kj, name, str(kj.get("label") or name))
    write_json(gk / "kit.json", fixed)
    only = [t for t in (argv[argv.index("--types") + 1].split(",") if "--types" in argv
                        and argv.index("--types") + 1 < len(argv) else []) if t.strip()]
    if only and fast("CHECK_TYPES"):
        sub = out.parent / f"{out.name}_types"
        kept = subset_kit(gk, sub, only)
        if not kept:
            print(json.dumps({"bad": ["*"], "problems": [f"none of {', '.join(only)} is a type of this kit — the types "
                                                          f"are {', '.join(fixed.get('types') or {})}"]}))
            return 1
        chk = kit_check(sub, out, job_dir=job_dir)
        notes = list(notes) + [f"only {', '.join(kept)} rendered (--types); run the check without --types once at the end"]
    else:
        chk = kit_check(gk, out, job_dir=job_dir)
    _p, credits = credit_examples(fixed.get("prompt") or "")
    notes = list(notes) + [f"a prompt example carries a fixed credit/source ({c[:80]}) — leave that field out of the "
                           "examples; the director fills it only with a real source" for c in credits[:4]]
    rep = {"renderer": "Chromium" if chk.get("browser") else f"DOM mock ({chk.get('why')})",
           "types": list((fixed.get("types") or {}).keys()), "bad": chk.get("bad"),
           "problems": (notes + (chk.get("problems") or []))[:40],
           "frames": {t: [str(Path(f).relative_to(job_dir)) if str(f).startswith(str(job_dir)) else f
                          for f in (r.get("frames") or [])] for t, r in (chk.get("types") or {}).items()}}
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    return 0 if not chk.get("bad") else 1


# ── verify: our scenes beside the reference, scored by a vision critic ─────────────────────────────────────────────
def _times_in(v) -> list:
    out = []
    for x in (v if isinstance(v, list) else [v]):
        if isinstance(x, (int, float)):
            out.append(float(x))
        elif isinstance(x, dict):
            out += _times_in(x.get("t") or x.get("at") or x.get("time"))
        elif isinstance(x, str):
            for m in re.finditer(r"(?:(\d+):)?(\d{1,2}):(\d{2}(?:\.\d+)?)|(?<![\w.:])(\d+(?:\.\d+)?)\s*s\b", x):
                if m.group(4):
                    out.append(float(m.group(4)))
                else:
                    out.append(float(m.group(1) or 0) * 3600 + float(m.group(2)) * 60 + float(m.group(3)))
    return out


def _nearest_frame(jd: Path, t: float) -> str:
    best, bd = "", 1e9
    for d in (jd / "frames" / "f5", jd / "frames" / "f2"):
        for p in d.glob("*.jp*g") if d.is_dir() else []:
            m = re.search(r"(\d+(?:\.\d+)?)(?=\D*$)", p.stem)
            if m:
                v = float(m.group(1))
                v = v / 1000.0 if v > 36000 else v                  # millisecond names
                if abs(v - t) < bd:
                    best, bd = str(p), abs(v - t)
    return best if bd < 1.5 else ""


def ref_for(job: Job, spec: dict, gtype: str, n: int = 3) -> list:
    """Reference pictures of one device: its times in the spec (stills from ref.mp4 / the frame windows), its stills
    in learned/stills named after it, else the general reference frames."""
    jd = job.dir
    g = next((x for x in spec.get("graphics") or [] if isinstance(x, dict)
              and re.sub(r"[^a-z0-9_]", "", str(x.get("type") or "").lower()) == gtype), {})
    pics = []
    for key in ("refs", "stills", "frames", "images"):
        for v in (g.get(key) or []) if isinstance(g.get(key), list) else []:
            if isinstance(v, (int, float)):                       # brain's "refs" are TIMES (s), read below
                continue
            p = jd / str(v)
            if p.is_file():
                pics.append(str(p))
    times = []
    # final-check 10-13: "refs" (brain.normalise: the seconds where the device is clearly visible) comes first; the
    # "timing" prose is NOT read — it holds durations ("holds 5-10s+", "~1.4s"), which became stills at 10 s / 1.4 s
    for key in ("refs", "examples", "times", "ref_t", "at", "seen_at", "t", "when_seen"):
        times += _times_in([v for v in g[key] if not isinstance(v, str)] if key == "refs" and isinstance(g.get(key), list)
                           else g.get(key)) if key in g else []
    for t in times[:n]:
        if len(pics) >= n:
            break
        out = jd / "build" / "refstills" / f"{gtype}_{t:08.2f}.jpg"
        if out.is_file() or (job.ref_video().is_file() and ff_still(job.ref_video(), t, out)):
            pics.append(str(out))
        else:
            f = _nearest_frame(jd, t)
            if f:
                pics.append(f)
    if len(pics) < n and (jd / "learned" / "stills").is_dir():
        pics += [str(p) for p in sorted((jd / "learned" / "stills").glob(f"*{gtype}*")) if str(p) not in pics][:n - len(pics)]
    if not pics:
        pics = ref_frames(job, 3)
    return list(dict.fromkeys(pics))[:n]


def compare_sheet(ref: list, ours: list, out: Path, title: str, prev: list = None) -> Path:
    """REFERENCE row above OURS row (and OURS BEFORE between them when `prev` is given), 640x360 cells, labelled."""
    from PIL import Image, ImageDraw
    cw, chh, pad, head = 640, 360, 10, 40
    rows_ = [("REFERENCE", ref, (255, 196, 60))] + ([("OURS — previous version", prev, (150, 150, 160))] if prev else []) + \
        [("OURS (copied style)" if not prev else "OURS — new version", ours, (90, 200, 255))]
    cols = max(len(ref), len(ours), len(prev or []), 1)
    W, H = pad + cols * (cw + pad), head + len(rows_) * (chh + 36) + pad
    sheet = Image.new("RGB", (W, H), (24, 24, 26))
    d = ImageDraw.Draw(sheet)
    try:
        from PIL import ImageFont
        font = ImageFont.truetype(str(FR / "assets" / "fonts" / "Inter-Bold.ttf"), 22)
        small = ImageFont.truetype(str(FR / "assets" / "fonts" / "Inter-SemiBold.ttf"), 18)
    except OSError:
        font = small = None
    d.text((pad, 8), title, fill=(240, 240, 240), font=font)
    for row, (lab, pics, col) in enumerate(rows_):
        y = head + row * (chh + 36)
        d.text((pad, y + 4), lab, fill=col, font=small)
        for i, p in enumerate(pics[:cols]):
            try:
                im = Image.open(p).convert("RGB")
            except OSError:
                continue
            k = min(cw / im.width, chh / im.height)              # small reference crops are enlarged to the cell
            im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            x = pad + i * (cw + pad)
            sheet.paste(im, (x + (cw - im.width) // 2, y + 30 + (chh - im.height) // 2))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "JPEG", quality=86)
    return out


CRITIC_KIT = """You judge how faithfully a COPIED graphics style matches its REFERENCE video. Each image is ONE device:
the top row is the reference, the bottom row is our new scene of that device (three frames: entry, middle, late).
The words and the story differ on purpose (a new video in the same style) and the pictures under our graphics are
stand-ins: judge only the look — layout and sizes, colours, type faces and weights, strokes and glows, the ground
(designed vs footage), the motion the frames imply, legibility and finish.
Images: [LIST]
Score each device 0-10 (10 = indistinguishable style, 8 = a viewer would say "same channel", 5 = same idea but clearly
different, 2 = unrelated). For a device under 8 list concrete fixes in kit.js terms (px, hex, face, seconds, the element
to add or remove).
Return ONE JSON object and nothing else:
{"devices": {"<type>": {"score": 0-10, "problems": ["..."], "fixes": ["..."]}}, "overall": "one sentence"}"""

FIX_BRIEF = """# Improve the copied kit — round [ROUND] of [ROUNDS]

build/kit/ (kit.json + kit.js) copies the reference style described in learned/STYLE_SPEC.json (KIT_BRIEF.md has the
contract). A critic put every scene type beside the reference — build/compare_<type>.jpg, LOOK at them — and scored it:
[SCORES]
[BASH]
Fix the types under [PASS] — the biggest gaps first — by editing build/kit/kit.js (and kit.json when a field, a
duration or a font must change). Leave the types that passed as they are — and shared code (figures, glow helpers,
grounds, easing) is used by passed types too: change it only when their frames still look right afterwards. After
every change run `[CHECK] build/kit[TYPES_ARG]` and LOOK at the new frames in build/kit_check/ next to the reference row of
build/compare_<type>.jpg; keep going while the budget lasts.[TYPES_END] Your budget is [MINUTES] minutes; the kit must work
whenever it ends.
End with one line: RESULT {"fixed": ["<type>", ...], "notes": "..."}"""


CRITIC_PREV = """
These sheets have THREE rows: the reference, our PREVIOUS version (the score you gave it is in the list) and our NEW
version. Score the NEW version. A device whose new frames look the same as the previous ones keeps its previous score;
move a score only for a change you can see (better or worse)."""


def critic_kit(job: Job, sheets: dict, prev: dict = None) -> dict:
    """{type: {score, problems, fixes}} from vision calls over the compare sheets (5 a call). `prev` = the last round's
    scores: the sheets then carry the previous version too and the critic scores the change (less noise)."""
    mv = engine()
    out = {}
    items = list(sheets.items())
    parts = [items[i:i + 5] for i in range(0, len(items), 5)]

    def ask_part(part):
        lst = "; ".join(f"image {k + 1} = {t}" + (f" (previous version scored {prev[t]})" if prev and prev.get(t) is not None
                                                   else "") for k, (t, _) in enumerate(part))
        ask = CRITIC_KIT.replace("[LIST]", lst) + (CRITIC_PREV if prev else "")
        try:
            return mv.claude_vision(ask, [str(p) for _, p in part], max_tokens=4000)
        except (Exception, SystemExit) as e:                        # noqa: BLE001
            job.log("Verify: Claude's comparison did not answer this time — those graphics stay unscored this round")
            detail(job, f"verify: the critic failed — {type(e).__name__}: {str(e)[:300]}")
            return ""
    if fast("CRITIC") and len(parts) > 1:                           # the calls side by side (one ~1-2 min each)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(4, len(parts))) as ex:
            raws = list(ex.map(ask_part, parts))
    else:
        raws = [ask_part(part) for part in parts]
    for part, raw in zip(parts, raws):
        got = json_in(raw, "devices").get("devices") or {}
        for t, _ in part:
            v = got.get(t) if isinstance(got.get(t), dict) else {}
            try:
                sc = float(v.get("score"))
            except (TypeError, ValueError):
                sc = None
            out[t] = {"score": sc, "problems": [str(x)[:300] for x in v.get("problems") or []][:6],
                      "fixes": [str(x)[:300] for x in v.get("fixes") or []][:6]}
    return out


def _stats(scores: dict) -> tuple:
    vals = [v["score"] for v in scores.values() if isinstance(v.get("score"), (int, float))]
    return (round(sum(vals) / len(vals), 2) if vals else None), (min(vals) if vals else None)


REMOTE_NOTE = ("not measured — YouTube refused the download, so only YouTube's thumbnails of the video were seen; the "
               "graphics cannot be scored against them")


def verify(job: Job) -> dict:
    with stepped(job, "verify"):
        slug = job_slug(job)
        b = job.read().get("build") or {}
        spec = spec_of(job)
        if b.get("shape") == "map_world":
            res = verify_map(job, spec, slug)
        else:
            res = verify_kit(job, spec, slug, b.get("kit") or kit_name(slug))
        st = read_json(STYLES / f"{slug}.json")
        if st:
            cp = st.setdefault("copied", {})
            cp.update(fidelity=res.get("fidelity"), fidelity_devices=res.get("fidelity"),
                      fidelity_note=res.get("note") or "", remote=bool(res.get("remote")))
            write_json(STYLES / f"{slug}.json", st)
        n = len(res.get("rounds") or [])
        prog(job, "verify", 1.0, (f"Graphics fidelity {res['fidelity']}/10 after {n} round{'s' if n != 1 else ''}"
                                  if res.get("fidelity") is not None else
                                  "Graphics rendered — " + (res.get("note") or "not scored")))
        return res


def _verify_state(job: Job, rounds: list, best: dict, **extra) -> dict:
    """job.json verify: {"fidelity", "note", "rounds", "best": {"round", "mean", "snap"}} — no other bare number
    at the top level (the API reads any number there as the score)."""
    v = {"fidelity": (best or {}).get("mean"), "rounds": rounds,
         "best": {k: best[k] for k in ("round", "mean", "snap") if k in best} if best else None}
    v.update(extra)
    job.update(verify=v)
    return v


def _resume_rounds(job: Job) -> tuple:
    """(rounds, best) of an earlier, unfinished verify of this kit: the rounds whose snapshot still exists. A Resume
    goes on from the next round; the snapshots of finished rounds are never overwritten."""
    v = job.read().get("verify") or {}
    rounds, best = [], None
    for rd in v.get("rounds") or []:
        try:
            r = int(rd.get("round"))
        except (TypeError, ValueError, AttributeError):
            break
        snap = job.dir / "build" / "verify" / f"r{r}" / "kit"
        if r != len(rounds) + 1 or not (snap / "kit.js").is_file():
            break
        rounds.append(rd)
        if rd.get("mean") is not None and (best is None or rd["mean"] > best["mean"]):
            best = {"round": r, "mean": rd["mean"], "snap": str(snap)}
    return rounds, best


def verify_kit(job: Job, spec: dict, slug: str, kit: str) -> dict:
    gk = job.dir / "build" / "kit"
    R = int(os.environ.get("STYLECOPY_ROUNDS") or ROUNDS.get(job.depth, 3))
    media = test_media(job.dir)
    label = read_json(gk / "kit.json").get("label") or kit
    if is_remote(job):
        return verify_kit_remote(job, spec, slug, kit, gk, media)
    rounds, best = _resume_rounds(job)
    if rounds:
        job.log(f"Verify: carrying on after round {len(rounds)} (its scores and snapshot are kept)")
        last = rounds[-1]
        if (last.get("min") is not None and last["min"] >= PASS) or len(rounds) >= R or \
                (plateau(rounds) and not last.get("fixed")):
            return _finish_kit_verify(job, gk, slug, rounds, best)
        if not last.get("fixed"):
            # the fix session of that round was cut off: the kit in build/kit may be half-edited — it is scored in
            # the next round like any other version, and `best` still points at the finished snapshots
            detail(job, f"verify: the round-{len(rounds)} fix session did not finish; its edits are scored next")
            try:
                fix_kit_manifest(gk, kit, label, names_to_scrub(job))   # the manifest it may have left half-edited
            except (OSError, ValueError, TypeError) as e:
                detail(job, f"verify: manifest repair after the cut-off fix failed — {e}")
    for r in range(len(rounds) + 1, R + 1):
        rd = job.sub("build", "verify", f"r{r}")
        prog(job, "verify", (r - 1) / R, f"Verify round {r}/{R}: rendering every scene type")
        chk = reused_check(job, gk) if r == 1 else None
        if chk:
            detail(job, "verify round 1: build's own Chromium check of this very kit is reused (no second render)")
            fr = rd / "frames"
            shutil.rmtree(fr, ignore_errors=True)
            fr.mkdir(parents=True, exist_ok=True)
            for t, res in chk["types"].items():                  # into this round's folder (the next round's "before")
                res["frames"] = [str(shutil.copy2(f, fr / f"{t}_{i}{Path(f).suffix}"))
                                 for i, f in enumerate(res.get("frames") or [])]
        else:
            chk = kit_check(gk, rd / "frames", media, job.dir)
        if not chk.get("browser"):                  # the machine lock was busy (another render): wait longer, once
            job.log("Verify: the graphics renderer is busy with another job — waiting for it")
            detail(job, f"verify: Chromium busy ({chk.get('why')})")
            os.environ["REFLEARN_LOCK_WAIT_S"] = "1800"
            chk = kit_check(gk, rd / "frames", media, job.dir)
            if not chk.get("browser"):
                job.log("Verify: no render possible now — the graphics are kept as built, unscored")
                break
        sheets = {}
        for t, res in (chk.get("types") or {}).items():
            if not res.get("frames"):
                continue
            title = f"{t} — round {r}" + (" — JS ERROR" if res.get("err") else "")
            before = [str(x) for x in sorted((job.dir / "build" / "verify" / f"r{r - 1}" / "frames").glob(f"{t}_*.jpg"))] \
                if r > 1 else None
            p = compare_sheet(ref_for(job, spec, t), res["frames"], rd / f"compare_{t}.jpg", title, prev=before or None)
            shutil.copy2(p, job.dir / "build" / f"compare_{t}.jpg")
            sheets[t] = p
        kept = unchanged_scores(job, rounds, r, sheets, chk)
        for t in kept:
            sheets.pop(t, None)
        if kept:
            detail(job, f"verify round {r}: {len(kept)} graphics look exactly as in round {r - 1} and keep their "
                        f"scores ({', '.join(sorted(kept))})")
        prog(job, "verify", (r - 0.6) / R, f"Verify round {r}/{R}: Claude compares {len(sheets)} graphics with the reference")
        scores = critic_kit(job, sheets, prev=(rounds[-1]["scores"] if rounds else None)) if sheets else {}
        scores.update(kept)
        for t in chk.get("bad") or []:
            scores[t] = {"score": 0.0, "problems": ["does not render"], "fixes": []}
        mean, low = _stats(scores)
        snap = rd / "kit"
        shutil.rmtree(snap, ignore_errors=True)
        shutil.copytree(gk, snap)
        rounds.append({"round": r, "mean": mean, "min": low, "scores": {t: v["score"] for t, v in scores.items()},
                       "bad": chk.get("bad") or [], "renderer": "chromium" if chk.get("browser") else "mock",
                       "notes": {t: {"problems": v.get("problems") or [], "fixes": v.get("fixes") or []}
                                 for t, v in scores.items() if (v.get("score") or 0) < PASS},
                       "kept": sorted(kept)})
        if mean is not None and (best is None or mean > (best.get("mean") or -1)):
            best = {"round": r, "mean": mean, "snap": str(snap)}
        _verify_state(job, rounds, best)
        job.log(f"Verify round {r}: {mean}/10 on average, lowest {low}/10")
        detail(job, f"verify round {r}: " + ", ".join(f"{t} {v['score']}" for t, v in scores.items()))
        if (low is not None and low >= PASS) or r == R:
            break
        if plateau(rounds):
            job.log(f"Verify: round {r}'s fixes lifted the average by less than {PLATEAU_GAIN:g} — no more rounds "
                    f"(the best version, round {best['round']}, is kept)")
            break
        weak = {t: v for t, v in scores.items() if (v.get("score") or 0) < PASS}
        txt = "\n".join(f"- {t}: {v.get('score')}/10 — problems: {'; '.join(v['problems'])} — fixes: {'; '.join(v['fixes'])}"
                        for t, v in sorted(weak.items(), key=lambda kv: kv[1].get("score") or 0))
        txt += "\n" + "\n".join(f"- {t}: {v.get('score')}/10 (passed — leave it)" for t, v in scores.items() if t not in weak)
        minutes = float(os.environ.get("STYLECOPY_FIX_MIN") or
                        (FIX_MIN_FAST if fast("FIX_BUDGET") else FIX_MIN).get(job.depth, 14))
        if (job.read().get("build") or {}).get("kit_agent", {}).get("split"):
            txt += ("\n(kit.js is joined from the designers' parts: each part sits in its own `(function () { … })()` "
                    "scope and owns the types listed in __KIT_OWNER at the end — fix a type inside the part that owns "
                    "it, and keep the joining lines as they are.)")
        brief = (_types_tip(FIX_BRIEF).replace("[ROUND]", str(r)).replace("[ROUNDS]", str(R)).replace("[SCORES]", txt)
                 .replace("[PASS]", f"{PASS:g}").replace("[CHECK]", CHECK_CMD).replace("[MINUTES]", f"{minutes:.0f}")
                 .replace("[BASH]", BASH_NOTE))
        run_agent(job, brief, minutes, f"fix{r}", step="verify", frac=((r - 0.5) / R, r / R))
        fix_kit_manifest(gk, kit, label, names_to_scrub(job))
        rounds[-1]["fixed"] = True                  # this round's fix session ended (a Resume scores its edits)
        _verify_state(job, rounds, best)
    return _finish_kit_verify(job, gk, slug, rounds, best)


def same_frames(a: list, b: list, tol: float = 1.5) -> bool:
    """Do two renders of a type show the same pictures (mean grey difference under `tol` on 160x90 thumbnails)?"""
    if not a or len(a) != len(b):
        return False
    try:
        import numpy as np
        from PIL import Image
        for x, y in zip(sorted(a), sorted(b)):
            ia = np.asarray(Image.open(x).convert("L").resize((160, 90)), dtype=np.float32)
            ib = np.asarray(Image.open(y).convert("L").resize((160, 90)), dtype=np.float32)
            if float(np.abs(ia - ib).mean()) >= tol:
                return False
        return True
    except (OSError, ValueError, ImportError):
        return False


def unchanged_scores(job: Job, rounds: list, r: int, sheets: dict, chk: dict) -> dict:
    """FAST CRITIC_CHANGED: {type: last round's score + notes} for every type whose frames are the same pictures as in
    the round before — the critic is asked only about what a fix changed (fewer calls, and an untouched device no
    longer drifts between rounds on the critic's noise)."""
    if r < 2 or not rounds or not fast("CRITIC_CHANGED"):
        return {}
    last = rounds[-1]
    prev_dir = job.dir / "build" / "verify" / f"r{r - 1}" / "frames"
    out = {}
    for t in sheets:
        sc = (last.get("scores") or {}).get(t)
        if sc is None or t in (chk.get("bad") or []):
            continue
        now = [str(f) for f in ((chk.get("types") or {}).get(t) or {}).get("frames") or []]
        before = [str(f) for f in prev_dir.glob(f"{t}_*.jpg") if re.fullmatch(rf"{re.escape(t)}_\d+", f.stem)]
        if same_frames(now, before):
            note = (last.get("notes") or {}).get(t) or {}
            out[t] = {"score": sc, "problems": list(note.get("problems") or []), "fixes": list(note.get("fixes") or []),
                      "kept": True}
    return out


def plateau(rounds: list) -> bool:
    """FAST PLATEAU: the last fix session (between the last two scored rounds) gained less than PLATEAU_GAIN on the
    average over every round before it — another session of the same kind is unlikely to move it."""
    if not fast("PLATEAU") or len(rounds) < 2:
        return False
    last, before = rounds[-1].get("mean"), [r.get("mean") for r in rounds[:-1] if r.get("mean") is not None]
    if last is None or not before:
        return False
    return last - max(before) < PLATEAU_GAIN


def _finish_kit_verify(job: Job, gk: Path, slug: str, rounds: list, best: dict) -> dict:
    if best and rounds and best["round"] != rounds[-1]["round"]:
        job.log(f"Verify: round {best['round']} scored best ({best['mean']}/10) — keeping that version")
    if best and Path(best["snap"]).is_dir():
        for f in Path(best["snap"]).iterdir():
            if f.is_file():
                shutil.copy2(f, gk / f.name)
    install_kit(gk, slug)
    v = _verify_state(job, rounds, best)
    return {"rounds": rounds, "best": (best or {}).get("round"), "fidelity": v["fidelity"]}


def verify_kit_remote(job: Job, spec: dict, slug: str, kit: str, gk: Path, media: dict) -> dict:
    """Remote mode: no frame of the reference's graphics exists here, so nothing can be scored — the kit is rendered
    once (it must work), the compare sheets show YouTube's own frames above ours for the user to look at, and the
    fidelity stays null with the reason. No critic, no fix rounds (they would act on noise)."""
    rd = job.sub("build", "verify", "r1")
    prog(job, "verify", 0.1, "Rendering every graphic once (the reference could not be downloaded, so it is not scored)")
    chk = kit_check(gk, rd / "frames", media, job.dir)
    refs = thumb_frames(job)
    for t, res in (chk.get("types") or {}).items():
        if res.get("frames"):
            p = compare_sheet(refs, res["frames"], rd / f"compare_{t}.jpg",
                              f"{t} — reference row = YouTube's frames of the video (the graphics were not downloadable)")
            shutil.copy2(p, job.dir / "build" / f"compare_{t}.jpg")
    install_kit(gk, slug)
    rounds = [{"round": 1, "mean": None, "min": None, "scores": {}, "bad": chk.get("bad") or [],
               "renderer": "chromium" if chk.get("browser") else "mock", "remote": True}]
    _verify_state(job, rounds, None, note=REMOTE_NOTE, remote="yes")
    job.log("Verify: graphics rendered; not scored — " + REMOTE_NOTE.split(" — ", 1)[1])
    return {"rounds": rounds, "best": None, "fidelity": None, "note": REMOTE_NOTE, "remote": True}


CRITIC_MAP = """Two rows: the top row is a REFERENCE map video, the bottom row is our map engine rendering a DIFFERENT place
in a preset copied from it (the geography, labels and stickers differ on purpose). Judge only the map LOOK: the ocean
colour and its shallow-shelf band, the land colours by elevation, relief shading strength, borders (colour, width),
the overall saturation / contrast / brightness, the vignette, and (if both rows show one) the "past" parchment skin.
[COLUMNS]
Our current colour targets: [TARGETS]
Target keys: "ocean" / "land" = the colour (today) skin, "sepia_ocean" / "sepia_land" = the parchment skin.
Score 0-10 (10 = the same map look, 8 = a viewer would say "same channel", 5 = same idea but clearly different).
Return ONE JSON object and nothing else:
{"score": 0-10, "problems": ["..."], "adjust": {"ocean": "#hex", "land": "#hex", "sepia_land": "#hex",
 "sepia_ocean": "#hex", "border": "#hex", "sat": 0.5-1.5, "contrast": 0.7-1.4, "bright": -0.15-0.15,
 "vignette": 0-0.9}}
In "adjust" give ONLY what should change: the colour our map should average to (a mid-tone of that surface in the
reference), not a correction amount. Leave out what already matches."""


def _render_probe(job: Job, tl: Path, times: list, out: Path, minutes: float = 15.0) -> list:
    """build_map stills in a child process (its own session: Stop kills it; the GPU lock lives in render.py)."""
    cmd = nice_cmd() + [sys.executable, "-m", "stylecopy.build_map", "stills", str(tl), str(out)] + \
        [f"{t:.2f}" for t in times]
    logf = out / "probe.log"
    out.mkdir(parents=True, exist_ok=True)
    with open(logf, "w", encoding="utf-8") as lf:
        proc = subprocess.Popen(cmd, cwd=str(FR), stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    t0 = time.time()
    while proc.poll() is None:
        if job.read().get("stop"):
            _killpg(proc)
            raise Stopped()
        if time.time() - t0 > minutes * 60:
            _killpg(proc)
            break
        time.sleep(2)
    txt = logf.read_text(encoding="utf-8", errors="replace") if logf.is_file() else ""
    got = json_in("\n".join(l for l in txt.splitlines() if l.startswith("{")), "stills").get("stills") or []
    if not got:
        job.log("Verify: the map test render failed (details in log.txt)")
        detail(job, "verify: probe render failed — " + " | ".join(txt.strip().splitlines()[-3:])[:600])
    return [p for p in got if Path(p).is_file()]


def _apply_adjust(tg: dict, adj: dict) -> dict:
    tg = json.loads(json.dumps(tg))
    cols, post = tg.setdefault("colours", {}), tg.setdefault("post", {})
    for k in ("ocean", "land", "sepia_land", "sepia_ocean", "border"):
        v = str((adj or {}).get(k) or "")
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
            cols[k] = v.upper()
    for k, (lo, hi) in build_map.POST_KEYS.items():
        try:
            if k in (adj or {}):
                cur = float(post.get(k, {"vignette": 0.28, "sat": 1.0, "contrast": 1.0}.get(k, 0.0)))
                step = 0.1 if k in ("vignette", "sat", "contrast") else 0.05     # a model's nudge, never a jump
                post[k] = round(max(lo, min(hi, max(cur - step, min(cur + step, float(adj[k]))))), 3)
        except (TypeError, ValueError):
            pass
    return tg


def locate_frames(job: Job, refs: list) -> list:
    """[{file, skin, lon, lat, span_km}] — where on Earth up to 4 colour + 4 sepia reference frames are (one vision
    call, cached in build/map_locate.json) so the probe can show the same place."""
    cache = job.dir / "build" / "map_locate.json"
    got = read_json(cache, [])
    if isinstance(got, list) and got:
        return [g for g in got if Path(g.get("file", "")).is_file()]
    by = {"colour": [], "sepia": []}
    for p in refs:
        by[build_map.skin_of(p)].append(p)
    pick = []
    for sk in ("colour", "sepia"):
        rows = by[sk]
        step = max(1, len(rows) // 4)
        pick += [(p, sk) for p in rows[::step][:4]]
    if not pick:
        return []
    lst = ", ".join(f"image {i + 1}" for i in range(len(pick)))
    try:
        raw = engine().claude_vision(build_map.LOCATE_PROMPT.replace("[LIST]", lst), [p for p, _ in pick],
                                     max_tokens=2000)
    except (Exception, SystemExit) as e:                            # noqa: BLE001
        job.log("Verify: could not place the reference maps on the globe — comparing by skin instead")
        detail(job, f"verify: locating the reference maps failed — {type(e).__name__}: {str(e)[:300]}")
        return []
    out = []
    for row in json_in(raw, "frames").get("frames") or []:
        try:
            i = int(row.get("image")) - 1
            if 0 <= i < len(pick) and row.get("sure", True) and -180 <= float(row["lon"]) <= 180 \
                    and -80 <= float(row["lat"]) <= 80 and float(row.get("span_km") or 0) > 0:
                out.append({"file": pick[i][0], "skin": pick[i][1], "lon": float(row["lon"]),
                            "lat": float(row["lat"]), "span_km": float(row["span_km"])})
        except (TypeError, ValueError, KeyError):
            continue
    write_json(cache, out)
    job.log(f"Verify: {len(out)} reference maps placed on the globe")
    detail(job, f"verify: {len(out)} reference map frames located (" +
            "; ".join(f"{o['skin']} {o['lon']:.0f},{o['lat']:.0f} {o['span_km']:.0f} km" for o in out) + ")")
    return out


def verify_map(job: Job, spec: dict, slug: str) -> dict:
    pre = read_json(job.dir / "build" / "map_preset.json")
    if pre.get("engine") != "terra":
        note = "not measured — a MERIDIAN map style draws satellite imagery, it has no colour fit to score"
        _verify_state(job, [], None, note=note)
        return {"rounds": [], "best": None, "fidelity": None, "note": note}
    R = int(os.environ.get("STYLECOPY_ROUNDS") or ROUNDS.get(job.depth, 3))
    if is_remote(job):
        note = ("not measured — YouTube refused the download, so no frame of the reference map is on this computer "
                "to compare the colours with")
        _verify_state(job, [], None, note=note, remote="yes")
        job.log("Verify: the map colours stay as fitted — " + note.split(" — ", 1)[1])
        return {"rounds": [], "best": None, "fidelity": None, "note": note, "remote": True}
    refs = ref_frames(job, 24)
    located = locate_frames(job, refs)
    tg = ((pre.get("cfg") or {}).get("fit") or {}).get("targets") or {"colours": {}, "post": {}}
    rounds, best = [], None
    for r in range(1, R + 1):
        rd = job.sub("build", "verify", f"r{r}")
        world = build_map.terra_world(tg)
        prog(job, "verify", (r - 1) / R, f"Verify round {r}/{R}: rendering the map preset beside the reference")
        rrow, orow, skins = [], [], []
        if located:
            for tl, times, rf in build_map.matched_probes(world, located, rd):
                sk = "colour" if "colour" in tl.stem else "sepia"
                st = _render_probe(job, tl, times, rd / sk)
                rrow, orow, skins = rrow + rf[:len(st)], orow + st, skins + [sk] * len(st)
        else:
            tl, times = build_map.probe_timeline(world, rd)
            rrow, orow, skins = build_map.paired(refs, _render_probe(job, tl, times, rd))
        if not orow:
            break
        sheet = compare_sheet(rrow, orow, rd / "compare_map.jpg",
                              f"map look — round {r}" + (f" — columns: {', '.join(skins)}" if skins else ""))
        shutil.copy2(sheet, job.dir / "build" / "compare_map.jpg")
        cols = (f"The columns are paired by skin, left to right: {', '.join(skins)} (colour = today, blue sea; sepia = "
                "the parchment past)" + (", and each pair shows the SAME place; our row is drawn on a coarse world "
                                         "map wider than the reference, so ignore relief sharpness and detail" if located else "") +
                ". Judge each skin only against the reference columns of the same skin. Flat red / yellow country "
                "fills, stickers, characters and labels in the reference are devices, not the map's land colour.")
        try:
            raw = engine().claude_vision(CRITIC_MAP.replace("[TARGETS]", json.dumps(tg)).replace("[COLUMNS]", cols),
                                         [str(sheet)], max_tokens=2500)
        except (Exception, SystemExit) as e:                        # noqa: BLE001
            job.log("Verify: Claude's comparison did not answer this time — this round stays unscored")
            detail(job, f"verify: the critic failed — {type(e).__name__}: {str(e)[:300]}")
            raw = ""
        crit = json_in(raw, "score")
        try:
            score = float(crit.get("score"))
        except (TypeError, ValueError):
            score = None
        rounds.append({"round": r, "mean": score, "min": score, "scores": {"map": score},
                       "problems": [str(x)[:200] for x in crit.get("problems") or []][:6], "targets": tg,
                       "matched": bool(located)})
        job.log(f"Verify round {r}: map look {score}/10")
        detail(job, f"verify round {r}: map look {score}/10 — " + "; ".join(rounds[-1]["problems"])[:600])
        if score is not None and (best is None or score > best["mean"]):
            best = {"round": r, "mean": score, "world": world, "targets": tg}
        _verify_state(job, rounds, best)
        if (score is not None and score >= PASS) or r == R:
            break
        # the critic may nudge the border, the vignette and the overall saturation (±0.1 a round); the surface
        # colours move by measurement on the same places, each column measured as the skin it was rendered in
        adj = {k: v for k, v in (crit.get("adjust") or {}).items() if k in ("border", "vignette", "sat")}
        if located:                                         # colours from measurement on the same places
            tg, seen = build_map.measured_adjust(tg, rrow, orow, skins=skins)
            rounds[-1]["measured"] = seen
            detail(job, "verify: measured surfaces (reference vs ours) " + json.dumps(seen))
        else:                                               # different places: the critic's colour reading only
            adj = crit.get("adjust") or {}
        tg = _apply_adjust(tg, adj)
    if best:
        p = STYLES / f"{slug}.json"
        st = read_json(p)
        tcfg = (st.get("look") or {}).get("terra")
        if isinstance(tcfg, dict):
            tcfg["world"] = best["world"]
            tcfg["fit"] = {"targets": best["targets"], "round": best["round"], "score": best["mean"]}
            write_json(p, st)
    v = _verify_state(job, rounds, best)
    return {"rounds": rounds, "best": (best or {}).get("round"), "fidelity": v["fidelity"]}


# ── publish ────────────────────────────────────────────────────────────────────────────────────────────────────────
BIG = ("frames", "build/refstills", "build/validate", "build/kit_check", "sample/out", "sample/work")


def publish(job: Job) -> dict:
    with stepped(job, "publish"):
        slug = job_slug(job)
        p = STYLES / f"{slug}.json"
        st = read_json(p)
        if not st:
            raise RuntimeError(f"styles/{slug}.json is missing")
        d = job.read()
        smp = d.get("sample") or {}
        ok = bool(smp.get("ok")) and (FR / "samples" / f"{slug}.mp4").is_file()
        ver = d.get("verify") or {}
        # the published fidelity measures what the user gets: the finished sample beside the reference (sample.py
        # score_sample); the graphics-only verify score stays beside it; neither -> null with the reason
        whole = smp.get("fidelity") if isinstance(smp.get("fidelity"), (int, float)) else None
        dev = ver.get("fidelity") if isinstance(ver.get("fidelity"), (int, float)) else None
        fid = whole if whole is not None else dev
        note = smp.get("fidelity_note") if whole is not None else (ver.get("note") or "")
        if fid is None and not note:
            note = "not measured"
        st["draft"] = not ok
        st.setdefault("copied", {}).update({"state": "ready" if ok else "draft", "published": round(time.time(), 1),
                                            "fidelity": fid, "fidelity_devices": dev, "fidelity_sample": whole,
                                            "fidelity_note": note or "", "remote": is_remote(job)})
        write_json(p, st)
        shipignore(slug)
        freed = clean(job)
        job.update(style=slug, state="done", progress=1.0, fidelity=fid)
        job.log(f"Style '{slug}' is {'ready' if ok else 'a draft (the sample did not render)'}"
                + (f" — fidelity {fid}/10" if fid is not None else "") + f"; {freed / 1e6:.0f} MB of working files deleted")
        return {"style": slug, "ready": ok, "fidelity": fid}


def shipignore(slug: str) -> None:
    """A copied style is the user's own (and learned from someone else's video): its files never go into a Frontier
    release (.shipignore, append-only; learned/ is already listed there)."""
    slug = valid_slug(slug)
    f = FR / ".shipignore"
    if not f.is_file():
        return
    have = set(f.read_text(encoding="utf-8").splitlines())
    new = [x for x in (f"styles/{slug}.json", f"samples/{slug}.mp4", f"assets/styles/{slug}.jpg") if x not in have]
    if new:
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(("" if f.read_text(encoding="utf-8").endswith("\n") else "\n")
                     + f"# style copier: '{slug}' (a copied style)\n" + "\n".join(new) + "\n")


def clean(job: Job, keep_ref: bool = False) -> int:
    """Delete what the job no longer needs (frame windows, test frames, the sample's working folder, the reference
    video itself); the sheets, compare images, learned/ and the logs stay. Returns bytes freed."""
    freed = 0
    paths = [job.dir / x for x in BIG]
    if not keep_ref:
        paths += [job.dir / "ref" / "ref.mp4", job.dir / "ref" / "audio.wav"]
    for v in (job.dir / "build" / "verify").glob("r*") if (job.dir / "build" / "verify").is_dir() else []:
        paths += [v / "frames", v / "kit_check"]
    for pth in paths:
        if not pth.exists():
            continue
        if pth.is_dir():
            freed += sum(f.stat().st_size for f in pth.rglob("*") if f.is_file())
            shutil.rmtree(pth, ignore_errors=True)
        else:
            freed += pth.stat().st_size
            pth.unlink(missing_ok=True)
    return freed


def unpublish(slug: str) -> list:
    """Take a COPIED style out of the library (styles/<slug>.json, samples/<slug>.mp4, assets/styles/<slug>.jpg,
    learned/copies/<slug>/) into the Trash on a Mac (~/.Trash), else ~/.frontier/stylecopy/_unpublished/ — never a
    shipped style (it must carry a "copied" block). Returns where each file went."""
    slug = valid_slug(slug)
    st = read_json(STYLES / f"{slug}.json")
    if not isinstance(st.get("copied"), dict):
        raise RuntimeError(f"styles/{slug}.json is not a copied style")
    trash = Path.home() / ".Trash"
    if not trash.is_dir():
        from stylecopy.job import ROOT
        trash = ROOT / "_unpublished"
    dst = trash / f"stylecopy-{slug}-{time.strftime('%m%d-%H%M%S')}"
    moved = []
    for src in (STYLES / f"{slug}.json", FR / "samples" / f"{slug}.mp4", FR / "assets" / "styles" / f"{slug}.jpg",
                COPIES / slug):
        if src.exists():
            dst.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst / src.name))
            moved.append(str(dst / src.name))
    return moved


def main(argv: list) -> int:
    if argv[:1] == ["check"] and len(argv) >= 2:
        return check_cli(argv[1:])
    if argv[:1] == ["unpublish"] and len(argv) >= 2:
        print(json.dumps(unpublish(argv[1]), indent=1))
        return 0
    if len(argv) >= 2 and argv[0] in ("build", "verify", "publish"):
        job = Job(argv[1])
        fn = {"build": build, "verify": verify, "publish": publish}[argv[0]]
        print(json.dumps(fn(job), indent=1, ensure_ascii=False, default=str))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
