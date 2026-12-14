#!/usr/bin/env python3
"""tests/test_segment_fill.py — a slot whose picture is missing never ends the render (2026-10-21).

    /usr/bin/python3 -m unittest tests/test_segment_fill.py        (from the Frontier folder)

The editq A/B run of 10-21 (severni-korea-cz, "jak-kim-ong-un-odstranil...") and Vasil's farm pod (10-14) planned
['photo', '', False, 8.06] when the footage came up short; stage 4 then stopped on
"ValueError: PosixPath('.') has an empty name". Such a slot now holds the nearest slot's own picture (never black,
never text on black); only a plan with no picture at all gets the black slot it always had as a last resort.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="segfill_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_RENDER_REGISTRY", str(_SCRATCH / "renders"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402


def tearDownModule():
    shutil.rmtree(_SCRATCH, ignore_errors=True)


def _yavg(p) -> float:
    """The mean brightness of a segment's middle frame (16 = black)."""
    e = subprocess.run(["ffmpeg", "-v", "info", "-ss", "0.4", "-i", str(p), "-frames:v", "1", "-vf",
                        "signalstats,metadata=print:key=lavfi.signalstats.YAVG", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    m = re.search(r"YAVG=([\d.]+)", e)
    return float(m.group(1)) if m else 0.0


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg")
class FillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clip = _SCRATCH / "clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(cls.clip)], check=True)
        cls.still = _SCRATCH / "still.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=1:d=1",
                        "-frames:v", "1", str(cls.still)], check=True)

    def _pool(self, name, plan):
        job = _SCRATCH / name
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir()
        lines = []
        # the event writer's own signature (kind, job=None, **fields): cb3cd3f's kind= field raised TypeError live
        # (629d249) while a lambda *a, **k stand-in let it through
        self.events = mock.create_autospec(mv._speed_event)
        with mock.patch.object(mv, "log", lines.append), mock.patch.object(mv, "RENDER_WORKERS", 2), \
                mock.patch.object(mv, "_speed_event", self.events):
            segs = mv._render_astro_segments(plan, job, True)
        return segs, lines

    def test_the_editq_plan_shape_no_longer_crashes(self):
        segs, lines = self._pool("start", [["photo", "", False, 1.0], ["video", str(self.clip), False, 1.0]])
        self.assertEqual(len(segs), 2)
        self.assertTrue(all(Path(s).stat().st_size > 1000 for s in segs))
        self.assertGreater(_yavg(segs[0]), 40)                                  # a picture, not black
        self.assertTrue(any("segment 0: its picture is missing (none in the plan)" in l for l in lines), lines)
        fills = [c for c in self.events.call_args_list if c.args and c.args[0] == "segment_fill"]
        self.assertEqual(fills[0].kwargs.get("slot_kind"), "photo")

    def test_a_deleted_file_holds_the_shot_before(self):
        segs, lines = self._pool("middle", [["video", str(self.clip), False, 1.0],
                                            ["video", str(_SCRATCH / "gone.mp4"), False, 1.0],
                                            ["photo", str(self.still), False, 1.0]])
        self.assertGreater(_yavg(segs[1]), 40)
        self.assertTrue(any("segment 1: its picture is missing (gone.mp4)" in l for l in lines), lines)
        self.assertFalse(any("black" in l for l in lines), lines)

    def test_the_nearest_picture_is_taken(self):
        plan = [["video", str(self.clip), False, 1.0], ["motion", "", False, 1.0], ["photo", str(self.still), False, 1.0]]
        out = _SCRATCH / "fill.jpg"
        self.assertEqual(mv._fill_still(plan, 1, out), out)                     # the shot before, as a frame
        self.assertEqual(mv._fill_still([["photo", "", False, 1.0], ["photo", str(self.still), False, 1.0]], 0, out),
                         self.still)                                             # a photo itself
        self.assertIsNone(mv._fill_still([["photo", "", False, 1.0], ["card", "", False, 1.0]], 0, out))

    def test_no_picture_anywhere_is_the_old_black_slot_not_a_crash(self):
        segs, lines = self._pool("none", [["photo", "", False, 1.0]])
        self.assertTrue(Path(segs[0]).stat().st_size > 500)
        self.assertTrue(any("no picture in the plan to hold" in l for l in lines), lines)


if __name__ == "__main__":
    unittest.main()
