#!/usr/bin/env python3
"""tests/test_speed1023_d1_gemini.py — speed 10-23, d1: a FREE-tier Gemini key in the footage gate (fix1, Concorde
20-min clone on the MacBook: the stage-4 gate took 593 s — look 240, fill 311, cuts 42 — against 160 s on the original
run: six sheets at once on a free key, 503 / per-minute 429 on each, a 20 s wait each, then Claude), offline.

    /usr/bin/python3 -m unittest tests.test_speed1023_d1_gemini -v

  D1-1 quotas.py: a 429 that names the free tier marks the key free (once, in the shared file); take / give count the
       calls in flight per lane, shared by callers with different caps; a full key answers False, or waits for a slot
  D1-2 FRONTIER_FAST_GEMINI_FREE: a known-free key judges FOOTJUDGE_GEMINI_FREE_PAR (2) sheets at once, the next eyes
       the rest at once — the same prompt and the same sheet whichever eyes answer; an unknown / paid key, the switch off,
       FOOTJUDGE_GEMINI_FREE_PAR=0: every sheet to Gemini as before
  D1-3 a free key's first quota 429 (Google names the tier in it) is not waited on: the Gemini eyes rest
       FOOTJUDGE_GEMINI_429_S (600 s), the sheet goes to Claude, the next sheets skip Gemini until the rest is over; a
       spent day reaches quotas.py and the shared breaker; a paid key's 429, a bare 429: waited as before
  D1-4 a free key's 503 is asked once more after 5 s, then the next eyes; a paid key, or Gemini as the last eyes: the
       waits as before
  D1-5 the pool: the free key's 2 + what the next eyes take alone; a throttled free key never narrows Claude's sheets
  D1-6 the watch (FRONTIER_FAST_WATCH_FREE_PAR=1, OFF by default): a free key watches YT_GEMINI_FREE_PAR (4) videos at
       once, the next lane takes the rest at once, a video every later lane failed waits for a Gemini slot; the tier is
       learned from the watcher's 429 too
  D1-7 a replay of fix1's pattern: seconds sat out on busy Gemini answers, old vs new
  D1-8 the review (10-23): a sheet d1 handed on comes back to Gemini once when the next eyes fail (Claude with no key
       behind it); a look that asks Gemini first on purpose (the second look past the Claude budget, STRICT_GEMINI)
       sends nothing to Claude early; the next eyes never take more than their own pool, also once the free key
       rests; the free mark is dated (GEMINI_FREE_MARK_DAYS), a paid-shape 429 ends it, and the watcher's 8 h day budget
       is untouched by it; an older youtube.py without gemini_tier; the watch's slot is taken after the breaker

Every network call is a stand-in (requests.post patched); breakers.json and quotas.json go to a temporary folder
(tests.test_speed_footage.Base); time.sleep is recorded, never slept.
"""

import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from tests.test_speed_footage import Base2, Resp, gemini_ok  # noqa: E402

import footjudge  # noqa: E402
import quotas  # noqa: E402
import youtube as yt  # noqa: E402

# Google's own answers (the shapes of ai.google.dev's rate-limit 429; RetryInfo dropped where a test needs no hint)
PER_MINUTE = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message":
              "You exceeded your current quota, please check your plan and billing details. * Quota exceeded for "
              "metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 10, model: "
              "gemini-3.8-flash",
              "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
                  {"quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                   "quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]}]}}
PER_DAY = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message":
           "You exceeded your current quota, please check your plan and billing details.",
           "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
               {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
               {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "29709s"}]}}
PAID_MINUTE = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message":
               "You exceeded your current quota, please check your plan and billing details.",
               "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
                   {"quotaId": "GenerateRequestsPerMinutePerProjectPerModel"}]}]}}
OVERLOADED = {"error": {"code": 503, "status": "UNAVAILABLE", "message": "The model is overloaded. Please try again later."}}

ENV = ("FRONTIER_FAST_GEMINI_FREE", "FRONTIER_FAST_WATCH_FREE_PAR", "FOOTJUDGE_GEMINI_FREE_PAR",
       "FOOTJUDGE_GEMINI_429_S", "FOOTJUDGE_GEMINI_503_S", "YT_GEMINI_FREE_PAR", "GEMINI_TIER",
       "FRONTIER_TOKEN_VERDICT_CACHE", "FRONTIER_FAST_JUDGE_WORKERS", "FRONTIER_FAST_WATCH_THINK",
       "FRONTIER_FAST_DEAD_LANES", "YT_WATCH_WIDE", "YT_WATCH_WORKERS")


def verdicts_for(prompt: str) -> str:
    """Every row label the prompt lists, kept — the same answer whichever eyes give it."""
    labs = sorted({ln.split(" — ")[0].strip() for ln in prompt.splitlines() if ln[:1] == "C" and " — " in ln})
    return json.dumps([{"id": lab, "verdict": "keep", "problem": "none", "where": "", "reason": "fits"}
                       for lab in labs])


class Eyes:
    """Gemini (googleapis) and Claude (the engine's claude_vision) stand-ins: what each was asked, how many at once."""
    CLAUDE_PROVIDER = "claudecode"

    def __init__(self, gemini=None, hold=0.0):
        self.lock = threading.Lock()
        self.gemini = gemini or (lambda body: gemini_ok(verdicts_for(body["contents"][0]["parts"][-1]["text"])))
        self.hold = hold
        self.now = {"gemini": 0, "claude": 0}
        self.peak = {"gemini": 0, "claude": 0}
        self.prompts = {"gemini": [], "claude": []}
        self.posts = []
        self.logs = []

    def _in(self, who):
        with self.lock:
            self.now[who] += 1
            self.peak[who] = max(self.peak[who], self.now[who])

    def _out(self, who):
        with self.lock:
            self.now[who] -= 1

    def post(self, url, headers=None, json=None, timeout=None, **kw):
        if "generativelanguage" not in url:
            raise AssertionError(f"unexpected POST {url}")
        self._in("gemini")
        try:
            with self.lock:
                self.posts.append(url)
                self.prompts["gemini"].append(json["contents"][0]["parts"][-1]["text"])
            if self.hold:
                threading.Event().wait(self.hold)              # (time.sleep is recorded by the tests, not slept)
            return self.gemini(json)
        finally:
            self._out("gemini")

    def claude_vision(self, prompt, images, max_tokens=3000):
        self._in("claude")
        try:
            with self.lock:
                self.prompts["claude"].append(prompt)
            if self.hold:
                threading.Event().wait(self.hold)
            return verdicts_for(prompt)
        finally:
            self._out("claude")

    def log(self, msg):
        self.logs.append(str(msg))


