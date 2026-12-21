#!/usr/bin/env python3
"""director.py — the edit plan of a Documentary video.

The tools each used to read the narration on their own and grab moments: the maps module its places,
the photo module its people, the graphics their numbers. Each chose well, but nobody edited — the
same strong moment was claimed three times, the opening stayed plain, and a date graphic landed
twenty seconds after the date was said.

Now one director reads the whole narration and decides, sentence by sentence, what the viewer sees
on top of the real footage, and hands every tool exactly its moments:

    map         an animated map of a place that matters             (maps.py; a satellite dive: satzoom.py)
    spotlight   a real photo of a real person, place or moment       (photofx.py)
    object      a real product or thing, cut out and flying in       (photofx.py)
    headline    the real article behind a claim, highlighted         (headlines.py)
    graphic     dateline, number, chart, timeline, quote, pivot, question (docgfx.py)
    vox         a moment told as paper collage                        (vox.py)
    text        a label over the footage: a name, a place, a date, a number, a key phrase

The edit follows how documentaries hold attention: the first minute is the hook — every sentence gets
something, a map, a real photo, a date on the date — and after it the video breathes: real footage
carries it, with a collage scene about once a minute, real photos often, a graphic or a map when the
story turns, and text labels on the footage.

Every tool keeps its own renderer and its own checks; the director only decides where each one is used.
The plan is director.json in the video's folder, with the moments each tool received.
"""

import contextlib
import hashlib
import json
import math
import os
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
_LOCKS: dict = {}
_LOCKS_GUARD = threading.Lock()
_FAILED: dict = {}      # job -> [[lo, hi], ...] stretches of the draft being made that did not parse
INTRO_S = 60.0          # the hook (a channel sets its own with pacing.hook_s)
CHUNK_S = 150.0         # the rest is directed in stretches of this length, side by side

TOOLS = {
    "map": """- map — an animated map of a place that matters (7 s):
  {"tool": "map", "cue": 3, "words": "Arlington Heights, Illinois", "shot": "pin",
   "places": [{"name": "Arlington Heights", "names": ["Arlington Heights"], "label": "Arlington Heights", "type": "town",
               "country": "United States", "lat": 42.09, "lon": -87.98}],
   "title": "Arlington Heights", "subtitle": "a Chicago suburb, September 1982", "icon": ""}
  An exact place — a building, a palace, a base, a camp, a facility, a square — is a zoom, a dive from space
  onto it on satellite imagery (7 s; it starts three seconds before its words):
  {"tool": "map", "cue": 9, "words": "the Pentagon", "shot": "zoom",
   "places": [{"name": "The Pentagon", "names": ["The Pentagon"], "label": "The Pentagon", "type": "building",
               "city": "Arlington", "country": "United States", "lat": 38.8719, "lon": -77.0563}],
   "title": "The Pentagon", "subtitle": "the US Department of Defense", "icon": ""}
  Three more satellite shots (8 s each): "range" (rings of reach on a globe), "then_now" (a place before and after
  a change) and "night" (a region's real lights at night):
  {"tool": "map", "cue": 20, "words": "4,500 kilometres", "shot": "range", "places": [{"name": "Pyongyang",
   "label": "Pyongyang", "type": "city", "country": "North Korea", "lat": 39.04, "lon": 125.76}], "rings_km": [4500],
   "targets": [{"name": "Guam", "label": "Guam", "lat": 13.44, "lon": 144.79, "arc": true}], "title": "Hwasong-12",
   "subtitle": "a range of 4,500 km"}
  Map field rules:
[INSERT MAP RULES HERE]
""",
    "spotlight": """- spotlight — a real photo of a real public person, place or documented event, camera pushing in (5 s):
  {"tool": "spotlight", "cue": 12, "words": "James Burke", "subject": "James Burke", "query": "James Burke Johnson & Johnson CEO 1982"}
  Public figures, famous places and documented events — and anyone the news has photographed as part of this story:
  a celebrity's partner or rumoured partner, an influencer, a model. When the story is about someone's relationships,
  EVERY partner the narration names gets their photo on the words that name them (put the subject's name and the
  person's name in "query" so the news photo is found). NEVER a private person (a victim, a witness, a relative, an
  ordinary employee, a child) — no public photo of them exists; give them a "name" text label instead.
""",
    "matchcut": """- matchcut — a match cut: 6 to 10 REAL photographs of the main person cut fast, every face landing on the same
  spot of the screen at the same size, a white flash and a camera shutter on every cut, the last photo held (4.6 s). The
  most electric way this channel introduces its main person — ONCE per video, on the first time the main subject is
  named (right after the opening montage when there is one):
  {"tool": "matchcut", "cue": 2, "words": "Bob Love", "subject": "Bob Love", "query": "Bob Love Chicago Bulls forward 1970s", "n": 10}
  Real photographs of a public person only; never a private person, never twice.
""",
    # look.photofx.matchcut_mode "landmark" (STRATA): the match cut is a run of one kind of landmark, not a face
    "matchcut_landmark": """- matchcut — a run of 10-12 REAL photographs of one kind of place or thing, cut fast. Two kinds:
  the LANDMARK run (no "mode"): summits, volcanic craters, sea stacks, spires, three frames apiece, the summit of every
  photo locked on the same spot of the screen, a tick under every cut and a low boom as the last photo holds (3.4 s).
  ONCE per video, in the cold open, on the first line that names that kind of landmark:
  {"tool": "matchcut", "cue": 1, "words": "the tallest mountains", "subject": "mountain summits", "query": "Himalaya mountain summit peak photograph", "n": 11}
  the SCENIC montage ("mode": "scenic", about 4.5 s): scenery that fits the words, on a line that lists places, eras or
  spans of time ("4.5 billion years", "continent after continent"): "pace" "accelerate" into a reveal (the next thing
  named), "decelerate" into a rest, "steady" otherwise; "ticks": true ONLY for the run that closes the video (the
  last 20 s). Two to four per video, never within 60 s of another:
  {"tool": "matchcut", "cue": 18, "words": "building and destroying mountain ranges", "mode": "scenic", "pace": "steady", "subject": "eroded ancient mountain ranges", "query": "eroded mountain range aerial landscape photograph", "n": 11}
  subject = the kind of place or thing (never a person), query = what a photo search should find; real photographs only.
""",
    "textcut": """- textcut — a text match cut: 3 to 5 punches of text — the numbers and the words that hit in this passage — one
  per hard cut, each snapping onto the same spot of the screen over a different real photo of the subject, a hit under
  every cut (5 s). ONCE per video, on the passage where the facts pile up (the numbers of a career, the timeline of a
  fall); never within 20 s of the match cut:
  {"tool": "textcut", "cue": 9, "words": "one point six million dollars", "subject": "Len Bias", "query": "Len Bias Maryland 1986", "lines": ["NO. 2 PICK", "$1.6 MILLION", "48 HOURS", "AGE 22"]}
  Lines of 1-4 words, in capitals, only facts the narration says right there.
""",
    "strip": """- strip — a Kodak contact strip: 2 or 3 REAL photographs of a public person, one after another on a strip of
  35 mm film, the camera landing on each with a click (6.6 s). The signature way this channel introduces its main person:
  {"tool": "strip", "cue": 2, "words": "LaRue Martin", "subject": "LaRue Martin", "query": "LaRue Martin Loyola Portland Trail Blazers 1972", "n": 3}
  Use it on the FIRST time the main subject is named, and for another public person who matters to the story. Real
  photographs only — never a private person, never the same person twice as a strip.
""",
    "press": """- press — an old newspaper: the real printed page or clipping that reported a fact of the era, the camera pushing in on
  its headline (6.5 s). For stories before the internet era this replaces "headline":
  {"tool": "press", "cue": 6, "words": "first pick of the 1972 draft", "subject": "LaRue Martin", "year": "1972",
   "query": "LaRue Martin number one pick 1972 NBA draft Portland", "claim": "Portland took LaRue Martin with the first pick of the 1972 NBA draft."}
  A draft, a trade, a contract, a lawsuit, a court decision, a record, a firing, a death — reported facts only. "year" is the
  year the paper would have printed it. One or two a minute in a story of the past; never twice for the same fact.
""",
    "object": """- object — a real product or thing the narration names, cut out of a photo and flying in (5 s):
  {"tool": "object", "cue": 7, "words": "Extra-Strength Tylenol", "layout": "solo", "things": ["Extra Strength Tylenol bottle 1982"]}
  layout: "solo" (one), "pair" (two compared), "row" (3-4), "crown" (one + "accent" object landing on "accent_words").
""",
    "headline": """- headline — the real article or encyclopedia page behind a claim, the line highlighted (6.5 s):
  {"tool": "headline", "cue": 20, "words": "recalled thirty-one million bottles", "kind": "news",
   "query": "Johnson & Johnson Tylenol recall 31 million bottles 1982", "claim": "Johnson & Johnson recalled 31 million bottles of Tylenol in 1982.", "lang": "en"}
  kind "news" for reported events, "reference" for encyclopedia facts (query = the article subject).
  When the narration names a page itself — a subreddit, a forum, a company's post — and you know its exact address, give
  it: {"tool": "headline", "cue": 5, "words": "The GTA 6 subreddit", "kind": "news", "url": "https://www.reddit.com/r/GTA6/", "claim": "..."}
""",
    "graphic": """- graphic — a premium animated graphic (5-8 s), one of:
  {"tool": "graphic", "cue": 1, "words": "September 29th, 1982", "type": "dateline", "place": "ARLINGTON HEIGHTS, ILLINOIS", "date": "September 29, 1982", "note": "a family kitchen"}
  {"tool": "graphic", "cue": 18, "words": "thirty-one million bottles", "type": "number", "value": "31000000", "prefix": "", "suffix": "", "unit": "bottles recalled", "context": "pulled from every shelf in America", "source": "Johnson & Johnson, 1982"}
  {"tool": "graphic", "cue": 25, "words": "...", "type": "chart", "title": "...", "unit": "%", "bars": [{"label": "...", "value": 37}], "highlight": 0, "source": "..."}
  {"tool": "graphic", "cue": 30, "words": "...", "type": "timeline", "title": "...", "events": [{"date": "...", "label": "..."}]}
  {"tool": "graphic", "cue": 33, "words": "...", "type": "quote", "quote": "...", "who": "...", "role": "...", "year": "..."}
  {"tool": "graphic", "cue": 9, "words": "...", "type": "pivot", "line": "at most 7 words"}
  {"tool": "graphic", "cue": 14, "words": "...", "type": "question", "line": "at most 6 words"}
  {"tool": "graphic", "cue": 16, "words": "...", "type": "step", "n": "2", "title": "Leave-in conditioner", "note": "on soaking-wet hair"}
  {"tool": "graphic", "cue": 19, "words": "...", "type": "card", "kicker": "Tell your barber", "text": "the exact words to say", "highlight": ["1 to 3 key phrases"]}
  {"tool": "graphic", "cue": 6, "words": "unfollowed each other", "type": "social", "action": "unfollow", "from": "Lamine Yamal", "to": "Alex Padilla", "mutual": true, "note": "late 2024"}
  {"tool": "graphic", "cue": 3, "words": "back to Chicago", "type": "place", "place": "CHICAGO", "sub": "ILLINOIS"}
  {"tool": "graphic", "cue": 21, "words": "the worst number one pick", "type": "pull", "text": "one real sentence from a real article, word for word", "outlet": "The Sun", "byline": "Jim Sheridan", "role": "US Sport Reporter", "date": "21 Mar 2023", "subject": "LaRue Martin", "query": "LaRue Martin portrait"}
  {"tool": "graphic", "cue": 12, "words": "18 points and 16 rebounds", "type": "table", "title": "", "columns": ["Statistic", "College career"], "rows": [{"label": "Points per game", "value": "18.2"}, {"label": "Rebounds per game", "value": "15.9"}], "source": "Loyola Ramblers records"}
  place = a big centred city card the first time the story moves to a new city (a real city and its state or country);
  pull = one REAL sentence a real article printed about the subject, with its outlet, writer and date — only when you are
  certain of the exact words; table = 2 to 5 rows of real numbers (a stat line, a comparison) with a real source.
  social = two named people follow ("action": "follow") or unfollow each other on social media — a split, a new couple,
  a feud going public — on the words that say it ("mutual": true when both did). Real names only.
  step = the title card of each step of a routine, list or how-to (on the words that name the step); card = a practical
  tip or the exact words to say to someone, the key phrases highlighted. Both belong to how-to and advice videos.
  Numbers as plain digits. A range stays the range the narration says: "value": "600000-1000000" (the two figures joined
  by a hyphen) — never one number from its middle, never the range split into "prefix" and "value". A chart or number
  always names its real source. Quotes only if documented word for word.
  A part of a whole ("190 of 200 laps") is a number ("value": "190", "unit": "laps led", "context": "of 200"), never a
  chart of the part against the whole; a chart compares three or more real things. A record or a "first" is said as
  true for its time ("a race record in 1965"), never "fastest ever" unless it still stands today.
""",
    "vox": """- vox — a moment of 7 to 14 seconds told as hand-cut paper collage: halftone cutouts of the real people, torn
  archival photos, typewriter labels, big red number cards, pins and red string. From where "words" start to
  where "end_words" end:
  {"tool": "vox", "cue": 10, "words": "Hours before, in Elk Grove Village", "end_cue": 12, "end_words": "dead before 7 a.m."}
""",
    "text": """- text — a label over the footage itself, about 3.5 s, never during another tool's scene:
  {"tool": "text", "cue": 2, "words": "Adam Janus", "style": "name", "text": "ADAM JANUS", "sub": "27, first victim"}
  style "name" (a person: name + who they are), "place" (a place), "date" (a date), "number" (a figure + what it counts:
  "text": "7", "sub": "deaths in 3 days"; a range stays the range, "text": "250,000–3,500,000", never a number from its
  middle; figures written the way the video's language writes them — 80,000 in English, 80 000 in Czech, Polish,
  German), "phrase" (ONLY a real proper term the viewer must remember — a rule, a case, a
  product, a diagnosis: "POTASSIUM CYANIDE", "THE HAYWOOD RULE" — never a description of the picture like "pounds of cotton",
  never a paraphrase of the narration; at most one or two in a video).
""",
}

