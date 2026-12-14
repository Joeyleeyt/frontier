#!/usr/bin/env python3
"""xedit/stills.py — STILLS PACE for XEDIT looks (Robin 10-15, run 4 "a slideshow: the same pilots photo ~12 s at the
start and again at the end"): a still never holds longer than 2.5 s (1.5 s inside the hook) and no photo is shown
twice in one film.

    pace2(plan, job, log, lead_holds) -> (plan, lead_holds)   (make_video._build_astro_motion_plan, look.v6.xedit)
    pace(plan, job, log, hook_s=None) -> plan

A long photo slot becomes sub-shots of the same length in total: the photo, then DETAIL crops of the same photo (on the
face when YuNet finds one, else the thirds — a cut to a closer framing reads as a new shot; only from a source big
enough to stay sharp), then other verified pictures of the job that the film has not shown yet (real_stills.json, the
XEDIT assets' real photos), nearest in time first. A photo that comes back later is swapped for an unused one (or a
crop of it when nothing else exists). Every sub-shot is its own slot, so the segment renderer gives each its own
move (push / pan / drift) — the variety comes with it.

Speed 10-23 (stage4.plan = pace2 took 13.9 min on Concorde, ~11.7 of them one ffmpeg / ffprobe / OpenCV call after
another on facts that depend only on a file). Same decisions, same files — the per-file facts are remembered or made
side by side, every decision loop stays sequential and unchanged; each switch brings the old way back:
  FRONTIER_PLAN_TIMERS=0   no stage4.plan.<step> sub-timers and no stage4.plan.counts row (S4P-1)
  FRONTIER_PROBE_MEMO=0    ffprobe asked every time (S4P-2; xedit/footfix.probe_duration)
  FRONTIER_ERA_PAR=0       the era looks one after another, their frames grabbed one by one (S4P-3; default 6)
  FRONTIER_DEDUPE_FAST=0   no same_pic pair memo, repeat-check frames grabbed in the loop (S4P-4)
  FRONTIER_FOOTFIX_FAST=0  the last look decodes a shot four times, in the loop (S4P-5)
  FRONTIER_CAP_POOL=0      the cap's cuts made one after another in the loop (S4P-6; default 4)
  FRONTIER_NOREP_FAST=0    the last repeat pass grabs its frames in the loop (S4P-7)
  FRONTIER_SAMEPIC_GEMM=0  same_pic's ORB 2-NN by OpenCV's matcher again, not one exact matrix product (S4P-8; default
                           auto = on where numpy's BLAS is Apple's Accelerate, 1 = on with any BLAS)
  FRONTIER_SENTCLOCK_FAST=0  _sentence_clock re-tokenizes every caption for every sentence, ffprobes the voice each
                           time, and every _Intercuts / _pool works it out 4 / 2 times (S4P-9)
  FRONTIER_PLAN_WORKERS=N  threads for the frame grabs / decodes (default 6, never more than cpus.available())
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

HOLD = 2.5
HOLD_HOOK = 1.5
MIN_CROP_W = 640                 # source pixels a crop keeps (1920 px out: <= 3x upscale; a short detail shot)


def _hook_s(job: Path, total_guess: float = 0.0) -> float:
    try:
        beats = json.loads((Path(job) / "beats.json").read_text(encoding="utf-8"))
        for b in beats if isinstance(beats, list) else []:
            if b.get("tag") == "HOOK_END" and b.get("t1"):
                return float(b["t1"])
    except (OSError, ValueError, AttributeError):
        pass
    try:
        ep = json.loads((Path(job) / "edit_plan.json").read_text(encoding="utf-8"))
        ie = float(((ep.get("intro") or {}).get("t1")) or 0)
        if ie > 0:
            return ie
    except (OSError, ValueError, AttributeError):
        pass
    return 15.0


_CLK = threading.local()        # S4P-9: .memo = {job: clock} while one _Intercuts / _pool is being made, else None


@contextlib.contextmanager
def _clock_scope():
    """S4P-9 (FRONTIER_SENTCLOCK_FAST): inside one _Intercuts (four sentence clocks: its clip pool, its picture pool
    twice, its sentence starts) or one _pool (two), on this thread, the clock is worked out once. Its inputs — needs.json,
    subs.srt, the voice's length, make_video's beat spans of those captions — are written in stages 1-2, never while
    the plan reads them, so the four answers a few milliseconds apart are one answer; each caller gets its own copy."""
    if not _on("SENTCLOCK_FAST") or getattr(_CLK, "memo", None) is not None:
        yield
        return
    _CLK.memo = {}
    try:
        yield
    finally:
        _CLK.memo = None


def _sentence_clock(job: Path) -> dict:
    """{beat w: second its sentence starts ON THE VOICE} — the planner's own beat spans (make_video._beat_spans: each
    beat found by its words in the captions); else needs.json's t scaled to the voice (run 5a: needs.json is on the
    clock before XEDIT pace compression, 72 s of beats for a 55 s voice — Bush's photos landed 10 s late)."""
    memo = getattr(_CLK, "memo", None)
    if memo is None:
        return _sentence_clock_calc(job)
    key = str(Path(job))
    if key in memo:
        _ff().count("sentence_clock_memo")
    else:
        memo[key] = _sentence_clock_calc(job)
    return dict(memo[key])


def _sentence_clock_calc(job: Path) -> dict:
    job = Path(job)
    _ff().count("sentence_clock")
    try:
        needs = [n for n in json.loads((job / "youtube" / "needs.json").read_text(encoding="utf-8")) if isinstance(n, dict)]
    except (OSError, ValueError):
        return {}
    out = {}
    try:
        import sys
        mv = sys.modules.get("make_video")
        spans = mv._beat_spans(job) if mv is not None and hasattr(mv, "_beat_spans") else {}
        out = {int(w): float(v[0]) for w, v in (spans or {}).items()}
    except Exception:                                            # noqa: BLE001
        out = {}
    runtime = max([float(n.get("t") or 0) + float(n.get("dur") or 0) for n in needs] or [0.0])
    total = 0.0
    fast = _on("SENTCLOCK_FAST")       # S4P-9: see below
    try:
        import subprocess
        if fast:                       # the same ffprobe, remembered per file version (footfix.probe_duration)
            total = _ff().probe_duration(job / "audio.mp3", 20)
        else:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(job / "audio.mp3")], capture_output=True, text=True, timeout=20)
            total = float(r.stdout.strip() or 0)
    except Exception:                                            # noqa: BLE001
        pass
    k = (total / runtime) if runtime > 0 and total > 0 else 1.0
    for n in needs:
        w = int(n.get("w") or 0)
        out.setdefault(w, float(n.get("t") or 0) * k)
    # R6: a sentence that OPENS a caption starts where that caption starts (the captions are timed on the voice's own
    # words; the planner's beat span put "But on October 27, a U-2 was shot down" 0.5 s late)
    try:
        import re as _re
        cues = []
        for blk in (job / "subs.srt").read_text(encoding="utf-8").split("\n\n"):
            m = _re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->", blk)
            if m:
                txt = " ".join(blk.split("\n")[2:])
                cues.append((int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000.0, txt))

        def toks(x):
            return _re.findall(r"[a-z0-9]+", str(x).lower())
        # S4P-9 (FRONTIER_SENTCLOCK_FAST; before 10-23 four of these made every new _Intercuts, which hold_cap,
        # no_repeat and the cap make for every spare they look for — 0.12-0.27 s each on a 20-min film, all but ~15 ms
        # of it 685,000 re-tokenized captions): each caption's words read once, and a sentence's head looked for only
        # in the captions that open with its first word, in caption order — every other caption fails
        # `toks(txt)[:len(head)] == head` anyway, so the first one found is the old loop's first one
        by_first = {}
        if fast:
            for st, txt in cues:
                tk = toks(txt)
                if tk:
                    by_first.setdefault(tk[0], []).append((st, tk))
        for n in needs:
            w = int(n.get("w") or 0)
            head = toks(n.get("text"))[:3]
            if len(head) < 2:
                continue
            if fast:
                for st, tk in by_first.get(head[0], ()):
                    if tk[:len(head)] == head and abs(st - out.get(w, st)) < 3.0:
                        out[w] = st
                        break
                continue
            for st, txt in cues:
                if toks(txt)[:len(head)] == head and abs(st - out.get(w, st)) < 3.0:
                    out[w] = st
                    break
    except (OSError, ValueError):
        pass
    return out


_PICK_STOP = {"the", "and", "for", "with", "from", "into", "over", "under", "after", "before", "photo", "photos", "image",
              "images", "picture", "stock", "archive", "file", "jpg", "png", "free", "download", "wallpaper", "1970s",
              "1960s", "1980s", "returned", "during", "their", "this", "that"}


def _words(text: str) -> set:
    import re
    import unicodedata
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z0-9]+", t) if (len(w) >= 3 or w.isdigit()) and w not in _PICK_STOP}


_PAD = {}
PAD_SHARE = 0.80                 # R11: a picture whose content fills less of its file than this has a flat border
PAD_MIN_W = 900                  # ... and once trimmed it needs this many content pixels across to fill a 1080p frame


def content_box(path: str) -> tuple:
    """R11 (Robin 10-16, 'Armáda…' 0:26: "ta fotka na bílém pozadí je moc malá" — an 1800x1800 file that is a 300 px
    thumbnail in a sea of white): (box (x0, y0, x1, y1) in file pixels, share of the file's area it covers) of the part
    that is not the flat border colour (white, black or any one colour round the edge). (None, 1.0) when unreadable."""
    key = str(path)
    try:
        st = Path(key).stat().st_mtime
    except OSError:
        return None, 1.0
    if key in _PAD and _PAD[key][0] == st:
        return _PAD[key][1]
    res = (None, 1.0)
    try:
        from PIL import Image, ImageChops
        with Image.open(key) as im:
            W, H = im.size
            sm = im.convert("RGB")
            sm.thumbnail((400, 400))
        w, h = sm.size
        px = sm.load()
        edge = [px[x, 0] for x in range(w)] + [px[x, h - 1] for x in range(w)] + \
               [px[0, y] for y in range(h)] + [px[w - 1, y] for y in range(h)]
        med = tuple(sorted(c[i] for c in edge)[len(edge) // 2] for i in range(3))
        flat = sum(1 for c in edge if max(abs(c[i] - med[i]) for i in range(3)) <= 10) / max(1, len(edge))
        lum = sum(med) / 3.0
        # a PADDED thumbnail: an (almost) perfectly even white or black frame round the whole picture — a plain grey
        # wall or a sky behind a portrait is the photo's own background, never a border (10-16: 81 false positives)
        if flat >= 0.97 and (lum >= 232 or lum <= 22):
            diff = ImageChops.difference(sm, Image.new("RGB", (w, h), med)).convert("L").point(lambda v: 255 if v > 24 else 0)
            bb = diff.getbbox()
            if bb:
                fx, fy = W / float(w), H / float(h)
                box = (int(bb[0] * fx), int(bb[1] * fy), int(round(bb[2] * fx)), int(round(bb[3] * fy)))
                res = (box, (box[2] - box[0]) * (box[3] - box[1]) / float(max(1, W * H)))
    except Exception:                                            # noqa: BLE001 - measured as full
        res = (None, 1.0)
    _PAD[key] = (st, res)
    return res


def padded(path: str) -> bool:
    """A picture that is mostly flat border (content_box share < PAD_SHARE)."""
    return content_box(path)[1] < PAD_SHARE


def unpadded(path: str, job: Path):
    """The picture without its flat border (a trimmed copy in xedit/stills), the picture itself when it has none, or
    None when what is left is too small to fill the frame (under PAD_MIN_W px across)."""
    box, share = content_box(path)
    if box is None or share >= PAD_SHARE:
        return str(path)
    if box[2] - box[0] < PAD_MIN_W:
        return None
    dest = Path(job) / "xedit" / "stills" / f"{Path(str(path)).stem}__trim{box[0]}_{box[1]}.jpg"
    try:
        if not dest.exists():
            from PIL import Image
            dest.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(str(path)) as im:
                im.convert("RGB").crop(box).save(dest, quality=93)
        _TRIM_OF[str(dest)] = str(path)              # f3_holds: the trimmed copy is that picture (_pic_key)
        return str(dest)
    except Exception:                                            # noqa: BLE001
        return None


_re_crop = re.compile(r"_c\d+(?:_\d+)?\.jpg$")


def origin_of(path: str, job: Path) -> str:
    """The footage step's original of a timeline copy (xedit/stills/<subject>__<file> -> real_stills/<subject>/<file>),
    else the path itself."""
    p = Path(str(path))
    if p.parent.name == "stills" and _re_crop.search(p.name):       # a crop: its source (_crops.json, _ORIGIN)
        src = _ORIGIN.get(str(p))
        if not src:
            try:
                src = json.loads((p.parent / "_crops.json").read_text(encoding="utf-8")).get(p.name)
            except (OSError, ValueError):
                src = None
        if not src:                              # an older crop: <source stem>_<md5(source path)[:6]>_cK_W.jpg
            m_ = re.match(r"(.+)_([0-9a-f]{6})_c\d+(?:_\d+)?\.jpg$", p.name)
            if m_:
                stem_, h_ = m_.group(1), m_.group(2)
                for root_ in (Path(job) / "real_stills", Path(job) / "xedit" / "assets", Path(job) / "photofx"):
                    for c in root_.rglob(f"{stem_}.*") if root_.is_dir() else []:
                        if h_ in (hashlib.md5(str(c).encode()).hexdigest()[:6],
                                  hashlib.md5(str(c.resolve()).encode()).hexdigest()[:6]):
                            src = str(c)
                            break
                    if src:
                        break
        if src and Path(str(src)).exists():
            return origin_of(str(src), job)
    if p.parent.name == "stills" and "__" in p.name:
        subj, _, rest = p.name.partition("__")
        root = Path(job) / "real_stills" / subj
        cand = root / rest
        if cand.exists():
            return str(cand)
        for c in sorted(root.glob(f"*/{rest}")) if root.is_dir() else []:   # bing/, cand_alt/, simple/
            return str(c)
    return str(p)


def picture_ok(path: str, job: Path) -> bool:
    """R11: a picture the timeline may show — not a stock library's watermarked preview, not an unrelated pick
    (relevant_pick on its original)."""
    try:
        return relevant_pick(origin_of(path, job))
    except Exception:                                            # noqa: BLE001
        return True


def _unpad(plan: list, job: Path, log) -> list:
    """R11: every photo of the plan without its flat border; one too small once trimmed leaves the timeline and its
    seconds go to the picture before it (else after it) — the cap / hold passes then cut them up as usual."""
    out, gone = [], []
    plan = [list(e) for e in plan]
    for i, e in enumerate(plan):
        if e[0] == "photo" and e[1] and not e[2]:
            good = unpadded(str(e[1]), job) if picture_ok(str(e[1]), job) else None
            if good is None:
                gone.append(Path(str(e[1])).name)
                if out:
                    out[-1][3] = round(float(out[-1][3]) + float(e[3]), 3)
                elif i + 1 < len(plan):
                    plan[i + 1][3] = round(float(plan[i + 1][3]) + float(e[3]), 3)
                else:
                    out.append(e)
                continue
            e[1] = good
        out.append(e)
    if gone:
        log(f"  pictures (XEDIT): {len(gone)} left the timeline (a stock preview with a watermark, an unrelated pick, or "
            f"too small inside a flat border) — " + ", ".join(gone[:4]))
    return [tuple(e) for e in out]


def relevant_pick(path: str) -> bool:
    """A photofx pick whose own title shares no word with what it was searched for is not a picture of it (run 5a-5:
    "Mapa České Republiky – vodstvo" came back as a pick for "MiG-25 crated and returned to Soviet Union" and showed
    under "the plane went back"). Pictures outside real_stills/<subject>/ (no photos.json) count as relevant.
    R11: a thumbnail in a flat border (too small once trimmed) is no pick at all."""
    p = Path(str(path))
    box, share = content_box(str(p))
    if box is not None and share < PAD_SHARE and box[2] - box[0] < PAD_MIN_W:
        return False
    meta = p.parent / "photos.json"
    if not meta.exists() and (p.parent.parent / "photos.json").exists():
        meta = p.parent.parent / "photos.json"       # R11: real_stills/<subject>/bing/cand_00.jpg — the subject's file
    if not meta.exists():
        return True
    try:
        d = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    want = _words(d.get("query")) | _words(p.parent.name.replace("_", " "))
    for pk in d.get("picks") or []:
        if Path(str(pk.get("photo") or "")).name == p.name:
            try:                                                  # R11: a stock library's preview is never a pick
                import photofx as _pfx
                if _pfx.is_stock(pk):
                    return False
            except Exception:                                     # noqa: BLE001
                pass
            src = str(pk.get("source") or "").lower()
            if any(src.endswith(x) for x in TRUSTED_SOURCES):     # an encyclopedia / archive file: its title is a
                return True                                       # file description ("A black-and-white version")
            got = _words(pk.get("title")) | _words(pk.get("source"))
            return bool(want & got) if len(got) >= 2 else True
    return True


EXACT_CHECK = """These {n} pictures were found for a documentary as photographs of: "{subject}".
For EACH picture say whether it shows THAT EXACT subject — not just its category. A named aircraft / ship / vehicle /
weapon must be that model (check wings, tail, engines, intakes: a B-57 or F-104 is not a U-2, an F-15 or MiG-21 is not
a MiG-25); a named person must be that person; a named place or building must be that one. Maps, drawings, renders,
posters, text-only images and unrelated scenes are NO. When unsure, NO.
Return JSON only: {{"ok": [1, 3], "why": "picture by picture, 4 words each"}} (1 = the first picture)."""


def exact_check(engine, job: Path, photos: list, log=print) -> list:
    """The real stills that show their EXACT subject (Robin 10-15: the photo search confused aircraft types — a B-57
    for the U-2, a twin-tail jet for the MiG-25): one vision look per subject over its pictures; cached per path in
    job/xedit/exact.json. Without vision in the process: unchanged."""
    if not photos or engine is None or not hasattr(engine, "claude_vision"):
        return list(photos or [])
    job = Path(job)
    cf = job / "xedit" / "exact.json"
    try:
        cache = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else {}
    except (OSError, ValueError):
        cache = {}
    try:
        rows = json.loads((job / "real_stills.json").read_text(encoding="utf-8"))
        subj_of = {str(r["path"]): str(r.get("subject") or "") for r in rows if isinstance(r, dict) and r.get("path")}
    except (OSError, ValueError):
        subj_of = {}
    groups = {}
    for p in photos:
        if str(p) in cache:
            continue
        groups.setdefault(subj_of.get(str(p)) or Path(str(p)).parent.name.replace("_", " "), []).append(str(p))
    for subject, ps in groups.items():
        for k in range(0, len(ps), 6):
            part = ps[k:k + 6]
            try:
                step = engine.claude_step("xedit.exact") if hasattr(engine, "claude_step") else None
                prompt = EXACT_CHECK.format(n=len(part), subject=subject[:160])
                from xedit import vision as _V
                raw = _V.look(engine, prompt, [Path(x) for x in part], kind="xedit.exact", max_tokens=400)
                import re as _re
                m = _re.search(r"\{.*\}", str(raw or ""), _re.S)
                ok = set(int(i) for i in (json.loads(m.group(0)).get("ok") or [])) if m else set(range(1, len(part) + 1))
            except Exception as e:                               # noqa: BLE001 - unchecked: kept as before
                log(f"    exact subject check skipped for {subject[:40]!r} ({type(e).__name__})")
                ok = set(range(1, len(part) + 1))
            for i, x in enumerate(part, 1):
                cache[x] = i in ok
    try:
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    except OSError:
        pass
    keep = [p for p in photos if cache.get(str(p), True)]
    if len(keep) < len(photos):
        log(f"  exact subject check (XEDIT): {len(photos) - len(keep)} real photo(s) left out — another model, person "
            f"or place than their sentence names")
    return keep


TRUSTED_SOURCES = ("wikipedia.org", "wikimedia.org", ".gov", ".mil", "archives.gov", "loc.gov", "archive.org",
                   "britannica.com", "apnews.com", "reuters.com")     # R11: never a stock library (watermarked previews)


def _pool(job: Path) -> list:
    """[(second or -1, path)] verified real pictures of this job: the footage step's real stills (each at its own
    sentence on the voice) and the XEDIT assets' real photos (people's verified originals, vision-picked places)."""
    with _clock_scope():
        return _pool_calc(job)


def _pool_calc(job: Path) -> list:
    out = []
    try:
        from xedit import assets as A
        clock = _sentence_clock(Path(job))
        rows = json.loads((Path(job) / "real_stills.json").read_text(encoding="utf-8")) \
            if (Path(job) / "real_stills.json").exists() else []
        rs = [(clock.get(int(r.get("w", -1)), -1.0), Path(r["path"])) for r in rows
              if isinstance(r, dict) and r.get("path") and Path(r["path"]).exists()]
        rs = [(t, p) for t, p in rs if relevant_pick(str(p))]
        for t, p in rs:
            out.append((float(t), str(p)))
        when = {}                                                   # the footage step's other verified picks of the same
        for t, p in rs:                                             # subject: at that subject's first sentence
            if t >= 0:
                when[Path(p).parent.name] = min(float(t), when.get(Path(p).parent.name, 1e9))
        for p in sorted((Path(job) / "real_stills").glob("*/cached_*.jpg")) + \
                sorted((Path(job) / "real_stills").glob("*/cand_*.jpg")):          # subjects (picked, not shown)
            if relevant_pick(str(p)):
                out.append((when.get(p.parent.name, -1.0), str(p)))
        try:                                     # the sentences that NAME each person: a person's verified photo
            needs = [n for n in json.loads((Path(job) / "youtube" / "needs.json").read_text(encoding="utf-8"))
                     if isinstance(n, dict)]          # belongs under them (run 5b-3: Anderson's under the deal)
        except (OSError, ValueError):
            needs = []

        def named_at(subject: str) -> list:
            last = (subject.split("_") or [""])[-1]
            if len(last) < 4:
                return []
            return sorted({clock[int(n.get("w") or 0)] for n in needs if int(n.get("w") or 0) in clock
                           and last in str(n.get("text") or "").lower()})
        db = A._db(Path(job))
        for k, r in db.items():
            if k.startswith("_") or not isinstance(r, dict) or r.get("error") or r.get("ai") \
                    or r.get("kind") not in ("person", "face", "place", "photo", "doc"):
                continue                                         # never a cut-out prop on black
            src = r.get("orig") if r.get("kind") in ("person", "face") else r.get("src")
            if src and Path(src).exists() and str(src).lower().endswith((".jpg", ".jpeg", ".png", ".webp")) \
                    and r.get("source") != "job footage":
                times = named_at(_subject(str(src))) if r.get("kind") in ("person", "face") else []
                for ts in times or [-1.0]:
                    out.append((float(ts), str(src)))
    except Exception:                                            # noqa: BLE001 - the plan's own pictures only
        pass
    try:                                         # R6: real pictures found for sentences that had none (fill_sentences)
        clock = _sentence_clock(Path(job))
        for r in json.loads((Path(job) / "xedit" / "sentence_stills.json").read_text(encoding="utf-8")):
            if Path(str(r.get("path"))).exists() and int(r.get("w", -1)) in clock:
                out.append((float(clock[int(r["w"])]), str(r["path"])))
    except (OSError, ValueError, TypeError):
        pass
    if _gap_on():                                # gap fill: the new pictures made for sentences (gapfill.py — frames
        try:                                     # of the film's unused footage, locators, drawn ones), on their words
            import gapfill as _GF
            rows_gf = _GF.pool_rows(Path(job))
            clock = _sentence_clock(Path(job)) if rows_gf else {}      # (no fills: no extra clock)
            for w, p in rows_gf:
                if int(w) in clock:
                    out.append((float(clock[int(w)]), str(p)))
        except Exception:                                        # noqa: BLE001 - the film's own pictures only
            pass
    try:                                         # the exact-subject look's NO (another model / person / place)
        bad = {k for k, v in json.loads((Path(job) / "xedit" / "exact.json").read_text(encoding="utf-8")).items() if v is False}
    except (OSError, ValueError):
        bad = set()
    out = [(t, p) for t, p in out if p not in bad]
    seen, uniq = set(), []
    for t, p in out:
        if (round(t, 2), p) not in seen and not (t < 0 and any(q == p for _t, q in uniq)):
            seen.add((round(t, 2), p))
            uniq.append((t, p))
    return uniq


_PH = {}


def _ph(path: str):
    """A perceptual hash (photofx._phash) — two downloads of one photograph count as one picture."""
    if path not in _PH:
        try:
            import photofx
            _PH[path] = photofx._phash(path)
        except Exception:                                        # noqa: BLE001
            _PH[path] = None
    return _PH[path]


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    ha, hb = _ph(a), _ph(b)
    if ha is None or hb is None:
        return False
    try:
        import photofx
        return bool(photofx._same_photo(ha, hb))
    except Exception:                                            # noqa: BLE001
        return bin(int(ha) ^ int(hb)).count("1") <= 6


def _subject(path: str) -> str:
    """The subject a picture belongs to: its real_stills/<subject>/ folder, or an XEDIT person/place asset's name."""
    import re
    name = Path(str(path)).parent.name
    if name in ("cand", "bing", "cut", "more"):
        name = Path(str(path)).parent.parent.name
    name = re.sub(r"^(person|face|place|photo|doc)_", "", name)
    name = re.sub(r"_[0-9a-f]{6}$", "", name)
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]


def crops(path: str, job: Path, n: int = 4, min_w: int = MIN_CROP_W) -> list:
    """Up to n detail crops (16:9) of a photo — on the face (1.6x, 2.2x) when YuNet finds one, and the thirds
    (left / right, 1.5x) — each a new framing (a punch-in on a detail)."""
    from PIL import Image
    import re as _re
    out = []
    if Path(str(path)).parent.name == "stills" or _re.search(r"_c\d+(?:_\d+)?\.jpg$", str(path)):
        return out                               # never a crop of a crop (run 5b-3: an aerial photo cropped twice = noise)
    if not picture_ok(str(path), job):           # R11: never a crop of a stock preview / padded thumbnail (Armáda 1:09:
        return out                               # an Alamy photo came back as cand_00_8a55cc_c4_640.jpg)
    try:
        im = Image.open(path)
        im.load()
    except Exception:                                            # noqa: BLE001
        return out
    W, H = im.size
    face, fbox = None, None
    try:
        from xedit import xcomp
        fi = xcomp.face_info(Path(path))
        if fi and fi.get("score", 1) >= 0.6:
            x, y, w, h = fi["box"]
            face = ((x + w / 2) * W, (y + h / 2) * H)
            fbox = (x * W, y * H, (x + w) * W, (y + h) * H)
    except Exception:                                            # noqa: BLE001
        face = None
    ddir = Path(job) / "xedit" / "stills"
    ddir.mkdir(parents=True, exist_ok=True)
    plans = ([(1.6, face), (2.2, face)] if face else []) + [(1.5, (W * 0.34, H * 0.5)), (1.5, (W * 0.66, H * 0.5)),
                                                            (1.35, (W * 0.5, H * 0.42))]
    for k, (z, (cx, cy)) in enumerate(plans, 1):
        if len(out) >= n:
            break
        cw = W / z
        ch = min(H, cw * 9 / 16)
        cw = ch * 16 / 9
        if cw < min_w:
            continue
        x0 = min(max(0.0, cx - cw / 2), W - cw)
        y0 = min(max(0.0, cy - ch * 0.45), H - ch)
        if fbox is not None:                     # R11 (Armáda 3:42: a face cut at the nose): a crop holds the whole face
            fx0, fy0, fx1, fy1 = fbox            # or none of it — never a face sliced by its edge
            inside = fx0 >= x0 - 2 and fy0 >= y0 - 2 and fx1 <= x0 + cw + 2 and fy1 <= y0 + ch + 2
            outside = fx1 <= x0 or fx0 >= x0 + cw or fy1 <= y0 or fy0 >= y0 + ch
            if not (inside or outside):
                continue
        dest = ddir / f"{Path(path).stem}_{hashlib.md5(str(path).encode()).hexdigest()[:6]}_c{k}_{int(min_w)}.jpg"
        if not dest.exists():
            im.convert("RGB").crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).save(dest, quality=93)
        _ORIGIN[str(dest)] = str(path)
        _crop_registry(job, dest, path)
        out.append(str(dest))
    return out


