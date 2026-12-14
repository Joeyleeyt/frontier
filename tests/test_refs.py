"""References in the extra instructions (Robin 10-16): refs.py and where the engine and the Studio use it.

"Use the movement from @roster, the motion graphics of the posts from @pages and the person animations from @meta.
Make the intro like <YouTube link>. Use the colours of @photo-3fa2c1d9." These checks pin:

- parse: @tags (an e-mail is not one), @photo-<id>, YouTube and picture links, in text order; the sentence around each
  (ask) and its OWN clause (local: "the movement", "the motion graphics of the posts", "animations of the person");
- the rules: an intro / look / edit ask makes a YouTube link a style reference with the stretch to watch (the intro =
  the first 35 s, "0:10-0:40", a t= in the link); a link given as a source stays research (make_video reads its
  captions, as before); "show this photo" is content, "the colours of" is style;
- the @ menu: the replicated edit styles first, MENTOR never, @dossier stays the DOSSIER channel;
- estimate: chips, and the minutes linked videos and photos add (research links add none);
- prepare: cached by the text; the block every designer reads; the look-only block (no shot list);
- apply_xedit: the tagged families join this video's XEDIT palette as its mix, an edit style's library-only family
  (META) the same, a look without XEDIT gets it at its own pace, an intro reference hands the cold open to the
  director; laid over again after a style reload (styles.OVERLAYS) and undone at the end of the run;
- make_video: _linked_videos skips a reference video; _extra_block carries the block; autostyle.creator_brief the look
  block.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_refs -v

Safe by construction: no Claude, no API, no network. Job folders live in a temporary folder, removed at the end.
"""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import refs  # noqa: E402
import styles  # noqa: E402

TEXT = ("I need you to use the movement from @roster sample and the motion graphics of the posts from @PAGES style, "
        "and animations of the person from @meta. Make the intro like https://www.youtube.com/watch?v=jNQXAC9IVRw. "
        "Use the colours of @photo-3fa2c1d9. Mail me at robin@example.com. Source: https://youtu.be/dQw4w9WgXcQ")


class Parse(unittest.TestCase):
    def test_tokens_in_order(self):
        rs = refs.parse(TEXT)
        self.assertEqual([r["kind"] for r in rs], ["style", "style", "style", "youtube", "photo", "youtube"])
        self.assertEqual([r.get("style") for r in rs[:3]], ["edit-roster", "edit-pages", "edit-meta"])
        self.assertEqual(rs[3]["id"], "jNQXAC9IVRw")
        self.assertEqual(rs[4]["id"], "3fa2c1d9")
        self.assertFalse(any("example" in r["token"] for r in rs), "an e-mail address is not a tag")

    def test_local_clause(self):
        rs = refs.parse(TEXT)
        self.assertEqual(rs[0]["local"], "the movement")
        self.assertEqual(rs[1]["local"], "the motion graphics of the posts")
        self.assertEqual(rs[2]["local"], "animations of the person")
        self.assertEqual(rs[3]["local"], "the intro")
        self.assertIn("[this]", rs[0]["ask"])

    def test_czech(self):
        rs = refs.parse("Chci intro jako v tomhle videu https://youtu.be/jNQXAC9IVRw a pohyb kamery z @roster, "
                        "grafiku příspěvků z @pages.")
        self.assertEqual(rs[1]["local"], "pohyb kamery")
        self.assertEqual(rs[2]["local"], "grafiku příspěvků")
        r = refs._rule(rs[0])
        self.assertEqual((r["use"], r["where"], r["segment"]), ("style", "intro", [0.0, 35.0]))
        self.assertNotEqual(refs._rule(rs[1])["where"], "intro", "the intro word belongs to the video, not @roster")

    def test_rules(self):
        rs = refs.parse(TEXT)
        self.assertEqual(refs._rule(rs[4])["use"], "style")
        self.assertEqual(refs._rule(rs[5])["use"], "facts")
        seg = refs._rule(refs.parse("take the subtitles from https://youtu.be/jNQXAC9IVRw (0:10-0:40)")[0])
        self.assertEqual((seg["use"], seg["element"], seg["segment"]), ("style", "the subtitles", [10.0, 40.0]))
        show = refs.parse("Show this photo https://example.org/a/kim.jpg when the parade is mentioned.")[0]
        self.assertEqual((show["kind"], refs._rule(show)["use"]), ("image", "content"))
        t = refs.parse("Edit it like this https://www.youtube.com/watch?v=jNQXAC9IVRw&t=95s")[0]
        self.assertEqual(refs._rule(t)["use"], "style")
        self.assertEqual(refs._segment("", t, "")[0], 95.0)

    def test_research_ids(self):
        self.assertEqual(refs.research_ids(TEXT), {"dQw4w9WgXcQ"})


