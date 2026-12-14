#!/usr/bin/env python3
"""layouts.py — split screens and photos on a moving background, laid over a finished timeline's segments.

A celebrity channel's edit breathes between full-frame footage, plain photos and two other looks:

    SPLIT SCREENS — two neighbouring slots shown side by side (their seam feathered), or four in a 2x2 grid on white.
        The slots keep their place on the voice's clock: the split is drawn once over the slots' joined length and cut
        back into one piece per slot, so slot k still starts where it did, it just shares the frame with its
        neighbours. Each panel plays its own slot stretched to the split's length (slowed, never looped).
    PHOTOS ON A MOVING BACKGROUND — a real photo slot drawn small, in a light grey frame with a soft shadow, over a
        slow drifting field of cyan particles (assets/celebrity/bg_particles.mp4, drawn here once).

A channel turns it on with `look.cinema.layouts` in its style file:

    "layouts": {"splits_per_min": 3, "four_every": 3, "bg_per_min": 2.5, "skip_s": 7}

and every split and framed photo leaves a sound mark in job/cut_marks.json (sfx.cues reads it): a swipe on a split,
a click on a framed photo. Everything here is an extra: whatever goes wrong is logged, and the slot keeps its picture.
"""

import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
W, H, FPS = 1920, 1080, 30
# untagged, like every other segment: a colour-tagged piece beside untagged ones froze the finishing pass (soundbites.ENC)
ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), "-an"]
ASSETS = HERE / "assets" / "celebrity"
BG = ASSETS / "bg_particles.mp4"
SEAM = ASSETS / "seam_mask.png"
SLOW_MAX = 2.4          # a panel is slowed at most this much; past it, its last frame holds
SPLIT2 = (3.2, 14.0)    # a two-panel split lasts this long, shortest and longest
SPLIT4 = (4.5, 18.0)    # ...a four-panel one
PHOTO_BG = (2.4, 14.0)  # a framed photo slot, shortest and longest


def _log(mv, msg: str) -> None:
    (mv.log if mv is not None and hasattr(mv, "log") else print)(msg)


def _run(args: list) -> None:
    subprocess.run(args, check=True, capture_output=True)


def _ok(p: Path) -> bool:
    return p.exists() and p.stat().st_size > 2000


# ── the drawn assets ───────────────────────────────────────────────────────────────────────────────────────────────
def particles(dst: Path = BG, secs: float = 12.0, w: int = 1920, h: int = 1080) -> Path:
    """A seamless loop of cyan particles drifting out of the dark on a slow diagonal, nearer ones larger, brighter and
    with longer trails — the 'digital' ground the reference edit sets its photos on. Drawn with numpy, piped to ffmpeg."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    dst.parent.mkdir(parents=True, exist_ok=True)
    n_fr = int(round(secs * FPS))
    rng = np.random.default_rng(7)
    n = 1300
    depth = rng.uniform(0.3, 1.0, n)
    x0, y0 = rng.uniform(0, w, n), rng.uniform(0, h, n)
    # every particle crosses the frame a whole number of times per loop, so the last frame meets the first
    laps = np.maximum(1, np.round(depth * 3)).astype(int)
    dx, dy = 0.86, 0.5                                     # the drift's direction (down and to the right)
    span = w * dx + h * dy
    tw = rng.uniform(0, 2 * np.pi, n)
    proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                             "-r", str(FPS), "-i", "-", "-vf", "gblur=sigma=0.6", *ENC, str(dst)], stdin=subprocess.PIPE)
    base = Image.new("RGB", (w, h), (6, 20, 26))
    gd = ImageDraw.Draw(base)
    for yy in range(0, h, 4):                              # a faint vertical falloff: darker at the edges
        k = 1 - abs(yy / h - 0.5) * 1.4
        gd.line([(0, yy), (w, yy + 3)], fill=(int(4 + 8 * k), int(14 + 16 * k), int(18 + 20 * k)), width=4)
    for f in range(n_fr):
        ph = f / n_fr
        img = base.copy()
        d = ImageDraw.Draw(img)
        travel = (ph * laps * span)
        px = (x0 + travel * dx) % (w + 80) - 40
        py = (y0 + travel * dy) % (h + 80) - 40
        for i in range(n):
            z = depth[i]
            b = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(tw[i] + 2 * np.pi * ph * laps[i]))
            c = (min(255, int(70 * z * b)), min(255, int(255 * z * b + 30)), min(255, int(240 * z * b + 25)))
            tail = 6 + 46 * z * z
            r = 0.6 + 2.4 * z * z
            d.line([(px[i] - dx * tail, py[i] - dy * tail), (px[i], py[i])], fill=(c[0] // 3, c[1] // 3, c[2] // 3),
                   width=max(1, int(r)))
            d.ellipse([px[i] - r, py[i] - r, px[i] + r, py[i] + r], fill=c)
        glow = img.filter(ImageFilter.GaussianBlur(3))
        out = Image.blend(img, glow, 0.45)
        proc.stdin.write(out.tobytes())
    proc.stdin.close()
    proc.wait()
    return dst


def _seam_mask(dst: Path = SEAM, w: int = 1100, feather: int = 220) -> Path:
    """The right panel's alpha: transparent at its left edge, opaque `feather` px in — the soft blended seam."""
    from PIL import Image
    if dst.exists():
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    m = Image.new("L", (w, H), 255)
    px = m.load()
    for x in range(feather):
        v = int(255 * (x / feather) ** 1.2)
        for y in range(H):
            px[x, y] = v
    m.save(dst)
    return dst


