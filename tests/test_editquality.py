#!/usr/bin/env python3
"""tests/test_editquality.py — the ✨ AI Style edit-quality fixes of 2026-10-16 (Robin on the plain Hamhung film: "the
edit must be mega good"), offline: no model call, no download, no credits, nothing written outside a temporary folder.

    python3 tests/test_editquality.py            (or: python3 -m unittest tests.test_editquality -v)

  XEDIT by default   autostyle._xedit_default / _xedit_palette / _xedit_long_guard: every ✨ look carries look.v6.xedit,
                     AUTOSTYLE_XEDIT=0 / a "no effects" brief / 3D keep it off, a film over 12 min stays measured
                     (~15 % compositions, max 2 a minute, no voice pace, the look's own edit genome — not 26 cuts/min)
  effects floor      autostyle._fx_floor: >= 2 transitions that land and >= 2 treatments, tragedy / brief gates kept,
                     idempotent counts
  restore upgrade    autostyle.upgrade / restore: an older ✨ look gets XEDIT + the floor once, saved
  reflearn access    reflearn._download / _flat: a YouTube refusal retries once through the residential proxy;
                     learn.json records why a learn failed; autostyle._relearn_due / relearn_if_due / learn_style
  motion6            ensure() x3 on a synthetic held number card: byte-identical after the first, the figure stays in
                     frame, a renumbered segment is moved from the original (never a move on a move)
  packaging          package_frontier.learned_ok, .shipignore, farm._skip
"""
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
_TMP = Path(tempfile.mkdtemp(prefix="editq_"))
_HIST0 = os.environ.get("AUTOSTYLE_HISTORY")
os.environ["AUTOSTYLE_HISTORY"] = str(_TMP / "history.json")       # the anti-repeat / XEDIT memory: a test file only
for _k in ("AUTOSTYLE_XEDIT", "AUTOSTYLE_XEDIT_UPGRADE", "AUTOSTYLE_LEARN_RETRY", "AUTOSTYLE_XEDIT_LONG_MIN",
           "FRONTIER_BURST_WORKER", "FARM_JOB_KEY", "RUNPOD_POD_ID", "FARM_POD_ID", "AUTOSTYLE_LEARN"):
    os.environ.pop(_k, None)

import autostyle as A  # noqa: E402
import reflearn as R  # noqa: E402

QUIET = lambda *a, **k: None  # noqa: E731
DOC = json.loads((HERE / "styles" / "documentary.json").read_text(encoding="utf-8"))
STYLISED_FX = {"whip_blur", "zoom_through", "leak_burst", "glitch_slice", "crt_off", "halation_hot", "tiltshift_miniature",
               "vhs_tape"}


class Env:
    """Set / clear environment variables for one block."""

    def __init__(self, **kw):
        self.kw, self.old = kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = os.environ.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def look_of(title: str, minutes: int = 30, brief: str = ""):
    """(style, genome) as autostyle.build makes them (offline design, the Documentary channel's file)."""
    with Env(AUTOSTYLE_BRIEF=brief or None):
        d = A.design(None, title, "English", minutes, offline=True, log=QUIET, brief=brief)
    g = d["genome"]
    st = A.build(g, {"documentary": copy.deepcopy(DOC)}, "documentary", title=title, log=QUIET)
    return st, g


