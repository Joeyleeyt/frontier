"""intros/presets.py — the 8 intro presets of bibles/INTROS.md §10 as DATA (engine v6, owner intros-build).

A preset = a family (§2) with a FIXED grammar: beat sheet (slot order, nominal seconds for a ~150-wpm voice, word
budgets, the device per slot, what the slot needs, how it anchors to the narration), silences, sound/music posture,
cut shape, title system, live skin knobs (§12), what to do when the material is missing (§11a), and the render route.
Nothing here renders; picker.py fills a sheet from a title + script, plan.py anchors it to words, render.py builds it.

Beat fields:  slot (S0-S10 of §3a or a named beat) · fn · t (nominal s) · words (VO word budget, (0,0) = VO-free) ·
device · need (asset kind: footage:event / photo:person / photo:place / doc:page / map:places / none) · anchor
(sentence | noun | number | name | end | gap | first_word) · off_f (picture vs anchor, frames @30; - = picture first,
§4) · picture · sound.  Every boundary is re-anchored to a WORD of the real narration (plan.py); `t` only orders and
sizes the beats when no voice exists yet.
"""
from __future__ import annotations

SLOTS = {   # §3a — the beat slots (function, measured form)
    "S0": "STAMP: where (+ when), first 1-3 words or a label in 0-3 s",
    "S1": "PREMISE: the situation + a contradiction / false belief / impossible detail, 7-14 words, present tense",
    "S2": "TURN: the contrast word, what someone does not know, 3-5 words, SHORTER than S1",
    "S3": "ESCALATION: the reveal, then a SECOND bigger reveal of scale (7 + 12-18 words), biggest picture last",
    "S4": "STAKES NUMBER: ONE number that is the stake of the film, visualised (the only on-screen number of the hook)",
    "S5": "GAP: the open question (a QUANTITY) or the paradox stated flat, 7-9 words (statement form in Frontier, §13.1)",
    "S6": "PROMISE: what the viewer will understand, 1-2 sentences, then the title or the badge",
    "S7": "CLOSER: <= 3 words, then a designed exit",
    "S8": "OPEN LOOP: a promise NOT paid in the intro (>= 10 s span, paid > 3 min later)",
    "S9": "ROADMAP: N chapters made visible as N objects / a list card",
    "S10": "SIGNPOST: the hand-over into the body, 1 short sentence, the look changes under it",
}


def B(slot, fn, t, words, device, need="none", anchor="sentence", off_f=-4, picture="", sound="", **kw):
    d = {"slot": slot, "fn": fn, "t": t, "words": words, "device": device, "need": need, "anchor": anchor,
         "off_f": off_f, "picture": picture, "sound": sound}
    d.update(kw)
    return d


COMMON_KNOBS = ["accent", "display_face", "data_face", "grade_family", "texture"]

PRESETS: dict = {}

