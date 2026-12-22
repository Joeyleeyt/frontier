#!/usr/bin/env python3
"""terra/director.py — TERRA's director: the narration (word times) + the title -> one TERRA timeline JSON.

    python3 director.py dryrun WORDS.json "Title" OUT.json [--no-packs] [--icons N] [--model M]
    terra.py loads it by path (terra.py, the Frontier module, owns the name "terra"):
    tl = director.plan(engine, workdir, words, title, total, cfg)     # -> timeline dict (also workdir/timeline.json)

Claude (Frontier's own claude() helper, one call per part of <= PART_S seconds of narration; the 34 s sample is one
call) writes a compact PLAN from the device READMEs (engine/devices/README_*.md) and the STYLE_BIBLE rules below:
teams, regions, groups, places, new icons, and BEATS whose times are WORD REFERENCES ("w37" = onset of word 37,
"w37e" = its end, "+0.1"/"-0.2" offsets). Python then makes it renderable and safe:
  word refs -> seconds · {"place": id} / {"region": key} anchors -> lon/lat (gazetteer, maps.resolve) · unknown devices,
  beats missing what they need and unknown regions dropped (logged) · times clamped into [0, duration] · icons that
  are not in the library made with icons.ensure (capped per video, cost logged) or swapped for the closest library
  icon · flags copied from flag-icons · the camera simulated to choose STAGE packs that cover every framing (data.py,
  cached in ~/.frontier/terra/packs) + a detail pack under every terrain plunge.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent              # .../Frontier/terra
FR = HERE.parent                                    # .../Frontier
ENGINE = HERE / "engine"
DEVICES = ENGINE / "devices"
ICON_DIR = HERE / "assets" / "icons"
FLAG_DIR = HERE / "assets" / "flags"
FONT_DIR = HERE / "assets" / "fonts"
FLAG_SRC = [Path.home() / "frontier_mapmotion" / "assets" / "flags" / "package" / "flags" / "4x3",
            FR / "assets" / "flags" / "4x3"]
CACHE = Path(os.environ.get("TERRA_CACHE", str(Path.home() / ".frontier" / "terra")))
PACKS = CACHE / "packs"
MODEL = os.environ.get("TERRA_MODEL", "claude-opus-5-6")
PART_S = float(os.environ.get("TERRA_PART_S", "150"))       # narration seconds per Claude call
ICON_CAP = int(os.environ.get("TERRA_ICONS_MAX", "6"))      # new library icons one video may make ($0.024 each)
ICON_PRICE = 0.024
STAGE_SOFT = float(os.environ.get("TERRA_STAGE_SOFT", "6.0"))  # a stage may be this much coarser than the screen...
DETAIL_AT = float(os.environ.get("TERRA_DETAIL_AT", "1.6"))    # ...past this, a detail pack as sharp as the screen
VERSION = "terra-director-1"
FPS = 30

CAMERA = {"cut", "hold", "cam_hold", "cam_idle_drift", "cam_reposition", "cam_big_pullback", "cam_slow_push",
          "cam_whip", "cam_hop", "cam_dutch_roll", "tr_cloud_opener", "tr_crash_zoom_skin", "tr_timetravel_ring",
          "tr_flash_wash", "tr_terrain_plunge"}
ZOOM0 = {"cam_big_pullback": 0.3, "cam_slow_push": 1.3, "cam_whip": 2.5, "cam_dutch_roll": 1.12,
         "tr_crash_zoom_skin": 5.5, "tr_timetravel_ring": 0.3}
ROLL0 = {"cam_dutch_roll": -14.4, "tr_crash_zoom_skin": 2.0}
DUR0 = {"cam_reposition": 1.0, "cam_big_pullback": 3.0, "cam_slow_push": 2.0, "cam_whip": 1.0, "cam_hop": 2.2,
        "cam_dutch_roll": 2.4, "tr_crash_zoom_skin": 1.15, "tr_timetravel_ring": 1.5, "tr_flash_wash": 2.6,
        "tr_terrain_plunge": 3.25, "tr_cloud_opener": 0.93}
ALIASES = {"icon_sticker_finish": "pop", "icon_ghost_pop": "pop", "icon_rise_from_map": "rise",
           "icon_drop_squash": "drop", "icon_slam": "slam"}
CHAR = {"char_flag", "char_drop_in", "char_moods", "char_cheer", "char_confused", "char_jab_punch", "char_cry"}
STICKER = {"sticker"} | set(ALIASES)
SHAPE = {"depth_extrude", "depth_sink_fraction", "fill_country_intro", "fill_flood_point", "fill_tile_wave"}


def _log(log, msg: str) -> None:
    (log or print)(f"TERRA: {msg}")


# ── the narration on the voice's clock ──────────────────────────────────────────────────────────────────────────────
def load_words(src) -> list:
    """[(word, start, end)] from a words file ([{w,s,e}], [[w,s,e]], {"words": [...]}) or a list already."""
    data = src
    if isinstance(src, (str, Path)):
        data = json.loads(Path(src).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("words") or []
    out = []
    for x in data or []:
        if isinstance(x, dict):
            w, a, b = x.get("w") or x.get("word") or x.get("text"), x.get("s", x.get("start")), x.get("e", x.get("end"))
        else:
            w, a, b = x[0], x[1], x[2]
        if w is None or a is None:
            continue
        out.append((str(w).strip(), float(a), float(b if b is not None else a)))
    return [w for w in out if w[0]]


def sentences(words: list) -> list:
    """[(first word index, last word index, start s, end s, text)]"""
    out, i0 = [], 0
    for i, (w, _a, _b) in enumerate(words):
        if re.search(r"[.!?…][\"'”’)\]]*$", w) or i == len(words) - 1:
            out.append((i0, i, words[i0][1], words[i][2], " ".join(x[0] for x in words[i0:i + 1])))
            i0 = i + 1
    return out


def parts_of(sents: list, part_s: float = PART_S) -> list:
    """the narration cut at sentence ends into parts of <= part_s seconds -> [(first sentence, last sentence)]"""
    out, k0 = [], 0
    for k, s in enumerate(sents):
        if k > k0 and s[3] - sents[k0][2] > part_s:
            out.append((k0, k - 1))
            k0 = k
    if sents:
        out.append((k0, len(sents) - 1))
    return out


# ── the prompt (STYLE_BIBLE §1 §4 §6 §9-10 §14 §16 §17 distilled; the device READMEs are appended verbatim) ───────────
PROMPT_A = """You are the DIRECTOR of a TERRA film: an animated relief-map documentary in the exact look of Fortune of
Nations Animated ("Why Did the US Get Rich But Latin America Never Did?"). The WHOLE narration is ONE continuous
animated world with no cuts: one camera flying over one living relief map (hill-shaded; blue ocean = TODAY, parchment
sepia = THE PAST) that can dive into real 3D, with glossy white-rimmed sticker icons, googly-eyed boxing-glove flag
characters, country fills, extruded country blocks, kinetic text and data devices, each placed EXACTLY on its spoken
word. A deterministic engine renders your plan; it knows ONLY the devices and fields documented below.

TITLE: [TITLE]
LANGUAGE OF EVERY ON-SCREEN WORD: [LANGUAGE]
NARRATION: [TOTAL] s. THIS CALL DIRECTS PART [PART]: words [W0]-[W1] ([P0]-[P1] s).

THE TEN LAWS (Robin compares the result frame by frame with the reference and rejects anything cheaper)
1. NO HARD CUTS. The film opens with tr_cloud_opener at "w0" (with a full `to`: place, span_km, roll). Every later
   scene change is a camera move (reposition, whip, hop, crash zoom, plunge, pull-back), a time-travel ring or a
   flash-wash. Never write `cut`.
2. ONE WORLD: the camera travels to the next subject: cam_reposition when it is near, cam_hop when it is far away.
3. ERA = SKIN: colour = today, sepia = the past. A jump INTO the past (decades or more) = tr_timetravel_ring
   (to "sepia"); the way BACK to today = tr_flash_wash (to "colour"). Keep track of the era all film long.
4. THE CAMERA NEVER STOPS: idle drift is automatic. You add one camera move per sentence (median every 4.4 s, never
   more than ~6 s without one) that LANDS 0-0.5 s BEFORE the place or keyword it frames; every reposition rolls the
   map 5-25 deg with ALTERNATING sign (roll_by), staying within +-25 deg of north.
5. EVERY ICON IS A LITERAL SPOKEN NOUN on its geographic place, landing on its word (+0.0-0.15 s). The number of
   icons = the spoken number when possible ("five power plants" = 5).
6. TEXT NEVER REPEATS THE VOICE: <= 4 words per string, numbers and keywords only; no subtitles, no title cards;
   at most ONE text_slam_headline per 40 s, on a concept word ("STRANGE", "EXCEPTION", "9 DAYS").
7. MOTION IS FAST; PROPS LEAVE WITH THE NEXT CAMERA MOVE: give every overlay an exit (`until` or `exit`) = the next
   camera move's t (+0.1), unless it must stay (HUD, a character that keeps reacting, a ledger).
8. DARKNESS = BAD NEWS (amb_vignette_mood tense/grim on war, death, loss, a curse; back to normal with the next good
   fact). BRIGHT FLASH = ARRIVAL: fill_flash_tint on every country as its name is said (+0.0-0.15 s).
9. HUMOUR TARGETS NATIONS AND INSTITUTIONS, NEVER VICTIMS.
10. Never more than ~6 overlays on screen at once; one idea per scene (4-10 s); location changes every ~7.5 s.
"""

PROMPT_B = """
CAMERA GRAMMAR
- Framings (span_km = frame width at the target): world 25000-30000 · hemisphere 9000-12000 · region 2000-6000 ·
  country 700-1500 · close 250-500 · 3D (tr_terrain_plunge does it from a 2D framing). A reposition is x0.5-x2.5 in
  0.6-1.5 s. Bigger moves have their own devices: cam_big_pullback x0.18-0.43 (context reveal, chapter turns),
  cam_whip x1.8-5 in / x0.15-0.55 out (action, re-dressing), tr_crash_zoom_skin (ONCE, early: political fills ->
  physical relief; its fills need `until` <= t + 0.65*dur), cam_hop (a far subject), cam_dutch_roll (once per film,
  on its most dramatic line), cam_punch_kick (additive, on impacts and proper nouns).
