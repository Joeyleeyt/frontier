"""Is anything generating on Fly? Run before a deploy (the GitHub "Deploy to Fly" button runs it first).

Asks each running machine of the two apps, through `flyctl machine exec`, what it is doing:
  - the video queue (/api/queue): a running or queued video, or `busy`;
  - the Mystery Engine (/api/mystery/films, helper only): a film queued, being written, being built, or waiting out
    Claude's usage limit (it goes on by itself, a restart would break it).
A stopped machine is idle: it only stops itself when nothing runs. A running machine that does not answer counts as
busy, so a deploy never goes ahead on a guess.

    python fly/pending.py                exit 0 = nothing generating, 1 = something is, 2 = could not tell
"""
from __future__ import annotations

import json
import subprocess
import sys

APPS = {"frontier-studio": ("queue",), "frontier-helper": ("queue", "mystery")}
PATHS = {"queue": "/api/queue", "mystery": "/api/mystery/films"}
MYSTERY_BUSY = ("queued", "writing", "building", "limit")


def fly(*args: str, timeout: int = 120) -> str:
    r = subprocess.run(["flyctl", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or f"flyctl {args[0]} failed")
    return r.stdout


def started(app: str) -> list[str]:
    return [m["id"] for m in json.loads(fly("machines", "list", "-a", app, "--json") or "[]")
            if m.get("state") == "started"]


def ask(app: str, mid: str, path: str) -> dict:
    out = fly("machine", "exec", mid, f"curl -s -m 20 http://127.0.0.1:7860{path}", "-a", app)
    i = out.find("{")
    if i < 0:
        raise RuntimeError(f"no answer from {path}")
    return json.JSONDecoder().raw_decode(out[i:])[0]


def busy(kind: str, d: dict) -> list[str]:
    """What is generating, one line each; [] when nothing is."""
    if kind == "queue":
        rows = [f"video {j.get('state')}: {j.get('title') or j.get('slug')}" for j in d.get("jobs") or []
                if j.get("state") in ("running", "queued")]
        return rows or (["the video queue says busy"] if d.get("busy") else [])
    return [f"Mystery film {f.get('state')}: {f.get('title') or f.get('id')}" for f in d.get("films") or []
            if f.get("state") in MYSTERY_BUSY]


def main() -> int:
    found, unsure = [], []
    for app, kinds in APPS.items():
        try:
            ids = started(app)
        except (RuntimeError, ValueError, subprocess.SubprocessError) as e:
            unsure.append(f"{app}: could not list its machines ({e})")
            continue
        if not ids:
            print(f"{app}: stopped, nothing running")
        for mid in ids:
            for kind in kinds:
                try:
                    rows = busy(kind, ask(app, mid, PATHS[kind]))
                except (RuntimeError, ValueError, subprocess.SubprocessError) as e:
                    unsure.append(f"{app} {mid}: {PATHS[kind]} did not answer ({e})")
                    continue
                found += [f"{app}: {r}" for r in rows]
                print(f"{app} {mid}: {PATHS[kind]} " + ("busy" if rows else "nothing generating"))
    for line in found + unsure:
        print("  ! " + line)
    if found:
        print("Something is generating. Not deploying: run the button again when it is done.")
        return 1
    if unsure:
        print("Could not tell whether something is generating. Not deploying: try again in a minute "
              "(or tick 'Deploy even if something is generating').")
        return 2
    print("Nothing is generating.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