class D1Base(Base2):
    def setUp(self):
        super().setUp()
        self._d1 = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ.update(GEMINI_API_KEY="test-key-gemini-d1", GEMINI_MODEL="gemini-3.8-flash",
                          FRONTIER_TOKEN_VERDICT_CACHE="0", FRONTIER_FAST_WATCH_THINK="0")
        self.clear()
        self.img = self.tmp / "sheet.jpg"
        self.img.write_bytes(b"\xff\xd8\xff")

    def tearDown(self):
        self.clear()
        for k, v in self._d1.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    @staticmethod
    def clear():
        footjudge._EYES_REST.clear()
        footjudge._HANDOFF.later = None
        quotas._FREE_SEEN.clear()
        quotas._SLOTS.clear()

    def known_free(self):
        self.assertTrue(quotas.mark_free("gemini", json.dumps(PER_MINUTE)))
        self.assertTrue(quotas.free("gemini"))

    def items(self, n):
        return [{"id": f"i{k}", "path": str(self.tmp / f"c{k}.mp4"), "dur": 3.0, "words": f"the words of shot {k}",
                 "src": "a source", "_frames": ["f"]} for k in range(n)]

    def judge(self, eyes, n=6, out=None, busy_s=None):
        out = out or (self.tmp / "gates" / "footage")
        out.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(yt.requests, "post", side_effect=eyes.post), \
                mock.patch.object(footjudge, "sheet", return_value=self.img):
            if busy_s is None:
                return footjudge._judge_pass(eyes, self.items(n), "Concorde", out, "gate", 1)
            with footjudge.busy_cap(out, busy_s):
                return footjudge._judge_pass(eyes, self.items(n), "Concorde", out, "gate", 1)


# ── D1-1: quotas.py ───────────────────────────────────────────────────────────────────────────────────────────────
class QuotasFreeTest(D1Base):
    def test_a_free_tier_429_marks_the_key_free(self):
        self.assertFalse(quotas.free("gemini"))                       # unknown: not known free
        self.assertFalse(quotas.mark_free("gemini", json.dumps(PAID_MINUTE)))   # a paid key's 429 says nothing
        self.assertFalse(quotas.free("gemini"))
        self.assertTrue(quotas.mark_free("gemini", json.dumps(PER_MINUTE)))
        self.assertTrue(quotas.free("gemini"))
        row = json.loads(quotas._file().read_text(encoding="utf-8"))["gemini"]
        self.assertEqual([bool(r.get("free_tier_at")) for r in row.values()], [True])
        self.assertEqual([r.get("free") for r in row.values()], [None])   # (review: the 8 h day budget's "free" untouched)
        self.assertNotIn("test-key-gemini-d1", quotas._file().read_text(encoding="utf-8"))   # a hash, never the key
        self.assertFalse(quotas.mark_free("openlux", json.dumps(PER_MINUTE)))   # only Google's own key
        self.assertFalse(quotas.free("openlux"))
        os.environ["GEMINI_TIER"] = "paid"
        self.assertFalse(quotas.free("gemini"))                       # GEMINI_TIER=paid: never
        os.environ["GEMINI_TIER"] = "free"
        os.environ["GEMINI_API_KEY"] = "another-key"
        self.assertTrue(quotas.free("gemini"))                        # GEMINI_TIER=free: always
        os.environ.pop("GEMINI_TIER")
        self.assertFalse(quotas.free("gemini"))                       # another key has its own row
        os.environ.pop("GEMINI_API_KEY")
        self.assertFalse(quotas.free("gemini"))

    def test_a_spent_day_still_marks_it_free(self):
        self.assertEqual(quotas.bad_answer("gemini", "Gemini HTTP 429 (quota spent per day, retry in 29709 s): x"),
                         "day")
        self.assertTrue(quotas.free("gemini"))

    def test_slots(self):
        self.assertTrue(quotas.take("gemini", 2))
        self.assertTrue(quotas.take("gemini", 2))
        self.assertFalse(quotas.take("gemini", 2))                    # full: at once, no wait
        self.assertTrue(quotas.take("gemini", 3))                     # a caller with a larger cap shares the count
        self.assertFalse(quotas.take("gemini", 3))
        self.assertEqual(quotas.in_flight("gemini"), 3)
        self.assertTrue(quotas.take("openlux", 1))                    # (lanes apart)
        got = []
        t = threading.Thread(target=lambda: got.append(quotas.take("gemini", 3, wait=True)))
        t.start()
        threading.Event().wait(0.05)
        self.assertEqual(got, [])                                     # waiting for a slot
        quotas.give("gemini")
        t.join(5)
        self.assertEqual(got, [True])
        self.assertEqual(quotas.in_flight("gemini"), 3)
        self.assertTrue(quotas.take("gemini", 1, wait=True, timeout=0))   # a lost give() never stops a call
        for _ in range(10):
            quotas.give("gemini")
        self.assertEqual(quotas.in_flight("gemini"), 0)


