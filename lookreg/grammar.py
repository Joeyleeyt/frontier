"""lookreg.grammar — the AUTOSTYLE V3 gene registry (bible: ~/frontier_refs/bibles/AUTOSTYLE_V3.md §4, §6, §7.1, §9.1).

A STYLE is read by its ORGANS, not its skin. 18 organs (+ the 3D option organ), each with 4-12 GENES measured in the
reference films (every gene cites "<ref key> mm:ss"). A GENOME = one primary gene per organ (+ secondary "mode" genes
where the organ allows them). This module is DATA + pure checks (stdlib only, Python 3.9): no rendering, no model calls.

    from lookreg import grammar as gr
    gr.GENES["stage"]["A1"]            -> gene dict {id, name, organ, path, cost, tags, fits, avoid, refs, recipe, impl, src}
    gr.check(genome, ctx)              -> {"ok": bool, "requires": [...], "forbids": [...], "loud": n}
    gr.prefer_score(genome)            -> soft PREFERS + recombination bonus (§6.3-6.4)
    gr.REF_FP / gr.PRESET_FP           -> atlas fingerprints (references + shipped presets, §9.1)
    gr.device_menu(genome)             -> the director's sentence-type -> renderer table with quotas (§7.1)

Genome shape: {organ: {"p": gene_id, "s": [secondary ids]}}; "-" = organ not used. The vignette rides as a secondary
of texture (V0-V4), other-voice captions (OV1-OV4) and keyword_2x (KW) as secondaries of captions.
"""
from __future__ import annotations

VERSION = "3.0-grammar"

# organ key -> (letter, label, T0 weight, max secondaries). Weights = "what identifies a reference at a glance" (§9.3).
ORGANS = {
    "stage":     ("A", "stage", 12, 2),
    "objects":   ("B", "objects", 9, 1),
    "joint":     ("F", "joints", 9, 2),
    "build":     ("D", "text builds", 8, 2),
    "colour":    ("H", "colour logic", 8, 0),
    "captions":  ("E", "captions (bottom-locked)", 7, 2),
    "motion":    ("G", "motion character", 7, 1),
    "type":      ("C", "type architecture", 6, 0),
    "layout":    ("S", "layout", 5, 0),
    "texture":   ("I", "texture / optics + vignette", 5, 1),
    "container": ("J", "containers", 5, 2),
    "structure": ("K", "structure devices", 5, 0),
    "map":       ("N", "map skin", 4, 0),
    "info":      ("M", "information devices", 3, 1),
    "hook":      ("L", "hook recipe", 2, 0),
    "sound":     ("O", "sound signature", 2, 1),
    "pacing":    ("P", "pacing curve", 2, 0),
    "frame":     ("R", "frame format", 1, 0),
}
OPTION_ORGANS = {"threed": ("Q", "3D option (only when the job's 3D switch is on)", 0, 0)}
WEIGHTS = {o: v[2] for o, v in ORGANS.items()}
assert sum(WEIGHTS.values()) == 100
ORDER = tuple(ORGANS)
LETTER = {v[0]: o for o, v in {**ORGANS, **OPTION_ORGANS}.items()}

# render cost classes (§4): $ = ASS/FF only (CPU, ~free) · $$ light KIT · $$$ heavy KIT · 3D = option
COST = {"$": 0, "$$": 1, "$$$": 2, "3D": 3}
TONES = ("tragedy", "menace", "irony", "wonder", "scandal", "triumph")
ROLE_SOURCES = ("MATERIALS", "LIGHT", "GLYPH", "SPINE", "PLAYERS", "ROLES", "EVIDENCE", "SOUND", "TONE", "HOOK")

GENES: dict = {o: {} for o in list(ORGANS) + list(OPTION_ORGANS)}


def _organ_of(gid: str) -> str:
    if gid.startswith("OV") or gid == "KW":
        return "captions"
    if gid[0] == "V" and gid[1:].isdigit():
        return "texture"
    return LETTER[gid[0]]


def _table(block: str, organ: str = "") -> None:
    """Rows 'id|name|path|cost|tags|fits|avoid|refs|recipe|impl' -> GENES. refs = '; '-separated '<key> mm:ss'."""
    for line in block.strip().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        f = [x.strip() for x in line.split("|")]
        f += [""] * (10 - len(f))
        gid, name, path, cost, tags, fits, avoid, refs, recipe, impl = f[:10]
        o = organ or _organ_of(gid)
        rl = [r.strip() for r in refs.split(";") if r.strip()]
        GENES[o][gid] = {
            "id": gid, "name": name, "organ": o, "path": path, "cost": cost or "$",
            "tags": set(tags.split()), "fits": set(fits.split()), "avoid": set(avoid.split()),
            "refs": rl, "src": sorted({r.split()[0] for r in rl if "_" in r.split()[0]}),
            "recipe": recipe, "impl": impl, "status": "measured",
        }


def gene(gid: str) -> dict:
    if not gid or gid == "-":
        return {}
    return GENES.get(_organ_of(gid), {}).get(gid, {})


def label(gid: str) -> str:
    g = gene(gid)
    return f"{gid} {g['name']}" if g else str(gid)


# ── 4.A STAGE — where designed pictures live (A-R1: a stage is a space with a camera grammar, not a background) ──────
_table("""
A1|hub_plate|FF+KIT|$|plate glass designed dark|science geo tech money disaster sea|-|y15_smooth_insane 00:09.6; y15_smooth_insane 00:26.7|one flat plate colour over the central ~50 %, elliptical vignette to near-black corners (-84 %), every world fades THROUGH it, 3D skies take the plate colour, grain 0.4-0.8 + sparse dust; camera = fade through|
A2|desk|KIT|$$|paper designed light material|money politics history crime spy geo|-|y11_inspo 00:30.5; y15_smooth_insane 06:43; y10_inspo 00:18.1|one material surface top-down, mottling +-4-6 % L (200-600 px blotches), no vignette, texture never animates; objects with 4-8 px under-shadow, 0.4-2.5 deg off-square; linear drift ~0.7 %/s|vox:paper_desk
A3|void|KIT|$$|dark designed abstract layer|science tech mystery spy crime|-|y10_inspo 02:00.3; y10_inspo 02:30.7; y13_insane 00:57|infinite dark stage, ONE emissive object, floor reflection, centre spotlight; dolly to the one object; for abstract/system sentences|ground:void_black
A4|drawn_world|KIT|$$$|designed drawn dark|science culture mystery|tragedy|y02_2d_style 00:00; y02_2d_style 03:06|flat vector world, no outlines, 2-4 tone planes per object, offset two-band rim light, one lamp pool per scene, dark share ~0.7|
A5|map_board|KIT|$$|map designed|geo war politics money history sea|-|y04_branded 00:19.7; y12_insane 00:00|one map IS the stage for most of the film; the camera travels to the next place; other materials appear ON the map|terra
A6|footage_first|ASS/FF|$|footage|history war crime spy politics culture disaster sport|-|t6_skyvirtue 00:01; t8_b3neditsz 00:01; y05_intro_30fps 00:00|real footage full-bleed carries the film; designed elements are text and small overlays only|documentary
A7|cutout_plate|KIT|$$|designed cutout light material|history biography culture crime|-|t3_4nes_intro 00:00; t4_bradyfilms 00:00|textured plate (plaster, fog, concrete) + real photo cut-outs in a depth sandwich on ONE virtual camera|photofx:cutout
A8|ui_stage|KIT|$$|glass designed light|tech money science|tragedy|t7_thednyx 00:00|flat two-colour stage (one light, one dark, flipped once inside a pull-back), rounded containers r ~0.22 H, ambient shadow 0 3px 45px rgba(20,20,40,.10)|
A9|lit_page|KIT|$$|paper designed light|science politics tech history|-|y13_insane 12:40; t2_attention_b 00:08.2|white/paper page LIT by a strong vignette (corners ~19 % of centre), faint dot grid, ink type|
A10|screen_room|KIT/FF|$$|screen designed dark layer|history spy crime politics culture|-|y15_smooth_insane 09:29.7; y06_matchcuts_3d 00:35|material lives inside a period screen standing in a room (bezel, glass curve, scanlines ~3 px, roll bar)|fx:crt
A11|board_wall|KIT|$$|wall designed material|crime spy mystery politics|-|y07_storytelling 01:07.3; y13_insane body §8f|a wall of pinned items, string, notes; live footage frames can be pinned (scale 0.45, -3 deg)|vox:cork_board
""", "stage")

# ── 4.B OBJECTS — what facts are made of (B-R1: the family takes its form from CONCEPT.PLAYERS + MATERIALS) ──────────
_table("""
B1|paper_objects|KIT|$$|recurring paper|money politics history crime spy|-|y11_inspo 00:04.5; y11_inspo 01:52.6|cards/slips/letters with fibre + under-shadow, persistent across cuts, returning in NEW STATES|vox:paper
B2|glow_tokens|KIT|$$|recurring glow dark|money geo politics tech|tragedy|y12_insane 09:18; y12_insane 11:22|9-gon/octagon tokens, 3 px white keyline, gradient fill + glyph, white caps tag 15 px; notched money plaques (debit pink / credit mint)|
B3|neon_badges|KIT|$$|glow glow_all dark|tech science money|tragedy|y13_insane 00:57; y13_insane 01:03.5|disc + ring + white line icon + ~30 px glow, pop 3 f at 80 %, later GATHER into a row (the summary reuses the badges)|
B4|prints|KIT|$$|paper archive|history war culture biography|-|y06_matchcuts_3d 05:46.3|photo prints, 3 px border + white matte on grey paper, 2-4 f frame-slip entry, +0.8 %/s push|photofx:print
B5|cutouts|KIT|$$|cutout|biography crime history culture politics|-|t3_4nes_intro 00:01; t4_bradyfilms 00:03|real photo cut-outs, one light, contact shadow or floating; NEVER on B&W/old photos (Robin)|removebg
B6|ui_cards|KIT|$$|recurring glass|tech money science|tragedy|t7_thednyx 00:00.9|rounded containers that MORPH (fill lerp linear, W/H/radius easeInOutCubic, children blur out 4->12 px)|
B7|chips|KIT|$$|recurring light|tech culture science politics|tragedy|y09_3d_footage 01:03|white rounded chips with the key phrase coloured, hero chip + 10-15 defocused duplicates = typographic depth field|
B8|instruments|KIT|$$|instrument|sea science war tech disaster spy|-|y10_inspo 00:13.5; y10_inspo 00:10.3; y07_storytelling 01:08.3|diegetic devices: 7-segment counter with reflection, gauge line, LED dot-matrix glyphs, meters|
B9|primitives|KIT|$$$|comic drawn|science culture|tragedy menace|y02_2d_style 00:49|one flat primitive + one glowing eye; emotion = eye colour/shape|
B10|type_objects|KIT|$$|typeobj|history war mystery culture|-|y06_matchcuts_3d 00:07.7; y10_inspo 02:58.4|words as physical things: word cards fading from black, extruded stone/marble titles in the world|
""", "objects")

