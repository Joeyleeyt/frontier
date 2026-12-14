#!/usr/bin/env python3
"""tests/test_wagami_images_1025.py — Wagami's image search as the first photo source (10-25: POST /v1/images,
4 credits a search against Brave's $5 per 1,000; the picture's own address comes free with the search).

    /usr/bin/python3 -m unittest tests.test_wagami_images_1025 -v

Offline: wagami._http, wagami.images and requests.get are fakes, the search cache lives in a temporary folder.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

from PIL import Image  # noqa: E402

import photofx  # noqa: E402
import wagami  # noqa: E402

KEY = "ytg_TESTKEY_never_shown_0123456789"
ENV = ("WAGAMI_API_KEY", "FRONTIER_FAST_WAGAMI", "FRONTIER_FAST_WAGAMI_IMAGES", "BRAVE_API_KEY", "ALGROW_API_KEY",
       "FRONTIER_SEARCH_CACHE", "FRONTIER_FAST_SEARCH_CACHE", "FRONTIER_FAST_SEARCH_BREAKER", "FRONTIER_FAST_NEG_CACHE",
       "WAGAMI_WAIT_S", "WAGAMI_PER_MIN")


class Resp:
    def __init__(self, status=200, body=None, content=b"", headers=None):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body) if body is not None else ""
        self.content = content
        self.headers = headers or {}

    @property
    def ok(self):
        return 200 <= self.status_code < 400

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def jpeg(side=600):
    b = io.BytesIO()
    Image.new("RGB", (side, side), (120, 80, 40)).save(b, "JPEG", quality=90)
    return b.getvalue()


def item(k, host="example.org", **kw):
    x = {"id": f"id{k}", "title": f"photo {k}", "url": f"https://{host}/p{k}.jpg", "page": f"https://{host}/page{k}",
         "host": host, "width": 1200, "height": 800, "format": "jpeg",
         "thumb": f"https://wagami.fun/v1/image/T{k}?w=thumb", "fetch": f"https://wagami.fun/v1/image/F{k}"}
    x.update(kw)
    return x


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wagimg_"))
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["WAGAMI_API_KEY"] = KEY
        os.environ["FRONTIER_SEARCH_CACHE"] = str(self.tmp / "cache")
        self._state = mock.patch.object(wagami, "STATE_FILE", self.tmp / "wagami_state.json")
        self._state.start()
        wagami.reset()
        wagami._CAPS.update(t=time.time(), caps={})
        photofx._SAID.clear()
        photofx._PRUNED.clear()
        for k in list(photofx.SEARCH_STATS):
            photofx.SEARCH_STATS[k] = 0
        self.sleeps = []
        self._sleep = mock.patch.object(wagami.time, "sleep", side_effect=lambda s: self.sleeps.append(s))
        self._sleep.start()
        self._ev = mock.patch.object(photofx, "_event", lambda kind, **f: None)
        self._ev.start()

    def tearDown(self):
        self._ev.stop()
        self._sleep.stop()
        self._state.stop()
        wagami.reset()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


# ── wagami.images and the errors that concern only it ───────────────────────────────────────────────────────────
class TestWagamiImages(Base):
    def http(self, answers):
        calls, answers = [], list(answers)

        def fake(method, url, **kw):
            calls.append((method, url.replace(wagami.BASE, ""), kw.get("json")))
            a = answers.pop(0)
            if isinstance(a, BaseException):
                raise a
            return a
        return calls, mock.patch.object(wagami, "_http", side_effect=fake)

    def test_body_and_items(self):
        calls, p = self.http([Resp(200, {"ok": True, "count": 3, "items": [item(1), {"id": "x", "url": "data:x"},
                                                                         item(2)]})])
        with p:
            got = wagami.images("q" * 300, limit=500, layout="wide", license="", min_width=None)
        self.assertEqual([x["id"] for x in got], ["id1", "id2"])                # no http address: dropped
        method, path, body = calls[0]
        self.assertEqual((method, path), ("POST", "/v1/images"))
        self.assertEqual(body, {"query": "q" * 200, "limit": 100, "safe": "off", "layout": "wide"})

    def test_not_permitted_stops_only_the_image_search(self):
        _, p = self.http([Resp(403, {"ok": False, "class": "not_permitted", "error": "needs images.search",
                                     "needed": "images.search"})])
        with p, self.assertRaises(wagami.WagamiError) as e:
            wagami.images("Al Capone")
        self.assertEqual(e.exception.kind, "denied")
        self.assertEqual(wagami.why_off(), "")                                 # YouTube footage still asks Wagami

    def test_out_of_credits_is_no_failure_that_rests_wagami(self):
        _, p = self.http([Resp(402, {"ok": False, "class": "out_of_credits", "error": "balance too low"})] * 3)
        with p:
            for _ in range(3):
                with self.assertRaises(wagami.WagamiError) as e:
                    wagami.images("Al Capone")
                self.assertEqual(e.exception.kind, "credits")
        self.assertEqual(wagami.why_off(), "")                                 # three failures would rest it

    def test_image_failures_never_rest_wagami_for_the_footage(self):
        import requests
        _, p = self.http([Resp(500, {"ok": False, "error": "upstream"}), Resp(502, {"ok": False}),
                          Resp(200, {"ok": False, "error": "engine"}), requests.ConnectionError("x"),
                          requests.ReadTimeout("y")])
        kinds = []
        with p:
            for _ in range(5):
                with self.assertRaises(wagami.WagamiError) as e:
                    wagami.images("Al Capone")
                kinds.append(e.exception.kind)
        self.assertEqual(kinds, ["error", "error", "error", "network", "network"])   # each asked once, no retry
        self.assertEqual(wagami.why_off(), "")                                 # 5 failures; 3 would rest it
        self.assertTrue(wagami.clips_on())

    def test_a_disabled_key_still_switches_wagami_off(self):
        _, p = self.http([Resp(403, {"ok": False, "class": "key_disabled", "error": "paused"})])
        with p, self.assertRaises(wagami.WagamiError) as e:
            wagami.images("Al Capone")
        self.assertEqual(e.exception.kind, "off")
        self.assertIn("refused", wagami.why_off())

    def test_other_calls_keep_the_old_403(self):
        _, p = self.http([Resp(403, {"ok": False, "class": "not_permitted", "error": "needs search.videos"})])
        with p, self.assertRaises(wagami.WagamiError) as e:
            wagami.search("Al Capone")
        self.assertEqual(e.exception.kind, "off")


# ── photofx: the source, its order, its cache ────────────────────────────────────────────────────────────────────
class TestPhotoSource(Base):
    def test_mapping(self):
        rel = item(3, thumb="/v1/image/T3?w=thumb", fetch="/v1/image/F3", width="n/a", height=None)
        with mock.patch.object(wagami, "images", return_value=[item(1), rel, item(4, thumb="", fetch="")]):
            got = photofx._wagami_images("Al Capone", KEY, log=lambda s: None)
        self.assertEqual(got[0], {"url": "https://example.org/p1.jpg", "thumb": "https://wagami.fun/v1/image/T1?w=thumb",
                                  "title": "photo 1", "source": "example.org", "page": "https://example.org/page1",
                                  "w": 1200, "h": 800, "fetch": "https://wagami.fun/v1/image/F1"})
        self.assertEqual(got[1]["thumb"], wagami.BASE + "/v1/image/T3?w=thumb")
        self.assertEqual(got[1]["fetch"], wagami.BASE + "/v1/image/F3")
        self.assertEqual((got[1]["w"], got[1]["h"]), (0, 0))
        self.assertEqual(got[2]["thumb"], got[2]["url"])
        self.assertNotIn("fetch", got[2])

    def test_wagami_first_brave_only_when_short(self):
        os.environ["BRAVE_API_KEY"] = "brave-test-key"
        brave = mock.Mock(return_value=[{"url": f"https://b.org/{k}.jpg", "thumb": "", "title": "", "source": "b.org"}
                                        for k in range(5)])
        with mock.patch.object(photofx, "_brave_images", brave), \
                mock.patch.object(wagami, "images", return_value=[item(k) for k in range(10)]):
            out = photofx.image_search("Al Capone", log=lambda s: None)
        self.assertEqual(len(out), 10)
        brave.assert_not_called()                                             # 10 usable from Wagami: Brave not paid
        stock = [item(k, host="www.alamy.com") for k in range(20)] + [item(k) for k in range(3)]
        with mock.patch.object(photofx, "_brave_images", brave), \
                mock.patch.object(wagami, "images", return_value=stock):
            out = photofx.image_search("Victor Lustig", log=lambda s: None)
        brave.assert_called_once()                                            # 3 usable after the stock filter
        self.assertEqual(len(out), 8)
        self.assertFalse(any("alamy" in c["url"] for c in out))

    def test_placeholder_hosts_dropped(self):
        found = [item(1, host="lookaside.fbsbx.com"), item(2)]
        with mock.patch.object(wagami, "images", return_value=found), \
                mock.patch.object(photofx, "commons_search", return_value=[]):
            out = photofx.image_search("Hôtel de Crillon", log=lambda s: None)
        self.assertEqual([c["url"] for c in out], ["https://example.org/p2.jpg"])

    def test_denied_key_breaker_skips_wagami_for_hours(self):
        os.environ["BRAVE_API_KEY"] = "brave-test-key"
        brave = mock.Mock(return_value=[{"url": "https://b.org/1.jpg", "thumb": "", "title": "", "source": "b.org"}])
        denied = mock.Mock(side_effect=wagami.WagamiError("no", kind="denied", status=403))
        logs, trace = [], {}
        with mock.patch.object(photofx, "_brave_images", brave), mock.patch.object(wagami, "images", denied), \
                mock.patch.object(photofx, "commons_search", return_value=[]):
            photofx.image_search("one", log=logs.append, trace=trace)
            photofx.image_search("two", log=logs.append)
        self.assertEqual(denied.call_count, 1)                                # the second search did not ask
        self.assertEqual(brave.call_count, 2)
        self.assertFalse(trace.get("degraded"))                               # no source "missed": negative caches on
        self.assertTrue(photofx.breaker_open("wagami-denied", KEY))
        self.assertEqual(photofx._wagami_key(), "")
        self.assertTrue(any("images.search" in s for s in logs))

    def test_broken_image_search_rests_only_itself_for_ten_minutes(self):
        busy = mock.Mock(side_effect=wagami.WagamiError("busy", kind="busy", retry=True, status=429))
        trace = {}
        with mock.patch.object(wagami, "images", busy), mock.patch.object(photofx, "commons_search", return_value=[]):
            self.assertEqual(photofx.image_search("one", log=lambda s: None, trace=trace), [])
            photofx.image_search("two", log=lambda s: None)
        self.assertEqual(busy.call_count, 1)                                  # the second search went elsewhere
        self.assertTrue(trace.get("degraded"))                                # "nothing found" is not remembered
        until = photofx._breaker_until("wagami", KEY) - time.time()
        self.assertTrue(500 < until <= 600, until)
        self.assertFalse((self.tmp / "cache" / "q" / "wagami").exists())       # a failure is never cached

    def test_a_key_refused_for_the_run_is_no_photo_source(self):
        wagami._kill("the key was refused (HTTP 401)")
        self.assertEqual(photofx._wagami_key(), "")

    def test_switch_off(self):
        os.environ["FRONTIER_FAST_WAGAMI_IMAGES"] = "0"
        asked = mock.Mock(return_value=[item(1)])
        with mock.patch.object(wagami, "images", asked), mock.patch.object(photofx, "commons_search", return_value=[]):
            photofx.image_search("Al Capone", log=lambda s: None)
        asked.assert_not_called()

    def test_no_key_no_call(self):
        os.environ.pop("WAGAMI_API_KEY")
        asked = mock.Mock(return_value=[item(1)])
        with mock.patch.object(wagami, "images", asked), mock.patch.object(photofx, "commons_search", return_value=[]):
            photofx.image_search("Al Capone", log=lambda s: None)
        asked.assert_not_called()

    def test_cache_keeps_no_link_that_ends_in_24_hours(self):
        asked = mock.Mock(return_value=[item(k) for k in range(9)])
        with mock.patch.object(wagami, "images", asked):
            first = photofx.image_search("Al Capone", log=lambda s: None)
            again = photofx.image_search("al capone", log=lambda s: None)
        self.assertEqual(asked.call_count, 1)                                 # the second answer came from the cache
        self.assertIn("fetch", first[0])
        self.assertTrue(first[0]["thumb"].startswith("https://wagami.fun/"))
        self.assertEqual(again[0]["thumb"], again[0]["url"])
        self.assertNotIn("fetch", again[0])
        kept = list((self.tmp / "cache" / "q" / "wagami").rglob("*.json"))
        self.assertEqual(len(kept), 1)
        self.assertNotIn("wagami.fun", kept[0].read_text())


# ── downloads: from the picture's own site; Wagami's copy only when the sites refused nearly all ────────────────────
class TestDownloads(Base):
    def run_fetch(self, cands, ok_hosts, min_side=300):
        gets = []

        def get(url, **kw):
            gets.append(url)
            host = photofx._host(url)
            return Resp(200, content=jpeg()) if host in ok_hosts else Resp(403, content=b"no")
        with mock.patch("requests.get", get):
            got = photofx.fetch_candidates("Al Capone", self.tmp / "f", min_side, keep=10, log=lambda s: None,
                                           cands=cands)
        return got, gets

    def cands(self, n, host="example.org"):
        return [{"url": f"https://{host}/p{k}.jpg", "thumb": f"https://{host}/p{k}.jpg", "title": "", "source": host,
                 "fetch": f"https://wagami.fun/v1/image/F{k}"} for k in range(n)]

    def test_no_paid_copy_while_the_sites_give_enough(self):
        cands = self.cands(3, "ok.org") + self.cands(9, "refuses.org")
        got, gets = self.run_fetch(cands, {"ok.org"})
        self.assertEqual(len(got), 3)
        self.assertFalse([u for u in gets if "wagami.fun" in u])

    def test_paid_copies_only_up_to_three(self):
        cands = self.cands(1, "ok.org") + self.cands(11, "refuses.org")
        got, gets = self.run_fetch(cands, {"ok.org", "wagami.fun"})
        paid = [u for u in gets if "wagami.fun" in u]
        self.assertEqual(len(paid), 2)                                        # 1 from its site + 2 copies = 3
        self.assertEqual(len(got), 3)
        self.assertEqual(photofx.SEARCH_STATS.get("paid_fetch"), 2)
        self.assertEqual([c["url"] for c, _ in got],                          # still in the search's order
                         ["https://ok.org/p0.jpg", "https://refuses.org/p0.jpg", "https://refuses.org/p1.jpg"])

    def test_no_paid_copy_of_a_picture_the_search_reports_too_small(self):
        cands = self.cands(12, "refuses.org")
        for c in cands[:6]:
            c.update(w=400, h=300)                                            # under min_side 480: the copy is too
        got, gets = self.run_fetch(cands, {"wagami.fun"}, min_side=480)
        paid = [u for u in gets if "wagami.fun" in u]
        self.assertEqual(sorted(paid), ["https://wagami.fun/v1/image/F6", "https://wagami.fun/v1/image/F7",
                                "https://wagami.fun/v1/image/F8"])

    def test_brave_candidates_have_no_paid_route(self):
        cands = [{k: v for k, v in c.items() if k != "fetch"} for c in self.cands(12, "refuses.org")]
        got, gets = self.run_fetch(cands, set())
        self.assertEqual(got, [])
        self.assertFalse([u for u in gets if "wagami.fun" in u])

    def test_paid_fetch_image_without_a_link(self):
        with mock.patch("requests.get", side_effect=AssertionError("no download")):
            self.assertIsNone(photofx.fetch_image({"url": "https://x.org/a.jpg", "source": "x.org"},
                                                  self.tmp / "a.jpg", paid=True))


if __name__ == "__main__":
    unittest.main()
