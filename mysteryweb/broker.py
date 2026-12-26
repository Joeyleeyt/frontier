"""broker.py — what the director may ask the app for (helper only, a thread of the app): the two things that need a key.

The director writes work/<id>/req/<name>.json, this answers with drop/<id>/<name>.json and the file beside it:

    {"kind": "voice", "text": "…"}                                 one take in the film's voice (ai84)
    {"kind": "video", "url": "…", "from": 12.0, "to": 40.0, "height": 1080}     a clip, or the whole video
    {"kind": "subs", "url": "…"}      the video's own captions as "seconds text" lines
    {"kind": "info", "url": "…"}      title, channel, date, length, views, description
    {"kind": "search", "q": "…", "n": 12}      YouTube's search

A request is data from a program that reads the internet: only these five kinds, only known video sites, only text that
goes to the voice service, and every file lands here under a name this code chose. A film has a budget for both.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

from . import paths as P

HOSTS = ("youtube.com", "youtu.be", "archive.org", "vimeo.com", "tiktok.com", "x.com", "twitter.com", "instagram.com",
         "dailymotion.com", "c-span.org")
NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
MAX_CHARS = 90_000                 # of narration per film, all takes together (a 10-minute film in two takes: ~18,000)
MAX_BYTES = 14 << 30               # of downloads per film
_BUSY: set = set()
_LOCK = threading.Lock()
_POOL = ThreadPoolExecutor(4, thread_name_prefix="mystery-broker")


def _url(u) -> str:
    u = str(u or "").strip()
    h = (urlparse(u).hostname or "").lower()
    if not re.match(r"^https?://[^\s\"'<>\\]+$", u) or not any(h == x or h.endswith("." + x) for x in HOSTS):
        raise ValueError("this address is not on a video site the engine may use")
    return u


def _vid(u: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/)([\w-]{11})", u)
    return m.group(1) if m else ""


def _yt(u: str, args: list, timeout: float) -> subprocess.CompletedProcess:
    import youtube
    base = youtube.ytdlp(_vid(u))
    if not base:
        raise RuntimeError("yt-dlp is not installed")
    return subprocess.run(base + args + ["--", u], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, stdin=subprocess.DEVNULL)


def _why(r) -> str:
    t = [ln for ln in (r.stderr or "").splitlines() if "ERROR" in ln]
    return re.sub(r"https?://[^\s@/]+@", "http://", (t[-1] if t else "no answer"))[:300]


def _spent(jid: str, key: str) -> float:
    return float((P.read(P.SITE / "drop" / jid / "spent.json") or {}).get(key) or 0)


def _spend(jid: str, key: str, n: float) -> None:
    with _LOCK:
        f = P.SITE / "drop" / jid / "spent.json"
        d = P.read(f) or {}
        d[key] = float(d.get(key) or 0) + n
        P.write(f, d)


def voice(jid: str, name: str, d: dict) -> dict:
    import ai84
    import make_video as mv
    text = re.sub(r"\s+", " ", str(d.get("text") or "")).strip()
    if not 2 <= len(text) <= 9000:
        raise ValueError("a take is between 2 and 9,000 characters; record long films chapter by chapter")
    job = P.read(P.SITE / "in" / jid / "job.json") or {}
    cap = max(MAX_CHARS, 3 * len(str(job.get("script") or ""))) if job.get("length") == "script" else MAX_CHARS
    if _spent(jid, "chars") + len(text) > cap:
        raise ValueError("this film's voice budget is used up: work with the takes there are")
    _spend(jid, "chars", len(text))
    out = P.SITE / "drop" / jid / f"{name}.mp3"
    ai84.tts_block(mv, text, out, out.with_suffix(".srt"), voice_id=str(job.get("voice_id") or "nPczCjzI2devNBz1zQrb"))
    return {"file": out.name, "seconds": round(mv._audio_dur(out), 2)}


def video(jid: str, name: str, d: dict) -> dict:
    u = _url(d.get("url"))
    if _spent(jid, "bytes") > MAX_BYTES:
        raise ValueError("this film's download budget is used up: work with the clips there are")
    h = min(2160, max(240, int(d.get("height") or 1080)))
    out = P.SITE / "drop" / jid / f"{name}.mp4"
    a = ["-q", "--no-warnings", "--no-playlist", "--max-filesize", "2G", "-S", "vcodec:h264", "-f",
         f"bv*[height<={h}]+ba/b[height<={h}]/b", "--merge-output-format", "mp4", "-o", str(out)]
    if d.get("to"):
        s, e = max(0.0, float(d.get("from") or 0)), float(d["to"])
        if not 0.5 < e - s <= 1800:
            raise ValueError("a clip is between half a second and 30 minutes")
        a += ["--download-sections", f"*{s:.2f}-{e:.2f}", "--force-keyframes-at-cuts"]
    r = None
    for i in range(3):
        r = _yt(u, a, 900)
        if out.exists():
            _spend(jid, "bytes", out.stat().st_size)
            return {"file": out.name, "mb": round(out.stat().st_size / 1e6, 1)}
        time.sleep(4 + 6 * i)
    raise RuntimeError(_why(r))


def subs(jid: str, name: str, d: dict) -> dict:
    u = _url(d.get("url"))
    root = P.SITE / "drop" / jid
    r = _yt(u, ["-q", "--no-warnings", "--no-playlist", "--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs",
                "en.*,en", "--sub-format", "json3", "-o", str(root / f"{name}.%(ext)s")], 180)
    got = sorted(root.glob(f"{name}.*.json3"), key=lambda p: ("orig" not in p.name, len(p.name)))
    if not got:
        raise RuntimeError("this video has no English captions" if r.returncode == 0 else _why(r))
    rows = []
    for e in json.loads(got[0].read_text(encoding="utf-8")).get("events") or []:
        t = " ".join("".join(s.get("utf8", "") for s in e.get("segs") or []).split())
        if t:
            rows.append(f"{e.get('tStartMs', 0) / 1000:.1f} {t}")
    for g in got:
        g.unlink(missing_ok=True)
    (root / f"{name}.txt").write_text("\n".join(rows), encoding="utf-8")
    return {"file": f"{name}.txt", "lines": len(rows)}


def info(jid: str, name: str, d: dict) -> dict:
    r = _yt(_url(d.get("url")), ["--no-warnings", "--no-playlist", "--skip-download", "-J"], 120)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError(_why(r)) from None
    o = {k: j.get(k) for k in ("id", "title", "channel", "upload_date", "duration", "view_count", "width", "height")}
    o["description"] = str(j.get("description") or "")[:3000]
    o["chapters"] = [[c.get("start_time"), c.get("title")] for c in j.get("chapters") or []][:60]
    return {"info": o}


def search(jid: str, name: str, d: dict) -> dict:
    q = re.sub(r"\s+", " ", str(d.get("q") or "")).strip()[:200]
    if not q:
        raise ValueError("an empty search")
    import youtube
    r = subprocess.run(youtube.ytdlp("") + ["--no-warnings", "--flat-playlist", "-J", "--",
                                            f"ytsearch{min(30, max(1, int(d.get('n') or 12)))}:{q}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                       stdin=subprocess.DEVNULL)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError(_why(r)) from None
    return {"videos": [{k: e.get(k) for k in ("id", "title", "channel", "duration", "view_count")} for e in j.get("entries") or [] if e]}


KINDS = {"voice": voice, "video": video, "subs": subs, "info": info, "search": search}


def _answer(jid: str, name: str, d: dict) -> None:
    try:
        r = dict(KINDS[d["kind"]](jid, name, d), ok=True)
    except subprocess.TimeoutExpired:
        r = {"ok": False, "error": "it took too long"}
    except Exception as e:                                                           # noqa: BLE001 - the director reads why
        r = {"ok": False, "error": str(e)[:300] or type(e).__name__}
    if d.get("kind") == "voice" or not r["ok"]:
        print(f"  mystery: {jid} {d.get('kind')} {name} — {'ok' if r['ok'] else r['error'][:160]}", flush=True)
    try:
        P.write(P.SITE / "drop" / jid / f"{name}.json", r)
    finally:
        with _LOCK:
            _BUSY.discard((jid, name))


def _loop() -> None:
    while True:
        time.sleep(1.5)
        try:
            for jid in P.jobs():
                work = P.SITE / "work" / jid
                req = work / "req"
                if not req.is_dir() or P.state(jid).get("state") not in ("writing", "building"):
                    continue
                for f in sorted(req.glob("*.json"))[:400]:
                    n = f.stem
                    if not NAME.match(n) or n == "spent" or (jid, n) in _BUSY or (P.SITE / "drop" / jid / f"{n}.json").exists():
                        continue
                    d = P.read(f, work, 100_000)
                    if not isinstance(d, dict) or d.get("kind") not in KINDS:
                        P.write(P.SITE / "drop" / jid / f"{n}.json", {"ok": False, "error": "not a request"})
                        continue
                    with _LOCK:
                        _BUSY.add((jid, n))
                    _POOL.submit(_answer, jid, n, d)
        except Exception as e:                                                       # noqa: BLE001
            print(f"  mystery: broker round skipped — {type(e).__name__}: {str(e)[:160]}", flush=True)


def start() -> None:
    threading.Thread(target=_loop, daemon=True, name="mystery-broker").start()
