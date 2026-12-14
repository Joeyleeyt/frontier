"""lookreg.objects — real objects, photo spotlights, text cuts and headline skins (owned by the objects workstream).

Every id here is drawn by Frontier/photofx.py (+ assets/photofx/v2.js) or headlines.py (+ assets/headlines/v2.js);
the numbers in `params` are the ones those modules use. A style without the keys renders exactly as today (page.js
files untouched, golden harness identical). Sheets: build/objects/sheet_*.jpg (`python3 photofx.py demo FIXTURES`,
`python3 headlines.py demo FIXTURES`). Entries are drafts until the reviewer approves them; adapt() itself honours the
status gate (lookreg.prefilter), so a draft id — named by the genome or derived here (spot_cam) — never ships.
RETIRED ids (no longer drawn) map to a twin.

adapt(genome, lang) -> the two look fragments this workstream is the only writer of:
    {"photofx": {spot_ground, spot_cam, entrance, label, label_kicker, glow {family, strength, color},
                 textcut_style {id, font, weight, accent, ink, place, fx, glow}, palette {...}, fonts {...},
                 (+ draw_objects False when the title is real footage only)},
     "headlines": {skin, press, marker, section (+ smooth, real_only)}}
{} for an empty genome (today's look stays). Object glow is the title's ONE glow family (lookreg.common).
"""
from .common import entry, GLOW_FAMILIES   # noqa: F401 - GLOW_FAMILIES re-exported for the brain

VERSION = "1.1-objects"

_ST = dict(tier="stylised", tragedy_ok=False)
_PAPER = ["paper_desk", "newsprint", "cork_board", "light_table"]          # creative GROUNDS ids of paper worlds
_DARK = ["void_black", "navy_falloff", "glass_dark", "charcoal_light"]
_ARCHIVE = ["history_modern", "history_old", "politics", "true_crime", "crime_org", "espionage", "war", "regime",
            "biography"]
_C = "chromium"