# ── 4.C TYPE ARCHITECTURE — how many faces, and who speaks in which ────────────────────────────────────────────────
_table("""
C1|one_family_many_builds|ASS|$|onefamily|tech money geo science|-|y04_branded 00:00; y04_branded 02:00.7; y13_insane 00:19.6|ONE family (2-3 weights) for every word; variety from 5-8 different BUILDS|
C2|voices_by_job|ASS|$|multifamily|history crime spy politics money|-|y11_inspo 00:04.5; y11_inspo 01:37.0; y15_smooth_insane 01:44|2-3 families each with ONE job (fact = condensed, document = mono caps tracked 0.18-0.35 em and smaller, human = serif italic)|
C3|speaker_or_world_coded|ASS|$|multifamily|tech science spy|-|y02_2d_style 00:49; y09_3d_footage 00:00|families split by speaker (machine vs human) or by WORLD; never both in one shot|
C4|per_beat_faces|ASS|$|multifamily|culture politics money|-|y05_intro_30fps 00:05.9; y05_intro_30fps 00:09.1|two families (grotesque + serif), a different weight/width/case per beat, exactly ONE italic keyword per card|
""", "type")

# ── 4.D TEXT BUILD GRAMMAR — 1 primary (the film's "brand" build) + up to 2 role builds (numbers, verdicts, quotes) ───
_table("""
D1|flicker_on|ASS|$|build|geo politics money history|-|y04_branded 00:00.2; y04_branded 02:33.4|glyphs switch on in RANDOM order, each 10->90 % in 5-9 f ease-in, starts shuffled over 0.5-0.8 s; exit together linear 30 f|
D2|type_hard|ASS|$|build|history crime spy geo war|-|y04_branded 00:19.7; t3_4nes_intro 00:02.3|1 char per frame (or 13 cps), hard per letter, no cursor; a dot pops 3-4 f before a map label types|text:typewriter
D3|decode|ASS/KIT|$|build|tech spy science|tragedy|y10_inspo 00:30.2; y13_insane 00:19.1|glyphs scramble through random A-Z/0-9 every 3 f, lock left->right; the unit grows 1 letter / 3 f|text:terminal
D4|rise_unblur|ASS|$|build|tech culture money science|-|t7_thednyx 00:01.2; y05_intro_30fps 00:00.1|each word starts ~0.25-0.5 line below at 40-85 % size/opacity, blurred 4-8 px, settles in 3-4 f easeOutCubic|text:condensed_label
D5|opacity_stagger|ASS|$|build|history politics science disaster|-|y10_inspo 00:25.2; y15_smooth_insane 03:10.7|opacity only, line by line (6-20 f each, staggered), or HARD-ON line by line 11-12 f apart|text:editorial_line
D6|defocus_resolve|ASS/KIT|$|build|history culture biography mystery|-|t4_bradyfilms 00:00.2; y13_insane 00:24.9|text materialises out of blur (sharpness x5 over 8-10 f) + opacity, often in WORLD space riding the camera|text:focus_pull
D7|tracking_in|KIT|$$|build|tech money science|-|y13_insane 00:19.6|typewriter where each char lands from wide tracking; line done 0.2 s before the voice ends|text:tracking_title
D8|stamp_drop|ASS/KIT|$|role_verdict|crime politics money history|-|y11_inspo 01:43.5; y09_3d_footage D15|scale 1.1-1.3 -> 1.0 in 4-6 f, shadow tightens, + thump; verdicts land AFTER the word|objects:stamp_word
D9|telex|ASS|$|role_quote|politics spy history war|-|y15_smooth_insane 01:44|word-by-word ~20 words/s, the newest 1-2 tokens BOLD + brighter, then relax|text:dateline
D10|roll_count|ASS/KIT|$|role_number|money sport science tech geo|-|y04_branded body §7; y10_inspo 00:13.5|odometer roll 0.25-0.3 s with motion blur / linear count-up 0.5-0.9 s with per-digit smear / 7-seg|text:giant_number
D11|marker_behind|KIT|$$|role_quote build|politics money culture|tragedy|y05_intro_30fps 02:49; t5_marvixmotion 00:07; t2_attention_b FAST §9c|a flat bar wipes L->R BEHIND real text (line height x1.1), expo-out 50 % by f+3 or quart-out 1.2-1.5 s/line|text:highlighter
D12|slit_open|KIT|$|build|science culture tech mystery|-|y02_2d_style body S2; y13_insane 02:00.9|a hairline grows into a band (8-24 f), the word sits in it; or a band grows word by word|
""", "build")

# ── 4.E CAPTIONS — narrator track, BOTTOM BAND LOCKED (L13); OV = other-voice system; KW = keyword_2x modifier ─────────
_table("""
E1|sentence_line|ASS|$|calm|history politics science geo money|-|y12_insane 01:41.2; y15_smooth_insane smooth §12|one calm phrase line (<= 48 chars, balanced 2-line wrap), hard swap at phrase onsets, neutral humanist/geometric medium, soft or hard 2-3 px shadow; no per-word pop|captions:line
E2|duo_stress|ASS|$|loudcap|culture crime politics|-|t1_attention_a 00:05.2; t1_attention_a 00:36.2|1-3-word pages; soft words in serif italic, ONE stress word per page in bold grotesk on the same baseline; words switch on at their final x|
E3|shadow_page|ASS|$|loudcap|sport culture crime|tragedy|t2_attention_b 00:08|heavy grotesk ITALIC ~46 px, white + hard black shadow (+4.5,+4.5) blur 1.5, page appears whole|
E4|justified_block|ASS|$|narrow|culture history mystery|-|t6_skyvirtue 00:09.7; t6_skyvirtue 00:19.4|2-3 force-justified lines (<= 13 chars/line, first line short), typed 30-35 chars/s at FINAL positions, fade (1-p)^1.6 over 11 f; huge rounded narrow face|
E5|difference_accumulate|FF+ASS|$|blend|culture tech mystery|-|t8_b3neditsz 00:01; t8_b3neditsz 00:06.9|caps grotesk +0.036 em, words accumulate on the ACOUSTIC onset, line re-centres, blend = exclusion; strobe-out after a cut; mid-grey guard -> white + 2 px shadow|
E6|karaoke_preview|ASS|$|calm|science history tech|-|t2_attention_b 00:08.2; t2_attention_b 00:55.7|the whole line appears grey and blurred ~2.5 px, each word snaps sharp/full on its phoneme|
OV1|pale_lemon|ASS|$|ov|history war politics|-|y01_doc_editing 00:41.6|other voices: pale lemon #FEF97E bold-italic humanist + soft shadow|
OV2|chartreuse|ASS|$|ov|politics money geo|-|y12_insane 01:41.8|other voices: chartreuse #D4CF18 geometric medium + hard shadow|
OV3|amber_typewriter|ASS|$|ov|crime spy mystery|-|y07_storytelling body §5b|other voices: amber #F7BC0D typewriter bold|
OV4|yellow_line|ASS|$|ov|history science culture|-|y03_fern 04:55.4|other voices: yellow #DEDA2A geometric medium, one line <= 650 px, baseline at 89 % H|
KW|keyword_2x|ASS|$|mod|culture tech money|tragedy|t8_b3neditsz 00:27.6|one pivot word per 15-20 s at 1.9-2.0x on the shared baseline|
""", "captions")

# ── 4.F JOINTS — 1 primary + <= 2 punctuation joints with placement laws (no whoosh on a plain cut, L11) ─────────────
_table("""
F1|hardcut_purist|FF|$|cut|history war politics geo money crime|-|y12_insane story §11; y04_branded 06:02.6; y04_branded 06:23.7|>= 85 % hard cuts; motion lives INSIDE the graphics; a reveal = the cut with labels pre-placed; specials ~1 per 3 min at hinges|default
F2|hub_dip|FF|$|dip soft|science geo sea disaster|-|y15_smooth_insane 00:09.6; y15_smooth_insane 00:16.8; y15_smooth_insane 04:51.8|V-dip through the hub plate (out ~1.0 luma/f to ~19, in ~1.25/f), bottom 0.11 s before the next sentence; ~1 s linear dissolves; hard cuts only inside a fixed container; SILENT|fx:dip_black
F3|one_camera|KIT|$$|camera|tech money culture biography|-|t4_bradyfilms 00:02; t7_thednyx 00:01.5|no cuts: tilt-reveals, whip-pans with plate cross-fade, push-in whips; swaps at peak speed under blur; tails overlap|fx:whip_blur
F4|morph|KIT|$$|morph|tech science culture|-|y02_2d_style 00:49; t7_thednyx 00:00.9; y15_smooth_insane 01:34.6|the object becomes the next object (shape morph 8 f; a hero object persists while the world around it changes)|
F5|blur_cut|FF|$|flash|science tech mystery|-|y13_insane 00:10.6; y13_insane 00:15.5; y13_insane 01:34.1|section change: outgoing sharpness collapses 20-100x over 4-6 f, cut, incoming resolves; turns get a 6-12 f light-leak/colour flash + low hit|
F6|layer_tear|FF|$|tear|history war culture|-|y06_matchcuts_3d 00:26.4; y06_matchcuts_3d 00:37.0; y06_matchcuts_3d 00:46.6|an 8-f tape tear ONLY when the presentation layer changes (into/out of a screen or void); 3D<->archive inside a sentence = hard cut|
F7|burn_at_paragraph|FF|$|burn|history war disaster|-|y01_doc_editing 00:26.4; y01_doc_editing 01:20.1; y01_doc_editing 00:56.2|film burn 8-11 f peaking ON a sentence-final word between paragraphs/eras; 1-f exposure flash into archive; data builds out of black|fx:leak_burst
F8|punctuation_frames|FF|$|flash|culture crime sport|tragedy|t1_attention_a 00:05.2; t2_attention_b FAST §7|80-92 % hard cuts + 1-8 f punctuation on idea turns (white burn, negative, breath frame holding the caption, row-smear whip)|fx:flash_white
F9|push_through|KIT|$$|push|history science mystery sea|-|y10_inspo 00:38.0; y10_inspo 02:54.6; y03_fern 00:33.4|the camera enters a photo / eye / porthole / slit and the next world is inside (6 f push + 2 f dissolve; iris 22->97 % in 5 f)|fx:zoom_through
F10|beat_split|FF|$|music_led|culture sport|tragedy|t8_b3neditsz 00:50.9; t8_b3neditsz 00:54.6|music-beat montages only: outgoing in a left 47 % panel 3 f, incoming right 3 f, 109 px black gap, stepped|
F11|occluder_pass|FF/KIT|$|occluder|tech culture money|-|t5_marvixmotion 00:13.7; t8_b3neditsz 00:49.8|a blurred foreground strip cut from the NEXT scene sweeps the frame (~111 px/f, full cover 5 f) and hides the cut|
""", "joint")

