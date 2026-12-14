"""lookreg.pairings — curated FONT PAIRINGS for autostyle v2 (owned by the text workstream).

A pairing is a small type system: a head face (serif or display), a condensed sans for labels, a body sans, a serif
for detail lines, a mono, a light face for thin/neon lines, a stamp face and the caption face. Every family is a libass
family name EXACTLY as fonts.json records it (nameID 1 of a file in assets/fonts — the only folder libass sees), and
Chromium embeds the same files under the same name (fonts.json css_alias), so one pairing reads the same in the
captions, the labels over footage (textfx) and the creative kit.

Verified 2026-10-03 (text WS, build/text/pairings_verify.json): every face of every pairing exists in assets/fonts,
covers Czech, Polish and German (fontTools cmap via fonts.json) and RESOLVES in libass by that family name (a burn of
"Příliš žluťoučký kůň / Zażółć gęślą jaźń / Größe Übung" differs from the fallback face's burn). Faces are only asked
for at the weight their file has (no synthetic bold: `bold` below), and variable files render at their default
instance (Roboto Condensed, EB Garamond, Lora, Playfair Display, Cinzel, Kode Mono, Roboto Slab, Oswald.ttf).

Only faces that SHIP: a family whose file is listed in Frontier/.shipignore (Montserrat Light / Book belong to the
unreleased STRATA style) never fills a slot — a buyer's libass would set it in a fallback face and every fit / width
measured here would be wrong. verify() checks it (1.1-text, 10-03 fix round).

Entry keys: the standard registry fields of lookreg.common.entry (desc, fits, avoid, tier, tragedy_ok, requires,
excludes, cost, status, params) + the slots head, body, cond, serif, mono, light (thin lines: neon tubes), display
(big figures), stamp, caption, and latin_only, case (the pairing's natural label case).
    PAIRINGS            {id: entry}
    BOLD                {family: True}  families whose only / preferred face is a real Bold file (ask \\b1)
    pick(genome, lang)  the pairing id for a genome (explicit id > fonts that match a pairing > best fit by tags)
    fonts_of(id, lang)  {slot: family} with every slot filled and language-checked
    shipped(family)     False when a file of the family is in .shipignore (buyers do not get it)
    verify(lang=None)   problems ([] = fine) against lookreg/fonts.json and .shipignore (+ common.validate)
"""
import fnmatch
from pathlib import Path

from .common import entry

VERSION = "1.1-text"

_SLOTS = ("head", "body", "cond", "serif", "mono", "light", "display", "stamp", "caption")


def _p(desc, head, body, cond, serif, mono, display, caption, light="Roboto Condensed", stamp="Saira Stencil One",
       tier="documentary", fits=("any",), avoid=(), tragedy_ok=True, case="upper", status="draft"):
    return entry(desc, fits=fits, avoid=avoid, tier=tier, tragedy_ok=tragedy_ok, cost="free", status=status,
                 head=head, body=body, cond=cond, serif=serif, mono=mono, light=light, display=display, stamp=stamp,
                 caption=caption, latin_only=False, case=case)


