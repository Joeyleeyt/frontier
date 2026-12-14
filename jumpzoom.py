"""jumpzoom.py — Jump Cut Zoom: one real shot cut like two cameras, wide and closer, on the sentences of the voice.

Robin 2026-10-21 asked for a jump-cut zoom (a common YouTube edit). Our own design on Frontier's own editing grammar —
presenter_moves.py, the shot-size cutting Robin approved for MENTOR — applied to real footage. Nothing is taken from any
competitor's code (VIDREAPER_TAKEAWAYS.md: feature-level principles only).

  rhythm   (the Jump Cut Zoom) a long footage shot changes size on the START OF A SENTENCE inside it, exactly as
           presenter_moves cuts a talk: never a part shorter than presenter_moves.MIN_SHOT_S, wide first, then
           presenter_moves.SIZE["medium"], never the same size twice running. The closer framing is capped by the
           clip's real resolution (it keeps LINES_KEPT of its own lines: a 480p source is not blown up).
  jump     two shots of the SAME source video cut together alternate between two sizes, so the jump reads as a cut.
  punch    (opt-in) a quick zoom that lands ON a spoken name, number or labelled phrase and holds to the cut, rationed:
           hook and payoff beats, the body only for a label or a number, thinner after the first minute.

Real footage and photo slots only: never a card, map, headline, kit or XEDIT composition (they frame their own text),
never a slot devices.py already treats (punch_detail / freeze_punch / speed_ramp / a frame). Sub-pixel perspective
(cubic, eval=frame) — never zoompan, which shakes (memory ffmpeg-zoompan-jitter). The punch eases OUT (fast start, soft
landing) over PUNCH_S: it is a hit, not a drift; the hold after it is still.

    plan(job, plan_list, style_look) -> {idx: [event]}   events of every slot (also written to job/jumpzoom.json)
    zoom_vf(events, n)                -> the perspective filter of one slot over exactly n frames
    ensure(seg, idx, events, log)     -> re-encodes one rendered segment with its zoom (idempotent: segments/.jzsrc)
    wrap(one, plan, job, style, log)  -> the make_video hook, next to motion6.wrap (look.jumpzoom)
    enabled(look)                     -> look.jumpzoom set (opt-in per style; NOT under look.v6, whose truthiness turns
                                         make_video's self-review on)

    python3 jumpzoom.py plan JOB                       the planned punches and jumps, with their words
    python3 jumpzoom.py demo JOB OUT.mp4 [--to 25]     a before | after cut of a finished job's slots, with its voice

Settings: look.jumpzoom = true | {"on": true, "rhythm": true, "jumps": true, "punches": false, "amount": 0.06};
FRONTIER_JUMPZOOM=0 switches it off everywhere, =1 on for every style (tests, demos).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

FPS, W, H = 30, 1920, 1080
AMOUNT = 0.06                # a punch adds 6 % scale (small: the footage under it already moves)
PUNCH_S = 0.36               # the ease-out: 11 frames at 30 fps, the hit lands in the first 4
LEAD_S = 1.0 / FPS           # the punch starts one frame before the word: the eye sees it with the sound
JUMP_SCALE = 1.10            # the second shot of a jump cut
PUNCHED_MIN = 1.08           # the closer framing at least (a smaller step does not read as a cut)
LINES_KEPT = 600             # the closer framing keeps at least this many of the source's own lines
SENTENCE_END = re.compile(r"[.!?…][\"”’')\]]*$")
EDGE_IN, EDGE_OUT = 0.4, 0.5  # no punch this close to the slot's own cuts (the cut is the event there)
MIN_SLOT = 1.2               # a shorter slot is a flash: no punch
GAP = {"hook": 3.0, "payoff": 5.0, "body": 8.0}   # seconds since the last punch, before the edit budget
HOOK_S = 15.0                # the hook, when beats.json has no HOOK_END
PAYOFF_TAGS = {"HOOK_END", "REVEAL", "VERDICT", "TURN", "IRONY", "DECISION", "CLIMAX_EVE", "ODDS"}
ANCHOR = (0.5, 0.42)         # where a punch leans: subjects sit a little above the middle
# compositions frame their own text; xedit/cap pieces are XEDIT's own detail crops (stills.py punches them already)
SKIP_DIRS = {"motion", "maps", "headlines", "photofx", "vox_scenes", "cap", "kits", "genkit", "threed", "soundbites"}
SKIP_TREATMENTS = {"punch_detail", "freeze_punch", "speed_ramp"}
FULL_BLEED = (None, "", "none", "full")      # devices.py frame ids that leave the picture full-frame (a zoom keeps them)
SRC_DIR = ".jzsrc"           # segments/.jzsrc/<sha of a zoomed segment>.mp4 (+ .json): that segment before the zoom

NUMBER_WORDS = {"zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
                "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty",
                "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million",
                "billion", "trillion", "half", "dozen", "percent", "first", "second", "third"}
# words that start sentences or are capitalised for grammar, not because they name someone
NOT_NAMES = {"i", "i'm", "i've", "i'd", "i'll", "the", "a", "an", "and", "but", "or", "so", "then", "now", "this",
             "that", "these", "those", "it", "its", "it's", "he", "she", "they", "we", "you", "his", "her", "their",
             "our", "your", "there", "here", "what", "when", "where", "who", "why", "how", "if", "in", "on", "at",
             "by", "for", "from", "of", "to", "with", "as", "after", "before", "until", "while", "because", "yes",
             "no", "not", "one", "every", "each", "all", "some", "most", "many", "few", "only", "just", "even",
             "still", "inside", "outside", "today", "tonight", "monday", "tuesday", "wednesday", "thursday",
             "friday", "saturday", "sunday", "mr", "mrs", "ms", "dr"}


def _f(x: float, d: int = 4) -> str:
    s = f"{float(x):.{d}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _read(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _env_mode() -> str:
    v = (os.environ.get("FRONTIER_JUMPZOOM") or "").strip().lower()
    return "off" if v in ("0", "off", "false", "no") else "on" if v in ("1", "on", "true", "yes", "all") else ""


def enabled(look: dict) -> bool:
    """look.jumpzoom set (true or a dict without "on": false); FRONTIER_JUMPZOOM=0/1 wins. Opt-in per style, none yet
    (10-21: never the long calm documentaries — history, strata, legend, NK, zimna-wojna; Robin sees it first)."""
    mode = _env_mode()
    if mode:
        return mode == "on"
    c = (look or {}).get("jumpzoom")
    return c is True or (isinstance(c, dict) and c.get("on", True) is not False)


def _sizes() -> tuple:
    """(MIN_SHOT_S, the closer size) from presenter_moves — Frontier's own shot-size grammar, one source of truth."""
    try:
        import presenter_moves as PM
        return float(PM.MIN_SHOT_S), float(PM.SIZE["medium"])
    except Exception:                                          # noqa: BLE001 - its file is missing: the same values
        return 2.4, 1.22


