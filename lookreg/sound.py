"""lookreg.sound — music by the video's vibe + SFX flavours (owned by the sound workstream; stdlib only).

Music. A VIBE is a whole musical identity for one film: 4 per-act moods in story order (mood keys ^[a-z]{3,16}$ —
the SAME words the script writer puts on "## Title | mood" lines and "[[mood: x]]" turns), an Epidemic Sound search
phrase per mood, Epidemic mood slugs per act base (dramatic / quiet / inspiring; every slug verified against
SearchRecordings on 2026-10-03), genre slugs the vibe never wants (hard filter), whole-word avoid words for titles /
tags with per-vibe allow overrides (the old substring list rejected "no vocals" and "Trapped"), a bpm band (soft:
ambient beds have bpm 0 at Epidemic and must not be filtered out), the mix shape (music_rel_db, duck_db,
chapter_turn "stop" = the music ends with the chapter and the chapter pause is silent, "carry" = crossfade), and the
local fallback taste (Epidemic mood / genre / production words scored against assets/music/catalog.json) used when
Epidemic does not answer.

SFX. A FLAVOUR swaps the cue names the edit already places (whoosh -> whip, chapter tape -> reverse swell / stamp /
radio …) with dB trims, says whether the stock recordings in assets/sfx may replace the synthesised whoosh (never for
a flavoured look: one file played on every cut), and steers the per-look Epidemic SFX kit (phrase + extra roles).
Every target cue is synthesised in sfx.py (ships to buyers, licence-clean).

adapt(genome, lang) -> {"sound": {...}, "music": {"shelf", "mood"}} — the look fragment this module is the only
writer of. {} when the genome has no music (today's sound).

    look.sound = {"vibe", "sfx_flavor", "sfx_swap": {cue: [[cue, dB], ...]}, "sfx_files": bool,
                  "music_rel_db", "duck_db", "chapter_turn": "stop"|"carry",
                  "epidemic": {"music": {mood: phrase, "": phrase, "dramatic"|"quiet"|"inspiring": phrase},
                               "opening": mood, "arc": [act moods in story order], "bases": {mood: base},
                               "slugs": {mood: [mood slugs]}, "genres_not": [taxonomy slugs], "avoid": [words],
                               "allow": [words], "bpm": [lo, hi] (enforced: out-of-band tracks only as a last
                               resort), "local": {"want": {word: weight}, "shun": [words]},
                               "sfx_flavor": "search phrase", "sfx_terms": {role: [phrases]}, "sfx_roles": [roles]}}

Gates (1.1): adapt() holds the genome's vibe / flavour — and a vibe's default flavour — to the same rules as the
brain's menus (tragedy, stylised tier, the flavour's worlds, status approved; drafts only under AUTOSTYLE_DRAFTS=1 or
when nothing approved passes).
"""
import os
import re

from .common import entry, SOUNDS   # noqa: F401 - re-exported for the brain

VERSION = "1.1-sound"

MOOD_RX = re.compile(r"^[a-z]{3,16}$")
BASES = ("dramatic", "quiet", "inspiring")

# Epidemic mood slugs that SearchRecordings accepts (each returned results on 2026-10-03; "heavy-and-ponderous",
# "tense", "eerie" return 0 and are NOT slugs)
EPI_MOODS = ("dark", "suspense", "heavy-ponderous", "busy-frantic", "sneaking", "mysterious", "hopeful", "sad", "epic",
             "floating", "restless", "sentimental", "marching", "laid-back", "glamorous", "euphoric", "dreamy", "scary")
# genre taxonomy slugs that returned results (taxonomySlugs) — used only as NOT_ANY exclusions
EPI_GENRES = ("orchestral", "orchestral-hybrid", "ambient", "dark-ambient", "drone", "synthwave", "jazz", "funk",
              "hip-hop", "boom-bap", "trap", "edm", "contemporary-classical", "solo-piano", "1970s", "1980s", "1990s",
              "soul", "comedy", "lo-fi-hip-hop",
              # verified in the fix round (2026-10-03): the pop family the modern vibes landed on
              "future-bass", "pop", "dance", "house", "alternative-pop", "synth-pop")

# whole words a wrong track carries in its title or tags (matched as words, never as substrings)
AVOID_BASE = ["comedy", "funny", "quirky", "cartoon", "kids", "children", "christmas", "holiday", "happy", "party",
              "wedding", "romantic", "sexy", "edm", "trap", "dance", "pop", "k-pop", "christian", "worship",
              "lullaby", "summer", "ukulele", "whistle", "vlog", "oompah", "polka", "circus", "carnival", "silly",
              "goofy", "cute", "whimsical", "slapstick", "national anthem", "hymn", "patriotic", "vocal presence"]
AVOID_TRAGEDY = ["triumphant", "heroic", "uplifting", "playful", "upbeat", "euphoric", "celebration", "victory"]
AVOID_MAX = 160          # a sanity bound only: the vibe's, the tragedy and the title's words come first in the list
NEVER_SERIOUS = ["comedy", "trap", "edm", "hip-hop", "lo-fi-hip-hop", "boom-bap"]
# the modern vibes (tech, business, retro) drifted into stock pop in the dry runs: 140-bpm future bass, the
# "(Instrumental Version)" of a pop song, "corporate" beds, funk-disco "glamour". Whole words / genre slugs.
NEVER_POP = NEVER_SERIOUS + ["future-bass", "pop", "dance", "house", "alternative-pop", "synth-pop"]
AVOID_SLICK = ["corporate", "motivational", "instrumental version", "future bass", "electropop", "dubstep",
               "chillstep", "vaporwave", "bit music", "electro swing", "nu disco", "disco", "latin", "r&b", "santa"]

