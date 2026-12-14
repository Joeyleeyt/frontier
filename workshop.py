"""workshop.py — what the WORKSHOP kit needs beyond its page: the drawings, the paper, and the chapter row.

The kit puts everything on paper, and the thing the sentence is about is DRAWN: a cut of meat, a tool, a bird
on a board. The drawings are generated as hand-tinted engravings — dark sepia lines with a light wash of colour,
the way the reference channel's are — on white, and laid on the sheet with multiply, so the paper shows through
the hatching the way it does on a real printed page. One drawing is one picture from the image service (about
$0.004 on Siray, the same as any still), cached under the job's motion folder, so a re-run never draws it twice.

The paper and the fallback bench are real photographs drawn once (assets/kits/workshop/*.jpg) and handed to the
page as data URIs. The sheets sit on the still of those seconds, blurred, so the paper is always on HIS place;
a strip sits on that still sharp, like a strip laid over the footage.

The chapter row (1-5, done = a green tick, the current one red) belongs on every frame, presenter included, so it
is not drawn by the scenes: hud_pass() lays it over the finished film after the presenter is spliced in.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEX = HERE / "assets" / "kits" / "workshop"

# The look of every drawing in the kit, pasted after whatever the director asked for.
STYLE = (" Drawn as a 19th-century hand-coloured engraving from an old cookbook or trade manual: dark sepia-brown ink "
         "lines with fine hatching and cross-hatching for the shading, then a light, slightly uneven watercolour wash "
         "of muted natural colour (warm meat reds and pinks, toasted browns, pale cream fat, grey steel), the white of "
         "the paper left showing in the highlights. The object alone and centred with generous white space around "
         "it, plain pure white background, no shadow under it, no background scene, no frame, no border. "
         "NO text, letters, numbers, labels, captions, arrows or signatures anywhere in the picture. "
         "Not a photograph, not a 3D render, not a cartoon, not a logo, not a flat vector.")

# the cocina skin (a grandmother's Mexican kitchen) draws in watercolour, the way a family recipe notebook would
STYLE_COCINA = (" Painted as a loose, warm hand-painted watercolour illustration from an old family recipe notebook: a fine "
                "sepia ink outline, soft transparent washes of natural colour (lemon yellow, terracotta, tortilla gold, bean "
                "brown, chile red, herb green, talavera blue), the white of the paper left showing in the highlights, a few "
                "drips and blooms of the paint. The object alone and centred with generous white space around it, plain pure "
                "white background, no shadow under it, no background scene, no frame, no border. NO text, letters, numbers, "
                "labels, captions, arrows or signatures anywhere in the picture. Not a photograph, not a 3D render, not a "
                "cartoon, not a logo, not a flat vector.")
SKIN_TEX = {"cocina": {"paper": "paper_cocina", "bench": "tile_cocina"}}

# (blur, brightness, saturation) of the still under each scene: the paper sits on his place out of focus; a strip
# is laid over the picture itself, sharp (it gets the still as a photo, at full size — see kits.generate)
GROUNDS = {"strip": (0, 0.96, 1.0), "photocard": (12, 0.5, 0.78)}
SHEET_GROUND = (14, 0.46, 0.74)

_TEX: dict = {}


def tex_uri(name: str) -> str:
    """assets/kits/workshop/<name>.jpg as a data URI, or ""."""
    if name not in _TEX:
        f = TEX / f"{name}.jpg"
        _TEX[name] = ("data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode()) if f.exists() else ""
    return _TEX[name]


def ground(kind: str) -> tuple:
    return GROUNDS.get(kind, SHEET_GROUND)


def prep(sc: dict) -> dict:
    """Normalise the fields the page reads, so a director's slip cannot break a scene, and hand it its paper."""
    sc = dict(sc)
    if sc.get("type") == "sign":                          # the old name of the strip
        sc["type"] = "strip"
    try:
        sc["n"] = max(1, min(10, int(sc.get("n") or 1)))           # a long video can run to nine or ten parts
        sc["of"] = max(1, min(10, int(sc.get("of") or 5)))
    except (TypeError, ValueError):
        sc["n"], sc["of"] = 1, 5
    if sc["n"] > sc["of"]:
        sc["of"] = sc["n"]
    for side in ("left", "right"):
        if isinstance(sc.get(side), str):                 # "left": "rubbery" — a label, not a panel
            sc[side] = {"label": sc[side]}
    notes = [n for n in (sc.get("notes") or []) if isinstance(n, dict)]
    if notes:
        sc["notes"] = notes[:3]
    rows = [str(r) for r in (sc.get("rows") or []) if str(r).strip()]
    if rows:
        sc["rows"] = rows[:8]
    tex = SKIN_TEX.get(str(sc.get("skin") or ""), {})
    sc.setdefault("paper", tex_uri(tex.get("paper", "paper")))
    if not sc.get("ground") and not sc.get("photo"):
        sc.setdefault("bench", tex_uri(tex.get("bench", "bench")))
    return sc