def _crop_registry(job: Path, dest, src) -> None:
    """R11: xedit/stills/_crops.json {crop file name: its source picture} — a crop keeps its origin across runs, so
    picture_ok can judge it by its source (stock preview, padded thumbnail, unrelated pick)."""
    f = Path(job) / "xedit" / "stills" / "_crops.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        d = {}
    if d.get(Path(str(dest)).name) != str(src):
        d[Path(str(dest)).name] = str(src)
        try:
            f.write_text(json.dumps(d, indent=0, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


def _ff():
    from xedit import footfix as FF
    return FF


def _mdur(path: str) -> float:
    """A clip's duration (ffprobe; 0.0 when unreadable). S4P-2: remembered per file version (footfix.probe_duration,
    FRONTIER_PROBE_MEMO); S4P-6: a piece the cap pool is still cutting is waited for first."""
    _await_cut(path)
    return _ff().probe_duration(path, 20)


def _on(name: str) -> bool:
    """A stage-4 plan speed switch (FRONTIER_<name>, default on; 0 = the way before 10-23)."""
    return os.environ.get(f"FRONTIER_{name}", "1").strip() != "0"


def _gap_on() -> bool:
    """FRONTIER_GAP_FILL_NEW (gapfill.py, default on): its pictures join the pool, one file never shows twice."""
    return os.environ.get("FRONTIER_GAP_FILL_NEW", "1").strip() != "0"


def _gap_fill(path: str) -> bool:
    """A picture gapfill.py made (era-matched by how it was made: frames of era-checked footage, maps, drawn in
    the film's era) — a filler may bring it in like one the era gate kept."""
    return _gap_on() and "gapfill" in Path(str(path)).parts


def _workers(default: int = 6) -> int:
    """Threads for the plan's per-file work (frame grabs, decodes): FRONTIER_PLAN_WORKERS (default 6), never more
    than the CPUs this render may use (cpus.available(): a cloud pod's quota, not its host's 112 cores)."""
    try:
        n = int(os.environ.get("FRONTIER_PLAN_WORKERS", "") or default)
    except ValueError:
        n = default
    try:
        import cpus
        n = min(n, int(cpus.available()))
    except Exception:                                            # noqa: BLE001 - no cpus module (a burst unit)
        n = min(n, os.cpu_count() or n)
    return max(1, n)


def _prefetch(fn, items: list, workers: int = None) -> None:
    """fn over items, `workers` at once, for its side effects (a frame on disk, a fact remembered) — a failure is
    left for the sequential loop after it, which makes that one again exactly as before."""
    items = list(items)
    n = min(int(workers or _workers()), len(items))
    if n <= 1:
        for x in items:
            try:
                fn(x)
            except Exception:                                    # noqa: BLE001
                pass
        return
    from concurrent.futures import ThreadPoolExecutor

    def safe(x):
        try:
            fn(x)
        except Exception:                                        # noqa: BLE001
            pass
    with ThreadPoolExecutor(max_workers=n, thread_name_prefix="xplan") as ex:
        list(ex.map(safe, items))


def _ptimer(job, name: str):
    """S4P-1: make_video._timed('stage4.plan.<name>') around one pace2 step (a ⏱ line + a _timings.jsonl row; the
    step watch knows it as a step of its own), a no-op without make_video or with FRONTIER_PLAN_TIMERS=0."""
    mv = sys.modules.get("make_video")
    tm = getattr(mv, "_timed", None) if mv is not None else None
    if tm is None or not _on("PLAN_TIMERS"):
        return contextlib.nullcontext()
    try:
        return tm(f"stage4.plan.{name}", Path(job))
    except Exception:                                            # noqa: BLE001 - measuring never stops a plan
        return contextlib.nullcontext()


def _plan_counts(job, c0: dict, e0: dict, t0: float, log) -> dict:
    """S4P-1: what this pace2 ran — ffprobes asked / remembered, frame grabs, decodes, cuts, encodes, same_pic pairs
    compared / remembered, ORB features, era looks (asked again, failed) — as one 'stage4.plan.counts' row in the
    job's _timings.jsonl (s = pace2's seconds) and one log line."""
    FF = _ff()
    with FF._COUNT_LOCK:
        c = {k: v - c0.get(k, 0) for k, v in FF.COUNTS.items() if v - c0.get(k, 0)}
    try:
        from xedit import framegate as FG
        c.update({f"era_{k}": v - e0.get(k, 0) for k, v in FG.ERA_STATS.items() if v - e0.get(k, 0)})
    except Exception:                                            # noqa: BLE001
        pass
    s = round(time.time() - t0, 2)
    mv = sys.modules.get("make_video")
    sl = getattr(mv, "_speedlog", None) if mv is not None else None
    if sl is not None:
        try:
            sl.record("stage4.plan.counts", s, job_dir=Path(job), t0=t0, **c)
        except Exception:                                        # noqa: BLE001
            pass
    log("  plan counts (XEDIT): " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())) + f" in {s:.0f} s")
    return c


# S4P-6: the cap's cuts made side by side — str(dest) -> its Future while the pool cuts it (None outside a pooled cap)
_PENDING: dict = {}
_PENDING_LOCK = threading.Lock()


def _await_cut(path) -> None:
    """A piece the cap pool is still cutting is finished before anyone reads it (a duration, a frame)."""
    if not _PENDING:
        return
    with _PENDING_LOCK:
        f = _PENDING.get(str(path))
    if f is not None:
        try:
            f.result()
        except Exception:                                        # noqa: BLE001 - the pool's join sees it failed
            pass


TRIM_MIN = 1.2          # a scene held this long past its end (or on its first frame before its start) gives the time away


def _trim_holds(plan: list, job: Path, log, lead_holds: dict) -> tuple:
    """Scenes the timeline HELD because it had nothing else (run 5a: a 5 s dateline ran 11 s, a 0.8 s transition 6 s,
    a 3.8 s composition 10.4 s — frozen frames are stills too): the held time goes to a real photo of the job not on
    screen yet, nearest in time to those words (the split below cuts it into <= 2.5 s sub-shots). A lead hold (the
    scene came in early, holding its first frame) becomes a photo BEFORE the scene, so its animation still lands on
    its words. (plan, lead_holds, {old index: new index})."""
    pool = _pool(job)
    shown = [str(e[1]) for e in plan if e[0] == "photo"]
    spare = [(t, p) for t, p in pool if not any(_same(p, s_) for s_ in shown)]

    def take(at: float):
        """An unused picture whose sentence is being spoken at `at` (begun up to 8 s before) — None rather than
        another subject's picture under these words."""
        cand = [(max(0.0, at - ts) if ts <= at + 0.3 else 99.0, j) for j, (ts, _q) in enumerate(spare) if ts >= 0]
        cand = [c for c in cand if c[0] <= 8.0]
        if not cand:
            return None
        j = min(cand)[1]
        got = spare.pop(j)[1]
        spare[:] = [(ts, q) for ts, q in spare if not _same(q, got)]
        return got

    out, holds, imap, t, n = [], {}, {}, 0.0, 0
    for i, e in enumerate(plan):
        kind, path, leak, dur = e[0], str(e[1]), e[2], float(e[3])
        lh = float((lead_holds or {}).get(str(i), 0) or 0)
        if kind == "motion" and path:
            md = _mdur(path)
            if lh >= TRIM_MIN:
                p = take(t)
                if p:
                    out.append(("photo", p, False, round(lh, 3)))
                    t, dur, lh, n = t + lh, dur - lh, 0.0, n + 1
            if lh > 0.6 and re.match(r"xedit_\d\d_", Path(path).name) and out and not out[-1][2] and \
                    out[-1][0] in ("video", "photo", "motion") and not re.match(r"xedit_\d\d_", Path(str(out[-1][1])).name):
                # R7: a composition's FIRST frame is its empty ground (BLUEPRINT: a bare blue field) — held 2-3 s it
                # reads as a blank frame (v7c 0:09, 0:30, 1:54, 2:03); the picture before runs on instead
                give = round(lh - 0.5, 3)
                o = out[-1]
                out[-1] = (o[0], o[1], o[2], round(float(o[3]) + give, 3))
                t, dur, lh = t + give, dur - give, 0.5
            tail = dur - lh - md - 0.3 if md > 0 else 0.0
            imap[i] = len(out)
            if lh > 0.01:
                holds[str(len(out))] = round(lh, 3)
            if tail >= TRIM_MIN:
                p = take(t + dur - tail)
                if p:
                    out.append((kind, path, leak, round(dur - tail, 3)))
                    out.append(("photo", p, False, round(tail, 3)))
                    t, n = t + dur, n + 1
                    continue
            out.append((kind, path, leak, round(dur, 3)))
            t += dur
            continue
        imap[i] = len(out)
        if lh > 0.01:
            holds[str(len(out))] = round(lh, 3)
        out.append(tuple(e))
        t += dur
    if n:
        log(f"  stills pace (XEDIT): {n} held scene stretch(es) given to real photos instead of frozen frames")
    return out, holds, imap


def _on_words(plan: list, job: Path, log) -> list:
    """Each real photo slot shows the picture of what is SPOKEN then: the unused verified picture whose sentence began
    nearest before the slot (or begins within 1.5 s) — the planner's story bag drifts when the slots before were busy
    (run 5a: Bush's photos under "the plane went back to the Soviet Union", Ford's under Bush's line). When every
    picture of those words is on screen already: a detail crop of one (a new framing), never another subject's photo
    and never the same picture again. Pictures of the job only (real_stills + XEDIT real assets)."""
    pool = [(t, p) for t, p in _pool(job) if t >= 0]
    if not pool:
        return plan
    used, out, t, moved, cropped = [], [], 0.0, 0, 0

    def score(ts: float) -> float:              # a sentence begun (0.3 s grace) — the footage gate judges the words
        return max(0.0, t - ts) if ts <= t + 0.3 else 99.0   # UNDER the slot (run 5b-3: Anderson 0.8 s early, rejected)

    for e in plan:
        if e[0] == "photo" and e[1]:
            near = sorted((score(ts), p) for ts, p in pool if score(ts) <= 8.0)
            fresh = [p for _d, p in near if not any(_same(p, u) for u in used)]
            if fresh:
                if fresh[0] != str(e[1]):
                    moved += 1
                e = (e[0], fresh[0], e[2], e[3])
            elif near or any(_same(str(e[1]), u) for u in used):
                base = near[0][1] if near else str(e[1])
                alt = next((c for mw in (MIN_CROP_W, 480) for c in crops(base, job, min_w=mw) if c not in used), None)
                if alt:
                    e = (e[0], alt, e[2], e[3])
                    cropped += 1
            used.append(str(e[1]))
        out.append(tuple(e))
        t += float(e[3])
    if moved or cropped:
        log(f"  stills pace (XEDIT): {moved} photo slot(s) now show the picture of the words spoken under them, "
            f"{cropped} a detail crop of it (its pictures were on screen already)")
    return out


def _unique_names(plan: list, job: Path) -> list:
    """Two different pictures with one file name (real_stills/<subject>/cached_00.jpg) read as a repeat to the
    footage gate (it keys by name: run 5a held Ford's photo 6 s over Bush's) — the later one gets a named copy."""
    import shutil
    first, out = {}, []
    ddir = Path(job) / "xedit" / "stills"
    for e in plan:
        if e[0] == "photo" and e[1]:
            p = Path(str(e[1]))
            if p.name in first and first[p.name] != str(p) and not _same(first[p.name], str(p)):
                ddir.mkdir(parents=True, exist_ok=True)
                dest = ddir / f"{_subject(str(p)) or 'pic'}__{p.name}"
                try:
                    if not dest.exists():
                        shutil.copy2(p, dest)
                    e = (e[0], str(dest), e[2], e[3])
                except OSError:
                    pass
            first.setdefault(Path(str(e[1])).name, str(e[1]))
        out.append(tuple(e))
    return out


CAP = 4.0                       # no single visual longer, maps included (Robin 10-15, round 5)
SLOW_MAX = 2.0                  # R7: a scene's move is never slower than this (v7: 7.9x / 9.5x crawls)
_ORIGIN = {}                    # a file made from another (a piece, a punch-in, a fixed clip, a crop) -> its source
_BANNED = set()                 # shots the repeat check took off the timeline (a composition shows their frame)
_ERA_BANNED = set()             # R8: footage / photos the era gate found modern (or a presenter) for this story
_ERA_OK = set()                 # R8: ... and the ones it looked at and kept (the only ones a filler may bring in)


def _root(p: str) -> str:
    p = str(p)
    for _ in range(8):
        if p not in _ORIGIN:
            break
        p = _ORIGIN[p]
    return p


# ── f3_holds (10-24): one picture whatever its copy, and the era gate's verdict on every picture of every source ─────
_TRIM_OF = {}                   # a trimmed copy (unpadded: xedit/stills/<stem>__trimX_Y.jpg) -> the picture it was cut from
_ERA_RAN = set()                # str(job): the era gate looked at this job's pictures in this process
_ERA_UNJUDGED = {}              # str(job) -> pictures era_admit asked about and got no verdict for (asked once only)
_ERA_DOWN = {}                  # str(job) -> era_admit's looks that came back with nothing at all (vision down)
_ERA_FILE = {}                  # str(job) -> (the two files' (mtime, size), _era_file's sets)


def _pic_key(path, job) -> str:
    """ONE picture whatever form it takes on the timeline (Robin: Ken Burns moves over different crops of one picture
    are one picture): a detail crop or a renamed copy -> its original (origin_of), a trimmed copy -> its source, a
    photofx `_view` framing of cand_NN -> cand_NN."""
    p = _TRIM_OF.get(str(path), str(path))
    try:
        p = origin_of(p, Path(job))
    except Exception:                                            # noqa: BLE001 - the file itself
        pass
    p = _TRIM_OF.get(p, p)
    q = Path(p)
    return str(q.with_name(re.sub(r"_view$", "", q.stem) + q.suffix))


def _era_file(job) -> dict:
    """The era gate's verdicts kept with the job (xedit/era_looks.json, written by _era_gate; the early scan's
    xedit/era_banned.json): {"banned": set of paths / picture keys, "ok": set, "gate": the stage-4 gate's file is
    there} — a re-plan in another process (the self-review's audit, a resumed render) keeps them."""
    job = Path(job)
    sig = []
    for n in ("era_looks.json", "era_banned.json"):
        try:
            st = (job / "xedit" / n).stat()
            sig.append((st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append(None)
    hit = _ERA_FILE.get(str(job))
    if hit is not None and hit[0] == sig:
        return hit[1]
    out = {"banned": set(), "ok": set(), "gate": False}
    _ERA_FILE[str(job)] = (sig, out)
    if sig == [None, None]:
        return out
    try:
        d = json.loads((job / "xedit" / "era_looks.json").read_text(encoding="utf-8"))
        out["banned"] |= set(d.get("banned") or [])
        out["ok"] |= set(d.get("ok") or [])
        out["gate"] = True                           # the stage-4 gate looked at this job's pictures
    except (OSError, ValueError, AttributeError):
        pass
    try:
        out["banned"] |= set((json.loads((job / "xedit" / "era_banned.json").read_text(encoding="utf-8")) or {}).keys())
    except (OSError, ValueError, AttributeError):
        pass
    return out


def _era_every() -> bool:
    """FRONTIER_ERA_EVERY (default on; 0 = before 10-24): every picture a later pass brings in (pool_fill for the audit's
    repairs and the scenes' run-ons, the spare pictures, the intercuts) passes the era gate's verdict — on its own path,
    on the picture it was made from (a crop, a trimmed or renamed copy: q7c's modern Concorde came back as
    xedit/stills/h_tel_de_crillon..__cand_10.jpg), kept with the job — and one never looked at is looked at then."""
    return _on("ERA_EVERY")


def _era_banned(path, job) -> bool:
    p = str(path)
    if p in _ERA_BANNED:
        return True
    if not _era_every():
        return False
    k = _pic_key(p, job)
    if k in _ERA_BANNED:
        return True
    try:
        o = origin_of(p, Path(job))
    except Exception:                                            # noqa: BLE001
        o = p
    if o in _ERA_BANNED:
        return True
    f = _era_file(job)["banned"]
    return bool(f) and (p in f or k in f or o in f)


def _era_ctx(job) -> tuple:
    """(era, people) the era gate asks with; ('', []) for a story of today / without an era (no gate)."""
    from xedit import framegate as FG
    era = ""
    try:
        pl = json.loads((Path(job) / "xedit" / "plan.json").read_text(encoding="utf-8"))
        era = str(((pl.get("palette") or {}).get("analysis") or {}).get("era") or "")
    except (OSError, ValueError, AttributeError):
        pass
    if not era or re.search(r"\b20[12]\d\b", era):
        return "", []
    try:
        _s, people = FG.job_context(Path(job))
    except Exception:                                            # noqa: BLE001
        people = []
    return f"{era} ({_title_of(Path(job))})", people


def era_admit(paths, job, log=None) -> set:
    """The paths of `paths` the timeline may take now: never one the era gate took out (or a copy / crop of one);
    once the gate ran for this job, a picture it never saw is looked at now (once — framegate.pic_cache) under the
    gate's pool rule (no words: modern, presenter or drama out; Frontier's own drawn pictures only when modern) and
    one that cannot be judged stays out (the spares' rule: only what the gate kept). Without a gate (a story of today,
    no vision): every picture not taken out. FRONTIER_ERA_EVERY=0: by its exact path only."""
    from xedit import framegate as FG
    job = Path(job)
    paths = [str(p) for p in paths]
    if not _era_every():
        return {p for p in paths if p not in _ERA_BANNED}
    ok_f = None
    ran = str(job) in _ERA_RAN
    out, unknown = set(), []
    for p in paths:
        if _era_banned(p, job):
            continue
        if p in _ERA_OK or _pic_key(p, job) in _ERA_OK:
            out.add(p)
            continue
        if ok_f is None:
            ef = _era_file(job)
            ok_f = ef["ok"]
            ran = ran or bool(ef["gate"])
        if not ran or p in ok_f or _pic_key(p, job) in ok_f:
            out.add(p)
            continue
        if FG.own_on() and FG.own_kind(p, job) == "map":   # Frontier's own locator still: never asked (the gate's rule)
            out.add(p)
            continue
        unknown.append(p)
    nolook = _ERA_UNJUDGED.setdefault(str(job), set())
    unknown = [p for p in unknown if p not in nolook]          # asked once already and not judged: out, not asked
    if unknown:
        looks = _era_look_now(unknown, job, log)
        for p in unknown:
            kind = "video" if p.lower().endswith((".mp4", ".mov", ".webm", ".mkv")) else "photo"
            lk = looks.get(p)
            if lk is None:                   # the gate ran and this one cannot be judged: not brought in (as the
                nolook.add(p)                # spares were: only what the gate kept) — and never asked again here
                continue
            if FG.era_out(lk, kind, "", FG.own_kind(p, job)):
                _ERA_BANNED.add(p)
                continue
            _ERA_OK.add(p)
            out.add(p)
    return out


def _era_look_now(paths: list, job: Path, log=None) -> dict:
    """{path: look} for pictures the gate never saw (a frame at 40 % for a clip), through the job's per-picture cache."""
    import sys as _sys
    from xedit import framegate as FG
    mv = _sys.modules.get("make_video")
    if mv is None or not hasattr(mv, "claude_vision"):
        return {}
    era, people = _era_ctx(job)
    if not era:
        return {}
    if _ERA_DOWN.get(str(job), 0) >= 2:              # two looks in a row came back with nothing: vision is down —
        return {}                                    # unjudged (out), never another 300 s request timeout per call
    import tempfile
    items = []
    try:
        with tempfile.TemporaryDirectory(prefix="era_now_") as td:
            for k, p in enumerate(paths):
                if p.lower().endswith((".mp4", ".mov", ".webm", ".mkv")):
                    o = Path(td) / f"n{k:03d}.jpg"
                    try:
                        d_ = _mdur(p) or 2.0
                        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d_ * 0.4:.2f}", "-i", p, "-frames:v",
                                        "1", "-vf", "scale=640:-2", "-q:v", "3", str(o)], capture_output=True,
                                       timeout=60)
                    except Exception:                            # noqa: BLE001 - a grab that stalls: unjudged
                        continue
                    if o.exists():
                        items.append((p, o))
                elif Path(p).exists():
                    items.append((p, Path(p)))
            with FG.pic_cache(Path(job) / "xedit" / "era_pics.json", "gate"):   # the gate's verdicts (its stage)
                looks = FG.era_look(mv, items, era, log or (lambda *_a: None), people) if items else {}
    except Exception:                                            # noqa: BLE001 - unjudged (era_admit: out)
        looks = {}
    if items:
        _ERA_DOWN[str(job)] = 0 if looks else _ERA_DOWN.get(str(job), 0) + 1
    if looks and log:
        n = sum(1 for p, lk in looks.items() if lk and (lk[0] or lk[2]))
        log(f"  era gate (XEDIT): {len(looks)} picture(s) the gate had not seen looked at now — {n} modern / drama")
    return looks


