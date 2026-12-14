"""intros/plan.py — anchor a filled beat sheet to the narration's WORDS and write job/intro_plan.json (INTROS §11c).

    python -m intros plan JOB [--preset P6] [--title "..."]      (JOB has script.txt / words_heard.json / audio.mp3)

Every slot gets `at = {word: i, off_f}` (word index into the job's words, frames @30 picture-vs-word, §4) and an
absolute `t`, so a voice re-take only moves times, never the grammar. Words come from words_onset.json (onset.py,
acoustic onsets) when present, else words_heard.json / words.json retimed here with onset.retime when audio exists.
`vo_gaps()` says where the preset wants narration-free time (dead silence, fly-out pause, exit hold); `apply_gaps()`
inserts it into a voice + its words (used by the standalone intro renders and by an integrator's apply_pauses).
The validator (§11c) rejects a plan that breaks the intro laws before anything renders.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import presets as PR
from . import picker

FPS = 30
# narration-free windows per preset: (after slot, seconds, type) — measured in the refs (y08 1.2 s dead silence after
# the verdict, y05 0.56 / 0.68 s before the answers / signpost and the 30-fps exit, t3 0.6 s fly-out pause)
VO_GAPS = {
    "P1": [("S1", 0.35, "breath"), ("S3", 0.5, "light_match"), ("S4", 1.25, "dead_silence"), ("S6", 0.3, "breath"),
           ("end", 2.4, "badge_hold")],
    "P2": [("S1", 5.6, "flash_forward"), ("thesis", 2.6, "title_sting")],
    "P3": [("S1", 3.5, "action_gap"), ("S7", 1.4, "pivot")],
    "P4": [("twist", 0.8, "dropout"), ("worst", 2.8, "seam")],
    "P5": [("S6", 0.6, "burst")],
    "P6": [("S0", 0.25, "settle"), ("S5", 0.55, "stepped_dip"), ("S3", 0.6, "pre_signpost"), ("end", 1.2, "exit_30fps")],
    "P7": [("S0", 0.9, "plate_dip")],
    "P8": [("S1", 0.75, "fly_out"), ("ruler", 0.35, "breath"), ("doc", 0.35, "breath"), ("end", 1.6, "stat_hold")],
}
TITLE_DEVICES = {"iris_title_sting", "silent_title", "word_flicker", "operation_card", "object_trail_title"}
ONER_DEVICES = {"stakes_oner", "consequence_oner", "spectacle_oner", "thesis_map_oner", "world_oner"}


def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", (w or "").lower().replace("’", "'"))


def load_words(job: Path) -> list:
    """[{w, s, e}] on the acoustic clock when possible."""
    job = Path(job)
    for name in ("words_onset.json", "words_heard.json", "words.json"):
        p = job / name
        if p.exists():
            ws = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(ws, dict):
                ws = ws.get("words") or []
            ws = [d if isinstance(d, dict) else {"w": d[0], "s": d[1], "e": d[2]} for d in ws]
            ws = [{"w": d.get("w", d.get("word", "")), "s": float(d.get("s", d.get("start", 0))),
                   "e": float(d.get("e", d.get("end", 0))), **({"s_whisper": d["s_whisper"]} if "s_whisper" in d else {})}
                  for d in ws]
            audio = next((job / a for a in ("audio.mp3", "voice.mp3", "audio.wav") if (job / a).exists()), None)
            if name != "words_onset.json" and audio is not None:
                try:
                    import onset                          # v6 shared word clock (editplan owner)
                    ws = onset.retime(ws, str(audio))
                except Exception:                         # noqa: BLE001 - whisper starts still work
                    pass
            return ws
    raise FileNotFoundError(f"{job}: no words_onset.json / words_heard.json / words.json")


def align(sents: list, words: list) -> list:
    """[(i0, i1)] word range of each sentence (greedy in order, tolerant of whisper spelling: numbers, hyphens)."""
    out, k = [], 0
    for s in sents:
        toks = [t for t in (_norm(x) for x in re.findall(r"[\w’'$.,-]+", s)) if t]
        n = max(1, len(toks))
        i0 = k
        for j in range(k, min(len(words), k + 12)):          # first token match near the pointer
            if toks and _norm(words[j]["w"]) == toks[0]:
                i0 = j
                break
        i1 = min(len(words) - 1, i0 + n - 1)
        last = toks[-1] if toks else ""
        snapped = False
        for j in range(max(i0, i1 - 6), min(len(words), i1 + 7)):   # snap the end on the sentence's last token
            if _norm(words[j]["w"]) == last:
                i1, snapped = j, True
                break
        if not snapped:     # s5_intro_b 10-14: whisper heard 'twenty million dollars.' as '$20 million.' (one word fewer):
            ends = [j for j in range(max(i0, i1 - 4), min(len(words), i1 + 5))   # the count ran into the next sentence and
                    if re.search(r"[.!?…]$", words[j]["w"])]                      # every later slot + voice cut slid -> snap
            if ends:                                                              # on the nearest sentence end instead
                i1 = min(ends, key=lambda j: (abs(j - i1), j))
        while i1 + 1 < len(words) and not re.search(r"[.!?…]$", words[i1]["w"]) and i1 < i0 + n + 6 \
                and (i1 + 1 - i0) < n:
            i1 += 1
        out.append((i0, max(i0, i1)))
        k = max(i1 + 1, k)
    return out


def _anchor_word(beat: dict, rng: tuple, words: list) -> int:
    i0, i1 = rng
    a = beat["anchor"]
    if a == "number":
        for j in range(i0, i1 + 1):
            w = words[j]["w"].lower().strip(",.")
            if re.search(r"\d", w) or w in picker.NUM_WORDS:
                return j
    if a == "name":
        for j in range(i0 + 1, i1 + 1):
            if words[j]["w"][:1].isupper():
                return j
    if a == "end":
        return i1
    return i0


def build(sheet: dict, words: list, skin: dict = None, title: str = "", facts: str = "") -> dict:
    """The word-anchored intro plan (§11c) from a filled sheet + the job's words."""
    pid = sheet["preset"]
    p = PR.get(pid)
    sents = sheet["sentences"]
    rngs = align(sents, words)
    slots, prev_end = [], 0.0
    for b in sheet["beats"]:
        row = {"slot": b["slot"], "fn": b["fn"], "device": b["device"], "need": b["need"], "text": b["text"]}
        if b["sentences"]:
            r = (rngs[b["sentences"][0]][0], rngs[b["sentences"][-1]][1])
            j = _anchor_word(b, r, words)
            t = max(0.0, words[j]["s"] + b["off_f"] / FPS)
            if b["anchor"] == "end":
                t = max(0.0, words[j]["e"] + b["off_f"] / FPS)
            row.update({"at": {"word": j, "off_f": b["off_f"]}, "t": round(t, 3),
                        "words": [r[0], r[1]], "vo": [round(words[r[0]]["s"], 3), round(words[r[1]]["e"], 3)]})
            row["items"] = [{"word": rngs[k][0], "t": round(words[rngs[k][0]]["s"], 3),
                             "t_end": round(words[rngs[k][1]]["e"], 3), "text": sents[k]} for k in b["sentences"]]
            prev_end = words[r[1]]["e"]
        else:                                       # picture-only beat: starts where the previous voice ended
            row.update({"at": {"after": slots[-1]["slot"] if slots else None}, "t": round(prev_end, 3), "words": None})
        if b["slot"] == "S0" or (not slots):
            row["t"] = 0.0                          # law 1: frame 0 is already the first picture
        slots.append(row)
    # picture-first ordering: a slot never starts before the previous one
    for a, c in zip(slots, slots[1:]):
        c["t"] = max(c["t"], a["t"] + 0.2)
    # integrate-intros 10-14: the cold open ends on the hook's LAST word, not the job's — with a whole film's words
    # (the pipeline) words[-1] stretched the exit badge to the film's end (t1 148 s); the samples' words were the intro's
    end = round(words[rngs[-1][1]]["e"], 3) if rngs else (round(words[-1]["e"], 3) if words else 0.0)
    for a, c in zip(slots, slots[1:] + [None]):
        a["t_end"] = c["t"] if c else end
    plan = {"version": 1, "engine": "v6", "module": "intros", "title": title, "preset": pid, "name": p["name"],
            "family": p["family"], "skin": skin or {}, "t1": end, "music_posture": p["music_posture"],
            "silences": p["silences"], "stepped": p["stepped"], "title_system": p["title_system"],
            "slots": slots, "sheet_warnings": sheet.get("warnings", [])}
    plan["validation"] = validate(plan, facts)
    return plan


