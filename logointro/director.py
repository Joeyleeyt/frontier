"""logointro/director.py — the brand and the world of a channel's intro.

    brand_for_style(style)       look.brand of styles/<style>.json (read only), filled to the keys the variants use
    plates(variant, channel, brand, niche, out_dir)
                                 the background pictures a variant can use ("a" = the opening world, "b" = the hero
                                 backdrop), drawn once per channel through channels.draw (whatever image key the user
                                 has: kie / WaveSpeed / Algrow / Siray) and cached; none when no image service answers —
                                 every variant then draws its own procedural world.
    pins(niche)                  places for the globe from the channel's own words (Claude), or [] (random cities)

The prompts never name the channel, never ask for text, logos or real people; they describe a world in the brand's
colours that matches the niche (Robin's references: a red-lit room for a people channel, a border wall for closed
countries, a temple for old teachings).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent if (HERE.parent / "make_video.py").exists() else Path.home() / "Desktop" / "Frontier"
CACHE = Path(os.environ.get("FRONTIER_LOGOINTRO_DIR") or (Path.home() / ".frontier" / "logointro")) / "plates"
DEFAULT = {"ground": "#0E0D0C", "ink": "#F3EEE4", "accent": "#E3B25B", "accent2": "#C4553F", "glow": "#FFE7A8",
           "display": "EB Garamond", "display_file": "EB-Garamond.ttf", "text": "Roboto Condensed",
           "text_file": "Roboto-Condensed.ttf"}
# which plates a variant uses
NEEDS = {"neon": ("a", "b"), "smoke": (), "gold": ("a",), "glitch": (), "globe": (), "ink": (), "extrude": (),
         "chapter": ("a",)}


def brand_for_style(style: str) -> dict:
    b = dict(DEFAULT)
    try:
        d = json.loads((FRONTIER / "styles" / f"{style}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return b
    look = d.get("look") or {}
    br = look.get("brand") if isinstance(look.get("brand"), dict) else {}
    for k in DEFAULT:
        if br.get(k):
            b[k] = br[k]
    if not br:                                            # an older style: its accent list and title font
        acc = look.get("accent") if isinstance(look.get("accent"), list) else []
        if acc:
            b["accent"] = acc[0]
        if len(acc) > 2:
            b["accent2"] = acc[2]
    b["style"] = style
    return b


def _colour_words(hex_: str) -> str:
    """A plain-language name for a brand colour (image models follow words better than hex)."""
    h = str(hex_ or "#888888").lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    mx, mn = max(r, g, b), min(r, g, b)
    light = (mx + mn) / 510
    if mx - mn < 24:
        return "near-black" if light < 0.15 else ("charcoal grey" if light < 0.45 else ("silver grey" if light < 0.8 else "warm white"))
    if r >= g and r >= b:
        hue = "crimson red" if g < 90 and b < 110 else ("amber gold" if g > 140 and b < 120 else ("magenta pink" if b > 120 else "burnt orange"))
    elif g >= r and g >= b:
        hue = "emerald green" if r < 120 else "olive gold"
    else:
        hue = "deep blue" if r < 100 else "violet purple"
    return ("dark " if light < 0.25 else "") + hue


def _prompts(variant: str, brand: dict, niche: str, vibe: dict = None) -> dict:
    acc, acc2, ground = _colour_words(brand.get("accent")), _colour_words(brand.get("accent2")), _colour_words(brand.get("ground"))
    world = (niche or "documentary storytelling").strip()[:160]
    room = (f"Cinematic low-key photograph that sets the mood of a channel about {world}: a dark atmospheric place "
            f"lit only by a {acc} rim light from behind and above, thick haze, mostly {ground} and black, large empty "
            f"dark space in the centre, shallow depth of field, film grain, wide 16:9. No text, no logos, no letters, "
            f"no faces in focus, no recognisable people.")
    sky = (f"Painterly cinematic matte painting of dramatic layered clouds, deep {ground} sky at the top, the clouds "
           f"in the middle lit vivid {acc} from a hidden light behind them, {acc2} shadows in the foreground clouds, "
           f"symmetrical composition with a soft glow in the centre, wide 16:9. No text, no logos, no people.")
    collage = (f"Top-down collage of the objects of stories about {world}: old photographs, documents, money, maps and the "
               f"things of that world, scattered and overlapping on a dark table, high-contrast black and white "
               f"photograph, no readable text, no faces in focus, wide 16:9.")
    v = vibe or {}
    room, sky, collage = v.get("room") or room, v.get("sky") or sky, v.get("collage") or collage
    return {"a": collage if variant == "chapter" else room, "b": sky}


def plates(variant: str, channel: str, brand: dict, niche: str = "", log=print, vibe: dict = None) -> dict:
    need = NEEDS.get(variant, ())
    if not need:
        return {}
    out = {}
    pr = _prompts(variant, brand, niche, vibe)
    for k in need:
        key = hashlib.sha1(json.dumps([k, pr[k], brand.get("accent"), brand.get("ground")]).encode()).hexdigest()[:16]
        dest = CACHE / f"{key}.jpg"
        if not dest.exists():
            try:
                import sys
                if str(FRONTIER) not in sys.path:
                    sys.path.insert(0, str(FRONTIER))
                import channels
                CACHE.mkdir(parents=True, exist_ok=True)
                r = channels.draw(pr[k], dest, aspect="16:9", size=(1920, 1080))
                log(f"logointro: plate {variant}/{k} drawn by {r.get('engine')} (${r.get('usd', 0):.3f})")
            except Exception as e:                       # noqa: BLE001 - the variant draws its own world instead
                log(f"logointro: plate {variant}/{k} skipped ({str(e)[:120]}) — procedural world instead")
                continue
        out[k] = str(dest)
    return out


def pins(niche: str, title: str = "") -> list:
    """[[lat, lon, place], …] the channel is about (hub first) — Claude reads the niche; [] when it cannot say."""
    if not (niche or title):
        return []
    try:
        import sys
        if str(FRONTIER) not in sys.path:
            sys.path.insert(0, str(FRONTIER))
        import channels
        got = channels.ask_json(
            "A YouTube channel's logo intro shows a globe with 5-8 glowing places that the channel is about, the most "
            "important one first (the camera ends on it). Channel: " + (title or "") + ". What it covers: " + (niche or "") +
            ". Answer {\"pins\": [[latitude, longitude, \"place\"], …]} with real coordinates; [] if the channel is not "
            "about places.", max_tokens=1200)
        out = []
        for p in (got or {}).get("pins") or []:
            if isinstance(p, list) and len(p) >= 2 and -90 <= float(p[0]) <= 90 and -180 <= float(p[1]) <= 180:
                out.append([float(p[0]), float(p[1]), str(p[2]) if len(p) > 2 else ""])
        return out[:12]
    except Exception:                                    # noqa: BLE001
        return []
