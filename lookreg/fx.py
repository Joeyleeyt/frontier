"""lookreg.fx — footage frames, grades, pushes, treatments, rules, transitions, finishes (owned by the fx workstream).

Every id here is drawn by Frontier/devices.py (ffmpeg 5.1 filters only, cost free); the numbers in `params` are the
ones devices uses. Measured 2026-10-03 (build/fx/LOG.md): every pair of colour GRADES is >= 8.1 mean CIEDE2000 apart
on 12 reference shots after a 4 Mb/s x264 encode (natural = the documentary channel grade); every frame, treatment,
transition half and finish part rendered through make_video._render_footage_segment at exact slot length
(nb_frames == round(dur*30), 1920x1080, SAR 1, yuv420p, tv, bt709). Sheets: build/fx/sheet_*.jpg
(`python3 devices.py demo`). Entries are drafts until the reviewer approves them.
1.1 (10-03 fix round after the review): ten ids RETIRED (see RETIRED below: near-duplicates or cheap-looking, no
premium version fits the per-shot / cut-centred-halves constraints) and the two grain finishes (barely visible after
a YouTube re-encode, +60-100 % final-mux CPU) — grain stays a hand switch in look.fx.finish, never offered here.

adapt(genome, lang) -> the look fragment fx is the only writer of:
    {"fx": {frame, grade, grade_acts, push, treatments, transitions, finish, palette, inks},
     "encode": {...}, "footage_grade": "" (stills / graphics stay ungraded once the footage has its stock),
     "vignette": False (when the finish draws its own vignette)}
{} when the genome carries nothing for the footage (today's look stays).
look.fx.smooth (motion-interpolate juddering 24/25 fps shots to 30, ~+2.9 s CPU per clip-second) is never set here:
it is a hand switch (measured clean, default off).
"""
from .common import entry

VERSION = "1.1-fx"

_TAPE = {"era": ["1975-2005"]}
_ARCHIVE = ["history_old", "history_modern", "war", "espionage", "regime", "biography", "politics"]
_ST = dict(tier="stylised", tragedy_ok=False)
_AV = ["tragedy"]

