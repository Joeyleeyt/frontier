#!/usr/bin/env python3
"""doctor.py — can this computer make Frontier videos, and how many at once? Made for Linux servers; runs on a Mac.

    python doctor.py             every check, 2-4 minutes
    python doctor.py --quick     the fast ones: no speed test, no YouTube download (about 30 s)
    python doctor.py --json      the same, as JSON (to paste into a support message)
    sudo frontier doctor         on a server installed with linux/install.sh (README-LINUX.md)

What it checks: the processor's speed per video ("lane") against Robin's Mac mini M4 Pro, memory, the disk (free
space, write speed), steal on a shared server (time the provider gives your cores to someone else), ffmpeg, fonts,
Deno, Chromium drawing a real Frontier graphic, the subtitle model, YouTube from this server's address ("Sign in to
confirm you're not a bot"), Claude (which login, until when, one tiny request), and on a server its services.

It only reads and measures — no setting is changed. Test files go to a temporary folder that is deleted. While a
video renders, the speed tests are skipped: they would measure the render, not the machine.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "linux"))

# What the same tests measure on an M4 Pro (12 cores; GB6 ~3,750 single / ~20,400 multi) — Robin's MacBook Pro, the
# same chip as his Mac mini, the machine every render-time estimate in Frontier comes from. Measured with this file
# (--calibrate) on 2026-10-21, best of two runs, with other work on the Mac (load ~4.5 of 12 cores): an idle M4 Pro
# may be a little faster, so scores read slightly high rather than low.
REF = {"x264_multi_fps": 567.0, "x264_single_fps": 84.7, "chromium_fps": 12.15}
# One video at a time needs about 40 % of that machine's multi-core speed: the floor the VPS research set (GB6
# multi-core 8,000 of 20,400 — OVH VPS-4, Hostinger KVM 8 and Netcup pass it, a shared Contabo VPS does not).
LANE_FLOOR = 40.0
# A 30-minute video on the M4 Pro: ~62 min of computing and ~214 min of waiting on Claude, the voice and footage
# (measured from Robin's jobs, 70-85 % of the wall clock is API wait — a faster processor shortens only the rest).
CPU_MIN, API_MIN, REAL_WORLD = 62.0, 214.0, 0.6
YT_TEST = "aqz-KE-bpKQ"          # Big Buck Bunny on the Blender Foundation's channel: public since 2014, up to 4K
LEVELS = {"ok": "ok", "warn": "!!", "err": "XX", "skip": "--"}


def _env_from_dotenv() -> None:
    """Frontier's .env into os.environ (the engine reads its settings the same way), never over what is set."""
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env", override=False)
        return
    except ImportError:
        pass
    try:
        for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.*)$", line)
            if m and m.group(1) not in os.environ:
                os.environ[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    except OSError:
        pass


def _run(cmd: list, timeout: float = 60, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, **kw)


def _ffmpeg() -> str:
    return os.environ.get("FFMPEG") or shutil.which("ffmpeg") or ""


class Report:
    def __init__(self, as_json: bool):
        self.rows, self.facts, self.as_json = [], {}, as_json

    def add(self, area: str, level: str, text: str, **facts) -> None:
        self.rows.append({"area": area, "level": level, "text": text, **facts})
        if not self.as_json:
            print(f"  {LEVELS[level]}  {area:<10} {text}", flush=True)

    def worst(self) -> str:
        order = ["ok", "skip", "warn", "err"]
        return max((r["level"] for r in self.rows), key=order.index, default="ok")


# ── the machine ──────────────────────────────────────────────────────────────────────────────────────────────────
def os_line() -> str:
    if sys.platform.startswith("linux"):
        try:
            rel = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', Path("/etc/os-release").read_text(), re.M))
            return f"{rel.get('PRETTY_NAME', 'Linux')}, {platform.machine()}"
        except OSError:
            return f"Linux, {platform.machine()}"
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}, {platform.machine()}"
    return f"{platform.system()} {platform.release()}, {platform.machine()}"