# ── 4.G MOTION CHARACTER ─────────────────────────────────────────────────────────────────────────────────────────────
_table("""
G1|smooth_always|KIT|$|smooth|science sea geo disaster|-|y15_smooth_insane 00:16.8; y15_smooth_insane 00:44.0|every designed shot moves (eased), the move runs into and out of each fade; long whips 2.75-3.0 s on bezier(0.5,0,0.4,1) WITH 180-deg blur|
G2|stepped_mode|FF|$|stepped|culture money politics|-|y05_intro_30fps 00:00.1; y05_intro_30fps 01:20.9; y05_intro_30fps 02:49|12 fps posterize on the WHOLE composite of hook, teaser, proof cards only; max 18 % of runtime; on/off at hard cuts|
G3|stepped_graphics|KIT|$|stepped|culture crime money|-|t1_attention_a FAST law 8; y11_inspo body §8|designed elements animate at 7.5-12 fps over native-rate footage; elements LAND in 1 frame, 2-6 f apart|
G4|physical_pop|KIT|$|pop|science culture tech|tragedy|y02_2d_style 00:00; y09_3d_footage 00:29.5|entries 3-10 f with ONE 3-8 % overshoot, squash on landing; props leave WITH the next camera move|
G5|drift_and_swap|KIT|$|drift|money politics history geo|-|y11_inspo 00:04.5; y11_inspo 00:30.5|every graphic shot drifts linearly 0.4-1.3 %/s; changes are 1-frame STATE SWAPS; one big bell-curve move per section (2.0x in 44 f)|push:smooth_drift
G6|expo_physics|KIT|$|expo|tech biography culture crime|-|t3_4nes_intro 00:00; t4_bradyfilms 00:07.6|easeOutExpo entrances (step ratio 0.80-0.85 per 1/18 s), easeInExpo exits, S-curve camera with the velocity peak ON the transition, parallax 1.0-1.3x|
G7|cadence_mix|FF|$|cadence|history war culture|-|y06_matchcuts_3d body §7.2; y09_3d_footage D21|deliberate frame-rate texture: 25-in-30, archive stills pushed on twos, smooth footage beside them|
""", "motion")

# ── 4.H COLOUR LOGIC — a RULE that assigns colour, not a palette ─────────────────────────────────────────────────────
_table("""
H1|semantic_roles|ASS|$|roles|politics war geo money|-|y04_branded 00:14.4; y09_3d_footage body §9|3-5 roles (us / them / signal / insider / gain); renderers read the ROLE, never a hex; on a contrast word the group dims and 1-2 members turn the insider colour|
H2|moving_accent|ASS|$|accent_move|money politics crime|-|y11_inspo 00:04.5; y11_inspo 00:30.5|ONE accent marks the current subject and MOVES to the next; the old subject greys to ~50 %|
H3|accent_per_idea|ASS|$|accent_card|culture tech money|tragedy|y05_intro_30fps 00:12.1; y05_intro_30fps 00:16.1; y05_intro_30fps 01:28.8|each card owns one saturated accent that appears nowhere else in that shot; it changes per card|
H4|hue_escalation|ASS|$|escalate|crime disaster|-|y02_2d_style 06:52; y02_2d_style 13:45; y02_2d_style 19:19|hue = story state; the transgression hue's pixel share rises with the plot (6 -> 20 -> 32 %); a palette flip on the same layout = a moral flip|
H5|strand_light|FF|$|strands|crime spy history|-|y07_storytelling 22:49; y07_storytelling 23:39|every story strand/location owns one light (red practical, navy night, candle amber, B&W memory)|
H6|grade_by_mode|FF|$|modes|science mystery history tech|-|y10_inspo 00:18.1; y10_inspo 02:56.3|4-7 named modes with fixed temperature + luminance; every mode cut jumps both; the brightest frame is used once for the thesis|
H7|lowkey_one_accent|FF|$|lowkey|history war crime biography|-|y03_fern 00:36; t4_bradyfilms 00:00|low-key lifted floor, own material desaturated 0.19-0.27, real archive keeps its colour, one accent per frame|fx:grades (documentary)
H8|graphics_carry_colour|FF|$|graphic_colour|history war politics|-|y01_doc_editing 00:33.7; y01_doc_editing 02:13.4|dark film, footage left as delivered; the only saturation comes from maps/charts|
H9|hub_shared|FF|$|hub|science geo sea|-|y15_smooth_insane 00:09.6; y15_smooth_insane 01:56.6|every family graded to share the hub hue; one hot accent|
H10|luminance_arc|FF|$|arc|culture sport history|-|t8_b3neditsz §6; y06_matchcuts_3d story §9|chapters alternate bright/dark as contrast beats; the cold open graded hotter (+5..+10 R-B)|
""", "colour")

# ── 4.I TEXTURE / OPTICS (+ the vignette policy V0-V4 as the texture organ's secondary) ──────────────────────────────
_table("""
I0|clean|FF|$|clean|tech money science|-|t7_thednyx 00:00; y11_inspo 00:30.5|no grain, no gradient, no vignette — polish from easing and blur only|default
I1|print_screen_global|FF|$|global_loud print|culture history biography|-|t4_bradyfilms 00:07.7|45-deg dot screen 9 px, overlay ~10 % OVER EVERYTHING incl. text, + static weave sigma 1.5|
I2|print_screen_plates|FF|$|print|history biography culture|-|t3_4nes_intro 00:05|halftone 3.4 px at 35 deg on cut-outs and hero figures only + light moving grain|texture:halftone
I3|led_mesh|FF|$|global_loud screen_tex|tech science|tragedy|y13_insane 00:50.0|screen-door mesh ~6.8 px over graphics + archive, 1-2 px chroma fringe on white type, grain + faint weave|
I4|source_textures|FF|$|source|history war politics crime|-|y01_doc_editing 00:50.6; y04_branded intro §6|texture by SOURCE: scanlines ~3 px only on TV/phone material, grain on archive, 0 on vector|finish:gate_weave_light
I5|streak_under_text|FF|$|streak|culture mystery|-|t6_skyvirtue §4|vertical streaks 3-8 px, +-1-2 % luma, static per shot, re-seeded per shot, under the text|
I6|paper_fibre|FF|$|paper_tex|history crime spy politics|-|y06_matchcuts_3d 05:41.4|mono grain sigma ~2.8, folds, dust — on printed matter only|texture:paper
I7|dot_matrix|FF|$|global_loud screen_tex|tech crime spy|tragedy|y07_storytelling 00:07.0; y07_storytelling 01:08.3|every overlay built from LED dots + bloom + slight RGB fringe|
V0|vig_none|FF|$|vig|-|-|y11_inspo body|no vignette|default
V1|vig_constant|FF|$|vig|-|-|y06_matchcuts_3d intro §8|constant -55 % corners on everything|finish:vignette_heavy
V2|vig_oval|FF|$|vig|-|-|y14_channel_views body §6h|oval, corners 0.36 of centre on every still|finish:vignette_soft
V3|vig_flag|FF|$|vig|-|-|y07_storytelling §7|only as a flag for hidden-camera material|
V4|vig_litpage|FF|$|vig|-|-|y13_insane 12:40|lit page, corners ~19 %|
""", "texture")

# ── 4.J CONTAINERS — how real sources are presented (1 default + per-source-type overrides) ──────────────────────────
_table("""
J1|full_bleed|FF|$|full|history war culture disaster|-|y05_intro_30fps body §8; y11_inspo §7|real footage full frame, delivered colours, no frame|default
J2|rounded_gate|FF|$|gate|history biography culture|-|y14_channel_views body §6b|4:3 rounded film gate (1272x963 @1080, r 55-75 px, inner vignette, black surround) = "this is an archive item"; label under the image|frame:film_gate
J3|card_on_plate|KIT|$$|card plate|science geo tech|-|y15_smooth_insane 04:51.8|archive in a floating rounded card (97 % H, r ~14 px) on the hub plate; hard cuts happen INSIDE the card|
J4|period_screen|FF|$|screen|history spy politics culture|-|y06_matchcuts_3d 00:35; y15_smooth_insane 09:29.7; t1_attention_a FAST M5|archive/soundbites play on a period TV/CRT (screen black 2 f + static on entry; returns = punch-ins 1.15-1.5x)|fx:crt
J5|print_on_paper|KIT|$|print paper|history war biography|-|y06_matchcuts_3d 05:46.3|still as a print, 3 px border + white matte on grey paper|photofx:print
J6|era_by_year|FF|$|era|history war politics|-|y01_doc_editing body D7|container from the clip's year: B&W film gate / 1990s projected slide / clean modern + tiny credit|treatment:duotone_era
J7|filmed_screen|FF|$|filmed|tech politics money crime|-|y01_doc_editing 00:50.6; y08_best_intros 02:38.2|web pages/searches as a FILMED monitor (sub-pixel grid, moire, tilt 8-12 deg, defocus falloff)|headlines
J8|pinned_frame|KIT|$$|pinned|crime spy politics money|-|y13_insane §8f; y11_inspo 01:26.0|footage frames pinned to a board/desk (scale 0.45, -3 deg) so a clip and a concept share one space|vox:pin
J9|text_window|FF|$|window title_only|culture mystery|-|y14_channel_views 01:53.5|(title device) one question line whose letters are filled with the moving footage, the rest crushed to ~3 %|
""", "container")