FRAMES = {
    "full": entry("the shot fills the 16:9 frame (today's look)", params={"safe_area": [0, 0, 1920, 1080]}, status="approved"),
    "scope_239": entry("2.39:1 cinema bars (138 px) top and bottom: drama, weight; also hides burned-in source "
                       "subtitles near the bottom", params={"safe_area": [0, 138, 1920, 942]}, status="approved"),
    "scope_200": entry("2.00:1 univisium bars (60 px), a lighter widescreen for modern stories",
                       params={"safe_area": [0, 60, 1920, 1020]}, status="approved"),
    "pillar_43_on_blurred_self": entry("every real shot as a 4:3 picture centred on a dark blurred copy of itself with a "
                                       "soft edge shadow — the broadcast-archive identity; the 4:3 window follows "
                                       "each shot's faces / detail (the centre when the source has side bars) — "
                                       "archive titles only (it would crop sharp modern 16:9 shots)",
                                       fits=_ARCHIVE + ["sports", "culture"],
                                       requires={"footage_reality": ["archive"]},
                                       params={"safe_area": [240, 0, 1680, 1080]}),
    "inset_keyline": entry("the shot inset to 88 % with a 2 px keyline on a dark ground, like a monitored feed — "
                           "investigation, tech, intelligence", fits=["espionage", "true_crime", "tech", "internet",
                                                                      "crime_org", "mystery", "business"],
                           params={"safe_area": [110, 62, 1810, 1018], "rule": "#8A857C", "ground": "#0D0E10"}, status="approved"),
    "film_gate": entry("a projected film gate: picture at 93 % with rounded corners and darkened gate edges on black",
                       fits=_ARCHIVE + ["nostalgic", "culture", "sports"],
                       requires={"footage_reality": ["archive", "mixed"]},
                       params={"safe_area": [64, 36, 1856, 1044]}, status="approved"),
}
GRADES = {
    "natural": entry("today's channel grade (look.footage_grade), unchanged", params={"min_de2000": 8.1}, status="approved"),
    "clean709": entry("bright, airy, true colour: lifted mids with a highlight shoulder (bright skin keeps its "
                      "texture), clean colour, cool-neutral highlights — modern premium documentary (tech, business, "
                      "science)", fits=["tech", "business", "science", "space", "health",
                                        "internet", "any"], params={"min_de2000": 8.7}, status="approved"),
    "bleach_bypass": entry("bleach bypass: half the colour, hard contrast, silvery steel-green mids — war, crime, grit",
                           fits=["war", "true_crime", "crime_org", "espionage", "regime", "disaster"],
                           params={"min_de2000": 8.1}, status="approved"),
    "kodachrome_warm": entry("Kodachrome warmth: rich saturated reds, golden mids, deep blacks — 1950s-80s Americana",
                             fits=["history_modern", "sports", "culture", "biography", "nostalgic"],
                             avoid=_AV, params={"min_de2000": 9.2}, status="approved"),
    "cold_steel": entry("cold steel: blue shadows and mids, low saturation, hard light — espionage, power, cold war",
                        fits=["espionage", "tech", "finance_scandal", "geopolitics", "regime", "war"],
                        params={"min_de2000": 8.1}, status="approved"),
    "tungsten_night": entry("tungsten night: amber practicals over deep teal-green shadows, low key — cities after "
                            "dark, crime", fits=["true_crime", "crime_org", "internet", "mystery"],
                            params={"min_de2000": 8.7}, status="approved"),
    "teal_steel": entry("teal-and-steel: navy-teal shadows, warm skin and highlights, contrasty — premium cinema "
                        "(business, tech, space)", fits=["business", "tech", "space", "science", "sports"],
                        params={"min_de2000": 8.4}, status="approved"),
    "golden_hour": entry("golden hour: warm low sun, gentle contrast, glowing highlights — nostalgia, sport, nature",
                         fits=["nature", "sports", "nostalgic", "culture", "biography"], avoid=_AV,
                         params={"min_de2000": 9.4}, status="approved"),
    "mono_silver": entry("silver black-and-white with a long tonal range — archive eras only",
                         fits=_ARCHIVE, requires={"footage_reality": ["archive", "mixed"]},
                         params={"min_de2000": 9.0}, status="approved"),
    "archive_sepia": entry("gentle sepia (brown shadows, cream highlights) for pre-1950 archive material",
                           fits=["history_old", "history_modern"], requires={"footage_reality": ["archive"]},
                           params={"min_de2000": 10.1}, status="approved"),
}
PUSHES = {
    "none": entry("no camera move: locked frames, the cut does the work", status="approved"),
    "slow_in": entry("slow smoothstep push-in, 3.5 % over the shot (today's amount, eased)", params={"amount": 0.035}, status="approved"),
    "slow_out": entry("slow smoothstep pull-out, revealing context", params={"amount": 0.035}, status="approved"),
    "drift_lateral": entry("a slow lateral slide on a 6 % enlarged frame (alternating direction), like a slider dolly", status="approved"),
    "handheld_micro": entry("micro handheld breathing on a 3 % enlarged frame (two slow sines, <= 12 px) — vérité feel",
                            fits=["war", "true_crime", "disaster", "crime_org", "regime"], status="approved"),
    "alternate": entry("push in and pull out on alternate shots", status="approved"),
}
# cls rescue = only on shots measured < 720p effective or archive kinds (SPEC 7.5), placed on whole sequences;
# cls punct = motivated single shots, >= 25 s apart (8 s from any other punctuation)
TREATMENTS = {
    "duotone_era": entry("duotone in two era inks (from the palette: dark ink -> paper) — unifies soft archive",
                         fits=_ARCHIVE + ["any"], params={"cls": "rescue"}, status="approved"),
    "halftone": entry("45-degree halftone dot screen in the palette inks, like a press photo",
                      fits=_ARCHIVE + ["crime_org", "culture"], params={"cls": "rescue"}, status="approved"),
    "film_gate_weave": entry("projected film: gate weave, gentle flicker, soft vignette — archive only",
                             fits=_ARCHIVE, params={"cls": "rescue"}, status="approved"),
    "vhs_tape": entry("VHS tape: soft luma, chroma bleed, ringing, head-switch band — ONLY for tape-era footage "
                      "measured <= 600p", avoid=_AV + ["history_old"], requires=_TAPE, **_ST,
                      params={"cls": "rescue", "max_eff": 600}, status="approved"),
    "halation_hot": entry("hot highlights bloom with a red-orange halation fringe (needs bright points)",
                          fits=["nostalgic", "culture", "sports", "crime_org"], avoid=_AV, **_ST,
                          params={"cls": "punct"}, status="approved"),
    "tiltshift_miniature": entry("tilt-shift miniature: blurred top and bottom bands, lifted colour — sharp aerials only",
                                 fits=["geopolitics", "business", "culture", "nature"],
                                 avoid=["tragedy", "war", "disaster"], **_ST, params={"cls": "punct", "min_eff": 720}, status="approved"),
    "speed_ramp": entry("speed ramp inside the shot: 1x then a smooth slide into half speed at the beat (motion-"
                        "interpolated, a 24/25 fps source's repeats dropped first), exact slot length kept",
                        params={"cls": "punct", "sound": "whoosh_out"}),
    "freeze_punch": entry("freeze on the beat with a shutter pop, desaturate and a smoothstep 13 % punch-in (textfx "
                          "may put a callout on it: a number / date label, or a name / place label only when the "
                          "label check passed it on that picture; fx_plan.json tp.at)",
                          params={"cls": "punct", "sound": "shutter"}, status="approved"),
    "punch_detail": entry("a smoothstep 36 % push into the shot's detail at the beat — sharp 1080p shots only",
                          params={"cls": "punct", "min_eff": 900, "sound": "whip"}, status="approved"),
}
RULES = {
    "any": entry("may land on any eligible footage slot (with the max cap)", status="approved"),
    "archive": entry("archive / still shots (shot-log kind, or an Internet Archive film)", status="approved"),
    "low_res": entry("shots measured < 720p effective (devices detail score, or clips.json eff_h)", status="approved"),
    "aerial": entry("aerial shots (shot-log kind)", status="approved"),
    "person_named": entry("a name label sits over the shot (director overlays)", status="approved"),
    "place_named": entry("a place label sits over the shot", status="approved"),
    "number": entry("a number label sits over the shot or the voice says a figure", status="approved"),
    "reveal": entry("a reveal beat: a phrase label, or a sentence after a >= 0.75 s pause", status="approved"),
    "chapter_turn": entry("the first 12 s after a chapter turn", status="approved"),
    "time_jump": entry("the voice jumps >= 3 years from the last year it said, or a date label", status="approved"),
    "hook": entry("inside the hook (pacing.hook_s, default 40 s, or before chapter 1)", status="approved"),
}
TRANSITIONS = {
    "flash_white": entry("cut-centred white flash: 3 frames burn up, 9 frames fall away", params={
        "out_s": 0.10, "in_s": 0.30, "sound": "flash"}, status="approved"),
    "dip_black": entry("cut-centred dip through black (0.37 s out, 0.4 s in) — chapter turns, silence",
                       params={"out_s": 0.37, "in_s": 0.40, "sound": "sub_drop"}, status="approved"),
    "whip_blur": entry("whip: directional blur ramp plus a slide inside the zoom margin across the cut",
                       avoid=_AV, **_ST, params={"out_s": 0.20, "in_s": 0.20, "sound": "whip"}, status="approved"),
    "zoom_through": entry("zoom punch through the cut (to 32 % with blur ramp) and settle in the next shot",
                          avoid=_AV, **_ST, params={"out_s": 0.23, "in_s": 0.23, "sound": "whoosh"}, status="approved"),
    "leak_burst": entry("soft light leak from the left edge across the cut (never loops a real clip)",
                        fits=["nostalgic", "culture", "sports", "biography"], avoid=_AV, **_ST,
                        params={"out_s": 0.47, "in_s": 0.57, "sound": "riser"}, status="approved"),
    "glitch_slice": entry("digital glitch: RGB split and shifted slices for 4 + 3 frames",
                          fits=["tech", "internet", "gaming", "espionage"], avoid=_AV + ["history_old"], **_ST,
                          params={"out_s": 0.14, "in_s": 0.10, "sound": "glitch"}, status="approved"),
    "crt_off": entry("CRT switch-off: the picture collapses to a bright line and a dot; the next opens from a line",
                     avoid=_AV, requires=_TAPE, **_ST, params={"out_s": 0.40, "in_s": 0.30, "sound": "static"}, status="approved"),
}
TRANSITION_AT = {
    "chapter": entry("the real-to-real cut nearest each chapter turn (within 4 s)", status="approved"),
    "time_jump": entry("the cut nearest a time jump (within 2 s)", status="approved"),
    "reveal": entry("the cut nearest a reveal beat (within 1.5 s)", status="approved"),
    "hook_end": entry("the cut nearest the end of the hook (within 5 s)", status="approved"),
    "sparse_any": entry("rarely, on cuts that fall in the pause after a sentence, spread over the film (max cap)", status="approved"),
}
FINISHES = {
    "clean": entry("no finish pass (today, apart from dust / vignette)", status="approved"),
    "halation_soft": entry("soft red-orange halation on every real shot's highlights (in the segments)",
                           params={"halation": 0.3, "max_strength_tragedy": 0.3}, status="approved"),
    "vignette_soft": entry("soft lens vignette (overlay, drawn once)", params={"vignette": "soft"}, status="approved"),
    "vignette_heavy": entry("heavy vignette, low-key drama", avoid=["upbeat", "playful"],
                            params={"vignette": "heavy"}, status="approved"),
    "gate_weave_light": entry("very light gate weave on every real shot (in the segments, never in the final mux)",
                              fits=_ARCHIVE + ["nostalgic"], params={"weave": True}, status="approved"),
}

