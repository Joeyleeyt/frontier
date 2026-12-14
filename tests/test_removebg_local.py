#!/usr/bin/env python3
"""tests/test_removebg_local.py — the background remover's last resort on a Mac (removebg.py + xedit/tools/subjectcut):
10-21 WaveSpeed and kie.ai were both out of credit and an XEDIT film lost every cut-out composition.

  order     WaveSpeed / kie.ai first as before; this Mac's Vision only after both fail (PHOTOFX_REMOVER=local: first);
            an account that answered 'no credits' is skipped for REMOVEBG_EMPTY_S while Vision can cut
  off a Mac the services' own error is raised, never a "no local remover" one
  smoke     (macOS with the helper) a drawn subject on a speckled ground comes out cut: opaque centre, clear corner

    python3 tests/test_removebg_local.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import removebg  # noqa: E402
import wavespeed  # noqa: E402


class TestOrder(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dest = Path(self.td.name) / "cut.png"
        self.calls, self.logs = [], []
        self._saved = (wavespeed.has_budget, wavespeed.run, wavespeed.upload, removebg.kie_remove,
                       removebg.local_ok, removebg.local_remove, dict(os.environ))
        removebg._EMPTY.clear()
        os.environ.update(WAVESPEED_API_KEY="test", KIE_API_KEY="test")
        os.environ.pop("PHOTOFX_REMOVER", None)
        wavespeed.has_budget = lambda *a, **k: True
        wavespeed.upload = lambda *a, **k: "https://example.invalid/up.jpg"

        def ws_run(*a, **k):
            self.calls.append("wavespeed")
            raise RuntimeError("HTTP 400 Insufficient credits")

        def kie(*a, **k):
            self.calls.append("kie")
            raise RuntimeError("kie remover did not start: {'code': 402, 'msg': 'Credits insufficient'}")

        def local(src, dest, timeout_s=120):
            self.calls.append("local")
            Path(dest).write_bytes(b"\x89PNG" + b"0" * 600)
            return Path(dest)

        wavespeed.run, removebg.kie_remove, removebg.local_remove = ws_run, kie, local
        removebg.local_ok = lambda: True

    def tearDown(self):
        (wavespeed.has_budget, wavespeed.run, wavespeed.upload, removebg.kie_remove, removebg.local_ok,
         removebg.local_remove, env) = self._saved
        os.environ.clear()
        os.environ.update(env)
        removebg._EMPTY.clear()
        self.td.cleanup()

    def test_vision_after_both_services(self):
        out = removebg.remove(Path("in.jpg"), self.dest, log=self.logs.append, label="cutout of x")
        self.assertEqual(out, self.dest)
        self.assertEqual(self.calls, ["wavespeed", "kie", "local"])
        self.assertTrue(any("cut on this Mac" in m for m in self.logs), self.logs)

    def test_empty_accounts_are_skipped_next_time(self):
        """After a 'no credits' answer the next cut-out goes straight to Vision (~25 s a cut-out saved)."""
        removebg.remove(Path("a.jpg"), self.dest, log=self.logs.append)
        self.calls.clear()
        removebg.remove(Path("b.jpg"), self.dest, log=self.logs.append)
        self.assertEqual(self.calls, ["local"])
        removebg.local_ok = lambda: False                       # no Vision here: the services are tried again
        with self.assertRaises(RuntimeError):
            removebg.remove(Path("c.jpg"), self.dest, log=self.logs.append)
        self.assertEqual(self.calls, ["local", "wavespeed", "kie"])

    def test_local_first_when_asked(self):
        os.environ["PHOTOFX_REMOVER"] = "local"
        removebg.remove(Path("in.jpg"), self.dest, log=self.logs.append)
        self.assertEqual(self.calls, ["local"])

    def test_off_a_mac_the_service_error_stands(self):
        removebg.local_ok = lambda: False
        with self.assertRaises(RuntimeError) as cm:
            removebg.remove(Path("in.jpg"), self.dest, log=self.logs.append)
        self.assertIn("402", str(cm.exception))
        self.assertEqual(self.calls, ["wavespeed", "kie"])


@unittest.skipUnless(removebg.local_ok(), "macOS with xedit/tools/subjectcut only")
class TestVisionSmoke(unittest.TestCase):
    def test_drawn_subject_is_cut(self):
        import numpy as np
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as td:
            src, dest = Path(td) / "in.jpg", Path(td) / "out.png"
            im = Image.new("RGB", (800, 600), (225, 222, 215))
            d = ImageDraw.Draw(im)
            for i in range(400):                                # a speckled ground, not a flat one
                x, y = (i * 137) % 800, (i * 89) % 600
                d.ellipse([x, y, x + 6, y + 6], fill=(205, 203, 196))
            d.ellipse([250, 120, 550, 420], fill=(180, 40, 40))
            d.rectangle([370, 420, 430, 560], fill=(90, 60, 40))
            im.save(src, quality=92)
            removebg.local_remove(src, dest)
            a = np.asarray(Image.open(dest).getchannel("A"))
            self.assertEqual(a.shape, (600, 800))
            self.assertGreater(a[270, 400], 200)                # the ball
            self.assertLess(a[10, 10], 30)                      # the ground


if __name__ == "__main__":
    unittest.main(verbosity=2)
