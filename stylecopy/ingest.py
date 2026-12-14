"""Style copier, step 1 — get the reference onto disk.

ingest(job) fills <job>/ref/:
  ref.mp4     the reference: h264, short side <= 1080, at most 2 h (a longer file is cut at 2 h)
  info.json   {kind, url, id, title, channel, duration, fps, size [w, h], windows [[a, b]], has_audio, ...}
  audio.wav   mono 22.05 kHz 16-bit (absent when the video has no sound: info.has_audio = false)
  thumb.jpg   a picture for the UI tile
for four kinds of source — detect(url) tells them apart, and the API uses it too:
  youtube   a YouTube video link (watch, youtu.be, shorts, live, embed)
  channel   a YouTube channel (/@name, /channel/UC.., /c/.., /user/..): its recent long-form uploads are listed, the
            best outlier (views / the channel's median, >= 3 min, no shorts or lives) becomes the reference and the
            next best is recorded as the secondary (pick() alone does the listing, without a download)
  x         an x.com / twitter.com post with a video (yt-dlp)
  tiktok    a tiktok.com/@user/video/ID post (or a vm./vt.tiktok.com short link): plain yt-dlp from this machine (no
            YouTube cookies, no proxy), the best format without TikTok's watermark (added 10-13)
  upload    a file the user uploaded, already at <job>/ref/upload.<ext>
YouTube refusing this machine ("Sign in to confirm you're not a bot", 403) -> remote mode: a Gemini model watches the
link window by window (remote_spans: sized by the depth; retried in 3 rounds, provider x model fallback; a Resume only
watches the missing windows) -> ref/remote_watch.json + .md and YouTube's own thumbnail frames, job.update(remote=True,
remote_coverage={...}). When that fails too: one plain sentence with the fixes + job.json "fix": {"action": "upload"}.
A failed or refused download leaves nothing behind (sweep()); thumbnails come only from THUMB_HOSTS over https.

Long videos keep the whole file; info.json "windows" are what measure and the analysts study: the whole video up to
20 min, else the first 6 min + four 2-min windows spread over the rest (windows()).

run.py calls ingest(job) inside `with job.step("ingest")`; progress is the step's own 0..1 through job.progress()
(run.py maps it onto the step's share of the overall bar). Stop: job.json "stop" -> Stopped, the child is killed.

    python -m stylecopy.ingest detect URL
    python -m stylecopy.ingest pick CHANNEL_URL       list the uploads and choose (no download)
    python -m stylecopy.ingest run JOB                 JOB = a job id or its folder
"""
from __future__ import annotations

import collections
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

from stylecopy.job import Job, Stopped, disk_free_gb, write_json  # noqa: E402

KINDS = ("youtube", "channel", "x", "upload", "tiktok")
MAX_S = 7200.0            # the longest reference kept (a longer file is cut here)
WHOLE_S = 1200.0          # up to this long, the whole video is the analysis window
HEAD_S = 360.0            # longer: the first 6 min ...
WIN_S = 120.0             # ... + N_WIN windows of 2 min spread over the rest
N_WIN = 4
MIN_LONG_S = 180          # a channel's reference is long-form: >= 3 min
RECENT_N = 30             # a channel's last N long-form uploads are its "recent" ones
KEEP_FREE_GB = 3.0        # what a download must leave free (the job itself refuses to start under 6 GB)
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mpg", ".mpeg", ".ts", ".mts", ".m2ts", ".wmv",
             ".flv", ".3gp", ".ogv")
REFUSED = re.compile(r"not a bot|sign in to confirm|confirm you.{0,3}re not|HTTP Error 403|\b403\b.*forbidden|"
                     r"po.?token|rate.?limit", re.I)
UNAVAILABLE = re.compile(r"video unavailable|content isn.t available|is not available|private video|been removed", re.I)
NOT_LONGFORM = re.compile(r"#shorts?\b|\blive ?stream|\bstreaming\b|\blive\b.*\b(now|24/7)\b|\bpremiere\b", re.I)

_YT_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"}
_X_HOSTS = {"x.com", "twitter.com", "mobile.twitter.com", "mobile.x.com", "fxtwitter.com", "vxtwitter.com",
            "fixupx.com", "fixvx.com"}
_TT_HOSTS = {"tiktok.com", "m.tiktok.com"}
_TT_SHORT = {"vm.tiktok.com", "vt.tiktok.com"}
_YT_ID = r"[A-Za-z0-9_-]{11}"


class IngestError(RuntimeError):
    """A plain-English reason the reference could not be fetched (shown in the UI as is)."""


def load_env() -> None:
    """Frontier's .env (cookies, proxy, Gemini keys) for a job that runs as its own process. Never prints a value.
    10-16 (Mac mini: "add a Gemini key" with Gemini and OpenLux saved): the job inherits the server's environment, where
    a key saved in Models & Keys after the start is missing or EMPTY (an empty .env line at start), and load_dotenv
    never overrides a variable that exists — so every empty or missing one is filled from .env read now."""
    try:
        from dotenv import load_dotenv
        load_dotenv(FRONTIER / ".env", override=False)
    except Exception:                                           # noqa: BLE001
        pass
    try:
        import features
        fresh = features._env()                                 # the environment overlaid with .env read now
    except Exception:                                           # noqa: BLE001
        return
    for k, v in fresh.items():
        if v and not (os.environ.get(k) or "").strip():
            os.environ[k] = v


# ── what kind of link is it (pure: no network) ───────────────────────────────────────────────────────────────────
def _split(url: str):
    s = (url or "").strip()
    if not s or len(s) > 2000 or any(c.isspace() for c in s):
        return None
    if not re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I):
        s = "https://" + s
    try:
        u = urllib.parse.urlsplit(s)
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    if u.scheme.lower() not in ("http", "https") or not host:
        return None
    if host.startswith("www."):
        host = host[4:]
    return host, u.path or "/", urllib.parse.parse_qs(u.query)


def detect(url: str):
    """'youtube' | 'channel' | 'x' | None for whatever the user pasted. Pure (no network): the API calls it on every
    keystroke. A bare @handle or UC.. channel id counts as a channel; playlists and other sites are None."""
    s = (url or "").strip()
    if re.fullmatch(r"@[\w.\-]{3,100}", s) or re.fullmatch(r"UC[A-Za-z0-9_-]{22}", s):
        return "channel"
    p = _split(s)
    if not p:
        return None
    host, path, q = p
    if host == "youtu.be":
        return "youtube" if re.fullmatch(rf"/{_YT_ID}/?", path) else None
    if host in _YT_HOSTS:
        if path.rstrip("/") == "/watch":
            return "youtube" if re.fullmatch(_YT_ID, (q.get("v") or [""])[0]) else None
        if re.fullmatch(rf"/(?:shorts|live|embed|v|e)/{_YT_ID}/?", path):
            return "youtube"
        if re.fullmatch(r"/@[\w.\-%]{3,120}(?:/[\w/-]*)?", path):
            return "channel"
        if re.fullmatch(r"/channel/UC[A-Za-z0-9_-]{22}(?:/[\w/-]*)?", path):
            return "channel"
        if re.fullmatch(r"/(?:c|user)/[\w.\-%]{1,120}(?:/[\w/-]*)?", path):
            return "channel"
        return None
    if host in _X_HOSTS:
        if re.fullmatch(r"/(?:[A-Za-z0-9_]{1,15}|i(?:/web)?)/status(?:es)?/\d{5,25}(?:/(?:video|photo)/\d{1,2})?/?",
                        path):
            return "x"
    if host in _TT_HOSTS and re.fullmatch(r"/@[\w.\-]{1,64}/video/\d{8,25}/?", path):
        return "tiktok"
    if host in _TT_SHORT and re.fullmatch(r"/[A-Za-z0-9]{5,16}/?", path):
        return "tiktok"
    return None


