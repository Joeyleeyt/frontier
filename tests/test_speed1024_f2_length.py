#!/usr/bin/env python3
"""tests/test_speed1024_f2_length.py — speed 10-24, f2_length: a 20-min ask gives ~20 minutes of narration.

MEASURED on the 10-24 fresh runs (one title, one voice — Jon, MFZUKuGQUsGJPQjTS4wC): q7mb 2924 spoken words -> 1002 s
(175.0 wpm, Algrow), q2mb 2797 -> 1007 s (166.6, Algrow), q7c 2651 -> 970 s (164.0, OpenRouter v4); Concorde 10-22
2936 -> 1166 s (151.0). The script was sized at 150 wpm (3000 words) and the five parts came back at 88-120 % of their
aim (90-97 % in all); the doctor's rewrites were all refused (71-95 % of the draft) and the fact-check moved -43..+11
words. What is checked here, offline (stubbed Claude and ffprobe; the voice record is a temporary file — nothing under
~/.frontier is read or written):
- FRONTIER_LEN_VOICE_WPM: the script is sized with the voice's measured pace (the seeds and this computer's record —
  on the service it is planned on when that has 2 runs, else pooled; a voice never measured: the median of the
  language's voices measured on THIS computer, 2 voices at least, never Jon's seeds), =0 the language's 150 as
  before, a number that number; a broken record never sizes a script; a channel's own pacing.wpm stays; a fresh script
  registers its job and the next script step reads what the voice came to (the length XEDIT recorded for THIS take
  before it paced it, never the stale audio.unpaced.mp3; a paced read changed afterwards, a FAST look's re-paced read,
  your own recording and a script newer than its voice are not measured; the service that really read it); the record
  is written under a file lock (parallel jobs keep every entry), measured in a bounded daemon pass (a hung ffprobe never
  holds a new job);
- FRONTIER_LEN_BUDGET: each part is asked for its share of what the parts before it left (q7c's measured shortfall
  lands at >= 97 % instead of 90 %), clamped to 90-125 % of its own share;
- FRONTIER_LEN_TOPUP: a draft under 95 % gets ONE part told again — the furthest under its aim, not the cold open's —
  seeing the whole narration before and after it, kept only when longer, with its chapter / clip lines, within 1.35x
  its aim; a plan limit (sys.exit) during it keeps the draft; =0 none;
- DOCTOR_KEEP_LENGTH: the doctor's floor is also 97 % of the draft (of the target when longer), the prompt names the
  same band, round 2 and the cold-open pass keep the PARTS' draft's floor (not 0.97 squared), =0 the band as before;
- with FRONTIER_LEN_BUDGET=0 and FRONTIER_LEN_TOPUP=0 the parts' prompts are the first commit's, word for word (skipped
  when the repo's first commit has no _script_in_parts).

    cd Frontier && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1024_f2_length -v
"""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="f2_length_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
os.environ["FRONTIER_VOICE_PACE_FILE"] = str(_SCRATCH / "voice_pace.json")
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402
import scriptdoctor as SD  # noqa: E402

STYLE = "documentary"
JON = "MFZUKuGQUsGJPQjTS4wC"
OUTLINE = "\n".join(f"BEAT {i} ({i - 1}:00–{i}:00) — beat {i} of the story." for i in range(1, 20))


def _text(n: int, tag: str = "w", marks: list = None) -> str:
    """n spoken words in sentences of ten, with marker lines on top (not counted by _spoken_count)."""
    words = [f"{tag}{i}" + ("." if i % 10 == 9 else "") for i in range(n)]
    body = "\n\n".join(" ".join(words[i:i + 50]) for i in range(0, n, 50))
    return "\n".join(list(marks or []) + [body])


class _Writer:
    """A stub `claude` for the part-by-part writer: a part comes back at ratios[k] of the words it was asked for, a
    rewrite (grow / top-up) at `grow` of its ask, with the rewritten part's marker lines unless `drop_marks`."""

    def __init__(self, ratios, grow=1.0, marks=None, drop_marks=False, topup_words=None):
        self.ratios, self.grow, self.marks, self.drop_marks = list(ratios), grow, marks or {}, drop_marks
        self.topup_words, self.asks, self.kinds = topup_words, [], []

    def __call__(self, prompt, model=None, max_tokens=0, provider=None, **_kw):
        self.asks.append(prompt)
        if "THE PART TO REWRITE:" in prompt:
            part = prompt.split("THE PART TO REWRITE:\n", 1)[1]
            keep = [] if self.drop_marks else [ln for ln in part.splitlines() if ln.startswith("## ")]
            m = re.search(r"at its full length, about (\d+) words", prompt)
            if m:
                self.kinds.append("topup")
                n = self.topup_words if self.topup_words is not None else int(int(m.group(1)) * self.grow)
            else:
                self.kinds.append("grow")
                n = int(int(re.search(r"must be about (\d+) words", prompt).group(1)) * self.grow)
            return _text(n, "g", keep)
        k = int(re.search(r"WRITE PART (\d+) OF", prompt).group(1)) - 1
        want = int(re.search(r"(?:comes to|way through,) about (\d+) words", prompt).group(1))
        self.kinds.append("part")
        return _text(int(round(want * self.ratios[k])), f"p{k}", self.marks.get(k))

    def wants(self):
        return [int(re.search(r"(?:comes to|way through,) about (\d+) words", a).group(1))
                for a, k in zip(self.asks, self.kinds) if k == "part"]


