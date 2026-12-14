"""power — will this computer stay awake for the whole render? (Frontier 6, plan item Q1)

The 619-minute "32-min" render was asleep for 311 minutes: the lid closed on battery at 12:36 ("Clamshell Sleep ...
Batt 31 %") and it only woke at 17:47. No power assertion can stop a lid-close sleep on battery, so the lever is a
WARNING with the job's ETA, not code that changes system settings:

    import power
    power.state()            # {"on_ac", "battery_pct", "lid_closed", "sleep_disabled", "platform", ...}
    h = power.keep_awake()   # macOS: caffeinate -i -m -w <pid> (idle sleep only); Windows: SetThreadExecutionState
    ...                      # (render)
    h.stop()
    power.warning(eta_min=40)  # "This Mac is on battery (31 %) ..." or None

Lid-closed renders (lid_awake): macOS can only keep a CLOSED MacBook awake with `pmset -a disablesleep 1`, which needs
root. Frontier runs it only through a one-time sudoers rule the owner installs himself (README-SPEED.md, "Render with
the lid closed"), never with a password: `sudo -n /usr/bin/pmset -a disablesleep 1|0`. Without the rule lid_awake() does
nothing. When sleep was already disabled by someone else (Insomnia, the owner by hand) Frontier leaves it alone, and it
turns sleep back on only when it was the one that turned it off and no other Frontier render still needs it — also
after a crash (a detached watcher waits for the render's pid) and on battery below FRONTIER_LIDAWAKE_MIN_BATTERY %
(default 15: better asleep than flat). A closed MacBook in a bag with sleep disabled gets hot — keep it on a desk.

Switches: FRONTIER_FAST_KEEPAWAKE=0 (no caffeinate / execution state), FRONTIER_FAST_POWERWARN=0 (warning() is None),
FRONTIER_FAST_LIDAWAKE=0 (never touch pmset, even with the rule installed).
"""
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

try:
    import speedlog
except ImportError:                                         # pragma: no cover
    speedlog = None


def _say(text: str) -> None:
    if speedlog is not None:
        speedlog.say(text)
    else:                                                   # pragma: no cover
        try:
            print(text, flush=True)
        except Exception:                                   # noqa: BLE001
            pass


def _on(name: str) -> bool:
    return os.environ.get(name, "1") != "0"


