#!/usr/bin/env python3
"""cinesubs.py — C3 INVERTED CINEMATIC captions (engine v6; bible EDIT_GRAMMAR §9.1 C3 + §9.2, notes t8_b3neditsz D1-D6).

The caption is a NEGATIVE of the film: white caps blended with EXCLUSION (= 255 - picture under full white), no box,
no stroke, no shadow. Words ACCUMULATE one by one on the acoustic onset (+1 frame), the centred line re-centres
instantly, a new phrase replaces the line on one frame. One line = one breath (1-6 words, <= MAX_W px). CLAIM SPLIT:
a short sentence's payoff (a number, "no one", a name) gets its own line, ".." when the break cuts a verb from its
object. KEYWORD 2x: one pivot word (number / superlative) per >= 18 s at 1.9x on the shared baseline, the rest of
that line 6 % smaller. TITLE DROP: a sentence that is only a name is re-set alone at 1.75x on the next cut. Lines that
CARRY OVER a cut leave with a STROBE (off/on/off/on, 1 frame each at 30 fps) or, at a section end, an 8-frame FADE.
GUARD: a line over grey low-saturation picture (median |255-2Y| < 60 and saturation < 0.18) gets a soft 35 % black
under-glow. Robin's rule: captions sit in the BOTTOM band (cap centre y 885); `centre=True` = the reference's y 539.

Two ffmpeg passes (the subtitles-in-a-multi-input-graph deadlock): (1) the text layer — ASS on a black lavfi canvas,
lossless; (2) [base][text] blend=all_mode=exclusion in RGB (+ the guard's multiply), audio copied.

    import cinesubs
    cinesubs.burn(job, video_in, out)                # the whole pass; returns out
    cinesubs.plan_lines(words, script, cuts, total)  # the line plan only (list of dicts)
CLI (from the Frontier folder):
    python cinesubs.py JOB --video final.mp4 --out out.mp4 [--centre] [--plan-only] [--keep]
Overrides: JOB/cinesubs.json {"keywords": ["thousand"], "title_drop": "Vivian Maier", "y": 885, "mute": [[a, b]]}.
Font: Liberation Sans Bold (OFL 1.1, Arial metrics = the reference's Arial Bold; CZ/PL/DE glyphs) or Arimo Bold.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FPS = 30
W, H = 1920, 1080
CAP_PX = 60                 # cap height of the body text (ref: Arial Bold 83 px, cap 60)
TRACK_EM = 0.036            # +3 px at 83 px
MAX_W = 1400                # widest body line (ref widest plain line ~1300 px)
MAX_WORDS = 6
Y_BOTTOM, Y_CENTRE = 885, 539   # cap-centre y
KEY_X, DROP_X = 1.9, 1.75   # keyword / title-drop size factors
KEY_EVERY_S = 18.0
FADE_F, LAG_F = 8, 1        # exit fade frames; word appears LAG_F frames after its onset
STROBE_AFTER_CUT = 0.23     # a carried line blinks out this long after the cut it crossed
TAIL_S = 0.41               # hard off after the last word (ref 0.41 s)
FONT_CANDIDATES = [HERE / "assets" / "fonts" / "LiberationSans-Bold.ttf", HERE / "assets" / "fonts" / "Arimo-Bold.ttf",
                   Path.home() / "frontier_refs" / "v6" / "s6_cinematic" / "fonts" / "LiberationSans-Bold.ttf",
                   Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")]
FUNC = set("""a an the of to in on at and or but nor her his my their its our your more than for with into from by as
that this these those who which whom whose is was were be been are has had have very so if then""".split())
PAYOFF = set("""no nobody nothing never none nowhere one alone everything everyone everybody always forever""".split())
NUMW = set("""zero one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty sixty seventy
eighty ninety hundred thousand million billion trillion half dozen""".split())
SUPER = set("""most least best worst only biggest bigger largest larger smallest tallest highest longest oldest
youngest richest poorest fastest deadliest darkest greatest strongest deepest loudest coldest hottest""".split())


def log(*a):
    print("[cinesubs]", *a, flush=True)


def font_path() -> Path:
    for p in FONT_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError("cinesubs: no Liberation Sans Bold / Arimo Bold / Arial Bold font found")


def _fold(w: str) -> str:
    w = unicodedata.normalize("NFKD", w.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if not unicodedata.combining(c)))


def caption_text(tok: str) -> str:
    """ALL CAPS, apostrophes dropped (HES, WASNT), end punctuation kept."""
    t = re.sub(r"[’'`´]", "", tok).replace("“", "").replace("”", "").replace('"', "")
    return t.upper()


# ---------------------------------------------------------------- words
def load_words(job: Path, audio: Path | None = None) -> list:
    """The job's words on the acoustic clock (onset.retime on every word: C3 shows each word ON its onset)."""
    import onset
    p = onset.job_paths(job)
    ws = onset.norm_words(json.loads(p["words"].read_text(encoding="utf-8")))
    try:
        ws = onset.retime(ws, audio or p["audio"], which="all")
    except Exception as e:                                   # noqa: BLE001 - whisper starts are the fallback
        log(f"onset retime skipped ({type(e).__name__}: {str(e)[:80]})")
    return _snap_silence(ws, audio or p["audio"])


