"""ytproxy.py — the user's own YouTube proxy, as Models & Keys shows it (Robin 2026-10-16: "people put their own proxy
into Frontier, so YouTube stops blocking them").

The engine already routes yt-dlp through a proxy (youtube.py): YTDLP_PROXY_FALLBACK from YouTube's first "not a bot"
refusal on (6 h, shared by every Frontier on this machine through ~/.frontier/youtube_route.json; a {session} in the
address gives every video its own exit address through proxyrelay.py), or for every call with YTDLP_PROXY_FIRST=1.
This module adds what the page needs, and never logs or returns the address (it carries the provider's password):

    test(url)        does YouTube answer through this proxy? — the address just pasted, or the saved one
    route_status()   is the proxy carrying YouTube right now, since / until when
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROUTE_FILE = Path(os.environ.get("FRONTIER_ROUTE_FILE") or (Path.home() / ".frontier" / "youtube_route.json"))
TEST_VIDEO = "jNQXAC9IVRw"          # "Me at the zoo" (2005, 19 s): public, tiny, never taken down
PATTERN = r"(https?|socks5h?)://[^\s\"']{3,580}"
REFUSED = re.compile(r"not a bot|sign in to confirm|confirm you.{0,3}re not|\b429\b|too many requests", re.I)
BAD_ADDRESS = "That doesn't look like a proxy address — it starts with http://, https:// or socks5://"


def _env() -> dict:
    """The environment overlaid with .env read now: a proxy saved a minute ago is tested without a restart."""
    try:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import features
        return features._env()
    except Exception:                                           # noqa: BLE001
        return dict(os.environ)


def saved_url() -> str:
    """The proxy Frontier uses: YTDLP_PROXY (always on, set by hand) or YTDLP_PROXY_FALLBACK (Models & Keys)."""
    e = _env()
    return (e.get("YTDLP_PROXY") or e.get("YTDLP_PROXY_FALLBACK") or "").strip()


def valid(url: str) -> bool:
    return bool(re.fullmatch(PATTERN, str(url or "").strip()))


def mask(text, *urls) -> str:
    """`text` without the proxy's address, user name or password (an error message may quote them) — every form of
    it passed (the saved one with {session}, the one a test used)."""
    s = str(text or "")
    parts = set()
    for url in urls:
        if not url:
            continue
        parts.add(url)
        try:
            u = urllib.parse.urlsplit(url)
            parts.update((u.netloc, u.password or "", u.username or "", u.hostname or ""))
        except ValueError:
            pass
    for p in sorted((p for p in parts if p and len(p) >= 3), key=len, reverse=True):
        s = s.replace(p, "…")
    s = re.sub(r"(?<=://)[^@\s/]+@", "…@", s)                  # any user:password@ after a scheme
    return re.sub(r"[^\s/@:]+:[^@\s/]+@", "…@", s)            # …and a bare user:password@host


def route_status() -> dict:
    """{on, since, until}: the fallback route every Frontier on this machine shares (epoch seconds)."""
    try:
        d = json.loads(ROUTE_FILE.read_text(encoding="utf-8"))
        until, since = float(d.get("until") or 0), float(d.get("since") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        until, since = 0.0, 0.0
    return {"on": time.time() < until, "since": since, "until": until}


def _ytdlp_base() -> list:
    """yt-dlp and the JavaScript runtime it answers YouTube's challenge with (as youtube.ytdlp() finds them) — without
    cookies (a signed-in account seen from a proxy's address is the one Google locks) and without a proxy of its own."""
    b = (_env().get("YTDLP_BIN") or "").strip() or shutil.which("yt-dlp")
    if b:
        cmd = [b]
    else:
        try:
            import yt_dlp  # noqa: F401
            cmd = [sys.executable, "-m", "yt_dlp"]
        except ImportError:
            return []
    if not shutil.which("deno"):
        for rt in ("node", "bun"):
            if shutil.which(rt):
                cmd += ["--js-runtimes", rt]
                break
    return cmd


def _step_http(u: str) -> dict:
    """The proxy itself: an HTTPS request for YouTube's empty 204 page through it."""
    import requests
    t0 = time.time()
    ms = lambda: int((time.time() - t0) * 1000)                 # noqa: E731
    try:
        r = requests.get("https://www.youtube.com/generate_204", proxies={"http": u, "https": u}, timeout=20,
                         headers={"User-Agent": "Mozilla/5.0"})
    except requests.exceptions.ProxyError as e:
        if "407" in str(e):
            note = "The proxy refused the user name or password (407) — check them with your provider"
        else:
            note = "The proxy didn't let the connection through — check the address and the port"
        return {"step": "proxy", "ok": False, "ms": ms(), "note": note}
    except (requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout):
        return {"step": "proxy", "ok": False, "ms": ms(), "note": "The proxy did not answer within 20 s"}
    except requests.exceptions.RequestException as e:
        return {"step": "proxy", "ok": False, "ms": ms(), "note": mask(f"The proxy failed ({type(e).__name__})", u)}
    if r.status_code in (200, 204):
        return {"step": "proxy", "ok": True, "ms": ms(), "note": "The proxy answers"}
    return {"step": "proxy", "ok": False, "ms": ms(), "note": f"YouTube answered {r.status_code} through the proxy"}


def _step_ytdlp(u: str, timeout: float) -> dict:
    """What every download does first: yt-dlp reads one short public video's page through the proxy."""
    base = _ytdlp_base()
    if not base:
        return {"step": "youtube", "ok": False, "ms": 0,
                "note": "yt-dlp is not installed — Frontier reads YouTube with it (pip install yt-dlp)"}
    cmd = base + ["--proxy", u, "-J", "--skip-download", "--no-playlist", "--no-warnings", "--ignore-no-formats-error",
                  "--socket-timeout", "20", f"https://www.youtube.com/watch?v={TEST_VIDEO}"]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"step": "youtube", "ok": False, "ms": int(timeout * 1000),
                "note": f"YouTube did not answer through the proxy within {int(timeout)} s"}
    except OSError as e:
        return {"step": "youtube", "ok": False, "ms": 0, "note": f"yt-dlp could not start ({type(e).__name__})"}
    ms = int((time.time() - t0) * 1000)
    try:
        d = json.loads(p.stdout or "{}")
    except ValueError:
        d = {}
    if isinstance(d, dict) and d.get("id") == TEST_VIDEO:
        return {"step": "youtube", "ok": True, "ms": ms, "note": "YouTube answers through it"}
    err = (p.stderr or "").strip()
    if REFUSED.search(err):
        note = ("YouTube refused this address too (\"not a bot\") — test again for another address, or ask your "
                "provider for residential addresses")
    else:
        lines = err.splitlines()
        line = next((ln for ln in reversed(lines) if "ERROR" in ln), lines[-1] if lines else "no answer")
        note = "YouTube didn't answer through it: " + mask(re.sub(r"^.*?ERROR:\s*", "", line), u)[:160]
    return {"step": "youtube", "ok": False, "ms": ms, "note": note}