def shown(fx_list: list) -> set:
    """the transition devices a viewer gets (devices.py: one transition per cut, in list order)"""
    seen, ids = set(), set()
    for t in fx_list:
        if t.get("at") == "sparse_any" or t.get("at") not in seen:
            ids.add(t["id"])
            seen.add(t.get("at"))
    return ids


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
class TestXeditDefault(unittest.TestCase):
    def test_short_and_long(self):
        st, g = look_of("How FTX Lost $8 Billion Overnight", 8)
        A._xedit_default(st, g, "documentary", 8, QUIET)
        x = st["look"]["v6"]["xedit"]
        self.assertEqual((x["family"], x["intro"], x["share"], x["by"]), ("auto", "pages", A.XEDIT_SHARE, "autostyle"))
        self.assertNotIn("pace", x)                      # a short film: XEDIT's own pace (palette default 165 wpm)
        self.assertNotIn("edit_pace", x)
        st, g = look_of("Hamhung: The Factory City That Starved in Silence", 30)
        A._xedit_default(st, g, "documentary", 30, QUIET)
        x = st["look"]["v6"]["xedit"]
        self.assertEqual((x["share"], x["pace"], x["edit_pace"], x["max"], x["long"]),
                         (A.XEDIT_SHARE_LONG, False, False, 60, True))
        st, g = look_of("Hamhung: The Factory City That Starved in Silence", 30)
        A._xedit_default(st, g, "documentary", 0, QUIET)          # length unknown: measured, no cap
        x = st["look"]["v6"]["xedit"]
        self.assertEqual((x["share"], x["pace"], x.get("max")), (A.XEDIT_SHARE_LONG, False, None))
        self.assertEqual(st["look"]["v6"].get("edit"), True)     # the switch alone never touches the edit genome

    def test_off_switches(self):
        st, g = look_of("How FTX Lost $8 Billion Overnight", 30)
        with Env(AUTOSTYLE_XEDIT="0"):
            A._xedit_default(st, g, "documentary", 30, QUIET)
        self.assertNotIn("xedit", st["look"]["v6"])
        for brief in ("No effects please, keep it calm.", "only real footage", "bez efektů", "ohne Effekte",
                      "Without motion graphics."):
            st, g = look_of("How FTX Lost $8 Billion Overnight", 30)
            A._xedit_default(st, g, "documentary", 30, QUIET, brief=brief)
            self.assertNotIn("xedit", st["look"]["v6"], brief)
        st, g = look_of("How FTX Lost $8 Billion Overnight", 30)
        A._xedit_default(st, g, "documentary", 30, QUIET, brief="Make it epic, fast cuts, lots of energy.")
        self.assertIn("xedit", st["look"]["v6"])
        st, g = look_of("How FTX Lost $8 Billion Overnight", 30)
        A._xedit_default(st, g, "3d", 30, QUIET)
        self.assertNotIn("xedit", st["look"]["v6"])
        st, g = look_of("How FTX Lost $8 Billion Overnight", 30)
        g["analysis"]["job_3d"] = True
        A._xedit_default(st, g, "documentary", 30, QUIET)
        self.assertNotIn("xedit", st["look"]["v6"])

    def test_channel_switch_kept(self):
        st, g = look_of("How FTX Lost $8 Billion Overnight", 30)
        st["look"]["v6"]["xedit"] = {"share": 0.35, "family": "intel"}
        A._xedit_default(st, g, "documentary", 30, QUIET)
        x = st["look"]["v6"]["xedit"]
        self.assertEqual((x["family"], x["share"], x["pace"]), ("intel", A.XEDIT_SHARE_LONG, False))
        st["look"]["v6"]["xedit"] = {"share": 0.35, "family": "intel", "long_guard": False}
        A._xedit_default(st, g, "documentary", 30, QUIET)
        self.assertEqual(st["look"]["v6"]["xedit"], {"share": 0.35, "family": "intel", "long_guard": False})
        st["look"]["v6"]["xedit"] = {"off": True}
        A._xedit_default(st, g, "documentary", 30, QUIET)
        self.assertEqual(st["look"]["v6"]["xedit"], {"off": True})

    def test_palette_long_guard(self):
        from xedit import palette as XP
        st, g = look_of("Hamhung: The Factory City That Starved in Silence", 30)
        A._xedit_default(st, g, "documentary", 30, QUIET)
        A._xedit_palette(None, st, g, "Hamhung: The Factory City That Starved in Silence", "documentary", QUIET)
        lk = st["look"]
        self.assertTrue(lk["v6"]["xedit"].get("palette"), "the title's edit palette")
        self.assertIs(lk["v6"]["xedit"]["pace"], False)          # no voice speed-up: the asked length stays
        self.assertIs(lk["v6"]["edit"], True)                    # not EDIT_PACE (26 cuts a minute)
        self.assertTrue(lk.get("brand"), "one brand kit")
        st, g = look_of("How FTX Lost $8 Billion Overnight", 8)
        A._xedit_default(st, g, "documentary", 8, QUIET)
        A._xedit_palette(None, st, g, "How FTX Lost $8 Billion Overnight", "documentary", QUIET)
        self.assertEqual(st["look"]["v6"]["xedit"]["pace"], {"wpm": 165})
        self.assertEqual(st["look"]["v6"]["edit"]["rate"], XP.EDIT_PACE["rate"])

    def test_palette_untouched_without_switch(self):
        st = {"look": {"v6": {"edit": True}, "accent": ["#fff"]}}
        before = json.dumps(st, sort_keys=True)
        out = A._xedit_palette(None, st, {"analysis": {"genre": ["espionage"]}}, "T", "documentary", QUIET)
        self.assertEqual(json.dumps(out, sort_keys=True), before)

    def test_job_minutes(self):
        job = _TMP / "job_minutes"
        job.mkdir(exist_ok=True)
        self.assertEqual(A._job_minutes(job, 0), 0.0)
        (job / "script_length.json").write_text(json.dumps({"minutes": 25, "est_min": 24.1}))
        self.assertEqual(A._job_minutes(job, 0), 25.0)
        (job / "run_spec.json").write_text(json.dumps({"minutes": 30}))
        self.assertEqual(A._job_minutes(job, 0), 30.0)
        self.assertEqual(A._job_minutes(job, 8), 8.0)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
