#!/usr/bin/env python3
"""hear.py <clip.mp4|mp3> [<from> <to>] [--words] [--large]   what is said, with its seconds (this machine, no key)."""
import glob, os, subprocess, sys, tempfile
from faster_whisper import WhisperModel
A = [a for a in sys.argv[1:] if not a.startswith("--")]
if not A:
    sys.exit(__doc__)
R = os.environ["MYSTERY"]; a, b = (float(A[1]), float(A[2])) if len(A) > 2 else (0.0, 0.0)
w = tempfile.mktemp(suffix=".wav")
subprocess.run(["ffmpeg", "-v", "error", "-y"] + (["-ss", str(a), "-to", str(b)] if b else []) + ["-i", A[0], "-vn", "-ac", "1", "-ar", "16000", w], check=True)
big = glob.glob(R + "/hf/models--Systran--faster-whisper-large-v3/snapshots/*"); small = glob.glob(R + "/hf2/models--Systran--faster-whisper-small.en/snapshots/*")
m = WhisperModel((big if "--large" in sys.argv else small)[0], device="cpu", compute_type="int8", cpu_threads=6)
S, _ = m.transcribe(w, language="en", vad_filter=not b, word_timestamps="--words" in sys.argv)
for s in S:
    if "--words" in sys.argv:
        print(" ".join("%s@%.2f-%.2f" % (x.word.strip(), x.start + a, x.end + a) for x in s.words), flush=True)
    else:
        print("%.1f-%.1f %s" % (s.start + a, s.end + a, s.text.strip()), flush=True)
os.unlink(w)