def youtube_id(url: str) -> str:
    m = re.search(rf"(?:[?&]v=|youtu\.be/|/(?:shorts|live|embed|v|e)/)({_YT_ID})(?![A-Za-z0-9_-])", url or "")
    return m.group(1) if m else ""


def canonical(url: str, kind: str = "") -> str:
    """The link in one standard form (what info.json and the style card record)."""
    kind = kind or detect(url) or ""
    s = (url or "").strip()
    if kind == "youtube":
        return f"https://www.youtube.com/watch?v={youtube_id(s)}"
    if kind == "x":
        host, path, _ = _split(s)
        m = re.match(r"/(?:([A-Za-z0-9_]{1,15})|i/web)/status(?:es)?/(\d+)", path)
        return f"https://x.com/{m.group(1) or 'i'}/status/{m.group(2)}" if m else s
    if kind == "tiktok":
        host, path, _ = _split(s)
        m = re.match(r"/(@[\w.\-]{1,64})/video/(\d{8,25})", path)
        return f"https://www.tiktok.com/{m.group(1)}/video/{m.group(2)}" if m else f"https://{host}{path}"
    if kind == "channel":
        if re.fullmatch(r"@[\w.\-]{3,100}", s):
            return f"https://www.youtube.com/{s}"
        if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", s):
            return f"https://www.youtube.com/channel/{s}"
        host, path, _ = _split(s)
        m = re.match(r"/(@[\w.\-%]+|channel/UC[A-Za-z0-9_-]{22}|(?:c|user)/[\w.\-%]+)", path)
        return f"https://www.youtube.com/{m.group(1)}" if m else s
    return s


def windows(duration: float) -> list:
    """The analysis windows [[a, b], ...] in seconds: the whole video up to 20 min, else the first 6 min + four 2-min
    windows spread evenly over the rest (whole seconds, so they sit on the 2 fps and 5 fps frame grids)."""
    d = min(float(duration or 0), MAX_S)
    if d <= 0:
        return []
    if d <= WHOLE_S:
        return [[0.0, round(d, 2)]]
    out = [[0.0, HEAD_S]]
    rest = d - HEAD_S
    for i in range(N_WIN):
        c = HEAD_S + rest * (i + 0.5) / N_WIN
        a = float(int(max(HEAD_S, min(d - WIN_S, c - WIN_S / 2))))
        out.append([a, round(min(d, a + WIN_S), 2)])
    return out


# ── small tools ──────────────────────────────────────────────────────────────────────────────────────────────────
def report(job: Job, frac: float, line: str = None) -> None:
    """The step's OWN progress 0..1 (run.py binds job.progress onto the step's share of the overall bar) + the stop
    check."""
    job.progress(max(0.0, min(1.0, float(frac))), line)


def _nice() -> dict:
    return {"preexec_fn": lambda: os.nice(10)} if os.name != "nt" else {}


def run_proc(cmd: list, job: Job = None, timeout: float = 1800, on_line=None) -> tuple:
    """(returncode, last ~80 output lines) of a long command at nice 10; killed when the job is stopped (raises
    Stopped) or when it runs past `timeout` seconds (raises IngestError). stdout and stderr are merged."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                         encoding="utf-8", errors="replace", **_nice())
    tail, why, t0 = collections.deque(maxlen=80), {}, time.time()

    def watch():
        while p.poll() is None:
            if time.time() - t0 > timeout:
                why["x"] = "timeout"
                p.kill()
                return
            if job is not None:
                try:
                    job.check_stop()
                except Stopped:
                    why["x"] = "stopped"
                    p.kill()
                    return
            time.sleep(1.0)
    th = threading.Thread(target=watch, daemon=True)
    th.start()
    for line in p.stdout:
        line = line.rstrip()
        if line:
            tail.append(line)
            if on_line:
                on_line(line)
    p.wait()
    th.join(timeout=3)
    if why.get("x") == "stopped":
        raise Stopped()
    if why.get("x") == "timeout":
        raise IngestError(f"{Path(cmd[0]).name} ran longer than {int(timeout // 60)} min and was stopped")
    return p.returncode, "\n".join(tail)


def probe(path: Path) -> dict:
    """{codec, width, height, fps, duration, has_audio, pix_fmt, size_mb} of a video file ({} when unreadable)."""
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,pix_fmt:"
                            "format=duration,size", "-of", "json", str(path)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        j = json.loads(p.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}
    v = next((s for s in j.get("streams") or [] if s.get("codec_type") == "video"), None)
    if not v:
        return {}

    def rate(x):
        try:
            a, b = str(x or "0/1").split("/")
            return float(a) / float(b) if float(b) else 0.0
        except ValueError:
            return 0.0
    fps = rate(v.get("avg_frame_rate")) or rate(v.get("r_frame_rate"))
    fmt = j.get("format") or {}
    return {"codec": v.get("codec_name") or "", "width": int(v.get("width") or 0), "height": int(v.get("height") or 0),
            "fps": round(fps, 3), "pix_fmt": v.get("pix_fmt") or "",
            "duration": round(float(fmt.get("duration") or 0), 3),
            "has_audio": any(s.get("codec_type") == "audio" for s in j.get("streams") or []),
            "size_mb": round(int(fmt.get("size") or 0) / 1e6, 1)}


def _ffmpeg(args: list, job: Job = None, timeout: float = 3600) -> tuple:
    return run_proc(["ffmpeg", "-hide_banner", "-v", "error", "-y"] + args, job, timeout)


def _target_size(w: int, h: int) -> tuple:
    """Short side at most 1080, both even."""
    s = min(1.0, 1080.0 / max(1, min(w, h)))
    return max(2, int(w * s) // 2 * 2), max(2, int(h * s) // 2 * 2)


def normalize(src: Path, dst: Path, job: Job = None, on_pct=None) -> dict:
    """_normalize() that never leaves its half-written <dst>.part.mp4 behind (a stop, a timeout or a failed encode
    used to keep up to GBs of it inside the job)."""
    try:
        return _normalize(src, dst, job, on_pct)
    except BaseException:
        dst.with_name(dst.stem + ".part.mp4").unlink(missing_ok=True)
        raise


def _normalize(src: Path, dst: Path, job: Job = None, on_pct=None) -> dict:
    """src -> dst as an h264 mp4 (short side <= 1080, <= MAX_S, yuv420p, faststart). A file that already fits is
    moved (same .mp4) or remuxed; anything else is re-encoded (VideoToolbox on a Mac, else libx264). src is removed
    once dst checks out. Returns probe(dst)."""
    pr = probe(src)
    if not pr or pr["duration"] <= 0.2:
        raise IngestError("That file isn't a video Frontier can read (no picture or zero length).")
    long_ = pr["duration"] > MAX_S + 1
    trim = ["-t", str(int(MAX_S))] if long_ else []
    fits = (pr["codec"] == "h264" and min(pr["width"], pr["height"]) <= 1080
            and pr["pix_fmt"] in ("yuv420p", "yuvj420p") and not long_)
    tmp = dst.with_name(dst.stem + ".part.mp4")
    if fits and src.suffix.lower() == ".mp4":
        os.replace(src, dst)
        return probe(dst)
    if fits:
        rc, out = _ffmpeg(["-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-movflags", "+faststart",
                           str(tmp)], job, 1800)
    else:
        w, h = _target_size(pr["width"], pr["height"])
        br = "6M" if h * w >= 1500 * 800 else "3500k"
        vf = f"scale={w}:{h}:flags=bicubic,format=yuv420p"
        base = ["-i", str(src)] + trim + ["-map", "0:v:0", "-map", "0:a:0?", "-vf", vf]
        tail = ["-c:a", "aac", "-b:a", "160k", "-ac", "2", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats",
                str(tmp)]
        total = min(pr["duration"], MAX_S)

        def pct(line):
            m = re.match(r"out_time_us=(\d+)", line)
            if m and on_pct and total > 0:
                on_pct(min(1.0, int(m.group(1)) / 1e6 / total))
        rc, out = 1, ""
        encoders = (["-c:v", "h264_videotoolbox", "-b:v", br, "-profile:v", "high"],) if sys.platform == "darwin" else ()
        for enc in encoders + (["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"],):
            rc, out = run_proc(["ffmpeg", "-hide_banner", "-v", "error", "-y"] + base + enc + tail, job, 3600, pct)
            if rc == 0 and probe(tmp).get("duration", 0) > 0:
                break
    got = probe(tmp) if rc == 0 else {}
    if not got or abs(got["duration"] - min(pr["duration"], MAX_S)) > max(2.0, pr["duration"] * 0.01):
        tmp.unlink(missing_ok=True)
        raise IngestError(f"Could not convert the video ({(out or 'ffmpeg failed').splitlines()[-1][:160]})")
    os.replace(tmp, dst)
    if src.exists() and src.resolve() != dst.resolve():
        src.unlink()
    return probe(dst)


def extract_audio(video: Path, wav: Path, job: Job = None) -> bool:
    """Mono 22.05 kHz 16-bit WAV of the reference's sound (False: the video has none)."""
    rc, _ = _ffmpeg(["-i", str(video), "-vn", "-map", "0:a:0?", "-ac", "1", "-ar", "22050", "-c:a", "pcm_s16le",
                     str(wav)], job, 900)
    ok = rc == 0 and wav.exists() and wav.stat().st_size > 4410
    if not ok:
        wav.unlink(missing_ok=True)
    return ok


