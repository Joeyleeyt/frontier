#!/usr/bin/env python3
"""shorts_fire.py — the FIRE look of the Short-form studio: split-screen editorial shorts.

The short alternates between FULL FRAME and SPLIT blocks. In a split block the shot moves up into the top half (the
face kept in frame), a white paper panel slides up into the bottom half, a thin wine line with a four-point sparkle
marks the seam, the spoken caption sits inside a hand-drawn ellipse at the top of the panel and ONE graphic plays
under it: real objects (cut-out photos) that drop in on the words that name them, a numbered list, a recipe
(A + B = C, with a timer), a big number, a swap (instead of X → Y), the product, or the comment-keyword call to
action (the comment is typed, liked, and a DM arrives). Outside the blocks the captions are white Instrument Serif
over the picture. Every graphic has its sound (pops, paper, pen, ticks, typing). Learnt from Robin's German
reference reels (Konrad Reintgen, Vanessa Feldhoff: picture on top, cream panel, caption in a wine ellipse) and his
brief of 2026-10-13 (50/50 split, white motion graphics, a line between, real objects, "real edited").

    plan(job, segs, words, script, shots, cfg, log)  the director's plan → <job>/edit/fire_plan.json (Claude, cached)
    layout(plan, segs, words, job)                   blocks on the master clock: times, cues, pictures, the shift
    scene(...)                                       what the overlay page draws (blocks + captions)
    render_overlay(scene, edit, n_frames, log)       → <job>/edit/fire_overlay.mov, 1080x1200 RGBA laid at y=720
    shift_tail(seg)                                  the ffmpeg tail that moves a split segment's picture up
    object_image(desc, log)                          a real object as a cut-out PNG (~/.frontier/shorts_objects)

    python shorts_fire.py objects "a whole fresh ginger root" ...     draw objects into the shelf
    python shorts_fire.py plan <job folder>                           write the director's plan only
"""

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import shorts_common as sc

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets" / "shorts" / "fire"
MONO_FONT = HERE / "assets" / "fonts" / "CourierPrime.ttf"
OBJ_DIR = Path(os.environ.get("FRONTIER_SHORTS_OBJECTS") or (Path.home() / ".frontier" / "shorts_objects"))
W, H, FPS = sc.W, sc.H, sc.FPS
VERSION = "fire-2"                  # the overlay's pixels and timing: bump when they change
PLAN_VERSION = "fire-1"             # the director's plan: bump only when the director should plan again
Y0 = 720                            # the overlay is laid over the bottom of the frame from this row
OW, OH = W, H - Y0                  # 1080 x 1200
SEAM = 960                          # the split line: 50 % (Robin: "split the screen in half")
ENTER_S = 0.42                      # the paper's slide-up and the picture's shift (easeOutCubic, both)
PAPER = "0xFAF8F3"
FACE_Y = 410                        # where a face's centre sits in the top half (of 960)
MIN_BLOCK_S = 2.0
HOOK_S = 2.5                        # the first seconds stay full frame: frame 0 decides reach
MIN_HOOK_S = 1.5                    # … but a block may start on the second shot once a short hook has had this long
TEMPLATES = ("objects", "list", "recipe", "number", "swap", "product", "comment")
OBJ_USD = 0.034                     # a picture (Nano Banana 2.1 on kie, $0.03) + its cut-out (~$0.004)

OBJECT_PROMPT = ("Studio product photograph of {desc}. One single subject, centred, the whole subject in frame with a "
                 "generous margin on every side, on a seamless pure white background, soft even daylight from the "
                 "upper left, crisp natural detail, true-to-life colours, photorealistic, shot on a 100 mm lens. "
                 "No text, no labels, no logos, no hands, no people, no props, no reflections, no border.")


class FireError(RuntimeError):
    pass


def _say(log, msg):
    try:
        (log or print)(msg)
    except Exception:                                   # noqa: BLE001
        pass


def _sig(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def norm(w: str) -> str:
    """A word for matching: lower case, accents folded, letters and digits only."""
    s = unicodedata.normalize("NFKD", str(w or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^\w]", "", s.replace("ß", "ss"))


# ════════════════════════════════════════════════════════════════════════════════
# real objects — a photo on white, cut out, kept in a shelf every video can reuse
# ════════════════════════════════════════════════════════════════════════════════
def _slug(desc: str) -> str:
    s = unicodedata.normalize("NFKD", desc.lower())
    s = re.sub(r"[^a-z0-9]+", "-", "".join(ch for ch in s if not unicodedata.combining(ch))).strip("-")
    return f"{s[:56]}-{hashlib.sha1(desc.strip().lower().encode()).hexdigest()[:8]}"


def _ensure_env() -> None:
    """The provider keys from Frontier's .env in this process too (the app has them; a CLI run would not)."""
    try:
        import features
        for k, v in features._env().items():
            if k.endswith(("_API_KEY", "_KEY", "_TOKEN")) or k.startswith(("KIE", "WAVESPEED", "PHOTOFX", "IMAGE_")):
                os.environ.setdefault(k, v)
    except Exception:                                   # noqa: BLE001
        pass


def object_image(desc: str, log=print, dry=None) -> dict:
    """{"path", "ar" (width/height), "usd", "cached"} for one real object — drawn once, then reused by every video."""
    desc = re.sub(r"\s+", " ", str(desc or "")).strip()
    if not desc:
        raise FireError("an object needs a description")
    OBJ_DIR.mkdir(parents=True, exist_ok=True)
    slug = _slug(desc)
    png, meta = OBJ_DIR / f"{slug}.png", OBJ_DIR / f"{slug}.json"
    if png.is_file() and png.stat().st_size > 2000:
        m = sc.read_json(meta, {}) or {}
        return {"path": png, "ar": float(m.get("ar") or 1.0), "usd": 0.0, "cached": True}
    from PIL import Image
    if sc.dry(dry):                                   # a DRY stand-in: a soft disc with the name, no money spent
        from PIL import ImageDraw
        im = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse((60, 60, 540, 540), fill=(214, 190, 160, 255))
        d.text((90, 280), desc[:30], fill=(60, 40, 30, 255))
        im.save(png)
        sc.write_json(meta, {"desc": desc, "ar": 1.0, "dry": True})
        return {"path": png, "ar": 1.0, "usd": 0.0, "cached": False}
    _ensure_env()
    raw = OBJ_DIR / f"{slug}.src.jpg"                # the paid picture is kept: a failed cut-out never pays it twice
    cut = OBJ_DIR / f".{slug}.{os.getpid()}.cut.png"
    got = {"usd": 0.0}
    try:
        import channels
        import removebg
        if not (raw.is_file() and raw.stat().st_size > 5000):
            tmp_raw = OBJ_DIR / f".{slug}.{os.getpid()}.jpg"
            got = channels.draw(OBJECT_PROMPT.format(desc=desc), tmp_raw, aspect="1:1", size=(1024, 1024))
            tmp_raw.replace(raw)
        removebg.remove(raw, cut, log=log, label="FIRE object")
        with Image.open(cut) as im:
            im = im.convert("RGBA")
            a = im.split()[-1]
            box = a.point(lambda v: 255 if v > 24 else 0).getbbox()
            if not box or (box[2] - box[0]) * (box[3] - box[1]) < 0.03 * im.width * im.height:
                raise FireError(f"the cut-out of '{desc}' came back empty")
            pad = int(0.025 * max(im.size))
            im = im.crop((max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad),
                          min(im.height, box[3] + pad)))
            if max(im.size) > 900:
                k = 900 / max(im.size)
                im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            tmp = OBJ_DIR / f".{slug}.{os.getpid()}.png"
            im.save(tmp, "PNG", optimize=True)
            tmp.replace(png)
            ar = round(im.width / im.height, 4)
        usd = float((got or {}).get("usd") or 0.0) + 0.004
        sc.write_json(meta, {"desc": desc, "ar": ar, "usd": usd, "engine": (got or {}).get("engine"),
                             "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "prompt": OBJECT_PROMPT.format(desc=desc)})
        _say(log, f"  FIRE object drawn: {desc} (${usd:.3f})")
        return {"path": png, "ar": ar, "usd": usd, "cached": False}
    finally:
        cut.unlink(missing_ok=True)


def objects_for(descs, log=print, dry=None, workers: int = 3) -> dict:
    """{desc: object_image(...)} for many objects, three at a time; one that fails is left out (its item hides)."""
    descs = [d for d in dict.fromkeys(str(x).strip() for x in descs if str(x or "").strip())]
    out = {}

    def one(d):
        try:
            return d, object_image(d, log=log, dry=dry)
        except Exception as e:                          # noqa: BLE001 - a missing object never stops the video
            _say(log, f"⚠ FIRE object '{d}' was not drawn: {str(e)[:160]}")
            return d, None
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(descs) or 1))) as ex:
        for d, got in ex.map(one, descs):
            if got:
                out[d] = got
    return out