def _snap_silence(ws: list, audio) -> list:
    """Whisper lets a word after a pause start at the END of the pause (the name after "death notice." began 0.76 s
    early): a silence of >= 0.2 s inside a word's span means the word starts after it — snap `s` to the first voiced
    10-ms frame that holds 3 frames."""
    import onset
    try:
        x, sr = onset.load_audio(audio)
    except Exception:                                        # noqa: BLE001
        return ws
    hop = int(0.01 * sr)
    n = len(x) // hop
    if n < 10:
        return ws
    db = 20 * np.log10(np.sqrt(np.mean(x[: n * hop].reshape(n, hop).astype(np.float64) ** 2, axis=1)) + 1e-9)
    voiced = db[db > -70]
    thr = (np.percentile(voiced, 70) if voiced.size else -30) - 28
    for w in ws:
        a, b = int(w["s"] * 100), min(n, int(w["e"] * 100))
        if b - a < 30:
            continue
        loud = db[a:b] > thr
        k, run, best = 0, 0, None
        while k < len(loud) - 3:
            run = 0 if loud[k] else run + 1
            if run >= 20 and loud[k + 1:k + 4].all():
                best = k + 1
            k += 1
        if best is not None and best < len(loud) - 5:
            w.setdefault("s_whisper", w["s"])
            w["s"], w["onset"] = round((a + best) / 100.0, 3), "silence"
    return ws


def align_script(words: list, script: str) -> list:
    """Script tokens (spelling + punctuation as written) timed by the heard words (difflib on folded forms).
    A replaced block ("2007" vs "two thousand seven") shares the block's span evenly."""
    toks = [t for t in re.split(r"\s+", (script or "").strip()) if _fold(t)]
    if not toks:
        return [dict(w) for w in words]
    a, b = [_fold(t) for t in toks], [_fold(w["w"]) for w in words]
    out: list = [None] * len(toks)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                w = words[j1 + k]
                out[i1 + k] = {"w": toks[i1 + k], "s": w["s"], "e": w["e"]}
        elif tag == "replace" and j2 > j1:
            s, e = words[j1]["s"], words[j2 - 1]["e"]
            n = i2 - i1
            for k in range(n):
                out[i1 + k] = {"w": toks[i1 + k], "s": s + (e - s) * k / n, "e": s + (e - s) * (k + 1) / n}
    # unmatched script tokens: between their neighbours
    for i, d in enumerate(out):
        if d is None:
            prev = next((out[k] for k in range(i - 1, -1, -1) if out[k]), None)
            nxt = next((out[k] for k in range(i + 1, len(out)) if out[k]), None)
            s = prev["e"] if prev else (nxt["s"] - 0.3 if nxt else 0.0)
            e = nxt["s"] if nxt else s + 0.3
            out[i] = {"w": toks[i], "s": s, "e": max(e, s + 0.05), "guess": True}
    return out


# ---------------------------------------------------------------- measuring
_FONTS: dict = {}


def _font(px: float):
    from PIL import ImageFont
    k = round(px, 1)
    if k not in _FONTS:
        _FONTS[k] = ImageFont.truetype(str(font_path()), max(4, int(round(px))))
    return _FONTS[k]


