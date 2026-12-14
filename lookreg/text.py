"""lookreg.text — text devices over footage (libass), caption systems and positions (owned by the text workstream).

PLACEMENTS, CASES and GLOW_FAMILIES live in lookreg.common (shared with creative / photofx / maps). adapt(genome, lang)
returns the look fragment {"textfx": {...}, "captions": {...}} (captions always at the bottom: Robin 10-04; no
"center_subtitles" any more) — text is the only writer
of those keys, and never writes look.labels (textfx owns the labels of a v2 look). Caption keys live ONLY in
look.captions (what make_video and textfx.caption_band read); look.textfx.v is the schema version (info only).

Tragedy gate: a device / placement is kept off a tragedy when its entry says tragedy_ok False OR lists "tragedy" in
avoid. RETIRED maps the frozen ids taken out after the 10-03 review (stamp, ticker) and on 10-21 (chyron, terminal,
highlighter: Robin never wants a label's text in a filled box) to another device.

Device params: kinds = overlay kinds it sets (name / place / date / number / phrase), role = hero | label | both,
min_gap_s = how soon it may come back, sound = the SFX it asks for (textfx.marks). Every device renders through
libass in the final mux (cost free). Sheets: build/text/sheet_devices_*.jpg (python3 textfx.py demo).
"""
from .common import entry, PLACEMENTS, CASES, GLOW_FAMILIES   # noqa: F401 - re-exported for the brain

VERSION = "1.1-text"

_ST = dict(tier="stylised", tragedy_ok=False)
_K_ALL = ["name", "place", "date", "number", "phrase"]


def _d(desc, kinds, role="both", gap=0.0, **kw):
    params = {"kinds": list(kinds), "role": role, "min_gap_s": gap}
    params.update(kw.pop("params", {}))
    return entry(desc, params=params, **kw)


