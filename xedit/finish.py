#!/usr/bin/env python3
"""xedit/finish.py — finish a person CUT-OUT so it reads like a studio cut-out, not a cropped photo (Robin 2026-10-15,
r13 ROSTER replica: "udelej ho celeho, ramena at tam jsou… vypada mnohem lepe", "jak jsou oseknutý to nevypada dobre",
"vygeneruj realnou fotku s real barvama").

Both are EDITS of the real photograph (kie nano-banana-2-1 with the photo as reference), never a new likeness:
  complete — a figure the photo cropped at its sides gets the missing shoulders / arms / torso outpainted on a padded grey
             canvas ("complete the cut parts, keep head and face identical, add no badges, no furniture").
  colour   — an archival black-and-white / sepia figure becomes a natural colour photograph ("same photo, only add colour").
Then the edit is cut out again (photofx.cutout) and checked (one face, a clean outline). Anything that fails returns the
input, so the caller's old behaviour (reject / keep) still applies. Cached per input picture + mode in `folder`.
Prints, cards, plates and documents are never touched here — only cut-out people standing in a composition.

    from xedit import finish
    out = finish.complete_person(cut_png, folder, colour="auto" | True | False, log=print, spend=lambda: True)
    finish.side_cut(cut_png) -> bool      finish.monochrome(cut_png) -> bool
CLI:  python3 -m xedit.finish CUT.png OUT_DIR [--colour] [--no-complete]
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

MODEL = "nano-banana-2-1"
USD = 0.03
GREY = (127, 127, 127)

BASE = ("This is a photograph of a person placed on a flat grey canvas; parts of the body are cut off by the edges of the "
        "original photo. Complete the person into a whole figure: complete shoulders, both full arms and both hands in a "
        "natural relaxed pose that continues the current posture, and the whole torso, in exactly the same clothes. Keep "
        "the head, face, facial features, expression, hair, glasses and every existing detail exactly identical - do not "
        "change the person's identity. Do not add any badges, medals, insignia, emblems, objects, chairs or furniture. "
        "Plain flat uniform neutral grey studio background, soft even light, photorealistic, sharp, no other people, "
        "no text, no border.")
BUST = ("This is a head-and-shoulders portrait placed in the middle of a larger flat grey canvas; the shoulders are cut off by "
        "the edges of the original photo. Outpaint the grey areas so it becomes one seamless head-and-shoulders portrait: "
        "complete broad shoulders, the tops of both arms and the upper chest in exactly the same clothes - keep it a bust, "
        "do not show the whole body. Keep the head, face, facial features, expression, hair and every existing detail "
        "exactly identical - do not change the person's identity, add no badges, medals or objects. Plain flat neutral grey "
        "studio background, the same lighting and grain, no visible seams, no text, no border.")
KEEP = "Keep the original colours exactly."
COLOUR = ("Turn it into a realistic colour photograph with natural, historically plausible colours, subtle and not "
          "saturated, like a carefully restored colour photograph - no painted look.")
COLOUR_ONLY = ("Colorize this black-and-white photograph into a realistic colour photograph. It must stay the exact same "
               "photo: the same person, face, facial features, expression, hair, pose, framing, clothes and every detail - "
               "do not change, add or remove anything (no badges, insignia or objects). Only add natural, historically "
               "plausible colours, subtle and not saturated. Plain flat neutral grey background, no text, no border.")


def _alpha_bbox(im):
    a = im.getchannel("A").point(lambda v: 255 if v > 40 else 0)
    return a.getbbox()


def margin_crop(im, bb, frac: float = 0.03, px: int = 8):
    """The figure cropped to its bbox + a margin of max(px, frac of the figure's width / height) on every side (R11
    10-16: an 8 px margin is under 1 % at the quarter scale assets.cut_quality measures at, so every completed Kim
    Jong-un read "cut by the photo's edge" and the person was dropped). Never padded: a side where the figure really
    touches the edit's edge keeps touching it (side_cut still sees a real crop; a bust stays flush at the bottom)."""
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    mx, my = max(px, int(round(frac * w))), max(px, int(round(frac * h)))
    return im.crop((max(0, bb[0] - mx), max(0, bb[1] - my), min(im.width, bb[2] + mx), min(im.height, bb[3] + my)))


def side_cut(cut: Path, tol: float = 0.012) -> bool:
    """True when the figure touches the picture's left or right edge (the photo cropped it): shoulders or an arm end in
    a straight vertical line — the look Robin rejected."""
    from PIL import Image
    try:
        im = Image.open(cut)
        if im.mode != "RGBA":
            return False
        bb = _alpha_bbox(im)
        if not bb:
            return False
        w = im.width
        return bb[0] <= tol * w or bb[2] >= (1 - tol) * w
    except Exception:                                            # noqa: BLE001
        return False


def monochrome(cut: Path) -> bool:
    """True for a black-and-white / sepia / faded figure (photofx.looks_old on the opaque pixels only)."""
    try:
        import numpy as np
        from PIL import Image
        im = Image.open(cut).convert("RGBA")
        im.thumbnail((256, 256))
        a = np.asarray(im, dtype=np.float32)
        m = a[..., 3] > 128
        if m.sum() < 200:
            return False
        r, g, b = a[..., 0][m], a[..., 1][m], a[..., 2][m]
        rg, yb = r - g, 0.5 * (r + g) - b
        colourful = float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))
        return colourful < 14.0 or (colourful < 24.0 and rg.mean() > 4 and yb.mean() > 6 and rg.std() < 9)
    except Exception:                                            # noqa: BLE001
        return False