def cpu_model() -> str:
    try:
        if sys.platform.startswith("linux"):
            m = re.search(r"^model name\s*:\s*(.+)$", Path("/proc/cpuinfo").read_text(), re.M)
            return m.group(1).strip() if m else platform.processor()
        if sys.platform == "darwin":
            return _run(["sysctl", "-n", "machdep.cpu.brand_string"]).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return platform.processor() or "unknown"


def usable_cpus() -> int:
    try:
        import cpus
        return int(cpus.available())
    except Exception:                                       # noqa: BLE001
        return os.cpu_count() or 1


def memory_gb() -> dict:
    """{"total", "available", "swap"} in GB — inside a container, its own limit rather than the host's."""
    out = {"total": 0.0, "available": 0.0, "swap": 0.0}
    if sys.platform.startswith("linux"):
        mi = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, _, v = line.partition(":")
            mi[k] = int(v.split()[0]) / 1048576 if v.split() else 0
        out = {"total": mi.get("MemTotal", 0), "available": mi.get("MemAvailable", 0), "swap": mi.get("SwapTotal", 0)}
        try:
            lim = Path("/sys/fs/cgroup/memory.max").read_text().strip()
            if lim != "max":
                cg = int(lim) / 1073741824
                if cg < out["total"]:
                    used = int(Path("/sys/fs/cgroup/memory.current").read_text()) / 1073741824
                    out.update(total=cg, available=max(0.0, cg - used))
        except (OSError, ValueError):
            pass
    elif sys.platform == "darwin":
        try:
            out["total"] = int(_run(["sysctl", "-n", "hw.memsize"]).stdout) / 1073741824
            lvl = int(_run(["sysctl", "-n", "kern.memorystatus_level"]).stdout or 0)
            out["available"] = out["total"] * lvl / 100
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    return out


def cpu_times() -> tuple:
    """(steal, total) jiffies from /proc/stat — (0, 0) where there is none."""
    try:
        f = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
        return f[7], sum(f)
    except (OSError, ValueError, IndexError):
        return 0, 0


def output_root() -> Path:
    want = (os.environ.get("FRONTIER_OUTPUT") or "").strip()
    return Path(want).expanduser() if want else HERE / "output"


def existing(p: Path) -> Path:
    """The nearest folder of `p` that exists — a test never creates folders (an unplugged drive's path would land
    on the system disk)."""
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


def video_busy() -> str:
    """Why a speed test now would measure a render rather than the machine ('' when the machine is quiet)."""
    for port in {os.environ.get("FRONTIER_PORT") or "7860", "7860", "7897"}:
        try:
            import urllib.request
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/queue", timeout=3) as r:
                if json.loads(r.read().decode("utf-8")).get("busy"):
                    return f"a video is rendering (the page on port {port})"
        except Exception:                                   # noqa: BLE001 - nothing answering = nothing rendering there
            pass
    try:
        ps = _run(["ps", "-eo", "args="] if sys.platform.startswith("linux") else ["ps", "-axo", "args="], timeout=10).stdout
        n = sum(1 for a in ps.splitlines() if re.search(r"(^|/)ffmpeg\s|chrome-headless-shell", a))
        if n:
            return f"{n} ffmpeg/Chromium process(es) are running"
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


# ── speed ────────────────────────────────────────────────────────────────────────────────────────────────────────
def x264_fps(threads: int, frames: int, tries: int = 2) -> float:
    """Frames per second encoding 1080p H.264 the way Frontier's segments are (libx264 veryfast) — best of `tries`."""
    ff, best = _ffmpeg(), 0.0
    for _ in range(tries):
        t0 = time.perf_counter()
        r = _run([ff, "-hide_banner", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30",
                  "-frames:v", str(frames), "-threads", str(threads), "-c:v", "libx264", "-preset", "veryfast",
                  "-crf", "20", "-pix_fmt", "yuv420p", "-f", "null", "-"], timeout=600)
        dt = time.perf_counter() - t0
        if r.returncode != 0:
            raise RuntimeError((r.stderr or "ffmpeg failed").strip()[-300:])
        best = max(best, frames / dt)
    return best


