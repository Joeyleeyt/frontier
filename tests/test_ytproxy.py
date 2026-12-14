"""The user's own YouTube proxy (Robin 2026-10-16): ytproxy.test() / route_status() and Models & Keys → YouTube proxy
(studio_api: the group, the write-only address, POST /api/studio/proxy/test). Offline — requests and yt-dlp are fakes.

    python3 tests/test_ytproxy.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = Path(tempfile.mkdtemp(prefix="ytproxy_"))
os.environ["FRONTIER_ROUTE_FILE"] = str(SCRATCH / "youtube_route.json")
sys.path.insert(0, str(ROOT))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
import flask  # noqa: E402
import requests  # noqa: E402

import studio_api as sa  # noqa: E402
import ytproxy as Y  # noqa: E402

PROXY = "http://alice:s3cretPass_session-{session}@core-residential.example.net:1000"
VIDEO_JSON = json.dumps({"id": Y.TEST_VIDEO, "title": "Me at the zoo"})


class _Resp:
    def __init__(self, code):
        self.status_code = code


def _run_ok(cmd, **kw):
    return subprocess.CompletedProcess(cmd, 0, stdout=VIDEO_JSON, stderr="")


def _run_refused(cmd, **kw):
    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="ERROR: [youtube] jNQXAC9IVRw: Sign in to confirm "
                                                                  "you're not a bot. Use --cookies-from-browser")


class TestYtproxy(unittest.TestCase):
    def setUp(self):
        self._p = [mock.patch.object(Y, "_ytdlp_base", lambda: ["yt-dlp"]),
                   mock.patch.object(Y, "_env", lambda: {})]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()

    def leak(self, d):
        s = json.dumps(d)
        return any(x in s for x in ("alice", "s3cretPass", "core-residential", "example.net"))

    def test_valid_and_mask(self):
        self.assertTrue(Y.valid(PROXY) and Y.valid("socks5://u:p@h:1080") and Y.valid("https://h:443"))
        self.assertFalse(Y.valid("core-residential.example.net:1000") or Y.valid("http://a b@h:1") or Y.valid(""))
        m = Y.mask(f"Cannot connect to proxy {PROXY} (alice@core-residential.example.net)", PROXY)
        self.assertNotIn("s3cretPass", m)
        self.assertNotIn("alice", m)
        self.assertNotIn("core-residential", m)

    def test_ok_through_both_steps(self):
        seen = {}

        def get(url, proxies=None, timeout=None, headers=None):
            seen["proxies"] = proxies
            return _Resp(204)

        def run(cmd, **kw):
            seen["cmd"] = cmd
            return _run_ok(cmd)

        with mock.patch.object(requests, "get", get), mock.patch.object(Y.subprocess, "run", run):
            d = Y.test(PROXY)
        self.assertTrue(d["ok"], d)
        self.assertEqual([s["step"] for s in d["steps"]], ["proxy", "youtube"])
        px = seen["cmd"][seen["cmd"].index("--proxy") + 1]
        self.assertNotIn("{session}", px)
        self.assertIn("_session-fstest", px)                    # a throwaway session for the test
        self.assertEqual(seen["proxies"]["https"], px)
        self.assertNotIn("--cookies", seen["cmd"])
        self.assertFalse(self.leak(d))

    def test_wrong_password(self):
        def get(*a, **k):
            raise requests.exceptions.ProxyError(f"Tunnel connection failed: 407 Proxy Authentication Required ({PROXY})")

        with mock.patch.object(requests, "get", get), mock.patch.object(Y.subprocess, "run", _run_ok):
            d = Y.test(PROXY)
        self.assertFalse(d["ok"])
        self.assertEqual(len(d["steps"]), 1)
        self.assertIn("user name or password", d["note"])
        self.assertFalse(self.leak(d))

    def test_youtube_refuses_the_proxy(self):
        with mock.patch.object(requests, "get", lambda *a, **k: _Resp(204)), \
                mock.patch.object(Y.subprocess, "run", _run_refused):
            d = Y.test(PROXY)
        self.assertFalse(d["ok"])
        self.assertTrue(d["steps"][0]["ok"] and not d["steps"][1]["ok"])
        self.assertIn("refused this address too", d["note"])

    def test_other_youtube_error_is_masked(self):
        def run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=f"ERROR: Unable to connect via {PROXY}")

        with mock.patch.object(requests, "get", lambda *a, **k: _Resp(204)), mock.patch.object(Y.subprocess, "run", run):
            d = Y.test(PROXY)
        self.assertFalse(d["ok"])
        self.assertFalse(self.leak(d))

    def test_saved_one_and_nothing_saved(self):
        self.assertIn("No proxy yet", Y.test("")["note"])
        with mock.patch.object(Y, "_env", lambda: {"YTDLP_PROXY_FALLBACK": PROXY}), \
                mock.patch.object(requests, "get", lambda *a, **k: _Resp(204)), \
                mock.patch.object(Y.subprocess, "run", _run_ok):
            self.assertTrue(Y.test("")["ok"])
        self.assertEqual(Y.test("not a proxy")["note"], Y.BAD_ADDRESS)

    def test_route_status(self):
        Y.ROUTE_FILE.write_text(json.dumps({"since": time.time() - 60, "until": time.time() + 3600, "why": "x"}))
        st = Y.route_status()
        self.assertTrue(st["on"] and st["until"] > st["since"])
        Y.ROUTE_FILE.write_text(json.dumps({"since": 1, "until": 2}))
        self.assertFalse(Y.route_status()["on"])
        Y.ROUTE_FILE.unlink()
        self.assertEqual(Y.route_status(), {"on": False, "since": 0.0, "until": 0.0})


class TestModelsAndKeys(unittest.TestCase):
    def setUp(self):
        self.env_file = SCRATCH / f"env-{id(self)}.env"
        self.env_file.write_text("# test\n", encoding="utf-8")
        self._restart = (sa._RESTART["pending"], set(sa._RESTART["removed"]))
        self._p = [mock.patch.object(sa, "ENV_FILE", self.env_file), mock.patch.object(sa, "_env", lambda: {}),
                   mock.patch.object(sa, "_avatar_presenters", lambda: []),
                   mock.patch.object(sa, "_token_status", lambda: {"diet": False, "tier": "", "plan": "", "saver_on": False,
                                                                   "saver_mode": "", "saver_why": "", "budget_usd": None,
                                                                   "text": "", "help": ""})]
        for p in self._p:
            p.start()
        self.app = flask.Flask(f"ytproxy_{id(self)}")
        sa.register(self.app)
        self.client = self.app.test_client()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        sa._RESTART["pending"], sa._RESTART["removed"] = self._restart[0], self._restart[1]

    def group(self):
        d = self.client.get("/api/studio/settings").get_json()
        return d, next(g for g in d["groups"] if g["key"] == "youtube")

    def test_group_and_write_only_address(self):
        os.environ.pop("YTDLP_PROXY_FALLBACK", None)
        d, g = self.group()
        f = {x["env"]: x for x in g["fields"]}
        self.assertEqual(f["YTDLP_PROXY_FALLBACK"]["kind"], "secret")
        self.assertIsNone(f["YTDLP_PROXY_FALLBACK"]["value"])
        self.assertEqual([o["value"] for o in f["YTDLP_PROXY_FIRST"]["options"]], ["", "1"])
        self.assertIn("proxy", d)
        self.assertFalse(d["proxy"]["on"])
        r = self.client.post("/api/studio/settings", json={"values": {"YTDLP_PROXY_FALLBACK": PROXY}})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIn(f"YTDLP_PROXY_FALLBACK={PROXY}", self.env_file.read_text())
        d, g = self.group()
        f = {x["env"]: x for x in g["fields"]}
        self.assertTrue(f["YTDLP_PROXY_FALLBACK"]["set"] and f["YTDLP_PROXY_FALLBACK"]["value"] is None)
        self.assertNotIn("s3cretPass", json.dumps(d))
        r = self.client.post("/api/studio/settings", json={"values": {"YTDLP_PROXY_FIRST": "1"}})
        self.assertEqual(r.status_code, 200)
        self.assertIn("YTDLP_PROXY_FIRST=1", self.env_file.read_text())

    def test_bad_address_refused(self):
        r = self.client.post("/api/studio/settings", json={"values": {"YTDLP_PROXY_FALLBACK": "host:1000"}})
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("YTDLP_PROXY_FALLBACK", self.env_file.read_text())

    def test_test_endpoint(self):
        with mock.patch.object(sa.ytproxy, "test", lambda url="": {"ok": True, "steps": [], "note": f"got {bool(url)}"}):
            r = self.client.post("/api/studio/proxy/test", json={"url": PROXY})
            self.assertEqual(r.get_json(), {"ok": True, "steps": [], "note": "got True"})
            r = self.client.post("/api/studio/proxy/test", json={})
            self.assertEqual(r.get_json()["note"], "got False")
        r = self.client.post("/api/studio/proxy/test", json={"url": "nope"})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=1)