DEVICES = {
    "editorial_line": _d("one quiet serif line wiping in (smoothstep mask) over a short accent rule, detail line in "
                         "the body sans — the documentary default", _K_ALL, status="approved"),
    "condensed_label": _d("tall condensed capitals rising out of a baseline mask beside an accent bar, tracked role "
                          "line — broadcast name card", ["name", "place", "date", "phrase"], role="label",
                          status="approved"),
    "typewriter": _d("letters typed on in the mono with a block caret that blinks out; on a bright page a black bar "
                     "opens first — documents, dates, places", _K_ALL,
                     fits=["espionage", "history_modern", "true_crime", "politics", "any"], status="approved"),
    "terminal": _d("phosphor text typed on a dark scan-lined screen panel with a keyline, screen bloom",
                   _K_ALL, gap=20.0, fits=["tech", "internet", "espionage", "gaming"], avoid=["tragedy"], **_ST,
                   status="draft"),   # RETIRED 10-21 -> typewriter
    "highlighter": _d("a hand-cut marker block sweeps in behind dark type (Vox) — a key phrase or figure",
                      ["phrase", "number", "name"], role="hero", gap=30.0,
                      fits=["politics", "business", "internet", "science", "any"], avoid=["tragedy"],
                      tragedy_ok=False, status="draft"),   # RETIRED 10-21 -> marker_underline
    "giant_number": _d("one figure counting up with smoothstep, landing with a light flash, accent rule + tracked "
                       "caption; full_bleed dims the shot behind it", ["number"], role="hero", gap=40.0,
                       status="approved"),
    "neon_line": _d("a single thin line flickering on as a neon tube (forces the neon glow on itself)",
                    ["phrase", "place", "name", "number"], role="hero", gap=45.0,
                    fits=["tech", "internet", "gaming", "crime_org"], avoid=["tragedy", "history_old"],
                    requires={"glow": ["neon", "bloom"]}, **_ST, status="approved"),
    "kinetic_stack": _d("an editorial type stack of a 3+ word phrase: small tracked capitals, a serif line as written, "
                        "the punch word in the heavy head face rising out of a baseline mask, a thin accent rule "
                        "beside it; full_bleed dims the shot (redesigned 10-03)", ["phrase"], role="hero", gap=60.0,
                        fits=["business", "tech", "internet", "sports", "science", "politics", "any"],
                        avoid=["tragedy"], tragedy_ok=False),
    "chyron": _d("broadcast lower third: dark bar wipes in with an accent tab, role on an accent bar beneath",
                 ["name", "place", "date"], role="label", fits=["politics", "geopolitics", "internet", "sports",
                                                                "business", "any"], status="draft"),   # RETIRED 10-21
    "dateline": _d("PLACE — DETAIL typed in tracked mono under a short accent rule, like a wire dateline",
                   ["place", "date", "name"], role="label", status="approved"),
    "tracking_title": _d("wide caps whose letter-spacing opens slowly (2.4 s ease-out) as they fade up",
                         ["phrase", "place", "name"], role="hero", gap=50.0, status="approved"),
    "focus_pull": _d("text racks into focus from a blur with a 106 -> 100 % settle", _K_ALL, status="approved"),
    "redaction": _d("a declassified line typed in the mono; the key word (surname, the figure) is typed under a "
                    "redaction bar that slides off once the line is done, a thin accent rule marks it. On a bright "
                    "even page it types black ink onto the page itself; never redacts a whole label (redesigned "
                    "10-03)", ["name", "phrase", "number"], gap=45.0,
                    fits=["espionage", "regime", "true_crime", "politics"], avoid=["tragedy"], tragedy_ok=False),
    "split_flap": _d("a Solari split-flap board: two-tone cells with a hinge line cutting each letter, cells flip "
                     "through letters (digits through digits) and land left to right in two halves (redesigned "
                     "10-03)", ["place", "date", "number"], gap=30.0,
                     fits=["business", "history_modern", "sports", "tech", "any"], avoid=["tragedy"],
                     tragedy_ok=False),
    "marker_underline": _d("a hand-drawn marker stroke wipes under the key word of a quiet serif line",
                           ["phrase", "name", "number"], gap=30.0, avoid=["tragedy"], tragedy_ok=False,
                           status="approved"),
    "bracket_callout": _d("four corner brackets close in on a tracked label, optional leader line to a point in the "
                          "shot (freeze-frame callouts from devices)", ["name", "number", "place"],
                          fits=["tech", "war", "espionage", "science", "space", "any"], status="approved"),
}
# Frozen ids taken OUT after the 10-03 review (they could not look premium over moving footage): a genome that still
# names one gets the device on the right (adapt() and textfx.normalise() both map it). A rubber stamp over live
# footage is a sticker (the creative kit's `stamp` text anim and the objects' `stamp_word` textcut stamp on paper);
# a crawl repeating one figure is TV chrome, not a fact.
# Robin 2026-10-21 ("vlevo dole dáváš takový ten text do toho rectangle, to nesmíš dělat… vždycky nahradit nějak
# jinak"): a label's text never sits in a filled box — the broadcast bar, the screen panel and the marker block go
# to their boxless twins (their entries stay so old genomes validate; status draft keeps them off the menus).
RETIRED = {"stamp": "typewriter", "ticker": "giant_number", "chyron": "condensed_label", "terminal": "typewriter",
           "highlighter": "marker_underline"}