PRESETS["P1"] = {
    "id": "P1", "name": "VERDICT", "family": "F1 SPECTACLE MINI-FILM",
    "refs": ["y08_best_intros 00:00-00:36", "y09_3d_footage 00:00-01:03"],
    "use_when": "one huge documented EVENT (crash, sinking, launch, battle, disaster, record); survival / aftermath",
    "title_rx": r"disaster|surviv|crash|explo|sank|sinking|the day|apollo|launch|battle|siege|katastrof|přežil|katastrofa",
    "len_s": (26, 40), "vo_words": (45, 100), "needs": {"footage:event": 4}, "fallback": "P3",
    "pace_shape": "burst+oner", "title_system": "chapter_clock_badge", "text_posture": "objects_only",
    "music_posture": "trailer", "bed_db": -2.0, "booms_max": 5, "transition_lang": "exposure", "stepped": None,
    "silences": [{"type": "dead_silence", "after": "S4", "dur": 1.2, "release_s": 0.35, "cue_in_before_next_s": 0.1}],
    "beats": [
        B("S0", "stamp", (0.0, 1.0), (1, 4), "flurry", "footage:event", "first_word", 0,
          "FLURRY: 2 angles of the event A/B/A/B/A at 4,10,6,2,8 f; the first word inside it",
          "<= 50 ms silence, then the loudest hit of the film; no music bar", frames=[4, 10, 6, 2, 8]),
        B("S1", "premise+escalation", (1.0, 9.5), (14, 30), "stakes_oner", "footage:event", "sentence", -4,
          "one eased move on who/what is at risk (push 0.2 -> 0.8 %/f); STROBE 2 s (grade toggles every 2-3 f + 4-8 px "
          "shake) from 0.1 s before the line ends; FLICKER-FLASH on the escalation's last word +4 f",
          "sub-drop +0.35 s after the strobe starts; riser into the flash"),
        B("S3", "consequence", (9.5, 16.0), (8, 20), "consequence_oner", "footage:event", "sentence", -4,
          "tracking oner, ends in a LIGHT-MATCH EXIT (+1.6 stop in 12 f into a bright horizon)", "roar builds from the exit"),
        B("S4", "verdict", (16.0, 21.3), (6, 14), "spectacle_oner", "footage:event", "sentence", -4,
          "the biggest image; the blunt verdict rides its peak; the camera keeps drifting onto the AFTERMATH",
          "sub on the peak; DEAD SILENCE 1.2 s after the verdict's last word", verdict=True),
        B("S2", "turn", (22.7, 26.8), (8, 18), "annotation_flip", "footage:event", "sentence", -4,
          "'But...': a verdict ANNOTATION on the subject flips (stamp reversal, swap 0.25 s + 0.2 s pop)",
          "the new hopeful cue enters 0.1 s BEFORE the turn word; annotation silent"),
        B("S6", "promise", (27.0, 31.6), (10, 22), "promise_montage", "footage:later", "noun", -2,
          "PROMISE MONTAGE: one future-state shot per verb, 0.6-1.2 s, cut 2 f before each verb", "music ~2 dB under VO"),
        B("S6b", "destination", (31.6, 33.0), (0, 8), "route_plate", "map:route", "noun", 8,
          "ROUTE ON A PLATE: dashed light segments race to the horizon, pin pops +0.26 s after the destination word",
          "low thump on the pin (-0.07 s)"),
        B("exit", "chapter", (33.5, 36.6), (0, 6), "chapter_clock_badge", "none", "end", -8,
          "CHAPTER CLOCK BADGE (YEAR / DAY / HOUR counter) 1 f after the cut, 2.0 -> 1.0x by +0.55 s, tilt -6.5 deg",
          "low thump + 0.8 s low-pass on the bed + paper flick on the flip"),
    ],
    "knobs": COMMON_KNOBS + ["chapter_clock_object", "transition_language", "hypothetical_film"],
    "three_d": "spectacle oner + pull-back may be threed renders; DEFAULT = real footage of the event + 2D pushes",
    "render": "built: intros.render P1 (ffmpeg footage + kit badge/route)",
}