def settings(look: dict) -> dict:
    c = (look or {}).get("jumpzoom")
    c = c if isinstance(c, dict) else {}
    num = lambda k, d: float(c[k]) if isinstance(c.get(k), (int, float)) else d          # noqa: E731
    return {"amount": max(0.02, min(0.15, num("amount", AMOUNT))),
            "jump_scale": max(1.04, min(1.25, num("jump_scale", JUMP_SCALE))),
            "punched": max(1.06, min(1.30, num("punched", _sizes()[1]))),
            "rhythm": c.get("rhythm", True) is not False, "jumps": c.get("jumps", True) is not False,
            "punches": c.get("punches", False) is True}


# ── what was said, when ─────────────────────────────────────────────────────────────────────────────────────────────
def words_of(job: Path) -> list:
    """[(start, end, word)] on the voice's clock: words_onset.json (acoustic onsets) else words_heard.json."""
    job = Path(job)
    on = _read(job / "words_onset.json")
    if isinstance(on, list) and on and isinstance(on[0], dict):
        return [(float(w.get("s") or 0), float(w.get("e") or 0), str(w.get("w") or "")) for w in on if w.get("w")]
    heard = _read(job / "words_heard.json")
    if isinstance(heard, list):
        return [(float(w[1]), float(w[2]), str(w[0])) for w in heard if isinstance(w, list) and len(w) >= 3]
    return []


def _bare(word: str) -> str:
    return re.sub(r"^[^\w]+|[^\w]+$", "", word or "")


def _is_number(word: str) -> bool:
    b = _bare(word).lower()
    return bool(re.search(r"\d", b)) or b in NUMBER_WORDS


