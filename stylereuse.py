"""stylereuse.py — a channel's ✨ look, learned once and reused for every next video of that channel.

Robin 2026-10-21 (VidLift review, VIDLIFT_TAKEAWAYS.md §2/§11): the ✨ AI style designs a look for EVERY title — three
design calls plus a reflearn learn with a 22-minute budget (21 min measured on the Apollo test, the same on a 1-min and
a 20-min video) — while a real channel has ONE look. VidLift keeps a template per channel and only overrides per video.
So: the first video of a channel is designed as today; its look (auto_style.json + genkit/) is kept here; every next
video of the same channel takes it in seconds, with what belonged to the first title taken out (director and script
notes, the thumbnail and footage briefs, the hook note, the signature devices' "when" texts). The look stays: world,
palette, fonts, grade, transitions, treatments, music, its own kit, XEDIT identity.

What a "channel" is:
  - run_spec.json "channel" / "channel_id" / "channel_key" / "series" (Workflows and the cloud body carry it; the
    Studio composer can add it) — one look per channel;
  - AUTOSTYLE_REUSE=last (opt-in, for a creator with one channel): one look per Frontier style ("documentary");
  - run_spec "auto_style_fresh": true (or AUTOSTYLE_REUSE=0) designs a new look and keeps it as the channel's look.
Nothing else changes: no key -> autostyle.make as before.

    key_for(job, style)                      -> "ch:<sha12>" | "style:<name>" | ""
    restore(engine, job, style, log)         -> the reused look's name (registered through autostyle.restore) or ""
    remember(job, style, name, log)          -> keeps a freshly designed look as the channel's look (first one wins)
    forget(key) / looks()                    -> the store: ~/.frontier/channel_looks/<key>/ + index.json

make_video hook (_pick_variant, before / after autostyle.make):
    name = stylereuse.restore(sys.modules[__name__], job, style, log=log)
    if not name: name = autostyle.make(...); stylereuse.remember(job, style, name, log=log)
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

STORE = Path(os.environ.get("FRONTIER_CHANNEL_LOOKS") or Path.home() / ".frontier" / "channel_looks")
FILE = "auto_style.json"
KIT = "genkit"
CHANNEL_KEYS = ("channel", "channel_id", "channel_key", "series")
GENERIC_WHEN = {"hero": "the film's key beats, where the narration lands its point",
                "support": "where the words call for it"}


def _read(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def _mode() -> str:
    v = (os.environ.get("AUTOSTYLE_REUSE") or "channel").strip().lower()
    return "off" if v in ("0", "off", "false", "no") else "last" if v in ("last", "style", "always") else "channel"


def key_for(job, style: str) -> str:
    """The channel this video belongs to: its run_spec's channel (sha, never the name itself on disk), else
    "style:<style>" with AUTOSTYLE_REUSE=last, else "" (no reuse)."""
    mode = _mode()
    if mode == "off":
        return ""
    spec = _read(Path(job) / "run_spec.json")
    for k in CHANNEL_KEYS:
        v = spec.get(k)
        if isinstance(v, dict):
            v = v.get("id") or v.get("url") or v.get("name")
        v = str(v or "").strip().lower()
        if v:
            return "ch:" + hashlib.sha1(f"{style}|{v}".encode("utf-8")).hexdigest()[:12]
    return f"style:{style}" if mode == "last" and style else ""


def _dir(key: str) -> Path:
    return STORE / key.replace(":", "_")


def looks() -> dict:
    return _read(STORE / "index.json")


def _fresh(job) -> bool:
    return bool(_read(Path(job) / "run_spec.json").get("auto_style_fresh"))


def generalise(st: dict) -> dict:
    """The look without the title it was designed for: director / script notes, the thumbnail and footage briefs, the
    hook note and the creator's brief go; the signature devices keep their roles and budgets with a generic "when"."""
    st = copy.deepcopy(st)
    for k in ("director_notes", "script_notes"):
        st.pop(k, None)
    th = st.get("thumbnail")
    if isinstance(th, dict):
        th.pop("brief", None)
    look = st.get("look") if isinstance(st.get("look"), dict) else {}
    yt = look.get("youtube")
    if isinstance(yt, dict):
        yt.pop("brief", None)
    pace = st.get("pacing")
    if isinstance(pace, dict):
        pace.pop("hook_notes", None)
    sig = []
    for s in st.get("signature") or []:
        if isinstance(s, dict):
            s = dict(s, when=GENERIC_WHEN.get(str(s.get("role") or ""), GENERIC_WHEN["support"]))
            sig.append(s)
    if sig:
        st["signature"] = sig
    auto = st.get("auto")
    if isinstance(auto, dict):
        auto.pop("brief", None)
    return st


