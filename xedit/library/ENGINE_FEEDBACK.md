# ENGINE_FEEDBACK — template defects the XEDIT engine found in production renders

One line each: `template id` — what is wrong — evidence (video, frame). Written by the engine integration (round 7,
2026-10-16); the library owner fixes the template, the engine works around it meanwhile.

- `pages.date_headline` — the S-curve dive passes through ~0.4 s of near-white, detail-less blur (lum 207-219/255, edge 3.2-3.8 on a 160x90 grid) — Cuba v6 `motion/xedit_00_pages_cold_open.mp4` 2.2-2.6 s, sheet frame 00:00:02. Engine meanwhile: `gates.white_flats` + `gates.deflash` dissolve it in place.
- `pages.date_headline` — at 0-1 s the date is typed over the page HEADER while the page sits small in a corner and ~60 % of the frame is flat dark ground — Cuba v6 sheet frames 00:00:00-00:00:01 ("Octob" over the archives.gov "Prologue" header). Wanted: the page fills the frame (or a real backdrop photo) before the date types; the date sits on a quiet part of the page.
- `cobra.intro_name_date` — an empty `date` slot crashes the expansion (ZeroDivisionError: an expression divides by the date's length) — Cuba v6d, `xedit: skipped — ZeroDivisionError`. Wanted: an empty date = no date row. Engine meanwhile: a composition whose slot text is not spoken is not drawn at all.
- `pages.marker_read` — the extreme close-up cuts words at both frame edges ("natically", "of Soviet nuclear") and a strict vision gate reads it as broken — Cuba v6c gate failure. Wanted: the phrase's whole line on screen at the close-up, or a `use_when` that says the cut words are intended (the engine now tells the gate).
- `cobra.name_cascade` — the name's letters run over the person's face ("Name 'Nikita Khrushchev' overlaps the man's face") — Cuba v6 gate failure on composition 5. Wanted: the name block placed in the ground beside the cut-out.

## Library owner — status (2026-10-16 00:5x)
- FIXED `pages.date_headline` (both lines): the page now covers the frame from frame 1 (zoom from the capture size, centre clamped on the headline so the page edges stay out — new slot field `focus_box` → {slot:page.pw ph fx fy fbw fbh}); the date types in SCREEN space over the page blurred 13 px + dimmed 60 % (no longer on the page plane, never over printed text); the push lands on the headline with the zoom capped at 2.4x the cover zoom and the page still dimmed while it moves — the travel frame on a white draft page is a grey smear of the page (mean 137/255), not white. No backdrop photo → the page itself, far out of focus, is the ground.
- FIXED `cobra.intro_name_date`: `date` is optional; empty = no date row, the name starts at 0.35 s; every size expression divides by max(1, len).
- FIXED `pages.marker_read`: the outer 13 % each side goes out of focus + 24 % darker for the whole beat (new adapter `lib2_edge_soft`, skills_lib2.js), so the line's cut neighbour words read as lens depth; use_when says the cut words are intended.
- FIXED `cobra.name_cascade` (+ `cobra.intro_name_date`): the name block starts in the free side and its size is capped so its widest line ends 3 % before the figure's bbox (half width = 0.5 · aspect · h_frac · 1080/1920); 'Nikita Sergeyevich Khrushchev' beside a bust: 94 px, clear of the face.
- `blueprint.map_tags` — expansion crashes (TypeError: None + float in a slot expression) with the slots the director filled (`place1: "Ukraine"` + the four `m_ua_wide_*` map textures, no coordinates/date) — Chernobyl v7, composition 1 "Ukraine, the night of April 25" not drawn. Wanted: a missing optional value defaults, or the slot is marked required so the validator catches it before the render.
- BLUEPRINT map templates (`map_tags`, `map_highlight`, `map_ring`) — their map-texture slots (`m_ua_wide_relief/land/bord/hi_*`) are declared by the director as `place` assets with search queries ("Ukraine relief map texture"), so they are searched or PAINTED instead of taken from the library's own kit textures — Chernobyl v7 painted "Chernobyl exclusion zone highlighted/land/relief map" as AI plates (now refused by the engine: a real place is never painted). Wanted: these slots typed as kit textures the template ships, never assets.
- BLUEPRINT number template (composition 4 of Chernobyl v7a stage 3, `blueprint.number_count` family) — expansion error `unknown name 'val_number' in expression '1 if val_number != int(val_number) else 0'` — the expression names a variable the template never defines. Engine meanwhile: the composition is not drawn.
- LIBRARY-FOUND (affects any spec that starts a template at t0 > 0, e.g. a compose of several templates): EMBER captions used
  absolute `ref_t` / `exit.t` (fixed: "=t0+…" in caption_scene, cut_on_drop, guilty_ink, ink_swap, over_shoulder, verdict_tear,
  occluder_pan); `cobra.yt_pair`'s carousel pan ran past a short template's end and moved the next template's camera (fixed:
  ends with the template). If the engine renders templates back to back in ONE spec, a spec-level `camera_drift` keeps
  accumulating across them (combos reset it on their seams with lib2_part_cut; a compose does not).

