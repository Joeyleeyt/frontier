"""Token diet, UI step 1: what the Studio shows of it.

- the library card / project sheet read <job>/claude_report.json (or claude_usage.jsonl when it is newer or alone):
  tokens per step, the API-list-price equivalent, what the token saver / the budget left out, answers reused;
- a render waiting for your Claude plan's limit says "Waiting for your Claude limit to reset at HH:MM"
  (<job>/claude_limit.json -> studio_api.claude_limit_for -> app.py /api/queue + /api/status -> progress/limit.js);
- Models & Keys: the Opus / 5.5 warning under the Claude model fields, CLAUDE_FALLBACK=pay_on_limit, the "Claude
  tokens" group (token saver auto/on/off, budget, response cache, plan, master switch) with its "Right now" row;
- README-TOKENS.md lists every FRONTIER_TOKEN_* switch the code reads, with its default; no A/B lever in the Studio.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_tokens_ui -v

Safe by construction: no Claude, no API, no network, no ffmpeg, no browser. .env is NOT loaded (and the Studio's .env
is a scratch file here); every job folder lives in a temporary folder (TOKENS_TEST_TMP picks it, else the system's
temp folder), removed at the end. app.py is loaded with its heavy modules stubbed (as tests.test_speed_guard does).
The JS checks run only when `node` is on PATH (an ES module is checked as a .mjs copy: `node --check x.js` passes an
ES module with a syntax error on Node 25).
"""
import contextlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_OWN_SCRATCH = not os.environ.get("TOKENS_TEST_TMP")
_SCRATCH = Path(os.environ.get("TOKENS_TEST_TMP") or tempfile.mkdtemp(prefix="tokens_ui_"))
_SCRATCH.mkdir(parents=True, exist_ok=True)

# before make_video is imported: no .env (keys, an external FRONTIER_OUTPUT), nothing under ~/.frontier
import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_CLAUDE_SLOT_DIR", str(_SCRATCH / "claude_slots"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
os.environ.setdefault("FRONTIER_LLM_CACHE_DIR", str(_SCRATCH / "llm_cache"))
sys.path.insert(0, str(ROOT))

import flask  # noqa: E402
import make_video as mv  # noqa: E402
import studio_api as sa  # noqa: E402

_TOKEN_ENV = ("FRONTIER_TOKEN_DIET", "FRONTIER_TOKEN_SAVER", "FRONTIER_CLAUDE_PLAN", "FRONTIER_CLAUDE_BUDGET_USD",
              "FRONTIER_TOKEN_METER", "FRONTIER_LLM_CACHE")
JS_TOUCHED = ["studio/js/progress/limit.js", "studio/js/pages/progress.js", "studio/js/progress/theatre.js",
              "studio/js/composer/recent.js", "studio/js/pages/projects.js", "studio/js/pages/models.js"]


def tearDownModule():
    if _OWN_SCRATCH:
        shutil.rmtree(_SCRATCH, ignore_errors=True)


@contextlib.contextmanager
def _env(**kw):
    """Set (str) or remove (None) environment variables for the block; the token switches start unset."""
    keep = {k: os.environ.get(k) for k in set(kw) | set(_TOKEN_ENV)}
    try:
        for k in _TOKEN_ENV:
            os.environ.pop(k, None)
        for k, v in kw.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        yield
    finally:
        for k, v in keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


_N = [0]


def _job(name: str = "") -> Path:
    _N[0] += 1
    d = _SCRATCH / "jobs" / f"{name or 'job'}-{_N[0]}"
    shutil.rmtree(d, ignore_errors=True)               # a TOKENS_TEST_TMP kept from an earlier run starts empty again
    d.mkdir(parents=True, exist_ok=True)
    return d


def _kind(calls, inp, out, usd, cr=0, cw=0, think=0, sub=None, api=0, web=0):
    return {"calls": calls, "errors": 0, "in": inp, "cache_read": cr, "cache_write": cw, "cache_write_1h": 0,
            "cache_write_5m": cw, "out": out, "thinking": think, "web_searches": web, "web_fetches": 0,
            "turns": calls, "usd": usd, "cli_usd": usd, "s": 3.0 * calls,
            "subscription": calls - api if sub is None else sub, "api": api, "handoff": 0, "unpriced": 0}


def _report(job: Path, run_kinds: dict, job_kinds: dict = None, diet: dict = None, written: float = None) -> dict:
    """claude_report.json in the format of requests/tokens-core-to-studio.md."""
    job_kinds = run_kinds if job_kinds is None else job_kinds
    rep = {"version": 1, "written": written or time.time(), "since": time.time() - 600,
           "run": {"kinds": run_kinds, "total": {}}, "job": {"kinds": job_kinds, "total": {},
                                                              "calls_file": "claude_usage.jsonl", "lines": 9},
           "prices_per_mtok": {"claude-sonnet-5": [2, 10]}, "note": "..."}
    if diet:
        rep["diet"] = diet
    (job / "claude_report.json").write_text(json.dumps(rep), encoding="utf-8")
    return rep