def _ffcut(src: str, a: float, b: float, dest: Path, punch: float = 1.0, vf_extra: str = "", record: bool = True) -> bool:
    """[a, b] of a clip / scene as its own 30 fps file (punch > 1: a centred punch-in, a new framing). record=False (the
    cap pool): the piece's origin is the caller's to note."""
    import subprocess
    vf = []
    if punch > 1.0:
        vf.append(f"crop=iw/{punch:.3f}:ih/{punch:.3f},scale=1920:1080:flags=lanczos,setsar=1")
    if vf_extra:
        vf.append(vf_extra)
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, a):.3f}", "-t", f"{max(0.1, b - a):.3f}", "-i", str(src),
           "-an"] + (["-vf", ",".join(vf)] if vf else []) + ["-c:v", "libx264", "-preset", "medium", "-crf", "17",
                                                            "-pix_fmt", "yuv420p", "-r", "30", str(dest)]
    _ff().count("cut")
    try:
        subprocess.run(cmd, capture_output=True, timeout=600)
    except Exception:                                            # noqa: BLE001
        return False
    ok = dest.exists() and dest.stat().st_size > 1000
    if ok and record:
        _ORIGIN[str(dest)] = str(src)
    return ok


_CUTPOOL = [None]               # S4P-6: the ThreadPoolExecutor of the cap running now (None: cuts in the loop)


def cap_pool_size() -> int:
    """S4P-6: FRONTIER_CAP_POOL cuts at once (default 4; 0 or 1 = each cut in the loop, as before 10-23)."""
    try:
        n = int(os.environ.get("FRONTIER_CAP_POOL", "4") or 4)
    except ValueError:
        n = 4
    return max(1, min(n, _workers(n))) if n > 1 else 1


def _cut(src: str, a: float, b: float, dest: Path, punch: float = 1.0, vf_extra: str = "") -> bool:
    """_ffcut — or, inside a pooled cap, the same cut handed to the pool: True at once (the loop goes on as after a
    cut that worked, which is what nearly every cut does); the pool's join checks every cut and a failed one makes the
    cap run again one cut at a time, so its decisions are the old loop's. The piece's origin is known at once."""
    pool = _CUTPOOL[0]
    if pool is None:
        return _ffcut(src, a, b, dest, punch=punch, vf_extra=vf_extra)
    key = str(dest)
    with _PENDING_LOCK:
        if key not in _PENDING:
            _PENDING[key] = pool.submit(_ffcut, src, a, b, dest, punch, vf_extra, False)
    _ORIGIN[key] = str(src)
    return True


def _clip_pool(job: Path, plan: list) -> list:
    """[(sentence second, path, seconds)] the job's cut clips (they passed the footage step's gates) that the
    timeline does not show — the intercuts."""
    clock = _sentence_clock(job)
    try:
        rows = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    on = {Path(_root(str(e[1]))).name for e in plan if e[0] == "video"}
    comp = {c.replace("-", "_") for _p, c in _comp_pictures(job) if c.startswith("yt_")}
    out = []
    for r in rows if isinstance(rows, list) else []:
        p = Path(str(r.get("path") or ""))
        if p.name in on or not p.exists() or str(p) in _BANNED or p.stem.replace("-", "_") in comp:
            continue                     # (a clip whose frame a composition shows would be that picture again)
        out.append((clock.get(int(r.get("w") or -1), -1.0), str(p), float(r.get("dur") or _mdur(str(p)) or 0)))
    return out


class _Intercuts:
    """Unused real shots, then unused verified pictures, of the words spoken at a moment (never one already on the
    timeline or already taken)."""

    def __init__(self, job: Path, plan: list):
        _ff().count("intercuts")                     # S4P-9: how many a plan makes (the counts row)
        with _clock_scope():
            self.clips = [c for c in _clip_pool(job, plan) if not _era_banned(c[1], job)]   # f3_holds: and copies,
            self.pics = [(ts, p) for ts, p in _pool(job) if ts >= 0 and not _era_banned(p, job)]  # kept with the job
            self.used_c = set()
            self.used_p = [str(e[1]) for e in plan if e[0] == "photo"]
            self.starts = sorted({round(float(v), 2) for v in _sentence_clock(job).values() if float(v) >= 0})
        self.job = Path(job)
        self.comp_pics = [p for p, _c in _comp_pictures(job)] + [f for f, _s in _bite_pictures(job)]   # R6: a
        # picture a composition or a primary-source clip shows is never an
        self._shown = {}                                           # intercut (v6c: Khrushchev's group photo twice)

    def _comp_shows(self, path: str, kind: str) -> bool:
        if path not in self._shown:
            pics = [path] if kind == "photo" else _frames(path, self.job)
            if _on("DEDUPE_FAST"):                   # S4P-4: the same pairs, side by side
                self._shown[path] = _first_same([(q, cp) for q in pics for cp in self.comp_pics]) is not None
            else:
                self._shown[path] = any(same_pic(q, cp) for q in pics for cp in self.comp_pics)
        return self._shown[path]

    def sentences(self, t: float) -> set:
        """The sentence spoken at t (its start), and the one before when t is within 1.5 s of the new one — an
        intercut shows THESE words, never a picture of a sentence 10 s back (v5: Major Anderson's portrait under
        the Turkey deal, 13 s after his name)."""
        if not self.starts:
            return set()
        cur = max([x for x in self.starts if x <= t + 0.3] or [self.starts[0]])
        ok = {cur}
        i = self.starts.index(cur)
        if i > 0 and t - cur < 1.5:
            ok.add(self.starts[i - 1])
        return ok

    def wide(self, t: float) -> set:
        """R7: when the sentence's own material is used up — the two sentences before it and the one after (still the
        same stretch of the story), never further."""
        if not self.starts:
            return set()
        cur = max([x for x in self.starts if x <= t + 0.3] or [self.starts[0]])
        i = self.starts.index(cur)
        return set(self.starts[max(0, i - 2):i + 2])

    def take(self, t: float, need: float, min_s: float = 1.0, pictures: bool = True, avoid=(), dry: bool = False,
             wide: bool = False):
        ok = self.wide(t) if wide else self.sentences(t)
        best = None
        for ts, pth, d in self.clips:
            if pth in self.used_c or d < max(min_s, 1.2) or round(ts, 2) not in ok or pth in avoid:
                continue
            if self._comp_shows(pth, "video"):
                continue
            if best is None or abs(t - ts) < best[0]:
                best = (abs(t - ts), pth, d)
        if best is not None:
            if not dry:
                self.used_c.add(best[1])
            return "video", best[1], round(min(best[2], need), 3)
        if not pictures:
            return None
        cand = [(abs(t - ts), p) for ts, p in self.pics if round(ts, 2) in ok
                and not any(_same(p, u) for u in self.used_p) and not self._comp_shows(p, "photo")]
        if cand:
            p = min(cand)[1]
            if not dry:
                self.used_p.append(p)
            return "photo", p, round(min(HOLD - 0.1, need), 3)
        return None


