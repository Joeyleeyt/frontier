#!/usr/bin/env python3
"""linux/test_render.py — a 10-second test video through Frontier's own code, without any paid service.

    python linux/test_render.py [--out DIR]          (on a server: sudo frontier test-render)

  1. a 10 s 1920x1080 motion graphic: motion.render_scenes, Playwright's Chromium frame by frame, then ffmpeg
  2. the voice: Frontier's own 2-second test recording (assets/tests/voice_check.mp3)
  3. subtitles from it with faster-whisper (base, CPU int8 — the model Frontier uses)
  4. ffmpeg burns them in with the bundled Inter ExtraBold (fontsdir, as make_video does), H.264 + AAC
  5. ffprobe checks the result: 1920x1080, 10 s, sound

The video stays as <out>/frontier_test.mp4 (default ~/frontier-test) so you can watch it. Exit 0 = all good.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
VOICE = HERE / "assets" / "tests" / "voice_check.mp3"
FONTS = HERE / "assets" / "fonts"


def run(cmd: list, cwd=None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL)


def step(name: str, fn) -> bool:
    t = time.time()
    try:
        info = fn() or ""
        print(f"  ok    {name} ({time.time() - t:.1f} s) {info}", flush=True)
        return True
    except Exception as e:                                       # noqa: BLE001
        print(f"  FAIL  {name}: {str(e)[-600:]}", flush=True)
        return False


def main(argv: list) -> int:
    out = Path(argv[argv.index("--out") + 1]).expanduser() if "--out" in argv else Path.home() / "frontier-test"
    work = out / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    motion_mp4, srt, final = work / "motion.mp4", work / "test.srt", out / "frontier_test.mp4"
    os.environ.setdefault("FRONTIER_NO_BROWSER", "1")
    print(f"  test video → {final}", flush=True)

    def motion_step():
        sys.path.insert(0, str(HERE))
        os.chdir(HERE)
        import make_video as mv                                  # noqa: E402 - Frontier's own engine
        import motion                                            # noqa: E402
        import styles                                            # noqa: E402
        styles.apply_to_engine(mv, motion)
        spec = {"template": "title", "title": "Frontier test render",
                "subtitle": "Linux · Příliš žluťoučký kůň · Zażółć gęślą jaźń · 🚀"}
        sc = motion.plan_scenes([spec], 10.0, style="documentary", seed=3)[0]
        sc["duration"] = 10.0
        motion.render_scenes([(sc, str(motion_mp4))], workdir=work / "frames", workers=1)
        if not motion_mp4.exists() or motion_mp4.stat().st_size < 10000:
            raise RuntimeError("motion.render_scenes made no video")
        return "(Frontier motion → Chromium → ffmpeg)"

    def whisper_step():
        from faster_whisper import WhisperModel
        model = WhisperModel(os.environ.get("WHISPER_MODEL", "base"), device="cpu", compute_type="int8")
        segs, _ = model.transcribe(str(VOICE), language="en")
        rows, text = [], []

        def ts(s: float) -> str:
            return "%02d:%02d:%02d,%03d" % (s // 3600, s % 3600 // 60, s % 60, (s - int(s)) * 1000)
        for i, s in enumerate(segs, 1):
            rows.append(f"{i}\n{ts(s.start + 1.0)} --> {ts(s.end + 1.0)}\n{s.text.strip()}\n")
            text.append(s.text.strip())
        if not rows:
            raise RuntimeError("whisper heard nothing")
        srt.write_text("\n".join(rows), encoding="utf-8")
        return f'"{" ".join(text)[:70]}"'

    def mux_step():
        shutil.copy(VOICE, work / "voice.mp3")
        r = run(["ffmpeg", "-y", "-v", "error", "-i", motion_mp4.name, "-i", "voice.mp3", "-filter_complex",
                 f"[0:v]subtitles=test.srt:fontsdir={FONTS}:force_style='FontName=Inter ExtraBold,FontSize=22,"
                 "Outline=2'[v];[1:a]adelay=1000|1000,apad[a]",
                 "-map", "[v]", "-map", "[a]", "-t", "10", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "final.mp4"], cwd=str(work))
        if r.returncode:
            raise RuntimeError(r.stderr)
        shutil.move(str(work / "final.mp4"), str(final))

    def probe_step():
        r = run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                 "-of", "json", str(final)])
        d = json.loads(r.stdout or "{}")
        v = [s for s in d.get("streams", []) if s.get("codec_type") == "video"]
        a = [s for s in d.get("streams", []) if s.get("codec_type") == "audio"]
        dur = float(d.get("format", {}).get("duration", 0))
        if not v or (v[0].get("width"), v[0].get("height")) != (1920, 1080) or not a or abs(dur - 10) > 0.6:
            raise RuntimeError(f"wrong result: {d}")
        return f"1920x1080, {dur:.1f} s, with sound, {final.stat().st_size / 1e6:.1f} MB"

    t0 = time.time()
    good = True
    for name, fn in [("1/4 motion graphic, 10 s", motion_step), ("2/4 subtitles (faster-whisper)", whisper_step),
                     ("3/4 mix + subtitles + H.264", mux_step), ("4/4 check (ffprobe)", probe_step)]:
        if not step(name, fn):
            good = False
            break
    shutil.rmtree(work, ignore_errors=True)
    print(f"  {'DONE' if good else 'FAILED'} in {time.time() - t0:.0f} s", flush=True)
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