class TestFxFloor(unittest.TestCase):
    TITLES = ("Hamhung: The Factory City That Starved in Silence", "How FTX Lost $8 Billion Overnight",
              "The FBI Agent Who Spied for Moscow for 22 Years", "Chernobyl: The Night Reactor 4 Exploded",
              "How Leicester City Won the Premier League at 5000-1")

    def test_floor_every_title(self):
        for minutes in (8, 30):
            for t in self.TITLES:
                st, g = look_of(t, minutes)
                A._xedit_default(st, g, "documentary", minutes, QUIET)
                A._xedit_palette(None, st, g, t, "documentary", QUIET)
                A._fx_floor(st, g, minutes, QUIET)
                fx = st["look"]["fx"]
                self.assertGreaterEqual(len(shown(fx["transitions"])), 2, (t, minutes, fx["transitions"]))
                self.assertGreaterEqual(len({x["id"] for x in fx["treatments"]}), 2, (t, minutes, fx["treatments"]))
                self.assertLessEqual(len(fx["transitions"]), 4)
                if g["analysis"].get("tragedy"):
                    ids = {x["id"] for x in fx["transitions"] + fx["treatments"]}
                    self.assertFalse(ids & STYLISED_FX, (t, ids))

    def test_museum_world_gets_a_second_transition(self):
        an = A.offline_analysis("Hamhung: The Factory City That Starved in Silence")
        g = A.validate(an, {"world": "museum_exhibit", "name": "Museum"}, {}, [], 30,
                       "Hamhung: The Factory City That Starved in Silence")
        st = A.build(g, {"documentary": copy.deepcopy(DOC)}, "documentary", title="t", log=QUIET)
        before = shown(st["look"]["fx"]["transitions"])
        A._fx_floor(st, g, 30, QUIET)
        after = shown(st["look"]["fx"]["transitions"])
        self.assertGreaterEqual(len(after), 2, (before, after))
        self.assertTrue(before <= after, "the world's own devices stay")

    def test_idempotent_and_long_counts(self):
        st, g = look_of("How FTX Lost $8 Billion Overnight", 30)
        A._fx_floor(st, g, 30, QUIET)
        one = json.dumps(st["look"]["fx"], sort_keys=True)
        maxes = [t["max"] for t in st["look"]["fx"]["transitions"]]
        A._fx_floor(st, g, 30, QUIET)
        self.assertEqual(json.dumps(st["look"]["fx"], sort_keys=True), one)
        A._fx_floor(st, g, 8, QUIET)                     # the same genome on a short film: counts back to the base
        self.assertTrue(all(a >= b for a, b in zip(maxes, [t["max"] for t in st["look"]["fx"]["transitions"]])))

    def test_no_effects_brief(self):
        st, g = look_of("The FBI Agent Who Spied for Moscow for 22 Years", 30, brief="No effects, hard cuts only.")
        before = json.dumps(st["look"]["fx"], sort_keys=True)
        self.assertEqual(A._fx_floor(st, g, 30, QUIET), [])
        self.assertEqual(json.dumps(st["look"]["fx"], sort_keys=True), before)

    def test_brief_ban_holds(self):
        st, g = look_of("How FTX Lost $8 Billion Overnight", 30)
        g["analysis"]["brief"] = dict(g["analysis"].get("brief") or {}, ban_fx=["flash_white", "freeze_punch"])
        g["transitions"] = [t for t in g["transitions"] if t["id"] not in ("flash_white",)]
        g["footage"]["treatments"] = [t for t in g["footage"]["treatments"] if t["id"] != "freeze_punch"]
        A._fx_floor(st, g, 30, QUIET)
        ids = {x["id"] for x in st["look"]["fx"]["transitions"] + st["look"]["fx"]["treatments"]}
        self.assertFalse(ids & {"flash_white", "freeze_punch"}, ids)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
