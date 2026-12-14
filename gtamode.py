"""gtamode.py — GTA6's on-footage game UI, drawn by libass in the final burn pass (no extra render):

  - a filename tag on every screenshot ("Jason_Duval_03.jpg", bottom left) and a source tag on footage ("ROCKSTAR GAMES",
    "TRAILER 2", top left) — the GTAbites reference labels every picture with where it came from;
  - lime highlight circles and boxes on screenshots, on the detail the narration names (one Claude look per picture,
    cached in gta_marks.json);
  - a mission progress bar after each part card ("PART 2 OF 5", lime segments filling).

look.gta = {"tags": true, "highlights": true, "progress": true}. Never raises: a failure leaves the video without it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

LIME = "&H32F4C6&"           # #C6F432 in ASS (BGR)
FONT = "Montserrat ExtraBold"


def _t(s: float) -> str:
    s = max(0.0, s)
    return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"


def _slots(job: Path) -> list:
    """[(start, end, kind, path)] of the finished timeline (plan.json durations laid end to end)."""
    out, t = [], 0.0
    try:
        plan = json.loads((job / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    for e in plan:
        try:
            kind, path, dur = str(e[0]), str(e[1]), float(e[3])
        except (IndexError, TypeError, ValueError):
            continue
        out.append((t, t + dur, kind, path))
        t += dur
    return out


def _cues(job: Path) -> list:
    """[(start, end, text)] from subs.srt."""
    try:
        raw = (job / "subs.srt").read_text(encoding="utf-8")
    except OSError:
        return []
    cues = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", block)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        text = " ".join(block.split("\n")[2:]).strip() if block.count("\n") >= 2 else ""
        cues.append((a, b, text))
    return cues


def _said(cues: list, a: float, b: float) -> str:
    return " ".join(x[2] for x in cues if x[1] > a and x[0] < b).strip()


_STOP = {"The", "This", "That", "And", "But", "So", "Now", "Here", "There", "It", "In", "On", "At", "If", "When", "What",
         "Why", "How", "We", "You", "They", "He", "She", "His", "Her", "One", "Two", "Three", "First", "Then", "Rockstar",
         "GTA", "Number", "Part", "A", "An", "Also", "Even", "Just", "Plus", "Oh", "Yes", "No"}


def _subject(text: str) -> str:
    """The first name-like words of what is said ("Jason Duval", "Vice City"), for a screenshot's filename."""
    text = text or ""
    for m in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b", text):
        words = m.group(1).split()
        before = text[:m.start()].rstrip()
        if (not before or before[-1] in ".!?\"") and len(words) == 1:
            continue                                # a sentence's first word is not a name
        words = [w for w in words if w not in _STOP]
        if words:
            return "_".join(words)
    return "GTA6_Screenshot"


def _source(row: dict) -> str:
    """A footage clip's source tag from the YouTube video it came from: TRAILER 2, GTA ONLINE, IGN, ROCKSTAR GAMES."""
    title, chan = str(row.get("title") or ""), str(row.get("channel") or "")
    m = re.search(r"trailer\s*(\d+)?", title, re.I)
    if m:
        return f"TRAILER {m.group(1)}" if m.group(1) else "TRAILER"
    if re.search(r"gta\s*online", title, re.I):
        return "GTA ONLINE"
    if re.search(r"\b(gta\s*v|gta\s*5)\b", title, re.I) and not re.search(r"gta\s*(vi|6)", title, re.I):
        return "GTA V"
    return re.sub(r"\s+", " ", chan).strip().upper()[:24]


def _era(row: dict) -> tuple:
    """(game, big line) for the game / year tag (the second reference, GameSpot 0:03: a lime bar, "GTA VI" over "2015"):
    the game the clip shows, and its year when the title says one, else what it is (TRAILER 2, the channel)."""
    title = str(row.get("title") or "")
    if re.search(r"red\s*dead|rdr\s*2", title, re.I):
        game = "RDR2"
    elif re.search(r"gta\s*(vi|6)\b|grand theft auto vi", title, re.I):
        game = "GTA VI"
    elif re.search(r"gta\s*online", title, re.I):
        game = "GTA ONLINE"
    elif re.search(r"\bgta\s*(v|5)\b|grand theft auto v\b", title, re.I):
        game = "GTA V"
    else:
        game = ""
    y = re.search(r"\b(19[89]\d|20[0-3]\d)\b", title)
    big = y.group(1) if y else ""
    if not big:
        up = str(row.get("upload_date") or row.get("date") or "")
        big = up[:4] if re.fullmatch(r"20\d\d", up[:4] or "") else ""
    if not big:
        big = _source(row)
        if big == game:
            big = ""
    if not game:
        game, big = (big, "") if big else ("", "")
    return game, big


