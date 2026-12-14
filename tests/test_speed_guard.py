#!/usr/bin/env python3
"""tests/test_speed_guard.py — the shared Frontier 6 speed modules: speedlog, cpus, guard, power.

    /usr/bin/python3 -m unittest tests/test_speed_guard.py        (from the Frontier folder)

Offline and light: command output (sysctl, pmset, ioreg, ps) is mocked; the only real processes are a `sleep` child
(SIGSTOP / SIGCONT check) and one small python child holding a lock file. No ffmpeg, no Chromium, no network.
"""

import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import cpus      # noqa: E402
import guard     # noqa: E402
import power     # noqa: E402
import speedlog  # noqa: E402

POSIX = os.name != "nt"

# every start_watchdog() joins the registry of renders on this computer: never the real ~/.frontier/renders here
_REG_TMP = tempfile.mkdtemp(prefix="speedguard_reg_")
os.environ["FRONTIER_RENDER_REGISTRY"] = _REG_TMP


def tearDownModule():
    shutil.rmtree(_REG_TMP, ignore_errors=True)


def _env(**kv):
    """mock.patch.dict for os.environ that also removes keys given as None."""
    clean = {k: v for k, v in kv.items() if v is not None}
    p = mock.patch.dict(os.environ, clean)
    return p


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="speedguard_"))
        self._old_job = speedlog.get_job()
        guard._VAIN["t"] = 0.0

    def tearDown(self):
        speedlog.set_job(self._old_job)
        shutil.rmtree(self.tmp, ignore_errors=True)


# ── speedlog ──────────────────────────────────────────────────────────────────

class SpeedlogTests(_Tmp):
    def test_step_writes_line_and_prints(self):
        buf = io.StringIO()
        with _env(FRONTIER_FAST_SPEEDLOG="1"), redirect_stdout(buf):
            with speedlog.step("final mux", job_dir=self.tmp, passes=1):
                time.sleep(0.02)
        rows = speedlog.read(self.tmp)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["step"], "final mux")
        self.assertEqual(r["passes"], 1)
        self.assertGreaterEqual(r["s"], 0.0)
        self.assertGreaterEqual(r["t1"], r["t0"])
        self.assertIn("⏱ final mux", buf.getvalue())

    def test_failed_step_is_still_timed(self):
        with _env(FRONTIER_FAST_SPEEDLOG="1"), redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):
                with speedlog.step("segments", job_dir=self.tmp):
                    raise ValueError("boom")
        self.assertEqual(speedlog.read(self.tmp)[0].get("ok"), False)

    def test_default_job_event_record_summary(self):
        speedlog.set_job(self.tmp)
        with _env(FRONTIER_FAST_SPEEDLOG="1"):
            speedlog.event("backoff", where="watcher", wait_s=25, status=429)
            speedlog.record("cut", 3.5)
            speedlog.record("cut", 1.5)
        ev = speedlog.read(None, speedlog.EVENTS)
        self.assertEqual(ev[0]["kind"], "backoff")
        self.assertEqual(ev[0]["status"], 429)
        self.assertEqual(speedlog.summary(), {"cut": 5.0})
        for line in (self.tmp / speedlog.TIMINGS).read_text(encoding="utf-8").splitlines():
            json.loads(line)

    def test_switch_off_writes_nothing(self):
        buf = io.StringIO()
        with _env(FRONTIER_FAST_SPEEDLOG="0"), redirect_stdout(buf):
            with speedlog.step("x", job_dir=self.tmp):
                pass
            speedlog.event("y", job_dir=self.tmp)
        self.assertFalse((self.tmp / speedlog.TIMINGS).exists())
        self.assertFalse((self.tmp / speedlog.EVENTS).exists())
        self.assertEqual(buf.getvalue(), "")

    def test_say_survives_a_cp1252_console(self):
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
        with mock.patch.object(sys, "stdout", out):
            speedlog.say("    ⏱ mux 1.0 s")              # must not raise
        out.flush()
        self.assertIn(b"mux 1.0 s", raw.getvalue())

    def test_no_job_no_file_no_crash(self):
        speedlog.set_job(None)
        with _env(FRONTIER_FAST_SPEEDLOG="1"), redirect_stdout(io.StringIO()):
            with speedlog.step("x"):
                pass
            speedlog.event("y")
        self.assertEqual(speedlog.read(None), [])


# ── cpus ──────────────────────────────────────────────────────────────────────

class CpusTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "cgroup"
        self.root.mkdir()
        self.selfcg = self.tmp / "self_cgroup"
        self.patches = [mock.patch.object(cpus, "_CGROUP_ROOT", self.root),
                        mock.patch.object(cpus, "_PROC_SELF_CGROUP", self.selfcg),
                        mock.patch.object(cpus.os, "cpu_count", return_value=112),
                        mock.patch.object(cpus, "_affinity", return_value=None)]
        for p in self.patches:
            p.start()
        cpus._cache.clear()
        self.env = _env(FRONTIER_FAST_CPUS="1")
        self.env.start()
        for k in ("FRONTIER_CPUS", "FRONTIER_FFMPEG_THREADS", "FRONTIER_POOL_SEGMENTS", "FRONTIER_POOL_BROWSERS",
                  "FRONTIER_POOL_CUTS", "FRONTIER_POOL_ENCODE", "FFMPEG_THREADS"):
            os.environ.pop(k, None)

    def tearDown(self):
        self.env.stop()
        for p in self.patches:
            p.stop()
        cpus._cache.clear()
        super().tearDown()

    def _w(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_pod_v2_quota(self):
        self._w("cpu.max", "1100000 100000\n")
        self.assertEqual(cpus.available(refresh=True), 11)

    def test_v2_no_limit(self):
        self._w("cpu.max", "max 100000\n")
        self.assertEqual(cpus.available(refresh=True), 112)

    def test_v2_nested_cgroup_tightest_level_wins(self):
        self.selfcg.write_text("0::/kubepods/pod1\n", encoding="utf-8")
        self._w("cpu.max", "max 100000\n")
        self._w("kubepods/cpu.max", "800000 100000\n")
        self._w("kubepods/pod1/cpu.max", "250000 100000\n")
        self.assertEqual(cpus.available(refresh=True), 3)      # 2.5 CPUs -> 3 (floor(q + 0.5))

    def test_v1_quota(self):
        self.selfcg.write_text("4:cpu,cpuacct:/docker/abc\n", encoding="utf-8")
        self._w("cpu,cpuacct/docker/abc/cpu.cfs_quota_us", "400000\n")
        self._w("cpu,cpuacct/docker/abc/cpu.cfs_period_us", "100000\n")
        self.assertEqual(cpus.available(refresh=True), 4)

    def test_v1_unlimited(self):
        self._w("cpu/cpu.cfs_quota_us", "-1\n")
        self._w("cpu/cpu.cfs_period_us", "100000\n")
        self.assertEqual(cpus.available(refresh=True), 112)

    def test_affinity_and_overrides(self):
        with mock.patch.object(cpus, "_affinity", return_value=8):
            self.assertEqual(cpus.available(refresh=True), 8)
        with _env(FRONTIER_CPUS="3"):
            self.assertEqual(cpus.available(refresh=True), 3)
        self._w("cpu.max", "1100000 100000\n")
        with _env(FRONTIER_FAST_CPUS="0"):
            self.assertEqual(cpus.available(refresh=True), 112)
            self.assertEqual(cpus.filter_args(), [])

    def test_threads_and_filter_args(self):
        with _env(FRONTIER_CPUS="12"):
            self.assertEqual(cpus.ffmpeg_threads(6), 2)
            self.assertEqual(cpus.ffmpeg_threads(1), 12)
            self.assertEqual(cpus.ffmpeg_threads(100), 1)
            self.assertEqual(cpus.filter_args(2), ["-filter_threads", "6", "-filter_complex_threads", "6"])
            with _env(FRONTIER_FFMPEG_THREADS="4"):
                self.assertEqual(cpus.ffmpeg_threads(6), 4)

    def test_pools_mac_keep_old_caps(self):
        with _env(FRONTIER_CPUS="12"), mock.patch.object(cpus, "_platform", return_value="darwin"):
            self.assertEqual(cpus.pool("segments"), 6)           # min(6, max(2, 12 // 2)) as make_video.py had
            self.assertEqual(cpus.pool("browsers"), 4)           # MOTION_WORKERS default
            self.assertEqual(cpus.pool("cuts"), 3)
            self.assertEqual(cpus.pool("encode"), 4)
        with _env(FRONTIER_CPUS="4"), mock.patch.object(cpus, "_platform", return_value="darwin"):
            self.assertEqual(cpus.pool("segments"), 2)
            self.assertEqual(cpus.pool("cuts"), 1)

    def test_pools_pod_follow_quota(self):
        self._w("cpu.max", "1100000 100000\n")
        self._w("memory.max", str(30 * 1024 ** 3))
        with mock.patch.object(cpus, "_platform", return_value="linux"):
            self.assertEqual(cpus.pool("segments"), 5)            # 11 // FFMPEG_THREADS 2
            self.assertEqual(cpus.pool("browsers"), 5)            # min(8, 11 // 2, 30 GB // 2)
            self.assertEqual(cpus.pool("encode"), 3)
            with _env(FRONTIER_POOL_SEGMENTS="9"):
                self.assertEqual(cpus.pool("segments"), 9)
        with _env(FRONTIER_CPUS="32"), mock.patch.object(cpus, "_platform", return_value="linux"):
            self.assertEqual(cpus.pool("segments"), 16)           # no Mac cap of 6 on a big pod

    def test_detect_is_json(self):
        json.dumps(cpus.detect())


# ── guard: readings and room ─────────────────────────────────────────────────

SYSCTL_OUT = "48\ntotal = 6144.00M  used = 4910.94M  free = 1233.06M  (encrypted)\n"


class GuardReadingTests(_Tmp):
    def test_parse_swapusage(self):
        self.assertAlmostEqual(guard.parse_swapusage("total = 6144.00M  used = 4910.94M  free = 1233.06M"),
                               4910.94 / 1024, places=3)
        self.assertAlmostEqual(guard.parse_swapusage("used = 13.30G"), 13.3, places=3)
        self.assertAlmostEqual(guard.parse_swapusage("used = 0.00M"), 0.0)
        self.assertIsNone(guard.parse_swapusage("garbage"))
        self.assertIsNone(guard.parse_swapusage(""))

    def test_mac_mem(self):
        with mock.patch.object(guard, "_run", return_value=SYSCTL_OUT):
            level, swap = guard._mac_mem()
        self.assertEqual(level, 48)
        self.assertAlmostEqual(swap, 4.796, places=2)
        with mock.patch.object(guard, "_run", return_value=None):
            self.assertEqual(guard._mac_mem(), (None, None))

    def test_linux_mem_host_and_cgroup(self):
        meminfo = self.tmp / "meminfo"
        meminfo.write_text("MemTotal:       67108864 kB\nMemAvailable:   50331648 kB\n"
                           "SwapTotal:      0 kB\nSwapFree:       0 kB\n", encoding="utf-8")
        root = self.tmp / "cg"
        root.mkdir()
        with mock.patch.object(guard, "_MEMINFO", meminfo), \
                mock.patch.object(cpus, "_CGROUP_ROOT", root), \
                mock.patch.object(cpus, "_PROC_SELF_CGROUP", self.tmp / "none"):
            level, swap = guard._linux_mem()
            self.assertEqual(level, 75)                             # host: 48 of 64 GB available
            self.assertEqual(swap, 0.0)
            (root / "memory.max").write_text(str(8 * 1024 ** 3), encoding="utf-8")
            (root / "memory.current").write_text(str(int(7.5 * 1024 ** 3)), encoding="utf-8")
            (root / "memory.stat").write_text(f"anon 1\ninactive_file {int(0.5 * 1024 ** 3)}\n", encoding="utf-8")
            level, _ = guard._linux_mem()
            self.assertEqual(level, 12)                             # pod: 7 of 8 GB in use -> 12.5 % free

    def test_room_ok(self):
        good = {"level": 50, "swap_gb": 2.0, "disk_free_gb": 30.0, "source": "sysctl"}
        with _env(FRONTIER_FAST_ROOMGATE="1"):
            self.assertTrue(guard.room_ok(reading=good)[0])
            ok, why = guard.room_ok(reading=dict(good, level=20))
            self.assertFalse(ok)
            self.assertIn("memory level 20", why)
            ok, why = guard.room_ok(reading=dict(good, disk_free_gb=7.5))
            self.assertFalse(ok)
            self.assertIn("free disk 7.5", why)
            self.assertFalse(guard.room_ok(reading=dict(good, level=None))[0])   # unknown is not room
            self.assertTrue(guard.room_ok(reading=dict(good, level=None, source="none"))[0])
            self.assertTrue(guard.room_ok(min_level=10, min_disk_gb=5, reading=dict(good, level=11, disk_free_gb=6))[0])
        with _env(FRONTIER_FAST_ROOMGATE="0"):
            self.assertTrue(guard.room_ok(reading=dict(good, level=1, disk_free_gb=0.1))[0])

    def test_wait_for_room(self):
        said = []
        with _env(FRONTIER_FAST_ROOMGATE="1"), mock.patch.object(
                guard, "pressure", return_value={"level": 5, "swap_gb": 1.0, "disk_free_gb": 50.0, "source": "x"}):
            t0 = time.time()
            self.assertFalse(guard.wait_for_room("stage 3", max_wait_s=0.3, poll_s=0.05, job_dir=self.tmp,
                                                 say=said.append))
            self.assertLess(time.time() - t0, 5)
        self.assertTrue(any("waiting for room before stage 3" in s for s in said))
        self.assertTrue(any("going on anyway" in s for s in said))
        ev = speedlog.read(self.tmp, speedlog.EVENTS)
        self.assertEqual(ev[-1]["kind"], "room_wait")
        with _env(FRONTIER_FAST_ROOMGATE="1"), mock.patch.object(
                guard, "pressure", return_value={"level": 60, "swap_gb": 1.0, "disk_free_gb": 50.0, "source": "x"}):
            self.assertTrue(guard.wait_for_room("stage 4", max_wait_s=0.3, poll_s=0.05, say=said.append))

    def test_pressure_shape(self):
        with mock.patch.object(guard, "_mem_reader", return_value=(40, 3.0, "sysctl")):
            r = guard.pressure(self.tmp)
        for k in ("level", "swap_gb", "disk_free_gb", "source", "platform"):
            self.assertIn(k, r)
        self.assertEqual(r["level"], 40)
        self.assertIsInstance(r["disk_free_gb"], float)

    def test_free_gb_missing_path_uses_parent(self):
        self.assertIsNotNone(guard._free_gb(self.tmp / "not" / "yet" / "made"))


# ── guard: the watchdog rules (fake machine) ─────────────────────────────────

ROOT = 100
TABLE = {
    ROOT: (1, 50000, "S", "/usr/bin/python3"),
    101: (ROOT, 20000, "S", "/usr/bin/python3"),                                   # a worker child (not heavy)
    102: (101, 300000, "S", "/opt/homebrew/bin/ffmpeg"),
    103: (ROOT, 400000, "S", "/x/chrome-headless-shell"),
    104: (103, 600000, "S", "/x/Chromium Helper (Renderer).app/Contents/MacOS/Chromium Helper (Renderer)"),
    105: (1, 999999, "S", "/opt/homebrew/bin/ffmpeg"),                              # another session's: never ours
}


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _r(level=50, swap=2.0, disk=30.0):
    return {"level": level, "swap_gb": swap, "disk_free_gb": disk, "source": "test"}


class WatchdogRuleTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.sent = []
        self.table = dict(TABLE)
        self.clock = _Clock()
        self.said = []
        self.wd = guard.Watchdog(self.tmp, "test", root_pid=ROOT, reader=lambda: _r(),
                                 table=lambda: self.table, send=lambda p, s: self.sent.append((p, s)) or True,
                                 clock=self.clock, cfg={"resume_gap_s": 10, "swap_window_s": 60, "settle_s": 0},
                                 patterns=guard._heavy_patterns(), say=self.said.append, exclude=lambda: set())

    def stops(self):
        return sorted(p for p, s in self.sent if s == signal.SIGSTOP)

    def conts(self):
        return [p for p, s in self.sent if s == signal.SIGCONT]

    def test_units(self):
        units = guard.heavy_units(self.table, ROOT, guard._heavy_patterns())
        self.assertEqual(sorted(units), [102, 103])
        self.assertEqual(sorted(units[103]), [103, 104])

    def test_quiet_when_healthy(self):
        self.assertEqual(self.wd.tick(_r(50)), "ok")
        self.assertEqual(self.wd.tick(_r(20)), "ok")          # between the thresholds: nothing to do
        self.assertEqual(self.sent, [])

    @unittest.skipUnless(POSIX, "SIGSTOP")
    def test_pause_then_resume_one_group_at_a_time(self):
        self.wd.cfg["soft_keep"] = 0                            # FRONTIER_WATCHDOG_SOFT_KEEP=0: everything waits
        self.assertEqual(self.wd.tick(_r(12)), "pause")
        self.assertEqual(self.stops(), [102, 103, 104])        # never 105, never the python processes
        self.assertTrue(any("paused 2 heavy process group" in s for s in self.said))
        self.assertEqual(self.wd.tick(_r(12)), "hold")         # nothing new to stop
        self.assertEqual(self.wd.tick(_r(None)), "hold")       # unknown reading: never resume
        self.assertEqual(self.wd.tick(_r(30)), "hold")         # below 35
        self.assertEqual(self.wd.tick(_r(40, disk=5.0)), "hold")   # disk below the resume margin
        self.assertEqual(self.conts(), [])
        self.clock.t += 1
        self.assertEqual(self.wd.tick(_r(40)), "resume")
        self.assertEqual(self.conts(), [102])                   # smallest group first
        self.assertEqual(self.wd.tick(_r(40)), "wait")          # 10 s between resumes
        self.clock.t += 11
        self.assertEqual(self.wd.tick(_r(40)), "resume")
        self.assertEqual(sorted(self.conts()), [102, 103, 104])
        self.assertEqual(self.wd.tick(_r(40)), "ok")
        ev = [e["kind"] for e in speedlog.read(self.tmp, speedlog.EVENTS)]
        self.assertEqual(ev.count("guard_pause"), 1)
        self.assertEqual(ev.count("guard_resume"), 2)

    @unittest.skipUnless(POSIX, "SIGSTOP")
    def test_swap_growth_pauses_only_when_memory_is_low(self):
        self.assertEqual(self.wd.tick(_r(22, swap=5.0)), "ok")
        self.clock.t += 30
        self.assertEqual(self.wd.tick(_r(40, swap=6.5)), "ok")  # growing but level is fine
        self.clock.t += 10
        self.assertEqual(self.wd.tick(_r(22, swap=6.6)), "pause")   # +1.6 GB within 60 s at level 22
        self.clock.t += 20
        self.assertEqual(self.wd.tick(_r(40, swap=6.7)), "hold")    # still growing over the window
        self.clock.t += 120
        self.assertEqual(self.wd.tick(_r(40, swap=6.7)), "resume")
        self.clock.t += 20
        self.assertEqual(self.wd.tick(_r(40, swap=None)), "hold")   # swap unreadable: not healthy

    @unittest.skipUnless(POSIX, "SIGSTOP")
    def test_low_disk_pauses(self):
        self.assertEqual(self.wd.tick(_r(60, disk=3.5)), "pause")
        self.assertEqual(self.wd.tick(_r(60, disk=None)), "hold")

    @unittest.skipUnless(POSIX, "SIGSTOP")
    def test_new_children_are_stopped_too_and_reused_pid_is_not_resumed(self):
        self.wd.tick(_r(10))
        self.table[106] = (103, 1000, "S", "/x/Chromium Helper (GPU)")
        self.wd.tick(_r(10))
        self.assertIn(106, self.stops())
        self.table[102] = (1, 100, "S", "/bin/zsh")               # ffmpeg 102 died; the pid now belongs to a shell
        self.clock.t += 20
        self.wd.tick(_r(50))
        self.assertNotIn(102, self.conts())

    @unittest.skipUnless(POSIX, "SIGSTOP")
    def test_stop_resumes_everything(self):
        self.wd.tick(_r(10))
        self.wd.stop()
        self.assertEqual(sorted(self.conts()), [102, 103, 104])
        self.assertEqual(self.wd.paused, {})

    def test_nothing_to_pause_says_so_once(self):
        self.table = {ROOT: TABLE[ROOT]}
        self.assertEqual(self.wd.tick(_r(10)), "hold")
        self.assertEqual(self.wd.tick(_r(10)), "hold")
        self.assertEqual(sum("no heavy process" in s for s in self.said), 1)


@unittest.skipUnless(POSIX, "SIGSTOP / ps")
class WatchdogRealSignalTests(_Tmp):
    def test_real_child_is_stopped_and_resumed(self):
        child = subprocess.Popen(["sleep", "30"])
        try:
            readings = [_r(10, swap=1.0, disk=50.0)]
            wd = guard.Watchdog(self.tmp, "real", reader=lambda: readings[-1], patterns=["sleep"],
                                cfg={"resume_gap_s": 0, "settle_s": 0}, say=lambda s: None)

            def stat():
                return subprocess.run(["ps", "-o", "stat=", "-p", str(child.pid)], capture_output=True,
                                      text=True, encoding="utf-8").stdout.strip()
            self.assertEqual(wd.tick(), "pause")
            time.sleep(0.2)
            self.assertIn("T", stat())
            readings.append(_r(60, swap=1.0, disk=50.0))
            self.assertEqual(wd.tick(), "resume")
            time.sleep(0.2)
            self.assertNotIn("T", stat())
        finally:
            child.kill()
            child.wait()


class StartWatchdogTests(_Tmp):
    def test_switch_off_and_refcount(self):
        with _env(FRONTIER_FAST_WATCHDOG="0"):
            w = guard.start_watchdog(self.tmp, "x")
            self.assertFalse(w.active)
            w.stop()
        if not POSIX:
            return
        with _env(FRONTIER_FAST_WATCHDOG="1", FRONTIER_WATCHDOG_POLL_S="0.2", FRONTIER_WATCHDOG_HEAVY="nothing-here"), \
                redirect_stdout(io.StringIO()):
            a = guard.start_watchdog(self.tmp, "a")
            b = guard.start_watchdog(self.tmp, "b")
            self.assertTrue(a.active)
            self.assertIs(a._wd, b._wd)
            a.stop()
            self.assertIsNotNone(guard._ACTIVE)
            b.stop()
            b.stop()                                             # twice is fine
            self.assertIsNone(guard._ACTIVE)


# ── guard: heavy lock ─────────────────────────────────────────────────────────

_HOLDER = r"""
import fcntl, sys, time
f = open(sys.argv[1], "a+")
fcntl.flock(f, fcntl.LOCK_EX)
f.seek(0); f.truncate(); f.write("other render pid 999999 since 00:00:00\n"); f.flush()
print("locked", flush=True)
time.sleep(float(sys.argv[2]))
"""


class HeavyLockTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.lock = self.tmp / "heavy.lock"
        self.env = _env(FRONTIER_RENDER_LOCK=str(self.lock), FRONTIER_FAST_HEAVYLOCK="1", FRONTIER_HEAVY_SLOTS="1",
                        FRONTIER_FAST_ROOMGATE="0")
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def test_acquire_release_and_reentry(self):
        said = []
        with guard.heavy_lock("final mux", say=said.append, room=False):
            text = self.lock.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("heavy:final mux pid %d" % os.getpid()))
            with guard.heavy_lock("inner", say=said.append, room=False):     # same thread: no deadlock
                pass
        self.assertEqual(self.lock.read_text(encoding="utf-8"), "")
        self.assertEqual(said, [])

    @unittest.skipUnless(POSIX, "fcntl")
    def test_other_process_holder_times_out_and_goes_on(self):
        p = subprocess.Popen([sys.executable, "-c", _HOLDER, str(self.lock), "6"], stdout=subprocess.PIPE,
                             text=True, encoding="utf-8")
        try:
            self.assertEqual(p.stdout.readline().strip(), "locked")
            said = []
            t0 = time.time()
            with guard.heavy_lock("final mux", wait_s=0.5, job_dir=self.tmp, say=said.append, room=False):
                pass
            self.assertLess(time.time() - t0, 5)
            self.assertTrue(any("waiting for another whole-film pass" in s for s in said))
            self.assertTrue(any("goes on without it" in s for s in said))
            ev = speedlog.read(self.tmp, speedlog.EVENTS)
            self.assertEqual(ev[-1]["kind"], "heavy_lock_wait")
            self.assertFalse(ev[-1]["locked"])
        finally:
            p.kill()
            p.wait()
            p.stdout.close()

    @unittest.skipUnless(POSIX, "fcntl")
    def test_waits_then_gets_it_when_released(self):
        p = subprocess.Popen([sys.executable, "-c", _HOLDER, str(self.lock), "1"], stdout=subprocess.PIPE,
                             text=True, encoding="utf-8")
        try:
            self.assertEqual(p.stdout.readline().strip(), "locked")
            with guard.heavy_lock("final mux", wait_s=30, say=lambda s: None, room=False):
                self.assertIn("heavy:final mux", self.lock.read_text(encoding="utf-8"))
        finally:
            p.kill()
            p.wait()
            p.stdout.close()

    @unittest.skipUnless(POSIX, "fcntl")
    def test_lock_held_by_this_render_outside_heavy_lock_does_not_deadlock(self):
        import fcntl
        fh = open(self.lock, "a+")
        fcntl.flock(fh, fcntl.LOCK_EX)                          # e.g. timeline.render_lock on FRONTIER_RENDER_LOCK
        fh.seek(0)
        fh.truncate()
        fh.write(f"frontier timeline pid {os.getpid()} since 12:00:00\n")
        fh.flush()
        try:
            said = []
            t0 = time.time()
            with guard.heavy_lock("final mux", wait_s=60, say=said.append, room=False):
                pass
            self.assertLess(time.time() - t0, 3)
            self.assertTrue(any("goes on inside it" in s for s in said))
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
            fh.close()

    def test_held_by_us(self):
        self.assertTrue(guard._held_by_us(f"x pid {os.getppid()} since 1"))
        self.assertTrue(guard._held_by_us(f"frontier timeline pid {os.getpid()} since 1"))
        self.assertFalse(guard._held_by_us(f"heavy:mux pid {os.getpid()} tid 1 since 1"))
        self.assertFalse(guard._held_by_us("x pid 1 since 1"))
        self.assertFalse(guard._held_by_us(""))

    def test_switch_off(self):
        with _env(FRONTIER_FAST_HEAVYLOCK="0"):
            with guard.heavy_lock("x", room=False):
                pass
        self.assertFalse(self.lock.exists())

    @unittest.skipUnless(POSIX, "fcntl")
    def test_two_slots(self):
        p = subprocess.Popen([sys.executable, "-c", _HOLDER, str(self.lock), "6"], stdout=subprocess.PIPE,
                             text=True, encoding="utf-8")
        try:
            self.assertEqual(p.stdout.readline().strip(), "locked")
            with _env(FRONTIER_HEAVY_SLOTS="2"):
                t0 = time.time()
                with guard.heavy_lock("chunk 2", wait_s=30, say=lambda s: None, room=False):
                    self.assertIn("heavy:chunk 2", Path(str(self.lock) + ".2").read_text(encoding="utf-8"))
                self.assertLess(time.time() - t0, 2)
        finally:
            p.kill()
            p.wait()
            p.stdout.close()