_SERIOUS_SHUN = ["lo-fi hip hop", "k-pop", "contemporary christian", "beats", "happy", "funny", "euphoric", "corporate"]


def _act(mood: str, base: str, phrase: str) -> dict:
    return {"mood": mood, "base": base, "phrase": phrase}


def _vibe(desc, fits, acts, slugs, bpm, mix, local, sfx, avoid=(), allow=(), never=NEVER_SERIOUS, avoid_tags=(),
          tier="documentary", tragedy_ok=True, status="draft"):
    return entry(desc, fits=fits, avoid=list(avoid_tags), tier=tier, tragedy_ok=tragedy_ok, status=status,
                 params={"acts": list(acts), "slugs": dict(slugs), "bpm": list(bpm), "mix": dict(mix),
                         "avoid": list(avoid), "allow": list(allow), "genres_not": list(never),
                         "local": dict(local), "sfx": sfx})


VIBES = {
    "serious_documentary": _vibe(
        "restrained orchestral / piano documentary bed: low strings, slow pulses, solo piano for the human cost",
        ["any"],
        [_act("opening", "dramatic", "dark cinematic documentary underscore low strings"),
         _act("tension", "dramatic", "slow suspense strings pulse documentary"),
         _act("reflection", "quiet", "melancholic solo piano ambient documentary"),
         _act("resolve", "inspiring", "hopeful restrained strings piano documentary")],
        {"dramatic": ["dark", "suspense", "mysterious"], "quiet": ["sad", "sentimental"],
         "inspiring": ["hopeful", "sentimental"]},
        [55, 100], {"music_rel_db": -8.0, "duck_db": -5.0, "chapter_turn": "carry"},
        {"want": {"dark": 2, "suspense": 2, "mysterious": 1.5, "sad": 1.5, "sentimental": 1.5, "heavy & ponderous": 1,
                  "orchestral": 1, "contemporary classical": 1.5, "ambient": 1, "drama": 1, "cinematic": 0.5},
         "shun": _SERIOUS_SHUN + ["action", "chase"]},
        "cinematic_subtle", status="approved"),
    "tense_investigation": _vibe(
        "pulsing low strings and dark synth under an investigation: suspense, pressure, the aftermath",
        ["true_crime", "finance_scandal", "mystery", "espionage", "politics", "crime_org", "business"],
        [_act("suspense", "dramatic", "investigative suspense pulse dark synth strings"),
         _act("pressure", "dramatic", "driving tension ostinato strings documentary"),
         _act("evidence", "quiet", "minimal ticking suspense ambient"),
         _act("aftermath", "quiet", "melancholic ambient piano aftermath")],
        {"dramatic": ["suspense", "dark", "restless"], "quiet": ["mysterious", "sad"], "inspiring": ["hopeful"]},
        [70, 118], {"music_rel_db": -7.0, "duck_db": -5.0, "chapter_turn": "stop"},
        {"want": {"suspense": 2.5, "dark": 2, "restless": 1.5, "mysterious": 1.5, "pulses": 2, "crime scene": 2,
                  "dark ambient": 1.5, "drone": 1, "sad": 0.5},
         "shun": _SERIOUS_SHUN + ["peaceful", "relaxing", "meditation"]},
        "cinematic_subtle", avoid_tags=["playful"], status="approved"),
    "true_crime_dark": _vibe(
        "dark noir: upright bass, pizzicato, crime-scene drones; a cello elegy for the victims",
        ["true_crime", "crime_org", "mystery"],
        [_act("noir", "dramatic", "dark noir upright bass pizzicato crime"),
         _act("dread", "dramatic", "dark ambient crime scene drone"),
         _act("pursuit", "dramatic", "sneaking suspense pizzicato strings crime"),
         _act("grief", "quiet", "sad solo cello piano elegy")],
        {"dramatic": ["dark", "sneaking", "mysterious", "suspense"], "quiet": ["sad", "sentimental"],
         "inspiring": ["sentimental"]},
        [60, 98], {"music_rel_db": -9.0, "duck_db": -4.0, "chapter_turn": "stop"},
        {"want": {"dark": 2.5, "mysterious": 2, "crime scene": 3, "dark ambient": 2, "suspense": 1.5, "fear": 1.5,
                  "sneaking": 2, "sad": 1},
         "shun": _SERIOUS_SHUN + ["epic", "hopeful", "adventure", "peaceful"]},
        "analog_paper", avoid=["epic", "heroic", "inspiring"], avoid_tags=["upbeat", "playful"], status="approved"),
    "cold_war_espionage": _vibe(
        "cold-war espionage: analog synth pulses, tense strings, low brass, a cold quiet for the thaw",
        ["espionage", "history_modern", "geopolitics", "regime", "war", "politics"],
        [_act("cipher", "dramatic", "cold war espionage analog synth tension"),
         _act("pursuit", "dramatic", "tense spy thriller strings pulse"),
         _act("surveillance", "quiet", "minimal suspense drone analog synth"),
         _act("thaw", "quiet", "melancholic orchestral strings cold")],
        {"dramatic": ["suspense", "sneaking", "mysterious", "dark"], "quiet": ["mysterious", "sad"],
         "inspiring": ["hopeful"]},
        [70, 118], {"music_rel_db": -7.0, "duck_db": -5.0, "chapter_turn": "stop"},
        {"want": {"suspense": 2, "mysterious": 2, "restless": 1.5, "pulses": 2, "dark": 1.5, "electronic": 1,
                  "drone": 1, "sneaking": 2},
         "shun": _SERIOUS_SHUN + ["peaceful", "meditation"]},
        "military", avoid_tags=["upbeat", "playful"], status="approved"),
    "tech_pulse": _vibe(
        "minimal electronic pulse, clean and modern: ambient pulses and arpeggios, a cinematic electronic build, "
        "never stock pop (no future bass, no corporate bed, no instrumental versions of songs)",
        ["tech", "internet", "business", "science", "finance_scandal"],
        [_act("pulse", "dramatic", "minimal electronic pulse technology documentary"),
         _act("build", "inspiring", "hopeful cinematic electronic pulses build"),
         _act("shift", "dramatic", "dark electronic tension arpeggio"),
         _act("future", "quiet", "hopeful ambient electronic pulses wonder")],
        {"dramatic": ["restless", "suspense", "dark"], "quiet": ["dreamy", "floating", "mysterious"],
         "inspiring": ["hopeful", "floating"]},
        [80, 124], {"music_rel_db": -7.0, "duck_db": -6.0, "chapter_turn": "carry"},
        {"want": {"electronic": 3, "pulses": 2.5, "electronica": 1.5, "restless": 1.5, "suspense": 1.5, "ambient": 1,
                  "cinematic": 1, "build": 1, "hopeful": 1, "dreamy": 0.5},
         "shun": ["k-pop", "contemporary christian", "lo-fi hip hop", "happy", "funny", "solo piano", "choral",
                  "beats", "synthwave", "chillwave", "euphoric", "action", "chase", "chasing"]},
        "tech_digital", avoid=AVOID_SLICK + ["euphoric"], never=NEVER_POP, avoid_tags=["tragedy"],
        tragedy_ok=False),
    "business_rise_fall": _vibe(
        "a company's rise and collapse: a hopeful orchestral-hybrid build, the excess as a slick dark pulse (never "
        "funk-disco glamour or a corporate bed), cracks in suspense strings, a heavy cinematic fall",
        ["business", "finance_scandal", "tech", "biography"],
        [_act("ascent", "inspiring", "hopeful cinematic orchestral hybrid build ambition"),
         _act("excess", "dramatic", "slick confident pulse bass tension wealth"),
         _act("cracks", "dramatic", "suspense pulse dark strings"),
         _act("collapse", "dramatic", "dark heavy cinematic tension fall")],
        {"dramatic": ["dark", "suspense", "restless"], "quiet": ["sad", "mysterious"],
         "inspiring": ["hopeful", "epic"]},
        [80, 124], {"music_rel_db": -7.0, "duck_db": -5.0, "chapter_turn": "carry"},
        {"want": {"hopeful": 1.5, "build": 1.5, "orchestral hybrid": 2, "cinematic": 1, "pulses": 2, "suspense": 1.5,
                  "dark": 1.5, "restless": 1, "electro": 1, "electronic": 1},
         "shun": ["k-pop", "contemporary christian", "funny", "meditation", "choral", "happy", "beats", "funk",
                  "glamorous", "synthwave", "lounge", "soul", "action", "adventure"]},
        "cinematic_subtle", avoid=AVOID_SLICK + ["lounge", "smooth jazz", "funk"], never=NEVER_POP),
    "epic_history": _vibe(
        "epic orchestral history: drums and low brass for the advance, strings for the losses, majesty at the turn",
        ["history_old", "war", "biography", "history_modern", "culture"],
        [_act("empire", "dramatic", "epic orchestral historical drums"),
         _act("march", "dramatic", "heavy war march snare low brass orchestral"),
         _act("loss", "quiet", "melancholic orchestral strings historical drama"),
         _act("legacy", "inspiring", "majestic orchestral strings historical epic")],
        {"dramatic": ["epic", "heavy-ponderous", "marching"], "quiet": ["sad", "sentimental"],
         "inspiring": ["epic", "hopeful"]},
        [60, 118], {"music_rel_db": -7.0, "duck_db": -4.0, "chapter_turn": "carry"},
        {"want": {"orchestral": 3, "orchestral hybrid": 2.5, "epic": 2.5, "heavy & ponderous": 2, "sentimental": 1.5,
                  "choral": 1.5, "adventure": 1, "contemporary classical": 1, "sad": 1},
         "shun": _SERIOUS_SHUN + ["electronic", "pulses", "meditation"]},
        "cinematic_subtle", never=NEVER_SERIOUS + ["synthwave"], status="approved"),
    "disaster_dread": _vibe(
        "slow dread before the event, low percussion at impact, a sad piano for the aftermath, restraint throughout",
        ["disaster", "war", "science", "health", "history_modern"],
        [_act("dread", "dramatic", "dark cinematic tension pulses low drone"),
         _act("impact", "dramatic", "intense suspense percussion low brass"),
         _act("aftermath", "quiet", "sad sentimental piano strings"),
         _act("rebuild", "inspiring", "hopeful restrained piano strings")],
        {"dramatic": ["dark", "suspense", "heavy-ponderous", "scary"], "quiet": ["sad", "sentimental"],
         "inspiring": ["hopeful", "sentimental"]},
        [55, 100], {"music_rel_db": -9.0, "duck_db": -4.0, "chapter_turn": "stop"},
        {"want": {"dark": 2.5, "fear": 2, "suspense": 2, "drone": 1.5, "dark ambient": 1.5, "heavy & ponderous": 2,
                  "sad": 1.5, "sentimental": 1},
         "shun": _SERIOUS_SHUN + ["adventure", "action"]},
        "cinematic_subtle", avoid=AVOID_TRAGEDY, avoid_tags=["upbeat", "playful"], status="approved"),
    "sports_drive": _vibe(
        "driving percussion and brass, sport energy; glory at the peak, a sentimental piano for the decline",
        ["sports", "culture", "biography"],
        [_act("drive", "dramatic", "driving percussion brass sports documentary"),
         _act("glory", "inspiring", "epic euphoric cinematic sports anthem"),
         _act("rivalry", "dramatic", "tense hybrid percussion strings build"),
         _act("decline", "quiet", "sentimental piano strings documentary")],
        {"dramatic": ["restless", "busy-frantic", "epic"], "quiet": ["sentimental", "sad"],
         "inspiring": ["euphoric", "epic", "hopeful"]},
        [88, 132], {"music_rel_db": -5.0, "duck_db": -6.0, "chapter_turn": "carry"},
        {"want": {"epic": 2, "euphoric": 2, "busy & frantic": 1.5, "hopeful": 1.5, "action": 1.5, "build": 1.5,
                  "orchestral hybrid": 1, "sentimental": 1, "corporate": 0.5},
         "shun": ["k-pop", "contemporary christian", "meditation", "funny", "dark ambient"]},
        "cinematic_subtle", allow=["trap", "happy"], never=["comedy"], avoid_tags=["tragedy"], tragedy_ok=False, status="approved"),
    "mystery_drone": _vibe(
        "ambient mystery: drones, textures, a pulse in the dark, floating pads for the wonder",
        ["mystery", "space", "science", "nature", "internet", "history_old"],
        [_act("unknown", "dramatic", "mysterious ambient drone textures"),
         _act("eerie", "dramatic", "eerie dark ambient strange"),
         _act("signal", "quiet", "minimal pulsing ambient mystery"),
         _act("wonder", "inspiring", "floating ambient pads wonder")],
        {"dramatic": ["mysterious", "dark", "scary"], "quiet": ["mysterious", "floating", "dreamy"],
         "inspiring": ["floating", "dreamy"]},
        [40, 98], {"music_rel_db": -9.0, "duck_db": -3.0, "chapter_turn": "stop"},
        {"want": {"mysterious": 2.5, "drone": 2.5, "ambient": 1.5, "dark ambient": 2, "floating": 1.5, "dreamy": 1,
                  "dark": 1.5, "supernatural": 1.5, "pulses": 1},
         "shun": _SERIOUS_SHUN + ["action", "epic", "orchestral hybrid"]},
        "cinematic_subtle", status="approved"),
    "nostalgic_retro": _vibe(
        "warm retro, bittersweet not cute: dreamy analog synths for the memory, a night-drive synth pulse for the "
        "prime years, a worn solo piano and small strings for the fade (no lo-fi beats, no summer pop)",
        ["culture", "gaming", "internet", "sports", "business", "biography"],
        [_act("memory", "inspiring", "warm nostalgic analog synth 1980s cinematic"),
         _act("prime", "dramatic", "retro analog synth drive nostalgic cinematic"),
         _act("tape", "quiet", "warm nostalgic tape piano sentimental"),
         _act("fade", "quiet", "bittersweet nostalgic piano strings memories")],
        {"dramatic": ["restless", "dreamy"], "quiet": ["sentimental", "dreamy", "sad"],
         "inspiring": ["dreamy", "hopeful", "sentimental"]},
        [70, 118], {"music_rel_db": -7.0, "duck_db": -5.0, "chapter_turn": "carry"},
        {"want": {"nostalgia": 2.5, "1980s": 2, "dreamy": 1.5, "sentimental": 1.5, "synthwave": 1, "solo piano": 1,
                  "contemporary classical": 1, "restless": 0.5},
         "shun": ["k-pop", "contemporary christian", "funny", "choral", "meditation", "beats", "chillwave", "happy",
                  "lo-fi hip hop", "eccentric", "soul", "funk"]},
        "analog_paper", avoid=AVOID_SLICK + ["summer", "lullaby"], never=NEVER_POP, avoid_tags=["tragedy"],
        tragedy_ok=False),
    "uplifting_science": _vibe(
        "hopeful strings and piano for discovery, floating synths for scale, a curious pulse for the question",
        ["science", "space", "health", "nature", "tech"],
        [_act("discovery", "inspiring", "hopeful cinematic strings piano discovery"),
         _act("scale", "quiet", "floating ambient synth wonder space"),
         _act("question", "dramatic", "mysterious curious pulse ambient"),
         _act("breakthrough", "inspiring", "uplifting orchestral build")],
        {"dramatic": ["mysterious", "restless"], "quiet": ["floating", "dreamy"],
         "inspiring": ["hopeful", "floating", "epic"]},
        [65, 115], {"music_rel_db": -8.0, "duck_db": -4.0, "chapter_turn": "carry"},
        {"want": {"hopeful": 2.5, "floating": 2, "dreamy": 1.5, "beautiful": 1.5, "build": 1, "adventure": 1,
                  "orchestral": 1, "contemporary classical": 1, "ambient": 1, "peaceful": 0.5},
         "shun": ["k-pop", "contemporary christian", "funny", "crime scene", "dark ambient", "fear"]},
        "cinematic_subtle", avoid_tags=["tragedy"], tragedy_ok=False, status="approved"),
    "gaming_synth": _vibe(
        "chiptune-tinged synthwave: driving arps for the level, dark synth for the boss, dreamy outro",
        ["gaming", "internet"],
        [_act("level", "dramatic", "driving synthwave retro electronic"),
         _act("boss", "dramatic", "dark synth tension arpeggio"),
         _act("arcade", "inspiring", "retro chiptune synth energetic"),
         _act("credits", "quiet", "dreamy retro synth outro")],
        {"dramatic": ["restless", "busy-frantic", "suspense"], "quiet": ["dreamy"],
         "inspiring": ["euphoric", "hopeful"]},
        [95, 132], {"music_rel_db": -5.0, "duck_db": -6.0, "chapter_turn": "carry"},
        {"want": {"electronic": 3, "beats": 1.5, "epic": 1, "suspense": 1, "busy & frantic": 1.5, "euphoric": 1},
         "shun": ["k-pop", "contemporary christian", "solo piano", "choral", "meditation", "orchestral"]},
        "retro_game", allow=["edm", "happy", "dance"], never=["comedy"], avoid_tags=["tragedy"], tier="stylised",
        tragedy_ok=False, status="approved"),
    "regime_oppressive": _vibe(
        "heavy and oppressive, never action: slow dark drones and low strings for the state, suspense for the fear, "
        "cold minimal silence, a quiet piano for the cost",
        ["regime", "war", "geopolitics", "politics", "history_modern"],
        [_act("state", "dramatic", "dark oppressive slow low strings drone"),
         _act("fear", "dramatic", "dark cinematic documentary tension suspense"),
         _act("silence", "quiet", "cold minimal ambient drone"),
         _act("cost", "quiet", "melancholic ambient piano documentary")],
        {"dramatic": ["dark", "heavy-ponderous", "suspense", "scary"], "quiet": ["sad", "mysterious"],
         "inspiring": ["sentimental", "sad"]},
        [40, 95], {"music_rel_db": -9.0, "duck_db": -4.0, "chapter_turn": "stop"},
        {"want": {"dark": 2.5, "drone": 2, "dark ambient": 2, "fear": 2, "suspense": 2, "heavy & ponderous": 1.5,
                  "ambient": 1, "sad": 1},
         "shun": _SERIOUS_SHUN + ["adventure", "peaceful", "hopeful", "action", "epic", "angry", "orchestral hybrid",
                                  "horror"]},
        "military", avoid=AVOID_TRAGEDY + ["chase", "chasing", "trailer", "battle"],
        avoid_tags=["upbeat", "playful"]),
}