def cap_ratio() -> float:
    """cap height / em of the caption font (OS/2 sCapHeight, else the H bbox)."""
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(str(font_path()), lazy=True)
        ch = getattr(f["OS/2"], "sCapHeight", 0)
        if ch:
            return ch / f["head"].unitsPerEm
    except Exception:                                        # noqa: BLE001
        pass
    b = _font(1000).getbbox("H")
    return (b[3] - b[1]) / 1000.0


def em_px(cap: float = CAP_PX) -> float:
    return cap / cap_ratio()


def text_w(txt: str, em: float) -> float:
    return _font(em).getlength(txt) + TRACK_EM * em * max(0, len(txt) - 1)


def line_w(words: list, em: float, key: int | None = None) -> float:
    if key is None:
        return text_w(" ".join(words), em)
    body = em * 0.94
    parts = [text_w(w, em * KEY_X if i == key else body) for i, w in enumerate(words)]
    return sum(parts) + text_w(" ", body) * (len(words) - 1)


# ---------------------------------------------------------------- chunking
def _ends(tok: str, chars) -> bool:
    return tok.rstrip("\"”’)").endswith(tuple(chars))


def _split(cl: list, em: float) -> list:
    """A clause (list of word dicts) -> lines: <= MAX_WORDS words, <= MAX_W px, breaks at breaths, never inside a
    number, never after a function word when it can be helped."""
    txt = [caption_text(w["w"]) for w in cl]
    gaps = [cl[k]["s"] - cl[k - 1]["e"] for k in range(1, len(cl))]
    fits = len(cl) <= MAX_WORDS and line_w(txt, em) <= MAX_W
    if len(cl) <= 1 or (fits and max(gaps or [0]) < 0.35):
        return [cl]
    best, bk = None, 1
    for k in range(1, len(cl)):
        lw, rw = line_w(txt[:k], em), line_w(txt[k:], em)
        cost = abs(lw - rw) / MAX_W + abs(k - (len(cl) - k)) * 0.05
        if _fold(cl[k - 1]["w"]) in FUNC:
            cost += 1.0
        if _fold(cl[k - 1]["w"]) in NUMW and _fold(cl[k]["w"]) in NUMW:
            cost += 3.0                                       # "A HUNDRED | THOUSAND" never
        if gaps[k - 1] >= 0.25:
            cost -= 1.5                                       # a breath is the natural break
        cost += 2.0 * ((lw > MAX_W) + (rw > MAX_W))
        if best is None or cost < best:
            best, bk = cost, k
    return _split(cl[:bk], em) + _split(cl[bk:], em)


def _is_name_sentence(sent: list) -> bool:
    t = [w["w"] for w in sent]
    return 1 <= len(t) <= 3 and all(re.match(r"^[A-ZÀ-ÝĀ-Ž][\w\-]*[.!]?$", x) for x in t) and _ends(t[-1], ".!")


def _payoff_start(line: list) -> int | None:
    """Index where a short payoff (no one / nothing / a number / never …) begins at the end of the line."""
    k = len(line)
    while k > 0 and (_fold(line[k - 1]["w"]) in PAYOFF | NUMW or line[k - 1]["w"][:1].isdigit()):
        k -= 1
    n = len(line) - k
    return k if 1 <= n <= 3 and k >= 2 else None


