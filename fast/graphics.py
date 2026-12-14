#!/usr/bin/env python3
"""fast/graphics.py — the SURGE (FAST style) graphics: the refs' flat "hand-made" devices as kit scenes.

Cards (life stack, card montage, count card, handles card, flipbook, photo deck), type as the picture (canvas +
paper punch word, karaoke page, polarity title card, footage-in-letters, giant-letter flash, hero word, figure,
terminal insert) and documents (headline on a dimmed plate, article macro, card rise + punch-in, strip stack /
list reveal) — STEPPED at 7.5-12 fps like the refs (bible FAST_STYLE.md §2.8, §9), rendered with shutter 1.

The JavaScript: assets/kits/surge.js + assets/kits/surge/{core,cards,type,hero,docs}.js. kits.py registers
KITS["surge"] = KIT_ENTRY and calls prep() for every surge scene (two small hooks), so the kit renders through the
normal kits.render(); fast/render.py calls render() here for its EDL items of kind "kit".

API
    KIT_ENTRY                      the kits.py entry (fonts, palette, types, min_s, libs, prompt = director lines)
    prompt_lines()                 the director's device menu (same text as KIT_ENTRY["prompt"])
    needs(sc) -> [request]         pictures a scene wants: {"field", "n", "desc", "kind": still|doc|plate}
    fill(sc, field, paths)         put supplied media (stills, video pieces, a headlines.capture dict) on the scene
    frames(sc) -> int              the device's natural length in frames (its own rhythm), for the timeline
    text_zone(sc) -> (y0, y1)|None the band of words the graphic writes on screen (caption must yield / move)
    prep(sc) -> sc                 shutter 1, skin/accent defaults, every path inlined (videos -> their middle frame)
    render([(sc, out_mp4)])        kits.render("surge", ...) — Chromium: run under ~/pharos3d/gpurun.py on the Mac

CLI
    /usr/bin/python3 fast/graphics.py preview [type|all] [--pics DIR] [--out DIR]
    /usr/bin/python3 fast/graphics.py compare <type> [--pics DIR]   -> cmp_<type>.jpg beside the ref frames
"""
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FPS = 30
W, H = 1920, 1080
CACHE = Path(os.environ.get("FRONTIER_SURGE_CACHE", str(Path.home() / ".frontier" / "surge_media")))
ACCENTS = {"orange": "#CC510F", "olive": "#A49404", "lime": "#8C9C04", "blue": "#0F13FC", "grey": "#9A9A9A"}

# type -> (natural frames, min frames, max frames); natural lengths measured on the refs
NATURAL = {
    "canvas": (6, 1, 36), "page": (18, 3, 45), "titlecard": (10, 6, 16), "letters": (12, 8, 20), "giant": (1, 1, 3),
    "hero": (14, 10, 40), "figure": (20, 12, 45), "terminal": (5, 3, 8),
    "lifestack": (38, 20, 54), "montage": (40, 18, 54), "countcard": (39, 24, 54), "handles": (14, 10, 28),
    "flipbook": (30, 12, 40), "deck": (24, 16, 40), "collage": (9, 6, 14),
    "headline": (30, 18, 54), "article": (46, 24, 60), "cardrise": (49, 36, 60), "stack": (24, 14, 45),
    "slabs": (30, 18, 60), "triptych": (8, 6, 12),     # fix-graphics 10-14: the record line's scale shot (scale.js)
}

