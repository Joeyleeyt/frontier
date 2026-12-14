"""power.lid_awake — lid-closed renders through the owner's sudoers rule (2026-10-12). Nothing real is switched:
subprocess.run / Popen are mocked and LID_DIR points into a temp folder."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import power  # noqa: E402


class FakeMac:
    """sudo -n pmset -a disablesleep N and pmset -g, with a rule installed or not."""

    def __init__(self, rule=True, disabled=False):
        self.rule, self.disabled, self.calls = rule, disabled, []

    def run(self, cmd, **kw):
        self.calls.append(list(cmd))
        if cmd[:2] == ["sudo", "-n"]:
            if not self.rule:
                return subprocess.CompletedProcess(cmd, 1, "", "sudo: a password is required")
            self.disabled = cmd[-1] == "1"
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[:2] == [power.PMSET, "-g"]:
            return subprocess.CompletedProcess(cmd, 0, f"System-wide power settings:\n SleepDisabled\t\t{int(self.disabled)}\n", "")
        return subprocess.CompletedProcess(cmd, 1, "", "")


@unittest.skipUnless(sys.platform == "darwin", "lid_awake acts on macOS only")
class LidAwakeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patches = [
            mock.patch.object(power, "LID_DIR", d / "lidawake"),
            mock.patch.object(power, "LID_LOG", d / "lidawake.log"),
            mock.patch.object(power.subprocess, "Popen"),                       # no detached watcher
            mock.patch.object(power, "state", return_value={"on_ac": True, "battery_pct": 80}),
            mock.patch.dict(os.environ, {"FRONTIER_FAST_LIDAWAKE": "1"}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def use(self, mac):
        return mock.patch.object(power.subprocess, "run", side_effect=mac.run)

    def test_without_the_rule_nothing_changes(self):
        mac = FakeMac(rule=False)
        with self.use(mac):
            h = power.lid_awake(os.getpid())
        self.assertFalse(h.active)
        self.assertFalse(mac.disabled)
        self.assertFalse((power.LID_DIR / "owner").exists())

    def test_turns_sleep_off_and_back_on(self):
        mac = FakeMac()
        with self.use(mac):
            h = power.lid_awake(os.getpid())
            self.assertTrue(h.active)
            self.assertTrue(mac.disabled)
            h.stop()
        self.assertFalse(mac.disabled)
        self.assertFalse((power.LID_DIR / "owner").exists())

    def test_never_uses_a_password_prompt(self):
        mac = FakeMac()
        with self.use(mac):
            power.lid_awake(os.getpid()).stop()
        sudo = [c for c in mac.calls if c[0] == "sudo"]
        self.assertTrue(sudo)
        self.assertTrue(all(c[1] == "-n" and c[2] == power.PMSET for c in sudo))

    def test_leaves_someone_elses_setting_alone(self):
        mac = FakeMac(disabled=True)                       # Insomnia or the owner by hand
        with self.use(mac):
            h = power.lid_awake(os.getpid())
            h.stop()
        self.assertTrue(mac.disabled)                      # still off: not Frontier's to turn back on
        self.assertFalse(any(c[:2] == ["sudo", "-n"] for c in mac.calls))

    def test_second_render_keeps_it_off_until_the_last_one_ends(self):
        mac = FakeMac()
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            with self.use(mac):
                a = power.lid_awake(other.pid, label="A")
                b = power.lid_awake(os.getpid(), label="B")
                b.stop()
                self.assertTrue(mac.disabled)              # A still renders
                a.stop()
            self.assertFalse(mac.disabled)
        finally:
            other.kill()
            other.wait()

    def test_crash_leftover_is_cleaned_at_the_next_start(self):
        mac = FakeMac(disabled=True)
        power.LID_DIR.mkdir(parents=True)
        (power.LID_DIR / "owner").write_text("999999", encoding="utf-8")
        (power.LID_DIR / "pid-999999").write_text("dead", encoding="utf-8")   # a render that died
        with self.use(mac):
            self.assertTrue(power.release_lid(None, why="test"))
        self.assertFalse(mac.disabled)

    def test_low_battery_keeps_sleep_on(self):
        mac = FakeMac()
        with self.use(mac), mock.patch.object(power, "state", return_value={"on_ac": False, "battery_pct": 9}):
            h = power.lid_awake(os.getpid())
        self.assertFalse(h.active)
        self.assertFalse(mac.disabled)

    def test_switch_off(self):
        mac = FakeMac()
        with self.use(mac), mock.patch.dict(os.environ, {"FRONTIER_FAST_LIDAWAKE": "0"}):
            h = power.lid_awake(os.getpid())
        self.assertFalse(h.active)
        self.assertEqual(mac.calls, [])


class LowBatteryTest(unittest.TestCase):
    def test_floor(self):
        self.assertTrue(power.low_battery({"on_ac": False, "battery_pct": 15}, 15))
        self.assertFalse(power.low_battery({"on_ac": False, "battery_pct": 16}, 15))
        self.assertFalse(power.low_battery({"on_ac": True, "battery_pct": 5}, 15))
        self.assertFalse(power.low_battery({"on_ac": None, "battery_pct": None}, 15))


if __name__ == "__main__":
    unittest.main()
