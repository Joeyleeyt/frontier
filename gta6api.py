"""gta6api.py — Frontier's GTA 6 data API (gta6.frontiervideo.ai) for the GTA 6 LIVE mode (styles/gta6live.json).

The API holds what a GTA 6 channel needs and Frontier cannot see by itself: a bank of graded facts (official /
gameplay / preview / reported / fanmap / theory, each with its source), the stories and daily briefs (ten video
ideas a day), clip records of stream and post moments, and the official films' shot library (every shot of every
Rockstar trailer described). It never sends video: Frontier cuts every shot itself from the public source.

What this module gives the engine:
  - facts_block(job, title)    the facts for the outline and the script, as prompt text (job/gta6_facts.txt);
  - into(engine, needs, info, ydir, cfg, job)
                               the official films and the stream clips as footage candidates, their shots already
                               logged (catalog/<id>.json written from the API's descriptions — no watcher is paid);
  - watch_url(vid)             the page a "g6:" id names (a Kick / TikTok / X / Twitch post), for the cutter;
  - ideas(limit)               today's video ideas, newest first, for the app.

Settings (.env): GTA6_API_URL, GTA6_API_KEY. Without them every function returns nothing and the style falls back to
the plain GTA 6 pipeline (YouTube search). Never raises into the engine.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HOME = Path.home() / ".frontier" / "gta6api"
TTL_S = {"films": 24 * 3600, "clips": 3 * 3600, "ideas": 1800, "facts": 3 * 3600, "search": 3 * 3600}
GRADE_RANK = {"official": 0, "gameplay": 1, "preview": 2, "reported": 3, "fanmap": 4, "theory": 5}
_LOCK = threading.Lock()
_URLS: dict = {}            # "g6:<film>" -> the post / stream page (filled when the clip records are read)
_RECUT: dict = {}           # "g6:<film>" -> [{"a", "b", "media", "crop", "src"}] — the API's own cut recipe of each clip


def _env(name: str) -> str:
    v = os.environ.get(name, "").strip()
    if v:
        return v
    try:                                   # the app reads .env at start; a child process may not have it in its env
        for line in (Path(__file__).resolve().parent / ".env").read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def on() -> bool:
    return bool(_env("GTA6_API_URL") and _env("GTA6_API_KEY"))


def get(path: str, params: dict = None, ttl: float = 0.0, timeout: float = 60.0):
    """GET /v1/gta6/<path> as JSON (or text for format=md). `ttl` > 0: cached in ~/.frontier/gta6api/ that long."""
    base, key = _env("GTA6_API_URL").rstrip("/"), _env("GTA6_API_KEY")
    if not (base and key):
        raise RuntimeError("GTA6_API_URL / GTA6_API_KEY are not set")
    q = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v not in (None, "")})
    url = f"{base}/v1/gta6/{path.lstrip('/')}" + (f"?{q}" if q else "")
    cache = HOME / (re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{path}_{q}")[:150] + ".json")
    if ttl > 0 and cache.exists() and time.time() - cache.stat().st_mtime < ttl:
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            pass
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "Frontier",
                                               "Accept": "application/json"})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            data = json.loads(raw) if raw.lstrip()[:1] in "{[" else raw
            if ttl > 0:
                HOME.mkdir(parents=True, exist_ok=True)
                tmp = cache.with_suffix(".tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                tmp.replace(cache)
            return data
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError(f"the GTA 6 API refused the key (HTTP {e.code}) — check GTA6_API_KEY") from None
            last = e
            if e.code < 500 and e.code != 429:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
        time.sleep(2 + attempt * 3)
    if ttl > 0 and cache.exists():           # the API is down: yesterday's copy beats nothing
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            pass
    raise RuntimeError(f"the GTA 6 API did not answer ({str(last)[:120]})")


def _log(engine, msg: str) -> None:
    (getattr(engine, "log", None) or print)(msg)


# ── ideas (the app) ─────────────────────────────────────────────────────────────────────────────────────────────

def ideas(limit: int = 20) -> list:
    """[{date, title, format, angle, why_now}] — the daily briefs' video ideas, newest day first; [] without the API."""
    if not on():
        return []
    try:
        d = get("ideas", {"format": "short", "limit": max(1, min(100, int(limit)))}, ttl=TTL_S["ideas"])
    except Exception:                                          # noqa: BLE001
        return []
    out = []
    for x in (d.get("ideas") if isinstance(d, dict) else None) or []:
        if x.get("spoiler"):
            continue
        out.append({k: x.get(k) for k in ("date", "title", "format", "angle", "why_now")})
    return out