class TestRestoreUpgrade(unittest.TestCase):
    def _old_job(self, name: str, minutes: int = 30):
        job = _TMP / name
        if job.exists():
            shutil.rmtree(job)
        job.mkdir()
        t = "Hamhung: The Factory City That Starved in Silence"
        st, g = look_of(t, minutes)
        A._finish_style(st, g, "documentary", job, t)
        st["auto"]["title"] = t
        (job / "run_spec.json").write_text(json.dumps({"minutes": minutes}))
        A.save(job, st)                                   # a look made before 10-16: no XEDIT, no floor, no "upgraded"
        return job, st

    def test_upgrade_once(self):
        job, st = self._old_job("job_upgrade")
        st = json.loads((job / A.FILE).read_text(encoding="utf-8"))
        done = A.upgrade(None, job, st, "documentary", QUIET)
        self.assertIn("XEDIT", done)
        saved = json.loads((job / A.FILE).read_text(encoding="utf-8"))
        x = saved["look"]["v6"]["xedit"]
        self.assertEqual((x["share"], x["pace"], x["edit_pace"]), (A.XEDIT_SHARE_LONG, False, False))
        self.assertIs(saved["look"]["v6"]["edit"], True)
        self.assertEqual(saved["auto"]["upgraded"]["v"], A.UPGRADE_V)
        self.assertGreaterEqual(len(shown(saved["look"]["fx"]["transitions"])), 2)
        self.assertEqual(A.upgrade(None, job, saved, "documentary", QUIET), [])     # once

    def test_upgrade_switches(self):
        job, st = self._old_job("job_upgrade_off")
        with Env(AUTOSTYLE_XEDIT_UPGRADE="0"):
            self.assertEqual(A.upgrade(None, job, st, "documentary", QUIET), [])
        with Env(RUNPOD_POD_ID="pod-1"):
            self.assertEqual(A.upgrade(None, job, st, "documentary", QUIET), [])
        with Env(AUTOSTYLE_XEDIT="0"):
            done = A.upgrade(None, job, st, "documentary", QUIET)
        self.assertNotIn("XEDIT", done)
        self.assertNotIn("xedit", st["look"]["v6"])

    def test_restore_wiring(self):
        job, st = self._old_job("job_restore")
        calls = []
        old = (A.register, A.genkit, A.relearn_if_due)
        try:
            A.register = lambda st, engine, motion_mod=None: calls.append("register") or st["name"]
            A.genkit = lambda st, job, log=None, invalidate=False: calls.append("genkit") or ""
            A.relearn_if_due = lambda engine, job, st, channel="documentary", log=None: calls.append("relearn")
            eng = types.SimpleNamespace(log=QUIET, _EXTRA="", set_extra=lambda t: None)
            name = A.restore(eng, job, st["name"], "documentary")
        finally:
            A.register, A.genkit, A.relearn_if_due = old
        self.assertEqual(name, st["name"])
        self.assertEqual(calls, ["relearn", "genkit", "register"])
        self.assertIn("xedit", json.loads((job / A.FILE).read_text(encoding="utf-8"))["look"]["v6"])


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
class FakeYT(types.ModuleType):
    """the youtube module as reflearn sees it: a fallback proxy that switches on at the first refusal"""

    def __init__(self, fallback: bool):
        super().__init__("youtube")
        self.on, self.fallback, self.switched = False, fallback, []

    def _env(self, k):
        return "http://proxy.invalid:1" if (k == "YTDLP_PROXY_FALLBACK" and self.fallback) else ""

    def _proxy_on(self):
        return self.on

    def _proxy_switch(self, why):
        self.switched.append(why)
        self.on = True

    def ytdlp(self, vid=""):
        return ["yt-dlp"] + (["--proxy", f"http://127.0.0.1:9/{vid}"] if self.on else [])

    def blocked(self, *_a):
        return False


class FakeRun:
    """subprocess.run for yt-dlp: refused without a proxy, a file / search rows through it"""

    def __init__(self):
        self.cmds = []

    def __call__(self, cmd, **kw):
        self.cmds.append(list(cmd))
        proxied = "--proxy" in cmd
        if not proxied:
            return subprocess.CompletedProcess(cmd, 1, "", "ERROR: [youtube] x: Sign in to confirm you're not a bot. "
                                                             "Use --cookies-from-browser or --cookies")
        if "--flat-playlist" in cmd:
            row = {"id": "abc123", "title": "A documentary", "view_count": 50000, "duration": 1200, "channel": "C"}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(row) + "\n", "")
        out = cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4")
        Path(out).write_bytes(b"\0" * 60_000)
        return subprocess.CompletedProcess(cmd, 0, "", "")