# ── 4.K STRUCTURE DEVICES — chapters, progress, the SPINE (returns in new states) ────────────────────────────────────
_table("""
K1|crawl_card|ASS/KIT|$|chapter_print|history war culture|-|y06_matchcuts_3d 05:41.4; y06_matchcuts_3d 14:27.1|printed chapter page: rules 3 px, CHAPTER N kicker, title cap ~250 px sliding LEFT linearly (31-42 px/s)|
K2|object_navigator|KIT|$$|navigator|history science culture war|-|y03_fern 00:11.4; y03_fern 02:34|N miniatures on pedestals per title; the next one LIGHTS UP (3-6 f + clunk) and the chapter starts from its close-up|
K3|act_clock|ASS/KIT|$|clock|crime disaster spy war|-|y07_storytelling 05:51.2; y07_storytelling 08:27.3; y07_storytelling 11:56.0|the same clock lockup every time on a DIFFERENT carrier; the unit shrinks as gaps shrink|
K4|world_badge|KIT|$$|badge|sport sea science geo|-|y08_best_intros 00:36.6; y08_best_intros 04:58.7|a counter badge IN the plate (tilted -6 deg, world-locked, reflection), flipping state (day/night, round, leg)|
K5|rule_cards|KIT|$$|cards|money politics geo|-|y11_inspo 01:34.6; y11_inspo 02:03|face-down rule cards flip (0.30 s) + a serif question card; verdict STAMPS turn the accent colour on the verdict word|
K6|metaphor_plate|ASS/KIT|$|plate_title|politics money geo spy|-|y12_insane 08:27.8|2-4-word title, wide-tracked (~0.45 em) caps, words fade one by one over a MOVING metaphor plate|
K7|act_break|ASS|$|actbreak|history crime disaster biography|-|y14_channel_views 08:02.3; y14_channel_views 26:30|~10 s with no voice: fade to black, a plate with the 2-line act title, music swells +12 dB only here; 2-3 per film|
K8|world_title|KIT|$$$|worldtitle|history mystery science|-|y10_inspo 02:58.4|the chapter title built IN the world (giant extruded serif behind trees, revealed by a crane)|
K9|date_flicker|ASS|$|date|history war politics geo|-|y04_branded 00:00; y04_branded 02:33.4|date card flush-left lower third (x 19 % W, centre 65 % H), month + year 1.6x, built with D1|chapters:year_cards
K10|list_burn|FF|$|list|science tech culture|-|y13_insane 02:58.0|the next chapters as a list card revealed by a full-colour flash + burn-through|
""", "structure")

# ── 4.L HOOK RECIPES (first 10-40 s; from CONCEPT.HOOK FACT + the evidence inventory) ────────────────────────────────
_table("""
L1|life_flash|FF|$|flash_hook|biography culture crime sport|-|t1_attention_a 00:00; t2_attention_b 00:00|24-31 images of 1-7 f under ONE sentence, then flat-fast|
L2|stutter_ladder|FF|$|ladder|war history disaster mystery|-|y03_fern 00:05.7; y03_fern 00:11.4|N x 4-f flicker of the chapter subjects in near-silence, 2-f black, accelerating ladder 18-14-12-11-9-8-9-9-6-8 f to the biggest bang|
L3|roll_call_map|KIT|$$|places|geo money politics war|-|y05_intro_30fps 00:00; y11_inspo 00:00|2-7 named places in 3.4-4.4 s (10-12 f each or 1.2-1.5 s with labels), then the stake number|
L4|spectacle_verdict|FF|$|spectacle|sea disaster sport science war|-|y08_best_intros 00:16.8; y08_best_intros 00:36.6|one spectacle oner -> blunt verdict -> 1.2 s dead silence -> twist -> verb montage (one shot per promise)|
L5|proof_first|FF|$|proof|crime politics spy history|-|y14_channel_views 00:01; y14_channel_views 00:56|place named in the first seconds, real evidence in long holds, a frozen evidence plate after a fast burst|
L6|scene_system|KIT|$$|scene|science history mystery tech|-|y10_inspo 00:00; y10_inspo 00:38|SCENE (character, present tense) <-> SYSTEM (facts as objects) alternating every 20-40 s|
L7|dossier_reveal|KIT|$$|dossier|biography crime spy culture|-|t3_4nes_intro 00:00; t5_marvixmotion 00:00|2.5D prop -> subject cut-out -> name typed -> hero number behind the head|
L8|thesis_oner|KIT|$$|oner|tech money science geo|-|y13_insane 00:00; y13_insane 00:10.6|the thesis told on ONE designed 10 s oner (isolate grade, fills, objects dropped in, eased push)|
""", "hook")

# ── 4.M INFORMATION DEVICES — numbers, data, documents (1 family per look; M-R1: numbers mostly stay in the VOICE) ──
_table("""
M1|staged_chart|KIT|$$|chart_black|history war politics money|-|y01_doc_editing 00:33.7; y01_doc_editing 02:37.7|cut to black -> panel builds out of black; bars rise L->R (~1 f/bar); OTHERS DIM in 2-4 f ON the superlative; source line; static camera|creative:bar_chart
M2|desk_chart|KIT|$$|chart_paper|money politics geo|-|y11_inspo 00:30.5; y11_inspo 00:55.0|charts as paper cards on the desk: bar grow 24-30 f, line draw-on at constant speed, unit grid staggered 4 f, the accent marks the subject|
M3|outline_stat|ASS/KIT|$|outline glow|politics money geo|tragedy|y12_insane 01:55.9|heavy condensed outline numerals (3-4 px rough stroke + glow, interior dark), word-stepped, lagging 2-13 f|
M4|horizon_counter|FF|$|horizon|history war geo disaster|-|y01_doc_editing 01:45.9|figure baseline ON the horizon of a wide shot, 80-85 % opacity, header colour from sky luminance|
M5|number_behind|KIT|$$|behind|biography crime culture|-|t3_4nes_intro 00:04.7; t3_4nes_intro 00:06.8|hero number BEHIND the subject cut-out, lit by falloff from the head, streak-scramble lock 0.08 s before the word|
M6|stat_card|ASS/KIT|$|stat|biography history culture science|-|t4_bradyfilms 00:07.7|left-aligned number + 0.52x label on one baseline + source line, grey ink on a light plate, blur->focus in world space|
M7|instrument_counter|KIT|$$|instrument|sea science tech disaster|-|y10_inspo 00:13.5|a 7-segment/LED counter living in the scene (reflection, bloom), counts ~22/s and HOLDS|
M8|slam|FF|$|slam|culture money politics|tragedy|y05_intro_30fps 05:36.8|ultra-black wide caps across ~97 % W, plate dimmed to 58 % in one frame, static 1.8 s, +9 dB sub|
M9|keyword_box|ASS|$|box|science tech culture|-|y13_insane 01:56; y13_insane 03:00|opaque box + cream caps, centre-low (not the caption band), 5 build variants incl. a censor bar across the eyes|
M10|marked_document|FF|$|document|crime politics spy history money|-|y05_intro_30fps 02:49; y01_doc_editing 00:50.6|a REAL page: others blurred 3 px + greyed, highlighter per line, slow push 2 %/3 s, or punch-ins 1.29-1.38x per phrase|headlines
""", "info")

# ── 4.N MAP SKIN (TERRA's sticker relief and MERIDIAN's dark satellite are PRESETS; the grammar comes with the skin) ─
_table("""
N1|era_tint_satellite|KIT|$$|satellite|war history politics geo|-|y01_doc_editing 00:16.7; y01_doc_editing 02:52.5|satellite pitched 35-45 deg, tilt-shift, faint grid on land, countries luminance-tinted by allegiance, hostile-side glow on borders, domino fills 5-6 f apart|satzoom
N2|flat_two_tone|KIT|$$|vector|geo politics money war|-|y04_branded 00:19.7; y04_branded 01:41.2|pure vector, no coast stroke, dark admin lines, 45-deg hatch (60 px) for forbidden water, routes along the clause landing on the noun, pulses every 45 f, ortho camera|maps:twotone
N3|thread_web|KIT|$$|web dark|money politics spy tech|-|y12_insane 00:00|dark teal world, curled pink-white tendrils from a hub with travelling packets, labels baked into a tilted plane, tilt-shift|
N4|neon_diptych|KIT|$$|neon glow|politics geo money|tragedy|y12_insane 09:18; y12_insane 11:22|two countries rearranged SIDE BY SIDE across a glowing wall bar, restricted border as a neon bulb string, tokens + plaques on the board|maps:neon_tactical
N5|hub_relief|KIT|$$|relief plate|science geo sea disaster|-|y15_smooth_insane 00:10; y15_smooth_insane 01:08|bone relief land on the hub plate colour, a slowly rotating cloud layer, route drawn ahead of the camera, black pointer tags|terra
N6|parchment_route|KIT|$$|parchment|history war culture|-|y12_insane 05:20; y12_insane 07:22|antique map texture, red-brown route between pins, portrait tokens, serif place labels|maps:engraved_atlas
N7|isolate_inkbleed|KIT|$$|isolate|geo politics science tech|-|y13_insane 00:00.8; y13_insane 00:04|satellite oner: outside the subject desaturates (L 66->42, sat 0.47->0.22, 0.8 s), then an organic INK-BLEED fill keeps the relief|satfx
N8|photo_pin_flight|KIT|$$|pins|history war biography crime|-|y03_fern 00:36.4; y03_fern 00:59|desaturated satellite (sat ~0.18), one continuous flight, map-anchored B&W photo cards on red pins, labels fade on the name|meridian
N9|truecolour_bathy|KIT|$$|bathy|sea geo money disaster|-|y11_inspo 00:00|true-colour + bathymetry, subject land x1.6 saturation inside its border, neighbours untouched|meridian
""", "map")
_table("""
N10|relief_3d|3D|3D|3d|history geo war|-|y10_inspo 01:36.7|(3D OPTION) displaced dark relief, hovering extruded labels with ground shadows dropping in, glowing route; 2D fallback = N5|threed
""", "map")

