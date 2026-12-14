#!/usr/bin/env python3
"""xedit/variety.py — no two videos of a channel look the same (Robin 2026-10-22: "dělal custom na intra na každý
video, aby každý intro a videa nevypadaly stejně"): what each video of a channel opened with and which devices its film
bible led with are kept per channel (~/.frontier/xedit_variety.json, the last KEEP videos), so the next video opens
with another cold open and rotates its grammar's first choices — inside the channel's own identity (the same family,
brand and look groups; only the devices change).

    channel_of(job) -> str            run_spec.json "channel", else the job's style (a ✨ look: the channel it varies)
    recent(channel, n) -> [entry]     the channel's last videos, newest first:
                                      {t, title, opener, grammar: {beat: template}, motif, bookend}
    remember(channel, title, **kw)    one video's choices (a new plan of the same title replaces its entry)
    openers_before(channel, title)    the cold opens of the channel's last videos, this title left out
    rotate(cands, used) -> list       cands in their own order of preference, the ones the recent videos used moved
                                      behind, the least recently used of those first
XEDIT_VARIETY=0 turns it off (every video then takes the first choice again, as before 10-22).
"""
import json
import os
import threading
import time
from pathlib import Path

FILE = Path(os.environ.get("XEDIT_VARIETY_FILE") or (Path.home() / ".frontier" / "xedit_variety.json"))
KEEP = 8
_LOCK = threading.Lock()


def on() -> bool:
    return os.environ.get("XEDIT_VARIETY", "1") != "0"


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def channel_of(job) -> str:
    job = Path(job)
    try:
        ch = str(json.loads((job / "run_spec.json").read_text(encoding="utf-8")).get("channel") or "").strip()
    except (OSError, ValueError, AttributeError):
        ch = ""
    if ch:
        return ch
    try:
        st = (job / "style.txt").read_text(encoding="utf-8").strip()
    except OSError:
        st = ""
    if st.startswith("auto-"):                       # a ✨ look is made per title: the channel is the style it varies
        try:
            st = str(json.loads((job / "auto_style.json").read_text(encoding="utf-8")).get("variant_of") or st)
        except (OSError, ValueError, AttributeError):
            pass
    return st or "default"


def recent(channel: str, n: int = 4) -> list:
    if not on():
        return []
    rows = [r for r in _load().get(str(channel)) or [] if isinstance(r, dict)]
    return sorted(rows, key=lambda r: -float(r.get("t") or 0))[:n]


def remember(channel: str, title: str, **kw) -> None:
    if not on() or not channel:
        return
    try:
        with _LOCK:
            d = _load()
            rows = [r for r in d.get(str(channel)) or [] if isinstance(r, dict) and r.get("title") != title]
            rows.append(dict(kw, t=time.time(), title=str(title or "")))
            d[str(channel)] = sorted(rows, key=lambda r: -float(r.get("t") or 0))[:KEEP]
            FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = FILE.with_name(FILE.name + ".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(FILE)
    except OSError:
        pass                                         # a read-only home: the video still renders, only less varied


def openers_before(channel: str, title: str, n: int = 4) -> list:
    """The cold opens of the channel's last videos (newest first), this title's own earlier plan left out."""
    return [str(r.get("opener") or "") for r in recent(channel, n + 1) if r.get("title") != title][:n]


def rotate(cands: list, used: list) -> list:
    """cands (preference order) with the ones in `used` (newest first) moved behind, the least recently used of them
    first: [a, b, c] with used [a] -> [b, c, a]; used [b, a] -> [c, a, b]."""
    if not on():
        return list(cands)
    used = [u for u in used or [] if u]
    fresh = [c for c in cands if c not in used]
    old = sorted((c for c in cands if c in used), key=lambda c: -used.index(c))
    return fresh + old