def validate(plan: dict, facts: str = "") -> dict:
    """§11c validator on the PLAN (render-time checks — cadence, repeats, loudness — live in qc.py)."""
    errs, warns = [], []
    slots = plan["slots"]
    if not slots or slots[0]["t"] > 1 / FPS:
        errs.append("frame 0 has no designed picture (law 1)")
    for s in slots:
        if s["device"] in TITLE_DEVICES and s["t"] < 25.0:
            errs.append(f"title device {s['device']} at {s['t']:.1f} s < 25 s (law 2)")
    oners = [s for s in slots if s["device"] in ONER_DEVICES and s["t_end"] - s["t"] > 6.0]
    if len(oners) > 3:
        errs.append(f"{len(oners)} oners > 6 s (max 3)")
    for s in slots:
        if s.get("text") and "word" not in (s.get("at") or {}):
            errs.append(f"{s['slot']} has narration but no word anchor")
    head = " ".join(s.get("text", "") for s in slots[:2])
    if not re.search(r"\b[A-Z][a-z]+", head):
        warns.append("no place / subject name in the first beats (law 3)")
    if facts:
        f = facts.lower()
        for s in slots:
            for tok in s.get("onscreen", []):
                for num in re.findall(r"\d[\d,.]*", tok):
                    if num.replace(",", "") not in f.replace(",", ""):
                        errs.append(f"on-screen number {num!r} ({s['slot']}) is not in the fact sheet")
    return {"ok": not errs, "errors": errs, "warnings": warns + list(plan.get("sheet_warnings", []))}