# ── the renders ────────────────────────────────────────────────────────────────────────────────────────────────────
def _panel(i: int, src_dur: float, total: float, w: int, h: int) -> str:
    """Filter for input i: stretched (slowed) toward the split's length, its last frame held past SLOW_MAX, cropped
    to fill w x h."""
    f = min(SLOW_MAX, max(1.0, total / max(0.1, src_dur)))
    return (f"[{i}:v]setpts={f:.4f}*PTS,fps={FPS},tpad=stop_mode=clone:stop_duration={total + 1:.2f},"
            f"trim=duration={total:.3f},setpts=PTS-STARTPTS,"
            f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1")


def split2(srcs: list, durs: list, total: float, dst: Path) -> bool:
    """Two slots side by side, the right one feathered into the left (the reference's blended seam)."""
    pw = 1100
    mask = _seam_mask(w=pw)
    fc = (f"{_panel(0, durs[0], total, pw, H)}[a];{_panel(1, durs[1], total, pw, H)},format=rgba[b0];"
          f"[2:v]format=gray,scale={pw}:{H}[m];[b0][m]alphamerge[b];"
          f"color=c=black:s={W}x{H}:r={FPS}:d={total:.3f}[bg];[bg][a]overlay=0:0[l];"
          f"[l][b]overlay={W - pw}:0:shortest=1,format=yuv420p[v]")
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(srcs[0]), "-i", str(srcs[1]), "-loop", "1", "-i", str(mask),
          "-filter_complex", fc, "-map", "[v]", "-t", f"{total:.3f}", *ENC, str(dst)])
    return _ok(dst)


def split4(srcs: list, durs: list, total: float, dst: Path) -> bool:
    """Four slots in a 2x2 grid on white, a thin white margin round each (the reference's four-screen split)."""
    m, g = 22, 18
    pw, ph = (W - 2 * m - g) // 2, (H - 2 * m - g) // 2
    parts = [f"{_panel(k, durs[k], total, pw, ph)}[p{k}]" for k in range(4)]
    xs = [m, m + pw + g, m, m + pw + g]
    ys = [m, m, m + ph + g, m + ph + g]
    fc = ";".join(parts) + f";color=c=white:s={W}x{H}:r={FPS}:d={total:.3f}[bg]"
    last = "bg"
    for k in range(4):
        fc += f";[{last}][p{k}]overlay={xs[k]}:{ys[k]}[o{k}]"
        last = f"o{k}"
    fc += f";[{last}]format=yuv420p[v]"
    args = ["ffmpeg", "-y", "-v", "error"]
    for s in srcs:
        args += ["-i", str(s)]
    _run(args + ["-filter_complex", fc, "-map", "[v]", "-t", f"{total:.3f}", *ENC, str(dst)])
    return _ok(dst)


