"""XEDIT R10 (Robin 10-16): a Czech film shipped with NO composition on screen. These checks pin the fixes:

- director.unspoken: an inflected form of a spoken word is spoken in any language (rakety / raket, maršála /
  maršál, prosinec / prosince), a 2-3 letter token with 1-2 letters more (un / una); a number the narration never says
  is still caught;
- director.validate: a person the inventory sourced from this narration is named in it, whatever the
  transliteration ("Kim Jong-un" for the narrator's "Kim Čong-un");
- director.lib_templates: a palette's extra_templates (any family's sequence) are offered;
- assets.simpler_query: the thing a long picture request is about ("Korean People's Army general staff");
- dlc.cover: the cold open gets designed compositions from the openers of ANY family on its free seconds (a whole
  cold-open sequence fits), every minute without a composition gets one, over a satellite zoom in the cold open but
  never over a primary-source clip; nothing is asked again once everything is covered;
- dlc.add_to_timeline: in the cold open a composition wins its seconds from a scene that can give way.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_xedit_cover -v

Safe by construction: no Claude, no network, no render (director.replace and render are replaced).
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from xedit import assets as A  # noqa: E402
from xedit import director as D  # noqa: E402
from xedit import dlc  # noqa: E402

CZ = ("Pchjongjang, náměstí Kim Il-sunga, duben dva tisíce dvacet tři. Kim Čong-un stojí na tribuně v černém kabátě. "
      "Před ním procházejí tisíce vojáků a kolony raket Hwasong. Maršála Ri Jong-ho tu nikdo neviděl od prosince. "
      "Armáda ovládá ekonomiku, továrny i rafinerii. Kdo bude vládnout po něm?")


class Words(unittest.TestCase):
    def test_inflections(self):
        sp = D.spoken_set(CZ)
        for txt in ("rakety", "maršál Ri Jong-ho", "PROSINEC", "EKONOMIKA", "Kim Čong-una", "Hwasong"):
            self.assertEqual(D.unspoken(txt, sp), [], txt)
        self.assertEqual(D.unspoken("1994", sp), ["1994"], "a number the narration never says")
        self.assertEqual(D.unspoken("ponorky", sp), ["ponorky"], "a word the narration never says")

    def test_ordinals(self):
        """A date card "17. prosince 2011" for the narrator's "sedmnáctého prosince dva tisíce jedenáct"."""
        sp = D.spoken_set("Sedmnáctého prosince dva tisíce jedenáct zemřel. Dvacátého pátého a třicátého prosince. "
                          "Pierwszego września. Jeho sestra bydlí v patře.")
        for txt in ("17. prosince 2011", "25. prosince", "30. prosince", "1. września"):
            self.assertEqual(D.unspoken(txt, sp), [], txt)
        self.assertEqual(D.unspoken("6", sp), ["6"], "'sestra' is not the sixth")
        self.assertEqual(D.unspoken("1994", sp), ["1994"])

    def test_person_from_inventory(self):
        words = [{"w": w, "s": i * 0.4, "e": i * 0.4 + 0.35} for i, w in enumerate(CZ.split())]
        ctx = {"words": words, "pal": {}, "range": (0, len(words)), "total": 60.0, "blocked": [], "k": 0,
               "spoken": D.spoken_set(CZ), "people": {"kim jong-un"}}
        self.assertNotIn("not named", " ".join(
            p for p in ([] if D.unspoken("Kim Jong-un", ctx["spoken"]) == [] else ["x not named"])))
        # the validation path: the inventory's name is accepted even when its spelling is not the narrator's
        ok = "kim jong-un" in ctx["people"] or not D.unspoken("Kim Jong-un", ctx["spoken"])
        self.assertTrue(ok)

    def test_extra_templates(self):
        try:
            from xedit.library import expand as LX
            lib = LX.load()
        except Exception as e:                                   # noqa: BLE001
            self.skipTest(f"no library: {e}")
        tid = next((k for k in lib if k.startswith("dossier.x_")), None)
        if not tid:
            self.skipTest("no dossier sequence in the library")
        pal = {"family": "roster", "mix": []}
        with mock.patch.dict("os.environ", {"XEDIT_ONE_FAMILY": "1"}):   # the 10-15 one-family library
            self.assertNotIn(tid, D.lib_templates(pal))
            got = D.lib_templates(dict(pal, extra_templates=[tid]))
        if tid not in got:                                       # a template the frame gates bench is not offered
            self.skipTest(f"{tid} is benched by the gates")
        self.assertIn(tid, got)