# ── 4.O SOUND SIGNATURE (the concept's SOUND WORLD supplies the UI/card sounds inside the chosen gene) ────────────────
_table("""
O1|dead_air_doors|FF|$|doors|geo politics money crime|-|y04_branded 00:44.0; y04_branded 02:04.8; y04_branded 07:31.9|at act doors: music pulled in 0.2-0.35 s -> 0.49-0.70 s digital silence -> new cue ON the first word with a sub hit|
O2|sub_per_beat|FF|$|sub|culture money politics|-|y05_intro_30fps 00:00; y05_intro_30fps 01:20.9|hook carried by a sub boom per beat, music near-silent; a drone builds then CUTS on the reveal|
O3|cut_not_duck|FF|$|cutmusic|sea sport disaster war|-|y08_best_intros intro §1.4; y08_best_intros body §9|bed ~1.5-3 dB under the voice; music CUT 1-2 s before each new beat, re-enters on it; heartbeat silences|
O4|silent_joints|FF|$|silent|science geo sea|-|y15_smooth_insane D24|no whoosh on any joint; music breathers (3-10 s) at the biggest resets|
O5|travelling_sfx|FF|$|travel|tech biography culture|-|t3_4nes_intro 00:01.5; t7_thednyx 00:02.9|every move has a panned stereo SFX peaking at its velocity peak; mono VO + music|
O6|paper_foley|FF|$|foley|money politics history|-|y11_inspo 00:47.2|quiet master (~-25 LUFS), paper/stamp foley only, structure by the music ARRANGEMENT (bass enters at the first mechanism)|
O7|drone_markers|FF|$|drone|science mystery history|-|y10_inspo body §sound|pad/drone without drums, cue changes announced by 0.4-0.8 s near-silence, a sub drone marks one section|
O8|micro_duck_hits|FF|$|hits|crime culture spy|-|t1_attention_a FAST law 11|sparse sub hits on reveals, each after a 50-400 ms duck of -9..-16 dB; ordinary cuts silent|
""", "sound")

# ── 4.P PACING CURVE (counts EVENTS, not only cuts) ──────────────────────────────────────────────────────────────────
_table("""
P1|flat_fast|FF|$|fast|culture crime sport|tragedy|t1_attention_a 00:00; t1_attention_a 01:12|hook 24-31 images in ~3 s, then 15-18 held shots per 10 s; holds >= 1.3 s only semantic (<= 6/min)|
P2|drama_follow|FF|$|drama|history war crime politics|-|y01_doc_editing story §9|cuts/min follow the drama: cold open 22-23, conflict 24, calm 10, analysis 7|
P3|oners_and_bursts|FF|$|bursts|science tech money|-|y13_insane 00:00; y13_insane 00:48|oners >= 9.8 s next to bursts of 4 shots at 0.23-0.53 s; same proof mode never twice in a row|
P4|rising_after_hook|FF|$|rising|sea sport disaster war|-|y08_best_intros intro §1.5|cold open ~25 cuts/min, the body RISES to 28-31/min|
P5|soft_blocks|FF|$|soft|science geo sea|-|y15_smooth_insane 00:09.6; y15_smooth_insane 03:47.5|~1 soft joint per 24 s in the intro, ~1/min later; long reconstruction blocks (median 12 s)|
P6|events_not_cuts|FF|$|events|tech science culture|-|y02_2d_style 00:00; t5_marvixmotion 00:00|few cuts (median ~7.5 s) but a new micro-event every 1-2.5 s; or 2.5 events/s for 8 s then one 5-6 s move|
P7|restraint_holds|FF|$|holds|history biography crime politics|-|y14_channel_views 00:48.9; y04_branded body §13|body shots ~4.7-5.3 s, cold open 2.5-3.5 s, a 7.9 s static evidence hold right after a fast burst|
""", "pacing")

# ── 4.S LAYOUT — where designed text sits (captions are separate and bottom-locked) ──────────────────────────────────
_table("""
S1|monument_centre|ASS|$|centre|history culture disaster|-|y14_channel_views 00:01; y05_intro_30fps body D05|one label/number dead centre (x 960, y 540), on/off with the cut|
S2|editorial_left|ASS|$|left|history politics money crime|-|t4_bradyfilms 00:07.7; y04_branded 00:00|flush-left blocks at x 11-19 % W, lower-left third (block centre ~65 % H), big empty gaps|
S3|subject_relative|ASS|$|subject|biography crime culture|-|y04_branded body §7; t3_4nes_intro 00:05|text in the photo's negative space beside the face at mouth height; numbers BEHIND the head; never over a face|
S4|world_anchored|KIT|$$|world|geo war science|-|y12_insane 00:00; y14_channel_views 02:44.3; y10_inspo 01:36.7|labels printed on the map/world plane, rotated and scaled with it|
S5|hud_slots|ASS|$|hud|tech sport sea science|-|y08_best_intros 00:36.6|fixed HUD slots (corner tiles, a tilted badge in the sky) that persist across cuts|
S6|hero_quadrants|ASS|$|quadrants|science tech culture|-|y02_2d_style intro §5|one hero centred x 0.45-0.55 W, secondaries in the quadrants ~150 px from edges, tags top-left, title top centre y 140-190|
""", "layout")

# ── 4.R FRAME FORMAT (4:3 worlds are containers, J2) ─────────────────────────────────────────────────────────────────
_table("""
R1|full_169|FF|$|full|-|-|most refs|full 16:9|default
R2|picture_2to1|FF|$|bars|history war mystery sea|-|y01_doc_editing mastered 2:1; y03_fern mastered 2:1|2:1 picture for the whole film (60 px bars at 1080p); captions stay in the bottom band of the picture|fx:scope_200
R3|letterbox_maps|FF|$|maponly|geo war politics|-|y13_insane 11:42.7|letterbox ONLY for map sequences = a cinema signal|
""", "frame")

# ── 4.Q 3D (OPTION ONLY — never sampled unless the job's 3D switch is on; every gene has a 2D fallback) ──────────────
_table("""
Q1|reconstruction_world|3D|3D|3d|history war crime|-|y06_matchcuts_3d body §7.2|reconstruction world, per-set motivated key light, 25-in-30 cadence; 2D fallback: graded AI plate + parallax layers|threed
Q2|xray_asset|3D|3D|3d|science sea tech|-|y15_smooth_insane 00:22; y15_smooth_insane 02:21|one ortho X-ray asset reused 5x; 2D fallback: line drawing of a photo|threed
Q3|statuary|3D|3D|3d|history culture tech|-|y13_insane 01:00|marble/clay statuary on black with one accent; 2D fallback: cut-out on void|threed
Q4|relit_location|3D|3D|3d|history mystery science|-|y10_inspo 00:00; y10_inspo 00:38.6; y10_inspo 02:58.4|one location re-lit day/night/map; 2D fallback: same plate graded per mode|threed
Q5|render_to_evidence|3D|3D|3d|crime history war|-|y09_3d_footage 00:28.0|3D posed to a real photo, 8 f dissolve; 2D fallback: AI plate posed to the photo|threed
""", "threed")


# ═════════════════════════════════════════ genome helpers ═══════════════════════════════════════════════════════════
def prim(genome: dict, organ: str) -> str:
    v = (genome or {}).get(organ) or {}
    return (v.get("p") if isinstance(v, dict) else v) or "-"


def secs(genome: dict, organ: str) -> list:
    v = (genome or {}).get(organ) or {}
    return list(v.get("s") or []) if isinstance(v, dict) else []


def ids(genome: dict, organ: str = "") -> set:
    """Every gene id of one organ (primary + secondaries), or of the whole genome."""
    orgs = [organ] if organ else list(ORGANS) + list(OPTION_ORGANS)
    out = set()
    for o in orgs:
        out |= {x for x in [prim(genome, o)] + secs(genome, o) if x and x != "-"}
    return out


def tags(genome: dict, organ: str = "", primary_only: bool = False) -> set:
    out = set()
    for o in ([organ] if organ else list(ORGANS)):
        for x in ([prim(genome, o)] if primary_only else ids(genome, o)):
            out |= gene(x).get("tags", set())
    return out


# ═════════════════════════════════════════ 6. COUPLING RULES ════════════════════════════════════════════════════════
def _ev(ctx, k) -> int:
    e = (ctx or {}).get("evidence") or {}
    v = e.get(k, 0)
    return int(v) if isinstance(v, (int, float)) else (1 if v else 0)


_CUT_JOINTS = {"F1", "F5", "F6", "F7", "F8", "F10", "F11"}
_CUTOUT = {"B5", "A7", "L7", "M5", "I2"}

