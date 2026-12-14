#!/usr/bin/env python3
"""soundplan.py — engine v6 sound planner (bible: ~/frontier_refs/bibles/SOUND.md, contract: ENGINE_V6.md).

ONE deterministic pass (pure Python, < 1 s) from the SCRIPT beats + the word clock + the picture plan to
job/sound_plan.json. The soundtrack is edited to the script, not to the picture (SOUND A0):
  * music = a cue SHEET (a new cue every 23-75 s by register), swapped inside a pause / on a hit, never a long
    crossfade under a sentence (L4); cue STATES inside a cue: bass in/out (= the high-passed bed version), thin,
    hollow (C4)
  * typed, budgeted silences that sit only where the VOICE already pauses (D1, L9) + a hole before every big hit (L8)
  * SFX only on story turns and type events, never on plain cuts or ordinary graphics (L2, L11, Part S)
  * NO ducking: the bed is mixed to a section level and LIFTED in long gaps (L5, M2)
  * one register per title: ESSAY / TRAILER / SCORE (Part B)
Times are seconds on the voice clock; every dB is RELATIVE to the narrator's active level (0 = at VO level).

  python soundplan.py JOB [--register essay|trailer|score] [--hook booms|burst|drone|dry_quote|ramp] [--out FILE]
  python soundplan.py --words W.json [--beats B.json] [--total S] [--register R] --out FILE      (refs / tests)

Opt-in (ENGINE_V6 safety): only a look with `v6: true` or `v6.sound` reaches this module (soundmix.mix_hook).
"""

import json
import re
import sys
from pathlib import Path

VERSION = "soundplan-1 2026-10-22"            # 10-22: register XEDIT cue policy, real-pause lifts, essay ride/levels
FPS = 25.0                                    # frame unit for the "+2 f" style offsets (refs are 24-30 fps)

# ── registers (Part B + M2). bed_db = bed vs VO in narration; cue_* = spacing of cue changes in seconds ────────
# ESSAY 10-22 (Robin, "Why Concorde Really Died": "the music is sometimes too loud"; measured on its stems, music's
# 400-ms K-weighted level vs the narrator while he speaks): the CLIMAX cue at setpiece -6 sat at p50 -7.9 dB, 55 s of
# it less than 10 dB under the voice; the hook lift (+2) and the tracks' own swells put the cold open at -2.8 (max) and
# every -14 section's p99 at -8. Now: the set piece -12, the hook +1, a gap lift +4 at most (and only in a REAL pause
# of the voice, gap_lifts), and ride_db: the bed's own 400-ms level never rises more than 2 dB over its cue's reference
# (soundmix.bed_ride, a slow rider, not a duck) -> under speech the music stays >= 10 dB under the voice.
REG = {
    "essay":   {"bed_db": -14.0, "setpiece_db": -12.0, "lift_db": 4.0, "duck_db": 0.0, "thin_db": -8.0,
                "cue_min": 40.0, "cue_target": 60.0, "cue_max": 90.0, "cue_hard": 20.0,     # y04 y05 y11: 55-75 s
                "sfx_min": 2.0, "turn": "door", "hit": "sub_boom", "hook_lift_db": 1.0, "ride_db": 2.0},
    "trailer": {"bed_db": -9.0, "setpiece_db": -4.0, "lift_db": 6.0, "duck_db": 0.0, "thin_db": -7.0,
                "cue_min": 25.0, "cue_target": 42.0, "cue_max": 70.0, "cue_hard": 15.0,     # y03 37 s, y09 55 s
                "sfx_min": 4.0, "turn": "button", "hit": "sub_boom", "hook_lift_db": 4.0, "ride_db": None},
    "score":   {"bed_db": -4.0, "setpiece_db": -2.0, "lift_db": 4.0, "duck_db": -2.0, "thin_db": -6.0,
                "cue_min": 12.0, "cue_target": 23.0, "cue_max": 45.0, "cue_hard": 7.0,      # y08 median 23 s
                "sfx_min": 12.0, "turn": "drop", "hit": "sub_drop", "hook_lift_db": 2.0, "ride_db": None},
}

# XEDIT composition cues per register (Robin 10-22, Concorde 2:01 THE DROOP NOSE, an ESSAY film: "the sound effects are
# far too loud and don't fit at all"). R6 (Cuba v5, cues masked) had put EVERY cue at -6 dB or louder and a click on
# every whoosh — a trailer's level: there a forced whoosh + click peaked in a 0.4-s pause where the music sat ~20 dB
# under the voice. ESSAY: meter k100 = the sound's loudest 100-ms K-weighted window vs the narrator's active level
# (his speech peaks, p95 of 100-ms windows, run ~4 dB over it), so cue_db -8 = ~12 dB and soft_db / entry_db -10 =
# ~14 dB under his speech peaks; no click companion; the cut into a composition gets its soft swell only where the
# voice really pauses (gap_s), and a calm card (no sound of its own) gets nothing after the cold open. A sound is
# heard by its PLACE (a pause), not by its level. TRAILER / SCORE keep R6 (punchy: floor -6, click, intro +5).
XEDIT = {
    "essay":   {"meter": "k100", "cue_db": -8.0, "soft_db": -10.0, "entry_db": -10.0, "label_db": -14.0,
                "intro_db": 2.0, "floor": None, "click": False, "entry": "gap", "calm_entry": "intro", "gap_s": 0.2,
                "nudge_s": 0.25},
    "trailer": {"meter": "rms50", "cue_db": None, "soft_db": None, "entry_db": -8.0, "label_db": -12.0,
                "intro_db": None, "floor": -6.0, "click": True, "entry": "always", "calm_entry": "always"},
}
XEDIT["score"] = dict(XEDIT["trailer"])
XEDIT_SOFT = ("whoosh", "whoosh_out", "reverse_swell", "riser", "rumble", "hum")      # = xedit.dlc.SOFT
XEDIT_INTRO_S = 20.0                                                                   # = xedit.dlc.INTRO_S default


def xedit_policy(register: str) -> dict:
    """The XEDIT cue policy of a register (unknown -> essay, the planner's default)."""
    return dict(XEDIT.get(register) or XEDIT["essay"])
# act shaping of the cue rate (C5): trailer accelerates in act III (y06), score changes twice as often in the
# first half (y08 19.5 s vs 43.4 s)
def _rate(register: str, frac: float) -> float:
    if register == "trailer":
        return 0.6 if frac > 0.66 else 1.0
    if register == "score":
        return 0.8 if frac < 0.5 else 1.5
    return 1.0

# cue roles (C1) -> bass default + the Epidemic search phrase per register (F4)
ROLES = {
    "COLD":      ("on",  "dark drone low tension no drums"),
    "EXPLAIN":   ("on",  "documentary pulse minimal"),
    "EVIDENCE":  ("off", "ambient pad sparse"),
    "TENSION":   ("on",  "dark sub drone tension"),
    "ACTION":    ("on",  "driving percussion tension 110 bpm"),
    "REFLECT":   ("off", "reflective piano ambient no percussion"),
    "AFTERMATH": ("off", "sad ambient no percussion"),
    "CLIMAX":    ("on",  "emotional cinematic melodic"),
    "OUTRO":     ("on",  "hopeful light"),
}
CYCLE = {"essay": ["EXPLAIN", "REFLECT", "TENSION", "EVIDENCE"],
         "trailer": ["EXPLAIN", "TENSION", "ACTION", "REFLECT"],
         "score": ["EXPLAIN", "ACTION", "TENSION", "REFLECT"]}

# silence types (D1): (min s, max s, depth dB, scope) — scope "mix" = bed + SFX, "bed" = music only (voice dry)
SIL = {
    "micro":    (0.05, 0.40, -12.0, "mix"),   # t1 00:04.0
    "dropout":  (0.30, 0.60, -30.0, "bed"),   # y10 00:17.7 pre-cut dropout before a MODE change
    "suckout":  (0.36, 0.45, -25.0, "bed"),   # y09 00:57.77, y07 00:04.15 (bass removed)
    "question": (0.45, 0.55, -45.0, "mix"),   # y05 00:10.6
    "door":     (0.49, 0.70, -90.0, "mix"),   # y04 7 doors, fade 0.20-0.35 s before
    "button":   (0.25, 1.75, -90.0, "mix"),   # y09 21x, median 1.0 s
    "idea":     (0.80, 2.80, -90.0, "mix"),   # y12 00:08.2, 10:53.5
    "death":    (1.10, 1.40, -52.0, "mix"),   # y08 00:21.29, 10:16.9, 23:34.5
    "hollow":   (2.00, 2.50, -7.0,  "bed"),   # y06 05:41.2 (LPF < 150 Hz)
    "hole":     (5.00, 24.0, -90.0, "bed"),   # y14 06:01.5 music hole on the fact, voice dry
    "true":     (0.80, 0.90, -120.0, "mix"),  # y01 02:07.3 the ONE digital silence
    "time":     (1.50, 5.00, -40.0, "mix"),   # y07 29:49.85 WEEKS LATER
    "end":      (1.50, 4.00, -90.0, "mix"),   # y02 20:46.4, y03 14:55.7
}