def _draw(engine, dest: Path, what: str, log=print, skin: str = "") -> str:
    """One engraving of `what`, cached. "" when it could not be drawn."""
    what = str(what or "").strip()
    if not what:
        return ""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 4096:
        return str(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        look_ = (STYLE_COCINA, "A watercolour of ") if skin == "cocina" else (STYLE, "An engraving of ")
        engine.image_gen(look_[1] + what.rstrip(". ") + "." + look_[0], dest,
                         f"drawing ({what[:40]})", kie_create_fn=getattr(engine, "_kie_create", None))
    except Exception as e:                                # noqa: BLE001 - a scene without its drawing still reads
        log(f"  workshop: no drawing of {what[:40]} ({str(e)[:90]})")
        return ""
    return str(dest) if dest.exists() else ""


def media(engine, job: Path, k: int, sc: dict, log=print) -> None:
    """Fill in the pictures this scene asks for, in place."""
    folder = Path(job) / "motion" / "workshop"
    t = sc.get("type")
    if t == "illustration" and not sc.get("art"):
        got = _draw(engine, folder / f"kit_{k:02d}_art.png", sc.get("draw") or sc.get("subject") or "", log,
                    skin=str(sc.get("skin") or ""))
        if got:
            sc["art"] = got
    if t == "versus":
        for side in ("left", "right"):
            o = sc.get(side)
            if isinstance(o, dict) and o.get("draw") and not o.get("art"):
                got = _draw(engine, folder / f"kit_{k:02d}_{side}.png", o["draw"], log, skin=str(sc.get("skin") or ""))
                if got:
                    o["art"] = got


def check(sc: dict, log=print) -> bool:
    """A scene that cannot be drawn truthfully is left out rather than shown half-made.

    An illustration with no drawing is a headline on an empty sheet, and a comparison
    missing one of its two sides compares nothing.
    """
    t = sc.get("type")
    if t == "illustration" and not sc.get("art"):
        log("  workshop: an illustration is left out — its drawing could not be made")
        return False
    if t == "versus":
        L, R = sc.get("left") or {}, sc.get("right") or {}
        if not (L.get("art") and R.get("art")):
            log("  workshop: a comparison is left out — one of its two drawings is missing")
            return False
    return True


# ── the chapter row, over the whole film ───────────────────────────────────────────────────────────────────────
INK, RED, GREEN, CREAM = (46, 33, 24), (179, 48, 31), (46, 125, 50), (239, 228, 206)


def chapters(job: Path) -> tuple:
    """([(second, n)], of): where each numbered part begins, from the director's graphics (each carries the part
    it belongs to). The row never goes backwards; before the first graphic it already shows that graphic's part."""
    # the job's own chapters (chapters.json: {"marks": [[second, n], ...], "of": N}) win: a director that plans a
    # long video in stretches side by side numbers each stretch from one (Rosa, 2026-10-04: 1..6, then 3, 2, 1 ...)
    try:
        own = json.loads((Path(job) / "chapters.json").read_text(encoding="utf-8"))
        marks = [(float(a_), int(n_)) for a_, n_ in own.get("marks") or []]
        if marks:
            return sorted(marks), min(10, int(own.get("of") or max(n_ for _, n_ in marks)))
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    try:
        items = json.loads((Path(job) / "motion" / "doc_scenes.json").read_text(encoding="utf-8")).get("items") or []
    except (OSError, ValueError, AttributeError):
        return [], 0
    marks, of, last = [], 0, 0
    for it in sorted((i for i in items if isinstance(i, dict) and i.get("at_s") is not None), key=lambda i: float(i["at_s"])):
        try:
            n, o = int(it.get("n") or 0), int(it.get("of") or 0)
        except (TypeError, ValueError):
            continue
        of = max(of, o, n)
        if n > last:
            marks.append((0.0 if not marks else float(it["at_s"]), n))
            last = n
    return marks, min(10, of)


def _tile(d, box, fill, edge, scale):
    """A small hand-painted talavera tile: white glaze, a cobalt border and corner flowers (cocina skin)."""
    x0, y0, x1, y1 = box
    r = 5 * scale
    d.rounded_rectangle(box, radius=r, fill=fill, outline=edge, width=max(1, int(3 * scale)))
    m = 6 * scale
    d.rounded_rectangle((x0 + m, y0 + m, x1 - m, y1 - m), radius=r * .6, outline=edge, width=max(1, int(2 * scale)))
    for cx, cy in ((x0 + m, y0 + m), (x1 - m, y0 + m), (x0 + m, y1 - m), (x1 - m, y1 - m)):
        rr = 3.2 * scale
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=edge)


