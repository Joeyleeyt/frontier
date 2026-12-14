"""xedit/framegate.py — HARD frame gates (R8, the lead's review of v7: "text on black / flat colour is the worst",
empty frames, frame 0 not a picture, holds over 5 s, modern people in a 1986 story).

Numpy first, macOS Vision text boxes second (xedit/tools/textbox, ~0.05 s a frame), Claude only for the era look:

  ground(img)            -> share of the frame that is ONE smooth ground colour family (a flat field, a grid, a
                            vignette, a blurred backdrop all count as ground; a photo, footage, a drawn object, a map
                            do not)
  verdict(img, text)     -> {"empty": ground >= 0.85, "text_on_flat": designed text with < 25 % picture,
                            "ground", "text", "picture"}  (a real page — 6+ text lines — is a picture, not a card)
  check_files(files)     -> [(file, verdict)] for stills (compositions before their render, cards); a composition's
                            stills also carry the renderer's legibility verdict (legible.json, 10-22: text off the
                            title-safe area or without contrast on its picture fails it)
  final(video, plan)     -> the suite on a finished cut: every frame at 2 fps (empty / text on flat; the subtitle
                            band is left out), frame 0 a sharp picture, holds (a source over 5 s, 6 s for a captioned
                            primary-source sound-up) from the timeline plan, and the era look on every footage slot;
                            {"pass": bool, "fails": {...}} + a markdown report.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEXTBOX = HERE / "tools" / "textbox"
EMPTY = 0.85            # >= this share of flat ground: an empty frame, whatever its colour (black, blue, grey)
PICTURE_MIN = 0.25      # designed text needs at least this much picture / illustration in the frame
SUB_BAND = 0.20         # the burned-in subtitles' band at the bottom of a finished cut (left out there)
HOLD_MAX = 5.0          # one shot / composition / photo on screen at most this long
BITE_MAX = 7.0          # a captioned primary-source sound-up: ~6 s, ending with its own sentence


def ground(img, exclude_bottom: float = 0.0, W: int = 96, H: int = 54) -> float:
    """Share of the frame that is SMOOTH ground: at 96x54 (thin grid lines, grain and blur average out) the pixels
    whose local luminance gradient is small — a flat field of any colour, its vignette and gradient, a defocused
    page, a black card, an empty sky; never a photo's texture, a drawn object's edges or a letter's outline.
    (Calibrated on v7: an empty BLUEPRINT field 0.94-1.0, a word card 0.67-0.72 + its text, footage 0.17-0.65.)"""
    import numpy as np
    from PIL import Image
    im = img if hasattr(img, "convert") else Image.open(str(img))
    im = im.convert("RGB")
    w, h = im.size
    if exclude_bottom:
        im = im.crop((0, 0, w, max(1, int(h * (1 - exclude_bottom)))))
    a = np.asarray(im.resize((W, max(4, int(H * (1 - exclude_bottom)))), Image.BILINEAR), dtype=np.float32)
    lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    gx = np.abs(np.diff(lum, axis=1, append=lum[:, -1:]))
    gy = np.abs(np.diff(lum, axis=0, append=lum[-1:, :]))
    return float(((gx + gy) < 7.0).mean())


def dark(img, exclude_bottom: float = 0.0) -> bool:
    """R9: a DARK frame — low mean luminance and low variance (a near-black shot reads as an empty frame)."""
    import numpy as np
    from PIL import Image
    im = img if hasattr(img, "convert") else Image.open(str(img))
    g = im.convert("L")
    w, h = g.size
    if exclude_bottom:
        g = g.crop((0, 0, w, max(1, int(h * (1 - exclude_bottom)))))
    a = np.asarray(g.resize((96, 54), Image.BILINEAR), dtype=np.float32)
    return float(a.mean()) < 40.0 and float(a.std()) < 25.0


def is_empty(img, exclude_bottom: float = 0.0) -> bool:
    """An empty frame: >= 85 % flat ground, or dark (R9)."""
    return ground(img, exclude_bottom) >= EMPTY or dark(img, exclude_bottom)


def sharpness(img) -> float:
    """Variance of the Laplacian of the 480 px luminance (a defocused page or an empty field is < ~40)."""
    import numpy as np
    from PIL import Image
    im = img if hasattr(img, "convert") else Image.open(str(img))
    g = np.asarray(im.convert("L").resize((480, 270), Image.BILINEAR), dtype=np.float32)
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    return float(lap.var())


def text_lines(files: list) -> dict:
    """{file: [[x, y, w, h, text], ...]} — macOS Vision text lines (fractions, origin top-left); {} without the tool."""
    out = {}
    if not TEXTBOX.exists() or not files:
        return out
    files = [str(f) for f in files]
    for i in range(0, len(files), 40):
        try:
            r = subprocess.run([str(TEXTBOX)] + files[i:i + 40], capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError):
            continue
        for ln in r.stdout.splitlines():
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            out[d.get("file")] = d.get("lines") or []
    return out


def verdict(img, lines: list, exclude_bottom: float = 0.0) -> dict:
    """The frame's ground / designed-text / picture shares and what fails."""
    g = ground(img, exclude_bottom)
    keep = [ln for ln in lines or [] if float(ln[1]) + float(ln[3]) <= 1.0 - exclude_bottom + 0.01
            and float(ln[3]) >= 0.02 and len(re.sub(r"\W", "", str(ln[4]))) >= 2]
    doc = len(keep) >= 6                                   # a real page / document: its print is the picture
    text = 0.0 if doc else min(0.9, sum(float(ln[2]) * float(ln[3]) for ln in keep))
    picture = max(0.0, 1.0 - g - text)
    dk = dark(img, exclude_bottom)
    return {"ground": round(g, 3), "text": round(text, 3), "picture": round(picture, 3), "doc": doc,
            "words": " | ".join(str(ln[4]) for ln in keep)[:80], "dark": dk,
            "empty": g >= EMPTY or dk,
            "text_on_flat": (not doc) and text >= 0.01 and picture < PICTURE_MIN}


