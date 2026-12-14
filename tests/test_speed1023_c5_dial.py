#!/usr/bin/env python3
"""tests/test_speed1023_c5_dial.py — the Quality dial (Robin 2026-10-22: "if they select 10 out of 10 the render will be
long, really long, but the quality will be insane; if they select low, the opposite").

What is pinned here:
- quality.py: the level (run_spec.json "quality" > FRONTIER_QUALITY > 7, 1-10, 0 and below = not set,
  FRONTIER_QUALITY_DIAL=0 = 7), the tiers (Fast 1-3, Balanced 4-6, High 7-8, Insane 9-10), level 7 = today's numbers,
  every tier's knobs named in the "high" table, env vars set by hand winning over a knob (env_or_knob / knob_unless),
  start_run (the run's level into FRONTIER_QUALITY, a different pick written into an existing run_spec.json, never a
  new file), wired() (a knob counts once its reader file names it; in this merged tree every knob is read), the tier
  lines and time multipliers built from the wired knobs only — Insane's creative levers included, a knob whose env var
  is set by hand left out (by_hand) — studio_info with the server's default, reuse_notes (Express footage picked again
  by a later run without Express; a look THIS run made the library way named later — library_look_made), library_look;
- make_video: run_pipeline called on its own (the CLI, rerender_timeline.py) takes the job's level for its run and puts
  FRONTIER_QUALITY back; budget_usd scales the auto budget by the running job's level; the run's level row in
  _timings.jsonl;
- autostyle.relearn_if_due: a Fast / Balanced run never spends the learn's retry (library mode researches nothing);
- app.py: POST /api/run puts "quality" into every spec while the dial is on (and "footage_express": true for Fast),
  nothing while it is off; _run_spec writes it to run_spec.json, hands quality= to run_custom and puts
  FRONTIER_QUALITY back afterwards; /api/channels sends the tiers and the server's default; the farm queue hands the
  level to assets.prepare and the pod (spec "quality" + env), brings a stale run_spec.json to the pick, forwards
  FRONTIER_QUALITY_DIAL, tells the pod FRONTIER_FOOTAGE_EXPRESS=0 when Express is refused on purpose;
- make_video.run_custom: FRONTIER_QUALITY is this video's level before the look and the pipeline run, and is put back
  when it ends; its log line; Express footage of a faster run is picked again;
- rendertime.py: runs made at another tier than High do not measure today's render time; each run of a job wears its
  own level (the run's "quality" row; else only the last run takes run_spec.json's);
- the Studio (node, when it is there): the pill's level is remembered per channel, the server's default otherwise, sent
  in both payloads only while the dial is on, and the render estimate scales with the server's multiplier; the touched
  JS files parse;
- c5_hooks.md (the knobs in other clusters' files): every hook is merged — its `new` block is in the tree once, its
  `old` block only inside it — the files compile, and quality.wired() finds every knob.

    cd Frontier && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1023_c5_dial -v

Offline by construction: no Claude, no API, no network, no ffmpeg, no browser; .env is not loaded; every job folder is
a temporary folder; app.py is loaded with its heavy modules stubbed and its start check (preflight) stubbed out.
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
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="c5_dial_test_"))

# before make_video is imported: no .env (keys, an external FRONTIER_OUTPUT), nothing under ~/.frontier
import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_CLAUDE_SLOT_DIR", str(_SCRATCH / "claude_slots"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
os.environ.setdefault("FRONTIER_LLM_CACHE_DIR", str(_SCRATCH / "llm_cache"))
sys.path.insert(0, str(ROOT))

import quality  # noqa: E402

_ENV = ("FRONTIER_QUALITY", "FRONTIER_QUALITY_DIAL", "XEDIT_BUDGET_S", "AUTOSTYLE_LEARN", "FRONTIER_SELFREVIEW_ROUNDS",
        "FRONTIER_FOOTAGE_EXPRESS", "FRONTIER_EXPRESS_REPICK", "REFLEARN_BUDGET_MIN", "FOOTJUDGE_TRIES",
        "FRONTIER_CLAUDE_BUDGET_USD", "FRONTIER_CLAUDE_PLAN")
# every knob a hook reads, written into fake reader files: quality.wired(root=_ALL) is then every knob but one
_ALL = _SCRATCH / "all_wired"
for _k, _rel in quality.READERS.items():
    if _rel:
        (_ALL / _rel).parent.mkdir(parents=True, exist_ok=True)
        with open(_ALL / _rel, "a", encoding="utf-8") as _f:
            _f.write(f'x = quality.knob("{_k}", job)\n')


def tearDownModule():
    shutil.rmtree(_SCRATCH, ignore_errors=True)


_N = [0]


def _job(spec: dict = None) -> Path:
    _N[0] += 1
    job = _SCRATCH / f"job-{_N[0]}"
    job.mkdir(parents=True, exist_ok=True)
    if spec is not None:
        (job / "run_spec.json").write_text(json.dumps(spec), encoding="utf-8")
    return job


class _Clean(unittest.TestCase):
    """Every test starts and ends with none of the dial's env vars."""

    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in _ENV}
        for k in _ENV:
            os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ── quality.py ──────────────────────────────────────────────────────────────────────────────────────────────────────

