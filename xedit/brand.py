#!/usr/bin/env python3
"""xedit/brand.py — ONE BRAND KIT per video (Robin 10-15: "musí to být stejná vizuální identita, ať to vypadá branded
každé video"): two font families + one palette (ground / ink / accent / accent2 / glow) + one tag shape + one texture
stack, decided once per job and pushed into every module through the look keys they already read.

    build(family, palette=None)  -> brand dict (from the XEDIT family's tokens; COBRA's display face = the palette's)
    apply(look, brand)           -> the look with the brand pushed into: accent / caption_accent (captions, labels,
                                    docgfx rules, maps highlight), title_font + title_font_file (docgfx titles, map
                                    titles), captions.font, maps.font / label_font / sub_font + maps.sat fonts
                                    (satellite zooms), textfx.palette, kit_palette (kits), and look.brand itself
                                    (XEDIT specs, overlay labels, the brand gate)
    node_colors(skill, brand)    -> colour/font params for an XEDIT text skill

Where a module still hard-codes a face (docgfx "Doc Sans" = Roboto Condensed for chart labels, cinema year cards), the
brand gate (dlc / run_proof) reports it instead of hiding it.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / "assets" / "fonts"
KFONTS = HERE.parent / "assets" / "kits" / "fonts"

FILES = {"Playfair Display": "PlayfairDisplay.ttf", "EB Garamond": "EB-Garamond.ttf", "Cinzel": "Cinzel.ttf",
         "DM Serif Display": "DMSerifDisplay.ttf", "Lora": "Lora.ttf", "Inter": "Inter-Bold.ttf",
         "Anton": "Anton-Regular.ttf", "Courier Prime": "CourierPrime-Bold.ttf", "InterVar": "InterVar.ttf",
         "Roboto Condensed": "Roboto-Condensed.ttf", "Oswald": "Oswald-Bold.ttf"}

# the families' own identities (xedit/styles/*.json drafts, the samples) — a video wears ONE of them everywhere
FAMILY = {
    "cobra": {"display": "Playfair Display", "text": "Inter", "ground": "#14171C", "ink": "#F2EAD8",
              "accent": "#E8B04A", "accent2": "#B11A1A", "glow": "#FFE7A8", "tag": "plain",
              "texture": {"grain": 0.045, "vignette": 0.32, "bloom": 0.22}},
    "gambit": {"display": "Anton", "text": "Courier Prime", "ground": "#9C9C9C", "ink": "#131216",
               "accent": "#B00020", "accent2": "#0A14B8", "glow": "#E8E8E8", "tag": "box",
               "texture": {"grain": 0.10, "vignette": 0.40, "bloom": 0.25, "grille": 6}},
    "ember": {"display": "InterVar", "text": "InterVar", "ground": "#170C08", "ink": "#E2E4E2",
              "accent": "#D47E31", "accent2": "#C00010", "glow": "#F7E4C4", "tag": "plain",
              "texture": {"grain": 22, "vignette": 0.62, "bloom": 0.24}},
    "intel": {"display": "Oswald", "text": "Inter", "ground": "#101820", "ink": "#EDEFF2",
              "accent": "#F2C230", "accent2": "#E0453A", "glow": "#FFFFFF", "tag": "box",
              "texture": {"grain": 0.05, "vignette": 0.3, "bloom": 0.15}},
    "blueprint": {"display": "Anton", "text": "Inter", "ground": "#1B178C", "ink": "#EEEFF4",       # library/_families.json
                  "accent": "#DDB03E", "accent2": "#31A2AD", "glow": "#FFE7A8", "tag": "box",
                  "texture": {"grain": 0.03, "vignette": 0.25, "bloom": 0.12}},
}


TYPED = "Courier Prime"


def font_file(family: str) -> str:
    """The .ttf of a family name: FILES, else the fonts folders by name (the library's own rule, expand.font_entries)."""
    f = FILES.get(family) or ""
    if f and ((FONTS / f).exists() or (KFONTS / f).exists()):
        return f
    want = re.sub(r"[^a-z0-9]", "", str(family or "").lower())
    if not want:
        return ""
    cand = sorted((p for d in (FONTS, KFONTS) if d.exists() for p in d.glob("*.ttf")
                   if re.sub(r"[^a-z0-9]", "", p.stem.lower()).startswith(want)), key=lambda p: (len(p.stem), p.name))
    return cand[0].name if cand else ""


def css(family: str, fallback: str = "sans-serif") -> str:
    return f"'{family}', {fallback}"


def library_kit(family: str) -> dict:
    """EDITQ 10-21: a library family's own kit (library/_families.json brand) in this module's keys. Armáda (✨, 10-16)
    chose ROSTER, which had no kit here — COBRA's Playfair + gold re-set every DOSSIER label and decode of its cold
    open, the devices lost the type that makes them read (Bebas caps, one red)."""
    try:
        b = (json.loads((HERE / "library" / "_families.json").read_text(encoding="utf-8")).get(family) or {}).get("brand")
    except (OSError, ValueError):
        return {}
    if not isinstance(b, dict) or not b.get("display_font"):
        return {}
    return {"display": b["display_font"], "text": b.get("text_font") or "Inter", "ground": b.get("ground") or "#0E0D0C",
            "ink": b.get("ink") or "#F2F2F2", "accent": b.get("accent") or "#C8102E",
            "accent2": b.get("accent2") or b.get("accent") or "#C8102E", "glow": b.get("ink") or "#FFFFFF", "tag": "box",
            "texture": {"grain": 0.05, "vignette": 0.3, "bloom": 0.12}}


def build(family: str, palette: dict = None) -> dict:
    """The brand of a video whose compositions are of `family` (COBRA's display face = the palette's title font)."""
    lib = {} if family in FAMILY else library_kit(family)
    b = dict(FAMILY.get(family) or lib or FAMILY["cobra"])
    b["family"] = family if (family in FAMILY or lib) else "cobra"
    pf = ((palette or {}).get("fonts") or {}).get("title")
    if b["family"] == "cobra" and pf in FILES:
        b["display"] = pf
    b["display_file"] = font_file(b["display"])
    b["text_file"] = font_file(b["text"])
    b["typed"] = TYPED                         # the documents' typewriter face (paper notes, tags, stamps of the
    b["texture"] = dict(b.get("texture") or {})  # showcase / COBRA document devices): ONE third face, named in the kit
    return b


def _ass(hex_: str) -> str:
    h = str(hex_ or "#FFFFFF").lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def apply(look: dict, brand: dict) -> dict:
    """Push the brand into the look keys every module reads (in place; returns the look)."""
    look = look if isinstance(look, dict) else {}
    old = look.get("accent") if isinstance(look.get("accent"), list) else []
    warn = old[3] if len(old) > 3 and isinstance(old[3], str) else "#C4553F"
    look["accent"] = [brand["accent"], brand["ink"], brand["accent2"], warn]
    look["caption_accent"] = _ass(brand["accent"])
    look["title_font"] = brand["display"]
    if brand.get("display_file"):
        look["title_font_file"] = brand["display_file"]
    cap = dict(look.get("captions") or {}) if isinstance(look.get("captions"), dict) else {}
    cap["font"] = brand["text"]
    look["captions"] = cap
    mp = dict(look.get("maps") or {}) if isinstance(look.get("maps"), dict) else {}
    if look.get("maps") is not False:
        mp.update(font=css(brand["display"]), label_font=css(brand["text"]), sub_font=css(brand["text"]),
                  zoom_accent=brand["accent"])                   # satellite zoom titles/pins (run 4: crimson)
        sat = dict(mp.get("sat") or {}) if isinstance(mp.get("sat"), dict) else {}
        if brand.get("display_file"):
            sat["title_font"] = brand["display_file"]
        if brand.get("text_file"):
            sat["kicker_font"] = brand["text_file"]
        mp["sat"] = sat
        look["maps"] = mp
    tf = look.get("textfx")
    if isinstance(tf, dict):
        tf = dict(tf)
        tf["palette"] = {"ink": brand["ink"], "accent": brand["accent"], "accent2": brand["accent2"],
                         "glow": brand["glow"]}
        text = "Inter" if brand["text"] == "InterVar" else brand["text"]
        disp = "Inter" if brand["display"] == "InterVar" else brand["display"]
        fonts = dict(tf.get("fonts") or {})                       # the name/place labels in the brand's faces (run 4:
        fonts.update(head=disp, display=disp, serif=disp, body=text, cond=text, light=text, caption=text,    # condensed sans)
                     mono=brand.get("typed") or TYPED, stamp=brand.get("typed") or TYPED)
        tf["fonts"] = fonts
        tf.pop("pairing", None)
        look["textfx"] = tf
    if str(look.get("graphics") or "") == "kit":                 # a generated kit: its roles take the brand colours
        kp = dict(look.get("kit_palette") or {}) if isinstance(look.get("kit_palette"), dict) else {}
        kp.update(accent=brand["accent"], accent2=brand["accent2"], ink=brand["ink"])
        look["kit_palette"] = kp
    look["brand"] = {k: brand[k] for k in ("family", "display", "display_file", "text", "text_file", "typed", "ground",
                                           "ink", "accent", "accent2", "glow", "tag", "texture") if k in brand}
    return look


def of_look(look: dict) -> dict:
    b = (look or {}).get("brand")
    return b if isinstance(b, dict) and b.get("display") else {}


def node_colors(skill: str, brand: dict) -> dict:
    """Brand params for an XEDIT text skill (COBRA r06 serif titles, names, dates, strips)."""
    if not brand:
        return {}
    if skill == "glow_serif_title":
        return {"font": brand["display"], "color": "#FFFFFF" if brand["family"] != "gambit" else brand["ink"]}
    if skill == "stack_name_cascade":
        return {"font": brand["display"], "color": brand["ink"], "glow": brand["glow"]}
    if skill == "type_date":
        return {"font": brand["display"], "color": brand["ink"]}
    if skill == "doc_strips_float":
        return {"accent": brand["accent2"], "bokeh_color": brand["accent"]}
    if skill == "bokeh_discs":
        return {"color": brand["accent"]}
    return {}


def summary(brand: dict) -> str:
    return (f"{brand.get('family')}: {brand.get('display')} + {brand.get('text')} · ground {brand.get('ground')} · ink "
            f"{brand.get('ink')} · accent {brand.get('accent')} / {brand.get('accent2')} · tag {brand.get('tag')}")


if __name__ == "__main__":
    import sys
    print(json.dumps(build(sys.argv[1] if len(sys.argv) > 1 else "cobra"), indent=1))