def legible_why(files: list) -> str:
    """'' or why the composition's text is not legible — from the renderer's own report (xedit/js/core.js "legibility",
    10-22) that xedit/prestill.py writes next to the stills as legible.json: a free text (title, dateline, name,
    caption) still off the title-safe area or below edge 4.5:1 / field 3:1 contrast after its halo + soft local shadow.
    No report next to the files (cards, library previews, an older bundle): ''."""
    out = []
    for d in sorted({Path(str(f)).parent for f in files or []}):
        try:
            rows = json.loads((d / "legible.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and r.get("pass") is False:
                out.append(f"'{str(r.get('text') or r.get('id') or '')[:32]}': {r.get('why') or 'not legible'}")
    return out[0][:160] if out else ""                       # the first failing text: a re-plan prompt caps [WHY]


def check_files(files: list, exclude_bottom: float = 0.0) -> list:
    """[(file, verdict)] for stills (a composition's gate frames, a card's frames). A composition's stills from
    xedit/prestill.py also carry its legibility verdict ("illegible": why, or '')."""
    tl = text_lines(files)
    lw = legible_why(files)
    return [(f, dict(verdict(f, tl.get(str(f)) or [], exclude_bottom), illegible=lw)) for f in files]


def why(v: dict) -> str:
    if v.get("empty"):
        return ("a dark, empty frame" if v.get("dark") else f"an empty frame ({int(v['ground'] * 100)} % flat ground)")
    if v.get("text_on_flat"):
        return (f"text on a flat ground ('{v.get('words', '')[:40]}': {int(v['picture'] * 100)} % picture, "
                f"{int(v['ground'] * 100)} % ground)")
    if v.get("illegible"):                     # 10-22: Robin, "there must be contrast" — re-planned / dropped before drawing
        return f"text not legible — {v['illegible']} (needs a calmer, darker picture behind the words)"
    return ""


def frames(video: Path, out_dir: Path, fps: float = 2.0) -> list:
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf", f"fps={fps},scale=480:-2", "-q:v", "3",
                    str(out_dir / "f_%05d.jpg")], capture_output=True, timeout=1800)
    return sorted(out_dir.glob("f_*.jpg"))


def _spans(ts: list, step: float) -> list:
    out = []
    for t in sorted(ts):
        if out and t - out[-1][1] <= step + 1e-6:
            out[-1][1] = t
        else:
            out.append([t, t])
    return [[round(a, 1), round(b + step, 1)] for a, b in out]


def _root(name: str) -> str:
    """A timeline piece's source: 'xedit_13_number_003933_004933_mv0_x4.00_g.mp4' -> 'xedit_13_number'."""
    s = Path(name).stem
    s = re.sub(r"(_\d{6}_\d{6})(_p)?(_mv\d+)?(_x[\d.]+)?(_g)?$", "", s)
    s = re.sub(r"_(fix|[0-9a-f]{6}_fix)$", "", s)
    return s


