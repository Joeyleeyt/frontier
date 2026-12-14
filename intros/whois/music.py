"""intros/whois/music.py — the dark beat under the WHO IS intro, cut so its drop lands at 0.22 s (the reference's first hit).

Order: a track the user put in assets/music/whois/ (Frontier never ships music) → an Epidemic search when the account
key is set (one call at a time — parallel calls swap answers) → no music. The drop = the first strong onset in BOTH
the sub band and the hats after the intro of the track; the bed starts 0.22 s before it.
Cached in ~/.frontier/whois_music/ (the track and its drop time), so the next intro costs nothing.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parents[1]
CACHE = Path.home() / ".frontier" / "whois_music"
TERMS = ["dark trap documentary beat sub bass", "mysterious dark hip hop beat"]
LEAD = 0.22


def _mono(path: Path, sr: int = 22050) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def drop_time(path: Path, after: float = 4.0, before: float = 40.0) -> float:
    """The first beat drop: a jump in the sub band (30-150 Hz) together with the hats (5-10 kHz)."""
    from scipy.signal import butter, sosfilt
    sr = 22050
    x = _mono(path, sr)
    hop = int(0.02 * sr)
    def env(lo, hi):
        y = sosfilt(butter(4, [lo, hi], btype="band", fs=sr, output="sos"), x)
        n = len(y) // hop
        return 20 * np.log10(np.sqrt((y[: n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-6)
    lo, hi = env(30, 150), env(5000, 10000)
    a, b = int(after / 0.02), min(len(lo) - 1, int(before / 0.02))
    for i in range(max(1, a), b):
        if lo[i] - lo[i - 1] > 6 and lo[i] > lo.max() - 18 and hi[i] - hi[max(0, i - 3)] > 6:
            return round(i * 0.02, 2)
    # no clear drop: the loudest second's start
    return round(float(np.argmax(lo[a:b])) * 0.02 + after, 2)


def pick(log=print) -> dict:
    """{"file", "start"} or {} (no music)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    idx = CACHE / "index.json"
    if idx.exists():
        try:
            d = json.loads(idx.read_text())
            if Path(d["file"]).exists():
                return d
        except (ValueError, KeyError):
            pass
    own = sorted((FRONTIER / "assets" / "music" / "whois").glob("*.mp3")) if (FRONTIER / "assets/music/whois").is_dir() else []
    track = own[0] if own else None
    if track is None:
        try:
            import sys
            sys.path.insert(0, str(FRONTIER))
            from dotenv import load_dotenv
            load_dotenv(FRONTIER / ".env")
            if os.environ.get("EPIDEMIC_API_KEY"):
                import epidemic
                for term in TERMS:
                    rs = epidemic.search_music(term, n=6)
                    rs = [r for r in rs if "vocal presence" not in " ".join(r.get("tags") or []).lower()] or rs
                    if rs:
                        r = rs[0]
                        track = epidemic.download_music(r["id"], CACHE / f"{r['id']}.mp3")
                        log(f"  whois music: Epidemic '{r.get('title')}' ({', '.join(r.get('artists') or [])})")
                        break
        except Exception as e:                                # noqa: BLE001 - an intro without music is still an intro
            log(f"  whois music: Epidemic failed — {str(e)[:100]}")
    if track is None:
        return {}
    d = drop_time(Path(track))
    out = {"file": str(track), "start": max(0.0, round(d - LEAD, 2)), "drop": d}
    idx.write_text(json.dumps(out, indent=1))
    return out
