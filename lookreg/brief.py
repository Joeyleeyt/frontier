"""lookreg.brief — the creator's brief (the "Extra instructions" box) read for the style design (stdlib only).

Robin 2026-10-04: "make sure to use the extra instructions that the user writes there, it's like a prompt basically."
The brief is the HIGHEST-priority input of autostyle: a look the creator describes ("make it look like a 90s VHS
tape", "neon cyberpunk", "like Johnny Harris") must visibly win over the generator's own taste — over the world's
defaults, the anti-repeat memory, the documentary tier, the era gates and the registries' status gate. Only the
HARD RULES below stand above it.

Most creators use the box for CONTENT ("mention the last store in Bend", "focus on the dust storms of 1935", "talk
about the VHS late fees and how Netflix killed Blockbuster"). Content never becomes a look (v1.1, the review of
2026-10-04): a pin comes only from a sentence that is about the look.

    read(text, reading=None)  -> pins: what the code fixes from the brief. With the model's reading (autostyle call
                                 A's "brief_reading": {about_look, look, must, must_not, reference}) the MODEL decides
                                 what is a look: pins come only from its look / must / reference when about_look is
                                 true, bans from its must_not (scoped: "no light leaks on every cut" bans that use,
                                 not the asset), plus a ban in the creator's own look words the model left out.
                                 Without a reading (offline, or the model gave none), a cue in the creator's words
                                 counts only when it is a look term by itself ("light leaks", "film grain",
                                 "letterbox") or sits in a look clause ("make it look like...", "...style", a bare
                                 tag such as "neon cyberpunk" or "old TV sets"); a channel counts only as a style
                                 reference ("like Johnny Harris", "Netflix-style"), never as a subject.
    block(pins, stage)        -> the prompt block for the analysis / concepts / genome / genkit / scenes prompts
    summary(pins)             -> one line for the log

Pins: worlds (best first), wants (axis -> id), hero, fx, assets (the creator's ASKS: [id, when] — they pass the taste
gates), suggest (the look's TASTE: [id, when] the palette offers through the normal gates — "a warm look" suggests a
warm-memory light leak, it does not force one), ban_assets, ban_pairs ([id, when] — a use ruled out), ban_fx.
"""
import hashlib
import re
import unicodedata

VERSION = "1.1-brief"

HARD_RULES = ("truth: nothing invented on screen — no made-up facts, quotes, documents or footage",
              "no burned-in source text on real footage (subtitles, captions, lower thirds, channel bugs)",
              "captions always at the bottom of the frame",
              "no repeated footage: a real clip plays once")

# ── the grammar of a look sentence ────────────────────────────────────────────────────────────────────────────────
_NEG = (r"(?:\bno\b|\bnot\b|\bwithout\b|\bnever\b|\bdon'?t\b|\bdo not\b|\bavoid\w*|\bskip\b|\bzero\b|\bbez\b|"
        r"\bžádn\w*|\bzadn\w*|\bnechci\b|\bnepou\w*|\bohne\b|\bkein\w*|\bbrak\b|\bnie\b|\bbez\b)")
# a word inside a match that turns the negation before it away ("no light leaks on every cut, JUST at chapters")
_LIMIT = r"\b(?:just|only|but|except|instead|rather|jen|jenom|pouze|ale|kromě|nur|aber|tylko|lecz)\b"
# the scope of a negated use ("no light leaks ON EVERY CUT" rules out that use, not the asset)
_WALL = (r"\b(?:on|in|at|into|over|between|for|after|across|before)\s+(?:every|each|all(?:\s+the)?)\s+(?:cuts?|shots?|"
         r"clips?|transitions?|scenes?|frames?|edits?)\b|\bevery\s+(?:cut|shot|clip|transition|scene|frame|edit)\b|"
         r"\beverywhere\b(?!\s+else)|\ball the time\b|\bconstantly\b|\bthroughout\b|\bnon[- ]?stop\b|"
         r"\b(?:the|a) whole (?:film|video|thing)\b|\bover everything\b|\bna každ\w*|\bvšude\b|\bpořád\b")
_TOO_MUCH = r"\btoo (?:many|much)\b|\boverus\w*|\boverdo\w*|\bexcessiv\w*|\bso many\b|\bpříliš\b|\bmoc\b|\bzu viel\w*"
# a sub-clause that asks for content (what to say / show), not for a look
_CONTENT = (r"\b(?:mention\w*|talk\w*|explain\w*|focus\w*|cover\w*|include\w*|tell\w*|say\w*|discuss\w*|describe\w*|"
            r"show\w*|interview\w*|zmiň\w*|zmín\w*|řekn\w*|řekni|vysvětl\w*|popiš\w*|pověz\w*|mluv\w*|ukaž\w*|"
            r"erwähn\w*|erklär\w*|zeig\w*|wspomnij\w*|opowiedz\w*|wyjaśnij\w*|pokaż\w*)\b")
