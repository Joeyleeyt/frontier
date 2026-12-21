#!/usr/bin/env python3
"""gapfill.py — NEW pictures for the stretches a film's own material cannot cover (FRONTIER_GAP_FILL_NEW, default on).

Robin's rule (09-16 "neopakuj", 10-04, 10-14): footage or a picture is NEVER shown twice; a gap gets maps, the film's
own pictures or AI-made ones ("AI only if the look allows", 10-04) instead, and the summary says how many. Measured
10-24 on 'The Man Who Sold the Eiffel Tower Twice' (q7mb, a 20-min real-only XEDIT film): 315 s of real clips for
1182 s of footage slots and a still pool of ONE photo — make_video's XEDIT real-stills block kept only the
real_stills.json picks that passed the exact-subject look (13 picks -> 4 not relevant -> 8 NO -> 1), while 33 more
pictures of the same subjects had passed that look (xedit/exact.json: 207 looked at, 34 YES) and AI images were off.
The planner showed the photo 38 times (196 s, pictures_again.json); plan.json still had it 8 times, 109 s.

What a gap gets, in this order (each picture once):
  real     the job's verified real photos that never reached the timeline's still pool (xedit/exact.json YES, a
           relevant pick, not the same photograph as one in the pool or in a photo scene), tied to their subject's
           sentences — free
  frame    a still of the film's own unused footage: a judged cut the footage step kept out only for its source's
           share (youtube/rejected/diversify.json), its middle frame — era-banned, flat and look-alike frames out — free
  map      a locator still of a place the sentence names AND the film's own map director geocoded (maps/moments.json)
           or a need names as its subject — never one it maps itself within 60 s; drawn in the film's map skin
  ai       a picture drawn for a concrete need by make_video.image_gen in the sentence's own decade and the film's
           grade — no names (people's, aliases), no faces, no documents or pages (they come out as gibberish), no
           editing words; tagged "Visual reconstruction" on a real-only look. ONLY where the run allows AI pictures
           (ai_policy): Options' AI images on (or look.gapfill.ai: true / FRONTIER_GAP_AI=force), an image key, not a
           3D film, and never on a channel that does not offer AI images
  ai_clip  such a picture animated, only when the style draws AI clips itself and not on a real-only look

When:
  stage 3  start() — the PRE-CHECK: the film that obviously cannot cover its footage slots gets its fills asked as ONE
           batch, side by side, in a background thread beside the graphics (at most 1 - FRONTIER_GAP_AI_RESERVE of
           the AI cap: the rest is kept for the plan's real holes)
  stage 4  for_plan() — the planner's dry run says where a picture is still missing and for how many seconds the
           fallback held there; ONE top-up batch for those moments (misses under 1.5 s are left), all within ONE
           FRONTIER_GAP_TIME_S budget (waiting for stage 3 included). Nothing to put in the pool at all: None — the
           planner as before (a picture may come back after the longest time off screen), never a frozen minute.

Bounds: FRONTIER_GAP_AI_MAX (80) drawn pictures per film (clips count too), FRONTIER_GAP_AI_RESERVE (0.25),
FRONTIER_GAP_MAPS_MAX (8), FRONTIER_GAP_FRAMES_MAX (24), FRONTIER_GAP_TIME_S (300), FRONTIER_GAP_TIME3_S (900, the
stage-3 batch beside the graphics; stopped when the plan is built from cache or by another path),
FRONTIER_GAP_WORKERS (6), FRONTIER_GAP_AI_CLIPS (2), FRONTIER_GAP_STILL_CAP_S (1..ASTRO_PHOTO_SLOT, default the slot).
FRONTIER_GAP_AI=0: nothing drawn; =force: drawn with Options' AI images off / on a real-only look too.
FRONTIER_GAP_AI_TAG (auto: on real-only looks; 1 always; 0 never). FRONTIER_GAP_FILL_NEW=0: the planner as before.

Files: <job>/gapfill/fills.json (every fill: kind, path, sentence(s), why), precheck.json, state.json (each batch:
asked, made, drawn, failed, seconds — opened when it starts), used.json (what the plan showed, what it still missed,
pictures that came back); pictures under gapfill/<id>/ (frames, maps), images/gapfill/<id>/ (drawn — the footage gate
treats them as AI), clips/gapfill/<id>/.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

KINDS = ("real", "photo", "frame", "map", "ai", "ai_clip")
RANK = {"real": 0.0, "photo": 0.5, "frame": 1.0, "map": 2.0, "ai": 3.0,
        "ai_clip": 3.0}                                                     # seconds of distance a kind gives away
# a fill's sentence start - the moment it is shown: the film's own pictures may come from the stretch just told (as
# its footage does), a locator and a drawn picture only from their own words (each was made for its sentence)
WINDOW = {"real": (-45.0, 6.0), "photo": (-30.0, 5.0), "frame": (-45.0, 6.0), "map": (-15.0, 4.0), "ai": (-12.0, 4.0),
          "ai_clip": (-12.0, 4.0)}
# the real plan's second chance, before any picture comes back: an unused fill whose sentence is a little further off
# (the timeline moved since the dry run asked for it) — never in the dry run, which asks for pictures where they belong
WINDOW_NEAR = {"real": (-60.0, 10.0), "photo": (-60.0, 10.0), "frame": (-60.0, 10.0), "map": (-20.0, 6.0), "ai": (-20.0, 6.0),
               "ai_clip": (-20.0, 6.0)}
MIN_MISS_S = 1.5                 # a moment the fallback held for less than this asks for nothing
MAP_NEAR_S = 60.0                # never a locator of a place the film's own map shows within this many seconds
MAP_SAME_KM = 150.0              # two point locators closer than this are the same map (Crillon and the Eiffel Tower)
# a locator shows a city, a country, a region — a building or a site on a 650-km map is its city's map again
MAP_KINDS_NOT = ("building", "site", "landmark", "street", "venue", "address", "house", "hotel", "monument", "prison",
                 "station", "square", "bridge", "tower", "museum", "palace", "church", "district", "neighborhood",
                 "neighbourhood", "park")

_LOCK = threading.RLock()
_RUNS: dict = {}                 # str(job) -> {"thread", "deadline", "stop"}: the stage-3 batch still running
_DEST_LOCKS: dict = {}           # str(dest) -> Lock: one draw per picture at a time (never paid twice)


def _int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, "") or default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def on() -> bool:
    """FRONTIER_GAP_FILL_NEW (default on: a picture shown twice breaks Robin's rule)."""
    return os.environ.get("FRONTIER_GAP_FILL_NEW", "1").strip() != "0"


def ai_max() -> int:
    return _int("FRONTIER_GAP_AI_MAX", 80)


def reserve() -> float:
    """FRONTIER_GAP_AI_RESERVE (0.25): the share of the AI cap the stage-3 batch leaves for the plan's real holes."""
    return min(1.0, max(0.0, _float("FRONTIER_GAP_AI_RESERVE", 0.25)))


def ai_budget(stage: str) -> int:
    """Drawn pictures a batch of this stage may reach in all (stage 3 keeps the reserve back)."""
    if str(stage) == "3":
        return int(math.floor(ai_max() * (1.0 - reserve())))
    return ai_max()


def maps_max() -> int:
    return _int("FRONTIER_GAP_MAPS_MAX", 8)


def frames_max() -> int:
    return _int("FRONTIER_GAP_FRAMES_MAX", 24)


def time_s() -> float:
    """FRONTIER_GAP_TIME_S (300): stage 4's ONE budget — the wait for the stage-3 batch and the top-up together."""
    return max(10.0, _float("FRONTIER_GAP_TIME_S", 300.0))


def time3_s() -> float:
    """FRONTIER_GAP_TIME3_S (900, never less than FRONTIER_GAP_TIME_S): the stage-3 batch runs beside the graphics
    (34 min on q7mb), so it may take longer — stage 4 waits for it within its own budget, then stops it."""
    return max(time_s(), _float("FRONTIER_GAP_TIME3_S", 900.0))


def workers() -> int:
    return max(1, _int("FRONTIER_GAP_WORKERS", 6))


def clips_max() -> int:
    return _int("FRONTIER_GAP_AI_CLIPS", 2)


def margin() -> float:
    """FRONTIER_GAP_MARGIN (0.15): the pre-check asks this much more than its estimate."""
    return max(0.0, _float("FRONTIER_GAP_MARGIN", 0.15))


def usd_per_image() -> float:
    return _float("FRONTIER_GAP_AI_USD", 0.02)       # ODHAD: kie nano-banana 4 credits; WaveSpeed / gpt-image ~0.04


def usd_per_clip() -> float:
    return _float("FRONTIER_GAP_CLIP_USD", 0.20)     # ODHAD: a kie still + a 5-s image-to-video clip


def still_cap(engine=None) -> float:
    """The longest a still slot of the plan may run: FRONTIER_GAP_STILL_CAP_S within 1 s .. ASTRO_PHOTO_SLOT (a photo
    slot is never longer than that anyway), else ASTRO_PHOTO_SLOT — the planner and the estimate use this one number."""
    slot = float(getattr(engine, "ASTRO_PHOTO_SLOT", 6.0) or 6.0)
    v = os.environ.get("FRONTIER_GAP_STILL_CAP_S", "").strip()
    try:
        cap = float(v) if v else slot
    except ValueError:
        cap = slot
    return max(1.0, min(slot, cap))


def _info(engine, style: str) -> dict:
    try:
        return (getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}
    except Exception:                                            # noqa: BLE001
        return {}


def _look_gap(engine, style: str) -> dict:
    g = (_info(engine, style).get("look") or {}).get("gapfill")
    return g if isinstance(g, dict) else {}


def _has_key(engine, name: str) -> bool:
    try:
        return bool(engine._has_key(name))
    except Exception:                                            # noqa: BLE001
        return bool(os.environ.get(name, "").strip())


def image_ready(engine) -> bool:
    """The image service make_video.image_gen would use has its key here (else image_gen sys.exit()s: a machine with
    no image key — a YouTube-only or real-only customer — must never lose its render to a gap picture)."""
    try:
        prov = str(engine._image_provider())
    except Exception:                                            # noqa: BLE001
        return False
    if prov == "custom":
        try:
            return bool(engine._custom_images_ready())
        except Exception:                                        # noqa: BLE001
            return False
    have = {"algrow": bool(getattr(engine, "ALGROW_API_KEY", "")), "wavespeed": _has_key(engine, "WAVESPEED_API_KEY"),
            "kie": bool(getattr(engine, "KIE_API_KEY", "")), "siray": _has_key(engine, "SIRAY_API_KEY")}
    return bool(have.get(prov))


def _feature(engine, key: str) -> bool:
    try:
        return bool(engine.feature(key))
    except Exception:                                            # noqa: BLE001
        return True


def _real_only(engine, style: str) -> bool:
    try:
        return bool(engine._real_only_look(style))
    except Exception:                                            # noqa: BLE001
        return False


def _threed(engine, style: str) -> bool:
    try:
        return bool(engine._threed_fills(style))
    except Exception:                                            # noqa: BLE001
        return False


def _offers_ai(engine, style: str) -> bool:
    """False for a channel whose features.offered leaves AI images out (the North Korea channels)."""
    f = _info(engine, style).get("features")
    off = f.get("offered") if isinstance(f, dict) else None
    return not (isinstance(off, list) and off and "ai_images" not in off)


def ai_policy(engine, style: str) -> tuple:
    """(draw?, why) — whether this run may draw gap pictures. Robin 10-04: "AI only if the look allows". Never: with
    FRONTIER_GAP_AI=0 or look.gapfill.ai false, on a 3D film, without an image key, on a channel that does not offer AI
    images (unless its look sets gapfill.ai: true). Otherwise only where the run draws AI pictures anyway — Options'
    AI images on and not a real-only look — unless look.gapfill.ai: true or FRONTIER_GAP_AI=force says so."""
    env = os.environ.get("FRONTIER_GAP_AI", "1").strip().lower()
    g = _look_gap(engine, style)
    if env == "0":
        return False, "FRONTIER_GAP_AI=0"
    if g.get("ai") is False:
        return False, "look.gapfill.ai: false"
    if _threed(engine, style):
        return False, "a 3D film (its 3D fills the footage slots)"
    if not image_ready(engine):
        return False, "no image service key on this machine"
    opted = g.get("ai") is True
    if not _offers_ai(engine, style) and not opted:
        return False, "this channel does not offer AI images"
    if opted:
        return True, "look.gapfill.ai: true"
    if env == "force":
        return True, "FRONTIER_GAP_AI=force"
    if not _feature(engine, "ai_images"):
        return False, "AI images are off in Options (look.gapfill.ai: true or FRONTIER_GAP_AI=force draws gap pictures)"
    if _real_only(engine, style):
        return False, "a real-only look (look.gapfill.ai: true or FRONTIER_GAP_AI=force draws gap pictures)"
    return True, "AI images on"


def ai_on(engine, style: str) -> bool:
    return bool(ai_policy(engine, style)[0])


def tag_on(engine, style: str) -> bool:
    """FRONTIER_GAP_AI_TAG: "auto" (default) — the reconstruction tag on drawn gap pictures of a real-only look (a
    picture that is not real, among real ones); 1 always; 0 never."""
    v = os.environ.get("FRONTIER_GAP_AI_TAG", "auto").strip().lower()
    if v in ("0", "off", "no"):
        return False
    if v in ("1", "on", "yes"):
        return True
    return _real_only(engine, style)


# ── real photos searched for a gap (look.gapfill.photos) ──────────────────────────────────────────────────────────
def photos_on(engine, style: str) -> bool:
    """look.gapfill.photos: true (DECLASSIFIED, boss 2026-11-11: shots and pages held 18-40 s where the film ran out) —
    a moment nothing fresh fits gets a REAL photograph of what its sentence names, searched for it then
    (photofx.source_photos: the channel's photo rule, Claude's pick), before a drawn picture and before anything holds.
    Off on every other look; FRONTIER_GAP_PHOTOS=0 turns it off here too."""
    return (_look_gap(engine, style).get("photos") is True
            and os.environ.get("FRONTIER_GAP_PHOTOS", "1").strip() != "0")


def photos_max(engine, style: str) -> int:
    """The most searched gap photos one film gets: FRONTIER_GAP_PHOTOS_MAX, else look.gapfill.photos_max (30)."""
    try:
        v = int(_look_gap(engine, style).get("photos_max") or 30)
    except (TypeError, ValueError):
        v = 30
    return _int("FRONTIER_GAP_PHOTOS_MAX", v)


def photos_per_subject(engine, style: str) -> int:
    """How many different photos of one person or thing the gaps may show (look.gapfill.photos_per_subject, 3)."""
    try:
        return max(1, int(_look_gap(engine, style).get("photos_per_subject") or 3))
    except (TypeError, ValueError):
        return 3


def library_on(engine, style: str) -> bool:
    """look.gapfill.library: true (GUNMETAL 2026-12-16) — the gaps take their photos from the film's own checked photo
    library (reallib.py: Wikimedia Commons by thing, not one search per sentence)."""
    return photos_on(engine, style) and _look_gap(engine, style).get("library") is True


def _library(engine, job, style: str, total: float = 0.0, log=print) -> dict:
    """reallib.build for this film; {} when it cannot be made — the searches per sentence then."""
    try:
        import photofx
        import reallib
        title = ""
        try:
            title = (Path(job) / "title.txt").read_text(encoding="utf-8").strip()
        except OSError:
            pass
        return reallib.build(engine, job, title, sentences(engine, job, total), photofx._stills_rule(engine),
                             seen=_scene_photos(job), log=log,
                             budget_s=float(_look_gap(engine, style).get("library_s") or 900))
    except (Exception, SystemExit) as e:                         # noqa: BLE001
        log(f"  photo library: not made ({type(e).__name__}: {str(e)[:120]}) — one search per sentence then")
        return {}


def photo_subject(sent: dict) -> tuple:
    """(subject, search) a real photo of this sentence is searched for: the person it is about, else its subject
    (the "illustrative of ...:" lead left out, at most 10 words); ("", "") when it names neither."""
    person = str(sent.get("person") or "").strip()
    if person:
        return person, person
    subj = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(sent.get("subject") or ""), flags=re.I).strip()
    subj = " ".join(subj.split()[:10])
    if subj.lower().strip(" .-") in ("none", "n/a", "na", "null", "nothing", "unknown", "no subject", ""):
        return "", ""                 # the planner's own "none" is no search: it found None, a town in Italy, nine times
    if re.match(r"(the )?(calendar|timeline|passage of time|time passing|years? (from|between|passing)|dates? (card|on screen)|title card|"
                r"text (card|on)|captions?\b|graphic\b|chart\b|numbers? (card|on|counting)|montage\b|transition\b)", subj, re.I):
        return "", ""                 # nothing a camera can see ("calendar years 1918 to 1941" found a stranger)
    return subj, subj