SPOT_GROUNDS = {
    "fade": entry("today's spotlight: round the named person the photo dims, greys and softens", cost=_C, status="approved",
                  params={"dim": "desat .45 x.66", "soft": "desat .6 x.52 blur 7.5", "vignette": 0.85}),
    "colour_pop": entry("the named person keeps full colour while the rest of the photo turns to silver black and "
                        "white — one face singled out of a crowd (on a b/w archive photo it reads like fade)",
                        cost=_C, status="approved", params={"vignette": 0.75, "subject_saturation": "+20 %"}),
    "duotone": entry("the surroundings print in the title's two inks (a deep shade of the accent up to a pale tint); "
                     "the person stays in natural colour", cost=_C, status="approved",
                     params={"duo_dark": "accent x .18", "duo_light": "accent -> #F2ECE0 78 %", "vignette": 0.6}),
    "blur_deep": entry("a long lens: the world simply falls out of focus round the sharp subject, colours kept — "
                       "the quietest ground", cost=_C, status="approved", params={"blur": "5 / 14 px at 1920", "vignette": 0.8}),
    "halftone": entry("the surroundings become a newspaper halftone (45-degree dot screen) while the subject stays a "
                      "photograph — archive, press, politics", fits=_ARCHIVE, cost=_C, status="approved",
                      params={"period": "canvas width / 250", "vignette": 0.5}),
    "paper": entry("the photo pales into a print on the world's paper; the cut-out subject stays whole, throwing a "
                   "soft shadow onto the sheet", requires={"world": _PAPER}, cost=_C,
                   params={"ink": "62 % -> 24 % of the tone", "vignette": 0.38}),
}
SPOT_CAMS = {
    "push": entry("today's: a slow creep, then an eased push onto the subject", cost=_C, status="approved"),
    "pull": entry("a reveal: it opens tight on the person and pulls back to the photograph round them while it dims "
                  "(only the named person is cut out; it never travels past where the cut-out is clean, else push)",
                  cost=_C, params={"ease": "smoothstep over the scene", "end": "the clean window (photofx geo.win)"}),
    "pan": entry("a slow lateral travel across a wide photo onto the subject (group photos, places); starts inside the "
                 "clean window, else push", cost=_C,
                 params={"zoom": "1.15 -> the photo's zoom cap (<= 1.45)", "ease": "smoothstep"}),
    "snap": entry("two quick steps in — half way on the word, the rest a beat later (true crime, tension)",
                  tragedy_ok=False, avoid=["tragedy"], cost=_C, status="approved", params={"steps": "hit-0.06 s, hit+1.05 s, 0.16 s each"}),
}
ENTRANCES = {
    "rise": entry("today's solo: rises from below the frame on a soft spring and settles", cost=_C, status="approved",
                  params={"lead": 0.5}),
    "drop": entry("drops in from above, one small hop and a wobble as it lands", cost=_C, status="approved", params={"lead": 0.8}),
    "pop": entry("scales up with an overshoot (objects only, never type)", cost=_C, status="approved", params={"lead": 0.3}, **_ST),
    "left": entry("slides in from the left on a spring", cost=_C, status="approved", params={"lead": 0.5}),
    "right": entry("slides in from the right on a spring", cost=_C, status="approved", params={"lead": 0.5}),
    "turntable": entry("a museum piece on a turntable: it rises a little while turning (at most 34 degrees, the "
                       "cut-out is flat) to face the camera, a sheen of light sliding across it", cost=_C, status="approved",
                       params={"lead": 1.4, "max_deg": 34}),
    # slam_shake was retired in the 10-03 fix round (a frame jolt is the nudge Robin rejects; no world named it)
    "float": entry("weightless: it drifts in slowly, tilted, and keeps drifting, its shadow far and faint — "
                   "space, science, the deep past", cost=_C, status="approved", params={"lead": 1.15},
                   fits=["space", "science", "nature", "tech", "mystery"]),
    "plinth_rise": entry("rises like a lift on a matte charcoal museum plinth into a spot from above; the plinth falls "
                         "off into the dark room below", cost=_C,
                         params={"lead": 1.2}),
}
OBJECT_LABELS = {
    "none": entry("no label on the object (today)", cost=_C, status="approved"),
    "exhibit_card": entry("a small museum label card beside the object: 'EXHIBIT 04', its name in the serif, one fact "
                          "(a year, a maker, a figure)", cost=_C, status="approved"),
    "leader_callout": entry("a spec-sheet callout: a dot on the object, a thin line out to its name in condensed "
                            "caps, one fact under the line", cost=_C, status="approved",
                            fits=["tech", "business", "science", "space", "war", "sports"]),
    "stencil_tag": entry("a kraft shipping tag on a string, the name stencilled on it, swinging to rest — "
                         "evidence, cargo, military", cost=_C,
                         fits=["war", "crime_org", "espionage", "true_crime", "regime", "history_modern"]),
}
TEXTCUTS = {
    "default": entry("today's text cut (punch lines over real photos, chroma snap, white flash) — in the title's "
                     "own head face and accent", cost=_C, status="approved"),
    "serif_quiet": entry("quiet serif lines that fade up over darker photos, slower cuts, a thin accent rule — read, "
                         "not punched", cost=_C, status="approved", params={"step": "0.85-1.3 s"}),
    "glow_line": entry("thin condensed lines lit in the title's glow family, a tube flicker on each cut", cost=_C,
                       requires={"world": _DARK}, status="approved", **_ST),
    "stamp_word": entry("the photos turn to matte archive prints and each line is pressed onto them in oxblood ink, a "
                        "double-ruled rubber stamp (stencil face) — case files, dossiers",
                        cost=_C, fits=["espionage", "regime", "true_crime", "war", "crime_org", "politics"],
                        tragedy_ok=False, avoid=["tragedy"]),
}
HEADLINE_SKINS = {
    "default": entry("today's: browser window / printed page / scan in turn, yellow highlighter", cost=_C, status="approved"),
    "newsprint_dark": entry("the page itself turns to soft grey newsprint — paper fibre, lifted ink, darker toward its "
                            "edges — on near-black, a pale ochre marker, a mono credit; a printed page or a scan",
                            cost=_C, params={"variants": ["scan", "paper"]}),
    "desk_lamp": entry("the printed page on a walnut desk; a lamp lights the headline and the rest of the page falls "
                       "into a warm dark, in the close-up too; an amber highlighter, a serif credit", cost=_C,
                       params={"variants": ["paper"]},
                       fits=["history_modern", "history_old", "biography", "culture", "mystery"]),
    "clean_web": entry("a clean modern web page floating on a light grey stage, the headline underlined in the "
                       "accent, no grain, no glitch", cost=_C, status="approved", params={"variants": ["window", "scan"]},
                       fits=["tech", "business", "internet", "science", "finance_scandal", "sports", "politics"]),
    "microfilm": entry("a microfilm reader: the page in negative, cool and grainy, a scan line and a lit frame round "
                       "the headline — archives, investigations", cost=_C, status="approved", params={"variants": ["scan"]},
                       fits=["history_modern", "espionage", "true_crime", "regime", "politics", "crime_org"]),
    "red_pen": entry("the headline circled by hand in red pen on the printed page or the scan (old newspapers keep "
                     "today's press look)", cost=_C,
                     params={"variants": ["paper", "scan"]}),
}