def photo_on_bg(image: Path, dur: float, dst: Path, offset: float = 0.0) -> bool:
    """A real photo, fitted inside 1360x820 with a light grey frame and a soft shadow down and to the right, slowly
    growing over the moving particle field."""
    if not BG.exists():
        particles()
    fw, fh, bd = 1360, 820, 10
    fc = (f"[1:v]scale={fw}:{fh}:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1,"
          f"pad=iw+{2 * bd}:ih+{2 * bd}:{bd}:{bd}:color=0xC8C8C8,format=rgba,split=2[ph][sh0];"
          f"[sh0]colorchannelmixer=rr=0:gg=0:bb=0:aa=0.55,boxblur=14:2[sh];"
          f"[0:v]trim=start={offset:.3f}:duration={dur:.3f},setpts=PTS-STARTPTS,scale={W}:{H},setsar=1,format=rgba[g];"
          f"[g][sh]overlay=(W-w)/2+16:(H-h)/2+18[g1];[g1][ph]overlay=(W-w)/2:(H-h)/2,"
          f"scale=w='{W}*(1+0.035*t/{dur:.3f})':h=-2:eval=frame:flags=bicubic,crop={W}:{H},format=yuv420p[v]")
    _run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(BG), "-loop", "1", "-i", str(image),
          "-filter_complex", fc, "-map", "[v]", "-t", f"{dur:.3f}", *ENC, str(dst)])
    return _ok(dst)


# the text split: the script's heading phrase in big white type on a dark worn ground, the slot's picture beside it
GRUNGE = ASSETS / "grunge.jpg"
TS_FONT = HERE / "assets" / "fonts" / "Inter-Bold.ttf"
TS_BOX = (1010, 150, 820, 780)          # the white-framed picture: x, y, w, h (frame included)
TS_BORDER = 22


def _grunge(dst: Path = GRUNGE) -> Path:
    """A dark, worn, slightly scratched ground (the reference's black chalkboard texture), drawn once."""
    import numpy as np
    from PIL import Image, ImageFilter
    if dst.exists():
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    base = 22 + rng.normal(0, 6, (H // 4, W // 4)).astype("float32")
    img = Image.fromarray(np.clip(base, 0, 255).astype("uint8")).resize((W, H), Image.BICUBIC)
    a = np.asarray(img).astype("float32")
    a += rng.normal(0, 7, (H, W))                                   # fine grain
    specks = rng.random((H, W)) > 0.9985                            # dust specks
    a[specks] += rng.uniform(25, 70, specks.sum())
    for _ in range(260):                                            # thin vertical scratches
        x = int(rng.uniform(0, W)); y0 = int(rng.uniform(0, H)); ln = int(rng.uniform(20, 160))
        a[y0:y0 + ln, x] += rng.uniform(6, 22)
    yy, xx = np.mgrid[0:H, 0:W]
    vig = 1 - 0.45 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    a = np.clip(a * vig, 0, 255).astype("uint8")
    Image.fromarray(a).convert("RGB").filter(ImageFilter.GaussianBlur(0.4)).save(dst, quality=92)
    return dst


def _wrap(text: str, font, width: int) -> list:
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if font.getlength(t) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


TYPE_S = 1.3            # the phrase types itself out over this long (the reference's type-on)


def _text_frames(text: str, folder: Path) -> int:
    """The still half of a text split, one image per typing frame: the worn ground, the phrase (sized to fit the
    left half) typed out letter by letter, and the white frame the slot's picture is laid into. Returns the count."""
    from PIL import Image, ImageDraw, ImageFont
    folder.mkdir(parents=True, exist_ok=True)
    ground = Image.open(_grunge()).convert("RGB")
    gd = ImageDraw.Draw(ground)
    x, y, w, h = TS_BOX
    gd.rectangle([x, y, x + w, y + h], fill=(255, 255, 255))
    x0, wmax, hmax = 110, 860, 760
    for size in range(96, 40, -4):
        font = ImageFont.truetype(str(TS_FONT), size)
        lines = _wrap(text, font, wmax)
        lh = int(size * 1.12)
        if len(lines) <= 4 and lh * len(lines) <= hmax:
            break
    total = sum(len(ln) for ln in lines)
    n = max(2, int(round(TYPE_S * FPS)))
    for f in range(n + 1):
        shown = int(round(total * min(1.0, f / n)))
        img = ground.copy()
        d = ImageDraw.Draw(img)
        yy = (H - lh * len(lines)) // 2
        left = shown
        for ln in lines:
            part = ln[:max(0, left)]
            left -= len(ln)
            if part:
                d.text((x0 + 3, yy + 4), part, font=font, fill=(0, 0, 0))   # a soft drop under the type
                d.text((x0, yy), part, font=font, fill=(255, 255, 255))
            yy += lh
        img.save(folder / f"t{f:03d}.png")
    return n + 1


def text_split(src: Path, is_photo: bool, text: str, dur: float, dst: Path) -> bool:
    """A heading phrase typed out on the left, the slot's own picture (a photo or its footage) in a white frame on
    the right."""
    folder = dst.with_suffix("")
    n = _text_frames(text, folder)
    x, y, w, h = TS_BOX
    iw, ih = w - 2 * TS_BORDER, h - 2 * TS_BORDER
    pic = (f"[1:v]scale={iw}:{ih}:force_original_aspect_ratio=increase:flags=lanczos,crop={iw}:{ih},setsar=1,"
           f"scale=w='{iw}*(1+0.04*t/{dur:.3f})':h=-2:eval=frame:flags=bicubic,crop={iw}:{ih}[p]")
    fc = (f"[0:v]scale={W}:{H},setsar=1,tpad=stop_mode=clone:stop_duration={dur + 1:.2f},format=yuv420p[g];{pic};"
          f"[g][p]overlay={x + TS_BORDER}:{y + TS_BORDER},format=yuv420p[v]")
    src_in = (["-loop", "1", "-i", str(src)] if is_photo
              else ["-stream_loop", "-1", "-i", str(src)])
    _run(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(folder / "t%03d.png"), *src_in,
          "-filter_complex", fc, "-map", "[v]", "-t", f"{dur:.3f}", *ENC, str(dst)])
    for p in folder.glob("t*.png"):
        p.unlink()
    return _ok(dst)


def photo_framed(image: Path, dur: float, dst: Path, angle: float = 3.0) -> bool:
    """A real photo in a white frame, tilted a few degrees, rising into place over a dark blurred copy of itself —
    the reference's most common way of showing a photo."""
    import math
    a = math.radians(angle)
    fw, fh, bd = 1280, 760, 16
    rise = (f"y='(H-h)/2+(1-min(1,t/0.4))^3*160':x='(W-w)/2'")
    fc = (f"[0:v]split=2[a][b];"
          f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,gblur=sigma=38,"
          f"eq=brightness=-0.16:saturation=0.8,scale=w='{W}*(1+0.04*t/{dur:.3f})':h=-2:eval=frame,crop={W}:{H}[g];"
          f"[b]scale={fw}:{fh}:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1,"
          f"pad=iw+{2 * bd}:ih+{2 * bd}:{bd}:{bd}:color=white,format=rgba,"
          f"rotate={a:.4f}:ow=rotw({a:.4f}):oh=roth({a:.4f}):c=none:bilinear=1[p];"
          f"[g][p]overlay={rise},format=yuv420p[v]")
    _run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(image), "-filter_complex", fc, "-map", "[v]",
          "-t", f"{dur:.3f}", *ENC, str(dst)])
    return _ok(dst)