PROMPT = """- graphic — a SURGE device (0.03-2 s; the FAST edit keeps cutting around it). Pictures are fetched for you:
  `of` = one search description for a CLASS of pictures (n of them, all different), `query` = one picture, `doc` = a real
  article/headline to capture (search words). Text fields hold ONLY words the narration says or a real headline. One of:
  {"tool": "graphic", "cue": 1, "words": "...", "type": "lifestack", "of": "photos of Marie Curie from old age back to childhood", "n": 16}
  {"tool": "graphic", "cue": 2, "words": "...", "type": "montage", "skin": "glow", "of": "city skylines at night, a different city each", "n": 12}
  {"tool": "graphic", "cue": 3, "words": "...", "type": "countcard", "of": "cargo ships leaving port, a different ship each", "n": 13}
  {"tool": "graphic", "cue": 4, "words": "...", "type": "handles", "of": "portraits of the company's founders", "n": 8}
  {"tool": "graphic", "cue": 5, "words": "...", "type": "flipbook", "of": "close-up macro of a 1000 koruna banknote, identically framed", "n": 10}
  {"tool": "graphic", "cue": 6, "words": "...", "type": "deck", "of": "central bank headquarters facades, one per bank", "n": 4}
  {"tool": "graphic", "cue": 7, "words": "...", "type": "canvas", "ground": "white", "word": "Not once.", "scale": 3.2}
  {"tool": "graphic", "cue": 8, "words": "...", "type": "page", "ground": "disc", "line": "and almost nobody noticed"}
  {"tool": "graphic", "cue": 9, "words": "...", "type": "titlecard", "text": "Experts warned"}
  {"tool": "graphic", "cue": 10, "words": "...", "type": "letters", "text": "NO", "of": "two photos: the founder's face, the launch pad", "n": 2}
  {"tool": "graphic", "cue": 11, "words": "...", "type": "giant", "letters": "M", "query": "the person being named, interview still"}
  {"tool": "graphic", "cue": 12, "words": "...", "type": "hero", "word": "silence."}
  {"tool": "graphic", "cue": 13, "words": "...", "type": "figure", "value": "4,000 tonnes", "sub": "of gold in one vault"}
  {"tool": "graphic", "cue": 14, "words": "...", "type": "terminal", "digits": "1969"}
  {"tool": "graphic", "cue": 15, "words": "...", "type": "headline", "doc": "search words for the real article", "headline": "<the real headline, word for word>", "mark": "<2-4 of its words the narration says>", "query": "a plate: the object the headline is about"}
  {"tool": "graphic", "cue": 16, "words": "...", "type": "article", "doc": "search words for the real report", "text": "<the real sentence(s) of the article>", "marks": ["<the name said>", "<the figure said>"]}
  {"tool": "graphic", "cue": 17, "words": "...", "type": "cardrise", "doc": "search words for the real article", "headline": "<the real headline, word for word>", "query": "the article's subject, one photo"}
  {"tool": "graphic", "cue": 18, "words": "...", "type": "stack", "ground": "black", "items": [{"head": "<real headline 1>", "sub": "<its outlet>"}, {"head": "<real headline 2>"}, {"head": "<real headline 3>"}]}
  {"tool": "graphic", "cue": 19, "words": "...", "type": "stack", "ground": "white", "items": ["students", "workers", "pensioners"]}
  {"tool": "graphic", "cue": 20, "words": "...", "type": "collage", "of": "the subject at work, then textures of the topic", "n": 9}
  WHEN (laws of the style — max 1 device per ~4 s, never the same device twice within 20 s):
  lifestack = "his whole life", "all her life", a lifetime — photos stepping BACK in age, 1-3 f each (GLOW);
  montage = a plural, "every X", an enumeration in one breath — 10-14 instances, a new picture every 2-4 f;
  countcard = a count ("over 400 times") — one tall card swapping instances, then rushing the lens;
  handles = "designed / built / watched" a person or product — a card with design-tool corner handles, canvas flips;
  flipbook = a money figure or one object class — banknotes of the narration's currency, logos of one era, 2-3 f each;
  deck = a list of institutions — photos landing on a deck; canvas = a breath frame or (PAPER) the punch word alone
  at 2x/3.2x after a rhetorical setup; page = the section-turn line written on paper, karaoke (the caption yields);
  titlecard = the 1-3-word set-up before a rebuttal ("They said"), polarity flips; letters = the thesis/rebuttal word
  ("NO") as huge letters full of footage; giant = 1-frame flash of the next key word's first letters over its photo;
  hero = the key noun of the hook's named reveal, once (comet + tracking box); figure = a record / money / size number
  as the shot; terminal = a 3-8 f tech insert on a technical word; headline = a hard-fact sentence backed by a REAL
  headline (dimmed plate + highlighter on the noun said); article = quoting a report — the real paragraph in macro with
  1-2 sweeps; cardrise = "here is the proof" headline card, then a punch-in; stack = an evidence pile ("everyone
  depends on it") of real headlines, or a spoken list of 2-5 short items landing one per word (times);
  collage = the hook's exit (engine-placed): the subject's card over scattered cut-outs, the ground swapping.
  skin "glow" (dark plum, white glow, serif) or "paper" (white pages, highlighter, grotesk) comes from the video's look.
  Never: maps, charts, icons, emoji, lower thirds, logos of the channel, invented headlines or figures."""