def holds(plan: list) -> list:
    """[(start, seconds, source, cap)] — consecutive timeline slots of one source (its pieces, punch-ins, slowed
    moves) longer than the cap: 5 s, a primary-source sound-up 6 s."""
    out, t, run = [], 0.0, None
    for e in plan:
        name, dur = Path(str(e[1])).name, float(e[3])
        src = _root(name)
        if run and run[2] == src:
            run[1] += dur
        else:
            if run:
                out.append(run)
            run = [t, dur, src, "/soundbites/" in str(e[1]).replace("\\", "/") or src.startswith("quote_")]
        t += dur
    if run:
        out.append(run)
    return [(round(a, 2), round(d, 2), s, BITE_MAX if bite else HOLD_MAX) for a, d, s, bite in out
            if d > (BITE_MAX if bite else HOLD_MAX) + 0.05]


ERA = """These are {n} frames of FOOTAGE / PHOTOS a documentary cuts under its narration. The story takes place in
{era}; its people are {people} — a portrait of one of them (at any age, a close-up face) is how the film shows them and
is NOT modern by itself (judge the clothes, the setting, the event). For each frame, say whether it shows THE PRESENT DAY instead: people in modern clothes or caps, phones,
tourists, a modern ceremony or commemoration, modern cars or buildings, a modern HD-colour look ("modern") — or whether
it fits {era} (archive footage, period photos, old film, the place as it was; a timeless landscape or object is fine).
Say separately whether it is a PRESENTER shot: a vlogger / presenter / YouTuber talking to the camera, selfie or
fisheye framing, a face filling the frame of someone who is not part of the story ("presenter"); and whether it is
SCRIPTED DRAMA — a re-enactment, a TV-series or film scene with actors (HBO "Chernobyl" and the like), staged lighting,
a cinematic recreation of a period setting — rather than real archival footage or a real photograph ("drama").
Return JSON only: {{"frames": [{{"i": 1, "modern": true|false, "presenter": true|false, "drama": true|false,
"what": "short reason"}}]}} (i = 1 for the first)."""

PRESENT_RX = re.compile(r"\b(now|today|still|remains?|currently|these days|present|nowadays|no one lives|stands empty)\b",
                        re.I)


class EraLook(tuple):
    """era_look's verdict for one picture: (modern, what, presenter) as before — `modern` is the look's modern OR drama,
    `what` starts with "DRAMA: " for drama — with the look's two raw flags kept beside it (f3_holds, 10-24):
    .modern_raw (the frame shows the present day) and .drama_raw (scripted drama / a reconstruction). A caller that
    must tell them apart reads these (era_out: Frontier's OWN reconstruction is labelled as one)."""
    modern_raw = False
    drama_raw = False

    def __new__(cls, modern, what, pres, modern_raw=False, drama_raw=False):
        o = super().__new__(cls, (modern, what, pres))
        o.modern_raw, o.drama_raw = bool(modern_raw), bool(drama_raw)
        return o

    def __getnewargs__(self):
        return tuple(self) + (self.modern_raw, self.drama_raw)


_OWN_AI = re.compile(r"^(?:[a-z0-9_]+__)?g\d{3}_ai(?:_clip)?_\d+")      # gapfill's drawn picture / clip (+ crops, copies)
_OWN_MAP = re.compile(r"^(?:[a-z0-9_]+__)?g\d{3}_map_")                # gapfill's locator still (+ crops, copies)


def own_on() -> bool:
    """FRONTIER_ERA_OWN_AI (default on; 0 = before 10-24): a picture Frontier drew itself is not 'scripted drama'."""
    return os.environ.get("FRONTIER_ERA_OWN_AI", "1").strip() != "0"


