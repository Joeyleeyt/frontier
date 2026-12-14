"""R9 last pass (xedit/stills._no_repeat_pass) must end when the spare pictures repeat too (10-23: a repeat P was
swapped for a spare F that repeated something as well, F's swap offered P again and stage4.plan ran 50+ min on CPU).

    /usr/bin/python3 -m unittest tests.test_norepeat_loop -v
"""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from xedit import framegate as FG  # noqa: E402
from xedit import stills  # noqa: E402

HASH = {"a.jpg": 0x0, "x.jpg": 0xFFFF_FFFF_FFFF_FFFF, "p.jpg": 0x1, "f.jpg": 0x3, "g.jpg": 0xF0F0_F0F0_0000_0000}


class _IC:
    def __init__(self, pics):
        self.clips = []
        self.pics = pics


def _run(plan, pics, guard="1"):
    with tempfile.TemporaryDirectory() as td, \
            mock.patch.dict(os.environ, {"FRONTIER_NOREP_GUARD": guard}), \
            mock.patch.object(FG, "_dhash", lambda f, n=8: HASH[Path(str(f)).name]), \
            mock.patch.object(FG, "_root", lambda name: name), \
            mock.patch.object(stills, "_Intercuts", lambda job, plan: _IC(pics)), \
            mock.patch.object(stills, "_same", lambda a, b: False), \
            mock.patch.object(stills, "_ERA_OK", {p for _t, p in pics}):
        out, err = [], []

        def go():
            try:
                out.append(stills._no_repeat_pass(plan, Path(td), lambda *_a: None))
            except Exception as e:  # noqa: BLE001
                err.append(e)
        th = threading.Thread(target=go, daemon=True)
        th.start()
        th.join(10)
        return th.is_alive(), (out[0] if out else None), err


class NoRepeatLoopTest(unittest.TestCase):
    """Both ways of FRONTIER_NOREP_GUARD: the pass must end whatever the switch (the avoid set and the swap cap)."""

    def test_repeating_spares_do_not_swap_back_and_forth(self):
        plan = [("photo", "a.jpg", False, 2.0), ("photo", "x.jpg", False, 2.0), ("photo", "p.jpg", False, 2.0)]
        for guard in ("1", "0"):
            with self.subTest(guard=guard):
                hung, out, err = _run(plan, [(0.0, "p.jpg"), (0.0, "f.jpg")], guard)
                self.assertFalse(hung, "the pass did not end: P and F were swapped for each other")
                self.assertFalse(err)
                names = [Path(e[1]).name for e in out]
                self.assertNotIn("p.jpg", names)            # the repeat is gone
                self.assertNotIn("f.jpg", names)            # and so is the spare that repeats too
                self.assertAlmostEqual(sum(float(e[3]) for e in out), 6.0)    # its seconds go to the picture before

    def test_a_clean_spare_still_replaces_a_repeat(self):
        plan = [("photo", "a.jpg", False, 2.0), ("photo", "x.jpg", False, 2.0), ("photo", "p.jpg", False, 2.0)]
        for guard in ("1", "0"):
            with self.subTest(guard=guard):
                hung, out, err = _run(plan, [(0.0, "p.jpg"), (0.0, "f.jpg"), (1.0, "g.jpg")], guard)
                self.assertFalse(hung)
                self.assertFalse(err)
                self.assertEqual([Path(e[1]).name for e in out], ["a.jpg", "x.jpg", "g.jpg"])


if __name__ == "__main__":
    unittest.main()