# 6.1 REQUIRES (hard): gene -> (predicate(genome, ctx) -> bool, why)
REQUIRES = {
    "F2": (lambda g, c: "A1" in ids(g, "stage") or prim(g, "colour") == "H9", "the dip goes THROUGH the hub plate (y15_smooth_insane 00:09.6)"),
    "F3": (lambda g, c: "designed" in gene(prim(g, "stage")).get("tags", ()) and prim(g, "container") not in ("J1", "-"),
           "one camera needs a designed stage for >= 70 % and footage only inside containers (t4_bradyfilms, t7_thednyx)"),
    "F6": (lambda g, c: "J4" in ids(g, "container") or ids(g, "stage") & {"A3", "A10"}, "tear = a presentation-layer change only (y06_matchcuts_3d 00:26.4)"),
    "F10": (lambda g, c: bool((c or {}).get("music_led")), "beat splits need a music-led montage section (t8_b3neditsz 00:50.9)"),
    "G2": (lambda g, c: prim(g, "joint") in _CUT_JOINTS, "stepped spans switch on/off at hard cuts (y05_intro_30fps 00:17.2)"),
    "G3": (lambda g, c: prim(g, "joint") in _CUT_JOINTS | {"F4"}, "stepped graphics live in cut-based films (t1_attention_a FAST law 8)"),
    "E5": (lambda g, c: prim(g, "stage") == "A6" or prim(g, "container") == "J1", "inversion needs footage detail (t8_b3neditsz 00:01)"),
    "E4": (lambda g, c: (c or {}).get("lang", "en") in ("en", "cs", "pl", "de"), "needs a narrow face + <= 15 chars/line (t6_skyvirtue §9); width test in the surface"),
    "E2": (lambda g, c: prim(g, "type") != "C1", "serif italic soft words + bold stress word = two families (t1_attention_a 00:05.2)"),
    "H2": (lambda g, c: bool(ids(g, "objects") & {"B1", "B2", "B7", "B6"}), "the accent needs recurring objects to move between (y11_inspo 00:30.5)"),
    "H6": (lambda g, c: len((c or {}).get("modes") or []) >= 3, ">= 3 named modes in the concept (y10_inspo 00:18.1)"),
    "K2": (lambda g, c: (c or {}).get("minutes", 12) >= 8 and (_ev(c, "photos") or "B5" in ids(g, "objects") or (c or {}).get("threed")),
           ">= 3 chapters + object miniatures (y03_fern 00:11.4)"),
    "L1": (lambda g, c: max(_ev(c, "stills"), _ev(c, "photos") * 25) >= 25, ">= 25 real stills of the subject (t1_attention_a 00:00)"),
    "L3": (lambda g, c: (c or {}).get("places_in_hook", 0) >= 2 and prim(g, "map") != "-", ">= 2 places in the hook + a map gene (y11_inspo 00:00)"),
    "I1": (lambda g, c: prim(g, "stage") != "A6" and prim(g, "container") != "J1", "global screen only when footage is < 40 % or inside containers (t4_bradyfilms)"),
    "J3": (lambda g, c: "A1" in ids(g, "stage") or prim(g, "colour") == "H9", "the card floats on the hub plate (y15_smooth_insane 04:51.8)"),
    "J8": (lambda g, c: bool(ids(g, "stage") & {"A2", "A11"}), "pinned frames need a desk or a board (y13_insane §8f)"),
    "M2": (lambda g, c: "A2" in ids(g, "stage") or "B1" in ids(g, "objects"), "charts as paper cards need the desk (y11_inspo 00:30.5)"),
    "M5": (lambda g, c: bool(ids(g) & {"B5", "A7"}), "the number sits behind a subject cut-out (t3_4nes_intro 00:04.7)"),
    "L7": (lambda g, c: bool(ids(g) & {"B5", "A7"}), "dossier reveal = prop -> subject cut-out (t3_4nes_intro 00:00)"),
    "A5": (lambda g, c: prim(g, "map") != "-", "a map board needs a map skin (y04_branded 00:19.7)"),
    "R3": (lambda g, c: prim(g, "map") != "-", "letterbox only for map sequences (y13_insane 11:42.7)"),
    "N10": (lambda g, c: bool((c or {}).get("threed")), "3D is an OPTION (Robin): only with the job's 3D switch"),
}
for _q in GENES["threed"]:
    REQUIRES[_q] = REQUIRES["N10"]

# 6.2 FORBIDS (hard): (set A, set B, why) — any gene of A together with any gene of B in one genome
FORBIDS = [
    ({"G2", "G3"}, {"F2"}, "stepped motion x hub dips / ~1 s dissolves read as broken (y05 hard-cut spans vs y15 smooth dips)"),
    ({"G1"}, {"F8"}, "1-8 f flashes break the calm of smooth-always (y15_smooth_insane D24 vs t1 FAST §7)"),
    ({"I3", "I7"}, {"A2", "A9"}, "screen materials on paper stages (L15)"),
    ({"I6"}, {"A1", "A8"}, "paper fibre on glass stages (L15)"),
    ({"I1"}, {"E5"}, "a global print screen would sit on top of the difference captions"),
    ({"H8"}, {"H6"}, "contradictory colour rules"),
    ({"H2"}, {"H3"}, "contradictory colour rules"),
    ({"C1"}, {"C3"}, "one family cannot be speaker/world coded"),
    ({"A6"}, {"F3"}, "footage-first cannot be one camera"),
    ({"G1"}, {"G2", "G3"}, "smooth-always and stepped are opposite motion characters"),
]
TRAGEDY_BANS = {"B9", "B3", "N4", "F10", "E3", "KW", "M8", "D11", "H3", "P1"}   # comic devices, candy neon, beat splits, loud pops
LOUD = {"texture": {"I1", "I3", "I7"}, "flash": {"F5", "F8"}, "stepped": {"G2", "G3"}, "glow": {"B3", "M3", "N4"}}
MODE_STAGES_NEED = ("EVIDENCE", "PAST", "MECHANISM", "TV-ERA", "SYSTEM", "SCENE", "ARCHIVE", "PRESENT", "INSIDE", "MEMORY")


def loud_layers(genome: dict) -> list:
    """The 'loud layers' a genome carries (§6.2: at most TWO)."""
    allg = ids(genome)
    return [k for k, s in LOUD.items() if allg & s]


def check(genome: dict, ctx: dict = None) -> dict:
    """All hard couplings: REQUIRES, FORBIDS, tone bans, loud layers <= 2, mode stages need a concept mode,
    no cut-outs on an archive-only (B&W/old photo) story, 3D only behind the switch, captions never 'off' unless the
    creator switched captions off, one gene per organ from that organ's table."""
    ctx = ctx or {}
    allg = ids(genome)
    req, forb = [], []
    for o in ORGANS:
        p = prim(genome, o)
        if p != "-" and p not in GENES[o]:
            forb.append(f"{o}: unknown gene {p}")
        if len(secs(genome, o)) > ORGANS[o][3]:
            forb.append(f"{o}: {len(secs(genome, o))} secondaries > {ORGANS[o][3]}")
    for gid in sorted(allg):
        r = REQUIRES.get(gid)
        if r and not r[0](genome, ctx):
            req.append(f"{gid} requires: {r[1]}")
    for a, b, why in FORBIDS:
        if allg & a and allg & b:
            forb.append(f"{'/'.join(sorted(allg & a))} x {'/'.join(sorted(allg & b))}: {why}")
    tone = str(ctx.get("tone") or "").lower()
    if tone == "tragedy":
        bad = sorted(x for x in allg if x in TRAGEDY_BANS or "tragedy" in gene(x).get("avoid", ()) or "comic" in gene(x).get("tags", ()))
        if bad:
            forb.append(f"tragedy bans {bad} (C4: no comic devices, no candy neon, no beat splits on grief)")
    for x in sorted(allg):
        av = gene(x).get("avoid", set()) - {"tragedy"}
        if tone and tone in av:
            forb.append(f"{x} avoids tone {tone}")
    ll = loud_layers(genome)
    if len(ll) > 2:
        forb.append(f"{len(ll)} loud layers {ll} > 2 (§6.2)")
    modes = [str(m).upper() for m in (ctx.get("modes") or [])]
    if secs(genome, "stage") and len(modes) < len(secs(genome, "stage")):
        req.append(f"mode stages {secs(genome, 'stage')} need a story role each in the concept modes (A-R2), got {modes}")
    if str(ctx.get("reality") or "") == "archive" and allg & _CUTOUT:
        forb.append(f"cut-outs {sorted(allg & _CUTOUT)} on an archive-only story (Robin: never on B&W/old photos)")
    if not ctx.get("threed") and (ids(genome, "threed") or "N10" in allg):
        forb.append("3D genes without the job's 3D switch (3D is an OPTION, never a default)")
    for o in ORGANS:
        if "title_only" in gene(prim(genome, o)).get("tags", ()):
            forb.append(f"{prim(genome, o)} is a title device, never the default {o} (bible 4.J)")
    if prim(genome, "captions") in ("-", "off") and not ctx.get("captions_off"):
        req.append("narrator captions are on by default (L13: bottom band); 'off' only when the creator switches them off")
    return {"ok": not req and not forb, "requires": req, "forbids": forb, "loud": ll}


# 6.3 PREFERS (soft): bundles of alternatives; partial use scores, the WHOLE bundle is penalised (never copy a bundle)
PREFERS = [
    ("y15 hub + smooth + silent", [{"A1"}, {"G1"}, {"O4"}, {"F2"}]),
    ("y11 desk + drift-and-swap + paper foley + moving accent", [{"A2"}, {"G5"}, {"O6"}, {"H2"}]),
    ("TERRA/y04 map board + one camera or purist cuts", [{"A5"}, {"F3", "F1"}, {"N2", "N5"}]),
    ("t3/t4 cut-out plate + expo physics + travelling SFX + print screen", [{"A7"}, {"G6"}, {"O5"}, {"I1", "I2"}]),
    ("t6/t8 footage-first + justified/difference captions + restraint holds", [{"A6"}, {"E4", "E5"}, {"P7"}]),
    ("y02 drawn world + morph + pops + hue escalation", [{"A4"}, {"F4"}, {"G4"}, {"H4"}]),
    ("y07 board wall + dot matrix + act clock", [{"A11"}, {"I7"}, {"K3"}]),
    ("y04/y13 one family + flicker/decode builds", [{"C1"}, {"D1", "D3"}]),
]


def source_of(gid: str) -> str:
    """The reference a gene was first measured in (its first citation) — for the recombination bonus."""
    s = gene(gid).get("refs") or []
    k = s[0].split()[0] if s else ""
    return k if "_" in k else ""


def prefer_score(genome: dict) -> dict:
    allg = ids(genome)
    score, hits = 0.0, []
    for name, bundle in PREFERS:
        k = sum(1 for alt in bundle if allg & alt)
        if k >= 2:
            score += 0.3 * (k - 1)
            hits.append(f"{name} {k}/{len(bundle)}")
        if k == len(bundle) and len(bundle) >= 3:
            score -= 1.5
    prims = [prim(genome, o) for o in ORGANS if prim(genome, o) != "-"]
    srcs = [source_of(x) for x in prims if source_of(x)]
    distinct = len(set(srcs))
    bonus = min(5, distinct)
    top = max((srcs.count(s) for s in set(srcs)), default=0)
    over = max(0, top - int(0.4 * len(prims)))
    return {"score": round(score + bonus - 3 * over, 2), "bundles": hits, "sources": distinct, "dominant": top,
            "penalty_genes": over}


# ═════════════════════════════════════════ 9.1 ATLAS FINGERPRINTS ═══════════════════════════════════════════════════
# Compact form, organs in FP_ORDER; "X+Y" = primary X + secondaries Y; "?" = unknown (left out of d0 and re-normalised);
# "-" = organ not used. Narrator captions "off" in a reference are stored as "?" (bottom captions are Robin's rule, not a
# style choice — counting them as a difference would flatter every candidate).
FP_ORDER = ("stage", "objects", "type", "build", "captions", "joint", "motion", "colour", "texture", "container",
            "structure", "hook", "map", "info", "sound", "pacing", "layout", "frame")