def own_kind(path, job=None) -> str:
    """'ai' — a picture Frontier DREW (gapfill's drawn pictures and clips, images/gapfill/<id>/ and clips/gapfill/<id>/;
    make_video's AI still pool, <job>/images/*.jpg), 'map' — gapfill's locator still in the film's map skin, '' — a real
    picture. A crop, a trimmed or a renamed copy (xedit/stills/...) is judged by its name, else by its original
    (xedit.stills.origin_of, with the job)."""
    p = Path(str(path))
    name = p.name
    if _OWN_MAP.match(name):
        return "map"
    if _OWN_AI.match(name):
        return "ai"
    parts = p.parts
    if len(parts) >= 2 and parts[-2] == "images" and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        return "ai"                                  # <job>/images/scene_*.jpg: generate_astrology_visuals' pool
    if job is not None and p.parent.name == "stills":
        try:
            from xedit import stills as _S
            o = _S.origin_of(str(p), Path(job))
        except Exception:                                        # noqa: BLE001 - judged by its name only
            o = str(p)
        if o != str(p):
            return own_kind(o, None)
    return ""


def era_out(lk, kind: str, said: str = "", own: str = "") -> bool:
    """THE era decision on one look (the stage-4 gate, the early scan, the finished cut): a PRESENTER shot (footage) is
    out; SCRIPTED DRAMA is out unless its words are about a re-enactment; a MODERN frame is out unless its words are
    about the present day (said = the words under it; '' = a pool picture with no words: modern / drama out).
    f3_holds (FRONTIER_ERA_OWN_AI, default on): `own` = own_kind(path). A picture Frontier drew ('ai': tagged "Visual
    reconstruction" — q7c: the stage-4 gate took 119 of them off as "DRAMA: ... labeled visual reconstruction" and their
    seconds became 16-47 s holds) is out only for showing the present day; its locator still ('map', "a stylized map
    graphic with modern digital design") for nothing. own='' or the switch off: the decision as before 10-24."""
    if not lk:
        return False
    modern, what, pres = bool(lk[0]), str(lk[1] or ""), bool(lk[2])
    pres = pres and kind == "video"
    is_d = what.startswith("DRAMA:")
    drama = is_d and not re.search(r"re-?enact|dramati", said or "", re.I)
    mod = modern and not is_d                        # as before: a DRAMA verdict is judged as drama only
    if own and own_on():
        if own == "map":
            return False
        drama = False
        mr = getattr(lk, "modern_raw", None)         # an EraLook knows whether the frame was modern too
        if mr is not None:
            mod = bool(mr)
    return bool(pres or drama or (mod and not PRESENT_RX.search(said or "")))


# f3_holds (FRONTIER_ERA_PIC_CACHE, default on): every picture is LOOKED AT ONCE per job AND STAGE — its verdict kept by
# its bytes (sha1) for the story's era + people, so a re-run of a stage (a resumed render, the self-review's re-plan)
# and any picture brought in later (stills.era_admit: the gate's own stage) never ask about the same picture twice.
# The stage-2/3 scan ("early", xedit/era_pics_early.json) and the stage-4 gate ("gate", xedit/era_pics.json) keep their
# own verdicts: the gate is the second look (q7c: it caught yt_176_0's presenter POV shot and yt_066_55's modern facade,
# which the early scan had passed — one shared cache would have handed it the early "kept"). Set by the caller
# (pic_cache), per thread; era_look without it is the look as before.
_PIC = threading.local()
_PIC_LOCK = threading.Lock()


def pic_cache_on() -> bool:
    return os.environ.get("FRONTIER_ERA_PIC_CACHE", "1").strip() != "0"


class pic_cache:
    """with pic_cache(job / "xedit" / "era_pics.json", "gate"): era_look calls on this thread keep / reuse verdicts
    there — only those of the same stage (part of the file's context: another stage's file / verdicts never answer)."""

    def __init__(self, path, stage: str = ""):
        self.path = Path(path) if path is not None and pic_cache_on() else None
        self.stage = str(stage or "")

    def __enter__(self):
        self.prev = (getattr(_PIC, "path", None), getattr(_PIC, "stage", ""))
        _PIC.path, _PIC.stage = self.path, self.stage
        return self

    def __exit__(self, *a):
        _PIC.path, _PIC.stage = self.prev


def _pic_ctx(era: str, people: list, stage: str = "") -> str:
    key = [ERA, era or "", list(people or [])] + ([stage] if stage else [])
    return hashlib.sha1(json.dumps(key).encode("utf-8")).hexdigest()[:16]


def _pic_read(path: Path, ctx: str) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dict(d.get("pics") or {}) if isinstance(d, dict) and d.get("ctx") == ctx else {}


def _pic_write(path: Path, ctx: str, new: dict) -> None:
    if not new:
        return
    with _PIC_LOCK:
        d = _pic_read(path, ctx)
        d.update(new)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"ctx": ctx, "pics": d}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            pass