# ── D1-2: two sheets at once on a free key, the next eyes the rest ─────────────────────────────────────────────────
class FreeParTest(D1Base):
    def test_a_free_key_judges_two_sheets_at_once_claude_the_rest(self):
        self.known_free()
        eyes = Eyes(hold=0.15)
        res = self.judge(eyes, 8, busy_s=20)
        self.assertEqual(len(res), 8)
        self.assertEqual({v["verdict"] for v in res.values()}, {"keep"})
        self.assertLessEqual(eyes.peak["gemini"], 2)
        self.assertGreaterEqual(eyes.peak["gemini"], 1)
        by = [v["eyes"] for v in res.values()]
        self.assertGreater(by.count("claude"), 0)                     # the rest went on at once ...
        self.assertGreater(by.count("gemini"), 0)
        self.assertEqual(self.sleeps, [])                             # ... nobody sat out a wait
        self.assertTrue(self.events("judge_eyes_skipped"))
        self.assertEqual(quotas.in_flight("gemini"), 0)               # every slot given back
        # the same question whichever eyes answer: one template, one sheet, every row in it
        for p in eyes.prompts["gemini"] + eyes.prompts["claude"]:
            self.assertTrue(p.startswith("You are the picture editor of a documentary titled \"Concorde\""), p[:80])
            self.assertIn('C1 — narrator while on screen: "the words of shot ', p)
        old = self.old_prompts(8)
        self.assertEqual(sorted(eyes.prompts["gemini"] + eyes.prompts["claude"]), old)

    def old_prompts(self, n):
        os.environ["FRONTIER_FAST_GEMINI_FREE"] = "0"
        try:
            eyes = Eyes()
            self.judge(eyes, n, busy_s=20)
            return sorted(eyes.prompts["gemini"] + eyes.prompts["claude"])
        finally:
            os.environ.pop("FRONTIER_FAST_GEMINI_FREE")

    def test_switch_off_unknown_key_and_zero_are_as_before(self):
        for arm in ("off", "unknown", "zero"):
            self.clear()
            footjudge._THROTTLED.clear()
            (self.tmp / "quotas.json").unlink(missing_ok=True)
            if arm != "unknown":
                self.known_free()
            if arm == "off":
                os.environ["FRONTIER_FAST_GEMINI_FREE"] = "0"
            if arm == "zero":
                os.environ["FOOTJUDGE_GEMINI_FREE_PAR"] = "0"
            eyes = Eyes(hold=0.1)
            res = self.judge(eyes, 6, busy_s=20)
            self.assertEqual({v["eyes"] for v in res.values()}, {"gemini"}, arm)   # every sheet to Gemini
            self.assertGreater(eyes.peak["gemini"], 2, arm)                       # several at once
            for k in ("FRONTIER_FAST_GEMINI_FREE", "FOOTJUDGE_GEMINI_FREE_PAR"):
                os.environ.pop(k, None)

    def test_gemini_as_the_last_eyes_waits_for_its_slot(self):
        self.known_free()
        eyes = Eyes(hold=0.1)
        out = self.tmp / "gates" / "footage"
        out.mkdir(parents=True)
        with mock.patch.object(yt.requests, "post", side_effect=eyes.post), \
                mock.patch.object(footjudge, "sheet", return_value=self.img):
            res = footjudge._judge_pass(None, self.items(5), "Concorde", out, "gate", 1)   # no Claude here
        self.assertEqual({v["eyes"] for v in res.values()}, {"gemini"})
        self.assertEqual(len(res), 5)                                   # nothing left unjudged
        self.assertLessEqual(eyes.peak["gemini"], 2)
        self.assertEqual(footjudge._workers(None, "", 5), 2)