# a sub-clause that talks about the look (a weak cue counts only inside one, or as a bare tag)
_CTX = (r"\blook(?:s|ed|ing)?\b(?!\s+(?:at|into|for|up|back|after)\b)|\bstyl\w*|\baesthetic\w*|\bvibes?\b|"
        r"\bfeel(?:s|ing)?\s+(?:like|of|old|warm|retro|vintage|nostalgic|dark|gritty|cinematic|analog\w*|grainy|"
        r"moody|cold|raw)\b|\bthe feel\b|\bmood(?:y)?\b|\batmospher\w*|\bgrad(?:e|ed|ing)\b|\bpalette\b|\btextur\w*|"
        r"\boverlays?\b|\bfilters?\b|\bvisual(?:s|ly)?\b|\btransitions?\b|\bcinematic\b|\bediting\b|\bgraphics\b|"
        r"\b(?:visual|video|film|camera|retro|vintage|glitch|vhs|analog\w*|old[- ]film|tape) effects?\b|"
        r"\bcolou?r (?:grade|grading|palette|scheme|tones?|look)\b|\bshot (?:on|like)\b|\bon[- ]screen\b|"
        r"\bmake (?:it|the (?:film|video))\s+(?:look|feel|seem|all|fully|black|neon|warm|grainy|vintage|retro|dark)\b|"
        r"\bshould (?:look|feel)\b|\bover (?:every|each|the whole|all)\b|\bthroughout\b|\bwhole (?:film|video)\b|"
        r"\budělej (?:to|video|film)\b|\bať (?:to )?(?:je|vypadá|působí)\b|\bvzhled\w*|\bvypad\w*|\bvizuál\w*|\bnálad\w*|\batmosf\w*|\bpřechod\w*|\bgrafik\w*|\bfiltr\w*|\bbarvy\b|"
        r"\bwygląd\w*|\bklimat\w*|\boptik\b|\bstimmung\b|\beffekt\w*")
# a sub-clause about the sound ("dark and moody music") never pins a picture look
_AUDIO = (r"\b(?:music\w*|soundtracks?|songs?|score|voice\w*|voiceover|narrat\w*|sounds?|audio|sfx|hudb\w*|zvuk\w*|"
          r"hlas\w*|muzyk\w*|musik\w*|dźwięk\w*)\b")
# words that make a short phrase a thing in the story rather than a style tag
_THING = r"\b(?:the|this|that|these|those|his|her|their|its|our|of|from|about|when|how|why|who|which)\b"
_SEP = r"[,()\[\]]|\s[—–-]\s|—|–|\b(?:and|but|plus|whereas|while|ale|und|aber|oraz|lecz)\b"

