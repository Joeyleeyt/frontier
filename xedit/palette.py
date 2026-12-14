#!/usr/bin/env python3
"""xedit/palette.py — the EDIT PALETTE of a title (autostyle v4 "insane"): which XCOMP family (or a mix of two) and
which 6-12 skills a film's compositions may use, a grade script per act, fonts, a texture stack and the camera language.

    choose(title, analysis=None, brief="", channel="documentary", remember=False) -> palette (a dict, see below)
    merge(look, palette, cfg=None)  -> the look with look.v6.xedit = {share, family, palette...} (opt-in switch)
    for_look(look, title, job=None) -> the palette a job's look carries, or one chosen on the fly
    python3 -m xedit.palette "The Defector Who Flew a MiG to Japan" [--brief "..."]   (prints the palette)

It reads the existing autostyle genome when there is one (analysis: genre, tone, era, tragedy — no extra Claude call),
else a keyword reading of the title + script. The creator's brief (lookreg/brief.py's "Extra instructions") can force
a family ("like GAMBIT", "ink style", "photo diorama"). Anti-sameness: the last palettes per channel live in
~/.frontier/autostyle_history.json under "xedit" — two titles in a row never get the same family + signature skill.

FAMILIES also holds the DIRECTOR CONTRACT of every skill the director may use (assets, on-screen text, allowed params):
director.py validates Claude's nodes against it, assets.py resolves the asset kinds it names.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
VERSION = "xedit-palette-1"
JS = HERE / "js"

# asset kinds (assets.py resolves them): person = real photo cut-out with a face box (never AI); face = the same, head
# only; photo = a real photograph used whole (card / window); place = a backplate (real photo, the job's footage frame,
# or an AI plate in the look's palette — never a named person in it); prop = an object cut-out (real, or AI on white);
# doc = a REAL document scan (Commons / NARA) — never generated.
ASSET_KINDS = ("person", "face", "photo", "place", "prop", "doc")

# ── skill contracts per family ──────────────────────────────────────────────────────────────────────────────────────
# role: world (builds the base world — every composition opens with one) | overlay (needs a world under it) |
#       transition (needs a world before it; may bring the next one) | global (t 0, added by code)
# cat: transition | text | person | document | number | place | action | atmosphere | camera | grade
# assets: {param: kind} (a list param: "[kind]"; nested: "next.plate"); text: params whose words must be spoken
# allow: params the director may set (others keep the skill's defaults; the code sets t/dur)
# dur: (min, max) seconds; words: max words per text line
C = lambda **k: k        # noqa: E731 - a readable dict literal

COBRA = {
    "diorama_scene": C(role="world", cat="place", assets={"plate": "place", "subject": "person?"},
                       allow=["plate", "subject", "grade", "subject_x", "push", "drift", "particles", "occluder"],
                       dur=(2.0, 8.0), note="the default shot: a backplate with the person cut out in front, slow push "
                       "+ drift with parallax; occluder null indoors/in cities ('tree' only outdoors in nature)"),
    "glow_card_slide": C(role="overlay", cat="place", assets={"photo": "photo"}, allow=["photo"], dur=(1.6, 2.4),
                         note="a real photo card with a golden glow slides in tilted: a place/institution/machine enters"),
    "rise_in_subject": C(role="overlay", cat="person", assets={"subject": "person"}, allow=["subject", "x"],
                         dur=(0.6, 0.9), note="a new photo of the person / a new person rises in front"),
    "swap_wipe": C(role="transition", cat="transition", assets={"subject_b": "person", "plate_b": "place"},
                   allow=["subject_b", "plate_b", "grade_b"], dur=(0.3, 0.6), needs_subject=True,
                   note="a status change of the SAME person: an edge rises, below it the same person in the new state "
                        "+ a new backplate (soldier -> defector, prisoner -> rich)"),
    "bg_swap_wipe": C(role="transition", cat="transition", assets={"plate_b": "place"}, allow=["plate_b"],
                      dur=(0.5, 0.8), note="the same people, another place: only the backplate wipes"),
    "occluder_pan": C(role="transition", cat="transition", assets={"next.plate": "place", "next.subject": "person?"},
                      allow=["next"], dur=(0.7, 0.9), note="the camera trucks past a dark foreground trunk/pillar and "
                      "the next place is revealed behind it (next = {plate, subject?, grade})"),
    "dip_black": C(role="transition", cat="transition", assets={}, allow=[], dur=(0.8, 1.2),
                   note="a dip to black before a change of register"),
    "tilt_to_flatlay": C(role="transition", cat="transition", assets={"next.props": "[prop]", "next.ground": "place?"},
                         allow=["next"], dur=(0.5, 0.6), note="tilt down onto a top-down tabletop of the era's "
                         "objects (next = {props: [4-8 prop ids], ground?})"),
    "glow_serif_title": C(role="overlay", cat="text", assets={}, text=["text"], allow=["text"], dur=(1.6, 2.4),
                          words=4, note="2-4 words in a glowing serif, word by word with a light streak: a time jump "
                          "or the headline fact ('Three Days Later', 'Political Asylum')"),
    "type_date": C(role="overlay", cat="text", assets={}, text=["text"], allow=["text"], dur=(0.8, 1.2), words=4,
                   note="a date typed in cream serif, bottom left"),
    "stack_name_cascade": C(role="overlay", cat="text", assets={}, text=["lines"], allow=["lines"], dur=(0.9, 1.3),
                            words=1, note="a full name stacked on 2-3 lines (one word a line) beside the person"),
    "doc_strips_float": C(role="overlay", cat="document", assets={}, text=["lines"], allow=["lines"], dur=(1.6, 2.4),
                          words=7, note="paper strips with 3-8 typed lines (charges, findings, headlines) float in "
                          "at different depths around the dimmed subject"),
    "floating_doc_card": C(role="overlay", cat="document", assets={"doc": "doc"}, allow=["doc"], dur=(2.5, 4.0),
                           note="ONE real document scan floats in front of the world (real scans only)"),
    "face_scan_dots": C(role="overlay", cat="person", assets={}, allow=[], dur=(0.4, 0.6), needs_subject=True,
                        note="tracking dots pop on the face: the person is identified / investigated"),
    "bars_close": C(role="overlay", cat="action", assets={}, allow=[], dur=(0.9, 1.2),
                    note="iron cell bars slide in over the person: arrest, prison, sentence"),
    "mood_dim": C(role="overlay", cat="grade", assets={}, allow=[], dur=(1.5, 3.0),
                  note="the backplate darkens and loses colour: trouble is coming"),
    "pair_close_pullback": C(role="overlay", cat="person", assets={"left": "person", "right": "person"},
                             allow=["left", "right"], dur=(0.8, 1.0), note="two people enter as huge close-ups from "
                             "the edges, then the camera pulls back to them standing together"),
    "bokeh_discs": C(role="overlay", cat="atmosphere", assets={}, allow=["color"], dur=(1.0, 8.0),
                     note="soft gold light discs at the edges: memory, glamour"),
    "camera_drift": C(role="overlay", cat="camera", assets={}, allow=["push", "drift"], dur=(1.0, 6.0),
                      note="keeps a long hold alive: slow push / lateral drift"),
}

GAMBIT = {
    "gb_title_card": C(role="world", cat="text", assets={"object": "prop"}, text=["title"], allow=["object", "title"],
                       dur=(2.4, 4.0), words=3, note="blue stage, one grayscale object rises on a pedestal, red title"),
    "gb_date_card": C(role="world", cat="number", assets={}, text=["month", "day"], allow=["month", "day"],
                      dur=(2.4, 4.0), words=3, note="tear-off calendar page: MONTH YEAR typed, the day focuses in"),
    "gb_person_intro": C(role="world", cat="person", assets={"subject": "person", "prop": "prop?"},
                         text=["name", "role"], allow=["subject", "name", "role", "prop"], dur=(2.4, 4.0), words=4,
                         note="the person rises in a torn Klein window, name tag typed bottom left"),
    "gb_two_worlds": C(role="world", cat="person", assets={"left": "person", "right": "person"},
                       text=["left_tag", "right_tag"], allow=["left", "right", "left_tag", "right_tag"],
                       dur=(2.4, 4.0), words=3, note="split stage: two sides / two places, each person rises on his side"),
    "gb_versus_ring": C(role="world", cat="person", assets={"a.face": "face", "b.face": "face"}, text=["title"],
                        allow=["a", "b", "title"], dur=(2.4, 4.0), words=3, note="two head-tokens face off in a ring"),
    "gb_timeline_chips": C(role="world", cat="number", assets={"items.photo": "photo"}, text=["items.date"],
                           allow=["items"], dur=(2.4, 4.0), words=3, note="3 dated chips with photos, camera slides along"),
    "gb_escalation_meter": C(role="world", cat="number", assets={"subject": "person"}, text=["levels.0"],
                             allow=["subject", "levels"], dur=(2.4, 4.0), words=3,
                             note="a strip grows behind the person like a thermometer, labels pop at each level"),
    "redaction_memo": C(role="world", cat="document", assets={}, text=["lines"], allow=["lines"], dur=(2.8, 4.0),
                        words=5, note="a plain typed sheet (typeset facts, no letterhead/seal) with redaction bars"),
    "letter_pop_rise": C(role="overlay", cat="text", assets={}, text=["text"], allow=["text"], dur=(1.0, 1.6), words=3,
                         note="crimson condensed title pops letter by letter (1-3 words)"),
    "typewriter_smear_reveal": C(role="overlay", cat="text", assets={}, text=["text"], allow=["text"],
                                 dur=(1.2, 2.4), words=6, note="a CAPS location/date tag types on a dark label box"),
    "digit_focus_in": C(role="overlay", cat="number", assets={}, text=["text"], allow=["text"], dur=(1.6, 2.4),
                        words=1, note="a year / number in huge black numerals focuses in digit by digit"),
    "blur_out_cut": C(role="transition", cat="transition", assets={}, allow=[], dur=(0.13, 0.2),
                      note="the poster goes soft, hard cut to the next poster (put it right before the next world)"),
    "smear_exit_cut": C(role="transition", cat="transition", assets={}, allow=[], dur=(0.2, 0.3),
                        note="the poster streaks sideways into the cut"),
    "tear_away": C(role="transition", cat="transition", assets={}, allow=[], dur=(0.25, 0.35),
                   note="the poster rips in two, halves slide off revealing the next one"),
}

EMBER = {
    "ember_scene": C(role="world", cat="place", assets={"plate": "place", "people.src": "person"},
                     allow=["plate", "people", "dust"], dur=(2.5, 6.0),
                     note="a painted candle-lit set in depth; people = [{src, x, h}] real cut-outs toned amber"),
    "ember_person_intro": C(role="world", cat="person", assets={"plate": "place", "person": "person"},
                            text=["kicker", "name"], allow=["plate", "person", "kicker", "name"], dur=(2.8, 4.0),
                            words=4, note="a real portrait cut-out in a backlit painted doorway, kicker + name"),
    "portrait_ink_title_card": C(role="world", cat="person", assets={"photo": "photo"}, text=["lines", "kicker"], black=True,
                                 allow=["photo", "lines", "kicker"], dur=(2.8, 4.0), words=3,
                                 note="huge real portrait right, black ink left with a 1-3 line title"),
    "ember_number_card": C(role="world", cat="number", assets={"photo": "photo"}, text=["number", "label"], black=True,
                           allow=["photo", "number", "label", "orange"], dur=(2.8, 4.0), words=3,
                           note="black ink field, a huge glowing number + label, a real portrait through the ink"),
    "ember_date_card": C(role="world", cat="number", assets={"plate": "place"}, text=["year", "kicker"],
                         allow=["plate", "year", "kicker"], dur=(2.8, 4.0), words=3,
                         note="a desk with a candle, the year glows big on the wall"),
    "ember_chapter_break": C(role="transition", cat="transition", assets={}, text=["kicker", "title"], black=True,
                             allow=["kicker", "title"], dur=(2.6, 3.6), words=4,
                             note="black ink fills the frame, a chapter title builds inside it"),
    "ember_caption": C(role="overlay", cat="text", assets={}, text=["lines.text"], allow=["lines"], dur=(1.6, 4.0),
                       words=4, note="2-3 short glowing lines inside the set (kicker + payoff)"),
    "text_behind_subject": C(role="overlay", cat="text", assets={}, text=["text"], allow=["text"], dur=(1.6, 4.0),
                             words=4, note="a giant title behind the people in the set"),
    "ink_spread_tint": C(role="overlay", cat="action", assets={}, allow=["seeds"], dur=(1.8, 3.0),
                         note="red ink blooms over the guilty (seeds = [[u, v, delay]] on them)"),
    "punch_in_cut": C(role="overlay", cat="camera", assets={}, allow=["pivot"], dur=(1.0, 2.0),
                      note="a hard punch-in 1.25x on one element, then out"),
    "ink_bleed_matte_transition": C(role="transition", cat="transition", assets={"next.plate": "place?"},
                                    allow=["mode", "next"], dur=(0.8, 1.2),
                                    note="black hairy ink bursts in and the next image appears inside it"),
    "ember_occluder_pan": C(role="transition", cat="transition", assets={"next.plate": "place"}, allow=["next", "dir"],
                            dur=(2.8, 4.0), note="the camera pans past a dark column; the next painted world behind it"),
}

INTEL = {}   # skills_intel_a.js (createwadnan investigative finish) — filled from the registry when the pack exists

FAMILIES = {
    "cobra": {
        "label": "COBRA 2.5D photo diorama", "packs": ["r06"], "skills": COBRA, "signature": ["swap_wipe",
        "glow_serif_title", "stack_name_cascade", "doc_strips_float", "occluder_pan", "bars_close", "glow_card_slide"],
        "genres": {"biography": 3, "true_crime": 3, "crime_org": 2, "espionage": 2, "mystery": 2, "history_modern": 2,
                   "finance_scandal": 2, "sports": 2, "culture": 2, "business": 1, "politics": 1, "regime": 1,
                   "internet": 1, "tech": 1, "health": 1},
        "tones": {"tense": 1, "serious": 1, "nostalgic": 1, "curious": 1},
        "era": (1880, 2035),
        "grades": ["teal_past", "dusk_gold", "warm_film", "cold_blue", "red_alert", "night_blue", "sepia_archive",
                   "bw_contrast", "dim", "green_money"],
        "fonts": ["EB Garamond", "Playfair Display", "Cinzel", "DM Serif Display", "Lora"],
        "texture": {"vignette": 0.32, "grain": 0.045, "bloom": 0.22},
        "camera": "smooth: slow push + lateral drift with real parallax, dolly pull-backs, no cuts inside a beat",
        "keys": {"shutter": 3},
    },
    "gambit": {
        "label": "GAMBIT poster collage (on twos)", "packs": ["gambit"], "skills": GAMBIT, "signature": [
            "gb_two_worlds", "gb_versus_ring", "gb_person_intro", "gb_date_card", "redaction_memo", "gb_title_card"],
        "genres": {"geopolitics": 3, "politics": 3, "war": 2, "espionage": 2, "regime": 2, "business": 2,
                   "finance_scandal": 1, "history_modern": 2, "sports": 1, "tech": 1},
        "tones": {"tense": 1, "serious": 1, "playful": 2, "curious": 1},
        "era": (1900, 2035),
        "grades": ["none"],
        "fonts": ["Anton", "Courier Prime"],
        "texture": {},
        "camera": "stepped: on twos (12 poses/s), one camera gesture per poster, hard cuts dressed with blur/smear/tear",
        "keys": {"shutter": 1, "background": "#000000", "out_exclusive": True},
        "globals": [{"skill": "on_twos_stepping", "t": 0, "fps": 15}, {"skill": "crt_grille_texture", "t": 0}],   # 15: 12 judders 3-2-3-2 at 30 fps
        "kit_images": {"pawn": "assets/gambit/pawn.png", "pieces_left": "assets/gambit/pieces_left.png",
                       "pieces_right": "assets/gambit/pieces_right.png", "mic": "assets/gambit/mic.png",
                       "tv": "assets/gambit/tv.png"},
    },
    "ember": {
        "label": "EMBER candle-lit painted history", "packs": ["ember"], "skills": EMBER, "signature": [
            "ink_bleed_matte_transition", "portrait_ink_title_card", "ember_number_card", "ember_occluder_pan",
            "ink_spread_tint"],
        "genres": {"history_old": 4, "war": 1, "mystery": 2, "true_crime": 1, "regime": 1, "culture": 1,
                   "espionage": 1, "disaster": 1},
        "tones": {"tragedy": 2, "serious": 1, "nostalgic": 1, "tense": 1},
        "era": (0, 1965),
        "grades": ["ember"],
        "fonts": ["InterVar"],
        "texture": {},
        "camera": "smooth and never still: crane pull-backs, pans past occluders, one hard cut on the music drop",
        "keys": {"shutter": 3, "dof": {"strength": 0}, "background": "#0D0C0C",
                 "post": {"bloom_gain": 0.62, "bloom_contrast": 2.6}},
        "globals": [{"skill": "amber_candle_grade", "t": 0, "bloom": 0.24, "vignette": 0.62, "grain": 22,
                     "chroma_px": 2.6}],
    },
}

TRANSITION_CATS = ("transition",)
NEED = (("transition", 2), ("text", 1), ("person", 1), ("document|number", 1))


def available() -> dict:
    """The families whose skill pack is on disk (+ intel when skills_intel_a.js appears, + roster with its library)."""
    out = {k: v for k, v in FAMILIES.items() if all((JS / f"skills_{p}.js").exists() for p in v["packs"])}
    if (JS / "skills_intel_a.js").exists() and list((HERE / "library").glob("intel*.json")):
        out["intel"] = _intel_family()                           # INTEL only through its library templates (no
    if (JS / "skills_roster.js").exists() and (HERE / "library" / "roster.json").exists():
        out["roster"] = _roster_family()                         # ROSTER: 11 library templates (template-only mode) +
    if (JS / "skills_quad.js").exists() and (HERE / "library" / "blueprint.json").exists():
        out["blueprint"] = _blueprint_family()                   # BLUEPRINT: 21 library templates (template-only)
    return out                                                   # hand contracts for its main skills


def _blueprint_family() -> dict:
    """BLUEPRINT — the full-screen blueprint explainer (heyharzz / Pointshift, replicas/q23_chernobyl): ultramarine grid,
    gold Anton titles, flat-vector heroes (plant / arch / tower / block / school / Ferris wheel), big count-ups, waffle
    fills, dimension lines, white-framed photos with a lens, icon rows, relief maps (the Ukraine kit only). Places,
    buildings, numbers and maps; its templates carry their own motion (the library is its contract)."""
    return {"label": "BLUEPRINT full-screen blueprint explainer", "packs": ["quad"], "skills": {}, "signature": [],
            "genres": {"disaster": 5, "engineering": 5, "tech": 2, "business": 1, "health": 1, "history_modern": 1},
            "tones": {"tragedy": 1, "serious": 1, "curious": 2}, "era": (1900, 2035), "grades": ["none"],
            "fonts": ["Anton"], "texture": {}, "camera": "the blueprint world drifts, numbers breathe, icons idle",
            "keys": {"shutter": 3}, "library_only": True}


def _roster_family() -> dict:
    """ROSTER — the r13 'list documentary' (sam__vfx 1946937034658201611), learned on the Stalin replica 2026-10-15:
    a group as a dark-teal crowd (lit heads, red villain eyes), neon trend arrows, a polaroid line-up split by a red
    lightning 'versus', the subject's real name, flipping UI cards, a colour drain on the beat, a cork board walked by a
    red string, a red duotone with blood drips. People are WHOLE colour cut-outs (assets.py + finish.py complete them)."""
    R = {
        "crowd_silhouette_rise": C(role="world", cat="person", assets={"people": "[person]"}, allow=["people", "heads", "eyes", "spread"],
                                   dur=(1.2, 4.5), note="the list's members rise as a crowd in dark fog; villains: heads lit, red eyes"),
        "paparazzi_flash": C(role="overlay", cat="atmosphere", assets={}, allow=["times"], dur=(0.2, 4.0),
                             note="press-camera starbursts behind the heads (fame, red carpets)"),
        "two_tone_type_title": C(role="overlay", cat="text", assets={}, text=["line1", "line2"], allow=["line1", "line2"],
                                 dur=(1.6, 4.0), words=5, note="hook title: grey-light line 1, glowing red punch line 2"),
        "trend_arrow_neon": C(role="overlay", cat="action", assets={}, allow=["dir"], dur=(0.5, 2.5),
                              note="red falling / green rising neon zig-zag beside a group (bad vs good camp)"),
        "smoke_dissolve": C(role="transition", cat="transition", assets={}, allow=[], dur=(0.5, 1.0),
                            note="the world dissolves into drifting dark smoke"),
        "rs_ground": C(role="world", cat="place", assets={}, allow=["style"], dur=(1.0, 20.0),
                       note="procedural ground: teal fog / dusty black / cork"),
        "polaroid_flip_toss": C(role="overlay", cat="person", assets={"src": "photo"}, allow=["src", "at"], dur=(0.3, 0.5),
                                note="a white-bordered print flips up on the name it shows"),
        "polaroid_slide_in": C(role="overlay", cat="person", assets={"src": "photo"}, allow=["src", "at"], dur=(0.2, 0.4),
                               note="a print slides in from the nearest edge"),
        "versus_lightning_crack": C(role="overlay", cat="action", assets={}, allow=["x"], dur=(0.3, 3.0),
                                    note="a red neon lightning crack between two camps: 'versus'"),
        "cards_scatter_out": C(role="transition", cat="transition", assets={}, allow=[], dur=(0.6, 1.2),
                               note="the prints slide out to their sides, clearing the stage"),
        "hero_rise": C(role="overlay", cat="person", assets={"subject": "person"}, allow=["subject"], dur=(0.6, 1.0),
                       note="the subject rises big in front ('starting with …')"),
        "name_type_lowerthird": C(role="overlay", cat="text", assets={}, text=["text"], allow=["text"], dur=(1.0, 6.0), words=4,
                                  note="the real / full name types on in hand-lettered caps"),
        "bw_drain": C(role="overlay", cat="grade", assets={}, allow=[], dur=(0.5, 1.0),
                      note="colour drains to B&W on the beat drop ('long before …')"),
        "defocus_through_black": C(role="transition", cat="transition", assets={}, allow=["mode"], dur=(0.3, 1.0),
                                   note="blur out to near-black / blur in from it (a hidden cut)"),
        "blood_drips": C(role="overlay", cat="atmosphere", assets={}, allow=[], dur=(1.5, 4.0),
                         note="blood drips run down behind the subject (violence)"),
        "duotone_performance_plate": C(role="world", cat="person", assets={"plate": "photo", "subject": "person"},
                                       allow=["plate", "subject"], dur=(2.0, 5.0),
                                       note="the subject over a huge blurred red-duotone close-up"),
    }
    return {"label": "ROSTER list documentary (r13)", "packs": ["roster"], "skills": R,
            "signature": ["crowd_silhouette_rise", "versus_lightning_crack", "song_card_flip", "string_follow_cam", "blood_drips"],
            "genres": {"biography": 3, "regime": 3, "true_crime": 2, "politics": 2, "history_modern": 2, "culture": 3,
                       "sports": 2, "music": 3, "crime_org": 2, "espionage": 1, "finance_scandal": 1, "war": 1, "business": 1},
            "tones": {"tense": 2, "serious": 1, "playful": 1, "curious": 1},
            "era": (1850, 2035), "grades": ["none", "rs_teal"], "fonts": ["Bebas Neue", "Poppins", "Patrick Hand"],
            "texture": {"vignette": 0.5, "grain": 0.04, "bloom": 0.14},
            "camera": "smooth 2.5D: every hold breathes (+3-8 %), whole-frame moves smoother/inOutSine, quick dolly pull-backs, "
                      "one hidden cut per world change (defocus through black)",
            "keys": {"shutter": 3, "background": "#07090A", "roster": True,
                     "roster_post": {"scan": 0.05, "period": 3, "dust": 0.45}}}


def _registry() -> dict:
    try:
        return {s["id"]: s for s in json.loads((HERE / "registry.json").read_text(encoding="utf-8")).get("skills") or []}
    except (OSError, ValueError):
        return {}


def _intel_family() -> dict:
    """The INTEL pack's skills from the registry (role/cat guessed from its family field): usable by the director
    with the generic contract (text params named text/lines/title/name, image params by name)."""
    reg = _registry()
    src = (JS / "skills_intel_a.js").read_text(encoding="utf-8", errors="ignore")
    ids = re.findall(r"^(?:SKILL|SK)\.([a-z0-9_]+)\s*=", src, re.M)
    sk = {}
    for i in ids:
        r = reg.get(i) or {}
        fam = str(r.get("family") or "")
        if fam in ("grade", "atmosphere") and not r.get("duration"):
            continue
        params = r.get("params") or {}
        assets = {k: ("person" if k in ("subject", "person", "face") else "photo" if k in ("photo", "image") else
                      "place" if k in ("plate", "ground", "bg") else "prop" if k in ("prop", "object") else "doc"
                      if k == "doc" else None) for k in params if isinstance(params.get(k), (str, type(None)))}
        assets = {k: v for k, v in assets.items() if v}
        text = [k for k in ("text", "lines", "title", "name", "label", "kicker", "caption") if k in params]
        role = "world" if fam in ("scene", "intro", "collage", "person", "document", "number") else \
            "transition" if fam == "transition" else "overlay"
        d = r.get("duration") or 3
        sk[i] = C(role=role, cat=fam or "text", assets=assets, text=text, allow=list(assets) + text,
                  dur=(max(0.2, d * 0.7), max(0.4, d * 1.3)), words=6, note=str(r.get("looks_like") or "")[:160])
    return {"label": "INTEL investigative finish", "packs": ["intel_a"], "skills": sk, "signature": list(sk)[:4],
            "genres": {"true_crime": 3, "espionage": 3, "crime_org": 2, "mystery": 2, "regime": 1, "politics": 1},
            "tones": {"tense": 2, "serious": 1}, "era": (1900, 2035), "grades": ["none"], "fonts": ["Inter"],
            "texture": {}, "camera": "smooth", "keys": {"shutter": 3}}


def contract(skill: str, family: str = None) -> dict:
    """The director contract of a skill ({} = not director-usable)."""
    fams = available()
    if family and family in fams:
        return fams[family]["skills"].get(skill) or {}
    for f in fams.values():
        if skill in f["skills"]:
            return f["skills"][skill]
    return {}


def family_of(skill: str) -> str:
    for k, f in available().items():
        if skill in f["skills"]:
            return k
    return ""


# ── reading the title (no Claude: the genome when there is one, else keywords) ─────────────────────────────────────
KW = {
    "espionage": r"\b(spy|spies|espionage|defect\w*|kgb|cia|mi6|stasi|agent|double agent|mole|cold war|secret police)\b",
    "geopolitics": r"\b(cold war|empire|superpower|summit|treaty|crisis|standoff|nato|soviet|kremlin|war room)\b",
    "war": r"\b(war|battle|invasion|army|bomb\w*|missile|nuclear|siege|front|soldier)\b",
    "true_crime": r"\b(murder\w*|killer|heist|robbery|kidnap\w*|assassin\w*|serial|crime|convict\w*|trial)\b",
    "biography": r"\b(the man who|the woman who|life of|rise and fall|who (?:flew|built|stole|fooled|became))\b",
    "history_old": r"\b(medieval|ancient|roman|pharaoh|viking|crusade|king|queen|empire of|dynasty|17\d\d|16\d\d|"
                   r"18[0-4]\d)\b",
    "regime": r"\b(dictator\w*|regime|north korea|kim jong|stalin|gulag|propaganda)\b",
    "finance_scandal": r"\b(fraud|ponzi|scam|bank\w*|billion\w*|money)\b",
    "mystery": r"\b(mystery|vanish\w*|disappear\w*|unsolved|secret)\b",
    "politics": r"\b(president|election|congress|parliament|prime minister|white house)\b",
    "disaster": r"\b(disaster|meltdown|explosion|reactor|chernobyl|fukushima|collapse\w*|catastroph\w*|earthquake|"
                r"tsunami|flood\w*|wildfire|evacuat\w*|radiation|accident)\b",
    "engineering": r"\b(engineer\w*|built|building|bridge|dam|tower|skyscraper|plant|power station|canal|tunnel|"
                   r"railway|megaproject|construction|machine|how (?:does|did|it) work\w*)\b",
}


def read_title(title: str, text: str = "") -> dict:
    """{genre: [..], tone: [..], years: [..], tragedy} from the words alone."""
    s = f"{title} {text}".lower()
    genre = [g for g, rx in KW.items() if re.search(rx, s)]
    years = [int(y) for y in re.findall(r"\b(1[0-9]\d\d|20[0-4]\d)\b", s)]
    tragic = bool(re.search(r"\b(died|death|killed|massacre|tragedy|disaster|executed|murder\w*)\b", s))
    tone = ["tragedy"] if tragic else ["tense"] if re.search(r"\b(escape|defect\w*|spy|crisis|chase|hunt)\b", s) \
        else ["serious"]
    return {"genre": genre[:3] or ["history_modern"], "tone": tone, "years": years[:6], "tragedy": tragic}


def _years(an: dict) -> list:
    ys = [int(y) for y in an.get("years") or [] if str(y).isdigit()]
    ys += [int(y) for y in re.findall(r"\b(1[0-9]\d\d|20[0-4]\d)\b", str(an.get("era") or ""))]
    return ys


BRIEF_FAMILY = (
    ("gambit", r"\b(gambit|poster collage|paper collage|screen ?print|propaganda poster|chess|on twos|collage)\b"),
    ("ember", r"\b(ember|candle\w*|ink (?:style|look|matte)|inky|painted|oil paint\w*|painterly|matte painting)\b"),
    ("cobra", r"\b(cobra|diorama|2\.5d|photo diorama|parallax photos?|glow(?:ing)? serif)\b"),
    ("intel", r"\b(intel|investigat\w* (?:look|style|finish)|createwadnan|case ?file look)\b"),
    ("blueprint", r"\b(blueprint|technical drawing|schematic|pointshift|heyharzz|explainer graphics?)\b"),
)


def brief_family(brief: str) -> str:
    """A family the creator's brief names ('like GAMBIT', 'ink style') — only in a look sentence (lookreg/brief.py's
    rule: content never becomes a look); '' when none."""
    b = str(brief or "").lower()
    if not b:
        return ""
    for fam, rx in BRIEF_FAMILY:
        for m in re.finditer(rx, b):
            around = b[max(0, m.start() - 60): m.end() + 40]
            if re.search(r"\b(like|style|look|feel|edit\w*|as in|in the|vibe|aesthetic|make it)\b", around) or \
                    len(b.split()) <= 6:
                return fam
    return ""


# ── history (anti-sameness) ────────────────────────────────────────────────────────────────────────────────────────
def _hist_path() -> Path:
    try:
        sys.path.insert(0, str(FRONTIER)) if str(FRONTIER) not in sys.path else None
        import autostyle
        return autostyle.history_path()
    except Exception:                                            # noqa: BLE001 - the plain path then
        return Path.home() / ".frontier" / "autostyle_history.json"


def recent(channel: str, n: int = 3) -> list:
    try:
        d = json.loads(_hist_path().read_text(encoding="utf-8"))
        return [e for e in ((d.get("xedit") or {}).get(channel) or []) if isinstance(e, dict)][-n:]
    except (OSError, ValueError, AttributeError):
        return []


def remember(pal: dict, channel: str, title: str) -> None:
    """Append this palette to the channel's xedit history (autostyle's own file, key "xedit"; atomic write)."""
    p = _hist_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"v": 1, "channels": {}, "genomes": {}}
        if not isinstance(d, dict):
            return
        xs = d.setdefault("xedit", {})
        slug = _slug(title)
        lst = [e for e in xs.get(channel) or [] if isinstance(e, dict) and e.get("slug") != slug]
        lst.append({"slug": slug, "title": str(title)[:160], "family": pal.get("family"), "mix": pal.get("mix") or [],
                    "signature": pal.get("signature"), "skills": pal.get("skills"), "font": (pal.get("fonts") or {})
                    .get("title"), "made": time.strftime("%Y-%m-%d %H:%M")})
        xs[channel] = lst[-12:]
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".xedit.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
    except (OSError, ValueError):
        pass


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")[:80] or "untitled"


def _seed(title: str) -> int:
    return int(hashlib.sha1(str(title or "").encode("utf-8")).hexdigest()[:8], 16)


# ── choose ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _score(fam: dict, an: dict) -> float:
    s = sum(fam["genres"].get(g, 0) * (1.0 - 0.25 * i) for i, g in enumerate(an.get("genre") or []))
    s += sum(fam["tones"].get(t, 0) for t in an.get("tone") or [])
    ys = _years(an)
    if ys:
        lo, hi = fam["era"]
        mid = sorted(ys)[len(ys) // 2]
        s += 1.5 if lo <= mid <= hi else -3.0
    return s


def _pick_skills(fam_id: str, fam: dict, an: dict, sig: str, rng: int) -> list:
    """6-12 skills: the family's worlds + the signature + coverage (>= 2 transitions, >= 1 text, >= 1 person,
    >= 1 document/number) + genre extras; deterministic per title."""
    sk = fam["skills"]
    out = [k for k, c in sk.items() if c.get("role") == "world"][:3]
    if sig and sig not in out:
        out.append(sig)
    for cat, n in NEED:
        have = [k for k in out if sk[k]["cat"] in cat.split("|")]
        pool = [k for k, c in sk.items() if c["cat"] in cat.split("|") and k not in out
                and k not in ("floating_doc_card",)]
        pool.sort(key=lambda k: int(hashlib.md5(f"{k}|{rng}".encode()).hexdigest()[:6], 16))
        out += pool[:max(0, n - len(have))]
    g = set(an.get("genre") or [])
    extras = []
    if fam_id == "cobra":
        if g & {"true_crime", "crime_org", "regime"}:
            extras += ["bars_close"]
        extras += ["glow_serif_title", "stack_name_cascade", "type_date", "glow_card_slide", "bg_swap_wipe",
                   "doc_strips_float", "rise_in_subject", "occluder_pan"]
        if g & {"true_crime", "crime_org", "regime", "espionage", "mystery"}:
            extras += ["face_scan_dots", "mood_dim"]
        extras += ["camera_drift", "pair_close_pullback"]
    elif fam_id == "gambit":
        extras += ["gb_person_intro", "gb_date_card", "letter_pop_rise", "typewriter_smear_reveal", "blur_out_cut",
                   "smear_exit_cut", "gb_two_worlds", "digit_focus_in", "tear_away"]
    elif fam_id == "ember":
        extras += ["ember_caption", "portrait_ink_title_card", "ember_person_intro", "ink_bleed_matte_transition",
                   "ember_number_card", "ember_occluder_pan", "text_behind_subject"]
        if "tragedy" in (an.get("tone") or []):
            extras += ["ink_spread_tint", "ember_chapter_break"]
    for k in extras:
        if k in sk and k not in out and len(out) < 12:
            out.append(k)
    return out[:12]


# footage-first DLC (INTEGRATION §6, Robin 10-15): the compositions sit between real footage — families whose devices
# work ON real photos/footage (COBRA dioramas + titles, INTEL dossiers) lead; GAMBIT posters and EMBER paintings restyle
# the whole picture and belong to the full-look styles (x_gambit, x_ember) or a brief that asks for them.
FOOTAGE_FIRST = {"cobra": 3.0, "intel": 1.5, "gambit": -3.0, "ember": -3.0, "blueprint": 1.0}


def _gate_rates() -> dict:
    """{family: share of its library preview frames that fail the R8 frame gates} (xedit/library_flat.json, written by
    director.flat_templates; BLUEPRINT 0.56 and GAMBIT 0.25 on 2026-10-16, every other family <= 0.10)."""
    import json as _json
    f = Path(__file__).resolve().parent / "library_flat.json"
    try:
        d = _json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    n, bad = {}, {}
    for k, v in d.items():
        fam = k.split(".")[0]
        if fam.startswith("_"):
            continue
        n[fam] = n.get(fam, 0) + 3
        w = str(v.get("why") or "")
        bad[fam] = bad.get(fam, 0) + w.count("empty frame") + w.count("text on a flat")
    return {k: bad.get(k, 0) / max(1, n[k]) for k in n}


def choose(title: str, analysis: dict = None, brief: str = "", channel: str = "documentary", text: str = "",
           remember_it: bool = False, families: list = None, dlc_mode: bool = True) -> dict:
    """The edit palette of a title. analysis = autostyle's genome analysis (genre/tone/era/tragedy) or None (read
    from the title + text). families = restrict the choice (a style that fixes one)."""
    an = dict(analysis or {}) or read_title(title, text)
    if not an.get("genre"):
        an.update(read_title(title, text))
    fams = available()
    if families:
        fams = {k: v for k, v in fams.items() if k in families} or fams
    forced = brief_family(brief)
    rec = [e for e in recent(channel, 4) if e.get("slug") != _slug(title)]     # this title's own earlier palette: not "the last film"
    last = rec[-1] if rec else {}
    gate = _gate_rates()                     # R8: a family whose own frames fail the hard frame gates (words on a
    #                                          flat field, empty frames) more than 20 % of the time is not chosen
    scored = sorted(((_score(f, an) + (FOOTAGE_FIRST.get(k, 0.0) if dlc_mode else 0.0)
                      - (100.0 if gate.get(k, 0.0) > 0.20 else 0.0), k) for k, f in fams.items()),
                    reverse=True)
    if forced and forced in fams:
        fam_id, why = forced, f"the creator's brief asks for {forced.upper()}"
    else:
        fam_id = scored[0][1]
        why = f"genre {'/'.join(an.get('genre') or [])}, tone {'/'.join(an.get('tone') or [])} -> " \
              f"{fams[fam_id]['label']} (score {scored[0][0]:.1f})"
    fam = fams[fam_id]
    rng = _seed(title)
    sigs = [s for s in fam["signature"] if s in fam["skills"]]
    sig = sigs[rng % len(sigs)] if sigs else ""
    if last and last.get("family") == fam_id and last.get("signature") == sig and len(sigs) > 1:
        sig = sigs[(rng + 1) % len(sigs)]                        # anti-sameness: never the same family + signature
        why += f"; signature moved off {last.get('signature')} (the last film used it)"
    mix = []
    if not forced and not dlc_mode and len(scored) > 1 and scored[1][0] >= scored[0][0] - 1.0 and scored[1][0] > 2:
        mix = [scored[1][1]]                                     # a close second family: a few of its beats (full-look
        #                                                          styles only: an engine film wears ONE family, Robin 10-15)
    grades = [g for g in fam["grades"]]
    tragic = "tragedy" in (an.get("tone") or []) or an.get("tragedy")
    if fam_id == "cobra":
        acts = ["cold_blue" if not tragic else "dim", "red_alert" if tragic or "tense" in (an.get("tone") or [])
                else "teal_past", "dusk_gold" if not tragic else "sepia_archive"]
        ys = _years(an)
        if ys and max(ys) < 1950:
            acts = ["sepia_archive", "bw_contrast" if tragic else "warm_film", "dusk_gold"]
    else:
        acts = [grades[0]] * 3
    fonts = fam["fonts"]
    font = fonts[rng % len(fonts)]
    if last and last.get("font") == font and len(fonts) > 1:
        font = fonts[(rng + 1) % len(fonts)]
    skills = _pick_skills(fam_id, fam, an, sig, rng)
    if dlc_mode:                                                 # text on black is banned (Robin 10-15)
        skills = [k for k in skills if not fam["skills"][k].get("black")]
    mix_skills = []
    for m in mix:                                                # a close second family: its worlds + its texts
        ms = _pick_skills(m, fams[m], an, "", rng)
        mix_skills += [k for k in ms if fams[m]["skills"][k]["role"] == "world"][:3]
        mix_skills += [k for k in ms if fams[m]["skills"][k]["cat"] in ("text", "document")][:2]
    pal = {"v": VERSION, "family": fam_id, "mix": mix, "skills": skills, "mix_skills": mix_skills, "signature": sig,
           "grades": {"act1": acts[0], "act2": acts[1], "act3": acts[2]},
           "fonts": {"title": font, "label": "Courier Prime" if fam_id == "gambit" else font},
           "texture": dict(fam["texture"]), "camera": fam["camera"], "why": why, "forced_by_brief": bool(forced),
           "analysis": {k: an.get(k) for k in ("genre", "tone", "era", "tragedy") if an.get(k) is not None}}
    if remember_it:
        remember(pal, channel, title)
    return pal


def check(pal: dict) -> list:
    """Problems of a palette against the coverage rules ([] = fine)."""
    fams = available()
    fam = fams.get(pal.get("family") or "")
    if not fam:
        return [f"unknown family {pal.get('family')}"]
    sk = fam["skills"]
    ids = [k for k in pal.get("skills") or [] if k in sk]
    out = []
    if not 6 <= len(ids) <= 12:
        out.append(f"{len(ids)} skills (6-12 wanted)")
    for cat, n in NEED:
        have = sum(1 for k in ids if sk[k]["cat"] in cat.split("|"))
        if have < n:
            out.append(f"{have} {cat} skill(s), {n} needed")
    return out


# ── the look switch ────────────────────────────────────────────────────────────────────────────────────────────────
DEFAULT_CFG = {"share": 0.35, "family": "auto"}


def cfg_of(look: dict) -> dict:
    """look.v6.xedit as a dict ({} = off). true -> the defaults."""
    v6 = (look or {}).get("v6")
    if not isinstance(v6, dict):
        return {}
    x = v6.get("xedit")
    if x is True:
        return dict(DEFAULT_CFG)
    return dict(DEFAULT_CFG, **x) if isinstance(x, dict) and x.get("off") is not True else {}


def merge(look: dict, pal: dict, cfg: dict = None) -> dict:
    """look.v6.xedit = the channel's switch (share, family) + this title's palette. look.v6 true stays true in
    meaning ({"all": true, ...})."""
    look = look if isinstance(look, dict) else {}
    v6 = look.get("v6")
    if v6 is True:
        v6 = {"all": True}
    if not isinstance(v6, dict):
        v6 = {}
    base = dict(DEFAULT_CFG, **(cfg or cfg_of(look) or {}))
    base["palette"] = pal
    if str(base.get("family") or "auto") == "auto":
        base["family_chosen"] = pal.get("family")
    v6["xedit"] = base
    look["v6"] = v6
    return look


def for_look(look: dict, title: str, text: str = "", channel: str = "documentary") -> dict:
    """The palette a job uses: the look's own (autostyle wrote it), or one chosen now (a style that has the switch
    but no per-title palette: x_* styles, a channel switched on by hand). A fixed family in the switch wins."""
    cfg = cfg_of(look)
    pal = cfg.get("palette") if isinstance(cfg.get("palette"), dict) else None
    fam = str(cfg.get("family") or "auto")
    if pal and fam == "auto" and _gate_rates().get(str(pal.get("family")), 0.0) > 0.20:
        # R8: the look's own palette is a family whose frames fail the hard frame gates (BLUEPRINT: words on a flat
        # field, empty build frames) — chosen again among the others; the video's brand kit stays the look's
        base = choose(title, pal.get("analysis") or None, "", channel, text)
        base["why"] = f"{base.get('why')}; R8: {str(pal.get('family')).upper()} fails the frame gates"
        if pal.get("brand"):
            base["brand"] = pal["brand"]
        return base
    if pal and (fam == "auto" or pal.get("family") == fam):
        return pal
    if isinstance(cfg.get("palette"), list):                     # a hand list of skill ids
        ids = [str(x) for x in cfg["palette"]]
        f = family_of(ids[0]) if ids else ""
        base = choose(title, None, "", channel, text, families=[f] if f else None)
        base["skills"] = [k for k in ids if contract(k, base["family"])] or base["skills"]
        return base
    return choose(title, None, "", channel, text, families=[fam] if fam != "auto" else None)


def main(argv: list) -> int:
    if not argv:
        print(__doc__)
        return 2
    brief = argv[argv.index("--brief") + 1] if "--brief" in argv else ""
    title = argv[0]
    pal = choose(title, brief=brief)
    print(json.dumps(pal, indent=1, ensure_ascii=False))
    probs = check(pal)
    print("check:", probs or "ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


# ── autostyle v4 door (autostyle._xedit_palette): palette + ONE brand kit + pace, decided once per job ─────────────────
EDIT_PACE = {"rate": 26.0, "floor_rate": 20.0, "gap_shot": 1.5, "max_live": 4.0, "hold_every": 600.0,
             "hold_len": [2.0, 3.0], "body": "FLAT"}       # avg shot ~2.3 s, no designed long holds (Robin 10-15 pace)


def autostyle_hook(engine, st: dict, g: dict, title: str, channel: str, brief: str = "", log=print) -> dict:
    """For a look with look.v6.xedit: the title's edit palette, the video's brand kit pushed into every module's look
    keys (xedit/brand.py), the voice pace (>= 165 wpm) and a faster edit genome (look.v6.edit). Untouched otherwise."""
    look = st.get("look") if isinstance(st.get("look"), dict) else {}
    cfg = cfg_of(look)
    if not cfg:
        return st
    from xedit import brand as B
    fam = str(cfg.get("family") or "auto")
    share = float(cfg.get("share") or 0.35)
    pal = choose(title, (g or {}).get("analysis"), brief, channel, families=None if fam == "auto" else [fam],
                 remember_it=True, dlc_mode=share < 0.8)
    merge(look, pal, cfg)
    br = B.build(pal["family"], pal)
    B.apply(look, br)
    x = look["v6"]["xedit"]
    x.setdefault("pace", {"wpm": 165})
    ed = look["v6"].get("edit")
    look["v6"]["edit"] = dict(EDIT_PACE, **ed) if isinstance(ed, dict) else dict(EDIT_PACE)
    log(f"look: ✨ edit palette (XEDIT) — {pal['family']}{' + ' + '/'.join(pal['mix']) if pal.get('mix') else ''}"
        f" · signature {pal['signature']} · {len(pal['skills'])} skills · {pal['why']}")
    log(f"look: ✨ brand kit (XEDIT) — {B.summary(br)} · pace >= 165 wpm, edit rate {EDIT_PACE['rate']:.0f} cuts/min")
    return st
