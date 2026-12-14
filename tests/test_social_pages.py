"""tests/test_social_pages.py — xedit/social_pages.py (R11 modern topics: real posts / pages) + the pagecap fixes.

Everything that would touch the network or start a browser is mocked: no Chromium, no HTTP, no paid call.
    cd ~/Desktop/Frontier && /usr/bin/python3 -m unittest tests.test_social_pages -v
"""
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

FRONTIER = Path(__file__).resolve().parent.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

from PIL import Image                                            # noqa: E402

from xedit import pagecap as PC                                  # noqa: E402
from xedit import social_pages as SP                             # noqa: E402
from xedit.library import pages_prep                             # noqa: E402

SCRIPT = ("MrBeast, vlastním jménem Jimmy Donaldson, je youtuber s více než 300 miliony odběratelů. "
          "Jimmy Donaldson založil značku Feastables v roce 2022. Jeho video „$1 vs $1,000,000 Hotel Room!“ "
          "vidělo přes sto milionů lidí. Pak MrBeast koupil ostrov a rozdal ho.")
TOKS = re.findall(r"\S+", SCRIPT)
HEARD = [{"w": t, "s": round(i * 0.4, 3), "e": round(i * 0.4 + 0.35, 3)} for i, t in enumerate(TOKS)]

FILLER = " ".join(["The company reported strong quarterly numbers across all its markets."] * 40)
URL_A = "https://news.example.com/mrbeast-feastables"
URL_B = "https://other.example.org/markets"
URL_C = "https://third.example.net/stocks"
URL_W = "https://en.wikipedia.org/wiki/MrBeast"
HTTP_TEXT = {                                                    # what the plain-HTTP pre-filter reads
    URL_A: FILLER + " Jimmy Donaldson, better known as MrBeast, launched Feastables. " + FILLER,
    URL_B: FILLER + " Stock markets fell sharply on Tuesday. " + FILLER,   # no phrase: dropped before the browser
    URL_C: "",                                                   # unreadable by HTTP: the browser decides
    URL_W: FILLER + " Jimmy Donaldson (born May 7, 1998) is an American YouTuber. " + FILLER,
}
PAGE_TEXT = {                                                    # what the (fake) browser renders
    URL_A: HTTP_TEXT[URL_A], URL_C: "Stock markets fell sharply on Tuesday, dragging tech shares down.",
    URL_W: HTTP_TEXT[URL_W],
}
TW_OK = "https://x.com/MrBeast/status/1797057918153499065"
TW_GONE = "https://x.com/MrBeast/status/1700000000000000002"


def _tiny_png(path):
    Image.new("RGB", (8, 8), (255, 255, 255)).save(path)


def _write(out, rec):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    _tiny_png(out)
    Path(str(out) + ".json").write_text(json.dumps(rec), encoding="utf-8")
    return rec


class FakePage:
    def __init__(self, text):
        self.text = text

    def evaluate(self, js, arg=None):
        if js == PC.JS_HELPERS:
            return None
        if "/*root*/" in js:
            return "article"
        if "/*text*/" in js:
            return self.text
        if "__pc.find" in js:
            return {"box": [100, 1000, 300, 30]} if arg[1] in self.text else None
        if "/*h1*/" in js:
            return "MrBeast launches Feastables"
        if "/*doch*/" in js:
            return 4000
        raise AssertionError(f"unexpected JS {js[:60]}")


def fake_oembed(url, theme="dark"):
    if url == TW_GONE:
        raise ValueError("404 — the post was deleted")
    return {"url": url, "author": "MrBeast", "handle": "MrBeast", "date": "June 2, 2024",
            "text": "Feastables is now in every Walmart in America", "html": "<blockquote></blockquote>"}


