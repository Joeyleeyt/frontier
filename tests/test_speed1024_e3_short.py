#!/usr/bin/env python3
"""tests/test_speed1024_e3_short.py — speed 10-24, cluster e3_short: the short-footage cascade made proportional.
Offline: the web, Claude, Chromium and XEDIT are stand-ins; every job is a temp folder; FRONTIER_SEARCH_CACHE points
into it (nothing under ~/.frontier is read or written).

    cd TREE && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1024_e3_short -v

  HEADLINES_MOMENT_KEYS   (default on, a bug fix) picks / captures / old-newspaper folders by the moment's content.
                          Concorde 10-22 (MEASURED): the re-plan renumbered 10 -> 41 moments, 31 got "no page states"
                          unsearched and moment 7 ("never profitable") showed the first plan's moment-7 page (the
                          Gonesse crash) in the delivered film
  HEADLINES_NEW_BUDGET_S  (120) stage 3 looks a moment new to the plan up only when the timeline reaches it, within
                          this budget; HEADLINES_PRESS_BUDGET_S (0 = off) newspapers new to the plan
  PHOTOFX_STAGE3_BUDGET_S (0 = off) stage 3's photo lookups for the re-plan's new scenes (director.replan.json)
  FRONTIER_FAST_REPLAN_DIFF (default on) director.replan.json: what the short-footage re-plan kept / added
  XEDIT_HANDOVER          (default off) the stage-2 join waits for the XEDIT pass only while its own clock allows
"""
import concurrent.futures as cf
import contextlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

import headlines as H  # noqa: E402
import photofx as P  # noqa: E402

ENV = ("HEADLINES_MOMENT_KEYS", "HEADLINES_NEW_BUDGET_S", "HEADLINES_PRESS_BUDGET_S", "PHOTOFX_STAGE3_BUDGET_S",
       "FRONTIER_FAST_REPLAN_DIFF", "XEDIT_HANDOVER", "XEDIT_HANDOVER_GRACE_S")


def mom(kind, claim, words, at, **kw):
    return dict({"kind": kind, "claim": claim, "query": claim + " q", "words": words, "at_s": at, "cue": 1,
                 "lang": "en"}, **kw)


A = mom("news", "Airline A cancels its order", "cancels its order", 30.0)
B = mom("reference", "The treaty had no exit clause", "no exit clause", 60.0)
C = mom("news", "The plane was never profitable", "never profitable", 20.0)
PRESS = mom("press", "A treaty is signed in 1962", "A treaty is signed", 90.0, subject="treaty", year="1962")


def page(url, title="t"):
    return {"title": title, "url": url, "outlet": H._domain(url), "date": ""}


class MV:
    """The engine as headlines / photofx read it."""
    def __init__(self, stage3=False):
        self._STAGE3_SCENES = stage3
        self.logs, self.claude = [], 0
        self.STYLE_INFO = {"doc": {"look": {"headlines": {"press": True}, "photofx": {"strip": True}}}}
        self._DLC_OFF = set()

    def log(self, s):
        self.logs.append(str(s))

    def _json_items(self, prompt, max_tokens=0):           # the page pick: the first page of every moment asked
        self.claude += 1
        n = prompt.count("MOMENT ")
        return [{"moment": j, "pick": [1]} for j in range(1, n + 1)]

    def _job_language(self, job, style):
        return "en"

    def _speed_event(self, *a, **k):
        pass

    def _audio_dur(self, p):
        return 200.0

    def _parse_srt_full(self, text):
        return [(float(i * 10), float(i * 10 + 10), f"line {i}") for i in range(20)]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="e3short_"))
        self.job = self.tmp / "job"
        (self.job / "headlines").mkdir(parents=True)
        self._env = mock.patch.dict(os.environ, {"FRONTIER_SEARCH_CACHE": str(self.tmp / "cache")})
        self._env.start()
        for k in ENV:
            os.environ.pop(k, None)
        self.searched = []
        self._p = [mock.patch.object(H, "bing_news", self._bing), mock.patch.object(H, "wikipedia", self._bing)]
        for p_ in self._p:
            p_.start()

    def tearDown(self):
        for p_ in self._p:
            p_.stop()
        self._env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _bing(self, q, lang="en", n=8):
        self.searched.append(q)                         # three pages: one lookup a moment (no second ask by claim)
        return [page(f"https://news.example/{abs(hash(q)) % 10 ** 8}/{n}") for n in range(3)]

    def hl(self, *parts):
        return self.job.joinpath("headlines", *parts)

    def write(self, rel, data):
        p = self.job / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding="utf-8")
        return p

    def jpg(self, rel, color=(200, 10, 10)):
        p = self.job / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 40), color).save(p, "JPEG")
        return p