# ── power ─────────────────────────────────────────────────────────────────────

BATT_AC = "Now drawing from 'AC Power'\n -InternalBattery-0 (id=22413411)\t100%; charged; 0:00 remaining present: true\n"
BATT_BAT = ("Now drawing from 'Battery Power'\n -InternalBattery-0 (id=22413411)\t31%; discharging; 2:10 remaining "
            "present: true\n")
BATT_DESKTOP = "Now drawing from 'AC Power'\n"
IOREG_OPEN = '+-o IOPMrootDomain  <class IOPMrootDomain>\n  |   "AppleClamshellCausesSleep" = Yes\n  |   "AppleClamshellState" = No\n'
IOREG_CLOSED = IOREG_OPEN.replace('"AppleClamshellState" = No', '"AppleClamshellState" = Yes')
PMSET_G = ("System-wide power settings:\nCurrently in use:\n standby              1\n sleep                1 "
           "(sleep prevented by powerd)\n hibernatemode        3\n")
PMSET_G_INSOMNIA = "System-wide power settings:\n SleepDisabled\t\t1\nCurrently in use:\n standby              1\n"


class PowerTests(unittest.TestCase):
    def test_parse_batt(self):
        s = power.parse_pmset_batt(BATT_AC)
        self.assertEqual((s["on_ac"], s["battery_pct"], s["has_battery"]), (True, 100, True))
        s = power.parse_pmset_batt(BATT_BAT)
        self.assertEqual((s["on_ac"], s["battery_pct"], s["charging"]), (False, 31, False))
        s = power.parse_pmset_batt(BATT_DESKTOP)
        self.assertEqual((s["on_ac"], s["has_battery"], s["battery_pct"]), (True, False, None))
        self.assertIsNone(power.parse_pmset_batt(None)["on_ac"])

    def test_parse_lid_and_sleep(self):
        self.assertIs(power.parse_clamshell(IOREG_OPEN), False)
        self.assertIs(power.parse_clamshell(IOREG_CLOSED), True)
        self.assertIsNone(power.parse_clamshell(""))
        self.assertIs(power.parse_sleep_disabled(PMSET_G), False)
        self.assertIs(power.parse_sleep_disabled(PMSET_G_INSOMNIA), True)
        self.assertIs(power.parse_sleep_disabled(" SleepDisabled 0\n"), False)
        self.assertIsNone(power.parse_sleep_disabled(None))

    def test_mac_state_from_commands(self):
        outs = {("pmset", "-g", "batt"): BATT_BAT, ("pmset", "-g"): PMSET_G_INSOMNIA,
                ("ioreg", "-r", "-k", "AppleClamshellState", "-d", "4"): IOREG_CLOSED}
        with mock.patch.object(power, "_run", side_effect=lambda cmd, timeout=5.0: outs.get(tuple(cmd))):
            s = power._mac_state()
        self.assertEqual((s["on_ac"], s["battery_pct"], s["lid_closed"], s["sleep_disabled"]), (False, 31, True, True))

    def _st(self, **kv):
        base = {"platform": "darwin", "on_ac": True, "battery_pct": 100, "has_battery": True, "lid_closed": False,
                "sleep_disabled": False}
        base.update(kv)
        return base

    def test_warnings(self):
        with _env(FRONTIER_FAST_POWERWARN="1"):
            w = power.warning(40, self._st(on_ac=False, battery_pct=31))
            self.assertIn("on battery (31 %)", w)
            self.assertIn("Insomnia", w)
            self.assertIn("render farm", w)
            self.assertIn("about 40 more minutes", w)
            self.assertIsNone(power.warning(40, self._st(on_ac=False, battery_pct=80, sleep_disabled=True)))
            self.assertIn("battery runs out", power.warning(40, self._st(on_ac=False, battery_pct=15,
                                                                         sleep_disabled=True)))
            self.assertIn("Closing the lid", power.warning(150, self._st()))
            self.assertIn("2.5 more hours", power.warning(150, self._st()))
            self.assertIsNone(power.warning(40, self._st(sleep_disabled=True)))
            self.assertIsNone(power.warning(40, self._st(has_battery=False, battery_pct=None)))
            self.assertIn("battery", power.warning(None, self._st(platform="win32", on_ac=False, battery_pct=50)))
            self.assertIsNone(power.warning(None, self._st(platform="win32", on_ac=True)))
            self.assertIsNone(power.warning(None, self._st(platform="linux", on_ac=False)))
        with _env(FRONTIER_FAST_POWERWARN="0"):
            self.assertIsNone(power.warning(40, self._st(on_ac=False, battery_pct=5)))

    def test_keep_awake(self):
        with _env(FRONTIER_FAST_KEEPAWAKE="0"):
            h = power.keep_awake()
            self.assertFalse(h.active)
            h.stop()
        if sys.platform != "darwin":
            return
        fake = mock.MagicMock()
        fake.poll.return_value = None
        with _env(FRONTIER_FAST_KEEPAWAKE="1"), mock.patch.object(power.subprocess, "Popen",
                                                                 return_value=fake) as popen, \
                redirect_stdout(io.StringIO()) as out:
            h = power.keep_awake(4242)
            self.assertEqual(popen.call_args[0][0], ["caffeinate", "-i", "-m", "-w", "4242"])
            self.assertTrue(h.active)
            self.assertIn("caffeinate -i", out.getvalue())
            h.stop()
            h.stop()
        fake.terminate.assert_called_once()

    def test_state_has_contract_keys(self):
        with mock.patch.object(power, "_run", return_value=None):
            s = power.state()
        for k in ("on_ac", "battery_pct", "lid_closed", "sleep_disabled", "platform"):
            self.assertIn(k, s)



# ── F9: the pipelined job queue (guard helpers, app.py queue with fake jobs, the real child entry) ────────────────

_MARKS = ["=== 1/3  Script (Claude) ===",
          "=== 2/3  Voiceover + YouTube footage — in parallel ===  [0:41]",
          "=== 3/4  Graphics (Claude designs the scenes, Chromium renders them) ===  [61:02]",
          "=== 3/4  Scenes (maps, headlines, real photos and objects) ===",
          "=== 3/3  Mindmap-only (per-minute maps, screen-recording style) + assemble ===",
          "=== 4/4  Assemble the video (ffmpeg) ===  [70:13]",
          "=== 3/3  Assemble video (ffmpeg — dust + vignette + light leak) ===",
          "=== DONE -> /x/video.mp4 ==="]