def key_words(words: list, labels: list = ()) -> list:
    """[(t, priority, word)] worth a punch: 3 = the word a director label sits on (it judged that word worth text),
    2 = the first word of a number, 1 = a name's first mention (capitalised mid-sentence). Everything else: 0, skipped."""
    out, seen_names = [], set()
    lab = []
    for o in labels or []:
        try:
            lab.append((float(o.get("t") or 0), float(o.get("dur") or 0), str(o.get("text") or "").lower()))
        except (TypeError, ValueError, AttributeError):
            continue
    prev = ""
    for i, (s, _e, w) in enumerate(words):
        b = _bare(w)
        if not b:
            prev = w
            continue
        pr = 0
        bl = b.lower()
        for lt, ld, text in lab:                          # the label is up while the word is said (or just before)
            if lt - 0.6 <= s <= lt + max(ld, 0.6) and (bl in re.findall(r"[\w']+", text)
                                                       or (_is_number(w) and re.search(r"\d", text))):
                pr = 3
                break
        # a number run ("two hundred thousand") is one figure: its first word only (the previous word a number said
        # right before it)
        run = i and _is_number(words[i - 1][2]) and s - float(words[i - 1][1]) < 0.45
        if not pr and _is_number(w) and not run:
            pr = 2
        if not pr and b[:1].isupper() and len(b) >= 3 and bl not in NOT_NAMES and prev and not re.search(r"[.!?:\"”]$", prev):
            if bl not in seen_names:
                pr = 1
                seen_names.add(bl)
        if pr:
            out.append((round(s, 3), pr, b))
        prev = w
    return out


def _zone(t: float, hook_end: float, payoffs: list) -> str:
    if t < hook_end:
        return "hook"
    if any(a - 0.3 <= t <= b + 0.3 for a, b in payoffs):
        return "payoff"
    return "body"