# ── SFX flavours ──────────────────────────────────────────────────────────────────────────────────────────────────
# swap: cue -> [[cue, dB trim], ...] (a list turns over event by event, so two flavoured cuts in a row differ); the
# trims level the swap: every cue is peak-normalised, so they are the measured 50 ms RMS-max differences (sound LOG,
# step 2: whoosh -14.2, whip -15.3, paper -15.9, tape -13.8, glitch ~-7.6, stamp_thud -11.2, radio_tune -14.7,
# tap -9.8, click -22.6, typekey -23.3, blip8 -5.7, coin -1.6, pop -10.7), lows (sub_drop) by ear-weighting: 0 dB;
# a cue a flavour does not name plays as it is. files: whether assets/sfx recordings may REPLACE the synthesised cue
# (False for every flavour: es/whoosh_short.mp3 on every cut is what made every video sound alike).
# epidemic: the per-look recorded kit (epidemic_sound.prepare_sfx): phrase appended to the first search of each role,
# extra terms per role, and the extra roles (new cues) it may record — onset cues only (a recording's key is its
# start); whoosh / whoosh_out / whip / reverse_swell stay synthesised so their peak or end lands on the cut.


def _flavor(desc, swap, phrase, terms=None, roles=(), fits=("any",), avoid_tags=(), tier="documentary",
            tragedy_ok=True, status="draft", worlds=()):
    return entry(desc, fits=list(fits), avoid=list(avoid_tags), tier=tier, tragedy_ok=tragedy_ok, status=status,
                 requires={"world": list(worlds)} if worlds else None,
                 params={"swap": {k: [list(x) for x in v] for k, v in swap.items()}, "files": False,
                         "epidemic": {"sfx_flavor": phrase, "sfx_terms": dict(terms or {}), "sfx_roles": list(roles)}})


