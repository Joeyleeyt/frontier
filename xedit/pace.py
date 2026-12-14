#!/usr/bin/env python3
"""xedit/pace.py — the voice at >= 165 words a minute (Robin 10-15: "je to pomalý docela, celé to video").

v4 voices ignore a speed setting, so the read is tightened afterwards (memory v4-pace-pause-compression): pauses found
in the AUDIO are shortened (10 ms RMS frames 38 dB under the 95th-percentile speech level; a word boundary is never cut —
that clipped words), then a gentle atempo (<= 1.12) only when the pauses alone do not reach the target. The subtitles
are moved with the same time map; the word clock is heard again by the pipeline (words_heard.json is removed).

    apply(job, mp3, srt, cfg, log) -> {"before_wpm", "after_wpm", "cut_s", "atempo"} or {} (nothing to do)
cfg (look.v6.xedit.pace): {"wpm": 165, "atempo_max": 1.12, "gap_in": 0.10, "gap_end": 0.22, "off": false}
Idempotent: job/audio.paced.json records the md5 of the paced file; the first read is kept as audio.unpaced.mp3.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

SR = 44100
LEAD, TRAIL, XF = 0.06, 0.25, 0.006
DEFAULT = {"wpm": 165.0, "atempo_max": 1.12, "gap_in": 0.10, "gap_end": 0.22}


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _decode(p: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True, timeout=600).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def _words(job: Path) -> list:
    for n in ("words_heard.json", "words.json"):
        try:
            d = json.loads((job / n).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        d = d.get("words") if isinstance(d, dict) else d
        out = []
        for w in d or []:
            if isinstance(w, dict) and "s" in w:
                out.append({"w": str(w.get("w", "")), "s": float(w["s"]), "e": float(w.get("e", w["s"]))})
            elif isinstance(w, (list, tuple)) and len(w) >= 3:
                out.append({"w": str(w[0]), "s": float(w[1]), "e": float(w[2])})
        if out:
            return out
    return []


def cuts_for(x: np.ndarray, words: list, gap_in: float, gap_end: float) -> list:
    """[(t0, t1)] spans of silence to remove (seconds of the input)."""
    hop = int(0.010 * SR)
    n = len(x) // hop
    if n < 10:
        return []
    fr = x[: n * hop].reshape(n, hop)
    db = 20 * np.log10(np.sqrt((fr ** 2).mean(axis=1)) + 1e-9)
    loud = db[db > -80]
    ref = float(np.percentile(loud, 95)) if len(loud) else -20.0
    sil = db < ref - 38.0
    runs, i = [], 0
    while i < n:
        if sil[i]:
            j = i
            while j < n and sil[j]:
                j += 1
            runs.append((i * hop / SR, j * hop / SR))
            i = j
        else:
            i += 1
    end_t = len(x) / SR
    cuts = []
    for r0, r1 in runs:
        dur = r1 - r0
        if r0 <= 0.011:
            if dur > LEAD + 0.02:
                cuts.append((0.0, r1 - LEAD))
            continue
        if r1 >= end_t - 0.02:
            if dur > TRAIL + 0.02:
                cuts.append((r0 + TRAIL, end_t))
            continue
        if words:
            before = [w for w in words if w["e"] <= r0 + 0.35]
            last = before[-1]["w"].rstrip("\"')”’") if before else ""
            lim = gap_end if last.endswith((".", "?", "!", ":", ";")) else max(gap_in, 0.24) if last.endswith(",") \
                else gap_in
        else:
            lim = gap_end if dur >= 0.45 else gap_in
        if dur > lim + 0.03:
            cuts.append((r0 + lim / 2, r1 - lim / 2))
    return cuts


def splice(x: np.ndarray, cuts: list) -> np.ndarray:
    if not cuts:
        return x
    pieces, pos, nx = [], 0, int(XF * SR)
    for c0, c1 in cuts:
        i0, i1 = int(c0 * SR), int(c1 * SR)
        seg = x[pos:i0].copy()
        if len(seg) > 2 * nx:
            if pos > 0:
                seg[:nx] *= np.linspace(0, 1, nx, dtype=np.float32)
            seg[-nx:] *= np.linspace(1, 0, nx, dtype=np.float32)
        pieces.append(seg)
        pos = i1
    tail = x[pos:].copy()
    if len(tail) > nx and pos > 0:
        tail[:nx] *= np.linspace(0, 1, nx, dtype=np.float32)
    pieces.append(tail)
    return np.concatenate(pieces)


def time_map(cuts: list, rate: float):
    """old second -> new second (after the cuts, then atempo)."""
    cs = sorted(cuts)

    def f(t: float) -> float:
        removed = 0.0
        for c0, c1 in cs:
            if t >= c1:
                removed += c1 - c0
            elif t > c0:
                removed += t - c0
                break
            else:
                break
        return max(0.0, (t - removed) / rate)
    return f


def _remap_srt(srt: Path, f) -> None:
    def conv(m):
        h, mi, sec = int(m.group(1)), int(m.group(2)), float(m.group(3).replace(",", "."))
        t = f(h * 3600 + mi * 60 + sec)
        return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},{int(round(t % 1 * 1000)) % 1000:03d}"
    srt.write_text(re.sub(r"(\d{2}):(\d{2}):(\d{2}[.,]\d{3})", conv, srt.read_text(encoding="utf-8")), encoding="utf-8")


def apply(job, mp3, srt=None, cfg: dict = None, log=print, n_words: int = 0) -> dict:
    job, mp3 = Path(job), Path(mp3)
    cfg = dict(DEFAULT, **(cfg or {}))
    if cfg.get("off") or not mp3.exists():
        return {}
    mark = job / "audio.paced.json"
    try:
        old = json.loads(mark.read_text(encoding="utf-8"))
        if old.get("md5") == _md5(mp3):
            return {}                                           # this file is the paced one already
    except (OSError, ValueError):
        pass
    words = _words(job)
    if not n_words:
        try:
            n_words = len((job / "script.txt").read_text(encoding="utf-8").split())
        except OSError:
            n_words = len(words)
    x = _decode(mp3)
    dur0 = len(x) / SR
    if dur0 < 3 or n_words < 10:
        return {}
    wpm0 = n_words / dur0 * 60
    cuts = cuts_for(x, words, float(cfg["gap_in"]), float(cfg["gap_end"]))
    y = splice(x, cuts)
    dur1 = len(y) / SR
    wpm1 = n_words / dur1 * 60
    rate = max(1.0, min(float(cfg["atempo_max"]), float(cfg["wpm"]) / max(1.0, wpm1)))
    if wpm0 >= float(cfg["wpm"]) - 1:
        return {}
    backup = job / "audio.unpaced.mp3"
    if not backup.exists():
        shutil.copy2(mp3, backup)
    wav = job / "_paced.wav"
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    tmp = mp3.with_suffix(".paced.mp3")
    af = f"atempo={rate:.4f}" if rate > 1.001 else "anull"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-filter:a", af, "-ar", "44100", "-ac", "1",
                    "-c:a", "libmp3lame", "-q:a", "2", str(tmp)], check=True, capture_output=True, timeout=600)
    wav.unlink(missing_ok=True)
    tmp.replace(mp3)
    if srt and Path(srt).exists():
        _remap_srt(Path(srt), time_map(cuts, rate))
    for n in ("words_heard.json", "words_onset.json"):             # the pipeline hears the new read again
        (job / n).unlink(missing_ok=True)
    dur2 = dur1 / rate
    rep = {"md5": _md5(mp3), "before_s": round(dur0, 2), "after_s": round(dur2, 2), "cut_s": round(dur0 - dur1, 2),
           "atempo": round(rate, 4), "before_wpm": round(wpm0, 1), "after_wpm": round(n_words / dur2 * 60, 1),
           "pauses_cut": len(cuts)}
    mark.write_text(json.dumps(rep, indent=1), encoding="utf-8")
    log(f"  voice pace (XEDIT): {rep['before_wpm']:.0f} -> {rep['after_wpm']:.0f} wpm ({len(cuts)} pauses shortened, "
        f"-{rep['cut_s']:.1f} s, atempo {rate:.3f}) — {dur0:.1f} s -> {dur2:.1f} s")
    return rep
