"""A channel's ✨ look, learned once and reused (stylereuse.py, 10-21 — VidReaper builds a style once and every next
video uses it; Frontier designed a new look for every title: 21 min on the Apollo test).

- the key: run_spec "channel" (hashed, per style), AUTOSTYLE_REUSE=last (one look per style), =0 (never);
- the look kept: the first designed look of a channel wins, a fresh design asked replaces it; what belonged to the first
  title goes (director / script notes, thumbnail and footage briefs, the hook note, the signature "when" texts);
- the reuse: the look and its genkit/ laid into the next job, registered through autostyle.restore, style.txt written
  so a re-render keeps it, "auto.reused" says where it came from; anything failing leaves no half look behind.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_stylereuse -v

No Claude, no render: autostyle.restore is replaced.
"""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import stylereuse as R  # noqa: E402

LOOK = {"name": "auto-houston-we-copy-289b", "label": "Houston We Copy",
        "look": {"title_font": "'Oswald'", "youtube": {"policy": "archive_era", "brief": "1970 NASA archive"}},
        "pacing": {"cut_s": 3.4, "hook_notes": "Name Kennedy Space Center at once"},
        "thumbnail": {"brief": "A console glowing", "accent": "#DD5440"},
        "signature": [{"device": "director:graphic:dateline", "role": "hero", "when": "each 1970 clock beat", "min": 1}],
        "director_notes": ["Open cold on the bang"], "script_notes": ["Tense, hour by hour"],
        "auto": {"v": 2, "look": "Houston We Copy", "title": "How NASA Brought Apollo 13 Home", "brief": "x"}}


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.store = self.root / "looks"
        self.p = [mock.patch.object(R, "STORE", self.store), mock.patch.dict(os.environ, {"AUTOSTYLE_REUSE": ""})]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        shutil.rmtree(self.root)

    def job(self, name, channel=None, fresh=False, look=True, title="A New Title"):
        j = self.root / name
        j.mkdir()
        spec = {}
        if channel:
            spec["channel"] = channel
        if fresh:
            spec["auto_style_fresh"] = True
        (j / "run_spec.json").write_text(json.dumps(spec))
        (j / "title.txt").write_text(title)
        if look:
            (j / "auto_style.json").write_text(json.dumps(LOOK))
            (j / "genkit").mkdir()
            (j / "genkit" / "kit.json").write_text("{}")
        return j


class Keys(Base):
    def test_key(self):
        a, b = self.job("a", channel="@Space Docs"), self.job("b", channel="@space docs ")
        self.assertTrue(R.key_for(a, "documentary").startswith("ch:"))
        self.assertEqual(R.key_for(a, "documentary"), R.key_for(b, "documentary"))     # case / spaces
        self.assertNotEqual(R.key_for(a, "documentary"), R.key_for(a, "dossier"))       # per style
        self.assertNotIn("space", R.key_for(a, "documentary"))                           # never the name on disk
        none = self.job("c")
        self.assertEqual(R.key_for(none, "documentary"), "")                            # no channel: no reuse
        with mock.patch.dict(os.environ, {"AUTOSTYLE_REUSE": "last"}):
            self.assertEqual(R.key_for(none, "documentary"), "style:documentary")
        with mock.patch.dict(os.environ, {"AUTOSTYLE_REUSE": "0"}):
            self.assertEqual(R.key_for(a, "documentary"), "")

    def test_generalise(self):
        g = R.generalise(LOOK)
        self.assertNotIn("director_notes", g)
        self.assertNotIn("script_notes", g)
        self.assertNotIn("brief", g["thumbnail"])
        self.assertNotIn("brief", g["look"]["youtube"])
        self.assertNotIn("hook_notes", g["pacing"])
        self.assertNotIn("1970", g["signature"][0]["when"])
        self.assertEqual(g["signature"][0]["device"], "director:graphic:dateline")       # the device stays
        self.assertEqual(g["look"]["title_font"], "'Oswald'")                            # the look stays
        self.assertEqual(LOOK["director_notes"], ["Open cold on the bang"])              # the original untouched