_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"}
_JOIN = {"of", "v", "v.", "vs", "vs.", "de", "the", "and", "&", "von", "van", "der", "den", "la", "le", "del", "da", "di", "al", "bin", "ibn"}


def _name_runs(text: str) -> list:
    """The proper-name runs of a subject line, in order: "Glomar Explorer recovery vehicle raising K-129 forward
    section, July 1974" -> ["Glomar Explorer", "K-129"] (months and lone short acronyms like "CIA" are not names to
    search a photo by)."""
    runs, cur = [], []
    for tok in re.findall(r"[\w'’.&\-]+|[,;:()/]", str(text or "")):
        t = tok.strip(".") if tok.lower() not in _JOIN else tok
        if not t or t in ",;:()/":                               # a comma ends a name: "Sun Shipbuilding, Chester"
            if cur:
                runs.append(cur)
            cur = []
            continue
        cap = bool(re.match(r"^[A-ZÀ-Þ]", t)) and t.lower() not in _MONTHS
        if cap or (cur and t.lower() in _JOIN):
            cur.append(t)
            continue
        if cur:
            runs.append(cur)
        cur = []
    if cur:
        runs.append(cur)
    out = []
    for r in runs:
        while r and r[-1].lower() in _JOIN:
            r = r[:-1]
        name = " ".join(r)
        if not name or (len(r) == 1 and re.fullmatch(r"[A-Z]{2,5}", name)):
            continue
        if name not in out:
            out.append(name)
    return out


def photo_queries(it: dict) -> list:
    """[(subject for the pick, search)] tried in turn until one finds a photo: a person by name (the pick told the
    story's year, so a portrait from decades later is turned down); a thing by its whole subject line, then by its
    proper names ("Glomar Explorer K-129"), then by the first of them ("Glomar Explorer") — a whole descriptive line
    ("... raising K-129 forward section, July 1974") found nothing in the Hughes test, 2026-11-11."""
    subj, query, year = it["subject"], it.get("query") or it["subject"], it.get("year") or ""
    if it.get("person"):
        # who they are in THIS story (the sentence's own subject line: "LA Times reporter, February 1975") goes to the
        # search and to the pick — by the bare name the Hughes test got William Farr the 19th-century statistician
        ctx = re.sub(r"^\s*" + re.escape(subj) + r"[\s,:;\-–—]*", "", str(it.get("context") or ""), flags=re.I).strip(" ,")
        who = f"{subj} — {ctx}" if ctx and ctx.lower() != subj.lower() else subj
        pick = f"{who}, as photographed around {year} (the time of this story)" if year else who
        out = []
        for q in (" ".join(f"{subj} {ctx}".split()[:8]) if ctx else "", query):
            if q and all(q.lower() != o[1].lower() for o in out):
                out.append((pick, q))
        return out
    out = [(subj, query)]
    # a one-word name alone ("Phillippi") is anybody's name: a search by names needs two words or a number ("K-129")
    runs = [r for r in _name_runs(subj) if len(r.split()) >= 2 or re.search(r"\d", r)]
    if runs:
        core = " ".join(" ".join(runs[:2]).split()[:6])
        for q in (core, runs[0]):
            if q and q.lower() != query.lower() and all(q != o[1] for o in out):
                out.append((q, q))
    return out


def _photo_failed(job) -> set:
    return set(_rj(gdir(job) / "photos" / "failed.json", []) or [])


def photo_items(engine, job, style: str, seq: list, have: list, stage: str = "4") -> tuple:
    """([photo items], [(sentence, v) left]) — one real photo asked for each (sentence, v) of `seq` that names a person
    or thing, at most photos_per_subject() of one subject (the ones `have` holds count) and photos_max() for the film;
    never a subject every search of which found nothing earlier in this film (gapfill/photos/failed.json)."""
    left_n = max(0, photos_max(engine, style) - sum(1 for r in have if r.get("kind") == "photo"))
    per = photos_per_subject(engine, style)
    failed = _photo_failed(job)
    # look.gapfill.photos_people_only (AGELESS, 2026-12-15): a web photo only of a real person; "person walking outdoors"
    # or "daily self care routine" found strangers from anywhere — such a moment is drawn instead (gapfill.ai)
    people_only = _look_gap(engine, style).get("photos_people_only") is True
    of_subj: dict = {}
    for r in have:
        if r.get("kind") == "photo" and r.get("slug"):
            of_subj[r["slug"]] = of_subj.get(r["slug"], 0) + 1
    items, rest = [], []
    for s, v in seq:
        subj, query = photo_subject(s)
        slug = _slug(subj) if subj else ""
        if people_only and not str(s.get("person") or "").strip():
            rest.append((s, v))
            continue
        if not subj or left_n <= 0 or of_subj.get(slug, 0) >= per or slug in failed:
            rest.append((s, v))
            continue
        k = of_subj.get(slug, 0)
        of_subj[slug] = k + 1
        left_n -= 1
        yr = re.search(r"\b(1[89]\d\d|20[0-2]\d)\b", f"{s.get('subject', '')} {s.get('need', '')} {s.get('text', '')}")
        ctx = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(s.get("subject") or ""), flags=re.I).strip()
        items.append({"kind": "photo", "id": f"g{s['w']:03d}_photo_{slug[:24]}_{k}", "w": s["w"], "ws": [s["w"]],
                      "context": ctx[:120],
                      "subject": subj, "query": query, "slug": slug, "n": per, "for": s["text"][:140],
                      "person": bool(str(s.get("person") or "").strip()), "year": yr.group(1) if yr else ""})
    return items, rest


# ── files ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def gdir(job) -> Path:
    return Path(job) / "gapfill"


def _rj(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _wj(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _tmp_for(dest: Path) -> Path:
    """A private file beside dest, of its type: a picture is written there and moved over dest when whole."""
    return dest.with_name(f".{dest.stem}.{os.getpid()}.{threading.get_ident()}.part{dest.suffix}")


def _whole(path) -> bool:
    """A finished picture / clip: there, over 1000 bytes, and (a picture) one PIL reads to its end — a half-written jpg
    left by a killed run is never "kept from before"."""
    p = Path(str(path))
    try:
        if not p.exists() or p.stat().st_size <= 1000:
            return False
    except OSError:
        return False
    if p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        return True
    try:
        from PIL import Image
        with Image.open(p) as im:
            im.load()
        return True
    except Exception:                                            # noqa: BLE001 - truncated / not a picture
        return False


def _dest_lock(dest: Path) -> threading.Lock:
    with _LOCK:
        return _DEST_LOCKS.setdefault(str(dest), threading.Lock())


def fills(job) -> list:
    """Every fill made for this job whose file is still there."""
    rows = _rj(gdir(job) / "fills.json", [])
    return [r for r in rows if isinstance(r, dict) and r.get("path") and Path(str(r["path"])).exists()]


def _add(job, rows: list) -> None:
    if not rows:
        return
    with _LOCK:
        old = [r for r in _rj(gdir(job) / "fills.json", []) if isinstance(r, dict)]
        ids = {r.get("id") for r in rows}
        _wj(gdir(job) / "fills.json", [r for r in old if r.get("id") not in ids] + list(rows))


def state(job) -> dict:
    st = _rj(gdir(job) / "state.json", {})
    return st if isinstance(st, dict) else {}


def _open_batch(job, rec: dict) -> int:
    """A batch is on record from its start (a run killed mid-batch still shows what it began)."""
    with _LOCK:
        st = state(job)
        st.setdefault("batches", []).append(dict(rec, running=True))
        n = len(st["batches"])
        st["batches"][-1]["n"] = n
        _wj(gdir(job) / "state.json", st)
        return n


def _close_batch(job, n: int, rec: dict) -> None:
    with _LOCK:
        st = state(job)
        bs = st.setdefault("batches", [])
        while len(bs) < n:
            bs.append({})
        bs[n - 1] = dict(rec, n=n)
        _wj(gdir(job) / "state.json", st)


def _bump_drawn(job, n: int, kind: str) -> None:
    """One more drawn picture started in batch n — counted at once, whatever happens to the batch after."""
    with _LOCK:
        st = state(job)
        bs = st.setdefault("batches", [])
        if 0 < n <= len(bs):
            b = bs[n - 1]
            b["drawn"] = int(b.get("drawn") or 0) + 1
            if kind == "ai_clip":
                b["clips"] = int(b.get("clips") or 0) + 1
            _wj(gdir(job) / "state.json", st)


def _no_ai(job, why: str) -> None:
    """The image service said no (an empty wallet, no service at all): this job draws no more — stage 4 neither."""
    with _LOCK:
        st = state(job)
        if not st.get("no_ai"):
            st["no_ai"] = str(why)[:200]
            _wj(gdir(job) / "state.json", st)


def drawn(job) -> int:
    """Drawn pictures this job has started (every batch; a clip counts once; one already on disk is free) — what the
    AI cap counts and the cost is reckoned on: a picture still drawing when its batch stopped is counted too."""
    return sum(int(b.get("drawn") or 0) for b in state(job).get("batches") or [])


def cost(job) -> float:
    """ODHAD of what this job's gap pictures cost: drawn stills x FRONTIER_GAP_AI_USD + clips x FRONTIER_GAP_CLIP_USD."""
    bs = state(job).get("batches") or []
    clips = sum(int(b.get("clips") or 0) for b in bs)
    return round((drawn(job) - clips) * usd_per_image() + clips * usd_per_clip(), 2)


def _ai_dest(job, it: dict) -> Path:
    if it["kind"] == "ai_clip":
        return Path(job) / "clips" / "gapfill" / it["id"] / f"{it['id']}.mp4"
    return Path(job) / "images" / "gapfill" / it["id"] / f"{it['id']}.jpg"


def is_fill(path) -> bool:
    """A picture this module made (xedit.stills offers it like an era-checked picture of the film)."""
    parts = Path(str(path)).parts
    return "gapfill" in parts


def pool_rows(job) -> list:
    """[(sentence w, path)] the new still fills (frames, maps, drawn) — for xedit.stills' picture pool (the real ones
    are in it already)."""
    out = []
    for r in fills(job):
        if r.get("kind") in ("frame", "map", "ai"):
            for w in r.get("ws") or [r.get("w", -1)]:
                out.append((int(w if w is not None else -1), str(r["path"])))
    return out


# ── the film's sentences ─────────────────────────────────────────────────────────────────────────────────────────────
def sentences(engine, job, total: float = 0.0) -> list:
    """[{w, t0, t1, text, need, subject, person, mode}] — youtube/needs.json on the voice (make_video._beat_spans, else
    needs' own clock scaled to `total`), in time order."""
    job = Path(job)
    needs = [n for n in (_rj(job / "youtube" / "needs.json", []) or []) if isinstance(n, dict)]
    spans = {}
    try:
        spans = {int(k): (float(v[0]), float(v[1])) for k, v in ((engine._beat_spans(job) or {}).items())}
    except Exception:                                            # noqa: BLE001 - needs' own clock then
        spans = {}
    runtime = max([float(n.get("t") or 0) + float(n.get("dur") or 0) for n in needs] or [0.0])
    k = (float(total) / runtime) if total and runtime > 0 and not spans else 1.0
    out = []
    for n in needs:
        w = int(n.get("w") or 0)
        if w in spans:
            t0, t1 = spans[w]
        else:
            t0 = float(n.get("t") or 0) * k
            t1 = t0 + float(n.get("dur") or 0) * k
        out.append({"w": w, "t0": round(t0, 2), "t1": round(max(t1, t0 + 0.5), 2), "text": str(n.get("text") or ""),
                    "need": str(n.get("need") or ""), "subject": str(n.get("subject") or ""),
                    "person": str(n.get("person") or "").strip(), "mode": str(n.get("mode") or "")})
    return sorted(out, key=lambda s: (s["t0"], s["w"]))


def _people(job) -> list:
    names = []
    for n in _rj(Path(job) / "youtube" / "needs.json", []) or []:
        p = str((n or {}).get("person") or "").strip() if isinstance(n, dict) else ""
        if p and p not in names:
            names.append(p)
    return names


def _union(spans: list) -> list:
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def uncovered(job, sents: list, windows: list) -> list:
    """The sentences with nothing of their own: no clip cut for them (youtube/clips.json), no real still
    (real_stills.json), and not mostly under a scene."""
    job = Path(job)
    have = set()
    for f in (job / "youtube" / "clips.json", job / "real_stills.json"):
        for r in _rj(f, []) or []:
            if isinstance(r, dict) and r.get("path") and Path(str(r["path"])).exists():
                try:
                    have.add(int(r.get("w")))
                except (TypeError, ValueError):
                    pass
    out = []
    for s in sents:
        if s["w"] in have:
            continue
        ln = max(0.1, s["t1"] - s["t0"])
        under = sum(max(0.0, min(b, s["t1"]) - max(a, s["t0"])) for a, b in windows)
        if under / ln < 0.5:
            out.append(s)
    return out


def _spread(items: list, n: int) -> list:
    """n of items, evenly spaced (all of them when there are no more)."""
    if n >= len(items):
        return list(items)
    if n <= 0:
        return []
    step = len(items) / float(n)
    return [items[min(len(items) - 1, int(i * step + step / 2))] for i in range(n)]


# ── how short the film is ────────────────────────────────────────────────────────────────────────────────────────────
def estimate(engine, job, total: float, scene_s: float, photos: list, ai_clips: list, pexels_clips: list,
             real_fills: int = 0) -> dict:
    """{slot_s, pool_s, short_s, need_n}: the seconds the scenes leave for footage against what can surely cover
    them without anything twice — every real clip once at its own length (a slowed shot or a held scene is the
    fallback, not the plan), every still and AI / stock clip once, a verified real photo that only fits near its
    subject's sentences at half a still. need_n: still-caps of the shortfall, FRONTIER_GAP_MARGIN more. (q7mb, 10-24:
    315 s of clips + 1 photo against ~830 s of slots; the plan's dry run then wanted ~70 pictures.)"""
    cap = still_cap(engine)
    yt_len = {}
    try:
        yt_len = engine._footage_seconds(Path(job)) or {}
    except Exception:                                            # noqa: BLE001
        yt_len = {}
    slot_cap = float(getattr(engine, "YT_SLOT_MAX", 7.0) or 7.0)
    vslot = float(getattr(engine, "ASTRO_VIDEO_SLOT", 5.5) or 5.5)
    real_s = sum(min(slot_cap, float(yt_len[Path(str(c)).name])) for c in pexels_clips
                 if Path(str(c)).name in yt_len)
    other_clips = sum(1 for c in pexels_clips if Path(str(c)).name not in yt_len) + len(ai_clips or [])
    stills = len([p for p in photos or [] if p])
    slot_s = max(0.0, float(total) - float(scene_s))
    pool_s = real_s + other_clips * vslot + stills * cap + int(real_fills) * cap * 0.5
    short = max(0.0, slot_s - pool_s)
    return {"slot_s": round(slot_s, 1), "pool_s": round(pool_s, 1), "real_s": round(real_s, 1), "stills": stills,
            "real_fills": int(real_fills), "scene_s": round(float(scene_s), 1), "short_s": round(short, 1),
            "need_n": int(math.ceil(short * (1.0 + margin()) / cap)) if short > 0.5 else 0}


def scene_plan(engine, job, style: str, total: float) -> tuple:
    """(seconds, [(t0, t1)]) the scenes will likely take (stage 3, before they are drawn): the least of the director's
    first plan (director.before_short.json), its plan now, and the look's pacing.scene_share_body of the film — a
    director plans more scenes than reach the timeline (q7mb: 588 s planned, 274 s in its first plan, 173 s on the
    timeline). The windows are that plan's ([] when the share is the least: where they fall is not known)."""
    best = None
    for name in ("director.before_short.json", "director.json"):
        d = _rj(Path(job) / name, None)
        if d is None:
            continue
        spans = []
        for sc in (d.get("scenes") if isinstance(d, dict) else d) or []:
            try:
                a, b = float(sc.get("t") or 0), min(float(sc.get("end") or 0), float(total))
            except (TypeError, ValueError, AttributeError):
                continue
            if b > a:
                spans.append((a, b))
        spans = _union(spans)
        secs = sum(b - a for a, b in spans)
        if best is None or secs < best[0]:
            best = (secs, spans)
    info = _info(engine, style)
    pace = info.get("pacing") or (info.get("look") or {}).get("pacing") or {}
    try:
        share = float(pace.get("scene_share_body") or 0.42)
    except (TypeError, ValueError, AttributeError):
        share = 0.42
    if best is None or float(total) * share < best[0]:
        best = (float(total) * share, [])
    return max(0.0, best[0]), best[1]


# ── the material ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()).strip("_")[:40] or "subject"


def _subject_ws(job) -> dict:
    """{real_stills folder: [sentence w]} — the slug make_video._real_stills gives each subject (its person, else
    its subject), and every sentence that names it."""
    out: dict = {}
    for n in _rj(Path(job) / "youtube" / "needs.json", []) or []:
        if not isinstance(n, dict):
            continue
        person = str(n.get("person") or "").strip()
        subj = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(n.get("subject") or ""), flags=re.I).strip()
        for key in {person, subj} - {""}:
            out.setdefault(_slug(key), []).append(int(n.get("w") or 0))
    for r in _rj(Path(job) / "real_stills.json", []) or []:
        if isinstance(r, dict) and r.get("path"):
            folder = _folder(r["path"])
            try:
                out.setdefault(folder, []).append(int(r.get("w")))
            except (TypeError, ValueError):
                pass
    return {k: sorted(set(v)) for k, v in out.items()}


def _subject_keys(job) -> dict:
    """{real_stills folder: {key word}} — the distinctive Capitalised words of the subject that folder was searched
    for ("Paris street scenes and Eiffel Tower, May 1925" -> paris, eiffel; "Hôtel de Crillon suite and Place de la
    Concorde" -> crillon, concorde): a photo of it also fits a sentence that names one of them."""
    out: dict = {}
    for n in _rj(Path(job) / "youtube" / "needs.json", []) or []:
        if not isinstance(n, dict) or str(n.get("person") or "").strip():
            continue                                             # a person's photos: their own sentences only
        subj = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(n.get("subject") or ""), flags=re.I).strip()
        if not subj:
            continue
        keys = {w.lower() for w in re.findall(r"\b[A-ZÀ-Þ][\w'’\-]{3,}", subj)
                if w.lower() not in _LANDMARK and w.lower() not in _KEEP_CAPS and w.lower() not in _NOT_PLACE}
        if keys:
            out.setdefault(_slug(subj), set()).update(keys)
    return out


