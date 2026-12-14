"""intros/whois/voices_tv.py — the Internet Archive TV News route for voices.py (used when YouTube refuses us).

The GDELT TV API searches the closed captions of the Archive's TV News collection (CNN, MSNBC, FOX News, FOX Business,
BBC News, CNBC, Bloomberg, C-SPAN 1-3) and returns 15-second caption blocks with a ~35 s preview window; the Archive
serves exactly such a window as a small mp4 (`/download/ID/ID.mp4?t=A/B&exact=1`, ~7 MB). The items' own caption files
are private, so whisper finds the words inside the window. Found on the Kim Yo Jong montage, 2026-10-15."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import voices_audio as au

API = "https://api.gdeltproject.org/api/v2/tv/tv"
STATIONS = ["CNN", "MSNBC", "FOXNEWS", "FBC", "BBCNEWS", "CNBC", "BLOOMBERG", "CSPAN", "CSPAN2", "CSPAN3"]
STATION_NAMES = {"FBC": "FOX Business", "FOXNEWS": "FOX News", "BBCNEWS": "BBC News", "CSPAN": "C-SPAN",
                 "CSPAN2": "C-SPAN2", "CSPAN3": "C-SPAN3"}
_LAST = [0.0]                                              # GDELT asks for one request every few seconds


def search(q: str, cache: Path, log=print, n: int = 250, deadline: float = 0.0) -> list:
    """Caption hits for a GDELT query (quote phrases yourself) on the news stations: [{ia, a, b, station, show, date,
    snippet}] — cached per query in cache/."""
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / (hashlib.md5(f"{q}|{n}".encode()).hexdigest()[:16] + ".json")
    if f.exists():
        try:
            return json.loads(f.read_text())
        except ValueError:
            pass
    st = "(" + " OR ".join(f"station:{s}" for s in STATIONS) + ")"
    url = API + "?" + urllib.parse.urlencode({"query": f"{q} {st}", "mode": "clipgallery", "format": "json",
                                              "maxrecords": n, "timespan": "FULL"})
    wait = 5.0 - (time.time() - _LAST[0])
    if wait > 0:
        time.sleep(wait)
    rows = None
    for attempt in range(2):
        if deadline and time.time() > deadline - 10:
            break
        try:
            _LAST[0] = time.time()
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Frontier/1.0"}),
                                         timeout=60).read().decode("utf-8", "replace")
            d = json.loads(raw or "{}") if raw.strip().startswith("{") else None
            if d is None:
                log(f"  whois voices: GDELT said {raw.strip()[:100]!r}")
                time.sleep(6)
                continue
            rows = d.get("clips") or []
            break
        except Exception as e:                                # noqa: BLE001 - one retry, then nothing
            log(f"  whois voices: GDELT {type(e).__name__}: {str(e)[:100]}")
            time.sleep(6)
    if rows is None:
        return []
    out = []
    for c in rows:
        u = c.get("preview_url") or ""
        m = re.search(r"#start/(\d+)/end/(\d+)", u)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
        else:
            m = re.search(r"offset=(\d+)", u)
            if not m:
                continue
            off = int(m.group(1))
            a, b = max(0, off - 12), off + 20
        if not c.get("ia_show_id"):
            continue
        out.append({"ia": c["ia_show_id"], "a": a, "b": b, "station": c.get("station") or "",
                    "show": c.get("show") or "", "date": (c.get("date") or "")[:10], "snippet": c.get("snippet") or ""})
    f.write_text(json.dumps(out, indent=0))
    return out


def window(hit: dict, cache: Path, before: float = 6.0, timeout: float = 90.0) -> dict | None:
    """Download a hit's preview window (plus `before` s, since the caption block often starts before the window):
    {"id", "wav", "wav16", "offset", "src": {...}} or None. Cached."""
    cache.mkdir(parents=True, exist_ok=True)
    a, b = max(0, int(hit["a"] - before)), int(hit["b"])
    wid = f"{hit['ia']}_{a}_{b}"
    mp4, wav, wav16 = cache / f"{wid}.mp4", cache / f"{wid}.wav", cache / f"{wid}_16k.wav"
    if not (wav.exists() and wav16.exists()):
        if not mp4.exists() or mp4.stat().st_size < 50_000:
            url = f"https://archive.org/download/{hit['ia']}/{hit['ia']}.mp4?t={a}/{b}&exact=1&ignore=x.mp4"
            try:
                r = subprocess.run(["curl", "-s", "-L", "-m", str(int(timeout)), "-o", str(mp4), "-w", "%{http_code}",
                                    url], capture_output=True, text=True, timeout=timeout + 15)
                code = r.stdout.strip()
            except subprocess.TimeoutExpired:
                code = "timeout"
            if code != "200" or not mp4.exists() or mp4.stat().st_size < 50_000:
                mp4.unlink(missing_ok=True)
                return None
        try:
            au.to_wavs(mp4, wav, wav16)
        except Exception:                                     # noqa: BLE001 - a broken file is skipped
            return None
    st = hit.get("station") or ""
    return {"id": wid, "wav": str(wav), "wav16": str(wav16), "offset": float(a), "hint": hit.get("snippet", ""),
            "src": {"kind": "tvnews", "id": hit["ia"], "station": STATION_NAMES.get(st.replace(" ", "").upper(), st),
                    "show": hit.get("show", ""), "date": hit.get("date", ""),
                    "page": f"https://archive.org/details/{hit['ia']}"}}