PROMPT = """You are the director and editor of a premium documentary YouTube video titled "[INSERT TITLE HERE]".
Real footage of the events plays under the whole narration. Your job: decide, sentence by sentence, what else
the viewer sees, using these tools. Be creative — every video should use the tools in fresh ways — but every
choice must SHOW what those exact words say, at the exact moment they are said.

THE TOOLS (one JSON object each, "tool" plus its fields; "cue" and "words" are where it is said — the cue number
and 1 to 6 words copied letter for letter from that cue):

[INSERT TOOLS HERE]
HOW TO EDIT THIS STRETCH ([INSERT RANGE HERE]):
[INSERT BUDGET HERE]
- Match the tool to the words: a person → spotlight or name label; a product or object → object; a place →
  map or place label; a date → dateline graphic or date label; a figure → number graphic or number label; a claim
  a newspaper reported → headline; a turn in the story → pivot or question; a sequence of dates → timeline; a
  documented quote → quote; a scene full of people, places and facts at once → vox.
- Timing is everything: put each tool on the cue and words where its subject is SPOKEN — a date graphic on the date,
  not on the sentence after.
- Scenes (map, spotlight, object, headline, graphic, vox) must not overlap: leave at least 2 seconds between the end
  of one and the start of the next. Text labels go on the footage, or on a spotlight or object (a name on the
  photo) — never on a map, graphic, headline or vox scene, which carry their own words.
- Vary: never the same tool twice in a row, never the same kind of graphic twice in a row, and every scene shows a
  DIFFERENT thing — never two objects or photos of the same car, product or person in one video.
- Premium graphics are the signature of this channel: in every minute, at least one graphic (a number, a timeline,
  a dateline, a chart or a quote) on the figure or date that matters most.
- Maps: "pin" for a city, town, venue, race track or a tiny country (Monaco, Vatican City, Singapore); "region" only
  for a place big enough to see on a map of its surroundings; "zoom" — the camera dives from space onto one exact
  place on satellite imagery and outlines it. When the narration names an exact place smaller than a city where the
  story happens — a palace, a mausoleum, a base, a camp, a prison, a facility, a factory, a square, a building —
  that place gets a zoom, not a pin and not a city pin with the place in its subtitle: the first such place in the
  video always, then at most one every three minutes. Put a zoom's "words" on the place's name: the dive starts
  three seconds before them and the place lights up as it is said. When the narration says how far something
  reaches (a missile, artillery, a radius, a distance in km), that is a "range" on the distance's words — a
  missile's or a gun's reach is always a range, never a route; when a
  place changed after 2014 and the narration says so (built, destroyed, grew), a "then_now" on the place's name;
  when the story is about light, power or wealth seen from space, or a dark country beside a lit one, a "night"
  on the words about night or darkness; when the narration walks through one city naming several of its places, a
  "flyover" on the first place's name (a drone flight past them, 10 s). Each of these at most once every two minutes —
  they are the strongest pictures a documentary has; use them when the narration gives them their moment.
- Real facts only: names, dates, numbers, places, quotes you are certain of — best, ones the narration itself says.
[INSERT LOOK HERE][INSERT EXTRA HERE]
Return ONLY a JSON array of tool objects, in time order.

TRANSCRIPT (cue number, [minute:second], text):
[INSERT TRANSCRIPT HERE]"""

INTRO_BUDGET = """- This is the HOOK — the first minute decides whether anyone keeps watching. Make it the richest, most edited
  stretch of the video: something on screen for EVERY sentence besides the footage.
- Use, wherever the narration gives you the material: a MAP of the first place that matters (always, when a real
  place is named — it tells the viewer this is a quality documentary); a dateline graphic on the first date (not on
  top of the map — the map's subtitle can carry the date instead); a spotlight on the first public figure or
  documented event; an object for the product at the centre of the story; a vox collage of 7 to 11 seconds inside
  the first 30 seconds (and, in a video longer than three minutes, a second one before 1:00); a headline — the real
  article, or the real page the narration names — on the first reported fact;
  and text labels on the footage between the scenes for every new name, place, date and figure — at least five
  in this minute when the narration names that many.
- Scenes can follow each other closely here (2 seconds of footage between them is enough).
- A video under 90 seconds opens on its strongest real picture — footage, a spotlight or the real article — never on
  a map; a map comes later and short."""

BODY_BUDGET = """- After the hook the video breathes: real footage carries most of it. For this stretch of about [INSERT MIN HERE]
  minutes use roughly: one vox collage per minute; one or two spotlights or objects per minute; one graphic per
  minute (datelines when time or place changes, numbers for the figures that matter, a timeline for a sequence,
  a pivot or question at a real turn); a map when a new place matters; one or two headlines per minute on the
  reported facts — a statement, a court decision, a lawsuit, a firing, a record — and the real page (a subreddit, a
  forum, a post) when the narration names one; a social graphic whenever people follow or unfollow each other; and
  three to five text labels per minute on the footage between scenes.
- Leave at least 6 seconds of plain footage between scenes."""

LOOK_ASK = """
Also return, as the FIRST object, the look of this story's collage scenes:
{"tool": "look", "accent": "#hex — one strong accent colour that belongs to this story (a brand's colour, a flag, an era)",
 "stage": "one sentence: the paper-collage background of this story — the map, documents and textures it is laid on",
 "paper": "one sentence: the paper and print tone (e.g. yellowed 1980s newsprint, cold clinical white)"}
"""

# ── Token diet (2026-10-12) ──────────────────────────────────────────────────────────────────────────────────────────
# What every stretch of one video's draft shares (the title, the tools with the map rules, the house rules, which tools
# this video has, the creator's extra notes) goes into ONE system prompt, byte for byte the same for the hook and every
# stretch, so the stretches after the first read it from the prompt cache; the stretch's own range, budget and
# transcript are the message. Needs the engine's claude_system(text) (make_video); without it, or with
# FRONTIER_TOKEN_DIRECTOR_SYSTEM=0 / FRONTIER_TOKEN_DIET=0, the one prompt of before, byte for byte.
# A re-draft for sentences no footage shows (make_video._replan_for_short_footage) asks again only for the stretches
# that hold such a sentence; the others keep their draft (FRONTIER_TOKEN_DIRECTOR_REDRAFT=0: every stretch again).
_STRETCH_HEAD = "HOW TO EDIT THIS STRETCH ([INSERT RANGE HERE]):\n[INSERT BUDGET HERE]\n"
_HEAD, _REST = PROMPT.split(_STRETCH_HEAD, 1)
_RULES, _TAIL = _REST.split("[INSERT LOOK HERE][INSERT EXTRA HERE]\n", 1)
_RETURN = _TAIL.split("\n", 1)[0]          # "Return ONLY a JSON array of tool objects, in time order."
SYSTEM_RULES_HEAD = ("HOW TO EDIT (the same for every stretch of this video — each message brings one stretch: "
                     "its range, its budget and its transcript):\n")
META_FILE = "director_raw.meta.json"      # {sha1 of a director_raw.json: what that draft was made from}


def _lever(name: str) -> bool:
    """A lossless token-diet lever: on unless FRONTIER_TOKEN_DIET=0 or FRONTIER_TOKEN_<name>=0
    (make_video._token_on)."""
    if os.environ.get("FRONTIER_TOKEN_DIET", "1").strip() == "0":
        return False
    return os.environ.get(f"FRONTIER_TOKEN_{name}", "1").strip() != "0"


def _claude_kind(engine, kind: str, job=None):
    """`with _claude_kind(engine, "director"):` names the kind of the Claude calls inside (the engine's
    claude_step, which meters them per kind); nothing on an engine without the token diet."""
    cs = getattr(engine, "claude_step", None)
    if isinstance(cs, type):
        try:
            return cs(kind, job=job) if job is not None else cs(kind)
        except Exception:                                    # noqa: BLE001 - naming a call never stops it
            pass
    return contextlib.nullcontext()


def _system_hook(engine):
    """The engine's claude_system(text) context (the text goes to Claude as the system prompt), or None."""
    if not _lever("DIRECTOR_SYSTEM"):
        return None
    hook = getattr(engine, "claude_system", None)
    return hook if callable(hook) else None


DURATION = {"map": 7.0, "spotlight": 5.0, "object": 4.8, "headline": 6.5, "graphic": 6.5, "strip": 6.6, "press": 6.5, "matchcut": 4.6, "textcut": 5.0}
# how long before its words each module starts its scene (maps.LEAD_S, photofx SPOT_LEAD/OBJ_LEAD, headlines.LEAD_S):
# the plan keeps the real intervals apart, not the moments the words are said
LEAD = {"map": 1.6, "spotlight": 0.9, "object": 0.5, "headline": 1.3, "graphic": 0.15, "strip": 0.9, "press": 1.3, "matchcut": 0.5, "textcut": 0.3}
GRAPHIC_S = {"dateline": 5.0, "number": 6.0, "chart": 8.0, "timeline": 8.5, "quote": 7.5, "pivot": 4.6, "question": 4.2,
             "card": 5.6, "step": 3.2, "social": 5.2, "place": 4.4, "pull": 6.5, "table": 7.5,
             "yearmark": 5.0, "typed": 5.2}
ORDER = ("map", "matchcut", "textcut", "strip", "spotlight", "object", "headline", "press", "graphic", "vox", "text")
ZOOM_DUR, ZOOM_LEAD = 7.2, 3.1      # a map with shot "zoom": the satellite dive (satzoom.DUR, satzoom.LEAD_S)
FX_DUR = {"range": 8.0, "then_now": 8.0, "night": 8.0, "flyover": 10.0}   # the other satellite shots (satfx.DUR, .LEAD)
FX_LEAD = {"range": 1.0, "then_now": 0.6, "night": 1.2, "flyover": 0.5}
# short footage: the most of a stretch scenes may then cover (hook / body); a real shot may run ~15 % longer (holds)
SHORT_CAP_HOOK, SHORT_CAP_BODY, SHORT_HOLD = 0.80, 0.75, 1.15


def _pace(engine, style: str) -> dict:
    return ((getattr(engine, "STYLE_INFO", {}) or {}).get(style, {}) or {}).get("pacing") or {}