KIT_ENTRY = {
    "label": "SURGE",
    "fonts": [("Kit Sans", "InterVar.ttf", "100 900", "normal"), ("Kit Slab", "DMSerifDisplay.ttf", "400", "normal"),
              ("Kit Didone", "PlayfairDisplay.ttf", "400 900", "normal"), ("Kit Serif", "Lora-Italic.ttf", "400 700", "italic"),
              ("Kit Mono", "ShareTechMono.ttf", "400", "normal"), ("Kit Term", "VT323.ttf", "400", "normal")],
    "palette": {"plum": "#120C10", "beat": "#0A0C0C", "paper": "#FEFEFE", "ink": "#FCFCFB", "hud": "#9F515E",
                "accent": "#CC510F", "phosphor": "#74F2B0"},
    "types": {t: round(v[0] / FPS, 3) for t, v in NATURAL.items()},
    "min_s": {t: round(v[1] / FPS, 3) for t, v in NATURAL.items()},
    "libs": ["surge/core.js", "surge/cards.js", "surge/type.js", "surge/hero.js", "surge/docs.js", "surge/scale.js"],
    "prompt": PROMPT,
}
PICS = {"lifestack": 16, "montage": 12, "countcard": 13, "handles": 8, "flipbook": 10, "deck": 4, "letters": 2,
        "collage": 9, "triptych": 3}
TEXT_ZONES = {"headline": (0.36, 0.62), "titlecard": (0.36, 0.66), "letters": (0.14, 0.86), "hero": (0.38, 0.62),
              "figure": (0.38, 0.62), "page": (0.46, 0.56), "terminal": (0.25, 0.75), "article": (0.0, 1.0),
              "cardrise": (0.15, 0.85), "giant": (0.0, 1.0)}


def prompt_lines() -> str:
    return PROMPT


def needs(sc: dict) -> list:
    """The pictures a director scene asks for, for fast/sources.py (a burst shot of n distinct same-class pictures)."""
    t, out = str(sc.get("type") or ""), []
    if t in PICS and not sc.get("images"):
        out.append({"field": "images", "n": int(sc.get("n") or PICS[t]), "desc": str(sc.get("of") or sc.get("query") or ""),
                    "kind": "still"})
    if t in ("giant", "headline", "cardrise") and sc.get("query") and not (sc.get("plate") or sc.get("image")):
        out.append({"field": "plate" if t != "cardrise" else "image", "n": 1, "desc": str(sc["query"]), "kind": "plate"})
    if t in ("headline", "article", "cardrise") and sc.get("doc") and not str(sc.get("doc")).lower().endswith(
            (".png", ".jpg", ".jpeg", ".webp")):
        out.append({"field": "doc", "n": 1, "desc": str(sc["doc"]), "kind": "doc"})
    return out


def fill(sc: dict, field: str, media) -> dict:
    """Supplied media onto a scene: a list of paths (stills or video pieces; dicts with "path" + "start"/"dur" are
    fine), or for field "doc" a headlines.capture() dict + its png ({"png": path, "lines": [...], "img_w", "img_h"})."""
    if field == "doc" and isinstance(media, dict):
        sc["doc"] = str(media.get("png") or media.get("path") or "")
        sc["doc_lines"] = media.get("lines") or []
        if not sc.get("headline") and media.get("text"):
            sc["headline"] = media["text"]                     # the real headline, never retyped by the director
        return sc
    items = media if isinstance(media, list) else [media]
    paths = [m.get("path") if isinstance(m, dict) else m for m in items]
    paths = [str(p) for p in paths if p]
    if field in ("plate", "image"):
        sc[field] = paths[0] if paths else ""
    else:
        sc[field] = paths
    return sc


