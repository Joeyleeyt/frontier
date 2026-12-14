#!/usr/bin/env python3
"""linux/claudetoken.py — how Claude is connected on a Linux server, and until when.

    python linux/claudetoken.py status                     one line per fact (`sudo frontier status`)
    python linux/claudetoken.py save [--kind setup-token]  the token on stdin -> ~/.config/frontier/claude.env (0600)
    python linux/claudetoken.py test                       one tiny request through `claude -p`
    python linux/claudetoken.py mark-login                 Claude Code was signed in here with `claude auth login`

`claude setup-token` prints a token that lasts one year (code.claude.com/docs/en/authentication, "Generate a
long-lived token"), and nothing in the token says when it was made. So the day it is saved here goes beside it, in
claude-token.json (no secret in that file), and the year is counted from that day: `frontier status`, `frontier
doctor` and Frontier's Models & Keys page read it and warn 30 days before the end.

The token itself goes into claude.env as CLAUDE_CODE_OAUTH_TOKEN, a file only the frontier user can read. The
services load it (systemd EnvironmentFile), the frontier user's shell loads it (so `claude` works there too), and
Frontier's `claude -p` calls inherit it — make_video._cc_env drops ANTHROPIC_API_KEY for them, never this token.
Standard library only: `frontier` runs this before anything else is known to work.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOKEN_DAYS = 365            # `claude setup-token`: "a one-year OAuth token"
WARN_DAYS = 30
ENV_NAME = "CLAUDE_CODE_OAUTH_TOKEN"


def conf_dir() -> Path:
    return Path(os.environ.get("FRONTIER_CONF_DIR") or (Path.home() / ".config" / "frontier"))


def _meta_path() -> Path:
    return conf_dir() / "claude-token.json"


def _env_path() -> Path:
    return conf_dir() / "claude.env"


def _token_in_file() -> str:
    try:
        for line in _env_path().read_text(encoding="utf-8").splitlines():
            if line.startswith(ENV_NAME + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def _write_private(path: Path, text: str) -> None:
    """Write a file only its owner can read, without a moment in which it exists readable by others."""
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def info(today: _dt.date | None = None) -> dict:
    """{"kind": "setup-token" | "login" | "", "saved": "YYYY-MM-DD", "expires": "YYYY-MM-DD" | "", "days_left": int |
    None, "token": bool} — what is known about the Claude connection on this machine, without any secret."""
    today = today or _dt.date.today()
    try:
        meta = json.loads(_meta_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    out = {"kind": str(meta.get("kind") or ""), "saved": str(meta.get("saved") or ""),
           "expires": str(meta.get("expires") or ""), "days_left": None,
           "token": bool(os.environ.get(ENV_NAME) or _token_in_file())}
    if out["token"] and not out["kind"]:
        out["kind"] = "setup-token"              # a token someone put in claude.env by hand: its age is unknown
    if out["expires"]:
        try:
            out["days_left"] = (_dt.date.fromisoformat(out["expires"]) - today).days
        except ValueError:
            out["expires"] = ""
    return out


def note(i: dict | None = None) -> dict | None:
    """{"text": sentence, "level": "ok" | "warn" | "err", "expires": date} for a person, or None when Claude was not
    connected through this file (a Mac, or an API key only)."""
    i = i if i is not None else info()
    if i["kind"] == "setup-token" and i["token"]:
        if i["days_left"] is None:
            return {"text": "Claude token (claude setup-token) saved by hand — its end date is not known. Tokens last a "
                            "year: make a new one before then and save it with  sudo frontier claude-token.",
                    "level": "warn", "expires": ""}
        d = i["days_left"]
        if d < 0:
            return {"text": f"The Claude token ran out on {i['expires']}. On your own computer run  claude setup-token, "
                            "then on the server  sudo frontier claude-token.", "level": "err", "expires": i["expires"]}
        when = "today" if d == 0 else "tomorrow" if d == 1 else f"in {d} days"
        level = "warn" if d <= WARN_DAYS else "ok"
        tail = (" Make a new one now: claude setup-token on your computer, then  sudo frontier claude-token."
                if level == "warn" else "")
        return {"text": f"Claude token (claude setup-token, saved {i['saved']}) runs out on {i['expires']} — {when}.{tail}",
                "level": level, "expires": i["expires"]}
    if i["kind"] == "login":
        return {"text": f"Claude Code signed in on this server ({i['saved']}). The login renews itself; if a renewal "
                        "ever fails, Frontier says so — then  sudo frontier claude-token  is the steadier choice.",
                "level": "ok", "expires": ""}
    return None


def ui_note() -> dict | None:
    """What Frontier's Models & Keys page shows under Claude Code on Linux (features.capabilities)."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        return note()
    except Exception:                                       # noqa: BLE001 - a note is never worth an error page
        return None