PRESETS["P2"] = {
    "id": "P2", "name": "MENU", "family": "F2 TRAILER / MENU",
    "refs": ["y03_fern 00:00-01:14", "y07_storytelling 00:26"],
    "use_when": "a list / anatomy / 'N ways' / 'inside X' film with 3-6 visual payoffs that can be teased",
    "title_rx": r"^\s*\d+\s|\b(reasons|things|ideas|ways|layers|inside|every)\b|impossible to|really works",
    "len_s": (34, 40), "vo_words": (45, 70), "needs": {"chapters": 3, "footage:body": 10}, "fallback": "P5",
    "pace_shape": "frantic/calm", "title_system": "iris_sting_after_thesis", "text_posture": "objects_only",
    "music_posture": "trailer", "bed_db": -4.0, "booms_max": 6, "transition_lang": "object", "stepped": None,
    "silences": [{"type": "near_silence_cut", "after": "S5", "dur": 0.22}, {"type": "mono_drop", "at": "door1", "dur": 0.5}],
    "beats": [
        B("S1", "premise+how", (0.0, 5.7), (7, 16), "reveal_zoom_out", "photo:subject", "first_word", 0,
          "ECU of the subject already moving on f0, zoom-out x2.8 in 1.1 s (outQuad on log-zoom), -12 %/s creep; light "
          "layers reveal the context", "sub swell from f2; VO at ~0.9 s; hard cut 0.22 s after the question into -43 dB"),
        B("flash", "flash_forward", (5.7, 11.3), (0, 0), "flicker_ladder", "footage:body", "gap", 0,
          "4 x 5-f flicker of the N chapter subjects / 2 f black / ladder 22,17,14,13,11,10,11,11,7,10 f of payoffs / "
          "22-f biggest bang", "one diegetic SFX per shot at +1 f on a riser; the loudest moment", frames=[22, 17, 14, 13, 11, 10, 11, 11, 7, 10]),
        B("S9", "number_promise", (11.3, 14.9), (5, 12), "plinth_set", "chapters", "number", 0,
          "N pedestals = N chapters, fog 1.0 s, boom-down 2.3 s; the number lands as the objects clear the fog",
          "low drone under VO"),
        B("menu", "spoken_menu", (14.9, 25.4), (12, 30), "menu_fragments", "footage:body", "noun", -4,
          "N verbless fragment lines, 2-4 shots each 10-26 f; 1-frame dark foreground wipes", "tick-whoosh 0..+1 f on cuts"),
        B("thesis", "thesis", (25.4, 33.8), (8, 16), "giant_behind_set", "photo:subject", "sentence", -4,
          "the subject rises as a GIANT behind the N objects; crane-up 2.7 s; inExpo push x4.1 into a round feature",
          "sub swell + riser under the push"),
        B("title", "title", (33.8, 36.4), (0, 0), "iris_title_sting", "none", "gap", 0,
          "IRIS PORTAL -> keyword assembling by glitch-slices in 11 f, 1.7 s hold -> matched iris out",
          "loudest sub on the iris, decay to near-silence by +2.6 s"),
    ],
    "knobs": COMMON_KNOBS + ["pedestals", "transition_language"],
    "three_d": "pedestals/turntable optional; DEFAULT = 2.5D set of cut-out miniatures + 2 fog layers",
    "render": "plan only (renderer = P8 kit scene types + plinth_set kit, not built yet)",
}