def frames(sc: dict) -> int:
    """The device's natural length in frames: its rhythm (2-3 f per picture) times its pictures, inside its bounds."""
    t = str(sc.get("type") or "canvas")
    nat, lo, hi = NATURAL.get(t, (12, 1, 60))
    n = len(sc.get("images") or []) or int(sc.get("n") or 0)
    if t == "lifestack" and n:
        nat = int(n * 2.5)
    elif t == "montage" and n:
        nat = int(n * (3.75 if str(sc.get("skin")) == "paper" else 3.0))
    elif t == "countcard" and n:
        nat = int(n * 2.3) + 10
    elif t == "flipbook" and n:
        nat = int(n * 2.5)
    elif t == "stack" and sc.get("items"):
        nat = 4 * len(sc["items"]) + 8
    return max(lo, min(hi, nat))


def text_zone(sc: dict):
    """(y0, y1) as fractions of H where the graphic writes words; the caption yields there (bible §4.0 / law 5)."""
    t = str(sc.get("type") or "")
    if t == "canvas":
        return (0.42, 0.58) if sc.get("word") else None
    if t == "stack" and sc.get("items"):
        return (0.2, 0.8)
    return TEXT_ZONES.get(t)


# ── media: every path becomes a data URI the page can show (videos give their middle frame) ──────────────────────
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
IMAGE = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def _key(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def _still(path: str, at: float = None) -> Path:
    """A video piece's frame (its middle, or `at` s) as a JPEG in the cache; an image path comes back as is."""
    p = Path(path)
    if p.suffix.lower() not in VIDEO:
        return p
    st = p.stat()
    out = CACHE / f"v_{_key(p, st.st_size, st.st_mtime, at)}.jpg"
    if not out.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        if at is None:
            try:
                d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                          str(p)], capture_output=True, text=True, timeout=30).stdout.strip() or 0)
            except (ValueError, subprocess.SubprocessError):
                d = 0.0
            at = d / 2
        subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, at):.3f}", "-i", str(p),
                        "-frames:v", "1", "-q:v", "3", str(out)], capture_output=True, timeout=60)
    return out


def _uri(path, max_w: int = 1280, at: float = None) -> str:
    """A local picture as a JPEG data URI no wider than max_w (cached); "" when it cannot be read."""
    if not path or str(path).startswith("data:"):
        return str(path or "")
    try:
        from PIL import Image
        p = _still(str(path), at)
        if not p.exists():
            return ""
        st = p.stat()
        out = CACHE / f"u_{_key(p, st.st_size, st.st_mtime, max_w)}.jpg"
        if not out.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            im = Image.open(p).convert("RGB")
            if im.width > max_w:
                im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
            im.save(out, "JPEG", quality=88)
        return "data:image/jpeg;base64," + base64.b64encode(out.read_bytes()).decode()
    except Exception:                                       # noqa: BLE001 - a picture never fails the scene
        return ""


def _doc_frame(doc: str, lines: list, mode: str) -> tuple:
    """A headlines.capture png framed for the device: "macro" = 16:9 crop where the lines are ~200 px tall (P-ARTICLE-
    MACRO), "card" = the headline area for a card. Returns (data URI, boxes in the framed picture's px)."""
    from PIL import Image
    im = Image.open(doc).convert("RGB")
    ls = [l for l in (lines or []) if isinstance(l, dict) and l.get("w")] or [{"x": im.width * 0.1, "y": im.height * 0.3,
                                                                              "w": im.width * 0.6, "h": im.height * 0.06}]
    if mode == "macro":
        s = 200.0 / max(8.0, float(ls[0]["h"]))
        cw, ch = W / s, H / s
        x0 = max(0.0, min(im.width - cw, float(ls[0]["x"]) - cw * 0.12))
        y0 = max(0.0, min(im.height - ch, float(ls[0]["y"]) - ch * 0.38))
        crop = im.crop((round(x0), round(y0), round(x0 + cw), round(y0 + ch))).resize((W, H), Image.LANCZOS)
        boxes = [[(float(l["x"]) - x0) * s, (float(l["y"]) - y0) * s, float(l["w"]) * s, float(l["h"]) * s] for l in ls[:2]]
    else:
        top = max(0, int(float(ls[0]["y"]) - 60))
        crop = im.crop((0, top, im.width, min(im.height, top + int(im.width * 0.8))))
        crop = crop.resize((1100, round(crop.height * 1100 / crop.width)), Image.LANCZOS)
        boxes = []
    buf = io.BytesIO()
    crop.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), boxes