# cue id -> (strong regex: a look term by itself, weak regex: counts only in a look clause or as a bare tag, pins).
# Axis keys are autostyle.AXES keys; "hero" = a signature device; "assets" = the creator's asks (lookreg.assets
# palette entries [id, when]); "suggest" = the look's taste (offered through the normal gates); "worlds" =
# lookreg.worlds ids, best first; "fx" = lookreg.fx treatments / transitions / finish. Every id is re-checked against
# the registries by the caller.
CUES = {
    "vhs": (r"\bvhs[- ](?:look|style|aesthetic|effect|filter|overlay|lines|noise|grain|vibe|feel|tape look)\b|"
            r"\b(?:tape|camcorder|home[- ]?video) (?:look|aesthetic|style|feel|vibe)\b|tracking (?:lines|noise)|"
            r"analog(?:ue)? video (?:look|style)|\bvhs[- ]?looking\b|\bvhsk\w* (?:look|styl\w*|vzhled\w*)",
            r"\bvhs\b|camcorder|video ?tape|videotape|home[- ]?video|\bkazet\w*|\bvhsk\w*",
            {"label": "a VHS tape look", "tier": "stylised", "worlds": ["broadcast_archive", "newsroom_1980s"],
             "wants": {"texture": "vhs", "grade": "kodachrome_warm", "glow": "halation"},
             "fx": {"treatments": [{"id": "vhs_tape", "rule": "any", "max": 12}],
                    "transitions": [{"id": "crt_off", "at": "chapter", "max": 4}]},
             "assets": [["overlay_vhs", "whole_film"], ["vhs_lines", "whole_film"]],
             "suggest": [["tv_1970s", "archive_shots"]]}),
    "neon": (r"\bneon (?:look|style|glow|aesthetic|colou?rs?|vibe|grade|titles?|night look)\b|"
             r"\bcyber ?punk (?:look|style|aesthetic|vibe|feel|grade|colou?rs?)\b|"
             r"\b(?:synth|retro) ?wave (?:look|style|aesthetic|vibe|colou?rs?)\b|\btron\b (?:look|style)",
             r"\bneon\b|cyber ?punk|synth ?wave|retro ?wave|blade runner|\btron\b|night ?city",
             {"label": "neon night", "tier": "stylised", "worlds": ["neon_city", "arcade_hud", "trading_floor"],
              "wants": {"glow": "neon", "grade": "tungsten_night", "frame": "scope_239", "text_hero": "neon_line"},
              "fx": {"transitions": [{"id": "glitch_slice", "at": "reveal", "max": 4}]},
              "ban_assets": ["overlay_dust", "lightleak"]}),
    "film": (r"\b(?:8|16|35|70) ?mm (?:film )?(?:look|grain|style|feel)\b|\bold film (?:look|grain|stock|feel|style)\b|"
             r"\bfilm (?:look|grain|stock look|print look|emulation)\b|\bcelluloid (?:look|feel)\b|"
             r"\bsuper ?8 (?:look|style|feel)\b|\banalog(?:ue)? film (?:look|feel)\b|\bgrainy (?:look|film|footage)\b|"
             r"\bfilmov\w* (?:look|vzhled\w*|zrno)",
             r"\b(?:8|16|35|70) ?mm\b|\bold film\b|celluloid|projector|super ?8|\bkodak\b|analog(?:ue)? film|\bgrainy\b",
             {"label": "projected film", "worlds": ["broadcast_archive", "sun_bleached_atlas", "cold_war_paper"],
              "wants": {"frame": "film_gate"}, "fx": {"finish": ["gate_weave_light", "halation_soft"]},
              "assets": [["overlay_dust", "archive_shots"]], "suggest": [["lightleak", "chapter_turn"]]}),
    "bw": (r"\bmake (?:it|the (?:film|video)) (?:all |fully )?black[- ]and[- ]white\b|"
           r"black[- ]and[- ]white (?:look|grade|film look|style|visuals|edit|only)\b|\bmonochrome (?:look|grade|style)\b|"
           r"\bčernobíl\w* (?:styl\w*|look|vzhled\w*|obraz\w*)|schwarz-?wei\w* (?:look|optik|stil)",
           r"black[- ]and[- ]white|\bb ?& ?w\b|\bb/w\b|monochrome|černobíl\w*|schwarz-?wei\w*",
           {"label": "black and white", "wants": {"grade": "mono_silver", "sat_grade": "mono"}}),
    "noir": (r"\bnoir (?:look|style|feel|lighting|vibe)\b|\bfilm noir\b|hard[- ]?boiled (?:look|style)",
             r"\bnoir\b|hard[- ]?boiled",
             {"label": "noir", "wants": {"grade": "mono_silver"}, "fx": {"finish": ["vignette_heavy"]}}),
    "warm": (r"\bwarm (?:look|tones?|colou?rs?|light|grade|film|palette)\b|\bgolden (?:tones?|look|grade)\b|"
             r"\bnostalgic (?:look|feel|tone|grade|vibe)\b|\btepl\w* (?:barv\w*|tón\w*|světl\w*|look)",
             r"\bwarm\b|nostalgi\w*|golden (?:light|hour)|sun[- ]?lit",
             {"label": "warm, nostalgic", "wants": {"grade": "golden_hour", "glow": "halation"},
              "suggest": [["lightleak", "warm_memory"]]}),
    "light_leaks": (r"light ?leaks?|lens ?burns?|film[- ]?burn (?:transitions?|effects?)",
                    r"film ?burns?|light ?flares?",
                    {"label": "light leaks", "assets": [["lightleak", "chapter_turn"]],
                     "suggest": [["lightleak", "time_jump"]]}),
    "leaks_more": (r"\b(?:lots of|plenty of|many|more|a lot of|loads of|heavy|hodně|víc|více) (?:light ?leaks?|"
                   r"film ?burns?|lens ?burns?)|(?:light ?leaks?|film ?burns?) (?:a lot|lots)\b",
                   "", {"label": "plenty of light leaks", "assets": [["lightleak", "chapter_turn"],
                                                                    ["lightleak", "time_jump"]],
                        "suggest": [["lightleak", "warm_memory"]], "neg_scoped": True}),   # "not lots of" = fewer
    "leaks_at_chapters": (r"(?:light ?leaks?|film ?burns?|lens ?burns?)[^.;!?:]{0,40}?\bchapters?\b|"
                          r"\bchapters?\b[^.;!?:]{0,25}?(?:light ?leaks?|film ?burns?)|"
                          r"(?:light ?leaks?|film ?burns?)[^.;!?:]{0,25}?\bkapitol\w*",
                          "", {"label": "a light leak at each chapter", "assets": [["lightleak", "chapter_turn"]]}),
    "leaks_everywhere": (r"(?:light ?leaks?|film ?burns?|lens ?burns?)[^.;!?:]{0,30}?(?:" + _WALL + ")",
                         "", {"label": "light leaks on every cut", "assets": [["lightleak", "every_cut"]],
                              "ban": "use", "gap_free": True}),
    "dust": (r"\bfilm dust\b|\bdust (?:and scratches|overlay|specks|particles)\b|\bdusty (?:look|film|print)\b|"
             r"\bfilm scratch\w*|\bscratched film\b|\bfilm damage\b|\bfilmov\w* prach\w*|škrábanc\w*",
             r"\bdust\b|\bdusty\b|\bscratch(?:es|ed)\b|\bprach(?:u|em)?\b",
             {"label": "film dust", "assets": [["overlay_dust", "whole_film"]]}),
    "old_tv": (r"\b(?:on|in|inside|through) (?:an? )?(?:old|retro|vintage|crt) (?:tvs?|televisions?|tv sets?|screens?)\b|"
               r"\bcrt (?:look|effect|screens?|frame|scanlines)\b|\bretro tv (?:look|frame)\b|"
               r"\bold (?:tvs?|televisions?|tv sets?) (?:look|effect|frames?|overlay)\b|star\w* televiz\w* (?:look|efekt)",
               r"\bold (?:tvs?|televisions?|tv sets?)\b|\bcrt\b|\btv sets?\b|\btelevision sets?\b|\bretro tvs?\b|"
               r"star\w* televiz\w*",
               {"label": "old TV sets", "assets": [["tv_1970s", "archive_shots"]],
                "fx": {"transitions": [{"id": "crt_off", "at": "chapter", "max": 3}]}}),
    "clean": (r"\bclean (?:look|style|design|edit|and modern|modern)\b|\bminimalis\w*|\bminimal (?:look|style|design)\b|"
              r"\bsleek (?:look|style)\b|apple[- ]like|\bno effects\b|čist\w* (?:styl\w*|look|design\w*|vzhled\w*)|"
              r"\bmodern\w* look\b",
              r"\bsleek\b",
              {"label": "clean and minimal", "wants": {"grade": "clean709", "glow": "none"},
               "fx": {"finish": ["clean"]}, "ban_assets": ["overlay_dust", "overlay_vhs", "vhs_lines", "lightleak"]}),
    "dark": (r"\bdark (?:look|tone|mood|style|grade|and moody|atmosphere)\b|\bsinister (?:look|feel)\b|"
             r"\bgritty (?:look|style|feel)\b|temn\w* (?:styl\w*|look|nálad\w*|atmosf\w*)",
             r"\bmoody\b|\bgritty\b|ponur\w*|\btemn\w*",
             {"label": "dark and moody", "wants": {"grade": "tungsten_night"}, "fx": {"finish": ["vignette_heavy"]}}),
    "newspapers": (r"\b(?:more|lots of|many|plenty of) (?:old |real )?newspapers?\b|\bnewspaper (?:animations?|pages?|clippings?|look)\b|"
                   r"\bpress clippings?\b|novinov\w* (?:stránk\w*|výstřižk\w*|animac\w*)|"
                   r"\b(?:víc|více|hodně) novin\w*|zeitungs?(?:seiten|ausschnitt\w*)",
                   r"\bnoviny\b|gazet\w*|\bfront pages?\b|\b(?:old|real) newspapers?\b",
                   {"label": "more newspapers", "hero": "director:headline", "wants": {"headline_skin": "desk_lamp"}}),
    "maps": (r"\b(?:more|lots of|many|animated|a lot of|plenty of) maps?\b|\bmaps? (?:first|heavy|animations?|everywhere)\b|"
             r"\bmap[- ]heavy\b|\b(?:víc|více|hodně|spousta|spoustu) map\w*|\banimovan\w* map\w*|geograph\w* (?:look|style)",
             r"\bmapy\b",
             {"label": "maps first", "hero": "director:map", "wants": {"opening": "satellite_dive"}}),
    "glitch": (r"\bglitch(?:y|es)? (?:look|style|effects?|transitions?|cuts?|vibe|aesthetic)\b|\bglitchy\b|"
               r"\bhacker (?:look|style)\b|\bdigital noise\b|\bcyber (?:look|style)\b|\bdatamosh\w*",
               r"\bglitch\w*",
               {"label": "digital glitch", "fx": {"transitions": [{"id": "glitch_slice", "at": "reveal", "max": 4}]},
                "wants": {"sfx_flavor": "tech_digital"}}),
    "letterbox": (r"\bletter ?box(?:ed|ing)?\b(?!d)|\bcinema(?:tic)? bars\b|\bblack bars\b|\b2[.,]39\b|\banamorphic\b",
                  r"\bwidescreen\b",
                  {"label": "cinema bars", "wants": {"frame": "scope_239"}}),
    "collage": (r"\bcollage (?:look|style|edit|animations?)\b|\bscrap ?book (?:look|style)\b|\bpaper[- ]cut[- ]?outs?\b|"
                r"\bvox[- ]style\b|koláž\w*|kolaz\w*",
                r"\bcollage\b|\bscrap ?book\b|\bcut[- ]?outs?\b",
                {"label": "paper collage", "hero": "director:vox", "wants": {"opening": "vox_collage"}}),
    "eighties": (r"(?:19)?80s (?:look|style|feel|vibe|aesthetic|tv look|broadcast look)\b|\beighties (?:look|style|feel)\b|"
                 r"\bretro 80s\b|(?:look|feel)s? like (?:the )?(?:19)?80s|osmdesát\w* (?:styl\w*|look|vzhled\w*)",
                 r"\beighties\b",
                 {"label": "the 1980s", "worlds": ["newsroom_1980s"], "wants": {"grade": "kodachrome_warm"}}),
    "cold_war": (r"cold[- ]war (?:look|style|feel|aesthetic|paper)\b|(?:soviet|kgb) (?:look|style|aesthetic)\b|"
                 r"studen\w* válk\w* (?:styl\w*|look)",
                 "", {"label": "cold-war paper", "worlds": ["cold_war_paper", "state_archive"],
                      "wants": {"grade": "cold_steel"}}),
}