# ── D1-3: the first quota 429 rests the Gemini eyes ───────────────────────────────────────────────────────────────
class Quota429Test(D1Base):
    def test_first_429_rests_gemini_and_claude_judges(self):
        os.environ["FRONTIER_FAST_JUDGE_WORKERS"] = "0"                 # (one sheet at a time: a clear sequence)
        os.environ["FOOTJUDGE_WORKERS"] = "1"
        eyes = Eyes(gemini=lambda body: Resp(429, PER_MINUTE))
        res = self.judge(eyes, 4, busy_s=20)
        self.assertEqual([v["eyes"] for v in res.values()], ["claude"] * 4)
        self.assertEqual(len(eyes.posts), 1)                           # asked once, never again for 10 min
        self.assertEqual(self.sleeps, [])                              # no 20 s wait on it
        self.assertTrue(footjudge._resting("gemini"))
        self.assertEqual(len(self.events("judge_eyes_rest")), 1)
        self.assertAlmostEqual(footjudge._EYES_REST["gemini"][0] - time.time(), 600, delta=5)
        self.assertTrue(quotas.free("gemini"))                         # the answer named the free tier
        self.assertEqual(footjudge._order(), ["openlux", "claude", "gemini"])
        # the rest over: Gemini first again
        footjudge._EYES_REST["gemini"] = (time.time() - 1, "x")
        eyes.gemini = lambda body: gemini_ok(verdicts_for(body["contents"][0]["parts"][-1]["text"]))
        res = self.judge(eyes, 2, busy_s=20)
        self.assertEqual([v["eyes"] for v in res.values()], ["gemini"] * 2)
        os.environ["FOOTJUDGE_GEMINI_429_S"] = "60"
        footjudge._rest("gemini", None)
        self.assertAlmostEqual(footjudge._EYES_REST["gemini"][0] - time.time(), 60, delta=5)

    def test_the_old_way_waits_20_s_on_every_sheet(self):
        os.environ.update(FRONTIER_FAST_GEMINI_FREE="0", FRONTIER_FAST_JUDGE_WORKERS="0", FOOTJUDGE_WORKERS="1",
                          FRONTIER_BREAKER_FAILS="100")
        eyes = Eyes(gemini=lambda body: Resp(429, PER_MINUTE))
        res = self.judge(eyes, 3, busy_s=20)
        self.assertEqual([v["eyes"] for v in res.values()], ["claude"] * 3)
        self.assertEqual(self.sleeps, [20.0] * 3)                      # fix1: 20 s a sheet, then Claude
        self.assertEqual(len(eyes.posts), 6)
        self.assertFalse(footjudge._EYES_REST)
        self.assertFalse(quotas.free("gemini"))                        # nothing learned

    def test_a_paid_key_quota_429_is_waited_as_before(self):
        os.environ.update(FOOTJUDGE_WORKERS="1", FRONTIER_BREAKER_FAILS="100")
        eyes = Eyes(gemini=lambda body: Resp(429, PAID_MINUTE))
        res = self.judge(eyes, 2, busy_s=20)
        self.assertEqual([v["eyes"] for v in res.values()], ["claude"] * 2)
        self.assertEqual((len(eyes.posts), self.sleeps), (4, [20.0, 20.0]))   # the gate's 20 s, as before
        self.assertFalse(footjudge._EYES_REST)
        self.assertFalse(quotas.free("gemini"))                        # no tier named: not marked free

    def test_a_bare_429_is_waited_as_before(self):
        os.environ.update(FOOTJUDGE_WORKERS="1")
        seq = [Resp(429, text="busy"), None]
        eyes = Eyes()
        ok = eyes.gemini
        eyes.gemini = lambda body: seq.pop(0) or ok(body)
        res = self.judge(eyes, 1, busy_s=20)
        self.assertEqual([v["eyes"] for v in res.values()], ["gemini"])
        self.assertEqual(self.sleeps, [20.0])
        self.assertFalse(footjudge._EYES_REST)

    def test_a_spent_day_reaches_quotas_and_the_shared_breaker(self):
        os.environ.update(FOOTJUDGE_WORKERS="1")
        eyes = Eyes(gemini=lambda body: Resp(429, PER_DAY))
        res = self.judge(eyes, 2, busy_s=20)
        self.assertEqual([v["eyes"] for v in res.values()], ["claude"] * 2)
        self.assertEqual(len(eyes.posts), 1)
        self.assertFalse(quotas.allow("gemini"))                       # the watcher skips it until midnight Pacific
        self.assertGreater(yt.breaker("gemini").quota_left(), 3600)    # and every Frontier here (breakers.json)
        failed = [e["err"] for e in self.events("judge_eyes_failed")]
        self.assertTrue(any("quota spent per day, retry in 29709 s" in e for e in failed), failed)

    def test_gemini_alone_keeps_the_old_waits(self):
        os.environ.update(FOOTJUDGE_WORKERS="1")
        eyes = Eyes(gemini=lambda body: Resp(429, PER_MINUTE))
        with mock.patch.object(yt.requests, "post", side_effect=eyes.post):
            footjudge._HANDOFF.later = False
            with self.assertRaises(RuntimeError) as cm:
                footjudge._gemini("p", [self.img], busy_s=20)
        self.assertEqual(self.sleeps, [20.0])                          # no other eyes: waited as before
        self.assertIn("HTTP 429", str(cm.exception))
        self.assertTrue(footjudge._resting("gemini"))                  # (and noted: the next sheet's order)


# ── D1-4: a free key's 503 ────────────────────────────────────────────────────────────────────────────────────────
class Busy503Test(D1Base):
    def test_free_key_503_once_more_after_5_s_then_claude(self):
        self.known_free()
        os.environ.update(FOOTJUDGE_WORKERS="1", FRONTIER_BREAKER_FAILS="100")
        eyes = Eyes(gemini=lambda body: Resp(503, OVERLOADED))
        res = self.judge(eyes, 2, busy_s=20)
        self.assertEqual([v["eyes"] for v in res.values()], ["claude"] * 2)
        self.assertEqual(self.sleeps, [5.0, 5.0])                      # 5 s each, not 20
        self.assertEqual(len(eyes.posts), 4)
        self.assertFalse(footjudge._EYES_REST)                         # a 503 is no quota: no rest
        # outside the gate too (the fetch's 20 + 45 + 80 s)
        self.sleeps.clear()
        res = self.judge(eyes, 1, out=self.tmp / "footjudge")
        self.assertEqual((self.sleeps, [v["eyes"] for v in res.values()]), ([5.0], ["claude"]))
        os.environ["FOOTJUDGE_GEMINI_503_S"] = "2"
        self.sleeps.clear()
        self.judge(eyes, 1)
        self.assertEqual(self.sleeps, [2.0])

    def test_a_503_that_clears_is_answered_by_gemini(self):
        self.known_free()
        os.environ.update(FOOTJUDGE_WORKERS="1")
        seq = [Resp(503, OVERLOADED), None]
        eyes = Eyes()
        ok = eyes.gemini
        eyes.gemini = lambda body: seq.pop(0) if seq and seq[0] is not None else ok(body)
        res = self.judge(eyes, 1, busy_s=20)
        self.assertEqual(([v["eyes"] for v in res.values()], self.sleeps), (["gemini"], [5.0]))

    def test_paid_key_or_last_eyes_wait_as_before(self):
        os.environ.update(FOOTJUDGE_WORKERS="1", FRONTIER_BREAKER_FAILS="100")
        eyes = Eyes(gemini=lambda body: Resp(503, OVERLOADED))
        self.judge(eyes, 1, busy_s=20)
        self.assertEqual(self.sleeps, [20.0])                          # not known free: the gate's 20 s
        self.known_free()
        self.sleeps.clear()
        with mock.patch.object(yt.requests, "post", side_effect=eyes.post):
            with self.assertRaises(RuntimeError):
                footjudge._gemini("p", [self.img])                     # a direct caller (no other eyes known)
        self.assertEqual(self.sleeps, [20.0, 45.0, 80.0])


