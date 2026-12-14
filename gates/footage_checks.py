# -*- coding: utf-8 -*-
"""gates/footage_checks.py — the literal footage gate's free checks (no model): repeats, era, people, burned-in text.

Each takes the gate's slots ({i, kind, path, name, t0, t1, dur, words, row, need, origin, ...}, see footage.py) and
returns {slot i: reason}. They reuse youtube.py's own measures, so the gate and the picker agree on what a clash is:
  repeats  the same file again; the same moment of one source (two cuts that overlap); the same picture under another
           name (youtube.same_look: two cuts of one continuous shot, or one shot uploaded twice). Moments another
           video showed stay the picker's check (youtube._used at fetch time knows the shared language versions)
  era      youtube.era_clash on the words under the slot (not the words it was picked for): 1990s tourists under 1966
  person   youtube.person_clash: a person the source does not name, under a sentence about a person
  text     youtube.clip_text_band: subtitles, captions, lower thirds, corner bugs burned into the picture"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def _yt():
    import youtube
    return youtube


def _mmss(t) -> str:
    t = max(0.0, float(t or 0))
    return f"{int(t // 60)}:{t % 60:04.1f}"


def repeats(slots: list, job: Path, cache: Path, log=print) -> dict:
    """{slot i: why} for every slot that repeats an earlier one (the earlier one stays)."""
    yt = _yt()
    out, first, moments = {}, {}, []
    for s in slots:
        if s["kind"] not in ("video", "photo"):
            continue
        if s["name"] in first:
            out[s["i"]] = f"the same clip again (first at {_mmss(first[s['name']])})"
            continue
        first[s["name"]] = s["t0"]
        r = s.get("row") or {}
        if r.get("video"):
            a, b = float(r.get("start") or 0), float(r.get("end") or 0)
            for vid, a2, b2, t2 in moments:
                if vid == r["video"] and min(b, b2) - max(a, a2) > 0.5:
                    out[s["i"]] = f"the same moment of {vid} as the shot at {_mmss(t2)}"
                    break
            moments.append((r["video"], a, b, s["t0"]))
            # (moments other videos showed are the picker's: youtube._used at fetch time, which also knows the story's
            # language versions that may share them — a resumed process would not, and would call them repeats)
    # the same picture under another file name
    vids = [s for s in slots if s["kind"] == "video" and s["i"] not in out and Path(s["path"]).exists()]
    try:
        seed = Path(job) / "youtube" / "looks.json"
        if not cache.exists() and seed.exists():
            cache.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(seed, cache)                 # the picker measured most clips already
        sig = yt.looks([(Path(s["path"]), float(s.get("clip_dur") or s["dur"])) for s in vids], cache, workers=3)
    except Exception as e:                               # noqa: BLE001 - no look measure: the other repeats stand
        log(f"  footage gate: look check skipped ({str(e)[:80]})")
        return out
    seen = []
    for s in vids:
        a = sig.get(Path(s["path"]).name)
        if a is None:
            continue
        va = str((s.get("row") or {}).get("video") or s["name"])
        for t2, vb, b in seen:
            if yt.same_look(a, b, same_source=(va == vb)):
                out[s["i"]] = f"looks like the shot at {_mmss(t2)} (the same picture)"
                break
        else:
            seen.append((s["t0"], va, a))
    return out


def era(slot: dict) -> str:
    """Why the slot's footage is from another time than its words ("" = fine)."""
    r, n = slot.get("row") or {}, slot.get("need") or {}
    shows = " ".join(x for x in (slot.get("note") or "", str(r.get("why") or "")) if x)
    src = str(r.get("title") or "")
    if not (shows or src):
        return ""
    try:
        return _yt().era_clash(slot.get("words") or "", str(n.get("subject") or ""), shows, src)
    except Exception:                                    # noqa: BLE001
        return ""


def person(slot: dict) -> str:
    """Why the slot shows the wrong person by its source and log (a flag for the eyes, "" = fine)."""
    n, r = slot.get("need") or {}, slot.get("row") or {}
    who = str(n.get("person") or "")
    if not who or not r:
        return ""
    try:
        return _yt().person_clash(who, slot.get("words") or "", None, slot.get("note") or str(r.get("why") or ""),
                                  f'{r.get("title", "")} {r.get("channel", "")}')
    except Exception:                                    # noqa: BLE001
        return ""


def text(path: Path) -> tuple:
    """("strong" | "weak" | "", where) — lettering burned into a clip (bands two or more frames agree on)."""
    try:
        b = _yt().clip_text_band(Path(path))
    except Exception:                                    # noqa: BLE001
        return "", ""
    zones = [z for z in ("bottom", "top") if b.get(z)]
    if any((b.get("strong") or {}).get(z) for z in zones) or (b.get("bottom") and b.get("plate") is not None
                                                             and b["bottom"][0] - b["plate"] >= 0.06):
        return "strong", ",".join(zones) or "plate"
    if zones or b.get("corners"):
        return "weak", ",".join(zones + [f"corner {c[0]}" for c in b.get("corners") or []])
    return "", ""
