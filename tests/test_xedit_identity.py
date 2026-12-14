#!/usr/bin/env python3
"""tests/test_xedit_identity.py — the XEDIT identity of Frontier's main styles (Robin 2026-10-21: "nemá to identitu…
fakt budeš používat ty styly z té editing library"), offline: no model call, no render, nothing written.

    python3 tests/test_xedit_identity.py            (or: python3 -m unittest tests.test_xedit_identity -v)

  identity styles   every main documentary style carries look.v6.xedit (home family + mix + share + intro, no voice
                    pace) and look.brand built from its OWN type and colours (fonts on disk), so its compositions wear
                    the channel's identity (xedit/dlc.py: B.of_look(look) wins over the family's kit)
  self-review       a style that had no look.v6 keeps the v6 self-review off (look.v6.selfreview false)
  left out          drawn / 3D / map / presenter styles carry no XEDIT
  ✨ AI Style       autostyle._xedit_default replaces an identity switch with the ✨ default (or none: AUTOSTYLE_XEDIT=0,
                    "no effects"), and a ✨ look never keeps the channel's brand kit
"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
STYLES = HERE / "styles"
FONTS = (HERE / "assets" / "fonts", HERE / "assets" / "kits" / "fonts")

IDENTITY = ("documentary", "ch-the-b1m-de", "severni-korea", "severni-korea-cz", "north-korea-pl", "north-korea",
            "north-korea-de", "zimna-wojna", "chernobyl", "history", "horizon", "analog", "almanac", "courtside",
            "dossier", "deep", "ch-historymarche-cs", "hacker", "hustle", "tape", "legend", "strata", "expose")
LEFT_OUT = ("atlas", "folio", "stories", "lumen", "terra", "meridian", "3d", "quest", "nocturne", "kinetic", "surge",
            "jung", "workshop", "ch-bayerische-hofkuche", "ch-old-dogs-with-marjorie", "modern-homes")
HOME = {"cobra", "gambit", "ember", "intel", "roster", "blueprint"}          # palette.available() families
LIBRARY = {"cobra", "gambit", "ember", "intel", "roster", "blueprint", "dossier", "gallery", "showcase", "meta",
           "pages", "casefile", "faces", "heads", "combos"}
HAD_V6 = {"documentary", "ch-the-b1m-de", "north-korea", "north-korea-de", "expose"}   # v6 before 10-21 (expose: documentary's)
GROUPS = ("dark-archival", "diorama", "painted", "page", "screen-digital", "paper-collage", "flat-graphic")


def style(name: str) -> dict:
    return json.loads((STYLES / f"{name}.json").read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


def font_on_disk(family: str) -> bool:
    want = _norm(family)
    return any(_norm(p.stem).startswith(want) for d in FONTS for p in d.glob("*.ttf"))


class TestIdentityStyles(unittest.TestCase):
    def test_switch_and_brand(self):
        for name in IDENTITY:
            with self.subTest(style=name):
                look = style(name)["look"]
                x = look["v6"]["xedit"]
                self.assertIn(x["family"], HOME)
                self.assertTrue(x["mix"] and set(x["mix"]) <= LIBRARY, x["mix"])
                self.assertNotIn(x["family"], x["mix"])
                self.assertTrue(0.05 <= x["share"] <= 0.25, x["share"])
                self.assertIn(x["intro"], ("dossier", "pages", "none"))
                self.assertIn(x["look"], GROUPS)                      # the film bible's look group + its contrast
                self.assertIn(x["look2"], GROUPS)
                self.assertNotEqual(x["look"], x["look2"])
                self.assertIs(x["pace"], False)                       # the channel's own voice pace and length
                self.assertNotEqual(x.get("off"), True)
                b = look["brand"]
                self.assertEqual(b["family"], x["family"])
                for k in ("display", "text", "typed"):
                    self.assertTrue(font_on_disk(b[k]), f"{name}: no font file for {b[k]}")
                for k in ("display_file", "text_file"):
                    self.assertTrue(any((d / b[k]).is_file() for d in FONTS), f"{name}: {b[k]}")
                for k in ("ground", "ink", "accent", "accent2", "glow"):
                    self.assertRegex(b[k], r"^#[0-9A-Fa-f]{6}$")
                self.assertEqual(b["by"], "style")

    def test_brand_is_the_style_own_type(self):
        """The kit's display face is the face the style already titles with (its chapter cards, maps, labels)."""
        for name in IDENTITY:
            with self.subTest(style=name):
                look = style(name)["look"]
                title = str(look.get("title_font") or "").split(",")[0].strip().strip("'\"")
                self.assertEqual(_norm(look["brand"]["display"]), _norm(title))

    def test_selfreview_unchanged(self):
        for name in IDENTITY:
            with self.subTest(style=name):
                v6 = style(name)["look"]["v6"]
                if name in HAD_V6:
                    self.assertNotIn("selfreview", v6)
                else:
                    self.assertIs(v6.get("selfreview"), False)
                    self.assertEqual(set(v6), {"xedit", "selfreview"})    # no other engine-v6 part switched on

    def test_no_vox_collage_by_default(self):
        """Robin 10-21 on the ✨ Armáda film: "takový hnusný samolepky, takový ty rectangles" — the two VOX collages
        (paper labels, rubber stamp, pin on parchment) came from documentary's features.on, which every ✨ look
        inherits. A documentary / edit style offers VOX, it does not switch it on."""
        for name in ("documentary", "chernobyl", "edit-casefile", "edit-dossier", "edit-ember", "edit-gallery",
                     "edit-gambit", "edit-meta", "edit-pages", "edit-roster", "x_cobra", "x_ember", "x_gambit"):
            with self.subTest(style=name):
                fe = style(name).get("features") or {}
                self.assertNotIn("vox", fe.get("on") or [])
                self.assertIn("vox", fe.get("offered") or [])

    def test_left_out(self):
        for name in LEFT_OUT:
            with self.subTest(style=name):
                v6 = (style(name).get("look") or {}).get("v6")
                self.assertFalse(isinstance(v6, dict) and v6.get("xedit"))

    def test_dlc_takes_the_style_brand(self):
        from xedit import brand as B
        for name in ("documentary", "severni-korea-cz", "history", "zimna-wojna"):
            look = style(name)["look"]
            b = B.of_look(look)
            self.assertEqual(b["display"], look["brand"]["display"])
            self.assertEqual(B.summary(b).split(":")[0], look["v6"]["xedit"]["family"])