class TestReflearnAccess(unittest.TestCase):
    def setUp(self):
        self._yt = sys.modules.get("youtube")
        self._run = R.subprocess.run
        del R._YT_REFUSED[:]
        del R._VIA_PROXY[:]

    def tearDown(self):
        if self._yt is None:
            sys.modules.pop("youtube", None)
        else:
            sys.modules["youtube"] = self._yt
        R.subprocess.run = self._run
        del R._YT_REFUSED[:]

    def test_download_retries_through_the_proxy(self):
        yt, run = FakeYT(True), FakeRun()
        sys.modules["youtube"] = yt
        R.subprocess.run = run
        d = _TMP / "dl"
        d.mkdir(exist_ok=True)
        got = R._download("vid42", 0, 30, d / "sec0.mp4", timeout=30)
        self.assertTrue(got.is_file())
        self.assertEqual(len(run.cmds), 2)
        self.assertNotIn("--proxy", run.cmds[0])
        self.assertIn("--proxy", run.cmds[1])
        self.assertEqual(len(yt.switched), 1)
        self.assertIn("vid42", R._VIA_PROXY)
        self.assertFalse(R._YT_REFUSED)

    def test_download_refused_without_a_proxy(self):
        yt, run = FakeYT(False), FakeRun()
        sys.modules["youtube"] = yt
        R.subprocess.run = run
        d = _TMP / "dl2"
        d.mkdir(exist_ok=True)
        with self.assertRaises(RuntimeError) as cm:
            R._download("vid43", 0, 30, d / "sec0.mp4", timeout=30)
        self.assertIn("bot check", str(cm.exception))
        self.assertEqual(len(run.cmds), 1)
        self.assertTrue(R._YT_REFUSED)

    def test_search_retries_through_the_proxy(self):
        yt, run = FakeYT(True), FakeRun()
        sys.modules["youtube"] = yt
        R.subprocess.run = run
        rows = R._flat("ytsearch15:hamhung documentary")
        self.assertEqual([r["id"] for r in rows], ["abc123"])
        self.assertEqual(len(run.cmds), 2)

    def test_failure_record(self):
        c = R.Clock(1, QUIET)
        c.block("youtube_refused", "bot check")
        c.block("no_watch_key", "no Gemini key")
        c.block("youtube_refused", "again")                     # one row per kind
        with Env(YTDLP_PROXY=None, YTDLP_PROXY_FALLBACK=None, GEMINI_API_KEY=None, OPENLUX_API_KEY=None,
                 ALGROW_API_KEY=None):
            f = R.failure(c)
        self.assertEqual((f["failed"], f["retry"], len(f["blocked"])), ("youtube_refused", True, 2))
        self.assertEqual(f["access"], {"proxy": False, "watch_key": False, "library": 0.0})
        c2 = R.Clock(1, QUIET)
        c2.block("no_reference", "nothing")
        self.assertEqual((R.failure(c2)["failed"], R.failure(c2)["retry"]), ("no_reference", False))
        self.assertEqual(R._watch_fail("no Gemini key"), "no_watch_key")
        self.assertEqual(R._watch_fail("gemini HTTP 403: PERMISSION_DENIED"), "no_watch_key")
        self.assertEqual(R._watch_fail("the step's time is up"), "budget")
        self.assertEqual(R._watch_fail("openlux-gemini HTTP 503: overloaded"), "model_unavailable")

    def test_learn_writes_why(self):
        job = _TMP / "job_learn"
        if job.exists():
            shutil.rmtree(job)
        job.mkdir()
        old = R._learn

        def fake(engine, title, job_, genome, an, clock, work, channel, minutes):
            clock.block("youtube_refused", "bot check")
            clock.block("no_watch_key", "no Gemini key")
            return None
        try:
            R._learn = fake
            with Env(AUTOSTYLE_LEARN="1"):
                self.assertIsNone(R.learn(None, "T", job, {"analysis": {}}, log=QUIET))
        finally:
            R._learn = old
        lj = json.loads((job / "reflearn" / "learn.json").read_text(encoding="utf-8"))
        self.assertEqual((lj["result"], lj["failed"], lj["retry"]), (None, "youtube_refused", True))
        self.assertIn("access", lj)