def plan_lines(words: list, em: float | None = None) -> list:
    """Timed script tokens -> caption lines [{kind body|drop, words:[{txt,s,e}], para_end, sent_end, dots}]."""
    em = em or em_px()
    sents, cur = [], []
    for w in words:
        cur.append(w)
        if _ends(w["w"], ".?!…"):
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    lines = []
    for si, s in enumerate(sents):
        gap_after = (sents[si + 1][0]["s"] - s[-1]["e"]) if si + 1 < len(sents) else 9.0
        if _is_name_sentence(s):
            lines.append({"kind": "drop", "words": s, "sent_end": True, "para_end": gap_after > 0.9})
            continue
        clauses, c = [], []
        for w in s:
            c.append(w)
            if _ends(w["w"], ",;:—–"):
                clauses.append(c)
                c = []
        if c:
            clauses.append(c)
        k = _payoff_start(clauses[-1]) if len(clauses[-1]) >= 3 else None
        if k is not None:                                    # CLAIM SPLIT: the payoff of the sentence alone
            head = clauses[-1][:k]
            head = head[:-1] + [dict(head[-1], dots=True)]
            clauses = clauses[:-1] + [head, clauses[-1][k:]]
        ls = [ln for cl in clauses for ln in _split(cl, em)]
        for li, ln in enumerate(ls):
            last = li == len(ls) - 1
            lines.append({"kind": "body", "words": ln, "sent_end": last, "para_end": last and gap_after > 0.9})
    for ln in lines:
        ln["words"] = [{"txt": caption_text(w["w"]) + (".." if w.get("dots") and not _ends(w["w"], ".,;:!?") else ""),
                        "fold": _fold(w["w"]), "s": float(w["s"]), "e": float(w["e"])} for w in ln["words"]]
    return lines


def pick_emphasis(lines: list, keywords: list | None = None, every: float = KEY_EVERY_S) -> None:
    """KEYWORD 2x: one pivot word per `every` seconds (asked words first, else the biggest number word / a superlative),
    marked as line["key"] = word index. Title-drop lines count as emphasis for the spacing."""
    want = [_fold(k) for k in (keywords or []) if _fold(k)]
    mag = {"hundred": 1, "thousand": 2, "million": 3, "billion": 4, "trillion": 5}
    cands = []
    for li, ln in enumerate(lines):
        if ln["kind"] != "body" or len(ln["words"]) < 2:
            continue
        for wi, w in enumerate(ln["words"]):
            f = w["fold"]
            if want:
                score = 10 if f in want else 0
            else:
                score = mag.get(f, 0) * 2 + (1 if f in SUPER else 0)
            if score:
                cands.append((score, w["s"], li, wi))
    taken = [ln["words"][0]["s"] for ln in lines if ln["kind"] == "drop"]
    for score, t, li, wi in sorted(cands, key=lambda x: (-x[0], x[1])):
        if all(abs(t - u) >= every for u in taken):
            lines[li]["key"] = wi
            taken.append(t)


# ---------------------------------------------------------------- picture probes
def _run(cmd: list, cwd=None, timeout=900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def duration(path: Path) -> float:
    p = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float((p.stdout or "0").strip() or 0)


def detect_cuts(video: Path, thr: float = 0.28) -> list:
    """Shot changes of the base video (ffmpeg scene score on a 480-px decode), seconds."""
    p = _run(["ffmpeg", "-hide_banner", "-i", str(video), "-an", "-vf",
              f"scale=480:-2,select='gt(scene,{thr})',metadata=print:file=-", "-f", "null", "-"], timeout=1800)
    ts = [float(m) for m in re.findall(r"pts_time:([0-9.]+)", p.stdout + p.stderr)]
    out = []
    for t in sorted(ts):
        if not out or t - out[-1] > 0.3:
            out.append(round(t, 3))
    return out


def grab(video: Path, t: float, w: int = 960) -> np.ndarray | None:
    h = w * H // W
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    if len(p.stdout) != w * h * 3:
        return None
    return np.frombuffer(p.stdout, np.uint8).reshape(h, w, 3).astype(np.float32)


def guard_needed(video: Path, t: float, y_c: float, width: float) -> tuple:
    """(needed, contrast, saturation) of the caption box at t: median |255-2Y| < 60 and mean saturation < 0.18."""
    img = grab(video, t)
    if img is None:
        return False, -1.0, -1.0
    k = img.shape[1] / W
    x0, x1 = int((W / 2 - width / 2) * k), int((W / 2 + width / 2) * k)
    y0, y1 = int((y_c - CAP_PX * 0.7) * k), int((y_c + CAP_PX * 0.7) * k)
    box = img[max(0, y0):y1, max(0, x0):x1]
    if box.size == 0:
        return False, -1.0, -1.0
    Y = box @ np.array([0.299, 0.587, 0.114], np.float32)
    mx, mn = box.max(axis=2), box.min(axis=2)
    sat = float(np.mean(np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)))
    con = float(np.median(np.abs(255 - 2 * Y)))
    return (con < 60 and sat < 0.18), round(con, 1), round(sat, 3)


