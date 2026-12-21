#!/usr/bin/env python3
"""reallib.py — a film's own library of REAL photographs, collected before its gaps are filled (look.gapfill.library).

The G36 test (GUNMETAL, 2026-12-16, 32 minutes): the gap filler searched a photo by each sentence's whole subject line
("G36 contract document with missing clause") — 11 of 90 found, 21 photos stood on the timeline 317 times, and the
search for "G11 heat testing" brought three BMW 7 Series (chassis code G11). What a film shows is a short list of
THINGS (the rifle, its rival, the army, the town, the minister), and Wikimedia Commons has hundreds of photographs of
each, filed by category with a title, a date and a licence. So:

  1. one Claude call reads the timed sentences and lists the things a camera can show, each with its Commons categories
     and searches and what it must NOT be, and says for every sentence which of them fit it, best first;
  2. Commons is asked for each (its categories, one level of subcategories, then the searches): bitmaps big enough,
     free licences only;
  3. Claude looks at numbered sheets of twelve with the web's titles and dates and keeps the pictures that really show
     the thing (the channel's look.real_stills.rule counts);
  4. each gap of the plan takes an unused photo of the thing its sentence is about, never one twice.

Files: <job>/gapfill/library/library.json {things, fits, photos}, the pictures beside it, <job>/photo_credits.json (the
description names the photographers of the photos the film shows). Never raises into the render: no library, and the gap
filler searches as before.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import wait as futures_wait
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "Frontier/6 (video tool; photo library)"}
MAX_THINGS = 40
SHEET = 12                       # pictures on one sheet Claude looks at
CANDS = 48                       # candidates looked at for one thing, at most ...
CANDS_MAIN = 160                 # ... for a thing most of the film is about (three per sentence it fits)
AGAIN_W = 40                     # a photo may come back this many sentences later (about four minutes) ...
USES = 3                         # ... and is shown this many times in a film, at most
MIN_W, MIN_H = 900, 560
_FREE = re.compile(r"^(public domain|pd\b|cc0|cc[ -]by(-sa)?[ -]\d|no restrictions|attribution)", re.I)
_NOT = re.compile(r"\b(logo|icon|map of|locator|coat of arms|wappen|flag of|diagram|chart|graph|screenshot|airsoft|toy|"
                  r"lego|video game|cosplay|render|clip ?art|stamp|signature|emblem|insignia)\b", re.I)
_LOCKS: dict = {}
_LOCK = threading.RLock()
_ASK = threading.BoundedSemaphore(3)
_PULL = threading.BoundedSemaphore(4)         # pictures downloaded at once, for the whole process
_API_LOCK = threading.Lock()
_LAST = [0.0]
API_GAP_S = 0.6

PLAN_PROMPT = """You are the picture researcher of a documentary film. Below is its narration, one numbered sentence per line.
Between its video clips the film shows REAL photographs. Wikimedia Commons is searched for them.

1. List the THINGS a photographer could have taken a picture of that this film needs: at most [N] of them — the main
objects by their exact model, their variants and parts, their rivals, the people by name, the army or company at
work, the towns, buildings and places, the events. Concrete and findable: "G36 rifle", "Bundeswehr soldiers in
Afghanistan", "Oberndorf am Neckar", never "contract with a missing clause" or "accuracy under heat". The film's main
subjects need several things each, seen differently (the rifle itself, soldiers firing it on a range, soldiers
carrying it abroad, police with it), because they fill most of the film. Give enough ordinary settings of this story
(ranges, barracks, parliament, courts, factories, the ministry) that every sentence has something true to show.
For each thing:
 - "name": what it is;
 - "categories": up to 5 Wikimedia Commons category names that probably hold it, best first, spelled as Commons spells
   them (often English, sometimes the local language), without "Category:";
 - "searches": 2 or 3 short searches (2-4 words; no sentence, no abstract word);
 - "must": what a picture must show to count, and what it must not be confused with (a model code that is also a
   car, a town with the same name, another person, another model of the same maker), and the years that fit;
 - "want": how many different pictures the film can use (4-30; the main subjects the most).
2. For EVERY numbered sentence, the things that fit what is said, best first, 2 to 4 of them by their index in your
list (0 = the first). A sentence about nothing that can be photographed gets the things its passage is about.

Return JSON only:
{"things": [{"name": "...", "categories": ["..."], "searches": ["..."], "must": "...", "want": 12}],
 "fits": {"0": [3, 0], "1": [0, 5]}}

