"""Mystery Engine, Movie mode: the row of clips and stills, and a normal film that never hears of it."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


SH = load("mystery_shots", ROOT / "mysteryweb/kit/shots.py")


def row(n, clip=3.5, still=4.0):
    out, t = [], 0.0
    for i in range(n):
        k = SH.ROW[i % 8]
        d = clip if k == "clip" else still
        out.append({"from": round(t, 2), "to": round(t + d, 2), "kind": k, "src": f"s{i}", **({"at": 10.0 * i} if k == "clip" else {})})
        t += d
    return out, t


class Rules(unittest.TestCase):
    def test_the_boss_row(self):
        self.assertEqual(SH.ROW, ("clip", "still", "clip", "clip", "still", "still", "clip", "still"))
        s, t = row(20)
        self.assertEqual(SH.rules(s, t), [])

    def test_a_long_clip(self):
        s, t = row(8, clip=4.0)
        self.assertEqual(SH.rules(s, t), [])
        s, t = row(8, clip=4.2)
        self.assertEqual(len([x for x in SH.rules(s, t) if "4.0 is the most" in x]), 4)

    def test_wrong_place_gap_and_end(self):
        s, t = row(8)
        s[1]["kind"] = "clip"; s[1]["at"] = 500
        self.assertTrue(any("place 2" in x for x in SH.rules(s, t)))
        s, t = row(8)
        self.assertTrue(any("gap" in x for x in SH.rules(s[:3] + s[4:], t)))
        self.assertTrue(any("ends at" in x for x in SH.rules(s, t + 9)))

    def test_one_scene_cut_in_two(self):
        s, t = row(8)
        s[2].update(src="trailer", at=30.0); s[3].update(src="trailer", at=33.5)
        self.assertTrue(any("one long scene" in x for x in SH.rules(s, t)))
        s[3]["at"] = 70.0
        self.assertEqual(SH.rules(s, t), [])

    def test_nonsense(self):
        for bad in (None, [], [1], [{"from": "a", "to": 2}], [{"from": True, "to": 2}], [{"from": 0, "to": float("nan")}]):
            self.assertTrue(SH.rules(bad, 10))


class Runner(unittest.TestCase):
    def made(self, job):
        with mock.patch.object(sys, "path", [str(ROOT / "mysteryweb")] + sys.path):
            R = load("mystery_runner", ROOT / "mysteryweb/runner.py")
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); d = Path(d.name)
        (d / "engine/engine").mkdir(parents=True); (d / "engine/engine/ledger.jsonl").write_text("{}\n")
        jid = "261222-120000-abcd"
        (d / "site/in" / jid).mkdir(parents=True)
        (d / "site/in" / jid / "job.json").write_text(json.dumps({"title": "T", "minutes": 1, "script": "", "identity": "x", **job}))
        for k, v in (("SITE", d / "site"), ("ENGINE", d / "engine")):
            p = mock.patch.object(R.P, k, v); p.start(); self.addCleanup(p.stop)
        f = R.Film(jid)
        with mock.patch.object(R.subprocess, "run"):
            (f.ws / "engine").mkdir(parents=True); f.prepare()
        return R, f

    def test_a_normal_film_is_as_before(self):
        _, f = self.made({})
        self.assertEqual((f.ws / "site/ONLINE.md").read_bytes(), (ROOT / "mysteryweb/kit/ONLINE.md").read_bytes())
        self.assertFalse((f.ws / "site/MOVIE.md").exists() or (f.ws / "site/shots.py").exists())
        self.assertNotIn("mode", json.loads((f.ws / "site/order.json").read_text()))

    def test_a_movie_film_gets_the_page_and_the_check(self):
        R, f = self.made({"mode": "movie"})
        brief = (f.ws / "site/ONLINE.md").read_text(encoding="utf-8")
        self.assertTrue(brief.startswith((ROOT / "mysteryweb/kit/ONLINE.md").read_text(encoding="utf-8")))
        self.assertIn("clip, still, clip, clip, still, still, clip, still", brief)
        self.assertTrue((f.ws / "site/shots.py").exists())
        self.assertEqual(json.loads((f.ws / "site/order.json").read_text())["mode"], "movie")
        self.assertIn("shots.json", f.row_kept(Path("x.mp4")))
        (f.ws / "site/shots.json").write_text("[]")
        for code, want in ((0, ""), (1, "does not say CLEAR")):
            with mock.patch.object(R.subprocess, "run", return_value=subprocess.CompletedProcess([], code, "WRONG x", "")):
                self.assertIn(want, f.row_kept(Path("x.mp4"))) if want else self.assertEqual(f.row_kept(Path("x.mp4")), "")


class Api(unittest.TestCase):
    def test_order(self):
        from mysteryweb import api as A
        with tempfile.TemporaryDirectory() as d, mock.patch.object(A.P, "SITE", Path(d)), \
                mock.patch.object(A, "_identities", return_value=[{"id": "food", "label": "Food"}]):
            script = " ".join(["word"] * 400)
            for sent, kept in ((None, None), ("", None), ("movie", "movie"), ("nonsense", None)):
                r, code = A._order({"title": "A film", "minutes": 5, "identity": "food", "mode": sent, "script": script})
                self.assertEqual(code, 200)
                self.assertEqual(json.loads((Path(d) / "in" / r["id"] / "job.json").read_text()).get("mode"), kept)
                self.assertEqual(A._row(r["id"])["mode"], kept or "")

    def test_movie_has_no_length_the_script_is_the_film(self):
        from mysteryweb import api as A
        with tempfile.TemporaryDirectory() as d, mock.patch.object(A.P, "SITE", Path(d)), \
                mock.patch.object(A, "_identities", return_value=[{"id": "food", "label": "Food"}]):
            job = lambda r: json.loads((Path(d) / "in" / r["id"] / "job.json").read_text())
            # a 30-minute script: no length is asked for, none of the picker's lengths is forced on it
            r, code = A._order({"title": "A film", "identity": "food", "mode": "movie", "script": " ".join(["word"] * 4680)})
            self.assertEqual(code, 200)
            self.assertEqual((job(r)["minutes"], job(r)["length"]), (30, "script"))
            # a length sent anyway is ignored
            r, code = A._order({"title": "A film", "identity": "food", "mode": "movie", "minutes": 2, "script": " ".join(["w"] * 400)})
            self.assertEqual((code, job(r)["minutes"]), (200, 3))
            # no script, or only a link: refused
            for script in ("", "a few words", "https://docs.google.com/document/d/x/edit"):
                _, code = A._order({"title": "A film", "identity": "food", "mode": "movie", "script": script})
                self.assertEqual(code, 400)
            # a normal film still needs one of the lengths
            self.assertEqual(A._order({"title": "A film", "identity": "food", "minutes": 7})[1], 400)
            self.assertNotIn("length", job(A._order({"title": "A film", "identity": "food", "minutes": 5})[0]))


class WholeScript(Runner):
    SCRIPT = " ".join(["word"] * 1000)

    def test_order_and_brief_say_the_whole_script(self):
        R, f = self.made({"mode": "movie", "length": "script", "minutes": 7, "script": self.SCRIPT})
        self.assertTrue(f.whole)
        self.assertEqual(json.loads((f.ws / "site/order.json").read_text())["length"], "script")
        self.assertIn("Length — the whole script", (f.ws / "site/ONLINE.md").read_text(encoding="utf-8"))
        self.assertEqual(f.max_s, R.SITTING_MAX_S)                       # 7 minutes of film: the usual nine hours
        _, g = self.made({"mode": "movie", "length": "script", "minutes": 60, "script": self.SCRIPT})
        self.assertEqual(g.max_s, 60 * R.SITTING_S_PER_MIN)              # an hour of film gets more time

    def test_a_cut_narration_is_sent_back(self):
        _, f = self.made({"mode": "movie", "length": "script", "minutes": 7, "script": self.SCRIPT})
        n = f.ws / "n.txt"
        n.write_text(" ".join(["word"] * 600) + " [CLIP: Joe: " + "x " * 400 + "]")
        self.assertIn("WHOLE given script", f.script_whole(n))           # the words inside a clip are not narration
        n.write_text(" ".join(["word"] * 950))
        self.assertEqual(f.script_whole(n), "")

    def test_an_older_movie_order_keeps_its_length(self):
        _, f = self.made({"mode": "movie", "minutes": 5, "script": self.SCRIPT})
        self.assertFalse(f.whole)
        self.assertNotIn("length", json.loads((f.ws / "site/order.json").read_text()))


class Broker(unittest.TestCase):
    def test_a_long_script_gets_a_voice_budget_to_match(self):
        from mysteryweb import broker as B
        with tempfile.TemporaryDirectory() as d, mock.patch.object(B.P, "SITE", Path(d)):
            for jid, job, spent, ok in (("a", {"length": "script", "script": "x" * 60_000}, 170_000, True),
                                        ("b", {"length": "script", "script": "x" * 60_000}, 181_000, False),
                                        ("c", {"mode": "movie", "script": "x" * 60_000}, 89_000, False)):
                (Path(d) / "in" / jid).mkdir(parents=True); (Path(d) / "drop" / jid).mkdir(parents=True)
                (Path(d) / "in" / jid / "job.json").write_text(json.dumps(job))
                (Path(d) / "drop" / jid / "spent.json").write_text(json.dumps({"chars": spent}))
                fake = mock.MagicMock()
                with mock.patch.dict(sys.modules, {"ai84": fake, "make_video": mock.MagicMock(_audio_dur=lambda p: 1.0)}):
                    if ok:
                        self.assertEqual(B.voice(jid, "t1", {"text": "y" * 5000})["file"], "t1.mp3")
                    else:
                        with self.assertRaises(ValueError):
                            B.voice(jid, "t1", {"text": "y" * 5000})


if __name__ == "__main__":
    unittest.main()
