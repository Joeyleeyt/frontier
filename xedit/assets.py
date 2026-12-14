#!/usr/bin/env python3
"""xedit/assets.py — a composition's inputs as files, cached per job (job/xedit/assets/).

    resolve(engine, job, req, family, look=None, at=None, log=print) -> {src, kind, person, old, source, credit, ...}
                                                                        or None (the director repairs the node)
    ledger(job) -> the job's xedit spend so far ({ai_images, cutouts, vision, usd})

Request kinds (palette.ASSET_KINDS):
  person  real photographs only (photofx.source_photos: Algrow face search + Bing + Commons, Claude-vision pick that
          rejects drawings / watermarks / text / the wrong person) -> min 900 px on the long side -> cut-out (WaveSpeed
          via photofx.cutout) -> the face box comes from xcomp.scene (YuNet) at render time. NEVER an AI likeness.
  face    the same person, head only (cut under the jaw) — GAMBIT tokens.
  photo   a real photograph used whole (a card, a window): Commons first, then the image search; one vision look.
  place   a backplate: a real photo (Commons / image search, vision-checked), else a frame of the job's own footage
          near the composition, else an AI plate in the look's palette (no people, no text, no named person) — EMBER
          always paints its sets (AI) unless a real photo is asked for.
  prop    an object cut-out: a real photo cut out (photofx.source_thing), else an AI studio photo on white -> cut-out.
  doc     a REAL document scan (Commons / NARA results, vision-checked as a genuine record) — never generated; None
          sends the director to typeset factual strips instead.
Hard rules kept here: no AI likeness of a named person, no fabricated "real" record, no watermarks / burned-in text,
B&W / sepia photos stay as they are (looks_old -> "old": the depth pop and colour toning never touch them),
people >= 900 px on the long side.
Exception (Robin 2026-10-15, r13): a person CUT-OUT the photo cropped at its sides is completed by an AI EDIT of that same
photograph (xedit/finish.py: outpainted shoulders/arms, face kept) instead of being dropped; req["colour"] (ROSTER sets it)
colourizes a B&W/sepia cut-out the same way. Prints, cards, plates and documents are never edited.
Family finishing (baked into a copy, the original kept): GAMBIT = grayscale offset print (contrast 1.25, 3 px ink
outline, blue mis-registration), EMBER = amber gradient map (#170C08 / #6B4230 / #F7E4C4, 88 %).
R11 (2026-10-16, the Kim-succession film lost most compositions while the job held verified photos and 45 clips):
the JOB'S OWN verified pictures come before any web search — a person / named photo from real_stills/<subject>/,
photofx's spotlight picks and this job's XEDIT photos (transliterations matched: same_person), an unnamed photo /
place by word overlap with the job's stills and clips (pool_match); a fresh footage frame comes before the archive
names and any AI plate in every family; a person gets 4 tries; a completed figure is judged by person_cut_problem;
a failure while the job had no footage yet is retried once it has some; the caps count per RUN (reset_ledger);
release(recs, t0) gives a dropped composition's pictures back.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
MIN_PERSON_PX = 900
MIN_PLACE_W = 1280
# Robin 10-16 "zvedni limit": 8 AI plates dropped 32 of 33 planned compositions on a North Korea film (few free real
# photos, and a real place is never painted — it gets a neutral plate, which is an AI picture too)
MAX_AI = int(os.environ.get("XEDIT_MAX_AI") or 40)     # AI plates/props per job (kie ~ $0.03 each: 40 ≈ $1.20)
MAX_CUT = int(os.environ.get("XEDIT_MAX_CUT") or 40)   # cut-outs per job (WaveSpeed ~ $0.004 each)
MAX_VISION = int(os.environ.get("XEDIT_MAX_VISION") or 160)    # Claude looks at candidate pictures per job
USD = {"ai": 0.03, "cut": 0.004, "vision": 0.002}      # R7: vision = claude-haiku-5-5 on <= 768 px (xedit/vision.py)
_LOCK = threading.Lock()
# e5 10-24 (XEDIT_EARLY_AT=bank, xedit.dlc.bank_begin): the picture bank sourced beside the footage step has its OWN
# picture-check budget — tonight's stage-3 plan spent all 160 looks and then took 22 footage frames unchecked; the
# bank's looks never eat the ones the footage pass and the gates need. Only while a job's bank phase runs (bank_phase).
MAX_VISION_BANK = int(os.environ.get("XEDIT_BANK_VISION") or 100)
_BANK_PHASE: set = set()                                # resolved job paths whose bank phase runs now


@contextlib.contextmanager
def bank_phase(job):
    """e5: the requests made inside (any thread) belong to `job`'s picture bank: their vision looks count against
    XEDIT_BANK_VISION (ledger "vision_bank"), not this run's MAX_VISION."""
    key = str(Path(job).resolve())
    with _LOCK:
        _BANK_PHASE.add(key)
    try:
        yield
    finally:
        with _LOCK:
            _BANK_PHASE.discard(key)


def in_bank(job) -> bool:
    """e5: `job`'s bank phase runs now (XEDIT_EARLY_AT=bank) — never true with the switch off."""
    return bool(_BANK_PHASE) and job is not None and str(Path(job).resolve()) in _BANK_PHASE


_BANK_STRICT: dict = {}                                 # e5: {job: open bank footage passes} (threads nest)


@contextlib.contextmanager
def bank_footage(job):
    """e5: the bank's footage pass (dlc.finish_pending) — a waiting slot never takes a frame of the film unchecked:
    with this run's picture checks spent, _relevant says no instead of yes (Robin: footage must match narration;
    tonight 22 frames went in unlooked once the 160 looks were gone). Re-plans enter it side by side: counted."""
    key = str(Path(job).resolve())
    with _LOCK:
        _BANK_STRICT[key] = _BANK_STRICT.get(key, 0) + 1
    try:
        yield
    finally:
        with _LOCK:
            n = _BANK_STRICT.get(key, 0) - 1
            if n > 0:
                _BANK_STRICT[key] = n
            else:
                _BANK_STRICT.pop(key, None)

EXACT = """THE EXACT SUBJECT, not its category: when the description names a specific model or type (an aircraft - U-2,
MiG-25, B-52 -, a ship, a vehicle, a missile, a weapon), a specific person, or a specific place / building, the
picture must show THAT one. Check the identifying features (an aircraft's wings, tail, engines, intakes; a face; the
building's shape). Another model of the same kind (a B-57 or an F-104 for a U-2, an F-15 or a MiG-21 for a MiG-25),
another person or another place is NOT a match — answer n = 0 rather than the closest category. Say in "why" what
the picture shows (the model / who / where)."""

VISION_PLACE = """These are {n} pictures an image search found for a documentary composition that needs a BACKPLATE:
"{what}"{era}.
Pick the ONE that works best as a real photograph of that place/scene: a real photo (not a map, drawing, render,
poster, collage, screenshot, AI image or a photo of a screen), no watermark, no logo stamped on it, no caption or text
laid over it, wide (landscape), sharp, and showing that place. People in it are fine only as a crowd, never posing.
Return JSON only: {{"n": 2, "why": "..."}} (n = 1 for the first picture) or {{"n": 0, "why": "..."}} when none works."""
VISION_PLACE = VISION_PLACE.replace("Return JSON only:", EXACT + "\nReturn JSON only:", 1)

VISION_PHOTO = """These are {n} pictures an image search found for a documentary: "{what}"{era}.
Pick the ONE real photograph that shows exactly that: a real photo (not a drawing, render, model, toy, poster, collage,
screenshot, AI image), no watermark, no logo stamped on it, no caption or text laid over it, sharp and big.
Return JSON only: {{"n": 2, "why": "..."}} (n = 1 for the first picture) or {{"n": 0, "why": "..."}} when none works."""
VISION_PHOTO = VISION_PHOTO.replace("Return JSON only:", EXACT + "\nReturn JSON only:", 1)

VISION_DOC = """These are {n} pictures an archive search found for a documentary: "{what}"{era}.
Pick ONE only if it is a scan or photograph of a GENUINE historical document or record (a page, a telegram, a form, a
newspaper page) that matches the description — not a modern reproduction, mock-up, illustration, poster, book cover or
a picture with a watermark. If you are not sure it is the real record, answer n = 0.
Return JSON only: {{"n": 2, "why": "..."}} or {{"n": 0, "why": "..."}}."""
VISION_DOC = VISION_DOC.replace("Return JSON only:", EXACT + "\nReturn JSON only:", 1)


def _slug(s: str, n: int = 48) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")[:n] or "x"


def _key(req: dict, family: str) -> str:
    if str(req.get("kind")) in ("person", "face") and req.get("name"):    # one person = one sourcing per job (the
        base = {"kind": req["kind"], "name": str(req["name"]).strip().lower()}   # inventory and the director share it)
        if req.get("alt"):                                       # R5: a second composition of the same person takes
            base["alt"] = int(req["alt"])                        # ANOTHER photograph (never one picture twice)
        return hashlib.sha1(json.dumps([base, family], sort_keys=True).encode("utf-8")).hexdigest()[:14]
    base = {k: req.get(k) for k in ("kind", "name", "query", "describe", "era", "footage", "ai", "only_footage", "line",
                                    "page") if req.get(k)}
    return hashlib.sha1(json.dumps([base, family], sort_keys=True).encode("utf-8")).hexdigest()[:14]