def _run(cmd: list, timeout: float = 5.0) -> Optional[str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if p.returncode != 0 and not p.stdout:
        return None
    return p.stdout


# ── macOS ─────────────────────────────────────────────────────────────────────

def parse_pmset_batt(text: Optional[str]) -> dict:
    """`pmset -g batt` -> {"on_ac": bool|None, "battery_pct": int|None, "has_battery": bool|None, "charging": ...}.

    Now drawing from 'AC Power'
     -InternalBattery-0 (id=22413411)	100%; charged; 0:00 remaining present: true
    """
    out = {"on_ac": None, "battery_pct": None, "has_battery": None, "charging": None}
    if not text:
        return out
    m = re.search(r"drawing from '([^']+)'", text)
    if m:
        src = m.group(1).lower()
        out["on_ac"] = "ac" in src and "battery" not in src
    b = re.search(r"InternalBattery[^\n]*?\s(\d{1,3})%;\s*([^;\n]*)", text)
    if b:
        out["has_battery"] = True
        out["battery_pct"] = int(b.group(1))
        st = b.group(2).strip().lower()
        out["charging"] = st.startswith("charging") or st == "charged" or st.startswith("finishing")
    elif out["on_ac"] is not None:
        out["has_battery"] = False                         # a Mac mini / Studio: AC, no battery line
    return out


def parse_clamshell(text: Optional[str]) -> Optional[bool]:
    """`ioreg -r -k AppleClamshellState -d 4` -> True (lid closed) / False (open) / None (no lid, or unreadable)."""
    m = re.search(r'"AppleClamshellState"\s*=\s*(Yes|No)', text or "")
    if not m:
        return None
    return m.group(1) == "Yes"


def parse_sleep_disabled(text: Optional[str]) -> Optional[bool]:
    """`pmset -g` -> True when system sleep is disabled ("SleepDisabled 1", what Insomnia / `pmset disablesleep 1`
    set), False when it is not, None when pmset could not be read."""
    if text is None:
        return None
    m = re.search(r"^\s*SleepDisabled\s+(\d)", text, re.M)
    return bool(m and m.group(1) == "1")


def _mac_state() -> dict:
    st = parse_pmset_batt(_run(["pmset", "-g", "batt"]))
    st["lid_closed"] = parse_clamshell(_run(["ioreg", "-r", "-k", "AppleClamshellState", "-d", "4"]))
    st["sleep_disabled"] = parse_sleep_disabled(_run(["pmset", "-g"]))
    try:
        st["insomnia_installed"] = any(p.exists() for p in (Path.home() / "Applications" / "Insomnia.app",
                                                            Path("/Applications/Insomnia.app")))
    except OSError:
        st["insomnia_installed"] = None
    return st


# ── Windows ───────────────────────────────────────────────────────────────────

def _win_state() -> dict:
    out = {"on_ac": None, "battery_pct": None, "has_battery": None, "charging": None,
           "lid_closed": None, "sleep_disabled": None}
    try:
        import ctypes

        class _SPS(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                        ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                        ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
        s = _SPS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
            return out
        out["on_ac"] = {0: False, 1: True}.get(int(s.ACLineStatus))
        no_battery = int(s.BatteryFlag) == 128
        out["has_battery"] = None if int(s.BatteryFlag) == 255 else not no_battery
        if not no_battery and int(s.BatteryLifePercent) != 255:
            out["battery_pct"] = int(s.BatteryLifePercent)
        out["charging"] = bool(int(s.BatteryFlag) & 8) if int(s.BatteryFlag) != 255 else None
    except Exception:                                       # noqa: BLE001
        pass
    return out


# ── Linux ─────────────────────────────────────────────────────────────────────

_POWER_SUPPLY = Path("/sys/class/power_supply")
_LID = Path("/proc/acpi/button/lid")


def _linux_state() -> dict:
    out = {"on_ac": None, "battery_pct": None, "has_battery": None, "charging": None,
           "lid_closed": None, "sleep_disabled": None}
    try:
        supplies = list(_POWER_SUPPLY.iterdir()) if _POWER_SUPPLY.is_dir() else []
    except OSError:
        supplies = []
    for d in supplies:
        try:
            kind = (d / "type").read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue
        try:
            if kind == "mains":
                online = (d / "online").read_text(encoding="utf-8").strip() == "1"
                out["on_ac"] = bool(out["on_ac"]) or online
            elif kind == "battery":
                out["has_battery"] = True
                out["battery_pct"] = int((d / "capacity").read_text(encoding="utf-8").strip())
                out["charging"] = (d / "status").read_text(encoding="utf-8").strip().lower() in ("charging", "full")
        except (OSError, ValueError):
            continue
    try:
        for d in (_LID.iterdir() if _LID.is_dir() else []):
            text = (d / "state").read_text(encoding="utf-8")
            out["lid_closed"] = "closed" in text
    except OSError:
        pass
    if out["on_ac"] is None and out["has_battery"] is True:
        out["on_ac"] = bool(out["charging"])
    return out


def state() -> dict:
    """{"on_ac", "battery_pct", "lid_closed", "sleep_disabled", "platform", "has_battery", "charging"} (+
    "insomnia_installed" on a Mac). Whatever cannot be read is None."""
    plat = sys.platform
    if plat == "darwin":
        st = _mac_state()
    elif plat == "win32":
        st = _win_state()
    elif plat.startswith("linux"):
        st = _linux_state()
    else:
        st = {"on_ac": None, "battery_pct": None, "has_battery": None, "charging": None,
              "lid_closed": None, "sleep_disabled": None}
    st["platform"] = plat
    return st


# ── keep awake ────────────────────────────────────────────────────────────────

class _Hold:
    """A keep-awake hold; stop() releases it (twice is fine)."""

    def __init__(self, kind: str = "none", proc=None, thread=None, event=None):
        self.kind, self._proc, self._thread, self._event = kind, proc, thread, event
        self.active = kind != "none"

    def stop(self) -> None:
        self.active = False
        p, self._proc = self._proc, None
        if p is not None:
            try:
                if p.poll() is None:
                    p.terminate()
                    try:
                        p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        p.kill()
            except Exception:                               # noqa: BLE001
                pass
        ev, self._event = self._event, None
        if ev is not None:
            ev.set()
            t = self._thread
            if t is not None and t is not threading.current_thread():
                t.join(timeout=5)


_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def _win_hold() -> _Hold:
    """SetThreadExecutionState belongs to the calling thread and ends with it, so a small thread holds it for the
    render's lifetime and clears it on stop()."""
    ev = threading.Event()
    ready = threading.Event()
    box = {"ok": False}

    def hold():
        try:
            import ctypes
            k = ctypes.windll.kernel32
            box["ok"] = bool(k.SetThreadExecutionState(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED))
            ready.set()
            ev.wait()
            k.SetThreadExecutionState(_ES_CONTINUOUS)
        except Exception:                                   # noqa: BLE001
            ready.set()

    t = threading.Thread(target=hold, name="frontier-keepawake", daemon=True)
    t.start()
    ready.wait(5)
    if not box["ok"]:
        ev.set()
        return _Hold()
    return _Hold("windows", thread=t, event=ev)


def keep_awake(pid: Optional[int] = None, label: str = "this render") -> _Hold:
    """Keep the computer from IDLE-sleeping while `pid` (default: this process) runs.
    macOS: `caffeinate -i -m -w <pid>` (ends by itself if the render dies; -s would only count on AC, and nothing
    stops a lid-close sleep — see warning()). Windows: SetThreadExecutionState(ES_SYSTEM_REQUIRED). Linux: nothing.
    FRONTIER_FAST_KEEPAWAKE=0: no hold."""
    if not _on("FRONTIER_FAST_KEEPAWAKE"):
        return _Hold()
    plat = sys.platform
    if plat == "darwin":
        try:
            p = subprocess.Popen(["caffeinate", "-i", "-m", "-w", str(int(pid or os.getpid()))],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, ValueError):
            return _Hold()
        _say(f"  keep-awake: this Mac will not idle-sleep while {label} runs (caffeinate -i)")
        return _Hold("caffeinate", proc=p)
    if plat == "win32":
        h = _win_hold()
        if h.active:
            _say(f"  keep-awake: Windows will not sleep while {label} runs")
        return h
    return _Hold()


# ── lid-closed renders (macOS, opt-in through the owner's sudoers rule) ──────────────────────────────────────

PMSET = "/usr/bin/pmset"
LID_DIR = Path.home() / ".frontier" / "lidawake"            # one file per render pid + "owner" when Frontier set it
LID_LOG = Path.home() / ".frontier" / "lidawake.log"


def _lid_log(text: str) -> None:
    try:
        LID_DIR.parent.mkdir(parents=True, exist_ok=True)
        import time as _t
        with open(LID_LOG, "a", encoding="utf-8") as f:
            f.write(f"{_t.strftime('%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except (PermissionError, ValueError, OSError):
        return True                                          # exists but not ours to signal: count it as alive


def _live_holders(skip: Optional[int] = None) -> list:
    out = []
    try:
        for f in LID_DIR.glob("pid-*"):
            try:
                pid = int(f.name[4:])
            except ValueError:
                continue
            if pid == skip:
                continue
            if _pid_alive(pid):
                out.append(pid)
            else:
                f.unlink(missing_ok=True)                   # a render that died without cleaning up
    except OSError:
        pass
    return out


def _sudo_pmset(value: int) -> bool:
    """`sudo -n pmset -a disablesleep <value>`: True only when the owner's NOPASSWD rule let it run."""
    try:
        p = subprocess.run(["sudo", "-n", PMSET, "-a", "disablesleep", str(int(value))],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    return p.returncode == 0


def _sleep_disabled_now() -> Optional[bool]:
    return parse_sleep_disabled(_run([PMSET, "-g"]))


def release_lid(pid: Optional[int] = None, why: str = "render ended") -> bool:
    """Drop `pid`'s claim; turn sleep back on when Frontier turned it off and no other render holds it. Idempotent.
    True when sleep was turned back on."""
    if pid is not None:
        try:
            (LID_DIR / f"pid-{int(pid)}").unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
    owner = LID_DIR / "owner"
    if not owner.exists() or _live_holders():
        return False
    if _sudo_pmset(0):
        owner.unlink(missing_ok=True)
        _lid_log(f"sleep turned back on ({why})")
        _say(f"  lid-closed render: sleep turned back on ({why})")
        return True
    _lid_log(f"could not turn sleep back on ({why}) — run: sudo pmset -a disablesleep 0")
    return False


def low_battery(st: dict, floor: Optional[float] = None) -> bool:
    """On battery at or below the floor (FRONTIER_LIDAWAKE_MIN_BATTERY, default 15 %)."""
    if floor is None:
        try:
            floor = float(os.environ.get("FRONTIER_LIDAWAKE_MIN_BATTERY", "15") or 15)
        except ValueError:
            floor = 15.0
    pct = st.get("battery_pct")
    return st.get("on_ac") is False and pct is not None and float(pct) <= float(floor)


def _watch(pid: int) -> None:
    """Detached helper (python power.py --lid-watch PID): wait for the render to end however it ends, giving sleep
    back on low battery on the way; then release."""
    import time as _t
    gave_back = False
    while _pid_alive(pid):
        if not gave_back and (LID_DIR / "owner").exists():
            try:
                if low_battery(state()):
                    if _sudo_pmset(0):
                        (LID_DIR / "owner").unlink(missing_ok=True)
                        _lid_log(f"battery low — sleep turned back on while render {pid} still runs")
                        gave_back = True
            except Exception:                               # noqa: BLE001
                pass
        _t.sleep(30)
    release_lid(pid, why=f"render {pid} ended")


def lid_awake(pid: Optional[int] = None, label: str = "this render") -> _Hold:
    """Keep a CLOSED Mac awake while `pid` runs — only with the owner's sudoers rule (see the module docstring).
    Returns a hold whose stop() gives sleep back (when Frontier took it). Never asks for a password."""
    if sys.platform != "darwin" or not _on("FRONTIER_FAST_LIDAWAKE"):
        return _Hold()
    pid = int(pid or os.getpid())
    try:
        LID_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        return _Hold()
    release_lid(None, why="a previous render left it off")  # stale claim from a crash: clean first
    before = _sleep_disabled_now()
    owner = LID_DIR / "owner"
    if before and not owner.exists():
        _say(f"  lid-closed render: sleep is already disabled (Insomnia or by hand) — Frontier leaves it as it is")
        return _Hold()
    if low_battery(state()):
        _say(f"  lid-closed render: battery is low — sleep stays on (plug in the charger)")
        return _Hold()
    if not before:
        if not _sudo_pmset(1):
            _say("  lid-closed render: not set up — closing the lid will pause the render "
                 "(one-time setup: README-SPEED.md, \"Render with the lid closed\")")
            return _Hold()
        owner.write_text(str(pid), encoding="utf-8")
        _lid_log(f"sleep disabled for render {pid} ({label})")
    try:
        (LID_DIR / f"pid-{pid}").write_text(label[:200], encoding="utf-8")
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--lid-watch", str(pid)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
    except (OSError, ValueError):
        pass
    _say(f"  lid-closed render: this Mac stays awake with the lid closed while {label} runs "
         f"(sleep comes back when it ends; keep it on a desk, not in a bag)")

    class _LidHold(_Hold):
        def stop(self) -> None:
            if self.active:
                self.active = False
                release_lid(pid)
    return _LidHold("lid")


# ── the warning ───────────────────────────────────────────────────────────────

def _eta(eta_min) -> str:
    try:
        m = float(eta_min)
    except (TypeError, ValueError):
        return ""
    if m <= 0:
        return ""
    if m >= 90:
        return f" It needs about {m / 60:.1f} more hours."
    return f" It needs about {int(round(m))} more minutes."


def warning(eta_min=None, st: Optional[dict] = None) -> Optional[str]:
    """One English sentence for the UI / Telegram when the render may stop because the computer sleeps, else None.

    - on battery: the render stops when the lid closes or the battery runs out (the 10-09 render lost 311 min so);
    - on a Mac on AC with sleep not disabled: closing the lid still puts it to sleep;
    - Insomnia (SleepDisabled 1) on AC: nothing to say. On battery with Insomnia: only a low-battery warning.
    FRONTIER_FAST_POWERWARN=0: always None."""
    if not _on("FRONTIER_FAST_POWERWARN"):
        return None
    s = st if st is not None else state()
    plat = s.get("platform") or sys.platform
    on_ac, pct = s.get("on_ac"), s.get("battery_pct")
    lid, nosleep = s.get("lid_closed"), s.get("sleep_disabled")
    eta = _eta(eta_min)
    farm = "send the job to the render farm"
    if plat == "darwin":
        if on_ac is False:
            batt = f" ({pct} %)" if pct is not None else ""
            if nosleep:
                if pct is not None and pct < 25:
                    return (f"This Mac is on battery{batt}. Sleep is disabled, but the render stops when the battery "
                            f"runs out.{eta} Plug in the charger or {farm}.")
                return None
            return (f"This Mac is on battery{batt}. If the lid closes or the battery runs out, the render stops."
                    f"{eta} Plug in the charger, keep the lid open, install Insomnia to keep it awake with the lid "
                    f"closed, or {farm}.")
        if nosleep:
            return None
        if s.get("has_battery") is False:
            return None                                     # a desktop Mac: no lid
        if lid is True:
            return None                                     # running with the lid closed on AC: an external display keeps it up
        if on_ac is True:
            return (f"Closing the lid will put this Mac to sleep and pause the render.{eta} Keep the lid open, "
                    f"install Insomnia to keep it awake with the lid closed, or {farm}.")
        return None
    if plat == "win32":
        if on_ac is False:
            batt = f" ({pct} %)" if pct is not None else ""
            return (f"This computer is on battery{batt}. If it sleeps or the battery runs out, the render stops."
                    f"{eta} Plug in the charger or {farm}.")
        return None
    return None


if __name__ == "__main__":                                  # python power.py --lid-watch PID (started by lid_awake)
    if len(sys.argv) == 3 and sys.argv[1] == "--lid-watch":
        _watch(int(sys.argv[2]))