# the worlds (lookreg/worlds.py ids, plus the grounds they stand on) a flavour belongs to — SPEC 7.2 requires: paper
# never slides across a void / neon / glass world, a field radio never tunes in a glass tower
PAPER_WORLDS = ["case_file", "cold_war_paper", "newsroom_1980s", "museum_exhibit", "broadcast_archive",
                "sun_bleached_atlas", "courtroom_sketch", "state_archive", "editorial_white",
                "paper_desk", "newsprint", "cork_board"]
FIELD_WORLDS = ["cold_war_paper", "ops_room", "frontline_dispatch", "signal_intercept", "state_archive",
                "hour_by_hour", "dark_globe"]
SCREEN_WORLDS = ["glass_tower", "blueprint_lab", "neon_city", "arcade_hud", "trading_floor", "signal_intercept",
                 "glass_dark", "blueprint"]
ARCADE_WORLDS = ["arcade_hud"]


SFX_FLAVORS = {
    "cinematic_subtle": _flavor(
        "the documentary default, made film-like: four turning synth whooshes instead of one sample, a reverse swell "
        "into chapter cards, sub drops under the hits that land a turn",
        {"tape": [["reverse_swell", -3.0]], "whoosh": [["whoosh", -1.0]], "whoosh_out": [["whoosh_out", -1.0]]},
        "subtle cinematic documentary",
        {"hit": ["deep cinematic boom low"]},
        ["sub_drop", "braam"], status="approved"),
    "tech_digital": _flavor(
        "clean modern tech, restrained: a short whip alternates with the air whoosh on cuts, a reverse swell into "
        "chapter cards, a sub drop under every other hit, a soft UI click for ticks, a digital stutter only on the "
        "rare sting (a glitch cut brings its own) — screen / glass / blueprint worlds only",
        {"whoosh": [["whip", -2.0], ["whoosh", -1.0]], "whoosh_out": [["whoosh_out", -1.0]],
         "tape": [["reverse_swell", -3.0]], "tap": [["click", 4.0]], "hit": [["hit", 0.0], ["sub_drop", -1.0]],
         "sting": [["glitch", -8.0]]},
        "clean modern minimal",
        {"click": ["ui click soft interface"], "glitch": ["digital glitch short subtle"]},
        ["glitch", "sub_drop"],
        fits=["tech", "internet", "business", "finance_scandal", "gaming", "science"], avoid_tags=["tragedy"],
        tragedy_ok=False, worlds=SCREEN_WORLDS),
    "analog_paper": _flavor(
        "paper and ink: sheets slide instead of air, typewriter keys for ticks, a rubber stamp on chapter cards",
        {"whoosh": [["paper", 0.0], ["whoosh", -2.0]], "whoosh_out": [["paper", -3.0]],
         "tape": [["stamp_thud", -3.0]], "tap": [["typekey", 6.0]], "click": [["typekey", 0.0]]},
        "vintage paper office",
        {"paper": ["paper sheet slide desk"], "typekey": ["typewriter key single"], "stamp_thud": ["rubber stamp hit"]},
        ["stamp_thud", "film_burn"],
        fits=["history_modern", "espionage", "true_crime", "politics", "crime_org", "biography", "culture"],
        status="approved", worlds=PAPER_WORLDS),
    "military": _flavor(
        "field radio and steel: radio tuning on chapter turns and TV cuts, low sub drops under the hits",
        {"tape": [["radio_tune", 0.0]], "static": [["radio_tune", -1.0], ["static", 0.0]],
         "hit": [["hit", 0.0], ["sub_drop", 0.0]], "tap": [["click", 5.0]]},
        "military field radio",
        {"static": ["radio static burst short"], "hit": ["low boom distant"]},
        ["radio_tune", "sub_drop", "teletype"],
        fits=["war", "espionage", "regime", "geopolitics", "history_modern"], status="approved", worlds=FIELD_WORLDS),
    "retro_game": _flavor(
        "arcade, used sparingly: the cuts keep real swishes (whip / air whoosh), only the small UI ticks and pops "
        "become a quiet two-note chip blip, a digital stutter on chapter turns, a sub drop under every other hit — "
        "the arcade world only, never a tragedy",
        {"whoosh": [["whip", -2.0], ["whoosh", -1.0]], "tap": [["blip8", -12.0]], "pop": [["blip8", -12.0]],
         "tape": [["glitch", -7.0]], "hit": [["hit", 0.0], ["sub_drop", -1.0]]},
        "", {}, ["glitch", "sub_drop"],
        fits=["gaming"], avoid_tags=["tragedy"], tier="stylised", tragedy_ok=False, worlds=ARCADE_WORLDS),
}