# ---------------------------------------------------------------- calibration (libass vs the font)
def calibrate(work: Path) -> dict:
    """ASS font size for CAP_PX caps and the descent (box bottom below the baseline) per ASS size unit, measured on one
    libass frame — libass sizes the line box, not the caps, so the numbers come from pixels."""
    cal = work / "cinesubs_cal.json"
    fp = font_path()
    if cal.exists():
        try:
            d = json.loads(cal.read_text())
            if d.get("font") == str(fp):
                return d
        except ValueError:
            pass
    fam = _family(fp)
    ass = _ass_head(fam, 100) + "Dialogue: 0,0:00:00.00,0:00:01.00,C,,0,0,0,,{\\an2\\pos(960,900)}HHH\n"
    (work / "cal.ass").write_text(ass, encoding="utf-8")
    fdir = _fontdir(work)
    _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}:d=0.2",
          "-vf", f"subtitles=cal.ass:fontsdir={fdir.name}", "-frames:v", "1", "cal.png"], cwd=work)
    from PIL import Image
    a = np.asarray(Image.open(work / "cal.png").convert("L")).astype(np.float32)
    rows = np.where(a.max(axis=1) > 128)[0]
    cap100 = float(rows[-1] - rows[0] + 1)
    d = {"font": str(fp), "family": fam, "fs_per_cap": 100.0 / cap100, "descent_per_fs": (900 - (rows[-1] + 1)) / 100.0}
    cal.write_text(json.dumps(d))
    for f in ("cal.ass", "cal.png"):
        (work / f).unlink(missing_ok=True)
    return d


def _family(fp: Path) -> str:
    try:
        from fontTools.ttLib import TTFont
        n = TTFont(str(fp), lazy=True)["name"]
        return str(n.getDebugName(1) or "Liberation Sans")
    except Exception:                                        # noqa: BLE001
        return "Liberation Sans"


def _fontdir(work: Path) -> Path:
    d = work / "cinesubs_fonts"
    d.mkdir(exist_ok=True)
    fp = font_path()
    if not (d / fp.name).exists():
        shutil.copy2(fp, d / fp.name)
    return d


def _ass_head(family: str, fs: float) -> str:
    return ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n"
            "ScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, "
            "SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
            "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: C,{family},{fs:.1f},&H00FFFFFF,&H00FFFFFF,&H00FFFFFF,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,2,0,0,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")


def _t(frame: int) -> str:
    """ASS time of the boundary BEFORE a frame: half a frame earlier, in centiseconds. A boundary exactly on a frame
    time lost the frame to float truncation in the subtitles filter (111/30 s -> 3699 ms < 3.70: a strobe's OFF frame
    showed text)."""
    cs = max(0, int(round((frame - 0.5) * 100.0 / FPS)))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