class FakeBrowser:
    entered = 0
    calls = []

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        FakeBrowser.entered += 1
        return self

    def __exit__(self, *a):
        return False

    def tweet(self, url, out, theme="dark", **k):
        FakeBrowser.calls.append(("tweet", url))
        o = fake_oembed(url)                                     # pagecap.tweet: oEmbed first (raises when gone)
        w = [[34.0, 146.0, 180.0, 46.0, "Feastables"], [220.0, 146.0, 40.0, 46.0, "is"]]
        return _write(out, {"url": url, "captured": "2026-10-16T10:00:00+00:00", "theme": theme, "scale": 2.0,
                            "size": [1100, 600], "boxes": {"hl": [34, 146, 800, 46], "text": [34, 146, 800, 46],
                                                           "article": [0, 0, 1100, 600]},
                            "words": {"hl": w, "text": w}, "chars": {}, "lines": {},
                            "texts": {"hl": o["text"], "text": o["text"]}, "author": o["author"], "handle": o["handle"],
                            "date": o["date"], "text": o["text"], "date_rendered": "2024-06-02T15:00:00.000Z"})

    def youtube_channel(self, handle, out, theme="dark", **k):
        FakeBrowser.calls.append(("youtube_channel", handle))
        return _write(out, {"url": f"https://www.youtube.com/{handle}/videos", "theme": theme, "scale": 2.0,
                            "size": [3200, 1800], "boxes": {"avatar": [64, 300, 320, 320], "header": [0, 0, 3200, 700],
                                                            "subs": [500, 420, 400, 40], "title0": [64, 900, 700, 40]},
                            "words": {"subs": [[500, 420, 400, 40, "300M"]], "title0": [[64, 900, 700, 40, "I"]]},
                            "chars": {}, "lines": {},
                            "texts": {"subs": "300M subscribers", "handle": handle, "title0": "I Survived 7 Days"}})

    def youtube_watch(self, video, out, theme="light", **k):
        FakeBrowser.calls.append(("youtube_watch", video))
        out = Path(out)
        return _write(out, {"url": f"https://www.youtube.com/watch?v={video}", "theme": theme, "scale": 2.0,
                            "size": [3200, 4600],
                            "boxes": {"player": [64, 48, 2224, 1251], "bar": [56, 1151, 2176, 12], "dur": [368, 1203, 54, 32],
                                      "title": [64, 1320, 1500, 60], "comments": [0, 3000, 3200, 5000]},
                            "words": {"title": [[64, 1320, 300, 60, "$1"], [370, 1320, 120, 60, "vs"]]},
                            "chars": {"title": [[64, 1320, 20, 60, "$"]]}, "lines": {},
                            "texts": {"title": "$1 vs $1,000,000 Hotel Room!", "date": "Oct 5, 2024"}, "length": 1066,
                            "parts": {"atlas_img": out.name + ".dur_atlas.png", "atlas_chars": [[6, 4, 15.8, 32, "0"]]}})

    def capture(self, url, out, theme="dark", css="", wait_s=6.0, actions=None, boxes=None, texts=None, styles=None,
                clip=None, full=False, shows="", scale=None):
        FakeBrowser.calls.append(("capture", url))
        assert css, "page CSS (banners hidden) must be passed"
        pg = FakePage(PAGE_TEXT.get(url, ""))
        if actions:
            actions(pg)                                          # social_pages finds the printed phrase here
        m = {"boxes": {}, "words": {}}
        for k, spec in (texts or {}).items():
            if k == "hl":
                m["boxes"]["hl"] = [100, 1000, 300, 30]
                m["words"]["hl"] = [[100, 1000, 140, 30, "Jimmy"], [245, 1000, 155, 30, "Donaldson"]]
            elif k == "headline":
                m["boxes"]["headline"] = [100, 700, 600, 50]
                m["words"]["headline"] = [[100, 700, 600, 50, "MrBeast"]]
        c = clip(pg, m) if callable(clip) else (clip or [0, 0, 1600, 1500])
        k_, ox, oy = 2.0, c[0], c[1]
        sc = lambda r: [(r[0] - ox) * k_, (r[1] - oy) * k_, r[2] * k_, r[3] * k_] + list(r[4:])
        return _write(out, {"url": url, "theme": theme, "scale": 2.0, "size": [int(c[2] * k_), int(c[3] * k_)],
                            "boxes": {n: sc(r) for n, r in m["boxes"].items()},
                            "words": {n: [sc(q) for q in v] for n, v in m["words"].items()}, "chars": {}, "lines": {},
                            "texts": {n: s[1] for n, s in (texts or {}).items()}})