REGISTRY = {"frames": FRAMES, "grades": GRADES, "pushes": PUSHES, "treatments": TREATMENTS, "rules": RULES,
            "transitions": TRANSITIONS, "transition_at": TRANSITION_AT, "finishes": FINISHES}
# Phase 0's frozen starting ids (SPEC 7.10) minus RETIRED (dropped in the 10-03 fix round, told to the brain and the
# orchestrator in build/fx/LOG.md). A genome that still names a retired id gets the default (adapt drops it).
FROZEN = {
    "frames": ["full", "scope_239", "scope_200", "pillar_43_on_blurred_self", "inset_keyline", "film_gate"],
    "grades": ["clean709", "bleach_bypass", "kodachrome_warm", "cold_steel", "tungsten_night", "teal_steel",
               "golden_hour", "mono_silver", "archive_sepia", "natural"],
    "pushes": ["none", "slow_in", "slow_out", "drift_lateral", "handheld_micro", "alternate"],
    "treatments": ["duotone_era", "halftone", "film_gate_weave", "vhs_tape", "halation_hot",
                   "tiltshift_miniature", "speed_ramp", "freeze_punch", "punch_detail"],
    "rules": ["any", "archive", "low_res", "aerial", "person_named", "place_named", "number", "reveal",
              "chapter_turn", "time_jump", "hook"],
    "transitions": ["flash_white", "dip_black", "whip_blur", "zoom_through", "leak_burst", "glitch_slice", "crt_off"],
    "transition_at": ["chapter", "time_jump", "reveal", "hook_end", "sparse_any"],
    "finishes": ["clean", "halation_soft", "vignette_soft", "vignette_heavy", "gate_weave_light"],
}
RETIRED = {      # id -> why (independent review 10-03); none had a premium version within the device constraints
    "pushes.snap_on_beats": "a 5-frame 7 % punch on every beat shot = repeated nudges (Robin's no-nudge rule); "
                            "punch_detail stays as the rare punch",
    "treatments.bleach": "the bleach_bypass grade on one shot: reads as a colour mismatch",
    "treatments.print_1bit": "2 px ordered dither looks like a retro computer, matches halftone at viewing size and "
                             "does not survive YouTube compression",
    "treatments.anamorphic_streak": "smears bright backgrounds at the frame edge; no point-light detection to aim it",
    "treatments.framed_print": "moving footage in a tilted white print on its own blur: a scrapbook template",
    "treatments.spot_colour": "a colour key on video: skin near the key colour holds in blotches (NK-DE slot 361), "
                              "other picks were invisible; gating on faces is impossible by colour (browns, roofs "
                              "and wood read as skin) — fix round, build/fx/sheet_fix_spot_pillar_real.jpg",
    "treatments.blurfill_inset": "a reposted-clip look that repeats the pillar frame and cinema's framed mode",
    "transitions.film_burn": "a round drawn orb (lens-flare plugin look) that duplicates leak_burst",
    "transitions.shutter_flash": "almost the same as flash_white",
    "transitions.luma_wipe": "not a wipe (a real wipe needs both shots at once; fx draws cut-centred halves): it "
                             "blew both halves out like flash_white",
    "finishes.grain_fine": "barely visible after a YouTube re-encode, +60 % final-mux CPU, +70 % file size; "
                           "look.fx.finish.grain stays a hand switch",
    "finishes.grain_35mm": "looks the same as grain_fine at viewing size, +100 % final-mux CPU, +110 % file size",
}