class Menu(unittest.TestCase):
    def test_styles_list(self):
        rows = refs.styles_list()
        names = [r["name"] for r in rows]
        self.assertNotIn("mentor", names)
        edit = [r for r in rows if r["edit"]]
        self.assertTrue(edit and rows[:len(edit)] == edit, "the replicated edit styles come first")
        self.assertIn("roster", [r["tag"] for r in edit])
        idx = refs._index()
        self.assertEqual(idx["roster"]["name"], "edit-roster")
        if "dossier" in styles.STYLES:
            self.assertEqual(idx["dossier"]["name"], "dossier", "@dossier stays the DOSSIER channel")
        self.assertEqual(idx["portrait-file"]["name"], "edit-dossier")

    def test_estimate(self):
        e = refs.estimate(TEXT)
        kinds = [r["kind"] for r in e["refs"]]
        self.assertEqual(kinds.count("style"), 3)
        # one reference video (the research link adds nothing); the photo is not on this computer -> nothing either
        known = (refs.PHOTOS / "3fa2c1d9.jpg").is_file()
        self.assertEqual(e["extra_s"], refs.VIDEO_S + (refs.PHOTO_S if known else 0))
        self.assertIn("+", e["note"])
        self.assertEqual(refs.estimate("Focus on the 1980s.")["extra_s"], 0)