def fake_find_tweets(subject, topic, n=3, handles=None, mv=None, verify=True):
    if subject != "MrBeast":
        return []
    return [dict(fake_oembed(TW_OK), own=True), {"url": TW_GONE, "handle": "MrBeast", "author": "MrBeast", "own": True}]


def fake_pagecap():
    return types.SimpleNamespace(Browser=FakeBrowser, find_tweets=fake_find_tweets, oembed=fake_oembed,
                                 STATUS_RE=PC.STATUS_RE, JS_HELPERS=PC.JS_HELPERS, UA=PC.UA)


def fake_headlines():
    rows = [{"title": "MrBeast launches Feastables", "url": URL_A, "outlet": "Example News",
             "date": "Wed, 15 Oct 2026 12:00:00 GMT"},
            {"title": "Markets fall", "url": URL_B, "outlet": "Other", "date": ""},
            {"title": "Stocks", "url": URL_C, "outlet": "Third", "date": ""}]
    return types.SimpleNamespace(bing_news=lambda q, lang="en", n=8: list(rows), HIDE_CSS="#cookie{display:none}")


class ModernTopic(unittest.TestCase):
    def test_modern_titles(self):
        for t in ("Jak MrBeast vydělal miliardu", "The Rise and Fall of a Twitch Streamer", "Why Nike…",
                  "How ChatGPT Took Over the World", "How MrBeast Built His Empire"):
            self.assertTrue(SP.modern_topic(t), t)

    def test_history_titles(self):
        for t in ("Armáda, která rozhodne, kdo bude vládnout po Kim Čong-unovi", "The Siege of Leningrad",
                  "Sowiecka broń atomowa ukryta w Polsce", "Jak bohatý je doopravdy Kim Čong-un", "Země, která v noci mizí",
                  "Texas Was Part of Mexico"):
            self.assertFalse(SP.modern_topic(t), t)

    def test_script_and_analysis_hints(self):
        self.assertTrue(SP.modern_topic("Jak se stal nejbohatším", "Je to youtuber s miliony odběratelů. "
                                        "Jeho videa jsou virální, na TikToku i na Instagramu."))
        self.assertTrue(SP.modern_topic("The Comeback", "", {"genre": "internet culture"}))
        self.assertTrue(SP.modern_topic("The Comeback", "", {"footage_reality": "modern", "social": True}))
        self.assertFalse(SP.modern_topic("The Comeback", "", {"genre": "military history"}))

    def test_names(self):
        self.assertEqual(SP.names_in("Jak MrBeast vydělal miliardu", SCRIPT)[:2], ["MrBeast", "Jimmy Donaldson"])
        self.assertEqual([s["name"] for s in SP._subjects("Why Nike…", "Nike grew. Phil Knight sold shoes.",
                                                          people=["Phil Knight"])], ["Nike", "Phil Knight"])