class TestRelearn(unittest.TestCase):
    def _g(self, learned=None):
        g = {"analysis": {"genre": ["history_modern"], "tone": ["serious"]}, "title": "T"}
        if learned is not None:
            g["learned"] = learned
        return g

    def test_due_rules(self):
        keyless = dict(YTDLP_PROXY=None, YTDLP_PROXY_FALLBACK=None, GEMINI_API_KEY=None, OPENLUX_API_KEY=None,
                       ALGROW_API_KEY=None)
        rec = {"failed": "youtube_refused", "retry": True, "tries": 1, "t": 0,
               "blocked": [{"kind": "youtube_refused"}, {"kind": "no_watch_key"}],
               "access": {"proxy": False, "watch_key": False, "library": 0.0}}
        with Env(**keyless):
            due, why = A._relearn_due(self._g(dict(rec)), None, None, "T")
            self.assertFalse(due)
            self.assertIn("YouTube proxy", why)                 # what would fix it
        with Env(**dict(keyless, YTDLP_PROXY_FALLBACK="http://u:p@proxy.invalid:1")):
            due, why = A._relearn_due(self._g(dict(rec)), None, None, "T")
            self.assertTrue(due, why)
            self.assertFalse(A._relearn_due(self._g(dict(rec, tries=3)), None, None, "T")[0])
            with Env(AUTOSTYLE_LEARN_RETRY="0"):
                self.assertFalse(A._relearn_due(self._g(dict(rec)), None, None, "T")[0])
        content = {"failed": "kit_invalid", "retry": False, "tries": 1, "t": 0, "blocked": [{"kind": "kit_invalid"}],
                   "access": {"proxy": False, "watch_key": False, "library": 0.0}}
        with Env(**dict(keyless, GEMINI_API_KEY="k")):
            self.assertFalse(A._relearn_due(self._g(dict(content)), None, None, "T")[0])
        old = R.access
        try:
            R.access = lambda *a, **k: {"proxy": False, "watch_key": False, "library": 0.5}
            self.assertTrue(A._relearn_due(self._g(dict(content)), None, None, "T")[0])   # the library grew
        finally:
            R.access = old
        busy = dict(rec, failed="render_gate", blocked=[{"kind": "render_gate"}], t=0)
        with Env(**keyless):
            self.assertTrue(A._relearn_due(self._g(busy), None, None, "T")[0])           # a later run

    def test_old_learn_json(self):
        job = _TMP / "job_oldlearn"
        (job / "reflearn").mkdir(parents=True, exist_ok=True)
        (job / "reflearn" / "learn.json").write_text(json.dumps({"title": "T", "result": None, "report": {},
                                                                 "version": "1.1-reflearn"}))
        with Env(YTDLP_PROXY_FALLBACK="http://u:p@proxy.invalid:1"):
            due, why = A._relearn_due(self._g(), job, None, "T")
            self.assertTrue(due, why)
            self.assertFalse(A._relearn_due(self._g({"failed": "unknown", "tries": 1}), job, None, "T")[0])
        (job / "reflearn" / "learn.json").write_text(json.dumps({"result": {"ref": "x"}}))
        self.assertFalse(A._relearn_due(self._g(), job, None, "T")[0])

    def test_relearn_if_due(self):
        job = _TMP / "job_relearn"
        if job.exists():
            shutil.rmtree(job)
        (job / "reflearn").mkdir(parents=True)
        (job / "reflearn" / "learn.json").write_text(json.dumps({"result": None, "version": "1.1-reflearn"}))
        st = {"name": "auto-x-0000", "look": {}, "auto": {"title": "T", "genome": self._g()}}
        old = R.learn
        got = {}

        def fake_learn(engine, title, job_, genome, log=print, minutes=0, channel="documentary"):
            got["title"] = title
            return {"ref": "war_x", "from": "library", "style_name": "X", "kit": "genkit_x", "types": ["a"],
                    "report": {"total_min": 0.1, "total_usd": 0.0}}
        try:
            R.learn = fake_learn
            with Env(YTDLP_PROXY_FALLBACK="http://u:p@proxy.invalid:1", AUTOSTYLE_LEARN="1"):
                with Env(FRONTIER_BURST_WORKER="1"):
                    self.assertFalse(A.relearn_if_due(None, job, st, log=QUIET))
                self.assertTrue(A.relearn_if_due(None, job, st, log=QUIET))
        finally:
            R.learn = old
        self.assertEqual(got["title"], "T")
        saved = json.loads((job / A.FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["auto"]["genome"]["learned"]["ref"], "war_x")

    def test_learn_style_records_failure(self):
        job = _TMP / "job_ls"
        if job.exists():
            shutil.rmtree(job)
        job.mkdir()
        old = R.learn

        def fake_learn(engine, title, job_, genome, log=print, minutes=0, channel="documentary"):
            (Path(job_) / "reflearn").mkdir(parents=True, exist_ok=True)
            (Path(job_) / "reflearn" / "learn.json").write_text(json.dumps({
                "result": None, "blocked": [{"kind": "youtube_refused", "why": "bot check"}], "failed": "youtube_refused",
                "retry": True, "access": {"proxy": False, "watch_key": False, "library": 0.0}, "version": R.VERSION}))
            return None
        try:
            R.learn = fake_learn
            with Env(AUTOSTYLE_LEARN="1"):
                g = A.learn_style(None, "T", job, self._g(), {"genome": self._g()}, log=QUIET)
                self.assertEqual((g["learned"]["failed"], g["learned"]["retry"], g["learned"]["tries"]),
                                 ("youtube_refused", True, 1))
                # a language version (kept genome) with that record: no access yet -> kept as it is, no learn
                calls = []
                R.learn = lambda *a, **k: calls.append(1)
                with Env(YTDLP_PROXY=None, YTDLP_PROXY_FALLBACK=None, GEMINI_API_KEY=None, OPENLUX_API_KEY=None,
                         ALGROW_API_KEY=None):
                    A.learn_style(None, "T", _TMP / "job_ls_cz", copy.deepcopy(g), None, log=QUIET)
                self.assertEqual(calls, [])
        finally:
            R.learn = old


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _card(path: Path, secs: float = 20.0, box_at: float = 8.0) -> None:
    """a held number card: a textured plate (edges everywhere: the box reads full-bleed) with a white figure near the
    right edge that arrives after a lead hold"""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(7)
    tile = rng.integers(60, 190, size=(1080 // 12 + 1, 1920 // 12 + 1)).astype("uint8")
    plate = np.kron(tile, np.ones((12, 12), dtype="uint8"))[:1080, :1920]
    png = path.with_suffix(".png")
    Image.fromarray(plate).convert("RGB").save(png)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-t", f"{secs}", "-i", str(png),
                    "-vf", f"drawbox=x=1700:y=480:w=180:h=120:color=white@1:t=fill:enable='gte(t,{box_at})',"
                           "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-r", "30",
                    str(path)], check=True)
    png.unlink()


def _white_box(video: Path, t: float):
    """(x0, x1, w) of the white figure in the frame at t (None when it is not there)"""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw[:1920 * 1080], dtype=np.uint8).reshape(1080, 1920)
    ys, xs = np.nonzero(a > 235)
    if len(xs) < 500:
        return None
    return int(xs.min()), int(xs.max()), int(xs.max() - xs.min() + 1)