def _named_ws(job, keys: set) -> list:
    """Every sentence whose words, need or subject name one of `keys`."""
    if not keys:
        return []
    rx = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in sorted(keys)) + r")\b", re.I)
    out = []
    for n in _rj(Path(job) / "youtube" / "needs.json", []) or []:
        if isinstance(n, dict) and rx.search(" ".join(str(n.get(k) or "") for k in ("text", "need", "subject"))):
            out.append(int(n.get("w") or 0))
    return out


def _folder(path) -> str:
    p = Path(str(path)).parent
    return p.parent.name if p.name in ("bing", "cand", "cut", "more") else p.name


def _scene_photos(job) -> list:
    """Every photo the film's photo scenes picked (photofx/m*/pick.json, photos.json) — on the timeline as a scene or
    offered by the planner as a spare: a gap still must never be the same photograph."""
    out = []
    for f in sorted(Path(job).glob("photofx/m*/pick.json")) + sorted(Path(job).glob("photofx/m*/photos.json")):
        d = _rj(f, {})
        if not isinstance(d, dict):
            continue
        for p in [d.get("photo")] + [x.get("photo") for x in (d.get("picks") or []) if isinstance(x, dict)]:
            if p and Path(str(p)).exists() and str(p) not in out:
                out.append(str(p))
    return out


def real_rows(job, photos: list) -> list:
    """kind "real": the verified real stills (xedit/exact.json YES, a relevant pick) the still pool does not hold,
    one per photograph — never the same photograph as one in the pool or in a photo scene — each tied to its
    subject's sentences (one tied to none is never placed)."""
    job = Path(job)
    ex = _rj(job / "xedit" / "exact.json", {})
    if not isinstance(ex, dict):
        return []
    try:
        from xedit import stills as XS
        rel, same = XS.relevant_pick, XS._same
    except Exception:                                            # noqa: BLE001
        rel, same = (lambda p: True), (lambda a, b: a == b)
    ws_of = _subject_ws(job)
    keys_of = _subject_keys(job)
    named: dict = {}
    kept = [str(p) for p in photos or [] if p]
    scenes = _scene_photos(job)
    out = []
    for p in sorted(str(k) for k, v in ex.items() if v is True):
        if p in kept or p in scenes or not Path(p).exists():
            continue
        f = _folder(p)
        if f not in named:                                       # its subject's sentences, and every one naming it
            named[f] = sorted(set(ws_of.get(f) or []) | set(_named_ws(job, keys_of.get(f) or set())))
        ws = named[f]
        if not ws:
            continue
        try:
            if not rel(p) or any(same(p, q) for q in kept + scenes):
                continue
        except Exception:                                        # noqa: BLE001 - unchecked: left out
            continue
        kept.append(p)
        out.append({"id": "r_" + hashlib.md5(p.encode()).hexdigest()[:10], "kind": "real", "path": p, "ws": ws,
                    "w": ws[0], "why": f"verified real photo of '{_folder(p)}' that the still pool did not hold",
                    "batch": 0})
    return out


def frame_candidates(job) -> list:
    """[(w, clip)] judged cuts the footage step kept out only for their source's share — another moment of the film's
    own footage, never shown — not era-banned."""
    job = Path(job)
    rej = job / "youtube" / "rejected"
    why = _rj(rej / "diversify.json", {})
    banned = set((_rj(job / "xedit" / "era_banned.json", {}) or {}).keys())
    out = []
    for name, reason in (why.items() if isinstance(why, dict) else []):
        m = re.match(r"yt_(\d{3})_\d+\.mp4$", str(name))
        p = rej / str(name)
        if m and str(reason).startswith("over its source") and p.exists() and str(p) not in banned:
            out.append((int(m.group(1)), str(p)))
    return sorted(out)


_SHOWN_H: dict = {}


def _clip_hash(path: str, dest: Path):
    from xedit import framegate as FG
    if _grab(path, dest, 0.5):
        return FG._dhash(dest)
    return None


def _grab(clip: str, dest: Path, at: float) -> bool:
    import subprocess
    try:
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                  "default=nw=1:nk=1", str(clip)], capture_output=True, text=True,
                                 timeout=60).stdout.strip() or 0)
    except (subprocess.SubprocessError, ValueError, OSError):
        d = 0.0
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_for(dest)
    try:
        subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, d * at):.2f}", "-i",
                        str(clip), "-frames:v", "1", "-q:v", "2", str(tmp)], capture_output=True, timeout=120)
    except (subprocess.SubprocessError, OSError):
        return False
    if not _whole(tmp):
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    os.replace(tmp, dest)
    return True


def _shown_hashes(job) -> list:
    """dhash of the middle frame of every clip the film may show (youtube/clips.json) — a frame like one of them
    would be that shot again."""
    key = str(Path(job))
    with _LOCK:
        if key in _SHOWN_H:
            return _SHOWN_H[key]
    import tempfile
    hs = []
    with tempfile.TemporaryDirectory(prefix="gapfill_h_") as td:
        for k, r in enumerate(_rj(Path(job) / "youtube" / "clips.json", []) or []):
            if isinstance(r, dict) and r.get("path") and Path(str(r["path"])).exists():
                h = _clip_hash(str(r["path"]), Path(td) / f"{k:04d}.jpg")
                if h is not None:
                    hs.append(h)
    with _LOCK:
        _SHOWN_H[key] = hs
    return hs


def make_frame(job, it: dict) -> dict:
    from xedit import framegate as FG
    dest = gdir(job) / it["id"] / f"{it['id']}.jpg"
    with _dest_lock(dest):
        if not _whole(dest) and not _grab(it["clip"], dest, 0.5):
            raise RuntimeError("no frame")
    if FG.is_empty(dest):
        raise RuntimeError("a flat / dark frame")
    h = FG._dhash(dest)
    if any(bin(h ^ h2).count("1") <= 10 for h2 in _shown_hashes(job)):
        raise RuntimeError("looks like a shot the film shows")
    return {"path": str(dest), "why": f"a moment of {Path(it['clip']).name} (kept out for its source's share)"}


_PHOTO_SEM = threading.Semaphore(2)     # photo searches at once (each may open a browser for Bing)
_CLAIMED: dict = {}                     # str(job) -> source photos a gap photo already took (this run)


def _fit169(src: Path, dest: Path, closer: float = 0.0, ground: str = "") -> None:
    """The photo as a 1920x1080 still: a 16:9-ish photo as it is, a narrower one whole at full height on a blurred,
    darkened copy of itself (as make_video._pillar_stills) — a portrait is never cropped to its chin. `closer`: that
    share cut away (a photo of the library shown a second time), more from below than above. `ground` (look.gapfill.ground,
    GUNMETAL, the boss 2026-12-17): a sheet in assets/kits/frames the narrower photo lies on instead, with a soft shadow; every
    second 3:2 photo still fills the frame. The photo's place on the sheet goes to <dest>.box.json (make_video._reframe_photo)."""
    from PIL import Image, ImageEnhance, ImageFilter
    im = Image.open(src).convert("RGB")
    if closer > 0 and min(im.size) >= 700:
        cw, ch = im.width * min(closer, 0.4), im.height * min(closer, 0.4)
        im = im.crop((int(cw / 2), int(ch * 0.35), int(im.width - cw / 2), int(im.height - ch * 0.65)))
    w, h = im.size
    if min(w, h) < 360:
        raise RuntimeError(f"only {w}x{h}")
    W, H = 1920, 1080
    sheet = Path(__file__).resolve().parent / "assets" / "kits" / "frames" / Path(ground).name if ground else None
    side = dest.with_suffix(".box.json")
    side.unlink(missing_ok=True)
    if sheet is not None and sheet.exists() and 1.42 <= w / max(1, h) < 1.6 and sum(Path(src).name.encode()) % 2:
        ch = int(w * 9 / 16)                                     # trimmed a little, it fills the frame
        out = im.crop((0, int((h - ch) * 0.4), w, int((h - ch) * 0.4) + ch))
    elif w / max(1, h) >= 1.6:
        out = im
    elif sheet is not None and sheet.exists():
        out = Image.open(sheet).convert("RGB").resize((W, H), Image.LANCZOS)
        f = min(H / h, W / w, 2.0)                               # a small scan stays small enough to look sharp
        fg = im.resize((max(1, int(w * f)), max(1, int(h * f))), Image.LANCZOS)
        x, y = (W - fg.width) // 2, (H - fg.height) // 2
        shade = Image.new("L", (W, H), 0)
        shade.paste(150, (x - 6, y + 6, x + fg.width + 6, y + fg.height + 16))
        out.paste(Image.new("RGB", (W, H), (52, 38, 18)), (0, 0), shade.filter(ImageFilter.GaussianBlur(26)))
        out.paste(fg, (x, y))
        side.parent.mkdir(parents=True, exist_ok=True)
        side.write_text(json.dumps([x, y, fg.width, fg.height]), encoding="utf-8")
    else:
        k = max(W / w, H / h)
        bg = im.resize((int(w * k) + 1, int(h * k) + 1), Image.LANCZOS)
        bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
        out = ImageEnhance.Brightness(bg.filter(ImageFilter.GaussianBlur(40))).enhance(0.8)
        f = min(H / h, W / w)
        fg = im.resize((max(1, int(w * f)), max(1, int(h * f))), Image.LANCZOS)
        out.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_for(dest)
    out.save(tmp, "JPEG", quality=93)
    os.replace(tmp, dest)