class Picks(Base):
    def test_renumbered_moments_keep_their_pages_only_new_ones_searched(self):
        mv = MV()
        first = H._find_pages([A, B], self.job, False, mv)[0]            # the first plan's lookup
        self.assertEqual(len(self.searched), 2)
        self.assertTrue(self.hl(H.PICK_KEYS).exists())
        self.searched.clear()
        picks, fresh, _later = H._find_pages([C, A, B], self.job, False, mv)   # the re-plan put C in front
        self.assertEqual(fresh, {0})
        self.assertEqual(len(self.searched), 1)                          # only C (2 calls before: A and B)
        self.assertEqual(picks[1], first[0])
        self.assertEqual(picks[2], first[1])
        self.assertNotEqual(picks[0], first[0])
        self.assertTrue(any("keep the pages found for them" in x for x in mv.logs))
        self.searched.clear()
        again, fresh, _later = H._find_pages([C, A, B], self.job, False, mv)   # nothing changed: no lookup at all
        self.assertEqual((again, fresh, self.searched), (picks, set(), []))

    def test_old_behaviour_by_number_is_one_switch_away(self):
        mv = MV()
        first = H.find_pages([A, B], self.job, False, mv)
        with mock.patch.dict(os.environ, {"HEADLINES_MOMENT_KEYS": "0"}):
            self.searched.clear()
            stale = H.find_pages([C, A, B], self.job, False, mv)
        self.assertEqual(stale, first)                                   # the bug: moment C gets A's pages
        self.assertEqual(self.searched, [])

    def test_legacy_picks_mapped_through_the_first_plan(self):
        # picks.json from before the keys, searched for the first plan [A, B]; the re-plan is [B, C, A]
        self.write("headlines/picks.json", [[page("https://a.example/1")], [page("https://b.example/1")]])
        self.write("director.before_short.json", {"scenes": [
            {"tool": "headline", "t": 29, "end": 35, "words": A["words"]},
            {"tool": "map", "t": 40, "end": 47, "words": "a map"},
            {"tool": "headline", "t": 59, "end": 65, "words": B["words"]}]})
        os.utime(self.hl("picks.json"), (time.time() - 100, time.time() - 100))
        self.write("director.json", {"scenes": []})
        picks, fresh, _later = H._find_pages([B, C, A], self.job, False, MV())
        self.assertEqual(picks[0][0]["url"], "https://b.example/1")
        self.assertEqual(picks[2][0]["url"], "https://a.example/1")
        self.assertEqual(fresh, {1})
        self.assertEqual(len(self.searched), 1)

    def test_legacy_picks_without_a_replan_stay_as_they_are(self):
        self.write("headlines/picks.json", [[page("https://a.example/1")], [page("https://b.example/1")]])
        picks, fresh, _later = H._find_pages([A, B], self.job, False, MV())
        self.assertEqual((picks[0][0]["url"], fresh, self.searched), ("https://a.example/1", set(), []))

    def test_new_moments_deferred_in_stage_3(self):
        # stage 3 with the new-moment budget: a moment new to the plan is not searched up front — the timeline looks it
        # up when it reaches it (_lookup_one); left without its key, so a later lookup searches it
        mv = MV()
        H._find_pages([A], self.job, False, mv)
        self.searched.clear()
        mv.claude = 0
        new = [mom("news", f"claim {i}", f"words {i}", 100.0 + i) for i in range(4)]
        picks, fresh, later = H._find_pages([A] + new, self.job, False, mv, defer=True)
        self.assertEqual((self.searched, mv.claude), ([], 0))            # no search, no pick call up front
        self.assertEqual((fresh, later), ({1, 2, 3, 4}, {1, 2, 3, 4}))
        self.assertIsNone(picks[1])
        keys = json.loads(self.hl(H.PICK_KEYS).read_text())
        self.assertEqual(sum(1 for k in keys if not k), 4)
        got = H._lookup_one(2, [A] + new, picks, later, self.job, mv)    # the timeline reached moment 2
        self.assertEqual((len(self.searched), mv.claude, later), (1, 1, {1, 3, 4}))
        self.assertTrue(got)
        keys = json.loads(self.hl(H.PICK_KEYS).read_text())
        self.assertEqual(keys[2], H.moment_key(new[1]))
        self.searched.clear()
        picks2, fresh2, later2 = H._find_pages([A] + new, self.job, False, mv)   # eager (no budget): the 3 left
        self.assertEqual((len(self.searched), fresh2, later2), (3, {1, 3, 4}, set()))
        self.assertEqual(picks2[2], got)

    def test_budgets_only_in_stage_3(self):
        self.assertIsNone(H._budget("HEADLINES_NEW_BUDGET_S", "120", MV(stage3=False)))
        b = H._budget("HEADLINES_NEW_BUDGET_S", "120", MV(stage3=True))
        self.assertEqual(b.s, 120.0)
        self.assertIsNone(H._budget("HEADLINES_PRESS_BUDGET_S", "0", MV(stage3=True)))   # off by default
        with mock.patch.dict(os.environ, {"HEADLINES_MOMENT_KEYS": "0"}):
            self.assertIsNone(H._budget("HEADLINES_NEW_BUDGET_S", "120", MV(stage3=True)))

    def test_key_ignores_time_and_words(self):
        self.assertEqual(H.moment_key(A), H.moment_key(dict(A, at_s=31.2, cue=9, words="its order")))
        self.assertNotEqual(H.moment_key(A), H.moment_key(dict(A, claim="Airline A keeps its order")))