def _sha(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg")
class TestMotion6(unittest.TestCase):
    def test_idempotent_card(self):
        import motion6 as M6
        job = _TMP / "job_m6"
        if job.exists():
            shutil.rmtree(job)
        (job / "segments").mkdir(parents=True)
        (job / "motion").mkdir()
        src = job / "motion" / "doc_h1234abcd_number.mp4"
        self.assertEqual(M6.classify("motion", src), "card")    # docgfx cards: no page turn
        seg = job / "segments" / "seg_007.mp4"
        _card(seg)
        rep1 = M6.ensure(seg, "motion", src, 20.0, 7, log=QUIET)
        self.assertTrue(rep1["moved"], rep1)
        self.assertEqual(rep1["cls"], "card")
        self.assertEqual(rep1["rot_deg"], [0.0, 0.0])
        self.assertEqual(rep1["box"], [round(b, 3) for b in M6.SAFE])   # the textured plate reads full-bleed
        s1 = _sha(seg)
        self.assertTrue((job / "segments" / ".m6src" / f"{M6._sha(seg)}.mp4").is_file())
        for t in (8.5, 12.0, 16.0, 19.9):                         # the figure stays whole and in frame
            b = _white_box(seg, t)
            self.assertIsNotNone(b, t)
            self.assertGreater(b[0], 0, (t, b))
            self.assertLess(b[1], 1919, (t, b))
            self.assertGreaterEqual(b[2], 178, (t, b))
        seg.with_suffix(".m6").unlink()                            # what self-review does before it asks again
        rep2 = M6.ensure(seg, "motion", src, 20.0, 7, log=QUIET)
        self.assertTrue(rep2.get("same"), rep2)
        self.assertEqual(_sha(seg), s1)
        rep3 = M6.ensure(seg, "motion", src, 20.0, 7, log=QUIET)  # the .m6 record: nothing to do
        self.assertEqual(_sha(seg), s1)
        self.assertEqual(rep3["stamp"], M6._stamp(seg))
        seg8 = job / "segments" / "seg_008.mp4"                    # the timeline renumbers: another slot, same file
        seg.replace(seg8)
        rep4 = M6.ensure(seg8, "motion", src, 20.0, 8, log=QUIET)
        self.assertTrue(rep4.get("again") and rep4["moved"], rep4)
        widths = [(_white_box(seg8, t) or (0, 0, 0))[2] for t in (8.5, 12.0, 16.0, 19.9)]
        self.assertLessEqual(max(widths), 180 * 1.09, widths)     # one move (card push <= 7 %), never two on top
        self.assertGreaterEqual(min(widths), 178, widths)

    def test_plan_move_keeps_card_content(self):
        import motion6 as M6
        m = M6.plan_move("card", 7, 20.0, (0.01, 0.01, 0.99, 0.99))   # reads full-bleed: the title-safe area stays
        self.assertEqual(m["box"], [round(b, 3) for b in M6.SAFE])
        for cls in ("photo", "document"):                              # a photo / a page may crop its margins
            self.assertIsNone(M6.plan_move(cls, 7, 20.0, (0.01, 0.01, 0.99, 0.99))["box"], cls)
        m = M6.plan_move("card", 7, 20.0, (0.012, 0.3, 0.6, 0.7))     # near one edge: a move that keeps it in view
        self.assertGreater(m["push"], 0.0)
        self.assertTrue(M6._fits(m["z0"], 0.5 + m["dx0"] / M6.W, 0.5 + m["dy0"] / M6.H, abs(m["r0"]), (0.012, 0.3, 0.6, 0.7)))
        m = M6.plan_move("card", 7, 20.0, (0.001, 0.3, 0.999, 0.7))   # content on both edges: the card holds
        self.assertEqual((m["push"], round(m["drift_px"], 3)), (0.0, 0.0))


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
class TestPackaging(unittest.TestCase):
    def test_learned_whitelist(self):
        import importlib.util
        pkg = HERE.parent / "basic video app" / "package_frontier.py"
        if not pkg.is_file():
            self.skipTest("package_frontier.py is not beside Frontier")
        argv = sys.argv[:]
        sys.argv = [str(pkg)]
        try:
            spec = importlib.util.spec_from_file_location("pf_test", pkg)
            pf = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(pf)
        finally:
            sys.argv = argv
        root = _TMP / "fr"
        for rel in ("learned/kitx/meta.json", "learned/kitx/spec.json", "learned/kitx/STYLE.md", "learned/kitx/kit/kit.js",
                    "learned/kitx/kit/kit.json", "learned/kitx/sheets/ref_sheet1.jpg", "learned/kitx/notes.md",
                    "learned/newstudy/transcript.md", "learned/newstudy/refs/frame.jpg", "learned/quest/game_example.json",
                    "learned/copies/mine/kit/kit.json", "learned/top.md", "make_video.py"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("x")
        ok = {rel for rel in ("learned/kitx/meta.json", "learned/kitx/spec.json", "learned/kitx/STYLE.md",
                              "learned/kitx/kit/kit.js", "learned/kitx/kit/kit.json", "learned/quest/game_example.json",
                              "make_video.py")}
        for p in root.rglob("*"):
            if p.is_file():
                rel = p.relative_to(root)
                self.assertEqual(pf.learned_ok(root, rel), rel.as_posix() in ok, rel)

    def test_shipignore_and_farm(self):
        lines = [x.split("#", 1)[0].strip() for x in (HERE / ".shipignore").read_text(encoding="utf-8").splitlines()]
        self.assertNotIn("learned/", lines)
        for want in ("learned/*/sheets/*", "learned/copies/", "learned/hacker/", "learned/history/",
                     "learned/when-earth-had-supermountains/", "xedit/build/cache/", "xedit/library/previews/",
                     "xedit/test/", "xedit/library/build/crops/"):
            self.assertIn(want, lines)
        self.assertNotIn("xedit/library/build/", lines)            # frames.json ships
        try:
            from farm import farm as F
        except Exception as e:                                     # noqa: BLE001
            self.skipTest(f"farm.farm does not import here: {e}")
        self.assertTrue(F._skip("xedit/build/cache/0a1b.json"))
        self.assertTrue(F._skip("xedit/library/previews/cobra.x.jpg"))
        self.assertTrue(F._skip("xedit/library/build/tone/k.png"))
        self.assertFalse(F._skip("xedit/library/build/frames.json"))
        self.assertFalse(F._skip("xedit/library/cobra.json"))
        self.assertTrue(F._skip("learned/business_brandglow/kit/kit.js"))   # a pod never learns a style


def tearDownModule():
    shutil.rmtree(_TMP, ignore_errors=True)
    if _HIST0 is None:
        os.environ.pop("AUTOSTYLE_HISTORY", None)
    else:
        os.environ["AUTOSTYLE_HISTORY"] = _HIST0


if __name__ == "__main__":
    unittest.main(verbosity=2)