def _free_until(slots: list, t: float) -> float:
    """The start of the first graphics scene (motion/doc_*) at or after t — the overlays after a part card end there."""
    for a, b, kind, path in slots:
        if a >= t - 0.05 and "/motion/doc_" in path.replace("\\", "/"):
            return a
    return 1e9


MARK_PROMPT = """This is a still from a GTA 6 news video. While it is on screen the narrator says:
"{said}"
The editor will draw a lime box on ONE small detail of this picture and then zoom the camera into it — like a detail
breakdown video ("look at the bag in her hand", "the cop car in the back", "the sign above the store").
Only answer with a box when the words name a SPECIFIC thing that is clearly visible as a SMALL part of the picture: a
person or a face, a vehicle, an object in a hand, a sign, a logo, a weapon, an animal. Its box must be tight around it
and cover at most a fifth of the picture.
Answer {{"box": null}} when the words describe the whole scene (a skyline, a city, a beach, "the map", "the world"), when
the thing named is not visible, when it already fills most of the picture, or when you are not sure.
JSON only: {{"box": [x0, y0, x1, y1], "shape": "circle" | "box", "what": "the thing, 1-4 words"}}
box = fractions of the picture's width and height (0-1); shape "circle" for a small round-ish object or a face, "box"
for a person, a vehicle or a sign."""


