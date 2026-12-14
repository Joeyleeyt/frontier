#!/usr/bin/env python3
"""tests/test_dossier_object_open.py — 10-23: a film about an OBJECT, a place or an event gets its own cold open too
(render-speed bench on Concorde: all five OPENERS need a person, "no page found" → no cold open in every run).
Offline: no model call, no picture search, no render.

    python3 tests/test_dossier_object_open.py

  order      the person sequences first, in their channel rotation, exactly as before; the object sequences after
             them, in their own rotation — a film whose person sequence builds never reaches them
  dateline   cobra.iris_flashback on the opening's FIRST subject (the dateline's place) with the year and the place
             as said — never the 'most dramatic' print (live 10-23: a 2000 crash photo under '1962 Toulouse')
  era print  gallery.x_leak_print: 2-3 of the opening's pictures in order, the last one becomes the framed print,
             no label plate (text in a box)
  evidence   dossier.evidence_desk: three spoken labels, three cards and the print
"""
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from xedit import director as D  # noqa: E402
from xedit import dossier_open as DO  # noqa: E402
from xedit import variety as V  # noqa: E402


def material(toks, cards=("Sud Aviation Toulouse plant", "Concorde prototype construction", "Concorde 001"),
             person="", said=""):
    sents = [{"t0": 0.0, "toks": list(toks)}]
    words = [{"w": t, "s": i * 0.4, "e": i * 0.4 + 0.3} for i, t in enumerate(toks)]
    return DO._Material(None, Path("."), "Why Concorde Really Died", {}, {}, lambda *a: None, sents, words, 100.0,
                        " ".join(toks), {"portrait": person, "portrait_said": said, "cards": list(cards),
                                         "map": "France map", "print": "Air France Concorde crash"}, " ".join(toks),
                        "English")


OPENING = ["Toulouse,", "France.", "1962.", "A", "hangar", "at", "the", "Sud", "Aviation", "plant", "holds", "one",
           "shape", "under", "a", "dust", "sheet."]


class Patched:
    """DO._finish -> the arguments (no validation, no assets); M.real_or_frame -> a fake record for the given ids."""

    def __init__(self, m, have=("c0", "c1", "c2", "pr"), dark=()):
        self.m, self.have, self.asked, self.dark = m, set(have), [], set(dark)

    def __enter__(self):
        self.fin, self.luma = DO._finish, DO._luma
        DO._luma = lambda src: 20.0 if src.strip("/").split(".")[0] in self.dark else 120.0
        DO._finish = lambda M, tid, slots, ids, why, note: {"tid": tid, "slots": slots, "ids": ids}

        def rof(aid, at):
            self.asked.append(aid)
            if aid in self.have and aid not in self.dark:           # real_or_frame hands out bright pictures only
                self.m.got[aid] = ({"kind": "photo", "query": aid}, {"src": f"/{aid}.jpg"})
                return self.m.got[aid]
            return None
        self.m.real_or_frame = rof
        return self

    def __exit__(self, *a):
        DO._finish, DO._luma = self.fin, self.luma