# ════════════════════════════════════════════════════════════════════════════════
# the director — which shots split, and what graphic each block shows
# ════════════════════════════════════════════════════════════════════════════════
DIRECTOR = """You direct the motion graphics of one 9:16 short in the FIRE look.

THE LOOK. The short alternates between FULL FRAME (the shot fills the screen, white captions over it) and SPLIT
blocks: the shot moves into the top half, a white paper panel slides up into the bottom half with a thin wine line
between them, the spoken caption sits at the top of the panel, and ONE graphic plays below the caption. The graphic
SHOWS what the voice says: real objects (cut-out photos of food, drinks, kitchen things, the product), amounts,
numbers, steps, a swap. It never repeats the sentence as text: the caption already does that.

LANGUAGE of the video: {language}. Product: {product}. Video kind: {kind}.

SHOTS (n · type · role · start–end s · spoken line):
{shots}

RULES
1. Put 35–65 % of the runtime into 2–4 split blocks. The first {hook} s stay full frame (the hook). A block is one
   shot or several CONSECUTIVE shots ("shots": [n, …] in order, no gaps) and lasts at least {minblock} s. Leave at
   least one full-frame shot between two blocks unless the two belong together (a list that carries on).
2. Split what explains: facts, ingredients, amounts, steps, comparisons, numbers, the call to action. Keep full
   frame for the hook, emotional lines, and a shot whose action is the point (pouring, cutting) when it is short.
   An enumeration ("step one … step four", "three things …") is ONE list block over all the shots it spans, so
   every item of it is on the list.
3. Templates and their "panel" fields (no other fields):
   objects  {{"items": [{{"object", "label", "note"?, "word"}}] (1–4), "highlight": index of the one to circle or null,
             "highlight_word"?}} — things the line names, side by side.
   list     {{"mark": "number" | "check" | "cross", "items": [{{"text", "object"?, "word"}}] (2–4)}} — rule of three,
             mistakes ("cross" strikes each through), checks.
   recipe   {{"items": [{{"object", "label", "note"?, "word"}}] (2–3), "result": {{"object", "label", "word"}},
             "timer": {{"text", "word"}}?}} — ONLY when the voice prepares something to eat or drink from
             ingredients: A + B (+ C) = result; note = the amount ("3 slices", "250 ml"); timer only when a
             duration is spoken ("5 min").
   number   {{"value", "prefix"?, "suffix"?, "decimals"?, "label"?, "word"}} — one big number the voice says.
   swap     {{"from": {{"object", "label", "tag"?, "word"}}, "to": {{"object", "label", "tag"?, "word"}}}} — instead of X,
             Y (tag = a 1-word header such as "instead" / "better", in the video's language).
   product  {{"object": "@product", "name", "tag"?, "word", "facts"?: [{{"text", "word"}}] (≤ 3)}} — only when the
             product is named in that block; "word" = the first word of its name as spoken; facts = short notes the
             voice says about it while it is on screen ("2 Kapseln", "1 Std. vorher"), each ≤ 3 words.
   comment  {{"keyword", "word", "dm"?}} — ONLY when the voice asks for a comment with a keyword: keyword exactly
             as spoken; dm = what the DM brings, ≤ 6 words. A "link in bio" ending is not a comment call to action.
4. Every "word" is ONE word copied exactly from the spoken lines of that block; the graphic appears on it. Items
   are listed in the order they are spoken, each on a different word.
5. "object" is a concrete photographable thing, written in ENGLISH for an image model, specific and plain
   ("a whole fresh ginger root", "a small glass bowl of raw honey", "a clear glass mug of ginger tea with two
   slices of ginger"). Never people, hands, faces, body parts, organs, screens, text, logos or other brands, and
   never a clear liquid on its own (plain water, a clear glass of water): show what makes it readable instead
   (a steaming kettle, a mug with the drink in it), and never anything that shows digits, letters or a screen
   (a clock, a timer, a phone screen, a label): image models garble them.
   "@product" = the product's own photo. No object twice in one video.
   NEVER draw a product, a supplement, a bottle or jar of pills or capsules, a package, a box or a tube as an
   object: the only product that may appear is "@product" (the real one), and only in a sell video.
6. Every visible text ("text", "label", "note", "tag", "suffix", "name", "keyword", "dm") is in {language}, at most
   4 words (a list "text" at most 5), numbers as digits, and says nothing the voice does not say or clearly imply:
   no new facts, no health or result claims, no prices that are not spoken.
7. The last shot: a comment keyword call to action gets "comment"; a named product gets "product"; else leave it
   full frame.
8. Variety: never the same template in two blocks in a row.

Reply with JSON only: {{"blocks": [{{"shots": [n, …], "template": "…", "panel": {{…}}, "why": "≤ 12 words"}}]}}"""