def _cut(src: Path, start: float, dur: float, dst: Path) -> bool:
    _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{dur:.3f}", *ENC, str(dst)])
    return _ok(dst)


# ── choosing where ─────────────────────────────────────────────────────────────────────────────────────────────────
def _orig(p) -> Path:
    """The photo as it was found: a real still widened to 16:9 on a blurred copy of itself (make_video, "_169") has
    its original beside it — a framed photo shows that, not the blurred bars."""
    p = Path(str(p))
    if p.stem.endswith("_169"):
        o = p.with_name(p.stem[:-4] + p.suffix)
        if o.exists():
            return o
    return p


def _usable(e, seg) -> bool:
    return seg is not None and e[0] in ("video", "photo") and Path(str(seg)).exists()


def _spread(cands: list, every: float, total: float, taken: list) -> list:
    """From candidates [(start, end, payload)], about one per `every` seconds, each the nearest to its mark, none
    overlapping another pick or a span in `taken`."""
    picks = []
    if every <= 0:
        return picks
    mark = every * 0.6
    while mark < total:
        free = [c for c in cands if all(c[1] <= a or c[0] >= b for a, b in taken)]
        if free:
            best = min(free, key=lambda c: abs(c[0] - mark))
            if abs(best[0] - mark) <= every * 0.6:
                picks.append(best)
                taken.append((best[0], best[1]))
        mark += every
    return picks