def _chips(n: int, of: int, dest: Path, scale: float, skin: str = "") -> Path:
    """The row as a transparent PNG the size of the frame: done parts ticked, the current one red. The cocina skin
    paints them as talavera tiles — white and cobalt, the current one terracotta."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    W, H = int(round(1920 * scale)), int(round(1080 * scale))
    s, gap = 48 * scale, 7 * scale
    x0 = W - 60 * scale - of * s - (of - 1) * gap
    y0 = 42 * scale
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle((x0 - 2, y0 + 3 * scale, x0 + of * s + (of - 1) * gap + 2, y0 + s + 6 * scale),
                                     fill=(0, 0, 0, 110))
    im = Image.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 0)), shadow.filter(ImageFilter.GaussianBlur(5 * scale)))
    d = ImageDraw.Draw(im)
    font_f = HERE / "assets" / "fonts" / "BarlowCondensed-Bold.ttf"
    font = ImageFont.truetype(str(font_f), int(36 * scale)) if font_f.exists() else ImageFont.load_default()
    for i in range(1, of + 1):
        x = x0 + (i - 1) * (s + gap)
        box = (x, y0, x + s, y0 + s)
        if skin == "cocina":
            cobalt, terra, glaze = (31, 78, 156, 255), (192, 83, 44, 255), (248, 244, 234, 250)
            _tile(d, box, terra if i == n else glaze, (150, 52, 24, 255) if i == n else cobalt, scale)
            if i < n:
                w = max(2, int(5 * scale))
                d.line([(x + s * .25, y0 + s * .54), (x + s * .44, y0 + s * .72), (x + s * .78, y0 + s * .3)],
                       fill=(63, 127, 58, 255), width=w, joint="curve")
            else:
                txt = str(i)
                l, t, r_, b_ = d.textbbox((0, 0), txt, font=font)
                d.text((x + (s - (r_ - l)) / 2 - l, y0 + (s - (b_ - t)) / 2 - t), txt, font=font,
                       fill=(251, 241, 224, 255) if i == n else cobalt)
            continue
        if i == n:
            d.rectangle(box, fill=RED + (255,), outline=(120, 28, 18, 255), width=max(1, int(2 * scale)))
            colour = (251, 241, 224, 255)
        else:
            d.rectangle(box, fill=CREAM + (246,), outline=(70, 52, 36, 200), width=max(1, int(2 * scale)))
            colour = INK + (255,)
        if i < n:                                         # a part already told: ticked, in green
            w = max(2, int(5 * scale))
            d.line([(x + s * .24, y0 + s * .54), (x + s * .43, y0 + s * .72), (x + s * .78, y0 + s * .3)],
                   fill=GREEN + (255,), width=w, joint="curve")
        else:
            txt = str(i)
            l, t, r, b = d.textbbox((0, 0), txt, font=font)
            d.text((x + (s - (r - l)) / 2 - l, y0 + (s - (b - t)) / 2 - t), txt, font=font, fill=colour)
    im.save(dest)
    return dest


def _probe(video: Path) -> tuple:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", str(video)],
                         capture_output=True, text=True, timeout=120).stdout
    d = json.loads(out or "{}")
    st = (d.get("streams") or [{}])[0]
    return int(st.get("width") or 1920), int(st.get("height") or 1080), float((d.get("format") or {}).get("duration") or 0)


def _skin_of(style: str) -> str:
    try:
        import make_video as mv
        return str((((mv.STYLE_INFO.get(style) or {}).get("look") or {}).get("kit_skin")) or "")
    except Exception:                                     # noqa: BLE001
        return ""


def _kit_of(style: str) -> str:
    try:
        import make_video as mv
        return str((((mv.STYLE_INFO.get(style) or {}).get("look") or {}).get("kit")) or "")
    except Exception:                                     # noqa: BLE001
        return ""


def hud_pass(job: Path, video: Path, style: str = "", log=print) -> bool:
    """Lay the chapter row over `video`, in place: one encode, the audio copied, the length kept.

    A no-op (False) unless the style's kit is WORKSHOP and the director numbered its graphics. Called on the
    presenter splice's output, before the avatar stamp is written, so the row is on his shots too and a re-run
    never lays a second row (or a second presenter) over the first."""
    job, video = Path(job), Path(video)
    if not style:
        sf = job / "style.txt"
        style = sf.read_text(encoding="utf-8").strip() if sf.exists() else ""
    if _kit_of(style) != "workshop":
        return False
    marks, of = chapters(job)
    if not marks or of < 2:
        log("  workshop: no numbered graphics — no chapter row")
        return False
    W, H, dur = _probe(video)
    if dur <= 0:
        return False
    folder = job / "motion" / "workshop"
    folder.mkdir(parents=True, exist_ok=True)
    spans = []
    for k, (a, n) in enumerate(marks):
        b = marks[k + 1][0] if k + 1 < len(marks) else dur + 1.0
        spans.append((a, b, _chips(n, of, folder / f"hud_{n}_of_{of}.png", W / 1920.0, _skin_of(style))))
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(video)]
    for _, _, png in spans:
        cmd += ["-loop", "1", "-i", str(png)]
    chain, last = [], "[0:v]"
    for i, (a, b, _) in enumerate(spans, 1):
        out = f"[h{i}]"
        chain.append(f"{last}[{i}:v]overlay=0:0:shortest=1:enable='between(t,{a:.3f},{b:.3f})'{out}")
        last = out
    tmp = video.with_name(video.stem + "_hud" + video.suffix)
    cmd += ["-filter_complex", ";".join(chain) + f";{last}format=yuv420p[v]", "-map", "[v]", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "copy", "-t", f"{dur:.3f}", "-movflags", "+faststart", str(tmp)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=7200)
        got = _probe(tmp)[2]
        if abs(got - dur) > 0.25:                         # ffmpeg exits 0 on a truncated file: the length is the proof
            raise RuntimeError(f"came out {got:.2f}s, expected {dur:.2f}s")
        os.replace(tmp, video)
    except Exception as e:                                # noqa: BLE001 - the film without its row is still the film
        tmp.unlink(missing_ok=True)
        err = getattr(e, "stderr", b"") or b""
        log(f"  workshop: chapter row not laid — {str(e)[:120]} {err[-160:].decode('utf-8', 'replace') if err else ''}")
        return False
    log("  workshop: chapter row over the film — " + ", ".join(f"{n} from {a:.0f}s" for a, n in marks))
    return True


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["hud"] and len(sys.argv) >= 4:
        print(hud_pass(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else ""))
    else:
        print(__doc__)