# a channel or a film the creator names as the look to follow -> what its look is made of (technique only: never its
# logo, name or branding on screen). In the creator's words a name counts only as a STYLE reference ("like Johnny
# Harris", "a Netflix-style doc", "ve stylu LEMMiNO"); "how Netflix killed Blockbuster" is a subject.
REFERENCES = {
    "johnny harris": (r"johnny ?harris", {"label": "Johnny Harris", "hero": "director:map",
                                         "worlds": ["sun_bleached_atlas", "dark_globe"],
                                         "wants": {"map_look": "engraved_atlas", "opening": "satellite_dive",
                                                   "grade": "golden_hour", "texture": "paper"},
                                         "suggest": [["lightleak", "chapter_turn"]]}),
    "vox": (r"\bvox\b", {"label": "Vox", "hero": "director:vox", "worlds": ["newsroom_1980s", "editorial_white"],
                         "wants": {"opening": "vox_collage", "headline_skin": "clean_web"}}),
    "lemmino": (r"lemmino", {"label": "LEMMiNO", "worlds": ["dark_globe", "signal_intercept"],
                             "wants": {"frame": "scope_239", "grade": "cold_steel", "glow": "none",
                                       "opening": "black_one_line"}, "fx": {"finish": ["vignette_soft"]},
                             "ban_assets": ["overlay_dust", "lightleak"]}),
    "netflix": (r"netflix", {"label": "a Netflix documentary", "wants": {"frame": "scope_239", "grade": "teal_steel",
                                                                         "opening": "soundup_cold_open"}}),
    "magnates": (r"magnates ?media|magnatesmedia", {"label": "MagnatesMedia", "worlds": ["glass_tower", "trading_floor"],
                                                   "wants": {"text_hero": "giant_number", "grade": "clean709"}}),
    "fern": (r"\bfern\b", {"label": "fern", "worlds": ["case_file", "cold_war_paper"],
                           "wants": {"grade": "mono_silver", "opening": "black_one_line"}}),
    "wendover": (r"wendover|real ?life ?lore", {"label": "Wendover / RealLifeLore", "hero": "director:map",
                                                "worlds": ["dark_globe", "blueprint_lab"],
                                                "wants": {"map_look": "clean", "opening": "satellite_dive"}}),
}
_REF_BEFORE = (r"(?:\blike\b|\bà la\b|\ba la\b|\bstyle of\b|\binspired by\b|\bsimilar to\b|\bin the vein of\b|"
               r"\b(?:feel|look|vibe|way|manner) of\b|\bjako\b|\bve stylu\b|\bpo vzoru\b|\bjak(?:o)? u\b|\bwie\b|"
               r"\bim stil(?: von)?\b|\bw stylu\b|\bjak\b)(?:\s+(?:a|an|the|some|one of|those|old|classic|early|"
               r"recent|real|proper|good))*\s*$")