PAIRINGS = {
    "documentary_classic": _p(
        "today's documentary set: Inter Display Black figures, Oswald labels, EB Garamond detail lines",
        head="Inter Display Black", body="Roboto Condensed", cond="Oswald", serif="EB Garamond", mono="Courier Prime",
        display="Inter Display Black", caption="Inter ExtraBold", status="approved"),
    "garamond_editorial": _p(
        "literary and quiet: EB Garamond heads, Barlow Condensed labels, DM Serif figures — biography, history, essays",
        head="EB Garamond", body="Barlow Condensed SemiBold", cond="Barlow Condensed", serif="EB Garamond",
        mono="Courier Prime", display="DM Serif Display", caption="Inter SemiBold", case="title",
        fits=("history_old", "history_modern", "biography", "culture", "mystery", "any")),
    "playfair_magazine": _p(
        "glossy magazine: Playfair Display heads and figures over Inter SemiBold — money, power, scandal",
        head="Playfair Display", body="Inter SemiBold", cond="Oswald", serif="Playfair Display", mono="Space Mono",
        display="Playfair Display", caption="Inter SemiBold", case="title",
        fits=("business", "finance_scandal", "biography", "culture", "politics")),
    "newsmagazine": _p(
        "weekly newsmagazine: DM Serif Display heads, Barlow Condensed labels, Space Mono data",
        head="DM Serif Display", body="Barlow Condensed SemiBold", cond="Barlow Condensed", serif="DM Serif Display",
        mono="Space Mono", display="DM Serif Display", caption="Barlow Condensed SemiBold", case="title",
        fits=("politics", "geopolitics", "true_crime", "business", "history_modern")),
    "inscription": _p(
        "carved inscription: Cinzel capitals, EB Garamond detail, Roboto Condensed labels — empires, antiquity, epics",
        head="Cinzel", body="Roboto Condensed", cond="Oswald", serif="EB Garamond", mono="Courier Prime",
        display="Cinzel", caption="Lora", stamp="Special Elite",
        fits=("history_old", "war", "biography", "culture"), avoid=("tech", "internet", "gaming")),
    "frontline": _p(
        "frontline dispatch: Oswald heads, Roboto Condensed labels, Lora detail — wars, disasters, crises",
        head="Oswald", body="Roboto Condensed", cond="Oswald", serif="Lora", mono="Courier Prime", display="Oswald",
        caption="Roboto Condensed", fits=("war", "disaster", "geopolitics", "regime", "politics")),
    "sport_modern": _p(
        "modern broadcast: Bebas Neue heads and figures, Inter SemiBold body — sport, business, internet",
        head="Bebas Neue", body="Inter SemiBold", cond="Bebas Neue", serif="Playfair Display", mono="Space Mono",
        display="Bebas Neue", caption="Inter SemiBold", fits=("sports", "business", "internet", "tech")),
    "magnate": _p(
        "business thriller: Anton heads and figures, Inter body, Playfair detail — empires, fortunes, collapses",
        head="Anton", body="Inter SemiBold", cond="Anton", serif="Playfair Display", mono="Space Mono",
        display="Anton", caption="Montserrat ExtraBold",
        fits=("business", "finance_scandal", "crime_org", "true_crime", "biography")),
    "geometric_stack": _p(
        "geometric weight contrast: Montserrat Black heads and figures, Poppins body, Playfair detail — kinetic "
        "stacks, modern explainers",
        head="Montserrat Black", body="Poppins SemiBold", cond="Barlow Condensed", serif="Playfair Display",
        mono="Space Mono", display="Montserrat Black", caption="Montserrat ExtraBold",
        fits=("business", "tech", "internet", "science")),
    "grotesk_tech": _p(
        "tech editorial: Archivo Black heads, Inter SemiBold body, Kode Mono data — companies, chips, AI",
        head="Archivo Black", body="Inter SemiBold", cond="Barlow Condensed", serif="Lora", mono="Kode Mono",
        display="Archivo Black", caption="Inter SemiBold", fits=("tech", "science", "space", "internet", "business")),
    "case_file": _p(
        "case file: EB Garamond heads, Courier Prime typed body and data, Oswald labels and figures, Special Elite "
        "only for stamps — spies, crimes, files",
        head="EB Garamond", body="Courier Prime", cond="Oswald", serif="EB Garamond", mono="Courier Prime",
        display="Oswald", caption="Inter SemiBold", stamp="Special Elite",
        fits=("espionage", "true_crime", "history_modern", "politics", "regime", "mystery")),
    "stencil_ops": _p(
        "operations room: Barlow Condensed Bold heads and figures, Space Mono data, a stencil only for stamps — "
        "military, intelligence",
        head="Barlow Condensed", body="Barlow Condensed SemiBold", cond="Barlow Condensed", serif="EB Garamond",
        mono="Space Mono", display="Barlow Condensed", caption="Barlow Condensed SemiBold",
        fits=("war", "espionage", "regime", "geopolitics"), tragedy_ok=False),
    "terminal": _p(
        "terminal: Space Mono heads, Kode Mono body, VT323 screen text — hackers, the internet, games",
        head="Space Mono", body="Kode Mono", cond="Barlow Condensed", serif="Lora", mono="VT323", display="Space Mono",
        caption="Kode Mono", light="Kode Mono", tier="stylised", tragedy_ok=False,
        fits=("tech", "internet", "gaming", "espionage"), avoid=("tragedy", "history_old")),
    "newsprint_slab": _p(
        "press room: Zilla Slab heads, Inter SemiBold body, Lora detail — newspapers, scandals, trials",
        head="Zilla Slab", body="Inter SemiBold", cond="Oswald", serif="Lora", mono="Courier Prime",
        display="Zilla Slab", caption="Inter SemiBold", case="title",
        fits=("politics", "history_modern", "crime_org", "true_crime", "business")),
    "retro_slab": _p(
        "Americana: Alfa Slab One heads, Poppins body, Bebas labels — sport legends, brands, the 50s-80s",
        head="Alfa Slab One", body="Poppins SemiBold", cond="Bebas Neue", serif="DM Serif Display", mono="Space Mono",
        display="Alfa Slab One", caption="Poppins SemiBold", tier="stylised", tragedy_ok=False,
        fits=("sports", "culture", "nostalgic", "business"), avoid=("tragedy",)),
    "quiet_science": _p(
        "quiet science: Lora heads, Inter SemiBold body, Kode Mono data, Roboto Condensed lines — space, nature, "
        "health",
        head="Lora", body="Inter SemiBold", cond="Barlow Condensed SemiBold", serif="Lora", mono="Kode Mono",
        display="Lora", caption="Inter SemiBold", case="sentence",
        fits=("science", "nature", "health", "space", "curious")),
}
# families whose face in assets/fonts is a real Bold file: ask libass for \b1 (never a synthetic bold elsewhere)
BOLD = {"Oswald": True, "Space Mono": True, "Barlow Condensed": True, "Zilla Slab": True, "Courier Prime": False,
        "Inter": True}