# ── adapt ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _hex_ok(v) -> bool:
    import re
    return isinstance(v, str) and bool(re.fullmatch(r"#?[0-9a-fA-F]{6}", v.strip()))


def _lum(h: str) -> float:
    h = h.strip().lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _era_ok(era) -> bool:
    """True when the title's era overlaps the tape years 1975-2005 (VHS / CRT only for material that was tape)."""
    import re
    ys = [int(y) for y in re.findall(r"(1[5-9]\d\d|20[0-4]\d)", str(era or ""))]
    return bool(ys) and min(ys) <= 2005 and max(ys) >= 1975


def _allowed(reg: dict, i: str, tragedy: bool, era, reality=None) -> bool:
    """The entry's tragedy / era / footage_reality gates (adapt re-checks what the brain's prefilter should have)."""
    e = reg.get(i)
    if not isinstance(e, dict):
        return False
    if tragedy and (not e.get("tragedy_ok", True) or "tragedy" in (e.get("avoid") or [])):
        return False
    req = e.get("requires") or {}
    if req.get("era") and not _era_ok(era):
        return False
    if req.get("footage_reality") and str(reality or "") not in req["footage_reality"]:
        return False                                   # unknown reality: no archive-only frame / grade
    return True


def _ids(v) -> list:
    if isinstance(v, (list, tuple)):
        return [x for x in v if x]
    return [v] if v else []