PRESETS["P3"] = {
    "id": "P3", "name": "IRONY", "family": "F3 IN-MEDIAS-RES IRONY",
    "refs": ["y07_storytelling 00:00-01:16", "y04_branded 00:00-00:57", "y09_3d_footage 00:17-00:31"],
    "use_when": "someone believed something false, or the film starts at its point of no return: crime, espionage, "
                "scams, cover-ups, heists, defections",
    "title_rx": r"secret|spy|heist|scam|\blie|fake|fool|deceiv|hoax|smuggl|cover.?up|conspira|defect|tajn|špion|szpieg|geheim",
    "len_s": (34, 45), "vo_words": (45, 60), "needs": {"line:what_x_did_not_know": 1, "photo:person": 1}, "fallback": "P4",
    "pace_shape": "frantic/calm", "title_system": "none_or_late_card", "text_posture": "objects_only",
    "music_posture": "trailer", "bed_db": -3.0, "booms_max": 5, "transition_lang": "black", "stepped": None,
    "silences": [{"type": "suckout", "before": "S2", "dur": 0.45}, {"type": "pivot_stutter", "at": "pivot", "dur": 0.3},
                 {"type": "decision_silence", "at": "threshold", "dur": 1.5}],
    "beats": [
        B("S1", "premise+irony", (0.0, 3.2), (9, 12), "pointer_open", "photo:person", "first_word", 0,
          "tight on WHO + a flat accent pointer on the noun phrase; 10-f motion-blurred pull-back 1.7x -> 1.0x",
          "low impact + music on frames 0-4"),
        B("gap", "action_gap", (3.2, 6.7), (0, 0), "action_hit", "footage:event", "gap", 0,
          "the strongest motion of the film", "riser 0.85 s -> SUCK-OUT 0.45 s -> broadband hit on an in-shot action"),
        B("S2", "turn", (6.7, 8.1), (3, 5), "freeze_glyph", "none", "sentence", -5,
          "1 white flash frame, freeze 1.0-1.2 s, subject keeps colour, world graded slate, LED-dot '???' pops 1 f apart",
          "low down-sweep; music OUT for the clause"),
        B("S3", "reveal", (9.8, 12.0), (6, 12), "reveal_subset", "footage:event", "noun", -1,
          "frame to cold grey, the subset in colour with a 3 px white rim, one glow arrow per subject", "soft tick per arrow"),
        B("S3b", "escalation_x2", (13.4, 23.4), (12, 20), "white_burn_scale", "footage:event", "noun", -1,
          "white burn hides a whip into the second reveal; aerial of scale; BLACK STROBE on 'real / true'", "drone enters"),
        B("S5", "gap_quantity", (24.1, 26.4), (7, 9), "hold", "footage:event", "sentence", -4, "held shot", ""),
        B("preview", "preview", (26.4, 31.1), (0, 0), "preview_montage", "footage:later", "gap", 0,
          "6-8 shots x 0.7-1.3 s of later peaks, no VO", "full-energy bed"),
        B("S7", "closer", (31.1, 31.9), (1, 3), "hold", "none", "sentence", -4, "", ""),
        B("pivot", "pivot", (33.3, 34.3), (0, 0), "pivot_black", "none", "gap", 0,
          "BLACK-BOOM: 2 dim flicker frames + 8 black frames", "4 x 20 ms stutter -> sub boom attack 2 f before the cut"),
        B("baseline", "baseline", (34.3, 38.5), (6, 16), "dossier_tag", "photo:person", "name", 21,
          "the protagonist + DOSSIER TAG: NAME / AGE / ROLE / the ONE fact the story will break, 0.7 s after he appears",
          "dry: one low drone note + clock ticks"),
    ],
    "knobs": COMMON_KNOBS + ["overlay_material", "transition_language", "verdict_vocabulary"],
    "three_d": "none needed; DEFAULT = archival + photofx cut-outs",
    "render": "plan only (devices freeze_glyph / reveal_subset / pivot_black + dossier kit, not built yet)",
}

PRESETS["P4"] = {
    "id": "P4", "name": "EVIDENCE", "family": "F4 EVIDENCE FIRST (backwards)",
    "refs": ["y14_channel_views 00:00-01:31", "y01_doc_editing 00:00-01:31", "y12_insane 00:00-00:11"],
    "use_when": "real archive / evidence exists (excavations, documents, broadcast, court files, remains, ruins) and the "
                "title promises a mystery or a hidden truth",
    "title_rx": r"myster|remains|ruins|wreck|found|files|evidence|disappear|vanish|what really|disturbing|záhad|zmizel|tajemn",
    "len_s": (30, 90), "vo_words": (60, 160), "needs": {"footage:evidence": 8, "photo:person": 1}, "fallback": "P7",
    "pace_shape": "run-then-hold", "title_system": "none_or_word_flicker", "text_posture": "objects_only",
    "music_posture": "drone", "bed_db": -17.0, "booms_max": 2, "transition_lang": "none", "stepped": None,
    "silences": [{"type": "dropout", "before": "turn", "dur": 0.5}, {"type": "seam_gap", "at": "seam", "dur": 2.8}],
    "beats": [
        B("S0", "where+mystery", (0.0, 10.5), (6, 20), "place_label_truck", "footage:place", "first_word", 0,
          "ONE calm shot of the END STATE, slow lateral truck; 2-line place label fades in 1.0-3.8 s, out by 7.3 s",
          "ambience + drone fading in 0.6 s; first word ~1.1 s"),
        B("S1", "clues", (10.5, 43.0), (40, 90), "evidence_run", "footage:evidence", "sentence", -1,
          "EVIDENCE RUN: one real shot per sentence 1.5-3.7 s, cut 0-2 f before each sentence", "drone only"),
        B("twist", "twist", (43.0, 48.0), (6, 14), "callback_place", "footage:place", "sentence", -2,
          "callback to the opening place (second angle), held 5-6 s", ""),
        B("S4", "name+proof", (49.0, 56.8), (8, 18), "evidence_card", "photo:person", "name", -6,
          "STATIC EVIDENCE CARD 7-8 s: archival portrait 82 % H, tilted 1.5 deg, warm halo, faint barrel grid", ""),
        B("worst", "worst_clue", (56.8, 70.0), (12, 30), "forensic_callout", "photo:evidence", "noun", -30,
          "red circle -> double arrow -> magnifier 48 % H 3x crop; cut ON the imperative 'look at'", ""),
        B("seam", "seam", (87.3, 90.2), (0, 0), "seam_flash", "footage:place", "gap", 0,
          "3-f flash-dissolve -> 3 wordless beauty shots 0.63 / 0.75 / 0.75 s", "CHAPTER BOOM on the flash frame"),
    ],
    "knobs": COMMON_KNOBS + ["map_skin", "texture"],
    "three_d": "none",
    "render": "plan only (ffmpeg segments + PIL plates; P1's footage path covers the evidence run)",
}

