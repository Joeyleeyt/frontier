# Purple Dossier Cut — a learned edit style (1.1-reflearn)

Reference: "Eiffel Tower, Story Of An Incredible Bet" (youtu.be/ZV2Sn4Wz17Q, 5,373,447 views, 116.81x its channel's median of 46,000). Technique only — no channel name, logo, sting or wording is reused. Learned 2026-10-14 13:23 for "Why Paris Almost Tore Down the Eiffel Tower".

## The grammar
A French-dossier documentary rhythm: interview soundbites, archive photographs and a wireframe 3D city map are cut on a steady 3-10 second pulse, each transition stitched by one recurring graphic — a dark lower-third badge with a violet accent bar — that fixes who is speaking, while a matching compact date-stamp fixes when in history we are, and an isometric CAD map periodically pulls back to show where structures physically rise within the city.

## Rules
1. Every speaker gets one lower-third badge: dark rectangle, single accent bar, name bold + title light.
2. Every time jump gets one top-left date badge, never more than once per shot.
3. Archive photographs get a slow vignetted push-in, never a static hold.
4. The 3D map is used only to show physical placement/scale of a structure, never as decoration.
5. Captions stay centered, small, bottom-safe, never overlapping lower thirds.
6. No text restates narration — only names, dates, places, numbers appear on screen.
7. Transitions are hard cuts or short wipes, never crossfades or flashy swipes.
8. One graphic device on screen at a time; never stack badge + map text simultaneously.

## Palette
ground `#1E1E24`, ink `#FFFFFF`, accent `#5C32A8`, accent2 `#4B2896`, muted `#A56B42`

## Type
- hero: Oswald 700 upper 120 px — condensed bold uppercase, tight tracking, white on dark
- label: Inter 600 upper 36 px — clean semi-bold uppercase name tag, lighter-weight subtitle beneath
- mono: Courier Prime    px — typewriter date stamps and archival document captions

## Signature edits (1920x1080, seconds from the scene start)
**speaker_badge — Lower-Third Speaker Tag** (4.0 s; serves: introduces a named historian, engineer or official quoted on camera; ground: footage sharp). Layout: bottom-left, x:80 y:860, rectangle 560x140px, violet accent bar 10px left edge Motion: slides in from left over 0.4s, holds 3-5s, wipes off left over 0.3s Colour: #1E1E24 panel, #5C32A8 bar, #FFFFFF text Type: Inter SemiBold uppercase name 38px, Inter Regular title 24px below
**date_badge — Top-Left Date Stamp** (3.0 s; serves: marks a year or date change (1887 ground-breaking, 1909 demolition deadline); ground: footage sharp). Layout: top-left, x:60 y:60, compact pill 220x70px Motion: static fade-in over 0.3s, holds, fades out with the cut Colour: #4B2896 fill, #FFFFFF text Type: Courier Prime Bold uppercase 32px
**map_rise — Isometric City Foundation Map** (10.0 s; serves: shows where the Tower's feet / Paris structures physically stood in the city; ground: map). Layout: full frame 1920x1080 isometric CAD model, highlighted blocks center-frame Motion: smooth camera pan + slow rotate over 8-13s, highlight blocks pulse in once on arrival Colour: #EFEFEF terrain, #3B7A57 parks, #A56B42 highlighted structure Type: none — pure model, optional single Inter label for place name
**document_push — Archive Document Push-In** (7.0 s; serves: reveals a real newspaper clipping, petition or permit with a key printed fact; ground: paper). Layout: full frame, vignette darkening edges, printed text centered Motion: slow push-in 1.0x to 1.12x over 6-8s, vignette tightens slightly through the move Colour: #F4EDE1 paper tone, #1E1E24 text, soft vignette black Type: existing printed typeface in the document (no overlay text added)
**number_callout — Riveted Number Stamp** (3.0 s; serves: a hard statistic — height in meters, tonnage of iron, number of signatures on the protest petition, days until demolition; ground: footage blurred). Layout: lower-right, x:1400 y:760, number 160px over small label 28px beneath Motion: snaps in with a single hard cut (no count-up), holds 2.5s, cuts away Colour: #5C32A8 number, #FFFFFF label Type: Oswald Bold uppercase number, Inter SemiBold label
**petition_ledge — Protest Petition Overlay** (6.0 s; serves: the '300 artists' petition against the Tower — names, signatures, the eyesore complaint; ground: photo). Layout: left third of frame, scrolling column of simulated signature lines over the real document photo, right two-thirds footage visible Motion: slow vertical drift upward over 6s, document stays sharp underneath Colour: #1E1E24 scrim at 40% opacity, #FFFFFF text Type: Courier Prime Regular, small 22px, left-aligned
**structure_comp — Silhouette Scale Bar** (5.0 s; serves: comparing the Tower's height to other Paris landmarks to justify why it was both marvel and threat; ground: void). Layout: bottom third, x:200 y:760, horizontal baseline with silhouette outlines at true relative height Motion: silhouettes rise from baseline over 1.5s in sequence left to right, hold 3s Colour: #A56B42 silhouette fill, #FFFFFF baseline rule Type: Inter SemiBold labels 24px beneath each silhouette

## Pacing
- median_shot_s: 6.0
- hook_s: 25
- graphics_share: 0.35
- cold_open: a single archive photo push-in on the Tower mid-construction, date badge fades in, no narration text yet
- body: steady alternation of speaker badges, document pushes and map reveals every 3-10s, never two graphic devices stacked at once
- chapters: marked only by date_badge changes, no separate title card system

## Footage
- treatment: archive stills graded warm sepia-neutral with soft vignette; modern interview footage kept natural grade, slightly desaturated; CAD map crisp clean white/green/brown
- literalness: only real photographs, real documents, real interview subjects — no reenactment unless sourced as archive
- credits: none burned in; attribution handled verbally by narration

## Captions
- reference: centered white sans-serif subtitles with subtle drop shadow at screen bottom
- ours: bottom (locked by the engine), small, never over the graphics

## Sound
- vibe: tense orchestral strings under French-flavored narration, restrained not bombastic
- hits: a soft string swell on each date_badge entrance; paper rustle SFX on document_push and petition_ledger; silence held briefly before the final demolition-reprieve beat

## Assets
overlay_dust @ archive_shots, lightleak @ time_jump

## Genome wants
frame full, grade archive_sepia, push slow_in, glow soft, motion smooth_drift, text_hero dateline, text_label chyron, map_look blueprint, music_vibe epic_history, sfx_flavor analog_paper, headline_skin microfilm, world sun_bleached_atlas, opening object_reveal