def make_photo(engine, job, style: str, it: dict) -> dict:
    """kind "photo": a real photograph of it["subject"] (photofx.source_photos — the channel's photo rule, Claude's
    pick — cached per subject in gapfill/photos/<subject>/), never one a photo scene of the film picked or one another
    gap photo took, as gapfill/<id>/<id>.jpg."""
    import photofx
    job = Path(job)
    dest = gdir(job) / it["id"] / f"{it['id']}.jpg"
    if _whole(dest):
        return {"path": str(dest), "src": it.get("src") or "", "why": f"real photo of {it['subject'][:60]}"}
    if it.get("lib"):                                            # already found and looked at (reallib.py)
        _fit169(Path(it["src"]), dest, closer=0.14 * int(it.get("again") or 0), ground=str(_look_gap(engine, style).get("ground") or ""))
        return {"path": str(dest), "src": it["src"], "why": f"real photo of {it['subject'][:60]}: {str(it.get('shows') or '')[:60]}"}
    base = gdir(job) / "photos" / it["slug"]
    scenes = _scene_photos(job)
    try:
        from xedit import stills as XS
        same = XS._same
    except Exception:                                            # noqa: BLE001
        same = (lambda a, b: a == b)
    src, found, errs = None, 0, []
    with _dest_lock(base):
        for k, (subj, query) in enumerate(photo_queries(it)):    # the whole subject first, then its names
            folder = base / f"q_{_slug(query)[:30]}"          # one cache per search: never one search over another
            try:
                with _PHOTO_SEM:
                    picks = photofx.source_photos(engine, subj, query, folder, n=max(1, int(it.get("n") or 3)))
            except (Exception, SystemExit) as e:                 # noqa: BLE001 - the next search then
                errs.append(f"{query[:40]!r}: {str(e)[:60]}")
                continue
            cands = [str(p["photo"]) for p in picks or [] if isinstance(p, dict) and p.get("photo")
                     and Path(str(p["photo"])).exists()]
            found += len(cands)
            # checked and claimed in one go: two subjects' searches often find the same photograph (Hughes, 11-11: one
            # Glomar Explorer picture came back as "recovery" and as "under construction", four times in 70 s)
            with _LOCK:
                taken = _CLAIMED.setdefault(str(job), set())
                taken |= {str(r.get("src")) for r in fills(job) if r.get("kind") == "photo" and r.get("src")}
                for c in cands:
                    if c in taken:
                        continue
                    try:
                        if any(same(c, q) for q in list(taken) + scenes):
                            continue
                    except Exception:                            # noqa: BLE001 - unchecked: still a new photo
                        pass
                    src = c
                    taken.add(c)
                    break
            if src is not None:
                break
        if src is None:
            if not found:                                        # nothing at all by any search: not asked again
                try:
                    with _LOCK:
                        bad = sorted(_photo_failed(job) | {it["slug"]})
                        _wj(gdir(job) / "photos" / "failed.json", bad)
                except OSError:
                    pass
            raise RuntimeError(f"no new real photo of {it['subject'][:40]!r} ({found} found"
                               + (f"; {'; '.join(errs)[:160]}" if errs else "") + ")")
    try:
        _fit169(Path(src), dest, ground=str(_look_gap(engine, style).get("ground") or ""))
    except Exception:
        with _LOCK:
            _CLAIMED.get(str(job), set()).discard(src)
        raise
    return {"path": str(dest), "src": src, "why": f"real photo of {it['subject'][:60]}"}


# ── maps: a place the sentence names, as a locator still in the film's own map skin ─────────────────────────────────
_PLACE = re.compile(r"\b([A-Z][\w'’\-]+(?:\s+(?:(?:de|of|la|le|les|von|van|del|du|des|am|upon|the|et)\s+){0,2}"
                    r"[A-Z][\w'’\-]+){0,3})")
_NOT_PLACE = {"the", "he", "she", "it", "they", "his", "her", "in", "on", "at", "by", "for", "and", "but", "a", "an",
              "may", "march", "april", "june", "july", "august", "january", "february", "september", "october",
              "november", "december", "monday", "sunday", "count", "mr", "mrs", "sir", "this", "that", "then"}
_PREP = re.compile(r"\b(?:in|at|to|from|near|into|across|outside|inside|of|toward|towards|through|via|around|"
                   r"over|for)\s*$", re.I)


def known_places(engine, job) -> dict:
    """{folded name: {"name", "target", "at": [seconds the film's own map shows it]}} — the places a gap locator may
    show: every place the film's map director geocoded in context (maps/moments.json: its own lat / lon resolved by
    maps.resolve — never a gazetteer guess from one word: "San Francisco Bay" -> Bay, Somalia), and a need's subject
    that IS a place by its exact name (a country, a state / region, a capital or a city of 250 000+)."""
    try:
        import maps
        if not maps.installed():
            return {}
    except Exception:                                            # noqa: BLE001
        return {}
    job = Path(job)
    out: dict = {}
    for m in _rj(job / "maps" / "moments.json", []) or []:
        if not isinstance(m, dict):
            continue
        at = m.get("at_s")
        for pl in m.get("places") or []:
            if not isinstance(pl, dict) or pl.get("lat") is None or pl.get("lon") is None:
                continue
            try:
                tgt = maps.resolve(pl)
            except Exception:                                    # noqa: BLE001
                tgt = None
            if not tgt or not tgt.get("frame"):
                continue
            label = str(pl.get("label") or pl.get("name") or tgt.get("name") or "")
            typ = str(pl.get("type") or "").lower()
            for n in [pl.get("name"), pl.get("label")] + list(pl.get("names") or []):
                k = maps._fold(n)
                if not k or k in _NOT_PLACE:
                    continue
                rec = out.setdefault(k, {"name": label, "target": tgt, "at": [], "from": "moments", "type": typ})
                if at is not None:
                    try:
                        rec["at"].append(float(at))
                    except (TypeError, ValueError):
                        pass
    for n in _rj(job / "youtube" / "needs.json", []) or []:
        if not isinstance(n, dict):
            continue
        subj = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(n.get("subject") or ""), flags=re.I)
        for piece in subj.split(","):
            piece = re.sub(r"\b\d{3,4}s?\b", " ", piece).strip(" .;:-")
            k = maps._fold(piece)
            if not k or k in out or k in _NOT_PLACE or len(k) < 4:
                continue
            hit = _gaz_exact(maps, k, piece)
            if hit:
                out[k] = {"name": piece, "target": hit, "at": [], "from": "subject"}
    return out


def _gaz_exact(maps, key: str, name: str):
    """The gazetteer's own feature for an exact primary name: a country, a state / region, a capital or a city of
    250 000+ (None for anything less sure)."""
    for kind in ("countries", "admin1", "cities"):
        for rec, primary in maps._index(kind).get(key, []):
            if not primary and kind != "countries":
                continue
            if kind == "cities" and not (rec.get("cap") or (rec.get("pop") or 0) >= 250000):
                continue
            tgt = maps._target(kind, rec, name)
            if tgt and tgt.get("frame"):
                return tgt
    return None


def places(text: str, people: list, known: dict = None) -> list:
    """[(name, target)] — see _places."""
    return [(n, t) for n, t, _r in _places(text, people, known)]


def _places(text: str, people: list, known: dict = None) -> list:
    """[(name, target, known record)] places a sentence names that a locator may show: only names in `known` (known_places), the
    longest first — once a run of words names a place none of its parts is tried ("ADX Florence" is not Florence) —
    never a word of a person's name, and a place known only from a need's subject by one word only after "in", "at",
    "to", "from" ... ("Nice work", "Jackson won", "Columbus reached" name no place)."""
    if known is None:
        return []
    try:
        import maps
        fold = maps._fold
    except Exception:                                            # noqa: BLE001
        def fold(s):
            return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()
    banned = {w.lower() for p in people for w in re.findall(r"[\w'’\-]+", p)}
    out, seen = [], set()
    text = str(text or "")
    for m in _PLACE.finditer(text):
        words = m.group(1).split()
        used = [False] * len(words)
        for k in range(len(words), 0, -1):                       # the longest name first: "Place de la Concorde"
            for i in range(0, len(words) - k + 1):
                if any(used[i:i + k]):
                    continue
                name = " ".join(words[i:i + k]).strip("'’")
                low = fold(name)
                if not low or low in _NOT_PLACE or any(w.lower().strip("'’") in banned for w in name.split()):
                    continue
                rec = known.get(low)
                if not rec:
                    continue
                if rec.get("from") != "moments" and k == 1:
                    before = text[:m.start(1)] + " ".join(words[:i])
                    if not _PREP.search(before.rstrip(" ,")):
                        continue
                for j in range(i, i + k):
                    used[j] = True
                if low in seen:
                    continue
                seen.add(low)
                out.append((rec.get("name") or name, rec["target"], rec))
    return out


def _css(c, default=(0, 0, 0, 255)):
    """A CSS colour ("#abc", "#aabbcc", "rgb(...)", "rgba(...)") as an RGBA tuple; default for anything else."""
    s = str(c or "").strip()
    try:
        if s.startswith("#"):
            h = s[1:]
            if len(h) in (3, 4):
                h = "".join(x * 2 for x in h)
            if len(h) == 6:
                return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
            if len(h) == 8:
                return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4, 6))
        m = re.match(r"rgba?\(([^)]*)\)", s)
        if m:
            v = [x.strip() for x in m.group(1).split(",")]
            a = float(v[3]) if len(v) > 3 else 1.0
            return (int(float(v[0])), int(float(v[1])), int(float(v[2])), int(round(255 * max(0.0, min(1.0, a)))))
    except (ValueError, IndexError):
        pass
    return default


def _font_file(css: str, size: int, italic: bool = False):
    """A font of the CSS stack ("'EB Garamond Italic','EB Garamond',Georgia,serif") from assets/fonts, else the
    film's serif default."""
    from PIL import ImageFont
    here = Path(__file__).resolve().parent / "assets" / "fonts"
    files = sorted(here.glob("*.ttf")) if here.exists() else []
    norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())
    for fam in str(css or "").split(","):
        f = norm(fam.strip(" '\""))
        if not f or f in ("serif", "sansserif", "georgia", "cursive", "monospace"):
            continue
        want_it = italic or f.endswith("italic")
        base = f[:-6] if f.endswith("italic") else f
        cands = [p for p in files if norm(p.stem).startswith(base)]
        cands.sort(key=lambda p: (("italic" in norm(p.stem)) != want_it,
                                  not any(x in norm(p.stem) for x in ("semibold", "regular", "medium")) and
                                  norm(p.stem) != base, len(p.stem)))
        for p in cands:
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                continue
    return _font(size)


def _tone(im, grade: str, era_year: int):
    from PIL import Image, ImageOps
    g = str(grade or "").lower()
    if "sepia" in g or (era_year and era_year < 1940 and not g):
        return ImageOps.colorize(ImageOps.grayscale(im), "#231a12", "#eadfc6").convert("RGB")
    if any(x in g for x in ("mono", "noir", "bw", "black")):
        return ImageOps.grayscale(im).convert("RGB")
    if "bleach" in g or "desat" in g:
        return Image.blend(im.convert("RGB"), ImageOps.grayscale(im).convert("RGB"), 0.55)
    return im.convert("RGB")


def _font(size: int):
    from PIL import ImageFont
    here = Path(__file__).resolve().parent / "assets" / "fonts"
    for name in ("EB-Garamond.ttf", "PlayfairDisplay.ttf", "Lora.ttf", "Gelasio-MediumItalic.ttf"):
        try:
            return ImageFont.truetype(str(here / name), size)
        except OSError:
            continue
    return ImageFont.load_default()


def map_look(engine, job, style: str) -> dict:
    """{skin, pal, label_font} — the map skin THIS film's maps are drawn in (one map skin per video): the skin its
    own map scenes used (maps/map_*.json), else the look's maps settings (STYLE_INFO, else the job's auto_style.json),
    with the look's colour overrides; {} when none is known (the relief locator, toned to the grade)."""
    try:
        import maps
    except Exception:                                            # noqa: BLE001
        return {}
    job = Path(job)
    skin, colors = None, {}
    for f in sorted(job.glob("maps/map_*.json")):
        d = _rj(f, {})
        if isinstance(d, dict) and d.get("skin") in getattr(maps, "SKINS", {}):
            skin, colors = d["skin"], dict(d.get("colors") or {})
            break
    cfg = {}
    for src in (((_info(engine, style).get("look") or {}).get("maps")),
                (((_rj(job / "auto_style.json", {}) or {}).get("look") or {}).get("maps"))):
        if isinstance(src, dict) and (src.get("look") or src.get("skin")):
            cfg = src
            break
    if skin is None:
        for k in ("look", "skin"):
            if isinstance(cfg.get(k), str) and cfg.get(k) in getattr(maps, "SKINS", {}):
                skin = cfg[k]
                break
    if skin is None:
        return {}
    if not colors and isinstance(cfg.get("colors"), dict):
        colors = {str(k): str(v) for k, v in cfg["colors"].items()}
    try:
        pal = maps.palette(skin, "", colors)
    except Exception:                                            # noqa: BLE001
        pal = dict(maps.SKINS.get(skin) or {})
        pal.update(colors)
    return {"skin": skin, "pal": pal,
            "label_font": str(cfg.get("label_font") or pal.get("v2labelFont") or "'EB Garamond',serif")}


_POLYS: dict = {}


def _country_polys(maps) -> list:
    """[(a3, rings, box)] every country of the mid-resolution topology (cached)."""
    if "all" in _POLYS:
        return _POLYS["all"]
    topo = maps._load("geo_mid")
    out = []
    for g in topo["objects"].get("countries", {}).get("geometries", []):
        fid = g.get("id")
        if not fid:
            continue
        rings = [ring for poly in maps._polygons(topo, "countries", fid) for ring in poly[:1]]
        pts = [p for r in rings for p in r]
        if pts:
            out.append((fid, rings, (min(p[0] for p in pts), min(p[1] for p in pts),
                                     max(p[0] for p in pts), max(p[1] for p in pts))))
    _POLYS["all"] = out
    return out


def _frame_box(maps, tgt: dict) -> tuple:
    """(box 16:9 on the ground, lon, lat) round a target."""
    W, H = 1920, 1080
    if tgt.get("level") == "point" and tgt.get("lon") is not None:
        lon, lat = float(tgt["lon"]), float(tgt["lat"])
        box = maps._box_around(lon, lat, 650)
    else:                                                        # a state / country with room round it
        box = maps._box_grow(list(tgt["frame"]), 1.7, 12.0)
        lon, lat = ((tgt.get("label") or [None, None])[0], (tgt.get("label") or [None, None])[1])
        if lon is None:
            lon, lat = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    w_, s_, e_, n_ = [float(x) for x in box]
    midlat = math.cos(math.radians((s_ + n_) / 2.0))
    span_x, span_y = (e_ - w_) * midlat, (n_ - s_)
    if span_x / max(1e-6, span_y) < W / H:                       # widen to 16:9 on the ground
        grow = (span_y * W / H / max(1e-6, midlat) - (e_ - w_)) / 2.0
        w_, e_ = w_ - grow, e_ + grow
    else:
        grow = (span_x * H / W - span_y) / 2.0
        s_, n_ = max(-89.0, s_ - grow), min(89.0, n_ + grow)
    return [w_, s_, e_, n_], float(lon), float(lat)