class Research(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.job = Path(self.tmp.name) / "job"
        (self.job / "youtube").mkdir(parents=True)
        (self.job / "youtube" / "clips.json").write_text(json.dumps([
            {"path": "/nonexistent/c1.mp4", "video": "abcdefghijk", "title": "$1 vs $1,000,000 Hotel Room!",
             "channel": "MrBeast", "t": 10.0}]), encoding="utf-8")
        FakeBrowser.entered, FakeBrowser.calls = 0, []
        self.patches = [
            mock.patch.object(SP, "pagecap", fake_pagecap()),
            mock.patch.object(SP, "_hl", fake_headlines),
            mock.patch.object(SP, "_fetch_text", lambda u: HTTP_TEXT.get(u, "")),
            mock.patch.object(SP, "_wiki_url", lambda topic, lang: URL_W if lang == "en" else ""),
            mock.patch.object(SP, "_yt_handle_ok", lambda h, name: False),
            mock.patch.object(SP, "_video_handle", lambda vid: "@MrBeast"),
            mock.patch.object(SP, "_job_words", lambda job: list(HEARD)),
            mock.patch.object(SP, "_align", lambda script, heard: list(HEARD)),
            mock.patch("requests.get", side_effect=AssertionError("no network in tests")),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def run_research(self):
        logs = []
        recs = SP.research(None, self.job, "Jak MrBeast vydělal miliardu", SCRIPT, log=logs.append)
        return recs, logs

    def test_records(self):
        recs, logs = self.run_research()
        kinds = [r["kind"] for r in recs]
        self.assertEqual(kinds, ["tweet", "youtube_channel", "youtube_watch", "news", "wiki"], "\n".join(logs))
        self.assertEqual([r["id"] for r in recs], ["pg1", "pg2", "pg3", "pg4", "pg5"])
        for r in recs:
            self.assertTrue(Path(r["src"]).exists())
            self.assertTrue(Path(r["src"]).is_relative_to(self.job / "xedit" / "pages" / "inv"))
            self.assertTrue(r["keys"])
        urls = " ".join(r["url"] for r in recs)
        self.assertNotIn("1700000000000000002", urls)            # the deleted post (oEmbed failed) is dropped
        self.assertNotIn(URL_B, urls)                            # prints no script phrase (HTTP pre-filter)
        self.assertNotIn(URL_C, urls)                            # prints no script phrase (checked in the page)
        self.assertNotIn(("capture", URL_B), FakeBrowser.calls)  # never opened in the browser
        self.assertIn(("capture", URL_C), FakeBrowser.calls)
        self.assertEqual(FakeBrowser.entered, 1)                 # ONE browser for every capture

        tw, ch, wa, nw, wk = recs
        self.assertEqual((tw["who"], tw["date"]), ("@MrBeast", "2024-06-02"))
        self.assertIn("hl", tw["keys"])
        self.assertEqual(ch["who"], "@MrBeast")
        self.assertIn("avatar", ch["keys"])
        self.assertTrue(wa["parts"])
        self.assertEqual(wa["length"], 1066)
        self.assertEqual(wa["phrase"], "Hotel Room")             # the quoted title the script names
        self.assertEqual((wa["w0"], wa["w1"]), (26, 27))
        self.assertIn("hl", wa["keys"])                          # 'hl' aliased to the title that prints it
        self.assertNotIn("comments", wa["keys"])                 # a box outside the picture is dropped
        self.assertEqual(nw["phrase"], "Jimmy Donaldson")
        self.assertEqual((nw["w0"], nw["w1"]), (3, 4))
        self.assertEqual(nw["spans"], [[13, 14]])
        self.assertEqual((nw["who"], nw["date"]), ("Example News", "2026-10-15"))
        self.assertTrue({"hl", "headline"} <= set(nw["keys"]))
        self.assertEqual(wk["who"], "Wikipedia")
        side = json.loads(Path(nw["src"] + ".json").read_text(encoding="utf-8"))
        self.assertEqual([w[4] for w in side["words"]["hl"]], ["Jimmy", "Donaldson"])

        inv = json.loads((self.job / "xedit" / "pages" / "inventory.json").read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in inv], [r["id"] for r in recs])

        lines = SP.inventory_lines(recs).splitlines()
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[0].startswith("pg1  tweet  @MrBeast 2024-06-02  " + TW_OK), lines[0])
        self.assertIn("keys: ", lines[0])
        self.assertIn("post_over_page", lines[0])
        self.assertIn('prints: "Jimmy Donaldson"  w3-w4', lines[3])
        self.assertIn("progress_race", lines[2])

    def test_cached(self):
        first, _ = self.run_research()
        FakeBrowser.calls = []
        with mock.patch.object(FakeBrowser, "__enter__", side_effect=AssertionError("captured again")), \
                mock.patch.object(SP, "_bounded", side_effect=AssertionError("researched again")):
            again, logs = self.run_research()
        self.assertEqual(again, first)
        self.assertEqual(FakeBrowser.calls, [])
        other = SP.research(None, self.job, "Jak MrBeast vydělal miliardu", SCRIPT + " Konec.", log=lambda *_: None)
        self.assertEqual(FakeBrowser.entered, 2)                 # another script: researched again
        self.assertEqual(len(other), len(first))

    def test_switched_off(self):
        with mock.patch.dict("os.environ", {"XEDIT_SOCIAL": "0"}):
            recs, _ = self.run_research()
        self.assertEqual(recs, [])
        self.assertEqual(FakeBrowser.entered, 0)