CAPTION_MODES = {   # the engine's existing caption modes (make_video._build_burn_ass); an unknown mode renders as comic
    "line": entry("default: one line, karaoke word highlight (look.captions without mode)", status="approved"),
    "cluster": entry("words gather in a block left, next line right, techno mono", **_ST, status="approved"),
    "typewriter": entry("black bar top-left, the line types into it (output must never change: zimna-wojna)",
                        status="approved"),
    "shout": entry("2-3 words, heavy caps with a red stroke, popping in", avoid=["tragedy", "serious"], **_ST,
                   status="approved"),
    "pop": entry("a few centred words with a soft glow, key word in accent", avoid=["tragedy", "serious"], **_ST,
                 status="approved"),
    "comic": entry("one bold outlined line that pops in", avoid=["tragedy", "serious"], **_ST, status="approved"),
    "pill": entry("4-6 words in a dark rounded pill, said word in accent", status="approved"),
    "stack": entry("kinetic build beside the picture, serif italic last word", **_ST, status="approved"),
    "off": entry("no captions (a real choice for footage-first films)", status="approved"),
}
# Robin 2026-10-04: captions ALWAYS at the bottom. lower_third / center / top stay as (frozen) ids so old genomes
# validate, but adapt() and textfx.caption_keys resolve them to "bottom" (textfx.lock_look guards every auto look).
CAPTION_POS = {
    "bottom": entry("bottom centre (margin_v 96 today; just inside the picture of a scope frame)", status="approved"),
    "lower_third": entry("RESOLVES TO bottom (Robin 10-04: captions always at the bottom)", status="approved"),
    "center": entry("RESOLVES TO bottom (Robin 10-04: captions always at the bottom)", status="approved"),
    "top": entry("RESOLVES TO bottom (Robin 10-04: captions always at the bottom)", status="approved"),
    "in_bar": entry("inside the bottom bar of a scope / film-gate frame, like cinema subtitles",
                    requires={"frame": ["scope_239", "scope_200", "film_gate", "inset_keyline"]}, status="approved"),
}

REGISTRY = {"devices": DEVICES, "placements": PLACEMENTS, "cases": CASES, "glows": GLOW_FAMILIES,
            "caption_modes": CAPTION_MODES, "caption_pos": CAPTION_POS}
FROZEN = {
    "devices": ["editorial_line", "condensed_label", "typewriter", "terminal", "highlighter", "giant_number",
                "neon_line", "kinetic_stack", "chyron", "dateline", "tracking_title", "focus_pull",
                "redaction", "split_flap", "marker_underline", "bracket_callout"],   # stamp, ticker: RETIRED
    "placements": ["lower_left", "centre_small", "dateline_credit", "right_panel", "full_bleed", "vertical_side",
                   "letterbox_bar", "hud_corners", "top_centre"],
    "caption_modes": ["line", "cluster", "typewriter", "shout", "pop", "comic", "pill", "stack", "off"],
    "caption_pos": ["bottom", "lower_third", "center", "top"],
}

_PAPER = ("paper_desk", "newsprint", "cork_board", "light_table")
_GLOW_DARK = ("void_black", "navy_falloff", "glass_dark", "charcoal_light")
_SCOPE = ("scope_239", "scope_200")
_DOC_TONES = ("tragedy", "serious")
_LOUD_CAPS = ("shout", "pop", "comic", "cluster", "stack")


# the ground family of the frozen worlds, until lookreg.worlds names each world's creative ground itself
_WORLD_GROUND = {"case_file": "paper_desk", "cold_war_paper": "paper_desk", "newsroom_1980s": "newsprint",
                 "sun_bleached_atlas": "paper_desk", "courtroom_sketch": "paper_desk", "glass_tower": "glass_dark",
                 "dark_globe": "navy_falloff", "neon_city": "void_black", "ops_room": "charcoal_light",
                 "blueprint_lab": "blueprint", "museum_exhibit": "charcoal_light", "arcade_hud": "void_black",
                 "frontline_dispatch": "concrete", "broadcast_archive": "charcoal_light"}