class TestAutostyleIdentity(unittest.TestCase):
    def setUp(self):
        os.environ.pop("AUTOSTYLE_XEDIT", None)
        import autostyle
        self.A = autostyle
        self.st = {"name": "auto-x", "look": copy.deepcopy(style("documentary")["look"])}
        self.g = {"analysis": {"genre": ["history_modern"], "tone": ["serious"]}}

    def test_identity_replaced_by_the_ai_default(self):
        self.A._xedit_default(self.st, self.g, "documentary", 8, None)
        x = self.st["look"]["v6"]["xedit"]
        self.assertEqual((x["family"], x["by"]), ("auto", "autostyle"))
        self.assertNotIn("mix", x)
        self.assertNotIn("brand", self.st["look"])                    # B.apply lays the ✨ look's own kit later

    def test_identity_dropped_when_off(self):
        os.environ["AUTOSTYLE_XEDIT"] = "0"
        try:
            self.A._xedit_default(self.st, self.g, "documentary", 8, None)
        finally:
            os.environ.pop("AUTOSTYLE_XEDIT", None)
        self.assertNotIn("xedit", self.st["look"]["v6"])
        self.assertNotIn("brand", self.st["look"])
        st = {"name": "auto-y", "look": copy.deepcopy(style("documentary")["look"])}
        self.A._xedit_default(st, self.g, "documentary", 8, None, brief="No effects please, keep it calm.")
        self.assertNotIn("xedit", st["look"]["v6"])

    def test_channel_switch_still_kept(self):
        st = {"name": "auto-nk", "look": copy.deepcopy(style("north-korea")["look"])}
        self.A._xedit_default(st, self.g, "north-korea", 35, None)
        x = st["look"]["v6"]["xedit"]
        self.assertEqual((x["family"], x["pace"]), ("intel", False))   # an older channel opt-in stays a channel opt-in


if __name__ == "__main__":
    unittest.main(verbosity=2)