# ---------------------------------------------------------------- timing + exits
def time_lines(lines: list, cuts: list, total: float, mute: list | None = None) -> list:
    """Frames per word state, the line's exit (replace | hard | strobe | fade) and the title-drop re-set."""
    import math
    nf = int(total * FPS)
    keep = [ln for ln in lines if not any(a <= ln["words"][0]["s"] < b for a, b in (mute or []))]
    for ln in keep:
        fr, last = [], -1
        for w in ln["words"]:
            f = max(last, int(math.floor(w["s"] * FPS)) + LAG_F)
            fr.append(min(f, nf - 1))
            last = f
        ln["frames"] = fr
    for i, ln in enumerate(keep):
        nxt = keep[i + 1]["frames"][0] if i + 1 < len(keep) else nf
        last_e = ln["words"][-1]["e"]
        f_last = ln["frames"][-1]
        pause = (keep[i + 1]["words"][0]["s"] - last_e) if i + 1 < len(keep) else 9.0
        crossed = [c for c in cuts if f_last / FPS + 0.05 < c < last_e + TAIL_S]   # cut after the line was complete
        if ln["kind"] == "drop":
            # the name re-sets 1.75x on the first cut after it starts (the reference hides the jump in a wipe), else
            # 0.3 s after it is said; it holds ~1.3 s and fades before the next line
            near = [c for c in cuts if ln["frames"][0] / FPS + 0.1 <= c <= last_e + 1.2]
            f_big = int(round((near[0] if near else last_e + 0.3) * FPS))
            f_big = max(f_big, ln["frames"][0] + 3)
            f_end = min(nxt - 1, max(f_big, f_last) + int(1.3 * FPS))
            if f_end < f_big + FADE_F + 4:                       # the next line comes soon: re-set earlier
                f_big = max(ln["frames"][0] + 1, f_end - FADE_F - 4)
            ln.update(exit="fade", f_big=f_big, f_end=max(f_end, f_big + 2, f_last + 2), f_exit=f_end - FADE_F)
            continue
        if pause < 0.6:
            ln.update(exit="replace", f_end=nxt)
        elif crossed:
            c = crossed[-1]
            if ln.get("para_end") or i + 1 == len(keep):
                f0 = int(round(max(c + 0.1, last_e + 0.15) * FPS))
                ln.update(exit="fade", f_exit=f0, f_end=f0 + FADE_F)
            else:
                f0 = int(round(max(c + STROBE_AFTER_CUT, last_e + 0.2) * FPS))
                ln.update(exit="strobe", f_exit=f0, f_end=f0 + 4)
        else:
            ln.update(exit="hard", f_end=int(round((last_e + TAIL_S) * FPS)))
        if ln["f_end"] > nxt:                                  # never under the next line
            ln.update(exit="replace", f_end=nxt)
        ln["f_end"] = max(ln["f_end"], f_last + 2)
    return keep


def _state_text(ln: dict, k: int, fs: float, em: float, big: bool = False) -> str:
    """ASS text of the first k+1 words (the line re-centres by itself: \\an2 on x 960)."""
    sp = TRACK_EM * em
    ws = [w["txt"] for w in ln["words"][:k + 1]]
    if big:
        return f"{{\\fs{fs * DROP_X:.1f}\\fsp{sp * DROP_X:.1f}}}" + " ".join(ws)
    key = ln.get("key")
    if key is None:
        return f"{{\\fs{fs:.1f}\\fsp{sp:.1f}}}" + " ".join(ws)
    parts = []
    for i, w in enumerate(ws):
        f, s = (fs * KEY_X, sp * KEY_X) if i == key else (fs * 0.94, sp * 0.94)
        parts.append(f"{{\\fs{f:.1f}\\fsp{s:.1f}}}{w}")
    return " ".join(parts)


def ass_events(lines: list, cal: dict, y_c: float, glow_only: bool = False) -> str:
    """One Dialogue per line STATE (W1, W1 W2, …) + the exit (strobe pieces / \\fad) + the title-drop re-set.
    glow_only: the guard's under-glow layer (only guarded lines, white with a wide blur)."""
    em = em_px()
    fs = CAP_PX * cal["fs_per_cap"]
    base = y_c + CAP_PX / 2.0                               # the shared baseline
    out = []

    def ev(f0, f1, ln, txt, sizes, extra=""):
        if f1 <= f0:
            return
        y = base + cal["descent_per_fs"] * max(sizes)
        glow = "\\bord10\\blur14\\3c&HFFFFFF&" if glow_only else ""
        out.append(f"Dialogue: 0,{_t(f0)},{_t(f1)},C,,0,0,0,,{{\\an2\\pos(960,{y:.1f}){glow}{extra}}}{txt}")

    for ln in lines:
        if glow_only and not ln.get("guard"):
            continue
        fr, n = ln["frames"], len(ln["words"])
        key = ln.get("key")
        sizes = [fs * (KEY_X if key is not None else 1.0)]
        stop = ln.get("f_exit") if ln["exit"] in ("strobe", "fade") else ln["f_end"]
        if ln["kind"] == "drop":                             # word states, each split at the re-set frame
            fb, fe = ln["f_big"], ln["f_end"]
            for k in range(n):
                f0, f1 = fr[k], (fr[k + 1] if k + 1 < n else fe)
                ev(f0, min(f1, fb), ln, _state_text(ln, k, fs, em), sizes)
                ev(max(f0, fb), f1, ln, _state_text(ln, k, fs, em, big=True), [fs * DROP_X],
                   f"\\fad(0,{int(FADE_F * 1000 / FPS)})" if k + 1 == n else "")
            continue
        for k in range(n):
            f0 = fr[k]
            f1 = fr[k + 1] if k + 1 < n else stop
            ev(f0, min(f1, stop), ln, _state_text(ln, k, fs, em), sizes)
        full = _state_text(ln, n - 1, fs, em)
        if ln["exit"] == "strobe":
            f = ln["f_exit"]
            ev(f + 1, f + 2, ln, full, sizes)                           # OFF f, ON f+1, OFF f+2, ON f+3, OFF
            ev(f + 3, f + 4, ln, full, sizes)
        elif ln["exit"] == "fade":
            ev(ln["f_exit"], ln["f_end"], ln, full, sizes, f"\\fad(0,{int(FADE_F * 1000 / FPS)})")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- render