class TestOrder(unittest.TestCase):
    def test_object_sequences_are_library_templates(self):
        lib = D.lib_templates({"family": "cobra", "extra_templates": list(DO.OPENERS) + list(DO.OBJECT_OPENERS)})
        for t in DO.OBJECT_OPENERS:
            with self.subTest(template=t):
                self.assertIn(t, lib)
                self.assertIn(t, DO.BUILD)
                self.assertIn(t, DO.OPEN_LEN)
        self.assertEqual(len(DO.OPENERS), 5)                       # the person sequences are untouched

    def _run_build(self, results, avoid=(), exclude=()):
        """build() with every builder replaced: results = {tid: comp or None}; returns (got, called order)."""
        called = []
        saved = (DO.BUILD, DO._ask_subjects, D.timed, D.lib_templates)
        DO.BUILD = {t: (lambda M, t=t: called.append(t) or results.get(t)) for t in DO.OPENERS + DO.OBJECT_OPENERS}
        DO._ask_subjects = lambda *a, **k: {"cards": ["a", "b", "c"], "portrait": "", "map": "", "print": "d"}
        words = [{"w": f"w{i}", "s": i * 0.4, "e": i * 0.4 + 0.3} for i in range(200)]
        D.timed = lambda job: ([{"t0": 0.0, "toks": ["w0"]}], words, 80.0, "w0 w1")
        D.lib_templates = lambda pal: {t: {} for t in DO.OPENERS + DO.OBJECT_OPENERS}

        class Eng:
            def claude(self, *a, **k):
                return "{}"
        try:
            os.environ.pop("FRONTIER_QUALITY", None)
            got = DO.build(Eng(), Path("."), "t", {}, {}, lambda *a: None, avoid=list(avoid), exclude=list(exclude))
        finally:
            DO.BUILD, DO._ask_subjects, D.timed, D.lib_templates = saved
        return got, called

    def test_person_film_never_reaches_the_object_sequences(self):
        comp = {"opener": "cobra.x_person_open"}
        got, called = self._run_build({"cobra.x_person_open": comp})
        self.assertEqual(got, [comp])
        self.assertEqual(called, ["dossier.x_r05_teaser", "cobra.x_person_open"])

    def test_object_film_after_every_person_sequence(self):
        comp = {"opener": "gallery.x_leak_print"}
        got, called = self._run_build({"gallery.x_leak_print": comp})
        self.assertEqual(got, [comp])
        self.assertEqual(called, list(DO.OPENERS) + ["cobra.iris_flashback", "gallery.x_leak_print"])

    def test_exclude_gives_the_next_one_its_turn(self):
        comp = {"opener": "gallery.x_leak_print"}
        got, called = self._run_build({"cobra.iris_flashback": {"opener": "cobra.iris_flashback"},
                                       "gallery.x_leak_print": comp}, exclude=["cobra.iris_flashback"])
        self.assertEqual(got, [comp])
        self.assertNotIn("cobra.iris_flashback", called)

    def test_rotation_keeps_the_groups_apart(self):
        # the channel's last video opened on the dateline and on the r05 desk: both go behind — inside their group
        got, called = self._run_build({}, avoid=["cobra.iris_flashback", "dossier.x_r05_teaser"])
        self.assertEqual(got, [])
        self.assertEqual(called[:5], V.rotate(list(DO.OPENERS), ["cobra.iris_flashback", "dossier.x_r05_teaser"]))
        self.assertEqual(called[5:], ["gallery.x_leak_print", "dossier.evidence_desk", "cobra.iris_flashback"])


