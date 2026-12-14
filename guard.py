"""guard — keeps a render from taking the computer down (Frontier 6, plan item W0).

The Mac crashed three times on 09-25 and again on 10-03 01:01: ten sessions, swap at 15-20 GB for an hour, then one more
headless Chromium took the free memory level from 44 % to 4 % in a minute and the kernel watchdog rebooted it. The
SIGSTOP watchdog that used to sit outside Frontier (~/.frontier-learn/memguard.py) is gone, so the safety net now lives
here and every render starts its own:

    import guard
    wd = guard.start_watchdog(job_dir, "Kim day CZ")     # watches memory level, swap and free disk
    try:
        ...render...
    finally:
        wd.stop()                                         # resumes anything it paused

    with guard.heavy_lock("final mux"):                    # one whole-film ffmpeg pass at a time on this computer
        ...ffmpeg...

    guard.pressure()                  # {"level": 48, "swap_gb": 4.8, "disk_free_gb": 25.1, ...}
    guard.room_ok(min_disk_gb=12)     # (True, "...") / (False, "free disk 9.8 GB < 12 GB")
    guard.wait_for_room("stage 3")    # waits (at most FRONTIER_ROOM_MAX_WAIT_S) for memory and disk
    guard.stage_room("stage 3", job)  # the disk check before a stage that writes gigabytes (waits only when it helps)

Watchdog rules (the crash lessons; the thresholds of the old ~/.frontier-learn/memguard.py, plan item W0):
- PAUSE (SIGSTOP) this render's heavy child processes (ffmpeg, Chromium, ...) when the memory level is <= 15 %, or swap
  grew >= 1 GB in the last minute while the level is <= 25 %, or the free disk is < 4 GB (HARD: everything waits).
  Only this render's own process tree is touched (not a video the pipelined queue started early: that process has its
  own watchdog); nothing is ever killed. A process that something else already stopped is left alone.
- SLOW DOWN, never stop (2026-10-21, 16 GB Macs): swap above the cap (the larger of 14 GB and the computer's RAM) while
  the level is below 35 % or swap is still growing is SOFT: one heavy group of this render keeps running and the rest
  wait. JamesWatson's 16 GB Mac sat at 16-18 GB of swap for hours; the old 14 GB cap paused everything 9 times in 15
  minutes, and with nothing left running a "hold" could last until the level reached 40 %.
- RESUME one process group at a time (a Chromium with its helpers is one group), at least 10 s apart, after 30 s
  without a critical reading, and only on a reading that is fully healthy: level >= 35 % (>= 40 % while swap is above
  the cap), swap not growing, disk >= 6 GB. A reading that cannot be taken is never healthy — paused stays paused until
  the guard can see the machine again (or the render stops the watchdog). Outside a HARD squeeze a render with nothing
  running gets one group back (at most one per 10 s), so a tight machine is slower, not stuck.
- Swap above the cap alone does not pause (macOS keeps stale swap for hours; memguard's unconditional rule paused and
  resumed every few seconds there): it slows down together with low memory or growth, and it raises the resume level.
- While it pauses or slows a render it says so in the Studio (wait_begin: "memory" / "disk"), with what to do.
- Linux pods read the cgroup memory limit (the host's /proc/meminfo only when there is none); Windows gets a no-op
  watchdog (no SIGSTOP there).

Switches: FRONTIER_FAST_WATCHDOG=0 (no watchdog), FRONTIER_FAST_HEAVYLOCK=0 (no machine lock), FRONTIER_FAST_ROOMGATE=0
(room_ok / wait_for_room / stage_room always say yes). Thresholds: FRONTIER_WATCHDOG_PAUSE_LEVEL (15), _MAX_SWAP_GB
(max(14, RAM GB)), _SWAP_LEVEL (25), _SWAP_GROWTH_GB (1.0 per _SWAP_WINDOW_S 60), _MIN_DISK_GB (4), _RESUME_LEVEL (35),
_SWAP_RESUME_MARGIN (5), _RESUME_DISK_GB (6), _RESUME_GAP_S (10), _SETTLE_S (30), _POLL_S (5), _SOFT_KEEP (1: heavy
groups left running in a soft squeeze; 0 = pause them all as before), _HEAVY (comma list of process-name pieces). Lock: FRONTIER_RENDER_LOCK (file; default ~/.frontier/heavy.lock), FRONTIER_HEAVY_SLOTS (1),
FRONTIER_HEAVY_LOCK_WAIT_S (3600). Room: FRONTIER_ROOM_MIN_LEVEL (25), FRONTIER_STAGE_MIN_DISK_GB (8 GB; NOT timeline.py's FRONTIER_MIN_FREE_DISK_GB, which decides whether a timeline render is refused),
FRONTIER_ROOM_MAX_WAIT_S (300), FRONTIER_ROOM_RETRY_S (600: after a wait that ran out, the next one within this time
goes on at once). Renders on this computer: FRONTIER_RENDER_REGISTRY (folder; default ~/.frontier/renders).
Pipelined queue (F9, used by app.py; section at the end): FRONTIER_FAST_PIPELINE_QUEUE (default 0 = off until
measured), FRONTIER_PIPELINE_QUEUE_AT (assembly | graphics | start: "start" lets an early video begin as soon as a
video is rendering, whatever its stage), FRONTIER_PIPELINE_SLOTS (1-4, default 1: how many queued videos may gather
their script, voice and footage early at once — graphics and assembly stay one video at a time),
FRONTIER_PIPELINE_MIN_LEVEL (35), FRONTIER_PIPELINE_MIN_DISK_GB (20).
"""
import collections
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

try:
    import speedlog
except ImportError:                                         # pragma: no cover - shipped together
    speedlog = None

try:
    import cpus as _cpus
except ImportError:                                         # pragma: no cover
    _cpus = None

GB = 1024.0 ** 3
_MEMINFO = Path("/proc/meminfo")
_PROC = Path("/proc")


# ── small helpers ─────────────────────────────────────────────────────────────

def _say(text: str) -> None:
    if speedlog is not None:
        speedlog.say(text)
    else:                                                   # pragma: no cover
        try:
            print(text, flush=True)
        except Exception:                                   # noqa: BLE001
            pass


def _event(kind: str, job_dir=None, **fields) -> None:
    if speedlog is not None:
        speedlog.event(kind, job_dir=job_dir, **fields)


def _on(name: str) -> bool:
    return os.environ.get(name, "1") != "0"


def _envf(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return float(default)


def _run(cmd: list, timeout: float = 5.0) -> Optional[str]:
    """stdout of a short command, or None when it cannot run / fails / times out."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if p.returncode != 0 and not p.stdout:
        return None
    return p.stdout


def _fmt(v, nd: int = 1) -> str:
    return "?" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


# ── readings ──────────────────────────────────────────────────────────────────

def parse_swapusage(text: str) -> Optional[float]:
    """GB of swap in use from `sysctl vm.swapusage` ("total = 6144.00M  used = 4910.94M  free = ...")."""
    m = re.search(r"used\s*=\s*([\d.]+)\s*([KMGT]?)", text or "")
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    unit = m.group(2) or "M"
    return v * {"K": 1.0 / (1024 * 1024), "M": 1.0 / 1024, "G": 1.0, "T": 1024.0}[unit]


def _mac_mem() -> tuple:
    """(memory level %, swap GB) from sysctl; None for whatever cannot be read."""
    out = _run(["sysctl", "-n", "kern.memorystatus_level", "vm.swapusage"])
    level = swap = None
    for line in (out or "").splitlines():
        line = line.strip()
        if not line:
            continue
        if "used" in line:
            swap = parse_swapusage(line)
        elif re.fullmatch(r"\d{1,3}", line):
            level = int(line)
    return level, swap


def _meminfo(text: str) -> dict:
    out = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(":"):
            try:
                out[parts[0][:-1]] = float(parts[1]) * 1024.0   # kB -> bytes
            except ValueError:
                continue
    return out


def _read(path: Path) -> Optional[str]:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None


def _cgroup_mem_level(host_total: Optional[float]) -> Optional[float]:
    """Free % inside this process's cgroup memory limit (v2 memory.max, v1 memory.limit_in_bytes); None = no limit."""
    best = None
    dirs = _cpus._cgroup_dirs() if _cpus is not None else [Path("/sys/fs/cgroup")]
    for d in dirs:
        lim, cur = _read(d / "memory.max"), _read(d / "memory.current")
        if not lim or lim == "max" or not cur:
            continue
        try:
            limit, used = float(lim), float(cur)
        except ValueError:
            continue
        if limit <= 0 or (host_total and limit >= host_total):
            continue
        stat = _meminfo_stat(_read(d / "memory.stat"))
        used = max(0.0, used - stat.get("inactive_file", 0.0))
        lv = max(0.0, 100.0 * (limit - used) / limit)
        best = lv if best is None else min(best, lv)
    v1 = _cpus._cgroup_dirs("memory") if _cpus is not None else []
    for d in v1:
        lim, cur = _read(d / "memory.limit_in_bytes"), _read(d / "memory.usage_in_bytes")
        if not lim or not cur:
            continue
        try:
            limit, used = float(lim), float(cur)
        except ValueError:
            continue
        if limit <= 0 or limit > 2 ** 60 or (host_total and limit >= host_total):
            continue
        stat = _meminfo_stat(_read(d / "memory.stat"))
        used = max(0.0, used - stat.get("total_inactive_file", stat.get("inactive_file", 0.0)))
        lv = max(0.0, 100.0 * (limit - used) / limit)
        best = lv if best is None else min(best, lv)
    return best


def _meminfo_stat(text: Optional[str]) -> dict:
    out = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) == 2:
            try:
                out[parts[0]] = float(parts[1])
            except ValueError:
                continue
    return out


def _linux_mem() -> tuple:
    """(free %, swap GB): free % inside the cgroup memory limit when there is one (a pod: /proc/meminfo there shows
    the shared host, which a pod can neither change nor be blamed for), else host MemAvailable/MemTotal."""
    mi = _meminfo(_read(_MEMINFO) or "")
    level = None
    total, avail = mi.get("MemTotal"), mi.get("MemAvailable")
    try:
        cg = _cgroup_mem_level(total)
    except Exception:                                       # noqa: BLE001
        cg = None
    if cg is not None:
        level = cg
    elif total and avail is not None:
        level = 100.0 * avail / total
    swap = None
    if "SwapTotal" in mi and "SwapFree" in mi:
        swap = max(0.0, (mi["SwapTotal"] - mi["SwapFree"]) / GB)
    return (None if level is None else int(round(level))), swap


def _windows_mem() -> tuple:
    try:
        import ctypes

        class _MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        st = _MS()
        st.dwLength = ctypes.sizeof(_MS)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) or not st.ullTotalPhys:
            return None, None
        return int(round(100.0 * st.ullAvailPhys / st.ullTotalPhys)), None
    except Exception:                                       # noqa: BLE001
        return None, None


_DF_BUSY: dict = {}