def _matrix(video: Path) -> str:
    p = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_space,height",
              "-of", "json", str(video)])
    try:
        s = json.loads(p.stdout)["streams"][0]
    except (ValueError, KeyError, IndexError):
        return "bt709"
    cs = str(s.get("color_space") or "")
    if cs in ("bt470bg", "smpte170m"):
        return "bt601"
    return "bt709"


def _layer(work: Path, ass: str, name: str, total: float) -> Path:
    """Pass 1: the text layer alone — white ASS on black, RGB lossless (no colour-matrix round trip)."""
    (work / f"{name}.ass").write_text(ass, encoding="utf-8")
    out = work / f"{name}.mkv"
    fdir = _fontdir(work)
    p = _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}:d={total:.3f}",
              "-vf", f"format=gbrp,subtitles={name}.ass:fontsdir={fdir.name}", "-c:v", "libx264rgb", "-qp", "0",
              "-preset", "ultrafast", str(out.name)], cwd=work, timeout=3600)
    if p.returncode != 0 or not out.exists():
        raise RuntimeError(f"cinesubs text layer failed: {p.stderr[-400:]}")
    return out


def composite(video: Path, text: Path, out: Path, glow: Path | None = None) -> Path:
    """Pass 2: [base][text] blend=exclusion in RGB (text white = the picture inverted), the guard's glow first."""
    m = _matrix(video)
    inp = ["-i", str(video), "-i", str(text)] + (["-i", str(glow)] if glow else [])
    # both inputs are CFR at FPS: re-stamp from the frame index — the layer's mkv keeps ms timestamps, and blend's
    # framesync then paired some base frames with the PREVIOUS text frame (a 1-frame lag that came and went)
    ts = f"setpts=N/({FPS}*TB)"
    g = [f"[0:v]{ts},scale=in_color_matrix={m}:in_range=tv,format=gbrp[b]",
         f"[1:v]{ts},format=gbrp[t]"]
    last = "b"
    if glow:
        g += [f"[2:v]{ts},format=gbrp,lutrgb=r='255-0.35*val':g='255-0.35*val':b='255-0.35*val'[g]",
              "[b][g]blend=all_mode=multiply:shortest=0:repeatlast=1[bg]"]
        last = "bg"
    g.append(f"[{last}][t]blend=all_mode=exclusion:shortest=0:repeatlast=1,"
             f"scale=out_color_matrix={m}:out_range=tv,format=yuv420p[v]")
    tags = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"] if m == "bt709" else []
    cmd = ["ffmpeg", "-y", "-v", "error", *inp, "-filter_complex", ";".join(g), "-map", "[v]", "-map", "0:a?",
           "-c:v", "libx264", "-preset", "medium", "-tune", "film", "-crf", "17", *tags, "-c:a", "copy",
           "-movflags", "+faststart", "-t", f"{duration(video):.3f}", str(out)]
    p = _run(cmd, timeout=7200)
    if p.returncode != 0 or not out.exists():
        raise RuntimeError(f"cinesubs composite failed: {p.stderr[-600:]}")
    return out


