"""MOVIE COUNTDOWN extras (look.movie_fx) — the boss's notes on the first video (2026-11-22), after Top Movies'
"50 Greatest 80s Action Movies" (youtube otZ06V6NQSU, 1:37 "ANDREW DAVIS", 2:22 "TONG PO", 2:26 the teal grid):

    NAME CARDS  The first time an entry's narration names a person, a card comes in bottom left: the name in white
                capitals on a navy box, a thin white outline offset up and right behind it. A real person (director,
                actor, writer, composer...) also gets their photo on the right, in a rounded frame with a soft white
                glow. A character of the film gets the card alone ("NICO TOSCANI").
    GRID        Now and then a still lies on a teal ground of hand-drawn white grid lines that drifts slowly — the
                picture tilted in a thin white border, a blue and a white sheet of paper under it — and slides in from
                the right.

cast(mv, job) -> {entry n: [person]}
    The people each entry's narration names, from one Claude call over the script (cached in movie_cast.json).
apply(mv, plan, segs, job, style) -> segs
    Called by cinema.post_segments once every slot is rendered: the grid slots and the cards are laid onto copies of
    the slots' segments (seg_NNN_grid.mp4 / seg_NNN_card.mp4, redrawn only when their slot or settings change).
    Everything here is an extra: whatever goes wrong is logged and the slot keeps its picture.

    look.movie_fx: {"cards": true, "portraits": true, "card_s": 2.6, "grid_every": 5, "per_entry": 4}
"""
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets" / "moviecountdown"
W, H, FPS = 1920, 1080, 30
ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-color_range", "tv",
       "-r", str(FPS), "-an"]
FONT = HERE / "assets" / "fonts" / "Montserrat-ExtraBold.ttf"
DEFAULTS = {"cards": True, "portraits": True, "card_s": 2.6, "grid_every": 5, "per_entry": 4, "portraits_per_entry": 3,
            "navy": "#1B4775", "teal": "#2C6862", "sheet": "#4E79B8"}
REAL_KINDS = ("director", "actor", "writer", "producer", "composer", "crew", "other")
GRID_BG = ASSETS / "grid_bg.mp4"
GRID_SECS = 24.0


def _log(mv, msg: str) -> None:
    try:
        mv.log(msg)
    except Exception:                                     # noqa: BLE001
        print(msg)


def settings(mv, style: str) -> dict:
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    raw = look.get("movie_fx")
    if not raw:
        return {}
    cfg = dict(DEFAULTS)
    if isinstance(raw, dict):
        cfg.update(raw)
    return cfg


def _fold(s: str) -> list:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", s)


def _ok(p: Path) -> bool:
    return p.exists() and p.stat().st_size > 2000


# ── who the narration names ────────────────────────────────────────────────────────────────────────────────────────
def _entries(job: Path) -> list:
    """[(n, "Title (Year)", text)] — the script's entries in order, from its "## Title (Year)" lines."""
    for name in ("script.chapters.txt", "script.txt"):
        p = Path(job) / name
        if p.exists():
            txt = p.read_text(encoding="utf-8")
            if "\n## " in "\n" + txt:
                break
    else:
        return []
    parts = re.split(r"(?m)^##\s+(.+?)\s*$", txt)
    out = []
    for k in range(1, len(parts) - 1, 2):
        out.append((len(out) + 1, parts[k].strip(), parts[k + 1].strip()))
    return out


CAST_PROMPT = """Below is the narration of a ranked film countdown. Each entry is numbered and starts with its film.

[ENTRIES]

For every entry, list the PEOPLE its narration names by name — directors, actors, writers, producers, composers,
effects and make-up artists — and the CHARACTERS of the film it names. Only names that are written in that entry's
narration, in the order they first appear there. A name that is only part of a title or a thing ("Star Trek II",
"the DeLorean") is not a person.

Answer JSON only:
{"entries": [{"n": 1, "people": [
  {"say": "John McTiernan", "name": "John McTiernan", "kind": "director", "real": true},
  {"say": "Schwarzenegger", "name": "Arnold Schwarzenegger", "kind": "actor", "real": true},
  {"say": "Seth Brundle", "name": "Seth Brundle", "kind": "character", "real": false, "actor": "Jeff Goldblum"}]}]}
- "say": the words EXACTLY as the narration writes them at the first mention (often a surname alone).
- "name": the person's full name as it should be printed on screen (the character's name for a character).
- "kind": director | actor | writer | producer | composer | crew | character | other.
- "real": true for a real person, false for a fictional character.
- "actor": for a character, the real actor who plays them in this film (empty when unsure)."""