def _idea_for(title: str) -> dict:
    """The daily idea this title was taken from (same words), with its facts and clips, or {}."""
    if not on():
        return {}
    want = _norm(title)
    try:
        d = get("ideas", {"format": "long", "limit": 100}, ttl=TTL_S["ideas"])
    except Exception:                                          # noqa: BLE001
        return {}
    for x in (d.get("ideas") if isinstance(d, dict) else None) or []:
        if _norm(x.get("title")) == want:
            return x
    return {}


# ── facts for the script ────────────────────────────────────────────────────────────────────────────────────────

_STOP = set("""a an and or the of in on at to for with from by is are was were be been this that these those it its
as into over under about every all any more most best worst new now right here there how what why when where who which
you your we our they their gta gta6 vi 6 grand theft auto game games rockstar video videos things thing secret secrets
details detail everything nobody noticed should know need things top ranked ultimate guide explained""".split())


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def _words(s) -> list:
    return [w for w in re.findall(r"[a-z0-9']+", str(s or "").lower()) if len(w) > 2 and w not in _STOP]


def _fact_line(f: dict) -> str:
    src = str(f.get("source") or "").strip()
    url = str(f.get("url") or "").strip()
    return (f"- [{f.get('grade') or '?'}] {str(f.get('claim') or '').strip()}"
            + (f" (source: {src}{' — ' + url if url else ''})" if src or url else ""))


def facts_block(job: Path, title: str, cap: int = 70) -> str:
    """The facts the API holds about this title, graded, as research for the outline and the script (cached in
    job/gta6_facts.txt). The daily idea the title came from brings its own angle and facts first."""
    cache = Path(job) / "gta6_facts.txt"
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    if not on():
        return ""
    picked, order = {}, []

    def add(rows):
        for f in rows or []:
            fid = str(f.get("id") or f.get("claim") or "")
            if fid and fid not in picked and not f.get("spoiler"):
                picked[fid] = f
                order.append(fid)
    idea = _idea_for(title)
    try:
        if idea.get("facts"):
            add((get("facts", {"ids": ",".join(idea["facts"][:60]), "limit": 200}) or {}).get("facts"))
        words = _words(title)
        # every word on its own, then pairs: the search keeps facts that hold EVERY word of q
        qs = [" ".join(words[i:i + 2]) for i in range(len(words) - 1)] + words
        for q in qs[:10]:
            try:
                add((get("search", {"q": q, "limit": 60}, ttl=TTL_S["search"]) or {}).get("facts"))
            except Exception:                                  # noqa: BLE001 - one search is never worth the video
                continue
        if len(picked) < 40:                                  # a broad title: the strongest official facts
            add((get("facts", {"grade": "official,gameplay", "limit": 120}, ttl=TTL_S["facts"]) or {}).get("facts"))
    except Exception:                                          # noqa: BLE001
        if not picked:
            return ""
    title_w = set(_words(title))
    rows = [picked[k] for k in order]
    rows.sort(key=lambda f: (GRADE_RANK.get(str(f.get("grade")), 9),
                             -len(title_w & set(_words(f.get("claim")))), -int(f.get("seen") or 0)))
    rows = rows[:cap]
    head = ("\n\nGTA 6 FACT BANK (Frontier's GTA 6 API — every fact graded: official = Rockstar said or showed it; "
            "gameplay = seen in the released game; preview = hands-on press; reported = a news outlet or insider; "
            "fanmap / theory = fans, NOT confirmed). Build the script on these. Say what grade a claim is when it "
            "matters (\"Rockstar confirmed\", \"players found\", \"a rumour says\"); never present a theory or a report "
            "as confirmed, and never invent a detail that is not here or in the title's own sources.\n")
    if idea:
        head += (f"\nTHIS TITLE IS ONE OF TODAY'S IDEAS ({idea.get('date')}): angle — {idea.get('angle') or ''}; "
                 f"why now — {idea.get('why_now') or ''}\n")
    text = head + "\n".join(_fact_line(f) for f in rows) + "\n"
    try:
        cache.write_text(text, encoding="utf-8")
    except OSError:
        pass
    return text