def _shots_text(segs: list, shots: list) -> str:
    by_n = {s.get("n"): s for s in shots or []}
    rows, seen = [], set()
    for g in segs:
        n = g.get("n")
        if n is None or n in seen:
            continue
        seen.add(n)
        s = by_n.get(n) or {}
        rows.append(f"{n} · {g.get('type')} · {g.get('role') or s.get('role') or '-'} · "
                    f"{g['t0']:.1f}–{g['t1']:.1f} · {json.dumps(str(s.get('line') or g.get('text') or ''), ensure_ascii=False)}")
    return "\n".join(rows)


def direct(segs: list, shots: list, script: dict, cfg: dict, log=print) -> dict:
    """Ask Claude for the plan (raw, not yet checked)."""
    import shorts_brief as sb
    lang = str((script or {}).get("language") or cfg.get("language") or "English")
    meta = (script or {}).get("meta") or {}
    prod = cfg.get("product_name") or meta.get("product") or "—"
    kind = meta.get("track") or meta.get("kind") or ("reach" if prod == "—" else "sell")
    if kind == "reach":
        prod += " (a reach video: the product is not named or shown — no product block)"
    prompt = DIRECTOR.format(language=lang, product=prod, kind=kind, shots=_shots_text(segs, shots), hook=HOOK_S,
                             minblock=MIN_BLOCK_S)
    return sb._ask_json(prompt, "object", log=log, what="FIRE director", max_tokens=6000)


def _clean_text(v, n_words: int = 5) -> str:
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    ws = s.split(" ")
    return " ".join(ws[:n_words]) if s else ""


_PACKAGING = re.compile(r"\b(bottle|jar|tub|tube|box|package|packet|pack|sachet|blister|capsules?|pills?|tablets?|"
                        r"softgels?|gummies|supplements?|vitamins?|brand|label|logo|product)\b", re.I)
# things that show digits or a screen: image models garble them ("2:15" on a clock for "30 min", 10-14)
_DIGITS = re.compile(r"\b(clock|alarm|watch|timer|stopwatch|screen|display|monitor|laptop|tablet|calculator|"
                     r"thermometer|scale|receipt|calendar|sign|label|newspaper|book cover)\b", re.I)
_PHONE = re.compile(r"\b(smart)?phones?\b", re.I)
_NO_SCREEN = re.compile(r"face[- ]down|\b(no|without)\s+(a\s+|any\s+)?(smart)?phones?\b", re.I)
_CLEAR_LIQUID = re.compile(r"\b(glass|mug|cup|jug|bottle)\b[^,.;]*\b(of|with|filled with)\s+(plain\s+|cold\s+|clear\s+)?"
                           r"water\b|\bplain water\b|\bglass of water\b", re.I)


def _object_ok(desc: str, sell: bool) -> str:
    """The object description as it may be drawn: invented packaging → "@product" in a sell video (else nothing); a
    clear liquid on its own (it vanishes on white) → nothing; a clock, a screen, anything with digits (a phone unless
    face-down) → nothing; anything else unchanged."""
    d = str(desc or "").strip()
    if not d or d == "@product":
        return d if (d != "@product" or sell) else ""
    if _PACKAGING.search(d):
        return "@product" if sell else ""
    if _CLEAR_LIQUID.search(d):
        return ""
    if _DIGITS.search(d) or (_PHONE.search(d) and not _NO_SCREEN.search(d)):
        return ""
    return d