def _cfg(job: Path) -> dict:
    f = job / "cinesubs.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def build_plan(job: Path, video: Path, centre: bool = False, cfg: dict | None = None, work: Path | None = None) -> dict:
    """Everything up to the pixels: words -> lines -> emphasis -> cuts -> exits -> guard. Written to cinesubs_plan.json."""
    job = Path(job)
    cfg = dict(_cfg(job), **(cfg or {}))
    work = Path(work or job)
    total = duration(video)
    script_f = job / "script.txt"
    words = align_script(load_words(job), script_f.read_text(encoding="utf-8") if script_f.exists() else "")
    off = float(cfg.get("offset") or 0.0)                       # voice start inside the video (cold opens etc.)
    for w in words:
        w["s"] += off
        w["e"] += off
    lines = plan_lines(words)
    for ln in lines:
        if cfg.get("title_drop") and ln["kind"] == "body" and \
                _fold(" ".join(w["txt"] for w in ln["words"])) == _fold(cfg["title_drop"]):
            ln["kind"] = "drop"
    pick_emphasis(lines, cfg.get("keywords"))
    cuts = detect_cuts(video)
    lines = time_lines(lines, cuts, total, cfg.get("mute"))
    y_c = float(cfg.get("y") or (Y_CENTRE if centre else Y_BOTTOM))
    em = em_px()
    for ln in lines:
        mid = (ln["frames"][0] + ln.get("f_end", ln["frames"][-1] + 10)) / 2 / FPS
        need, con, sat = guard_needed(video, mid, y_c, line_w([w["txt"] for w in ln["words"]], em, ln.get("key")))
        ln.update(guard=need, contrast=con, sat=sat)
    plan = {"y_c": y_c, "total": total, "cuts": cuts, "lines": lines, "font": str(font_path())}
    (work / "cinesubs_plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    return plan


def burn(job, video_in, out=None, centre: bool = False, cfg: dict | None = None, keep: bool = False) -> Path:
    """The whole C3 pass on a finished, caption-free video. Returns the captioned mp4 (default: <video>_c3.mp4)."""
    job, video = Path(job), Path(video_in)
    out = Path(out) if out else video.with_name(video.stem + "_c3.mp4")
    work = job / "cinesubs"
    work.mkdir(exist_ok=True)
    plan = build_plan(job, video, centre, cfg, work)
    cal = calibrate(work)
    head = _ass_head(cal["family"], CAP_PX * cal["fs_per_cap"])
    text = _layer(work, head + ass_events(plan["lines"], cal, plan["y_c"]), "text", plan["total"])
    glow = None
    if any(ln.get("guard") for ln in plan["lines"]):
        glow = _layer(work, head + ass_events(plan["lines"], cal, plan["y_c"], glow_only=True), "glow", plan["total"])
    composite(video, text, out, glow)
    if not keep:
        for f in ("text.mkv", "glow.mkv"):
            (work / f).unlink(missing_ok=True)
    n = len(plan["lines"])
    log(f"{n} lines, {sum(1 for l in plan['lines'] if l.get('key') is not None)} keyword, "
        f"{sum(1 for l in plan['lines'] if l['kind'] == 'drop')} title drop, "
        f"exits {dict((e, sum(1 for l in plan['lines'] if l.get('exit') == e)) for e in ('replace', 'hard', 'strobe', 'fade'))}, "
        f"guarded {sum(1 for l in plan['lines'] if l.get('guard'))} -> {out}")
    return out


def main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="cinesubs.py", description=__doc__.splitlines()[0])
    ap.add_argument("job")
    ap.add_argument("--video", help="the caption-free video (default: the job's newest *.mp4 next to it)")
    ap.add_argument("--out")
    ap.add_argument("--centre", action="store_true", help="the reference's centre position (not for long-form)")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args(argv)
    job = Path(a.job)
    video = Path(a.video) if a.video else max(job.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    if a.plan_only:
        plan = build_plan(job, video, a.centre, work=job)
        for ln in plan["lines"]:
            print(f"{ln['frames'][0] / FPS:6.2f}-{ln['f_end'] / FPS:6.2f} {ln['kind']:4} {ln['exit']:7} "
                  f"{'G' if ln.get('guard') else ' '} key={ln.get('key')} | " + " ".join(w["txt"] for w in ln["words"]))
        print("cuts", plan["cuts"])
        return 0
    burn(job, video, a.out, a.centre, keep=a.keep)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
