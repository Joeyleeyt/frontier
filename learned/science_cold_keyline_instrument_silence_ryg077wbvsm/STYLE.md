# Cold Keyline Instrument Silence — a learned edit style (1.1-reflearn)

Reference: "The Great Silence" (youtu.be/ryg077wBvsM, 11,853,912 views, 1.72x its channel's median of 6,900,000). Technique only — no channel name, logo, sting or wording is reused. Learned 2026-10-04 18:53 for "The Wow! Signal: 72 Seconds From Deep Space".

## The grammar
Every device is a precise, hairline measurement drawn over real material on a near-black ground. Vector lines write on with a smoothstep ease-out, then a single short label settles beside its anchor. Type is minimal: one centred title for silence, a tracked label for facts, and a monospaced readout for time and frequency. Real photographs and footage are graded cold, held nearly still, and framed in 2.39:1. Graphics arrive on narration beats and hold 6 to 13 seconds so the viewer can read them. Nothing decorative sits on the frame. The printout, the telescope and the people are the only things that carry weight.

## Rules
1. Real material only: archive photos, real footage and the scanned printout, all graded cold steel and never tinted or stylised.
2. Draw, don't fade: lines write on left to right in 0.2 to 0.6 s with smoothstep ease-out. Type settles in 0.3 s with no bounce.
3. One device per beat. Never stack two HUD callouts on one shot. Hold each graphic 6 to 13 s.
4. Hairline precision: 2 px strokes, sharp corners, no glow, no drop shadow beyond a 0-alpha matte.
5. Text names facts only (names, dates, frequencies, distances, one or two key words). Never retype the narration.
6. Silence is a device: leave 2 s of empty frame before the printout reveal and before the closing title.
7. Keep the bottom 13 % (y > 940 px) free of all graphic text. Captions, when used, sit only there.
8. Accent colour is rare: blue #4EA8DE marks measurements, and the single red #D90429 is reserved for the one circled value on the printout.

## Palette
ground `#0B0D12`, ink `#FFFFFF`, accent `#4EA8DE`, accent2 `#D90429`, muted `#888888`

## Type
- hero: Inter 800 upper 96 px — Wide-tracked (0.12em) bold grotesque, white on black, centred. Used for the date title and the silence card, not for long names.
- label: Barlow Condensed 600 upper 38 px — Condensed uppercase name plates with a light #A0A0A0 subhead in italic SemiBold. Left-aligned, sitting on a thin rule.
- mono: Kode Mono    px — Monospaced digits for the 72-second timer, the 1420 MHz dimension value and the printout code. White numerals with blue #4EA8DE units, scrambling then locking.

## Signature edits (1920x1080, seconds from the scene start)
**wave_trace — Stacked Trace Write-On** (9.5 s; serves: The signal arriving: a 1420 MHz receiver trace is described as a fact, not a sound effect; ground: void). Layout: Three stacked horizontal hairlines, each 1520 px wide, centred at x 960, spaced 46 px apart between y 380 and y 470. A 1420 MHz mono label sits at x 960, y 520. Motion: 0.0 to 1.2 s: the three lines write left to right with smoothstep ease-out, the centre line the longest. 1.2 to 1.6 s: the mono label fades in. 8.0 to 9.5 s: the lines retract to the left and the frame clears. Colour: #FFFFFF lines at 2 px, #888888 secondary line, #4EA8DE label Type: Kode Mono 26 px label, uppercase
**countdown — Seventy-Two Second Readout** (9.5 s; serves: The duration of the event: exactly 72 seconds; ground: void). Layout: Mono readout centred at x 960, y 820, 48 px. A thin rule 320 px wide sits 28 px below it at y 852. The label 'SECONDS' sits at x 1100, y 820 in #888888 at 20 px. Motion: 0.0 to 0.8 s: digits scramble through random values at 12 steps per second. 0.8 to 1.6 s: the number settles to 72. 1.6 to 9.5 s: a slow 1-in-0.5 s tick pulses the rule without moving the numerals. Clears with a 0.4 s fade. Colour: #FFFFFF numerals, #4EA8DE rule and units, #888888 label Type: Kode Mono 48 px numerals, Kode Mono 20 px label, uppercase
**subjectid — Name Plate Mask Wipe** (9.5 s; serves: Jerry R. Ehman, the volunteer who read the printout; ground: photo). Layout: Lower-left block with its left edge at x 400, y 700. Name in Barlow Condensed uppercase 36 px at the top. Subtitle 'SETI VOLUNTEER, 1977' in italic 18 px underneath, 12 px lower. A 1 px rule runs 360 px wide between them. Motion: 0.0 to 0.4 s: the photo slides in from the right with smoothstep. 0.2 to 0.7 s: a horizontal mask wipe reveals the name from left to right, tied to the photo's arrival. 0.8 to 9.5 s: hold. 9.5 to 10.0 s: the block wipes out to the left. Colour: #FFFFFF name, #A0A0A0 subtitle, #4EA8DE rule Type: Barlow Condensed 600, 36 px name and 18 px italic subtitle, both uppercase
**printcall — Printout Bracket Lock** (9.5 s; serves: The printout line itself: the code 6EQUJ5 and the circled value; ground: photo). Layout: Real printout scan centred, 1100 px wide, in a 2.39:1 frame. A square bracket target 56 by 56 px locks onto the circled code at its measured position. A diagonal-to-horizontal leader runs 180 px right to a two-line label at x 1280 to 1540, y 300 to 340. Motion: 0.0 to 0.2 s: the bracket appears on the code. 0.2 to 0.6 s: the leader writes on. 0.6 to 0.9 s: the two-line label fades up with a 6 px upward offset. Hold 6 s, then the bracket releases in 0.3 s. Colour: #D90429 bracket and circle on the code only, #FFFFFF label, #4EA8DE leader Type: Kode Mono 32 px code, Barlow Condensed 600 26 px label, uppercase
**dimline — Frequency Dimension Line** (9.5 s; serves: The 1420 MHz frequency as the hydrogen line the telescope was tuned to; ground: photo). Layout: Real Big Ear telescope photo at 1280 px wide, centred slightly left. A dimension line 640 px long runs across the dish at y 620. End ticks are 14 px tall. The value '1420 MHZ' sits centred under the line at y 660. Motion: 0.0 to 0.6 s: the line draws out from the left anchor with smoothstep. 0.6 to 0.9 s: ticks extend. 0.9 to 1.3 s: the mono label fades in. Hold 6 s, then retracts left in 0.4 s. Colour: #FFFFFF line and ticks, #4EA8DE value and units, photo graded cold steel Type: Kode Mono 24 px value, uppercase
**floatframe — Floating Archive Frame** (9.5 s; serves: Big Ear Radio Observatory, Ohio State University, 1977: the place where the signal was logged; ground: photo). Layout: A 600 by 600 px floating panel at right-centre, x 1180 to 1780, y 240 to 840. A 2 px white stroke frames the photo. A right-aligned caption block sits 24 px below the frame, text at y 860 to 920, which stays above the bottom 13 %. Motion: 0.0 to 0.7 s: slide in from off-screen right with a 3-degree tilt that settles to 0 by 0.9 s, smoothstep. Hold 7 s. 7.7 to 8.5 s: slide out to the right. Colour: #000000 panel ground, #FFFFFF stroke and caption text Type: Barlow Condensed 600 22 px caption, uppercase, right-aligned
**silencecard — Date Silence Card** (9.5 s; serves: The night of the event: AUGUST 15, 1977; ground: void). Layout: Dead centre at x 960, y 480. The title is 96 px, wide-tracked, with a 36 px subline 'DELAWARE, OHIO' at y 580 in #888888. Motion: 0.0 to 1.5 s: the title fades in while scaling from 100 % to 104 % with smoothstep. Hold 6 s, with no motion. 7.5 to 9.0 s: fades out. Colour: #FFFFFF title, #888888 subline, #0B0D12 ground Type: Inter 800, 96 px title, Barlow Condensed 600 36 px subline, both uppercase

## Pacing
- median_shot_s: 9.5
- hook_s: 40
- graphics_share: 0.4
- cold_open: Black screen with one line of text, 'AUGUST 15, 1977', while the room-tone of a real archive recording plays for 3 s. Then the silence card holds.
- body: Alternate one graphic device with one clear real image, keeping shots between 6 and 13 s. Leave a 2 s gap between device changes so the room can breathe. Avoid any cut faster than 4 s.
- chapters: 1) The night and the place. 2) The 72-second trace and its code. 3) The printout line and who read it. 4) The telescope and the frequency. 5) Closing silence on the date.

