"""sr_find.py — the deterministic findings of selfreview (no model call): static / black / blank / glitch / flash spans
from the pixel signals, mapped onto the slots, plus the plan rules (slivers, repeats, late or dropped labels).

A finding: {code, t0, t1, severity 1-3, src "signal"|"rule", slot, cls, what, fix, judge: bool (a vision look must
confirm it before anything is changed), label (index into overlays.json), new_t / style (label repairs)}.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from . import sr_map as M

EDGE_FX = 0.30        # a flash this close to a 3D clip edge is threed's own edge effect
# FRONTIER_SR_DESIGNED_FADE (S4-2, 10-23, default on; =0 as before): a composition that fades in from black (XEDIT's
# comps open with fade_in 0.12, xedit/director.py) shows 2-4 black frames at its own start. They are no "black at a cut"
# (severity 3, both segments rendered again: Concorde 10-22, 22 resegs in round 1 and the same 21 black spans in all
# three looks) but the scene's design — its first frames are dark in the file itself, so a new render shows the same.
# Such a span (< 0.4 s, starting from FADE_EARLY before — a frame's rounding — to FADE_LATE after the scene's slot
# start: without FRONTIER_FAST_FRAMEEXACT the picture runs up to ~0.2 s late against the plan by the end) is a
# severity-1 note, never sent to the judge. A scene whose file opens lit keeps "black at a cut" and its one reseg, and
# so does a scene with a held first frame (lead_holds.json > 0.05): make_video._render_held_scene holds its first LIT
# frame, so in the film it never opens dark — a black there is a defect a new render can fix.
FADE_EARLY, FADE_LATE = 0.05, 0.30
_DARK: dict = {}


def designed_fade_on() -> bool:
    return (os.environ.get("FRONTIER_SR_DESIGNED_FADE") or "1").strip().lower() not in ("0", "false", "no", "off")


def opens_dark(path) -> bool:
    """A scene file whose first frame is (near) black — it fades in by design (make_video._first_lit's threshold:
    mean luma <= 38 at 32x18). Cached per file (size, mtime); False when it cannot be read."""
    p = Path(str(path or ""))
    try:
        st = p.stat()
    except OSError:
        return False
    k = (str(p), st.st_size, int(st.st_mtime))
    if k not in _DARK:
        try:
            r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-frames:v", "1", "-vf", "scale=32:18,format=gray",
                                "-f", "rawvideo", "-"], capture_output=True, timeout=30)
            _DARK[k] = len(r.stdout) == 32 * 18 and sum(r.stdout) / (32 * 18) <= 38
        except (OSError, subprocess.SubprocessError):
            _DARK[k] = False
    return _DARK[k]


def held_lit(job, i) -> bool:
    """Slot i is a scene with a held first frame (lead_holds.json > 0.05): rendered from its first lit frame."""
    if not job:
        return False
    try:
        h = json.loads((Path(str(job)) / "lead_holds.json").read_text(encoding="utf-8")).get(str(i))
        return float(h or 0.0) > 0.05
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def fade_in_slot(m: dict, a: float, b: float):
    """The scene slot whose designed fade-in a short black span [a, b] is, else None."""
    if b - a >= 0.4:
        return None
    for s in m["slots"]:
        if s.get("kind") == "motion" and s["t0"] - FADE_EARLY <= a <= s["t0"] + FADE_LATE and \
                b <= s["t0"] + FADE_LATE + 0.4 and not held_lit(m.get("job"), s["i"]) and opens_dark(s.get("path")):
            return s
    return None


def _near(t: float, pts, d: float) -> bool:
    return any(abs(t - p) <= d for p in pts)


def _f(code, t0, t1, sev, src, m, what, fix="", judge=False, **kw) -> dict:
    s = M.slot_at(m, (t0 + t1) / 2)
    d = {"code": code, "t0": round(t0, 2), "t1": round(t1, 2), "severity": sev, "src": src,
         "slot": s["i"] if s else None, "cls": s["cls"] if s else "", "what": what, "fix": fix, "judge": judge}
    intro = m.get("intro")
    if intro and t0 < intro[1] - 0.05:
        d["cls"] = "intro"                       # the designed cold open lies over these slots: report only
    d.update(kw)
    return d


def from_signals(sig: dict, m: dict) -> list:
    out, total = [], m["total"] or sig.get("dur") or 0
    edges = sorted({round(x, 2) for a, b, _n in m["threed_clips"] for x in (a, b)})
    chapters = [c["t"] for c in m["chapters"]]
    bounds = [s["t0"] for s in m["slots"][1:]]
    for a, b, kind in sig.get("static") or []:
        # each slot the frozen span covers for more than 1 s is its own finding (one segment = one repair)
        hit = [s for s in m["slots"] if min(b, s["t1"]) - max(a, s["t0"]) > 1.0] or [M.slot_at(m, (a + b) / 2)]
        if not m["slots"]:
            hit = [{"i": None, "t0": a, "t1": b, "cls": ""}]       # a film without a slot plan: report only
        for s in [x for x in hit if x]:
            a2, b2 = max(a, s["t0"]), min(b, s["t1"])
            out.append(_f("static", a2, b2, 3 if kind == "frozen" else 2, "signal", dict(m, slots=[s]),
                          f"picture {kind} for {b2 - a2:.1f} s (rule: nothing static > 1.5 s)", "designed move (motion6)"))
    fade = designed_fade_on()
    for a, b in sig.get("black") or []:
        if a < 0.4 or b > total - 1.5 or _near(a, chapters, 1.5):
            continue                                       # the opening fade, the ending, a chapter dip
        sc = fade_in_slot(m, a, b) if fade else None
        if sc is not None:                                 # S4-2: the scene's own fade from black
            out.append(_f("black", a, b, 1, "signal", m, f"{int(round((b - a) * 30))} dark frame(s): "
                          f"{sc['file']} fades in from black by design", "", designed=True, slot=sc["i"],
                          cls=sc["cls"]))
            continue
        if b - a < 0.4 and _near(a, bounds, 0.12):
            out.append(_f("black", a, b, 3, "signal", m, f"{int(round((b - a) * 30))} black frame(s) at a cut",
                          "render the two segments again"))
        else:
            out.append(_f("black", a, b, 2, "signal", m, f"black for {b - a:.2f} s", "", judge=True))
    for a, b, mean in sig.get("blank") or []:
        if a < 0.4 or b > total - 1.0:
            continue
        out.append(_f("blank", a, b, 2, "signal", m, f"flat frame (luma {mean:.0f}) for {b - a:.2f} s", "", judge=True))
    for t, n in sig.get("glitch") or []:
        if _near(t, edges, EDGE_FX):
            continue
        out.append(_f("glitch", t - 0.05, t + n / 30 + 0.05, 2, "signal", m, f"{n} frame(s) unlike both neighbours",
                      "", judge=True))
    flashes = sig.get("flash") or []
    for k, (a, b, n) in enumerate(flashes):
        if _near(a, edges, EDGE_FX) and not any(abs(a - x[0]) < 2.5 for j, x in enumerate(flashes) if j != k):
            continue                                       # threed's own edge flash, alone
        twin = any(abs(a - x[0]) < 2.5 for j, x in enumerate(flashes) if j != k)
        out.append(_f("flash", a, b, 2, "signal", m, f"flash/flicker transition ({n} hard changes in {b - a:.2f} s)"
                      + ("; another flash within 2.5 s" if twin else ""), "", judge=True))
    return out


def _voice_db(job: str, t: float, half: float = 0.06) -> float:
    """mean loudness (dB) of the narration around t — a pause is quiet even where whisper smeared a word over it"""
    import re
    import subprocess
    a = Path(job) / "audio.mp3"
    if not a.exists():
        return 0.0
    r = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{max(0.0, t - half):.3f}", "-t", f"{2 * half:.3f}", "-i", str(a),
                        "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    got = re.search(r"mean_volume:\s*(-?[0-9.]+|-inf)", r.stderr)
    return -99.0 if not got or got.group(1) == "-inf" else float(got.group(1))


def _spoken(m: dict, text: str, near_t: float):
    """When the label's words are said: the start of the occurrence nearest before near_t (+0.5 s) where >= 60 % of
    the label's words fall inside a window of len+3 words. None when the narration never says them."""
    want = M.norm(text)
    if not want:
        return None
    toks = [(M.norm(w)[:1] or [""])[0] for w, s, e in m["words"]]
    need = max(1, int(round(0.6 * len(want) + 0.01)))
    best = None
    for i in range(len(toks)):
        if toks[i] not in want:
            continue
        win = set(toks[i:i + len(want) + 3])
        if sum(1 for w in set(want) if w in win) >= min(need, len(set(want))):
            s = m["words"][i][1]
            if s <= near_t + 0.5 and (best is None or s > best):
                best = s
    return best


