#!/usr/bin/env python3
"""tests/test_join_speed.py — the segment join never waits for nothing (2026-10-21).

    /usr/bin/python3 -m unittest tests/test_join_speed.py        (from the Frontier folder)

A 144-segment join took 27.5 s: 12 s of it slept on a concat-list probe that can never give a length (ffmpeg 8 says
"N/A"), 14 s were 2 x 144 ffprobes one by one. Now: no sleep on "N/A", the probes 8 at a time (4.3 s).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="join_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_RENDER_REGISTRY", str(_SCRATCH / "renders"))
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402


def tearDownModule():
    shutil.rmtree(_SCRATCH, ignore_errors=True)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg")
class JoinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.segs = []
        for i in range(12):
            p = _SCRATCH / f"seg_{i:03d}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            f"testsrc2=s=320x180:r=30:d={0.5 + (i % 3) * 0.5}", "-c:v", "libx264", "-preset",
                            "ultrafast", "-pix_fmt", "yuv420p", str(p)], check=True)
            cls.segs.append(p)
        cls.want = sum(0.5 + (i % 3) * 0.5 for i in range(12))

    def test_a_concat_list_probe_never_sleeps(self):
        lst = _SCRATCH / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in self.segs), encoding="utf-8")
        with mock.patch.object(mv.time, "sleep", side_effect=AssertionError("slept")):
            got = mv._concat_seconds(lst, is_list=True)
        self.assertGreaterEqual(got, 0.0)                     # "N/A" -> 0.0 at once (or a length, never a wait)

    def test_a_missing_file_still_gets_its_retries(self):
        slept = []
        with mock.patch.object(mv.time, "sleep", lambda s: slept.append(s)):
            self.assertEqual(mv._concat_seconds(_SCRATCH / "nope.mp4"), 0.0)
        self.assertEqual(slept, [2, 4, 6])                    # a read that fails may pass on the next try

    def test_lengths_side_by_side_add_up(self):
        t0 = time.time()
        got = mv._segments_seconds(self.segs)
        self.assertAlmostEqual(got, self.want, delta=0.1)
        self.assertEqual(got, sum(mv._segment_seconds(p) for p in self.segs))
        self.assertLess(time.time() - t0, 10)

    def test_the_join_is_whole(self):
        out = _SCRATCH / "_visual.mp4"
        with mock.patch.object(mv, "log", lambda m: None):
            mv._concat_segments(list(self.segs), out)
        self.assertAlmostEqual(mv._video_dur(out), self.want, delta=0.2)

    def test_uniform_segments_fixes_only_a_full_range_one(self):
        odd = _SCRATCH / "odd.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=0.5",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuvj420p", str(odd)], check=True)
        before = [p.stat().st_mtime_ns for p in self.segs]
        with mock.patch.object(mv, "log", lambda m: None):
            mv._uniform_segments(self.segs + [odd])
        self.assertEqual([p.stat().st_mtime_ns for p in self.segs], before)          # untouched
        pix = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=pix_fmt",
                              "-of", "csv=p=0", str(odd)], capture_output=True, text=True).stdout.strip()
        self.assertEqual(pix, "yuv420p")


if __name__ == "__main__":
    unittest.main()
