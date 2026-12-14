# Parchment Chapter Chorus — a learned edit style (1.1-reflearn)

Reference: "How The Middle East Became So Chaotic | History Documentary" (youtu.be/ty3QbOBj7zI, 2,007,981 views, 77.23x its channel's median of 26,000). Technique only — no channel name, logo, sting or wording is reused. Learned 2026-10-16 12:24 for "Armáda, která rozhodne, kdo bude vládnout po Kim Čong-unovi".

## The grammar
The edit treats history as a curated archive on paper: real colourised photographs, monochrome newsreels and satellite terrain are always presented as objects — centred inside a parchment-texture matte, or docked inside a full-screen map — with slow zooms and lateral pans doing all the movement, never a cut-in-place. Motion-graphics arrive only at chapter boundaries, on black or on parchment, as minimal statement cards in a single bold sans, then the film returns to the archive. Every 20-40 seconds the rhythm breaks with a designed device rather than a new clip: three colourised portraits slide in as vertical panels; the satellite globe rotates; a paper-framed still holds a beat while the narration names a year. Colour is disciplined — parchment, black, archival grain, and one gold that belongs only to the map and the chapter cards. Sound is a single continuous string-and-wind bed with low mixed ambience, narration never interrupted by a sting.

## Rules
1. Real material only: colourised historical photographs, monochrome newsreels, satellite terrain, maps. No stickers, no stock, no drawn icons.
2. Photographs are objects, not fills: every still sits centred inside a parchment-texture matte at 72-80% width, or fills the frame as a full-bleed archive clip.
3. Movement is slowzoom, slow pan or drift on the still — 4-8 s shots, smoothstep only, never a bounce or a snap.
4. Graphics appear only at chapter turns and on designed break beats: centred bold sans on solid black, static cut-in, fade out.
5. Text names facts — a name, a place, a date, a figure, one to six words. Never the narration retyped; no burned-in text from source footage.
6. Bottom 13% of the frame stays free of graphic text: captions live there, nothing else.
7. Colour is a closed set: parchment, black, archival grain, white type, and a single gold reserved for chapter and map moments.
8. One continuous music bed under the whole film; hits fall on the chapter cards and on the biggest map move, everything else is quiet.

## Palette
ground `#0B0B0B`, ink `#F5F0E6`, accent `#C8A24A`, accent2 `#8C2F2A`, muted `#D9C8A9`

## Type
- hero: Archivo Black 800 upper 140 px — Solid white on black, tight tracking, no rule, no underline, centred, dead static.
- label: Barlow Condensed 600 upper 38 px — Gold or off-white small caps-set names, places and dates sitting under a photo inside the parchment matte, letter-spaced 2%.
- mono: Courier Prime    px — Cold-war typed docket lines for numbers, years and unit designations, black on parchment, slightly imperfect baseline.

## Signature edits (1920x1080, seconds from the scene start)
**parchment_mat — Parchment Mat Still** (6.0 s; serves: any named person or moment — Kim Il-sung in 1948, Kim Jong-il inspecting a factory, a 2011 funeral cortege; ground: paper). Layout: parchment field fills 1920x1080; photo 1450x900 centred, top edge at y=90, bottom at y=990, caption band kept clear below y=940 — MOVE every text of this device above y = 940: the engine's captions own the bottom 13 % of the frame (a bottom bar may stay, empty or as a picture edge). Motion: 0.0 s: parchment matte already on screen, photo inside it. 0.0-6.0 s: inner photo pushes in from scale 1.00 to 1.07 on smoothstep. 6.0 s: cut out with the next clip, no dissolve Colour: #D9C8A9 ground, #3A2E2B photo shadow, #C8A24A hairline inside the matte edge Type: Barlow Condensed SemiBold 38 px, upper, off-white, bottom-left of the matte at x=240 y=918
**chapter_black — Black Chapter Statement** (5.0 s; serves: chapter turns — 1994, 2011, the succession problem, the border; ground: void). Layout: solid #0B0B0B full frame; one centred line 140 px at y=470-560, numeral line 64 px at y=610 Motion: 0.0 s hard cut to black. 0.4 s type cut in already fully set, no fade in. 3.6-4.2 s type fades out over 0.6 s. 4.2-5.0 s black holds, then cut Colour: #000000 ground, #F5F0E6 type, #C8A24A short 60 px rule directly above the line Type: Archivo Black 140 px upper for the statement; Barlow Condensed SemiBold 64 px upper for the year
**leader_triptyc — Three-Panel Succession Triptych** (5.0 s; serves: the three figures who decide the succession, or Kim Il-sung / Kim Jong-il / Kim Jong-un across three generations; ground: void). Layout: three equal vertical panels 640x1080 at x=0, x=640, x=1280; each portrait cropped tall, name plate 120x44 at panel bottom y=880 Motion: 0.0 s centre panel already present. 0.0-0.5 s left panel slides in from x=-640 to 0; 0.5-1.0 s right panel slides in from x=1920 to 1280, both smoothstep with a 0.05 s overlap. Hold 3.0 s. 4.5-5.0 s all three cut out together Colour: #0B0B0B gaps between panels, #A25A38 portrait warmth, #C8A24A name plates Type: Barlow Condensed Bold 38 px upper, gold on near-black plates
**sat_dive — Satellite Push to Pyongyang** (8.0 s; serves: a place named in narration — Pyongyang, the DMZ, Sinuiju, Mount Paektu; ground: map). Layout: full-frame 3D terrain; place label 380x52 at x=200 y=830, small crosshair 24 px at target; scale bar bottom-right 160 px, kept above y=940 Motion: 0.0-8.0 s continuous pull-out from tight on the target to a wide regional view, with a slight 4 degree rotation, smoothstep over the whole span; label fades in at 1.5-2.5 s and stays; no shake, no bounces Colour: #2B3A2E land, #1E3A8A water, #C8A24A label and crosshair Type: Barlow Condensed SemiBold 38 px upper, gold, letter-spaced
**archive_gate — 4:3 Archive Gate** (11.0 s; serves: real newsreel and state-TV material — 1994 funeral footage, 2018 summits, missile parades; ground: footage blurred). Layout: 4:3 image 1440x1080 centred at x=240, flanked left and right by darkened blurred self at 15% brightness Motion: 0.0 s cut to the 4:3 gate. 0.0-11.0 s the inner picture drifts laterally 0.5% with a locked centre; grain and slight vignette held. 11.0 s cut to the next archive clip Colour: #1A1A1A pillars, #F0F0F0 highlights, #8C7B6B midtones Type: none inside the frame; date label in Courier Prime 36 px upper, parchment cream, at x=250 y=935
**typed_docket — Typed Docket Card** (6.0 s; serves: a number or a date the narration lands on — 1.2 million troops, 2011, 2013 execution, 23 million people; ground: paper). Layout: parchment card 900x520 centred at x=510 y=280; three typed lines left-aligned starting x=580; a small typed stamp box 150x60 bottom-right of the card at x=1230 y=690 Motion: 0.0 s parchment card cut in. 0.3 s line 1 appears; 0.8 s line 2; 1.3 s line 3; 2.0 s stamp box sets. Hold 3.0 s. 5.5-6.0 s the whole card fades out over 0.5 s Colour: #D9C8A9 card, #2B2118 type, #8C2F2A stamp Type: Courier Prime Bold 56 px for the number, Courier Prime 36 px for context, upper
**border_trace — Border Trace Map** (9.0 s; serves: the DMZ, the 38th parallel, the China and Russia frontiers, defection routes; ground: map). Layout: dark navy map field full frame; traced border line 6 px in gold; labelled endpoints 300x44 plates at each terminus; no legend box Motion: 0.0 s map cut in at scale 1.04. 0.0-2.5 s slow zoom to scale 1.00. 2.5-5.5 s the gold line draws along the border at 420 px/s. 5.5-6.5 s endpoint labels fade in one after the other, 0.4 s apart. Hold to 9.0 s, cut Colour: #0B1420 ground, #C8A24A line, #E6D7C3 labels, #1E3A8A water Type: Barlow Condensed SemiBold 38 px upper, off-white, with a 2 px gold underline 80 px wide
**paper_stack — Parchment Document Stack** (6.6 s; serves: a treaty, a party charter, a state announcement — the 1953 armistice, a Workers' Party congress; ground: paper). Layout: three parchment sheets 1100x760 fanned with 40 px offsets, front sheet centred x=410 y=160; a real document photo inset 700x460 placed on the front sheet Motion: 0.0 s rear sheet already on screen. 0.0-0.6 s middle sheet slides in from x offset +60 to +20; 0.3-0.9 s front sheet slides in from +120 to 0, both smoothstep. 1.5-5.5 s the inset document photo pushes in from 1.00 to 1.06. 6.0-6.6 s whole stack fades out Colour: #E6D7C3 sheets, #3A2E2B shadows, #8C2F2A a single red seal 90 px on the front sheet Type: EB Garamond 40 px italic, title-case, dark, as the document's own heading over the inset

## Pacing
- median_shot_s: 5.5
- hook_s: 40
- graphics_share: 0.3
- cold_open: Colourised photos of the three Kims under narration for the first 40 s, cut to the Black Chapter Statement for the film's title, then straight into the first satellite push to Pyongyang. No music sting on the title, just the bed dropping under it.
- body: Two to four archive or photo shots between devices, 5.5 s median, each one slow-zoom or slow-pan; a designed device every 25-40 s, never two devices back to back.
- chapters: Each chapter opens on the Black Chapter Statement (5 s, year in Barlow Condensed under a gold rule), then either a Satellite Push or a Border Trace, then returns to the parchment-mat photographs.

## Footage
- treatment: Natural grade with a slight vignette and fine grain; archive material left in 4:3 inside the blurred-self gate, never cropped to fill. Colourised photos keep their painted warmth; monochrome stays monochrome. No light-leak overlays on archive — they are too clean for it.
- literalness: Literal and documentary: real photographs of real people, real newsreel, real satellite terrain, real documents. No re-enactment, no stock, no illustration.
- credits: Small parchment card in Barlow Condensed SemiBold 30 px, off-white on #0B0B0B, centred at y=980 for 3 s at the end of each chapter block.

## Captions
- reference: No burned-in subtitles; standard YouTube closed captions expected, nothing in the lower frame.
- ours: bottom (locked by the engine), small, never over the graphics

## Sound
- vibe: Serious tense documentary with a cold-war weight: low strings, sparse wind instrument, a sustained drone under the whole film, taiko-free.
- hits: A soft sub-hit on every Black Chapter Statement cut; a rising string swell under the Border Trace draw; near-silence for one second before the Typed Docket Card sets; no hits on ordinary photo or archive cuts.

## Assets
lightleak @ chapter_turn

## Genome wants
frame pillar_43_on_blurred_self, grade archive_sepia, push alternate, glow soft, motion smooth_drift, text_hero editorial_line, text_label condensed_label, map_look engraved_atlas, music_vibe regime_oppressive, sfx_flavor analog_paper, headline_skin microfilm, world state_archive, opening object_reveal
