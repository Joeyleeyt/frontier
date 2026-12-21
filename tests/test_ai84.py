"""ai84 (ai84.py) against a pretend api.ai84.pro: nothing here reaches the internet or needs a key."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["FRONTIER_VOICE_OUTAGES"] = str(Path(tempfile.mkdtemp()) / "outages.json")

import requests                                                  # noqa: E402

import ai84                                                      # noqa: E402
import voices                                                    # noqa: E402

KEY = "test-not-a-key"
SRT = "1\n00:00:00,000 --> 00:00:01,000\nHello there.\n"
TONE = Path(tempfile.mkdtemp()) / "tone.mp3"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=d=2", str(TONE)], check=True)


class R:
    def __init__(self, code=200, body=None, content=b"", headers=None):
        self.status_code, self._b, self.headers = code, body, headers or {}
        self.content = content or json.dumps(body or {}).encode()
        self.text = self.content.decode("utf-8", "replace")

    def json(self):
        if self._b is None:
            raise ValueError("no json")
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(str(self.status_code))


class Fake:
    """api.ai84.pro: `posts` are answered in order, then every post is taken; `polls` are the job's states in order."""

    def __init__(self, posts=(), polls=()):
        self.posts, self.polls, self.sent, self.seen = list(posts), list(polls), [], []

    def post(self, url, headers=None, json=None, timeout=0):
        assert url == ai84.BASE + "/v2/text-to-speech/async", url
        assert headers["xi-api-key"] == KEY
        self.sent.append(json)
        if self.posts:
            return self.posts.pop(0)
        return R(201, {"success": True, "job_id": f"job{len(self.sent)}", "task_id": f"task{len(self.sent)}", "status": "queued"})

    def get(self, url, headers=None, params=None, timeout=0):
        self.seen.append(url)
        if url.startswith("https://cdn.test/"):
            assert "xi-api-key" not in (headers or {}), "the key left for another host"
            return R(200, content=SRT.encode()) if url.endswith(".srt") else R(200, content=TONE.read_bytes())
        assert headers["xi-api-key"] == KEY
        if url.endswith("/transcript"):
            return R(200, content=SRT.encode())
        if "/v2/text-to-speech/async/" in url:
            j = self.polls.pop(0) if self.polls else done()
            return j if isinstance(j, R) else R(200, {"success": True, "job": j})
        if url.endswith("/v1/shared-voices"):
            self.params = params
            return R(200, {"voices": [{"voice_id": "qkskiKFtn5qTrNTRzb6M", "name": "Frank Brown", "gender": "male"}],
                           "has_more": True})
        if url.endswith("/v1/credits"):
            return R(200, {"success": True, "credits": 10000, "hasPaid": True})
        raise AssertionError(url)


def done(srt=True):
    return {"status": "done", "audioUrl": "https://cdn.test/a.mp3", "transcriptUrl": "https://cdn.test/a.srt" if srt else None,
            "updatedAt": 1705314615000}


def engine(env=None):
    """make_video itself, speaking as a channel with an ElevenLabs voice."""
    import make_video as mv
    mv.STYLE_INFO["t84"] = {"voice": {"voice_id": "qkskiKFtn5qTrNTRzb6M", "provider": "ai33"}}
    mv.STYLE_VOICE["t84"], mv.STYLE_VOICE_PROVIDER["t84"] = "qkskiKFtn5qTrNTRzb6M", "ai33"
    return mv