def _sha(p) -> str:
    try:
        return hashlib.sha1(Path(str(p)).read_bytes()).hexdigest()
    except OSError:
        return ""


ERA_STATS = {"batches": 0, "retried": 0, "failed": 0}    # S4P-3: era looks in this process (stills' counts row)
_ERA_LOCK = threading.Lock()


def era_par() -> int:
    """S4P-3: FRONTIER_ERA_PAR era looks (and their frame grabs) at once — default 6; 0 or 1 = one after another, as
    before 10-23 (Concorde: 23 looks back to back = 134 s of stage 4's plan)."""
    try:
        return max(1, int(os.environ.get("FRONTIER_ERA_PAR", "6") or 6))
    except ValueError:
        return 6


def _era_thumbs(V, paths: list, par: int) -> None:
    """The looks' 512 px copies (vision.small: named by the picture's bytes) made once per picture BEFORE the looks run
    side by side — two looks making one copy at once could read it half-written into the cache key."""
    seen, uniq = set(), []
    for p in paths:
        try:
            h = hashlib.sha1(Path(str(p)).read_bytes()).hexdigest()
        except OSError:
            continue
        if h not in seen:
            seen.add(h)
            uniq.append(p)
    if not uniq:
        return
    from concurrent.futures import ThreadPoolExecutor

    def one(p):
        try:
            V.small(p, 512)
        except Exception:                                        # noqa: BLE001 - look() makes it then
            pass
    with ThreadPoolExecutor(max_workers=max(1, min(par, len(uniq))), thread_name_prefix="era_thumb") as ex:
        list(ex.map(one, uniq))


def era_look(engine, items: list, era: str, log=print, people: list = None) -> dict:
    """{key: (modern, what)} for [(key, image path)] — vision in batches of 8 (512 px, cached by the pictures).
    S4P-3 (FRONTIER_ERA_PAR, default 6): the same batches with the same prompt, that many at once, merged in batch
    order (the same answers; a warm cache gives the same bytes). A look that FAILS side by side (a 429, an overloaded
    lane) is asked again on its own after the others — a failure is never quietly 'unjudged = kept': what still fails
    is logged and counted (ERA_STATS, an era_look_failed event)."""
    out = {}
    if engine is None or not hasattr(engine, "claude_vision") or not items:
        return out
    cpath = getattr(_PIC, "path", None)               # f3_holds: the job's per-picture verdicts (pic_cache)
    if cpath is not None:
        ctx = _pic_ctx(era, people, getattr(_PIC, "stage", ""))
        known = _pic_read(cpath, ctx)
        shas = [_sha(p) for _k, p in items]
        res, todo, first = {}, [], {}
        for (k, p), h in zip(items, shas):
            if h and h in known:
                m_, d_, pr_, w_ = known[h]
                res[k] = EraLook(bool(m_) or bool(d_), ("DRAMA: " if d_ else "") + str(w_ or "")[:90], bool(pr_), m_, d_)
            elif h and h in first:                   # the same picture twice in one call: looked at once
                continue
            else:
                if h:
                    first[h] = k
                todo.append((k, p))
        got = _era_look(engine, todo, era, log, people) if todo else {}
        new = {}
        for (k, p), h in zip(items, shas):
            if k in got and h and h not in known:
                v = got[k]
                new[h] = [v.modern_raw, v.drama_raw, bool(v[2]), str(v[1] or "")[7:] if v.drama_raw else str(v[1] or "")]
        _pic_write(cpath, ctx, new)
        for (k, p), h in zip(items, shas):
            if k in got:
                res[k] = got[k]
            elif k not in res and h and h in first and first[h] in got:
                res[k] = got[first[h]]
        return {k: res[k] for k, _p in items if k in res}
    return _era_look(engine, items, era, log, people)


