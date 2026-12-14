"""lookreg.worlds — WORLD presets (full design systems), OPENINGS and the 12 identity axes (owned by the brain WS).

A WORLD is a whole design system the brain builds a title's genome from (SPEC 7.4): the ground of every graphic,
the palette family and how the accent is derived, the font pairing, the motion grammar, the texture, the ONE glow
family and its strength cap, how real footage sits (frame), its film-stock grade family, push and finish, the caption
system, the text devices over footage and where they sit, the map look, the object stage, the headline skin, the
chapter cards, a small palette of transitions and treatments, the opening, the music vibe, the 3D preset and the
signature devices. The LLM picks a world + a concept + at most 10 overrides; every value below is an id from the
other registries (lookreg.fx / text / common / creative / maps / objects / sound / threed / pairings). Lists are
ordered: the first entry is the world's default, the rest are the alternatives the repair step walks.

Coherent by construction: a world never names a stylised entry unless the world itself is stylised, paper worlds
carry no neon/bloom, tragedies only reach worlds with tragedy_ok (the brain filters the rest).

    WORLDS / OPENINGS          {id: entry}  (entry params = the design system; status draft until reviewed)
    IDENTITY_AXES              the 12 axes the anti-repeat memory compares
    identity(genome) -> dict   the 12-axis identity of a genome (or of a world's defaults: default_genome(id))
    distance(a, b) -> int      how many of the 12 axes differ
    DOCUMENTARY_IDENTITY / V1_IDENTITY   plain Documentary and the v1 auto look (a new genome differs on >= 8)
    check() -> [problems]      every id a world names exists in its registry (run by python3 -m lookreg.worlds)
    LEARNED_WORLDS             a learned library style (reflearn) -> the world whose look it is (fern_nocturne)
adapt() writes no look keys: autostyle.build() reads the worlds.
A world may carry JOB needs (entry "requires": the job's 3D switch, real archival film, the era — checked by
lookreg.allowed against autostyle._ctx) and, for a 3D look, params look / features_on / reduced_allow / brief_cues
(nocturne_dossier, 2026-10-04: offered only when the job draws 3D and the story has real archival film).
"""
from .common import entry, TEXTURES, GLOW_FAMILIES

VERSION = "1.2-brain-nocturne"

_DOC = dict(tier="documentary", tragedy_ok=True, cost="free", status="draft")
_STY = dict(tier="stylised", tragedy_ok=False, avoid=["tragedy"], cost="free", status="draft")

# AI pictures (only when a title's real_share < 1.0): the look of the stills, tied to the world (look.still_suffix)
AI_LOOKS = {
    "photoreal_era": " Photoreal documentary still of the period, natural light, real materials and real places, "
                     "35 mm film grain, muted colour, no text, no watermark, no logo, no recognisable real face.",
    "archival_bw": " Archival black-and-white press photograph of the period, silver grain, natural light, real "
                   "places and objects, no text, no watermark, no logo, no recognisable real face.",
    "oil_painting": " Classical museum oil painting of the period, visible brushwork, natural chiaroscuro light, "
                    "faithful costume and architecture, no text, no watermark, no frame.",
    "engraving": " 19th-century copperplate engraving of the period, fine cross-hatching, black ink on cream "
                 "paper, faithful costume and architecture, no text, no watermark.",
}


def _w(desc, fits, *, ground, palette, pairing, motion, texture, glow, frame, grade, push, finish, captions, text,
       maps, objects, headlines, chapters, transitions, treatments, opening, music, threed, signature, real_share=1.0,
       ai_look="photoreal_era", scene_share_body=0.38, scene_share_hook=0.6, cut_s=4.0, vox=None, thumbnail="",
       reference="", stylised=False, avoid=(), era=None, transitions_alt=(), treatments_alt=(), status="draft",
       requires=None, look=None, features_on=(), reduced_allow=(), brief_cues=()):
    base = dict(_STY if stylised else _DOC)
    base["status"] = status                  # each world its own review status (the reviewer approves one by one)
    if avoid:
        base["avoid"] = sorted(set(base.get("avoid", [])) | set(avoid))
    if requires:                             # JOB needs (lookreg.allowed against autostyle._ctx): e.g. the job's 3D
        base["requires"] = {k: list(v) for k, v in requires.items()}      # switch, real archival film, the era
    # optional (2026-10-04, nocturne_dossier): look = look keys the world adds on top of the module fragments
    # (autostyle._world_look), features_on = switches its look turns on (features.resolve auto_own), reduced_allow =
    # the extra fragments the 3d channel's reduced genome keeps for it, brief_cues = lookreg.brief cues / references
    # whose look this world IS (it leads the brief's worlds when its requires hold)
    extra = {k: v for k, v in (("look", dict(look) if look else None), ("features_on", list(features_on)),
                                ("reduced_allow", list(reduced_allow)), ("brief_cues", list(brief_cues))) if v}
    # transitions / treatments = the world's DEFAULT footage punctuation; *_alt = the rest of its own palette (the
    # genome may only use ids from these two lists; the anti-repeat swaps an alt in when the defaults equal a
    # recent film's)
    params = {"ground": ground, "palette": palette, "pairing": list(pairing), "motion": list(motion),
              "texture": list(texture), "glow": glow, "frame": list(frame), "grade": list(grade), "push": list(push),
              "finish": list(finish), "captions": captions, "text": text, "maps": maps, "objects": objects,
              "headlines": headlines, "chapters": chapters, "transitions": list(transitions),
              "treatments": list(treatments), "transitions_alt": list(transitions_alt),
              "treatments_alt": list(treatments_alt), "opening": list(opening), "music": music, "threed": list(threed),
              "signature": signature, "real_share": real_share, "ai_look": ai_look,
              "scene_share_body": scene_share_body, "scene_share_hook": scene_share_hook, "cut_s": cut_s,
              "vox": vox or {}, "thumbnail": thumbnail, "reference": reference,
              "era": list(era) if era else None}
    params.update(extra)
    return entry(desc, fits=fits, params=params, ground=ground, **base)


def _t(id_, at, mx, gap=None):
    d = {"id": id_, "at": at, "max": mx}
    if gap is not None:
        d["min_gap_s"] = gap
    return d


def _r(id_, rule, mx, gap=None):
    d = {"id": id_, "rule": rule, "max": mx}
    if gap is not None:
        d["min_gap_s"] = gap
    return d


