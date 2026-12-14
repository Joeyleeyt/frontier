#!/usr/bin/env python3
"""tests/test_speed1023_e1_photos.py — speed 10-23 on the Mac mini (q7, 'The Man Who Sold the Eiffel Tower Twice'):
every named person came back "Claude found no photo that shows …" (Victor Lustig, Al Capone, André Poisson) although
Wikimedia Commons had them. Offline.

    /usr/bin/python3 -m unittest tests.test_speed1023_e1_photos -v

  FRONTIER_FAST_WIKI_UA      upload.wikimedia.org answered HTTP 429 to the browser-looking User-Agent after the first
                             file and 200 to a named tool (MEASURED 10-23: 7/7 files) — Wikimedia's hosts get
                             photofx.WIKI_HEADERS and one short wait on a 429; every other host keeps the browser's
  FRONTIER_FAST_BING_SANITY  Bing Images served a suspected robot pictures unrelated to the query ('Al Capone': a jet
                             bicycle, fighter jets, a stadium, Czech wiring diagrams) — a page none of whose results
                             shares a word with the query is no answer: [] and trace["degraded"]
Every network call is a stand-in.
"""
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from PIL import Image  # noqa: E402

import headlines  # noqa: E402
import photofx  # noqa: E402

ENV = ("FRONTIER_FAST_WIKI_UA", "FRONTIER_FAST_BING_SANITY", "ALGROW_API_KEY", "FRONTIER_BING_JUNK_STREAK",
       "FRONTIER_BING_JUNK_REST_S")


def _jpeg(w=800, h=600) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), (120, 90, 60)).save(b, "JPEG", quality=90)
    return b.getvalue()


class Resp:
    def __init__(self, status, body=b"", headers=None):
        self.status_code, self.content, self.headers = status, body, headers or {}


class Base(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        self.tmp = Path(tempfile.mkdtemp(prefix="e1_photos_"))
        headlines._BING_STATE.update(streak=0, until=0.0)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class WikiHeaders(Base):
    def test_wikimedia_hosts_get_the_named_tool(self):
        for url in ("https://upload.wikimedia.org/wikipedia/commons/f/f3/Al_Capone_in_1930.jpg?utm_source=x",
                    "https://commons.wikimedia.org/wiki/Special:FilePath/a.jpg", "https://en.wikipedia.org/a.png"):
            self.assertIs(photofx._img_headers(url), photofx.WIKI_HEADERS, url)
        self.assertNotIn("Mozilla", photofx.WIKI_HEADERS["User-Agent"])

    def test_other_hosts_and_switch_off_keep_the_browser(self):
        for url in ("https://example.com/wikimedia.org.jpg", "https://notwikimedia.org/a.jpg", "", None):
            self.assertIs(photofx._img_headers(url), photofx._IMG_HEADERS, url)
        os.environ["FRONTIER_FAST_WIKI_UA"] = "0"
        self.assertIs(photofx._img_headers("https://upload.wikimedia.org/a.jpg"), photofx._IMG_HEADERS)

    def test_a_429_on_wikimedia_is_asked_once_more(self):
        calls = []

        def get(url, headers=None, timeout=None):
            calls.append(headers)
            return Resp(429, b"", {"retry-after": "30"}) if len(calls) == 1 else Resp(200, _jpeg())
        with mock.patch("requests.get", side_effect=get), mock.patch.object(photofx.time, "sleep") as sl:
            p = photofx.fetch_image({"url": "https://upload.wikimedia.org/x/Al_Capone.jpg", "source": "commons"},
                                    self.tmp / "a.jpg")
        self.assertEqual(p, self.tmp / "a.jpg")
        self.assertTrue(p.exists())
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(h is photofx.WIKI_HEADERS for h in calls))
        sl.assert_called_once_with(5.0)                          # retry-after capped at 5 s

    def test_other_hosts_are_not_retried(self):
        calls = []

        def get(url, headers=None, timeout=None):
            calls.append((url, headers))
            return Resp(429)
        with mock.patch("requests.get", side_effect=get), mock.patch.object(photofx.time, "sleep") as sl:
            p = photofx.fetch_image({"url": "https://example.com/a.jpg", "source": "example.com"}, self.tmp / "b.jpg")
        self.assertIsNone(p)
        self.assertEqual(calls, [("https://example.com/a.jpg", photofx._IMG_HEADERS)])
        sl.assert_not_called()

    def test_switch_off_is_the_old_request(self):
        os.environ["FRONTIER_FAST_WIKI_UA"] = "0"
        calls = []

        def get(url, headers=None, timeout=None):
            calls.append(headers)
            return Resp(429)
        with mock.patch("requests.get", side_effect=get), mock.patch.object(photofx.time, "sleep") as sl:
            self.assertIsNone(photofx.fetch_image({"url": "https://upload.wikimedia.org/a.jpg"}, self.tmp / "c.jpg"))
        self.assertEqual(calls, [photofx._IMG_HEADERS])
        sl.assert_not_called()


