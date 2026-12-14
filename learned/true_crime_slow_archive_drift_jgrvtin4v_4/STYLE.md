# Slow Archive Drift — a learned edit style (1.1-reflearn)

Reference: "10 Unsolved Mysteries That Will Make You Question Reality" (youtu.be/JGrVtIn4V-4, 473,512 views, 20.59x its channel's median of 23,000). Technique only — no channel name, logo, sting or wording is reused. Learned 2026-10-14 16:48 for "D.B. Cooper: The Hijacker Who Jumped and Vanished".

## The grammar
Long, patient archival photographs breathe under a very slow Ken Burns push while a single data-bearing caption sits locked at bottom-center in bold outlined type; the film opens on a centered thin-line title card swept once by a cold blue lens flare, then settles into a steady rhythm of one photo per fact — a name, a date, a place — never narrating what the voice already says, just anchoring it; occasional split comparisons (two or three photos docked edge to edge) let the eye cross-reference evidence without cutting away; the drone-pad score never spikes, so every transition is a dissolve or a static hold, letting mystery accumulate through stillness rather than montage energy.

## Rules
1. One photograph per idea, held 6-9 seconds minimum with slow push-in only
2. Bottom-center caption only: bold uppercase fact-label with heavy outline, never a retyped narration line
3. Open once on a centered thin-line title card with a single cold lens-flare sweep, never repeated
4. Comparisons are built as docked multi-photo layouts, not cuts between separate shots
5. No whip pans, no snap zooms, no beat-synced cuts — every move is smoothstep slow
6. Keep the bottom 13% clear beneath the fact-label for subtitle safety
7. Score stays a single unbroken drone pad; silence and stillness carry tension, not stingers
8. Text only ever names a verifiable fact: a date, a place, a number, a name

## Palette
ground `#1A1C29`, ink `#FFFFFF`, accent `#FFD700`, accent2 `#4A90E2`, muted `#2E3142`

## Type
- hero: Oswald 300 upper 120 px — thin tracked-out uppercase, centered, one thin rule beneath
- label: Anton 700 upper 40 px — bold condensed uppercase with heavy black outline, sits bottom-center on a soft dark gradient pad
- mono: Courier Prime    px — typewriter case-file stamps for dates and FBI reference numbers, used sparingly on inset documents

## Signature edits (1920x1080, seconds from the scene start)
**cold_title — Flare Title Card** (7.0 s; serves: film open: naming the case; ground: void). Layout: centered text block at 960,480, thin horizontal rule 600px wide beneath, 1920x1080 dark void ground Motion: 0.0-1.5s fade up from black; 1.0-2.5s a single blue flare sweeps left to right across the text; text holds static to 7s then fades under the first photo Colour: #FFFFFF text, #4A90E2 flare, #1A1C29 ground Type: Oswald thin, upper, tracked 180, 120px
**evidence_label — Fact Label** (7.0 s; serves: any date, place, or name tied to a specific photo (e.g. 'Portland International Airport, Nov 24 1971'); ground: photo sharp). Layout: bottom-center, 1920px wide safe zone, text block 900px wide, sits above the 13% bottom margin Motion: static overlay, fades in 0.3s after photo cut, holds for shot duration, fades out 0.3s before next cut Colour: #FFD700 text, #000000 2px outline Type: Anton upper, 40px
**docked_compari — Docked Comparison Frame** (8.0 s; serves: contrasting two pieces of evidence — the hijacker's composite sketch vs. a suspect photo, or the plane's flight path before/after the jump; ground: photo sharp). Layout: two photos docked edge-to-edge at 960px split, or one large (1280px) left + two stacked (640px) right; thin 2px white divider line Motion: both panels slow-zoom independently at different rates (0.3% vs 0.5% per second) to create parallax depth; caption fades in beneath spanning full width Colour: #FFFFFF divider, #FFFFFF caption text Type: Roboto Condensed regular, sentence case, 32px
**case_file_stam — Case File Stamp Insert** (5.0 s; serves: an official number or document detail — the FBI case number, the ransom serial numbers, the flight manifest tail number; ground: paper). Layout: small inset box 420x260px lower-right third, drawn over the main photo like a docked index card Motion: slides in from right edge over 0.6s with smoothstep ease, holds 4s, slides out Colour: #F5F0E1 card ground, #000000 typewriter text, #1A1C29 drop shadow Type: Courier Prime, upper, 28px, stamped letterspacing
**route_drift — Flight Path Drift Map** (8.0 s; serves: the hijacking's geography — Portland to Seattle, the descent point over the forest; ground: map). Layout: full-bleed dark map 1920x1080, route line drawn left to right, waypoint dots at Portland and Seattle Motion: line draws on over 3s following the plane's path, camera drifts slowly south-east at 0.2px/frame, dot pulses once at jump point Colour: #4A90E2 route line, #FFD700 waypoint dots, #1A1C29 map ground Type: Anton upper 32px for place names docked beside each dot
**ledger_count — Ransom Ledger Overlay** (6.0 s; serves: the $200,000 ransom figure or the 10,000 unmarked bills; ground: photo sharp). Layout: bottom-center numeral block, 700px wide, sits just above caption-safe zone, over a sharp photo of cash or the briefcase Motion: digits count up smoothstep over 2s then hold static for remainder of shot Colour: #FFD700 numerals, #000000 outline Type: Anton upper, 64px

## Pacing
- median_shot_s: 7.0
- hook_s: 15
- graphics_share: 0.15
- cold_open: flare title card over a single black-and-white photo of the Northwest Orient 727 on the tarmac, no narration text yet, just the drone pad building
- body: one photo per fact at 7-9s each, occasional 8s docked comparisons, rare 5-6s inserts for documents or numbers
- chapters: no chapter cards — mystery is sustained through continuous slow accumulation, not sectioned

## Footage
- treatment: real archival stills only — FBI case photos, period news photographs, airline documents — graded slightly desaturated toward the dark-blue palette, soft grain, slow 2-4% push-ins
- literalness: every image must be the real documented artifact or location, never a stand-in or stock reenactment
- credits: small unobtrusive source credit may sit inside the bottom-center caption zone when required

## Captions
- reference: bottom-center bold yellow-outlined labels or plain white sentence-case comparison captions, static, never animated in place
- ours: bottom (locked by the engine), small, never over the graphics

## Sound
- vibe: a single unbroken low atmospheric synth drone with a mysterious, investigative mood, no percussion
- hits: no risers or stingers; the only sonic shift is a near-imperceptible swell under the title card flare and a brief dip to near-silence at the jump-point map reveal

## Assets
overlay_dust @ archive_shots

## Genome wants
frame full, grade cold_steel, push slow_in, glow soft, motion smooth_drift, text_hero editorial_line, text_label chyron, map_look midnight, music_vibe mystery_drone, sfx_flavor cinematic_subtle, headline_skin microfilm, world case_file, opening object_reveal