def footage_short(job: Path, total: float):
    """None while the footage is not known yet (no youtube/supply.json — youtube.supply_note writes it once the clips
    are cut); {} when there is enough; else {"seconds": real clip seconds, "need": the share of the film scenes must
    cover so nothing is shown twice}."""
    try:
        sup = json.loads((Path(job) / "youtube" / "supply.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(sup, dict) or not sup.get("short") or not total:
        return {}
    secs = float(sup.get("seconds") or 0)
    return {"seconds": round(secs, 1), "need": round(max(0.0, 1.0 - secs * SHORT_HOLD / float(total)), 3)}


LOCAL_PAD_S = 20.0      # pacing.scene_share_local: the footage is weighed within this many seconds either side of a scene


def local_footage(job: Path, total: float) -> list:
    """[(second, seconds)] every cut clip on the film's clock (youtube/clips.json: its stretch's start on needs.json's
    clock, scaled to the film; at most a 7-s slot each) — [] while the clips are not cut yet."""
    try:
        rows = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
        needs = json.loads((Path(job) / "youtube" / "needs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rt = max([float(n.get("t") or 0) + float(n.get("dur") or 0) for n in needs if isinstance(n, dict)] or [0.0])
    k = float(total) / rt if rt > 0 and total else 1.0
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and Path(str(r.get("path") or "")).exists():
            try:
                out.append((float(r.get("t") or 0) * k, min(7.0, float(r.get("dur") or 0))))
            except (TypeError, ValueError):
                continue
    return out


def locally_bare(foot: list, kept: list, a: float, b: float, total: float) -> float:
    """The seconds around [a, b] (LOCAL_PAD_S either side) that neither the clips cut there (each played up to
    SHORT_HOLD longer) nor a kept scene fill — the time the timeline would otherwise hold a shot or a page on."""
    lo, hi = max(0.0, a - LOCAL_PAD_S), min(float(total), b + LOCAL_PAD_S)
    f_ = sum(d for t, d in foot if lo <= t < hi) * SHORT_HOLD
    sc = sum(max(0.0, min(k["_end"], hi) - max(k["_t"], lo)) for k in kept)
    return (hi - lo) - f_ - sc


def short_note(job: Path) -> str:
    """The budget line a director draft gets when the real footage is known to be short (youtube/supply.json) — the
    draft made again by make_video._replan_for_short_footage when the first draft's scenes cannot fill the film."""
    try:
        sup = json.loads((Path(job) / "youtube" / "supply.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(sup, dict):
        return ""
    if not sup.get("short"):
        # literal footage with enough of it: the draft still hears which sentences no footage of their own subject
        # shows (make_video._replan_for_short_footage drafts again for them) — "" without such sentences
        return bare_note(sup)
    return (f"\n- REAL FOOTAGE IS SHORT in this video: only {float(sup.get('seconds') or 0):.0f} s of real clips for about "
            f"{float(sup.get('want_s') or 0):.0f} s of footage slots, and no shot may be shown twice. Put a scene on nearly "
            "every sentence the footage cannot carry: a graphic for every figure, date and name, a spotlight or object for "
            "every person and thing named, a headline for every reported fact, a vox collage wherever facts crowd "
            "together. Scenes may follow each other with only two seconds of footage between them (this wins over the "
            "numbers above); never the same person, thing or page twice.") + bare_note(sup)


# literal footage (youtube.supply_note "bare", Robin 2026-10-04 "nematchovalo to o cem se tam mluvilo"): the sentences no
# real footage of their own subject shows. The timeline no longer covers them with a shot of another sentence's subject,
# so the director's real photo, map or headline on them is worth more, and may pass the share of scenes it allows.
BARE_BOOST = {"spotlight": 2.5, "strip": 2.5, "object": 2.5, "map": 2.5, "headline": 2.5, "press": 2.5,
              "matchcut": 1.5, "textcut": 1.5, "graphic": 1.5, "vox": 1.5}
# ...and the sentences that DO have real footage of their own subject (supply.json "lit"): a scene over them hides the
# very shot the edit found for those words (review of the 2026-10-04 Dubai/FBI run: 11 of 24 FBI picks and 18 of 35 Dubai
# picks never played — the Foxstone Park arrival under a map and a collage, the 1966 Creek under a vox collage). A scene
# loses this much worth, times the share of its length that lies on such sentences (weighed by how much of a sentence
# its clips can fill); text labels still go over the footage.
LIT_PENALTY = {"vox": 8.0, "graphic": 5.5, "map": 5.0, "matchcut": 4.5, "textcut": 4.5, "strip": 4.5, "spotlight": 3.5,
               "object": 3.5, "headline": 3.0, "press": 3.0}


def bare_note(sup) -> str:
    """The draft's line for the sentences without footage of their own subject (supply.json "bare")."""
    bare = (sup or {}).get("bare") if isinstance(sup, dict) else None
    if not bare:
        return ""
    lines = "; ".join(f"\"{' '.join(str(b.get('text') or '').split()[:14])}\" ({str(b.get('subject') or '')[:60]})"
                      for b in bare[:12])
    return ("\n- NO REAL FOOTAGE shows these sentences' own subject — give each a real photo (spotlight / object) of the "
            "person, place or thing it names, a map of the place, or the real headline / press page of the event: "
            + lines + ".")


def _bare_cover(kept: list, a: float, b: float) -> float:
    """The share of [a, b] (a bare sentence on the voice) that kept scenes cover — a scene that only runs into its first
    second does not give it a picture of its own."""
    spans = sorted((max(a, float(k["_t"])), min(b, float(k["_end"]))) for k in kept
                   if float(k["_t"]) < b and float(k["_end"]) > a)
    got, reach = 0.0, a
    for x, y in spans:
        x = max(x, reach)
        if y > x:
            got += y - x
            reach = y
    return got / max(0.5, b - a)


def bare_spans(engine, job: Path, stream, total: float, key: str = "bare") -> list:
    """[(start, end, beat)] on the voice for supply.json's "bare" sentences: each found by its first words near where
    its share of the script puts it (the script clock is stretched to the voice's length). key="lit": the sentences
    that DO have real footage of their own subject."""
    try:
        sup = json.loads((Path(job) / "youtube" / "supply.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    bare = sup.get(key) if isinstance(sup, dict) else None
    if not bare or not total:
        return []
    runtime = float(sup.get("runtime_s") or 0) or max(float(b.get("t") or 0) + float(b.get("dur") or 0) for b in bare)
    k = float(total) / runtime if runtime > 0 else 1.0
    k = k if 0.5 <= k <= 2.0 else 1.0
    out = []
    for b in bare:
        est = float(b.get("t") or 0) * k
        t = None
        try:
            t = engine._find_line(stream, str(b.get("words") or ""), est, est - 20.0, est + 20.0)
        except Exception:                                    # noqa: BLE001 - the estimate then
            t = None
        a = float(t) if t is not None else est
        out.append((a - 0.6, a + float(b.get("dur") or 0) * k + 0.6, b))
    return out


def hook_s(engine, style: str) -> float:
    """How long the hook runs: the channel's pacing.hook_s (a documentary series may open on two packed
    minutes), a minute by default."""
    try:
        return max(30.0, float(_pace(engine, style).get("hook_s") or INTRO_S))
    except (TypeError, ValueError):
        return INTRO_S


def _budget(engine, style: str, intro: bool, minutes: float, job=None) -> str:
    """The budget for one stretch: the house rules, then the channel's own notes (pacing.hook_notes /
    pacing.body_notes), which win where they differ — and the video's language (language_note), in every stretch."""
    pace = _pace(engine, style)
    if intro:
        text = INTRO_BUDGET
        hook = hook_s(engine, style)
        if abs(hook - INTRO_S) > 1:
            span = f"{hook / 60:.0f} minutes" if hook % 60 == 0 else f"{hook:.0f} seconds"
            text = (text.replace("the first minute decides", f"the first {span} decide")
                        .replace("at least five\n  in this minute", "at least five\n  a minute")
                        .replace("in this minute", "per minute"))
        notes = str(pace.get("hook_notes") or "").strip()
    else:
        text = BODY_BUDGET.replace("[INSERT MIN HERE]", f"{minutes:.1f}")
        notes = str(pace.get("body_notes") or "").strip()
    if notes:
        text += "\n- THIS CHANNEL'S RULES FOR THIS STRETCH (they win over the numbers above):\n  " + notes.replace("\n", "\n  ")
    return text + _look_notes(engine, style) + _language_line(engine, style, job)


def _language_line(engine, style: str, job=None) -> str:
    """language_note for this video (engine._job_language: job/language.json, the run's, the channel's), or ""."""
    fn = getattr(engine, "_job_language", None)
    try:
        lang = str(fn(job, style) or "") if callable(fn) else ""
    except Exception:                                        # noqa: BLE001 - the draft still works without it
        lang = ""
    return language_note(lang) if lang else ""


# How a human editor spends the budget: the Documentary channel and every look made for one title (autostyle.py).
EDIT_CRAFT = """
- EDIT IT LIKE A HUMAN EDITOR (the numbers above are a ceiling, not a quota):
  · Rhythm changes: a run of quick cuts, then one picture held; never the same gap between scenes twice running.
  · A graphic only when it carries a fact the footage cannot show (a number, a date, a sequence, a real quote), never
    one that repeats the sentence just said.
  · The exact visual: a named person gets their own spotlight, a named place its map, a number its number, a named
    article its headline. The thing itself, never a stand-in or a mood picture.
  · Hold on the emotional beats: a death, a loss, a verdict, a confession gets plain footage and nothing popping up
    for a few seconds.
  · No repeats: never the same scene type back to back (text labels aside), never the same person, place, page or
    picture twice.
  · Restraint: when in doubt, leave it out. The real footage is the film; every scene has to earn its place."""

# A look designed for one title by autostyle v2 has its OWN identity: its signature devices replace the restraint
# above (SPEC 7.7), inside Robin's standing taste. EDIT_CRAFT stays exactly as it is for plain Documentary and v1.
CREATIVE_CRAFT = """
- EDIT IT LIKE THE BEST DOCUMENTARY EDITORS — this film has its own look, designed for this title (the numbers
  above are a ceiling, not a quota):
  · The signature devices below are this film's identity: put each one on its motivated beats — a reveal, a time
    jump, a chapter turn, a named person, place, object or number — never as wallpaper, never on a sentence that
    does not earn it.
  · A real photo the first time each public person is named (spotlight, strip or the match cut); a private person
    gets a name label instead. A social graphic whenever the narration says people follow, unfollow or post about
    each other.
  · The place first: the first place named gets its map (or its satellite zoom) or a place label on its name.
  · One human detail per act: when the narration gives the act's human detail (a letter, an object, a habit), show
    the thing itself — an object, a spotlight, the real page — and hold on it.
  · A graphic only when it carries a fact the footage cannot show (a number, a date, a sequence, a real quote), never
    one that repeats the sentence just said — never the narration retyped.
  · Fewer graphics, held longer: one strong graphic where the story turns beats three small ones; never two
    graphics in a row; a pivot line at most once every three minutes.
  · Rhythm changes: a run of quick scenes, then one picture held; never the same gap between scenes twice running.
  · Hold on the emotional beats: a death, a loss, a verdict, a confession gets plain footage and nothing popping up
    for a few seconds.
  · The exact visual: a named article its headline, a number its number, a named place its map — the thing itself,
    never a stand-in or a mood picture. Never the same person, place, page or picture twice."""
SIG_TOOL = {"map": "a map", "spotlight": "a spotlight (real photo)", "strip": "a Kodak strip", "matchcut": "the match cut",
            "textcut": "the text cut", "object": "a real object", "headline": "the real article (headline)",
            "press": "an old newspaper (press)", "vox": "a vox collage", "graphic": "a graphic"}


def _v2_info(engine, style: str) -> dict:
    """The style info of an autostyle v2 look ({} for every other style)."""
    info = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {})
    auto = info.get("auto") if isinstance(info.get("auto"), dict) else {}
    try:
        return info if int(auto.get("v") or 0) >= 2 else {}
    except (TypeError, ValueError):
        return {}


def _sig_specs(engine, style: str) -> list:
    """The director's signature devices of a v2 look: [{device, tool, sub, role, min, max, min_gap_s, when}] —
    "director:<tool>", "director:map:<shot>", "director:graphic:<type>" (fx: / text: are devices.py's / textfx's)."""
    out = []
    for s in (_v2_info(engine, style).get("signature") or []):
        dev = str((s or {}).get("device") or "") if isinstance(s, dict) else ""
        parts = dev.split(":")
        if len(parts) < 2 or parts[0] != "director":
            continue
        try:
            mx = max(0, int(s.get("max") if s.get("max") is not None else 3))
            mn = max(0, min(mx, int(s.get("min") or 0)))
            gap = max(0.0, float(s.get("min_gap_s") or 0.0))
        except (TypeError, ValueError):
            continue
        out.append({"device": dev, "tool": parts[1], "sub": parts[2] if len(parts) > 2 else "",
                    "role": "hero" if s.get("role") == "hero" else "support", "min": mn, "max": mx,
                    "min_gap_s": gap, "when": str(s.get("when") or "")[:160]})
    return out


def _sig_match(spec: dict, x: dict) -> bool:
    if str(x.get("tool") or "").lower() != spec["tool"]:
        return False
    if not spec["sub"]:
        return True
    if spec["tool"] == "map":
        return str(x.get("shot") or "").lower() == spec["sub"]
    if spec["tool"] == "graphic":
        return str(x.get("type") or "").lower() == spec["sub"]
    return True


def _signature_notes(engine, style: str) -> str:
    """The signature block of a v2 look's prompt: what each device is for and how often the WHOLE film uses it."""
    info = _v2_info(engine, style)
    rows = []
    for s in _sig_specs(engine, style):
        what = SIG_TOOL.get(s["tool"], s["tool"])
        if s["sub"]:
            what = f'{what} — shot "{s["sub"]}"' if s["tool"] == "map" else f'{what} of type "{s["sub"]}"'
        rows.append(f"{'HERO' if s['role'] == 'hero' else 'support'}: {what}"
                    + (f" — {s['when']}" if s["when"] else "")
                    + f" (the whole film: at least {s['min']}, at most {s['max']}"
                    + (f", at least {s['min_gap_s']:.0f} s apart" if s["min_gap_s"] else "") + ")")
    for s in info.get("signature") or []:
        dev = str((s or {}).get("device") or "") if isinstance(s, dict) else ""
        if dev.startswith("text:"):
            rows.append(f"on-footage text ({dev[5:].replace('_', ' ')}): it styles the text labels — give names, "
                        "places, dates and figures their label on the words"
                        + (f", above all {s.get('when')}" if s.get("when") else ""))
    if not rows:
        return ""
    return ("\n- THIS FILM'S SIGNATURE DEVICES (counted over the whole film — the stretches are edited side by side, "
            "so use them where THIS stretch has their beat):\n  · " + "\n  · ".join(rows))


def _look_notes(engine, style: str) -> str:
    """The editing craft for a documentary look, then the notes its designer wrote for this very title."""
    info = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {})
    if _v2_info(engine, style):
        out = CREATIVE_CRAFT + _signature_notes(engine, style)
    else:
        out = EDIT_CRAFT if (style == "documentary" or info.get("auto") or info.get("doc_craft")) else ""
    notes = [str(x).strip() for x in (info.get("director_notes") or []) if str(x).strip()][:10]
    if notes:
        out += ("\n- THIS FILM'S OWN LOOK, designed for this title (follow it inside the budget above):\n  · "
                + "\n  · ".join(notes))
    return out


def _kit(engine, style: str) -> str:
    """The look kit of a style (kits.py), "" for the documentary graphics."""
    try:
        import kits
        return kits.kit_for_style(engine, style)
    except ImportError:
        return ""


def _landmark(engine, style: str) -> bool:
    """look.photofx.matchcut_mode "landmark" (STRATA): the match cut runs through landmarks, not one person's face."""
    look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {})
    fx = look.get("photofx") if isinstance(look.get("photofx"), dict) else {}
    return str(fx.get("matchcut_mode") or "").lower() == "landmark"


def _graphic_s(engine, style: str, it: dict) -> float:
    """How long a graphic runs: the kit's own length for a kit style, else the documentary table."""
    t = str(it.get("type") or "")
    k = _kit(engine, style)
    if k:
        import kits
        return float(kits.durations(k).get(t, DURATION["graphic"]))
    return float(GRAPHIC_S.get(t, DURATION["graphic"]))


def _graphic_min_s(engine, style: str, it: dict) -> float:
    """The shortest a kit graphic still plays in full (the kit's min_s), 0 when it may not be shortened: the
    documentary graphics and every kit without min_s keep their length or are left out."""
    if it.get("tool") != "graphic":
        return 0.0
    k = _kit(engine, style)
    if not k:
        return 0.0
    import kits
    if not (kits.KITS.get(k) or {}).get("min_s"):
        return 0.0
    return float(kits._min_s(k, str(it.get("type") or "")))


def _graphic_tool(engine, style: str) -> str:
    """The graphic tool's description for the prompt: the kit's scene types for a kit style."""
    k = _kit(engine, style)
    if k:
        import kits
        return kits.prompt_block(k).rstrip() + "\n"
    look = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    if isinstance(look.get("docgfx"), dict) and look["docgfx"].get("hud"):
        # GTA6: the game's wanted HUD rebuilt (only a channel with the HUD is told about it)
        return TOOLS["graphic"].rstrip() + (
            '\n  {"tool": "graphic", "cue": 22, "words": "witnesses can now call the cops", "type": "wanted", "stars": 2, '
            '"focus": "witness", "label": "Witnesses call it in", "sub": "New in GTA 6"}\n'
            "  wanted = the police / wanted-level / witness / crime system explained: stars = the wanted level the "
            "narration means (0-5), focus = the icon to bracket (camera, witness, outfit, person, gun), label = at most "
            "5 words, sub = where the detail comes from.\n"
            '  {"tool": "graphic", "cue": 30, "words": "a new app that scans cars for the fence", "type": "phone", '
            '"app": "Waink", "app_sub": "Vehicle scanner", "app_icon": "car", "badge": "Scan complete", "rows": '
            '[{"title": "Fence order", "sub": "Wanted", "icon": "money", "kind": "money", "level": 2}, '
            '{"title": "Security", "sub": "Features", "icon": "shield", "level": 2}, '
            '{"title": "Tracking", "sub": "Location", "icon": "pin", "level": 0}]}\n'
            "  phone = an in-game phone app or phone feature the narration describes, shown on the phone: app = its "
            "real in-game name when the source names it (else a plain description, never an invented brand), rows = "
            "2-4 things the narration says it shows (icon: car money shield pin star eye user signal chat; kind money "
            "for prices; level 0-3). A delivery, taxi or map app takes \"layout\": \"map\" (its route is drawn).\n"
            '  {"tool": "graphic", "cue": 41, "words": "health, stamina and a new focus meter", "type": "stats", "bars": '
            '[{"label": "Health", "icon": "heart", "value": 80}, {"label": "Stamina", "icon": "bolt", "value": 60}, '
            '{"label": "Focus", "icon": "eye", "value": 45}], "focus": 2, "label": "A third meter"}\n'
            "  stats = the game's status meters or one stat (health, stamina, hunger, muscle, money) the narration explains: "
            "1-4 bars (icon: heart bolt eye muscle star food money; value 0-100 as the narration implies), focus = the "
            "bar the line is about. One bar alone shows small bottom left (a stat going up as you train).\n"
            '  {"tool": "graphic", "cue": 12, "words": "people livestreaming the chaos", "type": "chat", "channel": '
            '"@vicecity_live", "viewers": "2.4K", "messages": [{"user": "jay_k", "text": "bro is NOT stopping"}, ...]}\n'
            "  chat = an in-game livestream or social feed the narration describes: 5-8 short comments in the voice of "
            "viewers, made-up handles (never a real person's), nothing offensive.\n"
            '  {"tool": "graphic", "cue": 50, "words": "a weapon wheel like Red Dead", "type": "wheel", "title": "Pump shotgun", '
            '"sub": "Long arm", "focus": 3, "slots": [{"kind": "pistol"}, {"kind": "smg"}, {"kind": "rifle"}, {"kind": "shotgun"}, '
            '{"kind": "sniper"}, {"kind": "melee"}, {"kind": "throwable"}, {"kind": "heavy"}], "stats": {"damage": 85, "rate": 30, "range": 40}}\n'
            "  wheel = weapons, the weapon wheel or carrying guns the narration explains (kinds: pistol smg rifle shotgun "
            "sniper melee throwable heavy; focus = the slot meant).\n"
            '  {"tool": "graphic", "cue": 55, "words": "you can only carry what fits in the bag", "type": "inventory", '
            '"title": "Satchel", "items": [{"name": "Medkit", "count": 2}, {"name": "Lockpick"}, {"name": "Snack", "count": 4}], '
            '"focus": 1, "desc": "Limited space changes how you plan a heist"}\n'
            "  inventory = items, carrying limits, a bag or satchel the narration explains (3-15 items it names or implies).\n"
            '  {"tool": "graphic", "cue": 60, "words": "the GPS now routes around traffic", "type": "minimap", "tag": "GTA VI", '
            '"label": "Smarter GPS routes"}\n'
            "  minimap = the map, GPS, waypoints or navigation the narration explains (tag = the game, label at most 5 words).\n")
    if isinstance(look.get("docgfx"), dict) and look["docgfx"].get("price_card"):
        # ROADSIDE: a price of the time on its own white card (only a channel with the card is told about it)
        return TOOLS["graphic"].rstrip() + (
            '\n  {"tool": "graphic", "cue": 13, "words": "a slice cost just twenty cents", "type": "price", '
            '"value": "0.20", "prefix": "$", "unit": "per slice"}\n'
            "  price = a price of the time the narration says, on its own card with its unit in two or three words.\n")
    if isinstance(look.get("docgfx"), dict) and look["docgfx"].get("discovery"):
        # DISCOVERY: the year marker on dotted paper and the typed line on a dark page (only this channel is told)
        return TOOLS["graphic"].rstrip() + (
            '\n  {"tool": "graphic", "cue": 8, "words": "built the citadel around 1450", "type": "yearmark", "year": 1450, '
            '"label": "Pachacuti", "emblem": "the Inca emperor Pachacuti in royal dress"}\n'
            "  yearmark = a year that matters (when something was built, found, dated, published): a timeline rolls to it, a "
            "picture of the thing or person of that year above (emblem = what to draw, real and specific), label = 1-4 "
            "words naming it. Only years the narration says; never two within a minute.\n"
            '  {"tool": "graphic", "cue": 15, "words": "publishing in Scientific Reports", "type": "typed", '
            '"line": "Researchers publishing in Scientific Reports, September 2023"}\n'
            "  typed = the key line of a turning point typed on a dark page: a study and its journal and date, a finding in "
            "plain words, the question the film asks — at most 110 characters, the narration's own words or a tight "
            "version of them. About one every two or three minutes.\n")
    return TOOLS["graphic"]


def tools_on(engine) -> set:
    """The tools Options left ticked for this video (engine._FEATURES), each only if its module is here."""
    f = getattr(engine, "_FEATURES", {}) or {}
    use = lambda k: bool(f.get(k, True)) if f else True
    on = set()
    if use("maps") and (HERE / "maps.py").exists():
        on.add("map")
    if use("spotlight") and (HERE / "photofx.py").exists():
        on.add("spotlight")
    if use("objects") and (HERE / "photofx.py").exists():
        on.add("object")
    if use("headlines") and (HERE / "headlines.py").exists():
        on.add("headline")
    # the channel's own extras: Kodak strips (look.photofx.strip) and old newspapers (look.headlines.press)
    look = ((getattr(engine, "STYLE_INFO", {}) or {}).get(getattr(engine, "_STYLE_NOW", "") or "", {}) or {}).get("look") or {}
    if "spotlight" in on and isinstance(look.get("photofx"), dict) and look["photofx"].get("strip"):
        on.add("strip")
    if "spotlight" in on and isinstance(look.get("photofx"), dict) and look["photofx"].get("matchcut"):
        on.add("matchcut")
    if "spotlight" in on and isinstance(look.get("photofx"), dict) and look["photofx"].get("textcut"):
        on.add("textcut")
    if "headline" in on and isinstance(look.get("headlines"), dict) and look["headlines"].get("press"):
        on.add("press")
    if use("motion"):
        on.update({"graphic", "text"})
    if use("vox") and (HERE / "vox.py").exists():
        on.add("vox")
    # look.director_off: tools this channel never uses whatever Options says — e.g. ["graphic"] keeps the text labels
    # (the other half of the Motion graphics switch) for a channel cut from footage alone
    on.difference_update(str(x).lower() for x in (look.get("director_off") or []))
    return on


def _stamp(t: float) -> str:
    t = max(0, int(t))
    return f"{t // 60}:{t % 60:02d}"


def sentences(script: str, wpm: float = 140.0) -> list:
    """[(start estimate, end estimate, sentence)] — the script as the voice will speak it, timed by word
    count. The director plans from these while the voice is still being recorded; the real times come
    from the subtitles afterwards (plan)."""
    import re as _re
    parts = [x.strip() for x in _re.split(r"(?<=[.!?…])\s+|\n+", script or "") if x.strip()]
    out, t = [], 0.0
    for x in parts:
        d = len(x.split()) / wpm * 60.0
        out.append((round(t, 2), round(t + d, 2), x))
        t += d
    return out


def _chunk_s(engine=None) -> float:
    """The length of a directed stretch: CHUNK_S, or — while the token saver is on (Pro; its director_chunk_s knob, 210) —
    that if it is longer: fewer, longer stretches mean fewer director calls. Token diet, integrator 2026-10-12; the
    engine writes the change down for the report. Never raises."""
    try:
        if engine is not None and os.environ.get("FRONTIER_TOKEN_DIET", "1").strip() != "0":
            sv = getattr(engine, "token_saver", None)
            knob = float(((sv() if callable(sv) else {}) or {}).get("knobs", {}).get("director_chunk_s") or 0)
            if knob > CHUNK_S:
                return knob
    except Exception:                                         # noqa: BLE001 - never worse than before
        pass
    return CHUNK_S


def _chunks(cues: list, total: float, hook: float = INTRO_S, chunk_s: float = 0.0) -> list:
    """[(lo, hi, intro)] — the hook, then stretches of CHUNK_S (`chunk_s`: the saver's longer ones)."""
    step = float(chunk_s or CHUNK_S)
    out = [(0.0, min(total, hook), True)]
    t = hook
    while t < total - 5:
        out.append((t, min(total, t + step), False))
        t += step
    return out


def language_note(lang: str) -> str:
    """The language rule every draft carries — as a note line, so the system prompt and the one-prompt form both have
    it: every word the viewer reads is in the video's language. The tools' examples above are English, Claude Code
    sees the user's e-mail (a Czech one turned labels Czech, 10-14), and real sources speak their own language (German
    quotes in a Polish video about the East German rebuild of Hamhung, 10-16)."""
    L = str(lang or "English").split("(")[0].strip() or "English"
    try:
        import langs
        c = langs.code(L)
    except Exception:                                        # noqa: BLE001
        c = ""
    page = (f" A headline's \"lang\" is \"{c}\" or \"en\" — never a third language." if c and c != "en" else
            " A headline's \"lang\" is \"en\".") if c else ""
    return (f"\n- LANGUAGE: this video is in {L}. Every word the viewer reads is in {L}, whatever language the "
            f"examples above are in: a label's \"text\" and \"sub\", every graphic's fields, map titles, subtitles and "
            f"labels, timeline and table rows, step and card text, text-cut lines, a dateline's place and date (months, "
            f"dates and figures written the {L} way). A quote or pull quote from a source in another language is given "
            f"translated into {L}; its \"who\" and \"outlet\" stay as written. Names of people, places and "
            f"publications stay as they are spelled. Only \"words\" (copied letter for letter from the transcript), a "
            f"map place's \"name\" and \"names\" (English, for the atlas) and the search fields (\"query\", "
            f"\"subject\", \"things\") follow their own rules.{page}")


def _static(engine, title: str, style: str, job: Path) -> dict:
    """What every stretch of one video's draft shares: the tools this video has (with the map rules), the lines about
    them, the creator's extra notes — and, from them, the director's system prompt (token diet)."""
    import maps
    lang = str(engine._job_language(job, style) or "English")
    rules = maps.MOMENTS_PROMPT.split("Field rules:", 1)[1].split("TRANSCRIPT:", 1)[0]
    rules = rules.replace("[INSERT LANGUAGE HERE]", lang)
    engine._STYLE_NOW = style
    on = tools_on(engine)
    tool_block = "".join((_graphic_tool(engine, style) if k == "graphic"
                          else TOOLS["matchcut_landmark"] if k == "matchcut" and _landmark(engine, style)
                          else TOOLS[k]) for k in ORDER if k in on)
    missing = [k for k in ORDER if k not in on and k not in ("strip", "press", "matchcut", "textcut")]
    notes = ""
    if "press" in on:
        notes += ("\n- This story has old newspapers (press): use press, not headline, for anything the papers of the time reported;"
                  " headline only for a page from the internet era.")
    if missing:
        notes += "\n- Not available in this video, never use: " + ", ".join(missing) + "."
    map_rules = "\n".join("  " + l for l in rules.strip().splitlines())
    extra = engine._extra_block()
    system = (_HEAD.replace("[INSERT TITLE HERE]", title or "").replace("[INSERT TOOLS HERE]", tool_block)
              .replace("[INSERT MAP RULES HERE]", map_rules)
              + SYSTEM_RULES_HEAD + _RULES + (notes.lstrip("\n") + "\n" if notes else "") + extra + "\n" + _RETURN)
    return {"on": on, "tool_block": tool_block, "map_rules": map_rules, "notes": notes, "extra": extra,
            "system": system}


def _ask(engine, title: str, cues: list, lo: float, hi: float, intro: bool, style: str, job: Path) -> list:
    rows = [f"#{i + 1} [{_stamp(st)}] {txt}" for i, (st, en, txt) in enumerate(cues) if lo - 0.01 <= st < hi]
    if not rows:
        return []
    budget = _budget(engine, style, intro, (hi - lo) / 60, job)
    st_ = _static(engine, title, style, job)
    on = st_["on"]
    note = short_note(job)
    prompt = (PROMPT.replace("[INSERT TITLE HERE]", title or "")
              .replace("[INSERT TOOLS HERE]", st_["tool_block"])
              .replace("[INSERT MAP RULES HERE]", st_["map_rules"])
              .replace("[INSERT RANGE HERE]", f"{_stamp(lo)} to {_stamp(hi)}")
              .replace("[INSERT BUDGET HERE]", budget + st_["notes"] + note)
              .replace("[INSERT LOOK HERE]", LOOK_ASK if intro and "vox" in on else "")
              .replace("[INSERT EXTRA HERE]", st_["extra"])
              .replace("[INSERT TRANSCRIPT HERE]", "\n".join(rows)))
    hook = _system_hook(engine)
    if hook is not None:
        # token diet: the shared part as the system prompt (cached across the stretches), this stretch as the message
        user = (_STRETCH_HEAD.replace("[INSERT RANGE HERE]", f"{_stamp(lo)} to {_stamp(hi)}")
                .replace("[INSERT BUDGET HERE]", budget + note)
                + (LOOK_ASK if intro and "vox" in on else "") + "\n"
                + _TAIL.replace("[INSERT TRANSCRIPT HERE]", "\n".join(rows)))
    try:
        with _claude_kind(engine, "director", job=job):
            if hook is None:
                items = engine._json_items(prompt, max_tokens=max(4000, len(rows) * 300))
            else:
                with hook(st_["system"]):
                    items = engine._json_items(user, max_tokens=max(4000, len(rows) * 300))
    except SystemExit as e:
        engine.log(f"  director: {_stamp(lo)}-{_stamp(hi)} did not parse — {str(e)[:100]}")
        with _LOCKS_GUARD:                      # _draft notes it beside the draft (director_raw.failed.json)
            _FAILED.setdefault(str(job), []).append([round(float(lo), 1), round(float(hi), 1)])
        return []
    return [_kit_item(engine, x) for x in items if isinstance(x, dict) and x.get("tool")]


def _kit_item(engine, x: dict) -> dict:
    """A kit's scene type written where the tool belongs ({"tool": "spec_callout"}) is that graphic: GUNMETAL's planner did so
    for 120 of 155 cards, and every one of them was thrown away as an unknown tool (2026-12-17)."""
    tool = str(x.get("tool") or "").strip().lower()
    if tool in TOOLS or tool in ("text", "look", "vox"):
        return x
    kit = _kit(engine, getattr(engine, "_STYLE_NOW", "") or "")
    if kit:
        import kits
        if tool in (kits.KITS[kit].get("types") or {}):
            return dict(x, tool="graphic", type=tool)
    return x


def _time(engine, stream, rows: list, it: dict, clock: float = 1.0, end: bool = False):
    """Seconds where an item's words are spoken (or, end=True, where its end words finish). `rows` are the
    lines the director was shown — subtitle cues, or script sentences timed by word count, which `clock`
    turns into real seconds."""
    key_cue, key_words = ("end_cue", "end_words") if end else ("cue", "words")
    try:
        k = int(it.get(key_cue) or it.get("cue") or 0) - 1
    except (TypeError, ValueError):
        k = -1
    near = rows[k][0] / clock if 0 <= k < len(rows) else 0.0
    far = rows[k][1] / clock if 0 <= k < len(rows) else 1e9
    slack = 3.0 if clock == 1.0 else 12.0
    t = engine._find_line(stream, str(it.get(key_words) or ""), near, near - slack, far + slack, end=end)
    if t is None and 0 <= k < len(rows) and clock == 1.0:
        t = rows[k][1] if end else rows[k][0]
    return t


def _sha(text: str) -> str:
    return hashlib.sha1(str(text or "").encode("utf-8")).hexdigest()[:16]


def _made_from(engine, script: str, title: str, style: str, job: Path, chunks: list):
    """What a draft is made from — the script, the shared prompt (title, tools, rules, extra notes), every stretch's
    budget and the stretches themselves — or None. A re-draft keeps a stretch of the draft before only when all of it
    is the same (token diet)."""
    try:
        st_ = _static(engine, title, style, job)
        budgets = "\n".join(_budget(engine, style, c[2], (c[1] - c[0]) / 60, job) for c in chunks)
        return {"v": 1, "script": _sha(script), "system": _sha(st_["system"]), "budgets": _sha(budgets),
                "chunks": [[round(float(c[0]), 2), round(float(c[1]), 2), bool(c[2])] for c in chunks]}
    except Exception:                                        # noqa: BLE001 - then every stretch is drafted
        return None


def _remember(job: Path, raw_text: str, made_from: dict) -> None:
    """director_raw.meta.json: what the draft just written was made from, under its text's hash (the last 8)."""
    f = Path(job) / META_FILE
    try:
        try:
            meta = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        meta = meta if isinstance(meta, dict) else {}
        meta.pop(_sha(raw_text), None)
        meta[_sha(raw_text)] = made_from
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(dict(list(meta.items())[-8:]), indent=1), encoding="utf-8")
        tmp.replace(f)
    except OSError:
        pass


def _chunk_of(chunks: list, t: float) -> int:
    """The stretch a moment of the script clock falls in (as _ask picks its rows); the first or the last one outside."""
    for k, (lo, hi, _i) in enumerate(chunks):
        if lo - 0.01 <= t < hi:
            return k
    return 0 if t < chunks[0][0] else len(chunks) - 1


def _norm_words(s) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", str(s or "").lower()).split())


def _bare_chunks(sup: dict, rows: list, chunks: list):
    """The stretches that hold a sentence no footage of its own shows (supply.json "bare"): found by its first words
    in the script's sentences (the nearest to where its time puts it), else by its time; None when one cannot be
    placed (then every stretch is drafted again)."""
    total = float(rows[-1][1]) if rows else 0.0
    runtime = float(sup.get("runtime_s") or 0)
    k_ = total / runtime if runtime > 0 and total > 0 else 0.0
    texts = [_norm_words(r[2]) for r in rows]
    out = set()
    for b in sup.get("bare") or []:
        if not isinstance(b, dict):
            return None
        est = float(b.get("t") or 0) * k_ if k_ else None
        words = _norm_words(b.get("words") or b.get("text")).split()
        at = None
        for n in (6, 4, 3):
            probe = " ".join(words[:n])
            if not probe:
                break
            hits = [i for i, t in enumerate(texts) if probe in t]
            if hits:
                if est is None and len(hits) > 1:
                    return None
                at = min(hits, key=lambda i: abs(rows[i][0] - est)) if est is not None else hits[0]
                break
        if at is not None:
            t0 = float(rows[at][0])
        elif est is not None:
            t0 = est
        else:
            return None
        end = t0 + max(0.0, float(b.get("dur") or 0)) * (k_ or 1.0)
        out.add(_chunk_of(chunks, t0))
        out.add(_chunk_of(chunks, max(t0, end - 0.01)))
    return out


def _keep_on_redraft(job: Path, rows: list, chunks: list, made_from: dict) -> dict:
    """{stretch index: its items in the draft before} for the stretches a re-draft keeps — only while
    make_video._replan_for_short_footage drafts again for sentences no footage of their own shows (the footage is not
    short), from the same script, prompt, budgets and stretches as the draft before; a stretch that holds such a
    sentence, or that did not parse before, is drafted again. {} = every stretch."""
    job = Path(job)
    old_f = job / "director_raw.before_short.json"
    if not old_f.exists() or (job / "director.json").exists() or (job / "director_redraft.tried").exists():
        return {}
    try:
        sup = json.loads((job / "youtube" / "supply.json").read_text(encoding="utf-8"))
        old_text = old_f.read_text(encoding="utf-8")
        old = json.loads(old_text)
        meta = json.loads((job / META_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(sup, dict) or sup.get("short") or not sup.get("bare") or not isinstance(old, list) \
            or not isinstance(meta, dict) or meta.get(_sha(old_text)) != made_from:
        return {}
    own = {}
    for x in old:
        if not isinstance(x, dict):
            return {}
        if x.get("tool") == "look" and not x.get("cue"):
            k = 0                                            # the hook's look of the collage scenes
        else:
            try:
                c = int(x.get("cue")) - 1
            except (TypeError, ValueError):
                return {}
            if not 0 <= c < len(rows):
                return {}
            k = _chunk_of(chunks, float(rows[c][0]))
        own.setdefault(k, []).append(x)
    again = _bare_chunks(sup, rows, chunks)
    if again is None:
        return {}
    try:                                                     # what did not parse the first time is asked again too
        for lo, hi in json.loads((job / "director_raw.failed.json").read_text(encoding="utf-8")) or []:
            again.add(_chunk_of(chunks, float(lo)))
    except (OSError, ValueError, TypeError):
        pass
    if not again or len(again) >= len(chunks):
        return {}
    return {k: own.get(k, []) for k in range(len(chunks)) if k not in again}


def draft(engine, script: str, job: Path, style: str, title: str = "") -> list:
    """The director's raw plan, made from the script alone — so it runs while the voice is recorded.
    Cached in director_raw.json; plan() times it against the subtitles."""
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(str(job), threading.Lock())
    with lock:                    # the draft started beside the voice: a second caller waits for it
        return _draft(engine, script, job, style, title)


def _draft(engine, script: str, job: Path, style: str, title: str = "") -> list:
    if _v2_info(engine, style):
        # autostyle v2 (SPEC 7.4 D): the chapters exist now — each one's mood binds its grade and its music
        try:
            import autostyle
            autostyle.bind(engine, job, style)
        except Exception as e:                      # noqa: BLE001 - the look still renders, unbound
            engine.log(f"  director: the look's chapter binding failed — {type(e).__name__}: {str(e)[:100]}")
    raw = job / "director_raw.json"
    if raw.exists():
        try:
            return json.loads(raw.read_text(encoding="utf-8"))
        except ValueError:
            pass
    rows = sentences(script, float(getattr(engine, "WPM", 140)))
    if not rows:
        return []
    total = rows[-1][1]
    if not title and (job / "title.txt").exists():
        title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0]
    hook = hook_s(engine, style)
    chunk_s = _chunk_s(engine)
    chunks = _chunks(rows, total, hook, chunk_s)
    if chunk_s > CHUNK_S and total > hook + 40.0:
        try:
            engine.token_skipped("director.chunks", what=f"stretches of {chunk_s:.0f} s instead of {CHUNK_S:.0f} s",
                                 why="token saver")
        except Exception:                           # noqa: BLE001
            pass
    # token diet: a re-draft for sentences no footage shows asks again only for the stretches that hold one
    made_from = _made_from(engine, script, title, style, job, chunks) if _lever("DIRECTOR_REDRAFT") else None
    keep = _keep_on_redraft(job, rows, chunks, made_from) if made_from else {}
    todo = [k for k in range(len(chunks)) if k not in keep]
    if keep:
        engine.log(f"Claude: directing again only {len(todo)} of the {len(chunks)} stretch(es) — the ones with "
                   f"sentences no footage of their own shows; the other {len(keep)} keep their draft...")
    else:
        engine.log(f"Claude: directing the edit from the script — the first "
                   f"{'minute' if hook == INTRO_S else f'{hook / 60:.1f} minutes'} as the hook, "
                   f"then {len(chunks) - 1} stretch(es) side by side...")
    with ThreadPoolExecutor(max_workers=min(4, len(todo))) as ex:
        with _LOCKS_GUARD:
            _FAILED.pop(str(job), None)
        parts = list(ex.map(lambda c: _ask(engine, title, rows, c[0], c[1], c[2], style, job),
                            [chunks[k] for k in todo]))
    got = dict(zip(todo, parts))
    items = [x for k in range(len(chunks)) for x in (keep[k] if k in keep else got[k])]
    items = [dict(x, _rows="script") for x in items]
    raw_text = json.dumps(items, indent=1, ensure_ascii=False)
    raw.write_text(raw_text, encoding="utf-8")
    if made_from:
        _remember(job, raw_text, made_from)
    # the stretches that came back empty because they did not parse: a whole draft is judged by them
    # (make_video._replan_for_short_footage keeps the plan before when a re-draft lost a stretch)
    with _LOCKS_GUARD:
        failed = _FAILED.pop(str(job), [])
    failed_f = job / "director_raw.failed.json"
    if failed:
        failed_f.write_text(json.dumps(failed), encoding="utf-8")
    else:
        failed_f.unlink(missing_ok=True)
    return items


def _cut_words(v, n: int) -> str:
    """Text cut to n characters at a word boundary, a figure or a range kept whole: "odhad: 600 000 až 1 000 000"
    is never cut to "odhad: 600 000 až 1"."""
    t = re.sub(r"\s+", " ", str(v or "")).strip()
    if len(t) <= n:
        return t
    fig = r"\d{1,3}(?: \d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*"
    glued = re.sub(rf"(?:{fig})(?:\s*(?:[-–—]|\b(?:až|do|to|bis|and|und|i|a|lub|or|nebo)\b)\s*(?:{fig}))?",
                   lambda m: m.group(0).replace(" ", "\u00a0"), t, flags=re.I)
    head = glued[:n + 1].rsplit(" ", 1)[0] if " " in glued[:n + 1] else glued[:n]
    # a cut never ends on a dangling little word: "…gescheiterte Einreise mit" -> "…gescheiterte Einreise"
    for _ in range(2):
        last = head.rsplit(" ", 1)
        if len(last) == 2 and re.fullmatch(r"[^\W\d_]{1,3}", last[1]) and last[1].islower():
            head = last[0]
    return head.rstrip(" ,;:–-").replace("\u00a0", " ")


def as_label(it: dict, lang: str = ""):
    """The text label a scene becomes when there is no room for the scene itself — or None. `lang`: the video's
    language, which writes the figures (80 000 in Czech, 80,000 in English)."""
    tool, kind = it.get("tool"), str(it.get("type") or "")
    clean = _cut_words
    if tool == "graphic" and kind == "number":
        # the figure the number scene itself would have shown (docgfx.figure): one plain number, or the range as
        # stated — never a midpoint, never English commas in a Czech video; the sub drops what the figure says
        try:
            import docgfx
            f = docgfx.figure(it.get("value"), it.get("prefix"), it.get("suffix"), lang,
                              context=f"{it.get('context') or ''} {it.get('unit') or ''}")
            if f is None:
                return None
            big = f.get("text") or f"{f['prefix']}{docgfx.fig(f['value'], f['decimals'], lang, f['group'])}{f['suffix']}"
            ctx = docgfx.without(it.get("context"), big, lang) if f.get("text") else it.get("context")
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            return None
        return {"style": "number", "text": big, "sub": clean(" ".join(x for x in (it.get("unit"), ctx) if x), 44)}
    if tool == "graphic" and kind == "social" and it.get("from") and it.get("to"):
        verb = "UNFOLLOWED" if str(it.get("action") or "unfollow") == "unfollow" else "FOLLOWED"
        return {"style": "phrase", "text": verb, "sub": clean(f"{it.get('from')} · {it.get('to')}", 44)}
    if tool == "graphic" and kind == "chart":
        bars = [b for b in (it.get("bars") or []) if isinstance(b, dict)]
        hl = it.get("highlight") if isinstance(it.get("highlight"), int) else 0
        if not bars:
            return None
        b = bars[hl if 0 <= hl < len(bars) else 0]
        unit = clean(it.get("unit"), 10)
        # a chart with a money sign ("prefix": "$", the ledger chart) keeps it, and a short money unit sits on the
        # figure: "$800m", never "800 m" (read as metres in the DECLASSIFIED test); charts without a prefix as before
        pre = clean(it.get("prefix"), 3)
        if unit[:1] in "$£€¥" and not pre:              # "$m" written as the unit: the sign goes in front ("800$m")
            pre, unit = unit[:1], unit[1:].strip()
        gap = "" if pre and re.fullmatch(r"(?i)bn|m|k|tn|mn", unit) else (" " if unit[:1].isalpha() else "")
        return {"style": "number", "text": f"{pre}{clean(b.get('value'), 12)}{gap}{unit}",
                "sub": clean(f"{b.get('label') or ''} · {it.get('title') or ''}".strip(" ·"), 44)}
    if tool == "graphic" and kind == "dateline":
        return {"style": "date", "text": clean(it.get("date") or it.get("place"), 30),
                "sub": clean(it.get("place") if it.get("date") else it.get("note"), 44)} if (it.get("date") or it.get("place")) else None
    if tool == "graphic" and kind in ("pivot", "question") and it.get("line"):
        line = re.sub(r"\s+", " ", str(it.get("line"))).strip()
        return {"style": "phrase", "text": line.upper(), "sub": ""} if len(line) <= 34 else None
    if tool in ("spotlight", "strip", "matchcut", "textcut") and it.get("subject"):
        return {"style": "name", "text": clean(it.get("subject"), 30).upper(), "sub": ""}
    if tool == "press" and it.get("year"):
        return {"style": "date", "text": clean(it.get("year"), 12), "sub": clean(it.get("claim"), 44)}
    if tool == "graphic" and kind == "place" and it.get("place"):
        return {"style": "place", "text": clean(it.get("place"), 30).upper(), "sub": clean(it.get("sub"), 44)}
    if tool == "map" and it.get("title"):
        return {"style": "place", "text": clean(it.get("title"), 30).upper(), "sub": clean(it.get("subtitle"), 44)}
    return None


LABEL_KINDS = ("date", "number", "place", "name")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_NUM_WORDS = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
              "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty",
              "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million", "billion",
              "dozen", "half"}


def label_facts(items: list, script: str, figure_notes: bool = False) -> list:
    """Only labels that state a fact, each once (the pop-up boxes): a date or a figure holds a digit, a month or a number
    word; a name or a place is a proper name — each of its words is capitalised somewhere in the script mid-sentence.
    (The first Osmond render with boxes showed "YEARS OF STRUGGLE", "NEXT CHAPTER" as a date, "TEENAGER" as a figure,
    "MENTAL HEALTH ADVOCACY" as a place and MARIE OSMOND five times.)"""
    fold = lambda s: unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    proper = set()
    for m in re.finditer(r"[^\W\d_][\w'’-]*", script or ""):
        before = (script[:m.start()].rstrip() or ".")[-1]
        if m.group()[0].isupper() and before not in ".!?\"“”:;\n—–-":
            proper.add(fold(m.group()))
    seen, out = set(), []
    for x in items:
        if not isinstance(x, dict):
            continue
        kind, text = str(x.get("style") or "phrase").lower(), fold(x.get("text"))
        words = re.findall(r"[a-z]+", text)
        if "subscribe" in words:                     # the narrator's sign-off is not a fact on screen
            continue
        if kind in ("date", "number"):
            # a bare figure ("22") says nothing on its own: a figure needs its unit, a date may be a year
            ok = bool(re.search(r"\d", text)) and not (kind == "number" and re.fullmatch(r"[\d\s.,]+", text)) or any(w[:3] in _MONTHS and len(w) >= 3 for w in words) \
                or any(w in _NUM_WORDS for w in words)
            # figure_notes (a style that draws a figure's note under it, labels.kinds.number.sub "below"): a bare
            # figure with its note ("600" / "nuclear missiles") says what it counts
            if not ok and figure_notes and kind == "number" and str(x.get("sub") or "").strip() and re.search(r"\d", text):
                ok = True
        elif kind in ("name", "place") and proper:
            ok = all(w in proper for w in words if len(w) > 2 and w not in ("the", "and", "von", "van", "del"))
        else:
            ok = True
        key = " ".join(re.findall(r"[a-z0-9]+", text)) or text
        if kind == "name" and len(words) >= 2:
            key = f"name {words[0]} {words[-1]}"         # MICHAEL BRYAN BLOSIL is MICHAEL BLOSIL
        if ok and key not in seen:
            seen.add(key)
            out.append(x)
    return out


_MONTH_RE = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
_FILL = [   # (pattern, kind, how the box reads) — the strongest first; each spoken word is used once
    (_MONTH_RE + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+((?:19|20)\d\d)\b", "date", lambda m: f"{m.group(0).split()[0]} {m.group(1)}, {m.group(2)}"),
    (_MONTH_RE + r",?\s+((?:19|20)\d\d)\b", "date", lambda m: f"{m.group(0).split()[0].rstrip(',')} {m.group(1)}"),
    (r"\$\s?(\d[\d,.]*)\s*(million|billion|thousand)?", "number", lambda m: f"${m.group(1).rstrip('.,')} {m.group(2) or ''}".strip()),
    (r"\b(\d{1,3}) years old\b", "number", lambda m: f"{m.group(1)} YEARS OLD"),
    (r"\bat the age of (\d{1,3})\b|\bage (\d{1,3})\b", "number", lambda m: f"AGE {m.group(1) or m.group(2)}"),
    (r"\b(?:from|between) ((?:19|20)\d\d) (?:to|and|until) ((?:19|20)\d\d)\b", "date", lambda m: f"{m.group(1)}–{m.group(2)}"),
    (r"\b((?:19|20)\d\d)\b(?!s)", "date", lambda m: m.group(1)),
    (r"\b(?:for|after|spent|lasted) (\d{1,3}) years\b|\b(\d{1,3}) years (?:together|later|ago|apart|of)\b", "number",
     lambda m: f"{m.group(1) or m.group(2)} YEARS"),
    (r"\b((?:19|20)\d0s)\b", "date", lambda m: m.group(1)),
]


def label_fillers(cues: list) -> list:
    """Pop-up boxes read straight off the subtitles (which keep the spoken figures as digits): a full date, a month and
    year, a sum, an age, a span of years, a year, a count of years, a decade — on the moment it is said, as spares behind
    the director's own boxes (filler: True), for the half-minutes the director left empty. Nothing is made up: the box
    says what the voice says. (The Osmond director offered 57 labels for 30 minutes, about half of them vague.)"""
    text, at = "", []
    for st, en, txt in cues:
        t = re.sub(r"\s+", " ", str(txt or "")).strip()
        if not t:
            continue
        if text:
            text += " "
            at.append(st)
        for k in range(len(t)):
            at.append(st + (en - st) * k / max(1, len(t)))
        text += t
    used, out = [], []
    for pat, kind, read in _FILL:
        for m in re.finditer(pat, text, flags=re.I):
            a, b = m.span()
            if any(a < y and x < b for x, y in used):
                continue
            used.append((a, b))
            out.append({"t": round(at[a], 2), "dur": 3.2, "style": kind, "text": read(m).upper(), "sub": "",
                        "spare": True, "filler": True})
    return sorted(out, key=lambda x: x["t"])


def labels_per_min(items: list, per_min: float, only=None, prefer=None) -> list:
    """At most `per_min` labels a minute (look.labels.per_min — the pop-up boxes, two a minute), spread evenly: the
    video is cut into stretches of 60 / per_min seconds (two a minute: 0:00-0:30, 0:30-1:00, ...) and each stretch shows
    at most one, aimed one stretch after the last one shown (the first at the middle of its stretch) — of those within
    35 % of a stretch of that aim the kind shown least so far, then the nearest, then a date, a figure, a place, a
    name — never within 8 s of the one before. `only`: the kinds that may be shown at all.
    (The first cut took the earliest label and then the next one 15 s on: a 1-minute test showed "2014" at 0:00 and
    nothing until 0:58.)"""
    keep = {str(k).lower() for k in only} if only else None
    items = [x for x in items if isinstance(x, dict) and (keep is None or str(x.get("style") or "phrase").lower() in keep)]
    # prefer (look.labels.prefer, ROADSIDE's prices): a label of these kinds that carries its note wins its stretch
    pref = {str(k).lower() for k in (prefer or [])}
    first = lambda x: not (str(x.get("style") or "phrase").lower() in pref and str(x.get("sub") or "").strip())
    if per_min <= 0 or not items:
        return items
    span = 60.0 / per_min
    at = lambda x: float(x.get("t") or 0)
    kind = lambda x: str(x.get("style") or "phrase").lower()
    order = lambda k: LABEL_KINDS.index(k) if k in LABEL_KINDS else len(LABEL_KINDS)
    chosen, used, prev = [], {}, -0.5 * span
    for i in range(int(max(at(x) for x in items) // span) + 1):
        lo = i * span
        aim = min(max(prev + span, lo), lo + span)              # a steady beat: one stretch after the last one shown
        ok = [x for x in items if lo <= at(x) < lo + span and all(abs(at(x) - at(y)) >= 8.0 for y in chosen)]
        if ok:
            best = min(ok, key=lambda x: (first(x), abs(at(x) - aim) > 0.35 * span, bool(x.get("spare")) + bool(x.get("filler")),
                                          used.get(kind(x), 0), abs(at(x) - aim), order(kind(x))))
            prev = at(best)
            chosen.append(best)
            used[kind(best)] = used.get(kind(best), 0) + 1
    return sorted(chosen, key=at)


def plan(engine, srt: Path, job: Path, style: str, title: str = "") -> dict:
    """Direct the video and write every tool's moments. Cached in director.json."""
    out = job / "director.json"
    if out.exists():
        try:
            return json.loads(out.read_text(encoding="utf-8"))
        except ValueError:
            pass
    cues = engine._parse_srt_full(srt.read_text(encoding="utf-8"))
    if not cues:
        return {}
    total = cues[-1][1]
    script = (job / "script.txt").read_text(encoding="utf-8") if (job / "script.txt").exists() else ""
    items = draft(engine, script, job, style, title) if script else []
    rows = sentences(script, float(getattr(engine, "WPM", 140)))
    clock = (rows[-1][1] / total) if rows and total > 0 else 1.0
    clock = clock if 0.5 <= clock <= 2.0 else 1.0
    clock = clock if clock != 1.0 else 1.0000001     # script rows: always the wide search
    stream = engine._spoken_stream(cues)
    look = next((x for x in items if x.get("tool") == "look"), {})
    g2 = ((_v2_info(engine, style).get("auto") or {}).get("genome") or {})
    if g2:
        # autostyle v2: the collage scenes wear the film's own accent; the world's stage and paper when the
        # director gave none (vox_scenes/look.json)
        look = dict(look or {"tool": "look"})
        acc = str(((g2.get("palette") or {}).get("accent")) or "")
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", acc):
            look["accent"] = acc
        for k in ("stage", "paper"):
            if not str(look.get(k) or "").strip() and str((g2.get("vox") or {}).get(k) or "").strip():
                look[k] = str(g2["vox"][k])
    hook = hook_s(engine, style)
    # time every item, keep scenes apart, labels off the scenes
    scenes, labels = [], []
    for it in items:
        tool = str(it.get("tool")).lower()
        if tool == "look":
            continue
        t = _time(engine, stream, rows, it, clock)
        if t is None:
            continue
        t = float(t)
        it["_w"] = round(t, 2)                       # when its words are said — what the modules time on
        if tool == "vox":
            t1 = _time(engine, stream, rows, it, clock, end=True)
            if t1 is None or t1 - t < 5.0:
                continue
            it["_t"] = round(max(0.0, t - 0.12), 2)
            # a collage in the hook is a beat, not a chapter: the minute has more to show
            it["_end"] = round(min(float(t1) + 0.35, t + (11.0 if t < hook else 16.0), total - 0.5), 2)
        elif tool == "text":
            it["_t"] = it["_w"]
            labels.append(it)
            continue
        elif tool in DURATION:
            dur = _graphic_s(engine, style, it) if tool == "graphic" else DURATION[tool]
            if tool == "graphic" and it.get("type") == "quote" and len(str(it.get("quote") or "")) <= 40:
                dur = 4.6                              # three words need no seven seconds
            lead = LEAD[tool]
            if tool == "map" and str(it.get("shot") or "").lower() == "zoom":
                dur, lead = ZOOM_DUR, ZOOM_LEAD     # the dive starts earlier and lands on the place's name
            elif tool == "map" and str(it.get("shot") or "").lower() in FX_DUR:
                dur, lead = FX_DUR[str(it["shot"]).lower()], FX_LEAD[str(it["shot"]).lower()]
            if tool == "matchcut" and _landmark(engine, style):
                # the landmark run: 11 photos x 3 frames, then the held landing; a scenic montage runs a little longer
                dur, lead = (4.9, 0.3) if str(it.get("mode") or "").lower() == "scenic" else (3.4, 0.4)
            it["_t"] = round(max(0.0, t - lead), 2)
            it["_end"] = round(it["_t"] + dur, 2)
        else:
            continue
        scenes.append(it)
    scenes.sort(key=lambda x: x["_t"])
    # a dateline on the same moment as a map: the map says the date in its subtitle, and the dateline goes
    for dl in [x for x in scenes if x["tool"] == "graphic" and x.get("type") == "dateline"]:
        mp = next((x for x in scenes if x["tool"] == "map" and abs(x["_w"] - dl["_w"]) <= 6.0), None)
        if mp is not None and (dl.get("date") or "").strip():
            years = set(re.findall(r"\b\d{4}\b", str(dl.get("date"))))
            if not (years and years & set(re.findall(r"\b\d{4}\b", str(mp.get("subtitle") or "")))):
                mp["subtitle"] = " · ".join(v for v in (str(dl.get("date") or "").strip(),
                                                        str(mp.get("subtitle") or "").strip()) if v)[:60]
            scenes.remove(dl)
            engine.log(f"  director: the date {dl.get('date')!r} rides on the map at {_stamp(mp['_w'])}")
    # autostyle v2 (SPEC 7.7): the look's signature devices, counted over the WHOLE film (the stretches were directed
    # side by side and never saw each other): beyond max, or closer than min_gap_s, a scene goes (it may become a
    # label); pivots stay at most one per three minutes. The rest get a rank boost, no same-tool penalty and priority
    # over the share cap; a device under its min is promoted from the scenes left out. Every other look: unchanged.
    v2 = bool(_v2_info(engine, style))
    sigs = sorted(_sig_specs(engine, style), key=lambda s: not s["sub"]) if v2 else []
    sig_lost = []

    def sig_of(x):
        return next((s for s in sigs if _sig_match(s, x)), None)
    if v2:
        for s in sigs:
            last, n = None, 0
            for x in [x for x in scenes if sig_of(x) is s]:
                if n >= s["max"] or (last is not None and x["_w"] - last < s["min_gap_s"]):
                    scenes.remove(x)
                    sig_lost.append(x)
                    continue
                last, n = x["_w"], n + 1
        if not any(s["tool"] == "graphic" and s["sub"] == "pivot" for s in sigs):
            cap_n, last, n = max(1, int(total // 180.0)), None, 0
            for x in [x for x in scenes if x["tool"] == "graphic" and x.get("type") == "pivot"]:
                if n >= cap_n or (last is not None and x["_w"] - last < 180.0):
                    scenes.remove(x)
                    sig_lost.append(x)
                    continue
                last, n = x["_w"], n + 1
        if sig_lost:
            engine.log(f"  director: {len(sig_lost)} signature / pivot scene(s) over their count or too close — "
                       + ", ".join(f"{x['tool']}@{_stamp(x['_t'])}" for x in sig_lost[:8]))
    # overlapping scenes: the more telling tool keeps its moment (a map before a dateline on the same
    # words, a collage before a photo); the other may slide a few seconds later if its sentence runs on
    # a real photo of the person is worth as much as a graphic (viewers stay for faces); objects and pages a little less
    rank = {"map": 4.5, "vox": 4.5, "graphic": 4, "spotlight": 4, "object": 3.5, "headline": 3.5, "strip": 4.6, "press": 4.2, "matchcut": 4.8, "textcut": 4.4}
    # a channel may weigh its tools itself (pacing.rank): on ALMANAC the kit's templates ARE the format, and a map on
    # the same cue took the opening reel and the first name bar of its first test video (the map became a label)
    try:
        rank.update({str(k): float(v) for k, v in (_pace(engine, style).get("rank") or {}).items()})
    except (TypeError, ValueError, AttributeError):
        pass

    def what(x):
        """The thing a scene shows, to catch the same thing twice (three objects of one car)."""
        key = x.get("things") or x.get("subject") or ""
        if not key and isinstance(x.get("places"), list) and x["places"] and isinstance(x["places"][0], dict):
            key = x["places"][0].get("name") or ""
        if isinstance(key, list):
            key = " ".join(str(k) for k in key[:1])
        stop = {"the", "and", "with", "photo", "car", "race", "racing", "number", "real", "old", "new", "image"}
        return {w for w in re.findall(r"[a-z0-9]+", str(key or "").lower()) if len(w) > 1 and w not in stop}

    def same(a, b):
        return bool(a and b) and len(a & b) / min(len(a), len(b)) >= 0.6

    near_s = max(15.0, min(60.0, total / 4.0))      # "nearby" in a one-minute video is a quarter of it

    # How much a scene loses for every nearby scene of its own kind. The default keeps a
    # documentary varied, but on a channel whose FORMAT is motion graphics it turned the
    # fourth graphic in half a minute negative and dropped it: PULSE asked for a graphic
    # every ten seconds and got eight in the whole video. A style sets its own appetite.
    same_pen = float(_pace(engine, style).get("same_tool_penalty") or 1.6)

    def worth(x):
        # variety: every scene of the same kind already kept nearby is worth less than a new kind — except the
        # step cards of a routine, which are its structure: every step gets its card
        near = [k for k in kept if abs(k["_t"] - x["_t"]) < near_s]
        if x["tool"] == "graphic" and x.get("type") in ("step", "card"):
            return (5.0 if x.get("type") == "step" else 4.6) - same_pen * sum(
                1 for k in near if k["tool"] == "graphic" and k.get("type") == x.get("type") == "card")
        sg = sig_of(x) if v2 else None
        if sg is not None:
            # a signature device is the film's identity: boosted, and never penalised for coming back (its own
            # max / min_gap_s were already enforced above)
            score = rank.get(x["tool"], 1) + (2.0 if sg["role"] == "hero" else 1.0)
        else:
            score = rank.get(x["tool"], 1) - same_pen * sum(1 for k in near if k["tool"] == x["tool"])
        # a strip of photos of the main person and, later, a spotlight of them are different scenes; two strips are not
        pool = [k for k in kept if (k["tool"] == x["tool"]) or (x["tool"] not in ("strip", "press", "matchcut", "textcut") and k["tool"] in ("object", "spotlight"))]
        if any(same(what(k), what(x)) for k in pool):
            score -= 4.0                      # the same thing again
        if on_bare(x):
            score += BARE_BOOST[x["tool"]]    # a sentence no real footage of its own subject shows (literal footage)
        elif lit and x.get("tool") in LIT_PENALTY:
            score -= LIT_PENALTY[x["tool"]] * on_lit(x)    # it would hide footage of its own sentence's subject
        return score

    # real footage and text labels need room too: scenes may cover at most this share of each stretch
    # how much of the video scenes may cover (style pacing: a footage-rich gaming edit wants less than a documentary)
    pace = _pace(engine, style)
    cap_hook, cap_body = float(pace.get("scene_share_hook") or 0.62), float(pace.get("scene_share_body") or 0.42)
    # pacing.scene_share_local (DECLASSIFIED, boss 2026-11-11): the film is weighed where each scene falls too — a
    # stretch whose own clips cannot fill it keeps the scenes proposed there past the share (up to SHORT_CAP_*), where the
    # stretch as a whole had footage enough (Hughes: the last minute's quote, figure and chart dropped "for room", then
    # a crane shot held 14 s and a ship photo came back four times)
    local_foot = local_footage(job, total) if pace.get("scene_share_local") else []
    local_kept = []
    # short footage (youtube/supply.json, written once the clips are cut): the scenes take the room the footage cannot
    # fill, so the timeline never has to show a shot twice (Robin 2026-10-04 — a repeat is worse than one more scene)
    short = footage_short(job, total)
    if short:
        was = (cap_hook, cap_body)
        cap_hook = max(cap_hook, min(SHORT_CAP_HOOK, short["need"]))
        cap_body = max(cap_body, min(SHORT_CAP_BODY, short["need"]))
        engine.log(f"  director: footage is short ({short['seconds']:.0f} s of real clips for a {total:.0f} s film) — "
                   f"scenes may cover {cap_hook:.0%} / {cap_body:.0%} of each stretch (was {was[0]:.0%} / {was[1]:.0%})")
    # literal footage: the sentences without footage of their own subject (supply.json "bare") — their scenes first
    bare = bare_spans(engine, job, stream, total)

    def on_bare(x):
        w_ = float(x.get("_w", x.get("_t", 0)))
        return bool(bare) and x.get("tool") in BARE_BOOST and any(a <= w_ <= b for a, b, _ in bare)
    if bare:
        engine.log(f"  director: {len(bare)} sentence(s) have no real footage of their own subject — a real photo, map "
                   f"or headline on them comes first")
    # ...and the sentences real footage of their own subject shows: scenes kept off them (LIT_PENALTY)
    lit = bare_spans(engine, job, stream, total, key="lit") if os.environ.get("DIRECTOR_LIT", "1") != "0" else []

    def on_lit(x):
        """The share of a scene's length that lies on sentences with footage of their own subject, each weighed by how
        much of its sentence its clips can fill (about 4 s a clip)."""
        a0, b0 = float(x.get("_t", 0)), float(x.get("_end", 0))
        if b0 <= a0 or not lit:
            return 0.0
        got = 0.0
        for a, b, beat in lit:
            ov = max(0.0, min(b, b0) - max(a, a0))
            if ov > 0:
                fill = min(1.0, 4.0 * float(beat.get("clips") or 1) / max(1.0, b - a))
                got += ov * fill
        return min(1.0, got / (b0 - a0))
    if lit:
        hid = [x for x in scenes if x.get("tool") in LIT_PENALTY and on_lit(x) >= 0.5]
        engine.log(f"  director: {len(lit)} sentence(s) have real footage of their own subject — scenes kept off them"
                   + (f" ({len(hid)} scene(s) mostly on them: "
                      + ", ".join(f"{x['tool']}@{_stamp(x['_t'])}" for x in hid[:6]) + ")" if hid else ""))

    chunk_s = _chunk_s(engine)                  # (the saver's longer stretches, as _draft cut them)

    def share_cap(t):
        return cap_hook if t < hook or total <= hook + 40.0 else cap_body

    def covered(t):
        if total <= hook + 40.0:             # a short video is all hook: one stretch
            lo, hi = 0.0, total
        else:
            lo = 0.0 if t < hook else hook + chunk_s * math.floor((t - hook) / chunk_s)
            hi = min(total, hook if t < hook else lo + chunk_s)
        span = max(1.0, hi - lo)
        used = sum(max(0.0, min(k["_end"], hi) - max(k["_t"], lo)) for k in kept)
        return used / span, span

    # a graphic of a type the channel never draws (look.docgfx.skip) is not a scene at all: it must not take the room a
    # drawn one needs (ROADSIDE's sample: a "pivot" on "Number one." kept, docgfx skipped it, the price card dropped)
    _dg = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}).get("docgfx") or {}
    _skip = {str(s).lower() for s in (_dg.get("skip") or [])} if isinstance(_dg, dict) else set()
    if _skip:
        scenes = [x for x in scenes if not (x.get("tool") == "graphic" and str(x.get("type") or "").lower() in _skip)]
    kept, dropped, todo, lost = [], [], list(scenes), []
    lost.extend(sig_lost)                       # v2 extras: their figure / name / place may still become a label
    if total < 90.0:
        # a short video opens on its strongest real picture: a map in its first seconds becomes a place label
        for x in [x for x in todo if x["tool"] == "map" and x["_t"] < 5.0]:
            todo.remove(x)
            lost.append(x)
            dropped.append(f"map@{_stamp(x['_t'])} (a short video opens on real footage)")
    while todo:
        it = max(todo, key=lambda x: (worth(x), -x["_t"]))
        todo.remove(it)
        if worth(it) < -1.5:
            dropped.append(f"{it['tool']}@{_stamp(it['_t'])}")
            continue
        length = it["_end"] - it["_t"]
        share, span = covered(it["_t"])
        if share + length / span > share_cap(it["_t"]) + (0.14 if (v2 and sig_of(it) is not None) or on_bare(it)
                                                          else 0.02):
            ceiling = SHORT_CAP_HOOK if it["_t"] < hook or total <= hook + 40.0 else SHORT_CAP_BODY
            if not (local_foot and share + length / span <= ceiling
                    and locally_bare(local_foot, kept, it["_t"], it["_end"], total) >= 0.6 * length):
                dropped.append(f"{it['tool']}@{_stamp(it['_t'])} (room for footage)")
                lost.append(it)
                continue
            local_kept.append(it)
        # the hook cuts from scene to scene; later the footage breathes between them
        gap = 0.4 if it["_t"] < hook else 1.0
        # a kit graphic that would run past the end plays shortened, down to what the kit still plays in full
        floor = _graphic_min_s(engine, style, it)
        for shift in (0.0, 1.0, 2.0, 3.0, 4.5):
            a, b = it["_t"] + shift, it["_end"] + shift
            if b > total - 0.3 and floor and a + floor <= total - 0.3:
                b = round(total - 0.3, 2)
            if b <= total - 0.3 and not any(a < k["_end"] + gap and k["_t"] < b + gap for k in kept):
                if shift or b - a < length - 0.01:
                    it = dict(it, _t=round(a, 2), _end=round(b, 2), _w=round(it["_w"] + shift, 2))
                    if b - a < length - 0.01:
                        it["dur"] = round(b - a, 2)          # kits.generate plays it this long
                kept.append(it)
                break
        else:
            dropped.append(f"{it['tool']}@{_stamp(it['_t'])}")
            lost.append(it)
    for s in sigs:
        # a signature device under its minimum: the scenes of it left out come back where there is room (the share
        # cap does not stop them; scenes still never overlap)
        have = [k for k in kept if sig_of(k) is s]
        for x in sorted((x for x in lost if sig_of(x) is s), key=lambda x: x["_t"]):
            if len(have) >= s["min"]:
                break
            if any(abs(x["_w"] - k["_w"]) < s["min_gap_s"] for k in have):
                continue
            gap = 0.4 if x["_t"] < hook else 1.0
            for shift in (0.0, 1.0, 2.0, 3.0, 4.5):
                a, b = x["_t"] + shift, x["_end"] + shift
                if b <= total - 0.3 and not any(a < k["_end"] + gap and k["_t"] < b + gap for k in kept):
                    y = dict(x, _t=round(a, 2), _end=round(b, 2), _w=round(x["_w"] + shift, 2)) if shift else x
                    kept.append(y)
                    have.append(y)
                    lost.remove(x)
                    engine.log(f"  director: signature {s['device']} promoted at {_stamp(a)} (its minimum is {s['min']})")
                    break
        if len(have) < s["min"]:
            engine.log(f"  director: signature {s['device']}: {len(have)} of its minimum {s['min']} — the narration "
                       f"gave it no more beats")
    local_in = [k for k in kept if any(k.get("tool") == x.get("tool") and k.get("words") == x.get("words")
                                       and abs(k["_t"] - x["_t"]) <= 5.0 for x in local_kept)]
    if local_in:
        engine.log(f"  director: {len(local_in)} scene(s) kept past the share where the footage around them runs out — "
                   + ", ".join(f"{x['tool']}@{_stamp(x['_t'])}" for x in local_in[:8]))
    # literal footage — the literal fallback, without a new draft: a bare sentence still without a scene of its own gets
    # a real photo of the person it is about (spotlight), else the real page of the event it reports (headline, or an
    # old newspaper on a press channel) — never another sentence's footage. Dubai 2026-10-04: "Dubai World asked
    # creditors to delay billions in debt" got nothing, and the "828 meters" graphic was held 7.7 s over it
    if bare and os.environ.get("DIRECTOR_LIT", "1") != "0":          # DIRECTOR_LIT=0: no penalty, no fallback
        on_ = tools_on(engine)
        try:
            lang_ = str(engine._job_language(job, style) or "")
        except Exception:                                   # noqa: BLE001 - English then
            lang_ = ""
        english = not lang_ or lang_.lower().startswith(("en", "english"))
        added = []
        for a, b, beat in bare:
            if _bare_cover(kept, a, b) >= 0.5:
                continue                    # a scene of its own (or most of one) already carries the sentence
            person = str(beat.get("person") or "").strip()
            subj = re.sub(r"^\s*illustrative of [^:]*:\s*", "", str(beat.get("subject") or ""), flags=re.I).strip()
            years = [int(y) for y in re.findall(r"\b(1[89]\d\d|20[0-4]\d)\b", f"{subj} {beat.get('text') or ''}")]
            words = str(beat.get("words") or "")
            # a person already shown in a photo scene of this film gets the event's page instead (never the same
            # face twice: FBI sim 2026-10-04 put two Hanssen spotlights 17 s apart)
            shown = person and any(k.get("tool") in ("spotlight", "strip", "matchcut", "textcut")
                                   and engine._fold(person).split()[-1] in engine._fold(str(k.get("subject") or ""))
                                   for k in kept)
            if person and "spotlight" in on_ and not shown:
                x = {"tool": "spotlight", "words": words, "subject": person, "person": True,
                     "query": " ".join(f"{person} {subj}".split()[:10])}
            elif subj and "press" in on_ and years and min(years) < 1995:
                x = {"tool": "press", "words": words, "subject": subj[:80], "year": str(min(years)),
                     "query": " ".join(subj.split()[:12]),
                     "claim": (str(beat.get("text") or "") if english else subj)[:240]}
            elif subj and "headline" in on_:
                x = {"tool": "headline", "words": words, "kind": "news", "query": " ".join(subj.split()[:12]),
                     "claim": (str(beat.get("text") or "") if english else subj)[:240], "lang": "en"}
            else:
                continue
            w_ = a + 0.6
            gap = 0.4 if w_ < hook else 1.0
            # on its words, or just after a scene that runs into the sentence's first seconds (the "828 meters" graphic
            # ran 1.5 s into "Dubai World asked creditors") — as long as it still lands 1.5 s on its sentence
            starts = [max(0.0, w_ - LEAD[x["tool"]] + sh) for sh in (0.0, 0.5, 1.0, 1.5, 2.0)]
            starts += sorted(k["_end"] + gap for k in kept if a - 2.0 <= k["_end"] <= b)
            for t0 in starts:
                t1 = t0 + DURATION[x["tool"]]
                if t0 > b - 1.5:
                    continue
                if t1 <= total - 0.3 and not any(t0 < k["_end"] + gap and k["_t"] < t1 + gap for k in kept):
                    y = dict(x, _w=round(max(w_, t0 + LEAD[x["tool"]]), 2), _t=round(t0, 2), _end=round(t1, 2))
                    kept.append(y)
                    added.append(y)
                    break
        if added:
            engine.log(f"  director: {len(added)} bare sentence(s) given their literal fallback — "
                       + ", ".join(f"{x['tool']}@{_stamp(x['_t'])} ({str(x.get('subject') or x.get('query'))[:40]})"
                                   for x in added[:6]))
    kept.sort(key=lambda x: x["_t"])
    toks = lambda v: set(re.findall(r"[a-z0-9]+", engine._fold(str(v or "")))) - {"the", "of", "and"}
    # DISCOVERY (look.photofx.spot_move "card"): a person's spotlight becomes a card with the name typed on it — it
    # gets no name label, and no label sits on it (the first test put "MEASURED TO THE MILLIMETRE" over a card)
    _fx = ((engine.STYLE_INFO.get(style) or {}).get("look") or {}).get("photofx")
    carded = (lambda x: x["tool"] == "spotlight" and x.get("person")) \
        if isinstance(_fx, dict) and str(_fx.get("spot_move") or "").lower() == "card" else (lambda x: False)
    # a spotlight names its person, as a documentary does, unless a label already says who it is
    for sp in [x for x in kept if x["tool"] in ("spotlight", "strip", "matchcut") and x.get("subject")
               and not (x["tool"] == "matchcut" and _landmark(engine, style)) and not carded(x)]:
        name = re.sub(r"\s+", " ", str(sp["subject"])).strip()
        if len(name.split()) <= 4 and not any(abs(x["_t"] - sp["_w"]) < 4.0 and x.get("style") == "name"
                                              and toks(x.get("text")) & toks(name) for x in labels):
            labels.append({"tool": "text", "style": "name", "text": name.upper(), "sub": "", "_t": sp["_w"] + 0.4,
                           "_w": sp["_w"] + 0.4, "_rank": 1})
    # a scene left out for room still had words worth seeing: its figure, date, name or place becomes a label
    have = {str(x.get("text") or "").strip().lower() for x in labels}
    try:
        lang = engine._job_language(job, style)             # the language the label's figure is written in
    except Exception:                                       # noqa: BLE001 - English separators then
        lang = ""
    for it in lost:
        if it["tool"] == "matchcut" and _landmark(engine, style):
            continue                                   # a run of landmarks has no name to leave behind
        lab = as_label(it, lang)
        if lab and lab["text"].lower() not in have:
            have.add(lab["text"].lower())
            labels.append(dict(lab, tool="text", _rank=2, _t=it.get("_w", it["_t"]), _w=it.get("_w", it["_t"])))
    if dropped:
        engine.log(f"  director: {len(dropped)} overlapping scene(s) left out — {', '.join(dropped[:8])}")
    # a label may sit on a real photo or object (a name on the spotlight); never on a scene with its own words
    busy = [(x["_t"] - 0.5, x["_end"] + 0.5) for x in kept
            if x["tool"] not in ("spotlight", "object", "strip") or carded(x)]
    _lc = ((engine.STYLE_INFO.get(style) or {}).get("look") or {}).get("labels")
    popup = isinstance(_lc, dict) and str(_lc.get("mode") or "").lower() == "popup"
    # ...but a name only on the photo of that person: "FATI VÁZQUEZ" still on screen as Bad Gyal's photo comes in
    # names the wrong woman
    pictured = [(x["_t"] - 0.3, x["_end"] + 0.3, toks(x.get("subject") or x.get("things") or x.get("words")))
                for x in kept if x["tool"] in ("spotlight", "object", "strip", "matchcut")]
    placed_labels = []

    def sentence_end(t):
        # when the sentence spoken at t ends: its words timed through their cues by their letters
        for st, en, txt in cues:
            if en <= t:
                continue
            ws = (txt or "").split()
            weights = [len(re.sub(r"\W", "", w)) + 1 for w in ws]
            tot, acc = float(sum(weights) or 1), 0
            for word, wt in zip(ws, weights):
                acc += wt
                done = st + (en - st) * acc / tot
                if done > t + 0.05 and re.search(r"[.!?][\"')\]]*$", word):
                    return done
        return None

    def free(t, d, x):
        if x.get("style") == "name" and any(a < t + d and t < b and not (who & toks(x.get("text")))
                                            for a, b, who in pictured):
            return False
        return (t >= 0 and t + d <= total - 0.2 and not any(a < t + d and t < b for a, b in busy)
                and not any(t < y["_t"] + y["dur"] + 0.3 and y["_t"] < t + d + 0.3 for y in placed_labels))

    # the director's own labels first, then the names on spotlights, then the ones made from scenes left out
    for x in sorted(labels, key=lambda x: (x.get("_rank", 0), x["_t"])):
        # on its words if there is room; else a little early, or shorter, or just after the scene in the way —
        # still within a few seconds of its words
        w, spot = x["_t"], None
        after = [b for a, b in busy if a < w + 3.6 and w < b]
        tries = [(w + off, d) for d in (3.6, 3.2, 2.8) for off in (0.0, -0.8, 0.4, 0.8, -1.6, 1.4)] + \
            [(b, 3.2) for b in sorted(after)]
        for t, d in tries:
            if t - w <= 8.0 and free(t, d, x):
                spot = (t, d)
                break
        if not spot:
            # squeezed into the room between the label before and the scene after, never shorter than 2.2 s
            room = [(round(w + k * 0.1, 2), d) for d in (3.4, 3.0, 2.6, 2.2) for k in range(-20, 11)]
            spot = next(((t, d) for t, d in sorted(room, key=lambda td: (-td[1], abs(td[0] - (w - 0.4))))
                         if free(t, d, x)), None)
        if spot:
            t, d = spot
            # a label is gone soon after its sentence: "UNCONFIRMED" must not stay on screen into "Then it gets
            # official", nor a name over the next story's footage (a name keeps a moment longer to be read)
            end, grace = sentence_end(x.get("_w", w)), (1.2 if x.get("style") == "name" else 0.3)
            if end is not None and t + d > end + grace:
                d = round(max(2.2, end + grace - t), 2)
            placed_labels.append(dict(x, _t=round(t, 2), dur=d))
    labels = placed_labels
    # hand each tool its moments, in the shape its own planner writes
    def cue_at(t):
        return next((i + 1 for i, (a, b, _) in enumerate(cues) if a - 0.05 <= t < b + 0.05), len(cues))

    def strip(x):
        d = {k: v for k, v in x.items() if k not in ("tool", "_t", "_end", "_rows")}
        if "_t" in x:
            w = x.get("_w", x["_t"])
            d.pop("_w", None)
            d["cue"] = cue_at(w)
            d["at_s"] = w
            if "end_cue" in d:
                te = _time(engine, stream, rows, x, clock, end=True)
                d["end_cue"] = cue_at(te) if te is not None else d["cue"]
        return d
    # a short video cannot spend a quarter of itself on a map: it runs a fifth of the video, 4.5 seconds at least
    maps_m = [dict(strip(x), **({"dur": round(max(4.5, min(7.0, total * 0.2)), 1)} if total < 90 else {}))
              for x in kept if x["tool"] == "map"]
    photo_m = [dict(strip(x), kind="spotlight" if x["tool"] == "spotlight" else "strip" if x["tool"] == "strip"
                    else "matchcut" if x["tool"] == "matchcut" else "textcut" if x["tool"] == "textcut" else "object")
               for x in kept if x["tool"] in ("spotlight", "object", "strip", "matchcut", "textcut")]
    head_m = [dict(strip(x), **({"kind": "press"} if x["tool"] == "press" else {})) for x in kept if x["tool"] in ("headline", "press")]
    doc_m = [strip(x) for x in kept if x["tool"] == "graphic"]
    vox_m = [{"t0": x["_t"], "t1": x["_end"],
              "text": " ".join(txt for _, _, txt in engine._cues_between(cues, x["_t"], x["_end"]))}
             for x in kept if x["tool"] == "vox"]
    vox_m = [m for m in vox_m if len(m["text"].split()) >= 6]
    text_m = [{"t": x["_t"], "dur": x.get("dur", 3.6), "style": str(x.get("style") or "phrase"),
               "text": _cut_words(x.get("text"), 60), "sub": _cut_words(x.get("sub"), 70)} for x in labels if x.get("text")]
    if isinstance(_lc, dict) and _lc.get("per_min"):            # look.labels.per_min: at most N labels a minute
        n0 = len(text_m)
        if popup:
            # pop-up boxes: every label that states a fact is kept, those past N a minute as spares — the burn pass
            # chooses N a minute again from what its picture check and the scenes leave (_overlay_ass_popup), so a name
            # the shot under it does not show is replaced, not a gap
            only = {str(k).lower() for k in _lc["only"]} if _lc.get("only") else None
            # ...and the dates, sums and ages the voice says (label_fillers) as the last spares
            text_m = [x for x in label_facts(text_m + label_fillers(cues), script) if only is None or x["style"].lower() in only]
            pick = {id(x) for x in labels_per_min(text_m, float(_lc["per_min"]), prefer=_lc.get("prefer"))}
            text_m = sorted((x if id(x) in pick else dict(x, spare=True) for x in text_m), key=lambda x: x["t"])
            engine.log(f"  director: {len(pick)} pop-up boxes ({_lc['per_min']} a minute; "
                       f"{sum(1 for x in text_m if id(x) in pick and x.get('filler'))} read off the subtitles) + "
                       f"{len(text_m) - len(pick)} spare, of {n0} text labels")
        else:
            text_m = labels_per_min(text_m, float(_lc["per_min"]), _lc.get("only"))
            engine.log(f"  director: {len(text_m)} of {n0} text labels kept ({_lc['per_min']} a minute)")
    if getattr(engine, "_v6_on", None) is not None and engine._v6_on(style, "edit"):
        try:                                     # engine v6 edit: a LATE label moves onto its spoken word (Law 12)
            import editplan
            ep_ = editplan.load_plan(job)
            if ep_:
                text_m, n_ = editplan.snap_labels(text_m, ep_)
                if n_:
                    engine.log(f"  director v6: {n_} label(s) moved onto their spoken words")
        except Exception as e:                   # noqa: BLE001 - labels stay as placed
            engine.log(f"  director v6 labels: skipped ({str(e)[:120]})")
    # look.director_off naming "text": no text label at all — not the names left on photos, not a scene left out for
    # room turned into a label (MOVIE COUNTDOWN 2026-11-21: "A LEAN, RELENTLESS B-MOVIE" ran off the frame)
    if "text" in {str(x).lower() for x in ((((engine.STYLE_INFO.get(style) or {}).get("look") or {})
                                             .get("director_off")) or [])}:
        if text_m:
            engine.log(f"  director: {len(text_m)} text label(s) left out — this channel shows none (director_off)")
        text_m = []
    for folder, name, data in (("maps", "moments.json", maps_m), ("photofx", "moments.json", photo_m),
                               ("headlines", "moments.json", head_m), ("vox_scenes", "moments.json", vox_m)):
        (job / folder).mkdir(parents=True, exist_ok=True)
        (job / folder / name).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    (job / "motion").mkdir(exist_ok=True)
    (job / "motion" / "doc_scenes.json").write_text(json.dumps({"director": True, "items": doc_m}, indent=1,
                                                              ensure_ascii=False), encoding="utf-8")
    if look:
        (job / "vox_scenes" / "look.json").write_text(json.dumps(strip(look), indent=1, ensure_ascii=False),
                                                     encoding="utf-8")
    (job / "overlays.json").write_text(json.dumps(text_m, indent=1, ensure_ascii=False), encoding="utf-8")
    result = {"scenes": [{"tool": x["tool"], "t": x["_t"], "end": x["_end"], "words": x.get("words")} for x in kept],
              "labels": text_m, "look": strip(look)}
    if sigs:
        result["signature"] = {s["device"]: sum(1 for k in kept if sig_of(k) is s) for s in sigs}
    if short is not None:                        # planned knowing the footage (make_video re-plans once otherwise)
        result["footage_short"] = short or False
    if bare:                                     # literal footage: how many bare sentences got a scene of their own
        result["footage_bare"] = {"sentences": len(bare),
                                  "covered": sum(1 for a, b, _ in bare if _bare_cover(kept, a, b) >= 0.5)}
    if getattr(engine, "_v6_visual", None) is not None and engine._v6_visual(style, "bridges"):
        try:                                     # engine v6 visual: the bible's job split per shot — a report, no scene moves
            from visual6 import bridges as v6b
            th_ = bool((getattr(engine, "_FEATURES", None) or {}).get("threed"))
            med_ = [dict(t0=x["_t"], t1=x.get("_end", x["_t"]), subject=x.get("name") or x.get("subject"),
                         medium=v6b.medium_for(str(x.get("words") or x.get("text") or ""), (), threed=th_)["medium"])
                    for x in sorted(kept, key=lambda k: k["_t"])]
            result["v6_media"] = {m: sum(1 for y in med_ if y["medium"] == m) for m in {y["medium"] for y in med_}}
            for p_ in v6b.pair_proofs(med_):
                engine.log(f"  director v6: {p_['fix']} at {p_['at']:.1f}s")
        except Exception as e:                   # noqa: BLE001 - a report only
            engine.log(f"  director v6 media: skipped ({str(e)[:120]})")
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    counts = {}
    for x in kept:
        counts[x["tool"]] = counts.get(x["tool"], 0) + 1
    engine.log("  director: " + ", ".join(f"{v} {k}" for k, v in counts.items()) + f", {len(text_m)} text labels")
    try:                                         # gates (10-14): the on-screen text truth gate — every string the tools
        from gates import truth as _truth        # will draw, checked against the script/FACTS and patched before render
        if (_truth.gate(engine, Path(job), style, title, stage="director") or {}).get("patched", {}).get("overlays.json"):
            result["labels"] = json.loads((Path(job) / "overlays.json").read_text(encoding="utf-8"))
            out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception as e:                       # noqa: BLE001 - a gate never costs the plan
        engine.log(f"  truth gate: skipped ({str(e)[:120]})")
    return result
