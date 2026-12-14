# INTEL family (library/intel.json, js/skills_intel_a.js + skills_intel_c.js + js/skills_libgi.js) — LOG

Source: the createwadnan investigation files — r02 (KAL 858: flight map, dossier card, network board), r03 (Jang Song-thaek: evidence board, name poster, manila folder,
red strings, viewfinder), r04 (fracture, newspaper fly-in, kicker / flicker title), r11 ("the fifth man": dark collage, crimson silhouette, neon loops, punch-ins, org
chart / ring, decode). Generator: _src/intel_a.py (maps / dossier / network), intel_b.py (boards / posters), intel_c.py (r11), intel_d.py (titles, annotations,
custom devices), intelcommon.py, assembler _src/intel.py -> intel.json. Library builder 2, 2026-10-15.

## Templates (30)
Maps + dossier: flight_map · flight_dossier · dossier_card · map_callouts · network_arrows.
Boards: evidence_board · red_strings · case_board · org_chart · spy_ring.
Posters / files / desk: name_poster · manila_dossier · stamp_file · polaroid_desk (desk flat-lay) · newspaper_flyin.
Silhouette + neon + punch-in (r11): unknown_collage · inspect_punch · unmask · neon_mark · protected_source.
Titles / annotations: kicker_title · decode_photo · number_badge · bullet_facts · dateline · quote_page · annotate_detail.
Frames / transitions: surveillance_frame · whip_cut · portrait_fracture.
Slots stay in the shared vocabulary; portraits are `photo` slots that the library cuts round the FACE (`face_crop {aspect, h, dy}`, YuNet, intel_prep.py) and prints in
the pack's tones (`mono`, `red_duo`), so a director can hand any portrait. Brand default: Anton / Courier Prime, accent #C8102E, accent2 #E7E324 (the neon), ink #E9E9E6, ground #101010.

## Decisions
- TWO clocks, a template uses ONE: intel_a through `createwadnan_finish` (a window per instance, `until`), intel_c through `wad_finish` (restarts on every cut). Both step at **15 poses/s**.
- `lib_ix` (skills_libgi.js) maps the faces / fills the packs hard-code (InterVar, Lora, EB Garamond, the dossier fill) onto the brand; `lib_end` closes every layer still alive at the
  instance end (most intel_a skills have no `end` param). Colours the packs expose (`core`, `glow`, `card_fill`, `string_color`) are passed from the brand.
- Typed pages never sit on black: kicker_title, dateline, quote_page, bullet_facts, annotate_detail and the dossier sit on a real photograph (darkened, not black), the stamp on a
  real document over a wooden desk, the evidence / org / ring boards on their paper plates; the unknown_collage wallpaper sits over a dimmed place photo.
- No cut-off people: face crops keep the whole head (portrait_fracture and neon_mark use a portrait TILE, so the head fits whatever the source's shape), polaroids are scaled by count
  so no print touches the frame edge.
- Custom devices (no pack skill) are written as raw layers in the pack's grammar: portrait_fracture (offset tinted strips + a `difference` window over the eyes), newspaper_flyin
  (page flies in, marker loop, script word, red multiply flush + hard-wipe brush), polaroid_desk (prints drop on a desk, names handwritten, optional marker loop), stamp_file
  (double-border stamp slams with a 5-pose shake), dateline, quote_page (typed lines, the key line struck by a yellow highlighter + a dark copy of the line under the same wipe).
- Brand: all 30 expand + dry-run with a foreign brand (Bebas Neue / Lora, green + orange); previews of quote_page, stamp_file, polaroid_desk and portrait_fracture in it were looked at.
- Geometry is computed from options, never guessed: annotate_detail derives the arrow's start (plate edge) and end (loop rim) from `tx ty rx ry note_dx note_dy`.

## What looking at the strips changed (all fixed)
Earlier batch: flight_map / evidence_board / unknown_collage / inspect_punch / whip_cut use_when > 260 chars · neon_loop_label t -5 invalid · wallpaper text_t0 negative · flight_dossier
missing emblem slot and punch-in framing · map_callouts empty heptagons (numbered badges, optional emblems) · kicker_title on a near-black map (a bright Pyongyang photograph) ·
evidence_board note clipped by the zoom · manila fields not visible · surveillance portrait over-zoomed (depository photo + marker).
This batch: neon_mark label clipped by the pack's neon canvas (a label must start inside card + margins: placed on the chest) · unmask camera resolved the card before it existed
(card at t 0, camera after it) · newspaper_flyin brush stroke off-frame under the punch-in (placed relative to the headline), script word unreadable on the red flush (dark red) ·
polaroid_desk photo y string without "=", loop under the frames (order 60), prints cut at the edges (scaled by count) · stamp_file typed ref collided with the page title and was cut by
a punch-in (moved above the page, punch-in dropped for a creep) · surveillance_frame note cut by the zoom (moved under the viewfinder on a dark plate) · quote_page dark ground flagged
"mostly black", quote mark touching the first line, 58 px type too small (misty park photograph, 84 px) · map_callouts mostly empty (optional highlighted-region overlay).

## Weak / known
- intel_c fixed faces: the wallpaper type (Courier Prime), the neon label (Caveat) and the neon colours of `context_pullback_board` (case_board) are pack-fixed (yellow).
  `neon_loop_label` takes `core` / `glow`; the library passes the brand ones. The label canvas ends 0.2 card widths left of the card (see CORE_REQUESTS).
- `dry` WARNs by design: badge / poster / folder text leaves the frame during the punch-in, fly-in or camera push; network_arrows' wiki paragraph is cut by the left edge on purpose.
- flight_map / flight_dossier / map_callouts sit on the pack's DARK map (a stylised map, dashed borders, one filled region): near-black with faint coastlines by the reference's design;
  the filled region / plane / badges carry the picture. The earliest strips of decode_photo and whip_cut start dark (the camera is still entering).
- unknown_collage / unmask run ~110-130 ms per frame (dynamic canvases); the rest 20-60 ms.
- Not wired into xedit/palette.py / director.py (no `LIB_ANY` entry): that is the lead's decision.

## Dropped
`intel.flight_punch` (merged into flight_dossier) · ink -> map (first library has showcase.occluder_to_map / red_flood_map) · tear_swap (unmask covers the identity swap) ·
link_pair (red_strings / network_arrows) · paragraph_wall (carried by unknown_collage / protected_source) · a desk flat-lay with props (cobra.flatlay_era, showcase.evidence_desk
exist; polaroid_desk is the createwadnan print version).

## Cost
No AI, voice or stock spend. Assets are the replicas' (assets/intel, assets/docs, CREDITS.md) + one free Wikimedia Commons search for the Aachener Nachrichten page.
