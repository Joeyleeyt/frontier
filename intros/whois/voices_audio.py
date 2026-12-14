"""intros/whois/voices_audio.py — signal helpers for voices.py: energy envelope, acoustic word edges, pitch (speaker
gender guess), the bed under a voice (music / noise / clean) and the final render (two-pass loudnorm, fades).

Learned on the Kim Yo Jong montage (2026-10-15): whisper's word times are 0.1-0.3 s off on many hits, and a fixed
threshold under the peak misses /k/ bursts and aspiration (a cut started 10 ms AFTER the burst). So edges come from
the envelope against the quiet floor next to the word, and every cut is checked by transcribing it again."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np

HOP = 0.005          # 5 ms frames
WIN = 0.020          # 20 ms RMS window
SR_OUT = 48000


def load_mono(path):
    import soundfile as sf
    x, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return x.mean(1).astype(np.float32), int(sr)


def env_db(x, sr) -> np.ndarray:
    """RMS level in dB of 20 ms frames every 5 ms; frame i is centred at i*HOP + WIN/2."""
    h, w = int(HOP * sr), int(WIN * sr)
    if len(x) < w + h:
        return np.full(1, -120.0)
    n = (len(x) - w) // h + 1
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    st = np.arange(n) * h
    return 10.0 * np.log10((c[st + w] - c[st]) / w + 1e-12)


def t2i(t: float) -> int:
    return max(0, int(round((t - WIN / 2) / HOP)))


def i2t(i: int) -> float:
    return i * HOP + WIN / 2


def boundaries(e: np.ndarray, lo: int, hi: int, thr: float, min_q: int = 5, valley_db: float = 9.0) -> tuple:
    """Acoustic edges between frames lo..hi: (onsets, offsets) as [(frame, pause_s, kind)]. A pause is a run of at
    least `min_q` frames at or under `thr` (kind "pause", its length in s); inside connected speech a valley at least
    `valley_db` under the peaks 80 ms either side is an edge too (kind "valley", pause 0)."""
    lo, hi = max(0, lo), min(len(e) - 1, hi)
    ons, offs = [], []
    q = e <= thr
    i = lo
    while i <= hi:
        if q[i]:
            j = i
            while j + 1 < len(e) and q[j + 1]:
                j += 1
            # the run may extend past lo/hi: measure it whole (that is the pause the cut can use)
            a = i
            while a - 1 >= 0 and q[a - 1]:
                a -= 1
            if j - a + 1 >= min_q:
                plen = (j - a + 1) * HOP
                if a - 1 >= lo:
                    offs.append((a - 1, plen, "pause"))      # last speech frame before the pause
                if j + 1 <= hi:
                    ons.append((j + 1, plen, "pause"))       # first speech frame after it
            i = j + 1
        else:
            i += 1
    k = 16
    for m in range(max(lo, k), min(hi, len(e) - k - 1) + 1):
        if q[m]:
            continue
        if e[m] <= e[m - 1] and e[m] <= e[m + 1]:
            left, right = e[m - k:m].max(), e[m + 1:m + k + 1].max()
            if e[m] <= min(left, right) - valley_db:
                ons.append((m, 0.0, "valley"))
                offs.append((m, 0.0, "valley"))
    return ons, offs


def levels(e: np.ndarray, a: float, b: float, pad: float = 1.5) -> tuple:
    """(speech level L = 95th pct over a..b, quiet floor F = 10th pct over a-pad..b+pad)."""
    i, j = t2i(a), max(t2i(a) + 1, t2i(b))
    L = float(np.percentile(e[i:j + 1], 95)) if j > i else float(e.max())
    fi, fj = t2i(max(0.0, a - pad)), min(len(e) - 1, t2i(b + pad))
    F = float(np.percentile(e[fi:fj + 1], 10)) if fj > fi else float(e.min())
    return L, F


def span_candidates(e: np.ndarray, ws: float, we: float, k: int = 4) -> list:
    """Acoustic spans for a word sequence whisper put at ws..we (often 0.1-0.3 s off): every pair of an edge near ws and
    an edge near we, best first. Each: dict(on, off (s), pre, post (pause s), kinds)."""
    L, F = levels(e, ws, we)
    thr = max(F + 6.0, L - 40.0)
    lo, hi = t2i(ws - 0.5), t2i(we + 0.5)
    ons, offs = boundaries(e, lo, hi, thr)
    wd = max(0.15, we - ws)
    out = []
    for oi, opre, okind in ons:
        to = i2t(oi) - WIN / 2 + HOP          # where the first speech frame starts
        if not (ws - 0.45 <= to <= ws + 0.3):
            continue
        for fi, fpost, fkind in offs:
            tf = i2t(fi) + WIN / 2 - HOP      # where the last speech frame ends
            if not (we - 0.3 <= tf <= we + 0.45) or tf <= to:
                continue
            d = tf - to
            if d < 0.25 or d < 0.55 * wd or d > 1.9 * wd + 0.15:
                continue
            score = abs(to - ws) + abs(tf - we) + 0.12 * ((okind == "valley") + (fkind == "valley"))
            out.append({"on": round(to, 3), "off": round(tf, 3), "pre": round(opre, 3), "post": round(fpost, 3),
                        "kinds": f"{okind}/{fkind}", "score": round(score, 3)})
    out.sort(key=lambda c: c["score"])
    seen, best = set(), []
    for c in out:
        key = (round(c["on"], 2), round(c["off"], 2))
        if key not in seen:
            seen.add(key)
            best.append(c)
        if len(best) >= k:
            break
    return best


def cut_points(span: dict, pre: float = 0.05, post: float = 0.08) -> tuple:
    """Cut start/end for an acoustic span: up to `pre` s before the first sound and `post` s after the last, never more
    than the pause beside it allows (15 ms kept free of the neighbouring word)."""
    s = span["on"] - (min(pre, max(0.0, span["pre"] - 0.015)) if span["pre"] > 0 else 0.0)
    e = span["off"] + (min(post, max(0.0, span["post"] - 0.015)) if span["post"] > 0 else 0.0)
    return max(0.0, s), e


def f0_median(x, sr, a: float, b: float):
    """Median F0 (Hz) over voiced 40 ms frames in a..b (autocorrelation, 70-400 Hz); None when too little voicing."""
    seg = x[int(max(0.0, a) * sr):int(b * sr)]
    fl, hp = int(0.04 * sr), int(0.01 * sr)
    if len(seg) < fl:
        return None
    lvl = float(np.sqrt((seg ** 2).mean())) + 1e-9
    lo_l, hi_l = int(sr / 400), int(sr / 70)
    win = np.hanning(fl)
    out = []
    for s in range(0, len(seg) - fl, hp):
        f = seg[s:s + fl] * win
        if np.sqrt((f ** 2).mean()) < 0.5 * lvl:
            continue
        ac = np.correlate(f, f, "full")[fl - 1:]
        if ac[0] <= 0:
            continue
        p = lo_l + int(np.argmax(ac[lo_l:hi_l]))
        if ac[p] / ac[0] > 0.45:
            out.append(sr / p)
    return float(np.median(out)) if len(out) >= 3 else None


def gender_of(f0):
    if f0 is None:
        return "unknown"
    return "male" if f0 < 162 else "female" if f0 > 172 else "unknown"


def bed(x, sr, e: np.ndarray, a: float, b: float) -> dict:
    """What is under the voice near a..b: the pauses (>= 120 ms at the quiet floor) within 3 s — their level against
    the speech, and their spectral flatness (low = tonal = music). {"db": rel level or None, "flat", "music": bool}"""
    L, F = levels(e, a, b, pad=3.0)
    thr = max(F + 6.0, L - 40.0)
    lo, hi = t2i(max(0.0, a - 3.0)), min(len(e) - 1, t2i(b + 3.0))
    q = e[lo:hi + 1] <= thr
    runs, i = [], 0
    while i < len(q):
        if q[i]:
            j = i
            while j + 1 < len(q) and q[j + 1]:
                j += 1
            if j - i + 1 >= 24:
                runs.append((lo + i + 4, lo + j - 4))        # trim the run's edges
            i = j + 1
        else:
            i += 1
    if not runs:
        return {"db": None, "flat": None, "music": False}
    lv = float(np.median(np.concatenate([e[r0:r1 + 1] for r0, r1 in runs if r1 > r0] or [np.array([F])])))
    samp = np.concatenate([x[int(i2t(r0) * sr):int(i2t(r1) * sr)] for r0, r1 in runs if r1 > r0] or [np.zeros(1)])
    flat = None
    n = 2048
    if len(samp) >= n:
        fl = []
        hann = np.hanning(n)
        for s in range(0, len(samp) - n, n // 2):
            sp = np.abs(np.fft.rfft(samp[s:s + n] * hann))[5:400] ** 2 + 1e-12
            fl.append(float(np.exp(np.mean(np.log(sp))) / np.mean(sp)))
        flat = float(np.median(fl)) if fl else None
    rel = round(lv - L, 1)
    music = rel > -26.0 and flat is not None and flat < 0.12
    return {"db": rel, "flat": None if flat is None else round(flat, 3), "music": bool(music)}


def edge_db(x, sr, s: float, e: float) -> tuple:
    """Level of the first and last 20 ms of a cut against its loudest 20 ms (a cut into a word shows > -18 dB)."""
    seg = x[int(s * sr):int(e * sr)]
    w = int(0.02 * sr)
    if len(seg) < 3 * w:
        return 0.0, 0.0
    pk = 10 * np.log10(np.convolve(seg ** 2, np.ones(w) / w, "valid").max() + 1e-12)
    f = 10 * np.log10((seg[:w] ** 2).mean() + 1e-12) - pk
    l_ = 10 * np.log10((seg[-w:] ** 2).mean() + 1e-12) - pk
    return round(float(f), 1), round(float(l_), 1)


def render(src, s: float, e: float, dest, fade_in: float = 0.010, fade_out: float = 0.030, lufs: float = -16.0,
           tp: float = -1.5) -> dict:
    """src[s:e] -> dest: 48 kHz stereo 16-bit, two-pass loudnorm (linear) to `lufs`/`tp`, then the fades."""
    d = e - s
    trim = f"atrim=start={s:.4f}:end={e:.4f},asetpts=PTS-STARTPTS"
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src), "-af",
                        trim + f",loudnorm=I={lufs}:TP={tp}:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=60)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr or "", re.S)
    j = json.loads(m.group(0)) if m else {}
    if j and j.get("input_i") not in (None, "-inf") and float(j.get("input_i", -99)) > -70:
        ln = (f"loudnorm=I={lufs}:TP={tp}:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
              f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    else:
        ln = f"loudnorm=I={lufs}:TP={tp}:LRA=11"
    af = (f"{trim},{ln},aresample={SR_OUT},afade=t=in:st=0:d={fade_in},"
          f"afade=t=out:st={max(0.0, d - fade_out):.4f}:d={fade_out}")
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", af, "-ac", "2", "-ar", str(SR_OUT),
                    "-c:a", "pcm_s16le", str(dest)], check=True, capture_output=True, timeout=60)
    return j


def pad(src, dest, sec: float = 0.4):
    """src with `sec` of silence before and after (whisper hears a clipped neighbour word better that way)."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-t", f"{sec}", "-i", f"anullsrc=r={SR_OUT}:cl=stereo",
                    "-i", str(src), "-f", "lavfi", "-t", f"{sec}", "-i", f"anullsrc=r={SR_OUT}:cl=stereo",
                    "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1", "-c:a", "pcm_s16le", str(dest)],
                   check=True, capture_output=True, timeout=60)