class Captures(Base):
    def first_plan(self, *ms):
        self.write("director.before_short.json", {"scenes": [
            {"tool": "press" if m["kind"] == "press" else "headline", "t": m["at_s"], "end": m["at_s"] + 6,
             "words": m["words"]} for m in ms]})

    def cap(self, k, url, **kw):
        self.jpg(f"headlines/cap_{k:02d}.jpg")
        p = self.write(f"headlines/cap_{k:02d}.json", dict({"ok": True, "url": url, "lines": [], "img_w": 64,
                                                            "img_h": 40, "dark": False, "target": "headline"}, **kw))
        os.utime(p, (time.time() - 100, time.time() - 100))
        return p

    def test_another_moments_capture_is_never_shown(self):
        # Concorde's case: the first plan had A at 0 and C... no — [A, B]; the re-plan put C at 0, A moved to 2
        self.first_plan(A, B)
        self.cap(0, "https://a.example/crash")
        self.write("director.json", {"scenes": []})
        out = self.job / "headlines"
        self.assertIsNone(H._own_capture(out, 0, C, [page("https://c.example/profit")], self.job))
        got = H._own_capture(out, 2, A, [page("https://a.example/crash")], self.job)    # its own page, found again
        self.assertEqual(got["url"], "https://a.example/crash")
        self.assertEqual(got["mkey"], H.moment_key(A))
        self.assertTrue(self.hl("cap_02.jpg").exists())
        self.assertTrue(self.hl(H.KEYED, f"{H.moment_key(A)}.jpg").exists())

    def test_keyed_capture_survives_a_renumbering(self):
        out = self.job / "headlines"
        self.cap(0, "https://a.example/x", mkey=H.moment_key(A))
        H._keep(out, json.loads(self.hl("cap_00.json").read_text()), self.hl("cap_00.jpg"))
        self.cap(0, "https://c.example/y", mkey=H.moment_key(C))             # cap_00 is C's now
        got = H._own_capture(out, 3, A, [], self.job)
        self.assertEqual(got["url"], "https://a.example/x")
        self.assertEqual(json.loads(self.hl("cap_03.json").read_text())["mkey"], H.moment_key(A))
        self.assertIsNone(H._own_capture(out, 0, B, [], self.job))

    def test_reference_capture_is_not_borrowed_by_url(self):
        # a reference page is photographed round the claim's sentence: another moment's capture of it is not this one
        self.first_plan(A, B)
        self.write("director.json", {"scenes": []})
        self.cap(5, "https://en.wikipedia.org/wiki/X", target="sentence", quote="other claim")
        ref = mom("reference", "Another claim", "another claim", 120.0)
        self.assertIsNone(H._own_capture(self.job / "headlines", 1, ref, [page("https://en.wikipedia.org/wiki/X")],
                                         self.job))

    def test_legacy_capture_without_a_replan_is_kept(self):
        self.cap(1, "https://b.example/1")
        got = H._own_capture(self.job / "headlines", 1, B, [], self.job)
        self.assertEqual(got["url"], "https://b.example/1")

    def test_press_folder_by_key(self):
        out = self.job / "headlines"
        self.first_plan(PRESS, A)
        self.write("headlines/press_00/press.json", {"photo": "x.jpg", "box": [0, 0, 1, 1]})
        os.utime(self.hl("press_00", "press.json"), (time.time() - 100, time.time() - 100))
        self.write("director.json", {"scenes": []})
        d = H._press_dir(out, 0, PRESS, self.job)                 # the first plan's newspaper at 0: taken over
        self.assertEqual(d.name, f"press_k{H.moment_key(PRESS)}")
        self.assertTrue((d / "press.json").exists())
        other = mom("press", "A crash in 2000", "the crash", 300.0, subject="crash", year="2000")
        d2 = H._press_dir(out, 0, other, self.job)                # another newspaper now numbered 0: never that page
        self.assertFalse((d2 / "press.json").exists())
        with mock.patch.dict(os.environ, {"HEADLINES_MOMENT_KEYS": "0"}):
            self.assertEqual(H._press_dir(out, 0, other, self.job).name, "press_00")


    def now(self, p, dt=0.0):
        os.utime(p, (time.time() + dt, time.time() + dt))
        return p

    def test_capture_the_old_code_made_from_stale_picks_after_the_replan_is_refused(self):
        # the code before the keys, stage 3 after a re-plan: moment 0 is new (C) but picks.json was still the first
        # plan's, so cap_00 holds A's page although it is newer than director.json (review e3_short, issue 1)
        out = self.job / "headlines"
        self.first_plan(A, B)
        self.now(self.write("director.json", {"scenes": []}), -50)
        self.now(self.cap(0, "https://a.example/a"))
        self.assertIsNone(H._own_capture(out, 0, C, [page("https://c.example/c")], self.job))
        self.assertFalse(H._legacy_slot_ok(self.job, 0, C, self.hl("cap_00.json"), {"https://c.example/c"}))

    def test_capture_of_its_own_pick_made_for_the_plan_on_disk_is_kept(self):
        out = self.job / "headlines"
        self.first_plan(A, B)
        self.now(self.write("director.json", {"scenes": []}), -50)
        ref = mom("reference", "Ref claim", "ref words", 50.0)
        self.now(self.cap(1, "https://en.wikipedia.org/wiki/R", target="sentence"))
        got = H._own_capture(out, 1, ref, [page("https://en.wikipedia.org/wiki/R")], self.job)
        self.assertEqual(got["url"], "https://en.wikipedia.org/wiki/R")
        self.assertEqual(got["mkey"], H.moment_key(ref))

    def test_newspaper_capture_counts_only_with_its_own_search(self):
        out = self.job / "headlines"
        self.first_plan(A, B)
        self.now(self.write("director.json", {"scenes": []}), -50)
        self.now(self.cap(2, "", press=True))
        pj = self.write("headlines/press_02/press.json", {"photo": "x.jpg"})
        os.utime(pj, (time.time() - 100, time.time() - 100))                # the first plan's newspaper search
        self.assertIsNone(H._own_capture(out, 2, PRESS, [], self.job))
        self.now(pj)                                                        # searched for the plan on disk
        self.assertTrue(H._own_capture(out, 2, PRESS, [], self.job)["press"])

    def test_press_folder_renumbered_by_the_replan_is_taken_over(self):
        out = self.job / "headlines"
        self.first_plan(A, PRESS)                                           # the first plan had it at 1
        pj = self.write("headlines/press_01/press.json", {"photo": "x.jpg", "box": [0, 0, 1, 1]})
        os.utime(pj, (time.time() - 100, time.time() - 100))
        self.write("director.json", {"scenes": []})
        d = H._press_dir(out, 3, PRESS, self.job)                           # the re-plan numbers it 3
        self.assertEqual(json.loads((d / "press.json").read_text())["photo"], "x.jpg")
        self.now(pj, 10)                    # press_01 searched again for the plan on disk's moment 1: not this one's
        twin = dict(PRESS, claim="Another claim on the same words")
        self.assertFalse((H._press_dir(out, 3, twin, self.job) / "press.json").exists())


