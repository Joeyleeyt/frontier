"""cpus — how many CPUs this render may really use (Frontier 6, plan item K7).

os.cpu_count() reports the HOST's cores. A cloud pod says 112 while its cgroup quota gives it ~11, so ffmpeg (whose
-threads / -filter_threads default to the CPU count) and our own pools oversubscribe and the kernel throttles them.

    import cpus
    cpus.available()              # usable CPUs: cgroup v2 cpu.max, cgroup v1 CFS quota, the affinity mask, cpu_count
    cpus.ffmpeg_threads(6)        # threads for each of 6 ffmpeg processes running side by side
    cpus.filter_args(1)           # ["-filter_threads", N, "-filter_complex_threads", N] (global ffmpeg options)
    cpus.pool("segments")         # workers for 'segments' | 'browsers' | 'cuts' | 'encode'

On the Mac and on Windows the numbers are what Frontier used before (the cgroup files do not exist there), and the
pools keep their Mac caps (6 segment workers, 4 browsers): the measured limits of that machine, not of the CPU count.
FRONTIER_CPUS=N overrides the detection; FRONTIER_POOL_<KIND>=N overrides one pool; FRONTIER_FAST_CPUS=0 goes back
to plain os.cpu_count().
"""
import math
import os
import sys
from pathlib import Path
from typing import Optional

# Where the cgroup and proc files live: the tests point these at a fake tree.
_CGROUP_ROOT = Path("/sys/fs/cgroup")
_PROC_SELF_CGROUP = Path("/proc/self/cgroup")

_cache: dict = {}


def _enabled() -> bool:
    return os.environ.get("FRONTIER_FAST_CPUS", "1") != "0"


def _platform() -> str:
    return sys.platform


def _read(path: Path) -> Optional[str]:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None


def _cgroup_dirs(controller: str = "") -> list:
    """The cgroup folders that limit this process, innermost first: its own cgroup and every parent up to the root
    (a limit can sit on any level). v2 has one tree; v1 has one per controller ('cpu', 'memory')."""
    dirs = []
    text = _read(_PROC_SELF_CGROUP) or ""
    for line in text.splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        hier, ctrls, rel = parts
        if controller:
            if controller not in ctrls.split(","):
                continue
            bases = [_CGROUP_ROOT / controller, _CGROUP_ROOT / ctrls]
        else:
            if hier != "0" or ctrls != "":
                continue
            bases = [_CGROUP_ROOT]
        for base in bases:
            rel_parts = [p for p in rel.strip("/").split("/") if p]
            while True:
                d = base.joinpath(*rel_parts) if rel_parts else base
                if d not in dirs:
                    dirs.append(d)
                if not rel_parts:
                    break
                rel_parts = rel_parts[:-1]
    # a container usually sees its own cgroup as the root of the mount, whatever /proc/self/cgroup says
    for d in ([_CGROUP_ROOT / controller, _CGROUP_ROOT] if controller else [_CGROUP_ROOT]):
        if d not in dirs:
            dirs.append(d)
    return dirs


def _quota_v2() -> Optional[float]:
    """cgroup v2: 'cpu.max' holds '<quota> <period>' or 'max <period>'. The tightest level wins."""
    best = None
    for d in _cgroup_dirs():
        text = _read(d / "cpu.max")
        if not text:
            continue
        parts = text.split()
        if len(parts) < 1 or parts[0] == "max":
            continue
        try:
            quota = float(parts[0])
            period = float(parts[1]) if len(parts) > 1 else 100000.0
        except ValueError:
            continue
        if quota > 0 and period > 0:
            q = quota / period
            best = q if best is None else min(best, q)
    return best


def _quota_v1() -> Optional[float]:
    """cgroup v1: cpu.cfs_quota_us (-1 = no limit) over cpu.cfs_period_us."""
    best = None
    for d in _cgroup_dirs("cpu") + _cgroup_dirs("cpu,cpuacct"):
        q, p = _read(d / "cpu.cfs_quota_us"), _read(d / "cpu.cfs_period_us")
        if not q or not p:
            continue
        try:
            quota, period = float(q), float(p)
        except ValueError:
            continue
        if quota > 0 and period > 0:
            v = quota / period
            best = v if best is None else min(best, v)
    return best


def _affinity() -> Optional[int]:
    fn = getattr(os, "sched_getaffinity", None)               # Linux only
    if fn is None:
        return None
    try:
        return len(fn(0)) or None
    except OSError:
        return None


def detect() -> dict:
    """Every number available() looks at, for the machine-facts log line (runner start, render start)."""
    v2, v1 = _quota_v2(), _quota_v1()
    return {"cpu_count": os.cpu_count(), "affinity": _affinity(),
            "cgroup_v2_quota": None if v2 is None else round(v2, 2),
            "cgroup_v1_quota": None if v1 is None else round(v1, 2),
            "override": os.environ.get("FRONTIER_CPUS") or None, "platform": _platform()}