# the cues sfx.py synthesises for v2 (lookreg.common.SOUNDS lists some as "planned"; these exist since sound 1.0).
# aliases: reverse -> reverse_swell, stamp -> stamp_thud, radio -> radio_tune
SHIPPED_CUES = ("glitch", "braam", "sub_drop", "whip", "reverse_swell", "reverse", "film_burn", "stamp_thud", "stamp",
                "blip8", "coin", "radio_tune", "radio", "clock_tick", "flash", "heartbeat", "rumble", "teletype")

REGISTRY = {"vibes": VIBES, "sfx_flavors": SFX_FLAVORS}
FROZEN = {
    "vibes": ["serious_documentary", "tense_investigation", "true_crime_dark", "cold_war_espionage", "tech_pulse",
              "business_rise_fall", "epic_history", "disaster_dread", "sports_drive", "mystery_drone",
              "nostalgic_retro", "uplifting_science", "gaming_synth", "regime_oppressive"],
    "sfx_flavors": ["cinematic_subtle", "tech_digital", "analog_paper", "military", "retro_game"],
}
# the local shelf (assets/music/<shelf>) sfx.py's old path borrows when neither Epidemic nor the catalogue gives music
SHELF = {"tech_pulse": "pulse", "epic_history": "orchestral", "sports_drive": "courtside", "mystery_drone": "strata",
         "nostalgic_retro": "analog", "uplifting_science": "strata", "gaming_synth": "hacker"}


