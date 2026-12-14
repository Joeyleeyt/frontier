"""intros/whois/mix.py — the WHO IS intro's sound: voice montage clips on their cue times, a dark bed that drops on the first
hit and ducks under the voices, SFX on the picture events, mastered to -14 LUFS; muxed onto the picture.

    python3 -m intros.whois.mix MIX.json
MIX: {"video": in.mp4, "out": out.mp4, "dur": 5.12,
      "music": {"file", "start": s, "db": -16, "duck_db": -6, "fade_in": 0.02, "fade_out": 0.25},
      "voice": [{"file", "at": s, "db": 0, "trim": [a, b]}], "sfx": [{"file", "at": s, "db": -18}], "lufs": -14}
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

SR = 48000


def load(path, trim=None):
    cmd = ["ffmpeg", "-v", "error"]
    if trim:
        cmd += ["-ss", f"{trim[0]:.3f}", "-t", f"{trim[1] - trim[0]:.3f}"]
    cmd += ["-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def db(x):
    return 10 ** (x / 20)


def place(bus, clip, at, gain=1.0):
    i = int(round(at * SR))
    if i < 0:
        clip, i = clip[-i:], 0
    n = min(len(clip), len(bus) - i)
    if n > 0:
        bus[i:i + n] += clip[:n] * gain


def envelope(x, attack=0.015, release=0.18):
    a = np.abs(x).max(1)
    out = np.zeros_like(a)
    ka, kr = np.exp(-1 / (attack * SR)), np.exp(-1 / (release * SR))
    v = 0.0
    for i in range(0, len(a), 32):                         # block-wise follower (fast enough for a few seconds)
        m = a[i:i + 32].max()
        v = ka * v + (1 - ka) * m if m > v else kr * v + (1 - kr) * m
        out[i:i + 32] = v
    return out


def main():
    run(json.loads(Path(sys.argv[1]).read_text()))


def run(cfg: dict) -> Path:
    dur = float(cfg["dur"])
    n = int(round(dur * SR))
    voice = np.zeros((n, 2), np.float32)
    for v in cfg.get("voice", []):
        place(voice, load(v["file"], v.get("trim")), float(v["at"]), db(v.get("db", 0)))
    sfx = np.zeros((n, 2), np.float32)
    for s in cfg.get("sfx", []):
        place(sfx, load(s["file"], s.get("trim")), float(s["at"]), db(s.get("db", -18)))
    music = np.zeros((n, 2), np.float32)
    m = cfg.get("music")
    if m:
        st = float(m.get("start", 0))
        clip = load(m["file"], (st, st + dur + 0.5))
        place(music, clip, 0.0, db(m.get("db", -16)))
        fi, fo = int(m.get("fade_in", 0.02) * SR), int(m.get("fade_out", 0.25) * SR)
        if fi:
            music[:fi] *= np.linspace(0, 1, fi)[:, None]
        if fo:
            music[-fo:] *= np.linspace(1, 0, fo)[:, None]
        # duck under the voices
        env = envelope(voice)
        thr = 0.02
        duck = 1 - (1 - db(m.get("duck_db", -6))) * np.clip(env / thr, 0, 1)
        music *= duck[:, None]
    mix = voice + music + sfx
    # master: loudness to target with ffmpeg loudnorm (2-pass), then a true-peak limiter
    tmp = Path(cfg["out"]).with_suffix(".premaster.wav")
    write_wav(tmp, mix)
    target = cfg.get("lufs", -14)
    meas = subprocess.run(["ffmpeg", "-v", "info", "-i", str(tmp), "-af", f"loudnorm=I={target}:TP=-1.0:LRA=11:print_format=json",
                           "-f", "null", "-"], capture_output=True, text=True).stderr
    js = json.loads(meas[meas.rfind("{"):meas.rfind("}") + 1])
    af = (f"loudnorm=I={target}:TP=-1.0:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
          f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true,"
          f"alimiter=limit=0.89:attack=2:release=40")
    wav = Path(cfg["out"]).with_suffix(".wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-af", af, "-ar", str(SR), "-c:a", "pcm_s16le", str(wav)], check=True)
    tmp.unlink(missing_ok=True)
    if cfg.get("video"):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", cfg["video"], "-i", str(wav), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-shortest", "-movflags", "+faststart", cfg["out"]], check=True)
    print("  whois mix:", Path(cfg["out"]).name, "| measured in:", js["input_i"], "LUFS")
    return Path(cfg["out"])


def write_wav(path, x):
    import wave
    y = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(y.tobytes())


if __name__ == "__main__":
    main()