def _rebalance(plan: list, job: Path, log) -> list:
    """A real shot is never slowed down or held to fill its slot (a 4.2 s UN shot stretched to 5.6 s judders: one
    frame in three doubled) and never runs over CAP s: its extra seconds go to the real shot before it (it runs a
    little longer, it has the footage) or the one after it (it comes in a little early), each up to its own length
    and CAP. What nobody can take stays for _cap (intercuts)."""
    try:
        real = {k: float(v) for k, v in json.loads((Path(job) / "footage_seconds.json").read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        return plan
    out = [list(e) for e in plan]

    def spare(j):
        if not (0 <= j < len(out)) or out[j][0] != "video" or out[j][2]:
            return 0.0
        r = real.get(Path(str(out[j][1])).name) or _mdur(str(out[j][1]))
        return max(0.0, min(r, CAP) - float(out[j][3]))

    moved = []
    for i, e in enumerate(out):
        if e[0] != "video" or e[2]:
            continue
        r = real.get(Path(str(e[1])).name) or _mdur(str(e[1]))
        if not r:
            continue
        extra = float(e[3]) - min(r, CAP)
        if extra <= 0.1:
            continue
        for j in (i - 1, i + 1):
            g = min(extra, spare(j))
            if g >= 0.2:
                out[j][3] = round(float(out[j][3]) + g, 3)
                e[3] = round(float(e[3]) - g, 3)
                extra -= g
                moved.append(f"{Path(str(e[1])).name} -> {Path(str(out[j][1])).name} {g:.2f} s")
            if extra <= 0.1:
                break
    if moved:
        log("  pace (XEDIT): no slowed / over-long real shot — seconds moved to the neighbouring shot: " + "; ".join(moved))
    return [tuple(e) for e in out]


def fill_sentences(plan: list, job: Path, log) -> int:
    """R6 SYNC: a sentence that names a new subject gets ITS picture (Cuba v5: "a U-2 was shot down over Cuba" had
    nothing of its own — the map stood in). For each sentence with a concrete subject (needs.json, not an
    "illustrative of" one) that has no unused clip and no verified picture, a real photograph is looked for (Commons /
    image search, the archive's own names, the exact-subject vision look) and kept in xedit/sentence_stills.json."""
    import re
    import sys as _sys
    mv = _sys.modules.get("make_video")
    if mv is None or not hasattr(mv, "claude_vision"):
        return 0
    job = Path(job)
    try:
        needs = [n for n in json.loads((job / "youtube" / "needs.json").read_text(encoding="utf-8")) if isinstance(n, dict)]
    except (OSError, ValueError):
        return 0
    f = job / "xedit" / "sentence_stills.json"
    try:
        have = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = []
    done = {int(r.get("w", -1)) for r in have}
    clock = _sentence_clock(job)
    pool = {round(ts, 2) for ts, _p in _pool(job) if ts >= 0}
    clips = {round(ts, 2) for ts, _p, _d in _clip_pool(job, plan)}
    on = {}
    for e in plan:                               # the sentences a real shot on the timeline already covers
        if e[0] == "video":
            on[Path(_root(str(e[1]))).name] = True
    try:
        rows = json.loads((job / "youtube" / "clips.json").read_text(encoding="utf-8"))
        shot_w = {int(r.get("w", -1)) for r in rows if Path(str(r.get("path") or "")).name in on}
    except (OSError, ValueError):
        shot_w = set()
    from xedit import assets as A
    n_new = 0
    todo = []
    for nd in needs:
        w = int(nd.get("w", -1))
        subj = str(nd.get("subject") or "").strip()
        if w in done or w not in clock or w in shot_w or not subj or subj.lower().startswith("illustrative"):
            continue
        ts = round(float(clock[w]), 2)
        if ts in pool or ts in clips:
            continue
        years = re.findall(r"\b(1[89]\d\d|20\d\d)\b", subj)
        req = {"kind": "photo", "query": subj[:120], "era": years[0] if years else ""}
        person = str(nd.get("person") or "").strip()
        if person and subj.lower().startswith(person.lower()):
            # R7: a sentence about a named person gets HIS verified photo (photofx: named in the caption) — the long
            # "Anatoly Dyatlov, deputy chief engineer, Chernobyl ..., 1986" query found nothing in v7
            req = {"kind": "photo", "name": person, "query": person, "era": years[0] if years else ""}
        todo.append((nd, w, subj, req))

    def one(item):
        _nd, w_, _s, req_ = item
        try:
            return A.resolve(mv, job, req_, "cobra", {}, log=log)
        except Exception as e:                                   # noqa: BLE001
            log(f"  sentence pictures (XEDIT): w{w_} — {type(e).__name__}: {str(e)[:80]}")
            return None
    # R7: the searches run 4 at a time (v7c: 18 sentences one by one = ~7 of the 10.7 min of stage 4's plan)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as ex:
        recs = list(ex.map(one, todo))
    for (nd, w, subj, req), rec in zip(todo, recs):
        if rec and rec.get("src") and not rec.get("ai"):
            have.append({"w": w, "path": rec["src"], "subject": subj, "credit": rec.get("credit", ""),
                         "source": rec.get("source", "")})
            n_new += 1
            log(f"  sentence pictures (XEDIT): w{w} '{nd.get('text', '')[:50]}' -> {Path(rec['src']).name} "
                f"({rec.get('source', '')})")
    if n_new:
        f.write_text(json.dumps(have, indent=1, ensure_ascii=False), encoding="utf-8")
    return n_new


def _move_vf(k: float, d: float, i: int, gentle: bool = False) -> str:
    """A different MOVE over a drawn scene (R6: the same map three times in 12 s): 1.5x in, panning across one band
    of it (the second move the other way, lower) — a new framing of a region, never the first look again. i >= 10:
    a speaker's recording — a still 1.25x framing on the upper third (his face), alternating with the shot as is."""
    slow = f"setpts={k:.4f}*PTS,framerate=fps=30," if k > 1.05 else ""
    if gentle and i < 10:                        # R7: a scene with text is never panned off its words (v7: the
        return slow.rstrip(",") or "null"        # 1.5x pan cut "200 MEGAWATTS" at the frame edge) — motion6 pushes it
    if i >= 10:
        z = 1.25 if i % 2 else 1.0
        return (f"{slow}crop=iw/{z}:ih/{z}:(iw-iw/{z})/2:(ih-ih/{z})*0.3,scale=1920:1080:flags=lanczos,setsar=1"
                if z > 1 else (slow.rstrip(",") or "null"))
    x0, x1, y = ((0.12, 0.62, 0.42), (0.85, 0.35, 0.6))[i % 2]
    return (f"{slow}scale=2880:1620:flags=lanczos,crop=1920:1080:x='(iw-ow)*({x0}+({x1 - x0:.3f})*min(t/{max(0.5, d):.3f}\\,1))'"
            f":y='(ih-oh)*{y}',setsar=1")


def _bite_pieces(dur: float, md: float) -> list:
    """A primary-source clip that plays with its OWN SOUND (JFK's address): the speaker stays on screen — the clip is
    cut into <= CAP s pieces on alternating framings (as shot / 1.25x on the speaker), never another picture over
    his words."""
    n = max(1, math.ceil(dur / (CAP + 0.05)))
    out, a = [], 0.0
    for q in range(n):
        b = dur if q == n - 1 else round(dur * (q + 1) / n, 3)
        if q == 0:
            out.append(["self", 0.0, b, 1.0])
        else:
            out.append(["move", a, b, min(a, max(0.0, md - 0.3)), min(md, max(min(a, md - 0.3) + 0.3, b)), 1.0,
                        10 + q])
        a = b
    for pc in out:
        if pc[0] == "move":
            pc[5] = round(max(1.0, (pc[2] - pc[1]) / max(0.3, pc[4] - pc[3])), 3)
    return out


def _scene_pieces(path: str, dur: float, md: float, lh: float, t: float, ic, designed: bool, run_on: bool = True,
                  text: bool = False) -> list:
    """The pieces of a drawn scene's slot (a map, a Frontier scene, a designed composition held past its render):
    ONE look from its start (a composition whole; a drawn scene up to CAP s, cut earlier on a sentence start that has
    its own picture), then the pictures of the words spoken (intercuts), and where none is left until the next
    sentence that has one, a different MOVE over the scene (1.5x pan over a region) — at most two moves, each <= CAP.
    Never the first look again, never a still past HOLD, never a frozen frame. R7 (run_on=False): no crawl — a move
    is never slower than SLOW_MAX (v7: the PAGES cold open's last second slowed 7.9x, a number card 9.5x), a designed
    composition gets ONE move; what the scene cannot fill is left to the caller (the next picture comes in earlier)."""
    first = min(dur, md + lh) if designed else min(dur, CAP, md + lh)
    if not designed and first < dur - 0.05:
        for s0 in sorted(x for x in ic.starts if t + 0.6 <= x < t + first - 0.2):
            if ic.take(s0 + 0.05, 2.0, min_s=1.0, avoid={path}, dry=True):
                first = round(s0 - t, 3)
                break
    if 0 < dur - first < 0.6:
        first = dur
    pieces = [["self", 0.0, round(first, 3), 1.0]]
    a, moves = first, 0
    while a < dur - 0.05:
        got = ic.take(t + a, min(CAP, dur - a), min_s=0.8, avoid={path})
        if got and float(got[2]) >= 0.6:
            pieces.append(list(got))
            a += float(got[2])
            continue
        nxt = next((x for x in ic.starts if t + a - 0.05 <= x < t + dur - 0.6
                    and ic.take(x + 0.05, 2.0, min_s=0.8, avoid={path}, dry=True)), None)
        prev = pieces[-1]
        if nxt is not None and nxt - (t + a) < 0.6:        # a breath before the next sentence's picture: the piece
            gap = max(0.0, nxt - (t + a)) + 0.06            # before runs on to it (v5e: Khrushchev's photo missed by
            if prev[0] in ("photo", "video"):               # 0.01 s)
                prev[2] = round(float(prev[2]) + gap, 3)
            else:
                prev[2] = round(prev[2] + gap, 3)
                if prev[0] == "move":
                    prev[5] = round(max(1.0, (prev[2] - prev[1]) / max(0.3, prev[4] - prev[3])), 3)
            a += gap
            continue
        g = min((nxt - t - a) if nxt else (dur - a), CAP)
        if dur - (a + g) < 0.6:
            g = dur - a
        if not run_on and moves >= (0 if (designed or text) else 2) and g >= 0.6:
            break                                # R7: the rest goes to the next picture (the caller decides) — a
            #                                      scene with text (a composition, a card) gets NO 1.5x pan: it
            #                                      chopped "200 MEGAWATTS THERMAL" off the frame's edge in v7
        if moves >= 2 or g < 0.6:                # the piece before runs on (a still never past HOLD)
            if prev[0] == "photo" and float(prev[2]) + g <= HOLD + 0.05 or prev[0] in ("video", "move", "self"):
                if prev[0] in ("photo", "video"):
                    prev[2] = round(float(prev[2]) + g, 3)
                elif prev[0] == "move":
                    prev[2] = round(prev[2] + g, 3)
                    prev[5] = round(max(1.0, (prev[2] - prev[1]) / max(0.3, prev[4] - prev[3])), 3)
                else:
                    prev[2] = round(prev[2] + g, 3)
                a += g
                continue
        ca = min(max(0.0, a - lh), max(0.0, md - 1.0))
        cb = min(md, max(ca + 0.3, a + g - lh))
        k = max(1.0, g / max(0.3, cb - ca))
        if not run_on and k > SLOW_MAX:          # R7: never a crawl — the move is as long as SLOW_MAX allows
            g = round(SLOW_MAX * max(0.3, cb - ca), 3)
            k = SLOW_MAX
            if g < 0.6:
                break
        pieces.append(["move", round(a, 3), round(a + g, 3), round(ca, 3), round(cb, 3), round(k, 3), moves])
        moves += 1
        a += g
    return pieces


# R11 (Robin 10-16 on 'Armáda…': the chapter card showed 1 s, footage, then its rest; the map of Kim Il-sung Square was
# cut to 2 s + footage + its end panned 1.5x, so the zoom never landed and the title fell off the top): a DESIGNED
# motion clip — a composition, a chapter / VOX scene, a map, a photo spot, a headline — plays in ONE piece at its own
# speed, never intercut, never panned. A slot longer than the clip hands its rest to the next picture (else real
# footage of those words, else the picture before); a slot shorter than the clip shows its start (a map its end: the
# landing and the place name). DESIGNED_MAX keeps a long scene from holding the screen for ever (the 10-15 11 s map).
DESIGNED = re.compile(r"(xedit_\d\d_|vox_|map_|spot_|headline_|chapter_|doc_|kit_|scene_)")
DESIGNED_MAX = 9.0
DESIGNED_SLOW = 1.25            # a slot up to 25 % longer than its clip: the clip plays that much slower (no hand-off)


def pool_fill(job: Path, plan: list, at: float, need: float, per: float = None) -> list:
    """R11 (Armáda run 3: a 0.8 s shot held 9.5 s behind a 3.2 s composition — "nothing beside it could take it"):
    [("photo", path, False, secs)] — the job's own VERIFIED pictures (real_stills, XEDIT real photos, sentence
    stills: stills._pool) the timeline does not show yet, nearest in story time to `at`, each <= HOLD s (the photo
    renderer moves every still: a push, never a frozen frame), until `need` is covered. [] when none is left."""
    per = float(per or HOLD)
    on = [str(e[1]) for e in plan]
    out, got = [], 0.0
    try:
        cand = sorted(_pool(Path(job)), key=lambda tp: (tp[0] < 0, abs(float(tp[0]) - at)))
    except Exception:                                            # noqa: BLE001
        return []
    if _era_every():                     # f3_holds: the era gate's NO holds here too (q7mb: the audit's RUN-ON repair
        try:                             # brought back a modern kissing couple the gate had taken out; q7c the modern
            adm = era_admit([p_ for _ts, p_ in cand if p_ not in on], Path(job))   # Concorde, a modern office block)
        except Exception:                                        # noqa: BLE001 - by its exact path then
            adm = {p_ for _ts, p_ in cand if p_ not in _ERA_BANNED}
        cand = [(ts_, p_) for ts_, p_ in cand if p_ in adm]
    for _ts, p_ in cand:
        if got >= need - 0.3:
            break
        if p_ in on or any(x[1] == p_ for x in out) or padded(p_):
            continue
        stem_ = Path(p_).stem.replace("_view", "")
        if any(Path(x[1]).parent == Path(p_).parent and Path(x[1]).stem.replace("_view", "") == stem_ for x in out):
            continue                                 # cand_00 and its own _view crop are one picture
        try:
            if any(_same(p_, q) for q in on if str(q).lower().endswith((".jpg", ".jpeg", ".png", ".webp"))) or \
                    any(_same(p_, x[1]) for x in out):
                continue
        except Exception:                            # noqa: BLE001 - by name then
            pass
        if not relevant_pick(p_):
            continue
        d = round(min(per, need - got), 3)
        if d < 0.8:
            break
        out.append(("photo", p_, False, d))
        got += d
    return out


def designed_clip(path) -> bool:
    p = Path(str(path))
    if p.parent.name == "soundbites" or not DESIGNED.match(p.name):
        return False
    return p.parent.name != "cap" or "_whole" in p.stem          # a piece _play_whole cut stays whole on a 2nd pass


def _play_whole(plan: list, i: int, out: list, holds: dict, ic, job: Path, log, t: float, dur: float, md: float,
                lh: float) -> int:
    """One designed clip of _cap's plan -> out (see DESIGNED). Returns 1 when it changed the slot, else 0."""
    from xedit import footfix as FF
    kind, path, leak = plan[i][0], str(plan[i][1]), plan[i][2]
    own = md + lh                                    # a lead hold shows the first frame before the clip runs
    # a composition (xedit_NN_: the director sized it to its words; a replica sequence — the 14 s DOSSIER cold open —
    # runs its designed length) is never cut by DESIGNED_MAX; maps / chapter scenes / spots are
    cap_ = max(DESIGNED_MAX, own) if re.match(r"xedit_\d\d_", Path(path).name) else DESIGNED_MAX
    show, k = min(dur, own, cap_), 1.0
    if dur > show + 0.05 and show >= own - 0.05 and dur <= own * DESIGNED_SLOW + 0.05 and dur <= cap_:
        show, k = dur, dur / max(0.3, own)
    rest, extra, where = round(dur - show, 3), [], ""
    if rest > 0.05:
        nxt = plan[i + 1] if i + 1 < len(plan) else None
        if nxt is not None and not nxt[2] and not designed_clip(nxt[1]) and Path(str(nxt[1])).parent.name != "soundbites":
            give = rest
            if _on("HOLD_SPLIT"):                    # f3_holds: only what the next picture can show without a hold of
                nd_ = float(nxt[3])                  # its own (q7c: "g089_ai_24.jpg comes in 27.0 s earlier" = 27.8 s)
                room_ = (HOLD + 0.5 - nd_ if nxt[0] == "photo" else
                         min(_mdur(str(nxt[1])) or 0.0, CAP) - nd_ if nxt[0] == "video" else CAP - nd_)
                if room_ < rest - 0.05:
                    give = round(max(0.0, room_), 3) if room_ >= 0.3 else 0.0
            if give > 0.0:
                plan[i + 1] = (nxt[0], nxt[1], nxt[2], round(float(nxt[3]) + give, 3))
                where, rest = f"{Path(str(nxt[1])).name} comes in {give:.1f} s earlier", round(rest - give, 3)
        if rest > 0.05:
            a = show
            while rest > 0.5:
                got = ic.take(t + a, min(CAP, rest), min_s=0.8, avoid={path})
                if not got or float(got[2]) < 0.5:
                    break
                extra.append(list(got))
                a += float(got[2])
                rest = round(rest - float(got[2]), 3)
            if extra:
                where = (where + "; " if where else "") + f"{len(extra)} shot(s) of those words after it"
            if rest > 0.05 and out and out[-1][0] in ("video", "photo") and not designed_clip(out[-1][1]):
                o = out[-1]                          # only what that picture can show (Armáda run 2: a shot ran
                room = (max(0.0, min(CAP, _mdur(str(o[1])) or 0.0) - float(o[3])) if o[0] == "video"   # 11.7 s on)
                        else max(0.0, HOLD + 0.5 - float(o[3])))
                give = round(min(rest, room), 3)
                if give >= 0.3:
                    out[-1] = (o[0], o[1], o[2], round(float(o[3]) + give, 3))
                    where += ("; " if where else "") + f"{Path(str(o[1])).name} before it runs {give:.1f} s longer"
                    rest = round(rest - give, 3)
            while rest > 0.5 and show + rest > min(own, cap_) * 1.4 + 0.05:
                got = ic.take(t + show + sum(float(x[2]) for x in extra), min(CAP, rest), min_s=0.8, avoid={path},
                              wide=True)             # the story's other real shots (wide), before any still
                if not got or float(got[2]) < 0.5:
                    break
                extra.append(list(got))
                rest = round(rest - float(got[2]), 3)
            if rest > 0.05 and show + rest > min(own, cap_) * 1.4 + 0.05:
                try:                                 # the film's other unused pictures before any run-on
                    seen_ = list(out) + [tuple(x) for x in plan[i:]] + [("x", x[1], False, 0) for x in extra]
                    spare = _spare_pictures(job, seen_, t + show, rest) or \
                        [(f_[0], f_[1], f_[2], f_[3]) for f_ in pool_fill(job, seen_, t + show, rest)]
                except Exception:                    # noqa: BLE001
                    spare = []
                for f_ in spare:
                    extra.append([f_[0], f_[1], float(f_[3])])
                    rest = round(rest - float(f_[3]), 3)
                if spare:
                    where += ("; " if where else "") + f"{len(spare)} unused picture(s) of the film after it"
                    rest = max(0.0, rest)
            if rest > 0.05 and show + rest <= min(own, cap_) * 1.4 + 0.05:
                pass                                 # a little slower is fine (below)
            elif rest > 0.05 and out and out[-1][0] in ("video", "photo") and not designed_clip(out[-1][1]):
                o = out[-1]                          # the last resort: the picture before runs on — the hold cap cuts
                out[-1] = (o[0], o[1], o[2], round(float(o[3]) + rest, 3))   # it up with spare pictures later
                where += ("; " if where else "") + f"{Path(str(o[1])).name} before it runs {rest:.1f} s longer"
                rest = 0.0
            if rest > 0.05:                          # nothing can take it: the clip plays slower (never frozen)
                show, k = show + rest, (show + rest) / max(0.3, min(own, cap_))
                rest = 0.0
    sa = 0.0
    if Path(path).name.startswith("map_") and md > show + 0.05 and not lh:
        sa = round(md - show, 3)                     # a map keeps its landing + place name
    if sa <= 0.01 and k <= 1.05:
        if lh:
            holds[str(len(out))] = lh
        out.append((kind, path, leak, round(show, 3)))
    else:
        src_len = show / k
        dest = job / "xedit" / "cap" / f"{Path(path).stem}_{int(sa * 1000):06d}_{int((sa + src_len) * 1000):06d}_whole" \
                                       f"{f'_x{k:.2f}' if k > 1.05 else ''}.mp4"
        slow_vf = f"setpts={k:.4f}*PTS,framerate=fps=30" if k > 1.05 else ""
        if dest.exists() or _cut(path, sa, sa + src_len, dest, vf_extra=slow_vf):
            out.append((kind, str(dest), leak, round(show, 3)))
        else:
            out.append((kind, path, leak, round(show, 3)))
    for g in extra:
        if g[0] == "video":
            FF.register_footage(job, g[1], _mdur(g[1]) or float(g[2]))
        out.append((g[0], g[1], False, round(float(g[2]), 3)))
    if abs(show - dur) < 0.05 and sa <= 0.01 and k <= 1.05:
        return 0
    log(f"  pace (XEDIT): {Path(path).name} plays whole {show:.1f} s"
        + (f" from {sa:.1f} s" if sa > 0.01 else "") + (f" at 1/{k:.2f} speed" if k > 1.05 else "")
        + (f" — {where}" if where else ""))
    return 1


def _cap(plan: list, job: Path, log, lead_holds: dict) -> tuple:
    """_cap_run with its cuts made side by side (S4P-6, FRONTIER_CAP_POOL, default 4): the loop decides exactly as
    before and hands each new piece to a pool of ffmpeg cuts (same command, same bytes); its log lines wait until every
    cut is checked. All made -> the loop's result as it is. One failed -> the cap runs once more, one cut at a time
    (the made pieces are on disk by then, footage_seconds.json is back as the first run found it): the old loop's own
    decisions, its fallback included."""
    n = cap_pool_size()
    if n <= 1 or _CUTPOOL[0] is not None:
        return _cap_run(plan, job, log, lead_holds)
    from concurrent.futures import ThreadPoolExecutor
    lines = []
    fs = Path(job) / "footage_seconds.json"         # the loop registers a piece as soon as it is queued: a cut that
    try:                                             # fails would leave its seconds there (the rerun registers afresh)
        fs0 = fs.read_bytes() if fs.exists() else None
    except OSError:
        fs0 = False
    ex = ThreadPoolExecutor(max_workers=n, thread_name_prefix="xcap")
    _CUTPOOL[0] = ex
    try:
        res = _cap_run(plan, job, lines.append, lead_holds)
    except BaseException:
        for ln in lines:                             # what the loop said before it broke, as it would have
            log(ln)
        raise
    finally:
        _CUTPOOL[0] = None
        ex.shutdown(wait=True)
        with _PENDING_LOCK:
            futs = dict(_PENDING)
            _PENDING.clear()
    bad = []
    for k, f in futs.items():
        try:
            if not f.result():
                bad.append(k)
        except Exception:                                        # noqa: BLE001
            bad.append(k)
    if not bad:
        for ln in lines:
            log(ln)
        return res
    for k in bad:                                # never made: the second run cuts it again (a half-written file
        _ORIGIN.pop(k, None)                     # would pass for a piece)
        try:
            Path(k).unlink()
        except OSError:
            pass
    if fs0 is not False:                         # footage_seconds.json as the serial loop found it
        try:
            if fs0 is None:
                if fs.exists():
                    fs.unlink()
            else:
                fs.write_bytes(fs0)
        except OSError:
            pass
    log(f"  pace (XEDIT): {len(bad)} of {len(futs)} cut(s) failed side by side ({Path(bad[0]).name}) — the cap runs "
        f"again one cut at a time")
    return _cap_run(plan, job, log, lead_holds)


def _cap_run(plan: list, job: Path, log, lead_holds: dict) -> tuple:
    """No single visual longer than CAP s, maps and Frontier's own scenes included (Robin 10-15: the Cuba map held
    11 s; a 4.2 s UN shot stretched to 5.6 s). Slot time runs on as the scene's own time: the scene shows up to
    CAP s, an intercut (an unused real shot of the words spoken then, else an unused verified picture of them) takes
    1.5-3 s, the scene comes back where its own clock is; a real shot is never slowed down (a 25 fps-like judder)
    and a scene never held past its last frame while there is something to cut to. With nothing to cut to, the
    scene's next piece comes back punched in (a new framing). Every piece is a real file, so the slot keeps its
    exact length. (plan, lead_holds, {old index: new index})."""
    job = Path(job)
    ddir = job / "xedit" / "cap"
    ddir.mkdir(parents=True, exist_ok=True)
    try:
        real = {k: float(v) for k, v in json.loads((job / "footage_seconds.json").read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        real = {}
    ic = _Intercuts(job, plan)
    out, holds, imap, t, n = [], {}, {}, 0.0, 0
    from xedit import footfix as FF
    plan = [tuple(x) for x in plan]             # own copy: a spent shot may hand its seconds to the next scene
    for i, e in enumerate(plan):
        kind, path, leak, dur = e[0], str(e[1]), e[2], float(e[3])
        imap[i] = len(out)
        lh = float((lead_holds or {}).get(str(i)) or 0.0)
        md = (real.get(Path(path).name) or _mdur(path)) if kind == "video" else _mdur(path)
        md = md or dur
        if kind == "motion" and not leak and designed_clip(path):
            n += _play_whole(plan, i, out, holds, ic, job, log, t, dur, md, lh)
            t += dur
            continue
        long_ = dur > CAP + 0.05
        slow = kind == "video" and dur > md + 0.25
        held = kind == "motion" and dur > md + 1.0
        import re as _re
        if kind == "motion" and _re.match(r"xedit_\d\d_", Path(path).name) and not held:
            long_ = False                # a designed composition (the PAGES cold open, a word-locked beat) plays whole
        if kind == "video" and not long_ and any(t + 0.8 <= x <= t + dur - 0.6 and
                                                 ic.take(x + 0.05, 2.0, min_s=1.0, avoid={path}, dry=True)
                                                 for x in ic.starts):
            long_ = True                 # R6 SYNC: a shot running over the start of a sentence that has its own
                                         # picture is cut ON that sentence (v5: ships over "a U-2 was shot down")
        if kind not in ("motion", "video") or not path or not (long_ or slow or held) or leak:
            if lh:
                holds[str(len(out))] = lh
            out.append(tuple(e))
            t += dur
            continue
        pieces, a, spent = [], 0.0, False      # ("self", a, b, punch) / (kind, path, seconds)
        punch = 1.0
        scene = kind == "motion"
        if scene and Path(path).parent.name == "soundbites":     # a recording with its own sound: the speaker
            keep = min(dur, max(md + 0.15, 0.5))                     # R8: the speaker is on screen while he speaks —
            nxt = plan[i + 1] if i + 1 < len(plan) else None         # the rest (v7: 3 s of a frozen announcer after
            if dur - keep > 0.3 and nxt is not None and not nxt[2]:  # her 6.7 s) goes to the next picture
                plan[i + 1] = (nxt[0], nxt[1], nxt[2], round(float(nxt[3]) + dur - keep, 3))
                log(f"  pace (XEDIT): {Path(path).name} keeps its own {keep:.1f} s — {Path(str(nxt[1])).name} "
                    f"comes in {dur - keep:.1f} s earlier")
                dur = round(keep, 3)
            pieces = _bite_pieces(dur, md)                           # stays, on new framings every <= CAP s
            a = dur
        elif scene:                             # R6: a drawn scene shows ONE look, then the words' own pictures, and at
            designed = bool(_re.match(r"xedit_\d\d_", Path(path).name))     # most two different MOVES over it
            text = Path(path).name.startswith(("doc_", "kit_", "chapter_", "scene_"))
            pieces = _scene_pieces(path, dur, md, lh, t, ic, designed, run_on=False, text=text)
            covered = sum((float(pc[2]) if pc[0] in ("photo", "video") else float(pc[2]) - float(pc[1]))
                          for pc in pieces)
            nxt = plan[i + 1] if i + 1 < len(plan) else None
            if dur - covered > 0.05:
                # R7: what the scene cannot show without a crawl goes to the NEXT picture (it comes in earlier) when
                # that one is not word-locked (a composition, a speaker's clip) and can take it without a hold or a
                # slow-down of its own (a shot: its footage up to CAP; a photo: HOLD; a map: CAP); else the old
                # run-on (moves, holds — on a scene with text without the 1.5x pan)
                room = 0.0
                if nxt is not None and not nxt[2] and Path(str(nxt[1])).parent.name != "soundbites" and \
                        not _re.match(r"xedit_\d\d_", Path(str(nxt[1])).name):
                    nd_ = float(nxt[3])
                    if nxt[0] == "video":
                        room = min(real.get(Path(str(nxt[1])).name) or _mdur(str(nxt[1])) or 0.0, CAP) - nd_
                    elif nxt[0] == "photo":
                        room = HOLD - nd_
                    elif nxt[0] == "motion" and not Path(str(nxt[1])).name.startswith(("doc_", "kit_", "chapter_",
                                                                                        "scene_")):
                        room = CAP - nd_
                if room >= dur - covered - 0.05:
                    plan[i + 1] = (nxt[0], nxt[1], nxt[2], round(float(nxt[3]) + dur - covered, 3))
                    log(f"  pace (XEDIT): {Path(path).name} keeps {covered:.1f} of {dur:.1f} s (no crawl) — "
                        f"{Path(str(nxt[1])).name} comes in {dur - covered:.1f} s earlier")
                    dur = round(covered, 3)
                else:
                    pieces = _scene_pieces(path, dur, md, lh, t, ic, designed, run_on=True, text=text)
            a = dur
        cut_away = False
        while not scene and a < dur - 0.05:
            left = md + lh - a                  # the scene's own seconds still to show (a lead hold counts as shown)
            if left >= 0.6 and cut_away:
                # R6: a real shot never comes BACK after a cut-away (v6: Khrushchev's desk, his photo, the desk again)
                # — more of the words' pictures, else the drawn scene after it takes the seconds, else the picture
                # on screen runs on (a still up to 4 s, a clip up to its own footage), the shot only as a last resort
                got = ic.take(t + a, min(CAP, dur - a), min_s=0.8, avoid={path})
                if got and float(got[2]) >= 0.6:
                    pieces.append(list(got))
                    a += float(got[2])
                    continue
                nxt = plan[i + 1] if i + 1 < len(plan) else None
                if nxt is not None and nxt[0] == "motion" and not nxt[2] and \
                        not _re.match(r"xedit_\d\d_", Path(str(nxt[1])).name):
                    plan[i + 1] = (nxt[0], nxt[1], nxt[2], round(float(nxt[3]) + dur - a, 3))
                    dur = round(a, 3)
                    break
                prev = pieces[-1]
                room = (4.0 - float(prev[2])) if prev[0] == "photo" else \
                    ((min(CAP + 0.5, _mdur(str(prev[1]))) - float(prev[2])) if prev[0] == "video" else 0.0)
                if room >= dur - a - 0.05:
                    prev[2] = round(float(prev[2]) + dur - a, 3)
                    a = dur
                    break
                cut_away = False
            if left >= 0.6:
                b = min(dur, a + (CAP if not _re.match(r"xedit_\d\d_", Path(path).name) else md + lh), a + left)
                if 0 < dur - b < 0.6 and dur - a <= CAP + 0.6:
                    b = dur
                # cut ON a sentence that has its own picture (Anderson named -> his portrait; R6: a shot running
                # over the start of a new subject's sentence), never 4 s after the scene began; room >= 1 s after it
                for s0 in sorted(x for x in ic.starts if t + a + 0.6 <= x < min(t + b - 0.2, t + dur - 1.0)):
                    if ic.take(s0 + 0.05, 2.0, min_s=1.0, avoid={path}, dry=True):
                        b = round(s0 - t, 3)
                        break
                pieces.append(["self", a, b, punch])
                a = b
                if a >= dur - 0.05:
                    break
                need = min(3.0, max(1.5, dur - a)) if md + lh - a >= 0.6 else min(CAP, dur - a)
                need = min(need, dur - a)       # an intercut never runs past the slot (the voice keeps its clock)
                got = ic.take(t + a, need, min_s=1.0, avoid={path})
                run = sum(float(p_[2]) - float(p_[1]) for p_ in pieces[-3:] if p_[0] == "self")
                if not got and run >= 4.9:               # R7: one source runs at most ~5 s — widen the search first
                    got = ic.take(t + a, need, min_s=1.0, avoid={path}, wide=True)
                if got:
                    pieces.append(list(got))
                    a += float(got[2])
                    punch = 1.0
                    cut_away = True
                else:
                    if run >= 4.9:                       # nothing near: the drawn scene after it comes in earlier
                        nxt = plan[i + 1] if i + 1 < len(plan) else None
                        if nxt is not None and nxt[0] == "motion" and not nxt[2] and \
                                not _re.match(r"xedit_\d\d_", Path(str(nxt[1])).name):
                            plan[i + 1] = (nxt[0], nxt[1], nxt[2], round(float(nxt[3]) + dur - a, 3))
                            dur = round(a, 3)
                            break
                    punch = 1.18 if punch == 1.0 else 1.0       # cut back in on a new framing
                continue
            got = ic.take(t + a, min(CAP, dur - a), min_s=0.8, avoid={path})
            if got and float(got[2]) >= 0.6:
                pieces.append(list(got))
                a += float(got[2])
                continue
            spent = True
            nxt = plan[i + 1] if i + 1 < len(plan) else None
            if kind == "video" and pieces and nxt is not None and nxt[0] == "motion" and not nxt[2] \
                    and not _re.match(r"xedit_\d\d_", Path(str(nxt[1])).name) and dur - a >= 0.3:
                # a real shot with nothing left to show hands its seconds to the drawn scene after it (v5c: a 5.6 s
                # ships shot held to 7.5 s while the map of Cuba waited) — the map comes in earlier, is cut up there
                plan[i + 1] = (nxt[0], nxt[1], nxt[2], round(float(nxt[3]) + dur - a, 3))
                dur = round(a, 3)
                spent = False
                break
            if pieces and kind == "video" and pieces[-1][0] == "photo" and \
                    float(pieces[-1][2]) + dur - a > HOLD + 0.5 and nxt is not None and not nxt[2] and \
                    Path(str(nxt[1])).parent.name != "soundbites" and \
                    not _re.match(r"xedit_\d\d_", Path(str(nxt[1])).name):
                # R7 (v7c: one photo held 12.6 s at 0:55): the next picture comes in earlier when it has the room
                nd_ = float(nxt[3])
                room = (min(real.get(Path(str(nxt[1])).name) or _mdur(str(nxt[1])) or 0.0, CAP) - nd_
                        if nxt[0] == "video" else HOLD - nd_ if nxt[0] == "photo" else
                        (CAP - nd_ if nxt[0] == "motion" and not Path(str(nxt[1])).name.startswith(
                            ("doc_", "kit_", "chapter_", "scene_")) else 0.0))
                if room >= dur - a - 0.05:
                    plan[i + 1] = (nxt[0], nxt[1], nxt[2], round(nd_ + dur - a, 3))
                    dur = round(a, 3)
                    spent = False
                    break
            if pieces:                                       # nothing left to cut to: the last piece runs on
                last = pieces[-1]
                if last[0] == "self":
                    last[2] = dur
                elif kind == "motion" and (last[0] != "photo" or float(last[2]) + dur - a > HOLD):
                    # a still never runs past HOLD (v5d: Khrushchev's photo 3.8 s): the drawn scene comes back for
                    # its last moment, played slower, on a new framing
                    pieces.append(["self", a, dur, 1.18])
                else:
                    last[2] = round(float(last[2]) + dur - a, 3)
            else:
                pieces.append(["self", 0.0, dur, 1.0])
            break
        # a scene piece longer than what it has to show (nothing left to cut to): a drawn scene plays its rest
        # slower (blended to 30 fps — a slow map move, never a frozen frame), and a piece over CAP becomes moves of
        # <= CAP s, each cut in on a new framing (the region punched in, then back out)
        if kind == "motion" and not scene:
            grown = []
            for pc in pieces:
                if pc[0] != "self" or (lh and pc[1] <= 0.01):     # a lead-held opening keeps its timing
                    grown.append(pc)
                    continue
                a0, b0 = pc[1], pc[2]
                ca, cb = max(0.0, a0 - lh), min(md, b0 - lh)
                if cb - ca < 0.3:
                    ca, cb = max(0.0, md - 1.0), md
                k = max(1.0, (b0 - a0) / max(0.3, cb - ca))
                parts = max(1, math.ceil((b0 - a0) / (CAP + 0.05))) if k > 1.05 or (b0 - a0) > CAP + 0.05 else 1
                for q in range(parts):
                    sa = ca + (cb - ca) * q / parts
                    sb = ca + (cb - ca) * (q + 1) / parts
                    ta = a0 + (b0 - a0) * q / parts
                    tb = a0 + (b0 - a0) * (q + 1) / parts
                    pz = pc[3] if q == 0 else (1.0 if grown[-1][3] > 1.0 else 1.18)
                    grown.append(["self", ta, tb, pz, (sa, sb, k)])
            pieces = grown
        if len(pieces) == 1 and pieces[0][0] == "self" and pieces[0][3] == 1.0 and len(pieces[0]) < 5:
            if lh:
                holds[str(len(out))] = lh
            out.append((e[0], e[1], e[2], round(dur, 3)))        # (shorter when it handed seconds on)
            t += dur
            continue
        merged = []                             # never a flash under 0.5 s (v6b: a 0.1 s sliver of a shot)
        for pc in pieces:
            ln = float(pc[2]) if pc[0] in ("photo", "video") else float(pc[2]) - float(pc[1])
            if merged and ln < 0.5:
                pv = merged[-1]
                if pv[0] in ("photo", "video"):
                    pv[2] = round(float(pv[2]) + ln, 3)
                else:
                    pv[2] = round(float(pv[2]) + ln, 3)
                    if pv[0] == "move":
                        pv[5] = round(max(1.0, (pv[2] - pv[1]) / max(0.3, pv[4] - pv[3])), 3)
                continue
            merged.append(pc)
        pieces = merged
        first = True
        for pc in pieces:
            if pc[0] == "move":
                _s, a0, b0, sa, sb, k, mv_i = pc
                gentle = bool(_re.match(r"xedit_\d\d_", Path(path).name)) or \
                    Path(path).name.startswith(("doc_", "kit_", "chapter_", "scene_"))
                dest = ddir / f"{Path(path).stem}_{int(sa * 1000):06d}_{int(sb * 1000):06d}_mv{mv_i}" \
                              f"{f'_x{k:.2f}' if k > 1.05 else ''}{'_g' if gentle else ''}.mp4"
                if dest.exists() or _cut(path, sa, sb, dest, vf_extra=_move_vf(k, b0 - a0, mv_i, gentle=gentle)):
                    _ORIGIN[str(dest)] = path
                    out.append((kind, str(dest), False, round(b0 - a0, 3)))
                    first = False
                elif out:
                    o = out[-1]
                    out[-1] = (o[0], o[1], o[2], round(float(o[3]) + b0 - a0, 3))
                continue
            if pc[0] != "self":
                if pc[0] == "video":
                    FF.register_footage(job, pc[1], _mdur(pc[1]) or float(pc[2]))
                out.append((pc[0], pc[1], False, round(float(pc[2]), 3)))
                continue
            _s, a0, b0, pz = pc[:4]
            sa = max(0.0, a0 - lh)                           # the file's own second at slot time a0
            sb = min(md, b0 - lh)
            k = 1.0
            if len(pc) > 4:
                sa, sb, k = pc[4]
            if first and a0 <= 0.01 and pz == 1.0 and k <= 1.05:
                if lh:
                    holds[str(len(out))] = lh
                out.append((kind, path, leak, round(b0 - a0, 3)))
                first = False
                continue
            first = False
            if sb - sa < 0.1:                                # the scene is spent: its last moment held
                sa, sb = max(0.0, md - 0.5), md
            dest = ddir / (f"{Path(path).stem}_{int(sa * 1000):06d}_{int(sb * 1000):06d}{'_p' if pz > 1 else ''}"
                           f"{f'_x{k:.2f}' if k > 1.05 else ''}.mp4")
            slow_vf = f"setpts={k:.4f}*PTS,framerate=fps=30" if k > 1.05 else ""
            if dest.exists() or _cut(path, sa, sb, dest, punch=pz, vf_extra=slow_vf):
                _ORIGIN[str(dest)] = path
                if kind == "video":
                    FF.register_footage(job, dest, sb - sa)
                out.append((kind, str(dest), False, round(b0 - a0, 3)))
            else:                                            # could not cut: the time joins the piece before
                o = out[-1]
                out[-1] = (o[0], o[1], o[2], round(float(o[3]) + b0 - a0, 3))
        n += 1
        t += dur
        log(f"  pace (XEDIT): {Path(path).name} {dur:.1f} s -> " +
            " | ".join(f"{Path(str(x[1])).name[:18]} {float(x[3]):.1f}" for x in out[imap[i]:]) +
            (" (scene spent, held)" if spent else ""))
    if n:
        log(f"  pace (XEDIT): {n} visual(s) over {CAP:g} s / slowed / held cut up — after {CAP:g} s an intercut of the "
            f"words spoken then, the scene back on its own clock")
    return out, holds, imap


_ORB = {}


def _orb(path: str):
    if path not in _ORB:
        try:
            import cv2
            im = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
            if im is None:
                _ORB[path] = None
            else:
                h, w = im.shape
                s = 640.0 / max(h, w)
                if s < 1:
                    im = cv2.resize(im, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
                _ff().count("orb")
                kp, des = cv2.ORB_create(nfeatures=700).detectAndCompute(im, None)
                _ORB[path] = (kp, des) if des is not None and len(kp) >= 40 else None
        except Exception:                                        # noqa: BLE001
            _ORB[path] = None
    return _ORB[path]


_SP: dict = {}                  # S4P-4: (a, b) -> same_pic(a, b) in this process


def same_pic(a: str, b: str) -> bool:
    """One picture shown twice — a copy, a crop, a newsreel frame of the same photograph: the perceptual hash, then
    ORB features that agree on one homography (>= 25 inliers, >= 30 % of the good matches; a different photo of the
    same people or place does not fit one plane). S4P-4 (FRONTIER_DEDUPE_FAST): the answer for an ordered pair is
    remembered for the process — its two inputs (_PH, _ORB) are remembered per path already and the match + seeded
    RANSAC give the same answer every time, so the second repeat pass, every new _Intercuts and the other-moment search
    stop comparing the same pairs again (Concorde: pass 2 alone 157 s)."""
    fast = _on("DEDUPE_FAST")
    if fast:
        try:
            v = _SP.get((a, b))
        except TypeError:                                        # an unhashable path: compared as before
            v, fast = None, False
        if v is not None:
            _ff().count("same_pic_memo")
            return v
    v, ok = _same_pic(a, b)
    if fast and ok:
        _SP[(a, b)] = v
    return v


_HIT_POOL = [None]              # S4P-4: the threads that compare picture pairs side by side (made once a process)


def _first_same(pairs: list):
    """S4P-4: the first (q, s, ...) of `pairs`, IN ORDER, that same_pic finds one picture, else None — what the old
    `for q ...: for s ...: if same_pic(q, s): return` loops find. The pairs are compared side by side in chunks of 128
    (OpenCV's matcher runs outside the GIL: ~2x on the Concorde frames), their answers remembered (_SP), then read in
    order: the first match is the serial loop's first match; at most a chunk's worth is compared past it."""
    if not pairs:
        return None
    for i in range(0, len(pairs), 128):
        chunk = pairs[i:i + 128]
        todo = [x for x in chunk if (x[0], x[1]) not in _SP]
        if len(todo) > 8:
            if _HIT_POOL[0] is None:
                from concurrent.futures import ThreadPoolExecutor
                _HIT_POOL[0] = ThreadPoolExecutor(max_workers=_workers(), thread_name_prefix="xsame")
            try:
                list(_HIT_POOL[0].map(lambda x: same_pic(x[0], x[1]), todo))
            except Exception:                                    # noqa: BLE001 - compared in the loop below then
                pass
        for x in chunk:
            if same_pic(x[0], x[1]):
                return x
    return None


def _same_pic(a: str, b: str) -> tuple:
    """(same_pic's answer, False when the comparison itself raised — such an answer is never remembered). S4P-8: the
    good matches come from _good_gemm (one matrix product, the same matches) where it is on, else from the matcher."""
    _ff().count("same_pic")
    if _same(a, b):
        return True, True
    A, B = _orb(a), _orb(b)
    if not A or not B:
        return False, True
    try:
        import cv2
        ng, src, dst = (_good_gemm(a, A, b, B) if samepic_gemm_on() else None) or _good_bf(A, B)
        if ng < 25:
            return False, True
        Hm, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
        if Hm is None:
            return False, True
        inl = int(mask.sum())
        return inl >= 25 and inl >= 0.3 * ng, True
    except Exception:                                            # noqa: BLE001
        return False, False


def _good_bf(A, B) -> tuple:
    """(good matches, their points in A, in B) — OpenCV's brute-force 2-NN + Lowe's ratio test, as same_pic always
    did (the points are None under 25 good matches: same_pic stops there)."""
    import cv2
    import numpy as np
    m = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(A[1], B[1], k=2)
    good = [x[0] for x in m if len(x) == 2 and x[0].distance < 0.75 * x[1].distance]
    if len(good) < 25:
        return len(good), None, None
    src = np.float32([A[0][g.queryIdx].pt for g in good]).reshape(-1, 1, 2)
    dst = np.float32([B[0][g.trainIdx].pt for g in good]).reshape(-1, 1, 2)
    return len(good), src, dst


# S4P-8 (FRONTIER_SAMEPIC_GEMM; Concorde fix1: 330,784 same_pic pairs, each ~2.7 ms of CPU in OpenCV's Hamming
# matcher on the M4 — dedupe1 + dedupe2 = 167 s): the 2-NN of every ORB descriptor of A among B's as ONE float32 matrix
# product, which numpy hands to the BLAS (Apple's Accelerate runs it on the matrix unit; M4, real frames, the dedupe's
# pattern: 0.38 -> 0.17 ms a pair, 4.5x less CPU).
# Exact, not an approximation: with the bits as 0/1 and one extra column, Q(A) @ T(B).T = (popcount(b) - 2 a.b) *
# 2048 + b's row = (Hamming(a, b) - popcount(a)) * 2048 + b's row, and every partial sum of it is a whole number under
# 2^21 — float32 holds it exactly in any summation order. Each row's smallest key is its nearest neighbour's distance
# and row, the smallest after it the second distance: the same d1, d2 the matcher returns. A good match needs d1 <
# 0.75 d2, so its nearest neighbour is the only one at d1 — the same train row; the points go to findHomography in the
# same order (query rows ascending), as the same float32 values. auto (default) = on where numpy's BLAS is Accelerate
# (elsewhere the matcher may well be faster); 1 = on with any BLAS; 0 = OpenCV's matcher as before 10-23. The first
# GEMM_CHECKS matches of a process are made both ways and must agree on every row's d1 and d2, every good match's
# row and both point lists (the matcher's answer is the one used meanwhile); one difference turns it off.
_GB = 2048.0
GEMM_CHECKS = 24
_GEMM = {"checked": 0, "ok": True, "why": "", "blas": None}
_GEMM_LOCK = threading.Lock()
_QMAT: dict = {}                # path -> (descriptors, Q, popcounts) of the last queries (a query meets many pictures)
_PTS: dict = {}                 # path -> (keypoints, float32 [n, 2] = each kp.pt)


def samepic_gemm_on() -> bool:
    v = os.environ.get("FRONTIER_SAMEPIC_GEMM", "auto").strip().lower()
    if v in ("0", "off", "no", "false") or not _GEMM["ok"]:
        return False
    if v in ("1", "on", "yes", "true"):
        return True
    if _GEMM["blas"] is None:
        try:
            import numpy as np
            cfg = np.show_config(mode="dicts") or {}     # numpy >= 1.26; older numpy: the matcher
            _GEMM["blas"] = str(((cfg.get("Build Dependencies") or {}).get("blas") or {}).get("name") or "").lower()
        except Exception:                                        # noqa: BLE001
            _GEMM["blas"] = ""
    return "accelerate" in _GEMM["blas"]


def _gemm_q(path, des):
    """Q(A) = [bits, 1] (float32) and A's popcounts, remembered for the last 16 queries (by their descriptors)."""
    import numpy as np
    v = _QMAT.get(path)
    if v is not None and v[0] is des:
        return v[1], v[2]
    bits = np.unpackbits(des, axis=1)
    q = np.empty((bits.shape[0], bits.shape[1] + 1), np.float32)
    q[:, :-1] = bits
    q[:, -1] = 1.0
    pc = bits.sum(axis=1, dtype=np.int64).astype(np.float64)
    with _GEMM_LOCK:
        while len(_QMAT) >= 16:
            _QMAT.pop(next(iter(_QMAT)), None)
        _QMAT[path] = (des, q, pc)
    return q, pc


def _gemm_pts(path, kp):
    """The keypoints' positions as float32 [n, 2] — np.float32(kp.pt) of each, what the matcher path builds."""
    import numpy as np
    v = _PTS.get(path)
    if v is not None and v[0] is kp:
        return v[1]
    pts = np.float32([k.pt for k in kp]).reshape(-1, 2)
    _PTS[path] = (kp, pts)
    return pts


def _knn2_gemm(a, A, B):
    """(d1, d2, nearest row) of every descriptor of A among B's, exactly as knnMatch(k=2) finds them; None when B's
    size is outside the key's room (the matcher then)."""
    import numpy as np
    da, db = A[1], B[1]
    nb = db.shape[0]
    if nb < 2 or nb >= _GB or da.dtype != np.uint8 or db.dtype != np.uint8 or da.shape[1] != db.shape[1]:
        return None
    q, pa = _gemm_q(a, da)
    bits = np.unpackbits(db, axis=1)
    t = np.empty((nb, bits.shape[1] + 1), np.float32)
    np.multiply(bits, -2.0 * _GB, out=t[:, :-1], dtype=np.float32)
    t[:, -1] = bits.sum(axis=1, dtype=np.int64) * _GB + np.arange(nb)
    k = q @ t.T                                      # (Hamming - popcount(a)) * 2048 + B's row, exact
    m1 = k.min(axis=1).astype(np.float64)
    e1 = np.floor(m1 / _GB)
    i1 = (m1 - e1 * _GB).astype(np.intp)
    k[np.arange(k.shape[0]), i1] = np.inf
    e2 = np.floor(k.min(axis=1).astype(np.float64) / _GB)
    return e1 + pa, e2 + pa, i1


def _good_gemm(a, A, b, B):
    """_good_bf's (count, points in A, points in B) from _knn2_gemm; None when it cannot say (the matcher then)."""
    try:
        r = _knn2_gemm(a, A, B)
        if r is None:
            return None
        d1, d2, i1 = r
        good = d1 < 0.75 * d2
        ng = int(good.sum())
        if ng < 25:
            out = (ng, None, None)
        else:
            out = (ng, _gemm_pts(a, A[0])[good].reshape(-1, 1, 2), _gemm_pts(b, B[0])[i1[good]].reshape(-1, 1, 2))
    except Exception:                                            # noqa: BLE001 - the matcher says it then
        return None
    if _GEMM["checked"] < GEMM_CHECKS:
        return _gemm_check(A, B, d1, d2, i1, out)
    _ff().count("samepic_gemm")
    return out


def _gemm_check(A, B, d1, d2, i1, out):
    """S4P-8 safety: this match made by the matcher too and compared row by row; the matcher's answer is returned."""
    import cv2
    import numpy as np
    ref = _good_bf(A, B)
    why = ""
    try:
        m = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(A[1], B[1], k=2)
        if len(m) != len(d1) or any(len(x) != 2 for x in m):
            why = "rows"
        else:
            b1 = np.array([x[0].distance for x in m], np.float64)
            b2 = np.array([x[1].distance for x in m], np.float64)
            bi = np.array([x[0].trainIdx for x in m], np.intp)
            good = d1 < 0.75 * d2
            if not (np.array_equal(b1, d1) and np.array_equal(b2, d2)):
                why = "distances"
            elif not np.array_equal(bi[good], i1[good]):
                why = "nearest rows"
            elif ref[0] != out[0] or (ref[1] is None) != (out[1] is None) or (ref[1] is not None and not (
                    np.array_equal(ref[1], out[1]) and np.array_equal(ref[2], out[2]))):
                why = "points"
    except Exception as e:                                       # noqa: BLE001
        why = f"{type(e).__name__}"
    with _GEMM_LOCK:
        _GEMM["checked"] += 1
        if why and _GEMM["ok"]:
            _GEMM.update(ok=False, why=why)
    _ff().count("samepic_gemm_check")
    if why:
        _ff().count("samepic_gemm_differs")
    return ref


def _frames(path: str, job: Path, n: int = 3) -> list:
    """Frames of a clip at 20 / 50 / 80 % as jpgs (the repeat check's eyes). S4P-2: with all of them on disk already
    (their names carry the clip's path hash) the clip's duration is not asked for."""
    import subprocess
    _await_cut(path)
    out = []
    tmp = Path(job) / "xedit" / "cap" / "frames"
    names = [tmp / f"{Path(path).stem}_{hashlib.md5(str(path).encode()).hexdigest()[:6]}_{k}.jpg"
             for k, _f in enumerate((0.2, 0.5, 0.8)[:n])]
    if names and _ff().probe_memo_on() and all(fp.exists() for fp in names) and Path(str(path)).exists():
        return [str(fp) for fp in names]
    d = _mdur(path)
    if d <= 0:
        return out
    tmp.mkdir(parents=True, exist_ok=True)
    for k, f in enumerate((0.2, 0.5, 0.8)[:n]):
        fp = names[k]
        if not fp.exists():
            _ff().count("grab")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * f:.2f}", "-i", str(path), "-frames:v", "1",
                            "-vf", "scale=640:-2", str(fp)], capture_output=True, timeout=60)
        if fp.exists():
            out.append(str(fp))
    return out


def _bite_pictures(job: Path) -> list:
    """[(frame, "soundbite")] three frames of every primary-source clip (soundbites.json) — fixed pictures like a
    composition's: a footage clip of the same recording must not play too (v6e: JFK's address at 23 s and again as
    his quote at 28 s)."""
    out = []
    try:
        rows = json.loads((Path(job) / "soundbites.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for r in rows if isinstance(rows, list) else []:
        mp4 = str(r.get("mp4") or "")
        if mp4 and Path(mp4).exists():
            out += [(f, "soundbite") for f in _frames(mp4, Path(job))]
    return out


def _comp_pictures(job: Path) -> list:
    """The pictures the XEDIT compositions show (their photos, their footage frames) — fixed once rendered."""
    out = []
    try:
        xp = json.loads((Path(job) / "xedit" / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for c in xp.get("compositions") or []:
        used = json.dumps([c.get("nodes"), c.get("slots")], ensure_ascii=False)
        for aid, r in (c.get("recs") or {}).items():
            if not isinstance(r, dict):
                continue
            if f'"{aid}"' not in used and f"{{{aid}" not in used and f":{aid}}}" not in used:
                continue                 # a fallback plate the composition never shows (v5b: "_footage" of a ships
                                         # clip made the ships clip a "repeat" and an 8 s hold)
            p = str(r.get("orig") or r.get("src") or "")
            if p.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and Path(p).exists():
                out.append((p, str(r.get("credit") or "")))
    return out


def _fix_clips(plan: list, job: Path, log) -> list:
    """Every real shot on the timeline (footage of any source, a soundbite) gets the last look (xedit/footfix.py):
    a corner LOGO pushed out of frame (or the shot swapped when that takes > 1.32x), a washed-out / crushed shot
    graded, a clip that still stutters (repeated frames inside motion, 2-3 judder) re-timed smoothly.
    S4P-5 (FRONTIER_FOOTFIX_FAST, default on): _fix_clips_fast — the same decisions, facts and files, side by side;
    =0: _fix_clips_v1, the loop as before 10-23 (four decodes + five ffprobes per shot, one encode after another)."""
    if _ff().footfix_fast_on():
        return _fix_clips_fast(plan, job, log)
    return _fix_clips_v1(plan, job, log)


def _fix_shots(plan: list) -> list:
    """The real shots _fix_clips looks at, each path once, in timeline order."""
    out = []
    for e in plan:
        kind, path = e[0], str(e[1])
        if (kind == "video" or (kind == "motion" and Path(path).parent.name == "soundbites")) and Path(path).exists():
            out.append(path)
    return list(dict.fromkeys(out))


def _fix_encode(FF, path: str, variants: list, md: float, smooth: bool, bad: str, ddir: Path) -> tuple:
    """One shot's fix as _fix_clips_v1 makes it: each variant encoded (or found on disk) until one has no stutter
    left; (best (stutter count, file) or None, (mean, contrast) of the best when it was graded, else None)."""
    best = None
    for v in variants:
        d_ = ddir / f"{Path(path).stem}_{hashlib.md5('|'.join(v).encode()).hexdigest()[:6]}_fix.mp4"
        if not (d_.exists() or FF.encode(path, d_, ",".join(v), md)):
            continue
        n_ = 0
        if smooth:
            r_ = FF.stutter(d_)
            n_ = len(r_["hitches"]) + len(r_["judder"])
        if best is None or n_ < best[0]:
            best = (n_, d_)
        if n_ == 0:
            break
    return best, (FF.exposure(best[1]) if best is not None and bad else None)


def _fix_clips_fast(plan: list, job: Path, log) -> list:
    """S4P-5: _fix_clips_v1's decisions in three steps. (1) The facts of every real shot (footfix.facts: stutter,
    corner bug, exposure from ONE decode — checked against the four old decodes on the first shots) side by side,
    _workers(5) at once. (2) The decision loop exactly as v1 (the logo swap's ic.take in timeline order), each fix
    noted, not encoded. (3) The fixes encoded side by side (cap_pool_size(), x264 as before: the same bytes; a fix
    file two shots share is made once, as v1 found it on disk), then every slot, note and register_footage in
    timeline order — footage_seconds.json gets v1's lines in v1's order."""
    from xedit import footfix as FF
    job = Path(job)
    ddir = job / "xedit" / "cap"
    ddir.mkdir(parents=True, exist_ok=True)
    ic = _Intercuts(job, plan)
    shots = _fix_shots(plan)
    for p_ in shots[:FF.ONE_DECODE_CHECKS + 3]:       # the self-check, before anything runs side by side
        if FF._ONE_DECODE["checked"] >= FF.ONE_DECODE_CHECKS or not FF._ONE_DECODE["ok"]:
            break
        FF.one_decode_check(p_)
    one = bool(FF._ONE_DECODE["ok"])
    if not one:
        log(f"  footage last look (XEDIT): one decode differs from the four old ones ({FF._ONE_DECODE['why']}) — "
            f"each shot decoded four times, as before")
    facts = {}

    def fact(p_):
        facts[p_] = FF.facts(p_, one_decode=one)
    _prefetch(fact, shots, _workers(5))
    acts, jobs, t = [], {}, 0.0
    for e in plan:
        kind, path, dur = e[0], str(e[1]), float(e[3])
        real = kind == "video" or (kind == "motion" and Path(path).parent.name == "soundbites")
        if not real or not Path(path).exists():
            acts.append(("keep", tuple(e)))
            t += dur
            continue
        fx = facts.get(path)
        vf, why = [], []
        st = fx["stutter"] if fx else FF.stutter(path)
        if st.get("hitches") or st.get("judder"):
            vf.append(FF.SMOOTH_VF)
            why.append(f"stutter {len(st['hitches'])}h/{len(st['judder'])}j")
        bug = fx["corner_bug"] if fx else FF.corner_bug(path)
        if bug:
            rf, z = FF.reframe_vf(bug)
            if rf:
                vf.append(rf)
                why.append(f"logo {bug['corner']} pushed out {z:.2f}x")
            else:
                got = ic.take(t, dur, min_s=max(1.0, dur * 0.95), pictures=False, avoid={path})
                if got and float(got[2]) >= dur - 0.05:
                    acts.append(("swap", ("video", got[1], e[2], e[3]), got[1],
                                 f"{Path(path).name}: logo {bug['corner']} too big ({z:.2f}x) -> {Path(got[1]).name}"))
                    t += dur
                    continue
                x0, y0, x1, y1 = bug["box"]
                vf.append(f"delogo=x={int(x0 * 1920) + 1}:y={int(y0 * 1080) + 1}:w={max(4, int((x1 - x0) * 1920) - 2)}:"
                          f"h={max(4, int((y1 - y0) * 1080) - 2)}")
                why.append(f"logo {bug['corner']} too big to push out ({z:.2f}x) and no other shot: blurred")
        mean, con = fx["exposure"] if fx else FF.exposure(path)
        bad = FF.bad_exposure(mean, con)
        if bad:
            vf.append(FF.grade_vf(bad))
            why.append(f"{bad} (mean {mean:.0f}, contrast {con:.0f}) graded")
        if not vf:
            acts.append(("keep", tuple(e)))
            t += dur
            continue
        md = _mdur(path)
        variants = [vf]
        if FF.SMOOTH_VF in vf:            # then every repeated frame dropped (an old telecine's runs of three)
            variants.append([FF.SMOOTH_VF.replace(":max=2", "") if x == FF.SMOOTH_VF else x for x in vf])
        key = (Path(path).stem, "|".join(vf))           # the fix files' names: the stem + the md5 of each variant
        jobs.setdefault(key, (path, variants, md, FF.SMOOTH_VF in vf, bad))
        acts.append(("fix", e, kind, path, vf, why, bad, md, key))
        t += dur
    res = {}

    def enc(item):
        k_, (p_, v_, md_, sm_, bad_) = item
        res[k_] = _fix_encode(FF, p_, v_, md_, sm_, bad_, ddir)
    if jobs:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max(1, min(cap_pool_size(), len(jobs))), thread_name_prefix="xfix") as ex:
            list(ex.map(enc, list(jobs.items())))     # an exception here goes up as v1's would
    out, notes = [], []
    for a in acts:
        if a[0] == "keep":
            out.append(a[1])
            continue
        if a[0] == "swap":
            FF.register_footage(job, a[2], _mdur(a[2]))
            notes.append(a[3])
            out.append(tuple(a[1]))
            continue
        _f, e, kind, path, vf, why, bad, md, key = a
        why = list(why)
        best, exp2 = res[key]
        if best is not None and FF.SMOOTH_VF in vf:
            why[0] += f" -> {best[0]}"
        if best is not None:
            dest = best[1]
            _ORIGIN[str(dest)] = path
            if kind == "video":
                FF.register_footage(job, dest, md)
            if bad:
                m2, c2 = exp2
                why[-1] += f" -> mean {m2:.0f}, contrast {c2:.0f}"
            e = (kind, str(dest), e[2], e[3])
            notes.append(f"{Path(path).name}: " + ", ".join(why))
        out.append(tuple(e))
    for x in notes:
        log(f"  footage last look (XEDIT): {x}")
    return out


def _fix_clips_v1(plan: list, job: Path, log) -> list:
    """_fix_clips as before 10-23 (FRONTIER_FOOTFIX_FAST=0)."""
    from xedit import footfix as FF
    job = Path(job)
    ddir = job / "xedit" / "cap"
    ddir.mkdir(parents=True, exist_ok=True)
    ic = _Intercuts(job, plan)
    out, notes = [], []
    t = 0.0
    for e in plan:
        kind, path, dur = e[0], str(e[1]), float(e[3])
        real = kind == "video" or (kind == "motion" and Path(path).parent.name == "soundbites")
        if not real or not Path(path).exists():
            out.append(tuple(e))
            t += dur
            continue
        vf, why = [], []
        st = FF.stutter(path)
        if st.get("hitches") or st.get("judder"):
            vf.append(FF.SMOOTH_VF)
            why.append(f"stutter {len(st['hitches'])}h/{len(st['judder'])}j")
        bug = FF.corner_bug(path)
        if bug:
            rf, z = FF.reframe_vf(bug)
            if rf:
                vf.append(rf)
                why.append(f"logo {bug['corner']} pushed out {z:.2f}x")
            else:
                got = ic.take(t, dur, min_s=max(1.0, dur * 0.95), pictures=False, avoid={path})
                if got and float(got[2]) >= dur - 0.05:
                    FF.register_footage(job, got[1], _mdur(got[1]))
                    notes.append(f"{Path(path).name}: logo {bug['corner']} too big ({z:.2f}x) -> {Path(got[1]).name}")
                    e = ("video", got[1], e[2], e[3])
                    out.append(tuple(e))
                    t += dur
                    continue
                x0, y0, x1, y1 = bug["box"]
                vf.append(f"delogo=x={int(x0 * 1920) + 1}:y={int(y0 * 1080) + 1}:w={max(4, int((x1 - x0) * 1920) - 2)}:"
                          f"h={max(4, int((y1 - y0) * 1080) - 2)}")
                why.append(f"logo {bug['corner']} too big to push out ({z:.2f}x) and no other shot: blurred")
        mean, con = FF.exposure(path)
        bad = FF.bad_exposure(mean, con)
        if bad:
            vf.append(FF.grade_vf(bad))
            why.append(f"{bad} (mean {mean:.0f}, contrast {con:.0f}) graded")
        if vf:
            md = _mdur(path)
            variants = [vf]
            if FF.SMOOTH_VF in vf:            # then every repeated frame dropped (an old telecine's runs of three)
                variants.append([FF.SMOOTH_VF.replace(":max=2", "") if x == FF.SMOOTH_VF else x for x in vf])
            best = None
            for v in variants:
                d_ = ddir / f"{Path(path).stem}_{hashlib.md5('|'.join(v).encode()).hexdigest()[:6]}_fix.mp4"
                if not (d_.exists() or FF.encode(path, d_, ",".join(v), md)):
                    continue
                n_ = 0
                if FF.SMOOTH_VF in vf:
                    r_ = FF.stutter(d_)
                    n_ = len(r_["hitches"]) + len(r_["judder"])
                if best is None or n_ < best[0]:
                    best = (n_, d_)
                if n_ == 0:
                    break
            if best is not None and FF.SMOOTH_VF in vf:
                why[0] += f" -> {best[0]}"
            dest = best[1] if best is not None else ddir / "_none.mp4"
            if best is not None:
                _ORIGIN[str(dest)] = path
                if kind == "video":
                    FF.register_footage(job, dest, md)
                if bad:
                    m2, c2 = FF.exposure(dest)
                    why[-1] += f" -> mean {m2:.0f}, contrast {c2:.0f}"
                e = (kind, str(dest), e[2], e[3])
                notes.append(f"{Path(path).name}: " + ", ".join(why))
        out.append(tuple(e))
        t += dur
    for x in notes:
        log(f"  footage last look (XEDIT): {x}")
    return out


def _spare(e) -> float:
    """Seconds a slot can grow without a hold or a slow-down: a real shot up to its own footage (and CAP), a drawn
    scene up to its own length, a still up to HOLD; a designed composition plays as drawn."""
    import re as _re
    kind, path, dur = e[0], str(e[1]), float(e[3])
    if kind == "photo":
        return max(0.0, HOLD - dur)
    if kind == "motion" and _re.match(r"xedit_\d\d_", Path(path).name):
        return max(0.0, _mdur(path) + 1.2 - dur)            # a designed composition may rest 1.2 s on its last frame
    if kind in ("video", "motion"):
        md = _mdur(path)
        return max(0.0, min(md, CAP + 0.8) - dur)            # a repeat is worse than a shot 0.8 s over CAP
    return 0.0


def _give_away(out: list, plan: list, i: int, dur: float) -> bool:
    """A dropped slot's seconds go to the slot before it (already in `out`) and the one after it (still in `plan`),
    each only within its own footage / length — True when all of it found a home (the slots are lengthened), False
    (nothing changed) when keeping the repeat is the lesser evil than a frozen hold (v5b: 8 s of one ships shot)."""
    prev = out[-1] if out else None
    nxt = plan[i + 1] if 0 <= i < len(plan) - 1 else None
    a = min(dur, _spare(prev)) if prev is not None else 0.0
    b = min(dur - a, _spare(nxt)) if nxt is not None else 0.0
    if a + b < dur - 0.15:
        return False
    if prev is not None and a > 0:
        out[-1] = (prev[0], prev[1], prev[2], round(float(prev[3]) + a, 3))
    if nxt is not None and b > 0:
        plan[i + 1] = (nxt[0], nxt[1], nxt[2], round(float(nxt[3]) + (dur - a), 3))
    elif prev is not None:
        out[-1] = (out[-1][0], out[-1][1], out[-1][2], round(float(out[-1][3]) + (dur - a), 3))
    return True


_OTHER = {}


def _other_moment(path: str, dur: float, job: Path, seen: list, root: str):
    """A real shot whose picture a composition already shows (its footage plate) keeps its place with ANOTHER moment
    of itself: frames every 10 % are matched against what is on screen; the longest stretch with no match, if it
    runs >= the slot, is cut out (xedit/cap/<stem>_mNNNNNN_NNNNNN.mp4). None when no such stretch exists."""
    key = (path, round(dur, 2))
    if key in _OTHER:
        return _OTHER[key]
    import subprocess
    md = _mdur(path)
    res = None
    if md >= dur + 0.5:
        tmp = Path(job) / "xedit" / "cap" / "frames"
        tmp.mkdir(parents=True, exist_ok=True)
        ok = []

        def grab(k):
            fp_ = tmp / f"{Path(path).stem}_o{k}.jpg"
            if not fp_.exists():
                _ff().count("grab")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{md * (k + 0.5) / 10:.2f}", "-i", str(path),
                                "-frames:v", "1", "-vf", "scale=640:-2", str(fp_)], capture_output=True, timeout=60)

        def grab_orb(k):
            grab(k)
            fp_ = tmp / f"{Path(path).stem}_o{k}.jpg"
            if fp_.exists():
                _orb(str(fp_))
        if _on("DEDUPE_FAST"):                       # S4P-4: the ten frames (+ their ORB) side by side, same files
            _prefetch(grab_orb, range(10))
        for k in range(10):
            fp = tmp / f"{Path(path).stem}_o{k}.jpg"
            if not fp.exists():
                grab(k)
            if not fp.exists():
                bad = False
            elif _on("DEDUPE_FAST"):                 # S4P-4: the same pairs, side by side
                bad = _first_same([(str(fp), s_) for s_, src in seen if src != root]) is not None
            else:
                bad = any(src != root and same_pic(str(fp), s_) for s_, src in seen)
            ok.append(fp.exists() and not bad)
        best, i = (0, 0), 0
        while i < 10:
            if ok[i]:
                j = i
                while j < 10 and ok[j]:
                    j += 1
                if j - i > best[1] - best[0]:
                    best = (i, j)
                i = j
            else:
                i += 1
        a, b = md * best[0] / 10, md * best[1] / 10
        if b - a >= dur and best != (0, 10) and best[1] > best[0]:
            dest = Path(job) / "xedit" / "cap" / f"{Path(path).stem}_m{int(a * 1000):06d}_{int((a + dur) * 1000):06d}.mp4"
            if dest.exists() or _ffcut(path, a, a + dur, dest):
                _ORIGIN[str(dest)] = path
                res = str(dest)
    _OTHER[key] = res
    return res


def _dedupe(plan: list, job: Path, log, drop: bool = True) -> list:
    """NO REPEATS (Robin's rule; Cuba v4: Castro + Khrushchev in a composition at 50 s and as a newsreel shot at
    55 s): every picture on the timeline in time order — the compositions' own photos and footage frames first (they
    are rendered), then each still and three frames of each real shot — and anything that shows a picture already
    seen (same_pic) is swapped for an unused shot / picture of its words. A scene's own pieces and punch-ins (one
    source) are one picture, not a repeat."""
    job = Path(job)
    comps = _comp_pictures(job)
    seen = [(p, "composition") for p, _c in comps] + _bite_pictures(job)
    comp_clips = {c for _p, c in comps if c.startswith("yt_")}
    ic = _Intercuts(job, plan)
    out, notes, t = [], [], 0.0

    import re as _re
    photos = [str(e[1]) for e in plan if e[0] == "photo"]
    for p in photos:                       # a detail crop (stills.crops) belongs to the photo it was cut from
        m = _re.match(r"^(.+)_([0-9a-f]{6})_c\d+_\d+$", Path(p).stem)
        if m and p not in _ORIGIN:
            for q in photos:
                if Path(q).stem == m.group(1) and hashlib.md5(q.encode()).hexdigest()[:6] == m.group(2):
                    _ORIGIN[p] = q
    prev_root = [""]
    scene_seen = []
    dfast = _on("DEDUPE_FAST")
    if dfast:
        _dedupe_prefetch(plan, job, seen)

    def hit(pics: list, root: str, kind: str = "photo"):
        if dfast:                                    # S4P-4: the same pairs in the same order, side by side
            x = _first_same([(q, s_, src) for q in pics for s_, src in seen
                             if not (src == root and (kind == "video" or root == prev_root[0]))])
            if x is None:
                return ""
            src = x[2]
            return Path(src).name if src not in ("composition", "soundbite") else \
                ("a composition" if src == "composition" else "a primary-source clip")
        for q in pics:
            for s_, src in seen:
                if src == root and (kind == "video" or root == prev_root[0]):
                    continue           # a shot's own continuation, a punch-in straight after its photo
                if same_pic(q, s_):
                    return Path(src).name if src not in ("composition", "soundbite") else \
                        ("a composition" if src == "composition" else "a primary-source clip")
        return ""

    plan = [tuple(x) for x in plan]
    for idx in range(len(plan)):
        e = plan[idx]
        kind, path, dur = e[0], str(e[1]), float(e[3])
        root = _root(path)
        if kind == "photo":
            pics = [path]
        elif kind == "video":
            pics = _frames(path, job)
        else:
            # R6: a composition / map is a picture too — the same scene again within 60 s (not one of its MOVES, not
            # its own next piece) is a repeat (v5: the Cuba map three times in 12 s)
            nm = Path(path).name
            again = kind == "motion" and "_mv" not in nm and root != prev_root[0] and \
                any(r_ == root and t - t_ < 60.0 for r_, t_ in scene_seen)
            if again and drop and _give_away(out, plan, idx, dur):
                notes.append(f"{nm} shows a composition already on screen {t - max(t_ for r_, t_ in scene_seen if r_ == root):.0f} s "
                             f"earlier — dropped, its {dur:.1f} s taken by the shots beside it")
                t += dur
                continue
            if again:
                notes.append(f"{nm} repeats a composition within 60 s and nothing beside it can take its time — kept")
            scene_seen.append((root, t))
            prev_root[0] = root
            out.append(tuple(e))
            t += dur
            continue
        what = hit(pics, root, kind)
        if not what and kind == "video" and Path(root).stem.replace("-", "_") in {c.replace("-", "_") for c in comp_clips}:
            what = "a composition (its footage frame)"
        if what:
            got = ic.take(t, dur, min_s=max(1.0, dur * 0.9) if kind == "video" else 0.6,
                          pictures=(kind == "photo" or dur <= HOLD), avoid={path})
            if not got:                                  # R7: never repeat — the neighbouring sentences' material
                got = ic.take(t, dur, min_s=max(1.0, dur * 0.9) if kind == "video" else 0.6,
                              pictures=(kind == "photo" or dur <= HOLD + 1.5), avoid={path}, wide=True)
            ok = False
            while got:
                gp = [got[1]] if got[0] == "photo" else _frames(got[1], job)
                if not hit(gp, _root(got[1])):
                    ok = True
                    break
                got = ic.take(t, dur, min_s=max(1.0, dur * 0.9) if kind == "video" else 0.6,
                              pictures=(kind == "photo" or dur <= HOLD + 1.5), avoid={path}, wide=True)
            if ok:
                if got[0] == "video":
                    from xedit import footfix as FF
                    FF.register_footage(job, got[1], _mdur(got[1]))
                if kind == "video":
                    _BANNED.add(root)
                notes.append(f"{Path(path).name} repeated {what} -> {Path(got[1]).name}")
                e = (got[0], got[1], e[2], e[3])
                pics = [got[1]] if got[0] == "photo" else _frames(got[1], job)
                root = _root(got[1])
            elif kind == "video" and _other_moment(path, dur, job, seen, root) is not None:
                alt_p = _other_moment(path, dur, job, seen, root)
                notes.append(f"{Path(path).name} repeated {what} — another moment of the same shot instead "
                             f"({Path(alt_p).name})")
                from xedit import footfix as FF
                FF.register_footage(job, alt_p, _mdur(alt_p))
                e = ("video", alt_p, e[2], e[3])
                pics = _frames(alt_p, job)
                root = _root(alt_p)
            elif drop and _give_away(out, plan, idx, dur):
                if kind == "video":
                    _BANNED.add(root)
                notes.append(f"{Path(path).name} repeated {what} — nothing else of its words: dropped, its "
                             f"{dur:.1f} s taken by the shots beside it (each within its own footage)")
                t += dur
                continue
            else:
                notes.append(f"{Path(path).name} repeats {what} — nothing else of its words and the shots beside "
                             f"it cannot take its {dur:.1f} s without a hold: kept")
        seen.extend((q, root) for q in pics)
        prev_root[0] = root
        out.append(tuple(e))
        t += dur
    for x in notes:
        log(f"  no repeats (XEDIT): {x}")
    return out


def _dedupe_prefetch(plan: list, job: Path, seen: list) -> None:
    """S4P-4: the repeat check's eyes made side by side before its sequential loop — the 3 frames of every real shot
    on the timeline (the loop asks _frames for each of them in turn: same command, same jpg), then the perceptual hash
    and the ORB features of those frames, the timeline's photos and every picture already seen (both are the same per
    image on any thread, and both are remembered per path for the process anyway)."""
    vids = list(dict.fromkeys(str(e[1]) for e in plan if e[0] == "video" and e[1]))
    _prefetch(lambda p_: _frames(p_, job), vids)
    pics = [s_ for s_, _src in seen] + [str(e[1]) for e in plan if e[0] == "photo" and e[1]]
    for p_ in vids:
        try:
            pics += _frames(p_, job)
        except Exception:                                        # noqa: BLE001 - the loop asks again
            pass
    pics = [p_ for p_ in dict.fromkeys(pics) if (p_ not in _ORB or p_ not in _PH) and Path(str(p_)).exists()]
    if pics:
        _ph(pics[0])                                 # photofx imported once, on this thread

    def feats(p_):                                   # the perceptual hash and the ORB features same_pic reads
        _ph(p_)
        _orb(p_)
    _prefetch(feats, pics)


def _era_gate(plan: list, job: Path, log) -> list:
    """R8 ERA GATE (the lead on v7: tourists in red caps at the New Safe Confinement, a modern commemoration, a
    fisheye VLOGGER as the outro): every real shot and photo the timeline or the intercut pools hold is looked at once
    (one frame, 512 px, 8 to a Claude look, cached) against the story's era; a modern one (clothes, phones, tourists,
    ceremonies, a modern HD look) leaves unless its sentence is about the present day, a presenter / vlogger shot
    always leaves. Its seconds go to the picture before it (the cap then cuts them up with the words' own pictures)."""
    import sys as _sys
    from xedit import framegate as FG
    mv = _sys.modules.get("make_video")
    if mv is None or not hasattr(mv, "claude_vision"):
        return plan
    job = Path(job)
    era = ""
    try:
        pl = json.loads((job / "xedit" / "plan.json").read_text(encoding="utf-8"))
        era = str(((pl.get("palette") or {}).get("analysis") or {}).get("era") or "")
    except (OSError, ValueError):
        pass
    if not era or re.search(r"\b20[12]\d\b", era):
        return plan                                   # a story of today: modern pictures are its era
    era = f"{era} ({_title_of(job)})"
    sents, people = FG.job_context(job)
    own_on = FG.own_on()
    files = {}
    for e in plan:
        if e[0] in ("video", "photo") and "/soundbites/" not in str(e[1]).replace("\\", "/"):
            files[str(e[1])] = e[0]
    for ts, p_, d_ in _clip_pool(job, plan):
        files.setdefault(str(p_), "video")
    for ts, p_ in _pool(job):
        files.setdefault(str(p_), "photo")
    if own_on:                                       # f3_holds: Frontier's own locator stills are its graphics, not
        files = {f: k for f, k in files.items() if FG.own_kind(f, job) != "map"}   # pictures of an era: not asked
    import tempfile
    with tempfile.TemporaryDirectory(prefix="era_") as td:
        items = []

        def grab(kf):
            k_, f_ = kf
            o_ = Path(td) / f"v{k_:03d}.jpg"
            d_ = _mdur(f_) or 2.0
            _ff().count("grab")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d_ * 0.4:.2f}", "-i", f_, "-frames:v", "1",
                            "-vf", "scale=640:-2", "-q:v", "3", str(o_)], capture_output=True, timeout=60)
        par = FG.era_par()
        if par > 1:                                  # S4P-3: the frames grabbed side by side (same names, same
            from concurrent.futures import ThreadPoolExecutor   # files); a grab that raises stops the gate as before
            todo = [(k, f) for k, (f, kind) in enumerate(files.items()) if kind != "photo"]
            if todo:
                with _ptimer(job, "era_frames"), \
                        ThreadPoolExecutor(max_workers=min(par, _workers(par), len(todo)), thread_name_prefix="era") as ex:
                    list(ex.map(grab, todo))
            for k, (f, kind) in enumerate(files.items()):
                if kind == "photo":
                    items.append(((f, kind), Path(f)))
                    continue
                o = Path(td) / f"v{k:03d}.jpg"
                if o.exists():
                    items.append(((f, kind), o))
        else:
            for k, (f, kind) in enumerate(files.items()):
                if kind == "photo":
                    items.append(((f, kind), Path(f)))
                    continue
                o = Path(td) / f"v{k:03d}.jpg"
                grab((k, f))
                if o.exists():
                    items.append(((f, kind), o))
        with _ptimer(job, "era_looks"), FG.pic_cache(job / "xedit" / "era_pics.json", "gate"):
            looks = FG.era_look(mv, items, era, log, people)
    every = _era_every()
    if looks or not items or not every:              # f3_holds: a gate whose looks ALL failed judged nothing — later
        _ERA_RAN.add(str(job))                       # fillers then keep the rule before it (unjudged = kept)
    own = {f: (FG.own_kind(f, job) if own_on else "") for f in files}
    by_key = {}                                      # f3_holds: a picture's key -> the looks of its forms (an original
    if every:                                        # and its crops / copies: one picture, one verdict)
        for (f, kind), lk in looks.items():
            if lk:
                by_key.setdefault(_pic_key(f, job), []).append((f, kind, lk))
    t, out, n_bad = 0.0, [], 0
    clock = []
    for e in plan:
        clock.append(t)
        t += float(e[3])
    try:
        early = json.loads((job / "xedit" / "era_banned.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        early = {}
    early_roots = {_root(Path(k).name) for k in early}
    by_path = _on("ERA_EARLY_PATH")
    if by_path:                                      # f3_holds: a photo by its path / original, a clip's piece by its name
        early_vid = {FG._root(Path(k).name) for k in early if _is_vid(k)}
    bad = {}
    for i, e in enumerate(plan):
        f, kind = str(e[1]), e[0]
        lk = looks.get((f, kind))
        if lk is None and kind in ("video", "photo"):
            lk = looks.get((f, "video")) or looks.get((f, "photo"))
        if kind in ("video", "photo") and by_path:
            hit = _early_hit(f, kind, early, early_vid, job, every)
            if hit is not None:
                lk = (True, "banned before the timeline: " + hit, False)
        elif kind in ("video", "photo") and (f in early or _root(Path(f).name) in early_roots):
            lk = (True, "banned before the timeline: " + str(early.get(f) or "a piece of a banned clip"), False)
        t0, t1 = clock[i], clock[i] + float(e[3])
        said = " ".join(x for a, b, x in sents if a < t1 and b > t0)
        if lk and FG.era_out(lk, kind, said, own.get(f, "")):
            bad[i] = lk
            continue
        if every and kind == "photo":                # its original (or another form of it) is modern: so is this one
            for f2, k2, lk2 in by_key.get(_pic_key(f, job), []):
                if f2 != f and FG.era_out(lk2, k2, said, own.get(f2, "")):
                    bad[i] = (lk2[0], f"{lk2[1]} (as {Path(f2).name})", lk2[2])
                    break
    kept = [e for i, e in enumerate(plan) if i not in bad]
    for (f, kind), lk in looks.items():
        if lk and not FG.era_out(lk, kind, "", own.get(f, "")) and not (lk[2] and kind == "video"):
            _ERA_OK.add(f)
    for i in bad:
        _ERA_BANNED.add(str(plan[i][1]))
    for (f, kind), lk in looks.items():                  # the pools too (an intercut never brings one back)
        if lk and FG.era_out(lk, kind, "", own.get(f, "")) and f not in _ERA_BANNED:
            # a modern pool picture is only kept for a present-day sentence: the pools have no sentence here —
            # it stays out unless it is already on the timeline under such a sentence
            if not any(str(e[1]) == f for e in kept):
                _ERA_BANNED.add(f)
    ic = None
    if bad and _on("ERA_REFILL"):
        try:
            ic = _Intercuts(job, kept)
        except Exception:                                        # noqa: BLE001 - the old way then
            ic = None
        try:
            real = {k: float(v) for k, v in
                    json.loads((job / "footage_seconds.json").read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, AttributeError, TypeError):
            real = {}
    n_fill, s_fill, s_prev, n_err = 0, 0.0, 0.0, 0
    for i, e in enumerate(plan):
        if i not in bad:
            out.append(e)
            continue
        f, kind, lk = str(e[1]), e[0], bad[i]
        t0 = clock[i]
        n_bad += 1
        pres = bool(lk[2]) and kind == "video"
        log(f"  era gate (XEDIT): {Path(f).name} at {t0:.1f} s out — {'a presenter: ' if pres else ''}{lk[1]}")
        secs = float(e[3])
        if ic is not None:
            # f3_holds (FRONTIER_ERA_REFILL): its seconds to unused pictures of its own words, then the picture before
            # it up to its own room (a photo HOLD + 0.5 s, a shot its footage and CAP), then the story's stretch
            # around them, then the film's other unused material within a minute of story — never all to the picture
            # before it (q7c: 10-11 slots in a row went out and one picture took 20-37 s that nothing beside it could
            # cut up again). A refill that fails (a frame grab timing out, a full disk) leaves that slot the old way.
            try:
                fill, to_prev = _refill(ic, job, t0, secs, avoid={f}, seen=[tuple(x) for x in out] + kept,
                                        prev_room=_room_after(out, job, real))
            except Exception as ex:                              # noqa: BLE001 - this slot's seconds the old way
                fill, to_prev = [], 0.0
                n_err += 1
                if n_err <= 3:
                    log(f"  era gate (XEDIT): refill at {t0:.1f} s failed ({type(ex).__name__}: {str(ex)[:80]}) — "
                        f"its seconds to the picture before")
            if to_prev > 0.0 and out:
                o = out[-1]
                out[-1] = (o[0], o[1], o[2], round(float(o[3]) + to_prev, 3))
                s_prev += to_prev
                secs = round(secs - to_prev, 3)
            if fill:
                got = round(sum(float(x[3]) for x in fill), 3)
                out.extend(fill)
                n_fill += len(fill)
                s_fill += got
                secs = round(secs - got, 3)
        if secs <= 0.01:
            continue
        s_prev += secs
        if out:
            o = out[-1]
            out[-1] = (o[0], o[1], o[2], round(float(o[3]) + secs, 3))
        else:
            plan[i + 1:i + 2] = [(plan[i + 1][0], plan[i + 1][1], plan[i + 1][2],
                                  round(float(plan[i + 1][3]) + secs, 3))] if i + 1 < len(plan) else []
    if n_bad or _ERA_BANNED:
        log(f"  era gate (XEDIT): {n_bad} picture(s) off the timeline, {len(_ERA_BANNED)} kept out of the intercuts "
            f"({len(items)} looked at)")
    if ic is not None and n_bad:
        log(f"  era gate (XEDIT): their {s_fill + s_prev:.1f} s — {n_fill} unused picture(s) / shot(s) of the film "
            f"({s_fill:.1f} s), {s_prev:.1f} s to the picture before")
    try:                                             # kept with the job: a re-plan in another process knows them
        ok_ = sorted(_ERA_OK & set(files)) if every else []
        ban_ = sorted(_ERA_BANNED & set(files)) if every else []
        if every and (looks or not items):
            (job / "xedit").mkdir(exist_ok=True)
            (job / "xedit" / "era_looks.json").write_text(json.dumps(
                {"era": era, "ok": ok_ + sorted({_pic_key(x, job) for x in ok_} - set(ok_)),
                 "banned": ban_ + sorted({_pic_key(x, job) for x in ban_} - set(ban_))}, indent=0, ensure_ascii=False),
                encoding="utf-8")
    except OSError:
        pass
    return out


def _is_vid(p) -> bool:
    return str(p).lower().endswith((".mp4", ".mov", ".webm", ".mkv"))


def _early_hit(f: str, kind: str, early: dict, early_vid: set, job: Path, every: bool):
    """f3_holds (FRONTIER_ERA_EARLY_PATH, default on): why slot file `f` was banned before the timeline
    (xedit/era_banned.json, keyed by full paths), or None. A photo only by ITS path or the picture it was made from (a
    crop, a trimmed / renamed copy) — before, by its bare name: q7c's early scan banned
    real_stills/h_tel_de_crillon../cand_09.jpg and the gate took off every cand_09.jpg of the job's 20 (photofx/m03's
    sentence picture at 57.1 s, the first of the 11 removals in a row at 438.6 s). A shot by its path, its source, or
    its piece's name (yt_017_1_000000_002000.mp4 -> yt_017_1: clip names are the job's own)."""
    from xedit import framegate as FG
    if f in early:
        return str(early.get(f) or "a piece of a banned clip")
    r = _root(f)
    if r in early:
        return str(early.get(r) or "a piece of a banned clip")
    if kind == "photo":
        if every:
            k = _pic_key(f, job)
            if k in early:
                return str(early.get(k) or "") + f" (as {Path(k).name})"
        return None
    if _is_vid(f) and FG._root(Path(f).name) in early_vid:
        return "a piece of a banned clip"
    return None


REFILL_NEAR = 60.0              # f3_holds: the era gate's refill takes the film's other material within this much story


def _refill(ic, job: Path, at: float, secs: float, avoid=(), seen=(), prev_room: float = 0.0) -> tuple:
    """f3_holds: ([(kind, path, False, s)], to_prev) covering up to `secs` from `at` — unused shots, then unused
    verified pictures, of the words spoken then (the intercuts); then `to_prev` s for the picture before (up to
    `prev_room`: it was picked for these words — a 1 s slot after a 2 s photo makes a 3 s photo, not a 1 s flash of
    another part of the story); then the story's stretch around them (wide); then the film's other unused material
    nearest in story time within REFILL_NEAR s (as _spare_pictures, from the same pools) — each shot up to its footage
    and CAP, each still up to HOLD. Shots are registered as footage (a disk error there drops nothing: the plan keeps
    them). ([], 0.0) when nothing is left."""
    from xedit import footfix as FF
    fill, a = [], 0.0
    while secs - a >= 0.6:                           # the words' own unused pictures
        got = ic.take(at + a, min(CAP, secs - a), min_s=0.8, avoid=set(avoid))
        if not got or float(got[2]) < 0.5:
            break
        fill.append((got[0], got[1], False, round(float(got[2]), 3)))
        a += float(got[2])
    to_prev = 0.0
    rest = secs - a
    if rest > 0.05 and prev_room >= 0.3:             # the picture before: only its own room (never a hold)
        to_prev = round(min(prev_room, rest), 3)
        a += to_prev
    while secs - a >= 0.6:                           # the story's stretch around them
        got = ic.take(at + a, min(CAP, secs - a), min_s=0.8, avoid=set(avoid), wide=True)
        if not got or float(got[2]) < 0.5:
            break
        fill.append((got[0], got[1], False, round(float(got[2]), 3)))
        a += float(got[2])
    if secs - a >= 0.6:
        on = {str(e[1]) for e in seen} | {str(x[1]) for x in fill} | {str(x) for x in avoid}
        sp = _spare_from(ic, job, on, at + a, secs - a, within=REFILL_NEAR)
        fill += sp
        a += sum(float(x[3]) for x in sp)
    rest = round(secs - a, 3)
    if fill and 0.01 < rest < 0.6:                   # a sliver: the last new picture runs it (never a flash)
        k_, p_, l_, s_ = fill[-1]
        fill[-1] = (k_, p_, l_, round(float(s_) + rest, 3))
    for k_, p_, _l, s_ in fill:
        if k_ == "video":
            try:
                FF.register_footage(job, p_, _mdur(p_) or float(s_))
            except Exception:                                    # noqa: BLE001 - footfix measures it again later
                pass
    return fill, to_prev


def _room_after(out: list, job: Path, real: dict) -> float:
    """f3_holds: how much longer the LAST picture of `out` may run without a hold of its own — a photo up to
    HOLD + 0.5 s (its run: crops / copies of one picture count together), a shot up to its footage and CAP; a
    composition, a designed scene, a sound-up or a lead-held slot: 0."""
    from xedit import framegate as FG
    if not out:
        return 0.0
    e = out[-1]
    p_, kind = str(e[1]), e[0]
    n = Path(p_).name
    if e[2] or kind not in ("photo", "video") or "/soundbites/" in p_.replace("\\", "/") or designed_clip(p_) \
            or re.match(r"xedit_\d\d_", n):
        return 0.0
    if kind == "photo":
        key, run, k = _pic_key(p_, job), 0.0, len(out) - 1
        while k >= 0 and out[k][0] == "photo" and _pic_key(str(out[k][1]), job) == key:
            run += float(out[k][3])
            k -= 1
        return max(0.0, min(HOLD + 0.5, FG.HOLD_MAX) - run)
    try:
        foot = float(real.get(n) or _mdur(p_) or 0.0)
    except Exception:                                            # noqa: BLE001 - not stretched then
        foot = 0.0
    return max(0.0, min(CAP, foot, FG.HOLD_MAX) - float(e[3]))


def _admit_safe(paths, job: Path) -> set:
    """era_admit, and when it fails (a frame grab timing out, a full disk): only what the gate looked at and kept."""
    try:
        return era_admit(paths, job)
    except Exception:                                            # noqa: BLE001 - the spares' rule before 10-24
        return {str(p_) for p_ in paths if str(p_) in _ERA_OK and str(p_) not in _ERA_BANNED}


def _spare_from(ic, job: Path, on: set, at: float, need: float, within: float = None) -> list:
    """_spare_pictures' choice from an _Intercuts already made: unused era-admitted shots (<= their footage, CAP) and
    pictures (<= HOLD), nearest in story time to `at` (within `within` s of it, when given), never one shown or taken
    (the pool's own `used` lists too)."""
    near = (lambda ts: True) if within is None else (lambda ts: abs(float(ts) - at) <= within)
    adm = _admit_safe([str(p_) for ts, p_, _d in ic.clips if str(p_) not in on and str(p_) not in ic.used_c
                       and near(ts)] + [str(p_) for ts, p_ in ic.pics if str(p_) not in on and near(ts)], job)
    cand = [(abs(ts - at), "video", str(p_), min(float(d_), CAP)) for ts, p_, d_ in ic.clips
            if str(p_) in adm and str(p_) not in ic.used_c and float(d_) >= 1.2]
    cand += [(abs(ts - at) + 1.0, "photo", str(p_), HOLD) for ts, p_ in ic.pics if str(p_) in adm]
    out, got = [], 0.0
    for _d, kind, p_, cap in sorted(cand):           # nearest first; a photo's look-alike check only when it is next
        if got >= need - 0.05:
            break
        if p_ in on or (kind == "photo" and (any(_same(p_, u) for u in ic.used_p) or ic._comp_shows(p_, "photo"))):
            continue
        g = round(min(cap, need - got), 3)
        if g < 0.6:
            break
        out.append((kind, p_, False, g))
        on.add(p_)
        if kind == "video":
            ic.used_c.add(p_)
        else:
            ic.used_p.append(p_)
        got += g
    return out


def _hold_cap(plan: list, job: Path, log) -> list:
    """R8 HOLD CAP (the lead on v7: an aerial photo 7.9 s, a man from behind 9.6 s, the 200 MW counter 10 s, the
    Vremya sound-up 9.7 s): consecutive slots of ONE source (its pieces, punch-ins, slower moves) run at most 5 s, a
    primary-source sound-up 6 s (or its own length). The excess goes to the neighbouring picture that can take it
    without a hold of its own (a shot up to its footage and CAP, a photo HOLD, a map / scene CAP), next first.
    f3_holds (FRONTIER_HOLD_SPLIT, default on): ONE picture is one source whatever its form (its detail crops, its
    trimmed / renamed copies, its `_view` framing: Ken Burns moves over crops of one photo are that photo held — q7c
    ended on g171_ai_4's crops 4.3 + 7.3 + 37.2 s); what neither neighbour nor a spare picture can take goes to the
    film's other verified pictures (pool_fill, era-admitted); and the film's LAST seconds never hold a still
    (FRONTIER_HOLD_END: the closing still's tail -> an unused shot of the closing words, else unused pictures)."""
    from xedit import framegate as FG
    job = Path(job)
    try:
        real = {k: float(v) for k, v in json.loads((job / "footage_seconds.json").read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        real = {}
    out = [list(e) for e in plan]
    split = _on("HOLD_SPLIT")
    _keys = {}

    def src(e):
        if split and e[0] == "photo":
            p_ = str(e[1])
            if p_ not in _keys:
                _keys[p_] = "pic:" + _pic_key(p_, job)
            return _keys[p_]
        return FG._root(Path(str(e[1])).name)

    def lab(e):                                          # the run's name in the log (a picture: its file's stem)
        k_ = src(e)
        return Path(k_[4:]).stem if k_.startswith("pic:") else k_

    def room(j, run_src):
        if not (0 <= j < len(out)) or out[j][2] or src(out[j]) == run_src:
            return 0.0
        e = out[j]
        n = Path(str(e[1])).name
        if "/soundbites/" in str(e[1]).replace("\\", "/") or re.match(r"xedit_\d\d_", n) or designed_clip(e[1]):
            return 0.0                                   # word-locked / R11 a designed clip is never stretched
        # the whole run of that neighbour counts against the cap too
        k, tot = j, 0.0
        while k >= 0 and src(out[k]) == src(e):
            tot += float(out[k][3])
            k -= 1
        k = j + 1
        while k < len(out) and src(out[k]) == src(e):
            tot += float(out[k][3])
            k += 1
        cap = CAP + 1.0 if e[0] != "photo" else HOLD + 0.5
        if e[0] == "video":
            cap = min(cap, real.get(n) or _mdur(str(e[1])) or cap)
        # up to 0.6 s more for any picture still under the 5 s cap (a shot's last frame held a beat, a photo's push)
        return max(0.0, min(FG.HOLD_MAX, cap) - tot, min(0.6, FG.HOLD_MAX - tot))

    moved, left = [], []
    i = 0
    while i < len(out):
        j = i
        while j + 1 < len(out) and src(out[j + 1]) == src(out[i]):
            j += 1
        run = sum(float(out[k][3]) for k in range(i, j + 1))
        bite = "/soundbites/" in str(out[i][1]).replace("\\", "/") or Path(str(out[i][1])).name.startswith("quote_")
        cap = FG.BITE_MAX if bite else FG.HOLD_MAX
        if bite:                                          # the speaker stays while he speaks
            cap = max(cap, (_mdur(str(out[i][1])) or 0.0) + 0.15)
        if out[i][0] == "motion" and designed_clip(out[i][1]):   # R11: a designed clip runs its own length
            own_ = (_mdur(str(out[i][1])) or 0.0) + 0.2
            cap = max(cap, own_ if re.match(r"xedit_\d\d_", Path(str(out[i][1])).name) else min(DESIGNED_MAX, own_))
        excess = run - cap
        if excess > 0.1:
            for nb in (j + 1, i - 1):
                if excess <= 0.1:
                    break
                g = min(excess, room(nb, src(out[i])))
                if g < 0.3:
                    continue
                if split:                                 # f3_holds: the neighbour gets what the run really gave
                    g = _give_from_run(out, i, j, g, True)
                    if g <= 0.0005:
                        continue
                    out[nb][3] = round(float(out[nb][3]) + g, 3)
                    excess -= g
                else:
                    out[nb][3] = round(float(out[nb][3]) + g, 3)
                    excess -= _give_from_run(out, i, j, g, split)     # the run gives the seconds from its end
                moved.append(f"{lab(out[i])} -> {Path(str(out[nb][1])).name}")
            if excess > 0.3:                          # nothing beside it can take it: an unused picture of the film
                fill = _spare_pictures(job, out, sum(float(e[3]) for e in out[:i]), excess)
                if fill:
                    fill = [list(f_) for f_ in fill]
                    g = sum(float(f_[3]) for f_ in fill)
                    got_ = _give_from_run(out, i, j, g, split)
                    g -= got_
                    excess -= got_
                    while split and g > 0.0005 and fill:   # f3_holds: never more than the run gave (the voice's clock)
                        if float(fill[-1][3]) - g >= 0.6:
                            fill[-1][3] = round(float(fill[-1][3]) - g, 3)
                            g = 0.0
                        else:
                            g -= float(fill.pop()[3])
                    if split and g < -0.01:
                        out[j][3] = round(float(out[j][3]) - g, 3)
                        excess -= g
                    out[j + 1:j + 1] = fill
                    moved.append(f"{lab(out[i])} -> {len(fill)} unused picture(s)")
                    j += len(fill)
            if excess > 0.3 and split:               # f3_holds: the film's other verified pictures (era-admitted)
                try:
                    fill = pool_fill(job, [tuple(x) for x in out], sum(float(e[3]) for e in out[:j + 1]) - excess,
                                     excess)
                except Exception:                                # noqa: BLE001
                    fill = []
                if fill:
                    fill = [list(f_) for f_ in fill]
                    g = sum(float(f_[3]) for f_ in fill)
                    got_ = _give_from_run(out, i, j, g, True)
                    g -= got_
                    excess -= got_
                    while g > 0.0005 and fill:           # the voice keeps its clock: never more than the run gave
                        if float(fill[-1][3]) - g >= 0.6:
                            fill[-1][3] = round(float(fill[-1][3]) - g, 3)
                            g = 0.0
                        else:
                            g -= float(fill.pop()[3])
                    if g < -0.01:
                        out[j][3] = round(float(out[j][3]) - g, 3)
                        excess -= g
                    out[j + 1:j + 1] = fill
                    if fill:
                        moved.append(f"{lab(out[i])} -> {len(fill)} verified picture(s) of the film")
                    j += len(fill)
            if excess > 0.3:
                left.append(f"{lab(out[i])} {cap + excess:.1f} s at slot {i}")
        i = j + 1
    out = [e for e in out if float(e[3]) > 0.05]
    if split and _on("HOLD_END"):
        try:
            out = _end_not_still(out, job, src, log)
        except Exception as e:                                   # noqa: BLE001 - the ending as it is
            log(f"  hold cap (XEDIT): the ending left as it is — {type(e).__name__}: {str(e)[:100]}")
    if moved:
        log(f"  hold cap (XEDIT): {len(moved)} run(s) over 5 s shortened — " + "; ".join(moved[:6]))
    if left:
        log(f"  hold cap (XEDIT): {len(left)} run(s) still over the cap (nothing beside them can take it): "
            + "; ".join(left[:6]))
    return [tuple(e) for e in out]


def _give_from_run(out: list, i: int, j: int, g: float, longest_first: bool = False) -> float:
    """The run out[i..j] gives up to `g` seconds, each piece keeping >= 0.5 s; the seconds it gave. From its end (as
    before 10-24), or f3_holds (FRONTIER_HOLD_SPLIT) from its LONGEST piece first — one picture's crops stay sub-shots of
    their share, never 0.5-s flashes beside a still that keeps 9 s."""
    gave = 0.0
    if not longest_first:
        k = j
        while g - gave > 0.01 and k >= i:
            take = min(g - gave, max(0.0, float(out[k][3]) - 0.5))
            out[k][3] = round(float(out[k][3]) - take, 3)
            gave += take
            k -= 1
        return gave
    # the longest pieces come down to one level together (down to the next longest, then they share), never below
    # 0.5 s: the level L where the pieces above it give exactly g (a loop of small steps fell 0.1-0.3 s short on many
    # near-equal pieces: 6 x 3.0 s giving 13 s gave 12.878 s)
    ks = [k for k in range(i, j + 1) if float(out[k][3]) > 0.5]
    lens = {k: float(out[k][3]) for k in ks}
    want = min(float(g), sum(v - 0.5 for v in lens.values()))
    if want <= 0.0005:
        return 0.0
    srt = sorted(lens.values(), reverse=True)
    level, tot = 0.5, 0.0
    for n in range(1, len(srt) + 1):
        tot += srt[n - 1]
        lv = (tot - want) / n
        if lv >= max(srt[n] if n < len(srt) else 0.5, 0.5) - 1e-9:
            level = lv
            break
    for k in ks:
        if lens[k] > level:
            out[k][3] = round(max(0.5, level), 3)
            gave += lens[k] - float(out[k][3])       # what the slot really gave (its length is rounded to 1 ms)
    diff = want - gave                               # to the millisecond: the voice keeps its clock
    if abs(diff) > 0.0005:
        for k in sorted(ks, key=lambda k_: -float(out[k_][3])):
            cur = float(out[k][3])
            nv = round(cur - diff, 3)
            if nv >= 0.5:
                out[k][3] = nv
                gave += cur - nv
                break
    return gave


END_STILL = HOLD + 0.5          # f3_holds: the film's closing picture may be a still up to this long, never a hold


def _end_not_still(out: list, job: Path, src, log) -> list:
    """f3_holds (FRONTIER_HOLD_END): the film never ENDS on one still held (q7c: its last 37.2 s were one AI picture —
    the era gate had given it the seconds of the 5 closing pictures it took out). The closing run of one picture longer
    than END_STILL keeps END_STILL s; the rest goes to an unused shot of the closing words (the film ends on footage),
    else to the film's unused pictures (each <= HOLD). A composition / scene / shot at the end is left as it is."""
    if not out or out[-1][0] != "photo" or out[-1][2]:
        return out
    out = [list(e) for e in out]
    j = len(out) - 1
    i = j
    while i - 1 >= 0 and src(out[i - 1]) == src(out[j]):
        i -= 1
    run = sum(float(out[k][3]) for k in range(i, j + 1))
    if run <= END_STILL + 0.05:
        return out
    need = round(run - END_STILL, 3)
    total = sum(float(e[3]) for e in out)
    at = total - need
    ic = _Intercuts(job, [tuple(e) for e in out])
    fill, a = [], 0.0
    while need - a >= 0.6:                           # footage first: unused shots of the closing words (then wider)
        got = ic.take(at + a, min(CAP, need - a), min_s=1.0, pictures=False) or \
            ic.take(at + a, min(CAP, need - a), min_s=1.0, pictures=False, wide=True)
        if not got or float(got[2]) < 0.6:
            break
        fill.append((got[0], got[1], False, round(float(got[2]), 3)))
        a += float(got[2])
    if need - a >= 0.6:
        on = {str(e[1]) for e in out} | {str(x[1]) for x in fill}
        sp = _spare_from(ic, job, on, at + a, need - a)
        fill += sp
        a += sum(float(x[3]) for x in sp)
    if need - a >= 0.8:                              # what the spares did not cover: the film's verified pictures
        try:
            sp = [tuple(f_) for f_ in pool_fill(job, [tuple(e) for e in out] + fill, at + a, need - a)]
        except Exception:                                        # noqa: BLE001 - what the spares gave
            sp = []
        fill += sp
        a += sum(float(x[3]) for x in sp)
    if not fill:
        log(f"  hold cap (XEDIT): the film ends on {Path(str(out[j][1])).name} held {run:.1f} s — nothing unused to "
            f"end on")
        return out
    a = round(min(a, need), 3)
    if 0.01 < need - a < 0.6:                        # a sliver: the last new picture runs it
        k_, p_, l_, s_ = fill[-1]
        fill[-1] = (k_, p_, l_, round(float(s_) + need - a, 3))
        a = need
    g = a - _give_from_run(out, i, j, a, True)       # its longest piece first
    while g > 0.0005 and fill:                       # the voice keeps its clock: what the run could not give is not added
        k_, p_, l_, s_ = fill[-1]
        if float(s_) - g >= 0.6:
            fill[-1] = (k_, p_, l_, round(float(s_) - g, 3))
            g = 0.0
        else:
            g -= float(s_)
            fill.pop()
    if g < -0.01:                                    # a dropped piece was longer: the run takes that back
        out[j] = [out[j][0], out[j][1], out[j][2], round(float(out[j][3]) - g, 3)]
    if not fill:
        return out
    from xedit import footfix as FF
    for k_, p_, _l, s_ in fill:
        if k_ == "video":
            try:
                FF.register_footage(job, p_, _mdur(p_) or float(s_))
            except Exception:                                    # noqa: BLE001 - footfix measures it again later
                pass
    left_ = sum(float(out[k][3]) for k in range(i, j + 1))
    if left_ <= END_STILL + 0.05:
        log(f"  hold cap (XEDIT): the film no longer ends on {Path(str(out[j][1])).name} held {run:.1f} s — "
            + ", ".join(f"{Path(str(x[1])).name} {float(x[3]):.1f} s" for x in fill))
    else:                                            # the unused material covered only part of it: say what is left
        log(f"  hold cap (XEDIT): the closing still {Path(str(out[j][1])).name} still holds {left_:.1f} s (was "
            f"{run:.1f} s; nothing more unused) before " +
            ", ".join(f"{Path(str(x[1])).name} {float(x[3]):.1f} s" for x in fill))
    return out + [list(x) for x in fill]


def era_scan(job: Path, log=print) -> dict:
    """R8 ERA GATE, EARLY (stage 2/3, once the footage is known — v8 ran it only in stage 4 and the timeline had
    nothing left: one shot held 48 s): every downloaded clip (youtube/clips.json) and every verified still
    (real_stills.json, xedit/sentence_stills.json) is looked at once against the story's era; a modern one (unless its
    own sentence is about the present) or a presenter / vlogger shot is taken out of those lists BEFORE the timeline
    is planned (the lists' full versions are kept as *.pre_era.json), so the top-up designs compositions for the
    stretches they leave. {path: reason} of what was taken out (xedit/era_banned.json)."""
    import sys as _sys
    from xedit import framegate as FG
    mv = _sys.modules.get("make_video")
    job = Path(job)
    bf = job / "xedit" / "era_banned.json"
    if mv is None or not hasattr(mv, "claude_vision"):
        return {}
    era = ""
    try:
        pl = json.loads((job / "xedit" / "plan.json").read_text(encoding="utf-8"))
        era = str(((pl.get("palette") or {}).get("analysis") or {}).get("era") or "")
    except (OSError, ValueError):
        pass
    if not era or re.search(r"\b20[12]\d\b", era):
        return {}
    era = f"{era} ({_title_of(job)})"
    _sents, people = FG.job_context(job)
    try:
        needs = {int(n.get("w", -1)): str(n.get("text") or "") + " " + str(n.get("subject") or "")
                 for n in json.loads((job / "youtube" / "needs.json").read_text(encoding="utf-8")) if isinstance(n, dict)}
    except (OSError, ValueError):
        needs = {}
    lists = {"youtube/clips.json": "video", "real_stills.json": "photo", "xedit/sentence_stills.json": "photo"}
    rows_of, items, flat_more = {}, [], {}
    import tempfile
    with tempfile.TemporaryDirectory(prefix="erascan_") as td:
        for name, kind in lists.items():
            f = job / name
            full = f.with_suffix(".pre_era.json")
            src = full if full.exists() else f
            try:
                rows = json.loads(src.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(rows, list):
                continue
            rows_of[name] = rows
            for k, r in enumerate(rows):
                pth = str((r or {}).get("path") or "")
                if not pth or not Path(pth).exists():
                    continue
                if kind == "photo":
                    items.append(((name, k), Path(pth)))
                    continue
                o = Path(td) / f"{len(items):03d}.jpg"
                d = float(r.get("dur") or _mdur(pth) or 2.0)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * 0.4:.2f}", "-i", pth, "-frames:v", "1",
                                "-vf", "scale=640:-2", "-q:v", "3", str(o)], capture_output=True, timeout=60)
                if o.exists():
                    items.append(((name, k), o))
                    o7 = Path(td) / f"{len(items):03d}_70.jpg"      # R9: a second moment for the drama / era look
                    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * 0.7:.2f}", "-i", pth, "-frames:v",
                                    "1", "-vf", "scale=640:-2", "-q:v", "3", str(o7)], capture_output=True, timeout=60)
                    if o7.exists():
                        items.append(((name, k, "b"), o7))
                    extra = []                        # the flat check looks at 3 moments of a clip (v8f: a shot
                    for q, fr_ in enumerate((0.15, 0.7, 0.9)):   # dark for 4 of its 5 s passed on one frame)
                        o2 = Path(td) / f"{len(items):03d}_{q}.jpg"
                        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * fr_:.2f}", "-i", pth, "-frames:v",
                                        "1", "-vf", "scale=320:-2", "-q:v", "4", str(o2)], capture_output=True, timeout=60)
                        if o2.exists():
                            extra.append(o2)
                    flat_more[(name, k)] = extra
        with FG.pic_cache(job / "xedit" / "era_pics_early.json", "early"):   # f3_holds: once per job, this stage's
            looks = FG.era_look(mv, items, era, log, people)
        flat = {}
        for key, img in items:                       # R8: a clip / still that is mostly flat (a near-black shot) is
            try:                                     # an empty frame on screen (v8: 4 s of dark footage at 1:27)
                fl = [FG.is_empty(x) for x in [img] + list(flat_more.get(key) or [])]
                if sum(fl) >= max(1, (len(fl) + 1) // 2):
                    flat[key] = True
            except Exception:                        # noqa: BLE001
                pass
    banned = {}
    for name, rows in rows_of.items():
        kind = lists[name]
        keep = []
        for k, r in enumerate(rows):
            meta = f"{(r or {}).get('title') or ''} {(r or {}).get('channel') or ''}"
            if kind == "video" and meta.strip():
                try:                                 # R9: the clip's own title / channel first (HBO, series, trailer,
                    import youtube as _yt            # re-enactment, urbex, drone, tour)
                    if _yt._not_period({"title": (r or {}).get("title"), "channel": (r or {}).get("channel")},
                                       " ".join(needs.values()).lower()):
                        banned[str(r.get("path"))] = f"its source is a dramatisation or today's footage ('{meta[:60]}')"
                        _ERA_BANNED.add(str(r.get("path")))
                        continue
                except Exception:                    # noqa: BLE001
                    pass
            if flat.get((name, k)):
                banned[str(r.get("path"))] = "too dark / flat to read (an empty frame on screen)"
                _ERA_BANNED.add(str(r.get("path")))
                continue
            lk = looks.get((name, k))
            lk2 = looks.get((name, k, "b"))
            if lk2 and (lk2[0] or lk2[2]) and not (lk and (lk[0] or lk[2])):
                lk = lk2                              # the second moment saw what the first did not
            if lk:
                modern, what, pres = lk
                pres = pres and kind == "video"
                said = needs.get(int((r or {}).get("w", -1)), "")
                if FG.era_out(lk, kind, said, FG.own_kind(str(r.get("path")), job) if FG.own_on() else ""):
                    banned[str(r.get("path"))] = ("a presenter: " if pres else "") + what
                    _ERA_BANNED.add(str(r.get("path")))
                    continue
            keep.append(r)
        if len(keep) != len(rows):
            f = job / name
            full = f.with_suffix(".pre_era.json")
            if not full.exists():
                full.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
            f.write_text(json.dumps(keep, indent=1, ensure_ascii=False), encoding="utf-8")
    (job / "xedit").mkdir(exist_ok=True)
    bf.write_text(json.dumps(banned, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"  era gate (XEDIT, before the timeline): {len(banned)} of {len(items)} clips / stills out — " +
        "; ".join(f"{Path(p_).name}: {w[:50]}" for p_, w in list(banned.items())[:6]))
    return banned


_DH: dict = {}                  # S4P-7: footfix.file_key -> dhash of a shot's frame at 40 % (320 px), this process


def _no_repeat_pass(plan: list, job: Path, log) -> list:
    """R9: a photo / shot whose PICTURE (64-bit difference hash, <= 6 bits apart) already appeared in an earlier,
    non-adjacent slot is swapped for an unused era-checked picture of the film (the same seconds), else its seconds go
    to the picture before it."""
    from xedit import framegate as FG
    import tempfile
    out = [list(e) for e in plan]
    seen, n_swap, n_drop = [], 0, 0
    # pictures found to repeat an earlier one are never offered again as a swap: without this a repeat P was swapped
    # for a spare F that repeated something too, F's swap offered P again (no longer on the timeline) and the pass
    # went P -> F -> P ... for ever (10-23 bench: stage4.plan 50+ min, all CPU, no log line). The swap cap ends the
    # pass whatever the switches (FRONTIER_NOREP_GUARD=0 included)
    dups, max_swaps = set(), 3 * len(out) + 10
    gap_on, gap_files = _gap_on(), []          # gap fill: [(photo file, slot)] shown so far — one file once
    n_kept = 0                                 # gap fill: repeats kept (their seconds would have made a long hold)
    fast = _on("NOREP_FAST")
    FF = _ff()
    with tempfile.TemporaryDirectory(prefix="norep_") as td:
        def grab_hash(f, o):
            d = _mdur(f) or 2.0
            FF.count("grab")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * 0.4:.2f}", "-i", f, "-frames:v", "1",
                            "-vf", "scale=320:-2", str(o)], capture_output=True, timeout=60)
            return FG._dhash(o) if o.exists() else None

        pre_jpg = {}

        def hash_of(e, k):
            f = str(e[1])
            if e[0] == "photo":
                return FG._dhash(f)
            o = Path(td) / f"h{k:03d}.jpg"
            if fast:
                key = FF.file_key(f)
                if key is not None and key in _DH:
                    if key in pre_jpg:                   # the loop's own frame file too, as if it had grabbed it (a
                        try:                             # later grab at this slot that fails reads it, as before)
                            import shutil
                            shutil.copyfile(pre_jpg[key], o)
                        except OSError:
                            pass
                    return _DH[key]
            return grab_hash(f, o)

        if fast:                                     # S4P-7: every shot's frame at 40 % + its dhash, side by side
            vids = list(dict.fromkeys(str(e[1]) for e in out if e[0] == "video"
                                      and "/soundbites/" not in str(e[1]).replace("\\", "/")))

            def pre(jf):
                j, f = jf
                key = FF.file_key(f)
                if key is None or key in _DH:
                    return
                o = Path(td) / f"p{j:04d}.jpg"
                h = grab_hash(f, o)
                if h is not None:                    # a frame that could not be made is tried again in the loop
                    _DH[key] = h
                    pre_jpg[key] = o
            _prefetch(pre, list(enumerate(vids)))
        t = 0.0
        k = 0
        guard = _on("NOREP_GUARD")
        states, tried, looped, n_guard = set(), [], False, 0     # this slot's states / pictures found repeats
        while k < len(out):
            e = out[k]
            if e[0] in ("photo", "video") and "/soundbites/" not in str(e[1]).replace("\\", "/"):
                try:
                    h = hash_of(e, k)
                except Exception:                                # noqa: BLE001
                    h = None
                src = FG._root(Path(str(e[1])).name)
                dup = h is not None and any(bin(h ^ h2).count("1") <= 6 and s2 != src and k - k2 > 1
                                            for h2, s2, k2 in seen)
                if not dup and gap_on and e[0] == "photo":
                    # gap fill: the SAME photo file in two slots apart is a repeat too (its own root exempted it: the
                    # q7mb plan kept one photo in 8 slots, 109 s)
                    goes_on = k > 0 and out[k - 1][0] == "photo" and str(out[k - 1][1]) == str(e[1])
                    dup = not goes_on and any(f2 == str(e[1]) for f2, _k2 in gap_files)
                if dup:
                    dups.add(str(e[1]))
                    # 10-23 GUARD (FRONTIER_NOREP_GUARD, default on; the base1 bench hung here 40+ min): a spare that
                    # is a repeat too was swapped for the next spare, and the one before came back — X, Y, X, Y for
                    # ever. The loop is a pure function of the timeline from this slot on, so a state seen twice at
                    # one slot is that endless circle, never anything else: only then are the pictures this slot found
                    # repeats left out of its spares (every run that ended before 10-23 ends the same way now). With
                    # `dups` left out of every swap (avoid=, below), a slot's state cannot come back: the guard is the
                    # second lock, never what ends the pass.
                    if guard:
                        if str(e[1]) not in tried:
                            tried.append(str(e[1]))
                        st_ = tuple(tuple(x) for x in out[k:])
                        if st_ in states and not looped:
                            looped, n_guard = True, n_guard + 1
                        states.add(st_)
                    gone = [("x", p_, False, 0) for p_ in tried if not any(str(x[1]) == p_ for x in out)] \
                        if looped else []
                    fill = (_spare_pictures(job, [tuple(x) for x in out] + gone, t, float(e[3]), avoid=dups)
                            if n_swap < max_swaps else [])
                    if fill and abs(sum(float(f_[3]) for f_ in fill) - float(e[3])) < 0.05:
                        out[k:k + 1] = [list(f_) for f_ in fill]
                        n_swap += 1
                        continue                                # the new pictures are looked at in turn
                    if k > 0:
                        secs_ = float(e[3])
                        b_ = 0.0
                        if gap_on:
                            # gap fill: the seconds go where they keep every still within HOLD and every shot /
                            # scene within CAP — the picture before, then the one after; then up to CAP for a still
                            # too; when even that cannot take them the repeat stays (counted): a still held 20 s is a
                            # frozen frame, worse than one picture seen again (review 10-24: q7mb's drops made 20-s
                            # stills). The old way (all to the one before) with FRONTIER_GAP_FILL_NEW=0.
                            def _room(x, cap_):
                                return max(0.0, (cap_ if x[0] == "photo" else CAP) - float(x[3]))
                            nxt_ = out[k + 1] if k + 1 < len(out) else None
                            a_ = min(secs_, _room(out[k - 1], HOLD))
                            b_ = min(secs_ - a_, _room(nxt_, HOLD)) if nxt_ else 0.0
                            a2_ = min(secs_ - a_ - b_, max(0.0, _room(out[k - 1], CAP) - a_))
                            b2_ = min(secs_ - a_ - b_ - a2_, max(0.0, _room(nxt_, CAP) - b_)) if nxt_ else 0.0
                            if a_ + b_ + a2_ + b2_ < secs_ - 0.05:
                                n_kept += 1
                                if h is not None:
                                    seen.append((h, src, k))
                                if e[0] == "photo":
                                    gap_files.append((str(e[1]), k))
                                t += float(e[3])
                                k += 1
                                states, tried, looped = set(), [], False
                                continue
                            b_ += b2_
                            if b_ > 0:
                                out[k + 1][3] = round(float(out[k + 1][3]) + b_, 3)
                        out[k - 1][3] = round(float(out[k - 1][3]) + secs_ - b_, 3)
                    del out[k]
                    n_drop += 1
                    states, tried, looped = set(), [], False
                    continue
                if h is not None:
                    seen.append((h, src, k))
                if gap_on and e[0] == "photo":
                    gap_files.append((str(e[1]), k))
            t += float(e[3])
            k += 1
            states, tried, looped = set(), [], False
    if n_swap or n_drop or n_kept:
        log(f"  no repeats (XEDIT, last pass): {n_swap} repeated picture(s) swapped for unused ones, {n_drop} taken out"
            + (f", {n_kept} kept (the pictures beside them cannot take their seconds within HOLD / CAP)"
               if n_kept else ""))
    if n_guard:
        log(f"  no repeats (XEDIT, last pass): {n_guard} slot(s) went round the same spare pictures (each a repeat "
            f"too) — their repeats left out of the spares there (before 10-23 this pass never ended)")
    return [tuple(e) for e in out]