REGISTRY = {"spot_grounds": SPOT_GROUNDS, "spot_cams": SPOT_CAMS, "entrances": ENTRANCES,
            "object_labels": OBJECT_LABELS, "textcuts": TEXTCUTS, "headline_skins": HEADLINE_SKINS,
            "glows": GLOW_FAMILIES}
# Phase 0's frozen ids minus RETIRED (fix round 10-03, told to the brain / orchestrator in build/objects/LOG.md)
RETIRED = {"entrances": {"slam_shake": "drop"}}
FROZEN = {
    "spot_grounds": ["fade", "colour_pop", "duotone", "blur_deep", "halftone", "paper"],
    "entrances": ["rise", "drop", "pop", "left", "right", "turntable", "float", "plinth_rise"],
    "object_labels": ["none", "exhibit_card", "leader_callout", "stencil_tag"],
    "textcuts": ["default", "serif_quiet", "glow_line", "stamp_word"],
    "headline_skins": ["default", "newsprint_dark", "desk_lamp", "clean_web", "microfilm", "red_pen"],
}

# ── adapt ─────────────────────────────────────────────────────────────────────────────────────────────────────────
_WORLD_GROUND = {"case_file": "paper_desk", "cold_war_paper": "paper_desk", "newsroom_1980s": "newsprint",
                 "sun_bleached_atlas": "paper_desk", "courtroom_sketch": "light_table", "editorial_white": "light_table",
                 "glass_tower": "glass_dark", "signal_intercept": "glass_dark", "dark_globe": "navy_falloff",
                 "deep_field": "navy_falloff", "ops_room": "charcoal_light", "museum_exhibit": "charcoal_light",
                 "neon_city": "void_black", "arcade_hud": "void_black", "trading_floor": "void_black",
                 "blueprint_lab": "blueprint", "frontline_dispatch": "concrete", "hour_by_hour": "concrete",
                 "state_archive": "concrete", "broadcast_archive": "footage_sharp"}
# the spotlight's camera when the genome does not name one: from the title's motion grammar, then from its world
_CAM_BY_MOTION = {"parallax_push": "pull", "snap_punch": "snap", "slow_orbit": "pan"}
_CAM_BY_WORLD = {"museum_exhibit": "pull", "deep_field": "pull", "editorial_white": "pull", "courtroom_sketch": "pull",
                 "sun_bleached_atlas": "pan", "dark_globe": "pan", "newsroom_1980s": "pan", "frontline_dispatch": "pan",
                 "case_file": "snap", "signal_intercept": "snap", "trading_floor": "snap", "arcade_hud": "snap"}
