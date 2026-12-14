"""The sales video (VSL) at the top of an offer's landing page (offer_vsl.py, offer/vsl.js, offer_site.vsl_section, the
Studio's switch through /api/products/<slug>/vsl) — offline: Claude, the voice service, the presenter service and
Chromium are stand-ins; ffmpeg is real (tiny test clips), so the cut, the mux and the exact frame counts are checked.

    cd Frontier && /usr/bin/python3 -m unittest tests.test_offer_vsl -v

Also the fixes the German sample needed on the way: a channel's product keeps its market's currency (offer.from_idea),
finds the channel's own host photo (assets/avatars/mine), and a channel NAME where a link belongs no longer stops
the research step (yt-dlp answers "null").
"""
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import offer as O  # noqa: E402
import offer_vsl as V  # noqa: E402


def _parse_srt_full(text):
    out = []
    for block in text.strip().split("\n\n"):
        ln = [x for x in block.splitlines() if x.strip()]
        if len(ln) < 3:
            continue
        a, b = [x.strip() for x in ln[1].split("-->")]
        ts = lambda s: (lambda h, m, rest: int(h) * 3600 + int(m) * 60 + float(rest.replace(",", ".")))(*s.split(":"))
        out.append((ts(a), ts(b), " ".join(ln[2:])))
    return out


def _engine(root: Path):
    return types.SimpleNamespace(OUTPUT_ROOT=str(root), _parse_srt_full=_parse_srt_full, _word_clock=lambda d, s: {})


def _offer(root: Path, slug="sepp-book", language="German", drawn=(1, 3), lessons=6, currency="eur"):
    """A small built offer: plan, lessons, cover, cards (some with their drawing), two sample pages."""
    f = root / "offers" / slug
    (f / "lessons").mkdir(parents=True, exist_ok=True)
    rows = [{"n": i, "title": f"Rezept {i} Titel"} for i in range(1, lessons + 1)]
    o = {"slug": slug, "language": language, "style": "", "kind": "cookbook",
         "product": {"title": "Das Hofküche Kochbuch", "subtitle": "Alte Bauernküche", "promise": "Vergessene Rezepte",
                     "unit": "Rezept", "units": "Rezepte", "format": "Kochbuch", "kicker": "Vom Kanal Bayerische Hofküche"},
         "persona": {"name": "Sepp Huber", "presenter": "ch-sepp-huber-1b2a", "voice": "warm, slow",
                     "bio": ["Born 1950 on a farm."]},
         "pricing": {"currency": currency, "single": 2700, "guarantee_days": 14},
         "volumes": [{"n": 1, "name": "Band 1", "sections": [
             {"n": 1, "title": "Eintöpfe", "lessons": rows[:3]}, {"n": 2, "title": "Knödel", "lessons": rows[3:]}]}],
         "pages": {"Das Hofküche Kochbuch": 48}}
    O._write_durable(f / "offer.json", json.dumps(o, ensure_ascii=False))
    for r in rows:
        O._write_durable(f / "lessons" / f"{r['n']:03d}.json", json.dumps(r, ensure_ascii=False))
    from PIL import Image
    for sub in ("build/covers", "build/cards", "build/pages", "art", "product"):
        (f / sub).mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (400, 600), "#7a1e1e").save(f / "build" / "covers" / "volume-1.png")
    for r in rows:
        Image.new("RGB", (600, 375), "#e8b84b").save(f / "build" / "cards" / f"{r['n']:03d}.png")
        if r["n"] in drawn:
            Image.new("RGB", (600, 375), "#3b2a1a").save(f / "art" / f"{r['n']:03d}.png")
    for k in (1, 2):
        Image.new("RGB", (408, 528), "#ffffff").save(f / "build" / "pages" / f"p{k}.png")
    (f / "product" / "Das Hofküche Kochbuch.pdf").write_bytes(b"%PDF-1.4 test")
    return slug