_REF_AFTER = (r"^(?:'s)?[\s-]*(?:(?:doc(?:umentar(?:y|ies))?|docs|videos?|channel|films?|series|editing|edits?)\s+)?"
              r"(?:style|styled|look|like|vibe|feel|esque|aesthetic|type|stylu|styl\w*|stil|-like)\b")


def fold(s: str) -> str:
    """Lower case, accents kept for the Czech/Polish cues but compatibility forms folded; curly quotes straight."""
    return unicodedata.normalize("NFKC", str(s or "")).lower().replace("’", "'").replace("‘", "'")


def sha(text: str) -> str:
    return hashlib.sha1(re.sub(r"\s+", " ", str(text or "").strip()).encode("utf-8")).hexdigest()[:12]


def _sentences(text: str) -> list:
    """Sentences: split on . ! ? ; : and new lines (never inside 2.39 or 16:9)."""
    return [s.strip() for s in re.split(r"(?<!\d)[.!?;:](?!\d)|\n+", text) if s.strip()]


def _scan(rx: str, text: str, strict: bool, weak: bool = False, all_neg: bool = False, ref: bool = False,
          gap_free: bool = False, neg_scoped: bool = False) -> dict:
    """{"pos", "neg", "scoped"} for one regex over a text.
    strict: the creator's own words (a weak cue needs a look clause or a bare tag; a reference needs a style marker);
    all_neg: the text is a list of things ruled out (the model's must_not); scoped: a negated USE ("no light leaks
    on every cut", "not too many light leaks") rules out that use, not the asset."""
    out = {"pos": False, "neg": False, "scoped": False}
    if not rx:
        return out
    for s in _sentences(text):
        for m in re.finditer(rx, s, re.I):
            a0, a1 = m.span()
            seps = [x.end() for x in re.finditer(_SEP, s[:a0], re.I)]
            lo = seps[-1] if seps else 0
            nx = re.search(_SEP, s[a1:], re.I)
            hi = a1 + nx.start() if nx else len(s)
            pre, sub, post = s[lo:a0], s[lo:hi], s[a1:hi]
            gap_neg = False
            if gap_free:                                # "a few light leaks, everywhere else clean" ≠ every cut;
                if re.search(r"\b(?:only|just|except|else|few|some|sparingly|rarely|occasional\w*|jen|pouze)\b",
                             m.group(0), re.I):
                    continue
                gap_neg = bool(re.search(_NEG, m.group(0), re.I))   # "light leaks at chapters, not on every cut"
            if re.search(_AUDIO, s[lo:hi], re.I):
                continue                                # the music / the voice, not the picture
            if strict and ref:
                if not (re.search(_REF_BEFORE, s[max(0, a0 - 40):a0], re.I) or re.search(_REF_AFTER, s[a1:a1 + 40],
                                                                                         re.I)):
                    continue                            # a name as the subject, not as a look to follow
            elif strict and weak:
                words = re.findall(r"\w+", sub)          # a bare tag: "old TV sets", "neon cyberpunk", "glitchy" —
                bare = (len(words) <= 4 and not re.search(_CONTENT, sub, re.I)   # not "the Kodak plant" (a thing
                        and not re.search(_THING, sub, re.I))                      # in the story)
                if not bare and (not re.search(_CTX, sub, re.I) or re.search(_CONTENT, pre, re.I)):
                    continue                            # content ("focus on the dust storms"), not a look
            negd = all_neg or gap_neg or (bool(re.search(_NEG + r"(?:\s+[\w'-]+){0,4}\s*$", pre, re.I))
                                          and not re.search(_LIMIT, m.group(0), re.I))
            if not negd:
                out["pos"] = True
            elif neg_scoped or re.search(_WALL, post, re.I) or re.search(_TOO_MUCH, pre + m.group(0), re.I):
                out["scoped"] = True
            else:
                out["neg"] = True
    return out