def adapt(genome: dict, lang: str = "en") -> dict:
    """genome -> {"fx": {...}, "encode": {...}, "footage_grade": "", "vignette": False}; {} = today's footage."""
    g = genome if isinstance(genome, dict) else {}
    foot = g.get("footage") if isinstance(g.get("footage"), dict) else {}
    ana = g.get("analysis") if isinstance(g.get("analysis"), dict) else {}
    tragedy = bool(ana.get("tragedy"))
    era = ana.get("era")
    reality = ana.get("footage_reality")
    frame = foot.get("frame") or g.get("frame")
    grade = foot.get("grade") or g.get("grade")
    push = foot.get("push") or g.get("push")
    trs = foot.get("treatments") or []
    txs = g.get("transitions") or foot.get("transitions") or []
    fin_raw = g.get("finish") if g.get("finish") is not None else foot.get("finish")
    if not any([frame, grade, push, trs, txs, fin_raw]):
        return {}

    # v22 (Robin 10-04: the creator's extra instructions win over taste): an id the creator's brief asked for by name
    # (genome["brief"]["unlock"], autostyle) passes the era / tragedy / reality gates; the registry must still know it
    bf = g.get("brief") if isinstance(g.get("brief"), dict) else {}
    unlock = {str(x) for x in (bf.get("unlock") or []) if isinstance(x, str)}

    def ok(reg, i):
        return i in reg and (i in unlock or _allowed(reg, i, tragedy, era, reality))
    # every axis is gated again here (tragedy / era / footage_reality): golden_hour and kodachrome avoid tragedy,
    # pillar / film_gate / mono_silver / archive_sepia need archive footage — the brain's prefilter is not trusted
    fx: dict = {"frame": frame if ok(FRAMES, frame) else "full",
                "grade": grade if ok(GRADES, grade) else "natural",
                "push": push if ok(PUSHES, push) else "slow_in"}
    acts = [a for a in (foot.get("grade_acts") or g.get("grade_acts") or []) if ok(GRADES, a)]
    if acts:
        fx["grade_acts"] = acts
    fx["treatments"] = [{"id": t["id"], "rule": t.get("rule") if t.get("rule") in RULES else "any",
                         "max": max(0, min(40, int(t.get("max") if t.get("max") is not None else 6))),
                         **({"min": int(t["min"])} if t.get("min") is not None else {}),
                         **({"min_gap_s": float(t["min_gap_s"])} if t.get("min_gap_s") is not None else {})}
                        for t in trs if isinstance(t, dict) and ok(TREATMENTS, t.get("id"))]
    fx["transitions"] = [{"id": t["id"], "at": t.get("at") if t.get("at") in TRANSITION_AT else "sparse_any",
                          "max": max(0, min(20, int(t.get("max") if t.get("max") is not None else 4))),
                          **({"min_gap_s": float(t["min_gap_s"])} if t.get("min_gap_s") is not None else {})}
                         for t in txs if isinstance(t, dict) and ok(TRANSITIONS, t.get("id"))][:4]
    # finish: a list of FINISHES ids or a dict; tragedy caps halation at 0.3 (lookreg.common GLOW halation note).
    # Grain is never written here (retired 10-03; look.fx.finish.grain is a hand switch)
    fin: dict = {}
    if isinstance(fin_raw, dict):
        fin = {k: fin_raw[k] for k in ("halation", "vignette", "weave") if k in fin_raw}
    else:
        for i in _ids(fin_raw):
            if ok(FINISHES, i):
                fin.update({k: v for k, v in FINISHES[i]["params"].items() if k != "max_strength_tragedy"})
    if tragedy and float(fin.get("halation") or 0) > 0.3:
        fin["halation"] = 0.3
    if fin:
        fx["finish"] = fin
    pal = g.get("palette") if isinstance(g.get("palette"), dict) else {}
    pal = {k: v for k, v in pal.items() if _hex_ok(v)}
    if pal:
        fx["palette"] = {k: pal[k] for k in ("bg", "ink", "accent", "accent2") if k in pal}
        a, b = pal.get("bg"), pal.get("ink")
        if a and b and abs(_lum(a) - _lum(b)) >= 0.45:              # duotone / print inks from the world's palette
            fx["inks"] = {"dark": a if _lum(a) < _lum(b) else b, "light": b if _lum(a) < _lum(b) else a}
    out = {"fx": fx}
    # encode: crf 18 tune film keeps the grade's gradients and the halation clean (v1 shipped at 3.57 Mb/s); measured
    # +8 % final-mux CPU, +10 % size (build/fx LOG step 8). No grain is ever set here, so never tune grain.
    out["encode"] = {"preset": "medium", "tune": "film", "crf": 18}
    if fx["grade"] != "natural" or any(a != "natural" for a in acts):
        out["footage_grade"] = ""          # the stock lives on the real shots; stills / graphics are not re-tinted
    if fin.get("vignette") in ("soft", "heavy"):
        out["vignette"] = False            # the finish draws its own vignette (never two)
    return out
