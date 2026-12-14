# projected film gate — a learned edit style (1.0-reflearn)

Reference: "The Wahine Disaster:                              Full Length Documentary" (youtu.be/ZpdY2FkHX4M, 1,280,141 views, 203.2x its channel's median of 6,300). Technique only — no channel name, logo, sting or wording is reused. Learned 2026-10-04 18:32 for "The Vajont Dam Disaster: The Wave That Erased a Town".

## The grammar
The edit plays like a warm 16mm projection. Real photographs and interview footage sit inside a film-gate mask, with dust and halation on every frame. Graphics are sparse and document-like: a typed dateline, a name keyline under each speaker, a paper map with a dashed route, and a single-year chapter card. Each chapter turn opens on a light-leak flash. Across the film the grade drifts from golden sepia toward cold grey, so the warmth slowly darkens into grief. Text only names facts (names, places, dates, numbers) and never retypes the narration.

## Rules
1. Every real photo or clip sits inside the film-gate mask with dust and halation; no full-bleed flat grounds.
2. Each chapter turn opens on one warm light-leak flash before the year card appears.
3. Name keylines use a thin amber rule, a serif name and a condensed role line; they blur in softly and never bounce.
4. Text names only facts: a name, a place, a date, a time, or a number, one to six words at a time.
5. Map routes are dashed lines that draw on with smoothstep easing; labels appear only when the line reaches them.
6. The bottom 13% of frame stays free of graphic text; only small captions may sit there.
7. Grade warms over the first chapters and cools by roughly 10% per chapter toward the disaster, never switching abruptly.
8. No real clip replays; archival stills are moved with slow pushes and never reused.

## Palette
ground `#0F0B08`, ink `#F3E7CF`, accent `#D9A441`, accent2 `#B5472E`, muted `#8C7B65`

## Type
- hero: DM Serif Display 400 upper 140 px — Warm off-white serif capitals with slight halation glow, centred in the film gate, letter-spacing 0.04em.
- label: Barlow Condensed 600 upper 38 px — Condensed amber capitals with 0.12em tracking, used for places, years and roles.
- mono: Courier Prime    px — Typewritten datelines in warm ink, typed one character at a time with a faint ink-bleed shadow.

## Signature edits (1920x1080, seconds from the scene start)
**gate_title — Projected Gate Title** (7.5 s; serves: The opening title and the 1957-1963 span of the valley's life.; ground: void). Layout: Black ground; film-gate mask rectangle 1536x864 at x192 y108 with 6px warm edge; hero 'VAJONT' centred at y460; label '1957 - 1963' centred at y600. Motion: 0.0-1.5s fade up from black; 1.5-2.5s projector flicker (three brightness steps); hold to 6.0s; 6.0-7.5s fade to black with a 3% smoothstep push-in. Colour: #0F0B08, #F3E7CF, #D9A441 Type: DM Serif Display 140px upper; Barlow Condensed 38px upper
**dateline_type — Typed Dateline** (6.0 s; serves: The date and place of the disaster: Longarone, 9 October 1963, 22:39.; ground: photo). Layout: Dateline lines in Courier Prime 34px at x160 y180 and x160 y232; 1px ink underline 480px wide under the second line; film-grain photo behind at 60% dim. Motion: Characters type in at 45ms each from 0.4s; underline draws left to right over 0.6s after the last character; hold 3.0s; fade out 0.6s. Colour: #F3E7CF, #0F0B08 at 60% Type: Courier Prime 34px, uppercase
**name_keyline — Survivor Keyline** (6.0 s; serves: Each interviewee's name and role, shown once on their first appearance.; ground: footage sharp). Layout: Dark plate #0F0B08 at 72% opacity, x120 y740, 560x112; amber rule 2px at y740 spanning 240px; name Lora 700 44px at x140 y774; role Barlow Condensed 26px uppercase at x140 y826. Motion: 0.3-0.9s blur-in from 12px to 0 with opacity fade; hold 4.0s; 0.5s fade out. No bounce. Colour: #F3E7CF, #D9A441, #0F0B08 at 72% Type: Lora 700 44px title case; Barlow Condensed 600 26px uppercase, tracking 0.12em
**archive_drift — Archive Print Drift** (8.0 s; serves: A real archival photograph of a person or place from the valley before 1963.; ground: photo). Layout: Photo fills the film-gate mask (1536x864 at x192 y108); caption label Barlow Condensed 30px 'LONGARONE 1963' right-aligned at x1700 y880, amber. Motion: Slow push-in from 100% to 106% over 8.0s with smoothstep; label fades in 1.0-1.6s; holds to end; fades out 0.8s. Colour: #D9A441, #F3E7CF, sepia tones Type: Barlow Condensed 30px upper
**valley_trace — Valley Route Trace** (9.0 s; serves: The geography: the dam at Vajont, the Piave valley and the town of Longarone downstream.; ground: map). Layout: Paper map ground in 1920x1080; map area x160-1760 y120-860; dashed route #B5472E 4px from the dam point (upper left) down the valley to Longarone (lower right); labels 'VAJONT DAM', 'PIAVE', 'LONGARONE' in Barlow Condensed 34px #0F0B08 at their points. Motion: Dashes draw from dam to town over 4.0s with smoothstep; each label fades in 0.3s when the route reaches it; hold 2.5s; fade out 0.8s. Colour: #E8D9B5 paper, #0F0B08, #B5472E, #D9A441 Type: Barlow Condensed 34px upper
**leak_chapter — Light Leak Chapter Card** (4.0 s; serves: A chapter turn to a new year, such as 1957 when the dam work begins.; ground: void). Layout: Black ground; year in DM Serif Display 180px centred at y500; one-line place label Barlow Condensed 38px amber at y600 (e.g. 'VAJONT VALLEY'). Motion: 0.0-0.5s light-leak flash (amber to ember) across the frame; 0.4-1.2s year fades in; hold 2.0s; 0.8s fade out under the next shot. Colour: #D9A441, #B5472E, #F3E7CF, #0F0B08 Type: DM Serif Display 180px; Barlow Condensed 38px upper
**grade_darken — Darkening Hold** (10.0 s; serves: The slide from the valley's warm life into the grief of October 1963.; ground: photo). Layout: Single still full frame in the film gate; vignette radius from 72% to 38% of frame; no text except the dateline when used. Motion: Over 10.0s the grade desaturates and cools in a smoothstep; the vignette closes; the still ends near black. Colour: #0F0B08, #8C7B65, #F3E7CF at 40% Type: none

## Pacing
- median_shot_s: 7.0
- hook_s: 40
- graphics_share: 0.25
- cold_open: Black frame, projector flicker, then the gate title VAJONT with 1957-1963 over a real photograph of the valley; the title fades into the first archival still.
- body: Alternate real archival stills (slow push) with survivor interviews (name keylines). Map traces appear once for each route stage. Quiet holds of 6-10 seconds let the photographs breathe, and the dateline appears before the disaster.
- chapters: Each chapter opens on a light-leak flash and a year card (1957, 1959, 1963). Grade warms in early chapters and cools steadily toward the 9 October 1963 chapter, closing on the dateline and the darkening hold.

## Footage
- treatment: Golden-hour grade with lifted warm blacks, film-gate mask 1.37:1 with black edges, halation radius about 18px on highlights, dust overlay on archival stills and across the whole film, gentle 3-6% push-ins.
- literalness: Show the real dam, the valley, Longarone and the people who lived there, in real photographs and interview footage. Graphics name facts only. No reconstructed wave, no CGI storm, no stock imagery.
- credits: Source credits only on an end card, never burned onto the footage. No channel marks.

## Captions
- reference: The reference shows no burned-in captions; speaker identity appears through small name tags on interviews.
- ours: bottom (locked by the engine), small, never over the graphics

## Sound
- vibe: Calm solo piano over a warm room tone, with projector-motor hum on the title and quiet archival crackle beneath the stills.
- hits: Projector click on the title's first flicker; a soft warm thump on each light-leak flash at chapter turns; typewriter ticks under the dateline; silence for one beat before the dateline's 22:39 line, then the piano fades to room tone.

## Assets
lightleak @ chapter_turn, overlay_dust @ archive_shots, overlay_dust @ whole_film

## Genome wants
frame film_gate, grade golden_hour, push drift_lateral, glow halation, motion smooth_drift, text_hero dateline, text_label editorial_line, map_look paper, music_vibe nostalgic_retro, sfx_flavor analog_paper, headline_skin microfilm