def _usage_line(kind, inp=1000, out=200, usd=0.004, billing="subscription", ok=True):
    return json.dumps({"t": time.time(), "kind": kind, "billing": billing, "model": "claude-sonnet-5", "in": inp,
                       "cache_read": 0, "cache_write": 0, "out": out, "thinking": 0, "usd": usd, "s": 1.5, "ok": ok})


class _StudioCase(unittest.TestCase):
    """studio_api on a Flask app of its own; CTX, SAFE, the .env path and the restart flag put back afterwards."""

    def setUp(self):
        self._ctx = dict(sa.CTX)
        self._safe = sa.SAFE
        self._restart = (sa._RESTART["pending"], set(sa._RESTART["removed"]))
        self.env_file = _SCRATCH / f"env-{id(self)}.env"
        self.env_file.write_text("# test\n", encoding="utf-8")
        self._p = [mock.patch.object(sa, "ENV_FILE", self.env_file),
                   mock.patch.object(sa, "_env", lambda: {}),
                   mock.patch.object(sa, "_avatar_presenters", lambda: [])]
        for p in self._p:
            p.start()
        self.app = flask.Flask(f"tokens_ui_{id(self)}")
        sa.register(self.app)
        self.client = self.app.test_client()
        with sa._TOKEN_CACHE_LOCK:
            sa._TOKEN_CACHE.clear()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        sa.CTX.clear()
        sa.CTX.update(self._ctx)
        sa.SAFE = self._safe
        sa._RESTART["pending"], sa._RESTART["removed"] = self._restart[0], self._restart[1]
        try:
            self.env_file.unlink()
        except OSError:
            pass


# ── the report: library card + project sheet ───────────────────────────────────────────────────────────────────