def make_map(job, it: dict, look: dict) -> dict:
    """A locator still: the place in the film's own map skin (look["map"]: its paper / land / border / pin / label
    colours and label font — flat vectors drawn with PIL, no Chromium); without a known skin the relief round the
    place toned to the film's grade, as before. A ring on the place and its one label."""
    import maps
    from PIL import Image, ImageDraw, ImageStat
    tgt = it["target"]
    W, H = 1920, 1080
    box, lon, lat = _frame_box(maps, tgt)
    w_, s_, e_, n_ = box
    ml = look.get("map") or {}
    pal = ml.get("pal") or {}
    a3 = tgt.get("a3") or (tgt.get("id") if tgt.get("level") == "country" else None)
    vector = bool(pal) and not pal.get("relief")
    if vector:
        gw, gs, ge, gn = w_, s_, e_, n_
        im = Image.new("RGB", (W, H), _css(pal.get("bg"), (227, 216, 189, 255))[:3])
    else:
        got = maps._relief_pixels([w_, s_, e_, n_], W)
        if not got:
            raise RuntimeError("no relief here")
        crop, geo = got
        im = crop.convert("RGB").resize((W, H), Image.LANCZOS)
        gw, gs, ge, gn = [float(x) for x in geo]
        im = _tone(im, look.get("grade", ""), look.get("year", 0))

    def xy(lo, la):
        return ((lo - gw) / max(1e-9, ge - gw) * W, (gn - la) / max(1e-9, gn - gs) * H)
    d = ImageDraw.Draw(im, "RGBA")
    if vector:
        grid = _css(pal.get("grid"), (0, 0, 0, 0))
        if grid[3]:
            step = 1.0 if ge - gw < 12 else 5.0 if ge - gw < 60 else 15.0
            x0 = math.floor(gw / step) * step
            while x0 <= ge:
                d.line([xy(x0, gn), xy(x0, gs)], fill=grid, width=1)
                x0 += step
            y0 = math.floor(gs / step) * step
            while y0 <= gn:
                d.line([xy(gw, y0), xy(ge, y0)], fill=grid, width=1)
                y0 += step
        land = _css(pal.get("land"), (245, 238, 220, 255))
        near = _css(pal.get("landNear") or pal.get("land"), land)
        border = _css(pal.get("border"), (60, 42, 25, 140))
        coast = _css(pal.get("coast") or pal.get("border"), border)
        for fid, rings, bb in _country_polys(maps):
            if bb[2] < gw - 1 or bb[0] > ge + 1 or bb[3] < gs - 1 or bb[1] > gn + 1:
                continue
            for ring in rings:
                pts = [xy(p[0], p[1]) for p in ring]
                if len(pts) >= 3:
                    d.polygon(pts, fill=near if fid == a3 else land)
                    d.line(pts + pts[:1], fill=coast if fid == a3 else border, width=2)
        if tgt.get("level") in ("country", "admin1") and tgt.get("id"):
            hi = _css(pal.get("hiWash") or pal.get("hi"), (168, 71, 58, 60))
            try:
                obj = "countries" if tgt.get("level") == "country" else "admin1"
                for poly in maps._polygons(maps._load("geo_mid"), obj, tgt["id"]):
                    for ring in poly[:1]:
                        d.polygon([xy(p[0], p[1]) for p in ring], fill=hi)
            except Exception:                                    # noqa: BLE001 - the pin and the label still say it
                pass
        ink = _css(pal.get("ink"), (43, 30, 18, 255))
        if "neatline" in str((pal.get("look") or {}).get("overlay") or "") or str(pal.get("kind")) == "paper":
            d.rectangle([44, 44, W - 44, H - 44], outline=ink[:3] + (200,), width=3)
            d.rectangle([56, 56, W - 56, H - 56], outline=ink[:3] + (120,), width=1)
        pin = _css(pal.get("pin") or pal.get("hi"), (168, 71, 58, 255))
        ring_c = _css(pal.get("pinRing") or pal.get("ring") or pal.get("plate"), (242, 234, 214, 255))
        plate = _css(pal.get("plate"), (242, 234, 214, 255))
        plate_ink = _css(pal.get("plateInk") or pal.get("ink"), ink)
        f = _font_file(ml.get("label_font") or "", 54)
    else:
        if a3:
            lum = sum(ImageStat.Stat(im.convert("L").resize((64, 36))).mean) / 1.0
            ink0 = (34, 26, 18, 235) if lum > 120 else (250, 246, 236, 235)
            try:
                for poly in maps._polygons(maps._load("geo_mid"), "countries", a3):
                    for ring in poly:
                        d.line([xy(p[0], p[1]) for p in ring], fill=ink0[:3] + (170,), width=3)
            except Exception:                                    # noqa: BLE001 - the ring and the label still say it
                pass
        lum = sum(ImageStat.Stat(im.convert("L").resize((64, 36))).mean) / 1.0
        ink = (34, 26, 18, 235) if lum > 120 else (250, 246, 236, 235)      # dark ink on a light ground, and back
        pin, ring_c, plate, plate_ink = (178, 34, 24, 255), (178, 34, 24, 120), None, ink
        f = _font(58)
    x, y = xy(lon, lat)
    for r, a in ((30, 230), (52, 120)):
        d.ellipse([x - r, y - r, x + r, y + r], outline=pin[:3] + (a,), width=5)
    d.ellipse([x - 9, y - 9, x + 9, y + 9], fill=pin, outline=ring_c, width=3)
    label = str(it.get("place") or tgt.get("name") or "")
    tw = d.textlength(label, font=f) if hasattr(d, "textlength") else 30 * len(label)
    lx = min(W - tw - 90, max(90, x + 70))
    ly = min(H - 130, max(80, y - 40))
    if plate is not None:
        d.rectangle([lx - 18, ly - 10, lx + tw + 18, ly + 70], fill=plate[:3] + (min(255, plate[3]),))
    d.text((lx, ly), label, font=f, fill=plate_ink)
    dest = gdir(job) / it["id"] / f"{it['id']}.jpg"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_for(dest)
    im.convert("RGB").save(tmp, "JPEG", quality=90)
    os.replace(tmp, dest)
    return {"path": str(dest), "why": f"a locator of {label}" + (f" ({ml.get('skin')} skin)" if vector else "")}


# ── drawn pictures: a concrete need, in its decade and the film's grade — no names, no faces, no documents ──────────
def look_of(engine, job, style: str) -> dict:
    """{era, year, grade} of the film — the learned look's era (look.v6.xedit.palette.analysis / the genome's analysis,
    in STYLE_INFO or the job's auto_style.json; else xedit/plan.json) and its footage grade."""
    info = _info(engine, style)

    def dig(d, *keys):
        for k in keys:
            d = d.get(k) if isinstance(d, dict) else None
        return d
    auto = _rj(Path(job) / "auto_style.json", {})                # the job's own copy of its learned look
    era, grade = "", ""
    for src in (info, auto):
        era = era or dig(src, "look", "v6", "xedit", "palette", "analysis", "era") \
            or dig(src, "auto", "genome", "analysis", "era") or ""
        grade = grade or dig(src, "look", "fx", "grade") or dig(src, "auto", "grade") \
            or dig(src, "auto", "genome", "footage", "grade") or ""
    era = era or dig(_rj(Path(job) / "xedit" / "plan.json", {}), "palette", "analysis", "era") or ""
    ys = [int(y) for y in re.findall(r"\b(1[5-9]\d\d|20[0-4]\d)\b", str(era))]
    return {"era": str(era), "year": ys[0] if ys else 0, "grade": str(grade)}


_FACE_WORDS = re.compile(r"\b(portraits?|mugshots?|mug shots?|headshots?|faces?|facial|expressions?|smil(?:e|es|ing)|"
                         r"eyes|gaze|star(?:e|es|ing)|glances?|frown(?:s|ing)?|grin(?:s|ning)?|close-?ups? of (?:his|her)"
                         r"|mirror|reflection|react(?:s|ing|ion)?|emotions?|emotional|likeness)\b", re.I)
_MOOD_WORDS = re.compile(r"\b(belief|excitement|excited|satisfied|anxious(?:ly)?|pensive(?:ly)?|thoughtful(?:ly)?|"
                         r"worried|nervous(?:ly)?|confident(?:ly)?|confidence|smug(?:ly)?|calculating|shocked|"
                         r"surprised|tense(?:ly)?|tension|fear(?:ful)?|relief|relieved|doubt(?:s|ful|ing)?|convinced|"
                         r"wary|warily|calm(?:ly)?|composed|determined|decisive(?:ly)?|charming|charm|practi[cs]ed|"
                         r"swift(?:ly)?|quick(?:ly)?|growing|urgent(?:ly)?|eager(?:ly)?|proud(?:ly)?|happy|sad|angry)\b",
                         re.I)
_TEXTY = re.compile(r"\b(newspapers?|headlines?|front[- ]pages?|letters?|letterheads?|documents?|dossiers?|files?|"
                    r"papers|paperwork|telegrams?|ledgers?|contracts?|certificates?|credentials|business cards?|cards?|"
                    r"signs?|signage|posters?|placards?|banknotes?|bills|cheques?|checks|passports?|forms|lists?|"
                    r"notes|notebooks?|stationery|typewritten|typed|handwriting|handwritten|signatures?|stamps?|"
                    r"tickets?|menus?|maps?|plaques?|inscriptions?|records|pages?|headline|text|names?|"
                    r"writing|written|words|ink|deeds?|receipts?|invoices?|tenders?|bids?|offers?|"
                    r"currency|counterfeit(?:s|ing)?|money|dollars?|francs?)\b", re.I)
_EDIT_PHRASES = [
    r"\b(?:establishing|wide|medium|tight|close|aerial|tracking|static|slow|panning|archival|archive|period|stock|"
    r"vintage|historical|historic|news(?:reel)?|b-?roll|documentary|reconstruct(?:ed|ion))(?:[\s-]+(?:shot|shots|"
    r"footage|clip|clips|film|films|video|videos|reel|reels|photo|photos|photograph|photographs|image|images|still|"
    r"stills|view))+\b(?:\s+of)?",
    r"\b(?:footage|b-?roll|montage|split[- ]screen|split visual|re-?enactments?|recreations?|dramati[sz]ations?|"
    r"intercuts?|cut-?aways?|transitions?|match[- ]cuts?|freeze[- ]frames?|slow[- ]motion|voice[- ]?overs?|"
    r"on[- ]screen text|text overlays?|lower thirds?|title cards?|shot|shots|clip|clips|close-?ups?)\b(?:\s+of)?",
]
_EDIT_CLAUSE = re.compile(r"\b(framed as|intercut|cut (?:to|with|between)|same setup|nothing happening|as if|"
                          r"suggest(?:s|ing)?|symboli[sz](?:es|ing)|represent(?:s|ing)|to show|showing that|implying|"
                          r"signify(?:ing)?|signif(?:ies|ying)|contrasted with|in parallel|repeat performance|"
                          r"evok(?:es|ing)|metaphor|illustrative|visuali[sz](?:es|ing)|conveys?|hint(?:s|ing)? at|"
                          r"the con'?s|the scheme|the story)\b", re.I)
_TITLES = re.compile(r"\b(?:Count|Countess|Mr|Mrs|Ms|Dr|Sir|Lady|Lord|Baron|Baroness|Madame|Mme|Monsieur|M\.|"
                     r"Inspector|Agent|Officer|Detective|President|General|Colonel|Captain|Judge|Senator|King|"
                     r"Queen|Prince|Princess|Duke|Duchess)\b\.?", re.I)
_LANDMARK = {"tower", "hotel", "hôtel", "bridge", "street", "st", "avenue", "boulevard", "square", "place", "station",
             "palace", "prison", "penitentiary", "island", "isle", "bay", "river", "lake", "sea", "ocean", "harbour",
             "harbor", "port", "cathedral", "church", "chapel", "abbey", "museum", "gallery", "building", "hall",
             "house", "park", "garden", "gardens", "gate", "opera", "ministry", "bank", "exchange", "court",
             "courthouse", "tribunal", "embassy", "consulate", "university", "college", "school", "hospital",
             "airport", "market", "theatre", "theater", "casino", "club", "railway", "canal", "mountains", "mount",
             "valley", "desert", "forest", "coast", "beach", "pier", "dock", "docks", "quay", "quai", "rue", "plaza",
             "piazza", "platz", "road", "lane", "district", "quarter", "federal", "national", "royal", "grand",
             "central", "wall", "fair", "exposition", "expo", "liner", "line", "express", "office", "headquarters",
             "service", "department", "bureau", "police", "army", "navy", "republic", "empire", "kingdom",
             "center", "centre", "institute", "prisoners", "penitentiaries", "company", "corporation", "works"}
_KEEP_CAPS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
              "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
              "french", "american", "americans", "english", "british", "german", "germans", "austrian", "austrians",
              "italian", "italians", "spanish", "russian", "russians", "soviet", "european", "europeans", "parisian",
              "parisians", "viennese", "czech", "polish", "dutch", "belgian", "swiss", "irish", "scottish", "welsh",
              "canadian", "mexican", "chinese", "japanese", "korean", "indian", "african", "arab", "arabic",
              "jewish", "catholic", "christian", "muslim", "western", "eastern", "northern", "southern", "atlantic",
              "pacific", "art", "deco", "nouveau", "belle", "epoque", "époque", "world", "war", "great", "depression",
              "prohibition", "roaring", "twenties", "i", "ii"}


def _caps_spans(text: str) -> list:
    """[(start, words)] runs of Capitalised words (with de / la / of ... inside)."""
    return [(m.start(1), m.group(1).split()) for m in _PLACE.finditer(str(text or ""))]


def name_vocab(job, known: dict = None) -> set:
    """Lower-case words that are (parts of) people's names in this film: every needs.json person field, and every
    run of Capitalised words in its needs, subjects and sentences that is not a place (the film's own map places,
    the gazetteer's countries / states / cities / regions / waters, "America"), a landmark ("Eiffel Tower", "Hôtel de
    Crillon", "Alcatraz Federal Penitentiary"), a month, a people or an era — an alias like "Robert Miller" or "Al
    Capone" that no person field names. A word Capitalised only because it opens a sentence never counts."""
    job = Path(job)
    try:
        import maps
        fold = maps._fold
    except Exception:                                            # noqa: BLE001
        maps, fold = None, (lambda s_: re.sub(r"[^a-z0-9]+", " ", str(s_ or "").lower()).strip())
    known = known or {}
    vocab = set()
    texts = []
    for n in _rj(job / "youtube" / "needs.json", []) or []:
        if not isinstance(n, dict):
            continue
        for part in re.findall(r"[\w\-]+", re.sub(r"['’]s\b", "", str(n.get("person") or ""))):
            if len(part) >= 2:
                vocab.add(part.lower())
        texts += [str(n.get("need") or ""), str(n.get("subject") or ""), str(n.get("text") or "")]
    memo: dict = {}

    def is_place(words) -> bool:
        k = fold(" ".join(words))
        if k in memo:
            return memo[k]
        hit = k in known or k in getattr(maps, "COUNTRY_ALIASES", {})
        if not hit and maps is not None:
            try:
                for kind in ("countries", "admin1", "cities", "regions", "water"):
                    if any(p_ or kind in ("countries", "regions", "water") for _r, p_ in maps._index(kind).get(k, [])):
                        hit = True
                        break
            except Exception:                                    # noqa: BLE001
                pass
        memo[k] = hit
        return hit
    joins = ("de", "of", "la", "le", "les", "von", "van", "del", "du", "des", "am", "upon", "the", "et")
    kept_words = {w for k in known for w in str(k).split()}      # every word of a place the film's maps know
    for t in texts:
        for start, words in _caps_spans(t):
            words = [re.sub(r"['’]s$", "", w.strip("'’.,;:")) for w in words]
            opens = start == 0 or re.search(r"(?:^|[.!?:;\"“(\n]|—)\s*$", t[:start]) is not None
            if opens:                                            # "Before Paris ...": capitalised to open a sentence
                words = words[1:]
                while words and words[0].lower() in joins:
                    words = words[1:]
            low = [w.lower() for w in words]
            if any(w in _LANDMARK for w in low):
                kept_words.update(low)                           # "Hôtel de Crillon": "the Crillon" is a place too
                continue
            if not words or all(w in _KEEP_CAPS or w in _NOT_PLACE or w in joins for w in low):
                continue
            # the words that name a place inside the run ("Lustig's United States") are not a name
            placed = [False] * len(words)
            for k in range(len(words), 0, -1):
                for i in range(0, len(words) - k + 1):
                    if not any(placed[i:i + k]) and is_place(words[i:i + k]):
                        for j in range(i, i + k):
                            placed[j] = True
            for w, lw, pl in zip(words, low, placed):
                if pl or lw in joins or lw in _KEEP_CAPS or lw in _NOT_PLACE or len(lw) < 2:
                    continue
                vocab.add(lw)
    people_words = {part.lower() for n in _rj(job / "youtube" / "needs.json", []) or [] if isinstance(n, dict)
                    for part in re.findall(r"[\w\-]+", str(n.get("person") or ""))}
    return {v for v in vocab if v in people_words or fold(v) not in kept_words}