def _shot_words(s: dict) -> set:
    return set(_words(" ".join([str(s.get("what") or ""), str(s.get("where") or ""), " ".join(map(str, s.get("who") or [])),
                                " ".join(map(str, s.get("action") or [])), " ".join(map(str, s.get("objects") or [])),
                                " ".join(map(str, s.get("tags") or [])), " ".join(map(str, s.get("use_for") or []))])))


def footage_block(job: Path, title: str, cap: int = 70) -> str:
    """The shots the API can put on screen for this title, as a list the outline and the script write TO (the boss
    2026-11-22: "I want the script to match the footage"). The official films' shots and the widescreen stream/post
    clips, ranked by their words against the title and the fact bank; rating cards, end cards and text-heavy shots are
    left out. Cached in job/gta6_footage.txt."""
    cache = Path(job) / "gta6_footage.txt"
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    if not on():
        return ""
    try:
        films = _films()
    except Exception:                                          # noqa: BLE001
        films = {}
    try:
        clips = _clips()
    except Exception:                                          # noqa: BLE001
        clips = []
    short = {str(f.get("id")): str(f.get("short") or f.get("title") or "") for f in films.get("films") or []}
    pool = []
    for s in films.get("shots") or []:
        if str(s.get("kind") or "") in ("rating card", "title card", "end card", "logo") or len(str(s.get("text") or "")) > 24:
            continue
        pool.append((s, short.get(str(s.get("film")), "official trailer"), 1.0))
    for c in clips:
        url = str(c.get("vod_url") or c.get("url") or "")
        if not url or str(c.get("platform") or "").lower() in ("tiktok", "instagram") or "/shorts/" in url:
            continue
        pool.append((c, f"{c.get('display') or c.get('channel') or 'stream'} ({c.get('platform') or c.get('source') or 'clip'})", 0.8))
    if not pool:
        return ""
    title_w = set(_words(title))
    fact_w = set(_words((Path(job) / "gta6_facts.txt").read_text(encoding="utf-8"))) if (Path(job) / "gta6_facts.txt").exists() else set()

    def score(item):
        s, _, weight = item
        w = _shot_words(s)
        return weight * (3 * len(title_w & w) + 0.25 * min(12, len(fact_w & w)))
    ranked = sorted(pool, key=score, reverse=True)
    rows, seen = [], set()
    for s, src, _ in ranked:
        what = re.sub(r"\s+", " ", str(s.get("what") or "")).strip()
        if not what or what.lower() in seen:
            continue
        seen.add(what.lower())
        who = ", ".join(str(x) for x in (s.get("who") or [])[:2])
        rows.append(f"- {what}" + (f" [{who}]" if who and who.lower() not in what.lower() else "") + f" — {src}")
        if len(rows) >= cap:
            break
    text = ("\n\nFOOTAGE ON HAND (the GTA 6 shots this video can actually show — the official trailers and the logged "
            "stream clips; the edit cuts one of these on every sentence). WRITE THE NARRATION TO THIS FOOTAGE: when a "
            "sentence describes something the viewer would see — a character, an action, a place, a vehicle, a "
            "moment — describe a moment from this list, in plain words, so the shot that plays under it shows exactly "
            "that. Prefer the moments near the top. A fact with no matching shot is said briefly over the closest "
            "shot; never describe a visible moment (a move, a scene, a location detail) that none of these shots "
            "shows. Do not name trailers, timestamps or this list in the narration.\n"
            + "\n".join(rows) + "\n")
    try:
        cache.write_text(text, encoding="utf-8")
    except OSError:
        pass
    return text