def apply(mv, plan: list, segs: list, job: Path, style: str, cfg: dict) -> list:
    """The split screens and framed photos for this timeline: segs with the chosen slots replaced."""
    out = list(segs)
    starts, t = [], 0.0
    for e in plan:
        starts.append(t)
        t += float(e[3])
    total = t
    skip = float(cfg.get("skip_s", 7.0))
    # the soundbites (the intro interview) sit on motion slots: nothing before the first footage slot after skip_s
    ok = [_usable(e, s) and starts[i] >= skip for i, (e, s) in enumerate(zip(plan, segs))]
    dur = [float(e[3]) for e in plan]
    taken: list = []
    marks: list = []
    work = job / "layouts"
    work.mkdir(parents=True, exist_ok=True)

    # the text splits: every script heading ("## phrase", cinema.split_chapters -> chapters.json, timed on the voice)
    # takes the slot it lands in — the phrase on the left, that slot's own picture framed on the right
    nt = 0
    if cfg.get("text_splits", True):
        try:
            chapters = json.loads((job / "chapters.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            chapters = []
        for ch in chapters:
            if ch.get("t") is None or not str(ch.get("title") or "").strip():
                continue
            at = float(ch["t"])
            i = next((k for k in range(len(plan)) if starts[k] <= at + 0.4 < starts[k] + dur[k]), None)
            if i is None:
                continue
            if not ok[i] or at + 0.4 - starts[i] > dur[i] / 2:
                i = next((k for k in range(i + 1, min(i + 3, len(plan))) if ok[k]), None)
            if i is None or not ok[i] or any(not (starts[i] + dur[i] <= a or starts[i] >= b) for a, b in taken):
                continue
            is_photo = plan[i][0] == "photo"
            src = _orig(plan[i][1]) if is_photo else Path(str(out[i]))
            dst = work / f"textsplit_{i:03d}.mp4"
            try:
                if text_split(src, is_photo, str(ch["title"]).strip(), dur[i], dst):
                    out[i] = dst
                    taken.append((starts[i], starts[i] + dur[i]))
                    marks.append([round(starts[i], 3), "whoosh", -8.0])
                    nt += 1
            except Exception as ex:                     # noqa: BLE001 - the slot keeps its picture
                _log(mv, f"  layouts: text split at {starts[i]:.1f}s skipped — {type(ex).__name__}: {str(ex)[-140:]}")

    # the photos on the moving background — chosen BEFORE the split screens, which otherwise took the photo slots
    # first (a 3-minute test: 9 photo slots, 5 went into splits, 2 photos on the background). photo_bg_all: every
    # plain photo gets it (a channel whose photos are few, 60% film); else about bg_per_min a minute
    bpm = float(cfg.get("bg_per_min", 2.5))
    pc = [(starts[i], starts[i] + dur[i], i) for i, e in enumerate(plan)
          if ok[i] and e[0] == "photo" and PHOTO_BG[0] <= dur[i] <= PHOTO_BG[1] and out[i] == segs[i]]
    if cfg.get("photo_bg_all"):
        bg_picks = [c for c in pc if all(c[1] <= a or c[0] >= b for a, b in taken)]
        taken.extend((a, b) for a, b, _ in bg_picks)
    else:
        bg_picks = _spread(pc, 60.0 / bpm if bpm > 0 else 0, total, taken)
    nb = 0
    for a, b, i in bg_picks:
        dst = work / f"photobg_{i:03d}.mp4"
        try:
            if photo_on_bg(_orig(plan[i][1]), dur[i], dst, offset=(a * 1.7) % 10.0):
                out[i] = dst
                marks.append([round(a, 3), "click", -6.0])
                nb += 1
        except Exception as ex:                         # noqa: BLE001
            _log(mv, f"  layouts: framed photo at {a:.1f}s skipped — {type(ex).__name__}: {str(ex)[-140:]}")

    # the tilted white-framed photos over a blurred copy of themselves, on other plain photo slots
    fpm = float(cfg.get("framed_per_min", 3))
    pc = [(starts[i], starts[i] + dur[i], i) for i, e in enumerate(plan)
          if ok[i] and e[0] == "photo" and PHOTO_BG[0] <= dur[i] <= PHOTO_BG[1] and out[i] == segs[i]]
    nf = 0
    for a, b, i in _spread(pc, 60.0 / fpm if fpm > 0 else 0, total, taken):
        dst = work / f"framed_{i:03d}.mp4"
        try:
            if photo_framed(_orig(plan[i][1]), dur[i], dst, angle=(3.5 if nf % 2 else -3.0)):
                out[i] = dst
                marks.append([round(a, 3), "whoosh", -10.0])
                nf += 1
        except Exception as ex:                         # noqa: BLE001
            _log(mv, f"  layouts: tilted photo at {a:.1f}s skipped — {type(ex).__name__}: {str(ex)[-140:]}")

    # the splits: runs of 2 (or 4) usable neighbours whose joined length fits
    spm = float(cfg.get("splits_per_min", 3))
    four_every = int(cfg.get("four_every", 3) or 0)
    c2 = [(starts[i], starts[i] + dur[i] + dur[i + 1], (i, 2)) for i in range(len(plan) - 1)
          if ok[i] and ok[i + 1] and SPLIT2[0] <= dur[i] + dur[i + 1] <= SPLIT2[1]]
    c4 = [(starts[i], starts[i] + sum(dur[i:i + 4]), (i, 4)) for i in range(len(plan) - 3)
          if all(ok[i:i + 4]) and SPLIT4[0] <= sum(dur[i:i + 4]) <= SPLIT4[1]]
    picks = []
    if spm > 0:
        every = 60.0 / spm
        mark, k = every * 0.6, 0
        while mark < total:
            k += 1
            pool = c4 if (four_every and k % four_every == 0 and c4) else c2
            free = [c for c in pool if all(c[1] <= a or c[0] >= b for a, b in taken)]
            if not free and pool is c4:
                free = [c for c in c2 if all(c[1] <= a or c[0] >= b for a, b in taken)]
            if free:
                best = min(free, key=lambda c: abs(c[0] - mark))
                if abs(best[0] - mark) <= every * 0.6:
                    picks.append(best)
                    taken.append((best[0], best[1]))
            mark += every
    n2 = n4 = 0
    for a, b, (i, n) in picks:
        idx = list(range(i, i + n))
        srcs, durs = [Path(str(out[j])) for j in idx], [dur[j] for j in idx]
        span = b - a
        whole = work / f"split{n}_{i:03d}.mp4"
        try:
            made = (split2 if n == 2 else split4)(srcs, durs, span, whole)
            pieces, off = [], 0.0
            for j in idx:
                p = work / f"split{n}_{i:03d}_{j:03d}.mp4"
                if not (made and _cut(whole, off, dur[j], p)):
                    raise RuntimeError("cut failed")
                pieces.append(p)
                off += dur[j]
            for j, p in zip(idx, pieces):
                out[j] = p
            marks.append([round(a, 3), "whoosh", -9.0])
            n2, n4 = n2 + (n == 2), n4 + (n == 4)
        except Exception as ex:                         # noqa: BLE001 - the slots keep their own pictures
            _log(mv, f"  layouts: split at {a:.1f}s skipped — {type(ex).__name__}: {str(ex)[-140:]}")

    # a click on some of the plain picture changes too — not every one (sfx.cues reads job/cut_marks.json)
    every_n = int(cfg.get("click_every", 3) or 0)
    if every_n:
        changed = {round(m[0], 1) for m in marks}
        k = 0
        for i, e in enumerate(plan):
            if not ok[i] or round(starts[i], 1) in changed or any(a < starts[i] < b for a, b in taken):
                continue
            k += 1
            if k % every_n == 0:
                marks.append([round(starts[i], 3), "click" if k % (2 * every_n) else "whoosh", -11.0])
    (job / "cut_marks.json").write_text(json.dumps(sorted(marks)), encoding="utf-8")
    _log(mv, f"layouts: {nt} text split(s), {n2} two-panel and {n4} four-panel split screen(s), "
             f"{nb} photo(s) on the moving background, {nf} tilted framed photo(s), "
             f"{len(marks)} sound mark(s)")
    return out


if __name__ == "__main__":
    import sys
    # python layouts.py bg                      -> draw assets/celebrity/bg_particles.mp4
    # python layouts.py demo <a> <b> [<c> <d>]  -> preview/layout_split.mp4 from 2 or 4 clips; one image -> photo on bg
    if sys.argv[1:2] == ["bg"]:
        print(particles())
    elif sys.argv[1:2] == ["text"] and len(sys.argv) >= 4:
        # python layouts.py text <photo or clip> "The phrase"  -> preview/layout_text.mp4
        src = Path(sys.argv[2])
        (HERE / "preview").mkdir(exist_ok=True)
        print(text_split(src, src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"), sys.argv[3], 5.0,
                         HERE / "preview" / "layout_text.mp4"))
    elif sys.argv[1:2] == ["demo"]:
        files = [Path(x) for x in sys.argv[2:]]
        (HERE / "preview").mkdir(exist_ok=True)
        if len(files) == 1:
            print(photo_on_bg(files[0], 5.0, HERE / "preview" / "layout_photobg.mp4"))
        else:
            fn = split2 if len(files) == 2 else split4
            print(fn(files, [4.0] * len(files), 6.0, HERE / "preview" / f"layout_split{len(files)}.mp4"))
    else:
        print(__doc__)
