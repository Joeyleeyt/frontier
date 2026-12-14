"""lookreg.fonts — what every bundled font is and where it works (Phase 0).

    load() -> {"fonts": [...], "by_family": {...}}     stdlib only: reads lookreg/fonts.json
    python3 -m lookreg.fonts                            regenerate fonts.json (needs fontTools; run on a dev machine)

Each row: file (relative to the Frontier folder), dir, family (libass name, nameID 1), typo_family (nameID 16),
style (nameID 2), full (nameID 4), ps (nameID 6), weight (OS/2), italic, variable, css_alias (the family to declare
in @font-face — the libass family, so every engine says the same name), maps_alias (the family maps._font_css
derives from the file stem today; a map stack must name THIS to embed the file), engines {libass, chromium, maps,
pil, libass_default_instance_only}, coverage {cs, pl, de, quotes} + missing letters, latin_only (True when cs, pl or
de is missing). libass only sees assets/fonts. The variable faces already there (Roboto Condensed, EB Garamond,
Oswald, Lora, Playfair Display, Cinzel, Caveat, Kode Mono, Roboto Slab) render at their default instance only; never
ADD a variable face there (a variable Inter once broke "Inter SemiBold"). assets/kits/fonts are Chromium-only (+ PIL).
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
FONTS_JSON = HERE / "fonts.json"
DIRS = ("assets/fonts", "assets/kits/fonts")
LETTERS = {
    "cs": "áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ",
    "pl": "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ",
    "de": "äöüßÄÖÜ",
    "quotes": "„“”‚‘’«»–—",
}
_CACHE: dict = {}


def load() -> dict:
    """{"fonts": [rows], "by_family": {family: [rows]}, "by_file": {file: row}} — {} lists when fonts.json is missing."""
    if _CACHE:
        return _CACHE
    try:
        rows = json.loads(FONTS_JSON.read_text(encoding="utf-8")).get("fonts") or []
    except (OSError, ValueError, AttributeError):
        rows = []
    by_family, by_file = {}, {}
    for r in rows:
        by_family.setdefault(r.get("family"), []).append(r)
        by_file[r.get("file")] = r
    _CACHE.update({"fonts": rows, "by_family": by_family, "by_file": by_file})
    return _CACHE


def ok_for(family: str, lang: str = "en", engine: str = "libass") -> bool:
    """A family can be used for this language in this engine (False when unknown)."""
    rows = load().get("by_family", {}).get(family) or []
    lang = {"cz": "cs", "czech": "cs", "polish": "pl", "german": "de"}.get(str(lang).lower(), str(lang).lower())
    for r in rows:
        if not (r.get("engines") or {}).get(engine):
            continue
        if lang in ("cs", "pl", "de") and not (r.get("coverage") or {}).get(lang):
            continue
        return True
    return False


def _maps_alias(stem: str) -> str:
    # exactly what maps._font_css derives from a file name today
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem).replace("-", " ")


def regenerate() -> dict:
    """Scan the bundled fonts with fontTools and write fonts.json. Dev-time only (fontTools is not stdlib)."""
    from fontTools.ttLib import TTFont

    def name(f, i):
        try:
            n = f["name"].getName(i, 3, 1, 0x409) or f["name"].getName(i, 1, 0, 0)
            return str(n) if n is not None else ""
        except Exception:                                       # noqa: BLE001
            return ""
    rows = []
    for d in DIRS:
        for p in sorted((FRONTIER / d).glob("*")):
            if p.name.startswith(("._", ".")) or p.suffix.lower() not in (".ttf", ".otf"):
                continue
            f = TTFont(str(p), lazy=True)
            cmap = f.getBestCmap() or {}
            cov, miss = {}, {}
            for lang, chars in LETTERS.items():
                m = [c for c in chars if ord(c) not in cmap]
                cov[lang] = not m
                if m:
                    miss[lang] = "".join(m)
            os2 = f["OS/2"] if "OS/2" in f else None
            variable = "fvar" in f
            in_libass = d == "assets/fonts"
            fam = name(f, 1)
            rows.append({
                "file": f"{d}/{p.name}", "dir": d, "family": fam, "typo_family": name(f, 16), "style": name(f, 2),
                "full": name(f, 4), "ps": name(f, 6), "weight": int(getattr(os2, "usWeightClass", 400) or 400),
                "italic": bool(getattr(os2, "fsSelection", 0) & 1) if os2 is not None else False,
                "variable": variable, "axes": [a.axisTag for a in f["fvar"].axes] if variable else [],
                "css_alias": fam, "maps_alias": _maps_alias(p.stem) if in_libass else "",
                # a variable face in assets/fonts works in libass at its DEFAULT instance only (Roboto Condensed,
                # EB Garamond, Oswald … are in production that way); its named weights are not separate families
                "engines": {"libass": in_libass, "libass_default_instance_only": in_libass and variable,
                            "chromium": True, "maps": in_libass, "pil": True},
                "coverage": cov, "missing": miss, "latin_only": not (cov["cs"] and cov["pl"] and cov["de"]),
                "glyphs": len(f.getGlyphOrder()),
            })
            f.close()
    out = {"generated_by": "lookreg.fonts.regenerate (fontTools)", "dirs": list(DIRS), "fonts": rows}
    FONTS_JSON.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    _CACHE.clear()
    return out


if __name__ == "__main__":
    got = regenerate()
    lat = [r["file"] for r in got["fonts"] if r["latin_only"]]
    print(f"{len(got['fonts'])} fonts -> {FONTS_JSON}; latin_only: {lat}")
