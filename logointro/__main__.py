"""python3 -m logointro …  (run from the Frontier folder)

    make --logo FILE | --name "Channel"  [--style STYLE | --brand brand.json]  [--variants neon,globe,… | --auto N]
         [--niche "what the channel covers"] [--titles "t1|t2"] [--tagline "line"] [--vibe] [--plates auto|none] --out DIR
         (--vibe: art direction by the channel's topic — prompts, globe places, line; --auto N: the N best-fitting variants)
    vibe --style STYLE [--niche …] [--titles …] [--claude]   which variants fit the channel, and why
    variants                                   the variants, one line each
    use --style STYLE --file INTRO.mp4         put this intro in front of every video of a style ("" = off)
    join INTRO.mp4 FILM.mp4 OUT.mp4            the pipeline's join, standalone (stream copy when it verifies)
    kit                                        fetch the Epidemic sound kit (EPIDEMIC_API_KEY, MCP)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import VARIANTS


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="logointro")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--logo", default="")
    m.add_argument("--name", default="")
    m.add_argument("--style", default="")
    m.add_argument("--brand", default="")
    m.add_argument("--variants", default="neon,smoke,glitch,gold,globe,ink,extrude,chapter")
    m.add_argument("--niche", default="")
    m.add_argument("--plates", default="auto", choices=["auto", "none"])
    m.add_argument("--titles", default="")
    m.add_argument("--tagline", default="")
    m.add_argument("--vibe", action="store_true")
    m.add_argument("--auto", type=int, default=0)
    m.add_argument("--out", required=True)
    vb = sub.add_parser("vibe")
    vb.add_argument("--style", default="")
    vb.add_argument("--niche", default="")
    vb.add_argument("--titles", default="")
    vb.add_argument("--name", default="")
    vb.add_argument("--claude", action="store_true")
    sub.add_parser("variants")
    u = sub.add_parser("use")
    u.add_argument("--style", default="")
    u.add_argument("--channel", default="")
    u.add_argument("--file", default="")
    j = sub.add_parser("join")
    j.add_argument("intro")
    j.add_argument("film")
    j.add_argument("out")
    sub.add_parser("kit")
    a = ap.parse_args(argv)
    if a.cmd == "variants":
        for k, v in VARIANTS.items():
            print(f"{k:8s} {v['name']:9s} {v['what']}  — suits {v['suits']}")
        return 0
    if a.cmd == "vibe":
        from . import vibe
        print(json.dumps(vibe.direct(vibe.read(a.style, a.niche, [t for t in a.titles.split("|") if t.strip()], a.name),
                                     claude=a.claude), indent=1, ensure_ascii=False))
        return 0
    if a.cmd == "make":
        from . import director, make, vibe
        brand = json.loads(Path(a.brand).read_text(encoding="utf-8")) if a.brand else director.brand_for_style(a.style or "documentary")
        if not a.logo and not a.name:
            ap.error("make needs --logo or --name")
        vb = None
        if a.vibe or a.auto:
            vb = vibe.direct(vibe.read(a.style, a.niche, [t for t in a.titles.split("|") if t.strip()], a.name))
            print(f"logointro: the channel reads as {vb.get('claude_vibe') or vb['vibe_name']} — {', '.join(vb['ranked'][:4])}",
                  flush=True)
        variants = [v.strip() for v in a.variants.split(",") if v.strip()]
        if a.auto:
            variants = vb["ranked"][:a.auto]
        res = make.make(a.logo or None, a.out, brand, variants, name=a.name, plates="auto" if a.plates == "auto" else None,
                        niche=a.niche, tagline=a.tagline, vibe=vb)
        print(json.dumps(res, indent=1))
        return 0
    if a.cmd == "use":
        from . import hook
        key = f"channel:{a.channel}" if a.channel else f"style:{a.style}"
        print(json.dumps(hook.set_use(key, a.file), indent=1))
        return 0
    if a.cmd == "join":
        from . import hook
        print(json.dumps(hook.join(Path(a.intro), Path(a.film), Path(a.out))))
        return 0
    if a.cmd == "kit":
        from . import sound
        print(json.dumps({k: len(v) for k, v in sound.fetch_kit().items()}))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
