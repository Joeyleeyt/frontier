"""Logo intro (logointro/, Robin 10-21: "pojďme přidat funkci, že si lidi budou moct udělat logo intro").

- prep: a transparent logo keeps its alpha, a logo on a flat background is keyed, a photo-like logo becomes a rounded
  badge, a name alone becomes a wordmark (two lines when long); the field is signed (ink negative), the outline clock and
  the reveal clock stay in range, islands are ordered left to right, the title is drawn only when asked;
- sound: with no kit every cue is synthesised; an impact's attack lands on its cue (peak alignment), a riser
  ends on its cue, the mix is mastered near -14 LUFS and as long as the picture;
- choose: the run's own logo_intro wins (false = none), then the channel's choice, then the style's (use.json);
- join: the intro goes in front by stream copy when the parameter sets match (VideoToolbox film on a Mac, x264 film
  rebuilt from its SEI), durations add up and the junction decodes; chapters move by the intro (0:00 stays);
- prepend: joins once — a second call on the same file does nothing;
- vibe (Robin 10-21 "podle topicu… podle vibu"): dark true crime / political scandal → neon or glitch or the metal chapter
  first; a brand / business channel → the globe first; history → the chapter title; how a style is made ("YouTube
  footage", "AI pictures") is not its topic; a channel about several countries keeps the globe among its top five;
- api (logointro_api): the variants and a style's brand, refusals (no logo and no name, a wrong file type), files only
  by a safe name, "use for every video" on and off;
- render (skipped with LOGOINTRO_SKIP_RENDER=1): every variant draws a frame of its hold that is neither black nor flat.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_logointro -v

No network, no Claude; ffmpeg on synthetic clips, Chromium for the render test.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from logointro import VARIANTS, hook, prep, sound  # noqa: E402

FONT = HERE / "assets" / "fonts" / "Inter-Bold.ttf"


def _logo_png(path: Path, bg=None) -> Path:
    """'AB' + a ring: three shapes, left to right."""
    im = Image.new("RGBA", (900, 420), bg or (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(str(FONT), 300) if FONT.exists() else ImageFont.load_default()
    d.text((40, 40), "AB", font=f, fill=(255, 255, 255, 255))
    d.ellipse((620, 80, 860, 320), outline=(220, 40, 40, 255), width=40)
    im.save(path)
    return path


def _clip(path: Path, dur: float, enc: list, freq=440) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=1920x1080:rate=30:duration={dur}",
                    "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}", *enc,
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-shortest", str(path)], check=True)
    return path


class Prep(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_transparent_logo_and_field(self):
        rgba = prep.load(_logo_png(self.tmp / "l.png"))
        self.assertLess(rgba[..., 3].min(), 10)
        m = prep.build(rgba, self.tmp / "w", title="Two Shapes")
        self.assertGreaterEqual(m["islands"], 3)
        self.assertGreater(m["outlines"], 3)
        f = np.fromfile(self.tmp / "w" / "field.f16", np.float16).reshape(m["field_h"], m["field_w"], 4).astype(np.float32)
        self.assertLess(f[..., 0].min(), 0)                       # inside the ink is negative
        self.assertGreater(f[..., 0].max(), 0.3)                  # the padding reaches far outside
        near = np.abs(f[..., 0]) < 0.02
        self.assertTrue(((f[..., 1][near] >= 0) & (f[..., 1][near] <= 1.0)).all())      # outline position 0..1
        self.assertTrue(((f[..., 3][near] >= 0) & (f[..., 3][near] < 1.5)).all())       # reveal clock
        xs = [i["cx"] for i in m["islands_list"]]
        self.assertEqual(xs, sorted(xs))                          # islands left to right
        self.assertTrue((self.tmp / "w" / "title.png").exists())
        self.assertIn("title_on", m)
        self.assertLess(m["sd_min"], 0)

    def test_flat_background_is_keyed(self):
        p = _logo_png(self.tmp / "l.jpg".replace(".jpg", ".png"), bg=(20, 20, 24, 255))
        Image.open(p).convert("RGB").save(self.tmp / "l.jpg", quality=95)
        rgba = prep.load(self.tmp / "l.jpg")
        self.assertLess(rgba[..., 3].min(), 10)
        self.assertGreater(rgba[..., 3].max(), 240)

    def test_photo_becomes_badge(self):
        noise = (np.random.default_rng(3).random((300, 300, 3)) * 255).astype(np.uint8)
        Image.fromarray(noise).save(self.tmp / "p.png")
        rgba = prep.load(self.tmp / "p.png")
        self.assertEqual(rgba[0, 0, 3], 0)                        # rounded corner
        self.assertEqual(rgba[150, 150, 3], 255)

    def test_name_only_wordmark(self):
        rgba = prep.load(None, {"display_file": "Inter-Bold.ttf", "ink": "#ffffff"}, name="The Lost Teachings Of Old")
        h, w = rgba.shape[:2]
        self.assertGreater(w / h, 1.2)
        self.assertLess(w / h, 4.5)                               # two lines, not one long strip
        self.assertGreater(rgba[..., 3].mean(), 5)


class Sound(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _env(self, wav: Path):
        x = sound._read_wav(wav).mean(axis=1)
        h = int(sound.SR * 0.05)
        e = np.array([np.sqrt(np.mean(x[i:i + h] ** 2)) for i in range(0, len(x) - h, h)])
        return x, e

    def test_impact_peaks_on_its_cue(self):
        out = self.tmp / "m.wav"
        r = sound.mix([{"t": 1.0, "kind": "impact", "gain": -4}, {"t": 0.0, "kind": "room", "dur": 3.0, "gain": -26}],
                      3.0, out, kit={})
        self.assertEqual(r["kit_files"], 0)
        x, e = self._env(out)
        hit = int(np.argmax(e > e.max() * 0.5)) * 0.05                 # the attack: the first window at half the peak
        self.assertAlmostEqual(hit, 1.0, delta=0.08)
        self.assertLess(e[int(0.85 / 0.05)], e.max() * 0.2)              # nothing loud before it
        self.assertAlmostEqual(len(x) / sound.SR, 3.05, delta=0.1)

    def test_riser_ends_on_its_cue(self):
        out = self.tmp / "r.wav"
        sound.mix([{"t": 2.0, "kind": "riser_to", "dur": 1.5, "gain": -8}], 3.0, out, kit={})
        _, e = self._env(out)
        self.assertGreater(e[int(1.9 / 0.05)], e[int(0.9 / 0.05)] * 2)       # louder near the end of the build
        self.assertLess(e[int(2.6 / 0.05)], e[int(1.9 / 0.05)])              # and it is over after the cue

    def test_master_level(self):
        out = self.tmp / "l.wav"
        sound.mix([{"t": 0.5, "kind": "whoosh_deep", "gain": -8}, {"t": 1.2, "kind": "impact", "gain": -4},
                   {"t": 1.2, "kind": "tail", "dur": 3.0, "gain": -20}], 4.0, out, kit={})
        r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(out), "-af", "ebur128", "-f", "null", "-"],
                           capture_output=True, text=True)
        line = [ln for ln in r.stderr.splitlines() if ln.strip().startswith("I:")][-1]
        self.assertAlmostEqual(float(line.split()[1]), -14.0, delta=2.5)


class Choose(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = self.tmp / "store"
        self.p = mock.patch.object(hook, "STORE", self.store)
        self.p.start()
        self.job = self.tmp / "job"
        self.job.mkdir()
        self.a, self.b = self.tmp / "a.mp4", self.tmp / "b.mp4"
        self.a.write_bytes(b"x")
        self.b.write_bytes(b"x")

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _spec(self, **kw):
        (self.job / "run_spec.json").write_text(json.dumps(kw))

    def test_order(self):
        self._spec(channel="@me")
        self.assertEqual(hook.choose(self.job, "documentary"), {})
        hook.set_use("style:documentary", str(self.a))
        self.assertEqual(hook.choose(self.job, "documentary")["file"], str(self.a))
        hook.set_use("channel:@me", str(self.b))
        self.assertEqual(hook.choose(self.job, "documentary")["file"], str(self.b))
        self._spec(channel="@me", logo_intro=False)
        self.assertEqual(hook.choose(self.job, "documentary"), {})
        self._spec(channel="@me", logo_intro={"file": str(self.a)})
        self.assertEqual(hook.choose(self.job, "documentary")["why"], "this video")
        hook.set_use("style:documentary", "")
        self.assertNotIn("style:documentary", hook.use_table())


class Join(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.intro = _clip(cls.tmp / "intro_src.mp4", 3.0, ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "22"], 880)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _check(self, film: Path):
        out = self.tmp / f"joined_{film.name}"
        r = hook.join(self.intro, film, out)
        self.assertEqual(r["mode"], "copy")
        self.assertAlmostEqual(hook._probe(out)["dur"], hook._probe(film)["dur"] + r["dur"], delta=0.35)
        self.assertTrue(hook._decodes(out, r["dur"] - 1.0, 3.0))
        self.assertEqual(hook._params(out), hook._params(film))   # the file's one avcC is the film's own

    def test_x264_film(self):
        self._check(_clip(self.tmp / "x264.mp4", 6.0, ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]))

    @unittest.skipUnless(sys.platform == "darwin", "VideoToolbox is a Mac encoder")
    def test_videotoolbox_film(self):
        self._check(_clip(self.tmp / "vt.mp4", 6.0, ["-c:v", "h264_videotoolbox", "-q:v", "85"]))

    def test_chapters_move(self):
        job = self.tmp / "job_ch"
        job.mkdir(exist_ok=True)
        (job / "youtube.txt").write_text("Text\n\nCHAPTERS\n0:00 Cold open\n1:05 Two\n59:58 Three\n\nTAGS\na, b\n")
        (job / "youtube.json").write_text(json.dumps({"chapters": [{"at": "0:00", "seconds": 0, "title": "a"},
                                                                    {"at": "1:05", "seconds": 65, "title": "b"}]}))
        self.assertEqual(hook.shift_chapters(job, 6.4), 2)
        txt = (job / "youtube.txt").read_text()
        self.assertIn("0:00 Cold open", txt)
        self.assertIn("1:11 Two", txt)
        self.assertIn("1:00:04 Three", txt)
        self.assertIn("TAGS\na, b", txt)
        self.assertEqual(json.loads((job / "youtube.json").read_text())["chapters"][1]["seconds"], 71.4)

    def test_prepend_once(self):
        job = self.tmp / "job_pp"
        job.mkdir(exist_ok=True)
        final = _clip(job / "video.mp4", 5.0, ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"])
        (job / "run_spec.json").write_text(json.dumps({"logo_intro": {"file": str(self.intro)}}))
        d0 = hook._probe(final)["dur"]
        self.assertIsNotNone(hook.prepend(None, job, final, "documentary"))
        d1 = hook._probe(final)["dur"]
        self.assertAlmostEqual(d1, d0 + 3.0, delta=0.35)
        self.assertIsNone(hook.prepend(None, job, final, "documentary"))
        self.assertAlmostEqual(hook._probe(final)["dur"], d1, delta=0.01)
        self.assertEqual(json.loads((job / "logo_intro.json").read_text())["mode"], "copy")


class Vibe(unittest.TestCase):
    def _r(self, style="", niche="", titles=()):
        from logointro import vibe
        return vibe.rules(vibe.read(style, niche, list(titles)))

    def test_robins_examples(self):
        crime = self._r(niche="true crime and political scandals: murders, corruption, ministers, cover-ups")
        self.assertEqual(crime["vibe"], "dark_crime")
        self.assertTrue({"neon", "glitch"} & set(crime["ranked"][:2]))
        brand = self._r(niche="the story of big brands and companies: McDonald's, Coca-Cola, Nike")
        self.assertEqual(brand["ranked"][0], "globe")
        hist = self._r(niche="české dějiny a války, bitvy, říše a zločiny minulého století")
        self.assertEqual(hist["ranked"][0], "chapter")

    def test_craft_words_are_not_the_topic(self):
        r = self._r(niche="", titles=[])
        info_only = self._r(style="", niche="real YouTube footage of the events, AI pictures, map animations")
        self.assertNotEqual(info_only["vibe"], "tech")
        self.assertIn("chapter", r["ranked"][:3])                      # nothing to go on: the documentary default

    def test_countries_keep_the_globe(self):
        r = self._r(niche="dokumenty o krajach: Korea Północna, Turkmenistan, Erytrea, Białoruś")
        self.assertIn("globe", r["ranked"][:5])

    def test_titles_count(self):
        r = self._r(niche="", titles=["The Hacker Who Broke the Bank", "Inside the Cyber War", "How AI Fooled Everyone"])
        self.assertEqual(r["vibe"], "tech")
        self.assertEqual(r["ranked"][0], "glitch")


class Api(unittest.TestCase):
    def setUp(self):
        from flask import Flask
        import logointro_api as A
        self.A = A
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(A, "SETS", self.tmp / "sets"), mock.patch.object(hook, "STORE", self.tmp)]
        for p in self.patches:
            p.start()
        app = Flask(__name__)
        A.register(app)
        self.c = app.test_client()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _done_set(self, sid="261021-120000-abcd"):
        out = self.tmp / "sets" / sid / "out"
        out.mkdir(parents=True)
        (out / "x_neon.mp4").write_bytes(b"\x00" * 64)
        (out / "intros.json").write_text(json.dumps([{"variant": "neon", "mp4": str(out / "x_neon.mp4"), "dur": 5.5}]))
        (out.parent / "set.json").write_text(json.dumps({"id": sid, "name": "X", "style": "documentary",
                                                          "variants": ["neon"], "status": "done"}))
        return sid

    def test_catalogue_and_brand(self):
        self.assertEqual(len(self.c.get("/api/logointro/variants").get_json()["variants"]), len(VARIANTS))
        b = self.c.get("/api/logointro/brand?style=documentary").get_json()["brand"]
        self.assertTrue(b["accent"].startswith("#"))

    def test_refusals(self):
        r = self.c.post("/api/logointro/sets", json={})
        self.assertEqual(r.status_code, 400)
        import io
        r = self.c.post("/api/logointro/sets", data={"logo": (io.BytesIO(b"x"), "logo.exe")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(any((self.tmp / "sets").glob("*")) if (self.tmp / "sets").exists() else False)

    def test_files_and_use(self):
        sid = self._done_set()
        r = self.c.get(f"/api/logointro/file/{sid}/x_neon.mp4")
        self.assertEqual(r.status_code, 200)
        r.close()
        self.assertEqual(self.c.get(f"/api/logointro/file/{sid}/..%2Fset.json").status_code, 404)
        self.assertEqual(self.c.get("/api/logointro/file/../x_neon.mp4").status_code, 404)
        self.assertEqual(self.c.post("/api/logointro/use", json={"set": sid, "variant": "neon"}).status_code, 400)
        u = self.c.post("/api/logointro/use", json={"set": sid, "variant": "neon", "style": "documentary"}).get_json()
        self.assertTrue(u["use"]["style:documentary"]["file"].endswith("x_neon.mp4"))
        row = self.c.get("/api/logointro/sets").get_json()["sets"][0]
        self.assertEqual(row["status"], "done")
        self.assertEqual(row["results"][0]["used_for"], "style:documentary")
        u = self.c.post("/api/logointro/use", json={"style": "documentary", "on": False}).get_json()
        self.assertEqual(u["use"], {})


@unittest.skipIf(os.environ.get("LOGOINTRO_SKIP_RENDER") == "1", "render test switched off")
class Render(unittest.TestCase):
    def test_every_variant_draws_its_hold(self):
        try:
            import playwright  # noqa: F401
        except ImportError:
            self.skipTest("playwright missing")
        from logointro import render
        import io
        tmp = Path(tempfile.mkdtemp())
        try:
            rgba = prep.load(_logo_png(tmp / "l.png"))
            prep.build(rgba, tmp / "w", title="Two Shapes")
            brand = {"ground": "#101014", "ink": "#f2f2f2", "accent": "#e0453a", "accent2": "#3a6ae0", "glow": "#ffe2c0"}
            for v in VARIANTS:
                with render.Page(tmp / "w", v, brand, {}) as P:
                    info = P.info()
                    self.assertGreater(info["dur"], 3.0)
                    self.assertTrue(info["cues"], v)
                    im = np.asarray(Image.open(io.BytesIO(P.shot(info["dur"] * 0.72, 85))).convert("L")).astype(np.float32)
                self.assertGreater(im.mean(), 4, f"{v}: black frame")
                self.assertGreater(im.std(), 8, f"{v}: flat frame")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
