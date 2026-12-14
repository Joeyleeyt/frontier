#!/usr/bin/env python3
"""tests/test_kie_credit_no_retry.py — kie.ai's empty wallet is not a blip (make_video._kie_image_gen,
_kie_still_with_url, _kie_video_gen): 10-21 an XEDIT top-up slept 300 s over 22 'Credits insufficient' answers, each
tried four times. A credit answer stops at once; a transient failure is still tried again.

    python3 tests/test_kie_credit_no_retry.py
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import make_video as mv  # noqa: E402

CREDIT = "kie createTask error: {'code': 402, 'msg': 'Credits insufficient : Your credits are not enough'}"
BLIP = "kie createTask error: {'code': 500, 'msg': 'internal error'}"


class TestKieCredit(unittest.TestCase):
    def setUp(self):
        self.sleeps, self.creates = [], []
        self._saved = (mv.time.sleep, mv._kie_poll, mv._download, mv._kie_create, mv._kie_video_create)
        mv.time.sleep = self.sleeps.append
        mv._kie_poll = lambda task, timeout_s=None: "https://example.invalid/x.jpg"
        mv._download = lambda url, dest: None

    def tearDown(self):
        mv.time.sleep, mv._kie_poll, mv._download, mv._kie_create, mv._kie_video_create = self._saved

    def _create(self, msg):
        def fn(*a, **k):
            self.creates.append(1)
            raise RuntimeError(msg)
        return fn

    def test_credit_answer_stops_at_once(self):
        with self.assertRaises(RuntimeError) as cm:
            mv._kie_image_gen(self._create(CREDIT), "a plate", Path("x.jpg"), label="xedit plate")
        self.assertIn("out of credits", str(cm.exception))
        self.assertEqual((len(self.creates), self.sleeps), (1, []))

    def test_still_and_video_stop_too(self):
        mv._kie_create = self._create(CREDIT)
        with self.assertRaises(RuntimeError):
            mv._kie_still_with_url("a still", Path("x.jpg"), "still")
        mv._kie_video_create = self._create("kie video createTask error: {'code': 402, 'msg': 'Credits insufficient'}")
        with self.assertRaises(RuntimeError):
            mv._kie_video_gen("https://example.invalid/a.jpg", "move", Path("x.mp4"), "clip")
        self.assertEqual((len(self.creates), self.sleeps), (2, []))

    def test_a_blip_is_tried_again(self):
        with self.assertRaises(RuntimeError) as cm:
            mv._kie_image_gen(self._create(BLIP), "a plate", Path("x.jpg"), label="xedit plate", retries=3)
        self.assertIn("after 3 attempts", str(cm.exception))
        self.assertEqual((len(self.creates), self.sleeps), (3, [12, 24]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