def fp(s: str, extra: dict = None) -> dict:
    toks = s.split()
    assert len(toks) == len(FP_ORDER), (s, len(toks))
    out = {}
    for o, t in zip(FP_ORDER, toks):
        parts = t.split("+")
        out[o] = {"p": parts[0], "s": [x for x in parts[1:] if x and x != "?"]}
    for k, v in (extra or {}).items():
        out[k] = {"p": v, "s": []}
    return out


# the 23 reference films (§9.1 table; info/sound/pacing/layout filled from the genes that cite them, frame per §4.R)
_REF_ROWS = {
    "t1_attention_a":    "A6 B4 C2 - E2 F8 G3 H7 I0 J4 - L1 -",
    "t2_attention_b":    "A6+A9 B1+B7 C2 D11 E3+E6 F8 G3 H7 I4 J1 - L1 -",
    "t3_4nes_intro":     "A7 B5 C1 D2 ? F3 G6 H7 I2 - - L7 -",
    "t4_bradyfilms":     "A7 B5 C1 D6 ? F3 G6 H7 I1 - - L7 -",
    "t5_marvixmotion":   "A7 B5+B3 C2 D4+D11 ? F3+F11 G6 H7 I0 - - L7 -",
    "t6_skyvirtue":      "A6 - C1 - E4 F1 ? H7 I5 J1 - ? -",
    "t7_thednyx":        "A8 B6 C1 D4 ? F3+F4 G6 H7 I0 J3 - ? -",
    "t8_b3neditsz":      "A6 - C1 - E5 F1+F10 G7 H10 I0 J1 - ? -",
    "y01_doc_editing":   "A5+A6 ? C2 D5 ?+OV1 F7 G5 H8 I4 J6 K9 L5 N1",
    "y02_2d_style":      "A4 B9 C3 D3+D12 ? F4 G4 H4 I0 - - ? -",
    "y03_fern":          "A3 B10 C1 D6 ?+OV4 F9 G1 H7 I0 J5 K2 L2 N8",
    "y04_branded":       "A5 B2 C1 D1 ? F1 G5 H1 I4 J1 K9 L8 N2",
    "y05_intro_30fps":   "A6 ? C4 D4 ? F1 G2 H3 I0 J7 - L3 -",
    "y06_matchcuts_3d":  "A3+A10 B4+B10 C1 D5 ? F6 G7 H10 I6+V1 J4+J5 K1 L2 -",
    "y07_storytelling":  "A6+A11 B8 C2 D2 ?+OV3 F1 ? H5 I7 - K3 ? -",
    "y08_best_intros":   "A6 B8 C2 - ? F1 ? H6 ? - K4 L4 -",
    "y09_3d_footage":    "A3+A11 B7 C3 D6 ? F9 G7 H1 I0 J5 - ? N10",
    "y10_inspo":         "A3+A2 B8+B10 C2 D3+D5 ? F9 G1 H6 I0 - K8 L6 N10",
    "y11_inspo":         "A2 B1 C2 D8+D11 ? F1 G5 H2 I0 J8 K5 L3 N9",
    "y12_insane":        "A5+A6 B2 C2 D5 ?+OV2 F1 G5 H6 I4 J3 K6 L5 N3+N4+N6",
    "y13_insane":        "A5+A3+A9 B3 C1 D7+D3 ? F5 G3 H1 I3 J8 K10 L8 N7",
    "y14_channel_views": "A6 B4 C2 D5 ? F1 G5 H6 ?+V2 J2 K7 L5 -",
    "y15_smooth_insane": "A1 B6+B8 C2 D9+D5 ? F2 G1 H9 I0 J3+J4 - ? N5",
}
_REF_INFO = {"y01_doc_editing": "M1", "y05_intro_30fps": "M10"}
_REF_FRAME = {"y01_doc_editing": "R2", "y03_fern": "R2", "y13_insane": "R1+R3"}


def _cited(ref: str, organ: str) -> list:
    """Genes of an organ that cite a reference, those first measured there first."""
    gs = [g for g in GENES[organ].values() if any(r.split()[0] == ref for r in g["refs"])]
    return [g["id"] for g in sorted(gs, key=lambda g: 0 if source_of(g["id"]) == ref else 1)]


def _ref_fp(ref: str, row: str) -> dict:
    extra = []
    for o in ("info", "sound", "pacing", "layout"):
        if o == "info" and ref in _REF_INFO:
            extra.append(_REF_INFO[ref])
            continue
        c = _cited(ref, o)
        extra.append("+".join(c[:3]) if c else "?")
    extra.append(_REF_FRAME.get(ref, "R1"))
    return fp(row + " " + " ".join(extra))


REF_FP = {k: _ref_fp(k, v) for k, v in _REF_ROWS.items()}

# shipped presets (styles/*.json + BUILTIN + PULSE/TERRA/MERIDIAN/SURGE), hand-mapped 2026-10-14 from their look keys,
# READMEs and the LOOK KITS notes. Organs a style does not pin are "?". Recalibrate with the vision judge (§9.1).
_PRESET_ROWS = {
    "documentary":  "A6 B1 C2 D5 E1 F1+F7 G5 H7 I4+V2 J6+J2 K9 L5 N1 M10 O8 P2 S2 R1",
    "3d":           "A6+A3 B1 C2 D5 E1 F1 G1 H7 I4 J6 K9 L4 ? M10 O3 P2 S2 R1",
    "courtside":    "A6 B4 C1 D2 E1 F1+F8 G7 H10 I4 J4+J5 K1 L1 N6 M6 O3 P4 S2 R1",
    "dossier":      "A2+A11 B4 C2 D2+D8 E1+OV3 F1 G5 H7 I6+V1 J5 K9 L5 N2 M10 O8 P2 S2 R1",
    "kinetic":      "A11+A6 B7 C3 D4 E2+KW F1+F8 G4 H3 I0+V1 J8 - L1 - M9 O8 P1 S6 R1",
    "atlas":        "A4+A6 B9 C1 D8 E3 F11 G4 H3 I0 J1 K4 L1 N6 M6 O5 P1 S6 R1",
    "deep":         "A10+A5 B8 C2 D2 E1 F1 G5 H7 I4+V1 J4 K9 L2 N2 M7 O7 P2 S5 R1",
    "legend":       "A6 B4 C2 D5 E1+OV1 F1 G5 H7 I4+V1 J2 K7 L5 ? M6 O3 P7 S3 R1",
    "hustle":       "A4+A11 B9 C1 D4 E3+KW F8 G4 H3 I0 J8 - L1 - M8 O5 P1 S6 R1",
    "almanac":      "A2+A9 B1 C2 D2 E1 F1 G5 H1 I2+V0 J5 K5 L5 N6 M6 O6 P7 S2 R1",
    "horizon":      "A6+A3 B8 C2 D5 E1 F1+F2 G1 H6 I0+V2 J1 K6 L5 N1 M1 O7 P5 S1 R1",
    "pulse":        "A3+A9 B6 C1 D4+D11 E1 F1 G4 H6 I0 J7 K10 L8 - M9 O5 P3 S6 R1",
    "strata":       "A1+A4 B8 C1 D5 E1 F2 G1 H9 I0 J3 K2 L6 N5 M7 O7 P5 S6 R1",
    "folio":        "A4 B9 C2 D5 E1 F4 G4 H4 I2 - K8 L6 - M6 O4 P6 S6 R1",
    "hacker":       "A3 B3 C3 D3+D10 E1 F1+F5 G3 H1 I7 J7 K10 L1 N2 M3 O8 P1 S4 R1",
    "history":      "A6+A7 B10 C2 D5 ? F2 G1 H7 I6 J1 K7 L2 N6 M6 O7 P5 S2 R1",
    "quest":        "A4 B9 C1 D8 E1 F4 G4 H4 I0 - K4 L4 N6 M7 O5 P6 S5 R1",
    "nocturne":     "A3+A6 B10 C2 D2 E1 F8+F6 G7 H5 I4 J6 K9 L4 N8 M10 O1 P2 S2 R1",
    "analog":       "A6+A9 B4 C2 D2 E1 F1 G5 H7 I4+V1 J5+J7 K1 L5 N6 M10 O6 P2 S2 R1",
    "tape":         "A8+A6 B6 C1 D4 E1 F1 G4 H3 I0 J7 K10 L1 - M7 O5 P1 S5 R1",
    "workshop":     "A6+A7 B1 C2 D4 E1 F1 G5 H7 I0 J5 K9 L5 - M6 O3 P7 S3 R1",
    "surge":        "A6 ? ? ? E2+E3 F8 G3 H3 I4 J1 ? L1 ? ? O8 P1 ? R1",
    "terra":        "A5 B1 C1 D2 E1 F3 G4 H1 I0 - K4 L3 N5+N2 M8 O5 P6 S4 R1",
    "meridian":     "A5+A6 B2 C1 D1 E1 F1 G1 H1 I0 J1 K6 L3 N1+N8+N9 M3 O1 P2 S4 R1",
    "zimna-wojna":  "A6 B1 C2 D2 E1 F1 G5 H7 I6+V1 J6 K9 L5 N6 M10 O8 P2 S2 R1",
    "north-korea":  "A6 B1 C2 D5 E1 F1+F7 G5 H7 I4 J6 K9 L5 N1 M10 O8 P2 S2 R1",
    "jung":         "A6 ? C1 D4 E1 F1 G5 H7 I4 J1 - ? - ? ? ? S1 R1",
    "stories":      "A4 B9 C1 ? E1 F1 G4 H3 I0 J1 - ? - ? ? ? ? R1",
}
_PRESET_3D = {"3d": "Q1", "nocturne": "Q1", "quest": "Q3"}
_LEARNED_ROWS = {   # Frontier/learned/* kits (technique-learned looks already in the product)
    "learned:business_brandglow":  "A3+A6 B3 C1 D6 E1 F1+F5 G6 H3 I0 J3 K6 L8 N1 M3 O8 P3 S1 R1",
    "learned:disaster_film_gate":  "A6 B4 C2 D2 E1 F7 G7 H7 I4+V1 J2 K9 L5 N6 M10 O3 P2 S2 R1",
    "learned:espionage_void":      "A3+A6 B5 C2 D2 E1 F1+F8 G6 H7 I4 J4 K9 L7 N2 M10 O8 P2 S3 R1",
    "learned:money_gulf_atlas":    "A5+A6 B5 C2 D2 E1 F1 G5 H7 I4 J6 K9 L3 N8+N1 M10 O3 P2 S4 R1",
    "learned:mit_12_endings":      "A6+A9 B7 C3 D4 E1 F1 G4 H3 I0 J7 K10 L8 - M9 O5 P3 S6 R1",
}
PRESET_FP = {k: fp(v, {"threed": _PRESET_3D[k]} if k in _PRESET_3D else None) for k, v in _PRESET_ROWS.items()}
LEARNED_FP = {k: fp(v) for k, v in _LEARNED_ROWS.items()}