def normalize(raw: dict, segs: list, sell: bool = True, lines: dict = None, cap: bool = True) -> dict:
    """A plan the renderer can never trip on: known templates, consecutive shots, sane fields, no overlaps. With the
    shots' lines ({n: line}) a comment block whose keyword is never spoken in it is dropped."""
    order = [g.get("n") for g in segs if g.get("n") is not None]
    pos = {n: i for i, n in enumerate(order)}
    used, blocks = set(), []
    for b in (raw or {}).get("blocks") or []:
        if not isinstance(b, dict):
            continue
        tpl = str(b.get("template") or "").strip().lower()
        if tpl not in TEMPLATES:
            continue
        ns = [n for n in (b.get("shots") or []) if n in pos]
        ns = sorted(dict.fromkeys(ns), key=lambda n: pos[n])
        if not ns or any(pos[b2] - pos[a] != 1 for a, b2 in zip(ns, ns[1:])) or used & set(ns):
            continue
        p = b.get("panel") if isinstance(b.get("panel"), dict) else {}
        panel = {"template": tpl}

        def item(x, text_key=None):
            if not isinstance(x, dict):
                return None
            it = {"word": str(x.get("word") or "").strip()}
            if x.get("object"):
                ob = _object_ok(re.sub(r"\s+", " ", str(x["object"])).strip()[:160], sell)
                if ob:
                    it["object"] = ob
            for k in ("label", "note", "tag"):
                if x.get(k):
                    it[k] = _clean_text(x[k], 4)
            if text_key and x.get(text_key):
                it[text_key] = _clean_text(x[text_key], 6)
            return it
        if tpl == "objects":
            panel["items"] = [i for i in (item(x) for x in (p.get("items") or [])[:4]) if i and i.get("object")]
            hi = p.get("highlight")
            panel["highlight"] = hi if isinstance(hi, int) and 0 <= hi < len(panel["items"]) else None
            if p.get("highlight_word"):
                panel["highlight_word"] = str(p["highlight_word"]).strip()
            ok = bool(panel["items"])
        elif tpl == "list":
            panel["mark"] = p.get("mark") if p.get("mark") in ("number", "check", "cross") else "number"
            panel["items"] = [i for i in (item(x, "text") for x in (p.get("items") or [])[:4]) if i and i.get("text")]
            ok = len(panel["items"]) >= 2
        elif tpl == "recipe":
            panel["items"] = [i for i in (item(x) for x in (p.get("items") or [])[:3]) if i and i.get("object")]
            r = item(p.get("result"))
            panel["result"] = r if r and r.get("object") else None
            tm = p.get("timer") if isinstance(p.get("timer"), dict) else None
            if tm and tm.get("text"):
                panel["timer"] = {"text": _clean_text(tm["text"], 3), "word": str(tm.get("word") or "").strip()}
            ok = len(panel["items"]) >= 1 and panel["result"] is not None
        elif tpl == "number":
            try:
                panel["value"] = float(str(p.get("value")).replace(",", "."))
            except (TypeError, ValueError):
                continue
            panel["decimals"] = int(p.get("decimals") or (0 if float(panel["value"]).is_integer() else 1))
            for k in ("prefix", "suffix", "label"):
                if p.get(k):
                    panel[k] = _clean_text(p[k], 4)
            panel["word"] = str(p.get("word") or "").strip()
            ok = math.isfinite(panel["value"]) and abs(panel["value"]) < 1e7
        elif tpl == "swap":
            a, z = item(p.get("from")), item(p.get("to"))
            ok = bool(a and z and a.get("object") and z.get("object"))
            panel["from"], panel["to"] = a, z
        elif tpl == "product":
            panel["object"] = "@product"
            panel["word"] = str(p.get("word") or "").strip()
            for k in ("name", "tag"):
                if p.get(k):
                    panel[k] = _clean_text(p[k], 5)
            facts = [{"text": _clean_text(f.get("text"), 3), "word": str(f.get("word") or "").strip()}
                     for f in (p.get("facts") or [])[:3] if isinstance(f, dict) and f.get("text")]
            if facts:
                panel["facts"] = facts
            ok = sell
        else:                                          # comment
            kw = re.sub(r"[^\w\-]", "", str(p.get("keyword") or ""), flags=re.UNICODE)[:20]
            panel["keyword"] = kw.upper() if kw.isascii() else kw
            panel["word"] = str(p.get("word") or "").strip()
            if p.get("dm"):
                panel["dm"] = _clean_text(p["dm"], 7)
            spoken = " ".join(str((lines or {}).get(n) or "") for n in ns)
            ok = bool(kw) and (lines is None or norm(kw) in {norm(w) for w in spoken.split()})
        if not ok:
            continue
        used |= set(ns)
        blocks.append({"shots": ns, "template": tpl, "panel": panel, "why": str(b.get("why") or "")[:120]})
    blocks.sort(key=lambda b: pos[b["shots"][0]])
    return {"version": PLAN_VERSION, "blocks": _within_share(blocks, segs) if cap else blocks}


MAX_SHARE = 0.65                    # at most this share of the runtime in split blocks: the full frame needs its turn


def _within_share(blocks: list, segs: list) -> list:
    """Drop blocks until the split share is ≤ MAX_SHARE: never the call to action at the end, first the block that
    glues two others into one long split run, then the shortest."""
    span = {}
    for g in segs:
        if g.get("n") is not None:
            a, z = span.get(g["n"], (g["t0"], g["t1"]))
            span[g["n"]] = (min(a, g["t0"]), max(z, g["t1"]))
    total = max((g["t1"] for g in segs), default=0.0) or 1.0

    def t(b):
        return span[b["shots"][0]][0], span[b["shots"][-1]][1]

    def share(bs):
        return sum(t(b)[1] - t(b)[0] for b in bs) / total
    bs = [b for b in blocks if all(n in span for n in b["shots"])]
    while len(bs) > 1 and share(bs) > MAX_SHARE:
        cands = [k for k, b in enumerate(bs) if not (k == len(bs) - 1 and b["template"] in ("comment", "product"))]
        if not cands:
            break

        def glue(k):
            touch = sum(1 for j in (k - 1, k + 1) if 0 <= j < len(bs)
                        and (abs(t(bs[j])[0] - t(bs[k])[1]) < 0.02 or abs(t(bs[j])[1] - t(bs[k])[0]) < 0.02))
            return (-touch, t(bs[k])[1] - t(bs[k])[0])
        bs.pop(min(cands, key=glue))
    return bs


def product_name(job: Path) -> str:
    """The product's name from the video's batch (product/product.json), or ""."""
    try:
        spec = sc.read_json(Path(job) / "run_spec.json", {}) or {}
        if spec.get("batch"):
            d = sc.read_json(sc.batch_dir(str(spec["batch"])) / "product" / "product.json", {}) or {}
            if str(d.get("kind") or "") == "topic":      # a topic card (value videos): there is no product to name
                return ""
            return str(d.get("name") or "").strip()
    except Exception:                                   # noqa: BLE001
        pass
    return ""


def plan(job, segs: list, words: list, script: dict, shots: list, cfg: dict, log=print, dry=None) -> dict:
    """The director's plan for this cut (edit/fire_plan.json): reused while the shots and their lines are unchanged.
    A plan written by hand (with "manual": true) is never replaced."""
    job = Path(job)
    if not cfg.get("product_name"):
        cfg = dict(cfg, product_name=product_name(job))
    path = job / "edit" / "fire_plan.json"
    key = _sig([[(g.get("n"), g.get("type"), round(g["t0"], 2), round(g["t1"], 2)) for g in segs],
                [(s.get("n"), s.get("line")) for s in shots or []], PLAN_VERSION])
    # the same shots saying the same lines keep their plan when only the cut times moved (10-16: cuts moved into the
    # voice's pauses re-ran the director and re-drew every object): normalize() lays the plan on the new times
    loose = _sig([[(g.get("n"), g.get("type")) for g in segs], [(s.get("n"), s.get("line")) for s in shots or []],
                  PLAN_VERSION])
    old = sc.read_json(path, None)
    sell = str(((script or {}).get("meta") or {}).get("track") or "sell") != "reach"
    lines = {s.get("n"): str(s.get("line") or "") for s in shots or []}
    if isinstance(old, dict) and (old.get("manual") or old.get("key") == key or old.get("loose") == loose) \
            and old.get("blocks") is not None:
        p = normalize(old, segs, sell, lines, cap=not old.get("manual"))
        p.update(key=old.get("key") or key, manual=bool(old.get("manual")), loose=loose)
        if not old.get("manual") and old.get("loose") != loose:
            sc.write_json(path, dict(old, loose=loose))
        return p
    import shorts_brief as sb
    if sb.llm_off() or sc.dry(dry):
        p = _fallback_plan(segs, script)
    else:
        try:
            p = normalize(direct(segs, shots, script, cfg, log=log), segs, sell, lines)
        except Exception as e:                          # noqa: BLE001 - no plan: the short is cut full frame
            _say(log, f"⚠ FIRE director failed ({str(e)[:160]}) — a simple plan is used")
            p = _fallback_plan(segs, script)
    p["key"] = key
    p["loose"] = loose
    sc.write_json(path, p)
    return p