def cast(mv, job: Path) -> dict:
    """{entry n: [{"say", "name", "kind", "real", "actor"}]} — cached in movie_cast.json for this exact script."""
    entries = _entries(job)
    if not entries:
        return {}
    sig = hashlib.sha1(json.dumps(entries, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    cache = Path(job) / "movie_cast.json"
    if cache.exists():
        try:
            d = json.loads(cache.read_text(encoding="utf-8"))
            if d.get("sig") == sig:
                return {int(k): v for k, v in (d.get("cast") or {}).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    out = {}
    # long lists go in parts of twelve entries, so no answer is cut short
    for i in range(0, len(entries), 12):
        part = entries[i:i + 12]
        body = "\n\n".join(f"ENTRY {n}: {title}\n{text}" for n, title, text in part)
        raw = ""
        for attempt in range(2):
            try:
                raw = mv.claude(CAST_PROMPT.replace("[ENTRIES]", body)
                                + ("" if attempt == 0 else "\n\nOnly the JSON object, please."),
                                getattr(mv, "UTILITY_MODEL", "claude-sonnet-5"), max_tokens=6000)
                m = re.search(r"\{.*\}", raw or "", re.S)
                d = json.loads(m.group(0)) if m else {}
                for e in d.get("entries") or []:
                    ppl = []
                    for p in e.get("people") or []:
                        if isinstance(p, dict) and str(p.get("say") or "").strip() and str(p.get("name") or "").strip():
                            ppl.append({"say": str(p["say"]).strip(), "name": str(p["name"]).strip(),
                                        "kind": str(p.get("kind") or "other").lower().strip(),
                                        "real": bool(p.get("real", True)), "actor": str(p.get("actor") or "").strip()})
                    out[int(e.get("n") or 0)] = ppl
                break
            except Exception as ex:                       # noqa: BLE001
                _log(mv, f"  movie fx: cast list failed ({type(ex).__name__}: {str(ex)[:100]})")
    if out:
        cache.write_text(json.dumps({"sig": sig, "cast": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def _stream(mv, job: Path):
    """(words, starts) — every spoken word on the voice's clock."""
    srt = Path(job) / "subs.srt"
    cues = mv._parse_srt_full(srt.read_text(encoding="utf-8"))
    try:
        mv._word_clock(Path(job), srt)                    # the clock words.json holds (no hearing again)
    except Exception:                                     # noqa: BLE001 - the letter-weighted estimate then
        pass
    words, starts, _ = mv._spoken_stream(cues)
    return words, starts


def mentions(mv, job: Path, people: dict) -> list:
    """[{t, n, name, kind, real, actor}] — the first time each entry's narration says each person, timed word by word
    inside that entry (chapters.json gives where each entry starts)."""
    try:
        chs = json.loads((Path(job) / "chapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    starts_of = sorted((float(c["t"]), int(c.get("n") or 0)) for c in chs if c.get("t") is not None)
    if not starts_of:
        return []
    words, starts = _stream(mv, job)
    out = []
    for i, (t0, n) in enumerate(starts_of):
        t1 = starts_of[i + 1][0] if i + 1 < len(starts_of) else 1e9
        lo = next((k for k, s in enumerate(starts) if s >= t0 - 0.3), len(starts))
        hi = next((k for k, s in enumerate(starts) if s >= t1), len(starts))
        seen = set()
        for p in people.get(n) or []:
            key = p["name"].lower()
            if key in seen:
                continue
            at = None
            for say in (p["say"], p["name"], p["name"].split()[-1] if p["name"].split() else ""):
                toks = _fold(say)
                if not toks:
                    continue
                for k in range(lo, max(lo, hi - len(toks) + 1)):
                    if words[k:k + len(toks)] == toks:
                        at = starts[k]
                        break
                if at is not None:
                    break
            if at is None:
                continue
            seen.add(key)
            out.append(dict(p, t=round(at, 3), n=n))
    out.sort(key=lambda m: m["t"])
    return out


# ── the pictures ───────────────────────────────────────────────────────────────────────────────────────────────────
def _hex(c: str) -> tuple:
    c = str(c or "#000000").lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def card_png(name: str, dst: Path, navy: str = DEFAULTS["navy"]) -> tuple:
    """The name card: white capitals on a navy box, a white outline offset up and right behind it. (path, w, h, box_x)"""
    from PIL import Image, ImageDraw, ImageFont
    text = re.sub(r"\s+", " ", str(name or "")).strip().upper()
    size = 44
    font = ImageFont.truetype(str(FONT), size)
    while font.getlength(text) > 900 and size > 26:
        size -= 2
        font = ImageFont.truetype(str(FONT), size)
    tw = int(font.getlength(text))
    asc, desc = font.getmetrics()
    px, py = 24, 13
    bw, bh = tw + 2 * px, asc + int(desc * 0.35) + 2 * py
    ox, oy, lw = 26, 34, 3                               # the outline: up and right of the box, 3 px white
    cw, ch = bw + ox + lw, bh + oy + lw
    im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([ox, lw // 2, ox + bw, lw // 2 + bh], outline=(255, 255, 255, 235), width=lw)
    d.rectangle([0, oy, bw, oy + bh], fill=_hex(navy) + (255,))
    d.text((px, oy + py - int(desc * 0.12)), text, font=font, fill=(255, 255, 255, 255))
    im.save(dst)
    return dst, cw, ch


def portrait_png(photo: Path, box, dst: Path, w: int = 400, h: int = 530) -> Path:
    """The person's photo in a rounded frame with a soft white glow (cropped around the person the pick named)."""
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.open(photo).convert("RGB")
    iw, ih = im.size
    try:
        x0, y0, x1, y1 = [float(v) for v in (box or [])][:4]
        x0, x1, y0, y1 = x0 * iw, x1 * iw, y0 * ih, y1 * ih
    except (TypeError, ValueError):
        x0, y0, x1, y1 = iw * 0.2, ih * 0.05, iw * 0.8, ih * 0.95
    asp = w / h
    ch = min(ih, max((y1 - y0) * 1.15, (x1 - x0) * 1.3 / asp))
    cw = ch * asp
    if cw > iw:
        cw, ch = iw, iw / asp
    cx = (x0 + x1) / 2
    left = min(max(0.0, cx - cw / 2), iw - cw)
    top = min(max(0.0, y0 - 0.08 * ch), ih - ch)
    im = im.crop((int(left), int(top), int(left + cw), int(top + ch))).resize((w, h), Image.LANCZOS)
    pad, r, rim = 34, 54, 7
    cw2, ch2 = w + 2 * pad, h + 2 * pad
    out = Image.new("RGBA", (cw2, ch2), (0, 0, 0, 0))
    glow = Image.new("L", (cw2, ch2), 0)
    ImageDraw.Draw(glow).rounded_rectangle([pad - 12, pad - 12, pad + w + 12, pad + h + 12], r + 12, fill=210)
    glow = glow.filter(ImageFilter.GaussianBlur(14))
    out.paste(Image.new("RGBA", (cw2, ch2), (255, 255, 255, 255)), (0, 0), glow)
    rimm = Image.new("L", (cw2, ch2), 0)
    ImageDraw.Draw(rimm).rounded_rectangle([pad - rim, pad - rim, pad + w + rim, pad + h + rim], r + rim, fill=255)
    out.paste(Image.new("RGBA", (cw2, ch2), (248, 248, 250, 255)), (0, 0), rimm)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
    out.paste(im, (pad, pad), mask)
    out.save(dst)
    return dst


def portraits(mv, job: Path, ms: list, cfg: dict) -> dict:
    """{name: (photo, box)} — one checked real photo of each real person a card names (photofx.source_photos; its
    checks: a real photo, no watermark, the caption names them)."""
    import photofx
    want, per = [], {}
    order = {"director": 0, "actor": 1}
    for m in sorted(ms, key=lambda m: (m["n"], order.get(m["kind"], 2), m["t"])):
        if not m.get("real") or m["kind"] not in REAL_KINDS:
            continue
        if per.get(m["n"], 0) >= int(cfg.get("portraits_per_entry") or 3) or any(w["name"] == m["name"] for w in want):
            continue
        per[m["n"]] = per.get(m["n"], 0) + 1
        want.append(m)
    root = Path(job) / "movie_people"

    def one(m):
        slug = re.sub(r"[^a-z0-9]+", "-", m["name"].lower()).strip("-")[:60] or "person"
        role = {"director": "film director", "actor": "actor", "writer": "screenwriter", "composer": "composer",
                "producer": "film producer"}.get(m["kind"], "")
        try:
            got = photofx.source_photos(mv, m["name"], f"{m['name']} {role}".strip(), root / slug, n=1, min_w=420)
            return m["name"], (got[0]["photo"], got[0].get("box")) if got else None
        except Exception as ex:                           # noqa: BLE001 - the card goes without the photo
            _log(mv, f"    movie fx: no photo of {m['name']} — {str(ex)[:90]}")
            return m["name"], None

    out = {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        for name, got in ex.map(one, want):
            if got:
                out[name] = got
    return out


# ── the teal grid ──────────────────────────────────────────────────────────────────────────────────────────────────
def grid_bg(dst: Path = GRID_BG, secs: float = GRID_SECS, teal: str = DEFAULTS["teal"]) -> Path:
    """Hand-drawn white grid lines on teal, drifting slowly up and left — every line wobbles a little in its own way.
    Drawn once with numpy (anti-aliased distance to each line), piped to ffmpeg."""
    import numpy as np
    if _ok(dst):
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    P = 112.0
    X, Y = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    base = np.array(_hex(teal), np.float32)
    white = np.array((236, 242, 240), np.float32)
    n_fr = int(round(secs * FPS))
    tmp = dst.with_suffix(".part.mp4")
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                          "-pix_fmt", "yuv420p", "-color_range", "tv", str(tmp)], stdin=subprocess.PIPE)
    try:
        for f in range(n_fr):
            t = f / FPS
            dx, dy = 7.0 * t, 4.5 * t
            xs, ys = X + dx, Y + dy                       # the paper's own coordinates (it drifts up and left)
            kv = np.floor(xs / P + 0.5)
            wv = 2.6 * np.sin(ys * 0.0105 + kv * 1.7) + 1.3 * np.sin(ys * 0.033 + kv * 4.3)
            dv = np.abs(xs - kv * P - wv)
            kh = np.floor(ys / P + 0.5)
            wh = 2.6 * np.sin(xs * 0.0098 + kh * 2.3) + 1.3 * np.sin(xs * 0.029 + kh * 5.1)
            dh = np.abs(ys - kh * P - wh)
            # line weight changes a little along each line, like a pen
            thv = 1.05 + 0.35 * np.sin(ys * 0.004 + kv * 0.9)
            thh = 1.05 + 0.35 * np.sin(xs * 0.0045 + kh * 1.3)
            a = np.maximum(np.clip(thv + 0.6 - dv, 0, 1), np.clip(thh + 0.6 - dh, 0, 1)) * 0.86
            rgb = base[None, None, :] * (1 - a[..., None]) + white[None, None, :] * a[..., None]
            p.stdin.write(rgb.astype(np.uint8).tobytes())
        p.stdin.close()
        p.wait(timeout=600)
    finally:
        if p.poll() is None:
            p.kill()
    if p.returncode == 0 and _ok(tmp):
        tmp.replace(dst)
    return dst


def grid(seg: Path, dst: Path, dur: float, n: int, cfg: dict) -> bool:
    """The shot tilted in a thin white border, a white and a blue sheet under it, on the drifting teal grid; the stack
    slides in from the right and settles."""
    bg = grid_bg(teal=str(cfg.get("teal") or DEFAULTS["teal"]))
    if not _ok(bg):
        return False
    fw, fh, b = 1290, 726, 9
    sw, sh = fw + 2 * b, fh + 2 * b
    sgn = -1 if n % 2 else 1
    a_p, a_w, a_b = sgn * 2.4, sgn * -3.6, sgn * 1.4    # degrees: the picture, the white sheet, the blue sheet
    rad = lambda a: f"{a * 3.14159265 / 180:.5f}"
    off = (n * 5.3) % max(0.1, GRID_SECS - dur - 0.5)
    slide = "1500*pow(1-min(t/0.42\\,1)\\,3)"
    sheet = str(cfg.get("sheet") or DEFAULTS["sheet"]).lstrip("#")
    fc = (f"[1:v]setpts=PTS-STARTPTS,format=rgba[g];"
          f"[0:v]scale={fw}:{fh}:force_original_aspect_ratio=increase:flags=lanczos,crop={fw}:{fh},setsar=1,"
          f"pad={sw}:{sh}:{b}:{b}:color=white,format=rgba,"
          f"rotate={rad(a_p)}:c=none:ow=rotw({rad(a_p)}):oh=roth({rad(a_p)})[p];"
          f"color=c=0xF3F3F1:s={sw}x{sh}:r={FPS}:d={dur:.3f},format=rgba,"
          f"rotate={rad(a_w)}:c=none:ow=rotw({rad(a_w)}):oh=roth({rad(a_w)})[w];"
          f"color=c=0x{sheet}:s={sw}x{sh}:r={FPS}:d={dur:.3f},format=rgba,"
          f"rotate={rad(a_b)}:c=none:ow=rotw({rad(a_b)}):oh=roth({rad(a_b)})[s];"
          f"color=c=black@0.0:s={sw + 80}x{sh + 80}:r={FPS}:d={dur:.3f},format=rgba,"
          f"geq=r=0:g=0:b=0:a='150*clip(min(min(X\\,W-X)\\,min(Y\\,H-Y))/40\\,0\\,1)',gblur=sigma=18[sh];"
          f"[g][sh]overlay=x='(W-w)/2+36+{slide}':y='(H-h)/2+30':eval=frame[g1];"
          f"[g1][w]overlay=x='(W-w)/2-22+{slide}':y='(H-h)/2+16':eval=frame[g2];"
          f"[g2][s]overlay=x='(W-w)/2+26+{slide}':y='(H-h)/2-12':eval=frame[g3];"
          f"[g3][p]overlay=x='(W-w)/2+{slide}':y='(H-h)/2':eval=frame,format=yuv420p[v]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(seg), "-ss", f"{off:.3f}", "-i", str(bg),
                    "-filter_complex", fc, "-map", "[v]", "-t", f"{dur:.3f}"] + ENC + [str(dst)],
                   check=True, capture_output=True, timeout=600)
    return _ok(dst)


# ── a card on a slot ───────────────────────────────────────────────────────────────────────────────────────────────
def lay_card(seg: Path, dst: Path, dur: float, a: float, b: float, card: tuple, port: Path = None) -> bool:
    """The card (and the photo) over seg between a and b (seconds into the slot): the card slides in from the left
    edge, the photo fades and rises in a beat later, both fade out at b."""
    cpath, cw, ch = card
    x_end, y_card = 118, H - 64 - ch
    slide = f"{x_end}-{cw + x_end + 40}*pow(1-min(max(t-{a:.3f}\\,0)/0.34\\,1)\\,3)"
    inputs = ["-i", str(seg), "-loop", "1", "-t", f"{dur:.3f}", "-i", str(cpath)]
    fc = (f"[1:v]format=rgba,fade=t=out:st={max(a, b - 0.25):.3f}:d=0.25:alpha=1[c];"
          f"[0:v][c]overlay=x='{slide}':y={y_card}:eval=frame:enable='between(t\\,{a:.3f}\\,{b:.3f})'[v1]")
    last = "[v1]"
    if port is not None and Path(port).exists():
        inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(port)]
        pa = a + 0.18
        rise = f"{H - 90}-h+26*pow(1-min(max(t-{pa:.3f}\\,0)/0.4\\,1)\\,3)"
        fc += (f";[2:v]format=rgba,fade=t=in:st={pa:.3f}:d=0.3:alpha=1,"
               f"fade=t=out:st={max(pa, b - 0.25):.3f}:d=0.25:alpha=1[pp];"
               f"{last}[pp]overlay=x=W-w-70:y='{rise}':eval=frame:enable='between(t\\,{pa:.3f}\\,{b:.3f})'[v2]")
        last = "[v2]"
    fc += f";{last}format=yuv420p[v]"
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", fc, "-map", "[v]",
                    "-t", f"{dur:.3f}"] + ENC + [str(dst)], check=True, capture_output=True, timeout=600)
    return _ok(dst)


def _stamp(src: Path, extra) -> str:
    try:
        st = Path(src).stat()
        return hashlib.sha1(json.dumps([Path(src).name, st.st_size, int(st.st_mtime), extra],
                                       ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    except OSError:
        return ""


def _cached(dst: Path, key: str) -> bool:
    k = dst.with_suffix(".key")
    return bool(key) and _ok(dst) and k.exists() and k.read_text(encoding="utf-8").strip() == key


def _keep(dst: Path, key: str) -> None:
    dst.with_suffix(".key").write_text(key, encoding="utf-8")


def apply(mv, plan: list, segs: list, job: Path, style: str) -> list:
    cfg = settings(mv, style)
    if not cfg or not plan:
        return segs
    job = Path(job)
    out = list(segs)
    starts, t = [], 0.0
    for e in plan:
        starts.append(t)
        t += float(e[3])
    marks = []
    # GRID: every grid_every-th still that lasts long enough (never the opening montage's first seconds)
    every = int(cfg.get("grid_every") or 0)
    n_grid = 0
    if every:
        k = 0
        for i, e in enumerate(plan):
            if e[0] != "photo" or out[i] is None or float(e[3]) < 2.4 or starts[i] < 8:
                continue
            k += 1
            if k % every:
                continue
            src = Path(str(out[i]))
            dst = src.with_name(src.stem + "_grid.mp4")
            key = _stamp(src, ["grid", round(float(e[3]), 3), k, cfg.get("teal"), cfg.get("sheet"), 2])
            try:
                if _cached(dst, key) or grid(src, dst, float(e[3]), k, cfg):
                    _keep(dst, key)
                    out[i] = dst
                    n_grid += 1
                    marks.append([round(starts[i], 3), "whoosh", -11.0])
            except Exception as ex:                       # noqa: BLE001 - the slot keeps its picture
                _log(mv, f"  movie fx: grid on slot {i} skipped — {type(ex).__name__}: {str(ex)[-160:]}")
    # NAME CARDS
    n_card = n_port = 0
    if cfg.get("cards", True):
        try:
            ms = mentions(mv, job, cast(mv, job))
        except Exception as ex:                           # noqa: BLE001
            _log(mv, f"  movie fx: no name cards — {type(ex).__name__}: {str(ex)[:140]}")
            ms = []
        card_s = float(cfg.get("card_s") or 2.6)
        per_entry, last_end, placed, used_slots = {}, -99.0, [], set()
        for m in ms:
            if per_entry.get(m["n"], 0) >= int(cfg.get("per_entry") or 4):
                continue
            tm = max(m["t"], last_end + 0.6)
            if tm - m["t"] > 3.0:
                continue                                  # the card before still stands: this one would come late
            i = next((j for j in range(len(plan)) if starts[j] <= tm < starts[j] + float(plan[j][3])), None)
            if i is None:
                continue
            if plan[i][0] not in ("video", "photo") or out[i] is None or float(plan[i][3]) - (tm - starts[i]) < 1.4:
                # on a rank card, or the slot ends in a moment: the next picture slot carries it from its start
                j = i + 1
                if j >= len(plan) or plan[j][0] not in ("video", "photo") or out[j] is None or starts[j] - m["t"] > 3.0:
                    continue
                i, tm = j, starts[j] + 0.05
            if i in used_slots:                           # one card a slot
                continue
            a = max(0.0, tm - starts[i])
            b = min(float(plan[i][3]) - 0.04, a + card_s)
            if b - a < 1.3:
                continue
            placed.append((m, i, a, b))
            used_slots.add(i)
            per_entry[m["n"]] = per_entry.get(m["n"], 0) + 1
            last_end = starts[i] + b
        # photos only of the people whose card is placed (a 50-film list names far more than it shows)
        pics = portraits(mv, job, [p[0] for p in placed], cfg) if (placed and cfg.get("portraits", True)) else {}
        cdir = job / "movie_people" / "_cards"
        cdir.mkdir(parents=True, exist_ok=True)
        for m, i, a, b in placed:
            slug = re.sub(r"[^a-z0-9]+", "-", m["name"].lower()).strip("-")[:60] or "name"
            try:
                card = card_png(m["name"], cdir / f"{slug}.png", str(cfg.get("navy") or DEFAULTS["navy"]))
                port = None
                if m["name"] in pics:
                    photo, box = pics[m["name"]]
                    port = portrait_png(Path(photo), box, cdir / f"{slug}_photo.png")
                src = Path(str(out[i]))
                dst = src.with_name(src.stem + "_card.mp4")
                key = _stamp(src, ["card", m["name"], round(a, 3), round(b, 3), bool(port), cfg.get("navy"), 3])
                if _cached(dst, key) or lay_card(src, dst, float(plan[i][3]), a, b, card, port):
                    _keep(dst, key)
                    out[i] = dst
                    n_card += 1
                    n_port += bool(port)
                    marks.append([round(starts[i] + a, 3), "whoosh", -14.0])
            except Exception as ex:                       # noqa: BLE001 - the slot keeps its picture
                _log(mv, f"  movie fx: card for {m['name']} skipped — {type(ex).__name__}: {str(ex)[-160:]}")
    if marks:
        f = job / "cut_marks.json"
        try:
            old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
        except (OSError, ValueError):
            old = []
        f.write_text(json.dumps(sorted(old + marks)), encoding="utf-8")
    _log(mv, f"movie fx: {n_card} name card(s) ({n_port} with the person's photo), {n_grid} still(s) on the teal grid")
    return out