# v2 worlds (lookreg/worlds.py) -> fingerprints, mapped by code from their default axes (every v2 look was footage +
# docgfx cards + hard cuts + drift: that is exactly the 80 % v3 must vary)
_W_GROUND = {"paper_desk": "A2", "newsprint": "A9", "light_table": "A9", "void_black": "A3", "navy_falloff": "A3",
             "glass_dark": "A3", "charcoal_light": "A3", "concrete": "A7", "blueprint": "A9", "cork_board": "A11"}
_W_HERO = {"typewriter": "D2", "redaction": "D2", "highlighter": "D11", "giant_number": "D10", "kinetic_stack": "D4",
           "tracking_title": "D7", "split_flap": "D10", "focus_pull": "D6", "editorial_line": "D5", "bracket_callout": "D12",
           "neon_line": "D3", "terminal": "D3", "marker_underline": "D11", "dateline": "D9", "condensed_label": "D4", "chyron": "D12"}
_W_MOTION = {"smooth_drift": "G5", "locked": "G5", "parallax_push": "G6", "slow_orbit": "G1", "snap_punch": "G4"}
_W_TEX = {"paper": "I6", "halftone": "I2", "grain": "I4", "none": "I0"}
_W_FRAME = {"film_gate": "J2", "pillar_43_on_blurred_self": "J6", "inset_keyline": "J3"}
_W_MAP = {"dark_globe": "N1", "midnight": "N1", "terrain": "N1", "paper": "N6", "engraved_atlas": "N6", "film": "N6",
          "newsprint_halftone": "N6", "neon_tactical": "N4"}


def _first(v, d=""):
    return (v[0] if isinstance(v, (list, tuple)) and v else v) or d


def world_fp(d: dict) -> dict:
    tx = d.get("text") or {}
    st = _W_GROUND.get(d.get("ground"), "")
    trs = [t.get("id") for t in (d.get("transitions") or []) if isinstance(t, dict)]
    jsec = [x for x, ok in (("F8", {"flash_white", "glitch_slice"} & set(trs)), ("F7", "leak_burst" in trs)) if ok]
    fin = " ".join(d.get("finish") or [])
    vig = "+V1" if "heavy" in fin else "+V2" if "vignette" in fin else ""
    hero = _first(tx.get("hero") if isinstance(tx, dict) else None)
    frame = _first(d.get("frame"))
    mp = _first((d.get("maps") or {}).get("look") if isinstance(d.get("maps"), dict) else None)
    row = " ".join([
        "A6" + ("+" + st if st else ""), "B1", "C2", _W_HERO.get(hero, "D5"), "E1", "F1" + "".join("+" + j for j in jsec),
        _W_MOTION.get(_first(d.get("motion")), "G5"), "H3" if d.get("ground") == "void_black" and hero in ("neon_line", "terminal", "tracking_title") else "H7",
        _W_TEX.get(_first(d.get("texture")), "I4") + vig, _W_FRAME.get(frame, "J1"),
        "K9" if (d.get("chapters") or {}).get("year_cards") else "K1", "L5", _W_MAP.get(mp, "N2"), "M10", "O8", "P2", "S2",
        "R2" if str(frame).startswith("scope") else "R1"])
    return fp(row)


def worlds_fp() -> dict:
    try:
        from lookreg import worlds as W
    except Exception:                                        # noqa: BLE001 - the atlas works without v2
        return {}
    ws = getattr(W, "WORLDS", None) or (W.REGISTRY.get("worlds") if isinstance(W.REGISTRY, dict) else {}) or {}
    out = {}
    for k, v in ws.items():
        d = dict(v.get("params") or {}, ground=v.get("ground") or (v.get("params") or {}).get("ground")) if isinstance(v, dict) else {}
        try:
            out["world:" + k] = world_fp(d)
        except Exception:                                    # noqa: BLE001
            pass
    return out


def atlas_fps() -> dict:
    """Every atlas entry's fingerprint: {"kind:name": fp} (presets, v2 worlds, learned kits, references)."""
    out = {f"preset:{k}": v for k, v in PRESET_FP.items()}
    out.update(worlds_fp())
    out.update(LEARNED_FP)
    out.update({f"ref:{k}": v for k, v in REF_FP.items()})
    return out


# ═════════════════════════════════════════ 4.C FONT CLASSES + the vetted pool (§4.C, §5.2) ══════════════════════════
# family (as in lookreg/fonts.json) -> class. Coverage comes from fonts.json (fontTools cmap); CAPS_ONLY faces only for
# strings <= 4 words; LATIN_BANNED never for cs/pl.
FONT_CLASS = {
    "Inter": "neo_grotesk", "Inter Display": "neo_grotesk", "Montserrat": "geometric", "Poppins": "geometric",
    "Oswald": "condensed_din", "Barlow Condensed": "condensed_din", "Roboto Condensed": "condensed_din",
    "Anton": "heavy_condensed", "Bebas Neue": "heavy_condensed", "Archivo Black": "heavy_grotesk", "Archivo": "heavy_grotesk",
    "EB Garamond": "old_style", "Gelasio": "transitional_serif", "Lora": "transitional_serif",
    "Playfair Display": "didone", "DM Serif Display": "didone", "Cinzel": "wedge_serif",
    "Roboto Slab": "slab", "Zilla Slab": "slab", "Alfa Slab One": "slab_heavy",
    "Space Mono": "mono_plain", "Courier Prime": "mono_typewriter", "Special Elite": "mono_typewriter",
    "VT323": "pixel_mono", "Kode Mono": "pixel_mono", "Saira Stencil One": "stencil", "Caveat": "hand",
    "Patrick Hand": "hand", "Bangers": "comic", "Lilita One": "comic", "Share Tech Mono": "mono_plain",
}
CAPS_ONLY = {"Bebas Neue", "Saira Stencil One", "Cinzel", "Bangers"}
LATIN_BANNED = {"Lilita One", "Share Tech Mono"}              # [V2]: miss ě č ř ů ť ď ň ą ę ń ś ź ż ć
CLASS_FAMILY = {                                            # which class may speak which voice (§5.2)
    "fact": ("condensed_din", "heavy_condensed", "neo_grotesk", "geometric", "heavy_grotesk", "stencil", "slab_heavy"),
    "document": ("mono_typewriter", "mono_plain", "pixel_mono"),
    "human": ("transitional_serif", "old_style", "didone"),
    "display": ("didone", "wedge_serif", "old_style", "heavy_condensed", "slab_heavy", "stencil", "heavy_grotesk",
                "geometric", "condensed_din", "neo_grotesk"),
    "caption": ("neo_grotesk", "geometric", "condensed_din", "transitional_serif"),
}


# ═════════════════════════════════════════ 7.1 THE DEVICE MENU handed to director.py ════════════════════════════════
def device_menu(genome: dict, concept: dict = None) -> list:
    """Sentence type -> renderer (gene ids) + quota/rule. The director consumes this instead of guessing (v2.1 lesson)."""
    c = concept or {}
    build = prim(genome, "build")
    num_build = next((x for x in secs(genome, "build") if "role_number" in gene(x).get("tags", ())), build)
    verdict = next((x for x in secs(genome, "build") if "role_verdict" in gene(x).get("tags", ())), build)
    quote = next((x for x in secs(genome, "build") if "role_quote" in gene(x).get("tags", ())), "")
    ov = next((x for x in secs(genome, "captions") if x.startswith("OV")), "OV1")
    mp = prim(genome, "map")
    stage_modes = secs(genome, "stage")
    return [
        {"type": "named_place", "renderer": [mp] if mp != "-" else [prim(genome, "layout"), build],
         "rule": "every first mention; picture leads the word 5-10 f (L1)"},
        {"type": "named_person", "renderer": [x for x in ("B5", "B4") if x in ids(genome)] + [build, prim(genome, "layout")],
         "rule": "first mention; real photo, never an AI likeness; cut-outs never on B&W/old photos"},
        {"type": "number_date", "renderer": [prim(genome, "info"), num_build],
         "rule": "ONE stake number on screen in the hook; others only as proof (L4, M-R1)"},
        {"type": "document_quote", "renderer": ["M10", ov] + ([quote] if quote else []),
         "rule": "real capture only (L7); other voices in their own caption system"},
        {"type": "abstract_system", "renderer": (["A3"] if "A3" in ids(genome, "stage") else stage_modes[:1]) + ["signature"],
         "rule": "abstract -> the metaphor set / the signature device (GLYPH: %s)" % (c.get("GLYPH") or "-")},
        {"type": "list", "renderer": [prim(genome, "objects"), prim(genome, "pacing")], "rule": "one object per item, cut on each item"},
        {"type": "contrast_word", "renderer": [prim(genome, "colour")], "rule": "colour-logic action: recolour / accent move / palette flip"},
        {"type": "time_jump", "renderer": [prim(genome, "joint")] + secs(genome, "joint")[:1] + stage_modes[:1],
         "rule": "mode switch (L16) + the primary joint's special"},
        {"type": "chapter_start", "renderer": [prim(genome, "structure")],
         "rule": "every chapter; the SPINE (%s) returns in a new state" % (c.get("SPINE") or "-")},
        {"type": "hook", "renderer": [prim(genome, "hook")], "rule": "first 10-40 s; HOOK FACT: %s" % (c.get("HOOK") or "-")},
        {"type": "_quotas", "renderer": [], "rule": "signature device >= 1 per 2-3 min (never two in 30 s); the same proof "
         "mode never twice in a row; designed text within the L4 share; graphics cluster on proof moments"},
    ] if genome else []