PRESETS["P5"] = {
    "id": "P5", "name": "THESIS", "family": "F5 THESIS / ARGUMENT",
    "refs": ["y13_insane 00:00-03:00", "y11_inspo 00:00-00:47"],
    "use_when": "the title compares, ranks or explains a system: geopolitics, economics, 'which X first', 'why X'",
    "title_rx": r"\bwhy\b|\bvs\.?\b|versus|compar|rank|system|how .* works|\bwhich\b|proč|dlaczego|warum",
    "len_s": (45, 180), "vo_words": (90, 400), "needs": {"sides": 2, "numbers": 2}, "fallback": "P6",
    "pace_shape": "burst+oner", "title_system": "thesis_map", "text_posture": "objects_only",
    "music_posture": "withheld", "bed_db": -5.0, "booms_max": 6, "transition_lang": "blur", "stepped": "bursts",
    "silences": [{"type": "bass_dropin", "at": "mechanism_door", "dur": 0.0}],
    "beats": [
        B("S1", "thesis", (0.0, 10.5), (14, 30), "thesis_map_oner", "map:sides", "noun", -12,
          "THESIS MAP ONER moving on f0: ISOLATE grade -> side A INK-BLEED fill 1.3 s (label 1 f before the name) -> "
          "side A's frame object drops ON its word -> side B fills during the connective", "sub-heavy drone 4-5 dB under"),
        B("claims", "3 claims", (10.5, 25.0), (30, 50), "proof_modes", "doc:page", "noun", -4,
          "3 escalating claims, each its own proof mode (document + marker, archival + two-tier title, impossible photo)",
          "marker scratches, sub hit on the number"),
        B("S4", "paradox", (25.0, 42.0), (25, 45), "ghost_vs_reality_bar", "none", "number", -3,
          "hero bar grows 0.77 s -> dashed EXPECTATION ghost lands on 'highest' -> 'But' -> REALITY bar inside it",
          "silent grows"),
        B("S6", "promise", (42.0, 48.0), (10, 20), "two_tier_title", "footage:body", "sentence", -4,
          "two-tier title + 4 x 0.25-s 12-fps stutter burst", "riser across the burst"),
        B("door", "mechanism_door", (47.0, 48.0), (0, 0), "hard_cut_diagram", "none", "sentence", -2,
          "hard cut into the first explanatory diagram", "bass DROPS IN on this cut, 0.07 s before the sentence"),
    ],
    "knobs": COMMON_KNOBS + ["map_skin", "verdict_vocabulary", "motion_cadence"],
    "three_d": "thesis map is 2.5D (TERRA/MERIDIAN); marble metaphor oners = AI still + i2v unless 3D is opted in",
    "render": "plan only (terra/meridian isolate + inkbleed + desk kit, not built yet)",
}

