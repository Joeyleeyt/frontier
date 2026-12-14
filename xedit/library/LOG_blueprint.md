# BLUEPRINT family (library/blueprint.json, js/skills_quad.js) — LOG

Source: the heyharzz / Pointshift 2x2 split-screen (refs2/BRIEF_heyharzz.md), learned as a STYLE and used FULL-SCREEN. Library builder 3, 2026-10-15.
Film that proves it: ~/Movies/Frontier samples/X-EDIT/23_BLUEPRINT_Chernobyl.mp4 (30.4 s, VO + Epidemic music + SFX, 3 real Commons clips) — frontier_refs/xedit/replicas/q23_chernobyl (LOG.md, FACTS.md, CREDITS.md).
Generator: library/_src/blueprint.py -> blueprint.json (python3 library/_src/blueprint.py). Pack: js/skills_quad.js (the 2x2 pack extended, backward compatible: the delivered 2x2 spec still runs).

## Templates (21)
Heroes / titles: title_hero · hero_build · hero_blast · hero_measure · callouts · title_card.
Numbers / time: number_count · number_waffle · year_hero · clock_time · stat_row.
Lists: icon_row · card_stack.   Photos: photo_lens (ring + lens) · photo_tag_hero.
Maps (kit 'ukr'): map_tags · map_highlight · map_ring · map_inset.   Worlds: hero_to_map (circle-iris match cut) · map_to_hero (gold wipe).
Heroes (option `hero`): plant (RBMK power plant) · arch (steel arch) · tower (pyramid tower) · block · school · ferris · house · bus · pine · factory · clock · trefoil — all drawn in code in one flat
language (white/lavender faces, navy outlines, gold bands, teal windows, a hard offset shadow); icons name list for list slots: block school ferris house bus pine factory clock trefoil.

## New skills (family quad, 15)
bp_stage (the composable stage: worlds BP / MAP … composited full-frame, theme + fonts from the brand, fade in/out, order_keys) · bp_reveal (a world opens through a keyed circle iris / white-framed
window / wipe) · bp_camera (keys + PINNED zoom: a world point stays on a screen point while zooming) · bp_hero (any hero) · bp_plant · bp_arch · bp_blast (flash + shock rings) · bp_title · bp_tag · bp_typed ·
bp_leaders · bp_cards (generalised card stack) · bp_clip (REAL footage in the white photo frame, sprite-sheet playback) · bp_map (relief world: kit, levels with highlight variants, outline traces,
rings + dimension lines in km, hatch) · bp_sfx (cues for transitions). Legacy quad skills reused: count_up_number (+ group / dec), waffle_fill, dimension_line, photo_card_zoom, photo_inset_leader,
icon_row_reveal, blueprint_ground, panel_wash. TIMES: every bp_* time is RELATIVE to the node's t (bp_plant / blueprint_landmark keep the film's absolute keys).

## Decisions
- ONE canvas / ONE Chromium cost: the stage is a single 1920x1080 procedural layer redrawn per frame (a pure function of t), worlds are panels with their own cameras; the iris/wipe masks are canvas clips.
- Brand: bp_stage takes `theme` (g0/g1/g2 ground gradient, gridc, gold/goldHi/goldLo, teal/tealHi, white, ink) and `fonts` {title, num, tag, cap} from the six brand tokens (Anton / InterVar / Oswald are kit fonts,
  nothing is embedded); the title, numbers, waffle, plant stack, tags, rings follow the tokens (checked with a Bebas Neue / Lora, green + orange brand: all 21 expand + dry-run, five previews looked at).
- Map kit 'ukr' (Ukraine incl. Crimea / Belarus / Polesia / the OSM exclusion-zone polygon, rivers + reservoirs carved out of the land): the pictures are 13 GREY kit slots m_<level>_{relief,land,bord,hi_<variant>}
  (xcomp re-encodes RGB pictures as JPEG: a packed RGB mask would bleed between channels; grey is safe), the level meta + geo rings are baked into the pack (js/q80_kits.js via tools/gen_kits.py).
  A map template shows places inside lon 16-46, lat 41-58 only. To add a region: replicas/q23_chernobyl/tools/mkmaps_ukr.py (levels, highlights) -> mk_kit_images.py -> gen_kits.py -> assemble.py --install.
- Real moving footage: the core draws no video layers, so bp_clip plays JPEG sprite sheets (S.quad.clips + clip_<name>_<k> assets, tools/mkclips.py) — the film uses it, the library templates use stills (a
  `footage` slot would only give the poster). When the core gets video layers bp_clip can read them.
- Rules kept: nothing static (grid drifts, numbers breathe, the waffle shimmers, icons idle), one tag shape, one font role set, no text on a bare black ground (blueprint ground only), no third-party logos.

## What looking at the strips changed (all fixed)
hero_blast date tag on top of the main tag (now above the block roof) · number_count caption collided with the typed label (label under, bigger number + hero) · clock_time tag sat inside the dial ·
icon_row icons too small for the frame (300 / 240 px) · map_tags example tags overlapped (Pripyat next to the plant -> Zhytomyr) · callouts: VENT STACK tag landed on the reactor block (per-hero anchors:
plant parts vs generic) and overlapped the REACTOR HALL tag · title_card empty lower half (accent icon at the foot, kicker closer) · hero_to_map end framing (whole Ukraine) · brand re-skin: title gold,
stack bands, waffle gold->teal and number gradient were hard-coded (now tokens).

## Dropped / not done
No Korea kit (the 2x2 film's maps exist in replicas/q21_quad/assets/maps and can be baked the same way); no route-lines template (route_leaders exists, the film did not need it); the card stack in the film
(bp_cards is a template, the Chernobyl film uses the icon row + number finale instead); `footage` clips in templates (see above).

## Tests
selftest 21/21 · dry 21/21 · 232 variants (example, min / max duration, optional slots dropped, maximum-length text, minimum / maximum list lengths, every enumerated option value, foreign brand) 0 problems
(replicas/q23_chernobyl/tools/lib_variants.py) · library unit tests 8/8 · previews/_sheet_blueprint.jpg + a strip per template, every strip looked at.