GOOD = {
    "headline": "Die alten Rezepte vom Hof, endlich aufgeschrieben",
    "labels": {"ai": "KI-generierter Moderator", "role": "Gastgeber, Bayerische Hofküche", "for": "Für dich, wenn",
               "not": "Nicht für dich, wenn", "days": "Tage", "guarantee": "Geld-zurück-Garantie",
               "once": "Einmal zahlen · PDF · sofort", "button": "Jetzt holen", "below": "Der Button ist unter dem Video",
               "inside": "Was drin ist", "unit": "Rezept", "units": "Rezepte"},
    "scenes": [
        {"beat": "hook", "show": "host", "say": " ".join(["Wort"] * 30)},
        {"beat": "problem", "show": "host", "say": " ".join(["zwei"] * 20)},     # merged with the one before
        {"beat": "answer", "show": "cover", "say": " ".join(["Buch"] * 25)},
        {"beat": "answer", "show": "host", "say": " ".join(["Darum"] * 20)},
        {"beat": "inside", "show": "card", "n": 1, "say": "Rezept eins " + " ".join(["gut"] * 20)},
        {"beat": "inside", "show": "card", "n": 2, "say": "Rezept zwei " + " ".join(["auch"] * 20)},   # no drawing
        {"beat": "who", "show": "fit", "for": ["a", "b", "c", "d"], "not": ["x", "y", "z"], "say": " ".join(["für"] * 25)},
        {"beat": "guarantee", "show": "guarantee", "say": " ".join(["Geld"] * 20)},
        {"beat": "offer", "show": "offer", "say": " ".join(["Preis"] * 25)},
        {"beat": "close", "show": "host", "say": " ".join(["Servus"] * 20)},
    ]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="offer-vsl-"))
        self._eng = O._ENGINE
        O._ENGINE = _engine(self.tmp)
        self._lang = O._LANGUAGE

    def tearDown(self):
        O._ENGINE = self._eng
        O._LANGUAGE = self._lang
        shutil.rmtree(self.tmp, ignore_errors=True)


class Money(unittest.TestCase):
    def test_market_formats(self):
        self.assertEqual(V.money(2700, "eur", "German"), "27 €")
        self.assertEqual(V.money(2950, "eur", "German"), "29,50 €")
        self.assertEqual(V.money(123450, "eur", "German"), "1.234,50 €")
        self.assertEqual(V.money(2900, "usd", "English"), "$29")
        self.assertEqual(V.money(2990, "brl", "Portuguese"), "R$ 29,90")
        self.assertEqual(V.money(9900, "pln", "Polish"), "99 zł")