## Footage
- treatment: Cold steel grade with lifted blacks, slightly desaturated toward blue-grey. Frame in 2.39:1 letterbox with black bars. Subtle film grain only, no chromatic aberration, no light leaks, no dust overlays. Hold still, with a slow drift no faster than 2 % per second.
- literalness: Show the real telescope, the real printout and the real person. Use graphics only to measure what is already on screen, never to decorate it.
- credits: Credit real sources in an end card only, never in the bottom 13 % of any frame. Do not burn source text into footage.

## Captions
- reference: No burned-in narration subtitles. Only minimal labels for technical terms, dates and titles.
- ours: bottom (locked by the engine), small, never over the graphics

## Sound
- vibe: Cold, quiet, precise: a low ambient synth drone with sub-bass under the room-tone of archive recordings. Narration is calm and unhurried.
- hits: A soft whoosh on each HUD appearance. A cinematic sub rumble on the transition to the 72-second readout. Two seconds of silence before the printout reveal and before the closing title. Ticks on the readout's 0.5 s pulse.

## Genome wants
frame scope_239, grade cold_steel, push slow_in, glow none, motion smooth_drift, text_hero tracking_title, text_label bracket_callout, map_look midnight, music_vibe mystery_drone, sfx_flavor cinematic_subtle, headline_skin clean_web, world signal_intercept, opening black_one_line