def _fallback_plan(segs: list, script: dict) -> dict:
    """No Claude: the CTA shot gets the comment card when it asks for a comment keyword; nothing else splits."""
    cta = (script or {}).get("cta") or {}
    m = re.search(r"(?:comment|kommentier\w*|schreib\w*|napiš\w*|komentuj\w*)\s+[\"'„“]?([A-Za-zÄÖÜäöü0-9]{2,20})",
                  str(cta.get("spoken") or cta.get("on_screen") or ""), re.I)
    blocks = []
    last = segs[-1] if segs else None
    if m and last and last.get("n") is not None and last["t1"] - last["t0"] >= MIN_BLOCK_S:
        blocks.append({"shots": [last["n"]], "template": "comment",
                       "panel": {"template": "comment", "keyword": m.group(1).upper(), "word": m.group(1)}})
    return {"version": PLAN_VERSION, "blocks": blocks}


# ════════════════════════════════════════════════════════════════════════════════
# layout — the plan on the master clock
# ════════════════════════════════════════════════════════════════════════════════
def _find_cue(word: str, ws: list, after: float, t0: float, t1: float):
    """The start of the first spoken word matching `word` at/after `after` inside [t0, t1) (prefix match ≥ 4 letters
    as a second try), else None."""
    want = norm(word.split()[0] if word.split() else word)
    if not want:
        return None
    cands = [w for w in ws if t0 - 0.05 <= w["t0"] < t1]
    for exact in (True, False):
        for w in cands:
            if w["t0"] + 1e-3 < after:
                continue
            got = norm(w["w"])
            if (got == want) if exact else (len(want) >= 4 and (got.startswith(want[:max(4, len(want) - 2)])
                                                                   or want.startswith(got[:max(4, len(got) - 2)]))):
                return w["t0"]
    return None