def from_rules(m: dict) -> list:
    out, slots = [], m["slots"]
    for k, s in enumerate(slots):
        d = s["t1"] - s["t0"]
        if 0 < k < len(slots) - 1 and d < 0.6 and s["cls"] not in ("card",) \
                and slots[k - 1]["cls"] == slots[k + 1]["cls"] != s["cls"]:
            out.append(_f("sliver", s["t0"], s["t1"], 2, "rule", m, f"{d:.2f}-s {s['cls']} sliver between two "
                          f"{slots[k - 1]['cls']} slots", "drop the slot (the neighbour fills its time)"))
    # the same downloaded frames shown twice (Robin: never repeat footage) — clips.json knows each file's source span
    try:
        rows = {Path(str(r.get("path"))).name: r for r in json.loads(
            (Path(m["job"]) / "youtube" / "clips.json").read_text(encoding="utf-8")) if isinstance(r, dict)}
    except (OSError, ValueError):
        rows = {}
    try:
        again = {int(k): v for k, v in json.loads((Path(m["job"]) / "footage_again.json").read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        again = {}
    seen = []
    for s in slots:
        if s["cls"] != "footage":
            continue
        r = rows.get(s["file"]) or {}
        vid, a, b = str(r.get("video") or ""), float(r.get("start") or 0), float(r.get("end") or 0)
        for s0, vid0, a0, b0 in seen:
            same_file = s0["file"] == s["file"] and s["i"] not in again
            same_span = vid and vid == vid0 and min(b, b0) - max(a, a0) > 0.6
            if (same_file or same_span) and s["i"] - s0["i"] > 1:
                out.append(_f("repeat", s["t0"], s["t1"], 3, "rule", m, f"repeats the footage of slot {s0['i']} "
                              f"({s0['file']} at {s0['t0']:.1f} s)", "new footage for this slot"))
                break
        seen.append((s, vid, a, b))
    # a join into or out of 3D (or the end of the designed intro) that lands inside a spoken word: the picture
    # leaves before the word is out ("the ship explodes" cut on "ex-") — whisper smears a word over the pause before
    # it, so the acoustic onsets (words_onset.json) are the clock when they exist
    words = m.get("onset") or m["words"]
    joins = [(k, s["t0"]) for k, s in enumerate(slots[1:], 1) if (s["cls"] == "3d") != (slots[k - 1]["cls"] == "3d")]
    if m.get("intro"):
        joins.append((None, m["intro"][1]))
    for k, b in joins:
        w = next((x for x in words if x[1] < b - 0.04 and x[2] > b + 0.04), None)
        if not w or _voice_db(m["job"], b) < -36.0:
            continue
        nb = w[2] + 0.05 if w[2] - b <= 0.8 else (w[1] - 0.05 if b - w[1] <= 0.8 else None)
        if nb is None or k is None:
            continue
        if not (slots[k - 1]["t0"] + 0.8 < nb < slots[k]["t1"] - 0.8):
            continue
        out.append(_f("cut_midword", b - 0.05, b + 0.05, 2, "rule", dict(m, slots=[slots[k - 1]]),
                      f"the cut at {b:.2f} s lands inside the word '{w[0]}' ({w[1]:.2f}-{w[2]:.2f} s)",
                      f"move the cut to {nb:.2f} s", b_old=round(b, 2), b_new=round(nb, 2)))
    for lb in m["labels"]:
        if lb["dropped"]:
            low = lb["why"].lower()
            if lb["style"] == "name" and any(x in low for x in ("not a person", "person", "ship", "vessel", "object",
                                                                 "building", "aircraft", "plane", "company")):
                out.append(_f("label_dropped", lb["t"], lb["t"] + lb["dur"], 2, "rule", m,
                              f"label '{lb['text']}' (style name = a person's name card) dropped by the label check: "
                              f"{lb['why'][:100]}", "restyle as a phrase label", label=lb["k"], style="phrase"))
            continue
        if lb["style"] in ("date", "credit", "chapter"):
            continue
        s = _spoken(m, lb["text"], lb["t"])
        if s is not None and lb["t"] - s > 1.5:
            late = lb["t"] - s
            out.append(_f("label_late", lb["t"], lb["t"] + lb["dur"], 3 if late > 3 else 2, "rule", m,
                          f"label '{lb['text']}' appears {late:.1f} s after the words are said ({s:.2f} s)",
                          f"show it at {max(0.0, s - 0.05):.2f} s", label=lb["k"], new_t=round(max(0.0, s - 0.05), 2)))
    return out