_PLACE = {"lower_left": "lower", "centre_small": "center", "top_centre": "center", "full_bleed": "center",
          "right_panel": "right", "dateline_credit": "left", "vertical_side": "left", "letterbox_bar": "lower",
          "hud_corners": "left"}
_KICKER = {"exhibit_card": {"en": "EXHIBIT", "cs": "EXPONÁT", "pl": "EKSPONAT", "de": "EXPONAT"},
           "stencil_tag": {"en": "ITEM", "cs": "PŘEDMĚT", "pl": "PRZEDMIOT", "de": "OBJEKT"}}
_SECTIONS = (("sports", "Sports"), ("business", "Business"), ("finance_scandal", "Business"), ("tech", "Business"),
             ("science", "Science"), ("space", "Science"), ("health", "Science"), ("nature", "Science"),
             ("war", "World"), ("geopolitics", "World"), ("regime", "World"), ("espionage", "World"),
             ("politics", "Nation"), ("true_crime", "Metro"), ("crime_org", "Metro"), ("disaster", "News"),
             ("culture", "Arts"))


def _hex(v, default=""):
    v = str(v or "").strip()
    if len(v) == 7 and v[0] == "#":
        try:
            int(v[1:], 16)
            return v.upper()
        except ValueError:
            pass
    return default


def _rgb(h):
    h = _hex(h, "#808080")
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _mix(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(ra, rb))


def _lum(h):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(h)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _ok(e, ctx) -> bool:
    """lookreg.allowed() for one entry (the package's own check; a minimal one when it cannot be imported)."""
    try:
        from . import allowed
        return bool(allowed(e, ctx))
    except Exception:                                   # noqa: BLE001
        if not isinstance(e, dict):
            return False
        if ctx.get("tragedy") and not e.get("tragedy_ok", True):
            return False
        return not (e.get("tier") == "stylised" and ctx.get("tier") != "stylised")


def _menu(axis: str, ctx: dict) -> dict:
    """The ids of one axis this title may get: allowed() AND the SPEC 7.6 status gate (lookreg.prefilter — approved
    entries; documentary-tier drafts only when nothing approved passes; every allowed draft under AUTOSTYLE_DRAFTS=1
    for review renders). A minimal local gate when the package cannot be imported."""
    try:
        from . import prefilter
        got, _note = prefilter("objects", axis, ctx)
        return got if isinstance(got, dict) else {}
    except Exception:                                   # noqa: BLE001
        reg = REGISTRY.get(axis) or {}
        ok = {k: e for k, e in reg.items() if _ok(e, ctx)}
        appr = {k: e for k, e in ok.items() if e.get("status") == "approved"}
        return appr or {k: e for k, e in ok.items() if e.get("tier", "documentary") == "documentary"}


def _pick(axis: str, want, ctx: dict, fallback: str) -> str:
    """`want` when it passes the title's checks and the status gate (a draft or rejected id never ships), else the
    fallback (today's id, always approved)."""
    if isinstance(want, str):
        want = (RETIRED.get(axis) or {}).get(want, want)          # a retired id is drawn as its twin
    return want if isinstance(want, str) and want in _menu(axis, ctx) else fallback


def _world(g: dict) -> tuple:
    w = str(g.get("world") or "")
    cre = g.get("creative") if isinstance(g.get("creative"), dict) else {}
    ground = str(cre.get("ground") or g.get("ground") or _WORLD_GROUND.get(w, ""))
    return w, ground