def _free_gb(path, timeout: float = 3.0) -> Optional[float]:
    """Free GB on the volume holding `path` (its nearest existing parent). Read in a side thread: a stalled external
    disk (the T7's exFAT hang) must not freeze the watchdog."""
    p = Path(str(path))
    for _ in range(64):
        if p.exists() or p.parent == p:
            break
        p = p.parent
    key = str(p)
    busy = _DF_BUSY.get(key)
    if busy is not None and busy.is_alive():              # the last read of this volume still hangs: unknown
        return None
    box = {}

    def work():
        try:
            box["v"] = shutil.disk_usage(key).free / GB
        except OSError:
            pass

    t = threading.Thread(target=work, name="guard-df", daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        _DF_BUSY[key] = t
    else:
        _DF_BUSY.pop(key, None)
    return box.get("v")


def _mem_reader() -> tuple:
    """(level, swap_gb, source) for this platform."""
    plat = sys.platform
    if plat == "darwin":
        level, swap = _mac_mem()
        return level, swap, "sysctl"
    if plat.startswith("linux"):
        level, swap = _linux_mem()
        return level, swap, "proc"
    if plat == "win32":
        level, swap = _windows_mem()
        return level, swap, "win32"
    return None, None, "none"


def pressure(path=None) -> dict:
    """{"level": free memory % (macOS kern.memorystatus_level, Linux MemAvailable or the cgroup limit, Windows
    100 - memory load), "swap_gb": swap in use, "disk_free_gb": the smaller of the job's volume and the home volume
    (swap lives there on a Mac), "source", "platform", "t"}. Any value that cannot be read is None."""
    level, swap, source = _mem_reader()
    paths = []
    first = path or (speedlog.get_job() if speedlog is not None else None)
    if first:
        paths.append(Path(str(first)))
    paths.append(Path.home())
    frees = [f for f in (_free_gb(p) for p in paths) if f is not None]
    return {"level": level, "swap_gb": None if swap is None else round(swap, 2),
            "disk_free_gb": round(min(frees), 2) if frees else None,
            "source": source, "platform": sys.platform, "t": round(time.time(), 3)}


_RAM: dict = {}


def ram_gb() -> Optional[float]:
    """This computer's physical memory in GB (sysctl hw.memsize on a Mac, MemTotal on Linux, GlobalMemoryStatusEx on
    Windows), read once; None when it cannot be read."""
    if "gb" in _RAM:
        return _RAM["gb"]
    gb = None
    try:
        if sys.platform == "darwin":
            out = _run(["sysctl", "-n", "hw.memsize"])
            gb = int((out or "").strip()) / GB if (out or "").strip().isdigit() else None
        elif sys.platform.startswith("linux"):
            total = _meminfo(_read(_MEMINFO) or "").get("MemTotal")
            gb = total / GB if total else None
        elif sys.platform == "win32":
            import ctypes

            class _MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = _MS()
            st.dwLength = ctypes.sizeof(_MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) and st.ullTotalPhys:
                gb = st.ullTotalPhys / GB
    except Exception:                                       # noqa: BLE001 - unknown
        gb = None
    _RAM["gb"] = round(gb, 1) if gb else None
    return _RAM["gb"]


def swap_cap_gb(ram: Optional[float] = None) -> float:
    """The swap above which memory counts as tight (FRONTIER_WATCHDOG_MAX_SWAP_GB; default the larger of 14 GB and the
    computer's RAM). 14 GB was measured on a 24 GB MacBook; a 16 GB Mac with a few apps open keeps 16-18 GB of swap
    for hours (JamesWatson 10-18), and below the cap it is only swap that macOS has not given back yet."""
    raw = os.environ.get("FRONTIER_WATCHDOG_MAX_SWAP_GB", "").strip()
    if raw:
        try:
            return float(raw)
        except ValueError:
            pass
    ram = ram_gb() if ram is None else ram
    return max(14.0, float(round(ram))) if ram else 14.0


# ── what a render is waiting for (the Studio says it, with what to do) ─────────────────────────────────────────
# Every wait that holds a render up — the browser gate (motion.py), the watchdog's pause or slow-down, a wait for disk
# room, a provider that hangs, a step that runs far longer than usual — registers here while it lasts. The app puts
# the most important one on /api/status and /api/queue ("waiting"); a render in another process (an early video of the
# pipelined queue) is read from <job>/_waiting.json. Never raises; nothing here ever waits itself.
#
#     tok = guard.wait_begin("disk", "Free disk is low — 6.1 GB free", sub="Free 2 GB ...", job_dir=job)
#     guard.wait_update(tok, text="...")
#     guard.wait_end(tok)
#     with guard.waiting("provider", "ai33 voice is not answering"): ...
WAIT_FILE = "_waiting.json"
WAIT_KINDS = ("memory", "disk", "browser", "claude", "provider", "lock", "slow")   # most important first
_WAITS: dict = {}
_WAITS_LOCK = threading.Lock()
_WAIT_SEQ = [0]


def _wait_job(job_dir) -> str:
    jd = job_dir or (speedlog.get_job() if speedlog is not None else None)
    return str(jd) if jd else ""


def _wait_write(job: str) -> None:
    """<job>/_waiting.json: this process's current waits for that job (an empty list once they are over)."""
    if not job:
        return
    try:
        d = Path(job)
        if not d.is_dir():                                  # a deleted job folder is never re-created
            return
        with _WAITS_LOCK:
            rows = [dict(r) for r in _WAITS.values() if r.get("job") == job]
        tmp = d / f".{WAIT_FILE}.{os.getpid()}.tmp"
        tmp.write_text(json.dumps({"pid": os.getpid(), "t": round(time.time(), 1), "waits": rows},
                                  ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(tmp, d / WAIT_FILE)
    except Exception:                                       # noqa: BLE001 - telling never stops a render
        pass


def wait_begin(kind: str, text: str, sub: str = "", job_dir=None, **fields) -> Optional[int]:
    """Register a wait (see the note above); returns its token, or None when it could not be kept."""
    try:
        job = _wait_job(job_dir)
        with _WAITS_LOCK:
            _WAIT_SEQ[0] += 1
            tok = _WAIT_SEQ[0]
            rec = {k: v for k, v in fields.items() if isinstance(v, (str, int, float, bool)) or v is None}
            rec.update(kind=str(kind or "slow"), text=str(text or "")[:300], sub=str(sub or "")[:500],
                       since=round(time.time(), 1), job=job, pid=os.getpid())
            _WAITS[tok] = rec
        _wait_write(job)
        return tok
    except Exception:                                       # noqa: BLE001
        return None


def wait_update(tok, **changes) -> None:
    """Change a registered wait's text, sub or fields (kind and since stay)."""
    try:
        with _WAITS_LOCK:
            rec = _WAITS.get(tok)
            if rec is None:
                return
            for k, v in changes.items():
                if k in ("kind", "since", "job", "pid") or not (isinstance(v, (str, int, float, bool)) or v is None):
                    continue
                rec[k] = v[:500] if isinstance(v, str) else v
            job = rec.get("job", "")
        _wait_write(job)
    except Exception:                                       # noqa: BLE001
        pass


def wait_end(tok) -> None:
    try:
        with _WAITS_LOCK:
            rec = _WAITS.pop(tok, None)
        if rec is not None:
            _wait_write(rec.get("job", ""))
    except Exception:                                       # noqa: BLE001
        pass


@contextlib.contextmanager
def waiting(kind: str, text: str, sub: str = "", job_dir=None, **fields):
    tok = wait_begin(kind, text, sub, job_dir, **fields)
    try:
        yield tok
    finally:
        wait_end(tok)


def _wait_rank(w: dict) -> tuple:
    kind = str(w.get("kind") or "slow")
    hard = 0 if w.get("hard") else 1
    return (WAIT_KINDS.index(kind) if kind in WAIT_KINDS else len(WAIT_KINDS), hard, -float(w.get("since") or 0))


def current_waits(job_dir=None, started: Optional[float] = None) -> list:
    """What the render of this job folder waits for now, most important first: this process's waits, else the
    job's _waiting.json when the process that wrote it still runs (and wrote it after `started`). job_dir None: every
    wait in this process."""
    try:
        job = str(job_dir) if job_dir else ""
        name = Path(job).name if job else ""

        def mine(r):                    # the same folder, or the same video's folder name (the app's slug)
            j = str(r.get("job") or "")
            return not job or j == job or (bool(j) and Path(j).name == name)
        with _WAITS_LOCK:
            rows = [dict(r) for r in _WAITS.values() if mine(r)]
        if not rows and job:
            p = Path(job) / WAIT_FILE
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                fresh = started is None or p.stat().st_mtime >= float(started) - 5.0
                pid = int(d.get("pid") or 0)
                if fresh and pid and pid != os.getpid() and pid_alive(pid) is not False:
                    rows = [r for r in (d.get("waits") or []) if isinstance(r, dict)]
            except (OSError, ValueError, TypeError, AttributeError):
                rows = []
        return sorted(rows, key=_wait_rank)
    except Exception:                                       # noqa: BLE001
        return []


# ── admission: is there room to start something heavy? ───────────────────────

def disk_floor_gb() -> float:
    """The free-disk floor below which the watchdog pauses a render (FRONTIER_WATCHDOG_MIN_DISK_GB, 4 GB). It was 12 GB
    until 2026-10-12: the zw_stalin test sat paused ~70 min at 11.9 GB free with memory fine — a paused render frees
    nothing, and the near-full case is what matters (swap filling the disk)."""
    return _envf("FRONTIER_WATCHDOG_MIN_DISK_GB", 4)


def stage_disk_gb() -> float:
    """Free disk wanted before a heavy step (FRONTIER_STAGE_MIN_DISK_GB; default: the watchdog's floor, 12 GB).
    Deliberately not timeline.py's FRONTIER_MIN_FREE_DISK_GB: that one decides whether a timeline render is refused
    (Robin's .env sets 20), and reused here it made every render wait twice for space nothing was going to free."""
    return _envf("FRONTIER_STAGE_MIN_DISK_GB", 8)


def _room_check(min_level=None, min_disk_gb=None, path=None, reading: Optional[dict] = None) -> tuple:
    """(ok, reason, what is short: '' | 'memory' | 'disk', reading)."""
    if not _on("FRONTIER_FAST_ROOMGATE"):
        return True, "room check off (FRONTIER_FAST_ROOMGATE=0)", "", reading or {}
    r = reading if reading is not None else pressure(path)
    need_level = _envf("FRONTIER_ROOM_MIN_LEVEL", 25) if min_level is None else float(min_level)
    need_disk = stage_disk_gb() if min_disk_gb is None else float(min_disk_gb)
    level, disk = r.get("level"), r.get("disk_free_gb")
    if r.get("source") != "none":
        if level is None:
            return False, "memory level could not be read", "memory", r
        if level < need_level:
            return False, f"memory level {_fmt(level)} % < {need_level:g} %", "memory", r
    if need_disk > 0:
        if disk is None:
            return False, "free disk could not be read", "disk", r
        if disk < need_disk:
            return False, f"free disk {disk:.1f} GB < {need_disk:g} GB", "disk", r
    return True, f"memory level {_fmt(level)} %, {_fmt(disk)} GB free", "", r


def room_ok(min_level=None, min_disk_gb=None, path=None, reading: Optional[dict] = None) -> tuple:
    """(ok, reason): enough free memory (level >= FRONTIER_ROOM_MIN_LEVEL, 25 %) and disk (>= stage_disk_gb(),
    FRONTIER_STAGE_MIN_DISK_GB, default the watchdog's 12 GB floor) to start a heavy step. A memory reader that fails
    is not room; a platform with no reader at all only gets the disk check. FRONTIER_FAST_ROOMGATE=0: always
    (True, ...)."""
    ok, why, _, _ = _room_check(min_level, min_disk_gb, path, reading)
    return ok, why


_VAIN = {"t": 0.0}                  # when a wait for room last ran out (the next one soon after goes on at once)


def _waiting_helps(short: str, reading: dict, job_dir=None) -> tuple:
    """(helps, why not): waiting for DISK only helps when it is below the watchdog's floor (a person may free some;
    the watchdog would pause the step anyway) or another render on this computer could finish and free space."""
    if short != "disk":
        return True, ""                                     # memory: other programs come and go
    disk = reading.get("disk_free_gb")
    if disk is None or disk < disk_floor_gb():
        return True, ""
    try:
        others = other_renders()
    except Exception:                                       # noqa: BLE001
        others = []
    if others:
        return True, ""
    return False, (f"nothing else renders on this computer, so waiting would not free any; the watchdog pauses this "
                   f"render if the disk drops below {disk_floor_gb():g} GB")


def wait_for_room(label: str, min_level=None, min_disk_gb=None, max_wait_s=None, path=None, job_dir=None,
                  poll_s: float = 5.0, say: Optional[Callable] = None) -> bool:
    """Wait until room_ok(); True when there is room, False when it goes on without: FRONTIER_ROOM_MAX_WAIT_S (300 s)
    ran out (a check that never lets go would hang every render on a full disk forever), a wait ran out less than
    FRONTIER_ROOM_RETRY_S (600 s) ago (waiting again per step would only multiply it), or only the disk is short, it
    is above the watchdog's floor and nothing else on this computer renders (nothing would free it)."""
    say = say or _say
    limit = _envf("FRONTIER_ROOM_MAX_WAIT_S", 300) if max_wait_s is None else float(max_wait_s)
    t0, told = time.time(), 0.0
    first = True
    tok = None
    try:
        while True:
            ok, why, short, r = _room_check(min_level, min_disk_gb, path or job_dir)
            waited = time.time() - t0
            if ok:
                if told:
                    say(f"  room again for {label} after {waited:.0f} s ({why})")
                    _event("room_wait", job_dir, label=label, s=round(waited, 1), ok=True)
                return True
            if first:
                first = False
                helps, why_not = _waiting_helps(short, r, job_dir)
                recent = time.time() - _VAIN["t"]
                if helps and _VAIN["t"] and recent < _envf("FRONTIER_ROOM_RETRY_S", 600):
                    helps, why_not = False, f"a wait for room ran out {recent / 60:.0f} min ago"
                if not helps:
                    say(f"  no room for {label} ({why}) — going on: {why_not}")
                    _event("room_wait", job_dir, label=label, s=0.0, ok=False, reason=why, skipped=why_not)
                    return False
            if waited >= limit:
                _VAIN["t"] = time.time()
                say(f"  still no room for {label} after {waited / 60:.0f} min ({why}) — going on anyway")
                _event("room_wait", job_dir, label=label, s=round(waited, 1), ok=False, reason=why)
                return False
            text, sub = _room_words(label, short, r, min_level, min_disk_gb, limit - waited)
            if tok is None:
                tok = wait_begin(short or "disk", text, sub, job_dir or path, by="room")
            elif time.time() - told >= 60:
                wait_update(tok, text=text, sub=sub)
            if time.time() - told >= 60:
                say(f"  waiting for room before {label}: {why}")
                told = time.time()
            time.sleep(max(0.05, min(float(poll_s), limit - waited)))
    finally:
        if tok is not None:
            wait_end(tok)


def _room_words(label: str, short: str, r: dict, min_level=None, min_disk_gb=None, left_s: float = 0.0) -> tuple:
    """(text, sub) for the Studio while wait_for_room waits: what is short, how much to free, how long at most."""
    left = f"Frontier waits at most {max(1, int(round(left_s / 60)))} more min, then goes on anyway."
    if short == "disk":
        disk = r.get("disk_free_gb")
        need_gb = stage_disk_gb() if min_disk_gb is None else float(min_disk_gb)
        more = max(1.0, need_gb - float(disk or 0.0))
        return (f"Not enough free disk before {label} — {_fmt(disk)} GB free, {need_gb:g} GB wanted",
                f"Free about {more:.0f} GB (empty the Trash, delete old videos in Frontier's output folder). " + left)
    level = r.get("level")
    need = _envf("FRONTIER_ROOM_MIN_LEVEL", 25) if min_level is None else float(min_level)
    return (f"Waiting for free memory before {label} — {_fmt(level)} % free, {need:g} % wanted",
            "Close other apps (browsers with many tabs, other Claude sessions). " + left)


def stage_room(label: str, job_dir=None, say: Optional[Callable] = None, reading: Optional[dict] = None) -> tuple:
    """The free-disk check before a stage that writes gigabytes (make_video stages 3 and 4): one log line either way.
    Below stage_disk_gb() it waits — at most FRONTIER_STAGE_ROOM_WAIT_S (300 s) — only when that can help (below the
    watchdog's floor, or another render on this computer could free space); otherwise it says so and goes on, and the
    watchdog handles a real squeeze. Memory is the watchdog's job. (ok, reason); never raises."""
    say = say or _say
    try:
        if not _on("FRONTIER_FAST_ROOMGATE"):
            return True, "room check off (FRONTIER_FAST_ROOMGATE=0)"
        jd = job_dir or (speedlog.get_job() if speedlog is not None else None)
        r = reading if reading is not None else pressure(jd)
        ok, why, _, _ = _room_check(min_level=0, reading=dict(r, source="none"))
        say(f"  room check before {label}: {why}")
        _event("room_check", jd, label=label, ok=bool(ok), reason=why, disk_free_gb=r.get("disk_free_gb"))
        if ok or r.get("disk_free_gb") is None:
            return True, why
        got = wait_for_room(label, min_level=0, max_wait_s=_envf("FRONTIER_STAGE_ROOM_WAIT_S", 300), path=jd,
                            job_dir=jd, say=say)
        return got, why
    except Exception as e:                                  # noqa: BLE001 - a check, never the end of a render
        return True, f"room check skipped — {type(e).__name__}: {str(e)[:80]}"


# ── preflight: what a render needs, checked in seconds before it starts (VidLift spec §5, 2026-10-21) ──────────────
# A render that could not finish found out hours in: Algrow without credit, ai33 down, a Claude login that had run out,
# a full disk, a style's engine folder missing. preflight() runs the checks a job's own steps need side by side, each
# in its own daemon thread, the whole within FRONTIER_PREFLIGHT_BUDGET_S (10 s). Every row is {need, level, ok, ms,
# text, fix}: "stop" (the start waits until it is fixed), "warn" (it starts; the report says so) or "ok". A check that
# raises, answers nonsense or is not back in time is a "warn" — never a stop on what could not be checked.
# preflight.py builds the job's checks (voice, Claude, footage, modules); the disk check lives here.
PREFLIGHT_LEVELS = ("stop", "warn", "ok")


def preflight(checks: list, budget_s: Optional[float] = None) -> list:
    """checks = [(need, fn)], fn() -> (level, text, fix). Returns one row per check, in the given order. Never
    raises; a hung check is left behind in its daemon thread (it cannot hold the start or the program's exit)."""
    budget = _envf("FRONTIER_PREFLIGHT_BUDGET_S", 10) if budget_s is None else float(budget_s)
    checks = [(str(n), fn) for n, fn in (checks or [])]
    box = [None] * len(checks)

    def work(i, fn):
        t0 = time.time()
        try:
            box[i] = (fn(), None, time.time() - t0)
        except Exception as e:                              # noqa: BLE001 - a check that fails says so
            box[i] = (None, e, time.time() - t0)
    threads = [threading.Thread(target=work, args=(i, fn), name=f"preflight-{n}"[:40], daemon=True)
               for i, (n, fn) in enumerate(checks)]
    end = time.time() + budget
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, end - time.time()))
    rows = []
    for (need, _fn), got in zip(checks, box):
        if got is None:
            level, text, fix, s = "warn", f"not checked: no answer within {budget:g} s", "", budget
        else:
            out, err, s = got
            if err is not None:
                level, text, fix = "warn", f"not checked: {type(err).__name__}: {str(err)[:120]}", ""
            elif isinstance(out, (tuple, list)) and len(out) == 3:
                level, text, fix = out
                level = str(level) if str(level) in PREFLIGHT_LEVELS else "warn"
            else:
                level, text, fix = "warn", "not checked: the check gave no verdict", ""
        rows.append({"need": need, "level": level, "ok": level == "ok", "ms": int(round(s * 1000)),
                     "text": str(text or ""), "fix": str(fix or "")})
    return rows


def preflight_verdict(rows: list) -> str:
    """"stop" when any row stops the start, else "warn" when any warns, else "ok"."""
    levels = {str((r or {}).get("level")) for r in rows or []}
    return "stop" if "stop" in levels else "warn" if "warn" in levels else "ok"


def disk_need_gb(minutes) -> float:
    """What a render of `minutes` writes at most, roughly: 3 GB + 0.5 GB a minute of narration (footage, segments, the
    joined picture, the film and its copy) — FRONTIER_PREFLIGHT_DISK_BASE_GB / _PER_MIN_GB."""
    try:
        m = max(0.0, float(minutes or 0))
    except (TypeError, ValueError):
        m = 0.0
    return _envf("FRONTIER_PREFLIGHT_DISK_BASE_GB", 3) + _envf("FRONTIER_PREFLIGHT_DISK_PER_MIN_GB", 0.5) * m


def check_disk(path=None, minutes=0) -> tuple:
    """(level, text, fix) for the free disk under `path` (the output folder): stop below the watchdog's floor (the
    render would pause at once), warn below what a video this long needs (it may stop halfway), else ok."""
    free = _free_gb(path or Path.home())
    if free is None:
        return "warn", "free disk could not be read", ""
    need, floor = disk_need_gb(minutes), disk_floor_gb()
    long_ = f"a {float(minutes):g}-min video" if minutes else "a video"
    if free < floor:
        return ("stop", f"{free:.1f} GB free — every render pauses below {floor:g} GB",
                f"Free at least {max(1, int(max(need, floor) - free + 0.999))} GB (empty the Trash, delete videos you no "
                f"longer need in the Library)")
    if free < need:
        return ("warn", f"{free:.1f} GB free — {long_} needs about {need:.0f} GB, it may stop halfway",
                f"Free {max(1, int(need - free + 0.999))} GB before it runs out")
    return "ok", f"{free:.1f} GB free ({long_} needs about {need:.0f} GB)", ""


# ── renders on this computer (a small registry every start_watchdog() caller joins) ──────────────────────────

def _registry_dir() -> Path:
    return Path(os.environ.get("FRONTIER_RENDER_REGISTRY") or (Path.home() / ".frontier" / "renders"))


def pid_alive(pid: int) -> Optional[bool]:
    """True / False, None when it cannot be told. Never os.kill(pid, 0) on Windows (that terminates the process)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            h = k32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False if ctypes.get_last_error() == 87 else None   # ERROR_INVALID_PARAMETER: no such pid
            try:
                code = ctypes.c_ulong()
                if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return None
                return code.value == 259                            # STILL_ACTIVE
            finally:
                k32.CloseHandle(h)
        except Exception:                                   # noqa: BLE001
            return None
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None


_REG = {"refs": 0, "path": None}
_REG_LOCK = threading.Lock()


def _reg_acquire(job_dir, label: str) -> None:
    with _REG_LOCK:
        _REG["refs"] += 1
        if _REG["refs"] > 1:
            return
        d = _registry_dir()
        p = d / f"{os.getpid()}.json"
        try:
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / f".{os.getpid()}.tmp"
            tmp.write_text(json.dumps({"pid": os.getpid(), "label": str(label)[:120],
                                       "job": str(job_dir) if job_dir else "", "started": round(time.time(), 1)},
                                      ensure_ascii=False), encoding="utf-8")
            tmp.replace(p)
            _REG["path"] = p
        except OSError:
            _REG["path"] = None


def _reg_release() -> None:
    with _REG_LOCK:
        _REG["refs"] = max(0, _REG["refs"] - 1)
        if _REG["refs"] or _REG["path"] is None:
            return
        try:
            _REG["path"].unlink()
        except OSError:
            pass
        _REG["path"] = None


def render_registered() -> bool:
    """Whether this process or one of its parents holds a place in the render registry (start_watchdog joins it).
    Public for motion's browser gate (Q5'); never raises."""
    try:
        d = _registry_dir()
        try:
            ids = _ancestors(os.getpid())
        except Exception:                                   # noqa: BLE001
            ids = {os.getpid()}
        return any((d / f"{p}.json").exists() for p in ids)
    except Exception:                                       # noqa: BLE001
        return False


def active_watchdog():
    """This process's Watchdog from start_watchdog, or None (motion's browser gate checks it is still running)."""
    return _ACTIVE


def other_renders(exclude=()) -> list:
    """[{"pid", "label", "job", "started"}] of the OTHER renders running on this computer now (every make_video /
    burst render joins the registry through start_watchdog): not this process, not its parents, not `exclude`. Dead
    entries are removed."""
    d = _registry_dir()
    if not d.is_dir():
        return []
    me = os.getpid()
    try:
        mine = _ancestors(me)
    except Exception:                                       # noqa: BLE001
        mine = {me}
    skip = set(mine) | {int(x) for x in exclude if str(x).isdigit()}
    out = []
    for f in sorted(d.glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
            pid = int(rec.get("pid") or f.stem)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if pid in skip:
            continue
        alive = pid_alive(pid)
        if alive is False:
            try:
                f.unlink()
            except OSError:
                pass
            continue
        out.append({"pid": pid, "label": str(rec.get("label") or ""), "job": str(rec.get("job") or ""),
                    "started": rec.get("started")})
    return out


# ── one whole-film ffmpeg pass at a time ──────────────────────────────────────

_TLS = threading.local()


def _lock_paths() -> list:
    base = os.environ.get("FRONTIER_RENDER_LOCK") or str(Path.home() / ".frontier" / "heavy.lock")
    try:
        slots = max(1, min(4, int(os.environ.get("FRONTIER_HEAVY_SLOTS", "1"))))
    except ValueError:
        slots = 1
    return [Path(base)] + [Path(f"{base}.{i}") for i in range(2, slots + 1)]


def _try_lock(fh) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:                                         # held elsewhere (BlockingIOError / EACCES / EDEADLK)
        return False


def _unlock(fh) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def _holder(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()[:200]
    except OSError:
        return ""


_ANCESTORS: dict = {}


def _ancestors(pid: int) -> set:
    """pid and every parent of it up to init (ps / /proc); at least {pid, os.getppid()} when the table is unreadable.
    Cached per pid (a process's parents do not change while it waits)."""
    if pid in _ANCESTORS:
        return _ANCESTORS[pid]
    out = {pid}
    try:
        table = _proc_table()
    except Exception:                                       # noqa: BLE001
        table = {}
    cur = pid
    for _ in range(64):
        row = table.get(cur)
        if not row:
            break
        cur = row[0]
        if cur in out or cur <= 0:
            break
        out.add(cur)
    if pid == os.getpid():
        try:
            out.add(os.getppid())
        except Exception:                                   # noqa: BLE001
            pass
    if table:
        _ANCESTORS[pid] = out
    return out


@contextlib.contextmanager
def holding_render_lock():
    """For code that holds FRONTIER_RENDER_LOCK itself, in its own text format (timeline.render_lock, folio,
    reflearn): wrap the held part in this so a heavy_lock() in the SAME thread goes on inside it. Without the mark
    only the process's main thread counts as inside such a hold (the CLI renders that take it do so there); any other
    thread of this process waits for it like for another render."""
    _TLS.outer = getattr(_TLS, "outer", 0) + 1
    try:
        yield
    finally:
        _TLS.outer -= 1


def _held_by_us(text: str) -> bool:
    """The lock file names one of this process's parents (gpurun.py / heavy.sh running this render while holding the
    same FRONTIER_RENDER_LOCK file) or this process in another tool's format (timeline.render_lock ...) and this
    thread is the one inside that hold (holding_render_lock(), or the main thread). Waiting for it would wait for
    ourselves forever. heavy_lock's own holds ("heavy:" ...) are never matched here: _HOLDS knows those."""
    m = re.search(r"\bpid (\d+)", text or "")
    if not m:
        return False
    pid = int(m.group(1))
    me = os.getpid()
    if pid <= 1:                                            # init / launchd is everyone's parent: never "us"
        return False
    if pid == me:
        if text.startswith("heavy:"):
            return False
        return bool(getattr(_TLS, "outer", 0)) or threading.current_thread() is threading.main_thread()
    # a video the pipelined queue started early (F9) is a child of the app, but whatever the app holds belongs to the
    # OTHER video it is rendering: wait for it like for any other render
    if (os.environ.get("FRONTIER_QUEUE_PARENT") or "") == str(pid):
        return False
    return pid in _ancestors(me)


class HeavyHold:
    """One heavy_lock() hold of this process (what `with guard.heavy_lock(...) as hold` gives). Worker threads of the
    same pass go on inside it: with share_hold(hold), when it was taken with shared=True, or when they name the same
    job folder (one render's own chunk passes)."""

    def __init__(self, name: str, job: Optional[str], shared: bool, owner: int, locked: bool):
        self.name, self.job, self.shared, self.owner, self.locked = name, job, bool(shared), owner, locked
        self.depth = 1
        self.guests = 0


_HOLDS: list = []                   # this process's active holds
_HOLDS_LOCK = threading.Lock()


def _job_key(job_dir) -> Optional[str]:
    j = job_dir or (speedlog.get_job() if speedlog is not None else None)
    if not j:
        return None
    try:
        return os.path.normcase(os.path.abspath(str(j)))
    except (TypeError, ValueError):
        return None


@contextlib.contextmanager
def share_hold(hold):
    """In a worker thread: heavy_lock() calls go on inside `hold` (taken by the thread that hands the work out)."""
    prev = getattr(_TLS, "guest", None)
    _TLS.guest = hold
    try:
        yield
    finally:
        _TLS.guest = prev


def _join_hold(token, job: Optional[str]):
    """An active hold of this process that this call may go on inside, else None (call with _HOLDS_LOCK held)."""
    me = threading.get_ident()
    for h in _HOLDS:
        if h.owner == me:
            return h
    guest = getattr(_TLS, "guest", None)
    for h in _HOLDS:
        if h is token or h is guest or h.shared or (h.job and job and h.job == job):
            return h
    return None


@contextlib.contextmanager
def heavy_lock(name: str, wait_s=None, job_dir=None, room: bool = True, say: Optional[Callable] = None,
               shared: bool = False, token=None):
    """At most FRONTIER_HEAVY_SLOTS (1) whole-film ffmpeg passes (final mux, post passes, E2 chunks) at a time on this
    computer, across every session: a flock (msvcrt on Windows) on FRONTIER_RENDER_LOCK or ~/.frontier/heavy.lock,
    released by the OS if the holder dies. Yields a HeavyHold.
    Inside this process: the holding thread re-enters freely; another thread goes on inside an active hold when it
    passes token=hold or runs under share_hold(hold), when the hold was taken with shared=True (a pass that fans its
    work out to a pool), or when both name the same job folder (job_dir, else speedlog's job: one render's own
    passes); any other thread waits like another render would. When a parent process (or, in this thread, another
    tool's hold of the same file, see holding_render_lock) already holds the file, it goes on inside it. After
    FRONTIER_HEAVY_LOCK_WAIT_S (3600 s) it carries on without the lock and says so. With room=True it then also waits
    (at most min(900 s, FRONTIER_ROOM_MAX_WAIT_S)) for memory (room_ok level) and disk (>= the watchdog's floor).
    FRONTIER_FAST_HEAVYLOCK=0: no lock at all (the old behaviour)."""
    say = say or _say
    if not _on("FRONTIER_FAST_HEAVYLOCK"):
        yield None
        return
    job = _job_key(job_dir)
    me = threading.get_ident()
    with _HOLDS_LOCK:
        h = _join_hold(token, job)
        if h is not None:
            if h.owner == me:
                h.depth += 1
            else:
                h.guests += 1
    if h is not None:
        try:
            yield h
        finally:
            with _HOLDS_LOCK:
                if h.owner == me:
                    h.depth -= 1
                else:
                    h.guests -= 1
        return
    limit = _envf("FRONTIER_HEAVY_LOCK_WAIT_S", 3600) if wait_s is None else float(wait_s)
    paths = _lock_paths()
    handles = []
    got = None
    hold = None
    t0, told, inside = time.time(), False, ""
    tok = None
    try:
        for p in paths:
            try:
                p.parent.mkdir(parents=True, exist_ok=True)
                handles.append((p, open(p, "a+b")))
            except OSError:
                continue
        if not handles:
            say(f"  heavy lock: cannot open {paths[0]} — {name} runs without it")
        while handles and got is None:
            for p, fh in handles:
                if _try_lock(fh):
                    got = (p, fh)
                    break
            if got is not None:
                break
            holders = [_holder(p) for p, _ in handles]
            if any(_held_by_us(h) for h in holders):
                inside = next(h for h in holders if _held_by_us(h))
                break
            waited = time.time() - t0
            if waited >= limit:
                say(f"  heavy lock still busy after {waited / 60:.0f} min ({holders[0] or 'another render'}) — "
                    f"{name} goes on without it")
                break
            if not told:
                say(f"  waiting for another whole-film pass to finish before {name} "
                    f"({holders[0] or 'another render'})")
                told = True
                tok = wait_begin("lock", f"Waiting for another video's {name} to finish — one at a time on this "
                                         "computer", sub=f"It goes on by itself, without the lock after at most "
                                                         f"{limit / 60:.0f} min.", job_dir=job_dir, by="heavy_lock")
            time.sleep(2.0)
        if tok is not None:
            wait_end(tok)
            tok = None
        waited = time.time() - t0
        if told or waited > 5:
            _event("heavy_lock_wait", job_dir, name=name, s=round(waited, 1), locked=got is not None)
        if inside:
            say(f"  heavy lock already held by this render ({inside[:80]}) — {name} goes on inside it")
        if got is not None and os.name != "nt":
            try:
                fh = got[1]
                fh.seek(0)
                fh.truncate()
                fh.write(f"heavy:{name} pid {os.getpid()} tid {threading.get_ident()} since "
                         f"{time.strftime('%H:%M:%S')}\n".encode("utf-8"))
                fh.flush()
            except OSError:
                pass
        hold = HeavyHold(name, job, shared, me, got is not None)
        with _HOLDS_LOCK:
            _HOLDS.append(hold)        # also when inside a parent's hold or without the lock: this render's workers join
        if room:
            # the disk floor is the watchdog's own: a pass it would pause at once is not worth starting
            wait_for_room(name, min_disk_gb=disk_floor_gb(),
                          max_wait_s=min(900.0, _envf("FRONTIER_ROOM_MAX_WAIT_S", 300)), job_dir=job_dir, say=say)
        yield hold
    finally:
        if tok is not None:
            wait_end(tok)
        if hold is not None:
            with _HOLDS_LOCK:
                try:
                    _HOLDS.remove(hold)
                except ValueError:
                    pass
        if got is not None:
            fh = got[1]
            if os.name != "nt":
                try:
                    fh.seek(0)
                    fh.truncate()
                    fh.flush()
                except OSError:
                    pass
            _unlock(fh)
        for _, fh in handles:
            try:
                fh.close()
            except OSError:
                pass


# ── process table ─────────────────────────────────────────────────────────────

def _proc_table() -> dict:
    """{pid: (ppid, rss_kb, state, command)} for every process: /proc on Linux (a slim pod may lack ps), ps elsewhere."""
    table = {}
    if sys.platform.startswith("linux") and _PROC.is_dir():
        page_kb = 4
        try:
            page_kb = os.sysconf("SC_PAGE_SIZE") // 1024
        except (ValueError, OSError, AttributeError):
            pass
        for d in _PROC.iterdir():
            if not d.name.isdigit():
                continue
            try:
                stat = (d / "stat").read_text(encoding="utf-8", errors="replace")
                r = stat.rfind(")")
                comm = stat[stat.find("(") + 1:r]
                rest = stat[r + 2:].split()
                state, ppid = rest[0], int(rest[1])
                rss_pages = int(rest[21]) if len(rest) > 21 else 0
                table[int(d.name)] = (ppid, rss_pages * page_kb, state, comm)
            except (OSError, ValueError, IndexError):
                continue
        return table
    out = _run(["ps", "-axo", "pid=,ppid=,rss=,stat=,comm="], timeout=8)
    for line in (out or "").splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        try:
            table[int(parts[0])] = (int(parts[1]), int(parts[2]), parts[3], parts[4].strip())
        except ValueError:
            continue
    return table


def _descendants(table: dict, root: int, skip=()) -> list:
    """Every process under `root`; a pid in `skip` and everything under it are left out."""
    kids = collections.defaultdict(list)
    for pid, row in table.items():
        kids[row[0]].append(pid)
    out, todo, seen = [], [root], {root}
    while todo:
        cur = todo.pop()
        for k in kids.get(cur, ()):
            if k not in seen and k not in skip:
                seen.add(k)
                out.append(k)
                todo.append(k)
    return out


_EXCLUDED: set = set()              # pids whose process trees have a watchdog of their own (F9 early videos)
_EXCLUDED_LOCK = threading.Lock()


def exclude_pid(pid) -> None:
    """Leave this child process and everything under it to its own watchdog (a video the pipelined queue started
    early): two watchdogs over one process would resume what the other one keeps paused."""
    try:
        with _EXCLUDED_LOCK:
            _EXCLUDED.add(int(pid))
    except (TypeError, ValueError):
        pass


def include_pid(pid) -> None:
    try:
        with _EXCLUDED_LOCK:
            _EXCLUDED.discard(int(pid))
    except (TypeError, ValueError):
        pass


def _excluded() -> set:
    with _EXCLUDED_LOCK:
        return set(_EXCLUDED)


DEFAULT_HEAVY = "ffmpeg,chrome,chromium,headless_shell,whisper,blender,yt-dlp,yt_dlp"


def _heavy_patterns() -> list:
    raw = os.environ.get("FRONTIER_WATCHDOG_HEAVY", DEFAULT_HEAVY)
    return [p.strip().lower() for p in raw.split(",") if p.strip()]


def _is_heavy(command: str, patterns: list) -> bool:
    base = os.path.basename(str(command).rstrip("/")).lower()
    return any(p in base for p in patterns)


def heavy_units(table: dict, root: int, patterns: list, exclude=()) -> dict:
    """{unit pid: [pids]} — every topmost heavy process under `root` with all of its own descendants (a Chromium and
    its renderer / GPU helpers are one unit: they stop and resume together). Subtrees of `exclude` are not ours."""
    desc = set(_descendants(table, root, skip=set(exclude)))
    units = {}
    for pid in desc:
        if not _is_heavy(table[pid][3], patterns):
            continue
        cur, top = table[pid][0], True
        while cur in desc:
            if _is_heavy(table[cur][3], patterns):
                top = False
                break
            cur = table[cur][0]
        if top:
            units[pid] = [pid] + [d for d in _descendants(table, pid)]
    return units


# ── the watchdog ──────────────────────────────────────────────────────────────

def _cfg() -> dict:
    """The old memguard's thresholds (PLAN.md W0: level <= 15 %, swap > 14 GB, disk < 12 GB; resume at >= 35 %), with
    the disk floor at 4 GB since 10-12 and the swap cap at max(14 GB, the RAM) since 10-21."""
    return {"pause_level": _envf("FRONTIER_WATCHDOG_PAUSE_LEVEL", 15),
            "max_swap_gb": swap_cap_gb(),
            "soft_keep": int(_envf("FRONTIER_WATCHDOG_SOFT_KEEP", 1)),
            "swap_level": _envf("FRONTIER_WATCHDOG_SWAP_LEVEL", 25),
            "swap_growth_gb": _envf("FRONTIER_WATCHDOG_SWAP_GROWTH_GB", 1.0),
            "swap_window_s": _envf("FRONTIER_WATCHDOG_SWAP_WINDOW_S", 60),
            "min_disk_gb": disk_floor_gb(),
            "resume_level": _envf("FRONTIER_WATCHDOG_RESUME_LEVEL", 35),
            "swap_resume_margin": _envf("FRONTIER_WATCHDOG_SWAP_RESUME_MARGIN", 5),
            "resume_disk_gb": _envf("FRONTIER_WATCHDOG_RESUME_DISK_GB", 6),
            "resume_gap_s": _envf("FRONTIER_WATCHDOG_RESUME_GAP_S", 10),
            "settle_s": _envf("FRONTIER_WATCHDOG_SETTLE_S", 30),
            "poll_s": _envf("FRONTIER_WATCHDOG_POLL_S", 5)}


def _send(pid: int, sig) -> bool:
    try:
        os.kill(pid, sig)
        return True
    except (OSError, ValueError):
        return False


class Watchdog:
    """See the module note. tick() is one poll; the thread calls it every poll_s. Everything it needs from the
    machine is injectable (reader, table, send, clock) so the rules are tested without a real squeeze. What it says
    and the events it writes are sent after its lock is released: a stalled job folder (the T7's exFAT hang) can
    then never keep stop() from resuming what it paused."""

    active = True

    def __init__(self, job_dir=None, label: str = "render", root_pid: Optional[int] = None,
                 reader: Optional[Callable] = None, table: Optional[Callable] = None,
                 send: Optional[Callable] = None, clock: Callable = time.time, cfg: Optional[dict] = None,
                 patterns: Optional[list] = None, say: Optional[Callable] = None,
                 exclude: Optional[Callable] = None):
        self.job_dir = Path(job_dir) if job_dir else None
        self.label = label
        self.root = os.getpid() if root_pid is None else int(root_pid)
        self.reader = reader or (lambda: pressure(self.job_dir))
        self.table = table or _proc_table
        self.send = send or _send
        self.clock = clock
        self.cfg = dict(_cfg(), **(cfg or {}))
        self.patterns = patterns if patterns is not None else _heavy_patterns()
        self.say = say or _say
        self.exclude = exclude or _excluded
        self.paused = {}            # unit pid -> {"pids": {pid: command}, "rss": kb, "name": str, "t": time}
        self.swap_hist = collections.deque()
        self.last_resume = 0.0
        self.last_note = 0.0
        self.last_critical = None
        self.last_hard = False      # the last critical reading was HARD (everything waits) rather than SOFT
        self.last_hard_t = None     # when a reading was last HARD
        self.last_why = ""
        self.running_left = 0       # heavy groups a SOFT pause left running
        self.pauses = 0
        self.slowdowns = 0          # resumes that kept a soft-squeezed render going ("slower, not stopped")
        self.last = None
        self._stop = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._out = []              # ("say", text) / ("event", kind, fields) to send once the lock is released
        self._wait_tok = None       # the Studio's "what this render waits for" while something is paused
        self._wait_kind = ""
        self._wait_sig = ("", 0.0)

    # output (queued under the lock, sent after it)
    def _note(self, text: str) -> None:
        self._out.append(("say", text))

    def _ev(self, kind: str, **fields) -> None:
        self._out.append(("event", kind, fields))

    def _wait_note(self, reading: dict, res: str = "") -> None:
        """Queue the Studio's wait banner for the state after this tick (res: what the tick did): what is paused and
        why, and what to do. Gone once nothing is paused or the reading is healthy again (resuming)."""
        if not self.paused or res in ("ok", "resume", "wait", "stopped"):
            if self._wait_sig[0]:
                self._wait_sig = ("", 0.0)
                self._out.append(("wait_end",))
            return
        level, swap, disk = reading.get("level"), reading.get("swap_gb"), reading.get("disk_free_gb")
        n = len(self.paused)
        if "disk" in self.last_why:
            need = max(0.0, float(self.cfg["resume_disk_gb"]) - float(disk or 0.0))
            kind, hard = "disk", True
            text = (f"The disk is almost full ({_fmt(disk)} GB free) — this render is paused until "
                    f"{self.cfg['resume_disk_gb']:g} GB are free")
            sub = (f"Free at least {max(1.0, need):.0f} GB more: empty the Trash, delete old videos in Frontier's "
                   "output folder or move them to another drive. The render goes on by itself.")
        elif self.last_hard:
            kind, hard = "memory", True
            text = f"Memory is nearly full ({_fmt(level)} % free) — this render is paused until some frees up"
            sub = ("Close other apps (browsers with many tabs, other Claude sessions, video or photo apps). "
                   "The render goes on by itself; nothing is lost.")
        else:
            kind, hard = "memory", False
            text = (f"Memory is tight ({_fmt(level)} % free, swap {_fmt(swap, 0)} GB) — the render goes on more "
                    "slowly")
            sub = (f"{n} of its heavy task(s) wait while another runs. Close other apps (browsers with many tabs, "
                   "other Claude sessions) to speed it up again.")
        sig = f"{kind}|{hard}|{text}"
        now = self.clock()
        same = self._wait_sig[0].startswith(f"{kind}|{hard}|")      # only its numbers changed: at most every 30 s
        if sig != self._wait_sig[0] and (not same or now - self._wait_sig[1] >= 30):
            self._wait_sig = (sig, now)
            self._out.append(("wait", kind, text, sub, hard))

    def _flush(self, out: list) -> None:
        for item in out:
            try:
                if item[0] == "say":
                    self.say(item[1])
                elif item[0] == "wait":
                    _, kind, text, sub, hard = item
                    if self._wait_tok is not None and self._wait_kind != kind:
                        wait_end(self._wait_tok)
                        self._wait_tok = None
                    if self._wait_tok is None:
                        self._wait_tok = wait_begin(kind, text, sub, self.job_dir, hard=hard, by="guard")
                        self._wait_kind = kind
                    else:
                        wait_update(self._wait_tok, text=text, sub=sub, hard=hard)
                elif item[0] == "wait_end":
                    tok, self._wait_tok = self._wait_tok, None
                    wait_end(tok)
                else:
                    _event(item[1], self.job_dir, **item[2])
            except Exception:                               # noqa: BLE001 - telling never stops the guard
                pass

    # rules
    def _growth(self, now: float, swap) -> Optional[float]:
        if swap is None:
            return None
        self.swap_hist.append((now, float(swap)))
        win = float(self.cfg["swap_window_s"])
        while self.swap_hist and now - self.swap_hist[0][0] > win:
            self.swap_hist.popleft()
        return float(swap) - min(s for _, s in self.swap_hist)

    def verdict(self, level, growth, disk, swap=None) -> tuple:
        """(why, hard): why this reading is critical (None: it is not), and whether it is HARD — the memory level at
        the floor, swap growing fast at a low level, the disk nearly full: everything of this render waits — or SOFT
        (swap over the cap with memory below the resume level, or still growing): one heavy group keeps running."""
        c = self.cfg
        if level is not None and level <= c["pause_level"]:
            return f"memory level {level} % <= {c['pause_level']:g} %", True
        if (level is not None and growth is not None and level <= c["swap_level"]
                and growth >= c["swap_growth_gb"]):
            return f"swap grew {growth:.1f} GB in {c['swap_window_s']:g} s at memory level {level} %", True
        if disk is not None and disk < c["min_disk_gb"]:
            return f"free disk {disk:.1f} GB < {c['min_disk_gb']:g} GB", True
        if swap is not None and swap > c["max_swap_gb"]:
            if level is not None and level < c["resume_level"]:
                return f"swap {swap:.1f} GB > {c['max_swap_gb']:g} GB at memory level {level} %", False
            if growth is not None and growth >= c["swap_growth_gb"]:
                return f"swap {swap:.1f} GB > {c['max_swap_gb']:g} GB and still growing ({growth:.1f} GB)", False
        return None, False

    def critical(self, level, growth, disk, swap=None) -> Optional[str]:
        """Why this reading makes the watchdog act (verdict()'s reason, HARD or SOFT), or None."""
        return self.verdict(level, growth, disk, swap)[0]

    def _soft_keep(self) -> int:
        try:
            return max(0, int(self.cfg.get("soft_keep", 1)))
        except (TypeError, ValueError):
            return 1

    def _running_units(self, table: dict) -> list:
        """This render's heavy groups that run now (not paused by this watchdog, not stopped by something else),
        oldest (lowest pid) first."""
        try:
            skip = self.exclude()
        except Exception:                                   # noqa: BLE001
            skip = set()
        units = heavy_units(table, self.root, self.patterns, exclude=skip)
        return sorted(u for u in units if u not in self.paused
                      and not str(table.get(u, (0, 0, ""))[2]).startswith("T"))

    def healthy(self, level, growth, disk, swap=None) -> tuple:
        """(ok, why not). Unknown is never healthy. Above the swap cap the resume level is higher by
        swap_resume_margin (hysteresis: a level hovering at 35 % with stale swap must not pause and resume every
        few seconds)."""
        c = self.cfg
        if level is None:
            return False, "memory level unreadable"
        if disk is None:
            return False, "free disk unreadable"
        if growth is None:
            return False, "swap unreadable"
        if level < c["resume_level"]:
            return False, f"memory level {level} % < {c['resume_level']:g} %"
        if growth >= c["swap_growth_gb"]:
            return False, f"swap still growing ({growth:.1f} GB / {c['swap_window_s']:g} s)"
        if swap is not None and swap > c["max_swap_gb"] and level < c["resume_level"] + c["swap_resume_margin"]:
            return False, (f"swap {swap:.1f} GB > {c['max_swap_gb']:g} GB and memory level {level} % < "
                           f"{c['resume_level'] + c['swap_resume_margin']:g} %")
        if disk < c["resume_disk_gb"]:
            return False, f"free disk {disk:.1f} GB < {c['resume_disk_gb']:g} GB"
        return True, ""

    # actions (called with self._lock held)
    def _pause_all(self, why: str, reading: dict, keep: int = 0) -> int:
        """Stop this render's heavy groups — all of them, or (keep > 0, a SOFT squeeze) all but the `keep` oldest
        that still run. self.running_left says how many run afterwards."""
        try:
            table = self.table()
        except Exception:                                   # noqa: BLE001
            table = {}
        spared = set(self._running_units(table)[:keep]) if keep > 0 else set()
        self.running_left = len(spared)
        stop_sig = getattr(signal, "SIGSTOP", None)
        # everything already paused is stopped again: SIGSTOP is idempotent, and something else (a second watchdog,
        # a person) may have sent SIGCONT meanwhile
        for rec in self.paused.values():
            for p, cmd in rec["pids"].items():
                row = table.get(p)
                if row is not None and (not cmd or row[3] == cmd):
                    self.send(p, stop_sig)
        try:
            skip = self.exclude()
        except Exception:                                   # noqa: BLE001
            skip = set()
        units = heavy_units(table, self.root, self.patterns, exclude=skip)
        stopped_units, names = 0, []
        for unit, pids in units.items():
            if self._stop.is_set():
                break
            if unit in spared:                              # SOFT: slower, never stopped
                continue
            rec = self.paused.get(unit)
            # a process that something else already stopped is not ours to stop or ever resume
            new = [p for p in pids if (rec is None or p not in rec["pids"])
                   and not str(table.get(p, (0, 0, ""))[2]).startswith("T")]
            if not new:
                continue
            if rec is None:
                rec = {"pids": {}, "rss": 0, "name": os.path.basename(table[unit][3]) or str(unit),
                       "t": self.clock()}
                self.paused[unit] = rec
                stopped_units += 1
                names.append(rec["name"])
            for p in new:
                if self.send(p, stop_sig):
                    rec["pids"][p] = table.get(p, (0, 0, "", ""))[3]
                    rec["rss"] += int(table.get(p, (0, 0))[1] or 0)
            if not rec["pids"]:
                self.paused.pop(unit, None)
                stopped_units -= 1
        now = self.clock()
        if stopped_units > 0:
            self.pauses += 1
            self.last_note = now
            uniq = sorted(set(names))
            self._note(f"  ⏸ guard ({self.label}): {why} — paused {stopped_units} heavy process group(s) "
                       f"({', '.join(uniq[:4])})"
                       + (f", {len(spared)} keep(s) running (slower, not stopped)" if spared else "")
                       + f"; they resume one at a time once memory is >= "
                       f"{self.cfg['resume_level']:g} % and the disk has >= {self.cfg['resume_disk_gb']:g} GB")
            self._ev("guard_pause", label=self.label, reason=why, units=stopped_units,
                     names=uniq, level=reading.get("level"), swap_gb=reading.get("swap_gb"),
                     disk_free_gb=reading.get("disk_free_gb"), soft=keep > 0, running=len(spared))
        elif not self.paused and now - self.last_note >= 60:
            self.last_note = now
            self._note(f"  guard ({self.label}): {why} — no heavy process of this render to pause")
            self._ev("guard_critical", label=self.label, reason=why)
        return stopped_units

    def _resume_one(self, reading: dict, slow: str = "") -> Optional[str]:
        """SIGCONT the smallest paused group. slow: the reading is not healthy yet, but nothing of this render runs
        any more (a SOFT squeeze, or a HARD one that has settled) — one group goes on: slower, not stopped."""
        try:
            table = self.table()
        except Exception:                                   # noqa: BLE001
            table = {}
        unit = min(self.paused, key=lambda u: (self.paused[u]["rss"], self.paused[u]["t"]))
        rec = self.paused.pop(unit)
        for p, cmd in rec["pids"].items():
            row = table.get(p)
            if row is not None and cmd and row[3] != cmd:       # the pid was reused by something else
                continue
            self.send(p, getattr(signal, "SIGCONT", None))
        self.last_resume = self.clock()
        left = len(self.paused)
        if slow:
            self.slowdowns += 1
            self._note(f"  ▶ guard ({self.label}): {slow} — nothing of this render was running, so {rec['name']} "
                       f"(pid {unit}) goes on alone (slower, not stopped)"
                       + (f"; {left} group(s) still wait" if left else ""))
        else:
            self._note(f"  ▶ guard ({self.label}): memory {_fmt(reading.get('level'))} %, swap steady, "
                       f"{_fmt(reading.get('disk_free_gb'))} GB free — resumed {rec['name']} (pid {unit})"
                       + (f"; {left} group(s) still paused" if left else "; all resumed"))
        self._ev("guard_resume", label=self.label, name=rec["name"], pid=unit, left=left,
                 paused_s=round(self.last_resume - rec["t"], 1), level=reading.get("level"), slow=bool(slow))
        return rec["name"]

    def resume_all(self, why: str = "watchdog stopped", lock_timeout: float = 10.0) -> int:
        """SIGCONT everything this watchdog paused. Never blocks for long: when the lock cannot be had within
        lock_timeout (a tick stuck in `ps`), it resumes from a copy of the record anyway."""
        got = self._lock.acquire(timeout=max(0.0, float(lock_timeout)))
        n = 0
        try:
            items = []
            for _ in range(5):
                try:
                    items = [(u, list(r["pids"])) for u, r in list(self.paused.items())]
                    break
                except RuntimeError:                        # changed while copied (lock not held): again
                    time.sleep(0.01)
            for _, pids in items:
                for p in pids:
                    self.send(p, getattr(signal, "SIGCONT", None))
                n += 1
            self.paused.clear()
        finally:
            if got:
                self._lock.release()
        if n:
            # told from a side thread: the render's clean-up must not hang on a stalled job folder
            t = threading.Thread(target=self._flush, name="frontier-guard-note", daemon=True, args=(
                [("say", f"  ▶ guard ({self.label}): {why} — resumed {n} paused process group(s)"),
                 ("event", "guard_resume_all", {"label": self.label, "units": n, "reason": why})],))
            t.start()
            t.join(2.0)
        return n

    def _keep_going(self, now: float, why: str, growth=None) -> bool:
        """Outside a HARD squeeze (or once one has settled), a render with nothing running gets one group back, at
        most one per resume_gap_s: True when one was resumed. Never on a reading that cannot be taken, nor while
        the swap is still growing."""
        keep = self._soft_keep()
        if not keep or not self.paused or now - self.last_resume < float(self.cfg["resume_gap_s"]):
            return False
        r = self.last or {}
        if r.get("level") is None or r.get("disk_free_gb") is None or growth is None:
            return False                                    # unknown is never safe to go on
        if growth >= float(self.cfg["swap_growth_gb"]):
            return False
        if float(r["disk_free_gb"]) < float(self.cfg["resume_disk_gb"]):
            return False                                    # a nearly full disk: only freed space helps (the banner)
        if self.last_hard_t is not None and now - self.last_hard_t < float(self.cfg["settle_s"]):
            return False                                    # a HARD squeeze settles first (no flapping at the floor)
        try:
            table = self.table()
        except Exception:                                   # noqa: BLE001
            return False
        if len(self._running_units(table)) >= keep:
            return False
        self._resume_one(self.last or {}, slow=why)
        return True

    def _tick(self, r: dict) -> str:
        self.last = r
        now = self.clock()
        level, swap, disk = r.get("level"), r.get("swap_gb"), r.get("disk_free_gb")
        growth = self._growth(now, swap)
        why, hard = self.verdict(level, growth, disk, swap)
        if why:
            self.last_critical = now
            self.last_hard, self.last_why = hard, why
            if hard:
                self.last_hard_t = now
            keep = 0 if hard else self._soft_keep()
            n = self._pause_all(why, r, keep=keep)
            if keep and not self.running_left and self._keep_going(now, why, growth):
                return "slow"
            return "pause" if n else "hold"
        if not self.paused:
            return "ok"
        ok, why_not = self.healthy(level, growth, disk, swap)
        if not ok:
            if self._keep_going(now, why_not, growth):
                return "slow"
            if now - self.last_note >= 60:
                self.last_note = now
                self._note(f"  guard ({self.label}): keeping {len(self.paused)} process group(s) paused — "
                           f"{why_not}")
            return "hold"
        if self.last_critical is not None and now - self.last_critical < float(self.cfg["settle_s"]):
            return "wait"
        if now - self.last_resume < float(self.cfg["resume_gap_s"]):
            return "wait"
        self._resume_one(r)
        return "resume"

    def tick(self, reading: Optional[dict] = None) -> str:
        """One poll -> 'pause' | 'slow' (a group resumed so the render keeps going) | 'hold' | 'wait' | 'resume' |
        'ok' ('stopped' once stop() was called)."""
        r = reading if reading is not None else self.reader()      # outside the lock: it may take a few seconds
        with self._lock:
            if self._stop.is_set():
                return "stopped"
            res = self._tick(r)
            self._wait_note(r, res)
            out, self._out = self._out, []
        self._flush(out)
        return res

    # thread
    def _loop(self):
        err_said = 0.0
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as e:                          # noqa: BLE001 - the watchdog must outlive odd readings
                if time.time() - err_said >= 300:
                    err_said = time.time()
                    self.say(f"  guard ({self.label}): reading failed ({e.__class__.__name__}: {e})")
            self._stop.wait(max(0.2, float(self.cfg["poll_s"])))

    def start(self) -> "Watchdog":
        self._thread = threading.Thread(target=self._loop, name="frontier-guard", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        """Stop watching and resume everything paused — first, so a thread stuck writing a log line can never keep
        a paused ffmpeg stopped; a tick that comes after sees the stop and does nothing."""
        self._stop.set()
        self.resume_all()
        tok, self._wait_tok = self._wait_tok, None
        if tok is not None:
            wait_end(tok)
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout=2)


class _NullWatchdog:
    active = False
    paused = {}
    pauses = 0

    def __init__(self, registered: bool = False):
        self._registered = registered

    def stop(self) -> None:
        if self._registered:
            self._registered = False
            _reg_release()


class _Handle:
    """What start_watchdog returns: stop() releases this caller's share of the process's one watchdog."""

    def __init__(self, wd):
        self._wd, self._done = wd, False
        self.active = True

    def __getattr__(self, name):
        return getattr(self._wd, name)

    def stop(self) -> None:
        global _ACTIVE, _REFS
        if self._done:
            return
        self._done = True
        with _ACTIVE_LOCK:
            _REFS -= 1
            last = _REFS <= 0
            wd = _ACTIVE
            if last:
                _ACTIVE, _REFS = None, 0
        if last and wd is not None:
            wd.stop()
        _reg_release()


_ACTIVE = None
_REFS = 0
_ACTIVE_LOCK = threading.Lock()


def start_watchdog(job_dir=None, label: str = "render"):
    """Start (or join) this process's watchdog over its own heavy child processes. Returns an object with .stop()
    (which also resumes anything it paused). A no-op object on Windows, without SIGSTOP, or with
    FRONTIER_FAST_WATCHDOG=0. Either way the render joins the registry of renders on this computer
    (other_renders(); FRONTIER_RENDER_REGISTRY) until the last stop()."""
    global _ACTIVE, _REFS
    _reg_acquire(job_dir, label)
    if not _on("FRONTIER_FAST_WATCHDOG"):
        return _NullWatchdog(registered=True)
    if os.name == "nt" or not hasattr(signal, "SIGSTOP") or not hasattr(signal, "SIGCONT"):
        return _NullWatchdog(registered=True)
    with _ACTIVE_LOCK:
        if _ACTIVE is None:
            c = _cfg()
            _ACTIVE = Watchdog(job_dir, label).start()
            _say(f"  guard: watching memory, swap and disk for {label} (pause at <= {c['pause_level']:g} % or < "
                 f"{c['min_disk_gb']:g} GB free; swap > {c['max_swap_gb']:g} GB with low memory or growth slows it to "
                 f"{c['soft_keep']} heavy task(s); resume at >= {c['resume_level']:g} % and >= "
                 f"{c['resume_disk_gb']:g} GB)")
            _event("guard_start", job_dir, label=label, pid=os.getpid())
        _REFS += 1
        return _Handle(_ACTIVE)


# ── pipelined job queue (plan item F9) ────────────────────────────────────────
#
# app.py renders one video at a time. With FRONTIER_FAST_PIPELINE_QUEUE=1 the NEXT queued video starts its script,
# voice and footage while the running one is in its assembly stage (FRONTIER_PIPELINE_QUEUE_AT=graphics: already in
# its graphics stage). It runs in a process of its own — make_video keeps one video's settings (the log sink, the mix,
# the features ...) in module globals, so two videos can never share one process — and it stops at its own first
# graphics/assembly step until the app opens its gate (the video before it is done). The heavy stages therefore still
# run one video at a time, and the early process is the only runner its folder ever has (one job, one runner).
# OFF by default until measured: the plan's F9 gain (+30-50 % throughput on a queue, 0 for a lone video) is an
# ESTIMATE, and the early video's footage cuts and scene builders share the machine with the running video's assembly.
# Room for it: FRONTIER_PIPELINE_MIN_LEVEL (35 % free memory) and FRONTIER_PIPELINE_MIN_DISK_GB (20 GB).

_STAGE_RX = re.compile(r"^===\s+\d/\d\s+(Graphics|Scenes|Mindmap|Assemble)\b", re.I)
STAGE_ORDER = {"start": 0, "graphics": 1, "assembly": 2}   # "start": an early video may begin at once (no stage)
_PROTO = "fq"                                               # marks the early process's JSON messages on its stdout


def stage_of(line) -> Optional[str]:
    """'graphics' / 'assembly' for the make_video line that starts that stage ("=== 3/4  Graphics (...) ===",
    "=== 3/4  Scenes ...", "=== 3/3  Mindmap-only ... + assemble", "=== 4/4  Assemble the video (ffmpeg) ===",
    "=== 3/3  Assemble video ..."), else None."""
    m = _STAGE_RX.match(str(line or "").strip())
    if not m:
        return None
    return "assembly" if m.group(1).lower() == "assemble" else "graphics"


def later_stage(old: Optional[str], new: Optional[str]) -> Optional[str]:
    """The later of two stages (a stage never goes backwards in one run)."""
    if STAGE_ORDER.get(new or "", 0) > STAGE_ORDER.get(old or "", 0):
        return new
    return old


def pipeline_on() -> bool:
    """FRONTIER_FAST_PIPELINE_QUEUE=1 (default OFF until measured)."""
    return (os.environ.get("FRONTIER_FAST_PIPELINE_QUEUE") or "0").strip().lower() in ("1", "true", "yes", "on")


def pipeline_at() -> str:
    """The running video's stage at which the next one may start: 'assembly' (default: ffmpeg only beside the early
    video's Chromium scene builders), 'graphics' (FRONTIER_PIPELINE_QUEUE_AT=graphics: earlier, but Chromium beside
    Chromium — the 09-25 / 10-03 crash recipe, so measure it first) or 'start' (FRONTIER_PIPELINE_QUEUE_AT=start: as
    soon as a video is rendering — the early video only writes, records and downloads until its gate opens; its
    Chromium launches still pass motion's machine-wide browser gate)."""
    v = (os.environ.get("FRONTIER_PIPELINE_QUEUE_AT") or "assembly").strip().lower()
    if v.startswith("graph"):
        return "graphics"
    return "start" if v == "start" else "assembly"


def pipeline_slots() -> int:
    """FRONTIER_PIPELINE_SLOTS: how many queued videos may run early at once (each in its own process, each waiting at
    its own graphics/assembly gate), clamped to 1-4; default 1 = F9 as it was. YouTube's download gates are per process
    (youtube.py's BoundedSemaphore), so N early videos fetch up to N times as much at once: keep 1, use 2 on a 16 GB
    machine; a machine-wide yt-dlp limit would be the next step before more."""
    try:
        n = int(float((os.environ.get("FRONTIER_PIPELINE_SLOTS") or "1").strip()))
    except ValueError:
        n = 1
    return max(1, min(4, n))


def pipeline_room(path=None, reading: Optional[dict] = None) -> tuple:
    """room_ok() with the stricter thresholds for starting a whole second video: (ok, reason)."""
    return room_ok(min_level=_envf("FRONTIER_PIPELINE_MIN_LEVEL", 35),
                   min_disk_gb=_envf("FRONTIER_PIPELINE_MIN_DISK_GB", 20), path=path, reading=reading)


def early_block(cur_slug: str, cur_job: Optional[dict], nxt_spec: Optional[dict], nxt_job: Optional[dict] = None,
                at: Optional[str] = None) -> str:
    """Why the next queued video may NOT start early right now; '' = it may. Pure: app.py hands in its records.
    cur_job = JOBS[running slug] (its "stage" comes from stage_of on its lines); nxt_spec = QUEUE[0]."""
    if not cur_slug or not cur_job:
        return "nothing is rendering"
    if cur_job.get("done"):
        return "the running video is finishing"
    if cur_job.get("timeline") or cur_job.get("shorts"):
        return "the running job is a timeline render or a short"
    if cur_job.get("threed"):
        return "the running video uses the 3D engine (graphics card)"
    want = at or pipeline_at()
    if STAGE_ORDER.get(cur_job.get("stage") or "", 0) < STAGE_ORDER.get(want, 2):
        return f"the running video has not reached its {want} stage"
    if not nxt_spec:
        return "the queue is empty"
    if nxt_spec.get("timeline") or nxt_spec.get("kind"):
        return "the next job is a timeline render or a short"
    if (nxt_job or {}).get("threed"):
        return "the next video uses the 3D engine (graphics card)"
    if not nxt_spec.get("slug") or not nxt_spec.get("title"):
        return "the next job has no title"
    if nxt_spec.get("slug") == cur_slug:
        return "the next job is the running video itself"
    return ""


def other_runners(needles, text: Optional[str] = None) -> list:
    """[(pid, command)] of processes — not this one, not its parents — whose command line names one of `needles` (a
    job's slug or folder): a CLI run of that video would be a second runner on its folder. POSIX `ps`; [] on Windows
    or when ps cannot run."""
    needles = [str(n) for n in needles if n and len(str(n)) >= 6]
    if not needles:
        return []
    if text is None:
        if os.name == "nt":
            return []
        text = _run(["ps", "-axww", "-o", "pid=,args="], timeout=8)
        if text is None:
            return []
    try:
        mine = _ancestors(os.getpid())
    except Exception:                                       # noqa: BLE001
        mine = {os.getpid()}
    out = []
    for line in text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        pid = int(parts[0])
        if pid in mine:
            continue
        if any(n in parts[1] for n in needles):
            out.append((pid, parts[1][:200]))
    return out


class EarlyRun:
    """The app's handle on one video started early: its process, its gate file and the messages it sends.

        run = EarlyRun(slug, spec, [sys.executable, "-u", "app.py", "--queue-child"], on_line=..., on_exit=...)
        run.start()          # the spec file's path is appended to the command
        ...
        run.open_gate()      # the video before it is done: it may go on into graphics / assembly
        run.wait()           # {"state": "done" | "error", "error": ...}

    on_line(text) gets every log line the early video makes; on_text(raw) anything else it printed on stdout;
    on_exit(run) is called once when the process has ended (from the reader thread, never with a caller's lock)."""

    def __init__(self, slug: str, spec: dict, cmd: list, cwd=None, env: Optional[dict] = None,
                 on_line: Optional[Callable] = None, on_text: Optional[Callable] = None,
                 on_exit: Optional[Callable] = None):
        self.slug, self.spec, self.cmd = slug, dict(spec), list(cmd)
        self.cwd, self.env = cwd, env
        self.on_line, self.on_text, self.on_exit = on_line, on_text, on_exit
        self.dir = Path(tempfile.mkdtemp(prefix="frontier-early-"))
        self.spec_path = self.dir / "spec.json"
        self.gate_path = self.dir / "go"
        self.spec_path.write_text(json.dumps(self.spec, ensure_ascii=False, default=str), encoding="utf-8")
        self.proc = None
        self.waiting = False
        self.gate_open = False
        self.result: Optional[dict] = None
        self.returncode: Optional[int] = None
        self.started_at: Optional[float] = None
        self._ended = threading.Event()
        self._reader: Optional[threading.Thread] = None

    @staticmethod
    def _call(fn, *args) -> None:
        if fn is None:
            return
        try:
            fn(*args)
        except Exception as e:                              # noqa: BLE001 - a broken callback never stops the reader
            _say(f"  pipelined queue: callback failed — {e}")

    def start(self) -> bool:
        env = dict(os.environ if self.env is None else self.env)
        env.update(PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", FRONTIER_QUEUE_CHILD="1",
                   FRONTIER_QUEUE_PARENT=str(os.getpid()))
        self.started_at = time.time()
        # a process group of its own: stop() ends it with everything it started (ffmpeg, yt-dlp, Chromium)
        extra = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)} if os.name == "nt" \
            else {"start_new_session": True}
        try:
            self.proc = subprocess.Popen(self.cmd + [str(self.spec_path)], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=None, cwd=self.cwd, env=env, text=True,
                                         encoding="utf-8", errors="replace", bufsize=1, **extra)
        except Exception as e:                              # noqa: BLE001 - never leave a promoted run waiting
            self.result = {"state": "error", "error": f"the early render could not start: {e}"}
            self._ended.set()
            self._call(self.on_exit, self)
            return False
        exclude_pid(self.proc.pid)                          # it runs its own watchdog: the app's leaves it alone
        self._reader = threading.Thread(target=self._read, name=f"frontier-early-{self.slug[:24]}", daemon=True)
        self._reader.start()
        return True

    def _read(self) -> None:
        try:
            for raw in self.proc.stdout:
                raw = raw.rstrip("\r\n")
                msg = None
                if raw.startswith("{"):
                    try:
                        msg = json.loads(raw)
                    except ValueError:
                        msg = None
                if not (isinstance(msg, dict) and msg.get(_PROTO) == 1):
                    if raw.strip():
                        self._call(self.on_text, raw)
                    continue
                if msg.get("waiting"):
                    self.waiting = True
                if msg.get("go"):
                    self.waiting = False
                if "line" in msg:
                    self._call(self.on_line, str(msg.get("line") or ""))
                if "state" in msg:
                    self.result = {"state": "done" if msg.get("state") == "done" else "error",
                                   "error": msg.get("error")}
        except (OSError, ValueError):
            pass
        finally:
            try:
                self.returncode = self.proc.wait()
            except Exception:                               # noqa: BLE001
                self.returncode = None
            try:
                self.proc.stdout.close()
            except Exception:                               # noqa: BLE001
                pass
            if self.result is None:
                self.result = {"state": "error",
                               "error": f"the early render stopped before it was done (exit code {self.returncode})"}
            elif self.result["state"] == "error" and not self.result.get("error"):
                self.result["error"] = f"exit code {self.returncode}"
            self.waiting = False
            include_pid(self.proc.pid)
            self._ended.set()
            self._call(self.on_exit, self)

    def alive(self) -> bool:
        return self.proc is not None and not self._ended.is_set()

    def ended(self) -> bool:
        return self._ended.is_set()

    def open_gate(self) -> bool:
        """Let the early video go on into its graphics / assembly stage."""
        for _ in range(5):
            try:
                self.gate_path.touch()
                self.gate_open = True
                return True
            except OSError:
                time.sleep(0.2)
        return False

    def wait(self, timeout: Optional[float] = None) -> Optional[dict]:
        """The result once the process has ended (None if `timeout` ran out first)."""
        if not self._ended.wait(timeout):
            return None
        if self._reader is not None and self._reader is not threading.current_thread():
            self._reader.join(timeout=5)
        return self.result

    def stop(self, timeout: float = 10.0) -> None:
        """Terminate the early process and everything it started (its process group; Windows: its process tree);
        its result becomes an error."""
        p = self.proc
        if p is None or p.poll() is not None:
            return
        if os.name == "nt":
            _run(["taskkill", "/T", "/F", "/PID", str(p.pid)], timeout=15)
        else:
            for sig in ("SIGTERM", "SIGCONT"):              # CONT: a paused ffmpeg must wake up to take the TERM
                try:
                    os.killpg(p.pid, getattr(signal, sig))
                except (OSError, AttributeError):
                    pass
        try:
            p.terminate()
            p.wait(timeout=timeout)
        except Exception:                                   # noqa: BLE001
            try:
                if os.name != "nt":
                    os.killpg(p.pid, signal.SIGKILL)
                p.kill()
            except Exception:                               # noqa: BLE001
                pass

    def cleanup(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


class ChildChannel:
    """The early process's end of the pipe: it takes stdout (fd 1) for its JSON messages and points fd 1 — print(),
    ffmpeg, anything this process starts — at stderr, so nothing else can land in the pipe. If the app is gone
    (broken pipe) the process exits: nobody would ever open its gate."""

    def __init__(self):
        try:
            sys.stdout.flush()
        except Exception:                                   # noqa: BLE001
            pass
        fd = os.dup(1)
        try:
            os.dup2(2, 1)
        except OSError:                                     # no stderr (pythonw on Windows): prints go nowhere
            null = os.open(os.devnull, os.O_WRONLY)
            os.dup2(null, 1)
            os.close(null)
        self._f = os.fdopen(fd, "w", encoding="utf-8", errors="replace", buffering=1)
        self._lock = threading.Lock()

    def send(self, **msg) -> None:
        msg[_PROTO] = 1
        data = json.dumps(msg, ensure_ascii=False, default=str)
        with self._lock:
            try:
                self._f.write(data + "\n")
                self._f.flush()
            except (OSError, ValueError):
                orphan_exit("the app that started this early render is gone")


def orphan_exit(why: str, code: int = 3) -> None:
    """The early process ends because the app is gone: resume what its watchdog paused, end every process it started
    (no orphaned ffmpeg / yt-dlp keeps writing into the job folder — one job, one runner), then exit at once."""
    try:
        _say(f"  pipelined queue: {why} — stopping")
    except Exception:                                       # noqa: BLE001
        pass
    try:
        wd = _ACTIVE
        if wd is not None:
            wd._stop.set()
            wd.resume_all(why, lock_timeout=3)
    except Exception:                                       # noqa: BLE001
        pass
    try:
        if os.name == "nt":
            # the whole tree, this process included (it is exiting anyway); no wmic (gone from new Windows builds)
            _run(["taskkill", "/T", "/F", "/PID", str(os.getpid())], timeout=15)
        else:
            for pid in reversed(_descendants(_proc_table(), os.getpid())):
                for sig in (signal.SIGTERM, signal.SIGCONT):
                    _send(pid, sig)
    except Exception:                                       # noqa: BLE001
        pass
    os._exit(code)


class Gate:
    """The early process waits here, at its first graphics/assembly step, until the app creates the gate file."""

    def __init__(self, path, parent_pid: Optional[int] = None, poll_s: float = 1.0):
        self.path = Path(path)
        self.parent_pid = int(parent_pid or 0)
        self.poll_s = float(poll_s)
        self._win = None                    # Windows: a handle on the parent, opened now (a reused pid cannot fool it)
        if self.parent_pid and os.name == "nt":
            try:
                import ctypes
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                h = k32.OpenProcess(0x00100000 | 0x1000, False, self.parent_pid)   # SYNCHRONIZE | QUERY_LIMITED
                self._win = (k32, h) if h else None
            except Exception:                               # noqa: BLE001
                self._win = None

    def is_open(self) -> bool:
        try:
            return self.path.exists()
        except OSError:
            return False

    def orphaned(self) -> bool:
        """The app that started this process has gone (POSIX: the parent pid changed; Windows: the parent process
        handle is signalled, or the parent pid no longer exists)."""
        if not self.parent_pid:
            return False
        if os.name == "nt":
            try:
                if self._win is not None:
                    k32, h = self._win
                    return k32.WaitForSingleObject(h, 0) == 0          # WAIT_OBJECT_0: the process has ended
                return pid_alive(self.parent_pid) is False
            except Exception:                               # noqa: BLE001
                return False
        try:
            return os.getppid() != self.parent_pid
        except Exception:                                   # noqa: BLE001
            return False

    def wait(self) -> bool:
        """True once the gate is open; False when the app is gone (the caller stops)."""
        while not self.is_open():
            if self.orphaned():
                return False
            time.sleep(max(0.02, self.poll_s))
        return True


def watch_parent(parent_pid: Optional[int], poll_s: float = 5.0) -> Optional[threading.Thread]:
    """In the early process: exit when the app that started it is gone (POSIX), so an orphan never sits at its gate or
    keeps downloading for a queue nobody shows. Returns the daemon thread (None when there is nothing to watch)."""
    gate = Gate(Path(os.devnull), parent_pid)
    if not gate.parent_pid:
        return None

    def loop():
        while True:
            time.sleep(max(0.05, float(poll_s)))
            if gate.orphaned():
                orphan_exit("the app that started this render has stopped")

    t = threading.Thread(target=loop, name="frontier-early-parent", daemon=True)
    t.start()
    return t
