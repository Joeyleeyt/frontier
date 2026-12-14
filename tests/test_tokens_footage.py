#!/usr/bin/env python3
"""tests/test_tokens_footage.py — Frontier token diet, FOOTAGE steps 1 + 2 (youtube.py, footjudge.py), offline.

    /usr/bin/python3 -m unittest tests.test_tokens_footage -v

What it proves (plan TOKEN_PLAN.md §4 phase 2 + Ověření V5/V9 — the lossless levers):
- every Claude call of the footage step is named (claude_step kinds, core's CALL_POLICY names: plan_beats.needs,
  plan_beats, focus, namesakes, pick, wide, topup, pick.repick, pick.verify, footjudge.first / .second / .cand); a pick
  keeps an outer kind;
- picks, plan_beats and footjudge send the part of their prompt that never changes within a video as a separate,
  BYTE-IDENTICAL system prompt — and system + message is exactly the old prompt; without the engine's channel (or
  with the levers off) the old prompt goes byte for byte;
- a wide / top-up pass shares ONE film catalogue (no candidate dropped: each call's message names exactly the shots it
  read before, and their ids map back to the same moments); it is used only when it pays, the first call warms it;
- the top-up is skipped when YouTube refuses downloads, the Archive added nothing and no Archive film is left;
- plan_beats asks again only for the beats a cut-off answer left out;
- footjudge's verdict cache (<job>/footjudge/verdicts.json): a re-run and the story's other language version (F5) do
  not ask again; other words, another clip, the second look's own flag and FRONTIER_TOKEN_VERDICT_CACHE=0 do.
Step 2 — the LOSSY levers, every one OFF by default and tested both ways (FRONTIER_TOKEN_AB_*): compact shot lines (ids
round-trip to the same moments), wide / top-up caps (each beat's best video kept, at most 12 videos, 10 shots),
plan_beats 2-3 searches, Haiku for the namesake check (Sonnet as before when Haiku cannot answer), footjudge sheets
shrunk to 1568 px for Claude only, a strict look's first eyes Gemini when there is a Gemini key.
Review fixes: the catalogue / system split only on a route that CACHES a system prompt (the real make_video engine on a
farm pod's handoff sends today's prompts byte for byte; kie, FRONTIER_TOKEN_SYSTEM=0 and the user's
DISABLE_PROMPT_CACHING=1 count as uncached; catalog_pays against uncached own lists); the top-up still asks for a
downloaded source whose info file _source loads; a scattered plan_beats gap is asked with its whole batch; the
verdict cache's Redo (fetch_clips' force, --no-cache, the job's Redo salt) and its key's title / line / context.

Nothing real is called: the engine is a fake that records every request (no Claude, no API, no network, no ffmpeg —
contact sheets are mocked); the route tests import make_video without its .env and mock its _handoff / _json_items.
Temporary folders live under TMPDIR and are removed.
"""

import collections
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import requests  # noqa: E402

import footjudge  # noqa: E402
import speedlog  # noqa: E402
import youtube as yt  # noqa: E402

_REAL_SLEEP = time.sleep          # the tests below mock time.sleep (youtube's waits); a worker that must take time
TOKEN_FLAGS = ("FRONTIER_TOKEN_DIET", "FRONTIER_TOKEN_FOOTAGE_SYSTEM", "FRONTIER_TOKEN_FOOTAGE_CATALOG",
               "FRONTIER_TOKEN_TOPUP_SKIP", "FRONTIER_TOKEN_BEATS_MISSING", "FRONTIER_TOKEN_VERDICT_CACHE",
               "YT_PICK_VERIFY", "GEMINI_API_KEY", "OPENLUX_API_KEY", "FOOTJUDGE_VISION", "FOOTJUDGE_SECOND",
               "FOOTJUDGE_WORKERS", "FRONTIER_FAST_JUDGE_WIDE", "FRONTIER_FAST_STORY_CACHE", "FRONTIER_FAST_STORY_AUTO",
               "FRONTIER_STORY_SOURCE", "YT_SHARE_WITH", "AUTOSTYLE_SOURCE_TITLE", "YT_TOPUP",
               "FRONTIER_FOOTAGE_CACHE", "FRONTIER_STORY_MIN_SHARE", "CLAUDE_PROVIDER",
               "FRONTIER_TOKEN_AB_COMPACT_SHOTS", "FRONTIER_TOKEN_AB_WIDE_VIDEOS", "FRONTIER_TOKEN_AB_WIDE_SHOTS",
               "FRONTIER_TOKEN_AB_BEAT_QUERIES", "FRONTIER_TOKEN_AB_HAIKU_NAMESAKES", "FRONTIER_TOKEN_AB_SHEET_RESIZE",
               "FRONTIER_TOKEN_AB_STRICT_GEMINI", "FRONTIER_TOKEN_SYSTEM", "DISABLE_PROMPT_CACHING")
AB_LEVERS = ("COMPACT_SHOTS", "WIDE_VIDEOS", "WIDE_SHOTS", "BEAT_QUERIES", "HAIKU_NAMESAKES")    # youtube.py
AB_JUDGE = ("SHEET_RESIZE", "STRICT_GEMINI")                                                   # footjudge.py


# ── a fake engine: make_video's Claude surface as the footage code sees it ───────────────────────────────────────────
class FakeEngine:
    """claude_step / current_kind / claude_system (the thread-local channel asked for in
    requests/tokens-footage-to-core.md) and _json_items / claude_vision that record every request: its kind, the
    system prompt active in its thread, the message, when it started and ended."""
    STYLE_INFO = {}
    WPM = 140
    CLAUDE_PROVIDER = "claudecode"          # a route that caches a system prompt (youtube._system_cached)

    def __init__(self, answer=None, vision=None):
        self._tls = threading.local()
        self._lock = threading.Lock()
        self.calls, self.logs = [], []
        self.answer = answer or (lambda rec: [])
        self.vision = vision or (lambda rec: "[]")

    def log(self, msg):
        self.logs.append(str(msg))

    def _stack(self, name):
        st = getattr(self._tls, name, None)
        if st is None:
            st = []
            setattr(self._tls, name, st)
        return st

    def _cm(self, name, value):
        eng = self

        class _CM:
            def __enter__(self_):
                st = eng._stack(name)
                st.append(value or (st[-1] if st and name == "kind" else ""))
                return self_

            def __exit__(self_, *exc):
                eng._stack(name).pop()
                return False
        return _CM()

    def claude_step(self, kind=""):
        return self._cm("kind", kind)

    def current_kind(self):
        st = self._stack("kind")
        return st[-1] if st else ""

    def claude_system(self, text):
        return self._cm("system", text)

    def _rec(self, prompt, route, **kw):
        st = self._stack("system")
        rec = dict(kind=self.current_kind(), system=st[-1] if st else "", prompt=prompt, route=route, t0=time.time(), **kw)
        with self._lock:
            self.calls.append(rec)
        return rec

    def _json_items(self, prompt, max_tokens=0):
        rec = self._rec(prompt, "text", max_tokens=max_tokens)
        try:
            return self.answer(rec)
        finally:
            rec["t1"] = time.time()

    def claude_vision(self, prompt, image_paths, model="", max_tokens=2000):
        rec = self._rec(prompt, "vision", images=list(image_paths))
        return self.vision(rec)

    def _extra_block(self):
        return "\n\nEXTRA INSTRUCTIONS FROM THE CREATOR FOR THIS VIDEO — be calm.\n"


class NoChannel(FakeEngine):
    """An engine from before the system-prompt channel: names its calls, sends one prompt."""
    claude_system = None


# ── fixtures ────────────────────────────────────────────────────────────────────────────────────────────────────────
TOPICS = ("harbour", "tower", "dredger", "sheikh", "airport", "market", "creek", "trade", "oil", "bank", "desert",
          "palace")


def shot(i, start, shows, kind="news", text="none"):
    return {"i": i, "start": float(start), "end": float(start) + 4.5, "shows": shows, "kind": kind, "text": text,
            "logo": ""}


def video(vid, title, topic, n=20, channel="AP Archive", height=1080):
    return {"id": vid, "title": title, "channel": channel, "height": height,
            "usable": [shot(i, 6 * i, f"{topic} scene {i} with {TOPICS[(i * 7) % len(TOPICS)]} crowd")
                       for i in range(n)]}


def beat(w, topic, t=None):
    return {"w": w, "t": float(t if t is not None else 6 * w), "dur": 6.0, "beat": True, "mode": "literal",
            "text": f"In 1979 the {topic} changed the city for good, sentence {w}.", "subject": f"Dubai {topic} 1979",
            "need": f"the {topic}", "q": f"Dubai {topic} 1979", "q2": "", "qs": [f"Dubai {topic} 1979"], "person": ""}


def pool(n=30, shots=20):
    return [video(f"vid{k:08d}", f"Dubai {TOPICS[k % len(TOPICS)]} archive film {k}", TOPICS[k % len(TOPICS)], shots)
            for k in range(n)]


CFG = {"official_extra": [], "brief": "", "pick_taste": "Prefer archive film."}


def picks_answer(rec):
    """An editor that gives the j-th beat it is asked about the j-th shot id the message lists."""
    bs = [int(x) for x in re.findall(r"^B(\d+) \(", rec["prompt"], re.M)]
    ids = re.findall(r"\bV\d+\.\d+\b", rec["prompt"].split("SHOTS", 1)[-1])
    return [{"b": b, "person": "", "shots": [{"id": ids[j % len(ids)], "match": "literal", "person": "", "why": "x",
                                               "line": "In 1979 the"}]} for j, b in enumerate(bs)] if ids else []


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tokens_footage_"))
        self.env = mock.patch.dict(os.environ, {})
        self.env.start()
        for k in TOKEN_FLAGS:
            os.environ.pop(k, None)
        self.home = mock.patch.object(yt, "_FRONTIER_HOME", self.tmp / "home")
        self.home.start()
        self.job = self.tmp / "job"
        (self.job / "youtube").mkdir(parents=True)
        speedlog.set_job(self.job)
        self.sleep = mock.patch.object(yt.time, "sleep", side_effect=lambda s: None)
        self.sleep.start()
        self.head = mock.patch.object(yt.requests, "head", side_effect=requests.ConnectionError("offline test"))
        self.head.start()
        # (10-21: the breakers other processes on this Mac share — a real render's Gemini day quota failed 3 tests)
        self.brk = mock.patch.object(yt, "_SHARED_BREAKERS", self.tmp / "breakers.json")
        self.brk.start()
        import quotas                    # (and the watchers' day account: footjudge orders its eyes by it since 10-21)
        self.quotas = mock.patch.object(quotas, "FILE", self.tmp / "quotas.json")
        self.quotas.start()
        quotas._BAD.clear()
        quotas._REST.clear()
        for d in (yt._STORY, yt._SHARE, yt._SIB, yt._MEM):
            d.clear()
        yt._BREAKERS.clear()
        footjudge._DEAD.clear()

    def tearDown(self):
        self.quotas.stop()
        self.brk.stop()
        self.head.stop()
        self.sleep.stop()
        self.home.stop()
        self.env.stop()
        speedlog.set_job(None)
        for d in (yt._STORY, yt._SHARE, yt._SIB, yt._MEM):
            d.clear()
        yt._BREAKERS.clear()
        footjudge._DEAD.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def events(self, kind=None):
        return [r for r in speedlog.read(self.job, speedlog.EVENTS) if kind is None or r.get("kind") == kind]