def face_shift(seg: dict, job: Path = None) -> int:
    """How far a split segment's picture moves up (px): the face's centre to FACE_Y of the top half, the top of the head
    never cut; no face (hands, b-roll, product): the middle band of the frame."""
    src = seg.get("src") or ""
    default = 480
    try:
        import faceid
        if not src or not Path(src).is_file() or not faceid.available():
            return default
        import cv2
        import numpy as np
        if seg.get("kind") == "video":
            at = max(0.0, float(seg.get("offset") or 0)) + max(0.1, (seg["t1"] - seg["t0"]) / 2)
            dur = float(seg.get("dur") or 0)
            if dur:
                at = min(at, max(0.0, dur - 0.1))
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", src, "-frames:v", "1",
                                  "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}",
                                  "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, timeout=60).stdout
            img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR) if raw else None
        else:
            img = cv2.imdecode(np.fromfile(src, np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                h, w = img.shape[:2]
                k = max(W / w, H / h)
                img = cv2.resize(img, (int(round(w * k)), int(round(h * k))))
                y, x = (img.shape[0] - H) // 2, (img.shape[1] - W) // 2
                img = img[y:y + H, x:x + W]
        if img is None:
            return default
        found = faceid.faces(img)
        if not found:
            return default
        x, y, w, h = found[0][1]
        if w * h < 0.004 * W * H:                     # a tiny face in the background is not the presenter
            return default
        s = int(round(y + h * 0.5 - FACE_Y))
        s = min(s, int(y - 0.55 * h))                 # keep the top of the head (and some air) in the half
        return int(max(0, min(SEAM, s)))
    except Exception:                                   # noqa: BLE001 - framing is a nicety, never a failure
        return default


def layout(p: dict, segs: list, words: list, job: Path, objects: dict, packshot=None) -> list:
    """[block] with t0/t1, enter ('slide' | 'stay'), exit ('cut' | 'stay'), and the panel with absolute cue times and
    picture paths; marks the segments (fire_shift, fire_anim, fire_block) the picture pass needs."""
    by_n = {}
    for g in segs:
        if g.get("n") is not None:
            by_n.setdefault(g["n"], []).append(g)
    blocks = []
    for b in p.get("blocks") or []:
        gs = [g for n in b["shots"] for g in by_n.get(n, [])]
        if not gs:
            continue
        gs.sort(key=lambda g: g["t0"])
        t0, t1 = gs[0]["t0"], gs[-1]["t1"]
        if t0 < HOOK_S - 0.05:                         # the hook stays full frame: start at the next shot instead
            # (a shot after a short hook may start sooner — a 1.9 s hook dropped the whole recipe block, 10-14)
            gs = [g for g in gs if g["t0"] >= HOOK_S - 0.05 or (g is not segs[0] and g["t0"] >= MIN_HOOK_S - 0.05)]
            if not gs:
                continue
            t0 = gs[0]["t0"]
        if t1 - t0 < MIN_BLOCK_S - 0.01:
            continue
        blocks.append({"segs": gs, "t0": round(t0, 4), "t1": round(t1, 4), "template": b["template"],
                       "src": b["panel"], "why": b.get("why", "")})
    blocks.sort(key=lambda b: b["t0"])
    out = []
    for k, b in enumerate(blocks):
        prev_t1 = out[-1]["t1"] if out else None
        enter = "stay" if prev_t1 is not None and abs(prev_t1 - b["t0"]) < 0.02 else "slide"
        nxt = blocks[k + 1]["t0"] if k + 1 < len(blocks) else None
        exit_ = "stay" if nxt is not None and abs(nxt - b["t1"]) < 0.02 else "cut"
        panel = _panel_times(b["src"], words, b["t0"], b["t1"], enter, objects, packshot)
        if panel is None:
            continue
        for j, g in enumerate(b["segs"]):
            g["fire_block"] = len(out)
            g["fire_shift"] = face_shift(g, job)
            g["fire_anim"] = bool(enter == "slide" and j == 0)
        out.append({"t0": b["t0"], "t1": b["t1"], "enter": enter, "exit": exit_, "template": b["template"],
                    "panel": panel, "why": b["why"], "segs": [g["i"] for g in b["segs"]]})
    return out


def _panel_times(src: dict, words: list, t0: float, t1: float, enter: str, objects: dict, packshot) -> dict:
    """The panel with cue seconds on the master clock (a graphic lands just as its word is said) and file:// pictures."""
    first = t0 + (0.5 if enter == "slide" else 0.15)
    last = t1 - 1.0                                     # every graphic stays at least a second (a result on the
                                                        # block's last word showed for 0.4 s, 10-14)
    tpl = src.get("template")
    p = {"template": tpl}
    n_slots = 1 + len(src.get("items") or []) + (1 if src.get("result") else 0) + (1 if src.get("timer") else 0)
    spread = [first + (last - first) * (i + 0.5) / max(1, n_slots) for i in range(n_slots + 1)]
    slot, search, shown = [0], [t0 - 0.05], [first - 0.3]

    def cue_for(word):
        """The word is looked for in speaking order from the block's start; the graphic shows 80 ms before it, never
        before the paper is up, and at least 0.3 s after the graphic before it."""
        t = _find_cue(word or "", words, search[0], t0, t1)
        if t is not None:
            search[0] = t + 0.01
            tt = t - 0.08
        else:
            tt = spread[min(slot[0], len(spread) - 1)]
        slot[0] += 1
        tt = min(max(tt, first, shown[0] + 0.3), max(first, last))
        shown[0] = tt
        return round(tt, 3)

    def pic(desc):
        if not desc:
            return None
        if desc == "@product":
            if packshot and Path(packshot).is_file():
                from PIL import Image
                with Image.open(packshot) as im:
                    return {"src": Path(packshot).resolve().as_uri(), "ar": round(im.width / im.height, 4)}
            return None
        got = objects.get(desc)
        return {"src": Path(got["path"]).resolve().as_uri(), "ar": got["ar"]} if got else None

    def it(x, need_pic=True):
        d = {k: v for k, v in x.items() if k in ("label", "note", "tag", "text")}
        d["cue"] = cue_for(x.get("word"))
        ph = pic(x.get("object"))
        if ph:
            d.update(ph)
        elif need_pic:
            return None
        return d
    if tpl in ("objects", "list", "recipe"):
        items = [it(x, need_pic=(tpl != "list")) for x in src.get("items") or []]
        p["items"] = [x for x in items if x]
        if tpl == "list":
            p["mark"] = src.get("mark") or "number"
        if tpl == "objects":
            hi = src.get("highlight")
            if isinstance(hi, int) and hi < len(p["items"]):
                p["highlight"] = hi
                if src.get("highlight_word"):
                    p["highlight_cue"] = cue_for(src["highlight_word"])
        if tpl == "recipe":
            r = it(src["result"]) if src.get("result") else None
            if not r:
                return None
            p["result"] = r
            if src.get("timer"):
                p["timer"] = {"text": src["timer"]["text"], "cue": cue_for(src["timer"].get("word"))}
        if not p["items"]:
            return None
    elif tpl == "number":
        p.update({k: src[k] for k in ("value", "decimals", "prefix", "suffix", "label") if k in src})
        p["cue"] = cue_for(src.get("word"))
    elif tpl == "swap":
        a, z = it(src["from"]), it(src["to"])
        if not (a and z):
            return None
        p["from"], p["to"] = a, z
    elif tpl == "product":
        ph = pic("@product")
        if not ph:
            return None
        p.update(ph)
        p.update({k: src[k] for k in ("name", "tag") if k in src})
        p["cue"] = round(min(cue_for(src.get("word")), first + 0.4), 3)     # the product shows as its block opens
        facts = [{"text": f["text"], "cue": cue_for(f.get("word"))} for f in src.get("facts") or []]
        if facts:
            p["facts"] = facts
    elif tpl == "comment":
        p.update({k: src[k] for k in ("keyword", "dm") if k in src})
        p["cue"] = cue_for(src.get("word"))
    return p


# ════════════════════════════════════════════════════════════════════════════════
# captions — phrase cards on the word clock, cut at every shot edge
# ════════════════════════════════════════════════════════════════════════════════
def caption_cards(words: list, segs: list, blocks: list, emph_fn=None, max_words: int = 4, max_chars: int = 26) -> list:
    """[{t0, t1, block (index or None), words: [{w, t0, em}]}] — up to 4 words / 26 letters, never across a sentence end,
    a pause, a shot edge; the emphasised words in italics (at most two a card)."""
    import shorts_edit as se
    cuts = sorted({round(g["t0"], 4) for g in segs[1:]})
    ws = [w for w in se._caption_words(words) if str(w.get("w") or "").strip()]
    cards, cur = [], []

    def cut_between(a, b):
        return any(a < c <= b for c in cuts)
    for w in ws:
        if cur:
            p = cur[-1]
            chars = sum(len(x["w"]) + 1 for x in cur) + len(w["w"])
            if (len(cur) >= max_words or chars > max_chars or se._ends_sentence(p["w"])
                    or (se._ends_clause(p["w"]) and len(cur) >= 2) or w["t0"] - p["t1"] > 0.55
                    or cut_between((p["t0"] + p["t1"]) / 2, (w["t0"] + w["t1"]) / 2)):
                cards.append(cur)
                cur = []
        cur.append(w)
    if cur:
        cards.append(cur)
    merged = []
    for c in cards:                                     # a lone word joins the card before it when it fits
        if (merged and len(c) == 1 and not se._ends_sentence(merged[-1][-1]["w"]) and len(merged[-1]) < max_words
                and sum(len(x["w"]) + 1 for x in merged[-1]) + len(c[0]["w"]) <= max_chars
                and not cut_between(merged[-1][-1]["t0"], c[0]["t1"]) and c[0]["t0"] - merged[-1][-1]["t1"] <= 0.3):
            merged[-1] = merged[-1] + c
        else:
            merged.append(c)
    for k in range(1, len(merged)):                    # never a lone last word ("you.") after a full card
        c, prev = merged[k], merged[k - 1]
        if (len(c) == 1 and se._ends_sentence(c[0]["w"]) and len(prev) >= 3 and not se._ends_sentence(prev[-1]["w"])
                and not cut_between(prev[-1]["t0"], c[0]["t1"]) and c[0]["t0"] - prev[-1]["t1"] <= 0.35):
            merged[k] = [prev[-1]] + c
            merged[k - 1] = prev[:-1]
    out = []
    for k, c in enumerate(merged):
        t0 = max(0.0, c[0]["t0"] - 0.04)
        prev_cut = max([x for x in cuts if x <= c[0]["t0"] + 0.02] or [0.0])
        t0 = max(t0, prev_cut)
        nxt = merged[k + 1][0]["t0"] - 0.04 if k + 1 < len(merged) else 10 ** 6
        next_cut = min([x for x in cuts if x > c[-1]["t0"]] or [10 ** 6])
        t1 = min(nxt, c[-1]["t1"] + 0.45, next_cut)
        mid = (c[0]["t0"] + c[-1]["t1"]) / 2
        blk = next((i for i, b in enumerate(blocks) if b["t0"] - 0.01 <= mid < b["t1"]), None)
        flags = [bool(emph_fn(w)) if emph_fn else False for w in c]
        if not any(flags):                             # no emphasis in the script: the longest word of every other card
            lens = [len(norm(w["w"])) for w in c]
            if k % 2 == 0 and lens and max(lens) >= 7:
                flags[lens.index(max(lens))] = True
        seen = 0
        wl = []
        for w, f in zip(c, flags):
            em = f and seen < 2
            seen += 1 if f else 0
            wl.append({"w": str(w["w"]), "t0": round(w["t0"], 3), "em": bool(em)})
        out.append({"t0": round(t0, 3), "t1": round(max(t1, t0 + 0.2), 3), "block": blk, "words": wl})
    return out


def mark_bright(cards: list, segs: list, log=print, limit: float = 168.0) -> int:
    """A full-frame caption over a bright picture (a white board, a sunlit window) would vanish in white: such a card
    gets "ink": "dark" (dark letters with a white glow, the panel's style). Measured on the source picture behind the
    caption band at the card's middle. Returns how many cards turned dark."""
    import numpy as np
    n = 0
    cache = {}
    for c in cards:
        if c.get("block") is not None:
            continue
        mid = (c["t0"] + c["t1"]) / 2
        seg = next((g for g in segs if g["t0"] <= mid < g["t1"]), None)
        if not seg or not seg.get("src") or not Path(str(seg["src"])).is_file():
            continue
        if seg.get("kind") == "video":
            off = float(seg.get("offset") or 0.0)
            lead = max(0.0, -off)
            at = max(0.0, off) + max(0.0, (mid - seg["t0"]) - lead) / max(1e-3, float(seg.get("retime") or 1.0))
            dur = float(seg.get("dur") or 0)
            if dur:
                at = min(at, max(0.0, dur - 0.05))
            args = ["-ss", f"{at:.3f}", "-i", str(seg["src"])]
        else:
            args = ["-i", str(seg["src"])]
        k = (str(seg["src"]), args[1] if args[0] == "-ss" else "")
        if k not in cache:
            try:
                raw = subprocess.run(["ffmpeg", "-v", "error"] + args + [
                    "-frames:v", "1", "-vf", "scale=270:480:force_original_aspect_ratio=increase,crop=270:480,format=gray",
                    "-f", "rawvideo", "-"], capture_output=True, timeout=60).stdout
                a = np.frombuffer(raw[:270 * 480], np.uint8).reshape(480, 270) if len(raw) >= 270 * 480 else None
                cache[k] = float(a[270:326, 30:240].mean()) if a is not None else None
            except Exception:                           # noqa: BLE001
                cache[k] = None
        lum = cache[k]
        if lum is not None and lum > limit:
            c["ink"] = "dark"
            n += 1
    return n


# ════════════════════════════════════════════════════════════════════════════════
# the overlay page and its render
# ════════════════════════════════════════════════════════════════════════════════
def scene(blocks: list, captions: list, total_s: float, language: str = "") -> dict:
    lang = str(language or "").lower()
    labels = {"user": "du" if lang.startswith(("de", "german")) else "you",
              "when": "jetzt" if lang.startswith(("de", "german")) else "now"}
    for b in blocks:
        if (b.get("template") or (b.get("panel") or {}).get("template")) == "comment":
            b["panel"].setdefault("user", labels["user"])
            b["panel"].setdefault("when", labels["when"])
    return {"version": VERSION, "y0": Y0, "seam": SEAM, "enter_s": ENTER_S, "dur": round(total_s, 3),
            "decimal": "," if lang.startswith(("de", "german", "cs", "czech", "pl", "polish", "fr", "es")) else ".",
            "blocks": [{k: b[k] for k in ("t0", "t1", "enter", "exit", "panel")} for b in blocks],
            "captions": captions}


def page_html(sc_obj: dict) -> str:
    html = (ASSETS / "overlay.html").read_text(encoding="utf-8")
    return (html.replace("__FONTDIR__", (ASSETS / "fonts").resolve().as_uri() + "/")
                .replace("__MONOFONT__", MONO_FONT.resolve().as_uri())
                .replace("__JS__", (ASSETS / "overlay.js").resolve().as_uri())
                .replace("__SCENE__", json.dumps(sc_obj, ensure_ascii=False)))


def render_overlay(sc_obj: dict, edit: Path, n_frames: int, log=print, out: Path = None) -> dict:
    """The overlay as a 1080x1200 RGBA movie (QuickTime Animation) and the sounds its graphics asked for.
    Cached on the scene: a re-cut that changes nothing on the panel or the captions draws nothing again."""
    edit = Path(edit)
    out = Path(out) if out else edit / "fire_overlay.mov"
    page = edit / "fire_overlay.html"
    meta = edit / "fire_overlay.json"
    key = _overlay_key(sc_obj, n_frames)
    m = sc.read_json(meta, {}) or {}
    if out.is_file() and m.get("key") == key and _frames_ok(out, n_frames):
        return {"path": out, "events": m.get("events") or [], "cached": True}
    page.write_text(page_html(sc_obj), encoding="utf-8")
    from playwright.sync_api import sync_playwright
    import motion
    tmp = out.with_name(out.stem + ".part.mov")
    t_start = time.time()
    with motion._PW_START:
        pw = sync_playwright().start()
    proc = None
    try:
        browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none",
                                           "--allow-file-access-from-files"])
        pg = browser.new_page(viewport={"width": OW, "height": OH}, device_scale_factor=1)
        pg.goto(page.resolve().as_uri(), wait_until="load")
        pg.wait_for_function("window.__ready===true", timeout=90000)
        err = pg.evaluate("window.__error || ''")
        if err:
            raise FireError(f"the FIRE overlay page failed: {err[:300]}")
        events = pg.evaluate("window.sfxEvents()") or []
        cmd = ["nice", "-n", "10", "ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(FPS),
               "-c:v", "png", "-i", "-", "-c:v", "qtrle", "-pix_fmt", "argb", "-r", str(FPS), "-f", "mov", str(tmp)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        last_say = time.time()
        for k in range(n_frames):
            pg.evaluate("(t)=>window.renderFrame(t)", k / FPS)
            proc.stdin.write(pg.screenshot(type="png", omit_background=True, clip={"x": 0, "y": 0, "width": OW,
                                                                                   "height": OH}))
            if time.time() - last_say > 20:
                _say(log, f"edit: FIRE overlay {k + 1}/{n_frames} frames")
                last_say = time.time()
        proc.stdin.close()
        rc = proc.wait(timeout=600)
        if rc != 0:
            raise FireError(f"the overlay encoder failed: {proc.stderr.read().decode(errors='replace')[-300:]}")
        proc = None
        browser.close()
    finally:
        if proc is not None:
            try:
                proc.kill()
            except Exception:                           # noqa: BLE001
                pass
        pw.stop()
    if not _frames_ok(tmp, n_frames):
        raise FireError("the FIRE overlay came out short")
    tmp.replace(out)
    sc.write_json(meta, {"key": key, "events": events, "frames": n_frames, "seconds": round(time.time() - t_start, 1)})
    _say(log, f"edit: FIRE overlay drawn — {n_frames} frames in {time.time() - t_start:.0f} s")
    return {"path": out, "events": events, "cached": False}


def _overlay_key(sc_obj: dict, n_frames: int) -> str:
    return _sig([sc_obj, n_frames, VERSION, _stat_tree(ASSETS)])


def page_events(sc_obj: dict, edit: Path, n_frames: int, log=print) -> list:
    """The sounds the overlay's graphics ask for, without drawing a frame (the page is built once and asked); cached
    beside the overlay, and taken from a finished overlay when there is one."""
    edit = Path(edit)
    key = _overlay_key(sc_obj, n_frames)
    m = sc.read_json(edit / "fire_overlay.json", {}) or {}
    if m.get("key") == key and isinstance(m.get("events"), list):
        return m["events"]
    e = sc.read_json(edit / "fire_events.json", {}) or {}
    if e.get("key") == key and isinstance(e.get("events"), list):
        return e["events"]
    page = edit / "fire_overlay.html"
    page.write_text(page_html(sc_obj), encoding="utf-8")
    from playwright.sync_api import sync_playwright
    import motion
    with motion._PW_START:
        pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch(args=["--disable-gpu", "--allow-file-access-from-files"])
        pg = browser.new_page(viewport={"width": OW, "height": OH})
        pg.goto(page.resolve().as_uri(), wait_until="load")
        pg.wait_for_function("window.__ready===true", timeout=90000)
        err = pg.evaluate("window.__error || ''")
        if err:
            raise FireError(f"the FIRE overlay page failed: {err[:300]}")
        events = pg.evaluate("window.sfxEvents()") or []
        browser.close()
    finally:
        pw.stop()
    sc.write_json(edit / "fire_events.json", {"key": key, "events": events})
    return events


def _stat_tree(d: Path) -> list:
    out = []
    for p in sorted(Path(d).glob("*")):
        if p.is_file():
            st = p.stat()
            out.append((p.name, st.st_size, int(st.st_mtime)))
    return out


def _frames_ok(path: Path, n: int) -> bool:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", str(path)], capture_output=True, text=True,
                           timeout=120)
        return int((r.stdout or "0").strip().split(",")[0] or 0) == n
    except Exception:                                   # noqa: BLE001
        return False