class Flow(Base):
    def _restore(self, ok=True):
        fake = types.ModuleType("autostyle")
        fake.restore = mock.Mock(return_value=LOOK["name"] if ok else "")
        return mock.patch.dict(sys.modules, {"autostyle": fake}), fake

    def test_remember_then_restore(self):
        first = self.job("first", channel="chan")
        self.assertTrue(R.remember(first, "documentary", LOOK["name"], log=lambda *_: None))
        key = R.key_for(first, "documentary")
        self.assertIn(key, R.looks())
        self.assertTrue((R._dir(key) / "genkit" / "kit.json").is_file())
        second = self.job("second", channel="chan", look=False, title="The Next Story")
        self.assertFalse(R.remember(self.job("other", channel="chan"), "documentary", LOOK["name"],
                                    log=lambda *_: None))                               # the first one wins
        patch, fake = self._restore()
        with patch:
            name = R.restore(object(), second, "documentary", log=lambda *_: None)
        self.assertEqual(name, LOOK["name"])
        st = json.loads((second / "auto_style.json").read_text())
        self.assertEqual(st["auto"]["title"], "The Next Story")
        self.assertEqual(st["auto"]["reused"]["from"], "How NASA Brought Apollo 13 Home")
        self.assertNotIn("director_notes", st)
        self.assertTrue((second / "genkit" / "kit.json").is_file())
        self.assertEqual((second / "style.txt").read_text(), LOOK["name"])
        self.assertEqual(R.looks()[key]["uses"], 1)
        fake.restore.assert_called_once()

    def test_fresh_and_failures(self):
        first = self.job("first", channel="chan")
        R.remember(first, "documentary", LOOK["name"], log=lambda *_: None)
        fresh = self.job("fresh", channel="chan", fresh=True, look=False)
        patch, _ = self._restore()
        with patch:
            self.assertEqual(R.restore(object(), fresh, "documentary", log=lambda *_: None), "")   # asked anew
        broken = self.job("broken", channel="chan", look=False)
        patch, _ = self._restore(ok=False)
        with patch:
            self.assertEqual(R.restore(object(), broken, "documentary", log=lambda *_: None), "")
        self.assertFalse((broken / "auto_style.json").exists())                          # no half look left
        self.assertEqual(R.restore(object(), self.job("nochan", look=False), "documentary", log=lambda *_: None), "")
        self.assertFalse(R.remember(self.job("plain", channel="chan"), "documentary", "documentary",
                                    log=lambda *_: None))                               # not a ✨ look
        newer = self.job("newer", channel="chan", fresh=True)
        self.assertTrue(R.remember(newer, "documentary", LOOK["name"], log=lambda *_: None))   # fresh replaces
        self.assertTrue(R.forget(R.key_for(newer, "documentary")))
        self.assertEqual(R.looks(), {})


class Hook(Base):
    """make_video._pick_variant: the channel's look first (no design), else a design that becomes the channel's look."""

    def _pick(self, restored):
        import make_video as mv
        fake = types.ModuleType("autostyle")
        fake.offered = lambda style, info: True
        fake.make = mock.Mock(return_value="auto-designed")
        job = self.job("hook", channel="chan", look=False)
        with mock.patch.dict(sys.modules, {"autostyle": fake}), \
                mock.patch.object(R, "restore", mock.Mock(return_value=restored)) as rs, \
                mock.patch.object(R, "remember", mock.Mock(return_value=True)) as rm, \
                mock.patch.dict(mv.STYLE_INFO, {"documentary": {"look": {}}}), \
                mock.patch.object(mv, "log", lambda *a, **k: None):
            got = mv._pick_variant.__wrapped__("documentary", "A Title", job, auto=True) \
                if hasattr(mv._pick_variant, "__wrapped__") else mv._pick_variant("documentary", "A Title", job, auto=True)
        return got, fake.make, rs, rm

    def test_reused_skips_the_design(self):
        got, make, rs, rm = self._pick("auto-houston-we-copy-289b")
        self.assertEqual(got, "auto-houston-we-copy-289b")
        make.assert_not_called()
        rm.assert_not_called()

    def test_designed_then_kept(self):
        got, make, rs, rm = self._pick("")
        self.assertEqual(got, "auto-designed")
        make.assert_called_once()
        rm.assert_called_once()


if __name__ == "__main__":
    unittest.main()