THE FILM: [TITLE]
NARRATION:
[LINES]"""

LOOK_PROMPT = """The picture is a numbered sheet of candidate photographs for a documentary film. They were searched as:
[THING]
What counts: [MUST]
[RULE]
What Wikimedia Commons says each one is:
[CAPTIONS]

Keep every picture that works full screen in a serious documentary: a real photograph (or a period document or
drawing, when that is what is asked for) that really shows the thing named above, judged by its caption AND by what you
see; clear, not tiny in the frame, no big text, watermark or frame on it, not a map, logo, chart or screenshot, not a near
copy of another one on the sheet (keep the better). When caption and picture disagree or you are not sure it is the
right model, person or place: leave it out. A person is kept only when the caption names them.

Return JSON only, "q" from 1 (usable) to 5 (striking and exactly right), "shows" in at most 10 words:
{"keep": [{"n": 2, "q": 4, "shows": "soldier aiming a G36 on a range"}]}   ({"keep": []} when none works)"""


def on(look_gap: dict) -> bool:
    return bool((look_gap or {}).get("library") is True)


def _dir(job) -> Path:
    return Path(job) / "gapfill" / "library"


def _obj(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load(job) -> dict:
    try:
        d = json.loads((_dir(job) / "library.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("photos") else {}
    except (OSError, ValueError):
        return {}


# ── Wikimedia Commons ───────────────────────────────────────────────────────────────────────────────────────────────
def _get(params: dict) -> dict:
    """One question at a time for the whole process, API_GAP_S apart: asked side by side, Commons answered 429 and a
    rifle with hundreds of photographs came back with none (G36 test). Raises when it never answered."""
    import requests
    why = ""
    for k in range(6):
        with _API_LOCK:
            time.sleep(max(0.0, _LAST[0] + API_GAP_S - time.time()))
            try:
                r = requests.get(API, params=dict(params, action="query", format="json", formatversion=2), headers=UA, timeout=40)
                d = r.json() if r.status_code == 200 else {}
                if r.status_code == 200 and not d.get("error"):
                    return d.get("query") or {}
                why = f"HTTP {r.status_code} {str((d.get('error') or {}).get('code') or '')}".strip()
                wait = float(r.headers.get("Retry-After") or 0) or 4.0 * (k + 1)
            except Exception as e:                               # noqa: BLE001 - asked again
                why, wait = f"{type(e).__name__}", 4.0 * (k + 1)
            finally:
                _LAST[0] = time.time()
            if why.startswith("HTTP 429"):
                time.sleep(min(wait, 60.0))                      # everybody waits: the next one would be refused too
                continue
        time.sleep(min(wait, 30.0))
    raise RuntimeError(f"Wikimedia Commons did not answer ({why})")


_INFO = {"prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 500,
         "iiextmetadatafilter": "ImageDescription|DateTimeOriginal|LicenseShortName|Artist|AttributionRequired"}


def _text(v) -> str:
    v = (v or {}).get("value") if isinstance(v, dict) else v
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(v or "")))).strip()


def _rows(q: dict) -> list:
    out = []
    for p in sorted(q.get("pages") or [], key=lambda p: p.get("index", 0)):
        ii = (p.get("imageinfo") or [{}])[0]
        title = re.sub(r"^File:|\.\w{3,4}$", "", p.get("title", ""))
        w, h = int(ii.get("width") or 0), int(ii.get("height") or 0)
        md = ii.get("extmetadata") or {}
        lic = _text(md.get("LicenseShortName"))
        if ii.get("mime") not in ("image/jpeg", "image/png", "image/tiff", "image/webp") or w < MIN_W or h < MIN_H:
            continue
        if not 0.55 <= w / h <= 3.4 or _NOT.search(title) or not _FREE.match(lic):
            continue
        out.append({"title": title, "file": p.get("title", ""), "thumb": ii.get("thumburl") or ii.get("url"),
                    "url": ii.get("url"), "page": ii.get("descriptionurl") or "", "w": w, "h": h, "licence": lic,
                    "about": _text(md.get("ImageDescription"))[:220], "date": _text(md.get("DateTimeOriginal"))[:24],
                    "by": _text(md.get("Artist"))[:60]})
    return out


def _category(name: str) -> list:
    """The files of a Commons category and of its first subcategories (an empty list when there is no such category)."""
    name = re.sub(r"^\s*category:\s*", "", str(name or ""), flags=re.I).strip()
    if not name:
        return []
    def files(c, n):
        return _rows(_get(dict(_INFO, generator="categorymembers", gcmtitle=c, gcmtype="file", gcmlimit=n)))

    def subs(c):
        got = [x["title"] for x in _get({"list": "categorymembers", "cmtitle": c, "cmtype": "subcat", "cmlimit": 30})
               .get("categorymembers") or []]
        return [s for s in got if not re.search(r"logo|\bmaps?\b|flag|insignia|diagram|video|airsoft|coats? of arms|books", s, re.I)]
    out = files(f"Category:{name}", 60)
    level = subs(f"Category:{name}")[:8]
    for c in level:
        got = files(c, 30)
        if not got:                                              # "... by country": its own subcategories hold the files
            for cc in subs(c)[:4]:
                got += files(cc, 12)
        out += got
    return out


def _search(q: str) -> list:
    return _rows(_get(dict(_INFO, generator="search", gsrsearch=f"{q} filetype:bitmap", gsrnamespace=6, gsrlimit=40)))


def _mix(lists: list) -> list:
    """Turn by turn from every list: no single category or series fills the sheets; one photographer's run of the same
    title ("... 01", "... 02") gives four pictures at most."""
    out, seen, runs = [], set(), {}
    k = 0
    while any(k < len(x) for x in lists):
        for x in lists:
            if k < len(x) and x[k]["file"] not in seen:
                seen.add(x[k]["file"])
                run = re.sub(r"[\W\d_]+", "", x[k]["title"].lower())[:40]
                runs[run] = runs.get(run, 0) + 1
                if runs[run] <= 4:
                    out.append(x[k])
        k += 1
    return out


def candidates(thing: dict) -> list:
    lists, refused = [], None
    n_max = int(thing.get("cands") or CANDS)
    for c in (thing.get("categories") or [])[:5]:
        try:
            got = _category(str(c))
        except RuntimeError as e:                                # one refused question never costs the others' answers
            refused = e
            continue
        # evenly over a long category: its first files are one photographer's afternoon
        lists.append(got[::max(1, len(got) // n_max)] if len(got) > n_max else got)
    for s in (thing.get("searches") or [])[:3]:
        try:
            lists.append(_search(str(s)))
        except RuntimeError as e:                                # "cirrussearch-too-busy": the categories still answered
            refused = e
    if refused and not any(lists):
        raise refused
    return _mix([x for x in lists if x])[:n_max]


# ── the look ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _fetch(url: str, dest: Path) -> Path | None:
    import requests
    if dest.exists() and dest.stat().st_size > 2000:
        return dest
    for k in range(3):
        try:
            with _PULL:
                r = requests.get(url, headers=UA, timeout=60)
            if r.status_code == 200 and len(r.content) > 2000:
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_name(dest.name + f".{threading.get_ident()}.part")
                tmp.write_bytes(r.content)
                tmp.replace(dest)
                return dest
            if r.status_code in (403, 404):
                return None
            time.sleep(min(20.0, float(r.headers.get("Retry-After") or 2.5 * (k + 1))))
        except Exception:                                        # noqa: BLE001
            time.sleep(2.0 * (k + 1))
    return None


def _sheet(files: list, dest: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont
    cw, ch, cols = 400, 300, 4
    rows = (len(files) + cols - 1) // cols
    im = Image.new("RGB", (cols * cw, rows * ch), (40, 40, 40))
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype(str(Path(__file__).parent / "assets" / "fonts" / "Inter-Bold.ttf"), 34)
    except Exception:                                            # noqa: BLE001
        font = ImageFont.load_default()
    for i, f in enumerate(files):
        x, y = (i % cols) * cw, (i // cols) * ch
        try:
            p = Image.open(f).convert("RGB")
            p.thumbnail((cw - 6, ch - 6), Image.LANCZOS)
            im.paste(p, (x + (cw - p.width) // 2, y + (ch - p.height) // 2))
        except Exception:                                        # noqa: BLE001 - an empty cell is never kept
            pass
        d.rectangle([x, y, x + 50, y + 42], fill=(0, 0, 0))
        d.text((x + 6, y + 2), str(i + 1), fill=(255, 220, 0), font=font)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=88)
    return dest


def _judge(engine, k: int, thing: dict, rule: str, folder: Path, log, until: float = 0.0) -> list:
    kept_f = folder / "kept" / f"{hashlib.md5(json.dumps([thing, rule], sort_keys=True).encode()).hexdigest()[:14]}.json"
    try:                                                         # looked at already (a run stopped half way)
        got = json.loads(kept_f.read_text(encoding="utf-8"))
        if all(Path(r["small"]).exists() for r in got):
            return [dict(r, thing=k) for r in got]
    except (OSError, ValueError, TypeError, KeyError):
        pass
    if until and time.time() > until:                            # the search's time is up: the others' photos count
        return []
    try:
        cands = candidates(thing)
    except Exception as e:                                       # noqa: BLE001 - this thing has no photos then
        log(f"    photo library: {str(thing.get('name'))[:50]} — {str(e)[:100]}")
        return []
    with ThreadPoolExecutor(max_workers=4) as ex:
        files = list(ex.map(lambda c: _fetch(c["thumb"], folder / "thumbs" / (hashlib.md5(c["file"].encode()).hexdigest()[:12] + ".jpg")), cands))
    both = [(c, f) for c, f in zip(cands, files) if f]
    out = []

    def look(part):
        n, rows = part
        sheet = _sheet([f for _, f in rows], folder / "sheets" / f"{k:02d}_{n}.jpg")
        cap = "\n".join(f"{i}. {c['title'][:110]}" + (f" — {c['about'][:150]}" if c["about"] and c["about"][:40] != c["title"][:40] else "")
                        + (f" ({c['date'][:10]})" if c["date"] else "") for i, (c, _) in enumerate(rows, 1))
        prompt = (LOOK_PROMPT.replace("[THING]", str(thing.get("name"))).replace("[MUST]", str(thing.get("must") or "the thing itself"))
                  .replace("[RULE]", f"The channel's own photo rule: {rule}\n" if rule else "").replace("[CAPTIONS]", cap))
        with _ASK:
            got = _obj(engine.claude_vision(prompt, [sheet], max_tokens=1600))
        keep = []
        for x in got.get("keep") or []:
            try:
                i, q = int(x["n"]), float(x.get("q") or 1)
            except (TypeError, ValueError, KeyError):
                continue
            if 1 <= i <= len(rows) and q >= 2:
                keep.append(dict(rows[i - 1][0], small=str(rows[i - 1][1]), q=q, shows=str(x.get("shows") or "")[:90], thing=k))
        return keep
    parts = [(n, both[i:i + SHEET]) for n, i in enumerate(range(0, len(both), SHEET))]
    failed = 0
    for p in parts:
        if until and time.time() > until:
            failed += 1                                          # not seen to the end: looked at again next time
            break
        try:
            out += look(p)
        except (Exception, SystemExit) as e:                     # noqa: BLE001 - that sheet's pictures are not known
            failed += 1
            log(f"    photo library: a sheet of {str(thing.get('name'))[:40]!r} was not looked at — {str(e)[:80]}")
        if len(out) >= 1.6 * int(thing.get("want") or 8):
            break
    out.sort(key=lambda r: -r["q"])
    log(f"    photo library: {str(thing.get('name'))[:50]} — {len(out)} of {len(both)} kept")
    out = out[:max(4, int(thing.get("want") or 8))]
    if not failed:
        _write(kept_f, out)
    return out


# ── building it ─────────────────────────────────────────────────────────────────────────────────────────────────────
def build(engine, job, title: str, sents: list, rule: str, seen: list = (), log=print, budget_s: float = 0.0) -> dict:
    """The library of this film (from library.json when its narration is the same one). {} when it cannot be made.
    budget_s: the search stops then and the library is what was found so far, the things most sentences are about
    searched first (2026-12-17: 13 of 34 things in 22 minutes, the wait ran out and all 60 photos were lost)."""
    job = Path(job)
    with _LOCK:
        lock = _LOCKS.setdefault(str(job), threading.Lock())
    with lock:
        key = hashlib.md5(("|".join(f"{s['w']}:{s['text']}" for s in sents) + rule).encode()).hexdigest()
        old = load(job)
        if old.get("key") == key:
            return old
        t0 = time.time()
        folder = _dir(job)
        lines = "\n".join(f"{s['w']} {s['text'][:260]}" for s in sents)
        plan_f = folder / "things.json"
        try:
            plan = json.loads(plan_f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            plan = {}
        if plan.get("key") != key:
            plan = _obj(engine.claude(PLAN_PROMPT.replace("[N]", str(MAX_THINGS)).replace("[TITLE]", title).replace("[LINES]", lines),
                                      engine.SCRIPT_BODY_MODEL, max_tokens=16000))
            if not plan.get("things") or not isinstance(plan.get("fits"), dict):
                raise RuntimeError("no list of things came back")
            plan["key"] = key
            _write(plan_f, plan)
        things = [t for t in plan["things"] if isinstance(t, dict) and t.get("name")][:MAX_THINGS]
        for k, t in enumerate(things):                           # the things the film is about: more candidates, more kept
            n = sum(k in v for v in plan["fits"].values() if isinstance(v, list))
            if 3 * n > CANDS:
                t["cands"] = min(CANDS_MAIN, 3 * n)
                t["want"] = max(int(t.get("want") or 8), min(60, n // 3))
        log(f"  photo library: {len(things)} things to find real photographs of — " + ", ".join(str(t["name"]) for t in things)[:300])
        weight = {k: 0.0 for k in range(len(things))}
        for w, v in plan["fits"].items():                        # its first choice counts most, the opening a little more
            for n, k in enumerate(v if isinstance(v, list) else [v]):
                if k in weight:
                    weight[k] += (3.0 if n == 0 else 1.0) * (1.5 if str(w).isdigit() and int(w) < 12 else 1.0)
        until = t0 + budget_s if budget_s > 0 else 0.0
        found, late = [[] for _ in things], 0
        ex = ThreadPoolExecutor(max_workers=4)
        try:
            jobs = {ex.submit(_judge, engine, k, things[k], rule, folder, log, until): k
                    for k in sorted(weight, key=lambda k: -weight[k])}
            done, open_ = futures_wait(jobs, timeout=max(1.0, until + 45.0 - time.time()) if until else None)
            for f in done:
                found[jobs[f]] = f.result()
            late = len(open_)
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        if until and time.time() > until:
            log(f"  photo library: the {budget_s:.0f} s for the search are over — {sum(1 for x in found if x)} of {len(things)} "
                f"things have photos, the film uses those" + (f" ({late} still asked)" if late else ""))
        # one photograph once, whichever things found it: the best mark keeps it, the other things point to it
        import photofx
        photos, hashes = [], []
        for s in seen or ():
            try:
                hashes.append((photofx._phash(Path(s)), None))
            except Exception:                                    # noqa: BLE001
                pass
        for r in sorted([r for rows in found for r in rows], key=lambda r: -r["q"]):
            twin = next((p for p in photos if p["file"] == r["file"]), None)
            if twin is not None:
                twin["things"] = sorted(set(twin["things"]) | {r["thing"]})
                continue
            try:
                h = photofx._phash(Path(r["small"]))
            except Exception:                                    # noqa: BLE001
                continue
            if any(bin(h ^ x).count("1") <= 3 for x, _ in hashes):
                continue
            hashes.append((h, r["file"]))
            photos.append(dict(r, things=[r["thing"]]))
        # the full pictures (1920 px wide copies)
        def full(r):
            dest = folder / "photos" / (hashlib.md5(r["file"].encode()).hexdigest()[:12] + ".jpg")
            url = r["url"] if r["w"] <= 1920 and r["url"].lower().endswith((".jpg", ".jpeg", ".png")) else \
                re.sub(r"/500px-", "/1920px-", r["thumb"])
            if _fetch(url, dest) is None:
                return None
            try:
                from PIL import Image
                with Image.open(dest) as im:
                    if im.width < MIN_W:
                        return None
            except Exception:                                    # noqa: BLE001
                return None
            return dict(r, path=str(dest))
        with ThreadPoolExecutor(max_workers=3) as ex:
            photos = [p for p in ex.map(full, photos) if p]
        for p in photos:
            p.pop("small", None)
            p.pop("thing", None)
        lib = {"key": key, "things": things, "fits": {str(k): v for k, v in plan["fits"].items()}, "photos": photos,
               "s": round(time.time() - t0, 1)}
        _write(folder / "library.json", lib)
        log(f"  photo library: {len(photos)} real photographs of {sum(1 for x in found if x)} things in {lib['s']:.0f} s")
        return lib


# ── the gaps ────────────────────────────────────────────────────────────────────────────────────────────────────────
def items(lib: dict, seq: list, have: list, spread, zones: dict = None) -> tuple:
    """([photo items], [(sentence, v) left]): a photo of the library for each (sentence, v), most fitting first:
      1. one not shown yet, of a thing the sentence itself is about;
      2. one of those shown before, at least AGAIN_W sentences away, cropped closer (at most USES times in the film);
      3. the same two for the things its neighbours are about, then for the film's own main things;
    never of just anything that is left: the G36 test showed a range visitor's AR-15 on "a German infantryman" and the
    minister on soldiers firing, because the fitting pictures had run out and the leftovers had not.
    zones {sentence: its item}: a countdown of places. A neighbour, a "main thing" and a second showing then come from the
    same item only (2026-12-17: the castle of number four stood under the cellar of number one), and a photo of the
    item comes back sooner, for there is no other."""
    zones = zones or {}
    used: dict = {}                                              # path -> the sentences it was shown on
    for r in have:
        if r.get("kind") == "photo" and r.get("src"):
            used.setdefault(str(r["src"]), []).append(int(r.get("w") or 0))
    ids = {str(r.get("id")) for r in have}
    by: dict = {}
    for p in lib.get("photos") or []:
        if Path(p["path"]).exists():
            for k in p["things"]:
                by.setdefault(k, []).append(p)
    fits, count = {}, {}
    for k, v in (lib.get("fits") or {}).items():
        try:
            fits[int(k)] = [int(x) for x in (v if isinstance(v, list) else [v])]
        except (TypeError, ValueError):
            continue
        for n, x in enumerate(fits[int(k)]):
            count[x] = count.get(x, 0) + (2 if n == 0 else 1)
    main = [k for k in sorted(count, key=lambda k: -count[k]) if by.get(k)][:4]
    in_zone: dict = {}                                           # item -> its things, the ones it is most about first
    for w_, ks in fits.items():
        for n, x in enumerate(ks):
            z = in_zone.setdefault(zones.get(w_), {})
            z[x] = z.get(x, 0) + (2 if n == 0 else 1)
    again_w = 12 if zones else AGAIN_W

    def fresh(k):
        return next((p for p in by.get(k, []) if p["path"] not in used), None)

    def again(k, w):
        rows = [p for p in by.get(k, []) if 0 < len(used.get(p["path"], [])) < USES
                and min(abs(w - x) for x in used[p["path"]]) >= again_w]
        return min(rows, key=lambda p: (len(used[p["path"]]), -min(abs(w - x) for x in used[p["path"]])), default=None)

    out, rest, last = [], [], []
    for pair in seq:
        s, _v = pair
        w = int(s["w"])
        own = [k for k in fits.get(w, []) if by.get(k)]
        if zones:                                                # the list itself may name another item's thing here
            z = in_zone.get(zones.get(w)) or {}
            own = [k for k in own if 2 * z.get(k, 0) >= max([x.get(k, 0) for x in in_zone.values()] or [0])]
        near = [k for d in (1, -1, 2, -2, 3, -3) for k in fits.get(w + d, []) if by.get(k) and k not in own
                and (not zones or zones.get(w + d) == zones.get(w))]
        if zones:
            main = [k for k in sorted(z, key=lambda k: -z[k]) if by.get(k)
                    and 2 * z[k] >= max(x.get(k, 0) for x in in_zone.values())]
        tired = last[-1] if len(last) >= 2 and last[-1] == last[-2] else None    # two in a row: its second thing now
        hit = None
        for keys in (own, list(dict.fromkeys(near)), [k for k in main if k not in own and k not in near]):
            keys = [k for k in keys if k != tired] + [k for k in keys if k == tired]
            hit = next(((k, p) for k in keys for p in [fresh(k)] if p), None) or \
                next(((k, p) for k in keys for p in [again(k, w)] if p), None)
            if hit:
                break
        if not hit:
            rest.append(pair)
            continue
        k, p = hit
        turn = len(used.get(p["path"], []))
        used.setdefault(p["path"], []).append(w)
        last.append(k)
        n = 0
        while f"g{w:03d}_photo_lib{n}" in ids:
            n += 1
        iid = f"g{w:03d}_photo_lib{n}"
        ids.add(iid)
        name = str((lib["things"][k] if k < len(lib["things"]) else {}).get("name") or "")
        out.append({"kind": "photo", "id": iid, "w": s["w"], "ws": [s["w"]], "lib": True, "src": p["path"], "again": turn,
                    "subject": name, "slug": f"lib_{k}", "for": s["text"][:140], "credit": p.get("by"),
                    "file": p.get("file"), "shows": p.get("shows")})
    return out, rest


_PIC_WORDS = re.compile(r"\b(photographs?|photos?|pictures?|images?|close[- ]?up|vintage|product|shot|side view|high resolution)\b", re.I)


MATCH_PROMPT = """A card in a documentary film needs ONE photograph of: [SUBJECT]
(asked for as: [QUERY])