class Script(Base):
    def test_clean_checks_every_picture(self):
        slug = _offer(self.tmp)
        f = V.facts(slug)
        self.assertEqual([u["n"] for u in f["pieces"] if u["drawn"]], [1, 3], "drawn = card AND its drawing")
        self.assertEqual(f["price"], "27 €")
        got, probs = V.clean_script(GOOD, f, V._have(slug))
        shows = [s["show"] for s in got["scenes"]]
        self.assertEqual(shows[0], "host")
        self.assertEqual(shows.count("host"), 3, "two host scenes in a row became one")
        self.assertIn("Wort", got["scenes"][0]["say"])
        self.assertIn("zwei", got["scenes"][0]["say"])
        self.assertEqual(shows[3], "card")
        self.assertEqual(shows[4], "pages", "a card for a piece without a drawing shows the pages")
        fit = next(s for s in got["scenes"] if s["show"] == "fit")
        self.assertEqual((len(fit["for"]), len(fit["not"])), (3, 2))
        self.assertEqual(got["labels"]["button"], "Jetzt holen")
        self.assertEqual(probs, [])

    def test_shape_problems_are_named(self):
        slug = _offer(self.tmp)
        f = V.facts(slug)
        bad = {"scenes": [{"show": "cover", "say": "kurz"}, {"show": "fit", "say": "auch kurz"}, {"show": "toc", "say": "x"}]}
        got, probs = V.clean_script(bad, f, V._have(slug))
        joined = " ".join(probs)
        bad["scenes"][1]["say"] = " ".join(["lang"] * 40)
        got, probs = V.clean_script(bad, f, V._have(slug))
        joined = " ".join(probs)
        for want in ("first scene", "last scene", "'offer'", "'guarantee'", "words", "'for' lines", "only 3 scenes",
                     "once in the middle", "scene(s) 2 say more than 32 words"):
            self.assertIn(want, joined)
        self.assertEqual(got["labels"]["ai"], "AI-generated host", "missing labels get defaults")

    def test_missing_pictures_fall_back_to_the_host(self):
        slug = _offer(self.tmp)
        shutil.rmtree(O.folder(slug) / "build" / "pages")
        f = V.facts(slug)
        got, _ = V.clean_script({"scenes": [{"show": "host", "say": "a"}, {"show": "holding", "say": "b"},
                                            {"show": "card", "n": 2, "say": "c"}, {"show": "nonsense", "say": "d"}]},
                                f, V._have(slug))
        self.assertEqual([s["show"] for s in got["scenes"]], ["host", "cover", "host"],
                         "no holding photo: the host (joined to the one before); no pages: the cover; unknown: the host")

    def test_script_asks_again_once_and_caches(self):
        slug = _offer(self.tmp)
        calls = []

        def ask(prompt, max_tokens=0, **k):
            calls.append(prompt)
            return {"scenes": [{"show": "cover", "say": "x"}]} if len(calls) == 1 else GOOD
        with mock.patch.object(O, "ask", ask):
            got = V.script(slug)
            again = V.script(slug)
        self.assertEqual(len(calls), 2, "one retry, then cached")
        self.assertIn("YOUR LAST ANSWER BROKE THESE RULES", calls[1])
        self.assertIn("27 €", calls[0], "the price as the market writes it")
        self.assertIn("drawn=true", calls[0])
        self.assertIn("German", calls[0])
        self.assertEqual(got["scenes"], again["scenes"])
        self.assertTrue((V.vdir(slug) / "script.json").is_file())

    def test_honest_rules_are_in_the_prompt(self):
        for rule in ("No invented testimonials", "No scarcity", "No promised results", "AI-generated"):
            self.assertIn(rule, V.VSL_PROMPT + V._facts_text(V.facts(_offer(self.tmp))))


class Timing(unittest.TestCase):
    def test_scene_starts_sit_in_the_pause(self):
        scenes = [{"say": "eins zwei drei"}, {"say": "vier fünf"}, {"say": "sechs"}]
        words = [("eins", 0.1, 0.4), ("zwei", 0.45, 0.7), ("drei", 0.75, 1.0),
                 ("vier", 1.6, 1.9), ("fünf", 1.95, 2.2), ("sechs", 3.0, 3.4)]
        t = V.scene_times(scenes, words, 4.0)
        self.assertEqual(t[0][0], 0.0)
        self.assertAlmostEqual(t[1][0], 1.35, places=2, msg="0.25 s before 'vier', inside the 0.6 s pause")
        self.assertAlmostEqual(t[2][0], 2.75, places=2)
        self.assertEqual(t[-1][1], 4.0)
        self.assertTrue(all(a < b for a, b in t))

    def test_a_number_heard_as_words_still_lines_up(self):
        scenes = [{"say": "Rezept 7 ist gut"}, {"say": "Und jetzt der Preis"}]
        words = [("Rezept", 0.0, 0.4), ("sieben", 0.45, 0.8), ("ist", 0.85, 1.0), ("gut.", 1.0, 1.3),
                 ("Und", 2.0, 2.2), ("jetzt", 2.2, 2.4), ("der", 2.4, 2.5), ("Preis", 2.5, 2.9)]
        t = V.scene_times(scenes, words, 3.2)
        self.assertTrue(1.3 <= t[1][0] <= 2.0, t)

    def test_nothing_heard_splits_by_words(self):
        t = V.scene_times([{"say": "a b c d"}, {"say": "e f g h"}], [], 10.0)
        self.assertAlmostEqual(t[1][0], 5.0, places=1)


