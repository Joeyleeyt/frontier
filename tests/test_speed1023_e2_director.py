#!/usr/bin/env python3
"""tests/test_speed1023_e2_director.py — speed 10-23 on the Mac mini: XEDIT's director asked its six parts three at a
time on Claude Code (6 places, 3 kept for the footage step) even once the footage step was over — q7 16:29-16:46 and
the fix2 bench 18:59-19:27, two waves of 400-680-s calls. Offline.

    /usr/bin/python3 -m unittest tests.test_speed1023_e2_director -v

  XEDIT_DIRECTOR_PAR_FREE  once youtube/supply.json exists (the footage step's last write) the parts go in one wave, up
                           to 6 and never more than the lane's places; before it (or =0) as before
"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xedit import director as D  # noqa: E402

ENV = ("XEDIT_DIRECTOR_PAR", "XEDIT_DIRECTOR_PAR_FREE")


class Lane:
    CLAUDE_PROVIDER = "claudecode"

    def __init__(self, n):
        self.n = n

    def _claude_lane(self, provider):
        return "cli" if provider == "claudecode" else "anthropic"

    def _claude_slot_count(self, lane):
        return self.n


class OneWave(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        self.job = Path(tempfile.mkdtemp(prefix="e2_dir_"))

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.job, ignore_errors=True)

    def _footage_done(self):
        (self.job / "youtube").mkdir(exist_ok=True)
        (self.job / "youtube" / "supply.json").write_text("{}", encoding="utf-8")

    def test_while_the_footage_runs_as_before(self):
        self.assertEqual([D._par(Lane(n), self.job) for n in (3, 6, 8, 16)], [3, 3, 5, 6])
        self.assertEqual([D._par(Lane(n)) for n in (3, 6, 8, 16)], [3, 3, 5, 6])      # no job: as before
        self.assertFalse(D._footage_in(self.job))
        self.assertFalse(D._footage_in(None))

    def test_footage_in_one_wave(self):
        self._footage_done()
        self.assertTrue(D._footage_in(self.job))
        self.assertTrue(D._footage_in(str(self.job)))
        self.assertEqual([D._par(Lane(n), self.job) for n in (3, 4, 6, 8, 16)], [3, 4, 6, 6, 6])
        self.assertEqual(D._par(object(), self.job), 6)                                 # no door known: as before

    def test_switches(self):
        self._footage_done()
        os.environ["XEDIT_DIRECTOR_PAR_FREE"] = "0"
        self.assertEqual(D._par(Lane(6), self.job), 3)
        os.environ.pop("XEDIT_DIRECTOR_PAR_FREE")
        os.environ["XEDIT_DIRECTOR_PAR"] = "2"                                          # a hand-set number wins
        self.assertEqual(D._par(Lane(6), self.job), 2)
        os.environ["XEDIT_DIRECTOR_PAR"] = "0"
        self.assertEqual(D._par(Lane(6), self.job), 0)

    def test_direct_and_critic_pass_the_job(self):
        src = (ROOT / "xedit" / "director.py").read_text(encoding="utf-8")
        self.assertIn("    par = _par(engine, job)\n", src)
        self.assertIn("max(_par(engine, job), 1) * 2", src)


if __name__ == "__main__":
    unittest.main()