PRESETS["P6"] = {
    "id": "P6", "name": "TWO CLOCKS", "family": "F5 x F8 12-fps stepped kinetic hook",
    "refs": ["y05_intro_30fps 00:00-00:17", "y05_intro_30fps 01:20"],
    "use_when": "money / business / 'how X really makes money', or any 8-15-min video that needs a short punchy "
                "designed hook built on 2-4 named places and one stake number",
    "title_rx": r"money|billion|rich|fortune|business|makes money|dollar|cost|pays|price|conspira|files|miliard|bohat|pieniądz",
    "len_s": (17, 26), "vo_words": (40, 70), "needs": {"places": 2, "number": 1}, "fallback": "P8",
    "pace_shape": "stepped bursts", "title_system": "signpost_card", "text_posture": "objects_only",
    "music_posture": "withheld", "bed_db": -19.0, "booms_max": 8, "transition_lang": "stepped_dip",
    "stepped": {"scope": "until_exit", "fps": 12, "pattern": [3, 2]},
    "silences": [{"type": "music_dropout", "at": "S5", "dur": 0.48}],
    "beats": [
        B("S0", "roll_call", (0.0, 4.4), (2, 8), "rollcall_map", "map:places", "name", -3,
          "ONE flat dark map plane; each place = flat fill + 2-3 px light stroke; ENTER from bottom-right overscaled -> "
          "settle expo-out 0.27-0.73 s -> slow push -> WHIP EXIT up-left 5-10 f; 2-line label (bold grotesk name / serif "
          "sub-line) rising per letter ~45 chars/s; each place lands +0.1-0.6 s after its name",
          "one 25-70 Hz sub boom per place (may lead the picture by 0.3 s); almost no music", list_items=True),
        B("S4", "stake_number", (4.4, 7.1), (8, 16), "strip_card", "photo:places", "number", -3,
          "3-STRIP card: B&W photos of the named subjects as butt-joined bands + small labels, push-in; the stake "
          "number types per character (1.8 f/char, rising 40 px) from 3 f before the number word to the unit; at its "
          "first glyph the strips defocus (2-3 px) and scale 1.09 in 0.27 s", "sub pulses under the type-on"),
        B("proof", "literal_proof", (7.1, 9.0), (0, 6), "footage_pair", "footage:named", "noun", -2,
          "2 footage cuts of 0.9 s (the named things)", ""),
        B("S5", "gap_statement", (9.0, 10.9), (6, 12), "kinetic_line", "footage:moving", "sentence", -2,
          "KINETIC LINE over a moving shot: heavy caps (Archivo Black ~113 px cap), each word ON its onset +-2 f, the "
          "line drifts left 100-220 px/s, the 2nd clause REPLACES the line; fill neutral -> accent over 0.6 s; then a "
          "5-step STEPPED DIP to L 15 in 0.33 s", "music drop-out 0.48 s under the dip"),
        B("S3", "three_answers", (11.2, 15.6), (18, 36), "rule_of_three", "footage:answers", "sentence", -4,
          "one shot per answer; the 3rd (hidden) gets COLOUR-KILL (sat -> 0 in 0.67 s + defocus) + the sentence typed "
          "AHEAD of the voice + an accent underline (5 -> 14 px) landing 5 f after its noun", "sub pulse on the colour-kill",
          list_items=True),
        B("S10", "signpost", (16.1, 17.2), (5, 10), "signpost_card", "none", "sentence", -6,
          "BLACK CARD: one light-sans line typed word by word 2-9 f early, ONE italic keyword in this card's own accent", ""),
        B("exit", "exit_smooth", (17.2, 18.4), (0, 4), "fade_up_30fps", "footage:body", "end", 0,
          "the next shot fades up UNDER the card text over 0.73 s at FULL 30 fps — the first smooth frames",
          "the music bed enters on the same frame"),
    ],
    "knobs": ["display_face", "serif_face", "accent_per_card", "map_skin", "grade_family"],
    "three_d": "none",
    "render": "built: intros.render P6 (kit map / strip / kinetic / signpost + ffmpeg footage, whole composite at 12 fps)",
}