class Voice(unittest.TestCase):
    def test_style_found_before_anything_read_the_style_files(self):
        import styles
        saved = dict(styles.STYLES)
        try:
            styles.STYLES.clear()
            loaded = {"ch-hof": {"name": "ch-hof", "look": {"avatar": {"id": "ch-sepp"}}}, "workshop": {"name": "workshop"}}
            with mock.patch.object(styles, "load_all", lambda: styles.STYLES.update(loaded) or styles.STYLES):
                self.assertEqual(V.style_of({"style": "workshop"}), "workshop")
                self.assertEqual(V.style_of({"style": "", "persona": {"presenter": "ch-sepp"}}), "ch-hof",
                                 "a channel's offer without a style: the style whose presenter is its host")
                self.assertEqual(V.style_of({"style": "gone", "persona": {"presenter": "nobody"}}), "")
        finally:
            styles.STYLES.clear()
            styles.STYLES.update(saved)


class Captions(unittest.TestCase):
    def test_srt_to_vtt(self):
        srt = "1\n00:00:00,000 --> 00:00:02,500\nServus miteinander\n\n2\n00:00:02,600 --> 00:00:04,000\nHeute: Knödel\n"
        vtt = V.srt_to_vtt(srt)
        self.assertTrue(vtt.startswith("WEBVTT\n"))
        self.assertIn("00:00:00.000 --> 00:00:02.500\nServus miteinander", vtt)
        self.assertNotIn("\n1\n", vtt)


class Option(Base):
    def test_switch_status_and_catalogue(self):
        slug = _offer(self.tmp)
        self.assertFalse(V.is_on(O.load(slug)), "off unless asked for")
        V.set_on(slug, True)
        self.assertTrue(V.is_on(O.load(slug)))
        self.assertEqual(V.video_files(slug), {})
        st = V.status(slug)
        self.assertEqual((st["on"], st["made"]), (True, False))
        row = next(r for r in O.catalogue() if r["slug"] == slug)
        self.assertEqual(row["vsl"], {"on": True, "made": False})
        d = V.vdir(slug)
        d.mkdir(parents=True, exist_ok=True)
        for n in ("vsl.mp4", "vsl-web.mp4", "poster.jpg", "captions.vtt"):
            (d / n).write_bytes(b"x")
        self.assertEqual(set(V.video_files(slug)), {"mp4", "web", "poster", "vtt"})
        self.assertTrue(next(r for r in O.catalogue() if r["slug"] == slug)["vsl"]["made"])
        V.set_on(slug, False)
        self.assertFalse(V.status(slug)["on"])
        for word, on in (("false", False), ("no", False), ("0", False), ("true", True), ("yes", True)):
            self.assertEqual(V.is_on({"vsl": {"on": word}}), on, f"offer.py set … vsl.on={word}")