_CUT_AT = re.compile(r"\s+(?:intercut with|cut with|dissolving into|dissolves into|overlaid with|with|over|alongside|"
                     r"beside|next to|and|showing|reading|holding)\s+", re.I)


def scrub(text: str, people: list, vocab=(), texty_ok: bool = True) -> str:
    """The text without anyone's name (a person field, an alias in `vocab`; a name invites a face) or title, without
    the words that ask for a face, a portrait or a mood, and without the editor's words ("period footage of",
    "montage", "framed as the con's target", "... suggesting a bribe") — the first of "a or b"; texty_ok=False: a
    clause that shows a document, a page, a card, a sign or money is cut back to what comes before it ("Eiffel Tower
    ironwork close-up with typed official document overlay" -> "Eiffel Tower ironwork") or left out. "" when too
    little is left."""
    out = str(text or "")
    out = re.sub(r"\([^)]*\)", " ", out)                      # "Robert Miller (Victor Lustig)": asides go
    out = re.sub(r"^\s*illustrative of [^:]*:\s*", "", out, flags=re.I)
    for p in sorted(people, key=len, reverse=True):
        out = re.sub(re.escape(p) + r"(?:'s|’s)?", " ", out, flags=re.I)
        for part in [x for x in re.findall(r"[\w\-]+", p) if len(x) >= 3]:
            out = re.sub(r"\b" + re.escape(part) + r"(?:'s|’s)?\b", " ", out, flags=re.I)
    for v in sorted(vocab, key=len, reverse=True):
        if len(v) >= 2:
            out = re.sub(r"(?<![\w\-])" + re.escape(v) + r"(?:'s|’s)?(?![\w\-])", " ", out, flags=re.I)
    out = _TITLES.sub(" ", out)
    clauses = []
    for c in re.split(r"[,;]|\s+[-–—]\s+", out):
        m = _EDIT_CLAUSE.search(c)
        if m:
            c = c[:m.start()]                                    # "empty scrap metal yard suggesting ..." -> the yard
        for rx in _EDIT_PHRASES:
            c = re.sub(rx, " ", c, flags=re.I)
        c = re.sub(r"\b(?:depiction|image|picture|view|photo|photograph|shot)s? of\b", " ", c, flags=re.I)
        c = re.sub(r"\b(?:symbolic|metaphorical|conceptual|abstract|stylized|stylised|illustrative)\b", " ", c,
                   flags=re.I)
        alts = [x for x in re.split(r"\s+or\s+", c) if re.search(r"[A-Za-zÀ-ÿ]{3,}", x)]
        # "a or b": the first — unless it is one word and the other says more ("handshake or envelope exchange
        # behind closed doors")
        c = next((x for x in alts if len(re.findall(r"[A-Za-zÀ-ÿ]{3,}", x)) >= 2), alts[0] if alts else "")
        if not texty_ok and _TEXTY.search(c):
            parts_ = _CUT_AT.split(c)
            c = parts_[0] if parts_ and not _TEXTY.search(parts_[0]) else ""
            if not clauses and len(re.findall(r"[A-Za-zÀ-ÿ]{3,}", c)) < 2:
                return ""                                        # the need IS the document: nothing else to draw
        c = _MOOD_WORDS.sub(" ", _FACE_WORDS.sub(" ", c))
        c = re.sub(r"\s+", " ", c).strip(" .:-/")
        c = re.sub(r"(?:\s+\b(?:the|a|an|of|at|in|on|by|with|to|for|from|and|or|into|his|her|their)\b)+\s*$", "", c,
                   flags=re.I).strip(" .:-/")
        c = re.sub(r"^(?:(?:and|or|with|of|the|a|an|then|in|on|at|by|to|for|from|his|her|their)\b\s*)+$", "", c,
                   flags=re.I)
        if c:
            clauses.append(c)
    out = ", ".join(clauses)
    out = re.sub(r"\s+([,.;:])", r"\1", re.sub(r"\s+", " ", out))
    out = re.sub(r"([,.;:])(?:\s*[,.;:])+", r"\1", out).strip(" ,.;:-")
    out = re.sub(r"^(?:and|or|with|of|the|a|an|then)\b\s*", "", out, flags=re.I).strip(" ,.;:-")
    if re.match(r"[a-z]+ing\b", out) and not texty_ok:          # "standing before the Crillon": its subject was a name
        out = "someone seen from behind " + out
    return out if len(re.findall(r"[A-Za-zÀ-ÿ]{3,}", out)) >= 2 else ""


def _asks_face(text: str, people: list) -> bool:
    """A description about how someone looks or feels (a portrait, a face, an expression, a reaction) — never drawn."""
    return bool(_FACE_WORDS.search(str(text or "")))


def _year(sent: dict, look: dict) -> int:
    """The sentence's own year (its need, subject or words name one: "1890", "the 1940s"), else the film's."""
    for k in ("need", "subject", "text"):
        m = re.search(r"\b(1[5-9]\d\d|20[0-4]\d)s?\b", str(sent.get(k) or ""))
        if m:
            return int(m.group(1))
    return int(look.get("year") or 0)


def drawable(sent: dict, people: list, vocab=()) -> str:
    """The scene a picture may be drawn of for this sentence, or "": its NEED — the visual description written for
    the footage search ("1920s Paris police station exterior"), never its subject or its words ("illustrative of a
    con built on being believed once", "becoming the trusted stranger") — when that asks for no face, portrait,
    expression or reflection and shows no document, page, card, sign, money or map (those come out as gibberish or
    as a fake record); with the names, the moods and the editor's words taken out."""
    mode = str(sent.get("mode") or "").lower()
    if mode in ("none", "skip"):
        return ""
    x = str(sent.get("need") or "")
    names = list(people) + ([sent["person"]] if sent.get("person") and sent["person"] not in people else [])
    if not x or _asks_face(x, names):
        return ""
    s = scrub(x, names, vocab, texty_ok=False)
    return s if s and not _TEXTY.search(s) else ""


VARIANTS = ("", " A wide view of the setting.", " A close detail of an object in the scene.",
            " Seen from a low angle, deep in shadow.")


def ai_prompt(sent: dict, look: dict, people: list, variant: int = 0, vocab=()) -> str:
    """The drawing prompt for a sentence ("" when it has nothing concrete to draw — see drawable)."""
    scene = drawable(sent, people, vocab)
    if not scene:
        return ""
    year, grade = _year(sent, look), str(look.get("grade") or "").lower()
    if look.get("ai_style") and not 0 < _year(sent, {}) < 1990:       # look.gapfill.ai_style: a channel of today's things
        return (f"{scene}. {look['ai_style']}{VARIANTS[variant % 3]} No recognisable faces: people only from behind, far "
                f"away or as hands. No text, no lettering, no packages or brands, no watermark, no logo, no border.")
    decade = f"the {year // 10 * 10}s" if year else ""
    if "sepia" in grade or (year and year < 1940 and not grade):
        tone = "A sepia-toned black-and-white photograph"
    elif any(x in grade for x in ("mono", "noir", "bw")) or (year and year < 1965 and not grade):
        tone = "A black-and-white photograph"
    elif "bleach" in grade or "desat" in grade:
        tone = "A muted, desaturated photograph"
    else:
        tone = "A natural-colour photograph"
    return (f"{tone}{' set in ' + decade if decade else ''}: {scene}. Period-correct clothes, vehicles and buildings, "
            f"nothing modern; natural light, soft film grain.{VARIANTS[variant % len(VARIANTS)]} No recognisable "
            f"faces: people only from behind, far away, in silhouette or as hands. No text, no lettering, no "
            f"documents, no signs, no watermark, no logo, no border.")


class NoCredit(RuntimeError):
    """The image service cannot draw another picture (an empty wallet, no service at all) — the batch draws no more."""


_TAG = "Visual reconstruction. Details may vary."


def _disclose(path: Path) -> None:
    """The engine's reconstruction tag (visual6.bridges.disclosure: its words, Inter SemiBold ~19 px at 1080, 75 %
    white) burned top-right — set in from the edge so a slow push-in keeps it."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(path).convert("RGBA")
    s = im.height / 1080.0
    try:
        f = ImageFont.truetype(str(Path(__file__).resolve().parent / "assets" / "fonts" / "Inter-SemiBold.ttf"),
                               max(10, int(19 * s)))
    except OSError:
        f = ImageFont.load_default()
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((im.width - int(im.width * 0.11), int(im.height * 0.10)), _TAG, font=f, anchor="ra",
                             fill=(255, 255, 255, 190))
    tmp = _tmp_for(Path(path))
    Image.alpha_composite(im, lay).convert("RGB").save(tmp, "JPEG", quality=93)
    os.replace(tmp, path)


def make_ai(engine, job, style: str, it: dict, pay=None) -> dict:
    """Draw one picture to a private file, moved over its place when whole (one draw per picture at a time: a top-up
    of the same id waits and finds it). pay(): called just before the paid call (the cap and the bill count it)."""
    dest = _ai_dest(job, it)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with _dest_lock(dest):
        if _whole(dest):
            return {"path": str(dest), "why": "drawn for its sentence (kept from before)", "paid": False}
        credits = getattr(engine, "AlgrowCreditsError", ())
        prompt = it["prompt"]
        tmp = _tmp_for(dest)
        if pay:
            pay()

        def draw(p):
            try:
                engine.image_gen(p, tmp, f"gap picture {it['id']}", kie_create_fn=getattr(engine, "_kie_create", None),
                                 stills=True)
            except SystemExit as e:                              # image_gen's "no image service": no more drawing
                raise NoCredit(f"no image service ({str(e)[:120]})") from None
        try:
            try:
                draw(prompt)
            except NoCredit:
                raise
            except Exception as e:                               # noqa: BLE001
                if credits and isinstance(e, credits):
                    raise NoCredit(str(e)[:160]) from None
                plain = engine._plain_prompt(prompt) if hasattr(engine, "_plain_prompt") else prompt
                if plain == prompt:
                    raise
                try:
                    draw(plain)
                except NoCredit:
                    raise
                except Exception as e2:                          # noqa: BLE001
                    if credits and isinstance(e2, credits):
                        raise NoCredit(str(e2)[:160]) from None
                    raise
            if not _whole(tmp):
                raise RuntimeError("the image service returned nothing")
            preset = ""
            try:
                preset = str((engine._style_stills(style) or {}).get("realism") or "")
            except Exception:                                    # noqa: BLE001
                preset = ""
            if preset:
                try:
                    import realism
                    realism.degrade(tmp, preset)
                except Exception:                                # noqa: BLE001 - the picture as drawn
                    pass
            if it.get("tag"):
                try:
                    _disclose(tmp)
                except Exception:                                # noqa: BLE001 - the picture untagged
                    pass
            os.replace(tmp, dest)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    return {"path": str(dest), "why": "drawn for its sentence", "prompt": prompt, "paid": True}


def make_ai_clip(engine, job, style: str, it: dict, pay=None) -> dict:
    d = Path(job) / "clips" / "gapfill" / it["id"]
    d.mkdir(parents=True, exist_ok=True)
    still, clip = d / f"{it['id']}_src.jpg", d / f"{it['id']}.mp4"
    with _dest_lock(clip):
        if not _whole(clip):
            tmp = _tmp_for(clip)
            if pay:
                pay()
            try:
                url = engine._kie_still_with_url(it["prompt"], still, f"gap clip {it['id']}")
                motion = it["prompt"] + (engine._scene_prompts(style)[2] if hasattr(engine, "_scene_prompts") else "")
                engine._kie_video_gen(url, motion, tmp, f"gap clip {it['id']}")
                if _whole(tmp):
                    os.replace(tmp, clip)
            except SystemExit as e:
                raise NoCredit(f"no video service ({str(e)[:120]})") from None
            except Exception as e:                               # noqa: BLE001
                credits = getattr(engine, "AlgrowCreditsError", ())
                if credits and isinstance(e, credits):
                    raise NoCredit(str(e)[:160]) from None
                raise
            finally:
                try:
                    tmp.unlink()
                except OSError:
                    pass
    if hasattr(engine, "_smooth_clip"):
        try:
            clip = Path(engine._smooth_clip(clip))
        except Exception:                                        # noqa: BLE001
            pass
    if not clip.exists():
        raise RuntimeError("no clip came back")
    return {"path": str(clip), "why": "drawn and animated for its sentence", "prompt": it["prompt"], "paid": True}


def _item_of(engine, job, style: str) -> dict:
    """{sentence: number of its item} for a countdown look (look.cinema.chapter_count) and for a look whose chapters are
    each about somebody else (look.gapfill.own_chapters: one man's face never under another man's story), {} for a film
    about one thing."""
    if not ((_info(engine, style).get("look") or {}).get("cinema") or {}).get("chapter_count") \
            and not _look_gap(engine, style).get("own_chapters"):
        return {}
    at = sorted(float(c["t"]) for c in (_rj(Path(job) / "chapters.json", []) or []) if isinstance(c, dict) and c.get("t") is not None)
    if len(at) < 2:
        return {}
    return {s["w"]: sum(s["t0"] + 0.5 >= t for t in at) for s in sentences(engine, job)}


# ── what to ask for ──────────────────────────────────────────────────────────────────────────────────────────────────
def plan_items(engine, job, style: str, targets: list, need_n: int, allow_clips: bool, have: list = None,
               frames: bool = True, keep_order: bool = False, stage: str = "3", why: list = None,
               extra_ai: int = 0) -> list:
    """The batch for `need_n` pictures over the target sentences (in time order): the film's own unused footage
    frames first (free), then a locator of a place a target names (one the film's maps know, not one they show
    within MAP_NEAR_S), then pictures drawn for the targets with something concrete to draw — only where
    ai_policy allows, within this stage's share of the AI cap and what this job already made (`have`). `why`
    (a list) gets the reason nothing is drawn; extra_ai: drawn pictures already planned (not started yet)."""
    have = list(have if have is not None else fills(job))
    items: list = []
    n_frames = 0
    if frames and frames_max() > 0:
        done = {r.get("src") for r in have if r.get("kind") == "frame"}
        for w, clip in frame_candidates(job):
            if n_frames >= min(frames_max(), need_n) or clip in done:
                continue
            items.append({"kind": "frame", "id": f"g{w:03d}_frame_{Path(clip).stem}", "w": w, "ws": [w],
                          "clip": clip, "src": clip})
            n_frames += 1
    left = max(0, need_n - n_frames)
    if not left or not targets:
        return items
    people = _people(job)
    look = look_of(engine, job, style)
    look["ai_style"] = str(_look_gap(engine, style).get("ai_style") or "")
    # look.gapfill.maps false (AGELESS 2026-12-14): no locator maps in the gaps — a one-word place guessed without
    # context put Bedford, New York in England, and the same two maps then filled six gaps
    known = {} if _look_gap(engine, style).get("maps") is False else known_places(engine, job)
    vocab = name_vocab(job, known)
    look["map"] = map_look(engine, job, style) if known else {}
    mapped = {str(r.get("place") or "").lower() for r in have if r.get("kind") == "map"}
    pins = [(float(r["lon"]), float(r["lat"])) for r in have if r.get("kind") == "map" and r.get("lon") is not None]
    boxes = [list(r["box"]) for r in have if r.get("kind") == "map" and r.get("box")]
    n_maps = sum(1 for r in have if r.get("kind") == "map")
    ok_ai, why_ai = ai_policy(engine, style)
    if ok_ai and state(job).get("no_ai"):
        ok_ai, why_ai = False, f"the image service said no this run — {state(job)['no_ai']}"
    ai_left = max(0, ai_budget(stage) - drawn(job) - int(extra_ai)) if ok_ai else 0
    if why is not None:
        why.append(why_ai if not ok_ai else (f"the AI cap is spent (FRONTIER_GAP_AI_MAX={ai_max()}, "
                                             f"{drawn(job) + int(extra_ai)} drawn)" if ai_left <= 0 else ""))
    clips_left = min(clips_max(), ai_left) if allow_clips else 0
    tag = tag_on(engine, style)
    ph_on = photos_on(engine, style)
    lib = _library(engine, job, style) if ph_on and library_on(engine, style) else {}
    # only sentences something can be made for: a place the film's maps know, or (AI allowed) a concrete need, or
    # (look.gapfill.photos) a person or thing a real photo can show
    targets = [s for s in targets if (ai_left > 0 and drawable(s, people, vocab)) or
               (known and n_maps < maps_max() and _places(f"{s.get('text', '')} {s.get('subject', '')}", people, known))
               or (ph_on and (lib or photo_subject(s)[0]))]
    if not targets:
        return items
    if keep_order:                                                # the exact pictures wanted (second angles included)
        seq = list(targets) if len(targets) <= left else _spread(targets, left)
    else:
        seq = _spread(targets, left) if len(targets) >= left else \
            [targets[i % len(targets)] for i in range(left)]      # fewer sentences than pictures: a second angle each
    rest, used_w = [], {}
    for s in seq:                                                 # a locator first where a sentence names a place
        v = used_w.get(s["w"], 0)
        used_w[s["w"]] = v + 1
        placed = False
        if v == 0 and n_maps < maps_max() and known:
            for name, tgt, rec in _places(f"{s.get('text', '')} {s.get('subject', '')}", people, known):
                if name.lower() in mapped or any(abs(float(a) - float(s["t0"])) <= MAP_NEAR_S
                                                 for a in rec.get("at") or []):
                    continue
                if str(rec.get("type") or "") in MAP_KINDS_NOT:
                    continue
                pt = (float(tgt["lon"]), float(tgt["lat"])) if tgt.get("level") == "point" and \
                    tgt.get("lon") is not None else None
                if pt and any(_km(pt, q) < MAP_SAME_KM for q in pins):
                    continue
                try:
                    import maps as _maps
                    box = [round(float(x), 4) for x in _frame_box(_maps, tgt)[0]]
                except Exception:                                # noqa: BLE001
                    box = None
                if box and any(_iou(box, b) > 0.35 for b in boxes):
                    continue                                     # Paris's map and France's map: the same picture
                items.append({"kind": "map", "id": f"g{s['w']:03d}_map_{_slug(name)[:24]}", "w": s["w"],
                              "ws": [s["w"]], "place": name, "target": tgt, "look": look, "for": s["text"][:140],
                              "lon": pt[0] if pt else None, "lat": pt[1] if pt else None, "box": box})
                if pt:
                    pins.append(pt)
                if box:
                    boxes.append(box)
                mapped.add(name.lower())
                n_maps += 1
                placed = True
                break
        if not placed:
            rest.append((s, v))
    if ph_on and rest:                                            # a real photo of what is said, before a drawn one
        if lib:
            import reallib
            ph_items, rest = reallib.items(lib, rest, list(have) + items, _spread, _item_of(engine, job, style))
        else:
            ph_items, rest = photo_items(engine, job, style, rest, list(have) + items, stage)
        items += ph_items
    if ai_left > 0:
        rest = [(s, v, ai_prompt(s, look, people, v, vocab)) for s, v in rest]
        rest = [x for x in rest if x[2]]
        for s, v, prompt in _spread(rest, ai_left):               # the drawn ones spread over the film: a cap never
            kind = "ai_clip" if clips_left > 0 and v == 0 else "ai"   # spends itself on the first minutes
            if kind == "ai_clip":
                clips_left -= 1
            items.append({"kind": kind, "id": f"g{s['w']:03d}_{kind}_{v}", "w": s["w"], "ws": [s["w"]],
                          "prompt": prompt, "for": s["text"][:140], "tag": tag and kind == "ai"})
    return items


def _iou(a: list, b: list) -> float:
    """How much two lon / lat boxes are the same view (intersection over union)."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def _km(a: tuple, b: tuple) -> float:
    la1, la2 = math.radians(a[1]), math.radians(b[1])
    d = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(math.radians(b[0] - a[0]) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(d)))