# ── D1-5: the pool ─────────────────────────────────────────────────────────────────────────────────────────────────
class PoolTest(D1Base):
    def test_workers(self):
        cli, api = Eyes(), Eyes()
        api.CLAUDE_PROVIDER = "anthropic"
        self.assertEqual(footjudge._workers(cli, "", 9), 6)            # an unknown key: as before
        self.known_free()
        self.assertEqual(footjudge._workers(cli, "", 9), 2 + 3)        # 2 on Gemini + Claude Code's 3
        self.assertEqual(footjudge._workers(api, "", 9), 2 + 6)        # 2 + the API lane's 6
        self.assertEqual(footjudge._workers(None, "", 9), 2)           # Gemini alone: its 2
        self.assertEqual(footjudge._workers(cli, "claude", 9), 3)      # Claude first: Claude's pool
        footjudge._rest("gemini", None)
        self.assertEqual(footjudge._workers(cli, "", 9), 3)            # resting: the next eyes' pool
        footjudge._EYES_REST.clear()
        os.environ["FRONTIER_FAST_GEMINI_FREE"] = "0"
        self.assertEqual(footjudge._workers(cli, "", 9), 6)
        os.environ.pop("FRONTIER_FAST_GEMINI_FREE")
        os.environ["FOOTJUDGE_WORKERS"] = "4"
        self.assertEqual(footjudge._workers(cli, "", 9), 4)            # an explicit number always wins

    def test_a_throttled_free_key_does_not_narrow_the_other_eyes(self):
        t = time.time() - 1
        footjudge._THROTTLED["gemini"] = time.time()
        self.assertTrue(footjudge._throttled_since(t))                 # unknown key: narrows as before
        self.known_free()
        self.assertFalse(footjudge._throttled_since(t))                # free: its 2 sheets are its cap
        footjudge._THROTTLED["openlux"] = time.time()
        self.assertTrue(footjudge._throttled_since(t))                 # the relay still narrows
        footjudge._THROTTLED.pop("openlux")
        os.environ["FRONTIER_FAST_GEMINI_FREE"] = "0"
        self.assertTrue(footjudge._throttled_since(t))


# ── D1-6: the watch ───────────────────────────────────────────────────────────────────────────────────────────────
class WatchTest(D1Base):
    LOG = '{"video": "v", "shots": [{"start": "00:01.0", "end": "00:04.0", "shows": "x", "kind": "news"}]}'

    def setUp(self):
        super().setUp()
        os.environ["OPENLUX_API_KEY"] = "test-key-openlux"
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.asked = []

    def watch(self, openlux_fails=False):
        def gemini_log(url, prompt, span=None, relay=False, file=None, backoff_s=None):
            self.asked.append("openlux" if relay else "gemini")
            if relay and openlux_fails:
                raise RuntimeError("OpenLux HTTP 500: busy")
            return self.LOG
        with mock.patch.object(yt, "_gemini_log", side_effect=gemini_log):
            return yt._log_one("abcdefghijk", self.work, "p")

    def test_off_by_default(self):
        self.known_free()
        self.assertEqual(yt._watch_free_cap(), 0)
        for _ in range(6):
            quotas.take("gemini", 99)                                  # (the judge holding slots: no effect here)
        self.assertTrue(self.watch()["shots"])
        self.assertEqual(self.asked, ["gemini"])

    def test_the_cap_hands_the_video_on_and_comes_back_when_the_rest_fail(self):
        os.environ["FRONTIER_FAST_WATCH_FREE_PAR"] = "1"
        self.assertEqual(yt._watch_free_cap(), 0)                      # an unknown key: no cap
        self.known_free()
        self.assertEqual(yt._watch_free_cap(), 4)
        os.environ["YT_GEMINI_FREE_PAR"] = "2"
        self.assertEqual(yt._watch_free_cap(), 2)
        self.assertTrue(self.watch()["shots"])                          # a free slot: Gemini
        self.assertEqual(self.asked, ["gemini"])
        self.assertEqual(quotas.in_flight("gemini"), 0)
        quotas.take("gemini", 2)
        quotas.take("gemini", 2)
        self.asked.clear()
        self.assertTrue(self.watch()["shots"])
        self.assertEqual(self.asked, ["openlux"])                       # full: the relay at once
        self.assertTrue(self.events("watch_free_full"))
        # every lane after it failed: the video waits for a Gemini slot (given back 0.1 s later)
        self.asked.clear()
        threading.Timer(0.1, lambda: quotas.give("gemini")).start()
        self.assertTrue(self.watch(openlux_fails=True)["shots"])
        self.assertEqual(self.asked, ["openlux", "gemini"])
        self.assertEqual(quotas.in_flight("gemini"), 1)                 # its own slot given back, the other held
        quotas.give("gemini")

    def test_the_watcher_learns_the_tier(self):
        url = "https://www.youtube.com/watch?v=abcdefghijk"
        os.environ["FRONTIER_FAST_GEMINI_FREE"] = "0"
        with mock.patch.object(yt.requests, "post", side_effect=[Resp(429, PER_MINUTE), gemini_ok("a")]):
            self.assertEqual(yt._gemini_log(url, "p"), "a")
        self.assertFalse(quotas.free("gemini"))                         # off: nothing learned
        os.environ.pop("FRONTIER_FAST_GEMINI_FREE")
        with mock.patch.object(yt.requests, "post", side_effect=[Resp(429, PER_MINUTE), gemini_ok("a")]):
            self.assertEqual(yt._gemini_log(url, "p"), "a")
        self.assertTrue(quotas.free("gemini"))
        self.assertEqual(self.sleeps, [25.0, 25.0])                     # the watcher's own waits are unchanged