def _marks(mv, job: Path, todo: list, log) -> dict:
    """{picture file name: {"box": [...], "shape": ...} | None} — one Claude look per picture, cached."""
    cache_f = job / "gta_marks.json"
    try:
        cache = json.loads(cache_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    # keyed by the whole path: real screenshots are all called cand_01.jpg ... in their own folders
    need = [(p, s) for p, s in todo if str(p) not in cache]
    if need:
        from concurrent.futures import ThreadPoolExecutor

        def look(ps):
            p, said = ps
            try:
                raw = mv.claude_vision(MARK_PROMPT.format(said=said[:400].replace('"', "'")), [Path(p)], max_tokens=140)
                m = re.search(r"\{.*\}", str(raw or ""), re.S)
                d = json.loads(m.group(0)) if m else {}
                box = d.get("box")
                if isinstance(box, list) and len(box) == 4:
                    b = [min(1.0, max(0.0, float(v))) for v in box]
                    area = (b[2] - b[0]) * (b[3] - b[1])
                    # a real detail: not a sliver, not a fifth of the picture or more
                    if b[2] - b[0] >= 0.03 and b[3] - b[1] >= 0.03 and 0.002 <= area <= 0.2:
                        return str(p), {"box": b, "shape": "circle" if d.get("shape") == "circle" else "box",
                                        "what": str(d.get("what") or "")[:40]}
            except Exception as e:                                # noqa: BLE001 - that picture keeps no mark
                log(f"  gta: no mark for {Path(p).name} — {str(e)[:80]}")
            return str(p), None
        with ThreadPoolExecutor(max_workers=4) as ex:
            for name, val in ex.map(look, need):
                cache[name] = val
        try:
            cache_f.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        except OSError:
            pass
    return cache


def _ellipse(w: int, h: int) -> str:
    """An ASS drawing of an ellipse w x h (four beziers)."""
    rx, ry, k = w / 2, h / 2, 0.5523
    cx, cy = rx, ry
    f = lambda v: f"{v:.0f}"
    return (f"m {f(cx)} {f(cy - ry)} b {f(cx + k * rx)} {f(cy - ry)} {f(cx + rx)} {f(cy - k * ry)} {f(cx + rx)} {f(cy)} "
            f"b {f(cx + rx)} {f(cy + k * ry)} {f(cx + k * rx)} {f(cy + ry)} {f(cx)} {f(cy + ry)} "
            f"b {f(cx - k * rx)} {f(cy + ry)} {f(cx - rx)} {f(cy + k * ry)} {f(cx - rx)} {f(cy)} "
            f"b {f(cx - rx)} {f(cy - k * ry)} {f(cx - k * rx)} {f(cy - ry)} {f(cx)} {f(cy - ry)}")


TITLE_FS, TITLE_MIN_FS, TITLE_MAX_W = 132, 64, 1760     # the part title sits at x=80; 1760 px keeps it 80 px off the edge


def _fit_title(mv, text: str) -> tuple:
    """(ASS text, font size) for the part title bottom left: one line at 132 px when it fits, else broken into two
    balanced lines, shrunk until the widest line fits the frame (2026-11-22: "THERE'S AN ACTUAL WRESTLING PROMOTION IN
    THE GAME" ran off the right edge)."""
    meas = mv._font_measure("Montserrat Black", 100) if hasattr(mv, "_font_measure") else (lambda s: len(s) * 58)
    w = lambda s, fs: meas(s) * fs / 100.0
    if w(text, TITLE_FS) <= TITLE_MAX_W:
        return text, TITLE_FS
    words = text.split()
    lines = [text]
    if len(words) > 1:                                   # the break that leaves the two lines closest in width
        lines = min(([" ".join(words[:k]), " ".join(words[k:])] for k in range(1, len(words))),
                    key=lambda p: max(w(p[0], 100), w(p[1], 100)))
    widest = max(w(s, 100) for s in lines) or 1
    fs = max(TITLE_MIN_FS, min(TITLE_FS if len(lines) == 1 else 104, int(TITLE_MAX_W * 100 / widest)))
    return "\\N".join(lines), fs


def ass(mv, job: Path, style: str) -> tuple:
    """(style lines, event lines) for look.gta, or ([], [])."""
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    cfg = look.get("gta")
    if not isinstance(cfg, dict):
        return [], []
    log = getattr(mv, "log", print)
    job = Path(job)
    slots = _slots(job)
    if not slots:
        return [], []
    cues = _cues(job)
    styles = [
        f"Style: GtaTag,{FONT},26,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,1.5,0,1,0,0,7,0,0,0,1",
        f"Style: GtaPill,{FONT},10,&H8C0A0A0A,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
        f"Style: GtaMark,{FONT},10,&HFF000000,&H000000FF,{LIME},&H00000000,0,0,0,0,100,100,0,0,1,5,0,7,0,0,0,1",
        f"Style: GtaBar,{FONT},10,{LIME},&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
        f"Style: GtaBarOff,{FONT},10,&H8CFFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
        f"Style: GtaBarTxt,{FONT},28,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,3,0,1,0,0,4,0,0,0,1",
        # the game / year tag and the item intro (the second reference)
        f"Style: GtaEraS,{FONT},28,&H30FFFFFF,&H000000FF,&H00000000,&H78000000,0,0,0,0,100,100,2,0,1,0,2,7,0,0,0,1",
        f"Style: GtaEraB,Montserrat Black,54,&H00FFFFFF,&H000000FF,&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,3,7,0,0,0,1",
        f"Style: GtaNum,Montserrat Black,400,{LIME},&H000000FF,&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,5,5,0,0,0,1",
        f"Style: GtaCnt,Montserrat Black,112,{LIME},&H000000FF,&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,3,7,0,0,0,1",
        f"Style: GtaCntOf,{FONT},54,&H00FFFFFF,&H000000FF,&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,3,7,0,0,0,1",
        f"Style: GtaTitle,Montserrat Black,132,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,0,6,1,0,0,0,1"]
    events = []
    pill = lambda x, y, w, h: (f"m {x + h // 2} {y} l {x + w - h // 2} {y} b {x + w} {y} {x + w} {y + h} {x + w - h // 2} {y + h} "
                               f"l {x + h // 2} {y + h} b {x} {y + h} {x} {y} {x + h // 2} {y}")
    measure = mv._font_measure(FONT, 26) if hasattr(mv, "_font_measure") else (lambda s: 16 * len(s))

    # tags: a filename on screenshots, a source on footage
    if cfg.get("tags", True):
        src = {}
        try:
            for r in json.loads((job / "youtube" / "clips.json").read_text(encoding="utf-8")):
                if isinstance(r, dict) and r.get("path"):
                    src[Path(r["path"]).name] = _era(r)
        except (OSError, ValueError):
            pass
        n_by = {}
        for a, b, kind, path in slots:
            if b - a < 1.0:
                continue
            if kind == "photo":
                subj = _subject(_said(cues, a, b))
                n_by[subj] = n_by.get(subj, 0) + 1
                text, x, y = f"{subj}_{n_by[subj]:02d}.jpg", 36, 1006
            elif kind == "video" and src.get(Path(path).name) and src[Path(path).name][0]:
                # footage: the game / year tag bottom left — a lime bar, the game small, the year (or source) big
                game, big = src[Path(path).name]
                A, B = _t(a + 0.15), _t(b)
                events.append(f"Dialogue: 7,{A},{B},GtaBar,,0,0,0,,{{\\an7\\pos(0,0)\\fad(150,0)\\p1}}"
                              f"m 44 {958 if big else 990} l 51 {958 if big else 990} 51 1034 44 1034{{\\p0}}")
                if big:
                    events.append(f"Dialogue: 8,{A},{B},GtaEraS,,0,0,0,,{{\\an7\\pos(64,956)\\fad(150,0)}}{game}")
                    events.append(f"Dialogue: 8,{A},{B},GtaEraB,,0,0,0,,{{\\an7\\pos(62,980)\\fad(150,0)}}{big}")
                else:
                    events.append(f"Dialogue: 8,{A},{B},GtaEraB,,0,0,0,,{{\\an7\\pos(62,986)\\fad(150,0)}}{game}")
                continue
            else:
                continue
            w = int(measure(text)) + 40
            events.append(f"Dialogue: 7,{_t(a + 0.15)},{_t(b)},GtaPill,,0,0,0,,{{\\an7\\pos(0,0)\\fad(120,0)\\p1}}{pill(x, y, w, 42)}{{\\p0}}")
            events.append(f"Dialogue: 8,{_t(a + 0.15)},{_t(b)},GtaTag,,0,0,0,,{{\\an7\\pos({x + 20},{y + 6})\\fad(120,0)}}{text}")

    # highlights: one lime circle or box on the detail a screenshot is about
    if cfg.get("static_marks") and hasattr(mv, "claude_vision"):   # the boss 11-19: a still box "does nothing" — the marks zoom (mark_segment)
        todo = [(path, _said(cues, a, b)) for a, b, kind, path in slots
                if kind == "photo" and b - a >= 2.2 and Path(path).exists()]
        marks = _marks(mv, job, todo, log) if todo else {}
        shown = 0
        for a, b, kind, path in slots:
            m = marks.get(str(path)) if kind == "photo" else None
            if not m or b - a < 2.2:
                continue
            x0, y0, x1, y1 = m["box"]
            px, py, pw, ph = int(x0 * 1920), int(y0 * 1080), int((x1 - x0) * 1920), int((y1 - y0) * 1080)
            if m["shape"] == "circle":
                pad = 0.25
                pw2, ph2 = int(pw * (1 + 2 * pad)), int(ph * (1 + 2 * pad))
                shape, cx, cy = _ellipse(pw2, ph2), px + pw // 2, py + ph // 2
                w_, h_ = pw2, ph2
            else:
                shape, cx, cy, w_, h_ = f"m 0 0 l {pw} 0 {pw} {ph} 0 {ph}", px + pw // 2, py + ph // 2, pw, ph
            t0 = a + min(0.7, (b - a) * 0.25)
            events.append(f"Dialogue: 6,{_t(t0)},{_t(b - 0.1)},GtaMark,,0,0,0,,{{\\an5\\pos({cx},{cy})\\fscx70\\fscy70"
                          f"\\t(0,160,\\fscx106\\fscy106)\\t(160,260,\\fscx100\\fscy100)\\fad(60,120)\\p1}}{shape}{{\\p0}}")
            shown += 1
        if todo:
            log(f"  gta: {shown} highlight(s) on {len(todo)} screenshot(s)")

    # the mission progress bar after each part card
    if cfg.get("progress", True):
        cards = [(a, b) for a, b, kind, path in slots if "/chapter_" in path.replace("\\", "/")]
        n = len(cards)
        for i, (a, b) in enumerate(cards):
            s0, s1 = b + 0.4, min(b + 3.6, _free_until(slots, b) - 0.1)
            if s1 - s0 < 1.0:
                continue
            seg_w, gap, x0, y0 = 96, 12, 960 - (n * 96 + (n - 1) * 12) // 2 + 130, 990
            label = f"PART {i + 1} OF {n}"
            lw = int(measure(label) * 28 / 26) + 60
            bx = x0 - lw - 26
            events.append(f"Dialogue: 6,{_t(s0)},{_t(s1)},GtaPill,,0,0,0,,{{\\an7\\pos(0,0)\\fad(200,250)\\p1}}"
                          f"{pill(bx, y0 - 18, lw + 26 + n * (seg_w + gap) + 26, 58)}{{\\p0}}")
            events.append(f"Dialogue: 8,{_t(s0)},{_t(s1)},GtaBarTxt,,0,0,0,,{{\\an4\\pos({bx + 30},{y0 + 11})\\fad(200,250)}}{label}")
            for k in range(n):
                sx = x0 + k * (seg_w + gap)
                done = k <= i
                stl = "GtaBar" if done else "GtaBarOff"
                grow = f"\\clip({sx},{y0},{sx},{y0 + 22})\\t(300,700,\\clip({sx},{y0},{sx + seg_w},{y0 + 22}))" if k == i else ""
                events.append(f"Dialogue: 7,{_t(s0)},{_t(s1)},{stl},,0,0,0,,{{\\an7\\pos(0,0)\\fad(200,250){grow}\\p1}}"
                              f"m {sx} {y0} l {sx + seg_w} {y0} {sx + seg_w} {y0 + 22} {sx} {y0 + 22}{{\\p0}}")

    # the item intro after each part card (the second reference, GameSpot 0:33 and 0:50): the part's number pops big in
    # lime in the middle over a row of dots, then "01 / 05" at the top and the part's name big and white bottom left
    if cfg.get("intro", True):
        cards = [(a, b) for a, b, kind, path in slots if "/chapter_" in path.replace("\\", "/")]
        try:
            titles = [str(c.get("title") or "") for c in json.loads((job / "chapters.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            titles = []
        n = len(cards)
        for i, (a, b) in enumerate(cards):
            p0, p1 = b, b + 0.75
            events.append(f"Dialogue: 9,{_t(p0)},{_t(p1)},GtaNum,,0,0,0,,{{\\an5\\pos(960,500)\\fscx40\\fscy40"
                          f"\\t(0,180,\\fscx112\\fscy112)\\t(180,300,\\fscx100\\fscy100)\\fad(0,220)}}{i + 1}")
            gap = 30
            dx0 = 960 - (n - 1) * gap // 2
            for k in range(n):
                stl = "GtaBar" if k == i else "GtaBarOff"
                cx = dx0 + k * gap
                events.append(f"Dialogue: 9,{_t(p0 + 0.1)},{_t(p1)},{stl},,0,0,0,,{{\\an7\\pos(0,0)\\fad(80,220)\\p1}}"
                              f"m {cx - 8} 720 l {cx + 8} 720 {cx + 8} 736 {cx - 8} 736{{\\p0}}")
            s0, s1 = b + 0.55, min(b + 3.7, _free_until(slots, b) - 0.1)
            if s1 - s0 < 1.0:
                continue
            events.append(f"Dialogue: 8,{_t(s0)},{_t(s1)},GtaCnt,,0,0,0,,{{\\an9\\pos(958,46)\\fad(180,250)}}{i + 1:02d}")
            events.append(f"Dialogue: 8,{_t(s0)},{_t(s1)},GtaCntOf,,0,0,0,,{{\\an7\\pos(976,92)\\fad(180,250)}}/ {n:02d}")
            name = titles[i] if i < len(titles) else ""
            if name:
                text, fs = _fit_title(mv, name.upper())
                events.append(f"Dialogue: 8,{_t(s0 + 0.1)},{_t(s1)},GtaTitle,,0,0,0,,{{\\an1\\move(80,936,80,912,0,320)"
                              f"\\fad(200,250)\\fs{fs}}}{text}")
    return styles, events


# ── the mark that zooms (the boss 2026-11-19: "it should have zooming effect inside the box") ───────────────────────
ZOOM_FILL = 0.55        # the marked detail fills about this share of the frame once the camera is in


def _slot_said(job: Path, idx: int) -> str:
    """What the narration says while timeline slot `idx` is on screen."""
    slots = _slots(job)
    if not 0 <= idx < len(slots):
        return ""
    a, b, _, _ = slots[idx]
    return _said(_cues(job), a, b)


def _ring_png(dest: Path, w: int, h: int, shape: str, line: int = 7) -> Path:
    """The lime box or circle, w x h, transparent inside, as a PNG laid on the picture."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = (198, 244, 50, 255)
    if shape == "circle":
        d.ellipse([line // 2, line // 2, w - 1 - line // 2, h - 1 - line // 2], outline=col, width=line)
    else:
        d.rectangle([line // 2, line // 2, w - 1 - line // 2, h - 1 - line // 2], outline=col, width=line)
    img.save(dest)
    return dest


def mark_segment(mv, image: Path, dur: float, out: Path, job: Path, idx: int, style: str) -> bool:
    """GTA6: a screenshot slot rendered as a detail breakdown — the picture with a slow push, the lime box or circle
    drawn on the detail the narration names, then the camera zooming into that detail (the box zooming with it) and
    holding there. False when the picture has no clear detail for these words (the slot then renders as before)."""
    import subprocess
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    cfg = look.get("gta") if isinstance(look.get("gta"), dict) else {}
    if not cfg.get("highlights", True) or dur < 2.0 or not hasattr(mv, "claude_vision"):
        return False
    log = getattr(mv, "log", print)
    said = _slot_said(job, idx)
    if not said:
        return False
    m = _marks(mv, job, [(str(image), said)], log).get(str(image))
    if not m:
        return False
    x0, y0, x1, y1 = m["box"]
    W, H = 1920, 1080
    # the picture as the frame shows it: cover-cropped to 16:9 — the box is in the picture's own fractions, so it is
    # placed on the cropped picture through the same crop
    from PIL import Image
    try:
        iw, ih = Image.open(image).size
    except Exception:                                             # noqa: BLE001
        return False
    s = max(W / iw, H / ih)
    sw, sh = iw * s, ih * s
    ox, oy = (sw - W) / 2, (sh - H) / 2
    bx0, by0 = x0 * sw - ox, y0 * sh - oy
    bx1, by1 = x1 * sw - ox, y1 * sh - oy
    if bx1 <= 0 or by1 <= 0 or bx0 >= W or by0 >= H:
        return False
    pad = 0.18 if m["shape"] == "circle" else 0.08
    bw, bh = (bx1 - bx0) * (1 + 2 * pad), (by1 - by0) * (1 + 2 * pad)
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    rx, ry = int(max(0, cx - bw / 2)), int(max(0, cy - bh / 2))
    rw, rh = int(min(W - rx, bw)), int(min(H - ry, bh))
    if rw < 30 or rh < 30:
        return False
    zt = max(1.35, min(2.8, ZOOM_FILL / max(rw / W, rh / H)))
    t1 = min(1.1, dur * 0.3)                       # the box is on, then the zoom
    t2 = t1 + 0.65
    tb = max(0.25, t1 - 0.6)
    try:
        import base64
        import io
        import docgfx
        im = Image.open(image).convert("RGB").resize((int(round(sw)), int(round(sh))), Image.LANCZOS)
        im = im.crop((int(ox), int(oy), int(ox) + W, int(oy) + H))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=92)
        sc = {"type": "zoommark", "duration": float(dur), "image": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(),
              "rx": rx, "ry": ry, "rw": rw, "rh": rh, "cx": round(cx, 1), "cy": round(cy, 1), "zt": round(zt, 3),
              "t1": round(t1, 3), "t2": round(t2, 3), "tb": round(tb, 3), "shape": m["shape"]}
        out.unlink(missing_ok=True)
        docgfx.render([(sc, out)], workers=1, look=look)
    except Exception as e:                                       # noqa: BLE001 - the slot renders as before
        log(f"  gta: zoom mark on slot {idx} skipped — {type(e).__name__}: {str(e)[:120]}")
        out.unlink(missing_ok=True)
        return False
    ok = out.exists() and out.stat().st_size > 5000
    if ok:
        log(f"  gta: slot {idx} zooms into {m.get('what') or 'its detail'} ({zt:.1f}x)")
    return ok