class Page(Base):
    def test_section_on_top_with_the_button_under_it(self):
        import offer_site as S
        o = O.load(_offer(self.tmp))
        html = S.vsl_section(o, {"video": "vsl.mp4", "poster": "vsl-poster.jpg", "vtt": "vsl.vtt", "seconds": 124.4,
                                 "headline": "Die alten Rezepte"}, "book", "/api/checkout?item=book", "€27", True)
        self.assertIn("<video id='vsl' controls playsinline preload='none'", html)
        self.assertNotIn("autoplay", html)
        self.assertIn("poster='/assets/vsl-poster.jpg'", html)
        self.assertIn("<track kind='captions' src='/assets/vsl.vtt' srclang='de' label='Deutsch' default>", html)
        self.assertIn("Watch the video · 2:04", html)
        self.assertIn("data-buy='book' href='/api/checkout?item=book'", html)
        self.assertEqual(S.vsl_section(o, {}, "book", "#", "€27", True), "")

    def test_index_puts_it_first_and_only_when_on(self):
        import offer_site as S
        slug = _offer(self.tmp)
        o = O.load(slug)
        ctx = {"mode": "stripe", "items": {"book": {"amount": 2700}}, "links": {}, "pages": {}, "page_of": {},
               "page_counts": [48], "has_cheat": False, "cheat_title": "", "covers": ["cover-1.jpg"], "cards": [],
               "pages_img": [], "comments": [], "portrait": "", "live": False, "live_min": 5,
               "vsl": {"video": "vsl.mp4", "poster": "vsl-poster.jpg", "vtt": "vsl.vtt", "seconds": 120}}
        html = S.index_html(slug, o, {}, ctx)
        self.assertLess(html.index("</nav>"), html.index("class='vsl'"))
        self.assertLess(html.index("class='vsl'"), html.index("<header class='hero'>"))
        self.assertIn("<html lang='de'>", html)
        self.assertNotIn("class='vsl'", S.index_html(slug, o, {}, dict(ctx, vsl={})))

    def test_translation_keeps_the_player(self):
        slug = _offer(self.tmp)
        o = O.load(slug)
        import offer_site as S
        html = ("<!doctype html><html lang='en'><body>" + S.vsl_section(
            o, {"video": "vsl.mp4", "vtt": "vsl.vtt", "seconds": 61}, "book", "/api/checkout?item=book", "€27", True)
            + "</body></html>")
        with mock.patch.object(O, "ask", lambda p, **k: {"Watch the video · 1:01": "Video ansehen · 1:01",
                                                          "Get the book · €27": "Buch holen · €27"}):
            out = O.localize_html(slug, o, html)
        self.assertIn("Video ansehen · 1:01", out)
        self.assertIn("Buch holen · €27", out)
        self.assertIn("src='/assets/vsl.mp4'", out)
        self.assertIn("label='Deutsch' default", out)

    def test_translation_asks_back_only_what_changes(self):
        slug = _offer(self.tmp)
        o = O.load(slug)
        prompts = []

        def ask(p, **k):
            prompts.append(p)
            return {"Questions": "Fragen"} if "Questions" in p else {"_none": True}
        html = "<html lang='en'><body><h2>Questions</h2><p>Knödel wie bei der Mutter</p></body></html>"
        with mock.patch.object(O, "ask", ask):
            out = O.localize_html(slug, o, html)
            O.localize_html(slug, O.load(slug), "<p>Schon deutsch</p>")
        self.assertIn("<h2>Fragen</h2>", out)
        self.assertIn("Knödel wie bei der Mutter", out, "a snippet left out stays as it is")
        self.assertIn("ONLY the snippets you translated", prompts[0])
        self.assertEqual(O.load(slug)["ui_words"]["Schon deutsch"], "Schon deutsch", "nothing to translate is no failure")

    def test_cards_and_sample_pages_in_the_book_language(self):
        import offer_render as R
        slug = _offer(self.tmp)
        o = O.load(slug)
        ls = O.lessons(slug)
        asked, drawn = [], {}

        def ask(prompt, **k):
            asked.append(prompt)
            got = {}
            for snip in json.loads(prompt[prompt.index("["):]):
                if snip.startswith("Recipe "):
                    got[snip] = "Rezept " + snip.split()[1]
                elif snip == "What you need":
                    got[snip] = "Was du brauchst"
            return got or {"_none": True}

        class Br:
            def png(self, html, where, out, w, h, scale=1.0, transparent=False):
                drawn[f"{Path(out).parent.name}/{Path(out).name}"] = html
                return out
        o["product"]["unit"] = "recipe"                     # the plan's English unit word, as the German sample had
        with mock.patch.object(O, "ask", ask):
            R.cards(slug, o, ls, Br(), force=True)
            R.sample_pages(slug, o, ls, Br(), [3])
        self.assertIn(">Rezept 3<", drawn["cards/003.png"])
        self.assertNotIn(">Recipe 3<", drawn["cards/003.png"])
        self.assertIn("Was du brauchst", drawn["pages/003.png"])
        self.assertLessEqual(len(asked), 2, "one call for all the cards, one for the pages — then the cache")

    def test_site_copies_the_files_only_when_on(self):
        import offer_site as S
        slug = _offer(self.tmp)
        d = V.vdir(slug)
        d.mkdir(parents=True)
        (d / "vsl.mp4").write_bytes(b"master")
        (d / "vsl-web.mp4").write_bytes(b"web")
        from PIL import Image
        Image.new("RGB", (1280, 720), "#123").save(d / "poster.jpg")
        (d / "captions.vtt").write_text("WEBVTT\n", encoding="utf-8")
        V._write(d / "meta.json", {"seconds": 118.2})
        V._write(d / "script.json", {"headline": "Die alten Rezepte", "scenes": [{"show": "host", "say": "x"}]})
        with mock.patch.object(O, "copy_text", lambda s: {}), mock.patch.object(O, "localize_html", lambda s, o, h: h), \
                mock.patch("offer_render.portrait_path", lambda o: Path("/nope")):
            S.site(slug)
            page = (O.folder(slug) / "site" / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("class='vsl'", page, "made but off: not on the page")
            V.set_on(slug, True)
            S.site(slug)
        a = O.folder(slug) / "site" / "assets"
        page = (O.folder(slug) / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn("class='vsl'", page)
        self.assertIn("Die alten Rezepte", page)
        self.assertEqual((a / "vsl.mp4").read_bytes(), b"web", "the page gets the 720p copy")
        self.assertTrue((a / "vsl-poster.jpg").is_file() and (a / "vsl.vtt").is_file())


class Render(Base):
    """The whole cut with stand-ins for the voice, the presenter and Chromium; ffmpeg for real."""

    def _clip(self, dest: Path, secs: float, size="1920x1080", fps=25):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}",
                        "-t", f"{secs}", "-pix_fmt", "yuv420p", str(dest)], check=True)
        return dest

    def test_host_segment_exact_frames_both_cameras(self):
        clip = self._clip(self.tmp / "c.mp4", 2.0, "1280x720", 25)
        ov = self.tmp / "ov"
        ov.mkdir()
        from PIL import Image
        for i in range(10):
            Image.new("RGBA", (1920, 1080), (0, 0, 0, 0)).save(ov / f"{i:05d}.png")
        for tight in (False, True):
            out = V.host_segment(clip, 73, self.tmp / f"h{tight}.mp4", tight, ov if tight else None, 10 if tight else 0)
            r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                                "stream=nb_read_frames,width,height", "-of", "csv=p=0", str(out)],
                               capture_output=True, text=True).stdout.strip()
            self.assertEqual(r, "1920,1080,73", f"tight={tight}: {r}")

    def test_long_host_scene_cut_in_his_pauses(self):
        words = [(f"w{i}", 0.5 * i, 0.5 * i + 0.4) for i in range(60)]          # a word every 0.5 s, 0.1 s gaps
        words[19] = ("pause.", 9.5, 9.6)                                           # a real pause at 9.6-10.0
        words[39] = ("pause.", 19.5, 19.6)
        r = {"start": 0.0, "end": 30.0}
        got = V.host_cuts(r, words, 900)
        self.assertEqual(sum(got), 900)
        self.assertEqual(len(got), 3)
        self.assertEqual(V.host_cuts({"start": 0.0, "end": 9.0}, words, 270), [270], "a short scene stays one shot")
        self.assertEqual(V.host_cuts(r, [], 900), [900], "no pauses known: one shot")

    def test_render_cuts_mixes_and_writes_everything(self):
        slug = _offer(self.tmp)
        V._write(V.vdir(slug) / "script.json", dict(GOOD, scenes=[
            {"show": "host", "say": "eins zwei"}, {"show": "cover", "say": "drei vier"},
            {"show": "offer", "say": "fünf sechs"}, {"show": "host", "say": "sieben acht"}], words=8))
        d = V.vdir(slug)
        mp3 = d / "audio.mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=6",
                        "-c:a", "libmp3lame", str(mp3)], check=True)
        srt = d / "subs.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:01,400\neins zwei\n\n2\n00:00:01,500 --> 00:00:02,900\ndrei vier\n\n"
                       "3\n00:00:03,000 --> 00:00:04,400\nfünf sechs\n\n4\n00:00:04,500 --> 00:00:06,000\nsieben acht\n",
                       encoding="utf-8")
        host = self._clip(self.tmp / "host.mp4", 2.0)
        drawn = []

        class FakeBrowser:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_frames(br, spec, frames, out_dir, transparent=False):
            from PIL import Image
            out_dir.mkdir(parents=True, exist_ok=True)
            drawn.append((spec["scene"], frames, transparent))
            for i in range(frames):
                if transparent:
                    Image.new("RGBA", (1920, 1080), (0, 0, 0, 0)).save(out_dir / f"{i:05d}.png")
                else:
                    Image.new("RGB", (1920, 1080), "#c84").save(out_dir / f"{i:05d}.jpg", quality=60)
            return out_dir
        with mock.patch.object(V, "voice", lambda s, force=False: (mp3, srt)), \
                mock.patch.object(V, "host_clips", lambda s, rows, m: {0: {"clip": str(host), "provider": "heygen", "usd": 0.03}}), \
                mock.patch.object(V, "draw_frames", fake_frames), mock.patch("offer_render.Browser", FakeBrowser), \
                mock.patch.object(V, "_face_at", lambda c: (0.5, 0.4)):
            out = V.render(slug)
        self.assertAlmostEqual(V._dur(out), 6.0, delta=0.15)
        for n in ("vsl-web.mp4", "poster.jpg", "captions.vtt", "contact.jpg", "meta.json", "timeline.json"):
            self.assertTrue((d / n).is_file(), n)
        scenes = [x[0] for x in drawn]
        self.assertEqual(scenes, ["lower", "cover", "offer", "photo"],
                         "the label over the first host clip; the last host scene has no clip: his portrait")
        meta = V._read(d / "meta.json", {})
        self.assertEqual(meta["provider"], "heygen")
        self.assertFalse((d / "seg").exists(), "the pieces are cleaned up")
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "csv=p=0",
                            str(d / "vsl-web.mp4")], capture_output=True, text=True).stdout
        self.assertIn("video,1280,720", r)
        self.assertIn("audio", r)