These photographs were already collected and checked for this film:
[LIST]

Which one shows that subject, or the very same place, product, person or company in another year? A different place, dish,
brand or person never does. An old date prefers an old picture, but the real thing today beats nothing.
Answer with JSON only: {"n": 3}   ({"n": 0} when none does)"""
_COMMON = {"the", "and", "with", "photograph", "photo", "historic", "vintage", "early", "old", "storefront", "exterior", "interior",
           "restaurant", "restaurants", "shop", "store", "factory", "plant", "building", "bottle", "sign", "detail", "street", "1900s"}


def from_film(engine, job, subject: str, query: str, log=print):
    """A photograph of `subject` from the film's own library (build), chosen by Claude from the titles — or None. HOMETOWN's
    timelines stood without a picture while six photographs of that very restaurant lay in the folder (2026-12-17)."""
    picks_f, key = Path(job) / "gapfill" / "card_picks.json", f"{str(subject).strip()}\n{str(query).strip()}"
    try:                                                         # a film rendered again keeps the photograph of each card
        known = json.loads(picks_f.read_text(encoding="utf-8"))   # (2026-12-17: every re-render took the next best one)
        if key in known and (not known[key] or Path(known[key]).exists()):
            return Path(known[key]) if known[key] else None
    except (OSError, ValueError, TypeError):
        pass

    def keep(path):
        with _LOCK:
            try:
                d = json.loads(picks_f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                d = {}
            picks_f.parent.mkdir(parents=True, exist_ok=True)
            _write(picks_f, dict(d, **{key: str(path or "")}))
    photos = load(job).get("photos") or []
    things = load(job).get("things") or []
    words = lambda s: {w for w in re.findall(r"[a-z0-9]{3,}", str(s).lower()) if w not in _COMMON}          # noqa: E731
    want = words(f"{subject} {query}")
    rows = []
    for p in photos:
        about = " ".join([str(p.get("title")), str(p.get("shows"))] + [str(things[k].get("name")) for k in p.get("things") or [] if k < len(things)])
        n = len(want & words(about))
        if n and Path(str(p.get("path"))).exists():
            rows.append((n, float(p.get("q") or 0), p))
    try:                                                         # a photograph already on another card comes last
        shown = {str(x.get("path")) for x in json.loads((Path(job) / "gapfill" / "card_photos.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        shown = set()
    rows = [r for r in rows if str(r[2].get("path")) not in shown] or rows
    rows = [p for _, _, p in sorted(rows, key=lambda x: (-x[0], -x[1]))[:16]]
    if not rows:
        return None
    lst = "\n".join(f"{i}. {p['title'][:100]} — {str(p.get('shows') or '')[:90]}" + (f" ({p['date'][:10]})" if p.get("date") else "")
                    + " [" + "; ".join(str(things[k].get("name"))[:50] for k in p.get("things") or [] if k < len(things)) + "]"
                    for i, p in enumerate(rows, 1))
    with _ASK:
        got = _obj(engine.claude(MATCH_PROMPT.replace("[SUBJECT]", subject or query).replace("[QUERY]", query).replace("[LIST]", lst),
                                 engine.SCRIPT_BODY_MODEL, max_tokens=200))
    n = int(got.get("n") or 0)
    if not 1 <= n <= len(rows):
        if got:
            keep("")
        return None
    p = rows[n - 1]
    keep(p["path"])
    log(f"    photo library: {str(subject)[:50]} — {p['title'][:60]}")
    _note(job, p, p["path"])
    return Path(p["path"])


def _note(job, p: dict, path) -> None:
    """The photograph on a card, kept for the description's credit line."""
    with _LOCK:
        f = Path(job) / "gapfill" / "card_photos.json"
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows = []
        f.parent.mkdir(parents=True, exist_ok=True)
        _write(f, [x for x in rows if x.get("path") != str(path)] + [dict({k: p.get(k) for k in ("title", "by", "licence", "page", "file")}, path=str(path))])