# ── adapt ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _words(v) -> list:
    out = []
    for x in (v if isinstance(v, (list, tuple)) else []):
        w = re.sub(r"[^a-z0-9& -]", "", str(x).lower()).strip()
        w = re.sub(r"\s+", " ", w)
        if 3 <= len(w) <= 24 and w not in out:
            out.append(w)
    return out


def _phrase(v) -> str:
    p = re.sub(r"[^\w ,'&-]", " ", str(v or ""), flags=re.UNICODE)
    return re.sub(r"\s+", " ", p).strip()[:90]


def _hits(phrase: str, words) -> bool:
    low = phrase.lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", low) for w in words)


def _num(v, lo, hi, default):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


# ── the gates adapt() holds every id to (the brain's menus already do; a genome that names a draft, a stylised or
# a wrong-world entry, or a vibe's own default that is not approved yet, must not ship through here either) ──────
def _drafts_ok() -> bool:
    """AUTOSTYLE_DRAFTS=1 (review renders) lets draft entries through, as lookreg.prefilter does."""
    return os.environ.get("AUTOSTYLE_DRAFTS", "").strip().lower() in ("1", "true", "yes")


def _title_ctx(g: dict) -> dict:
    ana = g.get("analysis") if isinstance(g.get("analysis"), dict) else {}
    genre = [str(x) for x in (ana.get("genre") or []) if x]
    return {"tags": set(genre) | {str(x) for x in (ana.get("tone") or []) if x}, "genre": genre,
            "tragedy": bool(ana.get("tragedy")), "tier": str(g.get("tier") or ""),
            "world": str(g.get("world") or ""), "ground": str(g.get("ground") or "")}