# ── kinds ───────────────────────────────────────────────────────────────────────────────────────────────────────────
class KindTest(Base):
    def test_pick_is_named_and_keeps_an_outer_kind(self):
        E = FakeEngine(answer=picks_answer)
        vids = pool(4, 6)
        yt._pick_literal(E, "T", [beat(0, "harbour")], vids, 4.0, CFG, {})
        with E.claude_step("wide"):
            yt._pick_literal(E, "T", [beat(1, "tower")], vids, 4.0, CFG, {})
        needs = [{"w": 0, "t": 0.0, "dur": 30.0, "text": "The harbour in 1979.", "need": "harbour", "q": "harbour"}]
        yt._pick(E, "T", needs, vids, 4.0, CFG)
        self.assertEqual([c["kind"] for c in E.calls], ["pick", "wide", "pick"])

    def test_every_footage_call_names_its_kind(self):
        E = FakeEngine(answer=lambda rec: [])
        vids = pool(3, 4)
        yt.namesakes(E, "T", "The harbour.", [dict(v, summary="s") for v in vids])
        os.environ["YT_PICK_VERIFY"] = "1"
        got = [(beat(0, "harbour"), vids[0]["id"], 0.0, 4.5, "none", "In 1979")]
        yt.verify_literal(E, "T", got, vids)
        long_ = [dict(v, duration=900.0) for v in vids]
        with mock.patch.object(yt, "transcript", return_value=[(20.0 * k, "the harbour") for k in range(20)]):
            yt.plan_focus(E, "T", [beat(0, "harbour")], long_, self.tmp)
        E.STYLE_INFO = {"s": {"look": {"youtube": {"literal": False}}}}
        yt.plan_needs(E, "The harbour grew. " * 40, self.job, "T", True, 140, "s")
        self.assertEqual([c["kind"] for c in E.calls], ["namesakes", "pick.verify", "focus", "plan_beats.needs"])

    def test_picks_pass_names_its_workers(self):
        E = NoChannel(answer=picks_answer)
        vids = pool(4, 6)
        asks = [([beat(k, TOPICS[k])], vids) for k in range(4)]
        pick = lambda b, v, cat=None: yt._pick_literal(E, "T", b, v, 4.0, CFG, {})
        yt.picks_pass(E, asks, pick, "topup", True, CFG)
        self.assertEqual({c["kind"] for c in E.calls}, {"topup"})
        self.assertEqual(len(E.calls), 4)

    def test_without_claude_step_nothing_breaks(self):
        class Bare:
            STYLE_INFO, WPM = {}, 140
            calls = []

            def log(self, msg):
                pass

            def _json_items(self, prompt, max_tokens=0):
                self.calls.append(prompt)
                return picks_answer({"prompt": prompt})
        B = Bare()
        out = yt._pick_literal(B, "T", [beat(0, "harbour")], pool(3, 4), 4.0, CFG, {})
        self.assertEqual(len(out), 1)
        self.assertEqual(len(B.calls), 1)


# ── the system prompt: an exact, byte-identical prefix ──────────────────────────────────────────────────────────────
class SystemPromptTest(Base):
    def two_batches(self, eng):
        vids = pool(30, 20)
        yt._pick_literal(eng, "Dubai", [beat(0, "harbour"), beat(1, "tower")], vids[:12], 4.0, CFG, {})
        yt._pick_literal(eng, "Dubai", [beat(7, "oil"), beat(8, "bank")], vids[10:], 4.0, CFG, {})

    def test_pick_literal_system_plus_message_is_the_old_prompt(self):
        E, N = FakeEngine(answer=picks_answer), NoChannel(answer=picks_answer)
        self.two_batches(E)
        self.two_batches(N)
        self.assertEqual(len(E.calls), 2)
        for e, n in zip(E.calls, N.calls):
            self.assertTrue(e["system"])
            self.assertEqual(n["system"], "")
            self.assertEqual(e["system"] + e["prompt"], n["prompt"])          # nothing lost, nothing reordered
            self.assertTrue(e["prompt"].startswith("BEATS:\n"))
        self.assertEqual(E.calls[0]["system"], E.calls[1]["system"])          # byte-identical across batches
        self.assertIn("EDITING TASTE FOR THIS FILM", E.calls[0]["system"])
        self.assertIn("EXTRA INSTRUCTIONS FROM THE CREATOR", E.calls[0]["system"])
        self.assertNotIn("B0 (", E.calls[0]["system"])

    def test_levers_off_send_the_old_prompt(self):
        N = NoChannel(answer=picks_answer)
        self.two_batches(N)
        for env in ({"FRONTIER_TOKEN_DIET": "0"}, {"FRONTIER_TOKEN_FOOTAGE_SYSTEM": "0"}):
            with mock.patch.dict(os.environ, env):
                E = FakeEngine(answer=picks_answer)
                self.two_batches(E)
                self.assertEqual([c["prompt"] for c in E.calls], [c["prompt"] for c in N.calls])
                self.assertEqual({c["system"] for c in E.calls}, {""})

    def test_window_pick_split(self):
        E, N = FakeEngine(answer=lambda r: []), NoChannel(answer=lambda r: [])
        vids = pool(6, 8)
        for eng in (E, N):
            for w0 in (0, 4):
                needs = [{"w": w, "t": 30.0 * w, "dur": 30.0, "text": f"The harbour, window {w}.", "need": "harbour",
                          "q": "harbour 1979"} for w in range(w0, w0 + 4)]
                yt._pick(eng, "Dubai", needs, vids, 4.0, CFG)
        self.assertEqual(E.calls[0]["system"], E.calls[1]["system"])
        for e, n in zip(E.calls, N.calls):
            self.assertEqual(e["system"] + e["prompt"], n["prompt"])
            self.assertTrue(e["prompt"].startswith("WINDOWS:\n"))

    def test_a_title_holding_a_marker_sends_the_whole_prompt(self):
        E = FakeEngine(answer=picks_answer)
        yt._pick_literal(E, "BEATS:\n[INSERT BEATS HERE] [INSERT EXTRA HERE]", [beat(0, "harbour")], pool(3, 4), 4.0,
                         CFG, {})
        self.assertEqual(E.calls[0]["system"], "")

    def script(self, n=40):
        return " ".join(f"In {1950 + k} the {TOPICS[k % len(TOPICS)]} of Dubai grew a little more again." for k in range(n))

    @staticmethod
    def beats_answer(rec):
        return [{"b": int(b), "mode": "literal", "subject": f"s{b}", "need": "n", "queries": [f"q{b}"]}
                for b in re.findall(r"^B(\d+) \(", rec["prompt"], re.M)]

    def test_plan_beats_system_is_identical_and_an_exact_prefix(self):
        E, N = FakeEngine(answer=self.beats_answer), NoChannel(answer=self.beats_answer)
        s = self.script(40)
        a = yt.plan_beats(E, s, "Dubai", {"second_search": True}, 140)
        b = yt.plan_beats(N, s, "Dubai", {"second_search": True}, 140)
        self.assertEqual(a, b)                                                 # the same needs
        self.assertEqual(len(E.calls), 2)
        self.assertEqual({c["kind"] for c in E.calls}, {"plan_beats"})
        self.assertEqual(E.calls[0]["system"], E.calls[1]["system"])
        self.assertIn(s[:1500], E.calls[0]["system"])
        key = lambda c: re.findall(r"^B(\d+) \(", c["prompt"], re.M)
        old = {tuple(key(c)): c["prompt"] for c in N.calls}
        for c in E.calls:
            self.assertEqual(c["system"] + c["prompt"], old[tuple(key(c))])


# ── plan_beats: only the missing beats asked again ──────────────────────────────────────────────────────────────────
class BeatsMissingTest(Base):
    def run_beats(self):
        asked = []

        def answer(rec):
            bs = [int(b) for b in re.findall(r"^B(\d+) \(", rec["prompt"], re.M)]
            asked.append(bs)
            if len(asked) == 1:                                                # cut off after ten beats
                bs = bs[:10]
            return [{"b": b, "mode": "literal", "subject": f"s{b}-{len(asked)}", "need": "n", "queries": [f"q{b}"]}
                    for b in bs]
        E = FakeEngine(answer=answer)
        s = " ".join(f"In {1950 + k} the harbour of Dubai grew a little more again." for k in range(26))
        return yt.plan_beats(E, s, "Dubai", {"second_search": True}, 140), asked

    def test_second_ask_is_only_the_missing_beats(self):
        needs, asked = self.run_beats()
        self.assertEqual(len(asked), 2)
        self.assertEqual(asked[1], list(range(10, 26)))
        self.assertEqual([x["subject"] for x in needs[:10]], [f"s{b}-1" for b in range(10)])   # the first answer kept
        self.assertEqual([x["subject"] for x in needs[10:]], [f"s{b}-2" for b in range(10, 26)])
        self.assertTrue(self.events("beats_missing"))

    def test_off_asks_the_whole_batch_again(self):
        os.environ["FRONTIER_TOKEN_BEATS_MISSING"] = "0"
        needs, asked = self.run_beats()
        self.assertEqual(asked[1], list(range(26)))
        self.assertEqual([x["subject"] for x in needs], [f"s{b}-2" for b in range(26)])        # as before