def prep(sc: dict) -> dict:
    """What kits._with_props does for a surge scene: shutter 1 (the stepped law), defaults, every picture inlined."""
    sc = dict(sc)
    sc["shutter"] = 1
    sc["skin"] = "paper" if str(sc.get("skin") or "").lower() == "paper" else "glow"
    if str(sc.get("accent") or "").lower() in ACCENTS:
        sc["accent"] = ACCENTS[str(sc["accent"]).lower()]
    t = str(sc.get("type") or "")
    full = t in ("flipbook", "giant", "headline", "letters", "lifestack")
    if isinstance(sc.get("images"), list):
        sc["images"] = [u for u in (_uri(p, 1920 if full else 1280) for p in sc["images"]) if u]
    for k in ("plate", "image"):
        if sc.get(k):
            sc[k] = _uri(sc[k], 1920)
    if sc.get("doc") and not str(sc["doc"]).startswith("data:"):
        if Path(str(sc["doc"])).is_file():
            try:
                uri, boxes = _doc_frame(str(sc["doc"]), sc.get("doc_lines") or [], "macro" if t == "article" else "card")
                sc["doc"] = uri
                if t == "article" and boxes and not sc.get("boxes"):
                    sc["boxes"] = boxes
            except Exception:                               # noqa: BLE001 - the device falls back to typeset text
                sc.pop("doc", None)
        else:
            sc.pop("doc", None)                             # search words only: nothing captured, typeset instead
    sc.pop("doc_lines", None)
    for it in sc.get("items") or []:
        if isinstance(it, dict) and it.get("image"):
            it["image"] = _uri(it["image"], 900)
    return sc


def render(jobs: list, workers: int = 1, look: dict = None) -> list:
    """[(scene, out_mp4)] -> the device clips (exact frames @30 fps). Chromium: on the Mac run the caller under
    /usr/bin/python3 ~/pharos3d/gpurun.py <label> nice -n 10 ..., one heavy job at a time."""
    import kits
    if "surge" not in kits.KITS:
        kits.KITS["surge"] = KIT_ENTRY
    ready = []
    for sc, out in jobs:
        sc = prep(sc)
        sc["kit"] = "surge"
        sc["duration"] = float(sc.get("duration") or frames(sc) / FPS)
        ready.append((sc, out))
    return kits.render("surge", ready, workers=workers, look=look)


def samples(pics_dir: str = "") -> list:
    """One scene of every type from the prompt's own examples (+ test pictures from a folder, when given)."""
    import re
    pool = sorted(str(p) for p in Path(pics_dir).rglob("*") if p.suffix.lower() in IMAGE) if pics_dir else []
    out = []
    for line in PROMPT.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            sc = json.loads(line)
        except ValueError:
            continue
        sc = {k: v for k, v in sc.items() if k not in ("tool", "cue", "words")}
        for k, v in list(sc.items()):
            if isinstance(v, str) and re.fullmatch(r"<[^>]*>", v):
                sc[k] = "Lorem headline set in the real article's words"
        if pool:
            for r in needs(sc):
                if r["kind"] != "doc":
                    k = len(out) * 7
                    fill(sc, r["field"], [pool[(k + i) % len(pool)] for i in range(r["n"])])
        sc["duration"] = frames(sc) / FPS
        out.append(sc)
    return out


def _main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="fast/graphics.py")
    ap.add_argument("cmd", choices=["preview", "prompt"])
    ap.add_argument("only", nargs="?", default="all")
    ap.add_argument("--pics", default="")
    ap.add_argument("--out", default=str(ROOT / "preview" / "kits"))
    ap.add_argument("--skin", default="")
    a = ap.parse_args(argv)
    if a.cmd == "prompt":
        print(PROMPT)
        return 0
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for i, sc in enumerate(samples(a.pics)):
        if a.only != "all" and sc["type"] != a.only:
            continue
        if a.skin:
            sc["skin"] = a.skin
        mp4 = out / f"surge_{sc['type']}_{i:02d}.mp4"
        mp4.unlink(missing_ok=True)
        jobs.append((sc, mp4))
    render(jobs, workers=1)
    for sc, mp4 in jobs:
        print(f"{sc['type']:10s} {round(sc['duration'] * FPS):3d} f -> {mp4}")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))