def _glow(g: dict, tragedy: bool, ground: str, tier: str) -> dict:
    """The title's ONE glow family for objects and spotlit subjects (SPEC 7.6): paper worlds and tragedies get none
    or halation <= 0.3; neon and bloom only on dark grounds; the documentary tier keeps a quieter light."""
    gl = g.get("glow")
    fam, st = (str(gl.get("family") or "none"), gl.get("strength", 0.6)) if isinstance(gl, dict) else (str(gl or "none"), 0.6)
    try:
        st = max(0.0, min(1.0, float(st)))
    except (TypeError, ValueError):
        st = 0.6
    fam = fam if fam in GLOW_FAMILIES else "none"
    if tragedy or ground in _PAPER:
        fam = fam if fam == "halation" else ("halation" if fam in ("bloom", "halo") else "none")
        st = min(st, 0.3)
    if fam in ("bloom", "neon") and ground and ground not in _DARK and not ground.startswith("footage"):
        fam = "soft"
    if (GLOW_FAMILIES.get(fam) or {}).get("tier") == "stylised" and tier != "stylised":
        fam = {"bloom": "halo", "neon": "rim"}.get(fam, "soft")
    pal = g.get("palette") if isinstance(g.get("palette"), dict) else {}
    col = _hex(pal.get("glow")) or (_mix(_hex(pal.get("accent"), "#C9A15B"), "#FFFFFF", 0.35))
    return {"family": fam, "strength": round(st, 2), "color": col}


def _fonts(g: dict, lang: str) -> dict:
    """{head, display, serif, cond, mono, stamp, light, body} — the title's pairing, language-checked."""
    try:
        from . import pairings as _p
        return _p.fonts_of(_p.pick(g, lang), lang)
    except Exception:                                   # noqa: BLE001
        return {"head": "Inter Display Black", "display": "Inter Display Black", "serif": "EB Garamond",
                "cond": "Oswald", "mono": "Courier Prime", "stamp": "Saira Stencil One", "light": "Roboto Condensed",
                "body": "Inter SemiBold"}


def _weight(family: str, want: int) -> int:
    """The weight to ask a family for: its static file's own (the nearest), or `want` from a variable file."""
    try:
        from . import fonts as _f
        rows = [r for r in (_f.load().get("by_family") or {}).get(family) or [] if not r.get("italic")]
    except Exception:                                   # noqa: BLE001
        rows = []
    static = [int(r.get("weight") or 400) for r in rows if not r.get("variable")]
    if static:
        return min(static, key=lambda w: abs(w - want))
    return want


def _palette(g: dict, ground: str) -> dict:
    pal = g.get("palette") if isinstance(g.get("palette"), dict) else {}
    acc = _hex(pal.get("accent"), "#C9A15B")
    bg, ink = _hex(pal.get("bg")), _hex(pal.get("ink"))
    paper = bg if bg and _lum(bg) > 0.55 else "#E6DECB"
    # (the glow colour travels in look.photofx.glow.color — the palette carries no unread glow key)
    return {"accent": acc, "duo_dark": _mix(acc, "#05070A", 0.82), "duo_light": _mix(acc, "#F2ECE0", 0.78),
            "paper": paper, "ink_print": ink if ink and _lum(ink) < 0.05 else "#1A1712"}