# ── the film catalogue of a wide / top-up pass ──────────────────────────────────────────────────────────────────────
class CatalogTest(Base):
    def asks(self, n=4):
        vids = pool(30, 20)
        return [([beat(3 * k + j, TOPICS[(k + j) % 4]) for j in range(3)], vids) for k in range(n)]

    def run_pass(self, eng, asks, kind="wide"):
        notes = {}
        pick = lambda b, v, cat=None: yt._pick_literal(eng, "Dubai", b, v, 4.0, CFG, notes,
                                                       **({"catalog": cat} if cat is not None else {}))
        return yt.picks_pass(eng, asks, pick, kind, True, CFG)

    def test_one_catalogue_every_candidate_same_moments(self):
        asks = self.asks()
        E, N = FakeEngine(answer=picks_answer), NoChannel(answer=picks_answer)
        got_e = self.run_pass(E, asks)
        got_n = self.run_pass(N, asks)
        self.assertEqual(len(E.calls), len(asks))
        self.assertEqual({c["kind"] for c in E.calls}, {"wide"})
        systems = {c["system"] for c in E.calls}
        self.assertEqual(len(systems), 1)                                      # ONE byte-identical catalogue
        system = systems.pop()
        self.assertIn(yt.CATALOG_HEAD, system)
        cat = yt.literal_catalog(asks, CFG)
        self.assertTrue(system.endswith(cat["text"]))
        for c in E.calls:                                                      # each call: exactly its old candidates
            bs = [int(b) for b in re.findall(r"^B(\d+) \(", c["prompt"], re.M)]
            batch = next(b for b, _v in asks if [x["w"] for x in b] == bs)
            want = {cat["sid"][(v["id"], s["i"])] for v, ss in yt._literal_cands(batch, asks[0][1]) for s in ss}
            listed = set(re.findall(r"\bV\d+\.\d+\b", c["prompt"].split(yt.CATALOG_ASK.strip(), 1)[1]))
            self.assertEqual(listed, want)
            self.assertNotIn(" | ", c["prompt"])                               # no shot lines in the message
        # the editor took "the first listed shot" in both: the very same moments come out
        key = lambda got: sorted((p[0]["w"], p[1], p[2], p[3]) for p in got)
        self.assertEqual(key(got_e), key(got_n))
        self.assertEqual(len(got_e), sum(len(b) for b, _v in asks))
        self.assertTrue(self.events("film_catalog"))

    def test_first_call_warms_the_cache(self):
        asks = self.asks(5)
        E = FakeEngine(answer=lambda rec: (_REAL_SLEEP(0.05), picks_answer(rec))[1])
        self.run_pass(E, asks)
        first = min(E.calls, key=lambda c: c["t0"])
        others = [c for c in E.calls if c is not first]
        self.assertTrue(all(c["t0"] >= first["t1"] for c in others))

    def test_an_id_outside_the_call_is_refused(self):
        asks = self.asks(3)
        cat = yt.literal_catalog(asks, CFG)
        mine = {cat["sid"][(v["id"], s["i"])] for v, ss in yt._literal_cands(asks[0][0], asks[0][1]) for s in ss}
        foreign = next(s for s in cat["sid"].values() if s not in mine)
        E = FakeEngine(answer=lambda rec: [{"b": asks[0][0][0]["w"], "shots": [{"id": foreign, "match": "literal"}]}])
        self.assertEqual(yt._pick_literal(E, "Dubai", asks[0][0], asks[0][1], 4.0, CFG, {}, catalog=cat), [])

    def test_used_only_when_it_pays_and_never_without_the_channel(self):
        vids = pool(40, 20)
        disjoint = [([beat(0, "harbour")], vids[:20]), ([beat(1, "tower")], vids[20:])]
        self.assertFalse(yt.catalog_pays(yt.literal_catalog(disjoint, CFG), 2))
        E = FakeEngine(answer=picks_answer)
        self.run_pass(E, disjoint)
        self.assertTrue(all(yt.CATALOG_HEAD not in c["system"] for c in E.calls))
        self.assertTrue(all(" | " in c["prompt"] for c in E.calls))           # each lists its own shots
        self.assertFalse(yt.catalog_pays(yt.literal_catalog(self.asks(1), CFG), 1))
        N = NoChannel(answer=picks_answer)
        self.run_pass(N, self.asks())
        self.assertTrue(all(c["system"] == "" and " | " in c["prompt"] for c in N.calls))
        os.environ["FRONTIER_TOKEN_FOOTAGE_CATALOG"] = "0"
        E2 = FakeEngine(answer=picks_answer)
        self.run_pass(E2, self.asks())
        self.assertTrue(all(yt.CATALOG_HEAD not in c["system"] for c in E2.calls))

    def test_catalogue_lines_are_the_old_lines(self):
        asks = self.asks(2)
        N = NoChannel(answer=lambda r: [])
        self.run_pass(N, asks)
        cat = yt.literal_catalog(asks, CFG)
        shot_ = re.compile(r"^V\d+\.\d+ \| ")
        old_lines = {ln.split(" | ", 1)[1] for c in N.calls for ln in c["prompt"].splitlines() if shot_.match(ln)}
        cat_lines = {ln.split(" | ", 1)[1] for ln in cat["text"].splitlines() if shot_.match(ln)}
        self.assertTrue(old_lines)
        self.assertEqual(cat_lines, old_lines)                                 # every shot, worded as before


# ── top-up skipped when nothing could download ──────────────────────────────────────────────────────────────────────
class TopupSkipTest(Base):
    def run_topup(self, info):
        needs = [beat(w, "harbour") for w in range(3)]
        rows = [{"path": str(self.job / "youtube" / "yt_000_0.mp4"), "w": 0, "t": 0, "order": 0, "dur": 2.5,
                 "video": "vid00000000", "start": 0.0, "end": 4.5}]
        picked = []

        def pick(b, v, cat=None):
            picked.append([x["w"] for x in b])
            return []
        E = NoChannel()
        with mock.patch.object(yt, "want_seconds", return_value=60.0), \
                mock.patch.object(yt, "access_hint", return_value="YouTube blocked 3 download(s)"):
            out = yt.topup(E, self.job, list(rows), needs, info, [], {}, pick, lambda jobs: None, {}, True,
                           archive=lambda xs: [])
        return out, picked, E

    def test_refused_and_nothing_from_the_archive_skips(self):
        info = {"vid00000000": video("vid00000000", "Dubai harbour 1979", "harbour", 10)}
        out, picked, E = self.run_topup(info)
        self.assertEqual(picked, [])
        self.assertTrue(any("top-up skipped" in m for m in E.logs))
        self.assertTrue(self.events("topup_skipped"))
        self.assertEqual(len(out), 1)

    def test_an_archive_film_or_the_switch_still_asks(self):
        info = {"vid00000000": video("vid00000000", "Dubai harbour 1979", "harbour", 10),
                "ia:harbour1960": dict(video("ia:harbour1960", "Harbour film", "harbour", 10), channel="Internet Archive")}
        _out, picked, _E = self.run_topup(info)
        self.assertTrue(picked)
        os.environ["FRONTIER_TOKEN_TOPUP_SKIP"] = "0"
        _out, picked, _E = self.run_topup({"vid00000000": video("vid00000000", "Dubai harbour", "harbour", 10)})
        self.assertTrue(picked)


# ── footjudge: rules as Claude's system prompt, the verdict cache ───────────────────────────────────────────────────
def judge_vision(rec):
    labs = re.findall(r"^(C\d+) — ", rec["prompt"], re.M)
    return json.dumps([{"id": lab, "verdict": "keep", "match": "literal", "problem": "none", "where": "",
                        "reason": f"fits {lab}"} for lab in labs])