# ── the bridge to fast/timeline.py: its cut items (device names) -> surge scenes -> frame-exact clips ─────────────
DEVICE_ALIAS = {"card_montage": "montage", "count_card": "countcard", "life_stack": "lifestack", "photo_deck": "deck",
                "hero_word": "hero", "collage": "collage", "flipbook": "flipbook", "money_macro": "flipbook",
                "handles_card": "handles", "type_slam": "letters", "title_polarity": "titlecard", "giant_letter": "giant",
                "terminal_insert": "terminal", "strip_stack": "stack", "headline_dim": "headline",
                "article_rise": "cardrise", "article_macro": "article", "paper_page": "page", "figure": "figure",
                "scale_slabs": "slabs", "triptych": "triptych"}


def from_item(it: dict, family: str = "glow", pictures=None, accent: str = "") -> dict:
    """A timeline cut item ({id, f0, f1, device | src "kit:<device>", noun, words, frames, n, ...}) as a surge scene,
    or None when the item is not a kit device. pictures = the supplied stills (paths) for its images/plate."""
    dev = str(it.get("device") or "")
    src = str(it.get("src") or "")
    if src.startswith("kit:"):
        dev = src[4:] or dev
    t = DEVICE_ALIAS.get(dev, dev if dev in NATURAL else "")
    if not t:
        return None
    n = max(1, int(it.get("f1", 0)) - int(it.get("f0", 0)))
    sc = {"type": t, "skin": "paper" if family == "paper" else "glow", "duration": n / FPS}
    if accent:
        sc["accent"] = accent
    lens = [int(x) for x in (it.get("frames") or []) if int(x) > 0]
    if len(lens) > 1 and t in ("lifestack", "montage", "countcard", "flipbook"):
        sc["cadence"] = lens                                 # the timeline's own image lengths, frame for frame
    pics_ = [p for p in (pictures or []) if p]
    if t in ("giant", "headline"):
        if pics_:
            sc["plate"] = pics_[0]
    elif pics_:
        sc["images"] = pics_
    word = str(it.get("noun") or it.get("word") or "").strip()
    if t in ("hero", "figure", "titlecard", "letters", "giant", "canvas"):
        key = {"hero": "word", "figure": "value", "titlecard": "text", "letters": "text", "giant": "letters", "canvas": "word"}[t]
        sc[key] = str(it.get(key) or word)
    if t == "page":
        sc["line"] = str(it.get("line") or it.get("words") or word)
    for k in ("ground", "items", "headline", "mark", "marks", "text", "sub", "doc", "doc_lines", "times", "lead", "flips",
              "slabs"):
        if it.get(k) is not None:
            sc[k] = it[k]
    return sc


def render_items(items: list, pictures: dict, out_dir, family: str = "glow", accent: str = "", log=print) -> dict:
    """Every kit item of a cut list rendered as its own clip. pictures = {item id: [paths]}.
    Returns {item id: {"path", "type": "video", "prestepped": True}} for timeline.render_cuts' media map — the clip
    is already stepped and carries its own per-image cadence, so it must NOT be re-stepped to 10/12 fps."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs, ids = [], []
    for it in items:
        sc = from_item(it, family, pictures.get(it.get("id")) if isinstance(pictures, dict) else None, accent)
        if not sc:
            continue
        key = _key(json.dumps(sc, sort_keys=True, default=str))
        mp4 = out_dir / f"surge_{sc['type']}_{key}.mp4"
        if not (mp4.exists() and mp4.stat().st_size > 10_000):
            jobs.append((sc, mp4))
        ids.append((it.get("id"), mp4))
    if jobs:
        log(f"surge: rendering {len(jobs)} graphic(s)")
        render(jobs, workers=1)
    return {i: {"path": str(p), "type": "video", "prestepped": True} for i, p in ids if p.exists()}