class Prepare(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="refs-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _fake_watch(self, url, prompt, span=None, relay=False, **kw):
        self.calls.append((url, span, relay))
        return json.dumps({"what": "a cold open", "recipe": ["0.0-1.0 s: a hard cut", "1.0-3.0 s: a title punches in"],
                           "text": "white condensed caps", "colour": "teal #1c3a40", "pace": "fast",
                           "transitions": ["whip"], "avg_shot_s": 1.2})

    def test_prepare_block_and_cache(self):
        import youtube
        self.calls = []
        env = {"GEMINI_API_KEY": "x"}
        with mock.patch.object(youtube, "_gemini_log", self._fake_watch), mock.patch.dict("os.environ", env), \
                mock.patch.object(refs, "_yt_title", lambda vid: "A reference"):
            d = refs.prepare(None, self.tmp, "A title", TEXT, log=lambda *a: None)
            self.assertEqual(len(self.calls), 1, "only the reference video is watched — research is not")
            self.assertEqual(self.calls[0][1], (0.0, 35.0))
            again = refs.prepare(None, self.tmp, "A title", TEXT, log=lambda *a: None)
            self.assertEqual(len(self.calls), 1, "the same text is read once")
            self.assertEqual(again["sha"], d["sha"])
        b = refs.block(self.tmp)
        self.assertIn("THE CREATOR'S REFERENCES", b)
        self.assertIn("THE COLD OPEN", b)
        self.assertIn("meta.", b)
        self.assertNotIn("dQw4w9WgXcQ", b)
        lb = refs.look_block(d)
        self.assertIn("white condensed caps", lb)
        self.assertNotIn("a hard cut", lb, "the look block carries no shot list")
        self.assertEqual(refs.non_research_ids(self.tmp), {"jNQXAC9IVRw"})

    def test_no_refs(self):
        (self.tmp / refs.FILE).write_text("{}", encoding="utf-8")
        self.assertEqual(refs.prepare(None, self.tmp, "t", "Focus on the 1980s."), {})
        self.assertFalse((self.tmp / refs.FILE).exists())


class FakeEngine:
    def __init__(self, info):
        self.STYLE_INFO = info
        self._EXTRA = ""


class Xedit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="refs-x-"))
        styles.OVERLAYS.clear()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        styles.OVERLAYS.clear()

    def _job(self, text):
        rs = refs.parse(text)
        for r in rs:
            r.update(refs._rule(r))
            if r["kind"] == "style":
                refs._read_style(r)
            else:
                r["ok"] = True
            r.pop("span", None)
        (self.tmp / refs.FILE).write_text(json.dumps({"refs": rs}), encoding="utf-8")

    def test_tags_mix_into_an_xedit_look(self):
        try:
            from xedit import palette as P
            P.available()
        except Exception as e:                                   # noqa: BLE001
            self.skipTest(f"no XEDIT here: {e}")
        self._job(TEXT.split(" Make the intro")[0])
        look = {"v6": {"xedit": {"family": "auto", "share": 0.3, "intro": "pages"}}}
        eng = FakeEngine({"documentary": {"name": "documentary", "look": copy.deepcopy(look)}})
        undo = refs.apply_xedit(eng, "documentary", self.tmp, "Kim's army", log=lambda *a: None)
        x = eng.STYLE_INFO["documentary"]["look"]["v6"]["xedit"]
        pal = x["palette"]
        for f in ("pages", "meta"):
            self.assertIn(f, pal["mix"] + [pal["family"]])
        self.assertEqual(x["family"], "auto")
        self.assertEqual(x["intro"], "pages")
        self.assertIn("documentary", styles.OVERLAYS)
        # a style reload lays it over the fresh dict again
        fresh = {"name": "documentary", "look": copy.deepcopy(look)}
        styles.OVERLAYS["documentary"](fresh)
        self.assertIn("meta", fresh["look"]["v6"]["xedit"]["palette"]["mix"] + [pal["family"]])
        undo()
        self.assertNotIn("documentary", styles.OVERLAYS)
        self.assertEqual(eng.STYLE_INFO["documentary"]["look"]["v6"]["xedit"], look["v6"]["xedit"])

    def test_library_family_style_and_intro_reference(self):
        try:
            from xedit import palette as P
            if "meta" in P.available():
                self.skipTest("META has a palette family now")
        except Exception as e:                                   # noqa: BLE001
            self.skipTest(f"no XEDIT here: {e}")
        self._job("Make the intro like https://www.youtube.com/watch?v=jNQXAC9IVRw")
        look = {"v6": {"xedit": {"family": "meta", "share": 0.3, "by": "style"}}}
        eng = FakeEngine({"edit-meta": {"name": "edit-meta", "label": "META — x", "look": copy.deepcopy(look)}})
        undo = refs.apply_xedit(eng, "edit-meta", self.tmp, "A company", log=lambda *a: None)
        x = eng.STYLE_INFO["edit-meta"]["look"]["v6"]["xedit"]
        self.assertIn("meta", x["palette"]["mix"])
        self.assertEqual((x["family"], x["pinned"], x["intro"]), ("auto", "meta", "director"))
        self.assertIn("META", refs.own_family_line(eng, "edit-meta"))
        undo()
        self.assertEqual(eng.STYLE_INFO["edit-meta"]["look"]["v6"]["xedit"], look["v6"]["xedit"])

    def test_look_without_xedit(self):
        try:
            from xedit import palette as P
            P.available()
        except Exception as e:                                   # noqa: BLE001
            self.skipTest(f"no XEDIT here: {e}")
        self._job("Use the person animations from @meta and the lineups from @roster.")
        eng = FakeEngine({"horizon": {"name": "horizon", "look": {}}})
        undo = refs.apply_xedit(eng, "horizon", self.tmp, "A title", log=lambda *a: None)
        x = eng.STYLE_INFO["horizon"]["look"]["v6"]["xedit"]
        self.assertEqual((x["pace"], x["edit_pace"], x["intro"]), (False, False, "none"))
        self.assertIn("meta", x["palette"]["mix"] + [x["palette"]["family"]])
        undo()
        self.assertNotIn("xedit", eng.STYLE_INFO["horizon"]["look"]["v6"])

    def test_nothing_to_do(self):
        self._job("Focus on the 1980s @nosuchstyle.")
        eng = FakeEngine({"documentary": {"name": "documentary", "look": {}}})
        undo = refs.apply_xedit(eng, "documentary", self.tmp, "t", log=lambda *a: None)
        self.assertIs(undo, refs._noop)
        self.assertEqual(eng.STYLE_INFO["documentary"]["look"], {})


class Engine(unittest.TestCase):
    """make_video's wiring, read from the source (importing make_video is heavy)."""

    @classmethod
    def setUpClass(cls):
        cls.src = (HERE / "make_video.py").read_text(encoding="utf-8")
        cls.auto = (HERE / "autostyle.py").read_text(encoding="utf-8")
        cls.api = (HERE / "studio_api.py").read_text(encoding="utf-8")

    def test_wiring(self):
        s = self.src
        self.assertIn("not_research = _refs_not_research(text, work.parent)", s)
        self.assertIn("+ _REFS_BLOCK", s)
        self.assertEqual(s.count("_refs_prepare(title, job_dir(title, style))"), 2, "run_pipeline + run_custom")
        self.assertIn("_refs_undo = _refs_xedit(style, title, job_dir(title, style))", s)
        self.assertIn("_refs_undo()", s)
        self.assertIn('getattr(engine, "_REFS_LOOK", "")', self.auto)
        for route in ("/api/refs/styles", "/api/refs/photo", "/api/refs/photo/<pid>.jpg", "/api/refs/parse"):
            self.assertIn(f'"{route}"', self.api)


if __name__ == "__main__":
    unittest.main()