PRESETS["P7"] = {
    "id": "P7", "name": "PLATE", "family": "F6 DESIGNED-WORLD ONE-TAKE",
    "refs": ["y15_smooth_insane 00:00-03:15", "y10_inspo 00:00-00:27", "y02_2d_style 00:00-00:55"],
    "use_when": "one hero object/place (ship, plane, building, city, border), night/storm/countdown mood",
    "title_rx": r"ship|liner|plane|tower|building|bridge|city|border|wall|dam|titanic|ocean|lodě|statek",
    "len_s": (60, 190), "vo_words": (120, 450), "needs": {"hero:model_or_photo": 1}, "fallback": "P4",
    "pace_shape": "zero-cut", "title_system": "silent_lines_hard_on", "text_posture": "objects_only",
    "music_posture": "drone", "bed_db": -18.0, "booms_max": 3, "transition_lang": "plate_dips", "stepped": None,
    "joins": "soft", "silences": [{"type": "plate_dip_pause", "at": "dip", "dur": 0.8}],
    "beats": [
        B("S0", "date+place+subject", (0.0, 8.3), (8, 20), "world_oner", "footage:hero", "first_word", 0,
          "WORLD ONER of the hero object (slow orbit, push 0.2 -> 0.8 %/f ease-in, then lateral track)",
          "storm rumble + one dark drone cue from frame 0; first word ~1.7 s"),
        B("dip", "plate_dip", (8.3, 10.4), (0, 0), "dip_plate", "none", "gap", 0,
          "DIP-TO-PLATE: luma to the plate's dark (never #000) over 30 f inside the pause, up 20 f", "silent"),
        B("where", "where", (9.6, 16.5), (10, 25), "relief_route", "map:route", "name", -20,
          "RELIEF MAP: the route already drawn, a mono pointer tag; a LIVE LAYER fades in ON its noun", "silent graphics"),
        B("what", "what_it_is", (22.4, 26.7), (8, 20), "line_draw_build", "photo:hero_side", "noun", -2,
          "LINE-DRAW BUILD: comet-head stroke 4-5 f, outline closes ~15 f, X-RAY fill ghosts in, parts pop ON their noun",
          "silent"),
        B("who", "who", (35.7, 45.0), (15, 30), "people_graph", "photo:people", "name", -6,
          "PEOPLE GRAPH: root card -> branch lines -> cascade; pull-back halves its speed every ~0.85 s", ""),
        B("title", "stakes+title", (54.0, 61.0), (8, 20), "silent_title", "none", "end", 8,
          "CALLBACK: the graph VANISHES BY ROWS; SILENT TITLE: 3 lines, each complete on one frame, 11-12 f apart",
          "music decays to near-silence; a new cue enters with the chapter plate"),
    ],
    "knobs": COMMON_KNOBS + ["plate", "map_skin"],
    "three_d": "world oners are the natural 3D option; DEFAULT = archival / AI-video plates + 2D plate graphics",
    "render": "plan only (folio/meridian plate scenes; joins: soft)",
}