def available(refresh: bool = False) -> int:
    """Usable CPUs: the smallest of the cgroup quota (v2, then v1), the affinity mask and os.cpu_count(); at least 1.
    FRONTIER_CPUS=N wins over all of it. FRONTIER_FAST_CPUS=0: plain os.cpu_count() (the old behaviour)."""
    over = os.environ.get("FRONTIER_CPUS", "").strip()
    if over:
        try:
            return max(1, int(float(over)))
        except ValueError:
            pass
    base = os.cpu_count() or 4
    if not _enabled():
        return base
    if not refresh and "n" in _cache:
        return _cache["n"]
    n = base
    aff = _affinity()
    if aff:
        n = min(n, aff)
    quota = _quota_v2()
    if quota is None:
        quota = _quota_v1()
    if quota is not None:
        n = min(n, max(1, int(math.floor(quota + 0.5))))     # 11.0 -> 11, 0.5 -> 1, 2.6 -> 3
    n = max(1, n)
    _cache["n"] = n
    return n


def ffmpeg_threads(parallel: int = 1) -> int:
    """Threads to give each ffmpeg when `parallel` of them run side by side (-threads / -filter_threads)."""
    try:
        par = max(1, int(parallel))
    except (TypeError, ValueError):
        par = 1
    over = os.environ.get("FRONTIER_FFMPEG_THREADS", "").strip()
    if over:
        try:
            return max(1, int(over))
        except ValueError:
            pass
    return max(1, available() // par)


def filter_args(parallel: int = 1) -> list:
    """Global ffmpeg options that size its filter thread pools to this machine's real CPUs (on a pod the defaults are
    the host's 112). Put them before the first -i. Empty when FRONTIER_FAST_CPUS=0 (ffmpeg's own defaults)."""
    if not _enabled():
        return []
    n = str(ffmpeg_threads(parallel))
    return ["-filter_threads", n, "-filter_complex_threads", n]


def pool(kind: str, light: bool = False) -> int:
    """Worker count for one kind of parallel work on this machine.

    segments  parallel segment encodes (each ffmpeg runs FFMPEG_THREADS=2): the Mac keeps its measured cap of 6
              (10 encodes on 12 cores starved the Chromium driver); a Linux pod gets quota / 2 (no cap of 6).
    browsers  parallel headless Chromium renderers: 4 on the Mac / Windows (8 was only ~15 % faster and broke the
              Playwright start); a pod gets one per 2 CPUs and 2 GB of memory, at most 8.
    cuts      local post-processing of YouTube cuts (libx264 on nice 10) next to everything else: 3 on the Mac, up to 4.
              `light` (Frontier 6 speed, 10-16: youtube.py's cut without yt-dlp's re-encode, its own encode veryfast on
              2 threads — about a fifth of the CPU a cut took): one per 2 CPUs, at least 2 — 6 on a 12-core Mac, 5 on a
              10-core mini, at most 6 on the Mac and 8 elsewhere.
    encode    whole-clip encodes such as cinema treatments: up to 4.
    FRONTIER_POOL_<KIND>=N overrides one kind (e.g. FRONTIER_POOL_SEGMENTS=4)."""
    kind = str(kind or "").strip().lower()
    over = os.environ.get("FRONTIER_POOL_" + kind.upper(), "").strip()
    if over:
        try:
            return max(1, int(over))
        except ValueError:
            pass
    n = available()
    plat = _platform()
    linux = plat.startswith("linux")
    if kind == "segments":
        try:
            per = max(1, int(os.environ.get("FFMPEG_THREADS", "2")))
        except ValueError:
            per = 2
        if linux and _enabled():
            return max(2, n // per)
        return min(6, max(2, n // 2))
    if kind == "browsers":
        if linux and _enabled():
            mem_gb = _mem_total_gb()
            by_mem = int(mem_gb // 2) if mem_gb else 4
            return max(1, min(8, n // 2, by_mem))
        return 4
    if kind == "cuts":
        if light:
            return min(6 if plat == "darwin" else 8, max(2, n // 2))
        if plat == "darwin":
            return min(3, max(1, n // 4))
        return min(4, max(1, n // 3))
    if kind == "encode":
        return min(4, max(1, n // 3))
    return max(1, n // 2)


def _mem_total_gb() -> Optional[float]:
    """Memory this process may use (cgroup limit if tighter than the host's MemTotal), Linux only."""
    total = None
    text = _read(Path("/proc/meminfo")) or ""
    for line in text.splitlines():
        if line.startswith("MemTotal:"):
            try:
                total = float(line.split()[1]) / (1024.0 * 1024.0)
            except (IndexError, ValueError):
                pass
    for d in _cgroup_dirs():
        v = _read(d / "memory.max")
        if v and v != "max":
            try:
                lim = float(v) / (1024.0 ** 3)
                total = lim if total is None else min(total, lim)
            except ValueError:
                pass
    return total