def bust(cut: Path) -> bool:
    """A head-and-shoulders picture (the face is a big part of it): completing it must keep it a bust."""
    try:
        from xedit import xcomp
        fi = xcomp.face_info(cut)
        return bool(fi) and fi["box"][3] > 0.22
    except Exception:                                            # noqa: BLE001
        return False


def _canvas(cut: Path, dest: Path, complete: bool, is_bust: bool = False) -> str:
    """The cut-out on flat grey, with room on both sides and below for the missing parts; returns the kie aspect ratio.
    A bust only gets room at the sides (+ a little below) so the head stays big; a figure gets room for arms and torso."""
    from PIL import Image
    im = Image.open(cut).convert("RGBA")
    bb = _alpha_bbox(im)
    if bb:
        im = im.crop(bb)
    w, h = im.size
    if complete and is_bust:
        W, H = int(w * 1.9), int(h * 1.1)
    elif complete:
        H = int(h * 1.18)
        W = max(int(w * 1.5), int(H * 0.75))
    else:
        W, H = int(w * 1.08), int(h * 1.06)
    c = Image.new("RGBA", (W, H), GREY + (255,))
    c.alpha_composite(im, ((W - w) // 2, int(H * 0.03)))
    c.convert("RGB").save(dest, quality=95)
    r = W / H
    choices = {"9:16": 9 / 16, "2:3": 2 / 3, "3:4": 3 / 4, "4:5": 4 / 5, "1:1": 1.0, "5:4": 5 / 4, "4:3": 4 / 3, "3:2": 1.5, "16:9": 16 / 9}
    return min(choices, key=lambda k: abs(choices[k] - r))


def _env():
    try:
        from dotenv import load_dotenv
        load_dotenv(FRONTIER / ".env")
    except Exception:                                            # noqa: BLE001 - the process env may already have the keys
        pass


def _edit(ref: Path, prompt: str, out: Path, ar: str, log) -> Path:
    """One kie nano-banana edit with `ref` as the reference picture → out (jpg)."""
    _env()
    import shorts_shots as ss
    from PIL import Image
    url = ss._host(Path(ref), out.parent, "kie", log)
    inp = {"prompt": prompt[:20000], "image_input": [url], "aspect_ratio": ar, "resolution": "2K", "output_format": "jpg"}
    raw = out.with_suffix(".raw")
    ss._kie_run(MODEL, inp, raw, log, out.stem, USD, timeout_s=600)
    Image.open(raw).convert("RGB").save(out, quality=93)
    raw.unlink(missing_ok=True)
    return out


def complete_person(cut, folder, colour="auto", complete: bool = True, log=print, spend=None) -> Path:
    """The finished cut-out (a new PNG), or `cut` itself when nothing is needed or anything fails.
    colour: "auto" = colourize only a monochrome figure when asked by the caller's family/template (here: auto → no),
    True = colourize a monochrome figure, False = never. spend(): a budget callback (False = stop, keep the input)."""
    cut, folder = Path(cut), Path(folder)
    need_complete = bool(complete) and side_cut(cut)
    need_colour = colour is True and monochrome(cut)
    if not (need_complete or need_colour):
        return cut
    folder.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(cut.read_bytes() + f"|{need_complete}|{need_colour}|v2".encode()).hexdigest()[:14]
    done = folder / f"finished_{key}.png"
    if done.exists():
        return done
    if spend is not None and not spend():
        log("    finish: AI budget used up — the cut-out stays as it is")
        return cut
    try:
        pad = folder / f"pad_{key}.jpg"
        is_bust = need_complete and bust(cut)
        ar = _canvas(cut, pad, need_complete, is_bust)
        if need_complete:
            prompt = (BUST if is_bust else BASE) + " " + (COLOUR if need_colour else KEEP)
        else:
            prompt = COLOUR_ONLY
        edit = _edit(pad, prompt, folder / f"edit_{key}.jpg", ar, log)
        import photofx
        new = Path(photofx.cutout(edit, folder / "cut", log=log))
        from PIL import Image
        im = Image.open(new).convert("RGBA")
        bb = _alpha_bbox(im)
        if bb:
            im = margin_crop(im, bb)
        im.save(done, "PNG")
        from xedit import xcomp
        if not xcomp.face_info(done):                            # the person must still have a face we can frame
            raise ValueError("no face in the finished cut-out")
        if need_complete and side_cut(done, tol=0.004):
            log("    finish: the completed figure still touches the edge — kept anyway (better than the crop)")
        log(f"    finish: {cut.name} → {done.name} ({'completed' if need_complete else ''}{' + ' if need_complete and need_colour else ''}"
            f"{'colourized' if need_colour else ''})")
        return done
    except Exception as e:                                       # noqa: BLE001 - the caller keeps its own rule
        log(f"    finish: {cut.name} kept as it is ({type(e).__name__}: {str(e)[:120]})")
        done.unlink(missing_ok=True)
        return cut


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    out = complete_person(Path(a[0]), Path(a[1]), colour=True if "--colour" in sys.argv else False,
                          complete="--no-complete" not in sys.argv)
    print(out)