# ── footage: the official films and the stream clips, already logged ────────────────────────────────────────────

def _mmss(s: float) -> str:
    s = max(0.0, float(s))
    return f"{int(s // 60):02d}:{s % 60:04.1f}"


def _shot_row(s: dict) -> dict:
    """One API shot or clip record as a shot log row (the watcher's format: times as "MM:SS.s")."""
    text = str(s.get("text") or "").strip()
    big_text = len(text) > 24 or bool(re.search(r"\b(esrb|rating|rated|trailer|coming|available|pre-?order)\b", text, re.I))
    shows = str(s.get("what") or "").strip()
    who = ", ".join(str(x) for x in (s.get("who") or [])[:3])
    if who and who.lower() not in shows.lower():
        shows = f"{shows} ({who})"
    return {"start": _mmss(float(s.get("a") or 0)), "end": _mmss(float(s.get("b") or 0)), "shows": shows[:200],
            "kind": "game", "text": "large" if big_text else "none", "quality": 4,
            "ai": False, "edit": False, "subs": False}


def _films() -> dict:
    return get("films", ttl=TTL_S["films"], timeout=120) or {}


def _clips(limit_total: int = 900) -> list:
    rows, off = [], 0
    while off < limit_total:
        d = get("clips", {"sort": "use", "limit": 100, "offset": off}, ttl=TTL_S["clips"]) or {}
        got = d.get("clips") or []
        rows += got
        if len(got) < 100:
            break
        off += 100
    return rows


def _yt_id(url: str) -> str:
    m = re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]{11})", str(url or ""))
    return m.group(1) if m else ""


def watch_url(vid: str) -> str:
    """The page a "g6:" id names (a stream VOD or a post), for yt-dlp; '' when unknown."""
    vid = str(vid)
    if vid in _URLS:
        return _URLS[vid]
    try:                                       # another process (a cut in a child): the map written by into()
        m = json.loads((HOME / "urls.json").read_text(encoding="utf-8"))
        _URLS.update(m)
    except (OSError, ValueError):
        pass
    return _URLS.get(vid, "")