def _cue_hits(text: str, strict: bool, all_neg: bool = False) -> dict:
    """{cue: {"pos", "neg", "scoped"}} for every cue and reference that appears in a text."""
    hits = {}
    if not text.strip():
        return hits
    for cue, (strong, weak, p) in CUES.items():
        h = _scan(strong, text, strict, all_neg=all_neg, gap_free=bool(p.get("gap_free")),
                  neg_scoped=bool(p.get("neg_scoped")))
        if weak:
            w = _scan(weak, text, strict, weak=True, all_neg=all_neg)
            h = {k: h[k] or w[k] for k in h}
        if any(h.values()):
            hits[cue] = h
    for cue, (rx, _p) in REFERENCES.items():
        h = _scan(rx, text, strict, all_neg=all_neg, ref=True)
        if any(h.values()):
            hits[cue] = h
    return hits


def _def(cue: str) -> dict:
    return CUES[cue][2] if cue in CUES else REFERENCES[cue][1]


def _add(pins: dict, cue: str, p: dict) -> None:
    pins["cues"].append(cue)
    if p.get("label"):
        pins["labels"].append(p["label"])
    if p.get("tier") == "stylised":
        pins["tier"] = "stylised"
    for w in p.get("worlds") or []:
        if w not in pins["worlds"]:
            pins["worlds"].append(w)
        pins.setdefault("_wn", {})[w] = pins.setdefault("_wn", {}).get(w, 0) + 1
    for k, v in (p.get("wants") or {}).items():
        pins["wants"].setdefault(k, v)          # the first cue that names an axis keeps it
    if p.get("hero") and not pins.get("hero"):
        pins["hero"] = p["hero"]
    for k in ("treatments", "transitions", "finish"):
        for it in (p.get("fx") or {}).get(k) or []:
            key = it if isinstance(it, str) else it.get("id")
            if key not in {(x if isinstance(x, str) else x.get("id")) for x in pins["fx"][k]}:
                pins["fx"][k].append(it)
    for a in p.get("assets") or []:
        if list(a) not in pins["assets"]:
            pins["assets"].append(list(a))
    for a in p.get("suggest") or []:
        if list(a) not in pins["suggest"]:
            pins["suggest"].append(list(a))
    for b in p.get("ban_assets") or []:          # a cue's taste ("clean" keeps dust out): an AVOID, which an asset
        if b not in pins["avoid_assets"]:          # the brief asks for by name still beats
            pins["avoid_assets"].append(b)
    if cue in REFERENCES and not pins["reference"]:
        pins["reference"] = p.get("label") or cue


