# LOG — SHOWCASE templates (library builder 1, 2026-10-15)

**20 / 20 templates, every one LOOKED at (3-frame strips), fixed and re-rendered.** unknown_card, dossier_photo, neon_mark_face, named_tags, officer_swap, evidence_desk, desk_tilt_in, photo_cascade,
network_board, page_highlight, case_folder, ink_epitaph, night_water, occluder_to_map, red_flood_map, cold_open, notes_on_photo, facts_on_photo, object_glint, iris_out.
Source pack: skills_showcase.js (+ r06 glow cards / rise / stack name, + ember ink and scenes). Film: 00_SHOWCASE_The_Man_Who_Never_Was_v2.mp4, specs in showcase/specs/ch1-4.json (every node param
starts from there). Generator: `_src/showcase.py` → `showcase.json`.

## Decisions
- Look windows (`sc_step_window` 15 fps — never 12 —, `sc_scanlines`, `sc_chroma`) are part of the templates that use them, not a global.
- Text on a flat page / black ground is banned: the typed-page templates (unknown_card, dossier_photo, officer_swap) now REQUIRE a real `place` photo under the page (darkened + blurred by the template);
  the film's charcoal page was the invented-man look, but a procedural page is never what the viewer sees alone. page_highlight's ground is a brand-coloured gradient (never black).
- Neon handwriting needs Caveat: embedded by expand.py (`lib_fonts`, registered by skills_lib.js).
- `sc_photo_cascade` expects pre-baked torn cards: `lib_photo_cascade` (skills_lib.js) wraps it and gives plain photos a paper border.
- GAMBIT-pack devices of the film (versus tokens, letter pop, year landmark, torn map shapes, crt grille, smear/blur cuts) belong to the GAMBIT library builder; `sc_med_board` needs lon/lat polygons
  (no slot type) and is left out.
- Dropped `ink_tear` title card (title on pure black ink = text on black). `ink_epitaph` keeps the scene alive under a see-through ink (`lib_ink_card`, see LOG_ember).

## Fixed after LOOKING at the strips
- unknown_card / dossier_photo / officer_swap: black page → real photo ground (above); dossier: the neon label moved above the photo; officer_swap: the name stack and the identity document are smaller
  and sit clear of each other (the document glow-card lands at the lower right).
- network_board: rewritten — the original had tiny notes in an empty rust board. Now: big note slips along the top, a straight neon connector chain, three faceless agent cards under the node that
  has an `agents_label` (a connector runs down to them), the last node's real photo pinned below the last note with its typed label; the board is filled left to right.
- desk_tilt_in: the desk drew BELOW the old scene while the tilt was running (the first scene covered it, then a dark gap) → desk `order` 0.5 (CORE_REQUESTS); first scene graded dusk_gold (it was near-black).
- page_highlight: the telegram page's own ground was opaque near-black and the person was half behind the page / the frame edge → brand-coloured ground, the person in front of the page (page order 0.5), inside the frame.
- photo_cascade: the first cards all landed in the centre column → they alternate left / right, the camera starts at z 1.3 (not 1.55); the preview frames show 3, 4 and all cards.
- night_water: the vessel card lingered as a blurred half-cut ghost at the top of the frame → `sc_end` makes it leave with its tag. cold_open: typed form fields moved up, clear of the date; the date has a stronger shadow.
- facts_on_photo / iris_out / object_glint: text and rise positions moved clear of the white sheet / the person; object_glint's plate is lit (dusk_gold) so the object does not sit on black.
- case_folder: preview at 2.0 s shows the cards landed in the folder.

## What is weak / to watch
- Typed Courier devices (sc_type_tag / sc_note_slap / sc_type_lines) are Courier Prime inside the pack — a video brand with another text font cannot re-skin them (CORE_REQUESTS 3); the neon colours are fixed yellow / red.
- cold_open's first second is a tight shot of an almost empty wall (the crane's start): by design, but the first frame carries no text yet.
- occluder_to_map: the route is a two-point polyline + X in map fractions (options `route_u0 … route_v1`): the director must supply the real coordinates; a map without a clear shore looks arbitrary.
- red_flood_map: the flooded region is an ellipse (`cu cv ru rv` options), not a polygon.
- ink_epitaph is the slowest still (≈ 100-120 ms: ink fields + photo + particles); photo_cascade needs ≥ 4 photographs, evidence_desk ≥ 3 cut-out objects.
- Example assets are the showcase replica kit (the Man Who Never Was: archive photos, painted mortuary, Huelva plan).
