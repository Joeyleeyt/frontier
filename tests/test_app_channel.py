"""run_spec.json carries the channel a video is for (app.py _channel_of, 10-21): stylereuse.py keys a channel's ✨ look
on it — learned for its first video, reused by the next ones of the same channel.

- /api/run: a handle, a link or an id (or {"id"/"url"/"name"}) reaches the queued spec trimmed, at most 200 characters;
  nothing / not text = "" (no reuse);
- _run_spec: run_spec.json keeps it beside the video, where stylereuse.key_for reads it.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_app_channel -v

app.py is loaded with its heavy modules stubbed (tests.test_langs's loader). No render, no Claude.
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

from tests import test_langs as TL  # noqa: E402


class Channel(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="app-channel-"))
        self.a = TL._load_app(self.tmp)
        self.c = self.a.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _spec(self, body):
        r = self.c.post("/api/run", json=dict({"style": "documentary", "steps": ["video"], "title": "A Title"}, **body))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        specs = list(self.a.QUEUE)
        self.a.QUEUE.clear()
        return specs[0]

    def test_channel_reaches_the_spec(self):
        self.assertEqual(self._spec({"channel": " @Space Docs "})["channel"], "@Space Docs")
        self.assertEqual(self._spec({"channel": {"id": "UC123", "name": "x"}})["channel"], "UC123")
        self.assertEqual(self._spec({})["channel"], "")
        self.assertEqual(self._spec({"channel": True})["channel"], "")
        self.assertEqual(len(self._spec({"channel": "x" * 500})["channel"]), 200)

    def test_run_spec_file_keeps_it(self):
        spec = self._spec({"channel": "@Space Docs"})
        jd = self.tmp / "job"
        with mock.patch.object(self.a.mv, "job_dir", lambda t, s="": jd):
            self.a._run_spec(spec)
        self.assertEqual(json.loads((jd / "run_spec.json").read_text(encoding="utf-8"))["channel"], "@Space Docs")


if __name__ == "__main__":
    unittest.main()