def adapt(genome: dict, lang: str = "en") -> dict:
    """genome -> {"photofx": {...}, "headlines": {...}} look fragment (objects workstream). {} = today."""
    g = genome or {}
    if not g:
        return {}
    an = g.get("analysis") if isinstance(g.get("analysis"), dict) else {}
    tones = {str(t) for t in an.get("tone") or []}
    tags = {str(t) for t in an.get("genre") or []} | tones
    tragedy = bool(an.get("tragedy")) or "tragedy" in tones
    tier = "stylised" if str(g.get("tier") or "") == "stylised" and not tragedy else "documentary"
    lg = str(lang or an.get("language") or "en")[:2].lower()
    lg = lg if lg in ("cs", "pl", "de") else "en"
    world, ground = _world(g)
    foot = g.get("footage") if isinstance(g.get("footage"), dict) else {}
    ctx = {"tags": tags, "tragedy": tragedy, "tier": tier, "lang": lg, "era": an.get("era"), "world": world,
           "ground": ground, "reality": an.get("footage_reality"), "frame": foot.get("frame")}
    obj = g.get("objects") if isinstance(g.get("objects"), dict) else {}
    hl = g.get("headlines") if isinstance(g.get("headlines"), dict) else {}
    fonts = _fonts(g, lg)
    pal = _palette(g, ground)
    glow = _glow(g, tragedy, ground, tier)

    cam = obj.get("spot_cam") or _CAM_BY_MOTION.get(str(g.get("motion") or "")) or _CAM_BY_WORLD.get(world) or "push"
    label = _pick("object_labels", obj.get("label"), ctx, "none")
    pf = {"spot_ground": _pick("spot_grounds", obj.get("spot_ground"), ctx, "fade"),
          "spot_cam": _pick("spot_cams", cam, ctx, "push"),
          "entrance": _pick("entrances", obj.get("entrance"), ctx, "rise"),
          "label": label, "glow": glow, "palette": pal,
          "fonts": {"serif": fonts.get("serif"), "cond": fonts.get("cond"), "mono": fonts.get("mono"),
                    "stamp": fonts.get("stamp"), "body": fonts.get("body")}}
    if label in _KICKER:
        pf["label_kicker"] = _KICKER[label].get(lg, _KICKER[label]["en"])

    # the text cut in the title's own type
    tid = _pick("textcuts", obj.get("textcut"), ctx, "default")
    t = g.get("text") if isinstance(g.get("text"), dict) else {}
    face = {"default": fonts.get("display") or fonts.get("head"), "serif_quiet": fonts.get("serif"),
            "glow_line": fonts.get("light") or fonts.get("cond"), "stamp_word": fonts.get("stamp")}[tid]
    want_w = {"default": 800, "serif_quiet": 500, "glow_line": 300, "stamp_word": 400}[tid]
    tc = {"id": tid, "font": face, "weight": _weight(face, want_w), "accent": pal["accent"],
          "place": _PLACE.get(str(t.get("placement") or ""), "left" if tid == "default" else None)}
    if tc["place"] is None:
        tc.pop("place")
    if tid == "default" and tragedy:
        tc["fx"] = "none"                       # no chroma snap on a tragedy: the lines simply appear
    if tid == "glow_line":
        tc["glow"] = glow if glow["family"] != "none" else dict(glow, family="rim")
    if tid == "stamp_word":
        tc["accent"] = tc["ink"] = "#9B2C24"    # stamp ink is oxblood whatever the title's accent (a gold stamp is no stamp)
    pf["textcut_style"] = tc
    if float(foot.get("real_share") or 0.0) >= 1.0:
        pf["draw_objects"] = False              # real footage only: an object no photo cuts out is dropped, never drawn

    skin = _pick("headline_skins", hl.get("skin"), ctx, "default")
    h = {"skin": skin, "press": bool(hl.get("press"))}
    mk = _hex(hl.get("marker")) or _hex((g.get("palette") or {}).get("accent2"))
    if skin == "default" and mk and _lum(mk) > 0.3:
        h["marker"] = mk                        # today's highlighter in the title's light accent (the brain's rule)
    elif skin == "clean_web":
        # the accent underline must read on a white page
        acc = pal["accent"]
        h["marker"] = acc if _lum(acc) < 0.35 else _mix(acc, "#000000", 0.45)
        h["smooth"] = True
    sec = next((name for tag, name in _SECTIONS if tag in tags), "")
    if sec:
        h["section"] = sec
    if float(foot.get("real_share") or 0.0) >= 1.0:
        h["real_only"] = True                   # no typeset or drawn newspaper on a real-footage-only title
    return {"photofx": pf, "headlines": h}