def _spare_pictures(job: Path, plan: list, at: float, need: float, avoid=()) -> list:
    """Pictures for `need` seconds that the timeline does not show yet: unused clips (<= their footage, CAP) and
    verified stills (<= HOLD) of the film, nearest in story time to `at`, never era-banned or a repeat (R8: when the
    words' own material runs out, the film's other material rather than a hold). `avoid`: paths never to offer
    (pictures already found to repeat another)."""
    on = {str(e[1]) for e in plan} | {str(a) for a in avoid}
    try:
        ic = _Intercuts(Path(job), [tuple(e) for e in plan])
    except Exception:                                            # noqa: BLE001
        return []
    if _era_every():                     # f3_holds: era-admitted (a story of today, or a film the gate never ran on,
        adm = _admit_safe([str(p_) for _ts, p_, _d in ic.clips if str(p_) not in on] +   # had NO spares at all:
                          [str(p_) for _ts, p_ in ic.pics if str(p_) not in on], job)   # none was in _ERA_OK)

        def ok_c(p_):
            return p_ in adm

        def ok_p(p_):
            return p_ in adm
    else:
        def ok_c(p_):
            return p_ in _ERA_OK

        def ok_p(p_):
            return p_ in _ERA_OK or _gap_fill(p_)
    cand = [(abs(ts - at), "video", str(p_), min(float(d_), CAP)) for ts, p_, d_ in ic.clips
            if str(p_) not in on and ok_c(str(p_)) and float(d_) >= 1.2]
    cand += [(abs(ts - at) + 1.0, "photo", str(p_), HOLD) for ts, p_ in ic.pics
             if str(p_) not in on and ok_p(str(p_))
             and not any(_same(str(p_), u) for u in on if u.endswith((".jpg", ".png")))]
    out, got = [], 0.0
    for _d, kind, p_, cap in sorted(cand):
        if got >= need - 0.05:
            break
        g = round(min(cap, need - got), 3)
        if g < 0.6:
            break
        out.append((kind, p_, False, g))
        on.add(p_)
        got += g
    return out