def _world(genome: dict) -> tuple:
    """(world id, its tier, its ground) — the ground (a creative GROUNDS id, "" when unknown) is what the world's
    graphics are set on; glow rules key off it."""
    g = genome or {}
    w = str(g.get("world") or "")
    tier, ground = "documentary", ""
    try:
        from . import worlds as _w
        e = (getattr(_w, "WORLDS", {}) or {}).get(w) or {}
        tier = e.get("tier") or tier
        ground = str((e.get("params") or {}).get("ground") or e.get("ground") or "")
    except Exception:                                       # noqa: BLE001 - worlds not loadable: documentary
        pass
    cre = g.get("creative") if isinstance(g.get("creative"), dict) else {}
    ground = str(cre.get("ground") or ground or _WORLD_GROUND.get(w, ""))
    return w, tier, ground


def _glow(genome: dict, tragedy: bool, ground: str, tier: str = "documentary") -> dict:
    g = (genome or {}).get("glow")
    if isinstance(g, dict):
        fam, st = str(g.get("family") or g.get("id") or "none"), g.get("strength", 0.6)
    else:
        fam, st = str(g or "none"), 0.6
    try:
        st = max(0.0, min(1.0, float(st)))
    except (TypeError, ValueError):
        st = 0.6
    if fam not in GLOW_FAMILIES:
        fam = "none"
    if tragedy or ground in _PAPER:                 # SPEC 7.6: none, or halation <= 0.3
        if fam != "halation":
            fam = "halation" if fam in ("bloom", "halo") else "none"
        st = min(st, 0.3)
    if fam in ("bloom", "neon") and ground and ground not in _GLOW_DARK and not ground.startswith("footage"):
        fam = "soft"                   # neon / bloom only on void / navy / glass / charcoal worlds (lookreg.common)
    if (GLOW_FAMILIES.get(fam) or {}).get("tier") == "stylised" and tier != "stylised":
        fam = {"bloom": "halo", "neon": "rim"}.get(fam, "soft")   # the documentary tier keeps a quieter light
    return {"family": fam, "strength": round(st, 2)}


def _ok_device(dev, tragedy: bool, tier: str, glow_fam: str, fallback: str) -> str:
    e = DEVICES.get(RETIRED.get(dev, dev))
    if not e:
        return fallback
    dev = RETIRED.get(dev, dev)
    if tragedy and (not e.get("tragedy_ok", True) or "tragedy" in (e.get("avoid") or [])):
        return fallback
    if e.get("tier") == "stylised" and tier != "stylised":
        return fallback
    need = (e.get("requires") or {}).get("glow")
    if need and glow_fam not in need:
        return fallback
    return dev