WORLDS = {
    "case_file": _w(
        "investigation case file: manila folders and typed index cards on a desk, footage seen through a monitor "
        "keyline, gritty bleach-bypass stock, typed datelines, one red stamp-ink accent",
        ["true_crime", "crime_org", "espionage", "mystery"],
        ground="paper_desk",
        palette={"bg": "#17140F", "ink": "#EFE6D2", "paper": "#E6DCC4", "accent": "#D0473C", "accent2": "#E8C547",
                 "sat": [0.45, 0.8], "alts": ["#E8C547", "#5E9FD6"]},
        pairing=["case_file", "newsprint_slab", "newsmagazine"], motion=["locked", "smooth_drift"],
        texture=["paper", "grain"], glow={"family": ["none", "halation"], "strength": 0.2, "cap": 0.3},
        frame=["inset_keyline", "scope_200", "full"], grade=["bleach_bypass", "tungsten_night", "cold_steel"],
        push=["slow_in", "none"], finish=["vignette_soft"],
        captions={"mode": ["line", "typewriter"], "pos": ["lower_third", "bottom"], "size": 50},
        text={"hero": ["typewriter", "redaction", "highlighter"], "label": ["dateline", "condensed_label"],
              "placement": ["dateline_credit", "lower_left"], "case": "upper"},
        maps={"look": ["investigator", "chart", "paper"], "sat_grade": ["mono", "cold_teal", "natural"]},
        objects={"spot_ground": ["paper", "fade"], "entrance": ["drop", "rise"],
                 "label": ["exhibit_card", "stencil_tag"], "textcut": ["stamp_word", "default"]},
        headlines={"skin": ["red_pen", "newsprint_dark", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("dip_black", "time_jump", 4, 60)],
        transitions_alt=[_t("dip_black", "chapter", 8)],
        treatments=[_r("freeze_punch", "person_named", 3, 60), _r("halftone", "low_res", 8)],
        treatments_alt=[_r("duotone_era", "archive", 6), _r("punch_detail", "reveal", 2, 120)],
        status="approved",
        opening=["black_one_line", "press_stack", "face_match_cut"],
        music={"vibe": ["true_crime_dark", "tense_investigation"], "sfx": ["analog_paper", "cinematic_subtle"]},
        threed=["noir", "documentary"],
        signature={"hero": ["director:press", "director:graphic:timeline", "text:typewriter"],
                   "support": ["fx:freeze_punch", "director:textcut", "director:headline", "director:graphic:pull"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.36, cut_s=3.8,
        vox={"stage": "a detective's desk: case folders, typed index cards, red string between photographs",
             "paper": "yellowed carbon copies and manila folders"},
        thumbnail="A real photograph from the case on a desk among case folders, hard desk-lamp light, deep "
                  "shadows; two to four words typed in a condensed sans, one word stamped in red.",
        reference="Barely Sociable evidence-on-black meets a Johnny Harris desk"),
    "glass_tower": _w(
        "corporate glass and steel: dark glass panels, cool teal-steel cinema stock in 2:1 bars, a slow lateral "
        "slider move, big counting figures on a right-hand column, one brand-colour accent",
        ["business", "finance_scandal", "tech"],
        ground="glass_dark",
        palette={"bg": "#0B1016", "ink": "#EEF2F6", "accent": "#3D8BFF", "accent2": "#9BE7FF", "sat": [0.5, 0.9], "alts": ["#F0A04B", "#3FD0B6", "#E5484D"]},
        pairing=["grotesk_tech", "geometric_stack", "playfair_magazine"], motion=["parallax_push", "smooth_drift"],
        texture=["none", "grain"], glow={"family": ["soft", "halo"], "strength": 0.5, "cap": 0.7},
        frame=["scope_200", "inset_keyline", "full"], grade=["teal_steel", "clean709", "cold_steel"],
        push=["drift_lateral", "slow_in"], finish=["vignette_soft"],
        captions={"mode": ["line"], "pos": ["bottom", "lower_third"], "size": 48},
        text={"hero": ["giant_number", "kinetic_stack", "tracking_title"], "label": ["chyron", "condensed_label"],
              "placement": ["right_panel", "lower_left"], "case": "upper"},
        maps={"look": ["dark_globe", "clean", "midnight"], "sat_grade": ["cold_teal", "natural"]},
        objects={"spot_ground": ["blur_deep", "colour_pop"], "entrance": ["turntable", "rise"],
                 "label": ["leader_callout", "none"], "textcut": ["default"]},
        headlines={"skin": ["clean_web", "default"], "press": False},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("flash_white", "reveal", 3, 90)],
        transitions_alt=[_t("dip_black", "chapter", 8)],
        treatments=[_r("punch_detail", "number", 3, 60)],
        treatments_alt=[_r("freeze_punch", "reveal", 2, 120)],
        status="approved",
        opening=["object_reveal", "press_stack", "face_match_cut"],
        music={"vibe": ["business_rise_fall", "tech_pulse"], "sfx": ["tech_digital", "cinematic_subtle"]},
        threed=["documentary", "hologram"],
        signature={"hero": ["director:graphic:number", "director:object", "text:giant_number"],
                   "support": ["director:headline", "fx:punch_detail", "director:graphic:chart",
                               "director:graphic:timeline"]},
        real_share=1.0, scene_share_body=0.38, cut_s=3.6,
        vox={"stage": "a glass office tower at night: annual reports, stock tickers, press badges",
             "paper": "cold clinical white print with glossy brochure stock"},
        thumbnail="The real product, logo wall or founder photographed on dark glass with one cold rim light; two "
                  "to four words in a heavy grotesk, the key number in the brand colour.",
        reference="ColdFusion tech noir with Neo's glass", era=(1990, 2035)),
    "cold_war_paper": _w(
        "cold-war paper: cream dossiers and carbon copies, typewriter and redaction, a projected film gate on "
        "archive footage, cold steel or silver stock, black and red inks",
        ["espionage", "history_modern", "geopolitics", "regime", "politics"],
        ground="paper_desk",
        palette={"bg": "#141312", "ink": "#EEE7D7", "paper": "#E9E1CC", "accent": "#C8352C", "accent2": "#D9D2C0",
                 "sat": [0.5, 0.8], "alts": ["#D9B44A", "#6F9FC9"]},
        pairing=["case_file", "newsmagazine", "stencil_ops"], motion=["locked", "smooth_drift"],
        texture=["paper", "halftone"], glow={"family": ["none"], "strength": 0.0, "cap": 0.0},
        frame=["film_gate", "scope_239", "full"], grade=["cold_steel", "mono_silver", "bleach_bypass"],
        push=["slow_in", "none"], finish=["vignette_soft", "gate_weave_light"],
        captions={"mode": ["line"], "pos": ["bottom", "lower_third"], "size": 48},
        text={"hero": ["redaction", "typewriter", "tracking_title"], "label": ["dateline", "typewriter"],
              "placement": ["dateline_credit", "top_centre"], "case": "upper"},
        maps={"look": ["ops_map", "paper", "chart"], "sat_grade": ["mono", "cold_teal"]},
        objects={"spot_ground": ["paper", "duotone"], "entrance": ["drop", "rise"],
                 "label": ["stencil_tag", "exhibit_card"], "textcut": ["stamp_word", "default"]},
        headlines={"skin": ["microfilm", "newsprint_dark", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("dip_black", "chapter", 8), _t("flash_white", "time_jump", 2, 120)],
        transitions_alt=[_t("dip_black", "time_jump", 4, 90)],
        treatments=[_r("film_gate_weave", "archive", 6, 45), _r("duotone_era", "low_res", 8)],
        treatments_alt=[_r("halftone", "person_named", 3, 90)],
        status="approved",
        opening=["press_stack", "black_one_line", "face_match_cut"],
        music={"vibe": ["cold_war_espionage", "tense_investigation"], "sfx": ["analog_paper", "military"]},
        threed=["noir", "documentary"],
        signature={"hero": ["director:press", "text:redaction", "director:graphic:timeline"],
                   "support": ["fx:freeze_punch", "director:strip", "fx:halftone", "director:textcut"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.36, cut_s=4.2,
        vox={"stage": "a cold-war intelligence desk: dossiers, a Minox camera, a city map with pins",
             "paper": "cream carbon copies, stamped TOP SECRET folders, black typewriter ink"},
        thumbnail="A real archive photograph of the person or the place, cold grade, on a cream dossier page; two "
                  "to four words typed, one word under a redaction bar.",
        reference="Johnny Harris desk on cold-war paper", era=(1945, 1995)),
    "newsroom_1980s": _w(
        "1980s newsroom: newsprint halftone, wire copy, a 4:3 broadcast picture on its own blurred image, warm "
        "Kodachrome stock, period chyrons and split-flap dates",
        ["history_modern", "politics", "culture", "true_crime", "business", "sports"],
        ground="newsprint",
        palette={"bg": "#151515", "ink": "#F1EDE4", "paper": "#DEDBD2", "accent": "#E2B13C", "accent2": "#D8432F",
                 "sat": [0.5, 0.85], "alts": ["#D8432F", "#4FA3D9"]},
        pairing=["newsprint_slab", "newsmagazine", "garamond_editorial"], motion=["smooth_drift", "locked"],
        texture=["halftone", "grain"], glow={"family": ["halation", "none"], "strength": 0.2, "cap": 0.3},
        frame=["pillar_43_on_blurred_self", "film_gate", "full", "inset_keyline"],
        grade=["kodachrome_warm", "natural", "golden_hour"],
        push=["alternate", "slow_in"], finish=["vignette_soft"],
        captions={"mode": ["line", "typewriter"], "pos": ["bottom"], "size": 50},
        text={"hero": ["split_flap", "highlighter", "tracking_title"], "label": ["chyron", "condensed_label"],
              "placement": ["lower_left", "dateline_credit"], "case": "upper"},
        maps={"look": ["newsprint_halftone", "paper", "twotone"], "sat_grade": ["sepia", "natural"]},
        objects={"spot_ground": ["halftone", "colour_pop"], "entrance": ["left", "rise"],
                 "label": ["exhibit_card", "none"], "textcut": ["default"]},
        headlines={"skin": ["newsprint_dark", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("flash_white", "hook_end", 1), _t("dip_black", "chapter", 8)],
        transitions_alt=[_t("flash_white", "time_jump", 3, 90)],
        treatments=[_r("halftone", "archive", 5, 60), _r("freeze_punch", "reveal", 2, 120)],
        treatments_alt=[_r("film_gate_weave", "low_res", 6)],
        status="approved",
        opening=["press_stack", "soundup_cold_open"],
        music={"vibe": ["tense_investigation", "nostalgic_retro", "serious_documentary"],
               "sfx": ["analog_paper", "cinematic_subtle"]},
        threed=["documentary"],
        signature={"hero": ["director:press", "director:headline", "text:split_flap"],
                   "support": ["director:graphic:timeline", "fx:halftone", "director:textcut",
                               "director:graphic:table"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.38, cut_s=4.0,
        vox={"stage": "a 1980s newsroom desk: wire copy, a typewriter, front pages, a TV monitor",
             "paper": "yellowed newsprint with halftone photos"},
        thumbnail="A real front page or broadcast frame of the period, warm Kodachrome colour; two to four words "
                  "in a slab serif, the date on a split-flap strip.",
        reference="MagnatesMedia newspaper device in an 80s newsroom", era=(1970, 2002)),
    "dark_globe": _w(
        "dark globe: a navy void with glowing borders and halo-lit places, satellite dives onto the exact place, "
        "widescreen 2.39 footage in cold steel, tiny tracked type centred in negative space",
        ["geopolitics", "war", "space", "regime", "mystery", "science"],
        ground="navy_falloff",
        palette={"bg": "#070B14", "ink": "#E8EEF6", "accent": "#4FC3F7", "accent2": "#F2C14E", "sat": [0.5, 0.85], "alts": ["#F2C14E", "#FF6B5B"]},
        pairing=["frontline", "grotesk_tech", "quiet_science"], motion=["slow_orbit", "smooth_drift"],
        texture=["grain", "none"], glow={"family": ["halo", "rim"], "strength": 0.55, "cap": 0.7},
        frame=["scope_239", "full", "scope_200"], grade=["cold_steel", "teal_steel"], push=["slow_in", "drift_lateral"],
        finish=["vignette_heavy"],
        captions={"mode": ["line"], "pos": ["bottom"], "size": 46},
        text={"hero": ["tracking_title", "giant_number"], "label": ["bracket_callout", "condensed_label"],
              "placement": ["centre_small", "top_centre"], "case": "upper"},
        maps={"look": ["dark_globe", "midnight", "terrain"], "sat_grade": ["cold_teal", "natural"]},
        objects={"spot_ground": ["blur_deep", "fade"], "entrance": ["float", "rise"],
                 "label": ["leader_callout", "none"], "textcut": ["default"]},
        headlines={"skin": ["default", "clean_web"], "press": False},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("dip_black", "chapter", 8)],
        transitions_alt=[_t("dip_black", "hook_end", 1)],
        treatments=[_r("punch_detail", "place_named", 2, 120)],
        treatments_alt=[_r("punch_detail", "aerial", 3, 90)],
        status="approved",
        opening=["satellite_dive", "black_one_line"],
        music={"vibe": ["mystery_drone", "regime_oppressive", "serious_documentary"], "sfx": ["cinematic_subtle"]},
        threed=["documentary"],
        signature={"hero": ["director:map:zoom", "director:map:night", "director:map:range"],
                   "support": ["director:map:then_now", "text:tracking_title", "director:graphic:number"]},
        real_share=1.0, scene_share_body=0.40, cut_s=4.6,
        vox={"stage": "a dark map table lit from below: satellite prints, borders in thin light",
             "paper": "matte black print with cold cyan ink"},
        thumbnail="The real place seen from space at night or a real satellite still, navy and black, one glowing "
                  "border; two or three words of tiny tracked capitals.",
        reference="LEMMiNO dark cinematic minimalism"),
    "ops_room": _w(
        "operations room: grid maps with unit marks, stencil type, radio-era greens on charcoal, footage on a "
        "monitored feed with a keyline, handheld breathing, bleach-bypass grit",
        ["war", "espionage", "geopolitics", "regime", "disaster"],
        ground="charcoal_light",
        palette={"bg": "#0E120F", "ink": "#E6EBE2", "accent": "#A6D86E", "accent2": "#E0B44C", "sat": [0.35, 0.7], "alts": ["#E0B44C", "#E86A4A"]},
        pairing=["stencil_ops", "frontline"], motion=["locked", "smooth_drift"], texture=["grain"],
        glow={"family": ["rim", "none"], "strength": 0.4, "cap": 0.5},
        frame=["inset_keyline", "scope_239", "full"], grade=["bleach_bypass", "cold_steel"],
        push=["handheld_micro", "slow_in"], finish=["vignette_soft"],
        captions={"mode": ["line"], "pos": ["lower_third", "bottom"], "size": 46},
        text={"hero": ["bracket_callout", "giant_number", "typewriter"], "label": ["dateline", "condensed_label"],
              "placement": ["dateline_credit", "right_panel"], "case": "upper"},
        maps={"look": ["ops_map", "terrain", "chart"], "sat_grade": ["mono", "natural"]},
        objects={"spot_ground": ["duotone", "fade"], "entrance": ["drop", "rise"],
                 "label": ["stencil_tag", "exhibit_card"], "textcut": ["stamp_word", "default"]},
        headlines={"skin": ["microfilm", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("flash_white", "time_jump", 3, 90)],
        transitions_alt=[_t("dip_black", "chapter", 8)],
        treatments=[_r("freeze_punch", "place_named", 3, 60), _r("duotone_era", "low_res", 6)],
        treatments_alt=[_r("punch_detail", "aerial", 2, 120)],
        status="approved",
        opening=["satellite_dive", "soundup_cold_open"],
        music={"vibe": ["tense_investigation", "regime_oppressive", "disaster_dread"], "sfx": ["military"]},
        threed=["documentary", "diorama"],
        signature={"hero": ["director:map:range", "director:map:zoom", "director:graphic:timeline"],
                   "support": ["fx:freeze_punch", "director:graphic:number", "text:bracket_callout"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.38, cut_s=3.8,
        vox={"stage": "a war-room plotting table: grid maps, unit markers, teletype strips",
             "paper": "olive-grey military forms and teletype paper"},
        thumbnail="A real map table or command photo, charcoal and olive, grid lines; two to four words in a "
                  "stencil-like condensed sans, one word in signal green.",
        reference="RealLifeLore ops maps in a war room", era=(1914, 2035)),
    "blueprint_lab": _w(
        "blueprint lab: cyan linework and engineering drawings, real objects turning slowly, clean bright 709 "
        "stock, bracket callouts and precise condensed labels on a right-hand column",
        ["tech", "science", "space", "business", "crime_org"],
        ground="blueprint",
        palette={"bg": "#0A1A2E", "ink": "#E9F2FB", "accent": "#5FD4FF", "accent2": "#FFFFFF", "sat": [0.5, 0.9], "alts": ["#FFB547", "#7CF2C8"]},
        pairing=["grotesk_tech", "quiet_science", "geometric_stack"], motion=["slow_orbit", "parallax_push"],
        texture=["none", "grain"], glow={"family": ["rim", "soft"], "strength": 0.45, "cap": 0.6},
        frame=["full", "scope_200", "inset_keyline"], grade=["clean709", "teal_steel"], push=["slow_in", "slow_out"],
        finish=["clean"],
        captions={"mode": ["line", "off"], "pos": ["lower_third", "bottom"], "size": 48},
        text={"hero": ["bracket_callout", "giant_number", "focus_pull"], "label": ["condensed_label", "dateline"],
              "placement": ["right_panel", "lower_left"], "case": "upper"},
        maps={"look": ["blueprint", "clean"], "sat_grade": ["natural", "mono"]},
        objects={"spot_ground": ["blur_deep", "fade"], "entrance": ["turntable", "float"],
                 "label": ["leader_callout", "exhibit_card"], "textcut": ["default"]},
        headlines={"skin": ["clean_web", "default"], "press": False},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("flash_white", "reveal", 3, 90), _t("dip_black", "chapter", 8)],
        transitions_alt=[_t("flash_white", "hook_end", 1)],
        treatments=[_r("punch_detail", "reveal", 3, 60)],
        treatments_alt=[_r("freeze_punch", "number", 2, 120)],
        status="approved",
        opening=["object_reveal", "black_one_line"],
        music={"vibe": ["uplifting_science", "tech_pulse"], "sfx": ["tech_digital", "cinematic_subtle"]},
        threed=["documentary", "hologram"],
        signature={"hero": ["director:object", "director:graphic:chart", "text:bracket_callout"],
                   "support": ["director:graphic:number", "fx:punch_detail", "director:map:zoom"]},
        real_share=1.0, scene_share_body=0.40, cut_s=4.2,
        vox={"stage": "an engineer's light desk: blueprints, schematics, parts laid out",
             "paper": "blueprint cyan with white linework"},
        thumbnail="The real object or machine cut out over blueprint linework, crisp white rim light; two to four "
                  "words in a clean grotesk, one in cyan.",
        reference="Wendover / Veritasium explanatory linework"),
    "museum_exhibit": _w(
        "museum exhibit: real objects rising on a plinth under a spot, quiet serif cards, footage inset like a "
        "gallery screen, golden-hour warmth, a soft halo behind the subject",
        ["history_old", "history_modern", "biography", "culture", "science", "war"],
        ground="charcoal_light",
        palette={"bg": "#121110", "ink": "#F2ECE2", "accent": "#D9A441", "accent2": "#8FA7B3", "sat": [0.4, 0.75], "alts": ["#B5523B", "#7FA7C9"]},
        pairing=["garamond_editorial", "inscription", "playfair_magazine"], motion=["smooth_drift", "locked"],
        texture=["grain"], glow={"family": ["halo", "none"], "strength": 0.45, "cap": 0.6},
        frame=["inset_keyline", "full", "scope_200"], grade=["golden_hour", "kodachrome_warm", "natural"],
        push=["slow_in"],
        finish=["vignette_soft"],
        captions={"mode": ["line"], "pos": ["lower_third", "bottom"], "size": 46},
        text={"hero": ["editorial_line", "tracking_title", "focus_pull"], "label": ["editorial_line",
                                                                                   "condensed_label"],
              "placement": ["centre_small", "lower_left"], "case": "title"},
        maps={"look": ["engraved_atlas", "paper", "terrain"], "sat_grade": ["sepia", "natural"]},
        objects={"spot_ground": ["fade", "blur_deep"], "entrance": ["plinth_rise", "turntable", "rise"],
                 "label": ["exhibit_card", "leader_callout"], "textcut": ["serif_quiet", "default"]},
        headlines={"skin": ["desk_lamp", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("dip_black", "chapter", 8)],
        transitions_alt=[_t("dip_black", "time_jump", 3, 120)],
        treatments=[_r("punch_detail", "person_named", 2, 120), _r("duotone_era", "archive", 6)],
        treatments_alt=[_r("halftone", "low_res", 6)],
        status="approved",
        opening=["object_reveal", "face_match_cut"],
        music={"vibe": ["serious_documentary", "epic_history"], "sfx": ["cinematic_subtle", "analog_paper"]},
        threed=["documentary"],
        signature={"hero": ["director:object", "director:spotlight", "director:strip"],
                   "support": ["director:graphic:quote", "fx:punch_detail", "text:focus_pull"]},
        real_share=0.9, scene_share_body=0.36, cut_s=5.0,
        vox={"stage": "a museum vitrine at night: labelled objects, archive photographs, brass placards",
             "paper": "warm museum card stock with serif captions"},
        thumbnail="One real object or portrait under a single museum spot on charcoal, warm halo; two to four "
                  "words in a quiet serif.",
        reference="museum catalogue photography"),
    "broadcast_archive": _w(
        "broadcast archive: every real shot as a 4:3 picture on its own blurred image, the era's lower thirds, "
        "Kodachrome warmth, gate weave and soft halation, contact strips of the people",
        ["history_modern", "sports", "culture", "politics", "biography"],
        ground="footage_sharp",
        palette={"bg": "#101012", "ink": "#F4F0E6", "accent": "#F2A33A", "accent2": "#5AA9E6", "sat": [0.5, 0.85], "alts": ["#5AA9E6", "#E8574A"]},
        pairing=["sport_modern", "newsmagazine", "newsprint_slab"], motion=["locked", "smooth_drift"],
        texture=["grain"], glow={"family": ["halation", "none"], "strength": 0.3, "cap": 0.35},
        frame=["pillar_43_on_blurred_self", "film_gate", "scope_200"], grade=["kodachrome_warm", "natural",
                                                                              "golden_hour"],
        push=["none", "slow_in"], finish=["gate_weave_light", "vignette_soft"],
        captions={"mode": ["line", "typewriter"], "pos": ["bottom"], "size": 50},
        text={"hero": ["tracking_title", "split_flap", "giant_number"], "label": ["chyron", "condensed_label"],
              "placement": ["lower_left", "top_centre"], "case": "upper"},
        maps={"look": ["film", "twotone", "paper"], "sat_grade": ["natural", "sepia"]},
        objects={"spot_ground": ["colour_pop", "fade"], "entrance": ["left", "right"],
                 "label": ["exhibit_card", "none"], "textcut": ["default"]},
        headlines={"skin": ["newsprint_dark", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("dip_black", "hook_end", 1), _t("flash_white", "time_jump", 3, 90)],
        transitions_alt=[_t("dip_black", "chapter", 8)],
        treatments=[_r("film_gate_weave", "archive", 6), _r("freeze_punch", "person_named", 3, 60)],
        treatments_alt=[_r("halftone", "low_res", 6)],
        status="approved",
        opening=["soundup_cold_open", "face_match_cut"],
        music={"vibe": ["nostalgic_retro", "sports_drive", "serious_documentary"], "sfx": ["analog_paper"]},
        threed=["documentary"],
        signature={"hero": ["director:strip", "director:press", "director:textcut"],
                   "support": ["fx:freeze_punch", "director:graphic:table", "text:chyron"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.34, cut_s=4.0,
        vox={"stage": "a tape library: broadcast monitors, VHS spines, contact sheets",
             "paper": "glossy period photo paper and TV-guide newsprint"},
        thumbnail="A real broadcast frame of the period in 4:3 on its blurred self, warm grain; two to four words "
                  "in a broadcast condensed sans.",
        reference="COURTSIDE-era broadcast, without the VHS damage", era=(1950, 2006)),
    "neon_city": _w(
        "neon city: night streets on pure black, one restrained neon glow in the subject's colour, tungsten-night "
        "stock in scope bars, a glitch only on the big reveals, tracked titles in a technical grotesk",
        ["crime_org", "internet", "tech", "gaming", "culture"], stylised=True,
        ground="void_black",
        palette={"bg": "#06060A", "ink": "#F3F0FF", "accent": "#FF3EA5", "accent2": "#3DDCFF", "sat": [0.6, 0.9],
                 "alts": ["#3DDCFF", "#B7FF3C"]},
        pairing=["grotesk_tech", "terminal", "sport_modern"], motion=["parallax_push", "snap_punch"],
        texture=["grain"], glow={"family": ["neon", "bloom"], "strength": 0.55, "cap": 0.7},
        frame=["scope_239", "inset_keyline"], grade=["tungsten_night", "teal_steel"],
        push=["drift_lateral", "slow_in"], finish=["vignette_heavy", "halation_soft"],
        captions={"mode": ["line"], "pos": ["bottom"], "size": 48},
        text={"hero": ["tracking_title", "neon_line", "giant_number"], "label": ["bracket_callout", "chyron"],
              "placement": ["lower_left", "vertical_side"], "case": "upper"},
        maps={"look": ["neon_tactical", "midnight"], "sat_grade": ["night_vision", "cold_teal"]},
        objects={"spot_ground": ["blur_deep", "colour_pop"], "entrance": ["rise", "left"],
                 "label": ["leader_callout"], "textcut": ["glow_line", "default"]},
        headlines={"skin": ["default", "clean_web"], "press": False},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("glitch_slice", "reveal", 2, 120), _t("dip_black", "chapter", 8)],
        transitions_alt=[_t("whip_blur", "time_jump", 2, 120)],
        treatments=[_r("halation_hot", "reveal", 2, 120), _r("punch_detail", "number", 2, 90)],
        treatments_alt=[_r("freeze_punch", "person_named", 2, 120)],
        opening=["black_one_line", "soundup_cold_open"],
        music={"vibe": ["tech_pulse", "true_crime_dark"], "sfx": ["tech_digital"]},
        threed=["san_andreas", "cel"],
        signature={"hero": ["director:graphic:number", "text:tracking_title", "director:object"],
                   "support": ["director:headline", "fx:halation_hot", "text:neon_line"]},
        real_share=1.0, scene_share_body=0.38, cut_s=3.4,
        vox={"stage": "a rain-wet night street: neon signs, phone screens, police tape",
             "paper": "black gloss with neon-printed labels"},
        thumbnail="A real night street or screen in deep black with one neon-coloured light, wet reflections; two "
                  "or three words as a glowing tube.",
        reference="synthwave night city", era=(1980, 2035)),
    "sun_bleached_atlas": _w(
        "sun-bleached atlas: faded engraved maps on warm paper, travel stamps, golden-hour stock in a film gate, "
        "slow lateral drift, place names set like an atlas caption",
        ["history_old", "nature", "culture", "biography", "geopolitics"],
        ground="paper_desk",
        palette={"bg": "#1A1611", "ink": "#F3EBDC", "paper": "#E8DCC3", "accent": "#E08A34", "accent2": "#5E8C8A",
                 "sat": [0.45, 0.75], "alts": ["#C9503A", "#5E8C8A"]},
        pairing=["garamond_editorial", "inscription"], motion=["smooth_drift", "parallax_push"],
        texture=["paper"], glow={"family": ["halation", "none"], "strength": 0.25, "cap": 0.3},
        frame=["film_gate", "full", "scope_200"], grade=["golden_hour", "kodachrome_warm", "archive_sepia"],
        push=["drift_lateral", "slow_in"], finish=["vignette_soft", "gate_weave_light"],
        captions={"mode": ["line"], "pos": ["bottom", "lower_third"], "size": 48},
        text={"hero": ["tracking_title", "editorial_line"], "label": ["dateline", "editorial_line"],
              "placement": ["dateline_credit", "centre_small"], "case": "title"},
        maps={"look": ["engraved_atlas", "paper", "terrain"], "sat_grade": ["sepia", "warm_gold", "natural"]},
        objects={"spot_ground": ["paper", "fade"], "entrance": ["drop", "float"],
                 "label": ["exhibit_card", "none"], "textcut": ["serif_quiet", "default"]},
        headlines={"skin": ["desk_lamp", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("dip_black", "time_jump", 4, 90)],
        transitions_alt=[_t("dip_black", "chapter", 8)],
        treatments=[_r("duotone_era", "archive", 6), _r("punch_detail", "place_named", 2, 120)],
        treatments_alt=[_r("film_gate_weave", "low_res", 6)],
        status="approved",
        opening=["satellite_dive", "object_reveal"],
        music={"vibe": ["epic_history", "nostalgic_retro", "serious_documentary"], "sfx": ["analog_paper"]},
        threed=["documentary", "diorama"],
        signature={"hero": ["director:map", "director:map:flyover", "director:graphic:place"],
                   "support": ["director:graphic:dateline", "text:tracking_title", "director:object"]},
        real_share=0.8, ai_look="oil_painting", scene_share_body=0.40, cut_s=4.8,
        vox={"stage": "an explorer's map table: engraved maps, compass, travel stamps, letters",
             "paper": "sun-faded cream paper with sepia ink"},
        thumbnail="A real place or old map in golden light on faded paper; two to four words in a classical "
                  "serif, one in burnt orange.",
        reference="Bright Sun Films meets an old atlas", era=(1400, 1965)),
    "courtroom_sketch": _w(
        "courtroom: the real court sketches, filings and exhibits laid on a light table, 2:1 footage in a neutral "
        "clean stock, quiet serif and condensed type, a highlighter on the key line of the record",
        ["true_crime", "finance_scandal", "politics", "crime_org", "business"],
        ground="light_table",
        palette={"bg": "#15171A", "ink": "#F2F0EA", "paper": "#F4F1E8", "accent": "#E6B85C", "accent2": "#5F86C8",
                 "sat": [0.35, 0.7], "alts": ["#5F86C8", "#C65B4A"]},
        pairing=["newsprint_slab", "playfair_magazine", "newsmagazine"], motion=["locked", "smooth_drift"],
        texture=["paper", "grain"], glow={"family": ["none"], "strength": 0.0, "cap": 0.0},
        frame=["scope_200", "inset_keyline", "full"], grade=["clean709", "cold_steel", "natural"],
        push=["none", "slow_in"],
        finish=["vignette_soft"],
        captions={"mode": ["line"], "pos": ["bottom", "lower_third"], "size": 48},
        text={"hero": ["highlighter", "marker_underline", "editorial_line"],
              "label": ["condensed_label", "editorial_line"], "placement": ["right_panel", "lower_left"],
              "case": "title"},
        maps={"look": ["clean", "paper"], "sat_grade": ["natural"]},
        objects={"spot_ground": ["paper", "fade"], "entrance": ["rise", "drop"],
                 "label": ["exhibit_card", "leader_callout"], "textcut": ["serif_quiet", "default"]},
        headlines={"skin": ["red_pen", "clean_web", "default"], "press": "era"},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[],
        transitions_alt=[_t("dip_black", "chapter", 8)],
        treatments=[_r("freeze_punch", "person_named", 3, 60)],
        treatments_alt=[_r("halftone", "person_named", 3, 90)],
        status="approved",
        opening=["press_stack", "face_match_cut"],
        music={"vibe": ["tense_investigation", "true_crime_dark"], "sfx": ["analog_paper"]},
        threed=["noir", "documentary"],
        signature={"hero": ["director:headline", "director:graphic:pull", "director:graphic:quote"],
                   "support": ["text:highlighter", "fx:freeze_punch", "director:graphic:timeline"]},
        real_share=1.0, scene_share_body=0.38, cut_s=4.4,
        vox={"stage": "a courtroom exhibit table: filings, evidence bags, real court sketches",
             "paper": "bright legal-pad and court-filing white"},
        thumbnail="The real court sketch or courthouse photograph, neutral light; two to four words in a quiet "
                  "serif with one highlighted in yellow marker.",
        reference="trial coverage desk", era=(1950, 2035)),
    "frontline_dispatch": _w(
        "frontline dispatch: grit and weight, bleach-bypass stock, handheld breathing on full-frame real footage, "
        "field-note type, terrain maps, nothing decorative near the human cost",
        ["war", "disaster", "geopolitics", "regime", "politics"],
        ground="concrete",
        palette={"bg": "#121212", "ink": "#EDEAE4", "accent": "#E8B04A", "accent2": "#C6463A", "sat": [0.4, 0.75], "alts": ["#C6463A", "#8FB3C9"]},
        pairing=["frontline", "newsmagazine"], motion=["locked"], texture=["grain"],
        glow={"family": ["none", "halation"], "strength": 0.2, "cap": 0.3},
        frame=["full", "scope_239", "scope_200"], grade=["bleach_bypass", "cold_steel"],
        push=["handheld_micro", "slow_in"],
        finish=["vignette_soft"],
        captions={"mode": ["line"], "pos": ["bottom"], "size": 50},
        text={"hero": ["tracking_title", "giant_number", "dateline"], "label": ["dateline", "condensed_label"],
              "placement": ["lower_left", "dateline_credit"], "case": "upper"},
        maps={"look": ["terrain", "heat", "ops_map"], "sat_grade": ["natural", "mono"]},
        objects={"spot_ground": ["duotone", "fade"], "entrance": ["drop", "rise"],
                 "label": ["stencil_tag", "none"], "textcut": ["default"]},
        headlines={"skin": ["newsprint_dark", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("dip_black", "chapter", 8)],
        transitions_alt=[_t("flash_white", "time_jump", 2, 120)],
        treatments=[_r("freeze_punch", "reveal", 2, 120), _r("halftone", "low_res", 6)],
        treatments_alt=[_r("duotone_era", "archive", 6)],
        status="approved",
        opening=["soundup_cold_open", "satellite_dive"],
        music={"vibe": ["disaster_dread", "serious_documentary", "regime_oppressive"],
               "sfx": ["military", "cinematic_subtle"]},
        threed=["documentary"],
        signature={"hero": ["director:headline", "director:map:then_now", "director:spotlight"],
                   "support": ["director:graphic:number", "fx:freeze_punch", "director:graphic:dateline"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.34, cut_s=3.6,
        vox={"stage": "a field reporter's table: notebooks, press passes, a radio, a torn map",
             "paper": "grey field-notebook paper and wire photos"},
        thumbnail="A real frontline or aftermath photograph, desaturated grit; two to four words in a condensed "
                  "sans, nothing sensational.",
        reference="war reporting", era=(1900, 2035)),
    "arcade_hud": _w(
        "arcade HUD: a game screen's language on black — the real gameplay framed by a keyline, bracket "
        "readouts, terminal type for the numbers, one neon edge (gaming and internet stories only, never a tragedy)",
        ["gaming", "internet", "tech"], stylised=True,
        ground="void_black",
        palette={"bg": "#05060A", "ink": "#F0F6FF", "accent": "#7CFF4F", "accent2": "#FFD23F", "sat": [0.6, 0.9],
                 "alts": ["#FFD23F", "#FF4FD8"]},
        pairing=["sport_modern", "terminal"], motion=["parallax_push", "snap_punch"], texture=["grain"],
        glow={"family": ["neon", "bloom"], "strength": 0.5, "cap": 0.7},
        frame=["inset_keyline", "scope_200"], grade=["clean709", "tungsten_night"], push=["alternate", "slow_in"],
        finish=["vignette_soft"],
        captions={"mode": ["line"], "pos": ["bottom"], "size": 48},
        text={"hero": ["giant_number", "terminal", "neon_line"], "label": ["bracket_callout", "chyron"],
              "placement": ["lower_left", "hud_corners"], "case": "upper"},
        maps={"look": ["neon_tactical", "twotone"], "sat_grade": ["natural"]},
        objects={"spot_ground": ["colour_pop", "blur_deep"], "entrance": ["rise", "pop"],
                 "label": ["leader_callout"], "textcut": ["glow_line", "default"]},
        headlines={"skin": ["clean_web", "default"], "press": False},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("glitch_slice", "reveal", 2, 120), _t("dip_black", "chapter", 8)],
        transitions_alt=[_t("zoom_through", "chapter", 6)],
        treatments=[_r("punch_detail", "number", 3, 60)],
        treatments_alt=[_r("freeze_punch", "number", 2, 120)],
        opening=["black_one_line", "object_reveal"],
        music={"vibe": ["gaming_synth", "tech_pulse"], "sfx": ["retro_game", "tech_digital"]},
        threed=["san_andreas", "cel"],
        signature={"hero": ["director:graphic:number", "text:giant_number", "director:object"],
                   "support": ["director:headline", "director:graphic:table", "text:terminal"]},
        real_share=1.0, scene_share_body=0.38, cut_s=3.2,
        vox={"stage": "a gamer's desk: monitors, controllers, patch notes, forum printouts",
             "paper": "black with green terminal print"},
        thumbnail="Real gameplay or the real screen in black with one neon edge; two or three words as a HUD "
                  "readout.",
        reference="Internet Historian's game-engine homage", era=(1975, 2035)),
    "trading_floor": _w(
        "trading floor: Bloomberg amber on black, figures that count and crash, terminal brackets, a monitored "
        "feed keyline on tungsten-night stock, a slow pull-out as the money leaves",
        ["finance_scandal", "business", "crime_org", "politics"],
        ground="void_black",
        palette={"bg": "#0A0A0B", "ink": "#F2EFE8", "accent": "#FFB000", "accent2": "#E5484D", "sat": [0.6, 0.95], "alts": ["#E5484D", "#3DDC97"]},
        pairing=["magnate", "grotesk_tech", "playfair_magazine"], motion=["parallax_push", "locked"],
        texture=["none", "grain"], glow={"family": ["soft", "halo"], "strength": 0.5, "cap": 0.7},
        frame=["inset_keyline", "scope_200", "full"], grade=["tungsten_night", "cold_steel", "teal_steel"],
        push=["slow_out", "drift_lateral"], finish=["vignette_heavy"],
        captions={"mode": ["line"], "pos": ["lower_third", "bottom"], "size": 48},
        text={"hero": ["giant_number", "split_flap", "kinetic_stack"], "label": ["chyron", "bracket_callout"],
              "placement": ["centre_small", "right_panel"], "case": "upper"},
        maps={"look": ["heat", "twotone", "clean"], "sat_grade": ["warm_gold", "natural"]},
        objects={"spot_ground": ["colour_pop", "blur_deep"], "entrance": ["drop", "turntable"],
                 "label": ["leader_callout", "none"], "textcut": ["default"]},
        headlines={"skin": ["clean_web", "default"], "press": False},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("dip_black", "chapter", 8), _t("flash_white", "hook_end", 1)],
        transitions_alt=[_t("flash_white", "reveal", 2, 120)],
        treatments=[_r("freeze_punch", "number", 3, 60), _r("punch_detail", "reveal", 2, 120)],
        treatments_alt=[_r("speed_ramp", "reveal", 2, 120), _r("punch_detail", "number", 3, 60)],
        status="approved",
        opening=["press_stack", "face_match_cut"],
        music={"vibe": ["business_rise_fall", "tense_investigation"], "sfx": ["tech_digital", "cinematic_subtle"]},
        threed=["documentary"],
        signature={"hero": ["director:graphic:chart", "director:graphic:number", "text:giant_number"],
                   "support": ["director:headline", "fx:freeze_punch", "director:graphic:timeline"]},
        real_share=1.0, scene_share_body=0.40, cut_s=3.4,
        vox={"stage": "a trading desk at night: terminals, tickers, margin calls, court filings",
             "paper": "black terminal print with amber figures"},
        thumbnail="The real founder or trading screen on black with amber terminal light; two to four words in a "
                  "heavy condensed face, the loss in red.",
        reference="MagnatesMedia money thriller on a Bloomberg terminal", era=(1980, 2035)),
    "editorial_white": _w(
        "editorial white: bright magazine pages, Playfair heads, real portraits on white, a marker stroke only "
        "under a real printed line, clean true-colour 709 stock, faces first",
        ["business", "biography", "culture", "politics", "tech", "science", "internet"],
        ground="light_table",
        palette={"bg": "#141414", "ink": "#FAFAF7", "paper": "#F5F4EF", "accent": "#E0552F", "accent2": "#4C82E8",
                 "sat": [0.5, 0.8], "alts": ["#4C82E8", "#C99A2E"]},
        pairing=["playfair_magazine", "garamond_editorial", "geometric_stack"], motion=["parallax_push",
                                                                                      "smooth_drift"],
        texture=["none"], glow={"family": ["none"], "strength": 0.0, "cap": 0.0},
        frame=["full", "scope_200"], grade=["clean709", "kodachrome_warm"], push=["slow_in", "alternate"],
        finish=["clean"],
        captions={"mode": ["line"], "pos": ["bottom", "lower_third"], "size": 46},
        text={"hero": ["tracking_title", "marker_underline", "highlighter"],
              "label": ["condensed_label", "editorial_line"], "placement": ["lower_left", "right_panel"],
              "case": "sentence"},
        maps={"look": ["bold_geo", "clean", "twotone"], "sat_grade": ["natural", "warm_gold"]},
        objects={"spot_ground": ["blur_deep", "colour_pop"], "entrance": ["rise", "right"],
                 "label": ["leader_callout", "none"], "textcut": ["serif_quiet", "default"]},
        headlines={"skin": ["clean_web", "red_pen", "default"], "press": False},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("flash_white", "reveal", 2, 120)],
        transitions_alt=[_t("dip_black", "chapter", 8)],
        treatments=[_r("punch_detail", "person_named", 3, 60)],
        treatments_alt=[_r("freeze_punch", "reveal", 2, 120)],
        opening=["face_match_cut", "vox_collage"],
        music={"vibe": ["business_rise_fall", "serious_documentary", "uplifting_science"],
               "sfx": ["cinematic_subtle"]},
        threed=["documentary"],
        signature={"hero": ["director:vox", "director:headline", "text:marker_underline"],
                   "support": ["director:spotlight", "director:graphic:social", "director:graphic:quote"]},
        real_share=1.0, scene_share_body=0.40, cut_s=4.0,
        vox={"stage": "a magazine layout table: printed spreads, portraits, a red marker",
             "paper": "bright coated magazine stock"},
        thumbnail="A real portrait, bright and clean on white, natural colour; two to four words in Playfair, one "
                  "underlined with a hand-drawn marker stroke.",
        reference="Vox / NYT editorial", era=(1950, 2035)),
    "signal_intercept": _w(
        "signal intercept: SIGINT on dark glass — a monitored feed with a keyline, cyan-on-graphite readouts in "
        "the corners, cold steel stock, redaction bars, photographs matched face to face",
        ["espionage", "geopolitics", "regime", "internet", "politics", "tech"],
        ground="glass_dark",
        palette={"bg": "#0A0F12", "ink": "#E6F1F2", "accent": "#35E0C2", "accent2": "#F25F4C", "sat": [0.45, 0.85], "alts": ["#F25F4C", "#F2C14E"]},
        pairing=["case_file", "stencil_ops", "grotesk_tech"], motion=["locked", "slow_orbit"], texture=["grain"],
        glow={"family": ["rim", "soft"], "strength": 0.45, "cap": 0.6},
        frame=["inset_keyline", "scope_239", "scope_200"], grade=["cold_steel", "teal_steel"],
        push=["none", "handheld_micro"],
        finish=["vignette_heavy"],
        captions={"mode": ["line"], "pos": ["lower_third", "bottom"], "size": 46},
        text={"hero": ["redaction", "typewriter", "bracket_callout"], "label": ["bracket_callout", "dateline"],
              "placement": ["right_panel", "dateline_credit", "top_centre"], "case": "upper"},
        maps={"look": ["dark_globe", "midnight", "chart"], "sat_grade": ["cold_teal", "mono"]},
        objects={"spot_ground": ["duotone", "blur_deep"], "entrance": ["float", "drop"],
                 "label": ["leader_callout", "stencil_tag"], "textcut": ["stamp_word", "default"]},
        headlines={"skin": ["microfilm", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("dip_black", "hook_end", 1), _t("flash_white", "reveal", 2, 120)],
        transitions_alt=[_t("dip_black", "time_jump", 3, 120)],
        treatments=[_r("freeze_punch", "reveal", 2, 120), _r("duotone_era", "low_res", 6)],
        treatments_alt=[_r("freeze_punch", "person_named", 3, 60)],
        status="approved",
        opening=["face_match_cut", "black_one_line"],
        music={"vibe": ["cold_war_espionage", "tense_investigation"], "sfx": ["military", "tech_digital"]},
        threed=["noir", "documentary"],
        signature={"hero": ["director:matchcut", "text:redaction", "director:map:zoom"],
                   "support": ["fx:freeze_punch", "director:headline", "director:graphic:timeline"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.36, cut_s=3.8,
        vox={"stage": "an intelligence analyst's desk: intercept printouts, surveillance photos, a monitor",
             "paper": "grey intercept printout with cyan highlights"},
        thumbnail="A real surveillance-style photograph of the person, cold cyan-grey, a monitor keyline; two to "
                  "four words, one under a redaction bar.",
        reference="intelligence briefing room", era=(1960, 2035)),
    "hour_by_hour": _w(
        "hour by hour: the clock is the spine — clock-time datelines and a countdown, satellite before and after, "
        "ash grey with one warning amber, 2.39 bars, long holds on the human beats",
        ["disaster", "war", "history_modern", "science", "nature", "space"],
        ground="concrete",
        palette={"bg": "#101112", "ink": "#ECEAE6", "accent": "#F2A541", "accent2": "#9AA5AE", "sat": [0.45, 0.8], "alts": ["#E5544B", "#7FB6D9"]},
        pairing=["quiet_science", "frontline", "newsmagazine"], motion=["locked"], texture=["grain"],
        glow={"family": ["none", "halation"], "strength": 0.2, "cap": 0.3},
        frame=["scope_239", "scope_200", "full"], grade=["cold_steel", "bleach_bypass", "mono_silver"],
        push=["slow_in", "none"],
        finish=["vignette_heavy", "vignette_soft"],
        captions={"mode": ["line"], "pos": ["bottom"], "size": 48},
        text={"hero": ["giant_number", "dateline", "typewriter"], "label": ["dateline", "condensed_label"],
              "placement": ["dateline_credit", "centre_small"], "case": "upper"},
        maps={"look": ["dark_globe", "terrain", "midnight"], "sat_grade": ["natural", "mono"]},
        objects={"spot_ground": ["fade", "blur_deep"], "entrance": ["rise"], "label": ["none", "exhibit_card"],
                 "textcut": ["default"]},
        headlines={"skin": ["newsprint_dark", "default"], "press": "era"},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("dip_black", "time_jump", 6, 45)],
        transitions_alt=[_t("dip_black", "chapter", 8)],
        treatments=[_r("freeze_punch", "time_jump", 4, 90), _r("duotone_era", "low_res", 6)],
        treatments_alt=[_r("film_gate_weave", "archive", 6)],
        status="approved",
        opening=["black_one_line", "soundup_cold_open", "satellite_dive"],
        music={"vibe": ["disaster_dread", "serious_documentary"], "sfx": ["cinematic_subtle"]},
        threed=["documentary"],
        signature={"hero": ["director:graphic:dateline", "director:graphic:timeline", "director:map:then_now"],
                   "support": ["director:graphic:number", "director:press", "director:map:zoom"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.34, cut_s=4.4,
        vox={"stage": "an incident board: clocks, timelines, satellite prints, logbooks",
             "paper": "grey logbook paper with amber marker"},
        thumbnail="The real place at the moment it happened, ash grey, one amber clock time; two to four words "
                  "and the time, quiet.",
        reference="minute-by-minute disaster documentaries", era=(1900, 2035)),
    "deep_field": _w(
        "deep field: the real images of the science (telescopes, probes, instruments, labs) on a navy void, one "
        "faint halo behind a figure, slow orbit moves, 2:1 teal-steel stock, tiny tracked titles and big quiet "
        "numbers with their units",
        ["science", "space", "health", "nature", "tech"],
        ground="navy_falloff",
        palette={"bg": "#060914", "ink": "#EEF2FA", "accent": "#8FB8FF", "accent2": "#FFD27A", "sat": [0.4, 0.75],
                 "alts": ["#FFD27A", "#7CE8C8"]},
        pairing=["quiet_science", "grotesk_tech"], motion=["slow_orbit", "smooth_drift"], texture=["none", "grain"],
        glow={"family": ["halo", "soft"], "strength": 0.35, "cap": 0.5},
        frame=["scope_200", "full"], grade=["teal_steel", "clean709"], push=["slow_in", "slow_out"],
        finish=["vignette_soft"],
        captions={"mode": ["line"], "pos": ["bottom"], "size": 46},
        text={"hero": ["tracking_title", "giant_number", "focus_pull"], "label": ["editorial_line",
                                                                                 "condensed_label"],
              "placement": ["centre_small", "top_centre"], "case": "sentence"},
        maps={"look": ["dark_globe", "midnight", "terrain"], "sat_grade": ["natural"]},
        objects={"spot_ground": ["blur_deep", "fade"], "entrance": ["float", "turntable"],
                 "label": ["leader_callout", "none"], "textcut": ["serif_quiet", "default"]},
        headlines={"skin": ["clean_web", "default"], "press": False},
        chapters={"on": True, "year_cards": False, "title_card": True},
        transitions=[_t("dip_black", "chapter", 8)],
        transitions_alt=[_t("flash_white", "reveal", 2, 120)],
        treatments=[_r("punch_detail", "aerial", 3, 90)],
        treatments_alt=[_r("punch_detail", "reveal", 2, 120)],
        opening=["black_one_line", "object_reveal"],
        music={"vibe": ["uplifting_science", "mystery_drone"], "sfx": ["cinematic_subtle"]},
        threed=["documentary", "hologram"],
        signature={"hero": ["director:graphic:number", "director:object", "director:map:range"],
                   "support": ["text:tracking_title", "fx:punch_detail", "director:graphic:chart"]},
        real_share=1.0, scene_share_body=0.36, cut_s=4.8,
        vox={"stage": "a dark lab bench: specimen jars, instruments, printouts of data",
             "paper": "matte navy print with pale blue linework"},
        thumbnail="A real image from the science (telescope, microscope, lab) on deep navy with a soft halo; two "
                  "to four words in a quiet serif.",
        reference="NASA / ESA science briefings: the real imagery on deep navy"),
    "state_archive": _w(
        "state archive: raw concrete and state-TV 4:3 pictures, banner red on grey, cold steel or silver stock, "
        "heavy vignette, the country seen at night from space, stamped files",
        ["regime", "geopolitics", "politics", "history_modern", "war"],
        ground="concrete",
        palette={"bg": "#110F0F", "ink": "#EEE9E2", "accent": "#E0483B", "accent2": "#D9B44A", "sat": [0.5, 0.85], "alts": ["#D9B44A", "#9FB4C7"]},
        pairing=["frontline", "case_file", "stencil_ops"], motion=["locked"], texture=["grain", "halftone"],
        glow={"family": ["none"], "strength": 0.0, "cap": 0.0},
        frame=["pillar_43_on_blurred_self", "scope_239", "inset_keyline", "full"], grade=["cold_steel", "bleach_bypass",
                                                                         "mono_silver"],
        push=["slow_in", "none"], finish=["vignette_heavy"],
        captions={"mode": ["line"], "pos": ["bottom"], "size": 48},
        text={"hero": ["tracking_title", "redaction", "giant_number"], "label": ["dateline", "condensed_label"],
              "placement": ["top_centre", "dateline_credit"], "case": "upper"},
        maps={"look": ["twotone", "terrain", "ops_map"], "sat_grade": ["mono", "cold_teal"]},
        objects={"spot_ground": ["duotone", "fade"], "entrance": ["rise", "drop"],
                 "label": ["stencil_tag", "exhibit_card"], "textcut": ["stamp_word", "default"]},
        headlines={"skin": ["microfilm", "newsprint_dark", "default"], "press": "era"},
        chapters={"on": True, "year_cards": True, "title_card": True},
        transitions=[_t("dip_black", "chapter", 8)],
        transitions_alt=[_t("dip_black", "time_jump", 3, 120)],
        treatments=[_r("halftone", "archive", 6, 60), _r("freeze_punch", "person_named", 2, 120)],
        treatments_alt=[_r("duotone_era", "low_res", 8)],
        status="approved",
        opening=["satellite_dive", "soundup_cold_open"],
        music={"vibe": ["regime_oppressive", "serious_documentary"], "sfx": ["military", "cinematic_subtle"]},
        threed=["documentary"],
        signature={"hero": ["director:map:night", "director:map:zoom", "director:headline"],
                   "support": ["director:graphic:number", "director:strip", "fx:duotone_era"]},
        real_share=1.0, ai_look="archival_bw", scene_share_body=0.36, cut_s=4.2,
        vox={"stage": "a state archive: stamped files, propaganda posters, a state-TV monitor",
             "paper": "grey state paper with red stamps"},
        thumbnail="A real state-TV frame or night satellite image of the country, grey and banner red; two to four "
                  "words in a heavy condensed sans.",
        reference="state-media archive", era=(1917, 2035)),
}

# ── 3D + archival (Frontier 3D v3, 2026-10-04) ───────────────────────────────────────────────────────────────────
# fern's look ("The Only Nazi Hitler Feared"): the nights nobody filmed rebuilt in real-time 3D (threed preset
# "nocturne"), cut against short bursts of clean black-and-white newsreel on the people and events the narration names,
# real photographs on a dossier desk. Robin on the Anthropoid sample (2026-10-04 17:00): "wtf to je extrémně dobrý" ->
# approved. Offered ONLY when the JOB draws 3D (autostyle.job_3d -> ctx "threed" on) AND the story has real archival
# film (footage_reality archive / mixed, years inside 1914-1991): "requires" below, checked by lookreg.allowed in every
# world menu, and again by autostyle (_world_needs_ok) wherever a world could arrive without a menu (the brief, a
# learned style, a kept genome). On the 3d channel's reduced genome it keeps the fx + footage fragments (archival grade,
# finish, film-gate treatment, footage floors + brief) and switches YouTube on (it brings the archive.org films too).
# The look keys of learned/fern_nocturne/meta.json "keys" live HERE as well (learned/ never ships): look.threed archive
# keys (a preset-only look.threed is read by threed._cfg as a 10-15 % accent), archive-first sources, the corner credit.
NOCTURNE_LOOK = {
    "threed": {"share": 0.65, "min_share": 0.55, "max_share": 0.72, "fill": False, "archive_share": 0.3,
               "archive_after_s": 8, "archive_burst_s": 14, "edge_fx": True, "photos": True, "photos_max": 5,
               "preset": "nocturne", "map_max_s": 5},
    "youtube": {"sources": ["archive", "youtube"], "archive_min_height": 360,
                "min_height": {"modern": 720, "archive": 360},
                "brief": "Black-and-white newsreel film and archive photographs of the story's own era showing exactly "
                         "the people, places, institutions and events the narration names: rallies, parades, funerals, "
                         "troops, officials, streets of the time. No modern footage, no colourised or AI-upscaled "
                         "copies, no documentary presenters, no burned-in titles or subtitles.",
                "pick_taste": "A clean full-frame shot of the named person or event beats a wide generic one; real "
                              "movement (marching, a car arriving, a crowd turning) beats a static frame; 1-2 s of the "
                              "strongest part is enough."},
    "credits": {"font": "Roboto Condensed", "size": 22, "opacity": 0.4, "x": 99, "y": 1027, "spacing": -0.3,
                "min_s": 0.4},
}
WORLDS["nocturne_dossier"] = _w(
    "nocturne dossier (fern): the nights nobody filmed rebuilt in real-time 3D — moonlight, haze, silhouettes, one "
    "motivated light — cut against short bursts of clean black-and-white newsreel on the people and events the "
    "narration names; real photographs on a dossier desk, typewriter date strips, a negative flash where the 3D meets "
    "the archive (only for a job with 3D on and real archival film of the story)",
    ["war", "espionage", "true_crime", "history_modern", "biography", "regime", "crime_org"],
    ground="paper_desk",
    palette={"bg": "#07090F", "ink": "#EFEAE0", "paper": "#E6DCC4", "accent": "#C8322A", "accent2": "#6F8FE0",
             "sat": [0.35, 0.8], "alts": ["#6F8FE0", "#D8DDE6"]},
    pairing=["case_file", "garamond_editorial"], motion=["locked", "smooth_drift"], texture=["grain", "paper"],
    glow={"family": ["none", "halation"], "strength": 0.2, "cap": 0.3},
    frame=["full"], grade=["mono_silver"], push=["slow_in", "none"], finish=["vignette_heavy", "gate_weave_light"],
    captions={"mode": ["line"], "pos": ["bottom"], "size": 44},
    text={"hero": ["typewriter", "dateline"], "label": ["dateline", "typewriter"],
          "placement": ["dateline_credit", "lower_left"], "case": "upper"},
    maps={"look": ["engraved_atlas", "investigator"], "sat_grade": ["mono", "cold_teal"]},
    objects={"spot_ground": ["fade", "duotone"], "entrance": ["drop", "rise"], "label": ["exhibit_card"],
             "textcut": ["serif_quiet", "default"]},
    headlines={"skin": ["microfilm", "newsprint_dark", "default"], "press": "era"},
    chapters={"on": False, "year_cards": False, "title_card": False},
    transitions=[_t("dip_black", "time_jump", 3, 120)],          # fern hard-cuts inside a burst: one dip at a jump
    treatments=[_r("film_gate_weave", "archive", 6)],
    status="approved",
    opening=["black_one_line", "face_match_cut"],
    music={"vibe": ["cold_war_espionage", "tense_investigation", "epic_history"],
           "sfx": ["analog_paper", "cinematic_subtle"]},
    threed=["nocturne", "noir"],
    signature={"hero": ["director:spotlight", "text:typewriter", "director:strip"],
               "support": ["fx:film_gate_weave", "director:graphic:dateline", "director:press", "director:map:zoom"]},
    real_share=1.0, ai_look="archival_bw", scene_share_body=0.30, scene_share_hook=0.5, cut_s=3.8,
    vox={"stage": "a dossier desk at night under one lamp: prints of the real photographs, typed reports, a city map",
         "paper": "cream dossier paper, black typewriter ink, a red pencil"},
    thumbnail="One cinematic 3D night frame from the story — blue moonlight and haze, a silhouetted figure or vehicle "
              "lit by one motivated light, one element in red — or the real black-and-white portrait as a print lit "
              "by a red slit of light; two to four words in a quiet serif, off-white, one word in red. No CG faces.",
    reference="fern: 3D night reconstruction + clean B&W newsreel + dossier desk", era=(1914, 1991),
    avoid=["upbeat", "playful", "tech", "business", "finance_scandal", "gaming", "sports", "nature", "health",
           "internet", "history_old"],
    requires={"threed": ["on"], "footage_reality": ["archive", "mixed"], "era": ["1914-1991"]},
    look=NOCTURNE_LOOK, features_on=["youtube"], reduced_allow=["fx", "footage"], brief_cues=["fern"])
# a learned library STYLE (reflearn, Frontier/learned/<id>, kit-less) -> the world whose look it is: autostyle.build
# keeps that world's archival fragments, look keys and switches for a genome that learned it on another world
LEARNED_WORLDS = {"fern_nocturne": "nocturne_dossier"}
# the job needs a world may require (autostyle._ctx keys; anything else is a check() problem)
REQUIRES_AXES = ("threed", "footage_reality", "reality", "era")

# ── openings (SPEC 7.7): written into pacing.hook_notes (+ hook_s, scene_share_hook) ─────────────────────────────
_O = dict(cost="free", status="approved")
OPENINGS = {
    "soundup_cold_open": entry(
        "cold open on natural sound / a soundbite, then the title", **_O,
        params={"hook_s": 55, "share": 0.55, "soundups": 2,
                "notes": "Open on the strongest real footage with its OWN sound (a soundbite or the natural sound of "
                         "the moment) for the first sentence — nothing on top of it until the first name or place is "
                         "said; then the scenes come quickly."}),
    "press_stack": entry(
        "a stack of real newspaper front pages (newspapers in the first 40 s)", **_O,
        params={"hook_s": 60, "share": 0.62,
                "notes": "Inside the first 40 seconds, two or three real pages close together on the first reported "
                         "facts — old newspapers (press) for a story before the internet, the real article (headline) "
                         "after it — so the film opens on the record itself."}),
    "satellite_dive": entry(
        "satellite dive into the named place (name the place in the first sentences)", **_O,
        params={"hook_s": 60, "share": 0.62,
                "notes": "The first exact place the narration names gets a satellite zoom (map shot \"zoom\") on its "
                         "name, inside the first 15 seconds; its date rides in the map subtitle."}),
    "black_one_line": entry(
        "black screen, one line of text, natural sound", **_O,
        params={"hook_s": 45, "share": 0.55,
                "notes": "The very first scene is ONE short line on its own (a pivot or statement graphic, at most 6 "
                         "words, a fact from the first sentence), then real footage carries the next sentences with "
                         "nothing on top before the first name."}),
    "face_match_cut": entry(
        "match cut of real photos of the named person (identity-checked)", **_O,
        params={"hook_s": 60, "share": 0.62, "needs": "main_person",
                "notes": "The first time the main person is named (inside the first 20 seconds) is the match cut of "
                         "their real photographs; later people get a spotlight on their name."}),
    "object_reveal": entry(
        "a real object revealed under a spot", **_O,
        params={"hook_s": 55, "share": 0.6, "needs": "object",
                "notes": "The object at the centre of the story (the product, the device, the document) appears as a "
                         "real object (tool object, layout solo) on the words that first name it, inside the first "
                         "15 seconds."}),
    "vox_collage": entry(
        "Vox-style collage in the intro", **_O,
        params={"hook_s": 60, "share": 0.62,
                "notes": "A vox collage of 7 to 11 seconds inside the first 25 seconds on the sentence that crowds the "
                         "most people, places and facts together."}),
}

REGISTRY = {"worlds": WORLDS, "openings": OPENINGS}
FROZEN = {
    "worlds": ["case_file", "glass_tower", "cold_war_paper", "newsroom_1980s", "dark_globe", "ops_room",
               "blueprint_lab", "museum_exhibit", "broadcast_archive", "neon_city", "sun_bleached_atlas",
               "courtroom_sketch", "frontline_dispatch", "arcade_hud"],
    "openings": ["soundup_cold_open", "press_stack", "satellite_dive", "black_one_line", "face_match_cut",
                 "object_reveal", "vox_collage"],
}

# ── identity (SPEC 7.4: the anti-repeat memory compares these 12 axes) ───────────────────────────────────────────
IDENTITY_AXES = ("world", "motion", "opening", "hero", "text_hero", "placement", "captions", "frame", "grade", "glow",
                 "map", "music")
# plain Documentary as it renders today (docgfx push = a drift, the default labels = an editorial line bottom-left,
# karaoke line captions, full frame, the channel grade, no glow, the midnight map, the documentary shelf)
DOCUMENTARY_IDENTITY = {"world": "documentary", "motion": "smooth_drift", "opening": "none",
                        "hero": "director:graphic:pivot", "text_hero": "editorial_line", "placement": "lower_left",
                        "captions": "line:bottom", "frame": "full", "grade": "natural", "glow": "none",
                        "map": "midnight", "music": "serious_documentary"}
# the v1 auto look (2026-10-02 test, base horizon): small top-left labels, otherwise documentary
V1_IDENTITY = dict(DOCUMENTARY_IDENTITY, world="v1", text_hero="condensed_label", placement="dateline_credit")


def _get(d, *path, default=""):
    for p in path:
        d = d.get(p) if isinstance(d, dict) else None
    return default if d is None else d


def identity(genome: dict) -> dict:
    """The 12-axis identity of a genome (strings; "" for an axis the genome does not set)."""
    g = genome if isinstance(genome, dict) else {}
    hero = ""
    for s in g.get("signature") or []:
        if isinstance(s, dict) and s.get("role") == "hero":
            hero = str(s.get("device") or "")
            break
    if not hero:
        hero = next((str(s.get("device") or "") for s in g.get("signature") or [] if isinstance(s, dict)), "")
    glow = g.get("glow")
    glow = glow.get("family") if isinstance(glow, dict) else glow
    cap = _get(g, "text", "captions", default={})
    cap = f"{cap.get('mode') or 'line'}:{cap.get('pos') or 'bottom'}" if isinstance(cap, dict) and cap else ""
    return {"world": str(g.get("world") or ""), "motion": str(g.get("motion") or ""),
            "opening": str(g.get("opening") or ""), "hero": hero, "text_hero": str(_get(g, "text", "hero")),
            "placement": str(_get(g, "text", "placement")), "captions": cap,
            "frame": str(_get(g, "footage", "frame")), "grade": str(_get(g, "footage", "grade")),
            "glow": str(glow or ""), "map": str(_get(g, "maps", "look")), "music": str(_get(g, "music", "vibe"))}


def distance(a: dict, b: dict) -> int:
    """How many of the 12 identity axes differ (an axis empty on either side counts as different)."""
    a, b = a or {}, b or {}
    return sum(1 for k in IDENTITY_AXES if not a.get(k) or a.get(k) != b.get(k))


def default_genome(world_id: str) -> dict:
    """A world's defaults as a (partial) genome: the first entry of every list."""
    w = WORLDS.get(world_id) or {}
    p = w.get("params") or {}
    first = lambda v: (v[0] if isinstance(v, (list, tuple)) and v else v)      # noqa: E731
    sig = p.get("signature") or {}
    cap = p.get("captions") or {}
    return {"world": world_id, "motion": first(p.get("motion")), "opening": first(p.get("opening")),
            "signature": [{"device": first(sig.get("hero")), "role": "hero"}],
            "text": {"hero": first((p.get("text") or {}).get("hero")),
                     "placement": first((p.get("text") or {}).get("placement")),
                     "captions": {"mode": first(cap.get("mode")), "pos": first(cap.get("pos"))}},
            "footage": {"frame": first(p.get("frame")), "grade": first(p.get("grade"))},
            "glow": {"family": first((p.get("glow") or {}).get("family"))},
            "maps": {"look": first((p.get("maps") or {}).get("look"))},
            "music": {"vibe": first((p.get("music") or {}).get("vibe"))}}


# ── self-check: every id a world names exists in its registry ─────────────────────────────────────────────────────
def check() -> list:
    """Problems ([] = fine): a world naming an id its registry does not have (or a retired one), a stylised entry in
    a documentary world, a world whose defaults sit closer than 8 axes to plain Documentary or to v1."""
    import importlib
    probs = []

    def reg(ws, axis):
        try:
            m = importlib.import_module(f"{__package__}.{ws}")
        except Exception as e:                               # noqa: BLE001
            probs.append(f"{ws}: import failed {type(e).__name__}: {e}")
            return {}
        return (getattr(m, "REGISTRY", {}) or {}).get(axis) or {}
    R = {"ground": reg("creative", "grounds"), "motion": reg("creative", "motions"),
         "texture": TEXTURES, "glow": GLOW_FAMILIES,
         "frame": reg("fx", "frames"), "grade": reg("fx", "grades"), "push": reg("fx", "pushes"),
         "finish": reg("fx", "finishes"), "treatment": reg("fx", "treatments"), "rule": reg("fx", "rules"),
         "transition": reg("fx", "transitions"), "at": reg("fx", "transition_at"),
         "device": reg("text", "devices"), "placement": reg("text", "placements"),
         "mode": reg("text", "caption_modes"), "pos": reg("text", "caption_pos"),
         "pairing": reg("pairings", "pairings"), "map": reg("maps", "looks"), "sat": reg("maps", "sat_grades"),
         "spot": reg("objects", "spot_grounds"), "entrance": reg("objects", "entrances"),
         "olabel": reg("objects", "object_labels"), "textcut": reg("objects", "textcuts"),
         "skin": reg("objects", "headline_skins"), "vibe": reg("sound", "vibes"), "sfx": reg("sound", "sfx_flavors"),
         "preset": reg("threed", "presets"), "opening": OPENINGS}

    def need(wid, kind, ids, stylised_ok):
        for i in ids if isinstance(ids, (list, tuple)) else [ids]:
            e = R[kind].get(i)
            if e is None:
                probs.append(f"{wid}: {kind} {i!r} not in its registry")
            elif not stylised_ok and isinstance(e, dict) and e.get("tier") == "stylised":
                probs.append(f"{wid}: {kind} {i!r} is stylised in a documentary world")
    for wid, w in WORLDS.items():
        p = w["params"]
        st = w.get("tier") == "stylised"
        need(wid, "ground", [p["ground"]], True)
        need(wid, "motion", p["motion"], st)
        need(wid, "texture", p["texture"], st)
        need(wid, "glow", p["glow"]["family"], st)
        for k in ("frame", "grade", "push", "finish", "pairing", "opening"):
            need(wid, k, p[k], st)
        need(wid, "mode", p["captions"]["mode"], st)
        need(wid, "pos", p["captions"]["pos"], True)
        need(wid, "device", p["text"]["hero"] + p["text"]["label"], st)
        need(wid, "placement", p["text"]["placement"], st)
        need(wid, "map", p["maps"]["look"], st)
        need(wid, "sat", p["maps"]["sat_grade"], st)
        need(wid, "spot", p["objects"]["spot_ground"], st)
        need(wid, "entrance", p["objects"]["entrance"], st)
        need(wid, "olabel", p["objects"]["label"], st)
        need(wid, "textcut", p["objects"]["textcut"], st)
        need(wid, "skin", p["headlines"]["skin"], st)
        need(wid, "vibe", p["music"]["vibe"], st)
        need(wid, "sfx", p["music"]["sfx"], st)
        need(wid, "preset", p["threed"], True)            # 3D presets: the threed WS gates them by tier itself
        for t in p["transitions"] + p.get("transitions_alt", []):
            need(wid, "transition", [t["id"]], st)
            need(wid, "at", [t["at"]], True)
        for t in p["treatments"] + p.get("treatments_alt", []):
            need(wid, "treatment", [t["id"]], st)
            need(wid, "rule", [t["rule"]], True)
        if w.get("status") not in ("draft", "approved"):
            probs.append(f"{wid}: status {w.get('status')!r}")
        for ax in w.get("requires") or {}:                  # job needs: only axes autostyle._ctx carries
            if ax not in REQUIRES_AXES:
                probs.append(f"{wid}: requires axis {ax!r} is not a job need ({', '.join(REQUIRES_AXES)})")
        bad = [x for x in p.get("reduced_allow") or [] if x not in ("fx", "footage", "objects", "assets")]
        if bad:
            probs.append(f"{wid}: reduced_allow {bad} (fx / footage / objects / assets only)")
        lk = p.get("look")
        if lk is not None and not (isinstance(lk, dict) and all(isinstance(v, dict) for v in lk.values())):
            probs.append(f"{wid}: look must be {{look key: dict}}")
        if (lk or p.get("reduced_allow")) and "threed" not in (w.get("requires") or {}):
            probs.append(f"{wid}: a 3D look (look / reduced_allow) must require the job's 3D switch")
        if not st and set(p["captions"]["mode"]) & {"pill", "pop", "comic", "shout", "cluster", "stack"}:
            probs.append(f"{wid}: word-flash / loud caption mode in a documentary world")
        for dev in p["signature"]["hero"] + p["signature"]["support"]:
            ns, _, rest = dev.partition(":")
            if ns == "text":
                need(wid, "device", [rest], st)
            elif ns == "fx":
                if rest not in R["treatment"] and rest not in R["transition"]:
                    probs.append(f"{wid}: signature {dev!r} is no fx treatment or transition")
            elif ns != "director":
                probs.append(f"{wid}: signature {dev!r} has no namespace")
        if p["ai_look"] not in AI_LOOKS:
            probs.append(f"{wid}: ai_look {p['ai_look']!r}")
        ident = identity(default_genome(wid))
        for name, ref in (("Documentary", DOCUMENTARY_IDENTITY), ("v1", V1_IDENTITY)):
            if distance(ident, ref) < 8:
                probs.append(f"{wid}: defaults differ from {name} on only {distance(ident, ref)} of 12 axes")
    for ref, wid in LEARNED_WORLDS.items():
        if wid not in WORLDS:
            probs.append(f"LEARNED_WORLDS {ref!r} -> {wid!r}: no such world")
    return probs


def adapt(genome: dict, lang: str = "en") -> dict:
    """Worlds write no look keys of their own (autostyle.build reads them). Always {}."""
    return {}


if __name__ == "__main__":
    import sys
    pr = check()
    for x in pr:
        print("PROBLEM:", x)
    print(f"{len(WORLDS)} worlds, {len(OPENINGS)} openings —", "OK" if not pr else f"{len(pr)} problem(s)")
    sys.exit(1 if pr else 0)