def to_wavs(media, wav48, wav16):
    """Any media file -> 48 kHz stereo wav (for cutting) + 16 kHz mono wav (for whisper)."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(media), "-vn", "-ac", "2", "-ar", "48000",
                    "-c:a", "pcm_s16le", str(wav48)], check=True, capture_output=True, timeout=120)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(media), "-vn", "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", str(wav16)], check=True, capture_output=True, timeout=120)


def key_onset(x, sr, ws: float, we: float) -> float:
    """The stressed-vowel onset of a key word whisper put at ws..we: the first frame from ws-0.06 that reaches the
    word's level minus 8 dB (where a boxed word should land)."""
    e = env_db(x, sr)
    i, j = t2i(max(0.0, ws - 0.2)), max(t2i(ws) + 1, t2i(we))
    if j <= i:
        return round(ws, 3)
    L = float(np.percentile(e[t2i(ws):j + 1], 95)) if j > t2i(ws) else float(e[i:j + 1].max())
    m_hi = min(j, t2i(ws + 0.06))
    k = i + int(np.argmin(e[i:m_hi + 1])) if m_hi > i else i   # the dip between the word before and the key word
    while k < j and e[k] < L - 5:                             # then the first frame near the word's own peak
        k += 1
    return round(i2t(k), 3)