def _thumb_from_video(video: Path, out: Path, t: float) -> bool:
    rc, _ = _ffmpeg(["-ss", f"{max(0.0, t):.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=640:-2",
                     "-q:v", "3", str(out)], None, 60)
    return rc == 0 and out.exists()


THUMB_HOSTS = ("pbs.twimg.com", "video.twimg.com", "i.ytimg.com")    # the only hosts a thumbnail is fetched from


def _thumb_ok(url: str) -> bool:
    """https + one of THUMB_HOSTS + the default port, nothing else (the URL comes from yt-dlp's metadata, which can
    point at a third-party card: no file://, ftp://, internal hosts or user:pass@)."""
    try:
        u = urllib.parse.urlsplit(str(url or ""))
        return (u.scheme == "https" and (u.hostname or "").lower() in THUMB_HOSTS and u.port in (None, 443)
                and not u.username and not u.password)
    except ValueError:
        return False


class _ThumbRedirect(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to another allowed thumbnail address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _thumb_ok(newurl):
            raise urllib.error.HTTPError(newurl, code, "redirect off the thumbnail hosts", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _thumb_opener():
    """An opener with https only (no file:, ftp:, data: or plain http handlers) and the checked redirects."""
    op = urllib.request.OpenerDirector()
    for h in (urllib.request.HTTPSHandler(), _ThumbRedirect(), urllib.request.HTTPErrorProcessor(),
              urllib.request.UnknownHandler()):
        op.add_handler(h)
    return op


def _fetch(url: str, dest: Path, min_bytes: int = 3000) -> bool:
    """A thumbnail picture (JPEG / PNG / WebP) from an allowed host -> dest. False for anything else."""
    if not _thumb_ok(url):
        return False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with _thumb_opener().open(req, timeout=20) as r:
            if not _thumb_ok(r.geturl()):
                return False
            data = r.read(8_000_001)
        if min_bytes <= len(data) <= 8_000_000 and (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"
                                                     or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")):
            dest.write_bytes(data)
            return True
    except Exception:                                           # noqa: BLE001
        pass
    return False


# ── yt-dlp ───────────────────────────────────────────────────────────────────────────────────────────────────────
def ytdlp(kind: str = "") -> list:
    """youtube.ytdlp(): cookies, proxy, JS runtime, sleep — as the rest of Frontier asks YouTube. A TikTok gets plain
    yt-dlp: YouTube's cookies file would be sent (and rewritten by yt-dlp) and the YouTube proxy fallback billed."""
    if kind == "tiktok":
        b = shutil.which("yt-dlp")
        if b:
            return [b]
    try:
        import youtube
        cmd = youtube.ytdlp()
    except Exception:                                           # noqa: BLE001
        b = shutil.which("yt-dlp")
        cmd = [b] if b else []
    if not cmd:
        raise IngestError("yt-dlp is not installed — Frontier reads YouTube and X with it (pip install yt-dlp).")
    return cmd


def _why(err: str) -> str:
    lines = [ln for ln in (err or "").splitlines() if ln.strip()]
    line = next((ln for ln in reversed(lines) if "ERROR" in ln), lines[-1] if lines else "no answer")
    return re.sub(r"^.*?ERROR:\s*(\[[^\]]+\]\s*)?([\w-]+:\s*)?", "", line).strip()[:220]


def _fmt(h: int, kind: str = "youtube") -> str:
    if kind == "x":
        return f"b[height<={h}][vcodec^=avc1]/bv*[height<={h}]+ba/b[height<={h}]/b"
    if kind == "tiktok":                         # "download" = TikTok's watermarked file: never the first choice
        # no height cap: a 9:16 post's 720p is 720x1280, and height<=1080 dropped it for the 576x1024 (10-13);
        # normalize() keeps the short side <= 1080 anyway
        nw = "[format_id!=download][format_note!*=?watermark]"
        return f"b{nw}/b"
    return (f"bv*[height<={h}][vcodec^=avc1]+ba[ext=m4a]/bv*[height<={h}][vcodec^=avc1]+ba/"
            f"bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b")


def info_json(url: str, fmt: str = "", playlist: bool = False, timeout: int = 150, kind: str = "") -> dict:
    """yt-dlp -J (metadata only). Raises IngestError with the reason; .refused = YouTube's bot check."""
    cmd = ytdlp(kind) + ["-J", "--no-warnings", "--socket-timeout", "30"] + ([] if playlist else ["--no-playlist"]) + \
        (["-f", fmt] if fmt else []) + [url]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise IngestError("The site did not answer in time — try again in a minute.")
    try:
        d = json.loads(p.stdout or "")
        if isinstance(d, dict) and d:
            return d
    except ValueError:
        pass
    e = IngestError(_why(p.stderr) or "no answer")
    e.refused = bool(REFUSED.search(p.stderr or ""))
    raise e


def _est_bytes(d: dict) -> float:
    dur = min(float(d.get("duration") or 0), MAX_S)
    fs = d.get("requested_formats") or [d]
    tot = 0.0
    for f in fs:
        n = f.get("filesize") or f.get("filesize_approx")
        if not n and f.get("tbr") and dur:
            n = float(f["tbr"]) * 1000 / 8 * dur
        tot += float(n or 0)
    if not tot:
        tot = dur * 6e6 / 8 if dur else 1.5e9
    if float(d.get("duration") or 0) > MAX_S:
        tot *= MAX_S / float(d["duration"])
    return tot


def _choose_height(url: str, kind: str) -> tuple:
    """(format string, info, estimated bytes): 1080p, else 720p / 480p when the disk can't take the bigger file."""
    last = None
    for h in (1080, 720, 480):
        fmt = _fmt(h, kind)
        d = info_json(url, fmt, playlist=(kind == "x"), kind=kind)
        if d.get("_type") == "playlist" and d.get("entries"):
            vids = [e for e in d["entries"] if isinstance(e, dict) and (e.get("duration") or e.get("formats"))]
            if not vids:
                raise IngestError("That post has no video.")
            best = max(vids, key=lambda e: float(e.get("duration") or 0))
            best["_index"] = d["entries"].index(best) + 1
            d = best
        est = _est_bytes(d)
        need = est * (2.1 if not str((d.get("requested_formats") or [d])[0].get("vcodec") or "").startswith("avc1")
                      else 1.15) / 1e9
        last = (fmt, d, est, need)
        if disk_free_gb(FRONTIER) - need >= KEEP_FREE_GB:
            return fmt, d, est
    raise IngestError(f"Not enough free disk for this video: it needs about {last[3]:.1f} GB and Frontier keeps "
                      f"{KEEP_FREE_GB:.0f} GB free (free now: {disk_free_gb(FRONTIER):.1f} GB). Free some space and "
                      f"press Resume.")


def download(job: Job, url: str, kind: str) -> dict:
    """yt-dlp the video into ref/ -> normalize() -> ref/ref.mp4. Returns {"meta": yt-dlp info, "probe": ...}."""
    ref = job.ref
    fmt, d, est = _choose_height(url, kind)
    dur = float(d.get("duration") or 0)
    report(job, 0.05, f"Downloading “{str(d.get('title') or 'the video')[:70]}” "
                      f"({_mmss(dur) if dur else 'length unknown'}, ~{est / 1e6:.0f} MB)")
    for old in ref.glob("dl.*"):
        if old.suffix not in (".part", ".ytdl") and not old.name.endswith(".part"):
            old.unlink(missing_ok=True)
    cmd = ytdlp(kind) + ["--newline", "--no-warnings", "--socket-timeout", "30", "-N", "4", "-f", fmt,
                     "--merge-output-format", "mp4", "-o", str(ref / "dl.%(ext)s")]
    if kind == "x":
        cmd += ["--playlist-items", str(d.get("_index") or 1)]
    else:
        cmd += ["--no-playlist"]
    if dur > MAX_S:
        cmd += ["--download-sections", f"*0-{int(MAX_S)}"]
    last = [0.0]

    def on_line(line):
        m = re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", line)
        if m and float(m.group(1)) - last[0] >= 4:
            last[0] = float(m.group(1))
            report(job, 0.05 + 0.6 * last[0] / 100.0)
    try:
        rc, out = run_proc(cmd + [d.get("webpage_url") or url], job, 3600, on_line)
        files = sorted((f for f in ref.glob("dl.*") if f.suffix.lower() in VIDEO_EXT and f.stat().st_size > 50_000),
                       key=lambda f: -f.stat().st_size)
        if rc != 0 or not files:
            e = IngestError(f"The download failed: {_why(out)}")
            e.refused = bool(REFUSED.search(out or ""))
            raise e
        report(job, 0.68, "Preparing the video (h264, up to 1080p)")
        pr = normalize(files[0], job.ref_video(), job, lambda f: report(job, 0.68 + 0.22 * f))
    except Stopped:
        sweep(job, keep_resumable=True)          # Resume continues yt-dlp's .part files
        raise
    except BaseException:
        sweep(job)                               # refused / failed mid-download: nothing of it is worth keeping
        raise
    for f in ref.glob("dl.*"):
        f.unlink(missing_ok=True)
    return {"meta": d, "probe": pr}


_PARTIALS = ("dl.*", "sec.*", "*.part.mp4")     # yt-dlp writes only dl.* / sec.* here; normalize() <stem>.part.mp4


def sweep(job: Job, keep_resumable: bool = False) -> float:
    """Delete what an interrupted download or encode left in ref/ (yt-dlp's dl.* / sec.* files and fragments,
    normalize()'s *.part.mp4). keep_resumable: keep yt-dlp's dl.*.part / .ytdl / fragments so a Resume continues the
    download. Never touches ref.mp4, upload.*, secondary.mp4, audio.wav, the thumbnails or the json. Returns MB freed."""
    freed = 0
    ref = job.dir / "ref"
    if not ref.is_dir():
        return 0.0
    seen = set()
    for pat in _PARTIALS:
        for f in ref.glob(pat):
            if f in seen or not f.is_file():
                continue
            seen.add(f)
            if keep_resumable and f.name.startswith("dl.") and re.search(r"\.(part|ytdl)$|\.part-Frag", f.name):
                continue
            try:
                freed += f.stat().st_size
                f.unlink()
            except OSError:
                pass
    return round(freed / 1e6, 1)


def _mmss(t: float) -> str:
    t = max(0, int(t))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


# ── a channel: list its uploads, choose the reference ────────────────────────────────────────────────────────────
def _median(vals: list) -> float:
    v = sorted(vals)
    if not v:
        return 0.0
    return float(v[len(v) // 2]) if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2.0


def _pick_elsewhere(url: str, work: Path, say, why) -> dict:
    """The channel's uploads in yt-dlp's flat-playlist shape from ytdata's sources (Algrow, NexLev's MCP, Wagami …)
    when YouTube refuses this computer (Robin 10-22: NexLev as the alternative to Algrow): newest first, each with
    its views and length."""
    try:
        import ytdata
        import tempfile
        y = ytdata.read_channel(url, work or Path(tempfile.gettempdir()) / "stylecopy_pick",
                                say=say or (lambda *_: None))
    except Exception as e:                                      # noqa: BLE001 - ytdata.DataError and the rest
        raise IngestError(f"{why} — and no other source could read the channel ({str(e)[:160]})") from None
    if say:
        say(f"Read the channel through {y.get('provider_label') or y.get('provider')} (YouTube refused this computer)")
    rank = {vid: i for i, vid in enumerate(y.get("newest") or [])}
    vids = sorted(y["videos"], key=lambda v: v.get("date") or "", reverse=True)
    vids.sort(key=lambda v: rank.get(v["id"], len(rank)))
    return {"channel": y.get("title") or "", "channel_id": y.get("uc") or "",
            "entries": [{"id": v["id"], "title": v["title"], "view_count": v["views"], "duration": v["duration"]}
                        for v in vids]}


def pick(url: str, n: int = RECENT_N, work: Path = None, say=None) -> dict:
    """List a channel's uploads (yt-dlp flat read of its /videos tab: no shorts, no lives tab) and choose the
    reference: among the last `n` long-form uploads (>= 3 min, <= 2 h, not a live/premiere), the best outlier by
    views / the channel's median, and the next best as the secondary. No download.
    {channel, channel_id, url, median_views, considered, primary {id, url, title, views, duration, ratio},
     secondary {...} | None, candidates [...top 6]}"""
    import channels
    try:
        list_url = channels.channel_url(url)
        raw = channels._yt_run(["--flat-playlist", "--dump-single-json", "--playlist-end", str(max(n * 2, 60)),
                                list_url], timeout=240)
        d = json.loads(raw)
    except channels.ChannelError as e:
        d = _pick_elsewhere(url, work, say, e)               # YouTube refused: Algrow / NexLev's MCP / Wagami
    except ValueError:
        raise IngestError("YouTube sent something that isn't a channel page — check the link.")
    rows = []
    for i, e in enumerate(d.get("entries") or []):
        if not isinstance(e, dict) or len(str(e.get("id") or "")) != 11:
            continue
        rows.append({"id": e["id"], "url": f"https://www.youtube.com/watch?v={e['id']}",
                     "title": str(e.get("title") or "")[:200], "order": i,
                     "views": int(e["view_count"]) if isinstance(e.get("view_count"), (int, float)) else None,
                     "duration": float(e["duration"]) if isinstance(e.get("duration"), (int, float)) else None,
                     "live": str(e.get("live_status") or "") in ("is_live", "was_live", "is_upcoming", "post_live")})
    longform = [r for r in rows if r["duration"] and MIN_LONG_S <= r["duration"] <= MAX_S and not r["live"]
                and not NOT_LONGFORM.search(r["title"])][:n]
    if not longform:
        raise IngestError(f"No long-form uploads (3 min or longer) on this channel among its last {len(rows)} videos.")
    if sum(1 for r in longform if r["views"]) < min(3, len(longform)):
        if say:
            say("Reading view counts video by video")
        import tempfile
        tmp = work or Path(tempfile.mkdtemp(prefix="stylecopy_pick_"))
        try:
            meta = channels.video_meta([r["id"] for r in longform[:20]], tmp, say or (lambda *_: None))
        except channels.ChannelError as e:
            raise IngestError(str(e))
        finally:
            if work is None:
                shutil.rmtree(tmp, ignore_errors=True)
        for r in longform:
            v = (meta.get(r["id"]) or {}).get("views")
            if isinstance(v, (int, float)):
                r["views"] = int(v)
    med = _median([r["views"] for r in longform if r["views"]])
    for r in longform:
        r["ratio"] = round((r["views"] or 0) / med, 2) if med else 0.0
    ranked = sorted(longform, key=lambda r: (-r["ratio"], -(r["views"] or 0), r["order"]))
    keep = ("id", "url", "title", "views", "duration", "ratio")
    cand = [{k: r[k] for k in keep} for r in ranked]
    return {"channel": str(d.get("channel") or d.get("uploader") or d.get("title") or "")[:120],
            "channel_id": str(d.get("channel_id") or d.get("id") or ""),
            "url": canonical(url, "channel"), "median_views": int(med), "considered": len(longform),
            "listed": len(rows), "primary": cand[0], "secondary": cand[1] if len(cand) > 1 else None,
            "candidates": cand[:6]}


# ── remote mode: YouTube refuses this machine ────────────────────────────────────────────────────────────────────
def _oembed(url: str) -> dict:
    try:
        q = urllib.parse.urlencode({"url": url, "format": "json"})
        req = urllib.request.Request(f"https://www.youtube.com/oembed?{q}", headers={"User-Agent": "Mozilla/5.0"})
        return json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
    except Exception:                                           # noqa: BLE001
        return {}


def search_meta(vid: str) -> dict:
    """Title, channel, length and views of a video from a YouTube search for its id — searches still answer when
    the watch page asks this machine to prove it is not a bot. {} when not found."""
    try:
        p = subprocess.run(ytdlp() + ["--flat-playlist", "-j", "--no-warnings", "--playlist-end", "5",
                                      f"ytsearch5:{vid}"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=90)
    except (subprocess.TimeoutExpired, OSError, IngestError):
        return {}
    for line in p.stdout.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("id") == vid:
            return {"title": str(d.get("title") or ""), "channel": str(d.get("channel") or d.get("uploader") or ""),
                    "duration": float(d.get("duration") or 0), "views": d.get("view_count"),
                    "channel_id": str(d.get("channel_id") or "")}
    return {}


WATCH_BUDGET_S = {"quick": 900, "standard": 1500, "deep": 2400}   # the whole remote watch, all rounds
WATCH_BACKOFF = (0, 30, 90)       # every unwatched window is tried in 3 rounds, after these pauses (the relay's
                                  # HTTP 400s came and went within minutes in the e2e runs)
WATCH_AT_ONCE = 2
MIN_COVER = {"quick": 0.0, "standard": 0.6, "deep": 0.6}   # share of the planned seconds that must be watched
_SECRET = re.compile(r"AIza[0-9A-Za-z_\-]{20,}|sk-[A-Za-z0-9_\-]{16,}|Bearer\s+\S+|key=[^&\s\"']+")


class WatchError(RuntimeError):
    """One window the video model could not watch: str() is a short plain reason, .raw the details for log.txt."""

    def __init__(self, short: str, raw: str = ""):
        super().__init__(short)
        self.raw = raw


def remote_spans(duration: float, depth: str) -> list:
    """The windows [[a, b], ...] a video model watches online. quick: the opening 3 min + two 1-min windows (at 40 %
    and 72 %) of a video over 7 min. standard: the whole video in 3-min pieces up to 12 min, else the opening + four
    90-s windows. deep: the whole video up to 20 min, else the opening + eight 90-s windows."""
    d = min(float(duration or 0), MAX_S)
    if d <= 0:
        return [[0.0, 180.0]]
    head = min(180.0, d)
    out = [[0.0, round(head, 1)]]
    if depth == "quick":
        if d > 420:
            for f in (0.40, 0.72):
                a = float(max(round(head), min(round(d * f), int(d) - 60)))
                out.append([a, a + 60.0])
        return out
    whole, n = (720.0, 4) if depth != "deep" else (1200.0, 8)
    if d <= whole:
        a = head
        while a < d - 5:
            out.append([round(a, 1), round(min(d, a + 180.0), 1)])
            a += 180.0
        return out
    for i in range(n):
        c = head + (d - head) * (i + 0.5) / n
        a = float(int(max(head, min(d - 90.0, c - 45.0))))
        out.append([a, a + 90.0])
    return out


def _watchers() -> list:
    """[(provider, label, base url, models)] the remote watch may use — the direct Gemini key, then the OpenLux relay.
    Keys are read at request time (never kept, never logged)."""
    import reflearn
    import youtube
    env = reflearn._env
    out = []
    if env("GEMINI_API_KEY") and env("REFLEARN_GEMINI_DIRECT", "1") != "0":
        out.append(("gemini", "Gemini", "https://generativelanguage.googleapis.com",
                    list(dict.fromkeys(list(reflearn.WATCH_MODELS) + [env("GEMINI_MODEL") or youtube.GEMINI_MODELS[0]]))))
    if env("OPENLUX_API_KEY"):
        out.append(("openlux-gemini", "OpenLux", (env("OPENLUX_BASE_URL") or "https://api.openlux.ai").rstrip("/"),
                    list(dict.fromkeys(list(reflearn.WATCH_MODELS) + [env("OPENLUX_MODEL") or youtube.OPENLUX_MODELS[0]]))))
    return out


def _headers(prov: str) -> dict:
    import reflearn
    if prov == "gemini":
        return {"x-goog-api-key": reflearn._env("GEMINI_API_KEY")}
    return {"Authorization": f"Bearer {reflearn._env('OPENLUX_API_KEY')}", "Content-Type": "application/json"}


def _api_msg(text: str) -> str:
    """The error message inside a provider's JSON reply, without request ids — short, for log.txt."""
    try:
        e = json.loads(text or "{}").get("error") or {}
        m = str(e.get("message") or e.get("status") or "") if isinstance(e, dict) else str(e)
    except (ValueError, AttributeError):
        m = str(text or "")
    m = re.sub(r"\s*\(request id:[^)]*\)", "", m)
    return _SECRET.sub("<hidden>", " ".join(m.split()))[:160]


def _watch_once(url: str, span: list, deadline: float, dead: dict, notes: list = None) -> tuple:
    """One try at one window: every live provider x model in turn -> (text, provider, model, log json). An HTTP 400
    (the relay's intermittent "invalid argument"), a 5xx, a timeout or a reply that is not the JSON shot log moves on
    to the next model; a used-up quota or a refused key retires the provider for this watch (dead[prov] = why), an
    unknown model retires the model. Raises WatchError when nothing answered. `notes` collects what failed before
    an answer (for log.txt)."""
    import reflearn
    import requests
    a, b = span
    prompt = reflearn.WATCH_PROMPT.replace("[A]", _mmss(a)).replace("[B]", _mmss(b))
    body = {"contents": [{"parts": [{"fileData": {"fileUri": url, "mimeType": "video/*"},
                                     "videoMetadata": {"startOffset": f"{int(a)}s", "endOffset": f"{int(-(-b // 1))}s"}},
                                    {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                                 "mediaResolution": "MEDIA_RESOLUTION_MEDIUM"}}
    short, raw = [], (notes if notes is not None else [])
    provs = _watchers()
    if not provs:
        dead["_nokey"] = "no key"
        raise WatchError("no Gemini or OpenLux key", "no GEMINI_API_KEY / OPENLUX_API_KEY in Models & Keys")
    for prov, label, base, models in provs:
        if prov in dead:
            short.append(f"{label}: {dead[prov]}")
            continue
        for model in models:
            if (prov, model) in dead:
                continue
            wait = min(300.0, deadline - time.time())
            if wait < 20:
                short.append("out of time")
                raise WatchError("; ".join(dict.fromkeys(short)), "; ".join(raw))
            try:
                r = requests.post(f"{base}/v1beta/models/{model}:generateContent", headers=_headers(prov), json=body,
                                  timeout=(15, wait))
            except requests.Timeout:
                short.append(f"{label}: no answer in time")
                raw.append(f"{prov} {model}: timeout")
                continue
            except requests.RequestException as e:
                short.append(f"{label}: could not be reached")
                raw.append(f"{prov} {model}: {type(e).__name__}")
                break
            msg, code = _api_msg(r.text), r.status_code
            if r.ok:
                try:
                    d = r.json()
                except ValueError:
                    d = {}
                parts = (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                j = reflearn._json_obj(text) if text else {}
                if j:
                    return text, prov, model, j
                short.append(f"{label}: an empty or unreadable reply")        # a relay answers 200 with an error body
                raw.append(f"{prov} {model}: 200 {'not JSON: ' + text[:80] if text else _api_msg(str(d)[:300])}")
                continue
            raw.append(f"{prov} {model}: HTTP {code} {msg}")
            if code == 404 or re.search(r"model", msg, re.I) and re.search(
                    r"not (found|exist|support|available)|no available|invalid model", msg, re.I):
                dead[(prov, model)] = "model not available"
                continue
            if code == 429 or re.search(r"quota|exhausted|insufficient|balance|billing", msg, re.I):
                dead[prov] = "its quota or balance is used up"
                short.append(f"{label}: {dead[prov]}")
                break
            if code in (401, 403):
                dead[prov] = "the key was refused"
                short.append(f"{label}: {dead[prov]}")
                break
            short.append(f"{label}: {'rejected the request' if code == 400 else 'server error'} (HTTP {code})")
    raise WatchError("; ".join(dict.fromkeys(short)) or "no video model answered", "; ".join(raw))


def _watch_many(job: Job, url: str, spans: list, deadline: float, dead: dict):
    """Yields (span, (text, prov, model, json) | WatchError, notes) as windows finish, WATCH_AT_ONCE at a time. The HTTP calls
    run in daemon threads; this (main) thread alone touches the job and checks Stop every second."""
    import queue
    todo, results = collections.deque(spans), queue.Queue()

    def worker():
        while True:
            try:
                sp = todo.popleft()
            except IndexError:
                return
            notes = []
            try:
                results.put((sp, _watch_once(url, sp, deadline, dead, notes), notes))
            except WatchError as e:
                results.put((sp, e, notes))
            except Exception as e:                              # noqa: BLE001 - a bug in one window is that window's
                results.put((sp, WatchError("an unexpected error", f"{type(e).__name__}: {str(e)[:200]}"), notes))
    for _ in range(min(WATCH_AT_ONCE, len(spans))):
        threading.Thread(target=worker, daemon=True).start()
    got = 0
    while got < len(spans):
        try:
            item = results.get(timeout=1.0)
        except queue.Empty:
            job.check_stop()
            if time.time() > deadline + 30:
                return                                          # the rest count as not watched
            continue
        got += 1
        yield item


def _logfile(job: Job, line: str) -> None:
    """Details for log.txt only (not the UI's lines): raw provider errors, keys masked."""
    try:
        with open(job.dir / "log.txt", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + _SECRET.sub("<hidden>", str(line))[:2000] + "\n")
    except OSError:
        pass


def _sleep(job: Job, secs: float) -> None:
    end = time.time() + secs
    while time.time() < end:
        job.check_stop()
        time.sleep(min(1.0, max(0.0, end - time.time())))


def refused_plain(err: str) -> str:
    """What YouTube said, in a few plain words (the raw yt-dlp text goes to log.txt)."""
    e = str(err or "")
    if re.search(r"not a bot|sign in to confirm|confirm you.{0,3}re not", e, re.I):
        return "YouTube asks this computer to prove it isn't a bot"
    if re.search(r"\b403\b", e):
        return "YouTube answered 403 Forbidden"
    if re.search(r"rate.?limit", e, re.I):
        return "YouTube is rate-limiting this computer"
    if UNAVAILABLE.search(e):
        return "YouTube won't show this public video to this computer"
    return "YouTube refused the download"


UPLOAD_FIX = {"action": "upload", "label": "Upload the video file instead",
              "why": "YouTube won't let this computer download the video"}


def _via_proxy(job: Job, url: str, kind: str, err) -> dict:
    """YouTube refused this machine: one more download through the residential proxy (YTDLP_PROXY_FALLBACK) — the
    route every Frontier on this machine then takes for a few hours (youtube._proxy_switch), as a render's cuts do.
    {} without a fallback proxy, when this try already went through one, or when the proxy fails too (then the online
    video model watches the link). 10-16: the copier went straight to the online model and never tried the proxy."""
    try:
        import youtube
        if not youtube._env("YTDLP_PROXY_FALLBACK") or youtube._env("YTDLP_PROXY") or youtube._proxy_on():
            return {}
        youtube._proxy_switch(f"style copy: {refused_plain(str(err))}")
    except Exception as e:                                      # noqa: BLE001 - no proxy route: the online model
        _logfile(job, f"proxy fallback unavailable: {type(e).__name__}: {str(e)[:160]}")
        return {}
    report(job, 0.05, f"{refused_plain(str(err))} — downloading through the residential proxy instead")
    try:
        return download(job, url, kind)
    except IngestError as e:
        _logfile(job, f"YouTube refused the proxy too: {str(e)[:300]}")
        return {}


def _refused_error(job: Job, watched_s: float = 0.0, planned_s: float = 0.0, nokey: bool = False) -> IngestError:
    """The one sentence the user sees (run.human() shows a finished sentence of <= 300 chars as it is): the fixes
    first, no provider JSON. job.json "fix" tells the UI to offer the upload."""
    job.update(fix=UPLOAD_FIX)
    if nokey:
        msg = ("YouTube won't let this computer download this video. Upload the video file instead (Copy a style → "
               "Upload), or add a Gemini key in Models & Keys so a video model can watch the link.")
    elif watched_s > 0:
        msg = (f"The online video model watched only {_mmss(watched_s)} of the {_mmss(planned_s)} it needs (YouTube "
               f"won't let this computer download the video). Press Resume in a few minutes to watch the rest — "
               f"what was watched is kept — or upload the video file instead (Copy a style → Upload).")
    else:
        msg = ("YouTube won't let this computer download this video, and the online video model couldn't watch it "
               "either. Upload the video file instead (Copy a style → Upload), or press Resume in a few minutes to "
               "try the link again.")
    return IngestError(msg)


def remote(job: Job, url: str, meta: dict, why: str) -> dict:
    """A Gemini model watches the link itself, window by window (remote_spans: sized by the job's depth), each logged
    shot by shot (reflearn.WATCH_PROMPT) -> ref/remote_watch.json (saved after every window, so a Resume only watches
    the missing ones) + .md; YouTube's thumbnail frames -> ref/ref_frames/. Unwatched windows get two more rounds
    (WATCH_BACKOFF). standard/deep need MIN_COVER of the planned seconds, else IngestError (what was watched is kept);
    the coverage is recorded in info.json and job.json "remote_coverage" and written at the top of the .md."""
    import reflearn
    sweep(job)                                                  # a download refused half-way left its files
    vid, depth = youtube_id(url), job.depth
    dur = float(meta.get("duration") or 0)
    plan = remote_spans(dur, depth)
    planned_s = sum(b - a for a, b in plan)
    report(job, 0.2, f"{why} — a video model watches the video online instead (lower fidelity)")
    if not _watchers():
        raise _refused_error(job, nokey=True)
    old = job.ref / "remote_watch.json"
    try:
        prev = json.loads(old.read_text(encoding="utf-8")) if old.exists() else []
    except (OSError, ValueError):
        prev = []
    logs = {tuple(lg["span_s"]): lg for lg in prev if isinstance(lg, dict) and lg.get("url") == url
            and lg.get("span_s") in plan}
    todo = [sp for sp in plan if tuple(sp) not in logs]
    if logs and todo:
        job.log(f"Keeping the {len(logs)} window(s) watched before; watching the other {len(todo)}")
    deadline, dead, errs = time.time() + WATCH_BUDGET_S.get(depth, 1500), {}, {}
    for rnd, pause in enumerate(WATCH_BACKOFF):
        if not todo or "_nokey" in dead or all(pv in dead for pv, *_ in _watchers()):
            break
        if pause:
            if time.time() + pause + 60 > deadline:
                break
            job.log(f"Trying the {len(todo)} unwatched window(s) again in {pause} s — the video service often "
                    f"answers on a later try")
            _sleep(job, pause)
        failed = list(todo)
        for sp, got, notes in _watch_many(job, url, todo, deadline, dead):
            a, b = sp
            if isinstance(got, WatchError):
                errs[tuple(sp)] = str(got)
                _logfile(job, f"remote watch {_mmss(a)}–{_mmss(b)} round {rnd + 1}: {got.raw or got}")
                job.log(f"Could not watch {_mmss(a)}–{_mmss(b)} yet ({str(got)[:110]})")
                continue
            text, prov, model, j = got
            if notes:
                _logfile(job, f"remote watch {_mmss(a)}–{_mmss(b)}: {prov} {model} answered after: {'; '.join(notes)}")
            failed.remove(sp)
            logs[tuple(sp)] = {"span": [_mmss(a), _mmss(b)], "span_s": [a, b], "provider": prov, "model": model,
                               "url": url, "log": j}
            write_json(old, sorted(logs.values(), key=lambda lg: lg["span_s"][0]))
            job.cost(usd=round((b - a) * 300 * 0.3e-6 + len(text) / 4 * 2.5e-6, 4))
            report(job, 0.2 + 0.6 * len(logs) / len(plan), f"Watched {_mmss(a)}–{_mmss(b)} online")
        todo = failed
    got_logs = sorted(logs.values(), key=lambda lg: lg["span_s"][0])
    watched_s = sum(lg["span_s"][1] - lg["span_s"][0] for lg in got_logs)
    share = watched_s / planned_s if planned_s else 0.0
    if not got_logs or share < MIN_COVER.get(depth, 0.6) - 1e-6:
        _logfile(job, "remote watch gave up: " + ("; ".join(dict.fromkeys(errs.values())) or "no window watched"))
        raise _refused_error(job, watched_s, planned_s, nokey="_nokey" in dead)
    missing = [sp for sp in plan if tuple(sp) not in logs]
    cov = {"video_s": round(dur, 1), "planned_s": round(planned_s, 1), "watched_s": round(watched_s, 1),
           "share": round(share, 3), "partial": bool(missing), "missing": missing, "depth": depth}
    note = (f"Coverage: watched {_mmss(watched_s)} of the planned {_mmss(planned_s)}"
            + (f" of a {_mmss(dur)} video" if dur else "") + f" ({round(share * 100)} %)."
            + (" Not watched: " + ", ".join(f"{_mmss(a)}–{_mmss(b)}" for a, b in missing)
               + ". Pacing and device rules come from the watched windows only." if missing else ""))
    if missing:
        job.log(note)
    md = [f"# Remote watch of {url}", "", f"{why}; a video model watched the link (no frames, no exact colours or "
          f"timings).", "", note, ""]
    for lg in got_logs:
        md += [f"## {lg['span'][0]}–{lg['span'][1]} ({lg['model']})", "", "```json",
               json.dumps(lg["log"], indent=1, ensure_ascii=False)[:30000], "```", ""]
    (job.ref / "remote_watch.md").write_text("\n".join(md), encoding="utf-8")
    thumbs = reflearn._thumbs(vid, job.ref) if re.fullmatch(_YT_ID, vid or "") else []
    if thumbs:
        shutil.copyfile(thumbs[0], job.ref / "thumb.jpg")
    job.update(remote=True, remote_coverage=cov)
    return {"thumbs": [str(Path(t).relative_to(job.dir)) for t in thumbs], "watched": [lg["span"] for lg in got_logs],
            "windows": [lg["span_s"] for lg in got_logs], "remote_planned": plan, "remote_coverage": cov}


# ── the step ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _read(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _video(job: Job, url: str, kind: str, info: dict) -> dict:
    """Download (YouTube / X) into ref/ref.mp4 and fill info from yt-dlp's metadata; YouTube refusing -> the residential
    proxy (_via_proxy), then remote()."""
    try:
        got = download(job, url, kind)
    except IngestError as e:
        if kind != "youtube":
            raise
        refused, oe = getattr(e, "refused", False), {}
        if not refused and UNAVAILABLE.search(str(e)):
            oe = _oembed(url)                   # a bot-flagged machine is often told "Video unavailable" too (10-13)
            if not oe.get("title"):
                _logfile(job, f"YouTube: {str(e)[:300]}")
                job.update(fix=UPLOAD_FIX)
                raise IngestError("YouTube says this video is unavailable (private, deleted or blocked here). Check "
                                  "the link, or upload the video file instead (Copy a style → Upload).")
            refused = True
        if not refused:
            raise
        got = _via_proxy(job, url, kind, e)
        if not got:
            oe = oe or _oembed(url)
            pk = (info.get("channel_pick") or {}).get("primary") or {}
            sm = search_meta(youtube_id(url)) if not pk.get("duration") else {}
            meta = {"duration": pk.get("duration") or sm.get("duration") or 0}
            raw = re.sub(r"\s+See\s+https?://.*$", "", str(e))[:300]
            _logfile(job, f"YouTube refused the download: {raw}")
            why = refused_plain(raw)
            info.update(remote=True, remote_reason=why, id=youtube_id(url),
                        title=pk.get("title") or sm.get("title") or oe.get("title") or "",
                        channel=sm.get("channel") or oe.get("author_name") or (info.get("channel_pick") or {}).get("channel")
                        or "", views=pk.get("views") or sm.get("views"),
                        duration=float(meta["duration"] or 0))
            info.update(remote(job, url, meta, why))
            return info
    m = got["meta"]
    info.update(id=str(m.get("id") or ""), title=str(m.get("title") or "")[:300],
                channel=str(m.get("channel") or m.get("uploader") or "")[:120],
                channel_id=str(m.get("channel_id") or m.get("uploader_id") or ""),
                channel_url=str(m.get("channel_url") or m.get("uploader_url") or ""),
                views=m.get("view_count"), upload_date=str(m.get("upload_date") or ""),
                description=str(m.get("description") or "")[:1500], language=m.get("language") or "",
                source_height=m.get("height"), thumbnail=str(m.get("thumbnail") or ""),
                source_duration=float(m.get("duration") or 0))
    if kind == "youtube" and re.fullmatch(_YT_ID, info["id"]):
        for n in ("maxresdefault", "sddefault", "hqdefault"):
            if _fetch(f"https://i.ytimg.com/vi/{info['id']}/{n}.jpg", job.ref / "thumb.jpg", 5000):
                break
    elif info["thumbnail"]:
        _fetch(info["thumbnail"], job.ref / "thumb.jpg", 3000)
    return info


def secondary(job: Job, sec: dict) -> dict:
    """Deep 1:1 only: the first 3 min of the channel's second-best outlier at <= 720p -> ref/secondary.mp4, so the
    analysts can cross-check that a rule holds across videos. Best effort: a failure is logged, never fatal."""
    out = job.ref / "secondary.mp4"
    if out.exists():
        return {**sec, "file": "ref/secondary.mp4"}
    if disk_free_gb(FRONTIER) < KEEP_FREE_GB + 1:
        job.log("Second reference skipped: not enough free disk")
        return sec
    report(job, 0.93, f"Second reference for cross-checks: “{sec['title'][:70]}” (first 3 min)")
    for f in job.ref.glob("sec.*"):
        f.unlink(missing_ok=True)
    try:
        rc, out_txt = run_proc(ytdlp() + ["--no-warnings", "--no-playlist", "-N", "4", "-f", _fmt(720),
                                          "--merge-output-format", "mp4", "--download-sections", "*0-180",
                                          "-o", str(job.ref / "sec.%(ext)s"), sec["url"]], job, 900)
        files = [f for f in job.ref.glob("sec.*") if f.suffix.lower() in VIDEO_EXT and f.stat().st_size > 50_000]
        if rc != 0 or not files:
            raise IngestError(_why(out_txt))
        normalize(files[0], out, job)
        return {**sec, "file": "ref/secondary.mp4"}
    except IngestError as e:
        job.log(f"Second reference not downloaded ({str(e)[:120]}) — the analysts use the first one only")
        return sec
    finally:
        for f in job.ref.glob("sec.*"):
            f.unlink(missing_ok=True)


def ingest(job: Job) -> dict:
    """Step 1 (see the module doc). Idempotent: a finished ingest (info.json with a duration) returns at once."""
    load_env()
    ref = job.ref
    done = _read(ref / "info.json")
    if done.get("duration") and (job.ref_video().exists() or done.get("remote")):
        sweep(job)
        return done
    if job.read().get("fix"):
        job.update(fix=None)                                    # the last run's "upload instead" no longer applies
    sweep(job, keep_resumable=True)                             # a crashed run's half encode; yt-dlp's .part stays
    src = job.source()
    kind = src.get("kind") or detect(src.get("url") or "")
    if kind not in KINDS:
        raise IngestError("That link isn't a YouTube video, a YouTube channel or an X post.")
    url = canonical(src.get("url") or "", kind) if kind != "upload" else ""
    info = {"kind": kind, "url": url, "remote": False}
    if kind == "upload":
        report(job, 0.02, "Reading the uploaded video")
        up = sorted(f for f in ref.glob("upload.*") if f.suffix.lower() in VIDEO_EXT)
        if up:
            info["source_duration"] = (probe(up[0]) or {}).get("duration", 0)
            normalize(up[0], job.ref_video(), job, lambda f: report(job, 0.05 + 0.75 * f))
        elif not job.ref_video().exists():
            raise IngestError("The uploaded file is missing — upload it again.")
        info.update(id="", title=str(src.get("title") or Path(str(src.get("file") or "upload")).stem)[:300],
                    channel="")
    elif kind == "channel":
        ch = _read(ref / "pick.json")                           # a Resume keeps the first choice (views move)
        if not (ch.get("primary") and ch.get("url") == url):
            report(job, 0.02, "Listing the channel's uploads")
            ch = pick(src.get("url") or "", work=ref / "meta", say=lambda s: report(job, 0.03, s))
            shutil.rmtree(ref / "meta", ignore_errors=True)
            write_json(ref / "pick.json", ch)
        p, s = ch["primary"], ch["secondary"]
        report(job, 0.05, f"Reference: “{p['title'][:70]}” ({p['ratio']}× the channel's median views)"
               + (f"; cross-check: “{s['title'][:50]}” ({s['ratio']}×)" if s else ""))
        info["channel_pick"] = ch
        _video(job, p["url"], "youtube", info)
        info["url"], info["channel_link"] = p["url"], url
        if s and job.depth == "deep" and not info.get("remote"):
            info["secondary"] = secondary(job, s)
        elif s:
            info["secondary"] = s
    else:
        _video(job, url, kind, info)
    if not info.get("remote"):
        if job.read().get("remote"):                            # an earlier run was refused, this one downloaded
            job.update(remote=False, remote_coverage=None)
        pr = probe(job.ref_video())
        if not pr:
            raise IngestError("The downloaded video can't be read — try again or upload the file.")
        report(job, 0.92, "Extracting the sound")
        has_audio = pr["has_audio"] and extract_audio(job.ref_video(), ref / "audio.wav", job)
        if not (ref / "thumb.jpg").exists():
            _thumb_from_video(job.ref_video(), ref / "thumb.jpg", pr["duration"] * 0.15)
        info.update(duration=pr["duration"], fps=pr["fps"], size=[pr["width"], pr["height"]], width=pr["width"],
                    height=pr["height"], codec=pr["codec"], size_mb=pr["size_mb"], has_audio=bool(has_audio),
                    trimmed=bool(info.get("source_duration", 0) > MAX_S), windows=windows(pr["duration"]))
    info["analysed_s"] = round(sum(b - a for a, b in info.get("windows") or []), 1)
    info["ingested"] = round(time.time(), 1)
    write_json(ref / "info.json", info)
    sweep(job)
    job.update(source={**src, "kind": kind, "url": src.get("url") or url, "title": info.get("title", ""),
                       "channel": info.get("channel", ""), "duration": info.get("duration", 0),
                       "file": "ref/ref.mp4" if not info.get("remote") else "",
                       **({"reference": info["url"], "secondary": (info.get("secondary") or {}).get("url", "")}
                          if kind == "channel" else {})})
    report(job, 1.0, f"Reference ready: “{info.get('title', '')[:70]}” ({_mmss(info.get('duration') or 0)}"
                     + (", watched remotely)" if info.get("remote") else
                        f", {info['size'][0]}×{info['size'][1]}, {info['fps']:g} fps)"))
    return info


def open_job(arg: str) -> Job:
    """A job by its id (under job.ROOT) or by its folder (any path holding job.json or ref/; "." = the cwd)."""
    p = Path(str(arg)).expanduser()
    if p.is_dir() and ((p / "job.json").exists() or (p / "ref").is_dir()):
        p = p.resolve()
        j = Job.__new__(Job)
        j.id, j.dir, j.path = p.name, p, p / "job.json"
        return j
    j = Job(str(arg))
    if not j.dir.is_dir():
        raise ValueError(f"no job {arg!r} (looked in {j.dir.parent})")
    return j


def _cli(argv: list) -> int:
    if len(argv) >= 2 and argv[0] == "detect":
        k = detect(argv[1])
        print(json.dumps({"kind": k, "canonical": canonical(argv[1], k) if k else ""}))
        return 0 if k else 1
    if len(argv) >= 2 and argv[0] == "pick":
        load_env()
        print(json.dumps(pick(argv[1], say=print), indent=1, ensure_ascii=False))
        return 0
    if len(argv) >= 2 and argv[0] == "run":
        job = open_job(argv[1])
        print(json.dumps(ingest(job), indent=1, ensure_ascii=False)[:3000])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