class _Base(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ)
        for k in list(os.environ):
            if k.startswith(("FRONTIER_LEN_", "DOCTOR_KEEP")):
                os.environ.pop(k)
        self.pace = Path(tempfile.mkdtemp(dir=str(_SCRATCH))) / "voice_pace.json"
        os.environ["FRONTIER_VOICE_PACE_FILE"] = str(self.pace)
        self.job = Path(tempfile.mkdtemp(prefix="job_", dir=str(_SCRATCH)))
        self.logs = []
        self._p = [mock.patch.object(mv, "log", lambda m: self.logs.append(str(m))),
                   # the planned voice is Algrow here, whatever keys this computer has (since 3e8fa57 only an OpenRouter
                   # key makes "openrouter" the default — a machine with that key file failed these tests)
                   mock.patch.object(mv, "_voice_provider", lambda style="": "algrow"),
                   mock.patch.dict(mv.STYLE_VOICE, {STYLE: JON}),
                   mock.patch.object(mv, "_sources_block", lambda job, title: "")]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        os.environ.clear()
        os.environ.update(self._env)

    def _record(self, runs=(), pending=()):
        self.pace.write_text(json.dumps({"runs": list(runs), "pending": list(pending)}), encoding="utf-8")


class VoiceWpm(_Base):
    def test_seed_sizes_jon_at_his_measured_pace(self):
        self.assertAlmostEqual(mv._script_wpm(STYLE), 170.8)          # Algrow (planned): median of 166.6, 175
        self.assertIn("measured pace on algrow", mv._SCRIPT_WPM_NOTE[0])
        self.assertIn("150 as before", mv._SCRIPT_WPM_NOTE[0])
        self.assertEqual(int(20 * mv._script_wpm(STYLE)), 3416)

    def test_the_planned_service_has_its_own_pace(self):
        with mock.patch.object(mv, "_voice_provider", lambda style="": "openrouter"):
            self.assertAlmostEqual(mv._script_wpm(STYLE), 157.5)      # OpenRouter v4: median of 151, 164
        with mock.patch.object(mv, "_voice_provider", lambda style="": "elevenlabs"):
            self.assertAlmostEqual(mv._script_wpm(STYLE), 165.3)      # never measured on it: all 4 runs pooled
            self.assertNotIn(" on ", mv._SCRIPT_WPM_NOTE[0].split("(")[0])
        self._record(runs=[{"key": f"{JON}|english", "provider": "elevenlabs", "wpm": 160.0, "at": 1000}])
        with mock.patch.object(mv, "_voice_provider", lambda style="": "elevenlabs"):
            self.assertAlmostEqual(mv._script_wpm(STYLE), 164.0)      # one run on it: still pooled (5 runs)

    def test_switch_off_and_number(self):
        os.environ["FRONTIER_LEN_VOICE_WPM"] = "0"
        self.assertEqual(mv._script_wpm(STYLE), 150.0)
        self.assertEqual(mv._SCRIPT_WPM_NOTE[0], "")
        os.environ["FRONTIER_LEN_VOICE_WPM"] = "158"
        self.assertEqual(mv._script_wpm(STYLE), 158.0)

    def test_ai33_label_is_the_same_voice(self):
        with mock.patch.dict(mv.STYLE_VOICE, {STYLE: "elevenlabs_" + JON}):
            self.assertEqual(mv._voice_key(STYLE)[0], f"{JON}|english")

    def test_record_wins_over_the_seeds(self):
        run = {"key": f"{JON}|english", "provider": "algrow", "wpm": 180.0}
        self._record(runs=[dict(run, at=1000 + i) for i in range(6)])
        self.assertEqual(mv._script_wpm(STYLE), 180.0)
        self._record(runs=[dict(run, at=1000 + i) for i in range(3)])
        self.assertEqual(mv._script_wpm(STYLE), 180.0)                # Algrow: 166.6 175 180 x3 -> 180
        self._record(runs=[dict(run, wpm=160.0, at=1000 + i) for i in range(2)])
        self.assertEqual(mv._script_wpm(STYLE), 163.3)                # 166.6 175 160 160 -> 163.3

    def test_another_voice_is_never_sized_with_jons_seeds(self):
        adam = "pNInz6obpgDQGcFmaJgB"
        with mock.patch.dict(mv.STYLE_VOICE, {STYLE: adam}):
            self.assertEqual(mv._script_wpm(STYLE), 150.0)            # the reviewer's probe: 165.3 before
            self.assertEqual(mv._SCRIPT_WPM_NOTE[0], "")
            jon = [{"key": f"{JON}|english", "provider": "algrow", "wpm": 172.0, "at": 1000 + i} for i in range(4)]
            self._record(runs=jon)
            self.assertEqual(mv._script_wpm(STYLE), 150.0)            # one voice measured here: not a language
            amy = {"key": "AmyVoice00000000000|english", "provider": "algrow", "wpm": 142.0, "at": 2000}
            self._record(runs=jon + [amy])
            self.assertAlmostEqual(mv._script_wpm(STYLE), 157.0)      # Jon 172 and Amy 142: one median each
            self.assertIn("english voices on this computer (2 voices", mv._SCRIPT_WPM_NOTE[0])
        with mock.patch.dict(mv.STYLE_LANGUAGE, {STYLE: "Polish"}):
            self.assertEqual(mv._script_wpm(STYLE), float(mv.LANG_WPM["polish"]))   # nothing measured in Polish

    def test_broken_record_never_sizes_a_script(self):
        self._record(runs=[{"key": f"{JON}|english", "provider": "algrow", "wpm": 250.0, "at": 1000 + i}
                           for i in range(6)])
        self.assertEqual(mv._script_wpm(STYLE), 150.0)
        self.pace.write_text("{not json", encoding="utf-8")
        self.assertAlmostEqual(mv._script_wpm(STYLE), 170.8)

    def test_a_channels_own_pace_stays(self):
        with mock.patch.dict(mv.STYLE_WPM, {"t_f2_own": 172.0}), mock.patch.dict(mv.STYLE_INFO, {"t_f2_own": {}}):
            self.assertEqual(mv._script_wpm("t_f2_own"), 172.0)