class T(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.slept = []
        for p in (mock.patch.dict(os.environ, {"AI84_API_KEY": KEY, "VOICE_PROVIDER": "ai84"}),
                  mock.patch.object(ai84.time, "sleep", self.slept.append),
                  mock.patch.object(voices, "_env", lambda: dict(os.environ))):
            p.start()
            self.addCleanup(p.stop)

    def run_block(self, fake, text="Hello there.", vid="qkskiKFtn5qTrNTRzb6M"):
        mv = engine()
        with mock.patch.object(requests, "post", fake.post), mock.patch.object(requests, "get", fake.get):
            ai84.tts_block(mv, text, self.dir / "a.mp3", self.dir / "a.srt", vid, "t84")

    def test_reads(self):
        f = Fake(polls=[{"status": "queued"}, {"status": "processing", "progress": 40}, R(502), {"status": "queued"}, done()])
        self.run_block(f, vid="elevenlabs_qkskiKFtn5qTrNTRzb6M")
        self.assertGreater((self.dir / "a.mp3").stat().st_size, 1024)
        self.assertIn("Hello there.", (self.dir / "a.srt").read_text(encoding="utf-8"))
        self.assertEqual(f.sent[0]["voice_id"], "qkskiKFtn5qTrNTRzb6M")
        self.assertEqual(f.sent[0]["model_id"], "eleven_v4")
        self.assertTrue(f.sent[0]["with_transcript"])
        self.assertFalse((self.dir / voices.TASKS).exists())

    def test_busy_waits(self):
        f = Fake(posts=[R(429, {"error": "CONCURRENCY_LIMIT_EXCEEDED"}, headers={"Retry-After": "7"})])
        self.run_block(f)
        self.assertEqual(len(f.sent), 2)
        self.assertIn(7.0, self.slept)

    def test_refusals_are_filed(self):
        for resp, kind in ((R(402, {"error": "Insufficient credits", "message": "x"}), "credit"),
                           (R(401, {"error": "Authentication failed"}), "credit"),
                           (R(403, {"error": "PAID_USER_REQUIRED"}), "credit"),
                           (R(400, {"error": "Invalid input", "message": "voice"}), "refused")):
            with self.assertRaises(RuntimeError) as c:
                self.run_block(Fake(posts=[resp]))
            self.assertEqual(voices._failure(c.exception), kind, str(c.exception))
            self.assertNotIn(KEY, str(c.exception))

    def test_failed_jobs(self):
        for cat, kind in ((1, "refused"), (2, "down")):
            j = {"status": "failed", "errorMessage": "This voice is not available, please choose another one.",
                 "errorCategory": cat, "errorMessageKey": "k"}
            with self.assertRaises(RuntimeError) as c:
                self.run_block(Fake(polls=[j]))
            self.assertEqual(voices._failure(c.exception), kind)

    def test_left_job_is_not_paid_twice(self):
        k = voices.task_key("ai84", "qkskiKFtn5qTrNTRzb6M", "eleven_v4", "Hello there.")
        voices.task_put(self.dir, k, "job9|task9")
        f = Fake()
        self.run_block(f)
        self.assertEqual(f.sent, [])
        self.assertTrue(any(u.endswith("/job9") for u in f.seen))

    def test_long_text_is_joined(self):
        f = Fake()
        with mock.patch.object(ai84, "CHUNK_CHARS", 40):
            self.run_block(f, text="The first sentence is here for you. The second sentence is here for you. And a third one too.")
        self.assertEqual(len(f.sent), 3)
        self.assertEqual((self.dir / "a.srt").read_text(encoding="utf-8").count("-->"), 3)
        import make_video as mv
        self.assertAlmostEqual(mv._audio_dur(self.dir / "a.mp3"), 6.0, delta=0.5)

    def test_who_reads(self):
        mv = engine()
        with mock.patch.object(mv, "VOICE_PROVIDER", "ai84"), mock.patch.object(mv, "AI33_API_KEY", "x"):
            self.assertEqual(mv._voice_provider("t84"), "ai84")
            mv.STYLE_VOICE["t84"] = "minimax_123"                # a voice ai84 cannot read stays where it is
            self.assertEqual(mv._voice_provider("t84"), "ai33")
            mv.STYLE_VOICE["t84"] = "qkskiKFtn5qTrNTRzb6M"
            self.assertEqual(voices.failover_order(mv, "t84", "ai84")[0], "ai84")
            os.environ.pop("AI84_API_KEY")                       # no key: as before
            self.assertEqual(mv._voice_provider("t84"), "ai33")
            self.assertNotIn("ai84", voices.failover_order(mv, "t84", "ai33"))

    def test_speak_block_uses_it(self):
        mv, f = engine(), Fake()
        with mock.patch.object(mv, "VOICE_PROVIDER", "ai84"), mock.patch.object(requests, "post", f.post), \
                mock.patch.object(requests, "get", f.get):
            self.assertEqual(voices.speak_block(mv, "Hello there.", self.dir / "b.mp3", self.dir / "b.srt",
                                                "qkskiKFtn5qTrNTRzb6M", "t84"), "ai84")

    def test_library_and_balance(self):
        f = Fake()
        with mock.patch.object(requests, "get", f.get):
            d = voices.library("ai84", "elevenlabs", "Frank", "male", "en", 2)
            self.assertEqual((d["voices"][0]["id"], d["more"], f.params["page"]), ("qkskiKFtn5qTrNTRzb6M", True, 1))
            import studio_api
            row = studio_api._bal_ai84({"AI84_API_KEY": KEY})
            self.assertEqual(row["state"] if "state" in row else row.get("status"), "low")
        env = json.dumps(studio_api._PROVIDERS, default=str)
        self.assertIn("AI84_API_KEY", env)


if __name__ == "__main__":
    unittest.main()
