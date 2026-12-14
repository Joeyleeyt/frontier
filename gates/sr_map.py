"""sr_map.py — what selfreview knows about a finished job: the slots on the film clock (plan.json), our labels
(overlays.json + what the label check dropped), the spoken words, the 3D shots, the v6 intro and the chapters.

    load(job) -> model dict;  slot_at(m, t) / words_between(m, a, b) / labels_at(m, t) / shot_at(m, t)
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PUNCH = ("card", "slit", "hl")


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def slot_class(kind: str, path: str) -> str:
    p = Path(str(path))
    name, folder = p.name, p.parent.name
    if kind == "video":
        return "footage"
    if kind == "photo":
        return "photo"
    if kind in PUNCH:
        return "card"
    if name.startswith("threed_") or folder == "threed":
        return "3d"
    return {"maps": "map", "headlines": "headline", "photofx": "photofx", "vox_scenes": "vox"}.get(folder) or \
        ("object" if name.startswith("objects_") else "graphic")


def video_of(job: Path) -> Path:
    v = job / "video.mp4"
    if v.exists():
        return v
    pub = _read(job / "published.json", {})
    if pub.get("video") and job.parent.name == "_work":
        cand = job.parent.parent / (pub.get("folder") or Path(pub["video"]).stem) / pub["video"]
        if cand.exists():
            return cand
    return v


def _words(job: Path) -> list:
    """(word, start, end) in the script's own spelling: the captions' words on the engine's word clock (words.json
    cues), else the onset/heard words (whisper's spelling), else each caption split evenly."""
    caps, cues = _captions(job), (_read(job / "words.json", {}) or {}).get("cues") or {}
    if caps and cues:
        out = []
        for k, c in enumerate(caps):
            toks, tt = c["text"].split(), cues.get(str(k)) or []
            if len(tt) != len(toks):
                out = []
                break
            out += [(tok, float(a), float(b)) for tok, (a, b) in zip(toks, tt)]
        if out:
            return out
    w = _read(job / "words_onset.json", None)
    if isinstance(w, list) and w and isinstance(w[0], dict):
        return [(str(x.get("w", "")), float(x.get("s", 0)), float(x.get("e", 0))) for x in w]
    w = _read(job / "words_heard.json", None)
    if isinstance(w, list) and w and isinstance(w[0], (list, tuple)):
        return [(str(x[0]), float(x[1]), float(x[2])) for x in w if len(x) >= 3]
    out = []                                      # captions split evenly: a rough clock beats none
    for c in _captions(job):
        toks = c["text"].split()
        step = (c["end"] - c["t"]) / max(1, len(toks))
        out += [(tok, c["t"] + k * step, c["t"] + (k + 1) * step) for k, tok in enumerate(toks)]
    return out


def _captions(job: Path) -> list:
    try:
        import timeline
        return timeline.load_captions(job)
    except Exception:                                         # noqa: BLE001
        return []


def _labels(job: Path) -> list:
    raw = _read(job / "overlays.json", [])
    chk = _read(job / "label_check.json", {}) or {}
    out = []
    for k, x in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(x, dict):
            continue
        pre = f"{x.get('style', '')}|{x.get('text', '')}|"
        verdicts = [v for key, v in chk.items() if key.startswith(pre) and isinstance(v, dict)]
        dropped = bool(verdicts) and all(str(v.get("fits", "")).lower() == "no" for v in verdicts)
        out.append({"k": k, "t": float(x.get("t") or 0), "dur": float(x.get("dur") or 2.4),
                    "style": str(x.get("style") or ""), "text": str(x.get("text") or ""), "sub": str(x.get("sub") or ""),
                    "dropped": dropped, "why": "; ".join(str(v.get("why", ""))[:120] for v in verdicts if dropped)})
    return out


def _threed(job: Path) -> list:
    board = _read(job / "threed" / "board_final.json", None)
    if not isinstance(board, dict):
        return []
    out = []
    for m in board.get("moments") or []:
        t = float(m.get("t0") or 0)
        for sc in m.get("scenes") or []:
            d = float(sc.get("dur") or 0)
            out.append({"id": str(sc.get("id")), "t0": round(t, 2), "t1": round(t + d, 2), "moment": m.get("id"),
                        "beat": str(sc.get("beat") or "")[:140]})
            t += d
    return out


def load(job, video=None) -> dict:
    job = Path(job)
    plan = _read(job / "plan.json", [])
    slots, t = [], 0.0
    for i, e in enumerate(plan if isinstance(plan, list) else []):
        if not (isinstance(e, (list, tuple)) and len(e) == 4):
            continue
        d = float(e[3])
        slots.append({"i": i, "t0": round(t, 3), "t1": round(t + d, 3), "kind": str(e[0]), "path": str(e[1]),
                      "file": Path(str(e[1])).name, "cls": slot_class(str(e[0]), str(e[1]))})
        t += d
    lock = _read(job / "threed" / "lock.json", {}) or {}
    clips = [[float(c[0]), float(c[0]) + float(c[2]), Path(str(c[1])).name] for c in lock.get("clips") or []
             if isinstance(c, (list, tuple)) and len(c) >= 3]
    intro = _read(job / "intro_spliced.json", None)
    chapters = [c for c in (_read(job / "chapters.json", []) or []) if isinstance(c, dict) and c.get("t") is not None]
    title = ""
    try:
        title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        pass
    style = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else ""
    return {"job": str(job), "title": title, "style": style, "video": str(Path(video) if video else video_of(job)),
            "slots": slots, "total": round(t, 3), "labels": _labels(job), "words": _words(job),
            "captions": [{"t": c["t"], "end": c["end"], "text": c["text"]} for c in _captions(job)],
            "onset": [(str(x.get("w", "")), float(x.get("s", 0)), float(x.get("e", 0))) for x in
                      (_read(job / "words_onset.json", []) or []) if isinstance(x, dict)],
            "threed": _threed(job), "threed_clips": clips,
            "intro": [0.0, float(intro.get("t1") or 0)] if isinstance(intro, dict) and intro.get("t1") else None,
            "chapters": [{"t": float(c["t"]), "title": str(c.get("title") or c.get("name") or "")} for c in chapters]}


def slot_at(m: dict, t: float):
    for s in m["slots"]:
        if s["t0"] - 1e-6 <= t < s["t1"]:
            return s
    return m["slots"][-1] if m["slots"] and t >= m["slots"][-1]["t0"] else None


def shot_at(m: dict, t: float):
    return next((s for s in m["threed"] if s["t0"] - 1e-6 <= t < s["t1"]), None)


def words_between(m: dict, a: float, b: float) -> str:
    return " ".join(w for w, s, e in m["words"] if e > a and s < b)[:300]


def labels_at(m: dict, t: float) -> list:
    return [x for x in m["labels"] if x["t"] <= t < x["t"] + x["dur"]]


def norm(text: str) -> list:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower().replace(",", ""))
            if w not in ("the", "a", "an", "of", "and", "in", "on", "at", "to", "ss")]