class LevelTests(_Clean):
    def test_default_is_seven(self):
        self.assertEqual(quality.level(), 7)
        self.assertEqual(quality.level(_job()), 7)                 # a job without run_spec.json
        self.assertEqual(quality.tier(), "high")

    def test_env_and_clamp(self):
        for raw, want in (("3", 3), ("12", 10), ("0", 7), ("-4", 7), ("0.4", 7), ("6.6", 7), ("abc", 7), ("", 7)):
            os.environ["FRONTIER_QUALITY"] = raw
            self.assertEqual(quality.level(), want, raw)

    def test_run_spec_beats_env(self):
        os.environ["FRONTIER_QUALITY"] = "3"
        self.assertEqual(quality.level(_job({"quality": 9})), 9)
        self.assertEqual(quality.level(_job({"quality": None})), 3)     # null in the spec: the env
        self.assertEqual(quality.level(_job({"style": "x"})), 3)
        bad = _job()
        (bad / "run_spec.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(quality.level(bad), 3)
        self.assertEqual(quality.level(_job({"quality": True})), 3)     # a bool is no level

    def test_dial_off_is_always_seven(self):
        os.environ["FRONTIER_QUALITY_DIAL"] = "0"
        os.environ["FRONTIER_QUALITY"] = "2"
        self.assertEqual(quality.level(_job({"quality": 10})), 7)
        self.assertEqual(quality.knob("selfreview_rounds", _job({"quality": 10})), 2)
        self.assertFalse(quality.studio_info()["on"])

    def test_parse(self):
        self.assertEqual([quality.parse(v) for v in (7, "7", 7.4, "x", None, True, 99)], [7, 7, 7, None, None, None, 10])
        # 0 or below is "not set" (a caller's way to say "the default"), never Fast
        self.assertEqual([quality.parse(v) for v in (0, "0", -3, 0.4, 1)], [None, None, None, None, 1])


class TierTests(_Clean):
    def test_mapping(self):
        got = {n: quality.tier(n=n) for n in range(1, 11)}
        self.assertEqual(got, {1: "fast", 2: "fast", 3: "fast", 4: "balanced", 5: "balanced", 6: "balanced",
                               7: "high", 8: "high", 9: "insane", 10: "insane"})

    def test_seven_is_todays_numbers(self):
        p = quality.profile(n=7)
        self.assertEqual(p["xedit_budget_mult"], 1.0)
        self.assertEqual(p["selfreview_rounds"], 2)                   # gates/selfreview ROUNDS default
        self.assertIs(p["footage_express"], False)
        self.assertIsNone(p["judge_tries"])
        self.assertIsNone(p["autostyle_learn"])                        # reflearn's own default ("on")
        self.assertIsNone(p["reflearn_budget_min"])                    # reflearn's own BUDGET_MIN (22)
        self.assertEqual(quality.profile(), p)                         # nothing set = level 7
        self.assertEqual(quality.time_mult(n=7, root=_ALL), 1.0)
        self.assertEqual(quality.effects("high", root=_ALL), [])

    def test_every_tier_names_known_knobs(self):
        high = set(quality.PROFILES["high"])
        for t in ("fast", "balanced"):
            self.assertLessEqual(set(quality.PROFILES[t]), high, t)
        # Insane's own creative levers (director, bible, cold open, script doctor, Claude budget): in no other tier,
        # today's value is each reader's own default
        creative = set(quality.PROFILES["insane"]) - high
        self.assertIn("xedit_candidates", creative)
        self.assertIn("claude_budget_mult", creative)
        self.assertEqual(set(quality.PROFILES), set(quality.ORDER))
        self.assertEqual(set(quality.READERS), high | creative)        # every knob says who reads it
        self.assertLessEqual(set(quality.OVERRIDES), set(quality.READERS))

    def test_tiers_go_the_right_way(self):
        m = [quality.time_mult(n=n, root=_ALL) for n in (2, 5, 7, 10)]     # every hook merged
        self.assertEqual(m, sorted(m))
        # ODHAD from the Concorde minutes / 135; Insane's creative levers are guesses (+25 min)
        self.assertEqual(m, [0.65, 0.77, 1.0, 1.46])
        self.assertEqual(quality.time_mult(n=10, root=_ALL), quality.time_mult(n=10))   # this tree: every knob read
        b = [quality.knob("xedit_budget_mult", n=n) for n in (2, 5, 7, 10)]
        self.assertEqual(b, sorted(b))
        r = [quality.knob("selfreview_rounds", n=n) for n in (2, 5, 7, 10)]
        self.assertEqual(r, sorted(r))
        self.assertTrue(quality.knob("footage_express", n=1))
        self.assertFalse(quality.knob("footage_express", n=4))
        self.assertEqual(quality.knob("autostyle_learn", n=3), "library")
        self.assertEqual(quality.knob("autostyle_learn", n=6), "library")
        self.assertGreater(quality.knob("reflearn_budget_min", n=9), 22)

    def test_knob_default(self):
        self.assertEqual(quality.knob("judge_tries", n=7, default=4), 4)          # None in the table -> default
        self.assertEqual(quality.knob("judge_tries", n=2, default=4), 2)
        self.assertEqual(quality.knob("no_such_knob", n=9, default="d"), "d")

    def test_job_level_drives_knobs(self):
        self.assertEqual(quality.knob("selfreview_rounds", _job({"quality": 10})), 3)
        self.assertEqual(quality.knob("selfreview_rounds", _job({"quality": 1})), 1)
        self.assertEqual(quality.describe(_job({"quality": 2})), "quality 2/10 (Fast)")

    def test_headline(self):
        self.assertEqual(quality.headline(2), "Quality 2/10 (Fast): Quickest — XEDIT on 0.6× its clock, one review "
                                              "round, fewer footage searches (Express), the look from your style "
                                              "library.")
        self.assertTrue(quality.headline(9).startswith("Quality 9/10 (Insane): Slow on purpose — XEDIT on 2.5× "))

    def test_studio_info(self):
        info = quality.studio_info()
        self.assertTrue(info["on"])
        self.assertEqual(info["default"], 7)
        self.assertEqual(info["by_hand"], [])                           # nothing set by hand here
        self.assertEqual([t["key"] for t in info["tiers"]], ["fast", "balanced", "high", "insane"])
        levels = [n for t in info["tiers"] for n in range(t["lo"], t["hi"] + 1)]
        self.assertEqual(levels, list(range(1, 11)))
        # the merged tree: every hook is read, so every tier changes what it says
        self.assertEqual({t["key"]: t["time_mult"] for t in info["tiers"]},
                         {"fast": 0.65, "balanced": 0.77, "high": 1.0, "insane": 1.46})
        self.assertEqual({t["key"]: t["same_as_high"] for t in info["tiers"]},
                         {"fast": False, "balanced": False, "high": False, "insane": False})
        by = {t["key"]: t for t in info["tiers"]}
        self.assertEqual(by["fast"]["effects"], ["XEDIT on 0.6× its clock", "one review round",
                                                 "fewer footage searches (Express)",
                                                 "the look from your style library"])
        self.assertEqual(by["balanced"]["effects"], ["XEDIT on 0.8× its clock", "one review round",
                                                     "the look from your style library"])
        for words in ("3 review rounds", "every XEDIT part planned twice", "a critic pass on the plan",
                      "up to 1.75× the compositions", "3 cold opens judged", "the script doctored twice",
                      "up to 2.5× the Claude budget"):
            self.assertIn(words, by["insane"]["effects"])
        for t in ORDER_NOT_HIGH:
            self.assertNotIn("like High", by[t]["line"])
        json.dumps(info)                                                # the app sends it as it is
        self.assertEqual(quality.studio_info(default=5)["default"], 5)  # the server's own default
        self.assertEqual(quality.studio_info(default=0)["default"], 7)


ORDER_NOT_HIGH = ("fast", "balanced", "insane")


class ByHandTests(_Clean):
    """A knob whose env var is set by hand is no tier's promise (review 10-23: AUTOSTYLE_LEARN=1 in .env from Models &
    Keys, and the pill still said Fast takes the library look and saves 21.6 min)."""

    def test_a_hand_set_learn(self):
        os.environ["AUTOSTYLE_LEARN"] = "1"                             # "Learn new looks: On"
        for t in ("fast", "balanced"):
            self.assertNotIn("library", quality.line(t, _ALL))
            self.assertIn("one review round", quality.line(t, _ALL))
        self.assertEqual(quality.time_mult(n=2, root=_ALL), round(1 + (-4.8 - 6.5 - 15.0) / 135, 2))
        self.assertIn("a longer style learn (35 min)", quality.line("insane", _ALL))
        os.environ["AUTOSTYLE_LEARN"] = "0"                             # no learn at all: its budget moves nothing
        self.assertNotIn("style learn", quality.line("insane", _ALL))
        self.assertEqual(quality.held("insane", _ALL), ["AUTOSTYLE_LEARN"])

    def test_each_override(self):
        for env, val, tier_, words in (("FRONTIER_FOOTAGE_EXPRESS", "1", "fast", "Express"),
                                       ("FRONTIER_FOOTAGE_EXPRESS", "0", "fast", "Express"),
                                       ("FRONTIER_SELFREVIEW_ROUNDS", "2", "fast", "review round"),
                                       ("XEDIT_BUDGET_S", "900", "balanced", "XEDIT"),
                                       ("REFLEARN_BUDGET_MIN", "22", "insane", "style learn"),
                                       ("FRONTIER_CLAUDE_BUDGET_USD", "6", "insane", "Claude budget")):
            self.assertIn(words, quality.line(tier_, _ALL), env)
            os.environ[env] = val
            self.assertNotIn(words, quality.line(tier_, _ALL), env)
            self.assertIn(env, quality.held(tier_, _ALL))
            os.environ.pop(env)
        os.environ["FRONTIER_FOOTAGE_EXPRESS"] = "maybe"                # youtube.express ignores it: the dial decides
        self.assertIn("Express", quality.line("fast", _ALL))
        os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "auto"               # the auto budget: the dial scales it
        self.assertIn("Claude budget", quality.line("insane", _ALL))

    def test_every_knob_by_hand(self):
        for env, val in (("AUTOSTYLE_LEARN", "1"), ("FRONTIER_FOOTAGE_EXPRESS", "0"),
                         ("FRONTIER_SELFREVIEW_ROUNDS", "2"), ("XEDIT_BUDGET_S", "900")):
            os.environ[env] = val
        for t in ("fast", "balanced"):
            self.assertTrue(quality.line(t, _ALL).startswith(f"Renders like High here — what {t.title()} changes is "
                                                             f"set by hand ("), quality.line(t, _ALL))
            self.assertEqual(quality.effects(t, _ALL), [])
        info = quality.studio_info()
        self.assertEqual({t["key"]: t["time_mult"] for t in info["tiers"]}["fast"], 1.0)
        self.assertEqual(set(info["by_hand"]), {"AUTOSTYLE_LEARN", "FRONTIER_FOOTAGE_EXPRESS",
                                                "FRONTIER_SELFREVIEW_ROUNDS", "XEDIT_BUDGET_S"})
        self.assertTrue({t["key"]: t["same_as_high"] for t in info["tiers"]}["fast"])
        self.assertFalse(quality.library_look(_job({"quality": 2})))    # the member's own learn choice


class WiredTests(_Clean):
    def test_this_tree_reads_every_knob(self):
        self.assertEqual(quality.wired(), set(quality.READERS) - {"creative_rounds"})   # every hook merged

    def test_a_reader_file_naming_the_knob_wires_it(self):
        self.assertEqual(quality.wired(_ALL), set(quality.READERS) - {"creative_rounds"})
        root = _SCRATCH / "one_wired"
        (root / "gates").mkdir(parents=True, exist_ok=True)
        f = root / "gates" / "selfreview.py"
        f.write_text("rounds = 2\n", encoding="utf-8")
        self.assertEqual(quality.wired(root), {"footage_express"})
        f.write_text('rounds = quality.knob_unless("FRONTIER_SELFREVIEW_ROUNDS", "selfreview_rounds", job, 2)\n',
                     encoding="utf-8")
        os.utime(f, ns=(f.stat().st_atime_ns, f.stat().st_mtime_ns + 5_000_000_000))    # a merge = a newer file
        self.assertEqual(quality.wired(root), {"footage_express", "selfreview_rounds"})
        self.assertEqual(quality.effects("balanced", root), [{"knob": "selfreview_rounds", "text": "one review round",
                                                               "min": -6.5}])
        self.assertEqual(quality.line("balanced", root), "Faster for little quality — one review round.")
        self.assertEqual(quality.time_mult(n=5, root=root), 0.95)

    def test_all_merged_lines(self):
        fast = quality.line("fast", _ALL)
        for words in ("fewer footage searches (Express)", "one review round", "XEDIT on 0.6× its clock",
                      "the look from your style library"):
            self.assertIn(words, fast)
        insane = quality.line("insane", _ALL)
        for words in ("3 review rounds", "XEDIT on 2.5× its clock", "a longer style learn (35 min)", "flagship",
                      "every XEDIT part planned twice", "a critic pass on the plan", "3 hook rewrites judged"):
            self.assertIn(words, insane)
        self.assertNotIn("library", insane)                             # Insane learns as today ("on")

    def test_a_creative_lever_counts_once_its_reader_names_it(self):
        root = _SCRATCH / "director_wired"
        (root / "xedit").mkdir(parents=True, exist_ok=True)
        f = root / "xedit" / "director.py"
        f.write_text("n_cand = 1\n", encoding="utf-8")
        self.assertNotIn("planned twice", quality.line("insane", root))
        f.write_text('n_cand = int(_q("xedit_candidates", job, 1) or 1)\n', encoding="utf-8")
        os.utime(f, ns=(f.stat().st_atime_ns, f.stat().st_mtime_ns + 5_000_000_000))
        self.assertEqual(quality.effects("insane", root), [{"knob": "xedit_candidates",
                                                            "text": "every XEDIT part planned twice", "min": 6.0}])
        self.assertNotIn("xedit_candidates", [e["knob"] for e in quality.effects("fast", root)])   # Insane's only


class EnvPrecedenceTests(_Clean):
    def test_env_or_knob(self):
        os.environ["FRONTIER_QUALITY"] = "2"
        self.assertEqual(quality.env_or_knob("AUTOSTYLE_LEARN", "autostyle_learn", None, "1"), "library")
        os.environ["AUTOSTYLE_LEARN"] = "fresh"                         # set by hand: it wins
        self.assertEqual(quality.env_or_knob("AUTOSTYLE_LEARN", "autostyle_learn", None, "1"), "fresh")
        os.environ["AUTOSTYLE_LEARN"] = "  "                            # blank = not set
        self.assertEqual(quality.env_or_knob("AUTOSTYLE_LEARN", "autostyle_learn", None, "1"), "library")
        os.environ["FRONTIER_QUALITY"] = "7"
        os.environ.pop("AUTOSTYLE_LEARN")
        self.assertEqual(quality.env_or_knob("AUTOSTYLE_LEARN", "autostyle_learn", None, "1"), "1")   # today

    def test_knob_unless(self):
        job = _job({"quality": 10})
        self.assertEqual(quality.knob_unless("XEDIT_BUDGET_S", "xedit_budget_mult", job, 1.0), 2.5)
        os.environ["XEDIT_BUDGET_S"] = "0"                              # "no clock", by hand: never scaled
        self.assertEqual(quality.knob_unless("XEDIT_BUDGET_S", "xedit_budget_mult", job, 1.0), 1.0)
        os.environ["FRONTIER_SELFREVIEW_ROUNDS"] = "5"
        self.assertEqual(quality.knob_unless("FRONTIER_SELFREVIEW_ROUNDS", "selfreview_rounds", job, 5), 5)

    def test_a_broken_table_never_raises(self):
        with mock.patch.object(quality, "profile", side_effect=RuntimeError("x")):
            self.assertEqual(quality.env_or_knob("AUTOSTYLE_LEARN", "autostyle_learn", None, "1"), "1")
            self.assertEqual(quality.knob_unless("XEDIT_BUDGET_S", "xedit_budget_mult", None, 1.0), 1.0)


class ReuseNotesTests(_Clean):
    """An Express run's footage is never taken as the footage of a later run without Express (review 10-23: a Fast draft
    then High for the same title went out with the Fast clips)."""

    def _clips(self, job, stamp=None, age=0.0):
        y = job / "youtube"
        y.mkdir(parents=True, exist_ok=True)
        (y / "clips.json").write_text("[]", encoding="utf-8")
        if stamp is not None:
            (y / "clips.stamp").write_text(stamp, encoding="utf-8")
        if age:
            t = (y / "clips.json").stat().st_mtime - age
            os.utime(y / "clips.json", (t, t))
        return y

    def _stamp_ok(self, job, want):
        have = (job / "youtube" / "clips.stamp").read_text(encoding="utf-8").strip() \
            if (job / "youtube" / "clips.stamp").exists() else ""
        return have == want                                             # youtube._stamp_ok's comparison

    def test_express_then_high_picks_again(self):
        for stamp in ("", '{"brief": "x", "rules": 2}'):
            job = _job()
            self.assertEqual(quality.reuse_notes(job, True, 2), [])          # the Fast run: noted, nothing said
            self.assertTrue((job / quality.RUNS_FILE).exists())
            self._clips(job, stamp or None)                                   # … and it picked its clips
            self.assertTrue(self._stamp_ok(job, stamp))
            notes = quality.reuse_notes(job, False, 7)                        # High, the same title
            self.assertEqual(len(notes), 1)
            self.assertIn("picked again at quality 7/10 (High)", notes[0])
            self.assertFalse(self._stamp_ok(job, stamp))                      # the cache check now disagrees
            self.assertFalse((job / quality.RUNS_FILE).exists())
            self.assertEqual(quality.reuse_notes(job, False, 7), [])          # said once

    def test_clips_from_before_the_express_run_are_kept(self):
        job = _job()
        self._clips(job, "", age=600)                                         # a High run picked them
        quality.reuse_notes(job, True, 2)                                     # a Fast run reused them
        self.assertEqual(quality.reuse_notes(job, False, 7), [])
        self.assertTrue(self._stamp_ok(job, ""))

    def test_a_chain_of_fast_runs_keeps_the_first_start(self):
        job = _job()
        quality.reuse_notes(job, True, 2)
        first = json.loads((job / quality.RUNS_FILE).read_text(encoding="utf-8"))["express_at"]
        self._clips(job)
        quality.reuse_notes(job, True, 2)                                     # a Continue, still Fast
        self.assertEqual(json.loads((job / quality.RUNS_FILE).read_text(encoding="utf-8"))["express_at"], first)
        self.assertEqual(len(quality.reuse_notes(job, False, 9)), 1)

    def test_switch_off_keeps_them(self):
        os.environ["FRONTIER_EXPRESS_REPICK"] = "0"
        job = _job()
        quality.reuse_notes(job, True, 2)
        self._clips(job)
        self.assertEqual(quality.reuse_notes(job, False, 7), [])
        self.assertTrue(self._stamp_ok(job, ""))

    def test_the_real_cache_check_disagrees(self):
        import youtube
        job = _job()
        quality.reuse_notes(job, True, 2)
        self._clips(job)
        self.assertTrue(youtube._stamp_ok(job / "youtube" / "clips.stamp", ""))
        quality.reuse_notes(job, False, 7)
        self.assertFalse(youtube._stamp_ok(job / "youtube" / "clips.stamp", ""))

    def test_library_look(self):
        job3, job7 = _job({"quality": 3}), _job({"quality": 7})
        self.assertTrue(quality.library_look(job3))                          # H5 merged: Fast takes the library look
        self.assertTrue(quality.library_look(_job({"quality": 5})))
        self.assertFalse(quality.library_look(job7))
        os.environ["AUTOSTYLE_LEARN"] = "library"                             # by hand: the member's own choice
        self.assertFalse(quality.library_look(job3))
        os.environ.pop("AUTOSTYLE_LEARN")
        with mock.patch.object(quality, "wired", lambda root=None: set(quality.READERS) - {"autostyle_learn"}):
            self.assertFalse(quality.library_look(job3))                     # no reader of it: no library look
        # the Fast run: nothing is noted at its start (the look is not picked yet) …
        t0 = time.time()
        self.assertEqual(quality.reuse_notes(job3, False, 3), [])
        self.assertFalse((job3 / quality.RUNS_FILE).exists())
        # … autostyle designs its look the library way, and run_custom notes it right after the pick
        (job3 / "auto_style.json").write_text(json.dumps({"name": "auto-x", "auto": {"genome": {}}}), encoding="utf-8")
        self.assertTrue(quality.library_look_made(job3, t0))
        self.assertEqual(json.loads((job3 / quality.RUNS_FILE).read_text(encoding="utf-8"))["library_look_at"], t0)
        self.assertEqual(quality.reuse_notes(job3, False, 3), [])           # a Fast re-render: nothing to say
        (job3 / "run_spec.json").write_text(json.dumps({"quality": 7}), encoding="utf-8")   # then High
        notes = quality.reuse_notes(job3, False, 7)
        self.assertEqual(len(notes), 1)
        self.assertIn("keeps the look its faster run gave it", notes[0])
        self.assertIn("delete auto_style.json and style.txt", notes[0])     # the real reset, not "Redo everything"
        self.assertNotIn("tick Redo everything", notes[0])
        self.assertEqual(quality.reuse_notes(job3, False, 7), [])           # said once

    def test_a_look_this_run_did_not_make_is_never_named(self):
        # review 10-23: a Fast video of a channel restored the channel's LEARNED look (stylereuse), and its High
        # re-render was told the look came from the library
        for look, age in (({"name": "auto-c", "auto": {"reused": {"key": "mychan"}, "genome": {}}}, 0),   # channel's
                          ({"name": "auto-r", "auto": {"genome": {"learned": {"ref": "r1", "from": "research"}}}}, 0),
                          ({"name": "auto-k", "auto": {"genome": {}}}, 600)):                 # kept from before
            job = _job({"quality": 3, "channel": "mychan"})
            t0 = time.time()
            f = job / "auto_style.json"
            f.write_text(json.dumps(look), encoding="utf-8")
            if age:
                os.utime(f, (t0 - age, t0 - age))
            self.assertFalse(quality.library_look_made(job, t0), look["name"])
            (job / "run_spec.json").write_text(json.dumps({"quality": 7}), encoding="utf-8")
            self.assertEqual(quality.reuse_notes(job, False, 7), [], look["name"])
        job = _job({"quality": 3})
        self.assertFalse(quality.library_look_made(job, time.time()))         # no ✨ look at all
        job = _job({"quality": 7})                                            # High designs and learns: nothing noted
        t0 = time.time()
        (job / "auto_style.json").write_text(json.dumps({"auto": {"genome": {}}}), encoding="utf-8")
        self.assertFalse(quality.library_look_made(job, t0))
        self.assertFalse(quality.library_look_made(None, t0))                 # never raises

    def test_never_raises(self):
        self.assertEqual(quality.reuse_notes(None, False), [])
        self.assertEqual(quality.reuse_notes(_SCRATCH / "no" / "such" / "job", True), [])


class StartRunTests(_Clean):
    def test_a_pick_goes_into_the_env(self):
        self.assertEqual(quality.start_run(3, _job()), 3)
        self.assertEqual(os.environ["FRONTIER_QUALITY"], "3")
        self.assertEqual(quality.start_run("11"), 10)
        self.assertEqual(os.environ["FRONTIER_QUALITY"], "10")

    def test_no_pick_reads_the_spec_then_the_env(self):
        self.assertEqual(quality.start_run(None, _job({"quality": 9})), 9)
        self.assertEqual(os.environ["FRONTIER_QUALITY"], "9")
        os.environ["FRONTIER_QUALITY"] = "4"                            # e.g. in .env, a CLI run
        self.assertEqual(quality.start_run(None, _job()), 4)
        os.environ.pop("FRONTIER_QUALITY")
        self.assertEqual(quality.start_run(None, _job()), 7)
        self.assertEqual(os.environ["FRONTIER_QUALITY"], "7")

    def test_another_pick_rewrites_an_existing_spec_only(self):
        job = _job({"quality": 9, "style": "documentary", "minutes": 20})
        quality.start_run(2, job)
        spec = json.loads((job / "run_spec.json").read_text(encoding="utf-8"))
        self.assertEqual(spec, {"quality": 2, "style": "documentary", "minutes": 20})
        self.assertEqual(quality.level(job), 2)
        bare = _job()
        quality.start_run(2, bare)
        self.assertFalse((bare / "run_spec.json").exists())            # no file is created
        same = _job({"quality": 5})
        m0 = (same / "run_spec.json").stat().st_mtime_ns
        quality.start_run(5, same)
        self.assertEqual((same / "run_spec.json").stat().st_mtime_ns, m0)   # the same pick: untouched

    def test_dial_off_touches_nothing(self):
        os.environ["FRONTIER_QUALITY_DIAL"] = "off"
        job = _job({"quality": 9})
        self.assertEqual(quality.start_run(2, job), 7)
        self.assertNotIn("FRONTIER_QUALITY", os.environ)
        self.assertEqual(json.loads((job / "run_spec.json").read_text(encoding="utf-8"))["quality"], 9)


# ── app.py: /api/run → spec → run_spec.json → run_custom(quality=) ────────────────────────────────────────────────

_APP_STUBS = ("avatar", "make_video", "motion", "features", "styles", "timeline", "voices", "shorts_api")


def _load_app(tmp: Path):
    """app.py with its heavy modules stubbed (tests.test_langs' way); the job folder of every title is tmp/<slug>."""
    import flask  # noqa: F401 - imported before the patch so it stays in sys.modules
    import studio_api
    mvs = mock.MagicMock(name="make_video")
    mvs.OUTPUT_ROOT = tmp / "out"
    mvs.find_job.side_effect = lambda slug: None
    mvs.slugify = lambda t: re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-")
    mvs.job_dir = lambda title, style="": tmp / mvs.slugify(title)
    mvs.prompts.PROMPT_SETS = {"documentary": {}}
    mvs.STYLE_LANGUAGE = {"documentary": "English"}
    stubs = {n: mock.MagicMock(name=n) for n in _APP_STUBS}
    stubs["make_video"] = mvs
    stubs["studio_api"] = studio_api
    stubs["styles"].STYLES = {}
    stubs["styles"].catalogue = lambda: []
    stubs["features"].FEATURES = []
    stubs["features"].BY_KEY = {}
    stubs["features"].capabilities = lambda: {}
    stubs["features"].prices = lambda: {}
    stubs["avatar"].MAX_SECONDS = 30
    stubs["avatar"].MAX_COUNT = 6
    with mock.patch.dict(sys.modules, stubs), open(os.devnull, "w", encoding="utf-8") as devnull, \
            contextlib.redirect_stdout(devnull):
        spec = importlib.util.spec_from_file_location(f"frontier_app_c5dial_{id(tmp)}", str(ROOT / "app.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    mod.EXT_RUNS = tmp / "no_external_runs"
    mod.STOPPED_FILE = tmp / "stopped.json"
    mod._ensure_dispatcher = lambda: None
    mod._fresh_keys = lambda: []
    mod._preflight = lambda spec, titles: {}          # never the real start check (it may ask `claude -p`)
    return mod


class AppTests(_Clean):
    def setUp(self):
        super().setUp()
        _N[0] += 1
        self.tmp = _SCRATCH / f"app-{_N[0]}"
        self.tmp.mkdir(parents=True)
        self.a = _load_app(self.tmp)
        self.c = self.a.app.test_client()

    def _queued(self, body):
        r = self.c.post("/api/run", json=dict({"style": "documentary", "steps": ["video"], "title": "A Concorde film"},
                                              **body))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        specs = list(self.a.QUEUE)
        self.a.QUEUE.clear()
        return specs

    def test_the_spec_carries_the_level(self):
        s = self._queued({"quality": 3})[0]
        self.assertEqual(s["quality"], 3)
        self.assertIs(s["footage_express"], True)                       # Fast = footage Express
        s = self._queued({"quality": "9"})[0]
        self.assertEqual(s["quality"], 9)
        self.assertNotIn("footage_express", s)
        s = self._queued({})[0]                                         # an older page / an API caller: 7
        self.assertEqual(s["quality"], 7)
        self.assertNotIn("footage_express", s)
        for unset in (0, "0", -3):                                      # "not set", never Fast
            s = self._queued({"quality": unset})[0]
            self.assertEqual(s["quality"], 7)
            self.assertNotIn("footage_express", s)
        self.a.QUALITY_AT_START = "5"                                   # the server's own default (in .env)
        self.assertEqual(self._queued({})[0]["quality"], 5)
        self.assertEqual(self._queued({"quality": "x"})[0]["quality"], 5)
        self.assertEqual(self._queued({"quality": 42})[0]["quality"], 10)
        self.a.QUALITY_AT_START = None
        os.environ["FRONTIER_QUALITY"] = "2"                            # a video rendering in this process now
        self.assertEqual(self._queued({})[0]["quality"], 7)             # never handed to a video queued meanwhile

    def test_an_explicit_express_still_decides(self):
        s = self._queued({"quality": 2, "footage_express": False})[0]
        self.assertIs(s["footage_express"], False)
        s = self._queued({"quality": 8, "footage_express": True})[0]
        self.assertIs(s["footage_express"], True)

    def test_dial_off(self):
        os.environ["FRONTIER_QUALITY_DIAL"] = "0"
        s = self._queued({"quality": 1, "footage_express": True})[0]
        self.assertNotIn("quality", s)                                  # the spec exactly as before the dial
        self.assertNotIn("footage_express", s)
        self.assertFalse(self.c.get("/api/channels").get_json()["quality"]["on"])

    def test_run_spec_round_trip(self):
        got = {}

        def run_custom(*a, **k):                                         # what make_video.run_custom does first
            got.update(k, at_start=quality.start_run(k.get("quality"), self.a.mv.job_dir(a[0], k.get("style", ""))),
                       env=os.environ.get("FRONTIER_QUALITY"))
        self.a.mv.run_custom = run_custom
        os.environ["FRONTIER_QUALITY"] = "8"                            # set by hand before: put back afterwards
        spec = self._queued({"quality": 2})[0]
        self.a._run_spec(spec)
        jd = self.a.mv.job_dir(spec["title"], spec["style"])
        rs = json.loads((jd / "run_spec.json").read_text(encoding="utf-8"))
        self.assertEqual((rs["quality"], rs["footage_express"]), (2, True))
        self.assertEqual((got["quality"], got["at_start"], got["env"]), (2, 2, "2"))
        self.assertEqual(os.environ.get("FRONTIER_QUALITY"), "8")
        self.assertEqual(quality.level(jd), 2)                           # every module reading the job agrees
        self.assertEqual(quality.knob("selfreview_rounds", jd), 1)
        # the spec as the video's own process reads it (JSON): the same level
        child = json.loads(json.dumps(spec, default=str))
        os.environ.pop("FRONTIER_QUALITY")
        self.a._run_spec(dict(child, slug="again"))
        self.assertEqual(got["quality"], 2)
        self.assertNotIn("FRONTIER_QUALITY", os.environ)                 # never handed to the next video

    def test_channels_send_the_tiers(self):
        d = self.c.get("/api/channels").get_json()
        self.assertEqual(d["quality"], quality.studio_info())
        self.a.QUALITY_AT_START = "5"                                   # FRONTIER_QUALITY in .env: the Studio's default
        self.assertEqual(self.c.get("/api/channels").get_json()["quality"]["default"], 5)

    def test_farm_quality(self):
        jd = self.tmp / "farm-job"
        jd.mkdir()
        # an earlier local attempt at Fast left its run_spec.json; the cloud pick is High
        (jd / "run_spec.json").write_text(json.dumps({"quality": 2, "footage_express": True, "style": "documentary"}),
                                          encoding="utf-8")
        spec = {"title": "t"}
        env = self.a._farm_quality(spec, {"quality": 7}, jd)
        self.assertEqual(spec["quality"], 7)                            # run_custom(quality=) here and on the pod
        self.assertEqual(env, {"FRONTIER_QUALITY": "7"})
        self.assertEqual(json.loads((jd / "run_spec.json").read_text(encoding="utf-8")),
                         {"quality": 7, "style": "documentary"})        # the pod reads the pick, not Fast's Express
        spec = {"title": "t"}
        env = self.a._farm_quality(spec, {"quality": 2}, jd)
        self.assertEqual((spec["quality"], env), (2, {"FRONTIER_QUALITY": "2", "FRONTIER_FOOTAGE_EXPRESS": "1"}))
        self.assertIs(json.loads((jd / "run_spec.json").read_text(encoding="utf-8"))["footage_express"], True)
        # Express refused on purpose reaches the pod, which has no run_spec.json for a new title (review 10-23: the
        # pod's dial — Fast = Express — brought it back)
        import youtube
        os.environ["FRONTIER_FOOTAGE_EXPRESS"] = "0"                    # never Express, by hand
        env0 = self.a._farm_quality({}, {"quality": 2}, self.tmp / "none")
        os.environ.pop("FRONTIER_FOOTAGE_EXPRESS")
        envf = self.a._farm_quality({}, {"quality": 2, "footage_express": False}, self.tmp / "none")
        for got in (env0, envf):
            self.assertEqual(got, {"FRONTIER_QUALITY": "2", "FRONTIER_FOOTAGE_EXPRESS": "0"})
        self.assertEqual(self.a._farm_quality({}, {"quality": 8}, self.tmp / "none"), {"FRONTIER_QUALITY": "8"})
        bare = _job()                                                   # the pod: only the env it is given
        with mock.patch.dict(os.environ, envf):
            self.assertFalse(youtube.express(bare))
        with mock.patch.dict(os.environ, {"FRONTIER_QUALITY": "2"}):
            self.assertTrue(youtube.express(bare))                      # without the 0: Fast's Express
        # a hand-written footage_express of a High job is left as it is
        (jd / "run_spec.json").write_text(json.dumps({"quality": 7, "footage_express": True}), encoding="utf-8")
        self.a._farm_quality({}, {"quality": 8}, jd)
        self.assertIs(json.loads((jd / "run_spec.json").read_text(encoding="utf-8"))["footage_express"], True)
        os.environ["FRONTIER_QUALITY_DIAL"] = "0"                       # off here = off on the pod, no level anywhere
        spec = {"title": "t"}
        self.assertEqual(self.a._farm_quality(spec, {"quality": 2}, jd), {"FRONTIER_QUALITY_DIAL": "0"})
        self.assertNotIn("quality", spec)

    def test_farm_queue_order(self):
        # the level is in the spec before assets.prepare runs run_custom with every spec key; "env" is not (run_custom
        # takes no env=) — it is added after the script is written here
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        farm = src[src.index("def api_farm_queue"):src.index("def api_farm_run")]
        a, b, c = (farm.index("env_q = _farm_quality(spec, d, mv.job_dir(title, style))"),
                   farm.index("farmlib.write_script_here(spec)"), farm.index("spec[\"env\"] = dict(spec.get(\"env\") or {}, **env_q)"))
        self.assertLess(a, b)
        self.assertLess(b, c)
        from farm import spec as jobspec
        kw = jobspec.run_kwargs(dict(jobspec.build("t", "documentary"), quality=3, env={"FRONTIER_QUALITY": "3"}))
        self.assertEqual(kw["quality"], 3)                              # the pod's run_custom(quality=3)
        self.assertNotIn("env", kw)


# ── make_video.run_custom: FRONTIER_QUALITY from its start ────────────────────────────────────────────────────────

class RunCustomTests(_Clean):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("FRONTIER_LANGUAGE", None)
        with open(os.devnull, "w", encoding="utf-8") as devnull, contextlib.redirect_stdout(devnull):
            import make_video as mv
            import motion
            import styles
            styles.apply_to_engine(mv, motion)
        cls.mv = mv

    def _run(self, job, look=None, **kw):
        mv, seen = self.mv, {"lines": []}

        def variant(style, *a, **k):
            seen["at_look"] = os.environ.get("FRONTIER_QUALITY")         # the look is learned at the run's level
            if look is not None:
                (job / "auto_style.json").write_text(json.dumps(look), encoding="utf-8")
            return style

        def pipeline(*a, **k):
            seen["at_pipeline"] = os.environ.get("FRONTIER_QUALITY")
            return job / "video.mp4"
        with mock.patch.object(mv, "job_dir", lambda t, s="": job), \
                mock.patch.object(mv, "_pick_variant", variant), \
                mock.patch.object(mv, "run_pipeline", pipeline), \
                mock.patch.object(mv, "_unpublish", lambda *a, **k: None), \
                open(os.devnull, "w", encoding="utf-8") as devnull, contextlib.redirect_stdout(devnull):
            mv.run_custom("A Concorde film", 5, steps=["video"], style="documentary", language="English",
                          sink=seen["lines"].append, **kw)
        return seen

    def tearDown(self):
        os.environ.pop("FRONTIER_LANGUAGE", None)
        super().tearDown()

    def test_a_pick(self):
        got = self._run(_job(), quality=3)
        self.assertEqual((got["at_look"], got["at_pipeline"]), ("3", "3"))
        self.assertTrue(any(ln.strip().startswith("Quality 3/10 (Fast): Quickest") for ln in got["lines"]),
                        got["lines"][:5])

    def test_the_jobs_spec(self):
        self.assertEqual(self._run(_job({"quality": 9}))["at_look"], "9")

    def test_nothing_chosen_is_seven(self):
        got = self._run(_job())
        self.assertEqual(got["at_pipeline"], "7")
        self.assertFalse([ln for ln in got["lines"] if "Quality" in ln or "quality dial" in ln])   # level 7: no line

    def test_the_level_is_put_back(self):
        os.environ["FRONTIER_QUALITY"] = "8"
        self._run(_job(), quality=2)
        self.assertEqual(os.environ.get("FRONTIER_QUALITY"), "8")
        os.environ.pop("FRONTIER_QUALITY")
        self._run(_job(), quality=2)
        self.assertNotIn("FRONTIER_QUALITY", os.environ)               # a farm preparation leaks nothing

    def test_express_footage_is_picked_again(self):
        job = _job({"quality": 2, "footage_express": True})
        self._run(job)                                                   # the Fast draft: its Express run is noted
        self.assertTrue((job / quality.RUNS_FILE).exists())
        (job / "youtube").mkdir(exist_ok=True)
        (job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
        (job / "run_spec.json").write_text(json.dumps({"quality": 7}), encoding="utf-8")   # /api/run, High
        got = self._run(job, quality=7)
        self.assertTrue(any("picked the Express way" in ln for ln in got["lines"]), got["lines"][:6])
        self.assertTrue((job / "youtube" / "clips.stamp").read_text(encoding="utf-8").strip())

    def test_a_library_look_is_noted_after_the_pick(self):
        job = _job({"quality": 3})
        self._run(job, look={"name": "auto-x", "auto": {"genome": {}}})      # Fast: autostyle designs it now
        self.assertIn("library_look_at", json.loads((job / quality.RUNS_FILE).read_text(encoding="utf-8")))
        got = self._run(job, quality=7)
        self.assertTrue(any("keeps the look its faster run gave it" in ln for ln in got["lines"]), got["lines"][:6])
        job = _job({"quality": 3, "channel": "c"})                           # the channel's learned look, laid in
        self._run(job, look={"name": "auto-c", "auto": {"reused": {"key": "c"}, "genome": {}}})
        self.assertNotIn("library_look_at", json.loads((job / quality.RUNS_FILE).read_text(encoding="utf-8")))

    def test_run_pipeline_on_its_own_takes_the_jobs_level(self):
        # the CLI / rerender_timeline.py call run_pipeline directly (review 10-23): the job's run_spec.json level is the
        # run's FRONTIER_QUALITY, as run_custom makes it, and it is put back afterwards
        mv = self.mv

        class Stop(Exception):
            pass
        for spec, env, want in (({"quality": 9}, None, "9"), ({"quality": 9}, "2", "9"), (None, "2", "2"),
                                (None, None, "7")):
            job, seen, lines = _job(spec), {}, []
            if env is not None:
                os.environ["FRONTIER_QUALITY"] = env

            def variant(style, *a, **k):
                seen["env"] = os.environ.get("FRONTIER_QUALITY")
                raise Stop()
            with mock.patch.object(mv, "job_dir", lambda t, s="": job), \
                    mock.patch.object(mv, "_pick_variant", variant), \
                    mock.patch.object(mv, "_start_run_language", lambda *a, **k: False), \
                    mock.patch.object(mv, "_refs_prepare", lambda *a, **k: None), \
                    open(os.devnull, "w", encoding="utf-8") as devnull, contextlib.redirect_stdout(devnull):
                with self.assertRaises(Stop):
                    mv.run_pipeline("A Concorde film", 5, style="documentary", sink=lines.append)
            self.assertEqual(seen["env"], want, spec)
            self.assertEqual(os.environ.get("FRONTIER_QUALITY"), env, spec)          # put back
            self.assertFalse(mv._RUN_QUALITY["on"])
            self.assertEqual(any(ln.strip().startswith(f"Quality {want}/10") for ln in lines), want != "7", lines[:4])
            os.environ.pop("FRONTIER_QUALITY", None)
        # called by run_custom: the level run_custom set is kept as it is
        job, seen = _job({"quality": 9}), {}
        os.environ["FRONTIER_QUALITY"] = "3"

        def variant2(style, *a, **k):
            seen["env"] = os.environ.get("FRONTIER_QUALITY")
            raise Stop()
        with mock.patch.dict(mv._RUN_QUALITY, {"on": True}), mock.patch.object(mv, "job_dir", lambda t, s="": job), \
                mock.patch.object(mv, "_pick_variant", variant2), \
                mock.patch.object(mv, "_start_run_language", lambda *a, **k: False), \
                mock.patch.object(mv, "_refs_prepare", lambda *a, **k: None), \
                open(os.devnull, "w", encoding="utf-8") as devnull, contextlib.redirect_stdout(devnull):
            with self.assertRaises(Stop):
                mv.run_pipeline("A Concorde film", 5, style="documentary", sink=lambda *_a: None)
        self.assertEqual(seen["env"], "3")

    def test_the_budget_follows_the_running_jobs_level(self):
        # review 10-23: a Studio Insane job re-run from the CLI planned at Insane (the director reads the job) while its
        # Claude budget stayed x1 (budget_usd read FRONTIER_QUALITY alone)
        mv = self.mv
        os.environ["FRONTIER_CLAUDE_PLAN"] = "pro"                      # the auto budget: $4
        saved = dict(mv._BUDGET)
        try:
            mv._BUDGET.clear()
            self.assertEqual(mv.budget_usd(), 4.0)                      # no video running, level 7
            mv._BUDGET.update(on=True, job=str(_job({"quality": 9})))
            self.assertEqual(mv.budget_usd(), 10.0)                     # Insane by its run_spec.json: x2.5
            os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "6"
            self.assertEqual(mv.budget_usd(), 6.0)                      # a number set by hand is used as it is
            os.environ.pop("FRONTIER_CLAUDE_BUDGET_USD")
            os.environ["FRONTIER_QUALITY"] = "9"
            mv._BUDGET.update(job=str(_job({"quality": 7})))
            self.assertEqual(mv.budget_usd(), 4.0)                      # the job's own level first
            mv._BUDGET.update(job=str(_job()))
            self.assertEqual(mv.budget_usd(), 10.0)                     # no level in the job: the run's env
        finally:
            mv._BUDGET.clear()
            mv._BUDGET.update(saved)

    def test_the_runs_level_row(self):
        import rendertime
        job = _job({"quality": 2})
        self.mv._quality_mark(job)
        rows = [json.loads(ln) for ln in (job / "_timings.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["step"], r["quality"], r["s"]) for r in rows], [("quality", 2, 0.0)])
        with open(job / "_timings.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"step": "stage 1/4 Script", "s": 60}) + "\n")
        (job / "run_spec.json").write_text(json.dumps({"quality": 7}), encoding="utf-8")
        with open(job / "_timings.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"step": "stage 1/4 Script", "s": 50}) + "\n")
        self.assertEqual([r["quality"] for r in rendertime.runs_from_timings(job)], [2, 7])
        os.environ["FRONTIER_QUALITY_DIAL"] = "0"                       # the dial off: no row, as before it
        bare = _job()
        self.mv._quality_mark(bare)
        self.assertFalse((bare / "_timings.jsonl").exists())

    def test_signature(self):
        import inspect
        p = inspect.signature(self.mv.run_custom).parameters["quality"]
        self.assertIsNone(p.default)


# ── rendertime.py: only High runs measure today's render ───────────────────────────────────────────────────────────

class RenderTimeTests(_Clean):
    LOG = ("  Quality 2/10 (Fast): Quickest — fewer footage searches (Express).\n"
           "=== Title: A fast one  (20 min) ===\n=== 1/4  Script (Claude) === [0:10]\n=== DONE -> /x/a.mp4 === [30:00]\n"
           "=== Title: A normal one  (20 min) ===\n=== 1/4  Script (Claude) === [0:10]\n=== DONE -> /x/b.mp4 === [60:00]\n")

    def test_the_log_carries_the_level(self):
        import rendertime
        f = _SCRATCH / "rt.log"
        f.write_text(self.LOG, encoding="utf-8")
        runs = rendertime.runs_from_log(f)
        self.assertEqual([(r["title"], r["quality"]) for r in runs], [("A fast one", 2), ("A normal one", None)])
        self.assertEqual([rendertime._other_level(r) for r in runs], [True, False])
        os.environ["FRONTIER_QUALITY_DIAL"] = "0"                       # the dial off: every run counts, as before
        self.assertEqual([rendertime._other_level(r) for r in runs], [False, False])

    def test_a_job_at_another_tier(self):
        import rendertime
        job = _job({"quality": 9})
        (job / "_timings.jsonl").write_text(json.dumps({"step": "stage 1/4 script", "s": 60}) + "\n", encoding="utf-8")
        self.assertEqual([r["quality"] for r in rendertime.runs_from_timings(job)], [9])
        self.assertTrue(rendertime._other_level({"quality": 9}))
        self.assertFalse(rendertime._other_level({"quality": 8}))
        self.assertEqual(rendertime._job_level(_job({"quality": True})), None)

    def test_each_run_wears_its_own_level(self):
        # review 10-23: a Fast draft re-rendered at High had both runs tagged 7 (run_spec.json keeps the latest pick)
        import rendertime

        def write(job, rows):
            (job / "_timings.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            return [r["quality"] for r in rendertime.runs_from_timings(job)]
        s1, s2 = {"step": "stage 1/4 Script", "s": 60}, {"step": "stage 2/4 Voiceover", "s": 600}
        mark = lambda n: {"step": "quality", "t0": 1.0, "t1": 1.0, "s": 0, "quality": n}       # noqa: E731
        self.assertEqual(write(_job({"quality": 7}), [mark(2), s1, s2, mark(7), s1, s2]), [2, 7])     # Fast, High
        self.assertEqual(write(_job({"quality": 2}), [mark(7), s1, s2, mark(2), s1, s2]), [7, 2])     # High, Fast
        # rows without a level (before the row was written): only the LAST run takes run_spec.json's level
        self.assertEqual(write(_job({"quality": 7}), [s1, s2, s1, s2]), [None, 7])
        self.assertEqual(write(_job({"quality": 2}), [s1, s2, s1, s2]), [None, 2])
        self.assertEqual(write(_job({"quality": 9}), [mark(9), s1, s2, s1]), [9, 9])
        # a run that stopped in its first stage takes its level with it
        self.assertEqual(write(_job({"quality": 7}), [mark(2), dict(s1, ok=False), s1, s2]), [7])
        # a level on a run's own rows
        self.assertEqual(write(_job({"quality": 7}), [dict(s1, quality=3), s2, s1]), [3, 7])
        # High keeps measuring: the High run counts, the Fast one does not
        job = _job({"quality": 2})
        write(job, [mark(7), s1, s2, mark(2), s1, s2])
        self.assertEqual([rendertime._other_level(r) for r in rendertime.runs_from_timings(job)], [False, True])


# ── autostyle.relearn_if_due: a library tier never spends the learn's retry ──────────────────────────────────────

class RelearnTests(_Clean):
    def test_a_library_tier_keeps_the_retry_for_high(self):
        # review 10-23: a High learn refused by YouTube; a proxy added, then a quick Fast re-render learned in library
        # mode, recorded "nothing_fits" (no retry) — and the next High re-render never learned the look
        import autostyle
        import reflearn
        job, calls, lines = _job({"quality": 2}), [], []
        g = {"title": "A Concorde film", "learned": {"failed": "youtube_refused", "retry": True, "tries": 1,
                                                     "access": {"proxy": False}}}
        st = {"name": "auto-x", "auto": {"title": "A Concorde film", "genome": g}}
        os.environ["FRONTIER_QUALITY"] = "2"                            # run_custom's start_run: the run's level
        with mock.patch.object(autostyle, "_relearn_due", lambda *a, **k: (True, "a YouTube proxy is set")), \
                mock.patch.object(autostyle, "_on_worker", lambda: False), \
                mock.patch.object(autostyle, "learn_pending", lambda *a, **k: False), \
                mock.patch.object(reflearn, "learn", lambda *a, **k: calls.append(1)):
            self.assertFalse(autostyle.relearn_if_due(None, job, st, log=lines.append))
            self.assertEqual(calls, [])                                 # nothing tried …
            self.assertEqual(st["auto"]["genome"]["learned"]["tries"], 1)
            self.assertFalse((job / "auto_style.json").exists())        # … nothing recorded
            self.assertTrue(any("learned again at High or Insane" in ln for ln in lines), lines)
            os.environ["AUTOSTYLE_LEARN"] = "library"                   # by hand: the member's own choice, as before
            autostyle.relearn_if_due(None, job, st, log=lines.append)
            self.assertEqual(calls, [1])
            os.environ.pop("AUTOSTYLE_LEARN")
            (job / "run_spec.json").write_text(json.dumps({"quality": 7}), encoding="utf-8")
            os.environ["FRONTIER_QUALITY"] = "7"                        # High: the learn runs again
            autostyle.relearn_if_due(None, job, st, log=lines.append)
            self.assertEqual(calls, [1, 1])


# ── the Studio (studio/js) ─────────────────────────────────────────────────────────────────────────────────────────

_HARNESS = r"""
const noop = () => {};
const el = () => ({ addEventListener: noop, removeEventListener: noop, appendChild: noop, setAttribute: noop, style: {},
  dataset: {}, classList: { add: noop, remove: noop, toggle: noop, contains: () => false }, querySelector: () => null,
  querySelectorAll: () => [] });
globalThis.window = globalThis;
globalThis.document = { addEventListener: noop, removeEventListener: noop, getElementById: () => null,
  querySelector: () => null, querySelectorAll: () => [], createElement: el, body: el(), documentElement: el(),
  visibilityState: 'visible', hidden: false };
globalThis.matchMedia = () => ({ matches: false, addEventListener: noop });
const store = new Map();
globalThis.localStorage = { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)),
  removeItem: k => store.delete(k), key: () => null, get length() { return store.size; } };
const sent = [];
const reply = d => ({ ok: true, status: 200, text: async () => JSON.stringify(d) });
const QUALITY = JSON.parse(process.argv[3]);
globalThis.fetch = async (url, init) => {
  const body = init && init.body ? JSON.parse(init.body) : null;
  url = String(url);
  sent.push({ url, body });
  if (url.startsWith('/api/channels')) return reply({ channels: [
    { name: 'documentary', label: 'Documentary', tab: 'production', features: { offered: [] }, render_x: 3 },
    { name: 'history', label: 'History', tab: 'production', features: { offered: [] }, render_x: 3 }],
    features: [], caps: { base: {}, features: {} }, ...(QUALITY ? { quality: QUALITY } : {}) });
  if (url.startsWith('/api/run')) return reply({ queued: [{ slug: 's', title: body.title }] });
  return reply({});
};
setTimeout(() => { console.log(JSON.stringify({ timeout: true })); process.exit(2); }, 8000);
const D = await import(process.argv[2]);
const wait = ms => new Promise(r => setTimeout(r, ms));
await D.ready();
D.set({ minutes: 20 });
D.setStyle('documentary');
const out = {};
out.first = [D.qualityLevel(), D.qualityTier().label, D.runPayload().quality ?? null, D.farmPayload().quality ?? null];
const e7 = D.estimate().renderMin;
D.setQuality(3);
out.fast = [D.qualityLevel(), D.qualityTier().label, D.runPayload().quality ?? null, localStorage.getItem('fr.quality.documentary')];
const e3 = D.estimate().renderMin;
D.set({ quality: 10 });
const e10 = D.estimate().renderMin;
out.est = [e7, e3, e10, D.estimate({ quality: 7 }).renderMin, D.estimate().quality.label];
D.setStyle('history');
out.other = D.qualityLevel();
D.setStyle('documentary');
out.back = D.qualityLevel();
D.set({ title: 'Why Concorde really died' });
await wait(30);
await D.submit();
const run = sent.filter(s => s.url === '/api/run').pop();
out.sent = run ? (run.body.quality ?? null) : 'no run';
out.shown = D.qualityInfo().on;
out.tiers = D.qualityInfo().tiers.map(t => t.key);
console.log(JSON.stringify(out));
process.exit(0);
"""


@unittest.skipUnless(shutil.which("node"), "node is not on PATH")
class StudioTests(unittest.TestCase):
    def _harness(self, info: dict) -> dict:
        d = _SCRATCH / f"studio-js-{_N[0]}"
        _N[0] += 1
        shutil.copytree(ROOT / "studio" / "js", d, ignore=shutil.ignore_patterns("*.bak*"))
        (d / "package.json").write_text('{"type": "module"}', encoding="utf-8")
        harness = d / "harness.mjs"
        harness.write_text(_HARNESS, encoding="utf-8")
        r = subprocess.run(["node", str(harness), (d / "draft.js").as_uri(), json.dumps(info)], capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_the_dial_in_the_composer(self):
        info = quality.studio_info()
        got = self._harness(info)
        self.assertEqual(got["first"], [7, "High", 7, 7])
        self.assertEqual(got["fast"], [3, "Fast", 3, "3"])
        e7, e3, e10, again7, label = got["est"]
        self.assertEqual(e7, 60)                                        # 20 min x render_x 3: today's estimate
        m = {t["key"]: t["time_mult"] for t in info["tiers"]}
        self.assertEqual((e3, e10, again7, label), (round(60 * m["fast"]), round(60 * m["insane"]), 60, "Insane"))
        self.assertEqual(got["other"], 7)                               # remembered per channel
        self.assertEqual(got["back"], 10)
        self.assertEqual(got["sent"], 10)
        self.assertEqual(got["tiers"], ["fast", "balanced", "high", "insane"])

    def test_every_hook_merged_estimates(self):
        real = quality.wired
        with mock.patch.object(quality, "wired", lambda root=None: real(root or _ALL)):
            info = quality.studio_info()
        e7, e3, e10, _, _ = self._harness(info)["est"]
        self.assertEqual((e7, e3, e10), (60, 39, 88))                   # 0.65x and 1.46x

    def test_the_servers_default(self):
        got = self._harness(quality.studio_info(default=5))
        self.assertEqual(got["first"], [5, "Balanced", 5, 5])           # nothing picked: the server's level

    def test_dial_off_sends_nothing(self):
        info = dict(quality.studio_info(), on=False)
        got = self._harness(info)
        self.assertEqual(got["fast"][:3], [7, "High", None])            # a pick is kept, but not sent while off
        self.assertIsNone(got["sent"])                                  # the spec as before the dial
        self.assertFalse(got["shown"])

    def test_an_older_server(self):
        got = self._harness(None)                                       # /api/channels without "quality"
        self.assertEqual(got["first"][2:], [None, None])
        self.assertIsNone(got["sent"])
        self.assertFalse(got["shown"])                                  # the pill stays hidden

    def test_the_js_parses(self):
        d = _SCRATCH / "js-check"
        d.mkdir(parents=True, exist_ok=True)
        for rel in ("studio/js/draft.js", "studio/js/data.js", "studio/js/composer/popovers.js",
                    "studio/js/composer/estimate.js", "studio/js/pages/home.js"):
            dst = d / (Path(rel).stem + ".mjs")
            shutil.copyfile(ROOT / rel, dst)
            r = subprocess.run(["node", "--check", str(dst)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, f"{rel}: {r.stderr[-400:]}")

    def test_the_pill_is_on_home(self):
        home = (ROOT / "studio/js/pages/home.js").read_text(encoding="utf-8")
        self.assertIn('data-pill="quality"', home)
        self.assertIn("openQuality(e.currentTarget)", home)
        pop = (ROOT / "studio/js/composer/popovers.js").read_text(encoding="utf-8")
        self.assertIn("export function openQuality(", pop)
        self.assertIn(".qpopt", (ROOT / "studio/css/home.css").read_text(encoding="utf-8"))
        draft = (ROOT / "studio/js/draft.js").read_text(encoding="utf-8")
        # the built-in copy of the tiers matches quality.py's levels (and promises nothing: no line, 1x)
        for t in quality.studio_info()["tiers"]:
            self.assertIn(f"key: '{t['key']}', label: '{t['label']}', lo: {t['lo']}, hi: {t['hi']}, "
                          f"time_mult: 1, line: ''", draft)


# ── c5_hooks.md: the knobs in the files other clusters own ─────────────────────────────────────────────────────────

_HOOKS = Path(os.environ.get("C5_HOOKS_MD") or (ROOT.parent / "c5_hooks.md"))
_HOOK_RX = re.compile(r"^## (H\d+) [^\n]*\n.*?^file: (\S+)\n.*?^old:\n```python\n(.*?)```\n+new:\n```python\n(.*?)```",
                      re.S | re.M)


@unittest.skipUnless(_HOOKS.is_file(), "c5_hooks.md is not beside this tree")
class HookTextTests(unittest.TestCase):
    def test_every_hook_is_merged_and_compiles(self):
        hooks = _HOOK_RX.findall(_HOOKS.read_text(encoding="utf-8"))
        self.assertEqual([h[0] for h in hooks], ["H1", "H2", "H3", "H4", "H5", "H6", "H7"])
        for hid, rel, old, new in hooks:
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(src.count(new), 1, f"{hid}: its new text is not in {rel} exactly once")
            # the old text is gone — but for a hook whose new text holds it (H7): only there
            self.assertEqual(src.count(old), new.count(old), f"{hid}: its old text is still in {rel}")
            compile(src, rel, "exec")
            self.assertIn("import quality", src, rel)
        # merged, every hook turns its knob's promise on by itself
        self.assertEqual(quality.wired(), set(quality.READERS) - {"creative_rounds"})


if __name__ == "__main__":
    unittest.main()