# tags: storyshape's beats.json (STORYTELLING §25) + the SOUND F2 tags. CLOSE = the event comes AFTER the
# sentence (its end + the pause); OPEN = the event lands ON the sentence start.
ALIAS = {"bookend": "callback", "fact_block": "fact_hole", "testimony": "quote", "set_piece": "setpiece_in",
         "setpiece": "setpiece_in", "death": "death_line", "hero": "hero_number", "places": "place_list"}
CLOSE = {"door": 10, "hook_end": 10, "death_line": 9, "button": 7, "verdict": 5, "setpiece_out": 6, "decision": 6}
OPEN = {"climax": 9, "reveal": 8, "setpiece_in": 8, "time_jump": 7, "aftermath": 7, "turn": 6, "name_first": 6,
        "payoff": 6, "callback": 5, "quote": 4, "score_block": 8, "recap": 4, "opinion": 3, "punch": 4}
TURN_WORDS = {"but", "however", "except", "until", "yet", "instead", "still", "ale", "jednak", "lecz", "jenže",
              "avšak", "však", "aber", "doch", "jedoch", "allerdings", "pero", "mais", "ma", "tylko", "dopiero"}


# ── inputs ─────────────────────────────────────────────────────────────────────────────────────────────────
def load_words(src) -> list:
    """[{w, s, e}] from words_heard.json / words.json ([w, s, e] rows or dicts with w|word, s|start, e|end)."""
    data = json.loads(Path(src).read_text(encoding="utf-8")) if not isinstance(src, list) else src
    if isinstance(data, dict):
        data = data.get("words") or data.get("segments") or []
    out = []
    for r in data:
        if isinstance(r, (list, tuple)) and len(r) >= 3:
            w, s, e = r[0], r[1], r[2]
        elif isinstance(r, dict):
            w, s, e = r.get("w", r.get("word", "")), r.get("s", r.get("start")), r.get("e", r.get("end"))
        else:
            continue
        try:
            s, e = float(s), float(e)
        except (TypeError, ValueError):
            continue
        if str(w).strip():
            out.append({"w": str(w).strip(), "s": s, "e": max(s, e)})
    return sorted(out, key=lambda x: x["s"])


_END = re.compile(r"[.?!…]['\"”’»)\]]*$")
_ABBR = {"mr.", "mrs.", "dr.", "st.", "vs.", "u.s.", "no.", "jr.", "sr.", "nr.", "ul.", "tzv.", "z.b.", "np.", "tj.", "itd."}