PRESETS["P8"] = {
    "id": "P8", "name": "DOSSIER REVEAL", "family": "F7 2.5D REVEAL MODULE",
    "refs": ["t3_4nes_intro 00:00-00:06", "t4_bradyfilms 00:00-00:09", "t5_marvixmotion 00:00-00:16", "t7_thednyx 00:00-00:03"],
    "use_when": "a biography / company / fortune / 'who is X' film; the whole hook of a Short; the 'who' slot of P3/P4/P5/P7",
    "title_rx": r"\bwho\b|founder|company|ceo|empire|richest|life of|biograph|man who|woman who|kdo byl|kim był|wer war",
    "len_s": (7, 26), "vo_words": (12, 70), "needs": {"photo:person": 1, "number": 1}, "fallback": "P6",
    "pace_shape": "zero-cut", "title_system": "name_is_title", "text_posture": "objects_only",
    "music_posture": "2.5d", "bed_db": -14.0, "booms_max": 2, "transition_lang": "camera", "stepped": None,
    "silences": [],
    "beats": [
        B("ground", "ground", (0.0, 0.13), (0, 0), "plate", "none", "first_word", 0,
          "an EMPTY textured plate (paper / plaster, centre-spotlit, vignette)", "dark minor pad over a pedal"),
        B("S1", "this_is_X", (0.13, 1.47), (3, 6), "subject_rise+prop_fan", "photo:person", "first_word", 0,
          "the subject RISES on a near-black half-disc stage (expo-out, settled 1.2 s), plate counter-drifts; the topic "
          "PROP (real object photo) slides in and FANS out — the topic is seen before it is said; B&W archive = a print, "
          "never a cut-out", "low thump panned to the subject's side at the landing"),
        B("pause", "fly_out", (1.47, 2.53), (0, 0), "layer_fly_out", "none", "gap", 0,
          "first-in leaves first: prop UP (easeInExpo ~2500 px/s, motion blur), stage RIGHT; S-curve push x1.12",
          "stereo swish R->L at the max speed"),
        B("name", "name+facts", (2.3, 4.4), (0, 18), "typewriter_name_bio", "facts:bio", "name", -6,
          "TYPEWRITER NAME (ExtraBold, 13 chars/s, hard steps) + 4-line BIO of facts the VO does NOT say (stagger 0.23 s); "
          "both finish on the SAME frame", "a key tick per letter"),
        B("flip", "world_flip", (3.5, 4.67), (0, 0), "lights_off_pan", "none", "gap", 0,
          "pan; text RUNS OFF frame (parallax 1.3x); 0.22-s LIGHTS-OFF dissolve to a near-black room", "low whoosh with sub"),
        B("ruler", "years_travelled", (4.7, 8.0), (6, 16), "timeline_ruler", "facts:years", "number", -6,
          "LONG VARIANT: a SCRUBBING TIMELINE RULER scrolls to the key year (scroll distance = years travelled)", ""),
        B("doc", "document", (8.0, 12.0), (8, 20), "ribbon_card", "doc:page", "sentence", -4,
          "LONG VARIANT: RIBBON-UNROLL card — a REAL document capture bending flat in 1.6 s, one line highlighted", ""),
        B("S4", "hero_number", (12.0, 15.0), (4, 12), "number_behind_head", "number", "number", -2,
          "the NUMBER BEHIND THE HEAD (or behind the print): ExtraBold, light falloff + bloom; STREAK-SCRAMBLE locks "
          "0.08 s before the value word", "a digital tick 0.2 s after it appears; NO hit on the payoff"),
        B("end", "stat_end", (15.0, 17.0), (0, 6), "stat_card", "none", "end", 0,
          "dead hold / STAT END CARD (number + small label + source line)", "the pad tail, never silence"),
    ],
    "knobs": ["plate", "stage_shape", "figure_accent", "display_face", "data_face", "pan_direction", "texture"],
    "three_d": "none — CSS/canvas 2.5D",
    "render": "built: intros.render P8 (one Chromium kit scene, 0 cuts)",
}

ORDER = ["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"]
BUILT = {"P1", "P6", "P8"}          # presets with a renderer in intros/render.py (the rest: plan + contract only)


def get(pid: str) -> dict:
    p = PRESETS.get(str(pid).upper())
    if not p:
        raise KeyError(f"unknown intro preset {pid!r} (have {', '.join(ORDER)})")
    return p


def script_contract(pid: str) -> str:
    """The slot list + word budgets for the outline/script prompts (§11d) — plain text, appended by the integrator."""
    p = get(pid)
    lines = [f"COLD OPEN = intro preset {p['id']} {p['name']} ({p['family']}), {p['len_s'][0]}-{p['len_s'][1]} s, "
             f"{p['vo_words'][0]}-{p['vo_words'][1]} words of narration. Write the cold open as these beats, in order:"]
    for b in p["beats"]:
        w = b["words"]
        if w == (0, 0):
            lines.append(f"- [{b['slot']}] {b['fn']}: NO narration (a picture-only window of ~{b['t'][1] - b['t'][0]:.1f} s)")
        else:
            lines.append(f"- [{b['slot']}] {b['fn']}: {w[0]}-{w[1]} words. {SLOTS.get(b['slot'], '').split(':')[-1].strip()}")
    lines.append("Rules: every name, number and claim must be documented; no title, channel name or 'in this video'; "
                 "no questions (state the gap flat); the first words name the place (+ year) or the subject.")
    return "\n".join(lines)
