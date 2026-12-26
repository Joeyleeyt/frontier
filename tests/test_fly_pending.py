"""fly/pending.py: the check the "Deploy to Fly" button runs before it deploys. Offline: flyctl is never called."""
import importlib.util
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
s = importlib.util.spec_from_file_location("fly_pending", ROOT / "fly/pending.py")
P = importlib.util.module_from_spec(s)
s.loader.exec_module(P)


def run(machines: dict, answers: dict) -> int:
    """machines: app -> [ids started]; answers: (app, path) -> dict, or an Exception to raise."""
    def fly(*a, timeout=120):
        if a[0] == "machines":
            return json.dumps([{"id": i, "state": "started"} for i in machines[a[3]]])
        app, path = a[-1], a[3].split("7860")[1]
        got = answers[(app, path)]
        if isinstance(got, Exception):
            raise got
        return "some flyctl noise\n" + json.dumps(got)
    with mock.patch.object(P, "fly", fly), redirect_stdout(io.StringIO()):
        return P.main()


IDLE = {("frontier-helper", "/api/queue"): {"busy": False, "jobs": [{"state": "done"}]},
        ("frontier-helper", "/api/mystery/films"): {"films": [{"state": "done"}, {"state": "review"}]}}


class Pending(unittest.TestCase):
    def test_all_idle(self):
        self.assertEqual(run({"frontier-studio": [], "frontier-helper": ["h"]}, IDLE), 0)

    def test_a_video_or_a_film_is_generating(self):
        busy_q = {**IDLE, ("frontier-studio", "/api/queue"): {"busy": True, "jobs": [{"state": "running", "title": "X"}]}}
        self.assertEqual(run({"frontier-studio": ["m"], "frontier-helper": ["h"]}, busy_q), 1)
        queued = {**IDLE, ("frontier-helper", "/api/queue"): {"busy": False, "jobs": [{"state": "queued"}]}}
        self.assertEqual(run({"frontier-studio": [], "frontier-helper": ["h"]}, queued), 1)
        for st in ("queued", "writing", "building", "limit"):
            film = {**IDLE, ("frontier-helper", "/api/mystery/films"): {"films": [{"state": st}]}}
            self.assertEqual(run({"frontier-studio": [], "frontier-helper": ["h"]}, film), 1, st)

    def test_no_answer_is_not_a_yes(self):
        dead = {**IDLE, ("frontier-helper", "/api/queue"): RuntimeError("timeout")}
        self.assertEqual(run({"frontier-studio": [], "frontier-helper": ["h"]}, dead), 2)


if __name__ == "__main__":
    unittest.main()
