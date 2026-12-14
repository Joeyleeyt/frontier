# LOG — library builder 4 (2026-10-15 23:40 → 10-16)

Task (Robin via the coordinator): learn every device built today, put as much as possible into the XEDIT template library so
videos are fastest to make — ≥ 250 templates (≥ 80 new), one identity / many devices (`looks`), speed metadata
(`cost_ms_per_frame`, `needs`), a PLAYBOOK. Owner of all of xedit/library since the 10-16 update (engine agent writes defects to
ENGINE_FEEDBACK.md; fixed ones are marked there).

## Baseline
169 templates / 9 families, skill coverage 214 / 313 (68 %) — library/build/coverage_before.json, COVERAGE.md.

## Engine-feedback fixes (first, before new work)
- `pages.date_headline` (Cuba v6 0-2.6 s): date typed over the page header on a small page card + a near-white smear frame.
  Now: page covers the frame from frame 1 (new slot field `focus_box` → {slot:page.pw ph fx fy fbw fbh}: the capture size and
  the headline box, the camera centre clamped so the page edges stay out), the date types in SCREEN space over the page
  blurred 13 px and dimmed 60 % (surface `blur` / `dim` keys — the plane's DOF does nothing on a flat plane), the push lands on
  the headline with the zoom capped (2.4x the cover zoom) and the page still dimmed while it moves (white draft page: travel
  frame mean 137/255, was ~210). No backdrop → the page itself, far out of focus, is the ground (also date_portrait_open).
- `cobra.intro_name_date`: empty date crashed (ZeroDivisionError) → date optional, every size divides by max(1, len).
- `cobra.name_cascade` / `intro_name_date`: the name ran over the face → the block starts in the free side and its size is
  capped so its widest line ends 3 % before the figure's bbox (half width = 0.5·aspect·h_frac·1080/1920).
- `pages.marker_read`: cut neighbour words at the frame edges read as a broken crop → new adapter `lib2_edge_soft`
  (skills_lib2.js 1.3): outer 13 % each side defocused + 24 % darker for the whole beat; use_when says it is intended.
- Global (expand.py): NEVER a chopped edge — a cut-out whose alpha reaches its photo's own border gets a soft fade on those
  sides (bottom 0.12, sides 0.08) unless the slot sets one (`guard_edges: false` turns it off; kit / crop none / gambit skip it).

## New machinery (expand.py, additive)
- `parts` combo templates (expand_parts): slots mapped per part, one brand through all parts, `lib2_part_cut` at every seam,
  optional seam transition skill {skill, dur, lead, params} (gambit tear_away / smear_exit_cut / blur_out_cut).
- slot `variants` (tone copies, gradient maps with brand stops), `face` fields (fu fv fw fh has_face), `focus_box` (pages).
- `_meta.json` merged into templates (looks / cost / needs for files written by other generators).
- js/skills_lib2.js: lib2_part_cut, lib2_cam (keys + creep), lib2_layer (raw layer per list item), lib2_focus (defocus
  without black), lib2_edge_soft (macro-lens frame edges).

## New families / files
| file | family | templates | from |
|---|---|---:|---|
| dossier.json | dossier | 17 | r04 Sikorski + r05 Wallenberg (intel_c / intel_d) |
| gallery.json | gallery | 13 | r01 bombs (r01 pack) |
| meta.json | meta | 15 | s01 / sam15 MrBeast (sam pack) |
| casefile.json | casefile | 6 | r10 depository (intel_c r10 part) |
| faces.json | faces | 5 | r12 / r15 Theranos (faces + cobra2) |
| heads2.json | heads | 2 | r03 heads (act 1 of the triptych, one-print vanish) |
| combos.json | cobra 4 · pages 2 · ember 2 · gambit 3 · intel 2 · showcase 2 · blueprint 1 · roster 1 · dossier 1 · gallery 1 · meta 1 · faces 1 | 21 | replica orders (seam transitions on the gambit ones) |
| extras.json | intel · cobra · roster | 3 | unused pack devices (curl print, memory glow, spot colour) |

## Look decisions / traps (kept short)
- xcomp.validate reads params named subject / photo / plate … as IMAGE ids: a skill that finds a LAYER by such a param
  (card_fan_reveal subject, spot_colour_photo photo) gets a layer whose id = the slot name (= the image id, prefix included).
- Template `layers` have no `when`: optional text layers are wrapped {"$if": slot, "then": layer}.
- iCloud evicted library files (README, LOGs, prep modules) while a background selftest ran → it slept on a dataless
  import for minutes. Warm with `find … -flags +dataless -print0 | xargs -0 cat` in the FOREGROUND before long checks.
- r15 card curves end at fan+2.84 s (they include the exit truck): a fan-only template must end ≤ fan+2.3 s.

## Old templates brought to the library rules (10-16)
- No fade to black: `cobra.chapter_turn` (dip_black → lib2_focus out 0.3 s / in 0.45 s, the worlds abut at the softest frame, low_boom_tail
  kept as a cue), `roster.colour_drain / string_board / red_drips` (defocus_through_black dark 0.6-0.92 → 0.5: the picture keeps ≥ 45 %),
  `intel.spy_ring / decode_photo` (vignette_close a 1 → 0.7, outer prints dim to 40 % instead of 25 %). `showcase.iris_out` keeps its
  vignette close (it is the film's outro device, use_when says so) — flagged, not changed.
- Regenerating roster / intel from _src dropped the engine's `spec.camera_drift` patches (fix_templates.py writes the JSON directly):
  restored from the previous JSON, and `_src/common.write` now keeps any spec key the previous JSON had (no more silent loss).

## Material colours kept fixed (not identity colours)
casefile print ink #2E1715 on manila · dossier cutting-mat greys #9A928A / #E4E4EC and ink #080604 · gallery lamp light #FFE7C2 and
the paper mat #ECE7DE — physical materials that should not take the brand's accent. Everything else in the new families reads the brand
(faces' third card = accent pulled to gold).

## iCloud incident (10-16 01:05-01:40)
The data volume sat at 98 % (11-12 GB free): iCloud evicted most of xedit/library (all family JSONs, _families.json, README, assets,
_src, even files written minutes before) and the skills_*.js packs; downloads stalled at 0 % until single foreground reads pulled
the files back one by one (~1-2 s each, assets slower). A background `selftest` slept on a dataless import for minutes. Brought
back: every library JSON / py / md, the js packs, the assets. Cause = disk pressure; Robin's Trash / old renders are the only
reclaimable space (nothing deleted here).

## Defects found while building the combos (fixed in the library, 10-16 01:20-01:40)
- Absolute times in old templates (wrong as soon as a template starts at t0 > 0 — any compose, every combo):
  `ember_caption.ref_t` 1.4 / 2.2 / 3.4 and `exit.t` 2.9 in 7 EMBER templates (the verdict word landed 18 000 px off-screen in
  ember.x_guilty_verdict) → "=t0+…" (ember.json; the JSON's own specs kept exactly).
- `cobra.yt_pair`: carousel_pan ran its measured curve to 5.2 s even when the template was 4.6 s long — the pan pulled the NEXT
  template's camera (the iris photo of cobra.x_online_origin sat in the right half over black) → `to: min(5.2, dur-0.02)`.
- `lib2_part_cut` (skills_lib2.js 1.5): keeps a pack's shared full-length layer (PAGES `pg_dyn`: the second pages part drew
  nothing) and cancels the spec's accumulated `camera_drift` on the seam (the second ember part started 72 px dollied in).
- The quad pack keeps ONE `bp_stage` per spec: a second blueprint part never draws → no blueprint combo (dropped x_hero_story).
- Examples made consistent (one person per combo: Sikorski + 'WS' instead of Wallenberg's 'RW'; one date in cobra.x_place_date).
- extras: roster.spot_colour bakes the spot colour through the roster print gen (`rs_photo` + treat; a plain image layer ignores
  `treat`), width 16 / sat ≥ 0.5 so the warm browns round the red go grey; cobra.memory_glow bloom 0.3 → 0.12 (a bright B&W
  cut-out burnt white), example changed to a colour cut-out.

## Skills still without a template (35 of 313) and why
- A library rule bans them: `dip_black`, `cobra_dip`, `sm_blur_dip`, `rs_post` black dips (fade to / from black); `ember_chapter_break`,
  `sc_ink_out` (the title lives inside full-black ink = text on black); `sc_flash` (a white flash frame — the engine just asked for no
  white frames).
- They need a real person altered by AI or data a slot cannot carry: `living_subject` (AI video of a real person), `verdict_paint_on`
  (face paint + an aligned 'after' picture), `cobra_subject_rise` (a cut-out registered pixel-exact on its photo), `colorize_on_name`
  (per-person masks), `counter_scrub` (a capture's clean plate + glyph atlas), `map_torn_shapes`, `highlight_country_map`,
  `relief_map_tags`, `route_leaders` (country polygons / per-region map kits), `sc_med_board` (the Mediterranean board).
- Subject-specific flat-vector heroes of q23 Chernobyl: `card_stack`, `bp_arch`, `bp_clip`, `bp_plant`, `blueprint_landmark`.
- Utilities / global finishes used inside other skills or by the engine: `sc_cut`, `rs_cam_reset`, `panel_camera`, `panel_wash`,
  `quad_grid` (the stage), `edge_chroma_vignette`, `posterize_motion`, `vertical_scanlines`, `grey_cutout_offset_print`,
  `whip_blur_cut`, `sc_shake`, `sc_ink_tear`, `ember_three_suspects` (ember.three_suspects draws the niches with ember_scene).

## Brand re-skin (one identity, many devices) — 10-16 02:00
Static scan of every template for hex colours / font names outside `{brand:…}`, then the foreign-brand sheets (Bebas Neue / Lora,
green #2FBF71 + orange #FF8A1F). Fixed (identity colours that did not follow the brand):
- PAGES: the marker / highlighter (#ED0C2A / #F5E914 → accent / accent2), the red X and circle (#D0101E → accent darkened), the
  photo-card X (#C8102E), the typed date face of date_portrait_open ('Lora' → display_font) — 8 templates.
- GAMBIT: the Klein-blue strip and the red stamps / hotline cord (#0A14B8 / #B00020 / #E8505E → accent2 / accent) — 4 templates.
Kept fixed on purpose (materials, not identity): candle / lamp light (EMBER, SHOWCASE, gallery), paper and mat greys, the
YouTube progress-bar red (#FF0033 is YouTube's UI), the page backgrounds, blood red in roster.red_drips, INTEL's pack-fixed
Caveat handwriting and card greys (README "known pack limits").
Regeneration note: the old _src generators no longer match their JSON (the engine's fix_templates edits the JSON: camera_drift
added / removed, fades). Every regeneration here was diffed against the previous JSON and the JSON's `spec` restored exactly —
only the intended fields changed (gambit 4, pages 8+3, ember 7, cobra 2, roster 4, intel 2).

## Speed: the slow family made cheap (before → after)
BLUEPRINT (quad pack) was the slowest family (draw 93-382 ms, slowest map_to_hero / hero_to_map / hero_blast) because the stage redrew
itself up to 8x per frame on any fast move (its own motion blur) and the specs had no `shutter`, so the engine's fast shutter drew 3
sub-frames on top. Now spec `quad_blur: false, shutter: 1, motion_blur: false` (the pack's own design note): family draw sum
2874 → 786 ms (3.7x), map_to_hero 382 → 65, hero_to_map 345 → 64, hero_blast 266 → 35; `cost_ms_per_frame` 27-61 for the family.
The counting digits no longer ghost (one number per frame). Library median 57 → 54 ms/frame; slowest now pages.post_over_page 211,
intel.x_unknown_to_name 207, showcase.ink_epitaph 188 (PAGES planes: the homography mesh + smear; the plane `res` had no effect).

## Gate audit of the new templates (motion_audit, max duration, 0.75 s grid)
First pass: 19 of 84 failed (STATIC 1.5 s / BLANK frames). Fixed: lib2_cam pulled its end key 3 ms before the node end (a section's last
key was replaced by the next section's first key at the same instant → its whole last segment held still: dossier.x_page_turn,
gallery.leak_montage …), stronger creeps (dossier page / ink map, gallery montage 4.5 %/s, meta counter), brighter plates (meta
icon_flow 0.16 → 0.42, face_arrive dim 0.85 → 0.62, phone_reveal 0.7 + no exit fade, dossier decode field, faces backlit set), the
polaroid line kept behind the rising face (meta.x_list_face_glitch), cobra worlds without the opening fade from black. Final: 6 fail,
all combos whose PART is an older template with a dark-by-design moment (arrest bars, r12 iris from black, EMBER ink close, the intel
collage building from black, r14's avatar alone on the dark ground, roster's hero on black) — listed, not changed.