REGISTRY = {"pairings": PAIRINGS}
FROZEN = {"pairings": ["documentary_classic"]}
FALLBACK = "documentary_classic"

_LANGS = {"cz": "cs", "czech": "cs", "cs": "cs", "cestina": "cs", "pl": "pl", "polish": "pl", "polski": "pl",
          "de": "de", "german": "de", "deutsch": "de"}


def lang_code(lang) -> str:
    """'Czech' / 'cs' / 'čeština' -> 'cs' (en for anything without special letters)."""
    low = str(lang or "en").strip().lower()
    for k, v in _LANGS.items():
        if low.startswith(k):
            return v
    if low.startswith(("češ", "ces")):
        return "cs"
    return "en"


def _fonts():
    try:
        from . import fonts as _f
        return _f
    except Exception:                                   # noqa: BLE001 - no fonts.json: trust the curated list
        return None


def family_ok(family: str, lang: str = "en") -> bool:
    """A libass family from assets/fonts that covers the language (cs/pl/de checked; True when fonts.json is missing)."""
    f = _fonts()
    if f is None or not f.load().get("fonts"):
        return True
    return f.ok_for(family, lang_code(lang), "libass")


def fonts_of(pid: str, lang: str = "en") -> dict:
    """{slot: family} of a pairing; a slot whose face misses the language's letters falls back to the documentary
    pairing's face for that slot."""
    p = PAIRINGS.get(pid) or PAIRINGS[FALLBACK]
    base = PAIRINGS[FALLBACK]
    out = {}
    for s in _SLOTS:
        fam = p.get(s) or base[s]
        if not family_ok(fam, lang):
            fam = base[s]
        out[s] = fam
    return out


def _tags(genome: dict) -> set:
    an = (genome or {}).get("analysis") or {}
    return {str(x) for x in list(an.get("genre") or []) + list(an.get("tone") or [])}


def pick(genome: dict, lang: str = "en") -> str:
    """The pairing for a genome: an explicit id (genome.fonts.pairing / genome.text.pairing / genome.pairing), else
    the pairing whose head + body match genome.fonts, else the best fit by genre/tone tags (tragedy-safe, tier-safe),
    ties broken by the order above. Never a pairing with a face that misses the language."""
    g = genome or {}
    fonts = g.get("fonts") if isinstance(g.get("fonts"), dict) else {}
    tragedy = bool(((g.get("analysis") or {}).get("tragedy")))
    tier_ok = ("stylised", "documentary") if str(g.get("tier") or "") == "stylised" else ("documentary",)
    for cand in (fonts.get("pairing"), (g.get("text") or {}).get("pairing") if isinstance(g.get("text"), dict) else
                 None, g.get("pairing")):
        if cand in PAIRINGS and (PAIRINGS[cand]["tragedy_ok"] or not tragedy):
            return cand
    head, body = fonts.get("head"), fonts.get("body")
    if head:
        for pid, p in PAIRINGS.items():
            if p["head"] == head and (not body or body in (p["body"], p["cond"])) and (p["tragedy_ok"] or not tragedy):
                return pid
    tags = _tags(g)
    first = next(iter(list((g.get("analysis") or {}).get("genre") or [])), None)
    best, score = FALLBACK, -1.0
    for i, (pid, p) in enumerate(PAIRINGS.items()):
        if tragedy and not p["tragedy_ok"]:
            continue
        if p["tier"] not in tier_ok and pid != FALLBACK:
            continue
        if set(p["avoid"]) & tags:
            continue
        s = len(set(p["fits"]) & tags) * 2.0 + (0.25 if "any" in p["fits"] else 0.0) - i * 0.01
        if p["fits"] and p["fits"][0] in tags:
            s += 0.75                                   # the pairing's own first genre
        if first and first in p["fits"]:
            s += 0.5                                    # the title's main genre
        if pid == FALLBACK:
            s -= 0.6                                    # the documentary set only when nothing fits better
        if s > score:
            best, score = pid, s
    return best


