#!/usr/bin/env python3
"""tests/test_labels_no_box.py — Robin 2026-10-21: "nikde nic šablonovitého … vlevo dole dáváš takový ten text do toho
rectangle, to nesmíš dělat". The director's text labels (make_video._overlay_ass_labels / _overlay_ass_kit), offline:
  - a style without look.labels takes the centred look: no bottom-left name, no phrase box (OvlBox never drawn)
  - look.labels "corner" keeps the corner names but still never draws the phrase box
  - a look kit's labels never get a filled box and never sit in a bottom corner

    python3 tests/test_labels_no_box.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import make_video as mv  # noqa: E402

ITEMS = [{"t": 2.0, "dur": 3.0, "style": "name", "text": "Kim Yo-jong", "sub": "sister"},
         {"t": 8.0, "dur": 3.0, "style": "place", "text": "Pyongyang"},
         {"t": 14.0, "dur": 3.0, "style": "number", "text": "1,280,000"},
         {"t": 20.0, "dur": 3.0, "style": "phrase", "text": "no law of succession"}]


class TestLabels(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.job = Path(self.td.name)
        (self.job / "overlays.json").write_text(json.dumps(ITEMS), encoding="utf-8")
        self._feat = mv.feature
        mv.feature = lambda name, *a, **k: True                   # the Motion graphics switch on
        self._check = mv._label_check
        mv._label_check = lambda job, items, mute: items          # no pictures to check names against here
        self._own = mv._textfx_labels
        mv._textfx_labels = lambda *a, **k: None                  # not a ✨ v2 look
        self._info = dict(mv.STYLE_INFO)

    def tearDown(self):
        mv.feature, mv._label_check, mv._textfx_labels = self._feat, self._check, self._own
        mv.STYLE_INFO.clear()
        mv.STYLE_INFO.update(self._info)
        self.td.cleanup()

    def _events(self, look: dict) -> list:
        mv.STYLE_INFO["_t_labels"] = {"name": "_t_labels", "look": look}
        _styles, events = mv._overlay_ass_labels(self.job, [], "_t_labels")
        return events

    def test_default_is_centred_without_a_box(self):
        ev = self._events({"accent": ["#C8373E"]})
        joined = "\n".join(ev)
        self.assertNotIn(",OvlBox,", joined)
        self.assertNotIn("\\an1\\move(96,832", joined)            # the old bottom-left name
        self.assertIn(",OvlNameC,", joined)

    def test_corner_style_never_draws_the_phrase_box(self):
        ev = self._events({"accent": ["#C8373E"], "labels": "corner"})
        joined = "\n".join(ev)
        self.assertNotIn(",OvlBox,", joined)
        self.assertNotIn("no law of succession".upper(), joined)

    def test_kit_labels_have_no_box_and_no_bottom_corner(self):
        esc = lambda x: str(x)                                    # noqa: E731
        styles, _ev = mv._overlay_ass_kit(self.job, [], "_t_labels", ITEMS,
                                          {"pos": "bl", "box": "#FFE600", "box_text": "#111111"}, esc)
        kit = next(s for s in styles if s.startswith("Style: KitL,"))
        fields = kit.split(",")
        self.assertEqual(fields[15].strip(), "1")                 # BorderStyle 1: outline, never the box (3)
        self.assertEqual(fields[18].strip(), "2")                 # Alignment 2: bottom centre, not 1 (bottom left)


class TestTextfxLabels(unittest.TestCase):
    """The ✨ looks' labels (textfx): no device that puts the text in a filled box, no label in a bottom corner —
    also for a look saved before 10-21 (the Armáda's ✨ look names condensed_label; others chyron / terminal)."""

    def setUp(self):
        import textfx
        self.tf = textfx

    def test_boxed_devices_retired(self):
        cfg = self.tf.normalise({"label": "chyron", "hero": "highlighter", "placement": "lower_left"})
        self.assertEqual((cfg["label"], cfg["hero"]), ("condensed_label", "marker_underline"))
        self.assertEqual(self.tf.normalise({"label": "terminal", "hero": "terminal"})["label"], "typewriter")
        sig = self.tf.normalise({"signature": [{"device": "text:chyron", "max": 2}]})["signature"]
        self.assertEqual(sig[0]["device"], "condensed_label")

    def test_new_looks_never_get_them(self):
        from lookreg import text as T
        out = T.adapt({"analysis": {"genre": ["politics"], "tone": ["serious"]},
                       "text": {"label": "chyron", "hero": "highlighter", "placement": "lower_left"}})
        self.assertEqual(out["textfx"]["label"], "condensed_label")
        self.assertNotIn(out["textfx"]["hero"], ("highlighter", "chyron", "terminal"))
        for dev in ("chyron", "terminal", "highlighter"):
            self.assertNotEqual(T.DEVICES[dev]["status"], "approved")    # off the brain's menus

    def test_no_bottom_corner(self):
        cfg = self.tf.normalise({"label": "condensed_label", "placement": "lower_left"})
        for pid in ("lower_left", "dateline_credit", "hud_corners", "centre_small", "full_bleed", "top_centre"):
            for kind in ("name", "place", "date", "number", "phrase"):
                with self.subTest(placement=pid, kind=kind):
                    P = self.tf.Place(pid, kind, cfg)
                    self.assertNotIn(P.an, (1, 3))
        ev = self.tf.draw({"a": 1.0, "b": 4.0, "kind": "name", "text": "Kim Yo-jong", "sub": "sister",
                           "device": "chyron"}, cfg)                  # a plan saved with a retired device
        joined = "\n".join(ev)
        self.assertNotIn("&H140F0C&", joined)                         # the chyron's dark bar (#0C0F14)
        import re
        xs = [float(m.group(1)) for e in ev if e.startswith("Dialogue: 6,")
              for m in [re.search(r"\\pos\(([\d.]+),", e)] if m]
        self.assertTrue(xs)
        for x in xs:                                                  # the name and its role: centred, no corner
            self.assertTrue(480 < x < 1440, x)


if __name__ == "__main__":
    unittest.main(verbosity=2)