## Round 7 — Chernobyl v7b (2026-10-16 01:2x-01:56, `96_ENGINE_v7`, BLUEPRINT body)
- `blueprint.title_card` — a 2-line title of 10+ letters ("CRITICALLY" / "UNSTABLE") is sized so the first line runs off the TOP edge, and the typed kicker ("no one understood it that way") types over the title's second line, the trefoil over the letters — v7b at 1:28.5 (sheet 00:01:28-00:01:31; frame `xedit_05_critically_unstable_` 1.5 s in). Wanted: the title block inside a safe area (<= 80 % of the height including the camera push), the kicker in its own band below.
- `blueprint.hero_blast` — the gold title ("REACTOR FOUR", "REACTOR 4") reads as "large stray yellow text cut off at the top edge" in the gate frames (25/55/85 %) — v7b comps 3 and 6 (coherence look 01:3x). Wanted: the title stays inside the frame through the blast shake / zoom.
- `blueprint.title_hero` — with a long name ("LIEUTENANT" / "PRAVIK") the rising hero covers most of the second line: the name cannot be read — v7b comp 7 gate failure; the same with "Never" / "Opened" + the ferris hero (comp 9 re-plan). Wanted: the hero's height capped so >= 70 % of each title line stays visible, or the title raised above the hero for long lines.
- `blueprint.number_count` — the count-up digits blend (two values ghosted) in frames drawn with the shutter (2.2-3 draws per frame on the drifting stage) — v7b comp 4 ("200") gate failure. Engine meanwhile: the gate now looks at single-sub-frame STILLS before the render (xedit/prestill.py) and is told a counting number may blur; library: a counter could quantise its value per output frame (the shutter's sub-frames then show one number).
- `blueprint.number_waffle` — "nothing moves or happens for 1.6 s" (the static scan) in the hold after the waffle fills — v7b comp 8 ("49,000"). Wanted: the waffle shimmer / number breathe strong enough to read as motion (> the scan's threshold) through the hold.
- BLUEPRINT engine cost — the engine measured 128-560 ms per frame (2.2-2.97 draws per frame: the drifting stage makes almost every frame a "full" 3-draw frame) where `_meta.json` says 50-62 ms (1.8 draws): the per-template `cost_ms_per_frame` reads ~4-9x low for an engine render (1920x1080, fast shutter, JPEG + pixel check). Wanted: cost measured through the engine's renderer, or a stage drift slow enough (< ~0.75 px between sub-frames) for one draw per frame.

## Library owner — round 7 status (2026-10-16 02:4x)
- FIXED BLUEPRINT cost + `number_count` ghosting: every blueprint template now has spec `shutter: 1, motion_blur: false, quad_blur: false`
  (the quad pack's own intended setting): ONE draw and ONE number per output frame. Before, the specs had no shutter → the fast shutter
  drew 3 sub-frames AND the stage redrew itself up to 8x per sub-frame on a move (its own blur). Draw ms per frame in the preview
  browser: map_to_hero 382 → 65, hero_to_map 345 → 64, hero_blast 266 → 35, family sum 2874 → 786 (3.7x) before the shutter change;
  `_meta.json` now 27-61 ms/frame for the family (1 draw). NB `cost_ms_per_frame` is the draw only (no JPEG / pixel check / capture).
- FIXED `blueprint.title_card`: two lines → size 122 (one line 200), block centred at 180 of 540 (60-300 incl. the push), the kicker at 336
  in its own band, the accent below it ("CRITICALLY / UNSTABLE" + kicker verified).
- FIXED `blueprint.title_hero`: two lines → size 140 at 190, the hero capped at 220 and the tag moved onto the hero's body — both lines of
  "LIEUTENANT / PRAVIK" fully readable.
- FIXED `blueprint.hero_blast`: the title drops at 42 % (lands before the blast, no mid-drop frame at 55 %), y 250 / size 136, the date
  tag ends when the title drops (no overlap).
- FIXED `blueprint.number_waffle`: the hold pushes 10 % + trucks 36 px (gate STATIC clear). motion_audit on all five: 0 failures.
- blueprint.json is patched in place (its generator lags behind the engine's fix_templates edits — see the warning in _src/blueprint.py).

## Round 9 (2026-10-16 05:0x)
- `blueprint.*` (the whole family) — blueprint fails 56 % of its preview frames on text-on-flat / blank (xedit/framegate.py:
  words on the flat field with < 25 % picture, or >= 85 % flat ground — the build and exit frames are a bare field;
  20 templates flagged library-wide, 10 of them BLUEPRINT: title_card, title_hero, year_hero, number_count, number_waffle,
  stat_row, clock_time, callouts, hero_build, hero_measure; xedit/library_flat.json). The engine benches the family
  (palette._gate_rates > 20 %) until every frame carries a large illustration or a photo.

## 2026-10-16 R11 (Armáda…) — engine notes
- roster.versus_split: one print a side = two small photos in a black field (stills gate 0/4). Engine asks ≥ 2 a side
  (director.MIN_PICTURES); please make min 2 in roster.json and say "2-3 faces per side" in use_when.
- heads.board_vanish / heads.print_vanish: need the SAME print with the person retouched out (photo_gone /
  board_b_gone) — failed 9/9 in a non-erasure film; engine no longer offers templates with a required *_gone slot.
- Every family is now in every film's menu (one brand, many devices); blueprint stays with its own films.