def _title_of(job: Path) -> str:
    try:
        return (Path(job) / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        return ""


def pace2(plan: list, job: Path, log=print, lead_holds: dict = None, hook_s: float = None) -> tuple:
    """(plan, lead_holds): photos on their own words, held scenes -> real photos, every still <= 2.5 s, no visual over
    CAP s (maps included), exposure fixed, no picture shown twice, unique file names; lead_holds (slot index ->
    seconds a scene holds its first frame) follows the slots' new indices. S4P-1: every step below is timed as
    stage4.plan.<step> (FRONTIER_PLAN_TIMERS) and what it ran is counted (_plan_counts)."""
    t_0, FF = time.time(), _ff()
    try:
        from xedit import framegate as _FG
        e_0 = dict(_FG.ERA_STATS)
    except Exception:                                            # noqa: BLE001
        e_0 = {}
    with FF._COUNT_LOCK:
        c_0 = dict(FF.COUNTS)
    with _ptimer(job, "on_words"):
        plan0 = _on_words(plan, Path(job), log)
    try:                              # R11: no thumbnail in a white / flat border
        with _ptimer(job, "unpad"):
            plan0 = _unpad(plan0, Path(job), log)
    except Exception as e:                                       # noqa: BLE001 - the pictures as they are
        log(f"  flat border (XEDIT): skipped — {type(e).__name__}: {str(e)[:120]}")
    with _ptimer(job, "trim_holds"):
        plan1, holds1, _m1 = _trim_holds(plan0, Path(job), log, dict(lead_holds or {}))
    with _ptimer(job, "split"):
        plan2, imap2 = _split(plan1, Path(job), log, hook_s)
    holds2 = {str(imap2.get(int(k), int(k))): v for k, v in holds1.items()}
    try:
        with _ptimer(job, "fill_sentences"):
            fill_sentences(plan2, Path(job), log)
    except Exception as e:                                       # noqa: BLE001 - the pictures we have
        log(f"  sentence pictures (XEDIT): skipped — {type(e).__name__}: {str(e)[:120]}")
    held_paths = {str(plan2[int(k)][1]): v for k, v in holds2.items() if int(k) < len(plan2)}
    try:                              # no repeats first: a dropped shot's seconds are then cut up by the cap
        with _ptimer(job, "dedupe1"):
            plan2 = _dedupe(plan2, Path(job), log)
    except Exception as e:                                       # noqa: BLE001
        log(f"  no repeats (XEDIT): skipped — {type(e).__name__}: {str(e)[:120]}")
    try:                              # R8: no modern people / presenters in a story of the past
        with _ptimer(job, "era"):
            plan2 = _era_gate(plan2, Path(job), log)
    except Exception as e:                                       # noqa: BLE001 - the pictures as picked
        log(f"  era gate (XEDIT): skipped — {type(e).__name__}: {str(e)[:120]}")
    holds2 = {str(i): held_paths[str(e[1])] for i, e in enumerate(plan2) if str(e[1]) in held_paths}
    with _ptimer(job, "cap1"):
        plan3, holds3, _m3 = _cap(_rebalance(plan2, Path(job), log), Path(job), log, holds2)
    try:
        with _ptimer(job, "fix_clips"):
            plan4 = _fix_clips(plan3, Path(job), log)
    except Exception as e:                                       # noqa: BLE001 - the shots as cut
        log(f"  footage last look (XEDIT): skipped — {type(e).__name__}: {str(e)[:120]}")
        plan4 = plan3
    try:                              # and once more over the intercuts the cap brought in; what a drop
        with _ptimer(job, "dedupe2"):
            plan5 = _dedupe(plan4, Path(job), log)               # lengthened is cut up again
        if len(plan5) != len(plan4):
            hp = {str(plan4[int(k)][1]): v for k, v in holds3.items() if int(k) < len(plan4)}
            h5 = {str(i): hp[str(e[1])] for i, e in enumerate(plan5) if str(e[1]) in hp}
            with _ptimer(job, "cap2"):
                plan5, holds3, _m5 = _cap(_rebalance(plan5, Path(job), log), Path(job), log, h5)
    except Exception as e:                                       # noqa: BLE001
        log(f"  no repeats (XEDIT): skipped — {type(e).__name__}: {str(e)[:120]}")
        plan5 = plan4
    try:                              # R8: one source on screen at most 5 s (a sound-up 6 s) — a last pass
        with _ptimer(job, "hold_cap"):
            plan5 = _hold_cap(plan5, Path(job), log)
    except Exception as e:                                       # noqa: BLE001
        log(f"  hold cap (XEDIT): skipped — {type(e).__name__}: {str(e)[:120]}")
    try:                              # R9: one appearance per picture per video (v8: the bus photo 3x)
        with _ptimer(job, "no_repeat"):
            plan5 = _no_repeat_pass(plan5, Path(job), log)
    except Exception as e:                                       # noqa: BLE001
        log(f"  no repeats (XEDIT, last pass): skipped — {type(e).__name__}: {str(e)[:120]}")
    try:                              # R11: the cut checked + repaired before it is rendered (xedit/audit.py)
        from xedit import audit as _AU
        hp_ = {str(plan5[int(k)][1]): v for k, v in (holds3 or {}).items() if int(k) < len(plan5)}
        with _ptimer(job, "audit"):
            plan5, _rep = _AU.audit(plan5, Path(job), log)
        holds3 = {str(i): hp_[str(e[1])] for i, e in enumerate(plan5) if str(e[1]) in hp_}   # (it may insert photos)
    except Exception as e:                                       # noqa: BLE001 - the cut as paced
        log(f"  timeline audit (XEDIT): skipped — {type(e).__name__}: {str(e)[:120]}")
    with _ptimer(job, "report"):
        _pace_report(plan5, Path(job), log)
    try:
        with _ptimer(job, "retime"):
            _retime_marks(plan5, Path(job), log)
    except Exception as e:                                       # noqa: BLE001 - the marks as planned
        log(f"  sfx marks (XEDIT): not re-timed — {type(e).__name__}: {str(e)[:100]}")
    with _ptimer(job, "unique_names"):
        res = _unique_names(plan5, Path(job))
    if _on("PLAN_TIMERS"):
        try:
            _plan_counts(job, c_0, e_0, t_0, log)
        except Exception:                                        # noqa: BLE001 - counting never stops a plan
            pass
    return res, holds3


def _retime_marks(plan: list, job: Path, log) -> int:
    """R6 SFX: a composition's cues (job/sound_marks.json, "xedit K beat") land where the composition really plays on
    the finished timeline — the scenes around soundbites move (v6: the PAGES marker's brush cue 5 s off its picture)."""
    f = Path(job) / "sound_marks.json"
    try:
        marks = json.loads(f.read_text(encoding="utf-8"))
        xp = json.loads((Path(job) / "xedit" / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    import re as _re
    planned = {int(c["k"]): float(c["t0"]) for c in xp.get("compositions") or []}
    actual, t = {}, 0.0
    for e in plan:
        m = _re.match(r"xedit_(\d\d)_", Path(str(e[1])).name)
        if m and e[0] == "motion" and int(m.group(1)) not in actual and "_mv" not in Path(str(e[1])).name:
            actual[int(m.group(1))] = t
        t += float(e[3])
    moved, keep = 0, []
    for mk in marks:
        m = _re.match(r"xedit (\d+) ", str(mk.get("why") or ""))
        if str(mk.get("src") or "") == "xedit" and m:
            k = int(m.group(1))
            if k not in actual:                  # the composition is not on the timeline: its cues go too
                moved += 1
                continue
            d = actual[k] - planned.get(k, actual[k])
            if abs(d) > 0.02:
                mk["t"] = round(float(mk["t"]) + d, 3)
                moved += 1
        keep.append(mk)
    if moved:
        f.write_text(json.dumps(keep, indent=1, ensure_ascii=False), encoding="utf-8")
        log(f"  sfx marks (XEDIT): {moved} composition cue(s) re-timed / removed to where the compositions play")
    return moved


def _pace_report(plan: list, job: Path, log) -> dict:
    """The pace gate's numbers, maps and scenes counted like any other visual: the longest visual, the visuals over
    CAP s, the cut count and the average shot — written to xedit/pace.json and logged."""
    rows, t = [], 0.0
    for e in plan:
        rows.append((round(t, 2), e[0], Path(str(e[1])).name, round(float(e[3]), 2)))
        t += float(e[3])
    import re as _re
    designed = [r for r in rows if r[1] == "motion" and _re.match(r"xedit_\d\d_", r[2])]
    rows_h = [r for r in rows if r not in designed]
    longest = max(rows_h, key=lambda r: r[3]) if rows_h else (0, "", "", 0)
    over = [r for r in rows_h if r[3] > CAP + 0.05]
    rep = {"visuals": len(rows), "seconds": round(t, 2), "avg_s": round(t / max(1, len(rows)), 2),
           "longest": {"t": longest[0], "kind": longest[1], "name": longest[2], "s": longest[3]},
           "over_cap": [{"t": r[0], "kind": r[1], "name": r[2], "s": r[3]} for r in over],
           "designed_compositions": [{"t": r[0], "name": r[2], "s": r[3]} for r in designed]}
    try:
        (Path(job) / "xedit" / "pace.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    except OSError:
        pass
    log(f"  pace gate (XEDIT): {len(rows)} visuals, avg {rep['avg_s']} s, longest {longest[3]} s ({longest[1]} "
        f"{longest[2]} at {longest[0]} s; designed XEDIT compositions apart: "
        f"{', '.join(f'{r[2][:24]} {r[3]} s' for r in designed) or 'none'}), over {CAP:g} s: {len(over)}" +
        (" — " + ", ".join(f"{r[2]} {r[3]} s" for r in over) if over else ""))
    return rep


def pace(plan: list, job: Path, log=print, hook_s: float = None) -> list:
    return pace2(plan, job, log, {}, hook_s)[0]


def _split(plan: list, job: Path, log=print, hook_s: float = None) -> tuple:
    job = Path(job)
    hook = float(hook_s if hook_s is not None else _hook_s(job))
    pool = _pool(job)
    shown = [str(e[1]) for e in plan if e[0] in ("photo", "video") and str(e[1]).lower().endswith((".jpg", ".jpeg",
                                                                                                  ".png", ".webp"))]
    spare = [(t, p) for t, p in pool if not any(_same(p, s_) for s_ in shown)]
    # how many sub-shots every still needs, and a fair share of the unused pictures for each (nearest first) —
    # the hook must not eat them all (run 4 test: the last 12 s still had nothing left)
    t, need = 0.0, []
    for i, e in enumerate(plan):
        if e[0] == "photo" and e[1]:
            lim = HOLD_HOOK if t < hook else HOLD
            need.append((i, t, max(1, int(math.ceil(float(e[3]) / lim))), lim))
        t += float(e[3])
    alloc = {i: [] for i, *_ in need}
    subj = {i: _subject(plan[i][1]) for i, *_ in need}
    while spare:
        best = None
        for i, ti, n_i, _l in need:
            if len(alloc[i]) >= max(0, (n_i - 1 + 1) // 2):
                continue
            for j, (ts, p) in enumerate(spare):
                if _subject(p) != subj[i]:                       # only another picture of the SAME subject (run-5 test:
                    continue                                     # Bush photos landed on "a Soviet pilot named Belenko")
                d = abs(ts - ti) if ts >= 0 else 1e5
                if best is None or d < best[0]:
                    best = (d, i, j)
        if best is None:
            break
        _d, i, j = best
        alloc[i].append(spare.pop(j)[1])
    used, out, t = [], [], 0.0
    split = swapped = 0

    def was_used(p: str) -> bool:
        return any(_same(p, u) for u in used)

    lim_of = {i: l for i, _t, _n, l in need}
    imap = {}
    for i, e in enumerate(plan):
        kind, path, leak, dur = e[0], str(e[1]), e[2], float(e[3])
        imap[i] = len(out)
        if kind != "photo" or not path:
            out.append(tuple(e))
            t += dur
            continue
        mine = [p for p in alloc.get(i, []) if not was_used(p)]
        later = {str(x[1]) for x in plan[i + 1:] if x[0] == "photo"}   # pictures later slots already hold

        def fresh(c: str) -> bool:
            return c not in used and c not in later and not was_used(c)

        def own_crops(p_: str) -> list:                          # detail crops; a small source at the relaxed width
            return [c for mw in (MIN_CROP_W, 480) for c in crops(p_, job, min_w=mw) if fresh(c)]
        if was_used(path):                                       # shown before: an unused picture, else a crop of it
            alt = mine.pop(0) if mine else next(iter(own_crops(path)), None)
            if alt:
                path = alt
                swapped += 1
        limit = lim_of.get(i, HOLD)
        n = int(math.ceil(dur / limit))
        shots = [path]
        if n > 1:
            extra = []
            # the pictures of the sentences spoken DURING this slot (a 6 s slot spans two sentences), then the same
            # subject's other pictures, then detail crops — never a picture a later slot shows
            during = [p_ for ts, p_ in pool if ts >= 0 and t + 0.3 < ts <= t + dur - 0.8 and fresh(p_)]
            for c in during + mine + own_crops(path):
                if fresh(c) and not any(_same(c, x) for x in [path] + extra):
                    extra.append(c)
            shots += extra[:n - 1]                               # never the same picture twice in a row: a subject
            #                                                      with too few pictures keeps fewer, longer shots
        part = dur / len(shots)
        for j, p in enumerate(shots):
            used.append(p)
            out.append((kind, p, leak if j == 0 else False, round(part, 3)))
        if len(shots) > 1:
            split += 1
        t += dur
    longest = max([float(e[3]) for e in out if e[0] == "photo"] or [0])
    log(f"  stills pace (XEDIT): {split} long still(s) cut into sub-shots, {swapped} repeated photo(s) swapped; "
        f"longest still {longest:.1f} s (hook <= {HOLD_HOOK} s to {hook:.0f} s, then <= {HOLD} s)")
    return out, imap