def _recut_for(vid: str, a: float, b: float):
    """The API's cut recipe of the clip record that holds [a, b] of this stream (None when it has none)."""
    vid = "g6:" + str(vid)[3:] if str(vid).startswith("g6_") else str(vid)
    rows = _RECUT.get(vid)
    if rows is None:
        try:
            _RECUT.update(json.loads((HOME / "recut.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        rows = _RECUT.get(vid) or []
    best = None
    for r in rows:
        if r["a"] - 1.0 <= a and b <= r["b"] + 1.0:
            return r
        ov = min(b, r["b"]) - max(a, r["a"])
        if ov > 0 and (best is None or ov > best[0]):
            best = (ov, r)
    return best[1] if best else None


def crop_filter(rc: dict) -> str:
    """The recipe's crop box [w, h, x, y] (the game picture without the streamer's camera and chat) as an ffmpeg
    filter, scaled to the frame the video really has when its size differs from the API's; "" when it has none."""
    c = (rc or {}).get("crop")
    if not (isinstance(c, (list, tuple)) and len(c) == 4):
        return ""
    w, h, x, y = [float(v) for v in c]
    sw, sh = ((rc.get("src") or [0, 0]) + [0, 0])[:2]
    if sw and sh:                                   # relative, so a 720p copy of a 1080p stream crops the same box
        return (f"crop=trunc(iw*{w / sw:.5f}/2)*2:trunc(ih*{h / sh:.5f}/2)*2:"
                f"iw*{x / sw:.5f}:ih*{y / sh:.5f}")
    return f"crop={int(w) // 2 * 2}:{int(h) // 2 * 2}:{int(x)}:{int(y)}"


def crop_file(path: Path, rc: dict) -> bool:
    """A downloaded stream section cropped in place to the recipe's game picture (re-encoded); False if it failed."""
    import subprocess
    vf = ",".join(x for x in (crop_filter(rc), "scale=1920:1080:force_original_aspect_ratio=increase",
                              "crop=1920:1080", "setsar=1") if x)
    path = Path(path)
    tmp = path.with_name(path.stem + ".crop.mp4")
    try:
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-map", "0:v:0", "-an", "-vf", vf,
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(tmp)],
                           capture_output=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        tmp.unlink(missing_ok=True)
        return False
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 20_000:
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(path)
    return True


def cut(vid: str, a: float, b: float, dest: Path, timeout: float = 120.0) -> bool:
    """[a, b] of a GTA 6 API stream clip straight from the stream's own video address (the HLS playlist the recipe
    names — no page, no whole recording), cropped to the game picture. False when the recipe has no address or the
    stream will not give its seconds in `timeout` (a Kick recording that expired)."""
    rc = _recut_for(vid, a, b)
    if not rc or not rc.get("media"):
        return False
    import subprocess
    vf = ",".join(x for x in (crop_filter(rc), "scale=1920:1080:force_original_aspect_ratio=increase",
                              "crop=1920:1080", "setsar=1") if x)
    tmp = Path(dest).with_name(Path(dest).stem + ".g6.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, a):.3f}", "-i", rc["media"], "-t", f"{max(0.5, b - a):.3f}",
           "-map", "0:v:0", "-an", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
           "-pix_fmt", "yuv420p", str(tmp)]
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             **({"start_new_session": True} if os.name == "posix" else {}))
        try:
            p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate(timeout=10)
            tmp.unlink(missing_ok=True)
            return False
    except OSError:
        return False
    if p.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 20_000:
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(dest)
    return True


def _bag(text: str) -> set:
    return set(_words(text))


def into(engine, needs: list, info: dict, ydir: Path, cfg: dict, job: Path, per_need: int = 6) -> list:
    """The API's footage as candidates: each official film (a YouTube id, cut like any YouTube video) and each stream
    or post the clip records come from ("g6:<film>"), with its shot log written into ydir/catalog from the API's own
    descriptions. Every stretch gets the `per_need` sources whose shots best match its words. Returns the ids added."""
    if not on() or not needs:
        return []
    import youtube as yt
    try:
        films = _films()
    except Exception as e:                                     # noqa: BLE001
        _log(engine, f"  GTA 6 API: the films library could not be read — {str(e)[:120]}")
        films = {}
    try:
        clips = _clips()
    except Exception as e:                                     # noqa: BLE001
        _log(engine, f"  GTA 6 API: the clip records could not be read — {str(e)[:120]}")
        clips = []
    sources = {}                       # id -> {"title", "channel", "height", "credit", "rows": [shot rows]}
    official = set()
    for f in films.get("films") or []:
        vid = _yt_id(f.get("url")) or ""
        if not vid:
            continue                   # (the X boot intro: not a YouTube film — left out)
        sources[vid] = {"title": str(f.get("title") or vid), "channel": str(f.get("channel") or "Rockstar Games"),
                        "height": int(f.get("h") or 0), "credit": str(f.get("channel") or "Rockstar Games"),
                        "rows": [], "film": f.get("id")}
        official.add(vid)
    by_film = {}
    for s in films.get("shots") or []:
        by_film.setdefault(str(s.get("film")), []).append(s)
    for vid, src in sources.items():
        src["rows"] = [_shot_row(s) for s in sorted(by_film.get(str(src["film"]), []), key=lambda s: float(s.get("a") or 0))]
    for c in clips:
        url = str(c.get("vod_url") or c.get("url") or "")
        if not url or c.get("hud") is True and c.get("kind") not in ("gameplay",):
            continue
        # a phone-shaped post (TikTok, Instagram, a YouTube Short) would be cropped to a sliver of itself in a 16:9
        # frame: only streams and widescreen posts are footage here
        if str(c.get("platform") or "").lower() in ("tiktok", "instagram") or "/shorts/" in url:
            continue
        yid = _yt_id(url)
        vid = yid or f"g6:{c.get('film')}"
        if not yid:
            _URLS[vid] = url
        src = sources.setdefault(vid, {"title": str(c.get("film_title") or c.get("display") or vid),
                                       "channel": str(c.get("display") or c.get("channel") or ""),
                                       "height": 0, "rows": [],
                                       "credit": f"{c.get('display') or c.get('channel')} ({c.get('platform') or c.get('source')})"})
        row = _shot_row(c)
        if c.get("use_for"):
            row["shows"] = (row["shows"] + " — good for: " + "; ".join(str(u) for u in c["use_for"][:2]))[:240]
        src["rows"].append(row)
        rc = c.get("recut") if isinstance(c.get("recut"), dict) else {}
        if not yid and (rc.get("media") or rc.get("crop")):
            _RECUT.setdefault(vid, []).append({"a": float(rc.get("a", c.get("a")) or 0), "b": float(rc.get("b", c.get("b")) or 0),
                                               "media": str(rc.get("media") or ""), "crop": rc.get("crop"),
                                               "src": rc.get("src")})
    if _RECUT:
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            old = {}
            try:
                old = json.loads((HOME / "recut.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            old.update(_RECUT)
            (HOME / "recut.json").write_text(json.dumps(old), encoding="utf-8")
        except OSError:
            pass
    if _URLS:
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            old = {}
            try:
                old = json.loads((HOME / "urls.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            old.update(_URLS)
            (HOME / "urls.json").write_text(json.dumps(old), encoding="utf-8")
        except OSError:
            pass
    cat_dir = Path(ydir) / "catalog"
    cat_dir.mkdir(parents=True, exist_ok=True)
    added, scored = [], {}
    for vid, src in sources.items():
        if not src["rows"]:
            continue
        log = {"video": f"{src['title']} — GTA 6 footage ({src['channel']})", "shots": src["rows"], "from": "gta6api",
               "id": vid}                      # its own id: read back from the file name "g6:" would be "g6_" (2026-11-22)
        cat = cat_dir / f"{yt._safe(vid)}.json"
        if not cat.exists():
            cat.write_text(json.dumps(log, ensure_ascii=False), encoding="utf-8")
        rows = yt.usable(log, src["title"], src["channel"], vid, cfg, src["height"])
        if not rows:
            continue
        entry = {"id": vid, "title": src["title"], "channel": src["channel"], "height": src["height"],
                 "usable": rows, "credit": src["credit"], "gta6api": True, "official": vid in official}
        if isinstance(info.get(vid), dict):
            info[vid].update(entry)
        else:
            info[vid] = entry
        added.append(vid)
        scored[vid] = [(_bag(r["shows"]), r) for r in rows]
    # each stretch: the sources whose best shot shares the most words with what it asks for
    for x in needs:
        want = _bag(f"{x.get('q', '')} {x.get('q2', '')} {x.get('need', '')} {x.get('text', '')}")
        if not want:
            continue
        # Rockstar's own films first (2026-11-22: the stream clips came with face-cams, chats and "commercial break"
        # cards); a stream clip joins a stretch when its words fit better than any official shot by two words or more
        best = sorted(((max((len(want & b) for b, _ in scored[v]), default=0) + (2 if v in official else 0),
                        v in official, v) for v in added), reverse=True)
        take = [v for sc, _o, v in best[:per_need] if sc >= 1 + (2 if _o else 0)]
        if take:
            x["videos"] = list(dict.fromkeys(take + list(x.get("videos") or [])))
    if added:
        n_f = sum(1 for v in added if v in official)
        _log(engine, f"  GTA 6 API: {sum(len(info[v]['usable']) for v in added)} logged shot(s) from {n_f} official "
                     f"film(s) and {len(added) - n_f} stream/post source(s) — no watcher needed")
    return added


if __name__ == "__main__":                     # python gta6api.py [ideas|facts "<title>"|health]
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "health"
    if cmd == "ideas":
        for i in ideas(10):
            print(i["date"], "|", i["title"])
    elif cmd == "facts":
        import tempfile
        print(facts_block(Path(tempfile.mkdtemp()), " ".join(sys.argv[2:]) or "GTA 6 police")[:3000])
    else:
        print(json.dumps(get("status"), indent=1)[:800])