class TestBuilders(unittest.TestCase):
    def test_dateline_on_the_first_subject(self):
        m = material(OPENING)
        with Patched(m, have=("c0", "pr")) as p:
            c = DO._dateline(m)
        self.assertEqual(c["tid"], "cobra.iris_flashback")
        self.assertEqual(c["slots"]["photo"], "c0")
        self.assertEqual(c["slots"]["date"], "1962")
        self.assertEqual(c["slots"]["caption"], "Toulouse")
        self.assertEqual(p.asked, ["c0"])                           # never the dramatic print instead

    def test_dateline_needs_its_picture_and_a_year(self):
        m = material(OPENING)
        with Patched(m, have=("pr",)):
            self.assertIsNone(DO._dateline(m))                      # no picture of the first subject: no dateline
        m2 = material([t for t in OPENING if t != "1962."])
        with Patched(m2):
            self.assertIsNone(DO._dateline(m2))

    def test_era_print_ends_on_the_last_picture(self):
        m = material(OPENING)
        with Patched(m, have=("c0", "c2")):
            c = DO._era_print(m)
        self.assertEqual(c["slots"], {"photos": ["c0", "c2"], "picture": "c2"})
        self.assertNotIn("label", c["slots"])                       # no label plate (Robin: no text in a box)
        m2 = material(OPENING)
        with Patched(m2, have=("c1",)):
            self.assertIsNone(DO._era_print(m2))
        m3 = material(OPENING)                                      # a dark archive frame stays out of the leaks
        with Patched(m3, dark=("c0",)):
            c = DO._era_print(m3)
        self.assertEqual(c["slots"], {"photos": ["c1", "c2"], "picture": "c2"})

    def test_evidence_desk(self):
        m = material(OPENING)
        saved = DO._labels_for
        DO._labels_for = lambda *a, **k: []                         # no label per print: no desk (never "France"
        try:                                                        # on a photo of the prototype)
            with Patched(m):
                self.assertIsNone(DO._evidence(m))
            DO._labels_for = lambda *a, **k: ["Toulouse", "Sud Aviation", "hangar"]
            with Patched(m):
                c = DO._evidence(m)
            self.assertEqual(c["tid"], "dossier.evidence_desk")
            self.assertEqual(c["slots"]["cards"], ["c0", "c1", "c2"])
            self.assertEqual(c["slots"]["labels"], ["Toulouse", "Sud Aviation", "hangar"])
            self.assertEqual(c["slots"]["print"], "pr")
            m2 = material(OPENING, cards=("a", "b"))
            with Patched(m2):
                self.assertIsNone(DO._evidence(m2))
        finally:
            DO._labels_for = saved

    def test_real_or_frame_exposes_a_dark_frame(self):
        """10-24 live: the dateline on the hangar frame (mean 37) failed the stills gate twice — the same frame is
        exposed (levels + gamma), never swapped for another moment (a 2000s take-off had passed a lax look under
        '1962 Toulouse'); a near-black one is not used."""
        import tempfile
        from PIL import Image
        from xedit import assets as A
        from xedit import framegate as FG
        with tempfile.TemporaryDirectory() as d:
            dark = str(Path(d) / "hangar.png")
            im = Image.new("L", (192, 108))
            im.putdata([int(10 + 55 * ((x // 12 + y // 9) % 2) + (x % 7)) for y in range(108) for x in range(192)])
            im.save(dark)
            black = str(Path(d) / "black.png")
            Image.new("L", (192, 108), 4).save(black)
            self.assertLess(DO._luma(dark), DO.DARK_LUMA)
            m = material(OPENING)
            m.job = Path(d)
            saved = (A.resolve, DO._Material.photo)
            DO._Material.photo = lambda self, aid: None
            try:
                A.resolve = lambda *a, **k: {"src": dark, "source": "job footage"}
                got = m.real_or_frame("c0", 0.5)
                self.assertEqual(got[1]["lifted_from"], dark)
                self.assertGreaterEqual(DO._luma(got[1]["src"]), DO.DARK_LUMA)
                self.assertFalse(FG.dark(got[1]["src"]))
                A.resolve = lambda *a, **k: {"src": black, "source": "job footage"}
                self.assertIsNone(material(OPENING).real_or_frame("c1", 0.5))
            finally:
                A.resolve, DO._Material.photo = saved

    def test_bright_mirrors_the_gate_with_a_margin(self):
        from xedit import framegate as FG
        import tempfile
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            dk, ok = str(Path(d) / "dark.png"), str(Path(d) / "ok.png")
            Image.new("L", (192, 108), 36).save(dk)
            Image.new("L", (192, 108), 90).save(ok)
            self.assertTrue(FG.dark(dk))
            self.assertFalse(DO._bright(dk))
            self.assertTrue(DO._bright(ok))

    def test_strict_fit(self):
        self.assertFalse(DO._strict_fit({"query": "Concorde 001"}, {"query": "Concorde cabin interior empty seats"}))
        self.assertFalse(DO._strict_fit({"query": "Air France Concorde crash"}, {"query": "crew members of Air France"}))
        self.assertTrue(DO._strict_fit({"query": "Sud Aviation Toulouse plant"}, {"query": "Sud Aviation Toulouse factory"}))
        self.assertTrue(DO._strict_fit({"query": "Concorde 001"}, {"query": "Concorde 001 prototype rollout 1967"}))

    def test_near_dup(self):
        import tempfile
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as d:
            a, b, c = (str(Path(d) / f"{n}.png") for n in "abc")
            im = Image.new("RGB", (320, 180), (90, 90, 90)); ImageDraw.Draw(im).rectangle((40, 40, 200, 140), fill=(230, 230, 230))
            im.save(a); im.resize((640, 360)).save(b)               # the same picture, another size
            Image.new("RGB", (320, 180), (10, 10, 10)).save(c)
            self.assertTrue(DO._near_dup(a, b))
            self.assertFalse(DO._near_dup(a, c))
            self.assertFalse(DO._near_dup(a, str(Path(d) / "missing.png")))

    def test_place_said_skips_the_person(self):
        m = material(["Paris,", "France.", "1925.", "Victor", "Lustig", "walks", "in."], person="Victor Lustig",
                     said="Victor Lustig")
        self.assertEqual(DO._place_said(m), "Paris")


if __name__ == "__main__":
    unittest.main(verbosity=2)