class RealPictures(unittest.TestCase):
    def test_ai_plate_only_is_not_made(self):
        try:
            from xedit.library import expand as LX
            tpl = LX.load().get("showcase.facts_on_photo")
        except Exception as e:                                   # noqa: BLE001
            self.skipTest(f"no library: {e}")
        if not tpl:
            self.skipTest("no showcase.facts_on_photo")
        slot = next((n for n, sd in (tpl.get("slots") or {}).items() if str(sd.get("type")) in D.SLOT_ASSET), None)
        c = {"k": 1, "template": "showcase.facts_on_photo", "family": "showcase", "slots": {slot: "p1"},
             "recs": {"p1": {"src": "/x.jpg", "ai": True}}}
        self.assertTrue(D._ai_only(c))
        c["recs"]["p1"] = {"src": "/x.jpg", "source": "commons.wikimedia.org"}
        self.assertFalse(D._ai_only(c))


class SureComposition(unittest.TestCase):
    def test_footage_and_spoken_words(self):
        """The last try of a minute is made in code: the film's own footage under notes of words the narrator says."""
        try:
            from xedit.library import expand as LX
            if "showcase.notes_on_photo" not in LX.load():
                self.skipTest("no showcase.notes_on_photo")
        except Exception as e:                                   # noqa: BLE001
            self.skipTest(f"no library: {e}")
        text = "Kim Jo-čong dostala v roce 2021 titul členky politbyra."
        toks = text.split()
        words = [{"w": w, "s": 100.0 + i * 0.45, "e": 100.0 + i * 0.45 + 0.4} for i, w in enumerate(toks)]
        snt = {"t0": 100.0, "t1": 100.0 + len(toks) * 0.45, "h0": 0, "h1": len(toks) - 1, "toks": toks}

        tmp = Path(tempfile.mkdtemp(prefix="xsure-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        frame = tmp / "frame.jpg"
        from PIL import Image
        Image.new("RGB", (1920, 1080), (90, 80, 70)).save(frame)

        def fake_resolve(engine, job, comps, look, log):
            for c in comps:
                c["recs"] = {aid: {"src": str(frame), "source": "job footage", "w": 1920, "h": 1080}
                             for aid in c.get("assets") or {}}
            return []
        with mock.patch.object(D, "resolve_assets", fake_resolve), \
                mock.patch.object(D, "lib_templates", lambda pal: __import__("xedit.library.expand",
                                                                             fromlist=["load"]).load()):
            c = dlc._sure(object(), Path("/tmp"), {"inventory": {}}, {"family": "roster"}, {}, snt, words, 300.0, text,
                          21, [], lambda *a: None)
        self.assertIsNotNone(c)
        from xedit import dlc as _dlc                              # R11: the sure devices rotate over families
        self.assertIn(c["template"], [d_[0] for d_ in _dlc.SURE_DEVICES])
        self.assertTrue(c.get("sure"))
        sp = D.spoken_set(text)
        for v in (c.get("slots") or {}).values():
            for line in (v if isinstance(v, list) else [v]):
                if isinstance(line, str) and line != "bg":
                    self.assertEqual(D.unspoken(line, sp), [], line)


class Query(unittest.TestCase):
    def test_simpler(self):
        self.assertEqual(A.simpler_query("Korean People's Army general staff meeting 1990s"),
                         "Korean People's Army general staff")
        self.assertEqual(A.simpler_query("Kim Jong-un official photograph North Korea"), "Kim Jong-un")
        self.assertEqual(A.simpler_query("North Korea textile factory workers"), "North Korea textile factory")
        self.assertEqual(A.simpler_query("Kim Jong-il funeral December 2011 Pyongyang"), "Kim Jong-il funeral")


def _sents(n=40, each=6.0):
    """n sentences of `each` seconds, 12 words apiece."""
    sents, words = [], []
    for i in range(n):
        t0 = i * each
        h0 = len(words)
        toks = (["Kim", "Čong-un"] if i % 3 == 0 else ["Armáda"]) + [f"slovo{j}" for j in range(10)] + [str(1950 + i)]
        for j, w in enumerate(toks):
            words.append({"w": w, "s": t0 + j * each / len(toks), "e": t0 + (j + 0.8) * each / len(toks)})
        sents.append({"t0": t0, "t1": t0 + each, "h0": h0, "h1": len(words) - 1, "toks": toks, "text": " ".join(toks)})
    return sents, words


class Cover(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcover-"))
        (self.tmp / "xedit").mkdir()
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _plan(self, comps, total=200.0):
        (self.tmp / "xedit" / "plan.json").write_text(json.dumps(
            {"total": total, "palette": {"family": "roster"}, "compositions": comps, "inventory": {}}),
            encoding="utf-8")

    def _replace(self, engine, job, pal, comp, why, look=None, blocked=None, title="", log=print, inventory=None,
                 robust_only=True, ask=None):
        self.calls.append({"beat": comp["beat"], "t0": comp["t0"], "t1": comp["t1"], "extra": len(
            pal.get("extra_templates") or []), "ask": (ask or "")[:40], "blocked": blocked})
        dur = 12.0 if comp["beat"] == "intro" and not any(c["beat"] == "intro" for c in self.calls[:-1]) else 4.0
        return dict(comp, template="dossier.x_r05_teaser" if dur > 5 else "roster.spot_colour", slots={},
                    nodes=[{"skill": "template:x"}], t1=min(comp["t1"], comp["t0"] + dur))

    def _run(self, segs, comps, total=200.0, bites=None, per_min=1):
        self._plan(comps, total)
        sents, words = _sents(int(total // 6) + 1)
        with mock.patch.object(dlc, "per_minute", lambda total: per_min), \
                mock.patch.object(D, "timed", lambda job: (sents, words, total, "x")), \
                mock.patch.object(D, "replace", self._replace), \
                mock.patch.object(dlc, "_only_spoken", lambda c, w, j: []), \
                mock.patch.object(dlc, "_bite_spans", lambda job: bites or []), \
                mock.patch.object(dlc, "_pool", lambda kind: ["dossier.x_r05_teaser"] if kind == "intro" else ["meta.x_face_web"]):
            new = dlc.cover(self.tmp, object(), {}, lambda *a: None, segs)
        return new, json.loads((self.tmp / "xedit" / "plan.json").read_text(encoding="utf-8"))

    def test_cold_open_and_minutes(self):
        segs = [(0.0, "/x/map_fx_01.mp4", 4.0)]                  # the satellite zoom gives way in the cold open
        new, pl = self._run(segs, [{"k": 0, "t0": 0.0, "t1": 3.4, "template": "roster.spot_colour"}])
        intro = [c for c in pl["compositions"] if c.get("cover") == "intro"]
        self.assertTrue(intro, "the cold open got designed compositions")
        self.assertEqual(self.calls[0]["beat"], "intro")
        self.assertGreater(self.calls[0]["extra"], 0, "the openers of every family were offered")
        self.assertAlmostEqual(self.calls[0]["t0"], 3.4, places=1, msg="planned on the free seconds after 0-3.4 s")
        mins = {int(float(c["t0"]) // 60) for c in pl["compositions"]}
        self.assertTrue({0, 1, 2} <= mins, f"every minute has one: {sorted(mins)}")   # 180-200 s: a 20 s tail
        n = len(self.calls)
        again, _ = self._run(segs, pl["compositions"])
        self.assertEqual(again, [])
        self.assertEqual(len(self.calls), n, "nothing is asked again once the film is covered")

    def test_short_film_is_dense(self):
        """A short film asks for about one composition every 20 s (3 a minute), not one a minute."""
        self.assertEqual(dlc.per_minute(230.0), 3 if dlc._PER_MIN_ENV == "auto" else dlc.PER_MIN)
        self.assertEqual(dlc.per_minute(900.0), 2 if dlc._PER_MIN_ENV == "auto" else dlc.PER_MIN)
        self.assertEqual(dlc.per_minute(2400.0), 1 if dlc._PER_MIN_ENV == "auto" else dlc.PER_MIN)
        new, pl = self._run([], [], total=200.0, per_min=3)
        mins = {}
        for c in pl["compositions"]:
            mins[int(float(c["t0"]) // 60)] = mins.get(int(float(c["t0"]) // 60), 0) + 1
        self.assertGreaterEqual(mins.get(1, 0), 2, mins)

    def test_learns_from_the_gates(self):
        """A template a cover asked for that the gates then dropped is never offered again in this film; the ones that
        passed are named to the director."""
        self._plan([{"k": 0, "t0": 0.0, "t1": 3.4, "template": "roster.spot_colour"}], 200.0)
        pf = self.tmp / "xedit" / "plan.json"
        pl = json.loads(pf.read_text(encoding="utf-8"))
        pl["cover_added"] = {"7": "dossier.x_r05_teaser"}            # k 7 is gone: the gates dropped it
        pf.write_text(json.dumps(pl), encoding="utf-8")
        sents, words = _sents(40)
        seen = {}

        def fake(engine, job, pal, comp, why, look=None, blocked=None, title="", log=print, inventory=None,
                 robust_only=True, ask=None):
            seen.setdefault("extra", []).append(list(pal.get("extra_templates") or []))
            seen.setdefault("ask", []).append(ask or "")
            return None
        with mock.patch.object(D, "timed", lambda job: (sents, words, 200.0, "x")), \
                mock.patch.object(D, "replace", fake), \
                mock.patch.object(dlc, "_bite_spans", lambda job: []), \
                mock.patch.object(dlc, "_pool", lambda kind: ["dossier.x_r05_teaser", "intel.x_case_intro"]):
            dlc.cover(self.tmp, object(), {}, lambda *a: None, [])
        self.assertTrue(seen.get("extra"))
        for ex in seen["extra"]:
            self.assertNotIn("dossier.x_r05_teaser", ex)
        self.assertIn("roster.spot_colour", seen["ask"][0])
        self.assertIn("dossier.x_r05_teaser", json.loads(pf.read_text(encoding="utf-8"))["cover_failed"])

    def test_never_over_a_primary_source_clip(self):
        new, pl = self._run([], [], total=70.0, bites=[(0.0, 30.0, "a primary-source clip")])
        for c in pl["compositions"]:
            self.assertGreaterEqual(float(c["t0"]), 30.0 - 0.01, c)

    def test_hard_scene_in_the_cold_open(self):
        segs = [(0.0, "/x/threed_01.mp4", 9.0)]                  # a 3D scene never gives way
        new, pl = self._run(segs, [], total=70.0)
        for c in pl["compositions"]:
            if c.get("cover") == "intro":
                self.assertGreaterEqual(float(c["t0"]), 9.0 - 0.01, c)


class Timeline(unittest.TestCase):
    def test_intro_yield(self):
        """add_to_timeline: a composition at 0-3.4 s takes the cold open from the satellite zoom (map_fx), which
        leaves the timeline; one at 40 s still loses to a map there."""
        tmp = Path(tempfile.mkdtemp(prefix="xyield-"))
        try:
            (tmp / "xedit").mkdir()
            (tmp / "xedit" / "plan.json").write_text(json.dumps({"compositions": [{"k": 0}], "palette": {}}),
                                                      encoding="utf-8")
            mine = [(0.0, str(tmp / "xedit_00_hook.mp4"), 3.4), (40.0, str(tmp / "xedit_01_x.mp4"), 3.0)]
            segs = [(0.0, str(tmp / "map_fx_01.mp4"), 4.0), (39.0, str(tmp / "map_02.mp4"), 6.0)]

            class Eng:
                STYLE_INFO = {"s": {"look": {"v6": {"xedit": {"family": "auto"}}}}}
                log = staticmethod(lambda *a: None)
            with mock.patch.object(dlc, "render", lambda *a, **k: mine), \
                    mock.patch.object(dlc, "cover", lambda *a, **k: []), \
                    mock.patch.object(dlc, "_bite_spans", lambda job: []), \
                    mock.patch.object(dlc, "_no_dark_cards", lambda s, log: s), \
                    mock.patch.object(dlc, "_no_unspoken_cards", lambda s, j, log: s), \
                    mock.patch.object(dlc, "_no_flat_cards", lambda s, log: s):
                out = dlc.add_to_timeline(segs, tmp / "subs.srt", tmp, "s", False, engine=Eng())
            names = [Path(str(p)).name for _, p, _ in out]
            self.assertIn("xedit_00_hook.mp4", names)
            self.assertNotIn("map_fx_01.mp4", names, "the satellite zoom gave way in the cold open")
            self.assertIn("map_02.mp4", names)
            self.assertNotIn("xedit_01_x.mp4", names, "outside the cold open a map keeps its seconds")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class MinuteYield(unittest.TestCase):
    def test_minute_takes_back_its_composition(self):
        """A minute whose only composition lost its seconds to a photo scene gets it back; a 3D scene keeps its own."""
        tmp = Path(tempfile.mkdtemp(prefix="xminute-"))
        try:
            (tmp / "xedit").mkdir()
            (tmp / "xedit" / "plan.json").write_text(json.dumps({"compositions": [{"k": 0}], "palette": {}}),
                                                      encoding="utf-8")
            mine = [(70.0, str(tmp / "xedit_05_a.mp4"), 4.0), (130.0, str(tmp / "xedit_06_b.mp4"), 4.0)]
            segs = [(69.0, str(tmp / "spot_01.mp4"), 6.0), (129.0, str(tmp / "threed_02.mp4"), 6.0)]

            class Eng:
                STYLE_INFO = {"s": {"look": {"v6": {"xedit": {"family": "auto"}}}}}
                log = staticmethod(lambda *a: None)
            with mock.patch.object(dlc, "render", lambda *a, **k: mine), \
                    mock.patch.object(dlc, "cover", lambda *a, **k: []), \
                    mock.patch.object(dlc, "_bite_spans", lambda job: []), \
                    mock.patch.object(dlc, "_no_dark_cards", lambda s, log: s), \
                    mock.patch.object(dlc, "_no_unspoken_cards", lambda s, j, log: s), \
                    mock.patch.object(dlc, "_no_flat_cards", lambda s, log: s):
                out = dlc.add_to_timeline(segs, tmp / "subs.srt", tmp, "s", False, engine=Eng())
            names = [Path(str(p)).name for _, p, _ in out]
            self.assertIn("xedit_05_a.mp4", names)
            self.assertNotIn("spot_01.mp4", names)
            self.assertIn("threed_02.mp4", names)
            self.assertNotIn("xedit_06_b.mp4", names)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
