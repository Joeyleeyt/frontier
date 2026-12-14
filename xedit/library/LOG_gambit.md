# GAMBIT family (library/gambit.json, js/skills_gambit.js + js/skills_libgi.js) — LOG

Source: r07 (the Cuban-missile-crisis power-politics poster collage: JFK / Khrushchev head-tokens on blue pawns, Klein-blue torn paper, red chess
board, grayscale offset prints, Anton + typewriter type, CRT grille, ANIMATED ON TWOS), pack skills_gambit.js (`gb_*`, `redaction_memo`, …).
Generator: _src/gambit_a.py / gambit_b.py / gambit_c.py (+ gbcommon.py helpers), assembler _src/gambit.py -> gambit.json. Library builder 2, 2026-10-15.

## Templates (31)
Boards: versus_board · versus_ring · power_pyramid · board_end (back on the board, defocus to black) · token_fall · hotline (red cord between two tokens).
Stages / objects: title_stage · ranking (3-2-1 pedestals) · tv_stage (a 1960s TV between two microphones, real newsreel frames, red stamp).
Year / place: year_landmark · year_tilt (punch in, tilt up the landmark) · year_person · place_window · surveillance (crosshairs on a recon photo).
Shrines / people: shrine_arsenal · shrine_money · shrine_fall · person_intro · two_worlds · escalation (thermometer) · verdict_stamp.
Text devices: quote · calendar · countdown · redaction_memo · chapter_slam · number_stat · timeline.
Documents / crowds: document_stamp · headline_strip · crowd_rows.
Slots stay in the shared vocabulary (`cutout_person` `cutout_object` `photo` `document` `text` `text_lines` `date` `number` `place_name` `quote`); the pawn, the chess
armies, the TV and the microphone are KIT slots (`kit: true`, shipped in assets/gambit/kit, never asked for). Options only where a framing really varies
(landmark base, tag positions of the recon photo, strip position on a page).
Brand default (_families.json): Anton / Courier Prime, accent #B00020 (red), accent2 #0A14B8 (Klein blue), ink #131216, ground #9C9C9C.

## Decisions
- ONE pose clock per instance: `on_twos_stepping` at **15 poses/s** (12 would judder 3-2-3-2 at 30 fps) + one finishing stack (`crt_grille_texture`). The pack keeps its look in
  `G.look` and later nodes overwrite it, so the look nodes sit at absolute 0 (`t: "=0-t0"`); every layer ends 2 ms before the instance `out` (end-exclusive); posters cut
  the camera absolutely and register their cuts (no blur across a cut); sub-pose motion blur goes through `G.blur` windows (`lib_gb_fx`).
- Brand re-skin = `lib_gb` (skills_libgi.js): the pack hard-codes its palette in generators, so the adapter maps the pack's colours / faces onto the brand tokens after the skill
  expands (the wrapped skill is named in `wrap`, not `base`: `year_landmark_card` has a `base` param of its own). With the default brand the pack's output is untouched.
  Checked: all 31 expand + dry-run with a foreign brand (Bebas Neue / Lora, yellow stage, green floor, orange ink) and 2 previews of it (versus_board, chapter_slam) were looked at.
- Pictures are never colour: slots with `tone: "gambit"` get the screen print (grayscale, near-black outline, blue mis-registration line); `crop: "head"` cuts a person at the
  jaw (YuNet) for a token, `"circle"` a torn round portrait, `"window"` a 16:9 torn window (`window_aspect`). Baked by expand.py (gambit_prep.py), cached in build/gambit/.
- Banned things held: no text on a bare ground (typed lines sit on blue banners / paper cards / photographs; the blue sheet of countdown / chapter_slam is the pack's paper,
  with the number as the content), no cut-off people (head tokens are complete; under 45 % of the height only the timeline's small face chip, power_pyramid's king at 42 % and shrine_fall while the figure sinks), one display face + one typewriter face.

## What looking at the strips changed (all fixed)
ranking title carried off-frame by the skill's push (screen-fixed typed labels instead) · chapter_slam digits hidden under the sheet (orders 60/62, source-over) · redaction_memo
lines hidden under the circle (max 20 chars, cap_h 0.04) · year_person last digit hidden (digits at cx 0.385, person at x 570) · year_tilt tag cut by the punch-in (tag_until 1.95) ·
hotline tokens cut at the frame edge (u 0.175 / 0.825) · token_fall lying head cut at the bottom (base v 0.76) · place_window / surveillance window too narrow (window_photo 16:9,
hmax 0.70, tags under the window) · shrine_money weak prop (rubles.png) · document_stamp too dark (usmc_record.jpg) · headline_strip wrong crop (a real Aachener Nachrichten 8 May 1945
page from Commons, crop / strip options).

## Weak / known
- `gb_ring` / `gb_calendar` generators draw some colours themselves: the ring boards and the calendar page keep part of the pack palette under a foreign brand.
- tv_stage plays the TV as an image sequence (33 stills, 15 fps): core still draws only the poster of a `video` layer, so the `footage` slot is not used (CORE_REQUESTS standing item).
- `dry` notes that are by design: head tokens slide in from outside the frame (versus_ring t 0.14), timeline chips and the calendar page enter and leave, shrine_fall's commander
  sinks out of his window (3 % at the checked frame), power_pyramid's king face is 42 % of the height (the guard says 45 %: the pack's pedestal proportion).
- Kit prop colours (red chess armies) stay red under a foreign brand.

## Dropped
`gambit.map_route` (a route drawn over a map needs a polygon / path slot type the vocabulary does not have) · a second year template variant (year_tilt covers it) · picture-in-TV
with live footage (core video layers are not drawn yet).

## Cost
No AI, voice or stock spend. Assets are the replica's (assets/gambit, CREDITS.md) + one free Wikimedia Commons search for the newspaper page.