class PipelineHelperTests(_Tmp):
    def test_stage_of_reads_make_video_markers(self):
        got = [guard.stage_of(m) for m in _MARKS]
        self.assertEqual(got, [None, None, "graphics", "graphics", "graphics", "assembly", "assembly", None])
        self.assertIsNone(guard.stage_of("  building maps while the footage is cut..."))
        self.assertIsNone(guard.stage_of(None))

    def test_later_stage_never_goes_back(self):
        self.assertEqual(guard.later_stage(None, "graphics"), "graphics")
        self.assertEqual(guard.later_stage("graphics", "assembly"), "assembly")
        self.assertEqual(guard.later_stage("assembly", "graphics"), "assembly")
        self.assertEqual(guard.later_stage("assembly", None), "assembly")

    def test_switches(self):
        with _env(FRONTIER_FAST_PIPELINE_QUEUE=""), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FRONTIER_FAST_PIPELINE_QUEUE", None)
            os.environ.pop("FRONTIER_PIPELINE_QUEUE_AT", None)
            self.assertFalse(guard.pipeline_on())                # OFF by default until measured
            self.assertEqual(guard.pipeline_at(), "assembly")
        with _env(FRONTIER_FAST_PIPELINE_QUEUE="1", FRONTIER_PIPELINE_QUEUE_AT="graphics"):
            self.assertTrue(guard.pipeline_on())
            self.assertEqual(guard.pipeline_at(), "graphics")
        with _env(FRONTIER_FAST_PIPELINE_QUEUE="0"):
            self.assertFalse(guard.pipeline_on())

    def test_early_block_rules(self):
        cur = {"stage": "assembly", "title": "A"}
        nxt = {"slug": "b", "title": "B", "steps": ["video"]}
        self.assertEqual(guard.early_block("a", cur, nxt, {}, at="assembly"), "")
        self.assertIn("assembly stage", guard.early_block("a", dict(cur, stage="graphics"), nxt, {}, at="assembly"))
        self.assertEqual(guard.early_block("a", dict(cur, stage="graphics"), nxt, {}, at="graphics"), "")
        self.assertIn("not reached", guard.early_block("a", dict(cur, stage=None), nxt, {}, at="graphics"))
        self.assertTrue(guard.early_block("", cur, nxt, {}))
        self.assertTrue(guard.early_block("a", dict(cur, done=True), nxt, {}))
        self.assertTrue(guard.early_block("a", dict(cur, timeline=True), nxt, {}))
        self.assertTrue(guard.early_block("a", dict(cur, shorts=True), nxt, {}))
        self.assertTrue(guard.early_block("a", dict(cur, threed=True), nxt, {}))
        self.assertTrue(guard.early_block("a", cur, dict(nxt, timeline=True), {}))
        self.assertTrue(guard.early_block("a", cur, dict(nxt, kind="shorts"), {}))
        self.assertTrue(guard.early_block("a", cur, nxt, {"threed": True}))
        self.assertTrue(guard.early_block("a", cur, dict(nxt, slug="a"), {}))
        self.assertTrue(guard.early_block("a", cur, None, {}))

    def test_other_runners(self):
        me = os.getpid()
        ps = (f"{me} /usr/bin/python3 app.py b-video-slug\n"
              "  4242 /usr/bin/python3 run_job.py --slug b-video-slug\n"
              "  4243 ffmpeg -i /out/a-video/seg_001.mp4\n"
              "  junk line\n")
        got = guard.other_runners(["b-video-slug", "/out/b-video-slug", "abc"], text=ps)
        self.assertEqual([p for p, _ in got], [4242])
        self.assertEqual(guard.other_runners(["short"], text=ps), [])
        self.assertEqual(guard.other_runners([], text=ps), [])

    def test_pipeline_room_is_stricter(self):
        reading = {"level": 30.0, "swap_gb": 1.0, "disk_free_gb": 25.0, "source": "test"}
        with _env(FRONTIER_FAST_ROOMGATE="1", FRONTIER_PIPELINE_MIN_LEVEL=None, FRONTIER_PIPELINE_MIN_DISK_GB=None):
            os.environ.pop("FRONTIER_PIPELINE_MIN_LEVEL", None)
            os.environ.pop("FRONTIER_PIPELINE_MIN_DISK_GB", None)
            self.assertTrue(guard.room_ok(reading=reading)[0])        # enough for one step...
            ok, why = guard.pipeline_room(reading=reading)            # ...not for a whole second video
            self.assertFalse(ok)
            self.assertIn("35", why)
            ok, why = guard.pipeline_room(reading=dict(reading, level=50.0, disk_free_gb=15.0))
            self.assertFalse(ok)
            self.assertIn("20", why)
            self.assertTrue(guard.pipeline_room(reading=dict(reading, level=50.0))[0])

    def test_queue_parent_lock_is_not_ours(self):
        parent = os.getppid()
        with _env(FRONTIER_QUEUE_PARENT=None):
            os.environ.pop("FRONTIER_QUEUE_PARENT", None)
            self.assertTrue(guard._held_by_us(f"heavy: final mux pid {parent}"))
        with _env(FRONTIER_QUEUE_PARENT=str(parent)):
            self.assertFalse(guard._held_by_us(f"heavy: final mux pid {parent}"))
            self.assertFalse(guard._held_by_us(f"timeline render pid {parent}"))

    def test_gate(self):
        g = guard.Gate(self.tmp / "go", poll_s=0.01)
        self.assertFalse(g.is_open())
        (self.tmp / "go").touch()
        self.assertTrue(g.is_open())
        self.assertTrue(g.wait())
        if POSIX:
            lost = guard.Gate(self.tmp / "never", parent_pid=os.getppid() + 100000, poll_s=0.01)
            self.assertTrue(lost.orphaned())
            self.assertFalse(lost.wait())                         # the app is gone: stop, never sit there
        self.assertIsNone(guard.watch_parent(0))


class EarlyRunProcessTests(_Tmp):
    def test_start_failure_is_an_error(self):
        ends = []
        run = guard.EarlyRun("b", {"slug": "b"}, [str(self.tmp / "no-such-python")], on_exit=ends.append)
        self.assertFalse(run.start())
        self.assertEqual(run.wait(1)["state"], "error")
        self.assertEqual(ends, [run])
        run.cleanup()
        self.assertFalse(run.dir.exists())

    def test_exit_without_state(self):
        texts, ends = [], []
        run = guard.EarlyRun("b", {"slug": "b"}, [sys.executable, "-c", "import sys; print('hello'); sys.exit(2)"],
                             on_text=texts.append, on_exit=ends.append)
        self.assertTrue(run.start())
        res = run.wait(30)
        self.assertEqual(res["state"], "error")
        self.assertIn("exit code 2", res["error"])
        self.assertEqual(texts, ["hello"])
        self.assertEqual(ends, [run])
        run.cleanup()


_APP_DEPS = ("avatar", "make_video", "motion", "features", "styles", "timeline", "voices", "studio_api", "shorts_api")