def sentences(words: list) -> list:
    """Sentences on the voice clock: {k, text, w0, w1, t0, t1, n, q (question), gap_before, gap_after}."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        tok = w["w"].lower()
        if _END.search(w["w"]) and tok not in _ABBR and not re.fullmatch(r"[a-z]\.", tok):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    sents = []
    for k, idx in enumerate(out):
        a, b = words[idx[0]], words[idx[-1]]
        sents.append({"k": k, "text": " ".join(words[i]["w"] for i in idx), "w0": idx[0], "w1": idx[-1],
                      "t0": a["s"], "t1": b["e"], "n": len(idx), "q": "?" in b["w"], "tags": {}})
    for k, s in enumerate(sents):
        s["gap_before"] = s["t0"] - sents[k - 1]["t1"] if k else s["t0"]
        s["gap_after"] = sents[k + 1]["t0"] - s["t1"] if k + 1 < len(sents) else 99.0
    return sents


def _norm(t: str) -> str:
    return re.sub(r"[^\w]+", " ", str(t).lower()).strip()


def attach_beats(sents: list, beats: list) -> int:
    """Put storyshape's beat tags (job/beats.json = [{i, tag, sentence, t0, t1, payload}]) on our sentences:
    by time overlap when t0/t1 are given, else by the sentence text, else by index. Returns how many attached."""
    n = 0
    for b in beats or []:
        tag = str(b.get("tag") or "").strip().lower()
        tag = ALIAS.get(tag, tag)
        if not tag:
            continue
        hit = None
        if b.get("t0") is not None:
            t0 = float(b["t0"])
            t1 = float(b.get("t1") if b.get("t1") is not None else t0)
            best = max(sents, key=lambda s: min(s["t1"], t1 + 0.05) - max(s["t0"], t0 - 0.05), default=None)
            if best is not None and min(best["t1"], t1 + 0.05) - max(best["t0"], t0 - 0.05) > 0:
                hit = best
        if hit is None and b.get("sentence"):
            want = _norm(b["sentence"]).split()[:7]
            for s in sents:
                if want and _norm(s["text"]).split()[:len(want)] == want:
                    hit = s
                    break
        if hit is None and isinstance(b.get("i"), int) and 0 <= b["i"] < len(sents):
            hit = sents[b["i"]]
        if hit is not None:
            hit["tags"][tag] = b.get("payload") or {}
            if tag == "question":
                hit["q"] = True                        # whisper often writes the hook question with a full stop
            n += 1
    return n


def auto_tags(sents: list, total: float) -> None:
    """Graceful fallback when there is no beats.json (SOUND F2: '?'/'But' regex + pauses the voice already has)."""
    for k, s in enumerate(sents):
        words = s["text"].split()
        first = _norm(words[0]) if words else ""
        tg = s["tags"]
        if s["q"]:
            tg.setdefault("question", {})
        if first in TURN_WORDS and s["t0"] > 20:
            tg.setdefault("turn", {})
        if k and sents[k - 1]["q"] and s["n"] <= 3:
            tg.setdefault("reveal", {})                                   # 1-2-word answer (answer2)
        if re.match(r"^(in |w |v |im |en |à )?(roku |jahr |year )?(1[5-9]\d\d|20\d\d)\b", _norm(s["text"])):
            tg.setdefault("time_jump", {})
        if re.search(r"[„“”\"«»].{12,}[“”\"«»]", s["text"]):
            tg.setdefault("quote", {})
        g = s["gap_after"]
        if g >= 1.25 and k + 1 < len(sents):
            tg.setdefault("door", {"auto": True})                           # the voice already leaves a door
        elif g >= 0.9 and s["n"] <= 15:
            tg.setdefault("button", {"auto": True})
        elif g >= 0.6 and s["n"] <= 6 and not s["q"]:
            tg.setdefault("verdict", {"auto": True})
    if not any("hook_end" in s["tags"] for s in sents):
        # the hook ends at the longest breath between 15 s and 120 s (or 12 % of the film)
        hi = min(120.0, max(30.0, 0.12 * total))
        pool = [s for s in sents if 15.0 <= s["t1"] <= hi and s["gap_after"] < 90]
        if pool:
            best = max(pool, key=lambda s: (round(s["gap_after"], 1), -s["t1"]))
            best["tags"]["hook_end"] = {"auto": True}


# ── the picture plan: only TYPE events matter (ordinary cuts and graphics are silent, L2 / L11) ───────────────
PIC = [("dateline", "date_card"), ("date", "date_card"), ("year", "year_roll"), ("number", "number_card"),
       ("keyword", "keyword_card"), ("chapter", "chapter_card"), ("card", "chapter_card"), ("headline", "headline"),
       ("threed", "3d"), ("3d", "3d"), ("map", "map"), ("spot", "photo"), ("question", "graphic"),
       ("pivot", "graphic"), ("yt_", "footage"), ("clip", "footage")]


def _pic_kind(name: str) -> str:
    n = str(name).lower()
    for key, kind in PIC:
        if key in n:
            return kind
    return "other"


def picture_events(job) -> list:
    """[{t, kind, src}] — every slot START of the picture plan with its type. edit_plan.json (editplan.py) wins,
    then plan.json + plan_meta.json (today's make_video). Empty when the job has neither."""
    job = Path(job)
    out = []
    ep = job / "edit_plan.json"
    if ep.exists():
        try:
            for s in json.loads(ep.read_text(encoding="utf-8")).get("shots") or []:
                kind = str(s.get("kind") or "")
                out.append({"t": float(s.get("t0") or 0), "kind": _pic_kind(kind) if kind not in
                            ("3d", "map", "footage") else kind, "src": kind, "transition": s.get("transition")})
            return sorted(out, key=lambda e: e["t"])
        except (ValueError, TypeError, AttributeError):
            out = []
    pj = job / "plan.json"
    if not pj.exists():
        return out
    try:
        plan = json.loads(pj.read_text(encoding="utf-8"))
        meta = json.loads((job / "plan_meta.json").read_text(encoding="utf-8")) if (job / "plan_meta.json").exists() else {}
    except ValueError:
        return out
    starts = {Path(str(n)).name: float(t) for t, n in (meta.get("mm") or []) if isinstance(t, (int, float))}
    t = 0.0
    for slot in plan:
        if not isinstance(slot, (list, tuple)) or len(slot) < 4:
            continue
        name = Path(str(slot[1])).name
        out.append({"t": starts.get(name, t), "kind": _pic_kind(name), "src": name})
        t += float(slot[3] or 0)
    return sorted(out, key=lambda e: e["t"])


def sound_marks(job) -> list:
    """Kit / device / 3D-board marks handed to the planner (job/sound_marks.json = [{t, name, db, align,
    structural}]); ESSAY/TRAILER keep only the structural ones, SCORE keeps all (F5.5)."""
    f = Path(job) / "sound_marks.json"
    try:
        marks = [m for m in json.loads(f.read_text(encoding="utf-8")) if isinstance(m, dict) and "t" in m]
    except (OSError, ValueError):
        return []
    return _on_screen_only(job, marks)


def _on_screen_only(job, marks: list) -> list:
    """R11 (Robin 10-16, 'Armáda…' 1:20: "random typing sound effect" — the typing / click / whoosh of an XEDIT
    composition that another scene took the seconds of; a later step wrote its cues back): an XEDIT composition's cue
    ("why": "xedit K …") sounds only while composition K is on the timeline (job/plan.json), and only inside it."""
    import re as _re
    try:
        plan = json.loads((Path(job) / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return marks
    spans, t = {}, 0.0
    for e in plan if isinstance(plan, list) else []:
        try:
            name, d = Path(str(e[1])).name, float(e[3])
        except (IndexError, TypeError, ValueError):
            continue
        m = _re.match(r"xedit_(\d\d)_", name)
        if m:
            k = int(m.group(1))
            a, b = spans.get(k, (t, t))
            spans[k] = (min(a, t), max(b, t + d))
        t += d
    try:                                          # where each composition was planned (its cues' own clock)
        planned = {int(c["k"]): float(c["t0"]) for c in json.loads((Path(job) / "xedit" / "plan.json").read_text(
            encoding="utf-8")).get("compositions") or []}
    except (OSError, ValueError, KeyError, TypeError):
        planned = {}
    out = []
    for mk in marks:
        m = _re.match(r"xedit (\d+) ", str(mk.get("why") or ""))
        if str(mk.get("src") or "") == "xedit" and m:
            k = int(m.group(1))
            sp = spans.get(k)
            if sp is None:
                continue                          # the composition is not in the film: no sound of it
            tm = float(mk["t"])
            if not (sp[0] - 0.3 <= tm <= sp[1] + 0.3) and k in planned:
                tm = tm + sp[0] - planned[k]      # it plays elsewhere: its cue moves with it
                mk = dict(mk, t=round(tm, 3))
            if not (sp[0] - 0.3 <= tm <= sp[1] + 0.3):
                continue
        out.append(mk)
    return out


# ── the cue sheet (C1-C3, L4) ─────────────────────────────────────────────────────────────────────────────
def _targeted(payload) -> bool:
    return isinstance(payload, dict) and (payload.get("word") is not None or payload.get("t") is not None)


def _tag_strength(s_close: dict, s_open: dict) -> tuple:
    best = (0, "", "")
    for t in s_close["tags"]:
        if t in CLOSE and CLOSE[t] > best[0]:
            best = (CLOSE[t], t, "close")
    for t, pl in s_open["tags"].items():
        if t in OPEN and OPEN[t] > best[0] and not _targeted(pl):
            best = (OPEN[t], t, "open")
    return best


def _word_at(words: list, s: dict, pl: dict):
    """The word an OPEN tag points at inside its sentence (payload {"word": "nuclear"} or {"t": 20.86})."""
    idx = range(s["w0"], s["w1"] + 1)
    if pl.get("t") is not None:
        return min(idx, key=lambda j: abs(words[j]["s"] - float(pl["t"])))
    want = _norm(pl["word"])
    return next((j for j in idx if _norm(words[j]["w"]).startswith(want)), None)


def candidates(sents: list, words: list = None) -> list:
    """Every sentence boundary as a possible cue change: its tag strength + how well a pause hides the swap.
    An OPEN tag aimed at one word (T5 pre-lap ON the withheld noun, y03 05:27.49) is a candidate of its own."""
    out = []
    for k in range(len(sents) - 1):
        a, b = sents[k], sents[k + 1]
        st, why, side = _tag_strength(a, b)
        g = max(0.0, b["t0"] - a["t1"])
        out.append({"k": k, "t_end": a["t1"], "t_next": b["t0"], "gap": g, "tag": st, "why": why or "neutral",
                    "side": side, "score": st + min(3.0, 2.0 * g)})
    for k, s in enumerate(sents):
        for tag, pl in s["tags"].items():
            if tag not in OPEN or not _targeted(pl) or not words:
                continue
            j = _word_at(words, s, pl)
            if j is None:
                continue
            te = words[j - 1]["e"] if j else 0.0
            g = max(0.0, words[j]["s"] - te)
            out.append({"k": max(0, k - 1) if j == s["w0"] else k, "t_end": te, "t_next": words[j]["s"], "gap": g,
                        "tag": OPEN[tag], "why": tag, "side": "open", "score": OPEN[tag] + min(3.0, 2.0 * g),
                        "word": j})
    return sorted(out, key=lambda c: c["t_next"])


def pick_changes(cands: list, total: float, register: str, hook_end: float, last_word: float) -> list:
    """Greedy cue-change selection: strong story doors are always taken (>= cue_hard apart); otherwise the best
    boundary in [cue_min, cue_max] after the last change (tag first, then the longer pause, then the target)."""
    R = REG[register]
    picks, last = [], 0.0
    limit = last_word - max(8.0, R["cue_hard"])                 # the ending is designed on its own (C9)
    while True:
        r = _rate(register, last / max(1.0, total))
        lo, tgt, hi, hard = R["cue_min"] * r, R["cue_target"] * r, R["cue_max"] * r, R["cue_hard"] * r
        pool = [c for c in cands if last + hard <= c["t_next"] < limit]
        if not pool:
            break
        in_hook = last < hook_end - 1.0
        if in_hook:
            # the cold open keeps its cue to HOOK_END unless the story itself turns (y08 drops, y04 door 1)
            win = [c for c in pool if c["t_next"] <= hook_end + 0.5 and (c["tag"] >= 9 or c["why"] == "hook_end")]
            if not win:
                win = [c for c in pool if c["t_next"] > hook_end - 0.5][:1]
            if win and win[0]["why"] == "hook_end":
                nxt = [c for c in cands if c["tag"] >= 7 and c["why"] != "hook_end"
                       and win[0]["t_next"] < c["t_next"] <= win[0]["t_next"] + 15.0]
                if nxt:                                  # y09 00:59.6 breath + boom, new cue on the era line 01:10.89
                    win[0]["breath"] = True
                    win = nxt[:1]
        else:
            win = [c for c in pool if c["t_next"] <= last + hi]
            strong = [c for c in win if c["tag"] >= 9]
            medium = [c for c in win if c["tag"] >= 7]
            if strong or medium:
                first = (strong or medium)[0]
                near = [c for c in win if c["tag"] >= 7 and first["t_next"] <= c["t_next"] <= first["t_next"] + 10.0]
                if strong:
                    near = [c for c in near if c["tag"] >= 9] or [first]
                win = [max(near, key=lambda c: (round(min(c["gap"], 1.5), 1), -c["t_next"]))]
            elif win:
                mid = [c for c in win if c["t_next"] >= last + lo] or win
                win = [max(mid, key=lambda c: (c["score"], c["gap"], -abs(c["t_next"] - last - tgt)))]
            else:
                win = pool[:1]                                    # nothing inside cue_max: the next boundary
        if not win:
            break
        pick = win[0]
        picks.append(pick)
        last = pick["t_next"]
    return picks


# ── joins: HOW one cue gives way to the next (C3 timing, D1 silences, L8 hole-before-hit, L14 peak on picture) ─
def _join_kind(c: dict, register: str) -> str:
    """The register's turn device (Part B): ESSAY doors (y04), TRAILER button-silence-hit (y09), SCORE drops (y08)."""
    why, g = c["why"], c["gap"]
    if why == "hook_end":
        return "idea"
    if c["side"] == "close":
        if why in ("door", "death_line") or (why == "button" and register != "essay"):
            return {"essay": "door", "trailer": "button", "score": "drop"}[register]
        return "swap"                                    # verdict / decision / setpiece_out: a swap in the pause
    if why == "time_jump":                               # silence before a big jump (y07), else a type hit (y06)
        return {"essay": "door" if g >= 0.9 else "swap_hit", "trailer": "button" if g >= 0.9 else "swap_hit",
                "score": "drop"}[register]
    if why == "aftermath":
        return "door" if register == "essay" else "drop"
    return {"turn": "turn", "reveal": "reveal", "climax": "reveal", "name_first": "reveal", "punch": "reveal",
            "setpiece_in": "slam", "score_block": "prelap"}.get(why, "swap")


def join(c: dict, register: str, hit: str) -> dict:
    """{kind, out_t, release, in_t, in, silences, sfx, pause} for one change. Holes go only into the pause the
    voice has; when it is too short the join degrades and asks cinema.apply_pauses for the room (F3)."""
    kind = _join_kind(c, register)
    te, tn, g = c["t_end"], c["t_next"], c["gap"]
    f = 1.0 / FPS
    J = {"kind": kind, "why": c["why"], "silences": [], "sfx": [], "pause": None,
         "out_t": te + min(0.15, 0.3 * g), "release": 0.30, "in_t": tn - 0.10, "in": "swap"}

    def sil(t0, t1, typ, why):
        lo, hi, depth, scope = SIL[typ]
        t1 = min(t1, t0 + hi)
        if t1 - t0 >= min(lo, 0.25):
            J["silences"].append({"t": round(t0, 3), "dur": round(t1 - t0, 3), "type": typ, "depth_db": depth,
                                  "scope": scope, "why": why})
            return True
        return False

    if kind == "door":                       # y04: fade 0.20-0.35 s -> 0.49-0.70 s dead air -> cue ON the word + sub
        need = 0.9
        if g < 0.55:
            J["kind"], kind = "swap", "swap"
        else:
            J["in_t"], J["in"] = min(tn - 0.05, te + 0.30 + SIL["door"][1]), "after_hole"
            s0 = max(te + 0.05 + 0.25, J["in_t"] - SIL["door"][1])
            J["out_t"], J["release"] = s0 - 0.25, 0.25
            sil(s0, J["in_t"], "door", c["why"])
            J["sfx"].append({"t": round(J["in_t"] + 0.05 + 2 * f, 3), "name": hit, "db": -3.0, "align": "peak",
                             "why": "door entry"})
        if g < need:
            J["pause"] = {"after_word": None, "s": 1.0, "why": "door", "have": round(g, 2)}
    elif kind == "button":                   # y09: music decays 0.1-1.8 s, true silence ~1 s, hit swells in, cue on the cut
        s1 = min(tn - 0.25, te + 0.10 + 1.8 + SIL["button"][1])    # a very long gap: the picture's cut comes inside it
        s0 = max(te + 0.40, s1 - 1.0)                               # median 1.0 s (0.25-1.75)
        J["out_t"], J["release"] = te + 0.10, min(1.8, max(0.3, s0 - te - 0.10))
        J["in_t"], J["in"] = s1 + 0.12, "hit"                       # cut = first word - 4 f
        if not sil(s0, s1, "button", c["why"]):
            sil(te + 0.10, tn - 0.10, "micro", c["why"])
        J["sfx"].append({"t": round(s1 + 0.05, 3), "name": hit, "db": -2.0, "align": "peak", "why": "button hit"})
        if g < 1.0:
            J["pause"] = {"after_word": None, "s": 1.3, "why": "button", "have": round(g, 2)}
    elif kind == "drop":                     # y08: stop 0.10 s after the last word, near-silence, re-entry 0.09 s early
        J["out_t"], J["release"] = min(te + 0.10, tn - 1.20), 0.20
        J["in_t"], J["in"] = min(tn - 0.09, J["out_t"] + 1.65), "hit"     # 0.8-1.7 s dropout, re-entry on the beat
        typ = "death" if c["why"] == "death_line" else "button"
        if not sil(J["out_t"] + 0.05, J["in_t"] - 0.01, typ, c["why"]):
            sil(J["out_t"] + 0.05, J["in_t"] - 0.01, "micro", c["why"])
        if J["silences"] and J["silences"][-1]["t"] < te:     # the drop starts under the last words: music only
            J["silences"][-1]["scope"] = "bed"
        J["sfx"].append({"t": round(J["in_t"], 3), "name": hit, "db": -2.0, "align": "attack", "why": "drop re-entry"})
        if c["why"] == "death_line" and g < 1.2:
            J["pause"] = {"after_word": None, "s": 1.3, "why": "death_line", "have": round(g, 2)}
    elif kind == "idea":                     # hook end: hard stop, 0.8-2.8 s, the story starts on a bigger hit (C7)
        J["out_t"], J["release"] = te + 0.10, 0.15
        J["in_t"], J["in"] = tn - 0.10, "after_hole"
        if not sil(te + 0.25, tn - 0.12, "idea", "hook_end"):
            sil(te + 0.20, tn - 0.08, "micro", "hook_end")
        J["sfx"].append({"t": round(tn + 2 * f, 3), "name": "sub_boom", "db": 1.0, "align": "peak", "why": "story start"})
        if g < 1.0:
            J["pause"] = {"after_word": None, "s": 1.5, "why": "hook_end", "have": round(g, 2)}
    elif kind == "turn":                     # weight enters 0.3-1.1 s BEFORE the turn word (C3, y02 13:08.6)
        J["in_t"], J["in"] = tn - 0.30, "hit"
        J["out_t"], J["release"] = te + min(0.1, 0.3 * g), 0.30
        if register == "trailer" and g >= 1.0:                                     # y03 T1 drop-riser-boom
            J["sfx"].append({"t": round(tn - 0.45, 3), "name": "riser", "db": -8.0, "align": "end", "dur": min(1.8, g),
                             "why": "turn riser"})
            J["sfx"].append({"t": round(tn - 0.45, 3), "name": "sub_boom", "db": -3.0, "align": "peak", "why": "turn"})
        elif register == "score":
            J["sfx"].append({"t": round(tn - 0.09, 3), "name": "sub_drop", "db": -3.0, "align": "attack", "why": "turn"})
        else:
            J["sfx"].append({"t": round(tn + 0.2, 3), "name": "low_swell", "db": -6.0, "align": "end", "why": "turn"})
    elif kind == "reveal":                   # suck-out 0.36-0.45 s -> boom +3 f -> new cue on the word (y09 00:57.77)
        J["in_t"], J["in"] = tn - 0.02, "hit"
        J["out_t"], J["release"] = max(te, tn - 0.45), 0.05
        if not sil(max(te + 0.02, tn - 0.42), tn - 0.02, "suckout", c["why"]):
            sil(max(te + 0.02, tn - 0.15), tn - 0.02, "micro", c["why"])
        J["sfx"].append({"t": round(tn + 3 * f, 3), "name": hit if hit != "sub_drop" else "sub_boom", "db": -1.0,
                         "align": "peak", "why": c["why"]})
    elif kind == "swap_hit":
        J["in_t"], J["in"] = tn - 0.05, "hit"
        J["sfx"].append({"t": round(tn + 2 * f, 3), "name": hit if hit != "sub_drop" else "sub_boom", "db": -3.0,
                         "align": "peak", "why": c["why"]})
    elif kind == "slam":
        J["in_t"], J["in"] = tn - 0.05, "hit"
        J["out_t"], J["release"] = tn - 0.15, 0.10
        J["auto"] = [[round(max(te - 4.0, tn - 4.0), 3), "hp", 1.0, 3.5]]        # tension by subtraction
    elif kind == "prelap":                   # the new world is heard 1.5-2.5 s before its first word (y15, y12)
        J["in_t"], J["in"] = tn - min(2.0, 1.5 + g), "prelap"
        J["out_t"], J["release"] = J["in_t"] + 0.1, 0.35
    return J


# ── roles + states inside a cue ────────────────────────────────────────────────────────────────────────────
def _role(k: int, n: int, why: str, t0: float, total: float, used: set, sec: list, register: str) -> str:
    if k == 0:
        return "COLD"
    tags = set(why.split("|"))
    inner = [t for s in sec for t in s["tags"]]
    if tags & {"setpiece_in", "score_block"}:
        return "ACTION"
    if tags & {"death_line", "aftermath"}:
        return "AFTERMATH"
    if "climax" in tags or ("CLIMAX" not in used and 0.72 <= t0 / max(1.0, total) <= 0.9 and k < n - 1):
        return "CLIMAX"                                   # a pool never used earlier, the last act only (C6, y08)
    if inner.count("quote") + inner.count("opinion") >= 2:
        return "EVIDENCE"
    if tags & {"turn", "reveal", "name_first"}:
        return "TENSION"
    cyc = CYCLE[register]
    return cyc[(k - 1) % len(cyc)]


def _states(cue: dict, sec: list, R: dict, auto: list) -> None:
    """Bass in/out + thin inside one cue (C4): bass OUT 0-1 s before quotes/opinions (y02 08:19.4), IN 0.3-1.1 s
    before verdicts (y02 13:08.6); an ESSAY turn flips the bass on the word (y11 bass switch)."""
    bass = cue["bass"]
    for s in sec:
        tg = s["tags"]
        if s["t0"] - 0.5 <= cue["t0"] + 0.5:
            continue
        if ("quote" in tg or "opinion" in tg) and bass == "on":
            auto += [[round(s["t0"] - 0.5, 3), "hp", 1.0, 0.3], [round(s["t0"] - 0.5, 3), "thin_db", R["thin_db"], 0.3],
                     [round(s["t1"] + 0.3, 3), "hp", 0.0, 0.4], [round(s["t1"] + 0.3, 3), "thin_db", 0.0, 0.4]]
            cue["state"] += [[round(s["t0"] - 0.5, 2), "thin"], [round(s["t1"] + 0.3, 2), "full"]]
        elif "verdict" in tg and bass == "off" and not tg["verdict"].get("auto"):
            auto.append([round(s["t0"] - 0.7, 3), "hp", 0.0, 0.25])
            cue["state"].append([round(s["t0"] - 0.7, 2), "full"])
            bass = "on"
        elif "turn" in tg and R is REG["essay"]:
            bass = "off" if bass == "on" else "on"
            auto.append([round(s["t0"] - 0.3, 3), "hp", 1.0 if bass == "off" else 0.0, 0.25])
            cue["state"].append([round(s["t0"] - 0.3, 2), "hp" if bass == "off" else "full"])


# ── budgets (F1): body SFX/min by register, hook <= 12 in the first 17 s, holes 4-8 %, silence spacing ─────────
PRIO = {"frame0": 10, "door entry": 9, "button hit": 9, "story start": 9, "drop re-entry": 9, "end": 9, "reveal": 8,
        "year_roll": 7, "date_card": 6, "hero_number": 7, "keyword_card": 7, "turn": 5, "turn riser": 4,
        "3d entry": 4, "chapter_card": 4, "headline": 5, "place": 3, "mark": 6, "hook beat": 5, "time_jump": 7,
        "climax": 8, "name_first": 7, "punch": 6, "accent": 6, "setpiece": 8}


def _budget(sfx: list, hook_end: float, total: float, register: str) -> list:
    own = [e for e in sfx if e.get("why") == "xedit"]               # XEDIT R6: every composition event keeps its cue
    sfx = [e for e in sfx if e.get("why") != "xedit"]
    if own:
        return sorted(_budget(sfx, hook_end, total, register) + own, key=lambda e: e["t"])
    hook = [e for e in sfx if e["t"] < hook_end]
    body = [e for e in sfx if e["t"] >= hook_end]
    first = [e for e in hook if e["t"] < 17.0]
    if len(first) > 12:                                                    # y05: <= 12 designed events in 17 s
        keep = sorted(first, key=lambda e: -PRIO.get(e["why"], 5))[:12]
        hook = [e for e in hook if e["t"] >= 17.0 or e in keep]
    cap = int(REG[register]["sfx_min"] * max(1.0, (total - hook_end) / 60.0) + 0.5)
    if len(body) > cap:
        keep = sorted(body, key=lambda e: (-PRIO.get(e["why"], 5), e["t"]))[:cap]
        body = [e for e in body if e in keep]
    return sorted(hook + body, key=lambda e: e["t"])


def _spaced(joins: list, register: str) -> None:
    """Button silences never within 60 s (y09); doors/drops >= 25 s apart (y04 doors 29-40 s apart, 7 in 9.4 min) —
    a change too close to the last one keeps its cue swap but loses the silence and its hit."""
    gap = {"button": 60.0, "door": 25.0, "drop": 10.0 if register == "score" else 25.0}
    last = {}
    for J in joins:
        k = J["kind"]
        if k not in gap or not J["silences"]:
            continue
        t = J["silences"][0]["t"]
        if t - last.get(k, -1e9) < gap[k]:
            J["silences"], J["kind"] = [], "swap"
            J["sfx"] = [e for e in J["sfx"] if e["why"] not in ("button hit", "door entry", "drop re-entry")]
            J["in"], J["release"] = "swap", 0.3
        else:
            last[k] = t


# ── the planner ───────────────────────────────────────────────────────────────────────────────────────────
HOOK_KIT = {"essay": "booms", "trailer": "drone", "score": "booms"}


def build(words: list, beats: list = None, total: float = None, register: str = "essay", hook_kit: str = None,
          pictures: list = None, marks: list = None, knobs: dict = None, pauses: list = None) -> dict:
    """The sound plan for one voice. words = load_words(...), beats = job/beats.json rows (optional), pauses = the
    dry voice's real pauses [(a, b)] (voice_pauses; None = the word clock's gaps stand in for them)."""
    register = register if register in REG else "essay"
    R, knobs = REG[register], dict(knobs or {})
    hit = str(knobs.get("hit_material") or R["hit"])
    kit = hook_kit or knobs.get("hook_kit") or HOOK_KIT[register]
    sents = sentences(words)
    if not sents:
        return {"version": VERSION, "register": register, "cues": [], "silences": [], "sfx": [], "auto": []}
    last_word = sents[-1]["t1"]
    total = float(total or last_word + 2.0)
    n_tagged = attach_beats(sents, beats) if beats else 0
    for k, s in enumerate(sents):                     # a DOOR tagged on the line it OPENS moves to the line before
        if k and s["tags"].get("door", {}).get("at") == "start":
            sents[k - 1]["tags"]["door"] = s["tags"].pop("door")
    if not n_tagged:
        auto_tags(sents, total)
    elif not any("hook_end" in s["tags"] for s in sents):
        tmp = [dict(s, tags={}) for s in sents]
        auto_tags(tmp, total)
        for a, b in zip(sents, tmp):
            if "hook_end" in b["tags"]:
                a["tags"]["hook_end"] = b["tags"]["hook_end"]
    he = next((s for s in sents if "hook_end" in s["tags"]), None)
    hook_end = (he["t1"] + min(he["gap_after"], 3.0)) if he else min(60.0, total)

    cands = candidates(sents, words)
    picks = pick_changes(cands, total, register, hook_end, last_word)
    joins = [join(c, register, hit) for c in picks]
    voice_pauses = []
    for J, c in zip(joins, picks):
        if J["pause"]:
            J["pause"]["after_word"] = sents[c["k"]]["w1"]
            voice_pauses.append(J["pause"])
    _spaced(joins, register)
    # the ONE true digital silence (y01 02:07.3): the biggest time jump (else the longest door) with room for it
    pool = [J for J in joins if J["silences"] and J["kind"] in ("door", "idea", "button") and J["why"] != "hook_end"]
    pool.sort(key=lambda J: (J["why"] == "time_jump", J["silences"][0]["dur"]), reverse=True)
    if pool and pool[0]["silences"][0]["dur"] >= 0.8:
        s0 = pool[0]["silences"][0]
        s0.update(type="true", depth_db=SIL["true"][2], dur=round(min(s0["dur"], 0.9), 3))

    cues, auto, sfx, silences = [], [], [], []
    for J in joins:
        silences += J["silences"]
        sfx += J["sfx"]
        auto += J.get("auto") or []
    used = set()
    for k in range(len(joins) + 1):
        t0 = 0.0 if k == 0 else joins[k - 1]["in_t"]
        if k < len(joins):
            out_t, rel, out_kind = joins[k]["out_t"], joins[k]["release"], joins[k]["kind"]
        else:                                          # C9: hard stop after the last word (score: on it)
            out_t, rel, out_kind = last_word + (0.10 if register == "score" else 0.70), 0.20, "stop"
        sec = [s for s in sents if t0 - 0.5 <= s["t0"] < out_t]
        why = "frame0" if k == 0 else joins[k - 1]["why"]
        role = _role(k, len(joins) + 1, why, t0, total, used, sec, register)
        used.add(role)
        bass, mood = ROLES[role]
        cue = {"t0": round(t0, 3), "t1": round(out_t + rel, 3), "role": role, "mood": mood, "bass": bass,
               "in": "frame0" if k == 0 else joins[k - 1]["in"], "in_t": round(t0, 3), "out": out_kind,
               "out_t": round(out_t, 3), "release": rel, "why": why, "state": []}
        level = R["setpiece_db"] if role in ("ACTION", "CLIMAX") else R["bed_db"] - (3.0 if role in (
            "EVIDENCE", "REFLECT", "AFTERMATH") else 0.0)
        auto += [[cue["t0"], "bed_db", level, 0.03], [cue["t0"], "hp", 0.0 if bass == "on" else 1.0, 0.05]]
        _states(cue, sec, R, auto)
        cues.append(cue)
    # the designed ending (C9 (1)/(2)): boom 1.3 s after the last word, then digital silence, then an outro cue
    sfx.append({"t": round(last_word + 1.3, 3), "name": "sub_boom", "db": -2.0, "align": "peak", "tail": "toll",
                "why": "end"})
    e0 = last_word + 3.1
    if total - e0 >= 1.5:
        silences.append({"t": round(e0, 3), "dur": round(min(4.0, total - e0), 3), "type": "end",
                         "depth_db": SIL["end"][2], "scope": "mix", "why": "end"})
    if total - last_word >= 8.0:
        t0 = e0 + 1.5
        cues.append({"t0": round(t0, 3), "t1": round(total, 3), "role": "OUTRO", "mood": ROLES["OUTRO"][1],
                     "bass": "on", "in": "after_hole", "in_t": round(t0, 3), "out": "fade", "out_t": round(total - 1.5, 3),
                     "release": 1.5, "why": "outro", "state": []})
        auto += [[round(t0, 3), "bed_db", R["bed_db"] + 6.0, 0.03], [round(t0, 3), "hp", 0.0, 0.05]]
    ctx = {"sents": sents, "hook_end": hook_end, "kit": kit, "register": register, "R": R, "hit": hit,
           "total": total, "joins": joins, "last_word": last_word, "pauses": voice_pauses, "words": words,
           "voice_gaps": pauses}
    sfx += hook_events(ctx, silences, auto)
    sfx += accents(ctx, cands, picks, silences)
    sfx += picture_sfx(ctx, pictures or [], sfx)
    sfx += tag_sfx(ctx, marks or [])
    silences += fact_holes(ctx, silences, cues)
    auto += gap_lifts(ctx, silences)
    sfx = _budget(sorted(sfx, key=lambda e: e["t"]), hook_end, total, register)
    plan = {"version": VERSION, "register": register, "hook_kit": kit, "total": round(total, 3),
            "last_word": round(last_word, 3), "hook_end": round(hook_end, 3), "knobs": knobs,
            "cues": cues, "silences": sorted(silences, key=lambda s: s["t"]), "sfx": sfx,
            "auto": sorted(auto, key=lambda a: a[0]), "voice_pauses": voice_pauses,
            "mix": {"duck_db": R["duck_db"], "bed_db": R["bed_db"], "lift_db": R["lift_db"], "ride_db": R.get("ride_db"),
                    "lufs": -14.0, "tp": -1.5},
            "tags_from": "beats.json" if n_tagged else "fallback (regex + voice pauses)"}
    plan["stats"] = stats(plan)
    return plan


def accents(ctx: dict, cands: list, picks: list, silences: list) -> list:
    """Story turns that are NOT cue changes still sound (L3, L8): a reveal / name / punch gets a suck-out in its
    pause and a boom +3 f (y09 00:57.77-00:58.18, y04 00:20.50-00:20.86); a turn gets the register's low move
    (ESSAY low swell y15 01:19.71, TRAILER turn thud y02 06:49.50, SCORE sub drop y08)."""
    reg, f, out = ctx["register"], 1.0 / FPS, []
    taken = [c["t_next"] for c in picks]
    for c in cands:
        why, tn, g = c["why"], c["t_next"], c["gap"]
        if c.get("breath"):
            lo, hi, depth, scope = SIL["idea"]
            if g >= 0.6:
                d = min(hi, g - 0.35)
                silences.append({"t": round(c["t_end"] + 0.25, 3), "dur": round(d, 3), "type": "idea" if d >= lo
                                 else "micro", "depth_db": depth if d >= lo else SIL["micro"][2], "scope": "mix",
                                 "why": "hook_end"})
            out.append({"t": round(tn + 2 * f, 3), "name": "sub_boom", "db": 1.0, "align": "peak", "why": "story start"})
            continue
        if c["side"] != "open" or any(abs(tn - t) < 1.0 for t in taken):
            continue
        if why in ("reveal", "name_first", "punch", "climax"):
            if True:
                lo, hi, depth, scope = SIL["suckout"] if g >= 0.4 else SIL["micro"]
                d = min(hi, g - 0.04) if g >= 0.12 else 0.35          # bed only: never touches the voice
                silences.append({"t": round(tn - 0.02 - d, 3), "dur": round(d, 3), "type": "suckout" if g >= 0.4
                                 else "micro", "depth_db": depth, "scope": "bed", "why": why})
            out.append({"t": round(tn + 3 * f, 3), "name": "sub_boom", "db": -3.0, "align": "peak", "why": why})
        elif why == "turn":
            if reg == "essay":
                out.append({"t": round(tn + 0.2, 3), "name": "low_swell", "db": -8.0, "align": "end", "why": "turn"})
            elif reg == "score":
                out.append({"t": round(tn - 0.09, 3), "name": "sub_drop", "db": -4.0, "align": "attack", "why": "turn"})
    return out


def hook_events(ctx: dict, silences: list, auto: list) -> list:
    """Frame 0 + the hook kit (C7, L1, L12): booms per beat (y05), drone/burst riser into the hook's hard stop
    (y15, y03), dry quote -> breath boom (y01), accel ramp (y09). The hook may run hotter (+2..+6 dB, M2)."""
    sents, he, kit, R = ctx["sents"], ctx["hook_end"], ctx["kit"], ctx["R"]
    out = []
    if kit in ("booms", "burst", "ramp"):
        out.append({"t": 0.05, "name": "sub_boom", "db": 0.0, "align": "attack", "why": "frame0"})
    elif kit == "dry_quote":
        g = next((s for s in sents if s["gap_after"] >= 1.5 and s["t1"] < 30.0), None)
        if g:
            out.append({"t": round(g["t1"] + 0.15, 3), "name": "sub_boom", "db": 0.0, "align": "attack", "why": "frame0"})
    if R["hook_lift_db"]:
        auto += [[0.0, "hook_db", R["hook_lift_db"], 0.0], [round(max(1.0, he - 1.0), 3), "hook_db", 0.0, 1.0]]
    if kit == "booms":
        for s in sents[1:]:
            if s["t0"] >= min(17.0, he - 0.5):
                break
            out.append({"t": round(s["t0"] - 0.3, 3), "name": "sub_boom", "db": -6.0, "align": "peak", "why": "hook beat"})
        q = next((s for s in sents if s["q"] and s["t1"] < he), None)
        if q and q["gap_after"] < 0.45:                                       # room for the dropout (F3)
            ctx["pauses"].append({"after_word": q["w1"], "s": 0.6, "why": "question", "have": round(q["gap_after"], 2)})
        if q and q["gap_after"] >= 0.45:                                      # y05 00:10.6 question dropout
            silences.append({"t": round(q["t1"] + 0.02, 3), "dur": round(min(0.5, q["gap_after"] - 0.05), 3),
                             "type": "question", "depth_db": SIL["question"][2], "scope": "mix", "why": "hook ?"})
    if kit == "ramp":
        g = next((s for s in sents if s["gap_after"] >= 1.5 and s["t1"] < min(30.0, he)), None)
        if g:
            t = g["t1"] + g["gap_after"] + 3.0 / FPS
            out += [{"t": round(t, 3), "name": "riser", "db": -9.0, "align": "end", "dur": min(1.4, g["gap_after"]),
                     "why": "hook beat"},
                    {"t": round(t, 3), "name": "sub_boom", "db": 0.0, "align": "peak", "why": "hook beat"}]
    stop = next((J for J in ctx["joins"] if J["why"] == "hook_end"), None)
    if stop and kit in ("drone", "burst"):
        out.append({"t": round(stop["out_t"], 3), "name": "riser", "db": -6.0 if kit != "ramp" else -9.0,
                    "align": "end", "dur": 2.5 if kit != "ramp" else 1.4, "why": "hook beat"})
    return out


def picture_sfx(ctx: dict, pics: list, have: list) -> list:
    """Type events of the picture plan (Part S): date < year roll < keyword (y06 ladder), ONE hero number slam
    (y05 05:36.91), chapter cards per register, the one headline that turns the story, entries into 3D.
    Maps, pins, labels, photos, captions, counters, footage cuts: SILENT."""
    reg, he = ctx["register"], ctx["hook_end"]
    turns = [s["t0"] for s in ctx["sents"] if {"turn", "reveal"} & set(s["tags"])]
    near = lambda t: any(abs(t - e["t"]) < 0.8 for e in have + out)
    out, hero, last3d, heads, kw = [], False, -99.0, 0, False
    for p in pics:
        t, kind = p["t"], p["kind"]
        if kind == "date_card" and t >= he and not near(t):
            out.append({"t": round(t + 0.1, 3), "name": "sub_boom", "db": -6.0, "align": "peak", "why": "date_card"})
        elif kind == "year_roll" and not near(t):
            out += [{"t": round(t + 0.1, 3), "name": "sub_boom", "db": -3.0, "align": "peak", "why": "year_roll"},
                    {"t": round(t + 0.1, 3), "name": "rumble", "db": -12.0, "align": "attack", "why": "year_roll"}]
        elif kind == "keyword_card" and not kw:
            kw = True
            out.append({"t": round(t + 0.3, 3), "name": "braam", "db": 0.0, "align": "attack", "why": "keyword_card"})
        elif kind == "number_card" and not hero and t >= he:
            hero = True
            out += [{"t": round(t - 2 / FPS, 3), "name": "stamp_thud", "db": -4.0, "align": "peak", "why": "hero_number"},
                    {"t": round(t + 0.05, 3), "name": "rumble", "db": -12.0, "align": "attack", "why": "hero_number"}]
        elif kind == "chapter_card" and not near(t):
            if reg == "trailer":
                out += [{"t": round(t, 3), "name": "whoosh", "db": -12.0, "align": "end", "why": "chapter_card"},
                        {"t": round(t + 3.5 / FPS, 3), "name": "sub_boom", "db": -4.0, "align": "peak", "why": "chapter_card"}]
            elif reg == "score":
                out += [{"t": round(t, 3), "name": "bell", "db": -10.0, "align": "attack", "why": "chapter_card"}]
        elif kind == "headline" and heads < 2 and any(abs(t - x) < 2.0 for x in turns) and not near(t):
            heads += 1
            out.append({"t": round(t, 3), "name": "sub_boom", "db": -5.0, "align": "peak", "why": "headline"})
        elif kind == "3d" and t - last3d >= 20.0 and not near(t + 0.5):
            out.append({"t": round(t + 0.5, 3), "name": "sub_boom", "db": -8.0, "align": "peak", "why": "3d entry"})
        if kind == "3d":
            last3d = t
    return out


def tag_sfx(ctx: dict, marks: list) -> list:
    """Beat-tag events that are not cue changes (place-list thumps y05 03:51.76, a hero number from the script)
    + the kit/device/3D marks the register allows (F5.5)."""
    out = []
    for s in ctx["sents"]:
        tg = s["tags"]
        for t in (tg.get("place_list") or {}).get("t") or []:
            out.append({"t": round(float(t) + 2 / FPS, 3), "name": "sub_thump", "db": -6.0, "align": "attack", "why": "place"})
        if "hero_number" in tg:
            t = float((tg["hero_number"] or {}).get("t") or s["t0"])
            out += [{"t": round(t - 2 / FPS, 3), "name": "stamp_thud", "db": -4.0, "align": "peak", "why": "hero_number"},
                    {"t": round(t + 0.05, 3), "name": "rumble", "db": -12.0, "align": "attack", "why": "hero_number"}]
    for m in xedit_marks(ctx, marks):
        if ctx["register"] == "score" or m.get("structural"):
            # XEDIT R6 (HOOKS/xedit.md): a composition's own cue is "xedit" — never thinned by the budget (only XEDIT
            # looks write src=xedit marks, so every other style plans exactly as before)
            ev = {"t": round(float(m["t"]), 3), "name": str(m.get("name") or "sub_boom"),
                  "db": float(m.get("db", -6.0)), "align": m.get("align", "attack"),
                  "why": "xedit" if str(m.get("src") or "") == "xedit" else "mark"}
            if m.get("meter"):
                ev["meter"] = m["meter"]
            out.append(ev)
    return out


def _gaps(ctx: dict, min_s: float) -> list:
    spans = ctx.get("voice_gaps")
    if not spans:                                     # no voice: the word clock's own gaps
        w = ctx.get("words") or []
        spans = [(a["e"], b["s"]) for a, b in zip(w, w[1:])]
    return [(a, b) for a, b in spans if b - a >= min_s]


def _in_pause(ctx: dict, t: float, min_s: float) -> bool:
    """t lies in a real pause of the voice (>= min_s), or on the first word right after one (<= 0.15 s in)."""
    return any(a - 0.05 <= t <= b + 0.15 for a, b in _gaps(ctx, min_s))


def _nudge(ctx: dict, t: float, min_s: float, reach: float) -> float:
    """A soft cue under a word moves into the nearest real pause within `reach` s (its edge, 0.05 s inside)."""
    gaps = _gaps(ctx, min_s)
    if reach <= 0 or any(a <= t <= b for a, b in gaps):
        return t
    best = None
    for a, b in gaps:
        x = min(max(t, a + 0.05), b - 0.05)
        if abs(x - t) <= reach and (best is None or abs(x - t) < abs(best - t)):
            best = x
    return t if best is None else round(best, 3)


def xedit_marks(ctx: dict, marks: list) -> list:
    """XEDIT's marks (src xedit / xedit-labels) under the register's policy (XEDIT above). Idempotent, and marks
    written by an older xedit/dlc.py (R6 levels, no role) are brought under it too: there every xedit "click" was
    R6's companion (SFX_MAP never names a click) and a whoosh on the composition's first mark its entry."""
    P = xedit_policy(ctx["register"])
    if P["cue_db"] is None and P["click"]:            # TRAILER / SCORE: as XEDIT wrote them
        return marks
    groups = {}
    for m in marks:
        if str(m.get("src") or "") == "xedit":
            groups.setdefault(str(m.get("why")), []).append(m)

    def role(m, g):
        if m.get("role"):
            return m["role"]
        if m.get("name") == "click":
            return "click"
        t0 = min(float(x["t"]) for x in g)
        return "entry" if m.get("name") == "whoosh" and float(m["t"]) - t0 < 0.01 else "cue"
    out = []
    for m in marks:
        src = str(m.get("src") or "")
        if src == "xedit-labels":
            out.append(dict(m, db=round(min(float(m.get("db", -12.0)), P["label_db"]), 1), meter=P["meter"]))
            continue
        if src != "xedit":
            out.append(m)
            continue
        g, t, name = groups[str(m.get("why"))], float(m["t"]), str(m.get("name"))
        r = role(m, g)
        if r == "click" and not P["click"]:
            continue
        intro = t < XEDIT_INTRO_S
        boost = float(P["intro_db"] or 0.0) if intro else 0.0
        if r == "entry":
            calm = m["calm"] if "calm" in m else not any(role(x, g) == "cue" for x in g)
            if calm and P["calm_entry"] == "intro" and not intro:
                continue                              # a calm card: no sound of its own, none added
            if P["entry"] == "gap" and not _in_pause(ctx, t, float(P.get("gap_s") or 0.2)):
                continue                              # under a word it is masked or it muddies him: none
            cap = P["entry_db"]
        else:
            cap = P["soft_db"] if name in XEDIT_SOFT else P["cue_db"]
            if name in XEDIT_SOFT or name == "ping":      # a swell / shimmer is heard in a pause, not over a word
                m = dict(m, t=_nudge(ctx, t, float(P.get("gap_s") or 0.2), float(P.get("nudge_s") or 0.0)))
        out.append(dict(m, db=round(min(float(m.get("db", -6.0)), cap + boost), 1), meter=P["meter"]))
    return out


def fact_holes(ctx: dict, silences: list, cues: list) -> list:
    """Music holes on FACT_HOLE beats (y14 24 holes = 7.1 %): music OFF, voice dry, 5-24 s, the music slams back
    ON the next punch/verdict/turn line; <= 8 % of the runtime, >= 90 s apart, never in the cold open."""
    sents, out, used, last = ctx["sents"], [], 0.0, -1e9
    cap = 0.08 * ctx["total"]
    changes = [c["t0"] for c in cues[1:]]
    for k, s in enumerate(sents):
        if "fact_hole" not in s["tags"] or s["t0"] < ctx["hook_end"] or s["t0"] - last < 90.0:
            continue
        t0, end = s["t0"] - 0.3, None
        for b in sents[k + 1:]:
            if b["t0"] - t0 > SIL["hole"][1]:
                break
            if b["t0"] - t0 >= SIL["hole"][0] and {"punch", "verdict", "turn", "reveal", "door"} & set(b["tags"]):
                end = b["t0"] - 0.05
                break
        if end is None:                                # no punch line: the block itself, at least 5 s
            end = next((b["t0"] - 0.05 for b in sents[k + 1:] if b["t0"] - t0 >= SIL["hole"][0]), None)
        if end is None or used + (end - t0) > cap:
            continue
        if any(t0 - 1.0 < x["t"] < end + 1.0 for x in silences) or any(t0 < c < end for c in changes):
            continue                                   # a hole never swallows a door or a cue change
        out.append({"t": round(t0, 3), "dur": round(end - t0, 3), "type": "hole", "depth_db": SIL["hole"][2],
                    "scope": "bed", "why": "fact_hole"})
        used, last = used + end - t0, s["t0"]
    return out


def gap_lifts(ctx: dict, silences: list) -> list:
    """No duck: a VO gap >= 1.5 s that carries no hole LIFTS the bed by the register's lift_db, 0.3 s attack (M2,
    y01 00:08.45). With the dry voice's pauses known (voice_gaps) the lift sits inside the REAL pause only — a
    sentence gap the voice does not really leave (a breath, a whisper clock drift) never lifts the music under a word."""
    out, sents, lift = [], ctx["sents"], ctx["R"]["lift_db"]
    real = ctx.get("voice_gaps")
    for a, b in zip(sents, sents[1:]):
        g0, g1 = a["t1"], b["t0"]
        if g1 - g0 < 1.5 or any(x["t"] < g1 and x["t"] + x["dur"] > g0 for x in silences):
            continue
        if real:
            ov = [(max(p0, g0), min(p1, g1)) for p0, p1 in real if min(p1, g1) - max(p0, g0) >= 1.2]
            if not ov:
                continue
            g0, g1 = max(ov, key=lambda q: q[1] - q[0])
        out += [[round(g0 + 0.1, 3), "lift_db", lift, 0.3], [round(g1 - 0.4, 3), "lift_db", 0.0, 0.3]]
    return out


def stats(plan: dict) -> dict:
    cues, sil, sfx = plan["cues"], plan["silences"], plan["sfx"]
    lens = sorted(c["t1"] - c["t0"] for c in cues)
    body = plan["total"] - plan["hook_end"]
    by = {}
    for s in sil:
        by[s["type"]] = by.get(s["type"], 0) + 1
    long_ = sum(1 for s in sil if s["dur"] >= 1.0 and s["scope"] == "mix")
    return {"cues": len(cues), "cue_median_s": round(lens[len(lens) // 2], 1) if lens else 0,
            "silences": by, "silences_ge_1s_per_10min": round(long_ / max(1.0, plan["total"] / 600.0), 2),
            "hole_share": round(sum(s["dur"] for s in sil if s["type"] == "hole") / max(1.0, plan["total"]), 3),
            "sfx": len(sfx), "sfx_hook": sum(1 for e in sfx if e["t"] < plan["hook_end"]),
            "sfx_body_per_min": round(sum(1 for e in sfx if e["t"] >= plan["hook_end"]) / max(1.0, body / 60.0), 2),
            "voice_pauses_wanted": len(plan.get("voice_pauses") or [])}


# ── job glue + CLI ────────────────────────────────────────────────────────────────────────────────────────
def look_sound(look: dict) -> dict:
    """The sound knobs of a v6 look: look.v6.sound (dict) wins over look.sound.{register, hook_kit, ...}."""
    look = look if isinstance(look, dict) else {}
    v6 = look.get("v6")
    got = dict(v6.get("sound")) if isinstance(v6, dict) and isinstance(v6.get("sound"), dict) else {}
    snd = look.get("sound") if isinstance(look.get("sound"), dict) else {}
    for k in ("register", "hook_kit", "hit_material", "turn_device", "card", "pulse", "ambience", "foley"):
        if k not in got and k in snd:
            got[k] = snd[k]
    return got


def for_job(job, look: dict = None, register: str = None, hook_kit: str = None, total: float = None,
            write: bool = True, retime: bool = False, voice=None, beats: list = None) -> dict:
    """Plan from a job folder (words_heard.json > words.json, beats.json, edit_plan.json | plan.json,
    sound_marks.json) and write job/sound_plan.json."""
    job = Path(job)
    src = next((p for p in (job / "words_heard.json", job / "words.json") if p.exists()), None)
    if src is None:
        raise FileNotFoundError(f"{job}: no words_heard.json / words.json")
    words = load_words(src)
    if retime:
        # the shared word clock (ENGINE_V6: onset.retime moves `s` to the acoustic onset). Off by default: the
        # integrator retimes once per job and every module reads the same clock; whisper ends are good to ~0.1 s
        try:
            import onset
            voice = next((p for p in (job / "audio.mp3", job / "voice.wav") if p.exists()), None)
            if voice is not None and hasattr(onset, "retime"):
                words = onset.retime(words, voice)
        except Exception:                                # noqa: BLE001
            pass
    voice = Path(voice) if voice else next((p for p in (job / "audio.mp3", job / "voice.wav") if p.exists()), None)
    snap, gaps = {}, None
    if voice is not None and voice.exists():
        try:                                             # holes must sit in the voice's REAL pauses (F3)
            gaps = voice_pauses(voice)
            words, snap = snap_words(words, voice, pauses=gaps)
        except Exception as e:                           # noqa: BLE001 - the whisper clock stays
            snap = {"error": str(e)[:100]}
    if beats is None and (job / "beats.json").exists():
        beats = json.loads((job / "beats.json").read_text(encoding="utf-8"))
    knobs = look_sound(look or {})
    reg = register or knobs.get("register") or "essay"
    plan = build(words, beats, total, reg, hook_kit or knobs.get("hook_kit"), picture_events(job), sound_marks(job), knobs,
                 pauses=gaps)
    plan["clock"] = snap
    if write:
        (job / "sound_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="engine v6 sound planner -> sound_plan.json")
    ap.add_argument("job", nargs="?", help="job folder (words_heard.json + optional beats.json / plan.json)")
    ap.add_argument("--words"), ap.add_argument("--beats"), ap.add_argument("--total", type=float)
    ap.add_argument("--register", choices=sorted(REG)), ap.add_argument("--hook")
    ap.add_argument("--out", help="write here instead of job/sound_plan.json")
    ap.add_argument("--voice", help="the dry narration (default job/audio.mp3) — boundaries snap to its pauses")
    a = ap.parse_args(argv)
    if a.job and not a.words:
        plan = for_job(a.job, register=a.register, hook_kit=a.hook, total=a.total, write=not a.out, voice=a.voice)
    else:
        words = load_words(a.words)
        beats = json.loads(Path(a.beats).read_text(encoding="utf-8")) if a.beats else None
        plan = build(words, beats, a.total, a.register or "essay", a.hook)
    if a.out:
        Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(plan["stats"], ensure_ascii=False))
    for c in plan["cues"]:
        print(f"  cue {c['t0']:8.2f}-{c['t1']:8.2f} {c['role']:<9} bass {c['bass']:<3} in {c['in']:<10} {c['why']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ── the word clock vs the REAL voice (refs' whisper clocks drift 0.4-1.1 s over 10 min, LOG 04) ──────────────
def voice_pauses(voice, min_s: float = 0.12) -> list:
    """[(a, b)] spans where the DRY narration is silent (10-ms RMS under max(active-32 dB, -55 dBFS))."""
    import subprocess
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(voice), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw[: len(raw) // 4 * 4], np.float32)
    k = 80
    n = len(x) // k
    if n < 100:
        return []
    r = 20 * np.log10(np.sqrt(np.mean(x[: n * k].reshape(n, k) ** 2, axis=1)) + 1e-9)
    act = 20 * np.log10(np.sqrt(np.mean((10 ** (r[r > -45] / 20)) ** 2)) + 1e-9) if (r > -45).sum() > 50 else -20.0
    quiet = r < max(act - 32.0, -55.0)
    out, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            if (j - i) * 0.01 >= min_s:
                out.append((i * 0.01, j * 0.01))
            i = j
        else:
            i += 1
    return out


def snap_words(words: list, voice, reach: float = 1.2, pauses: list = None) -> tuple:
    """Move every sentence boundary onto the voice's real pause (end word -> pause start, next word -> pause end)
    when a pause lies within `reach` s of the whisper gap. Returns (words, report). Words keep `s_whisper`."""
    pauses = voice_pauses(voice) if pauses is None else pauses
    if not pauses:
        return words, {"pauses": 0}
    import bisect
    starts = [a for a, _ in pauses]
    sents, moved, shifts = sentences(words), 0, []
    for a, b in zip(sents, sents[1:]):
        e, s = words[a["w1"]], words[b["w0"]]
        mid = 0.5 * (e["e"] + s["s"])
        j = bisect.bisect_left(starts, mid)
        near = [p for p in pauses[max(0, j - 3): j + 3] if p[1] - p[0] >= 0.12]
        if not near:
            continue
        ov = [q for q in near if min(q[1], s["s"] + 0.25) - max(q[0], e["e"] - 0.25) > 0]
        if ov:                                         # the pause that overlaps the whisper gap wins
            p = max(ov, key=lambda q: min(q[1], s["s"] + 0.25) - max(q[0], e["e"] - 0.25))
        else:                                          # drifted clock: the nearest real pause within reach
            p = min(near, key=lambda q: abs(0.5 * (q[0] + q[1]) - mid))
            if abs(0.5 * (p[0] + p[1]) - mid) > reach or (p[1] - p[0]) < 0.5 * max(0.0, s["s"] - e["e"]):
                continue
        shifts.append(round(p[1] - s["s"], 3))
        e.setdefault("e_whisper", e["e"])
        s.setdefault("s_whisper", s["s"])
        e["e"], s["s"] = max(e["s"] + 0.02, p[0]), p[1]
        moved += 1
    shifts.sort()
    return words, {"pauses": len(pauses), "boundaries_moved": moved,
                   "shift_median": shifts[len(shifts) // 2] if shifts else 0.0,
                   "shift_p90_abs": sorted(abs(x) for x in shifts)[int(0.9 * len(shifts))] if shifts else 0.0}


# ── step 1 of the pipeline (F3): the room the plan needs, cut into the voice BEFORE the timing is final ────────
def pause_cuts(words: list, requests: list, voice) -> list:
    """[(second, length)] for cinema.apply_pauses: each request widens the gap after word `after_word` to `s`,
    the silence inserted in the middle of the REAL pause of the voice (never at a whisper word end)."""
    pauses = voice_pauses(voice, min_s=0.05)
    cuts = []
    for r in requests or []:
        i = r.get("after_word")
        if i is None or i + 1 >= len(words):
            continue
        e, s = words[i]["e"], words[i + 1]["s"]
        ov = [p for p in pauses if min(p[1], s + 0.15) - max(p[0], e - 0.15) > 0]
        if not ov:
            continue
        p = max(ov, key=lambda p: p[1] - p[0])
        extra = float(r.get("s", 1.0)) - (p[1] - p[0])
        if extra > 0.05:
            cuts.append((round(0.5 * (p[0] + p[1]), 3), round(extra, 3)))
    return sorted(cuts)


def after_voice(mv, job, mp3, srt, style: str) -> bool:
    """make_video's voice pass for v6 looks (HOOKS/soundplan.md): plan pass 1 on the heard words, then the door /
    button / hook-end / question pauses it asks for cut into the voice once (cinema.apply_pauses moves the subtitles
    and words_heard.json with it). True when the voice changed. Opt-in: look.v6 / look.v6.sound only."""
    job, mp3 = Path(job), Path(mp3)
    look = ((getattr(mv, "STYLE_INFO", {}).get(style) or {}).get("look") or {}) if mv is not None else {}
    v6 = look.get("v6")
    if not (v6 is True or (isinstance(v6, dict) and v6.get("sound"))):
        return False
    log = getattr(mv, "log", print)
    done = job / "sound_pauses_applied.json"
    sig = f"{mp3.stat().st_size}:{int(mp3.stat().st_mtime)}"
    try:
        if done.exists() and json.loads(done.read_text(encoding="utf-8")).get("sig") == sig:
            return False
    except (ValueError, OSError):
        pass
    try:
        if mv is not None and hasattr(mv, "_word_clock"):
            mv._word_clock(job, srt)
        plan = for_job(job, look, write=False, voice=mp3)
        heard = load_words(job / "words_heard.json") if (job / "words_heard.json").exists() else load_words(job / "words.json")
        heard, _ = snap_words(heard, mp3)
        cuts = pause_cuts(heard, plan.get("voice_pauses") or [], mp3)
        if cuts:
            import cinema
            cinema.apply_pauses(job, mp3, Path(srt), cuts)
            cinema._retime_srt(mv, job, Path(srt))
        (job / "sound_plan.json").unlink(missing_ok=True)        # re-planned on the final clock by soundmix
        done.write_text(json.dumps({"sig": f"{mp3.stat().st_size}:{int(mp3.stat().st_mtime)}", "cuts": cuts}),
                        encoding="utf-8")
        log(f"v6 sound: {len(cuts)} pauses cut into the voice (+{sum(c[1] for c in cuts):.1f} s) for doors / holes")
        return bool(cuts)
    except Exception as e:                                       # noqa: BLE001 - the voice stays as it was
        log(f"v6 sound: voice pauses skipped — {type(e).__name__}: {str(e)[:140]}")
        return False