def _root(job: Path) -> Path:
    d = Path(job) / "xedit" / "assets"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _db(job: Path) -> dict:
    try:
        return json.loads((_root(job) / "assets.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_db(job: Path, db: dict) -> None:
    f = _root(job) / "assets.json"
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(db, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


GLOBAL = Path.home() / ".frontier" / "xedit_assets"            # R7: one subject sourced once across videos


def _global_get(key: str) -> dict:
    """A record another video already sourced for the same request (files in GLOBAL/<key>/), or {}."""
    try:
        rec = json.loads((GLOBAL / "assets.json").read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError):
        return {}
    if not isinstance(rec, dict) or rec.get("error") or not Path(str(rec.get("src", ""))).exists():
        return {}
    return dict(rec, cached_from="other video")


def _global_put(key: str, rec: dict) -> None:
    """Keep a sourced subject for every later video: its files copied under GLOBAL/<key>/ (a frame of one film's
    own footage is never shared)."""
    if not isinstance(rec, dict) or rec.get("error") or rec.get("source") == "job footage" or \
            rec.get("match") is not None:              # R11: a picture matched to THIS film's words stays in it
        return
    try:
        d = GLOBAL / key
        d.mkdir(parents=True, exist_ok=True)
        out = dict(rec)
        for fld in ("src", "orig"):
            v = rec.get(fld)
            if v and Path(str(v)).exists():
                dst = d / f"{fld}_{Path(str(v)).name}"
                if not dst.exists():
                    shutil.copy2(str(v), dst)
                out[fld] = str(dst)
        with _LOCK:
            f = GLOBAL / "assets.json"
            try:
                db = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                db = {}
            db[key] = out
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(json.dumps(db, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(f)
    except OSError:
        pass


# R11 (10-16): the caps count per RUN, not forever per job — a re-run of a job whose first run spent 38 of 40 AI
# images got 2 (and the compositions dropped "budget used up"). One process = one pipeline run (its own run id, the
# ledger resets the first time this run spends on the job); reset_ledger(job) starts a new run explicitly.
# total_usd / runs keep the job's lifetime spend.
_RUN = f"{os.getpid()}-{int(time.time())}"
_RUNS: dict = {}                                                 # {job: run id}


def _run_of(job: Path) -> str:
    return _RUNS.setdefault(str(Path(job).resolve()), _RUN)


def _current(lg, job: Path) -> dict:
    """This run's ledger: the stored one when it is this run's, else a fresh one carrying the lifetime totals."""
    run = _run_of(job)
    lg = dict(lg) if isinstance(lg, dict) else {}
    if lg.get("run") == run:
        return lg
    return {"ai_images": 0, "cutouts": 0, "vision": 0, "usd": 0.0, "run": run, "since": time.strftime("%Y-%m-%d %H:%M:%S"),
            "runs": int(lg.get("runs") or (1 if lg else 0)) + 1,
            "total_usd": round(float(lg.get("total_usd", lg.get("usd", 0)) or 0), 3)}


def ledger(job: Path) -> dict:
    """This run's xedit spend on the job ({ai_images, cutouts, vision, usd, run, runs, total_usd})."""
    return _current(_db(job).get("_ledger"), job)


def reset_ledger(job: Path, run: str = None) -> dict:
    """R11: start a new budget run for this job (the caps count again from 0; the lifetime total is kept) and forget
    which pictures this process handed out for it. Call once where a pipeline run starts."""
    job = Path(job)
    with _LOCK:
        _RUNS[str(job.resolve())] = run or f"{_RUN}-{hashlib.sha1(str(time.time()).encode()).hexdigest()[:6]}"
        _FRAMES_GIVEN.pop(str(job.resolve()), None)
        db = _db(job)
        db["_ledger"] = _current(db.get("_ledger"), job)
        _save_db(job, db)
        return dict(db["_ledger"])


def _spend(job: Path, what: str, n: int = 1) -> bool:
    """Count a paid call; False when this run's cap for the job is reached (the request then falls back / fails)."""
    with _LOCK:
        db = _db(job)
        lg = _current(db.get("_ledger"), job)
        field = {"ai": "ai_images", "cut": "cutouts", "vision": "vision"}[what]
        cap = {"ai": MAX_AI, "cut": MAX_CUT, "vision": MAX_VISION}[what]
        if what == "vision" and _BANK_PHASE and in_bank(job):     # e5: the picture bank's own looks
            field, cap = "vision_bank", MAX_VISION_BANK
        if lg.get(field, 0) + n > cap:
            return False
        lg[field] = lg.get(field, 0) + n
        lg["usd"] = round(float(lg.get("usd", 0)) + USD[what] * n, 3)
        lg["total_usd"] = round(float(lg.get("total_usd", 0)) + USD[what] * n, 3)
        db["_ledger"] = lg
        _save_db(job, db)
        return True


def vision_left(job: Path) -> bool:
    """10-21: are Claude's looks at candidate pictures left in this run? A web picture is never used unchecked, so once
    they are spent, a search (12 candidates downloaded a query, up to 6 queries a picture) and the better-archive-names
    call only cost time — thomasb's stage 2 ran 418 min with the budget gone. False skips them."""
    if _BANK_PHASE and in_bank(job):                              # e5: the picture bank's own budget
        return int(ledger(job).get("vision_bank", 0)) < MAX_VISION_BANK and not _hurried(job)
    return int(ledger(job).get("vision", 0)) < MAX_VISION and not _hurried(job)


def _hurried(job) -> bool:
    """10-22: past 60 % of this job's XEDIT time budget (dlc.hurry) — no new web search or AI picture, the job's own
    pictures and its footage frames only."""
    try:
        from xedit import dlc as _dlc
        return _dlc.hurry(job, 0.6)
    except Exception:                                            # noqa: BLE001 - no clock: never hurried
        return False


def _ceiling60(job) -> bool:
    """d3 (XEDIT_CEILING, dlc.ceiling): the 60-% rule also where it was asked only once at the start — an AI completion
    of a cropped cut-out (finish.complete_person) and the 2nd-4th archive query of _real_alternatives. False with
    XEDIT_CEILING=0 (as before) and for the cold open's own requests (cold_open; XEDIT_COLD_OPEN_ALWAYS=0: them too)."""
    try:
        if getattr(_TL, "cold", False) and os.environ.get("XEDIT_COLD_OPEN_ALWAYS", "1") != "0":
            return False                         # its dossier sequences need a person: past 60 % (no web search) the
        from xedit import dlc as _dlc            # job's own edge-cropped photos are completed (r13), not dropped
        return _dlc.ceiling_on() and _hurried(job)
    except Exception:                                            # noqa: BLE001
        return False


@contextlib.contextmanager
def cold_open(on: bool = True):
    """d3: the asset requests made inside (this thread) are the cold open's — designed past XEDIT's time budget
    (XEDIT_COLD_OPEN_ALWAYS), so the XEDIT_CEILING 60-% rule (_ceiling60) spares them."""
    old = getattr(_TL, "cold", False)
    _TL.cold = bool(on) or old
    try:
        yield
    finally:
        _TL.cold = old


def _ai_spend(job, log=None) -> bool:
    """One AI picture for a cut-out's completion / colour: within this run's cap, and not past 60 % of the clock (d3)."""
    if _ceiling60(job):
        if log is not None:
            log("    xedit assets: the time budget is past 60 % — no AI completion (XEDIT_CEILING)")
        return False
    return _spend(job, "ai")


def _size(p: Path) -> tuple:
    from PIL import Image
    with Image.open(p) as im:
        return im.size


def _json(raw: str) -> dict:
    t = re.sub(r"```(?:json)?", "", str(raw or ""))
    a, b = t.find("{"), t.rfind("}")
    try:
        return json.loads(t[a:b + 1]) if 0 <= a < b else {}
    except ValueError:
        return {}


def _vision_pick(engine, job: Path, prompt: str, files: list, log) -> int:
    """1-based index Claude picks among files, 0 = none (also when vision is unavailable: no unchecked picture)."""
    if not files or engine is None or not hasattr(engine, "claude_vision"):
        return 0
    if not _spend(job, "vision"):
        log("    xedit assets: vision budget for this job used up")
        return 0
    try:
        from xedit import vision as _V              # R7: downscaled, cached, the cheap model
        # R7: a pick among several candidates needs no 768 px — 512 px halves the image tokens (v7c: 43 picks $0.33)
        raw = _V.look(engine, prompt, [Path(f) for f in files], kind="xedit.assets", max_tokens=300,
                      side=512 if len(files) >= 3 else None)
        n = int((_json(raw) or {}).get("n") or 0)
        return n if 1 <= n <= len(files) else 0
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - unchecked = not used
        log(f"    xedit assets: vision look failed ({type(e).__name__}: {str(e)[:100]})")
        return 0


def thumb_in_border(path, need: int) -> bool:
    """R11: a picture whose own content (inside a white / flat border) is under `need` px on its long side."""
    try:
        from xedit import stills as _S
        box, share = _S.content_box(str(path))
    except Exception:                                            # noqa: BLE001
        return False
    return box is not None and share < _S.PAD_SHARE and max(box[2] - box[0], box[3] - box[1]) < need


# f1_stage3 10-24 (q7c "The Man Who Sold the Eiffel Tower Twice", MEASURED from the job's file times): _fetch downloaded
# a search's candidates ONE AFTER ANOTHER, and one candidate often took ~61 s inside photofx.fetch_image (the gaps are
# 61-62 s; most likely the url refused, the Algrow importer's 60-s timeout, then the thumbnail). The bank's footage
# pass made 35 such candidate lists (1516 s of download spans, 1083 s of them >= 20-s stalls), and the bank's top-up
# spent 480 s on ONE fill composition: two chains of 61-s downloads (cand_alt/cand_00..11 from 3468 to 3867 s) — the
# video waited 681 s for the bank at stage 3, and that wait ate XEDIT's whole budget (0.0 min left: 21 of 37
# compositions dropped by the stills gate, not one re-planned). XEDIT_FETCH_PAR (default 4): the candidates of one
# search are downloaded side by side; what is KEPT is exactly what the sequential loop keeps — the candidates are judged in their
# own order (size, landscape, the border rule) and the first `keep` that pass are returned, so the vision pick sees the
# same pictures in the same order. A sliding window, never the whole list at once (review 10-24: queued all at once,
# 12 candidates for keep=6 made 12 downloads, 6 thrown away — abandoned 61-s stalls held the process' slots and each
# refused url asked Algrow's importer once more): at most XEDIT_FETCH_PAR downloads, and at most ONE more than the
# pictures still needed, so a list that passes stops with at most one download too many. Once the loop has its
# pictures, a download still waiting for a slot never starts (its stop flag); one already running finishes in the
# background into its own file (written whole, then renamed: never half a file).
# XEDIT_FETCH_MAX (default 12): downloads at once in the whole process (the bank's 6 requests side by side, each with
# its own window): a big Commons file is decoded whole (~50 MB), next to Chromium on a 16-GB Mac. XEDIT_FETCH_HOST
# (default 6): at once from one host — the bank's 6 requests one download each reached 6 on upload.wikimedia.org before
# this, and Wikimedia's 429 is retried once only (photofx.fetch_image), so the load on one host stays what it was.
# =1 (XEDIT_FETCH_PAR): one after another, as before.
_FETCH_LOCK = threading.Lock()
_FETCH_SEM: dict = {}
_HOST_SEM: dict = {}


def _fetch_par() -> int:
    try:
        return max(1, int(os.environ.get("XEDIT_FETCH_PAR") or 4))
    except ValueError:
        return 4


def _fetch_sem():
    try:
        n = max(1, int(os.environ.get("XEDIT_FETCH_MAX") or 12))
    except ValueError:
        n = 12
    with _FETCH_LOCK:
        if n not in _FETCH_SEM:
            _FETCH_SEM[n] = threading.BoundedSemaphore(n)
        return _FETCH_SEM[n]


def _host_sem(url):
    """XEDIT_FETCH_HOST: the slots of the candidate url's host (one per host, the whole process)."""
    try:
        n = max(1, int(os.environ.get("XEDIT_FETCH_HOST") or 6))
    except ValueError:
        n = 6
    try:
        from urllib.parse import urlsplit
        host = (urlsplit(str(url or "")).hostname or "").lower()
    except ValueError:
        host = ""
    with _FETCH_LOCK:
        if (host, n) not in _HOST_SEM:
            _HOST_SEM[(host, n)] = threading.BoundedSemaphore(n)
        return _HOST_SEM[(host, n)]


def _fetch_one(c: dict, dest: Path, whole: bool = False, stop=None):
    """One candidate as dest (photofx.fetch_image), or None. whole (the side-by-side downloads): written to a part file
    and renamed — a download the loop no longer waits for never leaves half a picture under dest; `stop` (an Event)
    set while it waits for its slots: never downloaded (the loop has its pictures)."""
    import photofx
    if dest.exists():
        return dest
    if not whole:
        return photofx.fetch_image(c, dest, min_side=300)
    if stop is not None and stop.is_set():
        return None
    part = dest.with_name(f".{dest.stem}.{threading.get_ident()}.part.jpg")
    with _host_sem((c or {}).get("url")), _fetch_sem():          # the host first: a wait for it holds no process slot
        if stop is not None and stop.is_set():
            return None
        try:
            p = photofx.fetch_image(c, part, min_side=300)
            if not p or not Path(p).exists():
                return None
            if dest.exists():                    # another download of the same file got there first
                return dest
            os.replace(str(p), str(dest))
            return dest
        finally:
            part.unlink(missing_ok=True)


def _fetch(cands: list, folder: Path, min_w: int, min_long: int, keep: int = 6, landscape: bool = False) -> list:
    """Download candidates (photofx.fetch_image); [(cand, path)] that are big enough. f1_stage3: a window of
    XEDIT_FETCH_PAR at a time, one more than still needed at most (the same pictures as one after another)."""
    out = []
    folder.mkdir(parents=True, exist_ok=True)
    todo = list(enumerate(cands[:keep * 2]))
    par = min(_fetch_par(), len(todo))
    ex, futs, stop = None, {}, threading.Event()
    if par > 1:
        from concurrent.futures import ThreadPoolExecutor
        ex = ThreadPoolExecutor(max_workers=par, thread_name_prefix="xfetch")

    def window(j):                               # candidates j.. : par at most, still needed + 1 at most
        for x in range(j, min(len(todo), j + min(par, keep - len(out) + 1))):
            if x not in futs:
                k, c = todo[x]
                futs[x] = ex.submit(_fetch_one, c, folder / f"cand_{k:02d}.jpg", True, stop)
    try:
        for j, (k, c) in enumerate(todo):
            dest = folder / f"cand_{k:02d}.jpg"
            try:
                if ex is not None:
                    window(j)
                    p = futs.pop(j).result()
                else:
                    p = _fetch_one(c, dest)
            except Exception:                                    # noqa: BLE001
                p = None
            got = _fetch_keep(c, p, min_w, min_long, landscape)
            if got is None:
                continue
            out.append(got)
            if len(out) >= keep:
                break
    finally:
        stop.set()                               # what still waits for a slot never starts
        if ex is not None:
            ex.shutdown(wait=False, cancel_futures=True)
    return out


def _fetch_keep(c: dict, p, min_w: int, min_long: int, landscape: bool):
    """(cand, path) when the downloaded candidate `p` is big enough (the picture's own size), else None."""
    if not p or not Path(p).exists():
        return None
    try:
        w, h = _size(Path(p))
    except Exception:                                            # noqa: BLE001 - not an image after all
        Path(p).unlink(missing_ok=True)
        return None
    if w < min_w or max(w, h) < min_long or (landscape and w < h * 1.15):
        return None
    try:                                         # R11 (Robin 10-16: a 300 px thumbnail inside an 1800 px white file):
        from xedit import stills as _S           # the size that counts is the picture's own, not its border's
        box, share = _S.content_box(str(p))
        if box is not None and share < _S.PAD_SHARE:
            bw, bh = box[2] - box[0], box[3] - box[1]
            if bw < min_w or max(bw, bh) < min_long:
                return None
            from PIL import Image
            tp = Path(p).with_name(f"{Path(p).stem}_trim.jpg")
            if not tp.exists():
                with Image.open(str(p)) as im:
                    im.convert("RGB").crop(box).save(tp, quality=93)
            p = tp
    except Exception:                            # noqa: BLE001 - measured as it is
        pass
    return c, Path(p)


def _search(query: str, commons_first: bool = True, n: int = 12) -> list:
    import photofx
    got = []
    if commons_first:
        got += photofx.commons_search(query, n=n)
    if len(got) < 6:
        try:
            got += photofx.image_search(query, n=n)
        except Exception:                                        # noqa: BLE001 - Commons alone then
            pass
    seen, out = set(), []
    for c in got:
        if c.get("url") and c["url"] not in seen:
            seen.add(c["url"])
            out.append(c)
    return out


# ── family finishing (copies; the original is kept) ────────────────────────────────────────────────────────────────
def offset_print(src: Path, dest: Path, contrast: float = 1.25) -> Path:
    """GAMBIT screen print: grayscale, contrast, levels 10..242, 3 px ink outline, 2 px blue offset (+3, +3)."""
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    im = Image.open(src).convert("RGBA")
    a = im.getchannel("A")
    g = ImageOps.grayscale(im.convert("RGB"))
    g = ImageEnhance.Contrast(g).enhance(contrast)
    g = g.point(lambda v: int(10 + v * (232 / 255)))
    out = Image.new("RGBA", (im.width + 8, im.height + 8), (0, 0, 0, 0))
    ring = a.filter(ImageFilter.MaxFilter(7))
    blue = Image.new("RGBA", im.size, (26, 43, 224, 255))
    out.paste(blue, (5, 5), a)
    ink = Image.new("RGBA", im.size, (10, 10, 10, 255))
    out.paste(ink, (2, 2), ring)
    body = Image.merge("RGBA", (g, g, g, a))
    out.alpha_composite(body, (2, 2))
    out.save(dest, "PNG")
    return dest


def amber_tone(src: Path, dest: Path, amt: float = 0.88) -> Path:
    """EMBER: luminance through the amber gradient #170C08 / #6B4230 / #F7E4C4, mixed at amt; alpha kept."""
    from PIL import Image
    im = Image.open(src).convert("RGBA")
    rgb = im.convert("RGB")
    lum = rgb.convert("L")
    stops = [(0, (0x17, 0x0C, 0x08)), (128, (0x6B, 0x42, 0x30)), (255, (0xF7, 0xE4, 0xC4))]
    lut = [[], [], []]
    for v in range(256):
        (a0, c0), (a1, c1) = (stops[0], stops[1]) if v <= 128 else (stops[1], stops[2])
        f = (v - a0) / max(1, a1 - a0)
        for i in range(3):
            lut[i].append(int(c0[i] + (c1[i] - c0[i]) * f))
    toned = Image.merge("RGB", [lum.point(lut[i]) for i in range(3)])
    mixed = Image.blend(rgb, toned, amt)
    r, g, b = mixed.split()
    Image.merge("RGBA", (r, g, b, im.getchannel("A"))).save(dest, "PNG")
    return dest


def cut_quality(path: Path, person: bool = False) -> str:
    """'' or why a cut-out would look broken on screen (Robin 10-15 gate: "crumpled paper-like jet", "person cropped at
    the frame edge"): the subject cut by the photo's left/right edge (a person), the mask in many pieces, or a ragged
    outline (perimeter far above a solid shape's)."""
    try:
        import numpy as np
        from PIL import Image
        im = Image.open(path)
        if im.mode != "RGBA":
            return ""
        a = np.asarray(im.getchannel("A").resize((max(8, im.width // 4), max(8, im.height // 4))), np.uint8) > 100
        if a.sum() < 200:
            return "almost nothing was cut out"
        ys, xs = np.where(a)
        h, w = a.shape
        if person and (xs.min() <= 0.01 * w or xs.max() >= 0.99 * w - 1):
            return "the person is cut by the photo's edge"
        import cv2
        n, lab, stats, _c = cv2.connectedComponentsWithStats(a.astype(np.uint8), connectivity=8)
        areas = sorted(stats[1:, cv2.CC_STAT_AREA], reverse=True)
        if not areas or areas[0] < 0.85 * sum(areas):
            return "the cut-out falls apart into pieces"
        cnts, _h = cv2.findContours(a.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        c = max(cnts, key=cv2.contourArea)
        area, per = cv2.contourArea(c), cv2.arcLength(c, True)
        hull = cv2.contourArea(cv2.convexHull(c)) or 1
        if area > 0 and per * per / (4 * 3.1416 * area) > (40 if person else 28) and area / hull < 0.55:
            return "a ragged, torn-looking outline"
        return ""
    except Exception:                                            # noqa: BLE001 - unsure: keep it (the vision gate looks)
        return ""


EDGE = "the person is cut by the photo's edge"


def person_cut_problem(path, kind: str = "person", completed: bool = None) -> str:
    """cut_quality for a person / face cut-out as the pipeline uses it (R11 10-16): a figure finish.complete_person
    completed (finished_*.png) is judged on its real outline — its bbox margin is a few px, under the 1 % that
    cut_quality allows at quarter scale, so a whole completed Kim Jong-un read "cut by the photo's edge" and was dropped;
    finish.side_cut(tol=0.004) says whether it really touches a side. A FACE is a head crop (tight by design): the edge
    rule never applies to it."""
    why = cut_quality(Path(path), person=True)
    if why != EDGE:
        return why
    if kind == "face":
        return ""
    if completed is None:
        completed = "finished_" in Path(str(path)).name
    if completed:
        try:
            from xedit import finish
            if not finish.side_cut(Path(path), tol=0.004):
                return ""
        except Exception:                                        # noqa: BLE001
            pass
    return why


def crop_alpha(path: Path, margin: float = 0.02) -> Path:
    """A cut-out trimmed to its opaque part (+ a small margin): a person then fills the window/height a skill gives it
    (run 3: a full-body cut-out with 70 % empty canvas stood tiny in a GAMBIT window)."""
    from PIL import Image
    try:
        im = Image.open(path)
        if im.mode != "RGBA":
            return path
        bb = im.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
        if not bb:
            return path
        w, h = im.size
        if (bb[2] - bb[0]) * (bb[3] - bb[1]) > 0.92 * w * h:
            return path
        mx, my = int(margin * w), int(margin * h)
        box = (max(0, bb[0] - mx), max(0, bb[1] - my), min(w, bb[2] + mx), min(h, bb[3] + my))
        dest = path.with_name(path.stem + "__crop.png")
        if not dest.exists():
            im.crop(box).save(dest, "PNG")
        return dest
    except Exception:                                            # noqa: BLE001 - the cut-out as it is
        return path


def _finish(path: Path, family: str, kind: str) -> Path:
    if kind in ("person", "face", "prop"):
        path = crop_alpha(path)
    if kind not in ("person", "face", "prop") or family not in ("gambit", "ember"):
        return path
    dest = path.with_name(path.stem + f"__{family}.png")
    if dest.exists():
        return dest
    try:
        return offset_print(path, dest) if family == "gambit" else amber_tone(path, dest)
    except Exception:                                            # noqa: BLE001 - the plain cut-out then
        return path


def head_crop(cut: Path, dest: Path) -> Path:
    """The head of a person cut-out, cut a little under the jaw (YuNet face box from xcomp.face_info)."""
    from PIL import Image
    from xedit import xcomp
    fi = xcomp.face_info(cut)
    im = Image.open(cut).convert("RGBA")
    if not fi:
        raise ValueError("no face in the cut-out")
    x, y, w, h = fi["box"]
    W, H = im.size
    x0, x1 = max(0, (x - 0.55 * w) * W), min(W, (x + 1.55 * w) * W)
    y0, y1 = max(0, (y - 0.75 * h) * H), min(H, (y + 1.12 * h) * H)
    head = im.crop((int(x0), int(y0), int(x1), int(y1)))
    bb = head.getchannel("A").getbbox()
    (head.crop(bb) if bb else head).save(dest, "PNG")
    return dest


# ── resolvers ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _person(engine, job, req, folder: Path, log, head: bool = False) -> dict:
    import photofx
    name = str(req.get("name") or req.get("query") or "").strip()
    if not name:
        raise ValueError("a person request needs a name")
    query = str(req.get("query") or name)
    alt = int(req.get("alt") or 0)
    from xedit import stills as _st
    excl = [str(x) for x in (req.get("exclude") or [])]

    def fresh(photo: str) -> bool:                  # R5: not a photograph earlier compositions of this film show
        return not (alt and excl) or not any(_st.same_pic(photo, x) for x in excl)

    def big_enough(photo: str) -> bool:
        try:
            return max(_size(Path(photo))) >= MIN_PERSON_PX
        except Exception:                            # noqa: BLE001 - not a readable picture
            return False

    tries = 4 + alt                                 # R11: four candidates (two lost Kim Jong-un to two cropped photos)
    tried, state = [], {"why": "", "n": 0}

    def attempt(p: dict):
        """The clean cut-out of one candidate photo, or None (state["why"] says why)."""
        state["n"] += 1
        tried.append(p["photo"])
        if p.get("cut") and Path(p["cut"]).exists() and not person_cut_problem(p["cut"]) and not req.get("colour"):
            return Path(p["cut"])                   # R11: photofx's spotlight cut it already (no new cut-out)
        if not _spend(job, "cut"):                  # the verified photo still counts (inventory: photo yes / cut-out no)
            raise ValueError(f"no clean cut-out of {name!r} (the cut-out budget for this job is used up)")
        c = photofx.cutout(p["photo"], folder / "cut", log=log)
        why = cut_quality(c, person=True)           # a person cut by the photo's own edge reads "cropped" on screen
        if why == EDGE and req.get("complete", True) is not False:
            # Robin 10-15 (r13): complete the cropped figure (outpaint shoulders/arms of the SAME photo) instead of dropping it
            from xedit import finish
            c2 = finish.complete_person(c, folder / "finish", colour=bool(req.get("colour")), log=log,
                                        spend=lambda: _ai_spend(job, log))
            if c2 != c and not person_cut_problem(c2, completed=True):
                c, why = c2, ""
        elif not why and req.get("colour"):         # a B&W hero the template wants in colour (ROSTER): same photo, colour only
            from xedit import finish
            c = finish.complete_person(c, folder / "finish", colour=True, complete=False, log=log,
                                       spend=lambda: _ai_spend(job, log))
        state["why"] = why
        return None if why else Path(c)

    best, cut = None, None
    # R11 (10-16): the job's OWN verified photographs of this person first (real_stills/<subject>/, photofx's spotlight
    # picks, this job's XEDIT photos of the same name — transliterations matched) — the web search only after them
    own = [p for p in job_person_photos(job, name) if big_enough(p["photo"]) and fresh(p["photo"])]
    for p in own:
        if state["n"] >= tries:
            break
        c = attempt(p)
        if c:
            best, cut = p, c
            break
    if best:
        log(f"    xedit asset person {name!r}: the job's own photo {Path(best['photo']).parent.name}/"
            f"{Path(best['photo']).name}")
    if not best and state["n"] < tries and not _hurried(job):
        from xedit import vision as _V             # R7: photofx's picks through the cheap, cached door
        try:
            picks = photofx.source_photos(_V.Engine(engine, "photofx.pick", getattr(engine, "SCRIPT_MODEL", None)), name, query,
                                          folder, n=3 + 2 * alt, min_w=560, faces=True)
        except ValueError:
            if not own:
                raise
            picks = []
        big = [p for p in picks if big_enough(p["photo"]) and fresh(p["photo"])
               and not thumb_in_border(p["photo"], MIN_PERSON_PX)
               and not any(str(p["photo"]) == t or _st.same_pic(str(p["photo"]), t) for t in tried)]
        if not big and not own:
            raise ValueError(f"no photo of {name!r} with {MIN_PERSON_PX} px on its long side"
                             + (" that the film has not shown already" if alt else ""))
        for p in big:
            if state["n"] >= tries:
                break
            c = attempt(p)
            if c:
                best, cut = p, c
                break
    if not best:
        raise ValueError(f"no clean cut-out of {name!r} ({state['why'] or 'no usable photo'})")
    src = head_crop(cut, folder / "head.png") if head else cut
    return {"src": str(src), "orig": best["photo"], "person": True, "old": bool(photofx.looks_old(best["photo"])),
            "source": best.get("source", ""), "url": best.get("url", ""), "credit": best.get("title", ""),
            "completed": "finished_" in Path(str(cut)).name, "job": bool(best.get("job"))}


def _photo(engine, job, req, folder: Path, log, prompt: str = VISION_PHOTO, min_long: int = 900, at=None) -> dict:
    if req.get("name") and not req.get("query_only"):            # a named person shown whole: the photos photofx already
        import photofx                                           # verified (named in their captions), not a fresh search
        own = job_photo_for(job, str(req["name"]), at, min_long)  # R11: the job's own verified photos of them first
        if own:
            log(f"    xedit asset photo {req['name']!r}: the job's own photo {Path(own['src']).parent.name}/"
                f"{Path(own['src']).name}")
            return own
        if _hurried(job):
            raise ValueError(f"no picture of {req['name']!r} in the job — the XEDIT time budget allows no web search")
        try:
            from xedit import vision as _V
            picks = photofx.source_photos(_V.Engine(engine, "photofx.pick", getattr(engine, "SCRIPT_MODEL", None)), str(req["name"]),
                                          str(req.get("query") or req["name"]), folder, n=3,
                                          min_w=560, faces=True)
            for p in picks:
                if max(_size(Path(p["photo"]))) >= min_long and not _taken(job, p["photo"], at) \
                        and not thumb_in_border(p["photo"], min_long):
                    return {"src": p["photo"], "person": False, "old": bool(photofx.looks_old(p["photo"])),
                            "source": p.get("source", ""), "url": p.get("url", ""), "credit": p.get("title", "")}
        except Exception as e:                                   # noqa: BLE001 - a plain search then
            log(f"    xedit assets: no verified photo of {req['name']!r} ({str(e)[:80]})")
    what = str(req.get("query") or req.get("describe") or req.get("name") or "").strip()
    if not what:
        raise ValueError("a photo request needs a query")
    era = f" ({req['era']})" if req.get("era") else ""
    if not vision_left(job):                     # 10-21: nothing found on the web could be checked — not searched
        if at is not None and not req.get("name"):
            fr = _footage_try(engine, job, at, folder, what, log)
            if fr:
                return fr
        raise ValueError(f"no real, clean picture of {what!r} — this run's picture-check budget is used up")
    got = _fetch(_search(what), folder, 480, min_long, keep=6)
    n = _vision_pick(engine, job, prompt.format(n=len(got), what=what, era=era), [p for _, p in got], log) if got else 0
    if not n:                                    # R6: the archive's own names before giving up (a real thing only)
        if at is not None and not req.get("name"):
            # R11: the film's own footage at these seconds (real, on these words) before the archive names
            fr = _footage_try(engine, job, at, folder, what, log)
            if fr:
                return fr
        alt = _real_alternatives(engine, job, what, era, folder, log, prompt=prompt, min_w=min_long)
        if alt:
            return alt
        simple = simpler_query(what)             # R10: "Korean People's Army general staff meeting 1990s" found
        if simple and simple.lower() != what.lower():   # nothing; "Korean People's Army" finds the army
            got2 = _fetch(_search(simple), folder / "simple", 480, min_long, keep=6)
            n2 = _vision_pick(engine, job, prompt.format(n=len(got2), what=simple, era=era), [q for _, q in got2],
                              log) if got2 else 0
            if n2:
                c, q = got2[n2 - 1]
                import photofx
                log(f"    xedit assets: {what!r} found as the simpler {simple!r}")
                return {"src": str(q), "person": False, "old": bool(photofx.looks_old(q)), "source": c.get("source", ""),
                        "url": c.get("url", ""), "credit": c.get("title", ""), "simpler": simple}
        raise ValueError(f"no real, clean picture of {what!r}")
    c, p = got[n - 1]
    import photofx
    return {"src": str(p), "person": False, "old": bool(photofx.looks_old(p)), "source": c.get("source", ""),
            "url": c.get("url", ""), "credit": c.get("title", "")}


_GENERIC = re.compile(r"\b(official|portrait|photo(?:graph)?s?|picture|image|archive|archival|historic(?:al)?|"
                      r"vintage|old|black and white|b&w|colou?r|high resolution|hd|close-?up|meeting|ceremony|"
                      r"interior|exterior|building|headquarters|scene|view|footage|still|in|at|of|the|a|an|and|with|"
                      r"during|on|from)\b", re.I)


def simpler_query(what: str) -> str:
    """R10: the thing a long picture request is about, as an archive names it — the longest run of capitalised words
    (Korean People's Army, Kim Jong-un, Hwasong-17) or, without one, the request without its years and its generic
    words, at most 4 words. "" when nothing simpler is left."""
    w = re.sub(r"\b(1[89]\d\d|20\d\d)s?\b|\b(?:january|february|march|april|may|june|july|august|september|"
               r"october|november|december)\b", " ", str(what or ""), flags=re.I)
    runs = list(re.finditer(r"(?:[A-Z][\w'’.-]*|\d[\w-]*)(?:\s+(?:of\s+|the\s+)?(?:[A-Z][\w'’.-]*|\d[\w-]*))*", w))
    runs = [m for m in runs if len(m.group(0).strip()) >= 3 and not re.fullmatch(r"\d+", m.group(0).strip())]
    if runs:
        m = max(runs, key=lambda m: (len(m.group(0).split()), len(m.group(0))))
        best = m.group(0).strip()
        if len(best.split()) >= 2 or len(best) >= 5:
            # the thing it names: up to 2 plain words right after it (North Korea textile factory), else before it
            after = re.match(r"((?:\s+[a-z][\w-]*){1,2})", w[m.end():])
            near = [x for x in (after.group(1).split() if after else []) if not _GENERIC.fullmatch(x)]
            if not near:
                before = re.search(r"((?:[a-z][\w-]*\s+){1,2})$", w[:m.start()])
                near_b = [x for x in (before.group(1).split() if before else []) if not _GENERIC.fullmatch(x)]
                return " ".join(near_b + [best])[:80]
            return " ".join([best] + near)[:80]
    rest = " ".join(x for x in _GENERIC.sub(" ", w).split() if len(x) > 1)
    return " ".join(rest.split()[:4])[:80]


# R10/R11: {job: {source file: [the composition seconds it was given for]}} — never one picture twice in a composition,
# never one frame twice nearby, a job photo not in two compositions; release() gives a dropped composition's back
_FRAMES_GIVEN: dict = {}
SAME_COMP = 1.0                 # two requests this close in time belong to one composition (director: at = t0 / t0 + 0.5)
_TL = threading.local()         # R11: _TL.no_footage — this request failed while the job had no footage yet


def _given(job: Path) -> dict:
    return _FRAMES_GIVEN.setdefault(str(Path(job).resolve()), {})


def _given_now(job: Path) -> dict:
    """A copy of this job's hand-outs, taken under the lock. director.resolve_assets sources 3 requests at once and
    _lookalikes hashes pictures (file reads) while it walks the hand-outs: another thread's _claim added one under it —
    "RuntimeError: dictionary changed size during iteration" while sourcing a photo (thomasb's log, 10-18)."""
    with _LOCK:
        return {p: list(v) for p, v in _given(job).items()}


def _rec_paths(rec: dict) -> list:
    return [str(rec[k]) for k in ("from", "orig", "src") if isinstance(rec, dict) and rec.get(k)]


def _give(job: Path, paths, at) -> None:
    if at is None:
        return
    with _LOCK:
        g = _given(job)
        for p in paths or []:
            if p:
                lst = g.setdefault(str(p), [])
                if not any(abs(x - float(at)) < 1e-6 for x in lst):
                    lst.append(float(at))


_VH: dict = {}


def _vhash(path):
    """R11: a 64-bit difference hash of a picture (the same photo downloaded twice — "Kim Yo-jong" and "Kim Jo-čong"
    folders, 'Armáda…' 1:15 / 1:20 / 2:27 — is one picture), cached by path + mtime; None when unreadable."""
    try:
        key = (str(path), Path(str(path)).stat().st_mtime)
    except OSError:
        return None
    if key in _VH:
        return _VH[key]
    h = None
    try:
        from PIL import Image
        with Image.open(str(path)) as im:
            g = im.convert("L").resize((9, 8))
            px = list(g.getdata())
        h = 0
        for r in range(8):
            for c in range(8):
                h = (h << 1) | (1 if px[r * 9 + c] > px[r * 9 + c + 1] else 0)
    except Exception:                                            # noqa: BLE001
        h = None
    _VH[key] = h
    return h


def _same_picture(a, b) -> bool:
    if str(a) == str(b):
        return True
    ha, hb = _vhash(a), _vhash(b)
    return ha is not None and hb is not None and bin(ha ^ hb).count("1") <= 6


def _lookalikes(g: dict, path) -> list:
    """The given pictures that ARE this picture (same file, or the same photo under another name)."""
    out = [str(path)] if g.get(str(path)) else []
    if str(path).lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
        out += [p for p in g if p != str(path) and g.get(p) and p.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                and _same_picture(p, path)]
    return out


def _taken(job: Path, path, at, anywhere: bool = False) -> bool:
    """True when this picture was given to THIS composition already (`at` within SAME_COMP s) — or, `anywhere`, to any
    other composition of the job too. R11: the same photo under another file name counts as the same picture."""
    g = _given_now(job)
    lst = [x for p in _lookalikes(g, path) for x in g.get(p) or []]
    if at is None:
        return bool(lst) and anywhere
    return any(abs(x - float(at)) < SAME_COMP for x in lst) or (anywhere and bool(lst))


def _claim(job: Path, path, at) -> bool:
    """Atomically: give `path` to the composition at `at` unless any composition has it already (two requests of one
    composition resolve in parallel threads). R11: by the picture, not its file name."""
    if at is None:
        return True
    with _LOCK:
        g = _given(job)
        if _lookalikes(g, path):
            return False
        g[str(path)] = [float(at)]
        return True


def release(recs, at) -> int:
    """R11: a dropped composition gives its pictures back (they may stand in another composition). recs: its
    {id: record} (or a list of records); at: its t0. Returns how many hand-outs were released."""
    if at is None:
        return 0
    paths = set()
    for r in (recs.values() if isinstance(recs, dict) else (recs or [])):
        paths.update(_rec_paths(r))
    n = 0
    with _LOCK:
        for g in _FRAMES_GIVEN.values():
            for p in paths:
                lst = g.get(p)
                if not lst:
                    continue
                keep = [x for x in lst if abs(x - float(at)) >= SAME_COMP]
                n += len(lst) - len(keep)
                if keep:
                    g[p] = keep
                else:
                    g.pop(p, None)
    return n


def _no_footage_yet(job: Path) -> bool:
    """XEDIT plans at stage 2, before the footage step: no clips and no real stills yet."""
    job = Path(job)
    return not (job / "youtube" / "clips.json").exists() and not (job / "real_stills.json").exists()


def _frame_file(src: Path, folder: Path, ss: float = 1.0) -> Path:
    """A still of `src` in folder (a picture is copied, a clip gives its frame at ss seconds)."""
    src = Path(src)
    tag = hashlib.sha1(f"{src.resolve()}|{float(ss):.2f}".encode("utf-8")).hexdigest()[:6]
    out = folder / f"frame_{_slug(src.stem, 30)}_{tag}.jpg"
    if not out.exists():
        import subprocess
        folder.mkdir(parents=True, exist_ok=True)
        if src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
            shutil.copy2(src, out)
        else:
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, float(ss)):.2f}", "-i", str(src),
                                "-frames:v", "1", "-q:v", "2", str(out)], capture_output=True, timeout=120)
            if r.returncode != 0 or not out.exists():
                raise ValueError(f"no frame from {src.name}")
    return out


def _footage_frame(job: Path, at: float, folder: Path, window: float = 20.0, fresh: bool = False) -> dict:
    """A frame of the job's own footage nearest to `at` (seconds) — what the viewer sees around it anyway. `fresh`
    (R10, the photo fallback): not a source already given out within `window` seconds of `at` (a versus split got the
    same frame for both of its sides)."""
    import docgfx
    try:
        total = float(json.loads((Path(job) / "xedit" / "plan.json").read_text(encoding="utf-8")).get("total") or 0)
    except (OSError, ValueError):
        total = 0.0
    pics = [p for p in docgfx._pictures(Path(job), total or 1e9) if p[0] >= 0]
    pics += _real_stills(Path(job))                             # the real photos the pipeline put on these seconds
    if not pics:
        _TL.no_footage = True                                    # R11: retried once the footage step has run
        raise ValueError("the job has no footage yet")
    given = _given(job) if fresh else {}
    if fresh:
        pics = [p for p in pics if not any(abs(x - float(at or 0)) <= window for x in given.get(str(p[1]), []))]
        if not pics:
            raise ValueError("every frame near these seconds is already used")
    best = min(pics, key=lambda p: abs(p[0] - float(at or 0)))
    if abs(best[0] - float(at or 0)) > window:
        raise ValueError("no footage near these seconds")
    src = Path(best[1])
    if fresh:
        _give(job, [str(src)], float(at or 0))
    out = _frame_file(src, folder)
    return {"src": str(out), "person": False, "old": False, "source": "job footage", "url": "", "credit": src.stem,
            "from": str(src)}


def _footage_try(engine, job: Path, at, folder: Path, what: str, log) -> dict:
    """R11: a fresh frame of the film's own footage at these seconds that fits `what` (Claude's look when the process
    has vision) — or {} (no footage, none near, or another subject)."""
    try:
        fr = _footage_frame(job, float(at), folder, fresh=True)
    except ValueError as e:
        log(f"    xedit assets: footage frame — {e}")
        return {}
    if what and not _relevant(engine, job, fr["src"], what, log):
        release({"f": fr}, at)
        return {}
    log(f"    xedit assets: {what[:60]!r} — the film's own footage at {float(at):.0f} s")
    return fr


# ── R11 (10-16): the job's OWN verified pictures first ─────────────────────────────────────────────────────────────
# The Kim-succession film dropped compositions "no picture for 'hero'" / "only AI plates" while real_stills/kim_jong_un/
# held six verified photos, photofx had cut-outs and the footage step had 45 clips: the resolver never looked there.
def _jf(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _fold(s) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()


# transliterations of one name: Czech Kim Čong-un / Kim Jo-čong, Polish Kim Dzong Un, German Dsch-, McCune Ch'oe ...
_NAME_MAP = (("dsch", "j"), ("tsch", "j"), ("sch", "s"), ("dž", "j"), ("dz", "j"), ("cz", "j"), ("č", "j"), ("ć", "j"),
             ("ch", "j"), ("ž", "j"), ("sh", "s"), ("š", "s"), ("ś", "s"), ("ä", "e"), ("ae", "e"), ("ŏ", "o"),
             ("ŭ", "u"), ("eo", "o"), ("oo", "u"))
_TITLES = {"marshal", "vice", "general", "gen", "president", "chairman", "comrade", "leader", "supreme", "premier",
           "minister", "mr", "mrs", "ms", "dr", "sir", "lt", "col", "colonel", "major", "captain", "admiral", "sgt",
           "maršál", "marsal", "generál", "prezident", "předseda", "soudruh"}


def _name_tokens(s) -> list:
    t = str(s or "").lower().replace("’", "'")
    t = re.sub(r"'s\b", "", t)
    t = " ".join(w for w in re.split(r"\s+", t) if _fold(w).strip(".,") not in _TITLES)
    for a, b in _NAME_MAP:
        t = t.replace(a, b)
    t = _fold(t).replace("y", "j")
    return [re.sub(r"(.)\1+", r"\1", x) for x in re.findall(r"[a-z0-9]+", t)]


def same_person(a, b) -> bool:
    """One person's name in two transliterations ("Kim Yo-jong" = "Kim Jo-čong" = "Kim Jo Dzong"; "Kim Jong-un" !=
    "Kim Jong-il"): equal once normalized, or the same number of parts, each equal or (same first letter and
    >= 75 % alike), at least one part exactly equal."""
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return False
    if "".join(ta) == "".join(tb):
        return True
    if len(ta) != len(tb) or len(ta) < 2:
        return False
    from difflib import SequenceMatcher
    exact = 0
    for x, y in zip(ta, tb):
        if x == y:
            exact += 1
        elif x[0] != y[0] or SequenceMatcher(None, x, y).ratio() < 0.75:
            return False
    return exact >= 1


def _names_in(text, people) -> set:
    """The people (of `people`) a text names — the name's parts in a row among the text's (any transliteration)."""
    tt = _name_tokens(text)
    out = set()
    for p in people or []:
        pt = _name_tokens(p)
        if not pt:
            continue
        k = len(pt)
        for i in range(0, len(tt) - k + 1):
            if same_person(" ".join(tt[i:i + k]), " ".join(pt)):
                out.add(str(p))
                break
    return out


def _bad_exact(job: Path) -> set:
    return {k for k, v in (_jf(Path(job) / "xedit" / "exact.json") or {}).items() if v is False}


def _rs_dir(job: Path, path) -> str:
    """real_stills/<dir>/... -> <dir> ("" outside real_stills)."""
    try:
        return Path(str(path)).resolve().relative_to((Path(job) / "real_stills").resolve()).parts[0]
    except (ValueError, IndexError, OSError):
        return ""


def _stock_meta(m) -> bool:
    """A job picture fetched from a stock library before photofx's R11 filter (10-16): a watermarked preview (10-22: the
    Armáda's assembly-hall backdrop came out of the job's own pool with "alamy" across it)."""
    try:
        import photofx
        return isinstance(m, dict) and bool(m) and photofx.is_stock(m)
    except Exception:                                            # noqa: BLE001 - unsure: keep it (the vision look sees)
        return False


def job_person_photos(job: Path, name: str) -> list:
    """R11: the job's own verified photographs of a named person, best first: [{photo, source, url, title, cut, job}] —
    real_stills/<subject>/ (the real_stills.json rows of that folder, then its photos.json picks), photofx's spotlight
    picks of the person (photofx/mNN/pick.json, with their cut-out) and this job's XEDIT photo / person records of the
    same name. Names match loosely (transliterations) and through photofx's narration words -> subject; the
    exact-subject look's NO is left out; a photo with the person in a narrow box (two people) goes last."""
    job = Path(job)
    if not str(name or "").strip():
        return []
    names = {str(name)}
    moments = _jf(job / "photofx" / "moments.json") or []
    for m in moments if isinstance(moments, list) else []:
        if isinstance(m, dict) and m.get("subject") and m.get("words") and same_person(m["words"], name):
            names.add(str(m["subject"]))

    def ok(n) -> bool:
        return bool(n) and any(same_person(n, x) for x in names)

    bad = _bad_exact(job)
    rows = [r for r in (_jf(job / "real_stills.json") or []) if isinstance(r, dict) and r.get("path")]
    subj_of_dir = {}
    for r in rows:
        d = _rs_dir(job, r["path"])
        if d:
            subj_of_dir.setdefault(d, set()).add(str(r.get("subject") or ""))
    out, seen = [], set()

    def add(photo, meta=None, cut=""):
        p = str(photo or "")
        if not p or p in seen or p in bad or not Path(p).exists() or thumb_in_border(p, MIN_PERSON_PX):
            return                                   # R11: never a thumbnail inside a white / flat border
        seen.add(p)
        meta = meta if isinstance(meta, dict) else {}
        if _stock_meta(meta):
            return
        box = meta.get("box") if isinstance(meta.get("box"), list) and len(meta.get("box")) == 4 else None
        out.append({"photo": p, "source": meta.get("source", ""), "url": meta.get("url", ""),
                    "title": meta.get("title") or meta.get("credit") or "", "cut": str(cut or ""), "job": True,
                    "narrow": bool(box and (float(box[2]) - float(box[0])) < 0.4)})

    root = job / "real_stills"
    from xedit import stills as _st
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        if not d.is_dir() or not any(ok(s) for s in {d.name.replace("_", " ")} | subj_of_dir.get(d.name, set())):
            continue
        meta = {str(pk.get("photo")): pk for pk in ((_jf(d / "photos.json") or {}).get("picks") or [])
                if isinstance(pk, dict)}
        for r in rows:                                           # the ones the film shows under their sentences first
            if _rs_dir(job, r["path"]) == d.name:
                add(r["path"], meta.get(str(r["path"])))
        for p, pk in meta.items():
            if _st.relevant_pick(p):
                add(p, pk)
    for i, m in enumerate(moments if isinstance(moments, list) else []):
        if isinstance(m, dict) and ok(m.get("subject")):
            pk = _jf(job / "photofx" / f"m{i:02d}" / "pick.json")
            if isinstance(pk, dict):
                add(pk.get("photo"), pk, cut=pk.get("cut") if pk.get("cut") and Path(str(pk["cut"])).exists() else "")
    for k, r in _db(job).items():
        if k.startswith("_") or not isinstance(r, dict) or r.get("error") or r.get("ai") or \
                r.get("source") == "job footage" or r.get("kind") not in ("photo", "person", "face"):
            continue
        if ok((r.get("req") or {}).get("name")):
            add(r.get("orig") if r.get("kind") in ("person", "face") else r.get("src"), r)
    return sorted(out, key=lambda p: 1 if p["narrow"] else 0)


def _shown_at(job: Path) -> dict:
    """{path: [seconds]} the film already shows each real still on: the footage step's real stills (real_stills.json)
    and photofx's spotlights (photofx/mNN/pick.json at their moment's second)."""
    out = {}
    for t, p in _real_stills(Path(job)):
        out.setdefault(str(p), []).append(float(t))
    moments = _jf(Path(job) / "photofx" / "moments.json") or []
    for i, m in enumerate(moments if isinstance(moments, list) else []):
        pk = _jf(Path(job) / "photofx" / f"m{i:02d}" / "pick.json") if isinstance(m, dict) else None
        if isinstance(pk, dict) and pk.get("photo") and m.get("at_s") is not None:
            out.setdefault(str(pk["photo"]), []).append(float(m["at_s"]))
    return out


def job_photo_for(job: Path, name: str, at=None, min_long: int = 900) -> dict:
    """R11: a whole photograph of a named person from the job's own verified photos (job_person_photos) as an asset
    record, or {}. Never one this composition shows already, never one another composition got; a photo the film
    shows at other seconds only when nothing else is left."""
    job = Path(job)
    shown = _shown_at(job)
    from xedit import stills as _st
    mine = [str(x) for x, lst in _given_now(job).items() if at is not None and any(abs(v - float(at)) < SAME_COMP for v in lst)]
    cands = []
    for i, p in enumerate(job_person_photos(job, name)):
        ph = p["photo"]
        try:
            if max(_size(Path(ph))) < min_long:
                continue
        except Exception:                                        # noqa: BLE001
            continue
        if _taken(job, ph, at, anywhere=True) or any(_st.same_pic(ph, x) for x in mine):
            continue
        far = at is not None and any(abs(t - float(at)) > 12 for t in shown.get(ph, []))
        cands.append((1 if far else 0, 1 if p.get("narrow") else 0, i, p))
    p = None
    for c in sorted(cands, key=lambda c: c[:3]):         # not shown elsewhere, the person filling it, the best first
        if _claim(job, c[3]["photo"], at):
            p = c[3]
            break
    if p is None:
        return {}
    import photofx
    return {"src": p["photo"], "person": False, "old": bool(photofx.looks_old(p["photo"])), "source": p.get("source", ""),
            "url": p.get("url", ""), "credit": p.get("title", ""), "job": True, "from": p["photo"]}


_POOL_STOP = {"the", "and", "for", "with", "from", "into", "over", "under", "after", "before", "during", "while", "this",
              "that", "their", "his", "her", "its", "are", "was", "were", "has", "had", "who", "which", "photo", "photos",
              "photograph", "photographs", "image", "images", "picture", "pictures", "archive", "archival", "footage",
              "still", "stills", "view", "scene", "shot", "shots", "wide", "close", "closeup", "portrait", "official",
              "historic", "historical", "vintage", "old", "black", "white", "colour", "color", "high", "resolution",
              "file", "stock", "illustrative", "show", "shows", "showing", "shown", "standing", "real", "background",
              "backdrop", "documentary", "film", "video", "clip", "news", "jpg", "png", "cropped", "about", "around"}


def _stems(text) -> set:
    """Content-word stems (accents folded, stop words out, 5-letter stems; a hyphenated name kept whole too:
    "Jong-un" -> {jongun, jong}, so Kim Jong-un and Kim Jong-il stay apart)."""
    out = set()
    for tok in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", _fold(text).replace("'", " ")):
        parts = tok.split("-")
        if len(parts) > 1:
            out.add("".join(parts))
        for w in parts:
            if w in _POOL_STOP or (len(w) < 3 and not w.isdigit()):
                continue
            out.add(w if any(ch.isdigit() for ch in w) else w[:5])
    return out


def _job_rows(job: Path) -> list:
    """Every real picture the job holds, described: [{path, text, t, clip, source, url, credit}] — the footage step's
    real stills (their subject + the need they were found for), real_stills/*/photos.json picks, the sentence stills,
    the footage step's clips (what the judge saw) and this job's vision-picked XEDIT photos / places."""
    job = Path(job)
    needs = {}
    for i, n in enumerate(_jf(job / "youtube" / "needs.json") or []):
        if isinstance(n, dict):
            needs[int(n.get("w", i))] = n

    def at_of(w) -> float:
        n = needs.get(int(w)) if str(w).lstrip("-").isdigit() else None
        return float(n.get("t") or 0) + 0.5 * float(n.get("dur") or 0) if n else -1.0

    meta = {}
    for pj in sorted((job / "real_stills").glob("*/photos.json")):
        for pk in (_jf(pj) or {}).get("picks") or []:
            if isinstance(pk, dict) and pk.get("photo"):
                meta[str(pk["photo"])] = dict(pk, _dir=pj.parent.name)
    rows, seen = [], set()
    bad = _bad_exact(job)

    def add(path, text, t=-1.0, clip=False, m=None, **kw):
        p = str(path or "")
        if not p or p in bad or not Path(p).exists():
            return
        m = m if isinstance(m, dict) else meta.get(p, {})
        if _stock_meta(m):
            return
        key = (p, round(float(t), 1))
        if key in seen:
            return
        seen.add(key)
        rows.append(dict({"path": p, "text": str(text or ""), "t": float(t), "clip": clip,
                          "source": m.get("source", ""), "url": m.get("url", ""),
                          "credit": m.get("title") or m.get("credit") or ""}, **kw))

    rs = [r for r in (_jf(job / "real_stills.json") or []) if isinstance(r, dict) and r.get("path")]
    dir_subject = {}
    for r in rs:
        dir_subject.setdefault(_rs_dir(job, r["path"]), str(r.get("subject") or ""))
        # what the PICTURE shows (its subject + the photo's own title) — not the sentence's need: a Kim portrait
        # under "Kim Jong-un at a parade with Hwasong-17 missiles" is no picture of the missiles
        add(r["path"], f"{r.get('subject') or ''} {(meta.get(str(r['path'])) or {}).get('title') or ''}",
            at_of(r.get("w", -1)))
    for p, pk in meta.items():
        subj = dir_subject.get(pk["_dir"]) or pk["_dir"].replace("_", " ")
        add(p, f"{subj} {pk.get('title') or ''}", -1.0, m=pk)
    for r in _jf(job / "xedit" / "sentence_stills.json") or []:
        if isinstance(r, dict) and r.get("path"):
            add(r["path"], str(r.get("credit") or ""), at_of(r.get("w", -1)), m=r)
    for c in _jf(job / "youtube" / "clips.json") or []:
        if isinstance(c, dict) and c.get("path") and str(c.get("judged") or "") != "generic":
            # what the judge SAW in the clip ("why"); the shot it was searched for and its sentence's subject only
            # for a literal match (an "illustrative" textile-factory clip is no oil refinery)
            lit = str(c.get("judged") or c.get("match") or "") == "literal"
            add(c["path"], " ".join(str(c.get(k) or "") for k in (("why", "need", "subject") if lit else ("why",))),
                float(c.get("t") or 0) + 0.5 * float(c.get("dur") or 0), clip=True,
                m={"source": "job footage", "title": c.get("title") or Path(c["path"]).stem}, dur=float(c.get("dur") or 0))
    for k, r in _db(job).items():
        if k.startswith("_") or not isinstance(r, dict) or r.get("error") or r.get("ai") or r.get("job") or \
                r.get("source") == "job footage" or r.get("kind") not in ("photo", "place"):
            continue
        q = r.get("req") or {}
        add(r.get("src"), " ".join(str(q.get(x) or "") for x in ("name", "query", "describe")) + f" {r.get('credit') or ''}",
            -1.0, m=r)
    return rows


def pool_match(job: Path, what: str, at=None, kind: str = "photo", people: list = None, n: int = 3) -> list:
    """R11: the job's own pictures that show `what` (an unnamed photo / place request): word overlap of the request
    with each picture's description, rare words weighted up (IDF over the job's pictures), >= 50 % of the request's
    weight and >= 2 words shared. A person the request names must be named by the picture too (Kim Jong-un's request
    never takes a Kim Jong-il photo). Best first: [(score, row)], never a picture this or another composition got."""
    job = Path(job)
    q = _stems(what)
    if not q:
        return []
    rows = _job_rows(job)
    if not rows:
        return []
    import math
    df = {}
    for r in rows:
        r["_s"] = _stems(r["text"])
        for s in r["_s"]:
            df[s] = df.get(s, 0) + 1
    N = len(rows)

    def idf(s) -> float:
        return math.log((N + 1.0) / (df.get(s, 0) + 0.5))

    tot = sum(idf(s) for s in q) or 1.0
    known = set(people or [])
    for nd in _jf(job / "youtube" / "needs.json") or []:
        if isinstance(nd, dict) and nd.get("person"):
            known.add(str(nd["person"]))
    for m in _jf(job / "photofx" / "moments.json") or []:
        if isinstance(m, dict) and m.get("subject") and m.get("kind") == "spotlight":
            known.add(str(m["subject"]))
    named = _names_in(what, known)
    shown = _shown_at(job)
    out = []
    for r in rows:
        shared = q & r["_s"]
        if len(shared) < min(2, len(q)):
            continue
        score = sum(idf(s) for s in shared) / tot
        if score < 0.5:
            continue
        if named and not (named & _names_in(r["text"], known)):
            continue
        if not named and score < 0.8 and _names_in(r["text"], known):
            continue                         # a generic scene request never takes a person's portrait on a few words
        if _taken(job, r["path"], at, anywhere=True):
            continue
        if not r["clip"]:
            try:
                w, h = _size(Path(r["path"]))
            except Exception:                                    # noqa: BLE001
                continue
            if (kind == "place" and (w < 960 or w < h * 1.15)) or max(w, h) < 720:
                continue
        far = at is not None and (
            (r["clip"] and r["t"] >= 0 and abs(r["t"] - float(at)) > 15) or
            any(abs(t - float(at)) > 15 for t in shown.get(r["path"], [])))
        out.append((round(score, 1), 1 if far else 0, abs(r["t"] - float(at)) if (at is not None and r["t"] >= 0) else 1e6,
                    score, r))
    out.sort(key=lambda x: (-x[0], x[1], x[2]))
    picked, paths = [], set()
    for _b, _f, _d, score, r in out:
        if r["path"] in paths:
            continue
        paths.add(r["path"])
        picked.append((score, r))
        if len(picked) >= n:
            break
    return picked


def _from_pool(engine, job: Path, req: dict, at, folder: Path, log, kind: str = "photo", people: list = None) -> dict:
    """R11: an unnamed photo / place request answered by the job's own real pictures (pool_match) — a weaker match only
    after Claude's look says it fits (when the process has vision; every clip frame is looked at). {} = none."""
    what = str(req.get("query") or req.get("describe") or req.get("name") or "").strip()
    if not what:
        return {}
    check = str(req.get("line") or what)
    for score, r in pool_match(job, what, at, kind, people):
        if not _claim(job, r["path"], at):
            continue
        try:
            if r["clip"]:                                        # the clip's middle (what its judge looked at)
                d = float(r.get("dur") or 2.0)
                src = _frame_file(Path(r["path"]), folder, ss=max(0.0, min(0.5 * d, d - 0.3)))
            else:
                src = Path(r["path"])
        except ValueError as e:
            log(f"    xedit assets: {Path(r['path']).name} — {e}")
            release({"r": {"from": r["path"]}}, at)
            continue
        # Claude's look (when the process has vision): every clip frame (one frame of a moving shot), a still unless
        # its description is a near-exact match
        if (r["clip"] or score < 0.85) and not _relevant(engine, job, str(src), check, log):
            release({"r": {"from": r["path"]}}, at)
            continue
        import photofx
        log(f"    xedit asset {kind} {what[:60]!r}: the job's own {'footage' if r['clip'] else 'photo'} "
            f"{Path(r['path']).parent.name}/{Path(r['path']).name} (match {score:.2f})")
        return {"src": str(src), "person": False, "old": False if r["clip"] else bool(photofx.looks_old(src)),
                "source": r.get("source") or ("job footage" if r["clip"] else "job photo"), "url": r.get("url", ""),
                "credit": r.get("credit") or Path(r["path"]).stem, "job": True, "from": r["path"],
                "match": round(score, 2)}
    return {}


def _real_stills(job: Path) -> list:
    """[(second, path)] of real_stills.json (the footage step's real photos per narration window; the window's second
    from youtube/needs.json)."""
    try:
        rs = json.loads((job / "real_stills.json").read_text(encoding="utf-8"))
        needs = json.loads((job / "youtube" / "needs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    at = {int(n.get("w", i)): float(n.get("t") or 0) + 0.5 * float(n.get("dur") or 0) for i, n in enumerate(needs)
          if isinstance(n, dict)}
    out = []
    for r in rs if isinstance(rs, list) else []:
        try:
            p = Path(r["path"])
            if p.exists() and int(r.get("w", -1)) in at:
                out.append((at[int(r["w"])], p))
        except (KeyError, TypeError, ValueError):
            continue
    return out


NEUTRAL_PLATE = ("A cinematic abstract backdrop: {what}. {palette}, soft volumetric light, fine film grain, shallow depth, "
                 "a calm empty centre where a person will stand. No architecture, no vehicles, no machines, no "
                 "furniture, no landscape features, no people, no faces, no text, no letters, no numbers, no signs, "
                 "no logos, no watermark.")
PLATE_PROMPT = ("A cinematic wide establishing photograph of {what}{era}: period-accurate architecture, vehicles and "
                "objects, natural light, {palette}, shallow depth of field, room in the centre for a person to stand in "
                "front. No people, no faces, no text, no letters, no numbers, no signs, no logos, no watermark.")
EMBER_PLATE = ("Painterly cinematic matte painting of {what}{era} in the look of a dark historical drama film still, "
               "visible oil-paint brush texture, warm amber and umber palette, lamplight, deep brown shadows, crushed "
               "blacks, soft atmospheric haze, volumetric god rays, subtle film grain, straight-on eye level, the empty "
               "space where people will stand. Absolutely no text, no letters, no numbers, no signs, no logos, no "
               "watermark, no people.")
PROP_PROMPT = ("A studio product photograph of {what}{era}: the whole object in frame and centred, filling about half "
               "of the picture, true to the real object's design and era, on a plain seamless white background, soft "
               "even light, sharp focus. No hands, no people, no other objects, no text except what is printed on the "
               "object itself.")
NAMED = re.compile(r"\b([A-Z][a-z]+ [A-Z][a-z]+)\b")
RECORD_WORDS = re.compile(r"\b(photo(?:graph)?s?|reconnaissance|surveillance|satellite image|x-?ray|scan|document|"
                          r"letter|telegram|cable|memo|report|file|dossier|passport|certificate|newspaper|headline|"
                          r"front page|poster|footage|screenshot|record)\b", re.I)


def _ai_image(engine, job, prompt: str, dest: Path, label: str) -> Path:
    if engine is None or not hasattr(engine, "image_gen"):
        raise ValueError("no image service in this process")
    if _hurried(job):
        raise ValueError("the XEDIT time budget is past 60 % — no new AI picture")
    if not _spend(job, "ai"):
        raise ValueError("AI image budget for this job used up")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # kie (IMAGE_PROVIDER=kie) draws only through the engine's own create function (image_gen exits without it)
    engine.image_gen(prompt, dest, label=label, kie_create_fn=getattr(engine, "_kie_create", None))
    if not dest.exists() or dest.stat().st_size < 4000:
        raise ValueError("the image service drew nothing")
    return dest


def _no_names(text: str, people: list) -> str:
    """An AI prompt never carries a named person (an AI likeness of a real person is never drawn) — the name is taken
    OUT, not swapped for "a figure" (run 5a asked a plate of "Viktor Belenko as American citizen 1980": a drawn
    stand-in under his name is a likeness too); the plate prompts say "no people"."""
    t = str(text or "")
    for p in people or []:
        if p:
            t = re.sub(re.escape(str(p)) + r"(?:'s)?", " ", t, flags=re.I)
            last = str(p).split()[-1] if str(p).split() else ""
            if len(last) >= 4:
                t = re.sub(rf"\b{re.escape(last)}(?:'s)?\b", " ", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,;:-")
    t = re.sub(r"^(?:as|in|at|with|of|and)\s+", "", t, flags=re.I)
    return t or "an empty period setting"


RELEVANT = """This picture is meant to sit behind these words of a documentary: "{text}".
Is it a fitting picture for them (the same subject, place, event or era — not an unrelated scene)? A loose but honest
fit is fine; an unrelated event (another war, another country, another person) is not, and neither is ANOTHER MODEL of
a named machine (a different aircraft / ship / vehicle type than the one the words name) or another named person.
Return JSON only: {{"fits": true|false, "shows": "what the picture shows, 6 words"}}"""


def _relevant(engine, job, path: str, text: str, log) -> bool:
    """Claude's look: does the film's own picture of these seconds fit the words (run 4: an Iwo Jima flag raising
    stood behind "American experts took the MiG-25 apart")? No vision in this process -> True."""
    if not text or engine is None or not hasattr(engine, "claude_vision"):
        return True
    if not _spend(job, "vision"):                                # e5: never unchecked in the bank's footage pass
        return not (_BANK_STRICT and job is not None and str(Path(job).resolve()) in _BANK_STRICT)
    try:
        from xedit import vision as _V
        raw = _V.look(engine, RELEVANT.format(text=str(text)[:240].replace('"', "'")), [Path(path)], kind="xedit.assets",
                      max_tokens=150)
        d = _json(raw)
        if d.get("fits") is False:
            log(f"    xedit assets: the film's picture at these seconds shows {d.get('shows')!r} — not for {text[:60]!r}")
            return False
    except (Exception, SystemExit):                              # noqa: BLE001
        pass
    return True


NEUTRAL_WORDS = re.compile(r"\b(texture|textured|gradient|abstract|background|backdrop|paper|parchment|sky|skies|clouds?|"
                           r"sea|ocean|water|waves?|smoke|fog|mist|dust|haze|light|lights|bokeh|night|darkness|dark|"
                           r"shadows?|grain|film|studio|desk|table|wall|floor|fabric|concrete|metal|wood|stars?|"
                           r"horizon|static|noise|ink|stage|curtain|vignette|plain|empty|blur|blurred)\b", re.I)
REAL_WORDS = re.compile(r"\b(missiles?|base|bases|ship|ships|plane|planes|aircraft|jet|tank|tanks|bomb|weapons?|rockets?|"
                        r"launch|silo|site|sites|building|house|office|room|palace|kremlin|embassy|parliament|"
                        r"congress|senate|city|street|port|harbou?r|airport|airfield|factory|camp|prison|border|"
                        r"flag|car|train|submarine|fleet|navy|army|soldiers?|troops|crowd|people|president|minister|"
                        r"headquarters|bunker|island|capital|square|monument|museum|church|mosque|temple|ministry|"
                        r"war|battle|crisis|blockade|quarantine|invasion|strike|summit|meeting|signing|map|maps|"
                        r"zone|region|country|province|territory|reactor|plant|station|disaster|explosion)\b", re.I)


def _neutral(what: str) -> bool:
    """A neutral plate (R6: in documentary mode AI only paints these): texture, sky, sea, smoke, light, paper, a dark
    studio — no year, no proper name, no real place, object or event."""
    w = str(what or "")
    if re.search(r"\b1[89]\d\d|20\d\d\b", w) or REAL_WORDS.search(w):
        return False
    # R7: ANY capitalised word is a name (Chernobyl v7: "Ukraine relief map texture" and "Chernobyl exclusion zone
    # highlighted map" were painted — the first word was skipped as a sentence start)
    caps = re.findall(r"\b[A-Z][A-Za-z]+", w)
    return bool(NEUTRAL_WORDS.search(w)) and not caps


ALT_ASK = """A documentary needs a REAL photograph (public domain / Wikimedia Commons / NARA / U.S. Army / USAF / press
archive) of: "{what}"{era}. An image search for those words found nothing usable. Give up to 4 better search queries
that name the exact real thing as archives and Wikimedia Commons title it (the precise type / model / designation,
the exact place name, the archive's own wording) — e.g. "PGM-19 Jupiter missile" rather than "US missile base Turkey".
Only things that really existed. Return JSON only: {{"queries": ["...", "..."]}}"""


def _real_alternatives(engine, job, what: str, era: str, folder: Path, log, prompt: str = None,
                       min_w: int = 900) -> dict:
    """R6: the precise archive names of a real place / object (one cheap Claude call), each searched (Commons first)
    and vision-picked — or {}."""
    if engine is None or not hasattr(engine, "claude") or not vision_left(job):
        return {}                                                # (10-21: no look left = no use asking for names)
    try:
        step = engine.claude_step("xedit.assets") if hasattr(engine, "claude_step") else None
        ask = ALT_ASK.format(what=what, era=era)
        model = getattr(engine, "HAIKU_MODEL", "") or getattr(engine, "SCRIPT_MODEL", "") or "claude-sonnet-5"
        # R7: 300 tokens cut the answer short (Chernobyl v7: "stopped at max_tokens (300)" x3 — no JSON, 18 of 18
        # sentence pictures lost); a thinking model spends part of the budget before it writes
        if step is not None:
            with step:
                raw = engine.claude(ask, model, max_tokens=1500)
        else:
            raw = engine.claude(ask, model, max_tokens=1500)
        m = re.search(r"\{.*\}", str(raw or ""), re.S)
        qs = [str(q) for q in (json.loads(m.group(0)).get("queries") if m else []) if str(q).strip()][:4]
    except Exception as e:                                       # noqa: BLE001
        log(f"    xedit assets: no better archive names for {what!r} ({str(e)[:80]})")
        return {}
    tried = 0
    for i, q in enumerate(qs):
        if i and _ceiling60(job):                                # d3: no further query past 60 % of the clock
            log(f"    xedit assets: {what!r} — no more archive queries, the time budget is past 60 %")
            break
        # f1_stage3 (XEDIT_ALT_OWN_DIR, default on — a bug fix): every query shared cand_alt/, and _fetch keeps a
        # cand_NN.jpg that is there — so query 2's candidates were query 1's pictures again (the look Claude already
        # said no to, credited with query 2's url). Query 2+ downloads into its own folder; =0: as before
        sub = "cand_alt" if not i or os.environ.get("XEDIT_ALT_OWN_DIR", "1") == "0" else f"cand_alt{i + 1}"
        got = _fetch(_search(q), folder / sub, min(min_w, 480), min_w, keep=6)
        if not got:
            continue
        tried += 1
        n = _vision_pick(engine, job, (prompt or VISION_PLACE).format(n=len(got), what=f"{what} ({q})", era=era),
                         [p for _, p in got], log)
        if n:
            import photofx
            c, p = got[n - 1]
            log(f"    xedit assets: real picture of {what!r} found as {q!r}")
            return {"src": str(p), "person": False, "old": bool(photofx.looks_old(p)), "source": c.get("source", ""),
                    "url": c.get("url", ""), "credit": c.get("title", "")}
        if tried >= 2:
            break
    return {}


def _place(engine, job, req, folder: Path, family: str, look: dict, at, log, people: list) -> dict:
    what = str(req.get("query") or req.get("describe") or req.get("name") or "").strip()
    era = f", {req['era']}" if req.get("era") else ""
    want_ai = family == "ember" and not req.get("real")
    check = str(req.get("line") or ("" if req.get("only_footage") else what))
    if req.get("only_footage"):
        fr = _footage_frame(job, at if at is not None else 0.0, folder)
        if not _relevant(engine, job, fr["src"], check, log):
            raise ValueError("the film's own picture there shows something else")
        return fr
    if req.get("footage") and at is not None:
        try:
            fr = _footage_frame(job, at, folder)
            if _relevant(engine, job, fr["src"], check, log):
                return fr
        except ValueError as e:
            log(f"    xedit assets: footage frame — {e}")
    if what and not want_ai:
        own = _from_pool(engine, job, req, at, folder, log, kind="place", people=people)   # R11: the job's own first
        if own:
            return own
        try:
            if not vision_left(job):                             # 10-21: an unchecked web picture is never used
                raise ValueError("this run's picture-check budget is used up — no web search")
            got = _fetch(_search(what), folder / "cand", MIN_PLACE_W, MIN_PLACE_W, keep=6, landscape=True)
            if got:
                n = _vision_pick(engine, job, VISION_PLACE.format(n=len(got), what=what, era=era),
                                 [p for _, p in got], log)
                if n:
                    import photofx
                    c, p = got[n - 1]
                    return {"src": str(p), "person": False, "old": bool(photofx.looks_old(p)),
                            "source": c.get("source", ""), "url": c.get("url", ""), "credit": c.get("title", "")}
        except Exception as e:                                   # noqa: BLE001 - footage / AI next
            log(f"    xedit assets: no real photo of {what!r} ({type(e).__name__}: {str(e)[:80]})")
        # (R6: no implicit frame of the film's own footage behind a composition any more — v6b put Khrushchev's desk
        #  behind Major Anderson and the same shot then played on the timeline; "footage": true still asks for one)
    if not what:
        raise ValueError("a place request needs a description")
    if RECORD_WORDS.search(what):
        # a RECORD is never drawn (run 5b-3: an AI "aerial reconnaissance photo Cuba missile site 1962" opened the
        # film — a fabricated record presented as the real one): no real picture -> nothing, the director re-plans
        raise ValueError(f"no real picture of {what!r} (a record is never drawn)")
    if not _neutral(what):
        # R6 DOCUMENTARY: a real place, object or event is never painted (Cuba v5: an AI "US missile base Turkey 1962"
        # held 6.7 s under the secret trade) — the archive's own names first, else a NEUTRAL plate (smoke, texture,
        # light in the look's palette: no place, no object, no event) behind the composition's real people
        if at is not None and not want_ai and not re.search(r"\bmaps?\b", what, re.I):
            # R11 (every family): a fresh frame of the film's own footage at these seconds, on these words, before the
            # archive names and long before a painted plate (the plate spent the AI budget, then the composition was
            # dropped "only AI plates" anyway)
            fr = _footage_try(engine, job, at, folder, check or what, log)
            if fr:
                return fr
        alt = _real_alternatives(engine, job, what, era, folder, log)
        if alt:
            return alt
        if req.get("strict") or re.search(r"\bmaps?\b", what, re.I):      # a map is a real map or none at all
            raise ValueError(f"no real picture of {what!r} — documentary mode never paints a real place, object or "
                             f"event (AI only for neutral plates)")
        log(f"    xedit assets: no real picture of {what!r} — a neutral plate instead (a real place is never painted)")
        what = "dark atmospheric studio backdrop, soft smoke and grain, subtle light falloff, empty"
        era = ""
    pal = ", ".join((look or {}).get("accent") or [])[:60] if isinstance((look or {}).get("accent"), list) else ""
    palette = f"colour palette around {pal}" if pal else "natural documentary colours"
    # R6: every painted plate is a NEUTRAL one now (no architecture, vehicles or objects of a real place)
    prompt = NEUTRAL_PLATE.format(what=_no_names(what, people), palette=palette)
    p = _ai_image(engine, job, prompt, folder / "ai_plate.jpg", f"xedit plate {what[:30]}")
    # neutral: R6 allows it (resolve's "painted real place" check must not throw it away and paint it again)
    return {"src": str(p), "person": False, "old": False, "source": "AI plate", "url": "", "credit": "AI-generated set",
            "ai": True, "neutral": True}


def _prop(engine, job, req, folder: Path, log, people: list) -> dict:
    import photofx
    what = str(req.get("query") or req.get("name") or req.get("describe") or "").strip()
    if not what:
        raise ValueError("a prop request needs a name")
    try:
        if not _hurried(job) and _spend(job, "cut"):
            from xedit import vision as _V
            got = photofx.source_thing(_V.Engine(engine, "photofx.pick", getattr(engine, "SCRIPT_MODEL", None)), what, folder, folder / "cut", min_side=480)
            bad = cut_quality(Path(got["png"]))
            if bad:
                raise ValueError(bad)
            return {"src": got["png"], "person": False, "old": False, "source": got.get("source", ""),
                    "url": got.get("url", ""), "credit": got.get("thing", what)}
    except Exception as e:                                       # noqa: BLE001 - an AI studio photo then
        log(f"    xedit assets: no real cut-out of {what!r} ({str(e)[:80]}) — an AI studio photo instead")
    era = f" ({req['era']})" if req.get("era") else ""
    drawn = _ai_image(engine, job, PROP_PROMPT.format(what=_no_names(what, people), era=era), folder / "ai_prop.jpg",
                      f"xedit prop {what[:30]}")
    if not _spend(job, "cut"):
        raise ValueError("cut-out budget for this job used up")
    cut = photofx.cutout(drawn, folder / "cut", log=log)
    return {"src": str(cut), "person": False, "old": False, "source": "AI studio photo", "url": "",
            "credit": f"AI-generated prop ({what})", "ai": True}


def _doc(engine, job, req, folder: Path, log) -> dict:
    what = str(req.get("query") or req.get("describe") or "").strip()
    if not what:
        raise ValueError("a document request needs a description")
    era = f" ({req['era']})" if req.get("era") else ""
    if not vision_left(job):                                     # 10-21: a scan is never used unchecked
        raise ValueError(f"no genuine scan of {what!r} — this run's picture-check budget is used up")
    import photofx
    cands = photofx.commons_search(what, n=10) + photofx.commons_search(f"{what} document", n=6)
    got = _fetch(cands, folder, 500, 900, keep=6)
    if not got:
        raise ValueError(f"no real document found for {what!r}")
    n = _vision_pick(engine, job, VISION_DOC.format(n=len(got), what=what, era=era), [p for _, p in got], log)
    if not n:
        raise ValueError(f"no genuine scan of {what!r}")
    c, p = got[n - 1]
    return {"src": str(p), "person": False, "old": True, "source": c.get("source", ""), "url": c.get("url", ""),
            "credit": c.get("title", ""), "doc": True}


def _job_only(engine, job: Path, req: dict, kind: str, family: str, at, folder: Path, log, people: list) -> dict:
    """R11: the free part of a request — the job's own verified pictures (and a fresh footage frame on these words) —
    for an error cached before R11 (no new web search, no AI). {} = still nothing."""
    what = str(req.get("query") or req.get("describe") or req.get("name") or "").strip()
    if kind == "photo":
        if req.get("name") and not req.get("query_only"):
            return job_photo_for(job, str(req["name"]), at)
        return _from_pool(engine, job, req, at, folder, log, "photo", people) or \
            (_footage_try(engine, job, at, folder, what, log) if at is not None and what else {})
    if kind == "place" and what and not (family == "ember" and not req.get("real")) and not RECORD_WORDS.search(what):
        got = _from_pool(engine, job, req, at, folder, log, "place", people)
        if got or at is None or re.search(r"\bmaps?\b", what, re.I) or _neutral(what):
            return got
        return _footage_try(engine, job, at, folder, str(req.get("line") or what), log)
    return {}


def page_record(job: Path, pid: str) -> dict:
    """R11: the asset record of a captured page / post of job/xedit/pages/inventory.json (its PNG keeps its .json
    sidecar beside it — pages_prep.attach reads the boxes and words from there), or None."""
    try:
        rows = json.loads((Path(job) / "xedit" / "pages" / "inventory.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and str(r.get("id")) == pid and r.get("src") and Path(str(r["src"])).exists():
            return {"src": str(r["src"]), "url": r.get("url", ""), "credit": r.get("who") or r.get("url", ""),
                    "source": r.get("kind", "page"), "doc": True, "page": pid, "person": False, "old": False}
    return None


def resolve(engine, job, req: dict, family: str = "cobra", look: dict = None, at=None, log=print,
            people: list = None) -> dict:
    """One asset request -> a file record (cached in job/xedit/assets/assets.json), or None when it cannot be had
    within the rules. `at`: the composition's second (a footage frame can stand in for a place).
    R11: the job's own verified pictures before any web search (job_person_photos / job_photo_for / pool_match),
    footage before AI in every family, a failure while the job had no footage yet is retried once it has some, and
    every picture handed out is remembered per composition (release() gives a dropped composition's back)."""
    job = Path(job)
    kind = str(req.get("kind") or "").lower()
    if kind not in ("person", "face", "photo", "place", "prop", "doc"):
        return None
    if req.get("page"):                          # R11 MODERN: a real page / post captured for this film (social_pages)
        return page_record(job, str(req["page"]))
    _TL.no_footage = False
    key = _key(req, family)
    db = _db(job)
    rec = db.get(key)
    folder = _root(job) / f"{kind}_{_slug(req.get('name') or req.get('query') or req.get('describe'), 32)}_{key[:6]}"
    give = not req.get("only_footage")                         # the fallback plate takes no picture from its comp

    def keep(r: dict) -> dict:
        if give:
            _give(job, _rec_paths(r), at)
        return r

    if isinstance(rec, dict):
        if rec.get("error") and rec.get("transient") and rec.get("wait_footage") and _no_footage_yet(job):
            return None                                          # R11: nothing new to look at before the footage step
        if rec.get("error") and not rec.get("transient"):
            if kind in ("person", "face") and EDGE in str(rec.get("error")) and not rec.get("r11"):
                rec = None                                       # R11: judged again (job photos, 4 tries, completion)
            elif kind in ("photo", "place") and not rec.get("r11") and not req.get("only_footage"):
                got = {}
                try:
                    got = _job_only(engine, job, req, kind, family, at, folder, log, people or [])
                except (Exception, SystemExit) as e:             # noqa: BLE001
                    log(f"    xedit asset {kind}: job pictures — {type(e).__name__}: {str(e)[:80]}")
                with _LOCK:
                    db = _db(job)
                    if got:
                        got["src"] = str(_finish(Path(got["src"]), family, kind))
                        w, h = _size(Path(got["src"]))
                        got.update(kind=kind, w=w, h=h, req=req, r11=True)
                        db[key] = got
                    else:
                        db[key] = dict(rec, r11=True)
                    _save_db(job, db)
                return keep(got) if got else None
            else:
                return None                                      # "no real photo" stays the answer for this job
        elif not rec.get("error") and Path(rec.get("src", "")).exists():
            if _stock_meta(rec):
                rec = None                                       # a stock preview cached before the filter: again
            elif kind in ("person", "face") and person_cut_problem(rec["src"], kind, rec.get("completed")):
                rec = None                                       # cached before the cut-out rule: judged again
            elif rec.get("ai") and kind == "place" and not rec.get("neutral") and \
                    not _neutral(str(req.get("query") or req.get("describe") or req.get("name") or "")):
                rec = None                                       # R6: a painted real place cached before the rule
                # (10-25: the neutral plate painted IN PLACE of a real place matched this too and was painted again on
                #  every resolve — 5 of the 24 AI pictures of a 53-s film, Discord "36 AI images for the …")
            elif rec.get("ai") and rec.get("wait_footage") and not _no_footage_yet(job) and at is not None:
                fr = _footage_try(engine, job, at, folder, str(req.get("line") or req.get("query") or
                                                                req.get("describe") or ""), log)
                if not fr:                                       # R11: painted before the footage existed
                    return keep(rec)
                fr.update(kind=kind, req=req, r11=True)
                fr["w"], fr["h"] = _size(Path(fr["src"]))
                with _LOCK:
                    db = _db(job)
                    db[key] = fr
                    _save_db(job, db)
                return keep(fr)
            elif rec.get("ai") and rec.get("neutral") and kind == "place" and at is not None and \
                    not req.get("only_footage") and not _no_footage_yet(job):
                # 10-25: the job's neutral plate is reused, never painted again — but each composition first tries the
                # free pictures at ITS seconds (the job's pool, the film's own footage), as the plate's own resolve did
                got = {}
                try:
                    got = _job_only(engine, job, req, kind, family, at, folder, log, people or [])
                except (Exception, SystemExit) as e:             # noqa: BLE001
                    log(f"    xedit asset {kind}: job pictures — {type(e).__name__}: {str(e)[:80]}")
                if got:
                    got["src"] = str(_finish(Path(got["src"]), family, kind))
                    got["w"], got["h"] = _size(Path(got["src"]))
                    got.update(kind=kind, req=req, r11=True)
                    return keep(got)                             # (not cached: the plate stays the next one's fallback)
                return keep(rec)
            else:
                return keep(rec)
    if not (isinstance(rec, dict) and rec.get("error")) and not req.get("only_footage") and not req.get("footage"):
        g = _global_get(key)                     # R7: sourced for another video already — no search, no vision
        if g and not _stock_meta(g) and not (g.get("ai") and kind == "place" and
                      not _neutral(str(req.get("query") or req.get("describe") or req.get("name") or ""))) and \
                not (kind in ("person", "face") and person_cut_problem(g["src"], kind, g.get("completed"))):
            with _LOCK:
                db = _db(job)
                db[key] = g
                _save_db(job, db)
            log(f"    xedit asset {kind} {req.get('name') or req.get('query') or req.get('describe')!r}: "
                f"from the subject cache ({g.get('source')})")
            return keep(g)
    t0 = time.time()
    try:
        if kind in ("person", "face"):
            if family == "roster" and "colour" not in req:     # ROSTER cut-outs stand in colour (the B&W drain needs colour)
                req = dict(req, colour=True)
            rec = _person(engine, job, req, folder, log, head=kind == "face")
        elif kind == "photo":
            rec = None
            if not req.get("name") or req.get("query_only"):    # R11: the job's own pictures of this, before the web
                rec = _from_pool(engine, job, req, at, folder, log, "photo", people or []) or None
            if rec is None:                      # (R10/R11: the film's own footage at these seconds comes before the
                rec = _photo(engine, job, req, folder, log, at=at)   # archive names inside _photo)
        elif kind == "place":
            rec = _place(engine, job, req, folder, family, look or {}, at, log, people or [])
        elif kind == "prop":
            rec = _prop(engine, job, req, folder, log, people or [])
        else:
            rec = _doc(engine, job, req, folder, log)
        rec["src"] = str(_finish(Path(rec["src"]), family, kind))
        w, h = _size(Path(rec["src"]))
        if kind in ("person", "face") and max(w, h) < (MIN_PERSON_PX * 0.6 if kind == "person" else 360):
            raise ValueError(f"the person is only {w}x{h} px once cut out (a distant figure — too small to fill a frame)")
        rec.update(kind=kind, w=w, h=h, req=req, s=round(time.time() - t0, 1), r11=True)
        if rec.get("ai") and (getattr(_TL, "no_footage", False) or _no_footage_yet(job)):
            rec["wait_footage"] = True                           # R11: a footage frame replaces it once there is one
        log(f"    xedit asset {kind} {req.get('name') or req.get('query') or req.get('describe')!r}: "
            f"{rec.get('source')} {w}x{h}" + (" (old photo)" if rec.get("old") else ""))
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - the director repairs the node
        msg = f"{type(e).__name__}: {str(e)[:160]}"
        transient = isinstance(e, SystemExit) or bool(re.search(r"budget|image service|has no way|drew nothing|"
                                                                r"timed? ?out|HTTP|connection|429|5\d\d|no footage", msg, re.I))
        # R11: XEDIT plans at stage 2, before the footage is cut — "nothing" then is not the job's final answer
        wait = kind in ("person", "face", "photo", "place") and (getattr(_TL, "no_footage", False) or
                                                                 _no_footage_yet(job))
        rec = {"error": msg + (" (the job had no footage yet)" if wait and "no footage" not in msg else ""),
               "kind": kind, "req": req, "transient": transient or wait, "r11": True}
        if wait:
            rec["wait_footage"] = True
        log(f"    xedit asset {kind} {req.get('name') or req.get('query') or req.get('describe')!r}: none — "
            f"{rec['error'][:120]}")
    with _LOCK:
        db = _db(job)
        db[key] = rec
        _save_db(job, db)
    if not rec.get("error"):
        _global_put(key, rec)
        keep(rec)
    return None if rec.get("error") else rec


def credits(job: Path) -> list:
    """[(kind, credit, source, url)] of every real picture the compositions use (for the description's sources)."""
    out = []
    for k, r in _db(job).items():
        if k.startswith("_") or not isinstance(r, dict) or r.get("error") or r.get("ai"):
            continue
        out.append((r.get("kind"), r.get("credit"), r.get("source"), r.get("url")))
    return out