def _load_app(tmp: Path):
    """app.py with every heavy module stubbed. Never the real make_video here: importing it loads .env and probes
    FRONTIER_OUTPUT (an external drive)."""
    import importlib.util
    import flask  # noqa: F401 - imported before the patch so it stays in sys.modules
    mv = mock.MagicMock(name="make_video")
    mv.OUTPUT_ROOT = tmp / "out"
    mv.job_dir.side_effect = lambda title, style="": tmp / "out" / (style or "x") / "_work" / \
        title.lower().replace(" ", "-")
    stubs = {n: mock.MagicMock(name=n) for n in _APP_DEPS}
    stubs["make_video"] = mv
    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("frontier_app_under_test", str(HERE / "app.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    mod.EXT_RUNS = tmp / "no_external_runs"
    return mod


class _FakeRun:
    """Stands in for guard.EarlyRun: no process, records what the queue asked of it."""
    made = []
    order = []                                                   # slugs in the order their gates were opened

    def __init__(self, slug, spec, cmd, cwd=None, env=None, on_line=None, on_text=None, on_exit=None):
        self.slug, self.spec, self.cmd, self.on_line, self.on_exit = slug, spec, cmd, on_line, on_exit
        self.events, self.result, self.cleaned = [], None, False
        self.waiting = False                                     # True = its script, voice and footage are done
        self.proc = mock.MagicMock(pid=50000 + len(_FakeRun.made))
        _FakeRun.made.append(self)

    def start(self):
        self.events.append("start")
        return True

    def open_gate(self):
        self.events.append("gate")
        _FakeRun.order.append(self.slug)
        return True

    def wait(self, timeout=None):
        self.events.append("wait")
        if self.result is None:
            self.result = {"state": "done", "error": None}
        return self.result

    def stop(self):
        self.events.append("stop")

    def cleanup(self):
        self.cleaned = True


class PipelineQueueTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.app = _load_app(self.tmp)
        _FakeRun.made = []

    def _two_jobs(self, stage="assembly", **nxt_extra):
        a = self.app
        a.JOBS["a-video"] = {"lines": [], "state": "running", "title": "A video", "style": "s", "stage": stage,
                             "folder": str(self.tmp / "out" / "s" / "_work" / "a-video"), "done": False}
        a.RUNNING["slug"] = "a-video"
        spec = dict({"slug": "b-video", "title": "B video", "style": "s", "steps": ["video"], "minutes": 20},
                    **nxt_extra)
        a.JOBS["b-video"] = {"lines": [], "state": "queued", "title": "B video", "threed": False}
        a.QUEUE.append(spec)
        return spec

    def _tick(self, room=(True, "memory level 60 %, 30 GB free"), runners=(), others=(), **env):
        env.setdefault("FRONTIER_FAST_PIPELINE_QUEUE", "1")
        out = io.StringIO()
        with _env(**env), mock.patch.object(guard, "EarlyRun", _FakeRun), \
                mock.patch.object(guard, "pipeline_room", return_value=room), \
                mock.patch.object(guard, "other_renders", return_value=list(others)), \
                mock.patch.object(guard, "other_runners", return_value=list(runners)), redirect_stdout(out):
            got = self.app._pipeline_tick()
        return got, out.getvalue()

    def test_off_by_default_changes_nothing(self):
        self._two_jobs()
        os.environ.pop("FRONTIER_FAST_PIPELINE_QUEUE", None)
        got, _ = self._tick(FRONTIER_FAST_PIPELINE_QUEUE="0")
        self.assertEqual(got, "")
        self.assertEqual(len(self.app.QUEUE), 1)
        self.assertIsNone(self.app.EARLY["run"])
        self.assertEqual(_FakeRun.made, [])

    def test_waits_for_the_assembly_stage(self):
        self._two_jobs(stage="graphics")
        self.assertEqual(self._tick(FRONTIER_PIPELINE_QUEUE_AT="assembly")[0], "")
        self.assertEqual(len(self.app.QUEUE), 1)
        self.assertEqual(self._tick(FRONTIER_PIPELINE_QUEUE_AT="graphics")[0], "b-video")

    def test_starts_the_next_video_early(self):
        self._two_jobs()
        got, out = self._tick(FRONTIER_PIPELINE_QUEUE_AT="assembly")
        a = self.app
        self.assertEqual(got, "b-video")
        self.assertEqual(a.QUEUE, [])
        run = a.EARLY["run"]
        self.assertIs(run, _FakeRun.made[0])
        self.assertEqual(run.events, ["start"])
        self.assertIn("--queue-child", run.cmd)
        self.assertEqual(a.RUNNING["slug"], "a-video")             # the running video stays the running one
        b = a.JOBS["b-video"]
        self.assertEqual((b["state"], b["early"], b["done"]), ("running", True, False))
        self.assertTrue(b["folder"].endswith("b-video"))
        self.assertIn("pipelined queue", b["lines"][-1])
        self.assertIn("pipelined queue", out)
        self.assertEqual(self._tick()[0], "")                      # one early video at a time
        self.assertEqual(a._tl_busy("b-video"), "running")         # the timeline editor leaves it alone
        rows = a.app.test_client().get("/api/queue").get_json()
        self.assertEqual([(r["slug"], r["state"], bool(r.get("early"))) for r in rows["jobs"]],
                         [("a-video", "running", False), ("b-video", "running", True)])
        self.assertTrue(rows["busy"])
        run.on_line("=== 2/3  Voiceover + YouTube footage — in parallel ===")
        self.assertIn("2/3", a.JOBS["b-video"]["lines"][-1])

    def test_no_room_keeps_it_queued(self):
        self._two_jobs()
        got, out = self._tick(room=(False, "free disk 9.0 GB < 20 GB"))
        self.assertEqual(got, "")
        self.assertEqual(len(self.app.QUEUE), 1)
        self.assertIsNone(self.app.EARLY["run"])
        self.assertIn("not enough room", out)

    def test_same_folder_or_other_runner_never(self):
        self._two_jobs()
        self.app.JOBS["a-video"]["folder"] = str(self.tmp / "out" / "s" / "_work" / "b-video")
        self.assertEqual(self._tick()[0], "")
        self.app.JOBS["a-video"]["folder"] = str(self.tmp / "out" / "s" / "_work" / "a-video")
        self.app._PIPE["said"].clear()
        got, out = self._tick(runners=[(4242, "python run_job.py b-video")])
        self.assertEqual(got, "")
        self.assertIn("4242", out)
        self.assertEqual(len(self.app.QUEUE), 1)
        self.assertEqual(_FakeRun.made, [])

    def test_never_beside_3d_timeline_or_shorts(self):
        self._two_jobs()
        self.app.JOBS["b-video"]["threed"] = True
        self.assertEqual(self._tick()[0], "")
        self.app.JOBS["b-video"]["threed"] = False
        self.app.QUEUE[0]["timeline"] = True
        self.assertEqual(self._tick()[0], "")
        self.app.QUEUE[0].pop("timeline")
        self.app.JOBS["a-video"]["shorts"] = True
        self.assertEqual(self._tick()[0], "")
        self.assertEqual(_FakeRun.made, [])

    def test_dispatcher_promotes_the_early_video(self):
        a = self.app
        self._two_jobs()
        self._tick()
        run = a.EARLY["run"]
        ran = []
        a.QUEUE.append({"slug": "c-video", "title": "C video", "steps": ["video"]})
        a._run_spec = lambda spec, line_hook=None: (ran.append((spec["slug"], list(a.HISTORY))),
                                                     a.HISTORY.append(spec["slug"]),
                                                     a.RUNNING.update(slug=None))
        with a.LOCK:
            a.RUNNING["slug"] = None                                 # the video ahead of it is done
            a.HISTORY.append("a-video")
        t = threading.Thread(target=a._dispatcher, daemon=True)
        t.start()
        deadline = time.time() + 10
        while time.time() < deadline and not ran:
            time.sleep(0.05)
        self.assertEqual(run.events, ["start", "gate", "wait"])     # gate first, then it runs on to the end
        self.assertTrue(run.cleaned)
        self.assertEqual(a.JOBS["b-video"]["state"], "done")
        self.assertTrue(a.JOBS["b-video"]["done"])
        self.assertIsNone(a.EARLY["run"])
        self.assertEqual(ran, [("c-video", ["a-video", "b-video"])])  # the next one only after it

    def test_early_video_that_ends_alone_leaves_the_queue(self):
        a = self.app
        self._two_jobs()
        self._tick()
        run = a.EARLY["run"]
        run.result = {"state": "error", "error": "no footage"}
        a._early_ended(run)
        a._early_ended(run)                                          # twice is harmless
        self.assertIsNone(a.EARLY["run"])
        self.assertEqual(a.RUNNING["slug"], "a-video")
        self.assertEqual(a.HISTORY, ["b-video"])
        b = a.JOBS["b-video"]
        self.assertEqual((b["state"], b["error"], b["done"]), ("error", "no footage", True))
        self.assertEqual(b["lines"][-1], "ERROR: no footage")
        self.assertTrue(run.cleaned)

    def test_never_beside_another_render_on_this_computer(self):
        # F9 never starts a second video while something else renders on this computer (review fix)
        self._two_jobs()
        got, out = self._tick(others=[{"pid": 777, "label": "cli render", "job": "/x"}])
        self.assertEqual(got, "")
        self.assertIn("another render runs on this computer", out)
        self.app._PIPE["said"].clear()
        with mock.patch.object(self.app, "_ext_rows", return_value=[{"slug": "x", "title": "X", "state": "running"}]):
            got, out = self._tick()
        self.assertEqual(got, "")
        self.assertIn("outside the app", out)
        self.assertEqual(_FakeRun.made, [])
        self.assertEqual(self._tick()[0], "b-video")                   # nothing else: it starts

    def test_sink_tracks_the_stage_and_feeds_the_hook(self):
        a = self.app
        lines = [_MARKS[2], "  graphics 3/40", _MARKS[5], "final render 10 %"]
        a.timeline.render.side_effect = lambda mv, job, sink=None: [sink(x) for x in lines]
        a.RUNNING["slug"] = "t-video"
        got = []
        a._run_spec({"slug": "t-video", "title": "T", "steps": ["video"], "timeline": True, "job": str(self.tmp)},
                    line_hook=got.append)
        self.assertEqual(got, lines)
        self.assertEqual(a.JOBS["t-video"]["stage"], "assembly")
        self.assertEqual(a.JOBS["t-video"]["state"], "done")
        self.assertIsNone(a.RUNNING["slug"])


class PipelineSlotsTests(_Tmp):
    """FRONTIER_PIPELINE_SLOTS and FRONTIER_PIPELINE_QUEUE_AT=start: several queued videos gather early at once."""

    def setUp(self):
        super().setUp()
        self.app = _load_app(self.tmp)
        _FakeRun.made, _FakeRun.order = [], []

    def _jobs(self, stage=None, queued=("b", "c", "d")):
        a = self.app
        a.JOBS["a-video"] = {"lines": [], "state": "running", "title": "A video", "style": "s", "stage": stage,
                             "folder": str(self.tmp / "out" / "s" / "_work" / "a-video"), "done": False}
        a.RUNNING["slug"] = "a-video"
        for k in queued:
            a.JOBS[f"{k}-video"] = {"lines": [], "state": "queued", "title": f"{k.upper()} video", "threed": False}
            a.QUEUE.append({"slug": f"{k}-video", "title": f"{k.upper()} video", "style": "s", "steps": ["video"],
                            "minutes": 20})

    def _tick(self, others=None, **env):
        env.setdefault("FRONTIER_FAST_PIPELINE_QUEUE", "1")
        env.setdefault("FRONTIER_PIPELINE_QUEUE_AT", "start")
        env.setdefault("FRONTIER_PIPELINE_SLOTS", "2")
        others = others if others is not None else mock.MagicMock(return_value=[])
        out = io.StringIO()
        with _env(**env), mock.patch.object(guard, "EarlyRun", _FakeRun), \
                mock.patch.object(guard, "pipeline_room", return_value=(True, "memory level 60 %, 30 GB free")), \
                mock.patch.object(guard, "other_renders", others), \
                mock.patch.object(guard, "other_runners", return_value=[]), redirect_stdout(out):
            got = self.app._pipeline_tick()
        return got, out.getvalue()

    def _early(self, n=2):
        self._jobs()
        for _ in range(n):
            self.assertTrue(self._tick()[0])
        return list(self.app.EARLY["runs"])

    def test_settings(self):
        for raw, want in ((None, 1), ("2", 2), ("9", 4), ("0", 1), ("x", 1), ("3.0", 3)):
            with _env(FRONTIER_PIPELINE_SLOTS=raw):
                if raw is None:
                    os.environ.pop("FRONTIER_PIPELINE_SLOTS", None)
                self.assertEqual(guard.pipeline_slots(), want, raw)
        with _env(FRONTIER_PIPELINE_QUEUE_AT="start"):
            self.assertEqual(guard.pipeline_at(), "start")
        with _env(FRONTIER_PIPELINE_QUEUE_AT="whatever"):
            self.assertEqual(guard.pipeline_at(), "assembly")
        nxt = {"slug": "b", "title": "B", "steps": ["video"]}
        self.assertEqual(guard.early_block("a", {"stage": None, "title": "A"}, nxt, {}, at="start"), "")
        self.assertTrue(guard.early_block("a", {"stage": None, "title": "A", "threed": True}, nxt, {}, at="start"))

    def test_start_mode_starts_before_the_running_video_reaches_graphics(self):
        self._jobs(queued=("b",))
        self.assertEqual(self._tick(FRONTIER_PIPELINE_QUEUE_AT="assembly")[0], "")
        self.assertEqual(self._tick(FRONTIER_PIPELINE_QUEUE_AT="graphics")[0], "")
        got, out = self._tick(FRONTIER_PIPELINE_QUEUE_AT="start")
        self.assertEqual(got, "b-video")
        self.assertIn("is being made", self.app.JOBS["b-video"]["lines"][-1])     # not "in its None stage"
        self.assertNotIn("None", self.app.JOBS["b-video"]["lines"][-1])

    def test_two_slots_start_b_and_c_and_d_waits(self):
        a = self.app
        self._jobs()
        self.assertEqual(self._tick()[0], "b-video")
        self.assertEqual(self._tick()[0], "c-video")
        self.assertEqual(self._tick()[0], "")                                    # both slots taken
        self.assertEqual([r.slug for r in a.EARLY["runs"]], ["b-video", "c-video"])
        self.assertIs(a.EARLY["run"], a.EARLY["runs"][0])                      # "run" = the oldest
        self.assertEqual([q["slug"] for q in a.QUEUE], ["d-video"])
        self.assertEqual(a.RUNNING["slug"], "a-video")
        self.assertEqual([r.events for r in _FakeRun.made], [["start"], ["start"]])
        self.assertEqual(self._tick(FRONTIER_PIPELINE_SLOTS="1")[0], "")           # one slot: never more than one

    def test_one_slot_is_f9_as_before(self):
        a = self.app
        self._jobs()
        self.assertEqual(self._tick(FRONTIER_PIPELINE_SLOTS=None)[0], "b-video")
        os.environ.pop("FRONTIER_PIPELINE_SLOTS", None)
        with _env(FRONTIER_FAST_PIPELINE_QUEUE="1", FRONTIER_PIPELINE_QUEUE_AT="start"), \
                mock.patch.object(guard, "EarlyRun", _FakeRun), \
                mock.patch.object(guard, "pipeline_room", return_value=(True, "ok")), \
                mock.patch.object(guard, "other_renders", return_value=[]), \
                mock.patch.object(guard, "other_runners", return_value=[]), redirect_stdout(io.StringIO()):
            os.environ.pop("FRONTIER_PIPELINE_SLOTS", None)
            self.assertEqual(a._pipeline_tick(), "")                              # default 1: c stays queued
        self.assertEqual([r.slug for r in a.EARLY["runs"]], ["b-video"])

    def test_a_video_in_an_early_videos_folder_never_starts(self):
        a = self.app
        self._jobs(queued=("b",))
        a.QUEUE.append({"slug": "b-video-again", "title": "B video", "style": "s", "steps": ["video"]})
        a.JOBS["b-video-again"] = {"lines": [], "state": "queued", "title": "B video"}
        self.assertEqual(self._tick()[0], "b-video")
        got, out = self._tick()
        self.assertEqual(got, "")
        self.assertIn("same folder", out)
        self.assertEqual([q["slug"] for q in a.QUEUE], ["b-video-again"])
        self.assertEqual(len(_FakeRun.made), 1)

    def test_other_renders_leaves_out_our_own_early_videos(self):
        a = self.app
        self._jobs()
        self.assertEqual(self._tick()[0], "b-video")
        b = a.EARLY["runs"][0]
        promoted = _FakeRun("z-video", {}, [])
        a._PIPE["running"] = promoted                                             # a promoted early video renders now
        others = mock.MagicMock(return_value=[])
        self.assertEqual(self._tick(others=others)[0], "c-video")
        excluded = others.call_args.kwargs["exclude"]
        self.assertIn(b.proc.pid, excluded)
        self.assertIn(promoted.proc.pid, excluded)
        a._PIPE["running"] = None
        busy = mock.MagicMock(return_value=[{"pid": 777, "label": "cli render", "job": "/x"}])
        got, out = self._tick(others=busy, FRONTIER_PIPELINE_SLOTS="3")
        self.assertEqual(got, "")                                                # a foreign render still blocks
        self.assertIn("777", out)

    def test_dispatcher_promotes_the_waiting_one_first(self):
        a = self.app
        b, c = self._early(2)
        c.waiting = True                                                          # c gathered everything already
        ran = []
        a._run_spec = lambda spec, line_hook=None: (ran.append(spec["slug"]), a.HISTORY.append(spec["slug"]),
                                                     a.RUNNING.update(slug=None))
        with a.LOCK:
            a.RUNNING["slug"] = None                                              # the video ahead is done
            a.HISTORY.append("a-video")
        t = threading.Thread(target=a._dispatcher, daemon=True)
        t.start()
        deadline = time.time() + 10
        while time.time() < deadline and ran != ["d-video"]:
            time.sleep(0.05)
        self.assertEqual(_FakeRun.order, ["c-video", "b-video"])                  # waiting first, then the oldest
        self.assertEqual(a.HISTORY[:3], ["a-video", "c-video", "b-video"])
        self.assertEqual(ran, ["d-video"])                                        # the queue only after both
        self.assertEqual(a.EARLY, {"run": None, "runs": []})
        self.assertTrue(b.cleaned and c.cleaned)

    def test_early_ended_drops_only_its_own_run(self):
        a = self.app
        b, c = self._early(2)
        b.result = {"state": "error", "error": "no footage"}
        a._early_ended(b)
        a._early_ended(b)                                                         # twice is harmless
        self.assertEqual(a.EARLY["runs"], [c])
        self.assertIs(a.EARLY["run"], c)
        self.assertEqual((a.JOBS["b-video"]["state"], a.JOBS["b-video"]["done"]), ("error", True))
        self.assertEqual((a.JOBS["c-video"]["state"], a.JOBS["c-video"]["done"]), ("running", False))
        self.assertTrue(b.cleaned)
        self.assertFalse(c.cleaned)
        self.assertEqual(self._tick()[0], "d-video")                              # its slot is free again

    def test_queue_view_and_editor_see_every_early_video(self):
        a = self.app
        self._early(2)
        rows = a.app.test_client().get("/api/queue").get_json()
        self.assertEqual([(r["slug"], r["state"], bool(r.get("early"))) for r in rows["jobs"]][:4],
                         [("a-video", "running", False), ("b-video", "running", True),
                          ("c-video", "running", True), ("d-video", "queued", False)])
        self.assertTrue(rows["busy"])
        self.assertEqual(a._tl_busy("b-video"), "running")
        self.assertEqual(a._tl_busy("c-video"), "running")
        self.assertEqual(a._tl_busy("d-video"), "queued")
        with a.LOCK:
            a.RUNNING["slug"] = None                                              # only early videos left: still busy
        self.assertTrue(a.app.test_client().get("/api/queue").get_json()["busy"])

    def test_studio_sees_every_early_video(self):
        import studio_api
        b, c = _FakeRun("b-video", {}, []), _FakeRun("c-video", {}, [])
        with mock.patch.dict(studio_api.CTX, {"early": {"run": b, "runs": [b, c]}}):
            self.assertEqual(studio_api._early_slugs(), ["b-video", "c-video"])
            self.assertEqual(studio_api._early_slug(), "b-video")
        with mock.patch.dict(studio_api.CTX, {"early": {"run": c}}):             # an app.py from before slots
            self.assertEqual(studio_api._early_slugs(), ["c-video"])
        with mock.patch.dict(studio_api.CTX, {"early": {"run": None, "runs": []}}):
            self.assertEqual(studio_api._early_slugs(), [])
            self.assertIsNone(studio_api._early_slug())


_STUB_MV = """import os, time
from pathlib import Path
OUTPUT_ROOT = Path(os.environ["FQ_TEST_OUT"])
prompts = None
def job_dir(title, style=""):
    return OUTPUT_ROOT / title.replace(" ", "-").lower()
def find_job(slug):
    return None
def set_offer(*a, **k):
    pass
def set_thumb_ref(*a, **k):
    pass
def run_custom(title, minutes, steps=None, sink=None, **kw):
    print("a stray print from the engine")
    sink("=== 1/3  Script (Claude) ===")
    sink("=== 2/3  Voiceover + YouTube footage — in parallel ===")
    if os.environ.get("FQ_TEST_FAIL"):
        raise RuntimeError("footage failed")
    sink("=== 4/4  Assemble the video (ffmpeg) ===")
    (OUTPUT_ROOT / "assembled.txt").write_text(str(time.time()), encoding="utf-8")
    sink("=== DONE ===")
    return job_dir(title)
"""

_STUB_BOOT = """import runpy, sys
stubs, here, spec = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path[:0] = [stubs, here]
sys.argv = [here + "/app.py", "--queue-child", spec]
runpy.run_path(here + "/app.py", run_name="__main__")
"""


class QueueChildEndToEndTests(_Tmp):
    """The real `app.py --queue-child` entry (ChildChannel, Gate, _run_spec's line hook) in a real child process, with
    make_video and the other heavy modules replaced by small stub files."""

    def setUp(self):
        super().setUp()
        self.stubs = self.tmp / "stubs"
        self.stubs.mkdir()
        (self.stubs / "make_video.py").write_text(_STUB_MV, encoding="utf-8")
        (self.stubs / "boot.py").write_text(_STUB_BOOT, encoding="utf-8")
        (self.stubs / "styles.py").write_text("STYLES = {}\ndef apply_to_engine(mv, motion):\n    return []\n",
                                              encoding="utf-8")
        for n in ("motion", "avatar", "features", "timeline", "voices"):
            (self.stubs / f"{n}.py").write_text("", encoding="utf-8")
        for n in ("studio_api", "shorts_api"):
            (self.stubs / f"{n}.py").write_text("def register(app, **kw):\n    pass\n", encoding="utf-8")
        self.out = self.tmp / "out"
        self.out.mkdir()

    def _run(self, **env):
        lines, texts, ends = [], [], []
        spec = {"slug": "b-video", "title": "B video", "style": "", "steps": ["video"], "minutes": 1,
                "script_text": "", "force": False, "burn_subs": True, "thumb_count": 1, "mix": [70, 0, 30]}
        e = dict(os.environ, FQ_TEST_OUT=str(self.out), FRONTIER_FAST_SPEEDLOG="1", **env)
        run = guard.EarlyRun("b-video", spec, [sys.executable, "-u", str(self.stubs / "boot.py"), str(self.stubs),
                                               str(HERE)], cwd=str(self.tmp), env=e, on_line=lines.append,
                             on_text=texts.append, on_exit=ends.append)
        self.assertTrue(run.start())
        return run, lines, texts, ends

    def test_waits_at_its_gate_then_finishes(self):
        run, lines, texts, ends = self._run()
        deadline = time.time() + 60
        while time.time() < deadline and not run.waiting and not run.ended():
            time.sleep(0.05)
        self.assertTrue(run.waiting, f"never reached its gate: {lines} {texts} {run.result}")
        time.sleep(0.5)
        self.assertFalse((self.out / "assembled.txt").exists())   # nothing past the gate while it is closed
        self.assertTrue(run.open_gate())
        res = run.wait(60)
        self.assertEqual(res, {"state": "done", "error": None})
        self.assertTrue((self.out / "assembled.txt").exists())
        self.assertEqual(run.returncode, 0)
        self.assertEqual(ends, [run])
        heads = [x for x in lines if x.startswith("===")]
        self.assertEqual(heads, ["=== 1/3  Script (Claude) ===", "=== 2/3  Voiceover + YouTube footage — in parallel ===",
                                 "=== 4/4  Assemble the video (ffmpeg) ===", "=== DONE ==="])
        self.assertTrue(any(x.startswith("⏸ pipelined queue") for x in lines))
        self.assertTrue(any(x.startswith("▶ pipelined queue") for x in lines))
        self.assertFalse(any("stray print" in x for x in lines + texts))   # prints go to stderr, not the pipe
        spec_back = json.loads((self.out / "b-video" / "run_spec.json").read_text(encoding="utf-8"))
        self.assertEqual(spec_back["mix"], [70, 0, 30])
        events = (self.out / "b-video" / "_events.jsonl").read_text(encoding="utf-8")
        self.assertIn("pipeline_gate", events)
        run.cleanup()

    def test_a_failure_comes_back_as_an_error(self):
        run, lines, texts, ends = self._run(FQ_TEST_FAIL="1")
        res = run.wait(60)
        self.assertEqual(res["state"], "error")
        self.assertIn("footage failed", res["error"])
        self.assertFalse(run.gate_open)
        self.assertEqual(ends, [run])
        run.cleanup()


class StudioPowerTests(_Tmp):
    BATTERY = {"platform": "darwin", "on_ac": False, "battery_pct": 31, "has_battery": True, "lid_closed": False,
               "sleep_disabled": False, "insomnia_installed": False}

    def setUp(self):
        super().setUp()
        import flask
        import studio_api
        self.sa = studio_api
        self._ctx = dict(studio_api.CTX)
        self.flask_app = flask.Flask("power_test")
        studio_api.register(self.flask_app)
        studio_api._POWER.update(at=0.0, state=None)
        self.client = self.flask_app.test_client()

    def tearDown(self):
        self.sa.CTX.clear()
        self.sa.CTX.update(self._ctx)
        self.sa._POWER.update(at=0.0, state=None)
        super().tearDown()

    def test_battery_warning_with_eta_and_cache(self):
        with _env(FRONTIER_FAST_POWERWARN="1"), mock.patch.object(power, "state", return_value=dict(self.BATTERY)) as st:
            d = self.client.get("/api/studio/power?eta=40").get_json()
            self.assertIn("battery (31 %)", d["warning"])
            self.assertIn("40 more minutes", d["warning"])
            self.assertIs(d["on_ac"], False)
            self.assertTrue(d["available"])
            self.client.get("/api/studio/power?eta=abc")
            self.assertEqual(st.call_count, 1)                       # 20 s cache
            self.client.get("/api/studio/power?fresh=1")
            self.assertEqual(st.call_count, 2)

    def test_quiet_with_insomnia_on_ac_or_switch_off(self):
        ok = dict(self.BATTERY, on_ac=True, sleep_disabled=True, battery_pct=100)
        with _env(FRONTIER_FAST_POWERWARN="1"), mock.patch.object(power, "state", return_value=ok):
            self.assertIsNone(self.client.get("/api/studio/power?eta=40").get_json()["warning"])
        self.sa._POWER.update(at=0.0, state=None)
        with _env(FRONTIER_FAST_POWERWARN="0"), mock.patch.object(power, "state", return_value=dict(self.BATTERY)):
            self.assertIsNone(self.client.get("/api/studio/power").get_json()["warning"])

    def test_busy_reason_counts_the_early_video(self):
        import types
        self.sa.CTX.update(lock=threading.Lock(), running={"slug": None}, queue=[],
                           jobs={"b-video": {"title": "B video"}}, early={"run": types.SimpleNamespace(slug="b-video")})
        self.assertIn("B video", self.sa._busy_reason())
        self.sa.CTX["early"]["run"] = None
        self.assertNotIn("B video", self.sa._busy_reason() or "")


# ── review fixes (2026-10-11): stage room gate, memguard thresholds, heavy lock ownership, F9 hygiene ──────────

ROBIN_MAC = {"level": 36, "swap_gb": 13.1, "disk_free_gb": 16.4, "source": "sysctl"}


class ReviewRoomTests(_Tmp):
    def _clean(self, **kv):
        base = dict(FRONTIER_FAST_ROOMGATE="1", FRONTIER_STAGE_MIN_DISK_GB=None, FRONTIER_WATCHDOG_MIN_DISK_GB=None,
                    FRONTIER_ROOM_MAX_WAIT_S=None, FRONTIER_STAGE_ROOM_WAIT_S=None, FRONTIER_ROOM_RETRY_S=None)
        base.update(kv)
        p = _env(**base)
        p.start()
        for k, v in base.items():
            if v is None:
                os.environ.pop(k, None)
        self.addCleanup(p.stop)

    def test_stage_gate_does_not_use_the_timeline_refuse_threshold(self):
        # the reviewer's measurement: .env FRONTIER_MIN_FREE_DISK_GB=20, 16.4 GB free -> it waited 2 x 30 min
        self._clean(FRONTIER_MIN_FREE_DISK_GB="20")
        r = dict(ROBIN_MAC)
        self.assertTrue(guard.room_ok(min_level=0, reading=dict(r, source="none"))[0])   # make_video's call today
        said = []
        t0 = time.time()
        ok, why = guard.stage_room("stage 3/4", job_dir=self.tmp, say=said.append, reading=r)
        self.assertTrue(ok)
        self.assertLess(time.time() - t0, 2)
        self.assertTrue(any("room check before stage 3/4" in s for s in said))
        self.assertFalse(any("waiting" in s for s in said))
        self.assertEqual(guard.stage_disk_gb(), 8.0)

    def test_short_disk_above_the_floor_waits_only_if_another_render_could_free_it(self):
        self._clean(FRONTIER_STAGE_MIN_DISK_GB="20", FRONTIER_STAGE_ROOM_WAIT_S="0.4")
        said = []
        with mock.patch.object(guard, "pressure", return_value=dict(ROBIN_MAC)), \
                mock.patch.object(guard, "other_renders", return_value=[]):
            t0 = time.time()
            ok, _ = guard.stage_room("stage 3/4", job_dir=self.tmp, say=said.append)
            self.assertFalse(ok)
            self.assertLess(time.time() - t0, 1.0)                   # nothing would free it: no wait at all
        self.assertTrue(any("nothing else renders" in s for s in said))
        guard._VAIN["t"] = 0.0
        said.clear()
        with mock.patch.object(guard, "pressure", return_value=dict(ROBIN_MAC)), \
                mock.patch.object(guard, "other_renders", return_value=[{"pid": 4242, "label": "x"}]):
            t0 = time.time()
            guard.stage_room("stage 4/4", job_dir=self.tmp, say=said.append)
            self.assertGreaterEqual(time.time() - t0, 0.35)          # another render may finish: a short wait
            self.assertLess(time.time() - t0, 3)
        self.assertTrue(any("going on anyway" in s for s in said))

    def test_below_the_floor_waits_capped_and_not_again_right_after(self):
        self._clean(FRONTIER_ROOM_MAX_WAIT_S="0.3")
        low = dict(ROBIN_MAC, disk_free_gb=3.0)
        said = []
        with mock.patch.object(guard, "pressure", return_value=low), \
                mock.patch.object(guard, "other_renders", return_value=[]):
            t0 = time.time()
            self.assertFalse(guard.wait_for_room("stage 3/4", min_level=0, job_dir=self.tmp, poll_s=0.05,
                                                 say=said.append))
            self.assertGreaterEqual(time.time() - t0, 0.25)
            t1 = time.time()
            self.assertFalse(guard.wait_for_room("stage 4/4", min_level=0, job_dir=self.tmp, poll_s=0.05,
                                                 say=said.append))
            self.assertLess(time.time() - t1, 0.2)                   # a wait ran out moments ago: go on at once
        self.assertTrue(any("ran out" in s for s in said))

    def test_defaults(self):
        self._clean()
        self.assertEqual(guard.disk_floor_gb(), 4.0)        # 12 until 2026-10-12 (a 70-min pause at 11.9 GB)
        self.assertEqual(guard.stage_disk_gb(), 8.0)
        ok, why = guard.room_ok(reading=dict(ROBIN_MAC, disk_free_gb=7.0))
        self.assertFalse(ok)
        self.assertIn("< 8 GB", why)


def _wd(case, **kw):
    case.sent, case.said, case.clock, case.table = [], [], _Clock(), dict(TABLE)
    cfg = {"resume_gap_s": 10, "swap_window_s": 60, "settle_s": 0}
    cfg.update(kw.pop("cfg", {}))
    return guard.Watchdog(case.tmp, "test", root_pid=ROOT, reader=lambda: _r(),
                          table=lambda: case.table, send=lambda p, s: case.sent.append((p, s)) or True,
                          clock=case.clock, cfg=cfg, patterns=guard._heavy_patterns(),
                          say=kw.pop("say", case.said.append), exclude=kw.pop("exclude", lambda: set()))


@unittest.skipUnless(POSIX, "SIGSTOP")
class ReviewWatchdogTests(_Tmp):
    def stops(self):
        return sorted(p for p, s in self.sent if s == signal.SIGSTOP)

    def conts(self):
        return sorted(p for p, s in self.sent if s == signal.SIGCONT)

    def test_thresholds_are_the_old_memguards(self):
        keys = [k for k in os.environ if k.startswith("FRONTIER_WATCHDOG_")]
        with mock.patch.dict(os.environ, {}, clear=False):
            for k in keys:
                os.environ.pop(k, None)
            with mock.patch.object(guard, "ram_gb", lambda: 8.0):
                c = guard._cfg()
            self.assertEqual((c["pause_level"], c["max_swap_gb"], c["min_disk_gb"], c["resume_level"],
                              c["resume_disk_gb"], c["soft_keep"]), (15, 14, 4, 35, 6, 1))
            # 10-21: the swap cap follows the RAM (JamesWatson's 16 GB Mac sat at 16-18 GB of swap for hours)
            for ram, cap in ((None, 14.0), (8.0, 14.0), (16.0, 16.0), (24.0, 24.0), (32.0, 32.0)):
                with mock.patch.object(guard, "ram_gb", lambda r=ram: r):
                    self.assertEqual(guard._cfg()["max_swap_gb"], cap, ram)
            with _env(FRONTIER_WATCHDOG_MAX_SWAP_GB="12"):
                self.assertEqual(guard._cfg()["max_swap_gb"], 12.0)

    def test_disk_below_12_pauses(self):
        wd = _wd(self)
        self.assertEqual(wd.tick(_r(60, disk=3.5)), "pause")
        self.assertEqual(wd.tick(_r(60, disk=5.0)), "hold")           # resumes only at >= 6 GB (never "slow" here)
        self.assertEqual(wd.tick(_r(60, disk=6.5)), "resume")

    def test_swap_over_the_cap(self):
        wd = _wd(self, cfg={"max_swap_gb": 14})
        self.assertEqual(wd.tick(_r(50, swap=15.0)), "ok")             # stale swap at a healthy level: no pause
        self.assertEqual(wd.tick(_r(30, swap=15.0)), "pause")          # above the cap with memory below 35 %
        wd = _wd(self, cfg={"max_swap_gb": 14})
        self.assertEqual(wd.tick(_r(50, swap=14.5)), "ok")
        self.clock.t += 10
        self.assertEqual(wd.tick(_r(50, swap=15.8)), "pause")          # above the cap and still growing
        self.assertTrue(any("still growing" in s for s in self.said))

    def test_swap_over_the_cap_slows_down_never_stops(self):
        # JamesWatson 10-18 (16 GB Mac, swap 18.4 GB, ~33 % free): a SOFT squeeze keeps the oldest group running
        wd = _wd(self, cfg={"max_swap_gb": 16, "settle_s": 30})
        self.assertEqual(wd.tick(_r(33, swap=18.4)), "pause")
        self.assertEqual(self.stops(), [103, 104])                     # ffmpeg 102 (the oldest) goes on
        self.assertTrue(any("keep(s) running (slower, not stopped)" in s for s in self.said))
        ev = [e for e in speedlog.read(self.tmp, speedlog.EVENTS) if e["kind"] == "guard_pause"]
        self.assertEqual((ev[-1]["soft"], ev[-1]["running"]), (True, 1))
        # the one left running ends (its pid is gone): the next group goes on at once, never all stopped
        self.table.pop(102)
        self.table.pop(101)
        self.clock.t += 11
        self.assertEqual(wd.tick(_r(33, swap=18.4)), "slow")
        self.assertEqual(self.conts(), [103, 104])
        self.assertEqual(wd.slowdowns, 1)
        # a HARD reading still stops everything, and nothing comes back before it has settled
        self.assertEqual(wd.tick(_r(12, swap=18.4)), "pause")
        self.clock.t += 11
        self.assertEqual(wd.tick(_r(20, swap=10.0)), "hold")           # 11 s after the hard reading
        self.clock.t += 30
        self.assertEqual(wd.tick(_r(20, swap=10.0)), "slow")           # settled: one group again (20 % free)

    def test_soft_squeeze_says_so_in_the_studio(self):
        wd = _wd(self, cfg={"max_swap_gb": 16})
        speedlog.set_job(self.tmp)
        wd.tick(_r(30, swap=18.0))
        waits = guard.current_waits(self.tmp)
        self.assertEqual(len(waits), 1)
        self.assertEqual((waits[0]["kind"], waits[0]["hard"]), ("memory", False))
        self.assertIn("goes on more slowly", waits[0]["text"])
        self.assertIn("Close other apps", waits[0]["sub"])
        self.assertTrue((self.tmp / guard.WAIT_FILE).exists())
        wd.tick(_r(10, swap=18.0))                                     # HARD: the banner says so at once
        waits = guard.current_waits(self.tmp)
        self.assertTrue(waits[0]["hard"])
        self.assertIn("paused until some frees up", waits[0]["text"])
        wd.stop()
        self.assertEqual(guard.current_waits(self.tmp), [])
        self.assertEqual(json.loads((self.tmp / guard.WAIT_FILE).read_text(encoding="utf-8"))["waits"], [])

    def test_full_disk_banner_says_how_much_to_free(self):
        wd = _wd(self)
        wd.tick(_r(60, disk=3.2))
        w = guard.current_waits(self.tmp)[0]
        self.assertEqual((w["kind"], w["hard"]), ("disk", True))
        self.assertIn("3.2 GB free", w["text"])
        self.assertIn("Free at least 3 GB more", w["sub"])
        self.clock.t += 20
        self.assertEqual(wd.tick(_r(60, disk=7.0)), "resume")          # TABLE: 2 groups, one resumed
        self.clock.t += 11
        self.assertEqual(wd.tick(_r(60, disk=7.0)), "resume")
        self.assertEqual(guard.current_waits(self.tmp), [])

    def test_hysteresis_no_flapping_on_stale_swap(self):
        wd = _wd(self, cfg={"max_swap_gb": 14, "soft_keep": 0})
        self.assertEqual(wd.tick(_r(30, swap=15.0)), "pause")
        self.clock.t += 120
        self.assertEqual(wd.tick(_r(37, swap=15.0)), "hold")           # 37 % < 35 + 5 while swap is over the cap
        self.assertEqual(self.conts(), [])
        self.assertEqual(wd.tick(_r(41, swap=15.0)), "resume")
        self.clock.t += 11
        self.assertEqual(wd.tick(_r(37, swap=15.0)), "hold")           # neither paused again nor resumed
        self.assertEqual(self.stops(), [102, 103, 104])
        self.clock.t += 11
        self.assertEqual(wd.tick(_r(37, swap=13.0)), "resume")         # back under the cap: 35 % is enough

    def test_settle_time_before_the_first_resume(self):
        wd = _wd(self, cfg={"settle_s": 30})
        self.assertEqual(wd.tick(_r(10)), "pause")
        self.clock.t += 5
        self.assertEqual(wd.tick(_r(60)), "wait")
        self.clock.t += 26
        self.assertEqual(wd.tick(_r(60)), "resume")

    def test_every_critical_tick_stops_again(self):
        wd = _wd(self)
        wd.tick(_r(10))
        self.sent.clear()                                              # e.g. another watchdog sent SIGCONT meanwhile
        self.assertEqual(wd.tick(_r(10)), "hold")
        self.assertEqual(self.stops(), [102, 103, 104])

    def test_a_process_stopped_by_something_else_is_left_alone(self):
        wd = _wd(self)
        self.table[102] = (101, 300000, "T", "/opt/homebrew/bin/ffmpeg")
        wd.tick(_r(10))
        self.assertEqual(self.stops(), [103, 104])
        wd.stop()
        self.assertEqual(self.conts(), [103, 104])

    def test_an_excluded_child_tree_is_not_ours(self):
        wd = _wd(self, exclude=lambda: {101})
        wd.tick(_r(10))
        self.assertEqual(self.stops(), [103, 104])

    def test_stop_resumes_while_a_log_write_hangs(self):
        gate = threading.Event()
        said = []

        def say(text):
            if "⏸" in text:
                gate.wait(30)                                          # a stalled job folder / pipe
            said.append(text)
        wd = _wd(self, say=say)
        t = threading.Thread(target=wd.tick, args=(_r(10),), daemon=True)
        t.start()
        deadline = time.time() + 5
        while time.time() < deadline and not self.stops():
            time.sleep(0.01)
        time.sleep(0.1)
        t0 = time.time()
        wd.stop()
        self.assertLess(time.time() - t0, 3)
        self.assertEqual(self.conts(), [102, 103, 104])
        self.sent.clear()
        self.assertEqual(wd.tick(_r(10)), "stopped")                  # nothing is paused again after stop()
        self.assertEqual(self.sent, [])
        gate.set()
        t.join(5)

    def test_resume_all_without_the_lock(self):
        wd = _wd(self)
        wd.tick(_r(10))
        wd._lock.acquire()
        try:
            t0 = time.time()
            self.assertEqual(wd.resume_all(lock_timeout=0.2), 2)
            self.assertLess(time.time() - t0, 2)
        finally:
            wd._lock.release()
        self.assertEqual(self.conts(), [102, 103, 104])


class ReviewLinuxMemTests(_Tmp):
    def test_pod_uses_its_cgroup_not_the_packed_host(self):
        meminfo = self.tmp / "meminfo"
        meminfo.write_text("MemTotal:       67108864 kB\nMemAvailable:   6710886 kB\n"            # host 10 % free
                           "SwapTotal:      0 kB\nSwapFree:       0 kB\n", encoding="utf-8")
        root = self.tmp / "cg"
        root.mkdir()
        (root / "memory.max").write_text(str(8 * 1024 ** 3), encoding="utf-8")
        (root / "memory.current").write_text(str(2 * 1024 ** 3), encoding="utf-8")
        with mock.patch.object(guard, "_MEMINFO", meminfo), \
                mock.patch.object(cpus, "_CGROUP_ROOT", root), \
                mock.patch.object(cpus, "_PROC_SELF_CGROUP", self.tmp / "none"):
            level, _ = guard._linux_mem()
        self.assertEqual(level, 75)                                    # the pod's own limit: 6 of 8 GB free


_LOCK_PROBE_ENV = dict(FRONTIER_FAST_HEAVYLOCK="1", FRONTIER_HEAVY_SLOTS="1", FRONTIER_FAST_ROOMGATE="0")


class ReviewHeavyLockTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.lock = self.tmp / "heavy.lock"
        self.env = _env(FRONTIER_RENDER_LOCK=str(self.lock), **_LOCK_PROBE_ENV)
        self.env.start()
        self.job = self.tmp / "job"
        self.job.mkdir()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def _in_thread(self, fn):
        box = {}

        def run():
            t0 = time.time()
            try:
                box["v"] = fn()
            finally:
                box["s"] = time.time() - t0
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(30)
        return box

    def test_probe_a_pool_thread_of_the_same_render_goes_on_inside(self):
        speedlog.set_job(self.job)                                     # burst/local.py sets the job like this
        with guard.heavy_lock("burst-mux", say=lambda s: None, room=False) as outer:
            self.assertIsInstance(outer, guard.HeavyHold)

            def chunk():
                with guard.heavy_lock("final mux chunk 1", job_dir=self.job, wait_s=30, say=lambda s: None,
                                      room=False) as inner:
                    return inner
            box = self._in_thread(chunk)
            self.assertIs(box.get("v"), outer)
            self.assertLess(box["s"], 2)
        self.assertEqual(self.lock.read_text(encoding="utf-8"), "")

    def test_shared_token_and_share_hold(self):
        other = self.tmp / "other-job"
        def plain():
            with guard.heavy_lock("x", job_dir=other, wait_s=30, room=False, say=lambda s: None) as g:
                return g
        with guard.heavy_lock("burst-mux", job_dir=self.job, shared=True, say=lambda s: None, room=False) as h:
            self.assertIs(self._in_thread(plain).get("v"), h)
        with guard.heavy_lock("mux", job_dir=self.job, say=lambda s: None, room=False) as h:
            def by_token():
                with guard.heavy_lock("x", job_dir=other, wait_s=30, room=False, say=lambda s: None, token=h) as g:
                    return g

            def by_share():
                with guard.share_hold(h):
                    with guard.heavy_lock("x", job_dir=other, wait_s=30, room=False, say=lambda s: None) as g:
                        return g
            self.assertIs(self._in_thread(by_token).get("v"), h)
            self.assertIs(self._in_thread(by_share).get("v"), h)

    @unittest.skipUnless(POSIX, "fcntl")
    def test_another_render_in_this_process_still_waits(self):
        said = []
        with guard.heavy_lock("final mux", job_dir=self.job, say=lambda s: None, room=False):
            def other():
                with guard.heavy_lock("final mux", job_dir=self.tmp / "b", wait_s=0.6, room=False,
                                      say=said.append) as g:
                    return g.locked
            box = self._in_thread(other)
        self.assertGreaterEqual(box["s"], 0.5)
        self.assertFalse(box["v"])
        self.assertTrue(any("goes on without it" in s for s in said))

    @unittest.skipUnless(POSIX, "fcntl")
    def test_probe_b_a_foreign_hold_of_this_pid_only_counts_on_its_own_thread(self):
        import fcntl
        fh = open(self.lock, "a+", encoding="utf-8")
        fcntl.flock(fh, fcntl.LOCK_EX)                                 # timeline.render_lock's format, this pid
        fh.seek(0)
        fh.truncate()
        fh.write(f"frontier timeline graphic s07 pid {os.getpid()} since 12:00:00\n")
        fh.flush()
        try:
            said = []

            def worker():
                with guard.heavy_lock("final mux", wait_s=0.6, say=said.append, room=False) as g:
                    return g.locked
            box = self._in_thread(worker)
            self.assertGreaterEqual(box["s"], 0.5)                     # waited: another thread's hold
            self.assertTrue(any("waiting for another whole-film pass" in s for s in said))

            def marked():
                with guard.holding_render_lock():
                    with guard.heavy_lock("final mux", wait_s=30, say=said.append, room=False):
                        return True
            box = self._in_thread(marked)
            self.assertTrue(box.get("v"))
            self.assertLess(box["s"], 2)
            self.assertTrue(any("goes on inside it" in s for s in said))
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
            fh.close()

    def test_held_by_us_depends_on_the_thread(self):
        text = f"frontier timeline pid {os.getpid()} since 1"
        self.assertTrue(guard._held_by_us(text))                        # main thread
        self.assertFalse(self._in_thread(lambda: guard._held_by_us(text))["v"])

        def marked():
            with guard.holding_render_lock():
                return guard._held_by_us(text)
        self.assertTrue(self._in_thread(marked)["v"])


class ReviewRegistryTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.reg = self.tmp / "reg"
        self.env = _env(FRONTIER_RENDER_REGISTRY=str(self.reg))
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def test_a_render_registers_while_it_runs(self):
        with _env(FRONTIER_FAST_WATCHDOG="0"):
            h = guard.start_watchdog(self.tmp, "kim day")
        mine = self.reg / f"{os.getpid()}.json"
        self.assertTrue(mine.exists())
        self.assertEqual(json.loads(mine.read_text(encoding="utf-8"))["label"], "kim day")
        self.assertEqual(guard.other_renders(), [])                     # never this process itself
        h.stop()
        self.assertFalse(mine.exists())

    @unittest.skipUnless(POSIX, "sleep")
    def test_other_renders_and_dead_entries(self):
        p = subprocess.Popen(["sleep", "30"])
        try:
            self.reg.mkdir(parents=True, exist_ok=True)
            (self.reg / f"{p.pid}.json").write_text(json.dumps({"pid": p.pid, "label": "cli"}), encoding="utf-8")
            got = guard.other_renders()
            self.assertEqual([(r["pid"], r["label"]) for r in got], [(p.pid, "cli")])
            self.assertEqual(guard.other_renders(exclude=[p.pid]), [])
        finally:
            p.kill()
            p.wait()
        self.assertEqual(guard.other_renders(), [])
        self.assertFalse((self.reg / f"{p.pid}.json").exists())         # a dead entry is removed

    def test_pid_alive(self):
        self.assertTrue(guard.pid_alive(os.getpid()))
        self.assertFalse(guard.pid_alive(0))
        self.assertIsNone(guard.pid_alive("x"))


_SPAWNER = """import subprocess, sys, time
k = subprocess.Popen(["sleep", "30"])
print("kid", k.pid, flush=True)
time.sleep(30)
"""

_ORPHAN = """import subprocess, sys
sys.path.insert(0, sys.argv[1])
import guard
k = subprocess.Popen(["sleep", "30"])
print(k.pid, flush=True)
guard.orphan_exit("test: the app is gone")
"""


def _gone(pid, within=5.0):
    deadline = time.time() + within
    while time.time() < deadline:
        if guard.pid_alive(pid) is False:
            return True
        time.sleep(0.05)
    return False


@unittest.skipUnless(POSIX, "process groups")
class ReviewEarlyRunTests(_Tmp):
    def test_own_group_excluded_and_stop_ends_what_it_started(self):
        texts = []
        run = guard.EarlyRun("b", {"slug": "b"}, [sys.executable, "-c", _SPAWNER], on_text=texts.append)
        self.assertTrue(run.start())
        try:
            deadline = time.time() + 10
            while time.time() < deadline and not texts:
                time.sleep(0.05)
            kid = int(texts[0].split()[1])
            self.assertEqual(os.getpgid(run.proc.pid), run.proc.pid)     # a process group of its own
            self.assertIn(run.proc.pid, guard._excluded())               # the app's watchdog leaves it alone
            run.stop(timeout=5)
            run.wait(10)
            self.assertTrue(_gone(kid), "the early render's own child outlived it")
            self.assertNotIn(run.proc.pid, guard._excluded())
        finally:
            run.stop(timeout=2)
            run.cleanup()

    def test_orphan_exit_ends_its_children(self):
        p = subprocess.Popen([sys.executable, "-c", _ORPHAN, str(HERE)], stdout=subprocess.PIPE, text=True,
                             encoding="utf-8", env=dict(os.environ, FRONTIER_FAST_SPEEDLOG="0"))
        try:
            kid = int(p.stdout.readline().strip())
            self.assertEqual(p.wait(15), 3)
            self.assertTrue(_gone(kid), "an orphaned early render left its child running")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()

    def test_windows_gate_asks_whether_the_parent_lives(self):
        g = guard.Gate(self.tmp / "go", parent_pid=4242)
        with mock.patch.object(guard.os, "name", "nt"):
            g._win = None
            with mock.patch.object(guard, "pid_alive", return_value=False):
                self.assertTrue(g.orphaned())
            with mock.patch.object(guard, "pid_alive", return_value=True):
                self.assertFalse(g.orphaned())
            with mock.patch.object(guard, "pid_alive", return_value=None):
                self.assertFalse(g.orphaned())                           # unknown: keep waiting


if __name__ == "__main__":
    unittest.main()
