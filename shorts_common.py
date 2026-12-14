"""shorts_common.py — the small things every part of the Short-form studio shares.

The studio is four modules that hand each other files, not objects:

    shorts_brief.py   product → brief → concepts → script.json           (Claude)
    shorts_shots.py   script + voice → keyframes → clips                  (image / video / lip-sync engines)
    shorts_edit.py    clips + voice + words → 1080x1920 master, ad cut, teaser, captions, music
    shorts.py         the batch, the queue runner, the API's engine room

What lives here is what all of them must agree on: where a batch and a video keep their files, the word clock
the captions and the cuts are timed from, the shot record, the cost ledger every paid call writes to, and DRY mode —
local stand-ins for every paid call, so the whole chain can be built and tested without spending a cent.

Nothing here calls a paid service.
"""

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

W, H, FPS = 1080, 1920, 30          # the canvas every short is cut on
ASPECT = "9:16"
STYLE = "shorts"                    # style.txt of a short; also the output folder name
USD_PER_HEYGEN_CREDIT = 0.048       # a Creator/Pro plan's $ per credit (heygen.com/pricing, 2026-10-07)

SHOT_TYPES = ("talk", "talk_action", "hands", "product", "metaphor", "broll", "card")
SPEAKING = ("talk", "talk_action")  # shots where a mouth says the line on screen
TIERS = ("lean", "standard", "smart", "pro", "premium")   # cheapest first (the Budget step's chips)
DEFAULT_TIER = "smart"              # a new batch starts here: pro engines only where they show (10-12)


# ── DRY mode ────────────────────────────────────────────────────────────────────
def dry(flag=None) -> bool:
    """True when paid calls must be replaced by local stand-ins: an explicit flag wins, else FRONTIER_SHORTS_DRY=1."""
    if flag is not None:
        return bool(flag)
    return (os.environ.get("FRONTIER_SHORTS_DRY") or "").strip().lower() in ("1", "true", "yes", "on")


# ── folders ─────────────────────────────────────────────────────────────────────
def output_root() -> Path:
    """Frontier's output root (make_video decides it once: FRONTIER_OUTPUT when writable, else Frontier/output)."""
    import make_video as mv
    return Path(mv.OUTPUT_ROOT)


def shorts_root() -> Path:
    return output_root() / STYLE


def batches_root() -> Path:
    return shorts_root() / "_batches"


def batch_dir(batch_id: str) -> Path:
    """A batch's folder. The id is checked so a request can never walk out of _batches/."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,80}", batch_id or ""):
        raise ValueError(f"not a batch id: {batch_id!r}")
    return batches_root() / batch_id


def work_dir(slug: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,90}", slug or ""):
        raise ValueError(f"not a video slug: {slug!r}")
    return shorts_root() / "_work" / slug


# ── JSON on disk (atomic, utf-8 — a crash never leaves half a file) ─────────────
def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return path


# ── the word clock ──────────────────────────────────────────────────────────────
def _srt_t(s: str) -> float:
    h, m, rest = s.strip().replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(rest)


def words_from_srt(srt: Path) -> list:
    """[{w, t0, t1}] from a one-word-per-cue SRT (what make_video._eleven_tts_one writes from ElevenLabs' alignment).
    A cue holding several words is spread evenly over its span, so any SRT still gives a usable clock."""
    try:
        text = Path(srt).read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [x for x in block.splitlines() if x.strip()]
        tl = next((i for i, x in enumerate(lines) if "-->" in x), None)
        if tl is None:
            continue
        a, b = lines[tl].split("-->")
        t0, t1 = _srt_t(a), _srt_t(b.split()[0])
        toks = " ".join(lines[tl + 1:]).split()
        if not toks:
            continue
        span = max(0.0, t1 - t0) / len(toks)
        for i, w in enumerate(toks):
            out.append({"w": w, "t0": round(t0 + i * span, 3), "t1": round(t0 + (i + 1) * span, 3)})
    return out


def load_words(job: Path) -> list:
    """The video's word clock: words.json when written, else rebuilt from subs.srt (and saved)."""
    job = Path(job)
    w = read_json(job / "words.json")
    if isinstance(w, list) and w:
        return w
    w = words_from_srt(job / "subs.srt")
    if w:
        write_json(job / "words.json", w)
    return w


def norm_word(w: str) -> str:
    return re.sub(r"[^\w]+", "", (w or "").lower())


# ── cuts in the voice's own pauses ──────────────────────────────────────────────
# Robin 10-16: "sometimes it says one word of the next sentence, then it cuts to another shot". The word clock comes
# from an aligner (ElevenLabs' alignment, or whisper for the voice read through OpenRouter) and is often 0.1-0.3 s off
# at a sentence start, so a short first word ("In", "And", "So") sat before the cut and was heard on the shot before.
# These read the sound itself: a cut goes where the voice is quiet between two words.
EDGES_VERSION = "edges-2"
_CLAUSE_END = re.compile(r"[.!?…,;:–—][\"'”’»)\]]*$")


def pcm(path, sr: int = 16000) -> tuple:
    """(mono float32 samples, sr) of a media file's sound; an empty array when it cannot be read."""
    import numpy as np
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr),
                            "-f", "s16le", "-"], capture_output=True, timeout=180)
        return np.frombuffer(r.stdout, "<i2").astype(np.float32) / 32768.0, sr
    except (OSError, subprocess.SubprocessError):
        return np.zeros(0, np.float32), sr