def one(engine, job, subject: str, query: str, folder: Path, rule: str = "", log=print, min_q: float = 2.0):
    """One free photograph of `subject` from Commons, looked at by Claude, full size in `folder` — or None. For a kit's
    cards (kits.py, kit.json "photo_library"): the web's photo search answers nothing on a rented server half the time
    (HOMETOWN, 2026-12-16: five of five cards went without a picture)."""
    folder, subject, query = Path(folder), str(subject or "").strip(), str(query or "").strip()
    meta = folder / "library_one.json"
    try:
        got = json.loads(meta.read_text(encoding="utf-8"))
        if got.get("q") == [subject, query, rule]:
            return Path(got["path"]) if got.get("path") and Path(got["path"]).exists() else None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    plain = re.sub(r"\s+", " ", _PIC_WORDS.sub(" ", query)).strip(" ,.-")
    short = " ".join(re.sub(r"[^\w\s'&-]", " ", re.split(r",| with | in | from | at ", re.sub(r"^(a|an|the)\s+", "", subject, flags=re.I))[0]).split()[:5])
    searches = [s for s in dict.fromkeys([plain, re.sub(r"\b1[89]\d\ds?\b|\b20\d\ds?\b", "", plain).strip(), short]) if s]
    thing = {"name": subject or plain, "must": subject or plain, "searches": searches, "categories": [short] if short else [], "want": 3, "cands": 24}
    path = None
    for p in _judge(engine, int(hashlib.md5(query.encode()).hexdigest()[:4], 16) % 90, thing, rule, folder, log):
        if float(p.get("q") or 0) < min_q:
            continue
        src = _fetch(str(p.get("url") or ""), folder / ("lib_" + hashlib.md5(p["file"].encode()).hexdigest()[:10] + Path(str(p["file"])).suffix.lower()))
        try:
            from PIL import Image
            im = Image.open(src or p["small"]).convert("RGB")
            im.thumbnail((2400, 2400), Image.LANCZOS)
            path = folder / "library_one.jpg"
            im.save(path, "JPEG", quality=91)
        except Exception:                                        # noqa: BLE001 - the next one then
            path = None
            continue
        _note(job, p, path)
        break
    folder.mkdir(parents=True, exist_ok=True)
    if path or (folder / "kept").exists():                       # an unanswered search is asked again next time
        _write(meta, {"q": [subject, query, rule], "path": str(path) if path else ""})
    return path