# ════════════════════════════════════════════════════════════════════════════════
# the picture pass and the sound
# ════════════════════════════════════════════════════════════════════════════════
def shift_tail(seg: dict) -> str:
    """The ffmpeg tail of a split segment: the picture moves up by its shift (eased in when the block opens on it),
    the paper colour under it (the overlay's paper covers that strip)."""
    s = int(seg.get("fire_shift") or 0)
    if s <= 0:
        return ""
    y = (f"{s}*(1-pow(1-min(t/{ENTER_S},1),3))" if seg.get("fire_anim") else f"{s}")
    return f"pad={W}:{H + SEAM}:0:0:color={PAPER},crop={W}:{H}:0:'{y}'"


def overlay_args(picture: Path, overlay: Path) -> list:
    """ffmpeg inputs + graph that lay the overlay over the joined picture (BT.709, like every Frontier short)."""
    g = (f"[1:v]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[o];"
         f"[0:v][o]overlay=0:{Y0}:format=auto:eof_action=pass,format=yuv420p,"
         f"setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv[v]")
    return ["-i", str(picture), "-i", str(overlay), "-filter_complex", g, "-map", "[v]"]


SOUND_DB = {"fire/whoosh": -1.0, "fire/slide": -4.0}


def sfx_events(events: list, base_db: float) -> list:
    """[(t, name, dB)] in shorts_edit's form from the page's [(t, name, offset dB)]."""
    out = []
    for e in events or []:
        try:
            t, name, off = float(e[0]), str(e[1]), float(e[2] if len(e) > 2 else 0)
        except (TypeError, ValueError, IndexError):
            continue
        out.append((round(t, 3), name, round(base_db + off, 2)))
    return out


def blocks_report(blocks: list) -> list:
    return [{"t0": b["t0"], "t1": b["t1"], "template": b["template"], "enter": b["enter"], "exit": b["exit"],
             "segs": b["segs"], "why": b.get("why", "")} for b in blocks]


# ════════════════════════════════════════════════════════════════════════════════
def _main(argv) -> int:
    if len(argv) >= 2 and argv[0] == "objects":
        got = objects_for(argv[1:])
        for d, g in got.items():
            print(f"{g['path']}  ar={g['ar']}  ${g['usd']:.3f}{' (cached)' if g['cached'] else ''}  {d}")
        return 0
    if len(argv) == 2 and argv[0] == "plan":
        import shorts_edit as se
        job = Path(argv[1])
        shots = sc.load_shots(job)
        words = se.clean_words(sc.load_words(job))
        total = se._probe(job / "voice.mp3")["dur"]
        media = se._resolve_media(job, job / "edit", shots, print)
        segs = se.plan_timeline(shots, words, total, media, {}, {})["segments"]
        p = plan(job, segs, words, sc.read_json(job / "script.json", {}) or {}, shots, {}, log=print)
        print(json.dumps(p, ensure_ascii=False, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