class FootjudgeTest(Base):
    def setUp(self):
        super().setUp()
        self.sheet = mock.patch.object(footjudge, "sheet", side_effect=lambda rows, dest, captions=False: dest)
        self.sheet.start()

    def tearDown(self):
        self.sheet.stop()
        super().tearDown()

    def items(self, job, n=4, words="In 1979 the harbour changed.", story=""):
        ydir = job / "youtube"
        ydir.mkdir(parents=True, exist_ok=True)
        out = []
        for k in range(n):
            p = ydir / f"yt_{k:03d}_0.mp4"
            if not p.exists():
                p.write_bytes(b"clip-%d" % k)
            out.append({"id": p.name, "path": str(p), "dur": 4.0, "_frames": ["f"], "words": f"{words} {k}",
                        "line": "In 1979 the", "src": '"Dubai 1979" by AP Archive', "note": f"harbour scene {k}",
                        "subject": "Dubai harbour 1979", "mode": "literal", "context": "",
                        "row": {"video": f"vid{k:08d}", "start": 6.0 * k, "end": 6.0 * k + 4.5},
                        **({"story_words": f"{story} {k}"} if story else {})})
        return out

    def test_claude_gets_the_rules_as_its_system_prompt(self):
        E, N = FakeEngine(vision=judge_vision), NoChannel(vision=judge_vision)
        os.environ["FRONTIER_TOKEN_VERDICT_CACHE"] = "0"
        for eng in (E, N):
            footjudge._judge_pass(eng, self.items(self.job), "Dubai", self.job / "footjudge", "sheet", 2)
        self.assertEqual(len(E.calls), 2)
        self.assertEqual({c["kind"] for c in E.calls}, {"footjudge.first"})
        self.assertEqual(E.calls[0]["system"], E.calls[1]["system"])
        self.assertIn("Decide for EVERY shot", E.calls[0]["system"])
        old = {c["prompt"] for c in N.calls}
        for c in E.calls:
            self.assertIn(c["system"] + c["prompt"], old)                     # exactly a prompt sent before
            self.assertTrue(c["prompt"].startswith("C1 — "))

    def test_gemini_gets_the_whole_prompt(self):
        os.environ.update(GEMINI_API_KEY="k", FRONTIER_TOKEN_VERDICT_CACHE="0")
        sent = []
        E = FakeEngine(vision=judge_vision)
        with mock.patch.object(footjudge, "_gemini",
                               side_effect=lambda p, im, relay=False, schema=None: sent.append(p) or judge_vision(
                                   {"prompt": p})):
            res = footjudge._judge_pass(E, self.items(self.job, 2), "Dubai", self.job / "footjudge", "sheet", 6)
        self.assertEqual(E.calls, [])
        self.assertTrue(sent[0].startswith("You are the picture editor"))
        self.assertEqual({v["eyes"] for v in res.values()}, {"gemini"})

    def test_second_look_and_candidates_are_named(self):
        os.environ["FRONTIER_TOKEN_VERDICT_CACHE"] = "0"

        def first_rejects(rec):
            v = "keep" if rec["kind"] == "footjudge.second" else "replace"
            return json.dumps([{"id": lab, "verdict": v, "problem": "logo", "where": "tr", "reason": "a bug"}
                               for lab in re.findall(r"^(C\d+) — ", rec["prompt"], re.M)])
        E = FakeEngine(vision=first_rejects)
        os.environ["FOOTJUDGE_SECOND"] = "claude"
        footjudge.judge(E, self.items(self.job, 2), "Dubai", self.job / "footjudge")
        footjudge.judge(E, self.items(self.job, 1), "Dubai", self.job / "footjudge", tag="cand", second=False)
        self.assertEqual([c["kind"] for c in E.calls], ["footjudge.first", "footjudge.second", "footjudge.cand"])
        self.assertTrue(E.calls[1]["system"].startswith("SECOND LOOK."))

    def test_rerun_is_not_asked_again(self):
        E = FakeEngine(vision=judge_vision)
        out = self.job / "footjudge"
        a = footjudge._judge_pass(E, self.items(self.job), "Dubai", out, "sheet", 6)
        self.assertEqual(len(E.calls), 1)
        self.assertTrue((out / footjudge.VERDICT_FILE).exists())
        b = footjudge._judge_pass(E, self.items(self.job), "Dubai", out, "sheet", 6)
        self.assertEqual(len(E.calls), 1)                                      # nothing asked
        self.assertEqual({k: v["verdict"] for k, v in a.items()}, {k: v["verdict"] for k, v in b.items()})
        self.assertTrue(all(v.get("cached") for v in b.values()))
        self.assertTrue(self.events("footjudge_cached"))
        # other words for one clip, or another cut of it: only that clip is asked
        its = self.items(self.job)
        its[1]["words"] = "Something else entirely."
        Path(its[2]["path"]).write_bytes(b"a different cut, longer")
        footjudge._judge_pass(E, its, "Dubai", out, "sheet", 6)
        self.assertEqual(len(E.calls), 2)
        self.assertEqual(len(re.findall(r"^C\d+ — ", E.calls[1]["prompt"], re.M)), 2)
        # the switch off: everything asked again
        os.environ["FRONTIER_TOKEN_VERDICT_CACHE"] = "0"
        footjudge._judge_pass(E, self.items(self.job), "Dubai", out, "sheet", 6)
        self.assertEqual(len(E.calls), 3)

    def test_language_version_reads_the_story_sources_verdicts(self):
        src, pl = self.tmp / "story-cz", self.tmp / "story-pl"
        E = FakeEngine(vision=judge_vision)
        footjudge._judge_pass(E, self.items(src, words="V roce 1979 se přístav změnil."), "Dubaj", src / "footjudge",
                              "sheet", 6)
        self.assertEqual(len(E.calls), 1)
        (pl / "youtube").mkdir(parents=True)
        (pl / "youtube" / "story.json").write_text(json.dumps({"source": str(src)}), encoding="utf-8")
        # the same moments (cloned clips), the Polish sentence, the Czech source's words through the F5 map
        for k in range(4):
            shutil.copy2(src / "youtube" / f"yt_{k:03d}_0.mp4", pl / "youtube" / f"yt_{k:03d}_0.mp4")
        its = self.items(pl, words="W 1979 roku port się zmienił.", story="V roce 1979 se přístav změnil.")
        res = footjudge._judge_pass(E, its, "Dubaj PL", pl / "footjudge", "sheet", 6)
        self.assertEqual(len(E.calls), 1)                                      # not asked again
        self.assertEqual({v["verdict"] for v in res.values()}, {"keep"})
        # without the story's words it is another question
        its2 = self.items(self.tmp / "story-de", words="Im Jahr 1979 veränderte sich der Hafen.")
        footjudge._judge_pass(E, its2, "Dubai DE", self.tmp / "story-de" / "footjudge", "sheet", 6)
        self.assertEqual(len(E.calls), 2)

    def test_second_look_is_cached_with_its_flag(self):
        def first_rejects(rec):
            v = "keep" if rec["kind"] == "footjudge.second" else "replace"
            return json.dumps([{"id": lab, "verdict": v, "problem": "logo", "where": "tr", "reason": "a bug"}
                               for lab in re.findall(r"^(C\d+) — ", rec["prompt"], re.M)])
        E = FakeEngine(vision=first_rejects)
        os.environ["FOOTJUDGE_SECOND"] = "claude"
        a = footjudge.judge(E, self.items(self.job, 2), "Dubai", self.job / "footjudge")
        self.assertEqual(len(E.calls), 2)
        b = footjudge.judge(E, self.items(self.job, 2), "Dubai", self.job / "footjudge")
        self.assertEqual(len(E.calls), 2)                                      # both looks from the cache
        self.assertEqual({k: v["verdict"] for k, v in a.items()}, {k: v["verdict"] for k, v in b.items()})
        self.assertEqual({v["verdict"] for v in b.values()}, {"keep"})

    def test_unjudged_and_rowless_items_are_never_cached(self):
        E = FakeEngine(vision=lambda rec: "not json")
        its = self.items(self.job, 2)
        footjudge._judge_pass(E, its, "Dubai", self.job / "footjudge", "sheet", 6)
        self.assertFalse((self.job / "footjudge" / footjudge.VERDICT_FILE).exists())
        self.assertEqual(footjudge.verdict_keys({"id": "x", "path": its[0]["path"]}, "first"), [])

    def test_story_open_gives_beats_the_source_words(self):
        # (the F5 fixture of the speed tests: a Czech source job, its Polish version)
        from tests import test_speed_footage as sf
        a, b = sf._scripts(seed=5, paras=14)
        root = self.tmp / "root"
        src, new = root / "chan-cz" / "_work" / "story-cz", root / "chan-pl" / "_work" / "story-pl"
        for j in (src, new):
            (j / "youtube" / "catalog").mkdir(parents=True)
        (src / "script.txt").write_text(a, encoding="utf-8")
        (src / "title.txt").write_text("Story CZ\n", encoding="utf-8")
        src_needs = sf._needs(a, "CZ")
        (src / "youtube" / "needs.json").write_text(json.dumps(src_needs), encoding="utf-8")
        (src / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
        yt.story_note(src, "Story CZ", True)
        needs = sf._needs(b, "PL")
        yt.story_open(NoChannel(), new, "Story PL", b, needs, "", True)
        marked = [x for x in needs if x.get("_story_text")]
        self.assertGreater(len(marked), 0.8 * len(needs))
        texts = {x["text"] for x in src_needs}
        self.assertTrue(all(x["_story_text"] in texts or " " in x["_story_text"] for x in marked))
        self.assertTrue(any(x["_story_text"] in texts for x in marked))
        yt._STORY.clear()
        os.environ["FRONTIER_TOKEN_VERDICT_CACHE"] = "0"
        needs2 = sf._needs(b, "PL")
        yt.story_open(NoChannel(), new, "Story PL", b, needs2, "", True)
        self.assertFalse(any(x.get("_story_text") for x in needs2))


# ── the defaults: every lever here is lossless, on; FRONTIER_TOKEN_DIET=0 turns them all off ────────────────────────
class DefaultsTest(Base):
    def test_defaults_on_master_off(self):
        for name in ("FOOTAGE_SYSTEM", "FOOTAGE_CATALOG", "TOPUP_SKIP", "BEATS_MISSING", "VERDICT_CACHE"):
            self.assertTrue(yt._tok(name), name)
        self.assertTrue(footjudge._vc_on())
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        for name in ("FOOTAGE_SYSTEM", "FOOTAGE_CATALOG", "TOPUP_SKIP", "BEATS_MISSING", "VERDICT_CACHE"):
            self.assertFalse(yt._tok(name), name)
        self.assertFalse(footjudge._vc_on())
        self.assertFalse(yt._has_system(FakeEngine()))

    def test_kinds_have_a_row_in_cores_call_policy(self):
        # the kinds named here must reach core's CALL_POLICY (exact row, or the family before the first "."): a kind it
        # does not know keeps today's settings (thinking on). Read from make_video.py's source, nothing imported.
        import ast
        src = (HERE / "make_video.py").read_text(encoding="utf-8")
        keys = {}
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
                for t in node.targets:
                    if isinstance(t, ast.Name) and t.id in ("CALL_POLICY", "_POLICY_FAMILY"):
                        keys[t.id] = {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
        if len(keys) < 2:
            self.skipTest("make_video.py has no CALL_POLICY (an engine before the token diet's phase 1)")
        for kind in ("plan_beats.needs", "plan_beats", "focus", "namesakes", "pick", "wide", "topup", "pick.repick",
                     "pick.verify", "footjudge.first", "footjudge.second", "footjudge.cand"):
            self.assertTrue(kind in keys["CALL_POLICY"] or kind.split(".", 1)[0] in keys["_POLICY_FAMILY"], kind)
        self.assertIn("focus", keys["CALL_POLICY"])                            # (V5.4: Haiku default-on there)


# ══ step 2 — the LOSSY levers: OFF by default, each tested both ways ═════════════════════════════════════════════════
class ABDefaultsTest(Base):
    def test_every_ab_lever_is_off_by_default_and_the_master_wins(self):
        for name in AB_LEVERS:
            self.assertEqual(yt._ab(name), "", name)
        for name in AB_JUDGE:
            self.assertEqual(footjudge._ab(name), "", name)
        for name in AB_LEVERS + AB_JUDGE:
            os.environ["FRONTIER_TOKEN_AB_" + name] = "1"
        self.assertTrue(all(yt._ab(n) == "1" for n in AB_LEVERS))
        self.assertTrue(all(footjudge._ab(n) == "1" for n in AB_JUDGE))
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertTrue(all(yt._ab(n) == "" for n in AB_LEVERS))
        self.assertTrue(all(footjudge._ab(n) == "" for n in AB_JUDGE))
        os.environ["FRONTIER_TOKEN_DIET"] = "1"
        for v in ("0", "off", "no", "false", ""):
            os.environ["FRONTIER_TOKEN_AB_WIDE_SHOTS"] = v
            self.assertEqual(yt._ab("WIDE_SHOTS"), "")

    def test_off_prompts_are_byte_identical_to_step_one(self):
        # the levers off: every prompt as the step-1 code sent it (the same text the engine got before step 2)
        vids = pool(12, 18)
        for v in vids:
            for s in v["usable"]:
                s["text"] = "large"
        asks = [([beat(3 * k + j, TOPICS[(k + j) % 4]) for j in range(3)], vids) for k in range(3)]
        E = FakeEngine(answer=picks_answer)
        pick = lambda b, v, cat=None: yt._pick_literal(E, "Dubai", b, v, 4.0, CFG, {},
                                                       **({"catalog": cat} if cat is not None else {}))
        yt.picks_pass(E, asks, pick, "wide", True, CFG)
        sysp = {c["system"] for c in E.calls}.pop()
        self.assertIn(yt.CATALOG_HEAD, sysp)
        self.assertIn(" | 4.5s | news, on-screen text | ", sysp)
        N = NoChannel(answer=picks_answer)
        yt._pick_literal(N, "Dubai", asks[0][0], vids, 4.0, CFG, {})
        self.assertIn(yt.SHOTS_HEAD, N.calls[0]["prompt"])
        self.assertEqual(max(len(re.findall(r"^V%d\.\d+ \| " % k, N.calls[0]["prompt"], re.M)) for k in range(1, 13)),
                         yt.LITERAL_SHOTS)


# ── compact shot lines ───────────────────────────────────────────────────────────────────────────────────────────────
class CompactShotsTest(Base):
    def vids(self):
        vids = pool(10, 18)
        for v in vids:
            v["usable"][2]["text"] = "small"
        return vids

    def run_literal(self, eng, vids):
        got = []
        for k in range(3):
            got += yt._pick_literal(eng, "Dubai", [beat(2 * k, TOPICS[k]), beat(2 * k + 1, TOPICS[k + 3])], vids, 4.0,
                                    CFG, {})
        return sorted((p[0]["w"], p[1], p[2], p[3]) for p in got)

    def test_the_line(self):
        s = shot(12, 3.0, "Dubai harbour 1979 dredgers", text="large text")
        self.assertEqual(yt._literal_line("V3.12", s, False), "V3.12 | 4.5s | news, on-screen text | Dubai harbour 1979 dredgers")
        os.environ["FRONTIER_TOKEN_AB_COMPACT_SHOTS"] = "1"
        self.assertEqual(yt._literal_line("V3.12", s, False), "V3.12|4.5|news,T|Dubai harbour 1979 dredgers")
        self.assertEqual(yt._literal_line("V3.12", dict(s, text="none"), False), "V3.12|4.5|news|Dubai harbour 1979 dredgers")

    def test_ids_round_trip_to_the_same_moments(self):
        vids = self.vids()
        A = NoChannel(answer=picks_answer)
        before = self.run_literal(A, vids)
        os.environ["FRONTIER_TOKEN_AB_COMPACT_SHOTS"] = "1"
        B = NoChannel(answer=picks_answer)
        after = self.run_literal(B, vids)
        self.assertTrue(before)
        self.assertEqual(after, before)                                        # the same shots, the same moments
        for a, b in zip(A.calls, B.calls):
            self.assertIn(yt.SHOTS_HEAD_COMPACT, b["prompt"])
            self.assertNotIn(yt.SHOTS_HEAD, b["prompt"])
            old_ids = re.findall(r"^(V\d+\.\d+) \| ", a["prompt"], re.M)
            new_ids = re.findall(r"^(V\d+\.\d+)\|", b["prompt"], re.M)
            self.assertEqual(new_ids, old_ids)                                 # every id, in the same order
            self.assertNotIn(" | ", b["prompt"].split(yt.SHOTS_HEAD_COMPACT, 1)[1])
            self.assertIn(",T|", b["prompt"])
            self.assertLess(len(b["prompt"]), len(a["prompt"]))
        # each id of a compact line maps back to the shot that line describes
        vid_of = {f"V{k}": v for k, v in enumerate([v for v, _s in yt._literal_cands(
            [beat(0, TOPICS[0]), beat(1, TOPICS[3])], vids)], 1)}
        for m in re.finditer(r"^(V\d+)\.(\d+)\|([\d.]+)\|(\w+)(,T)?\|(.*)$", B.calls[0]["prompt"], re.M):
            s_ = next(s for s in vid_of[m.group(1)]["usable"] if s["i"] == int(m.group(2)))
            self.assertEqual(m.group(6), s_["shows"])
            self.assertEqual(bool(m.group(5)), s_["text"] == "small")

    def test_catalogue_and_window_lines_too(self):
        vids = self.vids()
        asks = [([beat(3 * k + j, TOPICS[(k + j) % 4]) for j in range(3)], vids) for k in range(3)]

        def run(eng):
            pick = lambda b, v, cat=None: yt._pick_literal(eng, "Dubai", b, v, 4.0, CFG, {},
                                                           **({"catalog": cat} if cat is not None else {}))
            return sorted((p[0]["w"], p[1], p[2]) for p in yt.picks_pass(eng, asks, pick, "wide", True, CFG))
        before = run(FakeEngine(answer=picks_answer))
        os.environ["FRONTIER_TOKEN_AB_COMPACT_SHOTS"] = "1"
        E = FakeEngine(answer=picks_answer)
        self.assertEqual(run(E), before)
        sysp = {c["system"] for c in E.calls}
        self.assertEqual(len(sysp), 1)
        sysp = sysp.pop()
        self.assertIn(yt.CATALOG_HEAD_COMPACT, sysp)
        self.assertNotIn(" | ", sysp.split(yt.CATALOG_HEAD_COMPACT, 1)[1])
        # the window path
        needs = [{"w": w, "t": 30.0 * w, "dur": 30.0, "text": f"The harbour, window {w}.", "need": "harbour",
                  "q": "harbour 1979"} for w in range(4)]
        ans = lambda rec: [{"w": 1, "shots": [{"id": i, "line": "The harbour"} for i in
                                              re.findall(r"^(V\d+\.\d+)(?:\||\s\|)", rec["prompt"], re.M)[:3]]}]
        os.environ["FRONTIER_TOKEN_AB_COMPACT_SHOTS"] = "0"
        a = yt._pick(NoChannel(answer=ans), "Dubai", needs, vids[:3], 4.0, CFG)
        os.environ["FRONTIER_TOKEN_AB_COMPACT_SHOTS"] = "1"
        W = NoChannel(answer=ans)
        b = yt._pick(W, "Dubai", needs, vids[:3], 4.0, CFG)
        self.assertEqual([p[1:4] for p in b], [p[1:4] for p in a])
        self.assertEqual(len(b), 3)
        self.assertIn(yt.SHOTS_HEAD_COMPACT, W.calls[0]["prompt"])
        self.assertRegex(W.calls[0]["prompt"], r"(?m)^V1\.\d+\|4\.5\|news\|")


# ── wide / top-up caps ───────────────────────────────────────────────────────────────────────────────────────────────
class WideCapsTest(Base):
    @staticmethod
    def own_pool(n_beats=10, extra=20):
        """Each beat i has one video that speaks only of its own word (best for it), plus generic videos."""
        words = [f"topic{chr(97 + i)}word" for i in range(n_beats)]
        vids = [{"id": f"own{i:08d}", "title": f"film {i}", "channel": "AP",
                 "usable": [shot(j, 6 * j, f"{words[i]} scene {j}") for j in range(18)]} for i in range(n_beats)]
        vids += [{"id": f"gen{k:08d}", "title": f"gen {k}", "channel": "AP",
                  "usable": [shot(j, 6 * j, f"crowd street {words[k % n_beats]} scene {j}") for j in range(18)]}
                 for k in range(extra)]
        beats = [dict(beat(i, "harbour"), text=f"The {words[i]} in 1979.", subject=f"{words[i]} 1979", qs=[words[i]],
                      q=words[i], need=words[i]) for i in range(n_beats)]
        return beats, vids

    def test_per_beat_videos_keeps_every_beats_best(self):
        beats, vids = self.own_pool(10, 20)
        idx = yt.per_beat_videos(beats, list(range(len(vids))), lambda i: [s["shows"] for s in vids[i]["usable"]])
        got = [vids[i]["id"] for i in idx]
        self.assertLessEqual(len(got), 12)
        self.assertEqual(len(got), 12)
        self.assertEqual(got[:10], [f"own{i:08d}" for i in range(10)])        # round 1: every beat's best first
        self.assertEqual(len(set(got)), len(got))
        # own videos (found for the beat) come first for that beat, whatever the words say
        idx2 = yt.per_beat_videos(beats[:2], [v["id"] for v in vids],
                                  lambda v: [s["shows"] for s in next(x for x in vids if x["id"] == v)["usable"]],
                                  own_of=lambda x: ["gen00000019"] if x["w"] == 0 else [], per=4, cap=12)
        self.assertEqual(idx2[:2], ["gen00000019", "own00000001"])            # round 1: each beat's first
        self.assertEqual(len(idx2), len(set(idx2)))
        self.assertLessEqual(len(idx2), 8)                                     # 2 beats x 4, a shared one once
        self.assertIn("own00000000", idx2)

    def test_topup_asks_capped_only_with_the_lever(self):
        beats, vids = self.own_pool(10, 30)
        info = {v["id"]: v for v in vids}
        for i, b in enumerate(beats):
            b["videos"] = [f"own{i:08d}"]
        rows = []
        before = yt.topup_asks(beats, info, rows, {}, 200.0, lit=True)
        self.assertTrue(before)
        self.assertTrue(any(len(vs) > 12 for _b, vs in before))
        os.environ["FRONTIER_TOKEN_AB_WIDE_VIDEOS"] = "1"
        after = yt.topup_asks(beats, info, rows, {}, 200.0, lit=True)
        self.assertEqual([[x["w"] for x in b] for b, _v in after], [[x["w"] for x in b] for b, _v in before])
        for b, vs in after:
            self.assertLessEqual(len(vs), 12)
            ids = {v["id"] for v in vs}
            self.assertTrue(all(f"own{x['w']:08d}" in ids for x in b))      # each beat keeps its own video
        # the window path (not literal) is never touched
        windows_on = yt.topup_asks(beats, info, rows, {}, 200.0, lit=False)
        os.environ.pop("FRONTIER_TOKEN_AB_WIDE_VIDEOS")
        self.assertEqual(windows_on, yt.topup_asks(beats, info, rows, {}, 200.0, lit=False))

    def test_wide_shots_only_in_a_wide_or_topup_pass(self):
        vids = pool(6, 20)
        b = [beat(0, "harbour")]
        n = lambda: max(len(s) for _v, s in yt._literal_cands(b, vids))
        self.assertEqual(n(), 16)
        with yt._in_pass("wide"):
            self.assertEqual(n(), 16)                                          # lever off: as before
        os.environ["FRONTIER_TOKEN_AB_WIDE_SHOTS"] = "1"
        self.assertEqual(n(), 16)                                              # a first pick: never cut
        for kind in ("wide", "topup"):
            with yt._in_pass(kind):
                self.assertEqual(n(), 10)
        with yt._in_pass("pick"):
            self.assertEqual(n(), 16)
        self.assertEqual(getattr(yt._PASS, "kind", ""), "")

    def test_every_call_of_a_pass_reads_ten_shots_a_video(self):
        vids = pool(30, 20)
        asks = [([beat(3 * k + j, TOPICS[(k + j) % 4]) for j in range(3)], vids) for k in range(4)]

        def per_call(eng):
            """[the most shots one call names of one video] for every call of a top-up pass"""
            pick = lambda b, v, cat=None: yt._pick_literal(eng, "Dubai", b, v, 4.0, CFG, {},
                                                           **({"catalog": cat} if cat is not None else {}))
            got = yt.picks_pass(eng, asks, pick, "topup", True, CFG)
            self.assertEqual(len(got), sum(len(b) for b, _v in asks))
            out = []
            for c in eng.calls:
                if yt.CATALOG_ASK.strip() in c["prompt"]:                      # the catalogue: a row of ids a video
                    rows = c["prompt"].split(yt.CATALOG_ASK.strip(), 1)[1].strip().splitlines()
                    out.append(max(len(r.split(":", 1)[1].split()) for r in rows))
                    cat_ids = set(re.findall(r"^(V\d+\.\d+) \| ", c["system"], re.M))
                    self.assertTrue(set(re.findall(r"\bV\d+\.\d+\b", " ".join(rows))) <= cat_ids)
                else:
                    out.append(max(collections.Counter(re.findall(r"^(V\d+)\.\d+ \| ", c["prompt"], re.M)).values()))
            return out
        for make in (FakeEngine, NoChannel):
            os.environ["FRONTIER_TOKEN_AB_WIDE_SHOTS"] = "0"
            self.assertEqual(set(per_call(make(answer=picks_answer))), {16})
            os.environ["FRONTIER_TOKEN_AB_WIDE_SHOTS"] = "1"
            E = make(answer=picks_answer)
            self.assertEqual(set(per_call(E)), {10})
            if make is FakeEngine:
                self.assertIn(yt.CATALOG_HEAD, E.calls[0]["system"])           # (the catalogue was used)


# ── plan_beats: 2 to 3 searches ──────────────────────────────────────────────────────────────────────────────────────
class BeatQueriesTest(Base):
    @staticmethod
    def answer(rec):
        return [{"b": int(b), "mode": "literal", "subject": f"s{b}", "need": "n",
                 "queries": [f"q{b} one", f"q{b} two", f"q{b} three", f"q{b} four"]}
                for b in re.findall(r"^B(\d+) \(", rec["prompt"], re.M)]

    def script(self):
        return " ".join(f"In {1950 + k} the {TOPICS[k % len(TOPICS)]} of Dubai grew a little more again." for k in range(40))

    def test_two_to_three_only_with_the_lever(self):
        A = FakeEngine(answer=self.answer)
        a = yt.plan_beats(A, self.script(), "Dubai", {"second_search": True}, 140)
        self.assertIn("queries: 2 to 4 DIFFERENT", A.calls[0]["system"])
        self.assertEqual({len(x["qs"]) for x in a}, {4})
        os.environ["FRONTIER_TOKEN_AB_BEAT_QUERIES"] = "1"
        B, N = FakeEngine(answer=self.answer), NoChannel(answer=self.answer)
        b = yt.plan_beats(B, self.script(), "Dubai", {"second_search": True}, 140)
        yt.plan_beats(N, self.script(), "Dubai", {"second_search": True}, 140)
        self.assertEqual({len(x["qs"]) for x in b}, {3})
        self.assertEqual([x["qs"] for x in b], [x["qs"][:3] for x in a])
        self.assertEqual([x["subject"] for x in b], [x["subject"] for x in a])
        for c in B.calls:
            self.assertIn("queries: 2 to 3 DIFFERENT", c["system"])
            self.assertNotIn("2 to 4", c["system"] + c["prompt"])
        self.assertEqual(B.calls[0]["system"], B.calls[1]["system"])          # still one byte-identical prefix
        key = lambda c: re.findall(r"^B(\d+) \(", c["prompt"], re.M)
        old = {tuple(key(c)): c["prompt"] for c in N.calls}
        for c in B.calls:
            self.assertEqual(c["system"] + c["prompt"], old[tuple(key(c))])


# ── namesakes on Haiku ───────────────────────────────────────────────────────────────────────────────────────────────
class HaikuEngine(FakeEngine):
    CLAUDE_PROVIDER = "claudecode"
    _HANDOFF_DIR = ""

    def __init__(self, haiku=True, raw=None, **kw):
        super().__init__(**kw)
        self.haiku, self.raw, self.models = haiku, raw, []

    def cc_features(self):
        return {"version": "2.1.293" if self.haiku else "2.1.282", "haiku55": self.haiku}

    def claude(self, prompt, model, max_tokens=16000, provider=None):
        rec = self._rec(prompt, "claude", model=model)
        self.models.append(model)
        return self.raw(rec) if self.raw else json.dumps(self.answer(rec))

    @staticmethod
    def _json_array(raw):
        m = re.search(r"\[.*\]", raw or "", re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except ValueError:
            return None


class HaikuNamesakesTest(Base):
    VIDS = [{"id": "aaaaaaaaaa1", "title": "Richard Kuklinski The Iceman interview", "channel": "HBO", "summary": "a killer"},
            {"id": "bbbbbbbbbb2", "title": "Ryszard Kuklinski the Polish colonel", "channel": "TVP", "summary": "a spy"}]
    SCRIPT = "Colonel Ryszard Kuklinski passed NATO plans to the CIA."

    @staticmethod
    def verdicts(rec):
        return [{"n": 1, "verdict": "namesake", "name": "Kuklinski", "theirs": "a mafia killer"},
                {"n": 2, "verdict": "same", "name": "", "theirs": "the colonel"}]

    def test_off_asks_the_usual_model(self):
        E = HaikuEngine(answer=self.verdicts)
        self.assertEqual(yt.namesakes(E, "Kuklinski", self.SCRIPT, self.VIDS), {"aaaaaaaaaa1"})
        self.assertEqual([c["route"] for c in E.calls], ["text"])
        self.assertEqual(E.models, [])

    def test_on_haiku_answers(self):
        os.environ["FRONTIER_TOKEN_AB_HAIKU_NAMESAKES"] = "1"
        E = HaikuEngine(answer=self.verdicts)
        self.assertEqual(yt.namesakes(E, "Kuklinski", self.SCRIPT, self.VIDS), {"aaaaaaaaaa1"})
        self.assertEqual(E.models, [yt.HAIKU_MODEL])
        self.assertEqual([(c["route"], c["kind"]) for c in E.calls], [("claude", "namesakes")])
        self.assertIn("Output ONLY the JSON array", E.calls[0]["prompt"])
        self.assertTrue(any("Haiku 5.5 answered" in m for m in E.logs))
        A = HaikuEngine(answer=self.verdicts)
        A.CLAUDE_PROVIDER = "anthropic"
        yt.namesakes(A, "Kuklinski", self.SCRIPT, self.VIDS)
        self.assertEqual(A.models, [yt.HAIKU_MODEL])

    def test_on_but_no_haiku_route_or_a_bad_answer_asks_sonnet(self):
        os.environ["FRONTIER_TOKEN_AB_HAIKU_NAMESAKES"] = "1"
        cases = [HaikuEngine(haiku=False, answer=self.verdicts),               # CLI older than 2.1.293
                 HaikuEngine(raw=lambda rec: "sorry, no JSON here", answer=self.verdicts)]
        kie = HaikuEngine(answer=self.verdicts)
        kie.CLAUDE_PROVIDER = "kie"
        pod = HaikuEngine(answer=self.verdicts)
        pod._HANDOFF_DIR = "/tmp/handoff"
        cases += [kie, pod]

        def boom(rec):
            raise SystemExit("claude failed")
        cases.append(HaikuEngine(raw=boom, answer=self.verdicts))
        for E in cases:
            self.assertEqual(yt.namesakes(E, "Kuklinski", self.SCRIPT, self.VIDS), {"aaaaaaaaaa1"})
            self.assertEqual(E.calls[-1]["route"], "text")                     # the engine's _json_items, as before
            self.assertEqual({c["kind"] for c in E.calls}, {"namesakes"})
            self.assertTrue(any("asked on the usual model" in m for m in E.logs))
        self.assertEqual(cases[0].models + cases[2].models + cases[3].models, [])
        self.assertEqual(cases[1].models, [yt.HAIKU_MODEL])


# ── footjudge: a strict look's first eyes, Claude's smaller sheet ───────────────────────────────────────────────────
class FootjudgeABTest(Base):
    items = FootjudgeTest.items

    def setUp(self):
        super().setUp()
        self.sheet = mock.patch.object(footjudge, "sheet", side_effect=lambda rows, dest, captions=False: dest)
        self.sheet.start()

    def tearDown(self):
        self.sheet.stop()
        super().tearDown()

    def test_strict_first(self):
        self.assertEqual(footjudge._strict_first(False), "")
        self.assertEqual(footjudge._strict_first(True), "claude")
        os.environ["GEMINI_API_KEY"] = "k"
        self.assertEqual(footjudge._strict_first(True), "claude")             # lever off: Claude first (V3)
        os.environ["FRONTIER_TOKEN_AB_STRICT_GEMINI"] = "1"
        self.assertEqual(footjudge._strict_first(True), "gemini")
        self.assertEqual(footjudge._strict_first(False), "")
        footjudge._DEAD.add("gemini")
        self.assertEqual(footjudge._strict_first(True), "claude")
        footjudge._DEAD.clear()
        os.environ["FOOTJUDGE_VISION"] = "openlux"
        self.assertEqual(footjudge._strict_first(True), "")                   # the creator's choice stands
        os.environ.pop("FOOTJUDGE_VISION")
        os.environ.pop("GEMINI_API_KEY")
        self.assertEqual(footjudge._strict_first(True), "claude")             # no Gemini key: Claude as before

    def run_strict(self):
        its = self.items(self.job, 3)
        rows = [dict(it["row"], path=it["path"], w=k, dur=4.0, line="In 1979 the") for k, it in enumerate(its)]
        needs = [dict(beat(k, "harbour"), w=k) for k in range(3)]
        E = FakeEngine(vision=judge_vision)
        gem = []

        def gemini(p, im, relay=False, schema=None):
            gem.append(p)
            return judge_vision({"prompt": p})
        with mock.patch.object(footjudge, "frames", return_value=["f"]), \
                mock.patch.object(footjudge, "_gemini", side_effect=gemini):
            out = footjudge.judge_new(E, self.job, rows, needs, {}, {"literal": "strict"}, "Dubai")
        return out, E, gem

    def test_strict_judge_new_asks_gemini_first_only_with_the_lever(self):
        os.environ.update(GEMINI_API_KEY="k", FRONTIER_TOKEN_VERDICT_CACHE="0")
        out, E, gem = self.run_strict()
        self.assertEqual(len(out), 3)
        self.assertEqual([c["kind"] for c in E.calls], ["footjudge.first"])   # today: Claude first under strict
        self.assertEqual(gem, [])
        os.environ["FRONTIER_TOKEN_AB_STRICT_GEMINI"] = "1"
        out, E, gem = self.run_strict()
        self.assertEqual(len(out), 3)
        self.assertEqual(E.calls, [])                                          # Gemini answered the first look
        self.assertEqual(len(gem), 1)

    def test_strict_gemini_verdicts_are_cached_apart(self):
        it = self.items(self.job, 1)[0]
        a = footjudge.verdict_keys(it, "first", "claude")
        os.environ.update(GEMINI_API_KEY="k", FRONTIER_TOKEN_AB_STRICT_GEMINI="1")
        self.assertNotEqual(footjudge.verdict_keys(it, "first", footjudge._strict_first(True)), a)

    def big_sheet(self, w=2180, h=1764):
        from PIL import Image
        p = self.job / "footjudge" / "sheet_000.jpg"
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (w, h), (40, 80, 120)).save(p, "JPEG", quality=60)
        return p

    def test_sheet_resize_for_claude_only(self):
        from PIL import Image
        p = self.big_sheet()
        seen = []

        def vision(rec):
            with Image.open(rec["images"][0]) as im:
                seen.append((rec["images"][0], im.size))
            return "[]"
        E = FakeEngine(vision=vision)
        footjudge.ask(E, "prompt", [p], prefer="claude")
        self.assertEqual(seen[-1], (str(p), (2180, 1764)))                    # lever off: the sheet itself
        os.environ["FRONTIER_TOKEN_AB_SHEET_RESIZE"] = "1"
        footjudge.ask(E, "prompt", [p], prefer="claude")
        path, (w, h) = seen[-1]
        self.assertNotEqual(path, str(p))
        self.assertEqual(max(w, h), 1568)
        self.assertAlmostEqual(w / h, 2180 / 1764, places=2)
        self.assertFalse(Path(path).exists())                                  # the shrunk copy is gone again
        with Image.open(p) as im:
            self.assertEqual(im.size, (2180, 1764))                            # the sheet itself untouched
        # Gemini gets the sheet as before
        os.environ["GEMINI_API_KEY"] = "k"
        got = []
        with mock.patch.object(footjudge, "_gemini", side_effect=lambda pr, im, relay=False, schema=None:
                               got.append(list(im)) or "[]"):
            footjudge.ask(E, "prompt", [p], prefer="gemini")
        self.assertEqual(got, [[p]])
        # a sheet already small enough goes as it is
        small = self.big_sheet(1200, 900)
        footjudge.ask(E, "prompt", [small], prefer="claude")
        self.assertEqual(seen[-1], (str(small), (1200, 900)))

    def test_resized_verdicts_are_cached_apart(self):
        it = self.items(self.job, 1)[0]
        a = footjudge.verdict_keys(it, "first")
        self.assertEqual(footjudge.verdict_keys(it, "first"), a)
        os.environ["FRONTIER_TOKEN_AB_SHEET_RESIZE"] = "1"
        b = footjudge.verdict_keys(it, "first")
        self.assertEqual(len(a), len(b))
        self.assertTrue(set(a).isdisjoint(b))
        os.environ["FRONTIER_TOKEN_AB_SHEET_RESIZE"] = "0"
        self.assertEqual(footjudge.verdict_keys(it, "first"), a)



# ── review fixes (2026-10-12) ───────────────────────────────────────────────────────────────────────────────────────
_MV = []                           # the real make_video, imported once with no .env and its folders in scratch
_MV_SCRATCH = []


def real_engine():
    """make_video itself (the real claude_system, _sys_flat, claude(), _json_items, _HANDOFF_DIR) — no .env read."""
    if not _MV:
        if "make_video" in sys.modules:
            _MV.append(sys.modules["make_video"])
        else:
            import dotenv
            scratch = Path(tempfile.mkdtemp(prefix="tokens_footage_mv_"))
            _MV_SCRATCH.append(scratch)
            with mock.patch.object(dotenv, "load_dotenv", lambda *a, **k: False), \
                    mock.patch.dict(os.environ, {"FRONTIER_OUTPUT": str(scratch / "output"),
                                                 "FRONTIER_CLAUDE_SLOT_DIR": str(scratch / "claude_slots"),
                                                 "FRONTIER_RENDER_LOCK": str(scratch / "heavy.lock")}):
                import make_video
            _MV.append(make_video)
    return _MV[0]


def tearDownModule():
    for d in _MV_SCRATCH:
        shutil.rmtree(d, ignore_errors=True)


class CachedRouteTest(Base):
    """The film catalogue and the system split only where the route really caches a system prompt (review, major):
    a farm pod's handoff, kie and core's FRONTIER_TOKEN_SYSTEM=0 flatten the system text in front of the message."""

    def setUp(self):
        super().setUp()
        self.mv = real_engine()
        self.patches = [mock.patch.object(self.mv, "_HANDOFF_DIR", ""),
                        mock.patch.object(self.mv, "CLAUDE_PROVIDER", "claudecode")]
        for p_ in self.patches:
            p_.start()

    def tearDown(self):
        for p_ in reversed(self.patches):
            p_.stop()
        super().tearDown()

    def test_the_real_engine_routes(self):
        mv = self.mv
        self.assertTrue(yt._has_system(mv))                                    # Claude Code: --system-prompt(-file)
        for prov, ok in (("anthropic", True), ("openlux", True), ("anthropic_direct", True), ("kie", False)):
            with mock.patch.object(mv, "CLAUDE_PROVIDER", prov):
                self.assertEqual(yt._has_system(mv), ok, prov)
        with mock.patch.object(mv, "_HANDOFF_DIR", str(self.tmp / "handoff")):
            self.assertFalse(yt._has_system(mv))                               # a farm pod: flattened
            self.assertFalse(footjudge._can_system(mv))
        os.environ["FRONTIER_TOKEN_SYSTEM"] = "0"
        self.assertFalse(yt._has_system(mv))                                   # core sends one message
        os.environ.pop("FRONTIER_TOKEN_SYSTEM")
        os.environ["DISABLE_PROMPT_CACHING"] = "1"
        self.assertFalse(yt._has_system(mv))                                   # the user's own no-cache
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "anthropic"):
            self.assertTrue(yt._has_system(mv))                                # (a CLI setting, not the API's)
        os.environ.pop("DISABLE_PROMPT_CACHING")
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertFalse(yt._has_system(mv))
        os.environ.pop("FRONTIER_TOKEN_DIET")
        self.assertTrue(yt._has_system(mv))

    def test_an_engine_that_says_it_does_not_cache(self):
        class Says(FakeEngine):
            def system_cached(self):
                return False
        E = Says(answer=picks_answer)
        asks = CatalogTest.asks(self)
        CatalogTest.run_pass(self, E, asks)
        self.assertTrue(all(c["system"] == "" and " | " in c["prompt"] for c in E.calls))
        self.assertTrue(all(yt.CATALOG_HEAD not in c["prompt"] for c in E.calls))

    def run_handoff_pass(self, asks):
        """A wide pass through the REAL engine on a farm pod's route (_handoff mocked): every prompt it sends."""
        sent = []

        def handoff(kind, prompt, images=None, max_tokens=0, model=""):
            sent.append(prompt)
            return json.dumps(picks_answer({"prompt": prompt}))
        notes = {}
        pick = lambda b, v, cat=None: yt._pick_literal(self.mv, "Dubai", b, v, 4.0, CFG, notes,
                                                       **({"catalog": cat} if cat is not None else {}))
        import contextlib
        import io
        with mock.patch.object(self.mv, "_HANDOFF_DIR", str(self.tmp / "handoff")), \
                mock.patch.object(self.mv, "_handoff", side_effect=handoff), \
                contextlib.redirect_stdout(io.StringIO()):
            got = yt.picks_pass(self.mv, asks, pick, "wide", True, CFG)
        return sent, got

    def test_a_farm_pod_gets_the_old_prompts_not_a_flattened_catalogue(self):
        asks = CatalogTest.asks(self, 6)
        self.assertTrue(yt.catalog_pays(yt.literal_catalog(asks, CFG), len(asks)))   # (it would pay if cached)
        sent, got = self.run_handoff_pass(asks)
        self.assertEqual(len(sent), len(asks))
        self.assertTrue(all(yt.CATALOG_HEAD not in p_ for p_ in sent))
        self.assertFalse(self.events("film_catalog"))
        os.environ.update(FRONTIER_TOKEN_FOOTAGE_CATALOG="0", FRONTIER_TOKEN_FOOTAGE_SYSTEM="0")
        old, got_old = self.run_handoff_pass(asks)
        self.assertEqual(sorted(sent), sorted(old))                            # byte for byte today's prompts
        self.assertEqual(sum(map(len, sent)), sum(map(len, old)))
        key = lambda g: sorted((p_[0]["w"], p_[1], p_[2], p_[3]) for p_ in g)
        self.assertEqual(key(got), key(got_old))

    def test_the_cli_route_still_shares_the_catalogue(self):
        asks = CatalogTest.asks(self, 4)
        seen = []

        def json_items(prompt, max_tokens=0, **kw):
            seen.append((self.mv.current_system()[0], prompt))
            return picks_answer({"prompt": prompt})
        pick = lambda b, v, cat=None: yt._pick_literal(self.mv, "Dubai", b, v, 4.0, CFG, {},
                                                       **({"catalog": cat} if cat is not None else {}))
        import contextlib
        import io
        with mock.patch.object(self.mv, "_json_items", side_effect=json_items), \
                contextlib.redirect_stdout(io.StringIO()):
            yt.picks_pass(self.mv, asks, pick, "wide", True, CFG)
        self.assertEqual(len({sys_ for sys_, _p in seen}), 1)
        self.assertIn(yt.CATALOG_HEAD, seen[0][0])
        self.assertTrue(all(yt.CATALOG_ASK.strip() in p_ for _s, p_ in seen))

    def test_catalog_pays_against_uncached_own_lists(self):
        cat = {"text": "x" * 650, "shots": 10, "listing": 1000, "ids": 50}
        # 1.25 * 650 + 0.1 * 650 + 1.25 * 50 = 940: under the old 1.25x baseline (1125) it "paid", against 900 not
        self.assertFalse(yt.catalog_pays(cat, 2))
        self.assertTrue(yt.catalog_pays(dict(cat, text="x" * 600), 2))        # 872.5 < 900


class TopupFreshInfoTest(Base):
    """TOPUP_SKIP only when no candidate can be cut without YouTube (review): a source that downloaded and whose info
    file _source still loads (under 4 hours) is asked for, as before."""
    run_topup = TopupSkipTest.run_topup

    def info_file(self, age_s):
        f = self.job / "youtube" / "info" / "vid00000000.info.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{}", encoding="utf-8")
        t = time.time() - age_s
        os.utime(f, (t, t))
        return f

    def test_a_fresh_info_file_still_asks(self):
        self.info_file(600)
        info = {"vid00000000": video("vid00000000", "Dubai harbour 1979", "harbour", 10)}
        _out, picked, E = self.run_topup(info)
        self.assertTrue(picked)
        self.assertFalse(any("top-up skipped" in m for m in E.logs))
        self.assertFalse(self.events("topup_skipped"))

    def test_a_stale_info_file_skips(self):
        self.info_file(5 * 3600)
        info = {"vid00000000": video("vid00000000", "Dubai harbour 1979", "harbour", 10)}
        _out, picked, E = self.run_topup(info)
        self.assertEqual(picked, [])
        self.assertTrue(self.events("topup_skipped"))

    def test_cuts_while_refused(self):
        ydir = self.job / "youtube"
        self.assertTrue(yt._cuts_while_refused("ia:some/film.mp4", ydir))
        self.assertFalse(yt._cuts_while_refused("vid00000000", ydir))
        self.info_file(60)
        self.assertTrue(yt._cuts_while_refused("vid00000000", ydir))
        self.assertFalse(yt._cuts_while_refused("", ydir))