def _era_look(engine, items: list, era: str, log=print, people: list = None) -> dict:
    """era_look's looks (the batches of 8, side by side) — every item asked."""
    out = {}
    from xedit import vision as _V
    prompt = {}

    def ask(part):
        n = len(part)
        if n not in prompt:
            prompt[n] = ERA.format(n=n, era=era or "the past",
                                   people=", ".join(people or []) or "the people the narration names")
        raw = _V.look(engine, prompt[n], [p for _k, p in part], kind="xedit.era", max_tokens=900, side=512)
        m = re.search(r"\{.*\}", str(raw or ""), re.S)
        return json.loads(m.group(0)) if m else {}

    parts = [items[i:i + 8] for i in range(0, len(items), 8)]
    got, retried, failed = [None] * len(parts), 0, 0
    par = min(era_par(), len(parts))
    if par <= 1:
        for j, part in enumerate(parts):
            try:
                got[j] = ask(part)
            except Exception as e:                               # noqa: BLE001 - unjudged = kept
                failed += 1
                log(f"  era gate: look failed ({type(e).__name__}: {str(e)[:80]})")
    else:
        _era_thumbs(_V, [p for part in parts for _k, p in part], par)
        from concurrent.futures import ThreadPoolExecutor
        errs = []
        with ThreadPoolExecutor(max_workers=par, thread_name_prefix="era") as ex:
            futs = [ex.submit(ask, part) for part in parts]
            for j, f in enumerate(futs):
                try:
                    got[j] = f.result()
                except Exception:                                # noqa: BLE001 - asked again below
                    errs.append(j)
        for j in errs:                                           # one at a time now: the lane is not shared
            retried += 1
            try:
                got[j] = ask(parts[j])
            except Exception as e:                               # noqa: BLE001 - unjudged = kept (logged, counted)
                failed += 1
                log(f"  era gate: look failed ({type(e).__name__}: {str(e)[:80]})")
        if errs:
            log(f"  era gate: {len(errs)} of {len(parts)} look(s) failed side by side and were asked again one at a "
                f"time — {failed} still failed" + (f" ({sum(len(parts[j]) for j in errs if got[j] is None)} "
                                                    f"picture(s) unjudged, kept)" if failed else ""))
    with _ERA_LOCK:
        ERA_STATS["batches"] += len(parts)
        ERA_STATS["retried"] += retried
        ERA_STATS["failed"] += failed
    if failed:
        try:
            ev = getattr(engine, "_speed_event", None)
            if ev is not None:
                ev("era_look_failed", None, failed=failed, retried=retried, batches=len(parts))
        except Exception:                                        # noqa: BLE001
            pass
    for j, part in enumerate(parts):
        d = got[j]
        if d is None:
            continue
        for fr in d.get("frames") or []:
            try:
                k = part[int(fr.get("i")) - 1][0]
            except (TypeError, ValueError, IndexError):
                continue
            out[k] = EraLook(bool(fr.get("modern")) or bool(fr.get("drama")),
                             ("DRAMA: " if fr.get("drama") else "") + str(fr.get("what") or "")[:90],
                             bool(fr.get("presenter")), bool(fr.get("modern")), bool(fr.get("drama")))
    return out


