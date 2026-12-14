"""farm/podfacts.py — what machine a farm render ran on, how big it really is, and whether its GPU can encode.

Frontier 6, plan items K7 and K6. Three jobs, all on the rented pod, all called by farm/runner.py:

    facts()            nproc, the cgroup CPU / memory / pids limits, ffmpeg's version and encoders, nvidia-smi,
                       NVIDIA_DRIVER_CAPABILITIES — logged at the top of every pod log, so a slow render can be told
                       apart from a small machine (a pod says 112 CPUs and is given ~11).
    size_env()         RENDER_WORKERS / MOTION_WORKERS from cpus.pool() (the cgroup quota, not the host's 112), set
                       before make_video is imported because it reads them at import time. Anything the job's spec
                       or your .env already set wins.
    nvenc_probe()      a two-second h264_nvenc encode of a test picture. It only decides anything when
                       FRONTIER_FAST_NVENC=1 (default OFF until a quality check): then use_nvenc_final() points the
                       final mux at h264_nvenc on this pod. Segments stay libx264, and the whole final mux uses one
                       encoder, so a -c copy concat never mixes two.

Switches: FRONTIER_FAST_POD_FACTS=0 (no machine lines), FRONTIER_FAST_POD_SIZING=0 (engine defaults: 6 / 4 workers),
FRONTIER_FAST_NVENC_PROBE=0 (no probe), FRONTIER_FAST_NVENC=1 (use NVENC for the final mux when the probe passed;
default 0), FRONTIER_NVENC_ARGS="..." (the encoder options, for the quality check).
Standard library + cpus.py only; nothing here may stop a render — every probe has a timeout and every failure is a
sentence in the log.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

# What the final mux encodes with on a pod whose probe passed (plan K6: P4 + tune hq; constant quality like crf 21).
NVENC_FINAL = ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq", "-rc", "vbr", "-cq", "21", "-b:v", "0",
               "-profile:v", "high"]
_ENCODER_RX = re.compile(r"^\s*V[\w.]{5}\s+(\S+)", re.M)
_INTERESTING = ("nvenc", "libx264", "libx265", "videotoolbox", "qsv", "vaapi", "amf")
IMAGE_STAMP = "/etc/frontier-image"      # written by farm/Dockerfile (plan K3)


def _platform() -> str:
    return sys.platform


def _on(name: str, default: str = "1") -> bool:
    return (os.environ.get(name, default) or default).strip() != "0"


def _run(argv: list, timeout: float = 20.0) -> tuple:
    """(exit code, stdout + stderr) of a short command; 127 when it is not installed. Never raises."""
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, f"(timed out after {timeout:.0f} s)"
    except OSError as e:
        return 126, str(e)


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""


def _mem_gb() -> float:
    for line in _read("/proc/meminfo").splitlines():
        if line.startswith("MemTotal:"):
            try:
                return round(float(line.split()[1]) / 1024 / 1024, 1)
            except (IndexError, ValueError):
                return 0.0
    return 0.0


def encoders(ffmpeg: str = "ffmpeg") -> list:
    """The video encoders this ffmpeg was built with that matter here (nvenc, libx264, ...)."""
    rc, out = _run([ffmpeg, "-hide_banner", "-encoders"], timeout=20)
    if rc != 0:
        return []
    names = _ENCODER_RX.findall(out)
    return [n for n in names if any(k in n for k in _INTERESTING)]


def facts(ffmpeg: str = "ffmpeg") -> dict:
    """Everything worth knowing about this machine before a render, as a dict (it also goes into the status JSON)."""
    out: dict = {"platform": _platform(), "nproc": os.cpu_count(), "python": sys.version.split()[0]}
    try:
        import cpus
        out["cpus"] = cpus.detect()
        out["usable_cpus"] = cpus.available()
        out["pools"] = {k: cpus.pool(k) for k in ("segments", "browsers", "cuts", "encode")}
    except Exception as e:                              # noqa: BLE001 - facts are a nicety
        out["cpus_error"] = str(e)[:120]
    # the prebuilt image's stamp (farm/Dockerfile, plan K3); "" on a stock image that provision.sh set up
    stamp = _read(IMAGE_STAMP)
    out["image"] = stamp.splitlines()[0].strip() if stamp else ""
    out["cgroup_cpu_max"] = _read("/sys/fs/cgroup/cpu.max")
    out["cgroup_pids_max"] = _read("/sys/fs/cgroup/pids.max")
    out["cgroup_memory_max"] = _read("/sys/fs/cgroup/memory.max")
    out["mem_gb"] = _mem_gb()
    path = shutil.which(ffmpeg) or ""
    out["ffmpeg_path"] = path
    rc, ver = _run([ffmpeg, "-version"], timeout=20)
    out["ffmpeg_version"] = ver.splitlines()[0].strip() if rc == 0 and ver else "(no ffmpeg)"
    out["encoders"] = encoders(ffmpeg) if rc == 0 else []
    out["nvidia_driver_capabilities"] = os.environ.get("NVIDIA_DRIVER_CAPABILITIES", "")
    rc, smi = _run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
                   timeout=20)
    out["gpu"] = smi.strip().splitlines()[0].strip() if rc == 0 and smi.strip() else ""
    rc, ld = _run(["ldconfig", "-p"], timeout=10)
    out["libnvidia_encode"] = bool(rc == 0 and "libnvidia-encode" in ld)
    try:
        out["vulkan_icds"] = sorted(p.name for p in Path("/usr/share/vulkan/icd.d").glob("*.json"))
    except OSError:
        out["vulkan_icds"] = []
    return out


def lines(f: dict) -> list:
    """The machine in four short log lines."""
    cg = f.get("cgroup_cpu_max") or "none"
    pools = f.get("pools") or {}
    rows = [f"machine: {f.get('usable_cpus', '?')} CPUs usable (nproc says {f.get('nproc')}, cgroup cpu.max {cg!r}), "
            f"{f.get('mem_gb') or '?'} GB RAM, pids.max {f.get('cgroup_pids_max') or '?'}",
            f"machine: ffmpeg {f.get('ffmpeg_version')} at {f.get('ffmpeg_path') or '?'}; encoders "
            f"{', '.join(f.get('encoders') or []) or 'none of interest'}",
            f"machine: GPU {f.get('gpu') or 'none visible'}; NVIDIA_DRIVER_CAPABILITIES="
            f"{f.get('nvidia_driver_capabilities') or '(unset)'}; libnvidia-encode "
            f"{'present' if f.get('libnvidia_encode') else 'absent'}; vulkan {', '.join(f.get('vulkan_icds') or []) or 'none'}"]
    if pools:
        rows.append("machine: pools " + ", ".join(f"{k} {v}" for k, v in pools.items()))
    rows.append(f"machine: image {f.get('image') or 'stock (installed at boot by farm/provision.sh)'}")
    return rows


def size_env(environ=None) -> dict:
    """Set RENDER_WORKERS / MOTION_WORKERS from this machine's real CPU budget, unless already set. Returns what it
    set ({} when FRONTIER_FAST_POD_SIZING=0, or when everything was already given). Also points a static ffmpeg's
    fontconfig at the system config, which it may not find on its own."""
    env = os.environ if environ is None else environ
    if (env.get("FRONTIER_FAST_POD_SIZING", "1") or "1").strip() == "0":
        return {}
    try:
        import cpus
    except ImportError:
        return {}
    want = {"RENDER_WORKERS": cpus.pool("segments"), "MOTION_WORKERS": cpus.pool("browsers")}
    done = {}
    for k, v in want.items():
        if not (env.get(k) or "").strip():
            env[k] = str(v)
            done[k] = str(v)
    if not env.get("FONTCONFIG_FILE") and Path("/etc/fonts/fonts.conf").is_file():
        env["FONTCONFIG_FILE"] = "/etc/fonts/fonts.conf"
        done["FONTCONFIG_FILE"] = "/etc/fonts/fonts.conf"
    return done


def nvenc_args() -> list:
    """The final-mux encoder options for NVENC; FRONTIER_NVENC_ARGS replaces everything after "-c:v h264_nvenc"."""
    custom = (os.environ.get("FRONTIER_NVENC_ARGS") or "").split()
    return ["-c:v", "h264_nvenc", *custom] if custom else list(NVENC_FINAL)


def _fps(ffmpeg: str, codec_args: list, frames: int = 60, timeout: float = 60) -> tuple:
    """(ok, fps, last stderr line) for encoding `frames` 1080p test frames to nowhere."""
    argv = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-f", "lavfi",
            "-i", "testsrc2=size=1920x1080:rate=30", "-frames:v", str(frames), *codec_args,
            "-pix_fmt", "yuv420p", "-f", "null", "-"]
    t0 = time.time()
    rc, out = _run(argv, timeout=timeout)
    dt = max(1e-3, time.time() - t0)
    last = (out.strip().splitlines() or [""])[-1][:200]
    return rc == 0, round(frames / dt, 1), last


def nvenc_probe(ffmpeg: str = "ffmpeg", f: dict = None) -> dict:
    """Can this pod encode H.264 on its GPU? {"ok", "why", "nvenc_fps", "x264_fps"} — x264 is timed on the same
    test picture so the log shows both (benchmark B5). Off with FRONTIER_FAST_NVENC_PROBE=0."""
    res = {"ok": False, "why": "", "nvenc_fps": 0.0, "x264_fps": 0.0}
    if not _on("FRONTIER_FAST_NVENC_PROBE"):
        res["why"] = "probe switched off (FRONTIER_FAST_NVENC_PROBE=0)"
        return res
    if not _platform().startswith("linux"):
        res["why"] = "not a Linux pod"
        return res
    f = f if f is not None else {}
    encs = f.get("encoders") if "encoders" in f else encoders(ffmpeg)
    if not any(e == "h264_nvenc" for e in (encs or [])):
        res["why"] = "this ffmpeg has no h264_nvenc"
        return res
    gpu = f.get("gpu") if "gpu" in f else ""
    if not gpu:
        rc, smi = _run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"], timeout=20)
        gpu = smi.strip() if rc == 0 else ""
    if not gpu:
        res["why"] = "no NVIDIA driver visible (nvidia-smi)"
        return res
    ok, fps, last = _fps(ffmpeg, ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq"])
    res["nvenc_fps"] = fps if ok else 0.0
    if not ok:
        res["why"] = f"h264_nvenc test encode failed: {last or 'no message'}"
    else:
        res["ok"] = True
        res["why"] = f"h264_nvenc encodes ({gpu})"
    xok, xfps, _ = _fps(ffmpeg, ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"])
    res["x264_fps"] = xfps if xok else 0.0
    return res


def use_nvenc_final(mv, probe: dict) -> bool:
    """Point the engine's final mux at h264_nvenc for this process, when FRONTIER_FAST_NVENC=1 and the probe passed.

    make_video's final mux writes "-c:v libx264" followed by _x264_final(style); ffmpeg keeps the LAST -c:v given
    for a stream, so returning "-c:v h264_nvenc ..." from _x264_final switches the encoder for the whole final pass
    (and only it: segments keep _x264_segment). Returns True when it switched."""
    if not _on("FRONTIER_FAST_NVENC", "0"):
        return False
    if not (probe or {}).get("ok"):
        return False
    orig = getattr(mv, "_x264_final", None)
    if not callable(orig):
        return False
    args = nvenc_args()

    def _nvenc_final(style, _args=tuple(args)):
        return list(_args)

    _nvenc_final.__wrapped__ = orig                   # for a reviewer poking at it; and to undo in tests
    mv._x264_final = _nvenc_final
    return True
