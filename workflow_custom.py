"""workflow_custom.py — Workflows → "Custom step (Claude Code)": a block that does what its prompt says.

The person writes what the step should do, the way they would write to Claude Code ("post the video's link to my
Telegram channel", "rewrite the title the way MrBeast would", "stop today's run when the idea is about sport"). On every
run the signed-in Claude Code CLI (`claude -p`, the login Frontier's claudecode provider uses: no API bill on a plan)
gets that prompt, what the block before it handed on (as JSON) and the Frontier folder as its working directory.

Its answer's last line `RESULT {...}` is merged into what goes on to the next block, so a custom step fits anywhere
in a chain: everything it was handed passes through unless it changes it. `RESULT {"stop": "why"}` ends the run at
this step (the blocks after it are skipped and the run shows why).

What Claude may do (the block's "Claude may" field):
    work     read, write files and run commands, without asking (the default: nobody is there to ask)
    read     read files and the web only (Read, Glob, Grep, WebFetch, WebSearch)
    answer   think and answer only, no tools
A step that runs past its time limit is stopped. Its whole answer is kept in
~/.frontier/workflows/custom/<run>-<node>.txt; the step's note shows the first line.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

import workflows as wf
from workflows import StepError

HERE = Path(__file__).resolve().parent
BLOCK = "custom.claude"
TOOLS = {
    "work": ["--tools", "default", "--permission-mode", "acceptEdits",
             "--allowedTools", "Bash Read Write Edit Glob Grep WebFetch WebSearch"],
    "read": ["--tools", "Read,Glob,Grep,WebFetch,WebSearch", "--allowedTools", "Read Glob Grep WebFetch WebSearch"],
    "answer": ["--tools", ""],
}
FRAME = """You are one step of a Frontier workflow. Frontier is the YouTube video tool in {here}; the workflow runs by
itself (nobody is watching, nobody can answer a question — decide and act).

The block before this step handed on (JSON):
{inp}

YOUR TASK:
{prompt}