class ReportTests(_StudioCase):
    DIET = {"saver": {"on": True, "mode": "auto", "tier": "pro", "why": "your Claude plan is Pro", "knobs": {}},
            "budget_usd": 4.0, "spent_usd": 2.71,
            "skipped": {"topup": {"n": 2, "why": "your Claude plan is Pro", "saver": True},
                        "photofx.views": {"n": 1, "why": "token saver", "saver": True,
                                          "what": ["4 views instead of 6"]},
                        "wide": {"n": 1, "why": "$3.10 of this video's $4.00 spent", "saver": False}},
            "cache": {"hits": 14, "misses": 3, "stores": 3}}

    def test_card_from_report(self):
        job = _job()
        _report(job, {"pick": _kind(30, 300000, 40000, 1.10, cr=50000), "director": _kind(10, 70000, 30000, 0.60),
                      "topup": _kind(5, 20000, 4000, 0.10, api=2)}, diet=self.DIET)
        c = sa._claude_card(job)
        self.assertEqual(c["calls"], 45)
        self.assertAlmostEqual(c["usd"], 1.80, places=2)
        self.assertEqual(c["tokens"], 300000 + 50000 + 40000 + 70000 + 30000 + 20000 + 4000)
        self.assertEqual(c["api"], 2)
        self.assertTrue(c["saver"])
        self.assertEqual(c["left_out"], 4)

    def test_detail_groups_steps_biggest_first(self):
        job = _job()
        _report(job, {"pick": _kind(30, 300000, 40000, 1.10), "wide": _kind(20, 200000, 20000, 0.70),
                      "pick.repick": _kind(2, 9000, 900, 0.04), "director": _kind(10, 70000, 30000, 0.60),
                      "footjudge.second": _kind(8, 50000, 4000, 0.30), "footjudge.first": _kind(4, 20000, 2000, 0.1),
                      "script": _kind(9, 120000, 70000, 0.95), "weird_new_kind": _kind(1, 10, 10, 0.0)},
                job_kinds=None, diet=self.DIET)
        d = sa._token_detail(job)
        self.assertTrue(d["found"])
        labels = [r["label"] for r in d["rows"]]
        self.assertEqual(labels[0], "Footage picks")                       # pick + pick.repick, the biggest
        self.assertIn("Footage picks (wide pass)", labels)
        self.assertIn("Footage check", labels)
        self.assertIn("weird_new_kind", labels)                            # an unknown kind is shown by its name
        picks = d["rows"][0]
        self.assertEqual(picks["kinds"], ["pick", "pick.repick"])
        self.assertEqual(picks["calls"], 32)
        fj = next(r for r in d["rows"] if r["label"] == "Footage check")
        self.assertEqual(fj["calls"], 12)
        usd = [r["usd"] for r in d["rows"]]
        self.assertEqual(usd, sorted(usd, reverse=True))
        self.assertIn("API list-price equivalent", d["note"])
        self.assertNotRegex(d["note"], r"\d+\s*%")                         # never a share of a plan window
        self.assertIsNone(d["run_total"])                                  # one render: no "last render" line

    def test_diet_lines_in_plain_english(self):
        lines = sa._diet_lines(self.DIET)
        self.assertEqual(lines[0], "Token saver on (your Claude plan is Pro): left out — footage top-up (2×), extra "
                                   "photo views — 4 views instead of 6. FRONTIER_TOKEN_SAVER=off turns it off.")
        self.assertEqual(lines[1], "Claude budget: $2.71 of $4.00 at API list prices — left out past it: wide "
                                   "footage pick. The video still finished.")
        self.assertIn("Answers reused from earlier runs of the same question: 14", lines[2])
        self.assertEqual(sa._diet_lines({}), [])
        self.assertEqual(sa._diet_lines({"saver": {"on": True, "why": "FRONTIER_TOKEN_SAVER=on"}, "skipped": {}}),
                         ["Token saver on (FRONTIER_TOKEN_SAVER=on) — nothing had to be left out. "
                          "FRONTIER_TOKEN_SAVER=off turns it off."])

    def test_several_renders_show_the_last(self):
        job = _job()
        _report(job, {"pick": _kind(10, 100000, 10000, 0.3)},
                job_kinds={"pick": _kind(25, 260000, 26000, 0.8), "director": _kind(10, 70000, 30000, 0.6)})
        d = sa._token_detail(job)
        self.assertEqual(d["total"]["calls"], 35)
        self.assertEqual(d["run_total"]["calls"], 10)

    def test_calls_after_the_report_count(self):
        """The timeline editor's chat after the render: claude_usage.jsonl is newer than the report."""
        job = _job()
        _report(job, {"pick": _kind(2, 2000, 400, 0.01)}, written=time.time() - 3600)
        lines = [_usage_line("pick"), _usage_line("pick"), _usage_line("timeline.chat", 6000, 800, 0.02),
                 "not json", json.dumps([1, 2]), _usage_line("label", billing="api", ok=False)]
        (job / "claude_usage.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        d = sa._token_detail(job)
        self.assertEqual(d["source"], "calls")
        self.assertEqual(d["total"]["calls"], 4)
        self.assertEqual(d["total"]["api"], 1)
        self.assertEqual(d["total"]["errors"], 1)
        self.assertIn("Timeline editor", [r["label"] for r in d["rows"]])

    def test_only_the_call_file(self):
        job = _job()
        (job / "claude_usage.jsonl").write_text(_usage_line("director", 5000, 900, 0.03) + "\n", encoding="utf-8")
        c = sa._claude_card(job)
        self.assertEqual((c["calls"], c["usd"], c["saver"]), (1, 0.03, False))

    def test_nothing_or_garbage_is_none(self):
        job = _job()
        self.assertIsNone(sa._claude_card(job))
        self.assertFalse(sa._token_detail(job)["found"])
        (job / "claude_report.json").write_text("{not json", encoding="utf-8")
        self.assertIsNone(sa._claude_card(job))
        (job / "claude_report.json").write_text(json.dumps({"job": {"kinds": {"pick": {"calls": "x", "usd": -5,
                                                                                         "in": float("nan")}}}}),
                                                encoding="utf-8")
        self.assertIsNone(sa._claude_card(job))                            # cleaned to 0 calls: nothing to show
        self.assertEqual(sa._tok_sums({"calls": "x", "usd": -5, "in": float("nan"), "out": float("inf")}),
                         dict({k: 0 for k in sa._TOKEN_SUMS}, usd=0.0, s=0.0, tokens=0))

    def test_cached_until_the_file_changes(self):
        job = _job()
        _report(job, {"pick": _kind(3, 3000, 300, 0.01)})
        real, n = sa._read_report, [0]

        def counting(p):
            n[0] += 1
            return real(p)
        with mock.patch.object(sa, "_read_report", counting):
            sa._claude_card(job)
            sa._claude_card(job)
            self.assertEqual(n[0], 1)
            time.sleep(0.01)
            _report(job, {"pick": _kind(4, 4000, 400, 0.02), "meta": _kind(1, 100, 100, 0.001)})
            os.utime(job / "claude_report.json", (time.time() + 5, time.time() + 5))
            self.assertEqual(sa._claude_card(job)["calls"], 5)
            self.assertEqual(n[0], 2)

    def test_real_engine_report_reads_back(self):
        """make_video's own claude_report (meter lines, saver, budget, a skip) -> the Studio's reader."""
        job = _job("engine")
        with _env(FRONTIER_CLAUDE_PLAN="pro", FRONTIER_LLM_CACHE="0"):
            mv._budget_start(job)
            try:
                before = mv._meter_snapshot()
                with mv.claude_step("pick", job=job):
                    mv._meter("text", "claudecode", "claude-sonnet-5",
                              {"input_tokens": 4000, "output_tokens": 600, "cache_read_input_tokens": 1000,
                               "cache_creation_input_tokens": 0}, t0=time.time())
                with mv.claude_step("director", job=job):
                    mv._meter("text", "claudecode", "claude-sonnet-5",
                              {"input_tokens": 9000, "output_tokens": 2400}, t0=time.time())
                self.assertFalse(mv.budget_left("topup"))                 # the saver leaves the top-up out
                mv.token_skipped("photofx.views", what="4 views instead of 6")
                rep = mv.claude_report(job, before, time.time() - 60, say=lambda *a: None)
            finally:
                mv._budget_end()
        self.assertTrue((job / "claude_report.json").is_file(), rep)
        c = sa._claude_card(job)
        self.assertEqual(c["calls"], 2)
        self.assertTrue(c["saver"])
        self.assertGreaterEqual(c["left_out"], 2)
        self.assertGreater(c["usd"], 0)
        d = sa._token_detail(job)
        self.assertEqual({r["label"] for r in d["rows"]}, {"Footage picks", "Director"})
        self.assertTrue(d["diet"]["saver_on"])
        self.assertEqual(d["diet"]["budget_usd"], 4.0)
        self.assertTrue(any(s["kind"] == "topup" for s in d["diet"]["skipped"]))
        self.assertTrue(d["diet_lines"][0].startswith("Token saver on (your Claude plan is Pro): left out — footage "
                                                      "top-up"))

    def test_routes(self):
        job = _job("routed")
        _report(job, {"pick": _kind(3, 3000, 300, 0.01)}, diet=self.DIET)
        sa.CTX["job"] = lambda slug: job if slug == "routed-video" else _SCRATCH / "nope" / slug
        d = self.client.get("/api/studio/tokens/routed-video").get_json()
        self.assertTrue(d["found"])
        self.assertEqual(d["slug"], "routed-video")
        self.assertEqual(d["rows"][0]["label"], "Footage picks")
        self.assertEqual(self.client.get("/api/studio/tokens/other").status_code, 404)
        self.assertEqual(self.client.get("/api/studio/tokens/..").status_code, 404)
        self.assertEqual(self.client.get("/api/studio/tokens/a%20b").status_code, 404)
        with _env(FRONTIER_CLAUDE_PLAN="max20"):
            g = self.client.get("/api/studio/tokens").get_json()
        self.assertEqual(g["status"]["tier"], "max20")
        self.assertIsNone(g["limit"])

    def test_library_row_carries_claude(self):
        out = _SCRATCH / "libout"
        job = out / "north-korea" / "_work" / "kim-day"
        job.mkdir(parents=True, exist_ok=True)
        (job / "video.mp4").write_bytes(b"\0" * 16)                       # no ffprobe: seconds are patched out
        (job / "title.txt").write_text("Kim day\n20 minutes\n", encoding="utf-8")
        _report(job, {"pick": _kind(3, 3000, 300, 0.42)})
        bare = out / "north-korea" / "_work" / "old-one"
        bare.mkdir(parents=True, exist_ok=True)
        (bare / "video.mp4").write_bytes(b"\0" * 16)
        sa.CTX["out"] = out
        with mock.patch.object(mv, "OUTPUT_ROOT", out), mock.patch.object(sa, "_seconds", lambda *a: None), \
                mock.patch.object(sa, "_Pricing", side_effect=RuntimeError("no prices here")):
            rows = {r["slug"]: r for r in sa._job_rows(50)}
        self.assertEqual(rows["kim-day"]["claude"]["usd"], 0.42)
        self.assertIsNone(rows["old-one"]["claude"])


# ── the plan-limit wait ────────────────────────────────────────────────────────────────────────────────────────

def _limit_file(job: Path, **kw) -> dict:
    now = time.time()
    d = {"family": "all", "what": "session", "msg": "You've hit your session limit · resets 3:45pm",
         "since": now - 120, "until": now + 3600, "next": now + 600, "deadline": now + 18600, "polls": 1,
         "gave_up": False, "error": ""}
    d.update(kw)
    (job / "claude_limit.json").write_text(json.dumps(d), encoding="utf-8")
    return d


class LimitTests(unittest.TestCase):
    def test_waiting_says_the_reset_time(self):
        job = _job()
        d = _limit_file(job)
        v = sa.claude_limit_for(job, started=time.time() - 3600)
        self.assertTrue(v["waiting"])
        self.assertFalse(v["gave_up"])
        self.assertEqual(v["text"], "Waiting for your Claude limit to reset at " + sa._limit_when(d["until"]))
        self.assertIn("session limit is hit", v["sub"])
        self.assertIn("checks again at " + sa._limit_when(d["next"]), v["sub"])
        self.assertIn("nothing is sent to the paid API", v["sub"])
        self.assertEqual(v["until"], d["until"])

    def test_clock_format(self):
        now = time.time()
        self.assertRegex(sa._limit_when(now, now), r"^\d\d:\d\d$")
        self.assertRegex(sa._limit_when(now + 3 * 86400, now), r"^[A-Z][a-z]{2} \d\d [A-Z][a-z]{2} \d\d:\d\d$")

    def test_no_reset_time_known(self):
        job = _job()
        _limit_file(job, until=None, what="weekly")
        v = sa.claude_limit_for(job)
        self.assertEqual(v["text"], "Waiting for your Claude limit to reset")
        self.assertIn("weekly limit", v["sub"])

    def test_leftovers_are_ignored(self):
        job = _job()
        _limit_file(job)
        self.assertIsNone(sa.claude_limit_for(job, started=time.time() + 60))     # from a run before this one
        _limit_file(job, next=time.time() - 3600)                                 # stopped checking long ago
        self.assertIsNone(sa.claude_limit_for(job))
        _limit_file(job, gave_up=True, until=time.time() - 7200, next=time.time() - 7200,
                    deadline=time.time() - 7200)
        self.assertIsNone(sa.claude_limit_for(job))
        (job / "claude_limit.json").write_text("garbage", encoding="utf-8")
        self.assertIsNone(sa.claude_limit_for(job))
        self.assertIsNone(sa.claude_limit_for(_job()))
        self.assertIsNone(sa.claude_limit_for(None))

    def test_given_up(self):
        job = _job()
        d = _limit_file(job, gave_up=True, what="opus", family="opus", until=time.time() + 30000)
        v = sa.claude_limit_for(job)
        self.assertTrue(v["gave_up"])
        self.assertFalse(v["waiting"])
        self.assertEqual(v["text"], "Your Claude plan's Opus limit is still hit — Frontier stopped waiting "
                                    f"(it resets at {sa._limit_when(d['until'])})")
        self.assertIn("pay_on_limit", v["sub"])

    def test_live_wait_in_this_process(self):
        now = time.time()
        saved = dict(mv._LIMITS)
        try:
            mv._LIMITS.clear()
            mv._LIMITS["sonnet"] = {"family": "sonnet", "what": "sonnet", "since": now, "until": now + 900,
                                    "next": now + 300, "deadline": now + 18600, "gave_up": False, "msg": "x"}
            mv._LIMITS["opus"] = {"family": "opus", "what": "opus", "gave_up": True, "until": now + 99999}
            self.assertIsNone(sa.claude_limit_for(_job(), live=False))
            v = sa.claude_limit_for(_job(), live=True)
            self.assertEqual(v["family"], "sonnet")
            self.assertIn("Sonnet limit is hit", v["sub"])
            mv._LIMITS.pop("sonnet")
            self.assertIsNone(sa.claude_limit_for(_job(), live=True))           # a given-up wait is not "waiting"
            mv._LIMITS.clear()
            self.assertIsNone(sa._live_limit())
        finally:
            mv._LIMITS.clear()
            mv._LIMITS.update(saved)

    def test_never_imports_make_video(self):
        with mock.patch.dict(sys.modules):
            sys.modules.pop("make_video", None)
            self.assertIsNone(sa._live_limit())
            self.assertNotIn("make_video", sys.modules)


_APP_STUBS = ("avatar", "make_video", "motion", "features", "styles", "timeline", "voices", "shorts_api")


def _load_app(tmp: Path, studio=None):
    """app.py with its heavy modules stubbed (tests.test_speed_guard's way) and THIS studio_api — or `studio`
    (a stub) in its place."""
    mvs = mock.MagicMock(name="make_video")
    mvs.OUTPUT_ROOT = tmp / "out"
    mvs.find_job.side_effect = lambda slug: None
    stubs = {n: mock.MagicMock(name=n) for n in _APP_STUBS}
    stubs["make_video"] = mvs
    stubs["studio_api"] = studio if studio is not None else sa
    with mock.patch.dict(sys.modules, stubs), open(os.devnull, "w", encoding="utf-8") as devnull, \
            contextlib.redirect_stdout(devnull):
        spec = importlib.util.spec_from_file_location(f"frontier_app_tokens_ui_{id(tmp)}", str(ROOT / "app.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    mod.EXT_RUNS = tmp / "no_external_runs"
    return mod


class AppPlumbingTests(_StudioCase):
    def setUp(self):
        super().setUp()
        self.tmp = _SCRATCH / f"app-{id(self)}"
        self.tmp.mkdir(parents=True, exist_ok=True)

    def _running(self, a, slug, job, **extra):
        a.JOBS[slug] = dict({"lines": ["=== 3/4 ..."], "state": "running", "title": "A video", "style": "s",
                             "folder": str(job), "done": False, "started": time.time() - 600, "steps": ["video"]},
                            **extra)
        a.RUNNING["slug"] = slug

    def test_queue_and_status_carry_the_wait(self):
        a = _load_app(self.tmp)
        job = _job("app")
        d = _limit_file(job)
        self._running(a, "a-video", job)
        c = a.app.test_client()
        row = c.get("/api/queue").get_json()["jobs"][0]
        self.assertEqual(row["slug"], "a-video")
        self.assertEqual(row["claude_limit"]["text"],
                         "Waiting for your Claude limit to reset at " + sa._limit_when(d["until"]))
        st = c.get("/api/status/a-video").get_json()
        self.assertTrue(st["claude_limit"]["waiting"])
        (job / "claude_limit.json").unlink()                                       # the wait is over
        self.assertIsNone(c.get("/api/queue").get_json()["jobs"][0]["claude_limit"])
        self.assertIsNone(c.get("/api/status/a-video").get_json()["claude_limit"])

    def test_leftover_of_an_earlier_run_is_not_shown(self):
        a = _load_app(self.tmp)
        job = _job("app")
        _limit_file(job)
        old = time.time() - 3600
        os.utime(job / "claude_limit.json", (old, old))
        self._running(a, "a-video", job, started=time.time() - 60)
        self.assertIsNone(a.app.test_client().get("/api/queue").get_json()["jobs"][0]["claude_limit"])

    def test_done_job_has_none(self):
        a = _load_app(self.tmp)
        job = _job("app")
        _limit_file(job)
        a.JOBS["b-video"] = {"lines": [], "state": "done", "done": True, "title": "B", "folder": str(job)}
        self.assertIsNone(a.app.test_client().get("/api/status/b-video").get_json()["claude_limit"])

    def test_a_stubbed_studio_api_never_breaks_the_queue(self):
        a = _load_app(self.tmp, studio=mock.MagicMock(name="studio_api"))
        job = _job("app")
        _limit_file(job)
        self._running(a, "a-video", job)
        r = a.app.test_client().get("/api/queue")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.get_json()["jobs"][0]["claude_limit"])


# ── Models & Keys ──────────────────────────────────────────────────────────────────────────────────────────────

class SettingsTests(_StudioCase):
    def _settings(self, **env):
        env.setdefault("FRONTIER_CLAUDE_PLAN", "max5")          # never this computer's own ~/.claude.json
        with _env(**env):
            return self.client.get("/api/studio/settings").get_json()

    @staticmethod
    def _field(d, env):
        for g in d["groups"]:
            for f in g["fields"]:
                if f["env"] == env:
                    return f
        raise AssertionError(f"{env} not in the settings")

    def test_heavy_models(self):
        table = {"claude-opus-5-6": "opus", "claude-sonnet-5-6": "5.5", "claude-opus-5-5": "opus", "claude-opus-5": "opus", "opus": "opus", "claude-sonnet-5-5": "5.5",
                 "claude-sonnet-5-5-20261001": "5.5", "claude-sonnet-5": "", "sonnet": "", "claude-haiku-5-5": "",
                 "haiku": "", "claude-fable-5-1": "fable", "": "", None: "", "claude-sonnet-4-6": ""}
        for v, want in table.items():
            self.assertEqual(sa._heavy_model(v), want, v)

    def test_model_warnings_with_the_plans_recommendation(self):
        d = self._settings(FRONTIER_CLAUDE_PLAN="pro")
        for env in ("CLAUDE_UTILITY_MODEL", "CLAUDE_SCRIPT_MODEL", "CLAUDE_SCRIPT_BODY_MODEL", "CC_MODEL"):
            f = self._field(d, env)
            heavy = {o["value"]: o["heavy"] for o in f["options"]}
            self.assertIn("warn", f["tokens"])
            for kind in ("opus", "5.5", "fable"):
                self.assertIn("the limit", f["tokens"]["warn"][kind])
                self.assertIn("Recommended for your plan (Pro): Sonnet", f["tokens"]["warn"][kind])
                self.assertIn("An estimate", f["tokens"]["warn"][kind])
            if env == "CC_MODEL":
                self.assertEqual((heavy["opus"], heavy["sonnet"], heavy["haiku"]), ("opus", "", ""))
            else:
                self.assertEqual(heavy["claude-opus-5-5"], "opus")
                self.assertEqual(heavy["claude-sonnet-5-5"], "5.5")
                self.assertEqual(heavy["claude-sonnet-5"], "")
                self.assertEqual(heavy["claude-haiku-5-5"], "")
                self.assertEqual(f["tokens"]["heavy"], "")                 # the default Sonnet 5: no warning
        self.assertTrue(self._field(d, "CLAUDE_UTILITY_MODEL")["tokens"]["warn"]["opus"].startswith("Uses ~2× the limit"))
        self.assertIn("never changes the model you pick for the script",
                      self._field(d, "CLAUDE_SCRIPT_BODY_MODEL")["tokens"]["warn"]["5.5"])
        self.assertNotIn("script", self._field(d, "CLAUDE_UTILITY_MODEL")["tokens"]["warn"]["5.5"])

    def test_a_chosen_opus_is_marked_and_unknown_plan_says_so(self):
        self.env_file.write_text("CLAUDE_UTILITY_MODEL=claude-opus-5-5\nCC_MODEL=my-own-sonnet-5-5\n",
                                 encoding="utf-8")
        with mock.patch.object(mv, "_tier_from_config", return_value=("", "")):
            mv._TIER.clear()
            try:
                d = self._settings(FRONTIER_CLAUDE_PLAN=None)
            finally:
                mv._TIER.clear()
        f = self._field(d, "CLAUDE_UTILITY_MODEL")
        self.assertEqual(f["tokens"]["heavy"], "opus")
        self.assertIn("Recommended: Sonnet 5.", f["tokens"]["warn"]["opus"])
        cc = self._field(d, "CC_MODEL")
        self.assertEqual(cc["tokens"]["heavy"], "5.5")                     # a custom id, judged by the same rule
        self.assertEqual([o["heavy"] for o in cc["options"] if o["value"] == "my-own-sonnet-5-5"], ["5.5"])
        info = next(g for g in d["groups"] if g["key"] == "tokens")["fields"][0]
        self.assertTrue(info["value"].startswith("Plan not known — token saver off"), info["value"])

    def test_fallback_offers_pay_on_limit(self):
        f = self._field(self._settings(), "CLAUDE_FALLBACK")
        opt = next(o for o in f["options"] if o["value"] == "pay_on_limit")
        self.assertEqual(opt["needs"], "ANTHROPIC_API_KEY")
        self.assertIn("also when your plan's limit is hit", opt["label"])
        self.assertIn("waits for it to reset", f["help"])
        self.assertEqual(f["default"], "anthropic")

    def test_tokens_group_defaults_follow_the_lossless_rule(self):
        d = self._settings(FRONTIER_CLAUDE_PLAN="pro")
        keys = [g["key"] for g in d["groups"]]
        self.assertEqual(keys[:3], ["claude", "own_llm", "tokens"])      # (own_llm: your own provider, 7cb3059)
        g = next(g for g in d["groups"] if g["key"] == "tokens")
        envs = [f["env"] for f in g["fields"]]
        self.assertEqual(envs, ["", "FRONTIER_TOKEN_SAVER", "FRONTIER_CLAUDE_BUDGET_USD", "FRONTIER_LLM_CACHE",
                                "FRONTIER_CLAUDE_PLAN", "FRONTIER_TOKEN_DIET"])
        f = {x["env"]: x for x in g["fields"]}
        self.assertEqual(f["FRONTIER_TOKEN_SAVER"]["default"], "auto")
        self.assertEqual([o["value"] for o in f["FRONTIER_TOKEN_SAVER"]["options"]], ["auto", "on", "off"])
        self.assertEqual(f["FRONTIER_CLAUDE_BUDGET_USD"]["default"], "auto")
        self.assertEqual(f["FRONTIER_LLM_CACHE"]["default"], "1")
        self.assertEqual(f["FRONTIER_TOKEN_DIET"]["default"], "1")
        self.assertEqual(f["FRONTIER_CLAUDE_PLAN"]["default"], "")
        info = f[""]
        self.assertTrue(info["readonly"])
        self.assertEqual(info["value"], "Pro plan — token saver on · Claude budget $4.00 a video")
        self.assertEqual(d["tokens"]["tier"], "pro")
        # no A/B lever is offered in the Studio: those wait for their A/B (README-TOKENS.md)
        every = [x["env"] for gg in d["groups"] for x in gg["fields"]]
        self.assertFalse([e for e in every if e.startswith("FRONTIER_TOKEN_AB_")])

    def test_status_text_per_plan(self):
        cases = [({"FRONTIER_CLAUDE_PLAN": "max20"}, "Max 20x plan — token saver off (auto: on only for Pro) · "
                                                     "Claude budget $25.00 a video"),
                 ({"FRONTIER_CLAUDE_PLAN": "max20", "FRONTIER_TOKEN_SAVER": "on",
                   "FRONTIER_CLAUDE_BUDGET_USD": "0"}, "Max 20x plan — token saver on · no Claude budget"),
                 ({"FRONTIER_CLAUDE_PLAN": "api"}, "Paid API, no plan — token saver off (auto: on only for Pro) · "
                                                   "no Claude budget"),
                 ({"FRONTIER_CLAUDE_PLAN": "pro", "FRONTIER_TOKEN_DIET": "0"},
                  "Token diet off (FRONTIER_TOKEN_DIET=0) — Claude calls exactly as before")]
        for env, want in cases:
            with _env(**env):
                self.assertEqual(sa._token_status()["text"], want, env)

    def test_status_without_the_token_diet(self):
        fake = mock.MagicMock(spec=["OUTPUT_ROOT"])
        with mock.patch.object(sa, "_mv", lambda: fake):
            st = sa._token_status()
        self.assertFalse(st["diet"])
        self.assertEqual(st["text"], "This Frontier has no token diet yet")

    def test_presenter_group_stays_after_pictures(self):
        row = {"env": "", "label": "Kim", "kind": "info", "readonly": True, "value": "heygen", "set": True,
               "options": [], "help": ""}
        with mock.patch.object(sa, "_avatar_presenters", lambda: [row]):
            d = self._settings()
        keys = [g["key"] for g in d["groups"]]
        self.assertEqual(keys[keys.index("images") + 1], "presenter")

    def test_save_validates_the_new_fields(self):
        post = lambda values: self.client.post("/api/studio/settings", json={"values": values})  # noqa: E731
        for env, ok, bad in (("FRONTIER_TOKEN_SAVER", ["auto", "on", "off"], ["maybe", "1"]),
                             ("FRONTIER_CLAUDE_BUDGET_USD", ["auto", "4", "4.5", "0", "off", ""],
                              ["lots", "-1", "4.555", "1e9"]),
                             ("FRONTIER_LLM_CACHE", ["0", "1"], ["yes"]),
                             ("FRONTIER_CLAUDE_PLAN", ["pro", "max5", "max20", "api", ""], ["free"]),
                             ("FRONTIER_TOKEN_DIET", ["0", "1"], ["off"]),
                             ("CLAUDE_FALLBACK", ["pay_on_limit", "anthropic", ""], ["pay"])):
            for v in ok:
                r = post({env: v})
                self.assertEqual(r.status_code, 200, (env, v, r.get_json()))
            for v in bad:
                r = post({env: v})
                self.assertEqual(r.status_code, 400, (env, v))
        text = self.env_file.read_text(encoding="utf-8")
        self.assertIn("FRONTIER_TOKEN_SAVER=off", text)
        self.assertIn("CLAUDE_FALLBACK=", text)
        self.assertNotIn("maybe", text)


# ── README-TOKENS.md ───────────────────────────────────────────────────────────────────────────────────────────

class ReadmeTests(unittest.TestCase):
    README = ROOT / "README-TOKENS.md"

    @staticmethod
    def _code_switches() -> set:
        """Every FRONTIER_TOKEN_* name the code reads: written out, or built by a lever helper — _token_on / _tok /
        _lever ("X" -> FRONTIER_TOKEN_X), _ab / _token_ab ("X" -> FRONTIER_TOKEN_AB_X)."""
        names = set()
        for p in list(ROOT.glob("*.py")) + list((ROOT / "farm").glob("*.py")):
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            names |= set(re.findall(r"FRONTIER_TOKEN_[A-Z0-9_]*[A-Z0-9]", text))
            for m in re.finditer(r"""\b_(token_on|tok|lever|ab|token_ab)\(\s*["']([A-Z0-9_]+)["']""", text):
                names.add(("FRONTIER_TOKEN_AB_" if m.group(1) in ("ab", "token_ab") else "FRONTIER_TOKEN_") + m.group(2))
        # name templates (FRONTIER_TOKEN_AB_HAIKU_<KIND>, FRONTIER_TOKEN_<NAME>), not switches of their own
        return {n for n in names if not n.endswith("_") and n not in ("FRONTIER_TOKEN_AB", "FRONTIER_TOKEN_AB_HAIKU")}

    def test_every_switch_is_listed_with_a_default(self):
        text = self.README.read_text(encoding="utf-8")
        listed = set(re.findall(r"FRONTIER_TOKEN_[A-Z0-9_]*[A-Z0-9]", text))
        code = self._code_switches()
        self.assertGreater(len(code), 40)                         # the scan found the diet's switches at all
        self.assertEqual(sorted(code - listed), [], "switches the code reads but README-TOKENS.md does not list")
        rows = dict(re.findall(r"^\|\s*`?(FRONTIER_TOKEN_[A-Z0-9_]+)`?\s*\|\s*`?([^|`]*?)`?\s*\|", text, re.M))
        self.assertEqual(sorted(n for n in code if n not in rows), [], "every switch has a row: | name | default |")
        for name in ("FRONTIER_LLM_CACHE", "FRONTIER_CLAUDE_BUDGET_USD", "FRONTIER_CLAUDE_PLAN",
                     "CLAUDE_FALLBACK=pay_on_limit"):
            self.assertIn(name, text)

    def test_ab_levers_default_off_and_say_their_ab(self):
        text = self.README.read_text(encoding="utf-8")
        for row in re.findall(r"^\|\s*`?(FRONTIER_TOKEN_AB_[A-Z0-9_]+)`?\s*\|([^\n]*)$", text, re.M):
            name, rest = row
            self.assertRegex(rest, r"\b(off|0)\b", f"{name}: an A/B lever is OFF by default")

    def test_no_promises_about_plan_windows(self):
        text = self.README.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"\d+\s*%\s*(of\s+)?(your|a|the)\s+(5-hour|five-hour|weekly|session)?\s*(window|limit)")
        self.assertIn("measured", text.lower())


# ── the Studio's JavaScript (node, when it is there) ───────────────────────────────────────────────────────────

@unittest.skipUnless(shutil.which("node"), "node is not on PATH")
class JsTests(unittest.TestCase):
    def setUp(self):
        self.dir = _SCRATCH / f"js-{id(self)}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def test_syntax_of_every_touched_file(self):
        for rel in JS_TOUCHED:
            dst = self.dir / (Path(rel).stem + ".mjs")
            shutil.copyfile(ROOT / rel, dst)
            r = subprocess.run(["node", "--check", str(dst)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, f"{rel}: {r.stderr[-400:]}")

    def test_limit_texts(self):
        shutil.copyfile(ROOT / "studio/js/progress/limit.js", self.dir / "limit.mjs")
        until = int(time.time()) + 1800
        script = (f"import * as L from {json.dumps((self.dir / 'limit.mjs').as_uri())};\n"
                  f"const now = {until - 1800} * 1000;\n"
                  f"const w = {{waiting: true, until: {until}, next: {until - 1200}, what: 'weekly'}};\n"
                  "console.log(JSON.stringify([L.limitText(w, now), L.limitSub(w, now), L.limitShort(w, now),\n"
                  "  L.limitText({waiting: true, until: null}, now), L.hasLimit(null), L.hasLimit({}),\n"
                  "  L.limitText({gave_up: true, text: 'given up'}, now), L.clockOf(0)]));\n")
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                           timeout=60, env=dict(os.environ))
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout.strip().splitlines()[-1])
        hm = time.strftime("%H:%M", time.localtime(until))
        same_day = time.strftime("%Y%m%d", time.localtime(until)) == time.strftime("%Y%m%d", time.localtime(until - 1800))
        if same_day:
            self.assertEqual(got[0], f"Waiting for your Claude limit to reset at {hm}")
            self.assertEqual(got[2], f"Waiting for Claude · {hm}")
        else:
            self.assertTrue(got[0].startswith("Waiting for your Claude limit to reset at ") and got[0].endswith(hm))
        self.assertIn("weekly limit is hit", got[1])
        self.assertIn("nothing is sent to the paid API", got[1])
        self.assertEqual(got[3], "Waiting for your Claude limit to reset")
        self.assertEqual(got[4:6], [False, False])
        self.assertEqual(got[6], "given up")
        self.assertEqual(got[7], "")


if __name__ == "__main__":
    unittest.main()
