"""farm/notify.py — tell you a farm video has arrived (Frontier 6, plan item K4).

    notify("Your video is ready", "New Coke: ... is in output/documentary/")

Where it says it:
  * macOS: a Notification Centre banner (osascript). FARM_NOTIFY=0 turns it off.
  * Telegram, only when both FARM_NOTIFY_TELEGRAM_TOKEN and FARM_NOTIFY_TELEGRAM_CHAT are in .env (a bot of your own
    and your chat id; TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID are read too).
Never raises and never blocks for long: a notification is a courtesy, the video is already on disk.
"""

from __future__ import annotations

import os
import subprocess
import sys


def _platform() -> str:
    return sys.platform


def _osa_quote(text: str) -> str:
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _telegram_keys() -> tuple:
    token = (os.environ.get("FARM_NOTIFY_TELEGRAM_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat = (os.environ.get("FARM_NOTIFY_TELEGRAM_CHAT") or os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    return token, chat


def notify(title: str, text: str, say=None) -> list:
    """Send it everywhere that is set up. Returns the channels that took it (["macos", "telegram"])."""
    used = []
    if os.environ.get("FARM_NOTIFY", "1").strip() != "0" and _platform() == "darwin":
        try:
            script = f"display notification {_osa_quote(text[:240])} with title {_osa_quote(title[:80])}"
            r = subprocess.run(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=15)
            if r.returncode == 0:
                used.append("macos")
        except (OSError, subprocess.TimeoutExpired):
            pass
    token, chat = _telegram_keys()
    if token and chat:
        try:
            import requests
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              json={"chat_id": chat, "text": f"{title}\n{text}"[:4000]}, timeout=15)
            if r.status_code < 400:
                used.append("telegram")
            elif say:
                say(f"  (Telegram did not take the message: HTTP {r.status_code})")
        except Exception as e:                          # noqa: BLE001 - a courtesy, never an error
            if say:
                say(f"  (could not reach Telegram: {str(e)[:80]})")
    return used