def _passes(e, ctx: dict) -> bool:
    """lookreg.allowed's rules for one entry; an axis the genome does not name (no world, no tier) is not held
    against the entry."""
    if not isinstance(e, dict):
        return False
    if ctx["tragedy"] and (not e.get("tragedy_ok", True) or "tragedy" in (e.get("avoid") or [])):
        return False
    if e.get("tier", "documentary") == "stylised" and ctx["tier"] not in ("stylised", ""):
        return False
    if set(e.get("avoid") or []) & (ctx["tags"] - {"tragedy"}):
        return False
    here = {ctx["world"], ctx["ground"]} - {""}
    need = list(((e.get("requires") or {}).get("world")) or [])
    if need and here and not (here & set(need)):
        return False
    if here & set(((e.get("excludes") or {}).get("world")) or []):
        return False
    return True


def _usable(axis: dict, eid: str, ctx: dict) -> bool:
    """The entry passes the title and the status gate (SPEC 7.6): approved; a documentary-tier draft only when no
    approved entry of the axis passes; any draft under AUTOSTYLE_DRAFTS=1."""
    e = axis.get(eid)
    if not _passes(e, ctx):
        return False
    if e.get("status") == "approved" or _drafts_ok():
        return True
    return e.get("tier", "documentary") == "documentary" and \
        not any(x.get("status") == "approved" and _passes(x, ctx) for x in axis.values())


def _fit(e: dict, ctx: dict) -> float:
    fits = set(e.get("fits") or [])
    return 2.0 * len(fits & set(ctx["genre"])) + 0.5 * len(fits & ctx["tags"]) + (0.3 if "any" in fits else 0.0)


def vibe_for(genome: dict) -> str:
    """The genome's vibe when it passes the gates; else on a tragedy disaster_dread (disasters) or
    serious_documentary; else the usable vibe that fits the title's tags best (serious_documentary on a tie)."""
    g = genome if isinstance(genome, dict) else {}
    music = g.get("music") if isinstance(g.get("music"), dict) else {}
    ctx = _title_ctx(g)
    v = str(music.get("vibe") or "")
    if _usable(VIBES, v, ctx):
        return v
    if ctx["tragedy"]:
        return "disaster_dread" if "disaster" in ctx["genre"] and _usable(VIBES, "disaster_dread", ctx) \
            else "serious_documentary"
    ok = [k for k in VIBES if _usable(VIBES, k, ctx)]
    return max(ok, key=lambda k: (_fit(VIBES[k], ctx), k == "serious_documentary")) if ok else "serious_documentary"


def flavor_for(genome: dict, vibe: str) -> str:
    """The genome's SFX flavour, else the vibe's own, when it passes the gates (tragedy, stylised tier, the world it
    belongs to, approved); else cinematic_subtle."""
    g = genome if isinstance(genome, dict) else {}
    sfx = g.get("sfx") if isinstance(g.get("sfx"), dict) else {}
    ctx = _title_ctx(g)
    if not ctx["tier"]:                         # a genome without a tier: stylised only with a stylised vibe
        ctx["tier"] = "stylised" if (VIBES.get(vibe) or {}).get("tier") == "stylised" else "documentary"
    for f in (str(sfx.get("flavor") or ""), str(((VIBES.get(vibe) or {}).get("params") or {}).get("sfx") or "")):
        if f and _usable(SFX_FLAVORS, f, ctx):
            return f
    return "cinematic_subtle"