def _row(title, murl, purl=""):
    return json.dumps({"t": title, "murl": murl, "turl": murl, "purl": purl})


class FakePage:
    def __init__(self, rows):
        self.rows = rows

    def goto(self, *a, **k):
        pass

    def wait_for_selector(self, *a, **k):
        pass

    def evaluate(self, *a, **k):
        return self.rows


class FakeBrowser:
    def __init__(self, rows):
        self.rows = rows
        self.opened = 0

    def new_context(self, **k):
        b = self
        b.opened += 1

        class Ctx:
            def new_page(self):
                return FakePage(b.rows)

            def close(self):
                pass
        return Ctx()


JUNK = [_row("Příručka se schématy SAGA - osciloskop | Aukro", "https://aukro.cz/a.jpg", "https://aukro.cz/p"),
        _row("Jak číst elektrická schémata? - Botland", "https://botland.cz/b.jpg", "https://botland.cz/p"),
        _row("A Jet Engine Bicycle (15 photos) | KLYKER.COM", "https://klyker.com/c.jpg", "https://klyker.com/p")]
REAL = [_row("Gangster portrait 1930", "https://example.com/a.jpg", "https://example.com/p"),
        _row("Al Capone in 1930", "https://upload.wikimedia.org/Al_Capone_in_1930.jpg", "https://commons.wikimedia.org/x")]


class BingSanity(Base):
    def test_unrelated_page_is_no_answer(self):
        tr = {}
        self.assertEqual(headlines.bing_images(FakeBrowser(JUNK), "Al Capone", 10, trace=tr), [])
        self.assertTrue(tr.get("degraded"))
        self.assertEqual(headlines.bing_images(FakeBrowser(JUNK[:1]), "Victor Lustig portrait", 10), [])

    def test_a_page_with_one_related_result_is_kept_whole(self):
        tr = {}
        got = headlines.bing_images(FakeBrowser(REAL + JUNK), "Al Capone photo", 10, trace=tr)
        self.assertEqual(len(got), 5)
        self.assertNotIn("degraded", tr)
        # the word may be in the page or the file name only
        got = headlines.bing_images(FakeBrowser([_row("Chicago 1931", "https://x.org/capone_mugshot.jpg")]), "Al Capone")
        self.assertEqual(len(got), 1)

    def test_accents_and_scripts(self):
        self.assertFalse(headlines._bing_unrelated("André Poisson", [{"title": "Andre Poisson, scrap dealer"}]))
        self.assertTrue(headlines._bing_unrelated("André Poisson", [{"title": "Barcelona stadium aerial"}]))
        # a query with no Latin word to compare is never judged
        self.assertFalse(headlines._bing_unrelated("金正恩", [{"title": "Barcelona stadium aerial"}]))
        self.assertFalse(headlines._bing_unrelated("photo", [{"title": "Barcelona stadium aerial"}]))

    def test_switch_off_keeps_every_result(self):
        os.environ["FRONTIER_FAST_BING_SANITY"] = "0"
        self.assertEqual(len(headlines.bing_images(FakeBrowser(JUNK), "Al Capone", 10)), 3)
        for _ in range(5):
            headlines.bing_images(FakeBrowser(JUNK), "Al Capone", 10)
        self.assertFalse(headlines._bing_resting())

    def test_three_junk_pages_rest_bing(self):
        b = FakeBrowser(JUNK)
        for _ in range(2):
            headlines.bing_images(b, "Al Capone", 10)
        self.assertFalse(headlines._bing_resting())
        headlines.bing_images(FakeBrowser(REAL), "Al Capone", 10)              # a real answer ends the streak
        for _ in range(2):
            headlines.bing_images(b, "Victor Lustig", 10)
        self.assertFalse(headlines._bing_resting())
        headlines.bing_images(b, "André Poisson", 10)                          # the third in a row
        self.assertTrue(headlines._bing_resting())
        tr, opened = {}, b.opened
        self.assertEqual(headlines.bing_images(b, "Al Capone photo", 10, trace=tr), [])
        self.assertEqual(b.opened, opened)                                     # no page opened while it rests
        self.assertTrue(tr.get("degraded"))
        self.assertEqual(headlines.bing_images(FakeBrowser(REAL), "Al Capone", 10), [])

    def test_rest_length_and_streak_from_env(self):
        os.environ["FRONTIER_BING_JUNK_STREAK"] = "1"
        os.environ["FRONTIER_BING_JUNK_REST_S"] = "0"
        headlines.bing_images(FakeBrowser(JUNK), "Al Capone", 10)
        self.assertFalse(headlines._bing_resting())                            # a rest of 0 s is over at once
        os.environ["FRONTIER_BING_JUNK_REST_S"] = "600"
        headlines.bing_images(FakeBrowser(JUNK), "Al Capone", 10)
        self.assertTrue(headlines._bing_resting())


if __name__ == "__main__":
    unittest.main()