def save(token: str, kind: str = "setup-token", today: _dt.date | None = None) -> dict:
    token = "".join(token.split())
    if not token.startswith("sk-ant-") or len(token) < 40:
        raise ValueError("that is not a Claude token (they start with sk-ant-)")
    today = today or _dt.date.today()
    _write_private(_env_path(), f"# written by `frontier claude-token` — keep this file to yourself\n{ENV_NAME}={token}\n")
    meta = {"kind": kind, "saved": today.isoformat(),
            "expires": (today + _dt.timedelta(days=TOKEN_DAYS)).isoformat() if kind == "setup-token" else ""}
    _write_private(_meta_path(), json.dumps(meta, indent=1) + "\n")
    return meta


def mark_login(today: _dt.date | None = None) -> None:
    """After `claude auth login` succeeded: remember it, unless a setup-token is what the services use."""
    if _token_in_file():
        return
    today = today or _dt.date.today()
    _write_private(_meta_path(), json.dumps({"kind": "login", "saved": today.isoformat(), "expires": ""}, indent=1) + "\n")


def claude_exe() -> str:
    found = shutil.which("claude")
    if not found:
        cand = Path.home() / ".local" / "bin" / "claude"
        found = str(cand) if os.access(cand, os.X_OK) else ""
    return found


def _claude_env() -> dict:
    """The environment Frontier's own `claude -p` calls run in: the subscription, never an API key."""
    env = dict(os.environ)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(k, None)
    tok = _token_in_file()
    if tok and not env.get(ENV_NAME):
        env[ENV_NAME] = tok
    return env


def auth_status(timeout: float = 30) -> dict:
    """`claude auth status` as JSON ({"loggedIn", "authMethod", ...}), or {"error": why}."""
    exe = claude_exe()
    if not exe:
        return {"error": "Claude Code is not installed for this user"}
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=timeout, env=_claude_env())
        d = json.loads(r.stdout or "{}")
        d["exit"] = r.returncode
        return d
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        return {"error": f"{type(e).__name__}: {str(e)[:120]}"}


def test(timeout: float = 120) -> tuple:
    """(ok, what happened): one tiny request the way Frontier makes them — `claude -p`, no tools, nothing saved."""
    exe = claude_exe()
    if not exe:
        return False, "Claude Code is not installed for this user (sudo bash linux/install.sh installs it)"
    try:
        # the prompt goes in on stdin: --tools takes a list, and a prompt after `--tools ""` would be read as a tool
        r = subprocess.run([exe, "-p", "--output-format", "text", "--no-session-persistence", "--tools", ""],
                           input="Reply with exactly the word OK and nothing else.",
                           capture_output=True, text=True, timeout=timeout, env=_claude_env())
    except subprocess.TimeoutExpired:
        return False, f"no answer within {timeout:.0f} s"
    except OSError as e:
        return False, str(e)[:200]
    out = (r.stdout or "").strip()
    # the whole answer must be the word: an error such as "token expired" contains "ok" too
    if r.returncode == 0 and re.fullmatch(r"\W*ok\W*", out, re.I):
        return True, "Claude answered"
    why = (out or (r.stderr or "").strip() or f"exit {r.returncode}").splitlines()
    return False, " / ".join(why[-3:])[:300]


def status_lines() -> list:
    i = info()
    lines = []
    n = note(i)
    if n:
        lines.append(("Claude    " if n["level"] == "ok" else "Claude !! ") + n["text"])
    a = auth_status()
    if a.get("error"):
        lines.append(f"Claude    {a['error']}")
    else:
        method = a.get("authMethod") or "none"
        human = {"oauth_token": "the token (CLAUDE_CODE_OAUTH_TOKEN)", "claude.ai": "a Claude login on this server",
                 "api_key": "an API key", "none": "NOT CONNECTED — sudo frontier claude-token"}.get(method, method)
        lines.append(f"Claude    Claude Code uses {human}")
    return lines


def main(argv: list) -> int:
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        for line in status_lines():
            print(line)
        return 0
    if cmd == "save":
        kind = argv[argv.index("--kind") + 1] if "--kind" in argv else "setup-token"
        try:
            meta = save(sys.stdin.read(), kind)
        except ValueError as e:
            print(f"Not saved: {e}.")
            return 1
        print(f"Saved. Counted from today, the token runs out on {meta['expires']}." if meta["expires"] else "Saved.")
        return 0
    if cmd == "test":
        ok, why = test()
        print(("  ok  " if ok else "  !!  ") + why)
        return 0 if ok else 1
    if cmd == "mark-login":
        if auth_status().get("authMethod") == "claude.ai":
            mark_login()
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