class Timeline(Base):
    """headlines.add_to_timeline with the browser, the captures and the renders as stand-ins."""

    def run_hl(self, moments, picks_before=None, stage3=True, env=None, capture_s=0.0, press=None, extra=()):
        self.write("headlines/moments.json", moments)
        (self.job / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nx\n", encoding="utf-8")
        self.write("director.json", {"scenes": []})
        mv = MV(stage3=stage3)
        caps = []

        def capture(url, png, expect="", browser=None, claim=""):
            caps.append(url)
            time.sleep(capture_s)
            Image.new("RGB", (64, 40), (1, 2, 3)).save(png)
            return {"ok": True, "url": url, "lines": [{"x": 1, "y": 1, "w": 10, "h": 4}], "img_w": 64, "img_h": 40,
                    "target": "headline", "text": url}

        def compose(png, info, jpg):
            Image.open(png).convert("RGB").save(jpg, "JPEG")
            return {"dark": False}

        rendered = []

        def render(jobs, workers=2, fps=30):
            for sc, mp4 in jobs:
                rendered.append(Path(mp4).name)
                Path(mp4).write_bytes(b"mp4")
        fake_pw = types.SimpleNamespace(start=lambda: types.SimpleNamespace(
            chromium=types.SimpleNamespace(launch=lambda **k: types.SimpleNamespace(close=lambda: None)),
            stop=lambda: None))
        import motion
        mods = {"playwright": types.ModuleType("playwright"), "playwright.sync_api": types.ModuleType("psa")}
        mods["playwright.sync_api"].sync_playwright = lambda: fake_pw
        with mock.patch.dict(sys.modules, mods), mock.patch.object(motion, "_PW_START", contextlib.nullcontext()), \
                mock.patch.object(H, "capture", capture), mock.patch.object(H, "compose_window", compose), \
                mock.patch.object(H, "render", render), \
                mock.patch.object(H, "press_page", press or mock.Mock(
                    side_effect=ValueError("no real page about it was found"))), \
                mock.patch.object(motion, "image_data_uri", lambda *a, **k: "data:"), \
                mock.patch.dict(os.environ, env or {}), contextlib.ExitStack() as st:
            for e_ in extra:
                st.enter_context(e_)
            segs = H.add_to_timeline([], self.job / "subs.srt", self.job, "doc", False, total=200.0, engine=mv)
        return segs, caps, rendered, mv

    def test_renumbered_page_not_captured_again_and_no_wrong_page(self):
        segs, caps, _r, _mv = self.run_hl([A, B])                          # the first plan (the prewarm)
        self.assertEqual(len(caps), 2)
        cap_a = json.loads(self.hl("cap_00.json").read_text())["url"]
        segs, caps, _r, mv = self.run_hl([C, A, B])                        # the re-plan: C in front
        self.assertEqual(len(caps), 1)                                     # only C's page is captured
        self.assertNotEqual(json.loads(self.hl("cap_00.json").read_text())["url"], cap_a)   # cap_00 is C's own
        self.assertEqual(json.loads(self.hl("cap_01.json").read_text())["url"], cap_a)      # A's page moved with A
        self.assertEqual(len(segs), 3)

    def test_new_moment_budget_in_stage_3(self):
        self.run_hl([A])
        new = [mom("news", f"claim {i}", f"words {i}", 40.0 + 15 * i) for i in range(4)]
        self.searched.clear()
        segs, caps, _r, mv = self.run_hl([A] + new, env={"HEADLINES_NEW_BUDGET_S": "0.05"}, capture_s=0.06)
        self.assertEqual(len(caps), 1)                                     # one capture, then the budget was spent
        self.assertEqual((len(self.searched), mv.claude), (1, 1))         # only the one looked up was searched
        self.assertTrue(any("not looked up" in x and "HEADLINES_NEW_BUDGET_S" in x for x in mv.logs))
        self.assertEqual(len(segs), 2)                                     # A (kept) + the one captured

    def test_new_moments_looked_up_only_where_the_timeline_has_room(self):
        # review e3_short, issue 2: no search or pick for a moment never placed, and the budget cannot be spent
        # before the first capture (31 new moments at Concorde)
        self.run_hl([A])
        self.searched.clear()
        near = mom("news", "claim near", "words near", 41.0)               # too close to the page at 40 s
        new = [mom("news", "claim 0", "words 0", 40.0), near, mom("news", "claim 2", "words 2", 70.0)]
        many = [mom("news", f"claim x{i}", f"words x{i}", 41.5 + 0.1 * i) for i in range(28)]   # all too close too
        segs, caps, _r, mv = self.run_hl([A] + new + many)
        self.assertEqual((len(caps), len(self.searched), mv.claude), (2, 2, 2))
        self.assertEqual(len(segs), 3)
        keys = json.loads(self.hl(H.PICK_KEYS).read_text())
        self.assertEqual(keys[2], "")                                      # never looked up: searched next time
        self.assertEqual(keys[1], H.moment_key(new[0]))

    def test_one_lookup_failing_never_costs_the_other_pages(self):
        self.run_hl([A])
        real = H._search_pages

        def search(m, want):
            if m.get("claim") == "claim 0":
                raise RuntimeError("search down")
            return real(m, want)
        new = [mom("news", "claim 0", "words 0", 40.0), mom("news", "claim 1", "words 1", 70.0)]
        segs, caps, _r, mv = self.run_hl([A] + new, extra=[mock.patch.object(H, "_search_pages", search)])
        self.assertEqual(len(segs), 2)
        self.assertTrue(any("not looked up — RuntimeError" in x for x in mv.logs))

    def test_disk_error_on_a_kept_capture_never_drops_every_page(self):
        self.run_hl([A, B])

        def own(*a, **k):
            raise OSError(28, "No space left on device")
        segs, caps, _r, _mv = self.run_hl([A, B], extra=[mock.patch.object(H, "_own_capture", own)])
        self.assertEqual(len(segs), 2)                                     # captured afresh, the step went on

    def test_press_budget_only_for_newspapers_new_to_the_plan(self):
        calls = []

        def press(mv, m, folder, out_jpg, browser, real_only=False):
            calls.append(m["claim"])
            time.sleep(0.02)
            raise RuntimeError("archive down")
        env = {"HEADLINES_PRESS_BUDGET_S": "0.001"}
        self.run_hl([A, PRESS], env=env, press=press)                     # the first lookup: never budgeted
        self.assertEqual(calls, [PRESS["claim"]])
        calls.clear()
        p2 = mom("press", "A new paper", "a new paper", 110.0, subject="paper", year="1970")
        p3 = mom("press", "A third paper", "a third paper", 150.0, subject="third", year="1971")
        segs, caps, _r, mv = self.run_hl([C, A, p2, dict(PRESS, at_s=130.0), p3], env=env, press=press)
        self.assertEqual(calls, [p2["claim"], PRESS["claim"]])            # the kept one searched as before
        self.assertTrue(any("HEADLINES_PRESS_BUDGET_S=0" in x for x in mv.logs))

    def test_no_budget_outside_stage_3(self):
        self.run_hl([A], stage3=False)
        new = [mom("news", f"claim {i}", f"words {i}", 40.0 + 15 * i) for i in range(3)]
        segs, caps, _r, _mv = self.run_hl([A] + new, stage3=False, env={"HEADLINES_NEW_BUDGET_S": "0.01"},
                                          capture_s=0.02)
        self.assertEqual(len(caps), 3)

    def test_switch_off_is_by_number(self):
        env = {"HEADLINES_MOMENT_KEYS": "0"}
        self.run_hl([A, B], env=env)
        segs, caps, _r, _mv = self.run_hl([C, A, B], env=env)
        self.assertEqual(caps, [])                                         # stale picks + stale captures, as before
        self.assertEqual(len(segs), 2)                                     # B at index 2 has no picks: no page


class PhotoBudget(Base):
    def test_budget_only_for_the_replans_new_scenes_in_stage_3(self):
        self.assertIsNone(P._stage3_budget(MV(stage3=True), self.job))     # 0 = off by default
        with mock.patch.dict(os.environ, {"PHOTOFX_STAGE3_BUDGET_S": "60"}):
            self.assertIsNone(P._stage3_budget(MV(stage3=False), self.job))
            self.assertIsNone(P._stage3_budget(MV(stage3=True), self.job))   # no re-plan: nothing is new
            self.write("director.replan.json", {"new": [["strip", 10.0, 14.0, "Jane Doe smiles"]]})
            b = P._stage3_budget(MV(stage3=True), self.job)
        self.assertTrue(b.new_span({"kind": "strip", "words": "Jane Doe, smiles"}))
        self.assertFalse(b.new_span({"kind": "spotlight", "words": "Jane Doe smiles"}))

    def test_cached_moment(self):
        f = self.job / "photofx" / "m03"
        m = {"kind": "strip", "subject": "Jane Doe", "query": "Jane Doe 1970", "words": "Jane"}
        self.assertFalse(P._cached_moment(m, f))
        self.write("photofx/m03/photos.json", {"query": "jane doe 1970", "picks": []})
        self.assertTrue(P._cached_moment(m, f))
        o = {"kind": "object", "things": ["a red phone"], "layout": "solo", "words": "phone"}
        self.assertFalse(P._cached_moment(o, f))
        self.jpg("photofx/m03/t0/thing.png")
        self.write("photofx/m03/t0/thing.json", {"thing": "a red phone", "png": str(f / "t0" / "thing.png")})
        self.assertTrue(P._cached_moment(o, f))

    def test_add_to_timeline_leaves_out_new_scenes_past_the_budget(self):
        ms = [{"kind": "strip", "subject": f"P{i}", "query": f"P{i} q", "words": f"person {i}", "at_s": 20.0 + 20 * i,
               "cue": 1} for i in range(4)]
        self.write("photofx/moments.json", ms)
        self.write("director.json", {"scenes": []})
        self.write("director.replan.json", {"new": [["strip", 0, 0, f"person {i}"] for i in (1, 2, 3)]})
        self.write("photofx/m00/photos.json", {"query": "P0 q", "picks": []})     # moment 0: cached
        self.write("photofx/m02/pick.json", {"query": "the first plan's person", "photo": "x.jpg"})
        (self.job / "subs.srt").write_text("x", encoding="utf-8")
        built = []

        def build(mv, m, k, out_dir, start):
            built.append(k)
            time.sleep(0.06)
            return f"strip_{k:02d}", {"type": "strip", "duration": 3.0, "k": k}

        def render(jobs, workers=2, fps=30, scale=1.0):
            for sc, mp4 in jobs:
                Path(mp4).write_bytes(b"x")
        mv = MV(stage3=True)
        with mock.patch.object(P, "build_scene", build), mock.patch.object(P, "render", render), \
                mock.patch.object(P, "strip_marks", lambda sc: []), \
                mock.patch.object(P, "ThreadPoolExecutor", lambda max_workers=3: cf.ThreadPoolExecutor(1)), \
                mock.patch.dict(os.environ, {"PHOTOFX_STAGE3_BUDGET_S": "0.05"}):
            segs = P.add_to_timeline([], self.job / "subs.srt", self.job, "doc", False, total=200.0, engine=mv)
        self.assertEqual(built, [0, 1])               # 0 cached (never counted), 1 spends the budget, 2 and 3 left out
        self.assertEqual(len(segs), 2)
        self.assertTrue(any("PHOTOFX_STAGE3_BUDGET_S" in x for x in mv.logs))
        self.assertFalse((self.job / "photofx" / "m02" / "pick.json").exists())    # the first plan's photo set aside
        self.assertTrue((self.job / "photofx" / "m02" / "pick.other.json").exists())
        built.clear()
        with mock.patch.object(P, "build_scene", build), mock.patch.object(P, "render", render), \
                mock.patch.object(P, "strip_marks", lambda sc: []):
            P.add_to_timeline([], self.job / "subs.srt", self.job, "doc", False, total=200.0, engine=mv)
        self.assertEqual(sorted(built), [0, 1, 2, 3])                     # off (default): every scene, as before

    def test_budget_is_wall_clock_across_parallel_workers(self):
        # review e3_short, issue 4b: three workers side by side spend the budget once, not three times
        b = P._PhotoBudget(0.5, set())

        def one():
            b.begin()
            time.sleep(0.2)
            b.end()
        ts = [threading.Thread(target=one) for _ in range(3)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertTrue(b.left())                                           # 0.2 s of the 0.5 s (summed: 0.6)
        self.assertLess(b.spent, 0.45)
        time.sleep(0.35)
        self.assertFalse(b.left())

    def test_new_span_matches_words_cut_to_80(self):
        words = "the man who " + "x" * 120
        b = P._PhotoBudget(1.0, {("strip", P._fold(words[:80]))})
        self.assertTrue(b.new_span({"kind": "strip", "words": words}))

    def test_set_aside_only_another_searchs_photo(self):
        f = self.job / "photofx" / "m05"
        self.write("photofx/m05/pick.json", {"query": "someone else", "photo": "a.jpg"})
        self.write("photofx/m05/photos.json", {"query": "Jane Doe 1970", "picks": []})
        P._set_aside_other({"kind": "strip", "subject": "Jane Doe", "query": "Jane Doe 1970"}, f)
        self.assertEqual(sorted(x.name for x in f.iterdir()), ["photos.json", "pick.other.json"])


def _mv():
    import make_video
    return make_video


class ReplanDiff(Base):
    def test_diff_kept_new_gone(self):
        M = _mv()
        before = [{"tool": "map", "t": 10.0, "end": 17.0, "words": "Filton"},
                  {"tool": "headline", "t": 30.0, "end": 36.0, "words": "no exit clause"},
                  {"tool": "graphic", "t": 50.0, "end": 56.0, "words": "1976"}]
        self.write("director.json", {"scenes": [dict(before[0], t=10.2), before[1],
                                                {"tool": "spotlight", "t": 70.0, "end": 75.0, "words": "Turcat"}]})
        with mock.patch.object(M, "log", lambda *a, **k: None):
            out = M._replan_diff(self.job, before)
        self.assertEqual((out["before"], out["after"], out["kept"]), (3, 3, 2))
        self.assertEqual([r[0] for r in out["new"]], ["spotlight"])
        self.assertEqual([r[0] for r in out["gone"]], ["graphic"])
        self.assertTrue((self.job / "director.replan.json").exists())
        self.write("director.json", {"scenes": before})
        (self.job / "director.replan.json").unlink()
        self.assertEqual(M._replan_diff(self.job, before), {})
        self.assertFalse((self.job / "director.replan.json").exists())

    def test_wrapper_and_switch(self):
        M = _mv()
        self.write("director.json", {"scenes": [{"tool": "map", "t": 1, "end": 5, "words": "x"}]})

        def replan(job, style, srt):
            self.write("director.json", {"scenes": [{"tool": "map", "t": 1, "end": 5, "words": "x"},
                                                    {"tool": "headline", "t": 9, "end": 15, "words": "y"}]})
        with mock.patch.object(M, "_replan_short_footage", replan), mock.patch.object(M, "log", lambda *a, **k: None):
            M._replan_for_short_footage(self.job, "doc", self.job / "subs.srt")
            self.assertEqual(json.loads((self.job / "director.replan.json").read_text())["kept"], 1)
            (self.job / "director.replan.json").unlink()
            with mock.patch.dict(os.environ, {"FRONTIER_FAST_REPLAN_DIFF": "0"}):
                M._replan_for_short_footage(self.job, "doc", self.job / "subs.srt")
        self.assertFalse((self.job / "director.replan.json").exists())


class Handover(Base):
    """The stage-2 join of the XEDIT early pass (XEDIT_HANDOVER)."""

    def setUp(self):
        super().setUp()
        self.M = _mv()
        import xedit.dlc as xd
        self.xd = xd
        self._saved = dict(xd._CLOCK)
        self.logs = []
        self._lp = mock.patch.object(self.M, "log", lambda s, *a, **k: self.logs.append(str(s)))
        self._lp.start()

    def tearDown(self):
        self._lp.stop()
        self.xd._CLOCK.clear()
        self.xd._CLOCK.update(self._saved)
        self.M._XEDIT_LEFT.clear()
        super().tearDown()

    def pass_(self, seconds, in_pass=True):
        """A stand-in stage-2 head start: `seconds` of XEDIT pass, its timed step open while it runs."""
        done = threading.Event()

        def run():
            if in_pass:
                with self.M._open_step("stage2.xedit_early", self.job):
                    time.sleep(seconds)
            else:
                time.sleep(seconds)
            done.set()
        ex = cf.ThreadPoolExecutor(1)
        fut = ex.submit(run)
        ex.shutdown(wait=False)
        time.sleep(0.05)
        return fut, done

    def clock(self, left_s):
        """This run's per-call XEDIT clock with `left_s` seconds of its budget left."""
        self.xd._CLOCK[str(self.job)] = (time.time() - 100.0, 100.0 + left_s, self.xd._run_id(self.job))

    def test_off_waits_as_before(self):
        fut, done = self.pass_(0.4)
        self.clock(-500)
        t0 = time.time()
        self.M._xedit_early_join(fut, self.job, follows=True)
        self.assertTrue(done.is_set())
        self.assertGreaterEqual(time.time() - t0, 0.3)
        self.assertEqual(self.M._XEDIT_LEFT, {})

    def test_past_its_budget_handed_to_stage_3(self):
        fut, done = self.pass_(1.0)
        self.clock(-500)                                            # 500 s past its own budget
        with mock.patch.dict(os.environ, {"XEDIT_HANDOVER": "1", "XEDIT_HANDOVER_GRACE_S": "60"}):
            t0 = time.time()
            self.M._xedit_early_join(fut, self.job, follows=True)
            self.assertLess(time.time() - t0, 0.5)
            self.assertFalse(done.is_set())
            self.assertIn(str(self.job), self.M._XEDIT_LEFT)
            self.assertTrue(any("stage 3 starts beside it" in x for x in self.logs))
            self.M._xedit_left_join(self.job, "before photofx")
        self.assertTrue(done.is_set())
        self.assertEqual(self.M._XEDIT_LEFT, {})

    def test_within_its_budget_waited_for(self):
        fut, done = self.pass_(0.4)
        self.clock(+300)
        with mock.patch.dict(os.environ, {"XEDIT_HANDOVER": "1"}):
            self.M._xedit_early_join(fut, self.job, follows=True)
        self.assertTrue(done.is_set())
        self.assertEqual(self.M._XEDIT_LEFT, {})

    def test_grace_runs_out_then_handed_over(self):
        fut, done = self.pass_(3.0)
        self.clock(+0.2)
        with mock.patch.dict(os.environ, {"XEDIT_HANDOVER": "1", "XEDIT_HANDOVER_GRACE_S": "0.3"}):
            t0 = time.time()
            self.M._xedit_early_join(fut, self.job, follows=True)
            w = time.time() - t0
        self.assertGreaterEqual(w, 0.4)
        self.assertLess(w, 2.5)
        self.assertIn(str(self.job), self.M._XEDIT_LEFT)
        self.M._xedit_left_join(self.job)

    def test_scene_plans_no_clock_and_no_stage_3_always_waited_for(self):
        with mock.patch.dict(os.environ, {"XEDIT_HANDOVER": "1"}):
            fut, done = self.pass_(0.4, in_pass=False)              # still the prewarm's scene plans
            self.clock(-500)
            self.M._xedit_early_join(fut, self.job, follows=True)
            self.assertTrue(done.is_set())
            fut, done = self.pass_(0.4)                             # no clock (XEDIT_BUDGET_S=0)
            self.xd._CLOCK.pop(str(self.job), None)
            self.M._xedit_early_join(fut, self.job, follows=True)
            self.assertTrue(done.is_set())
            fut, done = self.pass_(0.4)                             # no stage-3 scene module to wait for it
            self.clock(-500)
            self.M._xedit_early_join(fut, self.job, follows=False)
            self.assertTrue(done.is_set())
            fut, done = self.pass_(0.4)                             # another run's clock: not this pass's
            self.xd._CLOCK[str(self.job)] = (time.time() - 1000.0, 10.0, "another-run")
            self.M._xedit_early_join(fut, self.job, follows=True)
            self.assertTrue(done.is_set())
        self.assertEqual(self.M._XEDIT_LEFT, {})

    def test_own_thread_lets_the_stage_end(self):
        with mock.patch.dict(os.environ, {"XEDIT_HANDOVER": "1"}), \
                mock.patch.object(self.M, "_prewarm_then_xedit", lambda *a: time.sleep(0.8)):
            t0 = time.time()
            with cf.ThreadPoolExecutor(2) as ex:
                fut = self.M._xedit_early_submit(ex, 1, 2)
            self.assertLess(time.time() - t0, 0.5)
            fut.result()
        with mock.patch.object(self.M, "_prewarm_then_xedit", lambda *a: time.sleep(0.3)):
            t0 = time.time()
            with cf.ThreadPoolExecutor(2) as ex:                    # off: in the stage's pool, waited for at its end
                self.M._xedit_early_submit(ex, 1, 2)
            self.assertGreaterEqual(time.time() - t0, 0.25)

    def test_scene_dlcs_join_before_photofx_and_in_stage_3_mode(self):
        M = self.M
        seen = []
        fut, done = self.pass_(0.3)
        M._XEDIT_LEFT[str(self.job)] = fut
        real = M._xedit_left_join

        def join(job, why=""):
            seen.append((why, M._STAGE3_SCENES, str(job) in M._XEDIT_LEFT))
            real(job, why)
        with mock.patch.object(M, "SCENE_DLCS", ("e3fake_maps", "e3fake_photofx")), \
                mock.patch.object(M, "_XEDIT_LEFT_BEFORE", ("e3fake_photofx",)), \
                mock.patch.object(M, "_xedit_left_join", join), mock.patch.object(M, "_xedit_on", lambda s: False):
            M._with_scene_dlcs([], self.job / "subs.srt", self.job, "doc", False)
        self.assertEqual(seen[0], ("before e3fake_photofx", True, True))
        self.assertTrue(done.is_set())
        self.assertEqual(seen[-1][0], "before the timeline")
        self.assertFalse(M._STAGE3_SCENES)

    def test_replan_waits_for_a_handed_over_pass_before_it_writes(self):
        # review e3_short, issue 3: the re-plan rewrites director.json / photofx moments.json — the pass reads them
        M = self.M
        self.write("director_raw.json", {})
        self.write("youtube/supply.json", {"short": True, "seconds": 10, "want_s": 500})
        self.write("director.json", {"scenes": []})
        fut, done = self.pass_(0.3)
        M._XEDIT_LEFT[str(self.job)] = fut
        import director
        order = []

        def plan(mv, srt, job, style, *a):
            order.append(done.is_set())
            self.write("director.json", {"scenes": [], "footage_short": True})
        with mock.patch.object(M, "_directed", lambda s: True), mock.patch.object(M, "pod_shipped", lambda k: False), \
                mock.patch.object(director, "plan", plan), mock.patch.dict(os.environ, {"FOOTAGE_SHORT_REDRAFT": "0"}):
            M._replan_short_footage(self.job, "doc", self.job / "subs.srt")
        self.assertEqual(order, [True])
        self.assertEqual(M._XEDIT_LEFT, {})

    def test_real_stills_wait_for_a_handed_over_pass(self):
        fut, done = self.pass_(0.3)
        self.M._XEDIT_LEFT[str(self.job)] = fut
        self.assertEqual(self.M._real_stills(self.job, "doc", 5), [])
        self.assertTrue(done.is_set())

    def test_a_new_pass_waits_for_the_one_left_and_the_pass_never_waits_on_itself(self):
        M = self.M
        fut, done = self.pass_(0.3)
        M._XEDIT_LEFT[str(self.job)] = fut
        res = []
        t = threading.Thread(target=lambda: res.append(M._xedit_left_join(self.job, "x")), name="xedit_early_0")
        t.start()
        t.join(2.0)
        self.assertIn(str(self.job), M._XEDIT_LEFT)                         # the pass's own thread: no wait
        with mock.patch.object(M, "_prewarm_then_xedit", lambda *a: None):
            with cf.ThreadPoolExecutor(1) as ex:
                M._xedit_early_submit(ex, self.job / "subs.srt", self.job).result()
        self.assertTrue(done.is_set())
        self.assertEqual(M._XEDIT_LEFT, {})


if __name__ == "__main__":
    unittest.main()