When you are done, end your answer with exactly one line:
RESULT {{...}}
— a JSON object with the values to hand on to the next block (they replace the ones above with the same name, e.g.
{{"title": "a better title"}}), or RESULT {{}} when nothing changes, or RESULT {{"stop": "the reason"}} to end today's
run here."""


def claude_exe() -> str:
    found = shutil.which("claude")
    if not found:
        for cand in ("/opt/homebrew/bin/claude", "/usr/local/bin/claude", str(Path.home() / ".local/bin/claude"),
                     str(Path.home() / ".claude/local/claude"),
                     os.path.expandvars(r"%USERPROFILE%\.local\bin\claude.exe")):
            if os.access(cand, os.X_OK):
                found = cand
                break
    if not found:
        raise StepError("Claude Code is not installed on this computer (the `claude` command) — a custom step needs it.")
    return found


def parse(text: str) -> dict:
    """The last `RESULT {...}` line of an answer as a dict ({} when there is none or it is not an object)."""
    for ln in reversed((text or "").strip().splitlines()):
        m = re.match(r"^\s*\**RESULT\**:?\s*(\{.*\})\s*$", ln)
        if m:
            try:
                d = json.loads(m.group(1))
            except ValueError:
                return {}
            return d if isinstance(d, dict) else {}
    return {}


def first_line(text: str) -> str:
    for ln in (text or "").strip().splitlines():
        ln = ln.strip().strip("#*").strip()
        if ln and not ln.startswith("RESULT"):
            return ln[:280]
    return ""


def _kill(proc) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (OSError, AttributeError):
        try:
            proc.kill()
        except OSError:
            pass


def run_claude(prompt: str, access: str, minutes: float, stop=None, cwd: Path = HERE) -> dict:
    """`claude -p` with this prompt; {"text", "cost", "error"}."""
    cmd = [claude_exe(), "-p", prompt, "--output-format", "json", "--no-session-persistence"] + \
        TOOLS.get(access, TOOLS["work"])
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)                   # the signed-in plan, not an API key someone left in .env
    proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", start_new_session=(os.name != "nt"))
    t0 = time.time()
    while proc.poll() is None:
        if stop is not None and stop.wait(1):
            _kill(proc)
            raise StepError("stopped")
        if stop is None:
            time.sleep(1)
        if time.time() - t0 > minutes * 60:
            _kill(proc)
            raise StepError(f"The custom step ran past its {minutes:g} minutes and was stopped.")
    out, err = proc.communicate()
    try:
        d = json.loads(out or "{}")
    except ValueError:
        d = {"result": out}
    text = str(d.get("result") or "")
    if proc.returncode != 0 or d.get("is_error"):
        why = text or ((err or "").strip().splitlines() or ["no answer"])[-1]
        raise StepError(f"Claude Code did not finish the step: {why[:300]}")
    return {"text": text, "cost": d.get("total_cost_usd")}


def _run(cfg: dict, inp: dict, ctx) -> dict:
    task = str(cfg.get("prompt") or "").strip()
    if not task:
        raise StepError("Write what this step should do (the “What should this step do?” box).")
    name = str(cfg.get("name") or "").strip() or "Custom step"
    shown = json.dumps({k: v for k, v in (inp or {}).items() if k != "note"}, ensure_ascii=False, indent=1)[:8000]
    prompt = FRAME.format(here=HERE, inp=shown, prompt=task)
    ctx.say(f"{name}: Claude Code is working on it…")
    got = run_claude(prompt, str(cfg.get("access") or "work"), float(cfg.get("minutes") or 10), stop=ctx.stop)
    text = got["text"]
    try:
        rid = (getattr(ctx, "run", None) or {}).get("id", "run")
        node = next((s.get("node") for s in (ctx.run.get("steps") or []) if s.get("state") == "running"
                     and s.get("type") == BLOCK), "step")
        keep = wf.ROOT / "custom" / f"{rid}-{node}.txt"
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text(f"# {name}\n\n## Prompt\n{prompt}\n\n## Answer\n{text}\n", encoding="utf-8")
    except Exception:                                    # noqa: BLE001 - keeping the answer is a courtesy
        pass
    res = parse(text)
    if res.get("stop"):
        raise StepError(f"{name} stopped the run: {str(res['stop'])[:300]}")
    out = {**{k: v for k, v in (inp or {}).items() if k != "note"}, **{k: v for k, v in res.items() if k != "note"}}
    out["note"] = f"{name}: {res.get('note') or first_line(text) or 'done'}"[:300]
    return out


def register(app=None, **ctx) -> None:
    wf.register_node(BLOCK, {
        "label": "Custom step (Claude Code)", "group": "Custom", "icon": "wand", "inputs": 1, "outputs": 1,
        "order": 10,
        "description": "Does what you write, every run: Claude Code (signed in on this computer) gets your prompt and "
                       "what the block before handed on — the title, the video, the YouTube link… — and works in the "
                       "Frontier folder. It can change what goes on to the next block, or stop the run.",
        "fields": [
            {"key": "name", "label": "Step name", "kind": "text", "default": "Custom step"},
            {"key": "prompt", "label": "What should this step do?", "kind": "textarea", "default": "",
             "hint": "Write it like a message to Claude Code, e.g. “Post the YouTube link to my Telegram channel "
                     "@mychannel” or “Make the title shorter and punchier, same language”."},
            {"key": "access", "label": "Claude may", "kind": "select", "default": "work", "options": [
                {"value": "work", "label": "Read, write files and run commands"},
                {"value": "read", "label": "Only read files and the web"},
                {"value": "answer", "label": "Only think and answer"}]},
            {"key": "minutes", "label": "Time limit (minutes)", "kind": "number", "default": 10, "min": 1, "max": 60},
        ]}, _run)
