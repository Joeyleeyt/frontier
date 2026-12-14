#!/usr/bin/env python3
"""linux/diskwatch.py — the disk alarm (the frontier-diskwatch timer runs it every 10 minutes).

Frontier itself pauses a render when the disk is nearly full (FRONTIER_WATCHDOG_MIN_DISK_GB, 12 GB) and goes on at
14 GB. What it cannot do on its own is make room, or tell you. This does both:
  - less than FRONTIER_DISK_WARN_GB free (default 30) on the disk the videos go to: the clean-up runs at once, for
    videos finished more than a day ago (linux/cleanup.py; FRONTIER_CLEANUP_DAYS=0 keeps it off);
  - still less after that: an alarm — in the log (journalctl -u frontier-diskwatch), in ~/.frontier/disk-alarm.txt,
    and on Telegram when Frontier's .env has TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID (the render farm's
    FARM_NOTIFY_TELEGRAM_* work too) — at most once every 6 hours.

    python linux/diskwatch.py            check now
    python linux/diskwatch.py --test     send a test alarm (to see that Telegram is set up)
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleanup  # noqa: E402

STATE = Path.home() / ".frontier" / "diskwatch.json"
ALARM = Path.home() / ".frontier" / "disk-alarm.txt"
REPEAT_S = 6 * 3600


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env", override=False)
    except ImportError:
        pass


def free_gb(p: Path) -> float:
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


def warn_gb() -> float:
    try:
        return float(cleanup._dotenv("FRONTIER_DISK_WARN_GB") or 30)
    except ValueError:
        return 30.0


def alarm(text: str, force: bool = False) -> list:
    """Say it everywhere that is set up; Telegram at most every REPEAT_S. Returns where it went."""
    STATE.parent.mkdir(parents=True, exist_ok=True)
    ALARM.write_text(time.strftime("%Y-%m-%d %H:%M ") + text + "\n", encoding="utf-8")
    print("ALARM: " + text, flush=True)
    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if not force and time.time() - float(st.get("last_alarm") or 0) < REPEAT_S:
        return ["log"]
    used = ["log"]
    try:
        from farm import notify
        used += notify.notify(f"Frontier on {socket.gethostname()}: disk almost full", text)
    except Exception as e:                                  # noqa: BLE001 - an alarm never fails the check
        print(f"(could not send it: {e})", flush=True)
    st["last_alarm"] = time.time()
    STATE.write_text(json.dumps(st), encoding="utf-8")
    return used


def main(argv: list) -> int:
    _load_env()
    if "--test" in argv:
        used = alarm("This is a test of Frontier's disk alarm — nothing is wrong.", force=True)
        print("sent to: " + ", ".join(used))
        return 0
    root = cleanup.output_root()
    need = warn_gb()
    disks = {root} | {Path.home()}
    low = {p: free_gb(p) for p in disks}
    worst = min(low.values())
    if worst >= need:
        if ALARM.exists():
            ALARM.unlink()
            print(f"disk fine again: {worst:.0f} GB free", flush=True)
        return 0
    days = cleanup.days_setting()
    if days > 0:
        print(f"{worst:.0f} GB free (< {need:.0f}): cleaning videos finished more than a day ago", flush=True)
        cleanup.main(["--apply", "--days", "1"])
        low = {p: free_gb(p) for p in disks}
        worst = min(low.values())
        if worst >= need:
            return 0
    where = ", ".join(f"{p}: {g:.0f} GB free" for p, g in sorted(low.items()))
    alarm(f"only {worst:.0f} GB free ({where}). Frontier pauses a render below 12 GB. Free space: delete finished "
          f"videos you have downloaded (they are in {root}), or run  sudo frontier cleanup --days 0.5 --apply")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