def _ban(pins: dict, cue: str, p: dict, scoped: bool = False) -> None:
    """A cue the brief rules out. scoped (or a cue that is itself a use, "light leaks on every cut"): only the
    wallpaper uses of its assets go; otherwise the assets and the cue's own devices go."""
    use_only = scoped or p.get("ban") == "use"
    pins["banned_cues"].append(cue + (" (that use only)" if use_only else ""))
    assets = list(p.get("assets") or []) + list(p.get("suggest") or [])
    for a in assets:
        if use_only:
            pairs = [list(a)] if p.get("ban") == "use" else [[a[0], "every_cut"], [a[0], "whole_film"]]
            for pr in pairs:
                if pr not in pins["ban_pairs"]:
                    pins["ban_pairs"].append(pr)
        elif a[0] not in pins["ban_assets"]:
            pins["ban_assets"].append(a[0])
    if use_only:
        return
    for k in ("treatments", "transitions"):
        for it in (p.get("fx") or {}).get(k) or []:
            if it["id"] not in pins["ban_fx"]:
                pins["ban_fx"].append(it["id"])


def empty(text: str = "") -> dict:
    return {"v": VERSION, "text": str(text or "")[:4000], "sha": sha(text) if text else "", "about_look": False,
            "source": "", "cues": [], "banned_cues": [], "labels": [], "tier": "", "worlds": [], "wants": {},
            "hero": "", "fx": {"treatments": [], "transitions": [], "finish": []}, "assets": [], "suggest": [],
            "ban_assets": [], "ban_fx": [], "avoid_assets": [], "ban_pairs": [],
            "reference": "", "must": [], "must_not": [], "look": "", "applied": [], "ignored": []}


def read(text: str, reading: dict = None) -> dict:
    """The pins the code takes from a brief. reading = the model's reading of it ({about_look, look, must, must_not,
    reference} in English, autostyle call A): when it carries about_look, the model decides what is a look (see the
    module doc); without one the creator's own look sentences are read. {} -> empty(); never raises."""
    text = str(text or "").strip()
    pins = empty(text)
    if not text:
        return pins
    rd = reading if isinstance(reading, dict) else {}
    look = str(rd.get("look") or "")[:400]
    must = [str(x)[:160] for x in (rd.get("must") if isinstance(rd.get("must"), list) else [])][:8]
    must_not = [str(x)[:160] for x in (rd.get("must_not") if isinstance(rd.get("must_not"), list) else [])][:8]
    ref = str(rd.get("reference") or "")[:80]
    model = isinstance(rd.get("about_look"), bool)
    pins.update(look=look, must=must, must_not=must_not, reference="", source="model" if model else "words")
    own = _cue_hits(fold(text), strict=True)            # the creator's own LOOK sentences only
    if model and rd.get("about_look") is not True:
        pins["note"] = "the model read the brief as content only — no look pins (it still reaches every prompt)"
        return _finish(pins, rd)
    if model:
        pos = _cue_hits(fold(" . ".join([look] + must + [ref])), strict=False)
        neg = _cue_hits(fold(" . ".join(must_not)), strict=False, all_neg=True)
    else:
        pos, neg = own, {}
    for cue in list(CUES) + list(REFERENCES):
        p, ph, nh, oh = _def(cue), pos.get(cue) or {}, neg.get(cue) or {}, own.get(cue) or {}
        if ph.get("pos"):
            _add(pins, cue, p)
            if nh.get("scoped") or ph.get("scoped") or (model and oh.get("scoped")):
                _ban(pins, cue, p, scoped=True)         # "light leaks at chapters, not on every cut"
            continue
        if nh.get("neg") or nh.get("scoped"):
            if oh.get("pos") and not nh.get("scoped"):
                continue                                # the model's must_not never bans what the creator's own
            _ban(pins, cue, p, scoped=not nh.get("neg"))  # look words ask for
            continue
        if oh.get("neg") or oh.get("scoped"):           # a ban in the creator's own look words (the model may have
            _ban(pins, cue, p, scoped=not oh.get("neg"))  # left it out of must_not)
    return _finish(pins, rd)