def final(video, plan_json=None, engine=None, era: str = "", sentences=None, log=print, fps: float = 2.0,
          out_md=None, people: list = None) -> dict:
    """The gate suite on a finished cut. `plan_json`: the job's timeline plan (plan.json: [kind, path, leak, dur]);
    `sentences`: [(t0, t1, text)] on the voice's clock (a modern picture under a sentence about the present passes)."""
    video = Path(video)
    res = {"video": str(video), "fails": {}, "stats": {}}
    with tempfile.TemporaryDirectory(prefix="fgate_") as td:
        fs = frames(video, Path(td), fps)
        tl = text_lines(fs)
        plan = []
        if plan_json and Path(plan_json).exists():
            try:
                plan = [e for e in json.loads(Path(plan_json).read_text(encoding="utf-8")) if isinstance(e, list)]
            except (OSError, ValueError):
                plan = []
        kinds, t_ = [], 0.0                       # (start, end, kind) — text on flat is judged on DESIGNED slots
        for e in plan:                           # (a primary-source clip is footage: its channel logo is not a card)
            kinds.append((t_, t_ + float(e[3]), "video" if ("/soundbites/" in str(e[1]).replace("\\", "/")
                                                           or Path(str(e[1])).name.startswith("quote_"))
                          else str(e[0])))
            t_ += float(e[3])

        def kind_at(t):
            return next((k for a, b, k in kinds if a <= t < b), "motion")
        empty, tof = [], []
        rows = []
        for k, f in enumerate(fs):
            t = k / fps
            v = verdict(f, tl.get(str(f)) or [], SUB_BAND)
            rows.append((t, v))
            if v["empty"]:
                empty.append(t)
            elif v["text_on_flat"] and kind_at(t) not in ("video", "photo"):
                tof.append((t, v["words"]))
        res["stats"]["frames"] = len(fs)
        if fs:
            s0 = sharpness(fs[0])
            g0 = rows[0][1]["ground"]
            res["stats"]["frame0"] = {"sharpness": round(s0, 1), "ground": g0}
            if s0 < 60 or g0 >= 0.6:
                res["fails"]["frame0"] = f"frame 0 is not a sharp picture (sharpness {s0:.0f}, ground {int(g0 * 100)} %)"
        if empty:
            res["fails"]["empty"] = _spans(empty, 1.0 / fps)
        if tof:
            sp = _spans([t for t, _w in tof], 1.0 / fps)
            res["fails"]["text_on_flat"] = [[a, b, next((w for t, w in tof if a <= t < b), "")] for a, b in sp]
        if plan:
            hs = holds(plan)
            if hs:
                res["fails"]["holds"] = [[a, d, s] for a, d, s, _c in hs]
            res["stats"]["longest"] = max(([round(d, 2), s] for a, d, s, _c in
                                           [(0, 0, "", 0)] + [(a, d, s, c) for a, d, s, c in _all_runs(plan)]),
                                          key=lambda x: x[0])
            # the era look: one frame from the middle of every footage / photo slot of the cut
            items, t = [], 0.0
            for e in plan:
                d_ = float(e[3])
                if e[0] in ("video", "photo") and "/soundbites/" not in str(e[1]).replace("\\", "/"):
                    k = int((t + d_ / 2) * fps)
                    if 0 <= k < len(fs):
                        items.append(((round(t, 2), round(d_, 2), Path(str(e[1])).name, e[0]), fs[k]))
                t += d_
            if engine is not None and items:
                looks = era_look(engine, items, era, log, people)
                bad = []
                for (t0, d_, name, kind), _f in items:
                    lk = looks.get((t0, d_, name, kind), (False, "", False))
                    modern, what, pres = lk
                    pres = pres and kind == "video"           # a portrait PHOTO is how a named person is shown
                    said = " ".join(x for a, b, x in (sentences or []) if a < t0 + d_ and b > t0)
                    if era_out(lk, kind, said, own_kind(name)):      # f3_holds: one decision for every gate
                        bad.append([t0, d_, name, ("PRESENTER: " if pres else "") + what])
                if bad:
                    res["fails"]["era"] = bad
                res["stats"]["era_looked"] = len(items)
    try:                                        # R9: one appearance per picture per video
        rp = repeats(video, plan, fps) if plan else []
        if rp:
            res["fails"]["repeats"] = rp
    except Exception as e:                      # noqa: BLE001
        log(f"  repeat check failed ({type(e).__name__}: {str(e)[:80]})")
    res["pass"] = not res["fails"]
    if out_md:
        Path(out_md).write_text(report_md(res), encoding="utf-8")
    return res


def _dhash(img, n: int = 8) -> int:
    import numpy as np
    from PIL import Image
    im = img if hasattr(img, "convert") else Image.open(str(img))
    a = np.asarray(im.convert("L").resize((n + 1, n), Image.BILINEAR), dtype=np.float32)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def repeats(video, plan: list, fps: float = 2.0) -> list:
    """[[t_a, t_b, name_a, name_b]] — the same picture in two different slots of the cut (a 64-bit difference hash of
    each slot's middle frame within 6 bits), runs of one source (its pieces) counted once."""
    import tempfile
    runs, t, cur = [], 0.0, None
    for e in plan:
        src = _root(Path(str(e[1])).name)
        if cur and cur[2] == src:
            cur[1] += float(e[3])
        else:
            if cur:
                runs.append(cur)
            cur = [t, float(e[3]), src]
        t += float(e[3])
    if cur:
        runs.append(cur)
    with tempfile.TemporaryDirectory(prefix="rep_") as td:
        hs = []
        for k, (a, d, src) in enumerate(runs):
            if d < 0.4:
                continue
            o = Path(td) / f"r{k:03d}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a + d / 2:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=320:-2", str(o)], capture_output=True, timeout=60)
            if o.exists() and not is_empty(o, SUB_BAND) and sharpness(o) >= 80 and ground(o, SUB_BAND) < 0.7:
                hs.append((a, src, o))          # only DETAILED frames (a blurred / dark / plain frame matches anything)
        out = []
        from xedit import stills as _S
        for i in range(len(hs)):
            for j in range(i + 1, len(hs)):
                if hs[i][1] == hs[j][1] or _S._root(hs[i][1]) == _S._root(hs[j][1]):
                    continue
                if _orb_same(_S, str(hs[i][2]), str(hs[j][2])):
                    out.append([round(hs[i][0], 1), round(hs[j][0], 1), hs[i][1], hs[j][1]])
    return out