def loudness_10ms(x, sr: int) -> tuple:
    """(dB per 10 ms frame, lightly smoothed; the silence threshold: the 98th percentile − 35 dB, never under −55)."""
    import numpy as np
    hop = max(1, sr // 100)
    n = len(x) // hop
    if n < 3:
        return np.zeros(0), -55.0
    e = np.sqrt((np.asarray(x[: n * hop], np.float64).reshape(n, hop) ** 2).mean(axis=1)) + 1e-9
    db = np.convolve(20 * np.log10(e), np.ones(3) / 3, mode="same")
    return db, max(-55.0, float(np.percentile(db, 98)) - 35.0)


def quiet_span(db, thr: float, lo: float, hi: float):
    """(a, b) seconds of the longest stretch under the silence threshold inside [lo, hi] — the pause between two
    words; when they run together, (m, m) at the quietest 10 ms. None for an empty window."""
    import numpy as np
    i0, i1 = max(0, int(round(lo * 100))), min(len(db), int(round(hi * 100)))
    if i1 - i0 < 1:
        return None
    seg = db[i0:i1]
    best, cur = None, None
    for k, v in enumerate(seg):
        if v <= thr:
            cur = [k, k + 1] if cur is None else [cur[0], k + 1]
            if best is None or cur[1] - cur[0] > best[1] - best[0]:
                best = list(cur)
        else:
            cur = None
    if best is not None and best[1] - best[0] >= 2:          # 20 ms or more under the threshold: a real pause
        return (i0 + best[0]) / 100.0, (i0 + best[1]) / 100.0
    m = (i0 + int(np.argmin(seg))) / 100.0 + 0.005
    return m, m


def sound_end(db, thr: float, t: float, limit: float) -> float:
    """Where the sound that is going on at second t stops: the start of the first 60 ms under the silence threshold
    after t; `limit` when it goes on that long."""
    i, lim, run = max(0, int(t * 100)), min(len(db), int(limit * 100)), 0
    while i < lim:
        run = run + 1 if db[i] <= thr else 0
        if run >= 6:
            return (i - 5) / 100.0
        i += 1
    return limit


def sound_start(db, thr: float, t: float, floor: float) -> float:
    """Where the sound going on at second t began: the end of the last 60 ms under the silence threshold before t;
    `floor` when it reaches back that far."""
    i, lo, run = min(len(db) - 1, int(t * 100)), max(0, int(floor * 100)), 0
    while i >= lo:
        run = run + 1 if db[i] <= thr else 0
        if run >= 6:
            return (i + 6) / 100.0
        i -= 1
    return floor


def first_sound(db, thr: float, t: float, limit: float):
    """The first second at or after t where the sound starts (30 ms over the silence threshold), before `limit`;
    None when it stays quiet."""
    i, lim, run = max(0, int(t * 100)), min(len(db), int(limit * 100)), 0
    while i < lim:
        run = run + 1 if db[i] > thr else 0
        if run >= 3:
            return (i - 2) / 100.0
        i += 1
    return None


def refine_edges(words: list, x, sr: int, every: bool = False, reach: float = 0.25) -> list:
    """The word clock with its clause edges moved onto the voice's real pauses: after a word that ends a sentence or
    a clause, that word ends where the sound stopped and the next starts where it started again — read from the
    audio within `reach` s of the aligner's times (`every`: at every word gap). New dicts; the input is untouched."""
    out = [dict(w) for w in words or []]
    if len(out) < 2 or x is None or not len(x):
        return out
    db, thr = loudness_10ms(x, sr)
    if not len(db):
        return out
    for i in range(len(out) - 1):
        a, b = out[i], out[i + 1]
        try:
            a0, a1, b0, b1 = float(a["t0"]), float(a["t1"]), float(b["t0"]), float(b["t1"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (every or _CLAUSE_END.search(str(a.get("w") or "").strip())):
            continue
        lo = max(a0 + 0.5 * (a1 - a0), a1 - reach)
        hi = min(b1 - 0.5 * (b1 - b0), b0 + reach)
        if hi - lo < 0.02:
            continue
        if hi - lo > 2 * reach + 0.1:
            # a long gap (a pause, a Flow take's payoff with its own sound): each edge is looked for near its own word,
            # never across the gap (10-16: one window over a 3 s payoff moved "In" 3 s early, into the take before)
            qa = quiet_span(db, thr, lo, min(hi, a1 + reach))
            qb = quiet_span(db, thr, max(lo, b0 - reach), hi)
            if qa is not None:
                a["t1"] = round(max(a0 + 0.04, min(qa[0], b0 - 0.02)), 3)
            if qb is not None:
                b["t0"] = round(min(b1 - 0.04, max(qb[1], a["t1"])), 3)
        else:
            q = quiet_span(db, thr, lo, hi)
            if q is None:
                continue
            s0, s1 = q
            a["t1"] = round(max(a0 + 0.04, min(s0, b1 - 0.08)), 3)
            b["t0"] = round(min(b1 - 0.04, max(s1, a["t1"])), 3)
        if b["t0"] >= hi - 0.011:
            # still quiet where the window ends (the aligner put the word far too early): its sound starts later
            s = first_sound(db, thr, hi, b1 - 0.04)
            if s is not None:
                b["t0"] = round(s, 3)
    return out


# ── shot records (shots.json) ───────────────────────────────────────────────────
def clean_payoff(p) -> dict:
    """A shot's visual payoff — the seconds right after its line where something visibly happens and nobody speaks
    (a viral reference's reveal: the sugar crust falls off the mannequin) — as {"seconds": 1.0–3.0, "action": "..."},
    or None."""
    if not isinstance(p, dict) or not str(p.get("action") or "").strip():
        return None
    try:
        s = float(p.get("seconds") or 2.0)
    except (TypeError, ValueError):
        s = 2.0
    return {"seconds": round(min(3.0, max(1.0, s)), 2), "action": re.sub(r"\s+", " ", str(p["action"])).strip()[:300]}


def new_shot(n: int, beat: dict, t0: float, t1: float, line: str = "") -> dict:
    """One shot of a video. t0/t1 are seconds on the voice track; a non-speaking shot still spans the words it
    plays under. `engine` is filled by shorts_shots.plan_shots; paths are relative to the video's folder."""
    sh = dict(beat.get("shot") or {})
    return {
        "n": n, "beat": beat.get("i"), "role": beat.get("role", ""), "type": sh.get("type", "talk"),
        "t0": round(float(t0), 3), "t1": round(float(t1), 3), "line": line or beat.get("line", ""),
        "framing": sh.get("framing", ""), "setting": sh.get("setting", ""), "action": sh.get("action", ""),
        "product": sh.get("product", "none"), "props": list(sh.get("props") or []), "camera": sh.get("camera", "static"),
        "keyframe_prompt": sh.get("keyframe_prompt", ""), "motion_prompt": sh.get("motion_prompt", ""),
        "emphasis": list(beat.get("emphasis") or []), "on_screen": beat.get("on_screen", ""), "sfx": beat.get("sfx", ""),
        "engine": {}, "keyframe": "", "clip": "", "audio": "", "status": "planned", "usd": 0.0, "qa": {}, "notes": [],
        **({"payoff": clean_payoff(sh.get("payoff"))} if clean_payoff(sh.get("payoff")) else {}),
    }


def load_shots(job: Path) -> list:
    s = read_json(Path(job) / "shots.json", [])
    return s if isinstance(s, list) else []


def save_shots(job: Path, shots: list) -> None:
    write_json(Path(job) / "shots.json", shots)


# ── the cost ledger (costs.json) ────────────────────────────────────────────────
class Ledger:
    """Every paid call of one video, measured where the provider lets us measure (wallet before/after, HeyGen credits),
    estimated otherwise — and the guard that keeps a video inside the budget the user picked."""

    _lock = threading.Lock()

    def __init__(self, job: Path, budget_usd: float = 0.0):
        self.path = Path(job) / "costs.json"
        d = read_json(self.path, {}) or {}
        self.d = {"currency": "USD", "items": list(d.get("items") or []),
                  "budget_usd": float(budget_usd or d.get("budget_usd") or 0.0)}
        # the budget guards ONE run: what earlier runs of this video paid stays in costs.json (the true total) but does
        # not eat this run's budget — a re-run that only re-cuts the edit was refused its two missing clips on 10-11
        self.run_from = len(self.d["items"])
        self._total()

    def _total(self):
        self.d["usd_total"] = round(sum(float(i.get("usd") or 0) for i in self.d["items"]), 4)
        self.d["heygen_credits"] = round(sum(float(i.get("credits") or 0) for i in self.d["items"]), 2)

    @property
    def spent(self) -> float:
        """Everything this video has cost, every run."""
        return float(self.d["usd_total"])

    @property
    def run_spent(self) -> float:
        """What this run has paid so far."""
        return round(sum(float(i.get("usd") or 0) for i in self.d["items"][self.run_from:]), 4)

    def add(self, step: str, engine: str, units: float, unit: str, usd: float, measured: bool = False,
            credits: float = 0.0, shot: int = None, note: str = "") -> dict:
        item = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "step": step, "engine": engine, "units": round(float(units), 3),
                "unit": unit, "usd": round(float(usd), 4), "measured": bool(measured)}
        if credits:
            item["credits"] = round(float(credits), 2)
        if shot is not None:
            item["shot"] = shot
        if note:
            item["note"] = note
        with self._lock:
            self.d["items"].append(item)
            self._total()
            write_json(self.path, self.d)
        return item

    def allows(self, next_usd: float, slack: float = 1.25) -> bool:
        """Whether a call costing next_usd keeps the video within budget × slack. No budget set = no limit."""
        b = float(self.d.get("budget_usd") or 0)
        return b <= 0 or self.run_spent + float(next_usd) <= b * slack


# ── local stand-ins for DRY mode and for tests ──────────────────────────────────
def _ff(args: list, timeout: int = 300) -> None:
    r = subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-300:]}")