# ── D1-7: fix1's pattern, replayed ───────────────────────────────────────────────────────────────────────────────
class ReplayTest(D1Base):
    """A free key that answers two calls at once and 503 / per-minute 429 to the rest (fix1, after "stage4.plan"),
    Claude answering everything: what the gate's sheets sit out on busy Gemini answers (time.sleep recorded)."""

    def gate(self, n, on):
        self.clear()
        footjudge._THROTTLED.clear()
        yt._BREAKERS.clear()
        (self.tmp / "breakers.json").unlink(missing_ok=True)
        self.known_free()
        if not on:
            os.environ["FRONTIER_FAST_GEMINI_FREE"] = "0"
        lock, now = threading.Lock(), [0]
        k = [0]

        def gemini(body):
            with lock:
                k[0] += 1
                busy = now[0] > 2
                code = 503 if k[0] % 2 else 429
            if busy:
                return Resp(code, OVERLOADED if code == 503 else PER_MINUTE)
            return gemini_ok(verdicts_for(body["contents"][0]["parts"][-1]["text"]))

        eyes = Eyes(gemini=gemini, hold=0.05)
        real_in, real_out = eyes._in, eyes._out

        def _in(who):
            real_in(who)
            if who == "gemini":
                with lock:
                    now[0] += 1

        def _out(who):
            real_out(who)
            if who == "gemini":
                with lock:
                    now[0] -= 1
        eyes._in, eyes._out = _in, _out
        self.sleeps.clear()
        res = self.judge(eyes, n, busy_s=20)
        os.environ.pop("FRONTIER_FAST_GEMINI_FREE", None)
        return res, list(self.sleeps), eyes

    def test_seconds_sat_out(self):
        old, old_s, old_e = self.gate(12, on=False)
        new, new_s, new_e = self.gate(12, on=True)
        self.assertEqual(len(old), 12)
        self.assertEqual(len(new), 12)
        self.assertEqual({v["verdict"] for v in new.values()}, {"keep"})
        self.assertLessEqual(new_e.peak["gemini"], 2)
        self.assertLess(sum(new_s), sum(old_s))
        self.assertEqual(sum(new_s), 0.0)                               # 2 at once: the free key never says busy
        print(f"\n      fix1 replay, 12 sheets: old {sum(old_s):.0f} s sat out on busy Gemini "
              f"({len(old_s)} waits, Gemini peak {old_e.peak['gemini']}), new {sum(new_s):.0f} s "
              f"(Gemini peak {new_e.peak['gemini']}; eyes {sorted({v['eyes'] for v in new.values()})})")


# ── D1-8: the review (10-23) ─────────────────────────────────────────────────────────────────────────────────────
class ClaudeDown(Eyes):
    """Claude that never answers (CLAUDE_PROVIDER=kie without ANTHROPIC_API_KEY, a plan limit, an open breaker) — it
    still counts as eyes that could take a sheet (the engine has claude_vision)."""

    def claude_vision(self, prompt, images, max_tokens=3000):
        self._in("claude")
        try:
            with self.lock:
                self.prompts["claude"].append(prompt)
            raise RuntimeError("anthropic: API key missing (vision needs Anthropic)")
        finally:
            self._out("claude")


def gemini_answers(body):
    return gemini_ok(verdicts_for(body["contents"][0]["parts"][-1]["text"]))