_FRONTIER = Path(__file__).resolve().parent.parent
_SHIPIGNORE: list = []


def _shipignore() -> list:
    """The patterns of Frontier/.shipignore (gitignore-like; [] on a buyer's machine, where the file is not shipped)."""
    if not _SHIPIGNORE:
        try:
            lines = (_FRONTIER / ".shipignore").read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        _SHIPIGNORE.extend(ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#"))
        if not _SHIPIGNORE:
            _SHIPIGNORE.append("")                      # read once: an empty marker, never matches
    return [p for p in _SHIPIGNORE if p]


def _ignored(rel: str) -> bool:
    rel = str(rel).replace("\\", "/").lstrip("/")
    for pat in _shipignore():
        p = pat.lstrip("/")
        if p.endswith("/"):
            if rel.startswith(p) or fnmatch.fnmatch(rel, p + "*"):
                return True
        elif fnmatch.fnmatch(rel, p) or rel.startswith(p + "/") or ("/" not in p and
                                                                    fnmatch.fnmatch(rel.rsplit("/", 1)[-1], p)):
            return True
    return False


def shipped(family: str) -> bool:
    """False when any assets/fonts file of the libass family is listed in .shipignore (a buyer would not have it)."""
    f = _fonts()
    if f is None:
        return True
    rows = [r for r in (f.load().get("by_family") or {}).get(family) or [] if (r.get("engines") or {}).get("libass")]
    return not any(_ignored(r.get("file") or "") for r in rows)


def verify(lang=None) -> list:
    """Problems of the registry against lookreg/fonts.json and .shipignore: unknown family, not visible to libass,
    missing cs/pl/de letters (for `lang`, or all three when lang is None), a face buyers do not get (.shipignore),
    a BOLD flag on a family without a bold file, an entry lookreg.common.validate rejects."""
    f = _fonts()
    if f is None:
        return ["lookreg.fonts unavailable"]
    by_fam = f.load().get("by_family") or {}
    probs = []
    langs = [lang_code(lang)] if lang else ["cs", "pl", "de"]
    for pid, p in PAIRINGS.items():
        for s in _SLOTS:
            fam = p.get(s)
            rows = [r for r in by_fam.get(fam) or [] if (r.get("engines") or {}).get("libass")]
            if not rows:
                probs.append(f"{pid}.{s}: {fam!r} is not a libass family in assets/fonts")
                continue
            for lg in langs:
                if lg in ("cs", "pl", "de") and not any((r.get("coverage") or {}).get(lg) for r in rows):
                    probs.append(f"{pid}.{s}: {fam} misses {lg} letters")
            bad = [r.get("file") for r in rows if _ignored(r.get("file") or "")]
            if bad:
                probs.append(f"{pid}.{s}: {fam} is not shipped to buyers ({', '.join(map(str, bad))} in .shipignore)")
    for fam, b in BOLD.items():
        rows = by_fam.get(fam) or []
        if b and not any(int(r.get("weight") or 400) >= 700 for r in rows):
            probs.append(f"BOLD[{fam}]: no bold file")
    try:
        from . import common as _c
        probs += _c.validate(PAIRINGS, "pairings")
    except Exception as e:                              # noqa: BLE001
        probs.append(f"common.validate failed: {type(e).__name__}: {e}")
    return probs


def adapt(genome: dict, lang: str = "en") -> dict:
    """Pairings are resolved by text/creative adapt(); this module writes no look keys. Always {}."""
    return {}


# Orchestrator approvals 2026-10-03 18:40, after a visual check of build/text/sheet_pairings.jpg (every pairing renders
# cs/pl/de cleanly over real footage; case_file and stencil_ops were re-cut in the fix round — EB Garamond and Barlow
# Condensed heads). Without these, every v2 title fell back to the one approved pairing (documentary_classic).
for _k in ("garamond_editorial", "playfair_magazine", "newsmagazine", "inscription", "frontline", "sport_modern",
           "magnate", "geometric_stack", "grotesk_tech", "case_file", "stencil_ops", "terminal", "newsprint_slab",
           "retro_slab", "quiet_science"):
    if _k in PAIRINGS:
        PAIRINGS[_k]["status"] = "approved"
