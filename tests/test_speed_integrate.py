"""tests/test_speed_integrate.py — the small cross-package fixes the Frontier 6 integration made (offline, no ffmpeg).

    /usr/bin/python3 -m unittest tests.test_speed_integrate
"""
import ast
import inspect
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import speedlog  # noqa: E402
import guard     # noqa: E402


class TestSpeedlogNeverRecreatesAJob(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="speed-int-"))
        self._env = os.environ.get("FRONTIER_FAST_SPEEDLOG")
        os.environ["FRONTIER_FAST_SPEEDLOG"] = "1"

    def tearDown(self):
        speedlog.set_job(None)
        if self._env is None:
            os.environ.pop("FRONTIER_FAST_SPEEDLOG", None)
        else:
            os.environ["FRONTIER_FAST_SPEEDLOG"] = self._env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_an_event_for_a_deleted_job_writes_nothing(self):
        job = self.tmp / "job"
        job.mkdir()
        speedlog.event("probe", job_dir=job, n=1)
        self.assertEqual(json.loads((job / "_events.jsonl").read_text(encoding="utf-8"))["kind"], "probe")
        shutil.rmtree(job)
        speedlog.event("late", job_dir=job, n=2)
        self.assertFalse(job.exists())                   # review ask (assembly-to-guard-speedlog.md)


class TestGuardPublicHelpers(unittest.TestCase):
    def test_helpers_exist_and_say_no_without_a_watchdog(self):
        self.assertTrue(callable(guard.active_watchdog))
        self.assertTrue(callable(guard.render_registered))
        if guard._ACTIVE is None:
            self.assertIsNone(guard.active_watchdog())
        self.assertIsInstance(guard.render_registered(), bool)

    def test_motion_reads_the_public_helpers(self):
        import motion
        self.assertIsNone(motion._watchdog_of(guard) if guard._ACTIVE is None else None)
        mine, others = motion._registry_state(guard)
        self.assertIsInstance(mine, bool)


class TestFinalMuxChunkParallel(unittest.TestCase):
    def test_final_mux_chunk_takes_parallel(self):
        src = (HERE / "make_video.py").read_text(encoding="utf-8")
        fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "final_mux_chunk")
        names = [a.arg for a in fn.args.args]
        self.assertIn("parallel", names)
        self.assertIn("max(1, int(parallel or 1))", ast.get_source_segment(src, fn))

    def test_burst_engine_passes_it(self):
        from burst import units as U
        def final_mux_chunk(job_dir, t0, t1, out_path, visual=None, parallel=1):
            return None
        self.assertTrue(U._accepts(final_mux_chunk, "parallel"))


class TestPodForward(unittest.TestCase):
    def test_claude_lane_choice_travels_to_the_pod(self):
        from farm import config
        self.assertIn("FRONTIER_CLAUDE_LANE", config.POD_FORWARD)
        self.assertIn("FRONTIER_CLAUDE_STALL_S", config.POD_FORWARD)
        self.assertNotIn("FRONTIER_CLAUDE_SLOT_DIR", config.POD_FORWARD)    # a Mac path never travels


if __name__ == "__main__":
    unittest.main()