def adapt(genome: dict, lang: str = "en") -> dict:
    """genome -> {"textfx": {...}, "captions": {...}} (+ "center_subtitles"): validated ids only, every face
    language-checked, tragedies and documentary worlds kept off the stylised devices, neon/bloom only where the
    world is dark, captions validated against the engine's modes. {} for an empty genome (today)."""
    g = genome or {}
    if not g:
        return {}
    try:
        from . import pairings as _p
    except Exception:                                       # noqa: BLE001
        _p = None
    an = g.get("analysis") or {}
    tones = set(an.get("tone") or [])
    tragedy = bool(an.get("tragedy")) or "tragedy" in tones
    lg = _p.lang_code(lang or an.get("language") or "en") if _p is not None else "en"
    _w, tier, ground = _world(g)
    if str(g.get("tier") or "") == "stylised" and not tragedy:
        tier = "stylised"
    t = g.get("text") if isinstance(g.get("text"), dict) else {}
    glow = _glow(g, tragedy, ground, tier)
    hero = _ok_device(t.get("hero"), tragedy, tier, glow["family"], "editorial_line")
    label = _ok_device(t.get("label"), tragedy, tier, glow["family"], "condensed_label")
    if DEVICES[label]["params"]["role"] == "hero":
        label = "condensed_label"           # names / places / dates need a label device (a hero one fits none)
    foot = g.get("footage") if isinstance(g.get("footage"), dict) else {}
    fxg = g.get("fx") if isinstance(g.get("fx"), dict) else {}
    frame = str(foot.get("frame") or g.get("frame") or fxg.get("frame") or "full")
    place = t.get("placement") if t.get("placement") in PLACEMENTS else "lower_left"
    pe = PLACEMENTS.get(place) or {}
    if (tragedy and (not pe.get("tragedy_ok", True) or "tragedy" in (pe.get("avoid") or []))) or (
            pe.get("tier") == "stylised" and tier != "stylised"):
        place = "lower_left"
    if place == "letterbox_bar" and frame not in _SCOPE:
        place = "lower_left"
    pid = _p.pick(g, lg) if _p is not None else "documentary_classic"
    pe_ = (_p.PAIRINGS.get(pid) if _p is not None else None) or {}
    if pe_.get("tier") == "stylised" and tier != "stylised":
        pid = "documentary_classic"
    fonts = _p.fonts_of(pid, lg) if _p is not None else {}
    for slot, fam in ((g.get("fonts") or {}) if isinstance(g.get("fonts"), dict) else {}).items():
        if slot in fonts and isinstance(fam, str) and (_p is None or _p.family_ok(fam, lg)):
            fonts[slot] = fam
    case = t.get("case") if t.get("case") in CASES else (pe_.get("case") or "upper")
    pal = g.get("palette") if isinstance(g.get("palette"), dict) else {}
    palette = {k: pal[k] for k in ("ink", "accent", "accent2", "glow") if isinstance(pal.get(k), str)}
    sig = []
    for s in g.get("signature") or []:
        d = str(s.get("device") or "") if isinstance(s, dict) else ""
        if d.startswith("text:") and _ok_device(d[5:], tragedy, tier, glow["family"], "") != "":
            sig.append(dict(s, device="text:" + RETIRED.get(d[5:], d[5:])))
    tf = {"v": 1, "hero": hero, "label": label, "placement": place, "glow": glow, "case": case, "pairing": pid,
          "fonts": fonts, "palette": palette, "frame": frame, "tragedy": tragedy,
          "density": {"per_min": 4, "phrase_every_s": 180}}
    if sig:
        tf["signature"] = sig
    out = {"textfx": tf}
    cap = t.get("captions") if isinstance(t.get("captions"), dict) else {}
    if cap:
        mode = str(cap.get("mode") or "line").lower()
        cm = CAPTION_MODES.get(mode)
        if cm is None:
            mode = "line"
        elif (tones & set(_DOC_TONES) or tragedy or tier != "stylised") and mode in _LOUD_CAPS:
            mode = "line"              # documentary tones: no pop / comic / shout / cluster / stack captions
        # Robin 2026-10-04 ("a subtitles dávej dolů bro vždycky"): captions ALWAYS sit at the bottom — a genome's
        # lower_third / center / top reads as bottom; in_bar (inside a scope bar, still the bottom) is kept
        pos = "in_bar" if str(cap.get("pos") or "").strip().lower() == "in_bar" else "bottom"
        try:
            import textfx as _tf                           # Frontier/textfx.py (on sys.path wherever autostyle runs)
            keys = _tf.caption_keys(mode, pos, cap.get("size"), frame)
        except Exception:                                   # noqa: BLE001 - registry-only machine: plain keys
            # default line captions (bottom, margin_v 96): a kit mode without its position keys would sit where
            # make_video's defaults put it (pop y 720, typewriter top 96 ...), not at the bottom
            mode = "off" if mode == "off" else "line"
            keys = {"off": True} if mode == "off" else {}
        if not keys.get("off"):
            if mode in ("line", "pill", "comic", "shout"):
                keys["font"] = fonts.get("caption") or "Inter ExtraBold"
            elif mode == "typewriter":
                keys["font"] = fonts.get("mono") or "Courier Prime"
        keys.pop("center_subtitles", None)          # never centred (caption_keys no longer asks for it)
        out["captions"] = keys                      # look.captions: the ONE place caption keys live (textfx reads it)
    return out