def disk_write_mb_s(folder: Path, mb: int = 256) -> float:
    p = existing(folder) / ".frontier-doctor-write.tmp"
    block = os.urandom(8 << 20)
    t0 = time.perf_counter()
    try:
        with open(p, "wb") as f:
            for _ in range(max(1, mb // 8)):
                f.write(block)
            f.flush()
            os.fsync(f.fileno())
        return mb / (time.perf_counter() - t0)
    finally:
        p.unlink(missing_ok=True)


def score_of(fps: float, key: str) -> float | None:
    return round(100 * fps / REF[key], 1) if REF.get(key) else None


def chromium_render(tmp: Path, seconds: float = 3.0) -> dict:
    """One real Frontier motion graphic (title card with accents and an emoji) through motion.render_scenes —
    Playwright's Chromium, frame by frame, into ffmpeg — then the result is opened and checked for a picture."""
    import contextlib
    import io
    os.environ.setdefault("FRONTIER_NO_BROWSER", "1")
    cwd = os.getcwd()
    os.chdir(HERE)
    try:
        with contextlib.redirect_stdout(io.StringIO()):     # the engine's own start-up lines are not checks
            import make_video as mv
            import motion
            import styles
            styles.apply_to_engine(mv, motion)
            spec = {"template": "title", "title": "Frontier doctor", "subtitle": "Příliš žluťoučký kůň úpěl · Größe · 🚀"}
            sc = motion.plan_scenes([spec], seconds, style="documentary", seed=3)[0]
            sc["duration"] = seconds
            out = tmp / "doctor_motion.mp4"
            t0 = time.perf_counter()
            motion.render_scenes([(sc, str(out))], workdir=tmp / "frames", workers=1)
            dt = time.perf_counter() - t0
    finally:
        os.chdir(cwd)
    if not out.exists() or out.stat().st_size < 5000:
        raise RuntimeError("the graphic came out empty — Chromium did not draw")
    frames = int(round(seconds * 30))
    # the middle frame, 64x36 grey: a page that drew nothing is one flat colour
    r = subprocess.run([_ffmpeg(), "-v", "error", "-ss", f"{seconds / 2:.2f}", "-i", str(out), "-frames:v", "1",
                        "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=60)
    px = r.stdout
    spread = (max(px) - min(px)) if px else 0
    if spread < 30:
        raise RuntimeError("the graphic is one flat colour — the page did not draw its text")
    return {"seconds": dt, "fps": frames / dt, "spread": spread}


def whisper_check() -> str:
    from faster_whisper import WhisperModel
    model = WhisperModel(os.environ.get("WHISPER_MODEL", "base"), device="cpu", compute_type="int8")
    segs, _ = model.transcribe(str(HERE / "assets" / "tests" / "voice_check.mp3"), language="en")
    return " ".join(s.text.strip() for s in segs)


# ── YouTube ──────────────────────────────────────────────────────────────────────────────────────────────────────
def ytdlp_cmd() -> list:
    """Frontier's own yt-dlp command (youtube.ytdlp: Deno or Node, your cookies, proxy and YTDLP_ARGS)."""
    try:
        import youtube
        cmd = youtube.ytdlp(YT_TEST)
        if cmd:
            return cmd
    except Exception:                                       # noqa: BLE001 - the plain command then
        pass
    b = shutil.which("yt-dlp")
    return [b] if b else [sys.executable, "-m", "yt_dlp"]


def youtube_probe(tmp: Path, download: bool) -> dict:
    url = f"https://www.youtube.com/watch?v={YT_TEST}"
    base = ytdlp_cmd() + ["--no-warnings", "--no-playlist"]
    r = _run(base + ["-J", "--skip-download", url], timeout=180)
    err = (r.stderr or "").strip()
    out = {"blocked": bool(re.search(r"not a bot|sign in to confirm|429|too many requests", err, re.I)),
           "error": err.splitlines()[-1][:300] if (r.returncode and err) else "", "max_height": 0, "downloaded": None}
    if r.returncode == 0:
        try:
            info = json.loads(r.stdout)
            out["max_height"] = max([int(f.get("height") or 0) for f in info.get("formats", [])
                                     if f.get("vcodec") not in (None, "none") and f.get("url")] or [0])
        except (ValueError, TypeError):
            pass
    if download and r.returncode == 0:
        dest = tmp / "yt_section.mp4"
        d = _run(base + ["-f", "bv*[height<=720][ext=mp4]/bv*[height<=720]", "--download-sections", "*30-33",
                         "--force-keyframes-at-cuts", "-o", str(dest), url], timeout=300)
        got = [p for p in tmp.glob("yt_section*") if p.stat().st_size > 10000]
        out["downloaded"] = bool(got)
        if not got:
            e2 = (d.stderr or "").strip()
            out["blocked"] = out["blocked"] or bool(re.search(r"not a bot|sign in to confirm|429", e2, re.I))
            out["error"] = e2.splitlines()[-1][:300] if e2 else "nothing was downloaded"
    return out


# ── the checks ───────────────────────────────────────────────────────────────────────────────────────────────────
def run_checks(quick: bool, rep: Report, force_bench: bool = False) -> dict:
    is_linux = sys.platform.startswith("linux")
    ver = (HERE / ".frontier" / "version").read_text().strip() if (HERE / ".frontier" / "version").exists() else "?"
    rep.add("system", "ok", f"{os_line()} · Python {platform.python_version()} · Frontier {ver} · {socket.gethostname()}")
    if is_linux and platform.machine() not in ("x86_64", "AMD64"):
        rep.add("system", "warn", "an ARM server: Frontier is tested on x86-64 Linux")

    mem = memory_gb()
    lanes_ram = 0 if mem["total"] < 7 else 1 if mem["total"] < 28 else 2 if mem["total"] < 56 else 3
    lvl = "err" if mem["total"] < 7 else "warn" if mem["total"] < 15 else "ok"
    extra = "" if mem["swap"] >= 1 or not is_linux else " — no swap: a memory peak ends a render instead of slowing it"
    rep.add("memory", lvl if not extra or lvl != "ok" else "warn",
            f"{mem['total']:.0f} GB ({mem['available']:.0f} GB free now, swap {mem['swap']:.0f} GB){extra}",
            total_gb=round(mem["total"], 1), lanes=lanes_ram)

    root = output_root()
    probe = existing(root)
    free = shutil.disk_usage(probe).free / 1e9
    lvl = "err" if free < 25 else "warn" if free < 80 else "ok"
    rep.add("disk", lvl, f"{free:.0f} GB free where videos go ({root}) — a long video needs 3-15 GB while it is made",
            free_gb=round(free))

    busy = "" if force_bench else video_busy()
    lanes_cpu = None
    n_cpu = usable_cpus()
    if quick:
        rep.add("cpu", "skip", f"{cpu_model()}, {n_cpu} cores — speed test skipped (--quick)", cores=n_cpu)
    elif busy:
        rep.add("cpu", "skip", f"{cpu_model()}, {n_cpu} cores — speed test skipped: {busy}", cores=n_cpu)
    elif not _ffmpeg():
        rep.add("cpu", "skip", "no ffmpeg — cannot measure")
    else:
        s0 = cpu_times()
        multi = x264_fps(0, 240)
        s1 = cpu_times()
        single = x264_fps(1, 60, tries=1)
        sm, ss = score_of(multi, "x264_multi_fps"), score_of(single, "x264_single_fps")
        steal = 100 * (s1[0] - s0[0]) / (s1[1] - s0[1]) if s1[1] > s0[1] else 0.0
        if sm is not None:
            lanes_cpu = int(sm // LANE_FLOOR)
            f = 0.5 * 100 / max(sm, 1) + 0.5 * 100 / max(ss or sm, 1)
            per_day = REAL_WORLD * 1440 / (API_MIN + CPU_MIN * f)
            lvl = "err" if sm < 0.5 * LANE_FLOOR else "warn" if sm < LANE_FLOOR else "ok"
            rep.add("cpu", lvl, f"{cpu_model()}, {n_cpu} cores: {sm:.0f} % of Robin's Mac mini M4 Pro on all cores, "
                                f"{ss:.0f} % on one — the computing part of a video takes ~{f:.1f}x as long; "
                                f"about {per_day:.1f} long videos a day per lane (an estimate)",
                    score_multi=sm, score_single=ss, x264_multi_fps=round(multi, 1), x264_single_fps=round(single, 1),
                    cores=n_cpu, lanes=lanes_cpu)
        else:
            rep.add("cpu", "ok", f"{cpu_model()}, {n_cpu} cores: x264 {multi:.0f} fps all cores, {single:.0f} fps one",
                    x264_multi_fps=round(multi, 1), x264_single_fps=round(single, 1), cores=n_cpu)
        if is_linux:
            lvl = "err" if steal > 10 else "warn" if steal > 5 else "ok"
            rep.add("steal", lvl, f"{steal:.1f} % of the processor went to other customers during the test"
                                  + (" — ask your provider to move the server, or pick another plan" if lvl != "ok" else ""),
                    steal_pct=round(steal, 2))
        try:
            w = disk_write_mb_s(probe)
            rep.add("disk", "warn" if w < 150 else "ok", f"writes {w:.0f} MB/s", write_mb_s=round(w))
        except OSError as e:
            rep.add("disk", "err", f"cannot write where videos go: {e}")

    # ffmpeg
    ff = _ffmpeg()
    if not ff:
        rep.add("ffmpeg", "err", "not installed")
    else:
        v = _run([ff, "-version"]).stdout.splitlines()[0] if ff else ""
        enc, fil = _run([ff, "-hide_banner", "-encoders"]).stdout, _run([ff, "-hide_banner", "-filters"]).stdout
        miss = [n for n in ("libx264", "aac") if f" {n} " not in enc] + \
               [n for n in ("subtitles", "drawtext") if f" {n} " not in fil]
        m = re.search(r"version n?(\d+)\.(\d+)", v)
        old = bool(m and int(m.group(1)) < 8)
        rep.add("ffmpeg", "err" if miss else "warn" if old else "ok",
                v[:60] + (f" — missing {', '.join(miss)}" if miss else "") +
                (" — older than the 8.1 Frontier is checked with" if old else ""), path=ff)

    # fonts (Linux: what Chromium falls back on for what Frontier does not bundle)
    if is_linux and shutil.which("fc-list"):
        fams = _run(["fc-list", ":", "family"]).stdout
        want = {"Noto Color Emoji": "emoji", "Noto Sans CJK": "Chinese/Japanese/Korean", "Noto Sans": "accents and "
                "other alphabets", "Liberation Sans": "Arial's stand-in"}
        miss = [why for fam, why in want.items() if fam not in fams]
        rep.add("fonts", "warn" if miss else "ok",
                ("missing: " + ", ".join(miss) + " (sudo apt install fonts-noto-core fonts-noto-color-emoji "
                 "fonts-noto-cjk fonts-liberation)") if miss else "Noto (+ emoji, CJK) and Liberation are installed")

    # Deno / Node for YouTube's JavaScript check
    deno = shutil.which("deno")
    if deno:
        dv = re.search(r"deno (\d+\.\d+\.\d+)", _run([deno, "--version"]).stdout or "")
        good = dv and tuple(map(int, dv.group(1).split("."))) >= (2, 3, 0)
        rep.add("deno", "ok" if good else "warn", f"Deno {dv.group(1) if dv else '?'}" +
                ("" if good else " — yt-dlp needs 2.3.0 or newer for YouTube's JavaScript check"))
    else:
        node = shutil.which("node")
        nv = re.search(r"v(\d+)", _run([node, "--version"]).stdout) if node else None
        if nv and int(nv.group(1)) >= 22:
            rep.add("deno", "ok", f"no Deno; Node.js {nv.group(0)} solves YouTube's JavaScript check")
        else:
            rep.add("deno", "warn", "no Deno (and no Node.js 22+): YouTube hands yt-dlp low resolutions only — "
                                    "linux/install.sh installs Deno")

    # Python packages the engine imports (looked up, not imported: nothing loads twice into this process)
    import importlib.util as iu
    miss = [m for m in ("playwright", "faster_whisper", "numpy", "PIL", "requests", "flask", "cv2", "scipy")
            if iu.find_spec(m) is None]
    yt_mod = iu.find_spec("yt_dlp") is not None
    if not yt_mod and not (os.environ.get("YTDLP_BIN") or shutil.which("yt-dlp")):
        miss.append("yt-dlp")
    rep.add("python", "err" if miss else "ok", ("missing: " + ", ".join(miss)) if miss
            else "every package Frontier imports is there")
    if yt_mod and iu.find_spec("yt_dlp_ejs") is None and not os.environ.get("YTDLP_BIN"):
        rep.add("python", "warn", "yt-dlp has no YouTube challenge solver: pip install 'yt-dlp[default]'")

    # Chromium draws a real graphic (not beside a render: one more browser on a full machine is how renders die)
    if busy:
        rep.add("chromium", "skip", f"skipped: {busy}")
    else:
        with tempfile.TemporaryDirectory(prefix="frontier-doctor-") as t:
            try:
                c = chromium_render(Path(t))
                sc = score_of(c["fps"], "chromium_fps")
                rep.add("chromium", "ok", f"drew a 3-second Frontier graphic in {c['seconds']:.1f} s "
                                          f"({c['fps']:.1f} frames/s" + (f", {sc:.0f} % of the M4 Pro" if sc else "") + ")",
                        fps=round(c["fps"], 2), score=sc)
            except Exception as e:                          # noqa: BLE001
                rep.add("chromium", "err", f"could not draw a graphic: {str(e)[:300]}")

    # subtitles model
    if quick:
        cache = Path.home() / ".cache" / "huggingface" / "hub"
        have = any(cache.glob("models--*faster-whisper-base*")) if cache.exists() else False
        rep.add("whisper", "ok" if have else "warn", "subtitle model downloaded" if have else
                "the subtitle model is not downloaded yet — the first video fetches it (150 MB)")
    else:
        try:
            said = whisper_check()
            good = "frontier" in said.lower()
            rep.add("whisper", "ok" if good else "warn", f"subtitles hear: “{said[:60]}”")
        except Exception as e:                              # noqa: BLE001
            rep.add("whisper", "err", f"subtitles failed: {str(e)[:200]}")

    # YouTube from this address
    wagami = bool((os.environ.get("WAGAMI_API_KEY") or "").strip())
    try:
        with tempfile.TemporaryDirectory(prefix="frontier-doctor-yt-") as t:
            yt = youtube_probe(Path(t), download=not quick)
        if yt["blocked"]:
            rep.add("youtube", "warn" if wagami else "err",
                    "YouTube refuses this server's address (\"Sign in to confirm you're not a bot\") — "
                    + ("footage comes through Wagami (your key is set), so videos still get it."
                       if wagami else "add your Wagami key in Models & Keys (footage without YouTube downloads), or a "
                                      "proxy: README-LINUX.md → YouTube on a server."), blocked=True)
        elif yt["error"]:
            rep.add("youtube", "warn", f"yt-dlp: {yt['error']}", blocked=False)
        else:
            h = yt["max_height"]
            got = {True: ", a 3-second clip downloaded", False: ", but the download failed", None: ""}[yt["downloaded"]]
            rep.add("youtube", "ok" if h >= 720 and yt["downloaded"] is not False else "warn",
                    f"YouTube answers this server: formats up to {h}p{got}"
                    + ("" if h >= 720 else " — only low resolutions: is Deno installed?"), blocked=False, max_height=h)
    except Exception as e:                                  # noqa: BLE001
        rep.add("youtube", "warn", f"could not test: {str(e)[:200]}")
    if wagami:
        rep.add("footage", "ok", "Wagami key set: footage is fetched for this server, YouTube blocks do not matter")

    # Claude: which login, one tiny request through it, and until when the token lasts — one line
    try:
        import claudetoken
        note = claudetoken.note()
        a = claudetoken.auth_status() if claudetoken.claude_exe() else {"error": "Claude Code is not installed"}
        method = a.get("authMethod") or ""
        has_key = any((os.environ.get(k) or "").strip() for k in ("ANTHROPIC_API_KEY", "OPENLUX_API_KEY", "KIE_API_KEY"))
        if a.get("error") or method in ("", "none"):
            rep.add("claude", "warn" if has_key else "err",
                    ("Claude Code is not signed in; Frontier writes through your API key instead."
                     if has_key else "not connected: no Claude Code login and no API key — sudo frontier claude-token"),
                    auth=method or a.get("error", ""))
        else:
            ok, why = claudetoken.test()
            if ok:
                level = note["level"] if note else "ok"
                text = f"Claude Code ({method}) answers" + (f". {note['text']}" if note else "")
            else:
                level = "err"
                text = f"Claude Code ({method}) did not answer: {why}"
                if method == "oauth_token":
                    text += (" — the saved token is not accepted: make a new one with  claude setup-token  on your "
                             "computer, then  sudo frontier claude-token")
                elif method == "claude.ai":
                    text += " — sign in again:  sudo frontier claude-login  (or use a token: sudo frontier claude-token)"
            rep.add("claude", level, text, auth=method, expires=(note or {}).get("expires", ""))
    except Exception as e:                                  # noqa: BLE001
        rep.add("claude", "warn", f"could not check: {str(e)[:200]}")

    # the server's services
    if is_linux and Path("/run/systemd/system").is_dir() and shutil.which("systemctl"):
        for unit in ("frontier.service", "frontier-cleanup.timer", "frontier-diskwatch.timer"):
            st = _run(["systemctl", "is-active", unit]).stdout.strip()
            if st or unit == "frontier.service":
                rep.add("service", "ok" if st == "active" else "warn", f"{unit}: {st or 'not installed'}")
        try:
            ss = _run(["ss", "-ltnH"]).stdout
            port = os.environ.get("FRONTIER_PORT") or "7860"
            wide = [ln for ln in ss.splitlines() if re.search(rf"(0\.0\.0\.0|\[::\]|\*):{port}\b", ln)]
            rep.add("page", "err" if wide else "ok",
                    f"port {port} is open to the internet — Frontier's page must listen on 127.0.0.1 only" if wide
                    else f"the page listens on 127.0.0.1:{port} only (open it through the SSH tunnel)")
        except (OSError, subprocess.SubprocessError):
            pass

    lanes = [x for x in (lanes_ram, lanes_cpu) if x is not None]
    return {"lanes": min(lanes) if lanes else None, "worst": rep.worst()}


def calibrate() -> None:
    """Print this machine's raw numbers — run on the reference Mac to fill REF."""
    print(json.dumps({"x264_multi_fps": round(x264_fps(0, 240, tries=3), 1),
                      "x264_single_fps": round(x264_fps(1, 60, tries=2), 1),
                      "chromium_fps": round(max(chromium_render(Path(tempfile.mkdtemp()))["fps"] for _ in range(2)), 2),
                      "machine": cpu_model(), "cores": usable_cpus()}, indent=1))


def main(argv: list) -> int:
    _env_from_dotenv()
    if "--calibrate" in argv:
        calibrate()
        return 0
    as_json = "--json" in argv
    rep = Report(as_json)
    if not as_json:
        print(f"\n  Frontier doctor — {'quick' if '--quick' in argv else 'full'} check\n", flush=True)
    res = run_checks("--quick" in argv, rep, force_bench="--force-bench" in argv)
    lanes, worst = res["lanes"], res["worst"]
    if worst == "err":
        verdict = "NOT READY — fix the " + ("checks marked err" if as_json else "XX lines above") + " first."
    elif lanes == 0:
        verdict = "This machine is below the floor for one video at a time (it works, slowly)."
    elif lanes:
        verdict = f"Ready: {lanes} video{'s' if lanes > 1 else ''} at a time." + \
                  (" Lines marked !! are worth a look." if worst == "warn" else "")
    else:
        verdict = "Ready." + (" Lines marked !! are worth a look." if worst == "warn" else "")
    if as_json:
        print(json.dumps({"verdict": verdict, "lanes": lanes, "checks": rep.rows}, indent=1, ensure_ascii=False))
    else:
        print(f"\n  {verdict}\n")
    return 1 if worst == "err" else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