def vo_gaps(pid: str, sheet: dict) -> list:
    """[(after sentence index, seconds, type)] for the preset's narration-free windows; 'end' = after the last word."""
    out = []
    for slot, sec, kind in VO_GAPS.get(pid, []):
        if slot == "end":
            out.append(("end", sec, kind))
            continue
        b = next((b for b in sheet["beats"] if b["slot"] == slot and b["sentences"]), None)
        if b:
            out.append((b["sentences"][-1], sec, kind))
    return out


def apply_gaps(audio_in: Path, audio_out: Path, words: list, sents: list, gaps: list, squeeze: float = None,
               tempo: float = 1.0) -> list:
    """Edit the narration's pauses: first squeeze every sentence pause longer than `squeeze` s down to it (the v4 read
    leaves 1-1.6 s between sentences; cut in the middle of the pause), then insert the preset's narration-free windows
    after the given sentences. tempo > 1 speeds the read (atempo, pitch kept; v4 ignores its own speed setting) — an
    intro reads 5-15 % slower than the body (§3b.2). Returns the shifted words; writes a 48 kHz mono wav."""
    import numpy as np
    if abs(tempo - 1.0) > 1e-3:
        words = [{**w, **{k: w[k] / tempo for k in ("s", "e", "s_whisper") if k in w}} for w in words]
    rng = align(sents, words)
    af = ["-af", f"atempo={tempo:.4f}"] if abs(tempo - 1.0) > 1e-3 else []
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio_in)] + af + ["-f", "f32le", "-ac", "1", "-ar", "48000", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32).copy()
    sr = 48000
    edits = []                                    # (time on the original clock, +seconds inserted / -seconds removed, first shifted word)
    if squeeze:
        for k in range(len(rng) - 1):
            i1, nxt = rng[k][1], rng[k + 1][0]
            end = _speech_end(x, sr, words[i1]["s"], words[nxt]["s"])      # whisper stretches word ends into the pause
            gap = words[nxt]["s"] - end
            if gap > squeeze + 0.02:
                cut = gap - squeeze
                edits.append((end + squeeze / 2, -cut, nxt))
    for k, sec, kind in gaps:
        if k == "end":
            edits.append((len(x) / sr, sec, len(words)))
            continue
        i1 = rng[k][1]
        nxt = i1 + 1
        t = words[i1]["e"] + (min(squeeze, 0.3) if squeeze else 0.15) if nxt < len(words) else words[i1]["e"] + 0.1
        edits.append((t, sec, nxt))
    edits.sort(key=lambda e: (e[0], e[1]))
    pieces, last, out_words = [], 0, [dict(w) for w in words]
    for t, sec, nxt in edits:
        a = int(round(t * sr))
        if sec >= 0:
            pieces += [x[last:a], np.zeros(int(round(sec * sr)), dtype=np.float32)]
            last = a
        else:
            pieces.append(x[last:a])
            last = a + int(round(-sec * sr))
        for w in out_words[nxt:]:
            for key in ("s", "e", "s_whisper"):
                if key in w:
                    w[key] = round(w[key] + sec, 4)
    pieces.append(x[last:])
    y = np.concatenate(pieces)
    import wave
    with wave.open(str(audio_out), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    return out_words


def _speech_end(x, sr: int, t_lo: float, t_next: float) -> float:
    """The real end of speech before the next word: the last 10-ms frame above (window peak - 32 dB) that is followed by
    quiet until the next onset."""
    import numpy as np
    a, b = int(max(0.0, t_lo) * sr), int(max(t_lo + 0.05, t_next - 0.02) * sr)
    seg = x[a:b]
    hop = sr // 100
    if len(seg) < hop * 3:
        return t_next
    env = 20 * np.log10(np.sqrt(np.mean(np.square(seg[: len(seg) // hop * hop].reshape(-1, hop)), 1)) + 1e-9)
    thr = env.max() - 32.0
    loud = np.where(env > thr)[0]
    return t_lo + (loud[-1] + 1) * hop / sr if len(loud) else t_next


def plan_job(job, preset: str = None, title: str = "", skin: dict = None, channel: str = None) -> dict:
    """CLI path: job/script.txt (or script.intro.txt) + words -> job/intro_plan.json."""
    job = Path(job)
    script = next((job / n for n in ("script.intro.txt", "script.txt") if (job / n).exists()), None)
    text = script.read_text(encoding="utf-8") if script else ""
    title = title or ((job / "title.txt").read_text(encoding="utf-8").strip().splitlines() or [""])[0] if (job / "title.txt").exists() else title
    beats = json.loads((job / "beats.json").read_text(encoding="utf-8")) if (job / "beats.json").exists() else None
    choice = picker.pick(title, text, beats=beats, prefer=preset, channel=channel)
    choice["sheet"] = picker.fill(choice["preset"], picker.hook_sentences(text, choice["preset"], beats), beats)
    from . import skins
    skin = skin or skins.draw(choice["preset"], title, channel=channel)
    facts = (job / "facts.md").read_text(encoding="utf-8") if (job / "facts.md").exists() else ""
    plan = build(choice["sheet"], load_words(job), skin=skin, title=title, facts=facts)
    plan["pick"] = {k: choice[k] for k in ("scores", "chain", "renderable")}
    (job / "intro_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan
