"""logointro/sound.py — sound design for a logo intro from the variant's cue sheet.

    fetch_kit(log)                  Epidemic sound effects for logo intros → assets/sfx/es/logointro/<cue>_<n>.wav +
                                    index.json (onset / peak / length per file). Epidemic only through its MCP endpoint
                                    (epidemic.py), ONE call at a time (parallel calls swap answers), md5 checked.
    mix(cues, dur, out_wav, seed)   every cue placed on the picture's clock (attack, peak or end aligned), the kit's
                                    recording when there is one, else a synthesised stand-in; mastered to -14 LUFS.

Cue = {"t": seconds, "kind": name, "gain": dB, "dur": seconds (for beds / buzz / risers)}.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent if (HERE.parent / "make_video.py").exists() else Path.home() / "Desktop" / "Frontier"
SR = 48000
KIT_DIR = FRONTIER / "assets" / "sfx" / "es" / "logointro"
XEDIT_KIT = FRONTIER / "assets" / "sfx" / "es" / "xedit"

# kit cue → (Epidemic search, min ms, max ms)
KIT = {
    "neon_buzz": ("neon light buzz flicker", 800, 8000),
    "zap": ("electric spark zap", 80, 1500),
    "hit": ("cinematic trailer hit impact", 900, 7000),
    "boom": ("deep cinematic boom long tail", 1500, 9000),
    "whoosh_fast": ("fast whoosh pass by", 250, 1500),
    "whoosh_deep": ("deep cinematic whoosh", 700, 3500),
    "riser": ("cinematic riser short", 1000, 4500),
    "reverse": ("reverse cymbal swell", 1000, 4500),
    "shimmer": ("magic shimmer sparkle", 400, 3500),
    "glint": ("metal shing glint", 150, 2500),
    "glitch": ("glitch digital stutter", 150, 2500),
    "smoke": ("smoke burst whoosh", 400, 3500),
    "ink": ("liquid drop splash", 150, 2500),
    "paper": ("paper tear rip", 250, 2500),
    "film": ("film projector start", 1000, 7000),
    "vhs": ("vhs tape insert play", 400, 5000),
    "drone": ("dark cinematic drone atmosphere", 5000, 16000),
    "data": ("digital data processing beeps", 300, 3500),
    "stamp": ("heavy stamp thud", 150, 1500),
    "swell": ("cinematic orchestral swell", 2000, 9000),
}
# what a variant's cue kind plays: (kit cues in order of preference, alignment)
KINDS = {
    "room": (["drone"], "attack"), "tail": (["drone", "swell"], "attack"), "bed": (["drone"], "attack"),
    "shimmer": (["shimmer"], "attack"), "glint": (["glint", "shimmer"], "peak"),
    "whoosh_fast": (["whoosh_fast", "x:swoosh", "x:light_flare"], "peak"),
    "whoosh_deep": (["whoosh_deep", "x:whoosh_deep"], "peak"),
    "zap": (["zap"], "peak"), "neon_on": (["neon_buzz"], "attack"),
    "riser_to": (["riser", "reverse", "x:riser", "x:reverse"], "end"),
    "impact": (["hit", "boom", "x:impact", "x:boom_tail"], "peak"), "boom": (["boom", "x:boom_tail"], "peak"),
    "sub": (["x:sub_drop", "boom"], "peak"),
    "glitch": (["glitch", "x:glitch"], "attack"), "smoke": (["smoke", "whoosh_deep"], "attack"),
    "ink": (["ink"], "attack"), "paper": (["paper", "x:tape_rip", "x:paper_whoosh"], "attack"),
    "film": (["film", "x:projector"], "attack"), "vhs": (["vhs"], "attack"), "data": (["data", "x:scan"], "attack"),
    "stamp": (["stamp", "x:stamp"], "peak"), "swell": (["swell"], "attack"), "flare": (["x:light_flare", "whoosh_fast"], "peak"),
    "page": (["x:page_flip", "paper"], "attack"), "static": (["x:radio_static", "vhs"], "attack"),
    "type": (["x:typing"], "attack"), "shutter": (["x:shutter"], "attack"), "wind": (["x:wind", "whoosh_deep"], "attack"),
    "beep": (["x:scan", "data"], "attack"), "burn": (["smoke", "x:light_flare"], "peak"),
}


BEDS = {"room", "tail", "bed", "drone", "wind", "neon_on", "film", "vhs", "data", "static", "swell"}


# ── kit ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _read_wav(path: Path) -> np.ndarray:
    """Any audio file → float32 stereo at SR (ffmpeg decodes; wav/mp3/flac)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True, timeout=120)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError(f"decode {path.name}: {r.stderr[:200]!r}")
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def _marks(x: np.ndarray) -> dict:
    """onset (first sound), peak (loudest 30 ms) and length (to -50 dB under the peak), in seconds."""
    m = np.abs(x).max(axis=1)
    win = int(SR * 0.03)
    if len(m) < win * 2:
        return {"onset": 0.0, "peak": 0.0, "len": len(m) / SR}
    e = np.sqrt(np.convolve(m ** 2, np.ones(win) / win, mode="same") + 1e-12)
    pk = int(np.argmax(e))
    thr_on, thr_end = e[pk] * 10 ** (-30 / 20), e[pk] * 10 ** (-50 / 20)
    on = int(np.argmax(e > thr_on))
    after = np.where(e[pk:] > thr_end)[0]
    end = pk + (int(after[-1]) if len(after) else 0)
    return {"onset": round(on / SR, 4), "peak": round(pk / SR, 4), "len": round(end / SR, 4)}


def fetch_kit(log=print, per_cue: int = 2, only=None) -> dict:
    import epidemic
    KIT_DIR.mkdir(parents=True, exist_ok=True)
    idx_p = KIT_DIR / "index.json"
    idx = json.loads(idx_p.read_text(encoding="utf-8")) if idx_p.exists() else {}
    seen = {}
    for cue, items in idx.items():
        for it in items:
            p = KIT_DIR / it["file"]
            if p.exists():
                seen[hashlib.md5(p.read_bytes()).hexdigest()] = it["file"]
    for cue, (term, mn, mx) in KIT.items():
        if only and cue not in only:
            continue
        have = [it for it in idx.get(cue, []) if (KIT_DIR / it["file"]).exists()]
        if len(have) >= per_cue:
            continue
        try:
            res = epidemic.search_sfx(term, n=12, min_ms=mn, max_ms=mx)       # one call at a time — never in parallel
        except Exception as e:                                               # noqa: BLE001
            log(f"  kit {cue}: search failed ({str(e)[:120]})")
            continue
        got = list(have)
        for r in res:
            if len(got) >= per_cue:
                break
            if any(g.get("id") == r["id"] for g in got):
                continue
            dest = KIT_DIR / f"{cue}_{len(got) + 1}.wav"
            try:
                epidemic.download_sfx(r["id"], dest)
                x = _read_wav(dest)
            except Exception as e:                                           # noqa: BLE001
                log(f"  kit {cue}: download failed ({str(e)[:120]})")
                dest.unlink(missing_ok=True)
                continue
            md5 = hashlib.md5(dest.read_bytes()).hexdigest()
            dur = len(x) / SR
            if md5 in seen or (r.get("ms") and abs(dur * 1000 - r["ms"]) > max(250, r["ms"] * 0.08)):
                log(f"  kit {cue}: {dest.name} rejected (duplicate or wrong length {dur:.2f}s vs {r.get('ms')} ms)")
                dest.unlink(missing_ok=True)
                continue
            seen[md5] = dest.name
            it = {"file": dest.name, "id": r["id"], "title": r.get("title"), "ms": r.get("ms")}
            it.update(_marks(x))
            got.append(it)
            log(f"  kit {cue}: {dest.name} ← {str(r.get('title'))[:70]} ({dur:.2f}s)")
        idx[cue] = got
        idx_p.write_text(json.dumps(idx, indent=1), encoding="utf-8")
    return idx


def _kit_index() -> dict:
    out = {}
    for d, prefix in ((KIT_DIR, ""), (XEDIT_KIT, "x:")):
        p = d / "index.json"
        try:
            idx = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(idx, dict):
            continue
        for cue, items in idx.items():
            files = [(d / it["file"], it) for it in items if isinstance(it, dict) and (d / it.get("file", "")).exists()]
            if files:
                out[prefix + cue] = files
    return out


# ── synthesised stand-ins (no kit / no key): (stereo, onset, peak) ───────────────────────────────────────────────────
def _noise(n, seed):
    return np.random.default_rng(seed).standard_normal(n).astype(np.float32)


def _bp(x, lo, hi):
    """One-pole band-limit (cheap): high-pass at lo, low-pass at hi (Hz, may be arrays)."""
    y = np.empty_like(x)
    a_hp = np.exp(-2 * np.pi * np.asarray(lo, np.float32) / SR) * np.ones_like(x)
    a_lp = np.exp(-2 * np.pi * np.asarray(hi, np.float32) / SR) * np.ones_like(x)
    hp_prev_x = hp_prev_y = lp = 0.0
    for i in range(len(x)):                       # numpy loop is slow for long sounds: used only for short synths
        hp = a_hp[i] * (hp_prev_y + x[i] - hp_prev_x)
        hp_prev_x, hp_prev_y = x[i], hp
        lp = a_lp[i] * lp + (1 - a_lp[i]) * hp
        y[i] = lp
    return y


def _fft_filter(x, f_lo, f_hi):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    m = ((f >= f_lo) & (f <= f_hi)).astype(np.float32)
    m = np.convolve(m, np.ones(31) / 31, mode="same")
    return np.fft.irfft(X * m, n=len(x)).astype(np.float32)


def _st(x, width=0.15, seed=1):
    d = int(SR * 0.004 * width / 0.15)
    l = x
    r = np.concatenate([np.zeros(d, np.float32), x[:-d]]) if d else x
    return np.stack([l, r], axis=1)


def _env(n, a, d, shape=2.0):
    t = np.arange(n) / SR
    e = np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) / max(d, 1e-4))
    return (e ** (shape / 2)).astype(np.float32)


def synth(kind: str, dur: float = 1.0, seed: int = 1):
    n = int(SR * max(0.05, dur))
    t = np.arange(n) / SR
    if kind in ("whoosh_fast", "whoosh_deep", "smoke", "wind", "flare"):
        L = 1.2 if kind == "whoosh_fast" else 2.0
        n = int(SR * L); t = np.arange(n) / SR
        pk = L * 0.55
        env = np.exp(-((t - pk) / (L * 0.22)) ** 2).astype(np.float32)
        x = _noise(n, seed)
        lo, hi = (300, 6000) if kind == "whoosh_fast" else (60, 1800)
        y = _fft_filter(x, lo, hi) * env
        return _st(y * 0.6), 0.0, pk
    if kind in ("riser_to", "reverse", "swell"):
        L = max(0.6, dur)
        n = int(SR * L); t = np.arange(n) / SR
        k = t / L
        f = 200 + 1800 * k ** 2
        ph = 2 * np.pi * np.cumsum(f) / SR
        y = (np.sin(ph) * 0.15 + _fft_filter(_noise(n, seed), 800, 9000) * 0.35) * (k ** 2.2)
        return _st(y.astype(np.float32)), 0.0, L
    if kind in ("impact", "boom", "sub", "stamp"):
        L = 3.0 if kind != "stamp" else 0.6
        n = int(SR * L); t = np.arange(n) / SR
        f = 55 + 70 * np.exp(-t / 0.05)
        body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / (0.9 if kind != "stamp" else 0.12))
        crack = _fft_filter(_noise(n, seed), 1500, 9000) * np.exp(-t / 0.03) * 0.5
        y = (body * 0.9 + crack).astype(np.float32)
        return _st(y), 0.0, 0.01
    if kind in ("shimmer", "glint"):
        L = 1.6
        n = int(SR * L); t = np.arange(n) / SR
        rng = np.random.default_rng(seed)
        y = np.zeros(n, np.float32)
        for k in range(14):
            f0 = rng.uniform(2500, 7500)
            t0 = rng.uniform(0, 0.6)
            y += (np.sin(2 * np.pi * f0 * t) * np.exp(-np.maximum(0, t - t0) / 0.25) * (t > t0)).astype(np.float32) * 0.06
        return _st(y), 0.0, 0.1
    if kind in ("neon_on", "bed", "room", "tail", "drone"):
        L = max(0.5, dur)
        n = int(SR * L); t = np.arange(n) / SR
        if kind == "neon_on":
            base = sum(np.sign(np.sin(2 * np.pi * 100 * h * t)) / h for h in (1, 2, 3)) * 0.05
            y = _fft_filter(base.astype(np.float32), 90, 3000)
            y *= (1 + 0.3 * np.sin(2 * np.pi * 7 * t))
        else:
            y = sum(np.sin(2 * np.pi * f * t + i) for i, f in enumerate((41.2, 41.7, 61.7, 82.4))) * 0.05
            y = y.astype(np.float32) + _fft_filter(_noise(n, seed), 80, 900) * 0.03
        fade = np.minimum(1, np.minimum(t / 0.4, (L - t) / 0.6)).astype(np.float32)
        return _st((y * fade).astype(np.float32)), 0.0, 0.4
    if kind in ("zap", "glitch", "data", "static", "vhs"):
        L = 0.35 if kind == "zap" else 0.6
        n = int(SR * L); t = np.arange(n) / SR
        rng = np.random.default_rng(seed)
        x = _noise(n, seed)
        gate = (rng.random(int(L * 60)) > 0.45).repeat(int(SR / 60) + 1)[:n].astype(np.float32)
        y = _fft_filter(x, 1200, 10000) * gate * np.exp(-t / (L * 0.5)) * 0.5
        if kind in ("glitch", "data"):
            y = np.round(y * 8) / 8
        return _st(y.astype(np.float32)), 0.0, 0.01
    if kind in ("ink", "paper", "page", "film", "type", "shutter"):
        L = 0.8
        n = int(SR * L); t = np.arange(n) / SR
        y = _fft_filter(_noise(n, seed), 400, 7000) * np.exp(-t / 0.12) * 0.4
        return _st(y.astype(np.float32)), 0.0, 0.02
    n = int(SR * 0.5)
    return np.zeros((n, 2), np.float32), 0.0, 0.0


# ── mix ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _pick(kind: str, kit: dict, k: int):
    cues, align = KINDS.get(kind, ([kind], "attack"))
    for c in cues:
        files = kit.get(c)
        if files:
            path, it = files[k % len(files)]
            return path, it, align
    return None, None, align


def mix(cues: list, dur: float, out_wav, seed: int = 1, log=print, kit: dict = None) -> dict:
    kit = _kit_index() if kit is None else kit
    n = int(SR * (dur + 0.05))
    bus = np.zeros((n, 2), np.float32)
    used = []
    counts = {}
    for c in sorted(cues, key=lambda c: c["t"]):
        kind = c["kind"]
        k = counts.get(kind, 0) + seed
        counts[kind] = counts.get(kind, 0) + 1
        path, it, align = _pick(kind, kit, k)
        cdur = float(c.get("dur") or 0)
        if path is not None:
            try:
                x = _read_wav(path)
                on, pk = float(it.get("onset", 0)), float(it.get("peak", 0))
                ln = float(it.get("len") or len(x) / SR)
                src = path.name
            except Exception:                                    # noqa: BLE001
                path = None
        if path is None:
            x, on, pk = synth(kind, cdur or 1.0, seed=k + 3)
            mk = _marks(x)                                  # measured like a recording: the loudest 30 ms is the peak
            on, pk = (mk["onset"], mk["peak"]) if kind not in ("riser_to", "reverse", "swell") else (on, pk)
            ln = len(x) / SR
            src = "synth"
        # alignment: where in the file lands on the cue time
        if align == "peak":
            anchor = pk
        elif align == "end":
            anchor = pk if pk > 0.3 else ln
            if cdur and anchor > cdur:                          # a riser longer than the build: start inside it
                cut = int((anchor - cdur) * SR)
                x = x[cut:]
                anchor = cdur
                fi = min(len(x), int(0.08 * SR))
                x[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
        else:
            anchor = on
        if cdur and align != "end" and kind in ("room", "tail", "bed", "neon_on", "drone", "film", "vhs", "static"):
            m = int((cdur + anchor) * SR)
            if len(x) < m and len(x) > SR:                      # loop a bed shorter than its span (crossfaded)
                reps = []
                while sum(len(r) for r in reps) < m:
                    reps.append(x)
                x = np.concatenate(reps)
            x = x[:m]
            fo = min(len(x), int(0.35 * SR))
            x[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
        g = 10 ** (float(c.get("gain", -10)) / 20)
        # level every recording by its loudest 150 ms (RMS) before its gain: kits differ by 20 dB, and a drone and a
        # hit with the same PEAK do not sound equally loud
        m = (x ** 2).mean(axis=1)
        if kind in BEDS:                                   # a bed sits UNDER the hits: level it by its average
            loud = float(np.sqrt(m.mean())) * 1.6
        else:
            w = max(1, int(0.15 * SR))
            loud = float(np.sqrt(np.convolve(m, np.ones(w) / w, mode="valid").max())) if len(m) > w else float(np.sqrt(m.mean()))
        x = x / max(loud, 1e-5) * g * 0.25
        start = int((c["t"] - anchor) * SR)
        a, b = max(0, start), min(n, start + len(x))
        if b > a:
            bus[a:b] += x[a - start:b - start]
        used.append({"t": c["t"], "kind": kind, "src": src, "align": align})
    # gentle bus: DC/sub clean-up, soft clip, then loudness by ffmpeg
    bus -= bus.mean(axis=0)
    peak = float(np.abs(bus).max()) or 1.0
    bus = np.tanh(bus / peak * 1.4) / np.tanh(1.4) * 0.89
    out_wav = Path(out_wav)
    raw = out_wav.with_suffix(".raw.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(bus, -1, 1) * 32767).astype("<i2").tobytes())
    # master: measured loudness → one linear gain to -14 LUFS → a fast limiter at -1.5 dBFS (a dynamic loudnorm pumps
    # a short sting and moves its hit)
    gain = 0.0
    m = subprocess.run(["ffmpeg", "-v", "info", "-i", str(raw), "-af", "highpass=f=28,ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=120)
    lines = [ln for ln in (m.stderr or "").splitlines() if ln.strip().startswith("I:")]
    if lines:
        try:
            gain = max(-20.0, min(20.0, -14.0 - float(lines[-1].split()[1])))
        except (ValueError, IndexError):
            gain = 0.0
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af",
                        f"highpass=f=28,volume={gain:.2f}dB,alimiter=limit=0.84:attack=2:release=60:level=false",
                        "-ar", str(SR), str(out_wav)], capture_output=True, timeout=120)
    if r.returncode != 0:
        raw.replace(out_wav)
    else:
        raw.unlink(missing_ok=True)
    return {"cues": used, "kit_files": sum(1 for u in used if u["src"] != "synth")}


def mux(video: Path, audio: Path, out: Path) -> Path:
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", str(out)],
                       capture_output=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"mux failed: {r.stderr[:300]!r}")
    return out


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["fetch"]:
        import os
        sys.path.insert(0, str(FRONTIER))
        os.chdir(FRONTIER)
        print(json.dumps({k: len(v) for k, v in fetch_kit().items()}))