class ReviewTest(D1Base):
    def fresh(self, on=True):
        self.clear()
        footjudge._THROTTLED.clear()
        yt._BREAKERS.clear()
        (self.tmp / "quotas.json").unlink(missing_ok=True)
        (self.tmp / "breakers.json").unlink(missing_ok=True)
        self.sleeps.clear()
        if on:
            os.environ.pop("FRONTIER_FAST_GEMINI_FREE", None)
        else:
            os.environ["FRONTIER_FAST_GEMINI_FREE"] = "0"
        self.known_free()

    # (1) a sheet handed on comes back to Gemini when the next eyes fail
    def test_claude_down_every_sheet_still_judged(self):
        got = {}
        for on in (False, True):
            self.fresh(on)
            eyes = ClaudeDown(hold=0.1)
            res = self.judge(eyes, 10, busy_s=20)
            got[on] = res
            self.assertEqual(len(res), 10, f"switch {'on' if on else 'off'}")
            self.assertEqual({v["eyes"] for v in res.values()}, {"gemini"})
            self.assertLessEqual(eyes.peak["gemini"], 2 if on else 6)
            self.assertEqual(quotas.in_flight("gemini"), 0)
        self.assertEqual(sorted(got[True]), sorted(got[False]))
        self.assertEqual({v["verdict"] for v in got[True].values()}, {"keep"})

    def test_a_quick_429_comes_back_when_claude_fails(self):
        os.environ["FOOTJUDGE_WORKERS"] = "1"
        for on in (False, True):
            self.fresh(on)
            seq = [Resp(429, PER_MINUTE)]
            lock = threading.Lock()

            def gem(body):
                with lock:
                    r = seq.pop(0) if seq else None
                return r or gemini_answers(body)
            eyes = ClaudeDown(gemini=gem)
            res = self.judge(eyes, 1, busy_s=20)
            self.assertEqual([v["eyes"] for v in res.values()], ["gemini"], f"switch {'on' if on else 'off'}")
            self.assertEqual(len(eyes.posts), 2)
            # off: the 20 s wait, then Gemini; on: the 429 handed on at once, Claude failed, Gemini asked again (its
            # rest does not keep the last eyes out) — no wait at all
            self.assertEqual(self.sleeps, [] if on else [20.0])
        self.assertEqual(len(self.events("judge_eyes_failed")), 2)     # (on: Gemini's 429, then Claude)

    def test_gemini_comes_back_only_once(self):
        os.environ["FOOTJUDGE_WORKERS"] = "1"
        self.fresh()
        eyes = ClaudeDown(gemini=lambda body: Resp(429, PER_MINUTE))
        res = self.judge(eyes, 1, busy_s=20)
        self.assertEqual(res, {})                                     # nobody answered: unjudged, as before ...
        self.assertLessEqual(len(eyes.posts), 2 + 2 * 2)              # ... after a bounded number of asks per attempt
        self.assertEqual(len(eyes.prompts["claude"]), 2)              # (one Claude ask per attempt)

    # (2) a look that asks Gemini first on purpose sends nothing to Claude early
    def second_look(self, eyes, prefer="gemini", n=9):
        out = self.tmp / "gates" / "footage"
        out.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(yt.requests, "post", side_effect=eyes.post), \
                mock.patch.object(footjudge, "sheet", return_value=self.img):
            return footjudge._judge_pass(eyes, self.items(n), "Concorde", out, "gate_2nd", 1, prefer=prefer,
                                         second=True)

    def test_second_look_past_the_claude_budget_stays_on_gemini(self):
        for on in (False, True):
            self.fresh(on)
            eyes = Eyes(hold=0.1)
            res = self.second_look(eyes)
            self.assertEqual(len(res), 9)
            self.assertEqual(len(eyes.prompts["claude"]), 0, f"switch {'on' if on else 'off'}")
            self.assertLessEqual(eyes.peak["gemini"], 2 if on else 6)
        self.assertEqual(footjudge._workers(Eyes(), "gemini", 9), 2)   # Claude's pool is not added
        api = Eyes()
        api.CLAUDE_PROVIDER = "anthropic"
        self.assertEqual(footjudge._workers(api, "gemini", 9), 2)
        self.assertEqual(footjudge._workers(Eyes(), "", 9), 2 + 3)     # (the first look: as before)
        os.environ["FRONTIER_TOKEN_AB_STRICT_GEMINI"] = "1"
        try:
            self.assertEqual(footjudge._strict_first(True), "gemini")
            self.assertEqual(footjudge._workers(Eyes(), footjudge._strict_first(True), 9), 2)
        finally:
            os.environ.pop("FRONTIER_TOKEN_AB_STRICT_GEMINI")

    def test_second_look_on_a_resting_key_waits_for_gemini(self):
        self.fresh()
        os.environ["FRONTIER_BREAKER_FAILS"] = "100"
        footjudge._rest("gemini", Resp(429, PER_MINUTE))
        self.assertEqual(footjudge._order("gemini"), ["openlux", "gemini", "claude"])   # never behind Claude
        self.assertEqual(footjudge._order(""), ["openlux", "claude", "gemini"])          # (the first look: last)
        seq = [Resp(429, PER_MINUTE)]
        lock = threading.Lock()

        def gem(body):
            with lock:
                r = seq.pop(0) if seq else None
            return r or gemini_answers(body)
        eyes = Eyes(gemini=gem)
        res = self.second_look(eyes, n=4)
        self.assertEqual({v["eyes"] for v in res.values()}, {"gemini"})
        self.assertEqual(len(eyes.prompts["claude"]), 0)
        self.assertEqual(self.sleeps, [20.0])                          # Gemini as the only eyes: waited as before

    def test_second_look_hands_on_to_the_relay_not_claude(self):
        self.fresh()
        os.environ["OPENLUX_API_KEY"] = "test-key-openlux"
        posts = []

        def post(url, headers=None, json=None, timeout=None, **kw):
            posts.append("openlux" if "openlux" in url else "gemini")
            if "openlux" in url:
                return Resp(500, text="relay down")
            return eyes.post(url, headers=headers, json=json, timeout=timeout)
        eyes = Eyes(hold=0.05)
        out = self.tmp / "gates" / "footage"
        out.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(yt.requests, "post", side_effect=post), \
                mock.patch.object(footjudge, "sheet", return_value=self.img):
            res = footjudge._judge_pass(eyes, self.items(6), "Concorde", out, "gate_2nd", 1, prefer="gemini",
                                        second=True)
        self.assertEqual(len(res), 6)
        self.assertEqual({v["eyes"] for v in res.values()}, {"gemini"})   # the relay failed: back on Gemini ...
        self.assertEqual(len(eyes.prompts["claude"]), 0)                    # ... never Claude
        self.assertIn("openlux", posts)

    # (3) the next eyes never take more than their own pool
    def test_claude_code_keeps_its_three_once_the_key_rests(self):
        for provider, pool in (("claudecode", 3), ("anthropic", 6)):
            self.fresh()
            eyes = Eyes(gemini=lambda body: Resp(429, PER_MINUTE), hold=0.15)
            eyes.CLAUDE_PROVIDER = provider
            res = self.judge(eyes, 20, busy_s=20)
            self.assertEqual(len(res), 20)
            self.assertEqual({v["eyes"] for v in res.values()}, {"claude"})
            self.assertLessEqual(eyes.peak["claude"], pool, provider)
            self.assertEqual(eyes.peak["claude"], pool, provider)         # (and it is used)
        # a free key that answers: 2 on Gemini + Claude Code's 3 at once, never more
        self.fresh()
        eyes = Eyes(hold=0.1)
        self.judge(eyes, 12, busy_s=20)
        self.assertLessEqual(eyes.peak["claude"], 3)
        self.assertLessEqual(eyes.peak["gemini"], 2)

    def test_others_limit_only_with_the_d1_pool(self):
        self.fresh()
        self.assertEqual(footjudge._pool(Eyes(), "", 9), (5, 2))
        self.assertEqual(footjudge._pool(None, "", 9), (2, 0))          # Gemini alone: nothing to hold
        self.assertEqual(footjudge._pool(Eyes(), "gemini", 9), (2, 0))
        self.assertEqual(footjudge._pool(Eyes(), "claude", 9), (3, 0))
        os.environ["FRONTIER_FAST_GEMINI_FREE"] = "0"
        self.assertEqual(footjudge._pool(Eyes(), "", 9), (6, 0))

    # (4) the free mark: dated, ended by a paid-shape 429, the watcher's 8 h budget untouched
    def test_the_mark_never_switches_on_the_8_h_budget(self):
        quotas.record("gemini", 8 * 3600.0)                           # a full free day watched
        self.assertTrue(quotas.allow("gemini"))                       # not known free (base): asked as before
        self.known_free()                                             # a per-minute 429 named the free tier
        self.assertTrue(quotas.free("gemini"))
        self.assertTrue(quotas.allow("gemini"))                       # the watch's day budget: as before
        os.environ["GEMINI_TIER"] = "free"
        self.assertFalse(quotas.allow("gemini"))                      # (GEMINI_TIER=free: the budget holds, as before)

    def test_the_mark_expires(self):
        old = time.time() - 4 * 86400
        self.assertTrue(quotas.mark_free("gemini", json.dumps(PER_MINUTE), now=old))
        self.assertFalse(quotas.free("gemini"))                       # 4 days old: no longer known free
        os.environ["GEMINI_FREE_MARK_DAYS"] = "7"
        self.assertTrue(quotas.free("gemini"))
        os.environ.pop("GEMINI_FREE_MARK_DAYS")
        self.assertTrue(quotas.mark_free("gemini", json.dumps(PER_MINUTE)))   # a fresh free-tier answer: known again
        self.assertTrue(quotas.free("gemini"))

    def test_a_paid_shape_429_ends_the_mark(self):
        self.known_free()
        self.assertFalse(quotas.mark_free("gemini", json.dumps(PAID_MINUTE)))
        self.assertFalse(quotas.free("gemini"))                       # the key went on billing
        self.assertFalse(quotas.mark_free("gemini", "Gemini HTTP 429: busy"))  # (no quotaId: nothing either way)
        self.assertFalse(quotas.free("gemini"))
        self.assertTrue(quotas.mark_free("gemini", json.dumps(PER_MINUTE)))   # free again (billing removed)
        self.assertTrue(quotas.free("gemini"))
        # a spent day's "free" (the base's mark) gives way to a later paid answer — for d1's caps only
        self.clear()
        (self.tmp / "quotas.json").unlink()
        quotas.bad_answer("gemini", "Gemini HTTP 429 (quota spent per day, retry in 29709 s): x")
        self.assertTrue(quotas.free("gemini"))
        quotas.mark_free("gemini", json.dumps(PAID_MINUTE))
        self.assertFalse(quotas.free("gemini"))
        os.environ["GEMINI_TIER"] = "free"
        self.assertTrue(quotas.free("gemini"))                        # GEMINI_TIER decides outright

    def test_a_paid_key_429_in_the_gate_is_waited_after_the_mark(self):
        self.fresh()
        os.environ.update(FOOTJUDGE_WORKERS="1", FRONTIER_BREAKER_FAILS="100")
        eyes = Eyes(gemini=lambda body: Resp(429, PAID_MINUTE))
        res = self.judge(eyes, 1, busy_s=20)
        self.assertEqual([v["eyes"] for v in res.values()], ["claude"])
        self.assertEqual(self.sleeps, [20.0])                          # paid now: the gate's 20 s, as before
        self.assertFalse(footjudge._EYES_REST)

    # (5) an older youtube.py without gemini_tier
    def test_an_older_youtube_without_gemini_tier(self):
        self.fresh()
        os.environ["FOOTJUDGE_WORKERS"] = "1"
        seq = [Resp(429, PER_MINUTE)]
        eyes = Eyes(gemini=lambda body: seq.pop(0) if seq else gemini_answers(body))
        real = yt.gemini_tier
        del yt.gemini_tier
        try:
            out = self.tmp / "gates" / "footage"
            out.mkdir(parents=True, exist_ok=True)
            with mock.patch.object(yt.requests, "post", side_effect=eyes.post), \
                    mock.patch.object(footjudge, "sheet", return_value=self.img):
                res = footjudge._judge_pass(None, self.items(1), "Concorde", out, "gate", 1)   # Gemini alone
        finally:
            yt.gemini_tier = real
        self.assertEqual([v["eyes"] for v in res.values()], ["gemini"])
        self.assertFalse([e for e in self.events("judge_eyes_failed") if "AttributeError" in e["err"]
                          or "gemini_tier" in e["err"]])

    # (6) the watch: the slot is taken after the breaker; YT_GEMINI_FREE_PAR=0 means no cap
    def test_watch_slot_after_the_breaker(self):
        os.environ.update(FRONTIER_FAST_WATCH_FREE_PAR="1", OPENLUX_API_KEY="test-key-openlux")
        self.fresh()
        os.environ["YT_GEMINI_FREE_PAR"] = "0"
        self.assertEqual(yt._watch_free_cap(), 0)                     # 0: no cap (as FOOTJUDGE_GEMINI_FREE_PAR)
        os.environ["YT_GEMINI_FREE_PAR"] = "1"
        self.assertEqual(yt._watch_free_cap(), 1)
        work = self.tmp / "work"
        work.mkdir()
        asked, seen, released = [], [], []
        br = yt.breaker("gemini")
        real_acq, real_rel = br.acquire, br.release

        def acq(wait=False):
            seen.append(quotas.in_flight("gemini"))
            return real_acq(wait=wait)

        def rel():
            released.append(1)
            return real_rel()

        def gemini_log(url, prompt, span=None, relay=False, file=None, backoff_s=None):
            asked.append("openlux" if relay else "gemini")
            return WatchTest.LOG
        with mock.patch.object(br, "acquire", side_effect=acq), mock.patch.object(br, "release", side_effect=rel), \
                mock.patch.object(yt, "_gemini_log", side_effect=gemini_log):
            self.assertTrue(yt._log_one("abcdefghijk", work, "p")["shots"])
            self.assertEqual((seen, asked, released), ([0], ["gemini"], []))   # no slot held while asking the breaker
            self.assertEqual(quotas.in_flight("gemini"), 0)
            quotas.take("gemini", 1)                                   # the judge holds the free key's one slot
            seen.clear()
            asked.clear()
            self.assertTrue(yt._log_one("abcdefghijk", work, "p")["shots"])
            self.assertEqual((asked, released), (["openlux"], [1]))   # full: the breaker's call given back, the relay
            self.assertEqual(quotas.in_flight("gemini"), 1)
            quotas.give("gemini")


if __name__ == "__main__":
    unittest.main()