def _finish(pins: dict, rd: dict) -> dict:
    # a cue the brief bans ("no light leaks") wins over the same asset another cue wanted; a cue's taste only keeps
    # out what nothing in the brief asked for; the taste's suggestions never repeat an ask or a ban
    bad = lambda a: a[0] in pins["ban_assets"] or list(a) in pins["ban_pairs"]  # noqa: E731
    wn = pins.pop("_wn", {})                    # a world two cues point at ("film look" + "like Johnny Harris" ->
    pins["worlds"].sort(key=lambda w: -wn.get(w, 0))   # sun_bleached_atlas) leads; ties keep the brief's order
    pins["assets"] = [a for a in pins["assets"] if not bad(a)]
    asked = {a[0] for a in pins["assets"]}
    pins["ban_assets"] += [b for b in pins.pop("avoid_assets") if b not in asked and b not in pins["ban_assets"]]
    pins["suggest"] = [a for a in pins["suggest"] if not bad(a) and list(a) not in pins["assets"]]
    for k in ("treatments", "transitions"):
        pins["fx"][k] = [t for t in pins["fx"][k] if t["id"] not in pins["ban_fx"]]
    if pins.get("source") == "model":
        pins["about_look"] = rd.get("about_look") is True
    else:
        pins["about_look"] = bool(pins["cues"] or pins["banned_cues"])
    return pins


def unlock_ids(pins: dict) -> list:
    """Every registry id the brief asked for by name (the caller lets these past the taste gates)."""
    p = pins or {}
    out = list((p.get("wants") or {}).values()) + list(p.get("worlds") or [])
    for k in ("treatments", "transitions"):
        out += [t.get("id") for t in ((p.get("fx") or {}).get(k) or []) if isinstance(t, dict)]
    out += [f for f in ((p.get("fx") or {}).get("finish") or []) if isinstance(f, str)]
    if p.get("hero"):
        out.append(p["hero"])
    return [x for x in dict.fromkeys(out) if x]


def summary(pins: dict) -> str:
    p = pins or {}
    if not p.get("text"):
        return "no brief"
    bits = []
    if p.get("labels"):
        bits.append("look: " + ", ".join(dict.fromkeys(p["labels"])))
    if p.get("reference"):
        bits.append(f"reference: {p['reference']}")
    if p.get("wants"):
        bits.append("pinned " + ", ".join(f"{k}={v}" for k, v in p["wants"].items()))
    if p.get("assets"):
        bits.append("assets " + ", ".join(f"{a[0]}@{a[1]}" for a in p["assets"]))
    if p.get("ban_assets") or p.get("ban_fx"):
        bits.append("banned " + ", ".join(list(p.get("ban_assets") or []) + list(p.get("ban_fx") or [])))
    if p.get("ban_pairs"):
        bits.append("not as " + ", ".join(f"{a[0]}@{a[1]}" for a in p["ban_pairs"]))
    return "; ".join(bits) or "the brief says nothing about the look (it still reaches the script and the director)"


def block(pins: dict, stage: str = "genome") -> str:
    """The brief as a prompt block. stage: analysis | concepts | genome | genkit | scenes."""
    p = pins or {}
    text = str(p.get("text") or "").strip()
    if not text:
        return ""
    rules = "; ".join(HARD_RULES)
    if stage == "scenes":                               # the kit's scene designer already has the raw text
        if not p.get("about_look"):
            return ""
        return ("\nTHE LOOK THE CREATOR ASKED FOR (read from their extra instructions; this film's style was designed "
                "for it): " + summary(p) + ". Your graphics must read as that look at a glance — its era, medium, "
                "palette and motion — never over the hard rules (" + rules + ").\n")
    head = ("THE CREATOR'S BRIEF — their own words for this one video (the \"extra instructions\" box). It is the "
            "HIGHEST-priority input of this design: follow it unless it breaks a hard rule (" + rules + "). When it "
            "describes a look — an era, a medium, a mood, a channel or film to follow — that look must visibly WIN "
            "over your own taste, over the world's defaults and over variety; learn a named channel's technique, never "
            "copy its logo, name or branding. What it asks the film to SAY or SHOW (a topic, a fact, a person, a "
            "place, a product as the subject) is content for the script and the director — never read it as a look."
            "\n\"\"\"\n" + text[:3000] + "\n\"\"\"\n")
    if stage == "analysis":
        return head
    pinned = summary(p)
    tail = {"concepts": "If the brief describes a look, EVERY concept realises it (the three differ only where the brief "
                        "is silent); otherwise the first concept is the one that serves the brief best.",
            "genome": "The code has already pinned what it could read from the brief: " + pinned + ". Build around "
                      "those pins (they are fixed), realise the rest of the brief's LOOK with the allowed ids, notes "
                      "and the asset palette (motivated moments, never wallpaper the brief did not ask for), and "
                      "report in brief_applied / brief_ignored exactly what you did with each instruction (content "
                      "instructions: 'script / director'; ignored only for a hard rule or something no id can draw).",
            "genkit": "Pinned from the brief: " + pinned + ". The kit's graphics language, palette, type and motion "
                      "must read as the brief's look at a glance."}.get(stage, "")
    return "\n" + head + tail + "\n"