def _rec(rid, kind, keys, parts=False, chars=()):
    return {"id": rid, "kind": kind, "src": f"/tmp/{rid}.png", "keys": sorted(keys), "chars": list(chars), "parts": parts}


class Fits(unittest.TestCase):
    def test_needs(self):
        self.assertEqual(SP.needs_of("pages.post_over_page", "page"), {"hl"})
        self.assertEqual(SP.needs_of("pages.post_over_page", "post"), {"hl", "kind:tweet"})
        self.assertEqual(SP.needs_of("pages.post_over_page"), {"hl", "kind:tweet"})   # its anchor: the post
        self.assertEqual(SP.needs_of("pages.progress_race"), {"bar", "dur", "player", "parts", "kind:youtube_watch"})
        self.assertEqual(SP.needs_of("pages.date_headline"), {"headline"})
        self.assertEqual(SP.needs_of("date_headline"), {"headline"})                 # short id
        self.assertEqual(SP.needs_of("pages.number_count"), {"num", "parts"})      # 'hl2' is optional
        self.assertEqual(SP.needs_of("pages.headline_brush"), {"headline"})        # 'headline2' is optional
        self.assertEqual(SP.needs_of("pages.title_type"), {"title", "chars:title"})
        self.assertEqual(SP.needs_of("pages.scan_closeup", "scan"), {"hl", "kind:scan"})   # strike/circle: optional

    def test_fits(self):
        tweet = _rec("pg1", "tweet", {"hl", "text", "article"})
        news = _rec("pg2", "news", {"hl", "headline"})
        watch = _rec("pg3", "youtube_watch", {"player", "bar", "dur", "title", "hl"}, parts=True)
        watch_bare = _rec("pg4", "youtube_watch", {"player", "bar", "dur"})
        self.assertTrue(SP.fits(tweet, "pages.post_over_page"))
        self.assertFalse(SP.fits(news, "pages.post_over_page"))                 # no post of X
        self.assertTrue(SP.fits(news, "pages.post_over_page", slot="page"))
        self.assertEqual(SP.slots_for(tweet, "pages.post_over_page"), ["page", "post"])
        self.assertEqual(SP.can_fill("pages.post_over_page", [news, tweet]), {"post": "pg1", "page": "pg2"})
        self.assertIsNone(SP.can_fill("pages.post_over_page", [news, watch]))
        self.assertIsNone(SP.can_fill("pages.post_over_page", [tweet]))          # one record cannot be both
        self.assertTrue(SP.fits(watch, "pages.progress_race"))
        self.assertFalse(SP.fits(watch_bare, "pages.progress_race"))            # no counter parts
        self.assertFalse(SP.fits(dict(watch, kind="news"), "pages.progress_race"))
        self.assertTrue(SP.fits(news, "pages.date_headline"))
        self.assertFalse(SP.fits(tweet, "pages.date_headline"))
        self.assertTrue(SP.fits(news, "pages.marker_read"))
        self.assertFalse(SP.fits(dict(news, src=""), "pages.marker_read"))
        self.assertIn("pages.progress_race", SP.templates_for(watch))