def _fold_name(name: str) -> str:
    try:
        import maps
        return maps._fold(name)
    except Exception:                                            # noqa: BLE001
        return re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()


def run_batch(engine, job, style: str, items: list, stage: str, log=print, budget_s: float = None,
              stop: threading.Event = None) -> dict:
    """Make every item side by side (FRONTIER_GAP_WORKERS), within the time budget: each made one goes into
    fills.json the moment it is made (one finished after its batch stopped too); the batch is on record in
    state.json from its start. An empty wallet or no image service stops the drawing, not the rest."""
    job = Path(job)
    t0 = time.time()
    deadline = t0 + float(budget_s if budget_s is not None else time_s())
    asked = {}
    for it in items:
        asked[it["kind"]] = asked.get(it["kind"], 0) + 1
    n = _open_batch(job, {"stage": stage, "asked": asked, "made": {}, "drawn": 0, "clips": 0,
                          "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    made, failed, rows, started = {}, [], [], [0]
    no_credit, count = threading.Event(), threading.Lock()

    def one(it):
        if time.time() > deadline or (stop is not None and stop.is_set()):
            return it, None, "time budget spent"
        if it["kind"] in ("ai", "ai_clip") and no_credit.is_set():
            return it, None, "no credit left"

        def pay():
            with count:
                started[0] += 1                                  # what the cap counts (and the bill)
            _bump_drawn(job, n, it["kind"])
        if it["kind"] == "photo":                                # a search, never the image service's wallet
            try:
                got = make_photo(engine, job, style, it)
            except (Exception, SystemExit) as e:                 # noqa: BLE001 - that one is not made
                return it, None, f"{type(e).__name__}: {str(e)[:120]}"
        try:
            if it["kind"] == "photo":
                pass
            elif it["kind"] == "frame":
                got = make_frame(job, it)
            elif it["kind"] == "map":
                got = make_map(job, it, it.get("look") or {})
            elif it["kind"] == "ai":
                got = make_ai(engine, job, style, it, pay)
            else:
                got = make_ai_clip(engine, job, style, it, pay)
        except NoCredit as e:
            no_credit.set()
            _no_ai(job, str(e))
            return it, None, f"no credit: {e}"
        except SystemExit as e:                                  # a helper's sys.exit(): never the render's end
            no_credit.set()
            _no_ai(job, f"no image service ({str(e)[:100]})")
            return it, None, f"no image service: {str(e)[:100]}"
        except Exception as e:                                   # noqa: BLE001 - that one is not made
            return it, None, f"{type(e).__name__}: {str(e)[:120]}"
        row = {"id": it["id"], "kind": it["kind"], "path": got["path"], "w": it["w"], "ws": it["ws"],
               "why": got.get("why", ""), "for": it.get("for", ""), "stage": stage, "batch": n}
        for k in ("place", "src", "prompt", "lon", "lat", "box", "subject", "slug"):
            if it.get(k) is not None and it.get(k) != "" or got.get(k):
                row[k] = got.get(k) or it.get(k)
        if it.get("tag"):
            row["tag"] = _TAG
        _add(job, [row])                                         # at once: a late one is not lost
        return it, row, None

    ex = ThreadPoolExecutor(max_workers=min(workers(), max(1, len(items))), thread_name_prefix="gapfill")
    pending = {ex.submit(one, it) for it in items}
    try:
        while pending and not (stop is not None and stop.is_set()):
            left = deadline - time.time()
            if left <= 0:
                break
            done, pending = wait(pending, timeout=min(left, 1.0), return_when=FIRST_COMPLETED)
            for f in done:
                try:
                    it, row, err = f.result()
                except BaseException as e:                       # noqa: BLE001 - never out of the batch
                    failed.append({"id": "?", "kind": "?", "why": f"{type(e).__name__}: {str(e)[:100]}"})
                    continue
                if row is None:
                    failed.append({"id": it["id"], "kind": it["kind"], "why": err})
                    continue
                rows.append(row)
                made[it["kind"]] = made.get(it["kind"], 0) + 1
    finally:
        for f in pending:
            f.cancel()
            failed.append({"id": "?", "kind": "?", "why": "time budget spent"})
        ex.shutdown(wait=False, cancel_futures=True)
    _bs = state(job).get("batches") or []
    st_n = _bs[n - 1] if 0 < n <= len(_bs) and isinstance(_bs[n - 1], dict) else {}
    rec = {"stage": stage, "asked": asked, "made": made, "drawn": max(started[0], int(st_n.get("drawn") or 0)),
           "clips": int(st_n.get("clips") or 0), "failed": len(failed),
           "why_failed": _reasons(failed),
           "s": round(time.time() - t0, 1), "at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "late": max(0, len(pending))}
    _close_batch(job, n, rec)
    n_ai = rec["drawn"]
    est = round((n_ai - rec["clips"]) * usd_per_image() + rec["clips"] * usd_per_clip(), 2)
    log(f"  gap fill (batch {n}, stage {stage}): {len(rows)} of {len(items)} new picture(s) made in {rec['s']:.0f} s — "
        + ", ".join(f"{sum(1 for r in rows if r['kind'] == k)} {k}" for k in KINDS if any(r['kind'] == k for r in rows))
        + (f" · {n_ai} drawn ≈ ${est:.2f} (ODHAD)" if n_ai else "")
        + (f" · {len(failed)} not made ({failed[0]['why'][:60]})" if failed else ""))
    try:
        if hasattr(engine, "_speed_event"):
            engine._speed_event("gapfill", job, stage=stage, asked=len(items), made=len(rows), s=rec["s"], ai=n_ai)
    except Exception:                                            # noqa: BLE001
        pass
    return rec


def _reasons(failed: list, n: int = 6) -> list:
    """Up to n failures, one of each kind of reason first (a batch of 40 "no credit left" still shows why)."""
    seen, out = set(), []
    for x in sorted(failed, key=lambda x: str(x.get("why", "")).startswith(("no credit left", "time budget"))):
        key = re.sub(r"[\d.]+", "#", str(x.get("why", "")))[:40]
        if key not in seen:
            seen.add(key)
            out.append(f"{x['id']}: {x['why']}")
    return out[:n]


def _batch_thread(engine, job, style, items, log, budget, stop):
    """The stage-3 batch's thread: whatever goes wrong is logged, never raised into nothing."""
    try:
        run_batch(engine, job, style, items, "3", log, budget, stop)
    except BaseException as e:                                   # noqa: BLE001
        try:
            log(f"  gap fill (stage 3): the batch stopped — {type(e).__name__}: {str(e)[:120]}")
        except Exception:                                        # noqa: BLE001
            pass


# ── stage 3: the pre-check ───────────────────────────────────────────────────────────────────────────────────────────
def start(engine, job, style: str, total: float, photos: list, ai_clips: list, pexels_clips: list,
          log=print, background: bool = True) -> dict:
    """The pre-check (stage 3): the film's real stills that the pool lacks go in at once; a film that obviously cannot
    cover its footage slots gets the rest asked as ONE batch, in a background thread beside the graphics. Returns the
    estimate (precheck.json)."""
    if not on():
        return {}
    job = Path(job)
    real = real_rows(job, photos)
    _add(job, real)
    scene_s, windows = scene_plan(engine, job, style, total)
    est = estimate(engine, job, total, scene_s, photos, ai_clips, pexels_clips,
                   real_fills=sum(1 for r in fills(job) if r.get("kind") == "real"))
    est["real_added"] = len(real)
    _wj(gdir(job) / "precheck.json", dict(est, at=time.strftime("%Y-%m-%d %H:%M:%S")))
    if real:
        log(f"  gap fill: {len(real)} verified real photo(s) of the film's subjects join the still pool (they passed "
            f"the exact-subject look; the pool held {len([p for p in photos or [] if p])})")
    ph_on = photos_on(engine, style)
    if est["need_n"] <= 0 and not ph_on:
        log(f"  gap fill (pre-check): {est['pool_s']:.0f} s of material for about {est['slot_s']:.0f} s of footage "
            f"slots — nothing new asked now (the plan's dry run checks again)")
        return est
    if library_on(engine, style):
        # the film's photo library is collected beside the graphics; the plan's dry run then says where each one goes
        stop = threading.Event()
        th = threading.Thread(target=lambda: _library(engine, job, style, total, log), name="gapfill-library", daemon=True)
        with _LOCK:
            _RUNS[str(job)] = {"thread": th, "deadline": time.time() + max(time3_s(), 1500.0), "stop": stop}
        th.start()
        log(f"  gap fill (pre-check): {est['pool_s']:.0f} s of material for about {est['slot_s']:.0f} s of footage slots — "
            f"the film's photo library is collected beside the graphics")
        return est
    targets = uncovered(job, sentences(engine, job, total), windows)
    why: list = []
    if est["need_n"] > 0:
        items = plan_items(engine, job, style, targets, est["need_n"], allow_clips=bool(ai_clips) and not _real_only(
            engine, style), stage="3", why=why)
    else:
        items = []
    if ph_on:
        # look.gapfill.photos: every sentence no clip shows and no scene covers gets its real photo searched now,
        # beside the graphics — the seconds in total can add up while the film still runs dry in one stretch
        # (Hughes 2026-11-11: 120 s of clips for 106 s of slots, 47 s held in its last minute)
        asked_w = {it["w"] for it in items}
        more, _rest = photo_items(engine, job, style, [(s, 0) for s in targets if s["w"] not in asked_w],
                                  fills(job) + items, "3")
        items += more
        if not items:
            log(f"  gap fill (pre-check): {est['pool_s']:.0f} s of material for about {est['slot_s']:.0f} s of "
                f"footage slots, no sentence without its own clip — nothing new asked now")
            return est
    est["asked"] = len(items)
    est["ai"] = why[0] if why and why[0] else "on"
    _wj(gdir(job) / "precheck.json", dict(est, at=time.strftime("%Y-%m-%d %H:%M:%S")))
    no_ai = f" — no AI pictures: {why[0]}" if why and why[0] else ""
    if not items:
        log(f"  gap fill (pre-check): about {est['short_s']:.0f} s short, but nothing can be asked (no sentences "
            f"without material, caps){no_ai}")
        return est
    kinds = {}
    for it in items:
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    log(f"  gap fill (pre-check, stage 3): {est['pool_s']:.0f} s of material for about {est['slot_s']:.0f} s of footage "
        f"slots — {len(items)} new picture(s) asked in ONE batch beside the graphics: "
        + ", ".join(f"{v} {k}" for k, v in kinds.items())
        + f" (FRONTIER_GAP_AI_MAX={ai_max()}, {int(round(reserve() * 100))} % kept for the plan){no_ai}")
    if not background:
        run_batch(engine, job, style, items, "3", log, budget_s=time3_s())
        return est
    stop = threading.Event()
    th = threading.Thread(target=_batch_thread, args=(engine, job, style, items, log, time3_s(), stop),
                          name="gapfill-stage3", daemon=True)
    with _LOCK:
        _RUNS[str(job)] = {"thread": th, "deadline": time.time() + time3_s(), "stop": stop}
    th.start()
    return est


def wait_stage3(job, log=print, until: float = None) -> None:
    """The stage-3 batch is joined: at most until its own deadline and `until` (stage 4's one budget) — then it is
    stopped (what it made counts; the dry run asks again for the rest, a picture already on disk is not paid twice)."""
    with _LOCK:
        r = _RUNS.pop(str(Path(job)), None)
    if r and r["thread"].is_alive():
        end = min(r["deadline"], until if until is not None else time.time() + time_s())
        left = max(0.0, end - time.time())
        log(f"  gap fill: waiting up to {left:.0f} s for the pictures asked in stage 3")
        r["thread"].join(left)
        if r["thread"].is_alive():
            r["stop"].set()
            r["thread"].join(3.0)


def stop_stage3(job, log=None) -> bool:
    """Stop the stage-3 batch of a job whose plan will not take its pictures (a plan from cache, another assembly
    path, the end of the run): nothing more is drawn for it. True when one was running."""
    with _LOCK:
        r = _RUNS.pop(str(Path(job)), None)
    if not r:
        return False
    r["stop"].set()
    if r["thread"].is_alive():
        r["thread"].join(2.0)
        if log:
            log("  gap fill: the stage-3 batch is stopped — this plan does not take new pictures")
    return True


# ── stage 4: the plan ────────────────────────────────────────────────────────────────────────────────────────────────
class Pool:
    """The fills one plan may show, each once, on its own sentence: take(t) gives the nearest fill whose sentence is
    in its kind's window round t (a real photo / frame -45..+6 s, a map -15..+4 s, a drawn one -12..+4 s), the
    film's own material before a drawn picture at the same distance; None when nothing fits — that moment is noted
    in `missing` with the seconds the fallback then held (held())."""

    def __init__(self, engine, job, total: float, rows: list = None):
        self.job = Path(job)
        self.cap = still_cap(engine)
        self.rows = [dict(r) for r in (rows if rows is not None else fills(job))]
        t_of = {}
        for s in sentences(engine, job, total):
            t_of.setdefault(s["w"], s["t0"])
        for r in self.rows:
            ws = r.get("ws") or ([r.get("w")] if r.get("w") is not None else [])
            r["_ats"] = sorted({float(t_of[int(w)]) for w in ws if w is not None and int(w) in t_of})
        self.rows = [r for r in self.rows if r["_ats"]]
        self.used: list = []
        self.missing: list = []
        self.dry = False

    def copy(self) -> "Pool":
        """The pool for a dry run: strict windows only (it asks for pictures where they belong)."""
        p = copy.copy(self)
        p.rows = [dict(r) for r in self.rows]
        p.used, p.missing, p.dry = [], [], True
        return p

    def __len__(self) -> int:
        return len(self.rows)

    def take(self, t: float, avoid=(), near: bool = False):
        """near=True (the real plan only, after a strict take found nothing): WINDOW_NEAR — an unused fill a little
        further from its words before any picture comes back."""
        if near and self.dry:
            return None
        taken = {u["id"] for u in self.used}
        best = None
        for r in self.rows:
            if r["id"] in taken or r["path"] in avoid:
                continue
            lo, hi = (WINDOW_NEAR if near else WINDOW).get(r["kind"], (-45.0, 6.0))
            ds = [a - t for a in r["_ats"] if lo <= a - t <= hi]
            if not ds:
                continue
            d = min(ds, key=abs)
            score = (abs(d) + RANK.get(r["kind"], 3.0), r["id"])
            if best is None or score < best[0]:
                best = (score, r)
        if best is None:
            return None
        r = best[1]
        self.used.append({"id": r["id"], "kind": r["kind"], "path": r["path"], "at": round(t, 2),
                          "off": round(min((a - t for a in r["_ats"]), key=abs), 2), "near": bool(near)})
        return r

    def miss(self, t: float, gap: float) -> int:
        """A moment with no fill (gap: the most it may need); held() sets what the fallback really held there."""
        self.missing.append((round(float(t), 2), round(float(gap), 2)))
        return len(self.missing) - 1

    def held(self, i: int, secs: float) -> None:
        if 0 <= i < len(self.missing):
            self.missing[i] = (self.missing[i][0], round(max(0.0, float(secs)), 2))

    def save(self, log=print, n_shown_twice: int = 0, pictures_again: int = 0) -> dict:
        kinds = {}
        for u in self.used:
            kinds[u["kind"]] = kinds.get(u["kind"], 0) + 1
        miss = [m for m in self.missing if m[1] >= MIN_MISS_S]
        rep = {"shown": len(self.used), "kinds": kinds, "unused": len(self.rows) - len(self.used),
               "missing": len(miss), "missing_s": round(sum(m[1] for m in miss), 1), "missing_at": miss[:40],
               "pictures_twice": n_shown_twice, "pictures_again": int(pictures_again), "used": self.used}
        try:
            _wj(gdir(self.job) / "used.json", rep)
        except OSError:
            pass
        if self.used or miss:
            log(f"  gap fill (FRONTIER_GAP_FILL_NEW): {len(self.used)} new picture(s) on the timeline — "
                + (", ".join(f"{v} {k}" for k, v in kinds.items()) or "none")
                + f"; {rep['unused']} made and not needed"
                + (f"; ⚠ {len(miss)} moment(s) ({rep['missing_s']:.0f} s) still without one — held a little, then "
                   f"{pictures_again} picture(s) came back (pictures_again.json)" if miss else ""))
        return rep


def _spoken(sents: list, tau: float, ok) -> dict:
    """The sentence a picture at second tau is for: the one being spoken (begun at most 12 s ago, or about to begin
    within 4 s — the drawn picture's window), the latest first; one ok() refuses is passed over."""
    cand = [s for s in sents if -12.0 + 0.5 <= s["t0"] - tau <= 4.0 - 0.5 and ok(s)]
    if not cand:
        return None
    before = [s for s in cand if s["t0"] <= tau + 0.5]
    return max(before, key=lambda s: s["t0"]) if before else min(cand, key=lambda s: s["t0"])


def _planned_row(job, it: dict) -> dict:
    """The fills.json row an item WILL have (its file is not there yet) — for the next dry run."""
    if it["kind"] in ("ai", "ai_clip"):
        path = _ai_dest(job, it)
    else:
        path = gdir(job) / it["id"] / f"{it['id']}.jpg"
    return {"id": it["id"], "kind": it["kind"], "path": str(path), "w": it["w"], "ws": it["ws"],
            "place": it.get("place"), "src": it.get("src"), "lon": it.get("lon"), "lat": it.get("lat"),
            "box": it.get("box"), "subject": it.get("subject"), "slug": it.get("slug")}


def plan_rounds() -> int:
    """FRONTIER_GAP_PLAN_ROUNDS (3): dry runs stage 4 may make before its ONE batch — each with the pictures already
    planned in place, since a picture placed moves the moments after it (nothing is drawn between them)."""
    return max(1, _int("FRONTIER_GAP_PLAN_ROUNDS", 3))


def for_plan(engine, job, total: float, mm: list, photos: list, ai_clips: list, pexels_clips: list, style: str,
             dry_run, log=print):
    """The fills for one plan, within ONE stage-4 budget (FRONTIER_GAP_TIME_S): the stage-3 batch joined; the plan's
    dry run (`dry_run(pool) -> [(t, held s)]` — where it found nothing new and how long the fallback held) on what
    is there; for those moments (1.5 s or more) the pictures to make — one per still-cap held, each for the sentence
    spoken then — and the dry run again with them in place (plan_rounds()), all within the caps; then ONE top-up
    batch; the pool the plan takes from. None when the pool holds nothing at all (no sentences, nothing allowed or
    affordable): the planner as before — a picture may come back after the longest time off screen, never a frozen
    minute."""
    job = Path(job)
    budget = time_s()
    try:                                     # look.gapfill.time_s: a look whose fills are slow searches (real photos)
        look_s = float(_look_gap(engine, style).get("time_s") or 0)
    except (TypeError, ValueError):
        look_s = 0.0
    if look_s > budget and not os.environ.get("FRONTIER_GAP_TIME_S", "").strip():
        budget = look_s
    deadline = time.time() + budget
    wait_stage3(job, log, until=deadline)
    if library_on(engine, style):            # waiting for the photo library is not the gaps' own time
        deadline = max(deadline, time.time() + 300.0)
    if not any(r.get("kind") == "real" for r in fills(job)):
        _add(job, real_rows(job, photos))                        # a run resumed past stage 3
    pool = Pool(engine, job, total)
    why: list = []
    items: list = []
    first_missing: list = []
    sents = people = look = known = vocab = None
    cap = still_cap(engine)
    have_w: dict = {}
    for r in fills(job):
        for w in r.get("ws") or []:
            have_w[int(w)] = have_w.get(int(w), 0) + 1
    trial = pool
    for rnd in range(plan_rounds()):
        try:
            missing = list(dry_run(trial.copy()) or [])
        except Exception as e:                                   # noqa: BLE001 - the fills there are
            log(f"  gap fill: the dry run failed ({type(e).__name__}: {str(e)[:100]}) — the pictures made so far")
            if rnd == 0:
                return pool if len(pool) else None
            break
        missing = [(float(t), float(sec)) for t, sec in missing if float(sec) >= MIN_MISS_S]
        if rnd == 0:
            first_missing = list(missing)
        if not missing or time.time() > deadline - 5.0:
            break
        if sents is None:
            sents = sentences(engine, job, total)
            people, look = _people(job), look_of(engine, job, style)
            look["ai_style"] = str(_look_gap(engine, style).get("ai_style") or "")
            known = {} if _look_gap(engine, style).get("maps") is False else known_places(engine, job)
            vocab = name_vocab(job, known)
            ok_ai = ai_on(engine, style) and not state(job).get("no_ai")
            ok_ph = photos_on(engine, style)
            ok_lib = bool(_library(engine, job, style, total, log)) if ok_ph and library_on(engine, style) else False
            deadline = max(deadline, time.time() + 300.0) if ok_lib else deadline   # collecting it is not the gaps' time

            def usable(s_):
                return bool((ok_ai and drawable(s_, people, vocab)) or
                            (known and _places(f"{s_.get('text', '')} {s_.get('subject', '')}", people, known)) or
                            (ok_ph and (ok_lib or photo_subject(s_)[0])))
        targets = []
        for t, sec in missing:                                    # one picture per still-cap the fallback held
            for k in range(max(1, min(12, int(math.ceil(sec / cap - 0.15))))):
                s_ = _spoken(sents, t + k * cap, usable)
                if s_:
                    targets.append(s_)
        targets.sort(key=lambda x: (x["t0"], x["w"]))
        planned = [_planned_row(job, it) for it in items]
        new = plan_items(engine, job, style, targets, len(targets), allow_clips=bool(ai_clips) and not _real_only(
            engine, style), have=fills(job) + planned, frames=False, keep_order=True, stage="4", why=why,
            extra_ai=sum(1 for it in items if it["kind"] in ("ai", "ai_clip"))) if targets else []
        for it in new:                                           # a second picture of a sentence that has one: v + 1
            if it["kind"] in ("ai", "ai_clip"):
                v = have_w.get(it["w"], 0)
                have_w[it["w"]] = v + 1
                it["id"] = f"g{it['w']:03d}_{it['kind']}_{v}"
                if v:
                    s_ = next((x for x in sents if x["w"] == it["w"]), None)
                    p_ = ai_prompt(s_, look, people, v, vocab) if s_ else ""
                    if p_:
                        it["prompt"] = p_
        new = [it for it in new if it["id"] not in {x["id"] for x in items}]
        if not new:
            break
        items += new
        trial = Pool(engine, job, total, rows=fills(job) + [_planned_row(job, it) for it in items])
    ok_, why_ = ai_policy(engine, style)
    if ok_ and state(job).get("no_ai"):
        why_ = f"the image service said no this run — {state(job)['no_ai']}"
    elif ok_ and drawn(job) >= ai_max():
        why_ = f"the AI cap is spent (FRONTIER_GAP_AI_MAX={ai_max()}, {drawn(job)} drawn)"
    elif ok_:
        why_ = next((w for w in reversed(why) if w), "")
    left = deadline - time.time()
    if items and left >= 5.0:
        log(f"  gap fill (stage 4): the plan's dry run found {len(first_missing)} moment(s) "
            f"({sum(sec for _t, sec in first_missing):.0f} s held) with nothing new — {len(items)} picture(s) asked in "
            f"one batch ({left:.0f} s left of FRONTIER_GAP_TIME_S={time_s():.0f})")
        run_batch(engine, job, style, items, "4", log, budget_s=left)
        pool = Pool(engine, job, total)
    elif items:
        log(f"  gap fill: the stage-4 budget is spent (FRONTIER_GAP_TIME_S={time_s():.0f}) — the pictures made so far")
    elif first_missing:
        log(f"  gap fill: the plan still has {len(first_missing)} moment(s) without a new picture — "
            + (why_ or "nothing concrete to draw or map there")
            + f" ({drawn(job)} drawn of FRONTIER_GAP_AI_MAX={ai_max()})")
    if items and (why_ or "").startswith("the AI cap") or (not items and first_missing and "cap" in (why_ or "")):
        log(f"  gap fill: the caps are spent — {why_}")
    if not len(pool):
        log("  gap fill: nothing new could be made for this film (" + (why_ or "no sentence data, nothing to map")
            + ") — the plan as before: a picture may come back, never a frozen minute")
        return None
    return pool


def summary_line(job) -> str:
    """One line for the end of a render (empty when nothing was filled)."""
    job = Path(job)
    used = _rj(gdir(job) / "used.json", {})
    st = state(job)
    if not used and not st.get("batches"):
        return ""
    kinds = (used or {}).get("kinds") or {}
    n_ai = drawn(job)
    return (f"gap fill: {int((used or {}).get('shown') or 0)} new picture(s) on screen ("
            + (", ".join(f"{v} {k}" for k, v in kinds.items()) or "none") + f") · {len(st.get('batches') or [])} "
            f"batch(es) · {n_ai} drawn ≈ ${cost(job):.2f} (ODHAD) · "
            f"{int((used or {}).get('missing') or 0)} moment(s) without one · "
            f"{int((used or {}).get('pictures_again') or 0)} picture(s) came back · "
            f"{int((used or {}).get('pictures_twice') or 0)} photo file(s) twice")