def _orb_same(S, a: str, b: str) -> bool:
    """The same picture by ORB features agreeing on one homography (>= 25 inliers, >= 30 % of the good matches) —
    a crop or a punch-in of one photo matches, two photos of one place do not; no hash shortcut."""
    A, B = S._orb(a), S._orb(b)
    if not A or not B:
        return False
    try:
        import cv2
        import numpy as np
        m = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(A[1], B[1], k=2)
        good = [x[0] for x in m if len(x) == 2 and x[0].distance < 0.75 * x[1].distance]
        if len(good) < 25:
            return False
        src = np.float32([A[0][g.queryIdx].pt for g in good]).reshape(-1, 1, 2)
        dst = np.float32([B[0][g.trainIdx].pt for g in good]).reshape(-1, 1, 2)
        Hm, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
        if Hm is None:
            return False
        inl = int(mask.sum())
        return inl >= 25 and inl >= 0.3 * len(good)
    except Exception:                           # noqa: BLE001
        return False


def _all_runs(plan: list) -> list:
    out, t, run = [], 0.0, None
    for e in plan:
        src = _root(Path(str(e[1])).name)
        if run and run[2] == src:
            run[1] += float(e[3])
        else:
            if run:
                out.append(tuple(run) + (0,))
            run = [t, float(e[3]), src]
        t += float(e[3])
    if run:
        out.append(tuple(run) + (0,))
    return out


def job_context(job: Path) -> tuple:
    """([(t0, t1, sentence)] on the voice's clock, [the people the narration names]) of a job."""
    from xedit import director as D
    sents = [(float(s_.get("t0") or 0), float(s_.get("t1") or 0), str(s_.get("text") or ""))
             for s_ in D.timed(Path(job))[0]]
    people = []
    try:
        for n in json.loads((Path(job) / "youtube" / "needs.json").read_text(encoding="utf-8")):
            pn = str((n or {}).get("person") or "").strip()
            if pn and pn not in people:
                people.append(pn)
    except (OSError, ValueError, AttributeError):
        pass
    return sents, people


def report_md(res: dict) -> str:
    f = res.get("fails") or {}
    lines = [f"# Final gate — {Path(res['video']).name}: {'PASS' if res.get('pass') else 'FAIL'}", ""]
    lines.append(f"frames looked at: {res['stats'].get('frames')} (2 per second); frame 0: {res['stats'].get('frame0')}")
    lines.append(f"longest source run: {res['stats'].get('longest')}; era looks: {res['stats'].get('era_looked', 0)}")
    lines.append("")
    if "frame0" in f:
        lines.append(f"- FRAME 0: {f['frame0']}")
    for a, b in f.get("empty") or []:
        lines.append(f"- EMPTY frame {a:.1f}-{b:.1f} s")
    for a, b, w in f.get("text_on_flat") or []:
        lines.append(f"- TEXT ON FLAT {a:.1f}-{b:.1f} s: {w}")
    for a, d, s in f.get("holds") or []:
        lines.append(f"- HOLD {s} {d:.1f} s from {a:.1f} s")
    for a, d, s, w in f.get("era") or []:
        lines.append(f"- ERA {s} at {a:.1f} s ({d:.1f} s): {w}")
    for a, b, sa, sb in f.get("repeats") or []:
        lines.append(f"- REPEAT the picture of {sa} at {a:.1f} s again at {b:.1f} s ({sb})")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":                                       # framegate.py VIDEO [PLAN.json] [ERA] [JOB]
    import sys
    sys.path.insert(0, str(HERE.parent))
    eng, sents, ppl = None, None, None
    if len(sys.argv) > 4:
        try:
            import make_video as eng                             # the era look needs the engine's vision
            sents, ppl = job_context(Path(sys.argv[4]))
        except Exception as e:                                   # noqa: BLE001
            print(f"(no engine: {e})")
    r = final(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None, eng,
              sys.argv[3] if len(sys.argv) > 3 else "", sents, people=ppl)
    print(report_md(r))
    print(json.dumps(r["fails"], ensure_ascii=False)[:3000])
