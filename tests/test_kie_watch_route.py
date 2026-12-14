#!/usr/bin/env python3
"""tests/test_kie_watch_route.py — the kie watch lane asks a Gemini route kie still serves (youtube._kie_log): 10-22 a
Windows buyer's 26-min render got "The channel is not supported" from api.kie.ai/gemini-2.5-flash (gone from kie's
market) on every video and the lane went dead for the run. A gone route moves to the next one and is remembered; an
outage or a refused key is not a gone route; KIE_WATCH_ROUTES replaces the list.

    python3 tests/test_kie_watch_route.py
"""
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import youtube as yt  # noqa: E402

GONE = "api.kie.ai said: The channel is not supported"
BUSY = "api.kie.ai said: Network error, please try again later."
KEY = "api.kie.ai HTTP 401: {\"code\":401,\"msg\":\"You do not have access permissions\"}"


class TestKieWatchRoute(unittest.TestCase):
    def setUp(self):
        self.sleeps, self.asked = [], []
        self._saved = (yt.time.sleep, yt._kie_upload, yt._copy_to_upload, yt._chat_log, yt._env)
        self._env_saved = os.environ.pop("KIE_WATCH_ROUTES", None)
        yt.time.sleep = self.sleeps.append
        yt._kie_upload = lambda path: "https://kie.example/clip.mp4"
        yt._copy_to_upload = lambda vid, work, span=None: Path("clip.mp4")
        yt._KIE_ROUTES_GONE.clear()

    def tearDown(self):
        yt.time.sleep, yt._kie_upload, yt._copy_to_upload, yt._chat_log, yt._env = self._saved
        os.environ.pop("KIE_WATCH_ROUTES", None)
        if self._env_saved is not None:
            os.environ["KIE_WATCH_ROUTES"] = self._env_saved
        yt._KIE_ROUTES_GONE.clear()

    def _answers(self, by_route: dict):
        def chat(endpoint, key, model, part, prompt):
            route = endpoint.split("/")[3]
            self.asked.append(route)
            out = by_route.get(route, RuntimeError(GONE))
            if isinstance(out, Exception):
                raise out
            return out
        yt._chat_log = chat

    def test_gone_route_moves_on_and_is_remembered(self):
        first, second = yt.KIE_WATCH_ROUTES[0], yt.KIE_WATCH_ROUTES[1]
        self._answers({first: RuntimeError(GONE), second: "00:01 a Concorde lands"})
        self.assertEqual(yt._kie_log("vid", "watch", Path(".")), "00:01 a Concorde lands")
        self.assertEqual(self.asked, [first, second])
        self.assertEqual(self.sleeps, [])                        # a gone route is not waited on
        self.asked.clear()
        self.assertEqual(yt._kie_log("vid2", "watch", Path(".")), "00:01 a Concorde lands")
        self.assertEqual(self.asked, [second])                   # the gone one is not asked again this run

    def test_no_route_left_is_a_dead_lane(self):
        self._answers({})                                        # every route: not supported
        with self.assertRaises(RuntimeError) as cm:
            yt._kie_log("vid", "watch", Path("."))
        self.assertEqual(yt.failure_kind(cm.exception), "dead")
        self.assertEqual(len(self.asked), len(yt.KIE_WATCH_ROUTES))
        self.asked.clear()
        with self.assertRaises(RuntimeError) as cm:              # later in the run: nothing asked, still dead
            yt._kie_log("vid2", "watch", Path("."))
        self.assertEqual(self.asked, [])
        self.assertEqual(yt.failure_kind(cm.exception), "dead")

    def test_busy_gateway_is_retried_on_the_same_route(self):
        first = yt.KIE_WATCH_ROUTES[0]
        self._answers({first: RuntimeError(BUSY)})
        with self.assertRaises(RuntimeError):
            yt._kie_log("vid", "watch", Path("."))
        self.assertEqual(self.asked, [first, first, first])      # 0 + 20 + 60 s, never the next route
        self.assertEqual(self.sleeps, [20, 60])
        self.assertEqual(yt._KIE_ROUTES_GONE, set())

    def test_refused_key_is_not_a_gone_route(self):
        first = yt.KIE_WATCH_ROUTES[0]
        self._answers({first: RuntimeError(KEY)})
        with self.assertRaises(RuntimeError) as cm:
            yt._kie_log("vid", "watch", Path("."))
        self.assertEqual(self.asked, [first])
        self.assertEqual(yt.failure_kind(cm.exception), "dead")   # the key, via HTTP 401
        self.assertEqual(yt._KIE_ROUTES_GONE, set())

    def test_env_list_replaces_the_routes(self):
        os.environ["KIE_WATCH_ROUTES"] = " gemini-4-argon-openai , /gemini-3-8-flash-openai/ "
        self._answers({"gemini-3-8-flash-openai": "ok"})
        self.assertEqual(yt._kie_log("vid", "watch", Path(".")), "ok")
        self.assertEqual(self.asked, ["gemini-4-argon-openai", "gemini-3-8-flash-openai"])

    def test_cite_tags_are_dropped(self):
        first = yt.KIE_WATCH_ROUTES[0]
        self._answers({first: "* **00:00** – A man speaks in front of a Concorde[cite: 1].\n00:04 hangar [cite: 2, 3]"})
        self.assertEqual(yt._kie_log("vid", "watch", Path(".")),
                         "* **00:00** – A man speaks in front of a Concorde.\n00:04 hangar")

    def test_no_route_is_the_old_gone_one(self):
        self.assertNotIn("gemini-2.5-flash", " ".join(yt.KIE_WATCH_ROUTES))


if __name__ == "__main__":
    unittest.main(verbosity=2)