- Keep the top-left corner (dates, hourglass, ledger) and the top-right corner (HUD) free; the subject sits near the
  centre. Map-anchored text and characters are placed with lon/lat + dx/dy px.
- Real 3D is EARNED and BRIEF: tr_terrain_plunge only where relief matters (mountains, a range packed with ore, "4 km
  up") - at most one per ~2 minutes, never two within 40 s; it returns to the exact framing it left. The 2.5D devices
  (depth_extrude, depth_sink_fraction, depth_arc_shadow, clouds with shadows, rise-from-map stickers) carry the depth
  the rest of the time. Leave the plunge's `zoom` out: it dives to the reference's 120 km framing by itself.
- Number beats get a calm camera (cam_counter_lock while a counter counts, or cam_slow_push); action beats get whips.

PACING (measured on the reference)
- Per 10 s: ~29 spoken words, ~9 NEW VISUAL ACTIONS (one every ~1.0 s; never a hold > 2.6 s without a new element),
  ~2 big transitions (whip, dive, skin swap, extrusion, crash zoom, ring).
- FRONT-LOAD THE TRICKS: the first 32 s hold the cloud opener, a crash zoom + skin swap or a plunge, a flag character
  gag, a slam headline, the time-travel ring into sepia and the flash-wash back (when the story has a past), and the
  first extrusion. 0-10 s is the densest stretch of the whole film.
- After the title question: ~20 s calmer; then a "wow" set piece every ~60 s (plunge, arc flight carrying a sticker,
  tile wave, extrusion race, coin stack, rift, ledger + quill).
- Per sentence: [camera move landing before its key word] -> [fill_flash_tint on the place name] -> [icons on the
  nouns, staggered in a SPATIAL sweep] -> [pill or 3D numeral 0.2-0.4 s after the number word] -> [character
  reaction 0.4-1 s later] -> everything exits with the next move. Every transition carries the NEXT idea's first
  visual. Ambient life (amb_clouds 2-3 per location, amb_sparkles on the sea) keeps holds alive.

STORY SHAPE (the narration follows it; mirror it)
- Cold open = a present-day paradox (colour skin, the two teams filled, one number as a 3D numeral beside an
  extrusion). "That's strange" = text_slam_headline + a confused character. The jump to the past = tr_timetravel_ring
  with its "N YEARS AGO" counter landing on the spoken number (counter.land = that word). The title question =
  text_why_card (the first one also brings hud_inventory: "?" disc, then the film's subject token). Chapter turns =
  cam_big_pullback with every overlay gone. The end: callback to the cold-open object, the WHY card again, the answer.
- Dates in the past: ledger_quill writes the year (it switches the parchment overlay on) - `until` = the next
  tr_flash_wash t and `out: 0.03`; the hourglass of tr_timetravel_ring also leaves at the flash-wash (`until`).
"""

PROMPT_C = """
COLOUR AND TEAMS (fill/depth `role` names pick the reference's measured colour for the current skin)
- Two TEAMS carry the story's central contrast: team A = winner / "got rich" = role "a" (yellow); team B = loser /
  "lost" = role "b" (red). Keep them all film (in the past a team that was ahead then may be "gold" and the other
  "olive"). Third parties that got rich "gold"; an empire "empire"; disputed land "disputed"; hope / high income
  "mint"; "the same system" "salmon"; ruined "ruined"; commodities "coffee", "farmland", "paddy", "copper", "oil".
- fill_focus_desat the neighbours whenever the story is about one bloc; a whole region that acted as one in the past
  is a GROUP (hide_borders true: no modern border in that era).

FLAG CHARACTERS (char_flag, any country by its ISO 3166 alpha-2 code; "su" = USSR)
- A character appears when the grammatical SUBJECT (or the object that lost / got / paid / won) is a COUNTRY - never
  for people, laws or bare numbers. About one character beat per 20-25 s, clustered in conflict passages; one on
  screen usually, at most three. Reactions land +0.1-0.25 s after the key word, 2-3 state changes per beat at most.
  Contrast pair = the winner cheers while the loser cries or sweats in the SAME frame. Keep each country's
  personality all film (a cocky boxer stays cocky) and call back to its first appearance.
- Clouds (amb_clouds) get explicit `clouds` positions over open sea or the frame's edges - never over the subject.
- The gag LITERALISES the verb or idiom: envies -> envy gaze at the bigger block; lost its coast -> launch; "strange"
  -> confused + "?"; won -> cheer; got poorer -> worried + sweat; fights -> jab / punch at the rival; "couldn't" /
  "never" -> a red X; years pass -> the hourglass. ONE gag per sentence. Deaths, famine, forced labour, slavery are
  played STRAIGHT: grim mood, counters, faded pawns - never a character joke.
- A dramatic pause in the voice ("The South got... the rice fields.") is a gag slot: what it did NOT get as
  ghost_family ghosts struck by icon_red_x, then the real thing lands on the next word.
- Never stack a label, a character and a numeral on one point: the label sits on the country's label point, the
  character stands 150-250 px beside it (dx) or arrives after the label has gone, numerals and pills over open sea.

DATA ON THE MAP (numbers are pictures, ~1 number every ~11 s, ON its word, then the camera calms)
- "A earns N times B": depth_extrude of A (height_pct ~19) + text_numeral_3d "×N" beside the block over open sea;
  B as a low slab (another depth_extrude, height_pct 2-3) or a sink.
- "fell to half", "ended up far behind": depth_sink_fraction (white dashed ghost at the old height) + a verdict pill.
- "N things" / "most of the X": icon_noun_stagger (count = N, sweep W-E / N-S / ring) over the region.
- people: pawn_people; wealth piling up: depth_coin_stack; a divide or a border drawn: line_drawn_border then
  line_rift; land use or a share of land: fill_tile_wave (bare 0.25 = "3 in 4"); one side of a line poorer:
  fill_inside_zone_dim; something sent / traded / flown: depth_arc_shadow with a sticker head, landing where the next
  device takes it over; a landmark or resource: sticker entry "rise" (mountains, mines, dams); a prize: sticker entry
  "drop" with winner true; "never built" / "lost it": ghost_family + icon_red_x; a stamp of authority: sticker entry
  "slam" + rings_bursts.
- Data captions: text_pill (rim "gold" = team A / neutral, "red" = team B / human cost), <= 4 words, the keyword in
  [brackets] turns yellow; numbers as written digits ("×28", "80 YEARS AGO", "1945").
- Be factual: show only what the narration says; an exact number on screen must be the narration's number.
"""

PROMPT_D = """
WHAT YOU RETURN: ONE JSON object, no prose, no markdown fences:
{
 "teams": {"A": {"name": "...", "a3": "XXX", "iso2": "xx", "role": "a"}, "B": {...}},   // part 1 (later parts omit)
 "world_skin": "colour",              // the era of the very first frame ("sepia" when the film opens in the past)
 "hud_subject": "<library icon slug: the film's subject token in the HUD>",
 "regions": [{"id": "BOL"}, {"id": "TEXAS", "name": "Texas", "type": "state", "country": "United States"}],
     // EVERY region you fill, extrude, flood, trace or intro: a country by its ISO alpha-3 code, or a named region
 "groups": [{"id": "KOREA", "members": ["KOR", "PRK"], "name": "Korea"}],      // regions acting as one, or []
 "places": [{"id": "potosi", "name": "Potosí", "type": "city", "country": "Bolivia", "lon": -65.75, "lat": -19.58}],
     // every spot the camera frames or a sticker / label / character stands on, with your best lon/lat
     // (type: country|state|city|mountains|sea|peninsula|region|river|island|point)
 "icons_new": [{"slug": "wax_seal", "desc": "a round red wax seal with a raised star emblem"}],
     // ONLY nouns no library icon can show; at most [ICONCAP] new icons in the whole film
 "beats": [{"t": "w12+0.1", "device": "<device id>", ...the device's documented fields...}, ...]
}
TIMES: every time ("t", "until", "exit", an act's "t", "land", "write_t", "pill_t", "q", "subject_t", "pulses",
"flash", "strike", "rise_t", a swap's "t", ...) may be a WORD REFERENCE: "w12" = onset of word 12 (the number before
each word below), "w12e" = its end, "w12+0.15" / "w12-0.3" = offsets in seconds. Prefer word references.
ANCHORS: wherever a device takes {lon, lat} (at, to, target of a plunge, seed, from of an arc, a gaze target) write
{"place": "<places id>"} or {"region": "<region key>"} (its label point), plus the device's own extra keys (dx, dy,
span_km, roll, h). Screen anchors ({"screen": [x, y]}, x/y fields) stay in px of a 1920x1080 frame.
REGION KEYS (target, focus, region, path border): a regions[] id, a groups[] id, or any ISO alpha-3 code.
ICONS: library slugs only (list below) - or a slug you declare in icons_new.
"""

EXAMPLE = """
EXAMPLE - ANOTHER FILM, ONLY FOR THE FORMAT AND THE DENSITY (never copy its places, numbers or gags):
narration words: 0:Today,@0.00 1:the@0.62 2:average@0.70 3:Chilean@1.10 4:earns@1.52 5:four@1.80 6:times@2.05 7:as@2.35
8:much@2.45 9:as@2.65 10:the@2.75 11:average@2.85 12:Bolivian.@3.20 | 13:Strange,@4.30 14:because@4.95 15:two@5.30
16:hundred@5.50 17:years@5.80 18:ago,@6.10 19:Bolivia@6.60 20:owned@7.05 21:the@7.30 22:richest@7.40 23:silver@7.85
24:mountain@8.20 25:on@8.55 26:Earth.@8.65 | 27:And@9.60 28:back@9.75 29:then,@9.95 30:it@10.40 31:even@10.55
32:had@10.80 33:a@10.95 34:coast.@11.05
{"teams": {"A": {"name": "Chile", "a3": "CHL", "iso2": "cl", "role": "a"}, "B": {"name": "Bolivia", "a3": "BOL", "iso2": "bo", "role": "b"}},
 "world_skin": "colour", "hud_subject": "silver_coin",
 "regions": [{"id": "CHL"}, {"id": "BOL"}, {"id": "LITORAL", "name": "Antofagasta", "type": "state", "country": "Chile"}],
 "groups": [],
 "places": [{"id": "andes", "name": "Central Andes", "type": "mountains", "lon": -68.0, "lat": -21.0},
            {"id": "potosi", "name": "Potosí", "type": "city", "country": "Bolivia", "lon": -65.75, "lat": -19.58},
            {"id": "coast", "name": "Antofagasta", "type": "city", "country": "Chile", "lon": -70.4, "lat": -23.65}],
 "icons_new": [],
 "beats": [
  {"t": "w0", "device": "tr_cloud_opener", "to": {"place": "andes", "span_km": 3000, "roll": -6}},
  {"t": "w0", "device": "amb_clouds", "count": 2, "area": [-80, -30, -60, -12], "exit": "w18e"},
  {"t": "w0", "device": "amb_sparkles", "mode": "ocean", "area": [-80, -30, -60, -12], "count": 8, "exit": "w18e"},
  {"t": "w0", "device": "fill_focus_desat", "focus": ["CHL", "BOL"], "until": "w14"},
  {"t": "w1", "device": "cam_slow_push", "zoom": 1.15, "dur": 3.0},
  {"t": "w3+0.05", "device": "fill_flash_tint", "target": "CHL", "role": "a", "until": "w14+0.2", "out": 0.4},
  {"t": "w3+0.15", "device": "text_label_typeon", "text": "Chile", "caps": true, "at": {"region": "CHL"}, "flag": "cl", "until": "w14+0.2"},
  {"t": "w5", "device": "depth_extrude", "target": "CHL", "role": "a", "height_pct": 14, "id": "chl_block", "until": "w14+0.2"},
  {"t": "w5+0.1", "device": "text_numeral_3d", "text": "×4", "at": {"place": "coast", "dx": -260, "dy": -60}, "until": "w14+0.2"},
  {"t": "w5+0.1", "device": "cam_punch_kick", "amount": 0.06},
  {"t": "w12", "device": "fill_flash_tint", "target": "BOL", "role": "b", "until": "w14+0.2", "out": 0.4},
  {"t": "w12+0.1", "device": "char_flag", "id": "bolivia", "iso2": "bo", "at": {"region": "BOL"}, "enter": "drop_fast", "tilt": -16,
   "acts": [{"t": "w12+0.45", "mood": "envy", "target": {"region": "CHL", "dy": -150}}, {"t": "w13+0.2", "mood": "confused"}], "exit": "w14+0.3"},
  {"t": "w13+0.1", "device": "text_slam_headline", "text": "STRANGE", "halo": "amber", "until": "w14+0.3"},
  {"t": "w14+0.3", "device": "tr_timetravel_ring", "at": {"place": "potosi"}, "zoom": 0.45,
   "counter": {"from": 0, "to": 200, "land": "w16+0.1", "until": "w19"}, "pill": "YEARS AGO", "until": "w27"},
  {"t": "w18e", "device": "cam_reposition", "dur": 1.1, "zoom": 2.0, "roll_by": 12, "to": {"place": "potosi"}},
  {"t": "w19+0.05", "device": "fill_country_intro", "target": "BOL", "until": "w27"},
  {"t": "w19+0.25", "device": "text_label_typeon", "text": "Bolivia", "caps": true, "at": {"region": "BOL"}, "until": "w27"},
  {"t": "w23", "device": "sticker", "icon": "ore_mountain", "at": {"place": "potosi"}, "size": 190, "entry": "rise", "rays": true, "exit": "w27+0.2"},
  {"t": "w23+0.3", "device": "amb_sparkles", "mode": "value", "at": {"place": "potosi"}, "radius": 110, "exit": "w27+0.2"},
  {"t": "w24+0.1", "device": "rings_bursts", "preset": "highlight", "at": {"place": "potosi"}},
  {"t": "w27-0.1", "device": "cam_whip", "zoom": 0.6, "roll_by": -14, "dur": 0.8, "to": {"place": "coast"}},
  {"t": "w29", "device": "fill_flood_point", "target": "LITORAL", "role": "b", "seed": {"place": "coast"}, "until": "w34+1.5"},
  {"t": "w32+0.1", "device": "char_flag", "id": "bolivia_coast", "iso2": "bo", "at": {"place": "coast", "dx": 140}, "enter": "drop",
   "guard": "top", "acts": [{"t": "w34+0.15", "do": "cheer", "n": 2}], "exit": "w34+2"},
  {"t": "w34", "device": "text_pill", "text": "A [COAST]", "rim": "red", "until": "w34+2"}
 ]}
"""


def _readmes() -> str:
    """the device READMEs as the director's only reference (test/proof notes and engine internals left out)"""
    skip = ("Tests", "Layers", "Map API", "Packs for")
    out = []
    for f in sorted(DEVICES.glob("README_*.md")):
        chunks = re.split(r"(?m)^(?=## )", f.read_text(encoding="utf-8"))
        out.append("".join(c for c in chunks if not c.startswith(tuple("## " + s for s in skip))).strip())
    return "\n\n".join(out)


def device_names() -> set:
    return {p.stem for p in DEVICES.glob("*.js") if not p.stem.startswith("_")}


def icon_index() -> dict:
    try:
        return json.loads((ICON_DIR / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _icon_list() -> str:
    idx = icon_index()
    return ", ".join(sorted(k for k in idx if not k.startswith("char_")))


def _word_rows(words: list, i0: int, i1: int, sents: list) -> str:
    """'12:word@3.20' rows, one line per sentence"""
    lines = []
    for a, b, *_ in sents:
        if b < i0 or a > i1:
            continue
        lines.append(" ".join(f"{k}:{words[k][0]}@{words[k][1]:.2f}" for k in range(max(a, i0), min(b, i1) + 1)))
    return "\n".join(lines)


def build_prompt(title: str, lang: str, words: list, sents: list, part: tuple, nparts: int, k: int,
                 so_far: str = "", extra: str = "") -> str:
    s0, s1 = part
    i0, i1 = sents[s0][0], sents[s1][1]
    p0, p1 = sents[s0][2], sents[s1][3]
    total = words[-1][2]
    head = (PROMPT_A.replace("[TITLE]", title).replace("[LANGUAGE]", lang).replace("[TOTAL]", f"{total:.1f}")
            .replace("[PART]", f"{k + 1} of {nparts}").replace("[W0]", str(i0)).replace("[W1]", str(i1))
            .replace("[P0]", f"{p0:.2f}").replace("[P1]", f"{p1:.2f}"))
    whole = "\n".join(f"[{a:6.1f}-{b:6.1f}] {t}" for _i, _j, a, b, t in sents)
    hook = max(0.0, min(p1, 32.0) - p0)                              # the first 32 s: hook density (13 / 10 s)
    want = int(round(1.85 * hook + 1.25 * max(0.0, p1 - p0 - hook))) + 4
    return (head + PROMPT_B + PROMPT_C + PROMPT_D.replace("[ICONCAP]", str(ICON_CAP)) + EXAMPLE
            + "\nDEVICES - the only ones that exist; field names exactly as documented:\n" + _readmes()
            + "\n\nICON LIBRARY (sticker / icon slugs): " + _icon_list()
            + ("\n\nTHE FILM SO FAR (earlier parts, already directed - continue it seamlessly, keep teams, ids, "
               "characters' personalities and the era):\n" + so_far if so_far else "")
            + "\n\nTHE WHOLE NARRATION (context):\n" + whole
            + f"\n\nTHIS PART'S WORDS (index:word@onset seconds) - direct ONLY these, every beat t inside "
              f"[{p0:.2f}, {p1 + 0.8:.2f}]:\n" + _word_rows(words, i0, i1, sents)
            + f"\n\nDensity target for this part: about {want} beats (one new visual action every ~1 s + one camera "
              f"move per sentence + ambient life), more in the first 32 s of the film."
            + (("\n\nTHE CREATOR'S EXTRA INSTRUCTIONS FOR THIS VIDEO:\n" + extra.strip()) if extra.strip() else "")
            + "\nDo not deliberate at length: write the JSON object now, directly.")


# ── Claude ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def load_engine():
    """make_video with every channel applied (the CLI / dry run; inside a Frontier run the engine is handed in)"""
    mv = sys.modules.get("make_video")
    if mv is not None and hasattr(mv, "claude"):
        return mv
    sys.path.insert(0, str(FR))
    cwd = os.getcwd()
    os.chdir(FR)
    try:
        import make_video as mv                                   # noqa: E402
        import motion                                            # noqa: E402
        import styles                                            # noqa: E402
        styles.apply_to_engine(mv, motion)
    finally:
        os.chdir(cwd)
    return mv


def parse_obj(raw: str):
    raw = re.sub(r"```(?:json)?", "", raw or "")
    a, b = raw.find("{"), raw.rfind("}")
    if a < 0 or b <= a:
        return None
    s = raw[a:b + 1]
    for fix in (lambda x: x, lambda x: re.sub(r",\s*([}\]])", r"\1", re.sub(r"(?m)//[^\n\"]*$", "", x))):
        try:
            got = json.loads(fix(s))
            return got if isinstance(got, dict) else None
        except ValueError:
            continue
    return None


def ask(engine, prompt: str, model: str, max_tokens: int, log=None, usage: dict = None) -> dict:
    """one Claude call through Frontier's claude() (its providers and fallbacks); a reply that is not the JSON object
    is asked once more"""
    full = prompt + (engine._extra_block() if hasattr(engine, "_extra_block") else "")
    for attempt in range(2):
        t0 = time.time()
        raw = engine.claude(full, model, max_tokens=max_tokens)
        if usage is not None:
            usage.setdefault("calls", []).append({"in_chars": len(full), "out_chars": len(raw or ""),
                                                  "s": round(time.time() - t0, 1), "model": model})
        got = parse_obj(raw)
        if got and isinstance(got.get("beats"), list):
            return got
        _log(log, f"director: the answer was not the plan (attempt {attempt + 1}) — {str(raw)[-160:]!r}")
        full = prompt + "\n\nIMPORTANT: answer with the JSON object only, beginning with '{' and ending with '}'."
    raise RuntimeError("the director returned no plan")


def so_far(plan: dict, words: list, upto: float) -> str:
    """what a later part must know: the header, the characters on stage, the era, the last camera move, last beats"""
    head = {k: plan.get(k) for k in ("teams", "world_skin", "hud_subject", "regions", "groups", "places", "icons_new")}
    beats = [b for b in plan.get("beats") or [] if isinstance(b, dict)]
    era = plan.get("world_skin") or "colour"
    for b in beats:
        if b.get("device") == "tr_timetravel_ring":
            era = b.get("to") or "sepia"
        if b.get("device") == "tr_flash_wash":
            era = b.get("to") or "colour"
        if b.get("device") == "skinwipe":
            era = b.get("to") or era
    cams = [b for b in beats if b.get("device") in CAMERA]
    chars = {}
    for b in beats:
        if b.get("device") in CHAR:
            chars[b.get("id") or b.get("iso2")] = {"iso2": b.get("iso2"), "first_t": b.get("t"),
                                                  "guard": b.get("guard"), "tilt": b.get("tilt")}
    tail = beats[-14:]
    return (json.dumps(head, ensure_ascii=False) + f"\nERA NOW: {era}"
            + "\nCHARACTERS SO FAR: " + json.dumps(chars, ensure_ascii=False)
            + "\nLAST CAMERA MOVES: " + json.dumps(cams[-3:], ensure_ascii=False)
            + "\nLAST BEATS: " + json.dumps(tail, ensure_ascii=False)
            + f"\n(word indices continue; the previous part ended at {upto:.2f} s)")


def merge(plan: dict, got: dict) -> dict:
    """a later part's answer folded into the film's plan (header lists united by id, beats appended)"""
    if not plan:
        return dict(got, beats=list(got.get("beats") or []))
    for key in ("regions", "groups", "places", "icons_new"):
        have = {str((x or {}).get("id") or (x or {}).get("slug")): x for x in plan.get(key) or [] if isinstance(x, dict)}
        for x in got.get(key) or []:
            if isinstance(x, dict):
                have.setdefault(str(x.get("id") or x.get("slug")), x)
        plan[key] = list(have.values())
    for key in ("teams", "world_skin", "hud_subject"):
        if not plan.get(key) and got.get(key):
            plan[key] = got[key]
    plan["beats"] = list(plan.get("beats") or []) + list(got.get("beats") or [])
    return plan


# ── resolving the plan: word references, places, regions, anchors ───────────────────────────────────────────────────
WREF = re.compile(r"^\s*w(\d+)(e)?\s*(?:([+-])\s*(\d*\.?\d+))?\s*$", re.I)
TEXT_KEYS = {"text", "write", "left", "pill", "mark", "unit", "kicker", "prefix", "suffix", "label", "name", "desc",
             "icon", "slug", "device", "id", "iso2", "flag", "subject", "mood", "do", "preset", "role", "color", "colour"}


def wtime(v, words: list):
    """'w12' / 'w12e' / 'w12+0.15' -> seconds on the voice's clock; anything else unchanged"""
    if isinstance(v, str):
        m = WREF.match(v)
        if m and words:
            k = max(0, min(len(words) - 1, int(m.group(1))))
            base = words[k][2] if m.group(2) else words[k][1]
            off = float(m.group(4)) * (-1 if m.group(3) == "-" else 1) if m.group(4) else 0.0
            return round(base + off, 3)
    return v


def resolve_times(x, words: list, key: str = ""):
    if isinstance(x, dict):
        return {k: (v if k in TEXT_KEYS else resolve_times(v, words, k)) for k, v in x.items()}
    if isinstance(x, list):
        return [resolve_times(v, words, key) for v in x]
    return wtime(x, words) if key not in TEXT_KEYS else x


def _maps():
    sys.path.insert(0, str(FR))
    import maps                                                  # noqa: E402  (Frontier's gazetteer + resolver)
    return maps


def _data():
    sys.path.insert(0, str(HERE))
    import data                                                  # noqa: E402  (terra/data.py)
    return data


def km_between(a, b) -> float:
    (lo1, la1), (lo2, la2) = a, b
    p1, p2 = math.radians(la1), math.radians(la2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def resolve_places(places: list, log=None) -> dict:
    """{id: (lon, lat)} — Claude's own coordinates, corrected by the gazetteer when a named city / country / state is
    clearly somewhere else"""
    out, M = {}, None
    try:
        M = _maps()
    except Exception as e:                                       # noqa: BLE001 - Claude's coordinates then
        _log(log, f"places: gazetteer unavailable ({str(e)[:80]}), Claude's coordinates kept")
    for p in places or []:
        if not isinstance(p, dict) or not p.get("id"):
            continue
        pid, guess = str(p["id"]), None
        try:
            guess = (float(p["lon"]), float(p["lat"])) if p.get("lon") is not None and p.get("lat") is not None else None
        except (TypeError, ValueError):
            guess = None
        hit = None
        if M is not None and p.get("name"):
            try:
                t = M.resolve({k: p[k] for k in ("name", "type", "country", "lon", "lat") if p.get(k) is not None})
                lab = (t or {}).get("label") or ((t or {}).get("lon"), (t or {}).get("lat"))
                if lab and lab[0] is not None:
                    hit = (float(lab[0]), float(lab[1]))
            except Exception:                                    # noqa: BLE001
                hit = None
        typ = str(p.get("type") or "").lower()
        if guess and hit and typ in ("city", "town", "capital", "country", "state") and km_between(guess, hit) > 250:
            _log(log, f"place {pid} ({p.get('name')}): Claude said {guess}, the gazetteer {hit} - the gazetteer wins")
            out[pid] = hit
        elif guess:
            out[pid] = guess
        elif hit:
            out[pid] = hit
        else:
            _log(log, f"place {pid} ({p.get('name')}): not found, dropped")
    return out


def resolve_regions(plan: dict, used: set, log=None) -> tuple:
    """-> (specs {KEY: data.py region spec}, groups [{id, members, name}], labels {KEY: (lon, lat)})"""
    D, specs, labels = _data(), {}, {}
    g = D.gazetteer()
    for r in plan.get("regions") or []:
        if not isinstance(r, dict) or not r.get("id"):
            continue
        key = str(r["id"]).strip().upper()
        if r.get("name") and not D._country_id(key):
            spec = {"id": key, "name": r["name"], **{k: r[k] for k in ("type", "country", "geojson") if r.get(k)}}
        else:
            code = D._country_id(r.get("a3") or key) or D._country_id(r.get("name") or "")
            if not code:
                _log(log, f"region {key}: no such country, dropped")
                continue
            spec = {"id": key, "a3": code}
        specs[key] = spec
    groups = []
    for gr in plan.get("groups") or []:
        if isinstance(gr, dict) and gr.get("id") and gr.get("members"):
            mem = [str(m).strip().upper() for m in gr["members"]]
            for m in mem:
                if m not in specs and D._country_id(m):
                    specs[m] = {"id": m, "a3": D._country_id(m)}
            mem = [m for m in mem if m in specs]
            if mem:
                groups.append({"id": str(gr["id"]).strip().upper(), "members": mem, "name": gr.get("name") or gr["id"]})
    gids = {x["id"] for x in groups}
    for key in sorted(used):
        if key not in specs and key not in gids:
            code = D._country_id(key)
            if code:
                specs[key] = {"id": key, "a3": code}
    for key, spec in specs.items():
        rec = g["_by_id"].get(spec.get("a3") or "")
        if rec and rec.get("label") and not spec.get("name"):
            labels[key] = tuple(rec["label"])
            continue
        try:
            rr = D.resolve_region(spec)
            if rr["polys"]:
                labels[key] = tuple(D._centroid(rr["polys"]))
            else:
                _log(log, f"region {key}: no outline found")
        except Exception as e:                                   # noqa: BLE001
            _log(log, f"region {key}: {str(e)[:80]}")
    for gr in groups:
        pts = [labels[m] for m in gr["members"] if m in labels]
        if pts:
            labels[gr["id"]] = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    return {k: v for k, v in specs.items() if k in labels}, groups, labels


def resolve_anchors(x, places: dict, labels: dict, depth: int = 0):
    """nested {"place": id} / {"region": key} -> {lon, lat, ...the other keys}; None when it cannot be resolved"""
    if isinstance(x, list):
        out = [resolve_anchors(v, places, labels, depth + 1) for v in x]
        return None if any(r is None and v is not None for r, v in zip(out, x)) else out
    if not isinstance(x, dict):
        return x
    if depth > 0 and "lon" not in x and (isinstance(x.get("place"), str) or isinstance(x.get("region"), str)):
        key = x.get("place") if isinstance(x.get("place"), str) else str(x.get("region")).upper()
        ll = places.get(key) if isinstance(x.get("place"), str) else labels.get(key)
        if ll is None:
            return None
        rest = {k: v for k, v in x.items() if k not in ("place", "region")}
        return dict({"lon": round(ll[0], 4), "lat": round(ll[1], 4)}, **rest)
    out = {}
    for k, v in x.items():
        r = resolve_anchors(v, places, labels, depth + 1)
        if r is None and v is not None:
            return None
        out[k] = r
    return out


# ── validation: devices, their must-have fields, region keys, caps ──────────────────────────────────────────────────
REQ = {"tr_cloud_opener": [("to",)], "cam_hop": [("to",)], "tr_terrain_plunge": [("target",), ("at",)],
       "tr_timetravel_ring": [("at",)], "fill_flash_tint": [("target",)], "fill_flood_point": [("target",)],
       "fill_country_intro": [("target",)], "fill_focus_desat": [("focus",)], "fill_tile_wave": [("target",)],
       "fill": [("target",)], "fill_inside_zone_dim": [("path",)], "line_drawn_border": [("path",)],
       "line_rift": [("path",)], "depth_extrude": [("target",)], "depth_sink_fraction": [("target",)],
       "depth_arc_shadow": [("from", "to")], "depth_coin_stack": [("at",)],
       "icon_noun_stagger": [("icon", "region"), ("icon", "points"), ("icon", "at")], "icon_red_x": [("on",), ("at",)],
       "ghost_family": [("items",), ("icon", "at")], "rings_bursts": [("at",), ("ats",)],
       "pawn_people": [("at",), ("region",), ("points",)], "amb_sparkles": [("area",), ("at",), ("on",)],
       "text_slam_headline": [("text",)], "text_label_typeon": [("text", "at")], "text_pill": [("text",)],
       "text_handwriting": [("text",)], "text_numeral_3d": [("text",), ("count",)], "counter_jitter_year": [("to",)],
       "ledger_quill": [("write",), ("lines",)], "amb_vignette_mood": [("mood",)], "pin": [("at",)],
       "skinwipe": [("to",)]}
for _k in STICKER:
    REQ[_k] = [("icon", "at"), ("img", "at")]
for _k in CHAR:
    REQ[_k] = [("iso2", "at")]
GAP = {"text_slam_headline": 30.0, "tr_terrain_plunge": 40.0, "cam_dutch_roll": 1e9, "tr_cloud_opener": 1e9,
       "tr_crash_zoom_skin": 60.0, "text_why_card": 20.0}
TEXT_DEVICES = {"text_slam_headline", "text_label_typeon", "text_pill", "text_numeral_3d", "text_handwriting"}


def region_keys(b: dict) -> list:
    """the region keys a beat names (target / focus / region / path border)"""
    out = []
    for k in ("target", "focus"):
        v = b.get(k)
        if b.get("device") == "tr_terrain_plunge" or isinstance(v, dict) and "lon" in v:
            continue
        if isinstance(v, dict):
            v = v.get("a3") or v.get("id")
        for x in (v if isinstance(v, list) else [v]):
            if isinstance(x, str) and x.strip():
                out.append(x.strip().upper())
    if isinstance(b.get("region"), str) and b["region"].strip():
        out.append(b["region"].strip().upper())
    p = b.get("path")
    if isinstance(p, dict) and isinstance(p.get("border"), list):
        out += [str(x).strip().upper() for x in p["border"]]
    return out


def _upper_keys(b: dict) -> dict:
    """region keys written in upper case (the packs name them so)"""
    for k in ("target", "focus"):
        v = b.get(k)
        if isinstance(v, str):
            b[k] = v.strip().upper()
        elif isinstance(v, list) and all(isinstance(x, str) for x in v):
            b[k] = [x.strip().upper() for x in v]
    if isinstance(b.get("region"), str):
        b["region"] = b["region"].strip().upper()
    return b


def _has(b: dict, keys: tuple) -> bool:
    return all(b.get(k) not in (None, "", []) for k in keys)


def ensure_flag(iso2: str) -> bool:
    iso = re.sub(r"[^a-z\-]", "", str(iso2 or "").lower())
    if not iso:
        return False
    dst = FLAG_DIR / f"{iso}.svg"
    if dst.exists():
        return True
    for src in FLAG_SRC:
        if (src / f"{iso}.svg").exists():
            FLAG_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / f"{iso}.svg", dst)
            return True
    return False


def _icons_mod():
    import importlib.util
    if "terra_icons" in sys.modules:
        return sys.modules["terra_icons"]
    spec = importlib.util.spec_from_file_location("terra_icons", str(HERE / "icons.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["terra_icons"] = mod
    spec.loader.exec_module(mod)
    return mod


class Icons:
    """library slugs for every icon a beat names: in the library -> as is; declared in icons_new -> made with
    icons.ensure while the per-video cap lasts; else the closest library icon (icons.find); else None"""

    def __init__(self, plan: dict, cap: int = ICON_CAP, make: bool = True, log=None):
        self.idx, self.cap, self.make, self.log = icon_index(), cap, make, log
        self.new = {re.sub(r"[^a-z0-9_]", "_", str(x.get("slug") or "").lower()).strip("_"): str(x.get("desc") or "")
                    for x in plan.get("icons_new") or [] if isinstance(x, dict) and x.get("slug")}
        self.made, self.wanted, self.swapped, self.cost = [], [], {}, 0.0

    def __call__(self, slug):
        if not isinstance(slug, str) or not slug.strip():
            return None
        s = re.sub(r"[^a-z0-9_]", "_", slug.strip().lower()).strip("_")
        if s in self.idx or s == "silver":
            return s
        if s in self.swapped:
            return self.swapped[s]
        if s in self.new and s not in self.wanted:
            self.wanted.append(s)
        if s in self.new and self.make and len(self.made) < self.cap:
            try:
                _icons_mod().ensure(s, self.new[s] or s.replace("_", " "), log=lambda m: _log(self.log, m))
                self.idx = icon_index()
                if s in self.idx:
                    self.made.append(s)
                    self.cost += ICON_PRICE
                    _log(self.log, f"icon {s}: made (${ICON_PRICE:.3f})")
                    return s
            except Exception as e:                               # noqa: BLE001 - a library icon instead
                _log(self.log, f"icon {s}: could not be made ({str(e)[:100]})")
        try:
            hits = [h for h in _icons_mod().find(s.replace("_", " ") + " " + self.new.get(s, ""), limit=3)
                    if not h.startswith("char_")]
        except Exception:                                        # noqa: BLE001
            hits = []
        self.swapped[s] = hits[0] if hits else None
        _log(self.log, f"icon {s}: not in the library -> {self.swapped[s] or 'dropped'}")
        return self.swapped[s]


def _fix_icons(b: dict, icons) -> bool:
    """every icon field of a beat -> a library slug; False when the beat is left without its icon"""
    dev = b["device"]
    if dev in STICKER:
        if b.get("icon"):
            b["icon"] = icons(b["icon"])
            if not b["icon"]:
                b.pop("icon")
        return bool(b.get("icon") or b.get("img"))
    if dev == "icon_noun_stagger":
        v = b.get("icon")
        got = [icons(x) for x in (v if isinstance(v, list) else [v])]
        got = [x for x in got if x]
        b["icon"] = got if isinstance(v, list) else (got[0] if got else None)
        return bool(got)
    if dev == "ghost_family":
        items = []
        for it in b.get("items") or []:
            if isinstance(it, dict) and icons(it.get("icon")):
                items.append(dict(it, icon=icons(it.get("icon"))))
        if b.get("items") is not None:
            b["items"] = items
        if b.get("icon"):
            b["icon"] = icons(b["icon"])
        if isinstance(b.get("swap"), dict) and b["swap"].get("icon"):
            got = icons(b["swap"]["icon"])
            if got:
                b["swap"]["icon"] = got
            else:
                b.pop("swap")
        return bool(items or b.get("icon"))
    if dev == "depth_arc_shadow" and isinstance(b.get("head"), dict) and b["head"].get("icon"):
        b["head"]["icon"] = icons(b["head"]["icon"])
        if not b["head"]["icon"]:
            b["head"] = "dot"
    if dev == "line_drawn_border" and isinstance(b.get("tool"), str) and not b["tool"].endswith(".png"):
        b["tool"] = icons(b["tool"]) or ("hand_pencil" if "hand_pencil" in icons.idx else None)
    if dev == "hud_inventory" and b.get("subject"):
        b["subject"] = icons(b["subject"]) or "silver"
    return True


def clean_beats(plan: dict, words: list, total: float, places: dict, labels: dict, specs: dict, groups: list,
                icons, log=None) -> tuple:
    """-> (renderable beats sorted by t, [why each dropped beat went])"""
    names, gids = device_names(), {g["id"] for g in groups}
    known, dropped, out, last = set(specs) | gids, [], [], {}

    def drop(b, why):
        dropped.append({"t": b.get("t"), "device": b.get("device"), "why": why})

    for b0 in plan.get("beats") or []:
        if not isinstance(b0, dict):
            continue
        b = resolve_times(b0, words)
        dev = re.sub(r"[^a-z0-9_]", "", str(b.get("device") or ""))
        b["device"] = dev
        if dev not in names:
            drop(b, "unknown device")
            continue
        r = resolve_anchors(b, places, labels)
        if r is None:
            drop(b, "a place or region it stands on is unknown")
            continue
        b = _upper_keys(r)
        try:
            b["t"] = round(min(max(0.0, float(b["t"])), max(0.0, total - 0.05)), 3)
        except (KeyError, TypeError, ValueError):
            drop(b, "no time")
            continue
        for k in ("until", "exit"):
            if isinstance(b.get(k), (int, float)) and not isinstance(b.get(k), bool):
                b[k] = round(min(max(b["t"] + 0.05, float(b[k])), total + 0.5), 3)
            elif isinstance(b.get(k), str) and b[k] not in ("fade", "slide", "sink", "shrink", "flick", "cut"):
                b.pop(k)                                         # an unresolved reference: the device's default exit
        if dev == "cut" and b["t"] > 0.1:
            b["device"] = dev = "cam_reposition"                 # law 1: no hard cuts after the first frame
        if dev in REQ and not any(_has(b, ks) for ks in REQ[dev]):
            drop(b, "missing " + " / ".join("+".join(ks) for ks in REQ[dev]))
            continue
        if dev == "fill_focus_desat" and isinstance(b.get("focus"), list):
            b["focus"] = [k for k in b["focus"] if k in known] or None
            if not b["focus"]:
                drop(b, "no known focus region")
                continue
        bad = [k for k in region_keys(b) if k not in known]
        if bad:
            drop(b, f"unknown region {bad}")
            continue
        if dev in TEXT_DEVICES and isinstance(b.get("text"), str) and len(b["text"].split()) > 6:
            _log(log, f"text cut to 6 words: {b['text']!r}")
            b["text"] = " ".join(b["text"].split()[:6])
        if not _fix_icons(b, icons):
            drop(b, "no icon")
            continue
        if dev in CHAR and not ensure_flag(b.get("iso2")):
            drop(b, f"no flag for {b.get('iso2')!r}")
            continue
        if dev == "text_label_typeon" and b.get("flag") and not ensure_flag(b["flag"]):
            b.pop("flag")
        if dev in GAP and dev in last and b["t"] - last[dev] < GAP[dev]:
            drop(b, f"another {dev} only {b['t'] - last[dev]:.1f} s earlier")
            continue
        if dev in GAP:
            last[dev] = b["t"]
        out.append(b)
    out.sort(key=lambda x: x["t"])
    # one camera entry at a time: two moves starting within 0.25 s fight (the later one wins in the engine and the
    # earlier is wasted) - keep the transition, else the bigger move
    rank = lambda d: (3 if d.startswith("tr_") else 2 if d in ("cam_hop", "cam_whip", "cam_big_pullback", "cam_dutch_roll")
                      else 1)
    keep, last_cam = [], None
    for b in out:
        if _moves_camera(b) and last_cam is not None and b["t"] - last_cam["t"] < 0.25:
            if rank(b["device"]) > rank(last_cam["device"]):
                keep.remove(last_cam)
                drop(last_cam, f"two camera moves at once ({b['device']} kept)")
            else:
                drop(b, f"two camera moves at once ({last_cam['device']} kept)")
                continue
        if _moves_camera(b):
            last_cam = b
        keep.append(b)
    return stage_rules(keep, log), dropped


def _end(b: dict, total: float = 1e9) -> float:
    for k in ("until", "exit"):
        if isinstance(b.get(k), (int, float)) and not isinstance(b.get(k), bool):
            return float(b[k])
    return total


def stage_rules(beats: list, log=None) -> list:
    """reference rules Claude sometimes misses, fixed in place: the HUD is hidden in the cold open (it arrives with
    the first WHY card); a flag character never stands on the label of its country (it steps 190 px aside)"""
    why = next((b["t"] for b in beats if b["device"] == "text_why_card"), None)
    for b in beats:
        if b["device"] == "hud_inventory" and why is not None and b["t"] < why:
            sh = round(why + 1.0 - b["t"], 3)
            for k in ("q", "subject_t"):
                if isinstance(b.get(k), (int, float)):
                    b[k] = round(b[k] + sh, 3)
            b["pulses"] = [round(x + sh, 3) for x in b.get("pulses") or [] if isinstance(x, (int, float))]
            b["t"] = round(b["t"] + sh, 3)
            _log(log, f"HUD moved to {b['t']} s (after the first WHY card, never in the cold open)")
    labels = [b for b in beats if b["device"] == "text_label_typeon" and isinstance(b.get("at"), dict)
              and "lon" in b["at"]]
    for c in beats:
        at = c.get("at")
        if c["device"] not in CHAR or not isinstance(at, dict) or "lon" not in at or at.get("dx"):
            continue
        for L in labels:
            if (abs(L["at"]["lon"] - at["lon"]) < 0.35 and abs(L["at"]["lat"] - at["lat"]) < 0.35
                    and L["t"] < _end(c) and c["t"] < _end(L)):
                at["dx"] = 190
                _log(log, f"{c['device']} {c.get('iso2')} at {c['t']} s steps 190 px off the {L.get('text')!r} label")
                break
    return sorted(beats, key=lambda x: x["t"])


def first_camera(beats: list, places: dict, labels: dict, log=None) -> list:
    """the film must open on a full camera framing at t = 0 (tr_cloud_opener)"""
    cams = [b for b in beats if b["device"] in CAMERA]
    c0 = cams[0] if cams else None
    to = (c0 or {}).get("to") if isinstance((c0 or {}).get("to"), dict) else {}
    if c0 is not None and c0["t"] <= 0.05 and to.get("lon") is not None and to.get("lat") is not None:
        to.setdefault("span_km", 2400)
        c0["to"] = to
        return beats
    ll = (to.get("lon"), to.get("lat")) if to.get("lon") is not None else \
        next(iter(places.values()), None) or next(iter(labels.values()), (0.0, 20.0))
    _log(log, "the plan did not open on a full framing at 0 s: a cloud opener is added")
    return [{"t": 0.0, "device": "tr_cloud_opener",
             "to": {"lon": round(ll[0], 4), "lat": round(ll[1], 4), "span_km": float(to.get("span_km") or 2400),
                    "roll": -6}}] + beats


# ── the camera, simulated: which stage pack covers which framing ────────────────────────────────────────────────────
def _moves_camera(b: dict) -> bool:
    d = b["device"]
    if d not in CAMERA:
        return False
    if d == "tr_timetravel_ring":
        return b.get("pull") is not False
    if d == "tr_flash_wash":
        return bool(b.get("to") or b.get("zoom") or b.get("pan"))
    return True


def _shift_km(lon: float, lat: float, east: float, north: float) -> tuple:
    lat2 = max(-84.0, min(84.0, lat + north / 110.57))
    return ((lon + east / (111.32 * max(0.15, math.cos(math.radians(lat2)))) + 540) % 360 - 180, lat2)


def _resolve_to(a: dict, e: dict) -> dict:
    """camera.js Rig.resolveTo in Python (lon, lat, span_km, roll)"""
    to, b = e.get("to") if isinstance(e.get("to"), dict) else {}, dict(a)
    for k in ("lon", "lat", "span_km"):
        if to.get(k) is not None:
            b[k] = float(to[k])
    if to.get("roll", to.get("bearing")) is not None:
        b["roll"] = float(to.get("roll", to.get("bearing")))
    pan = e.get("pan")
    if isinstance(pan, list) and len(pan) == 2:
        r, fx, fy = math.radians(b["roll"]), float(pan[0] or 0), float(pan[1] or 0)
        b["lon"], b["lat"] = _shift_km(b["lon"], b["lat"], (math.cos(r) * fx + math.sin(r) * fy) * a["span_km"],
                                       (-math.sin(r) * fx + math.cos(r) * fy) * a["span_km"])
    zoom = e.get("zoom") if e.get("zoom") else (ZOOM0.get(e["device"]) if to.get("span_km") is None else None)
    if zoom:
        b["span_km"] = b["span_km"] / max(0.02, float(zoom))
    rb = e.get("roll_by") if e.get("roll_by") is not None else (
        ROLL0.get(e["device"]) if to.get("roll", to.get("bearing")) is None else None)
    if rb:
        b["roll"] += float(rb)
    return b



SPAN_MIN = float(os.environ.get("TERRA_SPAN_MIN", "300"))       # km: the closest a normal camera move may frame
SPAN_MAX = float(os.environ.get("TERRA_SPAN_MAX", "30000"))


def clamp_spans(beats: list, lo: float = SPAN_MIN, hi: float = SPAN_MAX, log=None) -> list:
    """The director chains RELATIVE zooms part after part without knowing the absolute span; over a 10-minute film
    the zoom-ins won and the camera ended 3-9 km above the ground (10-12, FoN Texas: 79 of 191 moves under 100 km,
    whole minutes of flat colour). Every move keeps its relative intent (in / out by the factor Claude asked for),
    but the absolute span is re-anchored into [lo, hi]. Plunges (their own dive) and punch kicks (additive) are left."""
    s_dir = s_cam = None                # the director's own (drifting) span / the span the engine will now have
    n = 0
    for b in beats:
        if not _moves_camera(b) or b["device"] in ("tr_terrain_plunge", "cam_punch_kick"):
            continue
        to = b.get("to") if isinstance(b.get("to"), dict) else None
        if s_dir is None:
            s_dir = float((to or {}).get("span_km", 2400))
            s_cam = min(hi, max(lo, s_dir))
            if to is not None and to.get("span_km") is not None:
                to["span_km"] = round(s_cam, 1)
            continue
        want = _resolve_to({"lon": 0.0, "lat": 0.0, "span_km": s_dir, "roll": 0.0}, b)["span_km"]
        new = min(hi, max(lo, s_cam * want / max(1e-6, s_dir)))
        if abs(new - s_cam * want / max(1e-6, s_dir)) > 0.5:
            n += 1
        if to is not None and to.get("span_km") is not None:
            to["span_km"] = round(new, 1)
        else:
            b["zoom"] = round(s_cam / new, 5)
        s_dir, s_cam = want, new
    _log(log, f"director: camera spans re-anchored - {n} moves kept within {lo:.0f}-{hi:.0f} km")
    return beats

def framings(beats: list) -> list:
    """[{beat, t, frames: [(lon, lat, span_km)], plunge: (lon, lat) | None}] for every camera entry"""
    out, s = [], None
    for b in beats:
        if not _moves_camera(b):
            continue
        if s is None:
            to = b.get("to") or {}
            s = {"lon": float(to.get("lon", 0)), "lat": float(to.get("lat", 20)),
                 "span_km": float(to.get("span_km", 2400)), "roll": float(to.get("roll", 0))}
        a = dict(s)
        if b["device"] == "tr_terrain_plunge":
            if b.get("zoom") and a["span_km"] / float(b["zoom"]) < 90:
                b.pop("zoom")                      # README default x22 from a 900 km view = 41 km: too close (ref 120 km)
            T = b.get("target") or b.get("at") or {}
            out.append({"beat": b, "t": b["t"], "frames": [(a["lon"], a["lat"], a["span_km"])],
                        "plunge": (float(T.get("lon", a["lon"])), float(T.get("lat", a["lat"])))})
            continue
        z = _resolve_to(a, b)
        fr = [(a["lon"], a["lat"], a["span_km"]), (z["lon"], z["lat"], z["span_km"])]
        if b["device"] == "cam_hop":
            d = km_between((a["lon"], a["lat"]), (z["lon"], z["lat"]))
            fr.append(((a["lon"] + z["lon"]) / 2, (a["lat"] + z["lat"]) / 2,
                       max(a["span_km"] / float(b.get("out") or 0.8), z["span_km"], d / 0.6)))
        out.append({"beat": b, "t": b["t"], "frames": fr, "plunge": None})
        s = z
    return out


def _cover(lon: float, lat: float, span: float, margin: float = 1.12) -> list:
    """lon/lat box that holds a 16:9 frame `span` km wide rolled up to 25 deg (+ drift), [w, s, e, n]"""
    hx, hy = 0.572 * span * margin, 0.467 * span * margin
    w, s = _shift_km(lon, lat, -hx, -hy)
    e, n = _shift_km(lon, lat, hx, hy)
    if e < w:
        e += 360
    return [w, s, e, n]


def _union(a: list, b: list) -> list:
    if a is None:
        return list(b)
    w, e = a[0], a[2]
    bw, be = b[0], b[2]
    while bw - w > 180:
        bw, be = bw - 360, be - 360
    while w - bw > 180:
        bw, be = bw + 360, be + 360
    return [min(w, bw), min(a[1], b[1]), max(e, be), max(a[3], b[3])]


def _box_km(box: list) -> float:
    """the longest side of a lon/lat box in km (east-west measured at its latitude nearest the equator)"""
    lat = min(abs(box[1]), abs(box[3])) if box[1] * box[3] > 0 else 0.0
    return max((box[2] - box[0]) * 111.32 * math.cos(math.radians(min(lat, 80))), (box[3] - box[1]) * 110.57)


def stages(frs: list, world_km: float = 24000.0, soft: float = STAGE_SOFT, cap_km: float = 22000.0) -> list:
    """camera entries grouped into stage packs -> [{box, fine, entries: [index]}]; box None = the world pack is enough.
    An entry is placed by the framing it RESTS on (its end; a plunge's start); the framings it passes through are
    covered too while the pack stays sharp enough for the resting one (fast moves are blurred anyway)."""
    groups, cur = [], None
    for i, f in enumerate(frs):
        fr = f["frames"]
        rest = _rest(f)
        if rest[2] >= world_km:
            groups.append({"box": None, "fine": None, "entries": [i]})
            cur = None
            continue
        fine = rest[2] / 1920.0
        box = _cover(*rest)
        for x in fr:
            if x is not rest and x[2] < world_km:
                u = _union(box, _cover(*x))
                if _box_km(u) / 4096.0 <= soft * fine and _box_km(u) <= cap_km:
                    box = u
        if cur is not None:
            u = _union(cur["box"], box)
            if _box_km(u) / 4096.0 <= soft * min(cur["fine"], fine) and _box_km(u) <= cap_km:
                cur["box"], cur["fine"] = u, min(cur["fine"], fine)
                cur["entries"].append(i)
                continue
        cur = {"box": box, "fine": fine, "entries": [i]}
        groups.append(cur)
    return groups


def _snap(box: list, step: float = 0.25) -> list:
    w, s, e, n = box
    w, e = math.floor(w / step) * step, math.ceil(e / step) * step
    s, n = max(-84.0, math.floor(s / step) * step), min(84.0, math.ceil(n / step) * step)
    if e - w >= 359:
        w, e = -180.0, 180.0
    return [round((w + 540) % 360 - 180, 4), round(s, 4), round((e + 540) % 360 - 180, 4) if e - w < 359 else 180.0,
            round(n, 4)]


def build_pack(box: list, fine_km: float, specs: dict, groups: list, log=None, dry: bool = False):
    """one stage pack (cached by box + regions in ~/.frontier/terra/packs) -> its folder"""
    box = _snap(box)
    regions = [specs[k] for k in sorted(specs)]
    grp = [{"id": g["id"], "members": g["members"], "name": g.get("name") or g["id"]} for g in groups]
    km = _box_km(box)
    px = int(max(1024, min(4096, math.ceil(km / max(0.05, fine_km)))))
    key = hashlib.sha1(json.dumps([VERSION, box, px, regions, grp], sort_keys=True).encode()).hexdigest()[:10]
    out = PACKS / f"{box[0]:.2f}_{box[1]:.2f}_{box[2]:.2f}_{box[3]:.2f}_{key}"
    if (out / "manifest.json").exists() or dry:
        return out
    t0 = time.time()
    _log(log, f"stage pack {box} at {px} px ({km:.0f} km wide) - DEM + land + regions...")
    D = _data()
    PACKS.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + f".part{os.getpid()}")     # built aside, then renamed: two jobs never share a half pack
    D.stage_pack(box, tmp, max_px=px, regions=regions, groups=grp, log=lambda *a: None)
    try:
        os.rename(tmp, out)
    except OSError:                                            # another runner finished the same pack first
        shutil.rmtree(tmp, ignore_errors=True)
    _log(log, f"stage pack ready in {time.time() - t0:.0f} s -> {out.name}")
    return out


def _rest(f: dict) -> tuple:
    fr = f["frames"]
    return fr[0] if f.get("plunge") or len(fr) == 1 else fr[1]


def attach_packs(beats: list, specs: dict, groups: list, log=None, dry: bool = False) -> dict:
    """packs on the camera entries -> {"world": dir, "stage0": dir|None, "packs": [...]}.
    STAGE = coverage: one pack per location that holds every framing there (soft up to STAGE_SOFT x the screen).
    DETAIL = sharpness: where an entry rests much closer than its stage can show, a detail pack about as sharp as the
    screen (neighbouring close framings share one); every terrain plunge gets one around its target."""
    frs = framings(beats)
    grs = stages(frs, soft=STAGE_SOFT)
    info = {"world": str(CACHE / "world"), "stage0": None, "packs": []}
    if not dry:
        _data().world_pack(log=lambda *a: None)
    built = {}

    def pack(box, fine, kind):
        k = json.dumps([_snap(box), kind])
        if k not in built:
            built[k] = str(build_pack(box, fine, specs, groups, log=log, dry=dry))
            info["packs"].append({"dir": built[k], "box": _snap(box), "kind": kind})
        return built[k]

    for g in grs:
        st = pack(g["box"], g["fine"], "stage") if g["box"] is not None else None
        st_res = _box_km(_snap(g["box"])) / 4096.0 if g["box"] is not None else None
        for i in g["entries"]:
            f, b = frs[i], frs[i]["beat"]
            b["stage"] = st
            if i == 0:
                info["stage0"] = st
            b["detail"] = None
            if f["plunge"]:
                lo, la = f["plunge"]
                span3d = float(b.get("span_km") or (f["frames"][0][2] / float(b["zoom"]) if b.get("zoom") else 120.0))
                h = max(330.0, 2.5 * span3d)
                w_, s_ = _shift_km(lo, la, -h, -h)
                e_, n_ = _shift_km(lo, la, h, h)
                b["detail"] = pack([w_, s_, e_, n_], span3d / 1920.0, "detail")
                continue
            r = _rest(f)
            fine = r[2] / 1920.0
            if st_res is None or st_res <= DETAIL_AT * fine:
                continue
            box = _cover(*r)
            for d in g.get("details") or []:                       # any close framing of this stage it can share
                u = _union(d["box"], box)
                if _box_km(u) / 4096.0 <= 1.4 * min(d["fine"], fine):
                    d["box"], d["fine"] = u, min(d["fine"], fine)
                    d["beats"].append(b)
                    break
            else:
                g.setdefault("details", []).append({"box": box, "fine": fine, "beats": [b]})
        for d in g.get("details") or []:
            path = pack(d["box"], d["fine"], "detail")
            for b in d["beats"]:
                b["detail"] = path
    return info


def prune_packs(keep: set, max_gb: float = None, log=None) -> None:
    """the pack cache stays under TERRA_PACKS_GB (default 4 GB): the least recently used packs go first, never one this
    film uses (a 4096 px pack is ~25 MB; the disk filling up has crashed this Mac before)"""
    cap = float(max_gb if max_gb is not None else os.environ.get("TERRA_PACKS_GB", "4")) * 1e9
    rows = []
    for d in PACKS.glob("*_*"):
        m = d / "manifest.json"
        if d.is_dir() and m.exists() and re.fullmatch(r"-?[\d.]+_-?[\d.]+_-?[\d.]+_-?[\d.]+_[0-9a-f]{10}", d.name):
            rows.append((m.stat().st_mtime, sum(f.stat().st_size for f in d.iterdir() if f.is_file()), d))
    total = sum(r[1] for r in rows)
    for _mt, size, d in sorted(rows):
        if total <= cap:
            break
        if str(d) in keep:
            continue
        shutil.rmtree(d, ignore_errors=True)
        total -= size
        _log(log, f"pack cache: {d.name} removed (least recently used)")


def stats(beats: list, total: float) -> dict:
    """density numbers to compare with the reference (STYLE_BIBLE §16) and the hand-made storyboard (§S)"""
    amb = {"amb_clouds", "amb_sparkles", "fill_focus_desat", "cam_idle_drift", "fx_paper", "amb_vignette_mood"}
    big = {"tr_cloud_opener", "tr_crash_zoom_skin", "tr_terrain_plunge", "tr_timetravel_ring", "tr_flash_wash",
           "cam_whip", "cam_hop", "cam_big_pullback", "depth_extrude", "depth_sink_fraction", "cam_dutch_roll"}
    vis = [b for b in beats if b["device"] not in amb and not _moves_camera(b)]
    cams = [b for b in beats if _moves_camera(b)]
    n10 = max(1.0, total / 10.0)
    gaps = [round(b["t"] - a["t"], 2) for a, b in zip(vis, vis[1:])]
    first32 = sorted({b["device"] for b in beats if b["t"] < 32 and b["device"] in big | CHAR | {"text_slam_headline"}})
    used = {}
    for b in beats:
        used[b["device"]] = used.get(b["device"], 0) + 1
    return {"beats": len(beats), "visual_actions": len(vis), "visual_per_10s": round(len(vis) / n10, 1),
            "camera_moves": len(cams), "camera_every_s": round(total / max(1, len(cams)), 1),
            "big_transitions": sum(1 for b in beats if b["device"] in big),
            "longest_gap_s": max(gaps) if gaps else None, "first_32s_tricks": first32, "devices": used}


# ── the whole step ──────────────────────────────────────────────────────────────────────────────────────────────────
FONTS = [("Montserrat", "Montserrat-Black.ttf", 900), ("Montserrat", "Montserrat-ExtraBold.ttf", 800),
         ("Caveat", "Caveat.ttf", "400 700"), ("Oswald", "Oswald-Bold.ttf", 700), ("Cinzel", "Cinzel.ttf", "400 900")]


def _anchor_regions(x, out: set, depth: int = 0) -> set:
    if isinstance(x, dict):
        if depth > 0 and isinstance(x.get("region"), str) and "lon" not in x:
            out.add(x["region"].strip().upper())
        for v in x.values():
            _anchor_regions(v, out, depth + 1)
    elif isinstance(x, list):
        for v in x:
            _anchor_regions(v, out, depth + 1)
    return out


def plan(engine, workdir, words, title: str, total: float = None, cfg: dict = None, log=None, force: bool = False,
         make_icons: bool = True, packs: bool = True) -> dict:
    """narration + title -> the TERRA timeline (workdir/timeline.json). Claude's plan is cached by the narration, the
    title and the prompt (workdir/plan.json): a re-run only re-resolves it."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    cfg = dict(cfg or {})
    words = words if isinstance(words, list) and words and isinstance(words[0], tuple) else load_words(words)
    if not words:
        raise RuntimeError("no narration words")
    total = float(total or words[-1][2] + 1.0)
    sents = sentences(words)
    lang, model = str(cfg.get("language") or "English"), str(cfg.get("model") or MODEL)
    parts = parts_of(sents, float(cfg.get("part_s") or PART_S))
    probe = build_prompt(title, lang, words, sents, parts[0], len(parts), 0, "", cfg.get("extra") or "")
    key = hashlib.sha1(json.dumps([VERSION, title, lang, model, cfg.get("model_body") or "",
                                   [(w, round(a, 2)) for w, a, _ in words],
                                   hashlib.sha1(probe.encode()).hexdigest()]).encode()).hexdigest()[:12]
    pf = workdir / "plan.json"
    P = None
    if pf.exists() and not force:
        try:
            d = json.loads(pf.read_text(encoding="utf-8"))
            # TERRA_PLAN_REUSE=1: keep the stored plan even when the key moved. The key hashes the whole prompt, and the
            # prompt lists the icon library - the icons this very plan made change it, so a plain re-resolve (new
            # region outlines, a pack fix) re-planned the film from scratch (10-12: +50 min of Opus).
            P = d["plan"] if (d.get("key") == key or os.environ.get("TERRA_PLAN_REUSE") == "1") else None
            if P is not None:
                _log(log, f"director: plan cached ({len(P.get('beats') or [])} beats)")
        except (OSError, ValueError, KeyError):
            P = None
    if P is None:
        usage, P, t0 = {}, {}, time.time()
        for k, part in enumerate(parts):
            so = so_far(P, words, sents[part[0]][2]) if P else ""
            prompt = build_prompt(title, lang, words, sents, part, len(parts), k, so, cfg.get("extra") or "")
            (workdir / f"prompt_{k}.txt").write_text(prompt, encoding="utf-8")
            secs = sents[part[1]][3] - sents[part[0]][2]
            _log(log, f"director: Claude directs part {k + 1}/{len(parts)} ({secs:.0f} s of narration, "
                      f"{model if k == 0 else cfg.get('model_body') or model})...")
            # Opus 5.5 thinks adaptively even when thinking is "disabled", out of the same max_tokens: a 15k budget came
            # back as "no text in stream" (dry run 10 Oct) - room for the thinking AND ~250 tokens per narration second
            m = model if k == 0 else str(cfg.get("model_body") or model)     # the hook gets the best director
            got = ask(engine, prompt, m, int(min(64000, 24000 + 500 * secs)), log=log, usage=usage)
            P = merge(P, got)
        usage["s"] = round(time.time() - t0, 1)
        pf.write_text(json.dumps({"key": key, "plan": P, "usage": usage}, indent=1, ensure_ascii=False), encoding="utf-8")
    return resolve_plan(P, words, title, total, workdir, cfg, log=log, make_icons=make_icons, packs=packs)


def resolve_plan(P: dict, words: list, title: str, total: float, workdir, cfg: dict = None, log=None,
                 make_icons: bool = True, packs: bool = True) -> dict:
    """Claude's plan -> the renderable timeline (workdir/timeline.json): no Claude call (re-run it after a fix)"""
    workdir, cfg = Path(workdir), dict(cfg or {})
    model = str(cfg.get("model") or MODEL)
    places = resolve_places(P.get("places"), log)
    used = set()
    for b in P.get("beats") or []:
        if isinstance(b, dict):
            used.update(region_keys(_upper_keys(dict(b))))
            _anchor_regions(b, used)
    specs, groups, labels = resolve_regions(P, used, log)
    icons = Icons(P, cap=int(cfg.get("icons", ICON_CAP)), make=make_icons, log=log)
    beats, dropped = clean_beats(P, words, total, places, labels, specs, groups, icons, log)
    beats = first_camera(beats, places, labels, log)
    beats = clamp_spans(beats, log=log)
    if not any(b["device"] == "hud_inventory" for b in beats) and P.get("hud_subject"):
        _log(log, "director: no HUD in the plan (fine for a short film)")
    for d in dropped:
        _log(log, f"dropped {d['device']} at {d['t']}: {d['why']}")
    pk = attach_packs(beats, specs, groups, log=log, dry=not packs)
    if packs:
        for p_ in pk["packs"]:
            m_ = Path(p_["dir"]) / "manifest.json"
            if m_.exists():
                os.utime(m_, None)                                 # used now: last to be pruned
        prune_packs({p_["dir"] for p_ in pk["packs"]}, log=log)
    skin = P.get("world_skin") if P.get("world_skin") in ("colour", "sepia") else "colour"
    tl = {"fps": FPS, "duration": round(total, 3),
          "seed": int(hashlib.sha1(title.encode()).hexdigest()[:6], 16) % 99991,
          "world": dict({"skin": skin, "pack": pk["world"]}, **({"stage": pk["stage0"]} if pk["stage0"] else {})),
          "fonts": [{"family": f, "src": str(FONT_DIR / fn), "weight": w} for f, fn, w in FONTS if (FONT_DIR / fn).exists()],
          "terra_assets": str(HERE / "assets"), "beats": beats,
          "director": {"version": VERSION, "title": title, "model": model, "teams": P.get("teams"),
                       "regions": specs, "groups": groups, "places": places, "dropped": dropped,
                       "icons_made": icons.made, "icons_cost_usd": round(icons.cost, 3), "icons_swapped": icons.swapped,
                       "icons_wanted": icons.wanted, "packs": pk["packs"], "stats": stats(beats, total)}}
    (workdir / "timeline.json").write_text(json.dumps(tl, indent=1, ensure_ascii=False), encoding="utf-8")
    st = tl["director"]["stats"]
    _log(log, f"director: {st['beats']} beats, {st['visual_per_10s']} visual actions / 10 s, a camera move every "
              f"{st['camera_every_s']} s, {st['big_transitions']} big transitions, {len(dropped)} dropped, "
              f"{len(pk['packs'])} packs, {len(icons.made)} new icons (${icons.cost:.3f})")
    return tl


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="TERRA director")
    sub = ap.add_subparsers(dest="cmd")
    d = sub.add_parser("dryrun", help="words file + title -> timeline JSON (Claude + resolve + packs, no render)")
    d.add_argument("words"); d.add_argument("title"); d.add_argument("out")
    d.add_argument("--total", type=float); d.add_argument("--model"); d.add_argument("--force", action="store_true")
    d.add_argument("--no-packs", action="store_true"); d.add_argument("--icons", type=int, default=0,
                                                                         help="new icons it may make (default 0)")
    d.add_argument("--part-s", type=float); d.add_argument("--language", default="English")
    a = ap.parse_args(argv)
    if a.cmd != "dryrun":
        ap.print_help()
        return 1
    out = Path(a.out).resolve()
    work = out.parent / f"{out.stem}_work"
    say = lambda m: print(m, flush=True)                          # noqa: E731
    tl = plan(load_engine(), work, a.words, a.title, total=a.total, log=say, force=a.force,
              cfg={"model": a.model, "icons": a.icons, "part_s": a.part_s, "language": a.language},
              make_icons=a.icons > 0, packs=not a.no_packs)
    out.write_text(json.dumps(tl, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(tl["director"]["stats"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