def budget(t: float) -> float:
    """The edit budget at t: 1.0 in the first minute, then 0.7 shrinking by 15 % a minute, never under 0.35 — the
    gaps between punches grow as the film goes on (the hook sells, the body breathes)."""
    if t < 60.0:
        return 1.0
    return max(0.35, 0.7 * 0.85 ** int((t - 60.0) // 60.0))


# ── the plan ────────────────────────────────────────────────────────────────────────────────────────────────────────
def slots(plan_list: list, job: Path = None) -> list:
    """[{idx, kind, path, t0, t1, ok, video}] — every plan slot on the film's clock (running sum of durations, as
    devices.py counts them); ok = real footage or a photo this effect may zoom."""
    job = Path(job) if job else None
    fx = _read(job / "fx_plan.json", {}) if job else {}
    clips = _read(job / "youtube" / "clips.json", []) if job else []
    vid_of, height_of = {}, {}
    for c in clips if isinstance(clips, list) else []:
        if isinstance(c, dict) and c.get("path"):
            vid_of[Path(str(c["path"])).name] = str(c.get("video") or "")
            h = c.get("eff_h") or c.get("src_h")
            if isinstance(h, (int, float)) and h > 0:
                height_of[Path(str(c["path"])).name] = int(h)
    out, t = [], 0.0
    for idx, e in enumerate(plan_list or []):
        try:
            kind, path, _leak, dur = e[0], e[1], e[2], float(e[3])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        p = Path(str(path or ""))
        parts = {x.lower() for x in p.parts}
        f = fx.get(str(idx)) if isinstance(fx, dict) else None
        treated = isinstance(f, dict) and (f.get("t") in SKIP_TREATMENTS or f.get("frame") not in FULL_BLEED)
        ok = kind in ("video", "photo") and not (parts & SKIP_DIRS) and not treated and dur >= MIN_SLOT
        h = height_of.get(p.name, 0)
        if ok and kind == "video" and not h and job is not None and dur >= 2 * _sizes()[0]:
            src = p if p.is_absolute() else job / p
            h = _height(src) if src.is_file() else 0       # the clip as cut: its own lines (clips.json had none)
        out.append({"idx": idx, "kind": kind, "path": str(path), "t0": round(t, 3), "t1": round(t + dur, 3),
                    "ok": ok, "video": vid_of.get(p.name, "") if kind == "video" else "", "height": h})
        t += dur
    return out


def punched_for(height: int, most: float = None) -> float:
    """The closer framing for a source of `height` real lines: as close as presenter_moves' medium size while LINES_KEPT
    of the clip's own lines stay in the crop (a 480p clip is not blown up), never under PUNCHED_MIN; unknown = `most`."""
    most = _sizes()[1] if most is None else most
    if not height or height <= 0:
        return round(most, 3)
    return round(max(PUNCHED_MIN, min(most, height / LINES_KEPT)), 3)


def _height(path: str) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=height",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().split(",")[0])
    except (ValueError, IndexError):
        return 0


def sentence_starts(words: list) -> list:
    """Onsets of the words that open a sentence (the word before ends on . ! ? …) — where presenter_moves cuts a talk."""
    return [float(w[0]) for i, w in enumerate(words or []) if i and SENTENCE_END.search(str(words[i - 1][2]) or "")]


def rhythm_cuts(t0: float, t1: float, starts: list) -> list:
    """Where a footage shot [t0, t1] changes size, in seconds into the shot: presenter_moves.shots() over the sentence
    starts inside it (a cut only on a sentence start, at least MIN_SHOT_S from the last cut and from the end, wide then
    medium, never the same size twice running). [] when no sentence starts at a usable place."""
    dur = t1 - t0
    min_shot = _sizes()[0]
    if dur < 2 * min_shot:
        return []
    inside = [round(s - t0, 3) for s in starts if t0 < s < t1]
    try:
        import presenter_moves as PM
        parts = PM.shots(dur, inside, moves=("wide", "medium"), first="wide")
        return [round(a, 3) for a, _b, _k in parts[1:]]
    except Exception:                                          # noqa: BLE001 - the same rule, stated here
        cuts = [0.0]
        for s in inside:
            if s - cuts[-1] >= min_shot and dur - s >= min_shot:
                cuts.append(s)
        return cuts[1:]


def plan_events(sl: list, words: list, labels: list = (), beats: list = (), cfg: dict = None) -> dict:
    """{idx: [event]} — event {"kind": "rhythm", "cuts": [s into the slot], "scale": punched} (parts alternate
    wide / punched, wide first), {"kind": "jump", "scale": s} or {"kind": "punch", "at": s into the slot, "z": amount,
    "word"}. Pure (no files): plan() reads the job and calls this."""
    cfg = dict(settings({}), **(cfg or {}))
    hook_end = HOOK_S
    payoffs = []
    for b in beats or []:
        try:
            tag, t0, t1 = str(b.get("tag") or ""), float(b.get("t0") or 0), float(b.get("t1") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if tag == "HOOK_END":
            hook_end = max(4.0, min(45.0, t1))
        if tag in PAYOFF_TAGS:
            payoffs.append((t0, t1))
    events: dict = {}
    if cfg["rhythm"]:
        starts = sentence_starts(words)
        run = 0                                                 # the playbook: never the same device three times running
        for s in sl:
            if not (s["ok"] and s["kind"] == "video"):
                continue
            cuts = rhythm_cuts(s["t0"], s["t1"], starts) if run < 2 else []
            if cuts:
                events.setdefault(s["idx"], []).append({"kind": "rhythm", "cuts": cuts,
                                                        "scale": punched_for(s.get("height", 0), cfg["punched"])})
                run += 1
            else:
                run = 0
    if cfg["jumps"]:
        run = 0
        for a, b in zip(sl, sl[1:]):
            same = a["ok"] and b["ok"] and a["video"] and a["video"] == b["video"] and abs(a["t1"] - b["t0"]) < 0.05
            run = run + 1 if same else 0
            if same and run % 2 == 1 and not any(e["kind"] == "rhythm" for e in events.get(b["idx"], [])):
                events.setdefault(b["idx"], []).append({"kind": "jump", "scale": round(cfg["jump_scale"], 3)})
    if cfg["punches"]:
        cands = key_words(words, labels)
        last = -1e9
        for s in sl:
            if not s["ok"]:
                continue
            lo, hi = s["t0"] + EDGE_IN, s["t1"] - EDGE_OUT - PUNCH_S * 0.5
            best = None
            for t, pr, w in cands:
                if not lo <= t <= hi:
                    continue
                zone = _zone(t, hook_end, payoffs)
                if zone == "body" and pr < 2:
                    continue                                   # the body gets labels and numbers, never just a name
                if t - last < GAP[zone] / budget(t):
                    continue
                if best is None or (pr, -t) > (best[1], -best[0]):
                    best = (t, pr, w, zone)
            if best:
                t, pr, w, zone = best
                at = max(0.0, t - s["t0"] - LEAD_S)
                events.setdefault(s["idx"], []).append({"kind": "punch", "at": round(at, 3), "z": cfg["amount"],
                                                        "word": w, "zone": zone, "t": t})
                last = t
    return events


def plan(job, plan_list: list, look: dict = None) -> dict:
    """Every slot's events for a job (also job/jumpzoom.json, for QC and the timeline editor)."""
    job = Path(job)
    labels = _read(job / "overlays.json", [])
    beats = _read(job / "beats.json", [])
    ev = plan_events(slots(plan_list, job), words_of(job), labels if isinstance(labels, list) else [],
                     beats if isinstance(beats, list) else [], settings(look or {}))
    try:
        (job / "jumpzoom.json").write_text(json.dumps({str(k): v for k, v in sorted(ev.items())}, indent=1),
                                           encoding="utf-8")
    except OSError:
        pass
    return ev


# ── the filter ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _clip01(x: str) -> str:
    """clip(x,0,1) without commas (motion6's trick: no filtergraph escaping inside perspective's expressions)."""
    return f"((abs({x})-abs({x}-1)+1)/2)"


def zoom_vf(events: list, n: int, anchor=ANCHOR) -> str:
    """ffmpeg perspective (sense=source, cubic, eval=frame = sub-pixel) of one slot over exactly n frames: the jump's
    size times 1 + every punch eased out from its frame. "" when the slot keeps its framing."""
    scale = 1.0
    terms, parts = [], []
    for e in events or []:
        if e.get("kind") == "jump":
            scale *= float(e.get("scale") or 1.0)
        elif e.get("kind") == "rhythm":
            frames = [0] + [max(1, int(round(float(c) * FPS))) for c in e.get("cuts") or []] + [n]
            up = float(e.get("scale") or _sizes()[1]) - 1.0
            for k in range(1, len(frames) - 1, 2):              # the 2nd, 4th ... part is punched in (wide first)
                fa, fb = frames[k], frames[k + 1]
                if fa < n:                                      # on frame index (on-1) in [fa, fb): a hard step
                    parts.append(f"{_f(up)}*({_clip01(f'on-{fa}')}-{_clip01(f'on-{fb}')})")
        elif e.get("kind") == "punch":
            f0 = max(0, int(round(float(e.get("at") or 0) * FPS)))
            if f0 >= n - 2:
                continue
            k = max(2, int(round(PUNCH_S * FPS)))
            c = _clip01(f"(on-1-{f0})/{k}")
            terms.append(f"{_f(float(e.get('z') or AMOUNT))}*(1-(1-{c})*(1-{c})*(1-{c}))")
    if not terms and not parts and abs(scale - 1.0) < 1e-6:
        return ""
    z = _f(scale)
    if parts:
        z = f"({z}*(1+{'+'.join(parts)}))"
    if terms:
        z = f"({z}*(1+{'+'.join(terms)}))"
    cx, cy = _f(anchor[0], 3), _f(anchor[1], 3)
    l, t = f"({cx}*(1-1/{z}))", f"({cy}*(1-1/{z}))"
    r, b = f"({l}+1/{z})", f"({t}+1/{z})"
    return (f"perspective=x0='W*{l}':y0='H*{t}':x1='W*{r}':y1='H*{t}':x2='W*{l}':y2='H*{b}':"
            f"x3='W*{r}':y3='H*{b}':interpolation=cubic:sense=source:eval=frame")


# ── the segment pass (motion6's pattern: idempotent, the original kept, a short write refused) ───────────────────────
def _nframes(p) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().strip(","))
    except ValueError:
        return 0


def _colour_args(p) -> list:
    """The input's colour tags carried over (a BT.601 / BT.709 mix in one concat froze ffmpeg before: memory
    ffmpeg-colorspace-reinit-hang)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=color_space,color_primaries,color_transfer", "-of", "json", str(p)],
                       capture_output=True, text=True)
    try:
        s = (json.loads(r.stdout or "{}").get("streams") or [{}])[0]
    except ValueError:
        s = {}
    out = []
    for key, flag in (("color_space", "-colorspace"), ("color_primaries", "-color_primaries"),
                      ("color_transfer", "-color_trc")):
        v = str(s.get(key) or "")
        if v and v != "unknown":
            out += [flag, v]
    return out


def _stamp(seg: Path) -> str:
    st = seg.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def _sha(p) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()[:24]


def ensure(seg, idx: int, events: list, log=print) -> dict:
    """One rendered segment with its zoom. Writes seg_NNN.jz (what was done) and skips an unchanged segment it has
    seen. Idempotent: the segment before the zoom is kept in segments/.jzsrc/ under the zoomed file's sha, so a
    segment zoomed before is zoomed again FROM that original — never a punch on a punch."""
    seg = Path(seg)
    st = seg.with_suffix(".jz")
    old = _read(st, {})
    if isinstance(old, dict) and old.get("stamp") == _stamp(seg):
        return old
    store = seg.parent / SRC_DIR
    orig = store / f"{_sha(seg)}.mp4"
    again = orig.is_file()
    base = orig if again else seg
    meta = _read(orig.with_suffix(".json"), {}) if again else {}
    n = _nframes(base)
    vf = zoom_vf(events, n) if n > 2 else ""
    rep = {"idx": idx, "events": events, "zoomed": False}
    if vf and again and isinstance(meta, dict) and meta.get("vf") == vf:
        rep = dict(meta.get("rep") or rep, idx=idx, again=True, same=True)
    elif vf:
        tmp = seg.with_name(seg.stem + ".jz.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(base), "-vf", vf + ",format=yuv420p",
                        "-frames:v", str(n), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                        "-pix_fmt", "yuv420p", "-color_range", "tv", *_colour_args(base), "-r", str(FPS), str(tmp)],
                       check=True, capture_output=True)
        if _nframes(tmp) != n:                       # a short write exits 0 too (memory: concat-exits-zero-truncated)
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"jumpzoom: slot {idx} re-encode lost frames")
        store.mkdir(parents=True, exist_ok=True)
        keep = store / f"{_sha(tmp)}.mp4"
        if again:
            if keep != orig:
                orig.with_suffix(".json").unlink(missing_ok=True)
                os.replace(orig, keep)
        else:
            os.replace(seg, keep)
        os.replace(tmp, seg)
        rep["zoomed"] = True
        if again:
            rep["again"] = True
        keep.with_suffix(".json").write_text(json.dumps({"vf": vf, "rep": rep}), encoding="utf-8")
        said = ", ".join(f"punch on “{e['word']}” at {e['at']:.2f}s" if e["kind"] == "punch"
                         else f"rhythm ×{e['scale']:.2f} at {', '.join(f'{c:.2f}' for c in e['cuts'])} s"
                         if e["kind"] == "rhythm" else f"jump ×{e['scale']:.2f}" for e in events)
        log(f"  jumpzoom: slot {idx} — {said}")
    elif again:                                      # nothing to do now: the segment comes back as it was rendered
        orig.with_suffix(".json").unlink(missing_ok=True)
        os.replace(orig, seg)
        rep["restored"] = True
    rep["stamp"] = _stamp(seg)
    st.write_text(json.dumps(rep), encoding="utf-8")
    return rep


def wrap(one, plan_list: list, job, style: str, log=print, look: dict = None):
    """make_video hook (next to motion6.wrap in _render_astro_segments): every finished slot passes ensure() with its
    events. The plan is made once, on the first finished slot. Any failure keeps the slot exactly as rendered."""
    lock, box = threading.Lock(), {}

    def events_for(idx):
        with lock:
            if "ev" not in box:
                lk = look
                if lk is None:
                    try:
                        mv = sys.modules.get("make_video")
                        lk = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
                    except Exception:                          # noqa: BLE001
                        lk = {}
                try:
                    box["ev"] = plan(job, plan_list, lk)
                    n = sum(len(v) for v in box["ev"].values())
                    log(f"jumpzoom: {n} zoom(s) planned on {len(box['ev'])} slot(s)")
                except Exception as e:                         # noqa: BLE001 - no plan: every slot as rendered
                    box["ev"] = {}
                    log(f"jumpzoom: skipped — {type(e).__name__}: {str(e)[:120]}")
            return box["ev"].get(idx) or []

    def one_jz(idx, entry):
        seg = one(idx, entry)
        try:
            ev = events_for(idx)
            if seg is not None and Path(seg).exists() and (ev or (Path(seg).parent / SRC_DIR).is_dir()):
                ensure(seg, idx, ev, log=log)
        except Exception as e:                                 # noqa: BLE001 - the slot stays as rendered
            log(f"  jumpzoom: slot {idx} kept as rendered — {type(e).__name__}: {str(e)[:120]}")
        return seg
    return one_jz


# ── proof: a before | after cut of a finished job's slots, from the job's own clips and photos ─────────────────────
def _plain(src: str, dur: float, out: Path, kind: str) -> None:
    """A slot as a plain 1080p segment (cover fit, no move) of EXACTLY the slot's frames — a clip shorter than its slot
    holds its last frame, as the engine's segments do — the 'before' the demo zooms."""
    fit = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},"
           f"tpad=stop_mode=clone:stop_duration={dur:.3f}")
    inp = ["-loop", "1", "-t", f"{dur:.3f}", "-i", src] if kind == "photo" else ["-t", f"{dur:.3f}", "-i", src]
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inp, "-vf", fit + ",format=yuv420p", "-frames:v",
                    str(max(1, int(round(dur * FPS)))), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                    str(out)], check=True, capture_output=True)