class BeatsGapTest(Base):
    """BEATS_MISSING re-asks only ONE run of missing beats; beats left out here and there go with the whole batch, as
    before, so each keeps the beat before it in the prompt (review)."""

    def run_beats(self, keep):
        asked = []

        def answer(rec):
            bs = [int(b) for b in re.findall(r"^B(\d+) \(", rec["prompt"], re.M)]
            asked.append(bs)
            if len(asked) == 1:
                bs = [b for b in bs if keep(b)]
            return [{"b": b, "mode": "literal", "subject": f"s{b}-{len(asked)}", "need": "n", "queries": [f"q{b}"]}
                    for b in bs]
        E = FakeEngine(answer=answer)
        s = " ".join(f"In {1950 + k} the harbour of Dubai grew a little more again." for k in range(26))
        return yt.plan_beats(E, s, "Dubai", {"second_search": True}, 140), asked

    def test_scattered_gaps_ask_the_whole_batch(self):
        needs, asked = self.run_beats(lambda b: b % 2 == 0)                    # 13 of 26: every odd beat missing
        self.assertEqual(len(asked), 2)
        self.assertEqual(asked[1], list(range(26)))
        self.assertEqual([x["subject"] for x in needs], [f"s{b}-2" for b in range(26)])     # as before
        self.assertFalse(self.events("beats_missing"))

    def test_one_run_in_the_middle_asks_only_it(self):
        needs, asked = self.run_beats(lambda b: b < 8 or b >= 22)              # 12 of 26: beats 8-21 missing
        self.assertEqual(asked[1], list(range(8, 22)))
        self.assertEqual([x["subject"] for x in needs[:8]], [f"s{b}-1" for b in range(8)])
        self.assertEqual([x["subject"] for x in needs[8:22]], [f"s{b}-2" for b in range(8, 22)])
        self.assertEqual([x["subject"] for x in needs[22:]], [f"s{b}-1" for b in range(22, 26)])
        self.assertTrue(self.events("beats_missing"))