def credit_lines(job) -> list:
    """[line] for the description: the photographers of the library photos the timeline shows, in one line (YouTube's
    description ends at 5,000 characters); the whole list with its links goes to <job>/photo_credits.txt."""
    try:
        lib = load(job)
        by = {p["path"]: p for p in lib.get("photos") or []}
        try:
            fills = json.loads((Path(job) / "gapfill" / "fills.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            fills = []
        shown = {re.sub(r"_close$", "", Path(str(r[1])).stem) for r in json.loads((Path(job) / "plan.json").read_text(encoding="utf-8"))}
        rows = [by[f["src"]] for f in fills if f.get("src") in by and Path(f["path"]).stem in shown]
        try:                                                     # the photographs on the cards (one())
            rows += [x for x in json.loads((Path(job) / "gapfill" / "card_photos.json").read_text(encoding="utf-8")) if x.get("page")]
        except (OSError, ValueError):
            pass
        if not rows:
            return []
        (Path(job) / "photo_credits.txt").write_text("\n".join(
            f"{p['title']} — {p.get('by') or 'unknown'}, {p['licence']} — {p['page']}" for p in rows) + "\n", encoding="utf-8")
        names, out = [], ""
        for p in rows:
            n = re.sub(r"\s*\(.*?\)|^(photo|user|foto)\s*(by|:)?\s*", "", str(p.get("by") or ""), flags=re.I).strip(" ,;")
            if n and not re.match(r"public domain|cc0", p["licence"], re.I) and n not in names:
                names.append(n)
        for n in names:
            if len(out) + len(n) > 1100:
                out += " and others"
                break
            out += (", " if out else "") + n
        return ["Photographs via Wikimedia Commons (public domain, CC BY, CC BY-SA)" + (f": {out}" if out else "")]
    except Exception:                                            # noqa: BLE001 - never worth the description
        return []