def adapt(genome: dict, lang: str = "en") -> dict:
    """genome -> {"sound": {...}, "music": {...}} look fragment (sound workstream). {} = today's music + SFX."""
    g = genome if isinstance(genome, dict) else {}
    music = g.get("music") if isinstance(g.get("music"), dict) else {}
    if not music:
        return {}
    ana = g.get("analysis") if isinstance(g.get("analysis"), dict) else {}
    tragedy = bool(ana.get("tragedy"))
    vibe = vibe_for(g)
    p = VIBES[vibe]["params"]
    flavor = flavor_for(g, vibe)
    fp = SFX_FLAVORS[flavor]["params"]
    # whole-word avoid: the vibe's own, the tragedy guard and the title's (genome) words FIRST, then the base list,
    # minus what the vibe allows; "vocals" never (the search already asks for no vocals, and "no vocals" is a tag on
    # every instrumental). No cap that could drop the title's own words (the matcher takes 100+ words easily).
    allow = set(_words(p.get("allow")))
    avoid = [w for w in _words(list(p.get("avoid") or []) + (AVOID_TRAGEDY if tragedy else [])
                               + list(music.get("avoid") or []) + AVOID_BASE)
             if w not in allow and w not in ("vocals", "vocal", "no vocals")]
    # acts: the genome's (title-specific phrases, the writer's mood words), then the vibe's own to reach 3
    acts, seen = [], set()
    for a in (music.get("acts") if isinstance(music.get("acts"), list) else [])[:5]:
        if not isinstance(a, dict):
            continue
        mood = re.sub(r"[^a-z]", "", str(a.get("mood") or "").lower())
        phrase = _phrase(a.get("phrase"))
        base = str(a.get("base") or "").lower()
        base = base if base in BASES else "dramatic"
        if not MOOD_RX.match(mood) or mood in seen:
            continue
        if not phrase or _hits(phrase, avoid):
            phrase = next((d["phrase"] for d in p["acts"] if d["base"] == base), p["acts"][0]["phrase"])
        seen.add(mood)
        acts.append({"mood": mood, "base": base, "phrase": phrase})
    for d in p["acts"]:
        if len(acts) >= 3:
            break
        if d["mood"] not in seen:
            seen.add(d["mood"])
            acts.append(dict(d))
    mus = {a["mood"]: a["phrase"] for a in acts}
    mus[""] = acts[0]["phrase"]
    for base in BASES:
        if base in mus:
            continue
        a = next((a for a in acts if a["base"] == base), None) or next((d for d in p["acts"] if d["base"] == base),
                                                                       None)
        mus[base] = (a or acts[0])["phrase"]
    bases = {a["mood"]: a["base"] for a in acts}
    bases[""] = acts[0]["base"]
    for base in BASES:
        bases.setdefault(base, base)
    slugs_b = p.get("slugs") or {}
    slugs = {m: [s for s in slugs_b.get(b, []) if s in EPI_MOODS] for m, b in bases.items()}
    try:
        bpm = [int(x) for x in (music.get("bpm") or [])][:2]
        bpm = [max(40, min(170, bpm[0])), max(40, min(180, bpm[1]))] if len(bpm) == 2 and bpm[0] < bpm[1] \
            else list(p["bpm"])
    except (TypeError, ValueError):
        bpm = list(p["bpm"])
    mix_in = music.get("mix") if isinstance(music.get("mix"), dict) else {}
    mix = dict(p["mix"])
    mix["music_rel_db"] = _num(mix_in.get("music_rel_db"), -14.0, -3.0, mix["music_rel_db"])
    mix["duck_db"] = _num(mix_in.get("duck_db"), -9.0, -1.0, mix["duck_db"])
    if str(mix_in.get("chapter_turn") or "") in ("stop", "carry"):
        mix["chapter_turn"] = str(mix_in["chapter_turn"])
    if tragedy:
        mix["music_rel_db"] = min(mix["music_rel_db"], -8.0)
    ep = fp.get("epidemic") or {}
    sound = {"vibe": vibe, "sfx_flavor": flavor, "sfx_swap": {k: [list(x) for x in v] for k, v in fp["swap"].items()},
             "sfx_files": bool(fp.get("files")),
             "music_rel_db": mix["music_rel_db"], "duck_db": mix["duck_db"], "chapter_turn": mix["chapter_turn"],
             "epidemic": {"music": mus, "opening": acts[0]["mood"], "arc": [a["mood"] for a in acts],
                          "bases": bases, "slugs": slugs,
                          "genres_not": [s for s in p.get("genres_not") or [] if s in EPI_GENRES
                                         and s not in allow],
                          "avoid": avoid[:AVOID_MAX], "allow": sorted(allow), "bpm": bpm,
                          "local": {"want": dict(p["local"].get("want") or {}),
                                    "shun": list(p["local"].get("shun") or [])},
                          "sfx_flavor": str(ep.get("sfx_flavor") or ""),
                          "sfx_terms": {k: list(v) for k, v in (ep.get("sfx_terms") or {}).items()},
                          "sfx_roles": list(ep.get("sfx_roles") or [])}}
    return {"sound": sound, "music": {"shelf": SHELF.get(vibe, "documentary"), "mood": []}}


def demo() -> str:
    """One text sheet of every vibe and flavour (the sound WS's contact sheet; nothing to render)."""
    lines = []
    for vid, e in VIBES.items():
        p = e["params"]
        lines.append(f"{vid} [{e['tier']}, {e['status']}] bpm {p['bpm']} mix {p['mix']} sfx {p['sfx']}")
        for a in p["acts"]:
            lines.append(f"    {a['mood']:<13} {a['base']:<9} {a['phrase']}")
    for fid, e in SFX_FLAVORS.items():
        lines.append(f"{fid} [{e['tier']}, {e['status']}]: " + ", ".join(f"{k}->{'/'.join(x[0] for x in v)}"
                                                                         for k, v in e["params"]["swap"].items()))
        if (e.get("requires") or {}).get("world"):
            lines.append(f"    worlds: {', '.join(e['requires']['world'])}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(demo())