class Js(unittest.TestCase):
    def test_every_scene_has_a_builder_and_a_frame(self):
        js = (HERE / "offer" / "vsl.js").read_text(encoding="utf-8")
        for k in ("cover", "holding", "card", "pages", "count", "toc", "fit", "guarantee", "offer", "photo", "lower"):
            self.assertRegex(js, rf"\b{k}: build\w+", k)
            self.assertRegex(js, rf"\b{k}: frame\w+", k)
        self.assertNotIn("innerHTML = `${S.", js, "text from the script goes in as text")
        for k in V.SHOWS:
            if k != "host":                                   # the host is his clip (ffmpeg) or "photo"
                self.assertTrue(f"{k}: build" in js, k)


class ChannelFixes(Base):
    def test_market_currency_and_own_host_photo(self):
        idea = {"title": "Das Hofküche Kochbuch", "kind": "cookbook", "price": 27, "currency": "EUR",
                "price_usd": 29, "guarantee_days": 14}
        mine = self.tmp / "avatars" / "mine"
        mine.mkdir(parents=True)
        (mine / "ch-sepp-huber-1b2a.png").write_bytes(b"png")
        with mock.patch.object(O, "AVATARS", self.tmp / "avatars"):
            slug = O.from_idea(idea, presenter="ch-sepp-huber-1b2a")
            o = O.load(slug)
            self.assertEqual(o["pricing"], {"currency": "eur", "single": 2700, "guarantee_days": 14})
            self.assertTrue(o["persona"]["photo"].endswith("mine/ch-sepp-huber-1b2a.png"))
            slug2 = O.from_idea({"title": "An English Book", "price_usd": 29})
            self.assertEqual(O.load(slug2)["pricing"], {"currency": "usd", "single": 2900, "guarantee_days": 14})

    def test_a_channel_name_is_skipped_not_fatal(self):
        slug = _offer(self.tmp, slug="name-not-link")
        done = types.SimpleNamespace(stdout="null", returncode=0)
        with mock.patch.object(O, "_ytdlp", lambda: ["yt-dlp"]), mock.patch.object(O.subprocess, "run", lambda *a, **k: done):
            got = O.research(slug, "Bayerische Hofküche")
        self.assertEqual(got["videos"], [])

    def test_build_payload_carries_price_currency_and_style(self):
        import channels as C
        ch = {"offer": {"proposal": {"offer": {"title": "T", "price": 27, "currency": "EUR", "price_usd": 29,
                                               "guarantee_days": 14}}},
              "persona": {"data": {"host_name": "Sepp Huber"}}, "avatar": {"library_id": "ch-sepp"},
              "style": {"name": "ch-bayerische-hofkuche"}, "language": "German", "source": {}, "idea": "x", "id": "x"}
        with mock.patch.object(C, "load", lambda cid: ch), mock.patch.object(C, "name_of", lambda c: "Bayerische Hofküche"):
            b = C.build_payload("x")
        self.assertEqual((b["idea"]["price"], b["idea"]["currency"], b["style"]), (27, "EUR", "ch-bayerische-hofkuche"))