class Harvest(_Base):
    def _voiced(self, job: Path, words: int, audio: str = "audio.mp3", age: float = 600.0):
        job.mkdir(parents=True, exist_ok=True)
        (job / "script.txt").write_text(_text(words, "s", ["## Chapter | calm"]), encoding="utf-8")
        old = time.time() - age - 60
        os.utime(job / "script.txt", (old, old))
        (job / audio).write_bytes(b"ID3" + b"x" * (1000 + words))
        os.utime(job / audio, (old + 30, old + 30))

    def test_fresh_script_registers_and_the_next_one_measures(self):
        mv._length_report(self.job, 20, 165.3, 3306, _text(3200), True, STYLE)
        d = json.loads(self.pace.read_text(encoding="utf-8"))
        self.assertEqual([e["key"] for e in d["pending"]], [f"{JON}|english"])
        rep = json.loads((self.job / "script_length.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["words"], 3200)
        self._voiced(self.job, 3000)
        with mock.patch.object(mv, "_pace_dur", lambda p: 1000.0):
            wpm = mv._script_wpm(STYLE)
        d = json.loads(self.pace.read_text(encoding="utf-8"))
        self.assertEqual(d["pending"], [])
        self.assertEqual([(r["wpm"], r["provider"]) for r in d["runs"]], [(180.0, "algrow")])
        self.assertEqual(wpm, 175.0)                                   # Algrow: 175, 166.6 and 180 -> 175

    def test_the_service_that_really_read_it_is_recorded(self):
        a, b = self.job / "a", self.job / "b"
        self._voiced(a, 3000)
        self._voiced(b, 2900)
        (a / "voice_notice.json").write_text(json.dumps({"provider": "algrow", "to": "openrouter", "done": True}),
                                             encoding="utf-8")
        (b / "audio.mp3.parts").mkdir()
        self._record(pending=[{"job": str(j), "key": f"{JON}|english", "provider": "algrow", "at": time.time()}
                              for j in (a, b)])
        with mock.patch.object(mv, "_pace_dur", lambda p: 1000.0):
            mv._script_wpm(STYLE)
        self.assertEqual([r["provider"] for r in json.loads(self.pace.read_text(encoding="utf-8"))["runs"]],
                         ["openrouter", "openrouter"])

    def test_not_voiced_yet_stays_pending(self):
        self._record(pending=[{"job": str(self.job), "key": f"{JON}|english", "at": time.time()}])
        (self.job / "script.txt").write_text(_text(500), encoding="utf-8")
        with mock.patch.object(mv, "_pace_dur", lambda p: 1000.0):
            mv._script_wpm(STYLE)
        self.assertEqual(len(json.loads(self.pace.read_text(encoding="utf-8"))["pending"]), 1)

    def test_script_newer_than_its_voice_waits(self):
        self._voiced(self.job, 3000)
        now = time.time() - 300
        os.utime(self.job / "script.txt", (now, now))
        self._record(pending=[{"job": str(self.job), "key": f"{JON}|english", "at": time.time()}])
        with mock.patch.object(mv, "_pace_dur", lambda p: 1000.0):
            mv._script_wpm(STYLE)
        d = json.loads(self.pace.read_text(encoding="utf-8"))
        self.assertEqual((len(d["pending"]), d["runs"]), (1, []))

    def _paced(self, job: Path, md5: str, before_s: float = 1200.0):
        (job / "audio.paced.json").write_text(json.dumps({"md5": md5, "before_s": before_s, "after_s": 900.0}),
                                              encoding="utf-8")

    def test_raw_read_before_a_look_paced_it(self):
        self._voiced(self.job, 3000)
        self._voiced(self.job, 3000, audio="audio.unpaced.mp3")     # the FIRST take's backup: never read
        self._paced(self.job, mv._file_md5(self.job / "audio.mp3"))
        self._record(pending=[{"job": str(self.job), "key": f"{JON}|english", "at": time.time()}])
        durs = {"audio.unpaced.mp3": 700.0, "audio.mp3": 900.0}
        with mock.patch.object(mv, "_pace_dur", lambda p: durs[Path(p).name]):
            mv._script_wpm(STYLE)
        self.assertEqual([r["wpm"] for r in json.loads(self.pace.read_text(encoding="utf-8"))["runs"]], [150.0])

    def test_a_paced_read_changed_afterwards_is_not_measured(self):
        self._voiced(self.job, 3000)
        self._paced(self.job, "0" * 32)                              # pauses cut in after pacing, or another take
        fast = self.job / "fast_look"
        self._voiced(fast, 3000)
        (fast / "audio_raw.mp3").write_bytes(b"ID3raw")              # a FAST look re-paced this read
        self._record(pending=[{"job": str(j), "key": f"{JON}|english", "at": time.time()} for j in (self.job, fast)])
        with mock.patch.object(mv, "_pace_dur", lambda p: 900.0):
            mv._script_wpm(STYLE)
        d = json.loads(self.pace.read_text(encoding="utf-8"))
        self.assertEqual((d["pending"], d["runs"]), ([], []))

    def test_a_sped_up_channel_never_registers(self):
        for info in ({"voice": {"speed": 1.1}}, {"look": {"fast": True}}):
            with mock.patch.dict(mv.STYLE_INFO, {"t_f2_sped": info}):
                mv._voice_pace_pending(self.job, "t_f2_sped")
            self.assertFalse(self.pace.exists(), info)
        mv._voice_pace_pending(self.job, STYLE)
        self.assertEqual(len(json.loads(self.pace.read_text(encoding="utf-8"))["pending"]), 1)

    def test_parallel_jobs_keep_every_entry(self):
        import threading
        jobs = [self.job / f"j{i}" for i in range(8)]
        real_read = mv._voice_pace_read

        def slow_read():                                              # widen the read-modify-write window
            d = real_read()
            time.sleep(0.02)
            return d
        with mock.patch.object(mv, "_voice_pace_read", slow_read):
            ts = [threading.Thread(target=mv._voice_pace_pending, args=(j, STYLE)) for j in jobs]
            for t in ts:
                t.start()
            for t in ts:
                t.join(30)
        got = {e["job"] for e in json.loads(self.pace.read_text(encoding="utf-8"))["pending"]}
        self.assertEqual(got, {str(j.resolve()) for j in jobs})

    def test_a_held_lock_writes_nothing(self):
        os.environ["FRONTIER_VOICE_PACE_LOCK_S"] = "0.2"
        self.pace.parent.mkdir(parents=True, exist_ok=True)
        with open(self.pace.with_name(self.pace.name + ".lock"), "a+") as fh:
            self.assertTrue(mv._slot_lock(fh))                       # another process holds it
            t0 = time.time()
            mv._voice_pace_pending(self.job, STYLE)
            self.assertLess(time.time() - t0, 5)
            mv._slot_unlock(fh)
        self.assertFalse(self.pace.exists())

    def test_merge_keeps_a_job_registered_meanwhile(self):
        a, b = self.job / "a", self.job / "b"
        self._voiced(a, 3000)
        ea = {"job": str(a), "key": f"{JON}|english", "at": round(time.time())}
        eb = {"job": str(b), "key": f"{JON}|english", "at": round(time.time())}
        snap = {"runs": [], "pending": [ea]}
        work = json.loads(json.dumps(snap))
        with mock.patch.object(mv, "_pace_dur", lambda p: 1000.0):
            self.assertTrue(mv._voice_pace_harvest(work))
        self._record(pending=[ea, eb])                               # b registered by another job during the pass
        d = mv._voice_pace_merge(snap, work)
        self.assertEqual([e["job"] for e in d["pending"]], [str(b)])
        self.assertEqual([r["wpm"] for r in d["runs"]], [180.0])
        self.assertEqual(json.loads(self.pace.read_text(encoding="utf-8")), d)

    def test_a_slow_pass_never_holds_the_new_job(self):
        self._voiced(self.job, 3000)
        self._record(pending=[{"job": str(self.job), "key": f"{JON}|english", "at": time.time()}])
        d = mv._voice_pace_read()
        self.assertFalse(mv._voice_pace_harvest(d, deadline=time.time() - 1))   # past its budget: all wait
        self.assertEqual(len(d["pending"]), 1)
        os.environ["FRONTIER_VOICE_PACE_WAIT_S"] = "0.3"
        with mock.patch.object(mv, "_pace_dur", lambda p: time.sleep(2.0) or 1000.0):   # a hung ffprobe
            t0 = time.time()
            wpm = mv._script_wpm(STYLE)
            took = time.time() - t0
            import threading
            for t in [t for t in threading.enumerate() if t.name == "voice-pace"]:
                t.join(10)
        self.assertLess(took, 1.5)
        self.assertEqual(wpm, 170.8)                                   # the record as it was
        self.assertEqual([r["wpm"] for r in json.loads(self.pace.read_text(encoding="utf-8"))["runs"]], [180.0])

    def test_ffprobe_timeout_reads_next_time(self):
        def hung(*a, **k):
            raise subprocess.TimeoutExpired("ffprobe", k.get("timeout"))
        with mock.patch.object(mv.subprocess, "run", hung):
            self.assertEqual(mv._pace_dur(self.job / "audio.mp3"), 0.0)
        self._voiced(self.job, 3000)
        self._record(pending=[{"job": str(self.job), "key": f"{JON}|english", "at": time.time()}])
        with mock.patch.object(mv, "_pace_dur", lambda p: 0.0):
            mv._script_wpm(STYLE)
        self.assertEqual(len(json.loads(self.pace.read_text(encoding="utf-8"))["pending"]), 1)

    def test_own_recording_and_old_entries_are_dropped(self):
        self._voiced(self.job, 3000)
        (self.job / "voice.own").write_text("1", encoding="utf-8")
        other = _SCRATCH / "gone_job"
        self._record(pending=[{"job": str(self.job), "key": f"{JON}|english", "at": time.time()},
                              {"job": str(other), "key": f"{JON}|english", "at": time.time() - 9 * 86400}])
        with mock.patch.object(mv, "_pace_dur", lambda p: 1000.0):
            mv._script_wpm(STYLE)
        d = json.loads(self.pace.read_text(encoding="utf-8"))
        self.assertEqual((d["pending"], d["runs"]), ([], []))

    def test_same_audio_counts_once(self):
        a, b = self.job / "a", self.job / "b"
        self._voiced(a, 3000)
        self._voiced(b, 3000)
        os.utime(b / "audio.mp3", (os.stat(a / "audio.mp3").st_mtime,) * 2)   # a copied job (insane1023/jobs/*)
        c = self.job / "c"
        self._voiced(c, 3000)
        (c / "audio.mp3").write_bytes(b"ID3" + b"y" * 9000)                    # the copy's audio re-saved later
        os.utime(c / "audio.mp3", (time.time() - 300,) * 2)                   # (fix2b vs vs_vidreaper Concorde)
        self._record(pending=[{"job": str(j), "key": f"{JON}|english", "at": time.time()} for j in (a, b, c)])
        with mock.patch.object(mv, "_pace_dur", lambda p: 1000.0):
            mv._script_wpm(STYLE)
        d = json.loads(self.pace.read_text(encoding="utf-8"))
        self.assertEqual((len(d["runs"]), d["pending"]), (1, []))

    def test_a_tests_temporary_job_never_enters_the_real_record(self):
        os.environ.pop("FRONTIER_VOICE_PACE_FILE")
        wrote = []
        with mock.patch.object(mv, "_voice_pace_write", lambda d: wrote.append(d)), \
                mock.patch.object(mv, "_voice_pace_read", lambda: {"runs": [], "pending": []}):
            mv._voice_pace_pending(Path(tempfile.mkdtemp()), STYLE)
        self.assertEqual(wrote, [])

    def test_switch_off_registers_nothing(self):
        os.environ["FRONTIER_LEN_VOICE_WPM"] = "0"
        mv._length_report(self.job, 20, 150.0, 3000, _text(2900), True, STYLE)
        self.assertFalse(self.pace.exists())


class Parts(_Base):
    def _write(self, writer, target=3306, outline=OUTLINE):
        with mock.patch.object(mv, "claude", writer):
            return mv._script_in_parts(outline, 20, target, 165.3, STYLE, "", self.job, "The Man Who Sold the Tower")

    def test_budget_absorbs_q7cs_measured_shortfall(self):
        q7c = [599 / 632, 558 / 632, 571 / 632, 600 / 632, 427 / 474]       # the parts' share of their aim, MEASURED
        w = _Writer(q7c)
        script = self._write(w)
        n = len(script.split())
        self.assertGreaterEqual(n, 0.97 * 3306)
        self.assertNotIn("topup", w.kinds)                               # the budget alone reached 95 %
        wants = w.wants()
        self.assertEqual(wants[0], 696)                                  # 3306 / 19 beats x 4
        self.assertGreater(wants[1], wants[0])                           # part 1's shortfall asked of the rest
        self.assertLessEqual(wants[-1], int(round(3306 / 19 * 3 * 1.25)))

    def test_budget_off_asks_the_nominal_share(self):
        os.environ["FRONTIER_LEN_BUDGET"] = "0"
        os.environ["FRONTIER_LEN_TOPUP"] = "0"
        w = _Writer([0.9] * 5)
        script = self._write(w)
        self.assertEqual(w.wants(), [696, 696, 696, 696, 522])
        self.assertLess(len(script.split()), 0.92 * 3306)

    def test_budget_never_asks_more_than_125_or_less_than_90(self):
        w = _Writer([0.35, 0.35, 0.35, 0.35, 1.0], grow=0.2)            # every part far short, its rewrite shorter
        self._write(w)
        cap4, cap3 = int(round(3306 / 19 * 4 * 1.25)), int(round(3306 / 19 * 3 * 1.25))
        self.assertEqual(w.wants()[2:], [cap4, cap4, cap3])
        w = _Writer([2.0, 1.0, 1.0, 1.0, 1.0])                           # part 1 twice its length
        self._write(w)
        self.assertEqual(w.wants()[1], int(round(3306 / 19 * 4 * 0.9)))

    def test_topup_tells_the_furthest_short_part_again_once(self):
        os.environ["FRONTIER_LEN_BUDGET"] = "0"
        w = _Writer([0.89, 0.9, 0.885, 0.9, 0.9])                       # >= 0.88: no part grown on its own
        script = self._write(w)
        self.assertEqual(w.kinds.count("topup"), 1)
        top = next(a for a, k in zip(w.asks, w.kinds) if k == "topup")
        self.assertTrue("THIS IS PART 3 OF 5" in top)                   # 0.885 is the furthest under its aim
        self.assertTrue("THE NARRATION AFTER THIS PART" in top and "THE NARRATION BEFORE THIS PART" in top)
        self.assertTrue(re.search(r"\bg0\b", script))
        self.assertTrue(any("told again at full length" in m for m in self.logs))

    def test_topup_spares_the_cold_open_when_another_part_is_short(self):
        os.environ["FRONTIER_LEN_BUDGET"] = "0"
        w = _Writer([0.885, 0.89, 0.9, 0.9, 0.9])                       # part 1 is further under, part 2 is told
        self._write(w)
        top = next(a for a, k in zip(w.asks, w.kinds) if k == "topup")
        self.assertTrue("THIS IS PART 2 OF 5" in top)

    def test_topup_kept_only_when_safe(self):
        os.environ["FRONTIER_LEN_BUDGET"] = "0"
        marks = {2: ["## The Second Sale | tense"]}
        for kw, why in (({"drop_marks": True}, "chapter / clip lines changed"),
                        ({"topup_words": 2000}, "too long"),
                        ({"topup_words": 100}, "not longer")):
            self.logs.clear()
            w = _Writer([0.9, 0.9, 0.885, 0.9, 0.9], marks=marks, **kw)
            script = self._write(w)
            self.assertEqual(w.kinds.count("topup"), 1, kw)
            self.assertFalse(re.search(r"\bg0\b", script), kw)
            self.assertTrue(any(why in m for m in self.logs), (kw, self.logs[-3:]))

    def test_topup_sees_the_whole_narration_around_it(self):
        os.environ["FRONTIER_LEN_BUDGET"] = "0"
        w = _Writer([0.9, 0.885, 0.9, 0.9, 0.9])                        # part 2 told again: parts 3-5 are ~10k chars
        script = self._write(w)
        top = next(a for a, k in zip(w.asks, w.kinds) if k == "topup")
        after = top.split("THE NARRATION AFTER THIS PART", 1)[1].split("THE PART TO REWRITE:", 1)[0]
        self.assertGreater(len(after), 6000)                            # was cut at 6000: part 5 never seen
        self.assertIn(script.split()[-1], after)                        # the episode's last word
        w = _Writer([0.9, 0.9, 0.9, 0.9, 0.885])                        # the last part told again
        script = self._write(w)
        top = next(a for a, k in zip(w.asks, w.kinds) if k == "topup")
        before = top.split("THE NARRATION BEFORE THIS PART", 1)[1].split("THE PART TO REWRITE:", 1)[0]
        self.assertGreater(len(before), 12000)                          # was cut at 12000: the cold open hidden
        self.assertTrue(re.search(r"\bp00\b", before))                 # the cold open's first word

    def test_a_plan_limit_during_the_topup_keeps_the_draft(self):
        os.environ["FRONTIER_LEN_BUDGET"] = "0"

        class Limit(_Writer):
            def __call__(self, prompt, *a, **k):
                if "at its full length, about" in prompt and "THE PART TO REWRITE:" in prompt:
                    self.kinds.append("topup")
                    raise SystemExit("Claude API error: plan limit")    # claude(): _limit_holds -> sys.exit
                return super().__call__(prompt, *a, **k)
        w = Limit([0.9, 0.885, 0.9, 0.9, 0.9])
        script = self._write(w)
        self.assertEqual(w.kinds.count("topup"), 1)
        self.assertEqual(_text(int(round(626 * 0.9)), "p0").split()[:3], script.split()[:3])
        self.assertFalse(re.search(r"\bg0\b", script))
        self.assertTrue(any("top-up of part 2 failed (SystemExit" in m for m in self.logs))

    def test_topup_off_and_not_needed(self):
        os.environ["FRONTIER_LEN_BUDGET"] = "0"
        os.environ["FRONTIER_LEN_TOPUP"] = "0"
        w = _Writer([0.9] * 5)
        self._write(w)
        self.assertNotIn("topup", w.kinds)
        os.environ.pop("FRONTIER_LEN_TOPUP")
        w = _Writer([0.97] * 5)
        self._write(w)
        self.assertNotIn("topup", w.kinds)

    def test_unlabelled_plan_gets_the_budget_too(self):
        w = _Writer([0.9, 1.0, 1.0, 1.0, 1.0, 1.0])
        self._write(w, outline="A plan without beat labels.")
        wants = w.wants()
        self.assertEqual(len(wants), 6)                                  # ceil(3306 / 600)
        self.assertGreater(wants[1], wants[0])


class FirstCommit(_Base):
    """With FRONTIER_LEN_BUDGET=0 and FRONTIER_LEN_TOPUP=0 the writer asks exactly what the first commit asked."""

    def _old_fn(self):
        try:
            root = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=str(ROOT), capture_output=True,
                                  text=True, timeout=30).stdout.split()[0]
            src = subprocess.run(["git", "show", f"{root}:make_video.py"], cwd=str(ROOT), capture_output=True,
                                 text=True, timeout=60).stdout
        except (OSError, IndexError, subprocess.SubprocessError):
            self.skipTest("no git history here")
        fn = next((n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_script_in_parts"),
                  None)
        if fn is None:
            self.skipTest("the first commit has no _script_in_parts")
        start = min([d.lineno for d in fn.decorator_list] + [fn.lineno]) - 1
        code = "\n".join(src.splitlines()[start:fn.end_lineno])
        ns = dict(mv.__dict__)
        exec(compile(code, "first_commit_make_video.py", "exec"), ns)
        return ns, ns["_script_in_parts"]

    def test_switches_off_ask_word_for_word(self):
        ns, old = self._old_fn()
        os.environ["FRONTIER_LEN_BUDGET"] = "0"
        os.environ["FRONTIER_LEN_TOPUP"] = "0"
        ratios = [0.9, 0.8, 0.95, 0.9, 0.86]                            # parts 2 and 5 grown once
        a, b = _Writer(ratios), _Writer(ratios)
        ns["claude"] = a
        old_script = old(OUTLINE, 20, 3000, 150.0, STYLE, "", self.job, "Title")
        with mock.patch.object(mv, "claude", b):
            new_script = mv._script_in_parts(OUTLINE, 20, 3000, 150.0, STYLE, "", self.job, "Title")
        self.assertEqual(a.asks, b.asks)
        self.assertEqual(old_script, new_script)


class Doctor(_Base):
    def test_keep_band(self):
        self.assertEqual(SD.band(20, 3306), (2909, 3702))
        self.assertEqual(SD.keep_band(20, 3306, 3250), (3152, 3702))   # 97 % of the draft
        self.assertEqual(SD.keep_band(20, 3306, 3500), (3206, 3702))   # 97 % of the target, when the draft is longer
        self.assertEqual(SD.keep_band(20, 3306, 2700), (2909, 3702))   # a short draft: the band's own floor
        os.environ["DOCTOR_KEEP_LENGTH"] = "0"
        self.assertEqual(SD.keep_band(20, 3306, 3250), (2909, 3702))
        os.environ.pop("DOCTOR_KEEP_LENGTH")
        os.environ["DOCTOR_KEEP_SHARE"] = "0.99"
        self.assertEqual(SD.keep_band(20, 3306, 3250), (3217, 3702))

    def test_guard_refuses_a_rewrite_that_takes_back_the_minutes(self):
        draft, new = _text(3250, "d"), _text(3000, "d")
        lo, hi = SD.band(20, 3306)
        self.assertFalse(any("outside the band" in r for r in SD.guard(draft, new, "", lo, hi)["reasons"]))
        lo, hi = SD.keep_band(20, 3306, 3250)
        self.assertTrue(any("outside the band 3152–3702" in r for r in SD.guard(draft, new, "", lo, hi)["reasons"]))

    def test_the_prompt_names_the_band_the_guard_holds(self):
        seen = []
        draft = _text(3250, "d")
        with mock.patch.object(SD, "_ask", lambda engine, model, prompt: seen.append(prompt) or "no answer"):
            SD.doctor(mv, self.job, draft, OUTLINE, STYLE, "Title", 20, 3306)
        self.assertIn("3152–3702", seen[0])
        self.assertEqual(json.loads((self.job / "doctor.json").read_text(encoding="utf-8"))["band"], [3152, 3702])
        self.assertIn("3152–3702", SD.doctor_prompt("T", 20, 3306, draft, lo_hi=(3152, 3702)))
        self.assertIn("2909–3702", SD.doctor_prompt("T", 20, 3306, draft))


    def test_round_two_and_the_hook_keep_the_parts_floor(self):
        draft, rewrite = _text(3250, "d"), _text(3160, "d")
        knobs = {"doctor_attempts": 2, "doctor_rounds": 2, "hook_candidates": 1}
        parsed = {"script": rewrite, "scores": {}, "notes": {}, "na": [], "total": 25, "after": {}, "after_total": 28,
                  "plan": ""}
        ok = {"ok": True, "reasons": [], "words": [3250, 3160], "lint_failures": [1, 0], "added_numbers": [],
              "added_names": []}
        real, seen = SD.doctor, {}

        def round2(*a, **k):
            seen["round2"] = k.get("_draft_words")
            return a[2], False

        def hook(engine, job, script, *a, **k):
            seen["hook"] = k.get("draft_words")
            return script, False
        with mock.patch.object(SD, "_q", lambda name, job, default: knobs.get(name, default)), \
                mock.patch.object(SD, "_ask", lambda e, m, p: "answer"), \
                mock.patch.object(SD, "parse_doctor", lambda t: dict(parsed)), \
                mock.patch.object(SD, "guard", lambda *a, **k: dict(ok)), \
                mock.patch.object(SD, "doctor", round2), mock.patch.object(SD, "hook_pass", hook):
            out, kept = real(mv, self.job, draft, OUTLINE, STYLE, "Title", 20, 3306)
        self.assertTrue(kept)
        self.assertEqual(seen, {"round2": 3250, "hook": 3250})          # the parts' draft, not round 1's 3160

    def test_round_two_band_is_the_drafts(self):
        with mock.patch.object(SD, "_ask", lambda e, m, p: "no answer"):
            SD.doctor(mv, self.job, _text(3160, "d"), OUTLINE, STYLE, "T", 20, 3306, _round=2, _draft_words=3250)
        band = json.loads((self.job / "doctor.round2.json").read_text(encoding="utf-8"))["band"]
        self.assertEqual(band, [3152, 3702])                             # 0.97 x 3160 = 3065 before (0.97 squared)

    def test_hook_pass_holds_the_same_floor(self):
        script = _text(3160, "d")
        got = []

        def guard(draft, new, refs="", lo=0, hi=0, **k):
            got.append((lo, hi))
            return {"ok": False, "reasons": ["outside the band"], "words": [0, 0], "lint_failures": [0, 0]}
        for env, want in (("1", (3152, 3702)), ("0", (2909, 3702))):
            os.environ["DOCTOR_KEEP_LENGTH"] = env
            got.clear()
            with mock.patch.object(SD, "_ask", lambda e, m, p: json.dumps({"opens": ["A new open. " * 20]})), \
                    mock.patch.object(SD, "guard", guard):
                out, changed = SD.hook_pass(mv, self.job, script, OUTLINE, STYLE, "T", 20, 3306, draft_words=3250)
            self.assertEqual((got, changed, out), ([want], False, script), env)


if __name__ == "__main__":
    unittest.main(verbosity=2)