def remember(job, style: str, name: str, log=print) -> bool:
    """A look autostyle.make just designed for this job becomes the channel's look — the first one wins (a fresh
    design asked with auto_style_fresh replaces it). True when it was kept."""
    key = key_for(job, style)
    if not key or not str(name or "").startswith("auto-"):
        return False
    import quality                        # the Quality dial: a look the library gave a Fast/Balanced video (no learn
    if quality.library_look(job):         # for its title) is never the channel's look; a video at High learns its own
        log("look: made at a faster quality, from the style library — not kept as the channel's look")
        return False
    src = Path(job) / FILE
    st = _read(src)
    if not st:
        return False
    idx = looks()
    if key in idx and not _fresh(job):
        return False
    d = _dir(key)
    tmp = d.with_name(d.name + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        _write(tmp / FILE, generalise(st))
        kit = Path(job) / KIT
        if kit.is_dir() and any(kit.iterdir()):
            shutil.copytree(kit, tmp / KIT)
        shutil.rmtree(d, ignore_errors=True)
        os.replace(tmp, d)
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        log(f"look: the channel's look was not kept — {e}")
        return False
    auto = st.get("auto") if isinstance(st.get("auto"), dict) else {}
    idx[key] = {"name": st.get("name"), "look": auto.get("look") or st.get("label"), "style": style,
                "first_title": str(auto.get("title") or "")[:160], "made": time.strftime("%Y-%m-%d %H:%M"),
                "job": str(job), "uses": 0}
    _write(STORE / "index.json", idx)
    log(f"look: ✨ {idx[key]['look']} kept as this channel's look — the next videos take it in seconds")
    return True


def restore(engine, job, style: str, log=print) -> str:
    """The channel's look laid into this job (auto_style.json + genkit/) and registered through autostyle.restore —
    its name, or "" (no channel, no look kept yet, a fresh design asked, or anything failing: autostyle.make runs)."""
    key = key_for(job, style)
    if not key or _fresh(job):
        return ""
    idx = looks()
    ent = idx.get(key)
    d = _dir(key)
    st = _read(d / FILE)
    if not ent or not st or not str(st.get("name") or "").startswith("auto-"):
        return ""
    job = Path(job)
    try:
        title = (job / "title.txt").read_text(encoding="utf-8").strip()
    except OSError:
        title = ""
    st = copy.deepcopy(st)
    auto = st.setdefault("auto", {})
    auto["reused"] = {"key": key, "from": ent.get("first_title") or "", "at": time.strftime("%Y-%m-%d %H:%M")}
    if title:
        auto["title"] = title
    try:
        _write(job / FILE, st)
        kit = d / KIT
        if kit.is_dir():
            shutil.rmtree(job / KIT, ignore_errors=True)
            shutil.copytree(kit, job / KIT)
        import autostyle
        name = autostyle.restore(engine, job, st["name"], style)
    except Exception as e:                                     # noqa: BLE001 - a broken store never stops a video
        log(f"look: the channel's look could not be reused — {type(e).__name__}: {str(e)[:120]}")
        (job / FILE).unlink(missing_ok=True)
        return ""
    if not name:
        (job / FILE).unlink(missing_ok=True)
        return ""
    try:
        (job / "style.txt").write_text(name, encoding="utf-8")   # a re-render keeps it (make_video._pick_variant)
    except OSError:
        pass
    ent["uses"] = int(ent.get("uses") or 0) + 1
    ent["last"] = time.strftime("%Y-%m-%d %H:%M")
    idx[key] = ent
    _write(STORE / "index.json", idx)
    log(f"look: ✨ {ent.get('look') or name} — this channel's look, reused (made for “{ent.get('first_title')}”); "
        "no new design")
    return name


def forget(key: str) -> bool:
    idx = looks()
    if key not in idx:
        return False
    idx.pop(key)
    _write(STORE / "index.json", idx)
    shutil.rmtree(_dir(key), ignore_errors=True)
    return True


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "forget":
        print("forgotten" if forget(sys.argv[2]) else "no such look")
    else:
        print(json.dumps(looks(), indent=1, ensure_ascii=False))