class Api(unittest.TestCase):
    """The Studio's switch: GET/POST /api/products/<slug>/vsl and the video itself."""

    def setUp(self):
        from tests import test_langs as TL
        self.tmp = Path(tempfile.mkdtemp(prefix="offer-vsl-api-"))
        self.a = TL._load_app(self.tmp)
        self.c = self.a.app.test_client()
        self._eng = O._ENGINE
        O._ENGINE = _engine(self.tmp)
        self.slug = _offer(self.tmp)
        self.started = []

        class P:
            def __init__(s, cmd, **k):
                self.started.append(cmd)
                s.returncode = None

            def poll(s):
                return None
        self.popen = mock.patch.object(self.a.subprocess, "Popen", P)
        self.popen.start()

    def tearDown(self):
        self.popen.stop()
        self.a.VSL_BUILD.update(slug="", proc=None)
        O._ENGINE = self._eng
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_switch_on_makes_it_once(self):
        r = self.c.get(f"/api/products/{self.slug}/vsl").get_json()
        self.assertEqual((r["on"], r["made"], r["running"]), (False, False, False))
        r = self.c.post(f"/api/products/{self.slug}/vsl", json={"on": True}).get_json()
        self.assertTrue(r["on"] and r["started"])
        self.assertIn("offer_vsl.py", " ".join(self.started[-1]))
        self.assertEqual(self.started[-1][-2:], ["make", self.slug])
        r = self.c.post(f"/api/products/{self.slug}/vsl", json={"make": True})
        self.assertEqual(r.status_code, 409, "one at a time")

    def test_made_video_switches_the_page_and_is_served(self):
        d = V.vdir(self.slug)
        d.mkdir(parents=True)
        (d / "vsl.mp4").write_bytes(b"m" * 64)
        (d / "vsl-web.mp4").write_bytes(b"w" * 64)
        r = self.c.post(f"/api/products/{self.slug}/vsl", json={"on": False}).get_json()
        self.assertEqual(self.started[-1][-2:], ["off", self.slug], "made: only the page is rebuilt")
        self.a.VSL_BUILD.update(slug="", proc=None)
        r = self.c.post(f"/api/products/{self.slug}/vsl", json={"remake": True}).get_json()
        self.assertEqual(self.started[-1][-3:], ["make", self.slug, "--force"])
        got = self.c.get(f"/api/products/{self.slug}/vsl.mp4")
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.get_data(), b"w" * 64)
        self.assertEqual(self.c.get("/api/products/BAD!/vsl").status_code, 404)

    def test_no_book_no_video(self):
        shutil.rmtree(O.folder(self.slug) / "product")
        r = self.c.post(f"/api/products/{self.slug}/vsl", json={"on": True})
        self.assertEqual(r.status_code, 409)
        self.assertIn("build the book first", r.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