class VerdictRedoTest(Base):
    """The verdict cache: "Redo everything" reads none of it (fresh), the job's own key holds the title, the pick's
    line, the sentences around it and the job's Redo salt; the story's other language version still reads it (F5)."""
    items = FootjudgeTest.items
    run_strict = FootjudgeABTest.run_strict

    def setUp(self):
        super().setUp()
        self.sheet = mock.patch.object(footjudge, "sheet", side_effect=lambda rows, dest, captions=False: dest)
        self.sheet.start()
        self.out = self.job / "footjudge"

    def tearDown(self):
        self.sheet.stop()
        super().tearDown()

    def judged(self, E, its=None, title="Dubai"):
        footjudge._judge_pass(E, its or self.items(self.job), title, self.out, "sheet", 6)
        return len(E.calls)

    def test_fresh_reads_nothing_but_still_writes(self):
        said = ["keep"]

        def vision(rec):
            return json.dumps([{"id": lab, "verdict": said[0], "match": "literal", "problem": "logo", "where": "tr",
                                "reason": f"{said[0]} {lab}"} for lab in re.findall(r"^(C\d+) — ", rec["prompt"], re.M)])
        E = FakeEngine(vision=vision)
        self.assertEqual(self.judged(E), 1)
        self.assertEqual(self.judged(E), 1)                                    # cached
        said[0] = "replace"
        with footjudge.fresh_verdicts(self.out):
            self.assertTrue(footjudge._vc_fresh(self.out))
            self.assertEqual(self.judged(E), 2)                                # asked again
            with footjudge.fresh_verdicts(self.out):                           # (nested: still fresh after)
                pass
            self.assertEqual(self.judged(E), 3)
        self.assertFalse(footjudge._vc_fresh(self.out))
        res = footjudge._judge_pass(E, self.items(self.job), "Dubai", self.out, "sheet", 6)
        self.assertEqual(len(E.calls), 3)                                      # cached again afterwards...
        self.assertEqual({v["verdict"] for v in res.values()}, {"replace"})    # ...the fresh verdicts (written)
        with footjudge.fresh_verdicts(self.out, on=False):
            self.assertEqual(self.judged(E), 3)

    def test_judge_new_and_fetch_clips_force(self):
        os.environ["FRONTIER_TOKEN_VERDICT_CACHE"] = "1"
        _o, E, _g = self.run_strict()
        self.assertEqual(len(E.calls), 1)
        _o, E, _g = self.run_strict()
        self.assertEqual(len(E.calls), 0)                                      # a re-run: from the cache
        seen = []
        real = footjudge.judge

        def spy(engine, items, title, out_dir, **kw):
            seen.append(footjudge._vc_fresh(out_dir))
            return real(engine, items, title, out_dir, **kw)
        its = self.items(self.job, 3)
        rows = [dict(it["row"], path=it["path"], w=k, dur=4.0, line="In 1979 the") for k, it in enumerate(its)]
        needs = [dict(beat(k, "harbour"), w=k) for k in range(3)]
        E = FakeEngine(vision=judge_vision)
        with mock.patch.object(footjudge, "frames", return_value=["f"]), \
                mock.patch.object(footjudge, "judge", side_effect=spy):
            footjudge.judge_new(E, self.job, rows, needs, {}, {"literal": "strict"}, "Dubai", fresh=True)
        self.assertEqual(seen, [True])
        self.assertEqual(len(E.calls), 1)                                      # Redo: asked again
        self.assertFalse(footjudge._vc_fresh(self.out))
        # fetch_clips hands its force (Redo everything) to both judges: the fresh pick's and the top-up's
        import inspect
        src = inspect.getsource(yt.fetch_clips)
        self.assertRegex(src, r"footjudge\.judge_new\(engine, job, rows, needs, info, cfg, title, "
                              r"\*\*\(\{\"fresh\": True\} if force else \{\}\)[,)]")    # (10-21: + the streamed verdicts)
        self.assertRegex(src, r"rows = topup\((?:.|\n)*?\*\*\(\{\"fresh\": True\} if force else \{\}\)\)")
        self.assertIn('**({"fresh": True} if fresh else {})', inspect.getsource(yt.topup))

    def test_topup_hands_fresh_to_the_judge(self):
        needs = [beat(w, "harbour") for w in range(3)]
        info = {"vid00000000": video("vid00000000", "Dubai harbour 1979", "harbour", 20)}

        def go(**kw):
            rows = [{"path": str(self.job / "youtube" / "yt_000_0.mp4"), "w": 0, "t": 0, "order": 0, "dur": 2.5,
                     "video": "vid00000000", "start": 0.0, "end": 4.5}]
            got = []

            def pick(b, v, cat=None):
                return [(x, "vid00000000", 60.0 + 12 * x["w"], 64.0 + 12 * x["w"], "none", "l") for x in b]

            def take(jobs):
                for need, vid, s_, e_, _t, _l in jobs:
                    rows.append({"path": str(self.job / "youtube" / f"yt_t{need['w']}.mp4"), "w": need["w"],
                                 "t": need["t"], "dur": 4.0, "video": vid, "start": s_, "end": e_})
            with mock.patch.object(yt, "want_seconds", return_value=60.0), \
                    mock.patch.object(yt, "access_hint", return_value=""), \
                    mock.patch.object(yt, "diversify", side_effect=lambda e, rows_, *a, **k: rows_), \
                    mock.patch.object(footjudge, "judge_new",
                                      side_effect=lambda e, j, rows_, *a, **k: got.append(k.get("fresh")) or rows_):
                yt.topup(NoChannel(), self.job, rows, needs, info, [], {}, pick, take, {}, True, **kw)
            return got
        self.assertEqual(set(go(fresh=True)), {True})
        self.assertEqual(set(go()), {None})                                    # (no keyword: older judges too)

    def test_title_line_context_and_redo_salt_are_in_the_key(self):
        E = FakeEngine(vision=judge_vision)
        self.assertEqual(self.judged(E), 1)
        self.assertEqual(self.judged(E, title="Dubai: the creek"), 2)          # another title
        its = self.items(self.job)
        for it in its:
            it["line"] = "the harbour changed"
        self.assertEqual(self.judged(E, its), 3)                               # another pick line
        its = self.items(self.job)
        for it in its:
            it["context"] = "Before that, pearl divers worked the creek."
        self.assertEqual(self.judged(E, its), 4)                               # other sentences around it
        self.assertEqual(self.judged(E), 4)                                    # the first question: still cached
        (self.job / "llm_redo.json").write_text(json.dumps({"redo": 1}), encoding="utf-8")
        self.assertEqual(footjudge._vc_salt(self.out), "1")
        self.assertEqual(self.judged(E), 5)                                    # Redo salt: asked again
        self.assertEqual(self.judged(E), 5)                                    # ...and kept under it

    def test_before_a_redo_the_keys_do_not_carry_a_salt(self):
        it = self.items(self.job, 1)[0]
        self.assertEqual(footjudge._vc_salt(self.out), "")
        a = footjudge.verdict_keys(it, "first", "", "Dubai", "")
        b = footjudge.verdict_keys(it, "first", "", "Dubai", "3")
        self.assertEqual(len(a), 1)
        self.assertNotEqual(a, b)
        w = footjudge.verdict_keys(it, "first", "", "Dubai", "", write=True)
        self.assertEqual(w[0], a[0])
        self.assertEqual(len(w), 2)                                            # + the language versions' key

    def test_cli_no_cache(self):
        import types
        calls = []

        def run(job, **kw):
            calls.append(kw.get("fresh"))
            return {"title": "T", "judged": 0, "seconds": 0, "clips": [], "replacements": "0 found"}

        def refill(job, engine=None):
            calls.append(("refill", footjudge._vc_fresh(Path(job) / "footjudge")))
        import contextlib
        import io
        with mock.patch.dict(sys.modules, {"make_video": types.ModuleType("make_video")}), \
                mock.patch.object(sys, "argv", list(sys.argv)), \
                mock.patch.object(footjudge, "run", side_effect=run), \
                mock.patch.object(footjudge, "refill", side_effect=refill), \
                contextlib.redirect_stdout(io.StringIO()):
            footjudge.main([str(self.job)])
            footjudge.main([str(self.job), "--no-cache"])
            footjudge.main([str(self.job), "--refill"])
            footjudge.main([str(self.job), "--refill", "--no-cache"])
        self.assertEqual(calls, [False, True, ("refill", False), ("refill", True)])


if __name__ == "__main__":
    unittest.main()