def _hue(text: str) -> tuple:
    x = 0
    for ch in text or "x":
        x = (x * 31 + ord(ch)) % 360
    import colorsys
    r, g, b = colorsys.hls_to_rgb(x / 360, 0.32, 0.45)
    return int(r * 255), int(g * 255), int(b * 255)


def stand_in_image(dest: Path, text: str = "", w: int = W, h: int = H) -> Path:
    """A labelled flat picture in place of a generated one (DRY mode)."""
    from PIL import Image, ImageDraw
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (w, h), _hue(text))
    d = ImageDraw.Draw(im)
    y = h // 3
    for line in _wrap(text or "stand-in", 28)[:14]:
        d.text((w // 12, y), line, fill=(255, 255, 255))
        y += max(18, h // 60)
    im.save(dest, quality=88)
    return dest


def _wrap(text: str, n: int) -> list:
    out, cur = [], ""
    for word in str(text).split():
        if len(cur) + len(word) + 1 > n:
            out.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    return out + ([cur] if cur else [])


def stand_in_clip(dest: Path, seconds: float, text: str = "", audio: Path = None, image: Path = None,
                  w: int = W, h: int = H) -> Path:
    """A clip of the right size and length in place of a generated one (DRY mode): the keyframe (or a flat card)
    with a slow push, and the shot's own audio when given, so lip-sync shots keep their sound."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    seconds = max(0.5, float(seconds))
    if image is None or not Path(image).exists():
        image = stand_in_image(dest.with_suffix(".standin.jpg"), text, w, h)
    frames = int(round(seconds * FPS))
    vf = (f"scale={w * 2}:{h * 2},zoompan=z='1+0.04*on/{max(1, frames)}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f":d={frames}:s={w}x{h}:fps={FPS},format=yuv420p")
    args = ["-i", str(image)]           # one picture in; zoompan emits exactly `frames` frames from it
    if audio and Path(audio).exists():
        args += ["-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "128k", "-shortest"]
    args += ["-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-t", f"{seconds:.3f}", str(dest)]
    _ff(args)
    return dest


def duration(path: Path) -> float:
    """Seconds of a media file (0.0 when unreadable)."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        return float(r.stdout.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def cut_audio(src: Path, t0: float, t1: float, dest: Path, pad: float = 0.0) -> Path:
    """The voice between t0 and t1 (seconds), as its own file — what a speaking shot is driven by.
    pad adds a breath of silence at the end so a model's last mouth movement is not cut."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    af = f"apad=pad_dur={pad:.2f}" if pad > 0 else "anull"
    # -ss before -i seeks the input and restarts its clock, so the length is -t, never -to
    _ff(["-ss", f"{max(0.0, t0):.3f}", "-t", f"{max(0.05, t1 - t0):.3f}", "-i", str(src), "-af", af,
         "-ar", "44100", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "160k", str(dest)])
    return dest
