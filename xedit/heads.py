#!/usr/bin/env python3
"""xedit/heads.py — the SYMBOLIC HEAD (createwadnan r03's horns): an AI edit of a REAL archival portrait that turns the
poster's verdict word into a picture, for heads.verdict_triptych / giant_word_poster / manila_folder_dossier.

    from xedit import heads
    heads.allowed(person, verdict, kind)            -> (ok, why)   the rules below as a check the director must pass
    heads.edit(src, out_prefix, metaphor="horns", takes=3, ar="3:4", log=print)   -> [paths]  (kie nano-banana-2-1, ~$0.03 a take)
    python3 -m xedit.heads SRC.jpg OUT_PREFIX [--metaphor horns|crown|strings|mask] [--takes 3] [--ar 3:4]

OPT-IN ONLY (a style or the user asks for it; never a default of the automatic pipeline). Rules:
  * only a PUBLIC figure in his public role (a head of state, a dictator, a politician, a historical figure) whose verdict
    the script documents (purges, executions, convictions) — never a private person, a victim, a witness or a child;
  * the metaphor is OBVIOUS symbolism (horns, a crown, puppet strings, a cracked mask) — an editorial cartoon, never a
    realistic fake of an event, a document or a quote; the face, identity and expression stay the photograph's;
  * the word beside it names the documented verdict (TERROR, PURGE, TRAITOR as the regime said it — in quotes in the VO);
  * credit it as an illustration ("photo: <source>, edited") in the video's sources.
Pick the take whose face matches the source best (the AI repaints the face; take 0 of the Stalin test drifted).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

USD_PER_TAKE = 0.03
KEEP = ("Edit this photograph. Keep the man exactly as he is: the same face, identity, age, expression, moustache, hair, "
        "clothes, pose and camera angle; do not beautify, slim or change any facial feature. ")
METAPHORS = {
    "horns": ("Add a pair of large, dark, glossy, ridged demon horns that grow out of his temples and curve up and outwards "
              "like a bull's, black-brown with a soft specular highlight, lit like the rest of the photo and casting soft "
              "shadows on his hair. "),
    "crown": "Put a heavy, slightly tarnished gold crown on his head, sitting naturally, lit like the photo. ",
    "strings": ("Attach thin taut marionette strings to his head, shoulders and hands, running straight up out of frame, "
                "as if he were a puppet. "),
    "mask": ("Make his face a cracked porcelain mask with his exact features, one large crack running from the forehead to "
             "the chin, a darker real face visible inside the crack. "),
}
WORDS = {"horns": ["TERROR", "DEVIL", "SHAYTAN", "TYRANT", "BUTCHER"], "crown": ["KING", "EMPEROR", "TSAR", "DYNASTY"],
         "strings": ["PUPPET", "PROXY"], "mask": ["LIAR", "TWO FACES", "FRAUD"]}
GROUND = ("Replace the plain background with deep crimson smoke and a dark red glow directly behind his head that fades to "
          "near-black at the edges, with a few tiny glowing embers. Colourise the photograph naturally (realistic skin tones, "
          "dark clothing) and add a dramatic red rim light from behind. Photorealistic cinematic poster portrait, sharp "
          "detail, head and shoulders, no text, no letters, no watermark, no border, no frame.")
PUBLIC_KINDS = {"head_of_state", "dictator", "politician", "official", "historical_figure", "military_leader"}


def allowed(person: str, verdict: str, kind: str) -> tuple:
    """(ok, why): the opt-in rules as a check. `kind` = what the person is in the script (see PUBLIC_KINDS); `verdict` = the
    documented fact the word stands for (the fact sheet's line, not an opinion)."""
    if not person or not person.strip():
        return False, "no person named"
    if (kind or "").lower() not in PUBLIC_KINDS:
        return False, f"{person}: '{kind}' is not a public role ({', '.join(sorted(PUBLIC_KINDS))}) — use the real portrait"
    if not verdict or len(verdict.strip()) < 12:
        return False, f"{person}: no documented verdict behind the word — use the real portrait"
    return True, f"{person} ({kind}): {verdict.strip()[:120]}"


def prompt(metaphor: str = "horns", extra: str = "") -> str:
    if metaphor not in METAPHORS:
        raise ValueError(f"unknown metaphor {metaphor!r} ({', '.join(METAPHORS)})")
    return KEEP + METAPHORS[metaphor] + GROUND + (" " + extra if extra else "")


def edit(src, out_prefix, metaphor: str = "horns", takes: int = 3, ar: str = "3:4", extra: str = "", log=print) -> list:
    """`takes` AI edits of the portrait at src → [OUT_PREFIX_0.jpg, …] (cached: an existing take is kept)."""
    from dotenv import load_dotenv
    load_dotenv(FRONTIER / ".env")
    import shorts_shots as ss
    from PIL import Image
    out = Path(out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    url = ss._host(Path(src), out.parent, "kie", log)
    p = prompt(metaphor, extra)
    (out.parent / f"{out.name}_prompt.txt").write_text(p + "\n", encoding="utf-8")
    got = []
    for k in range(max(1, int(takes))):
        dest = out.parent / f"{out.name}_{k}.jpg"
        if not dest.exists():
            raw = dest.with_suffix(".raw")
            inp = {"prompt": p, "image_input": [url], "aspect_ratio": ar, "resolution": "2K", "output_format": "jpg"}
            ss._kie_run("nano-banana-2-1", inp, raw, log, dest.stem, USD_PER_TAKE, timeout_s=600)
            Image.open(raw).convert("RGB").save(dest, quality=93)
            raw.unlink(missing_ok=True)
        got.append(dest)
    return got


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("src"); ap.add_argument("out_prefix")
    ap.add_argument("--metaphor", default="horns", choices=sorted(METAPHORS))
    ap.add_argument("--takes", type=int, default=3)
    ap.add_argument("--ar", default="3:4")
    ap.add_argument("--extra", default="")
    a = ap.parse_args(argv)
    for f in edit(a.src, a.out_prefix, a.metaphor, a.takes, a.ar, a.extra):
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