class PagecapFixes(unittest.TestCase):
    def test_watch_parts_format(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            page = d / "watch.png"
            Image.new("RGB", (800, 600), (20, 20, 20)).save(page)
            Image.new("RGB", (176, 40), (0, 0, 0)).save(d / "watch_atlas.png")
            rec = {"size": [800, 600], "boxes": {"dur": [368.6, 403.0, 54.0, 32.0]},
                   "atlas": {"file": "watch_atlas.png", "chars": [[6.0, 4.0, 15.8, 32.0, "0"], [21.7, 4.0, 15.8, 32.0, "1"]]}}
            parts = PC.watch_parts(page, rec, "rgb(221, 221, 221)")
            self.assertEqual(set(parts), {"plate_img", "plate_box", "atlas_img", "atlas_chars"})
            self.assertEqual(parts["atlas_chars"][1][4], "1")
            with Image.open(d / parts["atlas_img"]) as im:
                self.assertEqual((im.mode, im.size), ("RGBA", (176, 40)))
                self.assertEqual(im.getpixel((3, 3))[:3], (221, 221, 221))
            with Image.open(d / parts["plate_img"]) as im:
                self.assertEqual(im.size, (int(parts["plate_box"][2]), int(parts["plate_box"][3])))
            rec["parts"] = parts
            Path(str(page) + ".json").write_text(json.dumps(rec), encoding="utf-8")
            spec = pages_prep.attach({"images": {"watch": {"src": str(page)}}})
            self.assertEqual(spec["pages"]["watch"]["parts"]["atlas_img"], "watch__atlas")
            self.assertEqual(spec["pages"]["watch"]["parts"]["plate_img"], "watch__plate")
            self.assertIn("watch__atlas", spec["images"])

    def test_hms(self):
        self.assertEqual([PC._hms(v) for v in ("3479", "PT57M59S", "57:59", "1:02:03", "", "live")],
                         [3479, 3479, 3479, 3723, 0, 0])

    def test_tweet_stores_hl(self):
        """pagecap.Browser.tweet with a fake Playwright browser (no Chromium): the post text's words as 'hl' too."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "tw.png"
            frame = mock.MagicMock()
            frame.url = "https://platform.twitter.com/embed/Tweet.html?id=1"

            def fev(js, arg=None):
                if js == PC.JS_HELPERS:
                    return None
                if "querySelector('article') &&" in js:
                    return True
                if "tweetText" in js and "date_shown" in js:
                    return {"text": "Feastables is now in every Walmart", "date": "2024-06-02T15:00:00.000Z",
                            "date_shown": "Jun 2, 2024", "links": []}
                if "__pc.find" in js:
                    return {"box": [10, 20, 300, 24], "words": [[10, 20, 120, 24, "Feastables"], [140, 20, 20, 24, "is"]],
                            "chars": [], "lines": [[10, 20, 300, 24]], "text": arg[1]}
                if "__pc.box" in js:
                    return [0, 0, 500, 300]
                raise AssertionError(js[:80])

            frame.evaluate.side_effect = fev
            pg = mock.MagicMock()
            pg.frames = [frame]
            pg.locator.return_value.first.bounding_box.return_value = {"x": 16, "y": 16, "width": 550, "height": 400}
            pg.screenshot.side_effect = lambda **kw: Image.new("RGBA", (1100, 800)).save(kw["path"])
            ctx = mock.MagicMock()
            ctx.new_page.return_value = pg
            fake_browser = mock.MagicMock()
            fake_browser.new_context.return_value = ctx
            with mock.patch.object(PC, "oembed", fake_oembed), mock.patch.object(PC.time, "sleep", lambda s: None):
                with PC.Browser(browser=fake_browser) as b:
                    rec = b.tweet(TW_OK, out)
            self.assertEqual(rec["words"]["hl"], rec["words"]["text"])
            self.assertEqual([w[4] for w in rec["words"]["hl"]], ["Feastables", "is"])
            side = json.loads(Path(str(out) + ".json").read_text(encoding="utf-8"))
            self.assertIn("hl", side["boxes"])
            self.assertEqual(side["texts"]["hl"], "Feastables is now in every Walmart")


if __name__ == "__main__":
    unittest.main()