def demo(job, out, to: float = 25.0, log=print) -> dict:
    """Plain slots of a finished job up to `to` seconds (cards/maps as black stand-ins), the same slots through
    ensure(), side by side over the job's voice — the word and the punch on one screen."""
    job, out = Path(job), Path(out)
    pl = _read(job / "plan.json", [])
    work = out.parent / (out.stem + "_work")
    work.mkdir(parents=True, exist_ok=True)
    sl = slots(pl, job)
    by_idx = {s["idx"]: s for s in sl}
    ev = plan_events(sl, words_of(job), _read(job / "overlays.json", []) or [], _read(job / "beats.json", []) or [],
                     settings({}))
    before, after = [], []
    for s in sl:
        if s["t0"] >= to:
            break
        dur = s["t1"] - s["t0"]
        b = work / f"b_{s['idx']:03d}.mp4"
        src = s["path"] if Path(s["path"]).is_absolute() else str(job / s["path"])
        if s["ok"] and Path(src).exists():
            _plain(src, dur, b, s["kind"])
        else:
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x101010:s={W}x{H}:r={FPS}",
                            "-t", f"{dur:.3f}", "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                            str(b)], check=True, capture_output=True)
        a = work / f"a_{s['idx']:03d}.mp4"
        subprocess.run(["cp", str(b), str(a)], check=True)
        if ev.get(s["idx"]):
            ensure(a, s["idx"], ev[s["idx"]], log=log)
        before.append(b)
        after.append(a)

    def cat(files, dest):
        lst = dest.with_suffix(".txt")
        lst.write_text("".join(f"file '{f}'\n" for f in files), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                        str(dest)], check=True, capture_output=True)
    cat(before, work / "before.mp4")
    cat(after, work / "after.mp4")
    audio = job / "audio.mp3"
    font = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
    lab = (f",drawtext=fontfile='{font}':text='%s':x=40:y=40:fontsize=54:fontcolor=white:box=1:boxcolor=black@0.55"
           if Path(font).exists() else "")
    fg = (f"[0:v]scale=960:540{lab % 'BEFORE' if lab else ''}[l];[1:v]scale=960:540{lab % 'JUMP CUT ZOOM' if lab else ''}[r];"
          "[l][r]hstack=inputs=2[v]")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(work / "before.mp4"), "-i", str(work / "after.mp4")]
    if audio.exists():
        cmd += ["-i", str(audio)]
    cmd += ["-filter_complex", fg, "-map", "[v]"] + (["-map", "2:a", "-shortest"] if audio.exists() else []) + \
        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    return {"out": str(out), "events": {str(k): v for k, v in ev.items() if by_idx[k]["t0"] < to}}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) >= 2 and argv[0] == "plan":
        job = Path(argv[1])
        ev = plan(job, _read(job / "plan.json", []), {})
        for k in sorted(ev):
            for e in ev[k]:
                print(f"slot {k:3d}  " + (f"punch “{e['word']}” t={e['t']:.2f}s ({e['zone']})" if e["kind"] == "punch"
                                         else f"rhythm ×{e['scale']:.2f}, jumps at {e['cuts']} s into the shot"
                                         if e["kind"] == "rhythm" else f"jump ×{e['scale']:.2f}"))
        return 0
    if len(argv) >= 3 and argv[0] == "demo":
        to = float(argv[argv.index("--to") + 1]) if "--to" in argv else 25.0
        print(json.dumps(demo(Path(argv[1]), Path(argv[2]), to=to), indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
