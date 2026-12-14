# Animated Atlas Engine — a learned edit style (1.1-reflearn)

Reference: "Why did the Spanish Empire collapse?" (youtu.be/Z_hNMcayu2A, 1,930,581 views, 12.96x its channel's median of 149,000). Technique only — no channel name, logo, sting or wording is reused. Learned 2026-10-14 15:58 for "The War That Cost Spain Its Empire".

## The grammar
A hook of long cinematic establishing shots (25-30s each) gives way to a rapid-fire 0.5-1s montage of unrelated preview thumbnails that functions as a channel-branding wall, then the body settles into a slow, sustained animated-map mode: a single stylised political map holds for 40-80 seconds while borders bleed color, portrait plaques of rulers rise over their territories, tiny speech-bubble callouts drop in on the map to voice a key line, and small sprite icons (crossed swords, coins) blink on to mark battles and payments as the territory itself morphs frame by frame to show conquest, union, and loss in real geographic time.

## Rules
1. Open on 2-3 long wide shots (25-30s) of real painted/illustrated scenes or global maps before any rapid cutting starts
2. Treat the political map as the main character: borders recolor and redraw continuously rather than cutting to a new static graphic
3. Mark rulers and factions with small labelled portrait plaques pinned directly onto their territory on the map, never as a separate card
4. Use one-line speech-bubble callouts on the map sparingly, only for a single pivotal quoted or paraphrased line, in-world not narration
5. Mark military and financial events with tiny recurring glyph icons (crossed swords, coin pouch) placed at the exact map location, not as overlay text
6. Keep motion graphics confined to maps and portraits; real documentary footage/paintings stay uncut and unlabelled
7. Hold shots very long in the body (30-80s) with almost no cuts, in sharp contrast to the sub-second hook montage
8. Never retype narration as on-screen text; only names, dates, places, and short factual labels appear

## Palette
ground `#05080C`, ink `#C1BEB1`, accent `#BB8634`, accent2 `#1A568C`, muted `#505049`

## Type
- hero: Cinzel 700 title 96 px — engraved serif capitals for ruler names and era titles, pinned to the map, slight drop shadow for legibility over terrain
- label: Oswald 600 upper 34 px — tight condensed caption plaques for territory names and faction labels, sitting on small parchment-tone tags
- mono: Courier Prime    px — typewriter-style date/place stamps in corner, used sparingly for exact dates like dossier stamps

## Signature edits (1920x1080, seconds from the scene start)
**living_map — The Living Map** (12.0 s; serves: shows the shifting territorial control of Spain, Austria, and their allies over the 1700-1714 war; ground: map). Layout: full-bleed 1920x1080 stylised terrain map, muted gold/maroon/teal political colouring, title-safe top 10% and bottom 13% kept clear for captions Motion: map holds 40-80s; territory colour bleeds and redraws every 3-5s in smoothstep crossfades as alliances/fronts shift; camera does a very slow drift/zoom (smooth_drift) over the whole duration, never a hard cut mid-shot Colour: base terrain muted tan/green #C1BEB1 and #505049, Castile/Bourbon gold #BB8634, Austria/Habsburg maroon #6F1F2B, sea teal #1A568C Type: no large hero text on the map itself; small Oswald upper-case territory labels already baked into terrain style
**ruler_plaque — Ruler Plaque** (6.0 s; serves: introduces Philip of Anjou, Charles II, or another named royal at the territory they claim; ground: map). Layout: 180x240px portrait-engraving plaque rising vertically from the map surface at the ruler's capital coordinate, name label in Cinzel 42px centered beneath portrait on a parchment tag Motion: plaque rises up from the map point over 0.6s (slow_in), holds 4-8s while map continues behind it, sinks back down or crossfades out as power shifts over 0.6s Colour: plaque frame dark walnut #242728, name tag parchment #C1BEB1, text ink #05080C Type: Cinzel upper/title case 42px name, Oswald 20px small title ('King of Spain') beneath
**war_glyph — Battle & Treasury Glyphs** (3.0 s; serves: marks a battle, siege, or financial crisis at its exact map location without narrating it in text; ground: map). Layout: 40x40px icon (crossed swords for battle, coin pouch for treasury/debt) placed precisely at the map coordinate, small enough not to obscure terrain Motion: icon snap-appears (snap_punch) with a soft bloom flash 0.15s, holds 2-4s static or with a faint pulse, fades 0.3s as the scene moves on Colour: glyph rendered in muted steel #505049 with a thin gold outline #BB8634 Type: no accompanying text unless paired with a dateline stamp
**decree_bubble — Decree Callout** (3.5 s; serves: voices a single pivotal in-world line (a demand, a claim, a desperate plea) tied to a ruler on the map; ground: map). Layout: speech-bubble shape 320x120px anchored with a small tail pointing to the ruler plaque or map point, positioned in map's open space, never lower than 80% frame height Motion: bubble pops in over 0.3s (snap_punch, no bounce), holds 2.5-3s, fades over 0.3s Colour: bubble fill #C1BEB1, border #05080C, text ink #05080C Type: Caveat italic-hand 30px short quoted phrase, max 4-6 words, sentence case not retyped narration but an evocative in-world line
**cold_open_wide — Cold Open Establishing Shot** (12.0 s; serves: opens the film on the scale of empire before any graphics begin — Madrid, Vienna, the Atlantic claims; ground: footage sharp). Layout: full-frame 1920x1080 real footage or painted/illustrated scene, no text except a single bottom-left dateline stamp if needed, 13% bottom kept clear Motion: static or extremely slow push (slow_in) over 25-30s, no cuts within the shot, smoothstep only Colour: natural grade of source material, slightly cooled toward #1A568C in shadows Type: Courier Prime 22px dateline stamp bottom-left only if used, e.g. 'MADRID, 1700'
**dynastic_claim — Dynastic Claim Overlay** (10.0 s; serves: explains succession/inheritance claims (who had a right to the throne and why) visually on the map; ground: map). Layout: two portrait plaques (claimant A, claimant B) positioned over their respective power bases on the map, a thin gold connecting line drawn between them to a third central portrait (the dead king) at top-center Motion: the line draws itself stroke-by-stroke over 1.5s connecting claimants to the dead king's portrait, plaques rise in sequence 0.4s apart, whole device holds 8-12s before map resumes normal drift Colour: connecting line gold #BB8634, plaques as in ruler_plaque Type: Cinzel names, Oswald small relation label ('grandson', 'nephew') 18px beneath each line
**thumbnail_wall — Rapid Thumbnail Wall** (8.0 s; serves: channel-branding fast montage moment early in the film (adapt sparingly, if at all, for the new film — likely dropped or replaced with rapid real-archive stills); ground: footage sharp). Layout: full-bleed grid of 0.5-1s real archival images/paintings relevant to the war cut in rapid succession, no text Motion: hard cuts every 0.4-1.0s (stepped_12), no transitions, no graphic overlays Colour: natural archive grade, high contrast Type: none

## Pacing
- median_shot_s: 3.0
- hook_s: 80
- graphics_share: 0.35
- cold_open: two to three very long (25-30s) wide establishing shots of real painted scenes or maps, no text beyond a possible single dateline stamp, before any fast cutting begins
- body: after the hook, shot length compresses sharply to under 1s for a brief rapid montage, then settles into the signature mode: long (30-80s) animated-map holds carrying nearly all graphic weight, punctuated by brief inserts of real footage/paintings at normal documentary pace (2-6s)
- chapters: chapter turns are marked by a new sustained map hold beginning (new era, new campaign) rather than title cards

## Footage
- treatment: natural, slightly desaturated grade on real paintings/engravings/footage, no added grain or heavy stylisation, smooth slow pushes only
- literalness: every real shot shows the actual place, person, or document named in that moment — no generic stock substitutions
- credits: archival paintings and period engravings treated as primary footage, held long enough to read

## Captions
- reference: the reference keeps all channel/promo text low and small, never obstructing the image
- ours: bottom (locked by the engine), small, never over the graphics

## Sound
- vibe: serious, slow-building orchestral dread with sparse percussion hits timed to map redraws and glyph appearances
- hits: soft swell under each ruler_plaque rise, a low string hit under each war_glyph snap, silence held through the long cold-open establishing shots

## Assets
overlay_dust @ archive_shots

## Genome wants
frame full, grade natural, push slow_in, glow soft, motion smooth_drift, text_hero dateline, text_label condensed_label, map_look engraved_atlas, music_vibe epic_history, sfx_flavor cinematic_subtle, headline_skin default, world sun_bleached_atlas, opening satellite_dive