def test(url: str = "", timeout: float = 75.0) -> dict:
    """Does YouTube answer through this proxy? {ok, steps: [{step, ok, ms, note}], note}. url "" = the saved one; a
    {session} in it gets a throwaway session id (the test's own exit address). A SOCKS proxy without PySocks skips
    the plain HTTPS step (yt-dlp speaks SOCKS itself)."""
    raw = (url or "").strip() or saved_url()
    if not raw:
        return {"ok": False, "steps": [], "note": "No proxy yet — paste its address above first."}
    if not valid(raw):
        return {"ok": False, "steps": [], "note": BAD_ADDRESS}
    u = raw.replace("{session}", "fstest" + secrets.token_hex(4))
    steps = []
    http_ok = True
    if urllib.parse.urlsplit(u).scheme.lower().startswith("socks"):
        try:
            import socks  # noqa: F401 - PySocks: what requests needs for SOCKS
        except ImportError:
            http_ok = False
    if http_ok:
        steps.append(_step_http(u))
        if not steps[-1]["ok"]:
            steps[-1]["note"] = mask(steps[-1]["note"], u, raw)
            return {"ok": False, "steps": steps, "note": steps[-1]["note"]}
    steps.append(_step_ytdlp(u, timeout))
    for st in steps:
        st["note"] = mask(st["note"], u, raw)
    ok = all(s["ok"] for s in steps)
    return {"ok": ok, "steps": steps, "note": "YouTube answers through your proxy" if ok else steps[-1]["note"]}


if __name__ == "__main__":                                      # python3 ytproxy.py — tests the saved proxy
    print(json.dumps(test(), indent=1))
